#!/usr/bin/env python3
"""V3 Material Bias Validation — prove each effect creates perceptual distinction.

This script tests proposed material bias effects against real paint-mixing scenarios.
NO production code is modified. Validation only.
"""

import math
import sys
import os

# ── Color science helpers (self-contained, no kernel dependency) ──

def srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

def linear_to_srgb(c):
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1.0 / 2.4) - 0.055

def rgb_to_oklch(r, g, b):
    rl, gl, bl = srgb_to_linear(r), srgb_to_linear(g), srgb_to_linear(b)
    l_ = (0.4122214708 * rl + 0.5363325363 * gl + 0.0514459929 * bl) ** (1/3)
    m_ = (0.2119034982 * rl + 0.6806995451 * gl + 0.1073969566 * bl) ** (1/3)
    s_ = (0.0883024619 * rl + 0.2817188376 * gl + 0.6299787005 * bl) ** (1/3)
    L = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    b_ = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    h = math.atan2(b_, a)
    C = math.sqrt(a * a + b_ * b_)
    return L, C, h

def oklch_to_rgb(L, C, h):
    a = C * math.cos(h)
    b = C * math.sin(h)
    l_ = L + 0.3963377774 * a + 0.2158037573 * b
    m_ = L - 0.1055613458 * a - 0.0638541728 * b
    s_ = L - 0.0894841775 * a - 1.2914855480 * b
    l3, m3, s3 = l_**3, m_**3, s_**3
    r_lin = 4.0767416621*l3 - 3.3077115913*m3 + 0.2309699292*s3
    g_lin = -1.2684380046*l3 + 2.6097574011*m3 - 0.3413193965*s3
    b_lin = -0.0041960863*l3 - 0.7034186147*m3 + 1.7076147010*s3
    return (linear_to_srgb(max(0, min(1, r_lin))),
            linear_to_srgb(max(0, min(1, g_lin))),
            linear_to_srgb(max(0, min(1, b_lin))))

def lerp(a, b, t):
    return a + (b - a) * t

def hue_lerp(h1, h2, t):
    d = h2 - h1
    if d > math.pi: d -= 2 * math.pi
    elif d < -math.pi: d += 2 * math.pi
    return h1 + d * t

# ── ΔE2000 (simplified but accurate enough for validation) ──

def lab_to_xyz(L, a, b):
    fy = (L + 16) / 116
    fx = a / 500 + fy
    fz = fy - b / 200
    def f_inv(t):
        return t**3 if t**3 > 0.008856 else (t - 16/116) / 7.787
    return f_inv(fx) * 0.95047, f_inv(fy), f_inv(fz) * 1.08883

def xyz_to_lab(x, y, z):
    def f(t):
        return t**(1/3) if t > 0.008856 else 7.787 * t + 16/116
    fx, fy, fz = f(x / 0.95047), f(y), f(z / 1.08883)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)

def rgb_to_lab(r, g, b):
    rl, gl, bl = srgb_to_linear(r), srgb_to_linear(g), srgb_to_linear(b)
    x = 0.4124564 * rl + 0.3575761 * gl + 0.1804375 * bl
    y = 0.2126729 * rl + 0.7151522 * gl + 0.0721750 * bl
    z = 0.0193339 * rl + 0.1191920 * gl + 0.9503041 * bl
    return xyz_to_lab(x, y, z)

def delta_e_2000(lab1, lab2):
    L1, a1, b1 = lab1
    L2, a2, b2 = lab2
    kL, kC, kH = 1, 1, 1
    C1 = math.sqrt(a1**2 + b1**2)
    C2 = math.sqrt(a2**2 + b2**2)
    C_avg = (C1 + C2) / 2
    C_avg_7 = C_avg**7
    G = 0.5 * (1 - math.sqrt(C_avg_7 / (C_avg_7 + 25**7)))
    a1p = a1 * (1 + G)
    a2p = a2 * (1 + G)
    C1p = math.sqrt(a1p**2 + b1**2)
    C2p = math.sqrt(a2p**2 + b2**2)
    h1p = math.degrees(math.atan2(b1, a1p)) % 360
    h2p = math.degrees(math.atan2(b2, a2p)) % 360
    dLp = L2 - L1
    dCp = C2p - C1p
    if C1p * C2p == 0:
        dhp = 0
    elif abs(h2p - h1p) <= 180:
        dhp = h2p - h1p
    else:
        dhp = (h2p - h1p) - 360 if h2p > h1p else (h2p - h1p) + 360
    dHp = 2 * math.sqrt(C1p * C2p) * math.sin(math.radians(dhp / 2))
    Lp_avg = (L1 + L2) / 2
    Cp_avg = (C1p + C2p) / 2
    if C1p * C2p == 0:
        hp_avg = h1p + h2p
    elif abs(h1p - h2p) > 180:
        hp_avg = (h1p + h2p + 360) / 2
    else:
        hp_avg = (h1p + h2p) / 2
    T = 1 - 0.17 * math.cos(math.radians(hp_avg - 30)) + 0.24 * math.cos(math.radians(2 * hp_avg))
    SL = 1 + 0.015 * (Lp_avg - 50)**2 / math.sqrt(20 + (Lp_avg - 50)**2)
    SC = 1 + 0.045 * Cp_avg
    SH = 1 + 0.015 * Cp_avg * T
    Cp_avg_7 = Cp_avg**7
    RT = -2 * math.sqrt(Cp_avg_7 / (Cp_avg_7 + 25**7))
    RT *= math.sin(math.radians(60 * math.exp(-((hp_avg - 275) / 25)**2)))
    RT *= math.cos(math.radians(168 - 1.5 * hp_avg))
    return math.sqrt((dLp/(kL*SL))**2 + (dCp/(kC*SC))**2 + (dHp/(kH*SH))**2 + RT)


