"""Sticky essentials strip for the rail layout: Palette, Shading ramp, Hue journey.

It does not own any color state. Each segment is a live mirror of an existing
ColorBtn, and a click forwards to that button with .click(), so the original
handler runs unchanged. A short timer re-reads colors and repaints on change.
"""
from PyQt6.QtCore import QTimer, Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame, QSizePolicy,
    QAbstractButton,
)


def fire(source):
    """Trigger a source control the same way a user click would.

    QAbstractButton (QPushButton) has click(). ColorBtn is a QWidget that emits
    its own `clicked` signal from mouseReleaseEvent, so emit that directly.
    """
    if isinstance(source, QAbstractButton):
        source.click()
    elif source is not None and hasattr(getattr(source, "clicked", None), "emit"):
        source.clicked.emit()

STRIP_QSS = """
QLabel#eyebrow { color: #D3C6AA; font-size: 10px; font-weight: 600; letter-spacing: 1px; }
QLabel#dim { color: #859289; font-size: 10px; }
QPushButton#add { background: transparent; color: #9DA9A0; border: 1px solid #475258;
                  border-radius: 6px; padding: 3px 8px; font-size: 11px; }
QPushButton#add:hover { color: #D3C6AA; border-color: #A7C080; }
QPushButton#chip { border: 0; border-radius: 6px; min-width: 24px; max-width: 24px;
                   min-height: 24px; max-height: 24px; }
QPushButton#chip:hover { border: 1px solid #D3C6AA; }
"""


def _hex(c: QColor) -> str:
    return c.name().upper()


class _Seg(QPushButton):
    """One flat color segment that forwards clicks to its source button."""

    def __init__(self, source, color: QColor, tip: str, parent=None):
        super().__init__(parent)
        self._source = source
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(16)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tip)
        self.setStyleSheet(f"QPushButton {{ background: {_hex(color)}; border: 0; border-radius: 0px; }}")
        self.clicked.connect(self._forward)

    def _forward(self):
        fire(self._source)


