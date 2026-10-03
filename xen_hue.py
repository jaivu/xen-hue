from .frame_prof import fprof as _fprof
import time

try:
    from PyQt6.QtGui import QKeySequence, QShortcut, QAction, QColor
    from PyQt6.QtWidgets import (
        QWidget,
        QVBoxLayout,
        QHBoxLayout,
        QPushButton,
        QScrollArea,
        QMenu
    )
    from PyQt6.QtCore import Qt, QTimer, QEvent, QPropertyAnimation, QEasingCurve, pyqtSignal
except ImportError:
    from PyQt5.QtGui import QKeySequence, QAction, QColor
    from PyQt5.QtWidgets import (
        QWidget,
        QVBoxLayout,
        QHBoxLayout,
        QPushButton,
        QScrollArea,
        QShortcut,
        QMenu
    )
    from PyQt5.QtCore import Qt, QTimer, QEvent, QPropertyAnimation, QEasingCurve, pyqtSignal

from krita import Krita, DockWidget

from .app import App, SETTINGS_KEY
from .color_manager import ColorManager, VALUE_NUDGE_STEP
from .ui.settings.app_settings import AppSettingsUI
from .ui.components import HoverIconBtn
from .widgets.ldt_cube_widget import MagicCubeWidget
from .core.utils import get_managed_color_comps
from .prof import P as _P, t as _pt
from .anim_prof import anim as _anim
import time
import os

# constants
PLUGIN_NAME = "Xen-Hue by Jaivu Gee"
sync_interval = 30


class SmoothScrollArea(QScrollArea):
    """QScrollArea with smooth animated scrolling and bounce at bounds."""

    SCROLL_DURATION = 250
    BOUNCE_DURATION = 350
    OVERSHOOT = 40

    def __init__(self, parent=None):
        super().__init__(parent)
        self._anim = None

    def wheelEvent(self, event):
        try:
            if self._anim is not None:
                self._anim.stop()
                self._anim = None

            sb = self.verticalScrollBar()
            if sb is None:
                super().wheelEvent(event)
                return

            delta = event.angleDelta().y()
            steps = -delta / 120.0
            target = int(sb.value() + steps * sb.singleStep() * 3)

            try:
                out_cubic = QEasingCurve.Type.OutCubic
                out_elastic = QEasingCurve.Type.OutElastic
            except AttributeError:
                out_cubic = QEasingCurve.Type.OutCubic
                out_elastic = QEasingCurve.Type.OutElastic

            if target < 0:
                self._animate(sb, sb.value(), 0, out_elastic, self.BOUNCE_DURATION)
            elif target > sb.maximum():
                self._animate(sb, sb.value(), sb.maximum(), out_elastic, self.BOUNCE_DURATION)
            else:
                self._animate(sb, sb.value(), target, out_cubic, self.SCROLL_DURATION)

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def _animate(self, sb, start, end, easing, duration):
        self._anim = QPropertyAnimation(sb, b"value")
        self._anim.setDuration(duration)
        self._anim.setStartValue(start)
        self._anim.setEndValue(end)
        self._anim.setEasingCurve(easing)
        self._anim.finished.connect(self._on_anim_done)
        self._anim.start()

    def _on_anim_done(self):
        self._anim = None


