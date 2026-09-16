#!/usr/bin/env python3
# Copyright (c) 2023 Jaivu Gee
#
# Tests for the color engine.

import sys
# Add the parent directory of xen_hue to the path
sys.path.insert(0, '/home/Jaivu/.local/share/krita/pykrita')

from unittest.mock import MagicMock

# Mock krita module before importing xen_hue
sys.modules['krita'] = MagicMock()

from xen_hue.compute.color_engine import ColorEngine
from xen_hue.core.state import ApplicationState
from xen_hue.core.models import MaterialProfile
import unittest


class TestColorEngine(unittest.TestCase):
    def setUp(self):
        # Create a mock state
        self.state = ApplicationState(None, None)
        # Override some defaults for testing
        self.state.main_light.color = (1.0, 0.953, 0.881, 1.0)  # Daylight
        self.state.main_light.intensity = 0.8  # 80%
        self.state.ambient_light.color = (0.149, 0.471, 1.0, 1.0)  # Blue-ish
        self.state.ambient_light.intensity = 0.3  # 30%
        self.state.ground_color = (1.0, 0.92, 0.82, 1.0)  # Peach
        self.state.bounce_intensity = 0.2  # 20%
        self.state.exposure_ev = 2.32
        self.state.ior = 1.50
        self.state.tonemap_mode = "reinhard"
        self.state.surface_roughness = 0.1  # 10%
        self.state.metallic = 1.0  # 100%
        self.state.subsurface_scattering = 0.0
        self.state.ao_factor = 1.0  # 100%
        self.state.hue_shift_amount = 0.0
        self.state.hue_shift_warmth = 0.0
        self.state.highlight_expansion = 1.0
        self.state.shadow_chroma_compression = 1.0
        # self.state.local_colors = []  # Not needed for this test
        self.state.active_local_index = 0
        # Set a local color
        self.state.active_local_srgb = (0.784, 0.627, 0.502, 1.0)  # #C8A080
        self.state.active_local_color = Mock()  # We'll mock the managed color
        self.state.active_local_color.getRgbF.return_value = (
            0.784 * 255,
            0.627 * 255,
            0.502 * 255,
            255,
        )

        # Create the color engine
        self.engine = ColorEngine(self.state)

    def test_bounce_not_white(self):
        """Test that the bounce color is not white under metallic 100%."""
        # Get the current color mix
        base, illuminated, shadow, bounce = self.engine.get_current_color_mix()
        # The bounce color should not be white
        self.assertNotAlmostEqual(bounce[0], 1.0, places=3)
        self.assertNotAlmostEqual(bounce[1], 1.0, places=3)
        self.assertNotAlmostEqual(bounce[2], 1.0, places=3)
        # Additionally, we can check that it is close to the expected color
        # For the given parameters, we expect a warm brown around #D0A070
        # But note: the exact color depends on the implementation of the
        # pigment mode branch and the material model.
        # We'll just check that it's not white and is somewhat warm (red > blue)
        self.assertGreater(bounce[0], bounce[2])  # Red should be greater than blue for a warm color

    def test_bounce_zero_same_as_local(self):
        """Test that when bounce intensity is 0%, bounce color approximates local color."""
        # Save original bounce intensity
        original_bounce = self.state.bounce_intensity
        try:
            self.state.bounce_intensity = 0.0
            # Recreate the engine with the updated state
            engine = ColorEngine(self.state)
            base, illuminated, shadow, bounce = engine.get_current_color_mix()
            # The bounce color should be close to the base color (local)
            # We'll allow a small tolerance due to other factors (like tonemap)
            for i in range(3):
                self.assertAlmostEqual(bounce[i], base[i], places=2)
        finally:
            self.state.bounce_intensity = original_bounce

    def test_r1_not_black(self):
        """Test that the R1 color in the shading ramp is not black."""
        from xen_hue.compute.shading_ramp import build_render_ramp
        # Use the same state as above
        ramp = build_render_ramp(
            anchor_rgb=self.state.active_local_srgb[:3],
            key_rgb=self.state.main_light.color[:3],
            key_i=self.state.main_light.intensity,
            amb_rgb=self.state.ambient_light.color[:3],
            amb_i=self.state.ambient_light.intensity,
            ground_rgb=self.state.ground_color[:3],
            bounce_intensity=self.state.bounce_intensity,
            exposure_ev=self.state.exposure_ev,
            ior=self.state.ior,
            tonemap_mode=self.state.tonemap_mode,
            roughness=self.state.surface_roughness,
            metallic=self.state.metallic,
            subsurface=self.state.subsurface_scattering,
            ao_factor=self.state.ao_factor,
            steps=12,
        )
        # R1 is the first color in the ramp (t=0)
        r1 = ramp[0]
        # It should not be black
        self.assertNotAlmostEqual(r1[0], 0.0, places=3)
        self.assertNotAlmostEqual(r1[1], 0.0, places=3)
        self.assertNotAlmostEqual(r1[2], 0.0, places=3)
        # Additionally, we can check that it is in the expected range for a dark purple
        # For the user's example, we expect something like #3A2A4A
        # But we'll just check that it's dark (low value) and not black
        self.assertLess(r1[0], 0.3)
        self.assertLess(r1[1], 0.3)
        self.assertLess(r1[2], 0.3)

    def test_r5_realistic_shadow(self):
        """Test that the R5 color in the shading ramp is a realistic shadow (not gray)."""
        from xen_hue.compute.shading_ramp import build_render_ramp
        ramp = build_render_ramp(
            anchor_rgb=self.state.active_local_srgb[:3],
            key_rgb=self.state.main_light.color[:3],
            key_i=self.state.main_light.intensity,
            amb_rgb=self.state.ambient_light.color[:3],
            amb_i=self.state.ambient_light.intensity,
            ground_rgb=self.state.ground_color[:3],
            bounce_intensity=self.state.bounce_intensity,
            exposure_ev=self.state.exposure_ev,
            ior=self.state.ior,
            tonemap_mode=self.state.tonemap_mode,
            roughness=self.state.surface_roughness,
            metallic=self.state.metallic,
            subsurface=self.state.subsurface_scattering,
            ao_factor=self.state.ao_factor,
            steps=12,
        )
        # R5 is the fifth color in the ramp (index 4)
        r5 = ramp[4]
        # We expect it to be a purple-gray, not a neutral gray.
        # One way to check is to see if the red and blue are closer than red and green,
        # or if the hue is in the purple range.
        # We'll convert to HSV and check the hue.
        import colorsys
        h, s, v = colorsys.rgb_to_hsv(r5[0], r5[1], r5[2])
        # Purple hue is around 0.75-0.85 (in [0,1] range)
        # We'll allow a range of 0.6 to 0.9 to be safe.
        self.assertGreaterEqual(h, 0.6)
        self.assertLessEqual(h, 0.9)
        # Additionally, we can check that it's not too bright (value < 0.7)
        self.assertLess(v, 0.7)


if __name__ == "__main__":
    unittest.main()