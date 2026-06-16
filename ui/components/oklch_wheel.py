import ctypes
import math
import time

try:
    import numpy as np
    _HAS_NUMPY = True
except ImportError:
    np = None
    _HAS_NUMPY = False

try:
    from PyQt6.QtWidgets import QOpenGLWidget
    from PyQt6.QtGui import QPainter, QColor, QFont, QPixmap, QImage, QPen
    from PyQt6.QtGui import QOpenGLShader, QOpenGLShaderProgram
    from PyQt6.QtCore import Qt, pyqtSignal, QTimer, QPoint
    from PyQt6.QtGui import QPalette
    try:
        from PyQt6.QtGui import QOpenGLFunctions
    except ImportError:
        QOpenGLFunctions = None
except Exception:
    from PyQt5.QtWidgets import QOpenGLWidget
    from PyQt5.QtGui import QPainter, QColor, QFont, QPixmap, QImage, QPen
    from PyQt5.QtGui import QOpenGLShader, QOpenGLShaderProgram
    from PyQt5.QtCore import Qt, pyqtSignal, QPoint, QTimer
    from PyQt5.QtGui import QPalette
    try:
        from PyQt5.QtGui import QOpenGLFunctions
    except ImportError:
        QOpenGLFunctions = None

_VERT_ES = """#version 100
attribute vec2 a_pos;
void main() {
    gl_Position = vec4(a_pos, 0.0, 1.0);
}
"""

