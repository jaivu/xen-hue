#!/usr/bin/env python3
"""One-command verification for Xen-Hue standalone checks.

Runs every check than can execute OUTSIDE Krita:
  - kernel architecture audit      (scripts/audit_color_kernel.py)
  - material bias audit            (scripts/validate_material_bias.py)
  - hue journey engine unit tests  (tests/test_hue_journey_engine.py)
  - standalone sweeps/audits       (tests/multi_anchor_sweep.py,
                                    perceptual_amplitude_audit.py,
                                    reconciliation_audit.py,
                                    visual_distinctiveness_audit.py)
  - gamut solver equivalence       (tests/test_gamut_max_chroma.py, ~3 min)
  - pyflakes (best effort)         skips silently if pyflakes is absent

Exit 0 = all clean. Exit 1 = a check failed or raised.
Usage: python3 scripts/run_checks.py   (or: just test)
"""

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CHECKS = [
    ("palette state", ["python3", "tests/test_palette_state.py"]),
    ("lighting color capture", ["python3", "tests/test_lighting_color_capture.py"]),
    ("palette layout", ["python3", "tests/test_palette_workspace.py"]),
    ("lighting sources", ["python3", "tests/test_lighting_sources.py"]),
    ("shading ramp", ["python3", "tests/test_shading_ramp.py"]),
    ("slider ramp cadence", ["python3", "tests/test_ao_slider.py"]),
    ("local palette reset", ["python3", "tests/test_local_reset.py"]),
    ("ao default",       ["python3", "tests/test_ao_default.py"]),
    ("chroma audit",     ["python3", "tests/test_chroma_audit.py"]),
    ("slider audit",     ["python3", "tests/test_slider_audit.py"]),
    ("kernel audit",     ["python3", "scripts/audit_color_kernel.py"]),
    ("material bias",    ["python3", "scripts/validate_material_bias.py"]),
    ("hue journey panel", ["python3", "tests/test_hue_journey_panel.py"]),
    ("hue journey tests", ["python3", "tests/test_hue_journey_engine.py"]),
    ("multi-anchor sweep", ["python3", "tests/multi_anchor_sweep.py"]),
    ("perceptual amp",   ["python3", "tests/perceptual_amplitude_audit.py"]),
    ("reconciliation",   ["python3", "tests/reconciliation_audit.py"]),
    ("visual distinct",  ["python3", "tests/visual_distinctiveness_audit.py"]),
    ("color engine",     ["python3", "tests/test_color_engine_standalone.py"]),
    ("ldt geometry",     ["python3", "tests/test_ldt_geometry.py"]),
    ("ldt model",        ["python3", "tests/test_ldt_model.py"]),
    ("ldt physical",     ["python3", "tests/test_ldt_physical.py"]),
    ("ldt render",       ["python3", "tests/test_ldt_physical_render.py"]),
    ("ldt widget",       ["python3", "tests/test_ldt_cube_widget.py"]),
    ("hue shift modes",  ["python3", "tests/test_shading_ramp_hue_shift.py"]),
    ("smooth scroll",    ["python3", "tests/test_smooth_scroll.py"]),
    ("ring prof",        ["python3", "tests/test_ring_prof.py"]),
    ("gamut max chroma", ["python3", "tests/test_gamut_max_chroma.py"]),
]


def main():
    failed = []
    print("== Xen-Hue check runner ==")
    for name, cmd in CHECKS:
        print(f"[{name}] running...")
        try:
            r = subprocess.run(cmd, cwd=ROOT, timeout=600)
        except Exception as e:
            print(f"[{name}] ERROR: {e}")
            failed.append(name)
            continue
        if r.returncode == 0:
            print(f"[{name}] PASS")
        else:
            print(f"[{name}] FAIL (exit {r.returncode})")
            failed.append(name)

    print()
    try:
        import pyflakes  # noqa: F401
    except ImportError:
        print("[pyflakes] SKIP (not installed)")
    else:
        print("[pyflakes] running...")
        python_files = []
        for dirpath, _dirnames, filenames in os.walk(ROOT):
            if "xen_lib" in dirpath or "__pycache__" in dirpath:
                continue
            for fn in filenames:
                if fn.endswith(".py"):
                    python_files.append(os.path.join(dirpath, fn))
        r = subprocess.run(["python3", "-m", "pyflakes"] + python_files, cwd=ROOT,
                           capture_output=True, text=True)
        # Imported-but-unused and *_never_used warnings are pre-existing noise;
        # treat hard errors (syntax, undefined names) as failures.
        hard = [ln for ln in r.stdout.splitlines() if "imported but unused" not in ln
                and "never used" not in ln and "missing placeholders" not in ln]
        printed = "\n".join(hard).strip()
        if any("undefined name" in ln or "syntax" in ln.lower() for ln in hard):
            failed.append("pyflakes (undefined name)")
        if printed:
            print("[pyflakes] WARNINGS:\n" + printed)
        else:
            print("[pyflakes] PASS")

    print()
    if failed:
        print("FAILED: " + ", ".join(failed))
        sys.exit(1)
    print("ALL CHECKS PASSED")
    sys.exit(0)


if __name__ == "__main__":
    main()