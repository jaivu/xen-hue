"""
Auto-mix engine - mixes foreground color with canvas color using Mixbox pigment model.
Inspired by KritaColorPlus. Uses QTimer polling + mix_pigment from lib_xen.
"""

try:
    from PyQt6.QtCore import QTimer, QObject, QPoint
    from PyQt6.QtGui import QCursor, QColor
except ImportError:
    from PyQt5.QtCore import QTimer, QObject, QPoint
    from PyQt5.QtGui import QCursor, QColor

import struct


def _get_document():
    """Get active document via Krita.instance() - works in Krita 5.3.1."""
    try:
        from krita import Krita
        return Krita.instance().activeDocument()
    except Exception:
        return None


def _read_canvas_pixel(document, canvas, x, y):
    """Read a single pixel from the active node at (x, y).
    Returns (r, g, b) as 0-255 sRGB ints, or None on failure.
    """
    try:
        x = max(0, min(x, document.width() - 1))
        y = max(0, min(y, document.height() - 1))
        node = document.activeNode()
        if node is None:
            return None
        data = node.pixelData(x, y, 1, 1)
        if data is None or len(data) < 4:
            return None
        # Krita 5.3.1: pixelData returns BGRA bytes
        b_val, g_val, r_val, a_val = struct.unpack("BBBB", data[:4])
        return (r_val, g_val, b_val)
    except Exception:
        return None


_canvas_widget = None

def _find_canvas_widget():
    """Find and cache the KisOpenGLCanvas2 widget."""
    global _canvas_widget
    if _canvas_widget is not None:
        try:
            if _canvas_widget.isVisible():
                return _canvas_widget
        except RuntimeError:
            _canvas_widget = None

    try:
        from qtpy.QtWidgets import QApplication
        for w in QApplication.allWidgets():
            if type(w).__name__ == 'KisOpenGLCanvas2':
                _canvas_widget = w
                return w
    except Exception:
        pass
    return None


def _get_cursor_canvas_pos(canvas):
    """Return (canvas_x, canvas_y) for the current cursor position, or None."""
    try:
        from krita import Krita
        zoom = canvas.zoomLevel()
        if zoom <= 0:
            zoom = 1.0

        doc = Krita.instance().activeDocument()
        if doc is None:
            return None

        # Method 1: Try cached KisOpenGLCanvas2
        widget = _find_canvas_widget()
        if widget is not None:
            local_pos = widget.mapFromGlobal(QCursor.pos())
            dx = int(local_pos.x() / zoom)
            dy = int(local_pos.y() / zoom)
            if 0 <= dx < doc.width() and 0 <= dy < doc.height():
                return (dx, dy)
            # Debug: print why it failed
            import time
            now = time.time()
            if not hasattr(_get_cursor_canvas_pos, '_dbg1') or now - _get_cursor_canvas_pos._dbg1 > 5.0:
                _get_cursor_canvas_pos._dbg1 = now
                print("[auto-mix-dbg] canvas widget found but out of bounds: "
                      f"local=({local_pos.x()},{local_pos.y()}) zoom={zoom} "
                      f"doc=({dx},{dy}) docsize={doc.width()}x{doc.height()}")
        else:
            import time
            now = time.time()
            if not hasattr(_get_cursor_canvas_pos, '_dbg2') or now - _get_cursor_canvas_pos._dbg2 > 5.0:
                _get_cursor_canvas_pos._dbg2 = now
                # List what widgets we found
                from qtpy.QtWidgets import QApplication
                found = [type(w).__name__ for w in QApplication.allWidgets() if w.isVisible() and w.width() > 200]
                print(f"[auto-mix-dbg] no canvas widget. Large widgets: {found}")

        # Method 2: widgetAt fallback
        from qtpy.QtWidgets import QApplication
        widget = QApplication.widgetAt(QCursor.pos())
        if widget is not None:
            local_pos = widget.mapFromGlobal(QCursor.pos())
            dx = int(local_pos.x() / zoom)
            dy = int(local_pos.y() / zoom)
            if 0 <= dx < doc.width() and 0 <= dy < doc.height():
                return (dx, dy)

        return None
    except Exception as e:
        import time
        now = time.time()
        if not hasattr(_get_cursor_canvas_pos, '_dbg3') or now - _get_cursor_canvas_pos._dbg3 > 5.0:
            _get_cursor_canvas_pos._dbg3 = now
            print(f"[auto-mix-dbg] cursor mapping exception: {type(e).__name__}: {e}")
        return None