class ZenDocker(DockWidget):
    def __init__(self):
        super().__init__()
        self.app = App(self)

        self.timer_pulse = None
        self.widget = QWidget()
        self.color_manager: ColorManager = None

        # Layout dimension constants
        self._left_panel_min = 560
        self._right_panel_min = 360
        self._spacing = 12
        self._padding = 12
        self._compact_width = 350
        self._expanded_width = 650
        self._resize_anim = None

        self.setup_ui()
        self.Init_Sync_Timer()
        self._setup_shortcuts()

    def closeEvent(self, event):
        try:
            """Save settings when dock closes."""
            try:
                _P.dump()
            except Exception:
                pass
            try:
                if self.color_manager and hasattr(self.color_manager, 'auto_mix_engine'):
                    eng = self.color_manager.auto_mix_engine
                    eng.restore_fg()
                    eng._disconnect_painting_signals()
                    eng.stop()
            except Exception:
                pass
            try:
                self.app.save_settings()
            except Exception:
                pass
            super().closeEvent(event) if hasattr(super(), 'closeEvent') else None

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    # ══════════════════════════════════════════════════════════════════════════
    # KEYBOARD SHORTCUTS
    # ══════════════════════════════════════════════════════════════════════════

    def _setup_shortcuts(self):
        """Setup keyboard shortcuts from user settings."""
        k = self.app.krita_instance

        # Load shortcuts from settings (with defaults)
        lock_key = k.readSetting(SETTINGS_KEY, "shortcut_lock", "Ctrl+L")
        bind_key = k.readSetting(SETTINGS_KEY, "shortcut_bind", "Ctrl+B")
        clear_key = k.readSetting(SETTINGS_KEY, "shortcut_clear_bind", "Ctrl+Shift+B")
        add_local_key = k.readSetting(SETTINGS_KEY, "shortcut_add_local", "Ctrl+P")
        automix_key = k.readSetting(SETTINGS_KEY, "shortcut_automix", "Ctrl+M")
        am_smudge_key = k.readSetting(SETTINGS_KEY, "shortcut_automix_smudge", "Ctrl+Shift+M")
        vc_key = k.readSetting(SETTINGS_KEY, "shortcut_value_colorize", "Ctrl+Shift+V")

        # Lock swatches
        self.shortcut_lock = QShortcut(QKeySequence(lock_key), self)
        self.shortcut_lock.activated.connect(self._toggle_lock)

        # Bind capture
        self.shortcut_bind = QShortcut(QKeySequence(bind_key), self)
        self.shortcut_bind.activated.connect(self._toggle_bind)

        # Bind clear
        self.shortcut_clear = QShortcut(QKeySequence(clear_key), self)
        self.shortcut_clear.activated.connect(self._toggle_clear_bind)

        # Add local color
        self.shortcut_add_local = QShortcut(QKeySequence(add_local_key), self)
        self.shortcut_add_local.activated.connect(self._toggle_add_local)

        # Auto-mix toggle
        self.shortcut_automix = QShortcut(QKeySequence(automix_key), self)
        self.shortcut_automix.activated.connect(self._toggle_automix)

        # Auto-mix smudge toggle
        self.shortcut_automix_smudge = QShortcut(QKeySequence(am_smudge_key), self)
        self.shortcut_automix_smudge.activated.connect(self._toggle_automix_smudge)

        # Value Colorize toggle
        self.shortcut_value_colorize = QShortcut(QKeySequence(vc_key), self)
        self.shortcut_value_colorize.activated.connect(self._toggle_value_colorize)

        # HUD Toggle
        hud_key = k.readSetting(SETTINGS_KEY, "shortcut_hud", "Ctrl+Shift+H")
        self.shortcut_hud = QShortcut(QKeySequence(hud_key), self)
        self.shortcut_hud.activated.connect(self._toggle_hud)

        # LDT Cube Toggle
        ldt_key = k.readSetting(SETTINGS_KEY, "shortcut_ldt_cube", "Ctrl+Shift+C")
        self.shortcut_ldt_cube = QShortcut(QKeySequence(ldt_key), self)
        self.shortcut_ldt_cube.activated.connect(self._toggle_ldt_cube_popup)

        # Hook K/L: Krita's brush-color actions live in the main-window action
        # collection (NOT the global one), so grab them from the window once it
        # exists and connect to their `triggered` signal. This fires our handler
        # whenever K/L is pressed. Krita's native handler also runs (darkening
        # the brush) — acceptable; our pipeline nudge still executes.
        self._kl_hooked = False
        try:
            ki = self.app.krita_instance
            ki.notifier().windowCreated.connect(self._hook_kl_window)
            self._hook_kl_window(ki.activeWindow())
        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
        # K/L shortcuts are created in _hook_kl_window (on the main window, with
        # WidgetShortcut context so they outrank Krita's native K/L binding).

    def _kl_debug(self, msg):
        try:
            with open(os.path.expanduser("~/xen_hue_kl_debug.log"), "a") as _f:
                _f.write(msg + "\n")
        except Exception:
            pass

    def _hook_kl_window(self, win=None):
        """Connect K/L brush actions from the given Krita window to our pipeline."""
        if getattr(self, "_kl_hooked", False):
            return
        try:
            if win is None:
                try:
                    win = self.app.krita_instance.activeWindow()
                except Exception:
                    win = None
            if win is None:
                self._kl_debug("KL: no window")
                return

            # Krita delivers K/L through its native canvas-input action
            # (make_brush_color_darker / _lighter). We hook its `triggered`
            # signal: it fires reliably regardless of widget focus, and the
            # active-window QObject is NOT in the key-event path (a window event
            # filter / WidgetShortcut parented to it never sees the key).
            def _find(name):
                a = win.findChild(QAction, name)
                if a is not None:
                    return a
                for cand in win.findChildren(QAction):
                    on = cand.objectName()
                    if on and name in on:
                        return cand
                try:
                    ga = self.app.krita_instance.action(name)
                    if ga is not None:
                        return ga
                except Exception:
                    pass
                return None

            darker = _find("make_brush_color_darker")
            lighter = _find("make_brush_color_lighter")
            self._kl_debug("KL find: darker=%s lighter=%s"
                           % (darker is not None, lighter is not None))

            if darker is not None:
                try:
                    darker.setShortcut(QKeySequence(""))
                except Exception:
                    pass
                darker.triggered.connect(self._on_brush_color_darker)
            if lighter is not None:
                try:
                    lighter.setShortcut(QKeySequence(""))
                except Exception:
                    pass
                lighter.triggered.connect(self._on_brush_color_lighter)

            # Also install a key event filter on the REAL canvas widget (the one
            # that actually receives canvas key events) so we can capture the
            # foreground color before Krita's native K/L darkens the brush, and
            # consume the key in AO mode. The active-window QObject is not in the
            # event path, but the canvas widget is.
            try:
                q_canvas = self._kl_get_canvas_widget()
                if q_canvas is not None:
                    q_canvas.installEventFilter(self)
                    self._kl_canvas_widget = q_canvas
                    self._kl_debug("KL: canvas filter installed")
                else:
                    self._kl_debug("KL: canvas widget not found")
            except Exception as e:
                self._kl_debug("KL canvas filter error: " + repr(e))

            # Foreground-color monitor: while K/L→AO is on we continuously
            # remember the brush color so we can undo Krita's native K/L
            # brush-darken after each press (see _nudge_value). Started/stopped
            # by the toggle in color_manager.
            try:
                self._kl_fg_timer = QTimer(self)
                self._kl_fg_timer.setInterval(50)
                self._kl_fg_timer.timeout.connect(self._kl_poll_fg)
                self._kl_last_fg = None
                self._kl_pre_fg = None
                if getattr(self.app, "kl_mode", "local") == "ao":
                    self._kl_fg_timer.start()
            except Exception as e:
                self._kl_debug("KL timer error: " + repr(e))
            self._kl_hooked = True
            self._kl_debug("KL: hooked OK (triggered + canvas filter)")
        except Exception as e:
            self._kl_debug("KL hook error: " + repr(e))

    def _kl_get_canvas_widget(self):
        """Return the live KisCanvas QWidget (the one that receives key events)."""
        try:
            from PyQt6.QtWidgets import QMdiArea, QAbstractScrollArea
        except ImportError:
            from PyQt5.QtWidgets import QMdiArea, QAbstractScrollArea
        try:
            ki = self.app.krita_instance
            win = ki.activeWindow()
            if win is None:
                return None
            view = win.activeView()
            if view is None:
                return None
            q_window = win.qwindow()
            q_stacked = q_window.centralWidget()
            q_mdi = q_stacked.findChild(QMdiArea)
            if q_mdi is None:
                return None
            q_view = None
            for v, q_mv in zip(win.views(), q_mdi.subWindowList()):
                if v == view:
                    q_view = q_mv.widget()
                    break
            if q_view is None:
                return None
            scroll = q_view.findChild(QAbstractScrollArea)
            if scroll is None:
                return None
            vp = scroll.viewport()
            for child in vp.children():
                cn = child.metaObject().className()
                if cn.startswith("Kis") and "Canvas" in cn:
                    return child
        except Exception:
            return None
        return None

    def _kl_poll_fg(self):
        """While K/L→AO is on, remember the current brush color so a press can
        later restore it (undoing Krita's native K/L brush-darken)."""
        try:
            if getattr(self.app, "kl_mode", "local") == "ao":
                self._kl_last_fg = self.app.foregroundColor()
        except Exception:
            pass

    def _kl_set_fg_monitor(self, on):
        """Start/stop the foreground-color monitor around K/L→AO mode."""
        try:
            t = getattr(self, "_kl_fg_timer", None)
            if t is None:
                return
            if on:
                try:
                    self._kl_last_fg = self.app.foregroundColor()
                except Exception:
                    self._kl_last_fg = None
                t.start()
            else:
                t.stop()
        except Exception:
            pass

    def eventFilter(self, obj, event):
        try:
            if event.type() == QEvent.Type.KeyPress:
                key = event.key()
                if key in (Qt.Key_K, Qt.Key_L):
                    # Capture the foreground color BEFORE Krita's native K/L can
                    # darken the brush, so we can restore it after driving AO.
                    try:
                        self._kl_pre_fg = self.app.foregroundColor()
                    except Exception:
                        self._kl_pre_fg = None
                    kl_ao = False
                    try:
                        kl_ao = self.color_manager._kl_ao_btn.isChecked()
                    except Exception:
                        kl_ao = getattr(self.app, "kl_mode", "local") == "ao"
                    if kl_ao:
                        if key == Qt.Key_K:
                            self._on_brush_color_darker()
                        else:
                            self._on_brush_color_lighter()
                        return True
        except Exception:
            pass
        return super().eventFilter(obj, event)

    def _on_brush_color_darker(self):
        self._kl_debug("KL: darker pressed")
        self._nudge_value(-VALUE_NUDGE_STEP)

    def _on_brush_color_lighter(self):
        self._kl_debug("KL: lighter pressed")
        self._nudge_value(VALUE_NUDGE_STEP)

    def _nudge_value(self, delta):
        # De-dupe: the canvas event filter and the native action's `triggered`
        # can both fire for one keypress. Ignore a second call within 60ms.
        now = time.monotonic()
        if now - getattr(self, "_kl_last_nudge_ts", 0.0) < 0.06:
            return
        self._kl_last_nudge_ts = now
        if self.color_manager is not None:
            kl_ao = False
            try:
                kl_ao = self.color_manager._kl_ao_btn.isChecked()
            except Exception:
                kl_ao = getattr(self.color_manager.app, "kl_mode", "local") == "ao"
            if kl_ao:
                step = 10 if delta > 0 else -10
                # Restore the brush color we captured (pre-press) so only the AO slider moves.
                pre = getattr(self, "_kl_pre_fg", None)
                if pre is None:
                    pre = getattr(self, "_kl_last_fg", None)
                if pre is not None:
                    try:
                        # Route through try_set_foreground_color so the sync pulse
                        # treats this as OUR action (opens the 1.5s authoritative
                        # window). A direct setForeGroundColor here bypassed that
                        # guard, so fast K/L presses let the idle sync pulse read a
                        # lagged/darkened FG and drift current_color away from the
                        # intended brush color — the K/L→AO feedback drift.
                        self.app.try_set_foreground_color(pre)
                    except Exception:
                        try:
                            self.app.canvas.view().setForeGroundColor(pre)
                        except Exception:
                            pass
                self.color_manager.nudge_ao(step)
            # else: K/L is not bound to AO — do nothing so the Local Palette chips
            # are left untouched (Krita's native K/L is allowed to run).

    def _toggle_lock(self):
        """Toggle color lock via shortcut."""
        if self.color_manager:
            self.color_manager.slot_lock_color()

    def _toggle_bind(self):
        """Capture material binding via shortcut."""
        if self.color_manager:
            # Only capture if there's an active local
            if self.color_manager.app.active_local_idx >= 0:
                self.color_manager.slot_bind_capture()
            else:
                self.color_manager._show_status("Pin a local color first", level="warning")

    def _toggle_clear_bind(self):
        """Clear material binding via shortcut."""
        if self.color_manager:
            binding = self.color_manager.app.get_active_local_binding()
            if binding is not None:
                self.color_manager.slot_bind_clear(force=True)
            else:
                self.color_manager._show_status("No binding to clear", level="warning")

    def _toggle_add_local(self):
        """Pin current color as local via shortcut."""
        if self.color_manager:
            self.color_manager.slot_add_local_color()

    def _toggle_automix(self):
        """Toggle auto-mix: off <-> dab."""
        if not self.color_manager:
            return
        current = self.app.auto_mix_mode
        new_mode = "off" if current != "off" else "dab"
        self.app.auto_mix_mode = new_mode
        self.color_manager.auto_mix_engine.mode = new_mode

    def _toggle_automix_smudge(self):
        """Toggle smudge mode on/off."""
        if not self.color_manager:
            return
        eng = self.color_manager.auto_mix_engine
        eng.smudge_mode = not eng.smudge_mode
        if eng.smudge_mode:
            if eng.mode == "off":
                eng._timer.start(eng.POLL_MS)
            eng.refresh_preview_now()
        else:
            eng._hide_preview()
            if eng.mode == "off":
                eng._timer.stop()

    def _toggle_value_colorize(self):
        """Toggle Value Colorize on/off."""
        if not self.color_manager:
            return
        new_state = not self.app.value_colorize_enabled
        self.app.value_colorize_enabled = new_state
        if hasattr(self.color_manager, 'auto_mix_engine'):
            self.color_manager.auto_mix_engine.value_colorize = new_state
        cb = getattr(self.color_manager, '_am_value_colorize_cb', None)
        if cb is not None:
            cb.setChecked(new_state)
        self.color_manager._show_status(
            "Value Colorize ON — canvas tonal value preserved" if new_state
            else "Value Colorize OFF",
            level="success" if new_state else "info",
        )
        self.color_manager._debounce_save_settings()

