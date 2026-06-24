"""Atmos-style OKLCH color wheel with harmony indicators.

Replaces the OKLCH picker with a circular hue+chroma wheel showing
Complementary, Analogous, and Split-complementary harmony modes.
"""

import math

try:
    from PyQt6.QtWidgets import QWidget, QSizePolicy
    from PyQt6.QtCore import Qt, pyqtSignal, QPointF, QRect
    from PyQt6.QtGui import (
        QPainter, QColor, QImage, QPen, QBrush, QFontMetrics
    )
except ImportError:
    from PyQt5.QtWidgets import QWidget, QSizePolicy
    from PyQt5.QtCore import Qt, pyqtSignal, QPointF, QRect
    from PyQt5.QtGui import (
        QPainter, QColor, QImage, QPen, QBrush, QFontMetrics
    )

from ...compute.oklch import rgb_to_oklch, oklch_to_rgb


class OklchColorState:
    __slots__ = ('L', 'C', 'H', 'A', 'c_max', 'p3_mode')

    def __init__(self, L=0.65, C=0.15, H=0.0, A=1.0, c_max=0.37, p3_mode=False):
        self.L = L
        self.C = C
        self.H = H
        self.A = A
        self.c_max = c_max
        self.p3_mode = p3_mode

    def clone(self):
        return OklchColorState(self.L, self.C, self.H, self.A, self.c_max, self.p3_mode)


