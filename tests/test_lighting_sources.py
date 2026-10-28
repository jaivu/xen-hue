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
from xhpkg.compute.color_kernel import (light_radiance, srgb_to_linear, linear_to_srgb,
    kelvin_to_rgb, rgb_to_oklch, _fresnel_f0, atmosphere_transmittance)
from xhpkg.compute.lighting_presets import LIGHT_PRESETS
from xhpkg.compute.shading_ramp import build_render_ramp
from xhpkg.compute.ldt_physical import Lighting, ramp_rgb, _swept_key, top_rgb

BASE = (.55, .37, .29)


def lit(key_i=.7, amb_i=.2, **options):
    options.setdefault('ior', 1.0)  # isolate diffuse radiance in analytic checks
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
        # IOR 1 isolates pure diffuse: albedo * total irradiance * exposure.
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

    def test_low_intensities_remain_linear_before_display_encoding(self):
        for source in ('key', 'ambient', 'rim'):
            for intensity in (.001, .003, .01, .03):
                key_i = intensity if source == 'key' else 0
                amb_i = intensity if source == 'ambient' else 0
                rim_i = intensity if source == 'rim' else 0
                result = lit(key_i, amb_i, key_gain=2**2.32,
                             rim_rgb=(1, 1, 1), rim_i=rim_i, rim_factor=1)
                for albedo, displayed in zip(BASE, result):
                    mapped = srgb_to_linear(displayed)
                    recovered = mapped / (1-mapped) / 2**2.32
                    self.assertAlmostEqual(recovered, srgb_to_linear(albedo)*intensity)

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

    def test_ior_uses_normal_incidence_fresnel(self):
        for ior in (1, 1.33, 1.5, 2.42, 2.5):
            self.assertEqual(_fresnel_f0(0, BASE, ior), (((ior-1)/(ior+1))**2,) * 3)
        self.assertEqual(_fresnel_f0(1, BASE, 1.5), BASE)

    def test_material_reflectance_never_exceeds_incoming_radiance(self):
        for metallic in (0, .5, 1):
            for roughness in (0, .5, 1):
                for ior in (1, 1.5, 2.5):
                    result = light_radiance((1, 1, 1), (1, 1, 1), .4, (1, 1, 1), .2,
                        1, 1, roughness, metallic, 1, ior=ior, key_gain=1,
                        spec_extra=100, rim_rgb=(1, 1, 1), rim_i=.3, rim_factor=1)
                    for c in result:
                        mapped = srgb_to_linear(c)
                        self.assertLessEqual(mapped/(1-mapped), .9 + 1e-12)

    def test_ao_blocks_only_ambient_even_when_key_is_lit(self):
        for t in (0, .5, 1):
            for ao in (0, .3, 1):
                result = light_radiance(BASE, (1, 1, 1), .4, (1, 1, 1), .2,
                    t, 1, 1, 0, ao, key_gain=1, ior=1)
                for base, c in zip(BASE, result):
                    mapped = srgb_to_linear(c)
                    self.assertAlmostEqual(mapped/(1-mapped),
                        srgb_to_linear(base) * (.4*t + .2*ao))

    def test_haze_obeys_beer_lambert_before_exposure_and_tonemapping(self):
        for depth in (0, .1, .5, 1):
            trans = math.exp(-3*depth*depth)
            self.assertAlmostEqual(atmosphere_transmittance(depth), trans)
            for gain in (.125, 1, 8):
                result = lit(.4, .2, atmospheric_depth=depth, key_gain=gain)
                for base, actual in zip(BASE, result):
                    surface = srgb_to_linear(base) * .6
                    radiance = (trans*surface + (1-trans)*.2)*gain
                    self.assertAlmostEqual(actual, linear_to_srgb(radiance/(1+radiance)))
        self.assertEqual(lit(0, 0, atmospheric_depth=1), (0, 0, 0))
        # Zero ambient gives extinction, without invented gray or blue light.
        clear = lit(.4, 0, key_gain=1)
        hazy = lit(.4, 0, key_gain=1, atmospheric_depth=.5)
        for near, far in zip(clear, hazy):
            n, f = srgb_to_linear(near), srgb_to_linear(far)
            self.assertAlmostEqual(f/(1-f), n/(1-n)*math.exp(-.75))

    def test_haze_ramp_cube_parity_at_every_step(self):
        for depth in (.1, .6, 1):
            for mode in ('reinhard', 'reinhard_lum', 'aces'):
                lt = Lighting((1, .8, .6), .7, (.4, .6, 1), .2, (.1, .3, 1), .7,
                              exposure_ev=-2, ao=.3, depth=depth, rim=.6, tonemap=mode)
                ramp = build_render_ramp(BASE, key_rgb=lt.key_rgb, key_i=lt.key_i,
                    amb_rgb=lt.amb_rgb, amb_i=lt.amb_i, ground_rgb=lt.ground_rgb,
                    bounce_intensity=lt.bounce_i, exposure_ev=lt.exposure_ev, ior=lt.ior,
                    tonemap_mode=mode, roughness=lt.roughness, metallic=lt.metallic,
                    subsurface=0, ao_factor=lt.ao, atmospheric_depth=depth, rim_strength=.6,
                    steps=12)
                self.assertEqual(ramp, [ramp_rgb(BASE, i/11, lt) for i in range(12)])

    def test_fully_rough_metal_retains_colored_reflection(self):
        for key_i, amb_i in ((.4, 0), (0, .4)):
            result = light_radiance((.8, .5, .2), (1, 1, 1), key_i, (1, 1, 1), amb_i,
                1, 1, 1, 1, 1, key_gain=1)
            self.assertTrue(result[0] > result[1] > result[2] > 0)

    def test_temperature_sweep_center_retains_custom_color_across_ui_range(self):
        for temp in (1000, 2000, 5500, 10000, 20000):
            lt = Lighting((.7, .2, .9), .7, (.3, .5, 1), .2, (0, 0, 0), 0, temp_k=temp)
            self.assertEqual(_swept_key(lt, .5), lt.key_rgb)
            for a, b in zip(top_rgb(BASE, .5, lt), ramp_rgb(BASE, .75, lt)):
                self.assertAlmostEqual(a, b, places=5)
            for q in (0, .25, .75, 1):
                self.assertAlmostEqual(max(_swept_key(lt, q)), max(lt.key_rgb))


