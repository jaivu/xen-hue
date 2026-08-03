"""
Value-preserving colorize module.

Grayscale-first workflow: artist lays out local values in grayscale
(0-10 dark to light), then applies color. The painted color keeps the
grayscale's perceptual value (HSLuv V) while taking hue/saturation from
the picked chip — so tonal structure survives colorization.

Pure functions; no Krita widget dependency (importable in standalone tests).
"""

import struct

try:
    from ..lib_xen import to_hsluv as _to_hsluv, match_value as _match_value, value_shift_uv as _value_shift_uv
except ImportError:
    _to_hsluv = None
    _match_value = None
    _value_shift_uv = None

_EMPTY_THRESHOLD = 3


def _apply_contrast(v, amount):
    """Amplify tonal separation with a monotonic S-curve.

    Interpolates v toward smoothstep(v) (an S-curve anchored at 0 and 1).
    Shadows get slightly darker, highlights slightly lighter, midtones steepen —
    adjacent grayscale steps become more distinct without crushing blacks/whites.
    amount 0.0-1.0: 0 = identity, 1.0 = strongest contrast.
    """
    if amount <= 0:
        return v
    amount = min(1.0, amount)
    v = max(0.0, min(1.0, v))
    ss = v * v * (3.0 - 2.0 * v)
    return max(0.0, min(1.0, v + (ss - v) * amount * 2.0))


def get_pixel_value(rgb):
    """Return HSLuv V (0.0-1.0) of an RGB tuple (0-255). None-safe."""
    if rgb is None:
        return None
    try:
        r, g, b = rgb
        if _to_hsluv is not None:
            return _to_hsluv((r / 255.0, g / 255.0, b / 255.0))[2]
    except Exception:
        pass
    try:
        r, g, b = rgb
        return max(r, g, b) / 255.0
    except Exception:
        return None


def colorize(chip_rgb, gray_pixel_rgb, contrast=0.0):
    """Apply gray's value onto chip's hue/sat (both 0-255 tuples).

    Uses lib_xen match_value (stable=gray, variable=chip): result keeps
    gray's HSLuv V, swaps in chip's H/S. Falls back to value scaling if
    the Rust lib is unavailable.

    contrast 0.0-1.0: when > 0, the gray's tonal value is passed through
    _apply_contrast first, amplifying separation between adjacent values.
    """
    if chip_rgb is None:
        return None
    if gray_pixel_rgb is None:
        return chip_rgb
    if contrast > 0:
        gray_v = get_pixel_value(gray_pixel_rgb)
        if gray_v is not None:
            curved = _apply_contrast(gray_v, contrast)
            return colorize_to_value(chip_rgb, curved)
    try:
        if _match_value is not None:
            stable = (gray_pixel_rgb[0] / 255.0, gray_pixel_rgb[1] / 255.0, gray_pixel_rgb[2] / 255.0)
            variable = (chip_rgb[0] / 255.0, chip_rgb[1] / 255.0, chip_rgb[2] / 255.0)
            res = _match_value(stable, variable)
            return (
                max(0, min(255, int(res[0] * 255 + 0.5))),
                max(0, min(255, int(res[1] * 255 + 0.5))),
                max(0, min(255, int(res[2] * 255 + 0.5))),
            )
    except Exception:
        pass
    gray_v = get_pixel_value(gray_pixel_rgb)
    if gray_v is None:
        return chip_rgb
    try:
        r, g, b = chip_rgb
        cur_v = max(r, g, b) / 255.0
        if cur_v <= 0.0:
            return chip_rgb
        k = gray_v / cur_v
        return (
            max(0, min(255, int(r * k + 0.5))),
            max(0, min(255, int(g * k + 0.5))),
            max(0, min(255, int(b * k + 0.5))),
        )
    except Exception:
        return chip_rgb


