"""Material suggestion for local color slots.

Given an sRGB (r, g, b) the module infers the most plausible MATERIAL_LIBRARY
material (by hue / saturation / value) so the artist can one-click bind a
starting material to a pinned color. Pure heuristic — the suggestion is a
starting point, never a rule.

Top level is stdlib-only (no Krita, no package imports) so the module can be
loaded standalone by the audit harness. MATERIAL_LIBRARY is fetched lazily
inside the functions.
"""


def _library():
    try:
        from ..core.models import MATERIAL_LIBRARY
        return MATERIAL_LIBRARY
    except ImportError:
        # Standalone harness: caller injects sys.modules["core.models"].
        import sys
        mod = sys.modules.get("core.models")
        if mod is not None:
            return mod.MATERIAL_LIBRARY
        raise


def _clamp(v):
    return max(0.0, min(1.0, v))


def _rgb_to_hsv(r, g, b):
    """Standard RGB→HSV. Returns (hue 0-360, sat 0-1, val 0-1)."""
    r, g, b = _clamp(r), _clamp(g), _clamp(b)
    mx, mn = max(r, g, b), min(r, g, b)
    d = mx - mn
    if d == 0.0:
        h = 0.0
    elif mx == r:
        h = ((g - b) / d) % 6.0
    elif mx == g:
        h = (b - r) / d + 2.0
    else:
        h = (r - g) / d + 4.0
    h *= 60.0
    if h < 0.0:
        h += 360.0
    s = 0.0 if mx == 0.0 else d / mx
    return h, s, mx


def _suggest_key(h, s, v):
    # Achromatic → neutral materials graded by lightness.
    if s < 0.15:
        if v > 0.85:
            return "snow"
        if v > 0.62:
            return "silver"
        if v > 0.38:
            return "concrete"
        if v > 0.20:
            return "rock"
        return "ebony"
    if v < 0.14:
        return "ebony"

    # Skin tones: warm hue, low-moderate sat, mid-high value.
    if 12 <= h <= 45 and 0.14 <= s <= 0.55 and v >= 0.30:
        if v > 0.65:
            return "skin_light"
        if v > 0.45:
            return "skin_medium"
        return "skin_dark"

    # Warm sector: vivid → metals/earth, muted → wood/leather.
    if 12 <= h <= 60:
        if s >= 0.60:
            if v > 0.72:
                return "gold"
            if v > 0.45:
                return "copper"
            return "rust"
        if v > 0.60:
            return "leather"
        if v > 0.35:
            return "walnut"
        return "mahogany"

    # Red / magenta-pink.
    if (h >= 340 or h < 12) and s > 0.4:
        if v > 0.70:
            return "satin"
        return "velvet"

    # Greens.
    if 60 <= h <= 170:
        if s >= 0.30:
            if v > 0.55:
                return "leaf"
            return "moss"
        if v > 0.55:
            return "satin"
        return "denim"

    # Cyans / blues.
    if 170 <= h <= 260:
        if s >= 0.45:
            if v > 0.75:
                return "ice"
            return "water"
        if s >= 0.22:
            if v > 0.50:
                return "satin"
            return "denim"
        return "granite"

    # Purples / magentas.
    if 260 <= h <= 340:
        if v > 0.70 and s > 0.35:
            return "glass"
        if s > 0.25:
            return "velvet"
        return "petal"

    return "plastic"


def suggest_material_for_rgb(r, g, b):
    """Return (key, name, category) for the best-guess material."""
    h, s, v = _rgb_to_hsv(r, g, b)
    key = _suggest_key(h, s, v)
    for cat, materials in _library().items():
        for k, name, _profile in materials:
            if k == key:
                return key, name, cat
    return key, key, ""


def suggest_material_for_rgba(rgba):
    """Like suggest_material_for_rgb but accepts a 4-tuple."""
    r, g, b = rgba[0], rgba[1], rgba[2]
    return suggest_material_for_rgb(r, g, b)
