"""
Hue-Journey Engine — Marco Bucci–inspired colour variation generator.

Generates a sequence of OKLCH keyframes from an anchor colour using
lighting-aware hue-shift, chroma, and lightness curves.

Material behaviour is derived from Material Properties (roughness,
metallic, subsurface) rather than hardcoded presets.
"""

import math
from dataclasses import dataclass
from typing import List, Tuple


@dataclass
class HueJourneyParams:
    light_dir: float = 0.5
    shadow_strength: float = 0.5
    bounce_strength: float = 0.3
    warm_cool_bias: float = 0.0
    roughness: float = 0.5
    metallic: float = 0.0
    subsurface: float = 0.0
    steps: int = 16


# ═══════════════════════════════════════════════════════════════════════
# OKLCH conversion helpers
# ═══════════════════════════════════════════════════════════════════════

def _to_lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _srgb_to_oklch(r: float, g: float, b: float) -> Tuple[float, float, float]:
    rl, gl, bl = _to_lin(r), _to_lin(g), _to_lin(b)
    l_ = (0.4122214708 * rl + 0.5363325363 * gl + 0.0514459929 * bl) ** (1 / 3)
    m_ = (0.2119034982 * rl + 0.6806995451 * gl + 0.1073969566 * bl) ** (1 / 3)
    s_ = (0.0883024619 * rl + 0.2817188376 * gl + 0.6299787005 * bl) ** (1 / 3)
    L = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    b_ok = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    hue = math.atan2(b_ok, a)
    chroma = math.sqrt(a * a + b_ok * b_ok)
    return L, chroma, hue


def _srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _linear_to_srgb(c: float) -> float:
    return 12.92 * c if c <= 0.0031308 else 1.055 * (c ** (1 / 2.4)) - 0.055


def oklch_to_srgb(L: float, C: float, h: float) -> Tuple[float, float, float]:
    a = C * math.cos(h)
    b_ = C * math.sin(h)
    l_ = L + 0.3963377774 * a + 0.2158037573 * b_
    m_ = L - 0.1055613458 * a - 0.0638541728 * b_
    s_ = L - 0.0894841775 * a - 1.2914855480 * b_
    l = l_ ** 3
    m = m_ ** 3
    s = s_ ** 3
    r = +4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s
    g = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s
    b = -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s
    r = max(0.0, min(1.0, r))
    g = max(0.0, min(1.0, g))
    b = max(0.0, min(1.0, b))
    def _gamma(x: float) -> float:
        return 12.92 * x if x <= 0.0031308 else 1.055 * (x ** (1 / 2.4)) - 0.055
    return _gamma(r), _gamma(g), _gamma(b)


# ═══════════════════════════════════════════════════════════════════════
# Curve interpolation
# ═══════════════════════════════════════════════════════════════════════

def _ease_cubic(t: float) -> float:
    return t * t * (3.0 - 2.0 * t) if 0.0 <= t <= 1.0 else t


def _interpolate_curve(keyframes: List[Tuple[float, float]], steps: int) -> List[float]:
    if not keyframes:
        return [0.0] * steps
    if len(keyframes) == 1:
        return [keyframes[0][1]] * steps

    keyframes = sorted(keyframes, key=lambda kv: kv[0])
    result = []
    for i in range(steps):
        t = i / (steps - 1) if steps > 1 else 0.0
        if t <= keyframes[0][0]:
            result.append(keyframes[0][1])
            continue
        if t >= keyframes[-1][0]:
            result.append(keyframes[-1][1])
            continue
        for j in range(len(keyframes) - 1):
            t0, v0 = keyframes[j]
            t1, v1 = keyframes[j + 1]
            if t0 <= t <= t1:
                local_t = _ease_cubic((t - t0) / (t1 - t0))
                result.append(v0 + (v1 - v0) * local_t)
                break
    return result


# ═══════════════════════════════════════════════════════════════════════
# Material‑dependent parameter computation
# ═══════════════════════════════════════════════════════════════════════

def _material_hue_shift(metallic: float, subsurface: float,
                        warm_cool_bias: float, light_intensity: float,
                        shadow_strength: float, bounce_strength: float
                        ) -> Tuple[float, float, float, float]:
    """Compute per‑zone hue shifts (in degrees) from material properties."""
    light_h = 5.0
    shadow_h = -8.0
    bounce_h = 15.0
    deep_h = 20.0

    light_h += warm_cool_bias * 10.0
    shadow_h += warm_cool_bias * 5.0
    bounce_h += warm_cool_bias * 8.0
    deep_h += warm_cool_bias * 6.0

    light_h *= (1.0 - metallic * 0.5)
    shadow_h *= (1.0 - metallic * 0.3)
    bounce_h *= (1.0 + metallic * 0.2)
    deep_h *= (1.0 + metallic * 0.15)

    light_h += subsurface * 8.0
    bounce_h += subsurface * 5.0

    return light_h, shadow_h, bounce_h, deep_h


