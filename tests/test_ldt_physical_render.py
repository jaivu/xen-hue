"""compute.ldt_physical.render_bgra must equal the per-pixel cube_rgb (Qt-free)."""
import os, sys, time, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
pkg = types.ModuleType("xhpkg"); pkg.__path__ = [ROOT]; sys.modules["xhpkg"] = pkg
comp = types.ModuleType("xhpkg.compute"); comp.__path__ = [os.path.join(ROOT, "compute")]
sys.modules["xhpkg.compute"] = comp
from xhpkg.compute.ldt_physical import Lighting, cube_rgb, render_bgra
from xhpkg.compute import shading_ramp as SR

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


def _with(lt, **kw):
    d = dict(lt.__dict__); d.update(kw); return Lighting(**d)


def _real_ramp(base, lt, steps=12):
    """The Shading Ramp exactly as color_manager._refresh_shading_ramp builds it."""
    return SR.build_render_ramp(
        base, key_rgb=lt.key_rgb, key_i=lt.key_i, amb_rgb=lt.amb_rgb, amb_i=lt.amb_i, ground_rgb=lt.ground_rgb,
        bounce_intensity=lt.bounce_i, exposure_ev=lt.exposure_ev, ior=lt.ior, tonemap_mode=lt.tonemap,
        roughness=lt.roughness, metallic=lt.metallic, subsurface=0.0, ao_factor=lt.ao, rim_strength=lt.rim,
        steps=steps, to_p3=lt.to_p3, hue_shift_amount=0.0, hue_shift_grid_mode=2)


def test_middle_row_equals_shading_ramp_with_rim_and_p3():
    """RIM and P3 buttons: the cube's neutral row must equal the Shading Ramp for every combination."""
    worst = 0.0
    for rim in (0.0, 0.6):
        for p3 in (False, True):
            for lt in (DAY, TUNG):
                lt2 = _with(lt, rim=rim, to_p3=p3)
                for base in BASES:
                    for i, ref in enumerate(_real_ramp(base, lt2)):
                        got = cube_rgb(base, -1 + 2 * i / 11, 0.0, lt2)
                        worst = max(worst, max(abs(a - b) for a, b in zip(ref, got)))
    assert worst < 1e-9, worst


def test_rim_only_touches_the_lit_edge():
    base = BASES[0]; on, off = _with(DAY, rim=0.6), DAY
    for xn in (-1.0, -0.5, 0.0, 0.5, 0.55):                 # t <= 0.775: before the rim starts
        assert cube_rgb(base, xn, 0.0, on) == cube_rgb(base, xn, 0.0, off)
    assert cube_rgb(base, 1.0, 0.0, on) != cube_rgb(base, 1.0, 0.0, off)   # lit edge changes


def test_p3_changes_the_cube_and_widens_saturated_colours():
    import math
    base = BASES[2]                                           # saturated orange
    srgb, p3 = _with(DAY, to_p3=False), _with(DAY, to_p3=True)
    assert max(math.dist(cube_rgb(base, x, 0.0, srgb), cube_rgb(base, x, 0.0, p3)) for x in (-.5, 0, .5, 1)) > 0.01


def test_fast_render_equals_per_pixel_with_rim_and_p3():
    lt = _with(DAY, rim=0.6, to_p3=True)
    for base in BASES[:2]:
        assert per_pixel(base, lt, 24, 28) == render_bgra(base, lt, 24, 28)


def test_render_with_p3_is_still_fast():
    lt = _with(DAY, rim=0.6, to_p3=True)
    s = time.perf_counter(); render_bgra(BASES[1], lt, 64, 74); ms = (time.perf_counter() - s) * 1000
    assert ms < 250, f"P3 render too slow: {ms:.0f} ms"


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"): f()
    print("test_ldt_physical_render: PASS")
