"""Four-color regressions without Krita or a native extension. Run as a script."""
import colorsys
import math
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
from xhpkg.compute.color_kernel import srgb_to_linear, linear_to_srgb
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

    def test_haze_changes_all_lit_chips_before_tonemapping_and_invalidates_cache(self):
        near = self.engine.get_current_color_mix()
        self.assertIs(self.engine.get_current_color_mix(), near)
        for depth in (.4, 1., 0.):
            with self.subTest(depth=depth):
                self.state.atmospheric_depth = depth
                actual = self.engine.get_current_color_mix()
                self.assertEqual(actual[0], near[0])
                transmission = math.exp(-3*depth*depth)
                gain = 2**self.state.exposure_ev
                for i in (1, 2, 3):
                    expected = []
                    for c, ambient in zip(near[i][:3], self.state.ambient_light.color[:3]):
                        mapped = srgb_to_linear(c)
                        radiance = mapped/(1-mapped)/gain
                        airlight = srgb_to_linear(ambient)*self.state.ambient_light.intensity
                        hazy = gain*(transmission*radiance + (1-transmission)*airlight)
                        expected.append(linear_to_srgb(hazy/(1+hazy)))
                    for got, want in zip(actual[i][:3], expected):
                        self.assertAlmostEqual(got, want)
                    self.assertEqual(actual[i][3], .6)
                if depth:
                    self.assertNotEqual(actual[2:], near[2:])
                else:
                    self.assertEqual(actual, near)
                self.assertIs(self.engine.get_current_color_mix(), actual)

    def test_rim_is_independent_of_key_and_shadow_chips(self):
        self.state.bounce_intensity = 0
        base = self.engine.get_current_color_mix()
        self.assertEqual(base[3], base[1], "off rim preview is the key+ambient result")
        for color, intensity in (((0, 0, 0, 1), 1), ((.1, .2, 1, 1), .8)):
            self.state.ground_color = color
            self.state.bounce_intensity = intensity
            result = self.engine.get_current_color_mix()
            self.assertEqual(result[:3], base[:3])
            if color[:3] == (0, 0, 0):
                self.assertEqual(result[3], base[3])
            else:
                self.assertNotEqual(result[3], base[3])

    def test_rim_boost_updates_only_rim_and_invalidates_cache(self):
        self.state.ground_color = (.1, .3, 1, 1)
        self.state.bounce_intensity = .7
        normal = self.engine.get_current_color_mix()
        boosted = self.engine.get_current_color_mix(rim_boost=.6)
        self.assertEqual(boosted[:3], normal[:3])
        self.assertNotEqual(boosted[3], normal[3])
        self.assertIs(self.engine.get_current_color_mix(rim_boost=.6), boosted)
        self.assertEqual(self.engine.get_current_color_mix(), normal)
        for color, intensity in (((0, 0, 0, 1), .7), ((.1, .3, 1, 1), 0)):
            self.state.ground_color, self.state.bounce_intensity = color, intensity
            self.assertEqual(self.engine.get_current_color_mix(rim_boost=.6),
                             self.engine.get_current_color_mix())

    def test_no_lights_leave_only_local_albedo_chip(self):
        self.state.main_light.intensity = self.state.ambient_light.intensity = 0
        self.state.bounce_intensity = 0
        self.state.atmospheric_depth = 1
        colors = self.engine.get_current_color_mix()
        self.assertEqual(colors[0], self.state.active_local_srgb)
        self.assertTrue(all(color[:3] == (0, 0, 0) for color in colors[1:]))

    def test_live_lighting_snapshot_carries_shadow_controls(self):
        lt = lighting_from_app(self.state)
        self.assertEqual(lt.hue_shift_amount, self.state.hue_shift_amount)
        self.assertEqual(lt.hue_shift_grid_mode, self.state.hue_shift_grid_mode)
        self.assertEqual(lt.temp_k, self.state.light_temp_k)
        self.state.hue_shift_grid_mode = 3
        self.assertNotEqual(lt, lighting_from_app(self.state))


if __name__ == "__main__":
    unittest.main()
