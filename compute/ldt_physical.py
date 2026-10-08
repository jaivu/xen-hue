"""Physical LDT cube colour field  (drop-in for compute/ldt_physical.py).

The cube is the Shading Ramp turned into a picker:

    horizontal  xn in [-1, 1]  ->  t = (xn+1)/2 = key-light fraction, 0 = shadow, 1 = key-lit
                                  (left face = darks, right face = lights)
    vertical    yn in [-1, 1]  ->  light temperature, Hue-Shift-Grid style:
                                  yn=-1 top  = warm light  (cool shadows -> warm highlights)
                                  yn= 0 mid  = neutral     (== the Shading Ramp, exactly)
                                  yn=+1 low  = cool light  (warm shadows -> cool highlights)

Every colour is rendered by the SAME physics as the Shading / Physical ramps
(light_radiance + ground bounce + atmosphere) from the live Lighting state, so
changing Key/Ambient/Temp(K)/Tint/Exposure/IOR/Tonemap/material moves the cube
exactly like it moves the ramps. A temperature (Kelvin) change reaches the cube
through key_rgb (kelvin_to_rgb), no special case needed.

Kernel-import rule: ALL colour math comes from compute.color_kernel.
Kernel order trap:  rgb_to_oklch -> (L, hue_rad, C);  oklch_to_rgb(L, C, hue_rad).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache
from typing import Optional, Tuple

from .color_kernel import (
    light_radiance, bounce_radiance, atmospheric_perspective,
    rgb_to_oklch, oklch_to_rgb_clipped,
)
from .shading_ramp import srgb_to_p3_widened

RGB = Tuple[float, float, float]
GRID_SHIFT_DEG = 60.0     # same span as the Hue Shift Grid (color_manager.update_halftone_grid)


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
    )


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def ramp_rgb(base: RGB, t: float, lt: Lighting) -> RGB:
    """One Shading-Ramp sample (neutral temperature). Mirrors
    compute.shading_ramp.build_render_ramp, per t instead of per list
    (light + bounce + RIM + atmosphere, then the P3 widening last)."""
    return _ramp_cached(tuple(base), t, lt)


@lru_cache(maxsize=4096)
def _ramp_cached(base: RGB, t: float, lt: Lighting) -> RGB:
    key_gain = 2.0 ** lt.exposure_ev
    col = light_radiance(base, lt.key_rgb, lt.key_i, lt.amb_rgb, lt.amb_i,
                         t, 1.0, lt.roughness, lt.metallic, lt.ao,
                         key_gain=key_gain, ior=lt.ior, tone_mode=lt.tonemap,
                         spec_extra=0.0)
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


def rotate_hue(rgb: RGB, degrees: float) -> RGB:
    """OKLCH hue rotation, L and C preserved. Positive = toward higher hue angle,
    the same sign convention as lib_xen.hue_shift_uv. (Fixes the swapped-tuple
    bug in shading_ramp._hue_shift_rgb: kernel order is L, hue, C.)
    Uses oklch_to_rgb_clipped (what the colour wheel uses): no per-call gamut
    projection, ~3x faster, identical for in-gamut colours."""
    L, H, C = rgb_to_oklch(*rgb)
    return oklch_to_rgb_clipped(L, C, H + math.radians(degrees))


def cube_rgb(base: RGB, xn: float, yn: float, lt: Lighting) -> RGB:
    t = max(0.0, min(1.0, (xn + 1.0) / 2.0))
    col = ramp_rgb(base, t, lt)
    sigma = -max(-1.0, min(1.0, yn))                      # +1 warm light ... -1 cool light
    deg = GRID_SHIFT_DEG * (2.0 * t - 1.0) * sigma
    if abs(deg) > 1e-9:
        col = rotate_hue(col, deg)
    return tuple(max(0.0, min(1.0, c)) for c in col)


def _oklab(rgb: RGB) -> Tuple[float, float, float]:
    L, H, C = rgb_to_oklch(*rgb)
    return L, C * math.cos(H), C * math.sin(H)


def nearest_position(base: RGB, rgb: RGB, lt: Lighting,
                     max_err: float = 0.03) -> Optional[Tuple[float, float, float]]:
    """Marker sync: (xn, yn, err) of the cube point closest to `rgb`, or None when
    the colour is not on this cube (don't snap the marker to a wrong place)."""
    tgt = _oklab(rgb)

    def err(x: float, y: float) -> float:
        a = _oklab(cube_rgb(base, x, y, lt))
        return math.dist(a, tgt)

    best = (1e9, 0.0, 0.0)
    for i in range(33):
        x = -1.0 + 2.0 * i / 32
        for j in range(17):
            y = -1.0 + 2.0 * j / 16
            e = err(x, y)
            if e < best[0]:
                best = (e, x, y)
    e, x, y = best
    sx, sy = 2.0 / 32, 2.0 / 16
    for _ in range(14):
        cands = [(err(max(-1, min(1, x + dx * sx)), max(-1, min(1, y + dy * sy))),
                  max(-1, min(1, x + dx * sx)), max(-1, min(1, y + dy * sy)))
                 for dx in (-1, 0, 1) for dy in (-1, 0, 1)]
        e, x, y = min(cands)
        sx, sy = sx / 2, sy / 2
    return (x, y, e) if e <= max_err else None


# ----------------------------------------------------------------------------------
# Fast whole-cube renderer.
#
# cube_rgb(base, xn, yn) = rotate_hue(ramp_rgb(t(xn)), 60*(2t-1)*sigma(yn)).
# The expensive part (light_radiance + bounce + atmosphere) depends on xn ONLY, so it
# is computed once per COLUMN; each pixel then costs a single oklch_to_rgb.
# Output is identical to calling cube_rgb per pixel (see tests).
# ----------------------------------------------------------------------------------
def render_bgra(base: RGB, lt: Lighting, nx: int, ny: int) -> bytearray:
    """Opaque BGRA bytes (QImage.Format_ARGB32, little-endian) for the hexagon's
    bounding box. Pixels outside the hexagon repeat the nearest edge colour so smooth
    scaling leaves no halo; the widget clips to the hexagon."""
    cols = []
    for ix in range(nx):
        xn = -1.0 + 2.0 * (ix + 0.5) / nx
        t = max(0.0, min(1.0, (xn + 1.0) / 2.0))
        rgb = ramp_rgb(base, t, lt)
        L, H, C = rgb_to_oklch(*rgb)
        cols.append((xn, t, rgb, L, H, C))

    buf = bytearray(nx * ny * 4)
    for iy in range(ny):
        yn0 = -1.0 + 2.0 * (iy + 0.5) / ny
        for ix, (xn, t, rgb, L, H, C) in enumerate(cols):
            lim = 1.0 - abs(xn) / 2.0
            yn = max(-lim, min(lim, yn0))
            deg = GRID_SHIFT_DEG * (2.0 * t - 1.0) * (-yn)
            r, g, b = rgb if abs(deg) <= 1e-9 else oklch_to_rgb_clipped(L, C, H + math.radians(deg))
            o = (iy * nx + ix) * 4
            buf[o] = int(max(0.0, min(1.0, b)) * 255)
            buf[o + 1] = int(max(0.0, min(1.0, g)) * 255)
            buf[o + 2] = int(max(0.0, min(1.0, r)) * 255)
            buf[o + 3] = 255
    return buf
