"""Responsive palette layout and HUD ownership with real Qt and a synthetic host."""
import importlib
import os
import sys
import types
import unittest
from unittest.mock import patch

import test_hue_journey_panel as H  # shared offscreen Qt/package bootstrap
from xhpkg.qt_compat import QtWidgets, QtGui, QtCore
from xhpkg.ui.palette_workspace import PaletteWorkspace


class Settings:
    def __init__(self):
        self.values = {}
    def readSetting(self, group, key, default):
        return self.values.get((group, key), default)
    def writeSetting(self, group, key, value):
        self.values[group, key] = value
    def notifier(self):
        return types.SimpleNamespace(setActive=lambda enabled: None)
    def icon(self, name):
        return QtGui.QIcon()
    def activeWindow(self):
        return None


class TestPaletteWorkspace(unittest.TestCase):
    def setUp(self):
        storage = Settings()
        host = types.ModuleType("krita")
        host.Krita = types.SimpleNamespace(instance=lambda: storage)
        host.ManagedColor = lambda *args: types.SimpleNamespace(components=lambda: [0, 0, 0, 1], setComponents=lambda components: None)
        host.Canvas = object
        host.DockWidget = QtWidgets.QDockWidget
        self.host_patch = patch.dict(sys.modules, {"krita": host})
        self.host_patch.start()
        self.addCleanup(self.host_patch.stop)
        self.utils_patch = patch.multiple(H.utils, create=True,
            Light=lambda color, intensity: types.SimpleNamespace(color=color, intensity=intensity),
            q_to_managed_color=lambda canvas, color: color.getRgbF(),
            managed_to_q_color=lambda canvas, color: H.QColor.fromRgbF(*color),
            copy_managed_color=tuple,
            set_managed_color_comps=lambda color, components: tuple(components),
            get_color_idx=lambda color, colors: -1,
            delete_layout=lambda layout: None)
        self.utils_patch.start()
        self.addCleanup(self.utils_patch.stop)
        state = importlib.import_module("xhpkg.core.state")
        sys.modules["xhpkg.core"].ApplicationState = state.ApplicationState
        sys.modules["xhpkg.compute"].ColorEngine = importlib.import_module("xhpkg.compute.color_engine").ColorEngine
        app_module = importlib.import_module("xhpkg.app")
        self.manager_module = importlib.import_module("xhpkg.color_manager")
        sys.modules["xhpkg.ui.components"].HoverIconBtn = self.manager_module.HoverIconBtn
        sys.modules["xhpkg.ui.components"].create_divider = self.manager_module.create_divider
        sys.modules["xhpkg.ui.components"].CollapsibleSection = self.manager_module.CollapsibleSection
        self.dock_module = importlib.import_module("xhpkg.xen_hue")
        self._existing_qt_windows = set(H.APP.topLevelWidgets())
        self.app = app_module.App(None, current_color=(*H.ANCHOR, 1))
        self.manager = self.manager_module.ColorManager(self.app, "layout-test")
        self.window = QtWidgets.QWidget()
        self.window.setStyleSheet("QWidget { background: #1E2326; color: #D3C6AA; }")
        self.toolbar = QtWidgets.QVBoxLayout(self.window)
        self.pair = PaletteWorkspace(self.manager.color_swatches_section, self.manager.hue_journey_section)
        self.toolbar.addWidget(self.pair)
        self.toolbar.addWidget(self.manager.grid_section)
        self.addCleanup(self._destroy_test_widgets)

    def _destroy_test_widgets(self):
        # Destroy event-filter owners while their modules and synthetic Krita
        # boundary still exist. Closing alone leaves C++ widgets alive across
        # patch.dict(sys.modules) rollback and can clear callback globals.
        for widget in H.APP.topLevelWidgets():
            if widget not in self._existing_qt_windows:
                widget.close()
                widget.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        QtCore.QThreadPool.globalInstance().waitForDone(2000)
        H.APP.processEvents()

    def test_journey_ctrl_click_captures_each_foreground_and_persists(self):
        m = self.manager
        panel = m.hue_journey_section
        changes = []
        panel.settingsChanged.connect(lambda: changes.append(True))
        with patch.object(self.app, "foregroundColor") as foreground, patch.object(
                self.manager_module, "managed_to_q_color") as convert, patch.object(
                self.app, "try_set_foreground_color") as set_fg, patch.object(
                H.QColorDialog, "getColor") as dialog:
            for zone, name in zip(panel.targets, ("#edcb87", "#456fa0", "#bc6582")):
                panel.strengths[zone].setValue(65)
                before = [b.color.name() for b in panel.swatches]
                strength = panel.strengths[zone].value()
                convert.return_value = H.QColor(name)
                panel.targets[zone].ctrl_clicked.emit()
                convert.assert_called_with(self.app.canvas, foreground.return_value)
                self.assertEqual(panel.targets[zone].color.name(), name)
                self.assertEqual(panel.strengths[zone].value(), strength)
                self.assertNotEqual([b.color.name() for b in panel.swatches], before)
                self.assertEqual(self.app.hue_journey_settings, panel.settings_json())
            dialog.assert_not_called()
            set_fg.assert_not_called()
        saved = panel.settings_json()
        self.assertEqual(len(changes), 6)
        with patch.object(self.app, "foregroundColor", side_effect=ValueError("no canvas")):
            panel.targets["shadow"].ctrl_clicked.emit()
        self.assertEqual(panel.settings_json(), saved)

    def test_lighting_sliders_coalesce_without_synchronous_cube_work(self):
        m = self.manager
        with patch.object(m, "_emit_lighting_changed") as emit:
            for value in range(10):
                m.slot_exposure_changed(value * .08)
                m.slot_light_temp_changed(4000 + value)
                m.slot_light_tint_changed(value)
                m.slot_atmospheric_changed(value)
            emit.assert_not_called()
            self.assertTrue(m._update_colors_timer.isActive())
            m._update_colors_timer.stop()
            m._last_update_color_row_time = 0
            m._debounce_update_colors_callback()
            self.assertEqual(emit.call_count, 1)
            self.assertAlmostEqual(self.app.exposure_ev, .72)
            self.assertEqual(self.app.light_temp_k, 4009)

    def test_chips_accept_rapid_valid_clicks_and_reject_replayed_gestures(self):
        ColorBtn = self.manager_module.ColorBtn
        chip = ColorBtn(H.QColor("red"), "gesture test")
        chip.resize(100, 28)
        self.addCleanup(chip.close)
        calls = []
        chip.clicked.connect(lambda: calls.append(True))
        class Mouse(QtGui.QMouseEvent):
            def __init__(self, press, stamp, native=True, x=5):
                kind = QtCore.QEvent.Type.MouseButtonPress if press else QtCore.QEvent.Type.MouseButtonRelease
                buttons = QtCore.Qt.MouseButton.LeftButton if press else QtCore.Qt.MouseButton.NoButton
                super().__init__(kind, QtCore.QPointF(x, 5), QtCore.QPointF(x, 5),
                                 QtCore.Qt.MouseButton.LeftButton, buttons, QtCore.Qt.KeyboardModifier.NoModifier)
                self.stamp, self.native = stamp, native
            def spontaneous(self): return self.native
            def timestamp(self): return self.stamp
        def gesture(stamp, native=True):
            chip.mousePressEvent(Mouse(True, stamp, native))
            chip.mouseReleaseEvent(Mouse(False, stamp + 1, native))
        with patch.object(self.manager_module.QApplication, "mouseButtons", return_value=QtCore.Qt.MouseButton.LeftButton):
            self.assertFalse(self.manager._should_defer_render())  # slider/canvas gesture
            chip.mousePressEvent(Mouse(True, 10))
            self.assertTrue(self.manager._should_defer_render())
            chip.mouseReleaseEvent(Mouse(False, 11))
            self.assertFalse(self.manager._should_defer_render())
        gesture(20); gesture(30)
        self.assertEqual(len(calls), 3)
        gesture(30)  # identical native press replay
        gesture(40, native=False)
        chip.mouseReleaseEvent(Mouse(False, 50))  # orphaned release
        self.assertEqual(len(calls), 3)
        chip.mousePressEvent(Mouse(True, 60))
        chip.mouseReleaseEvent(Mouse(False, 61, x=200))
        self.assertEqual(len(calls), 3)

    def test_optional_tools_do_not_compute_until_opened(self):
        m = self.manager
        args = dict(lo_hsluv=(20, .5, .5), sh_hsluv=(20, .5, .2), ill_hsluv=(20, .5, .8),
                    lo_rgb=(.5, .3, .2), sh_rgb=(.1, .1, .1), ill_rgb=(.8, .7, .6))
        with patch.object(self.manager_module, "light_radiance") as light:
            m.update_value_range(**args)
            light.assert_not_called()
        with patch.object(self.manager_module, "value_shift") as value:
            m.update_halftone_grid(**args)
            value.assert_not_called()
        m._update_colors_timer.stop()
        m.value_tools_section.set_expanded(True)
        self.assertTrue(m._update_colors_timer.isActive())
        m._update_colors_timer.stop()
        m.grid_section.set_expanded(True)
        self.assertTrue(m._update_colors_timer.isActive())

    def resize(self, width):
        self.window.resize(width, 750)
        self.window.show()
        for _ in range(3):
            H.APP.processEvents()

    def test_lighting_exposure_and_temperature_ranges_roundtrip_in_settings(self):
        manager, app = self.manager, self.app
        self.assertFalse(hasattr(manager, "physical_ldt_btn"))
        self.assertFalse(manager.lighting_advanced_section.is_expanded())
        manager.exposure_slider.setValue(-2.75)
        self.assertEqual(app.exposure_ev, -2.75)
        manager.light_temp_slider.setValue(1000)
        self.assertEqual(app.light_temp_k, 1000)
        app.save_settings()
        app.exposure_ev = 2.32
        app.light_temp_k = 5500
        app._state.load_settings()
        self.assertEqual(app.exposure_ev, -2.75)
        self.assertEqual(app.light_temp_k, 1000)
        manager.light_temp_slider.setValue(20000)
        self.assertEqual(app.light_temp_k, 20000)
        app.exposure_ev = -99
        self.assertEqual(app.exposure_ev, -6)
        app.exposure_ev = 99
        self.assertEqual(app.exposure_ev, 6)

    def test_haze_indicator_uses_actual_transmission_and_lighting_reset_clears_it(self):
        manager, app = self.manager, self.app
        manager.atmospheric_slider.setValue(100)
        self.assertEqual(app.atmospheric_depth, 1)
        self.assertIn("5% transmitted / 95% airlight", manager.depth_falloff_label.text())
        manager.slot_reset_defaults()
        self.assertEqual(app.atmospheric_depth, 0)
        self.assertEqual(manager.atmospheric_slider.value(), 0)
        self.assertTrue(manager.depth_falloff_container.isHidden())

    def test_resize_preserves_settings_and_keeps_controls_inside(self):
        journey = self.manager.hue_journey_section
        journey.strengths["shadow"].setValue(30)
        saved = journey.settings_json()
        colors = [b.color.name() for b in journey.swatches]
        for width, wide in ((350, False), (900, True), (650, True), (350, False), (900, True)):
            self.resize(width)
            # Window margins reduce the pair's actual available width.
            self.assertEqual(self.pair._wide, wide)
            swatches = self.manager.color_swatches_section
            if wide:
                self.assertGreater(journey.x(), swatches.x() + swatches.width())
            else:
                self.assertGreater(journey.y(), swatches.y() + swatches.height())
            self.assertEqual(journey.settings_json(), saved)
            self.assertEqual([b.color.name() for b in journey.swatches], colors)
            for control in list(journey.targets.values()) + list(journey.strengths.values()) + journey.swatches:
                point = control.mapTo(journey, QtCore.QPoint(0, 0))
                self.assertGreaterEqual(point.x(), 0)
                self.assertLessEqual(point.x() + control.width(), journey.width())
            self.assertLess(journey.height(), 220)

    def test_mode_selection_refreshes_ramp_and_auto_is_visible(self):
        manager = self.manager
        calls = []
        with patch.object(manager, "_refresh_shading_ramp", side_effect=lambda **kw: calls.append(kw)):
            for mode, button in zip(manager._grid_mode_values, manager._grid_mode_btns):
                button.click()
                self.assertEqual(self.app.hue_shift_grid_mode, mode)
                self.assertEqual([b.isChecked() for b in manager._grid_mode_btns],
                                 [v == mode for v in manager._grid_mode_values])
                self.assertEqual(calls[-1], {"force": True})
        self.assertFalse(manager.grid_section.is_expanded())
        self.assertEqual(manager.grid_section._title, "COLOR VARIATIONS")
        self.assertIs(manager.hueshift_amt_slider.parent(), manager.color_swatches_section.content_area)
        self.assertIs(manager.hue_journey_section.parent(), self.pair)

    def test_value_tools_replace_physical_row_and_keep_ladder_modes(self):
        manager = self.manager
        self.assertFalse(hasattr(manager, "phys_range_btns"))
        self.assertFalse(hasattr(manager, "_update_physical_range"))
        self.assertFalse(manager.value_tools_section.is_expanded())
        self.assertEqual(manager._vr_off_btn.text(), "Lighting")
        self.assertEqual(manager._vr_auto_btn.text(), "Stylized")
        self.assertTrue(manager.value_tools_section.isAncestorOf(manager.vrange_btns[0]))
        self.assertTrue(manager.value_tools_section.isAncestorOf(manager.value_scale_btns[0]))
        manager.value_tools_section.set_expanded(True)
        self.resize(350)
        for mode, button in (("auto", manager._vr_auto_btn), ("off", manager._vr_off_btn)):
            button.click()
            self.assertEqual(self.app.value_range_mode, mode)
            self.assertEqual(manager._vr_auto_btn.isChecked(), mode == "auto")
            self.assertTrue(manager._force_next_color_update)
        manager.slot_reset_swatches_defaults()
        self.assertFalse(manager.value_tools_section.is_expanded())
        self.assertEqual(self.app.value_range_mode, "off")
        self.assertIs(manager.vrange_btns[0].parent(), manager.value_tools_section.content_area)

    def test_rim_capture_and_boost_refresh_all_applicable_previews(self):
        manager, app = self.manager, self.app
        from xhpkg.compute.color_engine import ColorEngine
        from xhpkg.ldt_cube_widget import LdtCubeWidget
        from xhpkg.compute.ldt_physical import ramp_rgb, lighting_from_app
        from xhpkg.compute.shading_ramp import render_ramp_from_app
        cube = LdtCubeWidget()
        cube.physical_mode = True
        self.addCleanup(cube.close)
        def render():
            manager._last_update_color_row_time = 0
            manager.update_color_row(force=True)
        def outputs():
            return [b.color.name() for b in manager.color_btns], [b.color.name() for b in manager.shading_ramp_btns]
        # Bypass native ManagedColor construction only; keep actual lighting math.
        app._state.clear_color_mix_cache()
        with patch.object(ColorEngine, "_color_like", lambda self, managed, rgba: tuple(rgba)):
            app.ground_color = (0, 0, 0, 1)
            app.bounce_intensity = 0
            render()
            off = outputs()
            self.assertFalse(manager._ramp_rim_btn.isEnabled())
            app.intent_color = lambda: (.05, .25, 1, 1)
            manager.ground_color_btn.ctrl_clicked.emit()
            render()
            self.assertEqual(outputs(), off, "color alone must not enable a 0% source")
            manager.slot_bounce_intensity_changed(70)
            render()
            normal = outputs()
            self.assertEqual(normal[0][:3], off[0][:3])
            self.assertNotEqual(normal[0][3], off[0][3])
            self.assertEqual(normal[1][:9], off[1][:9])
            self.assertNotEqual(normal[1][-1], off[1][-1])
            self.assertTrue(manager._ramp_rim_btn.isEnabled())
            cube.set_physical(tuple(app.active_local_srgb[:3]), manager.current_lighting())
            before = cube._cube_img.copy()
            manager.lightingChanged.connect(lambda _: cube.set_physical(tuple(app.active_local_srgb[:3]), manager.current_lighting()))
            manager._ramp_rim_btn.click()
            self.assertEqual(app.rim_boost, .6)
            self.assertTrue(manager._force_next_color_update)
            render()
            boosted = outputs()
            self.assertEqual(boosted[0][:3], normal[0][:3])
            self.assertNotEqual(boosted[0][3], normal[0][3])
            self.assertNotEqual(boosted[1][-1], normal[1][-1])
            self.assertNotEqual(cube._cube_img, before)
            self.assertEqual(manager.current_lighting().rim, lighting_from_app(app).rim)
            expected = render_ramp_from_app(app, steps=12)
            self.assertEqual([H.QColor.fromRgbF(*rgb).name() for rgb in expected], boosted[1])
            self.assertEqual(expected[-1], ramp_rgb(tuple(app.active_local_srgb[:3]), 1, manager.current_lighting()))
            manager._ramp_rim_btn.click()
            render()
            self.assertEqual(outputs(), normal)
            app.intent_color = lambda: (1, .05, .05, 1)
            manager.ground_color_btn.ctrl_clicked.emit()
            render()
            self.assertNotEqual(outputs()[0][3], normal[0][3])
            self.assertNotEqual(outputs()[1][-1], normal[1][-1])
            for color, intensity in (((0, 0, 0, 1), .7), ((.1, .3, 1, 1), 0)):
                app.ground_color, app.bounce_intensity = color, intensity
                render()
                self.assertFalse(manager._ramp_rim_btn.isEnabled())
                self.assertEqual(outputs(), off)

    def test_lower_palettes_stay_sticky_while_upper_controls_scroll(self):
        dock = self.dock_module.ZenDocker.__new__(self.dock_module.ZenDocker)
        QtWidgets.QDockWidget.__init__(dock)
        dock.app = self.app
        dock.widget = QtWidgets.QWidget()
        dock._compact_width, dock._expanded_width = 350, 650
        dock._resize_anim = None
        dock._right_expanded = True
        self.addCleanup(dock.close)
        with patch.object(self.dock_module, "ColorManager", return_value=self.manager):
            dock.setup_ui()
        self.assertTrue(dock.cube_widget.physical_mode)
        self.assertEqual(dock.cube_widget._lighting, self.manager.current_lighting())
        classic = dock.cube_widget._classic_btn
        self.assertFalse(classic.isChecked())
        classic.click()
        self.assertFalse(dock.cube_widget.physical_mode)
        self.app.exposure_ev = -2
        self.manager._emit_lighting_changed()
        dock.cube_widget._ldt_btn.click()
        self.assertTrue(dock.cube_widget.physical_mode)
        self.assertEqual(dock.cube_widget._lighting, self.manager.current_lighting())
        self.assertEqual(dock.cube_widget._lighting.exposure_ev, -2)
        dock.color_manager.right_container.hide()
        dock.show()
        scroll = dock.scroll_area
        sticky = [self.manager.local_palette_section, dock.palette_workspace,
                  self.manager.hue_journey_section, self.manager.grid_section]
        for width in (650, 350):
            dock.resize(width, 1050)
            for _ in range(6):
                H.APP.processEvents()
            self.assertTrue(scroll.isAncestorOf(self.manager._split_left))
            for section in sticky:
                self.assertFalse(scroll.isAncestorOf(section))
                self.assertTrue(dock.widget.isAncestorOf(section))
            bar = scroll.verticalScrollBar()
            self.assertGreater(bar.maximum(), 0)
            bar.setValue(0)
            H.APP.processEvents()
            before = [section.mapTo(dock.widget, QtCore.QPoint()) for section in sticky]
            upper_before = self.manager._split_left.mapTo(dock.widget, QtCore.QPoint())
            bar.setValue(bar.maximum())
            H.APP.processEvents()
            self.assertNotEqual(self.manager._split_left.mapTo(dock.widget, QtCore.QPoint()),
                                upper_before)
            self.assertEqual([section.mapTo(dock.widget, QtCore.QPoint()) for section in sticky],
                             before)
            self.assertGreaterEqual(before[0].y(), scroll.y() + scroll.height())
        if dock._scroll_router is not None:
            H.APP.removeEventFilter(dock._scroll_router)

    def test_hud_repeated_open_close_restores_order_and_collapsed_state(self):
        self.resize(900)
        harness = types.SimpleNamespace(color_manager=self.manager, palette_workspace=self.pair,
            _toolbar_layout=self.toolbar, _hud_widget=None,
            _schedule_hud_hide=lambda: None, _cancel_hud_hide=lambda: None)
        journey = self.manager.hue_journey_section
        journey.set_expanded(False)
        saved = journey.settings_json()
        for _ in range(3):
            self.dock_module.ZenDocker._show_hud(harness)
            H.APP.processEvents()
            self.assertIs(self.pair.parent(), harness._hud_widget)
            self.assertTrue(self.manager.grid_section.is_expanded())
            self.dock_module.ZenDocker._hide_hud(harness)
            H.APP.processEvents()
            self.assertIs(self.pair.parent(), self.window)
            self.assertEqual(self.toolbar.indexOf(self.pair), 0)
            self.assertEqual(self.toolbar.indexOf(self.manager.grid_section), 1)
            self.assertFalse(self.manager.grid_section.is_expanded())
            self.assertFalse(journey.is_expanded())
            self.assertEqual(journey.settings_json(), saved)
            self.assertIs(journey.parent(), self.pair)


if __name__ == "__main__":
    _res = unittest.main(exit=False)
    import os as _os
    _os._exit(0 if _res.result.wasSuccessful() else 1)
