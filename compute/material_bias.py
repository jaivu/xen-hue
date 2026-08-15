"""Material Bias Layer — V3 Phase 1.

Compositional, removable module that modulates a pigment-mixed RGB color
based on six material properties. Replaces the old _apply_material_modulation()
with validated formulas (stopgate ΔE2000 pass).

Stateless. Pure functions only. No persistence. No UI. No settings.
Imports from compute/color_kernel.py exclusively.

Execution order:
  1. roughness → chroma retention
  2. metallic  → hue preservation
  3. sss       → warm transport
  4. ao        → value darkening  (light attenuation)
  5. shadow_chroma_compression → chroma scale  (identity at 1.0)
  6. highlight_expansion       → lightness lift (identity at 1.0)

Each effect is independently testable and removable.
"""

import math
from typing import Tuple

from .color_kernel import rgb_to_oklch, oklch_to_rgb, lerp, hue_lerp


# ══════════════════════════════════════════════════════════════════════════════
# Effect 1: roughness → chroma retention
# ══════════════════════════════════════════════════════════════════════════════

def _effect_roughness(L: float, C: float, h: float,
                      roughness: float) -> Tuple[float, float, float]:
    """Roughness modulates chroma retention.

    Rough surfaces scatter light, reducing perceived saturation.
    At roughness=0: identity (full chroma).
    At roughness=1: chroma pulled toward neutral (0.02 floor).

    Formula: retention = 1.0 - roughness² × 0.8
    """
    retention = 1.0 - roughness * roughness * 0.8
    C_mod = lerp(0.02, C, retention)
    return L, C_mod, h


# ══════════════════════════════════════════════════════════════════════════════
# Effect 2: metallic → hue preservation
# ══════════════════════════════════════════════════════════════════════════════

def _effect_metallic(L: float, C: float, h: float,
                     base_hue: float,
                     metallic: float) -> Tuple[float, float, float]:
    """Metallic surfaces preserve their base hue over mixed hue.

    High metallic: mixed color hue pulled toward the base (selected) color hue.
    Threshold at 0.15: below that, metallic effect is off.

    Formula: strength = clamp((metallic - 0.15) × 2, 0, 1)
    """
    strength = max(0.0, min(1.0, (metallic - 0.15) * 2.0))
    h_mod = hue_lerp(h, base_hue, strength)
    return L, C, h_mod


# ══════════════════════════════════════════════════════════════════════════════
# Effect 3: sss → warm transport
# ══════════════════════════════════════════════════════════════════════════════

# Fixed warmth characteristic of subsurface scattering (warm light transport)
_SSS_WARMTH = -0.2


def _effect_sss(L: float, C: float, h: float,
                sss: float) -> Tuple[float, float, float]:
    """Subsurface scattering rotates hue toward warm tones.

    Light travels through the material, filtering toward red/orange.
    Formula: shift = sss × warmth × π
    """
    shift = sss * _SSS_WARMTH * math.pi
    return L, C, h + shift


# ══════════════════════════════════════════════════════════════════════════════
# Effect 4: ao → value darkening (always last)
# ══════════════════════════════════════════════════════════════════════════════

def _effect_ao(L: float, C: float, h: float,
               ao: float) -> Tuple[float, float, float]:
    """Ambient occlusion attenuates lightness.

    AO=1: full light (identity). AO=0: 30% darker.
    Formula: darkening = lerp(1.0, ao, 0.3)
    """
    darkening = lerp(1.0, ao, 0.3)
    return L * darkening, C, h


# ══════════════════════════════════════════════════════════════════════════════
# Effect 5: shadow_chroma_compression → chroma scale
# ══════════════════════════════════════════════════════════════════════════════

def _effect_shadow_chroma(L: float, C: float, h: float,
                          shadow_chroma_compression: float) -> Tuple[float, float, float]:
    """Shadow chroma compression scales the mixed color's chroma.

    Identity at 1.0. Below 1.0 mutes (matte/deep-shadow materials), above
    1.0 saturates (translucent/saturated materials). Half-strength so the
    midtones of the mix are only gently affected.

    Formula: C_mod = C × lerp(1.0, compression, 0.5)
    """
    C_mod = C * lerp(1.0, shadow_chroma_compression, 0.5)
    return L, C_mod, h


# ══════════════════════════════════════════════════════════════════════════════
# Effect 6: highlight_expansion → lightness lift
# ══════════════════════════════════════════════════════════════════════════════

def _effect_highlight_expansion(L: float, C: float, h: float,
                                highlight_expansion: float) -> Tuple[float, float, float]:
    """Highlight expansion lifts the mixed color's lightness.

    Identity at 1.0. Above 1.0 brightens (glossy materials throw the value
    up toward the highlight), below 1.0 deepens (matte materials hold the
    value down). Gentle slope so it reads as gloss, not a whitewash.

    Formula: L_mod = clamp(L + (expansion - 1.0) × 0.06, 0, 1)
    """
    L_mod = max(0.0, min(1.0, L + (highlight_expansion - 1.0) * 0.06))
    return L_mod, C, h


# ══════════════════════════════════════════════════════════════════════════════
# Public API
# ══════════════════════════════════════════════════════════════════════════════

def apply_material_bias(
    mixed_rgb: Tuple[int, int, int],
    base_rgb: Tuple[int, int, int],
    roughness: float,
    metallic: float,
    sss: float,
    ao: float,
    shadow_chroma_compression: float = 1.0,
    highlight_expansion: float = 1.0,
) -> Tuple[int, int, int]:
    """Apply material bias to a pigment-mixed color.

    Args:
        mixed_rgb: Pigment mix result (R, G, B) as 0-255 ints.
        base_rgb: Artist's selected color (R, G, B) as 0-255 ints.
            Needed for metallic hue preservation.
        roughness: Surface roughness [0, 1]. Default 0.5.
        metallic: Metalness [0, 1]. Default 0.0.
        sss: Subsurface scattering [0, 1]. Default 0.0.
        ao: Ambient occlusion [0, 1]. Default 1.0.
        shadow_chroma_compression: Shadow chroma scale [0, 2]. Default 1.0 (identity).
        highlight_expansion: Highlight expansion [0, 2]. Default 1.0 (identity).

    Returns:
        (R, G, B) as 0-255 ints, gamut-clamped.
    """
    r = mixed_rgb[0] / 255.0
    g = mixed_rgb[1] / 255.0
    b = mixed_rgb[2] / 255.0

    L, h, C = rgb_to_oklch(r, g, b)

    _, base_h, _ = rgb_to_oklch(
        base_rgb[0] / 255.0,
        base_rgb[1] / 255.0,
        base_rgb[2] / 255.0,
    )

    # 1. roughness → chroma retention
    L, C, h = _effect_roughness(L, C, h, roughness)

    # 2. metallic → hue preservation
    L, C, h = _effect_metallic(L, C, h, base_h, metallic)

    # 3. sss → warm transport
    L, C, h = _effect_sss(L, C, h, sss)

    # 4. ao → value darkening
    L, C, h = _effect_ao(L, C, h, ao)

    # 5. shadow_chroma_compression → chroma scale
    L, C, h = _effect_shadow_chroma(L, C, h, shadow_chroma_compression)

    # 6. highlight_expansion → lightness lift
    L, C, h = _effect_highlight_expansion(L, C, h, highlight_expansion)

    r_out, g_out, b_out = oklch_to_rgb(L, C, h)
    return (
        max(0, min(255, int(r_out * 255))),
        max(0, min(255, int(g_out * 255))),
        max(0, min(255, int(b_out * 255))),
    )
