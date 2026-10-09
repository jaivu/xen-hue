"""Classic colour model: invariants + fidelity to the reference LDT cube (Qt-free, runs as a script)."""
import math, os, random, sys, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
pkg = types.ModuleType("xhpkg"); pkg.__path__ = [ROOT]; sys.modules["xhpkg"] = pkg
from xhpkg import geometry as G, model as M
from xhpkg.colormath import cmax_exact, get_lut, oklch_to_linear, in_gamut
from xhpkg.config import Config

CFG, LUT = Config(), get_lut()
HUES = (0.0, 40.0, 110.0, 200.0, 253.0, 310.0)


def lab(lch):
    L, C, h = lch; return (L, C * math.cos(math.radians(h)), C * math.sin(math.radians(h)))


def test_front_lightness_depends_on_x_only():
    for h in HUES:
        for xn in (-0.9, -0.3, 0.0, 0.4, 0.9):
            Ls = [M.sample(*G.front_unit(xn, r / 10), h, CFG, LUT)[0] for r in range(11)]
            assert max(Ls) - min(Ls) < 1e-12


def test_front_saturation_is_one_minus_r():
    for h in HUES:
        for xn in (-0.7, 0.0, 0.6):
            for r in (0.0, 0.25, 0.5, 0.9, 1.0):
                L, C, _ = M.sample(*G.front_unit(xn, r), h, CFG, LUT)
                assert abs(C - (1 - r) * cmax_exact(L, h, 22)) < 0.004


def test_bottom_edge_is_grey_top_edge_is_saturated():
    for h in HUES:
        assert M.sample(*G.front_unit(0.0, 1.0), h, CFG, LUT)[1] < 1e-9
        assert M.sample(*G.front_unit(0.0, 0.0), h, CFG, LUT)[1] > 0.05


def test_no_seam_between_the_two_front_faces():
    for r in (0.0, 0.5, 1.0):
        a = M.sample(*G.front_unit(-1e-6, r), 253.0, CFG, LUT); b = M.sample(*G.front_unit(1e-6, r), 253.0, CFG, LUT)
        assert math.dist(lab(a), lab(b)) < 1e-4


def test_top_face_constant_lightness_and_independent_of_p():
    for q in (0.02, 0.3, 0.7, 0.98):                     # strictly inside the top face
        cols = []
        for p in (0.02, 0.5, 0.98):
            x, y = G.cube_to_unit(p, q, 0.0)
            cols.append(M.sample(x, y, 253.0, CFG, LUT))
        assert max(abs(c[0] - CFG.l_top) for c in cols) < 1e-9
        assert max(math.dist(lab(cols[0]), lab(c)) for c in cols) < 1e-6


def test_temperature_warm_end_loses_chroma_cool_end_keeps_blue():
    top = lambda q: M.sample(*G.cube_to_unit(0.5, q, 0.0), 253.0, CFG, LUT)
    warm, cool = top(0.05), top(0.95)
    assert warm[1] < 0.6 * cool[1]                                       # warm end is greyer
    assert abs((cool[2] - 253 + 180) % 360 - 180) < 3                    # cool end of a blue stays blue
    assert 3 < (warm[2] - 253) % 360 < 40                                # warm end drifts toward purple


def test_matches_reference_measurements():
    """Samples measured on the reference LDT cube screenshot (blue, hue 253)."""
    # top face (q, C, hue)
    for q, C, h in [(.1, .079, 271), (.3, .124, 262), (.5, .178, 253), (.7, .189, 253), (.9, .186, 252)]:
        got = M.sample(*G.cube_to_unit(0.5, q, 0.0), 253.0, CFG, LUT)
        assert abs(got[0] - 0.65) < 0.02
        assert math.dist(lab(got), lab((0.65, C, h))) < 0.03, (q, got)
    # front area: pixel -> unit with the reference geometry (C=(107.5,125), a=103, hv=141)
    for x, y, L, C in [(40, 128, .30, .079), (104, 128, .59, .203), (168, 128, .82, .083),
                       (104, 160, .59, .163), (104, 200, .59, .107), (104, 236, .59, .049)]:
        xn, yn = (x - 107.5) / 103.0, (y - 125.0) / 141.0
        got = M.sample(xn, yn, 253.0, CFG, LUT)
        # the reference's mid-lightness peak chroma is ~0.04 above the sRGB gamut edge; we stay inside sRGB
        assert abs(got[0] - L) < 0.07 and abs(got[1] - C) < 0.05, (x, y, got)


def test_in_gamut_everywhere():
    rnd = random.Random(3); n = 0
    while n < 1500:
        xn, yn = rnd.uniform(-1, 1), rnd.uniform(G.UNIT_Y_MIN, G.UNIT_Y_MAX)
        if not G.contains_unit(xn, yn): continue
        n += 1
        for h in (rnd.uniform(0, 360),):
            # the top-face OKLab mix can overshoot the sRGB edge by < 0.004 chroma; to_rgb8 then reduces chroma
            assert in_gamut(oklch_to_linear(*M.sample(xn, yn, h, CFG, LUT)), 1e-2)


def test_invert_roundtrip():
    rnd = random.Random(4); worst = 0.0; n = 0
    while n < 30:
        xn, yn = rnd.uniform(-0.95, 0.95), rnd.uniform(G.UNIT_Y_MIN, G.UNIT_Y_MAX)
        if not G.contains_unit(xn, yn): continue
        n += 1; h0 = rnd.uniform(0, 360)
        tgt = M.sample(xn, yn, h0, CFG, LUT)
        xi, yi, hi = M.invert(*tgt, CFG, LUT)
        worst = max(worst, math.dist(lab(M.sample(xi, yi, hi, CFG, LUT)), lab(tgt)))
    assert worst < 0.01, worst


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"): f()
    print("test_ldt_model: PASS")
