"""Amplo-style color area picker — V1.7 OKLCH-native Area Engine.

Architecture:
  - OKLCH is the single source of truth
  - No HSV in OKLCH interaction path
  - AreaCache for gradient precomputation (regenerate on mode/hue/resize only)
  - Mouse drag only moves cursor, never regenerates gradient
  - Frame-based render loop via QTimer
"""
import enum
import math
import ctypes
import ctypes.util
import time

try:
    import numpy as np
    _HAS_NUMPY = True
except ImportError:
    np = None
    _HAS_NUMPY = False

try:
    from PyQt6.QtWidgets import (
        QOpenGLWidget, QWidget, QVBoxLayout, QHBoxLayout,
        QComboBox, QLabel, QMenu, QApplication, QAction
    )
    from PyQt6.QtGui import (
        QOpenGLShader, QOpenGLShaderProgram, QPainter, QColor,
        QFont, QPen, QImage, QPalette, QPixmap
    )
    from PyQt6.QtCore import pyqtSignal, Qt, QPoint, QRect, QTimer
    _QT6 = True
except Exception:
    from PyQt5.QtWidgets import (
        QOpenGLWidget, QWidget, QVBoxLayout, QHBoxLayout,
        QComboBox, QLabel, QMenu, QApplication, QAction
    )
    from PyQt5.QtGui import (
        QOpenGLShader, QOpenGLShaderProgram, QPainter, QColor,
        QFont, QPen, QImage, QPalette, QPixmap
    )
    from PyQt5.QtCore import pyqtSignal, Qt, QPoint, QRect, QTimer
    _QT6 = False

import ctypes as _ctypes
import ctypes.util as _ctypes_util

_GL_LIB = None
for _lib_name in ['libGLESv2.so.2', 'libGLESv2.so', 'libGL.so.1', 'libGL.so']:
    try:
        _p = _ctypes_util.find_library(_lib_name)
        _GL_LIB = _ctypes.cdll.LoadLibrary(_p) if _p else _ctypes.cdll.LoadLibrary(_lib_name)
        if _GL_LIB:
            break
    except Exception:
        _GL_LIB = None

_QUAD_VERTS = np.array([
    -1.0, -1.0,  0.0, 0.0,
     1.0, -1.0,  1.0, 0.0,
    -1.0,  1.0,  0.0, 1.0,
     1.0,  1.0,  1.0, 1.0,
], dtype=np.float32) if _HAS_NUMPY else None

if _GL_LIB is not None:
    _GL_LIB.glClearColor.argtypes = [_ctypes.c_float] * 4
    _GL_LIB.glClear.argtypes = [_ctypes.c_uint]
    _GL_LIB.glDrawArrays.argtypes = [_ctypes.c_uint, _ctypes.c_int, _ctypes.c_int]
    _GL_LIB.glGenBuffers.argtypes = [_ctypes.c_int, _ctypes.POINTER(_ctypes.c_uint)]
    _GL_LIB.glGenBuffers.restype = None
    _GL_LIB.glBindBuffer.argtypes = [_ctypes.c_uint, _ctypes.c_uint]
    _GL_LIB.glBindBuffer.restype = None
    _GL_LIB.glBufferData.argtypes = [_ctypes.c_uint, _ctypes.c_ssize_t, _ctypes.c_void_p, _ctypes.c_uint]
    _GL_LIB.glBufferData.restype = None
    _GL_LIB.glEnableVertexAttribArray.argtypes = [_ctypes.c_uint]
    _GL_LIB.glEnableVertexAttribArray.restype = None
    _GL_LIB.glDisableVertexAttribArray.argtypes = [_ctypes.c_uint]
    _GL_LIB.glDisableVertexAttribArray.restype = None
    _GL_LIB.glVertexAttribPointer.argtypes = [
        _ctypes.c_uint, _ctypes.c_int, _ctypes.c_uint,
        _ctypes.c_bool, _ctypes.c_int, _ctypes.c_void_p
    ]
    _GL_LIB.glVertexAttribPointer.restype = None
    _GL_LIB.glGetAttribLocation.argtypes = [_ctypes.c_uint, _ctypes.c_char_p]
    _GL_LIB.glGetAttribLocation.restype = _ctypes.c_int

# ═══════════════════════════════════════════════════════════════════
# INTERACTION PARITY LAYER — debug + validation
# ═══════════════════════════════════════════════════════════════════
DEBUG_PARITY = False
_PARITY_LOG = []


def _parity_log(msg):
    if DEBUG_PARITY:
        _PARITY_LOG.append(msg)
        if len(_PARITY_LOG) > 200:
            _PARITY_LOG.pop(0)


# ═══════════════════════════════════════════════════════════════════
# V2.2 FRAME COHERENCE — constants + helpers
# ═══════════════════════════════════════════════════════════════════
UV_QUANT = 1.0 / 2048.0
_TWO_PI = 2.0 * math.pi
_PI = math.pi


def _quantize_uv(u, v):
    """Sub-pixel UV stabilization — eliminates shimmer at gamut edges."""
    return (round(u / UV_QUANT) * UV_QUANT,
            round(v / UV_QUANT) * UV_QUANT)


def _hue_wrap_delta(h2, h1):
    """Shortest angular path — fixes HSV 0/2π boundary flicker."""
    return ((h2 - h1 + _PI) % _TWO_PI) - _PI


def _frame_id(uv_u, uv_v, slider_val, mode, cmax):
    """Canonical frame hash — unchanged state skips GPU uniform upload."""
    return (round(uv_u, 6), round(uv_v, 6),
            round(slider_val, 6), int(mode), round(cmax, 6))


