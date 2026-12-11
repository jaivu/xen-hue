"""Smooth panel scrolling: plain-wheel routing, inertia and LMB grab-scroll.

3DCoat-style wheel behaviour for the docker:
- plain wheel anywhere over the docker scrolls the panel (even over chips or
  sliders); modifier wheel (Ctrl+wheel blend...) is always left to the widget
  under the cursor, and nested scroll areas keep their native wheel
- wheel inertia (momentum) after the gesture stops
- LMB+drag on empty background grab-scrolls the panel
"""

import time

from ..qt_compat import (QtWidgets, QtCore, QTimer, QEvent,
                         QPropertyAnimation, QEasingCurve, LEFT_BUTTON,
                         global_pos)

try:                                   # core.* imports krita; stub outside Krita
    from ..core.debug import debug_log
except Exception:
    def debug_log(tag, *parts):
        pass

QWidget = QtWidgets.QWidget
QScrollArea = QtWidgets.QScrollArea
QAbstractScrollArea = QtWidgets.QAbstractScrollArea

_OUT_CUBIC = QEasingCurve.Type.OutCubic
_OUT_ELASTIC = QEasingCurve.Type.OutElastic
_NO_MODIFIER = QtCore.Qt.KeyboardModifier.NoModifier

_HANDLER_KEYS = ("mousePressEvent", "mouseMoveEvent", "mouseReleaseEvent")

_INTERACTIVE_TYPES = tuple(
    getattr(QtWidgets, n) for n in (
        "QAbstractButton", "QAbstractSlider", "QAbstractSpinBox", "QComboBox",
        "QLineEdit", "QTextEdit", "QPlainTextEdit", "QAbstractItemView",
        "QAbstractScrollArea", "QSplitter", "QMenu", "QDockWidget",
    ) if hasattr(QtWidgets, n)
)


def wheel_pixels(event, single_step):
    """Scrollbar delta for a QWheelEvent (positive = scroll down / bigger value)."""
    # Touchpads can report both deltas: use their precise pixel movement.
    pixels = event.pixelDelta()
    if not pixels.isNull():
        return -float(pixels.y())
    delta = event.angleDelta().y()
    if delta:
        return (-delta / 120.0) * single_step * 3
    return 0.0


def is_interactive(widget):
    """True when the widget must keep its own press/move/release handling."""
    d = getattr(widget, "__dict__", None)
    if d and any(k in d for k in _HANDLER_KEYS):
        return True                         # monkey-patched (cube area, headers...)
    if isinstance(widget, QtWidgets.QLabel):
        return False                        # static text is safe drag surface
    if isinstance(widget, _INTERACTIVE_TYPES):
        return True
    # item views (rail list, atlas grids) deliver presses to their *viewport*,
    # a plain QWidget; treat the viewport as its owner so the press is not swallowed
    parent = widget.parentWidget()
    if parent is not None and isinstance(parent, _INTERACTIVE_TYPES):
        return True
    for cls in type(widget).__mro__:
        if cls is QWidget:
            return False
        dd = cls.__dict__
        if any(k in dd for k in _HANDLER_KEYS):
            return True
    return False


