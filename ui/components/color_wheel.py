"""Atmos-style OKLCH color wheel — numpy-accelerated.

Renders hue+chroma wheel at a fixed lightness using vectorized numpy
OKLab→linear sRGB→sRGB pipeline. Sub-millisecond at 128×128.
Falls back to per-pixel scalar if numpy is unavailable.
"""

import math

try:
    from PyQt6.QtWidgets import QWidget, QSizePolicy
    from PyQt6.QtCore import Qt, pyqtSignal, QPointF, QRect, QSize
    from PyQt6.QtGui import (
        QPainter, QColor, QImage, QPen, QBrush
    )
except ImportError:
    from PyQt5.QtWidgets import QWidget, QSizePolicy
    from PyQt5.QtCore import Qt, pyqtSignal, QPointF, QRect, QSize
    from PyQt5.QtGui import (
        QPainter, QColor, QImage, QPen, QBrush
    )

from ...compute.color_kernel import rgb_to_oklch, oklch_to_rgb_clipped

try:
    import numpy as np
    _HAS_NUMPY = True
except ImportError:
    np = None
    _HAS_NUMPY = False

_WHEEL_SS = 2  # supersample factor for sharp rendering

class OklchColorState:
    __slots__ = ('L', 'C', 'H', 'A', 'c_max', 'p3_mode')

    def __init__(self, L=0.65, C=0.15, H=0.0, A=1.0, c_max=0.37, p3_mode=False):
        self.L = L
        self.C = C
        self.H = H
        self.A = A
        self.c_max = c_max
        self.p3_mode = p3_mode

    def clone(self):
        return OklchColorState(self.L, self.C, self.H, self.A, self.c_max, self.p3_mode)


