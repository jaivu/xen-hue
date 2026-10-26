"""Opt-in timing for the LDT cube hue-ring drag (core/ring_prof.py).

Enabled by launching Krita with ``XENHUE_PROF=1`` or by creating ``~/.xenhue_prof``.
The flag file is re-checked at most once per second, so profiling can be turned on
or off without restarting Krita; the env var wins while it is set.

A summary is appended to ``~/xen_hue_ring_prof.log`` every 50 ring events and when
the ring is released, one line per batch::

    ts events_since_last total_ms name=ms name=ms ...

``total_ms`` is the summed duration of the outermost sections in the batch (a child
inside a parent is counted in the parent, not twice); the named entries are the
per-section totals, so a child's ms is also part of its parent's ms.

When disabled, ``section()`` returns a shared no-op context manager and every entry
point is a cheap early return. Nothing here may raise into the caller.
"""

import os
import time
from datetime import datetime
from pathlib import Path

_ENV_VAR = "XENHUE_PROF"
_FLAG = Path.home() / ".xenhue_prof"
_LOG = Path.home() / "xen_hue_ring_prof.log"
_FLUSH_EVENTS = 50          # ring events per summary batch
_FLAG_RECHECK_S = 1.0       # re-stat the flag file at most this often


class _NoOpSection:
    """Shared no-op context manager returned while profiling is off."""
    __slots__ = ()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


_NO_OP = _NoOpSection()

# Module state. Qt drives all of this from the UI thread, so no locking is needed.
_enabled = False
_last_flag_check = 0.0
_depth = 0
_sections = {}
_total = 0.0
_events = 0
_buffer = []


def _refresh_enabled(force=False):
    """True when profiling is on. Env var first, flag file re-checked once a second."""
    global _enabled, _last_flag_check
    if os.environ.get(_ENV_VAR) == "1":
        _enabled = True
        return True
    now = time.monotonic()
    if force or now - _last_flag_check >= _FLAG_RECHECK_S:
        _last_flag_check = now
        try:
            on = _FLAG.exists()
        except Exception:
            on = False
        if _enabled and not on:
            flush()                       # write the last batch before going quiet
        _enabled = on
    return _enabled


class _Section:
    """Times one named block and records it against the current batch."""
    __slots__ = ("name", "start")

    def __init__(self, name):
        self.name = name
        self.start = 0.0

    def __enter__(self):
        global _depth
        self.start = time.perf_counter()
        _depth += 1
        return self

    def __exit__(self, *exc):
        global _depth, _total
        _depth = max(0, _depth - 1)
        try:
            dt = time.perf_counter() - self.start
            if _depth == 0:               # outermost section: counts toward total_ms
                _total += dt
            _sections[self.name] = _sections.get(self.name, 0.0) + dt
        except Exception:
            pass
        return False


def section(name):
    """``with ring_prof.section("name"):`` — shared no-op object when disabled."""
    try:
        if not _refresh_enabled():
            return _NO_OP
    except Exception:
        return _NO_OP
    return _Section(name)


def mark_event():
    """Count one ring-drag event; writes a summary batch every 50 events."""
    global _events
    try:
        if not _refresh_enabled():
            return
        _events += 1
        if _events >= _FLUSH_EVENTS:
            _emit_summary()
            _flush_buffer()
    except Exception:
        pass


def note(*parts):
    """Append one free-form diagnostic line to the current batch ("ts note ...").

    Only used for the set_physical redundant-render probe; a no-op unless profiling is on.
    """
    try:
        if not _refresh_enabled():
            return
        _buffer.append(" ".join([datetime.now().isoformat(timespec="milliseconds"),
                                 "note"] + [str(part) for part in parts]))
    except Exception:
        pass


def flush():
    """Emit the pending partial batch (mouse release) and write buffered lines."""
    try:
        _emit_summary()
        _flush_buffer()
    except Exception:
        pass


def _emit_summary():
    """Turn the counters since the last line into one log line and reset them."""
    global _events, _sections, _total
    if not _events and not _sections:
        return
    try:
        parts = [datetime.now().isoformat(timespec="milliseconds"),
                 str(_events), f"{_total * 1000.0:.3f}"]
        for name, secs in sorted(_sections.items(), key=lambda kv: kv[1], reverse=True):
            parts.append(f"{name}={secs * 1000.0:.3f}")
        _buffer.append(" ".join(parts))
    except Exception:
        pass
    finally:
        _events = 0
        _sections = {}
        _total = 0.0


def _flush_buffer():
    """Append buffered lines to the log; a failed write drops them (bounded memory)."""
    global _buffer
    try:
        if not _buffer:
            return
        with open(_LOG, "a", encoding="utf-8") as fh:
            fh.write("\n".join(_buffer) + "\n")
    except Exception:
        pass
    finally:
        _buffer = []


try:
    _refresh_enabled(force=True)          # check once at import
except Exception:
    _enabled = False
