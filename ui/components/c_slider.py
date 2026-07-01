"""OKLCH chroma slider with bounded gamut visualization.

Extends _BoundedSliderBase: gray inactive regions beyond max chroma,
OKLCH gradient in valid region, boundary markers, animated transitions.
"""

import math

try:
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QColor
except ImportError:
    from PyQt5.QtCore import Qt
    from PyQt5.QtGui import QColor

from ._bounded_slider import _BoundedSliderBase
from ...compute.color_kernel import oklch_to_rgb_clipped, gamut_max_chroma

try:
    import numpy as _np
    _HAS_NUMPY = True
except ImportError:
    _HAS_NUMPY = False


class CSliderWidget(_BoundedSliderBase):
    """OKLCH chroma slider with gamut-aware bounded visualization.

    Shows gray regions beyond max chroma for current L and H.
    Handle is clamped to [0, c_max].

    Signals:
        valueChanged(float) -- C in [0, c_max]
        dragStarted()       -- mouse press
        dragEnded()         -- mouse release
    """

    def __init__(self, parent=None, initial_C=0.15, c_max=0.37):
        super().__init__(parent)
        self._L = 0.65
        self._C = initial_C
        self._H = 0.0
        self._c_max = c_max
        self._valid_lo = 0.0
        self._valid_hi = c_max
        self._anim_lo = 0.0
        self._anim_hi = c_max
        self._anim_lo_raw = 0.0
        self._anim_hi_raw = c_max
        self._update_boundaries()

    # ── Abstract interface ──────────────────────────────────────────────

    def _label(self):
        return "C"

    def _value_str(self):
        return f"{self._C:.2f}"

    def _get_value(self):
        return self._C

    def _set_value(self, v):
        self._C = v

    def _get_cmax(self):
        return self._c_max

    def _compute_valid_range(self):
        """Max chroma at current L and H."""
        c_max = gamut_max_chroma(self._L, self._H)
        c_max = min(c_max, self._c_max)
        return (0.0, c_max)

    def _value_to_pos(self, val, tx, tw):
        cmax = max(self._c_max, 1e-6)
        return tx + (val / cmax) * tw

    def _pos_to_value(self, px, tx, tw):
        cmax = max(self._c_max, 1e-6)
        return (px - tx) / tw * cmax

    def _build_gradient_stops(self, w):
        """Build OKLCH gradient stops for C: 0→c_max at fixed L, H."""
        L, H = self._L, self._H
        cmax = self._c_max
        n = self._GRAD_STOPS
        if _HAS_NUMPY:
            return self._build_gradient_numpy(w, L, H, cmax, n)
        return self._build_gradient_scalar(w, L, H, cmax, n)

    def _build_gradient_numpy(self, w, L, H, cmax, n):
        Cs = _np.linspace(0.0, cmax, n + 1, dtype=_np.float64)
        cos_h = math.cos(H)
        sin_h = math.sin(H)
        a = Cs * cos_h
        b = Cs * sin_h

        l_ = L + 0.3963377774 * a + 0.2158037573 * b
        m_ = L - 0.1055613458 * a - 0.0638541728 * b
        s_ = L - 0.0894841775 * a - 1.2914855480 * b
        l = l_ * l_ * l_
        m = m_ * m_ * m_
        s = s_ * s_ * s_
        r_lin = 4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s
        g_lin = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s
        b_lin = -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s
        r_lin = _np.clip(r_lin, 0.0, 1.0)
        g_lin = _np.clip(g_lin, 0.0, 1.0)
        b_lin = _np.clip(b_lin, 0.0, 1.0)
        rsrgb = _np.where(r_lin >= 0.0031308,
                          1.055 * _np.power(r_lin, 1.0 / 2.4) - 0.055,
                          12.92 * r_lin)
        gsrgb = _np.where(g_lin >= 0.0031308,
                          1.055 * _np.power(g_lin, 1.0 / 2.4) - 0.055,
                          12.92 * g_lin)
        bsrgb = _np.where(b_lin >= 0.0031308,
                          1.055 * _np.power(b_lin, 1.0 / 2.4) - 0.055,
                          12.92 * b_lin)
        ri = _np.clip(rsrgb * 255, 0, 255).astype(_np.uint8)
        gi = _np.clip(gsrgb * 255, 0, 255).astype(_np.uint8)
        bi = _np.clip(bsrgb * 255, 0, 255).astype(_np.uint8)

        stops = []
        step = 1.0 / n
        for i in range(n + 1):
            stops.append((i * step, QColor(int(ri[i]), int(gi[i]), int(bi[i]))))
        return stops

    def _build_gradient_scalar(self, w, L, H, cmax, n):
        stops = []
        for i in range(n + 1):
            t = i / n
            C = t * cmax
            r, g, b = oklch_to_rgb_clipped(L, C, H)
            stops.append((t, QColor.fromRgbF(r, g, b)))
        return stops

    # ── Public API ──────────────────────────────────────────────────────

    def set_color(self, L, C, H):
        changed_l = abs(L - self._L) > 1e-6
        changed_h = abs(H - self._H) > 1e-6
        self._L = L
        self._C = C
        self._H = H
        if changed_l or changed_h:
            self._gradient_key = None
            self._update_boundaries()
        self.update()

    def set_value(self, C):
        self._C = C
        self.update()

    def set_c_max(self, c_max):
        if abs(c_max - self._c_max) > 1e-6:
            self._c_max = c_max
            self._gradient_key = None
            self._C = min(self._C, self._c_max)
            self._update_boundaries()
            self.update()
