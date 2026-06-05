"""
Auto-mix engine - OFF and PER DAB modes.
Uses Mixbox pigment mixing via lib_xen with mix strength control.

Shadow variable model (inspired by KritaColorPlus):
  base_color = shadow variable — artist's intended color, never modified by timer
  The timer writes mixed color directly to Krita's FG selector.
  FG is restored to base_color only on: canvas-leave, toggle-off, mode-to-off.
  No per-stroke restore needed — eliminates race conditions.
"""

try:
    from PyQt6.QtCore import QTimer, QObject
    from PyQt6.QtGui import QCursor, QColor
except ImportError:
    from PyQt5.QtCore import QTimer, QObject
    from PyQt5.QtGui import QCursor, QColor

import struct
import math

_EMPTY_THRESHOLD = 10

_QUALITY_DIST = {
    "low": 10,
    "medium": 5,
    "high": 2,
    "ultra": 0,
}


def _get_document():
    try:
        from krita import Krita
        return Krita.instance().activeDocument()
    except Exception:
        return None


def _read_canvas_pixel(document, x, y):
    try:
        x = max(0, min(x, document.width() - 1))
        y = max(0, min(y, document.height() - 1))
        node = document.activeNode()
        if node is None:
            return None
        data = node.pixelData(x, y, 1, 1)
        if data is None or len(data) < 4:
            return None
        b_val, g_val, r_val, a_val = struct.unpack("BBBB", data[:4])
        return (r_val, g_val, b_val, a_val)
    except Exception:
        return None


_canvas_widget = None


def _find_canvas_widget():
    global _canvas_widget
    if _canvas_widget is not None:
        try:
            if _canvas_widget.isVisible():
                return _canvas_widget
        except RuntimeError:
            _canvas_widget = None
    try:
        from PyQt5.QtWidgets import QApplication
    except ImportError:
        from PyQt6.QtWidgets import QApplication
    for w in QApplication.allWidgets():
        if type(w).__name__ == 'QOpenGLWidget' and w.width() > 300:
            _canvas_widget = w
            return w
    return None


def _get_cursor_canvas_pos(canvas):
    try:
        zoom = canvas.zoomLevel()
        if zoom <= 0:
            zoom = 1.0
        doc = _get_document()
        if doc is None:
            return None
        widget = _find_canvas_widget()
        if widget is None:
            return None
        local_pos = widget.mapFromGlobal(QCursor.pos())
        offset_x = (widget.width() - doc.width() * zoom) / 2.0
        offset_y = (widget.height() - doc.height() * zoom) / 2.0
        dx = int((local_pos.x() - offset_x) / zoom)
        dy = int((local_pos.y() - offset_y) / zoom)
        if 0 <= dx < doc.width() and 0 <= dy < doc.height():
            return (dx, dy)
        return None
    except Exception:
        return None


def _color_diff_rgb(c1, c2):
    if c1 is None or c2 is None:
        return float('inf')
    dr = c1[0] - c2[0]
    dg = c1[1] - c2[1]
    db = c1[2] - c2[2]
    return dr * dr + dg * dg + db * db


def _distance_xy(p1, p2):
    if p1 is None or p2 is None:
        return float('inf')
    dx = p1[0] - p2[0]
    dy = p1[1] - p2[1]
    return math.sqrt(dx * dx + dy * dy)


