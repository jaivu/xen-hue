"""Animation profiler for Xen-Hue.

Instruments the expand/collapse animation to produce per-frame timing data.
Measures: frame duration, resizeEvent cost, layout cost, paint cost per widget.

Usage (profiling OFF by default — zero overhead):
    from .anim_prof import anim as _anim
    # _anim is disabled by default; record_*/begin/end calls are no-ops.
    # To profile an animation cycle:
    _anim.enable()
    _anim.start("collapse")
    ... animation runs ...
    _anim.stop()          # writes ~/xen_hue_anim.log
    _anim.disable()       # back to zero overhead

Toggle:
    _anim.enabled   # property — True when armed
    _anim.enable()  # arm profiling
    _anim.disable() # disarm profiling (default state)
"""
import time as _time
import os as _os
from collections import defaultdict

class _AnimProfiler:
    __slots__ = (
        '_enabled', '_active', '_phase', '_t0', '_frames', '_frame_t0',
        '_paint_totals', '_paint_calls', '_paint_max',
        '_resize_totals', '_resize_calls',
        '_layout_calls', '_layout_totals',
        '_split_filter_calls', '_split_filter_totals',
        '_section_watcher_calls', '_section_watcher_totals',
        '_split_reschedule_calls',
        '_event_filter_calls', '_event_filter_totals',
        '_paint_in_flight', '_resize_in_flight',
        '_paint_class_in_flight',
    )

    def __init__(self):
        self._enabled = False
        self._active = False
        self._reset()

    # ── Global toggle ──

    @property
    def enabled(self):
        """Whether profiling is armed.  When False, start()/stop() are no-ops."""
        return self._enabled

    def enable(self):
        """Arm profiling — next animation cycle will be recorded."""
        self._enabled = True

    def disable(self):
        """Disarm profiling — no overhead from record_* calls."""
        self._enabled = False
        self._active = False

    def _reset(self):
        self._phase = ""
        self._t0 = 0.0
        self._frames = []
        self._frame_t0 = 0.0
        self._paint_totals = defaultdict(float)
        self._paint_calls = defaultdict(int)
        self._paint_max = defaultdict(float)
        self._resize_totals = defaultdict(float)
        self._resize_calls = defaultdict(int)
        self._layout_calls = 0
        self._layout_totals = 0.0
        self._split_filter_calls = 0
        self._split_filter_totals = 0.0
        self._section_watcher_calls = 0
        self._section_watcher_totals = 0.0
        self._split_reschedule_calls = 0
        self._event_filter_calls = 0
        self._event_filter_totals = 0.0
        self._paint_in_flight = False
        self._resize_in_flight = False
        self._paint_class_in_flight = ""

    @property
    def active(self):
        return self._active

    def start(self, phase):
        if not self._enabled:
            return
        self._reset()
        self._active = True
        self._phase = phase
        self._t0 = _time.perf_counter()
        self._frame_t0 = self._t0

    def stop(self):
        if not self._active:
            return
        self._active = False
        self._flush_frame()
        self._dump()

    def begin_frame(self):
        """Called at start of each _on_resize_value_changed."""
        if not self._active:
            return
        now = _time.perf_counter()
        if self._frames:
            self._frames[-1]['dt'] = (now - self._frame_t0) * 1000
        self._frame_t0 = now
        self._frames.append({
            'idx': len(self._frames) + 1,
            't': (now - self._t0) * 1000,
            'dt': 0.0,
        })

    def _flush_frame(self):
        if self._frames and self._frames[-1]['dt'] == 0.0:
            now = _time.perf_counter()
            self._frames[-1]['dt'] = (now - self._frame_t0) * 1000

    def begin_paint(self, widget_class_name):
        if not self._active:
            return
        self._paint_in_flight = True
        self._paint_class_in_flight = widget_class_name

    def end_paint(self, widget_class_name, dt_ms):
        if not self._active:
            return
        self._paint_in_flight = False
        cls = widget_class_name
        self._paint_totals[cls] += dt_ms
        self._paint_calls[cls] += 1
        if dt_ms > self._paint_max[cls]:
            self._paint_max[cls] = dt_ms

    def record_resize(self, widget_class_name, dt_ms):
        if not self._active:
            return
        self._resize_totals[widget_class_name] += dt_ms
        self._resize_calls[widget_class_name] += 1

    def record_layout(self, dt_ms):
        if not self._active:
            return
        self._layout_calls += 1
        self._layout_totals += dt_ms

    def record_split_filter(self, dt_ms):
        if not self._active:
            return
        self._split_filter_calls += 1
        self._split_filter_totals += dt_ms

    def record_split_reschedule(self):
        if not self._active:
            return
        self._split_reschedule_calls += 1

    def record_section_watcher(self, dt_ms):
        if not self._active:
            return
        self._section_watcher_calls += 1
        self._section_watcher_totals += dt_ms

    def record_event_filter(self, dt_ms):
        if not self._active:
            return
        self._event_filter_calls += 1
        self._event_filter_totals += dt_ms

    def _dump(self):
        path = _os.path.expanduser("~/xen_hue_anim.log")
        lines = []
        w = lines.append

        total_ms = (_time.perf_counter() - self._t0) * 1000
        self._flush_frame()

        w("=" * 72)
        w("  XEN-HUE ANIMATION PROFILER")
        w("=" * 72)
        w(f"  Phase: {self._phase}")
        w(f"  Total duration: {total_ms:.1f} ms")
        w(f"  Frames recorded: {len(self._frames)}")
        w("")

        # ── FRAME TIMING ──
        w("  FRAME TIMING:")
        w(f"  {'Frame':>5}  {'Start ms':>9}  {'Duration ms':>11}")
        w(f"  {'-'*5}  {'-'*9}  {'-'*11}")
        for f in self._frames:
            w(f"  {f['idx']:>5}  {f['t']:>9.1f}  {f['dt']:>11.1f}")
        if self._frames:
            dts = [f['dt'] for f in self._frames]
            avg = sum(dts) / len(dts)
            mx = max(dts)
            mx_idx = dts.index(mx) + 1
            w(f"  Avg frame: {avg:.1f} ms  |  Max: {mx:.1f} ms (frame {mx_idx})  |  Min: {min(dts):.1f} ms")
        w("")

        # ── PER-WIDGET PAINT COST ──
        w("  PER-WIDGET PAINT COST (during animation):")
        w(f"  {'Widget':<35} {'Calls':>6} {'Total ms':>9} {'Avg ms':>8} {'Max ms':>8}")
        w(f"  {'-'*35} {'-'*6} {'-'*9} {'-'*8} {'-'*8}")
        paint_ranked = sorted(self._paint_totals.items(), key=lambda kv: kv[1], reverse=True)
        total_paint = 0.0
        total_paint_calls = 0
        for cls, total in paint_ranked:
            calls = self._paint_calls[cls]
            avg = total / calls if calls else 0
            mx = self._paint_max[cls]
            w(f"  {cls:<35} {calls:>6} {total:>9.2f} {avg:>8.3f} {mx:>8.3f}")
            total_paint += total
            total_paint_calls += calls
        w(f"  {'TOTAL':<35} {total_paint_calls:>6} {total_paint:>9.2f}")
        w("")

        # ── PER-WIDGET RESIZE COST ──
        w("  PER-WIDGET RESIZE EVENT COST:")
        w(f"  {'Widget':<35} {'Calls':>6} {'Total ms':>9} {'Avg ms':>8}")
        w(f"  {'-'*35} {'-'*6} {'-'*9} {'-'*8}")
        resize_ranked = sorted(self._resize_totals.items(), key=lambda kv: kv[1], reverse=True)
        total_resize = 0.0
        total_resize_calls = 0
        for cls, total in resize_ranked:
            calls = self._resize_calls[cls]
            avg = total / calls if calls else 0
            w(f"  {cls:<35} {calls:>6} {total:>9.2f} {avg:>8.3f}")
            total_resize += total
            total_resize_calls += calls
        w(f"  {'TOTAL':<35} {total_resize_calls:>6} {total_resize:>9.2f}")
        w("")

        # ── LAYOUT COST ──
        w("  LAYOUT COST:")
        w(f"    _SplitFilter._apply_layout:  calls={self._split_filter_calls}  "
          f"total={self._split_filter_totals:.2f} ms  "
          f"avg={self._split_filter_totals/self._split_filter_calls:.3f} ms" if self._split_filter_calls else
          f"    _SplitFilter._apply_layout:  calls=0")
        w(f"    _SectionWatcher._apply_height: calls={self._section_watcher_calls}  "
          f"total={self._section_watcher_totals:.2f} ms  "
          f"avg={self._section_watcher_totals/self._section_watcher_calls:.3f} ms" if self._section_watcher_calls else
          f"    _SectionWatcher._apply_height: calls=0")
        w(f"    SplitFilter reschedules:    calls={self._split_reschedule_calls}")
        w(f"    ZenDocker.eventFilter:      calls={self._event_filter_calls}  "
          f"total={self._event_filter_totals:.2f} ms  "
          f"avg={self._event_filter_totals/max(self._event_filter_calls,1):.3f} ms")
        w("")

        # ── SUMMARY ──
        w("  SUMMARY:")
        w(f"    Total paint:       {total_paint:.2f} ms  ({total_paint/total_ms*100:.0f}% of animation)")
        w(f"    Total resize:      {total_resize:.2f} ms  ({total_resize/total_ms*100:.0f}% of animation)")
        w(f"    SplitFilter:       {self._split_filter_totals:.2f} ms")
        w(f"    SectionWatcher:    {self._section_watcher_totals:.2f} ms")
        w(f"    eventFilter:       {self._event_filter_totals:.2f} ms")
        w(f"    Animation overhead:{total_ms - total_paint - total_resize:.2f} ms")
        w("")

        # ── DIAGNOSIS ──
        w("  DIAGNOSIS:")
        if paint_ranked:
            top_cls, top_total = paint_ranked[0]
            pct = top_total / total_paint * 100 if total_paint else 0
            w(f"    Largest paint consumer: {top_cls} ({top_total:.2f} ms, {pct:.0f}% of paint)")
        if self._frames:
            avg_frame = sum(f['dt'] for f in self._frames) / len(self._frames)
            if avg_frame > 20:
                w(f"    Avg frame {avg_frame:.1f} ms > 16.7 ms (60fps target) — animation will stutter")
            elif avg_frame > 12:
                w(f"    Avg frame {avg_frame:.1f} ms — marginal, may feel sluggish")
            else:
                w(f"    Avg frame {avg_frame:.1f} ms — smooth")
        w("=" * 72)

        report = "\n".join(lines)
        with open(path, "w", encoding="utf-8") as f:
            f.write(report + "\n")

# Singleton
anim = _AnimProfiler()
