"""OKLCH color picker — Amplo-style, QPainter rendering, no OpenGL.

Performance: inline fast OKLCH→sRGB, precomputed cos/sin, no gamut
binary search, cached QImage with kept-alive bytearray, 1-row hue strip.
"""

import math
import time as _time

try:
    from PyQt6.QtWidgets import (
        QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
        QSizePolicy, QPushButton,
    )
    from PyQt6.QtGui import QPainter, QColor, QPen, QImage, QDoubleValidator, QPolygonF
    from PyQt6.QtCore import pyqtSignal, Qt, QRect, QPointF
    _QT6 = True
except Exception:
    from PyQt5.QtWidgets import (
        QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
        QSizePolicy, QPushButton,
    )
    from PyQt5.QtGui import QPainter, QColor, QPen, QImage, QDoubleValidator, QPolygonF
    from PyQt5.QtCore import pyqtSignal, Qt, QRect, QPointF
    _QT6 = False

from ...compute.color_kernel import rgb_to_oklch as _rgb_to_oklch
from ...anim_prof import anim as _anim
from ...frame_prof import fprof as _fprof, _widget_id

# ═══════════════════════════════════════════════════════════════════
# CONSTANTS
# ═══════════════════════════════════════════════════════════════════

_TWO_PI = 2.0 * math.pi
_C_MAX_SRGB = 0.37
_C_MAX_P3 = 0.47
_HUE_SLIDER_HEIGHT = 20
_AREA_MIN_H = 180

_INPUT_STYLE = (
    "QLineEdit {"
    "  background: #343F44; color: #D3C6AA; border: 1px solid #475258;"
    "  border-radius: 3px; padding: 1px 4px; font-size: 10px;"
    "  selection-background-color: #3D484D;"
    "}"
    "QLineEdit:focus { border: 1px solid #A7C080; }"
)
_LABEL_STYLE = "font-size: 9px; color: #9DA9A0; font-weight: bold;"

# ═══════════════════════════════════════════════════════════════════
# FAST OKLCH → sRGB (inlined, no gamut binary search)
# ═══════════════════════════════════════════════════════════════════

# OKLab → linear sRGB matrix rows (pre-extracted)
_M11 =  4.0767416621; _M12 = -3.3077115913; _M13 =  0.2309699292
_M21 = -1.2684380046; _M22 =  2.6097574011; _M23 = -0.3413193965
_M31 = -0.0041960863; _M32 = -0.7034186147; _M33 =  1.7076147010

# OKLCH → OKLab projection coefficients
_C1 =  0.3963377774; _C2 =  0.2158037573
_C3 = -0.1055613458; _C4 = -0.0638541728
_C5 = -0.0894841775; _C6 = -1.2914855480

_INV_GAMMA_LIMIT = 0.0031308
_LIN_THRESHOLD = 0.04045
_LIN_A = 1.0 / 12.92
_LIN_B = 1.0 / 1.055
_LIN_C = 2.4


def _linear_to_srgb(c):
    """Fast linear→sRGB gamma. Branchless where possible."""
    if c <= 0.0:
        return 0.0
    if c >= 1.0:
        return 1.0
    if c <= _INV_GAMMA_LIMIT:
        return 12.92 * c
    return 1.055 * (c ** (1.0 / 2.4)) - 0.055


def _oklch_to_srgb_fast(L, C, cos_h, sin_h):
    """Inline OKLCH→sRGB with precomputed cos/sin. No gamut projection, just clamp."""
    a = C * cos_h
    b = C * sin_h
    l_ = L + _C1 * a + _C2 * b
    m_ = L + _C3 * a + _C4 * b
    s_ = L + _C5 * a + _C6 * b
    l3 = l_ * l_ * l_
    m3 = m_ * m_ * m_
    s3 = s_ * s_ * s_
    r_lin = _M11 * l3 + _M12 * m3 + _M13 * s3
    g_lin = _M21 * l3 + _M22 * m3 + _M23 * s3
    b_lin = _M31 * l3 + _M32 * m3 + _M33 * s3
    return (
        max(0, min(255, int(_linear_to_srgb(r_lin) * 255 + 0.5))),
        max(0, min(255, int(_linear_to_srgb(g_lin) * 255 + 0.5))),
        max(0, min(255, int(_linear_to_srgb(b_lin) * 255 + 0.5))),
    )


