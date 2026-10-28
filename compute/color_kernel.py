"""Single shared deterministic color kernel.

This is the ONLY source of truth for all color math in xen_hue.
CPU geometry and GPU raster must produce identical results.

Exports:
    oklch_to_oklab, oklab_to_linear_rgb, oklab_to_rgb, rgb_to_oklch
    oklch_to_rgb, oklch_to_srgb_array, oklch_to_p3_array, gamut_max_chroma
    rgb_to_hsv, hsv_to_oklch
    oklch_to_uv, uv_to_oklch
    light_radiance, bounce_radiance, kelvin_to_rgb
    LIGHT_EXPOSURE, TONEMAP_MODES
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
    _gamut_max_chroma_bisect,      # reference solver, tests only
    _oklch_to_linear_p3,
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


# Neutral gate: HSV saturation band over which a local colour fades between
# "treat as gray" (0.0) and "treat as coloured" (1.0). A hard test at one
# threshold made a 1% saturation change snap the Shadow chip, the ramp and the
# hint of SSS by several 8-bit LSBs; the band turns that step into a slope.
NEUTRAL_SAT_LO = 0.10
NEUTRAL_SAT_HI = 0.14


def neutral_weight(hsv_s: float,
                   lo: float = NEUTRAL_SAT_LO,
                   hi: float = NEUTRAL_SAT_HI) -> float:
    """Smooth 0→1 weight for chroma-dependent effects, from HSV saturation.

    0.0 at or below ``lo`` (pure-ish gray: effects off), 1.0 at or above ``hi``
    (saturated: effects unchanged) and smoothstep in between. Multiplying an
    effect's strength by this weight replaces ``if hsv_s > threshold`` gates
    without changing either endpoint.
    """
    if hsv_s <= lo:
        return 0.0
    if hsv_s >= hi:
        return 1.0
    t = (hsv_s - lo) / (hi - lo)
    return t * t * (3.0 - 2.0 * t)


# ══════════════════════════════════════════════════════════════════════════════
# Physically-plausible lighting — linear working space, shared by the 4-color
# chips and the value/physical-range pickers so they can never drift.
#
# Model: key + ambient + independent rim, with diffuse and rough specular in linear RGB.
#   reflected = albedo × irradiance          (diffuse, energy-linear)
#   specular  = light × F0 × (1-roughness)^2 (metals tint F0 with albedo)
# Tone-mapped with Reinhard (no hard clipping, highlights preserved).
# ══════════════════════════════════════════════════════════════════════════════

# Default scene exposure, applied equally to key, ambient and rim radiance.
LIGHT_EXPOSURE = 5.0

DIELECTRIC_F0 = 0.04
SPECULAR_SCALE = 0.6
SPECULAR_AMBIENT_FACTOR = 0.35
BOUNCE_FACTOR = 1.0

# Tonemapping selectable in the UI:
#   reinhard      — per-channel Reinhard (classic, preserves channel zeroes)
#   reinhard_lum  — luminance-preserving Reinhard (hue/ratio preserving)
#   aces          — ACES filmic (Narkowicz 2016 approximation)
TONEMAP_MODES = ("reinhard", "reinhard_lum", "aces")


def kelvin_to_rgb(temp_k: float, tint: float = 0.0) -> Tuple[float, float, float]:
    """Blackbody color temperature → sRGB [0,1], plus a green/magenta tint.

    Temperature uses the Tanner Helland RGB approximation, not spectral
    integration or a calibrated illuminant. Tint is an artistic offset:
    positive pushes green, negative pushes magenta (not a measured Duv).
    """
    t = max(1000.0, min(40000.0, temp_k)) / 100.0
    if t <= 66.0:
        r = 255.0
        g = 99.4708025861 * math.log(t) - 161.1195681661
        b = 0.0 if t <= 19.0 else 138.5177312231 * math.log(t - 10.0) - 305.0447927307
    else:
        r = 329.698727446 * (t - 60.0) ** -0.1332047592
        g = 288.1221695283 * (t - 60.0) ** -0.0755148492
        b = 255.0
    r = max(0.0, min(1.0, r / 255.0))
    g = max(0.0, min(1.0, g / 255.0))
    b = max(0.0, min(1.0, b / 255.0))
    tint = max(-1.0, min(1.0, tint))
    if tint > 0.0:
        g = min(1.0, g + tint * 0.10)
        r = max(0.0, r - tint * 0.04)
        b = max(0.0, b - tint * 0.04)
    else:
        t_ = -tint
        g = max(0.0, g - t_ * 0.10)
        r = min(1.0, r + t_ * 0.04)
        b = min(1.0, b + t_ * 0.04)
    return (r, g, b)


def _srgb_to_linear(rgb):
    return (srgb_to_linear(rgb[0]), srgb_to_linear(rgb[1]), srgb_to_linear(rgb[2]))


def _linear_to_srgb(rgb):
    return (linear_to_srgb(rgb[0]), linear_to_srgb(rgb[1]), linear_to_srgb(rgb[2]))


def _fresnel_f0(metallic: float, albedo_linear: Tuple[float, float, float],
                ior: float = 1.5) -> Tuple[float, float, float]:
    """Schlick F0: dielectrics reflect F0 = ((IOR-1)/(IOR+1))² (1.5 → 0.04,
    white specular), metals reflect their albedo (tinted specular — gold
    highlights look gold)."""
    m = max(0.0, min(1.0, metallic))
    ior = max(1.0, min(2.5, ior))
    f0_diel = ((ior - 1.0) / (ior + 1.0)) ** 2
    return tuple(f0_diel * (1.0 - m) + a * m for a in albedo_linear)


def _reinhard(rgb, exposure):
    return tuple((c * exposure) / (1.0 + c * exposure) for c in rgb)


def _reinhard_lum(rgb, exposure):
    """Luminance-preserving Reinhard: tone-map the luminance, scale RGB by the
    ratio — keeps hue/saturation ratios intact (no per-channel hue shift)."""
    y = 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]
    # Algebraically yt/y = exposure/(1+y*exposure), including near black.
    # Avoid a threshold that silently switches to a different hue response.
    s = exposure / (1.0 + y * exposure)
    return tuple(c * s for c in rgb)


def _aces_filmic(rgb, exposure):
    """ACES filmic approximation (Narkowicz 2016), per-channel."""
    out = []
    for c in rgb:
        x = c * exposure
        o = (x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14)
        out.append(max(0.0, min(1.0, o)))
    return tuple(out)


def _tone_map(rgb, exposure, mode="reinhard"):
    if mode == "aces":
        return _aces_filmic(rgb, exposure)
    if mode == "reinhard_lum":
        return _reinhard_lum(rgb, exposure)
    return _reinhard(rgb, exposure)


def light_radiance(base_rgb, key_rgb, key_i, amb_rgb, amb_i,
                   kf, af, roughness, metallic, ao,
                   spec_extra=0.0, key_gain=LIGHT_EXPOSURE,
                   ior=1.5, tone_mode="reinhard",
                   rim_rgb=(0.0, 0.0, 0.0), rim_i=0.0, rim_factor=0.0,
                   atmospheric_depth=0.0):
    """Linear-space three-light radiance (diffuse + rough specular).

    base/key/amb in sRGB [0,1]. `kf`/`af` scale the key/ambient irradiance per
    step (0→1). AO dims ambient. Metallic kills diffuse (metals reflect rather
    than scatter) and tints specular via F0. Returns tone-mapped sRGB.

    `key_gain` is the legacy API name for scene exposure (2**EV), applied to
    the sum of all sources before tonemapping. The independent rim uses an
    explicit edge factor. A black light or zero intensity contributes nothing;
    no illumination returns black. `ior` controls dielectric specular strength.
    The material model is a bounded palette approximation, not a microfacet
    BRDF. Haze mixes scene radiance before exposure and tonemapping.
    """
    bl = _srgb_to_linear(base_rgb)
    kf = max(0.0, min(1.0, kf))
    af = max(0.0, min(1.0, af))
    ao = max(0.0, min(1.0, ao))
    kl = tuple(srgb_to_linear(c) * max(0.0, key_i) * kf for c in key_rgb)
    # AO is ambient visibility, independent of whether the key is switched on.
    # It never blocks direct key/rim illumination or atmospheric airlight.
    al = tuple(srgb_to_linear(c) * max(0.0, amb_i) * af * ao for c in amb_rgb)

    rl = tuple(srgb_to_linear(c) * max(0.0, rim_i) * max(0.0, rim_factor) for c in rim_rgb)
    irr = tuple(kl[i] + al[i] + rl[i] for i in range(3))
    f0 = _fresnel_f0(metallic, bl, ior)
    diffuse_factor = 1.0 - max(0.0, min(1.0, metallic))
    # Reserve the Fresnel reflection fraction instead of adding specular on
    # top of an already fully reflecting diffuse surface.
    diff = tuple(bl[i] * irr[i] * diffuse_factor * (1.0 - f0[i]) for i in range(3))

    smoothness = 1.0 - max(0.0, min(1.0, roughness))
    # Rough surfaces broaden their reflection; they do not stop reflecting.
    # Retain a broad baseline so a fully rough metal cannot become black just
    # because this palette has no geometry to integrate a specular lobe over.
    # These highlight weights are artistic, bounded approximations.
    weight = 0.25 + 0.75 * smoothness * smoothness
    s = min(1.0, SPECULAR_SCALE * weight * max(0.0, 1.0 + spec_extra))
    spec = tuple(
        (kl[i] + rl[i]) * f0[i] * s + al[i] * f0[i] * s * SPECULAR_AMBIENT_FACTOR
        for i in range(3)
    )

    rad = tuple(diff[i] + spec[i] for i in range(3))
    airlight = tuple(srgb_to_linear(c) * max(0.0, amb_i) for c in amb_rgb)
    rad = atmospheric_radiance(rad, airlight, atmospheric_depth)
    mapped = _tone_map(rad, key_gain, tone_mode)
    # Luminance Reinhard can leave individual saturated channels above 1.
    # Scale them together into display range, preserving linear RGB ratios.
    peak = max(1.0, max(mapped))
    return _linear_to_srgb(tuple(c / peak for c in mapped))


def rim_edge_factor(t, boost=0.0):
    """Fixed lit-edge profile for the palette/cube's abstract surface sweep.

    This is an artist-directed edge approximation, not a geometric light solver.
    RIM+ boosts an existing third source; it cannot create light by itself.
    """
    edge = max(0.0, min(1.0, (t - 0.78) / 0.22))
    return edge * edge * (1.0 + max(0.0, boost))


def bounce_radiance(base_rgb, bounce_rgb, bounce_intensity,
                    exposure=1.0, tone_mode="reinhard"):
    """Ground-colored indirect bleed into shadowed areas.

    Physically, bounce carries the color of the SURFACE the light reflects off
    (the ground plane) — not the key. `bounce_rgb` is that ground albedo,
    `bounce_intensity` its strength. Exposed at the same gain as the key light
    so the fill reads as light reflecting up, brighter than the ambient shadow.
    """
    bl = _srgb_to_linear(base_rgb)
    gl = tuple(srgb_to_linear(c) * max(0.0, min(1.0, bounce_intensity)) * BOUNCE_FACTOR
               for c in bounce_rgb)
    rad = tuple(bl[i] * gl[i] for i in range(3))
    return _linear_to_srgb(_tone_map(rad, exposure, tone_mode))


def atmosphere_transmittance(depth: float) -> float:
    """Beer–Lambert T = exp(-tau); normalized Haze [0,1] maps to tau = 3*depth².

    This is homogeneous, wavelength-independent extinction. The slider controls
    optical thickness, not physical distance: no scene scale is available. The
    quadratic mapping is a UI taper, not physics: it keeps low slider values
    gentle (T(0.1) = 0.97, T(0.2) = 0.89) while T(0) = 1 and T(1) = exp(-3) are
    unchanged, so optical thickness is not linear in the slider.
    """
    d = max(0.0, min(1.0, depth))
    return math.exp(-3.0 * d * d)


def atmospheric_radiance(radiance, airlight, depth):
    """Constant-airlight solution: L = T*L_surface + (1-T)*L_air.

    Both arguments are scene-linear radiance. No artificial lightness lift,
    hue rotation or shadow-specific depth. Black airlight gives extinction only.
    """
    if depth <= 0.0:
        return radiance
    transmission = atmosphere_transmittance(depth)
    return tuple(transmission * c + (1.0 - transmission) * a
                 for c, a in zip(radiance, airlight))


def atmospheric_perspective(base_rgb, ambient_rgb, depth) -> Tuple[float, float, float]:
    """Compatibility helper for sRGB inputs (unit ambient radiance).

    Live lighting uses atmospheric_radiance before its shared tone mapper.
    """
    if depth <= 0.0:
        return base_rgb
    return _linear_to_srgb(atmospheric_radiance(
        _srgb_to_linear(base_rgb), _srgb_to_linear(ambient_rgb), depth))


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
