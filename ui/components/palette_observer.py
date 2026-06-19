"""
Palette Observer - Visual Harmony Strip Engine

Transforms character profile into visual color harmony suggestions.
Displays 4-7 harmony strips instead of text descriptions.

Core responsibility:
  - Parse character profile traits (vibrant, grounded, cool-leaning, etc.)
  - Generate harmony interpretations (complementary, analogous, triadic, etc.)
  - Render visual color strips
  - Allow clicking strips to apply palettes
"""

import math
import time as _time
from typing import List

from ...prof import P as _P, t as _pt
from ...anim_prof import anim as _anim
from ...frame_prof import fprof as _fprof, _widget_id
from dataclasses import dataclass

try:
    from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame
    from PyQt6.QtCore import QTimer, Qt, pyqtSignal, QRectF
    from PyQt6.QtGui import QPainter, QColor, QBrush
except:
    from PyQt5.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame
    from PyQt5.QtCore import QTimer, Qt, pyqtSignal, QRectF
    from PyQt5.QtGui import QPainter, QColor, QBrush

from ...core.models import LocalColorSlot, PaletteDescription
from ...compute.interpreter import describe_palette
from ...core.utils import get_managed_color_comps

try:
    from ...lib_xen import to_hsluv, hue_shift_uv
except ImportError:
    def to_hsluv(rgb):
        return (0.5, 0.0, 0.0)
    def hue_shift_uv(rgb, h):
        return rgb


@dataclass
class HarmonyStrip:
    """Visual harmony strip representation."""
    strip_type: str  # e.g., 'complementary', 'analogous', 'triadic'
    label: str  # e.g., 'Cool Harmony', 'Strong Contrast'
    colors: List[str]  # HEX color values
    score: float  # 0.0-1.0 match fitness
    base_color: str = None  # Optional reference color


