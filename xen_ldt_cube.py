"""Xen LDT Magic Cube — MagicPicker-style 3D Isometric Color Picker.

LDT = Lights, Darks, Temperature (perceptually uniform color picker).
Based on Anastasiy Color Wheel / MagicPicker concept.
- Outer: Thick circular hue wheel (spectral rainbow)
- Inner: 3D isometric cube with 3 visible faces (Top, Left/Shadow, Right/Light)
"""

from PyQt6.QtWidgets import QWidget, QDockWidget, QVBoxLayout, QHBoxLayout, QLabel
from PyQt6.QtGui import (
    QPainter, QColor, QConicalGradient, QPen, QBrush, QLinearGradient,
    QPolygonF, QPainterPath
)
from PyQt6.QtCore import Qt, pyqtSignal, QPointF, QRectF, QSize
from krita import Krita
import math


class MagicHueWheel(QWidget):
    """Thick circular hue wheel with indicator."""
    colorPicked = pyqtSignal(QColor)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._hue = 0
        self._indicator_angle = 0
        self._wheel_radius = 160
        self._wheel_thickness = 18
        self._indicator_rect = QRectF(0, 0, 14, 22)
        self.setMouseTracking(True)
        self.setMinimumSize(360, 360)

    def sizeHint(self):
        return QSize(380, 380)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        center = self.rect().center()
        outer_radius = self._wheel_radius
        inner_radius = outer_radius - self._wheel_thickness

        # Draw hue wheel with conical gradient
        rect = QRectF(
            center.x() - outer_radius, center.y() - outer_radius,
            outer_radius * 2, outer_radius * 2
        )
        grad = QConicalGradient(center, 0)
        for i in range(360):
            grad.setColorAt(i / 360.0, QColor.fromHsv(i, 255, 255))
        p.setBrush(QBrush(grad))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(rect)

        # Cut out inner hole
        inner_rect = QRectF(
            center.x() - inner_radius, center.y() - inner_radius,
            inner_radius * 2, inner_radius * 2
        )
        p.setBrush(self.palette().window())
        p.drawEllipse(inner_rect)

        # Draw hue indicator on ring
        angle_rad = math.radians(self._indicator_angle)
        ind_x = center.x() + (outer_radius + inner_radius) / 2 * math.cos(angle_rad)
        ind_y = center.y() + (outer_radius + inner_radius) / 2 * math.sin(angle_rad)
        
        # Rounded rect indicator
        ind_rect = QRectF(0, 0, 14, 22)
        ind_rect.moveCenter(QPointF(ind_x, ind_y))
        p.setBrush(QColor(255, 255, 255, 220))
        p.setPen(QPen(QColor(0, 0, 0, 180), 1.5))
        p.drawRoundedRect(ind_rect, 3, 3)

    def setHue(self, hue: int):
        self._hue = hue % 360
        self._indicator_angle = (hue - 90) % 360  # 0° at top
        self.update()

    def mousePressEvent(self, e):
        self._update_hue_from_pos(e.position())

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.MouseButton.LeftButton:
            self._update_hue_from_pos(e.position())

    def _update_hue_from_pos(self, pos: QPointF):
        center = self.rect().center()
        dx = pos.x() - center.x()
        dy = pos.y() - center.y()
        angle = math.degrees(math.atan2(dy, dx))
        hue = int((angle + 360) % 360)
        self._hue = hue
        self._indicator_angle = (hue - 90) % 360
        col = QColor.fromHsv(hue, 255, 255)
        self.colorPicked.emit(col)


