"""
Pure palette interpretation functions.
No classes. No state. No UI access.
Input → Output only.
"""

from typing import List, Tuple
import time as _time
from ..core.models import LocalColorSlot, ColorRole, PaletteDescription

from ..prof import P as _P

try:
    from ..lib_xen import to_hsv
except ImportError:
    import colorsys as _colorsys

    def to_hsv(rgb):
        return _colorsys.rgb_to_hsv(*rgb)

from ..core.utils import get_managed_color_comps


# ═════════════════════════════════════════════════════════════════════════════
# ROLE WEIGHTS
# ═════════════════════════════════════════════════════════════════════════════

_ROLE_WEIGHT = {
    ColorRole.PRIMARY: 0.30,
    ColorRole.SECONDARY: 0.15,
    ColorRole.ACCENT: 0.25,
    ColorRole.RIM: 0.10,
    ColorRole.BOUNCE: 0.05,
    ColorRole.SPECULAR: 0.03,
    ColorRole.SHADOW: 0.12,
    ColorRole.NEUTRAL: 0.08,
    ColorRole.CUSTOM: 0.10,
}


# ═════════════════════════════════════════════════════════════════════════════
# PUBLIC API
# ═════════════════════════════════════════════════════════════════════════════

def describe_palette(slots: List[LocalColorSlot]) -> PaletteDescription:
    """Describe palette behavior from local color slots."""
    _t0 = _time.perf_counter()
    if len(slots) < 2:
        return PaletteDescription(
            mood="Add colors to observe palette",
            observations=["Pin at least 2 local colors to begin"]
        )

    colors = _extract(slots)

    result = PaletteDescription(
        mood=describe_mood(colors),
        harmony=describe_harmony(colors),
        temperature=describe_temperature(colors),
        value_structure=describe_value(colors),
        focal_note=describe_focal(colors),
        observations=observe(colors),
    )
    _P.a("describe_palette", _t0)
    return result


# ═════════════════════════════════════════════════════════════════════════════
# EXTRACTION
# ═════════════════════════════════════════════════════════════════════════════

def _extract(slots: List[LocalColorSlot]) -> List[Tuple[ColorRole, float, float, float]]:
    """Extract (role, hue, sat, val) from slots."""
    colors = []
    for slot in slots:
        if slot.color is not None:
            r, g, b, a = get_managed_color_comps(slot.color)
        elif slot._raw_rgba is not None:
            r, g, b, _ = slot._raw_rgba
        else:
            r, g, b, _ = (0.5, 0.5, 0.5, 1.0)
        h, s, v = to_hsv((r, g, b))
        colors.append((slot.role, h, s, v))
    return colors


# ═════════════════════════════════════════════════════════════════════════════
# MOOD
# ═════════════════════════════════════════════════════════════════════════════

def describe_mood(colors: List[Tuple[ColorRole, float, float, float]]) -> str:
    """Describe mood from saturation + brightness."""
    avg_s = sum(c[2] for c in colors) / len(colors)
    avg_v = sum(c[3] for c in colors) / len(colors)

    parts = []

    if avg_s > 0.6:
        parts.append("vibrant")
    elif avg_s < 0.25:
        parts.append("muted")
    else:
        parts.append("balanced")

    if avg_v > 0.7:
        parts.append("luminous")
    elif avg_v < 0.35:
        parts.append("shadowy")
    else:
        parts.append("grounded")

    return " and ".join(parts)


# ═════════════════════════════════════════════════════════════════════════════
# HARMONY
# ═════════════════════════════════════════════════════════════════════════════

def describe_harmony(colors: List[Tuple[ColorRole, float, float, float]]) -> str:
    """Describe harmony from hue distribution."""
    hues = sorted(c[1] for c in colors)
    if len(hues) < 2:
        return "singular"

    max_gap = 0
    for i in range(len(hues)):
        gap = (hues[(i + 1) % len(hues)] - hues[i]) % 1.0
        max_gap = max(max_gap, gap)

    if max_gap > 0.4:
        return "complementary"
    elif max_gap > 0.25:
        return "triadic"
    elif max_gap > 0.12:
        return "analogous"
    elif len(hues) > 5:
        return "scattered"
    return "focused"


