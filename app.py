"""
Xen-Hue Application (Phase 4: Refactored Coordinator)

This is the main application controller that:
- Instantiates and coordinates the modular subsystems
- Acts as thin coordinator/delegation layer
- Maintains 100% backward-compatible public API
- Handles Krita integration (sync, notifications, etc.)
"""

from krita import (
    Krita,
    DockWidget,
    ManagedColor,
    Canvas
)
from .core import ApplicationState
from .core.state import SETTINGS_KEY, VERSION
from .compute import ColorEngine
from .core.utils import (
    get_color_idx,
    get_managed_color_comps,
    copy_managed_color,
)

try:
    from PyQt6.QtGui import QColor
except ImportError:
    from PyQt5.QtGui import QColor
from .core.utils import q_to_managed_color
import time as _time

# Re-export for backward compatibility
__all__ = ['App', 'SETTINGS_KEY', 'VERSION']


class App:
    """Main application class - thin coordinator.
    
    Delegates to:
    - ApplicationState: All state management
    - ColorEngine: Color computations
    """
    
    def __init__(self, dock_widget: DockWidget, current_color: ManagedColor = None, settings=None):
        # Create the state foundation
        self._state = ApplicationState(dock_widget, current_color, settings)
        
        # Create compute engines
        self._color_engine = ColorEngine(self._state)
        self._auto_mix_engine = None  # set by ColorManager after creation
    
    # ── State Properties (delegated) ────────────────────────────────────────
    
    @property
    def krita_instance(self):
        return self._state.krita_instance
    
    @property
    def main_light(self):
        return self._state.main_light
    
    @property
    def ambient_light(self):
        return self._state.ambient_light
    
    @property
    def bounce_intensity(self) -> float:
        return self._state.bounce_intensity
    
    @bounce_intensity.setter
    def bounce_intensity(self, value: float):
        self._state.bounce_intensity = value
    
    @property
    def surface_roughness(self) -> float:
        return self._state.surface_roughness
    
    @surface_roughness.setter
    def surface_roughness(self, value: float):
        self._state.surface_roughness = value
    
    @property
    def metallic(self) -> float:
        return self._state.metallic
    
    @metallic.setter
    def metallic(self, value: float):
        self._state.metallic = value
    
    @property
    def hue_shift_amount(self) -> float:
        return self._state.hue_shift_amount
    
    @hue_shift_amount.setter
    def hue_shift_amount(self, value: float):
        self._state.hue_shift_amount = value
    
    @property
    def hue_shift_warmth(self) -> float:
        return self._state.hue_shift_warmth
    
    @hue_shift_warmth.setter
    def hue_shift_warmth(self, value: float):
        self._state.hue_shift_warmth = value
    
    @property
    def subsurface_scattering(self) -> float:
        return self._state.subsurface_scattering
    
    @subsurface_scattering.setter
    def subsurface_scattering(self, value: float):
        self._state.subsurface_scattering = value
    
    @property
    def ao_factor(self) -> float:
        return self._state.ao_factor
    
    @ao_factor.setter
    def ao_factor(self, value: float):
        self._state.ao_factor = value

    @property
    def shadow_chroma_compression(self) -> float:
        return self._state.shadow_chroma_compression

    @shadow_chroma_compression.setter
    def shadow_chroma_compression(self, value: float):
        self._state.shadow_chroma_compression = value

    @property
    def highlight_expansion(self) -> float:
        return self._state.highlight_expansion

    @highlight_expansion.setter
    def highlight_expansion(self, value: float):
        self._state.highlight_expansion = value

    # ── Physical Lighting (delegated) ─────────────────────────────────────

    @property
    def ground_color(self) -> ManagedColor:
        return self._state.ground_color

    @ground_color.setter
    def ground_color(self, value: ManagedColor):
        self._state.ground_color = value

    @property
    def exposure_ev(self) -> float:
        return self._state.exposure_ev

    @exposure_ev.setter
    def exposure_ev(self, value: float):
        self._state.exposure_ev = value

    @property
    def ior(self) -> float:
        return self._state.ior

    @ior.setter
    def ior(self, value: float):
        self._state.ior = value

    @property
    def tonemap_mode(self) -> str:
        return self._state.tonemap_mode

    @tonemap_mode.setter
    def tonemap_mode(self, value: str):
        self._state.tonemap_mode = value

    @property
    def light_temp_k(self) -> float:
        return self._state.light_temp_k

    @light_temp_k.setter
    def light_temp_k(self, value: float):
        self._state.light_temp_k = value

    @property
    def light_tint(self) -> float:
        return self._state.light_tint

    @light_tint.setter
    def light_tint(self, value: float):
        self._state.light_tint = value

    @property
    def active_category(self) -> str:
        return self._state.active_category

    @active_category.setter
    def active_category(self, value: str):
        self._state.active_category = value

    @property
    def active_material_index(self) -> int:
        return self._state.active_material_index

    @active_material_index.setter
    def active_material_index(self, value: int):
        self._state.active_material_index = value

    def apply_material_preset(self, key: str):
        self._state.apply_material_preset(key)

    # ── Material v2 delegations ───────────────────────────────────────────────

    @property
    def material_is_dirty(self) -> bool:
        return self._state.material_is_dirty

    def mark_dirty(self):
        self._state.mark_dirty()

    def clear_dirty(self):
        self._state.clear_dirty()

    @property
    def favorite_materials(self) -> set:
        return self._state.favorite_materials

    def toggle_favorite(self, key: str):
        self._state.toggle_favorite(key)

    @property
    def recent_materials(self) -> list:
        return self._state.recent_materials

    def push_recent(self, key: str):
        self._state.push_recent(key)

    @property
    def last_material_per_category(self) -> dict:
        return self._state.last_material_per_category

    def set_last_material(self, category: str, key: str):
        self._state.set_last_material(category, key)

    def get_last_material(self, category: str) -> str:
        return self._state.get_last_material(category)

    @property
    def value_range_mode(self) -> str:
        return self._state.value_range_mode

    @value_range_mode.setter
    def value_range_mode(self, v: str):
        self._state.value_range_mode = v

    @property
    def value_colorize_enabled(self) -> bool:
        return self._state.value_colorize_enabled

    @value_colorize_enabled.setter
    def value_colorize_enabled(self, v: bool):
        self._state.value_colorize_enabled = v

    @property
    def value_colorize_sensitivity(self) -> int:
        return self._state.value_colorize_sensitivity

    @value_colorize_sensitivity.setter
    def value_colorize_sensitivity(self, v: int):
        self._state.value_colorize_sensitivity = v

    @property
    def value_colorize_layer_below(self) -> bool:
        return self._state.value_colorize_layer_below

    @value_colorize_layer_below.setter
    def value_colorize_layer_below(self, v: bool):
        self._state.value_colorize_layer_below = v

    @property
    def saved_colors(self):
        return self._state.saved_colors
    
    @property
    def local_colors(self) -> list:
        return self._state.local_colors
    
    @property
    def active_local_idx(self) -> int:
        return self._state.active_local_idx
    
    @property
    def active_local_color(self) -> ManagedColor:
        return self._state.active_local_color

    @property
    def active_local_srgb(self) -> tuple:
        return self._state.active_local_srgb
    
    @property
    def dock_widget(self) -> DockWidget:
        return self._state.dock_widget
    
    @property
    def canvas(self) -> Canvas:
        return self._state.canvas
    
    @property
    def contrast(self) -> float:
        return self._state.contrast
    
    @contrast.setter
    def contrast(self, value: float):
        self._state.contrast = value
    
    @property
    def value_range(self) -> tuple[float, float]:
        return self._state.value_range
    
    @value_range.setter
    def value_range(self, value: tuple[float, float]):
        self._state.value_range = value
    
    @property
    def color_to_match(self) -> ManagedColor:
        return self._state.color_to_match
    
    @color_to_match.setter
    def color_to_match(self, color: ManagedColor):
        self._state.color_to_match = color
    
    # ── Shortcut Properties ────────────────────────────────────────────────
    
    @property
    def shortcut_lock(self) -> str:
        return self._state.shortcut_lock
    
    @shortcut_lock.setter
    def shortcut_lock(self, value: str):
        self._state.shortcut_lock = value
    
    @property
    def shortcut_bind(self) -> str:
        return self._state.shortcut_bind
    
    @shortcut_bind.setter
    def shortcut_bind(self, value: str):
        self._state.shortcut_bind = value
    
    @property
    def shortcut_clear_bind(self) -> str:
        return self._state.shortcut_clear_bind
    
    @shortcut_clear_bind.setter
    def shortcut_clear_bind(self, value: str):
        self._state.shortcut_clear_bind = value
    
    @property
    def shortcut_add_local(self) -> str:
        return self._state.shortcut_add_local
    
    @shortcut_add_local.setter
    def shortcut_add_local(self, value: str):
        self._state.shortcut_add_local = value

    @property
    def shortcut_automix(self) -> str:
        return self._state.shortcut_automix

    @shortcut_automix.setter
    def shortcut_automix(self, value: str):
        self._state.shortcut_automix = value

    @property
    def shortcut_automix_smudge(self) -> str:
        return self._state.shortcut_automix_smudge

    @shortcut_automix_smudge.setter
    def shortcut_automix_smudge(self, value: str):
        self._state.shortcut_automix_smudge = value

    @property
    def shortcut_value_colorize(self) -> str:
        return self._state.shortcut_value_colorize

    @shortcut_value_colorize.setter
    def shortcut_value_colorize(self, value: str):
        self._state.shortcut_value_colorize = value

    # ── Auto-Mix Properties (delegated) ────────────────────────────────────

    @property
    def auto_mix_mode(self) -> str:
        return self._state.auto_mix_mode

    @auto_mix_mode.setter
    def auto_mix_mode(self, value: str):
        self._state.auto_mix_mode = value

    @property
    def auto_mix_enabled(self) -> bool:
        return self._state.auto_mix_enabled

    @auto_mix_enabled.setter
    def auto_mix_enabled(self, value: bool):
        self._state.auto_mix_enabled = value

    @property
    def auto_mix_quality(self) -> str:
        return self._state.auto_mix_quality

    @auto_mix_quality.setter
    def auto_mix_quality(self, value: str):
        self._state.auto_mix_quality = value

    @property
    def auto_mix_level(self) -> float:
        return self._state.auto_mix_level

    @auto_mix_level.setter
    def auto_mix_level(self, value: float):
        self._state.auto_mix_level = value

    @property
    def auto_mix_strength(self) -> int:
        return self._state.auto_mix_strength

    @auto_mix_strength.setter
    def auto_mix_strength(self, value: int):
        self._state.auto_mix_strength = value

    @property
    def auto_mix_radius(self) -> int:
        return self._state.auto_mix_radius

    @auto_mix_radius.setter
    def auto_mix_radius(self, value: int):
        self._state.auto_mix_radius = value

    @property
    def auto_mix_auto_radius(self) -> bool:
        return self._state.auto_mix_auto_radius

    @auto_mix_auto_radius.setter
    def auto_mix_auto_radius(self, value: bool):
        self._state.auto_mix_auto_radius = value

    # ── Local Color Management (delegated) ──────────────────────────────────
    
    def add_local_color(self, color: ManagedColor = None, binding=None) -> int:
        return self._state.add_local_color(color, binding)
    
    def remove_local_color(self, idx: int):
        self._state.remove_local_color(idx)

    def clear_all_local_colors(self):
        self._state.clear_all_local_colors()

    def clear_active_local(self):
        self._state.clear_active_local()

    def set_active_local(self, idx: int) -> bool:
        return self._state.set_active_local(idx)
    
    def bind_active_local(self, binding=None):
        self._state.bind_active_local(binding)
    
    def unbind_active_local(self):
        self._state.unbind_active_local()
    
    def get_active_local_binding(self):
        return self._state.get_active_local_binding()
    
    # ── Settings (delegated) ───────────────────────────────────────────────
    
    def save_settings(self):
        self._state.save_settings()

    def save_local_colors(self):
        self._state.save_local_colors()
    
    def load_settings(self):
        self._state.load_settings()
    
    def export_local_colors(self, file_path: str) -> bool:
        return self._state.export_local_colors(file_path)
    
    def import_local_colors(self, file_path: str) -> tuple:
        return self._state.import_local_colors(file_path)
    
    # ── Current Color (delegated) ──────────────────────────────────────────
    
    def current_color(self, comps: bool = False):
        return self._state.current_color(comps)
    
    def set_current_color(self, color: ManagedColor):
        self._state.set_current_color(color)
    
    # ── Color Computation (delegated to ColorEngine) ────────────────────────
    
    @property
    def current_color_mix(self) -> tuple:
        return self._color_engine.get_current_color_mix()
    
    # ── Krita Integration ──────────────────────────────────────────────────
    
    def foregroundColor(self) -> ManagedColor:
        canvas = self.canvas
        if canvas is not None:
            return canvas.view().foregroundColor()
        raise ValueError('no active canvas.')

    def intent_color(self) -> ManagedColor:
        """Return the artist's intended color, bypassing auto-mix paint contamination.
        
        When auto-mix is active, foregroundColor() returns the temporary paint_color.
        This method returns base_color_rgb instead, which is the artist's selected color.
        """
        engine = self._auto_mix_engine
        if engine is not None and (engine.enabled or engine.value_colorize) and engine.base_color_rgb is not None:
            r, g, b = engine.base_color_rgb
            canvas = self.canvas
            if canvas is not None:
                qc = QColor.fromRgbF(r / 255.0, g / 255.0, b / 255.0)
                return q_to_managed_color(canvas, qc)
        return self.foregroundColor()
    
    def sync(self):
        canvas = self.canvas
        if canvas is None or canvas.view() is None:
            return False

        old_managed = self._state.current_color()
        old_rgb = get_managed_color_comps(old_managed)[:3]

        THRESHOLD = 0.004
        color_changed = False

        intent = self.intent_color()
        intent_rgb = get_managed_color_comps(intent)[:3]
        dR = abs(intent_rgb[0] - old_rgb[0])
        dG = abs(intent_rgb[1] - old_rgb[1])
        dB = abs(intent_rgb[2] - old_rgb[2])
        if max(dR, dG, dB) > THRESHOLD:
            color_changed = True

        if self._state.auto_mix_enabled:
            try:
                actual = self.foregroundColor()
                actual_rgb = get_managed_color_comps(actual)[:3]
                dR = abs(actual_rgb[0] - old_rgb[0])
                dG = abs(actual_rgb[1] - old_rgb[1])
                dB = abs(actual_rgb[2] - old_rgb[2])
                if max(dR, dG, dB) > THRESHOLD:
                    color_changed = True
            except Exception:
                pass

        if self._state.active_local_idx >= 0:
            try:
                local_slot = self._state.local_colors[self._state.active_local_idx]
                if local_slot.color is not None:
                    lr, lg, lb, _ = get_managed_color_comps(local_slot.color)
                elif local_slot._raw_rgba is not None:
                    lr, lg, lb, _ = local_slot._raw_rgba
                else:
                    lr, lg, lb, _ = (0.5, 0.5, 0.5, 1.0)
                nr, ng, nb, _ = get_managed_color_comps(intent)
                changed = (
                    abs(lr - nr) > 0.004 or
                    abs(lg - ng) > 0.004 or
                    abs(lb - nb) > 0.004
                )
                if changed:
                    self._state.clear_active_local()
            except Exception:
                pass

        self.set_current_color(intent)
        return color_changed
    
    # ── Local Color Utilities ──────────────────────────────────────────────
    
    def try_remove_local_color(self, to_remove: ManagedColor):
        colors = self._state.saved_colors
        idx = get_color_idx(to_remove, colors)
        if idx == -1:
            raise ValueError("id not found in local_color list")
        if len(colors) > 1:
            colors[idx], colors[-1] = colors[-1], colors[idx]
        colors.pop()
    
    def try_set_foreground_color(self, color: ManagedColor):
        canvas = self.canvas
        if canvas is not None:
            canvas.view().setForeGroundColor(color)
        else:
            raise ValueError('No active canvas')
    
    def try_update_main_light(self) -> ManagedColor:
        managed_color = self.intent_color()
        self._state.main_light.color = managed_color
        self.save_settings()
        return managed_color
    
    def try_update_ambient_light(self) -> ManagedColor:
        managed_color = self.intent_color()
        self._state.ambient_light.color = managed_color
        self.save_settings()
        return managed_color

    def try_update_ground_light(self) -> ManagedColor:
        managed_color = self.intent_color()
        self._state.ground_color = managed_color
        self.save_settings()
        return managed_color
