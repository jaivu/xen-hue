"""Physical LDT cube colour field (compute/ldt_physical.py).

Same layout as the reference LDT cube: the two front faces share ONE continuous map, plus a top face.

  front faces   horizontal   t = (xn+1)/2 = key-light fraction (left = darks, right = lights)
                vertical     r = cube edge coordinate, 0 at the top edge .. 1 at the bottom edge.
                             The Local's OKLCH chroma is scaled by (1-r) BEFORE it is lit, so the top
                             edge is exactly the Shading Ramp of the Local and the bottom edge is the
                             lit neutral grey ramp (same S = 1 - r as the classic cube).
  top face      temperature  RELATIVE to the scene lighting. The middle of the face (q = 0.5) is exactly the
                             current lighting; the left is warmer and the right cooler than the current
                             Temp (K) by up to TOP_SPAN_MIRED (mired-linear), at constant lightness (the
                             lit t=0.75 tone). Moving the Temp (K) slider / choosing a preset moves the
                             whole sweep, so the top face always answers "what if my light were warmer
                             or cooler than it is now?".

Every colour is rendered by the same physics as the Shading / Physical ramps (light_radiance + independent rim + atmosphere + the P3 widening) from the live Lighting state, so Key / Ambient / Temp /
Tint / Exposure / IOR / Tonemap / material / RIM / P3 move the cube exactly like they move the ramps.

Kernel-import rule: ALL colour math comes from compute.color_kernel.
Kernel order trap:  rgb_to_oklch -> (L, hue_rad, C);  oklch_to_rgb(L, C, hue_rad).
"""
from __future__ import annotations

import math
from bisect import bisect_right
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Optional, Tuple

from ..geometry import UNIT_Y_MAX, UNIT_Y_MIN, EDGE_RATIO, clamp_unit, cube_coords
from .color_kernel import (
    light_radiance, rim_edge_factor, kelvin_to_rgb, neutral_weight,
    rgb_to_oklch, rgb_to_hsv, oklch_to_rgb_clipped, _srgb_to_linear, _linear_to_srgb,
)
from .shading_ramp import (
    srgb_to_p3_widened, apply_shadow_temperature_bias,
    _apply_subsurface_warmth, _oklab_lightness,
    _solve_t_for_lightness,
)

RGB = Tuple[float, float, float]
T_TOP = 0.75                  # lit tone the top face shows (below the rim, above the penumbra)
TOP_SPAN_MIRED = 120.0        # how far the top face sweeps to each side of the current Temp (K)
K_MIN, K_MAX = 1000.0, 20000.0   # the sweep never leaves this range (kelvin_to_rgb is valid 1000-40000)


@dataclass(frozen=True)
class Lighting:
    """Snapshot of everything the ramps read from the app."""
    key_rgb: RGB
    key_i: float
    amb_rgb: RGB
    amb_i: float
    ground_rgb: RGB          # legacy name for third/rim RGB
    bounce_i: float          # legacy name for third/rim intensity
    exposure_ev: float = 2.32
    ior: float = 1.5
    tonemap: str = "reinhard"
    roughness: float = 0.5
    metallic: float = 0.0
    ao: float = 1.0
    depth: float = 0.0          # atmospheric perspective
    rim: float = 0.0            # RIM+ boost: 0.6 when on, applied to the third source
    to_p3: bool = False         # P3 button: widen the gamut exactly like the Shading Ramp
    tint: float = 0.0           # Tint slider (green <-> magenta), used by the top-face Kelvin sweep
    temp_k: float = 5500.0      # current Temp (K) slider value: the centre of the top-face sweep
    hue_shift_amount: float = 0.0
    hue_shift_grid_mode: int = 0
    subsurface: float = 0.0     # material SSS amount; only used when subsurface_warmth is on
    equal_lightness_steps: bool = False   # Equal L button: remap t to equal OKLab lightness
    subsurface_warmth: bool = False       # SSS button: warm the shadow side like the ramp


