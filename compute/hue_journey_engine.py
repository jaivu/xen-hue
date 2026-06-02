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
    shadow_chroma_compression: float = 1.0
    highlight_expansion: float = 1.0
    hue_shift_amount: float = 0.35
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
                        shadow_strength: float, bounce_strength: float,
                        hue_shift_amount: float = 0.35,
                        ) -> Tuple[float, float, float, float]:
    """Compute per‑zone hue shifts (in degrees) from material properties.
    
    v4: hue_shift_amount amplifies all zone shifts by 50–75%.
    """
    # Base shifts — the raw colour-travel degrees per zone
    light_h = 5.0
    shadow_h = -8.0
    bounce_h = 15.0
    deep_h = 20.0

    # Warm/cool bias — artist's temperature preference
    light_h += warm_cool_bias * 10.0
    shadow_h += warm_cool_bias * 5.0
    bounce_h += warm_cool_bias * 8.0
    deep_h += warm_cool_bias * 6.0

    # Metallic attenuation — metals have less hue travel
    light_h *= (1.0 - metallic * 0.5)
    shadow_h *= (1.0 - metallic * 0.3)
    bounce_h *= (1.0 + metallic * 0.2)
    deep_h *= (1.0 + metallic * 0.15)

    # Subsurface additive — SSS adds warm hue shift in light and bounce
    light_h += subsurface * 8.0
    bounce_h += subsurface * 5.0

    # v4: Hue travel amplification — use hue_shift_amount as a multiplier
    # This allows presets with high hue_shift_amount to produce more
    # dramatic colour travel through light/shadow zones.
    hue_mult = 1.0 + hue_shift_amount * 0.5
    light_h *= hue_mult
    shadow_h *= hue_mult
    bounce_h *= hue_mult
    deep_h *= hue_mult

    return light_h, shadow_h, bounce_h, deep_h


def _material_chroma(metallic: float, roughness: float, subsurface: float,
                     C0: float, shadow_chroma_compression: float = 1.0,
                     highlight_expansion: float = 1.0,
                     ) -> Tuple[float, float, float, float]:
    """Compute per‑zone chroma offsets from material properties.
    
    v4 changes:
    1. Shadow chroma: subsurface materials can retain or gain chroma
    2. Roughness controls curve shape (exponent), not just magnitude
    3. highlight_expansion split between highlight and bounce chroma
    """
    # Highlight chroma boost — driven by highlight_expansion
    # v4: reduced base (0.15 -> 0.12) to avoid over-saturation
    light_C_boost = (0.12 - metallic * 0.08) * highlight_expansion

    # Shadow chroma drop — the most impactful equation
    # v4: roughness controls exponent (curve shape), scc controls magnitude
    # At roughness=0: exponent=1.0 (linear drop)
    # At roughness=1: exponent=0.6 (sharper drop near anchor, flatter at depth)
    roughness_exponent = 1.0 - roughness * 0.4
    base_drop = -(0.04 + 0.08 * (roughness ** roughness_exponent))
    shadow_chroma_drop = base_drop * shadow_chroma_compression

    # v4: Chroma-rich shadow support — SSS materials retain or gain chroma
    # subsurface * 0.08 counteracts the base_drop for translucent materials
    # At subsurface=0: no effect (opaque materials behave as before)
    # At subsurface=0.6: +0.048 chroma boost in shadow
    shadow_chroma_drop += subsurface * 0.08

    # Bounce chroma — v4: highlight_expansion also lifts bounce chroma
    # for smooth materials, creating a richer bounce response
    bounce_C_boost = metallic * 0.08 + (1.0 - roughness) * 0.04 * highlight_expansion

    # Deep chroma — always reduced, driven by roughness and subsurface
    deep_C_boost = -0.05 - roughness * 0.05 - subsurface * 0.05

    return light_C_boost, shadow_chroma_drop, bounce_C_boost, deep_C_boost


def _material_lightness(metallic: float, subsurface: float,
                        highlight_expansion: float = 1.0,
                        roughness: float = 0.5,
                        ) -> Tuple[float, float, float]:
    """Compute per‑zone lightness parameters from material properties.
    
    v4: roughness drives highlight shape — smooth materials get strong
    highlight lift, rough materials flatten toward anchor lightness.
    """
    # v4: roughness-driven highlight shape
    # At roughness=0 (smooth): peak = 0.95 (strong highlight lift)
    # At roughness=0.5 (medium): peak = 0.90 (moderate lift)
    # At roughness=1.0 (rough): peak = 0.85 (flat, no lift)
    lightness_peak = 0.85 + (1.0 - roughness) * 0.10

    # Metallic adds a small additional lift on top
    lightness_peak += metallic * 0.05

    # Apply highlight expansion: scale the gap between L0 and peak
    lightness_peak = 0.85 + (lightness_peak - 0.85) * highlight_expansion

    # Shadow scale — SSS brightens shadows (light bleeds through)
    shadow_scale = 0.30 + subsurface * 0.10

    # Deep scale — metals and SSS make deep terminator darker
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
        params.hue_shift_amount,
    )
    light_C_boost, shadow_C_drop, bounce_C_boost, deep_C_boost = _material_chroma(
        params.metallic, params.roughness, params.subsurface, C0,
        params.shadow_chroma_compression, params.highlight_expansion,
    )
    lightness_peak, shadow_scale, deep_scale = _material_lightness(
        params.metallic, params.subsurface, params.highlight_expansion,
        params.roughness,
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
