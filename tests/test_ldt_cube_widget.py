"""Physical-mode LdtCubeWidget regression tests (real Qt, offscreen). Run as a script."""
import math, os, sys, types

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
pkg = types.ModuleType("xhpkg"); pkg.__path__ = [ROOT]; sys.modules["xhpkg"] = pkg
comp = types.ModuleType("xhpkg.compute"); comp.__path__ = [os.path.join(ROOT, "compute")]
sys.modules["xhpkg.compute"] = comp
try:
    from xhpkg.qt_compat import QtWidgets, QtCore, QtGui
except ImportError:
    print("test_ldt_cube_widget: SKIP (no PyQt)"); sys.exit(0)
app = QtWidgets.QApplication([])
from xhpkg.ldt_cube_widget import LdtCubeWidget
from xhpkg.compute.ldt_physical import Lighting, cube_rgb
from xhpkg.compute.color_kernel import rgb_to_oklch

LT = Lighting(key_rgb=(1, .953, .881), key_i=.7, amb_rgb=(.723, .864, 1), amb_i=.2,
              ground_rgb=(1, .9216, .8235), bounce_i=.2)
BASE = (0x8C / 255, 0x5F / 255, 0x4A / 255)


def make():
    w = LdtCubeWidget(); w.resize(420, 420); w.show()
    w.physical_mode = True; w.set_physical(BASE, LT)
    return w


def click(w, kind, pt):
    w._drag = kind
    if kind == "ring":                        # a full click: press, move, release
        w._ring_timer.stop(); w._ring_pending = False; w._ring_last_hue = None
    w._apply(QtCore.QPointF(*pt))
    if kind == "ring":
        w._mouse_release_on_cube(None)        # release flushes the coalesced value
    w._drag = None


def test_face_click_paints_what_the_cube_shows():
    w = make(); got = []; w.colorPicked.connect(got.append); lay = w._layout()
    for xn, yn in [(.5, 0), (-.5, 0), (.8, -.5), (-.9, .6)]:
        click(w, "cube", lay.from_unit(xn, yn))
        exp = QtGui.QColor.fromRgbF(*cube_rgb(w._base_rgb, w.xn, w.yn, LT)).name()
        assert got[-1].name() == exp, (xn, yn, got[-1].name(), exp)


def test_ring_rebases_hue_keeps_L_and_C():
    w = make(); got = []; w.ringPicked.connect(got.append); lay = w._layout()
    L0, _, C0 = rgb_to_oklch(*BASE)
    for hue in (200.0, 300.0, 20.0):
        click(w, "ring", lay.ring_point(hue, 1.16))
        L, H, C = rgb_to_oklch(got[-1].redF(), got[-1].greenF(), got[-1].blueF())
        assert abs(L - L0) < .01 and abs(C - C0) < .01, (hue, L, C)
        assert abs((math.degrees(H) - hue + 180) % 360 - 180) < 3, (hue, math.degrees(H))


def test_classic_face_click_paints_what_the_cube_shows():
    from xhpkg import model
    w = LdtCubeWidget(); w.resize(420, 420); w.show(); w.hue0 = 30.0
    got = []; w.colorPicked.connect(got.append); lay = w._layout(); seen = set()
    for xn, yn in [(.6, -.2), (-.6, .3), (.1, .5)]:
        click(w, "cube", lay.from_unit(xn, yn))
        exp = QtGui.QColor(*model.to_rgb8(model.sample(w.xn, w.yn, w.hue0, w.cfg, w.lut))).name()
        assert got[-1].name() == exp, (xn, yn, got[-1].name(), exp)
        seen.add(got[-1].name())
    assert len(seen) == 3, "classic clicks at different spots must give different colours"


def test_classic_ring_emits_the_colour_under_the_marker():
    from xhpkg import model
    w = LdtCubeWidget(); w.resize(420, 420); w.show(); w.xn, w.yn = -0.1, 0.4   # low-pull area
    got = []; w.ringPicked.connect(got.append); lay = w._layout()
    for hue in (30.0, 120.0, 210.0, 300.0):
        click(w, "ring", lay.ring_point(hue, 1.16))
        exp = QtGui.QColor(*model.to_rgb8(model.sample(w.xn, w.yn, hue, w.cfg, w.lut))).name()
        assert got[-1].name() == exp and abs(w.hue0 - hue) < 1e-6