def _material_chroma(metallic: float, roughness: float, subsurface: float,
                     C0: float) -> Tuple[float, float, float, float]:
    """Compute per‑zone chroma offsets from material properties."""
    light_C_boost = 0.15 - metallic * 0.10
    shadow_chroma_drop = -(0.04 + 0.08 * roughness)
    bounce_C_boost = metallic * 0.08
    deep_C_boost = -0.05 - roughness * 0.05 - subsurface * 0.05
    return light_C_boost, shadow_chroma_drop, bounce_C_boost, deep_C_boost


def _material_lightness(metallic: float, subsurface: float,
                        ) -> Tuple[float, float, float]:
    """Compute per‑zone lightness parameters from material properties."""
    lightness_peak = 0.85 + metallic * 0.05
    shadow_scale = 0.30 + subsurface * 0.10
    deep_scale = 0.50 - metallic * 0.10 - subsurface * 0.05
    return lightness_peak, shadow_scale, deep_scale


# ═══════════════════════════════════════════════════════════════════════
# Main generation
# ═══════════════════════════════════════════════════════════════════════

def generate_hue_journey(
    anchor_oklch: Tuple[float, float, float],
    params: HueJourneyParams,
) -> List[Tuple[float, float, float]]:
    """
    Generate a sequence of OKLCH keyframes for a hue journey.

    Zones: highlight → anchor → shadow → bounce → deep terminator.

    Material behaviour (roughness, metallic, subsurface) is derived
    dynamically — no hardcoded presets.
    """
    L0, C0, h0 = anchor_oklch

    light_intensity = params.light_dir
    shadow_strength = params.shadow_strength
    bounce_strength = params.bounce_strength
    bounce_strength_eff = bounce_strength * (1.0 + params.metallic * 0.8)

    light_h_deg, shadow_h_deg, bounce_h_deg, deep_h_deg = _material_hue_shift(
        params.metallic, params.subsurface, params.warm_cool_bias,
        light_intensity, shadow_strength, bounce_strength,
    )
    light_C_boost, shadow_C_drop, bounce_C_boost, deep_C_boost = _material_chroma(
        params.metallic, params.roughness, params.subsurface, C0,
    )
    lightness_peak, shadow_scale, deep_scale = _material_lightness(
        params.metallic, params.subsurface,
    )

    # ── L curve ──
    light_L = L0 + (lightness_peak - L0) * light_intensity
    shadow_L = L0 * (1.0 - shadow_strength * shadow_scale)
    bounce_L = shadow_L + (L0 - shadow_L) * bounce_strength_eff * 0.5
    deep_L = shadow_L * deep_scale

    l_keys: List[Tuple[float, float]] = [
        (0.0, light_L),
        (0.3, L0),
        (0.7, shadow_L),
        (0.9, bounce_L),
        (1.0, deep_L),
    ]

    # ── C curve ──
    light_C = C0 + light_C_boost * light_intensity
    shadow_C = C0 + shadow_C_drop * shadow_strength
    bounce_C = C0 * (1.0 + bounce_C_boost * bounce_strength_eff)
    deep_C = C0 + deep_C_boost

    c_keys: List[Tuple[float, float]] = [
        (0.0, max(0.0, light_C)),
        (0.3, C0),
        (0.7, max(0.0, shadow_C)),
        (0.9, max(0.0, bounce_C)),
        (1.0, max(0.0, deep_C)),
    ]

    # ── H curve ──
    light_h = h0 + math.radians(light_h_deg * light_intensity)
    shadow_h = h0 + math.radians(shadow_h_deg * shadow_strength)
    bounce_h = h0 + math.radians(bounce_h_deg * bounce_strength_eff)
    deep_h = h0 + math.radians(deep_h_deg * (1.0 - light_intensity))

    h_keys: List[Tuple[float, float]] = [
        (0.0, light_h),
        (0.3, h0),
        (0.7, shadow_h),
        (0.9, bounce_h),
        (1.0, deep_h),
    ]

    L_vals = _interpolate_curve(l_keys, params.steps)
    C_vals = _interpolate_curve(c_keys, params.steps)
    H_vals = _interpolate_curve(h_keys, params.steps)

    return list(zip(L_vals, C_vals, H_vals))
