"""Continuous palette sweep of key + ambient + an independent rim source.

Rim radiance is added before the shared tonemapping step, only at the fixed lit
edge of this abstract form. Legacy ground_rgb / bounce_intensity argument names
now carry rim color/intensity for compatibility with saved caller code.
All color conversion goes through compute.color_kernel.
"""

import math

from .color_kernel import (
    light_radiance,
    rim_edge_factor,
    rgb_to_oklch,
    rgb_to_hsv,
    oklch_to_rgb,
    oklch_to_p3_array,
    gamut_max_chroma,
    linear_to_srgb,
    neutral_weight,
    _oklch_to_linear_p3,
)


def _lerp(a, b, t):
    return a + (b - a) * t


def _hue_shift_rgb(rgb, shift_degrees):
    """Apply hue shift in OKLCH space. Kernel order: (L, hue_rad, C)."""
    L, h, C = rgb_to_oklch(*rgb)
    h = (h + math.radians(shift_degrees)) % (2.0 * math.pi)
    return oklch_to_rgb(L, C, h)


# Maximum shadow hue rotation (degrees at hue_shift_amount = 1.0). Was 15, "per spec", back when
# _hue_shift_rgb had a swapped-tuple bug that exaggerated every shift into garbage colours. With the
# correct rotation, 15 deg * the default amount 0.35 = 5 deg of a near-black, low-chroma shadow, which is
# invisible (OKLab dE ~0.006). 60 matches the span of the Hue Shift Grid (+-60 deg).
TEMP_SHIFT_MAX_DEG = 60.0


def _compute_temp_bias(temp_k, hue_shift_amount):
    """
    Compute temperature bias for shadows based on light temperature.
    
    Video theory: Warm Light (low K) → Cool Shadows, Cool Light (high K) → Warm Shadows
    
    Args:
        temp_k: Light temperature in Kelvin (2000-10000)
        hue_shift_amount: Strength of bias (0.0-1.0)
    
    Returns:
        hue_shift_degrees: Positive = warm shift, Negative = cool shift
    """
    if hue_shift_amount <= 0.0:
        return 0.0
    
    max_shift = TEMP_SHIFT_MAX_DEG
    
    if temp_k < 4500:  # Warm light → cool shadows (negative hue shift toward blue)
        # Map 2000K→4500K to +15°→0° cool shift (negative)
        t = (temp_k - 2000.0) / (4500.0 - 2000.0)
        t = max(0.0, min(1.0, t))
        shift = -max_shift * (1.0 - t)  # -MAX at 2000K, 0° at 4500K
    elif temp_k > 6500:  # Cool light → warm shadows (positive hue shift toward orange)
        # Map 6500K→10000K to 0°→+15° warm shift
        t = (temp_k - 6500.0) / (10000.0 - 6500.0)
        t = max(0.0, min(1.0, t))
        shift = max_shift * t  # 0° at 6500K, +MAX at 10000K
    else:
        # Neutral zone 4500-6500K: no shift
        shift = 0.0
    
    return shift * hue_shift_amount


def apply_shadow_temperature_bias(rgb, t, *, temp_k=5500.0,
                                  hue_shift_amount=0.0, hue_shift_grid_mode=0):
    """Shared shadow hue rotation for the shading ramp and physical cube."""
    if t >= 0.5 or hue_shift_amount <= 0.0:
        return rgb
    # Compute temperature bias for shadows
    # hue_shift_grid_mode overrides temp-based calculation:
    # 0 = auto from temp_k, 1 = force cool shadows (☀️), 2 = neutral, 3 = force warm shadows (🌙)
    if hue_shift_grid_mode == 1:  # ☀️ Warm light → Cool shadows
        temp_bias = -TEMP_SHIFT_MAX_DEG * hue_shift_amount
    elif hue_shift_grid_mode == 3:  # 🌙 Cool light → Warm shadows
        temp_bias = TEMP_SHIFT_MAX_DEG * hue_shift_amount
    elif hue_shift_grid_mode == 2:  # ● Neutral
        temp_bias = 0.0
    else:  # 0 = auto from temperature
        temp_bias = _compute_temp_bias(temp_k, hue_shift_amount)

    if temp_bias == 0.0:
        return rgb
    return _hue_shift_rgb(rgb, temp_bias * (1.0 - t / 0.5))