# ── Mix simulation (pigment-like subtractive via OKLCH) ──

def mix_pigment_sim(a, b, ratio=0.5):
    """Simulate subtractive mixing via OKLCH neutralization.
    Inputs: (r, g, b) in 0-255. Returns (r, g, b) in 0-255."""
    La, Ca, ha = rgb_to_oklch(a[0]/255.0, a[1]/255.0, a[2]/255.0)
    Lb, Cb, hb = rgb_to_oklch(b[0]/255.0, b[1]/255.0, b[2]/255.0)
    Lm = lerp(La, Lb, ratio)
    Cm = lerp(Ca, Cb, ratio) * (1.0 - 0.3 * abs(Ca - Cb) / max(Ca + Cb, 0.001))
    hm = hue_lerp(ha, hb, ratio)
    r, g, bl = oklch_to_rgb(Lm, Cm, hm)
    return (int(r * 255), int(g * 255), int(bl * 255))


# ── Material bias effects (proposed formulas) ──

def effect_chroma_retention(mixed, base, canvas, roughness):
    """Roughness → chroma retention. High roughness = less chroma."""
    Lm, Cm, hm = rgb_to_oklch(*[c/255.0 for c in mixed])
    Lb, Cb, hb = rgb_to_oklch(*[c/255.0 for c in base])
    retention = 1.0 - roughness * roughness * 0.8
    C_mod = lerp(0.02, Cm, retention)
    return tuple(int(c * 255) for c in oklch_to_rgb(Lm, C_mod, hm))

def effect_hue_preservation(mixed, base, canvas, metallic):
    """Metallic → hue preservation. High metal = base hue dominates."""
    Lm, Cm, hm = rgb_to_oklch(*[c/255.0 for c in mixed])
    Lb, Cb, hb = rgb_to_oklch(*[c/255.0 for c in base])
    strength = max(0.0, min(1.0, (metallic - 0.15) * 2.0))
    hm_mod = hue_lerp(hm, hb, strength)
    return tuple(int(c * 255) for c in oklch_to_rgb(Lm, Cm, hm_mod))

def effect_warm_transport(mixed, base, canvas, sss, warmth=-0.2):
    """SSS → warm color transport. High SSS = hue rotates warm."""
    Lm, Cm, hm = rgb_to_oklch(*[c/255.0 for c in mixed])
    shift = sss * warmth * math.pi
    return tuple(int(c * 255) for c in oklch_to_rgb(Lm, Cm, hm + shift))

def effect_ao_darkening(mixed, base, canvas, ao):
    """AO → darkening tendency. Low AO = darker result."""
    Lm, Cm, hm = rgb_to_oklch(*[c/255.0 for c in mixed])
    darkening = lerp(1.0, ao, 0.3)
    L_mod = Lm * darkening
    return tuple(int(c * 255) for c in oklch_to_rgb(L_mod, Cm, hm))


# ── Test data ──

COLOR_PAIRS = [
    ("red over green",     (220, 40, 40),    (40, 160, 60)),
    ("blue over orange",   (40, 80, 200),    (220, 140, 40)),
    ("yellow over purple", (240, 220, 40),   (120, 40, 160)),
    ("skin over shadow",   (210, 160, 130),  (80, 55, 45)),
    ("foliage over earth", (60, 140, 50),    (140, 100, 60)),
]

PARAM_VALUES = [0.0, 0.25, 0.50, 0.75, 1.0]

EFFECTS = [
    ("roughness → chroma retention",  effect_chroma_retention,  "roughness"),
    ("metallic → hue preservation",   effect_hue_preservation,  "metallic"),
    ("sss → warm transport",          effect_warm_transport,    "sss"),
    ("ao → darkening",                effect_ao_darkening,      "ao"),
]