def test_rim_and_p3_toggles_rerender_the_cube():
    """The RIM / P3 buttons reach the cube as lighting.rim / lighting.to_p3 and must re-render it."""
    w = make(); before = w._cube_img.copy()
    for kw in ({"rim": 0.6}, {"to_p3": True}, {"rim": 0.6, "to_p3": True}):
        w.set_physical(BASE, Lighting(**{**LT.__dict__, **kw}))
        assert w._cube_img != before, kw                  # image really changed
        click(w, "cube", w._layout().from_unit(0.9, 0.0))  # painted colour == what the cube shows
        got = w.current_qcolor().name()
        from xhpkg.compute.ldt_physical import cube_rgb as _c
        assert got == QtGui.QColor.fromRgbF(*_c(BASE, w.xn, w.yn, w._lighting)).name()
    w.set_physical(BASE, LT)                              # buttons off again -> original image
    assert w._cube_img == before


def test_top_face_is_temperature_in_both_modes():
    from xhpkg import model, geometry as G
    from xhpkg.compute.ldt_physical import cube_rgb as _cube
    # classic: constant lightness, colour depends on q only, warm end greyer than the cool end
    w = LdtCubeWidget(); w.resize(420, 420); w.show(); w.hue0 = 253.0
    got = []; w.colorPicked.connect(got.append); lay = w._layout()
    cols = {}
    for q in (0.1, 0.9):
        for p in (0.2, 0.8):
            click(w, "cube", lay.from_unit(*G.cube_to_unit(p, q, 0.0)))
            assert G.face_of_unit(w.xn, w.yn) == "top"
            cols[(q, p)] = got[-1].name()
            exp = QtGui.QColor(*model.to_rgb8(model.sample(w.xn, w.yn, w.hue0, w.cfg, w.lut))).name()
            assert got[-1].name() == exp
    assert cols[(0.1, 0.2)] == cols[(0.1, 0.8)] and cols[(0.9, 0.2)] == cols[(0.9, 0.8)]   # p does not matter
    assert cols[(0.1, 0.2)] != cols[(0.9, 0.2)]                                              # q does
    # physical: painted colour == what the cube shows, and the warm end is redder than the cool end
    w2 = make(); got2 = []; w2.colorPicked.connect(got2.append); lay2 = w2._layout()
    for q in (0.1, 0.9):
        click(w2, "cube", lay2.from_unit(*G.cube_to_unit(0.5, q, 0.0)))
        assert got2[-1].name() == QtGui.QColor.fromRgbF(*_cube(w2._base_rgb, w2.xn, w2.yn, LT)).name()
    warm, cool = got2[0], got2[1]
    assert warm.red() - warm.blue() > cool.red() - cool.blue()


def test_temp_slider_does_not_move_the_marker():
    for physical in (False, True):
        w = make() if physical else LdtCubeWidget()
        w.xn, w.yn = 0.3, 0.2
        w.set_temperature_k(2500.0); w.set_temperature_k(9000.0)
        assert (w.xn, w.yn) == (0.3, 0.2)


def test_no_redundant_renders_and_temperature_noop():
    w = make(); img = w._cube_img
    w.set_physical(BASE, LT)                    # identical state -> cache hit, same image object
    assert w._cube_img is img
    xn = w.xn; w.set_temperature_k(3000)        # classic-only concept
    assert w.xn == xn


def test_marker_hidden_when_colour_not_on_cube():
    w = make(); w.set_color(QtGui.QColor(0, 255, 0))
    assert w._marker_visible is False
    px, py = w._layout().from_unit(.2, .1); click(w, "cube", (px, py))
    assert w._marker_visible is True


