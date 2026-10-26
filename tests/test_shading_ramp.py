"""Standalone test for compute/shading_ramp.py (no Krita dependency).

Mirrors tests/test_hue_journey_engine.py: loads the module via importlib with a
stub `compute` package so the relative imports inside color_kernel resolve,
without pulling in the Krita-dependent `core` package.

Run with: python3 tests/test_shading_ramp.py
"""
import importlib.util
import math
import sys
import types
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT))

_pkg = types.ModuleType("compute")
_pkg.__path__ = [str(_ROOT / "compute")]
sys.modules["compute"] = _pkg

_ck_spec = importlib.util.spec_from_file_location(
    "compute.color_kernel", str(_ROOT / "compute" / "color_kernel.py"))
_ck = importlib.util.module_from_spec(_ck_spec)
sys.modules["compute.color_kernel"] = _ck
_ck_spec.loader.exec_module(_ck)

_spec = importlib.util.spec_from_file_location(
    "compute.shading_ramp", str(_ROOT / "compute" / "shading_ramp.py"))
_shading = importlib.util.module_from_spec(_spec)
sys.modules["compute.shading_ramp"] = _shading
_spec.loader.exec_module(_shading)

build_render_ramp = _shading.build_render_ramp


_PARAMS = dict(
    key_rgb=(1.0, 0.95, 0.88), key_i=1.0,
    amb_rgb=(0.15, 0.47, 1.0), amb_i=0.4,
    ground_rgb=(1.0, 0.92, 0.82), bounce_intensity=0.3,
    exposure_ev=2.32, ior=1.5, tonemap_mode="reinhard",
    roughness=0.5, metallic=0.0, subsurface=0.0, ao_factor=0.6,
)


def _lum(c):
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def test_basic():
    anchor = (0.8, 0.6, 0.2)
    ramp = build_render_ramp(anchor, **_PARAMS, steps=12)
    assert len(ramp) == 12
    for r, g, b in ramp:
        assert 0.0 <= r <= 1.0 and 0.0 <= g <= 1.0 and 0.0 <= b <= 1.0
    # Lit end (t=1) must be brighter than shadow end (t=0).
    assert _lum(ramp[-1]) > _lum(ramp[0]), "lit end should be brighter than shadow"
    print("test_basic OK")


def test_metallic_specular():
    anchor = (0.9, 0.75, 0.3)  # gold-ish
    p = dict(_PARAMS)
    p.update(metallic=1.0, roughness=0.1)
    ramp = build_render_ramp(anchor, **p, steps=12)
    assert len(ramp) == 12
    for r, g, b in ramp:
        assert 0.0 <= r <= 1.0 and 0.0 <= g <= 1.0 and 0.0 <= b <= 1.0
    print("test_metallic_specular OK")


def test_p3():
    anchor = (0.8, 0.6, 0.2)
    ramp = build_render_ramp(anchor, **_PARAMS, steps=8, to_p3=True)
    assert len(ramp) == 8
    for r, g, b in ramp:
        assert 0.0 <= r <= 1.0 and 0.0 <= g <= 1.0 and 0.0 <= b <= 1.0
    print("test_p3 OK")


def test_rim():
    anchor = (0.8, 0.6, 0.2)
    base = build_render_ramp(anchor, **_PARAMS, steps=12, rim_strength=0.0)
    p = dict(_PARAMS)
    rim = build_render_ramp(anchor, **p, steps=12, rim_strength=0.6)
    # Rim must not darken the lit edge.
    assert sum(rim[-1]) >= sum(base[-1]) - 1e-6
    print("test_rim OK")


def _oklab_l(c):
    return _ck.rgb_to_oklch(*c)[0]


_HIGH_EV = dict(
    key_rgb=(1.0, 0.95, 0.88), key_i=1.0,
    amb_rgb=(0.35, 0.5, 0.9), amb_i=0.03,
    ground_rgb=(0.0, 0.0, 0.0), bounce_intensity=0.0,
    exposure_ev=2.32, ior=1.5, tonemap_mode="aces",
    roughness=0.5, metallic=0.0, subsurface=0.0, ao_factor=1.0,
)