class ColorWheelWidget(QWidget):
    """Circular OKLCH color wheel with harmony indicators.

    The wheel maps hue to angle and chroma to radius at a fixed lightness.
    Harmony modes show indicator dots connected to the current color.
    """

    colorChanged = pyqtSignal(float, float, float, float)
    pickStarted = pyqtSignal()
    pickEnded = pyqtSignal()

    HARMONY_COMPS = (150.0, 210.0)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._state = OklchColorState()
        self._harmony_mode = 'comp'
        self._harmony_angle = 30.0
        self._wheel_img = None
        self._wheel_key = None
        self._dragging = False

        self.setMinimumSize(160, 160)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    @property
    def harmony_mode(self):
        return self._harmony_mode

    @harmony_mode.setter
    def harmony_mode(self, mode):
        if mode in ('comp', 'ana', 'split', 'mono', 'normal'):
            self._harmony_mode = mode
            self.update()

    @property
    def harmony_angle(self):
        return self._harmony_angle

    @harmony_angle.setter
    def harmony_angle(self, angle):
        self._harmony_angle = max(5.0, min(90.0, float(angle)))
        self.update()

    def set_color(self, L, C, H, A=1.0):
        self._state.L = max(0.0, min(1.0, L))
        self._state.C = max(0.0, min(self._state.c_max, C))
        self._state.H = H % (2 * math.pi)
        self._state.A = max(0.0, min(1.0, A))
        self._wheel_img = None
        self.update()

    def set_from_rgb(self, r, g, b, A=1.0):
        L, C, H = rgb_to_oklch(r, g, b)
        self.set_color(L, C, H, A)

    def set_hue(self, hue_rad):
        self._state.H = hue_rad % (2 * math.pi)
        self.update()

    def current_state(self):
        return self._state.clone()

    def set_p3_mode(self, enabled):
        self._state.p3_mode = enabled
        self._state.c_max = 0.47 if enabled else 0.37
        self._state.C = min(self._state.C, self._state.c_max)
        self._wheel_img = None
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        w, h = self.width(), self.height()
        size = min(w, h)
        cx, cy = w / 2.0, h / 2.0
        max_r = size / 2.0 - 4

        self._ensure_wheel(size)
        if self._wheel_img is not None:
            dst = QRect(int(cx - size / 2), int(cy - size / 2), size, size)
            p.drawImage(dst, self._wheel_img)

        self._draw_harmony(p, cx, cy, max_r)
        self._draw_cursor(p, cx, cy, max_r)

        p.end()

    def _ensure_wheel(self, size):
        key = (size, self._state.L, self._state.c_max)
        if self._wheel_img is not None and self._wheel_key == key:
            return

        rs = min(size, 256)
        img = QImage(rs, rs, QImage.Format.Format_ARGB32)
        img.fill(Qt.GlobalColor.transparent)

        ctr = rs / 2.0
        mr = ctr - 1
        cmax = self._state.c_max
        L = self._state.L

        for py in range(rs):
            for px in range(rs):
                dx = px - ctr
                dy = py - ctr
                rad = math.sqrt(dx * dx + dy * dy)
                if rad > mr:
                    continue
                hue = math.atan2(dy, dx)
                if hue < 0:
                    hue += 2 * math.pi
                ch = (rad / mr) * cmax
                try:
                    rr, gg, bb = oklch_to_rgb(L, ch, hue)
                    img.setPixel(px, py, QColor(
                        max(0, min(255, int(rr * 255))),
                        max(0, min(255, int(gg * 255))),
                        max(0, min(255, int(bb * 255))),
                    ).rgb())
                except Exception:
                    pass

        self._wheel_img = img
        self._wheel_key = key

    def _cursor_xy(self, cx, cy, max_r):
        cmax = self._state.c_max
        if cmax <= 0:
            return cx, cy
        r = (self._state.C / cmax) * max_r
        return cx + r * math.cos(self._state.H), cy + r * math.sin(self._state.H)

    def _draw_cursor(self, p, cx, cy, max_r):
        x, y = self._cursor_xy(cx, cy, max_r)
        try:
            rr, gg, bb = oklch_to_rgb(self._state.L, self._state.C, self._state.H)
            fill = QColor(max(0, min(255, int(rr * 255))),
                          max(0, min(255, int(gg * 255))),
                          max(0, min(255, int(bb * 255))))
        except Exception:
            fill = QColor(200, 200, 200)

        p.setPen(QPen(QColor(255, 255, 255), 2.5))
        p.setBrush(QBrush(fill))
        p.drawEllipse(QPointF(x, y), 7, 7)

    def _harmony_hues(self):
        h = self._state.H
        mode = self._harmony_mode
        if mode == 'comp':
            return [(h + math.pi) % (2 * math.pi)]
        elif mode == 'ana':
            off = math.radians(self._harmony_angle)
            return [(h - off) % (2 * math.pi), (h + off) % (2 * math.pi)]
        elif mode == 'split':
            return [(h + math.radians(150)) % (2 * math.pi),
                    (h + math.radians(210)) % (2 * math.pi)]
        return []

    def harmony_colors(self):
        """Return list of (L, C, H, r, g, b) for base + harmony colors."""
        L, C, H = self._state.L, self._state.C, self._state.H
        try:
            r, g, b = oklch_to_rgb(L, C, H)
        except Exception:
            r, g, b = 0.5, 0.5, 0.5
        result = [(L, C, H, r, g, b)]

        mode = self._harmony_mode
        if mode == 'normal':
            return result
        if mode == 'mono':
            for f in (0.35, 0.50, 0.75, 0.90):
                try:
                    rr, gg, bb = oklch_to_rgb(f, C * min(1.0, 1.5 - abs(f - L)), H)
                except Exception:
                    rr, gg, bb = 0.5, 0.5, 0.5
                result.append((f, C * min(1.0, 1.5 - abs(f - L)), H, rr, gg, bb))
            return result

        for hh in self._harmony_hues():
            try:
                rr, gg, bb = oklch_to_rgb(L, C, hh)
            except Exception:
                rr, gg, bb = 0.5, 0.5, 0.5
            result.append((L, C, hh, rr, gg, bb))
        return result

    def _draw_harmony(self, p, cx, cy, max_r):
        hues = self._harmony_hues()
        if not hues:
            return

        bx, by = self._cursor_xy(cx, cy, max_r)

        line_pen = QPen(QColor(255, 255, 255, 90), 1.2)
        p.setPen(line_pen)

        for hh in hues:
            cmax = self._state.c_max
            if cmax <= 0:
                continue
            r = (self._state.C / cmax) * max_r
            x = cx + r * math.cos(hh)
            y = cy + r * math.sin(hh)

            p.drawLine(QPointF(bx, by), QPointF(x, y))

            try:
                rr, gg, bb = oklch_to_rgb(self._state.L, self._state.C, hh)
                dot_color = QColor(max(0, min(255, int(rr * 255))),
                                   max(0, min(255, int(gg * 255))),
                                   max(0, min(255, int(bb * 255))))
            except Exception:
                dot_color = QColor(128, 128, 128)

            p.setPen(QPen(QColor(255, 255, 255), 2))
            p.setBrush(QBrush(dot_color))
            p.drawEllipse(QPointF(x, y), 5, 5)
            p.setPen(line_pen)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self.pickStarted.emit()
            self._pick(event.position() if hasattr(event, 'position') else event.pos())

    def mouseMoveEvent(self, event):
        if self._dragging:
            self._pick(event.position() if hasattr(event, 'position') else event.pos())

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            self.pickEnded.emit()

    def _pick(self, pos):
        w, h = self.width(), self.height()
        cx, cy = w / 2.0, h / 2.0
        size = min(w, h)
        max_r = size / 2.0 - 4

        dx = pos.x() - cx
        dy = pos.y() - cy
        rad = math.sqrt(dx * dx + dy * dy)
        if rad > max_r:
            rad = max_r

        hue = math.atan2(dy, dx)
        if hue < 0:
            hue += 2 * math.pi

        cmax = self._state.c_max
        ch = (rad / max_r) * cmax if max_r > 0 else 0

        self._state.H = hue
        self._state.C = ch
        self.update()
        self.colorChanged.emit(self._state.L, self._state.C, self._state.H, self._state.A)