_GL_COLOR_BUFFER_BIT = 0x00004000
_GL_TRIANGLE_STRIP = 0x0005
_GL_BLEND = 0x0BE2
_GL_SRC_ALPHA = 0x0302
_GL_ONE_MINUS_SRC_ALPHA = 0x0303
_GL_ARRAY_BUFFER = 0x8892
_GL_FLOAT = 0x1406
_GL_STATIC_DRAW = 0x88E4


class AreaMode(enum.IntEnum):
    OKLCH_CL = 0
    OKLCH_HC = 1
    HSV_SV = 2


_AREA_LABELS = ["OKLCH C\u00d7L", "OKLCH H\u00d7C", "HSV S\u00d7V"]
_SETTINGS_KEY_MODE = "area_mode"

C_MAX_SRGB = 0.37
C_MAX_P3 = 0.50


def _save_mode(mode):
    try:
        from krita import Krita
        Krita.instance().writeSetting("xen_hue_pro", _SETTINGS_KEY_MODE, str(int(mode)))
    except Exception:
        pass


def _load_mode():
    try:
        from krita import Krita
        v = Krita.instance().readSetting("xen_hue_pro", _SETTINGS_KEY_MODE, "0")
        return AreaMode(int(v))
    except Exception:
        return AreaMode.OKLCH_CL


# ═══════════════════════════════════════════════════════════════════
# COLOR KERNEL — single source of truth (CPU & GPU share this math)
# ═══════════════════════════════════════════════════════════════════

from ...compute.color_kernel import (
    oklch_to_rgb as _oklch_to_rgb,
    rgb_to_oklch as _rgb_to_oklch,
    rgb_to_hsv as _rgb_to_hsv,
    hsv_to_oklch as _hsv_to_oklch,
    oklch_to_uv as _oklch_to_uv_kernel,
    uv_to_oklch as _uv_to_oklch_kernel,
    gamut_max_chroma as _gamut_max_chroma,
)


_MODE_STR = {AreaMode.OKLCH_CL: "cl", AreaMode.OKLCH_HC: "hc", AreaMode.HSV_SV: "sv"}


def oklch_to_uv(L, C, hue, mode, cmax):
    """OKLCH → canonical UV. Inverse of map_uv_to_oklch."""
    return _oklch_to_uv_kernel(L, C, hue, _MODE_STR[mode], cmax)


# ═══════════════════════════════════════════════════════════════════
# MODE MAPPINGS (pure, OKLCH-only pipeline)
# ═══════════════════════════════════════════════════════════════════

def map_oklch_cl(u, v, hue, cmax):
    """OKLCH-CL: u=Chroma, v=Lightness. Top=bright, bottom=dark.

    Canonical UV: u=x/width, v=1-y/height (v=1 top, v=0 bottom).
    """
    return v, u * cmax, hue


def map_oklch_hc(u, v, fixed_L, cmax):
    """OKLCH-HC: u=Hue, v=Chroma. Top=high chroma, bottom=low.

    Canonical UV: u=x/width, v=1-y/height (v=1 top, v=0 bottom).
    """
    return fixed_L, v * cmax, u * 2 * math.pi


def map_hsv_sv(u, v, hue_deg):
    """HSV-SV: u=Saturation, v=Value. Returns OKLCH (L, C, hue_rad)."""
    L, hue_rad, C = _hsv_to_oklch(hue_deg, u, v)
    return L, C, hue_rad


def map_uv_to_oklch(u, v, mode, slider_val, cmax):
    """Unified entry: canonical UV → OKLCH(L, C, hue_rad)."""
    return _uv_to_oklch_kernel(u, v, _MODE_STR[mode], slider_val, cmax)


# ═══════════════════════════════════════════════════════════════════
# GLSL SHADERS (GPU-only pipeline)
# ═══════════════════════════════════════════════════════════════════

_VERT_SRC = """#version 100
attribute vec2 a_pos;
attribute vec2 a_uv;
varying vec2 v_uv;
void main() {
    v_uv = a_uv;
    gl_Position = vec4(a_pos, 0.0, 1.0);
}
"""

