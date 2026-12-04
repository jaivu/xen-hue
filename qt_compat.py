"""PyQt6 Qt bindings and compatibility helpers."""

from PyQt6 import QtCore, QtGui, QtWidgets

QT6 = True

LEFT_BUTTON = QtCore.Qt.MouseButton.LeftButton
ANTIALIAS = QtGui.QPainter.RenderHint.Antialiasing
SMOOTH = QtGui.QPainter.RenderHint.SmoothPixmapTransform
FMT_ARGB32 = QtGui.QImage.Format.Format_ARGB32
NO_PEN = QtCore.Qt.PenStyle.NoPen
NO_BRUSH = QtCore.Qt.BrushStyle.NoBrush
ODD_EVEN = QtCore.Qt.FillRule.OddEvenFill
ROUND_CAP = QtCore.Qt.PenCapStyle.RoundCap
QShortcut = QtGui.QShortcut
QAction = QtGui.QAction

Signal = QtCore.pyqtSignal

# Re-export commonly used Qt classes
Qt = QtCore.Qt
QTimer = QtCore.QTimer
QEvent = QtCore.QEvent
QPropertyAnimation = QtCore.QPropertyAnimation
QEasingCurve = QtCore.QEasingCurve
QKeySequence = QtGui.QKeySequence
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
    """Mouse position as QPointF in widget coords."""
    return e.position()


def global_pos(e):
    """Global mouse position as QPointF."""
    return e.globalPosition()
