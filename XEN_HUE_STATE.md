# ZEN PICKER STATE DOCUMENT
**Last Updated:** May 25, 2026 | **Phase:** 6 (Toolbar Re-order + Thumb Redesign + Palette Observer Fix)  
**Status:** Production-ready | **Codebase:** ~3,350 LOC (Python) + Rust backend

---

## PROJECT OVERVIEW

**Xen-Hue** is a Krita plugin for advanced color palette generation and harmony exploration. It uses physical-based rendering (PBR) principles to generate cohesive color variations from base colors.

**Core Philosophy:**
- Visual-first UI (emotion > text)
- 100% backward compatible
- Modular, testable architecture  
- Zero breaking changes to public API

**Technology Stack:**
- **Frontend:** Python + PyQt5/6
- **Backend:** Rust (`lib_xen.so`) - color math, HSLuv conversions, hue shifts
- **Integration:** Krita API (ManagedColor, Canvas, DockWidget)

---

## FOLDER ARCHITECTURE

```
xen_hue/
├── app.py                          # Thin coordinator/dispatcher
├── color_manager.py                # Main UI + event handling (~2,104 LOC)
├── xen_hue.py                   # Krita plugin entry point (~245 LOC)
├── __init__.py                     # Package init
│
├── core/                           # State & data models
│   ├── __init__.py                 # Exports: ApplicationState, models, utils
│   ├── state.py                    # ApplicationState (620 LOC) - all state mgmt
│   ├── models.py                   # ColorRole, MaterialProfile, LocalColorSlot, PaletteDescription
│   └── utils.py                    # Light, utilities, color helpers, q_to_managed_color()
│
├── compute/                        # Pure algorithms
│   ├── __init__.py                 # Exports: ColorEngine, describe_palette, HueJourney*
│   ├── color_engine.py             # ColorEngine (153 LOC) - color rendering pipeline
│   ├── interpreter.py              # Palette analysis (describe_palette, harmony detection)
│   ├── hue_journey_engine.py       # NEW: Bucci hue‑journey engine (~155 LOC)
│   └── cache/                      # Future: caching layer
│
├── ui/                             # User interface layer
│   ├── components/                 # Reusable UI widgets
│   │   ├── oklch_wheel.py          # ACTIVE: GPU/CPU circular OKLCH wheel (~344 LOC)
│   │   ├── palette_observer.py     # ACTIVE: Harmony strips engine (~508 LOC)
│   │   ├── character_panel.py      # ACTIVE: Profile summary display
│   │   ├── balance_hint.py         # Color ratio + balance assessment
│   │   ├── color_slider.py         # Material property controls
│   │   ├── range_slider.py         # Value range controls
│   │   ├── parameter_slider.py     # ACTIVE: Marmoset-style compact float slider
│   │   └── dialog.py               # Generic dialog widget
│   ├── settings/
│   │   └── app_settings.py         # Settings persistence
│   └── events/                     # Event handling (future expansion)
│
├── xen_lib/                        # Zen library wrapper
│   └── main.py                     # Rust bindings (lib_xen.so interface)
│
├── lib_xen.so                      # Compiled Rust backend (color math, HSLuv)
├── .gitignore                       # Cache patterns (__pycache__/, *.pyc)
├── LICENSE                         # (MIT or similar)
└── README.md                       # End-user documentation
```

---

## COMPLETED MILESTONES

### Phase 4: Modular Refactoring ✅
- **ApplicationState:** Centralized state (620 LOC) → all properties, setters, persistence
- **ColorEngine:** Color computations isolated (153 LOC)
- **Import paths fixed:** All 10 files using relative imports (depth: `..`, `...`)
- **app.py refactored:** 1,232 → 322 LOC (thin coordinator)

### Palette Observer Feature ✅
- **HarmonyGenerator:** 7 harmony types
  - Complementary, Analogous, Triadic
  - Cool/Warm shifts, Structured, Material Feel, Multi-focus
