try:
    from PyQt6.QtCore import Qt, pyqtSignal, QRectF, QSize, QTimer
    from PyQt6.QtGui import QPainter, QColor, QBrush, QFont
    from PyQt6.QtWidgets import QWidget, QHBoxLayout, QLabel
except ImportError:
    from PyQt5.QtCore import Qt, pyqtSignal, QRectF, QSize, QTimer
    from PyQt5.QtGui import QPainter, QColor, QBrush, QFont
    from PyQt5.QtWidgets import QWidget, QHBoxLayout, QLabel


def _out_cubic(t):
    return 1 - (1 - t) ** 3

def _in_cubic(t):
    return t ** 3


def _lerp_color(a, b, t):
    return QColor(
        int(a.red() + (b.red() - a.red()) * t),
        int(a.green() + (b.green() - a.green()) * t),
        int(a.blue() + (b.blue() - a.blue()) * t),
    )


class _SliderArea(QWidget):
    valueChanged = pyqtSignal(float)
    pressed = pyqtSignal()

    TRACK_H = 12
    THUMB_D = 1.5
    TRACK_C = QColor("#343F44")
    THUMB_C = QColor("#D3C6AA")
    THUMB_GREEN = QColor("#A7C080")
    LABEL_C = QColor("#9DA9A0")
    LABEL_ALPHA_IDLE = 100
    LABEL_ALPHA_DRAG = 0
    FADE_OUT_MS = 100
    FADE_IN_MS = 180

    def __init__(self, label="", parent=None):
        super().__init__(parent)
        self._label = label
        self._val = 0.0
        self._min = 0.0
        self._max = 1.0
        self._ratio = 0.0
        self._response_exponent = 1.0
        self._single_step = None
        self._drag = False
        self._hovered = False

        self._label_alpha = self.LABEL_ALPHA_IDLE
        self._thumb_t = 0.0
        self._atarget = (self.LABEL_ALPHA_IDLE, self.LABEL_ALPHA_IDLE)
        self._ttarget = (0.0, 0.0)
        self._anim_elapsed = 0
        self._anim_duration = 0

        self.setFixedHeight(24)
        self.setMinimumWidth(40)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)  # Enable keyboard focus
        self._font = QFont()
        self._font.setPointSize(8)

        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)

    def setLabel(self, text):
        self._label = text
        self.update()

    def sizeHint(self):
        return QSize(80, 24)

    def setRange(self, mn, mx):
        self._min = mn
        self._max = mx

    def _set_value(self, v):
        self._val = max(self._min, min(self._max, v))
        rng = self._max - self._min
        self._ratio = 0.0 if rng <= 0 else ((self._val - self._min) / rng) ** (1.0 / self._response_exponent)
        self.update()

    def _ratio_to_val(self, r):
        return self._min + r ** self._response_exponent * (self._max - self._min)

    def _cx(self):
        return self.THUMB_D / 2 + self._ratio * (self.width() - self.THUMB_D)

    def _xr(self, x):
        tw = self.width() - self.THUMB_D
        return 0.0 if tw <= 0 else max(0.0, min(1.0, (x - self.THUMB_D / 2) / tw))

    def _snap(self, x):
        r = self._xr(x)
        self._ratio = r
        v = self._ratio_to_val(r)
        if self._single_step is not None:
            v = self._min + round((v - self._min) / self._single_step) * self._single_step
            v = max(self._min, min(self._max, v))
            self._ratio = 0.0 if self._max <= self._min else ((v - self._min) / (self._max - self._min)) ** (1.0 / self._response_exponent)
        if abs(v - self._val) > 0.0001:
            self._val = v
            self.valueChanged.emit(v)
        self.update()

    def _start_anim(self, label_target, thumb_target, duration):
        self._atarget = (self._label_alpha, label_target)
        self._ttarget = (self._thumb_t, thumb_target)
        self._anim_duration = duration
        self._anim_elapsed = 0
        if not self._timer.isActive():
            self._timer.start()

    def _tick(self):
        self._anim_elapsed += 16
        t = min(1.0, self._anim_elapsed / self._anim_duration)
        is_out = self._atarget[1] >= self._atarget[0]
        ease = _out_cubic(t) if is_out else _in_cubic(t)

        a0, a1 = self._atarget
        t0, t1 = self._ttarget
        self._label_alpha = a0 + (a1 - a0) * ease
        self._thumb_t = t0 + (t1 - t0) * ease
        self.update()

        if self._anim_elapsed >= self._anim_duration:
            self._label_alpha = a1
            self._thumb_t = t1
            self._timer.stop()
            self.update()

    def mousePressEvent(self, event):
        try:
            if event.button() == Qt.MouseButton.LeftButton:
                self._drag = True
                self._start_anim(self.LABEL_ALPHA_DRAG, 1.0, self.FADE_OUT_MS)
                self.pressed.emit()
                self._snap(event.pos().x())

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def mouseMoveEvent(self, event):
        try:
            if self._drag:
                self._snap(event.pos().x())

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def mouseReleaseEvent(self, event):
        try:
            if event.button() == Qt.MouseButton.LeftButton:
                self._drag = False
                self._label_alpha = self.LABEL_ALPHA_IDLE
                self._thumb_t = 1.0 if self._hovered else 0.0
                self._timer.stop()
                self.update()

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def enterEvent(self, event):
        try:
            self._hovered = True
            if not self._drag:
                self._start_anim(self._label_alpha, 1.0, 120)
            super().enterEvent(event)

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def leaveEvent(self, event):
        try:
            self._hovered = False
            if not self._drag:
                self._start_anim(self._label_alpha, 0.0, 180)
            super().leaveEvent(event)

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def leaveEvent(self, event):
        try:
            self._hovered = False
            if not self._drag:
                self._start_anim(self._label_alpha, 0.0, 180)
            super().leaveEvent(event)

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    
    def keyPressEvent(self, event):
        """Handle arrow keys for precise value adjustment."""
        try:
            step = self._single_step if self._single_step is not None else (self._max - self._min) / 100.0
            if event.key() == Qt.Key.Key_Right or event.key() == Qt.Key.Key_Up:
                new_val = min(self._max, self._val + step)
                if abs(new_val - self._val) > 0.0001:
                    self._set_value(new_val)
                    self.valueChanged.emit(new_val)
                    self.update()
            elif event.key() == Qt.Key.Key_Left or event.key() == Qt.Key.Key_Down:
                new_val = max(self._min, self._val - step)
                if abs(new_val - self._val) > 0.0001:
                    self._set_value(new_val)
                    self.valueChanged.emit(new_val)
                    self.update()
            else:
                super().keyPressEvent(event)
        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()

    def paintEvent(self, event):
        try:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
            w = self.width()
            h = self.height()
            cx = self._cx()
            cy = h / 2
            r2 = self.TRACK_H / 2

            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(self.TRACK_C))
            p.drawRect(QRectF(0, cy - r2, w, self.TRACK_H))

            if self._label:
                p.setFont(self._font)
                c = self.LABEL_C
                p.setPen(QColor(c.red(), c.green(), c.blue(), int(self._label_alpha)))
                p.drawText(QRectF(0, 0, w, h), Qt.AlignmentFlag.AlignCenter, self._label)

            tc = _lerp_color(self.THUMB_C, self.THUMB_GREEN, self._thumb_t)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(tc))
            tw = self.THUMB_D + self._thumb_t * 3.5
            p.drawRect(QRectF(cx - tw / 2, cy - r2, tw, self.TRACK_H))
            p.end()


        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
