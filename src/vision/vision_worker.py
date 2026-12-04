"""Thread-owned local webcam capture and latest-frame MediaPipe inference."""
from __future__ import annotations

import threading
import time
from typing import Any

from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QImage

from src.vision.mp_compat import MediaPipeVision


class VisionWorker(QThread):
    """Own camera and MediaPipe on a worker thread; expose only its newest result."""

    status_changed = Signal(str)

    def __init__(self, camera_index: int = 0, width: int = 640, height: int = 480,
                 enabled: bool = True, parent: Any = None) -> None:
        super().__init__(parent)
        self._lock = threading.Lock()
        self._config = (int(camera_index), int(width), int(height), bool(enabled))
        self._pending_config: tuple[int, int, int, bool] | None = self._config
        self._track_hand = True
        self._track_face = True
        self._stop_requested = threading.Event()
        self._image: QImage | None = None
        self._data: dict[str, Any] = {"simulated": True, "timestamp": None,
                                      "hand": None, "face": None,
                                      "face_features": None}
        self._status = "Đang chờ khởi tạo webcam"

    def set_tracking(self, track_hand: bool, track_face: bool) -> None:
        """Update selected landmark channels without touching the model objects."""
        with self._lock:
            self._track_hand = bool(track_hand)
            self._track_face = bool(track_face)

    def reconfigure(self, camera_index: int, width: int, height: int,
                    enabled: bool) -> None:
        """Schedule camera replacement; open/close is performed by run()."""
        config = (int(camera_index), int(width), int(height), bool(enabled))
        with self._lock:
            self._config = config
            self._pending_config = config

    def latest(self) -> tuple[QImage | None, dict[str, Any], str]:
        """Return the newest detached image and its landmarks without waiting."""
        with self._lock:
            return self._image, dict(self._data), self._status

    def _publish(self, image: QImage | None, data: dict[str, Any], status: str) -> None:
        changed = False
        with self._lock:
            self._image = image
            self._data = data
            if status != self._status:
                self._status = status
                changed = True
        if changed:
            self.status_changed.emit(status)

    def run(self) -> None:
        vision: MediaPipeVision | None = None
        try:
            while not self._stop_requested.is_set() and not self.isInterruptionRequested():
                with self._lock:
                    config, self._pending_config = self._pending_config, None
                    track_hand, track_face = self._track_hand, self._track_face
                if config is not None:
                    if vision is not None:
                        vision.close()
                    vision = MediaPipeVision(*config)
                    self._publish(None, {"simulated": True, "timestamp": None,
                                         "hand": None, "face": None,
                                         "face_features": None}, vision.status)

                if vision is None:
                    time.sleep(.01)
                    continue

                try:
                    frame, data = vision.read(track_hand=track_hand, track_face=track_face)
                    image: QImage | None = None
                    if frame is not None and vision.cv2 is not None:
                        rgb = vision.cv2.cvtColor(frame, vision.cv2.COLOR_BGR2RGB)
                        height, width, channels = rgb.shape
                        image = QImage(rgb.data, width, height, channels * width,
                                       QImage.Format.Format_RGB888).copy()
                    else:
                        # A simulated/disabled camera is idle, not a stream of new frames.
                        data["timestamp"] = None
                    self._publish(image, data, vision.status)
                    if frame is None:
                        time.sleep(.01)
                except Exception as exc:
                    status = f"Lỗi xử lý webcam cục bộ: {exc}"
                    self._publish(None, {"simulated": True, "timestamp": None,
                                         "hand": None, "face": None,
                                         "face_features": None}, status)
                    time.sleep(.01)
        finally:
            if vision is not None:
                vision.close()
            self._publish(None, {"simulated": True, "timestamp": None,
                                 "hand": None, "face": None,
                                 "face_features": None}, "Webcam đã dừng")

    def stop(self, timeout_ms: int = 1500) -> bool:
        """Request exit and wait up to timeout; resource cleanup stays in run()."""
        self._stop_requested.set()
        self.requestInterruption()
        if not self.isRunning():
            return True
        return self.wait(max(0, int(timeout_ms)))