class AutoMixEngine(QObject):
    """Timer-based auto-mix with OFF and PER DAB modes and color ownership protection."""

    POLL_MS = 40
    _active_engine = None
    _all_engines = []  # Track all engine instances for cross-engine kill

    def __init__(self, app_ref, parent=None):
        super().__init__(parent)
        self._app = app_ref
        self._mode = "off"
        self._level = 0.5
        self._mix_radius = 0
        self._quality = "medium"
        self._mix_strength = 100  # 0-100, default 100

        # Color ownership: base_color is the artist's selected color
        self._base_color_rgb = None
        self._paint_color_rgb = None
        self._is_mixing = False
        self._last_fg_rgb = None
        self._painting = False
        self._tick_active = False

        # Per-dab cache
        self._dab_cache_canvas_rgb = None
        self._dab_cache_result_rgb = None
        self._dab_cache_cursor_pos = None

        AutoMixEngine._all_engines.append(self)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

        # Connect to Krita painting signals
        self._signal_view = None
        self._event_filter_widget = None
        self._connect_painting_signals()

    def _disconnect_painting_signals(self):
        """Disconnect painting signals and remove event filter from old canvas."""
        try:
            if hasattr(self, '_signal_view') and self._signal_view is not None:
                try:
                    self._signal_view.paintingStarted.disconnect(self._on_painting_started)
                except (TypeError, RuntimeError):
                    pass
                try:
                    self._signal_view.paintingFinished.disconnect(self._on_painting_finished)
                except (TypeError, RuntimeError):
                    pass
                self._signal_view = None
            if hasattr(self, '_event_filter_widget') and self._event_filter_widget is not None:
                try:
                    self._event_filter_widget.removeEventFilter(self)
                except (TypeError, RuntimeError):
                    pass
                self._event_filter_widget = None
        except Exception:
            pass

    def _connect_painting_signals(self):
        """Connect to Krita canvas signals and install event filter for leave detection.

        Safe to call multiple times — disconnects old connections first.
        """
        self._disconnect_painting_signals()
        try:
            from krita import Krita
            krita = Krita.instance()
            window = krita.activeWindow()
            if window is None:
                return
            view = window.activeView()
            if view is None:
                return
            canvas = view.canvas()
            if canvas is None:
                return
            v = canvas.view()
            if v is None:
                return
            if hasattr(v, 'paintingStarted'):
                v.paintingStarted.connect(self._on_painting_started)
                self._signal_view = v
            if hasattr(v, 'paintingFinished'):
                v.paintingFinished.connect(self._on_painting_finished)
            # Install event filter on canvas widget for leave-to-restore
            widget = _find_canvas_widget()
            if widget is not None:
                widget.installEventFilter(self)
                self._event_filter_widget = widget
        except Exception:
            pass

    def _on_painting_started(self):
        self._painting = True

    def _on_painting_finished(self, cancelled=False):
        self._painting = False

    def _on_canvas_leave(self):
        """Restore FG to shadow when mouse leaves canvas (KritaColorPlus pattern)."""
        if self._mode != "off" and self._base_color_rgb is not None:
            self.restore_fg()

    def eventFilter(self, obj, event):
        try:
            from PyQt6.QtCore import QEvent
        except ImportError:
            from PyQt5.QtCore import QEvent
        if event.type() == QEvent.Leave:
            self._on_canvas_leave()
        return super().eventFilter(obj, event)

    def _read_fg_rgb(self):
        """Read current FG color as RGB tuple."""
        try:
            canvas = self._app.canvas
            if canvas is None:
                return None
            view = canvas.view()
            if view is None:
                return None
            fg = view.foregroundColor()
            if fg is None:
                return None
            fg_color = fg.colorForCanvas(canvas)
            return (
                max(0, min(255, int(fg_color.redF() * 255))),
                max(0, min(255, int(fg_color.greenF() * 255))),
                max(0, min(255, int(fg_color.blueF() * 255))),
            )
        except Exception:
            return None

    def _capture_base_color(self):
        """Read FG and store as base_color. Call when user explicitly picks a color."""
        rgb = self._read_fg_rgb()
        if rgb is not None:
            self._base_color_rgb = rgb
            self._paint_color_rgb = None
            self._last_fg_rgb = None
            self._dab_cache_canvas_rgb = None
            self._dab_cache_result_rgb = None
            self._dab_cache_cursor_pos = None

    def restore_fg(self):
        """Restore FG to base_color. Safe to call externally."""
        if self._base_color_rgb is None:
            return
        try:
            canvas = self._app.canvas
            if canvas is None:
                return
            view = canvas.view()
            if view is None:
                return
            from ..core.utils import q_to_managed_color
            r, g, b = self._base_color_rgb
            qc = QColor.fromRgbF(r / 255.0, g / 255.0, b / 255.0)
            managed = q_to_managed_color(canvas, qc)
            self._is_mixing = True
            try:
                view.setForeGroundColor(managed)
            finally:
                self._is_mixing = False
            self._last_fg_rgb = None
        except Exception:
            self._is_mixing = False

    @property
    def base_color_rgb(self):
        return self._base_color_rgb

    @property
    def mode(self):
        return self._mode

    @mode.setter
    def mode(self, val):
        new_mode = str(val) if val in ("off", "dab") else "off"
        if new_mode == self._mode:
            return
        old_mode = self._mode
        self._mode = new_mode
        if self._mode == "off":
            self._tick_active = False
            try:
                self._timer.timeout.disconnect(self._tick)
            except (TypeError, RuntimeError):
                pass
            self._timer.stop()
            if old_mode != "off":
                self.restore_fg()
            self._reset_cache()
            self._base_color_rgb = None
            AutoMixEngine._active_engine = None
        else:
            if old_mode == "off":
                self._capture_base_color()
            self._reset_cache()
            # Kill all other engines immediately — don't wait for zombie detection
            for eng in list(AutoMixEngine._all_engines):
                if eng is not self and eng._mode != "off":
                    eng._mode = "off"
                    eng._tick_active = False
                    eng._disconnect_painting_signals()
                    try:
                        eng.restore_fg()
                    except Exception:
                        pass
                    eng._reset_cache()
                    try:
                        eng._timer.timeout.disconnect(eng._tick)
                    except (TypeError, RuntimeError):
                        pass
                    eng._timer.stop()
            try:
                self._timer.timeout.connect(self._tick)
            except (TypeError, RuntimeError):
                pass
            self._timer.start(self.POLL_MS)
            AutoMixEngine._active_engine = self

    @property
    def enabled(self):
        return self._mode != "off"

    @enabled.setter
    def enabled(self, val):
        if val:
            if self._mode == "off":
                self.mode = "dab"
        else:
            self.mode = "off"

    @property
    def level(self):
        return self._level

    @level.setter
    def level(self, val):
        self._level = max(0.0, min(1.0, float(val)))

    @property
    def mix_radius(self):
        return self._mix_radius

    @mix_radius.setter
    def mix_radius(self, val):
        self._mix_radius = max(0, int(val))

    @property
    def quality(self):
        return self._quality

    @quality.setter
    def quality(self, val):
        if val in ("low", "medium", "high", "ultra"):
            self._quality = val

    @property
    def mix_strength(self):
        return self._mix_strength

    @mix_strength.setter
    def mix_strength(self, val):
        self._mix_strength = max(0, min(100, int(val)))

    def set_target_rgb(self, rgb):
        self._base_color_rgb = tuple(int(max(0, min(255, v))) for v in rgb)

    def set_base_color_from_pick(self, r, g, b):
        """Called when user explicitly picks a color (chip, palette, etc.).

        Updates base_color immediately and resets mixing cache so the next
        dab uses the freshly picked color as the artist's intent.
        """
        new_rgb = (int(max(0, min(255, r))), int(max(0, min(255, g))), int(max(0, min(255, b))))
        if new_rgb == self._base_color_rgb:
            return
        self._base_color_rgb = new_rgb
        self._paint_color_rgb = None
        self._last_fg_rgb = None
        self._dab_cache_canvas_rgb = None
        self._dab_cache_result_rgb = None
        self._dab_cache_cursor_pos = None

    def start(self):
        if self._mode != "off":
            self._timer.start(self.POLL_MS)

    def stop(self):
        self._timer.stop()

    def _reset_cache(self):
        self._paint_color_rgb = None
        self._last_fg_rgb = None
        self._dab_cache_canvas_rgb = None
        self._dab_cache_result_rgb = None
        self._dab_cache_cursor_pos = None

    def _tick(self):
        if AutoMixEngine._active_engine is not self:
            try:
                self._timer.timeout.disconnect(self._tick)
            except (TypeError, RuntimeError):
                pass
            self._timer.stop()
            self._mode = "off"
            self._tick_active = False
            return
        if self._mode == "off":
            self._timer.stop()
            return
        if self._tick_active:
            return
        self._tick_active = True
        try:
            canvas = self._app.canvas
            if canvas is None:
                return
            if self._mode == "off":
                return

            if not self._is_mixing:
                current_fg = self._read_fg_rgb()
                if current_fg is not None:
                    if self._base_color_rgb is None:
                        self._base_color_rgb = current_fg
                    elif current_fg != self._paint_color_rgb and current_fg != self._base_color_rgb:
                        self._base_color_rgb = current_fg
                        self._paint_color_rgb = None
                        self._last_fg_rgb = None
                        self._dab_cache_canvas_rgb = None
                        self._dab_cache_result_rgb = None
                        self._dab_cache_cursor_pos = None

            if self._base_color_rgb is None:
                return

            document = _get_document()
            if document is None:
                return
            view = canvas.view()
            if view is None:
                return

            pos = _get_cursor_canvas_pos(canvas)
            if pos is None:
                return
            cx, cy = pos

            if self._mode == "dab":
                self._tick_dab(document, view, canvas, cx, cy)

        except Exception:
            pass
        finally:
            self._tick_active = False

    def _tick_dab(self, document, view, canvas, cx, cy):
        if self._mode != "dab":
            return
        canvas_rgb = self._sample_area(document, cx, cy)
        if canvas_rgb is None:
            return

        r, g, b, a = canvas_rgb
        if a < _EMPTY_THRESHOLD:
            return
        if r + g + b < _EMPTY_THRESHOLD:
            return

        if not self._mode == "dab":
            return

        cursor_pos = (cx, cy)
        dist = _distance_xy(cursor_pos, self._dab_cache_cursor_pos)
        min_dist = _QUALITY_DIST.get(self._quality, 5)

        canvas_similar = _color_diff_rgb(
            (r, g, b), self._dab_cache_canvas_rgb
        ) < 2500

        if canvas_similar and dist < min_dist:
            if self._dab_cache_result_rgb is not None:
                if self._dab_cache_result_rgb != self._last_fg_rgb:
                    self._last_fg_rgb = self._dab_cache_result_rgb
                    self._paint_color_rgb = self._dab_cache_result_rgb
                    self._apply_fg_color(canvas, view, self._dab_cache_result_rgb)
                return

        mixed = self._mix_colors(self._base_color_rgb, (r, g, b))
        if mixed is None:
            return

        self._dab_cache_canvas_rgb = (r, g, b)
        self._dab_cache_result_rgb = mixed
        self._dab_cache_cursor_pos = cursor_pos

        if mixed == self._last_fg_rgb:
            return
        self._last_fg_rgb = mixed
        self._paint_color_rgb = mixed

        self._apply_fg_color(canvas, view, mixed)

    def _mix_colors(self, base_rgb, canvas_rgb):
        try:
            from ..lib_xen import mix_pigment
            base_f = (base_rgb[0] / 255.0, base_rgb[1] / 255.0, base_rgb[2] / 255.0)
            cv_f = (canvas_rgb[0] / 255.0, canvas_rgb[1] / 255.0, canvas_rgb[2] / 255.0)
            mixbox_result = mix_pigment(base_f, cv_f, 1.0)
            strength = self._mix_strength / 100.0
            lerped = (
                base_f[0] + strength * (mixbox_result[0] - base_f[0]),
                base_f[1] + strength * (mixbox_result[1] - base_f[1]),
                base_f[2] + strength * (mixbox_result[2] - base_f[2]),
            )
            mr = max(0, min(255, int(lerped[0] * 255)))
            mg = max(0, min(255, int(lerped[1] * 255)))
            mb = max(0, min(255, int(lerped[2] * 255)))
            return (mr, mg, mb)
        except Exception:
            return None

    def _apply_fg_color(self, canvas, view, rgb_tuple):
        if self._mode != "dab":
            return
        try:
            from ..core.utils import q_to_managed_color
            mr, mg, mb = rgb_tuple
            qc = QColor.fromRgbF(mr / 255.0, mg / 255.0, mb / 255.0)
            managed = q_to_managed_color(canvas, qc)
            self._is_mixing = True
            try:
                view.setForeGroundColor(managed)
            finally:
                self._is_mixing = False
        except Exception:
            self._is_mixing = False

    def _sample_area(self, document, cx, cy):
        if self._mix_radius <= 0:
            return _read_canvas_pixel(document, cx, cy)

        r, g, b, a, n = 0, 0, 0, 0, 0
        radius = self._mix_radius
        step = max(1, radius // 2)
        for dy in range(-radius, radius + 1, step):
            for dx in range(-radius, radius + 1, step):
                sample = _read_canvas_pixel(document, cx + dx, cy + dy)
                if sample is not None:
                    r += sample[0]
                    g += sample[1]
                    b += sample[2]
                    a += sample[3]
                    n += 1
        if n == 0:
            return None
        return (r // n, g // n, b // n, a // n)