class MagicCubeWidget(QWidget):
    """3D Isometric LDT Cube with 3 visible faces."""
    colorPicked = pyqtSignal(QColor)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._base_hue = 0
        self._cube_size = 120
        self._face_polygons = {}
        self._gradients = {}
        self._current_color = QColor.fromHsv(0, 200, 128)
        self._indicator_pos = QPointF(0, 0)  # local coords in cube space
        self._indicator_visible = False
        self.setMouseTracking(True)
        self.setMinimumSize(280, 280)
        self._recalc_geometry()

    def _recalc_geometry(self):
        """Calculate isometric cube face polygons."""
        w = self.width()
        h = self.height()
        cx = w / 2
        cy = h / 2
        s = self._cube_size

        # Isometric projection (30° angle)
        # 3D to 2D: x_2d = (x_3d - y_3d) * cos30, y_2d = (x_3d + y_3d) * sin30 - z_3d
        cos30 = math.cos(math.radians(30))
        sin30 = math.sin(math.radians(30))
        iso_x = s * cos30
        iso_y = s * sin30

        # Center point (where cube sits)
        c = QPointF(cx, cy)

        # TOP face (horizontal plane at z = s/2)
        # 4 corners: (-s/2, -s/2, s/2), (s/2, -s/2, s/2), (s/2, s/2, s/2), (-s/2, s/2, s/2)
        top_pts = [
            QPointF(c.x() - iso_x, c.y() - iso_y - s/2),  # back-left
            QPointF(c.x() + iso_x, c.y() - iso_y - s/2),  # back-right
            QPointF(c.x() + iso_x, c.y() + iso_y - s/2),  # front-right
            QPointF(c.x() - iso_x, c.y() + iso_y - s/2),  # front-left
        ]
        self._face_polygons['top'] = QPolygonF(top_pts)

        # LEFT face (shadow side, facing front-left)
        # corners: (-s/2, -s/2, -s/2) to (-s/2, s/2, s/2)
        left_pts = [
            QPointF(c.x() - iso_x, c.y() - iso_y - s/2),  # top-back-left
            QPointF(c.x() - iso_x, c.y() + iso_y - s/2),  # top-front-left
            QPointF(c.x() - iso_x, c.y() + iso_y + s/2),  # bottom-front-left
            QPointF(c.x() - iso_x, c.y() - iso_y + s/2),  # bottom-back-left
        ]
        self._face_polygons['left'] = QPolygonF(left_pts)

        # RIGHT face (light side, facing front-right)
        # corners: (s/2, -s/2, -s/2) to (s/2, s/2, s/2)
        right_pts = [
            QPointF(c.x() + iso_x, c.y() - iso_y - s/2),  # top-back-right
            QPointF(c.x() + iso_x, c.y() - iso_y + s/2),  # bottom-back-right
            QPointF(c.x() + iso_x, c.y() + iso_y + s/2),  # bottom-front-right
            QPointF(c.x() + iso_x, c.y() + iso_y - s/2),  # top-front-right
        ]
        self._face_polygons['right'] = QPolygonF(right_pts)

        # Update gradients
        self._update_gradients()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._recalc_geometry()

    def _update_gradients(self):
        """Regenerate gradients for all 3 faces based on current base hue."""
        h = self._base_hue / 360.0

        # TOP face: pure hue at full chroma, slight lightness variation
        # gradient from center (brighter) to edges
        top_grad = QLinearGradient()
        top_grad.setStart(0, 0)
        top_grad.setFinalStop(1, 1)
        top_grad.setCoordinateMode(QLinearGradient.CoordinateMode.ObjectBoundingMode)
        top_grad.setColorAt(0, QColor.fromHslF(h, 1.0, 0.55))  # center bright
        top_grad.setColorAt(1, QColor.fromHslF(h, 0.85, 0.45))  # edges darker
        self._gradients['top'] = top_grad

        # LEFT face (shadow): hue -> black
        left_grad = QLinearGradient()
        left_grad.setStart(0, 0)
        left_grad.setFinalStop(1, 1)
        left_grad.setCoordinateMode(QLinearGradient.CoordinateMode.ObjectBoundingMode)
        left_grad.setColorAt(0, QColor.fromHslF(h, 1.0, 0.5))   # top edge (lit)
        left_grad.setColorAt(0.5, QColor.fromHslF(h, 0.9, 0.25)) # middle
        left_grad.setColorAt(1, QColor(0, 0, 0))                 # bottom black
        self._gradients['left'] = left_grad

        # RIGHT face (light): hue slightly desaturated -> white/light gray
        right_grad = QLinearGradient()
        right_grad.setStart(0, 0)
        right_grad.setFinalStop(1, 1)
        right_grad.setCoordinateMode(QLinearGradient.CoordinateMode.ObjectBoundingMode)
        right_grad.setColorAt(0, QColor.fromHslF(h, 0.8, 0.55))  # top edge
        right_grad.setColorAt(0.5, QColor.fromHslF(h, 0.5, 0.75)) # middle lighter
        right_grad.setColorAt(1, QColor(245, 245, 245))           # near white
        self._gradients['right'] = right_grad

    def setBaseHue(self, hue_or_color):
        if isinstance(hue_or_color, QColor):
            self._base_hue = hue_or_color.hsvHue()
        else:
            self._base_hue = int(hue_or_color) % 360
        self._update_gradients()
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        # Draw cube faces in correct order: left, right, top (back to front)
        # LEFT face (shadow side) - drawn first
        if 'left' in self._face_polygons:
            p.setBrush(QBrush(self._gradients['left']))
            p.setPen(QPen(QColor(255, 255, 255, 40), 1.5))
            p.drawPolygon(self._face_polygons['left'])

        # RIGHT face (light side)
        if 'right' in self._face_polygons:
            p.setBrush(QBrush(self._gradients['right']))
            p.setPen(QPen(QColor(255, 255, 255, 40), 1.5))
            p.drawPolygon(self._face_polygons['right'])

        # TOP face - drawn last (on top)
        if 'top' in self._face_polygons:
            p.setBrush(QBrush(self._gradients['top']))
            p.setPen(QPen(QColor(255, 255, 255, 60), 1.5))
            p.drawPolygon(self._face_polygons['top'])

        # Draw edge highlights for 3D effect
        self._draw_edges(p)

        # Draw click indicator inside cube
        if self._indicator_visible:
            self._draw_indicator(p)

    def _draw_edges(self, p):
        """Draw hard edges between faces for 3D definition."""
        # Vertical edge between left and right
        if 'left' in self._face_polygons and 'right' in self._face_polygons:
            left_poly = self._face_polygons['left']
            right_poly = self._face_polygons['right']
            # Front-bottom edge of left face
            p.setPen(QPen(QColor(0, 0, 0, 100), 1.5))
            p.drawLine(left_poly[1], left_poly[2])
            # Front-bottom edge of right face
            p.setPen(QPen(QColor(255, 255, 255, 30), 1.5))
            p.drawLine(right_poly[2], right_poly[3])

    def _draw_indicator(self, p):
        """Draw click indicator inside cube."""
        p.setBrush(QColor(255, 255, 255, 50))
        p.setPen(QPen(QColor(0, 0, 0, 180), 1.5))
        p.drawEllipse(self._indicator_pos, 6, 6)

    def setIndicatorPos(self, pos: QPointF):
        """Set indicator position in widget coordinates."""
        self._indicator_pos = pos
        self._indicator_visible = True
        self.update()

    def clearIndicator(self):
        self._indicator_visible = False
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._pick_color_from_pos(e.position())

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.MouseButton.LeftButton:
            self._pick_color_from_pos(e.position())

    def _pick_color_from_pos(self, pos: QPointF):
        """Calculate color from click position inside cube."""
        # Find which face was clicked
        clicked_face = None
        for face_name, poly in self._face_polygons.items():
            if poly.containsPoint(pos, Qt.FillRule.WindingFill):
                clicked_face = face_name
                break

        if not clicked_face:
            return

        # Set indicator
        self.setIndicatorPos(pos)

        # Calculate color based on face and position within face
        # Use barycentric coordinates or simple projection
        w = self.width()
        h = self.height()
        cx = w / 2
        cy = h / 2
        s = self._cube_size

        # Normalize position relative to cube center
        rel_x = (pos.x() - cx) / (s * math.cos(math.radians(30)))
        rel_y = (pos.y() - cy) / (s * math.sin(math.radians(30)))

        # Lightness from Y (0.1 to 0.95)
        lightness = max(0.1, min(0.95, 0.5 - rel_y * 0.8))

        # Temperature from X (-0.5 to 0.5 -> -15 to +15 hue shift)
        temp = max(-0.5, min(0.5, rel_x))
        hue_shift = temp * 30  # -15 to +15 degrees

        # Base hue + temperature shift
        final_hue = (self._base_hue + hue_shift) % 360

        # Saturation and Lightness based on face
        if clicked_face == 'left':
            # Shadow face: darker, full saturation
            s = 0.9
            l = lightness * 0.5  # darker
        elif clicked_face == 'right':
            # Light face: lighter, slightly desaturated
            s = 0.7
            l = lightness * 1.2  # lighter
        else:  # top
            # Top face: pure hue
            s = 0.95
            l = lightness

        l = max(0.1, min(0.95, l))
        s = max(0.3, min(1.0, s))

        col = QColor.fromHslF(final_hue / 360.0, s, l)
        self.colorPicked.emit(col)


