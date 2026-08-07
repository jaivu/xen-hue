from .frame_prof import fprof as _fprof

try:
    from PyQt6.QtGui import QKeySequence, QShortcut
    from PyQt6.QtWidgets import (
        QWidget,
        QVBoxLayout,
        QHBoxLayout,
        QPushButton,
        QScrollArea
    )
    from PyQt6.QtCore import Qt, QTimer, QEvent, QPropertyAnimation, QEasingCurve
except:
    from PyQt5.QtGui import QKeySequence
    from PyQt5.QtWidgets import (
        QWidget,
        QVBoxLayout,
        QHBoxLayout,
        QPushButton,
        QScrollArea,
        QShortcut
    )
    from PyQt5.QtCore import Qt, QTimer, QEvent, QPropertyAnimation, QEasingCurve

from krita import (
    Krita,
    DockWidget,
    DockWidgetFactory,
    DockWidgetFactoryBase,
)

from .app import App, SETTINGS_KEY
from .color_manager import ColorManager, VALUE_NUDGE_STEP
from .ui.settings.app_settings import AppSettingsUI
from .ui.components import HoverIconBtn
from .prof import P as _P, t as _pt
from .anim_prof import anim as _anim
import time

# constants
PLUGIN_NAME = "Xen-Hue"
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

        # Hook Krita's native K/L (make brush color darker/lighter) so they
        # nudge the active local color through the plugin's value pipeline
        # instead of only the raw brush color.
        self._hook_brush_value_actions()

    def _hook_brush_value_actions(self):
        """Take over Krita's make_brush_color_darker/lighter actions."""
        try:
            ki = self.app.krita_instance
            darker = ki.action("make_brush_color_darker")
            lighter = ki.action("make_brush_color_lighter")
            if darker is not None:
                darker.triggered.connect(self._on_brush_color_darker)
            if lighter is not None:
                lighter.triggered.connect(self._on_brush_color_lighter)
        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()

    def _on_brush_color_darker(self):
        self._nudge_value(-VALUE_NUDGE_STEP)

    def _on_brush_color_lighter(self):
        self._nudge_value(VALUE_NUDGE_STEP)

    def _nudge_value(self, delta):
        if self.color_manager is not None:
            self.color_manager.nudge_active_local_value(delta)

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
        self.color_manager.auto_mix_toggle.setChecked(new_mode != "off")

    def _toggle_automix_smudge(self):
        """Toggle smudge mode on/off."""
        if not self.color_manager:
            return
        eng = self.color_manager.auto_mix_engine
        eng.smudge_mode = not eng.smudge_mode
        if eng.smudge_mode:
            if eng.mode == "off":
                eng._timer.start(eng.POLL_MS)
        else:
            eng._hide_preview()
            if eng.mode == "off":
                eng._timer.stop()
        cb = getattr(self.color_manager, '_am_smudge_cb', None)
        if cb is not None:
            cb.setChecked(eng.smudge_mode)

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

        settings_button = HoverIconBtn(self.color_manager.icons, "adjustments-horizontal", 16)
        settings_button.setFixedSize(26, 26)
        settings_button.setToolTip("Change settings")
        settings_button.setStyleSheet("QPushButton { border: 1px solid #475258; border-radius: 4px; background: #343F44; } QPushButton:hover { background: #3D484D; border-color: #A7C080; }")
        settings_button.clicked.connect(self.render_settings_ui)

        reload_btn = HoverIconBtn(self.color_manager.icons, "reset", 16)
        reload_btn.setFixedSize(26, 26)
        reload_btn.setToolTip("Reload plugin modules")
        reload_btn.setStyleSheet("QPushButton { border: 1px solid #475258; border-radius: 4px; background: #343F44; } QPushButton:hover { background: #3D484D; border-color: #A7C080; }")
        reload_btn.clicked.connect(self._reload_plugin)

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
        toolbar_row = QHBoxLayout()
        toolbar_row.addWidget(settings_button)
        toolbar_row.addWidget(reload_btn)
        self.right_toggle_btn = HoverIconBtn(self.color_manager.icons, "transition-right", 16)
        self.right_toggle_btn.setFixedSize(26, 26)
        self.right_toggle_btn.setToolTip("Toggle right panel")
        self.right_toggle_btn.setStyleSheet("QPushButton { border: 1px solid #475258; border-radius: 3px; background: #343F44; } QPushButton:hover { background: #3D484D; border-color: #A7C080; }")
        self.right_toggle_btn.clicked.connect(self._toggle_right_panel)
        toolbar_row.addWidget(self.right_toggle_btn)
        toolbar_row.addStretch()
        toolbar_layout.addLayout(toolbar_row)
        toolbar_layout.addWidget(self.color_manager.local_palette_section)
        toolbar_layout.addWidget(self.color_manager.color_swatches_section)
        toolbar_layout.addWidget(self.color_manager.grid_section)
        top_layout.addLayout(toolbar_layout)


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

    def _reload_plugin(self):
        import importlib
        import sys

        for name in sorted(sys.modules.keys(), reverse=True):
            if name.startswith('xen_hue') and name != 'xen_hue.xen_hue':
                try:
                    importlib.reload(sys.modules[name])
                except Exception:
                    pass

        from xen_hue.ui.components.color_widgets import IconManager as NewIconManager
        new_icons = NewIconManager.SVG_ICONS
        old = self.color_manager.icons
        old.SVG_ICONS.clear()
        old.SVG_ICONS.update(new_icons)
        old._cache.clear()

        for btn in self.findChildren(HoverIconBtn):
            try:
                btn.refresh_icon()
            except Exception:
                pass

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


Application.addDockWidgetFactory(
    DockWidgetFactory(
        "xen_hue_docker",
        DockWidgetFactoryBase.DockPosition.DockRight,
        ZenDocker,
    )
)


##XHANDLEDBRAND##