class ParameterSlider(QWidget):
    valueChanged = pyqtSignal(float)
    pressed = pyqtSignal()

    def __init__(self, label="", min=0.0, max=1.0, value=0.0,
                 decimals=2, suffix="", signed=False, parent=None):
        super().__init__(parent)
        self._min = min
        self._max = max
        self._decimals = decimals
        self._suffix = suffix
        self._signed = signed
        self.setFixedHeight(24)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)  # Enable focus for keyboard nav

        self._slider = _SliderArea(label=label)
        self._slider.setRange(min, max)
        self._slider._set_value(value)

        self._value_label = QLabel()
        self._value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._value_label.setFixedWidth(42)
        self._value_label.setStyleSheet("font-size:10px; color:#D3C6AA; background:transparent;")

        lo = QHBoxLayout(self)
        lo.setContentsMargins(4, 0, 4, 0)
        lo.setSpacing(6)
        lo.addWidget(self._slider, 1)
        lo.addWidget(self._value_label)

        self._slider.valueChanged.connect(self._on_slider_changed)
        self._slider.pressed.connect(self.pressed)
        self._update_value_text(value)

        # Forward focus to inner slider
        self.setFocusProxy(self._slider)

    @property
    def label_widget(self):
        return self._slider

    @property
    def value_widget(self):
        return self._value_label

    def _fmt_value(self, v):
        is_pct = self._suffix == "%"
        if is_pct and not self._signed:
            return f"{v:.{self._decimals}f}%"
        if is_pct and self._signed:
            return f"{v:+.{self._decimals}f}%"
        if self._signed:
            sgn = "+" if v >= 0 else ""
            return f"{sgn}{v:.{self._decimals}f}{self._suffix}"
        return f"{v:.{self._decimals}f}{self._suffix}"

    def _update_value_text(self, v):
        self._value_label.setText(self._fmt_value(v))

    def _on_slider_changed(self, v):
        self._update_value_text(v)
        if not self.signalsBlocked():
            self.valueChanged.emit(v)

    def setValue(self, v):
        v = max(self._min, min(self._max, float(v)))
        old = self._slider._val
        self._slider._set_value(v)
        self._update_value_text(v)
        if abs(v - old) > 0.0001 and not self.signalsBlocked():
            self.valueChanged.emit(v)

    def value(self):
        return self._slider._val

    def setRange(self, mn, mx):
        self._min = mn
        self._max = mx
        self._slider.setRange(mn, mx)

    def setResponse(self, exponent=1.0, single_step=None):
        """Change pointer travel only; public values remain in the same units."""
        if exponent <= 0 or (single_step is not None and single_step <= 0):
            raise ValueError("Slider response and step must be positive")
        self._slider._response_exponent = float(exponent)
        self._slider._single_step = single_step
        self._slider._set_value(self.value())

    def setDecimals(self, decimals):
        self._decimals = int(decimals)
        self._update_value_text(self.value())

    def setLabel(self, text):
        self._slider.setLabel(text)

    def blockSignals(self, b):
        self._slider.blockSignals(False)
        super().blockSignals(b)

    def setToolTip(self, tip):
        super().setToolTip(tip)
        self._slider.setToolTip(tip)

    def keyPressEvent(self, event):
        """Forward key events to inner slider for keyboard navigation."""
        self._slider.keyPressEvent(event)
        super().keyPressEvent(event)


##XHANDLEDBRAND##