- **Visual harmony strips:** HarmonyStripWidget displays color chips
- **Individual chip interaction:** Click any chip → apply color to foreground
- **Signal flow:** chip_clicked(hex) → palette_selected.emit() → _on_palette_selected() → applied
- **Full character profile restored:** Mood, Temperature, Harmony, Structure, Focus labels
- **Strip metadata:** Label + Score (0.0-1.0 fitness) below each strip

### UI Cleanup ✅
- Removed mood system entirely (`compute/mood_system.py` deleted)
- Removed journey strip text clutter (Light/Shadow labels, hierarchy hints, help text)
- Removed mood selector widget from color_manager.py
- Removed fixed-height constraint on color chips (now flexible)

### Balance Hint Panel ✅
- Visual color ratio strip (weighted by saturation × brightness)
- Balance assessment: Dominant / Support / Accent roles

### Code Health Fixes ✅
- `update_journey_strip()` class method replaced with proper no-op stub (60 LOC dead code removed)
- Module-level orphan function removed (duplicate definition cleaned up)
- `.gitignore` added (`__pycache__/` + `*.pyc`) to keep version control clean

---

## ACTIVE FEATURE DEVELOPMENT

### 1. Circular OKLCH Wheel (GPU/CPU) — ACTIVE
**File:** `ui/components/oklch_wheel.py` (~344 LOC)

**Architecture:**
- `OKLCHWheel` — GPU-accelerated circular picker (QOpenGLWidget, OpenGL ES 2.0)
  - Thin outer ring (15% radius): hue selection at L=0.65, C=C_MAX
  - Inner circle (85% radius): L on Y axis (top=light, bottom=dark), C radial (center=0, edge=C_MAX)
  - White indicator dot on ring showing current hue
  - Dark gap (3%) between inner circle and ring
  - GL via ctypes (libGLESv2.so / libGL.so) — bypasses missing QOpenGLFunctions
  - Numpy 2D arrays for attribute buffer
  - CPU fallback using numpy meshgrid (when GL fails)
- `OKLCHBox` — legacy CPU/QPainter picker (kept for fallback)
- **Toggle:** [GPU] button switches between the two

**Drag Mechanics:**
- Drag target locking — press determines ring vs inner zone, drag stays locked
- atan2 unwrapping prevents 360° jumps across left edge
- Update threshold (0.008 rad) reduces repaints during ring drag

**Signals:** `clicked(L_norm, C_norm)` — same interface as OKLCHBox

**Known Constraints:**
- Krita Flatpak PyQt5 uses OpenGL ES 2.0 only; QOpenGLFunctions not importable
- Shaders use #version 100; setAttributeArray needs 2D numpy arrays
- Y-axis convention: shader uses GL Y (up=+); _pick inverts with dy = cy - pos.y()

### 2. Palette Observer (STABLE) 
**File:** `ui/components/palette_observer.py` (~508 LOC)

**Components:**
- `HarmonyGenerator` - Parse palette profile → generate 4-7 harmony strips
- `HarmonyStripWidget` - Display colors + label + score
- `ColorChipWidget` - Individual clickable swatches (20px min-height)
- `PaletteObserver` - Main controller + character profile header

**Signal Flow:**
```
LocalColorSlot[] → describe_palette() → PaletteDescription
                                  ↓
                         HarmonyGenerator
                                  ↓
                    HarmonyStrip[] (4-7 strips)
                                  ↓
                          PaletteObserver UI
                                  ↓
            chip_clicked() → palette_selected signal
                                  ↓
            color_manager._on_palette_selected()
                                  ↓
            q_to_managed_color() → apply to foreground
```

### 2. Character Panel (STABLE)
**File:** `ui/components/character_panel.py`

Displays mood interpretation of current palette. Non-interactive.

### 6. Hue Journey (NEW) — ACTIVE
**File:** `compute/hue_journey_engine.py` (~220 LOC), `color_manager.py` (~90 LOC for UI wiring)

**Description:**
Marco Bucci–inspired colour variation panel that generates lighting‑aware
tints/shades from an anchor colour using OKLCH-space curve interpolation.

**Painter Mental Model (Bucci 5‑Zone):**

