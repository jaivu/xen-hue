try:
    from PyQt6.QtWidgets import (
        QHBoxLayout, QVBoxLayout, QWidget, QPushButton,
        QMenu, QFrame, QApplication,
    )
    from PyQt6.QtGui import QPixmap, QPainter, QPainterPath, QColor, QFont, QIcon, QPen, QBrush
    from PyQt6.QtCore import pyqtSlot, pyqtSignal, Qt, QPointF, QPoint, QSize, QByteArray, QTimer, QDateTime, QRectF
    from PyQt6.QtSvg import QSvgRenderer
except Exception:
    from PyQt5.QtWidgets import (
        QHBoxLayout, QVBoxLayout, QWidget, QPushButton,
        QMenu, QFrame, QApplication,
    )
    from PyQt5.QtGui import QPixmap, QPainter, QPainterPath, QColor, QFont, QIcon, QPen, QBrush
    from PyQt5.QtCore import pyqtSlot, pyqtSignal, Qt, QPointF, QPoint, QSize, QByteArray, QTimer, QDateTime, QRectF
    from PyQt5.QtSvg import QSvgRenderer

import math
import time as _time
from ...anim_prof import anim as _anim
from ...frame_prof import fprof as _fprof, _widget_id

try:
    import numpy as np
    _HAS_NUMPY = True
except ImportError:
    np = None
    _HAS_NUMPY = False

from ...core.utils import get_managed_color_comps
from ...core.models import (
    CATEGORY_LABELS, MATERIAL_LIBRARY,
)

# Post-render cooldown: a real mouse press PRECEDES any swatch render, but the
# phantom feedback-loop press arrives *immediately after* a render repaints the
# button under the cursor. Presses inside this window are treated as phantom
# and never arm _pressed, so the re-routed press+release can't fire a click.
_XH_RENDER_COOLDOWN_UNTIL = 0.0

def set_render_cooldown(seconds):
    global _XH_RENDER_COOLDOWN_UNTIL
    _XH_RENDER_COOLDOWN_UNTIL = _time.monotonic() + float(seconds)


class RippleEffect:
    """Data class for a single ripple animation."""
    def __init__(self, x: float, y: float):
        self.x = x
        self.y = y
        self.progress = 0.0
        self.finished = False


class RippleMixin:
    """Mixin for Material Design ripple effect on click."""
    RIPPLE_DURATION = 350
    RIPPLE_MAX_SIZE = 80
    RIPPLE_OPACITY = 0.22

    def init_ripple(self):
        self._ripples: list[RippleEffect] = []
        self._ripple_timer = QTimer(self)
        self._ripple_timer.setInterval(16)
        self._ripple_timer.timeout.connect(self._tick_ripples)

    def start_ripple(self, x: float, y: float):
        self._ripples.append(RippleEffect(x, y))
        if not self._ripple_timer.isActive():
            self._ripple_timer.start()

    def _tick_ripples(self):
        dt = 16 / self.RIPPLE_DURATION
        alive = False
        for r in self._ripples:
            if not r.finished:
                r.progress = min(1.0, r.progress + dt)
                if r.progress >= 1.0:
                    r.finished = True
                else:
                    alive = True
        self.update()
        if not alive:
            self._ripple_timer.stop()
            self._ripples.clear()

    def paint_ripples(self, painter):
        if not self._ripples:
            return
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setClipRect(self.rect())
        for r in self._ripples:
            if r.finished:
                continue
            t = r.progress
            ease = 1 - (1 - t) ** 3
            size = ease * self.RIPPLE_MAX_SIZE
            alpha = int(self.RIPPLE_OPACITY * 255 * (1 - ease))
            c = QColor(255, 255, 255, alpha)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(c))
            painter.drawEllipse(QRectF(r.x - size / 2, r.y - size / 2, size, size))


def _qcolor_to_hex(qcolor: QColor) -> str:
    r = int(qcolor.redF() * 255)
    g = int(qcolor.greenF() * 255)
    b = int(qcolor.blueF() * 255)
    return f"#{r:02X}{g:02X}{b:02X}"


class MiniChip(QPushButton):
    """Color chip with ColorBtn-style hover effects (corner brackets + diagonal wipe)
    and active indicator (hatch pattern + corner brackets)."""

    _HATCH_HALF = (int(math.sqrt(20 * 20 + 20 * 20)) + 10) // 2

    def __init__(self, qc, tooltip, on_click=None, size=16):
        super().__init__()
        self._qc = qc
        self._hovered = False
        self._corner_inset = 4.0
        self._wipe_t = 0.0
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)
        self._anim_timer.timeout.connect(self._tick_anim)
        self._anim_running = False
        self._active = False
        self._on_click = on_click

        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        self.setToolTip(tooltip)

    def set_color(self, qc):
        self._qc = qc
        self.update()

    def set_active(self, active: bool):
        self._active = active
        self.update()

    def enterEvent(self, event):
        try:
            self._hovered = True
            if not self._anim_running:
                self._anim_running = True
                self._anim_timer.start()
            super().enterEvent(event)

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def leaveEvent(self, event):
        try:
            self._hovered = False
            if not self._anim_running:
                self._anim_running = True
                self._anim_timer.start()
            super().leaveEvent(event)

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def mouseReleaseEvent(self, event):
        try:
            if event.button() == Qt.MouseButton.LeftButton and self._on_click:
                self._on_click()
            super().mouseReleaseEvent(event)

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def _tick_anim(self):
        from ..anim import spring_step
        dt = 16
        self._corner_inset, _ = spring_step(self._corner_inset, 1.0 if self._hovered else 4.0, dt, 250, 0.02)
        self._wipe_t, _ = spring_step(self._wipe_t, 1.0 if self._hovered else 0.0, dt, 600, 0.01)

        still = (
            abs((1.0 if self._hovered else 4.0) - self._corner_inset) > 0.02 or
            abs((1.0 if self._hovered else 0.0) - self._wipe_t) > 0.01
        )
        if not still:
            self._anim_running = False
            self._anim_timer.stop()
        self.update()

    def _draw_corner_bracket(self, p, w, h, corner_len, thick, color, inset, pos):
        p.setBrush(color)
        p.setPen(Qt.PenStyle.NoPen)
        ins = int(round(inset))
        if pos == "tl":
            p.drawRect(ins, 1, corner_len, thick)
            p.drawRect(1, ins, thick, corner_len)
        elif pos == "tr":
            p.drawRect(w - 1 - ins - corner_len, 1, corner_len, thick)
            p.drawRect(w - 1 - thick, ins, thick, corner_len)
        elif pos == "bl":
            p.drawRect(ins, h - 1 - thick, corner_len, thick)
            p.drawRect(1, h - 1 - ins - corner_len, thick, corner_len)
        elif pos == "br":
            p.drawRect(w - 1 - ins - corner_len, h - 1 - thick, corner_len, thick)
            p.drawRect(w - 1 - thick, h - 1 - ins - corner_len, thick, corner_len)

    def paintEvent(self, event):
        try:
            _pt0 = _time.perf_counter()
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            w, h = self.width(), self.height()

                    # Dark inset background
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 40))
            p.drawRect(1, 1, w - 1, h - 1)

                    # Color fill
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self._qc)
            p.drawRect(1, 1, w - 2, h - 2)

            L = self._qc.lightnessF()
            fg = QColor(0, 0, 0) if L > 0.65 else QColor(255, 255, 255)

                    # Active indicator — hatch + corner brackets (same as ColorBtn's set_border)
            if self._active:
                p.save()
                p.translate(w / 2, h / 2)
                p.rotate(29)
                half = self._HATCH_HALF
                stripe = QColor(fg)
                stripe.setAlpha(int(0.2 * 255))
                p.setPen(QPen(stripe, 1))
                for x in range(-half, half, 5):
                    p.drawLine(x, -half, x, half)
                p.restore()
                self._draw_corner_bracket(p, w, h, 8, 1, fg, 2, "tl")
                self._draw_corner_bracket(p, w, h, 8, 1, fg, 2, "tr")
                self._draw_corner_bracket(p, w, h, 8, 1, fg, 2, "bl")
                self._draw_corner_bracket(p, w, h, 8, 1, fg, 2, "br")

                    # Diagonal wipe
            wt = self._wipe_t
            if wt > 0.01:
                fg_w = QColor(fg)
                fg_w.setAlpha(int(wt * 0.18 * 255))
                path = QPainterPath()
                p1x = -0.01 * w + (0 + 0.01 * w) * wt
                p2x = -0.01 * w + (2.0 * w + 0.01 * w) * wt
                p3x = -1.0 * w + (w + 1.0 * w) * wt
                p4x = -0.01 * w + (0 + 0.01 * w) * wt
                path.moveTo(p1x, 0)
                path.lineTo(p2x, 0)
                path.lineTo(p3x, h)
                path.lineTo(p4x, h)
                path.closeSubpath()
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(fg_w)
                p.drawPath(path)

                    # Corner brackets — animate on hover
            if self._hovered or self._corner_inset < 4.0:
                self._draw_corner_bracket(p, w, h, 8, 1, fg, self._corner_inset, "tl")
                self._draw_corner_bracket(p, w, h, 8, 1, fg, self._corner_inset, "tr")
                self._draw_corner_bracket(p, w, h, 8, 1, fg, self._corner_inset, "bl")
                self._draw_corner_bracket(p, w, h, 8, 1, fg, self._corner_inset, "br")

            p.end()
            _dt_ms = (_time.perf_counter() - _pt0) * 1000
            _anim.end_paint("MiniChip", _dt_ms)
            _fprof.record_paint(_widget_id(self), _dt_ms, self)


        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
