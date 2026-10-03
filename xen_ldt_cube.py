"""LDT Cube + Hue Ring Docker for Xen-Hue.

LDT = Lights, Darks, Temperature (perceptually uniform color picker).
Based on Anastasiy Color Wheel concept.
- Hue Ring: outer ring for hue selection
- LDT Cube: 2D picker with Temperature (X) and Lights/Darks (Y) preserving Tone Lock
"""

from PyQt6.QtWidgets import QWidget, QHBoxLayout, QVBoxLayout, QLabel
from PyQt6.QtGui import QPainter, QColor, QConicalGradient, QPen, QBrush
from PyQt6.QtCore import Qt, pyqtSignal, QPointF, QRectF
from krita import Krita
import math


class HueRingWidget(QWidget):
    """Outer hue ring for base hue selection."""
    colorPicked = pyqtSignal(QColor)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(180, 180)
        self._hue = 0
        self.setMouseTracking(True)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(10, 10, 160, 160)
        # Conical gradient for hue ring
        grad = QConicalGradient(rect.center(), 0)
        for i in range(360):
            grad.setColorAt(i / 360.0, QColor.fromHsv(i, 255, 255))
        p.setBrush(QBrush(grad))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(rect)
        # Inner hole (transparent center)
        p.setBrush(self.palette().window())
        p.drawEllipse(rect.adjusted(40, 40, -40, -40))

    def mousePressEvent(self, e):
        self._update_hue_from_pos(e.position())

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.MouseButton.LeftButton:
            self._update_hue_from_pos(e.position())

    def _update_hue_from_pos(self, pos):
        center = QPointF(90, 90)
        dx = pos.x() - center.x()
        dy = pos.y() - center.y()
        angle = math.degrees(math.atan2(dy, dx))
        hue = (angle + 360) % 360
        self._hue = int(hue)
        col = QColor.fromHsv(self._hue, 255, 255)
        self.colorPicked.emit(col)


class LDTCubeWidget(QWidget):
    """LDT Cube: X = Temperature (cold-warm), Y = Lights/Darks (Tone Lock)."""
    colorPicked = pyqtSignal(QColor)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(200, 200)
        self.setMouseTracking(True)
        self._base_hue = 0
        self._current_color = QColor.fromHsv(0, 0, 128)
        self._cached_image = None
        self._last_hue = -1

    def setBaseHue(self, hue_or_color):
        if isinstance(hue_or_color, QColor):
            self._base_hue = hue_or_color.hsvHue()
        else:
            self._base_hue = int(hue_or_color)
        self._cached_image = None  # Invalidate cache
        self.update()

    def paintEvent(self, e):
        if self._cached_image is None or self._base_hue != self._last_hue:
            self._render_cube()
            self._last_hue = self._base_hue
        p = QPainter(self)
        p.drawImage(0, 0, self._cached_image)
        # Border
        p.setPen(QPen(QColor("#3a3a3a"), 1))
        p.drawRect(0, 0, 199, 199)

    def _render_cube(self):
        """Pre-render the LDT cube to a QImage for fast display."""
        from PyQt6.QtGui import QImage
        w, h = 200, 200
        img = QImage(w, h, QImage.Format.Format_RGB32)
        # Use byte array for fast pixel manipulation
        for y in range(h):
            for x in range(w):
                temp_t = x / 199.0  # 0 = cold (blue), 1 = warm (orange)
                light_t = 1.0 - y / 199.0  # 1 = light, 0 = dark
                
                # Temperature shift: cold = blue bias (+20 hue), warm = orange bias (-20 hue)
                h_shift = (temp_t - 0.5) * 40  # -20 to +20 degrees
                # Saturation: lower for cold, higher for warm
                s = int(80 + temp_t * 120)
                # Value: full range with Tone Lock (perceived lightness preserved)
                v = int(30 + light_t * 200)
                
                hue = (self._base_hue + h_shift) % 360
                col = QColor.fromHsv(int(hue), max(0, min(255, s)), max(0, min(255, v)))
                # Set pixel via scanline
                ptr = img.scanLine(y)
                ptr[x * 4] = col.blue()      # B
                ptr[x * 4 + 1] = col.green() # G
                ptr[x * 4 + 2] = col.red()   # R
                ptr[x * 4 + 3] = 255         # A
        self._cached_image = img

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._pick_color_from_pos(e.position())

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.MouseButton.LeftButton:
            self._pick_color_from_pos(e.position())

    def _pick_color_from_pos(self, pos):
        x = max(0, min(199, int(pos.x())))
        y = max(0, min(199, int(pos.y())))
        temp_t = x / 199.0
        light_t = 1.0 - y / 199.0
        
        h_shift = (temp_t - 0.5) * 40
        s = int(80 + temp_t * 120)
        v = int(30 + light_t * 200)
        
        hue = (self._base_hue + h_shift) % 360
        col = QColor.fromHsv(int(hue), max(0, min(255, s)), max(0, min(255, v)))
        self._current_color = col
        self.colorPicked.emit(col)


class LDTCubeDocker(QWidget):
    """Main docker widget containing Hue Ring + LDT Cube."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Xen LDT Cube")
        
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(8, 8, 8, 8)
        main_layout.setSpacing(8)
        
        # Title
        title = QLabel("LDT Cube — Lights/Darks/Temperature")
        title.setStyleSheet("color: #D3C6AA; font-size: 11px; font-weight: bold; letter-spacing: 0.5px;")
        main_layout.addWidget(title)
        
        # Hue Ring + Cube row
        picker_layout = QHBoxLayout()
        picker_layout.setSpacing(12)
        
        self.hue_ring = HueRingWidget()
        self.cube = LDTCubeWidget()
        
        self.hue_ring.colorPicked.connect(self.cube.setBaseHue)
        self.hue_ring.colorPicked.connect(self.setFGColor)
        self.cube.colorPicked.connect(self.setFGColor)
        
        picker_layout.addWidget(self.hue_ring)
        picker_layout.addWidget(self.cube)
        picker_layout.addStretch()
        
        main_layout.addLayout(picker_layout)
        
        # Status label
        self.status_label = QLabel("Pick hue from ring, then temperature/lightness from cube")
        self.status_label.setStyleSheet("color: #859289; font-size: 10px;")
        self.status_label.setWordWrap(True)
        main_layout.addWidget(self.status_label)
        main_layout.addStretch()

    def setFGColor(self, color: QColor):
        """Set foreground color in Krita."""
        try:
            view = Krita.instance().activeWindow().activeView()
            if view:
                view.setForeGroundColor(color)
        except Exception:
            pass


# Factory function for Krita docker registration
def create_ldt_cube_docker():
    return LDTCubeDocker()