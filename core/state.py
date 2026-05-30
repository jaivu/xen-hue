"""
Core application state management Layer.
Handles properties, local colors, settings persistence, and import/export.
"""

try:
    from PyQt6.QtGui import QColor
except:
    from PyQt5.QtGui import QColor

from krita import Krita, DockWidget, ManagedColor, Canvas
from .utils import (
    Light,
    q_to_managed_color,
    managed_to_q_color,
    get_managed_color_comps,
    set_managed_color_comps,
    copy_managed_color,
    get_mixed_colors,
    get_color_idx
)
from .models import MaterialProfile, LocalColorSlot
import json

SETTINGS_KEY = "xen_hue_pro"
VERSION = "2.0.0"


class ApplicationState:
    """Core application state and property management.
    
    Responsible for:
    - Application state initialization
    - All properties and their validation
    - Local color management (add/remove/bind)
    - Settings persistence (save/load)
    - Session import/export (.zpk files)
    """
    
    default_light_color   = QColor.fromRgb(230, 205, 167)
    default_ambient_color = QColor.fromRgb(73,  120, 234)
    
    def __init__(self, dock_widget: DockWidget, current_color: ManagedColor = None, settings=None):
        krita_instance = Krita.instance()
        notifier = krita_instance.notifier()
        notifier.setActive(True)

        self.__dock_widget    = dock_widget
        self.__krita_instance = krita_instance

        self.__current_color = current_color if current_color is not None else q_to_managed_color(
            self.canvas,
            QColor.fromRgbF(0.0, 0.0, 0.0, 1)
        )

        self.__main_light = Light(
            q_to_managed_color(self.canvas, self.default_light_color),
            0.5
        )
        self.__ambient_light = Light(
            q_to_managed_color(self.canvas, self.default_ambient_color),
            0.4
        )

        self.__color_to_match: ManagedColor = None
        self.__saved_colors     = []
        self.__local_colors: list[LocalColorSlot] = []
        self.__active_local_idx: int = -1
        self.__contrast         = 1.0
        self.__value_range      = (0.0, 1.0)
        self.__bounce_intensity = 0.20

        # Material properties
        self.__surface_roughness = 0.5
        self.__metallic = 0.0
        self.__hue_shift_amount = 0.35
        self.__hue_shift_warmth = -0.2

        # Advanced material properties
        self.__subsurface_scattering = 0.0
        self.__ao_factor = 1.0

        # Value range mode: "off" or "auto"
        self.__value_range_mode = "off"

        # Feature toggle for bindings
        self.__material_bindings_enabled = True

        # Shortcut settings
        self.__shortcut_lock = "Ctrl+L"
        self.__shortcut_bind = "Ctrl+B"
        self.__shortcut_clear_bind = "Ctrl+Shift+B"
        self.__shortcut_add_local = "Ctrl+P"

        self.load_settings()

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
    def value_range_mode(self) -> str:
        return self.__value_range_mode

    @value_range_mode.setter
    def value_range_mode(self, v: str):
        self.__value_range_mode = "auto" if v == "auto" else "off"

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
            slot = self.__local_colors[self.__active_local_idx]
            if slot.color is None and slot._raw_rgba is not None and self.canvas is not None:
                r, g, b, a = slot._raw_rgba
                try:
                    slot.color = q_to_managed_color(
                        self.canvas, QColor.fromRgbF(r, g, b, a)
                    )
                except Exception:
                    pass
            return slot.color if slot.color is not None else self.__current_color
        return self.__current_color

    @property
    def active_local_srgb(self) -> tuple:
        """Return (r, g, b, a) in sRGB from _raw_rgba, avoiding ManagedColor
        round-trip through canvas color space that causes drift on restart."""
        if self.__active_local_idx >= 0 and self.__active_local_idx < len(self.__local_colors):
            slot = self.__local_colors[self.__active_local_idx]
            if slot._raw_rgba is not None:
                return slot._raw_rgba
            if slot.color is not None and self.canvas is not None:
                try:
                    qc = managed_to_q_color(self.canvas, slot.color)
                    return (qc.redF(), qc.greenF(), qc.blueF(), 1.0)
                except Exception:
                    pass
            if slot.color is not None:
                return tuple(get_managed_color_comps(slot.color))
        return get_managed_color_comps(self.__current_color)

    @property
    def dock_widget(self) -> DockWidget:
        return self.__dock_widget

    @property
    def canvas(self) -> Canvas:
        return self.__dock_widget.canvas()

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

    # ── Local color slots ───────────────────────────────────────────────────────

    def add_local_color(self, color: ManagedColor = None, binding: MaterialProfile = None) -> int:
        if color is None:
            color = copy_managed_color(self.__current_color)
        raw_rgba = None
        if self.canvas is not None:
            try:
                qc = managed_to_q_color(self.canvas, color)
                raw_rgba = (qc.redF(), qc.greenF(), qc.blueF(), 1.0)
            except Exception:
                pass
        slot = LocalColorSlot(color, binding, raw_rgba=raw_rgba)
        self.__local_colors.append(slot)
        self.__active_local_idx = len(self.__local_colors) - 1
        return self.__active_local_idx

    def remove_local_color(self, idx: int):
        if 0 <= idx < len(self.__local_colors):
            self.__local_colors.pop(idx)
            if not self.__local_colors:
                self.__active_local_idx = -1
            else:
                self.__active_local_idx = max(0, min(idx, len(self.__local_colors) - 1))

    def clear_all_local_colors(self):
        self.__local_colors.clear()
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

    def bind_active_local(self, binding: MaterialProfile = None):
        if self.__active_local_idx < 0:
            raise ValueError("No active local color selected")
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
            )
        slot = self.__local_colors[self.__active_local_idx]
        slot.material = binding

    def unbind_active_local(self):
        if self.__active_local_idx < 0:
            raise ValueError("No active local color selected")
        slot = self.__local_colors[self.__active_local_idx]
        slot.material = None

    def get_active_local_binding(self) -> MaterialProfile:
        if self.__active_local_idx < 0:
            return None
        if self.__active_local_idx >= len(self.__local_colors):
            return None
        return self.__local_colors[self.__active_local_idx].material

    # ── Settings ────────────────────────────────────────────────────────────────

    def _get_local_colors_path(self) -> str:
        """Get path to local colors save file in Krita's config directory."""
        import os
        krita_config = os.path.expanduser("~/.config/krita")
        os.makedirs(krita_config, exist_ok=True)
        return os.path.join(krita_config, "xen_hue_local_colors.json")

    def save_settings(self):
        k = self.__krita_instance
        try:
            kr, kg, kb, _ = get_managed_color_comps(self.__main_light.color)
            k.writeSetting(SETTINGS_KEY, "key_r", str(kr))
            k.writeSetting(SETTINGS_KEY, "key_g", str(kg))
            k.writeSetting(SETTINGS_KEY, "key_b", str(kb))
            k.writeSetting(SETTINGS_KEY, "key_i", str(self.__main_light.intensity))
            ar, ag, ab, _ = get_managed_color_comps(self.__ambient_light.color)
            k.writeSetting(SETTINGS_KEY, "amb_r", str(ar))
            k.writeSetting(SETTINGS_KEY, "amb_g", str(ag))
            k.writeSetting(SETTINGS_KEY, "amb_b", str(ab))
            k.writeSetting(SETTINGS_KEY, "amb_i", str(self.__ambient_light.intensity))
            k.writeSetting(SETTINGS_KEY, "bounce_i", str(self.__bounce_intensity))
            k.writeSetting(SETTINGS_KEY, "roughness", str(self.__surface_roughness))
            k.writeSetting(SETTINGS_KEY, "metallic", str(self.__metallic))
            k.writeSetting(SETTINGS_KEY, "hue_shift_amt", str(self.__hue_shift_amount))
            k.writeSetting(SETTINGS_KEY, "hue_shift_warm", str(self.__hue_shift_warmth))
            k.writeSetting(SETTINGS_KEY, "sss", str(self.__subsurface_scattering))
            k.writeSetting(SETTINGS_KEY, "ao", str(self.__ao_factor))
            k.writeSetting(SETTINGS_KEY, "value_range_mode", self.__value_range_mode)

            # Save shortcuts
            k.writeSetting(SETTINGS_KEY, "shortcut_lock", self.__shortcut_lock)
            k.writeSetting(SETTINGS_KEY, "shortcut_bind", self.__shortcut_bind)
            k.writeSetting(SETTINGS_KEY, "shortcut_clear_bind", self.__shortcut_clear_bind)
            k.writeSetting(SETTINGS_KEY, "shortcut_add_local", self.__shortcut_add_local)

            # Save UI state
            k.writeSetting(SETTINGS_KEY, "contrast", str(self.__contrast))
            k.writeSetting(SETTINGS_KEY, "value_range_min", str(self.__value_range[0]))
            k.writeSetting(SETTINGS_KEY, "value_range_max", str(self.__value_range[1]))
            k.writeSetting(SETTINGS_KEY, "active_local_idx", str(self.__active_local_idx))

            # Save local colors using Krita's settings API (Flatpak-safe)
            k.writeSetting(SETTINGS_KEY, "local_colors_count", str(len(self.__local_colors)))
            for idx, slot in enumerate(self.__local_colors):
                try:
                    if slot._raw_rgba is not None:
                        r, g, b, a = slot._raw_rgba
                    elif slot.color is not None and self.canvas is not None:
                        qc = managed_to_q_color(self.canvas, slot.color)
                        r, g, b, a = qc.redF(), qc.greenF(), qc.blueF(), 1.0
                    elif slot.color is not None:
                        r, g, b, a = get_managed_color_comps(slot.color)
                    else:
                        continue
                    key_r = f"local_color_{idx}_r"
                    key_g = f"local_color_{idx}_g"
                    key_b = f"local_color_{idx}_b"
                    key_a = f"local_color_{idx}_a"
                    k.writeSetting(SETTINGS_KEY, key_r, str(r))
                    k.writeSetting(SETTINGS_KEY, key_g, str(g))
                    k.writeSetting(SETTINGS_KEY, key_b, str(b))
                    k.writeSetting(SETTINGS_KEY, key_a, str(a))
                    if slot.has_binding():
                        binding_dict = slot.material.to_dict()
                        k.writeSetting(SETTINGS_KEY, f"local_color_{idx}_binding", json.dumps(binding_dict))
                    else:
                        k.writeSetting(SETTINGS_KEY, f"local_color_{idx}_binding", "")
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
            key_i = float(k.readSetting(SETTINGS_KEY, "key_i", "0.5"))
            ar    = float(k.readSetting(SETTINGS_KEY, "amb_r", str(da.redF())))
            ag    = float(k.readSetting(SETTINGS_KEY, "amb_g", str(da.greenF())))
            ab    = float(k.readSetting(SETTINGS_KEY, "amb_b", str(da.blueF())))
            amb_i = float(k.readSetting(SETTINGS_KEY, "amb_i", "0.4"))
            self.__bounce_intensity = float(k.readSetting(SETTINGS_KEY, "bounce_i", "0.20"))
            self.__surface_roughness = float(k.readSetting(SETTINGS_KEY, "roughness", "0.5"))
            self.__metallic = float(k.readSetting(SETTINGS_KEY, "metallic", "0.0"))
            self.__hue_shift_amount = float(k.readSetting(SETTINGS_KEY, "hue_shift_amt", "0.35"))
            self.__hue_shift_warmth = float(k.readSetting(SETTINGS_KEY, "hue_shift_warm", "-0.2"))
            self.__subsurface_scattering = float(k.readSetting(SETTINGS_KEY, "sss", "0.0"))
            self.__ao_factor = float(k.readSetting(SETTINGS_KEY, "ao", "1.0"))
            self.__value_range_mode = k.readSetting(SETTINGS_KEY, "value_range_mode", "off")
            if self.__value_range_mode not in ("off", "auto"):
                self.__value_range_mode = "off"

            self.__main_light = Light(
                q_to_managed_color(self.canvas, QColor.fromRgbF(kr, kg, kb)), key_i
            )
            self.__ambient_light = Light(
                q_to_managed_color(self.canvas, QColor.fromRgbF(ar, ag, ab)), amb_i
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

            # Load UI state
            self.__contrast = float(k.readSetting(SETTINGS_KEY, "contrast", "1.0"))
            vr_min = float(k.readSetting(SETTINGS_KEY, "value_range_min", "0.0"))
            vr_max = float(k.readSetting(SETTINGS_KEY, "value_range_max", "1.0"))
            self.__value_range = (vr_min, vr_max)
            self.__active_local_idx = int(k.readSetting(SETTINGS_KEY, "active_local_idx", "-1"))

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
                    managed_color = None
                    canvas = self.canvas
                    if canvas is not None:
                        try:
                            managed_color = q_to_managed_color(
                                canvas, QColor.fromRgbF(r, g, b, a)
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
                    slot = LocalColorSlot(managed_color, binding, raw_rgba=raw_rgba)
                    self.__local_colors.append(slot)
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
                        r, g, b, a = get_managed_color_comps(slot.color)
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

    def import_local_colors(self, file_path: str) -> tuple:
        """Import local colors + bindings from .zpk file.

        Returns: (success: bool, count: int, message: str)
        """
        try:
            with open(file_path, 'r') as f:
                import_data = json.load(f)

            if import_data.get("type") != "xen_hue_local_colors":
                return False, 0, "Invalid file format"

            local_data = import_data.get("locals", [])
            imported_count = 0

            for item in local_data:
                try:
                    if not isinstance(item, dict):
                        continue
                    color_dict = item.get("color", {})
                    r = float(color_dict.get("r", 0.5))
                    g = float(color_dict.get("g", 0.5))
                    b = float(color_dict.get("b", 0.5))
                    a = float(color_dict.get("a", 1.0))
                    managed_color = None
                    raw_rgba = (r, g, b, a)
                    canvas = self.canvas
                    if canvas is not None:
                        try:
                            managed_color = q_to_managed_color(
                                canvas, QColor.fromRgbF(r, g, b, a)
                            )
                        except Exception:
                            pass
                    binding = None
                    binding_dict = item.get("binding")
                    if binding_dict:
                        binding = MaterialProfile.from_dict(binding_dict)
                    slot = LocalColorSlot(managed_color, binding, raw_rgba=raw_rgba)
                    self.__local_colors.append(slot)
                    imported_count += 1
                except Exception:
                    pass

            return True, imported_count, f"Imported {imported_count} local colors"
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

    # ── Cache helpers ───────────────────────────────────────────────────────────

    def get_color_mix_cache_key(self):
        """Generate cache key for current_color_mix property."""
        return (
            id(self.active_local_color),
            self.__main_light.intensity,
            self.__ambient_light.intensity,
            self.__surface_roughness,
            self.__metallic,
            self.__subsurface_scattering,
            self.__ao_factor,
            self.__hue_shift_amount,
            self.__hue_shift_warmth,
            self.__bounce_intensity,
        )

    def get_color_mix_cache(self):
        """Get cached color_mix result."""
        return self.__color_mix_cache, self.__color_mix_cache_key

    def set_color_mix_cache(self, cache_key, cache_result):
        """Cache color_mix result."""
        self.__color_mix_cache = cache_result
        self.__color_mix_cache_key = cache_key
