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
        self.dock_module = importlib.import_module("xhpkg.xen_hue")
        self.app = app_module.App(None, current_color=(*H.ANCHOR, 1))
        self.manager = self.manager_module.ColorManager(self.app, "layout-test")
        self.window = QtWidgets.QWidget()
        self.window.setStyleSheet("QWidget { background: #1E2326; color: #D3C6AA; }")
        self.toolbar = QtWidgets.QVBoxLayout(self.window)
        self.pair = PaletteWorkspace(self.manager.color_swatches_section, self.manager.hue_journey_section)
        self.toolbar.addWidget(self.pair)
        self.toolbar.addWidget(self.manager.grid_section)
        self.addCleanup(self.window.close)
        self.addCleanup(self.manager.close)

    def resize(self, width):
        self.window.resize(width, 750)
        self.window.show()
        for _ in range(3):
            H.APP.processEvents()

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
    unittest.main()