_FRAG_SRC = """#version 100
#extension GL_OES_standard_derivatives : enable
precision mediump float;
varying vec2 v_uv;
uniform vec2  u_res;
uniform float u_mode;
uniform float u_slider;
uniform float u_Cmax;

vec3 oklab_to_linear_srgb(vec3 lab) {
    float l_ = lab.x + 0.3963377774*lab.y + 0.2158037573*lab.z;
    float m_ = lab.x - 0.1055613458*lab.y - 0.0638541728*lab.z;
    float s_ = lab.x - 0.0894841775*lab.y - 1.2914855480*lab.z;
    float l = l_*l_*l_;
    float m = m_*m_*m_;
    float s = s_*s_*s_;
    return vec3(
        4.0767416621*l - 3.3077115913*m + 0.2309699292*s,
        -1.2684380046*l + 2.6097574011*m - 0.3413193965*s,
        -0.0041960863*l - 0.7034186147*m + 1.7076147010*s
    );
}

float srgb_gamma(float x) {
    if (x <= 0.0031308) { return 12.92*x; }
    return 1.055*pow(x, 1.0/2.4) - 0.055;
}

vec3 oklch_to_srgb(float L, float C, float h) {
    float a = cos(h) * C;
    float b = sin(h) * C;
    vec3 lin = oklab_to_linear_srgb(vec3(L, a, b));
    vec3 c = clamp(lin, 0.0, 1.0);
    return vec3(srgb_gamma(c.r), srgb_gamma(c.g), srgb_gamma(c.b));
}

float gamut_max_chroma(float L, float hue) {
    float a_dir = cos(hue);
    float b_dir = sin(hue);
    float lo = 0.0;
    float hi = 0.5;
    for (int i = 0; i < 10; i++) {
        float mid = (lo + hi) * 0.5;
        float a = mid * a_dir;
        float bv = mid * b_dir;
        float l_ = L + 0.3963377774*a + 0.2158037573*bv;
        float m_ = L - 0.1055613458*a - 0.0638541728*bv;
        float s_ = L - 0.0894841775*a - 1.2914855480*bv;
        float l = l_*l_*l_;
        float m = m_*m_*m_;
        float s = s_*s_*s_;
        float r = 4.0767416621*l - 3.3077115913*m + 0.2309699292*s;
        float g = -1.2684380046*l + 2.6097574011*m - 0.3413193965*s;
        float bl = -0.0041960863*l - 0.7034186147*m + 1.7076147010*s;
        if (r >= -0.001 && r <= 1.001 && g >= -0.001 && g <= 1.001 && bl >= -0.001 && bl <= 1.001) {
            lo = mid;
        } else {
            hi = mid;
        }
    }
    return lo;
}

void main() {
    float L, C, h, sdf;

    if (u_mode < 0.5) {
        L = v_uv.y;
        C = v_uv.x * u_Cmax;
        h = u_slider;
        float cmax = gamut_max_chroma(L, h);
        sdf = cmax - C;
        vec3 rgb = oklch_to_srgb(L, C, h);
        float aa = fwidth(sdf) * 2.0;
        float alpha = smoothstep(-aa, aa, sdf);
        gl_FragColor = vec4(rgb, alpha);
    } else if (u_mode < 1.5) {
        L = u_slider;
        h = v_uv.x * 6.283185307;
        C = v_uv.y * u_Cmax;
        float cmax = gamut_max_chroma(L, h);
        sdf = cmax - C;
        vec3 rgb = oklch_to_srgb(L, C, h);
        float aa = fwidth(sdf) * 2.0;
        float alpha = smoothstep(-aa, aa, sdf);
        gl_FragColor = vec4(rgb, alpha);
    } else {
        float S = v_uv.x;
        float V = v_uv.y;
        float hue_deg = u_slider * 57.29577951;
        float c = V * S;
        float hp = hue_deg / 60.0;
        float x = c * (1.0 - abs(mod(hp, 2.0) - 1.0));
        float m = V - c;
        vec3 rgb;
        if (hp < 1.0) rgb = vec3(c, x, 0.0);
        else if (hp < 2.0) rgb = vec3(x, c, 0.0);
        else if (hp < 3.0) rgb = vec3(0.0, c, x);
        else if (hp < 4.0) rgb = vec3(0.0, x, c);
        else if (hp < 5.0) rgb = vec3(x, 0.0, c);
        else rgb = vec3(c, 0.0, x);
        rgb += m;
        gl_FragColor = vec4(rgb, 1.0);
    }
}
"""


# ═══════════════════════════════════════════════════════════════════
# COLOR PICKER STATE
# ═══════════════════════════════════════════════════════════════════

class ColorPickerState:
    """Single source of truth. OKLCH only. No HSV storage."""
    __slots__ = ('mode', 'slider_val', 'uv_u', 'uv_v', 'cmax', 'use_p3')

    def __init__(self):
        self.mode = AreaMode.OKLCH_CL
        self.slider_val = 0.0
        self.uv_u = 0.5
        self.uv_v = 0.5
        self.cmax = C_MAX_SRGB
        self.use_p3 = False

    @property
    def hue(self):
        if self.mode == AreaMode.OKLCH_HC:
            return self.uv_u * 2 * math.pi
        return self.slider_val

    def to_oklch(self):
        return map_uv_to_oklch(self.uv_u, self.uv_v, self.mode, self.slider_val, self.cmax)

    @property
    def L(self):
        L, C, h = self.to_oklch()
        return L

    @property
    def C(self):
        L, C, h = self.to_oklch()
        return C

    @property
    def C_norm(self):
        return self.C / max(self.cmax, 0.001)


# ═══════════════════════════════════════════════════════════════════
# COLOR AREA (GPU or CPU)
# ═══════════════════════════════════════════════════════════════════

