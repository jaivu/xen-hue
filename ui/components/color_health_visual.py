"""Visual color health indicators — value range + temperature distribution.

Compact widget with two rounded pill strips:
  - Value strip: dark→light gradient, perceptual-lightness dots + span bar
  - Temperature strip: cool→neutral→warm gradient, cosine-projected hue dots
"""

import math
import time as _time

from PyQt6.QtWidgets import QWidget
from PyQt6.QtGui import QPainter, QPainterPath, QColor, QPen, QLinearGradient, QBrush
from PyQt6.QtCore import Qt, QRectF

from ...anim_prof import anim as _anim
from ...compute.color_kernel import rgb_to_oklch
from ...frame_prof import fprof as _fprof, _widget_id


class ColorHealthVisual(QWidget):
    """Compact visual health indicator with value + temperature pill strips."""

    _DOT_R = 4.5
    _STRIP_H = 12
    _TOTAL_H = 12 + 16 + 12 + 16 + 4  # strip1 + label1 + strip2 + label2 + pad

    def __init__(self, parent=None):
        super().__init__(parent)
        self._colors = []  # list of (r, g, b) in [0,1]
        self.setFixedHeight(self._TOTAL_H)
        self.setMinimumWidth(120)
        self.setToolTip("Value range + color temperature distribution")

    def update_colors(self, colors):
        """Update with list of (r, g, b) tuples [0,1]."""
        self._colors = list(colors)
        if self._colors:
            ls = [rgb_to_oklch(r, g, b)[0] for r, g, b in self._colors]
            span_pct = int(round((max(ls) - min(ls)) * 100))
            self.setToolTip(f"Value span: {span_pct}% · Temperature distribution")
        self.update()

    @staticmethod
    def _value_status(span_pct):
        if span_pct >= 35:
            return f"Span {span_pct}% · Good", QColor(0xA7, 0xC0, 0x80)
        if span_pct >= 18:
            return f"Span {span_pct}% · Fair", QColor(0xDB, 0xBC, 0x7F)
        return f"Span {span_pct}% · Narrow", QColor(0xE6, 0x7E, 0x80)

    @staticmethod
    def _temp_status(temp_ts):
        if len(temp_ts) < 2:
            return "Neutral", QColor(0x9D, 0xA9, 0xA0)
        lo_t, hi_t = min(temp_ts), max(temp_ts)
        if lo_t < 0.45 and hi_t > 0.55:
            return "Warm ↔ Cool", QColor(0xA7, 0xC0, 0x80)
        if hi_t - lo_t >= 0.18:
            return "Balanced", QColor(0xDB, 0xBC, 0x7F)
        return "Monotone", QColor(0x9D, 0xA9, 0xA0)

    def paintEvent(self, event):
        try:
            _pt0 = _time.perf_counter()
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
            w = self.width()
            h_strip = self._STRIP_H
            y = 2

            # ── 1. Value strip (perceptual lightness L) ──
            self._paint_pill_strip(
                p, 0, y, w, h_strip,
                [(0.0, QColor(12, 12, 14)), (1.0, QColor(242, 242, 242))],
            )

            l_positions = []
            ls = []
            for r, g, b in self._colors:
                L, _, _ = rgb_to_oklch(r, g, b)
                ls.append(L)
                cx = max(self._DOT_R + 2, min(w - self._DOT_R - 2, L * w))
                l_positions.append((cx, r, g, b))

            if len(l_positions) >= 2:
                xs = [pt[0] for pt in l_positions]
                x_min, x_max = min(xs), max(xs)
                if x_max - x_min > 2:
                    p.setPen(QPen(QColor(0xA7, 0xC0, 0x80, 220), 2.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                    p.drawLine(int(x_min), y + h_strip - 1, int(x_max), y + h_strip - 1)

            cy = y + h_strip / 2.0
            for cx, r, g, b in l_positions:
                self._paint_dot(p, cx, cy, r, g, b)

            y += h_strip
            font = p.font()
            font.setPixelSize(9)
            p.setFont(font)

            p.setPen(QColor(0x9D, 0xA9, 0xA0))
            p.drawText(QRectF(2, y + 1, w - 4, 14), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "dark → light")
            if ls:
                span_pct = int(round((max(ls) - min(ls)) * 100))
                status_txt, status_col = self._value_status(span_pct)
                p.setPen(status_col)
                p.drawText(QRectF(2, y + 1, w - 4, 14), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, status_txt)
            y += 16

            # ── 2. Temperature strip (cosine projection along 30° warm ↔ 210° cool) ──
            self._paint_pill_strip(
                p, 0, y, w, h_strip,
                [
                    (0.0, QColor(78, 132, 214)),
                    (0.5, QColor(200, 170, 130)),
                    (1.0, QColor(255, 86, 36)),
                ],
            )

            temp_ts = []
            cy = y + h_strip / 2.0
            for r, g, b in self._colors:
                _, hue_rad, chroma = rgb_to_oklch(r, g, b)
                if chroma < 0.025:
                    continue
                hue_deg = math.degrees(hue_rad) % 360.0
                t = 0.5 + 0.5 * math.cos(math.radians(hue_deg - 30.0))
                temp_ts.append(t)
                tx = max(self._DOT_R + 2, min(w - self._DOT_R - 2, t * w))
                self._paint_dot(p, tx, cy, r, g, b)

            y += h_strip
            p.setPen(QColor(0x9D, 0xA9, 0xA0))
            p.drawText(QRectF(2, y + 1, w - 4, 14), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "cool → warm")
            t_txt, t_col = self._temp_status(temp_ts)
            p.setPen(t_col)
            p.drawText(QRectF(2, y + 1, w - 4, 14), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, t_txt)

            p.end()
            _dt_ms = (_time.perf_counter() - _pt0) * 1000
            _anim.end_paint("ColorHealthVisual", _dt_ms)
            _fprof.record_paint(_widget_id(self), _dt_ms, self)

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()

    def _paint_pill_strip(self, p, x, y, w, h, stops):
        rect = QRectF(x + 0.5, y + 0.5, max(1.0, w - 1.0), h - 1.0)
        r_rad = (h - 1.0) / 2.0
        path = QPainterPath()
        path.addRoundedRect(rect, r_rad, r_rad)
        grad = QLinearGradient(x, 0, x + w, 0)
        for pos, col in stops:
            grad.setColorAt(pos, col)
        p.fillPath(path, QBrush(grad))
        p.setPen(QPen(QColor(0x47, 0x52, 0x58), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)

    def _paint_dot(self, p, cx, cy, r, g, b):
        ri = int(max(0, min(255, r * 255 + 0.5)))
        gi = int(max(0, min(255, g * 255 + 0.5)))
        bi = int(max(0, min(255, b * 255 + 0.5)))
        rad = self._DOT_R
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(18, 22, 24, 220))
        p.drawEllipse(QRectF(cx - rad - 1.2, cy - rad - 1.2, (rad + 1.2) * 2, (rad + 1.2) * 2))
        p.setBrush(QColor(ri, gi, bi))
        p.setPen(QPen(QColor(255, 255, 255, 210), 1.1))
        p.drawEllipse(QRectF(cx - rad, cy - rad, rad * 2, rad * 2))

    @staticmethod
    def _hue_to_temp_x(hue_deg, width):
        """Map hue (0-360) to x position along cool (210°) → warm (30°)."""
        t = 0.5 + 0.5 * math.cos(math.radians(hue_deg - 30.0))
        return max(6.0, min(width - 6.0, t * width))
