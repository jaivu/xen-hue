"""Pure-python OKLab/OKLCH + sRGB gamut math. No Qt, no Krita."""
from __future__ import annotations

import math
from typing import List, Tuple

RGB = Tuple[float, float, float]
_EPS = 1e-6


# ---------- sRGB transfer ----------
def srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def linear_to_srgb(c: float) -> float:
    c = 0.0 if c < 0.0 else 1.0 if c > 1.0 else c
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


# ---------- OKLab <-> linear sRGB ----------
def _lab_dir_to_linear(L: float, a: float, b: float) -> RGB:
    l_ = L + 0.3963377774 * a + 0.2158037573 * b
    m_ = L - 0.1055613458 * a - 0.0638541728 * b
    s_ = L - 0.0894841775 * a - 1.2914855480 * b
    l, m, s = l_ ** 3, m_ ** 3, s_ ** 3
    return (
        4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
        -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
        -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s,
    )


def oklch_to_linear(L: float, C: float, h_deg: float) -> RGB:
    h = math.radians(h_deg)
    return _lab_dir_to_linear(L, C * math.cos(h), C * math.sin(h))


def in_gamut(rgb: RGB, eps: float = _EPS) -> bool:
    return all(-eps <= c <= 1.0 + eps for c in rgb)


def _cbrt(x: float) -> float:
    return math.copysign(abs(x) ** (1.0 / 3.0), x)


def linear_to_oklab(r: float, g: float, b: float) -> RGB:
    l = _cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
    m = _cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
    s = _cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
    return (
        0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
        1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
        0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s,
    )


def srgb8_to_oklch(r: int, g: int, b: int) -> RGB:
    L, a, bb = linear_to_oklab(*(srgb_to_linear(v / 255.0) for v in (r, g, b)))
    return L, math.hypot(a, bb), math.degrees(math.atan2(bb, a)) % 360.0


# ---------- gamut boundary ----------
def _cmax_dir(L: float, ca: float, sb: float, iters: int) -> float:
    lo, hi = 0.0, 0.4
    for _ in range(iters):
        mid = 0.5 * (lo + hi)
        if in_gamut(_lab_dir_to_linear(L, mid * ca, mid * sb)):
            lo = mid
        else:
            hi = mid
    return lo


def cmax_exact(L: float, h_deg: float, iters: int = 18) -> float:
    """Largest chroma that is inside sRGB at lightness L and hue h."""
    if L <= 0.0 or L >= 1.0:
        return 0.0
    h = math.radians(h_deg)
    return _cmax_dir(L, math.cos(h), math.sin(h), iters)


class CmaxLut:
    """Bilinear lookup table of cmax_exact over (L, h)."""

    def __init__(self, n_l: int = 129, n_h: int = 360) -> None:
        self.n_l, self.n_h = n_l, n_h
        self.step_h = 360.0 / n_h
        self.rows: List[List[float]] = []
        for i in range(n_l):
            L = i / (n_l - 1)
            self.rows.append([cmax_exact(L, j * self.step_h, 16) for j in range(n_h)])

    def get(self, L: float, h_deg: float) -> float:
        L = 0.0 if L < 0.0 else 1.0 if L > 1.0 else L
        fl = L * (self.n_l - 1)
        i = min(int(fl), self.n_l - 2)
        tl = fl - i
        fh = (h_deg % 360.0) / self.step_h
        j0 = int(fh) % self.n_h
        j1 = (j0 + 1) % self.n_h
        th = fh - int(fh)
        r0, r1 = self.rows[i], self.rows[i + 1]
        a = r0[j0] * (1 - th) + r0[j1] * th
        b = r1[j0] * (1 - th) + r1[j1] * th
        return a * (1 - tl) + b * tl


_LUT: CmaxLut | None = None


def get_lut() -> CmaxLut:
    """Lazily built, then shared (immutable after construction)."""
    global _LUT
    if _LUT is None:
        _LUT = CmaxLut()
    return _LUT


# ---------- output ----------
def oklch_to_srgb8(L: float, C: float, h_deg: float) -> Tuple[int, int, int]:
    """OKLCH -> 8-bit sRGB. Out-of-gamut input is reduced in chroma at
    constant L and h (never RGB-clipped)."""
    lin = oklch_to_linear(L, C, h_deg)
    if not in_gamut(lin, 1e-4):
        lin = oklch_to_linear(L, min(C, cmax_exact(L, h_deg)), h_deg)
    return tuple(int(round(linear_to_srgb(c) * 255.0)) for c in lin)  # type: ignore
