try:
    from PyQt6.QtWidgets import (
        QHBoxLayout, QVBoxLayout, QWidget,
        QPushButton, QApplication, QSlider, QLabel, QMenu,
        QCheckBox, QMessageBox,
        QGridLayout, QComboBox, QGraphicsOpacityEffect, QGraphicsDropShadowEffect,
        QLineEdit
    )
    from PyQt6.QtGui import QColor, QIcon
    from PyQt6.QtCore import pyqtSlot, pyqtSignal, Qt, QPointF, QSize, QRect, QTimer, QEvent, QPropertyAnimation, QEasingCurve, QParallelAnimationGroup
except Exception:
    from PyQt5.QtWidgets import (
        QHBoxLayout, QVBoxLayout, QWidget,
        QPushButton, QApplication, QSlider, QLabel, QMenu,
        QCheckBox, QMessageBox,
        QGridLayout, QComboBox, QGraphicsOpacityEffect, QGraphicsDropShadowEffect,
        QLineEdit
    )
    from PyQt5.QtGui import QColor, QIcon
    from PyQt5.QtCore import pyqtSlot, pyqtSignal, Qt, QPointF, QSize, QRect, QTimer, QEvent, QPropertyAnimation, QEasingCurve, QParallelAnimationGroup

from krita import ManagedColor, Krita

from .app import App



try:
    from .lib_xen import to_hsluv, value_shift, saturation_shift, hue_shift_uv, to_hsv
except ImportError:
    def to_hsluv(rgb):
        return (0.5, 0.0, 0.0)
    def value_shift(rgb, v):
        return rgb
    def saturation_shift(rgb, s):
        return rgb
    def hue_shift_uv(rgb, h):
        return rgb
    def to_hsv(rgb):
        return (0.0, 0.0, 0.5)

from .compute.color_kernel import (
    rgb_to_oklch as _rgb_to_oklch,
    oklch_to_rgb_clipped as _oklch_to_rgb_clipped,
    oklab_to_linear_rgb as _oklab_to_linear_rgb,
    linear_to_srgb as _linear_to_srgb,
    light_radiance,
    kelvin_to_rgb,
    atmospheric_perspective,
)

# Below this HSLuv chroma a local color is treated as neutral gray:
# it must stay achromatic through value/shadow rendering, so warm grays
# don't get hue-shifted or SSS-tinted into brown.
NEUTRAL_CHROMA = 0.12
# K/L brush-value nudge: fraction of HSV value applied per press.
VALUE_NUDGE_STEP = 0.05
from .frame_prof import fprof as _fprof
import math
import time



from .prof import P as _P, t as _pt
from .anim_prof import anim as _anim

try:
    import numpy as np
    _HAS_NUMPY = True
except ImportError:
    np = None
    _HAS_NUMPY = False



from .core.debug import debug_log
from .core.utils import (
    q_to_managed_color,
    managed_to_q_color,
    delete_layout,
    get_color_idx,
    get_managed_color_comps,
    set_managed_color_comps
)
from .core.models import (
    MaterialProfile, MATERIAL_LIBRARY, MATERIAL_FLAT,
    CATEGORY_LABELS, get_material_profile, get_category_materials,
)
from .ui.components.color_widgets import RippleMixin

from .ui.components.toggle_switch import ToggleSwitch
from .ui.components.chip_effect import ChipEffect
from .ui.components.parameter_slider import ParameterSlider
from .ui.components.color_wheel import ColorWheelWidget, OklchColorState
from .ui.components.l_slider import LSliderWidget
from .ui.components.c_slider import CSliderWidget
from .compute.cluster_engine import cluster_colors
from .compute.auto_mix import AutoMixEngine
from .ui.components.color_widgets import (
    BalanceHint, IconManager, HoverIconBtn,
    CategoryButton, MaterialCycler, CollapsibleSection,
    create_divider, ColorBtn,
    _qcolor_to_hex, set_render_cooldown,
)
from .ui.components.color_health_visual import ColorHealthVisual

# Light presets — scientifically accurate color temperatures
# Key colors from CIE standard illuminants, ambient from sky/blackbody.
# Tag: "natural" = sky/sun sources, "studio" = fixture-based lighting.
# Final two fields = nominal blackbody temp (K) + tint (−1..1) so the Temp/Tint
# sliders snap to the preset when it is applied.
RAMP_RIM_STRENGTH = 0.6   # RIM button strength (Shading Ramp and LDT cube share it)

LIGHT_PRESETS = [
    ("sun",   (1.000, 0.953, 0.881), 0.70, (0.723, 0.864, 1.000), 0.20, "Daylight",    "natural", 5500, 0.0),
    ("cloud", (0.912, 0.946, 1.000), 0.50, (0.826, 0.904, 1.000), 0.35, "Overcast",    "natural", 6500, 0.0),
    ("moon",  (1.000, 0.979, 1.000), 0.18, (0.662, 0.841, 1.000), 0.08, "Moonlight",   "natural", 7000, 0.0),
    ("bulb",  (1.000, 0.680, 0.390), 0.60, (1.000, 0.780, 0.550), 0.25, "Tungsten",    "natural", 2700, 0.0),
    ("softbox", (1.000, 0.980, 0.940), 0.80, (0.820, 0.870, 0.950), 0.30, "Softbox",    "studio", 5000, 0.0),
    ("ring",    (1.000, 0.960, 0.920), 0.70, (0.880, 0.910, 0.950), 0.35, "Ring Light", "studio", 5200, 0.0),
    ("fluor",   (0.900, 0.940, 1.000), 0.60, (0.820, 0.880, 1.000), 0.25, "Fluorescent", "studio", 4500, 0.0),
    ("led",     (1.000, 0.970, 0.930), 0.85, (0.860, 0.890, 0.940), 0.30, "LED Panel",  "studio", 5000, 0.0),
    ("spot",    (1.000, 0.800, 0.550), 0.90, (0.650, 0.680, 0.760), 0.15, "Spotlight",  "studio", 3200, 0.0),
    ("hmi",     (1.000, 0.985, 0.950), 0.90, (0.780, 0.860, 1.000), 0.25, "HMI",        "studio", 5600, 0.0),
]

SWATCH_LABELS = ["Local", "Key", "Shadow", "Bounce"]
DUPLICATE_SLOT_THRESHOLD = 1.5


class FloatingNotification(QWidget):
    """Floating pill notification that slides up and fades in with easing."""

    _STYLES = {
        "info":    "background: #3F5865; color: #D3C6AA;",
        "success": "background: #48584E; color: #A7C080;",
        "warning": "background: #55544A; color: #DBBC7F;",
        "error":   "background: #59464C; color: #E67E80;",
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self._label = QLabel(self)
        self._label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._label.setStyleSheet(
            "font-size: 11px; font-weight: bold; background: transparent;"
            "padding: 6px 24px; border: none;"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._label)
        self.setFixedHeight(32)
        self.hide()

        # Drop shadow
        self._shadow = QGraphicsDropShadowEffect(self)
        self._shadow.setBlurRadius(16)
        self._shadow.setOffset(0, 2)
        self._shadow.setColor(QColor(0, 0, 0, 90))
        self.setGraphicsEffect(self._shadow)

        # Slide-up animation
        self._slide_anim = QPropertyAnimation(self, b"geometry")
        self._slide_anim.setDuration(300)
        self._slide_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        # Fade in via opacity
        self._opacity = QGraphicsOpacityEffect(self)
        self._opacity.setOpacity(0.0)

        # Show group: slide
        self._show_group = QParallelAnimationGroup(self)
        self._show_group.addAnimation(self._slide_anim)

        # Hide group
        self._hide_group = QParallelAnimationGroup(self)
        self._hide_slide = QPropertyAnimation(self, b"geometry")
        self._hide_slide.setDuration(250)
        self._hide_slide.setEasingCurve(QEasingCurve.Type.InCubic)
        self._hide_group.addAnimation(self._hide_slide)
        self._hide_group.finished.connect(self.hide)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.dismiss)

    def _fit_to_content(self):
        """Size pill to full parent width."""
        pw = self.parent()
        if pw is None:
            return
        self.setFixedWidth(pw.width() - 40)

    def show_message(self, message, duration_ms=2000, level="info"):
        self._hide_timer.stop()
        self._show_group.stop()
        self._hide_group.stop()

        self._label.setText(message)
        style = self._STYLES.get(level, self._STYLES["info"])
        self.setStyleSheet(f"border-radius: 14px; {style}")

        pw = self.parent()
        if pw is None:
            return

        # Dynamic sizing
        self.setFixedHeight(32)
        self._fit_to_content()

        pw_w = pw.width()
        pw_h = pw.height()
        w = self.width()
        h = self.height()
        x = (pw_w - w) // 2
        center_y = (pw_h - h) // 2
        start_y = center_y + 30

        self.move(x, start_y)
        self.show()
        self.raise_()

        self._slide_anim.setStartValue(QRect(x, start_y, w, h))
        self._slide_anim.setEndValue(QRect(x, center_y, w, h))
        self._show_group.start()

        self._hide_timer.start(duration_ms)

    def dismiss(self):
        self._hide_timer.stop()
        self._show_group.stop()

        r = self.geometry()
        self._hide_slide.setStartValue(r)
        self._hide_slide.setEndValue(QRect(r.x(), r.y() + 25, r.width(), r.height()))
        self._hide_group.start()

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            if self.isVisible():
                self._fit_to_content()
                pw = self.parent()
                if pw is not None:
                    r = self.geometry()
                    x = (pw.width() - r.width()) // 2
                    center_y = (pw.height() - r.height()) // 2
                    self.move(x, center_y)
        return super().eventFilter(obj, event)


