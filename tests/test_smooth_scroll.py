"""SmoothScrollArea / ScrollRouter regression tests (real Qt, offscreen). Run as a script."""
import ast, os, sys, types

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
pkg = types.ModuleType("xhpkg"); pkg.__path__ = [ROOT]; sys.modules["xhpkg"] = pkg
try:
    from xhpkg.qt_compat import QtWidgets, QtCore, QtGui, Qt, QEvent, QT6
except ImportError:
    print("test_smooth_scroll: SKIP (no PyQt)"); sys.exit(0)

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from xhpkg.ui.smooth_scroll import (SmoothScrollArea, ScrollRouter,
                                    is_interactive, wheel_pixels)

QPt = QtCore.QPoint
QPf = QtCore.QPointF
LEFT = Qt.MouseButton.LeftButton
NO_BTN = Qt.MouseButton.NoButton
CTRL = Qt.KeyboardModifier.ControlModifier
NO_MOD = Qt.KeyboardModifier.NoModifier
PHASE = QtCore.Qt.ScrollPhase.NoScrollPhase


def wait_ms(ms):
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(ms, loop.quit)
    loop.exec()


def wheel_event(angle=120, pixel=0, mods=0):
    mods = mods or NO_MOD
    if QT6:
        return QtGui.QWheelEvent(QPf(10, 10), QPf(10, 10), QPt(0, int(pixel)),
                                 QPt(0, int(angle)), LEFT, mods, PHASE, False)
    return QtGui.QWheelEvent(QPf(10, 10), QPf(10, 10), QPt(0, int(pixel)),
                             QPt(0, int(angle)), int(angle), QtCore.Qt.Vertical,
                             LEFT, mods)


def send_wheel(widget, **kw):
    return QtWidgets.QApplication.sendEvent(widget, wheel_event(**kw))


def send_mouse(widget, kind, x, y):
    et = {"press": QEvent.Type.MouseButtonPress,
          "move": QEvent.Type.MouseMove,
          "release": QEvent.Type.MouseButtonRelease}[kind]
    if kind == "release":
        btn, btns = NO_BTN, NO_BTN
    else:
        btn, btns = LEFT, LEFT
    ev = QtGui.QMouseEvent(et, QPf(x, y), QPf(x, y), btn, btns, NO_MOD)
    return QtWidgets.QApplication.sendEvent(widget, ev)


# Keep every built tree alive for the whole process: destroying shown
# top-levels on the offscreen platform leaves deferred focus-window events
# that segfault the next event loop (test-harness artifact, not app code).
_KEPT = []


def build(rows=60):
    root = QtWidgets.QWidget(); root.resize(320, 300)
    outer = QtWidgets.QVBoxLayout(root)
    area = SmoothScrollArea()
    inner = QtWidgets.QWidget()
    ilay = QtWidgets.QVBoxLayout(inner)
    bg = QtWidgets.QLabel("bg")
    chip = QtWidgets.QPushButton("chip")
    ilay.addWidget(bg); ilay.addWidget(chip)
    for i in range(rows):
        ilay.addWidget(QtWidgets.QLabel("row %d" % i))
    area.setWidget(inner); area.setWidgetResizable(True)
    outer.addWidget(area)
    root.show()
    router = ScrollRouter(area, (root,))
    app.installEventFilter(router)
    _KEPT.append(root)
    return root, area, inner, bg, chip, router


def teardown(router, area):
    app.removeEventFilter(router)
    # stop running anims/timers so the area can be GC'd safely afterwards
    area._stop_anim()
    area._inertia_timer.stop()


def test_wheel_pixels():
    assert wheel_pixels(wheel_event(angle=120), 20) == -60.0
    assert wheel_pixels(wheel_event(angle=-240), 20) == 120.0
    assert wheel_pixels(wheel_event(angle=0, pixel=40), 20) == -40.0
    assert wheel_pixels(wheel_event(angle=120, pixel=4), 20) == -4.0
    assert wheel_pixels(wheel_event(angle=-120, pixel=-4), 20) == 4.0
    assert wheel_pixels(wheel_event(angle=0, pixel=0), 20) == 0.0


def test_is_interactive():
    assert not is_interactive(QtWidgets.QWidget())
    assert not is_interactive(QtWidgets.QLabel("x"))
    assert is_interactive(QtWidgets.QPushButton())
    assert is_interactive(QtWidgets.QSlider())
    assert is_interactive(QtWidgets.QComboBox())
    assert is_interactive(QtWidgets.QSplitter())
    assert is_interactive(QtWidgets.QScrollArea())
    assert is_interactive(QtWidgets.QDockWidget())
    lab = QtWidgets.QLabel("patched")
    lab.mousePressEvent = lambda e: None
    assert is_interactive(lab), "monkey-patched handlers win"


