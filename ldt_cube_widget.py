"""LdtCubeWidget: hexagon cube + hue ring. The only module that paints."""
from __future__ import annotations

from typing import Optional

import math

from . import model
from .compute.ldt_physical import (
    Lighting, cube_rgb, nearest_position, render_bgra as render_physical_bgra,
    rgb_to_oklch, oklch_to_rgb_clipped,
)
from .colormath import get_lut, oklch_to_srgb8, srgb8_to_oklch
from .config import Config
from .geometry import (COS30, HexLayout, clamp_unit, contains_unit)
from .qt_compat import (ANTIALIAS, FMT_ARGB32, LEFT_BUTTON, NO_BRUSH, NO_PEN,
                        ODD_EVEN, ROUND_CAP, SMOOTH, QtCore, QtGui, QtWidgets,
                        Signal, event_point)


class LdtCubeWidget(QtWidgets.QWidget):
    colorPicked = Signal(object)   # QColor, emitted for cube face clicks (paint only)
    ringPicked = Signal(object)    # QColor, emitted for ring interactions (re-base)
    hueChanged = Signal(float)

    # Expanded height for the LDT panel
    EXPANDED_HEIGHT = 250
    COLLAPSED_HEIGHT = 160

    def __init__(self, cfg: Config = Config(), parent=None) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self.lut = get_lut()
        self.hue0 = 30.0                 # OKLCH hue of the ring selection
        self.xn, self.yn = 0.35, -0.2    # marker position (unit coords)
        self._drag: Optional[str] = None
        self._cube_img: Optional[QtGui.QImage] = None
        self._img_key = None
        self._final_timer = QtCore.QTimer(self)
        self._final_timer.setSingleShot(True)
        self._final_timer.timeout.connect(self._render_full)
        self.setMinimumSize(160, self.COLLAPSED_HEIGHT)
        self.setMaximumHeight(self.COLLAPSED_HEIGHT)
        self.setMouseTracking(False)

        # Physical mode: when True, cube renders from live lighting state
        self._physical_mode = False
        self._lighting: Optional[Lighting] = None
        self._base_rgb: tuple[float, float, float] = (0.5, 0.5, 0.5)
        self._local_lch: Optional[tuple[float, float, float]] = None  # kernel order: L, hue_rad, C
        self._marker_visible = True
        self._phys_full_res = (64, 74)      # ~16 ms; Qt smooth-scales it up
        self._phys_preview_res = (40, 46)

        # Expand/collapse animation
        self._expanded = False
        self._expand_anim = QtCore.QPropertyAnimation(self, b"maximumHeight")
        self._expand_anim.setDuration(220)
        self._expand_anim.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)

        # Setup UI with header and cube area
        self._setup_ui()

    def _setup_ui(self) -> None:
        """Setup the widget layout with header and cube area."""
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Header with toggle button
        header = QtWidgets.QWidget()
        header.setFixedHeight(24)
        header.setStyleSheet("background: #2D353B; border-bottom: 1px solid #475258;")
        header_layout = QtWidgets.QHBoxLayout(header)
        header_layout.setContentsMargins(8, 2, 8, 2)
        header_layout.setSpacing(8)

        # LDT label
        label = QtWidgets.QLabel("LDT Cube")
        label.setStyleSheet("font-size: 10px; font-weight: bold; color: #D3C6AA;")
        header_layout.addWidget(label)

        header_layout.addStretch()

        # Expand/collapse toggle button
        self._expand_btn = QtWidgets.QPushButton("▼")
        self._expand_btn.setFixedSize(20, 20)
        self._expand_btn.setCheckable(True)
        self._expand_btn.setChecked(False)
        self._expand_btn.setToolTip("Expand LDT panel (250px)")
        self._expand_btn.setStyleSheet("""
            QPushButton {
                font-size: 9px; color: #859289; background: #343F44;
                border: 1px solid #475258; border-radius: 3px;
            }
            QPushButton:checked {
                color: #A7C080; border: 1px solid #A7C080; background: #3D484D;
            }
            QPushButton:hover {
                background: #3D484D; color: #D3C6AA; border: 1px solid #A7C080;
            }
        """)
        self._expand_btn.toggled.connect(self._on_expand_toggled)
        header_layout.addWidget(self._expand_btn)

        layout.addWidget(header)

        # Cube drawing area (takes remaining space)
        self._cube_area = QtWidgets.QWidget()
        self._cube_area.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Expanding)
        layout.addWidget(self._cube_area, 1)

        # Forward paint events to the cube area
        self._cube_area.paintEvent = self._paint_cube_area
        self._cube_area.mousePressEvent = self._mouse_press_on_cube
        self._cube_area.mouseMoveEvent = self._mouse_move_on_cube
        self._cube_area.mouseReleaseEvent = self._mouse_release_on_cube

    def _on_expand_toggled(self, checked: bool) -> None:
        """Handle expand/collapse toggle."""
        self._expanded = checked
        target_height = self.EXPANDED_HEIGHT if checked else self.COLLAPSED_HEIGHT
        self._expand_btn.setText("▲" if checked else "▼")
        self._expand_btn.setToolTip("Collapse LDT panel" if checked else "Expand LDT panel (250px)")
        
        self._expand_anim.stop()
        self._expand_anim.setStartValue(self.height())
        self._expand_anim.setEndValue(target_height)
        self._expand_anim.start()
        
        # Also update minimum height for layout
        self.setMinimumHeight(target_height)
        self.setMaximumHeight(target_height)

    # ---------- public API ----------
    @property
    def is_dragging(self) -> bool:
        return self._drag is not None

    @property
    def physical_mode(self) -> bool:
        return self._physical_mode

    @physical_mode.setter
    def physical_mode(self, enabled: bool) -> None:
        if self._physical_mode != enabled:
            self._physical_mode = enabled
            self._render(self._phys_full_res if enabled else self.cfg.full_res)
            self.update()

    def set_physical(self, base_rgb: tuple[float, float, float], lighting: Lighting) -> None:
        """Set physical lighting state and base color. Call from lightingChanged."""
        self._lighting = lighting
        self._base_rgb = tuple(base_rgb)
        if self._drag != "ring":                    # ring marker follows the Local's hue
            _, H, _ = rgb_to_oklch(*base_rgb)
            self.hue0 = math.degrees(H) % 360.0
        if self._physical_mode:
            self._render(self._phys_full_res)
            self.update()

    def set_local_lch(self, lch: tuple[float, float, float]) -> None:
        """Store the active local color's L, C, h for ring re-base."""
        self._local_lch = lch

    def current_lch(self):
        if self._physical_mode and self._lighting:
            rgb = cube_rgb(self._base_rgb, self.xn, self.yn, self._lighting)
            L, H, C = rgb_to_oklch(*rgb)            # kernel order is (L, hue_rad, C)
            return (L, C, math.degrees(H))          # widget order is (L, C, hue_deg)
        return model.sample(self.xn, self.yn, self.hue0, self.cfg, self.lut)   # classic: colour under the marker

    def current_qcolor(self) -> QtGui.QColor:
        if self._physical_mode and self._lighting:     # exactly what the cube shows
            r, g, b = cube_rgb(self._base_rgb, self.xn, self.yn, self._lighting)
            return QtGui.QColor.fromRgbF(r, g, b)
        return QtGui.QColor(*oklch_to_srgb8(*self.current_lch()))

    def set_color(self, qc: QtGui.QColor) -> None:
        """External colour change (e.g. Krita foreground). Never emits."""
        L, C, h = srgb8_to_oklch(qc.red(), qc.green(), qc.blue())
        if self._physical_mode and self._lighting:
            pos = nearest_position(self._base_rgb, (qc.redF(), qc.greenF(), qc.blueF()), self._lighting)
            self._marker_visible = pos is not None
            if pos:
                self.xn, self.yn, _ = pos
            self.update()
            return                                  # same cube image: no re-render needed
        else:
            # Classic mode: use model.invert
            from . import model
            self.xn, self.yn, self.hue0 = model.invert(L, C, h, self.cfg, self.lut)
        self._render(self.cfg.full_res)
        self.update()

    def set_temperature_k(self, temp_k: float) -> None:
        """Set temperature in Kelvin (2000-10000). Updates X-axis position."""
        if self._physical_mode:
            return          # physical: x axis is the key-light fraction; Kelvin acts through key_rgb
        temp_k = max(2000.0, min(10000.0, temp_k))
        t = (temp_k - 2000.0) / 8000.0
        xn = t * 2.0 - 1.0
        self.xn = max(-1.0, min(1.0, xn))
        self._render(self.cfg.full_res)
        self.update()

    def set_hue(self, hue: float) -> None:
        self.hue0 = hue % 360.0
        self._render(self.cfg.preview_res)
        self._final_timer.start(120)
        self.update()

    # ---------- layout / rendering ----------
    def _layout(self) -> HexLayout:
        # Use cube area dimensions for layout
        w = self._cube_area.width()
        h = self._cube_area.height()
        side = min(w, h)
        r = (side / 2.0 - 4.0) / self.cfg.ring_outer
        return HexLayout(w / 2.0, h / 2.0, max(r, 10.0))

    def _render(self, res) -> None:
        nx, ny = res
        key = ((self._base_rgb, self._lighting, res) if self._physical_mode and self._lighting
               else (round(self.hue0, 3), res))
        if key == self._img_key and self._cube_img is not None:
            return                                   # nothing changed
        if self._physical_mode and self._lighting:
            buf = render_physical_bgra(self._base_rgb, self._lighting, nx, ny)
        else:
            from . import model
            buf = model.render_bgra(self.hue0, self.cfg, nx, ny, self.lut)
        self._img_keepalive = bytes(buf)
        img = QtGui.QImage(self._img_keepalive, nx, ny, nx * 4, FMT_ARGB32)
        self._cube_img = img.copy()
        self._img_key = key

    def _render_physical_bgra(self, nx: int, ny: int) -> bytearray:
        """Render cube using physical lighting (per-pixel, no cache)."""
        buf = bytearray(nx * ny * 4)
        for iy in range(ny):
            yn = -1.0 + 2.0 * (iy + 0.5) / ny
            for ix in range(nx):
                xn = -1.0 + 2.0 * (ix + 0.5) / nx
                if not contains_unit(xn, yn):
                    xn, yn = clamp_unit(xn, yn)
                rgb = cube_rgb(self._base_rgb, xn, yn, self._lighting)
                r, g, b = [int(max(0.0, min(1.0, c)) * 255) for c in rgb]
                o = (iy * nx + ix) * 4
                buf[o:o + 4] = bytes((b, g, r, 255))
        return buf

    def _render_full(self) -> None:
        self._render(self._phys_full_res if self._physical_mode and self._lighting else self.cfg.full_res)
        self._cube_area.update()

    # ---------- painting ----------
    def _paint_cube_area(self, _ev) -> None:
        """Paint the cube and ring in the cube area widget."""
        if self._cube_img is None:
            self._render_full()
        # Use cube area dimensions for layout
        lay = self._layout()
        p = QtGui.QPainter(self._cube_area)
        p.setRenderHints(ANTIALIAS | SMOOTH)
        self._paint_ring(p, lay)
        self._paint_cube(p, lay)
        self._paint_markers(p, lay)
        p.end()

    def _paint_ring(self, p: QtGui.QPainter, lay: HexLayout) -> None:
        cfg = self.cfg
        grad = QtGui.QConicalGradient(lay.cx, lay.cy, 0.0)
        n = 72
        for i in range(n + 1):
            t = i / n
            screen_hue = (90.0 - 360.0 * t) % 360.0
            h = screen_hue
            grad.setColorAt(t, QtGui.QColor(*oklch_to_srgb8(cfg.ring_l, cfg.ring_c, h)))
        path = QtGui.QPainterPath()
        path.setFillRule(ODD_EVEN)
        ro, ri = lay.r * cfg.ring_outer, lay.r * cfg.ring_inner
        path.addEllipse(QtCore.QPointF(lay.cx, lay.cy), ro, ro)
        path.addEllipse(QtCore.QPointF(lay.cx, lay.cy), ri, ri)
        p.setPen(NO_PEN)
        p.setBrush(QtGui.QBrush(grad))
        p.drawPath(path)

    def _paint_cube(self, p: QtGui.QPainter, lay: HexLayout) -> None:
        hexpoly = QtGui.QPolygonF([QtCore.QPointF(*v) for v in lay.vertices()])
        clip = QtGui.QPainterPath()
        clip.addPolygon(hexpoly)
        clip.closeSubpath()
        p.save()
        p.setClipPath(clip)
        target = QtCore.QRectF(lay.cx - lay.r * COS30, lay.cy - lay.r,
                               2 * lay.r * COS30, 2 * lay.r)
        p.drawImage(target, self._cube_img)
        p.restore()
        if self.cfg.show_edges:
            p.setBrush(NO_BRUSH)
            p.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0, 90), 1.0))
            p.drawPolygon(hexpoly)
            for i in (5, 1, 3):
                p.drawLine(QtCore.QPointF(*lay.center), QtCore.QPointF(*lay.vertex(i)))

    def _paint_markers(self, p: QtGui.QPainter, lay: HexLayout) -> None:
        cfg = self.cfg
        ang = self.hue0
        a = lay.ring_point(ang, cfg.ring_inner - 0.02)
        b = lay.ring_point(ang, cfg.ring_outer + 0.02)
        for width, col in ((4.0, QtGui.QColor(0, 0, 0)), (2.0, QtGui.QColor(255, 255, 255))):
            pen = QtGui.QPen(col, width)
            pen.setCapStyle(ROUND_CAP)
            p.setPen(pen)
            p.drawLine(QtCore.QPointF(*a), QtCore.QPointF(*b))
        if not self._marker_visible:
            return
        c = QtCore.QPointF(*lay.from_unit(self.xn, self.yn))
        p.setBrush(NO_BRUSH)
        p.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0), 3.0))
        p.drawEllipse(c, 6.0, 6.0)
        p.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255), 1.5))
        p.drawEllipse(c, 6.0, 6.0)

    # ---------- input ----------
    def _mouse_press_on_cube(self, ev) -> None:
        if not (ev.button() == LEFT_BUTTON):
            return
        pt = event_point(ev)
        lay = self._layout()
        xn, yn = lay.to_unit(pt.x(), pt.y())
        if lay.ring_hit(pt.x(), pt.y(), self.cfg.ring_inner, self.cfg.ring_outer):
            self._drag = "ring"
        elif contains_unit(xn, yn):
            self._drag = "cube"
        else:
            return
        self._apply(pt)

    def _mouse_move_on_cube(self, ev) -> None:
        if self._drag:
            self._apply(event_point(ev))

    def _mouse_release_on_cube(self, _ev) -> None:
        if self._drag == "ring":
            self._render_full()
        self._drag = None

    def _apply(self, pt) -> None:
        lay = self._layout()
        if self._drag == "ring" and self._physical_mode and self._lighting:
            h = lay.hue_at(pt.x(), pt.y())
            L, _, C = rgb_to_oklch(*self._base_rgb)               # keep Local L and C
            self._base_rgb = oklch_to_rgb_clipped(L, C, math.radians(h))
            self.hue0 = h
            self._render(self._phys_preview_res)
            self._final_timer.start(120)
            self._cube_area.update()
            self.hueChanged.emit(self.hue0)
            self.ringPicked.emit(QtGui.QColor.fromRgbF(*self._base_rgb))
            return
        if self._drag == "ring":
            h = lay.hue_at(pt.x(), pt.y())
            self.set_hue(h)
            self.hueChanged.emit(self.hue0)
        else:
            xn, yn = lay.to_unit(pt.x(), pt.y())
            self.xn, self.yn = clamp_unit(xn, yn)
            self._marker_visible = True
            self._cube_area.update()
        qcolor = self.current_qcolor()
        if self._drag == "ring":
            self.ringPicked.emit(qcolor)
        else:
            self.colorPicked.emit(qcolor)