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
    from PyQt6.QtWidgets import QApplication as _QApplication
except ImportError:
    from PyQt5.QtCore import QTimer, QObject, QEvent as _QEvent, Qt as _Qt6
    from PyQt5.QtGui import QCursor, QColor
    from PyQt5.QtWidgets import QApplication as _QApplication

import struct
import math

try:
    from ..lib_xen import mix_pigment as _mix_pigment
except ImportError:
    _mix_pigment = None

try:
    from ..core.utils import q_to_managed_color as _q_to_managed_color
except ImportError:
    _q_to_managed_color = None

try:
    from .color_kernel import rgb_to_oklch as _rgb_to_oklch
    from .color_kernel import oklch_to_rgb as _oklch_to_rgb
except ImportError:
    _rgb_to_oklch = None
    _oklch_to_rgb = None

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
        from PyQt6.QtWidgets import QApplication
    except ImportError:
        from PyQt5.QtWidgets import QApplication
    for w in QApplication.allWidgets():
        if type(w).__name__ == 'QOpenGLWidget' and w.width() > 300:
            _canvas_widget = w
            return w
    return None


def _get_cursor_canvas_pos(canvas, doc=None):
    try:
        zoom = canvas.zoomLevel()
        if zoom <= 0:
            zoom = 1.0
        if doc is None:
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


