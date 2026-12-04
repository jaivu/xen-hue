"""Local palette chip, material binding, and nudge handlers for ColorManager."""

import time
from PyQt6.QtWidgets import QPushButton, QMenu, QMessageBox, QLabel, QHBoxLayout
from PyQt6.QtGui import QColor
from PyQt6.QtCore import Qt, QTimer

try:
    from ..lib_xen import to_hsv, value_shift
except ImportError:
    def value_shift(rgb, v):
        return rgb
    def to_hsv(rgb):
        return (0.0, 0.0, 0.5)

from ..prof import P as _P
from ..core.debug import debug_log
from ..core.display_color import display_rgba
from ..core.models import (
    MaterialProfile, MATERIAL_LIBRARY, get_material_profile, get_category_materials,
)
from ..core.utils import (
    delete_layout, get_managed_color_comps, set_managed_color_comps, q_to_managed_color,
)
from .components.color_widgets import MiniChip, ColorBtn, _qcolor_to_hex

VALUE_NUDGE_STEP = 0.05
DUPLICATE_SLOT_THRESHOLD = 1.5


class ColorManagerLocalsMixin:
    """Mixin containing local palette chip management and material binding."""

    def nudge_active_local_value(self, delta):
        """K/L hook — shift the active local color's HSV value by delta.

        Also keeps the brush FG and the auto-mix base in sync so the nudged
        base is what gets painted/mixed and sync() won't clear the active
        local. Returns True if a nudge was actually applied.
        """
        try:
            idx = self.app.active_local_idx
            if idx < 0:
                return False
            mc = self.app.active_local_color
            if mc is None:
                return False
            r, g, b, a = get_managed_color_comps(mc)
            _, _, v = to_hsv((r, g, b))
            new_v = max(0.0, min(1.0, v + delta))
            nr, ng, nb = value_shift((r, g, b), new_v)
            if (nr, ng, nb) == (r, g, b):
                return False
            set_managed_color_comps(mc, [nr, ng, nb, a])
            slot = self.app.local_colors[idx]
            if slot._raw_rgba is not None:
                slot._raw_rgba = (nr, ng, nb, a)
            try:
                self.app.try_set_foreground_color(mc)
            except Exception:
                pass
            comps = get_managed_color_comps(mc)
            self.app.last_sample_rgb = tuple(comps[:3])
            eng = getattr(self, 'auto_mix_engine', None)
            if eng is not None and getattr(eng, '_base_color_rgb', None) is not None:
                eng._base_color_rgb = (
                    max(0, min(255, int(nr * 255))),
                    max(0, min(255, int(ng * 255))),
                    max(0, min(255, int(nb * 255))),
                )
            self.update_color_row(force=True)
            self._rebuild_locals_row()
            self.app.save_local_colors()
            self._debounce_save_settings()
            self._show_status(
                "Value " + ("lighter" if delta > 0 else "darker")
                + f" · {int(round(new_v * 100))}%",
                level="info",
            )
            return True
        except Exception:
            return False

    def slot_clear_all_locals(self):
        if not self.app.local_colors:
            self._show_status("○ No local colors to clear", level="warning")
            return
        reply = QMessageBox.question(self, "Clear All Locals", "Remove all local colors?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            self.app.clear_all_local_colors()
            self.app.save_local_colors()
            self._rebuild_locals_row()
            self._update_binding_status()
            self.update_color_row()
            self._recompute_clusters()
            self._show_status("✓ All local colors cleared", level="success")

    def _check_duplicate_slot(self, new_idx):
        """Check if newly added slot is perceptually identical to an existing slot."""
        from ..compute.cluster_engine import _oklch_distance, _managed_to_oklch
        if new_idx < 1:
            return False
        new_slot = self.app.local_colors[new_idx]
        if new_slot._raw_rgba is None:
            return False
        new_oklch = _managed_to_oklch(new_slot)
        for i, slot in enumerate(self.app.local_colors):
            if i == new_idx:
                continue
            if slot._raw_rgba is None:
                continue
            existing_oklch = _managed_to_oklch(slot)
            dist = _oklch_distance(*new_oklch, *existing_oklch)
            if dist < DUPLICATE_SLOT_THRESHOLD:
                return True
        return False

    def _flash_duplicate_border(self, idx):
        """Flash orange border on a chip for 2 seconds with fade."""
        chips = self._get_local_chips()
        if idx < len(chips):
            chip = chips[idx]
            chip.set_border("#E69875", 2)
            chip._border_opacity = 1.0
            def start_fade():
                try:
                    chip._border_fade_active = True
                    if not chip._anim_running:
                        chip._anim_running = True
                        chip._anim_timer.start()
                except RuntimeError:
                    pass
            def safe_clear():
                try:
                    chip._border_fade_active = False
                    chip.clear_border()
                except RuntimeError:
                    pass
            QTimer.singleShot(1500, start_fade)
            QTimer.singleShot(2000, safe_clear)

    def _get_local_chips(self):
        """Get list of all local color chip widgets."""
        chips = []
        for row_idx in range(self.locals_chips_main_layout.count()):
            row_layout = self.locals_chips_main_layout.itemAt(row_idx)
            if row_layout is not None and row_layout.layout() is not None:
                for col_idx in range(row_layout.count()):
                    item = row_layout.itemAt(col_idx)
                    if item and item.widget() and isinstance(item.widget(), ColorBtn):
                        chips.append(item.widget())
        return chips

    def _flash_bind_button(self):
        """Flash bind button with pulsing glow."""
        if self.bind_capture_btn is None:
            return
        self._cancel_bind_flash()
        self._bind_flash_count = 0
        self._bind_flash_timer = QTimer(self)
        self._bind_flash_timer.setSingleShot(False)
        self._bind_flash_timer.timeout.connect(self._tick_bind_flash)
        self._bind_flash_timer.start(300)
        self._tick_bind_flash()

    def _tick_bind_flash(self):
        self._bind_flash_count += 1
        if self._bind_flash_count > 6:
            self._cancel_bind_flash()
            return
        phase = (self._bind_flash_count % 2)
        if phase == 1:
            self.bind_capture_btn.setStyleSheet(
                "QPushButton { border: 2px solid #E67E80; border-radius: 4px; }"
            )
        else:
            self.bind_capture_btn.setStyleSheet(
                "QPushButton { border: 2px solid rgba(230,126,128,128); border-radius: 4px; }"
            )

    def _cancel_bind_flash(self):
        """Cancel bind button flash."""
        if self._bind_flash_timer is not None:
            self._bind_flash_timer.stop()
            self._bind_flash_timer = None
        if self.bind_capture_btn is not None:
            self.bind_capture_btn.setStyleSheet("")

    def slot_add_local_color(self):
        if len(self.app.local_colors) >= 24:
            self._show_status("Max 24 local colors", level="warning")
            return
        try:
            color = self.app.intent_color()
            new_idx = self.app.add_local_color(color, binding=None)
            self._rebuild_locals_row()
            self.update_color_row()
            if self._check_duplicate_slot(new_idx):
                self._flash_duplicate_border(new_idx)
            self._flash_bind_button()
            self._show_status("✓ Local color pinned", level="success")
            self._recompute_clusters()
            self._rebuild_palette_bar(None)
        except Exception as e:
            self._show_status(f"Failed to pin: {str(e)[:40]}", 3000, "error")

    def slot_remove_local_color(self, idx):
        removing_active = self.app.active_local_idx == idx
        self.app.remove_local_color(idx)
        self._rebuild_locals_row()
        if removing_active and self.app.get_active_local_binding() is not None:
            self._sync_ui_from_app()
            self._refresh_pbr_preset_indicators()
        self.update_color_row()
        self._update_binding_status()
        self._recompute_clusters()
        self._show_status("✓ Local color removed", level="success")

    def slot_select_local_color(self, idx):
        """Select local color and restore binding if attached."""
        _t_slot = time.perf_counter()
        binding_restored = self.app.set_active_local(idx)

        _t0 = time.perf_counter()
        try:
            slot = self.app.local_colors[idx]
            if slot._raw_rgba is not None:
                qc = QColor.fromRgbF(*slot._raw_rgba)
                if self.app.canvas:
                    from ..core.utils import q_to_managed_color
                    managed = q_to_managed_color(self.app.canvas, qc)
                    slot.color = managed
                    self.app.try_set_foreground_color(managed)
                comps = get_managed_color_comps(slot.color)
                self.app.last_sample_rgb = tuple(comps[:3])
                self._notify_auto_mix_pick(qc.red(), qc.green(), qc.blue())
                debug_log(
                    "[CHIP CLICK]", idx, "raw_qc=", qc.name(),
                    "managed_comps=", tuple(round(x, 4) for x in comps[:3]),
                    "oklch=", slot.oklch is not None,
                )
            elif slot.color is not None:
                self.app.try_set_foreground_color(slot.color)
                comps = get_managed_color_comps(slot.color)
                self.app.last_sample_rgb = tuple(comps[:3])
                from ..core.utils import managed_to_q_color
                qc = managed_to_q_color(self.app.canvas, slot.color)
                self._notify_auto_mix_pick(qc.red(), qc.green(), qc.blue())
        except Exception:
            pass

        _t0 = time.perf_counter()
        self._refresh_chip_borders()
        if binding_restored:
            _t0 = time.perf_counter()
            self._sync_ui_from_app()
        _t0 = time.perf_counter()
        self._refresh_pbr_preset_indicators()
        _t0 = time.perf_counter()
        # Render via the debounce (33ms), never synchronously inside the mouse
        # release handler. A sync render during the still-settling gesture is
        # what re-arms Qt's phantom click routing (the feedback loop). Canvas
        # picking goes through the same debounced path and never loops.
        self._force_next_color_update = True
        self._debounce_update_colors()
        _t0 = time.perf_counter()
        self._update_binding_status()
        if not binding_restored:
            _t0 = time.perf_counter()
            self._recompute_clusters()
        _P.a("slot_select_local_color", _t_slot)

        if binding_restored:
            self._show_status("✓ Material binding restored", level="success")

    def _capture_material_profile(self):
        return MaterialProfile(
            roughness=self.app.surface_roughness,
            metallic=self.app.metallic,
            subsurface_scattering=self.app.subsurface_scattering,
            ao_factor=self.app.ao_factor,
            hue_shift_amount=self.app.hue_shift_amount,
            hue_shift_warmth=self.app.hue_shift_warmth,
            shadow_chroma_compression=self.app.shadow_chroma_compression,
            highlight_expansion=self.app.highlight_expansion,
        )

    def slot_bind_capture(self):
        self._cancel_bind_flash()
        try:
            binding = self._capture_material_profile()
            self.app.bind_active_local(binding)
            self.app.save_local_colors()
            self._update_binding_status()
            self._show_status("✓ Material binding captured", level="success")
        except ValueError:
            self._show_status("No active local selected", level="warning")

    def slot_bind_clear(self, force=False):
        try:
            if not force:
                reply = QMessageBox.question(self, "Clear Binding", "Are you sure?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
                if reply != QMessageBox.StandardButton.Yes:
                    return
            self.app.unbind_active_local()
            self.app.save_local_colors()
            self._update_binding_status()
            self._refresh_pbr_preset_indicators()
            self._show_status("✓ Binding cleared", level="success")
        except ValueError:
            self._show_status("No active local selected", level="warning")

    def _bind_to_local(self, idx):
        try:
            binding = self._capture_material_profile()
            self.app.set_active_local(idx)
            self.app.bind_active_local(binding)
            self.app.save_local_colors()
            self._update_chip_badge(idx)
            self._update_binding_status()
            self._show_status("✓ Material binding captured", level="success")
        except Exception as e:
            self._show_status(f"Error: {str(e)}", level="error")

    def _clear_binding_from_local(self, idx):
        try:
            reply = QMessageBox.question(self, "Clear Binding", "Are you sure?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if reply == QMessageBox.StandardButton.Yes:
                self.app.set_active_local(idx)
                self.app.unbind_active_local()
                self.app.save_local_colors()
                self._update_chip_badge(idx)
                self._update_binding_status()
                self._show_status("✓ Binding cleared", level="success")
        except Exception:
            pass

    def _sync_ui_from_app(self):
        sliders_to_sync = [
            self.roughness_slider, self.metallic_slider, self.sss_slider,
            self.ao_slider, self.hueshift_amt_slider, self.hueshift_warm_slider,
        ]
        values = [
            self.app.surface_roughness, self.app.metallic, self.app.subsurface_scattering,
            self.app.ao_factor, self.app.hue_shift_amount, self.app.hue_shift_warmth,
        ]
        for slider, val in zip(sliders_to_sync, values):
            slider.blockSignals(True)
            slider.setValue(int(val * 100))
            slider.blockSignals(False)
        self._recompute_clusters()

    def _update_binding_status(self):
        """Update binding status indicator."""
        binding = self.app.get_active_local_binding()

        if binding is not None:
            self.bind_capture_btn.setChecked(True)
            self.bind_status_lbl.setText("● Bound")
            self.bind_status_lbl.setToolTip("Material binding active\nClick local to restore settings")
            self.bind_status_lbl.setStyleSheet("""
                QLabel {
                    font-size: 10px;
                    font-weight: bold;
                    color: #D699B6;
                    padding: 2px 6px;
                    background: #3D484D;
                    border-radius: 3px;
                    border: 1px solid #D699B6;
                }
            """)
        else:
            self.bind_capture_btn.setChecked(False)
            self.bind_status_lbl.setText("○ Global")
            self.bind_status_lbl.setToolTip("Using global material settings")
            self.bind_status_lbl.setStyleSheet("""
                QLabel {
                    font-size: 10px;
                    font-weight: bold;
                    color: #9DA9A0;
                    padding: 2px 6px;
                    background: #343F44;
                    border-radius: 3px;
                    border: 1px solid #475258;
                }
            """)

        self._refresh_pbr_preset_indicators()

    def _refresh_pbr_preset_indicators(self):
        """Sync material cycler with active binding state."""
        binding = self.app.get_active_local_binding()
        if binding is None:
            return
        best_cat = self.app.active_category
        best_idx = self.app.active_material_index
        best_dist = float("inf")
        for cat, materials in MATERIAL_LIBRARY.items():
            for i, (key, name, profile) in enumerate(materials):
                dist = (
                    (binding.roughness - profile.roughness) ** 2 +
                    (binding.metallic - profile.metallic) ** 2 +
                    (binding.subsurface_scattering - profile.subsurface_scattering) ** 2 +
                    (binding.ao_factor - profile.ao_factor) ** 2 +
                    (binding.hue_shift_amount - profile.hue_shift_amount) ** 2 +
                    (binding.hue_shift_warmth - profile.hue_shift_warmth) ** 2
                )
                if dist < best_dist:
                    best_dist = dist
                    best_cat = cat
                    best_idx = i
        if best_dist < 0.5:
            self.app.active_category = best_cat
            self.app.active_material_index = best_idx
            self.category_btn.set_category(best_cat)
            materials = get_category_materials(best_cat)
            self.material_cycler.set_category(best_cat, materials, best_idx)
        # Always sync v2 state
        self.material_cycler.set_dirty(self.app.material_is_dirty)
        self.material_cycler.set_favorites(self.app.favorite_materials)
        self.material_cycler.set_recent_keys(self.app.recent_materials[:10])

    def _refresh_chip_borders(self):
        _t0 = time.perf_counter()
        active_idx = self.app.active_local_idx
        if active_idx == self._prev_active_local_idx:
            _P.a("_refresh_chip_borders", _t0)
            return
        self._prev_active_local_idx = active_idx
        chip_index = 0
        _n_updated = 0
        for row_idx in range(self.locals_chips_main_layout.count()):
            row_layout = self.locals_chips_main_layout.itemAt(row_idx)
            if row_layout is not None and row_layout.layout() is not None:
                for col_idx in range(row_layout.count()):
                    item = row_layout.itemAt(col_idx)
                    if item and item.widget() and isinstance(item.widget(), ColorBtn):
                        chip = item.widget()
                        if chip_index == active_idx:
                            chip.set_border("#D699B6", 2)
                        else:
                            chip.clear_border()
                        chip_index += 1
                        _n_updated += 1
        _P.a("_refresh_chip_borders", _t0)

    def _update_chip_badge(self, idx):
        """Update the material binding badge on a single chip without rebuild."""
        chips = self._get_local_chips()
        if idx < 0 or idx >= len(chips):
            return
        chip = chips[idx]
        slot = self.app.local_colors[idx]
        existing_badge = None
        for child in chip.findChildren(QLabel):
            if child.text() == "M":
                existing_badge = child
                break
        if slot.has_binding():
            if existing_badge is None:
                badge = QLabel("M", chip)
                badge.setStyleSheet("QLabel { color: #E67E80; font-size: 7px; font-weight: bold; background: #4A444E; border-radius: 2px; padding: 1px 2px; }")
                badge.move(11, 11)
                badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        else:
            if existing_badge is not None:
                existing_badge.deleteLater()

    def _rebuild_locals_row(self):
        """Rebuild local color chip buttons with wrapping."""
        _t_rlr = time.perf_counter()
        self._prev_active_local_idx = -2  # Force border refresh after rebuild
        _n_deleted = 0
        while self.locals_chips_main_layout.count():
            item = self.locals_chips_main_layout.takeAt(0)
            if item:
                sub_layout = item.layout()
                if sub_layout is not None:
                    while sub_layout.count():
                        child = sub_layout.takeAt(0)
                        if child and child.widget():
                            child.widget().deleteLater()
                            _n_deleted += 1
                            _P.w_destroy()
                            _P.w_deletelater()
                    sub_layout.deleteLater()
                elif item.widget():
                    item.widget().deleteLater()

        _t_destroy = time.perf_counter()

        active_idx = self.app.active_local_idx
        CHIPS_PER_ROW = 8
        current_row_layout = None
        _n_created = 0
        managed_colors = [s.color for s in self.app.local_colors]

        for i, slot in enumerate(self.app.local_colors):
            if i % CHIPS_PER_ROW == 0:
                current_row_layout = QHBoxLayout()
                current_row_layout.setSpacing(0)
                current_row_layout.setContentsMargins(0, 0, 0, 0)
                self.locals_chips_main_layout.addLayout(current_row_layout)

            try:
                if slot._raw_rgba is not None:
                    qc = QColor.fromRgbF(*slot._raw_rgba)
                elif slot.color is not None and self.app.canvas:
                    qc = managed_to_q_color(self.app.canvas, slot.color)
                else:
                    qc = QColor.fromRgbF(0.5, 0.5, 0.5)
            except Exception:
                if slot._raw_rgba is not None:
                    qc = QColor.fromRgbF(*slot._raw_rgba)
                else:
                    qc = QColor.fromRgbF(0.5, 0.5, 0.5)
            debug_log(
                "[CHIP]", i, "raw=", slot._raw_rgba is not None,
                "display=", qc.name(), "oklch=", slot.oklch is not None,
            )

            chip = ColorBtn(qc, "", self)
            chip.setFixedSize(22, 22)
            _P.w_create()

            if slot.has_binding():
                chip.setToolTip(f"<b>Color {i+1}</b> 🔗<br><span style='color: #D699B6'>Material bound</span>")
            else:
                chip.setToolTip(f"<b>Color {i+1}</b><br><span style='color: #9DA9A0'>Global material</span>")

            if i == active_idx:
                chip.set_border("#D699B6", 2)
            else:
                chip.clear_border()

            chip.clicked.connect(lambda checked=False, idx=i: self.slot_select_local_color(idx))
            chip.right_clicked.connect(lambda pos, idx=i: self._show_local_context_menu(pos, idx))

            current_row_layout.addWidget(chip)
            _n_created += 1
            _P.w_add()

            if slot.has_binding():
                badge = QLabel("M", chip)
                _P.w_create()
                badge.setStyleSheet("QLabel { color: #E67E80; font-size: 7px; font-weight: bold; background: #4A444E; border-radius: 2px; padding: 1px 2px; }")
                badge.move(11, 11)
                badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

            # Cluster dot indicator
            if hasattr(self, '_clusters') and self._clusters:
                for ci, cluster in enumerate(self._clusters):
                    if i < len(managed_colors) and managed_colors[i] in cluster.colors:
                        try:
                            idx_in_cluster = cluster.colors.index(managed_colors[i])
                        except ValueError:
                            idx_in_cluster = -1
                        if idx_in_cluster >= 0:
                            dot_colors = ["#DBBC7F", "#7FBBB3", "#E67E80", "#859289"]
                            chip._cluster_dot_color = dot_colors[ci % len(dot_colors)]
                        break

        _P.a("_rebuild_locals_row", _t_rlr)
        self._rebuild_palette_bar(None)
        self._refresh_chip_borders()

    def _show_local_context_menu(self, pos, idx):
        """Show context menu for local color chip."""
        from PyQt6.QtWidgets import QMenu

        menu = QMenu(self)

        select_action = menu.addAction("Select")
        menu.addSeparator()

        slot = self.app.local_colors[idx]
        bind_action = None
        clear_binding_action = None
        if slot.has_binding():
            clear_binding_action = menu.addAction("🔄 Clear Binding")
        else:
            bind_action = menu.addAction("📌 Bind Current Material")

        menu.addSeparator()
        remove_action = menu.addAction("🗑️ Remove")

        action = menu.exec(pos)

        if action == select_action:
            self.slot_select_local_color(idx)
        elif bind_action is not None and action == bind_action:
            self._bind_to_local(idx)
        elif clear_binding_action is not None and action == clear_binding_action:
            self._clear_binding_from_local(idx)
        elif action == remove_action:
            self.slot_remove_local_color(idx)
