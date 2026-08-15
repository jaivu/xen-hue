"""Lightweight debug instrumentation — zero overhead when disabled.

Centralises the ad-hoc `~/xen_hue_shift_debug.log` writes used in the UI so
swallowed exceptions stop hiding silently. Two levels of detail:

  debug_log(tag, *parts)   — ALWAYS appends one line to the debug log. Cheap
                             and infrequent; use for user-action breadcrumbs
                             (e.g. local chip clicked, binding restored).
  safe_call(fn, tag, ...)  — calls fn(...) and swallows exceptions, but when
                             XENHUE_DEBUG=1 it appends the full traceback to
                             the debug log under `tag`. Perfect drop-in for
                             `try: ... except Exception: pass` hot paths.

Enable tracebacks per-session with `export XENHUE_DEBUG=1` (or set the var
inside Krita's Python before the plugin loads). Never raises.
"""

import os
import traceback

_DEBUG_LOG = os.path.expanduser("~/xen_hue_shift_debug.log")


def dbg_enabled() -> bool:
    return os.environ.get("XENHUE_DEBUG", "") == "1"


def debug_log(tag, *parts):
    """Append one line to the debug log. Never raises."""
    try:
        with open(_DEBUG_LOG, "a") as f:
            f.write(" ".join([tag] + [str(p) for p in parts]) + "\n")
    except Exception:
        pass


def safe_call(fn, tag, *args, **kwargs):
    """Call fn(*args, **kwargs) and swallow exceptions.

    With XENHUE_DEBUG=1 the full traceback is appended to the debug log under
    `tag`. Returns fn's result, or None when it raised.
    """
    try:
        return fn(*args, **kwargs)
    except Exception:
        if dbg_enabled():
            debug_log("[%s] EXCEPTION" % tag, "\n" + traceback.format_exc() + "\n")
        return None