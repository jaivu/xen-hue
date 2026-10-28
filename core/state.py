"""
Core application state management Layer.
Handles properties, local colors, settings persistence, and import/export.
"""

try:
    from PyQt6.QtGui import QColor
except ImportError:
    from PyQt5.QtGui import QColor

from krita import Krita, DockWidget, ManagedColor, Canvas
from .utils import (
    Light,
    q_to_managed_color,
    managed_to_q_color,
    get_managed_color_comps,
    set_managed_color_comps,
    copy_managed_color,
    get_color_idx
)
from .display_color import display_rgba
from .models import MaterialProfile, LocalColorSlot, MATERIAL_LIBRARY, get_material_profile
try:
    from ..compute.color_kernel import oklch_to_rgb, kelvin_to_rgb
except Exception:
    oklch_to_rgb = None
import json
import math
from collections import deque

SETTINGS_KEY = "xen_hue_pro"
VERSION = "2.0.0"
MAX_LOCAL_COLORS = 24


def _fmt_rgba(rgba):
    try:
        r, g, b, a = rgba
        return "#{:02X}{:02X}{:02X}".format(
            max(0, min(255, int(round(r * 255)))),
            max(0, min(255, int(round(g * 255)))),
            max(0, min(255, int(round(b * 255)))),
        )
    except Exception:
        return repr(rgba)


def auto_mix_allowed() -> bool:
    """True when the legacy auto-mix subsystem is enabled (XENHUE_AUTOMIX=1)."""
    import os
    return os.environ.get("XENHUE_AUTOMIX", "") == "1"