class HarmonyGenerator:
    """Character profile → Harmony strips converter."""
    
    def __init__(self):
        self._cache = {}
    
    def generate(self, profile: PaletteDescription, base_colors: List[str]) -> List[HarmonyStrip]:
        """Generate 4-7 harmony strips from character profile."""
        _t0 = _time.perf_counter()
        
        # Parse character traits
        traits = self._parse_traits(profile)
        base_color = base_colors[0] if base_colors else "#859289"
        
        strips = []
        
        # 1. Complementary Harmony
        if profile.harmony in ['complementary', 'mixed']:
            strips.append(self._generate_complementary(base_color, traits))
        
        # 2. Analogous Flow
        if profile.harmony in ['analogous', 'mixed']:
            strips.append(self._generate_analogous(base_color, traits))
        
        # 3. Triadic Balance
        strips.append(self._generate_triadic(base_color, traits))
        
        # 4. Cool-Biased (or Warm-Biased based on temperature)
        if 'cool' in profile.temperature:
            strips.append(self._generate_cool_shift(base_color, traits))
        else:
            strips.append(self._generate_warm_shift(base_color, traits))
        
        # 5. Structured vs Chaotic
        if 'structure' in profile.value_structure or 'tight' in profile.value_structure:
            strips.append(self._generate_structured(base_color, traits))
        
        # 6. Material Influence (if available)
        strips.append(self._generate_material_inspired(base_color, traits))
        
        # 7. Multi-Focus Accent (optional, if profile has multiple focal points)
        if 'multiple' in profile.focal_note.lower() or len(base_colors) > 2:
            strips.append(self._generate_multi_focus(base_colors, traits))
        
        _P.a("HarmonyGenerator.generate", _t0)
        return strips
    
    def _parse_traits(self, profile: PaletteDescription) -> dict:
        """Extract weighted trait parameters from profile."""
        return {
            'vibrant': 'vibrant' in profile.mood.lower(),
            'grounded': 'grounded' in profile.mood.lower(),
            'cool': 'cool' in profile.temperature.lower(),
            'warm': 'warm' in profile.temperature.lower(),
            'structured': 'structure' in profile.value_structure.lower(),
        }
    
    def _generate_complementary(self, base_hex: str, traits: dict) -> HarmonyStrip:
        """Generate complementary harmony strip."""
        r, g, b = self._hex_to_rgb(base_hex)
        
        # Shift hue by 180 degrees for complement
        comp_r, comp_g, comp_b = hue_shift_uv((r, g, b), 180)
        comp_hex = self._rgb_to_hex(comp_r, comp_g, comp_b)
        
        # Put complement FIRST (most distinctive)
        colors = [comp_hex, base_hex]
        
        # Add variations
        if traits['vibrant']:
            colors.append(self._brighten_hex(comp_hex, 0.3))
        else:
            colors.append(self._darken_hex(comp_hex, 0.2))
        
        score = 0.92 if traits['vibrant'] else 0.85
        
        return HarmonyStrip(
            strip_type='complementary',
            label='Complementary Harmony',
            colors=colors,
            score=score,
            base_color=base_hex
        )
    
    def _generate_analogous(self, base_hex: str, traits: dict) -> HarmonyStrip:
        """Generate analogous flow strip."""
        r, g, b = self._hex_to_rgb(base_hex)
        
        # Shift ±30 degrees for analogous
        color1_r, color1_g, color1_b = hue_shift_uv((r, g, b), 30)
        color1 = self._rgb_to_hex(color1_r, color1_g, color1_b)
        
        color2 = base_hex
        
        color3_r, color3_g, color3_b = hue_shift_uv((r, g, b), -30)
        color3 = self._rgb_to_hex(color3_r, color3_g, color3_b)
        
        # Put outer analogous first (more distinctive)
        colors = [color3, color1, color2]
        score = 0.88
        
        return HarmonyStrip(
            strip_type='analogous',
            label='Soft Flow',
            colors=colors,
            score=score,
            base_color=base_hex
        )
    
    def _generate_triadic(self, base_hex: str, traits: dict) -> HarmonyStrip:
        """Generate triadic balance strip."""
        r, g, b = self._hex_to_rgb(base_hex)
        
        color1 = base_hex
        
        color2_r, color2_g, color2_b = hue_shift_uv((r, g, b), 120)
        color2 = self._rgb_to_hex(color2_r, color2_g, color2_b)
        
        color3_r, color3_g, color3_b = hue_shift_uv((r, g, b), 240)
        color3 = self._rgb_to_hex(color3_r, color3_g, color3_b)
        
        # Put color2 first (most distinctive)
        colors = [color2, color3, color1]
        score = 0.83 if traits['vibrant'] else 0.78
        
        return HarmonyStrip(
            strip_type='triadic',
            label='Bold Balance',
            colors=colors,
            score=score,
            base_color=base_hex
        )
    
    def _generate_cool_shift(self, base_hex: str, traits: dict) -> HarmonyStrip:
        """Generate cool-biased variation strip."""
        r, g, b = self._hex_to_rgb(base_hex)
        
        # Shift toward cool hues  
        cool1_r, cool1_g, cool1_b = hue_shift_uv((r, g, b), -45)
        cool1 = self._rgb_to_hex(cool1_r, cool1_g, cool1_b)
        
        cool2_r, cool2_g, cool2_b = hue_shift_uv((r, g, b), -60)
        cool2 = self._rgb_to_hex(cool2_r, cool2_g, cool2_b)
        cool3 = self._darken_hex(cool2, 0.3)
        
        colors = [base_hex, cool1, cool2, cool3]
        score = 0.86
        
        return HarmonyStrip(
            strip_type='cool-shift',
            label='Cool Depth',
            colors=colors,
            score=score,
            base_color=base_hex
        )
    
    def _generate_warm_shift(self, base_hex: str, traits: dict) -> HarmonyStrip:
        """Generate warm-biased variation strip."""
        r, g, b = self._hex_to_rgb(base_hex)
        
        # Shift toward warm hues
        warm1_r, warm1_g, warm1_b = hue_shift_uv((r, g, b), 45)
        warm1 = self._rgb_to_hex(warm1_r, warm1_g, warm1_b)
        
        warm2_r, warm2_g, warm2_b = hue_shift_uv((r, g, b), 60)
        warm2 = self._rgb_to_hex(warm2_r, warm2_g, warm2_b)
        warm3 = self._brighten_hex(warm2, 0.3)
        
        colors = [base_hex, warm1, warm2, warm3]
        score = 0.85
        
        return HarmonyStrip(
            strip_type='warm-shift',
            label='Warm Glow',
            colors=colors,
            score=score,
            base_color=base_hex
        )
    
    def _generate_structured(self, base_hex: str, traits: dict) -> HarmonyStrip:
        """Generate structured harmony (tight grouping)."""
        colors = [
            self._brighten_hex(base_hex, 0.2),
            base_hex,
            self._darken_hex(base_hex, 0.3),
        ]
        
        score = 0.81
        
        return HarmonyStrip(
            strip_type='structured',
            label='Tight Harmony',
            colors=colors,
            score=score,
            base_color=base_hex
        )
    
    def _generate_material_inspired(self, base_hex: str, traits: dict) -> HarmonyStrip:
        """Generate material-feel inspired strip."""
        highlight = self._brighten_hex(base_hex, 0.5)
        midtone = base_hex
        shadow = self._darken_hex(base_hex, 0.4)
        
        # Put shadow first (more distinctive)
        colors = [shadow, midtone, highlight]
        score = 0.79
        
        return HarmonyStrip(
            strip_type='material-based',
            label='Material Feel',
            colors=colors,
            score=score,
            base_color=base_hex
        )
    
    def _generate_multi_focus(self, base_colors: List[str], traits: dict) -> HarmonyStrip:
        """Generate multi-focus accent strip."""
        colors = base_colors[:3] if len(base_colors) >= 3 else (base_colors + [base_colors[0]] * (3 - len(base_colors)))
        
        score = 0.75
        
        return HarmonyStrip(
            strip_type='multi-focus',
            label='Multi-Accent',
            colors=colors[:3],
            score=score
        )
    
    # === Utility Methods ===
    
    def _hex_to_rgb(self, hex_color: str) -> tuple:
        """Convert HEX to RGB (0.0-1.0)."""
        hex_color = hex_color.lstrip('#')
        return tuple(int(hex_color[i:i+2], 16) / 255.0 for i in (0, 2, 4))
    
    def _rgb_to_hex(self, r: float, g: float, b: float) -> str:
        """Convert RGB (0.0-1.0) to HEX."""
        return '#{:02x}{:02x}{:02x}'.format(
            max(0, min(255, int(r * 255))),
            max(0, min(255, int(g * 255))),
            max(0, min(255, int(b * 255)))
        )
    
    def _brighten_hex(self, hex_color: str, amount: float) -> str:
        """Brighten a HEX color."""
        r, g, b = self._hex_to_rgb(hex_color)
        r = min(1.0, r + amount)
        g = min(1.0, g + amount)
        b = min(1.0, b + amount)
        return self._rgb_to_hex(r, g, b)
    
    def _darken_hex(self, hex_color: str, amount: float) -> str:
        """Darken a HEX color."""
        r, g, b = self._hex_to_rgb(hex_color)
        r = max(0.0, r - amount)
        g = max(0.0, g - amount)
        b = max(0.0, b - amount)
        return self._rgb_to_hex(r, g, b)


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


