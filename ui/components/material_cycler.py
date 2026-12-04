"""Material preset cycler and category selector widgets."""

from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget, QPushButton, QMenu, QFrame
from PyQt6.QtGui import QColor, QIcon, QFont, QPainter, QPen
from PyQt6.QtCore import pyqtSignal, Qt, QPoint, QSize, QTimer

from ...core.models import CATEGORY_LABELS, MATERIAL_LIBRARY
from .icons import IconManager


class HoverIconBtn(QPushButton):
    """QPushButton with white icon → green on hover."""

    def __init__(self, icons, name, size, parent=None):
        super().__init__(parent)
        self._icons = icons
        self._icon_name = name
        self._icon_size = size
        self._white = icons.get_icon(name, size, "#859289")
        self._green = icons.get_icon(name, size, "#A7C080")
        self.setIcon(self._white)
        self.setIconSize(QSize(size, size))
        self.setStyleSheet("QPushButton { border: none; background: transparent; padding: 0; }")
        self.toggled.connect(lambda checked: self._update_icon())

    def _update_icon(self):
        self.setIcon(self._green if (self.isChecked() or self.underMouse()) else self._white)

    def refresh_icon(self):
        self._white = self._icons.get_icon(self._icon_name, self._icon_size, "#859289")
        self._green = self._icons.get_icon(self._icon_name, self._icon_size, "#A7C080")
        self._update_icon()

    def enterEvent(self, event):
        try:
            self._update_icon()
            super().enterEvent(event)

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def leaveEvent(self, event):
        try:
            self._update_icon()
            super().leaveEvent(event)

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def paintEvent(self, event):
        try:
            super().paintEvent(event)
            if self.isChecked():
                p = QPainter(self)
                p.setRenderHint(QPainter.RenderHint.Antialiasing)
                w, h = self.width(), self.height()
                bc = QColor(0xA7, 0xC0, 0x80)
                ins = 2
                cl = 8
                bw = 1
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(bc)
                p.drawRect(ins, 1, cl, bw)
                p.drawRect(1, ins, bw, cl)
                p.drawRect(w - 1 - ins - cl, 1, cl, bw)
                p.drawRect(w - 1 - bw, ins, bw, cl)
                p.drawRect(ins, h - 1 - bw, cl, bw)
                p.drawRect(1, h - 1 - ins - cl, bw, cl)
                p.drawRect(w - 1 - ins - cl, h - 1 - bw, cl, bw)
                p.drawRect(w - 1 - bw, h - 1 - ins - cl, bw, cl)
                p.end()


        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()


