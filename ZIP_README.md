# Xen-Hue: Hue Journey startup fix plus all seven previous fixes

Base source commit: b9efb123a62515dfbcae2710d0fd4348e19028d0 (ldt-cube).
Contains the full source, the latest smooth-scroll feature, all seven previously
validated bug fixes, and the new Hue Journey controls and regression tests.

Hue Journey:
- A visible 16-step palette follows the active local color and material settings.
- Pick independent Highlight, Shadow and Bounce target colors, then raise their
  strength above 0% to apply them. Shadow also influences the deep shadow.
- Preserve Value is enabled by default: it preserves the existing journey's
  OKLab lightness curve while changing hue and chroma. Disable it to include
  target lightness. The local anchor is unchanged.
- Click palette swatches to set Krita foreground. Settings are persisted and
  Reset restores zero target influence.
- Targets affect the Hue Journey palette; the physical ramp and cube retain
  their existing lighting model.

Startup fix:
The panel no longer passes preserve_value or target color constructor arguments
into an older HueJourneyParams dataclass. It uses the shared target-color helper
after generating the baseline journey; all target controls remain active.
A real Qt regression test reproduces the old-schema crash and verifies the fix.

Updating your existing plugin:
1. Fully quit Krita before updating (closing only the dock is not enough).
2. Copy ALL contents of this archive's xen-hue folder into the installed
   pykrita/xen_hue folder, replacing source files. Include the new
   compute/hue_journey_targets.py file.
3. Retain your existing compatible lib_xen.so; no Rust rebuild is required for
   this Python-only startup fix.
4. Reopen Krita. A full restart clears loaded Python modules.

Previous fixes included:
1. Correct Linux library copy paths (lib_zen.so -> lib_xen.so).
2. Working HSV fallback when the native extension cannot load.
3. Atmospheric Depth in shadow/bounce, engine cache and UI refresh signatures.
4. Shared shadow hue-shift calculation between the physical cube and ramp.
5. Preserve scroll routing across dock close/reopen; cancel grabs and inertia.
6. Preserve native dock title-bar mouse handling.
7. Prefer precise trackpad pixel deltas over angle deltas.

This is a SOURCE ZIP, not a prebuilt Krita installer. Native .so/.dll/.pyd binaries
are excluded because they depend on the OS and Krita's Python version. Rust source
is unchanged. The new functionality is implemented in Python.

Build and installation:
- Extract this ZIP and read README.md for platform instructions.
- Linux: install Rust and just if needed, then run just distribute.
- Set PYO3_PYTHON to the interpreter matching Krita's Python version as needed.

Validation:
All 16 standalone checks passed with Python 3.9.25/PyQt5 5.15.11, including 27
Hue Journey engine tests and nine offscreen Qt panel tests. Settings/coordinator
wiring was checked with a synthetic Krita boundary. Live Krita integration was
not run; a Krita host is not available here. Optional pyflakes is not installed.
Previously verified native build results remain applicable: Rust inputs and
justfile have not changed since that verification.

Git metadata, build output, caches and native binaries are excluded.
