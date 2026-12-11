"""Core palette chips, collapsible sections, and re-exported color widgets."""

import math
import time as _time

from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget, QPushButton, QFrame
from PyQt6.QtGui import QPainter, QPainterPath, QColor, QFont, QPen
from PyQt6.QtCore import pyqtSignal, Qt, QSize, QTimer, QDateTime

try:
    import numpy as np
    _HAS_NUMPY = True
except ImportError:
    np = None
    _HAS_NUMPY = False

from ...anim_prof import anim as _anim
from ...frame_prof import fprof as _fprof, _widget_id
from .icons import IconManager
from .material_cycler import HoverIconBtn, CategoryButton, MaterialCycler
from .color_btn import RippleEffect, RippleMixin, _qcolor_to_hex, ColorBtn


class MiniChip(QPushButton):
    """Color chip with ColorBtn-style hover effects (corner brackets + diagonal wipe)
    and active indicator (hatch pattern + corner brackets)."""

    _HATCH_HALF = (int(math.sqrt(20 * 20 + 20 * 20)) + 10) // 2

    def __init__(self, qc, tooltip, on_click=None, size=16):
        super().__init__()
        self._qc = qc
        self._hovered = False
        self._corner_inset = 4.0
        self._wipe_t = 0.0
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)
        self._anim_timer.timeout.connect(self._tick_anim)
        self._anim_running = False
        self._active = False
        self._on_click = on_click

        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        self.setToolTip(tooltip)

    def set_color(self, qc):
        self._qc = qc
        self.update()

    def set_active(self, active: bool):
        self._active = active
        self.update()

    def enterEvent(self, event):
        try:
            self._hovered = True
            if not self._anim_running:
                self._anim_running = True
                self._anim_timer.start()
            super().enterEvent(event)

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def leaveEvent(self, event):
        try:
            self._hovered = False
            if not self._anim_running:
                self._anim_running = True
                self._anim_timer.start()
            super().leaveEvent(event)

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def mouseReleaseEvent(self, event):
        try:
            if event.button() == Qt.MouseButton.LeftButton and self._on_click:
                self._on_click()
            super().mouseReleaseEvent(event)

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def _tick_anim(self):
        from ..anim import spring_step
        dt = 16
        self._corner_inset, _ = spring_step(self._corner_inset, 1.0 if self._hovered else 4.0, dt, 250, 0.02)
        self._wipe_t, _ = spring_step(self._wipe_t, 1.0 if self._hovered else 0.0, dt, 600, 0.01)

        still = (
            abs((1.0 if self._hovered else 4.0) - self._corner_inset) > 0.02 or
            abs((1.0 if self._hovered else 0.0) - self._wipe_t) > 0.01
        )
        if not still:
            self._anim_running = False
            self._anim_timer.stop()
        self.update()

    def _draw_corner_bracket(self, p, w, h, corner_len, thick, color, inset, pos):
        p.setBrush(color)
        p.setPen(Qt.PenStyle.NoPen)
        ins = int(round(inset))
        if pos == "tl":
            p.drawRect(ins, 1, corner_len, thick)
            p.drawRect(1, ins, thick, corner_len)
        elif pos == "tr":
            p.drawRect(w - 1 - ins - corner_len, 1, corner_len, thick)
            p.drawRect(w - 1 - thick, ins, thick, corner_len)
        elif pos == "bl":
            p.drawRect(ins, h - 1 - thick, corner_len, thick)
            p.drawRect(1, h - 1 - ins - corner_len, thick, corner_len)
        elif pos == "br":
            p.drawRect(w - 1 - ins - corner_len, h - 1 - thick, corner_len, thick)
            p.drawRect(w - 1 - thick, h - 1 - ins - corner_len, thick, corner_len)

    def paintEvent(self, event):
        try:
            _pt0 = _time.perf_counter()
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            w, h = self.width(), self.height()

                    # Dark inset background
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 40))
            p.drawRect(1, 1, w - 1, h - 1)

                    # Color fill
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self._qc)
            p.drawRect(1, 1, w - 2, h - 2)

            L = self._qc.lightnessF()
            fg = QColor(0, 0, 0) if L > 0.65 else QColor(255, 255, 255)

                    # Active indicator — hatch + corner brackets (same as ColorBtn's set_border)
            if self._active:
                p.save()
                p.translate(w / 2, h / 2)
                p.rotate(29)
                half = self._HATCH_HALF
                stripe = QColor(fg)
                stripe.setAlpha(int(0.2 * 255))
                p.setPen(QPen(stripe, 1))
                for x in range(-half, half, 5):
                    p.drawLine(x, -half, x, half)
                p.restore()
                self._draw_corner_bracket(p, w, h, 8, 1, fg, 2, "tl")
                self._draw_corner_bracket(p, w, h, 8, 1, fg, 2, "tr")
                self._draw_corner_bracket(p, w, h, 8, 1, fg, 2, "bl")
                self._draw_corner_bracket(p, w, h, 8, 1, fg, 2, "br")

                    # Diagonal wipe
            wt = self._wipe_t
            if wt > 0.01:
                fg_w = QColor(fg)
                fg_w.setAlpha(int(wt * 0.18 * 255))
                path = QPainterPath()
                p1x = -0.01 * w + (0 + 0.01 * w) * wt
                p2x = -0.01 * w + (2.0 * w + 0.01 * w) * wt
                p3x = -1.0 * w + (w + 1.0 * w) * wt
                p4x = -0.01 * w + (0 + 0.01 * w) * wt
                path.moveTo(p1x, 0)
                path.lineTo(p2x, 0)
                path.lineTo(p3x, h)
                path.lineTo(p4x, h)
                path.closeSubpath()
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(fg_w)
                p.drawPath(path)

                    # Corner brackets — animate on hover
            if self._hovered or self._corner_inset < 4.0:
                self._draw_corner_bracket(p, w, h, 8, 1, fg, self._corner_inset, "tl")
                self._draw_corner_bracket(p, w, h, 8, 1, fg, self._corner_inset, "tr")
                self._draw_corner_bracket(p, w, h, 8, 1, fg, self._corner_inset, "bl")
                self._draw_corner_bracket(p, w, h, 8, 1, fg, self._corner_inset, "br")

            p.end()
            _dt_ms = (_time.perf_counter() - _pt0) * 1000
            _anim.end_paint("MiniChip", _dt_ms)
            _fprof.record_paint(_widget_id(self), _dt_ms, self)


        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()