class AutoMixEngine(QObject):
    """Timer-based auto-mix: reads canvas color, mixes with target, sets FG."""

    POLL_MS = 40

    def __init__(self, app_ref, parent=None):
        super().__init__(parent)
        self._app = app_ref
        self._enabled = False
        self._level = 0.5
        self._mix_radius = 0
        self._target_rgb = None
        self._last_fg_rgb = None

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

    @property
    def enabled(self):
        return self._enabled

    @enabled.setter
    def enabled(self, val):
        self._enabled = bool(val)
        if self._enabled:
            self._timer.start(self.POLL_MS)
        else:
            self._timer.stop()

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

    def set_target_rgb(self, rgb):
        """Set the target (foreground) color as (r, g, b) 0-255."""
        self._target_rgb = tuple(int(max(0, min(255, v))) for v in rgb)

    def start(self):
        if self._enabled:
            self._timer.start(self.POLL_MS)

    def stop(self):
        self._timer.stop()

    def _tick(self):
        try:
            canvas = self._app.canvas
            if canvas is None:
                return
            document = _get_document()
            if document is None:
                return
            view = canvas.view()
            if view is None:
                return

            fg = view.foregroundColor()
            if fg is None:
                return
            try:
                fg_color = fg.colorForCanvas(canvas)
            except Exception:
                fg_color = fg.colorForCanvas(canvas)
            fg_rgb = (
                max(0, min(255, int(fg_color.redF() * 255))),
                max(0, min(255, int(fg_color.greenF() * 255))),
                max(0, min(255, int(fg_color.blueF() * 255))),
            )

            if self._target_rgb is None:
                self._target_rgb = fg_rgb

            pos = _get_cursor_canvas_pos(canvas)
            if pos is None:
                import time
                now = time.time()
                if not hasattr(self, '_debug_pos_last') or now - self._debug_pos_last > 3.0:
                    self._debug_pos_last = now
                    print("[auto-mix] pos=None - cursor not on canvas or mapping failed")
                return
            cx, cy = pos

            canvas_rgb = self._sample_area(document, canvas, cx, cy)
            if canvas_rgb is None:
                import time
                now = time.time()
                if not hasattr(self, '_debug_pix_last') or now - self._debug_pix_last > 3.0:
                    self._debug_pix_last = now
                    print(f"[auto-mix] pixel=None at ({cx},{cy})")
                return

            from ..lib_xen import mix_pigment
            fg_f = (self._target_rgb[0] / 255.0, self._target_rgb[1] / 255.0, self._target_rgb[2] / 255.0)
            cv_f = (canvas_rgb[0] / 255.0, canvas_rgb[1] / 255.0, canvas_rgb[2] / 255.0)

            t = self._level
            mixed = mix_pigment(fg_f, cv_f, t)
            mr = max(0, min(255, int(mixed[0] * 255)))
            mg = max(0, min(255, int(mixed[1] * 255)))
            mb = max(0, min(255, int(mixed[2] * 255)))

            import time
            now = time.time()
            if not hasattr(self, '_debug_last') or now - self._debug_last > 2.0:
                self._debug_last = now
                print(f"[auto-mix] pos=({cx},{cy}) fg={fg_rgb} canvas={canvas_rgb} mixed=({mr},{mg},{mb}) t={t:.2f}")

            if (mr, mg, mb) == self._last_fg_rgb:
                return
            self._last_fg_rgb = (mr, mg, mb)

            from ..core.utils import q_to_managed_color
            qc = QColor.fromRgbF(mr / 255.0, mg / 255.0, mb / 255.0)
            managed = q_to_managed_color(canvas, qc)
            view.setForeGroundColor(managed)

        except Exception as e:
            import time
            now = time.time()
            if not hasattr(self, '_debug_err_last') or now - self._debug_err_last > 5.0:
                self._debug_err_last = now
                print(f"[auto-mix] ERROR: {type(e).__name__}: {e}")

    def _sample_area(self, document, canvas, cx, cy):
        """Sample canvas color at position, optionally averaging within radius."""
        if self._mix_radius <= 0:
            return _read_canvas_pixel(document, canvas, cx, cy)

        r, g, b, n = 0, 0, 0, 0
        radius = self._mix_radius
        step = max(1, radius // 2)
        for dy in range(-radius, radius + 1, step):
            for dx in range(-radius, radius + 1, step):
                px = cx + dx
                py = cy + dy
                sample = _read_canvas_pixel(document, canvas, px, py)
                if sample is not None:
                    r += sample[0]
                    g += sample[1]
                    b += sample[2]
                    n += 1
        if n == 0:
            return None
        return (r // n, g // n, b // n)
