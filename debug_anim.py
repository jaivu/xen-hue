# Debug AnimLabel + SliderWithBubble — run in Krita Scripter
import re
from PyQt5.QtCore import Qt, QTimer, QEasingCurve, pyqtSignal, QSize
from PyQt5.QtGui import QPainter, QColor, QBrush, QPen
from PyQt5.QtWidgets import QLabel, QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QWidget

# ── AnimatedSlider (minimal) ──
class AnimatedSlider(QWidget):
    valueChanged = pyqtSignal(int)
    sliderPressed = pyqtSignal()
    sliderReleased = pyqtSignal()
    TRACK_H = 6; THUMB_D = 16
    TRACK_C = QColor("#3a3a3a"); FILL_C = QColor("#5a7a9a")
    THUMB_C = QColor("#D3C6AA"); BORDER_C = QColor("#859289")

    def __init__(self, orientation=Qt.Horizontal, parent=None):
        super().__init__(parent)
        self._val = 0; self._min = 0; self._max = 100
        self._pos = 0.0; self._drag = False
        self.setFixedHeight(24); self.setMinimumWidth(40)
        self.setCursor(Qt.PointingHandCursor)

    def sizeHint(self): return QSize(100, 24)
    def _r(self, v): rng = self._max - self._min; return 0.0 if rng <= 0 else (v - self._min) / rng
    def _v(self, r): return self._min + int(round(r * (self._max - self._min)))
    def _cx(self): return self.THUMB_D / 2 + self._pos * (self.width() - self.THUMB_D)
    def _xr(self, x): tw = self.width() - self.THUMB_D; return 0.0 if tw <= 0 else max(0.0, min(1.0, (x - self.THUMB_D / 2) / tw))
    def value(self): return self._val
    def setValue(self, v):
        v = max(self._min, min(self._max, v))
        if v != self._val: self._val = v; self.valueChanged.emit(v)
        self._go(v)
    def setRange(self, mn, mx): self._min = mn; self._max = mx
    def _go(self, v):
        t = self._r(v)
        if abs(t - self._pos) < 0.001: self._pos = t; self.update(); return
        if hasattr(self, '_anim') and self._anim: self._anim.stop()
        from PyQt5.QtCore import QPropertyAnimation
        self._anim = QPropertyAnimation(self, b"pos", self)
        self._anim.setDuration(180); self._anim.setStartValue(self._pos)
        self._anim.setEndValue(t); self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.start()
    def _snap(self, x):
        r = self._xr(x); self._pos = r; v = self._v(r)
        if v != self._val: self._val = v; self.valueChanged.emit(v)
        self.update()
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton: self._drag = True; self.sliderPressed.emit(); self._snap(e.pos().x())
    def mouseMoveEvent(self, e):
        if self._drag: self._snap(e.pos().x())
    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton: self._drag = False; self.sliderReleased.emit()
    def paintEvent(self, e):
        from PyQt5.QtCore import QRectF
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        ty = (h - self.TRACK_H) / 2; cx = self._cx(); cy = h / 2; r2 = self.TRACK_H / 2
        p.setPen(Qt.NoPen); p.setBrush(QBrush(self.TRACK_C))
        p.drawRoundedRect(QRectF(0, ty, w, self.TRACK_H), r2, r2)
        fw = int(cx)
        if fw > 0: p.setBrush(QBrush(self.FILL_C)); p.drawRoundedRect(QRectF(0, ty, fw, self.TRACK_H), r2, r2)
        p.setPen(QPen(self.BORDER_C, 1)); p.setBrush(QBrush(self.THUMB_C))
        r = self.THUMB_D / 2; p.drawEllipse(QRectF(cx - r, cy - r, self.THUMB_D, self.THUMB_D))
        p.end()

    from PyQt5.QtCore import pyqtProperty
    @pyqtProperty(float)
    def pos(self): return self._pos
    @pos.setter
    def pos(self, v): self._pos = v; self.update()

# ── AnimLabel (QTimer) ──
class AnimLabel(QLabel):
    def __init__(self, text, width=42, align=Qt.AlignRight):
        super().__init__(text)
        self.setFixedWidth(width)
        self.setAlignment(align)
        self._src = 0.0; self._dst = 0.0; self._pos = 0.0
        self._t = QTimer(self); self._t.setInterval(16)
        self._t.timeout.connect(self._tick)
        self._dur = 100
        self._fmt_text = text
        m = re.search(r"(-?\d+)", text)
        self._cur = float(m.group(1)) if m else 0.0

    @staticmethod
    def _fmt(fmt, val):
        has_pct = "%" in fmt; has_sign = "+" in fmt; n = int(round(val))
        if has_sign: return f"{n:+d}{'%' if has_pct else ''}"
        return f"{n}{'%' if has_pct else ''}"

    @staticmethod
    def _ease(t): return 1 - (1 - t) ** 3

    def _tick(self):
        self._pos += 16.0 / self._dur
        if self._pos >= 1.0: self._pos = 1.0; self._t.stop()
        v = self._src + self._ease(self._pos) * (self._dst - self._src)
        self._cur = v
        QLabel.setText(self, self._fmt(self._fmt_text, v))

    def setText(self, text):
        m = re.search(r"(-?\d+)", text)
        if not m: QLabel.setText(self, text); return
        target = float(m.group(1))
        self._fmt_text = text
        old_cur = self._cur
        self._cur = target
        self._src = old_cur; self._dst = target; self._pos = 0.0
        self._t.start()
        QLabel.setText(self, self._fmt(text, old_cur))

