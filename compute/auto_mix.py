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
    from PyQt6.QtCore import QTimer, QObject, QEvent as _QEvent, Qt as _Qt6
    from PyQt6.QtGui import QCursor, QColor
    from PyQt6.QtWidgets import QApplication as _QApplication, QFrame
except ImportError:
    from PyQt5.QtCore import QTimer, QObject, QEvent as _QEvent, Qt as _Qt6
    from PyQt5.QtGui import QCursor, QColor
    from PyQt5.QtWidgets import QApplication as _QApplication, QFrame

import struct
import math
import time

try:
    from ..lib_xen import mix_pigment as _mix_pigment
except ImportError:
    _mix_pigment = None

_mixbox_warned = False

try:
    from ..core.utils import q_to_managed_color as _q_to_managed_color
except ImportError:
    _q_to_managed_color = None

try:
    from .material_bias import apply_material_bias as _apply_material_bias
except ImportError:
    _apply_material_bias = None

_EMPTY_THRESHOLD = 3
_NON_PAINT_TOOL_FRAGMENTS = ('Select', 'Move', 'Zoom', 'Pan', 'ColorPicker', 'Measure', 'Reference', 'Grid')

try:
    from .color_kernel import rgb_to_oklch as _rgb_to_oklch
except ImportError:
    _rgb_to_oklch = None

_QUALITY_DIST = {
    "low": 10,
    "medium": 5,
    "high": 2,
    "ultra": 0,
}

def _get_krita():
    try:
        from krita import Krita
        return Krita
    except ImportError:
        return None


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
        data = None
        try:
            proj = document.projection()
            if proj is not None:
                data = proj.pixelData(x, y, 1, 1)
        except Exception:
            pass
        if data is None or len(data) < 4:
            # Fallback: try active node directly
            try:
                node = document.activeNode()
                if node is not None:
                    data = node.pixelData(x, y, 1, 1)
            except Exception:
                pass
        if data is None or len(data) < 4:
            return None
        b_val, g_val, r_val, a_val = struct.unpack("BBBB", data[:4])
        return (r_val, g_val, b_val, a_val)
    except Exception:
        return None


def _read_canvas_pixel_below(document, x, y):
    """Read RGB(A) at (x,y) from the node directly below the active node.

    Non-destructive value colorize: paint on a layer above the grayscale and
    read the source value from the layer below instead of the composite
    projection (which would include freshly-painted colorized dabs).
    Returns None when no readable sibling layer exists below.

    The Krita scripting API has no previousSibling(); sibling order is read
    via parentNode().childNodes(), where index 0 is the bottom-most layer.
    """
    try:
        x = max(0, min(x, document.width() - 1))
        y = max(0, min(y, document.height() - 1))
        node = document.activeNode()
        if node is None:
            return None
        from .value_colorize import get_layer_below
        below = get_layer_below(node)
        if below is None:
            return None
        data = below.pixelData(x, y, 1, 1)
        if data is None or len(data) < 4:
            return None
        b_val, g_val, r_val, a_val = struct.unpack("BBBB", data[:4])
        return (r_val, g_val, b_val, a_val)
    except Exception:
        return None


def _is_empty_canvas_at(document, x, y):
    """Return True if canvas has no paint at (x,y)."""
    try:
        data = None
        try:
            proj = document.projection()
            if proj is not None:
                data = proj.pixelData(x, y, 1, 1)
        except Exception:
            pass
        if data is None or len(data) < 4:
            try:
                node = document.activeNode()
                if node is not None:
                    data = node.pixelData(x, y, 1, 1)
            except Exception:
                pass
        if data is None or len(data) < 4:
            return True
        _, _, _, a = struct.unpack("BBBB", data[:4])
        return a < _EMPTY_THRESHOLD
    except Exception:
        return True


def _is_empty_canvas_below(document, x, y):
    """Return True if the node directly below the active node has no paint
    at (x,y). Smudge sources its color from the layer below the active node,
    so it must check that layer rather than the composite projection."""
    try:
        x = max(0, min(x, document.width() - 1))
        y = max(0, min(y, document.height() - 1))
        node = document.activeNode()
        if node is None:
            return True
        from .value_colorize import get_layer_below
        below = get_layer_below(node)
        if below is None:
            return True
        data = below.pixelData(x, y, 1, 1)
        if data is None or len(data) < 4:
            return True
        _, _, _, a = struct.unpack("BBBB", data[:4])
        return a < _EMPTY_THRESHOLD
    except Exception:
        return True


def _get_q_view(view):
    try:
        window = view.window()
        q_window = window.qwindow()
        q_stacked = q_window.centralWidget()
        try:
            from PyQt6.QtWidgets import QMdiArea
        except ImportError:
            from PyQt5.QtWidgets import QMdiArea
        q_mdi = q_stacked.findChild(QMdiArea)
        for v, q_mv in zip(window.views(), q_mdi.subWindowList()):
            if v == view:
                return q_mv.widget()
        return None
    except Exception:
        return None