class SmoothScrollArea(QScrollArea):
    """QScrollArea with smooth animated scrolling, wheel inertia and bounce."""

    SCROLL_DURATION = 250
    BOUNCE_DURATION = 350
    INERTIA_QUIET_MS = 140                  # wheel silence before the glide
    INERTIA_WINDOW = 0.15                   # seconds of samples for velocity
    INERTIA_GAIN = 0.15                     # glide seconds at measured velocity
    INERTIA_MIN_V = 60.0                    # px/s below which there is no glide
    INERTIA_MAX_DIST = 1500.0

    def __init__(self, parent=None):
        super().__init__(parent)
        self._anim = None
        self._target = None                 # last intended scroll position
        self._wheel_samples = []            # [(monotonic, px), ...]
        self._drag_y0 = None
        self._drag_v0 = 0
        self._drag_samples = []
        self._inertia_timer = QTimer(self)
        self._inertia_timer.setSingleShot(True)
        self._inertia_timer.timeout.connect(self._start_inertia)

    def wheelEvent(self, event):
        try:
            sb = self.verticalScrollBar()
            if sb is None:
                super().wheelEvent(event)
                return
            px = wheel_pixels(event, sb.singleStep())
            if px:
                self.scroll_wheel(px)
        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()

    def scroll_wheel(self, delta_px):
        """Smooth-scroll by delta_px scrollbar pixels (positive = down)."""
        if not delta_px:
            return
        sb = self.verticalScrollBar()
        if sb is None:
            return
        self._inertia_timer.stop()
        cur = sb.value() if self._anim is None else self._target
        if cur is None:
            cur = sb.value()
        target = cur + delta_px
        now = time.monotonic()
        self._wheel_samples.append((now, delta_px))
        cutoff = now - self.INERTIA_WINDOW
        self._wheel_samples = [s for s in self._wheel_samples if s[0] >= cutoff]
        mx = sb.maximum()
        if target < 0:
            self._target = 0
            self._animate(sb, sb.value(), 0, _OUT_ELASTIC, self.BOUNCE_DURATION)
        elif target > mx:
            self._target = mx
            self._animate(sb, sb.value(), mx, _OUT_ELASTIC, self.BOUNCE_DURATION)
        else:
            self._target = target
            self._animate(sb, sb.value(), target, _OUT_CUBIC, self.SCROLL_DURATION)
        self._inertia_timer.start(self.INERTIA_QUIET_MS)

    def drag_begin(self, global_y):
        """Start a grab-drag: stop animations, remember the press position."""
        self._inertia_timer.stop()
        self._wheel_samples = []
        self._stop_anim()
        sb = self.verticalScrollBar()
        self._drag_y0 = global_y
        self._drag_v0 = sb.value() if sb is not None else 0
        self._drag_samples = [(time.monotonic(), global_y)]
        self._target = self._drag_v0

    def drag_update(self, global_y):
        """Follow the pointer: value = press value - (y - press y)."""
        if self._drag_y0 is None:
            return
        sb = self.verticalScrollBar()
        if sb is None:
            return
        v = self._drag_v0 - (global_y - self._drag_y0)
        v = max(0, min(sb.maximum(), int(v)))
        self._target = v
        sb.setValue(v)
        now = time.monotonic()
        self._drag_samples.append((now, global_y))
        if len(self._drag_samples) > 24:
            del self._drag_samples[:-12]

    def drag_end(self, fling=True):
        """End the grab-drag; `fling` continues with the release velocity."""
        if self._drag_y0 is None:
            return
        now = time.monotonic()
        samples = [s for s in self._drag_samples if s[0] >= now - 0.12]
        self._drag_y0 = None
        self._drag_samples = []
        if not fling or len(samples) < 2:
            return
        dt = max(0.03, samples[-1][0] - samples[0][0])
        v = (samples[0][1] - samples[-1][1]) / dt   # value px/s
        if abs(v) < self.INERTIA_MIN_V:
            return
        self._glide(v)

    def _start_inertia(self):
        """Wheel gesture stopped: glide on with the measured velocity."""
        samples = self._wheel_samples
        if len(samples) < 2:
            return
        # keep the tail of the gesture (relative to the LAST sample — the
        # quiet period before this timer fired must not shrink the window)
        cutoff = samples[-1][0] - self.INERTIA_WINDOW
        samples = [s for s in samples if s[0] >= cutoff]
        dt = max(0.03, samples[-1][0] - samples[0][0])
        v = sum(px for _, px in samples) / dt
        self._wheel_samples = []
        if abs(v) < self.INERTIA_MIN_V:
            return
        self._glide(v)

    def _glide(self, v_px_s):
        sb = self.verticalScrollBar()
        if sb is None:
            return
        start = sb.value()
        base = self._target if (self._anim is not None and self._target is not None) else start
        dist = max(-self.INERTIA_MAX_DIST,
                   min(self.INERTIA_MAX_DIST, v_px_s * self.INERTIA_GAIN))
        mx = sb.maximum()
        end = base + dist
        bounce = end < 0 or end > mx
        end = max(0, min(mx, end))
        dur = int(max(240, min(800, abs(dist) / 3.0 + 200)))
        self._target = end
        self._animate(sb, start, end,
                      _OUT_ELASTIC if bounce else _OUT_CUBIC,
                      self.BOUNCE_DURATION if bounce else dur)

    def _animate(self, sb, start, end, easing, duration):
        self._stop_anim()
        anim = QPropertyAnimation(sb, b"value")
        anim.setDuration(max(1, int(duration)))
        anim.setStartValue(int(start))
        anim.setEndValue(int(end))
        anim.setEasingCurve(easing)
        anim.finished.connect(self._on_anim_done)
        self._anim = anim
        anim.start()

    def _stop_anim(self):
        anim = self._anim
        if anim is None:
            return
        try:
            anim.finished.disconnect(self._on_anim_done)
        except (TypeError, RuntimeError):
            pass
        anim.stop()
        self._anim = None

    def _on_anim_done(self):
        self._anim = None


