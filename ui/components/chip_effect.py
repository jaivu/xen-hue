try:
    from PyQt6.QtCore import Qt, QObject, QTimer, QSize
    from PyQt6.QtWidgets import QPushButton
except:
    from PyQt5.QtCore import Qt, QObject, QTimer, QSize
    from PyQt5.QtWidgets import QPushButton


EXTRA_CSS = """
QPushButton:hover { background: #3D484D; border-color: #A7C080; }
QPushButton:pressed { background: #2D353B; border-color: #7FBBB3; }
"""


class ChipEffect(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)

    def apply(self, btn):
        if btn.property("_chip_effected"):
            return
        btn.setProperty("_chip_effected", True)

        ss = btn.styleSheet()
        if ss and ":hover" not in ss and ":pressed" not in ss:
            btn.setStyleSheet(ss + "\n" + EXTRA_CSS)

        btn.clicked.connect(lambda: self._click_pop(btn))

    def _click_pop(self, btn):
        icon = btn.icon()
        if icon and not icon.isNull():
            orig = btn.iconSize()
            if orig.width() > 0:
                btn.setIconSize(QSize(orig.width() + 6, orig.height() + 6))
                QTimer.singleShot(80, lambda: self._set_icon_sz(btn, orig))

    def _set_icon_sz(self, btn, sz):
        try:
            btn.setIconSize(sz)
        except RuntimeError:
            pass
