"""LdtCubeWidget: hexagon cube + hue ring. The only module that paints."""
from __future__ import annotations

from typing import Optional

import math
import logging
from functools import partial

from . import model
from .compute.ldt_physical import (
    Lighting, cube_rgb, nearest_position, render_bgra as render_physical_bgra,
    rgb_to_oklch, oklch_to_rgb_clipped,
)
from .colormath import get_lut, oklch_to_srgb8, srgb8_to_oklch
from .config import Config
try:
    from .core import ring_prof
except ImportError:                       # widget-only tests: core/__init__ imports krita
    from contextlib import nullcontext

    class _NoRingProf:
        """No-op stand-in so the widget stays importable without the Krita core."""
        def section(self, _name):
            return nullcontext()

        def mark_event(self):
            pass

        def note(self, *_parts):
            pass

        def flush(self):
            pass

    ring_prof = _NoRingProf()
from .geometry import HexLayout, clamp_unit, contains_unit
from .qt_compat import (ANTIALIAS, FMT_ARGB32, LEFT_BUTTON, NO_BRUSH, NO_PEN,
                        ODD_EVEN, ROUND_CAP, SMOOTH, QtCore, QtGui, QtWidgets,
                        Signal, event_point)


def _log_error(tag, error):
    logging.getLogger(__name__).warning("%s: %s", tag, error)


class _TaskSignals(QtCore.QObject):
    finished = Signal(object)


class _ComputeTask(QtCore.QRunnable):
    """Compute immutable color data off the UI thread; never touch a widget."""
    def __init__(self, key, compute):
        super().__init__()
        self.key, self.compute = key, compute
        self.signals = _TaskSignals()

    def run(self):
        try:
            result, error = self.compute(), None
        except Exception as exc:
            result, error = None, repr(exc)
        try:
            self.signals.finished.emit((self.key, result, error))
        except RuntimeError:
            pass  # The receiving dock was destroyed while computing.