def colorize_to_value(chip_rgb, target_v):
    """Apply an explicit target value (0.0-1.0) onto chip's hue/sat.

    Sets the chip's HSLuv V directly via value_shift_uv so the resulting
    value matches the target exactly. Used as a fallback helper when the
    canvas pixel isn't readable.
    """
    if chip_rgb is None:
        return None
    try:
        target_v = max(0.0, min(1.0, target_v))
        if _value_shift_uv is not None:
            res = _value_shift_uv(
                (chip_rgb[0] / 255.0, chip_rgb[1] / 255.0, chip_rgb[2] / 255.0),
                target_v,
            )
            return (
                max(0, min(255, int(res[0] * 255 + 0.5))),
                max(0, min(255, int(res[1] * 255 + 0.5))),
                max(0, min(255, int(res[2] * 255 + 0.5))),
            )
        if _match_value is not None:
            stable = (target_v, target_v, target_v)
            variable = (chip_rgb[0] / 255.0, chip_rgb[1] / 255.0, chip_rgb[2] / 255.0)
            res = _match_value(stable, variable)
            return (
                max(0, min(255, int(res[0] * 255 + 0.5))),
                max(0, min(255, int(res[1] * 255 + 0.5))),
                max(0, min(255, int(res[2] * 255 + 0.5))),
            )
    except Exception:
        pass
    try:
        r, g, b = chip_rgb
        cur_v = max(r, g, b) / 255.0
        if cur_v <= 0.0:
            return chip_rgb
        k = target_v / cur_v
        return (
            max(0, min(255, int(r * k + 0.5))),
            max(0, min(255, int(g * k + 0.5))),
            max(0, min(255, int(b * k + 0.5))),
        )
    except Exception:
        return chip_rgb


def read_canvas_pixel(document, x, y):
    """Read composited RGB (0-255) at canvas (x,y). Projection-first with
    activeNode fallback, matching the auto_mix read pattern."""
    try:
        x = max(0, min(x, document.width() - 1))
        y = max(0, min(y, document.height() - 1))
        data = None
        try:
            proj = document.projection()
            if proj is not None:
                data = proj.pixelData(x, y, 1, 1)
        except Exception:
            pass
        if data is None or len(data) < 4:
            try:
                node = document.activeNode()
                if node is not None:
                    data = node.pixelData(x, y, 1, 1)
            except Exception:
                pass
        if data is None or len(data) < 4:
            return None
        b_val, g_val, r_val, a_val = struct.unpack("BBBB", data[:4])
        if a_val < _EMPTY_THRESHOLD:
            return None
        return (r_val, g_val, b_val)
    except Exception:
        return None


def get_layer_below(node):
    """Return the node directly below `node` in its parent, or None.

    The Krita scripting API has no previousSibling(); sibling order must be
    read via parentNode().childNodes(), where index 0 is the bottom-most
    layer (higher index = higher in the stack).
    """
    try:
        parent = node.parentNode()
        if parent is None:
            return None
        siblings = parent.childNodes()
        idx = siblings.index(node)
        if idx <= 0:
            return None
        return siblings[idx - 1]
    except Exception:
        return None


def read_canvas_pixel_below(document, x, y):
    """Read RGB (0-255) at canvas (x,y) from the node directly below the
    active node. Non-destructive value colorize: paint on a layer above the
    grayscale and source the value from the layer below, so the composite
    projection (which may already contain colorized dabs) is not used.
    Falls back to the composite read when no sibling layer exists below.
    """
    try:
        x = max(0, min(x, document.width() - 1))
        y = max(0, min(y, document.height() - 1))
        node = document.activeNode()
        if node is not None:
            below = get_layer_below(node)
            if below is not None:
                data = below.pixelData(x, y, 1, 1)
                if data is not None and len(data) >= 4:
                    b_val, g_val, r_val, a_val = struct.unpack("BBBB", data[:4])
                    if a_val >= _EMPTY_THRESHOLD:
                        return (r_val, g_val, b_val)
    except Exception:
        pass
    return read_canvas_pixel(document, x, y)
