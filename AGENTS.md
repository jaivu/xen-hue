# Xen-Hue — Krita Plugin

Plugin entrypoint: `__init__.py` → `xen_hue.py:ZenDocker` → `color_manager.py:ColorManager`.
Runtime: inside Krita Python (PyQt5 or PyQt6). Not a standalone app.

## Architecture

```
app.py                # Thin coordinator, delegates to ApplicationState + ColorEngine
color_manager.py      # Main UI + event handlers (~3100 LOC)
xen_hue.py            # Krita DockWidget, keyboard shortcuts, canvas events
core/                 # state.py (properties, persistence), models.py (MaterialProfile, LocalColorSlot), utils.py (Light, debounce, conversions)
compute/              # color_kernel.py (gateway), oklch.py (kernel-private), color_engine.py (4-color rendering), auto_mix.py, wada_sanzo.py (159 colors, 348 palettes)
ui/components/        # Reusable widgets: ParameterSlider, HoverIconBtn, ColorBtn, CollapsibleSection, etc.
xen_lib/              # Rust crate → lib_xen.so (PyO3), provides mix_pigment, hue_shift_uv, value_shift, saturation_shift, to_hsluv
```

- `get_managed_color_comps()` returns RGBA; `set_managed_color_comps()` writes BGR
- `q_to_managed_color(canvas, qcolor)` and `managed_to_q_color(canvas, managedcolor)` for conversion
- `ColorEngine.get_current_color_mix()` returns (base, illuminated, shadow, bounce) — the core 4-color rendering pipeline

## Build & Run

```sh
just build            # cargo build (debug)
just release          # cargo build -r
just distribute       # release + copy .so to project root
just start            # launches Krita AppImage with testing.kra
```

Rust rebuild required after changing `xen_lib/src/`. The `.so` is loaded at runtime via `from .lib_xen import ...`. If missing, Python fallbacks mask it (no-op functions).

## Tests

**One command:** `just test` → `python3 scripts/run_checks.py` runs every standalone check and exits nonzero on failure.

Otherwise tests are:
- **Standalone Python**: `python3 tests/test_hue_journey_engine.py` (unittest, imports engine directly)
- **Krita Scripter paste**: `tests/test_auto_mix_manual.py` (paste into Krita Scripter, needs active document)
- **Audit scripts**: `python3 scripts/audit_color_kernel.py`, `python3 scripts/validate_material_bias.py`
- **Sweep audits** (standalone): `tests/multi_anchor_sweep.py`, `tests/perceptual_amplitude_audit.py`, `tests/reconciliation_audit.py`, `tests/visual_distinctiveness_audit.py`

Standalone tests that import `core/` or `compute/` modules with `importlib` (no Krita dependency) can run outside Krita. Tests importing `krita` or `PyQt5/6` must run inside Krita.

## Debug logging

`core/debug.py` centralizes debug output to `~/xen_hue_shift_debug.log`:
- `debug_log(tag, *parts)` — always appends a line (user-action breadcrumbs)
- `safe_call(fn, tag, ...)` — swallows exceptions, but when `XENHUE_DEBUG=1` appends the full traceback
- Never raises; zero overhead when disabled.

`state.validate()` / `state.repair()` enforce state invariants (current_color non-None, slot index bounds, ≤24 slots) after every `load_settings()` and at docker init. Use `app.validate_state()` / `app.repair_state()` from the UI.

## Kernel Import Rule

`compute/oklch.py` is **kernel-private**. All modules MUST import OKLCH math through `compute/color_kernel.py`. Direct imports from `oklch.py` are violations caught by `scripts/audit_color_kernel.py`.

## UI Conventions

- **Everforest Dark Medium**: bg `#1E2326`, bg0 `#2D353B`, bg1 `#343F44`, fg `#D3C6AA`, green `#A7C080`, purple `#D699B6`, red `#E67E80`, yellow `#DBBC7F`, teal `#7FBBB3`, grey `#859289`, grey-dim `#9DA9A0`
- Dual PyQt5/PyQt6 import pattern in all widget files: `try: from PyQt6.xxx import ... ; except: from PyQt5.xxx import ...`
- CollapsibleSection pattern: `add_layout(QHBoxLayout)` wraps row layouts in a collapsible container
- ColorBtn: sharp corners (drawRect, no border-radius), active indicator = diagonal stripe + corner brackets
- ParameterSlider: 12px track, thin vertical thumb, value label on right (42px)
- All panel headings: plain text, no emoji/icons

## Profiler

Two profilers, **both zero-overhead when disabled**:
- `prof.py` (`P`): accumulator-based, `P.enable()` / `P.disable()` / `P.dump()`
- `frame_prof.py` (`fprof`): frame-level, `fprof.enable()` / `fprof.stop()` / `fprof.disable()`

Both default to disabled. Enable per-session via code toggle. Regression guard in `fprof` monitors frames > 20ms.

## Key State

- Max 24 local colors (`app.local_colors`, each is `LocalColorSlot` with optional material binding)
- Auto-mix modes: `"off"`, `"dab"` (shadow-variable model — timer writes mixed color, restores base on canvas-leave/toggle-off)
- **Auto-mix is quarantined (legacy).** All toggles/shortcuts are no-ops with a status warning unless `XENHUE_AUTOMIX=1` in the env before Krita starts; `state.auto_mix_mode`/`value_colorize_enabled` setters force OFF. `compute/auto_mix.py` and the UI stay for resurrection but never start their timer. `compute/mix_engine.py` (`mix_pigment`) is separate and still active.
- Settings persisted to Krita via `SETTINGS_KEY = "xen_hue_pro"` in `core/state.py`
- Wada Sanzo: 159 colors + 348 palettes at `compute/wada_sanzo.py`, lookup via `get_by_hex(hex_without_hash)`
- `FREEZE_V2_PICKER.md` documents the v2 color picker architecture — frozen, no modifications except bug fixes

## Layout

- `locals_chips_main_layout` (QVBoxLayout inside `locals_chips_container`) holds chip rows (8 per row) + optional 60-30-10 bar
- Color wheel: `color_wheel.py` with subclasses for OKLCH mode
- Right panel toggle: compact 350px / expanded 650px with QPropertyAnimation (220ms OutCubic)
