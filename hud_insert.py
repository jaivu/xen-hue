# ═════════════════════════════════════════════════════════════════════════════
# HUD / POPUP (compact Color Swatches + Hue Shift Grid at cursor)
# ═════════════════════════════════════════════════════════════════════════════
# Kept paste-in snippet, framed as a class so this file compiles on its own.
# The live HUD code already ships in xen_hue.py (ZenDocker) in newer form;
# this copy is the older version and is never imported.

class _HudSnippet:  # noqa: N801 - verbatim snippet, never imported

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
            from PyQt6.QtCore import Qt
            from PyQt6.QtGui import QCursor
        except ImportError:
            from PyQt5.QtWidgets import QWidget, QVBoxLayout, QLabel
            from PyQt5.QtCore import Qt
            from PyQt5.QtGui import QCursor

        # Create HUD widget if not exists
        if not getattr(self, '_hud_widget', None):
            self._hud_widget = QWidget(None, Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
            self._hud_widget.setAttribute(Qt.WA_DeleteOnClose, False)
            self._hud_widget.setAttribute(Qt.WA_ShowWithoutActivating, True)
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

            # Add Color Swatches section (compact)
            self.color_manager.color_swatches_section.setParent(self._hud_widget)
            hud_layout.addWidget(self.color_manager.color_swatches_section)

            # Add Hue Shift Grid section (compact)
            self.color_manager.grid_section.setParent(self._hud_widget)
            hud_layout.addWidget(self.color_manager.grid_section)

            # Ensure sections are expanded
            self.color_manager.color_swatches_section.set_expanded(True)
            self.color_manager.grid_section.set_expanded(True)

        # Position at cursor
        from krita import Krita
        try:
            view = Krita.instance().activeWindow().activeView()
            if view:
                cursor_pos = view.mapToGlobal(view.mapFromGlobal(QCursor.pos()))
                self._hud_widget.move(cursor_pos.x() + 10, cursor_pos.y() + 10)
        except Exception:
            pos = QCursor.pos()
            self._hud_widget.move(pos.x() + 10, pos.y() + 10)

        self._hud_widget.show()
        self._hud_widget.raise_()
        self._hud_widget.activateWindow()

    def _hide_hud(self):
        """Hide the HUD widget and reparent sections back to docker."""
        if getattr(self, '_hud_widget', None):
            # Reparent sections back to docker toolbar
            try:
                if self.color_manager:
                    self.color_manager.color_swatches_section.setParent(self.color_manager.local_palette_section.parentWidget())
                    self.color_manager.grid_section.setParent(self.color_manager.local_palette_section.parentWidget())
            except Exception:
                pass
            self._hud_widget.hide()
            self._hud_widget.deleteLater()
            self._hud_widget = None