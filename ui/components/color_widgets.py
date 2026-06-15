try:
    from PyQt6.QtWidgets import (
        QHBoxLayout, QVBoxLayout, QWidget, QPushButton,
        QMenu, QFrame, QApplication,
    )
    from PyQt6.QtGui import QPixmap, QPainter, QPainterPath, QColor, QFont, QIcon, QPen
    from PyQt6.QtCore import pyqtSlot, pyqtSignal, Qt, QPoint, QSize, QByteArray, QTimer
except:
    from PyQt5.QtWidgets import (
        QHBoxLayout, QVBoxLayout, QWidget, QPushButton,
        QMenu, QFrame, QApplication,
    )
    from PyQt5.QtGui import QPixmap, QPainter, QPainterPath, QColor, QFont, QIcon, QPen
    from PyQt5.QtCore import pyqtSlot, pyqtSignal, Qt, QPoint, QSize, QByteArray, QTimer
    from PyQt5.QtSvg import QSvgRenderer

import math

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
from .palette_observer import RippleMixin
from ...compute.color_kernel import (
    oklch_to_srgb_array as _oklch_to_srgb_array,
    oklch_to_p3_array as _oklch_to_p3_array,
)


def _qcolor_to_hex(qcolor: QColor) -> str:
    r = int(qcolor.redF() * 255)
    g = int(qcolor.greenF() * 255)
    b = int(qcolor.blueF() * 255)
    return f"#{r:02X}{g:02X}{b:02X}"


# ════════════════════════════════════════════════════════════════════════════
# PHASE 3: CUSTOM CHIP CLASS WITH HOVER PREVIEW
# ════════════════════════════════════════════════════════════════════════════

