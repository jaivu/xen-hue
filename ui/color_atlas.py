"""
Wada Sanzo Color Atlas — modern grid + detail browser.
Everforest Dark Medium theme.
"""

from typing import Optional

try:
    from PyQt6.QtCore import Qt, pyqtSignal, QTimer
    from PyQt6.QtWidgets import (
        QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
        QLineEdit, QPushButton, QLabel, QScrollArea,
        QStackedWidget, QSizePolicy, QFrame,
    )
    from PyQt6.QtGui import QColor, QFont, QIcon, QPixmap, QPainter, QGuiApplication
    from PyQt6.QtCore import QMimeData
    _Qt_ScrollAlwaysOff = Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    _Qt_AlignLeft = Qt.AlignmentFlag.AlignLeft
    _Qt_AlignCenter = Qt.AlignmentFlag.AlignCenter
    _QFont_Bold = QFont.Weight.Bold
    _QSizePolicy_Ignored = QSizePolicy.Policy.Ignored
    _QSizePolicy_Fixed = QSizePolicy.Policy.Fixed
    _QSizePolicy_Expanding = QSizePolicy.Policy.Expanding
except ImportError:
    from PyQt5.QtCore import Qt, pyqtSignal, QTimer
    from PyQt5.QtWidgets import (
        QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
        QLineEdit, QPushButton, QLabel, QScrollArea,
        QStackedWidget, QSizePolicy, QFrame,
    )
    from PyQt5.QtGui import QColor, QFont, QIcon, QPixmap, QPainter, QGuiApplication
    from PyQt5.QtCore import QMimeData
    _Qt_ScrollAlwaysOff = Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    _Qt_AlignLeft = Qt.AlignmentFlag.AlignLeft
    _Qt_AlignCenter = Qt.AlignmentFlag.AlignCenter
    _QFont_Bold = QFont.Weight.Bold
    _QSizePolicy_Ignored = QSizePolicy.Ignored
    _QSizePolicy_Fixed = QSizePolicy.Fixed
    _QSizePolicy_Expanding = QSizePolicy.Expanding

from ..compute.wada_sanzo import ATLAS, HUE_GROUPS, search, get_hue_range, get_by_hex, get_palettes


# ── Everforest Dark Medium palette ───────────────────────────────────
_BG = "#2D353B"
_SURFACE = "#343F44"
_SURFACE2 = "#3D484D"
_BORDER = "#475258"
_TEXT = "#D3C6AA"
_TEXT_DIM = "#859289"
_ACCENT = "#A7C080"
_ACCENT_BLUE = "#7FBBB3"
_CHIP_BORDER = "#475258"
_CHIP_BORDER_HOVER = "#A7C080"

# ── Shared ────────────────────────────────────────────────────────────
_CHIP_SIZE = 16
_COLS = 12
_CARD_HEIGHT = 24
_CARD_COLS = 2
_PILL_STYLE = (
    f"QPushButton {{"
    f"  background: {_SURFACE2}; color: {_TEXT_DIM};"
    f"  border: 1px solid {_BORDER}; border-radius: 10px;"
    f"  padding: 2px 8px; font-size: 10px;"
    f"}}"
    f"QPushButton:hover {{"
    f"  background: {_SURFACE}; color: {_TEXT}; border-color: {_ACCENT};"
    f"}}"
    f"QPushButton:checked {{"
    f"  background: {_ACCENT}; color: {_BG};"
    f"  font-weight: bold;"
    f"}}"
)

_SEARCH_STYLE = (
    f"QLineEdit {{"
    f"  background: {_SURFACE2}; color: {_TEXT};"
    f"  border: 1px solid {_BORDER}; border-radius: 12px;"
    f"  padding: 4px 10px; font-size: 11px;"
    f"}}"
    f"QLineEdit:focus {{"
    f"  border-color: {_ACCENT};"
    f"}}"
)

_CHIP_STYLE = (
    "QPushButton {{"
    "  background-color: rgb({r},{g},{b});"
    "  border: none;"
    "  border-radius: 0px;"
    "}}"
    "QPushButton:hover {{"
    "  background-color: rgb({r},{g},{b});"
    "  border: 2px solid " + _CHIP_BORDER_HOVER + ";"
    "  border-radius: 0px;"
    "}}"
)

