use pyo3::prelude::*;

mod color_ops;

/// A Python module implemented in Rust.
#[pymodule]
#[pyo3(name = "lib_xen")]
mod xen_lib {
    use super::*;
    use crate::color_ops::{blend_colors, blend_colors_pigment, FTuple, Hsv, Rgbf};
    use hsluv::{hsluv_to_rgb, rgb_to_hsluv};

    #[pyfunction()]
    fn clamp(val: f64, val_min: f64, val_max: f64) -> f64 {
        return f64::max(f64::min(val_max, val), val_min);
    }

    #[pyfunction]
    fn color_shift(rgb: FTuple, shift_s: f64, shift_v: f64) -> FTuple {
        let mut hsv: Hsv = Rgbf::from(rgb).into();
        let (_, s, v) = hsv.to_tuple();
        hsv.set(s + shift_s, v + shift_v);
        return Rgbf::from(hsv).into_tuple();
    }

    #[pyfunction]
    fn saturation_shift(rgb: FTuple, shift: f64) -> FTuple {
        let mut hsv: Hsv = Rgbf::from(rgb).into();
        let (_, _, v) = hsv.to_tuple();
        hsv.set(shift, v);
        return Rgbf::from(hsv).into_tuple();
    }

    #[pyfunction]
    fn saturation_shift_uv(rgb: FTuple, shift: f64) -> FTuple {
        let (r, g, b) = rgb;
        let (h, _, v) = rgb_to_hsluv(r, g, b);

        return hsluv_to_rgb(h, shift * 100.0, v);
    }

    #[pyfunction]
    fn value_shift(rgb: FTuple, shift: f64) -> FTuple {
        let mut hsv: Hsv = Rgbf::from(rgb).into();
        let (_, s, _) = hsv.to_tuple();
        hsv.set(s, shift);
        return Rgbf::from(hsv).into_tuple();
    }

    #[pyfunction]
    fn value_shift_uv(rgb: FTuple, shift: f64) -> FTuple {
        let (r, g, b) = rgb;
        let (h, s, _) = rgb_to_hsluv(r, g, b);

        return hsluv_to_rgb(h, s, shift * 100.0);
    }

    /// ⚡ FIX 2: Missing hue_shift_uv function implementation
    /// Shifts hue in HSLuv color space by given degrees.
    ///
    /// # Arguments
    /// * `rgb` - Input RGB color as (r, g, b) tuple (0.0-1.0 range)
    /// * `shift_degrees` - Hue shift in degrees (-180 to +180)
    ///   - Negative: shift toward cool colors (blue/cyan)
    ///   - Positive: shift toward warm colors (yellow/orange)
    ///
    /// # Returns
    /// Shifted RGB color as (r, g, b) tuple
    #[pyfunction]
    fn hue_shift_uv(rgb: FTuple, shift_degrees: f64) -> FTuple {
        let (r, g, b) = rgb;
        let (mut h, s, v) = rgb_to_hsluv(r, g, b);

        // shift_degrees is in degrees (e.g., -90 to +90 from app.py)
        h = (h + shift_degrees) % 360.0;
        if h < 0.0 {
            h += 360.0;
        }

        return hsluv_to_rgb(h, s, v);
    }

    #[pyfunction]
    fn relative_color_shift(rgb: FTuple, shift_s: f64, shift_v: f64) -> FTuple {
        let mut hsv: Hsv = Rgbf::from(rgb).into();
        let (_, s, v) = hsv.to_tuple();
        hsv.set(s - (shift_s * s), v - (shift_v * v));
        return Rgbf::from(hsv).into_tuple();
    }

    #[pyfunction]
    fn to_hsv(rgb: FTuple) -> FTuple {
        let (r, g, b) = rgb;
        let rgb = Rgbf::new(r, g, b);
        let hsv = Hsv::from(rgb);

        return hsv.to_tuple();
    }

    #[pyfunction]
    fn to_hsluv(rgb: FTuple) -> FTuple {
        let (r, g, b) = rgb;

        let (h, s, v) = rgb_to_hsluv(r, g, b);
        return (h / 360.0, s / 100.0, v / 100.0) as FTuple;
    }

    #[pyfunction]
    fn match_value(stable: FTuple, variable: FTuple) -> FTuple {
        let (r, g, b) = stable;
        let (_r, _g, _b) = variable;

        let (_, _, v) = rgb_to_hsluv(r, g, b);
        let (_h, _s, _) = rgb_to_hsluv(_r, _g, _b);
        let (_r, _g, _b) = hsluv_to_rgb(_h, _s, v);

        return (_r, _g, _b);
    }

    #[pyfunction]
    fn mix(a: FTuple, b: FTuple, t: f64) -> FTuple {
        return blend_colors(Rgbf::from(a), Rgbf::from(b), t).into_tuple();
    }

    /// Mix two colors using Kubelka-Munk pigment theory.
    /// Produces realistic paint-like mixing: blue + yellow = green, no muddy neutrals.
    #[pyfunction]
    fn mix_pigment(a: FTuple, b: FTuple, t: f64) -> FTuple {
        return blend_colors_pigment(Rgbf::from(a), Rgbf::from(b), t).into_tuple();
    }