class JourneyChip(QPushButton, RippleMixin):
    """
    Enhanced chip with:
    - Hover preview with color info (RGB, HSV, Hex)
    - Click to set foreground color with visual feedback
    """
    _selected_chip = None

    def __init__(self, color_manager, path_type, index):
        super().__init__()
        self.color_manager = color_manager
        self.path_type = path_type
        self.index = index
        RippleMixin.init_ripple(self)

        self.setFixedSize(20, 20)
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet("border: none; border-radius: 2px; background-color: #4F585E; padding: 0px;")

        self.journey_color = None
        self.is_accent = False

        # Hover effects
        self.setMouseTracking(True)
        self.enter_timer = QTimer()
        self.enter_timer.setSingleShot(True)
        self.enter_timer.timeout.connect(self.show_preview_tooltip)

    def mouseReleaseEvent(self, event):
        """Handle mouse click directly."""
        if event.button() == Qt.LeftButton:
            self.start_ripple(event.pos().x(), event.pos().y())
            self.on_clicked()
        super().mouseReleaseEvent(event)

    def enterEvent(self, event):
        super().enterEvent(event)
        if self.journey_color:
            self.enter_timer.start(500)

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self.enter_timer.stop()

    def show_preview_tooltip(self):
        if not self.journey_color:
            return
        try:
            r, g, b, a = get_managed_color_comps(self.journey_color)
            q_color = QColor.fromRgbF(r, g, b, a)
            h, s, v = q_color.getHsv()[:3]
            hex_color = q_color.name().upper()
            rgb_text = f"RGB({int(r*255)}, {int(g*255)}, {int(b*255)})"
            hsv_text = f"HSV({h}, {int(s/255*100)}%, {int(v/255*100)}%)"
            self.setToolTip(f"{hex_color}\n{rgb_text}\n{hsv_text}")
        except:
            pass

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setClipRect(self.rect())
        self.paint_ripples(p)
        p.end()

    @pyqtSlot()
    def on_clicked(self):
        """Handle chip click - set foreground color with visual feedback."""
        print(f"on_clicked called on Chip {self.index} ({self.path_type})")

        if not self.journey_color:
            print("  No journey_color, returning")
            return

        try:
            # Clear previous selection
            if JourneyChip._selected_chip is not None and JourneyChip._selected_chip != self:
                JourneyChip._selected_chip._clear_selection_internal()

            # Set the foreground color
            self.color_manager.app.try_set_foreground_color(self.journey_color)

            # Set this chip as selected
            JourneyChip._selected_chip = self
            self._show_selection()

            # Clear journey discoverability indicator on first interaction
            if not self.color_manager._journey_used_this_session:
                self.color_manager._journey_used_this_session = True
                self.color_manager.hue_journey_section.set_indicator(False)

            print(f"  Success! _selected_chip = {JourneyChip._selected_chip}")

        except Exception as e:
            print(f"  Error: {e}")

    def _show_selection(self):
        if not self.journey_color:
            return
        try:
            r, g, b, a = get_managed_color_comps(self.journey_color)
            q_color = QColor.fromRgbF(r, g, b, a)
        except:
            q_color = QColor(79, 88, 94)

        self.setStyleSheet(
            f"border: 2px solid #D3C6AA; border-radius: 2px; "
            f"background-color: {q_color.name()}; padding: 0px;"
        )

    def _clear_selection_internal(self):
        """Clear selection - NO border on unselected chips."""
        if not self.journey_color:
            return

        try:
            r, g, b, a = get_managed_color_comps(self.journey_color)
            q_color = QColor.fromRgbF(r, g, b, a)
        except:
            q_color = QColor(79, 88, 94)

        # NO border on unselected chips
        self.setStyleSheet(
            f"border: none; border-radius: 2px; "
            f"background-color: {q_color.name()}; padding: 0px;"
        )

    def update_style(self):
        """Update chip style based on selection state."""
        if JourneyChip._selected_chip == self:
            # Selected chip - white border
            self._show_selection()
        else:
            # Not selected - NO border at all (clean look)
            self._clear_selection_internal()

    @classmethod
    def clear_all_selections(cls):
        if cls._selected_chip is not None:
            try:
                cls._selected_chip._clear_selection_internal()
            except:
                pass
            cls._selected_chip = None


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
        self.setCursor(Qt.PointingHandCursor)
        self.setMouseTracking(True)
        self.setToolTip(tooltip)

    def set_color(self, qc):
        self._qc = qc
        self.update()

    def set_active(self, active: bool):
        self._active = active
        self.update()

    def enterEvent(self, event):
        self._hovered = True
        if not self._anim_running:
            self._anim_running = True
            self._anim_timer.start()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        if not self._anim_running:
            self._anim_running = True
            self._anim_timer.start()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._on_click:
            self._on_click()
        super().mouseReleaseEvent(event)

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
        p.setPen(Qt.NoPen)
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
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()

        # Dark inset background
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 40))
        p.drawRect(1, 1, w - 1, h - 1)

        # Color fill
        p.setPen(Qt.NoPen)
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
            p.setPen(Qt.NoPen)
            p.setBrush(fg_w)
            p.drawPath(path)

        # Corner brackets — animate on hover
        if self._hovered or self._corner_inset < 4.0:
            self._draw_corner_bracket(p, w, h, 8, 1, fg, self._corner_inset, "tl")
            self._draw_corner_bracket(p, w, h, 8, 1, fg, self._corner_inset, "tr")
            self._draw_corner_bracket(p, w, h, 8, 1, fg, self._corner_inset, "bl")
            self._draw_corner_bracket(p, w, h, 8, 1, fg, self._corner_inset, "br")

        p.end()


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
                    f"QPushButton {{ font-size:7px; color:#859289; background:#2B3336; "
                    f"border:1px solid #3D484D; border-radius:2px; padding:0px 4px; }}"
                    f"QPushButton:hover {{ background:#3D484D; color:#D3C6AA; border-color:{c}; }}"
                )
        self._layout.setSpacing(4)