def _oklch_to_linear_p3_fast(L, C, cos_h, sin_h):
    """OKLCH → linear Display P3 (unclamped). Inlined for speed."""
    a = C * cos_h
    b = C * sin_h
    l_ = L + _C1 * a + _C2 * b
    m_ = L + _C3 * a + _C4 * b
    s_ = L + _C5 * a + _C6 * b
    l3 = l_ * l_ * l_
    m3 = m_ * m_ * m_
    s3 = s_ * s_ * s_
    r_lin = _M11 * l3 + _M12 * m3 + _M13 * s3
    g_lin = _M21 * l3 + _M22 * m3 + _M23 * s3
    b_lin = _M31 * l3 + _M32 * m3 + _M33 * s3
    return (
        0.822461 * r_lin + 0.177538 * g_lin,
        0.033194 * r_lin + 0.966805 * g_lin,
        0.017083 * r_lin - 0.120389 * g_lin + 1.103306 * b_lin,
    )


def _oklch_to_display_p3_fast(L, C, cos_h, sin_h):
    """OKLCH → sRGB-gamma Display P3 (clamped to [0,255]).
    Converts via linear P3 → linear sRGB → sRGB gamma.
    P3 colors outside sRGB appear as their closest sRGB approximation.
    """
    rp, gp, bp = _oklch_to_linear_p3_fast(L, C, cos_h, sin_h)
    r = max(0.0, min(1.0, rp))
    g = max(0.0, min(1.0, gp))
    b = max(0.0, min(1.0, bp))
    return (
        max(0, min(255, int(_linear_to_srgb(r) * 255 + 0.5))),
        max(0, min(255, int(_linear_to_srgb(g) * 255 + 0.5))),
        max(0, min(255, int(_linear_to_srgb(b) * 255 + 0.5))),
    )


def _srgb_max_chroma(L, h):
    """Binary search for max chroma inside sRGB gamut at (L, h).
    Uses inline OKLCH→linear sRGB for speed (no function call overhead).
    """
    cos_h = math.cos(h)
    sin_h = math.sin(h)
    a0 = 0.0
    b0 = 0.0
    l_ = L + _C1 * a0 + _C2 * b0
    m_ = L + _C3 * a0 + _C4 * b0
    s_ = L + _C5 * a0 + _C6 * b0
    l3 = l_ * l_ * l_
    m3 = m_ * m_ * m_
    s3 = s_ * s_ * s_
    r0 = _M11 * l3 + _M12 * m3 + _M13 * s3
    g0 = _M21 * l3 + _M22 * m3 + _M23 * s3
    b0 = _M31 * l3 + _M32 * m3 + _M33 * s3
    if r0 < -1e-6 or r0 > 1.000001 or g0 < -1e-6 or g0 > 1.000001 or b0 < -1e-6 or b0 > 1.000001:
        return 0.0
    lo, hi = 0.0, 0.5
    for _ in range(30):
        mid = (lo + hi) * 0.5
        a = mid * cos_h
        b = mid * sin_h
        l_ = L + _C1 * a + _C2 * b
        m_ = L + _C3 * a + _C4 * b
        s_ = L + _C5 * a + _C6 * b
        l3 = l_ * l_ * l_
        m3 = m_ * m_ * m_
        s3 = s_ * s_ * s_
        r = _M11 * l3 + _M12 * m3 + _M13 * s3
        g = _M21 * l3 + _M22 * m3 + _M23 * s3
        b_ = _M31 * l3 + _M32 * m3 + _M33 * s3
        if -1e-6 <= r <= 1.000001 and -1e-6 <= g <= 1.000001 and -1e-6 <= b_ <= 1.000001:
            lo = mid
        else:
            hi = mid
    return lo


# ═══════════════════════════════════════════════════════════════════
# 1. OKLCH COLOR STATE
# ═══════════════════════════════════════════════════════════════════

