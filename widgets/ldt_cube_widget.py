"""Xen LDT Magic Cube Widget — MagicPicker-style 3D isometric color picker.

This widget is a passive receiver of lighting state from the main docker.
It does NOT store its own lighting state — it receives it via set_lighting_state().
"""

from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel
from PyQt6.QtGui import (
    QPainter, QColor, QConicalGradient, QPen, QBrush, QLinearGradient,
    QPolygonF, QPainterPath
)
from PyQt6.QtCore import Qt, pyqtSignal, QPointF, QRectF, QSize, QTimer
from krita import Krita
import math


class MagicHueWheel(QWidget):
    """Thick circular hue wheel with indicator."""
    colorPicked = pyqtSignal(QColor)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._hue = 0
        self._indicator_angle = 0
        self._wheel_radius = 140
        self._wheel_thickness = 18
        self.setMouseTracking(True)
        self.setMinimumSize(320, 320)

    def sizeHint(self):
        return QSize(340, 340)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        center = self.rect().center()
        center_f = QPointF(center)
        outer_radius = self._wheel_radius
        inner_radius = outer_radius - self._wheel_thickness

        # Draw hue wheel with conical gradient
        rect = QRectF(
            center.x() - outer_radius, center.y() - outer_radius,
            outer_radius * 2, outer_radius * 2
        )
        grad = QConicalGradient(center_f, 0)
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
    """3D Isometric LDT Cube with 3 visible faces (Top, Left/Shadow, Right/Light).
    
    This widget is STATELESS — it receives all lighting state via set_lighting_state()
    and base hue via setBaseHue() or setBaseColor().
    """
    colorPicked = pyqtSignal(QColor)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._base_hue = 0
        self._cube_size = 100
        self._face_polygons = {}
        self._gradients = {}
        self._current_color = QColor.fromHsv(0, 200, 128)
        self._indicator_pos = QPointF(0, 0)
        self._indicator_visible = False
        self.setMouseTracking(True)
        self.setMinimumSize(240, 240)
        self.setMaximumSize(240, 240)
        
        # Lighting state (received from main docker)
        self._lighting = {
            'temp_k': 6500,
            'tint': 0.0,
            'exposure_ev': 2.32,
            'ambient_intensity': 0.35,
            'key_intensity': 0.50,
            'bounce_intensity': 0.20,
            'depth': 0.0,
            'ambient_color': QColor.fromHsv(210, 200, 255),
            'bounce_color': QColor.fromHsv(30, 180, 255),
            'key_color': QColor.fromHsv(45, 100, 255),
        }
        
        self._recalc_geometry()

    def set_lighting_state(self, lighting_dict: dict):
        """Receive lighting state from main docker and update gradients."""
        self._lighting.update(lighting_dict)
        self._update_gradients()
        self.update()

    def setBaseHue(self, hue_or_color):
        """Set base hue from hue wheel or atlas color."""
        if isinstance(hue_or_color, QColor):
            self._base_hue = hue_or_color.hsvHue()
        else:
            self._base_hue = int(hue_or_color) % 360
        self._update_gradients()
        self.update()

    def setBaseColor(self, color: QColor):
        """Set base color from COLOR ATLAS selection."""
        self._base_hue = color.hsvHue()
        self._update_gradients()
        self.update()

    def _recalc_geometry(self):
        """Calculate isometric cube face polygons."""
        w = self.width()
        h = self.height()
        cx = w / 2
        cy = h / 2
        s = self._cube_size

        # Isometric projection (30° angle)
        cos30 = math.cos(math.radians(30))
        sin30 = math.sin(math.radians(30))
        iso_x = s * cos30
        iso_y = s * sin30

        # Center point
        c = QPointF(cx, cy)

        # TOP face
        top_pts = [
            QPointF(c.x() - iso_x, c.y() - iso_y - s/2),
            QPointF(c.x() + iso_x, c.y() - iso_y - s/2),
            QPointF(c.x() + iso_x, c.y() + iso_y - s/2),
            QPointF(c.x() - iso_x, c.y() + iso_y - s/2),
        ]
        self._face_polygons['top'] = QPolygonF(top_pts)

        # LEFT face (shadow)
        left_pts = [
            QPointF(c.x() - iso_x, c.y() - iso_y - s/2),
            QPointF(c.x() - iso_x, c.y() + iso_y - s/2),
            QPointF(c.x() - iso_x, c.y() + iso_y + s/2),
            QPointF(c.x() - iso_x, c.y() - iso_y + s/2),
        ]
        self._face_polygons['left'] = QPolygonF(left_pts)

        # RIGHT face (light)
        right_pts = [
            QPointF(c.x() + iso_x, c.y() - iso_y - s/2),
            QPointF(c.x() + iso_x, c.y() - iso_y + s/2),
            QPointF(c.x() + iso_x, c.y() + iso_y + s/2),
            QPointF(c.x() + iso_x, c.y() + iso_y - s/2),
        ]
        self._face_polygons['right'] = QPolygonF(right_pts)

        self._update_gradients()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._recalc_geometry()

    def _update_gradients(self):
        """Regenerate gradients for all 3 faces based on current base hue AND lighting state."""
        h = self._base_hue / 360.0
        L = self._lighting
        
        # Temperature shift for white/black points
        temp_k = L.get('temp_k', 6500)
        if temp_k < 5000:
            # Warm temp -> yellowish highlights
            warm_t = (5000 - temp_k) / 2000.0
            highlight_tint = QColor.fromHsv(45, int(100 * warm_t), 255)
        elif temp_k > 7500:
            # Cool temp -> bluish highlights
            cool_t = min(1.0, (temp_k - 7500) / 2500.0)
            highlight_tint = QColor.fromHsv(220, int(100 * cool_t), 255)
        else:
            highlight_tint = QColor(255, 255, 255)
        
        # Exposure affects overall brightness
        exposure = L.get('exposure_ev', 2.32)
        exposure_mult = max(0.3, min(2.0, exposure / 2.32))
        
        # Ambient lifts black point
        amb_int = L.get('ambient_intensity', 0.35)
        amb_color = L.get('ambient_color', QColor.fromHsv(210, 200, 255))
        black_r = int(amb_color.redF() * amb_int * 40)
        black_g = int(amb_color.greenF() * amb_int * 40)
        black_b = int(amb_color.blueF() * amb_int * 40)
        black_point = QColor(min(255, black_r), min(255, black_g), min(255, black_b))
        
        # Key intensity affects contrast
        key_int = L.get('key_intensity', 0.50)
        
        # Bounce color tints shadow face
        bounce_int = L.get('bounce_intensity', 0.20)
        bounce_color = L.get('bounce_color', QColor.fromHsv(30, 180, 255))
        
        # TOP face: pure hue at full chroma, slight lightness variation
        top_grad = QLinearGradient()
        top_grad.setStart(0, 0)
        top_grad.setFinalStop(1, 1)
        top_grad.setCoordinateMode(QLinearGradient.CoordinateMode.ObjectBoundingMode)
        # Center bright, edges slightly darker
        c_center = QColor.fromHslF(h, 1.0, min(0.7, 0.55 * exposure_mult))
        c_edge = QColor.fromHslF(h, 0.85, min(0.55, 0.45 * exposure_mult))
        top_grad.setColorAt(0, c_center)
        top_grad.setColorAt(1, c_edge)
        self._gradients['top'] = top_grad

        # LEFT face (shadow): hue -> black_point (lifted by ambient)
        left_grad = QLinearGradient()
        left_grad.setStart(0, 0)
        left_grad.setFinalStop(1, 1)
        left_grad.setCoordinateMode(QLinearGradient.CoordinateMode.ObjectBoundingMode)
        # Top edge of shadow face (lit by key)
        c_left_top = QColor.fromHslF(h, 1.0, 0.5 * key_int)
        # Middle
        c_left_mid = QColor.fromHslF(h, 0.9, 0.25)
        # Bottom black point (lifted by ambient)
        left_grad.setColorAt(0, c_left_top)
        left_grad.setColorAt(0.5, c_left_mid)
        left_grad.setColorAt(1, black_point)
        # Add bounce tint at bottom
        if bounce_int > 0.05:
            bounce_blend = QColor(
                int(black_point.redF() * 0.7 + bounce_color.redF() * 0.3 * bounce_int),
                int(black_point.greenF() * 0.7 + bounce_color.greenF() * 0.3 * bounce_int),
                int(black_point.blueF() * 0.7 + bounce_color.blueF() * 0.3 * bounce_int)
            )
            left_grad.setColorAt(0.85, bounce_blend)
        self._gradients['left'] = left_grad

        # RIGHT face (light): hue slightly desaturated -> highlight_tint
        right_grad = QLinearGradient()
        right_grad.setStart(0, 0)
        right_grad.setFinalStop(1, 1)
        right_grad.setCoordinateMode(QLinearGradient.CoordinateMode.ObjectBoundingMode)
        c_right_top = QColor.fromHslF(h, 0.8, min(0.65, 0.55 * exposure_mult))
        c_right_mid = QColor.fromHslF(h, 0.5, min(0.8, 0.7 * exposure_mult))
        c_right_end = highlight_tint.lighter(int(100 + 30 * (exposure_mult - 1)))
        right_grad.setColorAt(0, c_right_top)
        right_grad.setColorAt(0.5, c_right_mid)
        right_grad.setColorAt(1, c_right_end)
        self._gradients['right'] = right_grad

    def set_lighting_state(self, lighting_dict: dict):
        """Receive lighting state from main docker and update gradients."""
        self._lighting.update(lighting_dict)
        self._update_gradients()
        self.update()

    def setBaseHue(self, hue_or_color):
        if isinstance(hue_or_color, QColor):
            self._base_hue = hue_or_color.hsvHue()
        else:
            self._base_hue = int(hue_or_color) % 360
        self._update_gradients()
        self.update()

    def setBaseColor(self, color: QColor):
        self._base_hue = color.hsvHue()
        self._update_gradients()
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        # Draw cube faces in correct order: left, right, top (back to front)
        if 'left' in self._face_polygons:
            p.setBrush(QBrush(self._gradients['left']))
            p.setPen(QPen(QColor(255, 255, 255, 40), 1.5))
            p.drawPolygon(self._face_polygons['left'])

        if 'right' in self._face_polygons:
            p.setBrush(QBrush(self._gradients['right']))
            p.setPen(QPen(QColor(255, 255, 255, 40), 1.5))
            p.drawPolygon(self._face_polygons['right'])

        if 'top' in self._face_polygons:
            p.setBrush(QBrush(self._gradients['top']))
            p.setPen(QPen(QColor(255, 255, 255, 60), 1.5))
            p.drawPolygon(self._face_polygons['top'])

        # Draw edge highlights for 3D definition
        self._draw_edges(p)

        # Draw click indicator inside cube
        if self._indicator_visible:
            self._draw_indicator(p)

    def _draw_edges(self, p):
        if 'left' in self._face_polygons and 'right' in self._face_polygons:
            left_poly = self._face_polygons['left']
            right_poly = self._face_polygons['right']
            p.setPen(QPen(QColor(0, 0, 0, 100), 1.5))
            p.drawLine(left_poly[1], left_poly[2])
            p.setPen(QPen(QColor(255, 255, 255, 30), 1.5))
            p.drawLine(right_poly[2], right_poly[3])

    def _draw_indicator(self, p):
        p.setBrush(QColor(255, 255, 255, 50))
        p.setPen(QPen(QColor(0, 0, 0, 180), 1.5))
        p.drawEllipse(self._indicator_pos, 6, 6)

    def setIndicatorPos(self, pos: QPointF):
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
        clicked_face = None
        for face_name, poly in self._face_polygons.items():
            if poly.containsPoint(pos, Qt.FillRule.WindingFill):
                clicked_face = face_name
                break

        if not clicked_face:
            return

        self.setIndicatorPos(pos)

        w = self.width()
        h = self.height()
        cx = w / 2
        cy = h / 2
        s = self._cube_size

        cos30 = math.cos(math.radians(30))
        sin30 = math.sin(math.radians(30))
        
        rel_x = (pos.x() - cx) / (s * cos30)
        rel_y = (pos.y() - cy) / (s * sin30)

        lightness = max(0.1, min(0.95, 0.5 - rel_y * 0.8))
        temp = max(-0.5, min(0.5, rel_x))
        hue_shift = temp * 30

        final_hue = (self._base_hue + hue_shift) % 360

        if clicked_face == 'left':
            s = 0.9
            l = lightness * 0.5
        elif clicked_face == 'right':
            s = 0.7
            l = lightness * 1.2
        else:
            s = 0.95
            l = lightness

        l = max(0.1, min(0.95, l))
        s = max(0.3, min(1.0, s))

        col = QColor.fromHslF(final_hue / 360.0, s, l)
        self.colorPicked.emit(col)