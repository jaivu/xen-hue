"""
Xen-Hue Application (Phase 4: Refactored Coordinator)

This is the main application controller that:
- Instantiates and coordinates the modular subsystems
- Acts as thin coordinator/delegation layer
- Maintains 100% backward-compatible public API
- Handles Krita integration (sync, notifications, etc.)
"""

try:
    from krita import (
        DockWidget,
        ManagedColor,
        Canvas
    )
except ImportError:
    from krita import (
        DockWidget,
        ManagedColor
    )
    Canvas = None  # type: ignore
from .core import ApplicationState
from .core.state import SETTINGS_KEY, VERSION, auto_mix_allowed as _state_auto_mix_allowed
from .compute import ColorEngine
from .core.utils import (
    get_color_idx,
    get_managed_color_comps,
)

try:
    from PyQt6.QtGui import QColor
except ImportError:
    from PyQt5.QtGui import QColor
try:
    from PyQt6.QtCore import pyqtSignal, QObject
except ImportError:
    from PyQt5.QtCore import pyqtSignal, QObject
from .core.utils import q_to_managed_color
import time as _time

def to_qcolor(c):
    """Convert ManagedColor -> QColor. Pass-through if already QColor-like."""
    if hasattr(c, 'red') and callable(getattr(c, 'red', None)):
        return c  # Already QColor-like
    canvas = None
    try:
        from krita import Krita
        win = Krita.instance().activeWindow()
        if win:
            canvas = win.activeView().canvas()
    except Exception:
        pass
    if canvas:
        return c.colorForCanvas(canvas)
    return c

_T0 = _time.perf_counter()

# Window (seconds) after OUR UI sets the brush FG during which sync() and the
# render's wheel-sync treat the canvas FG as authoritative-by-us. This absorbs
# Krita's async foregroundColor() read-back lag so a stale FG can never pull
# current_color (or the wheel) away from the color the user just chose — the
# click+click chip drift and the fast K/L→AO feedback drift.
_OWN_FG_WINDOW = 1.5

# Re-export for backward compatibility
__all__ = ['App', 'SETTINGS_KEY', 'VERSION']