def lighting_from_app(app, rim=None, to_p3: bool = False,
                      equal_lightness_steps: bool = False,
                      subsurface_warmth: bool = False) -> Lighting:
    """Build the snapshot from the live app (same fields _refresh_shading_ramp reads).
    Rim defaults to the shared session boost. P3 / Equal-L / SSS remain explicit UI toggles."""
    from ..core.display_color import display_rgba
    if rim is None:
        rim = getattr(app, "rim_boost", 0.0)

    def srgb(mc):
        r, g, b, _ = display_rgba(mc, getattr(app, "canvas", None))
        return (r, g, b)

    return Lighting(
        key_rgb=srgb(app.main_light.color), key_i=app.main_light.intensity,
        amb_rgb=srgb(app.ambient_light.color), amb_i=app.ambient_light.intensity,
        ground_rgb=srgb(app.ground_color), bounce_i=app.bounce_intensity,
        exposure_ev=app.exposure_ev, ior=app.ior, tonemap=app.tonemap_mode,
        roughness=app.surface_roughness, metallic=app.metallic, ao=app.ao_factor,
        depth=app.atmospheric_depth, rim=rim, to_p3=to_p3,
        tint=float(getattr(app, "light_tint", 0.0)),
        temp_k=float(getattr(app, "light_temp_k", 5500.0)),
        hue_shift_amount=float(getattr(app, "hue_shift_amount", 0.0)),
        hue_shift_grid_mode=int(getattr(app, "hue_shift_grid_mode", 0)),
        subsurface=float(getattr(app, "subsurface_scattering", 0.0)),
        equal_lightness_steps=bool(equal_lightness_steps),
        subsurface_warmth=bool(subsurface_warmth),
    )


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def ramp_rgb(base: RGB, t: float, lt: Lighting) -> RGB:
    """One Shading-Ramp sample. Mirrors compute.shading_ramp.build_render_ramp, per t instead of
    per list (key + ambient + rim + atmosphere, then the P3 widening last)."""
    return _ramp_cached(tuple(base), t, lt)


def _radiance_sample(base: RGB, t: float, lt: Lighting) -> RGB:
    """The lit sample the ramp's bisection and the cube share: sRGB before hue bias, SSS and P3.
    Must stay argument-for-argument identical to build_render_ramp's internal _sample()."""
    key_gain = 2.0 ** lt.exposure_ev
    return light_radiance(base, lt.key_rgb, lt.key_i, lt.amb_rgb, lt.amb_i,
                          t, 1.0, lt.roughness, lt.metallic, lt.ao,
                          key_gain=key_gain, ior=lt.ior, tone_mode=lt.tonemap,
                          spec_extra=0.0, atmospheric_depth=lt.depth,
                          rim_rgb=lt.ground_rgb, rim_i=lt.bounce_i,
                          rim_factor=rim_edge_factor(t, lt.rim))


@lru_cache(maxsize=4096)
def _endpoint_lightness(base: RGB, lt: Lighting) -> Tuple[float, float]:
    """OKLab lightness of the t=0 and t=1 samples (before hue bias), cached per (base, lt).
    The equal-lightness solve needs them for every pixel, so they are not recomputed."""
    return (_oklab_lightness(_radiance_sample(base, 0.0, lt)),
            _oklab_lightness(_radiance_sample(base, 1.0, lt)))


def _equal_lightness_t(base: RGB, t: float, lt: Lighting) -> float:
    """Remap the cube's key fraction t to the ramp's equal-lightness step position."""
    if t <= 0.0:
        return 0.0
    if t >= 1.0:
        return 1.0
    l_lo, l_hi = _endpoint_lightness(base, lt)
    if l_hi - l_lo <= 1e-4:                               # flat/black ramp: keep linear t
        return t
    target = l_lo + (l_hi - l_lo) * t
    return _solve_t_for_lightness(
        lambda u: _radiance_sample(base, u, lt), target, l_lo, l_hi)


@lru_cache(maxsize=8192)
def _ramp_cached(base: RGB, t: float, lt: Lighting) -> RGB:
    if lt.equal_lightness_steps:                          # Equal L button
        t = _equal_lightness_t(base, t, lt)
    col = _radiance_sample(base, t, lt)
    if lt.subsurface_warmth and lt.subsurface > 0.01:    # SSS button: same fade as the ramp
        w = neutral_weight(rgb_to_hsv(*base)[1])
        if w > 0.0:
            col = _apply_subsurface_warmth(col, t, lt.subsurface, w)
    col = apply_shadow_temperature_bias(
        col, t, temp_k=lt.temp_k, hue_shift_amount=lt.hue_shift_amount,
        hue_shift_grid_mode=lt.hue_shift_grid_mode,
    )
    if lt.to_p3:                                          # P3 button
        col = srgb_to_p3_widened(col)
    return col


