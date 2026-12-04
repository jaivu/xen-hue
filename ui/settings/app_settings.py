from PyQt6.QtWidgets import (
    QDialogButtonBox, QLabel, QVBoxLayout, QHBoxLayout,
    QWidget, QLineEdit, QPushButton, QTabWidget,
    QFrame, QFileDialog, QMessageBox
)
from PyQt6.QtGui import QKeySequence
from PyQt6.QtCore import Qt, QTimer

import json
import os

from ...app import App, SETTINGS_KEY, VERSION
from ..components.dialog import Dialog
from ..components.range_slider import RangeSlider

try:
    from ...lib_xen import saturation_shift
except ImportError:
    saturation_shift = None

from ...core.utils import copy_managed_color


# ═══════════════════════════════════════════════════════════════════════════════
# Shortcut Editor Widget
# ═══════════════════════════════════════════════════════════════════════════════

class ShortcutEditor(QWidget):
    """Widget for editing keyboard shortcuts."""

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.app = app
        self.k = app.krita_instance
        self._fields = {}
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout()
        layout.setSpacing(6)
        layout.setContentsMargins(10, 10, 10, 10)
        self.setLayout(layout)

        title = QLabel("⌨️ Keyboard Shortcuts")
        title.setStyleSheet("font-size: 12px; font-weight: bold; color: #D699B6;")
        layout.addWidget(title)

        desc = QLabel("Click a field and press your desired key combination.")
        desc.setStyleSheet("font-size: 9px; color: #9DA9A0;")
        desc.setWordWrap(True)
        layout.addWidget(desc)

        shortcuts = [
            ("shortcut_lock", "Lock Swatches", "Ctrl+L"),
            ("shortcut_bind", "Capture Binding", "Ctrl+B"),
            ("shortcut_clear_bind", "Clear Binding", "Ctrl+Shift+B"),
            ("shortcut_add_local", "Pin Local Color", "Ctrl+P"),
            ("shortcut_automix", "Auto-Mix Toggle", "Ctrl+M"),
            ("shortcut_automix_smudge", "Smudge Toggle", "Ctrl+Shift+M"),
            ("shortcut_value_colorize", "Value Colorize", "Ctrl+Shift+V"),
            ("shortcut_hud", "HUD Toggle", "Ctrl+Shift+H"),
        ]

        for setting_key, label, default in shortcuts:
            row = QHBoxLayout()
            row.setSpacing(6)

            lbl = QLabel(label)
            lbl.setFixedWidth(130)
            lbl.setStyleSheet("font-size: 9px; color: #D3C6AA;")
            row.addWidget(lbl)

            current = self.k.readSetting(SETTINGS_KEY, setting_key, "")
            if not current or current.strip() == "":
                current = default

            edit = QLineEdit(current)
            edit.setReadOnly(True)
            edit.setFixedWidth(140)
            edit.setStyleSheet("""
                QLineEdit {
                    font-size: 10px;
                    font-weight: bold;
                    color: #D699B6;
                    background: #343F44;
                    border: 1px solid #475258;
                    border-radius: 3px;
                    padding: 4px 8px;
                }
                QLineEdit:focus {
                    border: 1px solid #D699B6;
                }
            """)
            edit.setToolTip(f"Click then press keys (default: {default})")
            edit.mousePressEvent = lambda event, e=edit, sk=setting_key, d=default: self._start_capture(e, sk, d)
            row.addWidget(edit)

            self._fields[setting_key] = (edit, default)

            reset_btn = QPushButton("↺")
            reset_btn.setFixedSize(26, 26)
            reset_btn.setStyleSheet("""
                QPushButton {
                    font-size: 12px;
                    color: #9DA9A0;
                    background: #343F44;
                    border: 1px solid #475258;
                    border-radius: 3px;
                }
                QPushButton:hover {
                    border: 1px solid #A7C080;
                    color: #A7C080;
                }
            """)
            reset_btn.setToolTip(f"Reset to default: {default}")
            reset_btn.clicked.connect(lambda checked, e=edit, d=default, sk=setting_key: self._reset(e, d, sk))
            row.addWidget(reset_btn)

            row.addStretch()
            layout.addLayout(row)

        layout.addStretch()

    def _start_capture(self, edit, setting_key, default):
        timer = getattr(edit, '_cancel_capture_timer', None)
        if timer is not None:
            timer.stop()
        edit.setText("Press keys...")
        edit.setStyleSheet("""
            QLineEdit {
                font-size: 10px;
                font-weight: bold;
                color: #DBBC7F;
                background: #343F44;
                border: 1px solid #DBBC7F;
                border-radius: 3px;
                padding: 4px 8px;
            }
        """)
        edit.setFocus(Qt.FocusReason.OtherFocusReason)
        edit._capturing = True
        edit._capture_setting_key = setting_key
        edit._capture_default = default

    def keyPressEvent(self, event):
        try:
            for setting_key, (edit, default) in self._fields.items():
                if hasattr(edit, '_capturing') and edit._capturing:
                    modifiers = event.modifiers()
                    key_code = event.key()

                    if key_code in (Qt.Key.Key_Shift, Qt.Key.Key_Control, Qt.Key.Key_Alt, Qt.Key.Key_Meta):
                        return

                    parts = []
                    if modifiers & Qt.KeyboardModifier.ControlModifier:
                        parts.append("Ctrl")
                    if modifiers & Qt.KeyboardModifier.ShiftModifier:
                        parts.append("Shift")
                    if modifiers & Qt.KeyboardModifier.AltModifier:
                        parts.append("Alt")
                    if modifiers & Qt.KeyboardModifier.MetaModifier:
                        parts.append("Meta")

                    key_name = QKeySequence(key_code).toString()
                    if key_name and len(key_name) == 1:
                        key_name = key_name.upper()
                    if key_name:
                        parts.append(key_name)

                    shortcut = "+".join(parts)

                    if len(parts) < 2:
                        edit.setText("Need modifier!")
                        self._schedule_cancel_capture(edit, setting_key, default)
                        return

                    for other_key, (other_edit, _) in self._fields.items():
                        if other_key != setting_key and other_edit.text() == shortcut:
                            edit.setText("Conflict!")
                            self._schedule_cancel_capture(edit, setting_key, default)
                            return

                    self.k.writeSetting(SETTINGS_KEY, setting_key, shortcut)
                    edit.setText(shortcut)
                    self._restore_edit(edit)
                    self._update_docker_shortcut(setting_key, shortcut)
                    return

            super().keyPressEvent(event)

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def _schedule_cancel_capture(self, edit, setting_key, default):
        # The edit owns the timer, so closing Settings cancels this callback.
        timer = getattr(edit, '_cancel_capture_timer', None)
        if timer is None:
            timer = QTimer(edit)
            timer.setSingleShot(True)
            timer.timeout.connect(lambda: self._cancel_capture(edit, setting_key, default))
            edit._cancel_capture_timer = timer
        timer.start(1000)

    def _cancel_capture(self, edit, setting_key, default):
        current = self.k.readSetting(SETTINGS_KEY, setting_key, "")
        if not current or current.strip() == "":
            current = default
        edit.setText(current)
        self._restore_edit(edit)

    def _restore_edit(self, edit):
        timer = getattr(edit, '_cancel_capture_timer', None)
        if timer is not None:
            timer.stop()
        edit.setStyleSheet("""
            QLineEdit {
                font-size: 10px;
                font-weight: bold;
                color: #D699B6;
                background: #343F44;
                border: 1px solid #475258;
                border-radius: 3px;
                padding: 4px 8px;
            }
            QLineEdit:focus {
                border: 1px solid #D699B6;
            }
        """)
        edit._capturing = False

    def _reset(self, edit, default, setting_key):
        edit.setText(default)
        self.k.writeSetting(SETTINGS_KEY, setting_key, default)
        self._restore_edit(edit)
        self._update_docker_shortcut(setting_key, default)

    def _update_docker_shortcut(self, setting_key, shortcut):
        if setting_key == "shortcut_lock":
            self.app.shortcut_lock = shortcut
        elif setting_key == "shortcut_bind":
            self.app.shortcut_bind = shortcut
        elif setting_key == "shortcut_clear_bind":
            self.app.shortcut_clear_bind = shortcut
        elif setting_key == "shortcut_add_local":
            self.app.shortcut_add_local = shortcut
        elif setting_key == "shortcut_automix":
            self.app.shortcut_automix = shortcut
        elif setting_key == "shortcut_automix_smudge":
            self.app.shortcut_automix_smudge = shortcut
        elif setting_key == "shortcut_value_colorize":
            self.app.shortcut_value_colorize = shortcut
        elif setting_key == "shortcut_hud":
            self.app.shortcut_hud = shortcut

        docker = self.app.dock_widget
        shortcut_map = {
            "shortcut_lock": "shortcut_lock",
            "shortcut_bind": "shortcut_bind",
            "shortcut_clear_bind": "shortcut_clear_bind",
            "shortcut_add_local": "shortcut_add_local",
            "shortcut_automix": "shortcut_automix",
            "shortcut_automix_smudge": "shortcut_automix_smudge",
            "shortcut_value_colorize": "shortcut_value_colorize",
            "shortcut_hud": "shortcut_hud",
        }
        attr = shortcut_map.get(setting_key)
        if attr and hasattr(docker, attr):
            try:
                obj = getattr(docker, attr)
                obj.setKey(QKeySequence(shortcut))
            except Exception as e:
                print(f"Failed to update shortcut {setting_key}: {e}")

    def get_all_shortcuts(self) -> dict:
        shortcuts = {}
        for setting_key, (edit, default) in self._fields.items():
            shortcuts[setting_key] = edit.text()
        return shortcuts

    def refresh(self):
        for setting_key, (edit, default) in self._fields.items():
            current = self.k.readSetting(SETTINGS_KEY, setting_key, "")
            if not current or current.strip() == "":
                current = default
            edit.setText(current)


