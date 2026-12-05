"""Keep rendering swatches and artist targets together at any dock width."""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QWidget, QBoxLayout, QSizePolicy


class PaletteWorkspace(QWidget):
    SIDE_BY_SIDE_WIDTH = 600

    def __init__(self, swatches, journey, parent=None):
        super().__init__(parent)
        self.swatches = swatches
        self.journey = journey
        self._wide = False
        self._force_stacked = False
        self._layout = QBoxLayout(QBoxLayout.Direction.TopToBottom, self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(8)
        self._layout.addWidget(swatches, 0, Qt.AlignmentFlag.AlignTop)
        self._layout.addWidget(journey, 0, Qt.AlignmentFlag.AlignTop)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def set_force_stacked(self, stacked: bool):
        self._force_stacked = bool(stacked)
        self._apply_direction()

    def _apply_direction(self):
        wide = (not self._force_stacked) and (self.width() >= self.SIDE_BY_SIDE_WIDTH)
        if wide == self._wide:
            return
        self._wide = wide
        direction = QBoxLayout.Direction.LeftToRight if wide else QBoxLayout.Direction.TopToBottom
        self._layout.setDirection(direction)
        self._layout.setStretch(0, 3 if wide else 0)
        self._layout.setStretch(1, 2 if wide else 0)
        self.updateGeometry()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._apply_direction()
