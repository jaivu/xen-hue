"""KERNEL-PRIVATE — Canonical OKLCH math. DO NOT IMPORT DIRECTLY.

This module is the single source of truth for OKLCH color math.
All other modules MUST import through compute/color_kernel.py.

Direct imports from this module are forbidden and will be caught
by scripts/audit_color_kernel.py.

Canonical return order:
  rgb_to_oklch() → (L, hue_rad, chroma)
  oklch_to_rgb(L, C, h) → (r, g, b)  [sRGB, gamut-projected]

All functions are stateless. No UI, no timers, no state.
"""

import math
from typing import Tuple

try:
    import numpy as np
    _HAS_NUMPY = True
except ImportError:
    _HAS_NUMPY = False

try:
    from ..lib_xen import gamut_max_chroma as _rust_gamut_max_chroma
except Exception:
    _rust_gamut_max_chroma = None


# ══════════════════════════════════════════════════════════════════════════════
# sRGB ↔ Linear conversion
# ══════════════════════════════════════════════════════════════════════════════

def srgb_to_linear(c: float) -> float:
    """sRGB gamma → linear light (single channel)."""
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def linear_to_srgb(c: float) -> float:
    """Linear light → sRGB gamma (single channel)."""
    return 12.92 * c if c <= 0.0031308 else 1.055 * (c ** (1 / 2.4)) - 0.055


# ══════════════════════════════════════════════════════════════════════════════
# OKLCH ↔ Linear sRGB matrix (shared by projection and conversion)
# ══════════════════════════════════════════════════════════════════════════════

def _oklch_to_linear_rgb(L: float, C: float, h: float) -> Tuple[float, float, float]:
    """OKLCH → linear sRGB (unclamped). Used by projection and conversion."""
    a = C * math.cos(h)
    b_ = C * math.sin(h)
    l_ = L + 0.3963377774 * a + 0.2158037573 * b_
    m_ = L - 0.1055613458 * a - 0.0638541728 * b_
    s_ = L - 0.0894841775 * a - 1.2914855480 * b_
    l = l_ ** 3
    m = m_ ** 3
    s = s_ ** 3
    return (
        4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
        -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
        -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s,
    )


def _oklch_to_linear_p3(L: float, C: float, h: float) -> Tuple[float, float, float]:
    """OKLCH → linear Display P3 (unclamped). Used by P3 projection."""
    r_lin, g_lin, b_lin = _oklch_to_linear_rgb(L, C, h)
    return (
        0.822461 * r_lin + 0.177538 * g_lin,
        0.033194 * r_lin + 0.966805 * g_lin,
        0.017083 * r_lin + 0.072397 * g_lin + 0.910520 * b_lin,
    )


def _gamut_max_chroma_bisect(L: float, h: float, to_linear=_oklch_to_linear_rgb) -> float:
    """Reference implementation of `gamut_max_chroma` (fixed 40-step bisection).

    Tests-only: the production solver must return the same boundary, so this copy
    of the original 40-step search stays here as the equivalence reference.
    Stateless, so importing it has no side effects.
    """
    # Quick check: is C=0 in gamut? (always true for valid L)
    r0, g0, b0 = to_linear(L, 0.0, h)
    if r0 < -1e-6 or r0 > 1.0+1e-6 or g0 < -1e-6 or g0 > 1.0+1e-6 or b0 < -1e-6 or b0 > 1.0+1e-6:
        return 0.0

    # Binary search for max C
    lo, hi = 0.0, 0.6
    for _ in range(40):
        mid = (lo + hi) * 0.5
        r, g, b = to_linear(L, mid, h)
        if -1e-6 <= r <= 1.0+1e-6 and -1e-6 <= g <= 1.0+1e-6 and -1e-6 <= b <= 1.0+1e-6:
            lo = mid
        else:
            hi = mid
    return lo


