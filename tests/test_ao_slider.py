"""AO and Hue Shift sliders must not rebuild the ramp once per mouse move.

The continuous handlers used to call _refresh_shading_ramp(force=True) on every
valueChanged, which also re-rendered the LDT cube preview on the GUI thread
(~7 ms per event, ~25 ms with Equal L). The coalesced update_color_row() already
refreshes the ramp, so the handlers only schedule that path.
"""
import importlib
import sys
import time
import types
import unittest
from unittest.mock import patch

import test_hue_journey_panel as H  # shared offscreen Qt/package bootstrap

try:
    from PyQt6.QtCore import QCoreApplication, QEvent, QThreadPool
    from PyQt6.QtGui import QIcon
    from PyQt6.QtWidgets import QDockWidget
except ImportError:
    from PyQt5.QtCore import QCoreApplication, QEvent, QThreadPool
    from PyQt5.QtGui import QIcon
    from PyQt5.QtWidgets import QDockWidget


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
        return QIcon()

    def activeWindow(self):
        return None


class TestSliderRampCadence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        storage = Settings()
        host = types.ModuleType("krita")
        host.Krita = types.SimpleNamespace(instance=lambda: storage)
        host.ManagedColor = lambda *args: types.SimpleNamespace(
            components=lambda: [0, 0, 0, 1], setComponents=lambda components: None)
        host.Canvas = object
        host.DockWidget = QDockWidget
        cls.host_patch = patch.dict(sys.modules, {"krita": host})
        cls.host_patch.start()

        cls.utils_patch = patch.multiple(
            H.utils, create=True,
            Light=lambda color, intensity: types.SimpleNamespace(color=color, intensity=intensity),
            q_to_managed_color=lambda canvas, color: color.getRgbF(),
            managed_to_q_color=lambda canvas, color: H.QColor.fromRgbF(*color),
            copy_managed_color=tuple,
            set_managed_color_comps=lambda color, components: tuple(components),
            get_color_idx=lambda color, colors: -1,
            delete_layout=lambda layout: None,
        )
        cls.utils_patch.start()

        state = importlib.import_module("xhpkg.core.state")
        sys.modules["xhpkg.core"].ApplicationState = state.ApplicationState
        sys.modules["xhpkg.compute"].ColorEngine = importlib.import_module(
            "xhpkg.compute.color_engine").ColorEngine
        app_module = importlib.import_module("xhpkg.app")
        manager_module = importlib.import_module("xhpkg.color_manager")
        sys.modules["xhpkg.ui.components"].HoverIconBtn = manager_module.HoverIconBtn
        sys.modules["xhpkg.ui.components"].create_divider = manager_module.create_divider

        cls.app = app_module.App(None, current_color=(*H.ANCHOR, 1))
        cls.manager = manager_module.ColorManager(cls.app, "ao-cadence-test")

    @classmethod
    def tearDownClass(cls):
        for widget in H.APP.topLevelWidgets():
            widget.close()
            widget.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        QThreadPool.globalInstance().waitForDone(2000)
        H.APP.processEvents()
        cls.utils_patch.stop()
        cls.host_patch.stop()

    def setUp(self):
        self.manager._update_colors_timer.stop()
        self.manager._save_settings_timer.stop()
        self.manager.color_lock = False
        self.manager._force_next_color_update = False
        self.manager._last_update_color_row_time = 0.0
        self.calls = []
        self.real_refresh = self.manager._refresh_shading_ramp

        def counting_refresh(force=False):
            self.calls.append(bool(force))
            return self.real_refresh(force=force)

        self.manager._refresh_shading_ramp = counting_refresh

    def tearDown(self):
        self.manager._refresh_shading_ramp = self.real_refresh
        self.manager._update_colors_timer.stop()
        self.manager._save_settings_timer.stop()
        H.APP.processEvents()

    def fire_coalescer(self):
        """Run what the 33 ms single-shot timer runs, past the 16 ms throttle."""
        time.sleep(0.03)
        self.manager._update_colors_timer.stop()
        self.manager._debounce_update_colors_callback()

    def ramp_hexes(self):
        return [btn.color.name() for btn in self.manager.shading_ramp_btns]

    def test_ao_handler_does_not_refresh_the_ramp_synchronously(self):
        self.manager.slot_ao_changed(35)
        self.assertEqual(self.calls, [], "AO drag must not rebuild the ramp per event")
        self.assertAlmostEqual(self.app.ao_factor, 0.35)

    def test_ao_coalescer_refreshes_the_ramp_for_locked_swatches(self):
        self.manager.color_lock = True
        self.manager.slot_ao_changed(35)
        self.fire_coalescer()
        self.assertEqual(self.calls, [True], "locked explicit edits still refresh, forced")
        self.manager.color_lock = False

    def test_ao_coalesced_ramp_matches_a_forced_refresh(self):
        self.manager.slot_ao_changed(35)
        self.fire_coalescer()
        coalesced = self.ramp_hexes()
        self.assertEqual(len(coalesced), 12)
        self.real_refresh(force=True)
        self.assertEqual(coalesced, self.ramp_hexes())

    def test_hue_shift_handlers_do_not_refresh_the_ramp_synchronously(self):
        self.manager.slot_hueshift_amt_changed(70)
        self.manager.slot_hueshift_warm_changed(-40)
        self.assertEqual(self.calls, [])
        self.assertAlmostEqual(self.app.hue_shift_amount, 0.70)
        self.assertAlmostEqual(self.app.hue_shift_warmth, -0.40)

    def test_hue_shift_coalescer_refreshes_the_ramp(self):
        self.manager.slot_hueshift_amt_changed(70)
        self.fire_coalescer()
        self.assertEqual(self.calls, [True])

        self.calls.clear()
        self.manager.slot_hueshift_warm_changed(-40)
        self.fire_coalescer()
        self.assertEqual(self.calls, [True])


if __name__ == "__main__":
    unittest.main(verbosity=2)