class BalanceHint(QWidget):
    """Cluster legend for local colors."""

    CLUSTER_COLORS = ["#DBBC7F", "#7FBBB3", "#E67E80", "#859289"]
    CLUSTER_NAMES = ["Anchor", "Support", "Accent", "Neutral"]

    def __init__(self, parent=None):
        super().__init__(parent)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(4)
        self._btns = []
        self._last_cluster_count = -1

    def refresh(self, slots, clusters=None, active_cluster_idx=-1, on_select=None):
        n = len(clusters) if clusters else 0
        if n <= 1:
            if self._btns:
                for btn in self._btns:
                    btn.deleteLater()
                self._btns.clear()
                self._last_cluster_count = -1
            self._layout.setSpacing(4)
            return
        if n != self._last_cluster_count:
            for btn in self._btns:
                btn.deleteLater()
            self._btns.clear()
            for ci in range(n):
                btn = QPushButton()
                btn.setFixedHeight(18)
                if on_select:
                    btn.clicked.connect(lambda checked, idx=ci: on_select(idx))
                self._btns.append(btn)
                self._layout.addWidget(btn)
            self._last_cluster_count = n
        for ci, btn in enumerate(self._btns):
            if ci >= n:
                btn.hide()
                continue
            btn.show()
            cluster = clusters[ci]
            c = self.CLUSTER_COLORS[ci % len(self.CLUSTER_COLORS)]
            name = self.CLUSTER_NAMES[ci % len(self.CLUSTER_NAMES)]
            btn.setText(f"● {name} ({len(cluster.colors)})")
            is_active = ci == active_cluster_idx
            if is_active:
                btn.setStyleSheet(
                    f"QPushButton {{ font-size:7px; color:#D3C6AA; background:#3D484D; "
                    f"border:1px solid {c}; border-radius:2px; padding:0px 4px; }}"
                )
            else:
                btn.setStyleSheet(
                    f"QPushButton {{ font-size:7px; color:#859289; background:#343F44; "
                    f"border:1px solid #475258; border-radius:2px; padding:0px 4px; }}"
                    f"QPushButton:hover {{ background:#3D484D; color:#D3C6AA; border-color:{c}; }}"
                )
        self._layout.setSpacing(4)


