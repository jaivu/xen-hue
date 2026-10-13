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

Every colour is rendered by the same physics as the Shading / Physical ramps (light_radiance + ground
bounce + RIM + atmosphere + the P3 widening) from the live Lighting state, so Key / Ambient / Temp /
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
    light_radiance, bounce_radiance, atmospheric_perspective, kelvin_to_rgb,
    rgb_to_oklch, oklch_to_rgb_clipped,
)
from .shading_ramp import srgb_to_p3_widened, hue_shift_rgb, shadow_hue_shift_deg

RGB = Tuple[float, float, float]
T_TOP = 0.75                  # lit tone the top face shows (below the rim, above the penumbra)
TOP_SPAN_MIRED = 120.0        # how far the top face sweeps to each side of the current Temp (K)
K_MIN, K_MAX = 1500.0, 20000.0   # the sweep never leaves this range (kelvin_to_rgb is valid 1000-40000)


@dataclass(frozen=True)
class Lighting:
    """Snapshot of everything the ramps read from the app."""
    key_rgb: RGB
    key_i: float
    amb_rgb: RGB
    amb_i: float
    ground_rgb: RGB
    bounce_i: float
    exposure_ev: float = 2.32
    ior: float = 1.5
    tonemap: str = "reinhard"
    roughness: float = 0.5
    metallic: float = 0.0
    ao: float = 1.0
    depth: float = 0.0          # atmospheric perspective
    rim: float = 0.0            # RIM button: 0.6 when on (same value the Shading Ramp uses)
    to_p3: bool = False         # P3 button: widen the gamut exactly like the Shading Ramp
    tint: float = 0.0           # Tint slider (green <-> magenta), used by the top-face Kelvin sweep
    temp_k: float = 5500.0      # current Temp (K) slider value: the centre of the top-face sweep
    hue_shift_amount: float = 0.0   # Hue Shift Grid strength (same value the Shading Ramp reads)
    hue_shift_grid_mode: int = 0    # 0=auto from temp, 1=☀️ cool shadows, 2=● neutral, 3=🌙 warm shadows


def lighting_from_app(app, rim: float = 0.0, to_p3: bool = False) -> Lighting:
    """Build the snapshot from the live app (same fields _refresh_shading_ramp reads).
    rim / to_p3 are UI toggles (the RIM and P3 buttons), not app state: pass them in."""
    from ..core.utils import get_managed_color_comps

    def srgb(mc):
        r, g, b, _ = get_managed_color_comps(mc)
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
    )


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def ramp_rgb(base: RGB, t: float, lt: Lighting) -> RGB:
    """One Shading-Ramp sample. Mirrors compute.shading_ramp.build_render_ramp, per t instead of
    per list (light + bounce + RIM + atmosphere, then the P3 widening last)."""
    return _ramp_cached(tuple(base), t, lt)


@lru_cache(maxsize=8192)
def _ramp_cached(base: RGB, t: float, lt: Lighting) -> RGB:
    key_gain = 2.0 ** lt.exposure_ev
    col = light_radiance(base, lt.key_rgb, lt.key_i, lt.amb_rgb, lt.amb_i,
                         t, 1.0, lt.roughness, lt.metallic, lt.ao,
                         key_gain=key_gain, ior=lt.ior, tone_mode=lt.tonemap,
                         spec_extra=0.0)
    # Shadow hue shift, same math and position in the chain as shading_ramp.build_render_ramp:
    # strongest at t=0, gone by t=0.5, before bounce/rim/atmosphere so both stay identical.
    temp_bias = shadow_hue_shift_deg(lt.temp_k, lt.hue_shift_amount, lt.hue_shift_grid_mode)
    if temp_bias != 0.0 and t < 0.5:
        col = hue_shift_rgb(col, temp_bias * (1.0 - (t / 0.5)))
    if 0.1 <= t < 0.7:                                    # ground bounce in the penumbra
        bcol = bounce_radiance(base, lt.ground_rgb, lt.bounce_i,
                               exposure=key_gain, tone_mode=lt.tonemap)
        wb = (1.0 - t - 0.1) * 0.35
        col = tuple(_lerp(col[j], bcol[j], wb) for j in range(3))
    if lt.rim > 0.0 and t > 0.78:                         # rim light
        ramp = (t - 0.78) / 0.22
        amt = lt.rim * ramp * ramp * 0.5
        col = tuple(min(1.0, col[j] + lt.key_rgb[j] * amt) for j in range(3))
    if lt.depth > 0.0:                                    # atmospheric perspective
        depth_factor = min(lt.depth * (1.0 - t * 0.3), 0.85)
        col = atmospheric_perspective(col, lt.amb_rgb, depth_factor)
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
    now = kelvin_to_rgb(lt.temp_k, lt.tint)
    sweep = kelvin_to_rgb(kelvin_at(q, lt.temp_k), lt.tint)
    key = [c * (w + 1e-3) / (n + 1e-3) for c, w, n in zip(lt.key_rgb, sweep, now)]
    peak = max(key) or 1.0
    scale = max(lt.key_rgb) / peak                     # keep the key light's brightness
    return tuple(min(1.0, c * scale) for c in key)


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


def render_bgra(base: RGB, lt: Lighting, nx: int, ny: int,
                grid: Tuple[int, int] = (33, 25)) -> bytearray:
    """Opaque BGRA bytes (QImage.Format_ARGB32, little-endian) for the cube's bounding box
    (xn in [-1,1], yn in [UNIT_Y_MIN, UNIT_Y_MAX]). The physics is evaluated on a (t, r) grid for the
    front faces and a 65-sample LUT for the top face, then interpolated (the fields are smooth), so a
    render costs ~hundreds of light_radiance calls instead of one per pixel. Pixels outside the
    silhouette repeat the nearest edge colour; the widget clips to the silhouette."""
    gt, gr = grid
    ts = _t_nodes(gt)
    nodes = [[front_rgb(base, t, j / (gr - 1), lt) for t in ts] for j in range(gr)]
    nq = 65
    top = [top_rgb(base, k / (nq - 1), lt) for k in range(nq)]
    cols = []                                              # per-column (t-interval, weight)
    for ix in range(nx):
        t = (-1.0 + 2.0 * (ix + 0.5) / nx + 1.0) / 2.0
        i = max(0, min(len(ts) - 2, bisect_right(ts, t) - 1))
        cols.append((i, (t - ts[i]) / (ts[i + 1] - ts[i])))
    buf = bytearray(nx * ny * 4)
    for iy in range(ny):
        y0 = UNIT_Y_MIN + (UNIT_Y_MAX - UNIT_Y_MIN) * (iy + 0.5) / ny
        for ix in range(nx):
            xn, yn = clamp_unit(-1.0 + 2.0 * (ix + 0.5) / nx, y0)
            face, _p, q, r = cube_coords(xn, yn)
            if face == "top":
                col = _lerp1(top, q * (nq - 1))
            else:
                col = _bilerp(nodes, cols[ix][0], cols[ix][1], r * (gr - 1))
            o = (iy * nx + ix) * 4
            buf[o] = int(max(0.0, min(1.0, col[2])) * 255)
            buf[o + 1] = int(max(0.0, min(1.0, col[1])) * 255)
            buf[o + 2] = int(max(0.0, min(1.0, col[0])) * 255)
            buf[o + 3] = 255
    return buf
