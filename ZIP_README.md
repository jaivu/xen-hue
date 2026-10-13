# Xen-Hue: latest commit plus all seven bug fixes

Base: b9efb123a62515dfbcae2710d0fd4348e19028d0 on ldt-cube.
This archive contains the full repository source, including the new smooth-scroll
feature, all four earlier fixes, all three new scrolling fixes, and regression tests.

Earlier fixes:
1. Correct Linux native-library copy paths (lib_zen.so -> lib_xen.so).
2. Working Python HSV fallback when the native extension cannot load.
3. Atmospheric Depth applied to shadow/bounce, with cache and UI refresh updates.
4. Shared shadow hue-shift calculation for the shading ramp and physical cube.

New scrolling fixes:
5. Keep scroll routing when the dock is closed and reopened; cancel active mouse
   grabs, animations and inertia on close.
6. Preserve native dock title-bar mouse handling.
7. Prefer precise trackpad pixel deltas when both pixel and angle deltas exist.

This is a source archive, not a prebuilt Krita installer. Native binaries are omitted
because they depend on the operating system and the Python version used by Krita.
Rust source code is unchanged.

Build:
- Extract this ZIP.
- Install Rust and just if needed.
- On Linux, run just distribute from this directory.
- Set PYO3_PYTHON to the interpreter matching Krita's Python version if necessary.
- See README.md for platform-specific build and installation guidance.

Checks: python3 scripts/run_checks.py
All 15 standalone checks passed on Python 3.9.25/PyQt5 5.15.11, including real
offscreen Qt dock lifecycle, title-bar routing and trackpad regression checks.
Linux debug/release build and native import results are reused from the earlier
verification: the Rust source, manifests, lockfile and corrected justfile are unchanged.
Live Krita integration was not run. Optional pyflakes was not installed.

Git history, local build output, caches and native binaries are excluded.
