"""AO ships at 40% (sunny-day shadow depth), and lowering it must deepen the ramp.

AO is the fraction of ambient light that still reaches the shadow side
(``amb_i * af * ao``), so 1.0 meant "no occlusion" -- a flat, fully filled
shadow. At the shipped Key 70% / Ambient 12.1% that squeezed the whole 12-step
ramp into 3.45 EV; 0.40 widens it to 5.36 EV and drops R1 from OKLab L 0.348 to
0.221. The painted faces in a real scene only cover a slice of the ramp, which
is why the flat default read as "no sunny-day shadow".

These tests pin the new default in three places (state, MaterialProfile, the
material reset button) and pin the direction of the ramp response.
"""
import importlib
import sys
import types
import unittest
from unittest.mock import patch

import test_hue_journey_panel as H  # shared offscreen Qt/package bootstrap
import test_ao_slider as A  # Settings + Qt class imports, same host bootstrap

from xhpkg.core.models import MaterialProfile


def oklab_l(hex_string):
    """OKLab L of a "#rrggbb" string."""
    from xhpkg.compute.color_kernel import rgb_to_oklch
    h = hex_string.lstrip("#")
    rgb = tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    return rgb_to_oklch(*rgb)[0]


def linear_luminance(hex_string):
    from xhpkg.compute.color_kernel import srgb_to_linear
    h = hex_string.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    return 0.2126 * srgb_to_linear(r) + 0.7152 * srgb_to_linear(g) + 0.0722 * srgb_to_linear(b)


class TestAODefault(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        storage = A.Settings()
        cls.storage = storage
        host = types.ModuleType("krita")
        host.Krita = types.SimpleNamespace(instance=lambda: storage)
        host.ManagedColor = lambda *args: types.SimpleNamespace(
            components=lambda: [0, 0, 0, 1], setComponents=lambda components: None)
        host.Canvas = object
        host.DockWidget = A.QDockWidget
        cls.host_patch = patch.dict(sys.modules, {"krita": host})
        cls.host_patch.start()

        cls.utils_patch = patch.multiple(
            H.utils, create=True,
            Light=lambda color, intensity: types.SimpleNamespace(color=color, intensity=intensity),
            q_to_managed_color=lambda canvas, color: color.getRgbF(),
            managed_to_q_color=lambda canvas, color: H.QColor.fromRgbF(*color),
            copy_managed_color=tuple,
            set_managed_color_comps=lambda color, components: tuple(components),
            get_color_idx=lambda color, colors: -1,
            delete_layout=lambda layout: None,
        )
        cls.utils_patch.start()

        state = importlib.import_module("xhpkg.core.state")
        sys.modules["xhpkg.core"].ApplicationState = state.ApplicationState
        sys.modules["xhpkg.compute"].ColorEngine = importlib.import_module(
            "xhpkg.compute.color_engine").ColorEngine
        cls.app_module = importlib.import_module("xhpkg.app")
        manager_module = importlib.import_module("xhpkg.color_manager")
        sys.modules["xhpkg.ui.components"].HoverIconBtn = manager_module.HoverIconBtn
        sys.modules["xhpkg.ui.components"].create_divider = manager_module.create_divider

        cls.app = cls.app_module.App(None, current_color=(*H.ANCHOR, 1))
        cls.manager = manager_module.ColorManager(cls.app, "ao-default-test")

    @classmethod
    def tearDownClass(cls):
        for widget in H.APP.topLevelWidgets():
            widget.close()
            widget.deleteLater()
        A.QCoreApplication.sendPostedEvents(None, A.QEvent.Type.DeferredDelete)
        A.QThreadPool.globalInstance().waitForDone(2000)
        H.APP.processEvents()
        cls.utils_patch.stop()
        cls.host_patch.stop()

    def setUp(self):
        self.manager._update_colors_timer.stop()
        self.manager._save_settings_timer.stop()
        self.manager.color_lock = False

    def tearDown(self):
        self.manager._update_colors_timer.stop()
        self.manager._save_settings_timer.stop()
        H.APP.processEvents()

    # ── default value ────────────────────────────────────────────────────────
    def test_fresh_state_defaults_to_40(self):
        fresh = self.app_module.App(None, current_color=(*H.ANCHOR, 1))
        self.assertAlmostEqual(fresh.ao_factor, 0.40, places=6)

    def test_material_profile_default_matches_the_app_default(self):
        self.assertAlmostEqual(MaterialProfile().ao_factor, 0.40, places=6)
        self.assertAlmostEqual(MaterialProfile.from_dict({}).ao_factor, 0.40, places=6)

    def test_material_reset_restores_40(self):
        self.manager.slot_reset_material_defaults()
        self.assertAlmostEqual(self.app.ao_factor, 0.40, places=6)
        self.assertEqual(self.manager.ao_slider.value(), 40)

    def test_saved_value_still_wins(self):
        """Existing sessions keep their saved AO; the default only affects new ones."""
        self.storage.values[("xen_hue_pro", "ao")] = "0.85"
        try:
            restored = self.app_module.App(None, current_color=(*H.ANCHOR, 1))
            self.assertAlmostEqual(restored.ao_factor, 0.85, places=6)
        finally:
            self.storage.values.pop(("xen_hue_pro", "ao"))

    # ── ramp direction (the reason for the change) ───────────────────────────
    def _ramp(self, ao):
        self.app.ao_factor = ao
        self.manager._refresh_shading_ramp(force=True)
        return [btn.color.name() for btn in self.manager.shading_ramp_btns]

    def test_lowering_ao_deepens_the_shadow_end(self):
        flat = self._ramp(1.0)
        deep = self._ramp(0.40)
        self.assertLess(
            oklab_l(deep[0]), oklab_l(flat[0]) - 0.10,
            f"R1 must drop by >0.10 OKLab L: {flat[0]} -> {deep[0]}")
        self.assertGreater(
            linear_luminance(deep[-1]) / linear_luminance(deep[0]),
            linear_luminance(flat[-1]) / linear_luminance(flat[0]),
            "shadow -> lit contrast must widen")

    def test_lowering_ao_leaves_the_lit_end_alone(self):
        flat = self._ramp(1.0)
        deep = self._ramp(0.40)
        self.assertLess(abs(oklab_l(deep[-1]) - oklab_l(flat[-1])), 0.02,
                        f"R12 must barely move: {flat[-1]} -> {deep[-1]}")

    def test_ramp_is_monotonic_in_ao(self):
        previous = None
        for ao in (1.0, 0.7, 0.5, 0.4, 0.3):
            shadow_l = oklab_l(self._ramp(ao)[0])
            if previous is not None:
                self.assertLess(shadow_l, previous + 1e-9,
                                f"AO {ao} must not lighten the shadow end")
            previous = shadow_l


if __name__ == "__main__":
    unittest.main(verbosity=2)
