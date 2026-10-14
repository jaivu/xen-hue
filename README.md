# Xen-Hue — Physically-Based Color Picker for Krita

A production-grade color picker for digital painting with physically-based lighting, material-aware shading, and atmospheric perspective.

![xen_hue ui](./ui.png)

## Features

### 4-Color Physically-Based Mix
- **Base** — your local color
- **Illuminated** — full key + ambient + specular
- **Shadow** — ambient-only with chroma preservation, SSS lift, hue shift
- **Rim** — full key + ambient + the independent third light at the edge

### Material System
- 49 built-in material presets (metals, skin, cloth, wood, stone, glass, organic, plastic)
- 6 material parameters: roughness, metallic, subsurface scattering, AO, hue shift amount/warmth
- Favorites, recents, per-category memory, import/export profiles

### Lighting Controls
- **Key Light** — color, intensity, Kelvin temperature + green/magenta tint
- **Ambient Fill** — color, intensity
- **Rim / Third Light** — independent color and intensity; defaults to black + 0%
- **Exposure (EV)** — scene brightness in stops; scales key, ambient and rim equally
- **Tonemapping** — Reinhard / Reinhard Luminance / ACES
- **IOR** — dielectric specular strength

The Rim source adds light in linear RGB before tonemapping. Black or 0% adds
nothing and leaves key/ambient unchanged. To enable it, pick a foreground color,
Ctrl+click the **Rim** color chip, then raise **Rim** intensity. The fourth output
chip previews key + ambient + rim; while rim is off it matches the Key chip.

The render ramp and cube use a fixed lit-edge approximation, not a directional
3D light solver. **RIM+** applies a 60% radiance boost to the same source in the
main Rim chip, ramp edge and cube; it is disabled when Rim is black or off. Old ground/bounce settings are not migrated
to the new source, so an update starts with the third light disabled.

Presets share the Temp slider's Kelvin conversion, update temperature/tint before
rendering and saving, and preserve your third light settings. Custom lighting is
retained on restart. Ambient choices are artistic lighting setups.

### Shading Ramps
- **12-step Render Ramp** — continuous shadow→key sweep using same physics as 4-color mix
- **Value Tools** (collapsed by default) — 7-step Value Ladder plus 9-step grayscale reference. Lighting uses the key/ambient lightness ladder; Stylized adds material hue/chroma variation. Rim does not affect this value-planning ladder.
- **Color Variations** — optional fixed hue alternatives across a value range; collapsed by default. − → + and + → − describe rotation direction, not guaranteed warm/cool shifts.

### Palette layout
- **Color Swatches + Hue Journey** share a workspace: side by side at widths of 600px or more, stacked in narrower docks.
- The lower container (Local Palette, Color Swatches with optional Value Tools, Hue Journey and Color Variations) stays sticky. Only the upper controls scroll.
- Compact target chips and influence sliders retain the saved Hue Journey settings; click the 16-step palette to paint.
- **Shadow hue** beside the Shading Ramp controls the ramp and physical LDT cube: Auto follows key temperature, −Hue/None/+Hue force negative/no/positive shadow rotation. The bias fades toward the lit side.
- **Shift** is shared with Hue Journey's baseline variation strength. Hue Journey target influence sliders remain separate; Color Variations uses a fixed comparison.
- Auto adds no rotation at 4500–6500K. Rotation direction alone does not guarantee a warm or cool tint.
- Rim color capture updates the Rim chip, ramp edge and cube. Choose a foreground color, Ctrl+click the Lighting Rim chip, then raise its intensity above 0%. Normal click picks the current light color. RIM+ is a session toggle shared across these previews.
- The HUD keeps the palettes together and restores the dock's previous expanded/collapsed states when closed.

### Hue Journey
- **16-step palette** — highlight → local anchor → shadow → bounce → deep shadow, following the active local color and material controls.
- Click the Highlight, Shadow or Bounce target swatch to choose a color. Raise its strength above **0%** to tint that zone; the local anchor stays unchanged.
- **Preserve Value** (on by default) keeps the original journey's OKLab lightness curve while blending hue and chroma. Turn it off to also blend target lightness.
- Targets blend in OKLab; display colors use the shared kernel's sRGB gamut mapping.
- Click a generated palette swatch to set Krita's foreground color. Target colors, strengths and Preserve Value are saved with plugin settings; **Reset** restores zero target influence.
- These controls affect the Hue Journey palette. Its Bounce target is a reflected-color palette zone, independent of the Lighting panel’s Rim source.

If updating an existing installation, fully close Krita before copying all
source files into its `pykrita/xen_hue` folder, then reopen Krita. Keep an existing
compatible `lib_xen.so` when using a source ZIP. The panel supports the older
Hue Journey parameter schema while keeping target colors and Preserve Value active.

### Atmospheric Perspective (NEW in v1.0)
- **Depth Slider (0–100%)** — realistic aerial haze:
  - Chroma reduced to 30% at far distance
  - Hue lerped 40% toward ambient color
  - Lightness lifted toward 0.75
  - Stronger in shadows (t→0), subtle in highlights
- Applied to: 4-color mix (shadow/rim), 12-step ramp and LDT cube

### Local Palette
- Up to 24 local color chips with optional material binding
- Ctrl+click to set foreground, right-click for material picker
- Lock swatches to prevent accidental changes

### Advanced
- **Hue Shift** — artistic shadow hue rotation with strength; see Shadow hue beside the ramp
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