class BalanceHint(QWidget):
    """Cluster legend for local colors."""

    CLUSTER_COLORS = ["#DBBC7F", "#7FBBB3", "#E67E80", "#859289"]
    CLUSTER_NAMES = ["Anchor", "Support", "Accent", "Neutral"]

    def __init__(self, parent=None):
        super().__init__(parent)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(4)
        self._btns = []
        self._last_cluster_count = -1

    def refresh(self, slots, clusters=None, active_cluster_idx=-1, on_select=None):
        n = len(clusters) if clusters else 0
        if n <= 1:
            if self._btns:
                for btn in self._btns:
                    btn.deleteLater()
                self._btns.clear()
                self._last_cluster_count = -1
            self._layout.setSpacing(4)
            return
        if n != self._last_cluster_count:
            for btn in self._btns:
                btn.deleteLater()
            self._btns.clear()
            for ci in range(n):
                btn = QPushButton()
                btn.setFixedHeight(18)
                if on_select:
                    btn.clicked.connect(lambda checked, idx=ci: on_select(idx))
                self._btns.append(btn)
                self._layout.addWidget(btn)
            self._last_cluster_count = n
        for ci, btn in enumerate(self._btns):
            if ci >= n:
                btn.hide()
                continue
            btn.show()
            cluster = clusters[ci]
            c = self.CLUSTER_COLORS[ci % len(self.CLUSTER_COLORS)]
            name = self.CLUSTER_NAMES[ci % len(self.CLUSTER_NAMES)]
            btn.setText(f"● {name} ({len(cluster.colors)})")
            is_active = ci == active_cluster_idx
            if is_active:
                btn.setStyleSheet(
                    f"QPushButton {{ font-size:7px; color:#D3C6AA; background:#3D484D; "
                    f"border:1px solid {c}; border-radius:2px; padding:0px 4px; }}"
                )
            else:
                btn.setStyleSheet(
                    f"QPushButton {{ font-size:7px; color:#859289; background:#343F44; "
                    f"border:1px solid #475258; border-radius:2px; padding:0px 4px; }}"
                    f"QPushButton:hover {{ background:#3D484D; color:#D3C6AA; border-color:{c}; }}"
                )
        self._layout.setSpacing(4)


