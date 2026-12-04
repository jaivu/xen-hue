"""Floating toast notification widget."""

from PyQt6.QtWidgets import (
    QWidget, QLabel, QVBoxLayout, QGraphicsOpacityEffect, QGraphicsDropShadowEffect,
)
from PyQt6.QtGui import QColor
from PyQt6.QtCore import (
    Qt, QPointF, QRect, QTimer, QEvent, QPropertyAnimation, QEasingCurve, QParallelAnimationGroup,
)


class FloatingNotification(QWidget):
    """Floating pill notification that slides up and fades in with easing."""

    _STYLES = {
        "info":    "background: #3F5865; color: #D3C6AA;",
        "success": "background: #48584E; color: #A7C080;",
        "warning": "background: #55544A; color: #DBBC7F;",
        "error":   "background: #59464C; color: #E67E80;",
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self._label = QLabel(self)
        self._label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._label.setStyleSheet(
            "font-size: 11px; font-weight: bold; background: transparent;"
            "padding: 6px 24px; border: none;"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._label)
        self.setFixedHeight(32)
        self.hide()

        # Drop shadow
        self._shadow = QGraphicsDropShadowEffect(self)
        self._shadow.setBlurRadius(16)
        self._shadow.setOffset(0, 2)
        self._shadow.setColor(QColor(0, 0, 0, 90))
        self.setGraphicsEffect(self._shadow)

        # Slide-up animation
        self._slide_anim = QPropertyAnimation(self, b"geometry")
        self._slide_anim.setDuration(300)
        self._slide_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        # Fade in via opacity
        self._opacity = QGraphicsOpacityEffect(self)
        self._opacity.setOpacity(0.0)

        # Show group: slide
        self._show_group = QParallelAnimationGroup(self)
        self._show_group.addAnimation(self._slide_anim)

        # Hide group
        self._hide_group = QParallelAnimationGroup(self)
        self._hide_slide = QPropertyAnimation(self, b"geometry")
        self._hide_slide.setDuration(250)
        self._hide_slide.setEasingCurve(QEasingCurve.Type.InCubic)
        self._hide_group.addAnimation(self._hide_slide)
        self._hide_group.finished.connect(self.hide)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.dismiss)

    def _fit_to_content(self):
        """Size pill to full parent width."""
        pw = self.parent()
        if pw is None:
            return
        self.setFixedWidth(pw.width() - 40)

    def show_message(self, message, duration_ms=2000, level="info"):
        self._hide_timer.stop()
        self._show_group.stop()
        self._hide_group.stop()

        self._label.setText(message)
        style = self._STYLES.get(level, self._STYLES["info"])
        self.setStyleSheet(f"border-radius: 14px; {style}")

        pw = self.parent()
        if pw is None:
            return

        # Dynamic sizing
        self.setFixedHeight(32)
        self._fit_to_content()

        pw_w = pw.width()
        pw_h = pw.height()
        w = self.width()
        h = self.height()
        x = (pw_w - w) // 2
        center_y = (pw_h - h) // 2
        start_y = center_y + 30

        self.move(x, start_y)
        self.show()
        self.raise_()

        self._slide_anim.setStartValue(QRect(x, start_y, w, h))
        self._slide_anim.setEndValue(QRect(x, center_y, w, h))
        self._show_group.start()

        self._hide_timer.start(duration_ms)

    def dismiss(self):
        self._hide_timer.stop()
        self._show_group.stop()

        r = self.geometry()
        self._hide_slide.setStartValue(r)
        self._hide_slide.setEndValue(QRect(r.x(), r.y() + 25, r.width(), r.height()))
        self._hide_group.start()

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            if self.isVisible():
                self._fit_to_content()
                pw = self.parent()
                if pw is not None:
                    r = self.geometry()
                    x = (pw.width() - r.width()) // 2
                    center_y = (pw.height() - r.height()) // 2
                    self.move(x, center_y)
        return super().eventFilter(obj, event)
