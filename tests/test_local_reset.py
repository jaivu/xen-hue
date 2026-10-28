"""LOCAL PALETTE reset must clear the slots and refresh every dependent view.

The section's reset button called a method that never existed
(_refresh_local_chips), so it raised AttributeError after clearing the slots
and left the chips, bindings and swatches showing stale state. It now runs the
same sequence as slot_clear_all_locals minus the confirmation.
"""
import importlib
import sys
import types
import unittest
from unittest.mock import patch

import test_hue_journey_panel as H  # shared offscreen Qt/package bootstrap
import test_ao_slider as A  # Settings + Qt class imports, same host bootstrap

from xhpkg.core.models import LocalColorSlot, MaterialProfile


class TestLocalPaletteReset(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        storage = A.Settings()
        cls.storage = storage
        host = types.ModuleType("krita")
        host.Krita = types.SimpleNamespace(instance=lambda: storage)
        host.ManagedColor = lambda *args: types.SimpleNamespace(
            components=lambda: [0, 0, 0, 1], setComponents=lambda components: None)
        host.Canvas = object
        host.DockWidget = A.QDockWidget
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
        cls.manager = manager_module.ColorManager(cls.app, "local-reset-test")

    @classmethod
    def tearDownClass(cls):
        for widget in H.APP.topLevelWidgets():
            widget.close()
            widget.deleteLater()
        A.QCoreApplication.sendPostedEvents(None, A.QEvent.Type.DeferredDelete)
        A.QThreadPool.globalInstance().waitForDone(2000)
        H.APP.processEvents()
        cls.utils_patch.stop()
        cls.host_patch.stop()

    def setUp(self):
        self.manager._update_colors_timer.stop()
        self.manager._save_settings_timer.stop()
        self.manager.color_lock = False
        self.manager._force_next_color_update = False
        self.manager._last_update_color_row_time = 0.0
        self.app.clear_all_local_colors()
        self.storage.values.clear()
        self.manager._rebuild_locals_row()
        H.APP.processEvents()

    def seed(self, count=3):
        colours = [(0.61, 0.27, 0.30, 1), (0.20, 0.50, 0.30, 1), (0.80, 0.70, 0.20, 1)]
        for index, rgba in enumerate(colours[:count]):
            self.app.local_colors.append(
                LocalColorSlot(color=None, raw_rgba=rgba, name=f"slot{index}"))
        self.app.local_colors[0].material = MaterialProfile(roughness=0.4, ao_factor=0.4)
        self.app.set_active_local(0)
        self.manager._rebuild_locals_row()
        H.APP.processEvents()

    def chips(self):
        found = []
        layout = self.manager.locals_chips_main_layout
        for row in range(layout.count()):
            item = layout.itemAt(row)
            row_layout = item.layout() if item is not None else None
            if row_layout is None:
                continue
            for column in range(row_layout.count()):
                widget = row_layout.itemAt(column).widget()
                if widget is not None and hasattr(widget, "color"):
                    found.append(widget.color.name())
        return found

    def profiles(self):
        return self.app._state._ApplicationState__slot_profiles

    def test_reset_clears_slots_profiles_bindings_and_chips(self):
        self.seed(3)
        self.assertEqual(len(self.chips()), 3)
        self.assertTrue(self.app.get_active_local_binding() is not None)

        with patch.object(self.manager, "_show_status") as status:
            self.manager.slot_reset_locals_defaults()
        H.APP.processEvents()

        self.assertEqual(self.app.local_colors, [])
        self.assertEqual(self.profiles(), {})
        self.assertEqual(self.app.active_local_idx, -1)
        self.assertIsNone(self.app.get_active_local_binding())
        self.assertEqual(self.chips(), [])
        status.assert_called_once()
        self.assertIn("cleared", status.call_args.args[0])

    def test_reset_persists_the_empty_palette(self):
        self.seed(2)
        self.manager.slot_reset_locals_defaults()
        H.APP.processEvents()
        self.assertEqual(
            self.storage.values.get(("xen_hue_pro", "local_colors_count")), "0")

    def test_reset_leaves_the_swatch_and_ramp_views_usable(self):
        self.seed(2)
        self.manager.slot_reset_locals_defaults()
        H.APP.processEvents()
        self.assertEqual(len(self.manager.shading_ramp_btns), 12)
        self.assertTrue(all(btn.color.isValid() for btn in self.manager.shading_ramp_btns))
        self.assertTrue(all(btn.color.isValid() for btn in self.manager.color_btns))

    def test_reset_on_an_empty_palette_is_safe(self):
        self.manager.slot_reset_locals_defaults()
        self.manager.slot_reset_locals_defaults()
        H.APP.processEvents()
        self.assertEqual(self.app.local_colors, [])
        self.assertEqual(self.chips(), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
