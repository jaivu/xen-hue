"""Interactive color swatch button with ripple feedback."""

import math
import time as _time
import weakref

from PyQt6.QtWidgets import QWidget, QMenu, QApplication
from PyQt6.QtGui import QPixmap, QPainter, QPainterPath, QColor, QFont, QPen, QBrush
from PyQt6.QtCore import pyqtSlot, pyqtSignal, Qt, QPointF, QPoint, QSize, QTimer, QDateTime, QRectF

from ...anim_prof import anim as _anim
from ...frame_prof import fprof as _fprof, _widget_id
from ...core.utils import get_managed_color_comps


class RippleEffect:
    """Data class for a single ripple animation."""
    def __init__(self, x: float, y: float):
        self.x = x
        self.y = y
        self.progress = 0.0
        self.finished = False


class RippleMixin:
    """Mixin for Material Design ripple effect on click."""
    RIPPLE_DURATION = 350
    RIPPLE_MAX_SIZE = 80
    RIPPLE_OPACITY = 0.22

    def init_ripple(self):
        self._ripples: list[RippleEffect] = []
        self._ripple_timer = QTimer(self)
        self._ripple_timer.setInterval(16)
        self._ripple_timer.timeout.connect(self._tick_ripples)

    def start_ripple(self, x: float, y: float):
        self._ripples.append(RippleEffect(x, y))
        if not self._ripple_timer.isActive():
            self._ripple_timer.start()

    def _tick_ripples(self):
        dt = 16 / self.RIPPLE_DURATION
        alive = False
        for r in self._ripples:
            if not r.finished:
                r.progress = min(1.0, r.progress + dt)
                if r.progress >= 1.0:
                    r.finished = True
                else:
                    alive = True
        self.update()
        if not alive:
            self._ripple_timer.stop()
            self._ripples.clear()

    def paint_ripples(self, painter):
        if not self._ripples:
            return
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setClipRect(self.rect())
        for r in self._ripples:
            if r.finished:
                continue
            t = r.progress
            ease = 1 - (1 - t) ** 3
            size = ease * self.RIPPLE_MAX_SIZE
            alpha = int(self.RIPPLE_OPACITY * 255 * (1 - ease))
            c = QColor(255, 255, 255, alpha)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(c))
            painter.drawEllipse(QRectF(r.x - size / 2, r.y - size / 2, size, size))


def _qcolor_to_hex(qcolor: QColor) -> str:
    r = int(qcolor.redF() * 255)
    g = int(qcolor.greenF() * 255)
    b = int(qcolor.blueF() * 255)
    return f"#{r:02X}{g:02X}{b:02X}"