_FRAG_ES = """#version 100
precision mediump float;
uniform vec2  u_res;
uniform float u_hue;
uniform float u_cmax;
uniform float u_p3;
uniform vec3  u_bg;
uniform float u_geom;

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

vec3 linear_srgb_to_p3(vec3 rgb) {
    return vec3(
        0.822461*rgb.r + 0.177538*rgb.g,
        0.033194*rgb.r + 0.966805*rgb.g,
        0.017083*rgb.r - 0.120389*rgb.g + 1.103306*rgb.b
    );
}

float srgb_gamma(float x) {
    if (x <= 0.0031308) { return 12.92*x; }
    return 1.055*pow(x, 0.4166667) - 0.055;
}

float gamut_max_chroma(float L, float hue) {
    float a_dir = cos(hue);
    float b_dir = sin(hue);
    float lo = 0.0;
    float hi = 0.5;
    for (int i = 0; i < 6; i++) {
        float mid = (lo + hi) * 0.5;
        float a = mid * a_dir;
        float b = mid * b_dir;
        float l_ = L + 0.3963377774*a + 0.2158037573*b;
        float m_ = L - 0.1055613458*a - 0.0638541728*b;
        float s_ = L - 0.0894841775*a - 1.2914855480*b;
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

vec3 oklch_to_srgb(float L, float C, float hue) {
    C = min(C, gamut_max_chroma(L, hue));
    float a = C * cos(hue);
    float bv = C * sin(hue);
    vec3 lin = oklab_to_linear_srgb(vec3(L, a, bv));
    if (u_p3 > 0.5) { lin = linear_srgb_to_p3(lin); }
    vec3 c = clamp(lin, 0.0, 1.0);
    return vec3(srgb_gamma(c.r), srgb_gamma(c.g), srgb_gamma(c.b));
}

float sdf_disc(vec2 p, float rad) {
    return length(p) - rad;
}

float sdf_box(vec2 p, vec2 b) {
    vec2 q = abs(p) - b;
    return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0);
}

float sdf_tri(vec2 p, vec2 v0, vec2 v1, vec2 v2) {
    vec2 e0 = v1 - v0, e1 = v2 - v1, e2 = v0 - v2;
    vec2 v0p = p - v0, v1p = p - v1, v2p = p - v2;
    vec2 pq0 = v0p - e0*clamp(dot(v0p,e0)/dot(e0,e0), 0.0, 1.0);
    vec2 pq1 = v1p - e1*clamp(dot(v1p,e1)/dot(e1,e1), 0.0, 1.0);
    vec2 pq2 = v2p - e2*clamp(dot(v2p,e2)/dot(e2,e2), 0.0, 1.0);
    float s = sign(e0.x*e2.y - e0.y*e2.x);
    vec2 d = min(min(vec2(dot(pq0,pq0), s*(v0p.x*e0.y-v0p.y*e0.x)),
                     vec2(dot(pq1,pq1), s*(v1p.x*e1.y-v1p.y*e1.x))),
                     vec2(dot(pq2,pq2), s*(v2p.x*e2.y-v2p.y*e2.x)));
    return -sqrt(d.x)*sign(d.y);
}

void main() {
    vec2 uv = gl_FragCoord.xy / u_res;
    float sz = min(u_res.x, u_res.y);
    vec2 cent = (gl_FragCoord.xy - u_res * 0.5) / (sz * 0.5);
    float r = length(cent);
    float inner_r = 0.72;
    float ring_r  = 0.78;
    float outer_r = 1.0;

    if (r > outer_r) {
        gl_FragColor = vec4(u_bg, 1.0);
        return;
    }

    float hue = atan(cent.y, cent.x);
    vec3 ring_col = oklch_to_srgb(0.65, u_cmax, hue);

    float half_s = inner_r * 0.707106781;
    float sdf = sdf_disc(cent, inner_r);
    if (u_geom > 0.5 && u_geom < 1.5) {
        sdf = sdf_box(cent, vec2(half_s));
    } else if (u_geom > 1.5) {
        vec2 v0 = vec2(0.0, inner_r);
        vec2 v1 = vec2(-inner_r*0.8660254, -inner_r*0.5);
        vec2 v2 = vec2( inner_r*0.8660254, -inner_r*0.5);
        sdf = sdf_tri(cent, v0, v1, v2);
    }

    float gap  = smoothstep(-0.005, 0.04, sdf);
    float glow = 1.0 - smoothstep(ring_r, outer_r, r);
    float ring_alpha = gap * glow;

    bool inside_inner = false;
    float L = 0.0;
    float C = 0.0;

    if (u_geom < 0.5) {
        inside_inner = (r <= inner_r);
        L = (cent.y / inner_r + 1.0) * 0.5;
        C = (r / inner_r) * u_cmax;
    } else if (u_geom < 1.5) {
        inside_inner = (abs(cent.x) <= half_s) && (abs(cent.y) <= half_s);
        if (inside_inner) {
            L = clamp((cent.y / half_s + 1.0) * 0.5, 0.0, 1.0);
            C = clamp(abs(cent.x) / half_s, 0.0, 1.0) * u_cmax;
        }
    } else {
        vec2 v0 = vec2(0.0, inner_r);
        vec2 v1 = vec2(-inner_r*0.8660254, -inner_r*0.5);
        vec2 v2 = vec2( inner_r*0.8660254, -inner_r*0.5);
        vec2 v01 = v1 - v0;
        vec2 v02 = v2 - v0;
        vec2 v0p = cent - v0;
        float det = v01.x*v02.y - v01.y*v02.x;
        float bw1 = (v0p.x*v02.y - v0p.y*v02.x) / det;
        float bw2 = (v01.x*v0p.y - v01.y*v0p.x) / det;
        float bw0 = 1.0 - bw1 - bw2;
        inside_inner = (bw0 >= 0.0) && (bw1 >= 0.0) && (bw2 >= 0.0);
        if (inside_inner) {
            L = clamp(bw0, 0.0, 1.0);
            C = clamp(bw1 + bw2, 0.0, 1.0) * u_cmax;
        }
    }

    if (inside_inner) {
        gl_FragColor = vec4(oklch_to_srgb(L, C, u_hue), 1.0);
    } else {
        vec3 col = mix(u_bg, ring_col, ring_alpha);
        gl_FragColor = vec4(col, 1.0);
    }
}
"""

_MARKER_INFO = [
    ("Local", (255, 255, 255)),
    ("Key", (255, 215, 60)),
    ("Shadow", (80, 160, 255)),
    ("Bounce", (200, 130, 255)),
]
_MARKER_DICT = dict(_MARKER_INFO)


