"""
Wada Sanzo Color Atlas — modern grid + detail browser.
Everforest Dark Medium theme.
"""

from typing import Optional

from PyQt6.QtCore import Qt, pyqtSignal, QTimer
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
    QLineEdit, QPushButton, QLabel, QScrollArea,
    QStackedWidget, QSizePolicy, QFrame,
)
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPixmap, QPainter, QPainterPath, QPen, QGuiApplication
from PyQt6.QtCore import QMimeData
_Qt_ScrollAlwaysOff = Qt.ScrollBarPolicy.ScrollBarAlwaysOff
_Qt_AlignLeft = Qt.AlignmentFlag.AlignLeft
_Qt_AlignCenter = Qt.AlignmentFlag.AlignCenter
_QFont_Bold = QFont.Weight.Bold
_QSizePolicy_Ignored = QSizePolicy.Policy.Ignored
_QSizePolicy_Fixed = QSizePolicy.Policy.Fixed
_QSizePolicy_Expanding = QSizePolicy.Policy.Expanding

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
        self.setStyleSheet("background: transparent;")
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
def _hue_group_name(index: int) -> str:
    for start, end, name in HUE_GROUPS:
        if start <= index <= end:
            return name.upper()
    return "ATLAS"


class _ElideLabel(QLabel):
    """Single-line label that elides overflow text cleanly on resize."""

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self._full_text = text
        self.setMinimumWidth(0)
        self.setSizePolicy(_QSizePolicy_Expanding, _QSizePolicy_Fixed)

    def setFullText(self, text: str):
        self._full_text = text
        self._update_elide()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_elide()

    def _update_elide(self):
        fm = QFontMetrics(self.font())
        w = max(12, self.width())
        self.setText(fm.elidedText(self._full_text, Qt.TextElideMode.ElideRight, w))


class _ProportionalBar(QWidget):
    """Rounded proportional 60-30-10 harmony bar with 2px dividers and click navigation."""
    colorClicked = pyqtSignal(str)

    def __init__(self, items_props, bar_height=30, parent=None):
        super().__init__(parent)
        self.setFixedHeight(bar_height)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hover_idx = -1
        self._segments = []
        total_prop = sum(p for _, p in items_props) or 1.0
        acc = 0.0
        for (_, ph, pname), prop in items_props:
            frac = prop / total_prop
            qc = QColor("#" + ph)
            pct = int(round(frac * 100))
            self._segments.append((acc, acc + frac, qc, ph.upper(), pname, pct))
            acc += frac

    def _idx_at(self, x: float) -> int:
        w = max(1.0, float(self.width()))
        frac = x / w
        for i, (f0, f1, *_rest) in enumerate(self._segments):
            if f0 <= frac <= f1 or (i == len(self._segments) - 1 and frac >= f0):
                return i
        return -1

    def mouseMoveEvent(self, event):
        idx = self._idx_at(event.position().x())
        if idx != self._hover_idx:
            self._hover_idx = idx
            if 0 <= idx < len(self._segments):
                _, _, _, ph, pname, pct = self._segments[idx]
                self.setToolTip(f"{pname}  •  #{ph} ({pct}%)")
            else:
                self.setToolTip("")
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        if self._hover_idx != -1:
            self._hover_idx = -1
            self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            idx = self._idx_at(event.position().x())
            if 0 <= idx < len(self._segments):
                ph = self._segments[idx][3]
                self.colorClicked.emit("#" + ph)
                return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())
        if w <= 0 or h <= 0 or not self._segments:
            p.end()
            return

        clip_path = QPainterPath()
        clip_path.addRoundedRect(0.0, 0.0, w, h, 6.0, 6.0)
        p.setClipPath(clip_path)

        n = len(self._segments)
        gap = 2.0
        for i, (f0, f1, qc, *_rest) in enumerate(self._segments):
            x0 = f0 * w
            x1 = f1 * w
            if i > 0:
                x0 += gap / 2.0
            if i < n - 1:
                x1 -= gap / 2.0
            seg_w = max(1.0, x1 - x0)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qc)
            p.drawRect(int(round(x0)), 0, int(round(x1)) - int(round(x0)), int(h))

            if i == self._hover_idx:
                p.setPen(QPen(QColor(_ACCENT), 2.0))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRect(int(round(x0)) + 1, 1, max(1, int(round(seg_w)) - 2), int(h) - 2)

        p.end()


