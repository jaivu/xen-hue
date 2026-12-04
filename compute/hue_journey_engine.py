"""
Hue-Journey Engine — Marco Bucci–inspired colour variation generator.

Generates a sequence of OKLCH keyframes from an anchor colour using
lighting-aware hue-shift, chroma, and lightness curves.

Material behaviour is derived from Material Properties (roughness,
metallic, subsurface_scattering) rather than hardcoded presets.
"""

import math
from dataclasses import dataclass
from typing import List, Optional, Tuple

from .color_kernel import rgb_to_oklch as _rgb_to_oklch_raw, oklch_to_rgb as _oklch_to_rgb
from .hue_journey_targets import _ease_cubic, _interpolate_curve, apply_zone_targets


@dataclass
class HueJourneyParams:
    light_dir: float = 0.5
    shadow_strength: float = 0.5
    bounce_strength: float = 0.3
    warm_cool_bias: float = 0.0
    roughness: float = 0.5
    metallic: float = 0.0
    subsurface_scattering: float = 0.0
    shadow_chroma_compression: float = 1.0
    highlight_expansion: float = 1.0
    hue_shift_amount: float = 0.35
    rim_strength: float = 0.0
    steps: int = 16
    # Optional artist targets in internal (L, C, hue-radians) order.
    highlight_target: Optional[Tuple[float, float, float]] = None
    shadow_target: Optional[Tuple[float, float, float]] = None
    bounce_target: Optional[Tuple[float, float, float]] = None
    highlight_target_strength: float = 0.0
    shadow_target_strength: float = 0.0
    bounce_target_strength: float = 0.0
    preserve_value: bool = True


def _srgb_to_oklch(r: float, g: float, b: float) -> Tuple[float, float, float]:
    """Canonical rgb_to_oklch returns (L, hue, C); internal convention is (L, C, hue)."""
    L, hue, C = _rgb_to_oklch_raw(r, g, b)
    return L, C, hue


def oklch_to_srgb(L: float, C: float, h: float) -> Tuple[float, float, float]:
    """Wrapper matching internal (L, C, h) parameter order."""
    return _oklch_to_rgb(L, C, h)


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
        params.metallic, params.subsurface_scattering, params.warm_cool_bias,
        light_intensity, shadow_strength, bounce_strength,
        params.hue_shift_amount,
    )
    light_C_boost, shadow_C_drop, bounce_C_boost, deep_C_boost = _material_chroma(
        params.metallic, params.roughness, params.subsurface_scattering, C0,
        params.shadow_chroma_compression, params.highlight_expansion,
    )
    lightness_peak, shadow_scale, deep_scale = _material_lightness(
        params.metallic, params.subsurface_scattering, params.highlight_expansion,
        params.roughness,
    )

    # Dark-anchor compensation (L0 < 0.35): preserves perceptual material
    # separation in dark values without altering mid/bright anchors (dark_w == 0).
    dark_w = max(0.0, min(1.0, (0.35 - L0) / 0.25))
    if dark_w > 0.0:
        lightness_peak = 0.85 + (lightness_peak - 0.85) * (1.0 + 0.8 * dark_w)
        dark_hue_boost = 1.0 + 0.5 * dark_w
        light_h_deg *= dark_hue_boost
        shadow_h_deg *= dark_hue_boost
        bounce_h_deg *= dark_hue_boost
        deep_h_deg *= dark_hue_boost

    # ── L curve ──
    light_L = L0 + (lightness_peak - L0) * light_intensity
    shadow_L = L0 * (1.0 - shadow_strength * shadow_scale)
    bounce_L = shadow_L + (L0 - shadow_L) * bounce_strength_eff * 0.5
    deep_L = shadow_L * deep_scale
    if dark_w > 0.0:
        # Lift shadow/bounce material spread out of near-black crush
        mat_l_delta = (params.metallic * 0.03 + (1.0 - params.roughness) * 0.025 + params.subsurface_scattering * 0.02) * dark_w
        bounce_L = min(0.95, bounce_L + mat_l_delta)
        shadow_L = min(0.95, shadow_L + mat_l_delta * 0.6)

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

    # RIM / edge light — a secondary highlight near the lit edge (grazing
    # Fresnel). Disabled unless rim_strength > 0 so existing behaviour and
    # tests (default 0) are preserved.
    if params.rim_strength > 0.001:
        rim_h = h0 + math.radians(light_h_deg * 0.6 * params.rim_strength)
        rim_L = min(1.0, light_L + 0.04)
        rim_C = C0 * (1.0 + 0.1 * params.rim_strength)
        l_keys.insert(1, (0.12, rim_L))
        c_keys.insert(1, (0.12, max(0.0, rim_C)))
        h_keys.insert(1, (0.12, rim_h))

    L_vals = _interpolate_curve(l_keys, params.steps)
    C_vals = _interpolate_curve(c_keys, params.steps)
    H_vals = _interpolate_curve(h_keys, params.steps)

    journey = list(zip(L_vals, C_vals, H_vals))
    return _apply_zone_targets(journey, params)


def _apply_zone_targets(
    journey: List[Tuple[float, float, float]], params: HueJourneyParams,
) -> List[Tuple[float, float, float]]:
    return apply_zone_targets(
        journey,
        highlight_target=getattr(params, "highlight_target", None),
        shadow_target=getattr(params, "shadow_target", None),
        bounce_target=getattr(params, "bounce_target", None),
        highlight_target_strength=getattr(params, "highlight_target_strength", 0.0),
        shadow_target_strength=getattr(params, "shadow_target_strength", 0.0),
        bounce_target_strength=getattr(params, "bounce_target_strength", 0.0),
        preserve_value=getattr(params, "preserve_value", True),
    )
