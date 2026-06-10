#!/usr/bin/env python3
"""Audit color kernel architecture enforcement.

Checks:
1. No direct imports from compute/oklch.py (except color_kernel.py)
2. GLSL shader constants match kernel
3. All color math goes through color_kernel

Run: python3 scripts/audit_color_kernel.py
Exit 0 = clean, Exit 1 = violation found.
"""

import re
import sys
import os

XEN_HUE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OKLCH_PATH = os.path.join(XEN_HUE_DIR, "compute", "oklch.py")
KERNEL_PATH = os.path.join(XEN_HUE_DIR, "compute", "color_kernel.py")
COLOR_AREA_PATH = os.path.join(XEN_HUE_DIR, "ui", "components", "color_area.py")

violations = []


def check_direct_oklch_imports():
    """Rule 1: No module may import from compute/oklch.py except color_kernel.py."""
    forbidden_patterns = [
        re.compile(r"from\s+\.oklch\s+import"),
        re.compile(r"from\s+\.\.oklch\s+import"),
        re.compile(r"from\s+\.\.compute\.oklch\s+import"),
        re.compile(r"from\s+compute\.oklch\s+import"),
        re.compile(r"import\s+oklch\b"),
    ]
    exclude_files = {"oklch.py", "color_kernel.py", "__init__.py", "audit_color_kernel.py"}

    for root, dirs, files in os.walk(XEN_HUE_DIR):
        for fname in files:
            if not fname.endswith(".py") or fname in exclude_files:
                continue
            filepath = os.path.join(root, fname)
            relpath = os.path.relpath(filepath, XEN_HUE_DIR)
            with open(filepath) as f:
                for i, line in enumerate(f, 1):
                    stripped = line.strip()
                    if stripped.startswith("#"):
                        continue
                    for pat in forbidden_patterns:
                        if pat.search(line):
                            violations.append(
                                f"DIRECT IMPORT: {relpath}:{i}: {stripped}"
                            )


def check_oklch_docstring():
    """Rule 1b: oklch.py must have KERNEL-PRIVATE header."""
    with open(OKLCH_PATH) as f:
        content = f.read(200)
    if "KERNEL-PRIVATE" not in content:
        violations.append("DOCSTRING: compute/oklch.py missing KERNEL-PRIVATE header")


def check_glsl_kernel_parity():
    """Rule 2: GLSL shader must match kernel constants."""
    with open(COLOR_AREA_PATH) as f:
        color_area_src = f.read()

    # Extract GLSL fragment shader
    frag_match = re.search(r'_FRAG_SRC\s*=\s*"""(.*?)"""', color_area_src, re.DOTALL)
    if not frag_match:
        violations.append("GLSL: Cannot find _FRAG_SRC in color_area.py")
        return
    glsl = frag_match.group(1)

    # Check OKLAB→Linear RGB matrix constants (15 values)
    expected_constants = [
        ("0.3963377774", "l_ a-coeff"),
        ("0.2158037573", "l_ b-coeff"),
        ("0.1055613458", "m_ a-coeff"),
        ("0.0638541728", "m_ b-coeff"),
        ("0.0894841775", "s_ a-coeff"),
        ("1.2914855480", "s_ b-coeff"),
        ("4.0767416621", "R l-coeff"),
        ("3.3077115913", "R m-coeff"),
        ("0.2309699292", "R s-coeff"),
        ("1.2684380046", "G l-coeff"),
        ("2.6097574011", "G m-coeff"),
        ("0.3413193965", "G s-coeff"),
        ("0.0041960863", "B l-coeff"),
        ("0.7034186147", "B m-coeff"),
        ("1.7076147010", "B s-coeff"),
    ]

    for val, name in expected_constants:
        if val not in glsl:
            violations.append(f"GLSL CONSTANT MISMATCH: {name} ({val}) not found in shader")

    # Check gamma exponent matches kernel (1.0/2.4)
    if "0.4166667" in glsl:
        violations.append("GLSL GAMMA: Exponent is 0.4166667, must be 1.0/2.4 to match kernel")


def check_kernel_imports():
    """Rule 3: color_kernel.py must import from oklch.py (the gateway)."""
    with open(KERNEL_PATH) as f:
        src = f.read()
    if "from .oklch import" not in src:
        violations.append("KERNEL: color_kernel.py does not import from oklch.py")


def check_no_local_color_math():
    """Rule 1c: No local color conversion functions in UI modules."""
    ui_files = []
    for root, dirs, files in os.walk(os.path.join(XEN_HUE_DIR, "ui")):
        for fname in files:
            if fname.endswith(".py"):
                ui_files.append(os.path.join(root, fname))

    forbidden_defs = [
        "def _oklch_to_srgb",
        "def _oklab_to_linear_srgb",
        "def _srgb_gamma",
        "def _gamut_max_chroma",
        "def _rgb_to_oklch",
        "def _rgb_to_hsv",
        "def _hsv_to_oklch",
    ]

    for filepath in ui_files:
        relpath = os.path.relpath(filepath, XEN_HUE_DIR)
        with open(filepath) as f:
            for i, line in enumerate(f, 1):
                for fn in forbidden_defs:
                    if fn in line and not line.strip().startswith("#"):
                        violations.append(
                            f"LOCAL MATH: {relpath}:{i}: {line.strip()}"
                        )


def main():
    print("=" * 60)
    print("COLOR KERNEL ARCHITECTURE AUDIT")
    print("=" * 60)

    print("\n[1/5] Checking direct oklch.py imports...")
    check_direct_oklch_imports()

    print("[2/5] Checking oklch.py KERNEL-PRIVATE header...")
    check_oklch_docstring()

    print("[3/5] Checking GLSL↔kernel parity...")
    check_glsl_kernel_parity()

    print("[4/5] Checking kernel imports oklch.py...")
    check_kernel_imports()

    print("[5/5] Checking no local color math in UI modules...")
    check_no_local_color_math()

    print("\n" + "=" * 60)
    if violations:
        print(f"FAILED — {len(violations)} violation(s) found:\n")
        for v in violations:
            print(f"  ✗ {v}")
        print("\n" + "=" * 60)
        sys.exit(1)
    else:
        print("PASSED — All checks clean")
        print("=" * 60)
        sys.exit(0)


if __name__ == "__main__":
    main()
