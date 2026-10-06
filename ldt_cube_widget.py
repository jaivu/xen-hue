"""LdtCubeWidget: hexagon cube + hue ring. The only module that paints."""
from __future__ import annotations

import math
from typing import Optional

from . import model
from .colormath import get_lut, oklch_to_srgb8, srgb8_to_oklch
from .config import Config
from .geometry import (COS30, HexLayout, clamp_unit, contains_unit)
from .qt_compat import (ANTIALIAS, FMT_ARGB32, LEFT_BUTTON, NO_BRUSH, NO_PEN,
                        ODD_EVEN, ROUND_CAP, SMOOTH, QtCore, QtGui, QtWidgets,
                        Signal, event_point)


class LdtCubeWidget(QtWidgets.QWidget):
    colorPicked = Signal(object)   # QColor, emitted only on user interaction
    hueChanged = Signal(float)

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
        self.setMinimumSize(160, 160)
        self.setMouseTracking(False)

    # ---------- public API ----------
    @property
    def is_dragging(self) -> bool:
        return self._drag is not None

    def current_lch(self):
        return model.sample(self.xn, self.yn, self.hue0, self.cfg, self.lut)

    def current_qcolor(self) -> QtGui.QColor:
        return QtGui.QColor(*model.to_rgb8(self.current_lch()))

    def set_color(self, qc: QtGui.QColor) -> None:
        """External colour change (e.g. Krita foreground). Never emits."""
        L, C, h = srgb8_to_oklch(qc.red(), qc.green(), qc.blue())
        self.xn, self.yn, self.hue0 = model.invert(L, C, h, self.cfg, self.lut)
        self._render(self.cfg.full_res)
        self.update()

    def set_hue(self, hue: float) -> None:
        self.hue0 = hue % 360.0
        self._render(self.cfg.preview_res)
        self._final_timer.start(120)
        self.update()

    # ---------- layout / rendering ----------
    def _layout(self) -> HexLayout:
        side = min(self.width(), self.height())
        r = (side / 2.0 - 4.0) / self.cfg.ring_outer
        return HexLayout(self.width() / 2.0, self.height() / 2.0, max(r, 10.0))

    def _render(self, res) -> None:
        nx, ny = res
        buf = model.render_bgra(self.hue0, self.cfg, nx, ny, self.lut)
        self._img_keepalive = bytes(buf)
        img = QtGui.QImage(self._img_keepalive, nx, ny, nx * 4, FMT_ARGB32)
        self._cube_img = img.copy()      # detach from the python buffer
        self._img_key = (round(self.hue0, 3), res)

    def _render_full(self) -> None:
        self._render(self.cfg.full_res)
        self.update()

    # ---------- painting ----------
    def paintEvent(self, _ev) -> None:
        if self._cube_img is None:
            self._render(self.cfg.full_res)
        lay = self._layout()
        p = QtGui.QPainter(self)
        p.setRenderHints(ANTIALIAS | SMOOTH)
        self._paint_ring(p, lay)
        self._paint_cube(p, lay)
        self._paint_markers(p, lay)
        p.end()

    def _paint_ring(self, p: QtGui.QPainter, lay: HexLayout) -> None:
        cfg = self.cfg
        grad = QtGui.QConicalGradient(lay.cx, lay.cy, 0.0)  # 0 = 3 o'clock, CCW
        n = 72
        for i in range(n + 1):
            t = i / n
            screen_hue = (90.0 - 360.0 * t) % 360.0          # clockwise from top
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
            for i in (5, 1, 3):  # the three visible cube edges meeting at C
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
        c = QtCore.QPointF(*lay.from_unit(self.xn, self.yn))
        p.setBrush(NO_BRUSH)
        p.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0), 3.0))
        p.drawEllipse(c, 6.0, 6.0)
        p.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255), 1.5))
        p.drawEllipse(c, 6.0, 6.0)

    # ---------- input ----------
    def mousePressEvent(self, ev) -> None:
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

    def mouseMoveEvent(self, ev) -> None:
        if self._drag:
            self._apply(event_point(ev))

    def mouseReleaseEvent(self, _ev) -> None:
        if self._drag == "ring":
            self._render_full()
        self._drag = None

    def _apply(self, pt) -> None:
        lay = self._layout()
        if self._drag == "ring":
            h = lay.hue_at(pt.x(), pt.y())
            self.set_hue(h)
            self.hueChanged.emit(self.hue0)
        else:
            xn, yn = lay.to_unit(pt.x(), pt.y())
            self.xn, self.yn = clamp_unit(xn, yn)
            self.update()
    def _apply(self, pt) -> None:
        lay = self._layout()
        if self._drag == "ring":
            h = lay.hue_at(pt.x(), pt.y())
            self.set_hue(h)
            self.hueChanged.emit(self.hue0)
        else:
            xn, yn = lay.to_unit(pt.x(), pt.y())
            self.xn, self.yn = clamp_unit(xn, yn)
            self.update()
        qcolor = self.current_qcolor()
        print(f"[ldt] cube_widget._apply emitting colorPicked: {qcolor.name() if hasattr(qcolor, 'name') else qcolor}, signal connected: {self.receivers(self.colorPicked) > 0}")
        self.colorPicked.emit(qcolor)