# ═══════════════════════════════════════════════════════════════════════════════
# Value Range Settings
# ═══════════════════════════════════════════════════════════════════════════════

class ValueRangeSettings(QWidget):
    """Original value range settings widget."""

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.app = app
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout()
        layout.setSpacing(6)
        layout.setContentsMargins(10, 10, 10, 10)
        self.setLayout(layout)

        title = QLabel("🎨 Value Range")
        title.setStyleSheet("font-size: 12px; font-weight: bold; color: #D699B6;")
        layout.addWidget(title)

        desc = QLabel("Set the value range for color mixing.")
        desc.setStyleSheet("font-size: 9px; color: #9DA9A0;")
        desc.setWordWrap(True)
        layout.addWidget(desc)

        left = copy_managed_color(self.app.current_color())
        left.setComponents([0.0, 0.0, 0.0, 1.0])

        right = copy_managed_color(self.app.current_color())
        right.setComponents([1.0, 1.0, 1.0, 1.0])

        (lower, upper) = self.app.value_range

        self.value_slider = RangeSlider(
            self.app,
            "value_slider",
            left,
            right,
            lower,
            upper
        )
        layout.addWidget(self.value_slider)

        layout.addStretch()


# ═══════════════════════════════════════════════════════════════════════════════
# Main Settings Dialog
# ═══════════════════════════════════════════════════════════════════════════════

