"""Color model: unit position (xn, yn) + ring hue -> OKLCH. No Qt.

Derivation
----------
Cube coords give screen position  xn = q-p,  yn = r-(p+q)/2.
On the side faces, "screen-vertical" is the cube's own vertical edge (the r axis)
and "screen-horizontal" is a diagonal of the skewed face. The spec says:
    vertical move   -> lightness constant   => L depends on xn only
    horizontal move -> saturation constant  => S depends on yn only
So:   L = lerp(l_dark, l_light, (xn+1)/2)         left = darks, right = lights
      S = (1 - yn)/2,   C = S * Cmax(L, h)        top = saturated, bottom = gray
Because L and S are defined on screen axes, the three faces join continuously
(edges are shared), and every colour is in gamut by construction (C <= Cmax).

Temperature: the hue is pulled from the ring hue toward `warm_hue` on the right
(lights) and `cool_hue` on the left (darks), weighted by w = max(0, -yn) * |xn|,
so it is strongest in the top face and zero on the horizontal midline / centre
column. This is an INDEPENDENT interpretation, not MagicPicker's formula.
"""
from __future__ import annotations

import math
from typing import Optional, Tuple

from .colormath import CmaxLut, get_lut, oklch_to_srgb8
from .config import Config
from .geometry import contains_unit, clamp_unit

LCh = Tuple[float, float, float]


def _wrap(d: float) -> float:
    return (d + 180.0) % 360.0 - 180.0


def lightness_at(xn: float, cfg: Config) -> float:
    return cfg.l_dark + (cfg.l_light - cfg.l_dark) * (xn + 1.0) / 2.0


def saturation_at(yn: float) -> float:
    return (1.0 - yn) / 2.0


def hue_at(xn: float, yn: float, hue0: float, cfg: Config) -> float:
    pull = cfg.temp_strength * max(0.0, -yn) * abs(xn)
    target = cfg.warm_hue if xn >= 0 else cfg.cool_hue
    return (hue0 + pull * _wrap(target - hue0)) % 360.0


def sample(xn: float, yn: float, hue0: float, cfg: Config,
           lut: Optional[CmaxLut] = None) -> LCh:
    lut = lut or get_lut()
    L = lightness_at(xn, cfg)
    h = hue_at(xn, yn, hue0, cfg)
    return L, saturation_at(yn) * lut.get(L, h), h


def to_rgb8(lch: LCh) -> Tuple[int, int, int]:
    return oklch_to_srgb8(*lch)


def render_bgra(hue0: float, cfg: Config, nx: int, ny: int,
                lut: Optional[CmaxLut] = None) -> bytearray:
    """Opaque BGRA bytes (QImage.Format_ARGB32, little-endian) of the hexagon's
    bounding box. Pixels outside the hexagon repeat the nearest edge colour so
    smooth scaling leaves no transparent halo; the widget clips to the hexagon."""
    lut = lut or get_lut()
    buf = bytearray(nx * ny * 4)
    for iy in range(ny):
        yn = -1.0 + 2.0 * (iy + 0.5) / ny
        for ix in range(nx):
            xn = -1.0 + 2.0 * (ix + 0.5) / nx
            if not contains_unit(xn, yn):   # extend edge colour; the widget clips
                xn, yn = clamp_unit(xn, yn)
            r, g, b = to_rgb8(sample(xn, yn, hue0, cfg, lut))
            o = (iy * nx + ix) * 4
            buf[o:o + 4] = bytes((b, g, r, 255))
    return buf


def invert(L: float, C: float, h: float, cfg: Config,
           lut: Optional[CmaxLut] = None) -> Tuple[float, float, float]:
    """Find (xn, yn, hue0) whose sampled colour is closest to the target OKLCH.
    xn follows from L exactly; yn and hue0 are found by grid + pattern search."""
    lut = lut or get_lut()
    span = cfg.l_light - cfg.l_dark
    xn = max(-1.0, min(1.0, (L - cfg.l_dark) / span * 2.0 - 1.0))
    ta, tb = C * math.cos(math.radians(h)), C * math.sin(math.radians(h))
    lim = 1.0 - abs(xn) / 2.0

    def err(yn: float, hue0: float) -> float:
        _, c, hh = sample(xn, yn, hue0, cfg, lut)
        r = math.radians(hh)
        return math.hypot(c * math.cos(r) - ta, c * math.sin(r) - tb)

    best = (1e9, 0.0, h)
    for i in range(41):
        yn = -lim + 2 * lim * i / 40
        for k in range(-6, 7):
            hue0 = (h + 15.0 * k) % 360.0
            e = err(yn, hue0)
            if e < best[0]:
                best = (e, yn, hue0)
    _, yn, hue0 = best
    sy, sh = 2 * lim / 40, 15.0
    for _ in range(14):
        cand = [(err(clamp_unit(xn, yn + dy * sy)[1], (hue0 + dh * sh) % 360.0),
                 clamp_unit(xn, yn + dy * sy)[1], (hue0 + dh * sh) % 360.0)
                for dy in (-1, 0, 1) for dh in (-1, 0, 1)]
        _, yn, hue0 = min(cand)
        sy, sh = sy / 2, sh / 2
    return xn, yn, hue0
