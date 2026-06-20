"""Palette Observer — 4-swatch chips + 2 harmony strips (complementary, analogous)."""

import time as _time
from typing import List

from ...prof import P as _P
from ...anim_prof import anim as _anim
from ...frame_prof import fprof as _fprof, _widget_id

try:
    from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame, QSizePolicy
    from PyQt6.QtCore import QTimer, Qt, pyqtSignal, QRectF
    from PyQt6.QtGui import QPainter, QColor, QBrush
except ImportError:
    from PyQt5.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame, QSizePolicy
    from PyQt5.QtCore import QTimer, Qt, pyqtSignal, QRectF
    from PyQt5.QtGui import QPainter, QColor, QBrush

from ...core.models import LocalColorSlot
from ...core.utils import get_managed_color_comps

try:
    from ...lib_xen import hue_shift_uv
except ImportError:
    def hue_shift_uv(rgb, h):
        return rgb


def _hex_to_rgb(hex_color):
    h = hex_color.lstrip('#')
    return tuple(int(h[i:i+2], 16) / 255.0 for i in (0, 2, 4))


def _rgb_to_hex(r, g, b):
    return '#{:02x}{:02x}{:02x}'.format(
        max(0, min(255, int(r * 255))),
        max(0, min(255, int(g * 255))),
        max(0, min(255, int(b * 255)))
    )


class RippleEffect:
    """Data class for a single ripple animation."""
    def __init__(self, x: float, y: float):
        self.x = x
        self.y = y
        self.progress = 0.0
        self.finished = False


class RippleMixin:
    """Mixin for Material Design ripple effect on click.
    
    Usage: class MyWidget(QWidget, RippleMixin):
        In __init__:  RippleMixin.init_ripple(self)
        In mousePressEvent or mouseReleaseEvent:  self.start_ripple(x, y)
        In paintEvent (at end):  RippleMixin.paint_ripples(self, painter)
    """
    
    RIPPLE_DURATION = 350
    RIPPLE_MAX_SIZE = 80
    RIPPLE_OPACITY = 0.22
    
    def init_ripple(self):
        self._ripples: list[RippleEffect] = []
        self._ripple_timer = QTimer(self)
        self._ripple_timer.setInterval(16)
        self._ripple_timer.timeout.connect(self._tick_ripples)
    
    def start_ripple(self, x: float, y: float):
        self._ripples.append(RippleEffect(x, y))
        if not self._ripple_timer.isActive():
            self._ripple_timer.start()
    
    def _tick_ripples(self):
        dt = 16 / self.RIPPLE_DURATION
        alive = False
        for r in self._ripples:
            if not r.finished:
                r.progress = min(1.0, r.progress + dt)
                if r.progress >= 1.0:
                    r.finished = True
                else:
                    alive = True
        self.update()
        if not alive:
            self._ripple_timer.stop()
            self._ripples.clear()
    
    def paint_ripples(self, painter):
        if not self._ripples:
            return
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setClipRect(self.rect())
        for r in self._ripples:
            if r.finished:
                continue
            t = r.progress
            ease = 1 - (1 - t) ** 3
            size = ease * self.RIPPLE_MAX_SIZE
            alpha = int(self.RIPPLE_OPACITY * 255 * (1 - ease))
            c = QColor(255, 255, 255, alpha)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(c))
            painter.drawEllipse(QRectF(r.x - size / 2, r.y - size / 2, size, size))


