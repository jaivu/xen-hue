"""OKLCH lightness slider with bounded gamut visualization.

Extends _BoundedSliderBase: gray inactive regions where C is out-of-gamut,
OKLCH gradient in valid region, boundary markers, animated transitions.
"""

import math

try:
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QColor
except ImportError:
    from PyQt5.QtCore import Qt
    from PyQt5.QtGui import QColor

from . import _bounded_slider as _base
from ._bounded_slider import _BoundedSliderBase
from ...compute.color_kernel import oklch_to_rgb_clipped, gamut_max_chroma

try:
    import numpy as _np
    _HAS_NUMPY = True
except ImportError:
    _HAS_NUMPY = False

# Sentinel: no valid range found
_INVALID_RANGE = (0.0, 1.0)


class LSliderWidget(_BoundedSliderBase):
    """OKLCH lightness slider with gamut-aware bounded visualization.

    Shows gray regions where the current C is out-of-gamut for given L.
    Handle is clamped to the valid lightness range.

    Signals:
        valueChanged(float) -- L in [0, 1]
        dragStarted()       -- mouse press
        dragEnded()         -- mouse release
    """

    def __init__(self, parent=None, initial_L=0.65):
        super().__init__(parent)
        self._L = initial_L
        self._C = 0.0
        self._H = 0.0
        self._valid_lo = 0.0
        self._valid_hi = 1.0
        self._anim_lo = 0.0
        self._anim_hi = 1.0
        self._anim_lo_raw = 0.0
        self._anim_hi_raw = 1.0
        self._update_boundaries()

    # ── Abstract interface ──────────────────────────────────────────────

    def _label(self):
        return "L"

    def _value_str(self):
        return f"{self._L:.2f}"

    def _get_value(self):
        return self._L

    def _set_value(self, v):
        self._L = v

    def _get_cmax(self):
        return 0.37

    def _compute_valid_range(self):
        """Find L range where current C is in-gamut at current H."""
        C, H = self._C, self._H
        if C < 1e-6:
            return (0.0, 1.0)

        # LRU cache for gamut_max_chroma results
        _gcache = getattr(_compute_valid_range, '_gcache', None)
        if _gcache is None:
            _compute_valid_range._gcache = {}
            _gcache = _compute_valid_range._gcache

        def _cached_gamut_max_chroma(L, H):
            key = (round(L, 4), round(H, 4))
            if key in _gcache:
                return _gcache[key]
            val = gamut_max_chroma(L, H)
            if len(_gcache) > 100:
                _gcache.clear()
            _gcache[key] = val
            return val

        lo, hi = 0.0, 1.0
        n_samples = 40
        step = 1.0 / n_samples

        # Find lower bound: first L where C becomes valid
        found_lo = False
        for i in range(n_samples + 1):
            L_test = i * step
            c_max = _cached_gamut_max_chroma(L_test, H)
            if c_max >= C - 1e-6:
                lo = L_test
                found_lo = True
                break

        # Binary search refinement for lower bound
        if found_lo and lo > 0.0:
            a, b = max(0.0, lo - step), lo
            for _ in range(20):
                mid = (a + b) * 0.5
                if _cached_gamut_max_chroma(mid, H) >= C - 1e-6:
                    b = mid
                else:
                    a = mid
            lo = b

        # Find upper bound: last L where C is valid
        found_hi = False
        for i in range(n_samples, -1, -1):
            L_test = i * step
            c_max = _cached_gamut_max_chroma(L_test, H)
            if c_max >= C - 1e-6:
                hi = L_test
                found_hi = True
                break

        # Binary search refinement for upper bound
        if found_hi and hi < 1.0:
            a, b = hi, min(1.0, hi + step)
            for _ in range(20):
                mid = (a + b) * 0.5
                if _cached_gamut_max_chroma(mid, H) >= C - 1e-6:
                    a = mid
                else:
                    b = mid
            hi = a

        if not found_lo and not found_hi:
            return _INVALID_RANGE

        return (lo, hi)

    def _value_to_pos(self, val, tx, tw):
        return tx + val * tw

    def _pos_to_value(self, px, tx, tw):
        return (px - tx) / tw

    def _build_gradient_stops(self, w):
        """Build OKLCH gradient stops for L: 0→1 at fixed C, H."""
        C, H = self._C, self._H
        n = self._GRAD_STOPS
        if _HAS_NUMPY:
            return self._build_gradient_numpy(w, C, H, n)
        return self._build_gradient_scalar(w, C, H, n)

    def _build_gradient_numpy(self, w, C, H, n):
        Ls = _np.linspace(0.0, 1.0, n + 1, dtype=_np.float64)
        cos_h = math.cos(H)
        sin_h = math.sin(H)
        a = C * cos_h
        b = C * sin_h

        l_ = Ls + 0.3963377774 * a + 0.2158037573 * b
        m_ = Ls - 0.1055613458 * a - 0.0638541728 * b
        s_ = Ls - 0.0894841775 * a - 1.2914855480 * b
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

    def _build_gradient_scalar(self, w, C, H, n):
        stops = []
        for i in range(n + 1):
            t = i / n
            r, g, b = oklch_to_rgb_clipped(t, C, H)
            stops.append((t, QColor.fromRgbF(r, g, b)))
        return stops

    # ── Public API ──────────────────────────────────────────────────────

    def set_color(self, L, C, H):
        changed_c = abs(C - self._C) > 1e-6
        changed_h = abs(H - self._H) > 1e-6
        self._L = L
        self._C = C
        self._H = H
        if changed_c or changed_h:
            self._gradient_key = None
            self._update_boundaries()
        self.update()

    def set_value(self, L):
        self._L = L
        self.update()