| t     | Zone            | Behaviour |
|-------|----------------|-----------|
| 0.0   | **Highlight**  | L boosted, C boosted, hue shifts **warm** (toward key light) |
| 0.3   | **Anchor**     | True local colour (captured foreground) |
| 0.7   | **Shadow**     | L reduced, C reduced, hue shifts **cool** (ambient sky) |
| 0.9   | **Bounce**     | L recovers slightly, hue shifts toward **reflected env** |
| 1.0   | **Deep Terminator** | Darkest point, chroma drops, hue continues warm drift (occlusion) |

**Architecture:**

*Engine Layer (`compute/hue_journey_engine.py`)*
- `HueJourneyParams` dataclass — `light_dir`, `shadow_strength`,
  `bounce_strength`, `warm_cool_bias`, `roughness`, `metallic`,
  `subsurface`, `steps`.
- `_interpolate_curve(keyframes, steps)` — Cubic-eased spline interpolation
  from (t, value) keyframe pairs to `steps` samples.
- `_material_hue_shift()`, `_material_chroma()`, `_material_lightness()` —
  Derive per-zone hue-shift, chroma, and lightness parameters dynamically
  from raw material properties (no hardcoded presets).
- `generate_hue_journey(anchor_oklch, params)` — Builds 5-zone L/C/H curves
  (highlight → anchor → shadow → bounce → deep terminator), samples at
  `steps` points, returns `List[(L, C, h)]`.
- `oklch_to_srgb(L, C, h)`, `_srgb_to_oklch(r, g, b)` — Self-contained
  OKLCH conversion (no external dependencies).

*UI Layer (`color_manager.py`)*
- `_build_hue_journey_ui()` — `CollapsibleSection("🧭 HUE JOURNEY")` with:
  - Anchor-capture button + read-only material badge (derives closest
    PBR preset label from roughness/metallic/subsurface values)
  - 4 sliders: Light Direction, Shadow Strength, Bounce Strength,
    Warm/Cool Bias (0–100, warm/cool: -100 to +100)
  - Gradient preview strip: 16 coloured `QPushButton` chips
  - Live step-count label
- `_anchor_from_foreground()` — Reads Krita foreground, stores
  `self._anchor_oklch`, updates anchor swatch, triggers regeneration.
- `_regenerate_hue_journey()` — Reads slider values + app material state,
  calls `generate_hue_journey()`, populates preview strip. Connected to
  journey sliders + material property sliders via `valueChanged`.
- `_update_hue_preview(journey)` — Clears and rebuilds colour chips using
  `oklch_to_srgb` + `_qcolor_to_hex`.
- **Material sync:** Hue Journey auto-regenerates when any material
  property slider changes (roughness, metallic, subsurface). PBR preset
  buttons and binding restoration also trigger regeneration.

**Signal Flow:**
```
Anchor button click → _anchor_from_foreground()
    ↓
.store anchor OKLCH, set button colour
    ↓
._regenerate_hue_journey()
    ├── read slider values + material
    ├── generate_hue_journey(anchor, params) → List[(L, C, h)]
    └── _update_hue_preview() → 16 colour chips
         ↓
Slider / combo change → _regenerate_hue_journey() (real-time)
```

**Planned (Next Steps):**
- Full interactive L/C/H keyframe curve editors
- Export generated palette as local colours

**Tests:** `tests/test_hue_journey_engine.py` — 19 unit tests pass.

### 3. Balance Hint (STABLE)
**File:** `ui/components/balance_hint.py`

Visual feedback on color distribution and hierarchy.

### 4. Color Sliders (REPLACED)

**Old:** `ui/components/color_slider.py` — Material property controls  
**New:** `ui/components/parameter_slider.py` + `inline_value_slider.py` (legacy)  
**Migration:** All slider rows in `color_manager.py` now use `ParameterSlider` (Marmoset Toolbag–style). `InlineValueSlider` kept as reference.

---

### 5. ParameterSlider — NEW
**File:** `ui/components/parameter_slider.py` (197 LOC)

**Description:**  
Self-contained compact parameter slider emulating Marmoset Toolbag's material panel. No external widget dependencies — pure Qt painting.

