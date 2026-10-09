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
    w._drag = kind; w._apply(QtCore.QPointF(*pt)); w._drag = None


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


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"): f()
    print("test_ldt_cube_widget: PASS")
