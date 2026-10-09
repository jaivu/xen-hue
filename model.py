"""Classic colour model: unit position (xn, yn) + ring hue -> OKLCH. No Qt.

Measured on the reference LDT cube (see tests/test_ldt_model.py), not guessed:

front faces (left + right share ONE continuous map, no seam)
    L = lerp(l_dark, l_light, (xn+1)/2)      depends on xn only  -> vertical edge keeps lightness
    S = 1 - r                                r = cube edge coordinate (0 top edge .. 1 bottom edge)
    C = S * Cmax(L, hue0)                    chroma hits 0 along the V-shaped BOTTOM edge, not at a
                                             screen-horizontal line -> saturation is constant along
                                             the cube's own (slightly slanted) horizontal edges
top face = temperature
    constant lightness l_top; along q (0 at the lower-left edge .. 1 at the upper-right edge) the
    full-saturation colour is mixed in OKLab toward a warm target (q<.5) or a cool target (q>.5):
        m = top_mix_max * |2q-1| ** top_mix_gamma ;  v = (1-m)*v_hue0 + m*v_target
    For a blue hue the cool end is already cool (no change) and the warm end loses chroma and drifts
    toward purple, exactly like the reference. Independent of the other top-face axis.
"""
from __future__ import annotations

import math
from typing import Optional, Tuple

from .colormath import CmaxLut, get_lut, oklch_to_srgb8
from .config import Config
from .geometry import (UNIT_Y_MAX, UNIT_Y_MIN, EDGE_RATIO, clamp_unit, cube_coords, cube_to_unit)

LCh = Tuple[float, float, float]


def lightness_at(xn: float, cfg: Config) -> float:
    return cfg.l_dark + (cfg.l_light - cfg.l_dark) * (xn + 1.0) / 2.0


def top_lch(q: float, hue0: float, cfg: Config, lut: CmaxLut) -> LCh:
    L = cfg.l_top
    t = 2.0 * q - 1.0                                    # -1 warm end ... +1 cool end
    target = cfg.top_warm_hue if t < 0 else cfg.top_cool_hue
    c0, ct = lut.get(L, hue0), lut.get(L, target)
    h0, ht = math.radians(hue0), math.radians(target)
    m = cfg.top_mix_max * abs(t) ** cfg.top_mix_gamma
    a = (1.0 - m) * c0 * math.cos(h0) + m * ct * math.cos(ht)
    b = (1.0 - m) * c0 * math.sin(h0) + m * ct * math.sin(ht)
    return L, math.hypot(a, b), math.degrees(math.atan2(b, a)) % 360.0


def sample(xn: float, yn: float, hue0: float, cfg: Config,
           lut: Optional[CmaxLut] = None) -> LCh:
    lut = lut or get_lut()
    xn, yn = clamp_unit(xn, yn)
    face, _p, q, r = cube_coords(xn, yn)
    if face == "top":
        return top_lch(q, hue0, cfg, lut)
    L = lightness_at(xn, cfg)
    return L, (1.0 - r) * lut.get(L, hue0), hue0


def to_rgb8(lch: LCh) -> Tuple[int, int, int]:
    return oklch_to_srgb8(*lch)


def render_bgra(hue0: float, cfg: Config, nx: int, ny: int,
                lut: Optional[CmaxLut] = None) -> bytearray:
    """Opaque BGRA bytes (QImage.Format_ARGB32, little-endian) of the cube's bounding box
    (xn in [-1,1], yn in [UNIT_Y_MIN, UNIT_Y_MAX]). Pixels outside the silhouette repeat the nearest
    edge colour so smooth scaling leaves no halo; the widget clips to the silhouette."""
    lut = lut or get_lut()
    buf = bytearray(nx * ny * 4)
    for iy in range(ny):
        yn = UNIT_Y_MIN + (UNIT_Y_MAX - UNIT_Y_MIN) * (iy + 0.5) / ny
        for ix in range(nx):
            xn = -1.0 + 2.0 * (ix + 0.5) / nx
            r, g, b = to_rgb8(sample(xn, yn, hue0, cfg, lut))
            o = (iy * nx + ix) * 4
            buf[o:o + 4] = bytes((b, g, r, 255))
    return buf


def invert(L: float, C: float, h: float, cfg: Config,
           lut: Optional[CmaxLut] = None) -> Tuple[float, float, float]:
    """Find (xn, yn, hue0) whose sampled colour is closest to the target OKLCH.
    Front-face candidate is analytic (xn from L, r from S); the top face is searched over q and hue0."""
    lut = lut or get_lut()
    tgt = (L, C * math.cos(math.radians(h)), C * math.sin(math.radians(h)))

    def err(lch: LCh) -> float:
        l, c, hh = lch
        return math.dist((l, c * math.cos(math.radians(hh)), c * math.sin(math.radians(hh))), tgt)

    span = cfg.l_light - cfg.l_dark
    xn = max(-1.0, min(1.0, (L - cfg.l_dark) / span * 2.0 - 1.0))
    cmax = lut.get(lightness_at(xn, cfg), h)
    s = 1.0 if cmax <= 1e-6 else max(0.0, min(1.0, C / cmax))
    fx, fy = xn, (1.0 - s) - EDGE_RATIO * abs(xn)
    best = (err(sample(fx, fy, h, cfg, lut)), fx, fy, h)

    top_best = (1e9, 0.0, h)
    for i in range(41):
        q = i / 40.0
        for k in range(-6, 7):
            hue0 = (h + 10.0 * k) % 360.0
            e = err(top_lch(q, hue0, cfg, lut))
            if e < top_best[0]:
                top_best = (e, q, hue0)
    if top_best[0] + 0.004 < best[0]:                     # top face must be clearly better
        _, q, hue0 = top_best
        x, y = cube_to_unit(0.5, q, 0.0)
        return x, y, hue0
    return best[1], best[2], best[3]
