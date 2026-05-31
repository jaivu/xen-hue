import ctypes
import ctypes.util
import math
import time
import numpy as np

try:
    from PyQt6.QtWidgets import QOpenGLWidget
    from PyQt6.QtGui import QPainter, QColor, QFont, QPixmap, QImage, QPen
    from PyQt6.QtGui import QOpenGLShader, QOpenGLShaderProgram
    from PyQt6.QtCore import Qt, pyqtSignal
    from PyQt6.QtGui import QPalette
except Exception:
    from PyQt5.QtWidgets import QOpenGLWidget
    from PyQt5.QtGui import QPainter, QColor, QFont, QPixmap, QImage, QPen
    from PyQt5.QtGui import QOpenGLShader, QOpenGLShaderProgram
    from PyQt5.QtCore import Qt, pyqtSignal, QPoint
    from PyQt5.QtGui import QPalette

_GL_LIB = None
for _lib_name in ['libGLESv2.so.2', 'libGLESv2.so', 'libGL.so.1', 'libGL.so']:
    try:
        _p = ctypes.util.find_library(_lib_name)
        _GL_LIB = ctypes.cdll.LoadLibrary(_p) if _p else ctypes.cdll.LoadLibrary(_lib_name)
        if _GL_LIB:
            break
    except Exception:
        _GL_LIB = None

_QUAD_VERTS = np.array([[-1.0, -1.0], [1.0, -1.0], [-1.0, 1.0], [1.0, 1.0]], dtype=np.float32)

if _GL_LIB is not None:
    _GL_LIB.glClearColor.argtypes = [ctypes.c_float] * 4
    _GL_LIB.glClear.argtypes = [ctypes.c_uint]
    _GL_LIB.glDrawArrays.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.c_int]
    _GL_LIB.glEnable.argtypes = [ctypes.c_uint]
    _GL_LIB.glBlendFunc.argtypes = [ctypes.c_uint, ctypes.c_uint]
    _GL_LIB.glBlendEquation.argtypes = [ctypes.c_uint]

_GL_COLOR_BUFFER_BIT = 0x00004000
_GL_TRIANGLE_STRIP = 0x0005
_GL_BLEND = 0x0BE2
_GL_SRC_ALPHA = 0x0302
_GL_ONE_MINUS_SRC_ALPHA = 0x0303
_GL_FUNC_ADD = 0x8006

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
uniform vec3 u_bg;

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

vec3 oklch_to_srgb(float L, float C, float hue) {
    float a = C * cos(hue);
    float bv = C * sin(hue);
    vec3 lin = oklab_to_linear_srgb(vec3(L, a, bv));
    if (u_p3 > 0.5) { lin = linear_srgb_to_p3(lin); }
    vec3 c = clamp(lin, 0.0, 1.0);  // Clamp out‑of‑gamut colors; no longer snap to gray
    return vec3(srgb_gamma(c.r), srgb_gamma(c.g), srgb_gamma(c.b));
}

