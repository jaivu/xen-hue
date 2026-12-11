"""Sticky essentials for the rail layout.

Rows: PALETTE (locals chips, + Add, 60-30-10 bar, binding controls),
LOCAL/KEY/SHADOW/RIM, SHADING RAMP, HUE JOURNEY.

No color state lives here. Every control is a mirror: a click resolves the
CURRENT source widget through a callable at click time and fires it, so the
original handler runs unchanged. Sources are re-resolved because the palette
rebuilds its chips (deleteLater), and a stored reference would go stale.
"""
from PyQt6.QtCore import QTimer, Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame, QSizePolicy,
    QAbstractButton,
)

STRIP_QSS = """
QLabel#eyebrow { color: #D3C6AA; font-size: 10px; font-weight: 600; letter-spacing: 1px; }
QLabel#dim { color: #859289; font-size: 10px; }
QPushButton#add { background: transparent; color: #9DA9A0; border: 1px solid #475258;
                  border-radius: 6px; padding: 3px 8px; font-size: 11px; }
QPushButton#add:hover { color: #D3C6AA; border-color: #A7C080; }
QPushButton#ctl { background: transparent; color: #9DA9A0; border: 1px solid #475258;
                  border-radius: 6px; padding: 3px 8px; font-size: 11px; }
QPushButton#ctl:hover { color: #D3C6AA; border-color: #A7C080; }
QPushButton#chip { border: 0; border-radius: 6px; min-width: 24px; max-width: 24px;
                   min-height: 24px; max-height: 24px; }
QPushButton#chip:hover { border: 1px solid #D3C6AA; }
QPushButton#tog { background: #2D353B; color: #9DA9A0; border: 1px solid #475258;
                  border-radius: 6px; padding: 2px 6px; font-size: 10px; }
QPushButton#tog:checked { background: rgba(167,192,128,0.18); border-color: #A7C080; color: #D3C6AA; }
QPushButton#tog:hover { border-color: #5A675F; }
"""


def fire_resolved(resolver):
    """Resolve the current source and trigger it the way a user click would."""
    try:
        src = resolver() if callable(resolver) else resolver
    except Exception:
        return
    if src is None:
        return
    try:
        if isinstance(src, QAbstractButton):
            src.click()
        elif hasattr(getattr(src, "clicked", None), "emit"):
            src.clicked.emit()
    except RuntimeError:          # widget was deleted between resolve and fire
        return


def _hex(c: QColor) -> str:
    return c.name().upper()


def _oklab_L(c: QColor) -> float:
    """OKLab lightness, the ranking used by the 60-30-10 bar."""
    def lin(v):
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = lin(c.redF()), lin(c.greenF()), lin(c.blueF())
    l = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    return 0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s


def bar_proportions(colors):
    """Same rule as the Local palette bar: 60/30/10 for <=3, lightness-weighted above."""
    n = len(colors)
    if n == 0:
        return []
    if n == 1:
        return [1.0]
    if n == 2:
        return [0.6, 0.4]
    if n == 3:
        return [0.6, 0.3, 0.1]
    weights = [max(0.01, _oklab_L(c)) for c in colors]
    total = sum(weights)
    return [w / total for w in weights]


class _Seg(QPushButton):
    """Flat color segment that forwards its click to a resolved source."""

    def __init__(self, resolver, color: QColor, tip: str, height=16, parent=None):
        super().__init__(parent)
        self._resolver = resolver
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(height)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tip)
        self.setStyleSheet(f"QPushButton {{ background: {_hex(color)}; border: 0; border-radius: 0px; }}")
        self.clicked.connect(lambda: fire_resolved(self._resolver))


