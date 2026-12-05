"""Color wheel, sliders, harmony, atlas, and palette bar handlers for ColorManager."""

import math
import time
from krita import Krita
from PyQt6.QtWidgets import QWidget, QHBoxLayout, QLabel, QPushButton, QMenu, QApplication
from PyQt6.QtGui import QColor
from PyQt6.QtCore import Qt

from ..compute.color_kernel import (
    rgb_to_oklch as _rgb_to_oklch,
    oklch_to_rgb_clipped as _oklch_to_rgb_clipped,
)
from ..core.debug import debug_log
from ..core.display_color import display_rgba
from ..core.utils import delete_layout, get_managed_color_comps, q_to_managed_color
from .components.color_wheel import OklchColorState
from .components.color_widgets import ColorBtn, _qcolor_to_hex


class ColorManagerPickerMixin:
    """Mixin containing picker, L/C slider, harmony, atlas, and palette bar handlers."""

    def _set_active_ramp_chip(self, btn: ColorBtn | None):
        """Highlight the currently active ramp/swatch chip and clear any previous one."""
        prev = getattr(self, "last_selected_btn", None)
        if prev is not None and prev != btn:
            prev.clear_border()
        for row in getattr(self, "grid_btns", ()):
            for grid_btn in row:
                if grid_btn != btn:
                    grid_btn.clear_border()
        for vr_btn in getattr(self, "vrange_btns", ()):
            if vr_btn != btn:
                vr_btn.clear_border()
        for vs_btn in getattr(self, "value_scale_btns", ()):
            if vs_btn != btn:
                vs_btn.clear_border()
        for sr_btn in getattr(self, "shading_ramp_btns", ()):
            if sr_btn != btn:
                sr_btn.clear_border()
        for swatch_btn in getattr(self, "color_btns", ()):
            if swatch_btn != btn:
                swatch_btn.clear_border()
        hj = getattr(self, "hue_journey_section", None)
        if hj is not None:
            for hj_btn in getattr(hj, "swatches", ()):
                if hj_btn != btn:
                    hj_btn.clear_border()
        if btn is not None:
            btn.set_border("#DBBC7F", 3)
        self.last_selected_btn = btn

    def _set_fg(self, btn: ColorBtn):
        self._set_active_ramp_chip(btn)
        try:
            _r, _g, _b = btn.color.redF(), btn.color.greenF(), btn.color.blueF()
            managed = q_to_managed_color(self.app.canvas, btn.color)
            self.app.try_set_foreground_color(managed)
            comps = get_managed_color_comps(managed)
            self.app.last_sample_rgb = tuple(comps[:3])
            self._last_fg_rgb = (_r, _g, _b)
            self._show_status(f"✓ {_qcolor_to_hex(btn.color)}", level="success")
        except Exception:
            pass
        # Render via the debounce, never synchronously inside the click
        # handler — a sync render mid-gesture re-arms Qt's phantom click
        # routing (the feedback loop). Locked swatches skip renders anyway,
        # so this preserves the lock's loop-killing effect for the unlocked
        # case while still letting swatches update once the gesture settles.
        if not self.color_lock:
            self._force_next_color_update = True
            self._debounce_update_colors()
        # Smart auto-mix: immediately update base color from picked chip
        c = btn.color
        self._notify_auto_mix_pick(c.red(), c.green(), c.blue())

    def _notify_auto_mix_pick(self, r, g, b):
        """Push picked color to auto-mix engine as new base color.

        When value-colorize is enabled, the chip's value is overridden with
        the canvas pixel's tonal value under the cursor (grayscale-first
        workflow) — hue/sat stay from the pick.
        """
        if self.app.value_colorize_enabled:
            colorized = self._apply_value_colorize(r, g, b)
            if colorized is not None:
                r, g, b = colorized
        if hasattr(self, 'auto_mix_engine') and (self.auto_mix_engine.mode != "off" or self.app.value_colorize_enabled):
            self.auto_mix_engine.set_base_color_from_pick(r, g, b)

    def _apply_value_colorize(self, r, g, b):
        """Return (r, g, b) with the canvas pixel's tonal value applied.

        Reads the pixel under the cursor on the active document and runs it
        through value_colorize.colorize. Returns None if no pixel is readable.
        """
        try:
            from ..compute.value_colorize import colorize as _colorize
            if self.app.value_colorize_layer_below:
                from ..compute.value_colorize import read_canvas_pixel_below as _read_px
            else:
                from ..compute.value_colorize import read_canvas_pixel as _read_px
            from ..compute.auto_mix import _get_cursor_canvas_pos as _cur_pos
            doc = Krita.instance().activeDocument()
            if doc is None:
                return None
            canvas = self.app.canvas
            if canvas is None:
                return None
            pos = _cur_pos(canvas, doc=doc)
            if pos is None:
                return None
            gray_px = _read_px(doc, pos[0], pos[1])
            if gray_px is None:
                return None
            return _colorize((r, g, b), gray_px)
        except Exception:
            return None

    def _on_picker_pick_started(self):
        self._picker_fg_timer.stop()
        self._pending_picker_color = None
        self._picker_dragging = True

    def _on_swatch_btn_clicked(self, idx: int):
        """Set foreground color to the clicked swatch color."""
        from ..core.utils import q_to_managed_color
        try:
            qc = self.color_btns[idx].color
            managed = q_to_managed_color(self.app.canvas, qc)
            self.app.try_set_foreground_color(managed)
            comps = get_managed_color_comps(managed)
            self.app.last_sample_rgb = tuple(comps[:3])
            self._notify_auto_mix_pick(qc.red(), qc.green(), qc.blue())
        except Exception:
            pass

    def _on_picker_color_changed(self, L, C, H_rad, A):
        if self._picker_dragging:
            return
        self._pending_picker_color = (L, C, H_rad, A)
        self._picker_fg_timer.start()
        self._update_harmony_chips()

    def _apply_picker_fg(self):
        L, C, H_rad, A = self._pending_picker_color
        try:
            r, g, b = _oklch_to_rgb_clipped(L, C, H_rad)
            color = q_to_managed_color(self.app.canvas, QColor.fromRgbF(r, g, b))
            self.app.try_set_foreground_color(color)
            self._set_active_ramp_chip(None)
            self._last_fg_rgb = (r, g, b)
            self._notify_auto_mix_pick(r * 255, g * 255, b * 255)
            self._sync_wheel_inputs(OklchColorState(L, C, H_rad, A))
            hex_color = _qcolor_to_hex(QColor.fromRgbF(r, g, b))
            self._show_status(f"✓ {hex_color}", level="success")
        except Exception as e:
            self._show_status("Color pick failed", 3000, "error")

    def _on_picker_pick_ended(self):
        self._picker_dragging = False
        self._picker_fg_timer.stop()
        self._pending_picker_color = None
        self._update_harmony_chips()
        try:
            state = self.color_wheel.current_state()
            r, g, b = _oklch_to_rgb_clipped(state.L, state.C, state.H)
            color = q_to_managed_color(self.app.canvas, QColor.fromRgbF(r, g, b))
            self.app.try_set_foreground_color(color)
            self._last_fg_rgb = (r, g, b)
            self._notify_auto_mix_pick(r * 255, g * 255, b * 255)
            self._sync_wheel_inputs(state)
            hex_color = _qcolor_to_hex(QColor.fromRgbF(r, g, b))
            self._show_status(f"✓ {hex_color}", level="success")
        except Exception as e:
            pass

    def _on_harmony_mode_changed(self, mode):
        self.color_wheel.harmony_mode = mode
        is_ana = (mode == 'ana')
        self._harmony_angle_slider.setVisible(is_ana)
        self._harmony_angle_lbl.setVisible(is_ana)
        self._update_harmony_chips()
        self.color_wheel.update()

    def _on_harmony_angle_changed(self, value):
        self._harmony_angle_lbl.setText(f"{value}°")
        self.color_wheel.harmony_angle = value
        self._update_harmony_chips()

    def _on_harmony_chip_clicked(self, idx):
        colors = self.color_wheel.harmony_colors()
        if 0 <= idx < len(colors):
            L, C, H, r, g, b = colors[idx]
            try:
                self.color_wheel._syncing_from_code = True
                try:
                    self.color_wheel.set_color(L, C, H, self.color_wheel._state.A)
                finally:
                    self.color_wheel._syncing_from_code = False
                self._sync_wheel_inputs(self.color_wheel.current_state())
                color = q_to_managed_color(self.app.canvas, QColor.fromRgbF(r, g, b))
                self.app.try_set_foreground_color(color)
                self._last_fg_rgb = (r, g, b)
                self._notify_auto_mix_pick(r * 255, g * 255, b * 255)
                self._update_harmony_chips()
                hex_color = _qcolor_to_hex(QColor.fromRgbF(r, g, b))
                self._show_status(f"✓ {hex_color}", level="success")
            except Exception:
                pass

    def _on_atlas_color_selected(self, hex_: str):
        try:
            if self.app.canvas is None:
                self._show_status("Open a document to pick atlas colors", level="warning")
                return
            qc = QColor(hex_)
            managed = q_to_managed_color(self.app.canvas, qc)
            # Update current_color so active_local_color fallback returns it
            self.app.set_current_color(managed)
            self._set_active_ramp_chip(None)
            self._set_fg_from_qcolor(qc)
            self._show_status(f"Wada Sanzo: {hex_}", level="success")
        except Exception as e:
            self._show_status(f"Wada Sanzo failed: {str(e)[:40]}", 3000, "error")

    def _on_atlas_palette_add(self, pal):
        try:
            for ph, pname in pal:
                if len(self.app.local_colors) >= 24:
                    self._show_status("Max 24 local colors", level="warning")
                    break
                if self.app.canvas is None:
                    self._show_status("Open a document to add atlas colors", level="warning")
                    return
                qc = QColor("#" + ph)
                from ..compute.wada_sanzo import get_by_hex
                c = get_by_hex(ph)
                # Preserve the atlas identity: store the canonical sRGB
                # (raw_rgba) + OKLCH so the slot never drifts through Krita's
                # canvas color space (linear profiles would darken/saturate).
                managed = q_to_managed_color(self.app.canvas, qc)
                debug_log(
                    "[ATLAS ADD]", ph, "qc=", qc.name(),
                    "raw=", (round(qc.redF(), 4), round(qc.greenF(), 4), round(qc.blueF(), 4)),
                    "oklch=", tuple(c.oklch) if c is not None else None,
                )
                self.app.add_local_color(
                    managed,
                    oklch=tuple(c.oklch) if c is not None else None,
                    raw_rgba=(qc.redF(), qc.greenF(), qc.blueF(), 1.0),
                )
            self._rebuild_locals_row()
            self._rebuild_palette_bar(pal)
            self.app.save_local_colors()
            self._show_status(f"Added {len(pal)} colors to local palette", level="success")
        except Exception as e:
            self._show_status(f"Failed to add palette: {str(e)[:40]}", 3000, "error")

    def _rebuild_palette_bar(self, pal=None):
        """Rebuild the 60-30-10 proportional bar at the bottom of the LOCAL PALETTE panel."""
        from PyQt6.QtGui import QColor

        if pal is None:
            pal = getattr(self, '_last_palette_colors', None)
            if pal is not None:
                # Check if locals match the stored palette
                wada_hexes = {h for h, _ in pal}
                local_hexes = set()
                try:
                    from ..core.utils import managed_to_q_color
                    for slot in self.app.local_colors:
                        qc = managed_to_q_color(self.app.canvas, slot.color)
                        local_hexes.add(qc.name().lstrip('#'))
                except Exception:
                    local_hexes = set()
                if local_hexes != wada_hexes:
                    pal = None  # Fall through to manual mode
            if pal is None:
                # Compute from all local colors
                try:
                    from ..core.utils import managed_to_q_color
                    n = len(self.app.local_colors)
                    if n > 0:
                        pal = []
                        for slot in self.app.local_colors:
                            qc = managed_to_q_color(self.app.canvas, slot.color)
                            pal.append((qc.name().lstrip('#'), ""))
                except Exception:
                    pal = None
        else:
            self._last_palette_colors = pal

        # Remove old bar from locals_outer_layout
        if self._palette_bar_widget is not None:
            try:
                self.locals_outer_layout.removeWidget(self._palette_bar_widget)
                self._palette_bar_widget.deleteLater()
            except Exception:
                pass
            self._palette_bar_widget = None

        if not pal or len(pal) < 2:
            return

        # Determine source: Wada (named) or manual (computed from locals, no names)
        is_wada = any(pname for _, pname in pal)

        if is_wada:
            # Chroma sorting + chroma-ranked proportional
            items = []
            from ..compute.wada_sanzo import get_by_hex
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
                weights = [max(0.01, c) for c, _, _ in items]
                total = sum(weights)
                props = [w / total for w in weights]
        else:
            # Lightness sorting + fixed 60-30-10
            items = []
            for ph, pname in pal:
                qc = QColor("#" + ph)
                L = _rgb_to_oklch(qc.redF(), qc.greenF(), qc.blueF())[0]
                items.append((L, ph, pname))
            items.sort(key=lambda x: x[0], reverse=True)
            n = len(items)
            if n == 1:
                props = [1.0]
            elif n == 2:
                props = [0.6, 0.4]
            elif n == 3:
                props = [0.6, 0.3, 0.1]
                items = items[:3]
            else:
                # Lightness-ranked proportional
                weights = [max(0.01, L) for L, _, _ in items]
                total = sum(weights)
                props = [w / total for w in weights]

        container = QWidget()
        bar_layout = QHBoxLayout(container)
        bar_layout.setSpacing(1)
        bar_layout.setContentsMargins(0, 0, 0, 0)

        n_seg = len(items)
        max_stretch = max(1, int(max(props) * 1000))
        for si, ((_, ph, pname), prop) in enumerate(zip(items, props)):
            seg = QPushButton()
            seg.setToolTip(f"60-30-10: {pname} ({int(prop*100)}%)")
            seg.setCursor(Qt.CursorShape.PointingHandCursor)
            seg.setFlat(True)
            seg.setMinimumWidth(1)
            qc = QColor("#" + ph)
            rr, gg, bb = qc.red(), qc.green(), qc.blue()
            seg.setStyleSheet(
                f"QPushButton {{ background-color: rgb({rr},{gg},{bb}); border: none; border-radius: 0px; min-width: 1px; min-height: 1px; max-width: 16777215px; }}"
                f"QPushButton:hover {{ border: 2px solid #A7C080; border-radius: 0px; }}"
            )
            seg.clicked.connect(lambda _, h=ph: self._set_fg_from_qcolor(QColor("#" + h)))
            bar_layout.addWidget(seg, max(1, int(prop * 1000)))

        # Wrap in a container row with label
        row = QWidget()
        row.setFixedHeight(10)
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(4)
        label = QLabel("60-30-10")
        label.setStyleSheet("color: #859289; font-size: 8px; padding: 0;")
        label.setFixedWidth(40)
        row_layout.addWidget(label)
        row_layout.addWidget(container, 1)

        self._palette_bar_widget = row
        expanded = getattr(self.app.dock_widget, '_right_expanded', False)
        if expanded:
            self.locals_row_layout.insertWidget(3, row, 1)
        else:
            self.locals_outer_layout.addWidget(row)

    def reposition_palette_bar(self):
        bar = self._palette_bar_widget
        if bar is None:
            return
        try:
            bar.parent().layout().removeWidget(bar)
        except Exception:
            pass
        expanded = getattr(self.app.dock_widget, '_right_expanded', False)
        if expanded:
            self.locals_row_layout.insertWidget(3, bar, 1)
        else:
            self.locals_outer_layout.addWidget(bar)

    def _update_harmony_chips(self):
        layout = self._harmony_chips_layout
        colors = self.color_wheel.harmony_colors()
        n = len(colors)

        # Reuse existing buttons if count matches
        existing = []
        for i in range(layout.count()):
            item = layout.itemAt(i)
            if item and item.widget():
                existing.append(item.widget())

        if len(existing) == n:
            for i, (L, C, H, r, g, b) in enumerate(colors):
                btn = existing[i]
                ri, gi, bi = max(0, min(255, int(r * 255))), max(0, min(255, int(g * 255))), max(0, min(255, int(b * 255)))
                btn.setStyleSheet(
                    f"QPushButton {{ background: rgb({ri},{gi},{bi}); border: 1px solid #475258; border-radius: 0px; }}"
                    f"QPushButton:hover {{ border: 1px solid #D3C6AA; }}"
                )
            return

        # Count changed — recreate
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

        for i, (L, C, H, r, g, b) in enumerate(colors):
            btn = QPushButton()
            btn.setFixedSize(32, 18)
            ri, gi, bi = max(0, min(255, int(r * 255))), max(0, min(255, int(g * 255))), max(0, min(255, int(b * 255)))
            btn.setStyleSheet(
                f"QPushButton {{ background: rgb({ri},{gi},{bi}); border: 1px solid #475258; border-radius: 0px; }}"
                f"QPushButton:hover {{ border: 1px solid #D3C6AA; }}"
            )
            btn.clicked.connect(lambda checked, idx=i: self._on_harmony_chip_clicked(idx))
            layout.addWidget(btn)

    def _on_l_drag_started(self):
        self._l_slider_dragging = True
        self.color_wheel._skip_overlay = True
        if hasattr(self, 'auto_mix_engine'):
            self.auto_mix_engine.suppress_mixing = True

    def _on_l_drag_ended(self):
        self._l_slider_dragging = False
        self.color_wheel._skip_overlay = False
        self._apply_l_fg()
        self.color_wheel.update()
        self._update_harmony_chips()
        if hasattr(self, 'auto_mix_engine'):
            self.auto_mix_engine.suppress_mixing = False

    def _apply_l_fg_drag(self):
        try:
            ws = self.color_wheel._state
            r, g, b = _oklch_to_rgb_clipped(ws.L, ws.C, ws.H)
            if self._last_fg_rgb == (r, g, b):
                return
            color = q_to_managed_color(self.app.canvas, QColor.fromRgbF(r, g, b))
            self.app.try_set_foreground_color(color)
            self._last_fg_rgb = (r, g, b)
        except Exception as e:
            self._show_status(f"L slider: {e}", level="warning")

    def _apply_l_fg(self):
        try:
            ws = self.color_wheel._state
            r, g, b = _oklch_to_rgb_clipped(ws.L, ws.C, ws.H)
            color = q_to_managed_color(self.app.canvas, QColor.fromRgbF(r, g, b))
            self.app.try_set_foreground_color(color)
            self._last_fg_rgb = (r, g, b)
            self._notify_auto_mix_pick(r * 255, g * 255, b * 255)
        except Exception as e:
            self._show_status(f"L slider: {e}", level="warning")

    def _on_l_changed(self, L):
        ws = self.color_wheel._state
        self.color_wheel._syncing_from_code = True
        try:
            self.color_wheel.set_color(L, ws.C, ws.H, ws.A)
        finally:
            self.color_wheel._syncing_from_code = False

    def _on_c_drag_started(self):
        self._c_slider_dragging = True
        self.color_wheel._skip_overlay = True
        if hasattr(self, 'auto_mix_engine'):
            self.auto_mix_engine.suppress_mixing = True

    def _on_c_drag_ended(self):
        self._c_slider_dragging = False
        self.color_wheel._skip_overlay = False
        self._apply_c_fg()
        self.color_wheel.update()
        self._update_harmony_chips()
        if hasattr(self, 'auto_mix_engine'):
            self.auto_mix_engine.suppress_mixing = False

    def _apply_c_fg_drag(self):
        try:
            ws = self.color_wheel._state
            r, g, b = _oklch_to_rgb_clipped(ws.L, ws.C, ws.H)
            if self._last_fg_rgb == (r, g, b):
                return
            color = q_to_managed_color(self.app.canvas, QColor.fromRgbF(r, g, b))
            self.app.try_set_foreground_color(color)
            self._last_fg_rgb = (r, g, b)
        except Exception as e:
            self._show_status(f"C slider: {e}", level="warning")

    def _apply_c_fg(self):
        try:
            ws = self.color_wheel._state
            r, g, b = _oklch_to_rgb_clipped(ws.L, ws.C, ws.H)
            color = q_to_managed_color(self.app.canvas, QColor.fromRgbF(r, g, b))
            self.app.try_set_foreground_color(color)
            self._last_fg_rgb = (r, g, b)
            self._notify_auto_mix_pick(r * 255, g * 255, b * 255)
        except Exception as e:
            self._show_status(f"C slider: {e}", level="warning")

    def _on_c_changed(self, C):
        ws = self.color_wheel._state
        self.color_wheel._syncing_from_code = True
        try:
            self.color_wheel.set_color(ws.L, C, ws.H, ws.A)
        finally:
            self.color_wheel._syncing_from_code = False

    def _on_hex_edit(self):
        hex_str = self._hex_input.text().strip()
        if not hex_str.startswith('#') or len(hex_str) != 7:
            return
        try:
            qc = QColor(hex_str)
            if not qc.isValid():
                return
            r, g, b = qc.redF(), qc.greenF(), qc.blueF()
            self.color_wheel._syncing_from_code = True
            try:
                self.color_wheel.set_from_rgb(r, g, b)
            finally:
                self.color_wheel._syncing_from_code = False
            state = self.color_wheel.current_state()
            self._sync_wheel_inputs(state)
            self._pending_picker_color = (state.L, state.C, state.H, state.A)
            self._picker_fg_timer.start()
        except Exception:
            pass

    def _on_hca_edit(self):
        try:
            h_text = self._h_input.text().strip()
            c_text = self._c_input.text().strip()
            a_text = self._a_input.text().strip()
            if not h_text or not c_text or not a_text:
                return
            H_deg = float(h_text)
            C_val = float(c_text)
            A_pct = float(a_text)
            H_rad = math.radians(H_deg % 360)
            C_val = max(0.0, min(self.color_wheel._state.c_max, C_val))
            A = max(0.0, min(1.0, A_pct / 100.0))
            state = self.color_wheel.current_state()
            self.color_wheel._syncing_from_code = True
            try:
                self.color_wheel.set_color(state.L, C_val, H_rad, A)
            finally:
                self.color_wheel._syncing_from_code = False
            self._sync_wheel_inputs(self.color_wheel.current_state())
            self._pending_picker_color = (state.L, C_val, H_rad, A)
            self._picker_fg_timer.start()
        except Exception:
            pass

    def _sync_wheel_inputs(self, state):
        try:
            self._hex_input.setText(_qcolor_to_hex(QColor.fromRgbF(
                *(_oklch_to_rgb_clipped(state.L, state.C, state.H)))))
            self._h_input.setText(f"{math.degrees(state.H) % 360:.0f}")
            self._c_input.setText(f"{state.C:.3f}")
            self._a_input.setText(f"{state.A * 100:.0f}")
            self._l_slider_widget.set_color(state.L, state.C, state.H)
            self._c_slider_widget.set_color(state.L, state.C, state.H)
        except Exception:
            pass

    def _show_status(self, message: str, duration_ms: int = 2000, level: str = "info"):
        now = time.perf_counter()
        last = getattr(self, '_last_status_time', 0)
        if now - last < 0.5:
            self._last_status_time = now
            return
        self._last_status_time = now
        if hasattr(self, '_notif') and self._notif is not None:
            self._notif.show_message(message, duration_ms, level)

    def _set_bg(self, btn: ColorBtn):
        try:
            canvas = self.app.canvas
            if canvas:
                canvas.view().setBackGroundColor(q_to_managed_color(canvas, btn.color))
                self._show_status("✓ Background color set", level="success")
        except Exception:
            pass

    def _copy_hex(self, btn: ColorBtn):
        QApplication.clipboard().setText(_qcolor_to_hex(btn.color))
        self._show_status(f"✓ Copied {_qcolor_to_hex(btn.color)}", level="success")

    def _add_to_palette(self, btn: ColorBtn):
        try:
            ki = self.app.krita_instance
            res = ki.resources("palette")
            if not res:
                self._copy_hex(btn)
                return
            from krita import Palette, Swatch
            palette = Palette(ki.resource("palette", list(res.keys())[0]))
            swatch = Swatch()
            swatch.setColor(q_to_managed_color(self.app.canvas, btn.color))
            palette.addSwatch(swatch)
            self._show_status("✓ Added to palette", level="success")
        except Exception:
            self._copy_hex(btn)

    def _show_context_menu(self, btn: ColorBtn, pos):
        menu = QMenu(self)
        menu.addAction("Set as foreground", lambda: self._set_fg(btn))
        menu.addAction("Set as background", lambda: self._set_bg(btn))
        menu.addSeparator()
        menu.addAction(f"Copy {_qcolor_to_hex(btn.color)}", lambda: self._copy_hex(btn))
        menu.addAction("Add to palette", lambda: self._add_to_palette(btn))
        menu.exec(pos)