class ScrollRouter(QtCore.QObject):
    """Application-level filter: plain wheel -> panel scroll, LMB+drag -> grab.

    Plain wheel over the docker always scrolls `scroll_area` (even over chips
    or sliders); modifier wheel is left to the widget under the cursor
    (Ctrl+wheel blend...); nested scroll areas keep their native wheel.  LMB
    press on empty background starts a grab-drag of the panel.
    """

    DRAG_THRESHOLD = 5.0
    _WIDGET_ROUTED = (QEvent.Type.Wheel, QEvent.Type.MouseButtonPress,
                      QEvent.Type.MouseMove, QEvent.Type.MouseButtonRelease)

    def __init__(self, scroll_area, roots):
        super().__init__(scroll_area)
        self._scroll = scroll_area
        self._roots = tuple(roots)
        self._drag = None

    def eventFilter(self, obj, event):
        et = event.type()
        # the top-level window (QWindow, not a QWidget) receives these events
        # before the widget under it; it is outside the root chain, so let it
        # pass through and do all routing on the widget-level delivery
        if et in self._WIDGET_ROUTED and not isinstance(obj, QWidget):
            return False
        if et == QEvent.Type.Wheel:
            return self._on_wheel(obj, event)
        if et == QEvent.Type.MouseButtonPress:
            return self._on_press(obj, event)
        if et == QEvent.Type.MouseMove:
            return self._on_move(obj, event)
        if et == QEvent.Type.MouseButtonRelease:
            return self._on_release(obj, event)
        return False

    # -- routing ------------------------------------------------------------

    def _on_wheel(self, obj, event):
        try:
            if event.modifiers() != _NO_MODIFIER:
                return False
            if self._drag is not None:
                self._cancel_drag("wheel")
            if not self._own_window(obj) or not self._in_root(obj):
                return False
            area = self._nearest_scroll(obj)
            if area is not None and area is not self._scroll:
                return False
            sb = self._scroll.verticalScrollBar()
            px = wheel_pixels(event, sb.singleStep() if sb is not None else 20)
            if not px:
                return False
            self._scroll.scroll_wheel(px)
            return True
        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
            return False

    def _on_press(self, obj, event):
        try:
            if event.button() != LEFT_BUTTON:
                if self._drag is not None:
                    self._cancel_drag("right-press")
                return False
            if not self._own_window(obj) or not self._in_root(obj):
                if self._drag is not None:
                    self._cancel_drag("outside")
                return False
            if is_interactive(obj):
                if self._drag is not None:
                    self._cancel_drag("interactive")
                return False
            # a stale drag (release swallowed elsewhere) must not lock us out:
            # drop it and start a fresh drag with THIS press
            if self._drag is not None:
                self._cancel_drag("replaced")
            p = global_pos(event)
            self._scroll.drag_begin(p.y())
            self._drag = {"y0": p.y(), "x0": p.x(), "moved": False, "grab": obj}
            # explicit grab: without it the canvas/Krita can swallow the
            # drag moves (or start a stroke) as soon as the pointer moves
            try:
                obj.grabMouse()
            except Exception:
                pass
            debug_log("scroll", "drag-press", type(obj).__name__, round(p.y(), 1))
            return True
        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
            return False

    def _on_move(self, obj, event):
        d = self._drag
        if d is None:
            return False
        try:
            p = global_pos(event)
            if not d["moved"]:
                if (abs(p.y() - d["y0"]) < self.DRAG_THRESHOLD
                        and abs(p.x() - d["x0"]) < self.DRAG_THRESHOLD):
                    return True
                d["moved"] = True
                debug_log("scroll", "drag-move", round(p.y() - d["y0"], 1))
            if not self._in_root(obj):
                self._cancel_drag("left-root")
                return False
            self._scroll.drag_update(p.y())
            return True
        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
            return False

    def _on_release(self, obj, event):
        d = self._drag
        if d is None:
            return False
        self._drag = None
        self._release_grab(d)
        try:
            in_root = self._in_root(obj)
            self._scroll.drag_end(fling=in_root)
            debug_log("scroll", "drag-release", "fling" if in_root else "end")
            return in_root
        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
            return False

    def _cancel_drag(self, reason=""):
        d = self._drag
        self._drag = None
        if d is not None:
            self._release_grab(d)
            debug_log("scroll", "drag-cancel", reason)
        try:
            self._scroll.drag_end(fling=False)
        except Exception:
            pass

    def _release_grab(self, d):
        g = d.get("grab")
        if g is not None:
            try:
                g.releaseMouse()
            except Exception:
                pass

    # -- helpers ------------------------------------------------------------

    def _in_root(self, obj):
        w = obj
        roots = self._roots
        while w is not None:
            for r in roots:
                if w is r:
                    return True
            w = w.parent()
        return False

    def _own_window(self, obj):
        try:
            top = obj.window()
        except Exception:
            return False
        for r in self._roots:
            if top is r.window():
                return True
        return False

    def _nearest_scroll(self, obj):
        w = obj
        while w is not None:
            if isinstance(w, QAbstractScrollArea):
                return w
            w = w.parent()
        return None
