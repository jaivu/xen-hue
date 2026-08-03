"""
Color computation engine Layer.
Handles the color rendering pipeline and color mix computation.
"""

try:
    from ..lib_xen import mix, value_shift, saturation_shift, match_value, mix_pigment, hue_shift_uv, to_hsv
except ImportError:
    mix = match_value = mix_pigment = to_hsv = None
    def value_shift(rgb, v):
        return rgb
    def saturation_shift(rgb, s):
        return rgb
    def hue_shift_uv(rgb, h):
        return rgb

from ..core.utils import (
    get_managed_color_comps,
    set_managed_color_comps,
    copy_managed_color,
    get_mixed_colors,
)

# Below this HSLuv chroma a local color is treated as neutral gray: it must
# stay achromatic through shadow/illumination, so gray locals don't pick up
# phantom chroma (sat boost / SSS warm tint) and render as brown.
NEUTRAL_CHROMA = 0.12


class ColorEngine:
    """Pure color computation engine.
    
    Responsible for:
    - current_color_mix property (4-color rendering pipeline)
    - Bounce response curve computation
    - Color caching and invalidation
    """
    
    def __init__(self, state):
        """Initialize engine with reference to application state."""
        self.state = state
    
    def _compute_bounce_response_curve(self, base_strength: float) -> float:
        """Compute bounce response based on material properties."""
        roughness_falloff = (1.0 - self.state.surface_roughness) ** 1.5
        metallic_multiplier = 1.0 + (self.state.metallic * 0.3)
        response = base_strength * roughness_falloff * metallic_multiplier
        return max(0.0, min(1.0, response))
    
    def get_current_color_mix(self) -> tuple:
        """Compute 4-color rendering pipeline.
        
        Returns: (base_color, illuminated_color, shadow_color, bounce_color)
        
        This is the core color computation - where the base color is transformed
        into 4 variations based on lighting and material properties.
        """
        # Cache check — skip if slots unchanged
        try:
            mc = self.state.active_local_color
            r, g, b, _ = get_managed_color_comps(mc)
            color_key = (round(r, 5), round(g, 5), round(b, 5))
        except Exception:
            color_key = (0.5, 0.5, 0.5)
        ml_r, ml_g, ml_b, _ = get_managed_color_comps(self.state.main_light.color)
        al_r, al_g, al_b, _ = get_managed_color_comps(self.state.ambient_light.color)
        cache_key = (
            color_key,
            self.state.main_light.intensity, round(ml_r, 5), round(ml_g, 5), round(ml_b, 5),
            self.state.ambient_light.intensity, round(al_r, 5), round(al_g, 5), round(al_b, 5),
            self.state.surface_roughness,
            self.state.metallic,
            self.state.subsurface_scattering,
            self.state.ao_factor,
            self.state.hue_shift_amount,
            self.state.hue_shift_warmth,
            self.state.bounce_intensity,
        )
        
        cached_result, cached_key = self.state.get_color_mix_cache()
        if cache_key == cached_key and cached_result is not None:
            return cached_result  # Cache hit!
        
        managed_color = self.state.active_local_color
        r, g, b, a = get_managed_color_comps(managed_color)
        local_h, local_s, local_v = to_hsv((r, g, b))

        key_i = self.state.main_light.intensity
        amb_i = self.state.ambient_light.intensity

        # ── Illuminated ───────────────────────────────────────────────────────
        illuminated_color = get_mixed_colors(managed_color, self.state.main_light)
        ill_r, ill_g, ill_b, ill_a = get_managed_color_comps(illuminated_color)

        ill_value = min(1.0, local_v + (1.0 - local_v) * (key_i + amb_i * 0.3))
        roughness_curve = 1.0 - (self.state.surface_roughness ** 1.8)
        specular_boost = roughness_curve * 0.18 * key_i
        ill_value = min(1.0, ill_value + specular_boost)
        ill_r, ill_g, ill_b = value_shift((ill_r, ill_g, ill_b), ill_value)

        if self.state.metallic > 0.01:
            metallic_curve = self.state.metallic ** 1.5
            fresnel_factor = 1.0 + ((1.0 - local_v) ** 2) * 0.4
            metallic_curve_fresnel = min(0.5, metallic_curve * fresnel_factor)
            ill_r = ill_r * (1.0 - metallic_curve_fresnel) + r * metallic_curve_fresnel
            ill_g = ill_g * (1.0 - metallic_curve_fresnel) + g * metallic_curve_fresnel
            ill_b = ill_b * (1.0 - metallic_curve_fresnel) + b * metallic_curve_fresnel

        set_managed_color_comps(illuminated_color, [ill_r, ill_g, ill_b, ill_a])

        # ── Shadow ────────────────────────────────────────────────────────────
        shadow_color = get_mixed_colors(managed_color, self.state.ambient_light)
        sh_r, sh_g, sh_b, sh_a = get_managed_color_comps(shadow_color)

        metallic_curve = self.state.metallic ** 1.5
        metal_shadow_mult = 1.0 - (metallic_curve * 0.7)
        sh_value = max(0.02, local_v * amb_i * metal_shadow_mult * self.state.ao_factor)
        sh_r, sh_g, sh_b = value_shift((sh_r, sh_g, sh_b), sh_value)

        if self.state.subsurface_scattering > 0.01 and local_s > NEUTRAL_CHROMA:
            sss_curve = self.state.subsurface_scattering ** 1.2
            sss_brighten = 1.0 + (sss_curve * 0.3)
            sh_value_sss = min(1.0, sh_value * sss_brighten)
            sss_tint_r = 1.0 + (sss_curve * 0.15)
            sss_tint_g = 1.0 + (sss_curve * 0.05)
            sss_tint_b = 1.0 - (sss_curve * 0.10)
            sh_r = min(1.0, sh_r * sss_tint_r)
            sh_g = min(1.0, sh_g * sss_tint_g)
            sh_b = max(0.0, sh_b * sss_tint_b)
            sh_r, sh_g, sh_b = value_shift((sh_r, sh_g, sh_b), sh_value_sss)

        if local_s > NEUTRAL_CHROMA:
            sat_boost_raw = local_s + (1.0 - amb_i) * 0.15
        else:
            sat_boost_raw = 0.0
        sat_boost = min(1.0, sat_boost_raw * (1.0 - metallic_curve * 0.8))
        sh_r, sh_g, sh_b = saturation_shift((sh_r, sh_g, sh_b), sat_boost)

        bounce_bleed_strength = self._compute_bounce_response_curve(self.state.bounce_intensity)
        if bounce_bleed_strength > 0.01:
            blend_factor = bounce_bleed_strength * 0.25
            sh_r, sh_g, sh_b = mix_pigment((sh_r, sh_g, sh_b), (r, g, b), t=blend_factor)

        if self.state.hue_shift_amount > 0.01 and local_s > NEUTRAL_CHROMA:
            strength = self.state.hue_shift_amount ** 1.6
            shift_degrees = self.state.hue_shift_warmth * 90.0 * strength
            sh_r, sh_g, sh_b = hue_shift_uv((sh_r, sh_g, sh_b), shift_degrees)

            if self.state.subsurface_scattering > 0.05:
                sss_hue_shift = self.state.hue_shift_warmth * 0.5
                sss_shift_amount = sss_hue_shift * self.state.subsurface_scattering * 20.0
                sh_r, sh_g, sh_b = hue_shift_uv((sh_r, sh_g, sh_b), sss_shift_amount)
                sss_brightness = self.state.subsurface_scattering * 0.02
                sh_value_glow = min(1.0, sh_value + sss_brightness)
                sh_r, sh_g, sh_b = value_shift((sh_r, sh_g, sh_b), sh_value_glow)

        set_managed_color_comps(shadow_color, [sh_r, sh_g, sh_b, sh_a])

        # ── Bounce ────────────────────────────────────────────────────────────
        key_r, key_g, key_b, _ = get_managed_color_comps(self.state.main_light.color)
        comp_r, comp_g, comp_b = 1.0 - key_r, 1.0 - key_g, 1.0 - key_b
        comp_r, comp_g, comp_b = match_value((r, g, b), (comp_r, comp_g, comp_b))

        bounce_curve = self.state.bounce_intensity ** 1.3
        bo_r, bo_g, bo_b = mix_pigment((sh_r, sh_g, sh_b), (comp_r, comp_g, comp_b), bounce_curve)
        bounce_value = min(local_v, sh_value * 1.5)
        bo_r, bo_g, bo_b = value_shift((bo_r, bo_g, bo_b), bounce_value)
        bounce_color = copy_managed_color(managed_color)
        set_managed_color_comps(bounce_color, [bo_r, bo_g, bo_b, a])


        result = (managed_color, illuminated_color, shadow_color, bounce_color)

        self.state.set_color_mix_cache(cache_key, result)

        return result