class EssentialsStrip(QFrame):
    REFRESH_MS = 250

    def __init__(self, get_locals, get_ramp, get_journey, get_swatches=None,
                 get_base=None, header_swatch=None, add_local=None,
                 get_bind_label=None, controls=None, toggles=None, shadow_modes=None,
                 parent=None):
        """
        get_locals()/get_ramp()/get_journey()/get_swatches() -> list of (QColor, resolver)
        resolver() -> the live source widget (or None)
        controls -> list of (label, resolver) for the binding row (Capture, Clear binding, Clear all)
        """
        super().__init__(parent)
        self.setObjectName("essentials")
        self.setStyleSheet(STRIP_QSS + "QFrame#essentials { background: transparent; border: 0; }")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._get_locals, self._get_ramp, self._get_journey = get_locals, get_ramp, get_journey
        self._get_swatches = get_swatches
        self._get_base, self._header_swatch = get_base, header_swatch
        self._add_local = add_local
        self._get_bind_label = get_bind_label
        self._controls = controls or []
        self._toggles = toggles or []            # [(label, resolver)] P3 / Equal L / SSS / RIM+
        self._shadow_modes = shadow_modes or []  # [(label, resolver)] Auto / -Hue / None / +Hue
        self._toggle_btns = []
        self._mode_btns = []
        self._signature = None

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 10)
        root.setSpacing(6)

        # PALETTE
        head = QHBoxLayout()
        t = QLabel("PALETTE")
        t.setObjectName("eyebrow")
        ratio = QLabel("60 · 30 · 10")
        ratio.setObjectName("dim")
        head.addWidget(t)
        head.addStretch()
        head.addWidget(ratio)
        root.addLayout(head)
        self._chips_row = QHBoxLayout()
        self._chips_row.setSpacing(6)
        root.addLayout(self._chips_row)
        self._bar_row = QHBoxLayout()
        self._bar_row.setSpacing(0)
        root.addLayout(self._bar_row)
        self._bind_row = QHBoxLayout()
        self._bind_row.setSpacing(6)
        root.addLayout(self._bind_row)

        # LOCAL / KEY / SHADOW / RIM
        self._swatch_row = QHBoxLayout()
        self._swatch_row.setSpacing(6)
        root.addLayout(self._swatch_row)

        # SHADING RAMP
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

        # P3 / Equal L / SSS / RIM+ and Shadow hue (mirror the Color Swatches section)
        self._toggle_row = QHBoxLayout()
        self._toggle_row.setSpacing(4)
        root.addLayout(self._toggle_row)
        self._mode_row = QHBoxLayout()
        self._mode_row.setSpacing(4)
        mlbl = QLabel("Shadow hue")
        mlbl.setObjectName("dim")
        self._mode_row.addWidget(mlbl)
        root.addLayout(self._mode_row)
        for label, resolver in self._toggles:
            b = QPushButton(label)
            b.setObjectName("tog")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, r=resolver: fire_resolved(r))
            self._toggle_row.addWidget(b)
            self._toggle_btns.append((b, resolver))
        self._toggle_row.addStretch()
        for label, resolver in self._shadow_modes:
            b = QPushButton(label)
            b.setObjectName("tog")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, r=resolver: fire_resolved(r))
            self._mode_row.addWidget(b)
            self._mode_btns.append((b, resolver))
        self._mode_row.addStretch()

        # HUE JOURNEY
        jhead = QHBoxLayout()
        jt = QLabel("HUE JOURNEY")
        jt.setObjectName("eyebrow")
        jhead.addWidget(jt)
        jhead.addStretch()
        root.addLayout(jhead)
        self._journey_row = QHBoxLayout()
        self._journey_row.setSpacing(0)
        root.addLayout(self._journey_row)
        legend = QLabel("Highlight → Local → Shadow → Bounce → Deep")
        legend.setObjectName("dim")
        root.addWidget(legend)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh)
        self._timer.start(self.REFRESH_MS)
        self._build_controls()
        self.refresh(force=True)

    @staticmethod
    def _clear(layout):
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _build_controls(self):
        for label, resolver in self._controls:
            b = QPushButton(label)
            b.setObjectName("ctl")
            b.clicked.connect(lambda _=False, r=resolver: fire_resolved(r))
            self._bind_row.addWidget(b)
        self._bind_status = QLabel("")
        self._bind_status.setObjectName("dim")
        self._bind_row.addStretch()
        self._bind_row.addWidget(self._bind_status)

    def refresh(self, force=False):
        try:
            locals_ = list(self._get_locals() or [])
            ramp = list(self._get_ramp() or [])
            journey = list(self._get_journey() or [])
            swatches = list(self._get_swatches() or []) if self._get_swatches else []
            base = QColor(self._get_base()) if self._get_base else None
            bind_text = self._get_bind_label() if self._get_bind_label else ""
        except Exception:
            return
        # mirror checked state of the original toggles (they change on their own)
        for b, resolver in self._toggle_btns + self._mode_btns:
            try:
                src = resolver()
                b.setChecked(bool(src is not None and src.isChecked()))
            except RuntimeError:
                pass
        if self._header_swatch is not None and base is not None:
            self._header_swatch.setStyleSheet(
                f"background: {_hex(base)}; border: 1px solid #475258; border-radius: 6px;")
        sig = (tuple(_hex(c) for c, _ in locals_), tuple(_hex(c) for c, _ in ramp),
               tuple(_hex(c) for c, _ in journey), tuple((l, _hex(c)) for l, c, _ in swatches),
               _hex(base) if base is not None else "", bind_text)
        if sig == self._signature and not force:
            return
        self._signature = sig

        # palette chips (first row of 8 max) + Add
        self._clear(self._chips_row)
        for i, (c, _res) in enumerate(locals_[:8]):
            chip = QPushButton()
            chip.setObjectName("chip")
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.setToolTip(f"Local {_hex(c)} — click to set")
            chip.setStyleSheet(f"QPushButton#chip {{ background: {_hex(c)}; }}")
            chip.clicked.connect(lambda _=False, idx=i: fire_resolved(lambda: self._local_widget(idx)))
            self._chips_row.addWidget(chip)
        add = QPushButton("+ Add")
        add.setObjectName("add")
        add.clicked.connect(lambda: self._add_local() if self._add_local else None)
        self._chips_row.addWidget(add)
        self._chips_row.addStretch()

        # 60-30-10 bar over all locals
        self._clear(self._bar_row)
        props = bar_proportions([c for c, _ in locals_])
        for i, ((c, _res), p) in enumerate(zip(locals_, props)):
            seg = _Seg(lambda idx=i: self._local_widget(idx), c, f"{_hex(c)} ({int(p * 100)}%)",
                       height=10)
            self._bar_row.addWidget(seg, max(1, int(p * 1000)))

        # binding status text
        self._bind_status.setText(bind_text or "")

        # Local / Key / Shadow / Rim
        self._clear(self._swatch_row)
        for idx, (label, c, _res) in enumerate(swatches):
            btn = _Seg(lambda k=idx: self._swatch_widget(k), c, f"{label} {_hex(c)} — click to set foreground",
                       height=30)
            btn.setText(label)
            fg = "#1E2326" if c.lightness() > 140 else "#D3C6AA"
            btn.setStyleSheet(
                f"QPushButton {{ background: {_hex(c)}; color: {fg}; border: 0; border-radius: 6px;"
                f" font-size: 10px; font-weight: 600; }}")
            self._swatch_row.addWidget(btn, 1)

        # ramp and journey
        self._clear(self._ramp_row)
        for i, (c, _res) in enumerate(ramp):
            self._ramp_row.addWidget(_Seg(lambda k=i: self._ramp_widget(k), c,
                                          f"R{i + 1} — click to set foreground"), 1)
        self._clear(self._journey_row)
        for i, (c, _res) in enumerate(journey):
            self._journey_row.addWidget(_Seg(lambda k=i: self._journey_widget(k), c,
                                             f"Journey step {i + 1} — click to set foreground"), 1)

        if self._header_swatch is not None:
            pass

    # resolvers injected by color_manager (re-scan at click time)
    def _local_widget(self, idx):
        return getattr(self, "_resolve_local", lambda i: None)(idx)

    def _swatch_widget(self, idx):
        return getattr(self, "_resolve_swatch", lambda i: None)(idx)

    def _ramp_widget(self, idx):
        return getattr(self, "_resolve_ramp", lambda i: None)(idx)

    def _journey_widget(self, idx):
        return getattr(self, "_resolve_journey", lambda i: None)(idx)