def build_dock():
    # Exercise the production closeEvent on real Qt without starting Krita.
    with open(os.path.join(ROOT, "xen_hue.py")) as f:
        tree = ast.parse(f.read())
    original = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "ZenDocker")
    close = next(n for n in original.body if isinstance(n, ast.FunctionDef) and n.name == "closeEvent")
    cls = ast.ClassDef(name="TestDock", bases=[ast.Name(id="DockWidget", ctx=ast.Load())],
                       keywords=[], body=[close], decorator_list=[])
    module = ast.fix_missing_locations(ast.Module(body=[cls], type_ignores=[]))
    namespace = {"DockWidget": QtWidgets.QDockWidget, "QtWidgets": QtWidgets}
    exec(compile(module, "xen_hue.py", "exec"), namespace)
    main = QtWidgets.QMainWindow()
    main.resize(500, 300)
    dock = namespace["TestDock"]("Xen-Hue")
    dock.color_manager = None
    dock.app = types.SimpleNamespace(save_settings=lambda: None)
    area = SmoothScrollArea()
    inner = QtWidgets.QWidget()
    layout = QtWidgets.QVBoxLayout(inner)
    bg = QtWidgets.QLabel("background")
    layout.addWidget(bg)
    for i in range(60):
        layout.addWidget(QtWidgets.QLabel(str(i)))
    area.setWidget(inner)
    area.setWidgetResizable(True)
    dock.setWidget(area)
    dock.scroll_area = area
    main.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, dock)
    main.show()
    app.processEvents()
    router = ScrollRouter(area, (dock, inner))
    dock._scroll_router = router
    app.installEventFilter(router)
    _KEPT.append(main)
    return main, dock, area, bg, router


def test_dock_title_bar_keeps_native_drag_handling():
    main, dock, area, bg, router = build_dock()
    assert not dock.isFloating()
    assert dock.childAt(140, 10) is None, "test point must be on native dock title bar"
    event = QtGui.QMouseEvent(QEvent.Type.MouseButtonPress, QPf(140, 10), QPf(140, 10),
                             LEFT, LEFT, NO_MOD)
    assert router.eventFilter(dock, event) is False
    assert router._drag is None
    # Background inside the same dock remains a grab-scroll surface.
    send_mouse(bg, "press", 30, 40)
    assert router._drag is not None
    send_mouse(bg, "release", 30, 40)
    teardown(router, area)


def test_dock_reopen_keeps_routing_and_close_releases_drag():
    main, dock, area, bg, router = build_dock()
    sb = area.verticalScrollBar()
    sb.setValue(200)
    send_mouse(bg, "press", 30, 40)
    assert router._drag is not None
    dock.close()
    assert router._drag is None
    assert QtWidgets.QWidget.mouseGrabber() is None
    assert not area._inertia_timer.isActive() and area._anim is None
    dock.show()
    app.processEvents()
    assert dock._scroll_router is router
    send_mouse(bg, "press", 30, 40)
    send_mouse(bg, "move", 30, 90)
    assert router._drag is not None and sb.value() == 150
    send_mouse(bg, "release", 30, 90)
    assert router._drag is None
    area._stop_anim()  # finish testing drag release before a separate wheel gesture
    # Wheel routing over buttons must also survive reopening.
    chip = QtWidgets.QPushButton("chip", area.widget())
    seen = []
    chip.wheelEvent = lambda event: seen.append(1)
    expected = sb.value() + sb.singleStep() * 3
    send_wheel(chip, angle=-120)
    assert not seen and area._target == expected, (seen, area._target, expected, sb.singleStep())
    teardown(router, area)


def test_plain_wheel_over_interactive_widget_scrolls_panel():
    root, area, inner, bg, chip, router = build()
    seen = []
    chip.wheelEvent = lambda e: seen.append(1)
    sb = area.verticalScrollBar()
    assert sb.maximum() > 500, sb.maximum()
    send_wheel(chip, angle=-120)          # wheel down -> value +60
    assert not seen, "plain wheel must not reach the widget"
    wait_ms(400)
    assert sb.value() == 60, sb.value()
    teardown(router, area)


def test_ctrl_wheel_reaches_widget():
    root, area, inner, bg, chip, router = build()
    seen = []
    chip.wheelEvent = lambda e: seen.append(1)
    send_wheel(chip, angle=-120, mods=CTRL)
    assert seen, "modifier wheel must stay with the widget"
    teardown(router, area)


def test_wheel_over_toolbar_routes_to_panel():
    root, area, inner, bg, chip, router = build()
    sb = area.verticalScrollBar()
    send_wheel(root, angle=-120)
    wait_ms(400)
    assert sb.value() == 60, sb.value()
    teardown(router, area)


def test_nested_scroll_area_keeps_native_wheel():
    root, area, inner, bg, chip, router = build()
    nest = QtWidgets.QScrollArea()
    nest_w = QtWidgets.QWidget()
    nl = QtWidgets.QVBoxLayout(nest_w)
    for i in range(40):
        nl.addWidget(QtWidgets.QLabel("n%d" % i))
    nest.setWidget(nest_w); nest.setWidgetResizable(True)
    nest.resize(150, 120)
    inner.layout().addWidget(nest)
    sb = area.verticalScrollBar()
    # router must hand wheel over nested content back to Qt (native scroll)
    assert router._on_wheel(nest_w, wheel_event(angle=120)) is False
    assert router._on_wheel(nest, wheel_event(angle=120)) is False
    # ...but wheel over main-panel content still routes to the panel
    assert router._on_wheel(bg, wheel_event(angle=-120)) is True
    wait_ms(400)
    assert sb.value() == 60, sb.value()
    teardown(router, area)


