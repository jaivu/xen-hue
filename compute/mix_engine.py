"""Physically-inspired paint mixing engine.

Provides three mixing modes:
- Perceptual: OKLCH interpolation (fast, predictable)
- Pigment: Subtractive mixing via mix_pigment (painter-oriented)
- Hybrid: Pigment mix + OKLCH correction (visual consistency)

All functions are stateless. No UI, no persistence, no timers.
"""

import math
from enum import Enum
from typing import Optional, Tuple, List

try:
    from ..lib_xen import mix_pigment as _mix_pigment
except Exception:
    _mix_pigment = None

from .color_kernel import (
    srgb_to_linear as _srgb_to_linear,
    linear_to_srgb as _linear_to_srgb,
    rgb_to_oklch as _rgb_to_oklch,
    oklch_to_rgb as _oklch_to_rgb,
    lerp as _lerp,
    hue_lerp as _hue_lerp,
)


class MixMode(Enum):
    PERCEPTUAL = "perceptual"
    PIGMENT = "pigment"
    HYBRID = "hybrid"


# ══════════════════════════════════════════════════════════════════════════════
# CORE MIXING
# ══════════════════════════════════════════════════════════════════════════════

def mix_perceptual(a, b, ratio):
    """OKLCH interpolation. Fast, predictable, visually uniform."""
    la, ha, ca = _rgb_to_oklch(*a)
    lb, hb, cb = _rgb_to_oklch(*b)
    L = _lerp(la, lb, ratio)
    h = _hue_lerp(ha, hb, ratio)
    C = _lerp(ca, cb, ratio)
    return _oklch_to_rgb(L, C, h)


def mix_pigment_mode(a, b, ratio):
    """Subtractive pigment mixing via Rust lib."""
    if _mix_pigment is None:
        return mix_perceptual(a, b, ratio)
    return _mix_pigment(a, b, ratio)


def mix_hybrid(a, b, ratio):
    """Pigment mix blended with OKLCH correction.

    70% subtractive character + 30% perceptual correction.
    Preserves painterly neutralization while maintaining gamut safety.
    """
    pig = mix_pigment_mode(a, b, ratio)
    per = mix_perceptual(a, b, ratio)
    return (
        max(0.0, min(1.0, pig[0] * 0.7 + per[0] * 0.3)),
        max(0.0, min(1.0, pig[1] * 0.7 + per[1] * 0.3)),
        max(0.0, min(1.0, pig[2] * 0.7 + per[2] * 0.3)),
    )


_MIX_DISPATCH = {
    MixMode.PERCEPTUAL: mix_perceptual,
    MixMode.PIGMENT: mix_pigment_mode,
    MixMode.HYBRID: mix_hybrid,
}


def mix(a, b, ratio=0.5, mode=MixMode.PERCEPTUAL):
    """Mix two sRGB colors.

    Args:
        a: (r, g, b) in [0, 1]
        b: (r, g, b) in [0, 1]
        ratio: 0.0 = all a, 1.0 = all b
        mode: mixing algorithm

    Returns:
        (r, g, b) in [0, 1]
    """
    ratio = max(0.0, min(1.0, ratio))
    return _MIX_DISPATCH[mode](a, b, ratio)


# ══════════════════════════════════════════════════════════════════════════════
# MIX STRIP
# ══════════════════════════════════════════════════════════════════════════════

def mix_strip(a, b, steps=5, mode=MixMode.PERCEPTUAL):
    """Generate gradient strip between two colors.

    Returns list of (r, g, b) tuples.
    steps=5 → [A, 25%, 50%, 75%, B]
    """
    if steps < 2:
        return [a]
    result = []
    for i in range(steps):
        t = i / (steps - 1)
        result.append(mix(a, b, t, mode))
    return result


# ══════════════════════════════════════════════════════════════════════════════
# ══════════════════════════════════════════════════════════════════════════════
# QUARANTINED — Experimental material-aware mixing functions.
# These are NOT used in production. auto_mix.py delegates to material_bias.py
# instead. These functions may be revived for MIX STRIP material-aware preview.
# Do NOT call from new code without reviewing formula divergence from
# compute/material_bias.py.  — V3.0 architecture review, 2026-06-14
# ══════════════════════════════════════════════════════════════════════════════

