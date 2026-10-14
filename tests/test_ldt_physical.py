"""Physical LDT cube (Qt-free, runs as a script): front faces == Shading Ramp x desaturation,
top face == key-light temperature sweep at constant lightness."""
import math, os, random, sys, time, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
pkg = types.ModuleType("xhpkg"); pkg.__path__ = [ROOT]; sys.modules["xhpkg"] = pkg
comp = types.ModuleType("xhpkg.compute"); comp.__path__ = [os.path.join(ROOT, "compute")]
sys.modules["xhpkg.compute"] = comp
from xhpkg import geometry as G
from xhpkg.compute import color_kernel as K, ldt_physical as P, shading_ramp as SR

Lighting = P.Lighting
GROUND = (1.0, 235 / 255, 210 / 255)
DAY = Lighting(key_rgb=(1, .953, .881), key_i=.70, amb_rgb=(.723, .864, 1), amb_i=.20, ground_rgb=GROUND, bounce_i=.20)
TUNG = Lighting(key_rgb=(1, .68, .39), key_i=.60, amb_rgb=(1, .78, .55), amb_i=.25, ground_rgb=GROUND, bounce_i=.20)
MOON = Lighting(key_rgb=(1, .979, 1), key_i=.18, amb_rgb=(.662, .841, 1), amb_i=.08, ground_rgb=GROUND, bounce_i=.20)
BASES = [tuple(int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)) for h in ("#8C5F4A", "#8089A3", "#DF7126", "#9C464D")]


def lch(c):
    L, H, C = K.rgb_to_oklch(*c); return L, C, math.degrees(H) % 360.0


def real_ramp(base, lt, steps=12):
    return SR.build_render_ramp(
        base, key_rgb=lt.key_rgb, key_i=lt.key_i, amb_rgb=lt.amb_rgb, amb_i=lt.amb_i, ground_rgb=lt.ground_rgb,
        bounce_intensity=lt.bounce_i, exposure_ev=lt.exposure_ev, ior=lt.ior, tonemap_mode=lt.tonemap,
        roughness=lt.roughness, metallic=lt.metallic, subsurface=0.0, ao_factor=lt.ao, rim_strength=lt.rim,
        steps=steps, to_p3=lt.to_p3, hue_shift_amount=0.0, hue_shift_grid_mode=2)


def test_top_edge_of_the_front_faces_equals_the_shading_ramp():
    worst = 0.0
    for lt in (DAY, TUNG, MOON):
        for base in BASES:
            for i, ref in enumerate(real_ramp(base, lt)):
                got = P.cube_rgb(base, *G.front_unit(-1 + 2 * i / 11, 0.0), lt)
                worst = max(worst, max(abs(a - b) for a, b in zip(ref, got)))
    assert worst < 1e-9, worst


def test_lightness_is_monotonic_from_darks_to_lights():
    for lt in (DAY, TUNG):
        for base in BASES:
            Ls = [lch(P.cube_rgb(base, *G.front_unit(-1 + 2 * i / 40, 0.0), lt))[0] for i in range(41)]
            assert all(b >= a - 1e-6 for a, b in zip(Ls, Ls[1:]))


def test_vertical_axis_is_saturation_bottom_edge_is_the_lit_grey_ramp():
    saturated = [b for b in BASES if K.rgb_to_oklch(*b)[2] > 0.05]
    assert len(saturated) >= 3
    for base in saturated:
        # This axis desaturates the albedo BEFORE lighting. With colored fill,
        # complementary hues can cancel and then return as the local becomes
        # gray, so the rendered chroma is not required to be monotonic.
        locals_ = [P.desaturate(base, r / 8) for r in range(9)]
        local_cs = [lch(c)[1] for c in locals_]
        assert all(b <= a + 1e-6 for a, b in zip(local_cs, local_cs[1:]))
        assert local_cs[-1] < 1e-6
        for lt in (DAY, TUNG, MOON):
            for xn in (-0.6, 0.0, 0.7):
                bottom = P.cube_rgb(base, *G.front_unit(xn, 1.0), lt)
                expected = P.ramp_rgb(locals_[-1], (xn + 1) / 2, lt)
                assert max(abs(a-b) for a, b in zip(bottom, expected)) < 1e-9
        # Under neutral light, rendered chroma must decrease as well.
        white = Lighting((1, 1, 1), .7, (1, 1, 1), .2, (0, 0, 0), 0)
        for xn in (-0.6, 0.0, 0.7):
            cs = [lch(P.cube_rgb(base, *G.front_unit(xn, r / 8), white))[1] for r in range(9)]
            assert all(b <= a + .003 for a, b in zip(cs, cs[1:])), (xn, cs)
    # under neutral-ish light the bottom edge is a grey ramp; a warm light tints it (physics, not a bug)
    assert lch(P.cube_rgb(BASES[2], *G.front_unit(0.0, 1.0), MOON))[1] < 0.02
    assert lch(P.cube_rgb(BASES[2], *G.front_unit(0.0, 1.0), TUNG))[1] > lch(P.cube_rgb(BASES[2], *G.front_unit(0.0, 1.0), MOON))[1]