def test_drag_background_scrolls_panel():
    root, area, inner, bg, chip, router = build()
    sb = area.verticalScrollBar()
    sb.setValue(200)
    send_mouse(bg, "press", 30, 40)
    assert QtWidgets.QWidget.mouseGrabber() is bg, "drag must grab the mouse (canvas would steal moves)"
    send_mouse(bg, "move", 30, 90)
    assert sb.value() == 150, sb.value()
    send_mouse(bg, "release", 30, 90)
    assert QtWidgets.QWidget.mouseGrabber() is None, "release must drop the grab"
    assert sb.value() == 150, "no fling from a single move"
    send_mouse(bg, "press", 30, 90)
    send_mouse(bg, "move", 30, 40)
    assert sb.value() == 200, sb.value()
    send_mouse(bg, "release", 30, 40)
    # stale drag (release swallowed) must not lock out the next press
    send_mouse(bg, "press", 30, 40)
    send_mouse(bg, "press", 30, 40)   # second press replaces the stale drag
    send_mouse(bg, "move", 30, 70)
    assert sb.value() == 170, sb.value()
    send_mouse(bg, "release", 30, 70)
    assert QtWidgets.QWidget.mouseGrabber() is None
    teardown(router, area)


def test_drag_threshold_and_click():
    root, area, inner, bg, chip, router = build()
    sb = area.verticalScrollBar()
    sb.setValue(200)
    send_mouse(bg, "press", 30, 40)
    send_mouse(bg, "move", 30, 42)
    assert sb.value() == 200, "sub-threshold jitter must not scroll"
    send_mouse(bg, "move", 30, 80)
    assert sb.value() == 160, sb.value()
    send_mouse(bg, "release", 30, 80)
    # plain click: no scroll
    send_mouse(bg, "press", 30, 40)
    send_mouse(bg, "release", 30, 40)
    assert sb.value() == 160, sb.value()
    teardown(router, area)


def test_window_level_events_do_not_kill_drag():
    """Real Qt delivers press/move/release to the top-level QWindow first;
    that object is not in the root chain and must not cancel the drag."""
    root, area, inner, bg, chip, router = build()
    sb = area.verticalScrollBar()
    sb.setValue(200)
    send_mouse(bg, "press", 30, 40)
    assert router._drag is not None
    wh = root.windowHandle()
    assert wh is not None, "top-level window handle required"
    assert not isinstance(wh, QtWidgets.QWidget), "handle must not be a QWidget"
    mv = QtGui.QMouseEvent(QEvent.Type.MouseMove, QPf(30, 90), QPf(30, 90),
                           NO_BTN, LEFT, NO_MOD)
    assert router.eventFilter(wh, mv) is False, "window-level move must pass through"
    assert router._drag is not None, "window-level move must not cancel the drag"
    send_mouse(bg, "move", 30, 90)
    assert sb.value() == 150, sb.value()
    rel = QtGui.QMouseEvent(QEvent.Type.MouseButtonRelease, QPf(30, 90), QPf(30, 90),
                            NO_BTN, NO_BTN, NO_MOD)
    assert router.eventFilter(wh, rel) is False, "window-level release must pass through"
    assert router._drag is not None, "window-level release must not end the drag"
    send_mouse(bg, "release", 30, 90)
    assert router._drag is None
    assert QtWidgets.QWidget.mouseGrabber() is None
    teardown(router, area)


def test_press_on_button_is_not_dragged():
    root, area, inner, bg, chip, router = build()
    sb = area.verticalScrollBar()
    sb.setValue(200)
    send_mouse(chip, "press", 30, 10)
    send_mouse(chip, "move", 30, 80)
    send_mouse(chip, "release", 30, 80)
    assert sb.value() == 200, "button press must not start a panel drag"
    teardown(router, area)


def test_single_notch_no_inertia():
    root, area, inner, bg, chip, router = build()
    sb = area.verticalScrollBar()
    area.scroll_wheel(60)
    wait_ms(700)
    assert sb.value() == 60, sb.value()
    teardown(router, area)


def test_inertia_glides_after_gesture():
    root, area, inner, bg, chip, router = build(rows=120)
    sb = area.verticalScrollBar()
    assert sb.maximum() > 1500, sb.maximum()
    for _ in range(5):
        area.scroll_wheel(60)
        wait_ms(12)
    wait_ms(2000)
    assert sb.value() > 320, "inertia must glide past the 300px target: %s" % sb.value()
    teardown(router, area)


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("PASS", name)
    print("test_smooth_scroll: ALL OK")