def test_classic_button_is_beside_expand_and_modes_remain_independent():
    w = make()
    header = w._expand_btn.parentWidget().layout()
    assert header.indexOf(w._classic_btn) + 1 == header.indexOf(w._expand_btn)
    assert not w._classic_btn.isChecked()
    w._classic_btn.click()
    assert w._classic_btn.isChecked() and not w.physical_mode
    w._expand_btn.click()
    assert w._expanded and not w.physical_mode
    w._classic_btn.click()
    assert w.physical_mode and not w._classic_btn.isChecked() and w._expanded
    w.physical_mode = False
    assert w._classic_btn.isChecked()
    w.close()


def wait_until(predicate, timeout=3):
    import time
    end = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < end, "Qt work did not settle"
        loop = QtCore.QEventLoop()
        QtCore.QTimer.singleShot(5, loop.quit)
        loop.exec()


def test_activation_prepares_latest_snapshot_before_single_preview():
    from unittest.mock import patch
    import xhpkg.ldt_cube_widget as module
    w = make(); w.interactive_updates = True; w.physical_mode = False
    latest = Lighting(**{**LT.__dict__, "exposure_ev": .7})
    w.physicalModeChanged.connect(lambda enabled: w.set_physical(BASE, latest) if enabled else None)
    seen = []
    actual = module.render_physical_bgra
    def capture(base, light, nx, ny, **kw):
        seen.append(light)
        return actual(base, light, nx, ny, **kw)
    with patch.object(module, "render_physical_bgra", side_effect=capture):
        w._classic_btn.click()
    w._final_timer.stop()
    assert seen == [latest], "activation rendered an old snapshot or rendered twice"
    assert w._img_key == (BASE, latest, w._phys_preview_res)
    w.close()


def test_background_full_render_coalesces_and_discards_obsolete_results():
    from threading import Event
    from unittest.mock import patch
    import xhpkg.ldt_cube_widget as module
    w = make(); w.interactive_updates = True
    entered, release = Event(), Event()
    full = []
    def compute(base, light, nx, ny, **kw):
        tag = int(light.exposure_ev)
        if kw.get("grid", (33, 25)) == (33, 25):
            assert QtCore.QThread.currentThread() != app.thread()
            full.append(tag)
            if len(full) == 1:
                entered.set(); assert release.wait(3)
        return bytearray([tag, tag, tag, 255] * (nx * ny))
    try:
        with patch.object(module, "render_physical_bgra", side_effect=compute):
            w.set_physical(BASE, Lighting(**{**LT.__dict__, "exposure_ev": 1}))
            w._final_timer.stop(); w._render_full()
            assert entered.wait(1)
            for tag in (3, 4):
                w.set_physical(BASE, Lighting(**{**LT.__dict__, "exposure_ev": tag}))
                w._final_timer.stop(); w._render_full()
            heartbeat = []
            QtCore.QTimer.singleShot(0, lambda: heartbeat.append(True))
            wait_until(lambda: heartbeat)
            assert full == [1], "queued obsolete renders were started concurrently"
            assert w._cube_img.pixelColor(0, 0).red() == 4  # latest preview
            release.set()
            wait_until(lambda: w._render_job is None and len(full) == 2)
            assert full == [1, 4]
            assert w._img_key == (BASE, w._lighting, w._phys_full_res)
            assert w._cube_img.pixelColor(0, 0).red() == 4
    finally:
        release.set(); wait_until(lambda: w._render_job is None); w.close()


def test_background_error_preserves_preview_and_can_recover():
    from unittest.mock import patch
    import xhpkg.ldt_cube_widget as module
    w = make(); w.interactive_updates = True
    light = Lighting(**{**LT.__dict__, "exposure_ev": .7})
    w.set_physical(BASE, light); w._final_timer.stop()
    preview = w._cube_img.copy()
    with patch.object(module, "render_physical_bgra", side_effect=ValueError("fixture error")), patch.object(module, "_log_error") as log:
        w._render_full(); wait_until(lambda: w._render_job is None)
        assert w._cube_img == preview
        assert log.call_count == 1
    w._render_full(); wait_until(lambda: w._render_job is None)
    assert w._img_key == (BASE, light, w._phys_full_res)
    w.close()


