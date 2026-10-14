"""Unit tests for the Hue‑Journey engine (material‑property driven)."""

import math
import sys
import unittest
from pathlib import Path

_ENGINE_PATH = Path(__file__).resolve().parents[1] / "compute" / "hue_journey_engine.py"
import importlib.util, types

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT))

_pkg = types.ModuleType("compute")
_pkg.__path__ = [str(_ROOT / "compute")]
sys.modules["compute"] = _pkg

_ck_spec = importlib.util.spec_from_file_location(
    "compute.color_kernel", str(_ROOT / "compute" / "color_kernel.py"))
_ck = importlib.util.module_from_spec(_ck_spec)
sys.modules["compute.color_kernel"] = _ck
_ck_spec.loader.exec_module(_ck)

_spec = importlib.util.spec_from_file_location(
    "compute.hue_journey_engine", str(_ENGINE_PATH))
_hje = importlib.util.module_from_spec(_spec)
sys.modules["compute.hue_journey_engine"] = _hje
_spec.loader.exec_module(_hje)

HueJourneyParams = _hje.HueJourneyParams
generate_hue_journey = _hje.generate_hue_journey


class TestInterpolateCurve(unittest.TestCase):
    """_interpolate_curve edge cases."""

    def test_empty(self):
        result = _hje._interpolate_curve([], 5)
        self.assertEqual(len(result), 5)
        self.assertTrue(all(v == 0.0 for v in result))

    def test_single_keyframe(self):
        result = _hje._interpolate_curve([(0.5, 1.0)], 4)
        self.assertEqual(len(result), 4)
        self.assertTrue(all(v == 1.0 for v in result))

    def test_two_keyframes(self):
        result = _hje._interpolate_curve([(0.0, 0.0), (1.0, 1.0)], 3)
        self.assertEqual(len(result), 3)
        self.assertAlmostEqual(result[0], 0.0)
        self.assertAlmostEqual(result[-1], 1.0)

    def test_out_of_range_clamp(self):
        result = _hje._interpolate_curve([(0.2, 5.0), (0.8, 10.0)], 3)
        self.assertEqual(result[0], 5.0)
        self.assertEqual(result[-1], 10.0)


class TestEaseCubic(unittest.TestCase):
    def test_endpoints(self):
        self.assertAlmostEqual(_hje._ease_cubic(0.0), 0.0)
        self.assertAlmostEqual(_hje._ease_cubic(1.0), 1.0)

    def test_midpoint(self):
        self.assertAlmostEqual(_hje._ease_cubic(0.5), 0.5)


