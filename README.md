# Xen-Hue — Physically-Based Color Picker for Krita

A production-grade color picker for digital painting with physically-based lighting, material-aware shading, and atmospheric perspective.

![xen_hue ui](./ui.png)

## Features

### 4-Color Physically-Based Mix
- **Base** — your local color
- **Illuminated** — full key + ambient + specular
- **Shadow** — ambient-only with chroma preservation, SSS lift, hue shift
- **Bounce** — ground-colored indirect fill

### Material System
- 49 built-in material presets (metals, skin, cloth, wood, stone, glass, organic, plastic)
- 6 material parameters: roughness, metallic, subsurface scattering, AO, hue shift amount/warmth
- Favorites, recents, per-category memory, import/export profiles

### Lighting Controls
- **Key Light** — color, intensity, Kelvin temperature + green/magenta tint
- **Ambient Fill** — color, intensity
- **Ground Bounce** — color, intensity
- **Exposure (EV)** — scene brightness in stops
- **Tonemapping** — Reinhard / Reinhard Luminance / ACES
- **IOR** — dielectric specular strength

### Shading Ramps
- **12-step Render Ramp** — continuous shadow→key sweep using same physics as 4-color mix
- **7-step Physical Shading Ramp** — key irradiance steps (shadow→highlight) with specular peek
- **Value Range** — HSV value sweep with rim toggle
- **Halftone Grid** — material-driven chromatic journey (highlight→anchor→shadow→bounce→deep terminator)

### Atmospheric Perspective (NEW in v1.0)
- **Depth Slider (0–100%)** — realistic aerial haze:
  - Chroma reduced to 30% at far distance
  - Hue lerped 40% toward ambient color
  - Lightness lifted toward 0.75
  - Stronger in shadows (t→0), subtle in highlights
- Applied to: 4-color mix (shadow/bounce), 12-step ramp, 7-step physical ramp, shading ramp swatches

### Local Palette
- Up to 24 local color chips with optional material binding
- Ctrl+click to set foreground, right-click for material picker
- Lock swatches to prevent accidental changes

### Advanced
- **Hue Shift** — shadow hue rotation (warm/cool) with strength
- **Shadow Chroma Compression / Highlight Expansion** — perceptual controls
- **Tonemap Modes** — Reinhard / Reinhard Luminance / ACES
- **Value Colorize** — preserve tonal value while coloring (grayscale-first workflow)
- **Auto-Mix** (legacy, env-gated) — stroke-variable shadow model

### Keyboard Shortcuts
| Key | Action |
|-----|--------|
| `Ctrl+L` | Lock/Unlock swatches |
| `Ctrl+B` | Capture material binding |
| `Ctrl+Shift+B` | Clear binding |
| `Ctrl+P` | Add local color |
| `K/L` | Nudge AO / value (mode-dependent) |
| `Ctrl+M` | Toggle auto-mix |
| `Ctrl+Shift+M` | Toggle auto-mix smudge |
| `Ctrl+Shift+V` | Toggle value colorize |

## Install

### Prerequisites
- Rust toolchain (`rustup`)
- `cargo install just`

### Build & Deploy
```bash
# Linux
just distribute

# Windows (PowerShell)
just --shell powershell.exe --shell-arg -c distribute_win
```

This builds the Rust crate (`lib_xen.so` / `xen.dll`), copies it to the plugin root, and packages everything.

### Manual Install in Krita
1. Settings → Manage Resources → Open Resource Folder
2. Open `pykrita` folder
3. Copy `xen_hue.desktop` into `pykrita`
4. Copy the built `xen_hue` folder into `pykrita`
5. Restart Krita → Settings → Dockers → Xen-Hue

## Build Commands

```bash
just build       # Debug build
just release     # Release build
just distribute  # Release + copy .so to project root
just start       # Launch Krita AppImage with testing.kra
just test        # Full test suite (unit + audit scripts)
```

## Architecture

```
app.py                      # Thin coordinator
color_manager.py            # Main UI + event handlers (~3100 LOC)
xen_hue.py                  # Krita DockWidget, keyboard shortcuts, canvas events
core/
  state.py                  # Properties, persistence, local colors
  models.py                 # MaterialProfile, LocalColorSlot
  utils.py                  # Light, debounce, conversions
compute/
  color_kernel.py           # SINGLE SOURCE OF TRUTH for color math (OKLCH, light_radiance, atmospheric_perspective)
  shading_ramp.py           # 12-step + 7-step render ramps
  color_engine.py           # 4-color pipeline (base/illuminated/shadow/bounce)
  material_bias.py          # 6 material effects in OKLCH
  hue_journey_engine.py     # Chromatic journey generator
  auto_mix.py               # Legacy auto-mix subsystem
  wada_sanzo.py             # 159 colors + 348 palettes
ui/components/              # Reusable widgets (ParameterSlider, ColorBtn, CollapsibleSection, etc.)
xen_lib/                    # Rust crate → lib_xen.so (PyO3): mix_pigment, hue_shift_uv, value_shift, saturation_shift, to_hsluv
```

**Kernel Import Rule:** All color math MUST go through `compute/color_kernel.py`. Direct imports from `oklch.py` are violations caught by `scripts/audit_color_kernel.py`.

## Testing

```bash
just test  # Runs all standalone checks:
  - test_hue_journey_engine.py
  - multi_anchor_sweep.py
  - perceptual_amplitude_audit.py
  - reconciliation_audit.py
  - visual_distinctiveness_audit.py
  - audit_color_kernel.py
  - validate_material_bias.py
```

## Debug Logging

Set `XENHUE_DEBUG=1` for full tracebacks in `~/xen_hue_shift_debug.log`.

## License

MIT