def test_destroyed_widget_does_not_receive_worker_result():
    from threading import Event
    from unittest.mock import patch
    import xhpkg.ldt_cube_widget as module
    w = make(); w.interactive_updates = True
    entered, release, finished = Event(), Event(), Event()
    def compute(*args, **kw):
        entered.set(); release.wait(3); finished.set()
        return bytearray(80 * 71 * 4)
    with patch.object(module, "render_physical_bgra", side_effect=compute):
        w._img_key = None
        w._render_full(); assert entered.wait(1)
        w.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        release.set(); assert finished.wait(1)
        QtCore.QThreadPool.globalInstance().waitForDone(2000)
        app.processEvents()  # would invoke an unsafe callback if not disconnected


def test_marker_search_uses_latest_target_and_reuses_cached_result():
    from threading import Event
    from unittest.mock import patch
    import xhpkg.ldt_cube_widget as module
    w = make(); w.interactive_updates = True
    entered, release = Event(), Event(); seen = []
    def search(base, rgb, light):
        seen.append(rgb)
        if len(seen) == 1:
            entered.set(); assert release.wait(3)
        return (rgb[0], .1, 0)
    try:
        with patch.object(module, "nearest_position", side_effect=search):
            w.set_color(QtGui.QColor.fromRgbF(.1, .2, .3))
            w._marker_timer.stop(); w._start_marker_search(); assert entered.wait(1)
            w.set_color(QtGui.QColor.fromRgbF(.3, .2, .3))
            w.set_color(QtGui.QColor.fromRgbF(.6, .2, .3))
            release.set()
            wait_until(lambda: w._marker_job is None and len(seen) == 2 and w._marker_visible)
            assert len(seen) == 2 and abs(w.xn - .6) < .001
            assert w._img_key == (BASE, LT, w._phys_full_res)
            w.set_color(QtGui.QColor.fromRgbF(.6, .2, .3))
            assert not w._marker_timer.isActive() and len(seen) == 2
            w.set_color(QtGui.QColor.fromRgbF(.1, .2, .3))
            w._marker_timer.stop(); w._start_marker_search()
            assert len(seen) == 2 and abs(w.xn - .1) < .001
    finally:
        release.set(); wait_until(lambda: w._marker_job is None); w._marker_timer.stop(); w.close()


def test_classic_foreground_is_remapped_when_returning_to_live():
    w = make(); w.physical_mode = False; w.interactive_updates = True
    color = QtGui.QColor.fromRgbF(.3, .4, .5)
    w.set_color(color)
    w.physical_mode = True
    assert w._marker_target == (BASE, LT, (color.redF(), color.greenF(), color.blueF()))
    w._marker_timer.stop(); w._final_timer.stop(); w.close()


def test_ring_pick_quantisation_does_not_rerender_the_preview():
    """The ring emits QColor.fromRgbF(base); QColor keeps 16-bit channels, so the colour that
    comes back is not bit-identical to the float base. set_physical must not read that as a
    real change and rasterise the same preview a second time."""
    from unittest.mock import patch
    import xhpkg.ldt_cube_widget as module
    w = make(); w.interactive_updates = True
    seen = []
    def relay(qcolor):                       # what xen_hue._on_ring_picked does, minus the rest
        quant = (qcolor.redF(), qcolor.greenF(), qcolor.blueF())
        seen.append((tuple(w._base_rgb), quant))
        w.set_physical(quant, w._lighting)
    w.ringPicked.connect(relay)
    calls = []
    actual = module.render_physical_bgra
    def count(base, light, nx, ny, **kw):
        calls.append((nx, ny))
        return actual(base, light, nx, ny, **kw)
    with patch.object(module, "render_physical_bgra", side_effect=count):
        w._drag = "ring"
        w._apply(QtCore.QPointF(*w._layout().ring_point(210.0, 1.16)))
        w._ring_timer.stop()
        w._flush_ring_update()               # run the coalesced tick inline
        w._drag = None
    w._final_timer.stop()
    ring_timer = getattr(w, "_ring_timer", None)      # coalescing lands in STEP 2
    if ring_timer is not None:
        ring_timer.stop()
    w.close()
    emitted, quantised = seen[0]
    assert emitted != quantised, "QColor must quantise the base for this test to be meaningful"
    assert max(abs(a - b) for a, b in zip(emitted, quantised)) <= 1e-4
    assert len(calls) == 1, calls             # one preview per event, not two
    assert tuple(w._base_rgb) == emitted, "the float base must survive the quantised echo"


