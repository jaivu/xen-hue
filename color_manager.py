try:
    from PyQt6.QtWidgets import (
        QHBoxLayout, QVBoxLayout, QWidget, QScrollArea,
        QPushButton, QApplication, QSlider, QLabel, QMenu,
        QFrame, QGroupBox, QCheckBox, QMessageBox,
        QGridLayout, QComboBox, QSpinBox
    )
    from PyQt6.QtGui import QPixmap, QPainter, QPainterPath, QColor, QClipboard, QFont, QIcon, QPen, QLinearGradient
    from PyQt6.QtCore import pyqtSlot, pyqtSignal, Qt, QPoint, QPointF, QSize, QByteArray, QTimer, QEvent
except:
    from PyQt5.QtWidgets import (
        QHBoxLayout, QVBoxLayout, QWidget, QScrollArea,
        QPushButton, QApplication, QSlider, QLabel, QMenu,
        QFrame, QGroupBox, QCheckBox, QMessageBox,
        QGridLayout, QComboBox, QSpinBox
    )
    from PyQt5.QtGui import QPixmap, QPainter, QPainterPath, QColor, QClipboard, QFont, QIcon, QPen, QLinearGradient
    from PyQt5.QtCore import pyqtSlot, pyqtSignal, Qt, QPoint, QPointF, QSize, QByteArray, QTimer, QEvent
    from PyQt5.QtSvg import QSvgRenderer

from krita import ManagedColor, Krita

from .app import App

try:
    from .lib_xen import mix_pigment, to_hsluv, value_shift, saturation_shift, hue_shift_uv
except ImportError:
    mix_pigment = to_hsluv = value_shift = saturation_shift = hue_shift_uv = None

from .compute.mix_engine import MixMode, mix as mix_colors, mix_strip
from .compute.color_kernel import (
    rgb_to_oklch as _rgb_to_oklch,
    oklch_to_rgb as _oklch_to_srgb,
    oklch_to_srgb_array as _oklch_to_srgb_array,
    oklch_to_p3_array as _oklch_to_p3_array,
)
from .ui.components.color_area import AmploContainer
import math
import time

try:
    import numpy as np
    _HAS_NUMPY = True
except ImportError:
    np = None
    _HAS_NUMPY = False

try:
    from PyQt6.QtWidgets import QOpenGLWidget
    from PyQt6.QtGui import QOpenGLShader, QOpenGLShaderProgram, QImage
    _HAS_QOPENGL = True
except Exception:
    try:
        from PyQt5.QtWidgets import QOpenGLWidget
        from PyQt5.QtGui import QOpenGLShader, QOpenGLShaderProgram, QImage
        _HAS_QOPENGL = True
    except Exception:
        _HAS_QOPENGL = False
        QOpenGLWidget = None

from .core.utils import (
    q_to_managed_color,
    managed_to_q_color,
    delete_layout,
    get_mixed_colors,
    get_color_idx,
    get_managed_color_comps,
    set_managed_color_comps
)
from .core.models import (
    MaterialProfile, MATERIAL_LIBRARY, MATERIAL_FLAT,
    CATEGORY_LABELS, get_material_profile, get_category_materials,
)
from .ui.components.palette_observer import PaletteObserver, RippleMixin
from .ui.components.oklch_wheel import OKLCHWheel
from .core.models import PaletteDescription
from .ui.components.balance_hint import BalanceHint
from .ui.components.toggle_switch import ToggleSwitch
from .ui.components.chip_effect import ChipEffect
from .ui.components.parameter_slider import ParameterSlider
from .compute.hue_journey_engine import generate_hue_journey, HueJourneyParams, oklch_to_srgb
from .compute.cluster_engine import cluster_colors, ColorCluster
from .compute.auto_mix import AutoMixEngine

# Light presets — scientifically accurate color temperatures
# Key colors from CIE standard illuminants, ambient from sky/blackbody
LIGHT_PRESETS = [
    ("sun",   (1.000, 0.953, 0.881), 0.70, (0.723, 0.864, 1.000), 0.20, "Daylight"),
    ("cloud", (0.912, 0.946, 1.000), 0.50, (0.826, 0.904, 1.000), 0.35, "Overcast"),
    ("moon",  (1.000, 0.979, 1.000), 0.18, (0.662, 0.841, 1.000), 0.08, "Moonlight"),
    ("bulb",  (1.000, 0.841, 0.721), 0.60, (1.000, 0.919, 0.876), 0.25, "Tungsten"),
]

SWATCH_LABELS = ["Local", "Key", "Shadow", "Bounce"]
DUPLICATE_SLOT_THRESHOLD = 1.5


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
        from .ui.anim import spring_step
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

        arrow = "▼" if self._checked else "▶"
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
                from .ui.anim import pulse_sine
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
        from .ui.components.oklch_wheel import OKLCHWheel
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
        warn_line = "\n⚠️ Overexposed!" if self.__warning else ""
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
        from .ui.anim import spring_step, linear_decay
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