class App(QObject):
    """Main application class - thin coordinator.
    
    Delegates to:
    - ApplicationState: All state management
    - ColorEngine: Color computations
    """
    
    colorChanged = pyqtSignal(object)  # emits ManagedColor when foreground changes

    def __init__(self, dock_widget: DockWidget, current_color: ManagedColor = None, settings=None):
        super().__init__()
        self.rim_boost = 0.0  # Session-only RIM+ toggle, shared by all previews
        # Create the state foundation
        self._state = ApplicationState(dock_widget, current_color, settings)
        
        # Create compute engines
        self._color_engine = ColorEngine(self._state)
        self._auto_mix_engine = None  # set by ColorManager after creation

        # When set, this holds the sRGB of the last preview-chip click. sync()
        # treats a FG that matches it as an echo of that sample (the chip click
        # already set the brush FG) and does NOT re-base the rendered ramp —
        # so click+click on chips never drifts the COLOR SWATCHES / HUE SHIFT
        # GRID. Cleared/overwritten on any external FG change.
        self.last_sample_rgb = None
        # Authoritative own-FG tracking: when OUR UI (chip / swatch / wheel /
        # picker click) sets the brush FG, we remember the exact ManagedColor
        # we set. sync() uses this to suppress the async read-back lag window
        # (see sync()) so a stale foregroundColor() can never pull current_color
        # away from the color the user just chose — that was the click+click
        # drift / feedback loop.
        self._own_fg_rgb = None
        self._own_fg_managed = None
        self._last_own_fg_time = 0.0
        # Hysteresis for the [XEN-HUE sync REBASE] debug log: remembers the last
        # RGB that triggered a REBASE entry so a pinned/stale FG no longer spams
        # one entry per 30ms pulse; only a genuine FG transition logs again.
        self._last_rebase_rgb = None
    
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
    def hue_journey_settings(self) -> str:
        return self._state.hue_journey_settings

    @hue_journey_settings.setter
    def hue_journey_settings(self, value: str):
        self._state.hue_journey_settings = value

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
    def hue_shift_grid_mode(self) -> int:
        return self._state.hue_shift_grid_mode
    
    @hue_shift_grid_mode.setter
    def hue_shift_grid_mode(self, value: int):
        self._state.hue_shift_grid_mode = value
    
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
    def kl_mode(self) -> str:
        return self._state.kl_mode

    @kl_mode.setter
    def kl_mode(self, value: str):
        self._state.kl_mode = value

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
    def atmospheric_depth(self) -> float:
        return self._state.atmospheric_depth

    @atmospheric_depth.setter
    def atmospheric_depth(self, value: float):
        self._state.atmospheric_depth = value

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

    def push_material_snapshot(self):
        self._state.push_material_snapshot()

    def undo_material(self) -> bool:
        return self._state.undo_material()

    def redo_material(self) -> bool:
        return self._state.redo_material()

    def clear_material_history(self):
        self._state.clear_material_history()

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

    def validate_state(self) -> list:
        return self._state.validate()

    def repair_state(self) -> bool:
        return self._state.repair()

    def auto_mix_allowed(self) -> bool:
        """True when the legacy auto-mix subsystem is enabled (XENHUE_AUTOMIX=1)."""
        return _state_auto_mix_allowed()
    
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

    @property
    def shortcut_hud(self) -> str:
        return self._state.shortcut_hud

    @shortcut_hud.setter
    def shortcut_hud(self, value: str):
        self._state.shortcut_hud = value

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
    
    def add_local_color(self, color: ManagedColor = None, binding=None, oklch=None, raw_rgba=None) -> int:
        index = self._state.add_local_color(color, binding, oklch, raw_rgba)
        self.save_local_colors()
        self.save_settings()
        return index
    
    def remove_local_color(self, idx: int):
        self._state.remove_local_color(idx)
        self.save_local_colors()
        self.save_settings()

    def clear_all_local_colors(self):
        self._state.clear_all_local_colors()
        self.save_local_colors()
        self.save_settings()

    def clear_active_local(self):
        self._state.clear_active_local()

    def set_active_local(self, idx: int) -> bool:
        restored = self._state.set_active_local(idx)
        self.save_settings()
        return restored
    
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
    
    def import_local_colors(self, file_path: str, replace: bool = False) -> tuple:
        result = self._state.import_local_colors(file_path, replace=replace)
        if result[0]:
            self.save_local_colors()
            self.save_settings()
        return result
    
    # ── Current Color (delegated) ──────────────────────────────────────────
    
    def current_color(self, comps: bool = False):
        return self._state.current_color(comps)
    
    def set_current_color(self, color: ManagedColor):
        self._state.set_current_color(color)

    def set_picked_srgb(self, rgba):
        self._state.set_picked_srgb(rgba)

    @property
    def picked_srgb(self) -> tuple:
        return self._state.picked_srgb
    
    # ── Color Computation (delegated to ColorEngine) ────────────────────────
    
    @property
    def current_color_mix(self) -> tuple:
        return self._color_engine.get_current_color_mix(rim_boost=self.rim_boost)
    
    # ── Krita Integration ──────────────────────────────────────────────────
    
    def foregroundColor(self) -> ManagedColor:
        canvas = self.canvas
        if canvas is not None:
            return canvas.view().foregroundColor()
        raise ValueError('no active canvas.')

    @property
    def own_fg_window_active(self) -> bool:
        """True while the authoritative own-FG window is open (see sync())."""
        return bool(self._last_own_fg_time) and \
            (_time.monotonic() - self._last_own_fg_time) < _OWN_FG_WINDOW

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
        if self.own_fg_window_active and self._own_fg_managed is not None:
            return self._own_fg_managed
        return self.foregroundColor()
    
    def sync(self):
        canvas = self.canvas
        if canvas is None or canvas.view() is None:
            return False

        # While an active smudge stroke is writing FG, do not chase the
        # canvas color into the chips/color wheel — that rebuild on every
        # 30ms pulse is what lags Krita. The smudge preview widget is the
        # only live feedback; UI sync resumes once the stroke ends.
        engine = getattr(self, '_auto_mix_engine', None)
        if engine is not None and engine.smudge_mode and engine._stroke_active:
            return False

        # Authoritative own-FG window: when OUR UI (chip / swatch / wheel /
        # picker click) just set the brush FG, Krita's foregroundColor() can lag
        # setForeGroundColor() by a few sync pulses. Without this guard the next
        # pulse reads the STALE FG, sees it differ from current_color, and
        # rebases current_color BACK to the stale value — the click+click drift
        # / feedback loop. While the window is open we treat any FG diff as our
        # own action and re-assert the exact color we set, never pulling toward
        # the (lagging) canvas FG.
        if self.own_fg_window_active:
            if self._own_fg_managed is not None:
                self.set_current_color(self._own_fg_managed)
            self._last_rebase_rgb = None
            self.last_sample_rgb = None
            return False

        old_managed = self._state.current_color()
        old_rgb = get_managed_color_comps(old_managed)[:3]

        THRESHOLD = 0.004
        color_changed = False

        # Commit any external FG pick (Ctrl+Click, swatch, etc.) into the
        # auto-mix base BEFORE reading intent, so intent_color() reflects the
        # picked color immediately instead of the stale base.
        if self._state.auto_mix_enabled:
            engine = self._auto_mix_engine
            if engine is not None:
                try:
                    engine.refresh_base_from_fg()
                except Exception:
                    pass

        intent = self.intent_color()
        intent_rgb = get_managed_color_comps(intent)[:3]

        # Preview-chip sample echo: if the current FG still equals the last
        # chip the user clicked to paint with, do not re-base the ramp. The
        # click already set the brush FG; without this the pulse sync would
        # treat it as an external color change and re-render the swatches,
        # causing the click-click drift. Compared in canvas colorspace with a
        # tolerance that covers 8-bit quantization (1/255).
        if self.last_sample_rgb is not None:
            _dR = abs(intent_rgb[0] - self.last_sample_rgb[0])
            _dG = abs(intent_rgb[1] - self.last_sample_rgb[1])
            _dB = abs(intent_rgb[2] - self.last_sample_rgb[2])
            _d = max(_dR, _dG, _dB)
            if _d <= 0.01:
                # This is either the echo pulse of a color WE just set (chip /
                # swatch / wheel click) or a later canvas pick of that same
                # color. Honor the echo-suppress guard only while OUR FG set
                # is recent; a stale matching sample is a genuine pick and
                # must not be swallowed.
                _own_echo = (_time.monotonic() - self._last_own_fg_time) < 0.8
                if _own_echo:
                    self._last_rebase_rgb = None
                    return False
                self.last_sample_rgb = None
            else:
                _changed_vs_log = (
                    self._last_rebase_rgb is None
                    or max(
                        abs(intent_rgb[0] - self._last_rebase_rgb[0]),
                        abs(intent_rgb[1] - self._last_rebase_rgb[1]),
                        abs(intent_rgb[2] - self._last_rebase_rgb[2]),
                    )
                    > 0.01
                )
                if _changed_vs_log:
                    self._last_rebase_rgb = intent_rgb
                    from .core.debug import debug_log
                    debug_log("[XEN-HUE sync REBASE]",
                              "t=", round((_time.perf_counter() - _T0) * 1000, 1),
                              "intent=", tuple(round(float(c), 4) for c in intent_rgb),
                              "last_sample=", tuple(round(float(c), 4) for c in self.last_sample_rgb),
                              "diff=", round(_d, 4))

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

        prior_active = self._state.active_local_idx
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
        if color_changed:
            display_hex = None
            try:
                from .core.utils import managed_to_q_color
                _qc = managed_to_q_color(canvas, intent)
                _disp = (_qc.redF(), _qc.greenF(), _qc.blueF(), 1.0)
                self.set_picked_srgb(_disp)
                display_hex = "#{:02X}{:02X}{:02X}".format(
                    int(round(_disp[0] * 255)),
                    int(round(_disp[1] * 255)),
                    int(round(_disp[2] * 255)),
                )
            except Exception:
                pass
            try:
                from .core.debug import debug_log
                hex_s = "#{:02X}{:02X}{:02X}".format(
                    int(round(intent_rgb[0] * 255)),
                    int(round(intent_rgb[1] * 255)),
                    int(round(intent_rgb[2] * 255)),
                )
            except Exception:
                hex_s = str(tuple(round(c, 4) for c in intent_rgb))
            debug_log(
                "[PICK]",
                "pick=", hex_s,
                "display=", display_hex or "??",
                "base_on=", "picked_srgb" if self.picked_srgb is not None else "current_color",
                "active_local_before=", prior_active,
                "active_local_after=", self._state.active_local_idx,
                "cleared=", self._state.active_local_idx == -1 and prior_active != -1,
                "rebase_grid=", True,
            )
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
    
    def try_set_foreground_color(self, color):
        """Accepts QColor or ManagedColor. Sets Krita FG and emits QColor via colorChanged."""
        from .core.debug import debug_log
        from .core.utils import q_to_managed_color
        
        try:
            import traceback
            _fr = traceback.extract_stack()
            _caller = _fr[-2] if len(_fr) >= 2 else None
            _loc = f"{_caller.filename.split('/')[-1]}:{_caller.lineno}" if _caller else "?"
            debug_log("[XEN-HUE FG SET]", _loc)
        except Exception:
            pass
        
        view = None
        canvas = self.canvas
        if canvas is not None:
            try:
                view = canvas.view()
            except Exception:
                view = None
        if view is None:
            try:
                win = self.krita_instance.activeWindow()
                if win is not None:
                    view = win.activeView()
            except Exception:
                view = None
        if view is None:
            raise ValueError('No active canvas/view')
        
        # Convert QColor -> ManagedColor for Krita FG
        if isinstance(color, QColor):
            # QColor to ManagedColor using q_to_managed_color
            mc = q_to_managed_color(self.canvas, color)
            view.setForeGroundColor(mc)
            qc = color  # QColor already
        else:
            # ManagedColor already
            mc = color
            view.setForeGroundColor(mc)
            # for internal QColor need
            qc = color.colorForCanvas(self.canvas) if hasattr(color, 'colorForCanvas') else color

        self._last_own_fg_time = _time.monotonic()
        try:
            self._own_fg_rgb = tuple(get_managed_color_comps(mc)[:3])
            self._own_fg_managed = mc
        except Exception:
            self._own_fg_rgb = None
            self._own_fg_managed = None

        # Emit QColor via colorChanged (payload is ALWAYS QColor)
        self.colorChanged.emit(qc if isinstance(qc, QColor) else to_qcolor(color))
    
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
