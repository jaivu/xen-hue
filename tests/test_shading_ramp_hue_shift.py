"""Hue Shift Grid mode buttons (sun / neutral / moon) must visibly change the Shading Ramp shadows."""
import math, os, sys, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
pkg = types.ModuleType("xhpkg"); pkg.__path__ = [ROOT]; sys.modules["xhpkg"] = pkg
comp = types.ModuleType("xhpkg.compute"); comp.__path__ = [os.path.join(ROOT, "compute")]
sys.modules["xhpkg.compute"] = comp
from xhpkg.compute import color_kernel as K, shading_ramp as SR

LT = dict(key_rgb=(1, .953, .881), key_i=.70, amb_rgb=(.723, .864, 1), amb_i=.20, ground_rgb=(1, .9216, .8235),
          bounce_intensity=.20, exposure_ev=2.32, ior=1.5, tonemap_mode="reinhard", roughness=.5, metallic=0.0,
          subsurface=0.0, ao_factor=1.0, steps=12)
BASES = {"rose": (.612, .275, .302), "brown": (.549, .373, .290), "bluegrey": (.502, .537, .639), "orange": (.875, .443, .149)}


def ramp(base, mode, amount=0.35):
    return SR.build_render_ramp(base, hue_shift_amount=amount, hue_shift_grid_mode=mode, **LT)


def lab(c):
    L, H, C = K.rgb_to_oklch(*c); return (L, C * math.cos(H), C * math.sin(H))


def hue(c): return math.degrees(K.rgb_to_oklch(*c)[1]) % 360.0
def wrap(d): return (d + 180) % 360 - 180


def test_hue_shift_rgb_is_a_pure_rotation():
    for base in BASES.values():
        assert max(abs(a - b) for a, b in zip(SR._hue_shift_rgb(base, 0.0), base)) < 1e-6
        L0, _, C0 = K.rgb_to_oklch(*base); shifted = SR._hue_shift_rgb(base, 20.0)
        L1, H1, C1 = K.rgb_to_oklch(*shifted)
        assert abs(L1 - L0) < .01 and abs(C1 - C0) < .03 and abs(wrap(math.degrees(H1) - hue(base) - 20)) < 1.0


def test_neutral_mode_is_no_shift():
    for base in BASES.values():
        assert ramp(base, 2) == ramp(base, 1, amount=0.0) == ramp(base, 3, amount=0.0)


def test_sun_and_moon_shift_shadows_in_opposite_directions_and_leave_the_lit_end_alone():
    for base in BASES.values():
        sun, neu, moon = ramp(base, 1), ramp(base, 2), ramp(base, 3)
        assert wrap(hue(sun[0]) - hue(neu[0])) < 0 < wrap(hue(moon[0]) - hue(neu[0]))   # sun = cool, moon = warm
        assert sun[-1] == neu[-1] == moon[-1]                                           # highlights untouched


def test_default_strength_preserves_requested_rotation():
    """Default .35 strength rotates by 21 degrees; perceptual distance depends
    on the available shadow chroma (colored ambient can cancel local chroma)."""
    for name, base in BASES.items():
        shifted, neutral = ramp(base, 1), ramp(base, 2)
        rotation = wrap(hue(shifted[0]) - hue(neutral[0]))
        assert abs(rotation + 21.0) < .1, (name, rotation)
        d = max(math.dist(lab(a), lab(b)) for a, b in zip(shifted, neutral))
        assert d > 0.001, (name, d)
        strong = max(math.dist(lab(a), lab(b)) for a, b in zip(ramp(base, 1, 1.0), neutral))
        assert strong > d, (name, d, strong)


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"): f()
    print("test_shading_ramp_hue_shift: PASS")
