"""Render-style shading ramp generator.

Combines the plugin's physically-based 4-color lighting model (key + ambient +
local color, with IOR/Fresnel specular, tonemapping, ground bounce, and AO) into
a single continuous ramp the artist can paint with — so a picked local color reads
as a 3D-lit surface rather than a flat fill.

This is the "missing link" between the existing engines and the canvas:
  * ColorEngine.get_current_color_mix() already bakes the lighting model into 4
    discrete colors (base / illuminated / shadow / bounce).
  * generate_hue_journey() already produces a material-driven chromatic journey
    (highlight -> anchor -> shadow -> bounce -> deep terminator).
  * This module sweeps that same physics continuously (t = shadow -> key-lit) so
    the artist gets a full, painter-ready shaded ramp in one call.

Respects the kernel-import rule: all color math routes through compute.color_kernel.
"""

import math

from .color_kernel import (
    light_radiance,
    bounce_radiance,
    rgb_to_oklch,
    oklch_to_rgb,
    oklch_to_p3_array,
    gamut_max_chroma,
    _oklch_to_linear_p3,
    atmospheric_perspective,
)


def _lerp(a, b, t):
    return a + (b - a) * t


def build_render_ramp(anchor_rgb, *, key_rgb, key_i, amb_rgb, amb_i,
                      ground_rgb, bounce_intensity, exposure_ev, ior,
                      tonemap_mode, roughness, metallic, subsurface, ao_factor,
                      atmospheric_depth=0.0, rim_strength=0.0, steps=16, to_p3=False):
    """Build a render-style shading ramp from a single local color.

    Returns a list of (r, g, b) tuples in [0, 1]. The ramp runs from the shadow
    terminator (t=0) to the fully key-lit highlight (t=1), with ground bounce
    filling the shadow side and an optional rim/edge light at the lit edge. Uses
    the same lighting physics as ``ColorEngine.get_current_color_mix``, so the
    colors stay consistent with the picker's 4-color mix.

    Args:
        anchor_rgb: the local/base color (sRGB [0, 1]).
        key_rgb / key_i: key (direct) light color + intensity.
        amb_rgb / amb_i: ambient (fill) light color + intensity.
        ground_rgb: ground/bounce color (surface the key reflects off).
        bounce_intensity: strength of the ground bounce fill.
        exposure_ev: scene exposure in EV stops (2.32 ≈ default).
        ior: dielectric specular strength (1.0-2.5).
        tonemap_mode: "reinhard" | "reinhard_lum" | "aces".
        roughness / metallic / subsurface / ao_factor: material params.
        atmospheric_depth: float [0.0, 1.0] for atmospheric perspective (0=none, 1=far).
        rim_strength: 0 disables the rim; >0 adds an edge-light bump.
        steps: number of swatches in the ramp.
        to_p3: widen gamut via Display P3 (more vibrant, super-sRGB chroma).
    """
    if steps < 2:
        steps = 2

    key_gain = 2.0 ** exposure_ev
    spec_extra = 0.0
    out = []
    for i in range(steps):
        t = i / (steps - 1) if steps > 1 else 1.0  # 0 = shadow, 1 = key-lit
        # Key factor scales with lit-ness; ambient stays constant (AO dims it).
        col = light_radiance(
            anchor_rgb, key_rgb, key_i, amb_rgb, amb_i,
            t, 1.0, roughness, metallic, ao_factor,
            key_gain=key_gain, ior=ior, tone_mode=tonemap_mode,
            spec_extra=spec_extra,
        )
        # Ground bounce fills the penumbra (where the key is weak but the
        # surface still catches ground-reflected light). It must stay subtle
        # and vanish at the deepest contact (t->0) so shadows read dark
        # instead of washed-out — otherwise the ramp compresses into midtones.
        if 0.1 <= t < 0.7:
            bcol = bounce_radiance(
                anchor_rgb, ground_rgb, bounce_intensity,
                exposure=key_gain, tone_mode=tonemap_mode,
            )
            wb = (1.0 - t - 0.1) * 0.35
            col = tuple(_lerp(col[j], bcol[j], wb) for j in range(3))
        # Rim / edge light at the lit edge (Fresnel-style additive key tint).
        if rim_strength > 0.0 and t > 0.78:
            ramp = (t - 0.78) / 0.22
            amt = rim_strength * ramp * ramp * 0.5
            col = tuple(min(1.0, col[j] + key_rgb[j] * amt) for j in range(3))
        # Atmospheric perspective: stronger in shadows, weaker in lit areas.
        if atmospheric_depth > 0.0:
            depth_factor = atmospheric_depth * (1.0 - t * 0.3)
            depth_factor = min(depth_factor, 0.85)  # clamp R1 haze at 85%
            col = atmospheric_perspective(col, amb_rgb, depth_factor)
            # Debug
            L_dbg, h_dbg, C_dbg = rgb_to_oklch(*col)
            print(f"Depth {atmospheric_depth:.2f} t={t:.2f} -> C_mod {C_dbg:.3f}")
        out.append(col)
    if to_p3:
        out = [_srgb_to_p3_widened(c) for c in out]
    return out


def _srgb_to_p3_widened(srgb):
    """Remap an sRGB-mixed ramp color into the true Display-P3 gamut.

    Preserves the lighting (lightness + hue from the sRGB shading model) and only
    widens chroma: the color's saturation (chroma as a fraction of the sRGB gamut
    edge) is remapped onto the larger P3 gamut, so already-saturated colors extend
    past sRGB instead of clamping. Keeps P3 == sRGB shading, wider gamut only.
    """
    r, g, b = srgb
    L, h, C = rgb_to_oklch(r, g, b)
    srgb_max = gamut_max_chroma(L, h)
    frac = min(1.0, max(0.0, (C / srgb_max) if srgb_max > 1e-6 else 0.0))
    p3_max = gamut_max_chroma(L, h, _oklch_to_linear_p3)
    Cw = p3_max * frac
    try:
        import numpy as np
        rr, gg, bb = oklch_to_p3_array(np.array([L]), np.array([Cw]), np.array([h]))
        return tuple(max(0.0, min(1.0, v)) for v in (float(rr[0]), float(gg[0]), float(bb[0])))
    except Exception:
        return tuple(max(0.0, min(1.0, v)) for v in oklch_to_rgb(L, Cw, h))


def render_ramp_from_app(app, steps=16, to_p3=False, rim_strength=0.0):
    """Convenience wrapper: build the ramp from the live ApplicationState.

    Reads key/ambient/ground lights, exposure, IOR, tonemap mode, material
    params, and the active local color directly from ``app``.
    """
    from ..core.utils import get_managed_color_comps

    def _srgb(mc):
        r, g, b, _ = get_managed_color_comps(mc)
        return (r, g, b)

    anchor = tuple(app.active_local_srgb[:3])
    return build_render_ramp(
        anchor,
        key_rgb=_srgb(app.main_light.color),
        key_i=app.main_light.intensity,
        amb_rgb=_srgb(app.ambient_light.color),
        amb_i=app.ambient_light.intensity,
        ground_rgb=_srgb(app.ground_color),
        bounce_intensity=app.bounce_intensity,
        exposure_ev=app.exposure_ev,
        ior=app.ior,
        tonemap_mode=app.tonemap_mode,
        roughness=app.surface_roughness,
        metallic=app.metallic,
        subsurface=app.subsurface_scattering,
        ao_factor=app.ao_factor,
        atmospheric_depth=app.atmospheric_depth,
        rim_strength=rim_strength,
        steps=steps,
        to_p3=to_p3,
    )
