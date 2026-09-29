"""Bounded OKLCH slider base class with gamut-aware valid range visualization.

Provides gray inactive regions, gradient active region, boundary markers,
animated boundary transitions, and clamped handle behavior.
"""

try:
    from PyQt6.QtCore import (Qt, pyqtSignal, QPointF, QSize, QRectF, QTimer,
                              QPropertyAnimation, QEasingCurve, pyqtProperty,
                              QParallelAnimationGroup)
    from PyQt6.QtGui import (QPainter, QColor, QPen, QLinearGradient,
                             QBrush, QPixmap, QFont, QPainterPath)
    from PyQt6.QtWidgets import QWidget
except ImportError:
    from PyQt5.QtCore import (Qt, pyqtSignal, QPointF, QSize, QRectF, QTimer,
                              QPropertyAnimation, QEasingCurve, pyqtProperty,
                              QParallelAnimationGroup)
    from PyQt5.QtGui import (QPainter, QColor, QPen, QLinearGradient,
                             QBrush, QPixmap, QFont, QPainterPath)
    from PyQt5.QtWidgets import QWidget

_GRAY_BG = QColor(52, 63, 68)        # #343F44 — inactive regions
_BOUNDARY_COLOR = QColor(71, 82, 88)  # #475258 — boundary markers
_HANDLE_OUTER = QColor(255, 255, 255, 200)
_HANDLE_INNER = QColor(30, 35, 38)  # #1E2326
_LABEL_COLOR = QColor(133, 146, 137)
_VAL_COLOR = QColor(211, 198, 170)
_LABEL_FONT = QFont("sans-serif", 8)
_VAL_FONT = QFont("sans-serif", 8)
_ANIM_DURATION_MS = 150


