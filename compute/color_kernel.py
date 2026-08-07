"""Single shared deterministic color kernel.

This is the ONLY source of truth for all color math in xen_hue.
CPU geometry and GPU raster must produce identical results.

Exports:
    oklch_to_oklab, oklab_to_linear_rgb, oklab_to_rgb, rgb_to_oklch
    oklch_to_rgb, oklch_to_srgb_array, oklch_to_p3_array, gamut_max_chroma
    rgb_to_hsv, hsv_to_oklch
    oklch_to_uv, uv_to_oklch
    light_radiance, bounce_radiance, LIGHT_EXPOSURE
"""

import math
from typing import Tuple

from .oklch import (
    srgb_to_linear,
    linear_to_srgb,
    rgb_to_oklch,
    oklch_to_rgb,
    oklch_to_rgb_clipped,
    oklch_to_srgb_array,
    oklch_to_p3_array,
    gamut_max_chroma,
    lerp,
    hue_lerp,
)


# ══════════════════════════════════════════════════════════════════════════════
# OKLCH ↔ OKLAB
# ══════════════════════════════════════════════════════════════════════════════

def oklch_to_oklab(L: float, C: float, h: float) -> Tuple[float, float, float]:
    """OKLCH → OKLab (L, a, b)."""
    return L, C * math.cos(h), C * math.sin(h)


def oklab_to_linear_rgb(L: float, a: float, b: float) -> Tuple[float, float, float]:
    """OKLab → linear sRGB (unclamped). Matches GPU kernel exactly."""
    l_ = L + 0.3963377774 * a + 0.2158037573 * b
    m_ = L - 0.1055613458 * a - 0.0638541728 * b
    s_ = L - 0.0894841775 * a - 1.2914855480 * b
    l3 = l_ * l_ * l_
    m3 = m_ * m_ * m_
    s3 = s_ * s_ * s_
    return (
        4.0767416621 * l3 - 3.3077115913 * m3 + 0.2309699292 * s3,
        -1.2684380046 * l3 + 2.6097574011 * m3 - 0.3413193965 * s3,
        -0.0041960863 * l3 - 0.7034186147 * m3 + 1.7076147010 * s3,
    )


def oklab_to_rgb(L: float, a: float, b: float) -> Tuple[float, float, float]:
    """OKLab → sRGB [0,1], linear channels clipped to [0,1]."""
    r_lin, g_lin, b_lin = oklab_to_linear_rgb(L, a, b)
    return (
        linear_to_srgb(max(0.0, min(1.0, r_lin))),
        linear_to_srgb(max(0.0, min(1.0, g_lin))),
        linear_to_srgb(max(0.0, min(1.0, b_lin))),
    )


# ══════════════════════════════════════════════════════════════════════════════
# HSV (for geometry only — SV area mode)
# ══════════════════════════════════════════════════════════════════════════════

def rgb_to_hsv(r: float, g: float, b: float) -> Tuple[float, float, float]:
    """RGB [0,1] → HSV (h_deg [0,360], s [0,1], v [0,1])."""
    mx = max(r, g, b)
    mn = min(r, g, b)
    d = mx - mn
    s = 0.0 if mx == 0 else d / mx
    v = mx
    if d < 1e-10:
        h = 0.0
    elif mx == r:
        h = 60.0 * ((g - b) / d % 6)
    elif mx == g:
        h = 60.0 * ((b - r) / d + 2)
    else:
        h = 60.0 * ((r - g) / d + 4)
    if h < 0:
        h += 360.0
    return h, s, v


# ══════════════════════════════════════════════════════════════════════════════
# Physically-plausible lighting — linear working space, shared by the 4-color
# chips and the value/physical-range pickers so they can never drift.
#
# Model: two-light Lambertian diffuse + rough specular, computed in linear RGB.
#   reflected = albedo × irradiance          (diffuse, energy-linear)
#   specular  = light × F0 × (1-roughness)^2 (metals tint F0 with albedo)
# Tone-mapped with Reinhard (no hard clipping, highlights preserved).
# ══════════════════════════════════════════════════════════════════════════════

# Scene exposure: the key (direct) light is HDR — a gain lifts it so a mid-gray
# albedo under full white key reads near-white. Ambient fill stays at unit gain,
# so shadows keep a physically-plausible depth instead of washing out.
LIGHT_EXPOSURE = 5.0

DIELECTRIC_F0 = 0.04
SPECULAR_SCALE = 0.6
SPECULAR_AMBIENT_FACTOR = 0.35
BOUNCE_FACTOR = 1.0


def _srgb_to_linear(rgb):
    return (srgb_to_linear(rgb[0]), srgb_to_linear(rgb[1]), srgb_to_linear(rgb[2]))


def _linear_to_srgb(rgb):
    return (linear_to_srgb(rgb[0]), linear_to_srgb(rgb[1]), linear_to_srgb(rgb[2]))


def _fresnel_f0(metallic: float, albedo_linear: Tuple[float, float, float]) -> Tuple[float, float, float]:
    """Schlick F0: dielectrics reflect ~0.04 (white specular), metals reflect
    their albedo (tinted specular — gold highlights look gold)."""
    m = max(0.0, min(1.0, metallic))
    return tuple(0.04 * (1.0 - m) + a * m for a in albedo_linear)