class HarmonyStripWidget(QFrame):
    """Visual widget for a single harmony strip."""
    
    chip_clicked = pyqtSignal(str)  # Emits hex color of clicked chip
    
    def __init__(self, strip: HarmonyStrip, parent=None):
        super().__init__(parent)
        self.strip = strip
        self.setFrameStyle(QFrame.StyledPanel | QFrame.Plain)
        self.setStyleSheet("background: #1e1e1e; border: 1px solid #333;")
        self._setup_ui()
    
    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(4)
        
        # Color swatches (horizontal bar - each clickable)
        swatch_frame = QFrame()
        swatch_layout = QHBoxLayout(swatch_frame)
        swatch_layout.setContentsMargins(0, 0, 0, 0)
        swatch_layout.setSpacing(2)
        
        for color_hex in self.strip.colors:
            chip = ColorChipWidget(color_hex)
            chip.chip_clicked.connect(self._on_chip_clicked)
            swatch_layout.addWidget(chip)
        
        layout.addWidget(swatch_frame)
        
        # Label + Score
        info_layout = QHBoxLayout()
        
        label = QLabel(self.strip.label)
        label.setStyleSheet("font-size: 9px; color: #D3C6AA; font-weight: bold;")
        info_layout.addWidget(label)
        
        score_text = QLabel(f"Score: {self.strip.score:.2f}")
        score_text.setStyleSheet("font-size: 8px; color: #9DA9A0;")
        score_text.setAlignment(Qt.AlignRight)
        info_layout.addWidget(score_text)
        
        layout.addLayout(info_layout)
    
    def _on_chip_clicked(self, hex_color: str):
        """Forward chip click to parent."""
        self.chip_clicked.emit(hex_color)


