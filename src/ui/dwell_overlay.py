"""Click-through circular progress indicator for global dwell selection."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget


class DwellRingOverlay(QWidget):
    """Small always-on-top ring that never intercepts pointer input."""

    SIZE = 64

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFixedSize(self.SIZE, self.SIZE)
        self._progress = 0.0

    def update_ring(self, global_x: int, global_y: int, progress: float,
                    visible: bool) -> None:
        """Center the ring on a global point or hide it below its visibility gate."""
        value = max(0., min(1., float(progress)))
        if not visible or value < .08:
            self.hide()
            return
        self._progress = value
        self.move(int(global_x) - self.SIZE // 2, int(global_y) - self.SIZE // 2)
        if not self.isVisible():
            self.show()
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(7., 7., self.SIZE - 14., self.SIZE - 14.)
        painter.setPen(QPen(QColor(4, 11, 18, 170), 6., Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap))
        painter.drawArc(rect, 0, 360 * 16)
        painter.setPen(QPen(QColor("#35d1b5"), 4., Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap))
        painter.drawArc(rect, 90 * 16, -round(self._progress * 360 * 16))
        painter.end()