# ═════════════════════════════════════════════════════════════════════════════
    # HUD / POPUP (compact Color Swatches + Hue Shift Grid at cursor)
    # ═════════════════════════════════════════════════════════════════════════════

    def _toggle_hud(self):
        """Toggle the HUD popup at mouse cursor position."""
        if not self.color_manager:
            return
        if getattr(self, '_hud_widget', None) and self._hud_widget.isVisible():
            self._hide_hud()
        else:
            self._show_hud()

    def _show_hud(self):
        """Create and show the HUD widget at cursor position."""
        if not self.color_manager:
            return
        try:
            from PyQt6.QtWidgets import QWidget, QVBoxLayout, QLabel
            from PyQt6.QtCore import Qt, QTimer, QPropertyAnimation, QEasingCurve, QRect
            from PyQt6.QtGui import QCursor
        except ImportError:
            from PyQt5.QtWidgets import QWidget, QVBoxLayout, QLabel
            from PyQt5.QtCore import Qt, QTimer, QPropertyAnimation, QEasingCurve, QRect
            from PyQt5.QtGui import QCursor

        # Create HUD widget if not exists
        if not getattr(self, '_hud_widget', None):
            # Use ToolTip flag - doesn't steal focus, stays on top, no taskbar entry
            self._hud_widget = QWidget(None, Qt.ToolTip | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
            self._hud_widget.setAttribute(Qt.WA_DeleteOnClose, False)
            self._hud_widget.setAttribute(Qt.WA_ShowWithoutActivating, True)
            # Prevent focus stealing
            self._hud_widget.setFocusPolicy(Qt.NoFocus)
            self._hud_widget.setStyleSheet("""
                QWidget { background: #1E2326; border: 1px solid #2D353B; border-radius: 8px; }
                QLabel { color: #D3C6AA; font-size: 10px; }
            """)
            hud_layout = QVBoxLayout(self._hud_widget)
            hud_layout.setContentsMargins(8, 8, 8, 8)
            hud_layout.setSpacing(8)

            # Title
            title = QLabel("Xen-Hue HUD  \u2014  Color Swatches + Hue Shift Grid")
            title.setStyleSheet("color: #A7C080; font-size: 10px; font-weight: bold; letter-spacing: 0.8px;")
            hud_layout.addWidget(title)

            # Move sections from toolbar to HUD layout
            self._toolbar_layout.removeWidget(self.color_manager.color_swatches_section)
            self._toolbar_layout.removeWidget(self.color_manager.grid_section)
            hud_layout.addWidget(self.color_manager.color_swatches_section)
            hud_layout.addWidget(self.color_manager.grid_section)

            # Ensure sections are expanded
            self.color_manager.color_swatches_section.set_expanded(True)
            self.color_manager.grid_section.set_expanded(True)

            # Add leaveEvent/enterEvent to auto-hide when mouse leaves HUD
            self._hud_widget.leaveEvent = lambda e: self._schedule_hud_hide()
            self._hud_widget.enterEvent = lambda e: self._cancel_hud_hide()

        # Position at cursor
        try:
            view = Krita.instance().activeWindow().activeView()
            if view:
                cursor_pos = view.mapToGlobal(view.mapFromGlobal(QCursor.pos()))
                self._hud_widget.move(cursor_pos.x() + 10, cursor_pos.y() + 10)
        except Exception:
            pos = QCursor.pos()
            self._hud_widget.move(pos.x() + 10, pos.y() + 10)

        # Instant show (no animation for speed)
        self._hud_widget.setWindowOpacity(1.0)
        self._hud_widget.show()
        self._hud_widget.raise_()

    def _schedule_hud_hide(self):
        """Schedule HUD hide with a small delay to allow re-entry."""
        if getattr(self, '_hud_hide_timer', None):
            self._hud_hide_timer.stop()
        else:
            try:
                from PyQt6.QtCore import QTimer
            except ImportError:
                from PyQt5.QtCore import QTimer
            self._hud_hide_timer = QTimer(self)
            self._hud_hide_timer.setSingleShot(True)
        self._hud_hide_timer.timeout.connect(self._animate_hud_hide)
        self._hud_hide_timer.start(300)  # 300ms delay before hiding

    def _cancel_hud_hide(self):
        """Cancel scheduled hide when mouse re-enters HUD."""
        if getattr(self, '_hud_hide_timer', None):
            self._hud_hide_timer.stop()

    def _animate_hud_hide(self):
        """Animate HUD hide with quick fade out, then reparent back to docker."""
        if not getattr(self, '_hud_widget', None) or not self._hud_widget.isVisible():
            return
        
        # Quick fade out (50ms)
        try:
            from PyQt6.QtCore import QPropertyAnimation, QEasingCurve
        except ImportError:
            from PyQt5.QtCore import QPropertyAnimation, QEasingCurve

        self._hud_hide_anim = QPropertyAnimation(self._hud_widget, b"windowOpacity")
        self._hud_hide_anim.setDuration(50)
        self._hud_hide_anim.setStartValue(1.0)
        self._hud_hide_anim.setEndValue(0.0)
        self._hud_hide_anim.setEasingCurve(QEasingCurve.Type.InQuad)
        
        def on_fade_finished():
            self._hide_hud()
        
        self._hud_hide_anim.finished.connect(on_fade_finished)
        self._hud_hide_anim.start()

    def _hide_hud(self):
        """Hide the HUD widget and reparent sections back to docker toolbar."""
        if getattr(self, '_hud_widget', None):
            # Move sections back to toolbar layout
            try:
                if self.color_manager and hasattr(self, '_toolbar_layout'):
                    # Get the HUD layout
                    hud_layout = self._hud_widget.layout()
                    if hud_layout:
                        hud_layout.removeWidget(self.color_manager.color_swatches_section)
                        hud_layout.removeWidget(self.color_manager.grid_section)
                        self._toolbar_layout.addWidget(self.color_manager.color_swatches_section)
                        self._toolbar_layout.addWidget(self.color_manager.grid_section)
            except Exception:
                pass
            self._hud_widget.hide()
            self._hud_widget.deleteLater()
            self._hud_widget = None

    # ═════════════════════════════════════════════════════════════════════════════
    # LDT CUBE POPUP
    # ═════════════════════════════════════════════════════════════════════════════

    def _toggle_ldt_cube_popup(self):
        """Toggle the LDT Cube popup at mouse cursor position."""
        if not hasattr(self, 'ldt_cube') or not self.ldt_cube:
            return
        if getattr(self, '_ldt_popup', None) and self._ldt_popup.isVisible():
            self._hide_ldt_popup()
        else:
            self._show_ldt_popup()

    def _show_ldt_popup(self):
        """Create and show the LDT Cube popup at cursor position."""
        if not hasattr(self, 'ldt_cube') or not self.ldt_cube:
            return
        try:
            from PyQt6.QtWidgets import QWidget, QVBoxLayout, QLabel
            from PyQt6.QtCore import Qt, QTimer, QPropertyAnimation, QEasingCurve
            from PyQt6.QtGui import QCursor
        except ImportError:
            from PyQt5.QtWidgets import QWidget, QVBoxLayout, QLabel
            from PyQt5.QtCore import Qt, QTimer, QPropertyAnimation, QEasingCurve
            from PyQt5.QtGui import QCursor

        if not getattr(self, '_ldt_popup', None):
            self._ldt_popup = QWidget(None, Qt.ToolTip | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
            self._ldt_popup.setAttribute(Qt.WA_DeleteOnClose, False)
            self._ldt_popup.setAttribute(Qt.WA_ShowWithoutActivating, True)
            self._ldt_popup.setFocusPolicy(Qt.NoFocus)
            self._ldt_popup.setStyleSheet("""
                QWidget { background: #1E2326; border: 1px solid #2D353B; border-radius: 8px; }
                QLabel { color: #D3C6AA; font-size: 10px; }
            """)
            popup_layout = QVBoxLayout(self._ldt_popup)
            popup_layout.setContentsMargins(8, 8, 8, 8)
            popup_layout.setSpacing(8)

            title = QLabel("Xen LDT Magic Cube")
            title.setStyleSheet("color: #A7C080; font-size: 10px; font-weight: bold; letter-spacing: 0.8px;")
            popup_layout.addWidget(title)

            # Clone the cube widget for popup (share state with embedded)
            self._ldt_popup_cube = MagicCubeWidget(self)
            self._ldt_popup_cube.setFixedSize(320, 320)
            # Copy lighting state from embedded cube
            if hasattr(self, 'ldt_cube'):
                self._ldt_popup_cube.set_lighting_state(self.ldt_cube._lighting)
                self._ldt_popup_cube.setBaseHue(self.ldt_cube._base_hue)
            self._ldt_popup_cube.colorPicked.connect(self._on_cube_color_picked)
            popup_layout.addWidget(self._ldt_popup_cube, alignment=Qt.AlignmentFlag.AlignCenter)

            self._ldt_popup.keyPressEvent = lambda e: self._hide_ldt_popup() if e.key() == Qt.Key_Escape else None
            self._ldt_popup.leaveEvent = lambda e: self._schedule_ldt_popup_hide()

        try:
            view = Krita.instance().activeWindow().activeView()
            if view:
                cursor_pos = view.mapToGlobal(view.mapFromGlobal(QCursor.pos()))
                self._ldt_popup.move(cursor_pos.x() + 10, cursor_pos.y() + 10)
        except Exception:
            pos = QCursor.pos()
            self._ldt_popup.move(pos.x() + 10, pos.y() + 10)

        self._ldt_popup.setWindowOpacity(1.0)
        self._ldt_popup.show()
        self._ldt_popup.raise_()
        self.ldt_cube_btn.setChecked(True)

    def _schedule_ldt_popup_hide(self):
        if getattr(self, '_ldt_hide_timer', None):
            self._ldt_hide_timer.stop()
        else:
            try:
                from PyQt6.QtCore import QTimer
            except ImportError:
                from PyQt5.QtCore import QTimer
            self._ldt_hide_timer = QTimer(self)
            self._ldt_hide_timer.setSingleShot(True)
        self._ldt_hide_timer.timeout.connect(self._animate_ldt_popup_hide)
        self._ldt_hide_timer.start(300)

    def _animate_ldt_popup_hide(self):
        if not getattr(self, '_ldt_popup', None) or not self._ldt_popup.isVisible():
            return
        try:
            from PyQt6.QtCore import QPropertyAnimation, QEasingCurve
        except ImportError:
            from PyQt5.QtCore import QPropertyAnimation, QEasingCurve
        self._ldt_hide_anim = QPropertyAnimation(self._ldt_popup, b"windowOpacity")
        self._ldt_hide_anim.setDuration(50)
        self._ldt_hide_anim.setStartValue(1.0)
        self._ldt_hide_anim.setEndValue(0.0)
        self._ldt_hide_anim.setEasingCurve(QEasingCurve.Type.InQuad)
        def on_fade_finished():
            self._hide_ldt_popup()
        self._ldt_hide_anim.finished.connect(on_fade_finished)
        self._ldt_hide_anim.start()

    def _hide_ldt_popup(self):
        if getattr(self, '_ldt_popup', None):
            self.ldt_cube_btn.setChecked(False)
            self._ldt_popup.hide()
            self._ldt_popup.deleteLater()
            self._ldt_popup = None
            self._ldt_popup_cube = None

    def _on_cube_color_picked(self, color: QColor):
        """Handle color picked from either embedded or popup cube."""
        try:
            view = Krita.instance().activeWindow().activeView()
            if view:
                view.setForeGroundColor(color)
        except Exception:
            pass
        # Also update local palette if color lock is off
        if hasattr(self, 'color_manager') and not self.color_manager.color_lock:
            self.color_manager._force_next_color_update = True
            self.color_manager._debounce_update_colors()

    def _on_lighting_changed(self, lighting_state: dict):
        """Forward lighting state changes to embedded and popup cubes."""
        if hasattr(self, 'ldt_cube') and self.ldt_cube:
            self.ldt_cube.set_lighting_state(lighting_state)
        if hasattr(self, '_ldt_popup_cube') and self._ldt_popup_cube:
            self._ldt_popup_cube.set_lighting_state(lighting_state)

    def _collect_lighting_state(self) -> dict:
        """Collect current lighting state from app for cube initialization."""
        try:
            return {
                'temp_k': self.app.light_temp_k,
                'tint': self.app.light_tint,
                'exposure_ev': self.app.exposure_ev,
                'ambient_intensity': self.app.ambient_light.intensity,
                'key_intensity': self.app.main_light.intensity,
                'bounce_intensity': self.app.bounce_intensity,
                'depth': self.app.atmospheric_depth,
                'ambient_color': self._managed_to_qcolor(self.app.ambient_light.color),
                'bounce_color': self._managed_to_qcolor(self.app.ground_color),
                'key_color': self._managed_to_qcolor(self.app.main_light.color),
            }
        except Exception:
            return {}

    def _managed_to_qcolor(self, mc):
        try:
            r, g, b, _ = get_managed_color_comps(mc)
            return QColor.fromRgbF(r, g, b)
        except Exception:
            return QColor(255, 255, 255)
    # ══════════════════════════════════════════════════════════════════════════
    # UI SETUP
    # ══════════════════════════════════════════════════════════════════════════

    def canvasChanged(self, canvas):
        try:
            if canvas is not None:
                self.app._state.reify_local_colors()
                if self.color_manager:
                    self.color_manager._rebuild_locals_row()
                    if self.app._state.check_profile_mismatch():
                        self.color_manager._show_status("Color profile changed — colors may shift", level="warning")
                    if hasattr(self.color_manager, 'auto_mix_engine'):
                        eng = self.color_manager.auto_mix_engine
                        eng._base_color_rgb = None
                        eng._connect_painting_signals()
            else:
                if self.color_manager and hasattr(self.color_manager, 'auto_mix_engine'):
                    eng = self.color_manager.auto_mix_engine
                    eng.mode = "off"
        except Exception:
            import traceback
            traceback.print_exc()

    def setup_ui(self):
        top_layout = QVBoxLayout()

        self.color_manager = ColorManager(
            self.app,
            "color_manager"
        )

        # Connect lighting changes to LDT Cube
        self.color_manager.lightingChanged.connect(self._on_lighting_changed)

        settings_button = HoverIconBtn(self.color_manager.icons, "adjustments-horizontal", 16)
        settings_button.setFixedSize(26, 26)
        settings_button.setToolTip("Change settings")
        settings_button.setStyleSheet("QPushButton { border: 1px solid #475258; border-radius: 4px; background: #343F44; } QPushButton:hover { background: #3D484D; border-color: #A7C080; }")
        settings_button.clicked.connect(self.render_settings_ui)

        self.scroll_area = SmoothScrollArea()
        self.scroll_area.setWidget(self.color_manager)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setStyleSheet("""
QScrollBar:vertical {
    background: #2D353B;
    width: 5px;
    margin: 0px 0px 0px 0px;
}
QScrollBar::handle:vertical {
    background: #3C4841;
    min-height: 20px;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

QScrollBar:horizontal {
    background: #2D353B;
    height: 5px;
    margin: 0px 0px 0px 0px;
}
QScrollBar::handle:horizontal {
    background: #3C4841;
    min-width: 20px;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0px;
}
""")
        self._right_expanded = True
        self.scroll_area.viewport().installEventFilter(self)


        # compose elements
        top_layout.addWidget(self.scroll_area)
        top_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        # Reparent floating notification to dock widget (centers over entire dock)
        self.color_manager._notif.setParent(self)
        self.installEventFilter(self.color_manager._notif)

        toolbar_layout = QVBoxLayout()
        toolbar_layout.setSpacing(2)
        toolbar_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        toolbar_row = QHBoxLayout()
        toolbar_row.addWidget(settings_button)
        
        # LDT Cube button
        self.ldt_cube_btn = HoverIconBtn(self.color_manager.icons, "cube", 16)
        self.ldt_cube_btn.setFixedSize(26, 26)
        self.ldt_cube_btn.setToolTip("LDT Magic Cube (Ctrl+Shift+C)")
        self.ldt_cube_btn.setStyleSheet("QPushButton { border: 1px solid #475258; border-radius: 3px; background: #343F44; } QPushButton:hover { background: #3D484D; border-color: #A7C080; } QPushButton:checked { background: #2a2218; border-color: #ff8c42; color: #ff8c42; }")
        self.ldt_cube_btn.setCheckable(True)
        self.ldt_cube_btn.clicked.connect(self._toggle_ldt_cube_popup)
        toolbar_row.addWidget(self.ldt_cube_btn)
        
        self.right_toggle_btn = HoverIconBtn(self.color_manager.icons, "transition-right", 16)
        self.right_toggle_btn.setFixedSize(26, 26)
        self.right_toggle_btn.setToolTip("Toggle right panel")
        self.right_toggle_btn.setStyleSheet("QPushButton { border: 1px solid #475258; border-radius: 3px; background: #343F44; } QPushButton:hover { background: #3D484D; border-color: #A7C080; }")
        self.right_toggle_btn.clicked.connect(self._toggle_right_panel)
        toolbar_row.addWidget(self.right_toggle_btn)
        toolbar_row.addStretch()
        toolbar_layout.addLayout(toolbar_row)
        
        # Embedded LDT Magic Cube (always visible at top of toolbar)
        self.ldt_cube = MagicCubeWidget(self)
        self.ldt_cube.setFixedSize(260, 260)
        self.ldt_cube.colorPicked.connect(self._on_cube_color_picked)
        # Initialize cube with current lighting state
        self.ldt_cube.set_lighting_state(self._collect_lighting_state())
        # Set initial base hue from current color
        self.ldt_cube.setBaseHue(self.app._state.hue_shift_warmth)
        toolbar_layout.addWidget(self.ldt_cube, alignment=Qt.AlignmentFlag.AlignCenter)
        
        toolbar_layout.addWidget(self.color_manager.local_palette_section)
        toolbar_layout.addWidget(self.color_manager.color_swatches_section)
        toolbar_layout.addWidget(self.color_manager.grid_section)
        top_layout.addLayout(toolbar_layout)

        # Store reference to toolbar layout for HUD reparenting
        self._toolbar_layout = toolbar_layout


        self.widget.setLayout(top_layout)
        self.widget.setMaximumWidth(750)
        self.setWindowTitle(PLUGIN_NAME)
        self.setWidget(self.widget)

    def _toggle_right_panel(self):
        _t0 = time.perf_counter()
        phase = "expand" if not self._right_expanded else "collapse"
        _anim.start(phase)
        _fprof.start(phase)
        old_expanded = self._right_expanded
        self._right_expanded = not self._right_expanded
        self.color_manager.right_container.setVisible(self._right_expanded)
        target = self._expanded_width if self._right_expanded else self._compact_width
        self._animate_dock_width(target)
        self.color_manager.reposition_palette_bar()
        _P.a("_toggle_right_panel", _t0)

    def _animate_dock_width(self, target):
        _t0 = time.perf_counter()
        anim = self._resize_anim
        if anim is not None:
            anim.stop()
            try:
                anim.valueChanged.disconnect(self._on_resize_value_changed)
            except (TypeError, RuntimeError):
                pass
            try:
                anim.finished.disconnect(self._on_resize_finished)
            except (TypeError, RuntimeError):
                pass
            anim.deleteLater()
            _P.w_deletelater()

        start = self.width()

        self._resize_anim = QPropertyAnimation(self, b"minimumWidth")
        self._resize_anim.setDuration(180)
        try:
            self._resize_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        except AttributeError:
            self._resize_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._resize_anim.setStartValue(start)
        self._resize_anim.setEndValue(target)
        self._resize_anim.valueChanged.connect(self._on_resize_value_changed)
        self._resize_anim.finished.connect(self._on_resize_finished)
        self._resize_anim.start()
        _P.a("_animate_dock_width", _t0)

    def _on_resize_value_changed(self, value):
        _fprof.begin_frame()
        _anim.begin_frame()
        _sw0 = time.perf_counter()
        self.setFixedWidth(value)
        _fprof.record_set_width((time.perf_counter() - _sw0) * 1000)
        _fprof.mark_set_width_end()
        _fprof.end_frame()

    def _on_resize_finished(self):
        _anim.stop()
        _fprof.stop()
        if self._right_expanded:
            self.setMinimumWidth(0)
            self.setMaximumWidth(16777215)
        else:
            self.setMinimumWidth(self._compact_width)
            self.setMaximumWidth(self._compact_width)

    def _check_collapse(self):
        anim = self._resize_anim
        if anim is not None and anim.state() == QPropertyAnimation.State.Running:
            return
        dock_w = self.width()
        COLLAPSE_AT = (self._compact_width + self._expanded_width) // 2
        EXPAND_AT = COLLAPSE_AT + 60
        if self._right_expanded and dock_w < COLLAPSE_AT:
            self._right_expanded = False
            self.color_manager.right_container.setVisible(False)
            self._animate_dock_width(self._compact_width)
        elif not self._right_expanded and dock_w > EXPAND_AT:
            self._right_expanded = True
            self.color_manager.right_container.setVisible(True)
            self._animate_dock_width(self._expanded_width)

    def eventFilter(self, obj, event):
        resize = QEvent.Type.Resize if hasattr(QEvent.Type, 'Resize') else QEvent.Type.Resize
        if event.type() == resize:
            _et0 = time.perf_counter()
            self._check_collapse()
            _anim.record_event_filter((time.perf_counter() - _et0) * 1000)
        return False

    def Init_Sync_Timer(self):
        self.timer_pulse = QTimer(self)
        self.timer_pulse.timeout.connect(self.Sync)
        self.timer_pulse.start(sync_interval)


    def Sync(self):
        cm = getattr(self, 'color_manager', None)
        if cm is not None and (cm._l_slider_dragging or cm._c_slider_dragging or cm._picker_dragging):
            return
        color_changed = self.app.sync()
        if color_changed and cm is not None:
            try:
                cm._debounce_update_colors()
            except RuntimeError:
                pass

    def render_settings_ui(self):
        ui = AppSettingsUI(self.app)
        ui.initialize()


##XHANDLEDBRAND##