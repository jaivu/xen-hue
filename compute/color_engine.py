"""
Color computation engine Layer.
Handles the color rendering pipeline and color mix computation.
"""

try:
    from ..lib_xen import hue_shift_uv, to_hsv
except ImportError:
    from colorsys import rgb_to_hsv

    def to_hsv(rgb):
        return rgb_to_hsv(*rgb)

    def hue_shift_uv(rgb, h):
        return rgb

from ..core.utils import (
    get_managed_color_comps,
    set_managed_color_comps,
    copy_managed_color,
)

from .color_kernel import (
    light_radiance,
    rgb_to_oklch,
    oklch_to_rgb,
    gamut_max_chroma,
    atmospheric_perspective,
)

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

    def _color_like(self, managed_color, rgba):
        """Return a ManagedColor copy of the base tinted with rgba, or a raw
        (r, g, b, a) tuple when no ManagedColor exists yet (canvas/profile not
        ready). The UI falls back to raw comps via get_managed_color_comps, so
        the 4-color pipeline renders instead of crashing on a None base."""
        if managed_color is not None:
            try:
                out = copy_managed_color(managed_color)
                set_managed_color_comps(out, list(rgba))
                return out
            except Exception:
                pass
        return tuple(rgba)
    
    def get_current_color_mix(self, rim_boost=0.0) -> tuple:
        """Compute 4-color rendering pipeline.
        
        Returns: (base_color, illuminated_color, shadow_color, rim_color)
        
        This is the core color computation - where the base color is transformed
        into 4 variations based on lighting and material properties.
        """
        # Cache check — skip if slots unchanged
        try:
            r, g, b, _ = self.state.active_local_srgb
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
            self.state.bounce_intensity, rim_boost,
            self.state.shadow_chroma_compression,
            self.state.highlight_expansion,
            self.state.atmospheric_depth,
        )
        
        cached_result, cached_key = self.state.get_color_mix_cache()
        if cache_key == cached_key and cached_result is not None:
            return cached_result  # Cache hit!
        
        managed_color = self.state.active_local_color
        # Base comes from the canonical sRGB the palette chips display
        # (_raw_rgba), not the ManagedColor's native components, so the Local
        # swatch and the derived Key/Shadow/Bounce match the Local Palette.
        r, g, b, a = self.state.active_local_srgb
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
        highlight_exp = self.state.highlight_expansion
        shadow_chroma = self.state.shadow_chroma_compression

        # ── Illuminated ───────────────────────────────────────────────────────
        # Full key + ambient irradiance in linear space (diffuse + specular).
        ill_r, ill_g, ill_b = light_radiance(
            (r, g, b), key_rgb, key_i, amb_rgb, amb_i,
            1.0, 1.0, roughness, metallic, ao,
            key_gain=key_gain, ior=ior, tone_mode=tone_mode,
            spec_extra=(highlight_exp - 1.0),
        )
        illuminated_color = self._color_like(managed_color, (ill_r, ill_g, ill_b, a))

        # Rim chip previews the fully lit edge with the third source added.
        # Existing ground/bounce state names are compatibility aliases.
        bo_r, bo_g, bo_b = light_radiance(
            (r, g, b), key_rgb, key_i, amb_rgb, amb_i,
            1.0, 1.0, roughness, metallic, ao,
            key_gain=key_gain, ior=ior, tone_mode=tone_mode,
            spec_extra=(highlight_exp - 1.0),
            rim_rgb=ground_rgb, rim_i=self.state.bounce_intensity, rim_factor=1.0 + max(0.0, rim_boost),
        )

        # ── Shadow ────────────────────────────────────────────────────────────
        # Ambient-only irradiance (no key reaches the shadow side); AO blocks it.
        # Independent of the third source; disabling rim must not crush shadows.
        sh_r, sh_g, sh_b = light_radiance(
            (r, g, b), key_rgb, key_i, amb_rgb, amb_i,
            0.0, 1.0, roughness, metallic, ao,
            key_gain=key_gain, ior=ior, tone_mode=tone_mode,
        )
        if self.state.subsurface_scattering > 0.01 and local_s > NEUTRAL_CHROMA:
            sss_curve = self.state.subsurface_scattering ** 1.2
            boost = 1.0 + sss_curve * 0.25
            sh_r = min(1.0, sh_r * boost * (1.0 + sss_curve * 0.15))
            sh_g = min(1.0, sh_g * boost * (1.0 + sss_curve * 0.05))
            sh_b = max(0.0, sh_b * boost * (1.0 - sss_curve * 0.10))

        # Optional material color adjustments preserve the ambient-only
        # lightness and never manufacture light when ambient is black/off.
        if any(c > 0.0 for c in (sh_r, sh_g, sh_b)) and local_s > NEUTRAL_CHROMA:
            Ls, Hs, Cs = rgb_to_oklch(sh_r, sh_g, sh_b)
            target_c = min(gamut_max_chroma(Ls, Hs), Cs * shadow_chroma)
            sh_r, sh_g, sh_b = oklch_to_rgb(Ls, target_c, Hs)

        if self.state.hue_shift_amount > 0.01 and local_s > NEUTRAL_CHROMA:
            strength = self.state.hue_shift_amount ** 1.6
            shift_degrees = self.state.hue_shift_warmth * 90.0 * strength
            sh_r, sh_g, sh_b = hue_shift_uv((sh_r, sh_g, sh_b), shift_degrees)

            if self.state.subsurface_scattering > 0.05:
                sss_shift = (self.state.hue_shift_warmth * 0.5
                             * self.state.subsurface_scattering * 20.0)
                sh_r, sh_g, sh_b = hue_shift_uv((sh_r, sh_g, sh_b), sss_shift)

        # Apply haze after material and hue adjustments.
        depth = min(self.state.atmospheric_depth, 0.85)
        if depth > 0.0:
            sh_r, sh_g, sh_b = atmospheric_perspective((sh_r, sh_g, sh_b), amb_rgb, depth)
            bo_r, bo_g, bo_b = atmospheric_perspective((bo_r, bo_g, bo_b), amb_rgb, depth)
        shadow_color = self._color_like(managed_color, (sh_r, sh_g, sh_b, a))
        bounce_color = self._color_like(managed_color, (bo_r, bo_g, bo_b, a))

        base_color = self._color_like(managed_color, (r, g, b, a))
        result = (base_color, illuminated_color, shadow_color, bounce_color)

        self.state.set_color_mix_cache(cache_key, result)

        return result
