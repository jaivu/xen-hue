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


if __name__ == "__main__":
    test_basic()
    test_metallic_specular()
    test_p3()
    test_rim()
    print("ALL SHADING RAMP TESTS PASSED")