def gamut_max_chroma(L: float, h: float, to_linear=_oklch_to_linear_rgb) -> float:
    """Find a chroma boundary at (L, h) inside the given linear RGB gamut.

    Returns a boundary of the feasible set along C: a chroma where some linear
    RGB channel reaches the tolerance band edge. OKLab→linear RGB involves cube
    roots, so no closed-form solution exists.

    The violation v(C) = max(-eps - min(rgb), max(rgb) - (1 + eps)) is a max of
    cubic polynomials in C: piecewise smooth, with kinks where the active channel
    changes. The 40-step bisection this replaces (5.5e-13 resolution, 41
    evaluations) is kept as `_gamut_max_chroma_bisect` for tests; here six
    bisections reproduce the reference branch, then Illinois regula falsi solves
    the bracket and a bisection fallback handles kinks. About 13 evaluations.

    Six seed steps are the minimum: in the near-black region (L < ~0.08) the
    ±1e-6 tolerance band can split the feasible set into an interval, a gap and a
    spurious island, and five seeds reintroduce ~3.7e-3 errors at the L=0.01
    island hues. There both this solver and the 40-step bisection can land on
    either boundary — which one is path dependent, so they differ by up to ~7e-3
    chroma — and the two colours differ by at most 1/255 per channel at 8-bit
    (all of them darker than ~(0, 0, 4)). Outside that region the result matches
    the bisection to <= 1e-9 with identical 8-bit output.

    Args:
        L: lightness [0, 1]
        h: hue in radians
        to_linear: function(L, C, h) → (r_lin, g_lin, b_lin)

    Returns:
        Boundary chroma that stays in-gamut.
    """
    eps = 1e-6
    upper = 1.0 + eps
    mn, mx = min, max

    if _rust_gamut_max_chroma is not None and (to_linear is _oklch_to_linear_rgb or to_linear is _oklch_to_linear_p3):
        return _rust_gamut_max_chroma(L, h, to_linear is _oklch_to_linear_p3)

    if to_linear is _oklch_to_linear_rgb or to_linear is _oklch_to_linear_p3:
        is_p3 = (to_linear is _oklch_to_linear_p3)
        cos_h = math.cos(h)
        sin_h = math.sin(h)

        # C = 0.0 -> a = 0, b_ = 0, l = m = s = L ** 3
        L3 = L ** 3
        r0 = 4.0767416621 * L3 - 3.3077115913 * L3 + 0.2309699292 * L3
        g0 = -1.2684380046 * L3 + 2.6097574011 * L3 - 0.3413193965 * L3
        b0 = -0.0041960863 * L3 - 0.7034186147 * L3 + 1.7076147010 * L3
        if is_p3:
            r0, g0, b0 = (0.822461 * r0 + 0.177538 * g0, 0.033194 * r0 + 0.966805 * g0, 0.017083 * r0 + 0.072397 * g0 + 0.910520 * b0)
        lo_c = r0 if r0 < g0 else g0
        if b0 < lo_c: lo_c = b0
        hi_c = r0 if r0 > g0 else g0
        if b0 > hi_c: hi_c = b0
        v_lo = -eps - lo_c
        v2 = hi_c - upper
        if v2 > v_lo: v_lo = v2
        if v_lo > 0.0:
            return 0.0

        lo, hi = 0.0, 0.6
        v_hi = None
        for _ in range(6):
            mid = (lo + hi) * 0.5
            a = mid * cos_h; b_ = mid * sin_h
            l = (L + 0.3963377774 * a + 0.2158037573 * b_) ** 3
            m = (L - 0.1055613458 * a - 0.0638541728 * b_) ** 3
            s = (L - 0.0894841775 * a - 1.2914855480 * b_) ** 3
            r = 4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s
            g = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s
            b = -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s
            if is_p3:
                r, g, b = (0.822461 * r + 0.177538 * g, 0.033194 * r + 0.966805 * g, 0.017083 * r + 0.072397 * g + 0.910520 * b)
            lo_c = r if r < g else g
            if b < lo_c: lo_c = b
            hi_c = r if r > g else g
            if b > hi_c: hi_c = b
            v = -eps - lo_c
            v2 = hi_c - upper
            if v2 > v: v = v2
            if v <= 0.0:
                lo, v_lo = mid, v
            else:
                hi, v_hi = mid, v
        if v_hi is None:
            a = hi * cos_h; b_ = hi * sin_h
            l = (L + 0.3963377774 * a + 0.2158037573 * b_) ** 3
            m = (L - 0.1055613458 * a - 0.0638541728 * b_) ** 3
            s = (L - 0.0894841775 * a - 1.2914855480 * b_) ** 3
            r = 4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s
            g = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s
            b = -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s
            if is_p3:
                r, g, b = (0.822461 * r + 0.177538 * g, 0.033194 * r + 0.966805 * g, 0.017083 * r + 0.072397 * g + 0.910520 * b)
            lo_c = r if r < g else g
            if b < lo_c: lo_c = b
            hi_c = r if r > g else g
            if b > hi_c: hi_c = b
            v_hi = -eps - lo_c
            v2 = hi_c - upper
            if v2 > v_hi: v_hi = v2
            if v_hi <= 0.0:
                return 0.6

        side = 0
        for _ in range(10):
            if hi - lo < 1e-12:
                return lo
            denom = v_hi - v_lo
            c = (lo * v_hi - hi * v_lo) / denom if denom != 0.0 else (lo + hi) * 0.5
            if not lo < c < hi:
                c = (lo + hi) * 0.5
            a = c * cos_h; b_ = c * sin_h
            l = (L + 0.3963377774 * a + 0.2158037573 * b_) ** 3
            m = (L - 0.1055613458 * a - 0.0638541728 * b_) ** 3
            s = (L - 0.0894841775 * a - 1.2914855480 * b_) ** 3
            r = 4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s
            g = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s
            b = -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s
            if is_p3:
                r, g, b = (0.822461 * r + 0.177538 * g, 0.033194 * r + 0.966805 * g, 0.017083 * r + 0.072397 * g + 0.910520 * b)
            lo_c = r if r < g else g
            if b < lo_c: lo_c = b
            hi_c = r if r > g else g
            if b > hi_c: hi_c = b
            v = -eps - lo_c
            v2 = hi_c - upper
            if v2 > v: v = v2
            if v <= 0.0:
                lo, v_lo = c, v
                if side > 0:
                    v_hi *= 0.5
                side = 1
            else:
                hi, v_hi = c, v
                if side < 0:
                    v_lo *= 0.5
                side = -1
            if v == 0.0:
                return lo

        while hi - lo >= 1e-10:
            mid = (lo + hi) * 0.5
            a = mid * cos_h; b_ = mid * sin_h
            l = (L + 0.3963377774 * a + 0.2158037573 * b_) ** 3
            m = (L - 0.1055613458 * a - 0.0638541728 * b_) ** 3
            s = (L - 0.0894841775 * a - 1.2914855480 * b_) ** 3
            r = 4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s
            g = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s
            b = -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s
            if is_p3:
                r, g, b = (0.822461 * r + 0.177538 * g, 0.033194 * r + 0.966805 * g, 0.017083 * r + 0.072397 * g + 0.910520 * b)
            if -eps <= r <= upper and -eps <= g <= upper and -eps <= b <= upper:
                lo = mid
            else:
                hi = mid
        return lo

    # Generic fallback for custom to_linear callables
    r, g, b = to_linear(L, 0.0, h)
    v_lo = mx(-eps - mn(r, g, b), mx(r, g, b) - upper)
    if v_lo > 0.0:
        return 0.0

    lo, hi = 0.0, 0.6
    v_hi = None
    for _ in range(6):
        mid = (lo + hi) * 0.5
        r, g, b = to_linear(L, mid, h)
        v = mx(-eps - mn(r, g, b), mx(r, g, b) - upper)
        if v <= 0.0:
            lo, v_lo = mid, v
        else:
            hi, v_hi = mid, v
    if v_hi is None:
        r, g, b = to_linear(L, hi, h)
        v_hi = mx(-eps - mn(r, g, b), mx(r, g, b) - upper)
        if v_hi <= 0.0:
            return 0.6

    side = 0
    for _ in range(10):
        if hi - lo < 1e-12:
            return lo
        denom = v_hi - v_lo
        c = (lo * v_hi - hi * v_lo) / denom if denom != 0.0 else (lo + hi) * 0.5
        if not lo < c < hi:
            c = (lo + hi) * 0.5
        r, g, b = to_linear(L, c, h)
        v = mx(-eps - mn(r, g, b), mx(r, g, b) - upper)
        if v <= 0.0:
            lo, v_lo = c, v
            if side > 0:
                v_hi *= 0.5
            side = 1
        else:
            hi, v_hi = c, v
            if side < 0:
                v_lo *= 0.5
            side = -1
        if v == 0.0:
            return lo

    while hi - lo >= 1e-10:
        mid = (lo + hi) * 0.5
        r, g, b = to_linear(L, mid, h)
        if mx(-eps - mn(r, g, b), mx(r, g, b) - upper) <= 0.0:
            lo = mid
        else:
            hi = mid
    return lo