class AppSettingsUI(object):
    def __init__(self, app: App):
        self.app = app
        self.main_dialog = Dialog(app, self, app.krita_instance.activeWindow().qwindow())

        self.button_box = QDialogButtonBox(self.main_dialog)
        self.vbox = QVBoxLayout(self.main_dialog)
        self.hbox = QHBoxLayout(self.main_dialog)
        self.line_edit = None

        self.button_box.accepted.connect(self.main_dialog.accept)
        self.button_box.rejected.connect(self.main_dialog.reject)

        self.button_box.setOrientation(Qt.Orientation.Horizontal)
        self.button_box.setStandardButtons(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )

    def accept(_):
        pass

    def initialize(self):
        title = QLabel("⚙️ Xen-Hue Pro Settings")
        title.setStyleSheet("""
            QLabel {
                font-size: 14px;
                font-weight: bold;
                color: #D699B6;
                padding: 8px;
            }
        """)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.vbox.addWidget(title)

        tab_widget = QTabWidget()
        tab_widget.setStyleSheet("""
            QTabWidget::pane {
                border: 1px solid #475258;
                background: #343F44;
            }
            QTabBar::tab {
                background: #2D353B;
                color: #9DA9A0;
                padding: 8px 16px;
                border: 1px solid #475258;
                border-bottom: none;
                margin-right: 2px;
            }
            QTabBar::tab:selected {
                background: #343F44;
                color: #D699B6;
                border: 1px solid #D699B6;
                border-bottom: none;
            }
            QTabBar::tab:hover {
                color: #D3C6AA;
            }
        """)

        # Tab 1: Shortcuts
        shortcut_tab = QWidget()
        shortcut_layout = QVBoxLayout()
        shortcut_layout.setContentsMargins(0, 0, 0, 0)
        shortcut_tab.setLayout(shortcut_layout)

        self.shortcut_editor = ShortcutEditor(self.app)
        shortcut_layout.addWidget(self.shortcut_editor)
        tab_widget.addTab(shortcut_tab, "⌨️ Shortcuts")

        # Tab 2: Backup & Restore
        backup_tab = QWidget()
        backup_layout = QVBoxLayout()
        backup_layout.setContentsMargins(10, 10, 10, 10)
        backup_tab.setLayout(backup_layout)

        backup_title = QLabel("💾 Backup & Restore")
        backup_title.setStyleSheet("font-size: 12px; font-weight: bold; color: #D699B6;")
        backup_layout.addWidget(backup_title)

        backup_desc = QLabel("Export your settings to a file or import from a backup.")
        backup_desc.setStyleSheet("font-size: 9px; color: #9DA9A0;")
        backup_desc.setWordWrap(True)
        backup_layout.addWidget(backup_desc)

        export_btn = QPushButton("📤 Export Settings")
        export_btn.setStyleSheet("QPushButton { font-size: 10px; color: #D3C6AA; background: #343F44; border: 1px solid #475258; border-radius: 4px; padding: 8px 16px; } QPushButton:hover { border: 1px solid #A7C080; color: #A7C080; }")
        export_btn.clicked.connect(self.export_settings)
        backup_layout.addWidget(export_btn)

        import_btn = QPushButton("📥 Import Settings")
        import_btn.setStyleSheet("QPushButton { font-size: 10px; color: #D3C6AA; background: #343F44; border: 1px solid #475258; border-radius: 4px; padding: 8px 16px; } QPushButton:hover { border: 1px solid #7FBBB3; color: #7FBBB3; }")
        import_btn.clicked.connect(self.import_settings)
        backup_layout.addWidget(import_btn)

        # Local Colors section
        backup_layout.addSpacing(10)
        local_divider = QFrame()
        local_divider.setFrameShape(QFrame.Shape.HLine)
        local_divider.setStyleSheet("background: #475258;")
        backup_layout.addWidget(local_divider)

        local_title = QLabel("🎨 Local Colors")
        local_title.setStyleSheet("font-size: 11px; font-weight: bold; color: #D699B6;")
        backup_layout.addWidget(local_title)

        local_desc = QLabel("Export/Import local colors with material bindings as .zpk file.")
        local_desc.setStyleSheet("font-size: 8px; color: #9DA9A0;")
        local_desc.setWordWrap(True)
        backup_layout.addWidget(local_desc)

        export_local_btn = QPushButton("📤 Export Local Colors (.zpk)")
        export_local_btn.setStyleSheet("QPushButton { font-size: 10px; color: #D3C6AA; background: #343F44; border: 1px solid #475258; border-radius: 4px; padding: 8px 16px; } QPushButton:hover { border: 1px solid #D699B6; color: #D699B6; }")
        export_local_btn.clicked.connect(self.export_local_colors)
        backup_layout.addWidget(export_local_btn)

        import_local_btn = QPushButton("📥 Import Local Colors (.zpk)")
        import_local_btn.setStyleSheet("QPushButton { font-size: 10px; color: #D3C6AA; background: #343F44; border: 1px solid #475258; border-radius: 4px; padding: 8px 16px; } QPushButton:hover { border: 1px solid #D699B6; color: #D699B6; }")
        import_local_btn.clicked.connect(self.import_local_colors)
        backup_layout.addWidget(import_local_btn)

        # Reset button
        backup_layout.addSpacing(10)
        reset_btn = QPushButton("🔄 Reset All to Defaults")
        reset_btn.setStyleSheet("QPushButton { font-size: 10px; color: #D3C6AA; background: #343F44; border: 1px solid #475258; border-radius: 4px; padding: 8px 16px; } QPushButton:hover { border: 1px solid #E67E80; color: #E67E80; }")
        reset_btn.clicked.connect(self.reset_all_settings)
        backup_layout.addWidget(reset_btn)

        backup_layout.addStretch()
        tab_widget.addTab(backup_tab, "💾 Backup")

        self.vbox.addWidget(tab_widget)
        self.vbox.addWidget(self.button_box)

        self.main_dialog.show()
        self.main_dialog.activateWindow()
        self.main_dialog.exec()

    def export_settings(self):
        try:
            k = self.app.krita_instance
            settings = {
                "version": VERSION,
                "shortcuts": self.shortcut_editor.get_all_shortcuts(),
                "lighting": {
                    "key_r": k.readSetting(SETTINGS_KEY, "key_r", "0.902"),
                    "key_g": k.readSetting(SETTINGS_KEY, "key_g", "0.804"),
                    "key_b": k.readSetting(SETTINGS_KEY, "key_b", "0.655"),
                    "key_i": k.readSetting(SETTINGS_KEY, "key_i", "0.5"),
                    "amb_r": k.readSetting(SETTINGS_KEY, "amb_r", "0.149"),
                    "amb_g": k.readSetting(SETTINGS_KEY, "amb_g", "0.471"),
                    "amb_b": k.readSetting(SETTINGS_KEY, "amb_b", "1.0"),
                    "amb_i": k.readSetting(SETTINGS_KEY, "amb_i", "0.4"),
                },
                "material": {
                    "roughness": k.readSetting(SETTINGS_KEY, "roughness", "0.5"),
                    "metallic": k.readSetting(SETTINGS_KEY, "metallic", "0.0"),
                    "sss": k.readSetting(SETTINGS_KEY, "sss", "0.0"),
                    "ao": k.readSetting(SETTINGS_KEY, "ao", "1.0"),
                },
            }

            file_path, _ = QFileDialog.getSaveFileName(
                self.main_dialog,
                "Export Settings",
                os.path.expanduser("~/xen_hue_settings.json"),
                "JSON Files (*.json)"
            )

            if file_path:
                with open(file_path, 'w') as f:
                    json.dump(settings, f, indent=2)
                QMessageBox.information(
                    self.main_dialog,
                    "Export Successful",
                    f"Settings exported to:\n{file_path}"
                )
        except Exception as e:
            QMessageBox.critical(
                self.main_dialog,
                "Export Failed",
                f"Error: {str(e)}"
            )

    def import_settings(self):
        try:
            file_path, _ = QFileDialog.getOpenFileName(
                self.main_dialog,
                "Import Settings",
                os.path.expanduser("~"),
                "JSON Files (*.json)"
            )

            if file_path:
                import os as _os
                MAX_IMPORT_BYTES = 1_048_576
                try:
                    if _os.path.getsize(file_path) > MAX_IMPORT_BYTES:
                        QMessageBox.warning(self.main_dialog, "Import Failed", "Settings file too large (max 1 MiB).")
                        return
                except OSError:
                    QMessageBox.warning(self.main_dialog, "Import Failed", "Cannot read settings file.")
                    return
                with open(file_path, 'r') as f:
                    settings = json.load(f)

                if not isinstance(settings, dict):
                    QMessageBox.warning(self.main_dialog, "Import Failed", "Invalid settings file.")
                    return

                reply = QMessageBox.question(
                    self.main_dialog,
                    "Import Settings",
                    "This will overwrite your current settings. Continue?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
                )

                if reply == QMessageBox.StandardButton.Yes:
                    k = self.app.krita_instance

                    SHORTCUT_KEYS = {
                        "shortcut_lock", "shortcut_bind", "shortcut_clear_bind",
                        "shortcut_add_local", "shortcut_automix", "shortcut_automix_smudge",
                        "shortcut_value_colorize", "shortcut_hud",
                    }
                    LIGHTING_KEYS = {
                        "key_r", "key_g", "key_b", "key_i",
                        "amb_r", "amb_g", "amb_b", "amb_i",
                    }
                    MATERIAL_KEYS = {"roughness", "metallic", "sss", "ao"}

                    LIGHTING_RANGES = {
                        "key_r": (0.0, 1.0), "key_g": (0.0, 1.0), "key_b": (0.0, 1.0),
                        "key_i": (0.0, 1.0), "amb_r": (0.0, 1.0), "amb_g": (0.0, 1.0),
                        "amb_b": (0.0, 1.0), "amb_i": (0.0, 1.0),
                    }
                    MATERIAL_RANGES = {
                        "roughness": (0.0, 1.0), "metallic": (0.0, 1.0),
                        "sss": (0.0, 1.0), "ao": (0.0, 1.0),
                    }

                    def _is_valid_shortcut(v):
                        if not isinstance(v, str) or not v.strip():
                            return False
                        try:
                            from PyQt6.QtGui import QKeySequence
                        except Exception:
                            from PyQt5.QtGui import QKeySequence
                        try:
                            return not QKeySequence(v).isEmpty()
                        except Exception:
                            return False

                    def _as_finite_float(v, lo, hi):
                        try:
                            f = float(v)
                        except (ValueError, TypeError, OverflowError):
                            return None
                        import math
                        if not math.isfinite(f):
                            return None
                        if f < lo:
                            f = lo
                        if f > hi:
                            f = hi
                        return f

                    shortcuts = settings.get("shortcuts", {})
                    if isinstance(shortcuts, dict):
                        for key, value in shortcuts.items():
                            if key not in SHORTCUT_KEYS:
                                continue
                            if not _is_valid_shortcut(value):
                                continue
                            k.writeSetting(SETTINGS_KEY, key, str(value).strip())

                    lighting = settings.get("lighting", {})
                    if isinstance(lighting, dict):
                        for key, value in lighting.items():
                            if key not in LIGHTING_KEYS:
                                continue
                            lo, hi = LIGHTING_RANGES.get(key, (float("-inf"), float("inf")))
                            fv = _as_finite_float(value, lo, hi)
                            if fv is None:
                                continue
                            k.writeSetting(SETTINGS_KEY, key, str(fv))

                    material = settings.get("material", {})
                    if isinstance(material, dict):
                        for key, value in material.items():
                            if key not in MATERIAL_KEYS:
                                continue
                            lo, hi = MATERIAL_RANGES.get(key, (float("-inf"), float("inf")))
                            fv = _as_finite_float(value, lo, hi)
                            if fv is None:
                                continue
                            k.writeSetting(SETTINGS_KEY, key, str(fv))

                    self.shortcut_editor.refresh()

                    QMessageBox.information(
                        self.main_dialog,
                        "Import Successful",
                        "Settings imported successfully.\nPlease restart Krita for changes to take effect."
                    )

        except Exception as e:
            QMessageBox.critical(
                self.main_dialog,
                "Import Failed",
                f"Error: {str(e)}"
            )

    def reset_all_settings(self):
        reply = QMessageBox.question(
            self.main_dialog,
            "Reset All Settings",
            "Are you sure you want to reset ALL settings to defaults?\nThis cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )

        if reply == QMessageBox.StandardButton.Yes:
            k = self.app.krita_instance

            defaults = {
                "shortcut_lock": "Ctrl+L",
                "shortcut_bind": "Ctrl+B",
                "shortcut_clear_bind": "Ctrl+Shift+B",
                "shortcut_add_local": "Ctrl+P",
                "shortcut_automix": "Ctrl+M",
                "shortcut_automix_smudge": "Ctrl+Shift+M",
                "shortcut_value_colorize": "Ctrl+Shift+V",
                "shortcut_hud": "Ctrl+Shift+H",
            }
            for key, value in defaults.items():
                k.writeSetting(SETTINGS_KEY, key, value)

            k.writeSetting(SETTINGS_KEY, "key_r", "0.902")
            k.writeSetting(SETTINGS_KEY, "key_g", "0.804")
            k.writeSetting(SETTINGS_KEY, "key_b", "0.655")
            k.writeSetting(SETTINGS_KEY, "key_i", "0.5")
            k.writeSetting(SETTINGS_KEY, "amb_r", "0.149")
            k.writeSetting(SETTINGS_KEY, "amb_g", "0.471")
            k.writeSetting(SETTINGS_KEY, "amb_b", "1.0")
            k.writeSetting(SETTINGS_KEY, "amb_i", "0.4")

            k.writeSetting(SETTINGS_KEY, "roughness", "0.5")
            k.writeSetting(SETTINGS_KEY, "metallic", "0.0")
            k.writeSetting(SETTINGS_KEY, "sss", "0.0")
            k.writeSetting(SETTINGS_KEY, "ao", "1.0")

            self.shortcut_editor.refresh()

            QMessageBox.information(
                self.main_dialog,
                "Reset Complete",
                "All settings have been reset to defaults.\nPlease restart Krita for changes to take effect."
            )

    def export_local_colors(self):
        try:
            if len(self.app.local_colors) == 0:
                QMessageBox.warning(self.main_dialog, "No Local Colors", "No local colors to export.")
                return

            file_path, _ = QFileDialog.getSaveFileName(
                self.main_dialog,
                "Export Local Colors",
                os.path.expanduser("~/xen_hue_colors.zpk"),
                "Xen-Hue Colors (*.zpk)"
            )

            if file_path:
                success = self.app.export_local_colors(file_path)
                if success:
                    QMessageBox.information(
                        self.main_dialog,
                        "Export Successful",
                        f"Exported {len(self.app.local_colors)} local colors to:\n{file_path}"
                    )
                else:
                    QMessageBox.critical(self.main_dialog, "Export Failed", "Failed to export local colors.")
        except Exception as e:
            QMessageBox.critical(self.main_dialog, "Error", f"Error: {str(e)}")

    def import_local_colors(self):
        try:
            file_path, _ = QFileDialog.getOpenFileName(
                self.main_dialog,
                "Import Local Colors",
                os.path.expanduser("~"),
                "Xen-Hue Colors (*.zpk)"
            )
            if file_path:
                reply = QMessageBox.question(
                    self.main_dialog,
                    "Import Local Colors",
                    "Append to existing colors?\n\nYes = Append\nNo = Replace all",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel
                )
                if reply == QMessageBox.StandardButton.Cancel:
                    return
                success, count, message = self.app.import_local_colors(
                    file_path, replace=reply == QMessageBox.StandardButton.No)
                if success:
                    docker = self.app.dock_widget
                    if hasattr(docker, 'color_manager') and docker.color_manager:
                        docker.color_manager._rebuild_locals_row()
                        docker.color_manager._sync_ui_from_app()
                        docker.color_manager._update_binding_status()
                        docker.color_manager.update_color_row(force=True)
                    QMessageBox.information(self.main_dialog, "Import Successful", message)
                else:
                    QMessageBox.critical(self.main_dialog, "Import Failed", message)
        except Exception as e:
            QMessageBox.critical(self.main_dialog, "Error", f"Error: {str(e)}")


##XHANDLEDBRAND##