def _reinhard(rgb, exposure):
    return tuple((c * exposure) / (1.0 + c * exposure) for c in rgb)


def light_radiance(base_rgb, key_rgb, key_i, amb_rgb, amb_i,
                   kf, af, roughness, metallic, ao,
                   spec_extra=0.0, key_gain=LIGHT_EXPOSURE):
    """Linear-space two-light radiance (diffuse + rough specular).

    base/key/amb in sRGB [0,1]. `kf`/`af` scale the key/ambient irradiance per
    step (0→1). AO dims ambient. Metallic kills diffuse (metals reflect rather
    than scatter) and tints specular via F0. Returns tone-mapped sRGB.

    The key light is treated as HDR (×`key_gain`) — direct sunlight is bright —
    while ambient fill stays at unit gain so shadows keep real depth. Reinhard
    tone-mapping preserves highlights. With no light (kf=af=0) returns the base
    albedo unchanged — the reference "unlit" tone.
    """
    bl = _srgb_to_linear(base_rgb)
    kl = tuple(srgb_to_linear(c) * key_i * kf * key_gain for c in key_rgb)
    al = tuple(srgb_to_linear(c) * amb_i * af * ao for c in amb_rgb)

    irr = (kl[0] + al[0], kl[1] + al[1], kl[2] + al[2])
    if irr[0] <= 1e-6 and irr[1] <= 1e-6 and irr[2] <= 1e-6:
        return tuple(base_rgb)

    diffuse_factor = 1.0 - max(0.0, min(1.0, metallic))
    diff = tuple(bl[i] * irr[i] * diffuse_factor for i in range(3))

    spec = (0.0, 0.0, 0.0)
    smoothness = 1.0 - max(0.0, min(1.0, roughness))
    if smoothness > 1e-4:
        f0 = _fresnel_f0(metallic, bl)
        energy = smoothness * smoothness
        s = SPECULAR_SCALE * energy * (1.0 + spec_extra)
        spec = tuple(
            kl[i] * f0[i] * s + al[i] * f0[i] * s * SPECULAR_AMBIENT_FACTOR
            for i in range(3)
        )

    rad = tuple(diff[i] + spec[i] for i in range(3))
    return _linear_to_srgb(_reinhard(rad, 1.0))


def bounce_radiance(base_rgb, key_rgb, key_i, bounce_intensity,
                    exposure=1.0):
    """Key-colored indirect bleed into shadowed areas.

    Physically, bounce carries the key light's color (reflected off a nearby
    surface) into the shadow side — a dim second key light, not a complement.
    """
    bl = _srgb_to_linear(base_rgb)
    kl = tuple(srgb_to_linear(c) * key_i for c in key_rgb)
    bi = max(0.0, min(1.0, bounce_intensity)) * BOUNCE_FACTOR
    rad = tuple(bl[i] * kl[i] * bi for i in range(3))
    return _linear_to_srgb(_reinhard(rad, exposure))


def hsv_to_oklch(h_deg: float, s: float, v: float) -> Tuple[float, float, float]:
    """HSV (h_deg [0,360], s, v) → OKLCH (L, hue_rad, C)."""
    c = v * s
    hp = h_deg / 60.0
    x = c * (1.0 - abs(hp % 2.0 - 1.0))
    m = v - c
    if hp < 1:
        r, g, b = c, x, 0
    elif hp < 2:
        r, g, b = x, c, 0
    elif hp < 3:
        r, g, b = 0, c, x
    elif hp < 4:
        r, g, b = 0, x, c
    elif hp < 5:
        r, g, b = x, 0, c
    else:
        r, g, b = c, 0, x
    return rgb_to_oklch(r + m, g + m, b + m)


# ══════════════════════════════════════════════════════════════════════════════
# UV projection — single canonical geometry for CPU marker/paste/hit-test
# Must match GPU fragment shader UV→OKLCH mapping exactly.
# ══════════════════════════════════════════════════════════════════════════════

def oklch_to_uv(L: float, C: float, hue: float, mode: str, cmax: float) -> Tuple[float, float]:
    """OKLCH → canonical UV. Inverse of uv_to_oklch.

    Canonical UV: u=x/width, v=1-y/height (v=1 top, v=0 bottom).
    """
    if mode == "cl":
        return C / max(cmax, 0.001), L
    elif mode == "hc":
        return hue / (2 * math.pi), C / max(cmax, 0.001)
    else:
        r, g, b = oklch_to_rgb(L, C, hue)
        _, s, v_val = rgb_to_hsv(r, g, b)
        return s, v_val


def uv_to_oklch(u: float, v: float, mode: str, slider_val: float, cmax: float) -> Tuple[float, float, float]:
    """Canonical UV → OKLCH (L, C, hue_rad).

    Canonical UV: u=x/width, v=1-y/height. v=1 at top, v=0 at bottom.
    """
    if mode == "cl":
        return v, u * cmax, slider_val
    elif mode == "hc":
        return slider_val, v * cmax, u * 2 * math.pi
    else:
        hue_deg = slider_val * 180.0 / math.pi
        L, hue_rad, C = hsv_to_oklch(hue_deg, u, v)
        return L, C, hue_rad
