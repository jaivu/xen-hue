"""Frame-level profiler for Xen-Hue — repaint cascade focus.

Tracks:
  - Per-widget paint counts with objectName/identity
  - Per-frame paint counts
  - setWidth → layout → paint cascade chain

Regression guard:
  - Detects frames > 20ms (configurable)
  - Detects excessive layout cycles per frame
  - Detects repeated repaint triggers (same widget painted > N times per frame)
  - Logs anomalies to ~/xen_hue_regress.log (rate-limited to 1/sec)
  - Zero overhead when disabled

Usage (profiling OFF by default — zero overhead):
    from .frame_prof import fprof
    # fprof is disabled by default; record_* calls are no-ops.
    # To profile an animation cycle:
    fprof.enable()
    fprof.start("expand")
    ... animation runs ...
    fprof.stop()          # writes ~/xen_hue_frame.log
    fprof.disable()       # back to zero overhead

Regression guard (independent of profiling):
    fprof.enable_guard()  # arm guard — silently monitors every frame
    fprof.disable_guard() # disarm guard — zero overhead
    # Check ~/xen_hue_regress.log for anomalies

Toggle:
    fprof.enabled       # property — True when profiling armed
    fprof.enable()      # arm profiling
    fprof.disable()     # disarm profiling (default state)
    fprof.guard_enabled # property — True when guard armed
    fprof.enable_guard()  # arm regression guard
    fprof.disable_guard() # disarm regression guard (default state)
"""
import time as _time
import os as _os
from collections import defaultdict


