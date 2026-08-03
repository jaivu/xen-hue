from typing import List
import time as _time
from ...anim_prof import anim as _anim
from ...frame_prof import fprof as _fprof, _widget_id

try:
    from PyQt6.QtWidgets import QWidget, QVBoxLayout, QLabel
    from PyQt6.QtGui import QPainter, QColor
except:
    from PyQt5.QtWidgets import QWidget, QVBoxLayout, QLabel
    from PyQt5.QtGui import QPainter, QColor

from ...core.models import LocalColorSlot
from ...core.utils import get_managed_color_comps

try:
    from ...lib_xen import to_hsluv
except ImportError:
    def to_hsluv(rgb):
        return (0.5, 0.0, 0.0)


class BalanceStrip(QWidget):
    """Visual color ratio strip showing actual colors from palette."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(16)
        self.setMinimumWidth(120)
        self._colors = []
        self._weights = []

    def set_colors(self, colors, weights=None):
        self._colors = colors
        self._weights = weights or [1.0] * len(colors)
        self.update()

    def paintEvent(self, event):
        try:
            _pt0 = _time.perf_counter()
            painter = QPainter(self)
            w, h = self.width(), self.height()

            if not self._colors:
                painter.fillRect(0, 0, w, h, QColor(50, 50, 50))
                painter.end()
                _dt_ms = (_time.perf_counter() - _pt0) * 1000
                _anim.end_paint("BalanceStrip", _dt_ms)
                _fprof.record_paint(_widget_id(self), _dt_ms, self)
                return

                    # Draw dark background
            painter.fillRect(0, 0, w, h, QColor(30, 30, 30))

                    # Calculate total weight
            total = sum(self._weights) or 1

                    # Draw each color segment proportional to visual weight
            x = 0
            for i, (color, weight) in enumerate(zip(self._colors, self._weights)):
                portion = weight / total
                seg_w = max(2, int(portion * w))

                        # Get actual color
                r, g, b = color
                qcolor = QColor(int(r * 255), int(g * 255), int(b * 255))

                        # Draw color segment
                painter.fillRect(x, 0, seg_w, h, qcolor)

                        # Draw subtle separator between segments
                if i < len(self._colors) - 1:
                    painter.setPen(QColor(0, 0, 0, 40))
                    painter.drawLine(x + seg_w - 1, 0, x + seg_w - 1, h)

                x += seg_w

                    # Fill remaining space
            if x < w:
                painter.fillRect(x, 0, w - x, h, QColor(50, 50, 50))

                    # Draw border
            painter.setPen(QColor(70, 70, 70))
            painter.drawRect(0, 0, w - 1, h - 1)

            painter.end()
            _dt_ms = (_time.perf_counter() - _pt0) * 1000
            _anim.end_paint("BalanceStrip", _dt_ms)
            _fprof.record_paint(_widget_id(self), _dt_ms, self)


        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
class BalanceHint(QWidget):
    """Visual balance hint with color ratio strip."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._visible = False
        self._cache_key = 0
        self._slot_rgbs = []  # cached RGB per slot for fast change detection
        self._label = QLabel("")
        self._label.setStyleSheet("QLabel{font-size:7px;color:#555;font-style:italic;}")
        layout = QVBoxLayout(self)
        layout.setSpacing(2)
        layout.setContentsMargins(4, 2, 4, 2)
        self._strip = BalanceStrip()
        layout.addWidget(self._strip)
        layout.addWidget(self._label)
    
    def setVisible(self, visible):
        self._visible = visible
        super().setVisible(visible)
    
    def refresh(self, slots):
        """Update balance from local color slots."""
        if not self._visible or len(slots) < 2:
            self._label.setText("")
            self._strip.set_colors([])
            return
        
        # Fast change detection — compare cached RGB values
        new_rgbs = []
        changed = len(self._slot_rgbs) != len(slots)
        for i, s in enumerate(slots):
            if s.color is not None:
                r, g, b = get_managed_color_comps(s.color)[:3]
            elif s._raw_rgba is not None:
                r, g, b = s._raw_rgba[:3]
            else:
                r, g, b = (0.5, 0.5, 0.5)
            new_rgbs.append((r, g, b))
            if not changed and i < len(self._slot_rgbs):
                old_r, old_g, old_b = self._slot_rgbs[i]
                if abs(r - old_r) > 1e-4 or abs(g - old_g) > 1e-4 or abs(b - old_b) > 1e-4:
                    changed = True
        self._slot_rgbs = new_rgbs

        if not changed:
            return
        
        colors = []
        weights = []
        for r, g, b in new_rgbs:
            h, s, v = to_hsluv((r, g, b))
            weight = s * 0.7 + v * 0.3
            colors.append((r, g, b))
            weights.append(weight)

        self._strip.set_colors(colors, weights)

        # Generate hint text based on distribution
        sorted_weights = sorted(weights, reverse=True)
        total = sum(sorted_weights) or 1
        d = sorted_weights[0] / total
        s = sorted_weights[1] / total if len(sorted_weights) > 1 else 0
        a = sorted_weights[2] / total if len(sorted_weights) > 2 else 0

        parts = []
        if d > 0.5:
            parts.append("◉ Dominant")
        elif d > 0.3:
            parts.append("○ Dominant")
        else:
            parts.append("• Even")
        if s > 0.2:
            parts.append("○ Support")
        elif s > 0.1:
            parts.append("• Support")
        if a > 0.15:
            parts.append("• Accent")

        self._label.setText("  ".join(parts) if parts else "")


##XHANDLEDBRAND##