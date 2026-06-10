# Xen-Hue V2 Picker — Architecture Freeze

**Date:** 2026-06-10
**Status:** FROZEN — no modifications except bug fixes

---

## Architecture Diagram

```
            compute/color_kernel.py
            (single source of truth)
                   |
       +-----------+-----------+
       |                       |
   CPU geometry            GPU raster
   (markers, UV)          (pixels, SDF)
       |                       |
       v                       v
  color_kernel.py         GLSL fragment
  oklch_to_uv()           oklch_to_srgb()
  uv_to_oklch()           gamut_max_chroma()
  rgb_to_hsv()            smoothstep(SDF)
  hsv_to_oklch()
       |                       |
       v                       v
  ColorPickerState         paintGL()
  (uv_u, uv_v,            uniforms:
   slider_val,             u_mode, u_slider,
   mode, cmax)             u_Cmax, u_res
       |                       |
       +-----------+-----------+
                   |
            identical math
            (audit-enforced)
```

## Kernel Contract

**File:** `compute/color_kernel.py`
**Canonical source:** `compute/oklch.py` (KERNEL-PRIVATE)

| Function | Signature | Role |
|----------|-----------|------|
| `oklch_to_oklab` | `(L, C, h) → (L, a, b)` | Decompose LCH to Lab |
| `oklab_to_linear_rgb` | `(L, a, b) → (r, g, b)` | OKLab → linear sRGB (unclamped) |
| `oklab_to_rgb` | `(L, a, b) → (r, g, b)` | OKLab → sRGB [0,1], gamut-projected |
| `rgb_to_oklch` | `(r, g, b) → (L, hue, C)` | sRGB → OKLCH |
| `oklch_to_rgb` | `(L, C, h) → (r, g, b)` | OKLCH → sRGB, gamut-projected |
| `oklch_to_srgb_array` | numpy vectorized | Slider gradient rendering |
| `oklch_to_p3_array` | numpy vectorized | P3 slider gradient rendering |
| `gamut_max_chroma` | `(L, h) → float` | Binary search (40 iter) |
| `rgb_to_hsv` | `(r, g, b) → (h, s, v)` | For SV area geometry only |
| `hsv_to_oklch` | `(h, s, v) → (L, hue, C)` | For SV area geometry only |
| `oklch_to_uv` | `(L, C, hue, mode, cmax) → (u, v)` | Canonical projection |
| `uv_to_oklch` | `(u, v, mode, slider, cmax) → (L, C, hue)` | Canonical inverse |

**Rules:**
- No module may import from `compute/oklch.py` except `color_kernel.py`
- All color math goes through the kernel
- `scripts/audit_color_kernel.py` enforces this

## GPU Raster Contract

**File:** `ui/components/color_area.py` → `_FRAG_SRC`

### GLSL → Kernel Parity

| GLSL Function | Kernel Function | Constants Match |
|---------------|-----------------|-----------------|
| `oklab_to_linear_srgb` | `oklab_to_linear_rgb` | All 15 matrix constants exact |
| `srgb_gamma` | `linear_to_srgb` | Threshold, 12.92, 1.055, 0.055 exact. Exponent `1.0/2.4` exact |
| `oklch_to_srgb` | `oklch_to_rgb` | cos/sin decomposition identical |
| `gamut_max_chroma` | `gamut_max_chroma` | Same algorithm, GPU: 10 iter / tolerance 0.001. CPU: 40 iter / tolerance 1e-6 |

### GLSL Uniforms

| Uniform | Source | Type |
|---------|--------|------|
| `u_mode` | `self._state.mode` | float (0/1/2) |
| `u_slider` | `self._state.slider_val` | float (radians or L) |
| `u_Cmax` | `self._state.cmax` | float (0.37 or 0.50) |
| `u_res` | `(width, height)` | vec2 |

### Rendering Pipeline

```
UV → OKLCH → OKLAB → linear RGB → sRGB gamma → SDF alpha → output
         |                                |
    gamut_max_chroma()              smoothstep(-fwidth, fwidth, sdf)
```