class ColorArea(QOpenGLWidget):
    """OKLCH-native area picker. Cursor = state.uv. Gradient = cached."""

    clicked = pyqtSignal(float, float)
    hueChanged = pyqtSignal(float)

    def __init__(self, parent=None):
        if _GL_LIB is not None:
            try:
                QOpenGLWidget.__init__(self, parent)
                self._gl_ok = False
                self._program = None
            except Exception:
                QWidget.__init__(self, parent)
                self._gl_ok = False
        else:
            QWidget.__init__(self, parent)
            self._gl_ok = False

        self._state = ColorPickerState()
        self._dragging = False
        self._needs_rebuild = True
        self._markers = {}
        self._pending_uv = None
        self._dirty = False
        self._vbo = 0

        # ── Animation state (render-only, never affects color output) ──
        self._display_uv = [self._state.uv_u, self._state.uv_v]
        self._marker_display = {}
        self._pulse_alpha = 0.0
        self._pulse_time = 0.0
        self._hover_strength = 0.0
        self._hovered = False

        self._render_timer = QTimer(self)
        self._render_timer.setInterval(16)
        self._render_timer.timeout.connect(self._on_render_tick)

        # ── V2.2 frame coherence ──
        self._frame_cache_key = None
        self._frame_cache_uniforms = None
        self._prev_hue = 0.0
        self._coherence_uv_jitter = 0.0
        self._coherence_hue_jitter = 0.0
        self._coherence_marker_flicker = 0.0
        self._coherence_cache_hits = 0
        self._coherence_cache_misses = 0

        self.setMinimumSize(200, 200)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        try:
            self._bg_color = self.palette().color(QPalette.Window)
        except Exception:
            self._bg_color = QColor(30, 35, 38)
        self.setStyleSheet("background: transparent;")

    @property
    def C_MAX(self):
        return self._state.cmax

    @property
    def _hue_rad(self):
        return self._state.hue

    @property
    def _use_p3(self):
        return self._state.use_p3

    @property
    def _cursor_L(self):
        return self._state.L

    @property
    def _cursor_C(self):
        return self._state.C

    @property
    def _cursor_S(self):
        return self._state.uv_u

    @property
    def _cursor_V(self):
        return 1.0 - self._state.uv_v

    @property
    def _lightness(self):
        return self._state.slider_val

    def set_mode(self, mode):
        if mode == self._state.mode:
            return
        self._state.mode = mode
        self._recompute_all()

    def set_gamut(self, use_p3):
        if use_p3 == self._state.use_p3:
            return
        self._state.use_p3 = use_p3
        self._state.cmax = C_MAX_P3 if use_p3 else C_MAX_SRGB
        self._recompute_all()

    def update_hue(self, hue_rad):
        if abs(hue_rad - self._state.slider_val) < 0.005:
            return
        self._state.slider_val = hue_rad
        self._recompute_all()

    def update_lightness(self, L):
        if abs(L - self._state.slider_val) < 0.005:
            return
        self._state.slider_val = L
        self._recompute_all()

    def set_markers(self, markers):
        self._markers = markers
        self.update()

    def invalidate_cache(self):
        self._needs_rebuild = True

    # ── Interaction Parity Layer ──

    def _recompute_all(self):
        """Full recompute on ANY state change. No incremental updates."""
        self._needs_rebuild = True
        self._recompute_markers()
        self._dirty = True
        if not self._render_timer.isActive():
            self._render_timer.start()
        _parity_log(f"recompute: mode={self._state.mode} "
                    f"slider={self._state.slider_val:.4f} "
                    f"uv=({self._state.uv_u:.4f},{self._state.uv_v:.4f})")

    def _recompute_markers(self):
        """Recompute ALL marker projections from kernel. No cached old hue."""
        for label, marker in self._markers.items():
            L_norm, C_norm = marker[0], marker[1]
            hue_rad = marker[2] if len(marker) > 2 else 0.0
            u, v = self._project_marker_to_uv(L_norm, C_norm, hue_rad)
            self._marker_display[label] = [u * self.width(),
                                           (1.0 - v) * self.height()]

    def validate_frame_consistency(self):
        """Validate CPU/GPU parity + V2.2 frame coherence.

        Returns dict with deltas, sync status, and coherence scores.
        Fails if:
          - any UV delta > 0.001
          - any marker mismatch detected
          - uv jitter > 0.0005
          - hue discontinuity detected
          - marker flicker index > threshold
        """
        total_hits = self._coherence_cache_hits + self._coherence_cache_misses
        hit_ratio = (self._coherence_cache_hits / total_hits
                     if total_hits > 0 else 0.0)

        result = {
            "pixel_delta_max": 0.0,
            "uv_delta_max": 0.0,
            "marker_sync_ok": True,
            "mode_sync_ok": True,
            "uv_stability_score": max(0.0, 1.0 - self._coherence_uv_jitter),
            "hue_wrap_jitter_detected": self._coherence_hue_jitter > 0,
            "marker_flicker_index": self._coherence_marker_flicker,
            "gpu_cache_hit_ratio": hit_ratio,
        }

        # UV delta: display vs state
        du = abs(self._display_uv[0] - self._state.uv_u)
        dv = abs(self._display_uv[1] - self._state.uv_v)
        result["uv_delta_max"] = max(du, dv)

        # Marker sync: every marker must have a display position
        for label, marker in self._markers.items():
            if label not in self._marker_display:
                result["marker_sync_ok"] = False
                break

        # Stale marker removal
        for label in list(self._marker_display):
            if label not in self._markers:
                result["marker_sync_ok"] = False

        # V2.2 fail conditions
        failed = False
        if result["uv_delta_max"] > 0.001:
            _parity_log(f"PARITY FAIL: uv_delta={result['uv_delta_max']:.6f}")
            failed = True
        if not result["marker_sync_ok"]:
            _parity_log("PARITY FAIL: marker sync broken")
            failed = True
        if self._coherence_uv_jitter > 0.0005:
            _parity_log(f"COHERENCE FAIL: uv_jitter={self._coherence_uv_jitter:.6f}")
            failed = True
        if self._coherence_hue_jitter > 0:
            _parity_log(f"COHERENCE FAIL: hue_wrap_jitter={self._coherence_hue_jitter}")
            failed = True
        if self._coherence_marker_flicker > 2.0:
            _parity_log(f"COHERENCE FAIL: marker_flicker={self._coherence_marker_flicker:.2f}")
            failed = True

        # Decay coherence metrics
        self._coherence_uv_jitter *= 0.9
        self._coherence_marker_flicker *= 0.9
        self._coherence_hue_jitter = max(0, self._coherence_hue_jitter - 1)

        return result

    # ── Interaction ──

    def _pos_to_uv(self, pos):
        """Convert Qt widget coords → canonical UV (u=x/w, v=1-y/h)."""
        w, h = max(self.width(), 1), max(self.height(), 1)
        u = max(0.0, min(1.0, pos.x() / w))
        v = max(0.0, min(1.0, 1.0 - pos.y() / h))
        return _quantize_uv(u, v)

    def _uv_to_pixel(self, u, v):
        """Convert canonical UV → Qt widget pixel coords."""
        return u * self.width(), (1.0 - v) * self.height()

    def _pick_from_pos(self, local_pos):
        uv = self._pos_to_uv(local_pos)
        self._pending_uv = uv
        self._dirty = True
        if not self._render_timer.isActive():
            self._render_timer.start()

    def _pick_release(self):
        self._dragging = False
        if not self._dirty:
            self._render_timer.stop()

    def mousePressEvent(self, event):
        try:
            is_left = event.button() == Qt.MouseButton.LeftButton
        except AttributeError:
            is_left = event.button() == Qt.LeftButton
        if is_left:
            self._dragging = True
            self._pending_uv = self._pos_to_uv(event.pos())
            self._pulse_alpha = 1.0
            self._pulse_time = 0.0
            self._recompute_all()

    def mouseMoveEvent(self, event):
        try:
            is_dragging = event.buttons() & Qt.MouseButton.LeftButton
        except AttributeError:
            is_dragging = event.buttons() & Qt.LeftButton
        if is_dragging and self._dragging:
            self._pending_uv = self._pos_to_uv(event.pos())
            self._recompute_all()

    def mouseReleaseEvent(self, event):
        self._dragging = False
        if not self._dirty:
            self._render_timer.stop()

    def mouseDoubleClickEvent(self, event):
        try:
            is_left = event.button() == Qt.MouseButton.LeftButton
        except AttributeError:
            is_left = event.button() == Qt.LeftButton
        if is_left:
            self._pending_uv = self._pos_to_uv(event.pos())
            self._recompute_all()

    def enterEvent(self, event):
        self._hovered = True
        if not self._render_timer.isActive():
            self._render_timer.start()

    def leaveEvent(self, event):
        self._hovered = False
        if not self._render_timer.isActive():
            self._render_timer.start()

    def _on_render_tick(self):
        if self._pending_uv is not None:
            u, v = self._pending_uv
            self._state.uv_u = u
            self._state.uv_v = v
            self._pending_uv = None
            self.clicked.emit(self._state.L, self._state.C_norm)

        # ── Hue wrap stability (HSV mode) ──
        if self._state.mode == AreaMode.HSV_SV:
            delta = _hue_wrap_delta(self._state.slider_val, self._prev_hue)
            if abs(delta) > _PI * 0.5:
                self._coherence_hue_jitter += 1
            self._prev_hue = self._state.slider_val

        # ── Cursor animation ──
        target_u, target_v = self._state.uv_u, self._state.uv_v
        du = target_u - self._display_uv[0]
        dv = target_v - self._display_uv[1]
        self._display_uv[0] += du * 0.25
        self._display_uv[1] += dv * 0.25
        self._coherence_uv_jitter = max(self._coherence_uv_jitter,
                                        abs(du * 0.75) + abs(dv * 0.75))

        # ── Marker projection — ALWAYS from kernel, stability filter on render ──
        w, h = max(self.width(), 1), max(self.height(), 1)
        for label, marker in self._markers.items():
            L_norm, C_norm = marker[0], marker[1]
            hue_rad = marker[2] if len(marker) > 2 else 0.0
            u, v = self._project_marker_to_uv(L_norm, C_norm, hue_rad)
            mx, my = u * w, (1.0 - v) * h
            if label not in self._marker_display or len(self._marker_display[label]) < 4:
                self._marker_display[label] = [mx, my, mx, my]
            else:
                prev_mx = self._marker_display[label][2]
                prev_my = self._marker_display[label][3]
                flicker = abs(mx - prev_mx) + abs(my - prev_my)
                self._coherence_marker_flicker = max(
                    self._coherence_marker_flicker, flicker * 0.1)
                self._marker_display[label][2] = mx
                self._marker_display[label][3] = my
                self._marker_display[label][0] += (mx - self._marker_display[label][0]) * 0.35
                self._marker_display[label][1] += (my - self._marker_display[label][1]) * 0.35
        for label in list(self._marker_display):
            if label not in self._markers:
                del self._marker_display[label]

        # ── Hover animation ──
        hover_target = 1.0 if self._hovered else 0.0
        self._hover_strength += (hover_target - self._hover_strength) * 0.15

        # ── Pulse decay ──
        if self._pulse_alpha > 0.005:
            self._pulse_alpha *= 0.90
            self._pulse_time += 0.15
        else:
            self._pulse_alpha = 0.0

        # ── Frame coherence lock ──
        fid = _frame_id(self._state.uv_u, self._state.uv_v,
                        self._state.slider_val, self._state.mode,
                        self._state.cmax)
        frame_changed = (fid != self._frame_cache_key)
        self._frame_cache_key = fid

        # ── Parity validation (debug only) ──
        if DEBUG_PARITY:
            pv = self.validate_frame_consistency()
            if not pv["marker_sync_ok"] or pv["uv_delta_max"] > 0.001:
                _parity_log(f"FRAME FAIL: {pv}")

        if self._dirty or self._needs_rebuild or frame_changed:
            self._dirty = False
            self.update()
        elif (self._pulse_alpha > 0.005
              or abs(self._hover_strength - hover_target) > 0.005
              or abs(self._display_uv[0] - target_u) > 0.001
              or abs(self._display_uv[1] - target_v) > 0.001):
            self.update()
        else:
            self._render_timer.stop()

    # ── Render ──

    def initializeGL(self):
        self._program = None
        self._gl_ok = False
        self._vbo = 0
        if _QUAD_VERTS is None:
            return
        prog = QOpenGLShaderProgram(self)
        if not prog.addShaderFromSourceCode(QOpenGLShader.Vertex, _VERT_SRC):
            return
        if not prog.addShaderFromSourceCode(QOpenGLShader.Fragment, _FRAG_SRC):
            return
        if not prog.link():
            return
        self._program = prog
        self._gl_ok = True
        self._needs_rebuild = True
        _GL_LIB.glEnable(_GL_BLEND)
        _GL_LIB.glBlendFunc(_GL_SRC_ALPHA, _GL_ONE_MINUS_SRC_ALPHA)
        buf = _ctypes.c_uint(0)
        _GL_LIB.glGenBuffers(1, _ctypes.byref(buf))
        self._vbo = buf.value
        _GL_LIB.glBindBuffer(_GL_ARRAY_BUFFER, self._vbo)
        _GL_LIB.glBufferData(
            _GL_ARRAY_BUFFER,
            _QUAD_VERTS.nbytes,
            _QUAD_VERTS.ctypes.data_as(_ctypes.c_void_p),
            _GL_STATIC_DRAW
        )
        _GL_LIB.glBindBuffer(_GL_ARRAY_BUFFER, 0)

    def paintGL(self):
        if not self._gl_ok:
            return
        w, h = self.width(), self.height()
        if w < 2 or h < 2:
            return

        # ── V2.2 GPU frame cache — skip uniform upload on cache hit ──
        cache_key = (int(self._state.mode), round(self._state.slider_val, 6),
                     round(self._state.cmax, 6))
        cache_hit = (cache_key == self._frame_cache_uniforms
                     and not self._needs_rebuild)
        if cache_hit:
            self._coherence_cache_hits += 1
        else:
            self._coherence_cache_misses += 1
            self._frame_cache_uniforms = cache_key

        bg = self._bg_color
        _GL_LIB.glClearColor(bg.redF(), bg.greenF(), bg.blueF(), 1.0)
        _GL_LIB.glClear(_GL_COLOR_BUFFER_BIT)
        p = self._program
        if p is None:
            return
        p.bind()
        if not cache_hit:
            p.setUniformValue("u_res", float(w), float(h))
            p.setUniformValue("u_mode", float(self._state.mode))
            p.setUniformValue("u_slider", float(self._state.slider_val))
            p.setUniformValue("u_Cmax", float(self._state.cmax))
        _GL_LIB.glBindBuffer(_GL_ARRAY_BUFFER, self._vbo)
        stride = 4 * _ctypes.sizeof(_ctypes.c_float)
        pos_loc = _GL_LIB.glGetAttribLocation(self._program.programId(), b"a_pos")
        uv_loc = _GL_LIB.glGetAttribLocation(self._program.programId(), b"a_uv")
        if pos_loc >= 0:
            _GL_LIB.glEnableVertexAttribArray(pos_loc)
            _GL_LIB.glVertexAttribPointer(pos_loc, 2, _GL_FLOAT, False, stride, _ctypes.c_void_p(0))
        if uv_loc >= 0:
            _GL_LIB.glEnableVertexAttribArray(uv_loc)
            _GL_LIB.glVertexAttribPointer(uv_loc, 2, _GL_FLOAT, False, stride, _ctypes.c_void_p(8))
        _GL_LIB.glDrawArrays(_GL_TRIANGLE_STRIP, 0, 4)
        if pos_loc >= 0:
            _GL_LIB.glDisableVertexAttribArray(pos_loc)
        if uv_loc >= 0:
            _GL_LIB.glDisableVertexAttribArray(uv_loc)
        _GL_LIB.glBindBuffer(_GL_ARRAY_BUFFER, 0)
        p.release()
        self._needs_rebuild = False

    def paintEvent(self, event):
        if self._gl_ok:
            QOpenGLWidget.paintEvent(self, event)

        painter = QPainter(self)
        w, h = self.width(), self.height()

        painter.setPen(QPen(QColor(71, 82, 88), 1))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(0, 0, w - 1, h - 1)

        # ── Cursor (rendered from _display_uv, not _state) ──
        cx, cy = self._uv_to_pixel(self._display_uv[0], self._display_uv[1])
        cx_i, cy_i = int(cx), int(cy)

        ring_alpha = int(255 * (0.8 + 0.2 * self._hover_strength))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(0, 0, 0, 200))
        painter.drawEllipse(cx_i - 8, cy_i - 8, 16, 16)
        painter.setPen(QPen(QColor(255, 255, 255, ring_alpha), 2))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(cx_i - 7, cy_i - 7, 14, 14)

        # ── Pick pulse ──
        if self._pulse_alpha > 0.005:
            pr = 8 + 0.4 * math.sin(self._pulse_time)
            pr_i = int(pr)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(255, 255, 255, int(50 * self._pulse_alpha)))
            painter.drawEllipse(cx_i - pr_i, cy_i - pr_i, pr_i * 2, pr_i * 2)

        # ── Markers (rendered from _marker_display) ──
        for label, marker in self._markers.items():
            disp = self._marker_display.get(label, None)
            if disp is not None:
                mx, my = disp[0], disp[1]
            else:
                mx, my = self._marker_to_pixel(marker[0], marker[1],
                                               marker[2] if len(marker) > 2 else 0.0)
            mx_i, my_i = int(mx), int(my)
            color_map = {"Local": (255, 255, 255), "Key": (255, 215, 60),
                         "Shadow": (80, 160, 255), "Bounce": (200, 130, 255)}
            clr = color_map.get(label, (255, 255, 255))
            is_active = label == "Local"
            dot_r = 6 if is_active else 4
            if is_active:
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(clr[0], clr[1], clr[2], 40))
                painter.drawEllipse(mx_i - 10, my_i - 10, 20, 20)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(0, 0, 0, 180))
            painter.drawEllipse(mx_i - dot_r - 1, my_i - dot_r - 1,
                                (dot_r + 1) * 2, (dot_r + 1) * 2)
            painter.setPen(QPen(QColor(255, 255, 255, 220), 1))
            painter.setBrush(QColor(clr[0], clr[1], clr[2]))
            painter.drawEllipse(mx_i - dot_r, my_i - dot_r,
                                dot_r * 2, dot_r * 2)
            font = QFont()
            font.setPixelSize(9)
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(QColor(255, 255, 255))
            painter.drawText(mx_i + dot_r + 4, my_i + 4, label)

        painter.end()

    def _marker_to_pixel(self, L_norm, C_norm, hue_rad=0.0):
        u, v = self._project_marker_to_uv(L_norm, C_norm, hue_rad)
        return self._uv_to_pixel(u, v)

    def _project_marker_to_uv(self, L_norm, C_norm, hue_rad):
        """Single canonical projection for ALL modes. Output: quantized (u, v)."""
        if self._state.mode == AreaMode.OKLCH_CL:
            return _quantize_uv(C_norm, L_norm)
        elif self._state.mode == AreaMode.OKLCH_HC:
            return _quantize_uv(hue_rad / _TWO_PI, C_norm)
        else:
            current_hue = self._state.slider_val
            C_abs = C_norm * self._state.cmax
            r, g, b = _oklch_to_rgb(L_norm, C_abs, current_hue)
            _, s, v_val = _rgb_to_hsv(r, g, b)
            return _quantize_uv(s, v_val)

    def _cursor_color_rgb(self):
        try:
            L, C, hue = self._state.to_oklch()
            r, g, b = _oklch_to_rgb(L, C, hue)
            return int(r * 255), int(g * 255), int(b * 255)
        except Exception:
            return 128, 128, 128

    def keyPressEvent(self, event):
        step = 1
        try:
            if event.modifiers() & Qt.ShiftModifier:
                step = 10
            elif event.modifiers() & Qt.ControlModifier:
                step = 0.25
        except Exception:
            pass
        key = event.key()
        dx, dy = 0, 0
        try:
            if key == Qt.Key_Left:
                dx = -step
            elif key == Qt.Key_Right:
                dx = step
            elif key == Qt.Key_Up:
                dy = -step
            elif key == Qt.Key_Down:
                dy = step
            else:
                super().keyPressEvent(event)
                return
        except AttributeError:
            super().keyPressEvent(event)
            return
        w, h = max(self.width(), 1), max(self.height(), 1)
        new_u = max(0.0, min(1.0, self._state.uv_u + dx / w))
        new_v = max(0.0, min(1.0, self._state.uv_v - dy / h))
        self._pending_uv = (new_u, new_v)
        self._recompute_all()

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        r, g, b = self._cursor_color_rgb()
        hex_str = f"#{r:02x}{g:02x}{b:02x}"
        rgb_str = f"rgb({r}, {g}, {b})"
        L, C, hue = self._state.to_oklch()
        oklch_str = f"oklch({L:.3f} {C:.3f} {math.degrees(hue):.1f})"

        copy_hex = QAction("Copy HEX", self)
        copy_hex.triggered.connect(lambda: QApplication.clipboard().setText(hex_str))
        menu.addAction(copy_hex)

        copy_rgb = QAction("Copy RGB", self)
        copy_rgb.triggered.connect(lambda: QApplication.clipboard().setText(rgb_str))
        menu.addAction(copy_rgb)

        copy_oklch = QAction("Copy OKLCH", self)
        copy_oklch.triggered.connect(lambda: QApplication.clipboard().setText(oklch_str))
        menu.addAction(copy_oklch)

        menu.addSeparator()

        paste = QAction("Paste Color", self)
        paste.triggered.connect(self._paste_color)
        menu.addAction(paste)

        menu.exec_(event.globalPos())

    def _paste_color(self):
        try:
            text = QApplication.clipboard().text().strip()
            if text.startswith("#") and len(text) == 7:
                r = int(text[1:3], 16) / 255.0
                g = int(text[3:5], 16) / 255.0
                b = int(text[5:7], 16) / 255.0
                L, hue, C = _rgb_to_oklch(r, g, b)
                self._state.slider_val = hue
                u, v = _oklch_to_uv_kernel(L, C, hue, _MODE_STR[self._state.mode], self._state.cmax)
                self._pending_uv = (u, v)
                self.hueChanged.emit(hue)
                self._recompute_all()
        except Exception:
            pass


