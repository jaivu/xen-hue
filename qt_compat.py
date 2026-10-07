"""PyQt5 (Krita 5.x) / PyQt6 (Krita 6.x) shim - the only file that branches.

Inside Krita we must use the SAME binding Krita's DockWidget is built on,
otherwise Krita raises: "<Docker> cannot be converted to PyQt6.QtWidgets.QDockWidget".
So: if `krita` is importable, ask it. Outside Krita (tests/demo) prefer PyQt6.
"""


def _use_qt6() -> bool:
    try:
        import krita
    except ImportError:                      # standalone demo / unit tests
        try:
            import PyQt6  # noqa: F401
            return True
        except ImportError:
            return False
    try:
        from PyQt6.QtWidgets import QDockWidget
        return isinstance(krita.DockWidget, type) and issubclass(krita.DockWidget, QDockWidget)
    except (ImportError, TypeError):
        return False


QT6 = _use_qt6()

if QT6:
    from PyQt6 import QtCore, QtGui, QtWidgets
    LEFT_BUTTON = QtCore.Qt.MouseButton.LeftButton
    ANTIALIAS = QtGui.QPainter.RenderHint.Antialiasing
    SMOOTH = QtGui.QPainter.RenderHint.SmoothPixmapTransform
    FMT_ARGB32 = QtGui.QImage.Format.Format_ARGB32
    NO_PEN = QtCore.Qt.PenStyle.NoPen
    NO_BRUSH = QtCore.Qt.BrushStyle.NoBrush
    ODD_EVEN = QtCore.Qt.FillRule.OddEvenFill
    ROUND_CAP = QtCore.Qt.PenCapStyle.RoundCap
else:
    from PyQt5 import QtCore, QtGui, QtWidgets
    LEFT_BUTTON = QtCore.Qt.LeftButton
    ANTIALIAS = QtGui.QPainter.Antialiasing
    SMOOTH = QtGui.QPainter.SmoothPixmapTransform
    FMT_ARGB32 = QtGui.QImage.Format_ARGB32
    NO_PEN = QtCore.Qt.NoPen
    NO_BRUSH = QtCore.Qt.NoBrush
    ODD_EVEN = QtCore.Qt.OddEvenFill
    ROUND_CAP = QtCore.Qt.RoundCap

Signal = QtCore.pyqtSignal


def event_point(e):
    """Mouse position as QPointF in widget coords, on both Qt versions."""
    return e.position() if hasattr(e, "position") else e.localPos()