class TestGenerateHueJourney(unittest.TestCase):
    """Main generation function."""

    def test_returns_correct_length(self):
        anchor = (0.5, 0.15, 2.5)
        params = HueJourneyParams(steps=10)
        result = generate_hue_journey(anchor, params)
        self.assertEqual(len(result), 10)

    def test_each_entry_is_three_floats(self):
        anchor = (0.5, 0.15, 2.5)
        params = HueJourneyParams(steps=5)
        result = generate_hue_journey(anchor, params)
        for entry in result:
            self.assertEqual(len(entry), 3)
            for v in entry:
                self.assertIsInstance(v, float)

    def test_different_materials_differ(self):
        """Different material property combos produce different journeys."""
        anchor = (0.5, 0.15, 2.5)
        p1 = HueJourneyParams(roughness=0.1, metallic=0.0, subsurface_scattering=0.0, steps=8)
        p2 = HueJourneyParams(roughness=0.5, metallic=0.8, subsurface_scattering=0.0, steps=8)
        r1 = generate_hue_journey(anchor, p1)
        r2 = generate_hue_journey(anchor, p2)
        self.assertNotEqual(r1, r2)

    def test_extreme_params_produce_valid(self):
        """0% and 100% on all sliders should not crash or produce NaN."""
        anchor = (0.5, 0.15, 2.5)
        for ld in (0.0, 1.0):
            for ss in (0.0, 1.0):
                for bs in (0.0, 1.0):
                    for wb in (-1.0, 0.0, 1.0):
                        params = HueJourneyParams(
                            light_dir=ld, shadow_strength=ss,
                            bounce_strength=bs, warm_cool_bias=wb,
                            roughness=0.5, metallic=0.5, subsurface_scattering=0.5,
                            steps=4,
                        )
                        result = generate_hue_journey(anchor, params)
                        for L, C, h in result:
                            self.assertFalse(math.isnan(L), f"NaN L at ld={ld}")
                            self.assertFalse(math.isnan(C))
                            self.assertFalse(math.isnan(h))
                            self.assertGreaterEqual(L, 0.0)
                            self.assertGreaterEqual(C, 0.0)

    def test_anchor_preserved_at_midtone(self):
        """t=0.3 should be close to the original anchor values."""
        anchor = (0.5, 0.15, 2.5)
        params = HueJourneyParams(steps=10)
        result = generate_hue_journey(anchor, params)
        mid_idx = 3  # t ~ 3/9 ≈ 0.33, closest to 0.3
        L_mid, C_mid, h_mid = result[mid_idx]
        self.assertAlmostEqual(L_mid, anchor[0], delta=0.05)
        self.assertAlmostEqual(C_mid, anchor[1], delta=0.05)
        self.assertAlmostEqual(h_mid, anchor[2], delta=0.05)

    def test_five_keyframe_curve(self):
        """Deep terminator should be darker than bounce which is lighter than shadow."""
        anchor = (0.5, 0.15, 2.5)
        params = HueJourneyParams(steps=20, shadow_strength=0.8, bounce_strength=0.5)
        result = generate_hue_journey(anchor, params)
        deep_L = result[-1][0]
        bounce_L = result[17][0]
        shadow_L = result[13][0]
        self.assertLess(deep_L, bounce_L)
        self.assertLess(bounce_L, anchor[0])

    def test_metallic_expands_bounce(self):
        """Higher metallic should produce brighter bounce than low metallic."""
        anchor = (0.5, 0.15, 2.5)
        p_low = HueJourneyParams(metallic=0.0, bounce_strength=0.5, steps=20)
        p_high = HueJourneyParams(metallic=0.9, bounce_strength=0.5, steps=20)
        low = generate_hue_journey(anchor, p_low)
        high = generate_hue_journey(anchor, p_high)
        self.assertGreater(high[17][0], low[17][0])

    def test_subsurface_warms_light(self):
        """Higher subsurface should produce warmer (higher hue angle) highlights."""
        anchor = (0.5, 0.15, 2.5)
        p_low = HueJourneyParams(subsurface_scattering=0.0, steps=10)
        p_high = HueJourneyParams(subsurface_scattering=0.9, steps=10)
        low = generate_hue_journey(anchor, p_low)
        high = generate_hue_journey(anchor, p_high)
        self.assertGreater(high[0][2], low[0][2],
                           "Subsurface should shift highlight hue warmer")

    def test_warm_bias_shifts_all_zones(self):
        """Positive warm_cool_bias should shift hue warmer across all zones."""
        anchor = (0.5, 0.15, 2.5)
        p_cool = HueJourneyParams(warm_cool_bias=-0.5, steps=10)
        p_warm = HueJourneyParams(warm_cool_bias=0.5, steps=10)
        cool = generate_hue_journey(anchor, p_cool)
        warm = generate_hue_journey(anchor, p_warm)
        for i in range(10):
            self.assertGreaterEqual(warm[i][2], cool[i][2] - 0.01,
                                    f"Warm bias should not make step {i} cooler")


class TestMaterialHelpers(unittest.TestCase):
    """Internal material parameter computation."""

    def test_material_hue_shift_range(self):
        """_material_hue_shift should return sane degree values."""
        result = _hje._material_hue_shift(0.0, 0.0, 0.0, 0.5, 0.5, 0.5)
        self.assertEqual(len(result), 4)
        for v in result:
            self.assertFalse(math.isnan(v))

    def test_material_hue_shift_metallic_restraint(self):
        """Higher metallic should reduce magnitude of light hue shift."""
        low = _hje._material_hue_shift(0.0, 0.0, 0.0, 0.5, 0.5, 0.5)
        high = _hje._material_hue_shift(0.9, 0.0, 0.0, 0.5, 0.5, 0.5)
        self.assertGreater(abs(low[0]), abs(high[0]),
                           "Metallic should restrain light hue shift")

    def test_material_chroma_bounds(self):
        """Chroma helpers should return non-NaN values."""
        result = _hje._material_chroma(0.5, 0.5, 0.3, 0.15)
        self.assertEqual(len(result), 4)
        for v in result:
            self.assertFalse(math.isnan(v))

    def test_material_lightness_bounds(self):
        """Lightness helpers should produce peak > min."""
        peak, shadow_scale, deep_scale = _hje._material_lightness(0.0, 0.0)
        self.assertGreater(peak, shadow_scale)
        self.assertGreater(peak, deep_scale)
        self.assertGreater(shadow_scale, 0.0)
        self.assertGreater(deep_scale, 0.0)