# ── SliderWithBubble ──
class SliderWithBubble(QWidget):
    valueChanged = pyqtSignal(int)
    BUBBLE_H = 24; GAP = 4

    def __init__(self, parent=None):
        super().__init__(parent)
        self._slider = AnimatedSlider()
        self._bubble = AnimLabel("0%", width=48)
        self._bubble.setAlignment(Qt.AlignCenter)
        self._bubble.setFixedSize(48, self.BUBBLE_H)
        self._bubble.setStyleSheet("QLabel{background:#1E2326;color:white;border-radius:6px;padding:2px 4px;font-size:11px;font-weight:bold;}")
        self._bubble.hide()

        tm = self.BUBBLE_H + self.GAP
        lo = QVBoxLayout(self); lo.setContentsMargins(0, tm, 0, 0); lo.setSpacing(0)
        lo.addWidget(self._slider)
        self.setMinimumHeight(tm + 24)

        self._slider.valueChanged.connect(self._on_value)
        self._slider.sliderPressed.connect(self._on_press)
        self._slider.sliderReleased.connect(self._on_release)

    @property
    def label(self): return self._bubble

    def _thumb_x(self):
        s = self._slider; tw = s.width() - s.THUMB_D
        if tw <= 0: return 8
        r = (s.value() - s._min) / (s._max - s._min) if s._max > s._min else 0
        return s.THUMB_D / 2 + r * tw

    def _update_bubble_pos(self):
        cx = self._thumb_x(); bx = int(cx - self._bubble.width() / 2)
        self._bubble.move(bx, 0)

    def _on_value(self, v):
        self._update_bubble_pos(); self.valueChanged.emit(v)

    def _on_press(self):
        self._update_bubble_pos(); self._bubble.show()

    def _on_release(self):
        self._bubble.hide()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self._bubble.isVisible(): self._update_bubble_pos()

    def setValue(self, v): self._slider.setValue(v)
    def value(self): return self._slider.value()
    def setRange(self, mn, mx): self._slider.setRange(mn, mx)
    def setToolTip(self, tip): self._slider.setToolTip(tip)

# ── TEST ──
d = QDialog(); d.setWindowTitle("Slider Bubble Debug"); d.setMinimumWidth(400)
lo = QVBoxLayout(d)

# Test 1: Basic AnimLabel timer
lo.addWidget(QLabel("Test 1: AnimLabel counting up:"))
r1 = QHBoxLayout(); l1 = AnimLabel("0%", width=60)
l1.setStyleSheet("font-size:14px; font-weight:bold; color:#D3C6AA;")
r1.addWidget(l1); lo.addLayout(r1)
c = [0]; t = QTimer(); t.timeout.connect(lambda: (c.__setitem__(0,c[0]+1), l1.setText(f"{c[0]}%"))); t.start(60)

# Test 2: SliderWithBubble
lo.addWidget(QLabel("Test 2: SliderWithBubble (press & drag):"))
swb = SliderWithBubble()
lo.addWidget(swb)

# Test 3: Signed SliderWithBubble
lo.addWidget(QLabel("Test 3: Signed (-100 to 100):"))
swb2 = SliderWithBubble(); swb2.setRange(-100, 100)
# Connect slot that uses the label property
def signed_slot(v): swb2.label.setText(f"{v:+d}%")
swb2.valueChanged.connect(signed_slot)
lo.addWidget(swb2)

# Test 4: Large jump button
lo.addWidget(QLabel("Test 4: Large jump:"))
r4 = QHBoxLayout()
l4 = AnimLabel("0%", width=60)
l4.setStyleSheet("font-size:14px; color:#D3C6AA;")
btn = QPushButton("Jump 0→87")
btn.clicked.connect(lambda: l4.setText("87%"))
r4.addWidget(btn); r4.addWidget(l4); lo.addLayout(r4)

# Test 5: Show bubble on command
def show_bubble_temp():
    swb._bubble.show()
    swb._update_bubble_pos()
    QTimer.singleShot(1500, swb._bubble.hide)
b2 = QPushButton("Show bubble 1.5s"); b2.clicked.connect(show_bubble_temp); lo.addWidget(b2)

def ps():
    print(f"l1: _cur={l1._cur:.1f} text='{l1.text()}'")
    print(f"swb slider value={swb.value()} bubble text='{swb.label.text()}' visible={swb._bubble.isVisible()}")
    print(f"swb2 slider value={swb2.value()} bubble text='{swb2.label.text()}' visible={swb2._bubble.isVisible()}")
    print(f"l4: _cur={l4._cur:.1f} text='{l4.text()}'")
b3 = QPushButton("Print state"); b3.clicked.connect(ps); lo.addWidget(b3)

d.exec()
