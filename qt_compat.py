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
    QShortcut = QtGui.QShortcut  # PyQt6: QtGui
    QAction = QtGui.QAction  # PyQt6: QtGui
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
    QShortcut = QtWidgets.QShortcut  # PyQt5: QtWidgets
    QAction = QtWidgets.QAction  # PyQt5: QtWidgets

Signal = QtCore.pyqtSignal

# Re-export commonly used Qt classes
Qt = QtCore.Qt
QTimer = QtCore.QTimer
QEvent = QtCore.QEvent
QPropertyAnimation = QtCore.QPropertyAnimation
QEasingCurve = QtCore.QEasingCurve
QKeySequence = QtGui.QKeySequence
QShortcut = QShortcut  # re-export from above
QAction = QAction  # re-export from above
QCursor = QtGui.QCursor
QColor = QtGui.QColor
QPen = QtGui.QPen
QBrush = QtGui.QBrush
QPainter = QtGui.QPainter
QImage = QtGui.QImage
QPixmap = QtGui.QPixmap
QPointF = QtCore.QPointF
QRect = QtCore.QRect
QRectF = QtCore.QRectF
QSize = QtCore.QSize
QPolygonF = QtGui.QPolygonF
QPainterPath = QtGui.QPainterPath
QConicalGradient = QtGui.QConicalGradient
QLinearGradient = QtGui.QLinearGradient
QRadialGradient = QtGui.QRadialGradient
QFont = QtGui.QFont
QFontMetrics = QtGui.QFontMetrics

def event_point(e):
    """Mouse position as QPointF in widget coords, on both Qt versions."""
    return e.position() if hasattr(e, "position") else e.localPos()

def global_pos(e):
    """Global mouse position as QPointF, on both Qt versions."""
    return e.globalPosition() if hasattr(e, "globalPosition") else e.globalPos()