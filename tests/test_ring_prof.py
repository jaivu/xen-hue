"""core.ring_prof: opt-in ring-drag timing (standalone, no Krita). Run as a script."""
import importlib.util
import os
import sys
import tempfile
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
pkg = types.ModuleType("xhpkg")
pkg.__path__ = [str(ROOT)]
sys.modules["xhpkg"] = pkg
core = types.ModuleType("xhpkg.core")
core.__path__ = [str(ROOT / "core")]
sys.modules["xhpkg.core"] = core

_spec = importlib.util.spec_from_file_location(
    "xhpkg.core.ring_prof", str(ROOT / "core" / "ring_prof.py"))
ring_prof = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = ring_prof
_spec.loader.exec_module(ring_prof)


def _reset(log, flag):
    ring_prof._LOG = log
    ring_prof._FLAG = flag
    ring_prof._enabled = False
    ring_prof._last_flag_check = 0.0
    ring_prof._depth = 0
    ring_prof._sections.clear()
    ring_prof._total = 0.0
    ring_prof._events = 0
    ring_prof._buffer.clear()


def _with_env(value):
    os.environ.pop("XENHUE_PROF", None)
    if value is not None:
        os.environ["XENHUE_PROF"] = value


def test_enabled_writes_sections():
    with tempfile.TemporaryDirectory() as td:
        log = Path(td) / "ring.log"
        _reset(log, Path(td) / ".xenhue_prof")
        _with_env("1")
        with ring_prof.section("apply_total"):
            with ring_prof.section("preview_render"):
                pass
            with ring_prof.section("emit_hueChanged"):
                pass
        for _ in range(3):
            ring_prof.mark_event()
        ring_prof.flush()
        _with_env(None)
        lines = log.read_text(encoding="utf-8").strip().splitlines()
        assert len(lines) == 1, lines
        parts = lines[0].split()
        assert parts[1] == "3", parts                       # events since last line
        float(parts[2])                                     # total_ms is numeric
        for name in ("apply_total", "preview_render", "emit_hueChanged"):
            assert any(p.startswith(name + "=") for p in parts), (name, parts)
        print("test_enabled_writes_sections OK")


def test_batch_flushes_after_50_events():
    with tempfile.TemporaryDirectory() as td:
        log = Path(td) / "ring.log"
        _reset(log, Path(td) / ".xenhue_prof")
        _with_env("1")
        with ring_prof.section("apply_total"):
            pass
        for _ in range(50):
            ring_prof.mark_event()
        _with_env(None)
        lines = log.read_text(encoding="utf-8").strip().splitlines()
        assert len(lines) == 1 and lines[0].split()[1] == "50", lines
        print("test_batch_flushes_after_50_events OK")


def test_disabled_is_a_noop():
    with tempfile.TemporaryDirectory() as td:
        log = Path(td) / "ring.log"
        _reset(log, Path(td) / ".xenhue_prof")
        _with_env(None)
        cm = ring_prof.section("apply_total")
        assert cm is ring_prof._NO_OP, "disabled section must be the shared no-op"
        with cm:
            pass
        ring_prof.mark_event()
        ring_prof.flush()
        assert not log.exists(), "disabled profiler must not create the log"
        print("test_disabled_is_a_noop OK")


def test_flag_file_toggles_without_restart():
    with tempfile.TemporaryDirectory() as td:
        log = Path(td) / "ring.log"
        flag = Path(td) / ".xenhue_prof"
        _reset(log, flag)
        _with_env(None)
        assert ring_prof.section("apply_total") is ring_prof._NO_OP
        flag.touch()
        ring_prof._last_flag_check = 0.0                  # pretend a second has passed
        assert ring_prof.section("apply_total") is not ring_prof._NO_OP, "flag file must enable"
        with ring_prof.section("apply_total"):
            pass
        ring_prof.mark_event()
        ring_prof.flush()
        assert "apply_total=" in log.read_text(encoding="utf-8"), "enabled batch must be logged"
        flag.unlink()
        ring_prof._last_flag_check = 0.0
        assert ring_prof.section("apply_total") is ring_prof._NO_OP, "removing the flag must disable"
        print("test_flag_file_toggles_without_restart OK")


def test_write_failure_never_raises():
    with tempfile.TemporaryDirectory() as td:
        log = Path(td)                                  # a directory: open() must fail
        _reset(log, Path(td) / ".xenhue_prof")
        _with_env("1")
        with ring_prof.section("apply_total"):
            pass
        ring_prof.mark_event()
        ring_prof.flush()                                # swallowed, buffer dropped
        _with_env(None)
        assert ring_prof._buffer == []
        print("test_write_failure_never_raises OK")


if __name__ == "__main__":
    test_enabled_writes_sections()
    test_batch_flushes_after_50_events()
    test_disabled_is_a_noop()
    test_flag_file_toggles_without_restart()
    test_write_failure_never_raises()
    print("ALL RING PROF TESTS PASSED")