class ColorBtn(QWidget, RippleMixin):
    clicked = pyqtSignal()
    ctrl_clicked = pyqtSignal()
    right_clicked = pyqtSignal(QPoint)
    WARN_THRESHOLD = 0.95
    _active_press = None

    @classmethod
    def has_active_press(cls):
        button = cls._active_press() if cls._active_press else None
        return button is not None and button._pressed

    def __init__(self, color: QColor, label: str = "", parent=None):
        super().__init__(parent)
        RippleMixin.init_ripple(self)
        self.__color = color
        self.__label = label
        self.__note = ""
        self.__warning = False
        self.__border_color = None
        self.__border_width = 0
        self._cluster_dot_color = None
        self.setFixedHeight(28)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hovered = False
        self._pressed = False
        self._last_press_stamp = None
        self._corner_inset = 4.0
        self._wipe_t = 0.0
        self._hover_scale = 1.0
        self._border_opacity = 1.0
        self._border_fade_active = False
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)
        self._anim_timer.timeout.connect(self._tick_anim)
        self._anim_running = False
        self._cached_hatch_half = 0
        self._cached_hatch_w = 0

    @property
    def color(self):
        return self.__color

    @color.setter
    def color(self, color_comps: list[float]):
        r, g, b, _ = color_comps
        if (abs(r - self.__color.redF()) < 0.001 and
                abs(g - self.__color.greenF()) < 0.001 and
                abs(b - self.__color.blueF()) < 0.001):
            return
        self.__color.setRgbF(r, g, b)
        self._update_tooltip()
        self.update()

    def set_warning(self, warn: bool):
        if self.__warning != warn:
            self.__warning = warn
            self._update_tooltip()
            self.update()

    def set_note(self, note: str = ""):
        """Extra explanation that survives _update_tooltip() (colour changes)."""
        if self.__note != note:
            self.__note = note
            self._update_tooltip()

    def set_border(self, color: str = None, width: int = 0):
        self.__border_color = color
        self.__border_width = width
        self.update()

    def clear_border(self):
        self.__border_color = None
        self.__border_width = 0
        self.update()

    def _update_tooltip(self):
        r = int(self.__color.redF() * 255)
        g = int(self.__color.greenF() * 255)
        b = int(self.__color.blueF() * 255)
        hex_val = _qcolor_to_hex(self.__color)
        warn_line = "\n\u26a0\ufe0f Overexposed!" if self.__warning else ""
        note_line = f"<br>{self.__note}" if self.__note else ""
        self.setToolTip(f"<b>{self.__label}</b><br><span style='color: {hex_val}'>{hex_val}</span><br>RGB: {r}, {g}, {b}{warn_line}{note_line}<br><small>Click: set foreground<br>Ctrl+Click: add to palette<br>Right-click: more options</small>")

    def enterEvent(self, event):
        try:
            self._hovered = True
            if not self._anim_running:
                self._anim_running = True
                self._anim_timer.start()
            super().enterEvent(event)

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def leaveEvent(self, event):
        try:
            self._hovered = False
            if not self._anim_running:
                self._anim_running = True
                self._anim_timer.start()
            super().leaveEvent(event)

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def _tick_anim(self):
        from ..anim import spring_step, linear_decay
        dt = 16

        self._corner_inset, _ = spring_step(self._corner_inset, 1.0 if self._hovered else 4.0, dt, 250, 0.02)
        self._wipe_t, _ = spring_step(self._wipe_t, 1.0 if self._hovered else 0.0, dt, 600, 0.01)
        self._hover_scale, _ = spring_step(self._hover_scale, 1.02 if self._hovered else 1.0, dt, 150, 0.002)

        if self._border_fade_active:
            self._border_opacity, done = linear_decay(self._border_opacity, dt, 400)
            if done:
                self._border_fade_active = False
                self.__border_color = None
                self.__border_width = 0

        still_animating = (
            abs((1.0 if self._hovered else 4.0) - self._corner_inset) > 0.02 or
            abs((1.0 if self._hovered else 0.0) - self._wipe_t) > 0.01 or
            abs((1.02 if self._hovered else 1.0) - self._hover_scale) > 0.002 or
            self._border_fade_active
        )
        if not still_animating:
            self._anim_running = False
            self._anim_timer.stop()
        self.update()

    def _draw_corner_bracket(self, painter, w, h, corner_len, thick, color, inset, pos):
        painter.setBrush(color)
        painter.setPen(Qt.PenStyle.NoPen)
        ins = int(round(inset))
        if pos == "tl":
            painter.drawRect(ins, 1, corner_len, thick)
            painter.drawRect(1, ins, thick, corner_len)
        elif pos == "tr":
            painter.drawRect(w - 1 - ins - corner_len, 1, corner_len, thick)
            painter.drawRect(w - 1 - thick, ins, thick, corner_len)
        elif pos == "bl":
            painter.drawRect(ins, h - 1 - thick, corner_len, thick)
            painter.drawRect(1, h - 1 - ins - corner_len, thick, corner_len)
        elif pos == "br":
            painter.drawRect(w - 1 - ins - corner_len, h - 1 - thick, corner_len, thick)
            painter.drawRect(w - 1 - thick, h - 1 - ins - corner_len, thick, corner_len)

    def paintEvent(self, event):
        try:
            _pt0 = _time.perf_counter()
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            w, h = self.width(), self.height()

            if w != self._cached_hatch_w:
                self._cached_hatch_w = w
                self._cached_hatch_half = (int(math.sqrt(w * w + h * h)) + 10) // 2

                    # Hover/press scale transform
            if abs(self._hover_scale - 1.0) > 0.001 or self._pressed:
                scale = self._hover_scale
                if self._pressed:
                    scale *= 0.96
                painter.translate(w / 2, h / 2)
                painter.scale(scale, scale)
                painter.translate(-w / 2, -h / 2)

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, 40))
            painter.drawRect(1, 1, w-1, h-1)

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self.__color)
            painter.drawRect(1, 1, w-2, h-2)

            inset = 0
            if self.__border_color and self.__border_width > 0:
                L = self.__color.lightnessF()
                fg_c = QColor(0, 0, 0) if L > 0.65 else QColor(255, 255, 255)
                bop = max(0.0, min(1.0, self._border_opacity))
                painter.save()
                painter.translate(w / 2, h / 2)
                painter.rotate(29)
                half = self._cached_hatch_half
                stripe = QColor(fg_c)
                stripe.setAlpha(int(0.2 * 255 * bop))
                painter.setPen(QPen(stripe, 1))
                for x in range(-half, half, 5):
                    painter.drawLine(x, -half, x, half)
                painter.restore()
                bracket_c = QColor(fg_c)
                bracket_c.setAlpha(int(255 * bop))
                self._draw_corner_bracket(painter, w, h, 8, 1, bracket_c, 2, "tl")
                self._draw_corner_bracket(painter, w, h, 8, 1, bracket_c, 2, "tr")
                self._draw_corner_bracket(painter, w, h, 8, 1, bracket_c, 2, "bl")
                self._draw_corner_bracket(painter, w, h, 8, 1, bracket_c, 2, "br")
                    # ── Cluster dot indicator ──
            if self._cluster_dot_color:
                painter.setBrush(QColor(self._cluster_dot_color))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(3, 3, 5, 5)
            if self.__warning:
                pen = QPen(QColor(255, 80, 0, 220), 3)
                painter.setPen(pen)
                for offset in [0, 6, 12]:
                    x1 = max(inset+2, w-6-offset)
                    y1 = inset+2
                    x2 = w-inset-2
                    y2 = min(h-inset-2, 6+offset)
                    painter.drawLine(x1, y1, x2, y2)
            self.paint_ripples(painter)

                    # ── Foreground color (white/black based on chip lightness) ──
            L = self.__color.lightnessF()
            fg = QColor(0, 0, 0) if L > 0.65 else QColor(255, 255, 255)

                    # ── ::after — Diagonal wipe fill ──
            wt = self._wipe_t
            if wt > 0.01:
                fg_w = QColor(fg)
                fg_w.setAlpha(int(wt * 0.18 * 255))
                path = QPainterPath()
                        # CSS clip-path: polygon(-1% 0%, -1% 0%, -100% 100%, -1% 100%)
                        #           → polygon(0% 0%, 200% 0%, 100% 100%, 0% 100%)
                p1x = -0.01 * w + (0 + 0.01 * w) * wt
                p2x = -0.01 * w + (2.0 * w + 0.01 * w) * wt
                p3x = -1.0 * w + (w + 1.0 * w) * wt
                p4x = -0.01 * w + (0 + 0.01 * w) * wt
                path.moveTo(p1x, 0)
                path.lineTo(p2x, 0)
                path.lineTo(p3x, h)
                path.lineTo(p4x, h)
                path.closeSubpath()
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(fg_w)
                painter.drawPath(path)

                    # ── ::before — Corner caps ──
            if self._hovered or self._corner_inset < 4.0:
                fg.setAlpha(255)
                cl = 8
                ct = 1
                ins = int(round(self._corner_inset))
                self._draw_corner_bracket(painter, w, h, cl, ct, fg, ins, "tl")
                self._draw_corner_bracket(painter, w, h, cl, ct, fg, ins, "tr")
                self._draw_corner_bracket(painter, w, h, cl, ct, fg, ins, "bl")
                self._draw_corner_bracket(painter, w, h, cl, ct, fg, ins, "br")

            painter.end()
            _dt_ms = (_time.perf_counter() - _pt0) * 1000
            _anim.end_paint("ColorBtn", _dt_ms)
            _fprof.record_paint(_widget_id(self), _dt_ms, self)

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def mousePressEvent(self, event):
        try:
            if event.button() == Qt.MouseButton.LeftButton:
                if not event.spontaneous():
                    return
                stamp = event.timestamp()
                if stamp and stamp == self._last_press_stamp:
                    return  # Replayed native press, not a new physical gesture.
                self._last_press_stamp = stamp
                ColorBtn._active_press = weakref.ref(self)
                self._pressed = True
                self.update()
                event.accept()
                return
            super().mousePressEvent(event)

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def mouseReleaseEvent(self, event):
        try:
            is_left = event.button() == Qt.MouseButton.LeftButton
            is_right = event.button() == Qt.MouseButton.RightButton
            is_ctrl = QApplication.keyboardModifiers() & Qt.KeyboardModifier.ControlModifier
            if is_left:
                # Swallow synthetic releases outright — a real click always
                # comes from the window system.
                if not event.spontaneous():
                    return
                # A click is only real when a spontaneous press on THIS button
                # preceded the release. Events re-routed from an unrelated
                # gesture arrive as a lone release — swallow those too.
                if not self._pressed:
                    return
                self._pressed = False
                self.update()
                self.start_ripple(event.pos().x(), event.pos().y())
                if not self.rect().contains(event.pos()):
                    return
                if is_ctrl:
                    self.ctrl_clicked.emit()
                else:
                    self.clicked.emit()
            elif is_right:
                self.right_clicked.emit(self.mapToGlobal(event.pos()))

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