def _material_params(material):
    """Extract mixing modifiers from a MaterialProfile.

    QUARANTINED — experimental, not used in production.
    Returns (contamination, chroma_loss, warmth_shift, roughness_hue_shift).
    Four independent visual effects:
    - contamination: roughness → pull toward neutral mix
    - chroma_loss: metallic/sss → desaturation
    - warmth_shift: sss × hue_shift_warmth → OKLCH hue rotation
    - roughness_hue_shift: roughness → shift hue away from pure mix
    """
    if material is None:
        return 0.0, 0.0, 0.0, 0.0

    # Contamination: roughness² × 0.8 — reduced to let hue effects dominate
    contamination = material.roughness * material.roughness * 0.8

    # Chroma loss: metallic + SSS each contribute
    chroma_loss = 0.0
    if material.metallic > 0.15:
        chroma_loss += (material.metallic - 0.15) * 2.0
    if material.subsurface_scattering > 0.1:
        chroma_loss += material.subsurface_scattering * 0.3

    # Warmth: SSS × hue_shift_warmth
    warmth = material.hue_shift_warmth * material.subsurface_scattering

    # Roughness hue shift: rough surfaces shift hue toward warm/green
    # velvet(0.75)→+56°, skin(0.45)→+6°, wax(0.35)→+1°, silver(0.10)→0°
    roughness_hue_shift = max(0.0, (material.roughness - 0.3) ** 2 * 150.0)

    return contamination, chroma_loss, warmth, roughness_hue_shift


def mix_material(a, b, ratio, mode=MixMode.PERCEPTUAL, material=None):
    """Mix with material-aware adjustments.

    QUARANTINED — experimental, not used in production.
    Candidate for MIX STRIP material-aware preview.
    Material modifies the mix via four independent effects:
    - contamination: roughness → pull ratio toward 0.5
    - chroma_loss: metallic/sss → desaturate mid-mix
    - warmth_shift: SSS → rotate OKLCH hue (subsurface warmth)
    - roughness_hue_shift: roughness → rotate OKLCH hue (surface scattering)
    """
    base = mix(a, b, ratio, mode)
    if material is None:
        return base
    contamination, chroma_loss, warmth, roughness_hue_shift = _material_params(material)

    # Contamination: non-linear pull toward 0.5
    if contamination > 0.01:
        pull = min(contamination, 2.0)
        factor = (1.0 - (1.0 - pull / 2.0) ** 2.0)
        contam_r = ratio + (0.5 - ratio) * factor
        contam_r = max(0.0, min(1.0, contam_r))
        base = mix(a, b, contam_r, mode)

    # Chroma loss: desaturate in mid-mix zone
    if chroma_loss > 0.01:
        zone = 1.0 - abs(ratio - 0.5) * 2.0
        loss = min(chroma_loss, 1.0) * zone
        if loss > 0.01:
            bl, bh, bc = _rgb_to_oklch(*base)
            bc *= (1.0 - loss)
            base = _oklch_to_rgb(bl, bc, bh)

    # Warmth: OKLCH hue rotation (up to ±180°)
    if abs(warmth) > 0.01:
        bl, bh, bc = _rgb_to_oklch(*base)
        shift_rad = warmth * math.pi
        bh += shift_rad
        base = _oklch_to_rgb(bl, bc, bh)

    # Roughness hue shift: rotate OKLCH hue toward green-yellow
    if roughness_hue_shift > 0.01:
        bl, bh, bc = _rgb_to_oklch(*base)
        shift_rad = math.radians(roughness_hue_shift)
        bh += shift_rad
        base = _oklch_to_rgb(bl, bc, bh)

    return base


def mix_strip_material(a, b, steps=5, mode=MixMode.PERCEPTUAL, material=None):
    """Generate material-aware gradient strip.

    QUARANTINED — experimental, not used in production.
    Candidate for MIX STRIP material-aware preview.
    """
    if steps < 2:
        return [a]
    return [mix_material(a, b, i / (steps - 1), mode, material) for i in range(steps)]
