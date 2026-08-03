"""Visual color health indicators — value range + temperature distribution.

Compact widget with two painted strips:
  - Value strip: black→white gradient, color dots at each lightness position
  - Temperature strip: cool→neutral→warm gradient, hue-mapped dots
"""

import math

try:
    from PyQt6.QtWidgets import QWidget, QVBoxLayout, QLabel
    from PyQt6.QtGui import QPainter, QColor, QPen, QLinearGradient, QBrush
    from PyQt6.QtCore import Qt, QRect
except ImportError:
    from PyQt5.QtWidgets import QWidget, QVBoxLayout, QLabel
    from PyQt5.QtGui import QPainter, QColor, QPen, QLinearGradient, QBrush
    from PyQt5.QtCore import Qt, QRect

from ...anim_prof import anim as _anim
from ...frame_prof import fprof as _fprof, _widget_id

try:
    import time as _time
except ImportError:
    pass


def _rgb_to_hue_deg(r, g, b):
    """RGB [0,1] → hue in degrees [0, 360). Returns 0 for achromatic."""
    mx = max(r, g, b)
    mn = min(r, g, b)
    if mx - mn < 0.001:
        return 0.0
    d = mx - mn
    if mx == r:
        h = 60.0 * ((g - b) / d % 6)
    elif mx == g:
        h = 60.0 * ((b - r) / d + 2)
    else:
        h = 60.0 * ((r - g) / d + 4)
    return h % 360.0


class ColorHealthVisual(QWidget):
    """Compact visual health indicator with value + temperature strips."""

    _DOT_R = 5
    _STRIP_H = 10
    _SPACING = 6
    _TOTAL_H = 10 + 14 + 10 + 4 + 14  # strip1 + label1 + strip2 + gap + label2

    def __init__(self, parent=None):
        super().__init__(parent)
        self._colors = []  # list of (r, g, b) in [0,1]
        self.setFixedHeight(self._TOTAL_H)
        self.setMinimumWidth(120)
        self.setToolTip("Value range + color temperature distribution")

    def update_colors(self, colors):
        """Update with list of (r, g, b) tuples [0,1]."""
        self._colors = list(colors)
        self.update()

    def paintEvent(self, event):
        try:
            _pt0 = _time.perf_counter()
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            w = self.width()

            y = 0

                    # ── Value strip ──
            self._paint_gradient_strip(p, 0, y, w, self._STRIP_H,
                                       QColor(10, 10, 10), QColor(245, 245, 245))
            for r, g, b in self._colors:
                lgt = 0.2126 * r + 0.7152 * g + 0.0722 * b
                cx = max(self._DOT_R, min(w - self._DOT_R, lgt * w))
                cy = y + self._STRIP_H // 2
                self._paint_dot(p, cx, cy, r, g, b)
            p.setPen(QPen(QColor(71, 82, 88), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(0, y, w - 1, self._STRIP_H - 1)
            y += self._STRIP_H

                    # ── "dark → light" label ──
            p.setPen(QColor(157, 169, 160))
            p.setFont(p.font())
            dw = p.fontMetrics().horizontalAdvance("dark → light")
            p.drawText((w - dw) // 2, y + 10, "dark → light")
            y += 14

                    # ── Temperature strip ──
            self._paint_temp_strip(p, 0, y, w, self._STRIP_H)
            for r, g, b in self._colors:
                sat = max(r, g, b) - min(r, g, b)
                if sat < 0.05:
                    continue
                hue = _rgb_to_hue_deg(r, g, b)
                tx = self._hue_to_temp_x(hue, w)
                cy = y + self._STRIP_H // 2
                self._paint_dot(p, tx, cy, r, g, b)
            p.setPen(QPen(QColor(71, 82, 88), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(0, y, w - 1, self._STRIP_H - 1)
            y += self._STRIP_H + 2

                    # ── Labels ──
            p.setPen(QColor(157, 169, 160))
            p.setFont(p.font())
            tw = p.fontMetrics().horizontalAdvance("cool → warm")
            p.drawText((w - tw) // 2, y + 10, "cool → warm")

            p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            p.end()
            _dt_ms = (_time.perf_counter() - _pt0) * 1000
            _anim.end_paint("ColorHealthVisual", _dt_ms)
            _fprof.record_paint(_widget_id(self), _dt_ms, self)

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def _paint_gradient_strip(self, p, x, y, w, h, c_left, c_right):
        grad = QLinearGradient(x, 0, x + w, 0)
        grad.setColorAt(0, c_left)
        grad.setColorAt(1, c_right)
        p.fillRect(x, y, w, h, QBrush(grad))

    def _paint_temp_strip(self, p, x, y, w, h):
        grad = QLinearGradient(x, 0, x + w, 0)
        grad.setColorAt(0.0, QColor(80, 130, 210))   # blue (cool)
        grad.setColorAt(0.5, QColor(200, 170, 130))   # neutral
        grad.setColorAt(1.0, QColor(255, 80, 30))     # orange (warm)
        p.fillRect(x, y, w, h, QBrush(grad))

    def _paint_dot(self, p, cx, cy, r, g, b):
        ri, gi, bi = int(r * 255 + 0.5), int(g * 255 + 0.5), int(b * 255 + 0.5)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 200))
        p.drawEllipse(int(cx) - self._DOT_R - 1, int(cy) - self._DOT_R - 1,
                       self._DOT_R * 2 + 2, self._DOT_R * 2 + 2)
        p.setBrush(QColor(ri, gi, bi))
        p.setPen(QPen(QColor(255, 255, 255, 180), 1))
        p.drawEllipse(int(cx) - self._DOT_R, int(cy) - self._DOT_R,
                       self._DOT_R * 2, self._DOT_R * 2)

    @staticmethod
    def _hue_to_temp_x(hue_deg, width):
        """Map hue (0-360) to x position.
        Blue (240°) → left (cool), Red (0°) → right (warm).
        """
        # Normalize: blue=0.0 (left), red=1.0 (right)
        # Hue: 240° (blue) → 0.0, 0°/360° (red) → 1.0
        t = ((hue_deg - 240.0) % 360.0) / 360.0
        tx = t * width
        return max(5, min(width - 5, tx))


##XHANDLEDBRAND##