**Visual:**
- Row: transparent (no per-row card), sits on parent docker background
- Track: 2px gray (`#2c2c2c`) horizontal line, full width
- Thumb: 7px solid circle (`#e0e0e0`), no border
- Label: centered text painted directly on track, low opacity (`alpha=100`)
- Value: right-aligned, fixed 42px width (never shifts)
- Layout: `[slider+label area (stretch)] [value (fixed 42px)]`

**Behavior:**
- Label fades out on drag: `alpha 100 → 30` (100ms, InCubic)
- Label fades in on release: `alpha 30 → 100` (180ms, OutCubic)
- 16ms QTimer animation loop (same pattern as AnimLabel, Krita-safe)
- Float-based internal math, maps pixel X to value in `[min, max]`
- Thumb painted last — always on top of track and label text

**API:**
```python
ParameterSlider(label="Roughness", min=0, max=100, value=50,
                decimals=0, suffix="%", signed=False)
```
- `valueChanged(float)` — emitted on drag or `setValue()` (respects `blockSignals`)
- `setValue(v)` / `value()` / `setRange(mn, mx)` / `setLabel(text)`
- `blockSignals(b)` — only blocks outer signal, internal slider always emits (label updates during drag)
- `label_widget` → `_SliderArea` (the painted widget)
- `value_widget` → value `QLabel`

**Integration:**
- `color_manager.py` import: `InlineValueSlider` → `ParameterSlider`
- All `@pyqtSlot(int)` on slider handlers → `@pyqtSlot(float)`
- `ivs.label` → `ivs.value_widget` (stores value label reference)
- `hueshift_warm_slider` uses `decimals=0, suffix="%", signed=True`
- Factory methods `_make_slider_row_with_icon`, `_make_slider_row`, `_add_hue_slider_row` all updated
- `FILL_C` (blue track fill) removed — just a plain line

---

## KNOWN TECHNICAL CONSTRAINTS

### Backward Compatibility
- Public API methods preserved (even if internal implementation changed)
- `mood_selector` widget removed but `on_mood_changed()` stub left (no-op)
- `journey_strip` kept as minimal empty stub
- `OKLCHBox` (CPU) preserved alongside `OKLCHWheel` (GPU) — toggle via [GPU] button

### Import Paths (CRITICAL)
- `compute/` modules use `..` to reach root (lib_xen, core/utils)
- `ui/components/` use `...` to reach root
- **Rule:** Never use absolute imports; maintain relative depth

### Krita API Integration
- No direct Krita API calls in compute/ layer (all in core/utils)
- All ManagedColor objects pass through `q_to_managed_color()` → `set_managed_color_comps()`
- Canvas access through `app.canvas`, never directly

### OpenGL ES 2.0 (Flatpak Krita)
- QOpenGLFunctions not importable in PyQt5 — use ctypes for GL calls
- Shaders: #version 100 only (no #version 120+)
- libGLESv2.so.2 or libGL.so.1 loaded via ctypes.CDLL
- setAttributeArray needs 2D numpy arrays (flat list + tupleSize causes overload ambiguity)
- CPU numpy fallback available via _build_fallback() (meshgrid)

### OKLCH Wheel
- Hue ring drag uses atan2 unwrapping + 0.008 rad threshold for smoothness
- Drag target locks on press (ring vs inner) — stays locked through drag
- Y-axis: shader uses OpenGL convention (up=+); _pick uses dy = cy - pos.y()
- White dot indicator uses dy = -math.sin(hue) to convert back to Qt Y
- Dark gap (3%) separates ring from inner circle — no zone maps to it

### Performance Considerations
- Palette refresh debounced at 150ms (see `_debounce_timer` in PaletteObserver)
- HarmonyGenerator caching not yet implemented (cache/ module reserved)
- Color computations offloaded to Rust backend (`lib_xen.so`)
- _build_fallback() skipped when GL active per frame

---

## CURRENT UI DIRECTION

### Design Philosophy: VISUAL-FIRST, EMOTION OVER TEXT

