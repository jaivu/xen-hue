"""
Color computation engine Layer.
Handles the color rendering pipeline and color mix computation.
"""

try:
    from ..lib_xen import value_shift, saturation_shift, hue_shift_uv, to_hsv
except ImportError:
    to_hsv = None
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
)

from .color_kernel import light_radiance, bounce_radiance

# Below this HSLuv chroma a local color is treated as neutral gray: it must
# stay achromatic through shadow/illumination, so gray locals don't pick up
# phantom chroma (sat boost / SSS warm tint) and render as brown.
NEUTRAL_CHROMA = 0.12


class ColorEngine:
    """Pure color computation engine.
    
    Responsible for:
    - current_color_mix property (4-color rendering pipeline)
    - Color caching and invalidation
    """
    
    def __init__(self, state):
        """Initialize engine with reference to application state."""
        self.state = state
    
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
        gr_r, gr_g, gr_b, _ = get_managed_color_comps(self.state.ground_color)
        cache_key = (
            color_key,
            self.state.main_light.intensity, round(ml_r, 5), round(ml_g, 5), round(ml_b, 5),
            self.state.ambient_light.intensity, round(al_r, 5), round(al_g, 5), round(al_b, 5),
            round(gr_r, 5), round(gr_g, 5), round(gr_b, 5),
            self.state.exposure_ev, self.state.ior, self.state.tonemap_mode,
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
        _, local_s, _ = to_hsv((r, g, b))

        key_i = self.state.main_light.intensity
        amb_i = self.state.ambient_light.intensity
        key_rgb = (ml_r, ml_g, ml_b)
        amb_rgb = (al_r, al_g, al_b)
        ground_rgb = (gr_r, gr_g, gr_b)
        roughness = self.state.surface_roughness
        metallic = self.state.metallic
        ao = self.state.ao_factor
        key_gain = 2.0 ** self.state.exposure_ev
        ior = self.state.ior
        tone_mode = self.state.tonemap_mode

        # ── Illuminated ───────────────────────────────────────────────────────
        # Full key + ambient irradiance in linear space (diffuse + specular).
        illuminated_color = copy_managed_color(managed_color)
        ill_r, ill_g, ill_b = light_radiance(
            (r, g, b), key_rgb, key_i, amb_rgb, amb_i,
            1.0, 1.0, roughness, metallic, ao,
            key_gain=key_gain, ior=ior, tone_mode=tone_mode,
        )
        set_managed_color_comps(illuminated_color, [ill_r, ill_g, ill_b, a])

        # ── Shadow ────────────────────────────────────────────────────────────
        # Ambient-only irradiance (no key reaches the shadow side); AO blocks it.
        shadow_color = copy_managed_color(managed_color)
        sh_r, sh_g, sh_b = light_radiance(
            (r, g, b), key_rgb, key_i, amb_rgb, amb_i,
            0.0, 1.0, roughness, metallic, ao,
            key_gain=key_gain, ior=ior, tone_mode=tone_mode,
        )
        metallic_curve = metallic ** 1.5

        if self.state.subsurface_scattering > 0.01 and local_s > NEUTRAL_CHROMA:
            sss_curve = self.state.subsurface_scattering ** 1.2
            boost = 1.0 + sss_curve * 0.25
            sh_r = min(1.0, sh_r * boost * (1.0 + sss_curve * 0.15))
            sh_g = min(1.0, sh_g * boost * (1.0 + sss_curve * 0.05))
            sh_b = max(0.0, sh_b * boost * (1.0 - sss_curve * 0.10))

        if local_s > NEUTRAL_CHROMA:
            sat_boost = min(1.0, (local_s + (1.0 - amb_i) * 0.15)
                            * (1.0 - metallic_curve * 0.8))
            sh_r, sh_g, sh_b = saturation_shift((sh_r, sh_g, sh_b), sat_boost)

        if self.state.hue_shift_amount > 0.01 and local_s > NEUTRAL_CHROMA:
            strength = self.state.hue_shift_amount ** 1.6
            shift_degrees = self.state.hue_shift_warmth * 90.0 * strength
            sh_r, sh_g, sh_b = hue_shift_uv((sh_r, sh_g, sh_b), shift_degrees)

            if self.state.subsurface_scattering > 0.05:
                sss_shift = (self.state.hue_shift_warmth * 0.5
                             * self.state.subsurface_scattering * 20.0)
                sh_r, sh_g, sh_b = hue_shift_uv((sh_r, sh_g, sh_b), sss_shift)

        set_managed_color_comps(shadow_color, [sh_r, sh_g, sh_b, a])

        # ── Bounce ────────────────────────────────────────────────────────────
        # Ground-colored indirect bleed into shadow, clamped to the shadow value.
        # Exposed at the same gain as the key light so the fill is at least as
        # bright as the ambient shadow — the clamp then tints the shadow.
        bo_r, bo_g, bo_b = bounce_radiance(
            (r, g, b), ground_rgb, self.state.bounce_intensity,
            exposure=key_gain, tone_mode=tone_mode,
        )
        _, _, sh_v = to_hsv((sh_r, sh_g, sh_b))
        _, _, bo_v = to_hsv((bo_r, bo_g, bo_b))
        if bo_v > sh_v:
            bo_r, bo_g, bo_b = value_shift((bo_r, bo_g, bo_b), sh_v)
        bounce_color = copy_managed_color(managed_color)
        set_managed_color_comps(bounce_color, [bo_r, bo_g, bo_b, a])

        result = (managed_color, illuminated_color, shadow_color, bounce_color)

        self.state.set_color_mix_cache(cache_key, result)

        return result