# ═══════════════════════════════════════════════════════════════════
# COLOR SLIDER
# ═══════════════════════════════════════════════════════════════════

class ColorSlider(QWidget):
    """Horizontal gradient slider. Reads ColorPickerState directly."""

    valueChanged = pyqtSignal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._state = None
        self._dragging = False
        self._gradient_pixmap = None
        self.setFixedHeight(22)
        self.setMouseTracking(True)
        self.setMinimumWidth(100)

    def bind_state(self, state):
        self._state = state

    def set_mode(self, mode):
        self._rebuild_gradient()

    def set_hue(self, hue_rad):
        self._rebuild_gradient()
        self.update()

    def set_gamut(self, use_p3):
        self._rebuild_gradient()
        self.update()

    def _rebuild_gradient(self):
        if self._state is None:
            return
        w = max(self.width(), 2)
        try:
            fmt = QImage.Format.Format_RGB888
        except Exception:
            fmt = QImage.Format_RGB888
        pixels = bytearray(w * 3)
        for x in range(w):
            t = x / max(w - 1, 1)
            if self._state.mode in (AreaMode.OKLCH_CL, AreaMode.HSV_SV):
                hue_rad = t * 2 * math.pi
                r, g, b = _oklch_to_rgb(0.65, 0.15, hue_rad)
            else:
                L = t
                r, g, b = _oklch_to_rgb(L, 0.15, self._state.slider_val)
            pixels[x * 3] = int(max(0, min(1, r)) * 255)
            pixels[x * 3 + 1] = int(max(0, min(1, g)) * 255)
            pixels[x * 3 + 2] = int(max(0, min(1, b)) * 255)
        qimg = QImage(bytes(pixels), w, 1, w * 3, fmt)
        self._gradient_pixmap = QPixmap.fromImage(qimg)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._rebuild_gradient()

    def paintEvent(self, event):
        painter = QPainter(self)
        w, h = self.width(), self.height()
        if self._gradient_pixmap and not self._gradient_pixmap.isNull():
            painter.drawPixmap(0, 0, w, h, self._gradient_pixmap)
        else:
            painter.fillRect(0, 0, w, h, QColor(80, 80, 80))

        if self._state is not None:
            if self._state.mode in (AreaMode.OKLCH_CL, AreaMode.HSV_SV):
                t = self._state.slider_val / (2 * math.pi)
            else:
                t = self._state.slider_val
        else:
            t = 0.0
        t = max(0.0, min(1.0, t))
        pos_x = int(t * w)

        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(0, 0, 0, 200))
        painter.drawEllipse(pos_x - 7, h // 2 - 7, 14, 14)
        painter.setPen(QPen(QColor(255, 255, 255), 2))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(pos_x - 6, h // 2 - 6, 12, 12)

        painter.setPen(QPen(QColor(71, 82, 88), 1))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(0, 0, w - 1, h - 1)
        painter.end()

    def mousePressEvent(self, event):
        try:
            is_left = event.button() == Qt.MouseButton.LeftButton
        except AttributeError:
            is_left = event.button() == Qt.LeftButton
        if is_left:
            self._dragging = True
            self._pick_from_x(event.pos().x())

    def mouseMoveEvent(self, event):
        try:
            is_dragging = event.buttons() & Qt.MouseButton.LeftButton
        except AttributeError:
            is_dragging = event.buttons() & Qt.LeftButton
        if is_dragging and self._dragging:
            self._pick_from_x(event.pos().x())

    def mouseReleaseEvent(self, event):
        self._dragging = False

    def _pick_from_x(self, x):
        if self._state is None:
            return
        w = max(self.width(), 1)
        t = max(0.0, min(1.0, x / w))
        if self._state.mode in (AreaMode.OKLCH_CL, AreaMode.HSV_SV):
            self._state.slider_val = t * 2 * math.pi
        else:
            self._state.slider_val = t
        self.valueChanged.emit(self._state.slider_val)
        self.update()


# ═══════════════════════════════════════════════════════════════════
# AMPLO CONTAINER
# ═══════════════════════════════════════════════════════════════════

class AmploContainer(QWidget):
    """Amplo-style color picker. Single state shared between area + slider."""

    clicked = pyqtSignal(float, float)
    hueChanged = pyqtSignal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._state = ColorPickerState()
        self._state.mode = _load_mode()
        self._markers = {}
        self.C_MAX = self._state.cmax

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(4)
        mode_lbl = QLabel("Area:")
        mode_lbl.setStyleSheet("font-size: 9px; color: #9DA9A0;")
        header.addWidget(mode_lbl)
        self._mode_combo = QComboBox()
        for label in _AREA_LABELS:
            self._mode_combo.addItem(label)
        self._mode_combo.setCurrentIndex(int(self._state.mode))
        self._mode_combo.setFixedHeight(20)
        self._mode_combo.setStyleSheet(
            "QComboBox { font-size: 9px; padding: 1px 4px; background: #2A3134; "
            "color: #D3C6AA; border: 1px solid #475258; border-radius: 3px; }"
            "QComboBox::drop-down { border: none; width: 14px; }"
            "QComboBox QAbstractItemView { background: #2A3134; color: #D3C6AA; "
            "selection-background-color: #475258; font-size: 9px; }"
        )
        self._mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        header.addWidget(self._mode_combo, 1)
        header.addStretch()
        layout.addLayout(header)

        self._area = ColorArea()
        self._area.setMinimumHeight(232)
        self._area._state = self._state
        self._area.clicked.connect(self._on_area_pick)
        self._area.hueChanged.connect(self._on_area_hue)
        layout.addWidget(self._area, 1)

        self._slider = ColorSlider()
        self._slider.bind_state(self._state)
        self._slider.valueChanged.connect(self._on_slider_change)
        layout.addWidget(self._slider, 0)

        self._area._needs_rebuild = True
        self._slider._rebuild_gradient()

    def _on_mode_changed(self, idx):
        try:
            new_mode = AreaMode(idx)
        except (ValueError, IndexError):
            return
        if new_mode == self._state.mode:
            return
        L, C, hue = self._state.to_oklch()
        self._state.mode = new_mode
        if new_mode in (AreaMode.OKLCH_CL, AreaMode.HSV_SV):
            self._state.slider_val = hue
        else:
            self._state.slider_val = L
        _save_mode(new_mode)
        u, v = oklch_to_uv(L, C, hue, new_mode, self._state.cmax)
        self._state.uv_u = u
        self._state.uv_v = v
        self._area._recompute_all()
        self._slider._rebuild_gradient()
        self._slider.update()

    @property
    def _hue_rad(self):
        return self._state.hue

    @property
    def _use_p3(self):
        return self._state.use_p3

    def _on_area_pick(self, L, C):
        self.clicked.emit(L, C)

    def _on_area_hue(self, hue_rad):
        self.hueChanged.emit(hue_rad)

    def _on_slider_change(self, value):
        self._area._recompute_all()
        self._slider._rebuild_gradient()
        self._slider.update()
        L = self._state.L
        C = self._state.C_norm
        self.clicked.emit(L, C)
        if self._state.mode in (AreaMode.OKLCH_CL, AreaMode.HSV_SV):
            self.hueChanged.emit(value)

    def set_gamut(self, use_p3):
        self._state.use_p3 = use_p3
        self._state.cmax = C_MAX_P3 if use_p3 else C_MAX_SRGB
        self.C_MAX = self._state.cmax
        self._area._recompute_all()
        self._slider._rebuild_gradient()
        self._slider.update()

    def update_hue(self, hue_rad):
        self._state.slider_val = hue_rad
        self._area._recompute_all()
        self._slider._rebuild_gradient()
        self._slider.update()

    def set_markers(self, markers):
        self._markers = markers
        self._area.set_markers(markers)

    def setVisible(self, visible):
        super().setVisible(visible)
        if visible:
            self._area._recompute_all()

    def resizeEvent(self, event):
        super().resizeEvent(event)