class PaletteObserver(QWidget):
    """Main Palette Observer widget - visual harmony strip engine."""
    
    palette_selected = pyqtSignal(list)  # Emits list of HEX colors
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self._cache_key: int = 0
        self._debounce_timer = QTimer()
        self._debounce_timer.setSingleShot(True)
        self._debounce_timer.timeout.connect(self._do_refresh)
        self._pending_slots: List[LocalColorSlot] = []
        self._harmony_generator = HarmonyGenerator()
        self._current_strips: List[HarmonyStrip] = []
        self._setup_ui()
    
    def _setup_ui(self):
        """Setup UI layout with character profile + visual strips."""
        layout = QVBoxLayout(self)
        layout.setSpacing(6)
        layout.setContentsMargins(6, 4, 6, 4)
        
        # Character Profile Summary (full details)
        summary_layout = QVBoxLayout()
        summary_layout.setSpacing(2)
        summary_layout.setContentsMargins(0, 0, 0, 0)
        
        # Mood
        self._mood_label = QLabel("Mood: Add colors to observe palette")
        self._mood_label.setStyleSheet("font-size: 9px; color: #D699B6; font-weight: bold;")
        self._mood_label.setWordWrap(True)
        summary_layout.addWidget(self._mood_label)
        
        # Temperature
        self._temperature_label = QLabel("Temperature: —")
        self._temperature_label.setStyleSheet("font-size: 8px; color: #D699B6;")
        summary_layout.addWidget(self._temperature_label)
        
        # Harmony
        self._harmony_label = QLabel("Harmony: —")
        self._harmony_label.setStyleSheet("font-size: 8px; color: #D699B6;")
        summary_layout.addWidget(self._harmony_label)
        
        # Value Structure
        self._value_label = QLabel("Structure: —")
        self._value_label.setStyleSheet("font-size: 8px; color: #D699B6;")
        summary_layout.addWidget(self._value_label)
        
        # Focal Note
        self._focal_label = QLabel("Focus: —")
        self._focal_label.setStyleSheet("font-size: 8px; color: #D699B6;")
        summary_layout.addWidget(self._focal_label)
        
        layout.addLayout(summary_layout)

        # Harmony Strips Area (no scroll — direct layout)
        self._strips_layout = QVBoxLayout()
        self._strips_layout.setSpacing(4)
        self._strips_layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(self._strips_layout)
    
    def refresh(self, slots: List[LocalColorSlot]):
        """Request refresh with debounce."""
        self._pending_slots = slots
        self._debounce_timer.start(150)
    
    def _do_refresh(self):
        """Execute refresh if palette changed."""
        _t0 = _time.perf_counter()
        slots = self._pending_slots
        key = self._make_cache_key(slots)
        
        if key == self._cache_key and len(self._current_strips) > 0:
            _P.a("_do_refresh", _t0)
            return
        
        self._cache_key = key
        
        # Parse palette
        _t1 = _time.perf_counter()
        profile = describe_palette(slots)
        base_colors = []
        for slot in slots:
            if slot.color is not None:
                comps = get_managed_color_comps(slot.color)[:3]
            elif slot._raw_rgba is not None:
                comps = slot._raw_rgba[:3]
            else:
                comps = (0.5, 0.5, 0.5)
            base_colors.append(self._rgb_to_hex(*comps))
        
        # Generate harmony strips
        _t1 = _time.perf_counter()
        self._current_strips = self._harmony_generator.generate(profile, base_colors)
        _t1 = _time.perf_counter()
        self._render(profile)
        _P.a("_do_refresh", _t0)
    
    def _render(self, profile: PaletteDescription):
        """Render character profile labels + harmony strips."""
        _t0 = _time.perf_counter()
        # Update character profile
        self._mood_label.setText(f"Mood: {profile.mood.capitalize()}")
        self._temperature_label.setText(f"Temperature: {profile.temperature.capitalize()}")
        self._harmony_label.setText(f"Harmony: {profile.harmony.capitalize()}")
        self._value_label.setText(f"Structure: {profile.value_structure.capitalize()}")
        self._focal_label.setText(f"Focus: {profile.focal_note.capitalize()}")
        
        existing_count = self._strips_layout.count()
        new_count = len(self._current_strips)
        
        if existing_count != new_count:
            while self._strips_layout.count():
                item = self._strips_layout.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
                    _P.w_destroy()
            for strip in self._current_strips:
                strip_widget = HarmonyStripWidget(strip)
                strip_widget.chip_clicked.connect(self._on_chip_clicked)
                self._strips_layout.addWidget(strip_widget)
                _P.w_create()
                _P.w_add()
        else:
            for i, strip in enumerate(self._current_strips):
                item = self._strips_layout.itemAt(i)
                if item and item.widget():
                    item.widget().strip = strip
                    item.widget().update()
                    _P.w_update()
        _P.a("_render", _t0)
    
    def _on_chip_clicked(self, hex_color: str):
        """Handle individual chip selection."""
        self.palette_selected.emit([hex_color])
    
    @staticmethod
    def _make_cache_key(slots: List[LocalColorSlot]) -> int:
        """Build hash key from palette."""
        comps_list = []
        for s in slots:
            if s.color is not None:
                comps = get_managed_color_comps(s.color)
            elif s._raw_rgba is not None:
                comps = s._raw_rgba
            else:
                comps = (0.5, 0.5, 0.5, 1.0)
            comps_list.append(tuple(round(c, 4) for c in comps))
        return hash((
            len(slots),
            tuple(comps_list),
        ))
    
    @staticmethod
    def _rgb_to_hex(r: float, g: float, b: float) -> str:
        """Convert RGB (0.0-1.0) to HEX."""
        return '#{:02x}{:02x}{:02x}'.format(
            max(0, min(255, int(r * 255))),
            max(0, min(255, int(g * 255))),
            max(0, min(255, int(b * 255)))
        )
