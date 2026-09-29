try:
    from PyQt6.QtCore import Qt, QPropertyAnimation, QEasingCurve, pyqtSignal, pyqtProperty, QRectF
    from PyQt6.QtGui import QPainter, QColor, QBrush, QPen
    from PyQt6.QtWidgets import QWidget
except ImportError:
    from PyQt5.QtCore import Qt, QPropertyAnimation, QEasingCurve, pyqtSignal, pyqtProperty, QRectF
    from PyQt5.QtGui import QPainter, QColor, QBrush, QPen
    from PyQt5.QtWidgets import QWidget


class ToggleSwitch(QWidget):
    toggled = pyqtSignal(bool)

    TRACK_WIDTH = 44
    TRACK_HEIGHT = 24
    THUMB_DIAMETER = 20
    PADDING = 2

    TRACK_OFF = QColor("#475258")
    TRACK_ON = QColor("#A7C080")
    THUMB_COLOR = QColor("#D3C6AA")
    TRACK_BORDER = QColor("#475258")
    TRACK_ON_BORDER = QColor("#A7C080")

    def __init__(self, parent=None, initial=False):
        super().__init__(parent)
        self._checked = initial
        self._anim_progress = 1.0 if initial else 0.0
        self._animation = None
        self.setFixedSize(self.TRACK_WIDTH, self.TRACK_HEIGHT)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def _thumb_left(self):
        return self.PADDING

    def _thumb_right(self):
        return self.TRACK_WIDTH - self.PADDING - self.THUMB_DIAMETER

    @pyqtProperty(float)
    def anim_progress(self):
        return self._anim_progress

    @anim_progress.setter
    def anim_progress(self, value):
        self._anim_progress = value
        self.update()

    def _animated_set(self, checked):
        self._checked = checked
        target = 1.0 if checked else 0.0
        if self._animation:
            self._animation.stop()
        self._animation = QPropertyAnimation(self, b"anim_progress", self)
        self._animation.setDuration(200)
        self._animation.setStartValue(self._anim_progress)
        self._animation.setEndValue(target)
        self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._animation.finished.connect(lambda: None)
        self._animation.start()

    def setChecked(self, checked):
        if checked != self._checked:
            self._animated_set(checked)

    def isChecked(self):
        return self._checked

    def mouseReleaseEvent(self, event):
        try:
            if event.button() == Qt.MouseButton.LeftButton:
                self._checked = not self._checked
                self._animated_set(self._checked)
                self.toggled.emit(self._checked)
            super().mouseReleaseEvent(event)

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def paintEvent(self, event):
        try:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)

            thumb_x = self._thumb_left() + (self._thumb_right() - self._thumb_left()) * self._anim_progress
            thumb_y = (self.TRACK_HEIGHT - self.THUMB_DIAMETER) / 2
            track_rect = QRectF(0, 0, self.TRACK_WIDTH, self.TRACK_HEIGHT)
            thumb_rect = QRectF(thumb_x, thumb_y, self.THUMB_DIAMETER, self.THUMB_DIAMETER)

            track_color = self.TRACK_ON if self._anim_progress > 0.5 else self.TRACK_OFF
            border_color = self.TRACK_ON_BORDER if self._anim_progress > 0.5 else self.TRACK_BORDER
            blended = QColor(track_color)
            blended.setAlpha(int(255 * (0.5 + self._anim_progress * 0.5)))

            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(blended))
            p.drawRoundedRect(track_rect, self.TRACK_HEIGHT / 2, self.TRACK_HEIGHT / 2)

            p.setPen(QPen(border_color, 1))
            p.setBrush(QBrush(self.THUMB_COLOR))
            p.drawEllipse(thumb_rect)

            if self._anim_progress > 0.9:
                p.setPen(QPen(QColor("#D3C6AA"), 1.5))
                cx = thumb_rect.center().x()
                cy = thumb_rect.center().y()
                p.drawLine(int(cx - 4), int(cy), int(cx - 1), int(cy + 3))
                p.drawLine(int(cx - 1), int(cy + 3), int(cx + 4), int(cy - 2))

            p.end()

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()

##XHANDLEDBRAND##