"""PySide6 desktop interface for the local AAC and hands-free controller."""
from __future__ import annotations

import json
import math
import os
import statistics
import subprocess
import time
from collections import deque
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QCursor, QImage, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QGridLayout, QHBoxLayout,
    QFrame, QLabel, QLineEdit, QMainWindow, QMessageBox, QProgressBar, QPushButton,
    QScrollArea, QSlider, QSplitter, QStatusBar, QTabBar, QTabWidget, QTextEdit,
    QVBoxLayout, QWidget,
)

from src.actions.controller import ActionController
from src.accessibility.break_reminder import BreakReminder
from src.accessibility.dwell_click import DwellState, SpatialDwellClick
from src.accessibility.precision_cursor import PrecisionCursor
from src.accessibility.system_hover_reader import SystemHoverReader
from src.actions.input_safety import channel_accepts, release_transient_inputs
from src.actions.voice_targets import open_voice_target
from src.app_paths import resource_directory, user_data_directory
from src.speech.stt_offline import OfflineSTT
from src.speech.tts_offline import OfflineTTS
from src.speech.tts_worker import SpeechWorker
from src.speech.guidance import AnnouncementGate
from src.speech.voice_commands import (
    VoiceCommandRouter, apply_asr_corrections, mode_when_microphone_enabled,
)
from src.speech.whisper_offline import discover_whisper_models
from src.telemetry.benchmark import BenchmarkLogger
from src.telemetry.evaluation import EvaluationLogger, GestureActionRouter
from src.vision.calibration import derive_hand_calibration
from src.vision.face_rules import (
    EyeWinkTrigger, FaceFeatures, GazeCursor, HeadGestureRecognizer,
    MouthActionMapper, MouthTrigger, head_event_action,
)
from src.vision.filters import EMAFilter, OneEuroFilter
from src.vision.cursor_mapping import map_active_roi
from src.vision.hand_rules import HandGestureRecognizer
from src.vision.tracking_grace import TrackingGrace
from src.vision.vision_worker import VisionWorker
from src.ui.dwell_overlay import DwellRingOverlay
from src.ui.mini_hud import MiniHudWindow


class _SpeechBridge(QObject):
    """Move Vosk callbacks safely from its worker thread to the Qt UI thread."""
    transcript = Signal(str)
    emergency = Signal()


