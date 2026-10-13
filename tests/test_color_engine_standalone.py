"""Four-color regressions without Krita or a native extension. Run as a script."""
import colorsys
import importlib
import os
import sys
import types
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for name, path in (("xhpkg", ROOT), ("xhpkg.compute", os.path.join(ROOT, "compute")),
                   ("xhpkg.core", os.path.join(ROOT, "core"))):
    pkg = types.ModuleType(name)
    pkg.__path__ = [path]
    sys.modules[name] = pkg

# Isolate only the Krita conversion boundary; exercise the real engine/kernel.
utils = types.ModuleType("xhpkg.core.utils")
utils.get_managed_color_comps = tuple
utils.copy_managed_color = lambda color: color
utils.set_managed_color_comps = lambda color, rgba: tuple(rgba)
sys.modules[utils.__name__] = utils
with patch.dict(sys.modules, {"xhpkg.lib_xen": None}):
    engine_module = importlib.import_module("xhpkg.compute.color_engine")
from xhpkg.compute.color_kernel import atmospheric_perspective
from xhpkg.compute.ldt_physical import lighting_from_app


class State:
    def __init__(self):
        self.active_local_srgb = (.55, .37, .29, .6)
        self.active_local_color = None
        self.main_light = types.SimpleNamespace(color=(1., .953, .881, 1.), intensity=.7)
        self.ambient_light = types.SimpleNamespace(color=(.723, .864, 1., 1.), intensity=.2)
        self.ground_color = (1., .9216, .8235, 1.)
        self.exposure_ev = 2.32
        self.ior = 1.5
        self.tonemap_mode = "reinhard"
        self.surface_roughness = .5
        self.metallic = self.subsurface_scattering = 0.
        self.ao_factor = 1.
        self.hue_shift_amount = .35
        self.hue_shift_warmth = -.2
        self.hue_shift_grid_mode = 1
        self.light_temp_k = 2700.
        self.bounce_intensity = .2
        self.shadow_chroma_compression = self.highlight_expansion = 1.
        self.atmospheric_depth = 0.
        self.cache = (None, None)

    def get_color_mix_cache(self):
        return self.cache

    def set_color_mix_cache(self, key, result):
        self.cache = (result, key)


class ColorEngineRegressions(unittest.TestCase):
    def setUp(self):
        self.state = State()
        self.engine = engine_module.ColorEngine(self.state)

    def test_missing_native_extension_renders_colored_neutral_and_black_locals(self):
        for rgb in ((1., 0., 0.), (.5, .5, .5), (0., 0., 0.)):
            with self.subTest(rgb=rgb):
                self.assertEqual(engine_module.to_hsv(rgb), colorsys.rgb_to_hsv(*rgb))
                self.state.active_local_srgb = (*rgb, .6)
                mix = self.engine.get_current_color_mix()
                self.assertEqual(len(mix), 4)
                self.assertEqual(mix[0], (*rgb, .6))
                self.assertTrue(all(0. <= c <= 1. for color in mix for c in color))

    def test_depth_changes_shadow_and_bounce_and_invalidates_cache(self):
        near = self.engine.get_current_color_mix()
        self.assertIs(self.engine.get_current_color_mix(), near)
        for depth in (.4, 1., 0.):
            with self.subTest(depth=depth):
                self.state.atmospheric_depth = depth
                actual = self.engine.get_current_color_mix()
                self.assertEqual(actual[:2], near[:2])
                for i in (2, 3):
                    expected = atmospheric_perspective(near[i][:3], self.state.ambient_light.color[:3],
                                                       min(depth, .85))
                    for got, want in zip(actual[i][:3], expected):
                        self.assertAlmostEqual(got, want)
                    self.assertEqual(actual[i][3], .6)
                if depth:
                    self.assertNotEqual(actual[2:], near[2:])
                else:
                    self.assertEqual(actual, near)
                self.assertIs(self.engine.get_current_color_mix(), actual)

    def test_live_lighting_snapshot_carries_shadow_controls(self):
        lt = lighting_from_app(self.state)
        self.assertEqual(lt.hue_shift_amount, self.state.hue_shift_amount)
        self.assertEqual(lt.hue_shift_grid_mode, self.state.hue_shift_grid_mode)
        self.assertEqual(lt.temp_k, self.state.light_temp_k)
        self.state.hue_shift_grid_mode = 3
        self.assertNotEqual(lt, lighting_from_app(self.state))


if __name__ == "__main__":
    unittest.main()
