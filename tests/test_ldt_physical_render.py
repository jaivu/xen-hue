"""compute.ldt_physical.render_bgra must equal the per-pixel cube_rgb (Qt-free)."""
import os, sys, time, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
pkg = types.ModuleType("xhpkg"); pkg.__path__ = [ROOT]; sys.modules["xhpkg"] = pkg
comp = types.ModuleType("xhpkg.compute"); comp.__path__ = [os.path.join(ROOT, "compute")]
sys.modules["xhpkg.compute"] = comp
from xhpkg.compute.ldt_physical import Lighting, cube_rgb, render_bgra

DAY = Lighting(key_rgb=(1, .953, .881), key_i=.7, amb_rgb=(.723, .864, 1), amb_i=.2,
               ground_rgb=(1, .9216, .8235), bounce_i=.2)
TUNG = Lighting(key_rgb=(1, .68, .39), key_i=.6, amb_rgb=(1, .78, .55), amb_i=.25,
                ground_rgb=(1, .9216, .8235), bounce_i=.2)
BASES = [(.55, .37, .29), (.50, .54, .64), (.87, .44, .15), (.13, .12, .20)]


def per_pixel(base, lt, nx, ny):
    buf = bytearray(nx * ny * 4)
    for iy in range(ny):
        y0 = -1 + 2 * (iy + .5) / ny
        for ix in range(nx):
            xn = -1 + 2 * (ix + .5) / nx
            lim = 1 - abs(xn) / 2
            r, g, b = [int(max(0., min(1., c)) * 255) for c in cube_rgb(base, xn, max(-lim, min(lim, y0)), lt)]
            o = (iy * nx + ix) * 4
            buf[o:o + 4] = bytes((b, g, r, 255))
    return buf


def test_render_equals_per_pixel():
    for lt in (DAY, TUNG):
        for base in BASES:
            assert per_pixel(base, lt, 32, 37) == render_bgra(base, lt, 32, 37)


def test_render_is_fast_enough():
    s = time.perf_counter(); render_bgra(BASES[0], DAY, 64, 74)
    ms = (time.perf_counter() - s) * 1000
    assert ms < 150, f"physical render too slow: {ms:.0f} ms (was ~430 ms before the column cache)"


if __name__ == "__main__":
    test_render_equals_per_pixel(); test_render_is_fast_enough(); print("test_ldt_physical_render: PASS")