def test_default_unchanged():
    """New options are opt-in: default output must equal passing them as False."""
    anchor = (0.75, 0.12, 0.10)
    a = build_render_ramp(anchor, **_HIGH_EV, steps=12)
    b = build_render_ramp(anchor, **_HIGH_EV, steps=12,
                          equal_lightness_steps=False, subsurface_warmth=False)
    assert a == b
    print("test_default_unchanged OK")


def test_equal_lightness_steps():
    anchor = (0.75, 0.12, 0.10)
    lin = build_render_ramp(anchor, **_HIGH_EV, steps=12)
    eq = build_render_ramp(anchor, **_HIGH_EV, steps=12, equal_lightness_steps=True)
    # Endpoints unchanged.
    for x, y in zip(lin[0], eq[0]):
        assert abs(x - y) < 1e-9
    for x, y in zip(lin[-1], eq[-1]):
        assert abs(x - y) < 1e-9
    ls = [_oklab_l(c) for c in eq]
    gaps = [b - a for a, b in zip(ls, ls[1:])]
    assert min(gaps) > 0.0, "lightness must increase every step"
    assert max(gaps) - min(gaps) < 0.01, "steps should be evenly spaced in lightness"
    # The linear ramp has a cliff at the terminator; the new one must be far smaller.
    lin_gaps = [b - a for a, b in zip(*(lambda l: (l, l[1:]))([_oklab_l(c) for c in lin]))]
    assert max(gaps) < 0.5 * max(lin_gaps)
    print("test_equal_lightness_steps OK")


def test_reinhard_lum_plateau_fixed():
    anchor = (0.75, 0.12, 0.10)
    kw = dict(_HIGH_EV, tonemap_mode="reinhard_lum", key_rgb=_ck.kelvin_to_rgb(5500))
    lin = build_render_ramp(anchor, **kw, steps=12)
    eq = build_render_ramp(anchor, **kw, steps=12, equal_lightness_steps=True)
    def stuck(ramp):  # steps indistinguishable in lightness from the top step
        top = _oklab_l(ramp[-1])
        return sum(1 for c in ramp if top - _oklab_l(c) < 0.005)

    assert stuck(lin) >= 5, "baseline has a highlight plateau"
    assert stuck(eq) <= 2, "equal-lightness spacing removes the plateau"
    print("test_reinhard_lum_plateau_fixed OK")


def test_equal_lightness_degenerate():
    black = build_render_ramp((0.5, 0.5, 0.5), **dict(_HIGH_EV, key_i=0.0, amb_i=0.0),
                              steps=8, equal_lightness_steps=True)
    assert len(black) == 8 and all(max(c) < 1e-6 for c in black)
    print("test_equal_lightness_degenerate OK")


def test_subsurface_warmth():
    anchor = (0.80, 0.45, 0.35)      # saturated enough to qualify
    base = build_render_ramp(anchor, **dict(_HIGH_EV, subsurface=0.8), steps=12)
    # Off by default: subsurface alone must not change the ramp.
    assert base == build_render_ramp(anchor, **dict(_HIGH_EV, subsurface=0.0), steps=12)
    sss = build_render_ramp(anchor, **dict(_HIGH_EV, subsurface=0.8), steps=12,
                            subsurface_warmth=True)
    assert sss[0] != base[0], "shadow end should change"
    assert sss[-1] == base[-1], "lit end must be untouched"
    assert sss[0][0] / max(sss[0][2], 1e-6) > base[0][0] / max(base[0][2], 1e-6), "warmer shadow"
    gray = (0.5, 0.5, 0.5)
    g0 = build_render_ramp(gray, **dict(_HIGH_EV, subsurface=0.8), steps=12)
    g1 = build_render_ramp(gray, **dict(_HIGH_EV, subsurface=0.8), steps=12, subsurface_warmth=True)
    assert g0 == g1, "neutral colours are exempt, like ColorEngine"
    print("test_subsurface_warmth OK")


if __name__ == "__main__":
    test_basic()
    test_metallic_specular()
    test_p3()
    test_rim()
    test_default_unchanged()
    test_equal_lightness_steps()
    test_reinhard_lum_plateau_fixed()
    test_equal_lightness_degenerate()
    test_subsurface_warmth()
    print("ALL SHADING RAMP TESTS PASSED")