def _material_params(app):
    """Extract mixing modifiers from ApplicationState material properties.

    Returns (contamination, chroma_loss, warmth, roughness_hue_shift).
    Same logic as compute/mix_engine.py:_material_params().
    """
    roughness = app.surface_roughness
    metallic = app.metallic
    sss = app.subsurface_scattering
    warmth = app.hue_shift_warmth

    # Contamination: roughness² × 0.8
    contamination = roughness * roughness * 0.8

    # Chroma loss: metallic + SSS each contribute
    chroma_loss = 0.0
    if metallic > 0.15:
        chroma_loss += (metallic - 0.15) * 2.0
    if sss > 0.1:
        chroma_loss += sss * 0.3

    # Warmth: SSS × hue_shift_warmth
    warmth_shift = warmth * sss

    # Roughness hue shift: rough surfaces shift hue toward warm/green
    roughness_hue_shift = max(0.0, (roughness - 0.3) ** 2 * 150.0)

    return contamination, chroma_loss, warmth_shift, roughness_hue_shift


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

        AutoMixEngine._all_engines = [e for e in AutoMixEngine._all_engines if e is not None]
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
        if event.type() == _QEvent.Leave:
            self._on_canvas_leave()
        elif event.type() == _QEvent.MouseButtonPress:
            try:
                is_left = event.button() == _Qt6.MouseButton.LeftButton
                is_ctrl = _QApplication.keyboardModifiers() & _Qt6.KeyboardModifier.ControlModifier
            except AttributeError:
                is_left = event.button() == _Qt6.LeftButton
                is_ctrl = _QApplication.keyboardModifiers() & _Qt6.ControlModifier
            if is_left and is_ctrl:
                self._eyedrop_at_cursor(event.pos())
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
            widget = _find_canvas_widget()
            if widget is None:
                return
            zoom = canvas.zoomLevel()
            if zoom <= 0:
                zoom = 1.0
            offset_x = (widget.width() - doc.width() * zoom) / 2.0
            offset_y = (widget.height() - doc.height() * zoom) / 2.0
            cx = int((widget_pos.x() - offset_x) / zoom)
            cy = int((widget_pos.y() - offset_y) / zoom)
            if not (0 <= cx < doc.width() and 0 <= cy < doc.height()):
                return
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
                    elif _color_diff_rgb(current_fg, self._paint_color_rgb) < 50:
                        # Same as what we wrote — roundtrip artifact, ignore
                        pass
                    elif _color_diff_rgb(current_fg, self._base_color_rgb) < 50:
                        # Same as base (restored FG), ignore
                        pass
                    else:
                        # User actually picked a new color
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

            pos = _get_cursor_canvas_pos(canvas, doc=document)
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
            base_f = (base_rgb[0] / 255.0, base_rgb[1] / 255.0, base_rgb[2] / 255.0)
            cv_f = (canvas_rgb[0] / 255.0, canvas_rgb[1] / 255.0, canvas_rgb[2] / 255.0)
            mixbox_result = _mix_pigment(base_f, cv_f, 1.0)

            # Material modulation: apply after pigment mix, before strength lerp
            mixbox_int = (
                max(0, min(255, int(mixbox_result[0] * 255))),
                max(0, min(255, int(mixbox_result[1] * 255))),
                max(0, min(255, int(mixbox_result[2] * 255))),
            )
            modulated = self._apply_material_modulation(mixbox_int)
            mod_f = (modulated[0] / 255.0, modulated[1] / 255.0, modulated[2] / 255.0)

            # Strength lerp: base → modulated result
            strength = self._mix_strength / 100.0
            lerped = (
                base_f[0] + strength * (mod_f[0] - base_f[0]),
                base_f[1] + strength * (mod_f[1] - base_f[1]),
                base_f[2] + strength * (mod_f[2] - base_f[2]),
            )
            mr = max(0, min(255, int(lerped[0] * 255)))
            mg = max(0, min(255, int(lerped[1] * 255)))
            mb = max(0, min(255, int(lerped[2] * 255)))
            return (mr, mg, mb)
        except Exception:
            return None

    def _apply_material_modulation(self, mixed_rgb):
        """Apply material modulation to a mixed RGB color.

        Uses the same 4 effects as mix_engine.py:mix_material():
        1. Contamination: roughness → pull toward neutral
        2. Chroma loss: metallic/SSS → desaturate
        3. Warmth: SSS × hue_shift_warmth → OKLCH hue rotation
        4. Roughness hue shift: roughness → hue rotation toward warm/green

        Returns (r, g, b) as 0-255 integer tuple, or mixed_rgb unchanged
        if OKLCH functions unavailable or material is at default values.
        """
        if _rgb_to_oklch is None or _oklch_to_rgb is None:
            return mixed_rgb

        # Fast path: if material properties are at defaults, skip entirely
        # Default: roughness=0.5, metallic=0.0, sss=0.0, hue_shift_warmth=-0.2
        # This ensures "keep existing behavior when no material is selected"
        if (self._app.surface_roughness == 0.5
                and self._app.metallic == 0.0
                and self._app.subsurface_scattering == 0.0):
            return mixed_rgb

        contamination, chroma_loss, warmth, roughness_hue = _material_params(self._app)

        # No-op guard: if all effects are negligible
        if (contamination < 0.01 and chroma_loss < 0.01
                and abs(warmth) < 0.01 and roughness_hue < 0.01):
            return mixed_rgb

        r = mixed_rgb[0] / 255.0
        g = mixed_rgb[1] / 255.0
        b = mixed_rgb[2] / 255.0

        L, hue, C = _rgb_to_oklch(r, g, b)

        # 1. Contamination: pull chroma toward neutral (desaturate)
        if contamination > 0.01:
            pull = min(contamination, 2.0)
            factor = 1.0 - (1.0 - pull / 2.0) ** 2.0
            C *= max(0.0, 1.0 - factor)

        # 2. Chroma loss: metallic + SSS desaturation
        if chroma_loss > 0.01:
            C *= max(0.0, 1.0 - min(chroma_loss, 1.0))

        # 3. Warmth: SSS × hue_shift_warmth → OKLCH hue rotation
        if abs(warmth) > 0.01:
            shift_rad = warmth * math.pi
            hue += shift_rad

        # 4. Roughness hue shift: rotate toward warm/green
        if roughness_hue > 0.01:
            shift_rad = math.radians(roughness_hue)
            hue += shift_rad

        r_out, g_out, b_out = _oklch_to_rgb(L, C, hue)
        return (
            max(0, min(255, int(r_out * 255))),
            max(0, min(255, int(g_out * 255))),
            max(0, min(255, int(b_out * 255))),
        )

    def _apply_fg_color(self, canvas, view, rgb_tuple):
        if self._mode != "dab":
            return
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
        node = document.activeNode()
        if node is None:
            return None

        x0 = max(0, cx - radius)
        y0 = max(0, cy - radius)
        x1 = min(document.width() - 1, cx + radius)
        y1 = min(document.height() - 1, cy + radius)
        w = x1 - x0 + 1
        h = y1 - y0 + 1
        if w <= 0 or h <= 0:
            return None

        data = node.pixelData(x0, y0, w, h)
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