class LdtCubeWidget(QtWidgets.QWidget):
    colorPicked = Signal(object)   # QColor, emitted for cube face clicks (paint only)
    ringPicked = Signal(object)    # QColor, emitted for ring interactions (re-base)
    hueChanged = Signal(float)
    physicalModeChanged = Signal(bool)

    # Expanded height for the LDT panel
    EXPANDED_HEIGHT = 250
    COLLAPSED_HEIGHT = 160
    # Max per-channel base difference still treated as "the same colour". QColor stores 16-bit
    # channels (~1.5e-5 steps), so this absorbs the ring-pick echo but not a real colour change.
    _BASE_TOL = 1e-4
    # Ring moves smaller than this (degrees) reuse the pending/previous preview.
    _RING_MIN_STEP_DEG = 0.05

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
        self._phys_full_res = (80, 71)      # cube bbox is 1.12:1; Qt smooth-scales it up
        self._phys_preview_res = (48, 43)
        # The Krita dock opts into interactive scheduling. Direct consumers may
        # keep synchronous rendering (useful for deterministic exports/tests).
        self.interactive_updates = False
        self._changing_mode = False
        self._render_job = None
        self._full_requested = False
        self._marker_job = None
        self._marker_target = None
        self._marker_rgb = None
        self._marker_cache = {}
        self._marker_timer = QtCore.QTimer(self)
        self._marker_timer.setSingleShot(True)
        self._marker_timer.setInterval(33)
        self._marker_timer.timeout.connect(self._start_marker_search)

        # Ring moves are coalesced: hue/base follow the mouse at once, while the preview
        # raster and the hueChanged/ringPicked emits run at most once per tick.
        self._ring_timer = QtCore.QTimer(self)
        self._ring_timer.setSingleShot(True)
        self._ring_timer.setInterval(33)
        self._ring_timer.timeout.connect(self._flush_ring_update)
        self._ring_pending = False
        self._ring_last_hue: Optional[float] = None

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
        header.setStyleSheet("background: transparent; border-bottom: 1px solid #475258;")
        header_layout = QtWidgets.QHBoxLayout(header)
        header_layout.setContentsMargins(8, 2, 8, 2)
        header_layout.setSpacing(8)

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
        pill_style = """
            QPushButton {
                font-size: 9px; font-weight: bold; color: #859289; background: #2D353B;
                border: 1px solid #475258; border-radius: 4px; padding: 1px 8px;
            }
            QPushButton:checked {
                color: #A7C080; border: 1px solid #A7C080; background: #3D484D;
            }
            QPushButton:hover {
                color: #D3C6AA; border: 1px solid #859289;
            }
        """
        self._ldt_btn = QtWidgets.QPushButton("LDT")
        self._ldt_btn.setFixedHeight(20)
        self._ldt_btn.setCheckable(True)
        self._ldt_btn.setChecked(self._physical_mode)
        self._ldt_btn.setStyleSheet(pill_style)
        self._ldt_btn.setToolTip("Physical LDT follows live Lighting.")
        self._ldt_btn.clicked.connect(lambda: setattr(self, "physical_mode", True))

        self._classic_btn = QtWidgets.QPushButton("Classic")
        self._classic_btn.setFixedHeight(20)
        self._classic_btn.setCheckable(True)
        self._classic_btn.setChecked(not self._physical_mode)
        self._classic_btn.setStyleSheet(pill_style)
        self._classic_btn.setToolTip("Classic LDT ignores live Lighting.")
        self._classic_btn.clicked.connect(lambda: setattr(self, "physical_mode", False))

        header_layout.addWidget(self._ldt_btn)
        header_layout.addWidget(self._classic_btn)
        header_layout.addWidget(self._expand_btn)

        layout.addWidget(header)

        # Cube drawing area (takes remaining space)
        self._cube_area = QtWidgets.QWidget()
        self._cube_area.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Expanding)
        layout.addWidget(self._cube_area, 1)

        self._hsv_label = QtWidgets.QLabel("H 0° · S 0% · V 0%")
        self._hsv_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self._hsv_label.setFixedHeight(16)
        self._hsv_label.setStyleSheet("font-size: 9px; color: #9DA9A0; background: transparent;")
        layout.addWidget(self._hsv_label)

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
        b1 = self._classic_btn.blockSignals(True)
        b2 = self._ldt_btn.blockSignals(True)
        self._classic_btn.setChecked(not enabled)
        self._ldt_btn.setChecked(enabled)
        self._classic_btn.blockSignals(b1)
        self._ldt_btn.blockSignals(b2)
        if self._physical_mode != enabled:
            self._physical_mode = enabled
            self._final_timer.stop()
            self._marker_timer.stop()
            self._ring_timer.stop()
            self._ring_pending = False
            self._marker_target = None
            self._full_requested = False
            # Let the host supply the latest snapshot BEFORE the first render.
            self._changing_mode = True
            try:
                self.physicalModeChanged.emit(enabled)
            finally:
                self._changing_mode = False
            if enabled and self._lighting:
                self._refresh_physical_image()
                if self.interactive_updates and self._marker_rgb is not None:
                    self._queue_marker(self._marker_rgb)
            else:
                self._render(self.cfg.full_res)
            self.update()

    def set_physical(self, base_rgb: tuple[float, float, float], lighting: Lighting) -> None:
        """Set physical lighting state and base color. Call from lightingChanged."""
        new_base = tuple(base_rgb)
        # QColor.fromRgbF() quantises to 16-bit channels, so a ring pick echoes the base back
        # with ~1e-5 error. That is not a colour change; 1/255 is 3.9e-3, so 1e-4 is far below
        # anything a display can show.
        base_changed = any(abs(a - b) > self._BASE_TOL for a, b in zip(new_base, self._base_rgb))
        lighting_changed = self._lighting != lighting
        changed = lighting_changed or base_changed
        self._lighting = lighting
        if base_changed:                        # keep the exact float base from the ring maths
            self._base_rgb = new_base
        if self._drag != "ring":                # ring marker follows the Local's hue
            _, H, _ = rgb_to_oklch(*self._base_rgb)
            self.hue0 = math.degrees(H) % 360.0
        if changed:
            self._marker_target = None
        if changed and self._physical_mode and not self._changing_mode:
            if self._drag == "ring" and not lighting_changed:
                return                          # the ring path renders its own preview
            self._refresh_physical_image()
            if self.interactive_updates and self._marker_rgb is not None:
                self._queue_marker(self._marker_rgb)
            self.update()

    def _refresh_physical_image(self):
        if not self.interactive_updates:
            self._render(self._phys_full_res)
            return
        full_key = (self._base_rgb, self._lighting, self._phys_full_res)
        if self._img_key == full_key:
            return
        self._render(self._phys_preview_res)
        self._final_timer.start(120)

    def _install_image(self, key, buf):
        nx, ny = key[-1]
        self._img_keepalive = bytes(buf)
        img = QtGui.QImage(self._img_keepalive, nx, ny, nx * 4, FMT_ARGB32)
        self._cube_img = img.copy()
        self._img_key = key
        self._cube_area.update()

    def _start_full_render(self):
        if self._render_job is not None or not self._physical_mode or not self._lighting:
            return
        key = (self._base_rgb, self._lighting, self._phys_full_res)
        self._full_requested = False
        if self._img_key == key:
            return
        task = _ComputeTask(key, partial(render_physical_bgra, key[0], key[1], *key[2]))
        task.signals.finished.connect(self._full_render_finished)
        self._render_job = task
        QtCore.QThreadPool.globalInstance().start(task)

    def _full_render_finished(self, payload):
        key, buf, error = payload
        self._render_job = None
        if error:
            _log_error("ldt_render", error)
        elif self._physical_mode and key == (self._base_rgb, self._lighting, self._phys_full_res):
            self._install_image(key, buf)
        if self._full_requested and not self._final_timer.isActive():
            self._start_full_render()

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

    def _update_hsv_label(self, qcolor: QtGui.QColor) -> None:
        lbl = getattr(self, "_hsv_label", None)
        if lbl is not None and qcolor.isValid():
            h = max(0, qcolor.hsvHue())
            s = int(round(qcolor.hsvSaturationF() * 100))
            v = int(round(qcolor.valueF() * 100))
            lbl.setText(f"H {h}° · S {s}% · V {v}%")

    def set_color(self, qc: QtGui.QColor) -> None:
        """External colour change (e.g. Krita foreground). Never emits."""
        self._update_hsv_label(qc)
        self._marker_rgb = (qc.redF(), qc.greenF(), qc.blueF())
        L, C, h = srgb8_to_oklch(qc.red(), qc.green(), qc.blue())
        if self._physical_mode and self._lighting:
            if self.interactive_updates:
                self._queue_marker((qc.redF(), qc.greenF(), qc.blueF()))
                return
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

    def _queue_marker(self, rgb):
        key = (self._base_rgb, self._lighting, tuple(rgb))
        if key == self._marker_target:
            return
        self._marker_rgb = tuple(rgb)
        self._marker_target = key
        self._marker_visible = False
        self._cube_area.update()
        if not self._marker_timer.isActive():
            self._marker_timer.start()

    def _start_marker_search(self):
        key = self._marker_target
        if key is None or self._marker_job is not None or not self._physical_mode:
            return
        if key in self._marker_cache:
            self._apply_marker(self._marker_cache[key])
            return
        task = _ComputeTask(key, partial(nearest_position, key[0], key[2], key[1]))
        task.signals.finished.connect(self._marker_search_finished)
        self._marker_job = task
        QtCore.QThreadPool.globalInstance().start(task)

    def _marker_search_finished(self, payload):
        key, pos, error = payload
        self._marker_job = None
        if error:
            _log_error("ldt_marker", error)
        else:
            self._marker_cache[key] = pos
            if len(self._marker_cache) > 32:
                self._marker_cache.pop(next(iter(self._marker_cache)))
            if (self._physical_mode and key == self._marker_target
                    and key[:2] == (self._base_rgb, self._lighting)):
                self._apply_marker(pos)
        if self._marker_target is not None and self._marker_target != key:
            self._marker_timer.start()

    def _apply_marker(self, pos):
        self._marker_visible = pos is not None
        if pos:
            self.xn, self.yn, _ = pos
        self._cube_area.update()

    def set_temperature_k(self, temp_k: float) -> None:
        """Kept for callers. The top face is a full 2000-10000 K sweep, so the Temp (K) slider does not
        move the marker; in physical mode it reaches the cube through the key light colour."""
        return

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
            grid = ((13, 9) if self.interactive_updates else (17, 13)) if res == self._phys_preview_res else (33, 25)
            buf = render_physical_bgra(self._base_rgb, self._lighting, nx, ny, grid=grid)
        else:
            from . import model
            buf = model.render_bgra(self.hue0, self.cfg, nx, ny, self.lut)
        self._install_image(key, buf)

    def _render_full(self) -> None:
        if self.interactive_updates and self._physical_mode and self._lighting:
            self._full_requested = True
            self._start_full_render()
            return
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
        p.drawImage(QtCore.QRectF(*lay.bbox()), self._cube_img)
        p.restore()
        if self.cfg.show_edges:
            p.setBrush(NO_BRUSH)
            p.setPen(QtGui.QPen(QtGui.QColor(25, 25, 25, 175), 1.4))   # opaque enough to hide the per-pixel face boundary
            p.drawPolygon(hexpoly)
            for i in (5, 1):                  # the top face's two front edges; no seam below the corner
                p.drawLine(QtCore.QPointF(*lay.corner), QtCore.QPointF(*lay.vertex(i)))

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
        self._marker_timer.stop()
        self._marker_target = None
        pt = event_point(ev)
        lay = self._layout()
        xn, yn = lay.to_unit(pt.x(), pt.y())
        if lay.ring_hit(pt.x(), pt.y(), self.cfg.ring_inner, self.cfg.ring_outer):
            self._drag = "ring"
            self._ring_timer.stop()
            self._ring_pending = False
            self._ring_last_hue = None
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
            self._ring_timer.stop()
            self._flush_ring_update()                         # latest value now, then full res
            self._render_full()
            ring_prof.flush()                                 # write the last batch now
        self._drag = None

    def _schedule_ring_update(self, hue: float) -> None:
        """Arm one coalesced preview tick; sub-threshold moves reuse the pending/previous one."""
        if self._ring_pending:
            return                        # the pending tick renders the latest state
        if self._ring_last_hue is not None:
            delta = abs((hue - self._ring_last_hue + 180.0) % 360.0 - 180.0)
            if delta < self._RING_MIN_STEP_DEG:
                return
        self._ring_pending = True
        self._ring_timer.start()

    def _flush_ring_update(self) -> None:
        """One preview raster and one emit for the latest ring position (33 ms tick/release)."""
        if not self._ring_pending or self._drag != "ring":
            self._ring_pending = False
            return
        self._ring_pending = False
        self._ring_last_hue = self.hue0
        if self._physical_mode and self._lighting:
            with ring_prof.section("preview_render"):
                self._render(self._phys_preview_res)
            self._final_timer.start(120)
            self._cube_area.update()
            with ring_prof.section("emit_hueChanged"):
                self.hueChanged.emit(self.hue0)
            with ring_prof.section("emit_ringPicked"):
                self.ringPicked.emit(QtGui.QColor.fromRgbF(*self._base_rgb))
            return
        with ring_prof.section("preview_render"):
            self._render(self.cfg.preview_res)
        self._final_timer.start(120)
        self.update()
        with ring_prof.section("emit_hueChanged"):
            self.hueChanged.emit(self.hue0)
        with ring_prof.section("emit_ringPicked"):
            self.ringPicked.emit(self.current_qcolor())

    def _apply(self, pt) -> None:
        lay = self._layout()
        if self._drag == "ring":
            ring_prof.mark_event()                            # one profile event per ring move
            if self._physical_mode and self._lighting:
                with ring_prof.section("apply_total"):
                    with ring_prof.section("oklch_roundtrip"):
                        h = lay.hue_at(pt.x(), pt.y())
                        L, _, C = rgb_to_oklch(*self._base_rgb)   # keep Local L and C
                        self._base_rgb = oklch_to_rgb_clipped(L, C, math.radians(h))
                    self.hue0 = h
                    self._schedule_ring_update(h)             # raster/emit coalesced to 33 ms
                    self._cube_area.update()                  # ring marker follows at once
            else:
                with ring_prof.section("apply_total"):
                    self.hue0 = lay.hue_at(pt.x(), pt.y()) % 360.0
                    self._schedule_ring_update(self.hue0)
                    self._cube_area.update()
            return
        # cube face: paint only, no raster work
        xn, yn = lay.to_unit(pt.x(), pt.y())
        self.xn, self.yn = clamp_unit(xn, yn)
        self._marker_visible = True
        self._cube_area.update()
        self.colorPicked.emit(self.current_qcolor())