class EssentialsStrip(QFrame):
    """Palette chips + 60/30/10 bar, shading ramp, hue journey strip."""

    REFRESH_MS = 250

    def __init__(self, get_locals, get_ramp, get_journey, add_local=None, parent=None,
                 get_base=None, header_swatch=None, get_swatches=None):
        """
        get_locals()  -> list of (QColor, source_button)
        get_ramp()    -> list of (QColor, source_button)
        get_journey() -> list of (QColor, source_button)
        add_local()   -> callable that adds the current foreground to locals
        """
        super().__init__(parent)
        self.setObjectName("essentials")
        self.setStyleSheet(STRIP_QSS + "QFrame#essentials { background: transparent; border: 0; }")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._get_locals, self._get_ramp, self._get_journey = get_locals, get_ramp, get_journey
        self._add_local = add_local
        self._get_base = get_base
        self._get_swatches = get_swatches
        self._header_swatch = header_swatch
        self._signature = None
        for w in (self,):
            w.setMinimumWidth(0)

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 10)
        root.setSpacing(6)

        # Palette
        head = QHBoxLayout()
        self._pal_title = QLabel("PALETTE")
        self._pal_title.setObjectName("eyebrow")
        self._pal_ratio = QLabel("60 · 30 · 10")
        self._pal_ratio.setObjectName("dim")
        head.addWidget(self._pal_title)
        head.addStretch()
        head.addWidget(self._pal_ratio)
        root.addLayout(head)

        self._chips_row = QHBoxLayout()
        self._chips_row.setSpacing(6)
        root.addLayout(self._chips_row)

        self._bar_row = QHBoxLayout()
        self._bar_row.setSpacing(0)
        root.addLayout(self._bar_row)

        # Local / Key / Shadow / Rim (mirrors the Color Swatches row)
        self._swatch_row = QHBoxLayout()
        self._swatch_row.setSpacing(6)
        root.addLayout(self._swatch_row)

        # Shading ramp
        rhead = QHBoxLayout()
        rt = QLabel("SHADING RAMP")
        rt.setObjectName("eyebrow")
        rn = QLabel("R1–R12")
        rn.setObjectName("dim")
        rhead.addWidget(rt)
        rhead.addStretch()
        rhead.addWidget(rn)
        root.addLayout(rhead)
        self._ramp_row = QHBoxLayout()
        self._ramp_row.setSpacing(0)
        root.addLayout(self._ramp_row)

        # Hue journey
        jhead = QHBoxLayout()
        jt = QLabel("HUE JOURNEY")
        jt.setObjectName("eyebrow")
        jhead.addWidget(jt)
        jhead.addStretch()
        root.addLayout(jhead)
        self._journey_row = QHBoxLayout()
        self._journey_row.setSpacing(0)
        root.addLayout(self._journey_row)
        self._legend = QLabel("Highlight → Local → Shadow → Bounce → Deep")
        self._legend.setObjectName("dim")
        root.addWidget(self._legend)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh)
        self._timer.start(self.REFRESH_MS)
        self.refresh(force=True)

    # -- rendering ----------------------------------------------------------

    @staticmethod
    def _clear(layout):
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _signature_of(self, locals_, ramp, journey):
        return (tuple(_hex(c) for c, _ in locals_),
                tuple(_hex(c) for c, _ in ramp),
                tuple(_hex(c) for c, _ in journey))

    def refresh(self, force=False):
        try:
            locals_ = list(self._get_locals() or [])
            ramp = list(self._get_ramp() or [])
            journey = list(self._get_journey() or [])
        except Exception:
            return
        base = None
        if self._get_base is not None:
            try:
                base = QColor(self._get_base())
            except Exception:
                base = None
        if self._header_swatch is not None and base is not None:
            self._header_swatch.setStyleSheet(
                f"background: {_hex(base)}; border: 1px solid #475258; border-radius: 6px;")
        swatches = []
        if self._get_swatches is not None:
            try:
                swatches = list(self._get_swatches() or [])
            except Exception:
                swatches = []
        self._clear(self._swatch_row)
        for label, c, src in swatches:
            btn = _Seg(src, c, f"{label} {_hex(c)} — click to set foreground")
            btn.setFixedHeight(30)
            btn.setText(label)
            fg = "#1E2326" if c.lightness() > 140 else "#D3C6AA"
            btn.setStyleSheet(
                f"QPushButton {{ background: {_hex(c)}; color: {fg}; border: 0; border-radius: 6px;"
                f" font-size: 10px; font-weight: 600; }}")
            self._swatch_row.addWidget(btn, 1)
        sig = self._signature_of(locals_, ramp, journey) + (
            (_hex(base),) if base is not None else (),
            tuple((l, _hex(c)) for l, c, _ in swatches))
        if sig == self._signature and not force:
            return
        self._signature = sig

        self._clear(self._chips_row)
        for i, (c, src) in enumerate(locals_[:5]):
            chip = QPushButton()
            chip.setObjectName("chip")
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.setToolTip(f"Local {_hex(c)} — click to set")
            chip.setStyleSheet(f"QPushButton#chip {{ background: {_hex(c)}; }}")
            chip.clicked.connect(lambda _=False, s=src: fire(s))
            self._chips_row.addWidget(chip)
        add = QPushButton("+ Add")
        add.setObjectName("add")
        add.clicked.connect(lambda: self._add_local() if self._add_local else None)
        self._chips_row.addWidget(add)
        self._chips_row.addStretch()

        self._clear(self._bar_row)
        shares = (6, 3, 1)
        for n, (c, _src) in enumerate(locals_[:3]):
            seg = QFrame()
            seg.setFixedHeight(10)
            seg.setStyleSheet(f"background: {_hex(c)}; border-radius: 0px;")
            self._bar_row.addWidget(seg, shares[n])

        self._clear(self._ramp_row)
        for i, (c, src) in enumerate(ramp):
            self._ramp_row.addWidget(_Seg(src, c, f"R{i + 1} — click to set foreground"), 1)

        self._clear(self._journey_row)
        for i, (c, src) in enumerate(journey):
            self._journey_row.addWidget(_Seg(src, c, f"Journey step {i + 1} — click to set foreground"), 1)
