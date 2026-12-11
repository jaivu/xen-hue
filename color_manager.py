from PyQt6.QtWidgets import (
    QHBoxLayout, QVBoxLayout, QWidget,
    QPushButton, QApplication, QSlider, QLabel, QMenu,
    QCheckBox, QMessageBox,
    QGridLayout, QComboBox, QGraphicsOpacityEffect, QGraphicsDropShadowEffect,
    QLineEdit
)
from PyQt6.QtGui import QColor, QIcon
from PyQt6.QtCore import pyqtSlot, pyqtSignal, Qt, QPointF, QSize, QRect, QTimer, QEvent, QPropertyAnimation, QEasingCurve, QParallelAnimationGroup

from krita import ManagedColor, Krita

from .app import App
from .core.display_color import display_rgba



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
    atmosphere_transmittance,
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
from .compute.auto_mix import AutoMixEngine
from .ui.components.color_widgets import (
    IconManager, HoverIconBtn,
    CategoryButton, MaterialCycler, CollapsibleSection,
    create_divider, ColorBtn,
    _qcolor_to_hex,
)
from .ui.components.color_health_visual import ColorHealthVisual

# Artistic lighting presets. Key colors use the Temp slider conversion.
# Tag: "natural" = sky/sun sources, "studio" = fixture-based lighting.
# Final two fields = nominal blackbody temp (K) + tint (−1..1) so the Temp/Tint
# sliders snap to the preset when it is applied.
RAMP_RIM_STRENGTH = 0.6   # Shared third-light boost for Rim chip, ramp and cube

from .compute.lighting_presets import LIGHT_PRESETS

SWATCH_LABELS = ["Local", "Key", "Shadow", "Rim"]
DUPLICATE_SLOT_THRESHOLD = 1.5




from .ui.components.floating_notification import FloatingNotification
from .ui.color_manager_lighting import ColorManagerLightingMixin
from .ui.color_manager_locals import ColorManagerLocalsMixin
from .ui.color_manager_picker import ColorManagerPickerMixin