_BACK_STYLE = (
    f"QPushButton {{"
    f"  background: {_SURFACE2}; color: {_TEXT};"
    f"  border: 1px solid {_BORDER}; border-radius: 8px;"
    f"  padding: 4px 12px; font-size: 11px;"
    f"}}"
    f"QPushButton:hover {{"
    f"  background: {_ACCENT}; color: {_BG};"
    f"}}"
)

_ADD_STYLE = (
    f"QPushButton {{"
    f"  background: {_SURFACE2}; color: {_TEXT};"
    f"  border: 1px solid {_BORDER}; border-radius: 6px;"
    f"  font-weight: bold; font-size: 13px;"
    f"  padding: 0px 6px;"
    f"}}"
    f"QPushButton:hover {{"
    f"  background: {_ACCENT}; color: {_BG}; border-color: {_ACCENT};"
    f"}}"
)

# ── Helpers ────────────────────────────────────────────────────────────
def _make_chip(hex_: str, size: int = _CHIP_SIZE) -> QPushButton:
    b = QPushButton()
    b.setSizePolicy(_QSizePolicy_Expanding, _QSizePolicy_Expanding)
    b.setMinimumSize(0, 0)
    b.setFlat(True)
    qc = QColor("#" + hex_)
    r, g, b_ = qc.red(), qc.green(), qc.blue()
    b.setStyleSheet(_CHIP_STYLE.format(r=r, g=g, b=b_))
    return b


