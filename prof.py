"""Centralized accumulator-based profiler for Xen-Hue.

Usage (profiling OFF by default — zero overhead):
    from .prof import Prof, P

    # P is disabled by default; all calls are no-ops.
    # To profile:
    P.enable()
    with Prof("slot_select_local_color"):
        ...  # code to profile
    P.disable()

    # Or manual:
    P.enable()
    _t = Prof.t()
    ...  # code
    Prof.a("my_func", _t)
    P.disable()

    # dump summary:
    P.enable(); P.dump(); P.disable()

Toggle:
    P.enabled   # property — True when armed
    P.enable()  # arm profiling
    P.disable() # disarm profiling (default state)
"""
import time as _time
import os as _os
from collections import defaultdict

class _Acc:
    __slots__ = ('count', 'total', 'mn', 'mx')
    def __init__(self):
        self.count = 0
        self.total = 0.0
        self.mn = float('inf')
        self.mx = 0.0

    def add(self, dt):
        self.count += 1
        self.total += dt
        if dt < self.mn:
            self.mn = dt
        if dt > self.mx:
            self.mx = dt

class _Accumulators:
    def __init__(self):
        self._enabled = False
        self._data = defaultdict(_Acc)
        self._widget_create = 0
        self._widget_destroy = 0
        self._deletelater = 0
        self._add_widget = 0
        self._remove_widget = 0
        self._update_call = 0
        self._repaint_call = 0

    @property
    def enabled(self):
        return self._enabled

    def enable(self):
        self._enabled = True

    def disable(self):
        self._enabled = False

    def a(self, name, t0):
        if not self._enabled:
            return
        self._data[name].add(_time.perf_counter() - t0)

    def w_create(self):
        if self._enabled:
            self._widget_create += 1

    def w_destroy(self):
        if self._enabled:
            self._widget_destroy += 1

    def w_deletelater(self):
        if self._enabled:
            self._deletelater += 1

    def w_add(self):
        if self._enabled:
            self._add_widget += 1

    def w_remove(self):
        if self._enabled:
            self._remove_widget += 1

    def w_update(self):
        if self._enabled:
            self._update_call += 1

    def w_repaint(self):
        if self._enabled:
            self._repaint_call += 1

    def dump(self, path=None):
        if not self._enabled:
            return ""
        if path is None:
            path = _os.path.expanduser("~/xen_hue_perf.log")
        lines = []
        lines.append("=" * 72)
        lines.append("  XEN-HUE PROFILING SUMMARY")
        lines.append("=" * 72)
        lines.append("")
        lines.append(f"  {'Function':<40} {'Count':>6} {'Total ms':>10} {'Avg ms':>8} {'Min ms':>8} {'Max ms':>8}")
        lines.append(f"  {'-'*40} {'-'*6} {'-'*10} {'-'*8} {'-'*8} {'-'*8}")

        ranked = sorted(self._data.items(), key=lambda kv: kv[1].total, reverse=True)
        grand_total = 0.0
        for name, acc in ranked:
            avg = acc.total / acc.count if acc.count else 0
            mn = acc.mn if acc.mn != float('inf') else 0
            grand_total += acc.total
            lines.append(f"  {name:<40} {acc.count:>6} {acc.total*1000:>10.2f} {avg*1000:>8.3f} {mn*1000:>8.3f} {acc.mx*1000:>8.3f}")

        lines.append("")
        lines.append(f"  GRAND TOTAL: {grand_total*1000:.2f} ms")
        lines.append("")
        lines.append("  WIDGET CHURN:")
        lines.append(f"    QWidget created:       {self._widget_create}")
        lines.append(f"    QWidget destroyed:     {self._widget_destroy}")
        lines.append(f"    deleteLater() calls:   {self._deletelater}")
        lines.append(f"    addWidget() calls:     {self._add_widget}")
        lines.append(f"    removeWidget() calls:  {self._remove_widget}")
        lines.append(f"    update() calls:        {self._update_call}")
        lines.append(f"    repaint() calls:       {self._repaint_call}")
        lines.append("")
        lines.append("=" * 72)

        report = "\n".join(lines)
        with open(path, "w") as f:
            f.write(report + "\n")
        return report

    def reset(self):
        self._data.clear()
        self._widget_create = 0
        self._widget_destroy = 0
        self._deletelater = 0
        self._add_widget = 0
        self._remove_widget = 0
        self._update_call = 0
        self._repaint_call = 0

P = _Accumulators()

def t():
    return _time.perf_counter()

class _Ctx:
    __slots__ = ('_name', '_t0')
    def __init__(self, name):
        self._name = name
        self._t0 = _time.perf_counter()
    def __enter__(self):
        return self
    def __exit__(self, *_):
        if P._enabled:
            P.a(self._name, self._t0)
        return False

def Prof(name):
    return _Ctx(name)