# Legacy hard threshold, kept because compute.ldt_physical imports it. The ramp
# itself now fades SSS with color_kernel.neutral_weight across the smooth band.
_NEUTRAL_SATURATION = 0.12
_SOLVE_MAX_ITER = 40
_SOLVE_L_TOL = 1e-7        # OKLab lightness; ~1e-7 of the 0..1 range, far below 8-bit
_SOLVE_T_TOL = 1e-7


def _oklab_lightness(rgb):
    return rgb_to_oklch(*rgb)[0]


def _solve_t_for_lightness(sample, target_l, l_lo, l_hi):
    """Smallest t in [0, 1] whose sample(t) reaches OKLab lightness ``target_l``.

    ``sample`` maps t -> display sRGB (no hue bias). Lightness is monotonic in t for the
    key/ambient/rim model; if a tonemap plateau makes it flat the earliest t that reaches
    the target is returned, so plateau steps spread out instead of repeating one colour.

    Illinois regula falsi on a bracket that is never lost: the curve is smooth, so this
    converges in ~4-7 samples where plain bisection needed 22 (the LDT cube calls this
    for every node of every preview frame). Falls back to the bracket midpoint if a flat
    stretch keeps it from converging.
    """
    if target_l <= l_lo:
        return 0.0
    if target_l >= l_hi:
        return 1.0
    lo, hi = 0.0, 1.0
    f_lo, f_hi = l_lo - target_l, l_hi - target_l      # f_lo < 0 < f_hi
    side = 0
    for _ in range(_SOLVE_MAX_ITER):
        if hi - lo < _SOLVE_T_TOL:
            break
        t = (lo * f_hi - hi * f_lo) / (f_hi - f_lo)
        if not (lo < t < hi):                          # numerical guard
            t = 0.5 * (lo + hi)
        f = _oklab_lightness(sample(t)) - target_l
        if abs(f) < _SOLVE_L_TOL:
            return t
        if f < 0.0:
            lo, f_lo = t, f
            if side == -1:
                f_hi *= 0.5                            # Illinois: stop a stuck endpoint
            side = -1
        else:
            hi, f_hi = t, f
            if side == 1:
                f_lo *= 0.5
            side = 1
    return 0.5 * (lo + hi)


def _apply_subsurface_warmth(rgb, t, subsurface, weight=1.0):
    """Shadow-side subsurface lift, the same channel response ColorEngine uses for the
    Shadow chip, faded out toward the lit side (full at t=0, gone by t=0.5).

    ``weight`` (0..1, from color_kernel.neutral_weight) scales the effect for
    near-neutral locals, so the ramp fades it in instead of switching it on.
    """
    if subsurface <= 0.01 or t >= 0.5 or weight <= 0.0:
        return rgb
    w = (1.0 - t / 0.5) * weight
    curve = subsurface ** 1.2
    boost = 1.0 + curve * 0.25 * w
    r, g, b = rgb
    r = min(1.0, r * boost * (1.0 + curve * 0.15 * w))
    g = min(1.0, g * boost * (1.0 + curve * 0.05 * w))
    b = max(0.0, b * boost * (1.0 - curve * 0.10 * w))
    return (r, g, b)