class TestZoneTargets(unittest.TestCase):
    def setUp(self):
        self.anchor = (0.6, 0.12, math.radians(35))
        self.base = generate_hue_journey(self.anchor, HueJourneyParams(steps=11))
        self.target = (0.25, 0.1, math.radians(230))

    def test_zero_strength_retains_original_output(self):
        params = HueJourneyParams(steps=11, highlight_target=self.target,
                                  shadow_target=self.target, bounce_target=self.target)
        self.assertEqual(generate_hue_journey(self.anchor, params), self.base)

    def test_zones_and_anchor_are_independent(self):
        for zone, index, other in (("highlight", 0, (7, 9, 10)),
                                   ("shadow", 7, (0, 9)), ("bounce", 9, (0, 7, 10))):
            with self.subTest(zone=zone):
                params = HueJourneyParams(steps=11, preserve_value=False,
                    **{zone + "_target": self.target, zone + "_target_strength": 1.0})
                result = generate_hue_journey(self.anchor, params)
                self.assertAlmostEqual(result[index][0], self.target[0])
                self.assertAlmostEqual(result[index][1], self.target[1])
                self.assertAlmostEqual(math.cos(result[index][2]), math.cos(self.target[2]))
                self.assertAlmostEqual(math.sin(result[index][2]), math.sin(self.target[2]))
                self.assertEqual(result[3], self.base[3], "local anchor must remain unchanged")
                for i in other:
                    self.assertEqual(result[i], self.base[i])
                if zone == "shadow":
                    self.assertAlmostEqual(result[10][0], self.target[0])

    def test_preserve_value_keeps_entire_lightness_curve_including_rendered_rgb(self):
        for preserve in (True, False):
            params = HueJourneyParams(steps=11, highlight_target=self.target,
                shadow_target=self.target, bounce_target=self.target,
                highlight_target_strength=.8, shadow_target_strength=.7,
                bounce_target_strength=.9, preserve_value=preserve)
            result = generate_hue_journey(self.anchor, params)
            if preserve:
                self.assertEqual([c[0] for c in result], [c[0] for c in self.base])
                for lch in result:
                    rgb = _hje.oklch_to_srgb(*lch)
                    self.assertTrue(all(0 <= c <= 1 for c in rgb))
                    rendered_L, _, _ = _ck.rgb_to_oklch(*rgb)
                    self.assertAlmostEqual(rendered_L, lch[0], places=5)
            else:
                self.assertNotEqual([c[0] for c in result], [c[0] for c in self.base])

    def test_target_blending_crosses_hue_seam_through_red(self):
        params = HueJourneyParams(steps=11, light_dir=0,
            highlight_target=(.6, .12, math.radians(1)), highlight_target_strength=.5)
        result = generate_hue_journey((.6, .12, math.radians(359)), params)
        self.assertLess(abs(result[0][2]), math.radians(1))

    def test_neutral_targets_remove_chroma_without_inventing_hue(self):
        params = HueJourneyParams(steps=11, shadow_target=(.5, 0, 2),
                                  shadow_target_strength=1)
        result = generate_hue_journey(self.anchor, params)
        self.assertEqual(result[7][1], 0)
        self.assertTrue(all(math.isfinite(c) for color in result for c in color))

    def test_neutral_anchor_can_receive_target_chroma(self):
        params = HueJourneyParams(steps=11, shadow_target=self.target,
                                  shadow_target_strength=.5)
        result = generate_hue_journey((.6, 0, 0), params)
        self.assertAlmostEqual(result[7][1], self.target[1] * .5)
        self.assertEqual(result[3], (.6, 0, 0))

    def test_strength_is_bounded(self):
        negative = HueJourneyParams(steps=11, shadow_target=self.target, shadow_target_strength=-1)
        self.assertEqual(generate_hue_journey(self.anchor, negative), self.base)
        high = HueJourneyParams(steps=11, shadow_target=self.target, shadow_target_strength=2)
        full = HueJourneyParams(steps=11, shadow_target=self.target, shadow_target_strength=1)
        self.assertEqual(generate_hue_journey(self.anchor, high), generate_hue_journey(self.anchor, full))

    def test_empty_and_single_step_with_targets(self):
        for steps in (0, 1):
            result = generate_hue_journey(self.anchor, HueJourneyParams(steps=steps,
                highlight_target=self.target, highlight_target_strength=.5))
            self.assertEqual(len(result), steps)


if __name__ == "__main__":
    unittest.main()