**Layout:**
```
┌─────────────────────────────────────┐
│  OKLCH picker (GPU/CPU toggle)      │
│  [P3] [GPU] buttons                 │
│  60/40 split with palette           │
├─────────────────────────────────────┤
│  Toolbar: Settings → LOCAL PALETTE →│
│  COLOR SWATCHES → HUE SHIFT GRID    │
├─────────────────────────────────────┤
│  PALETTE OBSERVER (collapsible)     │
│  - Mood, Temperature, Harmony,      │
│    Structure, Focus labels          │
│  - Harmony strips (direct layout)   │
└─────────────────────────────────────┘
```

**Active Elements:**
1. **OKLCH Wheel** (GPU or CPU)
   - Circular hue ring + radial L/C inner
   - White dot indicator, chip markers
   - P3 gamut toggle
   
2. **Character Profile Header** (Palette Observer top) (Removed)
   
3. **Harmony Strips** (scrollable)
   - 4-7 color strips visualizing different harmony interpretations
   - Each strip: color chips + label + score
   - Individual chips clickable → apply single color

4. **Color Swatches** (always visible)
   - 4 swatch buttons + labels
   - 7 vrange buttons + journey_container

5. **Local Palette** (always visible)
   - Locals row + binding row (○ Global + 📌 capture + 🔄 clear)

**Removed/Deprecated:**
- Mood selector dropdown ❌
- Journey strip (Light/Shadow chips) ❌
- Hierarchy hints ❌
- Help text overlays ❌
- Header labels ("ZEN PICKER PRO", "v2.0.0 PBR Edition") ❌
- RGB sliders ❌

---

## ARCHITECTURE RULES

### 1. LAYER SEPARATION
```
UI Layer (ui/)           ← Pure PyQt widgets, event handling
    ↓ (via signals)
State Layer (app.py)     ← Thin coordinator
    ↓ (method calls)
State (core/)            ← Properties, bindings, persistence
    ↓ (method calls)
Compute (compute/)       ← Pure algorithms (testable, no side effects)
    ↓ (calls)
Backend (lib_xen.so)     ← Rust color math
```

