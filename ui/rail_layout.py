"""Icon/text rail + stacked pane with drag-reorderable rail items and
a splitter between the pane and an essentials strip. Everforest styled.

Pure layout module: it holds widgets handed to it and does not own any
color logic, so the existing signals/slots stay where they are.
"""
from PyQt6.QtCore import Qt, QSettings, QSize
from PyQt6.QtWidgets import (
    QWidget, QHBoxLayout, QVBoxLayout, QListWidget, QListWidgetItem,
    QStackedWidget, QSplitter, QAbstractItemView, QSizePolicy,
)

EVERFOREST_QSS = """
QListWidget#railList {
    background: #1E2326; border: none; border-right: 1px solid #343F44;
    outline: 0; padding: 6px 4px;
}
QListWidget#railList::item {
    color: #9DA9A0; padding: 8px 6px; border-radius: 0px; margin: 1px 0;
}
QListWidget#railList::item:hover { background: #2D353B; color: #D3C6AA; }
QListWidget#railList::item:selected {
    background: #343F44; color: #A7C080;
    border-left: 2px solid #A7C080;
}
QSplitter::handle { background: #343F44; }
QSplitter::handle:vertical { height: 4px; }
QSplitter::handle:horizontal { width: 4px; }
QSplitter::handle:hover { background: #A7C080; }
"""


class RailPanel(QWidget):
    """Vertical rail (drag to reorder) on the left, stacked pages on the right."""

    def __init__(self, settings_key="xen_hue/rail", parent=None):
        super().__init__(parent)
        self._settings_key = settings_key
        self._pages = {}          # key -> QWidget
        self._titles = {}         # key -> label

        self.rail = QListWidget()
        self.rail.setObjectName("railList")
        self.rail.setFixedWidth(92)
        self.rail.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.rail.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.rail.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.rail.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.rail.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        self.rail.model().rowsMoved.connect(lambda *a: self._save_order())
        self.rail.currentRowChanged.connect(self._on_rail_row)

        self.stack = QStackedWidget()
        self.stack.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.rail)
        lay.addWidget(self.stack, 1)
        self.setStyleSheet(EVERFOREST_QSS)

    # ── building ──────────────────────────────────────────────────────
    def add_page(self, key, title, widget):
        self._pages[key] = widget
        self._titles[key] = title
        self.stack.addWidget(widget)
        item = QListWidgetItem(title)
        item.setData(Qt.ItemDataRole.UserRole, key)
        item.setSizeHint(QSize(88, 30))
        self.rail.addItem(item)
        self._apply_saved_order()

    def select(self, key):
        for row in range(self.rail.count()):
            if self.rail.item(row).data(Qt.ItemDataRole.UserRole) == key:
                self.rail.setCurrentRow(row)
                return

    def current_key(self):
        item = self.rail.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def order(self):
        return [self.rail.item(r).data(Qt.ItemDataRole.UserRole)
                for r in range(self.rail.count())]

    # ── internals ─────────────────────────────────────────────────────
    def _on_rail_row(self, row):
        if row < 0:
            return
        key = self.rail.item(row).data(Qt.ItemDataRole.UserRole)
        self.stack.setCurrentWidget(self._pages[key])

    def _settings(self):
        return QSettings("jaivu", "xen-hue")

    def _save_order(self):
        self._settings().setValue(f"{self._settings_key}/order", self.order())

    def _apply_saved_order(self):
        saved = self._settings().value(f"{self._settings_key}/order", [], type=list)
        if not saved:
            return
        current = self.order()
        if set(saved) != set(current):
            return  # stale or partial saved order: keep default order
        rank = {k: i for i, k in enumerate(saved)}
        items = [self.rail.takeItem(0) for _ in range(self.rail.count())]
        for it in sorted(items, key=lambda i: rank[i.data(Qt.ItemDataRole.UserRole)]):
            self.rail.addItem(it)
        # keep the first item selected after a reorder
        if self.rail.count() and self.rail.currentRow() < 0:
            self.rail.setCurrentRow(0)


class EssentialsSplitter(QSplitter):
    """Vertical splitter: pane on top, essentials strip below. Sizes persist."""

    def __init__(self, top: QWidget, bottom: QWidget, settings_key="xen_hue/rail", parent=None):
        super().__init__(Qt.Orientation.Vertical, parent)
        self._settings_key = settings_key
        self.setChildrenCollapsible(False)
        self.addWidget(top)
        self.addWidget(bottom)
        self.setStretchFactor(0, 3)
        self.setStretchFactor(1, 1)
        self.splitterMoved.connect(lambda *a: self._save_sizes())
        self._restore_sizes()

    def _restore_sizes(self):
        sizes = QSettings("jaivu", "xen-hue").value(f"{self._settings_key}/sizes", [], type=list)
        if sizes and len(sizes) == 2:
            self.setSizes([int(sizes[0]), int(sizes[1])])

    def _save_sizes(self):
        QSettings("jaivu", "xen-hue").setValue(f"{self._settings_key}/sizes", self.sizes())


def rail_enabled() -> bool:
    """Rail layout is OFF unless XEN_HUE_RAIL=1 or QSettings xen_hue/rail_enabled is true."""
    import os
    if os.environ.get("XEN_HUE_RAIL") == "1":
        return True
    return QSettings("jaivu", "xen-hue").value("xen_hue/rail_enabled", False, type=bool)