def build_render_ramp(anchor_rgb, *, key_rgb, key_i, amb_rgb, amb_i,
                      ground_rgb, bounce_intensity, exposure_ev, ior,
                      tonemap_mode, roughness, metallic, subsurface, ao_factor,
                      atmospheric_depth=0.0, rim_strength=0.0, steps=16, to_p3=False,
                      temp_k=5500.0, hue_shift_amount=0.0, hue_shift_grid_mode=0,
                      equal_lightness_steps=False, subsurface_warmth=False):
    """Build a render-style shading ramp from a single local color.

    Returns a list of (r, g, b) tuples in [0, 1]. The ramp runs from the shadow
    terminator (t=0) to the fully key-lit highlight (t=1), with the third source
    concentrated at the lit edge. Black or zero intensity is an exact no-op. Uses
    the same lighting physics as ``ColorEngine.get_current_color_mix``, so the
    colors stay consistent with the picker's 4-color mix.

    Args:
        anchor_rgb: the local/base color (sRGB [0, 1]).
        key_rgb / key_i: key (direct) light color + intensity.
        amb_rgb / amb_i: ambient (fill) light color + intensity.
        ground_rgb: third/rim light color (legacy parameter name).
        bounce_intensity: third/rim light intensity (legacy parameter name).
        exposure_ev: scene exposure in EV stops (2.32 ≈ default).
        ior: dielectric specular strength (1.0-2.5).
        tonemap_mode: "reinhard" | "reinhard_lum" | "aces".
        roughness / metallic / subsurface / ao_factor: material params.
        atmospheric_depth: float [0.0, 1.0] for atmospheric perspective (0=none, 1=far).
        rim_strength: optional RIM+ boost; independent color/intensity control actual emission.
        steps: number of swatches in the ramp.
        to_p3: widen gamut via Display P3 (more vibrant, super-sRGB chroma).
        temp_k: light temperature in Kelvin (2000-10000) for temperature bias.
        hue_shift_amount: strength of hue shift bias (0.0-1.0).
        hue_shift_grid_mode: 0=auto (from temp), 1=☀️ warm light→cool shadows, 
                             2=● neutral, 3=🌙 cool light→warm shadows.
        equal_lightness_steps: opt-in. Place the steps at equal OKLab-lightness spacing
            between the shadow and key-lit endpoints instead of at equal irradiance (t).
            At high exposure the linear-t ramp jumps from shadow to lit in one step and
            then crowds the rest into a narrow highlight band (or repeats one colour with
            ``reinhard_lum``). The endpoints are unchanged; only the spacing differs.
        subsurface_warmth: opt-in. Apply the ``subsurface`` material value to the
            shadow side of the ramp, matching the Shadow chip. Off by default so the
            ramp stays identical to the LDT cube (compute.ldt_physical), which mirrors
            it and does not model subsurface.
    """
    if steps < 2:
        steps = 2

    key_gain = 2.0 ** exposure_ev
    spec_extra = 0.0

    def _sample(t):
        return light_radiance(
            anchor_rgb, key_rgb, key_i, amb_rgb, amb_i,
            t, 1.0, roughness, metallic, ao_factor,
            key_gain=key_gain, ior=ior, tone_mode=tonemap_mode,
            spec_extra=spec_extra,
            atmospheric_depth=atmospheric_depth,
            rim_rgb=ground_rgb, rim_i=bounce_intensity, rim_factor=rim_edge_factor(t, rim_strength),
        )

    # Step positions. Default: equal t, exactly as before.
    ts = [i / (steps - 1) if steps > 1 else 1.0 for i in range(steps)]
    if equal_lightness_steps and steps > 2:
        l_lo = _oklab_lightness(_sample(0.0))
        l_hi = _oklab_lightness(_sample(1.0))
        if l_hi - l_lo > 1e-4:           # flat/black ramp: keep linear t
            ts = [0.0] + [
                _solve_t_for_lightness(_sample, l_lo + (l_hi - l_lo) * i / (steps - 1), l_lo, l_hi)
                for i in range(1, steps - 1)
            ] + [1.0]

    sss_weight = (neutral_weight(rgb_to_hsv(*anchor_rgb)[1])
                  if (subsurface_warmth and subsurface > 0.01) else 0.0)
    out = []
    for t in ts:  # 0 = shadow, 1 = key-lit
        col = _sample(t)
        if sss_weight > 0.0:
            col = _apply_subsurface_warmth(col, t, subsurface, sss_weight)
        col = apply_shadow_temperature_bias(
            col, t, temp_k=temp_k, hue_shift_amount=hue_shift_amount,
            hue_shift_grid_mode=hue_shift_grid_mode,
        )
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
    # Cw <= p3_max, so the colour is already inside P3 and needs no projection: convert with scalar
    # math. (This used to go through NumPy + a second gamut projection: ~1.4 ms per colour, which made
    # a P3 ramp slow and a P3 LDT cube unusable. Identical output, ~7x faster.)
    lin = _oklch_to_linear_p3(L, Cw, h)
    return tuple(max(0.0, min(1.0, linear_to_srgb(max(0.0, v)))) for v in lin)


srgb_to_p3_widened = _srgb_to_p3_widened      # public alias (used by compute.ldt_physical)


def render_ramp_from_app(app, steps=16, to_p3=False, rim_strength=None):
    """Convenience wrapper: build the ramp from the live ApplicationState.

    Reads key/ambient/ground lights, exposure, IOR, tonemap mode, material
    params, and the active local color directly from ``app``.
    """
    from ..core.display_color import display_rgba

    def _srgb(mc):
        r, g, b, _ = display_rgba(mc, getattr(app, "canvas", None))
        return (r, g, b)

    if rim_strength is None:
        rim_strength = getattr(app, "rim_boost", 0.0)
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
        temp_k=getattr(app, 'light_temp_k', 5500.0),
        hue_shift_amount=getattr(app, 'hue_shift_amount', 0.0),
        hue_shift_grid_mode=getattr(app, 'hue_shift_grid_mode', 0),
    )
