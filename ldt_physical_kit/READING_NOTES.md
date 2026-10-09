# XEN-HUE READING NOTES (branch ldt-cube @3ce2388)
## Physical core (compute/color_kernel.py, compute/color_engine.py)
- light_radiance(base_rgb, key_rgb, key_i, amb_rgb, amb_i, kf, af, roughness, metallic, ao, spec_extra, key_gain, ior, tone_mode) -> sRGB
  linear space: diffuse = albedo*(key*kf*gain*key_i + amb*af*amb_i*ao_eff)*(1-metallic); spec via Schlick F0 (ior, metals tint by albedo); tonemap reinhard/reinhard_lum/aces.
  kf = key irradiance fraction (0..1) per step; af = ambient fraction. AO only on shadow side: ao_eff = 1-(1-ao)*(1-kf)^3.
  docstring: "shared by the 4-colour chips and value/physical-range pickers so they can never drift"
- bounce_radiance(base, ground_rgb, bounce_i, exposure, tone_mode): albedo * ground color * intensity
- kelvin_to_rgb(temp_k, tint) blackbody (Tanner Helland) -> key light colour. tint green/magenta.
- ColorEngine.get_current_color_mix(): Local(base) -> Key(illuminated: kf=1,af=1) -> Shadow(kf=0,af=1; +SSS, chroma-preserving lift to SHADOW_LIFT_FLOOR=0.55*Lbase, capped 0.8*bounceL, hue_shift) -> Bounce
  state inputs: main_light(color,intensity), ambient_light(color,intensity), ground_color, exposure_ev, ior, tonemap_mode, surface_roughness, metallic, subsurface_scattering, ao_factor, hue_shift_amount, hue_shift_warmth, bounce_intensity, shadow_chroma_compression, highlight_expansion
- base = state.active_local_srgb (chip > picked_srgb > current_color)
- Kernel units: rgb_to_oklch -> (L, hue_RAD, C) ORDER L,H,C ; oklch_to_rgb(L,C,hue_rad)? (check) ; gamut_max_chroma(L,h_rad)
## Physical Shading ramp (color_manager._update_physical_range, 7 steps)
- step_kf=[0,.15,.30,.50,.70,1.0,1.0(+spec_extra .6)], af=1; light_radiance(local,...) + SSS boost + atmospheric_perspective. Base= local (lo_rgb).
## Shading Ramp (compute/shading_ramp.py build_render_ramp / render_ramp_from_app(app, steps, to_p3, rim)) 12-16 steps
- t=0 shadow ->1 key-lit; light_radiance(kf=t, af=1); temp bias on shadows (t<.5): hue shift in OKLCH deg = _compute_temp_bias(temp_k, hue_shift_amount) max 15deg
  (<4500K warm light -> COOL shadows (-); >6500K cool light -> WARM shadows (+)); hue_shift_grid_mode 0 auto/1 sun warm->cool shadows(-15*amt)/2 neutral/3 moon (+15*amt)
  bounce lerp in penumbra .1<=t<.7 wb=(1-t-.1)*.35; rim t>.78; atmospheric perspective. app.light_temp_k, hue_shift_amount, hue_shift_grid_mode
- NOTE stray print() inside build_render_ramp atmos loop.
## Hue Shift Grid (color_manager.update_halftone_grid) 3 rows x 7 cols
- t=(1-cos(pi*col/6))/2; v = sh_v+(il_v-sh_v)*t (HSLuv V from Shadow chip to Illuminated chip); row0 sun: hue_shift_uv(local, 60*(2t-1)) ; row1 neutral: value_shift only; row2 moon: 60*(1-2t); sat boost .15 when .3<v<.7; neutral locals (s<NEUTRAL_CHROMA .12) only value shift.
## Lighting UI (color_manager ~620-740)
- LIGHT_PRESETS (icon,key_rgb,key_i,amb_rgb,amb_i,name,tag,temp_k,tint): Daylight 5500K key(1,.953,.881)@.70 amb(.723,.864,1)@.20; Overcast 6500; Moonlight 7000 key .18; Tungsten 2700 (1,.68,.39)@.60; studio: softbox,ring,fluor,led,spot,hmi
- sliders: key intensity, ambient intensity, bounce, Temp 2000-10000K + Tint -1..1 -> kelvin_to_rgb -> _apply_key_rgb; Exposure EV 0-6 (default 2.32, key_gain=2^EV); Depth (atmospheric) ; Tonemap reinhard/reinhard_lum/aces
- slot_light_temp_changed: app.light_temp_k=v; key_rgb=kelvin_to_rgb; _apply_key_rgb; _refresh_shading_ramp(force=True); _emit_lighting_changed()
## Hooks found
- ColorManager.lightingChanged = pyqtSignal(dict) (color_manager:252), emitted by _emit_lighting_changed() (2200) with temp_k,tint,exposure_ev,ambient_intensity,key_intensity,bounce_intensity,depth,ambient_color,bounce_color,key_color (QColor) -- NOBODY CONNECTS IT (cube not wired to lighting yet). dict lacks roughness/metallic/ao/ior/tonemap/sss/hue_shift_amount/grid_mode.
- state defaults: hue_shift_amount .35, hue_shift_warmth -0.2, grid_mode 0 auto/1 sun/2 neutral/3 moon, exposure 2.32, bounce .20, tint 0
- hue_journey_engine (Bucci): HueJourneyParams warm_cool_bias etc ; core/models.generate_warm_cool_variants (+-10deg hue)
- Hue Shift Grid uses lib_xen hue_shift_uv (Rust, HSLuv UV rotation) +-60deg; shading ramp uses OKLCH rotation max 15deg*amount
