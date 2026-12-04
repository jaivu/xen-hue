"""Lighting, material, and preset slot handlers for ColorManager."""

from PyQt6.QtGui import QColor
from PyQt6.QtCore import QTimer

from ..compute.color_kernel import (
    kelvin_to_rgb, rgb_to_oklch as _rgb_to_oklch, atmosphere_transmittance,
)
from ..compute.lighting_presets import LIGHT_PRESETS
from ..core.debug import debug_log
from ..core.display_color import display_rgba
from ..core.models import (
    MATERIAL_LIBRARY, MATERIAL_FLAT, get_material_profile, get_category_materials,
)
from ..core.utils import get_managed_color_comps, q_to_managed_color

RAMP_RIM_STRENGTH = 0.6


class ColorManagerLightingMixin:
    """Mixin containing lighting, material, hue-shift, and reset handlers."""

    def slot_set_key_light(self):
        try:
            new_color = self.app.try_update_main_light()
            self.main_light_color_btn.color = display_rgba(new_color, self.app.canvas)
            self._sync_light_preset_selection()
            self._debounce_save_settings()
            self.update_color_row(force=True)
            self._show_status("✓ Key light updated", level="success")
        except Exception:
            pass

    def slot_set_ambient_light(self):
        try:
            new_color = self.app.try_update_ambient_light()
            self.ambient_light_color_btn.color = display_rgba(new_color, self.app.canvas)
            self._sync_light_preset_selection()
            self._debounce_save_settings()
            self.update_color_row(force=True)
            self._show_status("✓ Ambient light updated", level="success")
        except Exception:
            pass

    def slot_lock_color(self):
        self.color_lock = not self.color_lock
        self.color_lock_btn.blockSignals(True)
        self.color_lock_btn.setChecked(self.color_lock)
        self.color_lock_btn.blockSignals(False)
        status = "locked" if self.color_lock else "unlocked"
        self._show_status(f"Swatches {status}", level="info")

    def _on_lock_toggled(self, checked):
        self.color_lock = checked
        status = "locked" if self.color_lock else "unlocked"
        self._show_status(f"Swatches {status}", level="info")

    def _optional_tools_toggled(self, expanded):
        if expanded:
            self._force_next_color_update = True
            self._debounce_update_colors()

    def _set_value_range_mode(self, mode):
        self.app.value_range_mode = mode
        self._vr_off_btn.setChecked(mode != "auto")
        self._vr_auto_btn.setChecked(mode == "auto")
        self._force_next_color_update = True
        self._debounce_update_colors()
        self._debounce_save_settings()

    def slot_key_intensity_changed(self, value):
        self.app.main_light.intensity = value / 100.0
        self._sync_light_preset_selection()
        # ⚡ DEBOUNCE: Queue update instead of blocking
        self._force_next_color_update = True
        self._debounce_update_colors()
        self._debounce_save_settings()

    def slot_amb_intensity_changed(self, value):
        self.app.ambient_light.intensity = value / 100.0
        self._sync_light_preset_selection()
        # ⚡ DEBOUNCE: Queue update instead of blocking
        self._force_next_color_update = True
        self._debounce_update_colors()
        self._debounce_save_settings()

    def slot_bounce_intensity_changed(self, value):
        self.app.bounce_intensity = value / 100.0
        self._force_next_color_update = True
        self._debounce_update_colors()
        self._debounce_save_settings()

    def slot_rim_boost_toggled(self, checked):
        self.app.rim_boost = RAMP_RIM_STRENGTH if checked else 0.0
        self._force_next_color_update = True
        self._debounce_update_colors()
        self._refresh_shading_ramp(force=True)

    def _sync_rim_controls(self):
        button = getattr(self, "_ramp_rim_btn", None)
        if button is None:
            return
        rgb = display_rgba(self.app.ground_color, self.app.canvas)[:3]
        active = self.app.bounce_intensity > 0.0 and any(c > 0.0 for c in rgb)
        button.setEnabled(active)
        button.setToolTip(
            "Boost Rim radiance by 60% in the Rim chip, R10–R12 and LDT cube"
            if active else "Rim is off: Ctrl+click the Lighting Rim chip to capture a nonblack color, then raise Rim intensity")
        self.color_btns[3].set_note("Key + ambient + rim at the lit edge; RIM+ boosts the same source. Black or 0% contributes no rim light.")

    def slot_set_ground_light(self):
        try:
            new_color = self.app.try_update_ground_light()
            self.ground_color_btn.color = display_rgba(new_color, self.app.canvas)
            self._force_next_color_update = True
            self._debounce_update_colors()
            self._refresh_shading_ramp(force=True)
            self._show_status("✓ Rim light color updated", level="success")
        except Exception:
            pass

    def _apply_key_rgb(self, r, g, b):
        try:
            self.app.main_light.color = q_to_managed_color(
                self.app.canvas, QColor.fromRgbF(r, g, b))
            self.main_light_color_btn.color = [r, g, b, 1.0]
            self._sync_light_preset_selection()
            self._force_next_color_update = True
            self._debounce_update_colors()
            self._debounce_save_settings()
        except Exception:
            pass

    def _update_temp_qualifier(self):
        """Label on the Temp slider describing the current blackbody feel."""
        try:
            k = self.light_temp_slider.value()
            if k < 3000:
                txt, col = "Warm", "#DBBC7F"
            elif k < 4500:
                txt, col = "Neutral-Warm", "#9DA9A0"
            elif k < 6000:
                txt, col = "Neutral", "#A7C080"
            elif k < 7500:
                txt, col = "Neutral-Cool", "#9DA9A0"
            else:
                txt, col = "Cool", "#7FBBB3"
            self._temp_qualifier_label.setText(txt)
            self._temp_qualifier_label.setStyleSheet(
                f"font-size: 9px; color: {col}; background: transparent;")
        except Exception:
            pass

    def slot_light_temp_changed(self, value):
        self.app.light_temp_k = value
        r, g, b = kelvin_to_rgb(self.app.light_temp_k, self.app.light_tint)
        self._apply_key_rgb(r, g, b)
        self._update_temp_qualifier()

    def slot_light_tint_changed(self, value):
        self.app.light_tint = value / 100.0
        r, g, b = kelvin_to_rgb(self.app.light_temp_k, self.app.light_tint)
        self._apply_key_rgb(r, g, b)

    def slot_exposure_changed(self, value):
        self.app.exposure_ev = value
        self._force_next_color_update = True
        self._debounce_update_colors()
        self._debounce_save_settings()

    def slot_atmospheric_changed(self, value):
        self.app.atmospheric_depth = value / 100.0
        self._force_next_color_update = True
        self._debounce_update_colors()
        self._debounce_save_settings()
        self._update_depth_falloff_bar()

    def slot_ior_changed(self, value):
        self.app.ior = value
        self._force_next_color_update = True
        self._debounce_update_colors()
        self._debounce_save_settings()

    def slot_tonemap_changed(self, mode):
        self.app.tonemap_mode = mode
        for key, b in self._tonemap_btns.items():
            b.setChecked(key == mode)
        self._force_next_color_update = True
        self._debounce_update_colors()
        self._debounce_save_settings()

    def _on_category_changed(self, category: str):
        self.app.active_category = category
        materials = get_category_materials(category)
        # Restore last-used material for this category if available
        last_key = self.app.get_last_material(category)
        target_idx = 0
        if last_key:
            for i, (k, n) in enumerate(materials):
                if k == last_key:
                    target_idx = i
                    break
        self.app.active_material_index = target_idx
        self.material_cycler.set_category(category, materials, target_idx)
        if materials:
            self._apply_material_preset(materials[target_idx][0])
        self.app.save_settings()

    def _on_material_changed(self, material_key: str):
        # Check if the material belongs to the current category
        if self.material_cycler.select_by_key(material_key):
            self.app.active_material_index = self.material_cycler._index
        else:
            # Material is from a different category — find and switch
            for cat, mats in MATERIAL_LIBRARY.items():
                for i, (k, name, _p) in enumerate(mats):
                    if k == material_key:
                        self.app.active_category = cat
                        self.app.active_material_index = i
                        self.material_cycler.set_category(cat, mats, i)
                        self.category_btn.set_category(cat)
                        break
                else:
                    continue
                break
        self._apply_material_preset(material_key)
        self.app.push_recent(material_key)
        self.material_cycler.set_recent_keys(self.app.recent_materials[:10])
        self.app.save_settings()

    def _apply_material_preset(self, key: str):
        self.app.apply_material_preset(key)
        sliders_vals = [
            (self.roughness_slider, self.app.surface_roughness),
            (self.metallic_slider, self.app.metallic),
            (self.sss_slider, self.app.subsurface_scattering),
            (self.ao_slider, self.app.ao_factor),
            (self.hueshift_amt_slider, self.app.hue_shift_amount),
            (self.hueshift_warm_slider, self.app.hue_shift_warmth),
        ]
        for slider, val in sliders_vals:
            slider.blockSignals(True)
            slider.setValue(int(val * 100))
            slider.blockSignals(False)
        # Sync dirty/favorites state to cycler
        self.material_cycler.set_dirty(self.app.material_is_dirty)
        self.material_cycler.set_favorites(self.app.favorite_materials)
        self.update_color_row()
        cat = self.app.active_category
        idx = self.app.active_material_index
        materials = MATERIAL_LIBRARY.get(cat, [])
        name = materials[idx][1] if 0 <= idx < len(materials) else key
        self._show_status(f"✓ {name} applied", level="success")
        self._recompute_clusters()

    def _on_material_blended(self, key: str, blend_amount: float):
        """Blend current material profile toward adjacent material."""
        from ..core.models import blend_materials
        cur_profile = get_material_profile(key)
        # Find adjacent material
        materials = get_category_materials(self.app.active_category)
        cur_idx = self.app.active_material_index
        direction = 1 if blend_amount > 0 else -1
        nxt_idx = (cur_idx + direction) % len(materials) if materials else 0
        nxt_key = materials[nxt_idx][0]
        nxt_profile = get_material_profile(nxt_key)
        t = abs(blend_amount)
        blended = blend_materials(cur_profile, nxt_profile, t)
        # Apply blended values directly to state and sliders
        self.app.surface_roughness = blended.roughness
        self.app.metallic = blended.metallic
        self.app.subsurface_scattering = blended.subsurface_scattering
        self.app.ao_factor = blended.ao_factor
        self.app.hue_shift_amount = blended.hue_shift_amount
        self.app.hue_shift_warmth = blended.hue_shift_warmth
        self.app.mark_dirty()
        sliders_vals = [
            (self.roughness_slider, blended.roughness),
            (self.metallic_slider, blended.metallic),
            (self.sss_slider, blended.subsurface_scattering),
            (self.ao_slider, blended.ao_factor),
            (self.hueshift_amt_slider, blended.hue_shift_amount),
            (self.hueshift_warm_slider, blended.hue_shift_warmth),
        ]
        for slider, val in sliders_vals:
            slider.blockSignals(True)
            slider.setValue(int(val * 100))
            slider.blockSignals(False)
        self.material_cycler.set_dirty(True)
        self.update_color_row()
        self._recompute_clusters()

    def slot_roughness_changed(self, value):
        self.app.surface_roughness = value / 100.0
        self.app.mark_dirty()
        self.material_cycler.set_dirty(True)
        self._debounce_update_colors()
        self._debounce_save_settings()

    def slot_metallic_changed(self, value):
        self.app.metallic = value / 100.0
        self.app.mark_dirty()
        self.material_cycler.set_dirty(True)
        self._debounce_update_colors()
        self._debounce_save_settings()

    def slot_sss_changed(self, value):
        self.app.subsurface_scattering = value / 100.0
        self.app.mark_dirty()
        self.material_cycler.set_dirty(True)
        self._debounce_update_colors()
        self._debounce_save_settings()

    def slot_ao_changed(self, value):
        self.app.ao_factor = value / 100.0
        self.app.mark_dirty()
        self.material_cycler.set_dirty(True)
        self._debounce_update_colors()
        self._debounce_save_settings()
        # Explicit lighting edits refresh the painting previews even when locked.
        # The ramp and the LDT cube follow through update_color_row() on the 33 ms
        # coalescer; refreshing them here rebuilt the ramp and re-rendered the cube
        # preview (~7 ms, ~25 ms with Equal L) once per mouse move.
        self._force_next_color_update = True

    def _slot_kl_ao_toggled(self, checked):
        self.app.kl_mode = "ao" if checked else "local"
        self.app.mark_dirty()
        self._debounce_save_settings()
        # Start/stop the foreground-color monitor that lets K/L→AO undo Krita's
        # native brush-darken. Only meaningful while the binding is on.
        try:
            xh = getattr(self.app, "docker", None)
            if xh is not None and getattr(xh, "_kl_set_fg_monitor", None) is not None:
                xh._kl_set_fg_monitor(checked)
        except Exception:
            pass

    def nudge_ao(self, step):
        """Adjust AO by `step` slider units (e.g. ±10) — K/L binding target.

        Moves the AO slider and re-renders the lighting previews,
        bypassing color_lock (consistent with slot_ao_changed).
        """
        try:
            cur = int(self.app.ao_factor * 100)
            new = max(0, min(100, cur + step))
            if new == cur:
                return
            if self.ao_slider is not None:
                self.ao_slider.blockSignals(True)
                self.ao_slider.setValue(new)
                self.ao_slider.blockSignals(False)
            self.slot_ao_changed(new)
        except Exception:
            pass

    def slot_hueshift_amt_changed(self, value):
        self.app.hue_shift_amount = value / 100.0
        self.app.mark_dirty()
        self.material_cycler.set_dirty(True)
        self._debounce_update_colors()
        self._debounce_save_settings()
        # Same coalesced path as AO: the ramp refresh lives in update_color_row().
        self._force_next_color_update = True

    def slot_hueshift_warm_changed(self, value):
        self.app.hue_shift_warmth = value / 100.0
        self.app.mark_dirty()
        self.material_cycler.set_dirty(True)
        self._debounce_update_colors()
        self._debounce_save_settings()
        self._force_next_color_update = True

    def _set_grid_mode(self, mode):
        """Set the hue shift grid mode: 0=auto, 1=☀️, 2=●, 3=🌙"""
        self.app.hue_shift_grid_mode = mode
        self._debounce_save_settings()
        self._refresh_shading_ramp(force=True)
        # Update button checked states
        self._refresh_grid_mode_buttons()

    def _refresh_grid_mode_buttons(self):
        """Refresh the checked state of grid mode buttons based on current mode."""
        mode = self.app.hue_shift_grid_mode
        for value, btn in zip(getattr(self, '_grid_mode_values', []),
                              getattr(self, '_grid_mode_btns', [])):
            btn.blockSignals(True)
            btn.setChecked(value == mode)
            btn.blockSignals(False)

    def slot_reset_defaults(self):
        self.app.bounce_intensity = 0.0
        self.bounce_intensity_slider.setValue(0)
        self.app.atmospheric_depth = 0.0
        self.atmospheric_slider.setValue(0)
        self.app.exposure_ev = 2.32
        self.exposure_slider.setValue(2.32)
        self.app.ior = 1.5
        self.ior_slider.setValue(1.5)
        self.app.tonemap_mode = "reinhard"
        self.slot_tonemap_changed("reinhard")
        self.app.light_temp_k = 5500.0
        self.app.light_tint = 0.0
        self.light_temp_slider.setValue(5500.0)
        self.light_tint_slider.setValue(0)
        self._update_temp_qualifier()
        self.app.ground_color = q_to_managed_color(
            self.app.canvas, QColor.fromRgb(0, 0, 0))
        self.ground_color_btn.color = [0.0, 0.0, 0.0, 1.0]
        self._ramp_rim_btn.setChecked(False)
        self.apply_preset(kelvin_to_rgb(5500.0), 0.70, (0.723, 0.864, 1.0), 0.20)
        self.app.active_category = "metals"
        self.app.active_material_index = 0
        self.category_btn.set_category("metals")
        cat_materials = get_category_materials("metals")
        self.material_cycler.set_category("metals", cat_materials, 0)
        self._apply_material_preset("gold")
        self.material_cycler.set_dirty(False)
        self._show_status("✓ Reset to defaults", level="success")
        self._recompute_clusters()

    def slot_reset_material_defaults(self):
        # Reset material properties to defaults
        self.app.surface_roughness = 0.5
        self.roughness_slider.setValue(50)
        self.app.metallic = 0.0
        self.metallic_slider.setValue(0)
        self.app.subsurface_scattering = 0.0
        self.sss_slider.setValue(0)
        self.app.ao_factor = 0.40
        self.ao_slider.setValue(40)
        self.app.ior = 1.5
        self.ior_slider.setValue(1.5)
        self.app.hue_shift_amount = 0.35
        self.app.hue_shift_warmth = -0.2
        self.app.shadow_chroma_compression = 1.0
        self.app.highlight_expansion = 1.0
        # Reset KL mode
        self.app.kl_mode = "local"
        self._kl_ao_btn.setChecked(False)
        # Reset material cycler
        self.app.active_category = "metals"
        self.app.active_material_index = 0
        self.category_btn.set_category("metals")
        cat_materials = get_category_materials("metals")
        self.material_cycler.set_category("metals", cat_materials, 0)
        self.material_cycler.set_dirty(False)
        self._show_status("✓ Material properties reset", level="success")
        self._recompute_clusters()

    def slot_reset_hueshift_defaults(self):
        # Reset hue shift properties to defaults
        self.app.hue_shift_amount = 0.35
        self.hueshift_amt_slider.setValue(35)
        self.app.hue_shift_warmth = -0.2
        self.hueshift_warm_slider.setValue(-20)
        self._show_status("✓ Hue shift reset", level="success")
        self._recompute_clusters()

    def slot_reset_locals_defaults(self):
        # Same sequence as slot_clear_all_locals, without the confirmation:
        # clear slots + profiles, persist, then rebuild chips and swatches.
        self.app.clear_all_local_colors()
        self.app.color_to_match = None
        self.app.save_local_colors()
        self._rebuild_locals_row()
        self._update_binding_status()
        self.update_color_row()
        self._recompute_clusters()
        self._show_status("✓ Local palette cleared", level="success")

    def slot_reset_swatches_defaults(self):
        self._set_value_range_mode("off")
        self.value_tools_section.set_expanded(False)
        self._ramp_rim_btn.setChecked(False)
        self._show_status("✓ Swatches reset", level="success")
        self._recompute_clusters()

    def slot_reset_grid_defaults(self):
        # Reset hue shift grid to defaults
        self.app.hue_shift_grid_mode = 0  # auto
        self.app.hue_shift_amount = 0.35
        self.app.hue_shift_warmth = -0.2
        # Update grid mode buttons
        self._refresh_grid_mode_buttons()
        self._show_status("✓ Hue shift grid reset", level="success")
        self._recompute_clusters()

    def slot_reset_wheel_defaults(self):
        # Reset color wheel to defaults
        self._on_harmony_mode_changed('comp')
        self._harmony_angle_slider.setValue(30)
        self._harmony_angle_lbl.setText("30°")
        self._show_status("✓ Color wheel reset", level="success")

    def slot_reset_atlas_defaults(self):
        # Reset color atlas
        self._color_atlas.reset()
        self._show_status("✓ Color atlas reset", level="success")

    def current_lighting(self):
        """Lighting snapshot for the LDT cube: live app lighting + the ramp's RIM / P3 / Equal L / SSS
        buttons, so the cube renders exactly what the Shading Ramp renders."""
        from ..compute.ldt_physical import lighting_from_app
        p3_btn = getattr(self, "_ramp_p3_btn", None)
        equal_l_btn = getattr(self, "_ramp_equal_l_btn", None)
        sss_btn = getattr(self, "_ramp_sss_btn", None)
        return lighting_from_app(
            self.app,
            rim=self.app.rim_boost,
            to_p3=bool(p3_btn is not None and p3_btn.isChecked()),
            equal_lightness_steps=bool(equal_l_btn is not None and equal_l_btn.isChecked()),
            subsurface_warmth=bool(sss_btn is not None and sss_btn.isChecked()),
        )

    def _refresh_shading_ramp(self, force=False):
        """Rebuild the shading ramp swatches from the current light + material.

        Honors color_lock: a non-forced refresh is skipped while swatches are
        locked (same loop-killing behavior as the 4-color mix), so the ramp does
        not feed back while the foreground color is changing. Forced refreshes
        (lighting changes, explicit P3/RIM toggles) always run.
        """
        self._sync_rim_controls()
        if not getattr(self, "_has_shading_ramp", False):
            return
        if not force and getattr(self, "color_lock", False):
            return
        try:
            from ..compute.shading_ramp import build_render_ramp

            def _srgb(mc):
                r, g, b, _ = display_rgba(mc, self.app.canvas)
                return (r, g, b)

            to_p3 = self._ramp_p3_btn.isChecked()
            equal_l = self._ramp_equal_l_btn.isChecked()
            sss_warmth = self._ramp_sss_btn.isChecked()
            rim = self.app.rim_boost
            try:
                anchor = tuple(self.app.active_local_srgb[:3])
            except Exception:
                anchor = (0.5, 0.5, 0.5)
            ramp = build_render_ramp(
                anchor,
                key_rgb=_srgb(self.app.main_light.color),
                key_i=self.app.main_light.intensity,
                amb_rgb=_srgb(self.app.ambient_light.color),
                amb_i=self.app.ambient_light.intensity,
                ground_rgb=_srgb(self.app.ground_color),
                bounce_intensity=self.app.bounce_intensity,
                exposure_ev=self.app.exposure_ev,
                ior=self.app.ior,
                tonemap_mode=self.app.tonemap_mode,
                roughness=self.app.surface_roughness,
                metallic=self.app.metallic,
                subsurface=self.app.subsurface_scattering,
                ao_factor=self.app.ao_factor,
                atmospheric_depth=self.app.atmospheric_depth,
                rim_strength=rim,
                steps=self._shading_ramp_steps,
                to_p3=to_p3,
                temp_k=self.app.light_temp_k,
                hue_shift_amount=self.app.hue_shift_amount,
                hue_shift_grid_mode=self.app.hue_shift_grid_mode,
                equal_lightness_steps=equal_l,
                subsurface_warmth=sss_warmth,
            )
            for i, (r, g, b) in enumerate(ramp):
                if i < len(self.shading_ramp_btns):
                    self.shading_ramp_btns[i].color = [r, g, b, 1.0]
            self._emit_lighting_changed()
            self._update_depth_falloff_bar()
        except Exception as _e:
            debug_log("shading_ramp", "refresh failed:", repr(_e))

    def _emit_lighting_changed(self):
        """Emit current lighting state for connected widgets (LDT Cube, etc.)."""
        try:
            state = {
                'temp_k': self.app.light_temp_k,
                'tint': self.app.light_tint,
                'exposure_ev': self.app.exposure_ev,
                'ambient_intensity': self.app.ambient_light.intensity,
                'key_intensity': self.app.main_light.intensity,
                'bounce_intensity': self.app.bounce_intensity,
                'depth': self.app.atmospheric_depth,
                'ambient_color': self._managed_to_qcolor(self.app.ambient_light.color),
                'bounce_color': self._managed_to_qcolor(self.app.ground_color),
                'key_color': self._managed_to_qcolor(self.app.main_light.color),
            }
            self.lightingChanged.emit(state)
        except Exception:
            pass

    def _update_depth_falloff_bar(self):
        depth = self.app.atmospheric_depth
        self.depth_falloff_container.setVisible(depth > 0.0)
        transmission = atmosphere_transmittance(depth)
        self.depth_falloff_label.setStyleSheet("font-size: 8px; color: #9DA9A0;")
        self.depth_falloff_label.setText(f"Haze: {transmission:.0%} transmitted / {1-transmission:.0%} airlight")
        alpha = round(180 * (1.0 - transmission))
        self.depth_falloff_bar.setStyleSheet(f"background: rgba(127,187,179,{alpha});")

    def apply_preset(self, key_rgb, key_i, amb_rgb, amb_i):
        self.app.main_light.color = q_to_managed_color(self.app.canvas, QColor.fromRgbF(*key_rgb))
        self.app.ambient_light.color = q_to_managed_color(self.app.canvas, QColor.fromRgbF(*amb_rgb))
        self.app.main_light.intensity = key_i
        self.app.ambient_light.intensity = amb_i
        self.main_light_color_btn.color = [*key_rgb, 1.0]
        self.ambient_light_color_btn.color = [*amb_rgb, 1.0]
        self.key_intensity_slider.blockSignals(True)
        self.amb_intensity_slider.blockSignals(True)
        self.key_intensity_slider.setValue(key_i * 100)
        self.amb_intensity_slider.setValue(amb_i * 100)
        self.key_intensity_slider.blockSignals(False)
        self.amb_intensity_slider.blockSignals(False)
        self._sync_light_preset_selection()
        self.main_light_color_btn.set_border("#A7C080", 3)
        QTimer.singleShot(400, self.main_light_color_btn.clear_border)
        # Lighting changes bypass color_lock (lock only freezes swatches on
        # foreground picks, not on light adjustments) — same as AO bypass.
        self.update_color_row(force=True)
        self.app.save_settings()

    def _apply_light_preset(self, btn, key_rgb, key_i, amb_rgb, amb_i, name="", temp_k=None, tint=None):
        if temp_k is not None:
            self.app.light_temp_k = float(temp_k)
            self.light_temp_slider.blockSignals(True)
            self.light_temp_slider.setValue(float(temp_k))
            self.light_temp_slider.blockSignals(False)
            self._update_temp_qualifier()
        if tint is not None:
            self.app.light_tint = float(tint)
            self.light_tint_slider.blockSignals(True)
            self.light_tint_slider.setValue(int(tint * 100))
            self.light_tint_slider.blockSignals(False)
        # Metadata must be committed before rendering and saving the preset.
        self.apply_preset(key_rgb, key_i, amb_rgb, amb_i)
        self._show_status(f"{name} preset applied", level="success")

    def _on_light_preset_toggled(self, btn, checked):
        if checked:
            for other in self._light_preset_btns:
                if other != btn:
                    other.setChecked(False)

    def _sync_light_preset_selection(self):
        """Check the preset button matching the current lighting. Returns True
        when a preset was matched (button checked), False otherwise."""
        try:
            for button in self._light_preset_btns:
                button.blockSignals(True)
                button.setChecked(False)
                button.blockSignals(False)
            kr, kg, kb, _ = display_rgba(self.app.main_light.color, self.app.canvas)
            ar, ag, ab, _ = display_rgba(self.app.ambient_light.color, self.app.canvas)
            ki = self.app.main_light.intensity
            ai = self.app.ambient_light.intensity
            for i, (_, krp, kip, arp, aip, _, _, _, _) in enumerate(LIGHT_PRESETS):
                cmatch = all(abs(a - b) < 0.004 for a, b in zip((kr, kg, kb), krp)) \
                     and all(abs(a - b) < 0.004 for a, b in zip((ar, ag, ab), arp))
                imatch = abs(ki - kip) < 0.005 and abs(ai - aip) < 0.005
                if cmatch and imatch:
                    self._light_preset_btns[i].setChecked(True)
                    return True
        except Exception:
            pass
        return False

    def _ensure_launch_light_default(self):
        """Show the matching preset without overwriting saved custom lighting."""
        self._sync_light_preset_selection()
