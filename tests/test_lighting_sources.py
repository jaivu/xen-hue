"""Lighting invariants: independent sources, linear addition, and preset consistency."""
import math
import os
import sys
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for name, path in (("xhpkg", ROOT), ("xhpkg.compute", os.path.join(ROOT, "compute"))):
    package = types.ModuleType(name)
    package.__path__ = [path]
    sys.modules[name] = package
from xhpkg.compute.color_kernel import light_radiance, srgb_to_linear, linear_to_srgb, kelvin_to_rgb
from xhpkg.compute.lighting_presets import LIGHT_PRESETS
from xhpkg.compute.shading_ramp import build_render_ramp
from xhpkg.compute.ldt_physical import Lighting, ramp_rgb

BASE = (.55, .37, .29)


def lit(key_i=.7, amb_i=.2, **options):
    return light_radiance(BASE, (1, 1, 1), key_i, (1, 1, 1), amb_i,
                          1, 1, 1, 0, 1, **options)


class LightingSources(unittest.TestCase):
    def test_all_sources_off_is_black_and_small_light_has_no_albedo_jump(self):
        self.assertEqual(lit(0, 0), (0, 0, 0))
        self.assertEqual(lit(0, 0, rim_rgb=(0, 0, 0), rim_i=1, rim_factor=1), (0, 0, 0))
        faint = lit(1e-8, 0)
        self.assertTrue(all(0 < c < 1e-5 for c in faint))

    def test_black_or_zero_rim_is_exact_identity(self):
        for tone in ('reinhard', 'reinhard_lum', 'aces'):
            primary = lit(tone_mode=tone)
            self.assertEqual(lit(tone_mode=tone, rim_rgb=(0, 0, 0), rim_i=1, rim_factor=1), primary)
            self.assertEqual(lit(tone_mode=tone, rim_rgb=(1, .2, .1), rim_i=0, rim_factor=1), primary)
            self.assertEqual(lit(tone_mode=tone, rim_rgb=(1, .2, .1), rim_i=1, rim_factor=0), primary)

    def test_radiance_adds_before_single_tonemap_and_exposure_applies_to_ambient(self):
        # Fully rough dielectric: pure albedo * (key + ambient + rim) * exposure.
        result = lit(.3, .2, key_gain=2, rim_rgb=(1, 1, 1), rim_i=.4, rim_factor=.5)
        for c, actual in zip(BASE, result):
            radiance = srgb_to_linear(c) * (.3 + .2 + .4 * .5) * 2
            self.assertAlmostEqual(actual, linear_to_srgb(radiance / (1 + radiance)))
        for key_i, amb_i in ((.4, 0), (0, .4)):
            low = lit(key_i, amb_i, key_gain=1)
            high = lit(key_i, amb_i, key_gain=2)
            for a, b in zip(low, high):
                self.assertGreater(b, a)
                # Invert Reinhard to check an exact doubling before tonemapping.
                la, lb = srgb_to_linear(a), srgb_to_linear(b)
                self.assertAlmostEqual(lb / (1-lb), 2 * la / (1-la))

    def test_third_light_works_without_key_or_ambient(self):
        result = lit(0, 0, rim_rgb=(0, 0, 1), rim_i=.7, rim_factor=1)
        self.assertEqual(result[:2], (0, 0))
        self.assertGreater(result[2], 0)

    def test_saturated_sources_stay_in_display_range_for_every_tonemap(self):
        for tone in ('reinhard', 'reinhard_lum', 'aces'):
            for rgb in ((1, 0, 0), (0, 1, 0), (0, 0, 1)):
                color = light_radiance((1, 1, 1), rgb, 1, rgb, 1, 1, 1, 0, 0, 1,
                                       key_gain=64, tone_mode=tone, rim_rgb=rgb, rim_i=1, rim_factor=1.6)
                self.assertTrue(all(math.isfinite(c) and 0 <= c <= 1 for c in color))

    def test_ramp_zero_rim_does_not_darken_penumbra_and_matches_cube(self):
        for color, strength in (((0, 0, 0), 1), ((1, .3, .1), 0), ((.1, .3, 1), .8)):
            kw = dict(key_rgb=(1, .9, .8), key_i=.7, amb_rgb=(.6, .8, 1), amb_i=.2,
                      ground_rgb=color, bounce_intensity=strength, exposure_ev=2.32,
                      ior=1.5, tonemap_mode='reinhard', roughness=.5, metallic=0,
                      subsurface=0, ao_factor=1, rim_strength=.6)
            ramp = build_render_ramp(BASE, steps=21, **kw)
            snapshot = Lighting(kw['key_rgb'], .7, kw['amb_rgb'], .2, color, strength, rim=.6)
            for i, actual in enumerate(ramp):
                t = i / 20
                self.assertEqual(actual, ramp_rgb(BASE, t, snapshot))
                primary = light_radiance(BASE, kw['key_rgb'], .7, kw['amb_rgb'], .2,
                                          t, 1, .5, 0, 1, key_gain=2**2.32)
                if t <= .78 or strength == 0 or color == (0, 0, 0):
                    self.assertEqual(actual, primary)
            if color != (0, 0, 0) and strength:
                self.assertNotEqual(ramp[-1], primary)

    def test_presets_use_the_temperature_slider_conversion(self):
        self.assertEqual(len(LIGHT_PRESETS), 10)
        for _, key, key_i, ambient, amb_i, name, _, kelvin, tint in LIGHT_PRESETS:
            with self.subTest(preset=name):
                self.assertEqual(key, kelvin_to_rgb(kelvin, tint))
                self.assertTrue(0 <= key_i <= 1 and 0 <= amb_i <= 1)
                self.assertTrue(all(0 <= c <= 1 for c in (*key, *ambient)))


if __name__ == '__main__':
    unittest.main()
