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
        self.setMinimumSize(360, 360)
        self.setMouseTracking(True)
        
        # --- Configuration ---
        self._wheel_radius = 155
        self._wheel_thickness = 20
        self._cube_size = 140
        self._indicator_size_ring = QSize(14, 22)
        self._indicator_size_cube = 8
        
        # --- State ---
        self._base_hue = 0          # 0-360, from hue ring or atlas
        self._cube_pick_pos = None  # normalized pos in cube face
        self._cube_pick_face = None # 'top', 'left', 'right'
        self._cube_pick_local = None # (u, v) normalized in face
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
        
        # Cache for ring rendering
        self._ring_cache = None
        self._ring_cache_size = 0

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
            return self._color_from_cube_pick(self._cube_pick_face, self._cube_pick_local)
        # Default: return base color at mid lightness
        return QColor.fromHslF(self._base_hue / 360.0, 0.85, 0.55)

    # ============================================================
    # GEOMETRY
    # ============================================================
    
    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._recalc_geometry()
        self._ring_cache = None  # Invalidate ring cache

    def _recalc_geometry(self):
        """Calculate ring center, cube center, and cube face polygons using true isometric projection.
        
        True isometric cube:
        - Three visible faces share a common corner (front-top-right)
        - Three edges at 120° angles: -X (left/back), -Y (right/back), +Z (up)
        - Top face: rhombus with 60°/120° angles
        - Left face: parallelogram (shadow)
        - Right face: parallelogram (light)
        """
        w = self.width()
        h = self.height()
        
        s = self._cube_size
        cos30 = math.cos(math.radians(30))  # 0.8660254
        sin30 = math.sin(math.radians(30))  # 0.5
        
        # Common corner (front-top-right of cube) positioned at visual center
        # Cube visual center is at Y = s * 0.75 from common corner
        cx = w / 2
        cy = h / 2 - s * 0.75
        
        self._ring_center = QPointF(cx, cy)
        self._cube_center = QPointF(cx, cy)
        
        iso_x = s * cos30  # 0.866 * s
        iso_y = s * sin30  # 0.5 * s
        
        # === TOP FACE (rhombus) ===
        # Vertices: back (common corner), left, front, right
        self._cube_polygons['top'] = QPolygonF([
            QPointF(cx, cy),                                    # back (common corner)
            QPointF(cx - iso_x, cy + iso_y),                    # left
            QPointF(cx, cy + s),                                # front
            QPointF(cx + iso_x, cy + iso_y),                    # right
        ])
        
        # === LEFT FACE (shadow side) - parallelogram ===
        # Shares edge from common corner to left-top of top face
        # Extends down by full cube height s
        self._cube_polygons['left'] = QPolygonF([
            QPointF(cx, cy),                                    # top-back (common corner)
            QPointF(cx - iso_x, cy + iso_y),                    # top-front (shared with top)
            QPointF(cx - iso_x, cy + iso_y + s),                # bottom-front
            QPointF(cx, cy + s),                                # bottom-back (shared front corner)
        ])
        
        # === RIGHT FACE (light side) - parallelogram ===
        # Shares edge from common corner to right-top of top face
        # Extends down by full cube height s
        self._cube_polygons['right'] = QPolygonF([
            QPointF(cx, cy),                                    # top-back (common corner)
            QPointF(cx + iso_x, cy + iso_y),                    # top-front (shared with top)
            QPointF(cx + iso_x, cy + iso_y + s),                # bottom-front
            QPointF(cx, cy + s),                                # bottom-front (shared front corner)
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
        
        final_hue = (self._base_hue + temp_shift) % 360
        h_final = final_hue / 360.0
        
        # ============ FACE COLORS (for click picking) ============
        # TOP face: pure hue at full chroma, brightest
        self._face_colors['top'] = QColor.fromHslF(h_final, 0.9, min(0.75, 0.6 * exposure_mult))
        
        # LEFT face (shadow): base hue -> ambient-lifted black
        self._face_colors['left_top'] = QColor.fromHslF(h_final, 1.0, 0.55 * key_contrast)
        self._face_colors['left_mid'] = QColor.fromHslF(h_final, 0.9, 0.25)
        self._face_colors['left_bot'] = black_point
        
        # Bounce tint at bottom of shadow face
        if bounce_int > 0.05:
            bounce_h = int((final_hue + bounce_int * 10) % 360)
            bounce_color = QColor.fromHsv(int(bounce_h), 200, 200)
            self._face_colors['left_bounce'] = QColor(
                int(black_point.redF() * 0.7 + QColor.fromHsv(int(bounce_h), 200, 200).redF() * 0.3 * bounce_int),
                int(black_point.greenF() * 0.7 + QColor.fromHsv(int(bounce_h), 200, 200).greenF() * 0.3 * bounce_int),
                int(black_point.blueF() * 0.7 + QColor.fromHsv(int(bounce_h), 200, 200).blueF() * 0.3 * bounce_int)
            )
        
        # RIGHT face (light): base hue -> temperature-adjusted white
        self._face_colors['right_top'] = QColor.fromHslF(h_final, 0.75, min(0.7, 0.6 * exposure_mult))
        self._face_colors['right_mid'] = QColor.fromHslF(h_final, 0.5, min(0.8, 0.7 * exposure_mult))
        self._face_colors['right_bot'] = highlight_tint.lighter(int(100 + 30 * (exposure_mult - 1)))
        
        # ============ GRADIENTS FOR PAINTING ============
        # Use proper gradient directions for 3D lighting
        
        # TOP face: radial gradient from center (brightest) to edges
        top_grad = QRadialGradient(0.5, 0.5, 0.7)
        top_grad.setCoordinateMode(QRadialGradient.CoordinateMode.ObjectBoundingMode)
        c_top_c = QColor.fromHslF(h_final, 1.0, min(0.8, 0.65 * exposure_mult))
        c_top_e = QColor.fromHslF(h_final, 0.8, min(0.5, 0.4 * exposure_mult))
        top_grad.setColorAt(0, c_top_c)
        top_grad.setColorAt(1, c_top_e)
        self._gradients['top'] = top_grad
        
        # LEFT face (shadow): vertical gradient top-to-bottom
        # Top edge catches ambient light, bottom goes to ambient-lifted black
        left_grad = QLinearGradient(0.5, 0, 0.5, 1)
        left_grad.setCoordinateMode(QLinearGradient.CoordinateMode.ObjectBoundingMode)
        left_grad.setColorAt(0, self._face_colors['left_top'])
        left_grad.setColorAt(0.5, self._face_colors.get('left_mid', QColor.fromHslF(h_final, 0.9, 0.25)))
        left_grad.setColorAt(1, black_point)
        if bounce_int > 0.05:
            left_grad.setColorAt(0.85, self._face_colors.get('left_bounce', black_point))
        self._gradients['left'] = left_grad
        
        # RIGHT face (light): vertical gradient top-to-bottom
        right_grad = QLinearGradient(0.5, 0, 0.5, 1)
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
        p.fillRect(self.rect(), QColor(0x1E, 0x23, 0x26))
        
        # 1. Draw hue ring (thick spectral ring)
        self._draw_hue_ring(p)
        
        # 2. Draw cube (3 faces with gradients)
        self._draw_cube(p)
        
        # 3. Draw indicators
        self._draw_ring_indicator(p)
        if self._cube_pick_pos is not None:
            self._draw_cube_indicator(p)

    def _draw_hue_ring(self, p: QPainter):
        """Draw thick spectral hue ring using 2-degree arc segments (CW)."""
        cx, cy = self._ring_center.x(), self._ring_center.y()
        outer_r = self._wheel_radius
        inner_r = outer_r - self._wheel_thickness
        
        # Draw 2-degree arc segments CLOCKWISE (standard color wheel direction)
        # Qt drawArc with negative span draws clockwise
        for i in range(0, 360, 2):
            hue = i  # 0=top (red), clockwise
            color = QColor.fromHsv(hue, 255, 255)
            
            # Start angle: -90 degrees = top (0 degrees in hue)
            # Use NEGATIVE span to draw CLOCKWISE
            start_angle = (i - 90) * 16  # Qt uses 1/16 degree
            span_angle = -2 * 16  # NEGATIVE = clockwise
            
            p.setPen(QPen(color, self._wheel_thickness))
            p.drawArc(
                QRectF(cx - outer_r, cy - outer_r, outer_r * 2, outer_r * 2),
                start_angle, span_angle
            )
        
        # Draw inner hole mask
        p.setBrush(self.palette().window())
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(self._ring_center, outer_r - self._wheel_thickness, outer_r - self._wheel_thickness)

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
                
                # Calculate local UV coordinates within face for interpolation
                self._cube_pick_local = self._get_local_uv(face_name, pos)
                self.update()
                
                # Emit picked color (interpolated within face)
                color = self._color_from_cube_pick(face_name, self._cube_pick_local)
                self.colorPicked.emit(color)
                return
        
        # Click elsewhere - clear cube pick
        self._cube_pick_pos = None
        self._cube_pick_face = None
        self._cube_pick_local = None
        self.update()

    def _get_local_uv(self, face: str, pos: QPointF) -> tuple:
        """Calculate normalized (u,v) coordinates within a face polygon."""
        if face not in self._cube_polygons:
            return (0.5, 0.5)
        
        poly = self._cube_polygons[face]
        # Get bounding rect of face
        bounds = poly.boundingRect()
        # Normalize position within face bounds
        u = (pos.x() - bounds.left()) / bounds.width()
        v = (pos.y() - bounds.top()) / bounds.height()
        return (max(0.0, min(1.0, u)), max(0.0, min(1.0, v)))

    def _color_from_cube_pick(self, face: str, local_uv: tuple) -> QColor:
        """Calculate final color from face and position within face using bilinear interpolation."""
        if face not in self._face_colors or self._cube_pick_local is None:
            return QColor.fromHslF(self._base_hue / 360.0, 0.85, 0.55)
        
        u, v = local_uv
        
        # Bilinear interpolation between face corners
        # Top edge: left_top -> right_top (for top/right) or left_top -> right_top (for left/right)
        # Bottom edge: left_bot -> right_bot
        # For simplicity, use vertical interpolation (v) for lightness
        # and horizontal (u) for temperature shift
        
        h_final = self._base_hue / 360.0
        
        if face == 'top':
            # Top face: radial interpolation from center (bright) to edges
            # v=0 (back) -> v=1 (front)
            lightness = 0.7 - v * 0.2
            sat = 0.9 - v * 0.1
            return QColor.fromHslF(self._base_hue / 360.0, sat, lightness)
        
        elif face == 'left':
            # Left face (shadow): vertical gradient from top (lit edge) to bottom (shadow)
            # v=0 (top edge) -> v=1 (bottom shadow)
            # u shifts temperature slightly
            temp_shift = (u - 0.5) * 15  # ±7.5°
            hue = (self._base_hue + temp_shift) % 360
            lightness = 0.5 * (1 - v * 0.8)  # 0.5 at top, 0.1 at bottom
            sat = 0.9 - v * 0.2
            return QColor.fromHslF(hue / 360.0, sat, max(0.05, lightness))
        
        elif face == 'right':
            # Right face (light): vertical gradient from top (highlight) to bottom
            temp_shift = (u - 0.5) * 10  # ±5°
            hue = (self._base_hue + temp_shift) % 360
            lightness = 0.6 + v * 0.3  # 0.6 at top, 0.9 at bottom
            sat = 0.7 - v * 0.2
            return QColor.fromHslF(hue / 360.0, sat, min(0.95, lightness))
        
        return QColor.fromHslF(self._base_hue / 360.0, 0.85, 0.55)