class _FrameProfiler:
    __slots__ = (
        '_enabled', '_active', '_phase', '_t0',
        '_frames', '_frame_idx', '_frame_t0', '_frame_set_width_end_t',
        # Per-widget paint tracking
        '_widget_paint_calls', '_widget_paint_totals', '_widget_paint_max',
        '_frame_widget_paints',
        # Per-frame snapshots
        '_frame_paint_ms', '_frame_layout_ms',
        '_frame_set_width_ms', '_frame_sizehint_ms',
        '_frame_paint_count',
        # Component timing (cumulative)
        '_paint_totals', '_paint_calls', '_paint_max',
        '_split_filter_calls', '_split_filter_totals',
        '_section_watcher_calls', '_section_watcher_totals',
        '_split_reschedule_calls',
        '_event_filter_calls', '_event_filter_totals',
        '_sizehint_calls', '_sizehint_totals',
        '_set_width_calls', '_set_width_totals',
        # Regression guard
        '_guard_enabled', '_guard_frame_t0', '_guard_anomaly_count',
        '_guard_last_log_time', '_guard_max_dt_ms', '_guard_max_paints',
        '_guard_max_layout_ms', '_guard_frame_count',
        # Guard causality tracking (last trigger per frame)
        '_guard_last_paint_widget', '_guard_last_layout_source',
        '_guard_last_set_width_ms', '_guard_last_sizehint_source',
    )

    def __init__(self):
        self._enabled = False
        self._active = False
        self._guard_enabled = False
        self._guard_frame_t0 = 0.0
        self._guard_anomaly_count = 0
        self._guard_last_log_time = 0.0
        self._guard_frame_count = 0
        self._guard_max_dt_ms = 20.0
        self._guard_max_paints = 50
        self._guard_max_layout_ms = 5.0
        self._guard_last_paint_widget = ""
        self._guard_last_layout_source = ""
        self._guard_last_set_width_ms = 0.0
        self._guard_last_sizehint_source = ""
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

    # ── Regression guard toggle ──

    @property
    def guard_enabled(self):
        """Whether regression guard is armed.  When False, guard checks are no-ops."""
        return self._guard_enabled

    def enable_guard(self):
        """Arm regression guard — silently monitors every frame for anomalies."""
        self._guard_enabled = True

    def disable_guard(self):
        """Disarm regression guard — zero overhead."""
        self._guard_enabled = False

    def _reset(self):
        self._phase = ""
        self._t0 = 0.0
        self._frames = []
        self._frame_idx = 0
        self._frame_t0 = 0.0
        self._frame_set_width_end_t = 0.0
        self._widget_paint_calls = defaultdict(int)
        self._widget_paint_totals = defaultdict(float)
        self._widget_paint_max = defaultdict(float)
        self._paint_totals = defaultdict(float)
        self._paint_calls = defaultdict(int)
        self._paint_max = defaultdict(float)
        self._split_filter_calls = 0
        self._split_filter_totals = 0.0
        self._section_watcher_calls = 0
        self._section_watcher_totals = 0.0
        self._split_reschedule_calls = 0
        self._event_filter_calls = 0
        self._event_filter_totals = 0.0
        self._sizehint_calls = 0
        self._sizehint_totals = 0.0
        self._set_width_calls = 0
        self._set_width_totals = 0.0
        self._frame_widget_paints = defaultdict(int)
        self._reset_frame_accumulators()

    def _reset_frame_accumulators(self):
        self._frame_paint_ms = 0.0
        self._frame_layout_ms = 0.0
        self._frame_set_width_ms = 0.0
        self._frame_sizehint_ms = 0.0
        self._frame_paint_count = 0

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

    # ── Per-frame lifecycle ──

    def begin_frame(self):
        if not self._active and not self._guard_enabled:
            return
        now = _time.perf_counter()
        if self._active:
            if self._frames:
                prev = self._frames[-1]
                prev['dt'] = (now - self._frame_t0) * 1000
                if self._frame_set_width_end_t > 0:
                    prev['qt_gap_ms'] = (now - self._frame_set_width_end_t) * 1000
                else:
                    prev['qt_gap_ms'] = 0.0
                prev['paint_detail'] = dict(self._frame_widget_paints)
            self._frame_t0 = now
            self._frame_idx += 1
            self._reset_frame_accumulators()
            self._frame_widget_paints = defaultdict(int)
            self._frames.append({
                'idx': self._frame_idx,
                't': (now - self._t0) * 1000,
                'dt': 0.0,
                'qt_gap_ms': 0.0,
                'paint_detail': {},
            })
        if self._guard_enabled:
            self._guard_frame_t0 = now
            self._guard_last_paint_widget = ""
            self._guard_last_layout_source = ""
            self._guard_last_set_width_ms = 0.0
            self._guard_last_sizehint_source = ""

    def end_frame(self):
        if not self._active and not self._guard_enabled:
            return
        if self._active and self._frames:
            f = self._frames[-1]
            f['paint_ms'] = self._frame_paint_ms
            f['layout_ms'] = self._frame_layout_ms
            f['set_width_ms'] = self._frame_set_width_ms
            f['sizehint_ms'] = self._frame_sizehint_ms
            f['paint_detail'] = dict(self._frame_widget_paints) if self._frame_widget_paints else {}
        if self._guard_enabled:
            self._check_guard()

    # ── Regression guard ──

    def _check_guard(self):
        """Lightweight anomaly detection — called at end of each frame."""
        if not self._guard_enabled:
            return
        now = _time.perf_counter()
        dt_ms = (now - self._guard_frame_t0) * 1000 if self._guard_frame_t0 else 0.0
        self._guard_frame_count += 1

        anomalies = []

        # Frame budget exceeded
        if dt_ms > self._guard_max_dt_ms:
            anomalies.append(f"FRAME_BUDGET_EXCEEDED dt={dt_ms:.1f}ms (limit={self._guard_max_dt_ms}ms)")

        # Excessive layout cycles per frame
        if self._frame_layout_ms > self._guard_max_layout_ms:
            anomalies.append(f"EXCESSIVE_LAYOUT layout={self._frame_layout_ms:.2f}ms (limit={self._guard_max_layout_ms}ms)")

        # Repeated repaint triggers (same widget painted > N times in one frame)
        for widget_id, count in self._frame_widget_paints.items():
            if count > self._guard_max_paints:
                anomalies.append(f"REPEATED_PAINTS widget={widget_id} count={count} (limit={self._guard_max_paints})")

        if anomalies:
            self._guard_anomaly_count += 1
            # Snapshot causality at moment of anomaly (captured from last triggers)
            cause = self._snapshot_cause()
            self._write_guard_log(anomalies, dt_ms, cause)

    def _snapshot_cause(self):
        """Capture current causality state — only called on anomaly frames."""
        cause = {}
        if self._guard_last_paint_widget:
            cause['last_paint'] = self._guard_last_paint_widget
        if self._guard_last_layout_source:
            cause['last_layout'] = self._guard_last_layout_source
        if self._guard_last_set_width_ms > 0:
            cause['last_setwidth_ms'] = self._guard_last_set_width_ms
        if self._guard_last_sizehint_source:
            cause['last_sizehint'] = self._guard_last_sizehint_source
        return cause

    def _write_guard_log(self, anomalies, dt_ms, cause=None):
        """Append anomalies to log file, rate-limited to 1 write/sec."""
        now = _time.time()
        if now - self._guard_last_log_time < 1.0:
            return
        self._guard_last_log_time = now
        path = _os.path.expanduser("~/xen_hue_regress.log")
        try:
            with open(path, "a", encoding="utf-8") as f:
                ts = _time.strftime("%H:%M:%S")
                f.write(f"[{ts}] frame={self._guard_frame_count} dt={dt_ms:.1f}ms anomalies={len(anomalies)}\n")
                for a in anomalies:
                    f.write(f"  {a}\n")
                if cause:
                    f.write(f"  CAUSE:\n")
                    for k, v in cause.items():
                        f.write(f"    {k}: {v}\n")
        except OSError:
            pass

    def _flush_frame(self):
        if self._frames and self._frames[-1]['dt'] == 0.0:
            now = _time.perf_counter()
            self._frames[-1]['dt'] = (now - self._frame_t0) * 1000

    # ── Component timing ──

    def record_set_width(self, dt_ms):
        if self._active:
            self._set_width_calls += 1
            self._set_width_totals += dt_ms
            self._frame_set_width_ms += dt_ms
        if self._guard_enabled:
            self._guard_last_set_width_ms = dt_ms

    def mark_set_width_end(self):
        if self._active:
            self._frame_set_width_end_t = _time.perf_counter()

    def record_paint(self, widget_id, dt_ms, widget=None):
        if self._active:
            self._paint_totals[widget_id] += dt_ms
            self._paint_calls[widget_id] += 1
            self._frame_paint_ms += dt_ms
            self._frame_paint_count += 1
            if dt_ms > self._paint_max[widget_id]:
                self._paint_max[widget_id] = dt_ms
            if self._frame_widget_paints is not None:
                self._frame_widget_paints[widget_id] += 1
        if self._guard_enabled:
            self._guard_last_paint_widget = widget_id

    def record_split_filter(self, dt_ms):
        if self._active:
            self._split_filter_calls += 1
            self._split_filter_totals += dt_ms
            self._frame_layout_ms += dt_ms
        if self._guard_enabled:
            self._guard_last_layout_source = "SplitFilter"

    def record_split_reschedule(self):
        if self._active:
            self._split_reschedule_calls += 1

    def record_section_watcher(self, dt_ms):
        if self._active:
            self._section_watcher_calls += 1
            self._section_watcher_totals += dt_ms
            self._frame_layout_ms += dt_ms
        if self._guard_enabled:
            self._guard_last_layout_source = "SectionWatcher"

    def record_event_filter(self, dt_ms):
        if self._active:
            self._event_filter_calls += 1
            self._event_filter_totals += dt_ms

    def record_sizehint(self, dt_ms):
        if self._active:
            self._sizehint_calls += 1
            self._sizehint_totals += dt_ms
            self._frame_sizehint_ms += dt_ms
        if self._guard_enabled:
            self._guard_last_sizehint_source = "sizeHint"

    # ── Dump ──

    def _dump(self):
        path = _os.path.expanduser("~/xen_hue_frame.log")
        lines = []
        w = lines.append

        total_ms = (_time.perf_counter() - self._t0) * 1000
        self._flush_frame()

        w("=" * 78)
        w("  XEN-HUE FRAME-LEVEL PROFILER — REPAINT CASCADE ANALYSIS")
        w("=" * 78)
        w(f"  Phase: {self._phase}")
        w(f"  Total duration: {total_ms:.1f} ms")
        w(f"  Frames recorded: {len(self._frames)}")
        w("")

        # ── 1. FRAME-BY-FRAME BREAKDOWN ──
        w("  1. FRAME-BY-FRAME BREAKDOWN (ms):")
        w(f"  {'Frame':>5} {'Total':>7} {'Paint':>7} {'#Pnt':>5} {'Layout':>7} {'SetW':>7} {'QtGap':>7}")
        w(f"  {'-'*5} {'-'*7} {'-'*7} {'-'*5} {'-'*7} {'-'*7} {'-'*7}")
        for f in self._frames:
            dt = f.get('dt', 0)
            paint = f.get('paint_ms', 0)
            pcnt = f.get('paint_detail', {})
            total_pcnt = sum(pcnt.values()) if pcnt else 0
            layout = f.get('layout_ms', 0)
            setw = f.get('set_width_ms', 0)
            qtgap = f.get('qt_gap_ms', 0)
            w(f"  {f['idx']:>5} {dt:>7.1f} {paint:>7.2f} {total_pcnt:>5} {layout:>7.2f} {setw:>7.2f} {qtgap:>7.2f}")
        if self._frames:
            dts = [f.get('dt', 0) for f in self._frames]
            avg = sum(dts) / len(dts)
            mx = max(dts)
            mx_idx = dts.index(mx) + 1
            w(f"  Avg frame: {avg:.1f} ms  |  Max: {mx:.1f} ms (frame {mx_idx})  |  Min: {min(dts):.1f} ms")
        w("")

        # ── 2. PER-WIDGET PAINT REGISTRY (ranked by total time) ──
        total_paint = sum(self._paint_totals.values())
        total_calls = sum(self._paint_calls.values())
        w("  2. PER-WIDGET PAINT REGISTRY (ranked by total time):")
        w(f"  {'Widget ID':<55} {'Calls':>6} {'Total ms':>9} {'Avg ms':>8} {'Max ms':>8}")
        w(f"  {'-'*55} {'-'*6} {'-'*9} {'-'*8} {'-'*8}")
        paint_ranked = sorted(self._paint_totals.items(), key=lambda kv: kv[1], reverse=True)
        for wid, total in paint_ranked:
            calls = self._paint_calls[wid]
            avg_c = total / calls if calls else 0
            mx = self._paint_max[wid]
            w(f"  {wid:<55} {calls:>6} {total:>9.2f} {avg_c:>8.3f} {mx:>8.3f}")
        w(f"  {'TOTAL':<55} {total_calls:>6} {total_paint:>9.2f}")
        w("")

        # ── 3. PER-WIDGET PAINT COUNT (ranked by call count) ──
        w("  3. REPAINT FREQUENCY (ranked by call count):")
        w(f"  {'Widget ID':<55} {'Calls':>6} {'% of total':>10}")
        w(f"  {'-'*55} {'-'*6} {'-'*10}")
        freq_ranked = sorted(self._paint_calls.items(), key=lambda kv: kv[1], reverse=True)
        for wid, calls in freq_ranked:
            pct = calls / total_calls * 100 if total_calls else 0
            w(f"  {wid:<55} {calls:>6} {pct:>9.1f}%")
        w("")

        # ── 4. PER-FRAME PAINT DETAIL ──
        w("  4. PER-FRAME WIDGET PAINT COUNTS:")
        w("  (shows which widgets were painted each frame)")
        for f in self._frames:
            pd = f.get('paint_detail', {})
            if pd:
                items = sorted(pd.items(), key=lambda kv: kv[1], reverse=True)
                detail_str = ", ".join(f"{k}:{v}" for k, v in items)
                w(f"  Frame {f['idx']}: {sum(pd.values())} paints  [{detail_str}]")
            else:
                w(f"  Frame {f['idx']}: 0 paints")
        w("")

        # ── 5. COMPONENT COST SUMMARY ──
        w("  5. CUMULATIVE COMPONENT COSTS:")
        w(f"    Set width (setFixedWidth): {self._set_width_totals:.2f} ms  ({self._set_width_calls} calls)")
        w(f"    _SplitFilter._apply_layout:{self._split_filter_totals:.2f} ms  ({self._split_filter_calls} calls)")
        w(f"    _SectionWatcher._apply_height: {self._section_watcher_totals:.2f} ms  ({self._section_watcher_calls} calls)")
        w(f"    SplitFilter reschedules:   {self._split_reschedule_calls}")
        w(f"    sizeHint calls:            {self._sizehint_totals:.2f} ms  ({self._sizehint_calls} calls)")
        w(f"    ZenDocker.eventFilter:     {self._event_filter_totals:.2f} ms  ({self._event_filter_calls} calls)")
        w(f"    Total paint:               {total_paint:.2f} ms  ({total_calls} calls)")
        w("")

        # ── 6. FRAME BUDGET ──
        if self._frames:
            dts = [f.get('dt', 0) for f in self._frames]
            avg_frame = sum(dts) / len(dts)
            avg_paint = total_paint / len(self._frames)
            avg_setwidth = self._set_width_totals / len(self._frames)
            avg_layout = sum(f.get('layout_ms', 0) for f in self._frames) / len(self._frames)
            avg_qtgap = sum(f.get('qt_gap_ms', 0) for f in self._frames) / len(self._frames)
            avg_pcnt = total_calls / len(self._frames)

            w("  6. FRAME BUDGET (target: 16.7 ms = 60fps):")
            w(f"    Avg total frame:     {avg_frame:>7.2f} ms  ({avg_frame/16.7*100:.0f}% of budget)")
            w(f"    Avg paint:           {avg_paint:>7.2f} ms  ({avg_paint/avg_frame*100:.0f}% of frame)")
            w(f"    Avg paint calls:     {avg_pcnt:>7.0f} per frame")
            w(f"    Avg setFixedWidth:   {avg_setwidth:>7.2f} ms  ({avg_setwidth/avg_frame*100:.0f}% of frame)")
            w(f"    Avg layout:          {avg_layout:>7.2f} ms  ({avg_layout/avg_frame*100:.0f}% of frame)")
            w(f"    Avg Qt gap:          {avg_qtgap:>7.2f} ms  ({avg_qtgap/avg_frame*100:.0f}% of frame)")
            accounted = avg_paint + avg_setwidth + avg_layout
            w(f"    Total measured:      {accounted:>7.2f} ms  ({accounted/avg_frame*100:.0f}% of frame)")
            w(f"    Qt gap (unmeasured): {avg_qtgap:>7.2f} ms  ({avg_qtgap/avg_frame*100:.0f}% of frame)")
            w("")

        # ── 7. DIAGNOSIS ──
        w("  7. REPAINT CASCADE DIAGNOSIS:")
        if self._frames:
            dts = [f.get('dt', 0) for f in self._frames]
            avg_frame = sum(dts) / len(dts)
            avg_pcnt = total_calls / len(self._frames)
            top_widget = paint_ranked[0] if paint_ranked else ("?", 0)
            top_freq = freq_ranked[0] if freq_ranked else ("?", 0)
            w(f"    Frame time: {avg_frame:.1f} ms (target: 16.7 ms)")
            w(f"    Paint calls per frame: {avg_pcnt:.0f}")
            w(f"    Top paint consumer: {top_widget[0]} ({top_widget[1]:.2f} ms total)")
            w(f"    Most repainted: {top_freq[0]} ({top_freq[1]} calls)")
            w("")
            if avg_frame > 16.7:
                w(f"    OVER BUDGET by {avg_frame - 16.7:.1f} ms")
        w("=" * 78)

        report = "\n".join(lines)
        with open(path, "w", encoding="utf-8") as f:
            f.write(report + "\n")


def _widget_id(w):
    """Generate a unique identity string for a widget.
    Returns empty string when profiling is off (avoids C++ bridge calls).
    """
    if not fprof._active and not fprof._guard_enabled:
        return ""
    cls = type(w).__name__
    name = w.objectName() or ""
    try:
        geo = w.geometry()
        pos = f"({geo.x()},{geo.y()},{geo.width()}x{geo.height()})"
    except Exception:
        pos = ""
    if name:
        return f"{cls}#{name} {pos}"
    else:
        return f"{cls} {pos}"


# Singleton
fprof = _FrameProfiler()
