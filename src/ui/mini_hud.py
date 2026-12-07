"""Focusable, compact always-on-top control bar for hands-free use."""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QProgressBar, QPushButton, QWidget


class MiniHudWindow(QWidget):
    """Draggable topmost HUD that mirrors the main controller without activation."""

    expand_requested = Signal()
    emergency_requested = Signal()
    input_mode_selected = Signal(str)
    dwell_toggled = Signal(bool)
    blind_toggled = Signal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFixedSize(950, 58)
        self.setStyleSheet("""
            QWidget { background:#0b1220; color:#f3f7fc; font-family:'Segoe UI'; font-size:9pt; }
            QLabel#badge { border-radius:6px; padding:5px; font-weight:800; }
            QComboBox { background:#121c2b; border:1px solid #38506e; border-radius:6px; padding:4px; }
            QProgressBar { background:#1a2940; border:1px solid #38506e; border-radius:5px; text-align:center; }
            QProgressBar::chunk { background:#35d1b5; border-radius:4px; }
            QPushButton { border:1px solid #38506e; border-radius:6px; padding:5px; font-weight:700; }
            QPushButton#danger { background:#982c3b; border-color:#ef6575; }
        """)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(5, 5, 5, 5)
        layout.setSpacing(4)

        self.status_badge = QLabel("ĐANG CHỜ")
        self.status_badge.setObjectName("badge")
        self.status_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_badge.setFixedWidth(108)
        self.status_badge.setToolTip("Trạng thái điều khiển")
        layout.addWidget(self.status_badge)

        self.input_mode = QComboBox()
        for label, value in (
            ("Cử chỉ tay", "hand"),
            ("Lệnh thoại", "voice"),
            ("Đọc chính tả", "dictation"),
            ("Đầu, mắt & miệng", "gaze"),
        ):
            self.input_mode.addItem(label, value)
        self.input_mode.setFixedWidth(128)
        self.input_mode.currentIndexChanged.connect(
            lambda _index: self.input_mode_selected.emit(str(self.input_mode.currentData())))
        layout.addWidget(self.input_mode)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setFormat("%p%")
        self.progress.setFixedWidth(70)
        layout.addWidget(self.progress)

        self.dwell_button = QPushButton("Giữ yên: TẮT")
        self.dwell_button.setCheckable(True)
        self.dwell_button.setFixedWidth(128)
        self.dwell_button.toggled.connect(self._on_dwell_toggled)
        layout.addWidget(self.dwell_button)

        self.blind_button = QPushButton("Đọc dẫn đường: TẮT")
        self.blind_button.setCheckable(True)
        self.blind_button.setFixedWidth(158)
        self.blind_button.toggled.connect(self._on_blind_toggled)
        layout.addWidget(self.blind_button)

        self.status_text = QLabel("Sẵn sàng")
        self.status_text.setMinimumWidth(0)
        self.status_text.setMaximumWidth(102)
        self.status_text.setToolTip("Trạng thái và thao tác gần nhất")
        layout.addWidget(self.status_text, 1)

        self.expand_button = QPushButton("Mở rộng")
        self.expand_button.setFixedWidth(80)
        self.expand_button.clicked.connect(self.expand_requested.emit)
        layout.addWidget(self.expand_button)

        self.emergency_button = QPushButton("DỪNG · ESC")
        self.emergency_button.setObjectName("danger")
        self.emergency_button.setFixedWidth(105)
        self.emergency_button.clicked.connect(self.emergency_requested.emit)
        layout.addWidget(self.emergency_button)

        shortcut = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        shortcut.activated.connect(self.emergency_requested.emit)
        self._drag_origin: QPoint | None = None
        self._window_origin: QPoint | None = None

    def sync_state(self, mode_text: str, mode_color: str,
                   input_mode_data: Any, progress_pct: int,
                   status_text: str, dwell_enabled: bool | None = None,
                   blind_enabled: bool | None = None) -> None:
        """Update visible state while preserving the user's current selection."""
        self.status_badge.setText(str(mode_text))
        self.status_badge.setToolTip(str(mode_text))
        self.status_badge.setStyleSheet(
            f"background:{mode_color};color:white;border-radius:6px;padding:5px;font-weight:800")
        index = self.input_mode.findData(input_mode_data)
        if index >= 0 and index != self.input_mode.currentIndex():
            self.input_mode.blockSignals(True)
            self.input_mode.setCurrentIndex(index)
            self.input_mode.blockSignals(False)
        self.progress.setValue(max(0, min(100, int(progress_pct))))
        self.status_text.setText(str(status_text))
        self.status_text.setToolTip(str(status_text))
        if dwell_enabled is not None and self.dwell_button.isChecked() != dwell_enabled:
            self.dwell_button.blockSignals(True)
            self.dwell_button.setChecked(dwell_enabled)
            self.dwell_button.blockSignals(False)
        self._style_dwell_button(self.dwell_button.isChecked())
        if blind_enabled is not None and self.blind_button.isChecked() != blind_enabled:
            self.blind_button.blockSignals(True)
            self.blind_button.setChecked(blind_enabled)
            self.blind_button.blockSignals(False)
        self._style_blind_button(self.blind_button.isChecked())

    def _on_dwell_toggled(self, enabled: bool) -> None:
        """Reflect and forward a user change to the main-window checkbox."""
        self._style_dwell_button(enabled)
        self.dwell_toggled.emit(bool(enabled))

    def _style_dwell_button(self, enabled: bool) -> None:
        self.dwell_button.setText("Giữ yên: BẬT" if enabled else "Giữ yên: TẮT")
        background = "#126b5b" if enabled else "#17243a"
        border = "#35d1b5" if enabled else "#38506e"
        self.dwell_button.setStyleSheet(
            f"background:{background};border:1px solid {border};border-radius:6px;"
            "padding:5px;font-weight:700")

    def _on_blind_toggled(self, enabled: bool) -> None:
        self._style_blind_button(enabled)
        self.blind_toggled.emit(bool(enabled))

    def _style_blind_button(self, enabled: bool) -> None:
        self.blind_button.setText("Đọc dẫn đường: BẬT" if enabled else "Đọc dẫn đường: TẮT")
        background = "#126b5b" if enabled else "#17243a"
        border = "#35d1b5" if enabled else "#38506e"
        self.blind_button.setStyleSheet(
            f"background:{background};border:1px solid {border};border-radius:6px;"
            "padding:5px;font-weight:700")

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_origin = event.globalPosition().toPoint()
            self._window_origin = self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if (self._drag_origin is not None and self._window_origin is not None
                and event.buttons() & Qt.MouseButton.LeftButton):
            self.move(self._window_origin + event.globalPosition().toPoint() - self._drag_origin)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_origin = None
        self._window_origin = None
        super().mouseReleaseEvent(event)