# ---------------------------------------------------------------- faces
def desaturate(base: RGB, r: float) -> RGB:
    """Scale the Local's OKLCH chroma by (1-r) at constant lightness and hue."""
    if r <= 0.0:
        return tuple(base)
    L, H, C = rgb_to_oklch(*base)
    return oklch_to_rgb_clipped(L, C * (1.0 - min(1.0, r)), H)


def front_rgb(base: RGB, t: float, r: float, lt: Lighting) -> RGB:
    return ramp_rgb(desaturate(base, r), t, lt)


def kelvin_at(q: float, temp_k: float) -> float:
    """Top-face position q (0 = warm end, 0.5 = the current Temp (K), 1 = cool end) -> Kelvin,
    linear in mired and clamped to [K_MIN, K_MAX]."""
    q = max(0.0, min(1.0, q))
    m = 1e6 / max(1.0, temp_k) + TOP_SPAN_MIRED * (1.0 - 2.0 * q)
    return 1e6 / max(1e6 / K_MAX, min(1e6 / K_MIN, m))


def _swept_key(lt: Lighting, q: float) -> RGB:
    """The current key light shifted warmer/cooler by the colour ratio between kelvin_at(q) and the
    current Temp (K). Relative on purpose: at q = 0.5 the ratio is 1, so the middle of the top face is
    EXACTLY the current lighting even if the key colour came from a preset or a custom pick."""
    if q == 0.5:
        return tuple(lt.key_rgb)
    now = _srgb_to_linear(kelvin_to_rgb(lt.temp_k, lt.tint))
    sweep = _srgb_to_linear(kelvin_to_rgb(kelvin_at(q, lt.temp_k), lt.tint))
    current = _srgb_to_linear(lt.key_rgb)
    key = [c * (w + 1e-6) / (n + 1e-6) for c, w, n in zip(current, sweep, now)]
    peak = max(key) or 1.0
    scale = max(current) / peak                     # preserve peak linear radiance
    return _linear_to_srgb(tuple(min(1.0, c * scale) for c in key))


def top_rgb(base: RGB, q: float, lt: Lighting) -> RGB:
    """Temperature face: the lit tone t=T_TOP of the Local under the current key light shifted
    warmer/cooler by q, re-lit at the lightness of the current lighting so only the temperature changes."""
    l_ref = rgb_to_oklch(*ramp_rgb(base, T_TOP, lt))[0]
    col = ramp_rgb(base, T_TOP, replace(lt, key_rgb=_swept_key(lt, q)))
    _, H, C = rgb_to_oklch(*col)
    return oklch_to_rgb_clipped(l_ref, C, H)


def cube_rgb(base: RGB, xn: float, yn: float, lt: Lighting) -> RGB:
    xn, yn = clamp_unit(xn, yn)
    face, _p, q, r = cube_coords(xn, yn)
    col = top_rgb(base, q, lt) if face == "top" else front_rgb(base, (xn + 1.0) / 2.0, r, lt)
    return tuple(max(0.0, min(1.0, c)) for c in col)


# ---------------------------------------------------------------- inverse (marker sync)
def _oklab(rgb: RGB) -> Tuple[float, float, float]:
    L, H, C = rgb_to_oklch(*rgb)
    return L, C * math.cos(H), C * math.sin(H)


def nearest_position(base: RGB, rgb: RGB, lt: Lighting,
                     max_err: float = 0.03) -> Optional[Tuple[float, float, float]]:
    """Marker sync: (xn, yn, err) of the cube point closest to `rgb`, or None when the colour is
    not on this cube (don't snap the marker to a wrong place)."""
    tgt = _oklab(rgb)

    def err(x: float, y: float) -> float:
        return math.dist(_oklab(cube_rgb(base, x, y, lt)), tgt)

    best = (1e9, 0.0, 0.0)
    for i in range(33):
        x = -1.0 + 2.0 * i / 32
        lo, hi = -EDGE_RATIO * (2.0 - abs(x)), 1.0 - EDGE_RATIO * abs(x)
        for j in range(17):
            y = lo + (hi - lo) * j / 16
            e = err(x, y)
            if e < best[0]:
                best = (e, x, y)
    e, x, y = best
    sx, sy = 2.0 / 32, (UNIT_Y_MAX - UNIT_Y_MIN) / 16
    for _ in range(14):
        cands = []
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                cx, cy = clamp_unit(x + dx * sx, y + dy * sy)
                cands.append((err(cx, cy), cx, cy))
        e, x, y = min(cands)
        sx, sy = sx / 2, sy / 2
    return (x, y, e) if e <= max_err else None


