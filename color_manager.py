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

from .compute.mix_engine import MixMode, mix as mix_colors, mix_strip, mix_strip_material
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
from .ui.components.toggle_switch import ToggleSwitch
from .ui.components.chip_effect import ChipEffect
from .ui.components.parameter_slider import ParameterSlider
from .compute.hue_journey_engine import generate_hue_journey, HueJourneyParams, oklch_to_srgb
from .compute.cluster_engine import cluster_colors, ColorCluster
from .compute.auto_mix import AutoMixEngine
from .ui.components.color_widgets import (
    JourneyChip, MiniChip, BalanceHint, IconManager, HoverIconBtn,
    CategoryButton, MaterialCycler, CollapsibleSection,
    create_divider, OKLCHSlider, OKLCHWheelContainer, ColorBtn,
    _qcolor_to_hex,
)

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
        
        self._update_colors_timer = QTimer(self)
        self._update_colors_timer.setSingleShot(True)
        self._update_colors_timer.setInterval(33)  # ~30fps debounce (33ms)
        self._update_colors_timer.timeout.connect(self._debounce_update_colors_callback)

        self._save_settings_timer = QTimer(self)
        self._save_settings_timer.setSingleShot(True)
        self._save_settings_timer.setInterval(500)  # Save 500ms after last change
        self._save_settings_timer.timeout.connect(self._debounce_save_settings_callback)

        self._hue_journey_timer = QTimer(self)
        self._hue_journey_timer.setSingleShot(True)
        self._hue_journey_timer.setInterval(120)  # Debounce rapid slider changes
        self._hue_journey_timer.timeout.connect(self._regenerate_hue_journey)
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

        self.destroyed.connect(self._on_destroyed)

    def _on_destroyed(self):
        """Stop all timers and disconnect signals on widget destruction."""
        for timer in (self._update_colors_timer, self._save_settings_timer,
                      self._hue_journey_timer):
            timer.stop()
            timer.timeout.disconnect()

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
        self.hue_shadow_slider.valueChanged.connect(self._schedule_hue_journey_regen)
        self.hue_bounce_slider.valueChanged.connect(self._schedule_hue_journey_regen)
        hsplit.addLayout(right, 1)

        layout.addLayout(hsplit)

        # Connect material property sliders
        for attr in ('roughness_slider', 'metallic_slider', 'sss_slider'):
            slider = getattr(self, attr, None)
            if slider:
                slider.valueChanged.connect(self._schedule_hue_journey_regen)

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

        material = MaterialProfile(
            roughness=getattr(self.app, 'surface_roughness', 0.5),
            metallic=getattr(self.app, 'metallic', 0.0),
            subsurface_scattering=getattr(self.app, 'subsurface_scattering', 0.0),
            ao_factor=getattr(self.app, 'ao_factor', 1.0),
        )
        colors = mix_strip_material(a, b, n, mode=self._mix_mode, material=material)

        pixmap = QPixmap(self._mix_strip_label.width(), 18)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing, False)

        cell_w = pixmap.width() / n
        for i, (r, g, bl) in enumerate(colors):
            painter.setBrush(QColor(int(r*255), int(g*255), int(bl*255)))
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

    def _schedule_hue_journey_regen(self):
        """Debounced wrapper — coalesces rapid slider changes."""
        self._hue_journey_timer.start()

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
                subsurface_scattering=self.app.subsurface_scattering,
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
            binding = self._capture_material_profile()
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