    /// Generate a color gradient using Kubelka-Munk pigment mixing.
    /// Slider gradients will show realistic pigment transitions instead of muddy RGB blends.
    #[pyfunction]
    fn generate_color_gradient_pigment(a: FTuple, b: FTuple, patch_count: u16) -> Vec<FTuple> {
        let p = patch_count as f64;
        let f_patch_count = if p > 0.0f64 { p } else { 1.0f64 };

        let mut gradient = Vec::<FTuple>::with_capacity(patch_count.into());

        for i in 0..patch_count {
            let t = i as f64 / f_patch_count;
            gradient.push(
                blend_colors_pigment(Rgbf::from(a), Rgbf::from(b), t).into_tuple()
            );
        }

        return gradient;
    }

    /// ⚡ PERFORMANCE FIX #4: Batch color operations to reduce conversion overhead
    /// Instead of: RGB→HSV→RGB→HSV→RGB→HSV→RGB (4 conversions)
    /// Do: RGB→HSV (1 conversion) + adjustments + HSV→RGB
    /// 
    /// Applies hue shift + value shift + saturation shift in single pass
    #[pyfunction]
    fn apply_shadow_adjustments(
        rgb: FTuple,
        hue_shift_deg: f64,
        value_shift_amount: f64,
        saturation_shift_amount: f64,
    ) -> FTuple {
        let (r, g, b) = rgb;
        
        // Single HSLuv conversion
        let (mut h, mut s, mut v) = rgb_to_hsluv(r, g, b);
        
        // Apply all three adjustments to HSLuv components
        h = (h + hue_shift_deg) % 360.0;
        if h < 0.0 {
            h += 360.0;
        }
        
        // Saturation in HSLuv [0, 100]
        s = (s + saturation_shift_amount * 100.0).clamp(0.0, 100.0);
        
        // Value/Lightness in HSLuv [0, 100]
        v = (v + value_shift_amount * 100.0).clamp(0.0, 100.0);
        
        // Single conversion back to RGB
        return hsluv_to_rgb(h, s, v);
    }

    #[pyfunction]
    fn generate_color_gradient(a: FTuple, b: FTuple, patch_count: u16) -> Vec<FTuple> {
        let p = patch_count as f64;
        let f_patch_count = if p > 0.0f64 { p } else { 1.0f64 };

        let mut gradient = Vec::<FTuple>::with_capacity(patch_count.into());

        for i in 0..patch_count {
            let i = i as f64 / f_patch_count;

            let r = a.0 + (b.0 - a.0) * i;
            let g = a.1 + (b.1 - a.1) * i;
            let b = a.2 + (b.2 - a.2) * i;

            gradient.push((r, g, b) as FTuple);
        }

        return gradient;
    }

    #[cfg(test)]
    mod test {
        use super::*;
        use hsluv::rgb_to_hsluv;

        #[test]
        fn match_value_works() {
            let colors = vec![
                (
                    (176.0 / 255.0, 95.0 / 255.0, 110.0 / 255.0),
                    (50.0 / 255.0, 95.0 / 255.0, 110.0 / 255.0),
                ),
                (
                    (169.0 / 255.0, 133.0 / 255.0, 102.0 / 255.0),
                    (146.0 / 255.0, 144.0 / 255.0, 39.0 / 255.0),
                ),
                (
                    (146.0 / 255.0, 144.0 / 255.0, 39.0 / 255.0),
                    (168.0 / 255.0, 136.0 / 255.0, 46.0 / 255.0),
                ),
                (
                    (146.0 / 255.0, 144.0 / 255.0, 39.0 / 255.0),
                    (168.0 / 255.0, 136.0 / 255.0, 200.0 / 255.0),
                ),
            ];

            for (stable, variable) in colors {
                let (r, g, b) = stable;
                let (_r, _g, _b) = variable;

                let (h, s, v) = rgb_to_hsluv(r, g, b);
                let (res_r, res_g, res_b) = match_value(stable, variable);
                let (_h, _s, _v) = rgb_to_hsluv(res_r, res_g, res_b);

                let err = 0.0000001;
                assert!((v - _v).abs() < err);
                assert_ne!(h, _h);
                assert_ne!(s, _s);
            }
        }

        #[test]
        fn hue_shift_uv_works() {
            // Test basic hue shifting
            let red = (1.0, 0.0, 0.0);

            // Shift by 120° should give roughly green-ish
            let shifted = hue_shift_uv(red, 120.0);
            let (h, _, _) = rgb_to_hsluv(shifted.0, shifted.1, shifted.2);

            // Original red hue ~12°, shifted should be ~132°
            assert!((h - 132.0).abs() < 10.0);

            // Test negative shift
            let shifted_back = hue_shift_uv(red, -240.0);
            let (h2, _, _) = rgb_to_hsluv(shifted_back.0, shifted_back.1, shifted_back.2);

            // Should wrap around to similar hue
            assert!((h2 - h).abs() < 5.0);
        }
    }
}
