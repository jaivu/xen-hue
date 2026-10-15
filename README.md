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

### Local palette persistence

Pinning, removing, clearing and selecting local colors save immediately. Palette
imports support Append and Replace, validate finite display RGB/alpha in [0,1],
and enforce 24 local colors. A failed import keeps the existing palette; invalid
rows are reported when valid rows can still be imported. Deleting another swatch
preserves the selected color; deleting the selected swatch restores the chosen
neighbor's material binding. Native color copies preserve the original channel
layout/profile, including float RGB and CMYK.

### Lighting Controls
- **Key / Ambient / Rim intensity** — independent linear radiance strengths, 0–100%; these are not lumens, lux, blend opacity or perceptual brightness. The track has extra travel near zero, shows 0.1% precision, and arrow keys adjust 0.1%. Presets and saved percentages retain their meaning.
- **Temp (1000–20000 K)** — approximate blackbody RGB for the Key. Moving Temp or Tint replaces a manually captured Key color.
- **Exposure (−6…+6 stops)** — `gain = 2**EV`, applied once to total scene radiance. +1 doubles radiance; −1 halves it. This is exposure compensation, not photographic absolute EV. Default 2.32 retains the legacy gain of about 5.
- **Lighting Options** (collapsed) — useful optional Tint, Haze and tonemap controls.
- **Tint** — artistic green (+) / magenta (−) offset; not measured Duv or a calibrated camera correction.
- **Tonemap** — per-channel Reinhard, luminance Reinhard with display peak normalization, or Narkowicz filmic approximation (saved `aces` mode). Filmic is not the full ACES pipeline.
- **IOR** (Material Properties) — normal-incidence dielectric Fresnel `F0 = ((IOR−1)/(IOR+1))²`; assumes air outside the material. Metals use a tinted reflectance approximation.

Light capture, chips, ramps, LDT snapshots and saved light RGB use the same
canvas-rendered QColor values as foreground picking. Native Krita channels
(`componentsOrdered`) are not display RGB; wide-gamut/linear RGB, CMYK and Lab
must pass through Krita's display renderer first. Computed chips stay canonical
RGBA until picked; they are not written into a copy of the document's native
color model. This follows the plugin's display-referred sRGB palette convention;
it is not an ICC-managed, monitor-independent scene-linear renderer.

A small Ambient percentage can visibly lift a dark shadow. Default Exposure
+2.32 EV multiplies every light by about 5; sRGB and perceived lightness are
nonlinear. In an isolated neutral diffuse example (50% gray albedo, white ambient,
IOR1), 3% ambient produces about 19.3% sRGB gray / 31.4% OKLab lightness. This is
still 3% linear input radiance, not 3% visible brightness. Try 0.1–1% for a subtle
fill, or lower Exposure to reduce all lights. A bright source color also emits
more than a dark one at the same intensity. Captured colors are never normalized
to full saturation/brightness. After updating, recapture lights saved by an old
version if they already look wrong; those settings did not retain profile metadata.

All sources are decoded from sRGB and added in linear RGB. Diffuse reserves the
Fresnel reflection budget and the specular weight is bounded; AO multiplies only
ambient surface illumination, independently of the key. Exposure follows source
addition and haze; tonemapping and sRGB encoding occur once.

The material response remains a palette approximation: no surface normals,
light positions, microfacet integration, spectral scattering or measured radiometry.
Roughness controls a bounded highlight approximation with a broad reflection
baseline so rough metals retain their color; it is not a physically integrated lobe. Artistic hue/SSS adjustments
and P3 chroma widening are separate styling operations. This is not a calibrated
3D renderer, even though its linear addition, exposure, Fresnel and haze formulas
follow their physical models.

Rim starts black at 0%. Pick a foreground color, Ctrl+click the **Rim** color chip,
then raise its intensity. Black or 0% contributes nothing. The fourth chip previews
key + ambient + rim; with Rim off it equals Key, including haze.
The ramp/cube use an artistic fixed edge profile. **RIM+** adds 60% to this source
in all three previews and is disabled while the source is off. Saved legacy bounce
settings do not enable the new rim. Hue Journey Bounce remains a separate target.

**Classic** sits beside the LDT cube's expand button. Unchecked (default), the
cube follows live Lighting. Checked, it uses the classic color model; Lighting
still affects the swatches/ramp. Returning to live mode reads the latest Lighting
and Local color. This is a session toggle.

Live LDT performance: activation renders one preview with the latest scene.
Continuous lighting edits coalesce into 33ms updates. The preview uses a 13×9
sample grid; after 120ms without another cube update, final rendering runs in a
background worker. Final sampling and color math are unchanged. Only the newest
scene can replace the image; intermediate requests and stale results are dropped.
Foreground marker searches also run in a worker and cache recent results.
Palette clicks no longer have a 1.5-second cooldown; matching native press/release
and replay guards remain. Collapsed Value Tools/Color Variations defer their math
until opened. Python workers still share the GIL, so responsiveness depends on
hardware and scene settings; P3 can remain more expensive.

Presets share the Temp conversion, update temperature/tint before rendering,
preserve your third source, and retain custom lighting on restart. Ambient colors
and relative strengths are artistic setups, not measured illuminant datasets.

### Shading Ramps
- **12-step Render Ramp** — continuous shadow→key sweep using same physics as 4-color mix
- **Value Tools** (collapsed by default) — 7-step Value Ladder plus 9-step grayscale reference. Lighting uses the key/ambient lightness ladder; Stylized adds material hue/chroma variation. Rim does not affect this value-planning ladder.
- **Color Variations** — optional fixed hue alternatives across a value range; collapsed by default. − → + and + → − describe rotation direction, not guaranteed warm/cool shifts.

### Palette layout
- **Color Swatches + Hue Journey** share a workspace: side by side at widths of 600px or more, stacked in narrower docks.
- The lower container (Local Palette, Color Swatches with optional Value Tools, Hue Journey and Color Variations) stays sticky. Only the upper controls scroll.
- Compact target chips and influence sliders retain the saved Hue Journey settings; click the 16-step palette to paint. Click a Highlight/Shadow/Bounce target to open its color picker, or Ctrl+click to capture the current canvas foreground. Influence stays unchanged; raise it above 0% to affect the journey.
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

### Atmospheric Haze
- **Haze** replaces Depth in Lighting Options; 0% is clear.
- Homogeneous Beer–Lambert extinction: optical thickness `tau = 3 × amount`, transmission `T = exp(−tau)`.
- Scene-linear output is `T × surface radiance + (1−T) × airlight`, before exposure/tonemapping.
- Ambient RGB **and intensity** define the constant airlight. With ambient off, haze absorbs light; it invents no blue tint or gray lift. With all lights off, rendered outputs stay black.
- 100% means about 5% transmission; it does not mean a distance in meters. No wavelength-dependent scattering or geometry is simulated.
- The same optical thickness applies to Key/Shadow/Rim outputs, the ramp and cube; Local is the unlit albedo reference. Optional artistic styling can adjust these results afterward.
- Saved depth amounts are retained, but their visual effect changes to this model. Reset clears haze.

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
