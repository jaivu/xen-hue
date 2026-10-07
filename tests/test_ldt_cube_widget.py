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