class ColorManager(QWidget):
    lightingChanged = pyqtSignal(dict)
    colorChanged = pyqtSignal(object)  # emits ManagedColor when color changes from UI

    def __init__(self, app: App, name, parent=None):
        super().__init__(parent)
        self.app = app
        self.name = name
        self.setStyleSheet(
            "QToolTip { background: #2D353B; color: #D3C6AA; border: 1px solid #475258;"
            " border-radius: 4px; padding: 4px 8px; font-size: 10px; }"
        )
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
        for i in range(4):
            self.color_btns[i].clicked.connect(lambda idx=i: self._on_swatch_btn_clicked(idx))
        self.color_wheel = ColorWheelWidget(self)
        self.color_wheel.colorChanged.connect(self._on_picker_color_changed)
        self.color_wheel.pickStarted.connect(self._on_picker_pick_started)
        self.color_wheel.pickEnded.connect(self._on_picker_pick_ended)
        self._picker_dragging = False
        self._l_slider_dragging = False
        self._c_slider_dragging = False
        self._last_fg_rgb = None
        self._pending_picker_color = (0.65, 0.15, 0.0)
        self._notif = FloatingNotification(self)

        self._update_colors_timer = QTimer(self)
        self._update_colors_timer.setSingleShot(True)
        self._update_colors_timer.setInterval(33)  # ~30fps debounce (33ms)
        self._update_colors_timer.timeout.connect(self._debounce_update_colors_callback)
        self._force_next_color_update = False

        self._picker_fg_timer = QTimer(self)
        self._picker_fg_timer.setSingleShot(True)
        self._picker_fg_timer.setInterval(50)
        self._picker_fg_timer.timeout.connect(self._apply_picker_fg)

        self._save_settings_timer = QTimer(self)
        self._save_settings_timer.setSingleShot(True)
        self._save_settings_timer.setInterval(500)  # Save 500ms after last change
        self._save_settings_timer.timeout.connect(self._debounce_save_settings_callback)

        self._hue_journey_timer = None
        self._prev_active_local_idx = -2  # Sentinel: never matches initial state
        # Main container for local color chips (vertical layout for wrapping)
        self.locals_chips_container = QWidget()
        self.locals_chips_main_layout = QVBoxLayout()
        self.locals_chips_main_layout.setSpacing(2)
        self.locals_chips_main_layout.setContentsMargins(0, 0, 0, 0)
        self.locals_chips_container.setLayout(self.locals_chips_main_layout)
        self._last_palette_colors = None  # (hex, name) list for 60-30-10 bar
        self._palette_bar_widget = None   # Cached bar widget
        self.balance_hint = BalanceHint(self)

        self.balance_hint.setVisible(True)

        # Journey Strip
        self._clusters: list = []
        self._active_cluster_idx = 0
        self.hierarchy_hint_label = None
        self._bind_flash_timer = None
        self._bind_flash_count = 0
        
        # Light preset buttons (for exclusive selection)
        self._light_preset_btns = []

        self.setup_ui()

        # Auto-mix engine
        self.auto_mix_engine = AutoMixEngine(self.app, parent=self)
        self.auto_mix_engine.mode = self.app.auto_mix_mode
        self.auto_mix_engine.mix_strength = self.app.auto_mix_strength
        self.auto_mix_engine.mix_radius = self.app.auto_mix_radius
        self.auto_mix_engine.quality = self.app.auto_mix_quality
        self.auto_mix_engine.auto_radius = self.app.auto_mix_auto_radius
        self.auto_mix_engine.value_colorize = self.app.value_colorize_enabled
        self.auto_mix_engine.value_colorize_sensitivity = self.app.value_colorize_sensitivity
        self.auto_mix_engine.value_colorize_layer_below = self.app.value_colorize_layer_below
        self.app._auto_mix_engine = self.auto_mix_engine

        # Connect to app.colorChanged for external color updates (e.g., from Cube)
        self.app.colorChanged.connect(self.on_foreground_color_changed)

        # ⚡ Refresh UI to show persisted local colors
        # This ensures colors loaded from load_settings() appear in the chips panel
        self._rebuild_locals_row()

        self.destroyed.connect(self._on_destroyed)

    def _on_destroyed(self):
        """Stop all timers and disconnect signals on widget destruction."""
        for timer in (self._update_colors_timer, self._save_settings_timer,
                      self._picker_fg_timer):
            timer.stop()
            timer.timeout.disconnect()
        for sec in getattr(self, '_right_sections', []):
            w = getattr(sec, '_section_watcher', None)

    def on_foreground_color_changed(self, color):
        """Called when app's foreground color changes externally (e.g., from Cube picker).
        
        Updates all UI components (sliders, swatches, wheel, etc.) WITHOUT emitting
        colorChanged signal back to avoid infinite loops.
        """
        try:
            self.blockSignals(True)
            
            # Convert to QColor for UI components
            canvas = self.app.canvas
            if not canvas:
                return
            # color may be QColor or ManagedColor
            if hasattr(color, 'colorForCanvas'):
                qc = color.colorForCanvas(canvas)
            else:
                qc = color  # assume QColor
            
            # Update color wheel via OKLCH
            if hasattr(self, 'color_wheel') and self.color_wheel:
                self.color_wheel.blockSignals(True)
                # Get OKLCH from ManagedColor
                if hasattr(color, 'oklch'):
                    L, C, H = color.oklch
                    self.color_wheel.set_color(L, C, H)
                else:
                    # Fallback: convert via QColor
                    qc = color if not hasattr(color, 'colorForCanvas') else color.colorForCanvas(self.app.canvas)
                    r, g, b = qc.redF(), qc.greenF(), qc.blueF()
                    self.color_wheel.set_from_rgb(r, g, b)
                self.color_wheel.blockSignals(False)
            
            # Update L slider (lightness)
            if hasattr(self, '_l_slider') and self._l_slider:
                self._l_slider.blockSignals(True)
                lightness = color.lightnessF() if hasattr(color, 'lightnessF') else (color.valueF() / 100.0 if hasattr(color, 'valueF') else 0.5)
                self._l_slider.setValue(int(round(lightness * 1000)))
                self._l_slider.blockSignals(False)
            
            # Update H (hue) input - use QColor's hsvHue
            if hasattr(self, '_h_input') and self._h_input:
                self._h_input.blockSignals(True)
                qc = color if not hasattr(color, 'colorForCanvas') else color.colorForCanvas(self.app.canvas)
                self._h_input.setText(str(int(round(qc.hsvHue()))))
                self._h_input.blockSignals(False)
            
            # Update C (chroma) input
            if hasattr(self, '_c_input') and self._c_input:
                self._c_input.blockSignals(True)
                self._c_input.blockSignals(False)
            
            # Update HEX input
            if hasattr(self, '_hex_input') and self._hex_input:
                self._hex_input.blockSignals(True)
                self._hex_input.setText(f"#{qc.red():02x}{qc.green():02x}{qc.blue():02x}")
                self._hex_input.blockSignals(False)
            
            # Update swatches
            if hasattr(self, 'update_swatches_selection'):
                self.update_swatches_selection(color)
            
        finally:
            self.blockSignals(False)

    def _add_shortcut_hint(self, widget, shortcut_key: str):
        """Append shortcut hint to widget's tooltip."""
        if widget.toolTip():
            widget.setToolTip(f"{widget.toolTip()}  [{shortcut_key}]")
        else:
            widget.setToolTip(f"[{shortcut_key}]")

    def _add_shortcut_hint_to_slider(self, slider: ParameterSlider, shortcut_key: str):
        """Add shortcut hint to both slider and its value label."""
        self._add_shortcut_hint(slider, shortcut_key)
        self._add_shortcut_hint(slider._slider, shortcut_key)
        self._add_shortcut_hint(slider.value_widget, shortcut_key)

    def _add_shortcut_hint_to_bounded_slider(self, slider, shortcut_key: str):
        """Add shortcut hint to bounded slider."""
        self._add_shortcut_hint(slider, shortcut_key)

    def _show_shortcuts_help(self):
        """Show a popup with all keyboard shortcuts."""
        try:
            from PyQt6.QtWidgets import QDialog, QVBoxLayout, QLabel, QScrollArea, QWidget
            from PyQt6.QtCore import Qt
        except ImportError:
            from PyQt5.QtWidgets import QDialog, QVBoxLayout, QLabel, QScrollArea, QWidget
            from PyQt5.QtCore import Qt

        dialog = QDialog(self)
        dialog.setWindowTitle("Xen-Hue Keyboard Shortcuts")
        dialog.setMinimumWidth(400)
        dialog.setMinimumHeight(450)
        dialog.setStyleSheet("""
            QDialog { background: #1E2326; }
            QLabel { color: #D3C6AA; font-size: 11px; background: transparent; }
            QScrollArea { border: none; background: transparent; }
            QScrollBar:vertical { width: 6px; background: #343F44; border-radius: 3px; }
            QScrollBar::handle:vertical { background: #475258; border-radius: 3px; }
        """)

        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        title = QLabel("⌨️ Xen-Hue Keyboard Shortcuts")
        title.setStyleSheet("font-size: 14px; font-weight: bold; color: #A7C080;")
        layout.addWidget(title)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setSpacing(8)
        content_layout.setContentsMargins(0, 0, 0, 0)

        shortcuts = [
            ("🔒 General", [
                ("Ctrl+L", "Lock/Unlock swatches"),
                ("Ctrl+P", "Add current foreground to local palette"),
                ("Ctrl+Shift+H", "Toggle HUD"),
            ]),
            ("🎨 Material Binding", [
                ("Ctrl+B", "Capture material binding"),
                ("Ctrl+Shift+B", "Clear binding"),
            ]),
            ("🔄 Auto-Mix (legacy, XENHUE_AUTOMIX=1)", [
                ("Ctrl+M", "Toggle Auto-Mix (off ↔ dab)"),
                ("Ctrl+Shift+M", "Toggle Auto-Mix Smudge"),
            ]),
            ("🎯 Value Colorize", [
                ("Ctrl+Shift+V", "Toggle Value Colorize"),
            ]),
            ("⌨️ K/L Keys (mode-dependent)", [
                ("K / L", "Nudge AO (when K/L→AO active)"),
                ("K / L", "Nudge local color value (default)"),
            ]),
            ("🖱️ Mouse", [
                ("Ctrl+Click (ColorBtn)", "Capture foreground to light/ground"),
                ("Right-click (ColorBtn)", "Context menu"),
                ("Wheel on slider", "Adjust value"),
                ("Ctrl+Wheel on slider", "Fine adjust (10x)"),
                ("Arrow Keys on slider", "Step by 1%"),
            ]),
        ]

        for category, items in shortcuts:
            cat_label = QLabel(category)
            cat_label.setStyleSheet("font-size: 11px; font-weight: bold; color: #A7C080; margin-top: 8px;")
            content_layout.addWidget(cat_label)

            for key, desc in items:
                row = QHBoxLayout()
                row.setSpacing(12)

                key_label = QLabel(key)
                key_label.setStyleSheet("""
                    background: #343F44; color: #D699B6;
                    font-family: monospace; font-size: 10px; font-weight: bold;
                    padding: 2px 8px; border-radius: 3px;
                    border: 1px solid #475258;
                """)
                key_label.setFixedWidth(130)
                key_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
                row.addWidget(key_label)

                desc_label = QLabel(desc)
                desc_label.setStyleSheet("color: #D3C6AA; font-size: 10px;")
                desc_label.setWordWrap(True)
                row.addWidget(desc_label, 1)

                content_layout.addLayout(row)

        content_layout.addStretch()
        scroll.setWidget(content)
        layout.addWidget(scroll)

        # Close button
        close_btn = QPushButton("Close")
        close_btn.setFixedHeight(30)
        close_btn.setStyleSheet("""
            QPushButton {
                background: #343F44; color: #D3C6AA;
                border: 1px solid #475258; border-radius: 4px;
                font-size: 11px; font-weight: bold;
            }
            QPushButton:hover { background: #3D484D; border-color: #A7C080; }
            QPushButton:pressed { background: #A7C080; color: #1E2326; }
        """)
        close_btn.clicked.connect(dialog.accept)
        layout.addWidget(close_btn)

        dialog.exec()

    def setup_ui(self):
        main_layout = QVBoxLayout()
        main_layout.setSpacing(8)
        main_layout.setContentsMargins(0, 6, 0, 6)
        main_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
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
            except Exception:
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
        self.ground_color_btn = ColorBtn(_safe_color(self.app.ground_color, QColor.fromRgbF(1.0, 0.92, 0.82)), "Ground")
        self.ground_color_btn.setMinimumWidth(60)
        self.ground_color_btn.setToolTip("Ground/Bounce color — the surface the key light reflects off into the shadow (Ctrl+Click to capture foreground)")
        self.ground_color_btn.clicked.connect(lambda: self.app.try_set_foreground_color(self.app.ground_color))
        self.ground_color_btn.ctrl_clicked.connect(self.slot_set_ground_light)
        top_row.addWidget(self.color_lock_btn)
        top_row.addWidget(self.main_light_color_btn)
        top_row.addWidget(self.ambient_light_color_btn)
        top_row.addWidget(self.ground_color_btn)
        top_row.addStretch()

        # Shortcuts help button
        shortcuts_help_btn = HoverIconBtn(self.icons, "help", 16)
        shortcuts_help_btn.setFixedSize(23, 23)
        shortcuts_help_btn.setToolTip("Show all keyboard shortcuts")
        shortcuts_help_btn.clicked.connect(self._show_shortcuts_help)
        self._chip_effect.apply(shortcuts_help_btn)
        top_row.addWidget(shortcuts_help_btn)

        lighting_section.add_layout(top_row)

        preset_row = QHBoxLayout()
        preset_lbl = QLabel("Preset:")
        preset_lbl.setStyleSheet("font-size: 9px; color: #9DA9A0;")
        preset_row.addWidget(preset_lbl)
        self._light_preset_btns = []
        for icon_name, key_rgb, key_i, amb_rgb, amb_i, name, tag, temp_k, tint in LIGHT_PRESETS:
            if tag == "studio":
                continue
            btn = HoverIconBtn(self.icons, icon_name, 18)
            btn.setFixedSize(29, 23)
            btn.setCheckable(True)
            btn.setToolTip(f"<b>{name}</b><br>Key: {int(key_i*100)}%<br>Ambient: {int(amb_i*100)}%")
            btn.clicked.connect(lambda checked, b=btn, k=key_rgb, ki=key_i, a=amb_rgb, ai=amb_i, n=name, t=temp_k, tt=tint: self._apply_light_preset(b, k, ki, a, ai, n, t, tt))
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

        # Studio lighting fixtures — tagged row
        studio_row = QHBoxLayout()
        studio_lbl = QLabel("Studio:")
        studio_lbl.setStyleSheet("font-size: 9px; color: #7FBBB3;")
        studio_row.addWidget(studio_lbl)
        for icon_name, key_rgb, key_i, amb_rgb, amb_i, name, tag, temp_k, tint in LIGHT_PRESETS:
            if tag != "studio":
                continue
            btn = HoverIconBtn(self.icons, icon_name, 18)
            btn.setFixedSize(29, 23)
            btn.setCheckable(True)
            btn.setToolTip(f"<b>{name}</b><br>Key: {int(key_i*100)}%<br>Ambient: {int(amb_i*100)}%")
            btn.clicked.connect(lambda checked, b=btn, k=key_rgb, ki=key_i, a=amb_rgb, ai=amb_i, n=name, t=temp_k, tt=tint: self._apply_light_preset(b, k, ki, a, ai, n, t, tt))
            btn.toggled.connect(lambda checked, b=btn: self._on_light_preset_toggled(b, checked))
            self._chip_effect.apply(btn)
            studio_row.addWidget(btn)
            self._light_preset_btns.append(btn)
        studio_row.addStretch()
        lighting_section.add_layout(studio_row)
        self._sync_light_preset_selection()

        key_row = self._make_slider_row_with_icon("bulb", "Key light intensity", int(self.app.main_light.intensity * 100), "key_intensity_slider", "key_intensity_label", self.slot_key_intensity_changed)
        lighting_section.add_layout(key_row)
        amb_row = self._make_slider_row_with_icon("moon", "Ambient light intensity", int(self.app.ambient_light.intensity * 100), "amb_intensity_slider", "amb_intensity_label", self.slot_amb_intensity_changed)
        lighting_section.add_layout(amb_row)
        bounce_row = self._make_slider_row("↗️", "Bounce light intensity", int(self.app.bounce_intensity * 100), "bounce_intensity_slider", "bounce_intensity_label", self.slot_bounce_intensity_changed, label_text="Bounce")
        lighting_section.add_layout(bounce_row)

        # Physical lighting: Kelvin temperature + green/magenta tint set the KEY
        # light color from blackbody radiation (like a 3D light's temperature).
        _phys_btn_style = "QPushButton { font-size: 8px; padding: 1px 6px; border: 1px solid #475258; border-radius: 3px; background: #343F44; color: #859289; } QPushButton:checked { background: #3D484D; color: #D3C6AA; border-color: #A7C080; }"
        temp_row = QHBoxLayout()
        self.light_temp_slider = ParameterSlider(label="Temp", min=2000.0, max=10000.0, value=float(self.app.light_temp_k), decimals=0, suffix="K")
        self.light_temp_slider.setToolTip("Key light color temperature (blackbody radiator)")
        self.light_temp_slider.valueChanged.connect(self.slot_light_temp_changed)
        temp_row.addWidget(self.light_temp_slider, 1)
        self._temp_qualifier_label = QLabel("")
        self._temp_qualifier_label.setStyleSheet("font-size: 9px; color: #9DA9A0; background: transparent;")
        self._temp_qualifier_label.setMinimumWidth(64)
        temp_row.addWidget(self._temp_qualifier_label)
        self._update_temp_qualifier()
        lighting_section.add_layout(temp_row)

        # Physical LDT Cube toggle
        phys_row = QHBoxLayout()
        phys_lbl = QLabel("Physical LDT")
        phys_lbl.setStyleSheet("font-size: 9px; color: #9DA9A0;")
        phys_row.addWidget(phys_lbl)
        self.physical_ldt_btn = QPushButton("ON")
        self.physical_ldt_btn.setCheckable(True)
        self.physical_ldt_btn.setChecked(True)
        self.physical_ldt_btn.setFixedHeight(18)
        self.physical_ldt_btn.setStyleSheet(_phys_btn_style)
        self.physical_ldt_btn.setToolTip("Physical LDT: cube responds to live lighting (key/ambient/bounce, material, tonemap, atmosphere). OFF = classic hardcoded geometry.")
        self.physical_ldt_btn.clicked.connect(self.slot_physical_ldt_toggled)
        phys_row.addWidget(self.physical_ldt_btn)
        phys_row.addStretch()
        lighting_section.add_layout(phys_row)

        tint_row = QHBoxLayout()
        self.light_tint_slider = ParameterSlider(label="Tint", min=-100, max=100, value=int(self.app.light_tint * 100), decimals=0, suffix="%", signed=True)
        self.light_tint_slider.setToolTip("Green/Magenta tint on the key light")
        self.light_tint_slider.valueChanged.connect(self.slot_light_tint_changed)
        tint_row.addWidget(self.light_tint_slider, 1)
        lighting_section.add_layout(tint_row)

        exp_row = QHBoxLayout()
        self.exposure_slider = ParameterSlider(label="Exposure", min=0.0, max=6.0, value=float(self.app.exposure_ev), decimals=2, suffix=" EV")
        self.exposure_slider.setToolTip("Scene exposure in EV stops — each +1 EV doubles the key light (2.32 ≈ default)")
        self.exposure_slider.valueChanged.connect(self.slot_exposure_changed)
        exp_row.addWidget(self.exposure_slider, 1)
        lighting_section.add_layout(exp_row)

        atm_row = QHBoxLayout()
        self.atmospheric_slider = ParameterSlider(label="Depth", min=0, max=100, value=int(self.app.atmospheric_depth * 100), decimals=0, suffix="%")
        self.atmospheric_slider.setToolTip(
            "Atmospheric perspective — distant fade\n"
            "0–15% = close character\n"
            "15–40% = mid-ground (recommended)\n"
            "40–70% = far hills\n"
            "70–100% = horizon/sky\n"
            "Chroma floor 45%, hue shift 15%, R1 haze capped at 85%"
        )
        self.atmospheric_slider.valueChanged.connect(self.slot_atmospheric_changed)
        atm_row.addWidget(self.atmospheric_slider, 1)
        lighting_section.add_layout(atm_row)

        tm_row = QHBoxLayout()
        tm_lbl = QLabel("Tonemap")
        tm_lbl.setStyleSheet("font-size: 9px; color: #9DA9A0;")
        tm_row.addWidget(tm_lbl)
        self._tonemap_btns = {}
        for key, lbl in (("reinhard", "Reinhard"), ("reinhard_lum", "Luminance"), ("aces", "ACES")):
            b = QPushButton(lbl)
            b.setCheckable(True)
            b.setFixedHeight(18)
            b.setStyleSheet(_phys_btn_style)
            b.setChecked(self.app.tonemap_mode == key)
            b.clicked.connect(lambda checked, k=key: self.slot_tonemap_changed(k))
            tm_row.addWidget(b)
            self._tonemap_btns[key] = b
        tm_row.addStretch()
        lighting_section.add_layout(tm_row)

        # ── SHADING RAMP (render-style) ──────────────────────────────────────
        # Continuous key->shadow ramp baked from the same lighting physics as
        # the 4-color mix, so the artist can paint with a 3D-lit local color.
        try:
            from .compute.shading_ramp import build_render_ramp  # noqa: F401
            self._has_shading_ramp = True
        except Exception:
            self._has_shading_ramp = False
        self._shading_ramp_steps = 12
        ramp_row = QHBoxLayout()
        ramp_row.setSpacing(0)
        self.shading_ramp_btns = []
        for i in range(self._shading_ramp_steps):
            rbtn = ColorBtn(QColor.fromRgbF(0.5, 0.5, 0.5), f"R{i + 1}", self)
            rbtn.setFixedHeight(20)
            rbtn.setToolTip("Render-style shaded ramp step — click to set foreground")
            rbtn.clicked.connect(lambda b=rbtn: self._on_shading_ramp_click(b))
            ramp_row.addWidget(rbtn, 1)
            self.shading_ramp_btns.append(rbtn)

        ramp_ctrl_row = QHBoxLayout()
        self._ramp_p3_btn = QPushButton("P3")
        self._ramp_p3_btn.setFixedSize(34, 22)
        self._ramp_p3_btn.setCheckable(True)
        self._ramp_p3_btn.setToolTip("Widen gamut to Display P3 (more vibrant)")
        self._ramp_p3_btn.setStyleSheet(_phys_btn_style)
        self._ramp_p3_btn.toggled.connect(lambda _c=False: self._refresh_shading_ramp(force=True))
        ramp_ctrl_row.addWidget(self._ramp_p3_btn)
        self._ramp_rim_btn = QPushButton("RIM")
        self._ramp_rim_btn.setFixedSize(40, 22)
        self._ramp_rim_btn.setCheckable(True)
        self._ramp_rim_btn.setToolTip("Add a rim/edge light to the ramp")
        self._ramp_rim_btn.setStyleSheet(_phys_btn_style)
        self._ramp_rim_btn.toggled.connect(lambda _c=False: self._refresh_shading_ramp(force=True))
        ramp_ctrl_row.addWidget(self._ramp_rim_btn)
        ramp_ctrl_row.addStretch()
        # ramp_row / ramp_ctrl_row are added into the COLOR SWATCHES section
        # (directly below Physical Shading) later, once swatches_section exists.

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

        # Reset button for Material Properties
        reset_material_btn = HoverIconBtn(self.icons, "reset", 16)
        reset_material_btn.setFixedSize(23, 23)
        reset_material_btn.setToolTip("Reset material properties to defaults")
        reset_material_btn.clicked.connect(self.slot_reset_material_defaults)
        self._chip_effect.apply(reset_material_btn)
        material_header_row.addWidget(reset_material_btn)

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
        ao_layout = QHBoxLayout()
        self._kl_ao_btn = QPushButton("K/L→AO")
        self._kl_ao_btn.setCheckable(True)
        self._kl_ao_btn.setFixedHeight(22)
        self._kl_ao_btn.setFixedWidth(56)
        self._kl_ao_btn.setToolTip("Bind K/L keys to the AO slider (±10 steps) instead of nudging the local color")
        self._kl_ao_btn.setStyleSheet(_phys_btn_style)
        self._kl_ao_btn.setChecked(self.app.kl_mode == "ao")
        self._kl_ao_btn.toggled.connect(self._slot_kl_ao_toggled)
        ao_layout.addWidget(self._kl_ao_btn)
        ivs = ParameterSlider(label="AO", min=0, max=100, value=int(self.app.ao_factor * 100), decimals=0, suffix="%")
        ivs.setToolTip("Ambient Occlusion")
        ivs.valueChanged.connect(self.slot_ao_changed)
        self.ao_slider = ivs
        self.ao_label = ivs.value_widget
        ao_layout.addWidget(ivs, 1)
        material_section.add_layout(ao_layout)

        ior_row = QHBoxLayout()
        self.ior_slider = ParameterSlider(label="IOR", min=1.0, max=2.5, value=float(self.app.ior), decimals=2, suffix="")
        self.ior_slider.setToolTip("Index of refraction → dielectric specular strength (1.0 none, 1.33 water, 1.5 standard glass, 2.42 diamond)")
        self.ior_slider.valueChanged.connect(self.slot_ior_changed)
        ior_row.addWidget(self.ior_slider, 1)
        material_section.add_layout(ior_row)

        # ── HUE SHIFT (sliders) ──────────────────────────────────────────────
        hueshift_section = CollapsibleSection("HUE SHIFT")
        # Add header with reset button
        hueshift_header = QHBoxLayout()
        hueshift_header.addStretch()
        reset_hueshift_btn = HoverIconBtn(self.icons, "reset", 16)
        reset_hueshift_btn.setFixedSize(23, 23)
        reset_hueshift_btn.setToolTip("Reset hue shift to defaults")
        reset_hueshift_btn.clicked.connect(self.slot_reset_hueshift_defaults)
        self._chip_effect.apply(reset_hueshift_btn)
        hueshift_header.addWidget(reset_hueshift_btn)
        hueshift_section.add_layout(hueshift_header)
        
        hueshift_section.add_layout(self._make_slider_row_with_icon("hue_shift", "Hue shift strength", int(self.app.hue_shift_amount * 100), "hueshift_amt_slider", "hueshift_amt_label", self.slot_hueshift_amt_changed, label_text="Shift"))
        hueshift_warm_row = QHBoxLayout()
        self.hueshift_warm_slider = ParameterSlider(label="Warm/Cool", min=-100, max=100, value=int(self.app.hue_shift_warmth * 100), decimals=0, suffix="%", signed=True)
        self.hueshift_warm_slider.valueChanged.connect(self.slot_hueshift_warm_changed)
        hueshift_warm_row.addWidget(self.hueshift_warm_slider)
        self.hueshift_warm_label = self.hueshift_warm_slider.value_widget
        hueshift_section.add_layout(hueshift_warm_row)
        # DISABLED: HUE SHIFT panel hidden from UI (code kept intact, ready
        # for re-enable by removing the hide() call below).
        hueshift_section.hide()

        # ── LOCAL PALETTE (toolbar collapsible) ───────────────────────────
        self.locals_row_layout = QHBoxLayout()
        self.locals_row_layout.setSpacing(4)
        locals_lbl = QLabel("Locals:")
        locals_lbl.setStyleSheet("font-size: 9px; color: #9DA9A0;")
        locals_lbl.setFixedWidth(45)
        self.locals_row_layout.addWidget(locals_lbl)
        add_local_btn = HoverIconBtn(self.icons, "brush", 14)
        add_local_btn.setFixedSize(23, 23)
        add_local_btn.setToolTip(f"Add current foreground to local palette [{self.app.shortcut_add_local}]")
        add_local_btn.clicked.connect(self.slot_add_local_color)
        self._chip_effect.apply(add_local_btn)
        self.locals_row_layout.addWidget(add_local_btn)
        self.locals_row_layout.addWidget(self.locals_chips_container)
        self.locals_row_layout.addStretch()

        # Outer vertical layout: chips row on top, proportional bar below
        self.locals_outer_layout = QVBoxLayout()
        self.locals_outer_layout.setSpacing(2)
        self.locals_outer_layout.setContentsMargins(0, 0, 0, 0)
        self.locals_outer_layout.addLayout(self.locals_row_layout)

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
        self.bind_status_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        binding_row.addWidget(self.bind_status_lbl)
        self.bind_capture_btn = HoverIconBtn(self.icons, "capture", 14)
        self.bind_capture_btn.setCheckable(True)
        self.bind_capture_btn.setFixedSize(23, 23)
        self.bind_capture_btn.setToolTip(f"Capture material binding [{self.app.shortcut_bind}]")
        self.bind_capture_btn.clicked.connect(self.slot_bind_capture)
        self._chip_effect.apply(self.bind_capture_btn)
        binding_row.addWidget(self.bind_capture_btn)
        self.bind_clear_btn = HoverIconBtn(self.icons, "capture-off", 14)
        self.bind_clear_btn.setFixedSize(23, 23)
        self.bind_clear_btn.setToolTip(f"🔄 Clear binding [{self.app.shortcut_clear_bind}]")
        self.bind_clear_btn.clicked.connect(self.slot_bind_clear)
        self._chip_effect.apply(self.bind_clear_btn)
        binding_row.addWidget(self.bind_clear_btn)
        self.clear_all_locals_btn = HoverIconBtn(self.icons, "brush-off", 14)
        self.clear_all_locals_btn.setFixedSize(23, 23)
        self.clear_all_locals_btn.setToolTip("🗑️ Clear all local colors")
        self.clear_all_locals_btn.clicked.connect(self.slot_clear_all_locals)
        self._chip_effect.apply(self.clear_all_locals_btn)
        binding_row.addWidget(self.clear_all_locals_btn)
        binding_row.addStretch()

        self.local_palette_section = CollapsibleSection("LOCAL PALETTE")
        self.local_palette_section.content_layout.setContentsMargins(0, 6, 0, 6)
        # Add header with reset button
        locals_header = QHBoxLayout()
        locals_header.addStretch()
        reset_locals_btn = HoverIconBtn(self.icons, "reset", 16)
        reset_locals_btn.setFixedSize(23, 23)
        reset_locals_btn.setToolTip("Reset local palette to defaults")
        reset_locals_btn.clicked.connect(self.slot_reset_locals_defaults)
        self._chip_effect.apply(reset_locals_btn)
        locals_header.addWidget(reset_locals_btn)
        self.local_palette_section.add_layout(locals_header)
        
        self.local_palette_section.add_layout(self.locals_outer_layout)
        self.local_palette_section.add_layout(cluster_legend_row)
        self.local_palette_section.add_layout(binding_row)

        # ── COLOR SWATCHES (toolbar collapsible) ─────────────────────────
        self.vrange_btns = [ColorBtn(QColor.fromRgbF(0.1*i, 0.1*i, 0.1*i), f"Step {i+1}", self) for i in range(7)]
        for btn in self.vrange_btns:
            btn.setFixedHeight(20)
            btn.clicked.connect(lambda b=btn: self._set_fg(b))
            btn.right_clicked.connect(lambda pos, b=btn: self._show_context_menu(b, pos))

        swatches_section = CollapsibleSection("COLOR SWATCHES")
        swatches_section.content_layout.setContentsMargins(0, 6, 0, 6)
        # Add header with reset button
        swatches_header = QHBoxLayout()
        swatches_header.addStretch()
        reset_swatches_btn = HoverIconBtn(self.icons, "reset", 16)
        reset_swatches_btn.setFixedSize(23, 23)
        reset_swatches_btn.setToolTip("Reset color swatches to defaults")
        reset_swatches_btn.clicked.connect(self.slot_reset_swatches_defaults)
        self._chip_effect.apply(reset_swatches_btn)
        swatches_header.addWidget(reset_swatches_btn)
        swatches_section.add_layout(swatches_header)
        
        swatches_row = QHBoxLayout()
        swatches_row.setSpacing(0)
        for i, (btn, lbl_text) in enumerate(zip(self.color_btns, SWATCH_LABELS)):
            col = QVBoxLayout()
            lbl = QLabel(lbl_text)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet("font-size: 9px; color: #9DA9A0; font-weight: bold;")
            col.addWidget(lbl)
            col.addWidget(btn)
            swatches_row.addLayout(col, 1)
        swatches_section.add_layout(swatches_row)
        vrange_header = QHBoxLayout()
        vrange_header.setSpacing(4)
        vrange_lbl = QLabel("Value Range (7 steps)")
        vrange_lbl.setStyleSheet("font-size: 9px; color: #9DA9A0; margin-top: 6px;")
        vrange_header.addWidget(vrange_lbl)
        _vr_btn_style = "QPushButton { font-size: 8px; padding: 1px 6px; border: 1px solid #475258; border-radius: 3px; background: #343F44; color: #859289; } QPushButton:checked { background: #3D484D; color: #D3C6AA; border-color: #A7C080; }"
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
        vrange_row.setSpacing(0)
        for btn in self.vrange_btns:
            vrange_row.addWidget(btn, 1)
        swatches_section.add_layout(vrange_row)
        self.color_swatches_section = swatches_section

        # ── PHYSICAL SHADING ROW (7 STEP BRDF) ───────────────────────────────
        self.phys_range_btns = [ColorBtn(QColor.fromRgbF(0.1*i, 0.1*i, 0.1*i), f"P{i+1}", self) for i in range(7)]
        for btn in self.phys_range_btns:
            btn.setFixedHeight(20)
            btn.clicked.connect(lambda b=btn: self._set_fg(b))
            btn.right_clicked.connect(lambda pos, b=btn: self._show_context_menu(b, pos))

        phys_header = QHBoxLayout()
        phys_header.setSpacing(4)
        phys_lbl = QLabel("Physical Shading (7 steps)")
        phys_lbl.setStyleSheet("font-size: 9px; color: #9DA9A0; margin-top: 6px;")
        phys_header.addWidget(phys_lbl)
        phys_header.addStretch()
        swatches_section.add_layout(phys_header)
        phys_row = QHBoxLayout()
        phys_row.setSpacing(0)
        for btn in self.phys_range_btns:
            phys_row.addWidget(btn, 1)
        swatches_section.add_layout(phys_row)
        self.physical_shading_section = phys_row

        # ── SHADING RAMP ROW (render-style, sits directly below Physical) ─────
        ramp_header = QHBoxLayout()
        ramp_header.setSpacing(4)
        ramp_hdr_lbl = QLabel("Shading Ramp (12 steps · R1–R12)")
        ramp_hdr_lbl.setStyleSheet("font-size: 9px; color: #D699B6; margin-top: 6px;")
        ramp_header.addWidget(ramp_hdr_lbl)
        ramp_header.addStretch()
        swatches_section.add_layout(ramp_header)
        swatches_section.add_layout(ramp_row)
        swatches_section.add_layout(ramp_ctrl_row)
        self.shading_ramp_section = ramp_row

        # ── Atmospheric Depth Falloff Indicator ───────────────────────────────
        self.depth_falloff_container = QWidget()
        self.depth_falloff_container.setFixedHeight(14)
        self.depth_falloff_container.setVisible(False)
        falloff_layout = QHBoxLayout(self.depth_falloff_container)
        falloff_layout.setContentsMargins(2, 0, 2, 0)
        falloff_layout.setSpacing(8)

        self.depth_falloff_label = QLabel("")
        self.depth_falloff_label.setStyleSheet("font-size: 8px; color: #6A6A6A;")
        falloff_layout.addWidget(self.depth_falloff_label)

        self.depth_falloff_bar = QWidget()
        self.depth_falloff_bar.setFixedHeight(4)
        self.depth_falloff_bar.setFixedWidth(120)
        falloff_layout.addWidget(self.depth_falloff_bar)

        falloff_layout.addStretch()
        swatches_section.add_widget(self.depth_falloff_container)

        # Populate now that the swatches section holds the ramp.
        self._refresh_shading_ramp()

        # ── VALUE SCALE ROW (9 steps, 1=white → 9=black) ─────────────────────
        self.value_scale_btns = [
            ColorBtn(QColor.fromRgbF(1.0 - i / 8.0, 1.0 - i / 8.0, 1.0 - i / 8.0), f"V{i+1}", self)
            for i in range(9)
        ]
        for btn in self.value_scale_btns:
            btn.setFixedHeight(20)
            btn.clicked.connect(lambda b=btn: self._set_fg(b))
            btn.right_clicked.connect(lambda pos, b=btn: self._show_context_menu(b, pos))

        value_scale_header = QHBoxLayout()
        value_scale_header.setSpacing(4)
        value_scale_lbl = QLabel("Value Scale (9 steps · 1=white 9=black)")
        value_scale_lbl.setStyleSheet("font-size: 9px; color: #9DA9A0; margin-top: 6px;")
        value_scale_header.addWidget(value_scale_lbl)
        value_scale_header.addStretch()
        swatches_section.add_layout(value_scale_header)
        value_scale_row = QHBoxLayout()
        value_scale_row.setSpacing(0)
        for btn in self.value_scale_btns:
            value_scale_row.addWidget(btn, 1)
        swatches_section.add_layout(value_scale_row)
        self.value_scale_section = value_scale_row

        # ── HUE SHIFT GRID (RIGHT - 40%) ─────────────────────────────────────
        self.grid_section = CollapsibleSection("HUE SHIFT GRID")
        self.grid_section.content_layout.setContentsMargins(0, 6, 0, 6)
        grid_header = QHBoxLayout()
        grid_lbl = QLabel("Marco Bucci Style")
        grid_lbl.setStyleSheet("font-size: 9px; color: #9DA9A0;")
        help_btn = HoverIconBtn(self.icons, "help", 13)
        help_btn.setFixedSize(16, 16)
        help_btn.setToolTip("<b>Marco Bucci Hue Shifting</b><br><br>☀️ <b>Warm Light</b> → Shadows shift COOL<br>● <b>Neutral</b> → Pure value gradient<br>🌙 <b>Cool Light</b> → Shadows shift WARM")
        grid_header.addWidget(grid_lbl)
        grid_header.addWidget(help_btn)
        grid_header.addStretch()
        # Reset button for Hue Shift Grid
        reset_grid_btn = HoverIconBtn(self.icons, "reset", 16)
        reset_grid_btn.setFixedSize(23, 23)
        reset_grid_btn.setToolTip("Reset hue shift grid to defaults")
        reset_grid_btn.clicked.connect(self.slot_reset_grid_defaults)
        self._chip_effect.apply(reset_grid_btn)
        grid_header.addWidget(reset_grid_btn)
        self.grid_section.add_layout(grid_header)
        
        # Grid mode selector: ☀️ Warm light→cool shadows, ● Neutral, 🌙 Cool light→warm shadows
        mode_row = QHBoxLayout()
        mode_row.setSpacing(4)
        self._grid_mode_btns = []
        for mode_idx, (mode_val, emoji, label, color) in enumerate([
            (1, "☀️", "Warm Light → Cool Shadows", "#DBBC7F"),
            (2, "●", "Neutral", "#9DA9A0"),
            (3, "🌙", "Cool Light → Warm Shadows", "#7FBBB3"),
        ]):
            btn = QPushButton(f"{label}")
            btn.setCheckable(True)
            btn.setFixedHeight(24)
            btn.setStyleSheet(f"""
                QPushButton {{ 
                    font-size: 10px; color: #888; background: #181818; 
                    border: 1px solid #252525; border-radius: 6px; padding: 0 10px; 
                }}
                QPushButton:checked {{ 
                    background: #2a2218; border-color: #ff8c42; color: #ff8c42; 
                }}
                QPushButton:hover {{ border-color: #333; color: #aaa; }}
            """)
            btn.setToolTip(f"{emoji} {label}")
            btn.clicked.connect(lambda checked, m=mode_val: self._set_grid_mode(m))
            mode_row.addWidget(btn)
            self._grid_mode_btns.append(btn)
        mode_row.addStretch()
        self.grid_section.add_layout(mode_row)
        
        # Set initial checked state
        # Buttons at indices 0,1,2 correspond to modes 1,2,3 (0=auto has no button)
        initial_mode = self.app.hue_shift_grid_mode
        btn_idx = initial_mode - 1  # mode 1->idx 0, mode 2->idx 1, mode 3->idx 2
        if 0 <= btn_idx < len(self._grid_mode_btns):
            self._grid_mode_btns[btn_idx].setChecked(True)
        
        GRID_COLS, GRID_ROWS = 7, 3
        self.grid_btns = []
        grid_container = QHBoxLayout()
        grid_container.setSpacing(0)
        grid_container.setContentsMargins(0, 0, 0, 0)
        labels_layout = QVBoxLayout()
        labels_layout.setSpacing(3)
        labels_layout.setContentsMargins(0, 0, 0, 0)
        for emoji, color in [("☀️", "#DBBC7F"), ("●", "#9DA9A0"), ("🌙", "#7FBBB3")]:
            lbl = QLabel(emoji)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet(f"font-size: 15px; color: {color};")
            lbl.setFixedSize(28, 18)
            labels_layout.addWidget(lbl)
        grid_layout = QVBoxLayout()
        grid_layout.setSpacing(0)
        grid_layout.setContentsMargins(0, 0, 0, 0)
        for row in range(GRID_ROWS):
            row_layout = QHBoxLayout()
            row_layout.setSpacing(0)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_btns = []
            for col in range(GRID_COLS):
                btn = ColorBtn(QColor.fromRgbF(0.5, 0.5, 0.5), f"R{row+1}C{col+1}", self)
                btn.setFixedHeight(18)
                btn.clicked.connect(lambda b=btn: self._set_fg(b))
                btn.right_clicked.connect(lambda pos, b=btn: self._show_context_menu(b, pos))
                row_layout.addWidget(btn, 1)
                row_btns.append(btn)
            self.grid_btns.append(row_btns)
            grid_layout.addLayout(row_layout)
        grid_container.addLayout(labels_layout)
        grid_container.addLayout(grid_layout)
        self.grid_section.add_layout(grid_container)

        # ── COLOR HEALTH (RIGHT - 40%) ───────────────────────────────────────
        self.health_visual = ColorHealthVisual()

        # ═══════════════════════════════════════════════════════════════════════
        # ARRANGE LAYOUT
        # ═══════════════════════════════════════════════════════════════════════

        # ── LEFT (60%): COLOR WHEEL + HARMONY ────────────────────────────
        left_side = QVBoxLayout()
        left_side.setSpacing(0)
        left_side.setAlignment(Qt.AlignmentFlag.AlignTop)

        # ── COLOR WHEEL SECTION (collapsible) ──
        self._color_wheel_section = CollapsibleSection("COLOR WHEEL")
        # Add header with reset button
        wheel_header = QHBoxLayout()
        wheel_header.addStretch()
        reset_wheel_btn = HoverIconBtn(self.icons, "reset", 16)
        reset_wheel_btn.setFixedSize(23, 23)
        reset_wheel_btn.setToolTip("Reset color wheel to defaults")
        reset_wheel_btn.clicked.connect(self.slot_reset_wheel_defaults)
        self._chip_effect.apply(reset_wheel_btn)
        self._color_wheel_section.add_layout(wheel_header)

        # Harmony mode buttons row
        harmony_row = QHBoxLayout()
        harmony_row.setSpacing(4)
        self._harmony_btns = {}
        for mode_key, label in [('ana', 'Ana'), ('comp', 'Comp'), ('mono', 'Mono'), ('normal', 'None'), ('split', 'Split')]:
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setFixedHeight(20)
            btn.setStyleSheet(
                "QPushButton { font-size: 9px; color: #859289; background: #343F44; "
                "border: 1px solid #475258; border-radius: 3px; padding: 0 6px; }"
                "QPushButton:checked { color: #A7C080; border: 1px solid #A7C080; "
                "background: #3D484D; }"
                "QPushButton:hover { background: #3D484D; color: #D3C6AA; border: 1px solid #A7C080; }"
            )
            btn.clicked.connect(lambda checked, k=mode_key: self._on_harmony_mode_changed(k))
            harmony_row.addWidget(btn)
            self._harmony_btns[mode_key] = btn
        self._harmony_btns['comp'].setChecked(True)

        # Angle slider (only for analogous)
        self._harmony_angle_lbl = QLabel("30°")
        self._harmony_angle_lbl.setStyleSheet("font-size: 9px; color: #859289;")
        self._harmony_angle_lbl.setFixedWidth(24)
        self._harmony_angle_slider = QSlider(Qt.Orientation.Horizontal)
        self._harmony_angle_slider.setRange(5, 90)
        self._harmony_angle_slider.setValue(30)
        self._harmony_angle_slider.setFixedHeight(18)
        self._harmony_angle_slider.setStyleSheet(
            "QSlider::groove:horizontal { background: #2D353B; height: 3px; border-radius: 1px; }"
            "QSlider::handle:horizontal { background: #A7C080; width: 8px; height: 8px; "
            "margin: -3px 0; border-radius: 4px; }"
            "QSlider::sub-page:horizontal { background: #7FBBB3; border-radius: 1px; }"
        )
        self._harmony_angle_slider.valueChanged.connect(self._on_harmony_angle_changed)
        self._harmony_angle_slider.setVisible(False)
        self._harmony_angle_lbl.setVisible(False)
        harmony_row.addWidget(self._harmony_angle_lbl)
        harmony_row.addWidget(self._harmony_angle_slider, 1)
        self._color_wheel_section.content_layout.addLayout(harmony_row)

        # Color wheel
        self._color_wheel_section.content_layout.addWidget(self.color_wheel)

        # Harmony chips row
        self._harmony_chips_layout = QHBoxLayout()
        self._harmony_chips_layout.setSpacing(4)
        self._harmony_chips_layout.setContentsMargins(0, 4, 0, 4)
        self._harmony_chips_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._harmony_chips_container = QWidget()
        self._harmony_chips_container.setLayout(self._harmony_chips_layout)
        self._color_wheel_section.content_layout.addWidget(self._harmony_chips_container)

        # L slider
        self._l_slider_widget = LSliderWidget(initial_L=0.65)
        self._l_slider_widget.set_fg_callbacks(self._apply_l_fg_drag, self._apply_l_fg)
        self._l_slider_widget.valueChanged.connect(self._on_l_changed)
        self._l_slider_widget.dragStarted.connect(self._on_l_drag_started)
        self._l_slider_widget.dragEnded.connect(self._on_l_drag_ended)

        # C slider
        self._c_slider_widget = CSliderWidget(initial_C=0.15, c_max=0.37)
        self._c_slider_widget.set_fg_callbacks(self._apply_c_fg_drag, self._apply_c_fg)
        self._c_slider_widget.valueChanged.connect(self._on_c_changed)
        self._c_slider_widget.dragStarted.connect(self._on_c_drag_started)
        self._c_slider_widget.dragEnded.connect(self._on_c_drag_ended)

        # L + C sliders side by side (always visible)
        sliders_row = QHBoxLayout()
        sliders_row.setSpacing(4)
        sliders_row.addWidget(self._l_slider_widget, 1)
        sliders_row.addWidget(self._c_slider_widget, 1)
        # Input row: HEX, H, C, A (always visible)
        input_row = QHBoxLayout()
        input_row.setSpacing(3)

        self._hex_input = QLineEdit()
        self._hex_input.setMaxLength(7)
        self._hex_input.setFixedWidth(62)
        self._hex_input.setFixedHeight(18)
        self._hex_input.setStyleSheet(
            "QLineEdit { font-size: 9px; color: #D3C6AA; background: #343F44; "
            "border: 1px solid #475258; border-radius: 3px; padding: 0 3px; }"
        )
        self._hex_input.editingFinished.connect(self._on_hex_edit)
        input_row.addWidget(self._hex_input)

        _input_ss = (
            "QLineEdit { font-size: 9px; color: #D3C6AA; background: #343F44; "
            "border: 1px solid #475258; border-radius: 3px; padding: 0 3px; }"
        )

        self._h_input = QLineEdit()
        self._h_input.setFixedWidth(38)
        self._h_input.setFixedHeight(18)
        self._h_input.setStyleSheet(_input_ss)
        self._h_input.editingFinished.connect(self._on_hca_edit)
        h_lbl = QLabel("H")
        h_lbl.setStyleSheet("font-size: 9px; color: #859289;")
        h_lbl.setFixedWidth(10)
        input_row.addWidget(h_lbl)
        input_row.addWidget(self._h_input)

        self._c_input = QLineEdit()
        self._c_input.setFixedWidth(38)
        self._c_input.setFixedHeight(18)
        self._c_input.setStyleSheet(_input_ss)
        self._c_input.editingFinished.connect(self._on_hca_edit)
        c_lbl = QLabel("C")
        c_lbl.setStyleSheet("font-size: 9px; color: #859289;")
        c_lbl.setFixedWidth(10)
        input_row.addWidget(c_lbl)
        input_row.addWidget(self._c_input)

        self._a_input = QLineEdit()
        self._a_input.setFixedWidth(30)
        self._a_input.setFixedHeight(18)
        self._a_input.setStyleSheet(_input_ss)
        self._a_input.editingFinished.connect(self._on_hca_edit)
        a_lbl = QLabel("A")
        a_lbl.setStyleSheet("font-size: 9px; color: #859289;")
        a_lbl.setFixedWidth(10)
        input_row.addWidget(a_lbl)
        input_row.addWidget(self._a_input)

        input_row.addStretch()
        # Add sliders and inputs inside the collapsible section
        self._color_wheel_section.content_layout.addLayout(sliders_row)
        self._color_wheel_section.content_layout.addLayout(input_row)

        self._color_wheel_section.setFixedHeight(350)
        left_side.addWidget(self._color_wheel_section)
        # DISABLED: color wheel panel hidden from UI (code kept intact, ready
        # for re-enable by removing the hide() call below).
        self._color_wheel_section.hide()

        # self.hue_journey_section = CollapsibleSection("HUE JOURNEY")
        # self._build_hue_journey_ui()
        # left_side.addWidget(self.hue_journey_section)
        # ── COLOR ATLAS ───────────────────────────────────────────────────
        self._color_atlas_section = CollapsibleSection("COLOR ATLAS")
        # Add header with reset button
        atlas_header = QHBoxLayout()
        atlas_header.addStretch()
        reset_atlas_btn = HoverIconBtn(self.icons, "reset", 16)
        reset_atlas_btn.setFixedSize(23, 23)
        reset_atlas_btn.setToolTip("Reset color atlas to defaults")
        reset_atlas_btn.clicked.connect(self.slot_reset_atlas_defaults)
        self._chip_effect.apply(reset_atlas_btn)
        atlas_header.addWidget(reset_atlas_btn)
        self._color_atlas_section.add_layout(atlas_header)
        
        from .ui.color_atlas import ColorAtlasWidget
        self._color_atlas = ColorAtlasWidget()
        self._color_atlas.setFixedHeight(350)
        self._color_atlas.colorSelected.connect(self._on_atlas_color_selected)
        self._color_atlas.addPaletteRequested.connect(self._on_atlas_palette_add)
        self._color_atlas_section.add_widget(self._color_atlas)
        left_side.addWidget(self._color_atlas_section)
        # MATERIAL PROPERTIES lives below the color atlas on the left side.
        left_side.addWidget(material_section)
        left_side.addWidget(create_divider())
        left_widget = QWidget()
        left_widget.setLayout(left_side)

        # ── RIGHT (40%): LIGHTING, HUE SHIFT, HUE GRID, HEALTH ─────
        right_side = QVBoxLayout()
        right_side.setSpacing(0)
        right_side.setAlignment(Qt.AlignmentFlag.AlignTop)
        right_side.addWidget(lighting_section)
        right_side.addWidget(create_divider())
        right_side.addWidget(hueshift_section)
        right_side.addWidget(self.grid_section)
        right_side.addWidget(self.health_visual)
        self.right_container = QWidget()
        self.right_container.setLayout(right_side)
        self._right_sections = [
            lighting_section,
            hueshift_section,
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
                self._applying = False
                self._pending = False
                self._timer = QTimer(self)
                self._timer.setSingleShot(True)
                self._timer.setInterval(0)
                self._timer.timeout.connect(self._apply_layout)

            def eventFilter(self, obj, event):
                if event.type() == QEvent.Type.Resize and not self._applying:
                    if not self._pending:
                        self._pending = True
                        self._timer.start()
                return False

            def _apply_layout(self):
                self._pending = False
                self._applying = True
                _lt0 = time.perf_counter()
                container_w_at_start = self._container.width()
                try:
                    try:
                        w = container_w_at_start
                        gap = 8
                        right_visible = self._right.isVisible()
                        if right_visible:
                            left_w = int(w * 0.60)
                            right_w = w - left_w - gap
                            _sh0 = time.perf_counter()
                            right_h = self._right.sizeHint().height()
                            _fprof.record_sizehint((time.perf_counter() - _sh0) * 1000)
                            self._right.setGeometry(left_w + gap, 0, right_w, right_h)
                        else:
                            left_w = w
                            right_h = 0
                            self._right.setGeometry(0, 0, 0, 0)
                        _sh1 = time.perf_counter()
                        left_h = self._left.sizeHint().height()
                        _fprof.record_sizehint((time.perf_counter() - _sh1) * 1000)
                        self._left.setGeometry(0, 0, left_w, left_h)
                        self._container.setMinimumHeight(max(left_h, right_h))

                    except RuntimeError:
                        pass
                finally:
                    _anim.record_split_filter((time.perf_counter() - _lt0) * 1000)
                    _fprof.record_split_filter((time.perf_counter() - _lt0) * 1000)
                    self._applying = False
                    if self._container.width() != container_w_at_start:
                        self._pending = True
                        self._timer.start()
                        _anim.record_split_reschedule()

        self._split_filter = _SplitFilter(left_widget, self.right_container, self.split_widget)
        self.split_widget.installEventFilter(self._split_filter)
        self._install_right_height_watchers()
        main_layout.addWidget(self.split_widget)
        main_layout.addWidget(create_divider())
        self.update_color_row()
        # Default the LIGHTING preset to Daylight with its active indicator
        # at launch, unless a different preset is already active.
        self._ensure_launch_light_default()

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

    def _install_right_height_watchers(self):
        try:
            from PyQt6.QtCore import QObject
        except ImportError:
            from PyQt5.QtCore import QObject

        left = self._split_left
        right = self._split_right
        sw = self.split_widget

        class _SectionWatcher(QObject):
            def __init__(self):
                super().__init__()
                self._pending = False
                self._debounce_timer = QTimer(self)
                self._debounce_timer.setSingleShot(True)
                self._debounce_timer.setInterval(0)
                self._debounce_timer.timeout.connect(self._apply_height)

            def eventFilter(self, obj, event):
                if event.type() in (QEvent.Type.Show, QEvent.Type.Hide):
                    if not self._pending:
                        self._pending = True
                        self._debounce_timer.start()
                return False

            def _apply_height(self):
                self._pending = False
                _ht0 = time.perf_counter()
                try:
                    left_h = left.sizeHint().height()
                    right_h = right.sizeHint().height()
                    h = max(left_h, right_h)
                    sw.setMinimumHeight(h)
                    sw.setMaximumHeight(h)

                except RuntimeError:
                    pass
                _anim.record_section_watcher((time.perf_counter() - _ht0) * 1000)
                _fprof.record_section_watcher((time.perf_counter() - _ht0) * 1000)

        for sec in self._right_sections:
            w = _SectionWatcher()
            sec.content_area.installEventFilter(w)
            sec._section_watcher = w

    def _recompute_clusters(self):
        """Recompute color clusters without the (hidden) hue-journey UI.
        Keeps the cluster indicator dots on LOCAL PALETTE chips live."""
        try:
            self._clusters = cluster_colors(self.app.local_colors) if self.app.local_colors else []
        except Exception:
            self._clusters = []

    def _set_fg_from_qcolor(self, qc):
        """Set Krita foreground color from a QColor."""
        try:
            managed = q_to_managed_color(self.app.canvas, qc)
            self.app.try_set_foreground_color(managed)
            self._last_fg_rgb = (qc.redF(), qc.greenF(), qc.blueF())
            self._show_status(f"✓ {_qcolor_to_hex(qc)}", level="success")
        except Exception:
            pass
        # Render via the debounce, never synchronously inside the click
        # handler — a sync render mid-gesture re-arms Qt's phantom click
        # routing (the feedback loop). Same rule as _set_fg.
        if not self.color_lock:
            self._force_next_color_update = True
            self._debounce_update_colors()
        # Smart auto-mix: immediately update base color from picked chip
        self._notify_auto_mix_pick(qc.red(), qc.green(), qc.blue())


    def slot_set_key_light(self):
        try:
            new_color = self.app.try_update_main_light()
            self.main_light_color_btn.color = get_managed_color_comps(new_color)
            self.update_color_row(force=True)
            self._show_status("✓ Key light updated", level="success")
        except Exception:
            pass

    @pyqtSlot()
    def slot_set_ambient_light(self):
        try:
            new_color = self.app.try_update_ambient_light()
            self.ambient_light_color_btn.color = get_managed_color_comps(new_color)
            self.update_color_row(force=True)
            self._show_status("✓ Ambient light updated", level="success")
        except Exception:
            pass

    @pyqtSlot()
    def slot_lock_color(self):
        self.color_lock = not self.color_lock
        self.color_lock_btn.blockSignals(True)
        self.color_lock_btn.setChecked(self.color_lock)
        self.color_lock_btn.blockSignals(False)
        status = "locked" if self.color_lock else "unlocked"
        self._show_status(f"Swatches {status}", level="info")

    def _on_lock_toggled(self, checked):
        self.color_lock = checked
        status = "locked" if self.color_lock else "unlocked"
        self._show_status(f"Swatches {status}", level="info")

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
        self._force_next_color_update = True
        self._debounce_update_colors()
        self._debounce_save_settings()

    @pyqtSlot(float)
    def slot_amb_intensity_changed(self, value):
        self.app.ambient_light.intensity = value / 100.0
        # ⚡ DEBOUNCE: Queue update instead of blocking
        self._force_next_color_update = True
        self._debounce_update_colors()
        self._debounce_save_settings()

    @pyqtSlot(float)
    def slot_bounce_intensity_changed(self, value):
        self.app.bounce_intensity = value / 100.0
        # ⚡ DEBOUNCE: Queue update instead of blocking
        self._debounce_update_colors()
        self._debounce_save_settings()

    @pyqtSlot()
    def slot_set_ground_light(self):
        try:
            new_color = self.app.try_update_ground_light()
            self.ground_color_btn.color = get_managed_color_comps(new_color)
            self.update_color_row(force=True)
            self._show_status("✓ Ground/Bounce color updated", level="success")
        except Exception:
            pass

    def _apply_key_rgb(self, r, g, b):
        try:
            if self.app.canvas is not None:
                self.app.main_light.color = q_to_managed_color(
                    self.app.canvas, QColor.fromRgbF(r, g, b))
            self.main_light_color_btn.color = [r, g, b, 1.0]
            self._force_next_color_update = True
            self._debounce_update_colors()
            self._debounce_save_settings()
        except Exception:
            pass

    def _update_temp_qualifier(self):
        """Label on the Temp slider describing the current blackbody feel."""
        try:
            k = self.light_temp_slider.value()
            if k < 3000:
                txt, col = "Warm", "#DBBC7F"
            elif k < 4500:
                txt, col = "Neutral-Warm", "#9DA9A0"
            elif k < 6000:
                txt, col = "Neutral", "#A7C080"
            elif k < 7500:
                txt, col = "Neutral-Cool", "#9DA9A0"
            else:
                txt, col = "Cool", "#7FBBB3"
            self._temp_qualifier_label.setText(txt)
            self._temp_qualifier_label.setStyleSheet(
                f"font-size: 9px; color: {col}; background: transparent;")
        except Exception:
            pass

    @pyqtSlot(float)
    def slot_light_temp_changed(self, value):
        self.app.light_temp_k = value
        r, g, b = kelvin_to_rgb(self.app.light_temp_k, self.app.light_tint)
        self._apply_key_rgb(r, g, b)
        self._update_temp_qualifier()
        # Refresh shading ramp with temperature bias
        self._refresh_shading_ramp(force=True)
        self._emit_lighting_changed()

    @pyqtSlot(bool)
    def slot_physical_ldt_toggled(self, checked):
        """Toggle physical LDT cube mode."""
        self.physical_ldt_btn.setText("ON" if checked else "OFF")
        if hasattr(self, 'cube_widget') and self.cube_widget:
            self.cube_widget.physical_mode = checked
            if checked:
                # Initialize with current lighting state
                lighting = self.current_lighting()
                # Get base color from active local
                base_rgb = self.app.active_local_srgb[:3] if self.app.active_local_srgb else (0.5, 0.5, 0.5)
                self.cube_widget.set_physical(base_rgb, lighting)
        print(f"[ldt] Physical LDT mode: {'ON' if checked else 'OFF'}")

    @pyqtSlot(float)
    def slot_light_tint_changed(self, value):
        self.app.light_tint = value / 100.0
        r, g, b = kelvin_to_rgb(self.app.light_temp_k, self.app.light_tint)
        self._apply_key_rgb(r, g, b)
        self._emit_lighting_changed()

    @pyqtSlot(float)
    def slot_exposure_changed(self, value):
        self.app.exposure_ev = value
        self._force_next_color_update = True
        self._debounce_update_colors()
        self._debounce_save_settings()
        self._emit_lighting_changed()

    def slot_atmospheric_changed(self, value):
        self.app.atmospheric_depth = value / 100.0
        self._force_next_color_update = True
        self._debounce_update_colors()
        self._debounce_save_settings()
        self._update_depth_falloff_bar()
        print(f"[XEN-HUE] depth={self.app.atmospheric_depth:.3f}")
        self._emit_lighting_changed()

    def _update_depth_falloff_bar(self):
        d = getattr(self.app, 'atmospheric_depth', 0.0)
        if d < 0.01:
            self.depth_falloff_container.setVisible(False)
            return
        self.depth_falloff_container.setVisible(True)
        # Warning colors and zones
        if d <= 0.4:
            color = "#6A6A6A"  # gray = safe for characters
            zone = "Mid"
        elif d <= 0.7:
            color = "#FFAA33"  # orange = far BG
            zone = "Far BG"
        else:
            color = "#FF6644"  # red = horizon/sky
            zone = "Horizon"
        self.depth_falloff_label.setStyleSheet(f"font-size: 8px; color: {color};")
        r1_haze = min(d, 0.85)
        r12_haze = min(d * 0.5, 0.425)
        self.depth_falloff_label.setText(
            f"Depth {int(d*100)}% ({zone}) → R1 {int(r1_haze*100)}% haze, R12 {int(r12_haze*100)}% haze"
        )
        alpha_left = int(150 * min(d, 0.85))
        alpha_right = int(20 * min(d, 0.85))
        self.depth_falloff_bar.setStyleSheet(
            f"background: qlineargradient(x1:0,y1:0,x2:1,y2:0, "
            f"stop:0 rgba(120,170,255,{alpha_left}), stop:1 rgba(120,170,255,{alpha_right})); "
            f"border-radius: 2px;"
        )

    @pyqtSlot(float)
    def slot_ior_changed(self, value):
        self.app.ior = value
        self._force_next_color_update = True
        self._debounce_update_colors()
        self._debounce_save_settings()

    def slot_tonemap_changed(self, mode):
        self.app.tonemap_mode = mode
        for key, b in self._tonemap_btns.items():
            b.setChecked(key == mode)
        self._force_next_color_update = True
        self._debounce_update_colors()
        self._debounce_save_settings()

    def nudge_active_local_value(self, delta):
        """K/L hook — shift the active local color's HSV value by delta.

        Also keeps the brush FG and the auto-mix base in sync so the nudged
        base is what gets painted/mixed and sync() won't clear the active
        local. Returns True if a nudge was actually applied.
        """
        try:
            idx = self.app.active_local_idx
            if idx < 0:
                return False
            mc = self.app.active_local_color
            if mc is None:
                return False
            r, g, b, a = get_managed_color_comps(mc)
            _, _, v = to_hsv((r, g, b))
            new_v = max(0.0, min(1.0, v + delta))
            nr, ng, nb = value_shift((r, g, b), new_v)
            if (nr, ng, nb) == (r, g, b):
                return False
            set_managed_color_comps(mc, [nr, ng, nb, a])
            slot = self.app.local_colors[idx]
            if slot._raw_rgba is not None:
                slot._raw_rgba = (nr, ng, nb, a)
            try:
                self.app.try_set_foreground_color(mc)
            except Exception:
                pass
            comps = get_managed_color_comps(mc)
            self.app.last_sample_rgb = tuple(comps[:3])
            eng = getattr(self, 'auto_mix_engine', None)
            if eng is not None and getattr(eng, '_base_color_rgb', None) is not None:
                eng._base_color_rgb = (
                    max(0, min(255, int(nr * 255))),
                    max(0, min(255, int(ng * 255))),
                    max(0, min(255, int(nb * 255))),
                )
            self.update_color_row(force=True)
            self._rebuild_locals_row()
            self.app.save_local_colors()
            self._debounce_save_settings()
            self._show_status(
                "Value " + ("lighter" if delta > 0 else "darker")
                + f" · {int(round(new_v * 100))}%",
                level="info",
            )
            return True
        except Exception:
            return False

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
        self._show_status(f"✓ {name} applied", level="success")
        self._recompute_clusters()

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
        self._recompute_clusters()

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
        # Always refresh physical range regardless of color_lock
        self._refresh_physical_range_ao()
        # Keep the Shading Ramp (R1-R12) in lock-step with AO: it shares the same
        # light_radiance ground truth, so AO must re-render the ramp too. Bypass
        # color_lock to match the physical-range refresh above.
        self._refresh_shading_ramp(force=True)

    def _slot_kl_ao_toggled(self, checked):
        self.app.kl_mode = "ao" if checked else "local"
        self.app.mark_dirty()
        self._debounce_save_settings()
        # Start/stop the foreground-color monitor that lets K/L→AO undo Krita's
        # native brush-darken. Only meaningful while the binding is on.
        try:
            xh = getattr(self.app, "docker", None)
            if xh is not None and getattr(xh, "_kl_set_fg_monitor", None) is not None:
                xh._kl_set_fg_monitor(checked)
        except Exception:
            pass

    def nudge_ao(self, step):
        """Adjust AO by `step` slider units (e.g. ±10) — K/L binding target.

        Moves the AO slider and re-renders the physical range + Shading Ramp,
        bypassing color_lock (consistent with slot_ao_changed).
        """
        try:
            cur = int(self.app.ao_factor * 100)
            new = max(0, min(100, cur + step))
            if new == cur:
                return
            if self.ao_slider is not None:
                self.ao_slider.blockSignals(True)
                self.ao_slider.setValue(new)
                self.ao_slider.blockSignals(False)
            self.slot_ao_changed(new)
        except Exception:
            pass

    @pyqtSlot(float)
    def slot_hueshift_amt_changed(self, value):
        self.app.hue_shift_amount = value / 100.0
        self.app.mark_dirty()
        self.material_cycler.set_dirty(True)
        self._debounce_update_colors()
        self._debounce_save_settings()
        self._refresh_shading_ramp(force=True)

    @pyqtSlot(float)
    def slot_hueshift_warm_changed(self, value):
        self.app.hue_shift_warmth = value / 100.0
        self.app.mark_dirty()
        self.material_cycler.set_dirty(True)
        self._debounce_update_colors()
        self._debounce_save_settings()
        self._refresh_shading_ramp(force=True)

    @pyqtSlot(int)
    def _set_grid_mode(self, mode):
        """Set the hue shift grid mode: 0=auto, 1=☀️, 2=●, 3=🌙"""
        self.app.hue_shift_grid_mode = mode
        self._debounce_save_settings()
        self._refresh_shading_ramp(force=True)
        # Update button checked states
        for i, btn in enumerate(getattr(self, '_grid_mode_btns', [])):
            btn.blockSignals(True)
            btn.setChecked(i == mode - 1)  # buttons 0,1,2 correspond to modes 1,2,3
            btn.blockSignals(False)

    def _refresh_grid_mode_buttons(self):
        """Refresh the checked state of grid mode buttons based on current mode."""
        mode = self.app.hue_shift_grid_mode
        for i, btn in enumerate(getattr(self, '_grid_mode_btns', [])):
            btn.blockSignals(True)
            btn.setChecked(i == mode - 1)
            btn.blockSignals(False)

    @pyqtSlot()
    def slot_reset_defaults(self):
        self.apply_preset((1.000, 0.953, 0.881), 0.70, (0.723, 0.864, 1.0), 0.20)
        self.bounce_intensity_slider.setValue(20)
        self.app.exposure_ev = 2.32
        self.exposure_slider.setValue(2.32)
        self.app.ior = 1.5
        self.ior_slider.setValue(1.5)
        self.app.tonemap_mode = "reinhard"
        self.slot_tonemap_changed("reinhard")
        self.app.light_temp_k = 5500.0
        self.app.light_tint = 0.0
        self.light_temp_slider.setValue(5500.0)
        self.light_tint_slider.setValue(0)
        self._update_temp_qualifier()
        if self.app.canvas is not None:
            self.app.ground_color = q_to_managed_color(
                self.app.canvas, QColor.fromRgb(255, 235, 210))
        self.ground_color_btn.color = [1.0, 0.92, 0.82, 1.0]
        self.app.active_category = "metals"
        self.app.active_material_index = 0
        self.category_btn.set_category("metals")
        cat_materials = get_category_materials("metals")
        self.material_cycler.set_category("metals", cat_materials, 0)
        self._apply_material_preset("gold")
        self.material_cycler.set_dirty(False)
        self._show_status("✓ Reset to defaults", level="success")
        self._recompute_clusters()

    @pyqtSlot()
    def slot_reset_material_defaults(self):
        # Reset material properties to defaults
        self.app.surface_roughness = 0.5
        self.roughness_slider.setValue(50)
        self.app.metallic = 0.0
        self.metallic_slider.setValue(0)
        self.app.subsurface_scattering = 0.0
        self.sss_slider.setValue(0)
        self.app.ao_factor = 1.0
        self.ao_slider.setValue(100)
        self.app.ior = 1.5
        self.ior_slider.setValue(1.5)
        self.app.hue_shift_amount = 0.35
        self.app.hue_shift_warmth = -0.2
        self.app.shadow_chroma_compression = 1.0
        self.app.highlight_expansion = 1.0
        # Reset KL mode
        self.app.kl_mode = "local"
        self._kl_ao_btn.setChecked(False)
        # Reset material cycler
        self.app.active_category = "metals"
        self.app.active_material_index = 0
        self.category_btn.set_category("metals")
        cat_materials = get_category_materials("metals")
        self.material_cycler.set_category("metals", cat_materials, 0)
        self.material_cycler.set_dirty(False)
        self._show_status("✓ Material properties reset", level="success")
        self._recompute_clusters()

    @pyqtSlot()
    def slot_reset_hueshift_defaults(self):
        # Reset hue shift properties to defaults
        self.app.hue_shift_amount = 0.35
        self.hueshift_amt_slider.setValue(35)
        self.app.hue_shift_warmth = -0.2
        self.hueshift_warm_slider.setValue(-20)
        self._show_status("✓ Hue shift reset", level="success")
        self._recompute_clusters()

    @pyqtSlot()
    def slot_reset_locals_defaults(self):
        # Clear all local colors
        self.app.local_colors.clear()
        self.app.clear_active_local()
        self.app.color_to_match = None
        self._refresh_local_chips()
        self._show_status("✓ Local palette cleared", level="success")
        self._recompute_clusters()

    @pyqtSlot()
    def slot_reset_swatches_defaults(self):
        # Reset color swatches to defaults
        self.app.value_range_mode = "off"
        self._vr_off_btn.setChecked(True)
        self._vr_auto_btn.setChecked(False)
        self._set_value_range_mode("off")
        # Reset value scale
        for i in range(7):
            val = 0.1 * i
            self.vrange_btns[i].color = [val, val, val, 1.0]
        self._show_status("✓ Swatches reset", level="success")
        self._recompute_clusters()

    @pyqtSlot()
    def slot_reset_grid_defaults(self):
        # Reset hue shift grid to defaults
        self.app.hue_shift_grid_mode = 0  # auto
        self.app.hue_shift_amount = 0.35
        self.app.hue_shift_warmth = -0.2
        # Update grid mode buttons
        self._refresh_grid_mode_buttons()
        self._show_status("✓ Hue shift grid reset", level="success")
        self._recompute_clusters()

    @pyqtSlot()
    def slot_reset_wheel_defaults(self):
        # Reset color wheel to defaults
        self._on_harmony_mode_changed('comp')
        self._harmony_angle_slider.setValue(30)
        self._harmony_angle_lbl.setText("30°")
        self._show_status("✓ Color wheel reset", level="success")

    @pyqtSlot()
    def slot_reset_atlas_defaults(self):
        # Reset color atlas
        self._color_atlas.reset()
        self._show_status("✓ Color atlas reset", level="success")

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
            force = self._force_next_color_update
            self._force_next_color_update = False
            self.update_color_row(force=force)
        except Exception:
            pass

    def _on_shading_ramp_click(self, btn):
        """Apply a ramp swatch as the foreground color."""
        try:
            r, g, b, _ = btn.color.getRgbF()
        except Exception:
            return
        if self.app.canvas is not None:
            mc = q_to_managed_color(self.app.canvas, QColor.fromRgbF(r, g, b))
            self.app.try_set_foreground_color(mc)

    def current_lighting(self):
        """Lighting snapshot for the LDT cube: live app lighting + the ramp's RIM / P3 buttons,
        so the cube renders exactly what the Shading Ramp renders."""
        from .compute.ldt_physical import lighting_from_app
        rim_btn = getattr(self, "_ramp_rim_btn", None)
        p3_btn = getattr(self, "_ramp_p3_btn", None)
        return lighting_from_app(
            self.app,
            rim=RAMP_RIM_STRENGTH if rim_btn is not None and rim_btn.isChecked() else 0.0,
            to_p3=bool(p3_btn is not None and p3_btn.isChecked()),
        )

    def _refresh_shading_ramp(self, force=False):
        """Rebuild the shading ramp swatches from the current light + material.

        Honors color_lock: a non-forced refresh is skipped while swatches are
        locked (same loop-killing behavior as the 4-color mix), so the ramp does
        not feed back while the foreground color is changing. Forced refreshes
        (lighting changes, explicit P3/RIM toggles) always run.
        """
        if not getattr(self, "_has_shading_ramp", False):
            return
        if not force and getattr(self, "color_lock", False):
            return
        try:
            from .compute.shading_ramp import build_render_ramp

            def _srgb(mc):
                r, g, b, _ = get_managed_color_comps(mc)
                return (r, g, b)

            to_p3 = self._ramp_p3_btn.isChecked()
            rim = RAMP_RIM_STRENGTH if self._ramp_rim_btn.isChecked() else 0.0
            try:
                anchor = tuple(self.app.active_local_srgb[:3])
            except Exception:
                anchor = (0.5, 0.5, 0.5)
            ramp = build_render_ramp(
                anchor,
                key_rgb=_srgb(self.app.main_light.color),
                key_i=self.app.main_light.intensity,
                amb_rgb=_srgb(self.app.ambient_light.color),
                amb_i=self.app.ambient_light.intensity,
                ground_rgb=_srgb(self.app.ground_color),
                bounce_intensity=self.app.bounce_intensity,
                exposure_ev=self.app.exposure_ev,
                ior=self.app.ior,
                tonemap_mode=self.app.tonemap_mode,
                roughness=self.app.surface_roughness,
                metallic=self.app.metallic,
                subsurface=self.app.subsurface_scattering,
                ao_factor=self.app.ao_factor,
                atmospheric_depth=self.app.atmospheric_depth,
                rim_strength=rim,
                steps=self._shading_ramp_steps,
                to_p3=to_p3,
                temp_k=self.app.light_temp_k,
                hue_shift_amount=self.app.hue_shift_amount,
                hue_shift_grid_mode=self.app.hue_shift_grid_mode,
            )
            for i, (r, g, b) in enumerate(ramp):
                if i < len(self.shading_ramp_btns):
                    self.shading_ramp_btns[i].color = [r, g, b, 1.0]
            self._emit_lighting_changed()
            self._update_depth_falloff_bar()
        except Exception as _e:
            debug_log("shading_ramp", "refresh failed:", repr(_e))

    def _emit_lighting_changed(self):
        """Emit current lighting state for connected widgets (LDT Cube, etc.)."""
        try:
            state = {
                'temp_k': self.app.light_temp_k,
                'tint': self.app.light_tint,
                'exposure_ev': self.app.exposure_ev,
                'ambient_intensity': self.app.ambient_light.intensity,
                'key_intensity': self.app.main_light.intensity,
                'bounce_intensity': self.app.bounce_intensity,
                'depth': self.app.atmospheric_depth,
                'ambient_color': self._managed_to_qcolor(self.app.ambient_light.color),
                'bounce_color': self._managed_to_qcolor(self.app.ground_color),
                'key_color': self._managed_to_qcolor(self.app.main_light.color),
            }
            self.lightingChanged.emit(state)
        except Exception:
            pass

    def _managed_to_qcolor(self, mc):
        r, g, b, _ = get_managed_color_comps(mc)
        return QColor.fromRgbF(r, g, b)

    def _update_depth_falloff_bar(self):
        try:
            d = getattr(self.app, 'atmospheric_depth', 0.0)
            if d < 0.01:
                self.depth_falloff_container.setVisible(False)
                return
            self.depth_falloff_container.setVisible(True)
            if d <= 0.4:
                color = "#6A6A6A"
                zone = "Mid"
            elif d <= 0.7:
                color = "#FFAA33"
                zone = "Far BG"
            else:
                color = "#FF6644"
                zone = "Horizon"
            self.depth_falloff_label.setStyleSheet(f"font-size: 8px; color: {color};")
            r1_haze = min(d, 0.85)
            r12_haze = min(d * 0.5, 0.425)
            self.depth_falloff_label.setText(
                f"Depth {int(d*100)}% ({zone}) → R1 {int(r1_haze*100)}% haze, R12 {int(r12_haze*100)}% haze"
            )
            alpha_left = int(150 * min(d, 0.85))
        except Exception as _e:
            debug_log("shading_ramp", "refresh failed:", repr(_e))

    def _debounce_save_settings_callback(self):
        """Called when save timer fires (500ms after last change)."""
        try:
            self.app.save_settings()
        except Exception:
            pass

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
        QTimer.singleShot(400, lambda: self.main_light_color_btn.clear_border())
        # Lighting changes bypass color_lock (lock only freezes swatches on
        # foreground picks, not on light adjustments) — same as AO bypass.
        self.update_color_row(force=True)
        self.app.save_settings()

    def _apply_light_preset(self, btn, key_rgb, key_i, amb_rgb, amb_i, name="", temp_k=None, tint=None):
        self.apply_preset(key_rgb, key_i, amb_rgb, amb_i)
        if temp_k is not None:
            self.app.light_temp_k = float(temp_k)
            self.light_temp_slider.blockSignals(True)
            self.light_temp_slider.setValue(float(temp_k))
            self.light_temp_slider.blockSignals(False)
            self._update_temp_qualifier()
        if tint is not None:
            self.app.light_tint = float(tint)
            self.light_tint_slider.blockSignals(True)
            self.light_tint_slider.setValue(int(tint * 100))
            self.light_tint_slider.blockSignals(False)
        self._show_status(f"{name} preset applied", level="success")

    def _on_light_preset_toggled(self, btn, checked):
        if checked:
            for other in self._light_preset_btns:
                if other != btn:
                    other.setChecked(False)

    def _sync_light_preset_selection(self):
        """Check the preset button matching the current lighting. Returns True
        when a preset was matched (button checked), False otherwise."""
        try:
            kr, kg, kb, _ = get_managed_color_comps(self.app.main_light.color)
            ar, ag, ab, _ = get_managed_color_comps(self.app.ambient_light.color)
            ki = self.app.main_light.intensity
            ai = self.app.ambient_light.intensity
            for i, (_, krp, kip, arp, aip, _, _, _, _) in enumerate(LIGHT_PRESETS):
                cmatch = all(abs(a - b) < 0.02 for a, b in zip((kr, kg, kb), krp)) \
                     and all(abs(a - b) < 0.02 for a, b in zip((ar, ag, ab), arp))
                imatch = abs(ki - kip) < 0.05 and abs(ai - aip) < 0.05
                if cmatch and imatch:
                    self._light_preset_btns[i].setChecked(True)
                    return True
        except Exception:
            pass
        return False

    def _ensure_launch_light_default(self):
        """At Krita launch the LIGHTING default is the Daylight preset with its
        active indicator shown. If the loaded state already matches a preset,
        that one is kept (persistence respected); otherwise the lighting is
        defaulted to Daylight so the launch state is never left unmarked."""
        try:
            if self._sync_light_preset_selection():
                return
            idx = next((i for i, p in enumerate(LIGHT_PRESETS) if p[5] == "Daylight"), 0)
            icon_name, key_rgb, key_i, amb_rgb, amb_i, name, tag, temp_k, tint = LIGHT_PRESETS[idx]
            btn = self._light_preset_btns[idx] if idx < len(self._light_preset_btns) else None
            if btn is None:
                return
            btn.setChecked(True)
            self._apply_light_preset(btn, key_rgb, key_i, amb_rgb, amb_i, name, temp_k, tint)
        except Exception:
            pass

    @pyqtSlot()
    def slot_clear_all_locals(self):
        if not self.app.local_colors:
            self._show_status("○ No local colors to clear", level="warning")
            return
        reply = QMessageBox.question(self, "Clear All Locals", "Remove all local colors?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            self.app.clear_all_local_colors()
            self.app.save_local_colors()
            self._rebuild_locals_row()
            self._update_binding_status()
            self.update_color_row()
            self._recompute_clusters()
            self._show_status("✓ All local colors cleared", level="success")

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
            if row_layout is not None and row_layout.layout() is not None:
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
            self._show_status("Max 24 local colors", level="warning")
            return
        try:
            color = self.app.intent_color()
            new_idx = self.app.add_local_color(color, binding=None)
            self._rebuild_locals_row()
            self.update_color_row()
            if self._check_duplicate_slot(new_idx):
                self._flash_duplicate_border(new_idx)
            self._flash_bind_button()
            self._show_status("✓ Local color pinned", level="success")
            self._recompute_clusters()
            self._rebuild_palette_bar(None)
        except Exception as e:
            self._show_status(f"Failed to pin: {str(e)[:40]}", 3000, "error")

    def slot_remove_local_color(self, idx):
        self.app.remove_local_color(idx)
        self._rebuild_locals_row()
        self.update_color_row()
        self._update_binding_status()
        self._recompute_clusters()
        self._show_status("✓ Local color removed", level="success")


    @pyqtSlot(int)
    def slot_select_local_color(self, idx):
        """Select local color and restore binding if attached."""
        _t_slot = time.perf_counter()
        binding_restored = self.app.set_active_local(idx)

        _t0 = time.perf_counter()
        try:
            slot = self.app.local_colors[idx]
            if slot._raw_rgba is not None:
                qc = QColor.fromRgbF(*slot._raw_rgba)
                if self.app.canvas:
                    from .core.utils import q_to_managed_color
                    managed = q_to_managed_color(self.app.canvas, qc)
                    slot.color = managed
                    self.app.try_set_foreground_color(managed)
                comps = get_managed_color_comps(slot.color)
                self.app.last_sample_rgb = tuple(comps[:3])
                self._notify_auto_mix_pick(qc.red(), qc.green(), qc.blue())
                debug_log(
                    "[CHIP CLICK]", idx, "raw_qc=", qc.name(),
                    "managed_comps=", tuple(round(x, 4) for x in comps[:3]),
                    "oklch=", slot.oklch is not None,
                )
            elif slot.color is not None:
                self.app.try_set_foreground_color(slot.color)
                comps = get_managed_color_comps(slot.color)
                self.app.last_sample_rgb = tuple(comps[:3])
                from .core.utils import managed_to_q_color
                qc = managed_to_q_color(self.app.canvas, slot.color)
                self._notify_auto_mix_pick(qc.red(), qc.green(), qc.blue())
        except Exception:
            pass

        _t0 = time.perf_counter()
        self._refresh_chip_borders()
        if binding_restored:
            _t0 = time.perf_counter()
            self._sync_ui_from_app()
        _t0 = time.perf_counter()
        self._refresh_pbr_preset_indicators()
        _t0 = time.perf_counter()
        # Render via the debounce (33ms), never synchronously inside the mouse
        # release handler. A sync render during the still-settling gesture is
        # what re-arms Qt's phantom click routing (the feedback loop). Canvas
        # picking goes through the same debounced path and never loops.
        self._force_next_color_update = True
        self._debounce_update_colors()
        _t0 = time.perf_counter()
        self._update_binding_status()
        if not binding_restored:
            _t0 = time.perf_counter()
            self._recompute_clusters()
        _P.a("slot_select_local_color", _t_slot)

        if binding_restored:
            self._show_status("✓ Material binding restored", level="success")

    def _capture_material_profile(self):
        return MaterialProfile(
            roughness=self.app.surface_roughness,
            metallic=self.app.metallic,
            subsurface_scattering=self.app.subsurface_scattering,
            ao_factor=self.app.ao_factor,
            hue_shift_amount=self.app.hue_shift_amount,
            hue_shift_warmth=self.app.hue_shift_warmth,
            shadow_chroma_compression=self.app.shadow_chroma_compression,
            highlight_expansion=self.app.highlight_expansion,
        )

    @pyqtSlot()
    def slot_bind_capture(self):
        self._cancel_bind_flash()
        try:
            binding = self._capture_material_profile()
            self.app.bind_active_local(binding)
            self.app.save_local_colors()
            self._update_binding_status()
            self._show_status("✓ Material binding captured", level="success")
        except ValueError:
            self._show_status("No active local selected", level="warning")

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
            self._show_status("✓ Binding cleared", level="success")
        except ValueError:
            self._show_status("No active local selected", level="warning")

    def _bind_to_local(self, idx):
        try:
            binding = self._capture_material_profile()
            self.app.set_active_local(idx)
            self.app.bind_active_local(binding)
            self.app.save_local_colors()
            self._update_chip_badge(idx)
            self._update_binding_status()
            self._show_status("✓ Material binding captured", level="success")
        except Exception as e:
            self._show_status(f"Error: {str(e)}", level="error")

    def _clear_binding_from_local(self, idx):
        try:
            reply = QMessageBox.question(self, "Clear Binding", "Are you sure?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if reply == QMessageBox.StandardButton.Yes:
                self.app.set_active_local(idx)
                self.app.unbind_active_local()
                self.app.save_local_colors()
                self._update_chip_badge(idx)
                self._update_binding_status()
                self._show_status("✓ Binding cleared", level="success")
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
        self._recompute_clusters()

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
                    background: #3D484D;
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
        _t0 = time.perf_counter()
        active_idx = self.app.active_local_idx
        if active_idx == self._prev_active_local_idx:
            _P.a("_refresh_chip_borders", _t0)
            return
        self._prev_active_local_idx = active_idx
        chip_index = 0
        _n_updated = 0
        for row_idx in range(self.locals_chips_main_layout.count()):
            row_layout = self.locals_chips_main_layout.itemAt(row_idx)
            if row_layout is not None and row_layout.layout() is not None:
                for col_idx in range(row_layout.count()):
                    item = row_layout.itemAt(col_idx)
                    if item and item.widget() and isinstance(item.widget(), ColorBtn):
                        chip = item.widget()
                        if chip_index == active_idx:
                            chip.set_border("#D699B6", 2)
                        else:
                            chip.clear_border()
                        chip_index += 1
                        _n_updated += 1
        _P.a("_refresh_chip_borders", _t0)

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
                badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        else:
            if existing_badge is not None:
                existing_badge.deleteLater()

    def _rebuild_locals_row(self):
        """Rebuild local color chip buttons with wrapping."""
        _t_rlr = time.perf_counter()
        self._prev_active_local_idx = -2  # Force border refresh after rebuild
        _n_deleted = 0
        while self.locals_chips_main_layout.count():
            item = self.locals_chips_main_layout.takeAt(0)
            if item:
                sub_layout = item.layout()
                if sub_layout is not None:
                    while sub_layout.count():
                        child = sub_layout.takeAt(0)
                        if child and child.widget():
                            child.widget().deleteLater()
                            _n_deleted += 1
                            _P.w_destroy()
                            _P.w_deletelater()
                    sub_layout.deleteLater()
                elif item.widget():
                    item.widget().deleteLater()

        _t_destroy = time.perf_counter()

        active_idx = self.app.active_local_idx
        CHIPS_PER_ROW = 8
        current_row_layout = None
        _n_created = 0
        managed_colors = [s.color for s in self.app.local_colors]

        for i, slot in enumerate(self.app.local_colors):
            if i % CHIPS_PER_ROW == 0:
                current_row_layout = QHBoxLayout()
                current_row_layout.setSpacing(0)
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
            debug_log(
                "[CHIP]", i, "raw=", slot._raw_rgba is not None,
                "display=", qc.name(), "oklch=", slot.oklch is not None,
            )

            chip = ColorBtn(qc, "", self)
            chip.setFixedSize(22, 22)
            _P.w_create()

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
            _n_created += 1
            _P.w_add()

            if slot.has_binding():
                badge = QLabel("M", chip)
                _P.w_create()
                badge.setStyleSheet("QLabel { color: #E67E80; font-size: 7px; font-weight: bold; background: #4A444E; border-radius: 2px; padding: 1px 2px; }")
                badge.move(11, 11)
                badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

            # Cluster dot indicator
            if hasattr(self, '_clusters') and self._clusters:
                for ci, cluster in enumerate(self._clusters):
                    if i < len(managed_colors) and managed_colors[i] in cluster.colors:
                        try:
                            idx_in_cluster = cluster.colors.index(managed_colors[i])
                        except ValueError:
                            idx_in_cluster = -1
                        if idx_in_cluster >= 0:
                            dot_colors = ["#DBBC7F", "#7FBBB3", "#E67E80", "#859289"]
                            chip._cluster_dot_color = dot_colors[ci % len(dot_colors)]
                        break

        _P.a("_rebuild_locals_row", _t_rlr)
        self._rebuild_palette_bar(None)
        self._refresh_chip_borders()

    def _show_local_context_menu(self, pos, idx):
        """Show context menu for local color chip."""
        try:
            from PyQt6.QtWidgets import QMenu
        except ImportError:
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

        action = menu.exec(pos)

        if action == select_action:
            self.slot_select_local_color(idx)
        elif bind_action is not None and action == bind_action:
            self._bind_to_local(idx)
        elif clear_binding_action is not None and action == clear_binding_action:
            self._clear_binding_from_local(idx)
        elif action == remove_action:
            self.slot_remove_local_color(idx)

    def _should_defer_render(self):
        """True while a mouse button is held down.

        Re-rendering swatches/grid during a live gesture lets Qt re-route the
        still-held press+release to whatever button sits under the cursor,
        synthesizing phantom clicks (the feedback loop). Deferring the render
        until the button is released mirrors what "Lock swatches" did by
        accident, but only for the duration of the gesture.
        """
        try:
            _mods = QApplication.mouseButtons()
        except Exception:
            return False
        return bool(_mods & Qt.MouseButton.LeftButton)

    def update_color_row(self, force=False):
        if not force and self.color_lock:
            return
        # The feedback-loop guard: never render while a mouse button is held.
        # A synchronous re-render mid-gesture re-arms Qt's event routing and
        # the swatch/grid button under the cursor fires a phantom "click".
        # Defer via the debounce timer instead (it reschedules while held).
        if self._should_defer_render():
            self._force_next_color_update = self._force_next_color_update or force
            if not self._update_colors_timer.isActive():
                self._update_colors_timer.start()
            return
        if self._l_slider_dragging:
            return
        _now = time.perf_counter()
        _last = getattr(self, '_last_update_color_row_time', 0.0)
        if _now - _last < 0.016:
            return
        self._last_update_color_row_time = _now

        _t_ucr = _now

        # ── Storm guard: skip when every render input is unchanged since the
        # last render. Prevents the idle 30ms sync pulse from re-rendering the
        # swatches/grid/wheel on every tick (identical-input loop), while still
        # letting genuine state changes through. The signature mirrors the
        # engine's mix cache key plus value_range_mode, so any real change
        # (slider, material, light, vrange toggle, local add/remove, pick)
        # alters it and renders normally. Tolerance = 8-bit quantization.
        if not force:
            _prev_sig = getattr(self, '_last_render_sig', None)
            if _prev_sig is not None:
                try:
                    _b = self.app.active_local_srgb[:3]
                    _ml = get_managed_color_comps(self.app.main_light.color)[:3]
                    _al = get_managed_color_comps(self.app.ambient_light.color)[:3]
                    _gr = get_managed_color_comps(self.app.ground_color)[:3]
                    _sig = (
                        round(_b[0], 5), round(_b[1], 5), round(_b[2], 5),
                        self.app.main_light.intensity,
                        round(_ml[0], 5), round(_ml[1], 5), round(_ml[2], 5),
                        self.app.ambient_light.intensity,
                        round(_al[0], 5), round(_al[1], 5), round(_al[2], 5),
                        round(_gr[0], 5), round(_gr[1], 5), round(_gr[2], 5),
                        self.app.exposure_ev, self.app.ior, self.app.tonemap_mode,
                        self.app.surface_roughness, self.app.metallic,
                        self.app.subsurface_scattering, self.app.ao_factor,
                        self.app.hue_shift_amount, self.app.hue_shift_warmth,
                        self.app.bounce_intensity,
                        self.app.shadow_chroma_compression,
                        self.app.highlight_expansion,
                        self.app.value_range_mode,
                        self.app.atmospheric_depth,
                    )
                    if _sig == _prev_sig:
                        return
                except Exception:
                    pass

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

            # ── Phase 2: Convert once — HSLuv (cached) ──
            _cache = getattr(self, '_hsluv_cache', None)
            _lo_key = (round(lo_r, 5), round(lo_g, 5), round(lo_b, 5))
            _ill_key = (round(ill_r, 5), round(ill_g, 5), round(ill_b, 5))
            _sh_key = (round(sh_r, 5), round(sh_g, 5), round(sh_b, 5))
            if _cache is None:
                _cache = ({}, {}, {})
                self._hsluv_cache = _cache
            lo_hsluv = _cache[0].get(_lo_key) or to_hsluv((lo_r, lo_g, lo_b))
            _cache[0][_lo_key] = lo_hsluv
            if len(_cache[0]) > 128:
                _cache[0].pop(next(iter(_cache[0])))
            ill_hsluv = _cache[1].get(_ill_key) or to_hsluv((ill_r, ill_g, ill_b))
            _cache[1][_ill_key] = ill_hsluv
            if len(_cache[1]) > 128:
                _cache[1].pop(next(iter(_cache[1])))
            sh_hsluv = _cache[2].get(_sh_key) or to_hsluv((sh_r, sh_g, sh_b))
            _cache[2][_sh_key] = sh_hsluv
            if len(_cache[2]) > 128:
                _cache[2].pop(next(iter(_cache[2])))

            # ── Phase 4: Update main swatch buttons ──
            for i, btn in enumerate(self.color_btns):
                r, g, b, a = (lo_comps, ill_comps, sh_comps, bo_comps)[i]
                btn.color = (r, g, b, a)

            ill_v = ill_hsluv[2]
            self.color_btns[1].set_warning(ill_v >= ColorBtn.WARN_THRESHOLD)
            self.color_btns[1].set_warning(ill_v >= ColorBtn.WARN_THRESHOLD)

            _t1 = time.perf_counter()
            self._refresh_chip_borders()
            _t1 = time.perf_counter()
            _swatch_key = (round(lo_r, 4), round(lo_g, 4), round(lo_b, 4),
                           round(ill_r, 4), round(ill_g, 4), round(ill_b, 4),
                           round(sh_r, 4), round(sh_g, 4), round(sh_b, 4),
                           self.app.value_range_mode)
            _prev_swatch = getattr(self, '_prev_swatch_key', None)
            _swatch_changed = (_swatch_key != _prev_swatch)
            self._prev_swatch_key = _swatch_key

            if hasattr(self, "balance_hint"):
                self.balance_hint.refresh(
                    self.app.local_colors,
                    clusters=self._clusters if hasattr(self, '_clusters') else None,
                    active_cluster_idx=self._active_cluster_idx if hasattr(self, '_active_cluster_idx') else -1,
                    on_select=self._on_cluster_legend_clicked if hasattr(self, '_on_cluster_legend_clicked') else None,
                )
            # ── Phase 5: Pass pre-computed values to callees ──
            if _swatch_changed:
                try:
                    _b = self.app.active_local_srgb[:3]
                    _ml = get_managed_color_comps(self.app.main_light.color)[:3]
                    _al = get_managed_color_comps(self.app.ambient_light.color)[:3]
                    _gr = get_managed_color_comps(self.app.ground_color)[:3]
                    self._last_render_sig = (
                        round(_b[0], 5), round(_b[1], 5), round(_b[2], 5),
                        self.app.main_light.intensity,
                        round(_ml[0], 5), round(_ml[1], 5), round(_ml[2], 5),
                        self.app.ambient_light.intensity,
                        round(_al[0], 5), round(_al[1], 5), round(_al[2], 5),
                        round(_gr[0], 5), round(_gr[1], 5), round(_gr[2], 5),
                        self.app.exposure_ev, self.app.ior, self.app.tonemap_mode,
                        self.app.surface_roughness, self.app.metallic,
                        self.app.subsurface_scattering, self.app.ao_factor,
                        self.app.hue_shift_amount, self.app.hue_shift_warmth,
                        self.app.bounce_intensity,
                        self.app.shadow_chroma_compression,
                        self.app.highlight_expansion,
                        self.app.value_range_mode,
                        self.app.atmospheric_depth,
                    )
                except Exception:
                    pass
                debug_log(
                    "[SWATCH RENDER]",
                    "base=", "#{:02X}{:02X}{:02X}".format(
                        int(round(lo_r * 255)), int(round(lo_g * 255)), int(round(lo_b * 255))),
                    "swatches=OK", "vrange=OK", "grid=OK",
                )
                # Open a short click cooldown ONLY for click/FG-initiated renders
                # (force=True): the phantom loop's press lands immediately after
                # such a render while the cursor sits over a button. Idle sync
                # pulse renders (force=False, cursor on canvas) don't set it, so
                # normal button clicks during painting are never blocked.
                if force:
                    set_render_cooldown(1.5)
                _t1 = time.perf_counter()
                self.update_value_range(
                    lo_hsluv=lo_hsluv, ill_hsluv=ill_hsluv, sh_hsluv=sh_hsluv,
                    lo_rgb=(lo_r, lo_g, lo_b), sh_rgb=(sh_r, sh_g, sh_b), ill_rgb=(ill_r, ill_g, ill_b),
                )
                self._update_physical_range(lo_hsluv=lo_hsluv, lo_rgb=(lo_r, lo_g, lo_b))
                _t1 = time.perf_counter()
                self.update_halftone_grid(
                    lo_hsluv=lo_hsluv, sh_hsluv=sh_hsluv, ill_hsluv=ill_hsluv,
                    lo_rgb=(lo_r, lo_g, lo_b), sh_rgb=(sh_r, sh_g, sh_b), ill_rgb=(ill_r, ill_g, ill_b),
                )
                _t1 = time.perf_counter()
                self.update_health_checker(
                    lo_hsluv=lo_hsluv, sh_hsluv=sh_hsluv, ill_hsluv=ill_hsluv,
                    lo_rgb=(lo_r, lo_g, lo_b), sh_rgb=(sh_r, sh_g, sh_b), ill_rgb=(ill_r, ill_g, ill_b),
                )
            # Only update journey strip if no chip is selected
            # This prevents the indicator from being cleared
            _t1 = time.perf_counter()

            # ── Sync color wheel to current foreground ──
            try:
                if (not self._picker_dragging and not self._l_slider_dragging
                        and not self._c_slider_dragging
                        and not self.app.own_fg_window_active):
                    try:
                        _fg = self.app.foregroundColor()
                    except Exception:
                        _fg = self.app.current_color()
                    _r, _g, _b, _a = get_managed_color_comps(_fg)
                    _lfr = self._last_fg_rgb
                    _match_fg = (_lfr is not None and (abs(_r - _lfr[0]) < 0.005 and
                                             abs(_g - _lfr[1]) < 0.005 and
                                             abs(_b - _lfr[2]) < 0.005))
                    if not _match_fg:
                        _ws = self.color_wheel.current_state()
                        try:
                            _wr, _wg, _wb = _oklch_to_rgb_clipped(_ws.L, _ws.C, _ws.H)
                            _close = (abs(_r - _wr) < 0.01 and
                                      abs(_g - _wg) < 0.01 and
                                      abs(_b - _wb) < 0.01)
                        except Exception:
                            _close = False
                        if not _close:
                            self.color_wheel._syncing_from_code = True
                            try:
                                self.color_wheel.set_from_rgb(_r, _g, _b, _a)
                            finally:
                                self.color_wheel._syncing_from_code = False
                            state = self.color_wheel.current_state()
                            _rr, _rg, _rb = _oklch_to_rgb_clipped(state.L, state.C, state.H)
                            self._last_fg_rgb = (_rr, _rg, _rb)
                            self._sync_wheel_inputs(state)
                            self._update_harmony_chips()
                        else:
                            _wr, _wg, _wb = _oklch_to_rgb_clipped(_ws.L, _ws.C, _ws.H)
                            self._last_fg_rgb = (_wr, _wg, _wb)
            except Exception:
                pass

        except Exception as _err:
            import traceback, os
            _log = os.path.expanduser("~/xen_hue_shift_debug.log")
            with open(_log, "a") as _f:
                _f.write(f"[XEN-HUE update_color_row] ERROR: {_err}\n")
                _f.write(traceback.format_exc() + "\n")
        # Keep the Shading Ramp in lock-step with the 4-color mix: any render that
        # updates the local-color chips must also refresh the ramp. This covers the
        # light-color / material pickers that call update_color_row directly and
        # would otherwise bypass the debounced callback's _refresh_shading_ramp().
        self._refresh_shading_ramp(force=force)
        _P.a("update_color_row", _t_ucr)

    def update_health_checker(self, lo_hsluv=None, sh_hsluv=None, ill_hsluv=None,
                              lo_rgb=None, sh_rgb=None, ill_rgb=None):
        try:
            if lo_hsluv is None:
                return
            colors = []
            if lo_rgb:
                colors.append(lo_rgb[:3])
            if ill_rgb:
                colors.append(ill_rgb[:3])
            if sh_rgb:
                colors.append(sh_rgb[:3])
            if hasattr(self, 'health_visual') and self.health_visual is not None:
                self.health_visual.update_colors(colors)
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
            for col in range(7):
                t = (1.0 - math.cos(math.pi * col / 6.0)) / 2.0
                v = sh_v + (il_v - sh_v) * t
                if lo_s < NEUTRAL_CHROMA:
                    r, g, b = value_shift((lo_r, lo_g, lo_b), v)
                else:
                    # Warm light ☀️: shadow=cool(-), highlight=warm(+)
                    shift_amount = 60.0 * (2.0 * t - 1.0)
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
            for col in range(7):
                t = (1.0 - math.cos(math.pi * col / 6.0)) / 2.0
                v = sh_v + (il_v - sh_v) * t
                if lo_s < NEUTRAL_CHROMA:
                    r, g, b = value_shift((lo_r, lo_g, lo_b), v)
                else:
                    # Cool light 🌙: shadow=warm(+), highlight=cool(-)
                    shift_amount = 60.0 * (1.0 - 2.0 * t)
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
            lo_r, lo_g, lo_b = lo_rgb

            if lo_s < NEUTRAL_CHROMA:
                lo_r, lo_g, lo_b = value_shift(
                    saturation_shift((lo_r, lo_g, lo_b), 0.0), lo_v)
                lo_s = 0.0

            auto = self.app.value_range_mode == "auto"

            amount = self.app.hue_shift_amount if auto else 0.0
            warmth = self.app.hue_shift_warmth
            roughness = self.app.surface_roughness
            metallic = self.app.metallic
            sss = self.app.subsurface_scattering
            ao = self.app.ao_factor
            shadow_chroma_comp = self.app.shadow_chroma_compression
            highlight_exp = self.app.highlight_expansion

            kr, kg, kb, _ = get_managed_color_comps(self.app.main_light.color)
            ar, ag, ab, _ = get_managed_color_comps(self.app.ambient_light.color)
            ki = self.app.main_light.intensity
            ai = self.app.ambient_light.intensity
            key_gain = 2.0 ** self.app.exposure_ev
            ior = self.app.ior
            tone_mode = self.app.tonemap_mode
            key_rgb = (kr, kg, kb)
            amb_rgb = (ar, ag, ab)

            # ── Perceptual value ladder ─────────────────────────────────────
            # V1 == shadow chip, V7 == illuminated chip (exact anchors). The
            # middle steps sample the SAME light_radiance curve at uniform
            # OKLCh-lightness intervals, so the ramp reads as an even value
            # scale for composition planning. P-range stays the irradiance
            # sweep; this is the perceptual one.
            sh_rgb3 = sh_rgb if sh_rgb is not None else (lo_r, lo_g, lo_b)
            ill_rgb3 = ill_rgb if ill_rgb is not None else (lo_r, lo_g, lo_b)
            l_sh = _rgb_to_oklch(sh_rgb3[0], sh_rgb3[1], sh_rgb3[2])[0]
            l_lit = _rgb_to_oklch(ill_rgb3[0], ill_rgb3[1], ill_rgb3[2])[0]
            contrast = l_lit - l_sh

            def _sample_kf(target_l):
                lo_, hi_ = 0.0, 1.0
                for _ in range(24):
                    mid = 0.5 * (lo_ + hi_)
                    r_, g_, b_ = light_radiance(
                        (lo_r, lo_g, lo_b), key_rgb, ki, amb_rgb, ai,
                        mid, 1.0, roughness, metallic, ao,
                        key_gain=key_gain, ior=ior, tone_mode=tone_mode,
                    )
                    if _rgb_to_oklch(r_, g_, b_)[0] < target_l:
                        lo_ = mid
                    else:
                        hi_ = mid
                mid = 0.5 * (lo_ + hi_)
                return light_radiance(
                    (lo_r, lo_g, lo_b), key_rgb, ki, amb_rgb, ai,
                    mid, 1.0, roughness, metallic, ao,
                    key_gain=key_gain, ior=ior, tone_mode=tone_mode,
                )

            steps = []
            for i in range(7):
                grad_t = i / 6.0
                if i == 0:
                    r, g, b = sh_rgb3
                elif i == 6:
                    r, g, b = ill_rgb3
                elif contrast > 1e-4:
                    r, g, b = _sample_kf(l_sh + contrast * grad_t)
                else:
                    r, g, b = (lo_r, lo_g, lo_b)

                if i not in (0, 6) and amount > 0.01 and lo_s > NEUTRAL_CHROMA:
                    hue_deg = -amount * warmth * (12.0 * (1.0 - grad_t) - 2.0 * grad_t)
                    hue_deg *= (1.0 - metallic * 0.5)
                    hue_deg += sss * 3.0 * (1.0 - grad_t)
                    r, g, b = hue_shift_uv((r, g, b), hue_deg)

                    chroma_mod = 1.0 + 0.08 * (1.0 - (2.0 * grad_t - 1.0) ** 2) * highlight_exp
                    shadow_compress = 1.0 - 0.05 * (1.0 - grad_t) * (1.0 - roughness * 0.3) * shadow_chroma_comp
                    s_scale = lo_s * chroma_mod * shadow_compress
                    s_scale = max(0.0, min(1.0, s_scale))
                    step_v = max(r, g, b)
                    if 0.3 < step_v < 0.7:
                        s_scale = max(s_scale, lo_s + (1.0 - lo_s) * 0.06)
                    r, g, b = saturation_shift((r, g, b), s_scale)

                steps.append([r, g, b, 1.0])

            for btn, comps in zip(self.vrange_btns, steps):
                cur = btn.color
                if (abs(comps[0] - cur.redF()) > 0.001 or
                        abs(comps[1] - cur.greenF()) > 0.001 or
                        abs(comps[2] - cur.blueF()) > 0.001):
                    btn.color = comps
        except Exception:
            pass

    def _update_physical_range(self, lo_hsluv, lo_rgb):
        try:
            if lo_hsluv is None:
                return
            lo_h, lo_s, lo_v = lo_hsluv
            lo_r, lo_g, lo_b = lo_rgb

            if lo_s < NEUTRAL_CHROMA:
                lo_r, lo_g, lo_b = value_shift(
                    saturation_shift((lo_r, lo_g, lo_b), 0.0), lo_v)
                lo_s = 0.0

            kr, kg, kb, _ = get_managed_color_comps(self.app.main_light.color)
            ar, ag, ab, _ = get_managed_color_comps(self.app.ambient_light.color)
            ki = self.app.main_light.intensity
            ai = self.app.ambient_light.intensity
            roughness = self.app.surface_roughness
            metallic = self.app.metallic
            sss = self.app.subsurface_scattering
            ao = self.app.ao_factor
            atmospheric_depth = self.app.atmospheric_depth
            key_gain = 2.0 ** self.app.exposure_ev
            ior = self.app.ior
            tone_mode = self.app.tonemap_mode
            key_rgb = (kr, kg, kb)
            amb_rgb = (ar, ag, ab)

            # Key irradiance ramp: step 0 == shadow chip, step 5 == illuminated
            # chip, step 6 adds a specular highlight. Ambient is full at all steps.
            step_kf = [0.0, 0.15, 0.30, 0.50, 0.70, 1.0, 1.0]

            steps = []
            for i, kf in enumerate(step_kf):
                spec_extra = 0.6 if i == 6 else 0.0
                r, g, b = light_radiance(
                    (lo_r, lo_g, lo_b), key_rgb, ki, amb_rgb, ai,
                    kf, 1.0, roughness, metallic, ao, spec_extra=spec_extra,
                    key_gain=key_gain, ior=ior, tone_mode=tone_mode,
                )

                if sss > 0.01 and lo_s > NEUTRAL_CHROMA:
                    sss_curve = sss ** 1.2
                    boost = 1.0 + sss_curve * 0.25
                    r = min(1.0, r * boost * (1.0 + sss_curve * 0.15))
                    g = min(1.0, g * boost * (1.0 + sss_curve * 0.05))
                    b = max(0.0, b * boost * (1.0 - sss_curve * 0.10))

                # Apply atmospheric perspective: stronger in shadows (low kf)
                if atmospheric_depth > 0.0:
                    depth_factor = atmospheric_depth * (1.0 - kf * 0.5)
                    r, g, b = atmospheric_perspective((r, g, b), amb_rgb, depth_factor)

                steps.append([r, g, b, 1.0])

            for btn, comps in zip(self.phys_range_btns, steps):
                cur = btn.color
                if (abs(comps[0] - cur.redF()) > 0.001 or
                        abs(comps[1] - cur.greenF()) > 0.001 or
                        abs(comps[2] - cur.blueF()) > 0.001):
                    btn.color = comps
        except Exception:
            pass

    def _refresh_physical_range_ao(self):
        """Refresh physical range + hue shift grid (for AO changes), bypasses color_lock."""
        try:
            self.app._state.clear_color_mix_cache()
            managed_colors = self.app.current_color_mix
            if not managed_colors:
                return
            lo_comps = get_managed_color_comps(managed_colors[0])
            ill_comps = get_managed_color_comps(managed_colors[1])
            sh_comps = get_managed_color_comps(managed_colors[2])
            lo_r, lo_g, lo_b, _ = lo_comps
            ill_r, ill_g, ill_b, _ = ill_comps
            sh_r, sh_g, sh_b, _ = sh_comps
            lo_hsluv = to_hsluv((lo_r, lo_g, lo_b))
            sh_hsluv = to_hsluv((sh_r, sh_g, sh_b))
            ill_hsluv = to_hsluv((ill_r, ill_g, ill_b))
            self._update_physical_range(lo_hsluv=lo_hsluv, lo_rgb=(lo_r, lo_g, lo_b))
            self.update_halftone_grid(
                lo_hsluv=lo_hsluv, sh_hsluv=sh_hsluv, ill_hsluv=ill_hsluv,
                lo_rgb=(lo_r, lo_g, lo_b), sh_rgb=(sh_r, sh_g, sh_b), ill_rgb=(ill_r, ill_g, ill_b),
            )
        except Exception:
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
        for pr_btn in self.phys_range_btns:
            if pr_btn != btn:
                pr_btn.clear_border()
        for vs_btn in self.value_scale_btns:
            if vs_btn != btn:
                vs_btn.clear_border()
        for swatch_btn in self.color_btns:
            if swatch_btn != btn:
                swatch_btn.clear_border()
        btn.set_border("#DBBC7F", 3)
        self.last_selected_btn = btn
        try:
            _r, _g, _b = btn.color.redF(), btn.color.greenF(), btn.color.blueF()
            managed = q_to_managed_color(self.app.canvas, btn.color)
            self.app.try_set_foreground_color(managed)
            comps = get_managed_color_comps(managed)
            self.app.last_sample_rgb = tuple(comps[:3])
            self._last_fg_rgb = (_r, _g, _b)
            self._show_status(f"✓ {_qcolor_to_hex(btn.color)}", level="success")
        except Exception:
            pass
        # Render via the debounce, never synchronously inside the click
        # handler — a sync render mid-gesture re-arms Qt's phantom click
        # routing (the feedback loop). Locked swatches skip renders anyway,
        # so this preserves the lock's loop-killing effect for the unlocked
        # case while still letting swatches update once the gesture settles.
        if not self.color_lock:
            self._force_next_color_update = True
            self._debounce_update_colors()
        # Smart auto-mix: immediately update base color from picked chip
        c = btn.color
        self._notify_auto_mix_pick(c.red(), c.green(), c.blue())

    def _notify_auto_mix_pick(self, r, g, b):
        """Push picked color to auto-mix engine as new base color.

        When value-colorize is enabled, the chip's value is overridden with
        the canvas pixel's tonal value under the cursor (grayscale-first
        workflow) — hue/sat stay from the pick.
        """
        if self.app.value_colorize_enabled:
            colorized = self._apply_value_colorize(r, g, b)
            if colorized is not None:
                r, g, b = colorized
        if hasattr(self, 'auto_mix_engine') and (self.auto_mix_engine.mode != "off" or self.app.value_colorize_enabled):
            self.auto_mix_engine.set_base_color_from_pick(r, g, b)

    def _apply_value_colorize(self, r, g, b):
        """Return (r, g, b) with the canvas pixel's tonal value applied.

        Reads the pixel under the cursor on the active document and runs it
        through value_colorize.colorize. Returns None if no pixel is readable.
        """
        try:
            from .compute.value_colorize import colorize as _colorize
            if self.app.value_colorize_layer_below:
                from .compute.value_colorize import read_canvas_pixel_below as _read_px
            else:
                from .compute.value_colorize import read_canvas_pixel as _read_px
            from .compute.auto_mix import _get_cursor_canvas_pos as _cur_pos
            doc = Krita.instance().activeDocument()
            if doc is None:
                return None
            canvas = self.app.canvas
            if canvas is None:
                return None
            pos = _cur_pos(canvas, doc=doc)
            if pos is None:
                return None
            gray_px = _read_px(doc, pos[0], pos[1])
            if gray_px is None:
                return None
            return _colorize((r, g, b), gray_px)
        except Exception:
            return None

    def _on_picker_pick_started(self):
        self._picker_fg_timer.stop()
        self._pending_picker_color = None
        self._picker_dragging = True

    def _on_swatch_btn_clicked(self, idx: int):
        """Set foreground color to the clicked swatch color."""
        from .core.utils import q_to_managed_color
        try:
            qc = self.color_btns[idx].color
            managed = q_to_managed_color(self.app.canvas, qc)
            self.app.try_set_foreground_color(managed)
            comps = get_managed_color_comps(managed)
            self.app.last_sample_rgb = tuple(comps[:3])
            self._notify_auto_mix_pick(qc.red(), qc.green(), qc.blue())
        except Exception:
            pass

    def _on_picker_color_changed(self, L, C, H_rad, A):
        if self._picker_dragging:
            return
        self._pending_picker_color = (L, C, H_rad, A)
        self._picker_fg_timer.start()
        self._update_harmony_chips()

    def _apply_picker_fg(self):
        L, C, H_rad, A = self._pending_picker_color
        try:
            r, g, b = _oklch_to_rgb_clipped(L, C, H_rad)
            color = q_to_managed_color(self.app.canvas, QColor.fromRgbF(r, g, b))
            self.app.try_set_foreground_color(color)
            self._last_fg_rgb = (r, g, b)
            self._notify_auto_mix_pick(r * 255, g * 255, b * 255)
            self._sync_wheel_inputs(OklchColorState(L, C, H_rad, A))
            hex_color = _qcolor_to_hex(QColor.fromRgbF(r, g, b))
            self._show_status(f"✓ {hex_color}", level="success")
        except Exception as e:
            self._show_status("Color pick failed", 3000, "error")

    def _on_picker_pick_ended(self):
        self._picker_dragging = False
        self._picker_fg_timer.stop()
        self._pending_picker_color = None
        self._update_harmony_chips()
        try:
            state = self.color_wheel.current_state()
            r, g, b = _oklch_to_rgb_clipped(state.L, state.C, state.H)
            color = q_to_managed_color(self.app.canvas, QColor.fromRgbF(r, g, b))
            self.app.try_set_foreground_color(color)
            self._last_fg_rgb = (r, g, b)
            self._notify_auto_mix_pick(r * 255, g * 255, b * 255)
            self._sync_wheel_inputs(state)
            hex_color = _qcolor_to_hex(QColor.fromRgbF(r, g, b))
            self._show_status(f"✓ {hex_color}", level="success")
        except Exception as e:
            pass

    def _on_harmony_mode_changed(self, mode):
        self.color_wheel.harmony_mode = mode
        is_ana = (mode == 'ana')
        self._harmony_angle_slider.setVisible(is_ana)
        self._harmony_angle_lbl.setVisible(is_ana)
        self._update_harmony_chips()
        self.color_wheel.update()

    def _on_harmony_angle_changed(self, value):
        self._harmony_angle_lbl.setText(f"{value}°")
        self.color_wheel.harmony_angle = value
        self._update_harmony_chips()

    def _on_harmony_chip_clicked(self, idx):
        colors = self.color_wheel.harmony_colors()
        if 0 <= idx < len(colors):
            L, C, H, r, g, b = colors[idx]
            try:
                self.color_wheel._syncing_from_code = True
                try:
                    self.color_wheel.set_color(L, C, H, self.color_wheel._state.A)
                finally:
                    self.color_wheel._syncing_from_code = False
                self._sync_wheel_inputs(self.color_wheel.current_state())
                color = q_to_managed_color(self.app.canvas, QColor.fromRgbF(r, g, b))
                self.app.try_set_foreground_color(color)
                self._last_fg_rgb = (r, g, b)
                self._notify_auto_mix_pick(r * 255, g * 255, b * 255)
                self._update_harmony_chips()
                hex_color = _qcolor_to_hex(QColor.fromRgbF(r, g, b))
                self._show_status(f"✓ {hex_color}", level="success")
            except Exception:
                pass

    def _on_atlas_color_selected(self, hex_: str):
        try:
            if self.app.canvas is None:
                self._show_status("Open a document to pick atlas colors", level="warning")
                return
            qc = QColor(hex_)
            managed = q_to_managed_color(self.app.canvas, qc)
            # Update current_color so active_local_color fallback returns it
            self.app.set_current_color(managed)
            self._set_fg_from_qcolor(qc)
            self._recompute_clusters()
            self._show_status(f"Wada Sanzo: {hex_}", level="success")
        except Exception as e:
            self._show_status(f"Wada Sanzo failed: {str(e)[:40]}", 3000, "error")

    def _on_atlas_palette_add(self, pal):
        try:
            for ph, pname in pal:
                if len(self.app.local_colors) >= 24:
                    self._show_status("Max 24 local colors", level="warning")
                    break
                if self.app.canvas is None:
                    self._show_status("Open a document to add atlas colors", level="warning")
                    return
                qc = QColor("#" + ph)
                from .compute.wada_sanzo import get_by_hex
                c = get_by_hex(ph)
                # Preserve the atlas identity: store the canonical sRGB
                # (raw_rgba) + OKLCH so the slot never drifts through Krita's
                # canvas color space (linear profiles would darken/saturate).
                managed = q_to_managed_color(self.app.canvas, qc)
                debug_log(
                    "[ATLAS ADD]", ph, "qc=", qc.name(),
                    "raw=", (round(qc.redF(), 4), round(qc.greenF(), 4), round(qc.blueF(), 4)),
                    "oklch=", tuple(c.oklch) if c is not None else None,
                )
                self.app.add_local_color(
                    managed,
                    oklch=tuple(c.oklch) if c is not None else None,
                    raw_rgba=(qc.redF(), qc.greenF(), qc.blueF(), 1.0),
                )
            self._rebuild_locals_row()
            self._rebuild_palette_bar(pal)
            self.app.save_local_colors()
            self._show_status(f"Added {len(pal)} colors to local palette", level="success")
        except Exception as e:
            self._show_status(f"Failed to add palette: {str(e)[:40]}", 3000, "error")

    def _rebuild_palette_bar(self, pal=None):
        """Rebuild the 60-30-10 proportional bar at the bottom of the LOCAL PALETTE panel."""
        try:
            from PyQt6.QtGui import QColor
        except ImportError:
            from PyQt5.QtGui import QColor

        if pal is None:
            pal = getattr(self, '_last_palette_colors', None)
            if pal is not None:
                # Check if locals match the stored palette
                wada_hexes = {h for h, _ in pal}
                local_hexes = set()
                try:
                    from .core.utils import managed_to_q_color
                    for slot in self.app.local_colors:
                        qc = managed_to_q_color(self.app.canvas, slot.color)
                        local_hexes.add(qc.name().lstrip('#'))
                except Exception:
                    local_hexes = set()
                if local_hexes != wada_hexes:
                    pal = None  # Fall through to manual mode
            if pal is None:
                # Compute from all local colors
                try:
                    from .core.utils import managed_to_q_color
                    n = len(self.app.local_colors)
                    if n > 0:
                        pal = []
                        for slot in self.app.local_colors:
                            qc = managed_to_q_color(self.app.canvas, slot.color)
                            pal.append((qc.name().lstrip('#'), ""))
                except Exception:
                    pal = None
        else:
            self._last_palette_colors = pal

        # Remove old bar from locals_outer_layout
        if self._palette_bar_widget is not None:
            try:
                self.locals_outer_layout.removeWidget(self._palette_bar_widget)
                self._palette_bar_widget.deleteLater()
            except Exception:
                pass
            self._palette_bar_widget = None

        if not pal or len(pal) < 2:
            return

        # Determine source: Wada (named) or manual (computed from locals, no names)
        is_wada = any(pname for _, pname in pal)

        if is_wada:
            # Chroma sorting + chroma-ranked proportional
            items = []
            from .compute.wada_sanzo import get_by_hex
            for ph, pname in pal:
                c = get_by_hex(ph)
                chroma = c.oklch[2] if c else 0.0
                items.append((chroma, ph, pname))
            items.sort(key=lambda x: x[0])  # muted -> vivid
            n = len(items)
            if n == 1:
                props = [1.0]
            elif n == 2:
                props = [0.6, 0.4]
            elif n == 3:
                props = [0.6, 0.3, 0.1]
                items = items[:3]
            else:
                weights = [max(0.01, c) for c, _, _ in items]
                total = sum(weights)
                props = [w / total for w in weights]
        else:
            # Lightness sorting + fixed 60-30-10
            items = []
            for ph, pname in pal:
                qc = QColor("#" + ph)
                L = _rgb_to_oklch(qc.redF(), qc.greenF(), qc.blueF())[0]
                items.append((L, ph, pname))
            items.sort(key=lambda x: x[0], reverse=True)
            n = len(items)
            if n == 1:
                props = [1.0]
            elif n == 2:
                props = [0.6, 0.4]
            elif n == 3:
                props = [0.6, 0.3, 0.1]
                items = items[:3]
            else:
                # Lightness-ranked proportional
                weights = [max(0.01, L) for L, _, _ in items]
                total = sum(weights)
                props = [w / total for w in weights]

        container = QWidget()
        bar_layout = QHBoxLayout(container)
        bar_layout.setSpacing(1)
        bar_layout.setContentsMargins(0, 0, 0, 0)

        n_seg = len(items)
        max_stretch = max(1, int(max(props) * 1000))
        for si, ((_, ph, pname), prop) in enumerate(zip(items, props)):
            seg = QPushButton()
            seg.setToolTip(f"60-30-10: {pname} ({int(prop*100)}%)")
            seg.setCursor(Qt.CursorShape.PointingHandCursor)
            seg.setFlat(True)
            seg.setMinimumWidth(1)
            qc = QColor("#" + ph)
            rr, gg, bb = qc.red(), qc.green(), qc.blue()
            seg.setStyleSheet(
                f"QPushButton {{ background-color: rgb({rr},{gg},{bb}); border: none; border-radius: 0px; min-width: 1px; min-height: 1px; max-width: 16777215px; }}"
                f"QPushButton:hover {{ border: 2px solid #A7C080; border-radius: 0px; }}"
            )
            seg.clicked.connect(lambda _, h=ph: self._set_fg_from_qcolor(QColor("#" + h)))
            bar_layout.addWidget(seg, max(1, int(prop * 1000)))

        # Wrap in a container row with label
        row = QWidget()
        row.setFixedHeight(10)
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(4)
        label = QLabel("60-30-10")
        label.setStyleSheet("color: #859289; font-size: 8px; padding: 0;")
        label.setFixedWidth(40)
        row_layout.addWidget(label)
        row_layout.addWidget(container, 1)

        self._palette_bar_widget = row
        expanded = getattr(self.app.dock_widget, '_right_expanded', False)
        if expanded:
            self.locals_row_layout.insertWidget(3, row, 1)
        else:
            self.locals_outer_layout.addWidget(row)

    def reposition_palette_bar(self):
        bar = self._palette_bar_widget
        if bar is None:
            return
        try:
            bar.parent().layout().removeWidget(bar)
        except Exception:
            pass
        expanded = getattr(self.app.dock_widget, '_right_expanded', False)
        if expanded:
            self.locals_row_layout.insertWidget(3, bar, 1)
        else:
            self.locals_outer_layout.addWidget(bar)

    def _update_harmony_chips(self):
        layout = self._harmony_chips_layout
        colors = self.color_wheel.harmony_colors()
        n = len(colors)

        # Reuse existing buttons if count matches
        existing = []
        for i in range(layout.count()):
            item = layout.itemAt(i)
            if item and item.widget():
                existing.append(item.widget())

        if len(existing) == n:
            for i, (L, C, H, r, g, b) in enumerate(colors):
                btn = existing[i]
                ri, gi, bi = max(0, min(255, int(r * 255))), max(0, min(255, int(g * 255))), max(0, min(255, int(b * 255)))
                btn.setStyleSheet(
                    f"QPushButton {{ background: rgb({ri},{gi},{bi}); border: 1px solid #475258; border-radius: 0px; }}"
                    f"QPushButton:hover {{ border: 1px solid #D3C6AA; }}"
                )
            return

        # Count changed — recreate
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

        for i, (L, C, H, r, g, b) in enumerate(colors):
            btn = QPushButton()
            btn.setFixedSize(32, 18)
            ri, gi, bi = max(0, min(255, int(r * 255))), max(0, min(255, int(g * 255))), max(0, min(255, int(b * 255)))
            btn.setStyleSheet(
                f"QPushButton {{ background: rgb({ri},{gi},{bi}); border: 1px solid #475258; border-radius: 0px; }}"
                f"QPushButton:hover {{ border: 1px solid #D3C6AA; }}"
            )
            btn.clicked.connect(lambda checked, idx=i: self._on_harmony_chip_clicked(idx))
            layout.addWidget(btn)

    def _on_l_drag_started(self):
        self._l_slider_dragging = True
        self.color_wheel._skip_overlay = True
        if hasattr(self, 'auto_mix_engine'):
            self.auto_mix_engine.suppress_mixing = True

    def _on_l_drag_ended(self):
        self._l_slider_dragging = False
        self.color_wheel._skip_overlay = False
        self._apply_l_fg()
        self.color_wheel.update()
        self._update_harmony_chips()
        if hasattr(self, 'auto_mix_engine'):
            self.auto_mix_engine.suppress_mixing = False

    def _apply_l_fg_drag(self):
        try:
            ws = self.color_wheel._state
            r, g, b = _oklch_to_rgb_clipped(ws.L, ws.C, ws.H)
            color = q_to_managed_color(self.app.canvas, QColor.fromRgbF(r, g, b))
            self.app.try_set_foreground_color(color)
            self._last_fg_rgb = (r, g, b)
        except Exception as e:
            self._show_status(f"L slider: {e}", level="warning")

    def _apply_l_fg(self):
        try:
            ws = self.color_wheel._state
            r, g, b = _oklch_to_rgb_clipped(ws.L, ws.C, ws.H)
            color = q_to_managed_color(self.app.canvas, QColor.fromRgbF(r, g, b))
            self.app.try_set_foreground_color(color)
            self._last_fg_rgb = (r, g, b)
            self._notify_auto_mix_pick(r * 255, g * 255, b * 255)
        except Exception as e:
            self._show_status(f"L slider: {e}", level="warning")

    def _on_l_changed(self, L):
        ws = self.color_wheel._state
        self.color_wheel._syncing_from_code = True
        try:
            self.color_wheel.set_color(L, ws.C, ws.H, ws.A)
        finally:
            self.color_wheel._syncing_from_code = False

    def _on_c_drag_started(self):
        self._c_slider_dragging = True
        self.color_wheel._skip_overlay = True
        if hasattr(self, 'auto_mix_engine'):
            self.auto_mix_engine.suppress_mixing = True

    def _on_c_drag_ended(self):
        self._c_slider_dragging = False
        self.color_wheel._skip_overlay = False
        self._apply_c_fg()
        self.color_wheel.update()
        self._update_harmony_chips()
        if hasattr(self, 'auto_mix_engine'):
            self.auto_mix_engine.suppress_mixing = False

    def _apply_c_fg_drag(self):
        try:
            ws = self.color_wheel._state
            r, g, b = _oklch_to_rgb_clipped(ws.L, ws.C, ws.H)
            color = q_to_managed_color(self.app.canvas, QColor.fromRgbF(r, g, b))
            self.app.try_set_foreground_color(color)
            self._last_fg_rgb = (r, g, b)
        except Exception as e:
            self._show_status(f"C slider: {e}", level="warning")

    def _apply_c_fg(self):
        try:
            ws = self.color_wheel._state
            r, g, b = _oklch_to_rgb_clipped(ws.L, ws.C, ws.H)
            color = q_to_managed_color(self.app.canvas, QColor.fromRgbF(r, g, b))
            self.app.try_set_foreground_color(color)
            self._last_fg_rgb = (r, g, b)
            self._notify_auto_mix_pick(r * 255, g * 255, b * 255)
        except Exception as e:
            self._show_status(f"C slider: {e}", level="warning")

    def _on_c_changed(self, C):
        ws = self.color_wheel._state
        self.color_wheel._syncing_from_code = True
        try:
            self.color_wheel.set_color(ws.L, C, ws.H, ws.A)
        finally:
            self.color_wheel._syncing_from_code = False


    def _on_hex_edit(self):
        hex_str = self._hex_input.text().strip()
        if not hex_str.startswith('#') or len(hex_str) != 7:
            return
        try:
            qc = QColor(hex_str)
            if not qc.isValid():
                return
            r, g, b = qc.redF(), qc.greenF(), qc.blueF()
            self.color_wheel._syncing_from_code = True
            try:
                self.color_wheel.set_from_rgb(r, g, b)
            finally:
                self.color_wheel._syncing_from_code = False
            state = self.color_wheel.current_state()
            self._sync_wheel_inputs(state)
            self._pending_picker_color = (state.L, state.C, state.H, state.A)
            self._picker_fg_timer.start()
        except Exception:
            pass

    def _on_hca_edit(self):
        try:
            h_text = self._h_input.text().strip()
            c_text = self._c_input.text().strip()
            a_text = self._a_input.text().strip()
            if not h_text or not c_text or not a_text:
                return
            H_deg = float(h_text)
            C_val = float(c_text)
            A_pct = float(a_text)
            H_rad = math.radians(H_deg % 360)
            C_val = max(0.0, min(self.color_wheel._state.c_max, C_val))
            A = max(0.0, min(1.0, A_pct / 100.0))
            state = self.color_wheel.current_state()
            self.color_wheel._syncing_from_code = True
            try:
                self.color_wheel.set_color(state.L, C_val, H_rad, A)
            finally:
                self.color_wheel._syncing_from_code = False
            self._sync_wheel_inputs(self.color_wheel.current_state())
            self._pending_picker_color = (state.L, C_val, H_rad, A)
            self._picker_fg_timer.start()
        except Exception:
            pass

    def _sync_wheel_inputs(self, state):
        try:
            self._hex_input.setText(_qcolor_to_hex(QColor.fromRgbF(
                *(_oklch_to_rgb_clipped(state.L, state.C, state.H)))))
            self._h_input.setText(f"{math.degrees(state.H) % 360:.0f}")
            self._c_input.setText(f"{state.C:.3f}")
            self._a_input.setText(f"{state.A * 100:.0f}")
            self._l_slider_widget.set_color(state.L, state.C, state.H)
            self._c_slider_widget.set_color(state.L, state.C, state.H)
        except Exception:
            pass

    def _show_status(self, message: str, duration_ms: int = 2000, level: str = "info"):
        now = time.perf_counter()
        last = getattr(self, '_last_status_time', 0)
        if now - last < 0.5:
            self._last_status_time = now
            return
        self._last_status_time = now
        if hasattr(self, '_notif') and self._notif is not None:
            self._notif.show_message(message, duration_ms, level)

    def _set_bg(self, btn: ColorBtn):
        try:
            canvas = self.app.canvas
            if canvas:
                canvas.view().setBackGroundColor(q_to_managed_color(canvas, btn.color))
                self._show_status("✓ Background color set", level="success")
        except Exception:
            pass

    def _copy_hex(self, btn: ColorBtn):
        QApplication.clipboard().setText(_qcolor_to_hex(btn.color))
        self._show_status(f"✓ Copied {_qcolor_to_hex(btn.color)}", level="success")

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
            self._show_status("✓ Added to palette", level="success")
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
