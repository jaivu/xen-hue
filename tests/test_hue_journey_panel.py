"""Hue Journey controls and palette, using real offscreen Qt widgets."""
import json
import importlib
from dataclasses import fields, make_dataclass
import os
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
# Avoid executing the Krita plugin entrypoint; stub only its host conversion boundary.
for name, path in (("xhpkg", ROOT), ("xhpkg.compute", ROOT / "compute"),
                   ("xhpkg.core", ROOT / "core"), ("xhpkg.ui", ROOT / "ui"),
                   ("xhpkg.ui.components", ROOT / "ui/components")):
    pkg = types.ModuleType(name)
    pkg.__path__ = [str(path)]
    sys.modules[name] = pkg
utils = types.ModuleType("xhpkg.core.utils")
utils.get_managed_color_comps = tuple
sys.modules[utils.__name__] = utils
try:
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtGui import QColor
except ImportError:
    from PyQt5.QtWidgets import QApplication
    from PyQt5.QtGui import QColor
from xhpkg.ui.hue_journey_panel import HueJourneyPanel, QColorDialog
from xhpkg.compute.hue_journey_engine import HueJourneyParams, generate_hue_journey, oklch_to_srgb
from xhpkg.compute.color_kernel import rgb_to_oklch

APP = QApplication.instance() or QApplication([])
ANCHOR = (.55, .37, .29)


