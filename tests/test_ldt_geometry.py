"""Oblique-cube geometry (Qt-free, runs as a script)."""
import math, os, random, sys, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
pkg = types.ModuleType("xhpkg"); pkg.__path__ = [ROOT]; sys.modules["xhpkg"] = pkg
from xhpkg import geometry as G


def area(poly):
    return abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]))) / 2


def test_faces_tile_the_silhouette():
    lay = G.HexLayout(200, 150, 100)
    faces = sum(area(lay.face_polygon(f)) for f in ("top", "left", "right"))
    assert abs(faces - area(lay.vertices())) < 1e-6


def test_every_inside_point_has_one_face_and_valid_cube_coords():
    rnd = random.Random(1); n = 0
    while n < 4000:
        xn, yn = rnd.uniform(-1, 1), rnd.uniform(G.UNIT_Y_MIN, G.UNIT_Y_MAX)
        if not G.contains_unit(xn, yn):
            assert G.face_of_unit(xn, yn) is None; continue
        n += 1
        face, p, q, r = G.cube_coords(xn, yn)
        assert all(-1e-9 <= v <= 1 + 1e-9 for v in (p, q, r))
        assert {"left": q, "right": p, "top": r}[face] == 0.0
        x2, y2 = G.cube_to_unit(p, q, r)
        assert abs(x2 - xn) < 1e-9 and abs(y2 - yn) < 1e-9


def test_clamp_always_lands_inside():
    rnd = random.Random(2)
    for _ in range(2000):
        x, y = G.clamp_unit(rnd.uniform(-2, 2), rnd.uniform(-2, 2))
        assert G.contains_unit(x, y)


def test_reference_proportions():
    """Measured on the reference: flat top face (edge ratio 0.15), wider than tall."""
    lay = G.HexLayout(0, 0, 100)
    v = lay.vertices(); c = lay.corner
    assert abs((c[1] - v[0][1]) / (v[3][1] - c[1]) - 2 * G.EDGE_RATIO) < 1e-9     # top face height / vertical edge
    left, top, w, h = lay.bbox()
    assert 1.10 < w / h < 1.14                                                     # reference 206 / 184 = 1.12


def test_front_unit_roundtrip_and_no_seam_below_the_corner():
    for xn in (-0.9, -0.2, 0.0, 0.3, 0.95):
        for r in (0.0, 0.4, 1.0):
            x, y = G.front_unit(xn, r)
            face, p, q, rr = G.cube_coords(x, y)
            assert face in ("left", "right") and abs(rr - r) < 1e-9


def test_layout_and_ring_roundtrips():
    lay = G.HexLayout(150, 120, 80)
    x, y = lay.from_unit(0.3, 0.2); xn, yn = lay.to_unit(x, y)
    assert abs(xn - 0.3) < 1e-12 and abs(yn - 0.2) < 1e-12
    for hue in (0, 45, 200, 359):
        px, py = lay.ring_point(hue, 1.2)
        assert abs((lay.hue_at(px, py) - hue + 180) % 360 - 180) < 1e-9
    for vx, vy in lay.vertices():                      # the cube fits inside the ring
        assert math.hypot(vx - lay.cx, vy - lay.cy) <= lay.r + 1e-9


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"): f()
    print("test_ldt_geometry: PASS")