class ColorWheelWidget(QWidget):
    colorChanged = pyqtSignal(float, float, float, float)
    pickStarted = pyqtSignal()
    pickEnded = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._state = OklchColorState()
        self._harmony_mode = 'comp'
        self._harmony_angle = 30.0
        self._wheel_img = None
        self._wheel_key = None
        self._dragging = False
        self._syncing_from_code = False
        self._skip_overlay = False
        self._dot_cache = None
        self._cursor_rgb_cache = None
        self._cursor_rgb_key = None
        self._geom_cache = None
        self._geom_key = None

        self.setMinimumWidth(160)
        self.setFixedHeight(200)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    @property
    def harmony_mode(self):
        return self._harmony_mode

    @harmony_mode.setter
    def harmony_mode(self, mode):
        if mode in ('comp', 'ana', 'split', 'mono', 'normal'):
            self._harmony_mode = mode
            self._dot_cache = None
            self.update()

    @property
    def harmony_angle(self):
        return self._harmony_angle

    @harmony_angle.setter
    def harmony_angle(self, angle):
        self._harmony_angle = max(5.0, min(90.0, float(angle)))
        self._dot_cache = None
        self.update()

    def set_color(self, L, C, H, A=1.0):
        self._state.L = max(0.0, min(1.0, L))
        self._state.C = max(0.0, min(self._state.c_max, C))
        self._state.H = H % (2 * math.pi)
        self._state.A = max(0.0, min(1.0, A))
        if self._skip_overlay:
            return
        self._cursor_rgb_key = None
        if self._harmony_mode != 'normal':
            self._dot_cache = None
        self.update()
        if not self._syncing_from_code:
            self.colorChanged.emit(self._state.L, self._state.C, self._state.H, self._state.A)

    def set_from_rgb(self, r, g, b, A=1.0):
        L, H, C = rgb_to_oklch(r, g, b)
        self.set_color(L, C, H, A)

    def current_state(self):
        return self._state.clone()

    def set_p3_mode(self, enabled):
        self._state.p3_mode = enabled
        self._state.c_max = 0.47 if enabled else 0.37
        self._state.C = min(self._state.C, self._state.c_max)
        self._wheel_img = None
        self._geom_cache = None
        self.update()

    def paintEvent(self, event):
        try:
            try:
                p = QPainter(self)
                try:
                    p.setRenderHint(QPainter.RenderHint.Antialiasing)
                    w, h = self.width(), self.height()
                    size = min(w, h)
                    cx, cy = w / 2.0, h / 2.0
                    max_r = size / 2.0 - 1
                    if not self._skip_overlay:
                        self._ensure_wheel(size)
                    if self._wheel_img is not None:
                        dst = QRect(int(cx - size / 2), int(cy - size / 2), size, size)
                        p.drawImage(dst, self._wheel_img)
                    if not self._skip_overlay:
                        self._draw_harmony(p, cx, cy, max_r)
                    self._draw_cursor(p, cx, cy, max_r)
                finally:
                    p.end()
            except Exception:
                import traceback as _tb
                _tb.print_exc()

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def sizeHint(self):
        return QSize(220, 200)

    def minimumSizeHint(self):
        return QSize(160, 200)

    def _ensure_wheel(self, size):
        L_q = round(self._state.L * 50) / 50.0
        key = (L_q, self._state.c_max, size)
        if self._wheel_img is not None and self._wheel_key == key:
            return
        rs = size * _WHEEL_SS
        cmax = self._state.c_max
        if _HAS_NUMPY:
            img = self._ensure_wheel_numpy(rs, L_q, cmax)
        else:
            img = self._ensure_wheel_scalar(rs, L_q, cmax)
        self._wheel_img = img
        self._wheel_key = key

    def _ensure_wheel_numpy(self, rs, L, cmax):
        gkey = (rs, cmax)
        if self._geom_cache is not None and self._geom_key == gkey:
            a, b, mask, alpha_f = self._geom_cache
        else:
            ctr = rs / 2.0
            mr = ctr - 1
            ys = np.arange(rs, dtype=np.float64)
            xs = np.arange(rs, dtype=np.float64)
            xx, yy = np.meshgrid(xs, ys)
            dx = xx - ctr
            dy = yy - ctr
            rad = np.sqrt(dx * dx + dy * dy)
            mask = rad <= mr
            hue = np.arctan2(dy, dx)
            hue = np.where(hue < 0, hue + 2 * math.pi, hue)
            ch = np.where(mask, (rad / mr) * cmax, 0.0)
            a = ch * np.cos(hue)
            b = ch * np.sin(hue)
            alpha_f = np.clip((mr - rad + 1.0) / 1.5, 0.0, 1.0)
            self._geom_cache = (a, b, mask, alpha_f)
            self._geom_key = gkey
        l_ = L + 0.3963377774 * a + 0.2158037573 * b
        m_ = L - 0.1055613458 * a - 0.0638541728 * b
        s_ = L - 0.0894841775 * a - 1.2914855480 * b
        l = l_ * l_ * l_
        m = m_ * m_ * m_
        s = s_ * s_ * s_
        r_lin = 4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s
        g_lin = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s
        b_lin = -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s
        r_lin = np.clip(r_lin, 0.0, 1.0)
        g_lin = np.clip(g_lin, 0.0, 1.0)
        b_lin = np.clip(b_lin, 0.0, 1.0)
        r_srgb = np.where(r_lin >= 0.0031308,
                          1.055 * np.power(r_lin, 1.0 / 2.4) - 0.055,
                          12.92 * r_lin)
        g_srgb = np.where(g_lin >= 0.0031308,
                          1.055 * np.power(g_lin, 1.0 / 2.4) - 0.055,
                          12.92 * g_lin)
        b_srgb = np.where(b_lin >= 0.0031308,
                          1.055 * np.power(b_lin, 1.0 / 2.4) - 0.055,
                          12.92 * b_lin)
        ri = np.clip(r_srgb * 255, 0, 255).astype(np.uint8)
        gi = np.clip(g_srgb * 255, 0, 255).astype(np.uint8)
        bi = np.clip(b_srgb * 255, 0, 255).astype(np.uint8)
        alpha = (alpha_f * 255).astype(np.uint8)
        buf = np.zeros((rs, rs, 4), dtype=np.uint8)
        buf[:, :, 0] = bi
        buf[:, :, 1] = gi
        buf[:, :, 2] = ri
        buf[:, :, 3] = alpha
        img = QImage(buf.data, rs, rs, rs * 4, QImage.Format.Format_ARGB32).copy()
        return img

    def _ensure_wheel_scalar(self, rs, L, cmax):
        img = QImage(rs, rs, QImage.Format.Format_ARGB32)
        img.fill(Qt.GlobalColor.transparent)
        ctr = rs / 2.0
        mr = ctr - 1
        for py in range(rs):
            for px in range(rs):
                dx = px - ctr
                dy = py - ctr
                rad = math.sqrt(dx * dx + dy * dy)
                alpha = max(0.0, min(1.0, (mr - rad + 1.0) / 1.5))
                if alpha <= 0:
                    continue
                hue = math.atan2(dy, dx)
                if hue < 0:
                    hue += 2 * math.pi
                ch = (rad / mr) * cmax if rad <= mr else cmax
                try:
                    rr, gg, bb = oklch_to_rgb_clipped(L, ch, hue)
                    img.setPixelColor(px, py, QColor(
                        max(0, min(255, int(rr * 255))),
                        max(0, min(255, int(gg * 255))),
                        max(0, min(255, int(bb * 255))),
                        int(alpha * 255),
                    ))
                except Exception:
                    pass
        return img

    def _cursor_xy(self, cx, cy, max_r):
        cmax = self._state.c_max
        if cmax <= 0:
            return cx, cy
        r = (self._state.C / cmax) * max_r
        return cx + r * math.cos(self._state.H), cy + r * math.sin(self._state.H)

    def _draw_cursor(self, p, cx, cy, max_r):
        x, y = self._cursor_xy(cx, cy, max_r)
        key = (self._state.L, self._state.C, self._state.H)
        if self._cursor_rgb_key != key:
            try:
                rr, gg, bb = oklch_to_rgb_clipped(self._state.L, self._state.C, self._state.H)
                self._cursor_rgb_cache = QColor(max(0, min(255, int(rr * 255))),
                                                max(0, min(255, int(gg * 255))),
                                                max(0, min(255, int(bb * 255))))
            except Exception:
                self._cursor_rgb_cache = QColor(200, 200, 200)
            self._cursor_rgb_key = key
        p.setPen(QPen(QColor(255, 255, 255), 2.5))
        p.setBrush(QBrush(self._cursor_rgb_cache))
        p.drawEllipse(QPointF(x, y), 7, 7)

    def _harmony_hues(self):
        h = self._state.H
        mode = self._harmony_mode
        if mode == 'comp':
            return [(h + math.pi) % (2 * math.pi)]
        elif mode == 'ana':
            off = math.radians(self._harmony_angle)
            return [(h - off) % (2 * math.pi), (h + off) % (2 * math.pi)]
        elif mode == 'split':
            return [(h + math.radians(150)) % (2 * math.pi),
                    (h + math.radians(210)) % (2 * math.pi)]
        return []

    def harmony_colors(self):
        L, C, H = self._state.L, self._state.C, self._state.H
        try:
            r, g, b = oklch_to_rgb_clipped(L, C, H)
        except Exception:
            r, g, b = 0.5, 0.5, 0.5
        result = [(L, C, H, r, g, b)]
        mode = self._harmony_mode
        if mode == 'normal':
            return result
        if mode == 'mono':
            for f in (0.35, 0.50, 0.75, 0.90):
                scale = 4.0 * f * (1.0 - f)
                mc = C * scale
                try:
                    rr, gg, bb = oklch_to_rgb_clipped(f, mc, H)
                except Exception:
                    rr, gg, bb = 0.5, 0.5, 0.5
                result.append((f, mc, H, rr, gg, bb))
            return result
        for hh in self._harmony_hues():
            try:
                rr, gg, bb = oklch_to_rgb_clipped(L, C, hh)
            except Exception:
                rr, gg, bb = 0.5, 0.5, 0.5
            result.append((L, C, hh, rr, gg, bb))
        return result

    def _draw_harmony(self, p, cx, cy, max_r):
        hues = self._harmony_hues()
        if not hues:
            return
        bx, by = self._cursor_xy(cx, cy, max_r)
        line_pen = QPen(QColor(255, 255, 255, 90), 1.2)
        p.setPen(line_pen)

        dot_key = (self._state.L, self._state.C, self._state.H,
                   self._harmony_mode, self._harmony_angle)
        if self._dot_cache is not None and self._dot_cache[0] == dot_key:
            dot_colors = self._dot_cache[1]
        else:
            dot_colors = []
            for hh in hues:
                try:
                    rr, gg, bb = oklch_to_rgb_clipped(self._state.L, self._state.C, hh)
                    dot_colors.append(QColor(max(0, min(255, int(rr * 255))),
                                             max(0, min(255, int(gg * 255))),
                                             max(0, min(255, int(bb * 255)))))
                except Exception:
                    dot_colors.append(QColor(128, 128, 128))
            self._dot_cache = (dot_key, dot_colors)

        for i, hh in enumerate(hues):
            cmax = self._state.c_max
            if cmax <= 0:
                continue
            r = (self._state.C / cmax) * max_r
            x = cx + r * math.cos(hh)
            y = cy + r * math.sin(hh)
            p.drawLine(QPointF(bx, by), QPointF(x, y))
            p.setPen(QPen(QColor(255, 255, 255), 2))
            p.setBrush(QBrush(dot_colors[i]))
            p.drawEllipse(QPointF(x, y), 5, 5)
            p.setPen(line_pen)

    def mousePressEvent(self, event):
        try:
            if event.button() == Qt.MouseButton.LeftButton:
                self._dragging = True
                self.grabMouse()
                self.pickStarted.emit()
                self._pick(event.position() if hasattr(event, 'position') else event.pos())

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def mouseMoveEvent(self, event):
        try:
            if self._dragging:
                self._pick(event.position() if hasattr(event, 'position') else event.pos())

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def mouseReleaseEvent(self, event):
        try:
            if event.button() == Qt.MouseButton.LeftButton and self._dragging:
                self._dragging = False
                self.releaseMouse()
                self.pickEnded.emit()

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def _pick(self, pos):
        w, h = self.width(), self.height()
        cx, cy = w / 2.0, h / 2.0
        size = min(w, h)
        max_r = size / 2.0 - 1
        dx = pos.x() - cx
        dy = pos.y() - cy
        rad = math.sqrt(dx * dx + dy * dy)
        if rad > max_r:
            rad = max_r
        hue = math.atan2(dy, dx)
        if hue < 0:
            hue += 2 * math.pi
        cmax = self._state.c_max
        ch = (rad / max_r) * cmax if max_r > 0 else 0
        if abs(ch - self._state.C) < 0.001 and abs(((hue - self._state.H + math.pi) % (2 * math.pi)) - math.pi) < 0.005:
            return
        old_L = self._state.L
        self._state.H = hue
        self._state.C = ch
        self._cursor_rgb_key = None
        self.update()
        self.colorChanged.emit(self._state.L, self._state.C, self._state.H, self._state.A)


##XHANDLEDBRAND##