class ColorChipWidget(QFrame, RippleMixin):
    """Individual clickable color chip with Material ripple."""
    
    chip_clicked = pyqtSignal(str)  # Emits hex color
    
    def __init__(self, hex_color: str, parent=None):
        super().__init__(parent)
        self.hex_color = hex_color
        self.__border_color = None
        self.__border_width = 0
        self.setStyleSheet(f"background-color: {hex_color}; border: 1px solid #111;")
        self.setMinimumHeight(20)
        self.setCursor(Qt.PointingHandCursor)
        RippleMixin.init_ripple(self)
    
    def set_border(self, color: str = None, width: int = 0):
        self.__border_color = color
        self.__border_width = width
        self.update()
    
    def clear_border(self):
        self.__border_color = None
        self.__border_width = 0
        self.update()
    
    def _draw_corner_bracket(self, painter, w, h, corner_len, thick, color, inset, pos):
        painter.setBrush(color)
        painter.setPen(Qt.NoPen)
        ins = int(round(inset))
        if pos == "tl":
            painter.drawRect(ins, 1, corner_len, thick)
            painter.drawRect(1, ins, thick, corner_len)
        elif pos == "tr":
            painter.drawRect(w - 1 - ins - corner_len, 1, corner_len, thick)
            painter.drawRect(w - 1 - thick, ins, thick, corner_len)
        elif pos == "bl":
            painter.drawRect(ins, h - 1 - thick, corner_len, thick)
            painter.drawRect(1, h - 1 - ins - corner_len, thick, corner_len)
        elif pos == "br":
            painter.drawRect(w - 1 - ins - corner_len, h - 1 - thick, corner_len, thick)
            painter.drawRect(w - 1 - thick, h - 1 - ins - corner_len, thick, corner_len)
    
    def mousePressEvent(self, event):
        self.start_ripple(event.pos().x(), event.pos().y())
        self.chip_clicked.emit(self.hex_color)
    
    def paintEvent(self, event):
        _pt0 = _time.perf_counter()
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setClipRect(self.rect())
        
        # ── Diagonal stripe indicator ──
        if self.__border_color and self.__border_width > 0:
            w, h = self.width(), self.height()
            chip_c = QColor(self.hex_color)
            L = chip_c.lightnessF()
            fg_c = QColor(0, 0, 0) if L > 0.65 else QColor(255, 255, 255)
            try:
                from PyQt6.QtGui import QPen
            except:
                from PyQt5.QtGui import QPen
            p.save()
            p.translate(w / 2, h / 2)
            p.rotate(29)
            diag = int(math.sqrt(w * w + h * h)) + 10
            half = diag // 2
            stripe = QColor(fg_c)
            stripe.setAlpha(int(0.2 * 255))
            p.setPen(QPen(stripe, 1))
            for x in range(-half, half, 5):
                p.drawLine(x, -half, x, half)
            p.restore()
            self._draw_corner_bracket(p, w, h, 8, 1, fg_c, 2, "tl")
            self._draw_corner_bracket(p, w, h, 8, 1, fg_c, 2, "tr")
            self._draw_corner_bracket(p, w, h, 8, 1, fg_c, 2, "bl")
            self._draw_corner_bracket(p, w, h, 8, 1, fg_c, 2, "br")
        
        self.paint_ripples(p)
        p.end()
        _dt_ms = (_time.perf_counter() - _pt0) * 1000
        _anim.end_paint("ColorChipWidget", _dt_ms)
        _fprof.record_paint(_widget_id(self), _dt_ms, self)



