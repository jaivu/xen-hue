try:
    from PyQt6.QtCore import Qt, QPropertyAnimation, QEasingCurve, pyqtSignal, pyqtProperty, QRectF, QSize
    from PyQt6.QtGui import QPainter, QColor, QBrush, QPen
    from PyQt6.QtWidgets import QWidget
except:
    from PyQt5.QtCore import Qt, QPropertyAnimation, QEasingCurve, pyqtSignal, pyqtProperty, QRectF, QSize
    from PyQt5.QtGui import QPainter, QColor, QBrush, QPen
    from PyQt5.QtWidgets import QWidget


class AnimatedSlider(QWidget):
    valueChanged = pyqtSignal(int)
    sliderPressed = pyqtSignal()
    sliderReleased = pyqtSignal()

    TRACK_H = 6
    THUMB_D = 16
    TRACK_C = QColor("#3D484D")
    FILL_C = QColor("#7FBBB3")
    THUMB_C = QColor("#D3C6AA")
    BORDER_C = QColor("#475258")

    def __init__(self, orientation=Qt.Orientation.Horizontal, parent=None):
        super().__init__(parent)
        self._val = 0
        self._min = 0
        self._max = 100
        self._pos = 0.0
        self._anim = None
        self._drag = False
        self.setFixedHeight(24)
        self.setMinimumWidth(40)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sizeHint(self):
        return QSize(100, 24)

    def _r(self, v):
        rng = self._max - self._min
        return 0.0 if rng <= 0 else (v - self._min) / rng

    def _v(self, r):
        return self._min + int(round(r * (self._max - self._min)))

    def _cx(self):
        return self.THUMB_D / 2 + self._pos * (self.width() - self.THUMB_D)

    def _xr(self, x):
        tw = self.width() - self.THUMB_D
        return 0.0 if tw <= 0 else max(0.0, min(1.0, (x - self.THUMB_D / 2) / tw))

    def value(self):
        return self._val

    def setValue(self, v):
        v = max(self._min, min(self._max, v))
        if v != self._val:
            self._val = v
            self.valueChanged.emit(v)
        self._go(v)

    def setRange(self, mn, mx):
        self._min = mn
        self._max = mx

    def _go(self, v):
        t = self._r(v)
        if abs(t - self._pos) < 0.001:
            self._pos = t
            self.update()
            return
        if self._anim:
            self._anim.stop()
        self._anim = QPropertyAnimation(self, b"pos", self)
        self._anim.setDuration(180)
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(t)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.start()

    def _snap(self, x):
        r = self._xr(x)
        self._pos = r
        v = self._v(r)
        if v != self._val:
            self._val = v
            self.valueChanged.emit(v)
        self.update()

    def mousePressEvent(self, event):
        try:
            if event.button() == Qt.MouseButton.LeftButton:
                self._drag = True
                self.sliderPressed.emit()
                self._snap(event.pos().x())

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def mouseMoveEvent(self, event):
        try:
            if self._drag:
                self._snap(event.pos().x())

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def mouseReleaseEvent(self, event):
        try:
            if event.button() == Qt.MouseButton.LeftButton:
                self._drag = False
                self.sliderReleased.emit()

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def paintEvent(self, event):
        try:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            w = self.width()
            h = self.height()
            ty = (h - self.TRACK_H) / 2
            cx = self._cx()
            cy = h / 2
            r2 = self.TRACK_H / 2

            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(self.TRACK_C))
            p.drawRoundedRect(QRectF(0, ty, w, self.TRACK_H), r2, r2)

            fw = int(cx)
            if fw > 0:
                p.setBrush(QBrush(self.FILL_C))
                p.drawRoundedRect(QRectF(0, ty, fw, self.TRACK_H), r2, r2)

            p.setPen(QPen(self.BORDER_C, 1))
            p.setBrush(QBrush(self.THUMB_C))
            r = self.THUMB_D / 2
            p.drawEllipse(QRectF(cx - r, cy - r, self.THUMB_D, self.THUMB_D))
            p.end()

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    @pyqtProperty(float)
    def pos(self):
        return self._pos

    @pos.setter
    def pos(self, value):
        self._pos = value
        self.update()


##XHANDLEDBRAND##