class ColorManager(QWidget, ColorManagerLightingMixin, ColorManagerLocalsMixin, ColorManagerPickerMixin):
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
        self._update_colors_timer.setInterval(33)  # coalesce latest values at approximately 30 updates/second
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
        from PyQt6.QtWidgets import QDialog, QVBoxLayout, QLabel, QScrollArea, QWidget
        from PyQt6.QtCore import Qt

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
        self.lighting_section = lighting_section
        top_row = QHBoxLayout()
        self.color_lock_btn = ToggleSwitch()
        self.color_lock_btn.setToolTip(f"Lock swatches [{self.app.shortcut_lock}]\n\nPrevent swatches from updating when changing foreground color")
        self.color_lock_btn.toggled.connect(self._on_lock_toggled)

        def _safe_color(mc, fallback):
            try:
                if self.app.canvas is not None:
                    return managed_to_q_color(self.app.canvas, mc)
                return QColor.fromRgbF(*display_rgba(mc, self.app.canvas))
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
        self.ground_color_btn = ColorBtn(_safe_color(self.app.ground_color, QColor.fromRgbF(0.0, 0.0, 0.0)), "Rim")
        self.ground_color_btn.setMinimumWidth(60)
        self.ground_color_btn.setToolTip("Third light / rim color. Black emits no light. Ctrl+Click captures foreground; raise Rim intensity to enable.")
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

        key_row = self._make_slider_row_with_icon("bulb", "Key light intensity", self.app.main_light.intensity * 100, "key_intensity_slider", "key_intensity_label", self.slot_key_intensity_changed)
        lighting_section.add_layout(key_row)
        amb_row = self._make_slider_row_with_icon("moon", "Ambient light intensity", self.app.ambient_light.intensity * 100, "amb_intensity_slider", "amb_intensity_label", self.slot_amb_intensity_changed)
        lighting_section.add_layout(amb_row)
        bounce_row = self._make_slider_row("↗️", "Third light / rim intensity (black or 0% = off)", self.app.bounce_intensity * 100, "bounce_intensity_slider", "bounce_intensity_label", self.slot_bounce_intensity_changed, label_text="Rim")
        lighting_section.add_layout(bounce_row)
        for slider in (self.key_intensity_slider, self.amb_intensity_slider, self.bounce_intensity_slider):
            slider.setResponse(exponent=2.0, single_step=0.1)
            slider.setDecimals(1)
            slider.setToolTip(
                "Linear light intensity: 100% = 1.0; 0% = off.\n"
                "Fine control near zero; arrow keys adjust 0.1%.\n"
                "Exposure affects all lights (+2.32 EV is about 5x).\n"
                "Percentage measures radiance, not perceived brightness or blend opacity.")


        # Physical lighting: Kelvin temperature + green/magenta tint set the KEY
        # light color from an approximate blackbody RGB conversion.
        _phys_btn_style = "QPushButton { font-size: 8px; padding: 1px 6px; border: 1px solid #475258; border-radius: 3px; background: #343F44; color: #859289; } QPushButton:checked { background: #3D484D; color: #D3C6AA; border-color: #A7C080; }"
        temp_row = QHBoxLayout()
        self.light_temp_slider = ParameterSlider(label="Temp", min=1000.0, max=20000.0, value=float(self.app.light_temp_k), decimals=0, suffix="K")
        self.light_temp_slider.setToolTip("Approximate blackbody RGB color, 1000–20000 K. Moving Temp or Tint replaces a custom Key color; intensity is separate.")
        self.light_temp_slider.valueChanged.connect(self.slot_light_temp_changed)
        temp_row.addWidget(self.light_temp_slider, 1)
        self._temp_qualifier_label = QLabel("")
        self._temp_qualifier_label.setStyleSheet("font-size: 9px; color: #9DA9A0; background: transparent;")
        self._temp_qualifier_label.setMinimumWidth(64)
        temp_row.addWidget(self._temp_qualifier_label)
        self._update_temp_qualifier()
        lighting_section.add_layout(temp_row)

        exp_row = QHBoxLayout()
        self.exposure_slider = ParameterSlider(label="Exposure", min=-6.0, max=6.0, value=float(self.app.exposure_ev), decimals=2, suffix=" EV")
        self.exposure_slider.setToolTip("Exposure compensation: +1 stop doubles scene radiance, −1 halves it, before tonemapping. 0 = unity; 2.32 ≈ legacy default.")
        self.exposure_slider.valueChanged.connect(self.slot_exposure_changed)
        exp_row.addWidget(self.exposure_slider, 1)
        lighting_section.add_layout(exp_row)

        self.lighting_advanced_section = CollapsibleSection("LIGHTING OPTIONS")
        self.lighting_advanced_section.set_expanded(False)
        tint_row = QHBoxLayout()
        self.light_tint_slider = ParameterSlider(label="Tint", min=-100, max=100, value=int(self.app.light_tint * 100), decimals=0, suffix="%", signed=True)
        self.light_tint_slider.setToolTip("Artistic Key tint: + = green, − = magenta. Replaces a custom Key color using Temp; not a calibrated Duv correction.")
        self.light_tint_slider.valueChanged.connect(self.slot_light_tint_changed)
        tint_row.addWidget(self.light_tint_slider, 1)
        self.lighting_advanced_section.add_layout(tint_row)

        atm_row = QHBoxLayout()
        self.atmospheric_slider = ParameterSlider(label="Haze", min=0, max=100, value=int(self.app.atmospheric_depth * 100), decimals=0, suffix="%")
        self.atmospheric_slider.setToolTip(
            "Homogeneous haze: T = exp(−3 × amount²). 0% = clear, 100% ≈ 5% transmission;\n"
            "the quadratic taper is gentle at low values (10% ≈ 97% transmission).\n"
            "Mixes scene radiance toward ambient airlight before exposure/tonemapping.\n"
            "Ambient color AND intensity set the airlight. No ambient = absorption only.\n"
            "Controls optical thickness, not distance in meters. Same depth across the palette."
        )
        self.atmospheric_slider.valueChanged.connect(self.slot_atmospheric_changed)
        atm_row.addWidget(self.atmospheric_slider, 1)
        self.lighting_advanced_section.add_layout(atm_row)

        tm_row = QHBoxLayout()
        tm_lbl = QLabel("Tonemap")
        tm_lbl.setStyleSheet("font-size: 9px; color: #9DA9A0;")
        tm_row.addWidget(tm_lbl)
        self._tonemap_btns = {}
        for key, lbl in (("reinhard", "Reinhard"), ("reinhard_lum", "Luminance"), ("aces", "Filmic")):
            b = QPushButton(lbl)
            b.setToolTip({"reinhard": "Per-channel Reinhard: x / (1 + x). May change hue.",
                          "reinhard_lum": "Reinhard on luminance; scales RGB together, with peak normalization for display.",
                          "aces": "Narkowicz filmic curve approximation; not the full ACES color pipeline."}[key])
            b.setCheckable(True)
            b.setFixedHeight(18)
            b.setStyleSheet(_phys_btn_style)
            b.setChecked(self.app.tonemap_mode == key)
            b.clicked.connect(lambda checked, k=key: self.slot_tonemap_changed(k))
            tm_row.addWidget(b)
            self._tonemap_btns[key] = b
        tm_row.addStretch()
        self.lighting_advanced_section.add_layout(tm_row)
        lighting_section.add_widget(self.lighting_advanced_section)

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
            rbtn.setFixedHeight(22)
            rbtn.setToolTip("Render-style shaded ramp step — click to set foreground")
            rbtn.clicked.connect(lambda b=rbtn: self._on_shading_ramp_click(b))
            ramp_row.addWidget(rbtn, 1)
            self.shading_ramp_btns.append(rbtn)
        ColorBtn.apply_segment_roles(self.shading_ramp_btns)

        ramp_ctrl_row = QHBoxLayout()
        self._ramp_p3_btn = QPushButton("P3")
        self._ramp_p3_btn.setFixedSize(34, 22)
        self._ramp_p3_btn.setCheckable(True)
        self._ramp_p3_btn.setToolTip("Widen gamut to Display P3 (more vibrant)")
        self._ramp_p3_btn.setStyleSheet(_phys_btn_style)
        self._ramp_p3_btn.toggled.connect(lambda _c=False: self._refresh_shading_ramp(force=True))
        ramp_ctrl_row.addWidget(self._ramp_p3_btn)
        self._ramp_equal_l_btn = QPushButton("Equal L")
        self._ramp_equal_l_btn.setFixedSize(58, 22)
        self._ramp_equal_l_btn.setCheckable(True)
        self._ramp_equal_l_btn.setToolTip("Space ramp steps by equal OKLab lightness (fixes the shadow-to-lit jump)")
        self._ramp_equal_l_btn.setStyleSheet(_phys_btn_style)
        self._ramp_equal_l_btn.toggled.connect(lambda _c=False: self._refresh_shading_ramp(force=True))
        ramp_ctrl_row.addWidget(self._ramp_equal_l_btn)
        self._ramp_sss_btn = QPushButton("SSS")
        self._ramp_sss_btn.setFixedSize(40, 22)
        self._ramp_sss_btn.setCheckable(True)
        self._ramp_sss_btn.setToolTip("Apply the material's subsurface value to the ramp's shadow side")
        self._ramp_sss_btn.setStyleSheet(_phys_btn_style)
        self._ramp_sss_btn.toggled.connect(lambda _c=False: self._refresh_shading_ramp(force=True))
        ramp_ctrl_row.addWidget(self._ramp_sss_btn)
        self._ramp_rim_btn = QPushButton("RIM+")
        self._ramp_rim_btn.setFixedSize(44, 22)
        self._ramp_rim_btn.setCheckable(True)
        self._ramp_rim_btn.setToolTip("Boost Rim radiance by 60% in the Rim chip, ramp edge and LDT cube")
        self._ramp_rim_btn.setStyleSheet(_phys_btn_style)
        self._ramp_rim_btn.setChecked(self.app.rim_boost > 0.0)
        self._ramp_rim_btn.toggled.connect(self.slot_rim_boost_toggled)
        ramp_ctrl_row.addWidget(self._ramp_rim_btn)
        ramp_ctrl_row.addStretch()
        # Add the ramp to Color Swatches once the section exists.

        # ── MATERIAL PROPERTIES ──────────────────────────────────────────────
        material_section = CollapsibleSection("MATERIAL PROPERTIES")
        self.material_section = material_section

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
        ivs.setToolTip(
            "Ambient Occlusion: how much ambient light reaches the shadow side.\n"
            "40% (default) = deep sunny-day shadow on a mid local colour.\n"
            "100% = no occlusion: flat, fully filled shadow (3.45 EV ramp).\n"
            "Same effect as lowering Ambient, but saved per material.\n"
            "Barely moves the key-lit end, so it cannot fix a washed-out R12."
        )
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
        self.hueshift_section = hueshift_section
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
        self.local_palette_section.content_layout.setContentsMargins(10, 6, 10, 8)
        reset_locals_btn = HoverIconBtn(self.icons, "reset", 13)
        reset_locals_btn.setFixedSize(20, 20)
        reset_locals_btn.setToolTip("Reset local palette to defaults")
        reset_locals_btn.clicked.connect(self.slot_reset_locals_defaults)
        self._chip_effect.apply(reset_locals_btn)
        self.local_palette_section.set_header_widget(reset_locals_btn)

        self.local_palette_section.add_layout(self.locals_outer_layout)
        self.local_palette_section.add_layout(binding_row)

        # ── COLOR SWATCHES (toolbar collapsible) ─────────────────────────
        self.vrange_btns = [ColorBtn(QColor.fromRgbF(0.1*i, 0.1*i, 0.1*i), f"Step {i+1}", self) for i in range(7)]
        for btn in self.vrange_btns:
            btn.setFixedHeight(20)
            btn.clicked.connect(lambda b=btn: self._set_fg(b))
            btn.right_clicked.connect(lambda pos, b=btn: self._show_context_menu(b, pos))

        swatches_section = CollapsibleSection("COLOR SWATCHES")
        self.swatches_section = swatches_section
        swatches_section.content_layout.setContentsMargins(10, 6, 10, 8)
        reset_swatches_btn = HoverIconBtn(self.icons, "reset", 13)
        reset_swatches_btn.setFixedSize(20, 20)
        reset_swatches_btn.setToolTip("Reset color swatches to defaults")
        reset_swatches_btn.clicked.connect(self.slot_reset_swatches_defaults)
        self._chip_effect.apply(reset_swatches_btn)
        swatches_section.set_header_widget(reset_swatches_btn)
        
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
        self.value_tools_section = CollapsibleSection("VALUE TOOLS")
        self.value_tools_section.content_layout.setContentsMargins(8, 6, 8, 8)
        vrange_header = QHBoxLayout()
        vrange_header.setSpacing(4)
        vrange_lbl = QLabel("Value Ladder · 7 steps")
        vrange_lbl.setStyleSheet("font-size: 9px; color: #9DA9A0; margin-top: 6px;")
        vrange_header.addWidget(vrange_lbl)
        _vr_btn_style = "QPushButton { font-size: 8px; padding: 1px 6px; border: 1px solid #475258; border-radius: 3px; background: #343F44; color: #859289; } QPushButton:checked { background: #3D484D; color: #D3C6AA; border-color: #A7C080; }"
        self._vr_off_btn = QPushButton("Lighting")
        self._vr_off_btn.setToolTip("Even lightness steps between Shadow and Key; no added hue styling")
        self._vr_off_btn.setCheckable(True)
        self._vr_off_btn.setChecked(self.app.value_range_mode != "auto")
        self._vr_off_btn.setFixedHeight(18)
        self._vr_off_btn.setStyleSheet(_vr_btn_style)
        self._vr_off_btn.clicked.connect(lambda: self._set_value_range_mode("off"))
        self._vr_auto_btn = QPushButton("Stylized")
        self._vr_auto_btn.setToolTip("Add material hue/chroma styling to the interior ladder steps")
        self._vr_auto_btn.setCheckable(True)
        self._vr_auto_btn.setChecked(self.app.value_range_mode == "auto")
        self._vr_auto_btn.setFixedHeight(18)
        self._vr_auto_btn.setStyleSheet(_vr_btn_style)
        self._vr_auto_btn.clicked.connect(lambda: self._set_value_range_mode("auto"))
        vrange_header.addWidget(self._vr_off_btn)
        vrange_header.addWidget(self._vr_auto_btn)
        vrange_header.addStretch()
        self.value_tools_section.add_layout(vrange_header)
        vrange_row = QHBoxLayout()
        vrange_row.setSpacing(0)
        for btn in self.vrange_btns:
            vrange_row.addWidget(btn, 1)
        ColorBtn.apply_segment_roles(self.vrange_btns)
        self.value_tools_section.add_layout(vrange_row)
        self.color_swatches_section = swatches_section

        # ── SHADING RAMP ──────────────────────────────────────────────────
        ramp_header = QHBoxLayout()
        ramp_header.setSpacing(4)
        ramp_hdr_lbl = QLabel("Shading Ramp (12 steps · R1–R12)")
        ramp_hdr_lbl.setStyleSheet("font-size: 9px; color: #D699B6; margin-top: 6px;")
        ramp_header.addWidget(ramp_hdr_lbl)
        ramp_header.addStretch()
        swatches_section.add_layout(ramp_header)
        swatches_section.add_layout(ramp_row)
        swatches_section.add_layout(ramp_ctrl_row)
        shadow_bias_index = swatches_section.content_layout.count()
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
        value_scale_lbl = QLabel("Grayscale · 9 steps (white → black)")
        value_scale_lbl.setStyleSheet("font-size: 9px; color: #9DA9A0; margin-top: 6px;")
        value_scale_header.addWidget(value_scale_lbl)
        value_scale_header.addStretch()
        self.value_tools_section.add_layout(value_scale_header)
        value_scale_row = QHBoxLayout()
        value_scale_row.setSpacing(0)
        for btn in self.value_scale_btns:
            value_scale_row.addWidget(btn, 1)
        ColorBtn.apply_segment_roles(self.value_scale_btns)
        self.value_tools_section.add_layout(value_scale_row)
        self.value_tools_section.set_expanded(False)
        self.value_tools_section.expandedChanged.connect(self._optional_tools_toggled)
        swatches_section.add_widget(self.value_tools_section)
        self.value_scale_section = value_scale_row

        # ── HUE SHIFT GRID (RIGHT - 40%) ─────────────────────────────────────
        self.grid_section = CollapsibleSection("COLOR VARIATIONS")
        self.grid_section.content_layout.setContentsMargins(10, 6, 10, 8)
        grid_header = QHBoxLayout()
        grid_lbl = QLabel("Optional hue alternatives • click to paint")
        grid_lbl.setStyleSheet("font-size: 9px; color: #9DA9A0;")
        help_btn = HoverIconBtn(self.icons, "help", 13)
        help_btn.setFixedSize(16, 16)
        help_btn.setToolTip("Fixed hue rotations across a value range. These alternatives are independent of Shadow hue mode and Shift strength. Rotation direction does not guarantee warmer or cooler colors.")
        grid_header.addWidget(grid_lbl)
        grid_header.addWidget(help_btn)
        grid_header.addStretch()
        self.grid_section.add_layout(grid_header)
        
        # Shadow bias belongs to rendering, separate from the fixed alternatives.
        bias_label = QLabel("Shadow hue")
        bias_label.setStyleSheet("font-size: 9px; color: #9DA9A0;")
        mode_row = QHBoxLayout()
        mode_row.setSpacing(4)
        mode_row.addWidget(bias_label)
        self._grid_mode_btns = []
        self._grid_mode_values = [0, 1, 2, 3]
        for mode_idx, (mode_val, emoji, label, color) in enumerate([
            (0, "", "Auto", "#9DA9A0"),
            (1, "", "−Hue", "#7FBBB3"),
            (2, "", "None", "#9DA9A0"),
            (3, "", "+Hue", "#DBBC7F"),
        ]):
            btn = QPushButton(f"{label}")
            btn.setCheckable(True)
            btn.setFixedHeight(24)
            btn.setMinimumWidth(36)
            btn.setStyleSheet(f"""
                QPushButton {{ 
                    font-size: 10px; color: #888; background: #181818; 
                    border: 1px solid #252525; border-radius: 6px; padding: 0 4px;
                }}
                QPushButton:checked {{ 
                    background: #2a2218; border-color: #ff8c42; color: #ff8c42; 
                }}
                QPushButton:hover {{ border-color: #333; color: #aaa; }}
            """)
            btn.setToolTip({
                0: "Follow key temperature: negative rotation below 4500K, positive above 6500K; no bias between them",
                1: "Rotate shadow hue negatively; fades toward the lit side. This is an artistic bias, not a guaranteed cool tint.",
                2: "Disable added shadow hue rotation; keep the lighting colors",
                3: "Rotate shadow hue positively; fades toward the lit side. This is an artistic bias, not a guaranteed warm tint.",
            }[mode_val])
            btn.clicked.connect(lambda checked, m=mode_val: self._set_grid_mode(m))
            mode_row.addWidget(btn)
            self._grid_mode_btns.append(btn)
        mode_row.addStretch()
        swatches_section.content_layout.insertLayout(shadow_bias_index, mode_row)
        # Move the existing shared strength slider out of the hidden legacy panel.
        self.hueshift_amt_slider.setToolTip("Hue variation strength: controls ramp/cube shadow bias and the Hue Journey baseline. Color Variations remains a fixed comparison.")
        swatches_section.content_layout.insertWidget(shadow_bias_index + 1, self.hueshift_amt_slider)
        
        self._refresh_grid_mode_buttons()
        
        GRID_COLS, GRID_ROWS = 7, 3
        self.grid_btns = []
        grid_container = QHBoxLayout()
        grid_container.setSpacing(0)
        grid_container.setContentsMargins(0, 0, 0, 0)
        labels_layout = QVBoxLayout()
        labels_layout.setSpacing(3)
        labels_layout.setContentsMargins(0, 0, 0, 0)
        for emoji, color in [("− → +", "#7FBBB3"), ("Local", "#9DA9A0"), ("+ → −", "#DBBC7F")]:
            lbl = QLabel(emoji)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet(f"font-size: 9px; color: {color};")
            lbl.setFixedSize(42, 20)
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
                btn.setFixedHeight(20)
                btn.setToolTip(f"Hue alternative row {row+1}, step {col+1} — click to paint")
                btn.clicked.connect(lambda b=btn: self._set_fg(b))
                btn.right_clicked.connect(lambda pos, b=btn: self._show_context_menu(b, pos))
                row_layout.addWidget(btn, 1)
                row_btns.append(btn)
            ColorBtn.apply_segment_roles(row_btns)
            self.grid_btns.append(row_btns)
            grid_layout.addLayout(row_layout)
        grid_container.addLayout(labels_layout)
        grid_container.addLayout(grid_layout)
        self.grid_section.add_layout(grid_container)
        self.grid_section.set_expanded(False)
        self.grid_section.expandedChanged.connect(self._optional_tools_toggled)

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

        from .ui.hue_journey_panel import HueJourneyPanel
        self.hue_journey_section = HueJourneyPanel(self.app.hue_journey_settings)
        self.hue_journey_section.swatchClicked.connect(self._set_active_ramp_chip)
        self.hue_journey_section.colorSelected.connect(self._set_fg_from_qcolor)
        self.hue_journey_section.targetCaptureRequested.connect(self._capture_journey_target)
        self.hue_journey_section.settingsChanged.connect(self._on_journey_settings_changed)
        self._refresh_hue_journey()
        # ── COLOR ATLAS ───────────────────────────────────────────────────
        self._color_atlas_section = CollapsibleSection("COLOR ATLAS")
        reset_atlas_btn = HoverIconBtn(self.icons, "reset", 13)
        reset_atlas_btn.setFixedSize(20, 20)
        reset_atlas_btn.setToolTip("Reset color atlas to defaults")
        reset_atlas_btn.clicked.connect(self.slot_reset_atlas_defaults)
        self._chip_effect.apply(reset_atlas_btn)
        self._color_atlas_section.set_header_widget(reset_atlas_btn)
        
        from .ui.color_atlas import ColorAtlasWidget
        self._color_atlas = ColorAtlasWidget()
        self._color_atlas.setMinimumHeight(350)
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
        right_side.addWidget(self.health_visual)
        self.right_container = QWidget()
        self.right_container.setLayout(right_side)
        self._right_sections = [
            lighting_section,
            hueshift_section,
        ]

        # ── RAIL MODE (flagged: XEN_HUE_RAIL=1). Default keeps the split layout.
        from .ui.rail_layout import rail_enabled
        if rail_enabled():
            self._build_rail_mode(left_widget, self.right_container, main_layout)
            self.update_color_row()
            self._ensure_launch_light_default()
            return

        # ── SPLIT CONTAINER (manual geometry, no height equalization) ───
        from PyQt6.QtCore import QEvent, QObject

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

    def _build_rail_mode(self, left_widget, right_container, main_layout):
        """Rail layout: sections move into rail pages. Legacy split geometry is skipped."""
        from PyQt6.QtWidgets import QScrollArea, QVBoxLayout, QWidget, QFrame
        from .ui.rail_layout import RailPanel

        hidden = QWidget()
        hidden.hide()
        self._rail_hidden = hidden   # keep alive; otherwise the hidden parent is garbage-collected
        left_widget.setParent(hidden)
        right_container.setParent(hidden)
        self._split_left = left_widget      # host still looks these up
        self._split_right = right_container

        def make_page(*widgets):
            inner = QWidget()
            lay = QVBoxLayout(inner)
            lay.setContentsMargins(8, 8, 8, 8)
            lay.setSpacing(8)
            for w in widgets:
                lay.addWidget(w)
            lay.addStretch(1)
            sc = QScrollArea()
            sc.setWidgetResizable(True)
            sc.setFrameShape(QFrame.Shape.NoFrame)
            sc.setWidget(inner)
            return sc, lay

        self.rail_panel = RailPanel("xen_hue/rail",
                                    icon_provider=lambda n, c: self.icons.get_icon(n, 18, c))
        cube_sc, self.cube_page_layout = make_page()
        lt_sc, _ = make_page(self.lighting_section)
        lopt_sc, _ = make_page(self.hueshift_section, self.material_section)
        atlas_sc, _ = make_page(self._color_atlas_section)
        loc_sc, _ = make_page(self.local_palette_section)
        sw_sc, _ = make_page(self.swatches_section)   # includes value tools
        hj_sc, _ = make_page(self.hue_journey_section)
        vt_sc, _ = make_page(self.grid_section, self.health_visual)

        self.rail_panel.add_page("cube", "Cube", cube_sc, icon_name="gem")
        self.rail_panel.add_page("lt", "Light", lt_sc, icon_name="sun")
        self.rail_panel.add_page("lopt", "Options", lopt_sc, icon_name="adjustments-horizontal")
        self.rail_panel.add_page("atlas", "Atlas", atlas_sc, icon_name="palette")
        self.rail_panel.add_page("loc", "Palette", loc_sc, icon_name="droplet")
        self.rail_panel.add_page("sw", "Result", sw_sc, icon_name="sparkles")
        self.rail_panel.add_page("hj", "Journey", hj_sc, icon_name="waves")
        self.rail_panel.add_page("vt", "Tools", vt_sc, icon_name="roughness")
        # Defensive: sections can carry explicit hidden state from the legacy layout.
        # Force them visible and log their state so blank pages can be diagnosed.
        def _log_state(tag):
            try:
                import os
                from datetime import datetime
                path = os.path.expanduser("~/xen_hue_shift_debug.log")
                with open(path, "a", encoding="utf-8") as f:
                    for name in ("lighting_section", "local_palette_section", "swatches_section",
                                 "hue_journey_section", "value_tools_section", "material_section"):
                        w = getattr(self, name, None)
                        if w is None:
                            f.write(f"{datetime.now():%H:%M:%S} [{tag}] {name}: MISSING\n")
                            continue
                        f.write(f"{datetime.now():%H:%M:%S} [{tag}] {name}: "
                                f"visible={w.isVisible()} hidden={w.isHidden()} "
                                f"parent={type(w.parentWidget()).__name__} "
                                f"size={w.size().width()}x{w.size().height()}\n")
            except Exception:
                pass

        for w in (self.lighting_section, self.local_palette_section, self.swatches_section,
                  self.hue_journey_section, self.value_tools_section, self.material_section):
            try:
                w.setVisible(True)
            except Exception:
                pass
        _log_state("rail-build")
        for _sec in (self.lighting_section, self.hueshift_section, self.material_section,
                     self._color_atlas_section, self.local_palette_section, self.swatches_section,
                     self.hue_journey_section, self.grid_section, self.value_tools_section):
            if hasattr(_sec, "set_card"):
                _sec.set_card(False)
                _sec.set_collapsible(False)
        self.rail_panel.setMinimumHeight(240)
        self.rail_panel.select("lt")

        # Sticky layout: header (top) + rail (fills) + essentials (bottom).
        # The rail's pages scroll internally, so the outer dock never scrolls.
        from PyQt6.QtWidgets import QLabel, QHBoxLayout, QFrame
        header = QWidget()
        hl = QHBoxLayout(header)
        hl.setContentsMargins(10, 8, 10, 6)
        title = QLabel("<b>Xen-Hue</b>  <span style='color:#859289;font-size:10px'>by Jaivu Gee</span>")
        title.setStyleSheet("color: #D3C6AA; font-size: 13px;")
        hl.addWidget(title)
        hl.addStretch()
        self._header_swatch = QFrame()
        self._header_swatch.setFixedSize(26, 26)
        hl.addWidget(self._header_swatch)
        main_layout.addWidget(header)
        main_layout.addWidget(self.rail_panel, 1)

        from .ui.rail_essentials import EssentialsStrip
        self.essentials = EssentialsStrip(
            get_locals=self._rail_locals, get_ramp=self._rail_ramp,
            get_journey=self._rail_journey, get_swatches=self._rail_swatches,
            get_base=self._rail_base, header_swatch=self._header_swatch,
            add_local=self.slot_add_local_color, get_bind_label=self._rail_bind_text,
            toggles=[("P3", lambda: self._ramp_p3_btn), ("Equal L", lambda: self._ramp_equal_l_btn),
                     ("SSS", lambda: self._ramp_sss_btn), ("RIM+", lambda: self._ramp_rim_btn)],
            shadow_modes=[(lbl, (lambda k=k: (self._grid_mode_btns[k] if getattr(self, "_grid_mode_btns", None) and k < len(self._grid_mode_btns) else None)))
                          for k, lbl in enumerate(["Auto", "−Hue", "None", "+Hue"])],
            controls=[("Capture", lambda: self.bind_capture_btn),
                      ("Clear binding", lambda: self.bind_clear_btn),
                      ("Clear all", lambda: self.clear_all_locals_btn)],
            parent=self)
        self.essentials._resolve_local = self._rail_local_widget
        self.essentials._resolve_swatch = lambda i: (self.color_btns[i] if getattr(self, "color_btns", None) and i < len(self.color_btns) else None)
        self.essentials._resolve_ramp = lambda i: (self.shading_ramp_btns[i] if i < len(getattr(self, "shading_ramp_btns", [])) else None)
        self.essentials._resolve_journey = lambda i: self._rail_journey_widget(i)
        main_layout.addWidget(self.essentials)

    def _rail_local_widgets(self):
        """Live local chip widgets, re-scanned every call (chips are rebuilt)."""
        from PyQt6.QtWidgets import QWidget as _W
        out = []
        layout = self.locals_chips_main_layout
        for r in range(layout.count()):
            row = layout.itemAt(r).layout()
            if row is None:
                continue
            for j in range(row.count()):
                w = row.itemAt(j).widget()
                # chips are ColorBtn: a QWidget with a `color` and a `clicked` signal
                if isinstance(w, _W) and hasattr(w, "color") and hasattr(getattr(w, "clicked", None), "emit"):
                    out.append(w)
        return out

    def _rail_local_widget(self, idx):
        ws = self._rail_local_widgets()
        return ws[idx] if 0 <= idx < len(ws) else None

    def _rail_locals(self):
        from PyQt6.QtGui import QColor
        return [(QColor(w.color), None) for w in self._rail_local_widgets()]

    def _rail_base(self):
        from PyQt6.QtGui import QColor
        btns = getattr(self, "color_btns", None)
        return QColor(btns[0].color) if btns else QColor("#808080")

    def _rail_swatches(self):
        from PyQt6.QtGui import QColor
        btns = getattr(self, "color_btns", [])
        labels = ["Local", "Key", "Shadow", "Rim"]
        return [(labels[i], QColor(b.color), None) for i, b in enumerate(btns[:4])]

    def _rail_ramp(self):
        from PyQt6.QtGui import QColor
        return [(QColor(b.color), None) for b in getattr(self, "shading_ramp_btns", [])]

    def _rail_journey_widget(self, idx):
        hj = getattr(self, "hue_journey_section", None)
        btns = getattr(hj, "swatches", []) if hj is not None else []
        return btns[idx] if 0 <= idx < len(btns) else None

    def _rail_journey(self):
        from PyQt6.QtGui import QColor
        hj = getattr(self, "hue_journey_section", None)
        btns = getattr(hj, "swatches", []) if hj is not None else []
        return [(QColor(b.color), None) for b in btns]

    def _rail_bind_text(self):
        lbl = getattr(self, "bind_status_lbl", None)
        try:
            return lbl.text() if lbl is not None else ""
        except RuntimeError:
            return ""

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
        from PyQt6.QtCore import QObject

        left = self._split_left
        right = self._split_right
        sw = self.split_widget

        split_filter = self._split_filter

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
                    sw.setMaximumHeight(16777215)
                    split_filter._apply_layout()
                    left_h = left.sizeHint().height()
                    right_h = right.sizeHint().height()
                    h = max(left_h, right_h)
                    sw.setMinimumHeight(h)
                    sw.setMaximumHeight(h)

                except RuntimeError:
                    pass
                _anim.record_section_watcher((time.perf_counter() - _ht0) * 1000)
                _fprof.record_section_watcher((time.perf_counter() - _ht0) * 1000)

        watched_sections = list(self._right_sections)
        for extra in (
            getattr(self, "lighting_advanced_section", None),
            getattr(self, "_color_atlas_section", None),
            getattr(self, "material_section", None),
        ):
            if extra is not None and extra not in watched_sections:
                watched_sections.append(extra)

        self._section_watcher_cls = _SectionWatcher
        for sec in watched_sections:
            self._install_section_watcher(sec)

    def _install_section_watcher(self, sec):
        watcher_cls = getattr(self, "_section_watcher_cls", None)
        if watcher_cls is None or sec is None:
            return
        w = watcher_cls()
        sec.content_area.installEventFilter(w)
        sec._section_watcher = w

    def _on_journey_settings_changed(self):
        self.app.hue_journey_settings = self.hue_journey_section.settings_json()
        self._debounce_save_settings()

    def _capture_journey_target(self, zone):
        """Capture the canvas foreground through Krita's managed color conversion."""
        try:
            color = managed_to_q_color(self.app.canvas, self.app.foregroundColor())
        except Exception:
            self._show_status("Open a canvas to capture its foreground color", level="info")
            return
        if not color.isValid():
            return
        self.hue_journey_section.set_target_color(zone, color)
        self._show_status(f"{zone.title()} target updated", level="success")

    def _refresh_hue_journey(self):
        panel = getattr(self, "hue_journey_section", None)
        if panel is None:
            return
        from .compute.hue_journey_engine import HueJourneyParams
        panel.update_palette(tuple(self.app.active_local_srgb[:3]), HueJourneyParams(
            light_dir=max(0.0, min(1.0, self.app.main_light.intensity)),
            shadow_strength=max(0.0, min(1.0, self.app.ao_factor)),
            bounce_strength=0.3,  # artistic journey zone, independent of the scene rim

            warm_cool_bias=self.app.hue_shift_warmth,
            roughness=self.app.surface_roughness,
            metallic=self.app.metallic,
            subsurface_scattering=self.app.subsurface_scattering,
            shadow_chroma_compression=self.app.shadow_chroma_compression,
            highlight_expansion=self.app.highlight_expansion,
            hue_shift_amount=self.app.hue_shift_amount,
        ))

    def _set_fg_from_qcolor(self, qc):
        """Set Krita foreground color from a QColor."""
        try:
            managed = q_to_managed_color(self.app.canvas, qc)
            self.app.try_set_foreground_color(managed)
            self._last_fg_rgb = (qc.redF(), qc.greenF(), qc.blueF())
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



    @pyqtSlot()

    @pyqtSlot()




    @pyqtSlot(float)

    @pyqtSlot(float)

    @pyqtSlot(float)

    @pyqtSlot(bool)


    @pyqtSlot()



    @pyqtSlot(float)
    @pyqtSlot(float)

    @pyqtSlot(float)


    @pyqtSlot(float)







    @pyqtSlot(float)

    @pyqtSlot(float)

    @pyqtSlot(float)

    @pyqtSlot(float)



    @pyqtSlot(float)

    @pyqtSlot(float)

    @pyqtSlot(int)


    @pyqtSlot()

    @pyqtSlot()

    @pyqtSlot()

    @pyqtSlot()

    @pyqtSlot()

    @pyqtSlot()

    @pyqtSlot()

    @pyqtSlot()

    # ⚡ PERFORMANCE FIX #1: Debounce callback methods
    def _debounce_update_colors(self):
        """Queue color update instead of blocking. Coalesces multiple slider movements."""
        if not self._update_colors_timer.isActive():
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
        self._set_active_ramp_chip(btn)
        try:
            r, g, b, _ = btn.color.getRgbF()
        except Exception:
            return
        if self.app.canvas is not None:
            mc = q_to_managed_color(self.app.canvas, QColor.fromRgbF(r, g, b))
            self.app.try_set_foreground_color(mc)
            self._last_fg_rgb = (r, g, b)




    def _managed_to_qcolor(self, mc):
        r, g, b, _ = display_rgba(mc, self.app.canvas)
        return QColor.fromRgbF(r, g, b)


    def _debounce_save_settings_callback(self):
        """Called when save timer fires (500ms after last change)."""
        try:
            self.app.save_settings()
        except Exception:
            pass
















    @pyqtSlot(int)


    @pyqtSlot()

    @pyqtSlot()










    def _should_defer_render(self):
        """Only protect an active chip gesture; sliders may update live."""
        try:
            return bool(QApplication.mouseButtons() & Qt.MouseButton.LeftButton) and ColorBtn.has_active_press()
        except Exception:
            return False

    def update_color_row(self, force=False):
        if not force and self.color_lock:
            return
        # Protect an active chip press from a refresh midway through its gesture.
        # A synchronous re-render mid-gesture re-arms Qt's event routing and
        # the swatch/grid button under the cursor fires a phantom "click".
        # Defer via the timer until the chip gesture ends.
        if self._should_defer_render():
            self._force_next_color_update = self._force_next_color_update or force
            if not self._update_colors_timer.isActive():
                self._update_colors_timer.start()
            return
        if self._l_slider_dragging or self._c_slider_dragging or self._picker_dragging:
            return
        _now = time.perf_counter()
        _last = getattr(self, '_last_update_color_row_time', 0.0)
        if _now - _last < 0.016:
            self._force_next_color_update = self._force_next_color_update or force
            if not self._update_colors_timer.isActive():
                self._update_colors_timer.start()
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
                    _ml = display_rgba(self.app.main_light.color, self.app.canvas)[:3]
                    _al = display_rgba(self.app.ambient_light.color, self.app.canvas)[:3]
                    _gr = display_rgba(self.app.ground_color, self.app.canvas)[:3]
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
                        self.app.bounce_intensity, self.app.rim_boost,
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

            _t1 = time.perf_counter()
            self._refresh_chip_borders()
            _t1 = time.perf_counter()
            _swatch_key = (round(lo_r, 4), round(lo_g, 4), round(lo_b, 4),
                           round(ill_r, 4), round(ill_g, 4), round(ill_b, 4),
                           round(sh_r, 4), round(sh_g, 4), round(sh_b, 4),
                           self.app.value_range_mode, self.app.hue_shift_amount,
                           self.app.hue_shift_warmth, self.app.metallic,
                           self.app.subsurface_scattering, self.app.highlight_expansion,
                           self.app.shadow_chroma_compression)
            _prev_swatch = getattr(self, '_prev_swatch_key', None)
            _swatch_changed = (_swatch_key != _prev_swatch)
            self._prev_swatch_key = _swatch_key

            # ── Phase 5: Pass pre-computed values to callees ──
            if _swatch_changed or force:
                try:
                    _b = self.app.active_local_srgb[:3]
                    _ml = display_rgba(self.app.main_light.color, self.app.canvas)[:3]
                    _al = display_rgba(self.app.ambient_light.color, self.app.canvas)[:3]
                    _gr = display_rgba(self.app.ground_color, self.app.canvas)[:3]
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
                        self.app.bounce_intensity, self.app.rim_boost,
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
                _t1 = time.perf_counter()
                self.update_value_range(
                    lo_hsluv=lo_hsluv, ill_hsluv=ill_hsluv, sh_hsluv=sh_hsluv,
                    lo_rgb=(lo_r, lo_g, lo_b), sh_rgb=(sh_r, sh_g, sh_b), ill_rgb=(ill_r, ill_g, ill_b),
                )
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
        self._refresh_hue_journey()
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
        if not self.grid_section.is_expanded():
            return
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
        if not self.value_tools_section.is_expanded():
            return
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

            kr, kg, kb, _ = display_rgba(self.app.main_light.color, self.app.canvas)
            ar, ag, ab, _ = display_rgba(self.app.ambient_light.color, self.app.canvas)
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

    def render_row(self):
        for btn in self.color_btns:
            btn.clicked.connect(lambda b=btn: self._set_fg(b))
            btn.ctrl_clicked.connect(lambda b=btn: self._add_to_palette(b))
            btn.right_clicked.connect(lambda pos, b=btn: self._show_context_menu(b, pos))




































    # ════════════════════════════════════════════════════════════════════════
    # PHASE 1 + 2 + 3: HUE JOURNEY STRIP - Mood-Aware UI with Hierarchy Hints
    # ════════════════════════════════════════════════════════════════════════