def _get_q_canvas(q_view):
    try:
        from PyQt6.QtWidgets import QAbstractScrollArea
    except ImportError:
        from PyQt5.QtWidgets import QAbstractScrollArea
    try:
        scroll = q_view.findChild(QAbstractScrollArea)
        vp = scroll.viewport()
        for child in vp.children():
            cn = child.metaObject().className()
            if cn.startswith('Kis') and 'Canvas' in cn:
                return child
        return None
    except Exception:
        return None



def _get_cursor_canvas_pos(canvas, doc=None, local_pos=None):
    """Map cursor to canvas pixel coords using QTransform via KisCanvas widget.

    local_pos: optional widget-local point (from canvas events). When provided,
    it's used instead of the global QCursor so tablet strokes track the pen.
    """
    try:
        if doc is None:
            doc = _get_document()
        if doc is None:
            return None
        from krita import Krita
        app = Krita.instance()
        view = app.activeWindow().activeView()
        if view is None:
            return None

        # Quick try: QGraphicsView.mapToScene if available (uses global cursor;
        # not used for tablet pen tracking, which maps q_canvas-local coords)
        if hasattr(view, 'mapFromGlobal') and local_pos is None:
            try:
                local = view.mapFromGlobal(QCursor.pos())
                if hasattr(view, 'mapToScene'):
                    scene = view.mapToScene(local)
                    dx, dy = int(scene.x()), int(scene.y())
                    if hasattr(canvas, 'mirror') and canvas.mirror():
                        dx = doc.width() - 1 - dx
                    if 0 <= dx < doc.width() and 0 <= dy < doc.height():
                        return (dx, dy)
            except Exception:
                pass

        # Main: original Seguso QTransform via KisCanvas widget
        q_view = _get_q_view(view)
        if q_view is None:
            return None
        q_canvas = _get_q_canvas(q_view)
        if q_canvas is None:
            return None
        try:
            from PyQt6.QtWidgets import QAbstractScrollArea
        except ImportError:
            from PyQt5.QtWidgets import QAbstractScrollArea
        try:
            from PyQt6.QtGui import QTransform
        except ImportError:
            from PyQt5.QtGui import QTransform
        area = q_view.findChild(QAbstractScrollArea)
        if area is None:
            return None
        def _off(sc):
            mid = (sc.minimum() + sc.maximum()) / 2.0
            return -(sc.value() - mid)
        zoom = canvas.zoomLevel()
        if zoom <= 0:
            zoom = 1.0
        xf = QTransform()
        xf.translate(_off(area.horizontalScrollBar()), _off(area.verticalScrollBar()))
        xf.rotate(canvas.rotation())
        xf.scale(zoom, zoom)
        xf_inv, _ = xf.inverted()
        try:
            from PyQt6.QtCore import QPointF
        except ImportError:
            from PyQt5.QtCore import QPointF
        if local_pos is not None:
            local = QPointF(local_pos[0], local_pos[1])
        else:
            local = q_canvas.mapFromGlobal(QCursor.pos())
        center = q_canvas.rect().center()
        result = xf_inv.map(QPointF(local) - QPointF(center))
        dx = int(result.x() + 0.5 * doc.width())
        dy = int(result.y() + 0.5 * doc.height())
        if hasattr(canvas, 'mirror') and canvas.mirror():
            dx = doc.width() - 1 - dx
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
        self._mix_radius = 0
        self._quality = "medium"
        self._mix_strength = 100  # 0-100, default 100

        # Color ownership: base_color is the artist's selected color
        self._base_color_rgb = None
        self._paint_color_rgb = None
        self._is_mixing = False
        self._last_fg_rgb = None
        self._tick_active = False
        self.suppress_mixing = False
        self.auto_radius = False
        self.smudge_mode = False
        self._value_colorize = False
        self._value_colorize_sensitivity = 0  # 0-100, tonal contrast amplification
        self._value_colorize_layer_below = False  # read source from layer below active node
        self._smudge_color = None


        # Velocity tracking
        self._last_pos = None
        self._last_pos_time = 0.0
        self._current_velocity = 0.0  # px/s

        # Tablet pen tracking: widget-local pos captured from canvas events,
        # used instead of QCursor so live value-colorize follows the pen mid-stroke
        self._pen_local_pos = None
        self._pen_is_tablet = False  # True once a tablet event starts a session

        # Stroke-active: True only while the user is actually painting
        # (mouse button / pen tip down). Smudge must not auto-pick the canvas
        # color into the FG while merely hovering.
        self._stroke_active = False

        # Per-dab cache
        self._dab_cache_canvas_rgb = None
        self._dab_cache_result_rgb = None
        self._dab_cache_cursor_pos = None

        # Smudge cursor preview
        self._smudge_preview_rgb = None
        self._preview_widget = None

        AutoMixEngine._all_engines = [e for e in AutoMixEngine._all_engines if e is not None]
        AutoMixEngine._all_engines.append(self)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

        # Install event filter for leave detection
        self._event_filter_widget = None
        self._connect_painting_signals()

    def _disconnect_painting_signals(self):
        """Disconnect painting signals and remove event filter from old canvas."""
        try:
            if hasattr(self, '_event_filter_widget') and self._event_filter_widget is not None:
                try:
                    self._event_filter_widget.removeEventFilter(self)
                except (TypeError, RuntimeError):
                    pass
                self._event_filter_widget = None
        except Exception:
            pass

    def _connect_painting_signals(self):
        """Install event filter on canvas widget for leave detection.

        Safe to call multiple times — disconnects old connections first.
        """
        self._disconnect_painting_signals()
        try:
            from krita import Krita
            app = Krita.instance()
            view = app.activeWindow().activeView()
            if view is None:
                return
            q_view = _get_q_view(view)
            if q_view is None:
                return
            q_canvas = _get_q_canvas(q_view)
            if q_canvas is None:
                return
            q_canvas.installEventFilter(self)
            self._event_filter_widget = q_canvas
        except Exception:
            pass

    def _on_canvas_leave(self):
        """Restore FG to shadow when mouse leaves canvas (KritaColorPlus pattern)."""
        try:
            from ..core.debug import debug_log
            debug_log("[XEN-HUE _on_canvas_leave]",
                      "mode=", self._mode,
                      "value_colorize=", self._value_colorize,
                      "base=", self._base_color_rgb)
        except Exception:
            pass
        self._pen_local_pos = None
        self._pen_is_tablet = False
        self._stroke_active = False
        self._smudge_color = None
        self._smudge_preview_rgb = None
        self._hide_preview()
        if self._mode != "off" and self._base_color_rgb is not None:
            self.restore_fg()

    def _ensure_preview_widget(self):
        if self._preview_widget is not None:
            return
        try:
            w = QFrame()
            w.setWindowFlags(_Qt6.WindowType.Tool | _Qt6.WindowType.FramelessWindowHint)
            w.setAttribute(_Qt6.WidgetAttribute.WA_TranslucentBackground)
            w.setAttribute(_Qt6.WidgetAttribute.WA_TransparentForMouseEvents)
            w.setFixedSize(24, 24)
            w.setStyleSheet("QFrame{background:transparent;border:none;}")
            inner = QFrame(w)
            inner.setGeometry(1, 1, 22, 22)
            inner.setStyleSheet(
                "QFrame{"
                "border:1px solid #D3C6AA;"
                "border-radius:2px;"
                "background:#000000;"
                "}"
            )
            w._inner = inner
            self._preview_widget = w
        except Exception as e:
            print(f"[xen_hue] preview widget error: {e}")
            self._preview_widget = None

    def _show_preview(self, rgb, sx, sy):
        self._ensure_preview_widget()
        w = self._preview_widget
        if w is None:
            return
        hex_color = "#%02x%02x%02x" % rgb
        w._inner.setStyleSheet(
            "QFrame{"
            "border:1px solid #D3C6AA;"
            "border-radius:2px;"
            "background:%s;"
            "}" % hex_color
        )
        w.move(sx + 16, sy + 16)
        w.show()
        w.raise_()

    def _hide_preview(self):
        if self._preview_widget is not None:
            self._preview_widget.hide()

    def _update_smudge_preview(self, document, cx, cy):
        if not self.smudge_mode:
            self._hide_preview()
            return
        if _is_empty_canvas_below(document, cx, cy):
            self._hide_preview()
            return
        saved_radius = self._mix_radius
        try:
            view = document.activeView()
            if view is not None:
                bs = view.brushSize()
                self._mix_radius = max(1, int(bs // 6))
        except Exception:
            self._mix_radius = 1
        sample = self._sample_area_below(document, cx, cy)
        self._mix_radius = saved_radius
        if sample is None:
            self._hide_preview()
            return
        r, g, b, a = sample
        if a < _EMPTY_THRESHOLD or r + g + b < _EMPTY_THRESHOLD:
            self._hide_preview()
            return

        from_color = self._smudge_color or (r, g, b)
        eff_strength = self._mix_strength / 100.0
        if self._current_velocity > 200:
            fade = max(0.3, 1.0 - (self._current_velocity - 200) / 2000)
            eff_strength *= fade
        t = eff_strength * 0.5
        if _mix_pigment is not None:
            base_f = (from_color[0] / 255.0, from_color[1] / 255.0, from_color[2] / 255.0)
            cv_f = (r / 255.0, g / 255.0, b / 255.0)
            mixed_f = _mix_pigment(base_f, cv_f, t)
            mixed = (
                max(0, min(255, int(mixed_f[0] * 255 + 0.5))),
                max(0, min(255, int(mixed_f[1] * 255 + 0.5))),
                max(0, min(255, int(mixed_f[2] * 255 + 0.5))),
            )
        else:
            mixed = (
                int(from_color[0] * 0.65 + r * 0.35),
                int(from_color[1] * 0.65 + g * 0.35),
                int(from_color[2] * 0.65 + b * 0.35),
            )

        self._smudge_preview_rgb = mixed

        # position near cursor — map to screen coords
        try:
            _Krita = _get_krita()
            if _Krita is not None:
                app = _Krita.instance()
                v = app.activeWindow().activeView()
                qv = _get_q_view(v)
                if qv is not None:
                    qc = _get_q_canvas(qv)
                    if qc is not None:
                        screen_pos = qc.mapToGlobal(qc.mapFromGlobal(QCursor.pos()))
                        sx, sy = screen_pos.x(), screen_pos.y()
                        self._show_preview(mixed, sx, sy)
                        return
        except Exception:
            pass
        # fallback: use absolute cursor pos
        p = QCursor.pos()
        self._show_preview(mixed, p.x(), p.y())

    def _tick_preview_only(self):
        """Timer tick when smudge is on but auto-mix mode is off — just update preview."""
        try:
            canvas = self._app.canvas
            if canvas is None:
                self._hide_preview()
                return
            document = _get_document()
            if document is None:
                self._hide_preview()
                return
            view = canvas.view()
            if view is None:
                self._hide_preview()
                return
            try:
                tool_id = view.currentTool()
                if tool_id and any(frag in tool_id for frag in _NON_PAINT_TOOL_FRAGMENTS):
                    self._hide_preview()
                    return
            except Exception:
                pass
            pos = _get_cursor_canvas_pos(canvas, doc=document)
            if pos is None:
                self._hide_preview()
                return
            cx, cy = pos
            self._update_smudge_preview(document, cx, cy)
        except Exception:
            self._hide_preview()

    def refresh_preview_now(self):
        """Immediately show the smudge preview at the current cursor position.

        Called when smudge is toggled on so the color under the brush appears
        right away instead of waiting for the next timer tick.
        """
        if not self.smudge_mode:
            self._hide_preview()
            return
        try:
            document = _get_document()
            if document is None:
                self._hide_preview()
                return
            canvas = self._app.canvas
            if canvas is None:
                self._hide_preview()
                return
            pos = _get_cursor_canvas_pos(canvas, doc=document)
            if pos is None:
                self._hide_preview()
                return
            cx, cy = pos
            self._update_smudge_preview(document, cx, cy)
        except Exception:
            self._hide_preview()

    def _capture_pen_pos(self, event):
        """Store the pen's widget-local position from a canvas event.

        QCursor.pos() doesn't track a tablet pen during a stroke, so live
        value-colorize uses this captured position instead.
        """
        try:
            if hasattr(event, 'position'):
                p = event.position()
                self._pen_local_pos = (p.x(), p.y())
            else:
                p = event.pos()
                self._pen_local_pos = (p.x(), p.y())
        except Exception:
            pass

    def eventFilter(self, obj, event):
        etype = event.type()
        try:
            try:
                if etype in (_QEvent.Type.TabletMove, _QEvent.Type.TabletPress):
                    self._pen_is_tablet = True
                    self._capture_pen_pos(event)
                elif etype == _QEvent.Type.MouseMove:
                    if self._pen_is_tablet:
                        pass  # tablet session: mouse events are synthesized, ignore
                    else:
                        self._capture_pen_pos(event)
            except AttributeError:
                pass
            if etype == _QEvent.Type.Leave:
                self._on_canvas_leave()
            elif etype == _QEvent.Type.MouseButtonPress:
                self._smudge_color = None
                self._last_pos = None
                try:
                    is_left = event.button() == _Qt6.MouseButton.LeftButton
                    is_ctrl = _QApplication.keyboardModifiers() & _Qt6.KeyboardModifier.ControlModifier
                except AttributeError:
                    is_left = event.button() == _Qt6.MouseButton.LeftButton
                    is_ctrl = _QApplication.keyboardModifiers() & _Qt6.KeyboardModifier.ControlModifier
                if is_left and is_ctrl:
                    # Only hijack CTRL+Click when we actually need the custom
                    # eyedropper (to set base color). When auto-mix is off and
                    # value-colorize is off, pass through so Krita's native
                    # color picker keeps full control.
                    if self._mode != "off" or self._value_colorize:
                        self._eyedrop_at_cursor(event.pos())
                elif is_left and self._mode == "dab" and self._base_color_rgb is not None and not self.smudge_mode:
                    self._stroke_start_mix()
                if is_left:
                    self._stroke_active = True
            elif etype in (_QEvent.Type.MouseButtonRelease, _QEvent.Type.TabletRelease):
                self._stroke_active = False
            elif etype == _QEvent.Type.TabletPress:
                self._stroke_active = True
        except Exception:
            import traceback
            traceback.print_exc()
        return super().eventFilter(obj, event)

    def _eyedrop_at_cursor(self, widget_pos):
        """CTRL+Click eyedropper: read canvas pixel at click position, set as FG."""
        try:
            canvas = self._app.canvas
            if canvas is None:
                return
            doc = _get_document()
            if doc is None:
                return
            pos = _get_cursor_canvas_pos(canvas, doc=doc)
            if pos is None:
                return
            cx, cy = pos
            pixel = _read_canvas_pixel(doc, cx, cy)
            if pixel is None:
                return
            r, g, b = pixel[0], pixel[1], pixel[2]
            qc = QColor.fromRgb(r, g, b)
            managed = _q_to_managed_color(canvas, qc)
            self._app.try_set_foreground_color(managed)
            if self._mode != "off":
                self.set_base_color_from_pick(r, g, b)
        except Exception:
            pass

    def _stroke_start_mix(self):
        """On mouse press: sample canvas exactly at cursor, mix with base_color immediately."""
        try:
            canvas = self._app.canvas
            if canvas is None:
                return
            doc = _get_document()
            if doc is None:
                return
            view = canvas.view()
            if view is None:
                return
            pos = _get_cursor_canvas_pos(canvas, doc=doc)
            if pos is None:
                return
            cx, cy = pos
            pixel = _read_canvas_pixel(doc, cx, cy)
            if pixel is None:
                return
            r, g, b, a = pixel
            if a < _EMPTY_THRESHOLD or r + g + b < _EMPTY_THRESHOLD:
                return
            mixed = self._mix_colors(self._base_color_rgb, (r, g, b))
            if mixed is None:
                return
            self._paint_color_rgb = mixed
            self._apply_fg_color(canvas, view, mixed)
        except Exception:
            pass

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

    def refresh_base_from_fg(self):
        """Detect an external foreground change (e.g. Ctrl+Click canvas pick)
        and update the base color so the plugin's intent follows immediately.

        Standalone version of the FG-watch block in _tick so the plugin's sync
        loop can run it before reading the artist's intent — otherwise the
        stale base shields the pick for one or more poll cycles. No-op unless
        a genuine pick happened. Returns True when the base was updated.
        """
        if self._mode == "off" and not self._value_colorize:
            return False
        if self._is_mixing or self.suppress_mixing:
            return False
        current_fg = self._read_fg_rgb()
        if current_fg is None:
            return False
        if self._base_color_rgb is None:
            self._base_color_rgb = current_fg
            self._paint_color_rgb = current_fg
            return True
        if _color_diff_rgb(current_fg, self._paint_color_rgb) < 50:
            return False
        if _color_diff_rgb(current_fg, self._base_color_rgb) < 50:
            return False
        self._base_color_rgb = current_fg
        self._paint_color_rgb = current_fg
        self._last_fg_rgb = None
        self._dab_cache_canvas_rgb = None
        self._dab_cache_result_rgb = None
        self._dab_cache_cursor_pos = None
        return True

    def _capture_base_color(self):
        """Read FG and store as base_color. Call when user explicitly picks a color."""
        rgb = self._read_fg_rgb()
        if rgb is not None:
            self._base_color_rgb = rgb
            self._paint_color_rgb = rgb
            self._smudge_color = None
            self._last_fg_rgb = None
            self._dab_cache_canvas_rgb = None
            self._dab_cache_result_rgb = None
            self._dab_cache_cursor_pos = None


    def restore_fg(self):
        """Restore FG to base_color. Safe to call externally."""
        self._smudge_color = None

        try:
            from ..core.debug import debug_log
            debug_log("[XEN-HUE restore_fg]",
                      "mode=", self._mode,
                      "value_colorize=", self._value_colorize,
                      "base=", self._base_color_rgb)
        except Exception:
            pass

        if self._base_color_rgb is None:
            return
        try:
            canvas = self._app.canvas
            if canvas is None:
                return
            view = canvas.view()
            if view is None:
                return
            r, g, b = self._base_color_rgb
            qc = QColor.fromRgbF(r / 255.0, g / 255.0, b / 255.0)
            managed = _q_to_managed_color(canvas, qc)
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
            if not self.smudge_mode and not self._value_colorize:
                try:
                    self._timer.timeout.disconnect(self._tick)
                except (TypeError, RuntimeError):
                    pass
                self._timer.stop()
                AutoMixEngine._active_engine = None
            if old_mode != "off":
                self.restore_fg()
            self._reset_cache()
            if not self._value_colorize:
                self._base_color_rgb = None
        else:
            if old_mode == "off":
                self._capture_base_color()
            self._reset_cache()
            # Kill all other engines immediately — don't wait for zombie detection
            for eng in list(AutoMixEngine._all_engines):
                if eng is not self and eng._mode != "off":
                    eng._mode = "off"
                    eng._base_color_rgb = None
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
    def value_colorize(self):
        return self._value_colorize

    @value_colorize.setter
    def value_colorize(self, val):
        self._value_colorize = bool(val)
        if self._value_colorize:
            try:
                self._timer.timeout.connect(self._tick)
            except (TypeError, RuntimeError):
                pass
            self._timer.start(self.POLL_MS)
            AutoMixEngine._active_engine = self
        else:
            if self._mode == "off" and not self.smudge_mode:
                try:
                    self._timer.timeout.disconnect(self._tick)
                except (TypeError, RuntimeError):
                    pass
                self._timer.stop()
                AutoMixEngine._active_engine = None

    @property
    def mix_radius(self):
        return self._mix_radius

    @mix_radius.setter
    def mix_radius(self, val):
        self._mix_radius = max(0, int(val))

    @property
    def value_colorize_sensitivity(self):
        return self._value_colorize_sensitivity

    @value_colorize_sensitivity.setter
    def value_colorize_sensitivity(self, val):
        self._value_colorize_sensitivity = max(0, min(100, int(val)))

    @property
    def value_colorize_layer_below(self):
        return self._value_colorize_layer_below

    @value_colorize_layer_below.setter
    def value_colorize_layer_below(self, val):
        self._value_colorize_layer_below = bool(val)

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
        self._paint_color_rgb = new_rgb
        self._smudge_color = None
        self._last_fg_rgb = None
        self._dab_cache_canvas_rgb = None
        self._dab_cache_result_rgb = None
        self._dab_cache_cursor_pos = None

    def start(self):
        if self._mode != "off":
            self._timer.start(self.POLL_MS)

    def stop(self):
        self._timer.stop()
        self._hide_preview()

    def _reset_cache(self):
        self._paint_color_rgb = self._base_color_rgb
        self._smudge_color = None
        self._last_fg_rgb = None
        self._dab_cache_canvas_rgb = None
        self._dab_cache_result_rgb = None
        self._dab_cache_cursor_pos = None
        self._last_pos = None

    def reset_cache(self):
        """Public API to reset mixing cache."""
        self._reset_cache()

    def _tick(self):
        if AutoMixEngine._active_engine is not self:
            if not (self.smudge_mode and self._mode == "off"):
                try:
                    self._timer.timeout.disconnect(self._tick)
                except (TypeError, RuntimeError):
                    pass
                self._timer.stop()
                self._mode = "off"
                self._tick_active = False
                return
        if self._mode == "off" and not self.smudge_mode and not self._value_colorize:
            self._timer.stop()
            return
        if self._tick_active:
            return
        if self.suppress_mixing:
            return
        self._tick_active = True
        try:
            canvas = self._app.canvas
            if canvas is None:
                return

            # Preview-only tick when mode is off and smudge is on but the user
            # is not painting. While stroking, fall through so standalone smudge
            # (auto-mix off) actually smears the canvas color into FG.
            if self._mode == "off" and not self._value_colorize:
                if self.smudge_mode and self._stroke_active:
                    pass
                else:
                    if self.smudge_mode:
                        self._tick_preview_only()
                    self._tick_active = False
                    return

            if not self._is_mixing:
                self.refresh_base_from_fg()


            if self._base_color_rgb is None and not self.smudge_mode:
                return

            document = _get_document()
            if document is None:
                return
            view = canvas.view()
            if view is None:
                return

            # Skip mixing when a non-paint tool is active
            try:
                tool_id = view.currentTool()
                if tool_id and any(frag in tool_id for frag in _NON_PAINT_TOOL_FRAGMENTS):
                    return
            except Exception:
                pass

            if self._pen_local_pos is not None:
                pos = _get_cursor_canvas_pos(canvas, doc=document, local_pos=self._pen_local_pos)
            else:
                pos = _get_cursor_canvas_pos(canvas, doc=document)
            if pos is None:
                return
            cx, cy = pos

            # Velocity-adaptive quality
            now = time.monotonic()
            old_pos = self._last_pos
            if old_pos is not None:
                dt = now - self._last_pos_time
                if dt > 0:
                    dx = cx - old_pos[0]
                    dy = cy - old_pos[1]
                    self._current_velocity = math.sqrt(dx*dx + dy*dy) / dt

            # Smudge cursor preview update
            if self.smudge_mode:
                self._update_smudge_preview(document, cx, cy)

            if self._mode == "dab" or self._value_colorize or self.smudge_mode:
                if self.smudge_mode:
                    # Only smudge (write mixed canvas color into FG) while
                    # actually painting — otherwise hovering auto-picks the
                    # canvas color under the cursor.
                    if self._stroke_active:
                        self._tick_smudge(document, view, canvas, cx, cy, old_pos)
                else:
                    self._tick_dab(document, view, canvas, cx, cy)

            self._last_pos = (cx, cy)
            self._last_pos_time = now

        except Exception as e:
            import traceback
            traceback.print_exc()
            print(f"[xen_hue] auto-mix tick error: {e}")
        finally:
            self._tick_active = False

    def _tick_dab(self, document, view, canvas, cx, cy):
        if self.auto_radius:
            try:
                brush_size = view.brushSize()
                if brush_size > 0:
                    self._mix_radius = max(1, int(brush_size // 4))
            except Exception:
                pass

        if self._value_colorize:
            if self._value_colorize_layer_below:
                canvas_rgb = _read_canvas_pixel_below(document, cx, cy)
                if canvas_rgb is None:
                    canvas_rgb = _read_canvas_pixel(document, cx, cy)
            else:
                canvas_rgb = _read_canvas_pixel(document, cx, cy)
        else:
            canvas_rgb = self._sample_area(document, cx, cy)
        if canvas_rgb is None:
            return
        r, g, b, a = canvas_rgb
        if a < _EMPTY_THRESHOLD:
            return
        if r + g + b < _EMPTY_THRESHOLD:
            return
        if self._base_color_rgb and _color_diff_rgb(self._base_color_rgb, (r, g, b)) < 1000 and not self._value_colorize:
            return

        cursor_pos = (cx, cy)
        dist = _distance_xy(cursor_pos, self._dab_cache_cursor_pos)
        min_dist = _QUALITY_DIST.get(self._quality, 5)

        if self._current_velocity > 100:
            vel_step = int(self._current_velocity / 50)
            min_dist = max(min_dist, min(20, vel_step))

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

        eff_strength = self._mix_strength / 100.0
        if self._current_velocity > 200:
            fade = max(0.3, 1.0 - (self._current_velocity - 200) / 2000)
            eff_strength *= fade
        if self.value_colorize and self._base_color_rgb is not None:
            colorized = self._apply_value_colorize(self._base_color_rgb, (r, g, b))
            if colorized is None:
                return
            mixed = colorized
        else:
            mixed = self._mix_colors(self._base_color_rgb, (r, g, b), eff_strength)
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

    def _tick_smudge(self, document, view, canvas, cx, cy, old_pos):
        # Skip if the layer below the active node has no paint at the cursor
        if _is_empty_canvas_below(document, cx, cy):
            return
        # Sample area proportional to brush size — adapts to any brush
        saved_radius = self._mix_radius
        try:
            brush_size = view.brushSize()
            self._mix_radius = max(1, int(brush_size // 6))
        except Exception:
            self._mix_radius = 1
        sample = self._sample_area_below(document, cx, cy)
        self._mix_radius = saved_radius
        if sample is None:
            return
        r, g, b, a = sample
        if a < _EMPTY_THRESHOLD:
            return
        if r + g + b < _EMPTY_THRESHOLD:
            return

        from_color = self._smudge_color or (r, g, b)

        # Mix strength from slider + velocity modulation
        eff_strength = self._mix_strength / 100.0
        if self._current_velocity > 200:
            fade = max(0.3, 1.0 - (self._current_velocity - 200) / 2000)
            eff_strength *= fade
        t = eff_strength * 0.5

        if _mix_pigment is not None:
            # Mixbox pigment smudge: blue+yellow=green, not gray
            base_f = (from_color[0] / 255.0, from_color[1] / 255.0, from_color[2] / 255.0)
            cv_f = (r / 255.0, g / 255.0, b / 255.0)
            mixed_f = _mix_pigment(base_f, cv_f, t)
            mixed = (
                max(0, min(255, int(mixed_f[0] * 255 + 0.5))),
                max(0, min(255, int(mixed_f[1] * 255 + 0.5))),
                max(0, min(255, int(mixed_f[2] * 255 + 0.5))),
            )
            # Chroma guard: detect muddy convergence (mixed chroma < 50% of lower source)
            try:
                if _rgb_to_oklch is not None:
                    _, _, bc = _rgb_to_oklch(from_color[0]/255, from_color[1]/255, from_color[2]/255)
                    _, _, cc = _rgb_to_oklch(r/255, g/255, b/255)
                    _, _, mc = _rgb_to_oklch(mixed[0]/255, mixed[1]/255, mixed[2]/255)
                    min_sc = bc if bc < cc else cc
                    if min_sc > 0.02 and mc < min_sc * 0.5:
                        f = (min_sc * 0.5 - mc) / (min_sc * 0.5)
                        if f > 1.0: f = 1.0
                        src = from_color if bc >= cc else (r, g, b)
                        mixed = (
                            int(src[0] * f + mixed[0] * (1 - f) + 0.5),
                            int(src[1] * f + mixed[1] * (1 - f) + 0.5),
                            int(src[2] * f + mixed[2] * (1 - f) + 0.5),
                        )
            except Exception:
                pass
        else:
            pickup = 0.7
            mixed = (
                max(0, min(255, int(from_color[0] * (1 - pickup) + r * pickup + 0.5))),
                max(0, min(255, int(from_color[1] * (1 - pickup) + g * pickup + 0.5))),
                max(0, min(255, int(from_color[2] * (1 - pickup) + b * pickup + 0.5))),
            )

        self._smudge_color = mixed
        if mixed == self._last_fg_rgb:
            return
        self._last_fg_rgb = mixed
        self._paint_color_rgb = mixed
        self._apply_fg_color(canvas, view, mixed)

    def _apply_value_colorize(self, base_rgb, canvas_rgb):
        """Apply canvas tonal value onto base hue/sat (grayscale-first workflow).

        Returns colorized (r, g, b) or None if lib unavailable."""
        try:
            from .value_colorize import colorize as _colorize
            return _colorize(base_rgb, canvas_rgb, self._value_colorize_sensitivity / 100.0)
        except Exception:
            return None

    def _mix_colors(self, base_rgb, canvas_rgb, strength=None):
        global _mixbox_warned
        if _mix_pigment is None:
            if not _mixbox_warned:
                print("[xen_hue] auto-mix: Mixbox library not available — mixing disabled")
                _mixbox_warned = True
            return None
        try:
            base_f = (base_rgb[0] / 255.0, base_rgb[1] / 255.0, base_rgb[2] / 255.0)
            cv_f = (canvas_rgb[0] / 255.0, canvas_rgb[1] / 255.0, canvas_rgb[2] / 255.0)
            if strength is None:
                s = self._mix_strength / 100.0
            else:
                s = max(0.0, min(1.0, strength))
            # Mixbox t = strength (0=base, 0.5=max true midpoint)
            t = s * 0.5
            mixbox_result = _mix_pigment(base_f, cv_f, t)

            # Material modulation
            mixbox_int = (
                max(0, min(255, int(mixbox_result[0] * 255))),
                max(0, min(255, int(mixbox_result[1] * 255))),
                max(0, min(255, int(mixbox_result[2] * 255))),
            )
            modulated = self._apply_material_modulation(mixbox_int)
            return (modulated[0], modulated[1], modulated[2])
        except Exception:
            return None

    def _apply_material_modulation(self, mixed_rgb):
        """Apply material bias to a mixed RGB color.

        Delegates to compute/material_bias.py:apply_material_bias().
        6 validated effects in order: roughness, metallic, sss, ao,
        shadow_chroma_compression, highlight_expansion.

        Returns (r, g, b) as 0-255 integer tuple, or mixed_rgb unchanged
        if material_bias module unavailable or material is at defaults.
        """
        if _apply_material_bias is None:
            return mixed_rgb
        if self._base_color_rgb is None:
            return mixed_rgb

        app = self._app
        roughness = app.surface_roughness
        metallic = app.metallic
        sss = app.subsurface_scattering
        ao = app.ao_factor
        shadow_chroma = app.shadow_chroma_compression
        highlight_exp = app.highlight_expansion

        if (roughness == 0.5
                and metallic == 0.0
                and sss == 0.0
                and ao == 1.0
                and shadow_chroma == 1.0
                and highlight_exp == 1.0):
            return mixed_rgb

        return _apply_material_bias(
            mixed_rgb,
            self._base_color_rgb,
            roughness,
            metallic,
            sss,
            ao,
            shadow_chroma_compression=shadow_chroma,
            highlight_expansion=highlight_exp,
        )

    def _apply_fg_color(self, canvas, view, rgb_tuple):
        if self._mode != "dab" and not self._value_colorize and not self.smudge_mode:
            return
        try:
            from ..core.debug import debug_log
            debug_log("[XEN-HUE _apply_fg_color]",
                      "mode=", self._mode,
                      "value_colorize=", self._value_colorize,
                      "rgb=", tuple(round(float(c), 4) for c in rgb_tuple))
        except Exception:
            pass
        try:
            mr, mg, mb = rgb_tuple
            qc = QColor.fromRgbF(mr / 255.0, mg / 255.0, mb / 255.0)
            managed = _q_to_managed_color(canvas, qc)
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

        radius = self._mix_radius
        step = max(1, radius // 2)

        x0 = max(0, cx - radius)
        y0 = max(0, cy - radius)
        x1 = min(document.width() - 1, cx + radius)
        y1 = min(document.height() - 1, cy + radius)
        w = x1 - x0 + 1
        h = y1 - y0 + 1
        if w <= 0 or h <= 0:
            return None

        data = None
        try:
            proj = document.projection()
            if proj is not None:
                data = proj.pixelData(x0, y0, w, h)
        except Exception:
            pass
        if data is None or len(data) < w * h * 4:
            # Fallback: try active node directly
            try:
                node = document.activeNode()
                if node is not None:
                    data = node.pixelData(x0, y0, w, h)
            except Exception:
                pass
        if data is None or len(data) < w * h * 4:
            return None

        r_sum, g_sum, b_sum, a_sum, n = 0, 0, 0, 0, 0
        r2 = radius * radius
        for dy in range(0, h, step):
            for dx in range(0, w, step):
                sx = x0 + dx - cx
                sy = y0 + dy - cy
                if sx * sx + sy * sy > r2:
                    continue
                offset = (dy * w + dx) * 4
                if offset + 3 < len(data):
                    b_val, g_val, r_val, a_val = struct.unpack("BBBB", data[offset:offset+4])
                    r_sum += r_val
                    g_sum += g_val
                    b_sum += b_val
                    a_sum += a_val
                    n += 1

        if n == 0:
            return None
        return (r_sum // n, g_sum // n, b_sum // n, a_sum // n)

    def _sample_area_below(self, document, cx, cy):
        """Average RGB(A) over the mix radius from the node directly below
        the active node. Smudge picks its color from the layer below the
        active layer — like a real smudge tool — so the sampled source is the
        sibling below, not the composite projection. Falls back to the
        composite when no readable layer exists below."""
        if self._mix_radius <= 0:
            return _read_canvas_pixel_below(document, cx, cy)

        radius = self._mix_radius
        step = max(1, radius // 2)

        x0 = max(0, cx - radius)
        y0 = max(0, cy - radius)
        x1 = min(document.width() - 1, cx + radius)
        y1 = min(document.height() - 1, cy + radius)
        w = x1 - x0 + 1
        h = y1 - y0 + 1
        if w <= 0 or h <= 0:
            return None

        data = None
        try:
            from .value_colorize import get_layer_below
            node = document.activeNode()
            if node is not None:
                below = get_layer_below(node)
                if below is not None:
                    data = below.pixelData(x0, y0, w, h)
        except Exception:
            pass
        if data is None or len(data) < w * h * 4:
            # Fallback: composite projection
            return self._sample_area(document, cx, cy)

        r_sum, g_sum, b_sum, a_sum, n = 0, 0, 0, 0, 0
        r2 = radius * radius
        for dy in range(0, h, step):
            for dx in range(0, w, step):
                sx = x0 + dx - cx
                sy = y0 + dy - cy
                if sx * sx + sy * sy > r2:
                    continue
                offset = (dy * w + dx) * 4
                if offset + 3 < len(data):
                    b_val, g_val, r_val, a_val = struct.unpack("BBBB", data[offset:offset+4])
                    r_sum += r_val
                    g_sum += g_val
                    b_sum += b_val
                    a_sum += a_val
                    n += 1

        if n == 0:
            return None
        return (r_sum // n, g_sum // n, b_sum // n, a_sum // n)