class CollapsibleSection(QWidget):
    expandedChanged = pyqtSignal(bool)
    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self._title = title
        self._hovered = False
        self._checked = True
        self._indicator_visible = False
        self._pulse_start_ms = 0
        self._pulse_timer = None
        self._header_font = QFont()
        self._header_font.setBold(True)
        self._header_font.setPixelSize(10)
        self._hatch_pen = QPen(QColor(0x3C, 0x48, 0x41, 140), 1.5)
        self._card = True            # False in rail mode: no panel background/border
        self._collapsible = True     # False in rail mode: no toggle arrow, header click does nothing
        self._cached_hatch_half = 0
        self._cached_hatch_w = 0

        self.content_area = QWidget()
        self.content_area.setStyleSheet("background: transparent;")
        self.content_layout = QVBoxLayout()
        self.content_layout.setContentsMargins(10, 8, 10, 10)
        self.content_layout.setSpacing(6)
        self.content_area.setLayout(self.content_layout)
        main_layout = QVBoxLayout()
        main_layout.setContentsMargins(1, 1, 1, 7)
        main_layout.setSpacing(0)

        self.header = QWidget()
        self.header.setFixedHeight(24)
        self.header.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header.mousePressEvent = lambda e: self._toggle()
        self.header.enterEvent = lambda e: (setattr(self, '_hovered', True) or self.header.update())
        self.header.leaveEvent = lambda e: (setattr(self, '_hovered', False) or self.header.update())
        self.header.paintEvent = self._paint_header
        self._header_layout = QHBoxLayout(self.header)
        self._header_layout.setContentsMargins(8, 0, 6, 0)
        self._header_layout.setSpacing(4)
        self._header_layout.addStretch()

        main_layout.addWidget(self.header)
        main_layout.addWidget(self.content_area)
        self.setLayout(main_layout)

    def set_indicator(self, visible: bool):
        if visible and not self._indicator_visible:
            self._pulse_start_ms = QDateTime.currentMSecsSinceEpoch()
            if self._pulse_timer is None:
                self._pulse_timer = QTimer(self)
                self._pulse_timer.setInterval(33)
                self._pulse_timer.timeout.connect(self._pulse_tick)
            self._pulse_timer.start()
        elif not visible:
            if self._pulse_timer is not None:
                self._pulse_timer.stop()
            self._pulse_start_ms = 0
        self._indicator_visible = visible
        self.header.update()

    def _pulse_tick(self):
        elapsed = QDateTime.currentMSecsSinceEpoch() - self._pulse_start_ms
        if elapsed > 1500 or not self._indicator_visible:
            if self._pulse_timer is not None:
                self._pulse_timer.stop()
            self.header.update()
            return
        self.header.update()

    def _toggle(self):
        self.set_expanded(not self._checked)

    def set_collapsible(self, on: bool):
        """Rail mode: sections stay open; no toggle arrow, header click does nothing."""
        self._collapsible = bool(on)
        if not on:
            self.set_expanded(True)
            self.header.setCursor(Qt.CursorShape.ArrowCursor)
        self.header.update()

    def set_expanded(self, expanded: bool):
        """Set state and notify consumers only when it changes."""
        if not getattr(self, "_collapsible", True):
            expanded = True
        changed = self._checked != expanded
        self._checked = expanded
        self.content_area.setVisible(self._checked)
        self.header.update()
        if changed:
            self.expandedChanged.emit(expanded)

    def is_expanded(self) -> bool:
        """Return whether the section is expanded."""
        return self._checked

    def set_card(self, on: bool):
        """Show or hide the card background/border. Contents are unaffected."""
        self._card = bool(on)
        self.update()

    def paintEvent(self, event):
        if not getattr(self, "_card", True):
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.setPen(QColor(0x47, 0x52, 0x58))
        p.setBrush(QColor(0x34, 0x3F, 0x44))
        p.drawRoundedRect(0, 0, max(0, w - 1), max(0, h - 7), 6, 6)
        p.end()

    def _paint_header(self, event):
        _pt0 = _time.perf_counter()
        p = QPainter(self.header)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.header.width(), self.header.height()
        if self._hovered:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0x3D, 0x48, 0x4D, 140))
            p.drawRoundedRect(2, 2, max(0, w - 4), max(0, h - 4), 4, 4)
        if self._checked:
            p.setPen(QColor(0x47, 0x52, 0x58, 160))
            p.drawLine(8, h - 1, max(8, w - 8), h - 1)

        p.setFont(self._header_font)
        p.setPen(QColor(0xD3, 0xC6, 0xAA))
        if getattr(self, "_collapsible", True):
            arrow = "\u25bc" if self._checked else "\u25b6"
            title_text = f"{arrow} {self._title}"
        else:
            title_text = self._title          # rail mode: plain title, no toggle glyph
        p.drawText(8, 0, w - 8, h, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, title_text)
        if self._indicator_visible:
            fm = p.fontMetrics()
            text_width = fm.horizontalAdvance(title_text)
            dot_x = 8 + text_width + 6
            p.setPen(Qt.PenStyle.NoPen)
            if self._pulse_start_ms > 0:
                from ..anim import pulse_sine
                elapsed = QDateTime.currentMSecsSinceEpoch() - self._pulse_start_ms
                if elapsed < 1500:
                    pulse = 0.2 + 0.8 * pulse_sine(elapsed, 400)
                    dot_size = int(2 + 4 * pulse_sine(elapsed, 600))
                    dot_alpha = int(255 * pulse)
                else:
                    dot_alpha = 255
                    dot_size = 4
            else:
                dot_alpha = 255
                dot_size = 4
            p.setBrush(QColor(0xD3, 0xC6, 0xAA, dot_alpha))
            p.drawEllipse(dot_x, h // 2 - dot_size // 2, dot_size, dot_size)
        p.end()
        _dt_ms = (_time.perf_counter() - _pt0) * 1000
        _anim.end_paint("SectionHeader", _dt_ms)
        _fprof.record_paint(_widget_id(self), _dt_ms, self)

    def add_widget(self, widget):
        self.content_layout.addWidget(widget)

    def add_layout(self, layout):
        self.content_layout.addLayout(layout)

    def set_header_widget(self, widget):
        """Place a compact action widget on the right side of the header bar."""
        self._header_layout.addWidget(widget)


def create_divider():
    line = QFrame()
    line.setFrameShape(QFrame.Shape.HLine)
    line.setFrameShadow(QFrame.Shadow.Sunken)
    line.setStyleSheet("background: #2D353B; margin: 3px 0;")
    line.setMaximumHeight(2)
    return line


__all__ = [
    "RippleEffect",
    "RippleMixin",
    "MiniChip",
    "BalanceHint",
    "IconManager",
    "HoverIconBtn",
    "CategoryButton",
    "MaterialCycler",
    "CollapsibleSection",
    "create_divider",
    "ColorBtn",
]