class OklchColorState:
    """Internal OKLCH color state."""
    __slots__ = ('L', 'C', 'H', 'A', 'c_max', 'p3_mode')

    def __init__(self, L=0.65, C=0.15, H=0.0, A=1.0, c_max=_C_MAX_SRGB):
        self.L = max(0.0, min(1.0, L))
        self.C = max(0.0, min(c_max, C))
        self.H = H % _TWO_PI
        self.A = max(0.0, min(1.0, A))
        self.c_max = c_max
        self.p3_mode = False

    def to_hex(self):
        cos_h = math.cos(self.H)
        sin_h = math.sin(self.H)
        r, g, b = _oklch_to_srgb_fast(self.L, self.C, cos_h, sin_h)
        return "#{:02x}{:02x}{:02x}".format(r, g, b)

    def to_hue_deg(self):
        return math.degrees(self.H)

    def clone(self):
        c = OklchColorState(self.L, self.C, self.H, self.A, self.c_max)
        c.p3_mode = self.p3_mode
        return c

    @classmethod
    def from_rgb(cls, r, g, b, A=1.0):
        L, H, C = _rgb_to_oklch(r, g, b)
        return cls(L, C, H, A)

    @classmethod
    def from_hex(cls, hex_str, A=1.0):
        h = hex_str.lstrip('#')
        if len(h) == 3:
            h = h[0]*2 + h[1]*2 + h[2]*2
        if len(h) != 6:
            return cls()
        try:
            r = int(h[0:2], 16) / 255.0
            g = int(h[2:4], 16) / 255.0
            b = int(h[4:6], 16) / 255.0
            return cls.from_rgb(r, g, b, A)
        except Exception:
            return cls()


# ═══════════════════════════════════════════════════════════════════
# 2. GRADIENT RENDERER
# ═══════════════════════════════════════════════════════════════════

class OklchGradientRenderer:
    """Generates QImage gradients. All static, stateless."""

    @staticmethod
    def render_area(hue_rad, width, height, c_max=_C_MAX_SRGB, p3_mode=False):
        """C×L area for fixed hue. X=C, Y=L (top=light).
        When p3_mode=True, renders Display P3 (wider gamut, clamped to sRGB for display).
        """
        if width < 1 or height < 1:
            return QImage(), None
        try:
            fmt = QImage.Format.Format_RGB888
        except AttributeError:
            fmt = QImage.Format.Format_RGB888

        cos_h = math.cos(hue_rad)
        sin_h = math.sin(hue_rad)
        inv_w = 1.0 / max(width - 1, 1)
        inv_h = 1.0 / max(height - 1, 1)
        stride = width * 3
        data = bytearray(stride * height)

        _convert = _oklch_to_display_p3_fast if p3_mode else _oklch_to_srgb_fast

        for y in range(height):
            L = 1.0 - y * inv_h
            row_off = y * stride
            for x in range(width):
                C = x * inv_w * c_max
                ri, gi, bi = _convert(L, C, cos_h, sin_h)
                off = row_off + x * 3
                data[off] = ri
                data[off + 1] = gi
                data[off + 2] = bi

        img = QImage(bytes(data), width, height, stride, fmt)
        return img.copy(), data

    @staticmethod
    def render_hue_strip(width):
        """1-row hue rainbow. Caller draws scaled."""
        if width < 1:
            return QImage(), None
        try:
            fmt = QImage.Format.Format_RGB888
        except AttributeError:
            fmt = QImage.Format.Format_RGB888

        inv_w = 1.0 / max(width - 1, 1)
        data = bytearray(width * 3)
        for x in range(width):
            h = x * inv_w * _TWO_PI
            cos_h = math.cos(h)
            sin_h = math.sin(h)
            ri, gi, bi = _oklch_to_srgb_fast(0.65, 0.15, cos_h, sin_h)
            off = x * 3
            data[off] = ri
            data[off + 1] = gi
            data[off + 2] = bi

        img = QImage(bytes(data), width, 1, width * 3, fmt)
        return img.copy(), data


# ═══════════════════════════════════════════════════════════════════
# 3a. OKLCH AREA WIDGET
# ═══════════════════════════════════════════════════════════════════