def test_lighting_change_during_a_ring_drag_still_renders():
    from unittest.mock import patch
    import xhpkg.ldt_cube_widget as module
    w = make(); w.interactive_updates = True
    calls = []
    actual = module.render_physical_bgra
    def count(base, light, nx, ny, **kw):
        calls.append((nx, ny))
        return actual(base, light, nx, ny, **kw)
    newer = Lighting(**{**LT.__dict__, "exposure_ev": 1.0})
    with patch.object(module, "render_physical_bgra", side_effect=count):
        w._drag = "ring"
        calls.clear()
        w.set_physical(w._base_rgb, newer)         # base identical, lighting really moved
    w._final_timer.stop(); w.close()
    assert len(calls) == 1, calls
    assert w._lighting == newer and w._base_rgb == BASE


def test_real_base_change_outside_a_drag_still_renders():
    w = make(); w.interactive_updates = True
    before = w._cube_img
    w.set_physical((0.10, 0.20, 0.30), LT)
    assert w._base_rgb == (0.10, 0.20, 0.30)
    assert w._cube_img is not before, "a real external base change must re-rasterise"
    tiny = (0.10 + 5e-6, 0.20, 0.30)            # quantisation-sized: ignored
    w._img_key = "sentinel"
    w.set_physical(tiny, LT)
    assert w._base_rgb == (0.10, 0.20, 0.30) and w._img_key == "sentinel"
    w._final_timer.stop(); w.close()


def test_release_render_and_final_colour_are_unchanged():
    import xhpkg.ldt_cube_widget as module
    w = make(); got = []
    def relay(qcolor):                          # what xen_hue._on_ring_picked does, minus the rest
        w.set_physical((qcolor.redF(), qcolor.greenF(), qcolor.blueF()), w._lighting)
    w.ringPicked.connect(got.append)
    w.ringPicked.connect(relay)
    lay = w._layout()
    w._drag = "ring"
    w._apply(QtCore.QPointF(*lay.ring_point(147.0, 1.16)))
    final_base = tuple(w._base_rgb)
    w._mouse_release_on_cube(None)              # real release: full render, then emit if pending
    w._final_timer.stop()
    assert tuple(w._base_rgb) == final_base, "the quantised echo must not replace the float base"
    assert got and got[-1] == QtGui.QColor.fromRgbF(*final_base)
    assert w._img_key == (final_base, LT, w._phys_full_res)
    want = bytes(module.render_physical_bgra(final_base, LT, *w._phys_full_res, grid=(33, 25)))
    assert bytes(w._img_keepalive) == want, "final full render differs from the renderer output"
    w.close()


def _ring_widget(physical):
    if physical:
        return make()
    w = LdtCubeWidget()
    w.resize(420, 420); w.show()
    w.hue0 = 30.0
    w.xn, w.yn = 0.2, -0.1
    return w


def _raster_probe(w, physical):
    """(target module, attribute name, preview res) for the mode's raster entry point."""
    import xhpkg.ldt_cube_widget as module
    if physical:
        return module, "render_physical_bgra", w._phys_preview_res
    import xhpkg.model as model_module
    return model_module, "render_bgra", w.cfg.preview_res


