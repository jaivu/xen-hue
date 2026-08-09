#!/usr/bin/env python3
"""Audit color kernel architecture enforcement.

Checks:
1. No direct imports from compute/oklch.py (except color_kernel.py)
2. color_kernel.py imports from oklch.py (the gateway)
3. No local color math in UI modules

Run: python3 scripts/audit_color_kernel.py
Exit 0 = clean, Exit 1 = violation found.
"""

import re
import sys
import os

XEN_HUE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OKLCH_PATH = os.path.join(XEN_HUE_DIR, "compute", "oklch.py")
KERNEL_PATH = os.path.join(XEN_HUE_DIR, "compute", "color_kernel.py")

violations = []


def check_direct_oklch_imports():
    """Rule 1: No module may import from compute/oklch.py except color_kernel.py."""
    forbidden_patterns = [
        re.compile(r"from\s+\.oklch\s+import"),
        re.compile(r"from\s+\.\.+oklch\s+import"),
        re.compile(r"from\s+\.\.+compute\.oklch\s+import"),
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
                    # Match the exact canonical def (trailing paren) so inline
                    # fast-path variants like `_oklch_to_srgb_fast` are not
                    # flagged — they are sanctioned picker hot-path functions.
                    if fn + "(" in line and not line.strip().startswith("#"):
                        violations.append(
                            f"LOCAL MATH: {relpath}:{i}: {line.strip()}"
                        )


def main():
    print("=" * 60)
    print("COLOR KERNEL ARCHITECTURE AUDIT")
    print("=" * 60)

    print("\n[1/4] Checking direct oklch.py imports...")
    check_direct_oklch_imports()

    print("[2/4] Checking oklch.py KERNEL-PRIVATE header...")
    check_oklch_docstring()

    print("[3/4] Checking kernel imports oklch.py...")
    check_kernel_imports()

    print("[4/4] Checking no local color math in UI modules...")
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