# ---------------------------------------------------------------- fast whole-cube render
def _lerp1(arr, f: float) -> RGB:
    i = max(0, min(len(arr) - 2, int(f)))
    t = max(0.0, min(1.0, f - i))
    a, b = arr[i], arr[i + 1]
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)


def _t_nodes(gt: int):
    """Uniform t nodes, plus a dense band over 0.72..1.0 where the RIM ramp, the specular end and the
    P3 gamut clamp bend fast (only for full-quality grids)."""
    nodes = {round(i / (gt - 1), 6) for i in range(gt)}
    if gt >= 25:
        nodes |= {round(0.72 + 0.01 * k, 6) for k in range(29)}
    return sorted(nodes)


def _bilerp(nodes, i: int, w: float, fy: float) -> RGB:
    """Interpolate the node table: along t with the precomputed (i, w), then along r with fy."""
    j = max(0, min(len(nodes) - 2, int(fy)))
    t = max(0.0, min(1.0, fy - j))
    ra, rb = nodes[j], nodes[j + 1]
    out = []
    for k in range(3):
        a = ra[i][k] + (ra[i + 1][k] - ra[i][k]) * w
        b = rb[i][k] + (rb[i + 1][k] - rb[i][k]) * w
        out.append(a + (b - a) * t)
    return (out[0], out[1], out[2])


@lru_cache(maxsize=8)
def _raster_plan(nx, ny, grid):
    """Lighting-independent pixel geometry; shared by previews and final renders."""
    gt, gr = grid
    ts = _t_nodes(gt)
    cols = []
    for ix in range(nx):
        t = (-1.0 + 2.0 * (ix + 0.5) / nx + 1.0) / 2.0
        i = max(0, min(len(ts) - 2, bisect_right(ts, t) - 1))
        cols.append((i, (t - ts[i]) / (ts[i + 1] - ts[i])))
    pixels = []
    for iy in range(ny):
        y0 = UNIT_Y_MIN + (UNIT_Y_MAX - UNIT_Y_MIN) * (iy + 0.5) / ny
        for ix in range(nx):
            xn, yn = clamp_unit(-1.0 + 2.0 * (ix + 0.5) / nx, y0)
            face, _p, q, r = cube_coords(xn, yn)
            pixels.append((face == "top", q * 64 if face == "top" else r * (gr - 1),
                           cols[ix][0], cols[ix][1]))
    return tuple(ts), tuple(pixels)


@lru_cache(maxsize=64)
def _desaturated_rows(base, gr):
    return tuple(desaturate(base, j / (gr - 1)) for j in range(gr))


def render_bgra(base: RGB, lt: Lighting, nx: int, ny: int,
                grid: Tuple[int, int] = (33, 25)) -> bytearray:
    """Render the unchanged final color field with cached pixel geometry.

    Geometry and desaturated locals are independent of Lighting. Only radiance
    samples and interpolation run for a new light; caches are bounded.
    """
    ts, pixels = _raster_plan(nx, ny, tuple(grid))
    nodes = [[ramp_rgb(local, t, lt) for t in ts]
             for local in _desaturated_rows(tuple(base), grid[1])]
    top = [top_rgb(base, k / 64, lt) for k in range(65)]
    buf = bytearray(nx * ny * 4)
    for pixel, (is_top, coord, i, weight) in enumerate(pixels):
        col = _lerp1(top, coord) if is_top else _bilerp(nodes, i, weight, coord)
        o = pixel * 4
        buf[o] = int(max(0.0, min(1.0, col[2])) * 255)
        buf[o + 1] = int(max(0.0, min(1.0, col[1])) * 255)
        buf[o + 2] = int(max(0.0, min(1.0, col[0])) * 255)
        buf[o + 3] = 255
    return buf