class _BoundedSliderBase(QWidget):
    """Abstract base for OKLCH bounded sliders.

    Subclasses implement:
        _label() -> str
        _value_str() -> str
        _compute_valid_range() -> (lo, hi) in value space
        _build_gradient_stops(w) -> [(t, QColor)]  t in [0,1]
        _value_to_pos(val, tx, tw) -> pixel x
        _pos_to_value(px, tx, tw) -> value
    """

    valueChanged = pyqtSignal(float)
    dragStarted = pyqtSignal()
    dragEnded = pyqtSignal()

    TRACK_H = 16
    _GRAD_STOPS = 256
    LABEL_W = 14
    VALUE_W = 32

    def __init__(self, parent=None):
        super().__init__(parent)
        self._dragging = False
        self._fg_drag_cb = None
        self._fg_release_cb = None

        self._gradient_img = None
        self._gradient_key = None

        self._valid_lo = 0.0
        self._valid_hi = 1.0
        self._anim_lo = 0.0
        self._anim_hi = 1.0

        self._anim_lo_raw = 0.0
        self._anim_hi_raw = 1.0
        self._anim_group = None

        self._fg_timer = QTimer(self)
        self._fg_timer.setSingleShot(True)
        self._fg_timer.setInterval(16)
        self._fg_timer.timeout.connect(self._tick_fg)

        self.setFixedHeight(26)
        self.setMinimumWidth(100)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)  # Enable keyboard focus

    # ── Qt properties for QPropertyAnimation ────────────────────────────

    @pyqtProperty(float)
    def _anim_lo_prop(self):
        return self._anim_lo_raw

    @_anim_lo_prop.setter
    def _anim_lo_prop(self, val):
        self._anim_lo_raw = val
        self.update()

    @pyqtProperty(float)
    def _anim_hi_prop(self):
        return self._anim_hi_raw

    @_anim_hi_prop.setter
    def _anim_hi_prop(self, val):
        self._anim_hi_raw = val
        self.update()

    # ── Abstract interface ──────────────────────────────────────────────

    def _label(self):
        raise NotImplementedError

    def _value_str(self):
        raise NotImplementedError

    def _get_value(self):
        raise NotImplementedError

    def _set_value(self, v):
        raise NotImplementedError

    def _compute_valid_range(self):
        raise NotImplementedError

    def _build_gradient_stops(self, w):
        raise NotImplementedError

    def _value_to_pos(self, val, tx, tw):
        raise NotImplementedError

    def _pos_to_value(self, px, tx, tw):
        raise NotImplementedError

    # ── Public API ──────────────────────────────────────────────────────

    def set_fg_callbacks(self, drag_cb, release_cb):
        self._fg_drag_cb = drag_cb
        self._fg_release_cb = release_cb

    @property
    def dragging(self):
        return self._dragging

    # ── Track geometry ──────────────────────────────────────────────────

    def _track_rect(self):
        w = self.width()
        x0 = self.LABEL_W + 4
        x1 = w - self.VALUE_W - 4
        return x0, max(0, x1 - x0)

    # ── Gradient cache ──────────────────────────────────────────────────

    def _ensure_gradient(self, w, th):
        key = self._gradient_cache_key(w, th)
        if self._gradient_key == key and self._gradient_img is not None:
            return
        self._rebuild_gradient(w, th)
        self._gradient_key = key

    def _gradient_cache_key(self, w, th):
        return (round(getattr(self, '_H', 0.0), 6),
                round(getattr(self, '_C', 0.0), 6),
                round(getattr(self, '_c_max', 0.37), 6), w, th)

    def _rebuild_gradient(self, w, th):
        stops = self._build_gradient_stops(w)
        grad = QLinearGradient(0, 0, w, 0)
        for t, color in stops:
            grad.setColorAt(t, color)
        px = QPixmap(w, th)
        px.fill(Qt.GlobalColor.transparent)
        dp = QPainter(px)
        dp.setPen(Qt.PenStyle.NoPen)
        dp.setBrush(QBrush(grad))
        dp.drawRoundedRect(0, 0, w, th, 3, 3)
        dp.end()
        self._gradient_img = px.toImage()

    # ── Boundary animation ──────────────────────────────────────────────

    def _update_boundaries(self):
        lo, hi = self._compute_valid_range()
        if abs(lo - self._valid_lo) < 1e-6 and abs(hi - self._valid_hi) < 1e-6:
            return
        self._valid_lo = lo
        self._valid_hi = hi
        if self._dragging:
            self._anim_lo_raw = lo
            self._anim_hi_raw = hi
            self._anim_lo = lo
            self._anim_hi = hi
            self.update()
        else:
            self._animate_boundaries(lo, hi)

    def _animate_boundaries(self, target_lo, target_hi):
        if self._anim_group is not None:
            self._anim_group.stop()
            self._anim_group = None
        lo_anim = QPropertyAnimation(self, b"_anim_lo_prop")
        lo_anim.setDuration(_ANIM_DURATION_MS)
        lo_anim.setStartValue(self._anim_lo_raw)
        lo_anim.setEndValue(target_lo)
        lo_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        hi_anim = QPropertyAnimation(self, b"_anim_hi_prop")
        hi_anim.setDuration(_ANIM_DURATION_MS)
        hi_anim.setStartValue(self._anim_hi_raw)
        hi_anim.setEndValue(target_hi)
        hi_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self._anim_group = QParallelAnimationGroup()
        self._anim_group.addAnimation(lo_anim)
        self._anim_group.addAnimation(hi_anim)
        self._anim_group.finished.connect(self._on_anim_finished)
        self._anim_group.start()

    def _on_anim_finished(self):
        self._anim_lo = self._valid_lo
        self._anim_hi = self._valid_hi
        self._anim_lo_raw = self._valid_lo
        self._anim_hi_raw = self._valid_hi
        self._anim_group = None
        self.update()

    def _current_lo(self):
        return self._anim_lo_raw if self._anim_group is not None else self._valid_lo

    def _current_hi(self):
        return self._anim_hi_raw if self._anim_group is not None else self._valid_hi

    # ── Painting ────────────────────────────────────────────────────────

    def paintEvent(self, event):
        try:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
            w, h = self.width(), self.height()
            cy = h / 2.0
            th = self.TRACK_H
            ty = cy - th / 2.0

                    # Label
            p.setFont(_LABEL_FONT)
            p.setPen(_LABEL_COLOR)
            p.drawText(QRectF(0, 0, self.LABEL_W, h), Qt.AlignmentFlag.AlignCenter, self._label())

            tx, tw = self._track_rect()
            if tw > 0:
                self._ensure_gradient(tw, th)

                lo_px = self._value_to_pos(self._current_lo(), tx, tw)
                hi_px = self._value_to_pos(self._current_hi(), tx, tw)
                lo_px = max(tx, min(tx + tw, lo_px))
                hi_px = max(tx, min(tx + tw, hi_px))

                p.setPen(Qt.PenStyle.NoPen)

                        # Gray inactive regions
                if lo_px > tx + 1:
                    p.setBrush(QBrush(_GRAY_BG))
                    p.drawRoundedRect(tx, int(ty), int(lo_px - tx), th, 3, 3)
                if hi_px < tx + tw - 1:
                    p.setBrush(QBrush(_GRAY_BG))
                    p.drawRoundedRect(int(hi_px), int(ty), int(tx + tw - hi_px), th, 3, 3)

                        # Gradient active region (clipped)
                if hi_px - lo_px > 1:
                    p.save()
                    clip_path = QPainterPath()
                    clip_path.addRoundedRect(QRectF(lo_px, ty, hi_px - lo_px, th), 3, 3)
                    p.setClipPath(clip_path)
                    p.setBrush(QBrush(self._gradient_img))
                    p.drawRect(QRectF(tx, ty, tw, th))
                    p.restore()

                        # Boundary markers
                for bx in (lo_px, hi_px):
                    if tx + 2 < bx < tx + tw - 2:
                        p.setPen(QPen(_BOUNDARY_COLOR, 1.0))
                        p.drawLine(QPointF(bx, ty + 1), QPointF(bx, ty + th - 1))

                        # Handle
                val = self._get_value()
                hx = self._value_to_pos(val, tx, tw)
                hx = max(lo_px + 4, min(hi_px - 4, hx))
                p.setPen(QPen(QColor(255, 255, 255), 2.0))
                p.drawLine(QPointF(hx, ty), QPointF(hx, ty + th))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(_HANDLE_OUTER))
                p.drawEllipse(QPointF(hx, cy), 4, 4)
                p.setBrush(QBrush(_HANDLE_INNER))
                p.drawEllipse(QPointF(hx, cy), 2, 2)

                    # Value text
            p.setFont(_VAL_FONT)
            p.setPen(_VAL_COLOR)
            p.drawText(QRectF(w - self.VALUE_W, 0, self.VALUE_W, h),
                       Qt.AlignmentFlag.AlignCenter, self._value_str())
            p.end()

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()

    def keyPressEvent(self, event):
        """Handle arrow keys for precise value adjustment."""
        try:
            step = (self._valid_hi - self._valid_lo) / 100.0  # 1% of valid range
            if event.key() == Qt.Key.Key_Right or event.key() == Qt.Key.Key_Up:
                new_val = min(self._valid_hi, self._get_value() + step)
                if abs(new_val - self._get_value()) > 0.0001:
                    self._set_value(new_val)
                    self.update()
            elif event.key() == Qt.Key.Key_Left or event.key() == Qt.Key.Key_Down:
                new_val = max(self._valid_lo, self._get_value() - step)
                if abs(new_val - self._get_value()) > 0.0001:
                    self._set_value(new_val)
                    self.update()
            else:
                super().keyPressEvent(event)
        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()

    # ── Mouse interaction ───────────────────────────────────────────────

    def mousePressEvent(self, event):
        try:
            if event.button() == Qt.MouseButton.LeftButton:
                self._dragging = True
                self.grabMouse()
                self._snap(event.pos().x())
                self.dragStarted.emit()
                if self._fg_drag_cb:
                    self._fg_drag_cb()
                self._fg_timer.start()

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def mouseMoveEvent(self, event):
        try:
            if self._dragging:
                self._snap(event.pos().x())

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def mouseReleaseEvent(self, event):
        try:
            if event.button() == Qt.MouseButton.LeftButton and self._dragging:
                self._fg_timer.stop()
                self.releaseMouse()
                self._dragging = False
                self.dragEnded.emit()

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def _snap(self, x):
        tx, tw = self._track_rect()
        if tw <= 0:
            return
        val = self._pos_to_value(x, tx, tw)
        lo = self._current_lo()
        hi = self._current_hi()
        val = max(lo, min(hi, val))
        old = self._get_value()
        if abs(val - old) < (hi - lo) / max(tw, 1) * 0.5:
            return
        self._set_value(val)
        self.update()
        self.valueChanged.emit(val)

    def _tick_fg(self):
        if self._fg_drag_cb:
            self._fg_drag_cb()
        self._fg_timer.start()

    def sizeHint(self):
        return QSize(200, 26)

    def minimumSizeHint(self):
        return QSize(100, 26)


##XHANDLEDBRAND##