class PaletteObserver(QWidget):
    """4-swatch chips + complementary/analogous harmony strips."""
    
    palette_selected = pyqtSignal(list)  # Emits list of HEX colors
    
    _LABELS = ["Local", "Shadow", "Illuminate", "Bounce"]
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self._chips: List[ColorChipWidget] = []
        self._chip_labels: List[QLabel] = []
        self._comp_chips: List[ColorChipWidget] = []
        self._ana_chips: List[ColorChipWidget] = []
        self._cache_key: int = 0
        self._debounce_timer = QTimer()
        self._debounce_timer.setSingleShot(True)
        self._debounce_timer.timeout.connect(self._do_refresh)
        self._pending_slots: List[LocalColorSlot] = []
        self._setup_ui()
    
    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(4)
        layout.setContentsMargins(6, 4, 6, 4)
        
        # ── 4 Swatch chips ──
        chips_layout = QHBoxLayout()
        chips_layout.setSpacing(6)
        
        for i, name in enumerate(self._LABELS):
            col = QVBoxLayout()
            col.setSpacing(2)
            col.setAlignment(Qt.AlignCenter)
            
            chip = ColorChipWidget("#555555")
            chip.setMinimumHeight(32)
            chip.setMaximumHeight(40)
            chip.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            chip.chip_clicked.connect(self._on_chip_clicked)
            self._chips.append(chip)
            col.addWidget(chip)
            
            lbl = QLabel(name)
            lbl.setStyleSheet("font-size: 8px; color: #9DA9A0;")
            lbl.setAlignment(Qt.AlignCenter)
            self._chip_labels.append(lbl)
            col.addWidget(lbl)
            
            chips_layout.addLayout(col)
        
        layout.addLayout(chips_layout)
        
        # ── Complementary strip ──
        comp_row = QHBoxLayout()
        comp_row.setSpacing(4)
        comp_lbl = QLabel("Comp")
        comp_lbl.setStyleSheet("font-size: 8px; color: #D699B6; font-weight: bold;")
        comp_lbl.setFixedWidth(30)
        comp_row.addWidget(comp_lbl)
        for _ in range(3):
            chip = ColorChipWidget("#555555")
            chip.setMinimumHeight(20)
            chip.setMaximumHeight(26)
            chip.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            chip.chip_clicked.connect(self._on_chip_clicked)
            self._comp_chips.append(chip)
            comp_row.addWidget(chip)
        layout.addLayout(comp_row)
        
        # ── Analogous strip ──
        ana_row = QHBoxLayout()
        ana_row.setSpacing(4)
        ana_lbl = QLabel("Ana")
        ana_lbl.setStyleSheet("font-size: 8px; color: #A7C080; font-weight: bold;")
        ana_lbl.setFixedWidth(30)
        ana_row.addWidget(ana_lbl)
        for _ in range(3):
            chip = ColorChipWidget("#555555")
            chip.setMinimumHeight(20)
            chip.setMaximumHeight(26)
            chip.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            chip.chip_clicked.connect(self._on_chip_clicked)
            self._ana_chips.append(chip)
            ana_row.addWidget(chip)
        layout.addLayout(ana_row)
    
    def refresh(self, slots: List[LocalColorSlot]):
        """Request refresh with debounce."""
        self._pending_slots = slots
        self._debounce_timer.start(150)
    
    def _do_refresh(self):
        """Execute refresh if palette changed."""
        slots = self._pending_slots
        key = self._make_cache_key(slots)
        if key == self._cache_key:
            return
        self._cache_key = key
        
        base_hex = None
        
        # Update swatch chips
        for i, slot in enumerate(slots):
            if i >= len(self._chips):
                break
            if slot.color is not None:
                comps = get_managed_color_comps(slot.color)[:3]
            elif slot._raw_rgba is not None:
                comps = slot._raw_rgba[:3]
            else:
                comps = (0.5, 0.5, 0.5)
            hex_c = _rgb_to_hex(*comps)
            self._chips[i].hex_color = hex_c
            self._chips[i].setStyleSheet(f"background-color: {hex_c}; border: 1px solid #111;")
            if i == 0:
                base_hex = hex_c
        
        for i in range(len(slots), len(self._chips)):
            self._chips[i].hex_color = "#555555"
            self._chips[i].setStyleSheet("background-color: #555555; border: 1px solid #111;")
        
        # Generate harmony strips from first swatch
        if base_hex and base_hex != "#555555":
            self._update_comp_strip(base_hex)
            self._update_ana_strip(base_hex)
        else:
            for chip in self._comp_chips + self._ana_chips:
                chip.hex_color = "#555555"
                chip.setStyleSheet("background-color: #555555; border: 1px solid #111;")
    
    def _update_comp_strip(self, base_hex):
        """Complementary: 180° hue shift."""
        r, g, b = _hex_to_rgb(base_hex)
        cr, cg, cb = hue_shift_uv((r, g, b), 180)
        comp = _rgb_to_hex(cr, cg, cb)
        colors = [comp, base_hex, _rgb_to_hex(
            max(0, min(1, cr * 0.6)),
            max(0, min(1, cg * 0.6)),
            max(0, min(1, cb * 0.6)),
        )]
        for chip, c in zip(self._comp_chips, colors):
            chip.hex_color = c
            chip.setStyleSheet(f"background-color: {c}; border: 1px solid #111;")
    
    def _update_ana_strip(self, base_hex):
        """Analogous: ±30° hue shift."""
        r, g, b = _hex_to_rgb(base_hex)
        a1r, a1g, a1b = hue_shift_uv((r, g, b), 30)
        a2r, a2g, a2b = hue_shift_uv((r, g, b), -30)
        colors = [_rgb_to_hex(a2r, a2g, a2b), base_hex, _rgb_to_hex(a1r, a1g, a1b)]
        for chip, c in zip(self._ana_chips, colors):
            chip.hex_color = c
            chip.setStyleSheet(f"background-color: {c}; border: 1px solid #111;")
    
    def _on_chip_clicked(self, hex_color: str):
        """Handle individual chip selection."""
        self.palette_selected.emit([hex_color])
    
    @staticmethod
    def _make_cache_key(slots: List[LocalColorSlot]) -> int:
        comps_list = []
        for s in slots:
            if s.color is not None:
                comps = get_managed_color_comps(s.color)
            elif s._raw_rgba is not None:
                comps = s._raw_rgba
            else:
                comps = (0.5, 0.5, 0.5, 1.0)
            comps_list.append(tuple(round(c, 4) for c in comps))
        return hash((len(slots), tuple(comps_list)))
