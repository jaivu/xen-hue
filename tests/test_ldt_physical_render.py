"""compute.ldt_physical.render_bgra, RIM / P3 and speed (Qt-free, runs as a script)."""
import math, os, sys, time, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
pkg = types.ModuleType("xhpkg"); pkg.__path__ = [ROOT]; sys.modules["xhpkg"] = pkg
comp = types.ModuleType("xhpkg.compute"); comp.__path__ = [os.path.join(ROOT, "compute")]
sys.modules["xhpkg.compute"] = comp
from xhpkg import geometry as G
from xhpkg.compute import ldt_physical as P, shading_ramp as SR

Lighting, cube_rgb, render_bgra = P.Lighting, P.cube_rgb, P.render_bgra
DAY = Lighting(key_rgb=(1, .953, .881), key_i=.7, amb_rgb=(.723, .864, 1), amb_i=.2, ground_rgb=(1, .9216, .8235), bounce_i=.2)
TUNG = Lighting(key_rgb=(1, .68, .39), key_i=.6, amb_rgb=(1, .78, .55), amb_i=.25, ground_rgb=(1, .9216, .8235), bounce_i=.2)
BASES = [(.55, .37, .29), (.50, .54, .64), (.87, .44, .15), (.13, .12, .20)]


def _with(lt, **kw):
    d = dict(lt.__dict__); d.update(kw); return Lighting(**d)


def _real_ramp(base, lt, steps=12):
    return SR.build_render_ramp(
        base, key_rgb=lt.key_rgb, key_i=lt.key_i, amb_rgb=lt.amb_rgb, amb_i=lt.amb_i, ground_rgb=lt.ground_rgb,
        bounce_intensity=lt.bounce_i, exposure_ev=lt.exposure_ev, ior=lt.ior, tonemap_mode=lt.tonemap,
        roughness=lt.roughness, metallic=lt.metallic, subsurface=lt.subsurface, ao_factor=lt.ao, rim_strength=lt.rim,
        steps=steps, to_p3=lt.to_p3, atmospheric_depth=lt.depth, temp_k=lt.temp_k,
        hue_shift_amount=lt.hue_shift_amount, hue_shift_grid_mode=lt.hue_shift_grid_mode,
        equal_lightness_steps=lt.equal_lightness_steps, subsurface_warmth=lt.subsurface_warmth)


def exact(base, lt, nx, ny):
    buf = bytearray(nx * ny * 4)
    for iy in range(ny):
        y0 = G.UNIT_Y_MIN + (G.UNIT_Y_MAX - G.UNIT_Y_MIN) * (iy + .5) / ny
        for ix in range(nx):
            x, y = G.clamp_unit(-1 + 2 * (ix + .5) / nx, y0)
            r, g, b = [int(max(0., min(1., c)) * 255) for c in cube_rgb(base, x, y, lt)]
            o = (iy * nx + ix) * 4; buf[o:o + 4] = bytes((b, g, r, 255))
    return buf


def test_top_edge_equals_shading_ramp_with_rim_and_p3():
    """RIM and P3 buttons: the cube's top edge must equal the Shading Ramp for every combination."""
    worst = 0.0
    for rim in (0.0, 0.6):
        for p3 in (False, True):
            for lt in (DAY, TUNG):
                lt2 = _with(lt, rim=rim, to_p3=p3)
                for base in BASES:
                    for i, ref in enumerate(_real_ramp(base, lt2)):
                        got = cube_rgb(base, *G.front_unit(-1 + 2 * i / 11, 0.0), lt2)
                        worst = max(worst, max(abs(a - b) for a, b in zip(ref, got)))
    assert worst < 1e-9, worst


def test_shadow_modes_match_ramp_and_invalidate_render_cache():
    for temp in (2700.0, 5500.0, 9000.0):
        for amount in (0.0, 0.35, 1.0):
            images = []
            for mode in (0, 1, 2, 3):
                lt = _with(DAY, temp_k=temp, hue_shift_amount=amount, hue_shift_grid_mode=mode,
                           rim=0.6, to_p3=True)
                for base in BASES:
                    for i, ref in enumerate(_real_ramp(base, lt)):
                        got = cube_rgb(base, *G.front_unit(-1 + 2 * i / 11, 0.0), lt)
                        assert max(abs(a - b) for a, b in zip(ref, got)) < 1e-9
                images.append(render_bgra(BASES[0], lt, 16, 14))
            if amount > 0.0:
                assert images[1] != images[2] != images[3]
            else:
                assert all(img == images[0] for img in images)


OPTION_BASES = ((.90, .05, .05), (.95, .45, .02), (.50, .50, .50))   # red, orange, neutral grey