class CategoryButton(QPushButton):
    """Small button showing current material category with dropdown menu."""

    category_changed = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(70)
        self.setFixedHeight(22)
        self._category = "metals"
        self._update_text()
        self.clicked.connect(self._show_menu)
        self.setStyleSheet("""
            QPushButton {
                background: #343F44; border: 1px solid #475258;
                border-radius: 3px; color: #9DA9A0;
                font-size: 9px; font-weight: bold;
                padding: 0 6px;
            }
            QPushButton:hover { background: #3D484D; color: #D3C6AA; border-color: #A7C080; }
        """)

    def set_category(self, key: str):
        self._category = key
        self._update_text()

    def _update_text(self):
        label = CATEGORY_LABELS.get(self._category, "?")
        self.setText(f"{label} \u25be")

    def _show_menu(self):
        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu { background: #1E2326; border: 1px solid #475258;
                   color: #D3C6AA; padding: 4px; }
            QMenu::item { padding: 4px 12px; border-radius: 3px; }
            QMenu::item:selected { background: #3D484D; }
        """)
        for key in MATERIAL_LIBRARY:
            label = CATEGORY_LABELS.get(key, key)
            action = menu.addAction(label)
            action.setData(key)
            if key == self._category:
                action.setCheckable(True)
                action.setChecked(True)
        from PyQt6.QtCore import QPoint
        action = menu.exec(self.mapToGlobal(QPoint(0, self.height())))
        if action:
            new_cat = action.data()
            if new_cat and new_cat != self._category:
                self._category = new_cat
                self._update_text()
                self.category_changed.emit(new_cat)


class MaterialCycler(QWidget):
    """Cycling material selector: click to advance, shift+click to go back,
    wheel to cycle, ctrl+wheel to blend, right-click for structured menu.
    Shows dirty dot when sliders have been tweaked away from a preset."""

    material_changed = pyqtSignal(str)
    material_blended = pyqtSignal(str, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QSizePolicy
        self.setFixedHeight(22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        self._category = "metals"
        self._index = 0
        self._materials = []
        self._hover = False
        self._dirty = False
        self._favorites = set()

        self._font_normal = QFont("Arial")
        self._font_normal.setPixelSize(9)
        self._font_bold = QFont("Arial")
        self._font_bold.setPixelSize(9)
        self._font_bold.setBold(True)
        self._font_star = QFont("Arial")
        self._font_star.setPixelSize(8)

    def set_category(self, category: str, materials: list, index: int = 0):
        self._category = category
        self._materials = materials
        self._index = max(0, min(index, len(materials) - 1)) if materials else 0
        self.update()

    def set_index(self, index: int):
        if self._materials:
            self._index = max(0, min(index, len(self._materials) - 1))
            self.update()

    def set_dirty(self, dirty: bool):
        self._dirty = dirty
        self.update()

    def set_favorites(self, favorites: set):
        self._favorites = favorites
        self.update()

    def current_key(self) -> str:
        if self._materials:
            return self._materials[self._index][0]
        return ""

    def current_name(self) -> str:
        if self._materials:
            return self._materials[self._index][1]
        return ""

    def paintEvent(self, event):
        try:
            from PyQt6.QtCore import QRect, Qt
            align = Qt.AlignmentFlag.AlignCenter if hasattr(Qt, 'AlignmentFlag') else Qt.AlignmentFlag.AlignCenter

            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)

            bg = QColor("#343F44") if not self._hover else QColor("#3D484D")
            painter.fillRect(self.rect(), bg)

            painter.setPen(QPen(QColor("#475258"), 1))
            painter.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 3, 3)

            if self._index > 0:
                painter.setPen(QPen(QColor("#859289")))
                painter.setFont(self._font_normal)
                painter.drawText(QRect(4, 0, 14, self.height()), align, "\u25c0")

            painter.setPen(QPen(QColor("#D3C6AA") if self._hover else QColor("#9DA9A0")))
            painter.setFont(self._font_bold)
            name_rect = QRect(20, 0, self.width() - 40, self.height())
            painter.drawText(name_rect, align, self.current_name())

            if self._index < len(self._materials) - 1:
                painter.setPen(QPen(QColor("#859289")))
                painter.setFont(self._font_normal)
                painter.drawText(QRect(self.width() - 18, 0, 14, self.height()),
                                 align, "\u25b6")

                    # Dirty indicator: small amber dot top-right
            if self._dirty:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor("#DBBC7F"))
                painter.drawEllipse(self.width() - 10, 2, 6, 6)

                    # Favorite star: small gold star top-left (overlaps prev arrow area)
            key = self.current_key()
            if key in self._favorites:
                painter.setPen(QPen(QColor("#DBBC7F")))
                painter.setFont(self._font_star)
                painter.drawText(QRect(self.width() - 22, 0, 14, self.height()),
                                 align, "\u2605")

            painter.end()

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def enterEvent(self, event):
        try:
            self._hover = True
            self.update()

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def leaveEvent(self, event):
        try:
            self._hover = False
            self.update()

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def mousePressEvent(self, event):
        try:
            from PyQt6.QtCore import Qt
            left = Qt.MouseButton.LeftButton if hasattr(Qt.MouseButton, 'LeftButton') else Qt.MouseButton.LeftButton
            right = Qt.MouseButton.RightButton if hasattr(Qt.MouseButton, 'RightButton') else Qt.MouseButton.RightButton
            shift = Qt.KeyboardModifier.ShiftModifier if hasattr(Qt.KeyboardModifier, 'ShiftModifier') else Qt.KeyboardModifier.ShiftModifier
            if event.button() == left:
                if event.modifiers() & shift:
                    self._cycle(-1)
                else:
                    self._cycle(1)
            elif event.button() == right:
                self._show_menu()

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def wheelEvent(self, event):
        try:
            from PyQt6.QtCore import Qt
            ctrl = Qt.KeyboardModifier.ControlModifier if hasattr(Qt.KeyboardModifier, 'ControlModifier') else Qt.KeyboardModifier.ControlModifier
            if event.modifiers() & ctrl:
                    # Ctrl+wheel: blend 10% toward next/prev material
                delta = event.angleDelta().y()
                direction = 1 if delta > 0 else -1
                self._blend_toward(direction, 0.1)
            else:
                delta = event.angleDelta().y()
                self._cycle(1 if delta > 0 else -1)

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()
    def _cycle(self, direction: int):
        if not self._materials:
            return
        self._index = (self._index + direction) % len(self._materials)
        self.update()
        self.material_changed.emit(self.current_key())

    def select_by_key(self, key: str) -> bool:
        """Select a material by its key. Returns True if found in current materials."""
        for i, (k, name) in enumerate(self._materials):
            if k == key:
                self._index = i
                self.update()
                return True
        return False

    def _blend_toward(self, direction: int, amount: float):
        """Blend current material toward adjacent material by `amount` (0..1)."""
        if not self._materials or len(self._materials) < 2:
            return
        cur_key = self.current_key()
        nxt_idx = (self._index + direction) % len(self._materials)
        nxt_key = self._materials[nxt_idx][0]
        self.material_blended.emit(cur_key, amount if direction > 0 else -amount)

    def _show_menu(self):
        """Structured menu: Favorites, Recent, Category submenus."""
        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu { background: #1E2326; border: 1px solid #475258;
                   color: #D3C6AA; padding: 4px; }
            QMenu::item { padding: 4px 16px; border-radius: 3px; }
            QMenu::item:selected { background: #3D484D; }
            QMenu::separator { height: 1px; background: #475258; margin: 2px 6px; }
        """)

        # ── Search/Filter action ───────────────────────────────────────────────
        search_action = menu.addAction("\U0001F50D Search materials…")
        search_action.setData(("search",))
        menu.addSeparator()

        # ── Favorites section ──────────────────────────────────────────────────
        if self._favorites:
            fav_items = []
            for key, name in self._materials:
                if key in self._favorites:
                    fav_items.append((key, name))
            if fav_items:
                star_menu = menu.addMenu("\u2605 Favorites")
                star_menu.setStyleSheet(menu.styleSheet())
                for key, name in fav_items:
                    action = star_menu.addAction(name)
                    action.setData(("material", key))
                    if key == self.current_key():
                        action.setCheckable(True)
                        action.setChecked(True)
                menu.addSeparator()

        # ── Recent section ─────────────────────────────────────────────────────
        recent_keys = []
        if hasattr(self, '_recent_keys'):
            recent_keys = self._recent_keys
        if recent_keys:
            recent_menu = menu.addMenu("\u23F0 Recent")
            recent_menu.setStyleSheet(menu.styleSheet())
            for key in recent_keys[:5]:
                name = self._key_to_name(key)
                action = recent_menu.addAction(name)
                action.setData(("material", key))
                if key == self.current_key():
                    action.setCheckable(True)
                    action.setChecked(True)
            menu.addSeparator()

        # ── Current category materials ─────────────────────────────────────────
        for i, (key, name) in enumerate(self._materials):
            action = menu.addAction(name)
            action.setData(("material", key))
            if i == self._index:
                action.setCheckable(True)
                action.setChecked(True)

        from PyQt6.QtCore import QPoint
        action = menu.exec(self.mapToGlobal(QPoint(0, self.height())))
        if action:
            data = action.data()
            if data and isinstance(data, tuple):
                if data[0] == "material":
                    selected_key = data[1]
                    for i, (key, name) in enumerate(self._materials):
                        if key == selected_key:
                            self._index = i
                            self.update()
                            self.material_changed.emit(selected_key)
                            return
                    self.update()
                    self.material_changed.emit(selected_key)
                elif data[0] == "search":
                    self._open_search_dialog()

    def _key_to_name(self, key: str) -> str:
        for k, name in self._materials:
            if k == key:
                return name
        return key

    def _open_search_dialog(self):
        """Open a searchable material picker dialog."""
        try:
            from PyQt6.QtWidgets import QDialog, QVBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QLabel
            from PyQt6.QtCore import Qt

            dialog = QDialog(self)
            dialog.setWindowTitle("Search Materials")
            dialog.setMinimumWidth(350)
            dialog.setMinimumHeight(400)
            dialog.setStyleSheet("""
                QDialog { background: #1E2326; }
                QLineEdit { background: #343F44; color: #D3C6AA; border: 1px solid #475258; border-radius: 4px; padding: 6px; font-size: 11px; }
                QLineEdit:focus { border-color: #A7C080; }
                QListWidget { background: #1E2326; color: #D3C6AA; border: 1px solid #475258; border-radius: 4px; font-size: 11px; outline: none; }
                QListWidget::item { padding: 6px 8px; border-radius: 3px; }
                QListWidget::item:selected { background: #3D484D; color: #A7C080; }
                QListWidget::item:hover { background: #3D484D; }
                QLabel { color: #859289; font-size: 10px; }
            """)

            layout = QVBoxLayout(dialog)
            layout.setContentsMargins(12, 12, 12, 12)
            layout.setSpacing(8)

            # Search input
            search_input = QLineEdit()
            search_input.setPlaceholderText("Search materials… (type to filter)")
            search_input.setFocus()
            layout.addWidget(search_input)

            # Results list
            results_list = QListWidget()
            results_list.setAlternatingRowColors(False)
            layout.addWidget(results_list)

            # Status label
            status_label = QLabel(f"Total: {len(self._materials)} materials")
            layout.addWidget(status_label)

            def populate_list(filter_text=""):
                results_list.clear()
                filter_text = filter_text.lower().strip()
                count = 0
                for key, name in self._materials:
                    if not filter_text or filter_text in key.lower() or filter_text in name.lower():
                        item = QListWidgetItem(f"{name}  ({key})")
                        item.setData(Qt.UserRole, key)
                        results_list.addItem(item)
                        count += 1
                status_label.setText(f"Showing: {count} / {len(self._materials)} materials")

            def on_select():
                current = results_list.currentItem()
                if current:
                    key = current.data(Qt.UserRole)
                    if self.select_by_key(key):
                        self.material_changed.emit(key)
                    dialog.accept()

            populate_list()
            search_input.textChanged.connect(populate_list)
            results_list.itemDoubleClicked.connect(on_select)
            results_list.itemActivated.connect(on_select)

            # Enter key to select
            def key_press(e):
                if e.key() == Qt.Key_Return or e.key() == Qt.Key_Enter:
                    on_select()
            dialog.keyPressEvent = key_press

            dialog.exec()

        except Exception:
            import traceback as _tbXHP
            _tbXHP.print_exc()

    def set_recent_keys(self, keys: list):
        """Set the recent material keys for display in the menu."""
        self._recent_keys = keys