class IconManager:
    """Modern SVG icon system."""

    SVG_ICONS = {
        "sun": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M8 12a4 4 0 1 0 8 0a4 4 0 1 0 -8 0"/>
            <path d="M3 12h1m8 -9v1m8 8h1m-9 8v1m-6.4 -15.4l.7 .7m12.1 -.7l-.7 .7m0 11.4l.7 .7m-12.1 -.7l-.7 .7"/>
        </svg>''',
        "moon": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 3c.132 0 .263 0 .393 0a7.5 7.5 0 0 0 7.92 12.446a9 9 0 1 1 -8.313 -12.454l0 .008"/>
        </svg>''',
        "cloud": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M6.657 18c-2.572 0 -4.657 -2.007 -4.657 -4.483c0 -2.475 2.085 -4.482 4.657 -4.482c.393 -1.762 1.794 -3.2 3.675 -3.773c1.88 -.572 3.956 -.193 5.444 1c1.488 1.19 2.162 3.007 1.77 4.769h.99c1.913 0 3.464 1.56 3.464 3.486c0 1.927 -1.551 3.487 -3.465 3.487h-11.878"/>
        </svg>''',
        "bulb": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M3 12h1m8 -9v1m8 8h1m-15.4 -6.4l.7 .7m12.1 -.7l-.7 .7"/>
            <path d="M9 16a5 5 0 1 1 6 0a3.5 3.5 0 0 0 -1 3a2 2 0 0 1 -4 0a3.5 3.5 0 0 0 -1 -3"/>
            <path d="M9.7 17l4.6 0"/>
        </svg>''',
        "softbox": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <rect x="4" y="4" width="16" height="12" rx="1"/>
            <path d="M9 4v12M15 4v12"/>
            <path d="M8 20h8"/>
        </svg>''',
        "ring": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <circle cx="12" cy="12" r="6"/>
            <circle cx="12" cy="12" r="2"/>
            <path d="M12 2v4m0 12v4M2 12h4m12 0h4"/>
        </svg>''',
        "fluor": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <rect x="3" y="9" width="18" height="6" rx="1"/>
            <path d="M8 9V6h8v3"/>
        </svg>''',
        "led": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <rect x="5" y="5" width="14" height="14" rx="2"/>
            <path d="M12 12m-1.5 0a1.5 1.5 0 1 0 3 0a1.5 1.5 0 1 0 -3 0"/>
        </svg>''',
        "spot": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 4l6 14H6l6 -14"/>
            <path d="M12 11l1.5 4h-3l1.5 -4"/>
        </svg>''',
        "hmi": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <rect x="4" y="3" width="16" height="10" rx="1"/>
            <path d="M12 13v4"/>
            <path d="M8 20h8"/>
        </svg>''',
        "metal": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M6 5h12l3 5l-8.5 9.5a.7 .7 0 0 1 -1 0l-8.5 -9.5l3 -5"/>
            <path d="M10 12l-2 -2.2l.6 -1"/>
        </svg>''',
        "cloth": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M15 4l6 2v5h-3v8a1 1 0 0 1 -1 1h-10a1 1 0 0 1 -1 -1v-8h-3v-5l6 -2a3 3 0 0 0 6 0"/>
        </svg>''',
        "skin": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M8 7a4 4 0 1 0 8 0a4 4 0 0 0 -8 0"/>
            <path d="M6 21v-2a4 4 0 0 1 4 -4h4a4 4 0 0 1 4 4v2"/>
        </svg>''',
        "wax": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="#DBBC7F" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 3q1 4 4 6.5t3 5.5a1 1 0 0 1-14 0 5 5 0 0 1 1-3 1 1 0 0 0 5 0c0-2-1.5-3-1.5-5q0-2 2.5-4"/>
        </svg>''',
        "leaf": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M5 21c.5 -4.5 2.5 -8 7 -10"/>
            <path d="M9 18c6.218 0 10.5 -3.288 11 -12v-2h-4.014c-9 0 -11.986 4 -12 9c0 1 0 3 2 5h3l.014 0"/>
        </svg>''',
        "plastic": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M10 5h4v-2a1 1 0 0 0 -1 -1h-2a1 1 0 0 0 -1 1v2"/>
            <path d="M14 3.5c0 1.626 .507 3.212 1.45 4.537l.05 .07a8.093 8.093 0 0 1 1.5 4.694v6.199a2 2 0 0 1 -2 2h-6a2 2 0 0 1 -2 -2v-6.2c0 -1.682 .524 -3.322 1.5 -4.693l.05 -.07a7.823 7.823 0 0 0 1.45 -4.537"/>
            <path d="M7 14.803a2.4 2.4 0 0 0 1 -.803a2.4 2.4 0 0 1 2 -1a2.4 2.4 0 0 1 2 1a2.4 2.4 0 0 0 2 1a2.4 2.4 0 0 0 2 -1a2.4 2.4 0 0 1 1 -.805"/>
        </svg>''',
        "glass": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M8 21h8"/>
            <path d="M12 16v5"/>
            <path d="M17 5l1 6c0 3.012 -2.686 5 -6 5s-6 -1.988 -6 -5l1 -6"/>
            <path d="M7 5a5 2 0 1 0 10 0a5 2 0 1 0 -10 0"/>
        </svg>''',
        "tree": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 13l-2 -2"/>
            <path d="M12 12l2 -2"/>
            <path d="M12 21v-13"/>
            <path d="M9.824 16a3 3 0 0 1 -2.743 -3.69a3 3 0 0 1 .304 -4.833a3 3 0 0 1 4.615 -3.707a3 3 0 0 1 4.614 3.707a3 3 0 0 1 .305 4.833a3 3 0 0 1 -2.919 3.695h-4l-.176 -.005"/>
        </svg>''',
        "mountain": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M3 20h18l-6.921 -14.612a2.3 2.3 0 0 0 -4.158 0l-6.921 14.612"/>
            <path d="M7.5 11l2 2.5l2.5 -2.5l2 3l2.5 -2"/>
        </svg>''',
        "palette": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 21a9 9 0 0 1 0 -18c4.97 0 9 3.582 9 8c0 1.06 -.474 2.078 -1.318 2.828c-.844 .75 -1.989 1.172 -3.182 1.172h-2.5a2 2 0 0 0 -1 3.75a1.3 1.3 0 0 1 -1 2.25"/>
            <path d="M7.5 10.5a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"/>
            <path d="M11.5 7.5a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"/>
            <path d="M15.5 10.5a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"/>
        </svg>''',
        "capture": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M4 8v-2a2 2 0 0 1 2 -2h2"/>
            <path d="M4 16v2a2 2 0 0 0 2 2h2"/>
            <path d="M16 4h2a2 2 0 0 1 2 2v2"/>
            <path d="M16 20h2a2 2 0 0 0 2 -2v-2"/>
            <path d="M9 12a3 3 0 1 0 6 0a3 3 0 1 0 -6 0"/>
        </svg>''',
        "capture-off": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M4 16v2a2 2 0 0 0 2 2h2"/>
            <path d="M16 4h2a2 2 0 0 1 2 2v2"/>
            <path d="M16 20h2c.554 0 1.055 -.225 1.417 -.589"/>
            <path d="M9.87 9.887a3 3 0 0 0 4.255 4.23m.58 -3.416a3.012 3.012 0 0 0 -1.4 -1.403"/>
            <path d="M4 8v-2c0 -.548 .22 -1.044 .577 -1.405"/>
            <path d="M3 3l18 18"/>
        </svg>''',
        "snowflake": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M10 4l2 1l2 -1"/>
            <path d="M12 2v6.5l3 1.72"/>
            <path d="M17.928 6.268l.134 2.232l1.866 1.232"/>
            <path d="M20.66 7l-5.629 3.25l.01 3.458"/>
            <path d="M19.928 14.268l-1.866 1.232l-.134 2.232"/>
            <path d="M20.66 17l-5.629 -3.25l-2.99 1.738"/>
            <path d="M14 20l-2 -1l-2 1"/>
            <path d="M12 22v-6.5l-3 -1.72"/>
            <path d="M6.072 17.732l-.134 -2.232l-1.866 -1.232"/>
            <path d="M3.34 17l5.629 -3.25l-.01 -3.458"/>
            <path d="M4.072 9.732l1.866 -1.232l.134 -2.232"/>
            <path d="M3.34 7l5.629 3.25l2.99 -1.738"/>
        </svg>''',
        "droplet": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M7.502 19.423c2.602 2.105 6.395 2.105 8.996 0c2.602 -2.105 3.262 -5.708 1.566 -8.546l-4.89 -7.26c-.42 -.625 -1.287 -.803 -1.936 -.397a1.376 1.376 0 0 0 -.41 .397l-4.893 7.26c-1.695 2.838 -1.035 6.441 1.567 8.546"/>
        </svg>''',
        "wax": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M7.502 19.423c2.602 2.105 6.395 2.105 8.996 0c2.602 -2.105 3.262 -5.708 1.566 -8.546l-4.89 -7.26c-.42 -.625 -1.287 -.803 -1.936 -.397a1.376 1.376 0 0 0 -.41 .397l-4.893 7.26c-1.695 2.838 -1.035 6.441 1.567 8.546"/>
        </svg>''',
        "waves": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M3 7a4 4 0 0 1 4 -4h10a4 4 0 0 1 4 4v10a4 4 0 0 1 -4 4h-10a4 4 0 0 1 -4 -4z"/>
        </svg>''',
        "gem": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 3a4 4 0 0 1 4 4c0 2 -2 3 -4 5c-2 -2 -4 -3 -4 -5a4 4 0 0 1 4 -4z"/>
            <path d="M6 21l2 -7m8 7l-2 -7"/>
            <path d="M6 21h12"/>
        </svg>''',
        "sparkles": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M16 18a2 2 0 0 1 2 2a2 2 0 0 1 2 -2a2 2 0 0 1 -2 -2a2 2 0 0 1 -2 2m0 -12a2 2 0 0 1 2 2a2 2 0 0 1 2 -2a2 2 0 0 1 -2 -2a2 2 0 0 1 -2 2m-7 12a6 6 0 0 1 6 -6a6 6 0 0 1 -6 -6a6 6 0 0 1 -6 6a6 6 0 0 1 6 6"/>
        </svg>''',
        "hard": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M19.875 6.27a2.225 2.225 0 0 1 1.125 1.948v7.284c0 .809 -.443 1.555 -1.158 1.948l-6.75 4.27a2.269 2.269 0 0 1 -2.184 0l-6.75 -4.27a2.225 2.225 0 0 1 -1.158 -1.948v-7.285c0 -.809 .443 -1.554 1.158 -1.947l6.75 -3.98a2.33 2.33 0 0 1 2.25 0l6.75 3.98h-.033"/>
        </svg>''',
        "roughness": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M6 3l-3 3"/>
            <path d="M21 18l-3 3"/>
            <path d="M11 3l-8 8"/>
            <path d="M16 3l-13 13"/>
            <path d="M21 3l-18 18"/>
            <path d="M21 8l-13 13"/>
            <path d="M21 13l-8 8"/>
        </svg>''',
        "hue_shift": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 21a9 9 0 0 1 0 -18c4.97 0 9 3.582 9 8c0 1.06 -.474 2.078 -1.318 2.828c-.844 .75 -1.989 1.172 -3.182 1.172h-2.5a2 2 0 0 0 -1 3.75a1.3 1.3 0 0 1 -1 2.25"/>
            <path d="M7.5 10.5a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"/>
            <path d="M11.5 7.5a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"/>
            <path d="M15.5 10.5a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"/>
        </svg>''',
        "sss": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M8 6a2 2 0 0 1 2 -2h8a2 2 0 0 1 2 2v8a2 2 0 0 1 -2 2h-8a2 2 0 0 1 -2 -2l0 -8"/>
            <path d="M16 16v2a2 2 0 0 1 -2 2h-8a2 2 0 0 1 -2 -2v-8a2 2 0 0 1 2 -2h2"/>
        </svg>''',
        "ao": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 6a2 2 0 1 0 4 0a2 2 0 1 0 -4 0"/>
            <path d="M4 6l8 0"/>
            <path d="M16 6l4 0"/>
            <path d="M6 12a2 2 0 1 0 4 0a2 2 0 1 0 -4 0"/>
            <path d="M4 12l2 0"/>
            <path d="M10 12l10 0"/>
            <path d="M15 18a2 2 0 1 0 4 0a2 2 0 1 0 -4 0"/>
            <path d="M4 18l11 0"/>
            <path d="M19 18l1 0"/>
        </svg>''',
        "adjustments-horizontal": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 6a2 2 0 1 0 4 0a2 2 0 1 0 -4 0"/>
            <path d="M4 6l8 0"/>
            <path d="M16 6l4 0"/>
            <path d="M6 12a2 2 0 1 0 4 0a2 2 0 1 0 -4 0"/>
            <path d="M4 12l2 0"/>
            <path d="M10 12l10 0"/>
            <path d="M15 18a2 2 0 1 0 4 0a2 2 0 1 0 -4 0"/>
            <path d="M4 18l11 0"/>
            <path d="M19 18l1 0"/>
        </svg>''',
        "transition-right": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M18 3a3 3 0 0 1 3 3v12a3 3 0 0 1 -3 3"/>
            <path d="M3 18v-12a3 3 0 1 1 6 0v12a3 3 0 0 1 -6 0"/>
            <path d="M9 12h8"/>
            <path d="M14 15l3 -3l-3 -3"/>
        </svg>''',
        "reset": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M20 11a8.1 8.1 0 0 0 -15.5 -2m-.5 -4v4h4"/>
            <path d="M4 13a8.1 8.1 0 0 0 15.5 2m.5 4v-4h-4"/>
        </svg>''',
        "pin": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M15 4.5l-4 4l-4 1.5l-1.5 1.5l7 7l1.5 -1.5l1.5 -4l4 -4"/>
            <path d="M9 15l-4.5 4.5"/>
            <path d="M14.5 4l5.5 5.5"/>
        </svg>''',
        "brush": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M3 21v-4a4 4 0 1 1 4 4h-4"/>
            <path d="M21 3a16 16 0 0 0 -12.8 10.2"/>
            <path d="M21 3a16 16 0 0 1 -10.2 12.8"/>
            <path d="M10.6 9a9 9 0 0 1 4.4 4.4"/>
        </svg>''',
        "brush-off": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M3 17a4 4 0 1 1 4 4h-4v-4z"/>
            <path d="M21 3a16 16 0 0 0 -9.309 4.704m-1.795 2.212a15.993 15.993 0 0 0 -1.696 3.284"/>
            <path d="M21 3a16 16 0 0 1 -4.697 9.302m-2.195 1.786a15.993 15.993 0 0 1 -3.308 1.712"/>
            <path d="M3 3l18 18"/>
        </svg>''',
        "info": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M3 12a9 9 0 1 0 18 0a9 9 0 0 0 -18 0"/>
            <path d="M12 9h.01"/>
            <path d="M11 12h1v4h1"/>
        </svg>''',
        "help": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M3 12a9 9 0 1 0 18 0a9 9 0 0 0 -18 0"/>
            <path d="M12 16v.01"/>
            <path d="M12 13a2 2 0 0 0 .914 -3.782a1.98 1.98 0 0 0 -2.414 .483"/>
        </svg>''',
    }

    def __init__(self, krita_instance):
        self.krita = krita_instance
        self._cache = {}

    def get_icon(self, name: str, size: int = 20, color: str = "#D3C6AA") -> QIcon:
        cache_key = f"{name}_{size}_{color}"
        if cache_key in self._cache:
            return self._cache[cache_key]
        if name in self.SVG_ICONS:
            import re
            svg = self.SVG_ICONS[name]
            svg = re.sub(r'stroke="[^"]*"', f'stroke="{color}"', svg)
            svg = re.sub(r'fill="(?!none)[^"]*"', f'fill="{color}"', svg)
            pixmap = self._svg_to_pixmap(svg, size)
            icon = QIcon(pixmap)
            self._cache[cache_key] = icon
            return icon
        icon = self._text_to_icon(name[:1].upper(), size)
        self._cache[cache_key] = icon
        return icon

    def _svg_to_pixmap(self, svg_string: str, size: int) -> QPixmap:
        renderer = QSvgRenderer(QByteArray(svg_string.encode('utf-8')))
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        return pixmap

    def _text_to_icon(self, text: str, size: int) -> QIcon:
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setPen(QColor(180, 180, 180))
        font = QFont()
        font.setPixelSize(int(size * 0.7))
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, text)
        painter.end()
        return QIcon(pixmap)


class HoverIconBtn(QPushButton):
    """QPushButton with white icon → green on hover."""

    def __init__(self, icons, name, size, parent=None):
        super().__init__(parent)
        self._icons = icons
        self._icon_name = name
        self._icon_size = size
        self._white = icons.get_icon(name, size, "#859289")
        self._green = icons.get_icon(name, size, "#A7C080")
        self.setIcon(self._white)
        self.setIconSize(QSize(size, size))
        self.setStyleSheet("QPushButton { border: none; background: transparent; padding: 0; }")
        self.toggled.connect(lambda checked: self._update_icon())

    def _update_icon(self):
        self.setIcon(self._green if (self.isChecked() or self.underMouse()) else self._white)

    def refresh_icon(self):
        self._white = self._icons.get_icon(self._icon_name, self._icon_size, "#859289")
        self._green = self._icons.get_icon(self._icon_name, self._icon_size, "#A7C080")
        self._update_icon()

    def enterEvent(self, event):
        try:
            self._update_icon()
            super().enterEvent(event)

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def leaveEvent(self, event):
        try:
            self._update_icon()
            super().leaveEvent(event)

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def paintEvent(self, event):
        try:
            super().paintEvent(event)
            if self.isChecked():
                p = QPainter(self)
                p.setRenderHint(QPainter.RenderHint.Antialiasing)
                w, h = self.width(), self.height()
                bc = QColor(0xA7, 0xC0, 0x80)
                ins = 2
                cl = 8
                bw = 1
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(bc)
                p.drawRect(ins, 1, cl, bw)
                p.drawRect(1, ins, bw, cl)
                p.drawRect(w - 1 - ins - cl, 1, cl, bw)
                p.drawRect(w - 1 - bw, ins, bw, cl)
                p.drawRect(ins, h - 1 - bw, cl, bw)
                p.drawRect(1, h - 1 - ins - cl, bw, cl)
                p.drawRect(w - 1 - ins - cl, h - 1 - bw, cl, bw)
                p.drawRect(w - 1 - bw, h - 1 - ins - cl, bw, cl)
                p.end()


        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
class CategoryButton(QPushButton):
    """Small button showing current material category with dropdown menu."""

    category_changed = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(70)
        self.setFixedHeight(22)
        self._category = "metals"
        self._update_text()
        self.clicked.connect(self._show_menu)
        self.setStyleSheet("""
            QPushButton {
                background: #343F44; border: 1px solid #475258;
                border-radius: 3px; color: #9DA9A0;
                font-size: 9px; font-weight: bold;
                padding: 0 6px;
            }
            QPushButton:hover { background: #3D484D; color: #D3C6AA; border-color: #A7C080; }
        """)

    def set_category(self, key: str):
        self._category = key
        self._update_text()

    def _update_text(self):
        label = CATEGORY_LABELS.get(self._category, "?")
        self.setText(f"{label} \u25be")

    def _show_menu(self):
        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu { background: #1E2326; border: 1px solid #475258;
                   color: #D3C6AA; padding: 4px; }
            QMenu::item { padding: 4px 12px; border-radius: 3px; }
            QMenu::item:selected { background: #3D484D; }
        """)
        for key in MATERIAL_LIBRARY:
            label = CATEGORY_LABELS.get(key, key)
            action = menu.addAction(label)
            action.setData(key)
            if key == self._category:
                action.setCheckable(True)
                action.setChecked(True)
        try:
            from PyQt6.QtCore import QPoint
        except ImportError:
            from PyQt5.QtCore import QPoint
        action = menu.exec(self.mapToGlobal(QPoint(0, self.height())))
        if action:
            new_cat = action.data()
            if new_cat and new_cat != self._category:
                self._category = new_cat
                self._update_text()
                self.category_changed.emit(new_cat)


class MaterialCycler(QWidget):
    """Cycling material selector: click to advance, shift+click to go back,
    wheel to cycle, ctrl+wheel to blend, right-click for structured menu.
    Shows dirty dot when sliders have been tweaked away from a preset."""

    material_changed = pyqtSignal(str)
    material_blended = pyqtSignal(str, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        try:
            from PyQt6.QtCore import Qt
            from PyQt6.QtWidgets import QSizePolicy
        except ImportError:
            from PyQt5.QtCore import Qt
            from PyQt5.QtWidgets import QSizePolicy
        self.setFixedHeight(22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        self._category = "metals"
        self._index = 0
        self._materials = []
        self._hover = False
        self._dirty = False
        self._favorites = set()

        self._font_normal = QFont("Arial")
        self._font_normal.setPixelSize(9)
        self._font_bold = QFont("Arial")
        self._font_bold.setPixelSize(9)
        self._font_bold.setBold(True)
        self._font_star = QFont("Arial")
        self._font_star.setPixelSize(8)

    def set_category(self, category: str, materials: list, index: int = 0):
        self._category = category
        self._materials = materials
        self._index = max(0, min(index, len(materials) - 1)) if materials else 0
        self.update()

    def set_index(self, index: int):
        if self._materials:
            self._index = max(0, min(index, len(self._materials) - 1))
            self.update()

    def set_dirty(self, dirty: bool):
        self._dirty = dirty
        self.update()

    def set_favorites(self, favorites: set):
        self._favorites = favorites
        self.update()

    def current_key(self) -> str:
        if self._materials:
            return self._materials[self._index][0]
        return ""

    def current_name(self) -> str:
        if self._materials:
            return self._materials[self._index][1]
        return ""

    def paintEvent(self, event):
        try:
            try:
                from PyQt6.QtCore import QRect, Qt
            except ImportError:
                from PyQt5.QtCore import QRect, Qt
            align = Qt.AlignmentFlag.AlignCenter if hasattr(Qt, 'AlignmentFlag') else Qt.AlignmentFlag.AlignCenter

            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)

            bg = QColor("#343F44") if not self._hover else QColor("#3D484D")
            painter.fillRect(self.rect(), bg)

            painter.setPen(QPen(QColor("#475258"), 1))
            painter.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 3, 3)

            if self._index > 0:
                painter.setPen(QPen(QColor("#859289")))
                painter.setFont(self._font_normal)
                painter.drawText(QRect(4, 0, 14, self.height()), align, "\u25c0")

            painter.setPen(QPen(QColor("#D3C6AA") if self._hover else QColor("#9DA9A0")))
            painter.setFont(self._font_bold)
            name_rect = QRect(20, 0, self.width() - 40, self.height())
            painter.drawText(name_rect, align, self.current_name())

            if self._index < len(self._materials) - 1:
                painter.setPen(QPen(QColor("#859289")))
                painter.setFont(self._font_normal)
                painter.drawText(QRect(self.width() - 18, 0, 14, self.height()),
                                 align, "\u25b6")

                    # Dirty indicator: small amber dot top-right
            if self._dirty:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor("#DBBC7F"))
                painter.drawEllipse(self.width() - 10, 2, 6, 6)

                    # Favorite star: small gold star top-left (overlaps prev arrow area)
            key = self.current_key()
            if key in self._favorites:
                painter.setPen(QPen(QColor("#DBBC7F")))
                painter.setFont(self._font_star)
                painter.drawText(QRect(self.width() - 22, 0, 14, self.height()),
                                 align, "\u2605")

            painter.end()

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def enterEvent(self, event):
        try:
            self._hover = True
            self.update()

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def leaveEvent(self, event):
        try:
            self._hover = False
            self.update()

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def mousePressEvent(self, event):
        try:
            try:
                from PyQt6.QtCore import Qt
            except ImportError:
                from PyQt5.QtCore import Qt
            left = Qt.MouseButton.LeftButton if hasattr(Qt.MouseButton, 'LeftButton') else Qt.MouseButton.LeftButton
            right = Qt.MouseButton.RightButton if hasattr(Qt.MouseButton, 'RightButton') else Qt.MouseButton.RightButton
            shift = Qt.KeyboardModifier.ShiftModifier if hasattr(Qt.KeyboardModifier, 'ShiftModifier') else Qt.KeyboardModifier.ShiftModifier
            if event.button() == left:
                if event.modifiers() & shift:
                    self._cycle(-1)
                else:
                    self._cycle(1)
            elif event.button() == right:
                self._show_menu()

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def wheelEvent(self, event):
        try:
            try:
                from PyQt6.QtCore import Qt
            except ImportError:
                from PyQt5.QtCore import Qt
            ctrl = Qt.KeyboardModifier.ControlModifier if hasattr(Qt.KeyboardModifier, 'ControlModifier') else Qt.KeyboardModifier.ControlModifier
            if event.modifiers() & ctrl:
                    # Ctrl+wheel: blend 10% toward next/prev material
                delta = event.angleDelta().y()
                direction = 1 if delta > 0 else -1
                self._blend_toward(direction, 0.1)
            else:
                delta = event.angleDelta().y()
                self._cycle(1 if delta > 0 else -1)

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def _cycle(self, direction: int):
        if not self._materials:
            return
        self._index = (self._index + direction) % len(self._materials)
        self.update()
        self.material_changed.emit(self.current_key())

    def select_by_key(self, key: str) -> bool:
        """Select a material by its key. Returns True if found in current materials."""
        for i, (k, name) in enumerate(self._materials):
            if k == key:
                self._index = i
                self.update()
                return True
        return False

    def _blend_toward(self, direction: int, amount: float):
        """Blend current material toward adjacent material by `amount` (0..1)."""
        if not self._materials or len(self._materials) < 2:
            return
        cur_key = self.current_key()
        nxt_idx = (self._index + direction) % len(self._materials)
        nxt_key = self._materials[nxt_idx][0]
        self.material_blended.emit(cur_key, amount if direction > 0 else -amount)

    def _show_menu(self):
        """Structured menu: Favorites, Recent, Category submenus."""
        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu { background: #1E2326; border: 1px solid #475258;
                   color: #D3C6AA; padding: 4px; }
            QMenu::item { padding: 4px 16px; border-radius: 3px; }
            QMenu::item:selected { background: #3D484D; }
            QMenu::separator { height: 1px; background: #475258; margin: 2px 6px; }
        """)

        # ── Search/Filter action ───────────────────────────────────────────────
        search_action = menu.addAction("\U0001F50D Search materials…")
        search_action.setData(("search",))
        menu.addSeparator()

        # ── Favorites section ──────────────────────────────────────────────────
        if self._favorites:
            fav_items = []
            for key, name in self._materials:
                if key in self._favorites:
                    fav_items.append((key, name))
            if fav_items:
                star_menu = menu.addMenu("\u2605 Favorites")
                star_menu.setStyleSheet(menu.styleSheet())
                for key, name in fav_items:
                    action = star_menu.addAction(name)
                    action.setData(("material", key))
                    if key == self.current_key():
                        action.setCheckable(True)
                        action.setChecked(True)
                menu.addSeparator()

        # ── Recent section ─────────────────────────────────────────────────────
        recent_keys = []
        if hasattr(self, '_recent_keys'):
            recent_keys = self._recent_keys
        if recent_keys:
            recent_menu = menu.addMenu("\u23F0 Recent")
            recent_menu.setStyleSheet(menu.styleSheet())
            for key in recent_keys[:5]:
                name = self._key_to_name(key)
                action = recent_menu.addAction(name)
                action.setData(("material", key))
                if key == self.current_key():
                    action.setCheckable(True)
                    action.setChecked(True)
            menu.addSeparator()

        # ── Current category materials ─────────────────────────────────────────
        for i, (key, name) in enumerate(self._materials):
            action = menu.addAction(name)
            action.setData(("material", key))
            if i == self._index:
                action.setCheckable(True)
                action.setChecked(True)

        try:
            from PyQt6.QtCore import QPoint
        except ImportError:
            from PyQt5.QtCore import QPoint
        action = menu.exec(self.mapToGlobal(QPoint(0, self.height())))
        if action:
            data = action.data()
            if data and isinstance(data, tuple):
                if data[0] == "material":
                    selected_key = data[1]
                    for i, (key, name) in enumerate(self._materials):
                        if key == selected_key:
                            self._index = i
                            self.update()
                            self.material_changed.emit(selected_key)
                            return
                    self.update()
                    self.material_changed.emit(selected_key)
                elif data[0] == "search":
                    self._open_search_dialog()

    def _key_to_name(self, key: str) -> str:
        for k, name in self._materials:
            if k == key:
                return name
        return key

    def _open_search_dialog(self):
        """Open a searchable material picker dialog."""
        try:
            try:
                from PyQt6.QtWidgets import QDialog, QVBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QLabel
                from PyQt6.QtCore import Qt
            except ImportError:
                from PyQt5.QtWidgets import QDialog, QVBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QLabel
                from PyQt5.QtCore import Qt

            dialog = QDialog(self)
            dialog.setWindowTitle("Search Materials")
            dialog.setMinimumWidth(350)
            dialog.setMinimumHeight(400)
            dialog.setStyleSheet("""
                QDialog { background: #1E2326; }
                QLineEdit { background: #343F44; color: #D3C6AA; border: 1px solid #475258; border-radius: 4px; padding: 6px; font-size: 11px; }
                QLineEdit:focus { border-color: #A7C080; }
                QListWidget { background: #1E2326; color: #D3C6AA; border: 1px solid #475258; border-radius: 4px; font-size: 11px; outline: none; }
                QListWidget::item { padding: 6px 8px; border-radius: 3px; }
                QListWidget::item:selected { background: #3D484D; color: #A7C080; }
                QListWidget::item:hover { background: #3D484D; }
                QLabel { color: #859289; font-size: 10px; }
            """)

            layout = QVBoxLayout(dialog)
            layout.setContentsMargins(12, 12, 12, 12)
            layout.setSpacing(8)

            # Search input
            search_input = QLineEdit()
            search_input.setPlaceholderText("Search materials… (type to filter)")
            search_input.setFocus()
            layout.addWidget(search_input)

            # Results list
            results_list = QListWidget()
            results_list.setAlternatingRowColors(False)
            layout.addWidget(results_list)

            # Status label
            status_label = QLabel(f"Total: {len(self._materials)} materials")
            layout.addWidget(status_label)

            def populate_list(filter_text=""):
                results_list.clear()
                filter_text = filter_text.lower().strip()
                count = 0
                for key, name in self._materials:
                    if not filter_text or filter_text in key.lower() or filter_text in name.lower():
                        item = QListWidgetItem(f"{name}  ({key})")
                        item.setData(Qt.UserRole, key)
                        results_list.addItem(item)
                        count += 1
                status_label.setText(f"Showing: {count} / {len(self._materials)} materials")

            def on_select():
                current = results_list.currentItem()
                if current:
                    key = current.data(Qt.UserRole)
                    if self.select_by_key(key):
                        self.material_changed.emit(key)
                    dialog.accept()

            populate_list()
            search_input.textChanged.connect(populate_list)
            results_list.itemDoubleClicked.connect(on_select)
            results_list.itemActivated.connect(on_select)

            # Enter key to select
            def key_press(e):
                if e.key() == Qt.Key_Return or e.key() == Qt.Key_Enter:
                    on_select()
            dialog.keyPressEvent = key_press

            dialog.exec()

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()

    def set_recent_keys(self, keys: list):
        """Set the recent material keys for display in the menu."""
        self._recent_keys = keys


class CollapsibleSection(QWidget):
    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self._title = title
        self._hovered = False
        self._checked = True
        self._indicator_visible = False
        self._pulse_start_ms = 0
        self._pulse_timer = None
        self._header_font = QFont()
        self._header_font.setBold(True)
        self._header_font.setPixelSize(10)
        self._hatch_pen = QPen(QColor(0x3C, 0x48, 0x41, 140), 1.5)
        self._cached_hatch_half = 0
        self._cached_hatch_w = 0

        self.content_area = QWidget()
        self.content_area.setStyleSheet("background: #1E2326;")
        self.content_layout = QVBoxLayout()
        self.content_layout.setContentsMargins(10, 6, 6, 6)
        self.content_layout.setSpacing(4)
        self.content_area.setLayout(self.content_layout)
        main_layout = QVBoxLayout()
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(2)

        self.header = QWidget()
        self.header.setFixedHeight(16)
        self.header.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header.mousePressEvent = lambda e: self._toggle()
        self.header.enterEvent = lambda e: (setattr(self, '_hovered', True) or self.header.update())
        self.header.leaveEvent = lambda e: (setattr(self, '_hovered', False) or self.header.update())
        self.header.paintEvent = self._paint_header

        main_layout.addWidget(self.header)
        main_layout.addWidget(self.content_area)
        self.setLayout(main_layout)

    def set_indicator(self, visible: bool):
        if visible and not self._indicator_visible:
            self._pulse_start_ms = QDateTime.currentMSecsSinceEpoch()
            if self._pulse_timer is None:
                self._pulse_timer = QTimer(self)
                self._pulse_timer.setInterval(33)
                self._pulse_timer.timeout.connect(self._pulse_tick)
            self._pulse_timer.start()
        elif not visible:
            if self._pulse_timer is not None:
                self._pulse_timer.stop()
            self._pulse_start_ms = 0
        self._indicator_visible = visible
        self.header.update()

    def _pulse_tick(self):
        elapsed = QDateTime.currentMSecsSinceEpoch() - self._pulse_start_ms
        if elapsed > 1500 or not self._indicator_visible:
            if self._pulse_timer is not None:
                self._pulse_timer.stop()
            self.header.update()
            return
        self.header.update()

    def _toggle(self):
        self._checked = not self._checked
        self.content_area.setVisible(self._checked)
        self.header.update()

    def set_expanded(self, expanded: bool):
        """Set the expanded/collapsed state."""
        self._checked = expanded
        self.content_area.setVisible(self._checked)
        self.header.update()

    def is_expanded(self) -> bool:
        """Return whether the section is expanded."""
        return self._checked

    def _paint_header(self, event):
        _pt0 = _time.perf_counter()
        p = QPainter(self.header)
        w, h = self.header.width(), self.header.height()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0x1E, 0x23, 0x26))
        p.drawRect(0, 0, w, h)

        if w != self._cached_hatch_w:
            self._cached_hatch_w = w
            self._cached_hatch_half = (int(math.sqrt(w * w + h * h)) + 10) // 2
        p.save()
        p.translate(w / 2, h / 2)
        p.rotate(29)
        half = self._cached_hatch_half
        p.setPen(self._hatch_pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for x in range(-half, half, 5):
            p.drawLine(x, -half, x, half)
        p.restore()

        arrow = "\u25bc" if self._checked else "\u25b6"
        p.setFont(self._header_font)
        p.setPen(QColor(0xD3, 0xC6, 0xAA))
        title_text = f"{arrow} {self._title}"
        p.drawText(8, 0, w - 8, h, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, title_text)
        if self._indicator_visible:
            fm = p.fontMetrics()
            text_width = fm.horizontalAdvance(title_text)
            dot_x = 8 + text_width + 6
            p.setPen(Qt.PenStyle.NoPen)
            if self._pulse_start_ms > 0:
                from ..anim import pulse_sine
                elapsed = QDateTime.currentMSecsSinceEpoch() - self._pulse_start_ms
                if elapsed < 1500:
                    pulse = 0.2 + 0.8 * pulse_sine(elapsed, 400)
                    dot_size = int(2 + 4 * pulse_sine(elapsed, 600))
                    dot_alpha = int(255 * pulse)
                else:
                    dot_alpha = 255
                    dot_size = 4
            else:
                dot_alpha = 255
                dot_size = 4
            p.setBrush(QColor(0xD3, 0xC6, 0xAA, dot_alpha))
            p.drawEllipse(dot_x, h // 2 - dot_size // 2, dot_size, dot_size)
        p.end()
        _dt_ms = (_time.perf_counter() - _pt0) * 1000
        _anim.end_paint("SectionHeader", _dt_ms)
        _fprof.record_paint(_widget_id(self), _dt_ms, self)

    def add_widget(self, widget):
        self.content_layout.addWidget(widget)

    def add_layout(self, layout):
        self.content_layout.addLayout(layout)


def create_divider():
    line = QFrame()
    line.setFrameShape(QFrame.Shape.HLine)
    line.setFrameShadow(QFrame.Shadow.Sunken)
    line.setStyleSheet("background: #2D353B; margin: 3px 0;")
    line.setMaximumHeight(2)
    return line

class ColorBtn(QWidget, RippleMixin):
    clicked = pyqtSignal()
    ctrl_clicked = pyqtSignal()
    right_clicked = pyqtSignal(QPoint)
    WARN_THRESHOLD = 0.95

    def __init__(self, color: QColor, label: str = "", parent=None):
        super().__init__(parent)
        RippleMixin.init_ripple(self)
        self.__color = color
        self.__label = label
        self.__warning = False
        self.__border_color = None
        self.__border_width = 0
        self._cluster_dot_color = None
        self.setFixedHeight(28)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hovered = False
        self._pressed = False
        self._last_click_t = 0.0
        self._corner_inset = 4.0
        self._wipe_t = 0.0
        self._hover_scale = 1.0
        self._border_opacity = 1.0
        self._border_fade_active = False
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)
        self._anim_timer.timeout.connect(self._tick_anim)
        self._anim_running = False
        self._cached_hatch_half = 0
        self._cached_hatch_w = 0

    @property
    def color(self):
        return self.__color

    @color.setter
    def color(self, color_comps: list[float]):
        r, g, b, _ = color_comps
        if (abs(r - self.__color.redF()) < 0.001 and
                abs(g - self.__color.greenF()) < 0.001 and
                abs(b - self.__color.blueF()) < 0.001):
            return
        self.__color.setRgbF(r, g, b)
        self._update_tooltip()
        self.update()

    def set_warning(self, warn: bool):
        if self.__warning != warn:
            self.__warning = warn
            self._update_tooltip()
            self.update()

    def set_border(self, color: str = None, width: int = 0):
        self.__border_color = color
        self.__border_width = width
        self.update()

    def clear_border(self):
        self.__border_color = None
        self.__border_width = 0
        self.update()

    def _update_tooltip(self):
        r = int(self.__color.redF() * 255)
        g = int(self.__color.greenF() * 255)
        b = int(self.__color.blueF() * 255)
        hex_val = _qcolor_to_hex(self.__color)
        warn_line = "\n\u26a0\ufe0f Overexposed!" if self.__warning else ""
        self.setToolTip(f"<b>{self.__label}</b><br><span style='color: {hex_val}'>{hex_val}</span><br>RGB: {r}, {g}, {b}{warn_line}<br><small>Click: set foreground<br>Ctrl+Click: add to palette<br>Right-click: more options</small>")

    def enterEvent(self, event):
        try:
            self._hovered = True
            if not self._anim_running:
                self._anim_running = True
                self._anim_timer.start()
            super().enterEvent(event)

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def leaveEvent(self, event):
        try:
            self._hovered = False
            if not self._anim_running:
                self._anim_running = True
                self._anim_timer.start()
            super().leaveEvent(event)

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def _tick_anim(self):
        from ..anim import spring_step, linear_decay
        dt = 16

        self._corner_inset, _ = spring_step(self._corner_inset, 1.0 if self._hovered else 4.0, dt, 250, 0.02)
        self._wipe_t, _ = spring_step(self._wipe_t, 1.0 if self._hovered else 0.0, dt, 600, 0.01)
        self._hover_scale, _ = spring_step(self._hover_scale, 1.02 if self._hovered else 1.0, dt, 150, 0.002)

        if self._border_fade_active:
            self._border_opacity, done = linear_decay(self._border_opacity, dt, 400)
            if done:
                self._border_fade_active = False
                self.__border_color = None
                self.__border_width = 0

        still_animating = (
            abs((1.0 if self._hovered else 4.0) - self._corner_inset) > 0.02 or
            abs((1.0 if self._hovered else 0.0) - self._wipe_t) > 0.01 or
            abs((1.02 if self._hovered else 1.0) - self._hover_scale) > 0.002 or
            self._border_fade_active
        )
        if not still_animating:
            self._anim_running = False
            self._anim_timer.stop()
        self.update()

    def _draw_corner_bracket(self, painter, w, h, corner_len, thick, color, inset, pos):
        painter.setBrush(color)
        painter.setPen(Qt.PenStyle.NoPen)
        ins = int(round(inset))
        if pos == "tl":
            painter.drawRect(ins, 1, corner_len, thick)
            painter.drawRect(1, ins, thick, corner_len)
        elif pos == "tr":
            painter.drawRect(w - 1 - ins - corner_len, 1, corner_len, thick)
            painter.drawRect(w - 1 - thick, ins, thick, corner_len)
        elif pos == "bl":
            painter.drawRect(ins, h - 1 - thick, corner_len, thick)
            painter.drawRect(1, h - 1 - ins - corner_len, thick, corner_len)
        elif pos == "br":
            painter.drawRect(w - 1 - ins - corner_len, h - 1 - thick, corner_len, thick)
            painter.drawRect(w - 1 - thick, h - 1 - ins - corner_len, thick, corner_len)

    def paintEvent(self, event):
        try:
            _pt0 = _time.perf_counter()
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            w, h = self.width(), self.height()

            if w != self._cached_hatch_w:
                self._cached_hatch_w = w
                self._cached_hatch_half = (int(math.sqrt(w * w + h * h)) + 10) // 2

                    # Hover/press scale transform
            if abs(self._hover_scale - 1.0) > 0.001 or self._pressed:
                scale = self._hover_scale
                if self._pressed:
                    scale *= 0.96
                painter.translate(w / 2, h / 2)
                painter.scale(scale, scale)
                painter.translate(-w / 2, -h / 2)

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, 40))
            painter.drawRect(1, 1, w-1, h-1)

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self.__color)
            painter.drawRect(1, 1, w-2, h-2)

            inset = 0
            if self.__border_color and self.__border_width > 0:
                L = self.__color.lightnessF()
                fg_c = QColor(0, 0, 0) if L > 0.65 else QColor(255, 255, 255)
                bop = max(0.0, min(1.0, self._border_opacity))
                painter.save()
                painter.translate(w / 2, h / 2)
                painter.rotate(29)
                half = self._cached_hatch_half
                stripe = QColor(fg_c)
                stripe.setAlpha(int(0.2 * 255 * bop))
                painter.setPen(QPen(stripe, 1))
                for x in range(-half, half, 5):
                    painter.drawLine(x, -half, x, half)
                painter.restore()
                bracket_c = QColor(fg_c)
                bracket_c.setAlpha(int(255 * bop))
                self._draw_corner_bracket(painter, w, h, 8, 1, bracket_c, 2, "tl")
                self._draw_corner_bracket(painter, w, h, 8, 1, bracket_c, 2, "tr")
                self._draw_corner_bracket(painter, w, h, 8, 1, bracket_c, 2, "bl")
                self._draw_corner_bracket(painter, w, h, 8, 1, bracket_c, 2, "br")
                    # ── Cluster dot indicator ──
            if self._cluster_dot_color:
                painter.setBrush(QColor(self._cluster_dot_color))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(3, 3, 5, 5)
            if self.__warning:
                pen = QPen(QColor(255, 80, 0, 220), 3)
                painter.setPen(pen)
                for offset in [0, 6, 12]:
                    x1 = max(inset+2, w-6-offset)
                    y1 = inset+2
                    x2 = w-inset-2
                    y2 = min(h-inset-2, 6+offset)
                    painter.drawLine(x1, y1, x2, y2)
            self.paint_ripples(painter)

                    # ── Foreground color (white/black based on chip lightness) ──
            L = self.__color.lightnessF()
            fg = QColor(0, 0, 0) if L > 0.65 else QColor(255, 255, 255)

                    # ── ::after — Diagonal wipe fill ──
            wt = self._wipe_t
            if wt > 0.01:
                fg_w = QColor(fg)
                fg_w.setAlpha(int(wt * 0.18 * 255))
                path = QPainterPath()
                        # CSS clip-path: polygon(-1% 0%, -1% 0%, -100% 100%, -1% 100%)
                        #           → polygon(0% 0%, 200% 0%, 100% 100%, 0% 100%)
                p1x = -0.01 * w + (0 + 0.01 * w) * wt
                p2x = -0.01 * w + (2.0 * w + 0.01 * w) * wt
                p3x = -1.0 * w + (w + 1.0 * w) * wt
                p4x = -0.01 * w + (0 + 0.01 * w) * wt
                path.moveTo(p1x, 0)
                path.lineTo(p2x, 0)
                path.lineTo(p3x, h)
                path.lineTo(p4x, h)
                path.closeSubpath()
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(fg_w)
                painter.drawPath(path)

                    # ── ::before — Corner caps ──
            if self._hovered or self._corner_inset < 4.0:
                fg.setAlpha(255)
                cl = 8
                ct = 1
                ins = int(round(self._corner_inset))
                self._draw_corner_bracket(painter, w, h, cl, ct, fg, ins, "tl")
                self._draw_corner_bracket(painter, w, h, cl, ct, fg, ins, "tr")
                self._draw_corner_bracket(painter, w, h, cl, ct, fg, ins, "bl")
                self._draw_corner_bracket(painter, w, h, cl, ct, fg, ins, "br")

            painter.end()
            _dt_ms = (_time.perf_counter() - _pt0) * 1000
            _anim.end_paint("ColorBtn", _dt_ms)
            _fprof.record_paint(_widget_id(self), _dt_ms, self)

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def mousePressEvent(self, event):
        try:
            if event.button() == Qt.MouseButton.LeftButton:
                # Post-render cooldown: a real press precedes any render, but the
                # phantom loop's synthetic press arrives *right after* a swatch
                # render repaints the button under the cursor. Swallow presses
                # inside the window so the re-routed pair can't arm+fire.
                if _time.monotonic() < _XH_RENDER_COOLDOWN_UNTIL:
                    super().mousePressEvent(event)
                    return
                if not event.spontaneous():
                    super().mousePressEvent(event)
                    return
                self._pressed = True
                self.update()
                event.accept()
                return
            super().mousePressEvent(event)

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def mouseReleaseEvent(self, event):
        try:
            try:
                is_left = event.button() == Qt.MouseButton.LeftButton
                is_right = event.button() == Qt.MouseButton.RightButton
                is_ctrl = QApplication.keyboardModifiers() & Qt.KeyboardModifier.ControlModifier
            except AttributeError:
                is_left = event.button() == Qt.MouseButton.LeftButton
                is_right = event.button() == Qt.MouseButton.RightButton
                is_ctrl = QApplication.keyboardModifiers() & Qt.KeyboardModifier.ControlModifier
            if is_left:
                # Swallow synthetic releases outright — a real click always
                # comes from the window system.
                if not event.spontaneous():
                    return
                # A click is only real when a spontaneous press on THIS button
                # preceded the release. Events re-routed from an unrelated
                # gesture arrive as a lone release — swallow those too.
                if not self._pressed:
                    return
                self._pressed = False
                self.update()
                self.start_ripple(event.pos().x(), event.pos().y())
                # Per-button repeat guard: a real click PRECEDES the render that
                # repaints this button; the phantom loop's click FOLLOWS it,
                # re-clicking the *same* button (R1 -> R1) within milliseconds.
                # Block a 2nd click on the same button within 1.5s — the user
                # already selected that color, so this only swallows phantoms.
                _now = _time.monotonic()
                if _now - self._last_click_t < 1.5:
                    return
                self._last_click_t = _now
                if is_ctrl:
                    self.ctrl_clicked.emit()
                else:
                    self.clicked.emit()
            elif is_right:
                self.right_clicked.emit(self.mapToGlobal(event.pos()))

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()

##XHANDLEDBRAND##