class MagicCubeDockWidget(QDockWidget):
    """Main docker containing Hue Wheel + 3D LDT Cube."""
    def __init__(self, parent=None):
        super().__init__("Xen LDT Magic Cube", parent)
        self.setObjectName("xen_magic_cube_docker")
        self.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas)

        content = QWidget()
        self.setWidget(content)

        main_layout = QVBoxLayout(content)
        main_layout.setContentsMargins(8, 8, 8, 8)
        main_layout.setSpacing(8)

        # Title
        title = QLabel("LDT Magic Cube — Lights/Darks/Temperature")
        title.setStyleSheet("color: #D3C6AA; font-size: 11px; font-weight: bold; letter-spacing: 0.5px;")
        main_layout.addWidget(title)

        # Hue Wheel + Cube stacked (wheel wraps around cube)
        self.hue_wheel = MagicHueWheel()
        self.cube = MagicCubeWidget()

        # Connect signals
        self.hue_wheel.colorPicked.connect(self.cube.setBaseHue)
        self.hue_wheel.colorPicked.connect(self.setFGColor)
        self.cube.colorPicked.connect(self.setFGColor)

        # Layout: wheel as background, cube centered
        wheel_layout = QVBoxLayout()
        wheel_layout.addWidget(self.hue_wheel, alignment=Qt.AlignmentFlag.AlignCenter)
        wheel_layout.addWidget(self.cube, alignment=Qt.AlignmentFlag.AlignCenter)

        main_layout.addLayout(wheel_layout)
        main_layout.addStretch()

    def setFGColor(self, color: QColor):
        """Set foreground color in Krita."""
        try:
            view = Krita.instance().activeWindow().activeView()
            if view:
                view.setForeGroundColor(color)
        except Exception:
            pass


def create_magic_cube_docker():
    return MagicCubeDockWidget()