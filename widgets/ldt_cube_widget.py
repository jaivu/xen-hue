"""Xen LDT Magic Cube — MagicPicker-style 3D isometric color picker fully connected to main docker.

This widget is a passive receiver of lighting state from the main docker.
It receives lighting state via set_lighting_state() and base color via set_base_color().
"""

from PyQt6.QtWidgets import QWidget
from PyQt6.QtGui import (
    QPainter, QColor, QPen, QBrush, QLinearGradient, QPolygonF,
    QConicalGradient, QRadialGradient
)
from PyQt6.QtCore import Qt, pyqtSignal, QPointF, QRectF, QSize
import math


class XenLDTMagicCubeWidget(QWidget):
    """MagicPicker-style 3D isometric cube inside a hue ring.
    
    Receives lighting state from main docker and renders 3D cube with
    proper lighting applied to all three faces.
    """
    colorPicked = pyqtSignal(QColor)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(340, 340)
        self.setMouseTracking(True)
        
        # --- Configuration ---
        self._wheel_radius = 145
        self._wheel_thickness = 18
        self._cube_size = 110
        self._indicator_size_ring = QSize(14, 22)
        self._indicator_size_cube = 7
        
        # --- State ---
        self._base_hue = 0          # 0-360, from hue ring or atlas
        self._cube_pick_pos = None  # normalized pos in cube face
        self._cube_pick_face = None # 'top', 'left', 'right'
        self._last_click_on_ring = False
        
        # Lighting state (received from main docker)
        self._lighting = {
            'temp_k': 6500,
            'tint': 0.0,
            'exposure': 0.0,
            'ambient': 0.35,
            'key': 0.50,
            'bounce': 0.20,
            'depth': 0.0,
        }
        
        # Precomputed geometry
        self._ring_center = QPointF(0, 0)
        self._cube_center = QPointF(0, 0)
        self._cube_polygons = {}
        self._gradients = {}
        self._face_colors = {}  # computed lit colors per face

    # ============================================================
    # PUBLIC API - Called by main docker
    # ============================================================
    
    def set_lighting_state(self, lighting_dict: dict):
        """Receive lighting state from main docker."""
        self._lighting.update(lighting_dict)
        self._update_gradients()
        self.update()

    def set_base_color(self, color: QColor):
        """Set base color from COLOR ATLAS selection."""
        self._base_hue = color.hslHue()
        self._update_gradients()
        self.update()

    def set_base_hue(self, hue: int):
        """Set base hue from hue ring."""
        self._base_hue = hue % 360
        self._update_gradients()
        self.update()

    def get_current_color(self) -> QColor:
        """Return the currently picked color from cube interaction."""
        if self._cube_pick_pos is not None and self._cube_pick_face:
            return self._color_from_cube_pick(self._cube_pick_face, self._cube_pick_pos)
        # Default: return base color at mid lightness
        return QColor.fromHslF(self._base_hue / 360.0, 0.85, 0.55)

    # ============================================================
    # GEOMETRY
    # ============================================================
    
    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._recalc_geometry()

    def _recalc_geometry(self):
        """Calculate ring center, cube center, and cube face polygons."""
        w = self.width()
        h = self.height()
        cx = w / 2
        cy = h / 2 + 10  # slightly lower for visual balance
        
        self._ring_center = QPointF(cx, cy)
        self._cube_center = QPointF(cx, cy)
        
        s = self._cube_size
        # Isometric projection constants
        iso_x = s * 0.6    # horizontal projection of cube edge
        iso_y = s * 0.35   # vertical projection of cube edge
        h_half = s * 0.15  # half-height of top face
        h_full = s * 0.8   # full height of cube
        
        # TOP face (diamond)
        self._cube_polygons['top'] = QPolygonF([
            QPointF(cx, cy - s * 0.85),           # back
            QPointF(cx + iso_x, cy - iso_y - h_half),  # right
            QPointF(cx, cy + iso_y - h_half),     # front
            QPointF(cx - iso_x, cy - iso_y - h_half),  # left
        ])
        
        # LEFT face (shadow side)
        self._cube_polygons['left'] = QPolygonF([
            QPointF(cx - iso_x, cy - iso_y - h_half),  # top-back
            QPointF(cx, cy + iso_y - h_half),          # top-front
            QPointF(cx, cy + iso_y + h_full),          # bottom-front
            QPointF(cx - iso_x, cy - iso_y + h_half),  # bottom-back
        ])
        
        # RIGHT face (light side)
        self._cube_polygons['right'] = QPolygonF([
            QPointF(cx + iso_x, cy - iso_y - h_half),  # top-back
            QPointF(cx + iso_x, cy - iso_y + h_half),  # bottom-back
            QPointF(cx, cy + iso_y + h_full),          # bottom-front
            QPointF(cx, cy + iso_y - h_half),          # top-front
        ])
        
        self._update_gradients()

    # ============================================================
    # LIGHTING COMPUTATION
    # ============================================================
    
    def _update_gradients(self):
        """Regenerate gradients for all 3 faces based on base hue AND lighting state."""
        h = self._base_hue / 360.0
        L = self._lighting
        
        # --- Temperature shift ---
        temp_k = L.get('temp_k', 6500)
        if temp_k < 5000:
            warm_t = min(1.0, (5000 - temp_k) / 2000.0)
            temp_shift = warm_t * 12
            highlight_tint = QColor.fromHsv(45, int(100 * warm_t), 255)
        elif temp_k > 7500:
            cool_t = min(1.0, (temp_k - 7500) / 2500.0)
            temp_shift = -cool_t * 12
            highlight_tint = QColor.fromHsv(220, int(100 * cool_t), 255)
        else:
            temp_shift = 0
            highlight_tint = QColor(255, 255, 255)
        
        final_hue = (self._base_hue + temp_shift) % 360
        h_final = final_hue / 360.0
        
        # --- Exposure ---
        exposure = L.get('exposure', 0.0)
        exposure_mult = max(0.3, min(2.0, 1.0 + exposure * 0.08))
        
        # --- Ambient lifts black point ---
        amb_int = L.get('ambient', 0.35)
        black_r = int(amb_int * 45)
        black_g = int(amb_int * 42)
        black_b = int(amb_int * 50)
        black_point = QColor(min(255, black_r), min(255, black_g), min(255, black_b))
        
        # --- Key affects contrast ---
        key_int = L.get('key', 0.50)
        key_contrast = 0.7 + key_int * 0.3  # 0.7 to 1.0
        
        # --- Bounce tints shadow face ---
        bounce_int = L.get('bounce', 0.20)
        bounce_hue = (final_hue + bounce_int * 10) % 360
        
        # --- White point ---
        if temp_k < 6500:
            white_point = QColor(255, 240, 200)  # warm white
        else:
            white_point = QColor(200, 230, 255)  # cool white
        
        # ============ FACE COLORS (for click picking) ============
        # TOP face: pure hue at full chroma
        self._face_colors['top'] = QColor.fromHslF(h_final, 0.85, min(0.7, 0.55 * exposure_mult))
        
        # LEFT face (shadow): base hue -> black_point
        self._face_colors['left_top'] = QColor.fromHslF(h_final, 1.0, 0.5 * key_contrast)
        self._face_colors['left_mid'] = QColor.fromHslF(h_final, 0.9, 0.25)
        self._face_colors['left_bot'] = black_point
        # Bounce tint at bottom
        if bounce_int > 0.05:
            self._face_colors['left_bounce'] = QColor(
                int(black_point.redF() * 0.7 + QColor.fromHsv(bounce_hue, 200, 200).redF() * 0.3 * bounce_int),
                int(black_point.greenF() * 0.7 + QColor.fromHsv(bounce_hue, 200, 200).greenF() * 0.3 * bounce_int),
                int(black_point.blueF() * 0.7 + QColor.fromHsv(bounce_hue, 200, 200).blueF() * 0.3 * bounce_int)
            )
        
        # RIGHT face (light): base hue -> white_point
        self._face_colors['right_top'] = QColor.fromHslF(h_final, 0.8, min(0.65, 0.55 * exposure_mult))
        self._face_colors['right_mid'] = QColor.fromHslF(h_final, 0.5, min(0.8, 0.7 * exposure_mult))
        self._face_colors['right_bot'] = highlight_tint.lighter(int(100 + 30 * (exposure_mult - 1)))
        
        # ============ GRADIENTS FOR PAINTING ============
        # TOP face gradient
        top_grad = QLinearGradient()
        top_grad.setStart(0, 0)
        top_grad.setFinalStop(1, 1)
        top_grad.setCoordinateMode(QLinearGradient.CoordinateMode.ObjectBoundingMode)
        c_top_c = QColor.fromHslF(h_final, 1.0, min(0.7, 0.55 * exposure_mult))
        c_top_e = QColor.fromHslF(h_final, 0.85, min(0.55, 0.45 * exposure_mult))
        top_grad.setColorAt(0, c_top_c)
        top_grad.setColorAt(1, c_top_e)
        self._gradients['top'] = top_grad
        
        # LEFT face gradient (shadow)
        left_grad = QLinearGradient()
        left_grad.setStart(0, 0)
        left_grad.setFinalStop(1, 1)
        left_grad.setCoordinateMode(QLinearGradient.CoordinateMode.ObjectBoundingMode)
        left_grad.setColorAt(0, self._face_colors['left_top'])
        left_grad.setColorAt(0.5, self._face_colors['left_mid'])
        left_grad.setColorAt(1, black_point)
        if bounce_int > 0.05:
            left_grad.setColorAt(0.85, self._face_colors['left_bounce'])
        self._gradients['left'] = left_grad
        
        # RIGHT face gradient (light)
        right_grad = QLinearGradient()
        right_grad.setStart(0, 0)
        right_grad.setFinalStop(1, 1)
        right_grad.setCoordinateMode(QLinearGradient.CoordinateMode.ObjectBoundingMode)
        right_grad.setColorAt(0, self._face_colors['right_top'])
        right_grad.setColorAt(0.5, self._face_colors['right_mid'])
        right_grad.setColorAt(1, self._face_colors['right_bot'])
        self._gradients['right'] = right_grad

    # ============================================================
    # PAINTING
    # ============================================================
    
    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        
        # Background
        p.fillRect(self.rect(), QColor(0x21, 0x22, 0x26))
        
        # 1. Draw hue ring (thick spectral ring)
        self._draw_hue_ring(p)
        
        # 2. Draw cube (3 faces with gradients)
        self._draw_cube(p)
        
        # 3. Draw indicators
        self._draw_ring_indicator(p)
        if self._cube_pick_pos is not None:
            self._draw_cube_indicator(p)

    def _draw_hue_ring(self, p: QPainter):
        """Draw thick spectral hue ring using 2-degree arc segments."""
        cx, cy = self._ring_center.x(), self._ring_center.y()
        outer_r = self._wheel_radius
        inner_r = outer_r - self._wheel_thickness
        
        # Draw 2-degree arc segments for smooth rainbow
        for i in range(0, 360, 2):
            hue = i  # 0=top (red), clockwise
            color = QColor.fromHsv(hue, 255, 255)
            
            # Start angle: -90 degrees = top (0 degrees in hue)
            start_angle = (i - 90) * 16  # Qt uses 1/16 degree
            span_angle = 2 * 16
            
            p.setPen(QPen(color, self._wheel_thickness))
            p.drawArc(
                QRectF(cx - outer_r, cy - outer_r, outer_r * 2, outer_r * 2),
                start_angle, span_angle
            )
        
        # Draw inner hole mask
        p.setBrush(self.palette().window())
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(self._ring_center, inner_r, inner_r)

    def _draw_cube(self, p: QPainter):
        """Draw 3 cube faces with gradients."""
        if 'left' not in self._cube_polygons:
            return
            
        # Draw in order: left, right, top (back to front)
        for face in ['left', 'right', 'top']:
            poly = self._cube_polygons[face]
            grad = self._gradients[face]
            p.setBrush(QBrush(grad))
            edge_opacity = 60 if face == 'top' else 40
            p.setPen(QPen(QColor(255, 255, 255, edge_opacity), 1.5))
            p.drawPolygon(poly)

    def _draw_ring_indicator(self, p: QPainter):
        """Draw rounded-rect indicator on hue ring at base_hue position."""
        angle_rad = math.radians(self._base_hue - 90)  # 0 deg at top
        r_mid = self._wheel_radius - self._wheel_thickness / 2
        cx, cy = self._ring_center.x(), self._ring_center.y()
        ind_x = cx + r_mid * math.cos(angle_rad)
        ind_y = cy + r_mid * math.sin(angle_rad)
        
        ind_rect = QRectF(0, 0, 14, 22)
        ind_rect.moveCenter(QPointF(ind_x, ind_y))
        p.setBrush(QColor(255, 255, 255, 220))
        p.setPen(QPen(QColor(0, 0, 0, 180), 1.5))
        p.drawRoundedRect(ind_rect, 3, 3)

    def _draw_cube_indicator(self, p: QPainter):
        """Draw small circle indicator inside cube at pick position."""
        if self._cube_pick_pos is None:
            return
        p.setBrush(QColor(255, 255, 255, 50))
        p.setPen(QPen(QColor(0, 0, 0, 180), 1.5))
        p.drawEllipse(self._cube_pick_pos, 6, 6)

    # ============================================================
    # MOUSE HANDLING
    # ============================================================
    
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._handle_click(e.position())

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.MouseButton.LeftButton:
            self._handle_click(e.position())

    def _handle_click(self, pos: QPointF):
        cx, cy = self._ring_center.x(), self._ring_center.y()
        dx = pos.x() - cx
        dy = pos.y() - cy
        dist = math.hypot(dx, dy)
        
        outer_r = self._wheel_radius
        inner_r = outer_r - self._wheel_thickness
        
        # Check if click is on hue ring
        if inner_r - 4 <= dist <= outer_r + 4:
            # On ring - calculate hue
            # angle = atan2(dy, dx) in degrees, 0=east, then convert: 0=top
            angle = math.degrees(math.atan2(dy, dx))
            hue = int((angle + 90) % 360)
            self._base_hue = hue
            self._last_click_on_ring = True
            self._update_gradients()
            self.update()
            return
        
        # Check if click is inside cube
        for face_name, poly in self._cube_polygons.items():
            if poly.containsPoint(pos, Qt.FillRule.WindingFill):
                self._cube_pick_pos = pos
                self._cube_pick_face = face_name
                self._last_click_on_ring = False
                self._update_gradients()
                self.update()
                
                # Emit picked color
                color = self._color_from_cube_pick(face_name, pos)
                self.colorPicked.emit(color)
                return
        
        # Click elsewhere - clear cube pick
        self._cube_pick_pos = None
        self._cube_pick_face = None
        self.update()

    def _color_from_cube_pick(self, face: str, pos: QPointF) -> QColor:
        """Calculate final color from face and position within face."""
        if face not in self._face_colors:
            return QColor.fromHslF(self._base_hue / 360.0, 0.85, 0.55)
        
        # For now, return face color - could be enhanced with interpolation
        if face == 'top':
            return self._face_colors['top']
        elif face == 'left':
            return self._face_colors['left_mid']
        elif face == 'right':
            return self._face_colors['right_mid']
        return QColor.fromHslF(self._base_hue / 360.0, 0.85, 0.55)