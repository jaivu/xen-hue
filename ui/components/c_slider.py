"""OKLCH chroma slider with visual gradient and throttled FG updates.

Self-contained custom-painted widget: "C" label + gradient track + value label,
all rendered in paintEvent. No child widgets, no layout overhead.
Gradient is cached and only redrawn when L or H changes — handle repaints are O(1).
"""

import math

try:
    from PyQt6.QtCore import Qt, pyqtSignal, QPointF, QSize, QRectF, QTimer
    from PyQt6.QtGui import (QPainter, QColor, QPen, QLinearGradient,
                             QBrush, QPixmap, QFont)
    from PyQt6.QtWidgets import QWidget
except ImportError:
    from PyQt5.QtCore import Qt, pyqtSignal, QPointF, QSize, QRectF, QTimer
    from PyQt5.QtGui import (QPainter, QColor, QPen, QLinearGradient,
                             QBrush, QPixmap, QFont)
    from PyQt5.QtWidgets import QWidget

from ...compute.color_kernel import oklch_to_rgb_clipped as _oklch_to_rgb_clipped

try:
    import numpy as _np
    _HAS_NUMPY = True
except ImportError:
    _HAS_NUMPY = False


class CSliderWidget(QWidget):
    """OKLCH chroma slider with visual gradient.

    Self-contained: paints "C" label, gradient track, handle, and value text.
    No child widgets. Gradient cached — only rebuilt when L or H changes.

    Signals:
        valueChanged(float) -- C in [0, c_max], emitted on every tick
        dragStarted()       -- mouse press
        dragEnded()         -- mouse release
    """

    valueChanged = pyqtSignal(float)
    dragStarted = pyqtSignal()
    dragEnded = pyqtSignal()

    TRACK_H = 14
    _GRAD_STOPS = 256
    LABEL_W = 14
    VALUE_W = 32
    _LABEL_FONT = QFont("sans-serif", 8)
    _VAL_FONT = QFont("sans-serif", 8)
    _LABEL_COLOR = QColor(133, 146, 137)
    _VAL_COLOR = QColor(211, 198, 170)

    def __init__(self, parent=None, initial_C=0.15, c_max=0.37):
        super().__init__(parent)
        self._L = 0.65
        self._C = initial_C
        self._H = 0.0
        self._c_max = c_max
        self._dragging = False
        self._fg_drag_cb = None
        self._fg_release_cb = None

        self._gradient_key = None
        self._gradient_img = None

        self._fg_timer = QTimer(self)
        self._fg_timer.setSingleShot(True)
        self._fg_timer.setInterval(16)
        self._fg_timer.timeout.connect(self._tick_fg)

        self.setFixedHeight(24)
        self.setMinimumWidth(100)
        self.setCursor(Qt.PointingHandCursor)

    def set_color(self, L, C, H):
        if abs(L - self._L) > 1e-6 or abs(H - self._H) > 1e-6:
            self._gradient_key = None
        self._L = L
        self._C = C
        self._H = H
        self.update()

    def set_value(self, C):
        self._C = C
        self.update()

    def set_c_max(self, c_max):
        if abs(c_max - self._c_max) > 1e-6:
            self._c_max = c_max
            self._gradient_key = None
            self._C = min(self._C, self._c_max)
            self.update()

    @property
    def dragging(self):
        return self._dragging

    def set_fg_callbacks(self, drag_cb, release_cb):
        self._fg_drag_cb = drag_cb
        self._fg_release_cb = release_cb

    def _track_rect(self):
        w = self.width()
        x0 = self.LABEL_W + 4
        x1 = w - self.VALUE_W - 4
        return x0, max(0, x1 - x0)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        w, h = self.width(), self.height()
        cy = h / 2.0
        th = self.TRACK_H
        ty = cy - th / 2.0

        p.setFont(self._LABEL_FONT)
        p.setPen(self._LABEL_COLOR)
        p.drawText(QRectF(0, 0, self.LABEL_W, h), Qt.AlignCenter, "C")

        tx, tw = self._track_rect()
        if tw > 0:
            key = (round(self._L, 6), round(self._H, 6), tw, th)
            if self._gradient_key != key:
                self._build_gradient(tw, th)
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(self._gradient_img))
            p.drawRoundedRect(tx, int(ty), tw, th, 3, 3)

            cmax = max(self._c_max, 1e-6)
            cx_pos = tx + (self._C / cmax) * tw
            cx_pos = max(tx + 4, min(tx + tw - 4, cx_pos))
            p.setPen(QPen(QColor(255, 255, 255), 2.0))
            p.drawLine(QPointF(cx_pos, ty), QPointF(cx_pos, ty + th))
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(QColor(255, 255, 255, 200)))
            p.drawEllipse(QPointF(cx_pos, cy), 4, 4)
            p.setBrush(QBrush(QColor(45, 52, 57)))
            p.drawEllipse(QPointF(cx_pos, cy), 2, 2)

        p.setFont(self._VAL_FONT)
        p.setPen(self._VAL_COLOR)
        p.drawText(QRectF(w - self.VALUE_W, 0, self.VALUE_W, h),
                   Qt.AlignCenter, f"{self._C:.2f}")
        p.end()

    def _build_gradient(self, w, th):
        L, H = self._L, self._H
        if _HAS_NUMPY:
            self._build_gradient_numpy(w, th, L, H)
        else:
            self._build_gradient_scalar(w, th, L, H)
        self._gradient_key = (round(L, 6), round(H, 6), w, th)

    def _build_gradient_numpy(self, w, th, L, H):
        n = self._GRAD_STOPS
        Cs = _np.linspace(0.0, self._c_max, n + 1, dtype=_np.float64)
        cos_h = math.cos(H)
        sin_h = math.sin(H)
        a = Cs * cos_h
        b = Cs * sin_h

        l_ = L + 0.3963377774 * a + 0.2158037573 * b
        m_ = L - 0.1055613458 * a - 0.0638541728 * b
        s_ = L - 0.0894841775 * a - 1.2914855480 * b
        l = l_ * l_ * l_
        m = m_ * m_ * m_
        s = s_ * s_ * s_
        r_lin = 4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s
        g_lin = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s
        b_lin = -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s
        r_lin = _np.clip(r_lin, 0.0, 1.0)
        g_lin = _np.clip(g_lin, 0.0, 1.0)
        b_lin = _np.clip(b_lin, 0.0, 1.0)
        rsrgb = _np.where(r_lin >= 0.0031308,
                          1.055 * _np.power(r_lin, 1.0 / 2.4) - 0.055,
                          12.92 * r_lin)
        gsrgb = _np.where(g_lin >= 0.0031308,
                          1.055 * _np.power(g_lin, 1.0 / 2.4) - 0.055,
                          12.92 * g_lin)
        bsrgb = _np.where(b_lin >= 0.0031308,
                          1.055 * _np.power(b_lin, 1.0 / 2.4) - 0.055,
                          12.92 * b_lin)
        ri = _np.clip(rsrgb * 255, 0, 255).astype(_np.uint8)
        gi = _np.clip(gsrgb * 255, 0, 255).astype(_np.uint8)
        bi = _np.clip(bsrgb * 255, 0, 255).astype(_np.uint8)

        grad = QLinearGradient(0, 0, w, 0)
        step = 1.0 / n
        for i in range(n + 1):
            grad.setColorAt(i * step, QColor(int(ri[i]), int(gi[i]), int(bi[i])))
        px = QPixmap(w, th)
        px.fill(Qt.transparent)
        dp = QPainter(px)
        dp.setPen(Qt.NoPen)
        dp.setBrush(QBrush(grad))
        dp.drawRoundedRect(0, 0, w, th, 3, 3)
        dp.end()
        self._gradient_img = px.toImage()

    def _build_gradient_scalar(self, w, th, L, H):
        grad = QLinearGradient(0, 0, w, 0)
        n = self._GRAD_STOPS
        for i in range(n + 1):
            t = i / n
            C = t * self._c_max
            r, g, b = _oklch_to_rgb_clipped(L, C, H)
            grad.setColorAt(t, QColor.fromRgbF(r, g, b))
        px = QPixmap(w, th)
        px.fill(Qt.transparent)
        dp = QPainter(px)
        dp.setPen(Qt.NoPen)
        dp.setBrush(QBrush(grad))
        dp.drawRoundedRect(0, 0, w, th, 3, 3)
        dp.end()
        self._gradient_img = px.toImage()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._dragging = True
            self.grabMouse()
            self._snap(event.pos().x())
            self.dragStarted.emit()
            if self._fg_drag_cb:
                self._fg_drag_cb()
            self._fg_timer.start()

    def mouseMoveEvent(self, event):
        if self._dragging:
            self._snap(event.pos().x())

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._dragging:
            self._fg_timer.stop()
            self.releaseMouse()
            self._dragging = False
            self.dragEnded.emit()

    def _snap(self, x):
        tx, tw = self._track_rect()
        if tw <= 0:
            return
        cmax = max(self._c_max, 1e-6)
        C = max(0.0, min(cmax, (x - tx) / tw * cmax))
        if abs(C - self._C) < cmax / max(tw, 1):
            return
        self._C = C
        self.update()
        self.valueChanged.emit(C)

    def _tick_fg(self):
        if self._fg_drag_cb:
            self._fg_drag_cb()
        self._fg_timer.start()

    def sizeHint(self):
        return QSize(200, 24)

    def minimumSizeHint(self):
        return QSize(100, 24)
