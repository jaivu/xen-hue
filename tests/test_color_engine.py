#!/usr/bin/env python3
# Copyright (c) 2023 Jaivu Gee
#
# Tests for the color engine.

import sys
# Add the parent directory of xen_hue to the path
sys.path.insert(0, '/home/Jaivu/.local/share/krita/pykrita')

from unittest.mock import MagicMock

# Mock krita module BEFORE importing xen_hue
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
        # The Light.color property setter expects a ManagedColor, but we're outside Krita
        # Set the internal __color attribute directly with a tuple
        self.state._ApplicationState__main_light._Light__color = (1.0, 0.953, 0.881, 1.0)  # Daylight
        self.state._ApplicationState__main_light.intensity = 0.8  # 80%
        self.state._ApplicationState__ambient_light._Light__color = (0.149, 0.471, 1.0, 1.0)  # Blue-ish
        self.state._ApplicationState__ambient_light.intensity = 0.3  # 30%
        self.state._ApplicationState__ground_color = (1.0, 0.92, 0.82, 1.0)  # Peach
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

        # Create a mock ManagedColor for the current_color so add_local_color works
        mock_mc = MagicMock()
        mock_mc.colorModel.return_value = "RGBA"
        mock_mc.colorDepth.return_value = "U8"
        mock_mc.colorProfile.return_value = None
        mock_mc.componentsOrdered.return_value = [0.0, 0.0, 0.0, 1.0]
        mock_mc.setComponents = MagicMock()
        self.state._ApplicationState__current_color = mock_mc

        # Add a local color with raw_rgba so active_local_srgb returns it
        # We pass None for color (ManagedColor) since we're outside Krita
        self.state.add_local_color(color=None, raw_rgba=(0.784, 0.627, 0.502, 1.0))  # #C8A080

        # The add_local_color creates a MagicMock for the slot's color (copies current_color).
        # Set it to None so _color_like returns tuples instead of ManagedColor objects.
        self.state._ApplicationState__local_colors[-1].color = None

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

    def test_bounce_zero_is_black(self):
        """Test that when bounce intensity is 0%, bounce color is black (no indirect light)."""
        # Save original bounce intensity
        original_bounce = self.state.bounce_intensity
        try:
            self.state.bounce_intensity = 0.0
            # Recreate the engine with the updated state
            engine = ColorEngine(self.state)
            base, illuminated, shadow, bounce = engine.get_current_color_mix()
            # The bounce color should be black (no indirect illumination)
            for i in range(3):
                self.assertAlmostEqual(bounce[i], 0.0, places=3)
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
        """Test that the shadow color in the shading ramp is a realistic shadow (not gray)."""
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
        # R0 is the deepest shadow (t=0), R1 is the first penumbra step.
        # With a blue ambient light (0.149, 0.471, 1.0), the deepest shadow
        # should have a purple/blue hue, not be a neutral gray.
        # R0 is at index 0 (t=0), R1 at index 1 (t=1/11).
        r0 = ramp[0]
        import colorsys
        h, s, v = colorsys.rgb_to_hsv(r0[0], r0[1], r0[2])
        # Purple/blue hue is around 0.55-0.70 (in [0,1] range)
        # We'll allow a range of 0.5 to 0.75 to be safe.
        self.assertGreaterEqual(h, 0.5)
        self.assertLessEqual(h, 0.75)
        # Also check it has some chroma (not gray)
        self.assertGreater(s, 0.1)
        self.assertLessEqual(h, 0.9)
        # Additionally, we can check that it's not too bright (value < 0.7)
        self.assertLess(v, 0.7)


if __name__ == "__main__":
    unittest.main()