class DetailPage(QWidget):
    navigatedToColor = pyqtSignal(str)
    paletteAddRequested = pyqtSignal(list)
    useAsLocalRequested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background: transparent;")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(8, 6, 8, 8)
        self._layout.setSpacing(8)

        # ── Back button ──
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        self._back_btn = QPushButton("‹  Back to atlas")
        self._back_btn.setStyleSheet(
            f"QPushButton {{"
            f"  background: {_SURFACE2}; color: {_TEXT_DIM};"
            f"  border: 1px solid {_BORDER}; border-radius: 6px;"
            f"  padding: 4px 10px; font-size: 11px;"
            f"}}"
            f"QPushButton:hover {{ background: {_SURFACE}; color: {_TEXT}; border-color: {_ACCENT}; }}"
        )
        self._back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        header.addWidget(self._back_btn)
        header.addStretch()
        self._layout.addLayout(header)

        # ── Hero color card ──
        hero_card = QFrame()
        hero_card.setStyleSheet(
            f"QFrame {{ background: #313B40; border: 1px solid {_BORDER}; border-radius: 8px; }}"
        )
        hero_layout = QHBoxLayout(hero_card)
        hero_layout.setContentsMargins(10, 10, 10, 10)
        hero_layout.setSpacing(12)

        self._swatch = QPushButton()
        self._swatch.setFixedSize(52, 52)
        self._swatch.setCursor(Qt.CursorShape.PointingHandCursor)
        self._swatch.setToolTip("Click to use as local color")
        self._swatch.setStyleSheet(f"border-radius: 8px; border: 1px solid {_BORDER};")
        hero_layout.addWidget(self._swatch, 0, Qt.AlignmentFlag.AlignVCenter)

        info_col = QVBoxLayout()
        info_col.setContentsMargins(0, 0, 0, 0)
        info_col.setSpacing(4)

        self._name_label = QLabel()
        self._name_label.setFont(QFont("sans-serif", 13, _QFont_Bold))
        self._name_label.setStyleSheet(f"color: {_TEXT}; border: none; background: transparent;")
        info_col.addWidget(self._name_label)

        hex_row = QHBoxLayout()
        hex_row.setContentsMargins(0, 0, 0, 0)
        hex_row.setSpacing(0)
        self._hex_btn = QPushButton()
        self._hex_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hex_btn.setToolTip("Copy hex color")
        self._hex_btn.setStyleSheet(
            f"QPushButton {{"
            f"  background: {_BG}; color: {_TEXT};"
            f"  border: 1px solid {_BORDER}; border-radius: 5px;"
            f"  padding: 2px 8px; font-family: monospace; font-size: 10px;"
            f"}}"
            f"QPushButton:hover {{ border-color: {_ACCENT}; color: {_ACCENT}; }}"
        )
        self._hex_btn.clicked.connect(self._on_hex_clicked)
        hex_row.addWidget(self._hex_btn)
        hex_row.addStretch()
        info_col.addLayout(hex_row)

        meta_row = QHBoxLayout()
        meta_row.setContentsMargins(0, 2, 0, 0)
        meta_row.setSpacing(6)
        _badge_style = (
            f"QLabel {{ background: {_BG}; color: {_TEXT_DIM};"
            f" border: 1px solid {_BORDER}; border-radius: 8px;"
            f" padding: 1px 8px; font-size: 9px; font-weight: bold; }}"
        )
        self._cat_badge = QLabel()
        self._cat_badge.setStyleSheet(_badge_style)
        meta_row.addWidget(self._cat_badge)

        self._num_badge = QLabel()
        self._num_badge.setStyleSheet(_badge_style)
        meta_row.addWidget(self._num_badge)
        meta_row.addStretch()
        info_col.addLayout(meta_row)

        hero_layout.addLayout(info_col, 1)
        self._layout.addWidget(hero_card)

        # ── Primary CTA: Use as local color ──
        self._use_local_btn = QPushButton("Use as local color")
        self._use_local_btn.setFixedHeight(28)
        self._use_local_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._use_local_btn.setStyleSheet(
            f"QPushButton {{"
            f"  background: #3F4B43; color: {_TEXT};"
            f"  border: 1px solid {_ACCENT}; border-radius: 6px;"
            f"  font-size: 11px; font-weight: bold;"
            f"}}"
            f"QPushButton:hover {{ background: #4A594E; border-color: #B8D090; }}"
        )
        self._use_local_btn.clicked.connect(self._on_use_local_clicked)
        self._layout.addWidget(self._use_local_btn)

        # ── Harmonies section header ──
        harm_hdr = QHBoxLayout()
        harm_hdr.setContentsMargins(2, 2, 2, 0)
        self._harmonies_lbl = QLabel("HARMONIES  ·  0")
        self._harmonies_lbl.setStyleSheet(
            f"font-size: 10px; font-weight: bold; color: {_TEXT}; letter-spacing: 0.5px;"
        )
        harm_hdr.addWidget(self._harmonies_lbl)
        harm_hdr.addStretch()
        rule_lbl = QLabel("Bars follow 60-30-10")
        rule_lbl.setStyleSheet(f"font-size: 10px; color: {_TEXT_DIM};")
        harm_hdr.addWidget(rule_lbl)
        self._layout.addLayout(harm_hdr)

        # ── Palette list (single-column stacked cards) ──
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
        self._palettes_container.setStyleSheet("background: transparent;")
        self._palettes_list = QVBoxLayout(self._palettes_container)
        self._palettes_list.setContentsMargins(0, 0, 0, 0)
        self._palettes_list.setSpacing(8)
        self._palettes_list.addStretch(1)

        pal_scroll.setWidget(self._palettes_container)
        self._layout.addWidget(pal_scroll, 1)

        self._current_hex: Optional[str] = None

    @property
    def current_hex(self) -> Optional[str]:
        return self._current_hex

    def _on_hex_clicked(self):
        try:
            mime = QMimeData()
            mime.setText("#" + (self._current_hex or ""))
            QGuiApplication.clipboard().setMimeData(mime)
            self._hex_btn.setText(f"#{self._current_hex}  ✓")
            QTimer.singleShot(1500, self._restore_hex_label)
        except Exception:
            pass

    def _restore_hex_label(self):
        if self._current_hex:
            self._hex_btn.setText(f"#{self._current_hex}  ⧉")

    def _on_use_local_clicked(self):
        if self._current_hex:
            self.useAsLocalRequested.emit(self._current_hex)

    def _compute_proportional_items(self, pal):
        """Sort palette muted->vivid and compute 60-30-10 proportional shares."""
        items = []
        for ph, pname in pal:
            c = get_by_hex(ph)
            chroma = c.oklch[2] if c else 0.0
            items.append((chroma, ph, pname))
        items.sort(key=lambda x: x[0])

        n = len(items)
        if n == 1:
            props = [1.0]
        elif n == 2:
            props = [0.6, 0.4]
        elif n == 3:
            props = [0.6, 0.3, 0.1]
            items = items[:3]
        else:
            weights = [max(0.01, c) for c, _, _ in items]
            total = sum(weights)
            props = [w / total for w in weights]
        return list(zip(items, props))

    def show_color(self, hex_: str):
        self._current_hex = hex_.lstrip("#").upper()
        c = get_by_hex(self._current_hex)
        if c is None:
            return
        r, g, b = int(c.rgb[0] * 255), int(c.rgb[1] * 255), int(c.rgb[2] * 255)
        self._swatch.setStyleSheet(
            f"background-color: rgb({r},{g},{b}); border-radius: 8px; border: 1px solid {_BORDER};"
        )
        self._name_label.setText(c.name)
        self._hex_btn.setText(f"#{c.hex}  ⧉")
        self._cat_badge.setText(_hue_group_name(c.index))
        self._num_badge.setText(f"NO. {c.index + 1} / {len(ATLAS)}")

        # Clear old palette cards (keep trailing stretch)
        while self._palettes_list.count() > 1:
            item = self._palettes_list.takeAt(0)
            if item and item.widget():
                item.widget().deleteLater()

        palettes = get_palettes(self._current_hex)
        self._harmonies_lbl.setText(f"HARMONIES  ·  {len(palettes)}")

        if not palettes:
            empty = QLabel("No harmonies for this color")
            empty.setStyleSheet(f"color: {_TEXT_DIM}; padding: 8px; font-size: 11px;")
            self._palettes_list.insertWidget(0, empty)
            return

        for pi, pal in enumerate(palettes):
            items_props = self._compute_proportional_items(pal)

            card = QFrame()
            card.setStyleSheet(
                f"QFrame {{ background: #313B40; border: 1px solid {_BORDER}; border-radius: 8px; }}"
            )
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(10, 10, 10, 10)
            card_layout.setSpacing(8)

            bar = _ProportionalBar(items_props, bar_height=30)
            bar.colorClicked.connect(self.navigatedToColor.emit)
            card_layout.addWidget(bar)

            bottom_row = QHBoxLayout()
            bottom_row.setContentsMargins(0, 0, 0, 0)
            bottom_row.setSpacing(8)

            legend_grid = QGridLayout()
            legend_grid.setContentsMargins(0, 0, 0, 0)
            legend_grid.setHorizontalSpacing(10)
            legend_grid.setVerticalSpacing(3)
            for li, ((_, ph, pname), _) in enumerate(items_props):
                entry = QWidget()
                entry.setStyleSheet("background: transparent; border: none;")
                entry_l = QHBoxLayout(entry)
                entry_l.setContentsMargins(0, 0, 0, 0)
                entry_l.setSpacing(5)

                dot = QLabel()
                dot.setFixedSize(7, 7)
                qc = QColor("#" + ph)
                dot.setStyleSheet(
                    f"background: rgb({qc.red()},{qc.green()},{qc.blue()}); border-radius: 3px; border: none;"
                )
                entry_l.addWidget(dot)

                name_lbl = _ElideLabel(pname)
                name_lbl.setStyleSheet(f"color: {_TEXT_DIM}; font-size: 10px; border: none; background: transparent;")
                name_lbl.setToolTip(f"{pname}  •  #{ph.upper()}")
                entry_l.addWidget(name_lbl, 1)

                legend_grid.addWidget(entry, li // 2, li % 2)
            legend_grid.setColumnStretch(0, 1)
            legend_grid.setColumnStretch(1, 1)
            bottom_row.addLayout(legend_grid, 1)

            add_btn = QPushButton("＋ Add")
            add_btn.setFixedHeight(24)
            add_btn.setMinimumWidth(54)
            add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            add_btn.setToolTip("Add harmony to local palette")
            add_btn.setStyleSheet(
                f"QPushButton {{"
                f"  background: {_SURFACE2}; color: {_TEXT};"
                f"  border: 1px solid {_BORDER}; border-radius: 6px;"
                f"  font-size: 10px; font-weight: bold; padding: 0px 10px;"
                f"}}"
                f"QPushButton:hover {{ background: {_ACCENT}; color: {_BG}; border-color: {_ACCENT}; }}"
            )
            add_btn.clicked.connect(lambda checked, p=pal: self.paletteAddRequested.emit(p))
            bottom_row.addWidget(add_btn, 0, Qt.AlignmentFlag.AlignVCenter)

            card_layout.addLayout(bottom_row)
            self._palettes_list.insertWidget(pi, card)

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
        self._detail_page.useAsLocalRequested.connect(self.colorSelected.emit)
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