# ── Grid Page ──────────────────────────────────────────────────────────
class AtlasGridPage(QWidget):
    colorSelected = pyqtSignal(str)
    HUE_NAMES = [name for _, _, name in HUE_GROUPS]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(f"background: {_BG};")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(6, 6, 6, 6)
        self._layout.setSpacing(6)

        # ── Search ──
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search colors…")
        self._search.setStyleSheet(_SEARCH_STYLE)
        self._search.textChanged.connect(self._on_search)
        self._layout.addWidget(self._search)

        # ── Hue pills ──
        fl = QHBoxLayout()
        fl.setSpacing(4)
        self._hue_btns: list[QPushButton] = []
        for hn in self.HUE_NAMES:
            b = QPushButton(hn)
            b.setCheckable(True)
            b.setStyleSheet(_PILL_STYLE)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(self._on_hue_filter)
            self._hue_btns.append(b)
            fl.addWidget(b)
        self._clear_btn = QPushButton("✕")
        self._clear_btn.setFixedSize(22, 22)
        self._clear_btn.setToolTip("Clear filter")
        self._clear_btn.setStyleSheet(
            f"QPushButton {{"
            f"  background: {_SURFACE2}; color: {_TEXT_DIM};"
            f"  border: 1px solid {_BORDER};"
            f"  font-size: 10px; padding: 0;"
            f"}}"
            f"QPushButton:hover {{ background: {_ACCENT}; color: {_BG}; }}"
        )
        self._clear_btn.clicked.connect(self._clear_filters)
        fl.addWidget(self._clear_btn)
        fl.addStretch()
        self._layout.addLayout(fl)

        # ── Grid scroll ──
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(_Qt_ScrollAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setStyleSheet(
            f"QScrollArea {{ border: none; background: transparent; }}"
            f"QScrollBar:vertical {{ width: 6px; background: {_SURFACE}; }}"
            f"QScrollBar::handle:vertical {{ background: {_BORDER}; border-radius: 3px; }}"
        )

        self._grid_widget = QWidget()
        self._grid_widget.setStyleSheet(f"background: transparent;")
        self._grid = QGridLayout(self._grid_widget)
        self._grid.setSpacing(0)
        self._grid.setContentsMargins(0, 0, 0, 0)
        scroll.setWidget(self._grid_widget)
        self._layout.addWidget(scroll)
        self._scroll = scroll

        self._all_chips: list[QPushButton] = []
        self._current_results: list = []
        self._create_all_chips()
        self._show_chips(ATLAS)
        self._active_hue: Optional[int] = None
        QTimer.singleShot(0, self._fit_chips)

    def _fit_chips(self):
        """Size every chip equally so the grid fills the viewport with no
        gaps, no scroll bar, and no leftover that would clip the mosaic."""
        if not self._all_chips:
            return
        total_rows = (len(self._all_chips) + _COLS - 1) // _COLS
        vp_w = self._scroll.viewport().width()
        vp_h = self._scroll.viewport().height()
        if vp_w <= 0 or vp_h <= 0:
            return
        w = max(10, vp_w // _COLS)
        h = max(6, vp_h // total_rows)
        for c in self._all_chips:
            c.setFixedSize(w, h)
        self._grid_widget.setMinimumWidth(w * _COLS)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QTimer.singleShot(0, self._fit_chips)

    def _create_all_chips(self):
        for idx, c in enumerate(ATLAS):
            chip = _make_chip(c.hex)
            chip.setToolTip(f"{c.name}  •  #{c.hex}")
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(lambda _, h=c.hex: self.colorSelected.emit("#" + h))
            self._grid.addWidget(chip, idx // _COLS, idx % _COLS)
            self._all_chips.append(chip)

    def _show_chips(self, colors):
        idxs = {c.index for c in colors}
        for i, chip in enumerate(self._all_chips):
            chip.setVisible(i in idxs)
        self._current_results = colors

    def _on_search(self, text: str):
        if text.strip():
            results = search(text.strip())
        elif self._active_hue is not None:
            start, end = HUE_GROUPS[self._active_hue][0], HUE_GROUPS[self._active_hue][1]
            results = get_hue_range(start, end)
        else:
            results = ATLAS
        self._show_chips(results)

    def _on_hue_filter(self):
        b = self.sender()
        if b is None:
            return
        for btn in self._hue_btns:
            btn.setChecked(btn is b)
        self._active_hue = self._hue_btns.index(b) if b.isChecked() else None
        self._search.clear()
        if self._active_hue is not None:
            start, end = HUE_GROUPS[self._active_hue][0], HUE_GROUPS[self._active_hue][1]
            self._show_chips(get_hue_range(start, end))
        else:
            self._show_chips(ATLAS)

    def _clear_filters(self):
        self._search.clear()
        for btn in self._hue_btns:
            btn.setChecked(False)
        self._active_hue = None
        self._show_chips(ATLAS)


# ── Detail Page ───────────────────────────────────────────────────────
class DetailPage(QWidget):
    navigatedToColor = pyqtSignal(str)
    paletteAddRequested = pyqtSignal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(f"background: {_BG};")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(8, 8, 8, 8)
        self._layout.setSpacing(8)

        # ── Back + header ──
        header = QHBoxLayout()
        self._back_btn = QPushButton("← Back")
        self._back_btn.setStyleSheet(_BACK_STYLE)
        self._back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        header.addWidget(self._back_btn)
        header.addStretch()
        self._layout.addLayout(header)

        # ── Compact swatch row ──
        swatch_row = QHBoxLayout()
        swatch_row.setSpacing(8)

        self._swatch = QPushButton()
        self._swatch.setFixedSize(25, 25)
        self._swatch.setCursor(Qt.CursorShape.PointingHandCursor)
        self._swatch.setStyleSheet(f"border-radius: 6px; border: 1px solid {_CHIP_BORDER};")
        swatch_row.addWidget(self._swatch)

        name_col = QVBoxLayout()
        name_col.setSpacing(2)
        self._name_label = QLabel()
        self._name_label.setFont(QFont("sans-serif", 11, _QFont_Bold))
        self._name_label.setStyleSheet(f"color: {_TEXT};")
        name_col.addWidget(self._name_label)

        self._hex_label = QLabel()
        self._hex_label.setFont(QFont("monospace", 9))
        self._hex_label.setStyleSheet(f"color: {_TEXT_DIM};")
        self._hex_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hex_label.mousePressEvent = self._on_hex_clicked
        name_col.addWidget(self._hex_label)
        swatch_row.addLayout(name_col)
        swatch_row.addStretch()

        self._layout.addLayout(swatch_row)

        # ── Palette list ──
        pal_scroll = QScrollArea()
        pal_scroll.setWidgetResizable(True)
        pal_scroll.setHorizontalScrollBarPolicy(_Qt_ScrollAlwaysOff)
        pal_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        pal_scroll.setStyleSheet(
            f"QScrollArea {{ border: none; background: transparent; }}"
            f"QScrollBar:vertical {{ width: 6px; background: {_SURFACE}; }}"
            f"QScrollBar::handle:vertical {{ background: {_BORDER}; border-radius: 3px; }}"
        )

        self._palettes_container = QWidget()
        self._palettes_container.setStyleSheet(f"background: transparent;")
        self._palettes_container_layout = QVBoxLayout(self._palettes_container)
        self._palettes_container_layout.setContentsMargins(0, 0, 0, 0)
        self._palettes_container_layout.setSpacing(0)
        self._palettes_grid = QGridLayout()
        self._palettes_grid.setSpacing(0)
        self._palettes_grid.setContentsMargins(0, 0, 0, 0)
        self._palettes_container_layout.addLayout(self._palettes_grid)
        self._palettes_container_layout.addStretch(1)

        pal_scroll.setWidget(self._palettes_container)
        self._layout.addWidget(pal_scroll)

        self._current_hex: Optional[str] = None

    @property
    def current_hex(self) -> Optional[str]:
        return self._current_hex

    def _on_hex_clicked(self, event):
        try:
            mime = QMimeData()
            mime.setText("#" + (self._current_hex or ""))
            QGuiApplication.clipboard().setMimeData(mime)
            self._hex_label.setText(f"#{self._current_hex}  (copied)")
            QTimer.singleShot(1500, self._restore_hex_label)
        except Exception:
            pass

    def _restore_hex_label(self):
        if self._current_hex:
            self._hex_label.setText(f"#{self._current_hex}")

    def _make_proportional_bar(self, pal, bar_height=24):
        """Create a horizontal bar with proportional color segments (60-30-10 rule)."""
        items = []
        for ph, pname in pal:
            c = get_by_hex(ph)
            chroma = c.oklch[2] if c else 0.0
            items.append((chroma, ph, pname))
        items.sort(key=lambda x: x[0])  # muted -> vivid

        n = len(items)
        if n == 1:
            props = [1.0]
        elif n == 2:
            props = [0.6, 0.4]
        elif n == 3:
            props = [0.6, 0.3, 0.1]
            items = items[:3]
        else:
            # n > 3: chroma-ranked proportional (higher chroma = wider segment)
            weights = [max(0.01, c) for c, _, _ in items]
            total = sum(weights)
            props = [w / total for w in weights]

        bar = QWidget()
        bar.setFixedHeight(bar_height)
        layout = QHBoxLayout(bar)
        layout.setSpacing(1)
        layout.setContentsMargins(0, 0, 0, 0)

        for (_, ph, pname), prop in zip(items, props):
            seg = QPushButton()
            seg.setToolTip(f"{pname}  •  #{ph.upper()} ({int(round(prop * 100))}%)")
            seg.setCursor(Qt.CursorShape.PointingHandCursor)
            seg.setFlat(True)
            # Ignore the button's native minimum size so every segment keeps
            # exactly its proportional share — no squishing/clipping in
            # narrow cards.
            seg.setMinimumSize(0, 0)
            seg.setSizePolicy(_QSizePolicy_Ignored, _QSizePolicy_Fixed)
            qc = QColor("#" + ph)
            rr, gg, bb = qc.red(), qc.green(), qc.blue()
            seg.setStyleSheet(
                f"QPushButton {{ background-color: rgb({rr},{gg},{bb}); border: none; border-radius: 0px; }}"
                f"QPushButton:hover {{ border: 2px solid {_CHIP_BORDER_HOVER}; border-radius: 0px; }}"
            )
            seg.clicked.connect(lambda _, h=ph: self.navigatedToColor.emit("#" + h.upper()))
            layout.addWidget(seg, max(1, int(round(prop * 100))))

        # Round corners via container style
        bar.setStyleSheet(
            f"background: transparent;"
        )
        return bar

    def show_color(self, hex_: str):
        self._current_hex = hex_.upper()
        c = get_by_hex(self._current_hex)
        if c is None:
            return
        r, g, b = int(c.rgb[0] * 255), int(c.rgb[1] * 255), int(c.rgb[2] * 255)
        self._swatch.setStyleSheet(
            f"background-color: rgb({r},{g},{b}); border-radius: 6px; border: 2px solid {_CHIP_BORDER};"
        )
        self._name_label.setText(c.name)
        self._hex_label.setText(f"#{c.hex}")

        # Clear old palettes
        while self._palettes_grid.count():
            item = self._palettes_grid.takeAt(0)
            if item and item.widget():
                item.widget().deleteLater()

        palettes = get_palettes(self._current_hex)
        if not palettes:
            empty = QLabel("No palettes for this color")
            empty.setStyleSheet(f"color: {_TEXT_DIM}; padding: 8px; font-size: 11px;")
            self._palettes_grid.addWidget(empty, 0, 0)
            return

        card_cols = _CARD_COLS
        for pi, pal in enumerate(palettes):
            row_i, col_i = pi // card_cols, pi % card_cols
            pal_frame = QFrame()
            pal_frame.setFixedHeight(_CARD_HEIGHT)
            pal_frame.setSizePolicy(_QSizePolicy_Expanding, _QSizePolicy_Fixed)
            pal_frame.setStyleSheet(
                f"QFrame {{ background: {_SURFACE}; border: 1px solid {_BORDER}; border-radius: 6px; }}"
            )
            inner = QHBoxLayout(pal_frame)
            inner.setSpacing(4)
            inner.setContentsMargins(3, 2, 3, 2)

            bar = self._make_proportional_bar(pal, bar_height=_CARD_HEIGHT - 8)
            inner.addWidget(bar, 1)

            add_btn = QPushButton("+")
            add_btn.setFixedSize(18, 18)
            add_btn.setStyleSheet(_ADD_STYLE)
            add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            add_btn.setToolTip("Add to local palette")
            add_btn.clicked.connect(lambda checked, p=pal: self.paletteAddRequested.emit(p))
            inner.addWidget(add_btn)
            self._palettes_grid.addWidget(pal_frame, row_i, col_i)

        # Equal column widths so every card lines up at the same size.
        for cidx in range(card_cols):
            self._palettes_grid.setColumnStretch(cidx, 1)
        # Odd count: keep the last card at a single-column width with a
        # transparent filler on its right so the grid stays balanced.
        if len(palettes) % card_cols:
            filler = QWidget()
            filler.setStyleSheet("background: transparent;")
            self._palettes_grid.addWidget(filler, len(palettes) // card_cols, 1)

    @property
    def back_btn(self) -> QPushButton:
        return self._back_btn

    @property
    def swatch_btn(self) -> QPushButton:
        return self._swatch


# ── Main Widget ───────────────────────────────────────────────────────
class ColorAtlasWidget(QStackedWidget):
    colorSelected = pyqtSignal(str)
    addPaletteRequested = pyqtSignal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._grid_page = AtlasGridPage()
        self._detail_page = DetailPage()

        self.addWidget(self._grid_page)
        self.addWidget(self._detail_page)

        self._grid_page.colorSelected.connect(self._on_chip_selected)
        self._detail_page.back_btn.clicked.connect(lambda: self.setCurrentIndex(0))
        self._detail_page.swatch_btn.clicked.connect(self._on_swatch_clicked)
        self._detail_page.navigatedToColor.connect(self._on_chip_selected)
        self._detail_page.paletteAddRequested.connect(self.addPaletteRequested.emit)

        self.setCurrentIndex(0)

    def _on_chip_selected(self, hex_: str):
        self._detail_page.show_color(hex_)
        self.setCurrentIndex(1)

    def _on_swatch_clicked(self):
        h = self._detail_page.current_hex
        if h:
            self.colorSelected.emit(h)

    def reset(self):
        """Reset the color atlas to default state."""
        # Return to grid page
        self.setCurrentIndex(0)
        # Clear search
        self._grid_page._search.clear()
        # Clear hue filters
        self._grid_page._clear_filters()
        # Reset active hue
        self._grid_page._active_hue = None