### 2. IMPORT CONVENTIONS
- **core/** imports: Never import from ui/ or compute/
- **compute/** imports: Can import core/ (models, utils), never ui/
- **ui/** imports: Can import anything, but should minimize coupling
- **Depth rule:** Use relative imports with explicit `..` / `...`

### 3. STATE OWNERSHIP
- **ApplicationState owns all state** (not scattered across widgets)
- Widgets read from app via properties (getters)
- Widgets notify app via signals (not direct property assignments)
- No two-way binding; signals are one-way

### 4. COLOR APPLICATION PIPELINE
```
ManagedColor (Krita)
    ↓ get_managed_color_comps() → (r, g, b, a) as floats
    ↓ [compute color operations]
    ↓ set_managed_color_comps() → back to ManagedColor
    ↓ app.set_current_color() → updates ApplicationState + Krita
```

### 5. OKLCH WHEEL PICK FLOW
```
Mouse press → _resolve_target() → sets _drag_target ('ring' or 'inner')
    ↓
Mouse move → _pick(pos, target=_drag_target)
    ├── zone == 'ring': dist check → atan2(dy, dx) → unwrap → threshold → _hue_rad → update()
    └── zone == 'inner': C = dist/inner_px, L = (dy/inner_px + 1)*0.5 → clicked(L, C)
    ↓
paintGL: shader renders ring at per-pixel atan + inner at (L, C, u_hue) — no gray snap
    ↓
Mouse release → _drag_target = None, _last_hue = None (ring release emits clicked(L, C) with last inner values)
```



### 7. SIGNAL FLOW FOR PALETTE SELECTION
```
ColorChipWidget.chip_clicked(hex)
    ↓
HarmonyStripWidget.chip_clicked(hex)
    ↓
PaletteObserver.palette_selected(hex_list)
    ↓
color_manager._on_palette_selected(hex_list)
    ↓
[Apply first color to foreground]
```

---

## NEXT DEVELOPMENT PRIORITIES

### Priority 1: Testing & Validation
- [ ] Test Palette Observer in live Krita (all 7 harmony types)
- [ ] Verify color application workflow (chip click → foreground)
- [ ] Test with 1-10 local colors (edge cases)
- [ ] Profile performance: response time for 10+ local colors

### Priority 2: UI Polish & Refinement
- [ ] Responsive font sizing for character profile labels
- [ ] Color chip hover effects (visual feedback)
- [ ] Strip reordering (drag-drop or UI controls)
- [ ] Scroll area optimizations for many strips

### Priority 3: Feature Expansion (Post-Phase 4)
- [ ] Caching layer (compute/cache/) for rapid re-generation
- [ ] Export harmony palettes to .gpl / .aco formats
- [ ] Save/load favorite harmony configurations
- [ ] Keyboard shortcuts for strip navigation

### Priority 4: Documentation
- [ ] API documentation (docstrings in core/models.py, compute/)
- [ ] Architecture walkthrough for contributors
- [ ] Color math explanation (why these 7 harmonies?)

### Priority 5: Performance Optimization
- [ ] Profile memory usage with many local colors
- [ ] Benchmark harmony generation (target: <100ms)
- [ ] Lazy-load strips (render only visible)

---

## KNOWN RISKS & MITIGATIONS

| Risk | Impact | Mitigation |
|------|--------|-----------|
| Mood system removal breaks old scripts | Medium | Kept stubs (on_mood_changed, get_hue_journey) |
| Fixed-height chips don't resize | Low | Changed to setMinimumHeight (flexible) |
| No caching → slow with many colors | Medium | Debounce at 150ms; cache/ module ready |
| Journey strip dead code in class | Low | Replaced with proper no-op stub; cleaned up |
| Palette refresh not debounced initially | Low | Fixed in PaletteObserver._debounce_timer |
| .pyc files clutter git status | Low | Fixed via .gitignore (`__pycache__/` + `*.pyc`) |
| QOpenGLFunctions not importable (Flatpak) | Medium | ctypes GL calls with libGLESv2.so fallback |
| atan2 discontinuity at ±π on ring drag | Low | Unwrap with _last_hue + 2π correction |
| GPU repaint on every mouse pixel | Low | 0.008 rad threshold filters redundant updates |

---

## METRICS & STATS

| Metric | Value |
|--------|-------|
| Total Python LOC | ~3,350 |
| Core modules | 3 (state, models, utils) |
| Compute modules | 3 (color_engine, interpreter, hue_journey_engine) |
| UI components | 8 (incl. oklch_wheel) |
| Public API methods preserved | 100% |
| Breaking changes | 0 |
| Files modified this session | 4 |
| Bug fixes applied | 1 (palette observer debounce) |
| New files | 5 (XEN_HUE_STATE.md, .gitignore, oklch_wheel.py, hue_journey_engine.py, tests/) |
| Bug fixes applied | 6 (+3 Hue‑Journey bugs) |
| Test coverage | 13 tests (hue_journey_engine) |

---

## SESSION SUMMARY (May 25, 2026) — Session 3

**Work Completed (Session 3):**
1. **Toolbar re-ordered** — Settings → LOCAL PALETTE → COLOR SWATCHES → HUE SHIFT GRID (`xen_hue.py`)
2. **Removed duplicate widget parents** — `local_palette_section`/`color_swatches_section` removed from `color_manager.main_layout` (only in toolbar)
3. **Re-added `setToolTip`** — Both `_make_slider_row` and `_make_slider_row_with_icon` now call `ivs.setToolTip(tooltip)`
4. **Slider thumb redesigned** — Circle → 1.5px vertical line; animates to 5px on hover with cubic easing (`parameter_slider.py`); `_thumb_t` hover target changed from 0.7 → 1.0
5. **Removed "Cool"/"Warm" side labels** — from Hue Journey Warm/Cool slider, track label "Warm/Cool" preserved
6. **Icon sizes reduced ~10%** — LIGHTING, MATERIAL PROPERTIES, LOCAL PALETTE buttons
7. **HUE SHIFT GRID moved to toolbar** — `grid_section` → `self.grid_section` for toolbar access
8. **Palette Observer refresh fix** — Moved `palette_observer.refresh()` out of `update_color_row()` (was restarting debounce timer constantly) into `slot_add_local_color()` / `slot_remove_local_color()` only
9. **PALETTE OBSERVER** — Reverted to collapsible (`CollapsibleSection`); separator before strips removed

**Bug fixes:** 1 (palette observer strips not rendering due to debounce timer never firing)
**Behavior changes:** slider thumb shape/animation; icons smaller; toolbar hierarchy; palette observer updates only on palette change

---


**Work Completed (Session 2):**
1. **Bug fixes** — 3 bugs fixed: `_build_hue_journey_ui` moved from nested function to class level; hue journey section moved after `left_side` definition; `_anchor_from_foreground` stub implemented.
2. **Hue‑Journey Engine** — `compute/hue_journey_engine.py` created with `HueJourneyParams`, `PBR_PRESETS` (4 materials), cubic-eased keyframe interpolation, `generate_hue_journey()` returning OKLCH keyframe lists. Self-contained OKLCH conversion math.
3. **UI wiring** — `_build_hue_journey_ui()` upgraded from placeholder to full control panel: anchor button, material `QComboBox`, 3 sliders (light direction, shadow strength, bounce strength), gradient preview strip (16 colour chips), live step-count label. All controls connected to `_regenerate_hue_journey()` which calls the engine in real time.
4. **`_anchor_from_foreground()` enhanced** — Now triggers `_regenerate_hue_journey()` after capture, immediately showing the gradient preview.
5. **Tests** — `tests/test_hue_journey_engine.py` with 13 unit tests covering interpolation edge cases, output validity, extreme parameters, anchor preservation, and presets.
6. **Documentation** — `XEN_HUE_STATE.md` updated with full Hue Journey architecture, signal flow, and metrics.

**Bug fixes:** 3 (nested function, left_side ordering, missing anchor method)

**New files:** `compute/hue_journey_engine.py`, `tests/__init__.py`, `tests/test_hue_journey_engine.py`

**Current Status:**
- All source files compile ✅
- 13 unit tests pass ✅
- Engine proven working via smoke test ✅
- Ready for Krita testing ✅

---

## FILE MODIFICATION TIMESTAMPS
- `color_manager.py` - May 25 (palette observer fix, icon sizes, slider tooltips, grid_section)
- `xen_hue.py` - May 25 (toolbar re-order, grid_section added)
- `ui/components/parameter_slider.py` - May 25 (thumb line, hover animation)
- `ui/components/palette_observer.py` - May 25 (separator removed)
- `XEN_HUE_STATE.md` - May 25 (updated)

---

## QUICK REFERENCE COMMANDS

```bash
# Run in Krita
# (Plugin auto-loads from ~/.config/krita/pykrita/)

# Test compilation
python3 -m py_compile color_manager.py xen_hue.py compute/hue_journey_engine.py ui/components/oklch_wheel.py ui/components/palette_observer.py

# Run unit tests
python3 -m unittest discover tests -v

# Check exports
python3 -c "from core import ApplicationState; print('✅ OK')"

# Find files
find . -name "*.py" -type f

# Line count
find . -name "*.py" -exec wc -l {} + | tail -1

# Git log
git log --oneline -10
```

---

## CONTACT / CONTINUATION

For future sessions:
1. Start by reading this file (XEN_HUE_STATE.md)
2. Check git log for recent commits
3. Run compilation + unit tests (see Quick Reference)
4. Test in live Krita environment
5. Update this file when architecture decisions change

**Key Points for Next Session:**
- OKLCHWheel (GPU) is the primary picker; OKLCHBox (CPU) is fallback
- Ring drag smoothness: atan2 unwrap + update threshold + gamut clamp (no gray snap) + near-center dead zone
- COLOR SWATCHES + LOCAL PALETTE always visible in toolbar_layout
- Chips round-tripped through OKLCH to match wheel rendering
- Palette Observer uses direct layout (no scroll) with dynamic height
- **Hue Journey** engine + UI wired; 4 materials, 3 sliders, gradient preview, 13 unit tests
- **ParameterSlider** replaced InlineValueSlider across all rows — Marmoset Toolbag style
- Next focus: Test in Krita, then full interactive L/C/H curve editors