def test_rapid_ring_events_coalesce_and_end_on_the_final_hue():
    from unittest.mock import patch
    import xhpkg.model as model_module
    for physical in (True, False):
        w = _ring_widget(physical); lay = w._layout()
        got = []; w.ringPicked.connect(got.append)
        target, name, preview_res = _raster_probe(w, physical)
        actual = getattr(target, name)
        rasters = []
        def count(*a, **kw):
            rasters.append((a[2], a[3]))
            return actual(*a, **kw)
        with patch.object(target, name, side_effect=count):
            w._drag = "ring"
            w._ring_pending = False; w._ring_last_hue = None
            for i in range(200):                       # no event loop: only release flushes
                w._apply(QtCore.QPointF(*lay.ring_point((i * .9) % 360.0, 1.16)))
            final_hue, final_base = w.hue0, tuple(w._base_rgb)
            w._mouse_release_on_cube(None)
        w._final_timer.stop(); w.close()
        previews = [r for r in rasters if r == preview_res]
        assert len(previews) < 20, (physical, len(previews))
        assert len(got) < 20, (physical, len(got))
        assert got, (physical, "release must emit the final value")
        if physical:
            assert got[-1] == QtGui.QColor.fromRgbF(*final_base)
            _, H, _ = rgb_to_oklch(*w._base_rgb)
            assert abs((math.degrees(H) - final_hue + 180) % 360 - 180) < .05
        else:
            exp = QtGui.QColor(*model_module.to_rgb8(
                model_module.sample(w.xn, w.yn, final_hue, w.cfg, w.lut)))
            assert got[-1].name() == exp.name()


def test_single_ring_event_emits_once_on_release():
    from unittest.mock import patch
    import xhpkg.model as model_module
    for physical in (True, False):
        w = _ring_widget(physical); lay = w._layout()
        got = []; w.ringPicked.connect(got.append)
        target, name, _res = _raster_probe(w, physical)
        actual = getattr(target, name)
        with patch.object(target, name, side_effect=actual):
            w._drag = "ring"
            w._ring_pending = False; w._ring_last_hue = None
            w._apply(QtCore.QPointF(*lay.ring_point(123.0, 1.16)))
            assert not got, (physical, "nothing may be emitted before the tick or release")
            w._mouse_release_on_cube(None)
        w._final_timer.stop(); w.close()
        assert len(got) == 1, (physical, len(got))
        if physical:
            assert got[0] == QtGui.QColor.fromRgbF(*w._base_rgb)
        else:
            exp = QtGui.QColor(*model_module.to_rgb8(
                model_module.sample(w.xn, w.yn, w.hue0, w.cfg, w.lut)))
            assert got[0].name() == exp.name()


def test_ring_tick_renders_and_emits_once():
    from unittest.mock import patch
    import xhpkg.ldt_cube_widget as module
    w = make(); w.interactive_updates = True
    got = []; w.ringPicked.connect(got.append)
    rasters = []
    actual = module.render_physical_bgra
    def count(*a, **kw):
        rasters.append((a[2], a[3]))
        return actual(*a, **kw)
    with patch.object(module, "render_physical_bgra", side_effect=count):
        w._drag = "ring"
        w._ring_pending = False; w._ring_last_hue = None
        w._apply(QtCore.QPointF(*w._layout().ring_point(80.0, 1.16)))
        assert not got and not rasters, "the event itself must not raster or emit"
        wait_until(lambda: not w._ring_pending)
    previews = [r for r in rasters if r == w._phys_preview_res]
    assert len(previews) == 1 and len(got) == 1, (previews, len(got))
    w._drag = None
    w._final_timer.stop(); w.close()


def test_ring_skips_sub_threshold_hue_moves():
    w = make()
    w._drag = "ring"; w._ring_pending = False
    w._ring_last_hue = 100.0
    w._schedule_ring_update(100.02)                 # < 0.05 degrees
    assert not w._ring_pending and not w._ring_timer.isActive()
    w._schedule_ring_update(100.20)
    assert w._ring_pending and w._ring_timer.isActive()
    w._ring_pending = False; w._ring_timer.stop()
    w._ring_last_hue = 359.99                       # across the 0/360 wrap
    w._schedule_ring_update(0.02)
    assert not w._ring_pending
    w._schedule_ring_update(0.20)
    assert w._ring_pending and w._ring_timer.isActive()
    w._ring_timer.stop(); w._drag = None; w.close()


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"): f()
    print("test_ldt_cube_widget: PASS")