def project_to_gamut(L: float, C: float, h: float,
                     to_linear=_oklch_to_linear_rgb) -> Tuple[float, float, float]:
    """Project OKLCH color to nearest in-gamut color.

    Preserves hue and lightness. Reduces chroma only.

    Args:
        L: lightness [0, 1]
        C: chroma (may be out-of-gamut)
        h: hue in radians
        to_linear: function(L, C, h) → (r_lin, g_lin, b_lin)

    Returns:
        (L, C_projected, h) where C_projected ≤ gamut_max_chroma(L, h)
    """
    if C <= 0.0:
        return L, 0.0, h
    max_c = gamut_max_chroma(L, h, to_linear)
    if C <= max_c:
        return L, C, h
    return L, max_c, h


# ══════════════════════════════════════════════════════════════════════════════
# OKLCH conversions (scalar)
# ══════════════════════════════════════════════════════════════════════════════

def rgb_to_oklch(r: float, g: float, b: float) -> Tuple[float, float, float]:
    """sRGB [0,1] → OKLCH (L, hue_rad, chroma)."""
    rl = srgb_to_linear(r)
    gl = srgb_to_linear(g)
    bl = srgb_to_linear(b)
    l_ = (0.4122214708 * rl + 0.5363325363 * gl + 0.0514459929 * bl) ** (1 / 3)
    m_ = (0.2119034982 * rl + 0.6806995451 * gl + 0.1073969566 * bl) ** (1 / 3)
    s_ = (0.0883024619 * rl + 0.2817188376 * gl + 0.6299787005 * bl) ** (1 / 3)
    L = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    b_ok = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    hue = math.atan2(b_ok, a)
    chroma = math.sqrt(a * a + b_ok * b_ok)
    return L, hue, chroma