class ApplicationState:
    """Core application state and property management.
    
    Responsible for:
    - Application state initialization
    - All properties and their validation
    - Local color management (add/remove/bind)
    - Settings persistence (save/load)
    - Session import/export (.zpk files)
    """
    
    default_light_color   = QColor.fromRgbF(*kelvin_to_rgb(5500.0))
    default_ambient_color = QColor.fromRgb(184, 220, 255)
    default_ground_color  = QColor.fromRgb(0, 0, 0)  # legacy name: third/rim source
    
    def __init__(self, dock_widget: DockWidget, current_color: ManagedColor = None, settings=None):
        krita_instance = Krita.instance()
        notifier = krita_instance.notifier()
        notifier.setActive(True)

        self.__dock_widget    = dock_widget
        self.__krita_instance = krita_instance
        self._cached_canvas = None

        self.__current_color = current_color if current_color is not None else q_to_managed_color(
            self.canvas,
            QColor.fromRgbF(0.0, 0.0, 0.0, 1)
        )

        self.__main_light = Light(
            q_to_managed_color(self.canvas, self.default_light_color),
            0.70
        )
        self.__ambient_light = Light(
            q_to_managed_color(self.canvas, self.default_ambient_color),
            0.20
        )
        self.__ground_color = q_to_managed_color(
            self.canvas, self.default_ground_color
        )

        self.__color_to_match: ManagedColor = None
        self.__saved_colors     = []
        self.__local_colors: list[LocalColorSlot] = []
        self.__active_local_idx: int = -1
        self.__picked_srgb: tuple = None
        self.__contrast         = 1.0
        self.__value_range      = (0.0, 1.0)
        self.__bounce_intensity = 0.0  # legacy name: independent rim intensity
        self.__slot_profiles: dict = {}  # Maps slot index to color profile string

        # Material properties
        self.__surface_roughness = 0.5
        self.__metallic = 0.0
        self.__hue_journey_settings = "{}"
        self.__hue_shift_amount = 0.35
        self.__hue_shift_warmth = -0.2
        self.__hue_shift_grid_mode = 0  # 0=auto, 1=☀️, 2=●, 3=🌙

        # Advanced material properties
        self.__subsurface_scattering = 0.0
        # 0.40 = sunny-day shadow depth. AO is the fraction of ambient light that
        # still reaches the shadow side (amb_i * af * ao), so 1.0 meant "no
        # occlusion": a flat, fully filled shadow. At the shipped defaults
        # (Key 70% / Ambient 20% / reinhard / EV 2.32) the 12-step ramps span
        # 1.4-1.9 EV at AO 1.0 and 2.4-3.0 EV at 0.40, and R1 drops from
        # OKLab L 0.42-0.62 to 0.33-0.48. Nothing clips at either setting, so
        # this is a shadow-depth change, not an exposure change.
        self.__ao_factor = 0.40
        self.__atmospheric_depth = 0.0   # [0.0, 1.0] for atmospheric perspective
        self.__kl_mode = "local"

        # Physical lighting: exposure in EV stops (2^EV gain), IOR → dielectric
        # F0, tonemapper selection, and Kelvin temperature + tint for the key.
        self.__exposure_ev = 2.32          # ≈ LIGHT_EXPOSURE 5.0
        self.__ior = 1.5                   # F0 = 0.04
        self.__tonemap_mode = "reinhard"   # "reinhard" | "reinhard_lum" | "aces"
        self.__light_temp_k = 5500.0
        self.__light_tint = 0.0

        # Material v3: behavioral multipliers
        self.__shadow_chroma_compression = 1.0
        self.__highlight_expansion = 1.0

        # Material library state
        self.__active_category = "metals"
        self.__active_material_index = 0

        # Material v2: dirty / favorites / recent / category memory
        self.__material_is_dirty = False
        self.__favorite_materials: set = set()
        self.__recent_materials: deque = deque(maxlen=10)
        self.__last_material_per_category: dict = {}

        # Value range mode: "off" or "auto"
        self.__value_range_mode = "off"

        # Auto-mix state
        self.__auto_mix_mode = "off"  # "off", "dab"
        self.__auto_mix_radius = 0
        self.__auto_mix_quality = "medium"  # "low", "medium", "high", "ultra"
        self.__auto_mix_strength = 100  # 0-100, default 100
        self.__auto_mix_auto_radius = False

        # Value-preserving colorize: keep grayscale tonal value when coloring
        self.__value_colorize_enabled = False
        self.__value_colorize_sensitivity = 0  # 0-100 tonal contrast amplification
        self.__value_colorize_layer_below = False  # read source value from layer below active node

        # Shortcut settings
        self.__shortcut_lock = "Ctrl+L"
        self.__shortcut_bind = "Ctrl+B"
        self.__shortcut_clear_bind = "Ctrl+Shift+B"
        self.__shortcut_add_local = "Ctrl+P"
        self.__shortcut_automix = "Ctrl+M"
        self.__shortcut_automix_smudge = "Ctrl+Shift+M"
        self.__shortcut_value_colorize = "Ctrl+Shift+V"
        self.__shortcut_hud = "Ctrl+Shift+H"

        self.load_settings()
        self.repair()

        # ⚡ PERFORMANCE FIX #2: Cache for current_color_mix property
        self.__color_mix_cache = None
        self.__color_mix_cache_key = None

    # ── Properties ─────────────────────────────────────────────────────────────

    @property
    def krita_instance(self):
        return self.__krita_instance

    @property
    def main_light(self) -> Light:
        return self.__main_light

    @property
    def ambient_light(self) -> Light:
        return self.__ambient_light

    @property
    def bounce_intensity(self) -> float:
        return self.__bounce_intensity

    @bounce_intensity.setter
    def bounce_intensity(self, value: float):
        self.__bounce_intensity = max(0.0, min(1.0, value))

    @property
    def surface_roughness(self) -> float:
        return self.__surface_roughness

    @surface_roughness.setter
    def surface_roughness(self, value: float):
        self.__surface_roughness = max(0.0, min(1.0, value))

    @property
    def metallic(self) -> float:
        return self.__metallic

    @metallic.setter
    def metallic(self, value: float):
        self.__metallic = max(0.0, min(1.0, value))

    @property
    def hue_journey_settings(self) -> str:
        return self.__hue_journey_settings

    @hue_journey_settings.setter
    def hue_journey_settings(self, value: str):
        self.__hue_journey_settings = value

    @property
    def hue_shift_amount(self) -> float:
        return self.__hue_shift_amount

    @hue_shift_amount.setter
    def hue_shift_amount(self, value: float):
        self.__hue_shift_amount = max(0.0, min(1.0, value))

    @property
    def hue_shift_warmth(self) -> float:
        return self.__hue_shift_warmth

    @hue_shift_warmth.setter
    def hue_shift_warmth(self, value: float):
        self.__hue_shift_warmth = max(-1.0, min(1.0, value))

    @property
    def hue_shift_grid_mode(self) -> int:
        """Hue shift grid mode: 0=auto, 1=☀️ warm→cool, 2=● neutral, 3=🌙 cool→warm"""
        return self.__hue_shift_grid_mode

    @hue_shift_grid_mode.setter
    def hue_shift_grid_mode(self, value: int):
        self.__hue_shift_grid_mode = max(0, min(3, int(value)))

    @property
    def subsurface_scattering(self) -> float:
        return self.__subsurface_scattering

    @subsurface_scattering.setter
    def subsurface_scattering(self, value: float):
        self.__subsurface_scattering = max(0.0, min(1.0, value))

    @property
    def ao_factor(self) -> float:
        return self.__ao_factor

    @ao_factor.setter
    def ao_factor(self, value: float):
        self.__ao_factor = max(0.0, min(1.0, value))

    @property
    def kl_mode(self) -> str:
        return self.__kl_mode

    @kl_mode.setter
    def kl_mode(self, value: str):
        self.__kl_mode = "ao" if value == "ao" else "local"

    @property
    def atmospheric_depth(self) -> float:
        return self.__atmospheric_depth

    @atmospheric_depth.setter
    def atmospheric_depth(self, value: float):
        self.__atmospheric_depth = max(0.0, min(1.0, value))

    @property
    def ground_color(self) -> ManagedColor:
        return self.__ground_color

    @ground_color.setter
    def ground_color(self, value: ManagedColor):
        self.__ground_color = value

    @property
    def exposure_ev(self) -> float:
        return self.__exposure_ev

    @exposure_ev.setter
    def exposure_ev(self, value: float):
        self.__exposure_ev = max(-6.0, min(6.0, float(value)))

    @property
    def ior(self) -> float:
        return self.__ior

    @ior.setter
    def ior(self, value: float):
        self.__ior = max(1.0, min(2.5, float(value)))

    @property
    def tonemap_mode(self) -> str:
        return self.__tonemap_mode

    @tonemap_mode.setter
    def tonemap_mode(self, value: str):
        self.__tonemap_mode = value if value in ("reinhard", "reinhard_lum", "aces") else "reinhard"

    @property
    def light_temp_k(self) -> float:
        return self.__light_temp_k

    @light_temp_k.setter
    def light_temp_k(self, value: float):
        self.__light_temp_k = max(1000.0, min(20000.0, float(value)))

    @property
    def light_tint(self) -> float:
        return self.__light_tint

    @light_tint.setter
    def light_tint(self, value: float):
        self.__light_tint = max(-1.0, min(1.0, float(value)))

    @property
    def shadow_chroma_compression(self) -> float:
        return self.__shadow_chroma_compression

    @shadow_chroma_compression.setter
    def shadow_chroma_compression(self, value: float):
        self.__shadow_chroma_compression = max(0.0, min(2.0, value))

    @property
    def highlight_expansion(self) -> float:
        return self.__highlight_expansion

    @highlight_expansion.setter
    def highlight_expansion(self, value: float):
        self.__highlight_expansion = max(0.0, min(2.0, value))

    @property
    def active_category(self) -> str:
        return self.__active_category

    @active_category.setter
    def active_category(self, value: str):
        if value in MATERIAL_LIBRARY:
            self.__active_category = value

    @property
    def active_material_index(self) -> int:
        return self.__active_material_index

    @active_material_index.setter
    def active_material_index(self, value: int):
        cat = MATERIAL_LIBRARY.get(self.__active_category, [])
        max_idx = max(0, len(cat) - 1)
        self.__active_material_index = max(0, min(value, max_idx))

    # ── Material v2: dirty / favorites / recent / category memory ─────────────

    @property
    def material_is_dirty(self) -> bool:
        return self.__material_is_dirty

    @property
    def favorite_materials(self) -> set:
        return self.__favorite_materials

    @property
    def recent_materials(self) -> list:
        return list(self.__recent_materials)

    @property
    def last_material_per_category(self) -> dict:
        return self.__last_material_per_category

    def mark_dirty(self):
        """Mark that sliders have been tweaked away from a preset."""
        self.__material_is_dirty = True

    def clear_dirty(self):
        """Reset dirty flag (called when a preset is freshly applied)."""
        self.__material_is_dirty = False

    def toggle_favorite(self, key: str):
        """Add or remove a material from favorites."""
        if key in self.__favorite_materials:
            self.__favorite_materials.discard(key)
        else:
            self.__favorite_materials.add(key)

    def push_recent(self, key: str):
        """Record a material as recently used (most-recent-first, max 10)."""
        try:
            self.__recent_materials.remove(key)
        except KeyError:
            pass
        self.__recent_materials.appendleft(key)

    def set_last_material(self, category: str, key: str):
        """Remember last-used material per category."""
        self.__last_material_per_category[category] = key

    def get_last_material(self, category: str) -> str:
        """Get last-used material key for a category, or '' if none."""
        return self.__last_material_per_category.get(category, "")

    def apply_material_preset(self, key: str):
        """Apply a material preset by key. Sets all 8 material properties,
        pushes to recent list, clears dirty, records category memory."""
        profile = get_material_profile(key)
        self.__surface_roughness = profile.roughness
        self.__metallic = profile.metallic
        self.__subsurface_scattering = profile.subsurface_scattering
        self.__ao_factor = profile.ao_factor
        self.__hue_shift_amount = profile.hue_shift_amount
        self.__hue_shift_warmth = profile.hue_shift_warmth
        self.__shadow_chroma_compression = profile.shadow_chroma_compression
        self.__highlight_expansion = profile.highlight_expansion
        self.__material_is_dirty = False
        self.__recent_materials.remove(key) if key in self.__recent_materials else None
        self.__recent_materials.appendleft(key)
        self.__last_material_per_category[self.__active_category] = key

    @staticmethod
    def blend_materials(profile_a: MaterialProfile, profile_b: MaterialProfile,
                        t: float) -> MaterialProfile:
        """Linearly interpolate two material profiles (t in 0..1)."""
        t = max(0.0, min(1.0, t))
        u = 1.0 - t
        return MaterialProfile(
            roughness=u * profile_a.roughness + t * profile_b.roughness,
            metallic=u * profile_a.metallic + t * profile_b.metallic,
            subsurface_scattering=u * profile_a.subsurface_scattering + t * profile_b.subsurface_scattering,
            ao_factor=u * profile_a.ao_factor + t * profile_b.ao_factor,
            hue_shift_amount=u * profile_a.hue_shift_amount + t * profile_b.hue_shift_amount,
            hue_shift_warmth=u * profile_a.hue_shift_warmth + t * profile_b.hue_shift_warmth,
            shadow_chroma_compression=u * profile_a.shadow_chroma_compression + t * profile_b.shadow_chroma_compression,
            highlight_expansion=u * profile_a.highlight_expansion + t * profile_b.highlight_expansion,
        )

    @property
    def value_range_mode(self) -> str:
        return self.__value_range_mode

    @value_range_mode.setter
    def value_range_mode(self, v: str):
        self.__value_range_mode = "auto" if v == "auto" else "off"

    @property
    def value_colorize_enabled(self) -> bool:
        return self.__value_colorize_enabled

    @value_colorize_enabled.setter
    def value_colorize_enabled(self, v: bool):
        self.__value_colorize_enabled = bool(v)

    @property
    def value_colorize_sensitivity(self) -> int:
        return self.__value_colorize_sensitivity

    @value_colorize_sensitivity.setter
    def value_colorize_sensitivity(self, v: int):
        self.__value_colorize_sensitivity = max(0, min(100, int(v)))

    @property
    def value_colorize_layer_below(self) -> bool:
        return self.__value_colorize_layer_below

    @value_colorize_layer_below.setter
    def value_colorize_layer_below(self, v: bool):
        self.__value_colorize_layer_below = bool(v)

    @property
    def saved_colors(self):
        return self.__saved_colors

    @property
    def local_colors(self) -> list:
        return self.__local_colors

    @property
    def active_local_idx(self) -> int:
        return self.__active_local_idx

    @property
    def active_local_color(self) -> ManagedColor:
        if self.__active_local_idx >= 0 and self.__active_local_idx < len(self.__local_colors):
            return self.__local_colors[self.__active_local_idx].color
        return self.__current_color

    @property
    def active_local_srgb(self) -> tuple:
        """Return (r, g, b, a) in sRGB from _raw_rgba, avoiding ManagedColor
        round-trip through canvas color space that causes drift on restart."""
        if self.__active_local_idx >= 0 and self.__active_local_idx < len(self.__local_colors):
            slot = self.__local_colors[self.__active_local_idx]
            if slot._raw_rgba is not None:
                try:
                    from .debug import debug_log
                    debug_log(
                        "[MIX BASE]", self.__active_local_idx,
                        "hex=", _fmt_rgba(slot._raw_rgba),
                    )
                except Exception:
                    pass
                return slot._raw_rgba
            if slot.color is not None and self.canvas is not None:
                try:
                    qc = managed_to_q_color(self.canvas, slot.color)
                    return (qc.redF(), qc.greenF(), qc.blueF(), 1.0)
                except Exception:
                    pass
            if slot.color is not None:
                return display_rgba(slot.color, self.canvas)
        if self.__picked_srgb is not None:
            try:
                from .debug import debug_log
                debug_log("[MIX BASE]", "picked",
                          "hex=", _fmt_rgba(self.__picked_srgb))
            except Exception:
                pass
            return self.__picked_srgb
        return display_rgba(self.__current_color, self.canvas)

    def set_picked_srgb(self, rgba):
        """Store the canonical display-sRGB of the last canvas/FG pick so the
        4-color pipeline bases off the same value the chips show (the canvas
        returns linear/colorspace components that would otherwise darken the
        COLOR SWATCHES / V1-V7 / P1-P7 / hue grid chips)."""
        self.__picked_srgb = tuple(rgba) if rgba is not None else None

    @property
    def picked_srgb(self) -> tuple:
        return self.__picked_srgb

    @property
    def dock_widget(self) -> DockWidget:
        return self.__dock_widget

    @property
    def canvas(self) -> Canvas:
        dock = self.__dock_widget
        canvas = dock.canvas() if dock is not None else None
        if canvas is not self._cached_canvas:
            self._cached_canvas = canvas
        return self._cached_canvas

    @property
    def contrast(self) -> float:
        return self.__contrast

    @contrast.setter
    def contrast(self, value: float):
        self.__contrast = value

    @property
    def value_range(self) -> tuple[float, float]:
        return self.__value_range

    @value_range.setter
    def value_range(self, value: tuple[float, float]):
        self.__value_range = value

    @property
    def color_to_match(self) -> ManagedColor:
        return self.__color_to_match

    @color_to_match.setter
    def color_to_match(self, color: ManagedColor):
        self.__color_to_match = color

    # ── Shortcut Properties ────────────────────────────────────────────────────

    @property
    def shortcut_lock(self) -> str:
        return self.__shortcut_lock

    @shortcut_lock.setter
    def shortcut_lock(self, value: str):
        self.__shortcut_lock = value

    @property
    def shortcut_bind(self) -> str:
        return self.__shortcut_bind

    @shortcut_bind.setter
    def shortcut_bind(self, value: str):
        self.__shortcut_bind = value

    @property
    def shortcut_clear_bind(self) -> str:
        return self.__shortcut_clear_bind

    @shortcut_clear_bind.setter
    def shortcut_clear_bind(self, value: str):
        self.__shortcut_clear_bind = value

    @property
    def shortcut_add_local(self) -> str:
        return self.__shortcut_add_local

    @shortcut_add_local.setter
    def shortcut_add_local(self, value: str):
        self.__shortcut_add_local = value

    @property
    def shortcut_automix(self) -> str:
        return self.__shortcut_automix

    @shortcut_automix.setter
    def shortcut_automix(self, value: str):
        self.__shortcut_automix = value

    @property
    def shortcut_automix_smudge(self) -> str:
        return self.__shortcut_automix_smudge

    @shortcut_automix_smudge.setter
    def shortcut_automix_smudge(self, value: str):
        self.__shortcut_automix_smudge = value

    @property
    def shortcut_value_colorize(self) -> str:
        return self.__shortcut_value_colorize

    @shortcut_value_colorize.setter
    def shortcut_value_colorize(self, value: str):
        self.__shortcut_value_colorize = value

    @property
    def shortcut_hud(self) -> str:
        return self.__shortcut_hud

    @shortcut_hud.setter
    def shortcut_hud(self, value: str):
        self.__shortcut_hud = value

    # ── Auto-mix properties ────────────────────────────────────────────────────

    @property
    def auto_mix_mode(self) -> str:
        return self.__auto_mix_mode

    @auto_mix_mode.setter
    def auto_mix_mode(self, value: str):
        if value in ("off", "dab"):
            self.__auto_mix_mode = value

    @property
    def auto_mix_enabled(self) -> bool:
        return self.__auto_mix_mode != "off"

    @auto_mix_enabled.setter
    def auto_mix_enabled(self, value: bool):
        if value and self.__auto_mix_mode == "off":
            self.__auto_mix_mode = "dab"
        elif not value:
            self.__auto_mix_mode = "off"

    @property
    def auto_mix_quality(self) -> str:
        return self.__auto_mix_quality

    @auto_mix_quality.setter
    def auto_mix_quality(self, value: str):
        if value in ("low", "medium", "high", "ultra"):
            self.__auto_mix_quality = value

    @property
    def auto_mix_radius(self) -> int:
        return self.__auto_mix_radius

    @auto_mix_radius.setter
    def auto_mix_radius(self, value: int):
        self.__auto_mix_radius = max(0, int(value))

    @property
    def auto_mix_strength(self) -> int:
        return self.__auto_mix_strength

    @auto_mix_strength.setter
    def auto_mix_strength(self, value: int):
        self.__auto_mix_strength = max(0, min(100, int(value)))

    @property
    def auto_mix_auto_radius(self) -> bool:
        return self.__auto_mix_auto_radius

    @auto_mix_auto_radius.setter
    def auto_mix_auto_radius(self, value: bool):
        self.__auto_mix_auto_radius = bool(value)

    # ── Local color slots ───────────────────────────────────────────────────────

    def add_local_color(self, color: ManagedColor = None, binding: MaterialProfile = None, oklch: tuple = None, raw_rgba: tuple = None) -> int:
        if len(self.__local_colors) >= MAX_LOCAL_COLORS:
            raise ValueError("Max 24 local colors")
        if color is None:
            color = copy_managed_color(self.__current_color)
        profile_str = ""
        if raw_rgba is None:
            try:
                raw_rgba = display_rgba(color, self.canvas)
                doc = Krita.instance().activeDocument()
                if doc is not None:
                    profile_str = doc.colorProfile() or ""
            except Exception:
                pass
        
        # Generate warm/cool variants for temperature bias
        warm_variant = None
        cool_variant = None
        if raw_rgba is not None:
            try:
                from .models import generate_warm_cool_variants
                warm_variant, cool_variant = generate_warm_cool_variants(raw_rgba)
            except Exception:
                pass
        
        slot = LocalColorSlot(color, binding, raw_rgba=raw_rgba, oklch=oklch,
                             warm_variant=warm_variant, cool_variant=cool_variant)
        self.__local_colors.append(slot)
        new_idx = len(self.__local_colors) - 1
        self.__slot_profiles[new_idx] = profile_str
        self.__active_local_idx = new_idx
        try:
            from .debug import debug_log
            debug_log(
                "[STATE ADD]", new_idx, "raw=", slot._raw_rgba is not None,
                "rgba=", tuple(round(x, 4) for x in slot._raw_rgba) if slot._raw_rgba else None,
                "oklch=", slot.oklch is not None,
                "warm=", warm_variant is not None, "cool=", cool_variant is not None,
            )
        except Exception:
            pass
        return self.__active_local_idx

    def remove_local_color(self, idx: int):
        if 0 <= idx < len(self.__local_colors):
            previous_active = self.__active_local_idx
            self.__local_colors.pop(idx)
            if idx in self.__slot_profiles:
                del self.__slot_profiles[idx]
            new_profiles = {}
            for i, slot_idx in enumerate(sorted(self.__slot_profiles.keys())):
                if slot_idx > idx:
                    new_profiles[slot_idx - 1] = self.__slot_profiles[slot_idx]
                else:
                    new_profiles[slot_idx] = self.__slot_profiles[slot_idx]
            self.__slot_profiles = new_profiles
            if not self.__local_colors:
                self.__active_local_idx = -1
            elif previous_active == idx:
                self.set_active_local(min(idx, len(self.__local_colors) - 1))
            elif previous_active > idx:
                self.__active_local_idx = previous_active - 1

    def clear_all_local_colors(self):
        self.__local_colors.clear()
        self.__slot_profiles.clear()
        self.__active_local_idx = -1

    def clear_active_local(self):
        """Reset active local index to -1 (no selection)."""
        self.__active_local_idx = -1

    def set_active_local(self, idx: int) -> bool:
        if idx < 0 or idx >= len(self.__local_colors):
            self.__active_local_idx = -1
            return False
        self.__active_local_idx = idx
        slot = self.__local_colors[idx]
        if slot.has_binding():
            self._apply_binding_silent(slot.material)
            return True
        return False

    def _apply_binding_silent(self, binding: MaterialProfile):
        self.__surface_roughness = binding.roughness
        self.__metallic = binding.metallic
        self.__subsurface_scattering = binding.subsurface_scattering
        self.__ao_factor = binding.ao_factor
        self.__hue_shift_amount = binding.hue_shift_amount
        self.__hue_shift_warmth = binding.hue_shift_warmth
        self.__shadow_chroma_compression = binding.shadow_chroma_compression
        self.__highlight_expansion = binding.highlight_expansion

    def bind_active_local(self, binding: MaterialProfile = None):
        if self.__active_local_idx < 0:
            raise ValueError("No active local color selected")
        if self.__active_local_idx >= len(self.__local_colors):
            raise ValueError("Active local index out of bounds")
        if binding is None:
            # Determine base_material from current PBR settings
            if self.__metallic > 0.5:
                base_material = "metal"
            elif self.__subsurface_scattering > 0.3:
                base_material = "skin"
            elif self.__surface_roughness > 0.6:
                base_material = "fabric"
            else:
                base_material = "skin"

            binding = MaterialProfile(
                roughness=self.__surface_roughness,
                metallic=self.__metallic,
                subsurface_scattering=self.__subsurface_scattering,
                ao_factor=self.__ao_factor,
                hue_shift_amount=self.__hue_shift_amount,
                hue_shift_warmth=self.__hue_shift_warmth,
                shadow_chroma_compression=self.__shadow_chroma_compression,
                highlight_expansion=self.__highlight_expansion,
            )
        slot = self.__local_colors[self.__active_local_idx]
        slot.material = binding

    def unbind_active_local(self):
        if self.__active_local_idx < 0:
            raise ValueError("No active local color selected")
        if self.__active_local_idx >= len(self.__local_colors):
            raise ValueError("Active local index out of bounds")
        slot = self.__local_colors[self.__active_local_idx]
        slot.material = None

    def get_active_local_binding(self) -> MaterialProfile:
        if self.__active_local_idx < 0:
            return None
        if self.__active_local_idx >= len(self.__local_colors):
            return None
        return self.__local_colors[self.__active_local_idx].material

    # ── Settings ────────────────────────────────────────────────────────────────

    def _migrate_legacy_preset(self):
        """Map old 7-button state to new category + material index."""
        OLD_TO_NEW = {
            "cloth": ("cloth", 0),
            "skin":  ("skin", 1),
            "plastic": ("plastic", 0),
            "metal": ("metals", 0),
            "glass": ("glass", 0),
            "wax":   ("organic", 1),
            "leaf":  ("organic", 0),
        }
        r = self.__surface_roughness
        m = self.__metallic
        s = self.__subsurface_scattering
        OLD_PRESETS = {
            "cloth": (0.0, 0.80, 0.0),
            "skin": (0.0, 0.60, 0.35),
            "plastic": (0.0, 0.45, 0.0),
            "metal": (1.0, 0.35, 0.0),
            "glass": (0.0, 0.05, 0.0),
            "wax": (0.0, 0.40, 0.60),
            "leaf": (0.0, 0.70, 0.45),
        }
        best_key = "cloth"
        best_dist = float("inf")
        for key, (pm, pr, ps) in OLD_PRESETS.items():
            dist = (m - pm) ** 2 + (r - pr) ** 2 + (s - ps) ** 2
            if dist < best_dist:
                best_dist = dist
                best_key = key
        cat, idx = OLD_TO_NEW.get(best_key, ("metals", 0))
        self.__active_category = cat
        self.__active_material_index = idx

    def save_settings(self):
        k = self.__krita_instance
        try:
            kr, kg, kb, _ = display_rgba(self.__main_light.color, self.canvas)
            k.writeSetting(SETTINGS_KEY, "key_r", str(kr))
            k.writeSetting(SETTINGS_KEY, "key_g", str(kg))
            k.writeSetting(SETTINGS_KEY, "key_b", str(kb))
            k.writeSetting(SETTINGS_KEY, "key_i", str(self.__main_light.intensity))
            ar, ag, ab, _ = display_rgba(self.__ambient_light.color, self.canvas)
            k.writeSetting(SETTINGS_KEY, "amb_r", str(ar))
            k.writeSetting(SETTINGS_KEY, "amb_g", str(ag))
            k.writeSetting(SETTINGS_KEY, "amb_b", str(ab))
            k.writeSetting(SETTINGS_KEY, "amb_i", str(self.__ambient_light.intensity))
            k.writeSetting(SETTINGS_KEY, "rim_i_v1", str(self.__bounce_intensity))
            gr, gg, gb, _ = display_rgba(self.__ground_color, self.canvas)
            k.writeSetting(SETTINGS_KEY, "rim_r_v1", str(gr))
            k.writeSetting(SETTINGS_KEY, "rim_g_v1", str(gg))
            k.writeSetting(SETTINGS_KEY, "rim_b_v1", str(gb))
            k.writeSetting(SETTINGS_KEY, "exposure_ev", str(self.__exposure_ev))
            k.writeSetting(SETTINGS_KEY, "ior", str(self.__ior))
            k.writeSetting(SETTINGS_KEY, "tonemap_mode", self.__tonemap_mode)
            k.writeSetting(SETTINGS_KEY, "light_temp_k", str(self.__light_temp_k))
            k.writeSetting(SETTINGS_KEY, "light_tint", str(self.__light_tint))
            k.writeSetting(SETTINGS_KEY, "roughness", str(self.__surface_roughness))
            k.writeSetting(SETTINGS_KEY, "metallic", str(self.__metallic))
            k.writeSetting(SETTINGS_KEY, "hue_journey", self.__hue_journey_settings)
            k.writeSetting(SETTINGS_KEY, "hue_shift_amt", str(self.__hue_shift_amount))
            k.writeSetting(SETTINGS_KEY, "hue_shift_warm", str(self.__hue_shift_warmth))
            k.writeSetting(SETTINGS_KEY, "hue_shift_grid_mode", str(self.__hue_shift_grid_mode))
            k.writeSetting(SETTINGS_KEY, "sss", str(self.__subsurface_scattering))
            k.writeSetting(SETTINGS_KEY, "ao", str(self.__ao_factor))
            k.writeSetting(SETTINGS_KEY, "atmospheric_depth", str(self.__atmospheric_depth))
            k.writeSetting(SETTINGS_KEY, "kl_mode", self.__kl_mode)
            k.writeSetting(SETTINGS_KEY, "shadow_chroma_comp", str(self.__shadow_chroma_compression))
            k.writeSetting(SETTINGS_KEY, "highlight_exp", str(self.__highlight_expansion))
            k.writeSetting(SETTINGS_KEY, "value_range_mode", self.__value_range_mode)
            k.writeSetting(SETTINGS_KEY, "value_colorize_enabled", "1" if self.__value_colorize_enabled else "0")
            k.writeSetting(SETTINGS_KEY, "value_colorize_sensitivity_v2", str(self.__value_colorize_sensitivity))
            k.writeSetting(SETTINGS_KEY, "value_colorize_layer_below", "1" if self.__value_colorize_layer_below else "0")
            k.writeSetting(SETTINGS_KEY, "active_category", self.__active_category)
            k.writeSetting(SETTINGS_KEY, "active_material_index", str(self.__active_material_index))

            # Material v2 persistence
            k.writeSetting(SETTINGS_KEY, "favorite_materials", json.dumps(sorted(self.__favorite_materials)))
            k.writeSetting(SETTINGS_KEY, "recent_materials", json.dumps(list(self.__recent_materials)))
            k.writeSetting(SETTINGS_KEY, "last_material_per_category", json.dumps(self.__last_material_per_category))

            # Save shortcuts
            k.writeSetting(SETTINGS_KEY, "shortcut_lock", self.__shortcut_lock)
            k.writeSetting(SETTINGS_KEY, "shortcut_bind", self.__shortcut_bind)
            k.writeSetting(SETTINGS_KEY, "shortcut_clear_bind", self.__shortcut_clear_bind)
            k.writeSetting(SETTINGS_KEY, "shortcut_add_local", self.__shortcut_add_local)
            k.writeSetting(SETTINGS_KEY, "shortcut_automix", self.__shortcut_automix)
            k.writeSetting(SETTINGS_KEY, "shortcut_automix_smudge", self.__shortcut_automix_smudge)
            k.writeSetting(SETTINGS_KEY, "shortcut_value_colorize", self.__shortcut_value_colorize)
            k.writeSetting(SETTINGS_KEY, "shortcut_hud", self.__shortcut_hud)

            # Save UI state
            k.writeSetting(SETTINGS_KEY, "contrast", str(self.__contrast))
            k.writeSetting(SETTINGS_KEY, "value_range_min", str(self.__value_range[0]))
            k.writeSetting(SETTINGS_KEY, "value_range_max", str(self.__value_range[1]))
            k.writeSetting(SETTINGS_KEY, "active_local_idx", str(self.__active_local_idx))
            # Auto-mix persistence
            k.writeSetting(SETTINGS_KEY, "auto_mix_mode", self.__auto_mix_mode)
            k.writeSetting(SETTINGS_KEY, "auto_mix_radius", str(self.__auto_mix_radius))
            k.writeSetting(SETTINGS_KEY, "auto_mix_quality", self.__auto_mix_quality)
            k.writeSetting(SETTINGS_KEY, "auto_mix_strength", str(self.__auto_mix_strength))
            k.writeSetting(SETTINGS_KEY, "auto_mix_auto_radius", str(self.__auto_mix_auto_radius))

        except Exception:
            pass

    def save_local_colors(self):
        """Save local colors + bindings only when they actually change."""
        k = self.__krita_instance
        try:
            k.writeSetting(SETTINGS_KEY, "local_colors_count", str(len(self.__local_colors)))
            for idx, slot in enumerate(self.__local_colors):
                try:
                    if slot._raw_rgba is not None:
                        r, g, b, a = slot._raw_rgba
                    elif slot.color is not None and self.canvas is not None:
                        qc = managed_to_q_color(self.canvas, slot.color)
                        r, g, b, a = qc.redF(), qc.greenF(), qc.blueF(), 1.0
                    elif slot.color is not None:
                        r, g, b, a = display_rgba(slot.color, self.canvas)
                    else:
                        continue
                    k.writeSetting(SETTINGS_KEY, f"local_color_{idx}_r", str(r))
                    k.writeSetting(SETTINGS_KEY, f"local_color_{idx}_g", str(g))
                    k.writeSetting(SETTINGS_KEY, f"local_color_{idx}_b", str(b))
                    k.writeSetting(SETTINGS_KEY, f"local_color_{idx}_a", str(a))
                    if slot.has_binding():
                        k.writeSetting(SETTINGS_KEY, f"local_color_{idx}_binding", json.dumps(slot.material.to_dict()))
                    else:
                        k.writeSetting(SETTINGS_KEY, f"local_color_{idx}_binding", "")
                    profile_str = self.__slot_profiles.get(idx, "")
                    k.writeSetting(SETTINGS_KEY, f"local_color_{idx}_profile", profile_str)
                    oklch_str = ""
                    if slot.oklch is not None:
                        try:
                            oklch_str = json.dumps([float(x) for x in slot.oklch])
                        except Exception:
                            oklch_str = ""
                    k.writeSetting(SETTINGS_KEY, f"local_color_{idx}_oklch", oklch_str)
                    try:
                        from .debug import debug_log
                        debug_log(
                            "[STATE SAVE]", idx, "hex=", _fmt_rgba((r, g, b, a)),
                            "oklch=", oklch_str,
                        )
                    except Exception:
                        pass
                except Exception:
                    pass
        except Exception:
            pass

    def load_settings(self):
        k = self.__krita_instance
        try:
            dl = self.default_light_color
            da = self.default_ambient_color
            kr    = float(k.readSetting(SETTINGS_KEY, "key_r", str(dl.redF())))
            kg    = float(k.readSetting(SETTINGS_KEY, "key_g", str(dl.greenF())))
            kb    = float(k.readSetting(SETTINGS_KEY, "key_b", str(dl.blueF())))
            key_i = float(k.readSetting(SETTINGS_KEY, "key_i", "0.70"))
            ar    = float(k.readSetting(SETTINGS_KEY, "amb_r", str(da.redF())))
            ag    = float(k.readSetting(SETTINGS_KEY, "amb_g", str(da.greenF())))
            ab    = float(k.readSetting(SETTINGS_KEY, "amb_b", str(da.blueF())))
            amb_i = float(k.readSetting(SETTINGS_KEY, "amb_i", "0.20"))
            self.bounce_intensity = float(k.readSetting(SETTINGS_KEY, "rim_i_v1", "0.0"))
            gr = float(k.readSetting(SETTINGS_KEY, "rim_r_v1", str(self.default_ground_color.redF())))
            gg = float(k.readSetting(SETTINGS_KEY, "rim_g_v1", str(self.default_ground_color.greenF())))
            gb = float(k.readSetting(SETTINGS_KEY, "rim_b_v1", str(self.default_ground_color.blueF())))
            self.__exposure_ev = max(-6.0, min(6.0, float(k.readSetting(SETTINGS_KEY, "exposure_ev", "2.32"))))
            self.__ior = max(1.0, min(2.5, float(k.readSetting(SETTINGS_KEY, "ior", "1.5"))))
            _tm = k.readSetting(SETTINGS_KEY, "tonemap_mode", "reinhard")
            self.__tonemap_mode = _tm if _tm in ("reinhard", "reinhard_lum", "aces") else "reinhard"
            self.__light_temp_k = max(1000.0, min(20000.0, float(k.readSetting(SETTINGS_KEY, "light_temp_k", "5500.0"))))
            self.__light_tint = max(-1.0, min(1.0, float(k.readSetting(SETTINGS_KEY, "light_tint", "0.0"))))
            self.__surface_roughness = float(k.readSetting(SETTINGS_KEY, "roughness", "0.5"))
            self.__metallic = float(k.readSetting(SETTINGS_KEY, "metallic", "0.0"))
            self.__hue_journey_settings = k.readSetting(SETTINGS_KEY, "hue_journey", "{}")
            self.__hue_shift_amount = float(k.readSetting(SETTINGS_KEY, "hue_shift_amt", "0.35"))
            self.__hue_shift_warmth = float(k.readSetting(SETTINGS_KEY, "hue_shift_warm", "-0.2"))
            self.__hue_shift_grid_mode = int(k.readSetting(SETTINGS_KEY, "hue_shift_grid_mode", "0"))
            self.__subsurface_scattering = float(k.readSetting(SETTINGS_KEY, "sss", "0.0"))
            self.__ao_factor = float(k.readSetting(SETTINGS_KEY, "ao", "0.40"))
            self.__atmospheric_depth = max(0.0, min(1.0, float(k.readSetting(SETTINGS_KEY, "atmospheric_depth", "0.0"))))
            self.__kl_mode = k.readSetting(SETTINGS_KEY, "kl_mode", "local")
            self.__shadow_chroma_compression = float(k.readSetting(SETTINGS_KEY, "shadow_chroma_comp", "1.0"))
            self.__highlight_expansion = float(k.readSetting(SETTINGS_KEY, "highlight_exp", "1.0"))
            self.__value_range_mode = k.readSetting(SETTINGS_KEY, "value_range_mode", "off")
            if self.__value_range_mode not in ("off", "auto"):
                self.__value_range_mode = "off"
            self.__value_colorize_enabled = k.readSetting(SETTINGS_KEY, "value_colorize_enabled", "0") == "1"
            self.__value_colorize_sensitivity = max(0, min(100, int(k.readSetting(SETTINGS_KEY, "value_colorize_sensitivity_v2", "0"))))
            self.__value_colorize_layer_below = k.readSetting(SETTINGS_KEY, "value_colorize_layer_below", "0") == "1"

            # Load material library state
            loaded_cat = k.readSetting(SETTINGS_KEY, "active_category", "")
            if loaded_cat and loaded_cat in MATERIAL_LIBRARY:
                self.__active_category = loaded_cat
                max_idx = len(MATERIAL_LIBRARY[loaded_cat]) - 1
                self.__active_material_index = min(
                    int(k.readSetting(SETTINGS_KEY, "active_material_index", "0")),
                    max_idx
                )
            else:
                self._migrate_legacy_preset()

            # Load material v2 state
            try:
                favs = json.loads(k.readSetting(SETTINGS_KEY, "favorite_materials", "[]"))
                self.__favorite_materials = set(favs)
            except Exception:
                self.__favorite_materials = set()
            try:
                recs = json.loads(k.readSetting(SETTINGS_KEY, "recent_materials", "[]"))
                self.__recent_materials = deque(recs, maxlen=10)
            except Exception:
                self.__recent_materials = deque(maxlen=10)
            try:
                self.__last_material_per_category = json.loads(
                    k.readSetting(SETTINGS_KEY, "last_material_per_category", "{}"))
            except Exception:
                self.__last_material_per_category = {}

            self.__main_light = Light(
                q_to_managed_color(self.canvas, QColor.fromRgbF(kr, kg, kb)), key_i
            )
            self.__ambient_light = Light(
                q_to_managed_color(self.canvas, QColor.fromRgbF(ar, ag, ab)), amb_i
            )
            self.__ground_color = q_to_managed_color(
                self.canvas, QColor.fromRgbF(gr, gg, gb)
            )

            # Load shortcuts
            loaded_lock = k.readSetting(SETTINGS_KEY, "shortcut_lock", "Ctrl+L")
            loaded_bind = k.readSetting(SETTINGS_KEY, "shortcut_bind", "Ctrl+B")
            loaded_clear = k.readSetting(SETTINGS_KEY, "shortcut_clear_bind", "Ctrl+Shift+B")
            loaded_add = k.readSetting(SETTINGS_KEY, "shortcut_add_local", "Ctrl+P")

            if loaded_lock and loaded_lock.strip():
                self.__shortcut_lock = loaded_lock
            if loaded_bind and loaded_bind.strip():
                self.__shortcut_bind = loaded_bind
            if loaded_clear and loaded_clear.strip():
                self.__shortcut_clear_bind = loaded_clear
            if loaded_add and loaded_add.strip():
                self.__shortcut_add_local = loaded_add

            loaded_automix = k.readSetting(SETTINGS_KEY, "shortcut_automix", "Ctrl+M")
            if loaded_automix and loaded_automix.strip():
                self.__shortcut_automix = loaded_automix
            loaded_am_smudge = k.readSetting(SETTINGS_KEY, "shortcut_automix_smudge", "Ctrl+Shift+M")
            if loaded_am_smudge and loaded_am_smudge.strip():
                self.__shortcut_automix_smudge = loaded_am_smudge
            loaded_vc = k.readSetting(SETTINGS_KEY, "shortcut_value_colorize", "Ctrl+Shift+V")
            if loaded_vc and loaded_vc.strip():
                self.__shortcut_value_colorize = loaded_vc
            loaded_hud = k.readSetting(SETTINGS_KEY, "shortcut_hud", "Ctrl+Shift+H")
            if loaded_hud and loaded_hud.strip():
                self.__shortcut_hud = loaded_hud

            # Load UI state
            self.__contrast = float(k.readSetting(SETTINGS_KEY, "contrast", "1.0"))
            vr_min = float(k.readSetting(SETTINGS_KEY, "value_range_min", "0.0"))
            vr_max = float(k.readSetting(SETTINGS_KEY, "value_range_max", "1.0"))
            self.__value_range = (vr_min, vr_max)
            self.__active_local_idx = int(k.readSetting(SETTINGS_KEY, "active_local_idx", "-1"))
            # Always start with auto-mix OFF regardless of saved state
            self.__auto_mix_mode = "off"
            self.__auto_mix_radius = int(k.readSetting(SETTINGS_KEY, "auto_mix_radius", "0"))
            loaded_quality = k.readSetting(SETTINGS_KEY, "auto_mix_quality", "medium")
            if loaded_quality in ("low", "medium", "high", "ultra"):
                self.__auto_mix_quality = loaded_quality
            self.__auto_mix_strength = int(k.readSetting(SETTINGS_KEY, "auto_mix_strength", "100"))
            self.__auto_mix_auto_radius = k.readSetting(SETTINGS_KEY, "auto_mix_auto_radius", "False") == "True"

            # Load local colors using Krita's settings API (Flatpak-safe)
            local_colors_count = int(k.readSetting(SETTINGS_KEY, "local_colors_count", "0"))
            self.__local_colors.clear()
            for idx in range(local_colors_count):
                try:
                    r = float(k.readSetting(SETTINGS_KEY, f"local_color_{idx}_r", "0.5"))
                    g = float(k.readSetting(SETTINGS_KEY, f"local_color_{idx}_g", "0.5"))
                    b = float(k.readSetting(SETTINGS_KEY, f"local_color_{idx}_b", "0.5"))
                    a = float(k.readSetting(SETTINGS_KEY, f"local_color_{idx}_a", "1.0"))
                    raw_rgba = (r, g, b, a)
                    saved_hex = _fmt_rgba(raw_rgba)
                    oklch = None
                    oklch_str = k.readSetting(SETTINGS_KEY, f"local_color_{idx}_oklch", "")
                    if oklch_str and oklch_str.strip():
                        try:
                            oklch = tuple(json.loads(oklch_str))
                        except Exception:
                            oklch = None
                    if oklch is not None and oklch_to_rgb is not None:
                        try:
                            # oklch is stored as (L, hue_rad, chroma) — the kernel
                            # wants (L, C, h), so pass C=oklch[2], h=oklch[1].
                            rr, gg, bb = oklch_to_rgb(oklch[0], oklch[2], oklch[1])
                            raw_rgba = (rr, gg, bb, a)
                        except Exception:
                            pass
                    try:
                        from .debug import debug_log
                        debug_log(
                            "[STATE LOAD]", idx, "saved_hex=", saved_hex,
                            "healed_hex=", _fmt_rgba(raw_rgba),
                            "oklch=", oklch is not None,
                        )
                    except Exception:
                        pass
                    managed_color = None
                    canvas = self.canvas
                    if canvas is not None:
                        try:
                            managed_color = q_to_managed_color(
                                canvas, QColor.fromRgbF(raw_rgba[0], raw_rgba[1], raw_rgba[2], raw_rgba[3])
                            )
                        except Exception:
                            pass
                    binding = None
                    binding_str = k.readSetting(SETTINGS_KEY, f"local_color_{idx}_binding", "")
                    if binding_str and binding_str.strip():
                        try:
                            binding_dict = json.loads(binding_str)
                            binding = MaterialProfile.from_dict(binding_dict)
                        except Exception:
                            pass
                    slot = LocalColorSlot(managed_color, binding, raw_rgba=raw_rgba, oklch=oklch)
                    self.__local_colors.append(slot)
                    profile_str = k.readSetting(SETTINGS_KEY, f"local_color_{idx}_profile", "")
                    self.__slot_profiles[idx] = profile_str
                except Exception:
                    pass

        except Exception:
            pass

    # ── Export/Import ──────────────────────────────────────────────────────────

    def export_local_colors(self, file_path: str) -> bool:
        """Export local colors + bindings to .zpk file."""
        try:
            local_data = []
            for slot in self.__local_colors:
                try:
                    if slot._raw_rgba is not None:
                        r, g, b, a = slot._raw_rgba
                    elif slot.color is not None and self.canvas is not None:
                        qc = managed_to_q_color(self.canvas, slot.color)
                        r, g, b, a = qc.redF(), qc.greenF(), qc.blueF(), 1.0
                    elif slot.color is not None:
                        r, g, b, a = display_rgba(slot.color, self.canvas)
                    else:
                        continue
                    color_dict = {"r": r, "g": g, "b": b, "a": a}
                    binding_dict = None
                    if slot.has_binding():
                        binding_dict = slot.material.to_dict()
                    local_data.append({
                        "color": color_dict,
                        "binding": binding_dict
                    })
                except Exception:
                    pass

            export_data = {
                "version": VERSION,
                "type": "xen_hue_local_colors",
                "count": len(local_data),
                "locals": local_data
            }

            with open(file_path, 'w') as f:
                json.dump(export_data, f, indent=2)
            return True
        except Exception:
            return False

    def import_local_colors(self, file_path: str, replace: bool = False) -> tuple:
        """Validate/stage an import before committing; failure preserves locals."""
        try:
            with open(file_path, 'r') as f:
                import_data = json.load(f)
            if not isinstance(import_data, dict) or import_data.get("type") != "xen_hue_local_colors":
                return False, 0, "Invalid file format"
            local_data = import_data.get("locals")
            if not isinstance(local_data, list):
                return False, 0, "Invalid local colors list"
            capacity = MAX_LOCAL_COLORS - (0 if replace else len(self.__local_colors))
            staged = []
            skipped = 0
            for item in local_data:
                try:
                    color_dict = item["color"]
                    raw_rgba = tuple(float(color_dict[key]) for key in ("r", "g", "b")) + (float(color_dict.get("a", 1.0)),)
                    if not all(math.isfinite(c) and 0.0 <= c <= 1.0 for c in raw_rgba):
                        raise ValueError("Invalid color channels")
                    binding_data = item.get("binding")
                    binding = None
                    if binding_data is not None:
                        if not isinstance(binding_data, dict):
                            raise ValueError("Invalid binding")
                        binding = MaterialProfile.from_dict(binding_data)
                        if not all(math.isfinite(v) for v in binding.to_dict().values()):
                            raise ValueError("Invalid binding values")
                    managed_color = None
                    if self.canvas is not None:
                        try:
                            managed_color = q_to_managed_color(self.canvas, QColor.fromRgbF(*raw_rgba))
                        except Exception:
                            pass  # Reify later; canonical RGBA remains available.
                    staged.append(LocalColorSlot(managed_color, binding, raw_rgba=raw_rgba))
                except (KeyError, TypeError, ValueError, OverflowError):
                    skipped += 1
                    continue
                if len(staged) > capacity:
                    return False, 0, "Import exceeds the maximum of 24 local colors"
            if not staged:
                return False, 0, "No valid local colors to import"
            if replace:
                self.clear_all_local_colors()
            self.__local_colors.extend(staged)
            if replace:
                self.set_active_local(0)
            count = len(staged)
            message = f"Imported {count} local colors"
            if skipped:
                message += f"; skipped {skipped} invalid entries"
            return True, count, message
        except Exception as e:
            return False, 0, f"Error: {str(e)}"

    def reify_local_colors(self):
        """Re-create ManagedColor for slots that have raw_rgba but no valid ManagedColor.
        Called when canvas becomes available after a deferred load."""
        canvas = self.canvas
        if canvas is None:
            return
        for slot in self.__local_colors:
            if slot.color is not None:
                continue
            if slot._raw_rgba is not None:
                try:
                    r, g, b, a = slot._raw_rgba
                    slot.color = q_to_managed_color(canvas, QColor.fromRgbF(r, g, b, a))
                except Exception:
                    pass

    def check_profile_mismatch(self) -> bool:
        """Check if any saved slot profiles differ from current document profile.
        Returns True if mismatch detected."""
        canvas = self.canvas
        if canvas is None:
            return False
        doc = Krita.instance().activeDocument()
        if doc is None:
            return False
        current_profile = doc.colorProfile() or ""
        if not current_profile:
            return False
        for idx, saved_profile in self.__slot_profiles.items():
            if saved_profile and saved_profile != current_profile:
                return True
        return False

    # ── Color access ────────────────────────────────────────────────────────────

    def current_color(self, comps: bool = False):
        if not comps:
            return self.__current_color
        components = [0.0] * 4
        rgba = get_managed_color_comps(self.__current_color)
        if len(rgba) == 4:
            components = list(rgba)
        return components

    def set_current_color(self, color: ManagedColor):
        self.__current_color = color

    def validate(self) -> list:
        """Check the documented state invariants without changing the palette."""
        issues = []
        if self.__current_color is None:
            issues.append("Current color is missing")
        if len(self.__local_colors) > MAX_LOCAL_COLORS:
            issues.append("Too many local colors")
        if self.__active_local_idx < -1 or self.__active_local_idx >= len(self.__local_colors):
            issues.append("Active local index is out of bounds")
        return issues

    def repair(self) -> bool:
        """Repair missing current color, palette capacity and selection bounds."""
        changed = bool(self.validate())
        if self.__current_color is None:
            self.__current_color = q_to_managed_color(self.canvas, QColor.fromRgb(0, 0, 0))
        if len(self.__local_colors) > MAX_LOCAL_COLORS:
            del self.__local_colors[MAX_LOCAL_COLORS:]
        self.__slot_profiles = {i: p for i, p in self.__slot_profiles.items() if 0 <= i < len(self.__local_colors)}
        if self.__active_local_idx < -1 or self.__active_local_idx >= len(self.__local_colors):
            self.__active_local_idx = -1
        if changed:
            self.clear_color_mix_cache()
        return changed

    # ── Cache helpers ───────────────────────────────────────────────────────────

    def get_color_mix_cache_key(self):
        """Generate cache key for current_color_mix property."""
        mc = self.active_local_color
        try:
            if isinstance(mc, ManagedColor):
                r, g, b, a = get_managed_color_comps(mc)
                color_key = (round(r, 5), round(g, 5), round(b, 5))
            else:
                color_key = id(mc)
        except Exception:
            color_key = id(mc)
        return (
            color_key,
            self.__main_light.intensity,
            self.__ambient_light.intensity,
            tuple(round(c, 5) for c in display_rgba(self.__main_light.color, self.canvas)[:3]),
            tuple(round(c, 5) for c in display_rgba(self.__ambient_light.color, self.canvas)[:3]),
            self.__surface_roughness,
            self.__metallic,
            self.__subsurface_scattering,
            self.__ao_factor,
            self.__hue_shift_amount,
            self.__hue_shift_warmth,
            self.__shadow_chroma_compression,
            self.__highlight_expansion,
            self.__bounce_intensity,
            self.__material_is_dirty,
        )

    def get_color_mix_cache(self):
        """Get cached color_mix result."""
        return self.__color_mix_cache, self.__color_mix_cache_key

    def set_color_mix_cache(self, cache_key, cache_result):
        """Cache color_mix result."""
        self.__color_mix_cache = cache_result
        self.__color_mix_cache_key = cache_key

    def clear_color_mix_cache(self):
        """Force-clear color mix cache. Next read recomputes fresh."""
        self.__color_mix_cache = None
        self.__color_mix_cache_key = None