class HazeTaper(unittest.TestCase):
    """The slider is quadratic in depth: gentle at 1-20%, same endpoints."""

    def test_transmittance_endpoints_monotonicity_and_low_value_gentleness(self):
        self.assertEqual(atmosphere_transmittance(0), 1.0)
        self.assertAlmostEqual(atmosphere_transmittance(1), math.exp(-3), delta=1e-12)
        samples = [atmosphere_transmittance(i / 100) for i in range(101)]
        for near, far in zip(samples, samples[1:]):
            self.assertGreater(near, far, "transmission must strictly decrease on [0, 1]")
        self.assertGreaterEqual(atmosphere_transmittance(.1), .95)
        self.assertGreaterEqual(atmosphere_transmittance(.2), .85)
        # The clamp pins the slider ends outside [0, 1].
        self.assertEqual(atmosphere_transmittance(-.3), 1.0)
        self.assertAlmostEqual(atmosphere_transmittance(1.7), math.exp(-3), delta=1e-12)

    def test_low_haze_preserves_the_ramp_lightness_range(self):
        anchor = (0x9C / 255, 0x46 / 255, 0x4D / 255)

        def lightness_range(depth):
            ramp = build_render_ramp(anchor, key_rgb=kelvin_to_rgb(5500), key_i=.7,
                amb_rgb=(.65, .80, 1.), amb_i=.2, ground_rgb=(0, 0, 0), bounce_intensity=0,
                exposure_ev=.97, ior=1.5, tonemap_mode="aces", roughness=.5, metallic=0,
                subsurface=0, ao_factor=1., steps=6, atmospheric_depth=depth)
            values = [rgb_to_oklch(*c)[0] for c in ramp]
            return max(values) - min(values)

        clear = lightness_range(0)
        self.assertGreaterEqual(lightness_range(.2), .70 * clear)
        self.assertLessEqual(lightness_range(1), .05 * clear)


if __name__ == '__main__':
    unittest.main()