- No `discard()` — alpha compositing only
- No `mix(bg, ...)` — background-independent
- VBO: interleaved `[pos, uv]`, 4 vertices, `GL_TRIANGLE_STRIP`

## Marker Projection Contract

**File:** `ui/components/color_area.py` → `_project_marker_to_uv()`

All markers project through the kernel's `oklch_to_uv()`.

| Mode | UV Projection | Slider Role |
|------|---------------|-------------|
| OKLCH_CL | `u = C/cmax, v = L` | slider = hue (not in UV) |
| OKLCH_HC | `u = hue/2π, v = C/cmax` | slider = L (not in UV) |
| HSV_SV | `OKLCH → RGB → HSV → (S, V)` | slider = hue (drives RGB conversion) |

**Rules:**
- Markers recomputed from kernel every frame in `_on_render_tick`
- No cached "old hue" — always `self._state.slider_val`
- UV quantized to `1/2048` before projection

## Frame Coherence Contract

**V2.2 stability layer on top of V2.**

| Mechanism | Implementation | Purpose |
|-----------|---------------|---------|
| Frame coherence lock | `_frame_id()` hash | Skip GPU re-render if state unchanged |
| Sub-pixel UV stabilization | `_quantize_uv()` at `1/2048` | Eliminate shimmer at gamut edges |
| Hue wrap stability | `_hue_wrap_delta()` shortest path | Fix HSV 0/2π boundary flicker |
| GPU frame cache | Uniform skip on cache hit | Avoid redundant uniform uploads |
| Marker stability filter | `lerp(prev, target, 0.35)` | Eliminate marker vibration under drag |

### Quantization

```
UV_QUANT = 1.0 / 2048.0
u = round(u / UV_QUANT) * UV_QUANT
v = round(v / UV_QUANT) * UV_QUANT
```

Applied at: `_pos_to_uv()`, `_project_marker_to_uv()`

### Validation

`validate_frame_consistency()` returns:
- `uv_stability_score`
- `hue_wrap_jitter_detected`
- `marker_flicker_index`
- `gpu_cache_hit_ratio`

## Numerical Audit Results

**Audit date:** 2026-06-10
**Samples:** 1000 per mode

| Test | CL | HC | SV |
|------|----|----|-----|
| Roundtrip ΔL | 0.00e+00 | 0.00e+00 | — |
| Roundtrip ΔC | 2.78e-17 | — | — |
| Roundtrip ΔH | — | 4.44e-16 | — |
| Roundtrip ΔRGB | — | — | 0.15 avg (gamut projection) |
| Marker projection | exact | exact | 0.14 avg (gamut projection) |
| HSV boundary | smooth | smooth | smooth |
| Gamut edge | stable | stable | stable |
| Quantization | idempotent | idempotent | idempotent |
| Kernel imports | 0 violations | 0 violations | 0 violations |

## Known Acceptable Limitations

### SV Gamut Projection Loss

HSV-SV mode roundtrip is lossy because:
1. `oklch_to_uv` converts OKLCH → RGB via `oklch_to_rgb()` which applies gamut projection
2. Gamut projection clamps chroma to `gamut_max_chroma(L, hue)`
3. This changes the color before HSV extraction

**This is correct behavior.** The GPU shader applies the same gamut clamping via SDF alpha masking. CPU and GPU produce identical visual output for the same inputs.

**Impact:** 67% of random OKLCH inputs are gamut-clipped in sRGB. Average ΔRGB = 0.15. No visual artifact — the clipped colors are at the gamut boundary where the SDF alpha handles visibility.

### GLSL Precision

- GLSL `gamut_max_chroma`: 10 iterations, tolerance 0.001 (sufficient for 8-bit)
- Python `gamut_max_chroma`: 40 iterations, tolerance 1e-6
- Gamma exponent: GLSL `0.4166667` vs Python `1/2.4 = 0.4166666...` — 3.3e-8 delta, invisible

---

**This document defines the V2 picker baseline. V3 development must not modify V2 architecture except for bug fixes.**