class IconManager:
    """Modern SVG icon system."""

    SVG_ICONS = {
        "sun": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="#DBBC7F" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <circle cx="12" cy="12" r="4"/>
            <path d="M12 2v2"/><path d="M12 20v2"/>
            <path d="m4.93 4.93 1.41 1.41"/><path d="m17.66 17.66 1.41 1.41"/>
            <path d="M2 12h2"/><path d="M20 12h2"/>
            <path d="m6.34 17.66-1.41 1.41"/><path d="m19.07 4.93-1.41 1.41"/>
        </svg>''',
        "moon": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="#7FBBB3" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <path d="M20.985 12.486a9 9 0 1 1-9.473-9.472c.405-.022.617.46.402.803a6 6 0 0 0 8.268 8.268c.344-.215.825-.004.803.401"/>
        </svg>''',
        "cloud": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="#9DA9A0" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <path d="M17.5 19H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9Z"/>
        </svg>''',
        "bulb": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="#E69875" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <path d="M15 14c.2-1 .7-1.7 1.5-2.5 1-.9 1.5-2.2 1.5-3.5A6 6 0 0 0 6 8c0 1 .2 2.2 1.5 3.5.7.7 1.3 1.5 1.5 2.5"/>
            <path d="M9 18h6"/><path d="M10 22h4"/>
        </svg>''',
        "metal": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="#9DA9A0" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <path d="M10.5 3 8 9l4 13 4-13-2.5-6"/>
            <path d="M17 3a2 2 0 0 1 1.6.8l3 4a2 2 0 0 1 .013 2.382l-7.99 10.986a2 2 0 0 1-3.247 0l-7.99-10.986A2 2 0 0 1 2.4 7.8l2.998-3.997A2 2 0 0 1 7 3z"/>
            <path d="M2 9h20"/>
        </svg>''',
        "cloth": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="#E67E80" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <path d="M20.38 3.46 16 2a4 4 0 0 1-8 0L3.62 3.46a2 2 0 0 0-1.34 2.23l.58 3.47a1 1 0 0 0 .99.84H6v10c0 1.1.9 2 2 2h8a2 2 0 0 0 2-2V10h2.15a1 1 0 0 0 .99-.84l.58-3.47a2 2 0 0 0-1.34-2.23z"/>
        </svg>''',
        "skin": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="#E69875" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <circle cx="12" cy="12" r="10"/>
            <path d="M8 14s1.5 2 4 2 4-2 4-2"/>
            <line x1="9" x2="9.01" y1="9" y2="9"/><line x1="15" x2="15.01" y1="9" y2="9"/>
        </svg>''',
        "wax": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="#DBBC7F" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 3q1 4 4 6.5t3 5.5a1 1 0 0 1-14 0 5 5 0 0 1 1-3 1 1 0 0 0 5 0c0-2-1.5-3-1.5-5q0-2 2.5-4"/>
        </svg>''',
        "leaf": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="#A7C080" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <path d="M11 20A7 7 0 0 1 9.8 6.1C15.5 5 17 4.48 19 2c1 2 2 4.18 2 8 0 5.5-4.78 10-10 10Z"/>
            <path d="M2 21c0-3 1.85-5.36 5.08-6C9.5 14.52 12 13 13 12"/>
        </svg>''',
        "plastic": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="#7FBBB3" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/>
            <path d="m3.3 7 8.7 5 8.7-5"/><path d="M12 22V12"/>
        </svg>''',
        "glass": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="#83C092" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <path d="M8 22h8"/><path d="M7 10h10"/>
            <path d="M12 15v7"/>
            <path d="M12 15a5 5 0 0 0 5-5c0-2-.5-4-2-8H9c-1.5 4-2 6-2 8a5 5 0 0 0 5 5Z"/>
        </svg>''',
        "tree": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="#A7C080" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <path d="M17 22v-2"/><path d="M9 18h6"/>
            <path d="M12 18H7a2 2 0 0 1-2-2V7l5-5 5 5v9a2 2 0 0 1-2 2Z"/>
            <path d="M12 5v-2"/>
        </svg>''',
        "mountain": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="#9DA9A0" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <path d="m8 3 4 8 5-5 5 15H2L8 3z"/>
        </svg>''',
        "snowflake": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="#7FBBB3" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <line x1="2" x2="22" y1="12" y2="12"/>
            <path d="M12 2v20"/><path d="m20 16-4-4 4-4"/>
            <path d="m4 8 4 4-4 4"/><path d="m16 4-4 4-4-4"/>
            <path d="m8 20 4-4 4 4"/>
        </svg>''',
        "droplet": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="#7FBBB3" stroke-width="1.5" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 22a7 7 0 0 0 7-7c0-2-1-3.9-3-5.5s-3.5-4-4-6.5c-.5 2.5-2 4.9-4 6.5C6 11.1 5 13 5 15a7 7 0 0 0 7 7z"/>
        </svg>''',
        "waves": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="#DBBC7F" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <path d="M2 6c.6.5 1.2 1 2.5 1C7 7 7 5 9.5 5c2.6 0 2.4 2 5 2 2.5 0 2.5-2 5-2 1.3 0 1.9.5 2.5 1"/>
            <path d="M2 12c.6.5 1.2 1 2.5 1 2.5 0 2.5-2 5-2 2.6 0 2.4 2 5 2 2.5 0 2.5-2 5-2 1.3 0 1.9.5 2.5 1"/>
            <path d="M2 18c.6.5 1.2 1 2.5 1 2.5 0 2.5-2 5-2 2.6 0 2.4 2 5 2 2.5 0 2.5-2 5-2 1.3 0 1.9.5 2.5 1"/>
        </svg>''',
        "gem": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="#DBBC7F" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <path d="M6 3h12l4 6-10 13L2 9Z"/>
            <path d="M11 3 8 9l4 13 4-13-3-6"/>
            <path d="M2 9h20"/>
        </svg>''',
        "sparkles": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="#9DA9A0" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <path d="M9.937 15.5A2 2 0 0 0 8.5 14.063l-6.135-1.582a.5.5 0 0 1 0-.962L8.5 9.936A2 2 0 0 0 9.937 8.5l1.582-6.135a.5.5 0 0 1 .963 0L14.063 8.5A2 2 0 0 0 15.5 9.937l6.135 1.581a.5.5 0 0 1 0 .964L15.5 14.063a2 2 0 0 0-1.437 1.437l-1.582 6.135a.5.5 0 0 1-.963 0z"/>
            <path d="M20 3v4"/><path d="M22 5h-4"/>
        </svg>''',
        "hard": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="#7FBBB3" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/>
            <path d="m3.3 7 8.7 5 8.7-5"/><path d="M12 22V12"/>
        </svg>''',
        "roughness": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="#859289" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <rect width="18" height="18" x="3" y="3" rx="2"/>
            <path d="M3 9h18"/><path d="M3 15h18"/>
            <path d="M9 3v18"/><path d="M15 3v18"/>
        </svg>''',
        "hue_shift": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="#7A8478" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 22a1 1 0 0 1 0-20 10 9 0 0 1 10 9 5 5 0 0 1-5 5h-2.25a1.75 1.75 0 0 0-1.4 2.8l.3.4a1.75 1.75 0 0 1-1.4 2.8z"/>
            <circle cx="13.5" cy="6.5" r=".5" fill="#7A8478"/><circle cx="17.5" cy="10.5" r=".5" fill="#7A8478"/>
            <circle cx="6.5" cy="12.5" r=".5" fill="#7A8478"/><circle cx="8.5" cy="7.5" r=".5" fill="#7A8478"/>
        </svg>''',
        "sss": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="#D699B6" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83z"/>
            <path d="M2 12a1 1 0 0 0 .58.91l8.6 3.91a2 2 0 0 0 1.65 0l8.58-3.9A1 1 0 0 0 22 12"/>
            <path d="M2 17a1 1 0 0 0 .58.91l8.6 3.91a2 2 0 0 0 1.65 0l8.58-3.9A1 1 0 0 0 22 17"/>
        </svg>''',
        "ao": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="#7A8478" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <circle cx="12" cy="12" r="10"/>
            <path d="M12 18a6 6 0 0 0 0-12v12z" fill="#7A8478"/>
        </svg>''',
        "reset": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="#A7C080" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/>
            <path d="M3 3v5h5"/>
        </svg>''',
        "pin": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="#E69875" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 17v5"/><path d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V7a1 1 0 0 1 1-1 2 2 0 0 0 0-4H8a2 2 0 0 0 0 4 1 1 0 0 1 1 1z"/>
        </svg>''',
        "info": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="#7FBBB3" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <circle cx="12" cy="12" r="10"/>
            <path d="M12 16v-4"/><path d="M12 8h.01"/>
        </svg>''',
        "help": '''<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="none" stroke="#D699B6" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <circle cx="12" cy="12" r="10"/>
            <path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3"/>
            <path d="M12 17h.01"/>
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
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        return pixmap

    def _text_to_icon(self, text: str, size: int) -> QIcon:
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setPen(QColor(180, 180, 180))
        font = QFont()
        font.setPixelSize(int(size * 0.7))
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(pixmap.rect(), Qt.AlignCenter, text)
        painter.end()
        return QIcon(pixmap)


class HoverIconBtn(QPushButton):
    """QPushButton with white icon → green on hover."""

    def __init__(self, icons, name, size, parent=None):
        super().__init__(parent)
        self._white = icons.get_icon(name, size, "#859289")
        self._green = icons.get_icon(name, size, "#A7C080")
        self.setIcon(self._white)
        self.setIconSize(QSize(size, size))
        self.setStyleSheet("QPushButton { border: none; background: transparent; padding: 0; }")
        self.toggled.connect(lambda checked: self._update_icon())

    def _update_icon(self):
        self.setIcon(self._green if (self.isChecked() or self.underMouse()) else self._white)

    def enterEvent(self, event):
        self._update_icon()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._update_icon()
        super().leaveEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.isChecked():
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            w, h = self.width(), self.height()
            bc = QColor(0xA7, 0xC0, 0x80)
            ins = 2
            cl = 8
            bw = 1
            p.setPen(Qt.NoPen)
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
                background: #2A2F33; border: 1px solid #505860;
                border-radius: 3px; color: #A0A8B0;
                font-size: 9px; font-weight: bold;
                padding: 0 6px;
            }
            QPushButton:hover { background: #343A3F; color: #D0D5D8; }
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
            QMenu { background: #1E2326; border: 1px solid #505860;
                   color: #D0D5D8; padding: 4px; }
            QMenu::item { padding: 4px 12px; border-radius: 3px; }
            QMenu::item:selected { background: #3D4550; }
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
        except:
            from PyQt5.QtCore import QPoint
        action = menu.exec_(self.mapToGlobal(QPoint(0, self.height())))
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
        except:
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
            from PyQt6.QtCore import QRect, Qt
        except:
            from PyQt5.QtCore import QRect, Qt
        align = Qt.AlignmentFlag.AlignCenter if hasattr(Qt, 'AlignmentFlag') else Qt.AlignCenter

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        bg = QColor("#2A2F33") if not self._hover else QColor("#343A3F")
        painter.fillRect(self.rect(), bg)

        painter.setPen(QPen(QColor("#505860"), 1))
        painter.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 3, 3)

        if self._index > 0:
            painter.setPen(QPen(QColor("#859289")))
            painter.setFont(self._font_normal)
            painter.drawText(QRect(4, 0, 14, self.height()), align, "\u25c0")

        painter.setPen(QPen(QColor("#D0D5D8") if self._hover else QColor("#A0A8B0")))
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
            painter.setBrush(QColor("#E5A54A"))
            painter.drawEllipse(self.width() - 10, 2, 6, 6)

        # Favorite star: small gold star top-left (overlaps prev arrow area)
        key = self.current_key()
        if key in self._favorites:
            painter.setPen(QPen(QColor("#D4A843")))
            f = QFont("Arial")
            f.setPixelSize(8)
            painter.setFont(f)
            painter.drawText(QRect(self.width() - 22, 0, 14, self.height()),
                             align, "\u2605")

        painter.end()

    def enterEvent(self, event):
        self._hover = True
        self.update()

    def leaveEvent(self, event):
        self._hover = False
        self.update()

    def mousePressEvent(self, event):
        try:
            from PyQt6.QtCore import Qt
        except:
            from PyQt5.QtCore import Qt
        left = Qt.MouseButton.LeftButton if hasattr(Qt.MouseButton, 'LeftButton') else Qt.LeftButton
        right = Qt.MouseButton.RightButton if hasattr(Qt.MouseButton, 'RightButton') else Qt.RightButton
        shift = Qt.KeyboardModifier.ShiftModifier if hasattr(Qt.KeyboardModifier, 'ShiftModifier') else Qt.ShiftModifier
        if event.button() == left:
            if event.modifiers() & shift:
                self._cycle(-1)
            else:
                self._cycle(1)
        elif event.button() == right:
            self._show_menu()

    def wheelEvent(self, event):
        try:
            from PyQt6.QtCore import Qt
        except:
            from PyQt5.QtCore import Qt
        ctrl = Qt.KeyboardModifier.ControlModifier if hasattr(Qt.KeyboardModifier, 'ControlModifier') else Qt.ControlModifier
        if event.modifiers() & ctrl:
            # Ctrl+wheel: blend 10% toward next/prev material
            delta = event.angleDelta().y()
            direction = 1 if delta > 0 else -1
            self._blend_toward(direction, 0.1)
        else:
            delta = event.angleDelta().y()
            self._cycle(1 if delta > 0 else -1)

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
            QMenu { background: #1E2326; border: 1px solid #505860;
                   color: #D0D5D8; padding: 4px; }
            QMenu::item { padding: 4px 16px; border-radius: 3px; }
            QMenu::item:selected { background: #3D4550; }
            QMenu::separator { height: 1px; background: #505860; margin: 2px 6px; }
        """)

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
        except:
            from PyQt5.QtCore import QPoint
        action = menu.exec_(self.mapToGlobal(QPoint(0, self.height())))
        if action:
            data = action.data()
            if data and isinstance(data, tuple) and data[0] == "material":
                selected_key = data[1]
                for i, (key, name) in enumerate(self._materials):
                    if key == selected_key:
                        self._index = i
                        self.update()
                        self.material_changed.emit(selected_key)
                        return
                self.update()
                self.material_changed.emit(selected_key)

    def _key_to_name(self, key: str) -> str:
        for k, name in self._materials:
            if k == key:
                return name
        return key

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
        self.header.setCursor(Qt.PointingHandCursor)
        self.header.mousePressEvent = lambda e: self._toggle()
        self.header.enterEvent = lambda e: setattr(self, '_hovered', True) or self.header.update()
        self.header.leaveEvent = lambda e: setattr(self, '_hovered', False) or self.header.update()
        self.header.paintEvent = self._paint_header

        main_layout.addWidget(self.header)
        main_layout.addWidget(self.content_area)
        self.setLayout(main_layout)

    def set_indicator(self, visible: bool):
        if visible and not self._indicator_visible:
            try:
                from PyQt6.QtCore import QDateTime
            except:
                from PyQt5.QtCore import QDateTime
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
        try:
            from PyQt6.QtCore import QDateTime
        except:
            from PyQt5.QtCore import QDateTime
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

    def _paint_header(self, event):
        p = QPainter(self.header)
        w, h = self.header.width(), self.header.height()
        p.setPen(Qt.NoPen)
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
        p.setBrush(Qt.NoBrush)
        for x in range(-half, half, 5):
            p.drawLine(x, -half, x, half)
        p.restore()

        arrow = "\u25bc" if self._checked else "\u25b6"
        p.setFont(self._header_font)
        p.setPen(QColor(0xD3, 0xC6, 0xAA))
        title_text = f"{arrow} {self._title}"
        p.drawText(8, 0, w - 8, h, Qt.AlignLeft | Qt.AlignVCenter, title_text)
        if self._indicator_visible:
            fm = p.fontMetrics()
            text_width = fm.horizontalAdvance(title_text)
            dot_x = 8 + text_width + 6
            p.setPen(Qt.NoPen)
            if self._pulse_start_ms > 0:
                try:
                    from PyQt6.QtCore import QDateTime
                except:
                    from PyQt5.QtCore import QDateTime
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

    def add_widget(self, widget):
        self.content_layout.addWidget(widget)

    def add_layout(self, layout):
        self.content_layout.addLayout(layout)


def create_divider():
    line = QFrame()
    line.setFrameShape(QFrame.HLine)
    line.setFrameShadow(QFrame.Sunken)
    line.setStyleSheet("background: #232A2E; margin: 3px 0;")
    line.setMaximumHeight(2)
    return line

class OKLCHSlider(QWidget):
    """Vertical lightness slider for OKLCHWheel.

    Renders a gradient for the current hue/chroma. Emits ``valueChanged(L)``
    when the user drags the handle. Top = L 1.0, bottom = L 0.0.
    """
    valueChanged = pyqtSignal(float)
    SLIDER_W = 14
    HANDLE_R = 8

    def __init__(self, parent=None):
        super().__init__(parent)
        self._L = 0.65
        self._hue_rad = 0.0
        self._C_norm = 0.0
        self._use_p3 = False
        self._dragging = False
        self._gradient_pix = None
        self.setFixedWidth(self.SLIDER_W + 12)
        self.setMouseTracking(True)
        self.setMinimumHeight(200)

    def set_params(self, L, hue_rad, C_norm, use_p3):
        changed = (abs(L - self._L) > 0.005 or
                   abs(hue_rad - self._hue_rad) > 0.01 or
                   abs(C_norm - self._C_norm) > 0.005 or
                   use_p3 != self._use_p3)
        self._L = L
        self._hue_rad = hue_rad
        self._C_norm = C_norm
        self._use_p3 = use_p3
        if changed:
            self._rebuild_gradient()
        self.update()

    def _rebuild_gradient(self):
        if not _HAS_NUMPY:
            return
        h = self.height() - 8
        if h < 4:
            return
        sw = self.SLIDER_W
        C_val = min(self._C_norm, 1.0) * (0.50 if self._use_p3 else 0.37)
        ys = np.arange(h, dtype=np.float64)
        L_vals = 1.0 - ys / max(h - 1, 1)
        H_vals = np.full(h, self._hue_rad)
        C_vals = np.full(h, C_val)
        if self._use_p3:
            r, g, b = _oklch_to_p3_array(L_vals, C_vals, H_vals)
        else:
            r, g, b = _oklch_to_srgb_array(L_vals, C_vals, H_vals)
        r = np.clip(r, 0, 1)
        g = np.clip(g, 0, 1)
        b = np.clip(b, 0, 1)
        r_col = (r * 255).astype(np.uint8)[:, np.newaxis].repeat(sw, axis=1)
        g_col = (g * 255).astype(np.uint8)[:, np.newaxis].repeat(sw, axis=1)
        b_col = (b * 255).astype(np.uint8)[:, np.newaxis].repeat(sw, axis=1)
        pixels = np.stack([r_col, g_col, b_col], axis=2)
        try:
            from PyQt6.QtGui import QImage
            fmt = QImage.Format.Format_RGB888
        except Exception:
            from PyQt5.QtGui import QImage
            fmt = QImage.Format_RGB888
        qimg = QImage(pixels.tobytes(), sw, h, sw * 3, fmt)
        self._gradient_pix = QPixmap.fromImage(qimg)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._rebuild_gradient()

    def paintEvent(self, event):
        painter = QPainter(self)
        w, h = self.width(), self.height()
        pad = 6
        gx, gy = pad, pad
        gh = h - pad * 2
        gw = self.SLIDER_W

        if self._gradient_pix and self._gradient_pix.height() > 0:
            scaled = self._gradient_pix.scaled(gw, gh, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            painter.setClipRect(gx, gy, gw, gh)
            painter.drawPixmap(gx, gy, scaled)
            painter.setClipping(False)

        painter.setPen(QPen(QColor(71, 82, 88), 1))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(gx, gy, gw, gh, 4, 4)

        handle_y = gy + (1.0 - self._L) * gh
        handle_x = gx + gw // 2
        if self._dragging:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(167, 192, 128, 40))
            painter.drawEllipse(int(handle_x) - 16, int(handle_y) - 16, 32, 32)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(0, 0, 0, 80))
        painter.drawEllipse(int(handle_x) - self.HANDLE_R + 1, int(handle_y) - self.HANDLE_R + 1,
                            self.HANDLE_R * 2, self.HANDLE_R * 2)
        painter.setPen(QPen(QColor(0, 0, 0, 200), 1.5))
        painter.setBrush(QColor(255, 255, 255))
        painter.drawEllipse(int(handle_x) - self.HANDLE_R, int(handle_y) - self.HANDLE_R,
                            self.HANDLE_R * 2, self.HANDLE_R * 2)
        painter.setPen(QPen(QColor(220, 220, 220, 120), 1))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(int(handle_x) - self.HANDLE_R + 2, int(handle_y) - self.HANDLE_R + 2,
                            (self.HANDLE_R - 2) * 2, (self.HANDLE_R - 2) * 2)
        painter.end()

    def mousePressEvent(self, event):
        try:
            left = event.button() == Qt.MouseButton.LeftButton
        except AttributeError:
            left = event.button() == Qt.LeftButton
        if left:
            self._dragging = True
            self._pick_from_y(event.pos().y())

    def mouseMoveEvent(self, event):
        if self._dragging:
            self._pick_from_y(event.pos().y())

    def mouseReleaseEvent(self, event):
        self._dragging = False
        self.update()

    def _pick_from_y(self, y):
        pad = 4
        gh = self.height() - pad * 2
        t = max(0.0, min(1.0, (y - pad) / max(gh, 1)))
        self._L = 1.0 - t
        self.valueChanged.emit(self._L)
        self.update()


class OKLCHWheelContainer(QWidget):
    """Container wrapping OKLCHWheel + vertical L slider.

    Layout: [ OKLCHWheel | OKLCHSlider ]
    Emits ``clicked(L, C)`` combining wheel's H/C with slider's L.
    """
    clicked = pyqtSignal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        from .oklch_wheel import OKLCHWheel
        self._wheel = OKLCHWheel()
        self._slider = OKLCHSlider()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addWidget(self._wheel, 1)
        layout.addWidget(self._slider, 0)
        self._wheel.clicked.connect(self._on_wheel_pick)
        self._slider.valueChanged.connect(self._on_slider_change)

    @property
    def _hue_rad(self):
        return self._wheel._hue_rad

    @_hue_rad.setter
    def _hue_rad(self, v):
        self._wheel._hue_rad = v

    @property
    def C_MAX(self):
        return self._wheel.C_MAX

    @property
    def _use_p3(self):
        return self._wheel._use_p3

    @property
    def _markers(self):
        return self._wheel._markers

    def _on_wheel_pick(self, L, C):
        self._slider.set_params(L, self._wheel._hue_rad, C, self._wheel._use_p3)
        self.clicked.emit(L, C)

    def _on_slider_change(self, L):
        C = self._wheel._last_C
        self._wheel._last_L = L
        self.clicked.emit(L, C)

    def set_gamut(self, use_p3):
        self._wheel.set_gamut(use_p3)
        self._slider._use_p3 = use_p3
        self._slider._rebuild_gradient()
        self._slider.update()

    def set_geometry_mode(self, mode):
        self._wheel.set_geometry_mode(mode)

    def geometry_mode(self):
        return self._wheel.geometry_mode()

    def update_hue(self, hue_rad):
        self._wheel.update_hue(hue_rad)
        self._slider.set_params(self._slider._L, hue_rad, self._slider._C_norm, self._slider._use_p3)

    def set_markers(self, markers):
        self._wheel.set_markers(markers)

    def setVisible(self, visible):
        super().setVisible(visible)

    def resizeEvent(self, event):
        super().resizeEvent(event)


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
        self.setCursor(Qt.PointingHandCursor)
        self._hovered = False
        self._pressed = False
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
        self._hovered = True
        if not self._anim_running:
            self._anim_running = True
            self._anim_timer.start()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        if not self._anim_running:
            self._anim_running = True
            self._anim_timer.start()
        super().leaveEvent(event)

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
        painter.setPen(Qt.NoPen)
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
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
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

        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(0, 0, 0, 40))
        painter.drawRect(1, 1, w-1, h-1)

        painter.setPen(Qt.NoPen)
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
            painter.setPen(Qt.NoPen)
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
            painter.setPen(Qt.NoPen)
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

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._pressed = True
            self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        try:
            is_left = event.button() == Qt.MouseButton.LeftButton
            is_right = event.button() == Qt.MouseButton.RightButton
            is_ctrl = QApplication.keyboardModifiers() & Qt.KeyboardModifier.ControlModifier
        except AttributeError:
            is_left = event.button() == Qt.LeftButton
            is_right = event.button() == Qt.RightButton
            is_ctrl = QApplication.keyboardModifiers() & Qt.ControlModifier
        if is_left:
            self._pressed = False
            self.update()
            self.start_ripple(event.pos().x(), event.pos().y())
            if is_ctrl:
                self.ctrl_clicked.emit()
            else:
                self.clicked.emit()
        elif is_right:
            self.right_clicked.emit(self.mapToGlobal(event.pos()))