class OklchAreaWidget(QWidget):
    """2D color area: X=Chroma, Y=Lightness for a fixed hue."""

    colorPicked = pyqtSignal(float, float)  # L, C
    pickStarted = pyqtSignal()
    pickEnded = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._hue_rad = 0.0
        self._c_max = _C_MAX_SRGB
        self._cursor_L = 0.65
        self._cursor_C = 0.15
        self._gradient_img = None
        self._gradient_data = None  # keep bytearray alive
        self._dragging = False
        self._p3_mode = False
        self._srgb_boundary = None  # cached list of (x_frac, L) for current hue
        self._boundary_hue = None   # hue at which boundary was computed
        self.setMinimumHeight(_AREA_MIN_H)
        self.setMinimumWidth(120)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)

    def set_hue(self, hue_rad):
        if abs(hue_rad - self._hue_rad) < 0.002 and self._gradient_img is not None:
            return
        self._hue_rad = hue_rad
        self._gradient_img = None
        self._srgb_boundary = None  # invalidate boundary cache
        self.update()

    def set_c_max(self, c_max):
        if abs(c_max - self._c_max) < 0.001:
            return
        self._c_max = c_max
        self._gradient_img = None
        self.update()

    def set_p3_mode(self, enabled):
        if enabled == self._p3_mode:
            return
        self._p3_mode = enabled
        self._c_max = _C_MAX_P3 if enabled else _C_MAX_SRGB
        self._gradient_img = None
        self._srgb_boundary = None
        self.update()

    def set_cursor(self, L, C):
        self._cursor_L = max(0.0, min(1.0, L))
        self._cursor_C = max(0.0, min(self._c_max, C))
        self.update()

    def _ensure_gradient(self):
        if self._gradient_img is not None:
            return
        w, h = self.width(), self.height()
        if w < 1 or h < 1:
            return
        rw = min(w, 128)
        rh = min(h, 128)
        self._gradient_img, self._gradient_data = OklchGradientRenderer.render_area(
            self._hue_rad, rw, rh, self._c_max, self._p3_mode
        )

    def _ensure_srgb_boundary(self):
        """Compute sRGB boundary curve for current hue. Cached per hue."""
        if self._srgb_boundary is not None and self._boundary_hue == self._hue_rad:
            return
        steps = 32
        inv_steps = 1.0 / steps
        curve = []
        for i in range(steps + 1):
            L = i * inv_steps
            max_c = _srgb_max_chroma(L, self._hue_rad)
            x_frac = max_c / max(self._c_max, 0.001)
            curve.append((x_frac, L))
        self._srgb_boundary = curve
        self._boundary_hue = self._hue_rad

    def paintEvent(self, event):
        try:
            _pt0 = _time.perf_counter()
            self._ensure_gradient()
            painter = QPainter(self)
            w, h = self.width(), self.height()

            if self._gradient_img is not None and not self._gradient_img.isNull():
                painter.drawImage(QRect(0, 0, w, h), self._gradient_img)
            else:
                painter.fillRect(0, 0, w, h, QColor(50, 50, 50))

                    # ── Draw sRGB gamut boundary in P3 mode ──
            if self._p3_mode:
                self._ensure_srgb_boundary()
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                pen = QPen(QColor(255, 255, 255, 153), 1.5)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                points = []
                for x_frac, L in self._srgb_boundary:
                    px = x_frac * w
                    py = (1.0 - L) * h
                    points.append(QPointF(px, py))
                if len(points) >= 2:
                    polygon = QPolygonF(points)
                    painter.drawPolyline(polygon)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)

                    # ── Cursor ──
            cx = self._cursor_C / max(self._c_max, 0.001) * w
            cy = (1.0 - self._cursor_L) * h
            cx_i, cy_i = int(cx), int(cy)

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, 200))
            painter.drawEllipse(cx_i - 8, cy_i - 8, 16, 16)
            painter.setPen(QPen(QColor(255, 255, 255, 230), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(cx_i - 7, cy_i - 7, 14, 14)

            painter.setPen(QPen(QColor(71, 82, 88), 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(0, 0, w - 1, h - 1)
            painter.end()
            _dt_ms = (_time.perf_counter() - _pt0) * 1000
            _anim.end_paint("OklchAreaWidget", _dt_ms)
            _fprof.record_paint(_widget_id(self), _dt_ms, self)

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def _pos_to_LC(self, pos):
        w, h = max(self.width(), 1), max(self.height(), 1)
        u = max(0.0, min(1.0, pos.x() / w))
        v = max(0.0, min(1.0, pos.y() / h))
        return 1.0 - v, u * self._c_max

    def mousePressEvent(self, event):
        try:
            try:
                is_left = event.button() == Qt.MouseButton.LeftButton
            except AttributeError:
                is_left = event.button() == Qt.MouseButton.LeftButton
            if is_left:
                self._dragging = True
                self.pickStarted.emit()
                L, C = self._pos_to_LC(event.pos())
                self._cursor_L = L
                self._cursor_C = C
                self.colorPicked.emit(L, C)
                self.update()

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def mouseMoveEvent(self, event):
        try:
            try:
                is_dragging = event.buttons() & Qt.MouseButton.LeftButton
            except AttributeError:
                is_dragging = event.buttons() & Qt.MouseButton.LeftButton
            if is_dragging and self._dragging:
                L, C = self._pos_to_LC(event.pos())
                self._cursor_L = L
                self._cursor_C = C
                self.colorPicked.emit(L, C)
                self.update()

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def mouseReleaseEvent(self, event):
        try:
            if self._dragging:
                self._dragging = False
                self.pickEnded.emit()


        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
# ═══════════════════════════════════════════════════════════════════
# 3b. OKLCH HUE SLIDER
# ═══════════════════════════════════════════════════════════════════

class OklchHueSlider(QWidget):
    """Horizontal hue slider 0–360 degrees."""

    hueChanged = pyqtSignal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._hue_rad = 0.0
        self._strip_img = None
        self._strip_data = None
        self._dragging = False
        self.setFixedHeight(_HUE_SLIDER_HEIGHT)
        self.setMinimumWidth(80)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)

    def set_hue(self, hue_rad):
        h = hue_rad % _TWO_PI
        if abs(h - self._hue_rad) < 0.002 and self._strip_img is not None:
            return
        self._hue_rad = h
        self.update()

    def _ensure_strip(self):
        if self._strip_img is not None:
            return
        w = self.width()
        if w < 1:
            return
        rw = min(w, 256)
        self._strip_img, self._strip_data = OklchGradientRenderer.render_hue_strip(rw)

    def paintEvent(self, event):
        try:
            _pt0 = _time.perf_counter()
            self._ensure_strip()
            painter = QPainter(self)
            w, h = self.width(), self.height()

            if self._strip_img is not None and not self._strip_img.isNull():
                painter.drawImage(QRect(0, 0, w, h), self._strip_img)
            else:
                painter.fillRect(0, 0, w, h, QColor(80, 80, 80))

            t = max(0.0, min(1.0, self._hue_rad / _TWO_PI))
            pos_x = int(t * w)

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, 200))
            painter.drawEllipse(pos_x - 7, h // 2 - 7, 14, 14)
            painter.setPen(QPen(QColor(255, 255, 255), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(pos_x - 6, h // 2 - 6, 12, 12)

            painter.setPen(QPen(QColor(71, 82, 88), 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(0, 0, w - 1, h - 1)
            painter.end()
            _dt_ms = (_time.perf_counter() - _pt0) * 1000
            _anim.end_paint("OklchHueSlider", _dt_ms)
            _fprof.record_paint(_widget_id(self), _dt_ms, self)

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def _pick_from_x(self, x):
        w = max(self.width(), 1)
        self._hue_rad = max(0.0, min(1.0, x / w)) * _TWO_PI
        self.hueChanged.emit(self._hue_rad)
        self.update()

    def mousePressEvent(self, event):
        try:
            try:
                is_left = event.button() == Qt.MouseButton.LeftButton
            except AttributeError:
                is_left = event.button() == Qt.MouseButton.LeftButton
            if is_left:
                self._dragging = True
                self._pick_from_x(event.pos().x())

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def mouseMoveEvent(self, event):
        try:
            try:
                is_dragging = event.buttons() & Qt.MouseButton.LeftButton
            except AttributeError:
                is_dragging = event.buttons() & Qt.MouseButton.LeftButton
            if is_dragging and self._dragging:
                self._pick_from_x(event.pos().x())

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def mouseReleaseEvent(self, event):
        try:
            self._dragging = False


        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
# ═══════════════════════════════════════════════════════════════════
# 4. OKLCH PICKER — container with inputs, full sync
# ═══════════════════════════════════════════════════════════════════

class OklchPicker(QWidget):
    """Amplo-style OKLCH color picker. Area + Hue slider + HEX/L/C/H/A inputs."""

    colorChanged = pyqtSignal(float, float, float, float)  # L, C, H_rad, A
    pickStarted = pyqtSignal()
    pickEnded = pyqtSignal()  # emitted when area drag finishes

    def __init__(self, parent=None):
        super().__init__(parent)
        self._state = OklchColorState()
        self._updating = False
        self._area_dragging = False
        self._build_ui()
        self._sync_inputs()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)

        # P3 gamut toggle — above the picker
        self._p3_btn = QPushButton("P3")
        self._p3_btn.setCheckable(True)
        self._p3_btn.setFixedWidth(28)
        self._p3_btn.setFixedHeight(16)
        self._p3_btn.setStyleSheet(
            "QPushButton { font-size: 9px; font-weight: bold; padding: 0px;"
            " background: #343F44; color: #9DA9A0; border: 1px solid #475258; border-radius: 3px; }"
            "QPushButton:checked { background: #3D484D; color: #D3C6AA; border-color: #A7C080; }"
            "QPushButton:hover { background: #3D484D; color: #D3C6AA; }"
        )
        self._p3_btn.clicked.connect(self._on_p3_toggle)
        layout.addWidget(self._p3_btn, 0)

        self._area = OklchAreaWidget(self)
        self._area.colorPicked.connect(self._on_area_pick)
        self._area.pickStarted.connect(self._on_pick_started)
        self._area.pickEnded.connect(self._on_pick_ended)
        layout.addWidget(self._area, 1)

        self._hue_slider = OklchHueSlider(self)
        self._hue_slider.hueChanged.connect(self._on_hue_change)
        layout.addWidget(self._hue_slider, 0)

        input_row = QHBoxLayout()
        input_row.setSpacing(4)

        hex_lbl = QLabel("HEX")
        hex_lbl.setStyleSheet(_LABEL_STYLE)
        hex_lbl.setFixedWidth(28)
        input_row.addWidget(hex_lbl)
        self._hex_input = QLineEdit()
        self._hex_input.setStyleSheet(_INPUT_STYLE)
        self._hex_input.setFixedWidth(68)
        self._hex_input.setMaxLength(7)
        self._hex_input.returnPressed.connect(self._on_hex_edit)
        self._hex_input.editingFinished.connect(self._on_hex_edit)
        input_row.addWidget(self._hex_input)

        input_row.addSpacing(6)

        for label_text, attr, width in [("L", "_L_input", 42), ("C", "_C_input", 42), ("H", "_H_input", 42)]:
            lbl = QLabel(label_text)
            lbl.setStyleSheet(_LABEL_STYLE)
            lbl.setFixedWidth(12)
            input_row.addWidget(lbl)
            le = QLineEdit()
            le.setStyleSheet(_INPUT_STYLE)
            le.setFixedWidth(width)
            le.setValidator(QDoubleValidator(0.0, 999.0, 2))
            le.returnPressed.connect(self._on_numeric_edit)
            le.editingFinished.connect(self._on_numeric_edit)
            setattr(self, attr, le)
            input_row.addWidget(le)

        input_row.addSpacing(6)

        a_lbl = QLabel("A")
        a_lbl.setStyleSheet(_LABEL_STYLE)
        a_lbl.setFixedWidth(12)
        input_row.addWidget(a_lbl)
        self._A_input = QLineEdit()
        self._A_input.setStyleSheet(_INPUT_STYLE)
        self._A_input.setFixedWidth(38)
        self._A_input.setValidator(QDoubleValidator(0.0, 100.0, 1))
        self._A_input.returnPressed.connect(self._on_alpha_edit)
        self._A_input.editingFinished.connect(self._on_alpha_edit)
        input_row.addWidget(self._A_input)
        pct_lbl = QLabel("%")
        pct_lbl.setStyleSheet(_LABEL_STYLE)
        input_row.addWidget(pct_lbl)

        input_row.addStretch()
        layout.addLayout(input_row, 0)

    def _sync_inputs(self):
        if self._updating:
            return
        self._updating = True
        try:
            self._hex_input.setText(self._state.to_hex())
            self._L_input.setText(f"{self._state.L:.2f}")
            self._C_input.setText(f"{self._state.C:.3f}")
            self._H_input.setText(f"{self._state.to_hue_deg():.1f}")
            self._A_input.setText(f"{self._state.A * 100:.1f}")
        finally:
            self._updating = False

    def _on_pick_started(self):
        self._area_dragging = True
        self.pickStarted.emit()

    def _on_pick_ended(self):
        self._area_dragging = False
        self._sync_inputs()
        self.pickEnded.emit()

    def _on_area_pick(self, L, C):
        if self._updating:
            return
        self._state.L = L
        self._state.C = C
        if not self._area_dragging:
            self._sync_inputs()
        self.colorChanged.emit(self._state.L, self._state.C, self._state.H, self._state.A)

    def _on_hue_change(self, hue_rad):
        if self._updating:
            return
        self._state.H = hue_rad
        self._area.set_hue(hue_rad)
        self._sync_inputs()
        self.colorChanged.emit(self._state.L, self._state.C, self._state.H, self._state.A)

    def _on_hex_edit(self):
        if self._updating:
            return
        text = self._hex_input.text().strip()
        if not text.startswith('#'):
            text = '#' + text
        if len(text) < 4 or len(text) > 7:
            return
        self._state = OklchColorState.from_hex(text, self._state.A)
        self._area.set_hue(self._state.H)
        self._area.set_cursor(self._state.L, self._state.C)
        self._area.set_c_max(self._state.c_max)
        self._hue_slider.set_hue(self._state.H)
        self._sync_inputs()
        self.colorChanged.emit(self._state.L, self._state.C, self._state.H, self._state.A)

    def _on_numeric_edit(self):
        if self._updating:
            return
        try:
            L = float(self._L_input.text())
            C = float(self._C_input.text())
            H_deg = float(self._H_input.text())
            self._state.L = max(0.0, min(1.0, L))
            self._state.C = max(0.0, min(self._state.c_max, C))
            self._state.H = math.radians(H_deg) % _TWO_PI
            self._area.set_hue(self._state.H)
            self._area.set_cursor(self._state.L, self._state.C)
            self._area.set_c_max(self._state.c_max)
            self._hue_slider.set_hue(self._state.H)
            self._sync_inputs()
            self.colorChanged.emit(self._state.L, self._state.C, self._state.H, self._state.A)
        except (ValueError, ZeroDivisionError):
            pass

    def _on_alpha_edit(self):
        if self._updating:
            return
        try:
            a_pct = float(self._A_input.text())
            self._state.A = max(0.0, min(1.0, a_pct / 100.0))
            self._sync_inputs()
            self.colorChanged.emit(self._state.L, self._state.C, self._state.H, self._state.A)
        except (ValueError, ZeroDivisionError):
            pass

    def _on_p3_toggle(self, checked):
        self.set_p3_mode(checked)

    def set_p3_mode(self, enabled):
        self._state.p3_mode = enabled
        self._state.c_max = _C_MAX_P3 if enabled else _C_MAX_SRGB
        self._state.C = min(self._state.C, self._state.c_max)
        self._area.set_p3_mode(enabled)
        self._area.set_cursor(self._state.L, self._state.C)
        self._p3_btn.setChecked(enabled)
        self._sync_inputs()

    # ── Public API ──

    def set_color(self, L, C, H, A=1.0):
        self._state.L = max(0.0, min(1.0, L))
        self._state.C = max(0.0, min(self._state.c_max, C))
        self._state.H = H % _TWO_PI
        self._state.A = max(0.0, min(1.0, A))
        self._area.set_hue(self._state.H)
        self._area.set_cursor(self._state.L, self._state.C)
        self._area.set_c_max(self._state.c_max)
        self._hue_slider.set_hue(self._state.H)
        self._sync_inputs()

    def set_from_rgb(self, r, g, b, A=1.0):
        L, H, C = _rgb_to_oklch(r, g, b)
        self.set_color(L, C, H, A)

    def set_hue(self, hue_rad):
        self._state.H = hue_rad % _TWO_PI
        self._area.set_hue(self._state.H)
        self._hue_slider.set_hue(self._state.H)
        self._sync_inputs()

    def current_state(self):
        return self._state.clone()


##XHANDLEDBRAND##