"""Lighting color boundaries and low-end controls (real Qt, synthetic Krita)."""
import unittest
from unittest.mock import patch, PropertyMock

import test_palette_workspace as T
from xhpkg.qt_compat import QtCore, QtGui
from xhpkg.ui import color_manager_picker as _cm_picker
from xhpkg.core.display_color import display_rgba
from xhpkg.compute.ldt_physical import lighting_from_app
from xhpkg.compute.shading_ramp import render_ramp_from_app
from xhpkg.ui.components.parameter_slider import ParameterSlider


class ProfiledColor:
    """Native channels deliberately differ from the rendered QColor.

    Models the contract for RGB float/profile, Lab and CMYK inputs; the fake
    does not pretend to implement actual ICC transforms.
    """
    def __init__(self, color, native=(.44, .64, .80, 1.0)):
        self.display = QtGui.QColor(color)
        self.native = native
        self.canvases = []

    def __iter__(self):
        return iter(self.native)

    def componentsOrdered(self):
        return self.native

    def colorForCanvas(self, canvas):
        self.canvases.append(canvas)
        return QtGui.QColor(self.display)


class LightingColorCapture(unittest.TestCase):
    def setUp(self):
        self.fixture = T.TestPaletteWorkspace()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.app = self.fixture.app
        self.manager = self.fixture.manager

    def test_profiled_light_capture_preserves_chips_snapshots_render_and_save(self):
        m, app = self.manager, self.app
        handlers = (m.slot_set_key_light, m.slot_set_ambient_light, m.slot_set_ground_light)
        buttons = (m.main_light_color_btn, m.ambient_light_color_btn, m.ground_color_btn)
        for native in ((.44, .64, .80, 1), (.2, -.1, .3, 1), (.1, .2, .3, .4, 1)):
            color = ProfiledColor('#8b9ba9', native)
            with patch.object(app, 'intent_color', return_value=color):
                for handler in handlers:
                    handler()
            self.assertEqual([b.color.name() for b in buttons], ['#8b9ba9'] * 3)
            expected = color.display.getRgbF()[:3]
            snapshot = lighting_from_app(app)
            self.assertEqual(snapshot.key_rgb, expected)
            self.assertEqual(snapshot.amb_rgb, expected)
            self.assertEqual(snapshot.ground_rgb, expected)
            # Engine consumes display values and returns canonical RGBA, never
            # writes palette RGB into a copied native model/transfer curve.
            mix = app.current_color_mix
            app.main_light.color = app.ambient_light.color = app.ground_color = (*expected, 1)
            self.assertEqual(app.current_color_mix, mix)
            app.bounce_intensity = .2
            ramp = render_ramp_from_app(app, steps=12)
            app.main_light.color = app.ambient_light.color = app.ground_color = color
            self.assertEqual(render_ramp_from_app(app, steps=12), ramp)
            m._refresh_shading_ramp(force=True)
            self.assertEqual([b.color.name() for b in m.shading_ramp_btns],
                             [QtGui.QColor.fromRgbF(*rgb).name() for rgb in ramp])
            app.save_settings()
            restored = type(app)(None, current_color=(*T.H.ANCHOR, 1))
            self.assertEqual(lighting_from_app(restored).key_rgb, expected)
            self.assertEqual(lighting_from_app(restored).amb_rgb, expected)
            self.assertEqual(lighting_from_app(restored).ground_rgb, expected)

    def test_canvas_chip_ramp_and_wada_foregrounds_capture_same_display_color(self):
        m, app = self.manager, self.app
        selected = [ProfiledColor('#8b9ba9')]
        canvas = object()
        def set_foreground(color):
            selected[0] = color
        def convert(_canvas, color):
            self.assertIs(_canvas, canvas)
            return ProfiledColor(color)
        with patch.object(type(app), 'canvas', new_callable=PropertyMock, return_value=canvas), \
             patch.object(app, 'foregroundColor', side_effect=lambda: selected[0]), \
             patch.object(app, 'try_set_foreground_color', side_effect=set_foreground), \
             patch.object(self.fixture.manager_module, 'q_to_managed_color', side_effect=convert), \
             patch.object(_cm_picker, 'q_to_managed_color', side_effect=convert), \
             patch.object(m, '_recompute_clusters'):
            actions = (
                lambda: None,  # actual canvas foreground path
                lambda: m._set_fg(m.color_btns[1]),
                lambda: m._set_fg(m.shading_ramp_btns[3]),
                lambda: m._on_atlas_color_selected('#bd6b54'),
            )
            for action in actions:
                action()
                expected = selected[0].display.name()
                for handler, button in ((m.slot_set_key_light, m.main_light_color_btn),
                                        (m.slot_set_ambient_light, m.ambient_light_color_btn),
                                        (m.slot_set_ground_light, m.ground_color_btn)):
                    handler()
                    self.assertEqual(button.color.name(), expected)

    def test_slider_units_fine_precision_and_inverse_pointer_mapping(self):
        m, app = self.manager, self.app
        for slider, intensity in (
                (m.key_intensity_slider, lambda: app.main_light.intensity),
                (m.amb_intensity_slider, lambda: app.ambient_light.intensity),
                (m.bounce_intensity_slider, lambda: app.bounce_intensity)):
            for value in (0, .1, .3, 3, 37.5, 100):
                slider.setValue(value)
                self.assertAlmostEqual(intensity(), value / 100)
                self.assertEqual(slider.value_widget.text(), f'{value:.1f}%')
                self.assertAlmostEqual(slider._slider._ratio_to_val(slider._slider._ratio), value)
            slider.setValue(0)
            event = QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, QtCore.Qt.Key.Key_Right,
                                   QtCore.Qt.KeyboardModifier.NoModifier)
            slider._slider.keyPressEvent(event)
            self.assertAlmostEqual(intensity(), .001)
            self.assertEqual(slider.value_widget.text(), '0.1%')
            slider._slider.resize(200, 24)
            x = slider._slider.THUMB_D/2 + .1*(200-slider._slider.THUMB_D)
            slider._slider._snap(x)
            self.assertAlmostEqual(slider.value(), 1.)  # 10% travel = 1% radiance
            self.assertAlmostEqual(intensity(), .01)
            # Pointer changes agree with the displayed 0.1% increment.
            slider._slider._snap(slider._slider.THUMB_D/2 + .123*(200-slider._slider.THUMB_D))
            self.assertAlmostEqual(slider.value(), 1.5)
            self.assertEqual(slider.value_widget.text(), '1.5%')
        # Default controls retain their linear units and whole-percent labels.
        plain = ParameterSlider(min=0, max=100, decimals=0, suffix='%')
        self.addCleanup(plain.close)
        self.assertEqual(plain._slider._ratio_to_val(.1), 10)
        plain.setValue(3)
        self.assertEqual(plain.value_widget.text(), '3%')

    def test_display_boundary_uses_renderer_even_without_canvas(self):
        for native in ((.01,.02,.03,1), (.1,.2,.3,.4,1)):
            color = ProfiledColor('#8b9ba9', native)
            self.assertEqual(display_rgba(color), color.display.getRgbF())
            self.assertEqual(color.canvases, [None])
        self.assertEqual(display_rgba((.1,.2,.3)), (.1,.2,.3,1))
        self.assertEqual(display_rgba(QtGui.QColor('#000000')), (0,0,0,1))
        with self.assertRaises(ValueError):
            display_rgba(QtGui.QColor())


if __name__ == '__main__':
    unittest.main()
