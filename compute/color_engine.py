"""
Color computation engine Layer.
Handles the color rendering pipeline and color mix computation.
"""

try:
    from ..lib_xen import hue_shift_uv, to_hsv
except ImportError:
    import colorsys

    def to_hsv(rgb):
        return colorsys.rgb_to_hsv(*rgb)

    def hue_shift_uv(rgb, h):
        return rgb

from ..core.utils import (
    get_managed_color_comps,
    set_managed_color_comps,
    copy_managed_color,
)

from .color_kernel import (
    light_radiance,
    bounce_radiance,
    rgb_to_oklch,
    oklch_to_rgb,
    gamut_max_chroma,
    atmospheric_perspective,
)

# Below this HSLuv chroma a local color is treated as neutral gray: it must
# stay achromatic through shadow/illumination, so gray locals don't pick up
# phantom chroma (sat boost / SSS warm tint) and render as brown.
NEUTRAL_CHROMA = 0.12

# Shadow lightening floor (fraction of the local's OKLCH lightness). The
# ambient-only multiply pulls shadows near-black, and sRGB cannot hold chroma
# at near-black lightness — that is the "muddy shadow". Lifting to this floor
# keeps the shadow a readable, colorful dark instead.
SHADOW_LIFT_FLOOR = 0.55

# Fraction of the sRGB gamut-max chroma (at the lifted shadow lightness) the
# shadow is pushed to, so it reads as a rich dark rather than a grey one.
SHADOW_CHROMA_RICH = 0.8

# The shadow must always read darker than the bounce fill. The lift floor is
# relative to the local's own lightness, so it can exceed the bounce in some
# lighting setups; cap the shadow lightness at this fraction of the bounce's.
SHADOW_BOUNCE_CAP = 0.8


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
    
    def get_current_color_mix(self) -> tuple:
        """Compute 4-color rendering pipeline.
        
        Returns: (base_color, illuminated_color, shadow_color, bounce_color)
        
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
            self.state.bounce_intensity,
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

        # ── Bounce ────────────────────────────────────────────────────────────
        # Ground-colored indirect bleed into the shadow. Exposed at the same
        # gain as the key light so it reads as light reflecting up (brighter
        # than the ambient-only shadow), tinted by the ground color.
        bo_r, bo_g, bo_b = bounce_radiance(
            (r, g, b), ground_rgb, self.state.bounce_intensity,
            exposure=key_gain, tone_mode=tone_mode,
        )

        # ── Shadow ────────────────────────────────────────────────────────────
        # Ambient-only irradiance (no key reaches the shadow side); AO blocks it.
        # Computed after bounce so the lift can be capped below the bounce fill.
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
            # Chroma-preserving shadow. The ambient multiply darkens toward
            # black, and sRGB's low-lightness gamut cannot hold chroma there —
            # that is the muddy shadow. Lift toward a floor and push chroma to
            # a fraction of the gamut max at that lightness, keeping the
            # sky-tinted hue from the physical multiply. Metals stay dark and
            # low-chroma (they absorb diffuse light). Capped below the bounce.
            Lb, _, _ = rgb_to_oklch(r, g, b)
            Ls, Hs, Cs = rgb_to_oklch(sh_r, sh_g, sh_b)
            bo_L = rgb_to_oklch(bo_r, bo_g, bo_b)[0]
            metallic_atten = 1.0 - metallic_curve * 0.8
            lift = max(Ls, Lb * SHADOW_LIFT_FLOOR * metallic_atten)
            lift = min(lift, bo_L * SHADOW_BOUNCE_CAP)
            target_c = gamut_max_chroma(lift, Hs) * SHADOW_CHROMA_RICH * metallic_atten * shadow_chroma
            if lift > Ls + 1e-6 or target_c > Cs + 1e-6:
                sh_r, sh_g, sh_b = oklch_to_rgb(lift, target_c, Hs)
        else:
            # Neutral local: keep it achromatic, but never brighter than bounce.
            Ls, Hs, _ = rgb_to_oklch(sh_r, sh_g, sh_b)
            bo_L = rgb_to_oklch(bo_r, bo_g, bo_b)[0]
            if Ls > bo_L * SHADOW_BOUNCE_CAP:
                sh_r, sh_g, sh_b = oklch_to_rgb(bo_L * SHADOW_BOUNCE_CAP, 0.0, Hs)

        if self.state.hue_shift_amount > 0.01 and local_s > NEUTRAL_CHROMA:
            strength = self.state.hue_shift_amount ** 1.6
            shift_degrees = self.state.hue_shift_warmth * 90.0 * strength
            sh_r, sh_g, sh_b = hue_shift_uv((sh_r, sh_g, sh_b), shift_degrees)

            if self.state.subsurface_scattering > 0.05:
                sss_shift = (self.state.hue_shift_warmth * 0.5
                             * self.state.subsurface_scattering * 20.0)
                sh_r, sh_g, sh_b = hue_shift_uv((sh_r, sh_g, sh_b), sss_shift)

        # ── Atmospheric depth ─────────────────────────────────────────────────
        # Veils the finished shadow and bounce toward the ambient colour, like
        # the ramps' haze; base and illuminated stay clear. Applied last so it
        # sits on top of the lift/hue-shift, and clamped with the ramps at 85%.
        depth = float(getattr(self.state, "atmospheric_depth", 0.0))
        if depth > 0.0:
            haze = min(depth, 0.85)
            sh_r, sh_g, sh_b = atmospheric_perspective((sh_r, sh_g, sh_b), amb_rgb, haze)
            bo_r, bo_g, bo_b = atmospheric_perspective((bo_r, bo_g, bo_b), amb_rgb, haze)

        shadow_color = self._color_like(managed_color, (sh_r, sh_g, sh_b, a))
        bounce_color = self._color_like(managed_color, (bo_r, bo_g, bo_b, a))

        base_color = self._color_like(managed_color, (r, g, b, a))
        result = (base_color, illuminated_color, shadow_color, bounce_color)

        self.state.set_color_mix_cache(cache_key, result)

        return result