class AACWindow(QMainWindow):
    """Accessible Qt UI that reuses the existing local vision and action pipeline."""

    def __init__(self, config: dict[str, Any]) -> None:
        super().__init__()
        self.cfg = config
        self.project_dir = resource_directory()
        self.data_dir = user_data_directory()
        self.setWindowTitle(config.get("app", {}).get("title", "Project · Giao tiếp ngoại tuyến"))
        self.resize(1440, 900)
        self.setMinimumSize(1000, 680)
        self._closed = False
        self._last_seen: float | None = None
        self._last_face_seen: float | None = None
        timeout = float(self._system_cfg.get("tracking_timeout_sec", 1.5))
        grace = float(self._system_cfg.get("tracking_grace_sec", .16))
        self._hand_tracking_grace = TrackingGrace(grace, timeout)
        self._face_tracking_grace = TrackingGrace(grace, timeout)
        self._hand_tracking_lost_active = False
        self._face_tracking_lost_active = False
        self._face_calibration_pending = False
        self._gaze_calibration_samples: list[FaceFeatures] = []
        self._last_tick = time.perf_counter()
        self._last_gesture: str | None = None
        self._last_tracking_active = False
        self._last_tracking_at: float | None = None
        self._last_action_at = 0.0
        self._focused_widget: QPushButton | None = None
        self._compose = ""
        self._external_text_sent = ""
        self._hover_announced_widget: QPushButton | None = None
        self._hovered_control: QWidget | None = None
        self._hovered_control_description = ""
        self._hovered_control_announced = ""
        self._hovered_control_since = 0.0
        self._focus_started = 0.0
        self._calibration_started: float | None = None
        self._calibration_ratios: list[float] = []
        self._calibration_lengths: list[float] = []
        self._last_latency: float | None = None
        self._last_head_speech_at = -1e9
        self._last_head_beep_at = -1e9
        self._tts_active = False
        self._system_hover_candidate = ""
        self._pending_system_hover = ""
        self._last_system_hover_at = -1e9
        self._frame_times: deque[float] = deque(maxlen=30)
        self._camera_cfg = config.setdefault("camera", {})
        self._system_cfg = config.setdefault("system_control", {})
        self._vision_cfg = config.setdefault("vision", {})
        self._speech_cfg = config.setdefault("speech", {})
        self._voice_test_mode = bool(self._speech_cfg.get("listen_test_mode", False))
        self._gaze_cfg = config.setdefault("gaze_control", {})
        self.spatial_dwell = SpatialDwellClick(
            dwell_sec=float(self._vision_cfg.get("dwell_sec", 1.2)))
        self._dwell_state = DwellState(False, 0., False, None)
        self._accessibility_cfg = config.setdefault("accessibility", {})
        self.precision_cursor = PrecisionCursor(
            float(self._system_cfg.get("precision_slowdown_factor", .45)),
            float(self._system_cfg.get("precision_radius_px", 180)),
            float(self._system_cfg.get("precision_attraction_radius_px", 42)),
            float(self._system_cfg.get("precision_attraction_strength", .12)),
            float(self._system_cfg.get("precision_exit_delay_sec", .25)),
            float(self._system_cfg.get("precision_attraction_max_step_px", 9)),
            bool(self._system_cfg.get("precision_slowdown_enabled", True)),
            float(self._system_cfg.get("precision_max_slow_step_px", 55)),
        )
        self._precision_forced = bool(self._system_cfg.get("precision_mode_enabled", False))
        self._precision_targets_cache: list[tuple[float, float]] = []
        self._precision_targets_cache_at = -1e9
        self._precision_last_slowed = False
        self._precision_last_attracted = False
        self._precision_last_factor = 1.0
        self._precision_interaction = False
        self.break_reminder = BreakReminder(
            float(self._accessibility_cfg.get("break_interval_min", 20)) * 60.,
            float(self._accessibility_cfg.get("break_idle_reset_sec", 60)),
            bool(self._accessibility_cfg.get("break_reminder_enabled", True)),
        )
        self._break_status_at = -1e9
        self.guidance_gate = AnnouncementGate(
            float(self._accessibility_cfg.get("guidance_min_interval_sec", .65)),
            float(self._accessibility_cfg.get("guidance_repeat_interval_sec", 2.5)),
        )
        self.system_hover_reader = SystemHoverReader(
            dwell_sec=float(self._accessibility_cfg.get("system_hover_dwell_sec", .65)),
            poll_sec=float(self._accessibility_cfg.get("system_hover_poll_sec", .30)),
        )
        self.system_hover_reader.signals.announcement.connect(self._queue_system_hover_announcement)
        self.system_hover_reader.signals.focus_announcement.connect(
            self._on_system_focus_announcement)
        self.system_hover_reader.signals.candidate_changed.connect(self._system_hover_candidate_changed)
        self.system_hover_reader.signals.status.connect(self._system_hover_status)
        self.system_hover_reader.signals.current_announcement.connect(
            self._on_current_pointer_announcement)

        self._vision_status = "Đang khởi tạo webcam"
        self._last_vision_timestamp: float | None = None
        self.vision_worker = VisionWorker(
            int(self._camera_cfg.get("index", 0)), int(self._camera_cfg.get("width", 640)),
            int(self._camera_cfg.get("height", 480)),
            bool(self._system_cfg.get("webcam_enabled", self._camera_cfg.get("enabled", True))),
            self,
        )
        self.vision_worker.status_changed.connect(self._on_vision_status_changed)
        log_dir = Path(config.get("telemetry", {}).get("log_dir", "logs"))
        if not log_dir.is_absolute():
            log_dir = self.data_dir / log_dir
        self.benchmark = BenchmarkLogger(str(log_dir))
        self.eval_logger = EvaluationLogger(str(log_dir))
        speech_args = dict(self._speech_cfg)
        for key in ("vosk_model_dir", "whisper_model_dir", "piper_executable", "piper_model", "piper_config"):
            value = speech_args.get(key)
            if value and not Path(value).is_absolute():
                speech_args[key] = str(self.project_dir / value)
        configured_input_device = speech_args.get("input_device")
        try:
            speech_args["input_device"] = int(configured_input_device) if configured_input_device is not None else None
        except (TypeError, ValueError):
            speech_args["input_device"] = None
        self._stt_engine = str(self._speech_cfg.get("stt_engine", "vosk"))
        if self._stt_engine not in {"vosk", "whisper"}:
            self._stt_engine = "vosk"
        self._stt_args = speech_args
        self.stt = self._create_stt(self._stt_engine)
        echo_tail = float(self._speech_cfg.get("tts_echo_tail_sec", .65))
        self.tts = SpeechWorker(lambda: OfflineTTS(**{
            k: v for k, v in speech_args.items()
            if k in ("piper_executable", "piper_model", "piper_config")
        }), on_activity=self._set_stt_suspended)
        self.voice_targets = self._speech_cfg.get("voice_open_targets", {})
        self._search_active = False
        self._shutdown_confirmation_deadline = 0.0
        self._shutdown_scheduled = False
        self._voice_confirm_limit = int(self._speech_cfg.get("confirmation_max_chars", 48))
        self._suppress_mode_feedback = False
        # The requested product default is real Windows input. On tracking loss the
        # session stays armed but freezes the pointer and releases held buttons.
        # ESC remains the explicit emergency stop.
        self.controller = ActionController(False, True, self._speak,
                                           float(self._system_cfg.get("cursor_move_duration_sec", 0.0)))
        if not self.controller.set_live(True):
            self._startup_input_error = self.controller.last_action
        else:
            self._startup_input_error = ""
        self.recognizer = HandGestureRecognizer(
            float(self._vision_cfg.get("hold_sec", .7)), int(self._vision_cfg.get("stable_frames", 4)),
            float(self._vision_cfg.get("extension_ratio", 1.12)),
        )
        self.router = GestureActionRouter(
            {**self._system_cfg.get("global_gesture_actions", {}), **self._vision_cfg.get("gesture_actions", {})},
            float(self._vision_cfg.get("gesture_cooldown_sec", 1.2)),
        )
        self.voice_router = VoiceCommandRouter(self._speech_cfg.get("voice_commands"))
        self.cursor_filter_mode = str(self._vision_cfg.get("smoothing", "ema"))
        self.cursor_x = self._make_cursor_filter(self.cursor_filter_mode)
        self.cursor_y = self._make_cursor_filter(self.cursor_filter_mode)
        self.gaze_cursor = GazeCursor(
            float(self._gaze_cfg.get("gaze_smoothing", .18)),
            float(self._gaze_cfg.get("gaze_deadzone", .035)),
            float(self._gaze_cfg.get("gaze_sensitivity", 1.7)),
            float(self._gaze_cfg.get("gaze_weight", .02)),
            filter_mode=self.cursor_filter_mode,
            one_euro_min_cutoff=float(self._vision_cfg.get("one_euro_min_cutoff", 1.0)),
            one_euro_beta=float(self._vision_cfg.get("one_euro_beta", .08)),
            one_euro_d_cutoff=float(self._vision_cfg.get("one_euro_d_cutoff", 1.0)),
        )
        self.head_gestures = HeadGestureRecognizer(
            float(self._gaze_cfg.get("head_tilt_threshold", .24)),
            float(self._gaze_cfg.get("head_gesture_hold_sec", .4)),
            float(self._gaze_cfg.get("head_cooldown_sec", .7)),
            float(self._gaze_cfg.get("head_scroll_repeat_sec", .5)),
            int(self._gaze_cfg.get("head_tilt_up_sign", 1)),
        )
        self.eye_trigger = EyeWinkTrigger(
            float(self._gaze_cfg.get("eye_closed_ear", .16)),
            float(self._gaze_cfg.get("eye_open_ear", .20)),
            float(self._gaze_cfg.get("wink_hold_sec", .30)),
            float(self._gaze_cfg.get("eye_cooldown_sec", .8)),
            float(self._gaze_cfg.get("eye_smoothing", .45)),
        )
        self._face_reacquire_pending = False
        saved_center = self._gaze_cfg.get("calibration_center", {})
        if all(key in saved_center for key in ("gaze_x", "gaze_y", "yaw", "pitch")):
            self.gaze_cursor.center = tuple(float(saved_center[key]) for key in ("gaze_x", "gaze_y", "yaw", "pitch"))
        self.mouth_trigger = MouthTrigger(
            float(self._gaze_cfg.get("mar_threshold", .30)),
            float(self._gaze_cfg.get("mouth_hold_sec", .12)),
            float(self._gaze_cfg.get("mouth_long_open_sec", 1.0)),
            float(self._gaze_cfg.get("cooldown_sec", .8)),
            float(self._gaze_cfg.get("mar_smoothing", .35)),
            float(self._gaze_cfg.get("mouth_drag_hold_sec", .55)),
            bool(self._gaze_cfg.get("enable_mouth_click", True)),
            bool(self._gaze_cfg.get("enable_mouth_drag", True)),
        )
        self.mouth_mapper = MouthActionMapper(
            bool(self._gaze_cfg.get("enable_mouth_click", True)),
            bool(self._gaze_cfg.get("enable_mouth_drag", True)),
            str(self._gaze_cfg.get("mouth_long_action", "none")),
        )
        self.filtered_cursor = (.5, .5)
        self._practice_dialog: QDialog | None = None
        self._speech_bridge = _SpeechBridge(self)
        self._speech_bridge.transcript.connect(self._on_transcript)
        self._speech_bridge.emergency.connect(self.emergency)
        self._escape_hook = None
        self._make_ui()
        self.dwell_overlay = DwellRingOverlay()
        self.mini_hud = MiniHudWindow(None)
        self.mini_hud.expand_requested.connect(self._expand_from_hud)
        self.mini_hud.emergency_requested.connect(self.emergency)
        self.mini_hud.input_mode_selected.connect(self._select_input_mode)
        self.mini_hud.dwell_toggled.connect(self.gaze_dwell_toggle.setChecked)
        self.mini_hud.blind_toggled.connect(self.blind_toggle.setChecked)
        # _make_ui restored the smoothing slider through GazeCursor.configure();
        # do not reset that user-selected cutoff to the config's base cutoff here.
        self.system_hover_reader.set_enabled(
            self.blind_toggle.isChecked() and
            bool(self._accessibility_cfg.get("system_hover_readout_enabled", True)))
        # Start the local recognizer at launch; users can still pause it in the UI.
        self.mic_toggle.setChecked(bool(self._system_cfg.get("microphone_enabled", True)))
        self._setup_shortcuts()
        if self._system_cfg.get("global_escape_hotkey", True):
            try:
                import keyboard
                self._escape_hook = keyboard.on_press_key("esc", lambda _event: self._speech_bridge.emergency.emit())
            except Exception as exc:
                self._event("ESC toàn hệ thống chưa khả dụng; ESC trong cửa sổ vẫn hoạt động · " + str(exc))
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.vision_worker.start()
        self.timer.start(33)
        self.statusBar().showMessage(self._vision_status)
        self._update_mode()
        if self._startup_input_error:
            self._event("Chuột Windows thật không khả dụng: " + self._startup_input_error)
        else:
            mic_state = "micro đang nghe lệnh" if self.mic_toggle.isChecked() else "micro đang tắt"
            self._event(f"Đang điều khiển Windows thật · nhấn ESC để dừng; {mic_state}")

    def _make_ui(self) -> None:
        self.setStyleSheet("""
            QWidget { background:#0b1220; color:#f3f7fc; font-family:'Segoe UI'; font-size:10pt; }
            QFrame#card { background:#101a2a; border:1px solid #263a55; border-radius:12px; }
            QLabel#sectionTitle { background:transparent; color:#f3f7fc; font-size:13pt; font-weight:700; }
            QTabBar::tab { background:#1a2940; color:#b5c5d9; padding:10px 18px; margin-right:4px; border-radius:7px; font-weight:600; }
            QTabBar::tab:selected { background:#35d1b5; color:#071923; }
            QPushButton { background:#1a2940; border:1px solid #38506e; border-radius:8px; padding:9px 11px; font-weight:600; }
            QPushButton:hover, QPushButton:focus { border:2px solid #f5c969; background:#243853; }
            QPushButton:pressed { background:#35d1b5; color:#071923; }
            QPushButton[role="selected"] { border:3px solid #35d1b5; background:#17463f; }
            QPushButton[role="danger"] { background:#982c3b; border-color:#ef6575; color:white; }
            QPushButton[role="primary"] { background:#168a78; border-color:#35d1b5; color:white; }
            QLineEdit, QTextEdit, QComboBox { background:#121c2b; border:1px solid #38506e; border-radius:7px; padding:7px 9px; selection-background-color:#168a78; }
            QCheckBox { spacing:7px; }
            QProgressBar { background:#1a2940; border:1px solid #38506e; border-radius:5px; text-align:center; min-height:14px; }
            QProgressBar::chunk { background:#35d1b5; border-radius:4px; }
            QStatusBar { background:#121c2b; color:#b5c5d9; }
            QScrollArea { background:transparent; border:none; }
            QScrollBar:vertical { background:#0b1220; width:12px; margin:2px; }
            QScrollBar::handle:vertical { background:#38506e; border-radius:5px; min-height:28px; }
            QSlider::groove:horizontal { height:7px; background:#243853; border-radius:3px; }
            QSlider::handle:horizontal { background:#35d1b5; width:18px; margin:-6px 0; border-radius:9px; }
        """)
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(16, 14, 16, 10)
        root.setSpacing(9)

        header = QHBoxLayout()
        tagline = QLabel("Giao tiếp và truy cập máy tính · xử lý tại thiết bị")
        tagline.setStyleSheet("color:#a8b8cc")
        header.addWidget(tagline, 1)
        self.mode_label = QLabel()
        self.mode_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.mode_label.setMinimumWidth(260)
        header.addWidget(self.mode_label)
        self.mini_hud_button = QPushButton("Thu gọn thanh nổi")
        self.mini_hud_button.setToolTip("Thu cửa sổ chính thành thanh điều khiển nổi, luôn nổi trên các ứng dụng khác")
        self.mini_hud_button.clicked.connect(
            lambda _checked=False: self._minimize_to_hud("top_right"))
        header.addWidget(self.mini_hud_button)
        root.addLayout(header)

        controls = QVBoxLayout()
        controls.setSpacing(5)
        device_row = QHBoxLayout(); device_row.setSpacing(8)
        self.camera_select = QComboBox()
        self.camera_select.addItems([str(i) for i in range(6)])
        self.camera_select.setCurrentText(str(self._camera_cfg.get("index", 0)))
        self.camera_select.currentTextChanged.connect(self._change_camera)
        device_row.addWidget(QLabel("Camera")); self.camera_select.setMaximumWidth(82); device_row.addWidget(self.camera_select)
        self.camera_toggle = QCheckBox("Bật webcam")
        self.camera_toggle.setChecked(bool(self._system_cfg.get("webcam_enabled", True)))
        self.camera_toggle.toggled.connect(self._toggle_camera)
        device_row.addWidget(self.camera_toggle)
        self.stt_engine_select = QComboBox()
        self.stt_engine_select.addItem("Vosk · nhẹ", ("vosk", ""))
        self._whisper_model_options = discover_whisper_models(
            self.project_dir / "models", self._speech_cfg.get("whisper_model_dir"))
        for model_label, model_path in self._whisper_model_options:
            self.stt_engine_select.addItem(model_label, ("whisper", model_path))
        selected_index = 0
        configured_model = str(self._speech_cfg.get("whisper_model_dir", ""))
        for index in range(self.stt_engine_select.count()):
            item_engine, item_path = self.stt_engine_select.itemData(index)
            if item_engine != self._stt_engine:
                continue
            if item_engine == "vosk" or self._model_path_key(item_path) == self._model_path_key(configured_model):
                selected_index = index
                break
        self.stt_engine_select.setCurrentIndex(selected_index)
        self.stt_engine_select.currentIndexChanged.connect(self._change_stt_engine)
        device_row.addWidget(QLabel("Nhận dạng"))
        self.stt_engine_select.setMinimumWidth(145)
        self.stt_engine_select.setMaximumWidth(205)
        self.stt_engine_select.setToolTip("Chọn bộ nhận dạng và model Whisper/PhoWhisper đã có trên máy")
        device_row.addWidget(self.stt_engine_select)
        self.mic_device_select = QComboBox()
        self.mic_device_select.setMaximumWidth(155)
        self.mic_device_select.setMinimumContentsLength(12)
        self.mic_device_select.setToolTip("Chọn đúng micro đang dùng để tăng độ rõ khi nhận dạng giọng nói")
        self.mic_device_select.addItem("Micro mặc định", None)
        self._audio_input_devices: list[tuple[int, str]] = []
        try:
            import sounddevice as sd
            self._audio_input_devices = [
                (device_index, str(info["name"]))
                for device_index, info in enumerate(sd.query_devices())
                if int(info.get("max_input_channels", 0)) > 0
            ]
            for device_index, name in self._audio_input_devices:
                self.mic_device_select.addItem(f"{device_index}: {name}", device_index)
        except Exception:
            self.mic_device_select.setToolTip("Không tìm thấy thư viện hoặc micro; ứng dụng sẽ thử micro mặc định")
        selected_device = self._stt_args.get("input_device")
        selected_index = self.mic_device_select.findData(selected_device)
        self.mic_device_select.setCurrentIndex(selected_index if selected_index >= 0 else 0)
        self.mic_device_select.currentIndexChanged.connect(self._change_microphone_device)
        device_row.addWidget(self.mic_device_select)
        self.mic_toggle = QCheckBox("Micro")
        self.mic_toggle.setChecked(False)
        self.mic_toggle.toggled.connect(self._toggle_microphone)
        device_row.addWidget(self.mic_toggle)
        self.listen_test_toggle = QCheckBox("Nghe thử")
        self.listen_test_toggle.setChecked(self._voice_test_mode)
        self.listen_test_toggle.setToolTip("Hiện câu mà Vosk/Whisper nghe được nhưng không mở ứng dụng, click hoặc gõ chữ.")
        self.listen_test_toggle.toggled.connect(self._toggle_listen_test)
        device_row.addWidget(self.listen_test_toggle)
        controls.addLayout(device_row)
        status_row = QHBoxLayout(); status_row.setSpacing(10)
        self.mic_status = QLabel(self.stt.status)
        self.mic_status.setWordWrap(True)
        self.mic_status.setStyleSheet("color:#a8b8cc")
        self.mic_status.setMinimumWidth(0)
        status_row.addWidget(self.mic_status, 1)
        self.blind_toggle = QCheckBox("Đọc tên nút/ứng dụng")
        self.blind_toggle.setToolTip(
            "Đọc tên nút, ô nhập, mục và cửa sổ ứng dụng dưới con trỏ trên toàn Windows. "
            "Giữ con trỏ yên một chút để nghe; xử lý bằng UI Automation cục bộ.")
        self.blind_toggle.setChecked(bool(self._system_cfg.get("blind_mode", False)))
        self.blind_toggle.toggled.connect(self._toggle_blind_readout)
        status_row.addWidget(self.blind_toggle)
        self.gaze_dwell_toggle = QCheckBox("Giữ yên để click toàn màn hình")
        self.gaze_dwell_toggle.setToolTip(
            "Giữ con trỏ yên để click một lần tại vị trí đó; di chuyển ra xa để kích hoạt lần tiếp theo.")
        self.gaze_dwell_toggle.setChecked(bool(self._gaze_cfg.get("enable_gaze_dwell", False)))
        self.gaze_dwell_toggle.toggled.connect(self._set_gaze_dwell)
        status_row.addWidget(self.gaze_dwell_toggle)
        emergency = QPushButton("DỪNG KHẨN CẤP · ESC")
        emergency.setProperty("role", "danger")
        emergency.clicked.connect(self.emergency)
        emergency.setMinimumWidth(180)
        status_row.addWidget(emergency)
        controls.addLayout(status_row)
        root.addLayout(controls)

        body = QSplitter(Qt.Orientation.Horizontal)
        body.setChildrenCollapsible(False)
        body.setHandleWidth(8)
        camera_card = QFrame(); camera_card.setObjectName("card")
        left = QVBoxLayout(camera_card)
        left.setContentsMargins(12, 12, 12, 12); left.setSpacing(8)
        camera_heading = QLabel("Xem trực tiếp")
        camera_heading.setObjectName("sectionTitle")
        left.addWidget(camera_heading)
        self.camera_view = QLabel(self._vision_status)
        self.camera_view.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.camera_view.setMinimumSize(320, 220)
        self.camera_view.setStyleSheet("background:#050a12;border:1px solid #304764;border-radius:9px;color:#b5c5d9")
        left.addWidget(self.camera_view, 1)
        self.gesture_label = QLabel("Tay: chưa nhận diện")
        self.gesture_label.setStyleSheet("font-size:14pt;font-weight:700")
        left.addWidget(self.gesture_label)
        self.hold_bar = QProgressBar()
        self.hold_bar.setRange(0, 100)
        self.hold_bar.setFormat("Giữ cử chỉ · %p%")
        left.addWidget(self.hold_bar)
        self.cursor_label = QLabel("Con trỏ thử nghiệm · chờ bàn tay")
        left.addWidget(self.cursor_label)
        self.metrics_label = QLabel("FPS — · thời gian khung hình —")
        self.metrics_label.setStyleSheet("color:#a8b8cc")
        left.addWidget(self.metrics_label)
        right_card = QFrame(); right_card.setObjectName("card")
        right = QVBoxLayout(right_card)
        right.setContentsMargins(12, 12, 12, 12); right.setSpacing(8)
        controls_heading = QLabel("Điều khiển máy tính")
        controls_heading.setObjectName("sectionTitle")
        right.addWidget(controls_heading)
        self.system_page = self._make_system_page()
        right.addWidget(self.system_page, 1)
        self.response_label = QLabel("Sẵn sàng · điều khiển Windows thật đang bật")
        self.response_label.setObjectName("response")
        self.response_label.setWordWrap(True)
        self.response_label.setMinimumHeight(55)
        self.response_label.setStyleSheet("background:#121c2b;border:1px solid #2a3b55;border-radius:8px;padding:10px;font-size:13pt;font-weight:700")
        right.addWidget(self.response_label)
        self.module_status = QLabel(f"Nhận giọng nói: {self.stt.status} · Giọng đọc: {self.tts.status}")
        self.module_status.setWordWrap(True)
        self.module_status.setStyleSheet("color:#a8b8cc")
        right.addWidget(self.module_status)
        self.tts_test_button = QPushButton("Thử giọng đọc")
        self.tts_test_button.clicked.connect(self._test_tts)
        self.tts_test_button.setMaximumWidth(190)
        right.addWidget(self.tts_test_button)
        self.events = QTextEdit()
        self.events.setReadOnly(True)
        self.events.document().setMaximumBlockCount(500)
        self.events.setMaximumHeight(96)
        right.addWidget(self.events)
        body.addWidget(camera_card)
        body.addWidget(right_card)
        body.setStretchFactor(0, 5); body.setStretchFactor(1, 6)
        body.setSizes([650, 760])
        root.addWidget(body, 1)

        footer = QGridLayout()
        footer.setHorizontalSpacing(8); footer.setVerticalSpacing(6)
        self.input_mode = QComboBox()
        self.input_mode.addItem("Cử chỉ tay", "hand")
        self.input_mode.addItem("Lệnh thoại", "voice")
        self.input_mode.addItem("\u0110\u1ecdc ch\u00ednh t\u1ea3", "dictation")
        self.input_mode.addItem("Đầu, mắt & miệng", "gaze")
        saved_mode = self._speech_cfg.get("input_mode", "hand")
        saved_index = self.input_mode.findData(saved_mode)
        self.input_mode.setCurrentIndex(saved_index if saved_index >= 0 else 0)
        if saved_index < 0:
            self._speech_cfg["input_mode"] = self.input_mode.currentData()
        self.input_mode.currentIndexChanged.connect(self._input_mode_changed)
        mode_box = QWidget(); mode_layout = QHBoxLayout(mode_box)
        mode_layout.setContentsMargins(0, 0, 0, 0); mode_layout.setSpacing(6)
        mode_layout.addWidget(QLabel("Điều khiển")); mode_layout.addWidget(self.input_mode, 1)
        footer.addWidget(mode_box, 0, 0)
        live = QPushButton("BẬT CHUỘT WINDOWS THẬT")
        live.setProperty("role", "primary")
        live.clicked.connect(self._toggle_live)
        footer.addWidget(live, 0, 3)
        for column in (0, 3): footer.setColumnStretch(column, 1)
        self.live_button = live
        root.addLayout(footer)

        menu = self.menuBar().addMenu("Trợ giúp")
        about = QAction("Giới thiệu và quyền riêng tư", self)
        about.triggered.connect(self._show_about)
        menu.addAction(about)
        practice = QAction("Tập thử cử chỉ", self)
        practice.triggered.connect(self._show_practice)
        menu.addAction(practice)
        evaluation = QAction("Phiên đánh giá", self)
        evaluation.triggered.connect(self._show_evaluation)
        menu.addAction(evaluation)
        self.setStatusBar(QStatusBar())

    def _make_system_page(self) -> QWidget:
        """Keep everyday use and tuning in two compact top tabs."""
        tabs = QTabWidget()
        control = QWidget()
        layout = QVBoxLayout(control)
        layout.setContentsMargins(10, 10, 10, 10)
        guide = QLabel(
            "Điều khiển bằng tay: rê lòng bàn tay để di chuyển; gập ngón trỏ để click trái; "
            "gập ngón giữa để click phải; nắm tay rồi xòe để kéo và thả.\n\n"
            "Điều khiển bằng đầu: quay đầu để rê; nghiêng đầu để cuộn; há miệng ngắn để click trái.\n\n"
            "Dùng giọng nói để mở ứng dụng, tìm kiếm và bật hoặc tắt đọc dẫn đường. Nhấn ESC để dừng khẩn cấp.")
        guide.setWordWrap(True)
        guide.setStyleSheet("font-size:12pt;padding:12px;color:#d8e4f2")
        layout.addWidget(guide)
        layout.addStretch(1)
        tabs.addTab(control, "Điều khiển")
        tabs.addTab(self._make_calibration_page(), "Hiệu chỉnh")
        return tabs

    def _make_calibration_page(self) -> QWidget:
        page = QWidget(); page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea(); scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget(); layout = QVBoxLayout(content)
        layout.setContentsMargins(4, 4, 8, 4); layout.setSpacing(9)
        calibration_actions = QHBoxLayout()
        hand_calibration = QPushButton("Hiệu chỉnh tay · 5 giây")
        hand_calibration.clicked.connect(self.start_calibration)
        calibration_actions.addWidget(hand_calibration)
        head_calibration = QPushButton("Căn chỉnh hướng đầu")
        head_calibration.clicked.connect(self._request_gaze_calibration)
        calibration_actions.addWidget(head_calibration)
        restore = QPushButton("Khôi phục mặc định tối ưu")
        restore.clicked.connect(self._restore_optimized_defaults)
        calibration_actions.addWidget(restore)
        layout.addLayout(calibration_actions)

        self.precision_toggle = QPushButton("")
        self.precision_toggle.setCheckable(True)
        self.precision_toggle.setChecked(self._precision_forced)
        self._update_precision_button()
        self.precision_toggle.toggled.connect(self._precision_button_toggled)
        layout.addWidget(self.precision_toggle)

        break_row = QHBoxLayout()
        interval_min = int(round(self.break_reminder.interval_sec / 60.))
        self.break_reminder_toggle = QCheckBox(f"Nhắc nghỉ sau mỗi {interval_min} phút điều khiển")
        self.break_reminder_toggle.setChecked(self.break_reminder.enabled)
        self.break_reminder_toggle.toggled.connect(self._set_break_reminder_enabled)
        break_row.addWidget(self.break_reminder_toggle, 1)
        reset_break = QPushButton("Đặt lại bộ đếm")
        reset_break.clicked.connect(self._reset_break_reminder)
        break_row.addWidget(reset_break)
        layout.addLayout(break_row)
        self.break_status_label = QLabel("Thời gian hoạt động: 0 phút")
        self.break_status_label.setStyleSheet("color:#a8b8cc")
        layout.addWidget(self.break_status_label)

        tuning = QGridLayout()
        self.tuning_labels: dict[str, QLabel] = {}
        self.tuning_sliders: dict[str, QSlider] = {}
        for row, (key, label, minimum, maximum, scale, default) in enumerate((
            ("cursor_zone_percent", "Vùng điều khiển", 50, 100, 1, 88),
            ("cursor_sensitivity", "Độ nhạy", 6, 20, 10, 10),
            ("cursor_speed", "Tốc độ theo tay", 1, 9, 10, 5),
        )):
            value = round(float(self._system_cfg.get(key, default / scale)) * scale)
            title = QLabel(); slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(minimum, maximum); slider.setValue(max(minimum, min(maximum, value)))
            self.tuning_labels[key] = title
            self.tuning_sliders[key] = slider
            self._set_tuning_label(key, label, slider.value(), scale)
            slider.valueChanged.connect(lambda v, k=key, n=label, s=scale: self._set_tuning_label(k, n, v, s))
            slider.sliderReleased.connect(self._save_tuning)
            tuning.addWidget(title, row, 0); tuning.addWidget(slider, row, 1)
        tuning.setHorizontalSpacing(12); tuning.setVerticalSpacing(7)
        tuning.setColumnMinimumWidth(0, 150); tuning.setColumnStretch(1, 1)
        layout.addLayout(tuning)

        filter_row = QHBoxLayout()
        filter_row.addWidget(QLabel("Bộ lọc con trỏ"))
        self.cursor_filter_select = QComboBox()
        self.cursor_filter_select.addItem("One Euro · mượt thông minh", "one_euro")
        self.cursor_filter_select.addItem("EMA · cổ điển", "ema")
        filter_index = self.cursor_filter_select.findData(self.cursor_filter_mode)
        self.cursor_filter_select.setCurrentIndex(filter_index if filter_index >= 0 else 1)
        self.cursor_filter_select.currentIndexChanged.connect(self._set_cursor_filter_mode)
        filter_row.addWidget(self.cursor_filter_select, 1)
        layout.addLayout(filter_row)

        roll_side = QHBoxLayout()
        roll_side.addWidget(QLabel("Hướng nghiêng cuộn lên"))
        self.head_tilt_up_side = QComboBox()
        self.head_tilt_up_side.addItems(["Nghiêng trái", "Nghiêng phải"])
        self.head_tilt_up_side.setCurrentIndex(0 if int(self._gaze_cfg.get("head_tilt_up_sign", 1)) >= 0 else 1)
        self.head_tilt_up_side.currentIndexChanged.connect(self._set_head_tilt_up_side)
        roll_side.addWidget(self.head_tilt_up_side)
        layout.addLayout(roll_side)
        layout.addWidget(QLabel("Hiệu chỉnh con trỏ bằng đầu · thay đổi áp dụng ngay"))
        gaze_tuning = QGridLayout()
        self.gaze_tuning_labels: dict[str, QLabel] = {}
        sensitivity_value = round(float(self._gaze_cfg.get("gaze_sensitivity", 1.7)) * 10)
        self.gaze_sensitivity_slider = QSlider(Qt.Orientation.Horizontal)
        self.gaze_sensitivity_slider.setRange(5, 30)
        self.gaze_sensitivity_slider.setValue(max(5, min(30, sensitivity_value)))
        self.gaze_tuning_labels["sensitivity"] = QLabel()
        self._set_gaze_tuning_label("sensitivity", self.gaze_sensitivity_slider.value())
        self.gaze_sensitivity_slider.valueChanged.connect(lambda value: self._set_gaze_tuning_label("sensitivity", value))
        self.gaze_sensitivity_slider.sliderReleased.connect(self._save_tuning)
        gaze_tuning.addWidget(self.gaze_tuning_labels["sensitivity"], 0, 0)
        gaze_tuning.addWidget(self.gaze_sensitivity_slider, 0, 1)

        smooth_value = round((.5 - float(self._gaze_cfg.get("gaze_smoothing", .18))) / .045 + 1)
        self.gaze_smoothing_slider = QSlider(Qt.Orientation.Horizontal)
        self.gaze_smoothing_slider.setRange(1, 10)
        self.gaze_smoothing_slider.setValue(max(1, min(10, smooth_value)))
        self.gaze_tuning_labels["smoothing"] = QLabel()
        self._set_gaze_tuning_label("smoothing", self.gaze_smoothing_slider.value())
        self.gaze_smoothing_slider.valueChanged.connect(lambda value: self._set_gaze_tuning_label("smoothing", value))
        self.gaze_smoothing_slider.sliderReleased.connect(self._save_tuning)
        gaze_tuning.addWidget(self.gaze_tuning_labels["smoothing"], 1, 0)
        gaze_tuning.addWidget(self.gaze_smoothing_slider, 1, 1)
        deadzone_value = round(float(self._gaze_cfg.get("gaze_deadzone", .035)) * 1000)
        self.gaze_deadzone_slider = QSlider(Qt.Orientation.Horizontal)
        self.gaze_deadzone_slider.setRange(0, 120)
        self.gaze_deadzone_slider.setValue(max(0, min(120, deadzone_value)))
        self.gaze_tuning_labels["deadzone"] = QLabel()
        self._set_gaze_tuning_label("deadzone", self.gaze_deadzone_slider.value())
        self.gaze_deadzone_slider.valueChanged.connect(lambda value: self._set_gaze_tuning_label("deadzone", value))
        self.gaze_deadzone_slider.sliderReleased.connect(self._save_tuning)
        self.gaze_deadzone_slider.setToolTip("Tăng để bỏ rung nhỏ; giảm nếu con trỏ khó bắt đầu di chuyển.")
        gaze_tuning.addWidget(self.gaze_tuning_labels["deadzone"], 2, 0)
        gaze_tuning.addWidget(self.gaze_deadzone_slider, 2, 1)
        gaze_tuning.setHorizontalSpacing(12); gaze_tuning.setVerticalSpacing(7)
        gaze_tuning.setColumnMinimumWidth(0, 170); gaze_tuning.setColumnStretch(1, 1)
        layout.addLayout(gaze_tuning)
        note = QLabel("Điều khiển Windows thật đang bật. Micro tự nghe khi mở ứng dụng; có thể tạm dừng bằng nút micro. Nhấn ESC để dừng khẩn cấp.")
        note.setWordWrap(True); note.setStyleSheet("color:#f5c969")
        layout.addWidget(note)
        gestures = QLabel("Đầu & mắt: quay đầu để rê · nghiêng trái/phải để cuộn lên/xuống · nháy một mắt có chủ đích để click phải · há miệng ngắn click trái, há lâu kéo/thả. Nhấn ESC để dừng khẩn cấp.")
        gestures.setWordWrap(True); gestures.setStyleSheet("color:#a8b8cc")
        layout.addWidget(gestures)
        content.setMinimumWidth(0)
        scroll.setWidget(content)
        page_layout.addWidget(scroll)
        return page

    def _restore_optimized_defaults(self) -> None:
        """Restore comfortable cursor defaults without changing speech settings."""
        self._system_cfg.update({
            "cursor_zone_percent": 100.0, "cursor_sensitivity": 1.0,
            "cursor_speed": .70, "hand_cursor_deadzone": .003,
            "hand_active_roi": {"x_min": .16, "x_max": .84, "y_min": .22, "y_max": .78},
            "tracking_grace_sec": .16, "tracking_timeout_sec": 1.5,
            "precision_slowdown_enabled": True, "precision_mode_enabled": True,
            "precision_slowdown_factor": .45, "precision_radius_px": 180.0,
            "precision_attraction_radius_px": 42.0,
            "precision_attraction_strength": .12,
            "precision_exit_delay_sec": .25,
            "precision_attraction_max_step_px": 9.0,
            "precision_max_slow_step_px": 55.0,
        })
        self._gaze_cfg.update({"gaze_sensitivity": 1.3, "gaze_smoothing": .185,
                               "gaze_deadzone": .025})
        self._vision_cfg.update({"smoothing": "one_euro", "one_euro_min_cutoff": 1.0,
                                 "one_euro_beta": .08, "one_euro_d_cutoff": 1.0,
                                 "ema_alpha": .28})
        self.tuning_sliders["cursor_zone_percent"].setValue(100)
        self.tuning_sliders["cursor_sensitivity"].setValue(10)
        self.tuning_sliders["cursor_speed"].setValue(7)
        self._set_tuning_label("cursor_zone_percent", "Vùng điều khiển", 100, 1)
        self._set_tuning_label("cursor_sensitivity", "Độ nhạy", 10, 10)
        self._set_tuning_label("cursor_speed", "Tốc độ theo tay", 7, 10)
        self.cursor_filter_select.setCurrentIndex(self.cursor_filter_select.findData("one_euro"))
        self.gaze_sensitivity_slider.setValue(13)
        self.gaze_smoothing_slider.setValue(round((.5 - .185) / .045 + 1))
        self.gaze_deadzone_slider.setValue(25)
        self.gaze_cursor.configure(smoothing=.185, sensitivity=1.3, deadzone=.025)
        self.gaze_cursor.set_filter_mode(
            "one_euro", min_cutoff=1.0, beta=.08, d_cutoff=1.0)
        self.cursor_filter_mode = "one_euro"
        self.cursor_x = self._make_cursor_filter("one_euro")
        self.cursor_y = self._make_cursor_filter("one_euro")
        self.precision_cursor.slowdown_factor = .45
        self.precision_cursor.radius_px = 180.0
        self.precision_cursor.attraction_radius_px = 42.0
        self.precision_cursor.attraction_strength = .12
        self.precision_cursor.exit_delay_sec = .25
        self.precision_cursor.attraction_max_step_px = 9.0
        self.precision_cursor.enabled = True
        self.precision_cursor.max_slow_step_px = 55.0
        self._precision_forced = True
        self.precision_toggle.blockSignals(True)
        self.precision_toggle.setChecked(True)
        self.precision_toggle.blockSignals(False)
        self._update_precision_button()
        self._save_tuning()
        self._event("Đã khôi phục mặc định tối ưu cho điều khiển tay và đầu")

    def _set_tuning_label(self, key: str, label: str, value: int, scale: int) -> None:
        self.tuning_labels[key].setText(f"{label} · {value / scale:.2f}" if scale != 1 else f"{label} · {value}%")
        self._system_cfg[key] = value / scale
        if key == "cursor_zone_percent":
            # A smaller selected region makes the same hand motion cover more
            # screen while keeping camera-edge margins safe.
            factor = max(.5, min(1., float(value) / 100.))
            half_x, half_y = .34 * factor, .28 * factor
            self._system_cfg["hand_active_roi"] = {
                "x_min": .5 - half_x, "x_max": .5 + half_x,
                "y_min": .5 - half_y, "y_max": .5 + half_y,
            }

    def _make_cursor_filter(self, mode: str) -> EMAFilter | OneEuroFilter:
        """Create the configured local smoother for one cursor coordinate."""
        if str(mode).casefold() == "one_euro":
            return OneEuroFilter(
                float(self._vision_cfg.get("one_euro_min_cutoff", 1.0)),
                float(self._vision_cfg.get("one_euro_beta", .08)),
                float(self._vision_cfg.get("one_euro_d_cutoff", 1.0)),
            )
        return EMAFilter(float(self._vision_cfg.get("ema_alpha", .28)))

    def _set_cursor_filter_mode(self, _index: int) -> None:
        """Switch hand and gaze smoothing live, retaining the gaze calibration."""
        if not hasattr(self, "cursor_filter_select"):
            return
        mode = str(self.cursor_filter_select.currentData() or "ema")
        self.cursor_filter_mode = mode
        self._vision_cfg["smoothing"] = mode
        self.cursor_x = self._make_cursor_filter(mode)
        self.cursor_y = self._make_cursor_filter(mode)
        self.gaze_cursor.set_filter_mode(
            mode,
            min_cutoff=float(self._vision_cfg.get("one_euro_min_cutoff", 1.0)),
            beta=float(self._vision_cfg.get("one_euro_beta", .08)),
            d_cutoff=float(self._vision_cfg.get("one_euro_d_cutoff", 1.0)),
        )
        self._save_config()
        label = "One Euro · mượt thông minh" if mode == "one_euro" else "EMA · cổ điển"
        self._event(f"Đã đổi bộ lọc con trỏ: {label}")

    def _on_vision_status_changed(self, status: str) -> None:
        """Present worker camera status without touching the camera from the UI."""
        self._vision_status = status
        self.statusBar().showMessage(status)
        image, _data, _current_status = self.vision_worker.latest()
        if image is None:
            self.camera_view.setText(status)

    def _save_tuning(self) -> None:
        if self.gaze_cursor.filter_mode == "one_euro":
            self._vision_cfg["one_euro_min_cutoff"] = self.gaze_cursor.one_euro_min_cutoff
        self._save_config()

    def _update_precision_button(self) -> None:
        if hasattr(self, "precision_toggle"):
            self.precision_toggle.setText(
                "Giảm tốc toàn vùng: BẬT" if self._precision_forced else "Giảm tốc toàn vùng: TẮT"
            )

    def _precision_button_toggled(self, enabled: bool) -> None:
        self._set_precision_mode(enabled)

    def _set_precision_mode(self, enabled: bool) -> None:
        """Set an optional global slow mode; target-aware slowing remains available."""
        self._precision_forced = bool(enabled)
        self._system_cfg["precision_mode_enabled"] = self._precision_forced
        if hasattr(self, "precision_toggle") and self.precision_toggle.isChecked() != self._precision_forced:
            self.precision_toggle.blockSignals(True)
            self.precision_toggle.setChecked(self._precision_forced)
            self.precision_toggle.blockSignals(False)
        self._update_precision_button()
        message = "Đã bật giảm tốc con trỏ toàn vùng" if enabled else "Đã tắt giảm tốc toàn vùng; vẫn tự chậm gần nút"
        self._event(message)
        self._speak(message)
        self._save_config()

    def _set_break_reminder_enabled(self, enabled: bool) -> None:
        self.break_reminder.set_enabled(enabled, time.monotonic())
        self._accessibility_cfg["break_reminder_enabled"] = bool(enabled)
        message = "Đã bật nhắc nghỉ ngơi" if enabled else "Đã tắt nhắc nghỉ ngơi"
        self._event(message)
        self._speak(message)
        self._save_config()

    def _reset_break_reminder(self) -> None:
        self.break_reminder.reset(time.monotonic())
        self._event("Đã đặt lại bộ đếm thời gian điều khiển")
        self._speak("Đã đặt lại bộ đếm nghỉ ngơi")

    def _update_break_reminder(self, active: bool, now: float) -> None:
        if self.break_reminder.update(active, now):
            message = "Bạn đã điều khiển liên tục một lúc. Hãy nghỉ mắt, thả lỏng vai và thư giãn cổ nếu thấy mỏi nhé."
            self._event("Nhắc nghỉ ngơi · " + message)
            self._speak(message)
        if now - self._break_status_at >= 1.0 and hasattr(self, "break_status_label"):
            self._break_status_at = now
            if not self.break_reminder.enabled:
                self.break_status_label.setText("Nhắc nghỉ ngơi đang tắt")
            else:
                used = int(self.break_reminder.elapsed_sec // 60)
                self.break_status_label.setText(f"Thời gian điều khiển có thao tác: {used} phút")

    def _precision_targets(self, now: float, area: Any) -> list[tuple[float, float]]:
        """Cache visible in-app button centers in screen pixel coordinates."""
        if now - self._precision_targets_cache_at < .2:
            return self._precision_targets_cache
        targets: list[tuple[float, float]] = []
        for widget in self.findChildren(QWidget):
            if not widget.isVisible() or not widget.isEnabled() or widget.width() <= 0 or widget.height() <= 0:
                continue
            centers: list[QPoint] = []
            if isinstance(widget, (QPushButton, QComboBox, QCheckBox, QSlider)):
                centers.append(widget.rect().center())
            elif isinstance(widget, QTabBar):
                centers.extend(widget.tabRect(i).center() for i in range(widget.count()))
            for center in centers:
                point = widget.mapToGlobal(center)
                x, y = point.x() - area.x(), point.y() - area.y()
                if 0 <= x < area.width() and 0 <= y < area.height():
                    targets.append((float(x), float(y)))
        self._precision_targets_cache = targets
        self._precision_targets_cache_at = now
        return targets

    def _move_pointer_precisely(self, x: float, y: float, now: float) -> bool:
        """Apply target-aware precision in screen pixels before routing the pointer."""
        if self.controller.paused or self.controller.stopped:
            return False
        screen = QApplication.primaryScreen()
        if screen is None:
            self.controller.move_pointer(x, y)
            return False
        area = screen.geometry()
        width, height = max(2, area.width()), max(2, area.height())
        current = (self.controller.virtual_cursor[0] * (width - 1),
                   self.controller.virtual_cursor[1] * (height - 1))
        desired = (max(0., min(1., x)) * (width - 1),
                   max(0., min(1., y)) * (height - 1))
        result = self.precision_cursor.update(
            current, desired, self._precision_targets(now, area), now, self._precision_forced,
        )
        px = max(0., min(width - 1., result.x))
        py = max(0., min(height - 1., result.y))
        self._precision_last_slowed = result.slowed
        self._precision_last_attracted = result.attracted
        self._precision_last_factor = result.factor
        moved = math.dist(current, (px, py)) >= .75
        if moved:
            self.controller.move_pointer(px / (width - 1), py / (height - 1))
            self._precision_interaction = True
        return moved

    def _precision_suffix(self) -> str:
        if self._precision_last_attracted:
            return " · hút nhẹ"
        if self._precision_last_slowed:
            return f" · giảm tốc {round(self._precision_last_factor * 100)}%"
        return ""

    def _set_head_tilt_up_side(self, index: int) -> None:
        sign = 1 if index == 0 else -1
        self._gaze_cfg["head_tilt_up_sign"] = sign
        self.head_gestures.roll_up_sign = sign
        self.head_gestures.reset()
        self._save_config()
        message = "Đã đổi hướng nghiêng cuộn lên"
        self._event(message)
        if self.blind_toggle.isChecked(): self._speak(message)

    def _set_gaze_tuning_label(self, kind: str, value: int) -> None:
        if kind == "sensitivity":
            sensitivity = value / 10.0
            self._gaze_cfg["gaze_sensitivity"] = sensitivity
            self.gaze_tuning_labels[kind].setText(f"Độ nhạy quay đầu · {sensitivity:.1f}")
            self.gaze_cursor.configure(sensitivity=sensitivity)
        elif kind == "smoothing":
            # A higher slider value means more smoothing: lower EMA alpha
            # gives a steadier pointer but takes longer to reach the target.
            smoothing = max(.08, min(.5, .5 - (value - 1) * .045))
            self._gaze_cfg["gaze_smoothing"] = smoothing
            self.gaze_tuning_labels[kind].setText(f"Chống rung · {value}/10")
            self.gaze_cursor.configure(smoothing=smoothing)
        else:
            deadzone = value / 1000.0
            self._gaze_cfg["gaze_deadzone"] = deadzone
            self.gaze_tuning_labels[kind].setText(f"Vùng chống rung · {deadzone:.3f}")
            self.gaze_cursor.configure(deadzone=deadzone)

    def _setup_shortcuts(self) -> None:
        self._esc_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        self._esc_shortcut.setContext(Qt.ShortcutContext.ApplicationShortcut)
        self._esc_shortcut.activated.connect(self.emergency)

    def _event(self, message: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        self.events.append(f"{stamp}  {message}")
        self.response_label.setText(message)
        self.statusBar().showMessage(message, 5000)
        self._sync_mini_hud()

    def _speak(self, text: str) -> bool:
        return self.tts.speak(text, replace=True)

    def _toggle_blind_readout(self, enabled: bool) -> None:
        """Toggle screen-wide hover descriptions for controls and app windows."""
        self._system_cfg["blind_mode"] = bool(enabled)
        self._pending_system_hover = ""
        active = bool(enabled and self._accessibility_cfg.get("system_hover_readout_enabled", True))
        self.system_hover_reader.set_enabled(active)
        message = ("Đã bật đọc tên mục dưới con trỏ trên toàn máy tính"
                   if active else "Đã tắt đọc tự động dưới con trỏ")
        self._voice_feedback(message)
        self._save_config()

    def _read_pointer_once(self) -> None:
        """Request a one-shot accessible description without enabling continuous reading."""
        widget = QApplication.widgetAt(QCursor.pos())
        if widget is not None and (
                widget is self or self.isAncestorOf(widget)
                or (hasattr(self, "mini_hud") and self.mini_hud.isAncestorOf(widget))):
            _target, description = self._describe_local_control(widget, QCursor.pos())
            if description:
                self._on_current_pointer_announcement(description)
                return
        self.system_hover_reader.read_current_once()

    def _on_current_pointer_announcement(self, text: str) -> None:
        """Present and speak a one-shot pointer description, independent of hover mode."""
        description = str(text).strip() or "Không đọc được mục dưới con trỏ hiện tại"
        self.response_label.setText(description)
        self._voice_feedback(description)

    def _system_hover_candidate_changed(self, text: str) -> None:
        """Discard a pending label if the pointer has moved to another target."""
        self._system_hover_candidate = str(text)
        self._pending_system_hover = ""

    def _queue_system_hover_announcement(self, text: str) -> None:
        """Keep only the latest stable target while local speech is busy."""
        if text and text == self._system_hover_candidate:
            self._pending_system_hover = text

    def _on_system_focus_announcement(self, text: str) -> None:
        """Read newly focused external controls while screen guidance is enabled."""
        if text and self.blind_toggle.isChecked():
            self.response_label.setText(text)
            self._announce_guidance(text, force=True)

    def _system_hover_status(self, message: str) -> None:
        """Show UI Automation availability without interrupting the user."""
        if not self._closed:
            self.statusBar().showMessage(message, 7000)
            if "không đọc được" in message.casefold() or "thiếu ui automation" in message.casefold():
                self.response_label.setText("Đọc dẫn đường: " + message)
                if self.blind_toggle.isChecked():
                    self._announce_guidance(message)

    def _announce_guidance(self, text: str, now: float | None = None,
                           force: bool = False) -> bool:
        """Speak navigation guidance only when it is stable and not a rapid repeat."""
        if not self.blind_toggle.isChecked() or self.controller.paused or self.controller.stopped:
            return False
        current = time.monotonic() if now is None else float(now)
        if not self.guidance_gate.allow(text, current, force=force):
            return False
        self._speak(text)
        return True

    def _face_feedback(self, message: str, always_speak: bool = False) -> None:
        """Play a local confirmation tone and queue optional speech feedback."""
        try:
            QApplication.beep()
        except Exception:
            pass
        if always_speak or self.blind_toggle.isChecked():
            self._speak(message)

    def _save_config(self) -> None:
        try:
            import yaml
            path = self.data_dir / "config" / "settings.yaml"; path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(yaml.safe_dump(self.cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
        except Exception as exc: self._event("Không lưu được cài đặt: " + str(exc))

    def _set_gaze_dwell(self, enabled: bool) -> None:
        self._gaze_cfg["enable_gaze_dwell"] = bool(enabled)
        if not enabled:
            self._reset_spatial_dwell()
        self._save_config()
        self._event("Đã bật click toàn màn hình bằng giữ yên" if enabled else "Đã tắt click bằng giữ yên")

    def _reset_spatial_dwell(self) -> None:
        """Clear global dwell state and hide its click-through indicator."""
        self.spatial_dwell.reset()
        self._dwell_state = DwellState(False, 0., False, None)
        if hasattr(self, "dwell_overlay"):
            self.dwell_overlay.hide()

    def _tracking_is_recent(self, now: float) -> bool:
        if not self._last_tracking_active or self._last_tracking_at is None:
            return False
        timeout = max(.1, float(self._vision_cfg.get("tracking_timeout_sec", 1.5)))
        return now - self._last_tracking_at <= timeout

    def _update_spatial_dwell(self, now: float, tracking_active: bool) -> None:
        """Run the system-wide dwell timer and click once when it completes."""
        mode = self.input_mode.currentData()
        enabled = (self.gaze_dwell_toggle.isChecked() and tracking_active
                   and mode in {"hand", "gaze"}
                   and self._calibration_started is None
                   and not self.controller.paused and not self.controller.stopped
                   and not getattr(self.controller, "_mouse_held", False))
        if not enabled:
            self._reset_spatial_dwell()
            return
        screen = QApplication.primaryScreen()
        if screen is None:
            self._reset_spatial_dwell()
            return
        area = screen.geometry()
        x = area.left() + round(self.controller.virtual_cursor[0] * (area.width() - 1))
        y = area.top() + round(self.controller.virtual_cursor[1] * (area.height() - 1))
        state = self.spatial_dwell.update((x, y), now, enabled=True)
        self._dwell_state = state
        self.dwell_overlay.update_ring(x, y, state.progress, state.active)
        if state.triggered:
            self._precision_interaction = True
            self._activate_focus_or(self.controller.click_left, "Giữ yên · click trái")
            self._event("Giữ yên · click trái")
            self._face_feedback("Giữ yên · click trái")

    def _sync_mini_hud(self) -> None:
        """Refresh the compact bar only while it is visible."""
        if not hasattr(self, "mini_hud") or not self.mini_hud.isVisible():
            return
        progress = (round(self._dwell_state.progress * 100)
                    if self.gaze_dwell_toggle.isChecked() and self._dwell_state.active
                    else self.hold_bar.value())
        self.mini_hud.sync_state(
            self.mode_label.text(), getattr(self, "_mode_color", "#176b3a"),
            self.input_mode.currentData(), progress,
            self.response_label.text() or self.gesture_label.text(),
            self.gaze_dwell_toggle.isChecked(),
            self.blind_toggle.isChecked(),
        )

    def _minimize_to_hud(self, corner: str | bool = "top_right") -> None:
        """Hide the main window and show its non-activating floating controller."""
        if not isinstance(corner, str):
            corner = "top_right"
        screen = QApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            if corner == "top_right":
                x = area.right() - self.mini_hud.width() - 12
                y = area.top() + 12
            else:
                x = area.left() + 12
                y = area.top() + 12
            x = max(area.left(), min(x, area.right() - self.mini_hud.width() + 1))
            y = max(area.top(), min(y, area.bottom() - self.mini_hud.height() + 1))
            self.mini_hud.move(x, y)
        self._sync_mini_hud()
        self.hide()
        self.mini_hud.show()
        self.mini_hud.raise_()
        self._sync_mini_hud()

    def _expand_from_hud(self) -> None:
        self.mini_hud.hide()
        self.show()
        self.raise_()
        self.activateWindow()

    def _select_input_mode(self, mode: str) -> None:
        index = self.input_mode.findData(mode)
        if index >= 0 and index != self.input_mode.currentIndex():
            self.input_mode.setCurrentIndex(index)
        self._sync_mini_hud()

    def _action(self, callback: Any, label: str) -> None:
        if self.controller.paused or self.controller.stopped: return
        self._time_action(callback)
        message = self.controller.last_action or label
        self._event(message)
        if self.blind_toggle.isChecked(): self._speak(message)

    def _activate_focus_or(self, callback: Any, label: str) -> None:
        """In safe mode, activate the Qt button under the simulated pointer."""
        widget = self._focused_widget
        if not self.controller.live and widget is not None and widget.isEnabled():
            started = time.perf_counter()
            widget.click()
            self._last_latency = (time.perf_counter() - started) * 1000
            message = "Đã chọn: " + widget.text()
            self._event(message)
            if self.blind_toggle.isChecked(): self._speak(message)
            return
        self._action(callback, label)

    def _update_virtual_focus(self, x: float, y: float, now: float, allow_dwell: bool = True) -> None:
        """Map normalized virtual desktop coordinates to an app button and dwell state."""
        if self.controller.paused or self.controller.stopped:
            return
        screen = QApplication.primaryScreen()
        if screen is None: return
        area = screen.geometry()
        point = QPoint(area.left() + round(x * (area.width() - 1)), area.top() + round(y * (area.height() - 1)))
        target = QApplication.widgetAt(point)
        readable, description = self._describe_local_control(target, point)
        if readable is not self._hovered_control or description != self._hovered_control_description:
            self._hovered_control = readable
            self._hovered_control_description = description
            self._hovered_control_announced = ""
            self._hovered_control_since = now
        delay = float(self._accessibility_cfg.get("hover_read_delay_sec", .55))
        if (readable is not None and description and description != self._hovered_control_announced
                and now - self._hovered_control_since >= delay):
            if self._announce_guidance(description, now):
                self._hovered_control_announced = description
        button = target if isinstance(target, QPushButton) else None
        if button is not self._focused_widget:
            if self._focused_widget is not None:
                self._focused_widget.setProperty("role", "button")
                self._focused_widget.style().unpolish(self._focused_widget); self._focused_widget.style().polish(self._focused_widget)
            self._focused_widget = button
            self._hover_announced_widget = None
            self._focus_started = now
            if button is not None:
                button.setProperty("role", "selected")
                button.style().unpolish(button); button.style().polish(button)
        dwell = float(self._vision_cfg.get("dwell_sec", 1.2))
        if allow_dwell and not self.controller.stopped and not self.controller.paused and button is not None and now - self._focus_started >= dwell:
            self._focus_started = now + 3600.0  # Activate once; moving away rearms dwell.
            button.click()
            self._precision_interaction = True
            message = "Đã chọn " + (button.text().strip() or "nút đang được trỏ")
            self._event(message)
            if self.blind_toggle.isChecked(): self._speak(message)

    def _update_local_hover_readout(self, point: QPoint, now: float) -> None:
        """Announce a stable in-app control under the virtual or physical pointer."""
        target = QApplication.widgetAt(point)
        readable, description = self._describe_local_control(target, point)
        if readable is not self._hovered_control or description != self._hovered_control_description:
            self._hovered_control = readable
            self._hovered_control_description = description
            self._hovered_control_announced = ""
            self._hovered_control_since = now
        delay = float(self._accessibility_cfg.get("hover_read_delay_sec", .35))
        if (readable is not None and description and description != self._hovered_control_announced
                and now - self._hovered_control_since >= delay):
            if self._announce_guidance(description, now):
                self._hovered_control_announced = description

    def _time_action(self, callback: Any, *args: Any, **kwargs: Any) -> Any:
        """Run one input action and save its execution latency for telemetry."""
        started = time.perf_counter()
        result = callback(*args, **kwargs)
        self._last_latency = (time.perf_counter() - started) * 1000
        return result

    @staticmethod
    def _describe_local_control(target: QWidget | None, global_point: QPoint) -> tuple[QWidget | None, str]:
        """Build a short local readout for Qt controls and visible search text."""
        current = target
        for _ in range(7):
            if current is None:
                break
            name = (current.accessibleName() or current.accessibleDescription() or "").strip()
            if isinstance(current, QPushButton):
                text = name or current.text().strip()
                return current, f"Nút {text}" if text else "Không đọc được tên nút này"
            if isinstance(current, QCheckBox):
                text = name or current.text().strip()
                if text:
                    state = "đang bật" if current.isChecked() else "đang tắt"
                    return current, f"{text}, {state}"
                return current, "Không đọc được tên ô chọn này"
            if isinstance(current, QComboBox):
                text = name or current.currentText().strip()
                return current, f"Danh sách {text}" if text else "Không đọc được tên danh sách này"
            if isinstance(current, QLineEdit):
                text = name or current.placeholderText().strip()
                label = f"Ô nhập {text}" if text else "Ô nhập liệu"
                if current.echoMode() == QLineEdit.EchoMode.Normal:
                    content = " ".join(current.text().split())
                    if content:
                        if len(content) > 80:
                            content = content[:79].rstrip() + "…"
                        label += f", nội dung: {content}"
                return current, label
            if isinstance(current, QSlider):
                text = name or current.toolTip().strip()
                return current, f"Thanh điều chỉnh {text}" if text else "Thanh điều chỉnh"
            if isinstance(current, QTabBar):
                text = name
                if not text:
                    local = current.mapFromGlobal(global_point)
                    tab_index = current.tabAt(local)
                    text = current.tabText(tab_index).strip() if tab_index >= 0 else ""
                return current, f"Tab {text}" if text else "Không đọc được tên tab này"
            current = current.parentWidget()
        return None, ""

    def _toggle_live(self) -> None:
        if not self.controller.live:
            mode = self.input_mode.currentData()
            gaze_mode = mode == "gaze"
            answer = QMessageBox.warning(self, "Bật điều khiển Windows thật?",
                "Từ lúc này, app có thể điều khiển Windows thật. Nếu chưa thấy tay/mặt, con trỏ sẽ đứng yên và tự tiếp tục khi nhận lại tín hiệu. Bạn cũng có thể nói ‘tắt chuột thật’. Nhấn ESC để dừng khẩn cấp.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel)
            if answer != QMessageBox.StandardButton.Yes: return
            if not self.controller.set_live(True): QMessageBox.warning(self, "Không bật được", self.controller.last_action)
            else:
                self.controller.capture_external_foreground()
                last_tracking = self._last_face_seen if gaze_mode else self._last_seen
                waiting = mode not in {"voice", "dictation"} and (last_tracking is None or time.monotonic() - last_tracking > 1.)
                self._event("Điều khiển thật đã bật · đang chờ nhận khuôn mặt" if waiting and gaze_mode else
                            "Điều khiển thật đã bật · đang chờ nhận bàn tay" if waiting else
                            "Đã bật điều khiển Windows thật")
                self._update_mode()
        else:
            self.controller.set_live(False); self._event("Đã trở về chế độ thử nghiệm an toàn")
        self._update_mode()

    def emergency(self) -> None:
        self._release_transient_inputs()
        self.stt.stop(); self.mic_toggle.blockSignals(True); self.mic_toggle.setChecked(False); self.mic_toggle.blockSignals(False)
        self.mouth_trigger.reset(); self.eye_trigger.reset()
        self.controller.emergency_stop()
        self._pending_system_hover = ""
        self._update_mode(); self._event("DỪNG KHẨN CẤP · đã ngắt điều khiển thật")

    def _release_transient_inputs(self) -> None:
        """Clear held mouse state and gesture latches before changing input mode."""
        self._reset_spatial_dwell()
        self._last_tracking_active = False
        self._last_tracking_at = None
        self._hand_tracking_grace.reset(); self._face_tracking_grace.reset()
        self._last_seen = self._last_face_seen = None
        release_transient_inputs(self.controller, self.mouth_mapper)
        self.mouth_trigger.reset(); self.eye_trigger.reset(); self.head_gestures.reset()
        self.recognizer.update(None, time.monotonic())
        self.router.dispatch(None, self._toggle_gesture, time.monotonic())
        self._last_gesture = None

    def _update_mode(self) -> None:
        if self.controller.stopped: text, color = "ĐÃ DỪNG · AN TOÀN", "#982c3b"
        elif self.controller.paused: text, color = "ĐANG TẠM KHÓA", "#8a4b08"
        elif self.controller.live and self.input_mode.currentData() == "gaze" and self._face_tracking_lost_active:
            text, color = "LIVE · ĐANG CHỜ KHUÔN MẶT", "#a12636"
        elif self.controller.live and self.input_mode.currentData() == "hand" and self._hand_tracking_lost_active:
            text, color = "LIVE · ĐANG CHỜ BÀN TAY", "#a12636"
        elif self.controller.live: text, color = "ĐANG ĐIỀU KHIỂN THẬT", "#a12636"
        else: text, color = "CHẾ ĐỘ THỬ NGHIỆM AN TOÀN", "#176b3a"
        self.mode_label.setText(text)
        self._mode_color = color
        self.mode_label.setStyleSheet(f"font-size:12pt;font-weight:800;background:{color};border-radius:7px;padding:9px")
        self.live_button.setText("TẮT CHUỘT WINDOWS THẬT" if self.controller.live else "BẬT CHUỘT WINDOWS THẬT")
        self._sync_mini_hud()

    def _toggle_camera(self, enabled: bool) -> None:
        if not enabled and self.controller.live: self.emergency()
        self._system_cfg["webcam_enabled"] = enabled
        self._last_seen = self._last_face_seen = None
        self._hand_tracking_grace.reset(); self._face_tracking_grace.reset()
        self._last_vision_timestamp = None
        self.vision_worker.reconfigure(
            int(self.camera_select.currentText()), int(self._camera_cfg.get("width", 640)),
            int(self._camera_cfg.get("height", 480)), enabled,
        )
        self._camera_cfg["enabled"] = enabled
        self._save_config()
        self._event("Đang cập nhật webcam…")

    def _change_camera(self, text: str) -> None:
        if not text: return
        if self.controller.live: self.emergency()
        self._camera_cfg["index"] = int(text)
        self._last_seen = self._last_face_seen = None
        self._hand_tracking_grace.reset(); self._face_tracking_grace.reset()
        self._last_vision_timestamp = None
        self.vision_worker.reconfigure(
            int(text), int(self._camera_cfg.get("width", 640)),
            int(self._camera_cfg.get("height", 480)), self.camera_toggle.isChecked(),
        )
        self._save_config()
        self._event("Đang đổi webcam…")

    def _model_path_key(self, model_path: str | Path | None) -> str:
        """Normalize a configured or project-relative model path for comparisons."""
        raw = str(model_path or "").strip()
        if not raw:
            return ""
        path = Path(raw).expanduser()
        if not path.is_absolute():
            path = self.project_dir / path
        return os.path.normcase(str(path.resolve()))

    def _create_stt(self, engine: str, model_path: str | None = None):
        """Create the selected offline recognizer using local model paths only."""
        if engine == "whisper":
            from src.speech.whisper_offline import OfflineWhisperSTT
            whisper_config = dict(self._speech_cfg.get("whisper", {}))
            whisper_config["input_device"] = self._stt_args.get("input_device")
            configured_path = model_path or self._stt_args.get(
                "whisper_model_dir", "models/whisper-small-ct2")
            resolved_path = Path(configured_path).expanduser()
            if not resolved_path.is_absolute():
                resolved_path = self.project_dir / resolved_path
            return OfflineWhisperSTT(
                str(resolved_path),
                whisper_config,
            )
        return OfflineSTT(
            self._stt_args.get("vosk_model_dir", "models/vosk-vi"),
            input_device=self._stt_args.get("input_device"),
        )

    def _change_microphone_device(self, _index: int) -> None:
        """Restart local recognition on the selected input device."""
        if not hasattr(self, "mic_toggle"):
            return
        listening = self.mic_toggle.isChecked()
        self.stt.stop()
        self._stt_args["input_device"] = self.mic_device_select.currentData()
        self._speech_cfg["input_device"] = self._stt_args["input_device"]
        self.stt = self._create_stt(self._stt_engine)
        if getattr(self, "_tts_active", False):
            self.stt.set_suspended(True, float(self._speech_cfg.get("tts_echo_tail_sec", .65)))
        if listening:
            self.stt.start(self._speech_bridge.transcript.emit)
        self.mic_status.setText(self.stt.status)
        self._event("Đã đổi micro nhận giọng nói")
        self._save_config()

    def _set_stt_suspended(self, active: bool) -> None:
        """Keep the selected recognizer from transcribing the app's own TTS."""
        self._tts_active = active
        if hasattr(self, "stt"):
            self.stt.set_suspended(active, float(self._speech_cfg.get("tts_echo_tail_sec", .65)))

    def _change_stt_engine(self, _index: int) -> None:
        """Switch engine/model without overlapping microphone streams."""
        selection = self.stt_engine_select.currentData()
        if isinstance(selection, tuple) and len(selection) == 2:
            engine, model_path = str(selection[0]), str(selection[1])
        else:
            engine, model_path = str(selection or "vosk"), ""
        current_model = str(self._speech_cfg.get("whisper_model_dir", ""))
        same_model = (engine != "whisper" or
                      self._model_path_key(model_path) == self._model_path_key(current_model))
        if engine == self._stt_engine and same_model:
            return
        listening = self.mic_toggle.isChecked()
        self.stt.stop()
        self._stt_engine = engine
        self._speech_cfg["stt_engine"] = engine
        if engine == "whisper" and model_path:
            self._speech_cfg["whisper_model_dir"] = model_path
            resolved_path = Path(model_path).expanduser()
            if not resolved_path.is_absolute():
                resolved_path = self.project_dir / resolved_path
            self._stt_args["whisper_model_dir"] = str(resolved_path)
        self.stt = self._create_stt(engine, model_path if engine == "whisper" else None)
        if getattr(self, "_tts_active", False):
            self.stt.set_suspended(True, float(self._speech_cfg.get("tts_echo_tail_sec", .65)))
        if listening:
            self.stt.start(self._speech_bridge.transcript.emit)
        self.mic_status.setText(self.stt.status)
        self._event(f"Đã chuyển bộ nhận dạng sang {self.stt_engine_select.currentText()}")
        self._save_config()

    def _toggle_microphone(self, enabled: bool) -> None:
        """Start or stop the local recognizer and keep its UI mode synchronized."""
        self._system_cfg["microphone_enabled"] = enabled
        if enabled:
            current_mode = str(self.input_mode.currentData() or "hand")
            # In hand/face modes, keep the mic as a command-only channel so
            # the user can switch modes back by voice without touching UI.
            if current_mode not in {"hand", "gaze"}:
                target_mode = mode_when_microphone_enabled(current_mode)
                if target_mode != current_mode:
                    index = self.input_mode.findData("voice")
                    if index >= 0:
                        self.input_mode.setCurrentIndex(index)
            self.stt.start(self._speech_bridge.transcript.emit)
        else: self.stt.stop()
        self.mic_toggle.setText("Tạm dừng micro" if enabled else "Bật micro")
        self.mic_status.setText(self.stt.status)
        self._event(self.stt.status if enabled else "Micro đã tạm dừng")
        self._save_config()

    def _input_mode_changed(self, _index: int) -> None:
        mode = self.input_mode.currentData()
        self._release_transient_inputs()
        self._hand_tracking_lost_active = False
        self._face_tracking_lost_active = False
        self.precision_cursor.reset()
        self._speech_cfg["input_mode"] = mode
        self._gaze_cfg["enabled"] = mode == "gaze"
        if mode in {"voice", "dictation"} and not self.mic_toggle.isChecked():
            self.mic_toggle.setChecked(True)
            if "đang nghe" not in self.stt.status.lower():
                self._event("Micro chưa sẵn sàng · " + self.stt.status)
        # If the mic was deliberately enabled, retain it in hand/face modes
        # as a restricted voice command channel for changing modes and pausing.
        if mode == "voice" and not self._suppress_mode_feedback:
            self._voice_feedback("Chế độ lệnh thoại")
        elif mode == "dictation" and not self._suppress_mode_feedback:
            self._voice_feedback("\u0110\u1ecdc ch\u00ednh t\u1ea3 v\u00e0o \u1ee9ng d\u1ee5ng \u0111ang focus")
        if mode == "gaze":
            self._face_calibration_pending = self.gaze_cursor.center is None
            self._gaze_calibration_samples.clear()
            self._speak("Chế độ điều khiển bằng đầu, mắt và miệng. Quay đầu rê, nháy một mắt click phải, nghiêng đầu để cuộn.")
            self._event("Đã bật chế độ đầu, mắt và miệng · giữ khuôn mặt trong khung")
        else:
            self.mouth_trigger.reset(); self.eye_trigger.reset()
        self._update_mode()
        self._sync_mini_hud()
        self._save_config()

    def _request_gaze_calibration(self) -> None:
        index = self.input_mode.findData("gaze")
        if index >= 0 and self.input_mode.currentIndex() != index:
            self.input_mode.setCurrentIndex(index)
        self._face_calibration_pending = True
        self._face_reacquire_pending = False
        self._gaze_calibration_samples.clear()
        self._event("Đang căn chỉnh · nhìn thẳng tự nhiên và giữ yên khoảng nửa giây")
        if self.blind_toggle.isChecked(): self._speak("Nhìn thẳng tự nhiên và giữ yên để căn chỉnh")

    def _toggle_listen_test(self, enabled: bool) -> None:
        """Show recognition results without allowing them to trigger actions."""
        self._voice_test_mode = bool(enabled)
        self._speech_cfg["listen_test_mode"] = self._voice_test_mode
        if enabled and not self.mic_toggle.isChecked():
            self.mic_toggle.setChecked(True)
        message = ("Đã bật nghe thử · câu nhận dạng chỉ hiển thị, không thực thi"
                   if enabled else "Đã tắt nghe thử · trở về xử lý lệnh theo chế độ hiện tại")
        self._event(message)
        self._save_config()

    def _on_transcript(self, text: str) -> None:
        """Handle system commands or dictate into the focused external application."""
        text = str(text).strip()
        if not text or self.controller.stopped:
            return
        text = apply_asr_corrections(text, self._speech_cfg.get("asr_corrections"))
        if self._voice_test_mode:
            message = f"Nghe thử · nhận được: {text}"
            self._event(message)
            if self.blind_toggle.isChecked():
                self._announce_guidance(message)
            return
        action = self.voice_router.resolve(text)
        mode = self.input_mode.currentData()
        if action in {"blind_read_on", "blind_read_off"}:
            enabled = action == "blind_read_on"
            if self.blind_toggle.isChecked() == enabled:
                self._voice_feedback("Đọc tự động dưới con trỏ đang bật" if enabled else
                                     "Đọc tự động dưới con trỏ đang tắt")
            else:
                self.blind_toggle.setChecked(enabled)
            return
        if action == "read_pointer":
            self._event("Đang đọc mục dưới con trỏ")
            self._read_pointer_once()
            return
        if action == "live_off":
            if self.controller.live:
                self._release_transient_inputs()
                self.controller.set_live(False)
                self._update_mode()
                self._voice_feedback("Đã tắt chuột thật. Micro vẫn nghe lệnh.")
            else:
                self._voice_feedback("Chuột thật đang tắt")
            return
        if action == "live_on":
            if self.controller.live:
                self._voice_feedback("Chuột thật đã bật")
                return
            if self.controller.set_live(True):
                self.controller.capture_external_foreground()
                self._update_mode()
                mode = self.input_mode.currentData()
                last_tracking = self._last_face_seen if mode == "gaze" else self._last_seen
                waiting = mode in {"hand", "gaze"} and (last_tracking is None or time.monotonic() - last_tracking > 1.)
                self._voice_feedback("Chuột thật đã bật · đang chờ nhận khuôn mặt" if waiting and mode == "gaze" else
                                     "Chuột thật đã bật · đang chờ nhận bàn tay" if waiting and mode == "hand" else
                                     "Chuột thật đã bật")
            else:
                self._voice_feedback("Không bật được chuột thật: " + self.controller.last_action)
            return
        if action in {"dwell_on", "dwell_off"}:
            enabled = action == "dwell_on"
            self.gaze_dwell_toggle.setChecked(enabled)
            self._voice_feedback("Đã bật giữ yên để click" if enabled else
                                 "Đã tắt giữ yên để click. Bạn có thể nghỉ con trỏ để đọc")
            return
        if action in {"hud_minimize", "hud_expand"}:
            if action == "hud_minimize":
                self._minimize_to_hud()
                self._voice_feedback("Đã thu gọn cửa sổ chính. Thanh điều khiển nổi vẫn hiển thị")
            else:
                self._expand_from_hud()
                self._voice_feedback("Đã mở rộng cửa sổ chính")
            return
        if action == "cancel" and self.mic_toggle.isChecked():
            self._cancel_voice_request()
            return
        if self.controller.paused:
            self._event("Không thực hiện lệnh vì điều khiển đang tạm khóa. Hãy mở khóa trước.")
            if self.blind_toggle.isChecked():
                self._speak("Đang tạm khóa. Lệnh chưa được thực hiện")
            return
        if not self.mic_toggle.isChecked():
            return
        if mode in {"hand", "gaze"}:
            allowed = {"shutdown", "confirm_shutdown", "cancel_shutdown"}
            target_id = VoiceCommandRouter.resolve_target(text, self.voice_targets)
            if action not in allowed and target_id is None:
                message = f"Đã nghe ‘{text}’ nhưng chế độ {mode} chỉ nhận lệnh mở ứng dụng và lệnh an toàn. Hãy chuyển sang Lệnh thoại để dùng lệnh khác."
                self._event(message)
                if self.blind_toggle.isChecked(): self._speak(message)
                return
            if target_id is not None:
                self._event("Lời nói: " + text)
                self._open_voice_target(target_id)
                return
        elif mode not in {"voice", "dictation"}:
            return
        self._event("Lời nói: " + text)
        if action == "shutdown":
            self._request_shutdown()
            return
        if action == "confirm_shutdown":
            self._confirm_shutdown(text)
            return
        if action == "cancel_shutdown":
            self._cancel_shutdown()
            return
        if mode == "dictation":
            if self._handle_dictation_control(action, text):
                return
            self._append_dictation(text)
            return
        if action == "message_focus":
            keys = self._speech_cfg.get("voice_shortcuts", {}).get("message_focus", ["tab"])
            if self.controller.live:
                self._time_action(self.controller.hotkey, *[str(key) for key in keys])
            self._set_dictation_mode("Đã chuyển tới vùng soạn tin nhắn. Hãy đọc nội dung")
            return
        if action == "contact_search":
            self._enter_search(shortcut_name="contact_search")
            return
        if not channel_accepts("voice", "voice", paused=self.controller.paused,
                               stopped=self.controller.stopped):
            return
        if action is None:
            target_id = VoiceCommandRouter.resolve_target(text, self.voice_targets)
            if target_id is not None:
                self._open_voice_target(target_id); return
            query = VoiceCommandRouter.search_query(text)
            if query:
                self._enter_search(query); return
            message = f"Đã nghe ‘{text}’ nhưng chưa khớp lệnh. Thử nói ngắn như: mở Google, tìm kiếm, chọn, cuộn xuống hoặc hủy."
            self._event(message)
            if self.blind_toggle.isChecked():
                self._speak(message)
            return
        if action in {"delete", "clear", "space"}:
            self._voice_feedback("Chức năng gõ chữ trong app đã được gỡ bỏ")
            return
        if action == "newline":
            self._action(lambda: self.controller.press_key("enter"), "Xuống dòng")
        elif action == "search_submit":
            self._action(lambda: self.controller.press_key("enter"), "Đã gửi tìm kiếm")
        elif action in {"precision_on", "precision_off"}:
            self._set_precision_mode(action == "precision_on")
        elif action in {"next", "scroll_down"}:
            self._action(self.controller.scroll_down, "Cuộn xuống")
        elif action in {"previous", "scroll_up"}:
            self._action(self.controller.scroll_up, "Cuộn lên")
        elif action in {"select", "click_left"}:
            self._activate_focus_or(self.controller.click_left, "Click trái")
        elif action == "click_right":
            self._activate_focus_or(self.controller.click_right, "Click phải")
        elif action == "double_click":
            self._activate_focus_or(self.controller.double_click, "Nháy đúp")
        elif action == "drag_start":
            self._time_action(self.controller.mouse_down)
            self._voice_feedback(self._voice_command_confirmation(action))
        elif action == "drop":
            self._time_action(self.controller.mouse_up)
            self._voice_feedback(self._voice_command_confirmation(action))
        elif action == "switch_window":
            self._action(lambda: self.controller.hotkey("alt", "tab"), "Chuyển cửa sổ")
        elif action == "new_document":
            if self.controller.live:
                self._time_action(self.controller.hotkey, "ctrl", "n")
            self._voice_feedback("Đã yêu cầu tạo tài liệu mới")
        elif action == "read":
            self._read_compose()
        elif action == "search_focus":
            self._enter_search()
        elif action == "search_in_page":
            self._enter_search(shortcut_name="search_in_page")
        elif action == "editor_focus":
            self._set_dictation_mode("Đã sẵn sàng đọc chính tả vào ứng dụng đang mở")
        elif action == "start_dictation":
            self._set_dictation_mode("Đã bật đọc chính tả. Hãy nói nội dung cần nhập")
        elif action == "stop_dictation":
            self._set_voice_mode("Đã chuyển về lệnh thoại")
        else:
            self._voice_feedback(self._voice_command_confirmation(action))

    def _voice_command_confirmation(self, action: str) -> str:
        """Return a concise confirmation for a supported system action."""
        messages = {
            "next": "Đã cuộn xuống", "previous": "Đã cuộn lên",
            "scroll_down": "Đã cuộn xuống", "scroll_up": "Đã cuộn lên",
            "select": "Đã click trái", "click_left": "Đã click trái",
            "click_right": "Đã click phải", "double_click": "Đã nháy đúp",
            "drag_start": "Đã bắt đầu kéo", "drop": "Đã thả chuột",
            "switch_window": "Đã chuyển cửa sổ",
        }
        return messages.get(action, "Đã thực hiện lệnh")

    def _voice_feedback(self, message: str) -> None:
        """Show and speak a local Vietnamese command result."""
        self._event(message)
        if not self._speak(message):
            self._event("Không gửi được câu xác nhận sang bộ giọng đọc")

    def _test_tts(self) -> None:
        """Play a short sample so the user can verify their local audio output."""
        self._voice_feedback("Đây là giọng đọc của Project. Nếu bạn nghe thấy câu này, giọng đọc đang hoạt động.")

    def _append_dictation(self, transcript: str, *, confirm: bool = True) -> bool:
        """Send recognized Vietnamese text to the currently focused Windows field."""
        from src.speech.voice_commands import join_dictation
        text = join_dictation(self._compose, transcript)
        if not text:
            return False
        self._compose += text
        entered = False
        if self.controller.live:
            entered = bool(self._time_action(self.controller.type_text, text))
            if entered:
                self._external_text_sent += text
        if confirm:
            preview = " ".join(text.split())
            if len(preview) > 80:
                preview = preview[:79].rstrip() + "…"
            if entered:
                self._voice_feedback(f"Đã nhập: {preview}")
            elif self.controller.live:
                self._voice_feedback("Không thể nhập văn bản vào ô đang focus")
            else:
                self._voice_feedback(f"Đang thử nghiệm an toàn, đã nhận: {preview}")
        return entered

    def _type_text(self, text: str) -> None:
        """Send a dictated edit token to the focused application in LIVE mode."""
        self._compose += text
        if self.controller.live and self._time_action(self.controller.type_text, text):
            self._external_text_sent += text

    def _edit_compose(self, clear: bool) -> None:
        """Edit local dictation state and clear focused text without blocking Qt."""
        removed = len(self._compose) if clear else min(1, len(self._compose))
        self._compose = "" if clear else self._compose[:-1]
        count = len(self._external_text_sent) if clear else min(removed, len(self._external_text_sent))
        self._external_text_sent = "" if clear else self._external_text_sent[:-count] if count else self._external_text_sent
        if not (self.controller.live and count):
            self._voice_feedback("\u0110\u00e3 x\u00f3a v\u0103n b\u1ea3n" if clear else "\u0110\u00e3 x\u00f3a m\u1ed9t k\u00fd t\u1ef1")
            return

        remaining = [count]

        def erase_chunk() -> None:
            if not self.controller.live:
                self._event("\u0110\u00e3 d\u1eebng x\u00f3a khi ch\u1ebf \u0111\u1ed9 \u0111i\u1ec1u khi\u1ec3n th\u1eadt k\u1ebft th\u00fac")
                return
            sent = 0
            started = time.perf_counter()
            for _ in range(min(32, remaining[0])):
                if not self.controller.live or not self.controller.press_key("backspace"):
                    break
                sent += 1
            remaining[0] -= sent
            self._last_latency = (time.perf_counter() - started) * 1000
            if remaining[0] and self.controller.live:
                QTimer.singleShot(0, erase_chunk)
            elif remaining[0] == 0:
                self._voice_feedback("\u0110\u00e3 x\u00f3a v\u0103n b\u1ea3n" if clear else "\u0110\u00e3 x\u00f3a m\u1ed9t k\u00fd t\u1ef1")

        QTimer.singleShot(0, erase_chunk)

    def _read_compose(self) -> None:
        """Read the dictated text or the most recent visible status."""
        text = self._compose.strip() or self.response_label.text().strip()
        if text:
            self._speak(text)
            self._event("Đang đọc nội dung hiện tại")

    def _keyboard_key(self, key: str) -> None:
        """Send editing keys from voice commands; no keyboard window is created."""
        if key == "space": self._type_text(" ")
        elif key == "backspace": self._edit_compose(False)
        elif key == "enter":
            if self.controller.live: self.controller.press_key("enter")
            self._compose += "\n"

    def _handle_dictation_control(self, action: str | None, _text: str) -> bool:
        """Handle explicit edit commands while leaving other utterances as dictation."""
        if action == "start_dictation":
            self._set_dictation_mode("Đang đọc chính tả")
        elif action == "stop_dictation":
            self._set_voice_mode("Đã chuyển về lệnh thoại")
        elif action == "delete": self._edit_compose(False)
        elif action == "clear": self._edit_compose(True)
        elif action == "space": self._type_text(" ")
        elif action == "newline":
            self._keyboard_key("enter"); self._voice_feedback("Đã xuống dòng")
        elif action == "read": self._read_compose()
        elif action == "search_submit":
            if self.controller.live: self.controller.press_key("enter")
            self._voice_feedback("Đã gửi tìm kiếm")
        else: return False
        return True

    def _set_dictation_mode(self, confirmation: str) -> None:
        index = self.input_mode.findData("dictation")
        if index >= 0:
            self._suppress_mode_feedback = True
            self.input_mode.setCurrentIndex(index)
            self._suppress_mode_feedback = False
        self._voice_feedback(confirmation)

    def _set_voice_mode(self, confirmation: str) -> None:
        index = self.input_mode.findData("voice")
        if index >= 0:
            self._suppress_mode_feedback = True
            self.input_mode.setCurrentIndex(index)
            self._suppress_mode_feedback = False
        self._voice_feedback(confirmation)

    def _enter_search(self, query: str = "", shortcut_name: str = "search_focus") -> None:
        """Focus a browser field and wait briefly before sending an optional query."""
        previous_mode = self.input_mode.currentData()
        defaults = ["ctrl", "f"] if shortcut_name == "search_in_page" else ["ctrl", "l"]
        keys = self._speech_cfg.get("voice_shortcuts", {}).get(shortcut_name, defaults)
        if self.controller.live:
            self._time_action(self.controller.hotkey, *[str(key) for key in keys])
        self._search_active = True
        if not query:
            self._set_dictation_mode("\u0110\u00e3 v\u00e0o \u00f4 t\u00ecm ki\u1ebfm. H\u00e3y \u0111\u1ecdc ch\u00ednh t\u1ea3 t\u1eeb kh\u00f3a")
            return

        self._set_dictation_mode("\u0110\u00e3 nh\u1eadn t\u1eeb kh\u00f3a t\u00ecm ki\u1ebfm")
        def send_query() -> None:
            if self.controller.stopped or self.controller.paused:
                self._search_active = False
                return
            entered = self._append_dictation(query, confirm=False)
            if self.controller.live and entered:
                self._time_action(self.controller.press_key, "enter")
            self._search_active = False
            if previous_mode == "voice":
                index = self.input_mode.findData("voice")
                if index >= 0 and self.input_mode.currentIndex() != index:
                    self._suppress_mode_feedback = True
                    self.input_mode.setCurrentIndex(index)
                    self._suppress_mode_feedback = False
            preview = " ".join(query.split())
            if len(preview) > 80:
                preview = preview[:79].rstrip() + "…"
            if self.controller.live and entered:
                self._voice_feedback(f"Đã tìm kiếm: {preview}")
            elif self.controller.live:
                self._voice_feedback("Không thể nhập từ khóa tìm kiếm")
            else:
                self._voice_feedback(f"Đang thử nghiệm an toàn, từ khóa: {preview}")

        QTimer.singleShot(150, send_query)

    def _open_voice_target(self, target_id: str) -> None:
        """Open a configured app/site and speak the completed result."""
        target = self.voice_targets.get(target_id, {})
        if self.controller.live:
            self.controller.clear_external_foreground()
        success, message = self._time_action(open_voice_target, target, live=self.controller.live)
        # Always announce open results, independently of the blind-guidance toggle.
        # _voice_feedback updates the visible status and queues speech on the TTS worker.
        self._voice_feedback(message)
        if success and self.controller.live and self.isVisible():
            self._minimize_to_hud("top_right")
            QTimer.singleShot(350, self.mini_hud.raise_)

    def _request_shutdown(self) -> None:
        """Require a second explicit voice command before scheduling Windows shutdown."""
        self._shutdown_confirmation_deadline = time.monotonic() + 20.0
        self._voice_feedback("Bạn vừa yêu cầu tắt máy. Nói xác nhận tắt máy trong 20 giây để tiếp tục, hoặc nói hủy tắt máy")

    def _confirm_shutdown(self, transcript: str) -> None:
        """Accept only the exact confirmation phrase and schedule a cancellable shutdown."""
        from src.speech.voice_commands import normalize_vietnamese
        if normalize_vietnamese(transcript) != normalize_vietnamese("xác nhận tắt máy"):
            self._voice_feedback("Câu xác nhận chưa chính xác. Máy chưa tắt")
            return
        if time.monotonic() > self._shutdown_confirmation_deadline:
            self._shutdown_confirmation_deadline = 0.0
            self._voice_feedback("Yêu cầu đã hết hạn. Máy chưa tắt")
            return
        self._shutdown_confirmation_deadline = 0.0
        if not self.controller.live:
            self._voice_feedback("Đang thử nghiệm an toàn. Chỉ mô phỏng yêu cầu tắt máy")
            return
        try:
            # Windows gives the user 30 seconds to cancel with the voice command below.
            subprocess.run(["shutdown", "/s", "/t", "30"], check=True,
                           capture_output=True, text=True, timeout=5,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self._shutdown_scheduled = True
            self._voice_feedback("Máy sẽ tắt sau 30 giây. Nói hủy tắt máy để dừng")
        except (OSError, subprocess.SubprocessError) as exc:
            self._voice_feedback(f"Không thể lên lịch tắt máy: {exc}")

    def _cancel_shutdown(self) -> None:
        """Cancel a pending Windows shutdown, if one exists."""
        self._shutdown_confirmation_deadline = 0.0
        if not self._shutdown_scheduled:
            self._voice_feedback("Đã hủy yêu cầu tắt máy")
            return
        if not self.controller.live:
            self._voice_feedback("Đã hủy mô phỏng yêu cầu tắt máy")
            self._shutdown_scheduled = False
            return
        try:
            subprocess.run(["shutdown", "/a"], check=True, capture_output=True,
                           text=True, timeout=5,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self._shutdown_scheduled = False
            self._voice_feedback("Đã hủy tắt máy")
        except (OSError, subprocess.SubprocessError) as exc:
            self._voice_feedback(f"Không có lệnh tắt máy đang chờ, hoặc không thể hủy: {exc}")

    def _cancel_voice_request(self) -> None:
        """Cancel pending voice actions, scheduled shutdown, or dictation mode."""
        if self._shutdown_confirmation_deadline > 0 or self._shutdown_scheduled:
            self._cancel_shutdown()
        elif self.input_mode.currentData() == "dictation":
            self._set_voice_mode("Đã hủy đọc chính tả, chuyển về lệnh thoại")
        else:
            self._voice_feedback("Đã hủy. Không có thao tác nào đang chờ")

    def _toggle_gesture(self, action: str) -> None:
        """Route hand gestures to system controls, not removed AAC pages."""
        if self.controller.paused or self.controller.stopped:
            return
        if action in {"next_card", "scroll_down"}:
            self.controller.scroll_down()
        elif action in {"previous_card", "scroll_up"}:
            self.controller.scroll_up()
        elif action in {"confirm_card", "click_left"}:
            self._activate_focus_or(self.controller.click_left, "Click trái")
        elif action in {"speak_card", "read_compose"}:
            self._speak(self.response_label.text())
        elif action == "click_right":
            self._activate_focus_or(self.controller.click_right, "Click phải")
        elif action == "double_click":
            self._activate_focus_or(self.controller.double_click, "Nháy đúp")
        elif action == "mouse_down":
            self._time_action(self.controller.mouse_down)
        elif action == "mouse_up":
            self._time_action(self.controller.mouse_up)
        if self.blind_toggle.isChecked():
            spoken = {
                "scroll_down": "Đã cuộn xuống", "scroll_up": "Đã cuộn lên",
                "click_left": "Đã click trái", "click_right": "Đã click phải",
                "double_click": "Đã nháy đúp", "mouse_down": "Đang giữ chuột để kéo",
                "mouse_up": "Đã thả chuột", "read_compose": "Đang đọc nội dung hiện tại",
                "speak_card": "Đang đọc nội dung hiện tại",
            }.get(action, "Đã thực hiện cử chỉ " + action.replace("_", " "))
            self._speak(spoken)

    def _handle_mouth_action(self, event_name: str) -> None:
        """Route a debounced mouth event through the shared safe action layer."""
        if self.controller.paused or self.controller.stopped:
            return
        action = self.mouth_mapper.map(event_name)
        if action is None:
            return
        self._precision_interaction = True
        if action == "click_left":
            self._activate_focus_or(self.controller.click_left, "Click trái bằng há miệng")
        elif action == "mouse_down":
            self.controller.mouse_down()
        elif action == "mouse_up":
            self.controller.mouse_up()
        elif action == "click_right":
            self._activate_focus_or(self.controller.click_right, "Click phải bằng há miệng")
        elif action in {"speak_card", "read_compose"}:
            self._speak(self.response_label.text())
        else:
            self._toggle_gesture(action)
        action_name = {
            "mouse_down": "Bắt đầu kéo · chuột trái đang giữ",
            "mouse_up": "Đã thả chuột",
            "click_left": "Click trái bằng há miệng",
        }.get(action, action.replace("_", " "))
        self._event(action_name)
        self._face_feedback(action_name, always_speak=action in {"mouse_down", "mouse_up"})

    def _update_face_control(self, features: FaceFeatures, now: float) -> None:
        """Move the virtual/real cursor and evaluate mouth activation when enabled."""
        if not self._face_features_reliable(features):
            self._gaze_calibration_samples.clear()
            if self._face_tracking_grace.expired(now):
                self._face_tracking_lost(now)
            self.gesture_label.setText("Tín hiệu khuôn mặt chưa ổn định · đang giữ con trỏ")
            return
        self._last_face_seen = now
        self._face_tracking_grace.mark_seen(now)
        if self._face_tracking_lost_active:
            self._face_tracking_lost_active = False
            self._update_mode()
            self._event("Đã nhận lại khuôn mặt · phiên LIVE vẫn bật")
            if self.blind_toggle.isChecked(): self._speak("Đã nhận lại khuôn mặt. Điều khiển tiếp tục")
        if self._face_calibration_pending or self._face_reacquire_pending:
            self._gaze_calibration_samples.append(features)
            needed = max(5, int(self._gaze_cfg.get("calibration_frames", 12)))
            if len(self._gaze_calibration_samples) < needed:
                self.gesture_label.setText(f"Căn chỉnh hướng đầu · giữ yên {len(self._gaze_calibration_samples)}/{needed} khung hình")
                return
            samples = self._gaze_calibration_samples[-needed:]
            features = FaceFeatures(**{
                name: statistics.median(getattr(sample, name) for sample in samples)
                for name in FaceFeatures.__dataclass_fields__
            })
            self._gaze_calibration_samples.clear()
            was_manual_calibration = self._face_calibration_pending
            self.gaze_cursor.calibrate(features)
            self.head_gestures.calibrate(features)
            self.eye_trigger.reset()
            self._face_calibration_pending = False
            self._face_reacquire_pending = False
            if was_manual_calibration:
                self._gaze_cfg["calibration_center"] = {
                    "gaze_x": features.gaze_x, "gaze_y": features.gaze_y,
                    "yaw": features.yaw, "pitch": features.pitch,
                }
                self._save_config()
                self._event("Đã căn chỉnh tâm nhìn từ nhiều khung hình ổn định")
                if self.blind_toggle.isChecked(): self._speak("Đã căn chỉnh tâm nhìn")
            else:
                self._event("Đã ổn định lại tâm đầu sau khi mất dấu")
        elif self.head_gestures.pitch_center is None:
            self.head_gestures.calibrate(features)

        head_event = None if self.controller.stopped else self.head_gestures.update(features, now)
        head_action = head_event_action(head_event)
        if head_event and not self.controller.paused:
            self._precision_interaction = True
            if head_action == "scroll_up":
                self._time_action(self.controller.scroll_up)
                message = "Nghiêng đầu · cuộn lên"
            else:
                self._time_action(self.controller.scroll_down)
                message = "Nghiêng đầu · cuộn xuống"
            self._event(message)
            if now - self._last_head_beep_at >= 1.5:
                self._face_feedback(message)
                self._last_head_beep_at = now
                self._last_head_speech_at = now
            elif self.blind_toggle.isChecked() and now - self._last_head_speech_at >= 2.0:
                self._speak(message)
                self._last_head_speech_at = now

        x, y = self.gaze_cursor.map(features, now)
        self._move_pointer_precisely(x, y, now)
        self._update_virtual_focus(*self.controller.virtual_cursor, now, allow_dwell=False)
        self.cursor_label.setText(f"Con trỏ theo hướng đầu · {self.controller.virtual_cursor[0]:.2f}, {self.controller.virtual_cursor[1]:.2f}{self._precision_suffix()}")
        self.gesture_label.setText(f"Đầu · yaw {features.yaw:+.2f} pitch {features.pitch:+.2f} · mắt EAR {features.ear_left:.2f}/{features.ear_right:.2f} · miệng MAR {features.mar:.2f}")
        if self.controller.paused or self.controller.stopped:
            self.mouth_trigger.reset()
            self.eye_trigger.reset()
            return
        eye_event = self.eye_trigger.update(features.ear_left, features.ear_right, now)
        if eye_event:
            self._precision_interaction = True
            self._time_action(self.controller.click_right)
            eye_message = "Nháy mắt có chủ đích · click phải"
            self._event(eye_message)
            self._face_feedback(eye_message)
        mouth_event = self.mouth_trigger.update(features.mar, now)
        if mouth_event:
            self._handle_mouth_action(mouth_event)

    @staticmethod
    def _face_features_reliable(features: FaceFeatures) -> bool:
        """Reject impossible landmark ratios so a bad frame cannot move or click."""
        values = tuple(getattr(features, name) for name in FaceFeatures.__dataclass_fields__)
        return (all(math.isfinite(float(value)) for value in values)
                and -.25 <= features.gaze_x <= 1.25
                and -.25 <= features.gaze_y <= 1.25
                and abs(features.yaw) <= .65
                and abs(features.pitch) <= 1.0
                and abs(features.roll) <= 1.5
                and 0.0 <= features.mar <= 1.5
                and 0.0 <= features.ear_left <= 1.0
                and 0.0 <= features.ear_right <= 1.0
                and 0.0 <= features.face_center_x <= 1.0
                and 0.0 <= features.face_center_y <= 1.0)

    def _hand_tracking_lost(self, now: float) -> None:
        """Handle the one true hand timeout; leave the LIVE session armed."""
        if self._hand_tracking_lost_active:
            return
        self.precision_cursor.reset()
        self.cursor_x.reset(); self.cursor_y.reset()
        self.recognizer.update(None, now)
        self._last_gesture = None
        if getattr(self.controller, "_mouse_held", False):
            self.controller.mouse_up(force=True)
        if self._focused_widget is not None:
            self._focused_widget.setProperty("role", "button")
            self._focused_widget.style().unpolish(self._focused_widget)
            self._focused_widget.style().polish(self._focused_widget)
            self._focused_widget = None
        self._hand_tracking_lost_active = True
        self.router.dispatch(None, self._toggle_gesture, now)
        message = "Mất bàn tay quá thời hạn an toàn · con trỏ đã đóng băng và chuột đang giữ đã được nhả"
        self.gesture_label.setText("Mất bàn tay · hãy đưa tay vào khung để tiếp tục")
        self.cursor_label.setText("Con trỏ đã dừng · chờ nhận lại bàn tay")
        self._event(message)
        if self.controller.live and self.blind_toggle.isChecked():
            self._speak("Mất bàn tay. Con trỏ đã dừng và chuột đang giữ đã được nhả")
        self._update_mode()

    def _face_tracking_lost(self, now: float) -> None:
        """Freeze pointer and release held input only after the safety timeout."""
        if self._face_tracking_lost_active:
            return
        self._reset_spatial_dwell()
        self.mouth_mapper.reset()
        if getattr(self.controller, "_mouse_held", False):
            self.controller.mouse_up(force=True)
        self.mouth_trigger.reset()
        self.eye_trigger.reset()
        self.head_gestures.reset()
        self.precision_cursor.reset()
        self.gaze_cursor.x_filter.reset(); self.gaze_cursor.y_filter.reset()
        self._face_reacquire_pending = True
        self.gesture_label.setText("Chưa thấy khuôn mặt · con trỏ giữ nguyên, đưa mặt vào khung để tiếp tục")
        if not self._face_tracking_lost_active:
            self._face_tracking_lost_active = True
            message = "Mất khuôn mặt · LIVE vẫn bật, con trỏ đã đóng băng và chuột đang giữ đã được nhả"
            self._event(message)
            if self.controller.live and self.blind_toggle.isChecked(): self._speak(message)
            self._update_mode()

    def start_calibration(self) -> None:
        self._reset_spatial_dwell()
        self._release_transient_inputs()
        self._calibration_started = time.monotonic(); self._calibration_ratios.clear(); self._calibration_lengths.clear()
        self._event("Hiệu chỉnh 5 giây · đưa bàn tay mở vào giữa khung và giữ tự nhiên")

    def _finish_calibration(self) -> None:
        values = derive_hand_calibration(self._calibration_ratios, self._calibration_lengths, self._vision_cfg)
        self._vision_cfg.update(values); self.recognizer.extension_ratio = values["extension_ratio"]
        self._calibration_started = None; self._save_config()
        self._event(f"Đã lưu hiệu chỉnh · ngưỡng duỗi {values['extension_ratio']:.2f}")

    def _tick(self) -> None:
        if self._closed:
            return
        started = time.perf_counter()
        mode = str(self.input_mode.currentData() or "hand")
        self.vision_worker.set_tracking(track_hand=(mode == "hand"), track_face=(mode == "gaze"))
        image, data, vision_status = self.vision_worker.latest()
        self._vision_status = vision_status
        now = time.monotonic()
        if mode == "hand" and self._hand_tracking_grace.expired(now):
            self._hand_tracking_lost(now)
        elif mode == "gaze" and self._face_tracking_grace.expired(now):
            self._face_tracking_lost(now)
        if (self.blind_toggle.isChecked() and not self.controller.paused
                and not self.controller.stopped):
            if mode in {"hand", "gaze"} and not self.controller.live:
                screen = QApplication.primaryScreen()
                if screen is not None:
                    area = screen.geometry()
                    x, y = self.controller.virtual_cursor
                    point = QPoint(area.left() + round(x * (area.width() - 1)),
                                   area.top() + round(y * (area.height() - 1)))
                    self._update_local_hover_readout(point, now)
            else:
                self._update_local_hover_readout(QCursor.pos(), now)
        if (self._pending_system_hover and
                self._pending_system_hover == self._system_hover_candidate and
                self.blind_toggle.isChecked() and not self._tts_active and
                now - self._last_system_hover_at >= float(
                    self._accessibility_cfg.get("system_hover_min_interval_sec", 1.15))):
            text = self._pending_system_hover
            if self.guidance_gate.allow(text, now):
                self._speak(text)
                self.response_label.setText("Con trỏ đang ở: " + text)
                self._last_system_hover_at = now
                self._pending_system_hover = ""
        timestamp = data.get("timestamp")
        if timestamp is None or timestamp == self._last_vision_timestamp:
            if image is None:
                self.camera_view.setText(vision_status)
            if mode in {"hand", "gaze"}:
                self._update_virtual_focus(*self.controller.virtual_cursor, now, allow_dwell=False)
            self._update_spatial_dwell(now, self._tracking_is_recent(now))
            self._update_break_reminder(False, now)
            elapsed = (time.perf_counter() - started) * 1000
            self._frame_times.append(elapsed)
            average = sum(self._frame_times) / len(self._frame_times)
            self.metrics_label.setText(
                f"{1000 / max(average, 1e-6):.1f} FPS · {elapsed:.1f} ms · {self.controller.last_action}")
            self.mic_status.setText(self.stt.status)
            self.module_status.setText(f"Nhận giọng nói: {self.stt.status} · Giọng đọc: {self.tts.status}")
            self.benchmark.record(elapsed, self._last_latency,
                                  "live" if self.controller.live else "dry_run")
            if self.controller.live:
                self.controller.capture_external_foreground()
            self._sync_mini_hud()
            self._last_latency = None
            return
        self._last_vision_timestamp = timestamp
        self._precision_interaction = False
        hand = data.get("hand")
        face_features = data.get("face_features")
        gaze_mode = mode == "gaze"
        hand_mode = mode == "hand"
        short_hand_gap = (hand_mode and hand is None and self._hand_tracking_grace.last_seen is not None
                          and not self._hand_tracking_grace.expired(now))
        gesture = (self.recognizer.stable_gesture if short_hand_gap else
                   self.recognizer.update(hand if mode == "hand" else None, now))
        if image is not None:
            self.camera_view.setPixmap(QPixmap.fromImage(image).scaled(
                self.camera_view.size(), Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation))
        else:
            self.camera_view.setText(vision_status)
        self.hold_bar.setValue(round(self.recognizer.hold_progress * 100))
        if gaze_mode:
            if isinstance(face_features, FaceFeatures):
                self._update_face_control(face_features, now)
            else:
                if self._face_tracking_grace.last_seen is None:
                    self.gesture_label.setText("Đang chờ khuôn mặt trong khung camera")
                elif self._face_tracking_grace.expired(now):
                    self._face_tracking_lost(now)
                else:
                    self.gesture_label.setText("Mất khung hình thoáng qua · đang giữ vị trí con trỏ")
                self.cursor_label.setText("Con trỏ theo mắt · giữ nguyên vị trí")
            # Face mode never dispatches hand gestures; this is a hands-free profile.
            self.router.dispatch(None, self._toggle_gesture, now)
        elif hand_mode and hand:
            self._last_seen = now
            self._hand_tracking_grace.mark_seen(now)
            if self._hand_tracking_lost_active:
                self._hand_tracking_lost_active = False
                self._update_mode()
                self._event("Đã nhận lại bàn tay · phiên LIVE vẫn bật")
                if self.blind_toggle.isChecked(): self._speak("Đã nhận lại bàn tay. Điều khiển tiếp tục")
            raw = self.recognizer.raw_gesture.replace("_", " ")
            stable = gesture.replace("_", " ") if gesture else "đang giữ để xác nhận"
            self.gesture_label.setText(f"Tư thế: {raw} · {stable}")
            palm = hand[9]
            hx, hy = self.cursor_x(float(palm[0]), now), self.cursor_y(float(palm[1]), now)
            roi = self._system_cfg.get("hand_active_roi", {})
            rx, ry = map_active_roi(hx, hy, roi)
            sensitivity = max(.6, min(2., float(self._system_cfg.get("cursor_sensitivity", 1.))))
            target = (max(0., min(1., .5 + (rx - .5) * sensitivity)),
                      max(0., min(1., .5 + (ry - .5) * sensitivity)))
            speed = max(.1, min(.9, float(self._system_cfg.get("cursor_speed", .48))))
            self.filtered_cursor = tuple(old + speed * (new - old) for old, new in zip(self.filtered_cursor, target))
            if (self._calibration_started is None and
                    math.dist(self.filtered_cursor, self.controller.virtual_cursor) >= float(self._system_cfg.get("hand_cursor_deadzone", .008))):
                if self.recognizer.raw_gesture not in {"INDEX_CURL", "MIDDLE_CURL", "THUMB_CURL"}:
                    self._move_pointer_precisely(*self.filtered_cursor, now)
            cursor_state = "Đang hiệu chỉnh tay · con trỏ tạm giữ" if self._calibration_started is not None else f"{'Windows thật' if self.controller.live else 'Con trỏ thử nghiệm'} · {self.controller.virtual_cursor[0]:.2f}, {self.controller.virtual_cursor[1]:.2f}{self._precision_suffix()}"
            self.cursor_label.setText(cursor_state)
            if self._calibration_started is None:
                self._update_virtual_focus(*self.controller.virtual_cursor, now, allow_dwell=False)
            if self._calibration_started is not None and sum(self.recognizer.finger_states.values()) >= 4:
                wrist = hand[0]; palm_len = max(math.dist(hand[0][:2], hand[9][:2]), 1e-6)
                for tip, pip in zip((8, 12, 16, 20), (6, 10, 14, 18)):
                    denom = math.dist(hand[pip][:2], wrist[:2])
                    if denom > 1e-5: self._calibration_ratios.append(math.dist(hand[tip][:2], wrist[:2]) / denom)
                    self._calibration_lengths.append(math.dist(hand[tip][:2], wrist[:2]) / palm_len)
            self._last_seen = now
        elif hand_mode:
            last_seen = self._hand_tracking_grace.last_seen
            timed_out = last_seen is not None and self._hand_tracking_grace.expired(now)
            if timed_out:
                self._hand_tracking_lost(now)
            if last_seen is None:
                self.gesture_label.setText("Chưa nhận diện bàn tay · hãy đưa tay vào khung")
                self.cursor_label.setText("Đang chờ bàn tay · con trỏ giữ nguyên")
            elif timed_out:
                self.gesture_label.setText("Mất bàn tay · con trỏ giữ nguyên, hãy đưa tay vào khung")
                self.cursor_label.setText("LIVE đang chờ bàn tay · chuyển động đã dừng")
            else:
                # Freeze through grace/safety timeout; preserve filter and drag state.
                self.gesture_label.setText("Bàn tay gián đoạn · đang giữ vị trí")
                self.cursor_label.setText("Tạm giữ con trỏ · chờ nhận lại bàn tay")
        if hand_mode and hand is not None and self._calibration_started is None and channel_accepts(
                mode, "hand", paused=self.controller.paused, stopped=self.controller.stopped):
            if gesture is None:
                self._last_gesture = None
                self.router.dispatch(None, self._toggle_gesture, now)
            else:
                action_started = time.perf_counter()
                action = self.router.dispatch(gesture, self._toggle_gesture, now)
                self._last_gesture = gesture
                if action:
                    self._last_latency = (time.perf_counter() - action_started) * 1000
                    self._precision_interaction = True
                    self._event(f"Cử chỉ {gesture} → {action}")
        if self._calibration_started is not None and now - self._calibration_started >= 5.0: self._finish_calibration()
        if self._practice_dialog is not None and self._practice_dialog.isVisible():
            self._practice_label.setText(f"Tư thế thô: {self.recognizer.raw_gesture} · ổn định: {self.recognizer.stable_gesture or 'đang chờ'}")
            self._practice_progress.setValue(round(self.recognizer.hold_progress * 100))
        tracking_active = ((hand_mode and hand is not None) or
                           (gaze_mode and isinstance(face_features, FaceFeatures)
                            and self._face_features_reliable(face_features)))
        self._last_tracking_active = tracking_active
        self._last_tracking_at = now if tracking_active else None
        self._update_spatial_dwell(now, tracking_active)
        self._update_break_reminder(
            tracking_active and self._precision_interaction and
            not self.controller.paused and not self.controller.stopped,
            now,
        )
        elapsed = (time.perf_counter() - started) * 1000
        self._frame_times.append(elapsed)
        average = sum(self._frame_times) / len(self._frame_times)
        face_metrics = f" · MAR {self.mouth_trigger.smoothed_mar:.2f}" if gaze_mode and self.mouth_trigger.smoothed_mar is not None else ""
        self.metrics_label.setText(f"{1000 / max(average, 1e-6):.1f} FPS · {elapsed:.1f} ms{face_metrics} · {self.controller.last_action}")
        self.mic_status.setText(self.stt.status)
        self.module_status.setText(f"Nhận giọng nói: {self.stt.status} · Giọng đọc: {self.tts.status}")
        self.benchmark.record(elapsed, self._last_latency, "live" if self.controller.live else "dry_run")
        if self.controller.live: self.controller.capture_external_foreground()
        self._sync_mini_hud()
        self._last_latency = None

    def _show_about(self) -> None:
        QMessageBox.information(self, "Project · Quyền riêng tư",
            "Ứng dụng xử lý webcam, âm thanh và nhận diện trên máy. Ứng dụng không gọi API mạng và không lưu video/âm thanh theo mặc định.\n\n"
            "Ứng dụng khởi động ở chế độ điều khiển Windows thật. Khi mất tay/mặt, con trỏ giữ nguyên và chuột đang giữ được nhả; LIVE tiếp tục chờ tín hiệu. Nói ‘tắt chuột thật’ để tắt, ‘bật chuột thật’ để bật lại. Nhấn ESC để dừng khẩn cấp hoàn toàn. Kết quả phụ thuộc thiết bị và điều kiện sử dụng.")

    def _show_practice(self) -> None:
        if self._practice_dialog is None:
            dialog = QDialog(self); dialog.setWindowTitle("Tập thử cử chỉ"); dialog.resize(540, 320)
            layout = QVBoxLayout(dialog)
            layout.addWidget(QLabel("Đưa tay vào camera, giữ tư thế để xem nhãn và tiến trình xác nhận."))
            self._practice_label = QLabel("Chưa nhận diện bàn tay")
            self._practice_label.setStyleSheet("font-size:16pt;font-weight:700")
            layout.addWidget(self._practice_label)
            self._practice_progress = QProgressBar(); self._practice_progress.setRange(0, 100)
            self._practice_progress.setFormat("Giữ ổn định · %p%%"); layout.addWidget(self._practice_progress)
            legend = QLabel("Gập ngón trỏ: click trái · gập ngón giữa: click phải · cụp ngón cái: nháy đúp\nXòe tay: rê con trỏ an toàn (không click) · ngón trỏ/chữ V: cuộn lên/xuống")
            legend.setWordWrap(True); layout.addWidget(legend)
            close = QPushButton("Đóng"); close.clicked.connect(dialog.close); layout.addWidget(close)
            self._practice_dialog = dialog
        self._practice_dialog.show(); self._practice_dialog.raise_()

    def _show_evaluation(self) -> None:
        dialog = QDialog(self); dialog.setWindowTitle("Phiên đánh giá nhận diện"); dialog.resize(560, 300)
        layout = QVBoxLayout(dialog)
        scenarios = self.cfg.get("evaluation", {}).get("scenarios", ["Mặc định"])
        scenario = QComboBox(); scenario.addItems([str(value) for value in scenarios]); layout.addWidget(scenario)
        expected = QComboBox()
        expected.addItems(["OPEN_PALM", "FIST", "POINT_INDEX", "VICTORY", "THUMB_UP",
                           "INDEX_CURL", "MIDDLE_CURL", "THUMB_CURL"])
        layout.addWidget(expected)
        notes = QLineEdit(); notes.setPlaceholderText("Ghi chú về ánh sáng, khoảng cách, thiết bị…"); layout.addWidget(notes)
        summary = QLabel(); summary.setWordWrap(True); layout.addWidget(summary)
        def refresh() -> None:
            rows = self.eval_logger.summary()
            summary.setText(" · ".join(f"{label}: {stats['accuracy_pct']:.1f}% ({stats['correct']}/{stats['total']})"
                                       for label, stats in rows.items()) or "Chưa có lượt đánh giá")
        def record() -> None:
            predicted = self.recognizer.stable_gesture or self._last_gesture or "NO_ACTION"
            row = self.eval_logger.record(scenario.currentText(), expected.currentText(), predicted,
                                          self._last_latency, notes.text())
            self._event(f"Đánh giá: {row['expected']} → {row['predicted']} · {'đúng' if row['correct'] else 'sai'}")
            notes.clear(); refresh()
        button = QPushButton("Ghi lượt thử"); button.clicked.connect(record); layout.addWidget(button)
        refresh(); dialog.exec()

    def closeEvent(self, event: Any) -> None:
        if not self._closed:
            self._closed = True
            self._reset_spatial_dwell()
            if hasattr(self, "mini_hud"):
                self.mini_hud.close()
            if hasattr(self, "dwell_overlay"):
                self.dwell_overlay.close()
            if hasattr(self, "timer"):
                self.timer.stop()
            if self._escape_hook is not None:
                try:
                    import keyboard
                    keyboard.unhook(self._escape_hook)
                except Exception: pass
            self.system_hover_reader.close()
            self.controller.emergency_stop(); self.stt.stop(); self.tts.close()
            self.vision_worker.stop(timeout_ms=1500)
            self.benchmark.close(); self.eval_logger.close()
        event.accept()