class ColorManager(QWidget):
    def __init__(self, app: App, name, parent=None):
        super().__init__(parent)
        self.app = app
        self.name = name
        self.color_lock = False
        self.last_selected_btn = None
        self.icons = IconManager(app.krita_instance)
        self._chip_effect = ChipEffect(self)
        self.main_light_color_btn = None
        self.ambient_light_color_btn = None
        self.color_lock_btn = None
        self.key_intensity_slider = None
        self.amb_intensity_slider = None
        self.bounce_intensity_slider = None
        self.key_intensity_label = None
        self.amb_intensity_label = None
        self.bounce_intensity_label = None
        self.roughness_slider = None
        self.roughness_label = None
        self.metallic_slider = None
        self.metallic_label = None
        self.hueshift_amt_slider = None
        self.hueshift_amt_label = None
        self.hueshift_warm_slider = None
        self.hueshift_warm_label = None
        self.sss_slider = None
        self.sss_label = None
        self.ao_slider = None
        self.ao_label = None
        self.bind_capture_btn = None
        self.bind_clear_btn = None
        self.bind_status_lbl = None
        self.color_btns = [ColorBtn(QColor.fromRgbF(1.0, 1.0, 1.0), SWATCH_LABELS[i], self) for i in range(4)]
        self.oklch_box = AmploContainer(self)
        self.status_label = QLabel("")
        self.status_label.setStyleSheet("font-size: 9px; color: #9DA9A0; font-style: italic;")
        self.status_label.setAlignment(Qt.AlignCenter)
        self.status_label.setMaximumHeight(18)

        # ⚡ PERFORMANCE FIX #1: Debounce timers to prevent UI stalls
        try:
            from PyQt6.QtCore import QTimer
        except:
            from PyQt5.QtCore import QTimer
        
        self._update_colors_timer = QTimer()
        self._update_colors_timer.setSingleShot(True)
        self._update_colors_timer.setInterval(33)  # ~30fps debounce (33ms)
        self._update_colors_timer.timeout.connect(self._debounce_update_colors_callback)
        
        self._save_settings_timer = QTimer()
        self._save_settings_timer.setSingleShot(True)
        self._save_settings_timer.setInterval(500)  # Save 500ms after last change
        self._save_settings_timer.timeout.connect(self._debounce_save_settings_callback)
        self._prev_active_local_idx = -2  # Sentinel: never matches initial state
        self._mix_mode = MixMode.PERCEPTUAL
        self._mix_strip_a = (0.8, 0.6, 0.2)
        self._mix_strip_b = (0.2, 0.4, 0.8)
        # Main container for local color chips (vertical layout for wrapping)
        self.locals_chips_container = QWidget()
        self.locals_chips_main_layout = QVBoxLayout()
        self.locals_chips_main_layout.setSpacing(2)
        self.locals_chips_main_layout.setContentsMargins(0, 0, 0, 0)
        self.locals_chips_container.setLayout(self.locals_chips_main_layout)
        self.balance_hint = BalanceHint(self)

        self.palette_observer = PaletteObserver(self)
        self.palette_observer.palette_selected.connect(self._on_palette_selected)
        self.balance_hint.setVisible(True)

        # Journey Strip
        self.journey_light_chips = []
        self.journey_shadow_chips = []
        self._clusters: list = []
        self._active_cluster_idx = 0
        self._last_active_chip = None
        self._selected_cluster_chip_idx = -1
        self.journey_container = None
        self.hierarchy_hint_label = None
        self._journey_used_this_session = False
        self._bind_flash_timer = None
        self._bind_flash_count = 0
        
        # Light preset buttons (for exclusive selection)
        self._light_preset_btns = []

        self.setup_journey_strip_with_mood()
        self.setup_ui()

        # Auto-mix engine
        self.auto_mix_engine = AutoMixEngine(self.app, parent=self)
        self.auto_mix_engine.mode = self.app.auto_mix_mode
        self.auto_mix_engine.mix_strength = self.app.auto_mix_strength
        self.auto_mix_engine.mix_radius = self.app.auto_mix_radius
        self.auto_mix_engine.quality = self.app.auto_mix_quality
        self.app._auto_mix_engine = self.auto_mix_engine

        # ⚡ Refresh UI to show persisted local colors
        # This ensures colors loaded from load_settings() appear in the chips panel
        self._rebuild_locals_row()
        self.palette_observer.refresh(self.app.local_colors)

    def setup_ui(self):
        main_layout = QVBoxLayout()
        main_layout.setSpacing(8)
        main_layout.setContentsMargins(6, 6, 6, 6)
        self.setLayout(main_layout)



        # ═══════════════════════════════════════════════════════════════════════
        # BUILD ALL SECTIONS
        # ═══════════════════════════════════════════════════════════════════════

        # ── LIGHTING ─────────────────────────────────────────────────────────
        lighting_section = CollapsibleSection("LIGHTING")
        top_row = QHBoxLayout()
        self.color_lock_btn = ToggleSwitch()
        self.color_lock_btn.setToolTip(f"Lock swatches [{self.app.shortcut_lock}]\n\nPrevent swatches from updating when changing foreground color")
        self.color_lock_btn.toggled.connect(self._on_lock_toggled)

        def _safe_color(mc, fallback):
            try:
                if self.app.canvas is not None:
                    return managed_to_q_color(self.app.canvas, mc)
            except:
                pass
            return fallback

        self.main_light_color_btn = ColorBtn(_safe_color(self.app.main_light.color, QColor.fromRgbF(1.000, 0.953, 0.881)), "Key Light")
        self.main_light_color_btn.setMinimumWidth(60)
        self.main_light_color_btn.clicked.connect(lambda: self.app.try_set_foreground_color(self.app.main_light.color))
        self.main_light_color_btn.ctrl_clicked.connect(self.slot_set_key_light)
        self.ambient_light_color_btn = ColorBtn(_safe_color(self.app.ambient_light.color, QColor.fromRgbF(0.149, 0.471, 1.0)), "Ambient Light")
        self.ambient_light_color_btn.setMinimumWidth(60)
        self.ambient_light_color_btn.clicked.connect(lambda: self.app.try_set_foreground_color(self.app.ambient_light.color))
        self.ambient_light_color_btn.ctrl_clicked.connect(self.slot_set_ambient_light)
        top_row.addWidget(self.color_lock_btn)
        top_row.addWidget(self.main_light_color_btn)
        top_row.addWidget(self.ambient_light_color_btn)
        top_row.addStretch()
        lighting_section.add_layout(top_row)

        preset_row = QHBoxLayout()
        preset_lbl = QLabel("Preset:")
        preset_lbl.setStyleSheet("font-size: 9px; color: #9DA9A0;")
        preset_row.addWidget(preset_lbl)
        self._light_preset_btns = []
        for icon_name, key_rgb, key_i, amb_rgb, amb_i, name in LIGHT_PRESETS:
            btn = HoverIconBtn(self.icons, icon_name, 18)
            btn.setFixedSize(29, 23)
            btn.setCheckable(True)
            btn.setToolTip(f"<b>{name}</b><br>Key: {int(key_i*100)}%<br>Ambient: {int(amb_i*100)}%")
            btn.clicked.connect(lambda checked, b=btn, k=key_rgb, ki=key_i, a=amb_rgb, ai=amb_i: self._apply_light_preset(b, k, ki, a, ai))
            btn.toggled.connect(lambda checked, b=btn: self._on_light_preset_toggled(b, checked))
            self._chip_effect.apply(btn)
            preset_row.addWidget(btn)
            self._light_preset_btns.append(btn)
        preset_row.addStretch()
        reset_btn = HoverIconBtn(self.icons, "reset", 16)
        reset_btn.setFixedSize(23, 23)
        reset_btn.setToolTip("Reset to defaults")
        reset_btn.clicked.connect(self.slot_reset_defaults)
        self._chip_effect.apply(reset_btn)
        preset_row.addWidget(reset_btn)
        lighting_section.add_layout(preset_row)

        key_row = self._make_slider_row_with_icon("bulb", "Key light intensity", int(self.app.main_light.intensity * 100), "key_intensity_slider", "key_intensity_label", self.slot_key_intensity_changed)
        lighting_section.add_layout(key_row)
        amb_row = self._make_slider_row_with_icon("moon", "Ambient light intensity", int(self.app.ambient_light.intensity * 100), "amb_intensity_slider", "amb_intensity_label", self.slot_amb_intensity_changed)
        lighting_section.add_layout(amb_row)
        bounce_row = self._make_slider_row("↗️", "Bounce light intensity", int(self.app.bounce_intensity * 100), "bounce_intensity_slider", "bounce_intensity_label", self.slot_bounce_intensity_changed, label_text="Bounce")
        lighting_section.add_layout(bounce_row)

        # ── MATERIAL PROPERTIES ──────────────────────────────────────────────
        material_section = CollapsibleSection("MATERIAL PROPERTIES")

        material_header_row = QHBoxLayout()
        material_header_row.setSpacing(4)

        self.category_btn = CategoryButton()
        self.category_btn.category_changed.connect(self._on_category_changed)
        material_header_row.addWidget(self.category_btn)

        self.material_cycler = MaterialCycler()
        self.material_cycler.material_changed.connect(self._on_material_changed)
        self.material_cycler.material_blended.connect(self._on_material_blended)
        material_header_row.addWidget(self.material_cycler, 1)

        material_section.add_layout(material_header_row)

        # Initialize from state
        self.category_btn.set_category(self.app.active_category)
        cat_materials = get_category_materials(self.app.active_category)
        self.material_cycler.set_category(
            self.app.active_category, cat_materials, self.app.active_material_index
        )
        self.material_cycler.set_dirty(self.app.material_is_dirty)
        self.material_cycler.set_favorites(self.app.favorite_materials)
        self.material_cycler.set_recent_keys(self.app.recent_materials[:10])

        material_section.add_layout(self._make_slider_row_with_icon("roughness", "Roughness", int(self.app.surface_roughness * 100), "roughness_slider", "roughness_label", self.slot_roughness_changed))
        material_section.add_layout(self._make_slider_row_with_icon("metal", "Metallic", int(self.app.metallic * 100), "metallic_slider", "metallic_label", self.slot_metallic_changed))
        material_section.add_layout(self._make_slider_row_with_icon("sss", "Subsurface Scattering", int(self.app.subsurface_scattering * 100), "sss_slider", "sss_label", self.slot_sss_changed, label_text="SSS"))
        material_section.add_layout(self._make_slider_row_with_icon("ao", "Ambient Occlusion", int(self.app.ao_factor * 100), "ao_slider", "ao_label", self.slot_ao_changed, label_text="AO"))

        # ── HUE SHIFT (sliders) ──────────────────────────────────────────────
        hueshift_section = CollapsibleSection("HUE SHIFT")
        hueshift_section.add_layout(self._make_slider_row_with_icon("hue_shift", "Hue shift strength", int(self.app.hue_shift_amount * 100), "hueshift_amt_slider", "hueshift_amt_label", self.slot_hueshift_amt_changed, label_text="Shift"))
        hueshift_warm_row = QHBoxLayout()
        self.hueshift_warm_slider = ParameterSlider(label="Warm/Cool", min=-100, max=100, value=int(self.app.hue_shift_warmth * 100), decimals=0, suffix="%", signed=True)
        self.hueshift_warm_slider.valueChanged.connect(self.slot_hueshift_warm_changed)
        hueshift_warm_row.addWidget(self.hueshift_warm_slider)
        self.hueshift_warm_label = self.hueshift_warm_slider.value_widget
        hueshift_section.add_layout(hueshift_warm_row)

        # ── COLOR PICKER (LEFT - 60%) ────────────────────────────────────────
        picker_section = CollapsibleSection("COLOR PICKER")
        oklch_header = QHBoxLayout()
        oklch_lbl = QLabel("OKLCH Color Space")
        oklch_lbl.setStyleSheet("font-size: 9px; color: #9DA9A0; font-weight: bold;")
        info_btn = HoverIconBtn(self.icons, "info", 13)
        info_btn.setFixedSize(16, 16)
        info_btn.setToolTip("<b>OKLCH Color Space</b><br>Perceptually uniform color picker<br><br><b>L</b> (Lightness) ↕ vertical axis<br><b>C</b> (Chroma) → horizontal axis<br><b>H</b> (Hue) auto-tracked<br><br><b>sRGB</b> grey = out of sRGB gamut<br><b>Display P3</b> grey = out of P3 gamut")
        oklch_header.addWidget(oklch_lbl)
        oklch_header.addWidget(info_btn)
        self._gamut_btn = QPushButton("P3")
        self._gamut_btn.setCheckable(True)
        self._gamut_btn.setFixedSize(32, 16)
        self._gamut_btn.setStyleSheet("""
            QPushButton {
                font-size: 7px; font-weight: bold; padding: 0 4px;
                border: 1px solid #4F585E; border-radius: 2px;
                background: #343F44; color: #859289;
            }
            QPushButton:checked {
                background: #4A444E; color: #D3C6AA; border-color: #4A444E;
            }
        """)
        self._gamut_btn.toggled.connect(self._on_gamut_toggle)
        self._chip_effect.apply(self._gamut_btn)
        # Ensure initial state reflects default sRGB gamut
        self._gamut_btn.setChecked(False)  # triggers _on_gamut_toggle(False)
        oklch_header.addWidget(self._gamut_btn)
        self._gpu_btn = QPushButton("GPU")
        self._gpu_btn.setCheckable(True)
        self._gpu_btn.setFixedSize(36, 16)
        self._gpu_btn.setStyleSheet("""
            QPushButton {
                font-size: 7px; font-weight: bold; padding: 0 4px;
                border: 1px solid #4F585E; border-radius: 2px;
                background: #343F44; color: #859289;
            }
            QPushButton:checked {
                background: #343F44; color: #D3C6AA; border-color: #A7C080;
            }
        """)
        self._gpu_btn.toggled.connect(self._on_gpu_toggle)
        self._chip_effect.apply(self._gpu_btn)
        oklch_header.addWidget(self._gpu_btn)

        _geo_btn_style = (
            "QPushButton { font-size: 8px; padding: 0 3px; border: 1px solid #4F585E; "
            "border-radius: 2px; background: #343F44; color: #859289; min-width: 14px; } "
            "QPushButton:checked { background: #343F44; color: #D3C6AA; border-color: #A7C080; }"
        )
        self._geo_btns = []
        for i, (sym, name) in enumerate([("\u25cb", "Disc"), ("\u25a1", "Square"), ("\u25b3", "Wedge")]):
            btn = QPushButton(sym)
            btn.setCheckable(True)
            btn.setFixedSize(18, 16)
            btn.setStyleSheet(_geo_btn_style)
            btn.setToolTip(f"{name} geometry for inner field")
            btn.clicked.connect(lambda checked, idx=i: self._on_geometry_changed(idx))
            self._chip_effect.apply(btn)
            self._geo_btns.append(btn)
            oklch_header.addWidget(btn)
        self._geo_btns[0].setChecked(True)

        oklch_header.addStretch()
        picker_section.add_layout(oklch_header)
        self.oklch_box.clicked.connect(self.slot_oklch_pick)
        self.oklch_box.hueChanged.connect(self._on_box_hue_changed)
        picker_section.add_widget(self.oklch_box)
        self.oklch_wheel_box = OKLCHWheelContainer()
        self.oklch_wheel_box.setVisible(False)
        self.oklch_wheel_box.clicked.connect(self.slot_oklch_pick)
        # Restore geometry mode from saved state
        saved_geom = getattr(self.app, 'geometry_mode', 0)
        self.oklch_wheel_box.set_geometry_mode(saved_geom)
        for i, btn in enumerate(self._geo_btns):
            btn.setChecked(i == saved_geom)
        # Initialise wheel hue from current foreground. Failures are ignored because the picker will still function
        # with the default hue (0.0) if Krita cannot provide a foreground color at startup.
        try:
            initial = self.app.foregroundColor()
            r, g, b, _ = get_managed_color_comps(initial)
            _, hue, _ = _rgb_to_oklch(r, g, b)
            self.oklch_wheel_box._hue_rad = hue
            self.oklch_box.update_hue(hue)
        except Exception:
            pass
        picker_section.add_widget(self.oklch_wheel_box)
        self.oklch_status = QLabel("Click/drag to pick color")
        self.oklch_status.setStyleSheet("font-size: 8px; color: #7A8478; font-style: italic;")
        self.oklch_status.setAlignment(Qt.AlignCenter)
        picker_section.add_widget(self.oklch_status)

        # ── LOCAL PALETTE (toolbar collapsible) ───────────────────────────
        self.locals_row_layout = QHBoxLayout()
        self.locals_row_layout.setSpacing(4)
        locals_lbl = QLabel("Locals:")
        locals_lbl.setStyleSheet("font-size: 9px; color: #9DA9A0;")
        locals_lbl.setFixedWidth(45)
        self.locals_row_layout.addWidget(locals_lbl)
        add_local_btn = HoverIconBtn(self.icons, "pin", 14)
        add_local_btn.setFixedSize(23, 23)
        add_local_btn.setToolTip(f"Pin current foreground [{self.app.shortcut_add_local}]")
        add_local_btn.clicked.connect(self.slot_add_local_color)
        self._chip_effect.apply(add_local_btn)
        self.locals_row_layout.addWidget(add_local_btn)
        self.locals_row_layout.addWidget(self.locals_chips_container)
        self.locals_row_layout.addStretch()

        cluster_legend_row = QHBoxLayout()
        cluster_legend_row.setSpacing(4)
        cluster_legend_row.setContentsMargins(45, 0, 0, 0)
        cluster_legend_row.addWidget(self.balance_hint)
        cluster_legend_row.addStretch()

        binding_row = QHBoxLayout()
        binding_row.setSpacing(4)
        self.bind_status_lbl = QLabel("○ Global")
        self.bind_status_lbl.setStyleSheet("QLabel { font-size: 10px; font-weight: bold; color: #9DA9A0; padding: 2px 6px; background: #343F44; border-radius: 3px; border: 1px solid #475258; }")
        self.bind_status_lbl.setFixedWidth(80)
        self.bind_status_lbl.setAlignment(Qt.AlignCenter)
        binding_row.addWidget(self.bind_status_lbl)
        self.bind_capture_btn = HoverIconBtn(self.icons, "pin", 14)
        self.bind_capture_btn.setCheckable(True)
        self.bind_capture_btn.setFixedSize(23, 23)
        self.bind_capture_btn.setToolTip(f"📌 Capture material binding [{self.app.shortcut_bind}]")
        self.bind_capture_btn.clicked.connect(self.slot_bind_capture)
        self._chip_effect.apply(self.bind_capture_btn)
        binding_row.addWidget(self.bind_capture_btn)
        self.bind_clear_btn = HoverIconBtn(self.icons, "reset", 14)
        self.bind_clear_btn.setFixedSize(23, 23)
        self.bind_clear_btn.setToolTip(f"🔄 Clear binding [{self.app.shortcut_clear_bind}]")
        self.bind_clear_btn.clicked.connect(self.slot_bind_clear)
        self._chip_effect.apply(self.bind_clear_btn)
        binding_row.addWidget(self.bind_clear_btn)
        self.clear_all_locals_btn = HoverIconBtn(self.icons, "reset", 14)
        self.clear_all_locals_btn.setFixedSize(23, 23)
        self.clear_all_locals_btn.setToolTip("🗑️ Clear all local colors")
        self.clear_all_locals_btn.clicked.connect(self.slot_clear_all_locals)
        self._chip_effect.apply(self.clear_all_locals_btn)
        binding_row.addWidget(self.clear_all_locals_btn)
        binding_row.addStretch()

        self.local_palette_section = CollapsibleSection("LOCAL PALETTE")
        self.local_palette_section.add_layout(self.locals_row_layout)
        self.local_palette_section.add_layout(cluster_legend_row)
        self.local_palette_section.add_layout(binding_row)

        # ── COLOR SWATCHES (toolbar collapsible) ─────────────────────────
        self.vrange_btns = [ColorBtn(QColor.fromRgbF(0.1*i, 0.1*i, 0.1*i), f"Step {i+1}", self) for i in range(7)]
        for btn in self.vrange_btns:
            btn.setFixedHeight(20)
            btn.clicked.connect(lambda b=btn: self._set_fg(b))
            btn.right_clicked.connect(lambda pos, b=btn: self._show_context_menu(b, pos))

        swatches_section = CollapsibleSection("COLOR SWATCHES")
        swatches_row = QHBoxLayout()
        swatches_row.setSpacing(6)
        for i, (btn, lbl_text) in enumerate(zip(self.color_btns, SWATCH_LABELS)):
            col = QVBoxLayout()
            lbl = QLabel(lbl_text)
            lbl.setAlignment(Qt.AlignCenter)
            lbl.setStyleSheet("font-size: 9px; color: #9DA9A0; font-weight: bold;")
            col.addWidget(lbl)
            col.addWidget(btn)
            swatches_row.addLayout(col)
        swatches_section.add_layout(swatches_row)
        vrange_header = QHBoxLayout()
        vrange_header.setSpacing(4)
        vrange_lbl = QLabel("Value Range (7 steps)")
        vrange_lbl.setStyleSheet("font-size: 9px; color: #9DA9A0; margin-top: 6px;")
        vrange_header.addWidget(vrange_lbl)
        _vr_btn_style = "QPushButton { font-size: 8px; padding: 1px 6px; border: 1px solid #475258; border-radius: 3px; background: #232A2E; color: #7A8478; } QPushButton:checked { background: #475258; color: #D3C6AA; border-color: #A7C080; }"
        self._vr_off_btn = QPushButton("OFF")
        self._vr_off_btn.setCheckable(True)
        self._vr_off_btn.setChecked(self.app.value_range_mode != "auto")
        self._vr_off_btn.setFixedHeight(18)
        self._vr_off_btn.setStyleSheet(_vr_btn_style)
        self._vr_off_btn.clicked.connect(lambda: self._set_value_range_mode("off"))
        self._vr_auto_btn = QPushButton("AUTO")
        self._vr_auto_btn.setCheckable(True)
        self._vr_auto_btn.setChecked(self.app.value_range_mode == "auto")
        self._vr_auto_btn.setFixedHeight(18)
        self._vr_auto_btn.setStyleSheet(_vr_btn_style)
        self._vr_auto_btn.clicked.connect(lambda: self._set_value_range_mode("auto"))
        vrange_header.addWidget(self._vr_off_btn)
        vrange_header.addWidget(self._vr_auto_btn)
        vrange_header.addStretch()
        swatches_section.add_layout(vrange_header)
        vrange_row = QHBoxLayout()
        vrange_row.setSpacing(3)
        for btn in self.vrange_btns:
            vrange_row.addWidget(btn)
        swatches_section.add_layout(vrange_row)
        swatches_section.add_widget(self.journey_container)
        self.color_swatches_section = swatches_section

        # ── HUE SHIFT GRID (RIGHT - 40%) ─────────────────────────────────────
        self.grid_section = CollapsibleSection("HUE SHIFT GRID")
        grid_header = QHBoxLayout()
        grid_lbl = QLabel("Marco Bucci Style")
        grid_lbl.setStyleSheet("font-size: 9px; color: #9DA9A0;")
        help_btn = HoverIconBtn(self.icons, "help", 13)
        help_btn.setFixedSize(16, 16)
        help_btn.setToolTip("<b>Marco Bucci Hue Shifting</b><br><br>☀️ <b>Warm Light</b> → Shadows shift COOL<br>● <b>Neutral</b> → Pure value gradient<br>🌙 <b>Cool Light</b> → Shadows shift WARM")
        grid_header.addWidget(grid_lbl)
        grid_header.addWidget(help_btn)
        grid_header.addStretch()
        self.grid_section.add_layout(grid_header)
        GRID_COLS, GRID_ROWS = 7, 3
        self.grid_btns = []
        grid_container = QHBoxLayout()
        grid_container.setSpacing(4)
        labels_layout = QVBoxLayout()
        labels_layout.setSpacing(3)
        labels_layout.setContentsMargins(0, 0, 0, 0)
        for emoji, color in [("☀️", "#DBBC7F"), ("●", "#9DA9A0"), ("🌙", "#7FBBB3")]:
            lbl = QLabel(emoji)
            lbl.setAlignment(Qt.AlignCenter)
            lbl.setStyleSheet(f"font-size: 15px; color: {color};")
            lbl.setFixedSize(28, 18)
            labels_layout.addWidget(lbl)
        grid_layout = QVBoxLayout()
        grid_layout.setSpacing(3)
        grid_layout.setContentsMargins(0, 0, 0, 0)
        for row in range(GRID_ROWS):
            row_layout = QHBoxLayout()
            row_layout.setSpacing(3)
            row_btns = []
            for col in range(GRID_COLS):
                btn = ColorBtn(QColor.fromRgbF(0.5, 0.5, 0.5), f"R{row+1}C{col+1}", self)
                btn.setFixedHeight(18)
                btn.clicked.connect(lambda b=btn: self._set_fg(b))
                btn.right_clicked.connect(lambda pos, b=btn: self._show_context_menu(b, pos))
                row_layout.addWidget(btn)
                row_btns.append(btn)
            self.grid_btns.append(row_btns)
            grid_layout.addLayout(row_layout)
        grid_container.addLayout(labels_layout)
        grid_container.addLayout(grid_layout)
        self.grid_section.add_layout(grid_container)

        # ── COLOR HEALTH (RIGHT - 40%) ───────────────────────────────────────
        health_section = CollapsibleSection("COLOR HEALTH")
        self.health_labels = []
        health_layout = QVBoxLayout()
        health_layout.setSpacing(3)
        for _ in range(4):
            lbl = QLabel("")
            lbl.setStyleSheet("font-size: 9px; padding: 2px;")
            lbl.setWordWrap(True)
            lbl.setMaximumHeight(28)
            health_layout.addWidget(lbl)
            self.health_labels.append(lbl)
        health_section.add_layout(health_layout)

        # ── PALETTE OBSERVER (BOTTOM - 100%) ─────────────────────────────────
        character_section = CollapsibleSection("PALETTE OBSERVER")
        character_section._checked = False
        character_section.content_area.setVisible(False)
        character_section.add_widget(self.palette_observer)

        # ═══════════════════════════════════════════════════════════════════════
        # ARRANGE LAYOUT
        # ═══════════════════════════════════════════════════════════════════════

        # ── LEFT (60%): COLOR PICKER ─────────────────────────────────────
        left_side = QVBoxLayout()
        left_side.setSpacing(0)
        left_side.addWidget(picker_section)
        self.hue_journey_section = CollapsibleSection("HUE JOURNEY")
        self._build_hue_journey_ui()
        left_side.addWidget(self.hue_journey_section)
        self.mix_strip_section = CollapsibleSection("MIX STRIP")
        self._build_mix_strip_ui()
        left_side.addWidget(self.mix_strip_section)
        left_widget = QWidget()
        left_widget.setLayout(left_side)

        # ── RIGHT (40%): LIGHTING, MATERIAL, HUE SHIFT, HUE GRID, HEALTH ─────
        right_side = QVBoxLayout()
        right_side.setSpacing(0)
        right_side.addWidget(lighting_section)
        right_side.addWidget(create_divider())

        # ── AUTO-MIX ─────────────────────────────────────────────────────────
        automix_section = CollapsibleSection("AUTO-MIX")

        am_toggle_row = QHBoxLayout()
        self.auto_mix_toggle = QCheckBox("Auto-Mix (PER DAB)")
        self.auto_mix_toggle.setChecked(self.app.auto_mix_mode != "off")
        self.auto_mix_toggle.setStyleSheet("font-size: 9px; color: #D3C6AA;")
        self.auto_mix_toggle.setToolTip(
            "Toggle Auto-Mix on/off.\n"
            "When ON: Continuously mixes FG with canvas colors (PER DAB).\n"
            "Uses caching and distance-based optimization.\n"
            "Mix Strength controls contamination amount."
        )
        self.auto_mix_toggle.toggled.connect(self._on_auto_mix_toggled)
        am_toggle_row.addWidget(self.auto_mix_toggle)
        automix_section.add_layout(am_toggle_row)

        # Quality preset (visible only in per-dab mode)
        am_quality_row = QHBoxLayout()
        am_quality_lbl = QLabel("Quality")
        am_quality_lbl.setStyleSheet("font-size: 9px; color: #9DA9A0;")
        self.auto_mix_quality_combo = QComboBox()
        self.auto_mix_quality_combo.setStyleSheet("font-size: 9px;")
        self.auto_mix_quality_combo.addItems(["LOW (10px)", "MEDIUM (5px)", "HIGH (2px)", "ULTRA (0px)"])
        self.auto_mix_quality_combo.setToolTip(
            "Recompute distance threshold for per-dab mode.\n"
            "LOW: recompute every 10px. MEDIUM: 5px. HIGH: 2px. ULTRA: every dab."
        )
        quality_map = {"low": 0, "medium": 1, "high": 2, "ultra": 3}
        rev_quality = {0: "low", 1: "medium", 2: "high", 3: "ultra"}
        self.auto_mix_quality_combo.setCurrentIndex(quality_map.get(self.app.auto_mix_quality, 1))
        self.auto_mix_quality_combo.currentIndexChanged.connect(
            lambda idx: self._on_auto_mix_quality_changed(rev_quality.get(idx, "medium"))
        )
        am_quality_row.addWidget(am_quality_lbl)
        am_quality_row.addWidget(self.auto_mix_quality_combo, 1)
        am_quality_widget = QWidget()
        am_quality_widget.setLayout(am_quality_row)
        automix_section.add_widget(am_quality_widget)
        self._am_quality_widget = am_quality_widget
        self._am_quality_lbl = am_quality_lbl
        self._am_quality_combo = self.auto_mix_quality_combo

        # Preset buttons
        am_preset_row = QHBoxLayout()
        am_preset_row.setSpacing(4)
        am_preset_lbl = QLabel("Preset")
        am_preset_lbl.setStyleSheet("font-size: 9px; color: #9DA9A0;")
        am_preset_row.addWidget(am_preset_lbl)

        _preset_style = (
            "QPushButton { font-size: 8px; padding: 2px 8px; border: 1px solid #475258; "
            "border-radius: 3px; background: #232A2E; color: #7A8478; } "
            "QPushButton:hover { background: #3D484D; color: #D3C6AA; border-color: #A7C080; }"
        )
        self._am_preset_btns = []
        for name, strength, quality, radius in [
            ("Subtle", 30, "medium", 0),
            ("Balanced", 60, "medium", 0),
            ("Strong", 85, "high", 0),
            ("Wet", 100, "ultra", 0),
        ]:
            btn = QPushButton(name)
            btn.setStyleSheet(_preset_style)
            btn.setToolTip(f"{name}: {strength}% blend | Quality: {quality} | Radius: {radius}px")
            btn.clicked.connect(lambda checked, s=strength, q=quality, r=radius: self._apply_auto_mix_preset(s, q, r))
            am_preset_row.addWidget(btn)
            self._am_preset_btns.append(btn)
        automix_section.add_layout(am_preset_row)

        am_strength_row = self._make_slider_row_with_icon(
            "mix", "How much your selected color blends with the canvas underneath. 0%: Selected color stays as-is. 100%: Fully blended with canvas (pigment mix).",
            self.app.auto_mix_strength,
            "auto_mix_strength_slider", "auto_mix_strength_label",
            self._on_auto_mix_strength_changed, label_text="Strength"
        )
        automix_section.add_layout(am_strength_row)

        am_radius_row = self._make_slider_row_with_icon(
            "droplet", "Sample radius (px)", self.app.auto_mix_radius,
            "auto_mix_radius_slider", "auto_mix_radius_label",
            self._on_auto_mix_radius_changed, label_text="Radius"
        )
        automix_section.add_layout(am_radius_row)

        right_side.addWidget(automix_section)
        right_side.addWidget(create_divider())
        right_side.addWidget(material_section)
        right_side.addWidget(create_divider())
        right_side.addWidget(hueshift_section)
        right_side.addWidget(self.grid_section)
        right_side.addWidget(health_section)
        self.right_container = QWidget()
        self.right_container.setLayout(right_side)
        self._right_sections = [
            lighting_section, automix_section, material_section,
            hueshift_section, health_section,
        ]

        # ── SPLIT CONTAINER (manual geometry, no height equalization) ───
        try:
            from PyQt6.QtCore import QEvent, QObject
        except ImportError:
            from PyQt5.QtCore import QEvent, QObject

        self.split_widget = QWidget()
        left_widget.setParent(self.split_widget)
        self.right_container.setParent(self.split_widget)
        self._split_left = left_widget
        self._split_right = self.right_container

        class _SplitFilter(QObject):
            def __init__(self, left, right, container):
                super().__init__()
                self._left = left
                self._right = right
                self._container = container

            def eventFilter(self, obj, event):
                if event.type() == QEvent.Resize:
                    w = self._container.width()
                    gap = 8
                    right_visible = self._right.isVisible()
                    if right_visible:
                        left_w = int(w * 0.60)
                        right_w = w - left_w - gap
                        right_h = self._right.sizeHint().height()
                        self._right.setGeometry(left_w + gap, 0, right_w, right_h)
                    else:
                        left_w = w
                        right_h = 0
                        self._right.setGeometry(0, 0, 0, 0)
                    left_h = self._left.sizeHint().height()
                    self._left.setGeometry(0, 0, left_w, left_h)
                    self._container.setMinimumHeight(max(left_h, right_h))
                return False

        self._split_filter = _SplitFilter(left_widget, self.right_container, self.split_widget)
        self.split_widget.installEventFilter(self._split_filter)
        self._install_right_height_watchers()
        main_layout.addWidget(self.split_widget)
        main_layout.addWidget(create_divider())

        # ── BOTTOM (100%): PALETTE OBSERVER, STATUS ───────────────────────────
        main_layout.addWidget(character_section)
        main_layout.addWidget(create_divider())
        main_layout.addWidget(self.status_label)
        self.render_row()
        self.update_color_row()

    def _make_slider_row_with_icon(self, icon_name, tooltip, init_val, slider_attr, label_attr, slot, label_text=""):
        row = QHBoxLayout()
        if not label_text:
            label_text = tooltip.split()[0]
        ivs = ParameterSlider(label=label_text, min=0, max=100, value=init_val, decimals=0, suffix="%")
        ivs.setToolTip(tooltip)
        ivs.valueChanged.connect(slot)
        setattr(self, slider_attr, ivs)
        setattr(self, label_attr, ivs.value_widget)
        row.addWidget(ivs, 1)
        return row

    def _make_slider_row(self, icon_text, tooltip, init_val, slider_attr, label_attr, slot, label_text=""):
        row = QHBoxLayout()
        if not label_text:
            label_text = tooltip.split()[0]
        ivs = ParameterSlider(label=label_text, min=0, max=100, value=init_val, decimals=0, suffix="%")
        ivs.setToolTip(tooltip)
        ivs.valueChanged.connect(slot)
        setattr(self, slider_attr, ivs)
        setattr(self, label_attr, ivs.value_widget)
        row.addWidget(ivs, 1)
        return row

    def _on_gamut_toggle(self, checked):
        """Toggle sRGB ↔ Display P3 gamut for OKLCH picker."""
        self.oklch_box.set_gamut(checked)
        self.oklch_wheel_box.set_gamut(checked)
        self._gamut_btn.setText("P3" if checked else "sRGB")
        mode = "Display P3" if checked else "sRGB"
        self._show_status(f"OKLCH gamut: {mode}")

    def _on_gpu_toggle(self, checked):
        """Toggle Amplo area ↔ GPU (OKLCHWheel) rendering."""
        self.oklch_box.setVisible(not checked)
        self.oklch_wheel_box.setVisible(checked)
        mode = "GPU (OpenGL)" if checked else "CPU (QPainter)"
        self._show_status(f"OKLCH renderer: {mode}")

    def _on_geometry_changed(self, idx):
        """Switch inner field geometry: 0=Disc, 1=Square, 2=Wedge."""
        names = ["Disc", "Square", "Wedge"]
        self.oklch_wheel_box.set_geometry_mode(idx)
        self.oklch_wheel_box._wheel.update()
        for i, btn in enumerate(self._geo_btns):
            btn.setChecked(i == idx)
        self.app.geometry_mode = idx
        self._show_status(f"Geometry: {names[idx]}")

    def _install_right_height_watchers(self):
        try:
            from PyQt6.QtCore import QEvent, QObject
        except ImportError:
            from PyQt5.QtCore import QEvent, QObject

        left = self._split_left
        right = self._split_right
        sw = self.split_widget

        class _SectionWatcher(QObject):
            def __init__(self):
                super().__init__()

            def eventFilter(self, obj, event):
                if event.type() in (QEvent.Show, QEvent.Hide):
                    left_h = left.sizeHint().height()
                    right_h = right.sizeHint().height()
                    h = max(left_h, right_h)
                    sw.setMinimumHeight(h)
                    sw.setMaximumHeight(h)
                return False

        for sec in self._right_sections:
            w = _SectionWatcher()
            sec.content_area.installEventFilter(w)
            sec._section_watcher = w

    def _on_auto_mix_toggled(self, checked):
        mode = "dab" if checked else "off"
        self.app.auto_mix_mode = mode
        self.auto_mix_engine.mode = mode
        self._show_status(f"Auto-mix: {mode.upper()}")

    def _on_auto_mix_quality_changed(self, quality):
        self.app.auto_mix_quality = quality
        self.auto_mix_engine.quality = quality

    def _on_auto_mix_strength_changed(self, val):
        strength = int(val)
        self.app.auto_mix_strength = strength
        self.auto_mix_engine.mix_strength = strength

    def _on_auto_mix_radius_changed(self, val):
        radius = int(val)
        self.app.auto_mix_radius = radius
        self.auto_mix_engine.mix_radius = radius

    def _apply_auto_mix_preset(self, strength, quality, radius):
        self.app.auto_mix_strength = strength
        self.auto_mix_engine.mix_strength = strength
        self.auto_mix_strength_slider.setValue(strength)

        quality_idx = {"low": 0, "medium": 1, "high": 2, "ultra": 3}.get(quality, 1)
        self.auto_mix_quality_combo.setCurrentIndex(quality_idx)
        # Direct assignment in case setCurrentIndex doesn't fire signal (index already same)
        self.app.auto_mix_quality = quality
        self.auto_mix_engine.quality = quality

        self.app.auto_mix_radius = radius
        self.auto_mix_engine.mix_radius = radius
        self.auto_mix_radius_slider.setValue(radius)

        self.auto_mix_engine._reset_cache()
        self._show_status(f"Auto-mix preset: {strength}% | {quality} | {radius}px")

    def _build_hue_journey_ui(self):
        container = QWidget()
        layout = QVBoxLayout()
        layout.setSpacing(4)
        layout.setContentsMargins(0, 0, 0, 0)

        # ── Row 1: Anchor swatch (display-only) + material badge ──
        row1 = QHBoxLayout()
        anchor_label = QLabel("Anchor")
        anchor_label.setStyleSheet("font-size:9px; color:#859289;")
        row1.addWidget(anchor_label)

        self.hue_anchor_swatch = MiniChip(
            QColor.fromRgbF(0.5, 0.5, 0.5),
            "Active local colour (auto-sync)",
            size=22,
            on_click=lambda: self._set_fg_from_qcolor(self.hue_anchor_swatch._qc),
        )
        row1.addWidget(self.hue_anchor_swatch)

        sync_label = QLabel("auto-sync")
        sync_label.setStyleSheet("font-size:7px; color:#4F585E;")
        row1.addWidget(sync_label)

        self.hue_material_badge = QLabel()
        self.hue_material_badge.setFixedSize(20, 20)
        self.hue_material_badge.setStyleSheet("background:transparent;")
        row1.addWidget(self.hue_material_badge)
        row1.addStretch()
        layout.addLayout(row1)

        # ── Cluster tabs ──
        self._cluster_row_layout = QHBoxLayout()
        self._cluster_row_layout.setSpacing(3)
        self._cluster_btns = []
        self._cluster_row_layout.addStretch()
        layout.addLayout(self._cluster_row_layout)

        # ── Horizontal split: left=grid, right=sliders ──
        hsplit = QHBoxLayout()
        hsplit.setSpacing(6)

        # ── LEFT: Light Direction 3x3 grid ──
        left = QVBoxLayout()
        left.setSpacing(2)
        dir_label = QLabel("Light Direction")
        dir_label.setStyleSheet("font-size:9px; color:#D3C6AA; margin-top:2px;")
        left.addWidget(dir_label)
        self._hue_dir_value = 0.5
        self._dir_buttons = []
        dir_grid = QGridLayout()
        dir_grid.setSpacing(2)
        dir_grid.setContentsMargins(0, 0, 0, 0)
        dir_values = [
            [0.70, 0.90, 0.70],
            [0.55, 0.50, 0.55],
            [0.25, 0.10, 0.25],
        ]
        for ri in range(3):
            for ci in range(3):
                btn = QPushButton()
                btn.setFixedSize(24, 24)
                btn.setCheckable(True)
                btn.setIconSize(QSize(14, 14))
                btn.setIcon(self._lucide_dir_icon(ri, ci, "#859289"))
                btn.setStyleSheet(
                    "QPushButton { color:#859289; background:#343F44; "
                    "border:1px solid #475258; border-radius:3px; }"
                    "QPushButton:hover { background:#3D484D; }"
                    "QPushButton:checked { background:#4F6A5E; border-color:#A7C080; }"
                )
                d_val = dir_values[ri][ci]
                btn.clicked.connect(lambda checked, v=d_val, ri=ri, ci=ci: self._on_dir_pad(v, ri, ci))
                if ri == 1 and ci == 1:
                    btn.setChecked(True)
                    btn.click()
                self._dir_buttons.append(btn)
                dir_grid.addWidget(btn, ri, ci)
        left.addLayout(dir_grid)
        hsplit.addLayout(left)

        # ── RIGHT: Slider stack ──
        right = QVBoxLayout()
        right.setSpacing(2)
        self.hue_warm_slider = self._add_hue_slider_row(right, "Warm/Cool", -100, 100)
        self.hue_shadow_slider = self._add_hue_slider_row(right, "Shadow", 0, 100)
        self.hue_bounce_slider = self._add_hue_slider_row(right, "Bounce", 0, 100)

        self.hue_warm_slider.setValue(int(self.app.hue_shift_warmth * 100))
        self.hue_shadow_slider.setValue(50)
        self.hue_bounce_slider.setValue(30)

        self.hue_warm_slider.valueChanged.connect(self._on_hue_warm_changed)
        self.hue_shadow_slider.valueChanged.connect(self._regenerate_hue_journey)
        self.hue_bounce_slider.valueChanged.connect(self._regenerate_hue_journey)
        hsplit.addLayout(right, 1)

        layout.addLayout(hsplit)

        # Connect material property sliders
        for attr in ('roughness_slider', 'metallic_slider', 'sss_slider'):
            slider = getattr(self, attr, None)
            if slider:
                slider.valueChanged.connect(self._regenerate_hue_journey)

        # ── Spacing for breathing room ──
        layout.addSpacing(5)

        # ── Separators (hidden by default, shown when clusters exist) ──
        self._sep1 = QLabel()
        self._sep1.setFixedHeight(1)
        self._sep1.setStyleSheet("background: #272E33;")
        self._sep1.setVisible(False)
        layout.addWidget(self._sep1)

        # ── Cluster chips row: [✦ A] [●][●][●][●] ──
        self._cluster_row = QHBoxLayout()
        self._cluster_row.setSpacing(3)
        self._cluster_row.setContentsMargins(0, 0, 0, 0)
        self._cluster_row.setAlignment(Qt.AlignLeft)
        layout.addLayout(self._cluster_row)

        # ── 16 journey strips ──
        self.hue_preview_layout = QHBoxLayout()
        self.hue_preview_layout.setSpacing(2)
        layout.addLayout(self.hue_preview_layout)

        # ── Separator ──
        self._sep2 = QLabel()
        self._sep2.setFixedHeight(1)
        self._sep2.setStyleSheet("background: #272E33;")
        self._sep2.setVisible(False)
        layout.addWidget(self._sep2)

        # ── Zone labels: HL  MT  SH  BO ──
        self._zone_row = QHBoxLayout()
        self._zone_row.setContentsMargins(0, 0, 0, 0)
        for label, stretch in [("HL", 1), ("MT", 4), ("SH", 4), ("BO", 3)]:
            lbl = QLabel(label)
            lbl.setStyleSheet("font-size:7px; color:#7A8478;")
            self._zone_row.addWidget(lbl)
            self._zone_row.addSpacing(stretch)
        layout.addLayout(self._zone_row)

        container.setLayout(layout)
        self.hue_journey_section.add_widget(container)
        self._update_material_badge()

    def _build_mix_strip_ui(self):
        container = QWidget()
        layout = QVBoxLayout()
        layout.setSpacing(4)
        layout.setContentsMargins(0, 0, 0, 0)

        # Mode selector row
        mode_row = QHBoxLayout()
        mode_lbl = QLabel("Mode")
        mode_lbl.setStyleSheet("font-size:9px; color:#859289;")
        mode_row.addWidget(mode_lbl)

        self._mix_mode_combo = QComboBox()
        self._mix_mode_combo.setFixedHeight(20)
        self._mix_mode_combo.setStyleSheet(
            "QComboBox { background: #2D3439; color: #D3C6AA; border: 1px solid #40505A; "
            "border-radius: 3px; font-size: 9px; padding: 0 4px; }"
            "QComboBox::drop-down { border: none; width: 14px; }"
            "QComboBox::down-arrow { image: none; border-left: 4px solid transparent; "
            "border-right: 4px solid transparent; border-top: 5px solid #859289; }"
            "QComboBox QAbstractItemView { background: #2D3439; color: #D3C6AA; "
            "border: 1px solid #40505A; selection-background-color: #40505A; font-size: 9px; }"
        )
        for mode in MixMode:
            self._mix_mode_combo.addItem(mode.value.capitalize(), mode)
        self._mix_mode_combo.setCurrentText(self._mix_mode.value.capitalize())
        self._mix_mode_combo.currentIndexChanged.connect(self._on_mix_mode_changed)
        mode_row.addWidget(self._mix_mode_combo, 1)
        mode_row.addStretch()
        layout.addLayout(mode_row)

        # Strip label row
        strip_lbl_row = QHBoxLayout()
        a_lbl = QLabel("A")
        a_lbl.setStyleSheet("font-size:8px; color:#859289;")
        strip_lbl_row.addWidget(a_lbl)
        strip_lbl_row.addStretch()
        b_lbl = QLabel("B")
        b_lbl.setStyleSheet("font-size:8px; color:#859289;")
        strip_lbl_row.addWidget(b_lbl)
        layout.addLayout(strip_lbl_row)

        # Strip display (painted via paintEvent on a QLabel)
        self._mix_strip_label = QLabel()
        self._mix_strip_label.setFixedHeight(18)
        self._mix_strip_label.setStyleSheet(
            "background: #272E33; border: 1px solid #40505A; border-radius: 3px;"
        )
        layout.addWidget(self._mix_strip_label)

        # Slider: ratio
        ratio_row = QHBoxLayout()
        ratio_lbl = QLabel("Ratio")
        ratio_lbl.setStyleSheet("font-size:9px; color:#859289;")
        ratio_row.addWidget(ratio_lbl)

        self._mix_ratio_slider = QSlider(Qt.Horizontal)
        self._mix_ratio_slider.setRange(0, 100)
        self._mix_ratio_slider.setValue(50)
        self._mix_ratio_slider.setFixedHeight(18)
        self._mix_ratio_slider.setStyleSheet(
            "QSlider::groove:horizontal { background: #272E33; height: 4px; border-radius: 2px; }"
            "QSlider::handle:horizontal { background: #A7C080; width: 10px; height: 10px; "
            "margin: -3px 0; border-radius: 5px; }"
            "QSlider::sub-page:horizontal { background: #5A7A5A; border-radius: 2px; }"
        )
        self._mix_ratio_slider.valueChanged.connect(self._on_mix_ratio_changed)
        ratio_row.addWidget(self._mix_ratio_slider, 1)

        self._mix_ratio_lbl = QLabel("50%")
        self._mix_ratio_lbl.setStyleSheet("font-size:9px; color:#D3C6AA;")
        self._mix_ratio_lbl.setFixedWidth(28)
        ratio_row.addWidget(self._mix_ratio_lbl)
        layout.addLayout(ratio_row)

        # Sample count row
        samples_row = QHBoxLayout()
        samples_lbl = QLabel("Samples")
        samples_lbl.setStyleSheet("font-size:9px; color:#859289;")
        samples_row.addWidget(samples_lbl)

        self._mix_samples_spin = QSpinBox()
        self._mix_samples_spin.setRange(5, 64)
        self._mix_samples_spin.setValue(11)
        self._mix_samples_spin.setFixedHeight(18)
        self._mix_samples_spin.setStyleSheet(
            "QSpinBox { background: #2D3439; color: #D3C6AA; border: 1px solid #40505A; "
            "border-radius: 3px; font-size: 9px; }"
        )
        self._mix_samples_spin.valueChanged.connect(self._refresh_mix_strip)
        samples_row.addWidget(self._mix_samples_spin)
        samples_row.addStretch()
        layout.addLayout(samples_row)

        container.setLayout(layout)
        self.mix_strip_section.add_widget(container)
        self._refresh_mix_strip()

    def _on_mix_mode_changed(self, index):
        self._mix_mode = self._mix_mode_combo.currentData()
        self._refresh_mix_strip()

    def _on_mix_ratio_changed(self, value):
        self._mix_ratio_lbl.setText(f"{value}%")
        self._refresh_mix_strip()

    def _refresh_mix_strip(self):
        ratio = self._mix_ratio_slider.value() / 100.0
        n = self._mix_samples_spin.value()
        a = self._mix_strip_a
        b = self._mix_strip_b

        pixmap = QPixmap(self._mix_strip_label.width(), 18)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing, False)

        cell_w = pixmap.width() / n
        for i in range(n):
            t = i / max(n - 1, 1)
            mixed = mix_colors(a, b, t, mode=self._mix_mode)
            painter.setBrush(QColor(int(mixed[0]*255), int(mixed[1]*255), int(mixed[2]*255)))
            painter.setPen(Qt.NoPen)
            x = int(i * cell_w)
            w = int((i + 1) * cell_w) - x
            painter.drawRect(x, 0, w, 18)

        # Ratio indicator
        rx = int(ratio * (pixmap.width() - 1))
        painter.setPen(QPen(QColor(255, 255, 255), 1))
        painter.drawLine(rx, 0, rx, 17)

        painter.end()
        self._mix_strip_label.setPixmap(pixmap)

    def _set_mix_strip_endpoints(self, a_rgb, b_rgb):
        self._mix_strip_a = a_rgb
        self._mix_strip_b = b_rgb
        self._refresh_mix_strip()

    _LUCIDE_DIR_SVGS = {
        (0, 0): '<svg viewBox="0 0 24 24" fill="none" stroke="{c}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M7 17V7h10"/><path d="M17 17 7 7"/></svg>',
        (0, 1): '<svg viewBox="0 0 24 24" fill="none" stroke="{c}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m5 12 7-7 7 7"/><path d="M12 19V5"/></svg>',
        (0, 2): '<svg viewBox="0 0 24 24" fill="none" stroke="{c}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M7 7h10v10"/><path d="M7 17 17 7"/></svg>',
        (1, 0): '<svg viewBox="0 0 24 24" fill="none" stroke="{c}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m12 19-7-7 7-7"/><path d="M19 12H5"/></svg>',
        (1, 1): '<svg viewBox="0 0 24 24" fill="none" stroke="{c}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/></svg>',
        (1, 2): '<svg viewBox="0 0 24 24" fill="none" stroke="{c}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h14"/><path d="m12 5 7 7-7 7"/></svg>',
        (2, 0): '<svg viewBox="0 0 24 24" fill="none" stroke="{c}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M17 7 7 17"/><path d="M17 17H7V7"/></svg>',
        (2, 1): '<svg viewBox="0 0 24 24" fill="none" stroke="{c}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 5v14"/><path d="m19 12-7 7-7-7"/></svg>',
        (2, 2): '<svg viewBox="0 0 24 24" fill="none" stroke="{c}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m7 7 10 10"/><path d="M17 7v10H7"/></svg>',
    }

    def _lucide_dir_icon(self, ri, ci, color):
        """Render a Lucide arrow icon at 14×14 using QSvgRenderer."""
        svg = self._LUCIDE_DIR_SVGS[(ri, ci)].replace("{c}", color)
        return QIcon(self.icons._svg_to_pixmap(svg, 14))

    def _on_dir_pad(self, value, ri, ci):
        for b in self._dir_buttons:
            b.setChecked(False)
            b.setIcon(self._lucide_dir_icon(
                self._dir_buttons.index(b) // 3,
                self._dir_buttons.index(b) % 3,
                "#859289"
            ))
        self._hue_dir_value = value
        idx = ri * 3 + ci
        if idx < len(self._dir_buttons):
            btn = self._dir_buttons[idx]
            btn.setChecked(True)
            btn.setIcon(self._lucide_dir_icon(ri, ci, "#D3C6AA"))
        self._regenerate_hue_journey()

    def _add_hue_slider_row(self, parent_layout, label, min_val, max_val,
                            left_label=None, right_label=None):
        row = QHBoxLayout()
        row.setSpacing(4)

        if left_label:
            ll = QLabel(left_label)
            ll.setStyleSheet("font-size:7px; color:#7A8478;")
            row.addWidget(ll)

        ivs = ParameterSlider(label=label, min=min_val, max=max_val,
                                decimals=0, suffix="%", signed=(min_val < 0))

        if right_label:
            rl = QLabel(right_label)
            rl.setStyleSheet("font-size:7px; color:#7A8478;")
            row.addWidget(rl)

        row.addWidget(ivs, 1)
        parent_layout.addLayout(row)
        return ivs

    def _on_hue_warm_changed(self, value):
        self.app.hue_shift_warmth = value / 100.0
        self._regenerate_hue_journey()

    def _update_material_badge(self):
        icon_map = {
            "metals": "metal", "skin": "skin", "cloth": "cloth",
            "wood": "tree", "hard": "hard", "organic": "leaf", "env": "mountain",
        }
        cat = self.app.active_category
        icon_name = icon_map.get(cat, "help")
        pm = self.icons.get_icon(icon_name, 16).pixmap(16, 16)
        self.hue_material_badge.setPixmap(pm)

    def _update_cluster_tabs(self):
        for btn in self._cluster_btns:
            btn.deleteLater()
        self._cluster_btns.clear()
        if not hasattr(self, '_cluster_row_layout') or self._cluster_row_layout is None:
            return
        while self._cluster_row_layout.count():
            item = self._cluster_row_layout.takeAt(0)
            if item and item.widget():
                item.widget().deleteLater()
        if not self._clusters:
            lbl = QLabel("No clusters")
            lbl.setStyleSheet("font-size:8px; color:#4F585E; font-style:italic;")
            self._cluster_row_layout.addWidget(lbl)
            self._cluster_row_layout.addStretch()
            return
        for i, cluster in enumerate(self._clusters):
            btn = QPushButton(f"{cluster.name} ({len(cluster.colors)})")
            btn.setFixedHeight(20)
            is_active = i == self._active_cluster_idx
            if is_active:
                btn.setStyleSheet(
                    "QPushButton { font-size:8px; color:#D3C6AA; background:#4a6a8a; "
                    "border:1px solid #6a8aaa; border-radius:3px; padding:0px 6px; }"
                )
            else:
                btn.setStyleSheet(
                    "QPushButton { font-size:8px; color:#859289; background:#343F44; "
                    "border:1px solid #475258; border-radius:3px; padding:0px 6px; }"
                    "QPushButton:hover { background:#3D484D; color:#D3C6AA; }"
                )
            btn.clicked.connect(lambda checked, idx=i: self._on_cluster_selected(idx))
            self._cluster_btns.append(btn)
            self._cluster_row_layout.addWidget(btn)
        self._cluster_row_layout.addStretch()

    def _on_cluster_selected(self, idx):
        if idx < 0 or idx >= len(self._clusters):
            return
        self._active_cluster_idx = idx
        self._update_cluster_tabs()
        self._regenerate_hue_journey()

    def _on_cluster_legend_clicked(self, idx):
        """Handle cluster legend button click - switch active cluster."""
        if hasattr(self, '_on_cluster_selected'):
            self._on_cluster_selected(idx)

    def _sync_anchor_from_local(self):
        """Read active cluster anchor and update anchor swatch + OKLCH store."""
        try:
            if not self._clusters:
                r, g, b, _ = self.app.active_local_srgb
                L, hue, C = _rgb_to_oklch(r, g, b)
                self._anchor_oklch = (L, C, hue)
            else:
                idx = min(self._active_cluster_idx, len(self._clusters) - 1)
                cluster = self._clusters[idx]
                anchor_managed = cluster.colors[cluster.anchor_idx]
                r, g, b, _ = get_managed_color_comps(anchor_managed)
                L, hue, C = _rgb_to_oklch(r, g, b)
                self._anchor_oklch = (L, C, hue)
            hex_color = _qcolor_to_hex(QColor.fromRgbF(r, g, b))
            self.hue_anchor_swatch.set_color(QColor.fromRgbF(r, g, b))
            self.hue_anchor_swatch.setToolTip(f"Cluster anchor: {hex_color}")
            return True
        except Exception:
            self._anchor_oklch = None
            return False

    def _clear_preview(self):
        """Clear all widgets from cluster_row and hue_preview_layout."""
        self._last_active_chip = None
        for name in ('_cluster_row', 'hue_preview_layout'):
            layout = getattr(self, name, None)
            if layout is None:
                continue
            while layout.count():
                item = layout.takeAt(0)
                w = item.widget()
                if w:
                    w.deleteLater()

    def _regenerate_hue_journey(self):
        if not self.app.local_colors:
            self._clusters = []
            self._update_cluster_tabs()
            if hasattr(self, '_sep1'):
                self._sep1.setVisible(False)
                self._sep2.setVisible(False)
            if hasattr(self, '_cluster_row'):
                self._clear_preview()
            self.hue_journey_section.set_indicator(False)
            return
        # Preserve manual anchor selections across cluster recomputation
        preserved = {}
        if self._clusters is not None:
            for ci, c in enumerate(self._clusters):
                preserved[ci] = c.anchor_idx

        self._clusters = cluster_colors(self.app.local_colors)

        # Re-apply manual anchors if the same cluster index still exists
        for ci, cluster in enumerate(self._clusters):
            old_idx = preserved.get(ci)
            if old_idx is not None and old_idx < len(cluster.colors):
                cluster.anchor_idx = old_idx

        self._update_cluster_tabs()
        if not self._sync_anchor_from_local():
            if hasattr(self, '_sep1'):
                self._sep1.setVisible(False)
                self._sep2.setVisible(False)
            return
        try:
            self._update_material_badge()
            cluster = None
            if self._clusters and self._active_cluster_idx < len(self._clusters):
                cluster = self._clusters[self._active_cluster_idx]

            self._clear_preview()

            cluster_name = cluster.name if cluster and len(cluster.colors) > 0 else None
            has_cluster = cluster_name is not None
            if hasattr(self, '_sep1'):
                self._sep1.setVisible(has_cluster)
                self._sep2.setVisible(has_cluster)
            self._selected_cluster_chip_idx = -1
            if has_cluster:
                self._update_cluster_preview(cluster)

            params = HueJourneyParams(
                light_dir=self._hue_dir_value,
                shadow_strength=self.hue_shadow_slider.value() / 100.0,
                bounce_strength=self.hue_bounce_slider.value() / 100.0,
                warm_cool_bias=self.hue_warm_slider.value() / 100.0,
                roughness=self.app.surface_roughness,
                metallic=self.app.metallic,
                subsurface=self.app.subsurface_scattering,
                shadow_chroma_compression=self.app.shadow_chroma_compression,
                highlight_expansion=self.app.highlight_expansion,
                hue_shift_amount=self.app.hue_shift_amount,
            )
            journey = generate_hue_journey(self._anchor_oklch, params)
            self._update_hue_preview(journey)
            has_journey = len(journey) > 0
            self.hue_journey_section.set_indicator(has_journey and not self._journey_used_this_session)
        except Exception:
            self._show_status("❌ Journey generation failed", 3000)

    def _make_clickable_chip(self, qc, tooltip, on_click=None):
        def wrapped_click():
            if on_click:
                on_click()
            if not self._journey_used_this_session:
                self._journey_used_this_session = True
                self.hue_journey_section.set_indicator(False)
        if on_click is None:
            chip = MiniChip(qc, tooltip, lambda: self._activate_strip_chip(chip, qc))
        else:
            chip = MiniChip(qc, tooltip, wrapped_click)
        return chip

    def _activate_strip_chip(self, chip, qc):
        self._clear_active_strip()
        chip.set_active(True)
        self._last_active_chip = chip
        self._set_fg_from_qcolor(qc)

    def _clear_active_strip(self):
        if self._last_active_chip is not None:
            try:
                self._last_active_chip.set_active(False)
            except Exception:
                pass
            self._last_active_chip = None

    def _set_fg_from_qcolor(self, qc):
        """Set Krita foreground color from a QColor."""
        try:
            managed = q_to_managed_color(self.app.canvas, qc)
            self.app.try_set_foreground_color(managed)
            self._show_status(f"✓ {_qcolor_to_hex(qc)}")
        except Exception:
            pass
        # Smart auto-mix: immediately update base color from picked chip
        self._notify_auto_mix_pick(qc.red(), qc.green(), qc.blue())

    def _update_cluster_preview(self, cluster):
        """Show [✦ A] | [●][●][●][●] row. Click cluster name toggles clusters, chips set anchor."""
        # Clickable cluster toggle button
        name_btn = QPushButton(f"✦ {cluster.name}")
        name_btn.setFixedHeight(18)
        name_btn.setCursor(Qt.PointingHandCursor)
        is_first = self._active_cluster_idx == 0
        if is_first:
            name_btn.setStyleSheet(
                "QPushButton { font-size:7px; color:#D3C6AA; background:#4a6a8a; "
                "border:1px solid #6a8aaa; border-radius:3px; padding:0 5px; }"
                "QPushButton:hover { background:#5a7a9a; }"
            )
        else:
            name_btn.setStyleSheet(
                "QPushButton { font-size:7px; color:#D3C6AA; background:#343F44; "
                "border:1px solid #475258; border-radius:3px; padding:0 5px; }"
                "QPushButton:hover { background:#3D484D; }"
            )
        name_btn.setToolTip(f"Cluster {cluster.name} · {len(cluster.colors)} colors\nClick to switch cluster")
        name_btn.clicked.connect(self._toggle_cluster)
        self._cluster_row.addWidget(name_btn)
        sep_lbl = QLabel("|")
        sep_lbl.setStyleSheet("font-size:7px; color:#4F585E; padding:0 1px;")
        self._cluster_row.addWidget(sep_lbl)

        for i, managed in enumerate(cluster.colors):
            try:
                qc = managed_to_q_color(self.app.canvas, managed) if self.app.canvas else QColor.fromRgbF(0.5, 0.5, 0.5)
            except Exception:
                qc = QColor.fromRgbF(0.5, 0.5, 0.5)
            is_anchor = i == cluster.anchor_idx
            r, g, b, _ = get_managed_color_comps(managed)
            hex_c = _qcolor_to_hex(qc)
            tooltip = f"<b>Cluster {cluster.name}</b><br>{'★ anchor' if is_anchor else f'member {i+1}'}<br>{hex_c}<br>RGB: {int(r*255)}, {int(g*255)}, {int(b*255)}"

            def make_on_click(idx):
                return lambda: self._on_cluster_chip_clicked(cluster, idx)

            chip = self._make_clickable_chip(qc, tooltip, on_click=make_on_click(i))
            chip.set_active(is_anchor)
            self._cluster_row.addWidget(chip)

    def _toggle_cluster(self):
        """Cycle to the next cluster."""
        if not self._clusters or len(self._clusters) < 2:
            return
        next_idx = (self._active_cluster_idx + 1) % len(self._clusters)
        self._on_cluster_selected(next_idx)

    def _on_cluster_chip_clicked(self, cluster, idx):
        """Handle cluster member chip click: set anchor and regenerate journey."""
        if idx < 0 or idx >= len(cluster.colors):
            return
        cluster.anchor_idx = idx
        self._selected_cluster_chip_idx = idx
        self._regenerate_hue_journey()

    def _update_zone_labels(self, labels):
        """Set zone row labels."""
        if not hasattr(self, '_zone_row') or self._zone_row is None:
            return
        while self._zone_row.count():
            item = self._zone_row.takeAt(0)
            if item and item.widget():
                item.widget().deleteLater()
        for text, stretch in labels:
            lbl = QLabel(text)
            lbl.setStyleSheet("font-size:7px; color:#7A8478;")
            self._zone_row.addWidget(lbl)
            if stretch:
                self._zone_row.addSpacing(stretch)

    def _update_hue_preview(self, journey):
        # Zone labels at bottom: HL  MT  SH  BO
        if hasattr(self, '_zone_row') and self._zone_row is not None:
            while self._zone_row.count():
                item = self._zone_row.takeAt(0)
                if item and item.widget():
                    item.widget().deleteLater()
            for label, stretch in [("HL", 1), ("MT", 4), ("SH", 4), ("BO", 3)]:
                lbl = QLabel(label)
                lbl.setStyleSheet("font-size:7px; color:#7A8478;")
                self._zone_row.addWidget(lbl)
                self._zone_row.addSpacing(stretch)
        for L, C, h in journey:
            r, g, b = oklch_to_srgb(L, C, h)
            qc = QColor.fromRgbF(r, g, b)
            tooltip = f"L={L:.2f} C={C:.2f} H={h:.2f}<br>{_qcolor_to_hex(qc)}"
            chip = self._make_clickable_chip(qc, tooltip)
            self.hue_preview_layout.addWidget(chip)

    @pyqtSlot(float, float)
    def slot_oklch_pick(self, L_norm, C_norm):
        try:
            active = self.oklch_wheel_box if self.oklch_wheel_box.isVisible() else self.oklch_box
            C = C_norm * active.C_MAX
            use_p3 = active._use_p3 if hasattr(active, '_use_p3') else False
            hue = active._hue_rad if hasattr(active, '_hue_rad') else 0.0
            if use_p3:
                r, g, b = _oklch_to_p3_array(np.array([L_norm]), np.array([C]), np.array([hue]))
                r, g, b = float(np.clip(r[0], 0, 1)), float(np.clip(g[0], 0, 1)), float(np.clip(b[0], 0, 1))
            else:
                r, g, b = _oklch_to_srgb(L_norm, C, hue)
            picked = q_to_managed_color(self.app.canvas, QColor.fromRgbF(r, g, b))
            self.app.try_set_foreground_color(picked)
            hex_color = _qcolor_to_hex(QColor.fromRgbF(r, g, b))
            self._show_status(f"✓ Picked: {hex_color}")
            if hasattr(self, 'oklch_status'):
                self.oklch_status.setText(f"L: {L_norm:.2f}  C: {C_norm:.2f}")
        except Exception:
            self._show_status("❌ Color pick failed", 3000)

    def update_oklch_box(self, lo_oklch=None, ill_oklch=None, sh_oklch=None, bo_oklch=None):
        try:
            if lo_oklch is None:
                return
            L0, hue_rad, _ = lo_oklch
            self.oklch_box.update_hue(hue_rad)
            self.oklch_wheel_box.update_hue(hue_rad)
            
            # Use pre-computed OKLCH for markers
            markers = {}
            all_oklch = [
                (SWATCH_LABELS[0], lo_oklch),
                (SWATCH_LABELS[1], ill_oklch),
                (SWATCH_LABELS[2], sh_oklch),
                (SWATCH_LABELS[3], bo_oklch),
            ]
            for label, oklch in all_oklch:
                if oklch is not None:
                    L, hue, C = oklch
                    markers[label] = (max(0, min(1, L)), max(0, min(1, C / self.oklch_box.C_MAX)), hue)
            
            self.oklch_box.set_markers(markers)
            self.oklch_wheel_box.set_markers(markers)
        except Exception:
            pass

    @pyqtSlot()
    def slot_set_key_light(self):
        try:
            new_color = self.app.try_update_main_light()
            self.main_light_color_btn.color = get_managed_color_comps(new_color)
            self.update_color_row()
            self._show_status("✓ Key light updated")
        except Exception:
            pass

    @pyqtSlot()
    def slot_set_ambient_light(self):
        try:
            new_color = self.app.try_update_ambient_light()
            self.ambient_light_color_btn.color = get_managed_color_comps(new_color)
            self.update_color_row()
            self._show_status("✓ Ambient light updated")
        except Exception:
            pass

    @pyqtSlot()
    def slot_lock_color(self):
        self.color_lock = not self.color_lock
        self.color_lock_btn.blockSignals(True)
        self.color_lock_btn.setChecked(self.color_lock)
        self.color_lock_btn.blockSignals(False)
        status = "locked" if self.color_lock else "unlocked"
        self._show_status(f"🔒 Swatches {status}")

    def _on_lock_toggled(self, checked):
        self.color_lock = checked
        status = "locked" if self.color_lock else "unlocked"
        self._show_status(f"🔒 Swatches {status}")

    def _on_box_hue_changed(self, hue_rad):
        """Set foreground after hue strip drag release."""
        try:
            area = getattr(self.oklch_box, '_area', self.oklch_box)
            L = getattr(area, '_cursor_L', 0.5)
            C = getattr(area, '_cursor_C', 0.0)
            if C < 0.001 and "Local" in self.oklch_box._markers:
                L = self.oklch_box._markers["Local"][0]
                C_norm = self.oklch_box._markers["Local"][1]
                C = C_norm * self.oklch_box.C_MAX
            if self.oklch_box._use_p3:
                r, g, b = _oklch_to_p3_array(np.array([L]), np.array([C]), np.array([hue_rad]))
            else:
                r, g, b = _oklch_to_srgb_array(np.array([L]), np.array([C]), np.array([hue_rad]))
            r, g, b = float(np.clip(r[0], 0, 1)), float(np.clip(g[0], 0, 1)), float(np.clip(b[0], 0, 1))
            picked = q_to_managed_color(self.app.canvas, QColor.fromRgbF(r, g, b))
            self.app.try_set_foreground_color(picked)
        except Exception:
            pass

    def _set_value_range_mode(self, mode):
        self.app.value_range_mode = mode
        self._vr_off_btn.setChecked(mode != "auto")
        self._vr_auto_btn.setChecked(mode == "auto")
        self.update_color_row()
        self._debounce_save_settings()

    @pyqtSlot(float)
    def slot_key_intensity_changed(self, value):
        self.app.main_light.intensity = value / 100.0
        # ⚡ DEBOUNCE: Queue update instead of blocking
        self._debounce_update_colors()
        self._debounce_save_settings()

    @pyqtSlot(float)
    def slot_amb_intensity_changed(self, value):
        self.app.ambient_light.intensity = value / 100.0
        # ⚡ DEBOUNCE: Queue update instead of blocking
        self._debounce_update_colors()
        self._debounce_save_settings()

    @pyqtSlot(float)
    def slot_bounce_intensity_changed(self, value):
        self.app.bounce_intensity = value / 100.0
        # ⚡ DEBOUNCE: Queue update instead of blocking
        self._debounce_update_colors()
        self._debounce_save_settings()

    def _on_category_changed(self, category: str):
        self.app.active_category = category
        materials = get_category_materials(category)
        # Restore last-used material for this category if available
        last_key = self.app.get_last_material(category)
        target_idx = 0
        if last_key:
            for i, (k, n) in enumerate(materials):
                if k == last_key:
                    target_idx = i
                    break
        self.app.active_material_index = target_idx
        self.material_cycler.set_category(category, materials, target_idx)
        if materials:
            self._apply_material_preset(materials[target_idx][0])
        self.app.save_settings()

    def _on_material_changed(self, material_key: str):
        # Check if the material belongs to the current category
        if self.material_cycler.select_by_key(material_key):
            self.app.active_material_index = self.material_cycler._index
        else:
            # Material is from a different category — find and switch
            for cat, mats in MATERIAL_LIBRARY.items():
                for i, (k, name, _p) in enumerate(mats):
                    if k == material_key:
                        self.app.active_category = cat
                        self.app.active_material_index = i
                        self.material_cycler.set_category(cat, mats, i)
                        self.category_btn.set_category(cat)
                        break
                else:
                    continue
                break
        self._apply_material_preset(material_key)
        self.app.push_recent(material_key)
        self.material_cycler.set_recent_keys(self.app.recent_materials[:10])
        self.app.save_settings()

    def _apply_material_preset(self, key: str):
        self.app.apply_material_preset(key)
        sliders_vals = [
            (self.roughness_slider, self.app.surface_roughness),
            (self.metallic_slider, self.app.metallic),
            (self.sss_slider, self.app.subsurface_scattering),
            (self.ao_slider, self.app.ao_factor),
            (self.hueshift_amt_slider, self.app.hue_shift_amount),
            (self.hueshift_warm_slider, self.app.hue_shift_warmth),
        ]
        for slider, val in sliders_vals:
            slider.blockSignals(True)
            slider.setValue(int(val * 100))
            slider.blockSignals(False)
        # Sync dirty/favorites state to cycler
        self.material_cycler.set_dirty(self.app.material_is_dirty)
        self.material_cycler.set_favorites(self.app.favorite_materials)
        self.update_color_row()
        cat = self.app.active_category
        idx = self.app.active_material_index
        materials = MATERIAL_LIBRARY.get(cat, [])
        name = materials[idx][1] if 0 <= idx < len(materials) else key
        self._show_status(f"✓ {name} applied")
        self._regenerate_hue_journey()

    def _on_material_blended(self, key: str, blend_amount: float):
        """Blend current material profile toward adjacent material."""
        from .core.models import get_material_profile, blend_materials
        cur_profile = get_material_profile(key)
        # Find adjacent material
        materials = get_category_materials(self.app.active_category)
        cur_idx = self.app.active_material_index
        direction = 1 if blend_amount > 0 else -1
        nxt_idx = (cur_idx + direction) % len(materials) if materials else 0
        nxt_key = materials[nxt_idx][0]
        nxt_profile = get_material_profile(nxt_key)
        t = abs(blend_amount)
        blended = blend_materials(cur_profile, nxt_profile, t)
        # Apply blended values directly to state and sliders
        self.app.surface_roughness = blended.roughness
        self.app.metallic = blended.metallic
        self.app.subsurface_scattering = blended.subsurface_scattering
        self.app.ao_factor = blended.ao_factor
        self.app.hue_shift_amount = blended.hue_shift_amount
        self.app.hue_shift_warmth = blended.hue_shift_warmth
        self.app.mark_dirty()
        sliders_vals = [
            (self.roughness_slider, blended.roughness),
            (self.metallic_slider, blended.metallic),
            (self.sss_slider, blended.subsurface_scattering),
            (self.ao_slider, blended.ao_factor),
            (self.hueshift_amt_slider, blended.hue_shift_amount),
            (self.hueshift_warm_slider, blended.hue_shift_warmth),
        ]
        for slider, val in sliders_vals:
            slider.blockSignals(True)
            slider.setValue(int(val * 100))
            slider.blockSignals(False)
        self.material_cycler.set_dirty(True)
        self.update_color_row()
        self._regenerate_hue_journey()

    @pyqtSlot(float)
    def slot_roughness_changed(self, value):
        self.app.surface_roughness = value / 100.0
        self.app.mark_dirty()
        self.material_cycler.set_dirty(True)
        self._debounce_update_colors()
        self._debounce_save_settings()

    @pyqtSlot(float)
    def slot_metallic_changed(self, value):
        self.app.metallic = value / 100.0
        self.app.mark_dirty()
        self.material_cycler.set_dirty(True)
        self._debounce_update_colors()
        self._debounce_save_settings()

    @pyqtSlot(float)
    def slot_sss_changed(self, value):
        self.app.subsurface_scattering = value / 100.0
        self.app.mark_dirty()
        self.material_cycler.set_dirty(True)
        self._debounce_update_colors()
        self._debounce_save_settings()

    @pyqtSlot(float)
    def slot_ao_changed(self, value):
        self.app.ao_factor = value / 100.0
        self.app.mark_dirty()
        self.material_cycler.set_dirty(True)
        self._debounce_update_colors()
        self._debounce_save_settings()

    @pyqtSlot(float)
    def slot_hueshift_amt_changed(self, value):
        self.app.hue_shift_amount = value / 100.0
        self.app.mark_dirty()
        self.material_cycler.set_dirty(True)
        self._debounce_update_colors()
        self._debounce_save_settings()

    @pyqtSlot(float)
    def slot_hueshift_warm_changed(self, value):
        self.app.hue_shift_warmth = value / 100.0
        self.app.mark_dirty()
        self.material_cycler.set_dirty(True)
        self._debounce_update_colors()
        self._debounce_save_settings()

    @pyqtSlot()
    def slot_reset_defaults(self):
        self.apply_preset((1.000, 0.953, 0.881), 0.70, (0.723, 0.864, 1.0), 0.20)
        self.bounce_intensity_slider.setValue(20)
        self.app.active_category = "metals"
        self.app.active_material_index = 0
        self.category_btn.set_category("metals")
        cat_materials = get_category_materials("metals")
        self.material_cycler.set_category("metals", cat_materials, 0)
        self._apply_material_preset("gold")
        self.material_cycler.set_dirty(False)
        self._show_status("✓ Reset to defaults")
        self._regenerate_hue_journey()


    # ⚡ PERFORMANCE FIX #1: Debounce callback methods
    def _debounce_update_colors(self):
        """Queue color update instead of blocking. Coalesces multiple slider movements."""
        self._update_colors_timer.stop()
        self._update_colors_timer.start()

    def _debounce_save_settings(self):
        """Queue settings save. Prevents excessive disk I/O during slider drag."""
        self._save_settings_timer.stop()
        self._save_settings_timer.start()

    def _debounce_update_colors_callback(self):
        """Called when update timer fires (33ms after last change)."""
        try:
            self.update_color_row()
        except Exception as e:
            print(f"Error in debounced color update: {e}")

    def _debounce_save_settings_callback(self):
        """Called when save timer fires (500ms after last change)."""
        try:
            self.app.save_settings()
        except Exception as e:
            print(f"Error in debounced save: {e}")

    def apply_preset(self, key_rgb, key_i, amb_rgb, amb_i):
        if self.app.canvas is not None:
            self.app.main_light.color = q_to_managed_color(self.app.canvas, QColor.fromRgbF(*key_rgb))
            self.app.ambient_light.color = q_to_managed_color(self.app.canvas, QColor.fromRgbF(*amb_rgb))
        self.app.main_light.intensity = key_i
        self.app.ambient_light.intensity = amb_i
        self.main_light_color_btn.color = [*key_rgb, 1.0]
        self.ambient_light_color_btn.color = [*amb_rgb, 1.0]
        self.key_intensity_slider.blockSignals(True)
        self.amb_intensity_slider.blockSignals(True)
        self.key_intensity_slider.setValue(int(key_i * 100))
        self.amb_intensity_slider.setValue(int(amb_i * 100))
        self.key_intensity_slider.blockSignals(False)
        self.amb_intensity_slider.blockSignals(False)
        self.main_light_color_btn.set_border("#A7C080", 3)
        try:
            from PyQt6.QtCore import QTimer
        except:
            from PyQt5.QtCore import QTimer
        QTimer.singleShot(400, lambda: self.main_light_color_btn.clear_border())
        self.update_color_row()
        self.app.save_settings()
        self._show_status("✓ Light preset applied")

    def _apply_light_preset(self, btn, key_rgb, key_i, amb_rgb, amb_i):
        self.apply_preset(key_rgb, key_i, amb_rgb, amb_i)

    def _on_light_preset_toggled(self, btn, checked):
        if checked:
            for other in self._light_preset_btns:
                if other != btn:
                    other.setChecked(False)

    @pyqtSlot()
    def slot_clear_all_locals(self):
        if not self.app.local_colors:
            self._show_status("○ No local colors to clear")
            return
        reply = QMessageBox.question(self, "Clear All Locals", "Remove all local colors?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            self.app.clear_all_local_colors()
            self.app.save_local_colors()
            self._rebuild_locals_row()
            self._update_binding_status()
            if hasattr(self, "palette_observer"):
                self.palette_observer.refresh(self.app.local_colors)
            self.update_color_row()
            self._regenerate_hue_journey()
            self._show_status("✓ All local colors cleared")

    def _check_duplicate_slot(self, new_idx):
        """Check if newly added slot is perceptually identical to an existing slot."""
        from .compute.cluster_engine import _oklch_distance, _managed_to_oklch
        if new_idx < 1:
            return False
        new_slot = self.app.local_colors[new_idx]
        if new_slot._raw_rgba is None:
            return False
        new_oklch = _managed_to_oklch(new_slot)
        for i, slot in enumerate(self.app.local_colors):
            if i == new_idx:
                continue
            if slot._raw_rgba is None:
                continue
            existing_oklch = _managed_to_oklch(slot)
            dist = _oklch_distance(*new_oklch, *existing_oklch)
            if dist < DUPLICATE_SLOT_THRESHOLD:
                return True
        return False

    def _flash_duplicate_border(self, idx):
        """Flash orange border on a chip for 2 seconds with fade."""
        chips = self._get_local_chips()
        if idx < len(chips):
            chip = chips[idx]
            chip.set_border("#E69875", 2)
            chip._border_opacity = 1.0
            def start_fade():
                try:
                    chip._border_fade_active = True
                    if not chip._anim_running:
                        chip._anim_running = True
                        chip._anim_timer.start()
                except RuntimeError:
                    pass
            def safe_clear():
                try:
                    chip._border_fade_active = False
                    chip.clear_border()
                except RuntimeError:
                    pass
            QTimer.singleShot(1500, start_fade)
            QTimer.singleShot(2000, safe_clear)

    def _get_local_chips(self):
        """Get list of all local color chip widgets."""
        chips = []
        for row_idx in range(self.locals_chips_main_layout.count()):
            row_layout = self.locals_chips_main_layout.itemAt(row_idx)
            if row_layout:
                for col_idx in range(row_layout.count()):
                    item = row_layout.itemAt(col_idx)
                    if item and item.widget() and isinstance(item.widget(), ColorBtn):
                        chips.append(item.widget())
        return chips

    def _flash_bind_button(self):
        """Flash bind button with pulsing glow."""
        if self.bind_capture_btn is None:
            return
        self._cancel_bind_flash()
        self._bind_flash_count = 0
        self._bind_flash_timer = QTimer(self)
        self._bind_flash_timer.setSingleShot(False)
        self._bind_flash_timer.timeout.connect(self._tick_bind_flash)
        self._bind_flash_timer.start(300)
        self._tick_bind_flash()

    def _tick_bind_flash(self):
        self._bind_flash_count += 1
        if self._bind_flash_count > 6:
            self._cancel_bind_flash()
            return
        phase = (self._bind_flash_count % 2)
        if phase == 1:
            self.bind_capture_btn.setStyleSheet(
                "QPushButton { border: 2px solid #E67E80; border-radius: 4px; }"
            )
        else:
            self.bind_capture_btn.setStyleSheet(
                "QPushButton { border: 2px solid rgba(230,126,128,128); border-radius: 4px; }"
            )

    def _cancel_bind_flash(self):
        """Cancel bind button flash."""
        if self._bind_flash_timer is not None:
            self._bind_flash_timer.stop()
            self._bind_flash_timer = None
        if self.bind_capture_btn is not None:
            self.bind_capture_btn.setStyleSheet("")

    def slot_add_local_color(self):
        if len(self.app.local_colors) >= 24:
            self._show_status("⚠️ Max 24 local colors")
            return
        try:
            color = self.app.intent_color()
            new_idx = self.app.add_local_color(color, binding=None)
            self._rebuild_locals_row()
            if hasattr(self, "palette_observer"):
                self.palette_observer.refresh(self.app.local_colors)
            self.update_color_row()
            if self._check_duplicate_slot(new_idx):
                self._flash_duplicate_border(new_idx)
            self._flash_bind_button()
            self._show_status("✓ Local color pinned")
            self._regenerate_hue_journey()
        except Exception as e:
            self._show_status(f"✗ Failed to pin: {str(e)[:40]}")

    def slot_remove_local_color(self, idx):
        self.app.remove_local_color(idx)
        self._rebuild_locals_row()
        if hasattr(self, "palette_observer"):
            self.palette_observer.refresh(self.app.local_colors)
        self.update_color_row()
        self._update_binding_status()
        self._regenerate_hue_journey()
        self._show_status("✓ Local color removed")

    def _on_palette_selected(self, hex_colors: list):
        """Handle Palette Observer strip selection."""
        try:
            print(f"DEBUG: Palette selected with colors: {hex_colors}")
            
            if not hex_colors or len(hex_colors) == 0:
                print("DEBUG: hex_colors is empty!")
                self._show_status("⚠️ No colors in strip")
                return
            
            if self.app.canvas is None:
                print("DEBUG: app.canvas is None!")
                self._show_status("⚠️ No active canvas")
                return
            
            # Apply first color as main foreground
            hex_color = hex_colors[0]
            print(f"DEBUG: Applying color: {hex_color}")
            
            try:
                from PyQt6.QtGui import QColor
            except:
                from PyQt5.QtGui import QColor
            
            first_color = QColor(hex_color)
            print(f"DEBUG: QColor valid: {first_color.isValid()}")
            
            if first_color.isValid():
                from .core.utils import q_to_managed_color
                managed = q_to_managed_color(self.app.canvas, first_color)
                print(f"DEBUG: Created managed color")
                
                self.app.set_current_color(managed)
                print(f"DEBUG: Set app current color")
                
                try:
                    self.app.try_set_foreground_color(managed)
                    print(f"DEBUG: Set Krita foreground color")
                except Exception as e:
                    print(f"DEBUG: Could not set foreground: {e}")
                
                self.update_color_row()
                print(f"DEBUG: Updated color row")
                
                self._show_status(f"✓ Applied: {hex_color}")
            else:
                print(f"DEBUG: QColor invalid for {hex_color}")
                self._show_status(f"⚠️ Invalid color: {hex_color}")
                
        except Exception as e:
            print(f"DEBUG: Exception in _on_palette_selected: {e}")
            import traceback
            traceback.print_exc()
            self._show_status(f"⚠️ Failed: {str(e)[:40]}")


    @pyqtSlot(int)
    def slot_select_local_color(self, idx):
        """Select local color and restore binding if attached."""
        binding_restored = self.app.set_active_local(idx)
        self.update_journey_strip()

        try:
            slot = self.app.local_colors[idx]
            if slot.color is not None:
                self.app.try_set_foreground_color(slot.color)
            elif slot._raw_rgba is not None:
                qc = QColor.fromRgbF(*slot._raw_rgba)
                if self.app.canvas:
                    from .core.utils import q_to_managed_color
                    managed = q_to_managed_color(self.app.canvas, qc)
                    self.app.try_set_foreground_color(managed)
        except Exception:
            pass

        self._refresh_chip_borders()

        if binding_restored:
            self._sync_ui_from_app()

        self._refresh_pbr_preset_indicators()
        self.update_color_row()
        self._update_binding_status()
        self._regenerate_hue_journey()

        if binding_restored:
            self._show_status("✓ Material binding restored")

    @pyqtSlot()
    def slot_bind_capture(self):
        self._cancel_bind_flash()
        try:
            binding = MaterialProfile(roughness=self.app.surface_roughness, metallic=self.app.metallic, subsurface_scattering=self.app.subsurface_scattering, ao_factor=self.app.ao_factor, hue_shift_amount=self.app.hue_shift_amount, hue_shift_warmth=self.app.hue_shift_warmth)
            self.app.bind_active_local(binding)
            self.app.save_local_colors()
            self._update_binding_status()
            self._show_status("✓ Material binding captured")
        except ValueError:
            self._show_status("✗ No active local selected")

    @pyqtSlot()
    def slot_bind_clear(self, force=False):
        try:
            if not force:
                reply = QMessageBox.question(self, "Clear Binding", "Are you sure?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
                if reply != QMessageBox.StandardButton.Yes:
                    return
            self.app.unbind_active_local()
            self.app.save_local_colors()
            self._update_binding_status()
            self._refresh_pbr_preset_indicators()
            self._show_status("✓ Binding cleared")
        except ValueError:
            self._show_status("✗ No active local selected")

    def _bind_to_local(self, idx):
        try:
            binding = MaterialProfile(roughness=self.app.surface_roughness, metallic=self.app.metallic, subsurface_scattering=self.app.subsurface_scattering, ao_factor=self.app.ao_factor, hue_shift_amount=self.app.hue_shift_amount, hue_shift_warmth=self.app.hue_shift_warmth)
            self.app.set_active_local(idx)
            self.update_journey_strip()
            self.app.bind_active_local(binding)
            self.app.save_local_colors()
            self._update_chip_badge(idx)
            self._update_binding_status()
            self._show_status("✓ Material binding captured")
        except Exception as e:
            self._show_status(f"✗ Error: {str(e)}")

    def _clear_binding_from_local(self, idx):
        try:
            reply = QMessageBox.question(self, "Clear Binding", "Are you sure?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if reply == QMessageBox.StandardButton.Yes:
                self.update_journey_strip()
                self.app.set_active_local(idx)
                self.app.unbind_active_local()
                self.app.save_local_colors()
                self._update_chip_badge(idx)
                self._update_binding_status()
                self._show_status("✓ Binding cleared")
        except Exception:
            pass

    def _sync_ui_from_app(self):
        sliders_to_sync = [
            self.roughness_slider, self.metallic_slider, self.sss_slider,
            self.ao_slider, self.hueshift_amt_slider, self.hueshift_warm_slider,
        ]
        values = [
            self.app.surface_roughness, self.app.metallic, self.app.subsurface_scattering,
            self.app.ao_factor, self.app.hue_shift_amount, self.app.hue_shift_warmth,
        ]
        for slider, val in zip(sliders_to_sync, values):
            slider.blockSignals(True)
            slider.setValue(int(val * 100))
            slider.blockSignals(False)
        self._regenerate_hue_journey()

    def _update_binding_status(self):
        """Update binding status indicator."""
        binding = self.app.get_active_local_binding()

        if binding is not None:
            self.bind_capture_btn.setChecked(True)
            self.bind_status_lbl.setText("● Bound")
            self.bind_status_lbl.setToolTip("Material binding active\nClick local to restore settings")
            self.bind_status_lbl.setStyleSheet("""
                QLabel {
                    font-size: 10px;
                    font-weight: bold;
                    color: #D699B6;
                    padding: 2px 6px;
                    background: #4A444E;
                    border-radius: 3px;
                    border: 1px solid #D699B6;
                }
            """)
        else:
            self.bind_capture_btn.setChecked(False)
            self.bind_status_lbl.setText("○ Global")
            self.bind_status_lbl.setToolTip("Using global material settings")
            self.bind_status_lbl.setStyleSheet("""
                QLabel {
                    font-size: 10px;
                    font-weight: bold;
                    color: #9DA9A0;
                    padding: 2px 6px;
                    background: #343F44;
                    border-radius: 3px;
                    border: 1px solid #475258;
                }
            """)

        self._refresh_pbr_preset_indicators()

    def _refresh_pbr_preset_indicators(self):
        """Sync material cycler with active binding state."""
        binding = self.app.get_active_local_binding()
        if binding is None:
            return
        best_cat = self.app.active_category
        best_idx = self.app.active_material_index
        best_dist = float("inf")
        for cat, materials in MATERIAL_LIBRARY.items():
            for i, (key, name, profile) in enumerate(materials):
                dist = (
                    (binding.roughness - profile.roughness) ** 2 +
                    (binding.metallic - profile.metallic) ** 2 +
                    (binding.subsurface_scattering - profile.subsurface_scattering) ** 2 +
                    (binding.ao_factor - profile.ao_factor) ** 2 +
                    (binding.hue_shift_amount - profile.hue_shift_amount) ** 2 +
                    (binding.hue_shift_warmth - profile.hue_shift_warmth) ** 2
                )
                if dist < best_dist:
                    best_dist = dist
                    best_cat = cat
                    best_idx = i
        if best_dist < 0.5:
            self.app.active_category = best_cat
            self.app.active_material_index = best_idx
            self.category_btn.set_category(best_cat)
            materials = get_category_materials(best_cat)
            self.material_cycler.set_category(best_cat, materials, best_idx)
        # Always sync v2 state
        self.material_cycler.set_dirty(self.app.material_is_dirty)
        self.material_cycler.set_favorites(self.app.favorite_materials)
        self.material_cycler.set_recent_keys(self.app.recent_materials[:10])

    def _refresh_chip_borders(self):
        active_idx = self.app.active_local_idx
        if active_idx == self._prev_active_local_idx:
            return
        self._prev_active_local_idx = active_idx
        chip_index = 0
        for row_idx in range(self.locals_chips_main_layout.count()):
            row_layout = self.locals_chips_main_layout.itemAt(row_idx)
            if row_layout:
                for col_idx in range(row_layout.count()):
                    item = row_layout.itemAt(col_idx)
                    if item and item.widget() and isinstance(item.widget(), ColorBtn):
                        chip = item.widget()
                        if chip_index == active_idx:
                            chip.set_border("#D699B6", 2)
                        else:
                            chip.clear_border()
                        chip_index += 1

    def _update_chip_badge(self, idx):
        """Update the material binding badge on a single chip without rebuild."""
        chips = self._get_local_chips()
        if idx < 0 or idx >= len(chips):
            return
        chip = chips[idx]
        slot = self.app.local_colors[idx]
        existing_badge = None
        for child in chip.findChildren(QLabel):
            if child.text() == "M":
                existing_badge = child
                break
        if slot.has_binding():
            if existing_badge is None:
                badge = QLabel("M", chip)
                badge.setStyleSheet("QLabel { color: #E67E80; font-size: 7px; font-weight: bold; background: #4A444E; border-radius: 2px; padding: 1px 2px; }")
                badge.move(11, 11)
                badge.setAttribute(Qt.WA_TransparentForMouseEvents)
        else:
            if existing_badge is not None:
                existing_badge.deleteLater()

    def _rebuild_locals_row(self):
        """Rebuild local color chip buttons with wrapping."""
        self._prev_active_local_idx = -2  # Force border refresh after rebuild
        while self.locals_chips_main_layout.count():
            row_layout = self.locals_chips_main_layout.takeAt(0)
            if row_layout:
                while row_layout.count():
                    item = row_layout.takeAt(0)
                    if item and item.widget():
                        item.widget().deleteLater()
                row_layout.deleteLater()

        active_idx = self.app.active_local_idx
        CHIPS_PER_ROW = 8
        current_row_layout = None

        for i, slot in enumerate(self.app.local_colors):
            if i % CHIPS_PER_ROW == 0:
                current_row_layout = QHBoxLayout()
                current_row_layout.setSpacing(3)
                current_row_layout.setContentsMargins(0, 0, 0, 0)
                self.locals_chips_main_layout.addLayout(current_row_layout)

            try:
                if slot._raw_rgba is not None:
                    qc = QColor.fromRgbF(*slot._raw_rgba)
                elif slot.color is not None and self.app.canvas:
                    qc = managed_to_q_color(self.app.canvas, slot.color)
                else:
                    qc = QColor.fromRgbF(0.5, 0.5, 0.5)
            except Exception:
                if slot._raw_rgba is not None:
                    qc = QColor.fromRgbF(*slot._raw_rgba)
                else:
                    qc = QColor.fromRgbF(0.5, 0.5, 0.5)

            chip = ColorBtn(qc, "", self)
            chip.setFixedSize(22, 22)

            if slot.has_binding():
                chip.setToolTip(f"<b>Color {i+1}</b> 🔗<br><span style='color: #D699B6'>Material bound</span>")
            else:
                chip.setToolTip(f"<b>Color {i+1}</b><br><span style='color: #9DA9A0'>Global material</span>")

            if i == active_idx:
                chip.set_border("#D699B6", 2)
            else:
                chip.clear_border()

            chip.clicked.connect(lambda checked=False, idx=i: self.slot_select_local_color(idx))
            chip.right_clicked.connect(lambda pos, idx=i: self._show_local_context_menu(pos, idx))

            current_row_layout.addWidget(chip)

            if slot.has_binding():
                badge = QLabel("M", chip)
                badge.setStyleSheet("QLabel { color: #E67E80; font-size: 7px; font-weight: bold; background: #4A444E; border-radius: 2px; padding: 1px 2px; }")
                badge.move(11, 11)
                badge.setAttribute(Qt.WA_TransparentForMouseEvents)

            # Cluster dot indicator
            if hasattr(self, '_clusters') and self._clusters:
                for ci, cluster in enumerate(self._clusters):
                    managed_colors = [s.color for s in self.app.local_colors]
                    if i < len(managed_colors) and managed_colors[i] in cluster.colors:
                        try:
                            idx_in_cluster = cluster.colors.index(managed_colors[i])
                        except ValueError:
                            idx_in_cluster = -1
                        if idx_in_cluster >= 0:
                            dot_colors = ["#DBBC7F", "#7FBBB3", "#E67E80", "#859289"]
                            chip._cluster_dot_color = dot_colors[ci % len(dot_colors)]
                        break

        self._refresh_chip_borders()

    def _show_local_context_menu(self, pos, idx):
        """Show context menu for local color chip."""
        try:
            from PyQt6.QtWidgets import QMenu
        except:
            from PyQt5.QtWidgets import QMenu

        menu = QMenu(self)

        select_action = menu.addAction("Select")
        menu.addSeparator()

        slot = self.app.local_colors[idx]
        bind_action = None
        clear_binding_action = None
        if slot.has_binding():
            clear_binding_action = menu.addAction("🔄 Clear Binding")
        else:
            bind_action = menu.addAction("📌 Bind Current Material")

        menu.addSeparator()
        remove_action = menu.addAction("🗑️ Remove")

        action = menu.exec_(pos)

        if action == select_action:
            self.slot_select_local_color(idx)
        elif bind_action is not None and action == bind_action:
            self._bind_to_local(idx)
        elif clear_binding_action is not None and action == clear_binding_action:
            self._clear_binding_from_local(idx)
        elif action == remove_action:
            self.slot_remove_local_color(idx)

    def update_color_row(self):
        if self.color_lock:
            return
        try:
            managed_colors = self.app.current_color_mix

            # ── Phase 1: Extract RGB once per swatch ──
            lo_comps = get_managed_color_comps(managed_colors[0])
            ill_comps = get_managed_color_comps(managed_colors[1])
            sh_comps = get_managed_color_comps(managed_colors[2])
            bo_comps = get_managed_color_comps(managed_colors[3])

            lo_r, lo_g, lo_b, _ = lo_comps
            ill_r, ill_g, ill_b, _ = ill_comps
            sh_r, sh_g, sh_b, _ = sh_comps

            # ── Phase 2: Convert once — HSLuv ──
            lo_hsluv = to_hsluv((lo_r, lo_g, lo_b))
            ill_hsluv = to_hsluv((ill_r, ill_g, ill_b))
            sh_hsluv = to_hsluv((sh_r, sh_g, sh_b))

            # ── Phase 3: Convert once — OKLCH (4 swatches) ──
            lo_oklch = _rgb_to_oklch(lo_r, lo_g, lo_b)
            ill_oklch = _rgb_to_oklch(ill_r, ill_g, ill_b)
            sh_oklch = _rgb_to_oklch(sh_r, sh_g, sh_b)
            bo_oklch = _rgb_to_oklch(*bo_comps[:3])

            # ── Phase 4: Update main swatch buttons ──
            for i, btn in enumerate(self.color_btns):
                r, g, b, a = (lo_comps, ill_comps, sh_comps, bo_comps)[i]
                btn.color = (r, g, b, a)

            ill_v = ill_hsluv[2]
            self.color_btns[1].set_warning(ill_v >= ColorBtn.WARN_THRESHOLD)

            self._refresh_chip_borders()
            if hasattr(self, "balance_hint"):
                self.balance_hint.refresh(
                    self.app.local_colors,
                    clusters=self._clusters if hasattr(self, '_clusters') else None,
                    active_cluster_idx=self._active_cluster_idx if hasattr(self, '_active_cluster_idx') else -1,
                    on_select=self._on_cluster_legend_clicked if hasattr(self, '_on_cluster_legend_clicked') else None,
                )

            # ── Phase 5: Pass pre-computed values to callees ──
            self.update_oklch_box(
                lo_oklch=lo_oklch,
                ill_oklch=ill_oklch, sh_oklch=sh_oklch, bo_oklch=bo_oklch,
            )
            self.update_value_range(
                lo_hsluv=lo_hsluv, ill_hsluv=ill_hsluv, sh_hsluv=sh_hsluv,
                lo_rgb=(lo_r, lo_g, lo_b), sh_rgb=(sh_r, sh_g, sh_b), ill_rgb=(ill_r, ill_g, ill_b),
            )
            self.update_halftone_grid(
                lo_hsluv=lo_hsluv, sh_hsluv=sh_hsluv, ill_hsluv=ill_hsluv,
                lo_rgb=(lo_r, lo_g, lo_b), sh_rgb=(sh_r, sh_g, sh_b), ill_rgb=(ill_r, ill_g, ill_b),
            )
            self.update_health_checker(
                lo_hsluv=lo_hsluv, sh_hsluv=sh_hsluv, ill_hsluv=ill_hsluv,
            )

            # Only update journey strip if no chip is selected
            # This prevents the indicator from being cleared
            if JourneyChip._selected_chip is None:
                self.update_journey_strip()
            else:
                # Just update the selected chip's style
                JourneyChip._selected_chip.update_style()

            # ── Update mix strip endpoints from 4-color swatches ──
            if hasattr(self, '_mix_strip_label'):
                try:
                    self._set_mix_strip_endpoints(
                        (lo_r, lo_g, lo_b), (ill_r, ill_g, ill_b)
                    )
                except Exception:
                    pass

        except Exception as _err:
            import traceback, os
            _log = os.path.expanduser("~/xen_hue_shift_debug.log")
            with open(_log, "a") as _f:
                _f.write(f"[XEN-HUE update_color_row] ERROR: {_err}\n")
                _f.write(traceback.format_exc() + "\n")

    def update_health_checker(self, lo_hsluv=None, sh_hsluv=None, ill_hsluv=None):
        try:
            if lo_hsluv is None:
                return
            lo_h, lo_s, lo_v = lo_hsluv
            sh_h, sh_s, sh_v = sh_hsluv
            il_h, il_s, il_v = ill_hsluv
            checks = []
            v_spread = il_v - sh_v
            if v_spread < 0.25:
                checks.append(("⚠️", "#E69875", "Value range narrow"))
            elif v_spread > 0.80:
                checks.append(("⚠️", "#E69875", "Value range very wide"))
            else:
                checks.append(("✅", "#A7C080", "Value range good"))
            if sh_v < 0.05:
                checks.append(("ℹ️", "#9DA9A0", "Shadow very dark"))
            elif sh_s < 0.08:
                checks.append(("⚠️", "#E69875", "Shadow too grey"))
            else:
                checks.append(("✅", "#A7C080", "Shadow chromatic"))
            if lo_s < 0.05 or sh_v < 0.05:
                checks.append(("ℹ️", "#9DA9A0", "Hue shift N/A"))
            else:
                hue_diff = abs(lo_h - sh_h)
                hue_diff = min(hue_diff, 1.0 - hue_diff)
                if hue_diff < 0.022:
                    checks.append(("⚠️", "#E69875", "Shadow same hue"))
                else:
                    checks.append(("✅", "#A7C080", "Hue shift present"))
            if il_v >= 0.95:
                checks.append(("⚠️", "#E67E80", "Overexposed"))
            else:
                checks.append(("✅", "#A7C080", "No overexposure"))
            for i, lbl in enumerate(self.health_labels):
                if i < len(checks):
                    icon, color, msg = checks[i]
                    lbl.setText(f"{icon} {msg}")
                    lbl.setStyleSheet(f"font-size: 9px; color: {color}; padding: 2px;")
                else:
                    lbl.setText("")
        except Exception:
            pass

    def update_halftone_grid(self, lo_hsluv=None, sh_hsluv=None, ill_hsluv=None,
                            lo_rgb=None, sh_rgb=None, ill_rgb=None):
        try:
            if lo_hsluv is None or lo_rgb is None:
                return
            lo_r, lo_g, lo_b = lo_rgb
            sh_r, sh_g, sh_b = sh_rgb
            il_r, il_g, il_b = ill_rgb
            lo_h, lo_s, lo_v = lo_hsluv
            sh_v = sh_hsluv[2]
            il_v = ill_hsluv[2]
            cool_shifts = [-15, -30, -45, -60, -75, -90, -105]
            for col in range(7):
                t = (1.0 - math.cos(math.pi * col / 6.0)) / 2.0
                v = sh_v + (il_v - sh_v) * t
                if lo_s < 0.05:
                    r, g, b = value_shift((lo_r, lo_g, lo_b), v)
                else:
                    shift_amount = cool_shifts[col] * (1.0 - t * 0.7)
                    r, g, b = hue_shift_uv((lo_r, lo_g, lo_b), shift_amount)
                    r, g, b = value_shift((r, g, b), v)
                    if 0.3 < v < 0.7:
                        sat_boost = lo_s + (1.0 - lo_s) * 0.15
                        r, g, b = saturation_shift((r, g, b), sat_boost)
                btn = self.grid_btns[0][col]
                cur = btn.color
                if (abs(r - cur.redF()) > 0.001 or
                        abs(g - cur.greenF()) > 0.001 or
                        abs(b - cur.blueF()) > 0.001):
                    btn.color = [r, g, b, 1.0]
            for col in range(7):
                t = (1.0 - math.cos(math.pi * col / 6.0)) / 2.0
                v = sh_v + (il_v - sh_v) * t
                r, g, b = value_shift((lo_r, lo_g, lo_b), v)
                btn = self.grid_btns[1][col]
                cur = btn.color
                if (abs(r - cur.redF()) > 0.001 or
                        abs(g - cur.greenF()) > 0.001 or
                        abs(b - cur.blueF()) > 0.001):
                    btn.color = [r, g, b, 1.0]
            warm_shifts = [15, 30, 45, 60, 75, 90, 105]
            for col in range(7):
                t = (1.0 - math.cos(math.pi * col / 6.0)) / 2.0
                v = sh_v + (il_v - sh_v) * t
                if lo_s < 0.05:
                    r, g, b = value_shift((lo_r, lo_g, lo_b), v)
                else:
                    shift_amount = warm_shifts[col] * (1.0 - t * 0.7)
                    r, g, b = hue_shift_uv((lo_r, lo_g, lo_b), shift_amount)
                    r, g, b = value_shift((r, g, b), v)
                    if 0.3 < v < 0.7:
                        sat_boost = lo_s + (1.0 - lo_s) * 0.15
                        r, g, b = saturation_shift((r, g, b), sat_boost)
                btn = self.grid_btns[2][col]
                cur = btn.color
                if (abs(r - cur.redF()) > 0.001 or
                        abs(g - cur.greenF()) > 0.001 or
                        abs(b - cur.blueF()) > 0.001):
                    btn.color = [r, g, b, 1.0]
        except Exception as _grid_err:
            import traceback, os
            _log = os.path.expanduser("~/xen_hue_shift_debug.log")
            with open(_log, "a") as _f:
                _f.write(f"[XEN-HUE GRID] ERROR: {_grid_err}\n")
                _f.write(traceback.format_exc() + "\n")

    def update_value_range(self, lo_hsluv=None, ill_hsluv=None, sh_hsluv=None,
                           lo_rgb=None, sh_rgb=None, ill_rgb=None):
        try:
            if lo_hsluv is None:
                return
            lo_h, lo_s, lo_v = lo_hsluv
            sh_v = sh_hsluv[2]
            il_v = ill_hsluv[2]
            lo_r, lo_g, lo_b = lo_rgb

            auto = self.app.value_range_mode == "auto"

            if auto:
                if lo_v < 0.35:
                    sh_v *= 0.85
                    il_v *= 0.72
                elif lo_v > 0.70:
                    sh_v = min(1.0, sh_v + 0.12)
                    il_v = min(1.0, il_v + 0.08)
                else:
                    sh_v *= 0.97
                sh_v = max(0.0, min(1.0, sh_v))
                il_v = max(0.0, min(1.0, il_v))

            amount = self.app.hue_shift_amount if auto else 0.0
            warmth = self.app.hue_shift_warmth
            roughness = self.app.surface_roughness
            metallic = self.app.metallic
            sss = self.app.subsurface_scattering
            shadow_chroma_comp = self.app.shadow_chroma_compression
            highlight_exp = self.app.highlight_expansion

            steps = []
            for i in range(7):
                t = (1.0 - math.cos(math.pi * i / 6.0)) / 2.0
                v = sh_v + (il_v - sh_v) * t

                if amount > 0.01 and lo_s > 0.05:
                    shadow_warm = 12.0 * warmth * (1.0 - t) * amount
                    highlight_cool = -2.0 * warmth * t * amount
                    hue_deg = shadow_warm + highlight_cool
                    hue_deg *= (1.0 - metallic * 0.5)
                    hue_deg += sss * 3.0 * (1.0 - t)
                    r, g, b = hue_shift_uv((lo_r, lo_g, lo_b), hue_deg)
                    r, g, b = value_shift((r, g, b), v)
                    chroma_mod = 1.0 + 0.08 * (1.0 - (2.0 * t - 1.0) ** 2) * highlight_exp
                    shadow_compress = 1.0 - 0.05 * (1.0 - t) * (1.0 - roughness * 0.3) * shadow_chroma_comp
                    s_scale = lo_s * chroma_mod * shadow_compress
                    s_scale = max(0.0, min(1.0, s_scale))
                    if 0.3 < v < 0.7:
                        s_scale = max(s_scale, lo_s + (1.0 - lo_s) * 0.06)
                    r, g, b = saturation_shift((r, g, b), s_scale)
                else:
                    r, g, b = value_shift((lo_r, lo_g, lo_b), v)

                steps.append([r, g, b, 1.0])
            for btn, comps in zip(self.vrange_btns, steps):
                cur = btn.color
                if (abs(comps[0] - cur.redF()) > 0.001 or
                        abs(comps[1] - cur.greenF()) > 0.001 or
                        abs(comps[2] - cur.blueF()) > 0.001):
                    btn.color = comps
        except Exception:
            pass

    def update_journey_strip(self):
        """Journey strip no-op (removed in favor of visual-only Palette Observer)."""
        pass


    def render_row(self):
        for btn in self.color_btns:
            btn.clicked.connect(lambda b=btn: self._set_fg(b))
            btn.ctrl_clicked.connect(lambda b=btn: self._add_to_palette(b))
            btn.right_clicked.connect(lambda pos, b=btn: self._show_context_menu(b, pos))

    def _set_fg(self, btn: ColorBtn):
        if self.last_selected_btn and self.last_selected_btn != btn:
            self.last_selected_btn.clear_border()
        for row in self.grid_btns:
            for grid_btn in row:
                if grid_btn != btn:
                    grid_btn.clear_border()
        for vr_btn in self.vrange_btns:
            if vr_btn != btn:
                vr_btn.clear_border()
        for swatch_btn in self.color_btns:
            if swatch_btn != btn:
                swatch_btn.clear_border()
        btn.set_border("#DBBC7F", 3)
        self.last_selected_btn = btn
        try:
            self.app.try_set_foreground_color(q_to_managed_color(self.app.canvas, btn.color))
            self._show_status(f"✓ {_qcolor_to_hex(btn.color)}")
        except Exception:
            pass
        # Smart auto-mix: immediately update base color from picked chip
        c = btn.color
        self._notify_auto_mix_pick(c.red(), c.green(), c.blue())

    def _notify_auto_mix_pick(self, r, g, b):
        """Push picked color to auto-mix engine as new base color."""
        if hasattr(self, 'auto_mix_engine') and self.auto_mix_engine._mode != "off":
            self.auto_mix_engine.set_base_color_from_pick(r, g, b)

    def _show_status(self, message: str, duration_ms: int = 2000):
        if not hasattr(self, 'status_label') or self.status_label is None:
            return
        self.status_label.setText(message)
        try:
            from PyQt6.QtCore import QTimer
        except:
            from PyQt5.QtCore import QTimer

        def clear_status():
            if hasattr(self, 'status_label') and self.status_label is not None:
                try:
                    self.status_label.setText("")
                except RuntimeError:
                    pass

        QTimer.singleShot(duration_ms, clear_status)

    def _set_bg(self, btn: ColorBtn):
        try:
            canvas = self.app.canvas
            if canvas:
                canvas.view().setBackGroundColor(q_to_managed_color(canvas, btn.color))
                self._show_status("✓ Background color set")
        except Exception:
            pass

    def _copy_hex(self, btn: ColorBtn):
        QApplication.clipboard().setText(_qcolor_to_hex(btn.color))
        self._show_status(f"✓ Copied {_qcolor_to_hex(btn.color)}")

    def _add_to_palette(self, btn: ColorBtn):
        try:
            ki = self.app.krita_instance
            res = ki.resources("palette")
            if not res:
                self._copy_hex(btn)
                return
            from krita import Palette, Swatch
            palette = Palette(ki.resource("palette", list(res.keys())[0]))
            swatch = Swatch()
            swatch.setColor(q_to_managed_color(self.app.canvas, btn.color))
            palette.addSwatch(swatch)
            self._show_status("✓ Added to palette")
        except Exception:
            self._copy_hex(btn)

    def _show_context_menu(self, btn: ColorBtn, pos):
        menu = QMenu(self)
        menu.addAction("Set as foreground", lambda: self._set_fg(btn))
        menu.addAction("Set as background", lambda: self._set_bg(btn))
        menu.addSeparator()
        menu.addAction(f"Copy {_qcolor_to_hex(btn.color)}", lambda: self._copy_hex(btn))
        menu.addAction("Add to palette", lambda: self._add_to_palette(btn))
        menu.exec(pos)

    # ════════════════════════════════════════════════════════════════════════
    # PHASE 1 + 2 + 3: HUE JOURNEY STRIP - Mood-Aware UI with Hierarchy Hints
    # ════════════════════════════════════════════════════════════════════════

    def setup_journey_strip_with_mood(self):
        """Journey strip - removed in favor of visual-only Palette Observer."""
        # Empty stub for backward compatibility
        self.journey_container = QWidget()
        layout = QVBoxLayout()
        self.journey_container.setLayout(layout)

    def on_mood_changed(self, mood):
        """Deprecated: Mood system removed."""
        pass
