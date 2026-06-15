try:
    from PyQt6.QtGui import QKeySequence
    from PyQt6.QtWidgets import (
        QWidget,
        QVBoxLayout,
        QHBoxLayout,
        QPushButton,
        QScrollArea,
        QShortcut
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
from .color_manager import ColorManager
from .ui.settings.app_settings import AppSettingsUI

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
            out_cubic = QEasingCurve.OutCubic
            out_elastic = QEasingCurve.OutElastic

        if target < 0:
            self._animate(sb, sb.value(), 0, out_elastic, self.BOUNCE_DURATION)
        elif target > sb.maximum():
            self._animate(sb, sb.value(), sb.maximum(), out_elastic, self.BOUNCE_DURATION)
        else:
            self._animate(sb, sb.value(), target, out_cubic, self.SCROLL_DURATION)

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
        """Save settings when dock closes."""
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
                self.color_manager._show_status("⚠️ Pin a local color first")

    def _toggle_clear_bind(self):
        """Clear material binding via shortcut."""
        if self.color_manager:
            binding = self.color_manager.app.get_active_local_binding()
            if binding is not None:
                self.color_manager.slot_bind_clear(force=True)
            else:
                self.color_manager._show_status("⚠️ No binding to clear")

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

    # ══════════════════════════════════════════════════════════════════════════
    # UI SETUP
    # ══════════════════════════════════════════════════════════════════════════

    def canvasChanged(self, canvas):
        if canvas is not None:
            self.app._state.reify_local_colors()
            if self.color_manager:
                self.color_manager._rebuild_locals_row()
                self.color_manager.palette_observer.refresh(self.app.local_colors)
                if self.app._state.check_profile_mismatch():
                    self.color_manager._show_status("Color profile changed — colors may shift")
                if hasattr(self.color_manager, 'auto_mix_engine'):
                    eng = self.color_manager.auto_mix_engine
                    eng._base_color_rgb = None
                    eng._connect_painting_signals()
        else:
            if self.color_manager and hasattr(self.color_manager, 'auto_mix_engine'):
                eng = self.color_manager.auto_mix_engine
                eng.restore_fg()
                eng._disconnect_painting_signals()

    def setup_ui(self):
        top_layout = QVBoxLayout()

        settings_button = QPushButton()
        icon = self.app.krita_instance.icon("showColoring")
        settings_button.setIcon(icon)
        settings_button.setToolTip("Change settings")
        settings_button.setMaximumSize(30, 30)
        settings_button.setStyleSheet("""
            QPushButton {
                font-size: 14px;
                color: #9DA9A0;
                background: #343F44;
                border: 1px solid #475258;
                border-radius: 4px;
            }
            QPushButton:hover {
                color: #D699B6;
                border: 1px solid #D699B6;
                background: #3D484D;
            }
        """)

        settings_button.clicked.connect(self.render_settings_ui)

        self.color_manager = ColorManager(
            self.app,
            "color_manager"
        )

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
        self.color_manager.update_journey_strip()
        self._right_expanded = True
        self.scroll_area.viewport().installEventFilter(self)
        # Forward mouse events to OKLCHBox through scroll_area viewport
        try:
            from PyQt6.QtCore import QObject, QEvent
        except:
            from PyQt5.QtCore import QObject, QEvent

        oklch_box = self.color_manager.oklch_box

        class OklchMouseFilter(QObject):
            def __init__(self, box, scroll_vp):
                super().__init__()
                self._box = box
                self._vp  = scroll_vp

            def eventFilter(self, obj, event):
                t = event.type()
                press   = QEvent.Type.MouseButtonPress   if hasattr(QEvent.Type, 'MouseButtonPress') else QEvent.MouseButtonPress
                move    = QEvent.Type.MouseMove          if hasattr(QEvent.Type, 'MouseMove')         else QEvent.MouseMove
                release = QEvent.Type.MouseButtonRelease if hasattr(QEvent.Type, 'MouseButtonRelease') else QEvent.MouseButtonRelease

                if t in (press, move, release):  # ← ADDED release
                    try:
                        global_pos = self._vp.mapToGlobal(event.pos())
                        local_pos  = self._box.mapFromGlobal(global_pos)
                        if self._box.rect().contains(local_pos):
                            try:
                                left = Qt.MouseButton.LeftButton
                            except AttributeError:
                                left = Qt.LeftButton

                            is_press = t == press and event.button() == left
                            is_drag  = t == move and bool(event.buttons() & left)
                            is_release = t == release and event.button() == left

                            if is_press or is_drag:
                                target = getattr(self._box, '_area', self._box)
                                target._pick_from_pos(local_pos)
                                return True
                            elif is_release:
                                target = getattr(self._box, '_area', self._box)
                                if hasattr(target, '_pick_release'):
                                    target._pick_release()
                                return True
                    except Exception:
                        pass
                return False

        self._oklch_filter = OklchMouseFilter(oklch_box, self.scroll_area.viewport())
        self.scroll_area.viewport().installEventFilter(self._oklch_filter)
        self.scroll_area.viewport().installEventFilter(self)


        # compose elements
        top_layout.addWidget(self.scroll_area)
        top_layout.setAlignment(Qt.AlignTop)
        toolbar_layout = QVBoxLayout()
        toolbar_layout.setSpacing(2)
        toolbar_row = QHBoxLayout()
        toolbar_row.addWidget(settings_button)
        self.right_toggle_btn = QPushButton("◀")
        self.right_toggle_btn.setFixedSize(22, 22)
        self.right_toggle_btn.setToolTip("Toggle right panel")
        self.right_toggle_btn.setStyleSheet("QPushButton { font-size: 10px; border: 1px solid #4F585E; border-radius: 3px; background: #343F44; color: #9DA9A0; } QPushButton:hover { background: #3D484D; color: #D3C6AA; }")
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
        self._right_expanded = not self._right_expanded
        self.color_manager.right_container.setVisible(self._right_expanded)
        self.right_toggle_btn.setText("▶" if not self._right_expanded else "◀")
        self.color_manager.split_widget.updateGeometry()
        target = self._expanded_width if self._right_expanded else self._compact_width
        self._animate_dock_width(target)

    def _animate_dock_width(self, target: int):
        if self._resize_anim is not None:
            self._resize_anim.stop()
        self._resize_anim = QPropertyAnimation(self, b'minimumWidth')
        self._resize_anim.setDuration(180)
        try:
            self._resize_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        except AttributeError:
            self._resize_anim.setEasingCurve(QEasingCurve.OutCubic)
        start = max(self.minimumWidth(), self.width())
        self._resize_anim.setStartValue(start)
        self._resize_anim.setEndValue(target)
        self._resize_anim.valueChanged.connect(lambda v: self.widget.setMaximumWidth(v + 50))
        self._resize_anim.finished.connect(lambda: self.widget.setMaximumWidth(target + 50))
        self._resize_anim.start()

    def _check_collapse(self):
        """Auto-collapse/expand right panel based on dock width with hysteresis."""
        if self._resize_anim is not None and self._resize_anim.state() == QPropertyAnimation.State.Running:
            return
        dock_w = self.width()
        COLLAPSE_AT = 500
        EXPAND_AT = 560
        if self._right_expanded and dock_w < COLLAPSE_AT:
            self._right_expanded = False
            self.color_manager.right_container.setVisible(False)
            self.right_toggle_btn.setText("▶")
            self._animate_dock_width(self._compact_width)
        elif not self._right_expanded and dock_w > EXPAND_AT:
            self._right_expanded = True
            self.color_manager.right_container.setVisible(True)
            self.right_toggle_btn.setText("◀")
            self._animate_dock_width(self._expanded_width)
            
    def _calculate_hysteresis_margin(self, viewport_width: int) -> int:
        """
        Calculate hysteresis margin for collapse/expand thresholds.
        Prevents thrashing when width is near the boundary.
        
        Args:
            viewport_width: Width of the viewport in pixels
            
        Returns:
            Margin in pixels (clamped between 5-20px, 2% of viewport width)
        """
        # Margin: 2% of viewport width, clamped 5-20px prevents thrashing at boundaries
        return max(5, min(20, int(viewport_width * 0.02)))

    def eventFilter(self, obj, event):
        resize = QEvent.Type.Resize if hasattr(QEvent.Type, 'Resize') else QEvent.Resize
        if event.type() == resize:
            self._check_collapse()
        return False

    def Init_Sync_Timer(self):
        self.timer_pulse = QTimer(self)
        self.timer_pulse.timeout.connect(self.Sync)
        self.timer_pulse.start(sync_interval)


    def Sync(self):
        self.app.sync()
        self.app.save_settings()  # Save settings on every sync
        if hasattr(self, 'color_manager') and self.color_manager is not None:
            try:
                self.color_manager.update_color_row()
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
