import re
try:
    from PyQt6.QtCore import Qt, QTimer, QEasingCurve
    from PyQt6.QtWidgets import QLabel
except:
    from PyQt5.QtCore import Qt, QTimer, QEasingCurve
    from PyQt5.QtWidgets import QLabel


class AnimLabel(QLabel):
    def __init__(self, text, width=42, align=Qt.AlignmentFlag.AlignRight, parent=None):
        super().__init__(text, parent)
        self.setFixedWidth(width)
        self.setAlignment(align)
        self._src = 0.0
        self._dst = 0.0
        self._pos = 0.0
        self._t = QTimer(self)
        self._t.setInterval(16)
        self._t.timeout.connect(self._tick)
        self._fmt_text = text
        m = re.search(r"(-?\d+)", text)
        self._cur = float(m.group(1)) if m else 0.0
        self._dur = 100

    @staticmethod
    def _fmt(fmt, val):
        has_pct = "%" in fmt
        has_sign = "+" in fmt
        n = int(round(val))
        if has_sign:
            return f"{n:+d}{'%' if has_pct else ''}"
        return f"{n}{'%' if has_pct else ''}"

    @staticmethod
    def _ease(t):
        return 1 - (1 - t) ** 3

    def _tick(self):
        self._pos += 16.0 / self._dur
        if self._pos >= 1.0:
            self._pos = 1.0
            self._t.stop()
        v = self._src + self._ease(self._pos) * (self._dst - self._src)
        self._cur = v
        QLabel.setText(self, self._fmt(self._fmt_text, v))

    def setText(self, text):
        m = re.search(r"(-?\d+)", text)
        if not m:
            QLabel.setText(self, text)
            return
        target = float(m.group(1))
        self._fmt_text = text
        old_cur = self._cur
        self._cur = target
        self._src = old_cur
        self._dst = target
        self._pos = 0.0
        self._t.start()
        QLabel.setText(self, self._fmt(text, old_cur))
