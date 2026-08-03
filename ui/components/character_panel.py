"""
Palette character display panel.
Rendering only. No interpretation logic.
"""

from typing import List

try:
    from PyQt6.QtWidgets import QWidget, QVBoxLayout, QLabel, QFrame
    from PyQt6.QtCore import QTimer
except:
    from PyQt5.QtWidgets import QWidget, QVBoxLayout, QLabel, QFrame
    from PyQt5.QtCore import QTimer

from ...core.models import LocalColorSlot, PaletteDescription
from ...compute.interpreter import describe_palette
from ...core.utils import get_managed_color_comps


def _make_cache_key(slots: List[LocalColorSlot]) -> int:
    """Build hash key from color values."""
    return hash((
        len(slots),
        tuple(
            tuple(round(c, 4) for c in get_managed_color_comps(s.color))
            for s in slots
        ),
        tuple(s.role for s in slots),
    ))


class CharacterPanel(QWidget):
    """Passive palette character display."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cache_key: int = 0
        self._debounce_timer = QTimer()
        self._debounce_timer.setSingleShot(True)
        self._debounce_timer.timeout.connect(self._do_refresh)
        self._pending_slots: List[LocalColorSlot] = []
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(3)
        layout.setContentsMargins(6, 4, 6, 4)

        self._mood = QLabel("Add colors to observe palette")
        self._mood.setStyleSheet("font-size: 10px; font-weight: bold; color: #D699B6;")
        self._mood.setWordWrap(True)
        layout.addWidget(self._mood)

        self._details = QLabel("")
        self._details.setStyleSheet("font-size: 8px; color: #859289;")
        layout.addWidget(self._details)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet("background: #333; max-height: 1px;")
        layout.addWidget(sep)

        self._focal = QLabel("")
        self._focal.setStyleSheet("font-size: 8px; color: #E69875; font-style: italic;")
        self._focal.setWordWrap(True)
        layout.addWidget(self._focal)

        self._obs_layout = QVBoxLayout()
        self._obs_layout.setSpacing(1)
        layout.addLayout(self._obs_layout)

        layout.addStretch()

    def refresh(self, slots: List[LocalColorSlot]):
        """Request refresh with debounce."""
        self._pending_slots = slots
        self._debounce_timer.start(150)

    def _do_refresh(self):
        """Execute refresh if palette changed."""
        slots = self._pending_slots
        key = _make_cache_key(slots)

        if key == self._cache_key:
            return

        self._cache_key = key
        desc = describe_palette(slots)
        self._render(desc)

    def _render(self, desc: PaletteDescription):
        """Render palette description."""
        self._mood.setText(desc.mood.capitalize())
        self._details.setText(
            f"Harmony: {desc.harmony} · Temp: {desc.temperature} · Value: {desc.value_structure}"
        )
        self._focal.setText(desc.focal_note)

        while self._obs_layout.count():
            item = self._obs_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        for ob in desc.observations:
            lbl = QLabel(f"• {ob}")
            lbl.setStyleSheet("font-size: 8px; color: #9DA9A0;")
            lbl.setWordWrap(True)
            self._obs_layout.addWidget(lbl)