void main() {
    vec2 uv = gl_FragCoord.xy / u_res;
    float sz = min(u_res.x, u_res.y);
    vec2 cent = (gl_FragCoord.xy - u_res * 0.5) / (sz * 0.5);
    float r = length(cent);
    float inner_r = 0.85;
    float ring_r = 0.88;
    float outer_r = 1.0;
    if (r > outer_r) {
        gl_FragColor = vec4(u_bg, 1.0);
        return;
    }
    if (r > ring_r) {
        float hue = atan(cent.y, cent.x);
        gl_FragColor = vec4(oklch_to_srgb(0.65, u_cmax, hue), 1.0);
        return;
    }
    if (r > inner_r) {
        gl_FragColor = vec4(u_bg, 1.0);
        return;
    }
    float L = (cent.y / inner_r + 1.0) * 0.5;
    float C = (r / inner_r) * u_cmax;
    L = clamp(L, 0.0, 1.0);
    C = clamp(C, 0.0, u_cmax);
    gl_FragColor = vec4(oklch_to_srgb(L, C, u_hue), 1.0);
}
"""

_MARKER_INFO = [
    ("Local", (255, 255, 255)),
    ("Key", (255, 215, 60)),
    ("Shadow", (80, 160, 255)),
    ("Bounce", (200, 130, 255)),
]


class OKLCHWheel(QOpenGLWidget):
    """GPU-accelerated OKLCH hue ring with inner lightness/chroma picker.

    Emits ``clicked(L, C)`` when the inner area is selected. The hue
    indicator dot is drawn on the ring and can be dragged; hue updates are
    emitted via the ``_pick`` logic which un-wraps the angle to avoid jumps.
    """
    clicked = pyqtSignal(float, float)

    C_MAX_SRGB = 0.37
    C_MAX_P3 = 0.50
    INNER_R = 0.85
    RING_R = 0.88

    def __init__(self, parent=None):
        super().__init__(parent)
        self._hue_rad = 0.0
        self._use_p3 = False
        self._markers = {}
        self._program = None
        self._gl_ok = False
        self._fallback_pix = None
        self._drag_target = None
        self._last_hue = None
        self._last_L = 0.5
        self._last_C = 0.5
        self._ring_ts = 0.0
        # point currently under mouse when dragging inside the inner circle
        self._drag_point: QPoint | None = None
        self._bg_color = self.palette().color(QPalette.Window)
        self.setMinimumSize(260, 280)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)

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

    def set_markers(self, markers):
        """Update the marker dictionary and refresh the wheel.

        ``markers`` maps a label to a tuple ``(L_norm, C_norm, hue?)`` where the
        optional hue overrides the global hue for that marker.
        """
        if markers == self._markers:
            return
        self._markers = markers
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update()

    def initializeGL(self):
        self._program = None
        self._gl_ok = False
        if _GL_LIB is None:
            return
        prog = QOpenGLShaderProgram(self)
        if not prog.addShaderFromSourceCode(QOpenGLShader.Vertex, _VERT_ES):
            return
        if not prog.addShaderFromSourceCode(QOpenGLShader.Fragment, _FRAG_ES):
            return
        if not prog.link():
            return
        self._program = prog
        self._gl_ok = True

    def paintGL(self):
        if not self._gl_ok:
            return
        w, h = self.width(), self.height()
        if w < 2 or h < 2:
            return
        bg = self._bg_color
        _GL_LIB.glClearColor(bg.redF(), bg.greenF(), bg.blueF(), 1.0)
        _GL_LIB.glClear(_GL_COLOR_BUFFER_BIT)
        p = self._program
        if p is None:
            return
        p.bind()
        p.setUniformValue("u_res", float(w), float(h))
        p.setUniformValue("u_hue", float(self._hue_rad))
        p.setUniformValue("u_cmax", float(self.C_MAX))
        p.setUniformValue("u_p3", 1.0 if self._use_p3 else 0.0)
        p.setUniformValue("u_bg", bg.redF(), bg.greenF(), bg.blueF())
        p.enableAttributeArray("a_pos")
        p.setAttributeArray("a_pos", _QUAD_VERTS)
        _GL_LIB.glDrawArrays(_GL_TRIANGLE_STRIP, 0, 4)
        p.disableAttributeArray("a_pos")
        p.release()

    def _get_center_and_sz(self, w, h):
        return w * 0.5, h * 0.5, min(w, h) * 0.5

    def paintEvent(self, event):
        """Paint Qt overlay (markers, hue dot) over the OpenGL render.

        If the OpenGL shader is unavailable we fall back to a solid dark
        background. The hue indicator dot is drawn at the current hue angle.
        Added visual guides for the inner L/C area: concentric circles for
        chroma levels, horizontal lines for lightness levels, a crosshair at
        the current drag point, and live L/C/H values.
        """
        if self._gl_ok:
            super().paintEvent(event)
        painter = QPainter(self)
        w, h = self.width(), self.height()
        if not self._gl_ok:
            painter.fillRect(0, 0, w, h, self._bg_color)
        cx, cy, sz = self._get_center_and_sz(w, h)
        inner_px = sz * self.INNER_R
        # ==================== Visual guides ====================
        # Concentric circles (chroma levels)
        guide_pen = QPen(QColor(255, 255, 255, 30))
        painter.setPen(guide_pen)
        for f in [0.2, 0.4, 0.6, 0.8, 1.0]:
            radius = inner_px * f
            painter.drawEllipse(int(cx - radius), int(cy - radius), int(2 * radius), int(2 * radius))
        # Crosshair at current drag point (if any)
        if self._drag_point is not None:
            cp = self._drag_point
            cross_pen = QPen(QColor(255, 255, 255, 180))
            cross_pen.setWidth(1)
            painter.setPen(cross_pen)
            painter.drawLine(int(cp.x()) - 6, int(cp.y()), int(cp.x()) + 6, int(cp.y()))
            painter.drawLine(int(cp.x()), int(cp.y()) - 6, int(cp.x()), int(cp.y()) + 6)
            # Live values
            L = (cy - cp.y()) / inner_px * 0.5 + 0.5
            C = (math.hypot(cp.x() - cx, cp.y() - cy)) / inner_px
            L = max(0.0, min(1.0, L))
            C = max(0.0, min(1.0, C))
            hue_deg = (self._hue_rad % (2 * math.pi)) * 180 / math.pi
            txt = f"L:{L:.2f} C:{C:.2f} H:{hue_deg:.0f}°"
            painter.setPen(QColor(255, 255, 255))
            painter.drawText(int(cp.x()) + 8, int(cp.y()) - 8, txt)
        # ==================== Existing UI ====================
        # Hue indicator dot on ring
        mid_r = sz * (self.INNER_R + self.RING_R) * 0.5
        dx = math.cos(self._hue_rad) * mid_r
        dy = -math.sin(self._hue_rad) * mid_r
        painter.setPen(QColor(255, 255, 255))
        painter.setBrush(QColor(255, 255, 255, 220))
        painter.drawEllipse(int(cx + dx) - 4, int(cy + dy) - 4, 8, 8)
        # Markers (radial C + vertical L)
        for label, marker in self._markers.items():
            L_norm, C_norm = marker[0], marker[1]
            hue = marker[2] if len(marker) >= 3 else self._hue_rad
            r = C_norm * inner_px
            y_off = (1.0 - L_norm * 2) * inner_px
            x_off_sq = max(0.0, r * r - y_off * y_off)
            x_off = math.sqrt(x_off_sq)
            if abs(hue) > 1.5708:
                x_off = -x_off
            px, py = int(cx + x_off), int(cy + y_off)
            color = next((c for lbl, c in _MARKER_INFO if lbl == label), (255, 255, 255))
            painter.setPen(QColor(0, 0, 0, 200))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(px - 8, py - 8, 16, 16)
            painter.setPen(QColor(*color))
            painter.setBrush(QColor(*color, 220))
            painter.drawEllipse(px - 5, py - 5, 10, 10)
            painter.setPen(QColor(*color))
            font = QFont()
            font.setPixelSize(9)
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(px + 10, py + 4, label)
        painter.end()

    def _dist_to_zone(self, dist, outer_px, inner_px, ring_px):
        if dist > outer_px:
            return None
        if dist > ring_px:
            return 'ring'
        if dist > inner_px:
            return 'gap'
        return 'inner'

    def _pick(self, pos, target):
        """Handle a pick operation at ``pos``.

        ``target`` is either ``'ring'`` or ``'inner'`` (or ``None`` to resolve).
        * Ring: updates hue with angle un‑wrapping and a dead‑zone check.
        * Inner: computes lightness (L) and chroma (C) based on the radial
          position, stores the drag point for visual feedback and emits
          ``clicked(L, C)``.
        """
        w, h = self.width(), self.height()
        cx, cy, sz = self._get_center_and_sz(w, h)
        dx = pos.x() - cx
        dy = cy - pos.y()
        dist = math.sqrt(dx * dx + dy * dy)
        outer_px = sz * 1.0
        inner_px = sz * self.INNER_R
        ring_px = sz * self.RING_R
        zone = self._dist_to_zone(dist, outer_px, inner_px, ring_px) if target is None else target
        if zone is None:
            return
        if zone == 'ring':
            if dist < inner_px * 0.3:
                return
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
        # inner: radial C
        self._last_hue = None
        C = dist / inner_px
        L = (dy / inner_px + 1.0) * 0.5
        L = max(0.0, min(1.0, L))
        C = max(0.0, min(1.0, C))
        self._last_L = L
        self._last_C = C
        # Store point for crosshair visual guide
        self._drag_point = QPoint(pos.x(), pos.y())
        self.clicked.emit(float(L), float(C))

    def _resolve_target(self, pos):
        w, h = self.width(), self.height()
        cx, cy, sz = self._get_center_and_sz(w, h)
        dx = pos.x() - cx
        dy = cy - pos.y()
        dist = math.sqrt(dx * dx + dy * dy)
        outer_px = sz * 1.0
        inner_px = sz * self.INNER_R
        ring_px = sz * self.RING_R
        return self._dist_to_zone(dist, outer_px, inner_px, ring_px)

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
        