def oklch_to_rgb(L: float, C: float, h: float) -> Tuple[float, float, float]:
    """OKLCH → sRGB [0,1], gamut-projected.

    Projects to maximum in-gamut chroma preserving hue and lightness.
    Minimal safety clamp handles floating-point epsilon only.
    """
    L, C, h = project_to_gamut(L, C, h, _oklch_to_linear_rgb)
    r_lin, g_lin, b_lin = _oklch_to_linear_rgb(L, C, h)
    return (
        linear_to_srgb(max(0.0, min(1.0, r_lin))),
        linear_to_srgb(max(0.0, min(1.0, g_lin))),
        linear_to_srgb(max(0.0, min(1.0, b_lin))),
    )


def oklch_to_rgb_clipped(L: float, C: float, h: float) -> Tuple[float, float, float]:
    """OKLCH → sRGB [0,1], clipped (no gamut projection).

    Matches the numpy wheel rendering: linear channels are clipped to [0,1]
    instead of reducing chroma. Used by the picker so the applied color
    matches exactly what the wheel image displays.
    """
    r_lin, g_lin, b_lin = _oklch_to_linear_rgb(L, C, h)
    return (
        linear_to_srgb(max(0.0, min(1.0, r_lin))),
        linear_to_srgb(max(0.0, min(1.0, g_lin))),
        linear_to_srgb(max(0.0, min(1.0, b_lin))),
    )


# ══════════════════════════════════════════════════════════════════════════════
# OKLCH conversions (NumPy array)
# ══════════════════════════════════════════════════════════════════════════════