def test_no_seam_between_the_front_faces():
    for lt in (DAY, TUNG):
        for r in (0.0, 0.5, 1.0):
            a = P.cube_rgb(BASES[0], *G.front_unit(-1e-7, r), lt); b = P.cube_rgb(BASES[0], *G.front_unit(1e-7, r), lt)
            assert max(abs(x - y) for x, y in zip(a, b)) < 1e-4


def test_top_face_is_a_constant_lightness_temperature_sweep():
    for lt in (DAY, TUNG):
        for base in BASES:
            cols = [P.cube_rgb(base, *G.cube_to_unit(0.5, q, 0.0), lt) for q in (0.05, 0.25, 0.5, 0.75, 0.95)]
            Ls = [lch(c)[0] for c in cols]
            assert max(Ls) - min(Ls) < 0.01, Ls                                        # only temperature changes
            warm, cool = cols[0], cols[-1]
            assert warm[0] - warm[2] > cool[0] - cool[2] + 0.02                        # warm end redder than cool end
            # independent of the other top-face axis (p)
            same_q = [P.cube_rgb(base, *G.cube_to_unit(p, 0.4, 0.0), lt) for p in (0.05, 0.5, 0.95)]
            assert max(max(abs(a - b) for a, b in zip(same_q[0], c)) for c in same_q) < 1e-9


def _slider(k, base_lt=DAY):
    """What the Temp (K) slider does: it sets the key light colour AND the current temperature."""
    return Lighting(**{**base_lt.__dict__, "key_rgb": tuple(K.kelvin_to_rgb(k)), "temp_k": float(k)})


def test_top_face_middle_is_exactly_the_current_lighting():
    """q = 0.5 is the scene lighting itself, even when the key colour comes from a preset / custom pick."""
    for lt in (DAY, TUNG, MOON, _slider(2700), _slider(9000)):
        for base in BASES:
            mid = P.cube_rgb(base, *G.cube_to_unit(0.5, 0.5, 0.0), lt)
            ref = tuple(max(0.0, min(1.0, c)) for c in P.ramp_rgb(base, P.T_TOP, lt))
            assert max(abs(a - b) for a, b in zip(mid, ref)) < 1e-5


def test_top_face_sweep_follows_the_temp_slider_and_stays_warm_to_cool():
    base = BASES[0]; mids = []
    for k in (2700, 5500, 9000):
        lt = _slider(k)
        warm, mid, cool = (P.cube_rgb(base, *G.cube_to_unit(0.5, q, 0.0), lt) for q in (0.05, 0.5, 0.95))
        mids.append(mid)
        assert warm[0] - warm[2] > cool[0] - cool[2] + 0.02            # warm end is redder at EVERY temperature
        assert math.dist(warm, cool) > 0.04                            # and the sweep is clearly visible
    assert math.dist(mids[0], mids[1]) > 0.03 and math.dist(mids[1], mids[2]) > 0.01    # the slider moves it


def test_kelvin_at_is_centred_monotonic_and_clamped():
    for k in (2000, 2700, 5500, 7000, 10000):
        assert abs(P.kelvin_at(0.5, k) - k) < 1e-6
        ks = [P.kelvin_at(q / 8, k) for q in range(9)]
        assert all(b >= a - 1e-9 for a, b in zip(ks, ks[1:]))        # warm -> cool (a plateau is allowed where K_MAX clamps)
        assert ks[0] < ks[4] and ks[4] < ks[8]                         # and it really sweeps
        assert P.K_MIN - 1e-6 <= P.kelvin_at(0.0, k) and P.kelvin_at(1.0, k) <= P.K_MAX + 1e-6


def test_lighting_moves_the_front_faces():
    base = BASES[0]
    a, b, c = (P.cube_rgb(base, *G.front_unit(1.0, 0.0), lt) for lt in (DAY, TUNG, MOON))
    assert math.dist(a, b) > 0.05 and math.dist(a, c) > 0.05


def test_gamut_and_marker_inverse():
    rnd = random.Random(7); n = 0
    while n < 300:
        xn, yn = rnd.uniform(-1, 1), rnd.uniform(G.UNIT_Y_MIN, G.UNIT_Y_MAX)
        if not G.contains_unit(xn, yn): continue
        n += 1
        assert all(0 <= v <= 1 for v in P.cube_rgb(rnd.choice(BASES), xn, yn, rnd.choice((DAY, TUNG, MOON))))
    worst = 0.0
    for _ in range(20):
        base, lt = rnd.choice(BASES), rnd.choice((DAY, TUNG))
        while True:
            x, y = rnd.uniform(-1, 1), rnd.uniform(G.UNIT_Y_MIN, G.UNIT_Y_MAX)
            if G.contains_unit(x, y): break
        c = P.cube_rgb(base, x, y, lt); pos = P.nearest_position(base, c, lt)
        assert pos is not None
        worst = max(worst, math.dist(P._oklab(P.cube_rgb(base, pos[0], pos[1], lt)), P._oklab(c)))
    assert worst < 0.01, worst
    assert P.nearest_position(BASES[0], (0.0, 1.0, 0.0), DAY) is None                  # pure green is not on this cube


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"): f()
    print("test_ldt_physical: PASS")