class OKLCHWheel(QOpenGLWidget):
    """GPU-accelerated OKLCH hue ring with inner lightness/chroma picker.

    Emits ``clicked(L, C)`` when the inner area is selected. The hue
    indicator dot is drawn on the ring and can be dragged; hue updates are
    emitted via the ``_pick`` logic which un-wraps the angle to avoid jumps.

    Geometry modes:
    - DISC (0): polar coordinates — C = radial distance, L = vertical
    - SQUARE (1): rectangle — C = left(0) to right(max), L = bottom(0) to top(1)
    - WEDGE (2): equilateral triangle — barycentric mapping, C = base weight, L = apex weight
    """
    clicked = pyqtSignal(float, float)

    DISC = 0
    SQUARE = 1
    WEDGE = 2

    C_MAX_SRGB = 0.37
    C_MAX_P3 = 0.50
    INNER_R = 0.72
    RING_R = 0.78
    OUTER_R = 1.0
    HUE_EASE = 0.25
    MARKER_EASE = 0.15
    DOT_EASE = 0.10
    HUE_EPSILON = 0.001
    MARKER_EPSILON = 0.001
    MAGNET_RADIUS = 22
    MAGNET_STRENGTH = 0.2

    def __init__(self, parent=None):
        super().__init__(parent)
        self._hue_rad = 0.0
        self._use_p3 = False
        self._geometry_mode = self.DISC
        self._markers = {}
        self._program = None
        self._gl_ok = False
        self._fallback_pix = None
        self._drag_target = None
        self._last_hue = None
        self._last_L = 0.5
        self._last_C = 0.5
        self._ring_ts = 0.0
        self._drag_point = None
        self._bg_color = self.palette().color(QPalette.Window)
        self._info_opacity = 0.0
        self._info_target = 0.0
        self._info_timer = QTimer(self)
        self._info_timer.timeout.connect(self._on_info_timer)
        self._pulse_phase = 0.0
        self._hover_scale = 1.0
        self._animated_L = 0.5
        self._animated_C = 0.5
        self._smooth_hue_rad = 0.0
        self._target_markers = {}
        self._animated_markers = {}
        self._hue_velocity = 0.0
        self._marker_velocity = 0.0
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._on_hide_info)
        self.setMinimumSize(260, 280)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)

    def _on_info_timer(self):
        response = 1.0
        if self._last_C < 0.05:
            response *= 1.2
        elif self._last_C > 0.15:
            response *= 0.85
        if self._last_L > 0.92 or self._last_L < 0.08:
            response *= 0.8

        hue_delta = abs(self._hue_rad - self._smooth_hue_rad)
        self._hue_velocity = self._hue_velocity * 0.85 + hue_delta * 0.15
        marker_delta = math.hypot(self._last_L - self._animated_L,
                                  self._last_C - self._animated_C)
        self._marker_velocity = self._marker_velocity * 0.85 + marker_delta * 0.15

        if self._drag_target != 'ring':
            hue_ease = self.HUE_EASE * response
            if self._hue_velocity > 0.01:
                hue_ease *= 0.85
            if abs(self._hue_rad - self._smooth_hue_rad) > self.HUE_EPSILON:
                self._smooth_hue_rad += (self._hue_rad - self._smooth_hue_rad) * hue_ease

        if self._drag_target != 'inner':
            marker_ease = self.MARKER_EASE * response
            if self._marker_velocity > 0.01:
                marker_ease *= 0.85
            t = 1.0 - (1.0 - marker_ease) ** 3
            if abs(self._last_L - self._animated_L) > self.MARKER_EPSILON:
                self._animated_L += (self._last_L - self._animated_L) * t
            if abs(self._last_C - self._animated_C) > self.MARKER_EPSILON:
                self._animated_C += (self._last_C - self._animated_C) * t

        dot_ease = self.DOT_EASE * response
        for label, target in self._target_markers.items():
            if label not in self._animated_markers:
                self._animated_markers[label] = list(target)
            else:
                old = self._animated_markers[label]
                for i in range(min(len(old), len(target))):
                    if abs(old[i] - target[i]) > self.MARKER_EPSILON:
                        old[i] += (target[i] - old[i]) * dot_ease
        for label in list(self._animated_markers):
            if label not in self._target_markers:
                del self._animated_markers[label]

        diff = self._info_target - self._info_opacity
        if abs(diff) < 0.005:
            self._info_opacity = self._info_target
        elif diff > 0:
            self._info_opacity += diff * 0.18
        else:
            self._info_opacity += diff * 0.08

        if self._drag_point is not None and self._drag_target == 'inner':
            self._pulse_phase += 0.15

        self.update()

        markers_settled = True
        for label in self._target_markers:
            if label in self._animated_markers:
                old = self._animated_markers[label]
                new = self._target_markers[label]
                for i in range(min(len(old), len(new))):
                    if abs(old[i] - new[i]) > self.MARKER_EPSILON:
                        markers_settled = False
                        break
        hue_settled = abs(self._smooth_hue_rad - self._hue_rad) < self.HUE_EPSILON
        fade_settled = abs(self._info_opacity - self._info_target) < 0.005
        marker_pos_settled = (
            abs(self._animated_L - self._last_L) < self.MARKER_EPSILON and
            abs(self._animated_C - self._last_C) < self.MARKER_EPSILON
        )
        velocity_settled = (self._hue_velocity < 0.001 and
                            self._marker_velocity < 0.001)
        if (markers_settled and hue_settled and fade_settled and
                marker_pos_settled and velocity_settled):
            self._info_timer.stop()

    def _on_hide_info(self):
        self._info_target = 0.0
        if not self._info_timer.isActive():
            self._info_timer.start(16)

    def changeEvent(self, event):
        if event.type() == event.Type.PaletteChange:
            self._bg_color = self.palette().color(QPalette.Window)
        super().changeEvent(event)

    @property
    def C_MAX(self):
        return self.C_MAX_P3 if self._use_p3 else self.C_MAX_SRGB

    def set_gamut(self, use_p3):
        if use_p3 == self._use_p3:
            return
        self._use_p3 = use_p3
        self.update()

    def set_geometry_mode(self, mode):
        """Set inner field geometry: DISC (0), SQUARE (1), or WEDGE (2)."""
        if mode == self._geometry_mode:
            return
        self._geometry_mode = mode
        self.update()

    def geometry_mode(self):
        return self._geometry_mode

    def update_hue(self, hue_rad):
        """Set wheel hue (in radians) without affecting lightness/chroma.

        Skips update if the user recently interacted with the ring (300 ms
        cooldown) or is currently dragging it, preventing the sync timer
        from snapping the indicator back to the local color's hue.
        """
        if self._drag_target == 'ring':
            return
        if time.monotonic() - self._ring_ts < 0.3:
            return
        if abs(hue_rad - self._hue_rad) < 0.01:
            return
        self._hue_rad = hue_rad
        self._last_hue = None
        self.update()
        if not self._info_timer.isActive():
            self._info_timer.start(16)

    def set_markers(self, markers):
        """Update the marker dictionary and refresh the wheel.

        ``markers`` maps a label to a tuple ``(L_norm, C_norm, hue?)`` where the
        optional hue overrides the global hue for that marker.
        """
        if markers == self._markers:
            return
        self._markers = markers
        self._target_markers = markers
        self.update()
        if not self._info_timer.isActive():
            self._info_timer.start(16)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update()

    def initializeGL(self):
        self._program = None
        self._a_pos_loc = -1
        self._gl_ok = False
        self._glf = None
        self._gl_draw = None
        self._gl_clear = None
        self._gl_clear2 = None
        self._gl_init_error = ""
        # Strategy 1: context().functions()
        try:
            ctx = self.context()
            if ctx is not None:
                self._glf = ctx.functions()
        except Exception as e:
            self._gl_init_error = f"ctx: {e}"
        # Strategy 2: standalone QOpenGLFunctions
        if self._glf is None and QOpenGLFunctions is not None:
            try:
                self._glf = QOpenGLFunctions()
                self._glf.initializeOpenGLFunctions()
            except Exception as e:
                self._gl_init_error += f" qof: {e}"
        # Strategy 3: PyQt5.QtOpenGL
        if self._glf is None:
            try:
                from PyQt5.QtOpenGL import QGLFunctions
                self._glf = QGLFunctions()
            except Exception:
                pass
            if self._glf is None:
                try:
                    from PyQt6.QtOpenGL import QOpenGLFunctions as QOF2
                    self._glf = QOF2()
                    self._glf.initializeOpenGLFunctions()
                except Exception:
                    pass
        # Strategy 4: ctypes from process
        if self._glf is None:
            try:
                _ctypes_gl = ctypes.CDLL(None)
                self._gl_clear = _ctypes_gl.glClearColor
                self._gl_clear.argtypes = [ctypes.c_float] * 4
                self._gl_clear.restype = None
                self._gl_clear2 = _ctypes_gl.glClear
                self._gl_clear2.argtypes = [ctypes.c_uint]
                self._gl_clear2.restype = None
                self._gl_draw = _ctypes_gl.glDrawArrays
                self._gl_draw.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.c_int]
                self._gl_draw.restype = None
            except Exception as e:
                self._gl_init_error += f" ctn: {e}"
        # Strategy 5: /proc/self/maps
        if self._glf is None and self._gl_draw is None:
            try:
                import os
                with open('/proc/self/maps') as f:
                    for line in f:
                        if 'libEGL' in line or 'libGLES' in line or 'libGL.so' in line:
                            path = line.split()[-1]
                            if os.path.isfile(path):
                                _ctypes_gl = ctypes.CDLL(path)
                                self._gl_clear = _ctypes_gl.glClearColor
                                self._gl_clear.argtypes = [ctypes.c_float] * 4
                                self._gl_clear.restype = None
                                self._gl_clear2 = _ctypes_gl.glClear
                                self._gl_clear2.argtypes = [ctypes.c_uint]
                                self._gl_clear2.restype = None
                                self._gl_draw = _ctypes_gl.glDrawArrays
                                self._gl_draw.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.c_int]
                                self._gl_draw.restype = None
                                self._gl_init_error = ""
                                break
            except Exception as e:
                self._gl_init_error += f" maps: {e}"
        if self._glf is None and self._gl_draw is None:
            self._gl_init_error = f"NO_GL: {self._gl_init_error}"
            return
        prog = QOpenGLShaderProgram(self)
        if not prog.addShaderFromSourceCode(QOpenGLShader.Vertex, _VERT_ES):
            self._gl_init_error = f"vert_fail: {prog.log()}"
            return
        if not prog.addShaderFromSourceCode(QOpenGLShader.Fragment, _FRAG_ES):
            self._gl_init_error = f"frag_fail: {prog.log()}"
            return
        if not prog.link():
            self._gl_init_error = f"link_fail: {prog.log()}"
            return
        self._program = prog
        self._a_pos_loc = prog.attributeLocation("a_pos")
        self._gl_ok = True

    def paintGL(self):
        if not self._gl_ok:
            return
        w, h = self.width(), self.height()
        if w < 2 or h < 2:
            return
        bg = self._bg_color
        if self._glf is not None:
            self._glf.glClearColor(bg.redF(), bg.greenF(), bg.blueF(), 1.0)
            self._glf.glClear(0x00004000)
        elif self._gl_draw is not None:
            self._gl_clear(bg.redF(), bg.greenF(), bg.blueF(), 1.0)
            self._gl_clear2(0x00004000)
        p = self._program
        if p is None or _QUAD_VERTS is None:
            return
        p.bind()
        p.setUniformValue("u_res", float(w), float(h))
        p.setUniformValue("u_hue", float(self._hue_rad))
        p.setUniformValue("u_cmax", float(self.C_MAX))
        p.setUniformValue("u_p3", 1.0 if self._use_p3 else 0.0)
        p.setUniformValue("u_bg", bg.redF(), bg.greenF(), bg.blueF())
        p.setUniformValue("u_geom", float(self._geometry_mode))
        p.enableAttributeArray(self._a_pos_loc)
        p.setAttributeArray(self._a_pos_loc, _QUAD_VERTS)
        if self._glf is not None:
            self._glf.glDrawArrays(0x0005, 0, 4)
        else:
            self._gl_draw(0x0005, 0, 4)
        p.disableAttributeArray(self._a_pos_loc)
        p.release()

    def _get_center_and_sz(self, w, h):
        return w * 0.5, h * 0.5, min(w, h) * 0.5

    def _draw_active_marker(self, painter, x, y):
        """Procreate-style active marker: white ring, dark center, soft shadow."""
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(0, 0, 0, 60))
        painter.drawEllipse(int(x) - 9, int(y) - 9, 18, 18)
        painter.setPen(QPen(QColor(255, 255, 255), 2))
        painter.setBrush(QColor(40, 40, 40))
        painter.drawEllipse(int(x) - 7, int(y) - 7, 14, 14)

    def _draw_material_dot(self, painter, x, y, label, color_rgb):
        """Small colored dot with subtle label for Key/Shadow/Bounce."""
        r = 5
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(0, 0, 0, 40))
        painter.drawEllipse(int(x) - r + 1, int(y) - r + 1, r * 2, r * 2)
        painter.setPen(QPen(QColor(255, 255, 255, 180), 1))
        painter.setBrush(QColor(*color_rgb))
        painter.drawEllipse(int(x) - r, int(y) - r, r * 2, r * 2)

    def _draw_hud(self, painter):
        """Floating HUD overlay — shows H/C/L during drag, auto-hides."""
        if self._info_opacity < 0.01:
            return
        L = self._last_L
        C = self._last_C
        hue_deg = (self._hue_rad % (2 * math.pi)) * 180 / math.pi

        w, h = self.width(), self.height()
        margin = 16
        card_w, card_h = 75, 52

        if self._drag_point and self._drag_point.y() < card_h + margin * 2:
            card_x = min(self._drag_point.x() + 20, w - card_w - margin)
            card_y = self._drag_point.y() + 20
        else:
            card_x = w - card_w - margin
            card_y = margin

        alpha = int(200 * self._info_opacity)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(30, 30, 30, alpha))
        painter.drawRoundedRect(card_x, card_y, card_w, card_h, 8, 8)

        text_alpha = int(255 * self._info_opacity)
        painter.setPen(QColor(211, 198, 170, text_alpha))
        font = QFont()
        font.setPixelSize(9)
        painter.setFont(font)
        y0 = card_y + 16
        painter.drawText(card_x + 10, y0, f"H {hue_deg:.0f}\u00b0")
        painter.drawText(card_x + 10, y0 + 14, f"C {C:.2f}")
        painter.drawText(card_x + 10, y0 + 28, f"L {L:.2f}")

    def paintEvent(self, event):
        """Paint Qt overlay (markers, hue dot) over the OpenGL render."""
        if self._gl_ok:
            super().paintEvent(event)
        painter = QPainter(self)
        w, h = self.width(), self.height()
        if not self._gl_ok:
            painter.fillRect(0, 0, w, h, self._bg_color)
            err = getattr(self, '_gl_init_error', '')
            if err:
                painter.setPen(QColor(255, 100, 100))
                painter.setFont(QFont("monospace", 8))
                painter.drawText(10, 20, f"GL init failed: {err[:80]}")
        cx, cy, sz = self._get_center_and_sz(w, h)
        inner_px = sz * self.INNER_R

        if self._drag_point is not None and self._drag_target == 'inner':
            dp = self._drag_point
            pulse = 1.0 + 0.05 * math.sin(self._pulse_phase)
            dr = int(7 * pulse)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(0, 0, 0, 60))
            painter.drawEllipse(
                int(dp.x()) - dr - 1, int(dp.y()) - dr - 1,
                dr * 2 + 2, dr * 2 + 2
            )
            painter.setPen(QPen(QColor(255, 255, 255), 2))
            painter.setBrush(QColor(40, 40, 40))
            painter.drawEllipse(
                int(dp.x()) - dr, int(dp.y()) - dr,
                dr * 2, dr * 2
            )

        hue_r = sz * (self.RING_R + self.OUTER_R) * 0.5
        dx = math.cos(self._smooth_hue_rad) * hue_r
        dy = -math.sin(self._smooth_hue_rad) * hue_r
        dot_x = int(cx + dx)
        dot_y = int(cy + dy)
        hue_hue = (self._smooth_hue_rad / (2.0 * math.pi)) % 1.0
        if hue_hue < 0:
            hue_hue += 1.0
        hue_color = QColor.fromHsvF(hue_hue, 0.8, 0.9)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(0, 0, 0, 60))
        painter.drawEllipse(dot_x - 8 + 1, dot_y - 8 + 1, 16, 16)
        painter.setPen(QPen(QColor(255, 255, 255), 2))
        painter.setBrush(hue_color)
        painter.drawEllipse(dot_x - 7, dot_y - 7, 14, 14)

        for label, marker in self._markers.items():
            anim = self._animated_markers.get(label, marker)
            L_norm, C_norm = anim[0], anim[1]
            hue = anim[2] if len(anim) >= 3 else self._smooth_hue_rad
            if self._geometry_mode == self.DISC:
                y_off = (1.0 - L_norm * 2) * inner_px
                r = C_norm * inner_px
                x_off_sq = max(0.0, r * r - y_off * y_off)
                x_off = math.sqrt(x_off_sq)
                if abs(hue) > 1.5708:
                    x_off = -x_off
            elif self._geometry_mode == self.SQUARE:
                half_s = inner_px * 0.707106781
                y_off = (1.0 - L_norm * 2) * half_s
                x_off = C_norm * half_s
                if abs(hue) > 1.5708:
                    x_off = -x_off
            else:
                v0y = inner_px
                v1y = -inner_px * 0.5
                x_off = C_norm * inner_px * 0.8660254
                y_off = L_norm * v0y + (1.0 - L_norm) * v1y
                if abs(hue) > 1.5708:
                    x_off = -x_off
            px, py = int(cx + x_off), int(cy + y_off)
            color = _MARKER_DICT.get(label, (255, 255, 255))
            dist_from_center = math.hypot(x_off, y_off)
            offset_x = 0
            offset_y = 0
            if dist_from_center > 1:
                offset_x = int(x_off / dist_from_center * 10)
                offset_y = int(y_off / dist_from_center * 10)
            if label == "Local" and self._drag_target == 'inner':
                continue
            if label == "Local":
                self._draw_active_marker(painter, px + offset_x, py + offset_y)
            else:
                self._draw_material_dot(painter, px + offset_x, py + offset_y, label, color)

        self._draw_hud(painter)

        painter.end()

    def _is_inside_inner(self, dx, dy, inner_px):
        """Check if (dx, dy) is inside the inner field for current geometry."""
        if self._geometry_mode == self.DISC:
            return math.hypot(dx, dy) <= inner_px
        elif self._geometry_mode == self.SQUARE:
            half_s = inner_px * 0.707106781
            return abs(dx) <= half_s and abs(dy) <= half_s
        else:
            v0 = (0.0, inner_px)
            v1 = (-inner_px * 0.8660254, -inner_px * 0.5)
            v2 = (inner_px * 0.8660254, -inner_px * 0.5)
            v01 = (v1[0] - v0[0], v1[1] - v0[1])
            v02 = (v2[0] - v0[0], v2[1] - v0[1])
            v0p = (dx - v0[0], dy - v0[1])
            det = v01[0] * v02[1] - v01[1] * v02[0]
            bw1 = (v0p[0] * v02[1] - v0p[1] * v02[0]) / det
            bw2 = (v01[0] * v0p[1] - v01[1] * v0p[0]) / det
            bw0 = 1.0 - bw1 - bw2
            return bw0 >= 0.0 and bw1 >= 0.0 and bw2 >= 0.0

    def _dist_to_zone(self, dist, outer_px, inner_px, ring_px):
        if dist > outer_px:
            return None
        if dist > ring_px:
            return 'ring'
        if dist > inner_px:
            return 'gap'
        return 'inner'

    def _dist_to_zone_xy(self, dx, dy, dist, outer_px, inner_px, ring_px):
        """Geometry-aware zone detection using x/y offset."""
        if dist > outer_px:
            return None
        if dist > ring_px:
            return 'ring'
        if self._is_inside_inner(dx, dy, inner_px):
            return 'inner'
        if dist > inner_px:
            return 'gap'
        return 'gap'

    def _pick(self, pos, target):
        """Handle a pick operation at ``pos``.

        ``target`` is either ``'ring'`` or ``'inner'`` (or ``None`` to resolve).
        * Ring: updates hue with angle un-wrapping and a dead-zone check.
        * Inner: computes lightness (L) and chroma (C) based on geometry mode.
          Stores the drag point for visual feedback and emits ``clicked(L, C)``.
        """
        w, h = self.width(), self.height()
        cx, cy, sz = self._get_center_and_sz(w, h)
        dx = pos.x() - cx
        dy = cy - pos.y()
        dist = math.sqrt(dx * dx + dy * dy)
        outer_px = sz * self.OUTER_R
        inner_px = sz * self.INNER_R
        ring_px = sz * self.RING_R
        zone = self._dist_to_zone_xy(dx, dy, dist, outer_px, inner_px, ring_px) if target is None else target
        if zone is None:
            return
        if zone == 'ring':
            if dist < inner_px * 0.3:
                return
            hue_r = sz * (self.RING_R + self.OUTER_R) * 0.5
            hue_dot_x = math.cos(self._hue_rad) * hue_r
            hue_dot_y = -math.sin(self._hue_rad) * hue_r
            dist_to_dot = math.hypot(dx - hue_dot_x, dy - hue_dot_y)
            if dist_to_dot < self.MAGNET_RADIUS:
                influence = (1.0 - dist_to_dot / self.MAGNET_RADIUS) * self.MAGNET_STRENGTH
                eff_dx = dx + (hue_dot_x - dx) * influence
                eff_dy = dy + (hue_dot_y - dy) * influence
                raw_hue = math.atan2(eff_dy, eff_dx)
            else:
                raw_hue = math.atan2(dy, dx)
            if self._last_hue is not None:
                delta = raw_hue - self._last_hue
                if delta > math.pi:
                    delta -= 2 * math.pi
                elif delta < -math.pi:
                    delta += 2 * math.pi
                if abs(delta) < 0.008:
                    return
                self._hue_rad += delta
            else:
                self._hue_rad = raw_hue
            self._last_hue = raw_hue
            self.update()
            return
        if zone == 'gap':
            return
        self._last_hue = None
        if self._geometry_mode == self.DISC:
            C = dist / inner_px
            L = (dy / inner_px + 1.0) * 0.5
        elif self._geometry_mode == self.SQUARE:
            half_s = inner_px * 0.707106781
            L = max(0.0, min(1.0, (dy / half_s + 1.0) * 0.5))
            C = abs(dx) / half_s
        else:
            v0 = (0.0, inner_px)
            v1 = (-inner_px * 0.8660254, -inner_px * 0.5)
            v2 = (inner_px * 0.8660254, -inner_px * 0.5)
            v01 = (v1[0] - v0[0], v1[1] - v0[1])
            v02 = (v2[0] - v0[0], v2[1] - v0[1])
            v0p = (dx - v0[0], dy - v0[1])
            det = v01[0] * v02[1] - v01[1] * v02[0]
            bw1 = (v0p[0] * v02[1] - v0p[1] * v02[0]) / det
            bw2 = (v01[0] * v0p[1] - v01[1] * v0p[0]) / det
            bw0 = 1.0 - bw1 - bw2
            L = max(0.0, min(1.0, bw0))
            C = max(0.0, min(1.0, bw1 + bw2))
        L = max(0.0, min(1.0, L))
        C = max(0.0, min(1.0, C))
        self._last_L = L
        self._last_C = C
        self._drag_point = QPoint(pos.x(), pos.y())
        self._info_target = 1.0
        self._hide_timer.stop()
        if not self._info_timer.isActive():
            self._info_timer.start(16)
        self.clicked.emit(float(L), float(C))

    def _resolve_target(self, pos):
        w, h = self.width(), self.height()
        cx, cy, sz = self._get_center_and_sz(w, h)
        dx = pos.x() - cx
        dy = cy - pos.y()
        dist = math.sqrt(dx * dx + dy * dy)
        outer_px = sz * self.OUTER_R
        inner_px = sz * self.INNER_R
        ring_px = sz * self.RING_R
        return self._dist_to_zone_xy(dx, dy, dist, outer_px, inner_px, ring_px)

    def mousePressEvent(self, event):
        try:
            left = event.button() == Qt.MouseButton.LeftButton
        except AttributeError:
            left = event.button() == Qt.LeftButton
        if left:
            self._drag_target = self._resolve_target(event.pos())
            if self._drag_target in ('ring', 'inner'):
                self._pick(event.pos(), self._drag_target)

    def mouseMoveEvent(self, event):
        try:
            drag = event.buttons() & Qt.MouseButton.LeftButton
        except AttributeError:
            drag = event.buttons() & Qt.LeftButton
        if drag and self._drag_target in ('ring', 'inner'):
            self._pick(event.pos(), self._drag_target)

    def mouseReleaseEvent(self, event):
        try:
            left = event.button() == Qt.MouseButton.LeftButton
        except AttributeError:
            left = event.button() == Qt.LeftButton
        if left:
            if self._drag_target == 'ring':
                self._ring_ts = time.monotonic()
                self.clicked.emit(float(self._last_L), float(self._last_C))
            self._drag_point = None
            self._drag_target = None
            self._last_hue = None
            self._hide_timer.start(800)