def _project_chroma_array(L, C, h_rad, to_linear_fn):
    """Vectorized gamut projection for NumPy arrays.

    For each (L, C, h) triple, find max chroma that stays in gamut.
    Uses the same binary search method as scalar gamut_max_chroma.
    """
    a = np.cos(h_rad)
    b = np.sin(h_rad)

    if to_linear_fn is _oklch_to_linear_rgb:
        def compute_rgb(L_arr, C_arr, a_arr, b_arr):
            a_ok = C_arr * a_arr
            b_ok = C_arr * b_arr
            l_ = L_arr + 0.3963377774 * a_ok + 0.2158037573 * b_ok
            m_ = L_arr - 0.1055613458 * a_ok - 0.0638541728 * b_ok
            s_ = L_arr - 0.0894841775 * a_ok - 1.2914855480 * b_ok
            l = l_ ** 3; m = m_ ** 3; s = s_ ** 3
            r = 4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s
            g = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s
            b_ = -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s
            return r, g, b_
    else:
        def compute_rgb(L_arr, C_arr, a_arr, b_arr):
            a_ok = C_arr * a_arr
            b_ok = C_arr * b_arr
            l_ = L_arr + 0.3963377774 * a_ok + 0.2158037573 * b_ok
            m_ = L_arr - 0.1055613458 * a_ok - 0.0638541728 * b_ok
            s_ = L_arr - 0.0894841775 * a_ok - 1.2914855480 * b_ok
            l = l_ ** 3; m = m_ ** 3; s = s_ ** 3
            r_lin = 4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s
            g_lin = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s
            b_lin = -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s
            r = 0.822461 * r_lin + 0.177538 * g_lin
            g = 0.033194 * r_lin + 0.966805 * g_lin
            b_ = 0.017083 * r_lin + 0.072397 * g_lin + 0.910520 * b_lin
            return r, g, b_

    # Binary search for max C
    lo = np.zeros_like(L, dtype=np.float64)
    hi = np.full_like(L, 0.6, dtype=np.float64)

    for _ in range(40):
        mid = (lo + hi) * 0.5
        r, g, b_ = compute_rgb(L, mid, a, b)
        in_gamut = (r >= -1e-6) & (r <= 1.0+1e-6) & (g >= -1e-6) & (g <= 1.0+1e-6) & (b_ >= -1e-6) & (b_ <= 1.0+1e-6)
        lo = np.where(in_gamut, mid, lo)
        hi = np.where(in_gamut, hi, mid)

    return np.minimum(C, lo)


def oklch_to_srgb_array(L, C, h_rad):
    """OKLCH → sRGB [0,1] (NumPy arrays). Gamut-projected."""
    if not _HAS_NUMPY:
        raise RuntimeError("NumPy required for oklch_to_srgb_array")
    C = _project_chroma_array(L, C, h_rad, _oklch_to_linear_rgb)
    a = C * np.cos(h_rad)
    b_ = C * np.sin(h_rad)
    l_ = L + 0.3963377774 * a + 0.2158037573 * b_
    m_ = L - 0.1055613458 * a - 0.0638541728 * b_
    s_ = L - 0.0894841775 * a - 1.2914855480 * b_
    l = l_ ** 3
    m = m_ ** 3
    s = s_ ** 3
    r = 4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s
    g = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s
    b = -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s
    def gamma(x):
        x = np.maximum(x, 0.0)
        return np.where(x >= 0.0031308,
                        1.055 * np.power(x, 1/2.4) - 0.055,
                        12.92 * x)
    return gamma(r), gamma(g), gamma(b)


def oklch_to_p3_array(L, C, h_rad):
    """OKLCH → Display P3 [0,1] (NumPy arrays). Gamut-projected."""
    if not _HAS_NUMPY:
        raise RuntimeError("NumPy required for oklch_to_p3_array")
    C = _project_chroma_array(L, C, h_rad, _oklch_to_linear_p3)
    a = C * np.cos(h_rad)
    b_ = C * np.sin(h_rad)
    l_ = L + 0.3963377774 * a + 0.2158037573 * b_
    m_ = L - 0.1055613458 * a - 0.0638541728 * b_
    s_ = L - 0.0894841775 * a - 1.2914855480 * b_
    l = l_ ** 3
    m = m_ ** 3
    s = s_ ** 3
    r_lin = 4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s
    g_lin = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s
    b_lin = -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s
    r_p3 = 0.822461 * r_lin + 0.177538 * g_lin
    g_p3 = 0.033194 * r_lin + 0.966805 * g_lin
    b_p3 = 0.017083 * r_lin + 0.072397 * g_lin + 0.910520 * b_lin
    def gamma(x):
        x = np.maximum(x, 0.0)
        return np.where(x >= 0.0031308,
                        1.055 * np.power(x, 1/2.4) - 0.055,
                        12.92 * x)
    return gamma(r_p3), gamma(g_p3), gamma(b_p3)


# ══════════════════════════════════════════════════════════════════════════════
# Utilities
# ══════════════════════════════════════════════════════════════════════════════

def lerp(a: float, b: float, t: float) -> float:
    """Linear interpolation."""
    return a + (b - a) * t


def hue_lerp(h1: float, h2: float, t: float) -> float:
    """Shortest-arc hue interpolation (radians)."""
    diff = h2 - h1
    if diff > math.pi:
        diff -= 2 * math.pi
    elif diff < -math.pi:
        diff += 2 * math.pi
    return h1 + diff * t