def run_validation():
    print("=" * 72)
    print("V3 MATERIAL BIAS VALIDATION — Perceptual Impact Analysis")
    print("=" * 72)

    all_results = {}

    for effect_name, effect_fn, param_name in EFFECTS:
        print(f"\n{'─' * 72}")
        print(f"EFFECT: {effect_name}")
        print(f"{'─' * 72}")

        deltas = []
        param_impact = {p: [] for p in PARAM_VALUES}

        for pair_name, base_rgb, canvas_rgb in COLOR_PAIRS:
            baseline = mix_pigment_sim(base_rgb, canvas_rgb, 0.5)

            for param_val in PARAM_VALUES:
                if param_name == "roughness":
                    result = effect_fn(baseline, base_rgb, canvas_rgb, param_val)
                elif param_name == "metallic":
                    result = effect_fn(baseline, base_rgb, canvas_rgb, param_val)
                elif param_name == "sss":
                    result = effect_fn(baseline, base_rgb, canvas_rgb, param_val)
                elif param_name == "ao":
                    result = effect_fn(baseline, base_rgb, canvas_rgb, param_val)
                else:
                    result = baseline

                lab_base = rgb_to_lab(*[c/255.0 for c in baseline])
                lab_result = rgb_to_lab(*[c/255.0 for c in result])
                de = delta_e_2000(lab_base, lab_result)

                L1, C1, h1 = rgb_to_oklch(*[c/255.0 for c in baseline])
                L2, C2, h2 = rgb_to_oklch(*[c/255.0 for c in result])
                dL = abs(L2 - L1)
                dC = abs(C2 - C1)
                dh = abs(h2 - h1)
                if dh > math.pi:
                    dh = 2 * math.pi - dh

                deltas.append(de)
                param_impact[param_val].append(de)

                if param_val in (0.0, 0.5, 1.0):
                    print(f"  {pair_name:20s} {param_name}={param_val:.2f}  "
                          f"ΔE={de:5.2f}  ΔL={dL:.4f}  ΔC={dC:.4f}  ΔH={dh:.4f}  "
                          f"rgb={result}")

        # Summary for this effect
        min_d = min(deltas)
        avg_d = sum(deltas) / len(deltas)
        max_d = max(deltas)
        invisible_1 = sum(1 for d in deltas if d < 1.0)
        invisible_2 = sum(1 for d in deltas if d < 2.0)
        total = len(deltas)

        print(f"\n  SUMMARY:")
        print(f"    min ΔE = {min_d:.3f}")
        print(f"    avg ΔE = {avg_d:.3f}")
        print(f"    max ΔE = {max_d:.3f}")
        print(f"    < ΔE 1.0: {invisible_1}/{total} ({100*invisible_1/total:.0f}%)")
        print(f"    < ΔE 2.0: {invisible_2}/{total} ({100*invisible_2/total:.0f}%)")

        print(f"\n    PER-PARAM MEAN ΔE:")
        for pv in PARAM_VALUES:
            mean_de = sum(param_impact[pv]) / len(param_impact[pv])
            bar = "█" * int(mean_de * 2)
            print(f"      {param_name}={pv:.2f}:  ΔE={mean_de:5.2f}  {bar}")

        all_results[effect_name] = {
            "min": min_d, "avg": avg_d, "max": max_d,
            "invisible_1": invisible_1, "invisible_2": invisible_2,
            "total": total, "param_impact": param_impact,
        }

    # ── RANKING ──
    print(f"\n{'=' * 72}")
    print("EFFECT RANKING BY PERCEPTUAL IMPACT")
    print(f"{'=' * 72}")

    ranked = sorted(all_results.items(), key=lambda x: x[1]["avg"], reverse=True)

    for rank, (name, r) in enumerate(ranked, 1):
        verdict = "VISUALLY MEANINGFUL" if r["avg"] >= 2.0 else (
            "MARGINALLY VISIBLE" if r["avg"] >= 1.0 else "ARTISTICALLY INVISIBLE")
        print(f"\n  #{rank} {name}")
        print(f"       avg ΔE = {r['avg']:.3f}  max ΔE = {r['max']:.3f}")
        print(f"       verdict: {verdict}")
        if r["invisible_1"] > r["total"] * 0.5:
            print(f"       ⚠ >50% of combinations produce ΔE < 1.0 (invisible)")

    # ── RECOMMENDATIONS ──
    print(f"\n{'=' * 72}")
    print("RECOMMENDATIONS")
    print(f"{'=' * 72}")

    for name, r in ranked:
        if r["avg"] >= 2.0:
            print(f"  ✓ KEEP    {name} (avg ΔE={r['avg']:.2f} — artistically visible)")
        elif r["avg"] >= 1.0:
            print(f"  ~ TWEAK   {name} (avg ΔE={r['avg']:.2f} — needs stronger curve)")
        else:
            print(f"  ✗ REMOVE  {name} (avg ΔE={r['avg']:.2f} — invisible to artist)")

    print(f"\n{'=' * 72}")


if __name__ == "__main__":
    run_validation()
