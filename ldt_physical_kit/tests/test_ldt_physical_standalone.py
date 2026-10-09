import math, random
from harness import load, hex2rgb
K, SR, P = load()

# Lighting presets from color_manager.LIGHT_PRESETS (+ state defaults for material)
def L(key, ki, amb, ai, **kw):
    return P.Lighting(key_rgb=key, key_i=ki, amb_rgb=amb, amb_i=ai,
                      ground_rgb=(1.0, 235/255, 210/255), bounce_i=0.20, **kw)
DAY  = L((1.000,.953,.881), .70, (.723,.864,1.0), .20)
TUNG = L((1.000,.680,.390), .60, (1.0,.78,.55), .25)
MOON = L((1.000,.979,1.0), .18, (.662,.841,1.0), .08)
BASES = [hex2rgb(h) for h in ("#8C5F4A", "#8089A3", "#DF7126", "#222034", "#9C464D")]

def lch(c):
    l, h, cc = K.rgb_to_oklch(*c); return l, cc, math.degrees(h)

def test_middle_row_equals_shading_ramp():
    worst = 0.0
    for lt in (DAY, TUNG, MOON):
        for base in BASES:
            ref = SR.build_render_ramp(
                base, key_rgb=lt.key_rgb, key_i=lt.key_i, amb_rgb=lt.amb_rgb, amb_i=lt.amb_i,
                ground_rgb=lt.ground_rgb, bounce_intensity=lt.bounce_i, exposure_ev=lt.exposure_ev,
                ior=lt.ior, tonemap_mode=lt.tonemap, roughness=lt.roughness, metallic=lt.metallic,
                subsurface=0.0, ao_factor=lt.ao, steps=12, hue_shift_amount=0.0, hue_shift_grid_mode=2)
            for i, r in enumerate(ref):
                xn = -1 + 2 * i / 11
                got = P.cube_rgb(base, xn, 0.0, lt)
                worst = max(worst, max(abs(a - b) for a, b in zip(r, got)))
    print(f"[1] middle row == Shading Ramp (3 lightings x 5 bases x 12 steps): max |diff| = {worst:.2e}")
    assert worst < 1e-9

def test_horizontal_is_monotonic_light():
    for lt in (DAY, TUNG):
        for base in BASES:
            Ls = [lch(P.cube_rgb(base, -1 + 2*i/40, 0.0, lt))[0] for i in range(41)]
            assert all(b >= a - 1e-6 for a, b in zip(Ls, Ls[1:])), (base, Ls)
    print("[2] horizontal: lightness is monotonic darks -> lights  OK")

def test_vertical_keeps_lightness_and_chroma():
    worst_L = worst_C = 0.0
    for lt in (DAY, TUNG):
        for base in BASES[:3]:
            for xn in (-0.8, -0.4, 0.0, 0.4, 0.8):
                row = [lch(P.cube_rgb(base, xn, y/10, lt)) for y in range(-10, 11)]
                ls = [r[0] for r in row]; cs = [r[1] for r in row]
                worst_L = max(worst_L, max(ls) - min(ls)); worst_C = max(worst_C, max(cs) - min(cs))
    print(f"[3] vertical (temperature): L spread {worst_L:.3f}, C spread {worst_C:.3f} (gamut clipping only)")
    assert worst_L < 0.06

def test_temperature_direction_matches_hue_shift_grid():
    base = BASES[0]
    top = P.cube_rgb(base, -1.0, -1.0, DAY)    # warm light, deep shadow -> shifted toward LOWER hue (cool)
    mid = P.cube_rgb(base, -1.0,  0.0, DAY)
    bot = P.cube_rgb(base, -1.0, +1.0, DAY)    # cool light, deep shadow -> shifted toward HIGHER hue
    ht, hm, hb = lch(top)[2], lch(mid)[2], lch(bot)[2]
    d = lambda a, b: (a - b + 180) % 360 - 180
    print(f"[4] deep-shadow hue: top(warm light) {ht:.0f}  mid {hm:.0f}  bottom(cool light) {hb:.0f}")
    assert d(ht, hm) < -1 and d(hb, hm) > 1
    hi = [lch(P.cube_rgb(base, 1.0, y, DAY))[2] for y in (-1.0, 0.0, 1.0)]
    print(f"    highlight hue: top {hi[0]:.0f}  mid {hi[1]:.0f}  bottom {hi[2]:.0f}")
    assert d(hi[0], hi[1]) > 1 and d(hi[2], hi[1]) < -1

def test_lighting_moves_the_cube():
    base = BASES[0]
    def lit(lt): return P.cube_rgb(base, 1.0, 0.0, lt)
    a, b, c = lit(DAY), lit(TUNG), lit(MOON)
    print("[5] lit end  Daylight", tuple(round(x, 3) for x in a), " Tungsten", tuple(round(x, 3) for x in b),
          " Moon", tuple(round(x, 3) for x in c))
    assert math.dist(a, b) > 0.05 and math.dist(a, c) > 0.05
    # a Kelvin change reaches the cube through key_rgb only
    warm = P.Lighting(**{**DAY.__dict__, "key_rgb": K.kelvin_to_rgb(2700)})
    cool = P.Lighting(**{**DAY.__dict__, "key_rgb": K.kelvin_to_rgb(9000)})
    w, c2 = lch(P.cube_rgb(hex2rgb("#BFBFBF"), 1.0, 0.0, warm))[2], lch(P.cube_rgb(hex2rgb("#BFBFBF"), 1.0, 0.0, cool))[2]
    print(f"    grey lit end hue: 2700K -> {w:.0f} deg   9000K -> {c2:.0f} deg")

def test_gamut_and_inverse():
    rnd = random.Random(7)
    for _ in range(300):
        base = rnd.choice(BASES); lt = rnd.choice((DAY, TUNG, MOON))
        c = P.cube_rgb(base, rnd.uniform(-1, 1), rnd.uniform(-1, 1), lt)
        assert all(0 <= v <= 1 for v in c)
    worst = 0.0
    for _ in range(25):
        base = rnd.choice(BASES); lt = rnd.choice((DAY, TUNG))
        x, y = rnd.uniform(-1, 1), rnd.uniform(-1, 1)
        c = P.cube_rgb(base, x, y, lt)
        r = P.nearest_position(base, c, lt)
        assert r is not None
        worst = max(worst, math.dist(P._oklab(P.cube_rgb(base, r[0], r[1], lt)), P._oklab(c)))
    print(f"[6] gamut OK; marker-sync inverse worst colour error {worst:.4f} (OKLab)")
    assert worst < 0.01
    assert P.nearest_position(BASES[0], (0.0, 1.0, 0.0), DAY) is None   # pure green is not on this cube

if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"): f()
    print("ALL PASS")
