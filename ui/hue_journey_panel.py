"""Artist-directed hue journeys, separate from the physical shading ramp."""
import json
import math
from dataclasses import fields, replace

try:
    from PyQt6.QtWidgets import QHBoxLayout, QLabel, QCheckBox, QColorDialog, QPushButton
    from PyQt6.QtGui import QColor
    from PyQt6.QtCore import pyqtSignal
except ImportError:
    from PyQt5.QtWidgets import QHBoxLayout, QLabel, QCheckBox, QColorDialog, QPushButton
    from PyQt5.QtGui import QColor
    from PyQt5.QtCore import pyqtSignal

from .components.color_widgets import CollapsibleSection, ColorBtn
from .components.parameter_slider import ParameterSlider
from ..compute.hue_journey_engine import (
    HueJourneyParams, generate_hue_journey, oklch_to_srgb,
)
from ..compute.color_kernel import rgb_to_oklch
from ..compute.hue_journey_targets import apply_zone_targets


class HueJourneyPanel(CollapsibleSection):
    settingsChanged = pyqtSignal()
    colorSelected = pyqtSignal(QColor)
    targetCaptureRequested = pyqtSignal(str)
    DEFAULTS = {"highlight": "#eac79c", "shadow": "#527a96", "bounce": "#7fbbb3"}

    def __init__(self, settings="{}", parent=None):
        super().__init__("HUE JOURNEY", parent)
        self._anchor = None
        self._params = HueJourneyParams()
        self._signature = None
        self.targets = {}
        self.strengths = {}
        try:
            saved = json.loads(settings)
        except (ValueError, TypeError):
            saved = {}
        if not isinstance(saved, dict):
            saved = {}
        self.content_layout.setContentsMargins(0, 4, 0, 4)
        self.content_layout.setSpacing(3)
        hint = QLabel("Targets refine the palette • click a swatch to paint")
        hint.setWordWrap(True)
        hint.setToolTip("Choose each target color, then adjust its influence. 0% keeps the original journey. These controls do not repaint your canvas.")
        hint.setStyleSheet("font-size: 9px; color: #9DA9A0;")
        self.add_widget(hint)
        for zone, default in self.DEFAULTS.items():
            data = saved.get(zone, {})
            if not isinstance(data, dict):
                data = {}
            name = data.get("color", default)
            color = QColor(name) if isinstance(name, str) else QColor(default)
            if not color.isValid():
                color = QColor(default)
            try:
                strength = float(data.get("strength", 0))
            except (ValueError, TypeError):
                strength = 0.0
            if not math.isfinite(strength):
                strength = 0.0
            strength = max(0.0, min(100.0, strength))
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(4)
            button = ColorBtn(color)
            button.setFixedSize(24, 24)
            button.setAccessibleName(f"{zone.title()} target color")
            button.setToolTip(f"Click: choose {zone} target color\nCtrl+click: use current foreground color")
            button.clicked.connect(lambda z=zone: self._choose_target(z))
            button.ctrl_clicked.connect(lambda z=zone: self.targetCaptureRequested.emit(z))
            self.targets[zone] = button
            row.addWidget(button)
            slider = ParameterSlider(label=zone.title(), min=0, max=100,
                                     value=strength, decimals=0, suffix="%")
            slider.setToolTip("Target influence: 0% keeps the original journey, 100% uses the target")
            slider.valueChanged.connect(self._controls_changed)
            self.strengths[zone] = slider
            slider.setAccessibleName(f"{zone.title()} target influence")
            row.addWidget(slider, 1)
            self.add_layout(row)
        # The palette stays next to the paint controls; details remain discoverable
        # without a separate section or popup.
        self.swatches = []
        palette_row = QHBoxLayout()
        palette_row.setContentsMargins(0, 0, 0, 0)
        palette_row.setSpacing(1)
        for i in range(16):
            button = ColorBtn(QColor("#808080"))
            button.setFixedHeight(22)
            button.setAccessibleName(f"Journey step {i + 1}")
            button.setToolTip(f"Journey step {i + 1} — click to set foreground")
            button.clicked.connect(lambda b=button: self.colorSelected.emit(QColor(b.color)))
            self.swatches.append(button)
            palette_row.addWidget(button, 1)
        self.add_layout(palette_row)
        zones = QLabel("Highlight → Local → Shadow → Bounce → Deep")
        zones.setWordWrap(True)
        zones.setStyleSheet("font-size: 9px; color: #859289;")
        self.add_widget(zones)
        controls = QHBoxLayout()
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(4)
        self.preserve_value = QCheckBox("Preserve Value")
        self.preserve_value.setChecked(saved.get("preserve_value", True) is not False)
        self.preserve_value.setToolTip("Keep the journey's light–dark structure while changing hue and chroma (OKLab lightness)")
        self.preserve_value.toggled.connect(self._controls_changed)
        controls.addWidget(self.preserve_value)
        controls.addStretch()
        reset = QPushButton("Reset")
        reset.setFixedSize(48, 24)
        reset.setToolTip("Reset target colors and influence; preserve value stays on")
        reset.setStyleSheet("QPushButton { color: #9DA9A0; background: #2D353B; border: 1px solid #475258; font-size: 10px; } QPushButton:hover { color: #D3C6AA; border-color: #A7C080; }")
        reset.clicked.connect(self.reset_targets)
        controls.addWidget(reset)
        self.add_layout(controls)

    def settings_json(self):
        saved = {zone: {"color": button.color.name(), "strength": self.strengths[zone].value()}
                 for zone, button in self.targets.items()}
        saved["preserve_value"] = self.preserve_value.isChecked()
        return json.dumps(saved, sort_keys=True)

    def _choose_target(self, zone):
        color = QColorDialog.getColor(self.targets[zone].color, self, f"{zone.title()} target")
        if color.isValid():
            self.set_target_color(zone, color)

    def set_target_color(self, zone, color):
        if not color.isValid():
            return
        self.targets[zone].color = [color.redF(), color.greenF(), color.blueF(), 1.0]
        self._controls_changed()

    def reset_targets(self):
        for zone, name in self.DEFAULTS.items():
            self.targets[zone].color = list(QColor(name).getRgbF())
            self.strengths[zone].blockSignals(True)
            self.strengths[zone].setValue(0)
            self.strengths[zone].blockSignals(False)
        self.preserve_value.blockSignals(True)
        self.preserve_value.setChecked(True)
        self.preserve_value.blockSignals(False)
        self._controls_changed()

    def _controls_changed(self, *_args):
        self._signature = None
        if self._anchor is not None:
            self.update_palette(self._anchor, self._params)
        self.settingsChanged.emit()

    def update_palette(self, anchor_rgb, params):
        anchor_rgb = tuple(anchor_rgb)
        signature = (anchor_rgb, tuple(vars(params).items()), self.settings_json())
        if signature == self._signature:
            return
        self._anchor, self._params = anchor_rgb, params
        options = {"preserve_value": self.preserve_value.isChecked()}
        for zone, button in self.targets.items():
            L, h, C = rgb_to_oklch(button.color.redF(), button.color.greenF(), button.color.blueF())
            options[f"{zone}_target"] = (L, C, h)
            options[f"{zone}_target_strength"] = self.strengths[zone].value() / 100.0
        L, h, C = rgb_to_oklch(*anchor_rgb)
        # Only pass baseline fields to the engine constructor. Old engine
        # dataclasses do not accept the target options; blending remains fully
        # functional through the shared helper after baseline generation.
        supported = {field.name for field in fields(params)}
        baseline_options = {"steps": len(self.swatches)}
        for zone in self.targets:
            name = f"{zone}_target_strength"
            if name in supported:
                baseline_options[name] = 0.0  # avoid applying targets twice
        baseline = generate_hue_journey((L, C, h), replace(params, **baseline_options))
        journey = apply_zone_targets(baseline, **options)
        for button, lch in zip(self.swatches, journey):
            button.color = [*oklch_to_srgb(*lch), 1.0]
        self._signature = signature