def test_equal_lightness_and_subsurface_options_mirror_the_ramp():
    """Equal-L / SSS buttons: the cube must sample exactly where the ramp puts each step."""
    for tonemap in ("aces", "reinhard_lum"):
        off = {base: _real_ramp(base, _with(DAY, tonemap=tonemap, subsurface=0.8)) for base in OPTION_BASES}
        for equal_l, warm_sss in ((True, False), (False, True), (True, True)):
            lt = _with(DAY, tonemap=tonemap, subsurface=0.8,
                       equal_lightness_steps=equal_l, subsurface_warmth=warm_sss)
            for base in OPTION_BASES:
                ref = _real_ramp(base, lt, steps=12)
                assert len(ref) == 12
                for i, want in enumerate(ref):
                    got = P.ramp_rgb(base, i / 11, lt)
                    err = max(abs(a - b) for a, b in zip(want, got))
                    assert err < 1e-6, (tonemap, equal_l, warm_sss, base, i, err)
                moved = max(max(abs(a - b) for a, b in zip(x, y)) for x, y in zip(off[base], ref))
                if equal_l and not warm_sss:
                    assert moved > 1e-3, "Equal L must move the ramp, not just relabel it"
                if warm_sss and not equal_l:
                    if max(base) - min(base) < 1e-6:
                        assert moved == 0.0, "neutral colours are exempt, like the ramp"
                    else:
                        assert moved > 1e-3, "SSS must warm the shadow side"


def test_rim_only_touches_the_lit_edge():
    base = BASES[0]; on = _with(DAY, rim=0.6)
    for xn in (-1.0, -0.5, 0.0, 0.5, 0.55):                 # t <= 0.775: before the rim starts
        u = G.front_unit(xn, 0.0)
        assert cube_rgb(base, *u, on) == cube_rgb(base, *u, DAY)
    assert cube_rgb(base, *G.front_unit(1.0, 0.0), on) != cube_rgb(base, *G.front_unit(1.0, 0.0), DAY)


def test_p3_changes_the_cube_and_widens_saturated_colours():
    base = BASES[2]; srgb, p3 = _with(DAY, to_p3=False), _with(DAY, to_p3=True)
    assert max(math.dist(cube_rgb(base, *G.front_unit(x, 0.0), srgb), cube_rgb(base, *G.front_unit(x, 0.0), p3))
               for x in (-.5, 0, .5, 1)) > 0.01


def test_fast_render_matches_exact_within_interpolation_error():
    worst = 0
    for lt in (DAY, _with(TUNG, rim=0.6, to_p3=True),
               _with(DAY, temp_k=2700.0, hue_shift_amount=1.0, hue_shift_grid_mode=1)):
        for base in BASES[:3]:
            a, b = render_bgra(base, lt, 36, 32), exact(base, lt, 36, 32)
            worst = max(worst, max(abs(x - y) for x, y in zip(a, b)))
    assert worst <= 8, f"interpolated render is {worst}/255 away from the exact field"


def test_render_is_fast_with_and_without_p3():
    for lt, budget in ((DAY, 250), (_with(DAY, rim=0.6, to_p3=True), 350)):
        P._ramp_cached.cache_clear()
        s = time.perf_counter(); render_bgra(BASES[0], lt, 80, 71); ms = (time.perf_counter() - s) * 1000
        assert ms < budget, f"cold physical render too slow: {ms:.0f} ms (budget {budget})"


def test_p3_widening_is_fast():
    s = time.perf_counter()
    for _ in range(100): SR.srgb_to_p3_widened((.55, .37, .29))
    per_call = (time.perf_counter() - s) * 10      # ms per call
    assert per_call < 0.5, f"P3 widening {per_call:.2f} ms/call (was 1.3 ms with NumPy)"


def test_sss_neutral_fade_matches_the_ramp_across_the_gate_band():
    """The neutral gate is a smoothstep (hsv s 0.10..0.14), not a switch at 0.12. The cube must use
    the same weight as the ramp, otherwise near-grey anchors (s 0.10-0.14) differ by several 8-bit
    levels between the cube and the Shading Ramp when the SSS button is on."""
    for eq in (False, True):
        lt = _with(DAY, subsurface=0.6, subsurface_warmth=True, equal_lightness_steps=eq)
        for k in range(0, 17):                       # s = 0.08 .. 0.16 in 0.005 steps, plus a saturated one
            sat = 0.08 + 0.005 * k
            base = (0.55, 0.55 * (1.0 - sat), 0.55 * (1.0 - sat))
            ramp = _real_ramp(base, lt, 12)
            for i in range(12):
                cube = P.ramp_rgb(base, i / 11.0, lt)
                err = max(abs(a - b) for a, b in zip(cube, ramp[i]))
                assert err < 1e-6, f"cube != ramp at hsv s={sat:.3f} step {i} eq={eq}: {err * 255:.2f}/255"
    # anchors well inside both regimes still behave as before: grey untouched, saturated lifted
    grey = (0.5, 0.49, 0.5)
    lt = _with(DAY, subsurface=0.6, subsurface_warmth=True)
    off = _with(DAY, subsurface=0.6, subsurface_warmth=False)
    assert P.ramp_rgb(grey, 0.0, lt) == P.ramp_rgb(grey, 0.0, off)
    sat = (0.6, 0.3, 0.3)
    assert P.ramp_rgb(sat, 0.0, lt) != P.ramp_rgb(sat, 0.0, off)


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"): f()
    print("test_ldt_physical_render: PASS")
