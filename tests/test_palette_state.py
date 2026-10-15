"""Palette persistence/selection and native-color regressions, synthetic Krita."""
import importlib
import importlib.util
import json
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch, PropertyMock

import test_palette_workspace as T
from xhpkg.qt_compat import QtGui, QtCore


class PaletteStateRegressions(unittest.TestCase):
    def setUp(self):
        self.fixture = T.TestPaletteWorkspace()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.app = self.fixture.app
        self.state = self.app._state
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

    def palette_file(self, colors):
        p = Path(self.temp.name) / 'palette.zpk'
        p.write_text(json.dumps({'type': 'xen_hue_local_colors', 'locals': [
            {'color': dict(zip(('r','g','b','a'), rgba))} for rgba in colors]}))
        return str(p)

    def test_settings_replace_uses_real_state_and_survives_restart(self):
        self.state.add_local_color((.1,.2,.3,1), raw_rgba=(.1,.2,.3,1))
        path = self.palette_file([(.8,.4,.2,1)])
        module = importlib.import_module('xhpkg.ui.settings.app_settings')
        harness = types.SimpleNamespace(app=self.app, main_dialog=None)
        with patch.object(module.QFileDialog, 'getOpenFileName', return_value=(path, '')), \
             patch.object(module.QMessageBox, 'question', return_value=module.QMessageBox.StandardButton.No), \
             patch.object(module.QMessageBox, 'information'), patch.object(module.QMessageBox, 'critical') as error:
            module.AppSettingsUI.import_local_colors(harness)
            error.assert_not_called()
        self.assertEqual([s._raw_rgba for s in self.app.local_colors], [(.8,.4,.2,1)])
        self.assertFalse(hasattr(self.app, '_App__local_colors'))
        restored = type(self.app)(None, current_color=(0,0,0,1))
        self.assertEqual([s._raw_rgba for s in restored.local_colors], [(.8,.4,.2,1)])

    def test_import_capacity_and_nonfinite_inputs_do_not_mutate_existing_palette(self):
        original=(.1,.2,.3,1)
        self.state.add_local_color(original, raw_rgba=original)
        success, count, _ = self.app.import_local_colors(self.palette_file([(.5,.5,.5,1)]*24))
        self.assertFalse(success)
        self.assertEqual(count, 0)
        self.assertEqual([s._raw_rgba for s in self.app.local_colors], [original])
        for value in (float('nan'), float('inf'), -1, 2):
            path=self.palette_file([(value,.3,.4,1)])
            success,count,_=self.app.import_local_colors(path)
            self.assertFalse(success)
            self.assertEqual(count, 0)
            self.assertEqual([s._raw_rgba for s in self.app.local_colors], [original])

    def test_failed_replace_is_atomic_and_valid_append_persists(self):
        original=(.1,.2,.3,1)
        self.state.add_local_color(original, raw_rgba=original)
        invalid=self.palette_file([(float('nan'),.4,.5,1)])
        success,_,_=self.app.import_local_colors(invalid, replace=True)
        self.assertFalse(success)
        self.assertEqual([s._raw_rgba for s in self.app.local_colors], [original])
        wanted=(.6,.4,.2,1)
        success,count,_=self.app.import_local_colors(self.palette_file([wanted]))
        self.assertTrue(success)
        self.assertEqual(count,1)
        restored=type(self.app)(None,current_color=(0,0,0,1))
        self.assertEqual([s._raw_rgba for s in restored.local_colors], [original,wanted])

    def test_invalid_import_rows_and_top_level_do_not_change_existing_data(self):
        original=(.1,.2,.3,1)
        self.state.add_local_color(original,raw_rgba=original)
        for value in (float('nan'),float('inf'),-1,2):
            success,count,_=self.app.import_local_colors(self.palette_file([(value,.3,.4,1)]))
            self.assertFalse(success)
            self.assertEqual(count,0)
            self.assertEqual([s._raw_rgba for s in self.app.local_colors],[original])
        path=Path(self.palette_file([]));path.write_text('[]')
        self.assertFalse(self.app.import_local_colors(str(path),replace=True)[0])
        self.assertEqual([s._raw_rgba for s in self.app.local_colors],[original])

    def test_pin_remove_clear_and_selection_survive_restart(self):
        m=self.fixture.manager
        for color in ((.2,.3,.4,1),(.6,.4,.2,1)):
            with patch.object(self.app,'intent_color',return_value=color):
                m.slot_add_local_color()
        restored=type(self.app)(None,current_color=(0,0,0,1))
        self.assertEqual(len(restored.local_colors),2)
        self.app.set_active_local(0)
        restored=type(self.app)(None,current_color=(0,0,0,1))
        self.assertEqual(restored.active_local_idx,0)
        m.slot_remove_local_color(1)
        restored=type(self.app)(None,current_color=(0,0,0,1))
        self.assertEqual([s._raw_rgba for s in restored.local_colors],[(.2,.3,.4,1)])
        self.app.clear_all_local_colors()
        restored=type(self.app)(None,current_color=(0,0,0,1))
        self.assertEqual(restored.local_colors,[])
        self.assertEqual(restored.active_local_idx,-1)

    def test_delete_other_local_preserves_active_identity(self):
        for i in range(4):
            rgba=(i/4,.2,.3,1)
            self.state.add_local_color(rgba,raw_rgba=rgba)
        self.state.set_active_local(2)
        selected=self.state.active_local_srgb
        self.state.remove_local_color(0)
        self.assertEqual(self.state.active_local_idx,1)
        self.assertEqual(self.state.active_local_srgb,selected)
        self.state.clear_active_local()
        self.state.remove_local_color(0)
        self.assertEqual(self.state.active_local_idx,-1)

    def test_state_add_enforces_maximum_and_delete_preserves_active_identity(self):
        for i in range(24):
            rgba=(i/24,.2,.3,1)
            self.state.add_local_color(rgba,raw_rgba=rgba)
        with self.assertRaises(ValueError):
            self.state.add_local_color((.5,.5,.5,1),raw_rgba=(.5,.5,.5,1))
        self.assertEqual(len(self.state.local_colors),24)
        self.state.set_active_local(12)
        selected=self.state.active_local_srgb
        self.state.remove_local_color(3)
        self.assertEqual(self.state.active_local_idx,11)
        self.assertEqual(self.state.active_local_srgb,selected)
        self.state.clear_active_local()
        self.state.remove_local_color(0)
        self.assertEqual(self.state.active_local_idx,-1)

    def test_delete_selected_local_applies_neighbor_material_binding(self):
        from xhpkg.core.models import MaterialProfile
        for red in (.2,.4,.6):
            self.state.add_local_color((red,.2,.3,1),raw_rgba=(red,.2,.3,1))
        self.state.local_colors[2].material=MaterialProfile(metallic=.8,roughness=.2)
        self.state.set_active_local(1)
        self.state.remove_local_color(1)
        self.assertEqual(self.state.active_local_idx,1)
        self.assertAlmostEqual(self.state.metallic,.8)
        self.assertAlmostEqual(self.state.surface_roughness,.2)

    def test_unpinned_initial_color_uses_display_conversion(self):
        class Color:
            def __iter__(self): return iter((.12,.34,.56,1))
            def colorForCanvas(self, canvas): return QtGui.QColor('#8b9ba9')
        self.state.set_current_color(Color())
        self.state.set_picked_srgb(None)
        self.assertEqual(self.state.active_local_srgb,QtGui.QColor('#8b9ba9').getRgbF())

    def test_qcolor_foreground_keeps_managed_intent_during_readback_lag(self):
        writes=[]
        canvas=types.SimpleNamespace(view=lambda: types.SimpleNamespace(
            setForeGroundColor=writes.append, foregroundColor=lambda: (0,0,0,1)))
        color=QtGui.QColor('#8b9ba9')
        with patch.object(type(self.app),'canvas',new_callable=PropertyMock,return_value=canvas):
            self.app.try_set_foreground_color(color)
            self.assertEqual(self.app._own_fg_managed,writes[-1])
            self.assertEqual(self.app.intent_color(),writes[-1])
            self.assertEqual(self.app.try_update_main_light(),writes[-1])
            self.assertFalse(self.app.sync())
            self.assertEqual(self.app.current_color(),writes[-1])

    def test_native_copy_preserves_float_rgb_and_five_channel_layouts(self):
        spec=importlib.util.spec_from_file_location('actual_utils',T.H.ROOT/'core/utils.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        class Native:
            def __init__(self,model,depth,profile):
                self.model,self.depth,self.profile=model,depth,profile
                self.raw=[]
            def colorModel(self):return self.model
            def colorDepth(self):return self.depth
            def colorProfile(self):return self.profile
            def components(self):return list(self.raw)
            def componentsOrdered(self):return list(self.raw)
            def setComponents(self,values):self.raw=list(values)
        with patch.object(module,'ManagedColor',Native):
            for model,depth,raw in [('RGBA','F32',[.12,.34,.56,.8]),('CMYKA','U8',[.1,.2,.3,.4,.9])]:
                original=Native(model,depth,'profile');original.raw=raw[:]
                copied=module.copy_managed_color(original)
                self.assertIsNot(copied,original)
                self.assertEqual(copied.raw,raw)
                self.assertEqual(original.raw,raw)
                self.assertEqual(copied.colorProfile(),'profile')

    def test_shortcut_error_timer_belongs_to_its_edit_and_cancels_on_close(self):
        module=importlib.import_module('xhpkg.ui.settings.app_settings')
        editor=module.ShortcutEditor(self.app)
        key,(edit,default)=next(iter(editor._fields.items()))
        editor._start_capture(edit,key,default)
        event=QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress,QtCore.Qt.Key.Key_A,
                             QtCore.Qt.KeyboardModifier.NoModifier)
        editor.keyPressEvent(event)
        timer=edit._cancel_capture_timer
        self.assertIs(timer.parent(),edit)
        self.assertTrue(timer.isActive())
        editor._start_capture(edit,key,default)
        self.assertFalse(timer.isActive())
        editor.keyPressEvent(event)
        timer.setInterval(1)
        with patch.object(editor,'_cancel_capture') as cancel:
            editor.deleteLater()
            QtCore.QCoreApplication.sendPostedEvents(None,QtCore.QEvent.Type.DeferredDelete)
            loop=QtCore.QEventLoop();QtCore.QTimer.singleShot(15,loop.quit);loop.exec()
            cancel.assert_not_called()

    def test_documented_validation_api_detects_and_repairs_invariants(self):
        self.assertEqual(self.app.validate_state(),[])
        self.state._ApplicationState__active_local_idx=17
        self.assertTrue(self.app.validate_state())
        self.assertTrue(self.app.repair_state())
        self.assertEqual(self.app.validate_state(),[])
        self.assertEqual(self.state.active_local_idx,-1)


if __name__=='__main__':unittest.main()
