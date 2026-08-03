try:
    from PyQt6.QtCore import Qt, pyqtSignal
    from PyQt6.QtWidgets import QWidget, QHBoxLayout, QLabel
except:
    from PyQt5.QtCore import Qt, pyqtSignal
    from PyQt5.QtWidgets import QWidget, QHBoxLayout, QLabel

from .animated_slider import AnimatedSlider
from .anim_label import AnimLabel


class InlineValueSlider(QWidget):
    valueChanged = pyqtSignal(int)

    def __init__(self, label="", value_width=48,
                 min=0, max=100, value=0, suffix="%", signed=False,
                 parent=None):
        super().__init__(parent)
        self._suffix = suffix
        self._signed = signed

        self._slider = AnimatedSlider()
        self._slider.setRange(min, max)
        self._slider.setValue(value)

        init_text = f"{value:+d}{suffix}" if signed else f"{value}{suffix}"
        self._value = AnimLabel(init_text, width=value_width)
        self._value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._value.setStyleSheet("font-size:9px; color:#D3C6AA;")

        lo = QHBoxLayout(self)
        lo.setContentsMargins(0, 0, 0, 0)
        lo.setSpacing(6)
        lo.addWidget(self._slider, 1)

        if label:
            self._label = QLabel(label)
            self._label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._label.setStyleSheet("font-size:9px; color:#aaa;")
            lo.addWidget(self._label)

        lo.addWidget(self._value)

        self._slider.valueChanged.connect(self._on_value)

    @property
    def label(self):
        return self._value

    def _on_value(self, v):
        if self._signed:
            self._value.setText(f"{v:+d}{self._suffix}")
        else:
            self._value.setText(f"{v}{self._suffix}")
        self.valueChanged.emit(v)

    def setValue(self, v):
        self._slider.setValue(v)

    def value(self):
        return self._slider.value()

    def setRange(self, mn, mx):
        self._slider.setRange(mn, mx)

    def minimum(self):
        return self._slider._min

    def maximum(self):
        return self._slider._max

    def setToolTip(self, tip):
        self._slider.setToolTip(tip)