# ═════════════════════════════════════════════════════════════════════════════
# TEMPERATURE
# ═════════════════════════════════════════════════════════════════════════════

def describe_temperature(colors: List[Tuple[ColorRole, float, float, float]]) -> str:
    """Describe warm/cool balance."""
    warm = sum(1 for c in colors if _is_warm(c[1]))
    cool = sum(1 for c in colors if _is_cool(c[1]))
    total = len(colors)

    if warm > 0 and cool > 0:
        ratio = warm / total
        if 0.35 < ratio < 0.65:
            return "warm-cool balanced"
        return "warm-leaning" if ratio >= 0.65 else "cool-leaning"
    elif warm > 0:
        return "uniformly warm"
    elif cool > 0:
        return "uniformly cool"
    return "temperature-neutral"


def _is_warm(hue: float) -> bool:
    return hue < 0.17 or hue > 0.92


def _is_cool(hue: float) -> bool:
    return 0.5 < hue < 0.85


# ═════════════════════════════════════════════════════════════════════════════
# VALUE
# ═════════════════════════════════════════════════════════════════════════════

def describe_value(colors: List[Tuple[ColorRole, float, float, float]]) -> str:
    """Describe value structure."""
    vals = [c[3] for c in colors]
    spread = max(vals) - min(vals)

    if spread > 0.6:
        return "high-contrast"
    elif spread > 0.35:
        return "moderately structured"
    elif spread > 0.15:
        return "compressed"
    return "flat"


# ═════════════════════════════════════════════════════════════════════════════
# FOCAL
# ═════════════════════════════════════════════════════════════════════════════

def describe_focal(colors: List[Tuple[ColorRole, float, float, float]]) -> str:
    """Describe focal structure."""
    pulls = []
    for role, h, s, v in colors:
        base = s * 0.4 + v * 0.3
        weight = _ROLE_WEIGHT.get(role, 0.1)
        pulls.append(base + weight)

    sorted_pulls = sorted(pulls, reverse=True)

    if len(sorted_pulls) < 2:
        return "single color"

    if sorted_pulls[0] > 0.5 and sorted_pulls[1] < 0.35:
        return "clear single focal"
    if len([p for p in sorted_pulls if p > 0.4]) > 2:
        return "multiple competing focal points"
    if sorted_pulls[0] - sorted_pulls[1] < 0.15:
        return "distributed attention"
    return "primary focal with supporting accents"


# ═════════════════════════════════════════════════════════════════════════════
# OBSERVATIONS
# ═════════════════════════════════════════════════════════════════════════════

def observe(colors: List[Tuple[ColorRole, float, float, float]]) -> List[str]:
    """Generate artistic observations."""
    obs = []

    # Saturation spread
    sats = [c[2] for c in colors]
    sat_spread = max(sats) - min(sats)
    if sat_spread > 0.5:
        obs.append("Wide saturation range creates natural focal hierarchy")
    elif sat_spread < 0.15:
        obs.append("Uniform saturation gives graphic, poster-like quality")

    # Temperature contrast
    warm = sum(1 for c in colors if _is_warm(c[1]))
    cool = sum(1 for c in colors if _is_cool(c[1]))
    if warm > 0 and cool > 0:
        obs.append("Warm/cool contrast adds atmospheric depth")

    # Accent behavior
    high_sat = [c for c in colors if c[2] > 0.65]
    if len(high_sat) == 1:
        obs.append("Single saturated accent creates clear focal point")
    elif len(high_sat) > 2:
        obs.append("Multiple saturated colors compete for attention")

    # Value range
    vals = [c[3] for c in colors]
    val_spread = max(vals) - min(vals)
    if val_spread < 0.2:
        obs.append("Compressed value range feels atmospheric and unified")
    elif val_spread > 0.6:
        obs.append("Strong value separation anchors the composition")

    # Harmony-specific
    hues = sorted(c[1] for c in colors)
    max_gap = max((hues[(i + 1) % len(hues)] - hues[i]) % 1.0 for i in range(len(hues)))
    if max_gap > 0.4:
        obs.append("Complementary contrast creates visual excitement")
    elif max_gap < 0.1 and len(hues) > 3:
        obs.append("Close hue clustering creates cohesive, harmonious mood")

    return obs[:5]
