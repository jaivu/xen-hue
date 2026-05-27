try:
    from PyQt6.QtCore import Qt, pyqtSignal
    from PyQt6.QtWidgets import QWidget, QVBoxLayout, QLabel
except:
    from PyQt5.QtCore import Qt, pyqtSignal
    from PyQt5.QtWidgets import QWidget, QVBoxLayout, QLabel

from .animated_slider import AnimatedSlider
from .anim_label import AnimLabel


class SliderWithBubble(QWidget):
    valueChanged = pyqtSignal(int)

    BUBBLE_H = 24
    GAP = 4

    def __init__(self, orientation=Qt.Horizontal, parent=None):
        super().__init__(parent)
        self._slider = AnimatedSlider(orientation)

        self._bubble = AnimLabel("0%", parent=self, width=48)
        self._bubble.setAlignment(Qt.AlignCenter)
        self._bubble.setFixedSize(48, self.BUBBLE_H)
        self._bubble.setStyleSheet("""
            QLabel {
                background: #1E2326;
                color: white;
                border-radius: 6px;
                padding: 2px 4px;
                font-size: 11px;
                font-weight: bold;
            }
        """)
        self._bubble.hide()

        top_margin = self.BUBBLE_H + self.GAP
        lo = QVBoxLayout(self)
        lo.setContentsMargins(0, top_margin, 0, 0)
        lo.setSpacing(0)
        lo.addWidget(self._slider)

        self.setMinimumHeight(top_margin + self._slider.minimumHeight())
        self.setMinimumWidth(48)

        self._slider.valueChanged.connect(self._on_value)
        self._slider.sliderPressed.connect(self._on_press)
        self._slider.sliderReleased.connect(self._on_release)

    @property
    def label(self):
        return self._bubble

    def _thumb_x(self):
        s = self._slider
        tw = s.width() - s.THUMB_D
        if tw <= 0:
            return 8
        r = (s.value() - s._min) / (s._max - s._min) if s._max > s._min else 0
        return s.THUMB_D / 2 + r * tw

    def _update_bubble_pos(self):
        cx = self._thumb_x()
        bx = int(cx - self._bubble.width() / 2)
        self._bubble.move(bx, 0)

    def _on_value(self, v):
        self._update_bubble_pos()
        self.valueChanged.emit(v)

    def _on_press(self):
        self._update_bubble_pos()
        self._bubble.show()

    def _on_release(self):
        self._bubble.hide()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._bubble.isVisible():
            self._update_bubble_pos()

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