class TestHueJourneyPanel(unittest.TestCase):
    def setUp(self):
        self.panel = HueJourneyPanel()
        self.panel.update_palette(ANCHOR, HueJourneyParams())
        self.addCleanup(self.panel.close)

    def colors(self, panel=None):
        return [b.color.name() for b in (panel or self.panel).swatches]

    def test_default_preview_matches_existing_engine(self):
        L, h, C = rgb_to_oklch(*ANCHOR)
        expected = [QColor.fromRgbF(*oklch_to_srgb(*c)).name()
                    for c in generate_hue_journey((L, C, h), HueJourneyParams())]
        self.assertEqual(self.colors(), expected)

    def test_target_strength_and_preserve_value_refresh_preview(self):
        before = self.colors()
        changed = []
        self.panel.settingsChanged.connect(lambda: changed.append(True))
        self.panel.set_target_color("shadow", QColor("#1c325f"))
        self.assertEqual(self.colors(), before, "0% must disable the target")
        self.panel.strengths["shadow"].setValue(100)
        tinted = self.colors()
        self.assertNotEqual(tinted, before)
        self.panel.preserve_value.setChecked(False)
        self.assertNotEqual(self.colors(), tinted)
        self.assertEqual(len(changed), 3)

    def test_settings_round_trip_and_reset(self):
        self.panel.set_target_color("bounce", QColor("#cd3580"))
        self.panel.strengths["bounce"].setValue(68)
        self.panel.preserve_value.setChecked(False)
        saved = self.panel.settings_json()
        other = HueJourneyPanel(saved)
        self.addCleanup(other.close)
        other.update_palette(ANCHOR, HueJourneyParams())
        self.assertEqual(json.loads(other.settings_json()), json.loads(saved))
        self.assertEqual(self.colors(other), self.colors())
        other.reset_targets()
        default = HueJourneyPanel()
        self.addCleanup(default.close)
        default.update_palette(ANCHOR, HueJourneyParams())
        self.assertEqual(self.colors(other), self.colors(default))
        self.assertEqual(other.settings_json(), default.settings_json())

    def test_malformed_saved_settings_recover(self):
        for saved in ("not-json", "[]", "null", '{"shadow": null}',
                      '{"shadow":{"color":123,"strength":"NaN"}}',
                      '{"shadow":{"color":"bad-color","strength":{}}}'):
            with self.subTest(saved=saved):
                panel = HueJourneyPanel(saved)
                self.addCleanup(panel.close)
                panel.update_palette(ANCHOR, HueJourneyParams())
                self.assertEqual(self.colors(panel), self.colors())
        panel = HueJourneyPanel('{"bounce":{"strength":200}}')
        self.addCleanup(panel.close)
        self.assertEqual(panel.strengths["bounce"].value(), 100)

    def test_dialog_accept_and_cancel(self):
        with patch.object(QColorDialog, "getColor", return_value=QColor("#a74637")):
            self.panel.targets["highlight"].clicked.emit()
        self.assertEqual(self.panel.targets["highlight"].color.name(), "#a74637")
        saved = self.panel.settings_json()
        with patch.object(QColorDialog, "getColor", return_value=QColor()):
            self.panel.targets["highlight"].clicked.emit()
        self.assertEqual(self.panel.settings_json(), saved)

    def test_swatch_click_emits_displayed_color_and_keeps_anchor(self):
        selected = []
        self.panel.colorSelected.connect(selected.append)
        before = self.colors()
        for button in self.panel.swatches:
            button.clicked.emit()
            self.assertEqual(selected[-1].name(), button.color.name())
        self.assertEqual(self.panel._anchor, ANCHOR)
        self.assertEqual(self.colors(), before)

    def test_legacy_parameter_schema_keeps_target_controls_working(self):
        target_fields = {"preserve_value", "highlight_target", "shadow_target", "bounce_target",
                         "highlight_target_strength", "shadow_target_strength", "bounce_target_strength"}
        legacy_type = make_dataclass("LegacyHueJourneyParams", [
            (f.name, f.type, f.default) for f in fields(HueJourneyParams) if f.name not in target_fields
        ])
        params = legacy_type()
        module = sys.modules[HueJourneyPanel.__module__]
        calls = []
        def legacy_generator(anchor, legacy_params):
            # The old engine understands only lighting/material parameters.
            self.assertFalse(any(hasattr(legacy_params, name) for name in target_fields))
            calls.append(legacy_params)
            return generate_hue_journey(anchor, HueJourneyParams(**vars(legacy_params)))

        with patch.object(module, "generate_hue_journey", side_effect=legacy_generator):
            self.panel.update_palette(ANCHOR, params)
            baseline = self.colors()
            self.panel.strengths["shadow"].setValue(70)
            tinted = self.colors()
            self.assertNotEqual(tinted, baseline)
            self.panel.preserve_value.setChecked(False)
            self.assertNotEqual(self.colors(), tinted)
            legacy_colors = self.colors()
        self.panel.update_palette(ANCHOR, HueJourneyParams())
        self.assertEqual(self.colors(), legacy_colors)
        self.assertGreaterEqual(len(calls), 3)

    def test_krita_settings_and_manager_wiring(self):
        # Exercise the real state/coordinator/manager methods with synthetic
        # host settings and colour conversion; no live Krita API is asserted.
        class Settings:
            def __init__(self):
                self.values = {}
            def readSetting(self, group, key, default):
                return self.values.get((group, key), default)
            def writeSetting(self, group, key, value):
                self.values[group, key] = value
            def notifier(self):
                return types.SimpleNamespace(setActive=lambda enabled: None)

        storage = Settings()
        host = types.ModuleType("krita")
        host.Krita = types.SimpleNamespace(instance=lambda: storage)
        host.ManagedColor = host.Canvas = host.DockWidget = object
        conversions = dict(
            Light=lambda color, intensity: types.SimpleNamespace(color=color, intensity=intensity),
            q_to_managed_color=lambda canvas, color: color.getRgbF(),
            managed_to_q_color=lambda canvas, color: QColor.fromRgbF(*color),
            copy_managed_color=tuple,
            set_managed_color_comps=lambda color, components: tuple(components),
            get_color_idx=lambda color, colors: -1,
            delete_layout=lambda layout: None,
        )
        with patch.dict(sys.modules, {"krita": host}), patch.multiple(utils, create=True, **conversions):
            state_module = importlib.import_module("xhpkg.core.state")
            sys.modules["xhpkg.core"].ApplicationState = state_module.ApplicationState
            sys.modules["xhpkg.compute"].ColorEngine = importlib.import_module("xhpkg.compute.color_engine").ColorEngine
            app_module = importlib.import_module("xhpkg.app")
            manager_module = importlib.import_module("xhpkg.color_manager")
            # Old ground/bounce settings must not accidentally turn on the new rim.
            storage.values[state_module.SETTINGS_KEY, "bounce_i"] = "0.9"
            storage.values[state_module.SETTINGS_KEY, "ground_r"] = "1.0"
            app = app_module.App(None, current_color=(*ANCHOR, 1))
            self.assertEqual(app.bounce_intensity, 0)
            self.assertEqual(app.ground_color[:3], (0, 0, 0))
            app.ground_color = (.2, .4, .9, 1)
            app.bounce_intensity = .65
            app.save_settings()
            rim_restored = app_module.App(None, current_color=(*ANCHOR, 1))
            self.assertEqual(rim_restored.bounce_intensity, .65)
            for actual, wanted in zip(rim_restored.ground_color[:3], (.2, .4, .9)):
                self.assertAlmostEqual(actual, wanted, places=4)
            harness = types.SimpleNamespace(app=app, hue_journey_section=self.panel,
                                          _debounce_save_settings=app.save_settings)
            self.panel.settingsChanged.connect(
                lambda: manager_module.ColorManager._on_journey_settings_changed(harness))
            self.panel.strengths["shadow"].setValue(65)
            saved = self.panel.settings_json()
            self.assertEqual(app.hue_journey_settings, saved)
            self.assertEqual(storage.values[state_module.SETTINGS_KEY, "hue_journey"], saved)
            restored = app_module.App(None, current_color=(*ANCHOR, 1))
            self.assertEqual(restored.hue_journey_settings, saved)
            before = self.colors()
            manager_module.ColorManager._refresh_hue_journey(harness)
            self.assertEqual(self.panel._anchor, ANCHOR)
            self.assertEqual(self.panel._params.shadow_strength, app.ao_factor)
            self.assertNotEqual(self.colors(), before)
            app.metallic = .9
            before = self.colors()
            manager_module.ColorManager._refresh_hue_journey(harness)
            self.assertNotEqual(self.colors(), before)

            # Preset metadata, colors and intensities are coherent on the first
            # render/save, even with no canvas. Test the actual UI handlers.
            from xhpkg.ui.components.parameter_slider import ParameterSlider
            from xhpkg.compute.lighting_presets import LIGHT_PRESETS
            from xhpkg.compute.color_kernel import kelvin_to_rgb
            harness.main_light_color_btn = self.panel.targets["highlight"]
            harness.ambient_light_color_btn = self.panel.targets["shadow"]
            harness.key_intensity_slider = self.panel.strengths["highlight"]
            harness.amb_intensity_slider = self.panel.strengths["shadow"]
            harness.light_temp_slider = ParameterSlider(min=2000, max=10000, value=5500)
            harness.light_tint_slider = ParameterSlider(min=-100, max=100, value=0)
            harness._update_temp_qualifier = lambda: None
            harness._sync_light_preset_selection = lambda: None
            harness._show_status = lambda *args, **kwargs: None
            harness.apply_preset = types.MethodType(manager_module.ColorManager.apply_preset, harness)
            seen = []
            harness.update_color_row = lambda **kwargs: seen.append((app.light_temp_k, app.light_tint))
            for _, key, ki, ambient, ai, name, _, temp, tint in LIGHT_PRESETS:
                manager_module.ColorManager._apply_light_preset(harness, None, key, ki, ambient, ai, name, temp, tint)
                self.assertEqual(seen[-1], (temp, tint))
                self.assertEqual(float(storage.values[state_module.SETTINGS_KEY, "light_temp_k"]), temp)
                self.assertEqual(float(storage.values[state_module.SETTINGS_KEY, "light_tint"]), tint)
                for actual, wanted in zip(app.main_light.color[:3], kelvin_to_rgb(temp, tint)):
                    self.assertAlmostEqual(actual, wanted, places=4)
                self.assertEqual(app.main_light.intensity, ki)
                self.assertEqual(app.ambient_light.intensity, ai)
                self.assertEqual(app.ground_color, (.2, .4, .9, 1))
                self.assertEqual(app.bounce_intensity, .65)
            # Opening the dock must not replace a user's custom lighting.
            harness._sync_light_preset_selection = lambda: False
            app.main_light.color = (.13, .21, .76, 1)
            manager_module.ColorManager._ensure_launch_light_default(harness)
            self.assertEqual(app.main_light.color, (.13, .21, .76, 1))

    def test_anchor_and_material_changes_refresh(self):
        before = self.colors()
        self.panel.update_palette((.3, .6, .4), HueJourneyParams())
        self.assertNotEqual(self.colors(), before)
        before = self.colors()
        self.panel.update_palette((.3, .6, .4), HueJourneyParams(metallic=.9, roughness=.1))
        self.assertNotEqual(self.colors(), before)
        params = HueJourneyParams()
        self.panel.update_palette(ANCHOR, params)
        before = self.colors()
        params.roughness = 0.1
        self.panel.update_palette(ANCHOR, params)
        self.assertNotEqual(self.colors(), before)


if __name__ == "__main__":
    unittest.main()
