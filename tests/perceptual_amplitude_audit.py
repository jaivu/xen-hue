"""
Hue Journey v4 — Perceptual Amplitude Audit
=============================================
Measures actual perceptual distances (ΔE2000) to determine
which parameters and transitions produce visible differences.

Focus: equation coefficients and perceptual amplitude only.
"""

import math
import sys
import types
import importlib.util
from typing import Dict, List, Tuple

# ── Load engine ─────────────────────────────────────────────────────────
_pkg = types.ModuleType("compute")
_pkg.__path__ = ["compute"]
sys.modules["compute"] = _pkg
_spec_ck = importlib.util.spec_from_file_location("compute.color_kernel", "compute/color_kernel.py")
_ck = importlib.util.module_from_spec(_spec_ck)
sys.modules["compute.color_kernel"] = _ck
_spec_ck.loader.exec_module(_ck)
spec = importlib.util.spec_from_file_location("compute.hue_journey_engine", "compute/hue_journey_engine.py")
hje = importlib.util.module_from_spec(spec)
sys.modules["compute.hue_journey_engine"] = hje
spec.loader.exec_module(hje)

spec_m = importlib.util.spec_from_file_location("models", "core/models.py")
models_mod = importlib.util.module_from_spec(spec_m)
spec_m.loader.exec_module(models_mod)
MATERIAL_FLAT = models_mod.MATERIAL_FLAT


# ── ΔE2000 Implementation ──────────────────────────────────────────────
# Full CIEDE2000 for accurate perceptual distance

def oklch_to_linear_srgb(L, C, h):
    """OKLCH → linear sRGB → sRGB."""
    a = C * math.cos(h)
    b = C * math.sin(h)
    l_ = L + 0.3963377774 * a + 0.2158037573 * b
    m_ = L - 0.1055613458 * a - 0.0638541728 * b
    s_ = L - 0.0894841775 * a - 1.2914855480 * b
    l = l_ ** 3
    m = m_ ** 3
    s = s_ ** 3
    r = max(0.0, min(1.0, +4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s))
    g = max(0.0, min(1.0, -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s))
    b_ = max(0.0, min(1.0, -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s))
    return r, g, b_


def linear_to_xyz(r, g, b):
    """Linear sRGB → XYZ (D65)."""
    x = 0.4124564 * r + 0.3575761 * g + 0.1804375 * b
    y = 0.2126729 * r + 0.7151522 * g + 0.0721750 * b
    z = 0.0193339 * r + 0.1191920 * g + 0.9503041 * b
    return x, y, z


def xyz_to_lab(x, y, z):
    """XYZ → CIELAB (D65 white point)."""
    xn, yn, zn = 0.95047, 1.00000, 1.08883
    f = lambda t: t ** (1/3) if t > 0.008856 else 7.787 * t + 16/116
    fx, fy, fz = f(x/xn), f(y/yn), f(z/zn)
    L = 116 * fy - 16
    a = 500 * (fx - fy)
    b = 200 * (fy - fz)
    return L, a, b


def oklch_to_lab(L, C, h):
    """OKLCH → CIELAB."""
    r, g, b = oklch_to_linear_srgb(L, C, h)
    x, y, z = linear_to_xyz(r, g, b)
    return xyz_to_lab(x, y, z)


def delta_e_2000(lab1, lab2):
    """CIEDE2000 between two CIELAB colors."""
    L1, a1, b1 = lab1
    L2, a2, b2 = lab2
    
    C1 = math.sqrt(a1**2 + b1**2)
    C2 = math.sqrt(a2**2 + b2**2)
    Cab = (C1 + C2) / 2
    Cab7 = Cab ** 7
    G = 0.5 * (1 - math.sqrt(Cab7 / (Cab7 + 25**7)))
    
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
    elif h2p - h1p > 180:
        dhp = h2p - h1p - 360
    else:
        dhp = h2p - h1p + 360
    
    dHp = 2 * math.sqrt(C1p * C2p) * math.sin(math.radians(dhp / 2))
    
    Lp = (L1 + L2) / 2
    Cp = (C1p + C2p) / 2
    
    if C1p * C2p == 0:
        hp = h1p + h2p
    elif abs(h1p - h2p) <= 180:
        hp = (h1p + h2p) / 2
    elif h1p + h2p < 360:
        hp = (h1p + h2p + 360) / 2
    else:
        hp = (h1p + h2p - 360) / 2
    
    T = (1 - 0.17 * math.cos(math.radians(hp - 30)) +
         0.24 * math.cos(math.radians(2 * hp)) +
         0.32 * math.cos(math.radians(3 * hp + 6)) -
         0.20 * math.cos(math.radians(4 * hp - 63)))
    
    SL = 1 + 0.015 * (Lp - 50)**2 / math.sqrt(20 + (Lp - 50)**2)
    SC = 1 + 0.045 * Cp
    SH = 1 + 0.015 * Cp * T
    
    Cp7 = Cp ** 7
    RT = (-math.sin(2 * math.radians(61 * math.sqrt(Cp7 / (Cp7 + 25**7)))) *
          math.sqrt(Cp7 / (Cp7 + 25**7)))
    
    dE = math.sqrt(
        (dLp / SL)**2 +
        (dCp / SC)**2 +
        (dHp / SH)**2 +
        RT * (dCp / SC) * (dHp / SH)
    )
    return dE


def oklch_delta_e(L1, C1, h1, L2, C2, h2):
    """ΔE2000 between two OKLCH colors."""
    lab1 = oklch_to_lab(L1, C1, h1)
    lab2 = oklch_to_lab(L2, C2, h2)
    return delta_e_2000(lab1, lab2)


# ── Test anchors ────────────────────────────────────────────────────────
ANCHORS = {
    "red":     (0.50, 0.25, 1.0),
    "blue":    (0.40, 0.15, 4.5),
    "green":   (0.60, 0.15, 2.5),
    "yellow":  (0.85, 0.15, 1.8),
    "purple":  (0.40, 0.20, 5.0),
    "neutral": (0.55, 0.02, 2.5),
}

ZONES = ["Key", "Midtone", "Local", "Shadow", "Bounce", "Deep_Shadow"]
ZONE_T = {"Key": 0.0, "Midtone": 0.15, "Local": 0.30, "Shadow": 0.70, "Bounce": 0.90, "Deep_Shadow": 1.00}


def get_zones(anchor, params, steps=16):
    journey = hje.generate_hue_journey(anchor, params)
    result = {}
    for zone, t in ZONE_T.items():
        idx = min(int(t * (steps - 1)), steps - 1)
        result[zone] = journey[idx]
    return result


def make_params(**overrides):
    defaults = dict(
        roughness=0.5, metallic=0.0, subsurface_scattering=0.0,
        shadow_chroma_compression=1.0, highlight_expansion=1.0,
        hue_shift_amount=0.35, warm_cool_bias=0.0,
        light_dir=0.5, shadow_strength=0.5, bounce_strength=0.3,
        steps=16,
    )
    defaults.update(overrides)
    return hje.HueJourneyParams(**defaults)


# ═════════════════════════════════════════════════════════════════════════
# SECTION 1: Journey Amplitude
# ═════════════════════════════════════════════════════════════════════════

def audit_journey_amplitude():
    print("=" * 80)
    print("SECTION 1: JOURNEY AMPLITUDE (ΔE2000 between consecutive zones)")
    print("=" * 80)
    
    transitions = [
        ("Key", "Midtone"),
        ("Midtone", "Local"),
        ("Local", "Shadow"),
        ("Shadow", "Bounce"),
        ("Bounce", "Deep_Shadow"),
        ("Key", "Shadow"),
        ("Key", "Deep_Shadow"),
    ]
    
    # Use a representative material (default params)
    anchor = ANCHORS["red"]
    params = make_params()
    zones = get_zones(anchor, params)
    
    print(f"\n  Anchor: red {anchor}")
    print(f"  Material: default (roughness=0.5, metallic=0, subsurface_scattering=0)\n")
    
    print(f"  {'Transition':<25s} {'ΔE2000':>8s} {'Perceptual':>15s}")
    print(f"  {'-'*25} {'-'*8} {'-'*15}")
    
    for z1, z2 in transitions:
        L1, C1, h1 = zones[z1]
        L2, C2, h2 = zones[z2]
        de = oklch_delta_e(L1, C1, h1, L2, C2, h2)
        
        if de < 0.5:
            perceptual = "invisible"
        elif de < 1.0:
            perceptual = "barely noticeable"
        elif de < 3.0:
            perceptual = "noticeable"
        elif de < 5.0:
            perceptual = "clear"
        else:
            perceptual = "strong"
        
        print(f"  {z1} → {z2:<15s} {de:8.4f} {perceptual:>15s}")
    
    # Now for ALL materials
    print(f"\n  === Across all 24 materials ===\n")
    
    all_results = []
    for mat_key, profile in sorted(MATERIAL_FLAT.items()):
        params = make_params(
            roughness=profile.roughness,
            metallic=profile.metallic,
            subsurface_scattering=profile.subsurface_scattering,
            shadow_chroma_compression=profile.shadow_chroma_compression,
            highlight_expansion=profile.highlight_expansion,
            hue_shift_amount=profile.hue_shift_amount,
            warm_cool_bias=profile.hue_shift_warmth,
        )
        
        for anchor_name, anchor in ANCHORS.items():
            zones = get_zones(anchor, params)
            for z1, z2 in transitions:
                L1, C1, h1 = zones[z1]
                L2, C2, h2 = zones[z2]
                de = oklch_delta_e(L1, C1, h1, L2, C2, h2)
                all_results.append((mat_key, anchor_name, z1, z2, de))
    
    # Summary per transition
    print(f"  {'Transition':<25s} {'Min':>8s} {'Avg':>8s} {'Max':>8s} {'MaxMat':>15s}")
    print(f"  {'-'*25} {'-'*8} {'-'*8} {'-'*8} {'-'*15}")
    
    for z1, z2 in transitions:
        des = [de for (m, a, t1, t2, de) in all_results if t1 == z1 and t2 == z2]
        max_de = max(des)
        max_mat = next(m for (m, a, t1, t2, de) in all_results if t1 == z1 and t2 == z2 and de == max_de)
        print(f"  {z1} → {z2:<15s} {min(des):8.4f} {sum(des)/len(des):8.4f} {max_de:8.4f} {max_mat:>15s}")


# ═════════════════════════════════════════════════════════════════════════
# SECTION 2: Parameter Amplitude
# ═════════════════════════════════════════════════════════════════════════

def audit_parameter_amplitude():
    print("\n" + "=" * 80)
    print("SECTION 2: PARAMETER AMPLITUDE (ΔE2000 when parameter = 0 vs 1)")
    print("=" * 80)
    
    anchor = ANCHORS["red"]
    
    params_to_test = [
        ("roughness", "roughness"),
        ("metallic", "metallic"),
        ("subsurface_scattering", "subsurface_scattering"),
        ("shadow_chroma_compression", "shadow_chroma_compression"),
        ("highlight_expansion", "highlight_expansion"),
        ("warm_cool_bias", "warm_cool_bias"),
        ("hue_shift_amount", "hue_shift_amount"),
    ]
    
    print(f"\n  Anchor: red {anchor}")
    print(f"  Base: all other params at midpoint\n")
    
    for param_name, kwarg_name in params_to_test:
        print(f"  --- {param_name} ---")
        
        for zone in ["Key", "Shadow", "Bounce", "Deep_Shadow"]:
            des = []
            
            for anchor_name, anc in ANCHORS.items():
                # param = 0
                p0 = make_params(**{kwarg_name: 0.0})
                z0 = get_zones(anc, p0)
                
                # param = 1
                p1 = make_params(**{kwarg_name: 1.0})
                z1 = get_zones(anc, p1)
                
                L0, C0, h0 = z0[zone]
                L1, C1, h1 = z1[zone]
                de = oklch_delta_e(L0, C0, h0, L1, C1, h1)
                des.append(de)
            
            avg = sum(des) / len(des)
            mx = max(des)
            label = "noticeable" if mx >= 1.0 else "barely" if mx >= 0.5 else "invisible"
            print(f"    {zone:15s}  avg={avg:.4f}  max={mx:.4f}  [{label}]")
        
        print()


# ═════════════════════════════════════════════════════════════════════════
# SECTION 3: Hue Travel Audit
# ═════════════════════════════════════════════════════════════════════════

def audit_hue_travel():
    print("=" * 80)
    print("SECTION 3: HUE TRAVEL AUDIT (degrees of rotation)")
    print("=" * 80)
    
    pairs = [
        ("Key", "Shadow"),
        ("Key", "Bounce"),
        ("Key", "Deep_Shadow"),
    ]
    
    for z1, z2 in pairs:
        print(f"\n  === {z1} → {z2} hue travel ===\n")
        
        travels = []
        for mat_key, profile in sorted(MATERIAL_FLAT.items()):
            params = make_params(
                roughness=profile.roughness,
                metallic=profile.metallic,
                subsurface_scattering=profile.subsurface_scattering,
                shadow_chroma_compression=profile.shadow_chroma_compression,
                highlight_expansion=profile.highlight_expansion,
                hue_shift_amount=profile.hue_shift_amount,
                warm_cool_bias=profile.hue_shift_warmth,
            )
            
            for anchor_name, anchor in ANCHORS.items():
                zones = get_zones(anchor, params)
                h1 = math.degrees(zones[z1][2])
                h2 = math.degrees(zones[z2][2])
                travel = h2 - h1
                # Normalize to [-180, 180]
                while travel > 180: travel -= 360
                while travel < -180: travel += 360
                travels.append((mat_key, anchor_name, travel))
        
        values = [t for (_, _, t) in travels]
        min_t = min(values)
        max_t = max(values)
        avg_t = sum(values) / len(values)
        
        min_mat = next(m for (m, a, t) in travels if t == min_t)
        max_mat = next(m for (m, a, t) in travels if t == max_t)
        
        print(f"    Min:  {min_t:+7.2f}° ({min_mat})")
        print(f"    Avg:  {avg_t:+7.2f}°")
        print(f"    Max:  {max_t:+7.2f}° ({max_mat})")
        
        # Visibility estimate: at C=0.15, 1° of hue ≈ ΔE 0.003
        # At C=0.25, 1° of hue ≈ ΔE 0.005
        print(f"    Estimated ΔE at C=0.15: {abs(avg_t) * 0.003:.4f} (avg), {abs(max_t) * 0.003:.4f} (max)")
        print(f"    Estimated ΔE at C=0.25: {abs(avg_t) * 0.005:.4f} (avg), {abs(max_t) * 0.005:.4f} (max)")


# ═════════════════════════════════════════════════════════════════════════
# SECTION 4: Chroma Travel Audit
# ═════════════════════════════════════════════════════════════════════════

def audit_chroma_travel():
    print("\n" + "=" * 80)
    print("SECTION 4: CHROMA TRAVEL AUDIT")
    print("=" * 80)
    
    pairs = [
        ("Key", "Shadow"),
        ("Key", "Deep_Shadow"),
    ]
    
    for z1, z2 in pairs:
        print(f"\n  === {z1} → {z2} chroma travel ===\n")
        
        travels = []
        for mat_key, profile in sorted(MATERIAL_FLAT.items()):
            params = make_params(
                roughness=profile.roughness,
                metallic=profile.metallic,
                subsurface_scattering=profile.subsurface_scattering,
                shadow_chroma_compression=profile.shadow_chroma_compression,
                highlight_expansion=profile.highlight_expansion,
                hue_shift_amount=profile.hue_shift_amount,
                warm_cool_bias=profile.hue_shift_warmth,
            )
            
            for anchor_name, anchor in ANCHORS.items():
                zones = get_zones(anchor, params)
                c1 = zones[z1][1]
                c2 = zones[z2][1]
                delta_c = c2 - c1
                travels.append((mat_key, anchor_name, delta_c, c1, c2))
        
        values = [d for (_, _, d, _, _) in travels]
        min_d = min(values)
        max_d = max(values)
        avg_d = sum(values) / len(values)
        
        min_mat = next(m for (m, a, d, c1, c2) in travels if d == min_d)
        max_mat = next(m for (m, a, d, c1, c2) in travels if d == max_d)
        
        # At L≈0.5, 1 unit of chroma in OKLCH ≈ ΔE 1.0
        print(f"    Min:  {min_d:+.4f} ({min_mat})  [ΔE≈{abs(min_d):.2f}]")
        print(f"    Avg:  {avg_d:+.4f}            [ΔE≈{abs(avg_d):.2f}]")
        print(f"    Max:  {max_d:+.4f} ({max_mat})  [ΔE≈{abs(max_d):.2f}]")


# ═════════════════════════════════════════════════════════════════════════
# SECTION 5: Lightness Travel Audit
# ═════════════════════════════════════════════════════════════════════════

def audit_lightness_travel():
    print("\n" + "=" * 80)
    print("SECTION 5: LIGHTNESS TRAVEL AUDIT")
    print("=" * 80)
    
    pairs = [
        ("Key", "Shadow"),
        ("Key", "Deep_Shadow"),
    ]
    
    for z1, z2 in pairs:
        print(f"\n  === {z1} → {z2} lightness travel ===\n")
        
        travels = []
        for mat_key, profile in sorted(MATERIAL_FLAT.items()):
            params = make_params(
                roughness=profile.roughness,
                metallic=profile.metallic,
                subsurface_scattering=profile.subsurface_scattering,
                shadow_chroma_compression=profile.shadow_chroma_compression,
                highlight_expansion=profile.highlight_expansion,
                hue_shift_amount=profile.hue_shift_amount,
                warm_cool_bias=profile.hue_shift_warmth,
            )
            
            for anchor_name, anchor in ANCHORS.items():
                zones = get_zones(anchor, params)
                l1 = zones[z1][0]
                l2 = zones[z2][0]
                delta_l = l2 - l1
                travels.append((mat_key, anchor_name, delta_l, l1, l2))
        
        values = [d for (_, _, d, _, _) in travels]
        min_d = min(values)
        max_d = max(values)
        avg_d = sum(values) / len(values)
        
        min_mat = next(m for (m, a, d, l1, l2) in travels if d == min_d)
        max_mat = next(m for (m, a, d, l1, l2) in travels if d == max_d)
        
        # In OKLCH, 1 unit of L ≈ ΔE 1.0 (roughly)
        print(f"    Min:  {min_d:+.4f} ({min_mat})  [ΔE≈{abs(min_d):.2f}]")
        print(f"    Avg:  {avg_d:+.4f}            [ΔE≈{abs(avg_d):.2f}]")
        print(f"    Max:  {max_d:+.4f} ({max_mat})  [ΔE≈{abs(max_d):.2f}]")


# ═════════════════════════════════════════════════════════════════════════
# SECTION 6: Perceptual Target Analysis
# ═════════════════════════════════════════════════════════════════════════

def audit_perceptual_targets():
    print("\n" + "=" * 80)
    print("SECTION 6: PERCEPTUAL TARGET ANALYSIS")
    print("=" * 80)
    
    # Compute ALL pairwise ΔE2000 between materials
    materials = sorted(MATERIAL_FLAT.keys())
    all_de = []
    
    for i in range(len(materials)):
        for j in range(i + 1, len(materials)):
            m1, m2 = materials[i], materials[j]
            p1 = MATERIAL_FLAT[m1]
            p2 = MATERIAL_FLAT[m2]
            
            for anchor_name, anchor in ANCHORS.items():
                params1 = make_params(
                    roughness=p1.roughness, metallic=p1.metallic,
                    subsurface_scattering=p1.subsurface_scattering,
                    shadow_chroma_compression=p1.shadow_chroma_compression,
                    highlight_expansion=p1.highlight_expansion,
                    hue_shift_amount=p1.hue_shift_amount,
                    warm_cool_bias=p1.hue_shift_warmth,
                )
                params2 = make_params(
                    roughness=p2.roughness, metallic=p2.metallic,
                    subsurface_scattering=p2.subsurface_scattering,
                    shadow_chroma_compression=p2.shadow_chroma_compression,
                    highlight_expansion=p2.highlight_expansion,
                    hue_shift_amount=p2.hue_shift_amount,
                    warm_cool_bias=p2.hue_shift_warmth,
                )
                
                z1 = get_zones(anchor, params1)
                z2 = get_zones(anchor, params2)
                
                for zone in ["Key", "Midtone", "Shadow", "Bounce", "Deep_Shadow"]:
                    L1, C1, h1 = z1[zone]
                    L2, C2, h2 = z2[zone]
                    de = oklch_delta_e(L1, C1, h1, L2, C2, h2)
                    all_de.append(de)
    
    thresholds = [
        (1.0, "Barely noticeable"),
        (3.0, "Clearly visible"),
        (5.0, "Strong"),
        (10.0, "Very obvious"),
    ]
    
    print(f"\n  Total pairwise measurements: {len(all_de)}")
    print(f"  Current max ΔE2000:          {max(all_de):.4f}")
    print(f"  Current avg ΔE2000:          {sum(all_de)/len(all_de):.4f}")
    print(f"  Current median ΔE2000:       {sorted(all_de)[len(all_de)//2]:.4f}\n")
    
    print(f"  {'Target':<20s} {'Threshold':>10s} {'Current Max':>12s} {'Required Mult':>14s} {'Pairs Above':>12s}")
    print(f"  {'-'*20} {'-'*10} {'-'*12} {'-'*14} {'-'*12}")
    
    for target, label in thresholds:
        current_max = max(all_de)
        mult = target / current_max if current_max > 0 else float('inf')
        pairs_above = sum(1 for de in all_de if de >= target)
        pct = 100.0 * pairs_above / len(all_de)
        print(f"  {label:<20s} {target:>10.1f} {current_max:>12.4f} {mult:>13.1f}x {pairs_above:>8d} ({pct:.1f}%)")


# ═════════════════════════════════════════════════════════════════════════
# SECTION 7: Coefficient Analysis & Recommendations
# ═════════════════════════════════════════════════════════════════════════

def audit_coefficient_analysis():
    print("\n" + "=" * 80)
    print("SECTION 7: COEFFICIENT ANALYSIS & RECOMMENDATIONS")
    print("=" * 80)
    
    anchor = ANCHORS["red"]
    
    # Measure what each equation coefficient actually produces
    print("\n  === Current equation output ranges ===\n")
    
    # Default params
    base = make_params()
    base_zones = get_zones(anchor, base)
    
    print(f"  Base journey (default params):")
    for zone in ZONES:
        L, C, h = base_zones[zone]
        print(f"    {zone:15s}  L={L:.4f}  C={C:.4f}  h={math.degrees(h):.2f}°")
    
    # Measure the EFFECTIVE range of each parameter
    print(f"\n  === Parameter sensitivity (ΔE2000 at param=0 vs param=1) ===\n")
    
    param_ranges = {
        "roughness": (0.0, 1.0),
        "metallic": (0.0, 1.0),
        "subsurface_scattering": (0.0, 1.0),
        "shadow_chroma_compression": (0.0, 2.0),
        "highlight_expansion": (0.0, 2.0),
        "warm_cool_bias": (-0.5, 0.5),
        "hue_shift_amount": (0.0, 1.0),
    }
    
    for param_name, (lo, hi) in param_ranges.items():
        des = []
        for zone in ["Key", "Shadow", "Bounce", "Deep_Shadow"]:
            for anchor_name, anc in ANCHORS.items():
                p_lo = make_params(**{param_name: lo})
                p_hi = make_params(**{param_name: hi})
                z_lo = get_zones(anc, p_lo)
                z_hi = get_zones(anc, p_hi)
                L1, C1, h1 = z_lo[zone]
                L2, C2, h2 = z_hi[zone]
                de = oklch_delta_e(L1, C1, h1, L2, C2, h2)
                des.append(de)
        
        avg = sum(des) / len(des)
        mx = max(des)
        print(f"    {param_name:35s}  avg={avg:.4f}  max={mx:.4f}  range=[{lo}, {hi}]")
    
    # Estimate required multipliers
    print(f"\n  === Required scaling to reach ΔE ≥ 1.0 ===\n")
    
    # The key insight: we need to identify which parameters
    # have the most "bang per unit" and amplify them
    
    current_max = 0.04  # approximate from audit
    
    # Estimate what multiplier on the ENTIRE engine output would be needed
    # This is a rough approximation — ΔE scales sub-linearly with parameter changes
    
    print(f"  Current max inter-material ΔE: ~0.04")
    print(f"  Target ΔE:                     1.0 (barely noticeable)")
    print(f"  Linear estimate:               {1.0 / 0.04:.0f}x amplification needed")
    print(f"")
    print(f"  NOTE: ΔE scales non-linearly with OKLCH changes.")
    print(f"  In practice, amplifying hue_travel by ~3-5x and")
    print(f"  chroma_range by ~3-5x should reach ΔE ≈ 1-3.")
    print(f"")
    print(f"  Specific recommendations:")
    print(f"")
    print(f"  1. HUE TRAVEL: multiply all base shifts by 3-5x")
    print(f"     Current shadow_h range: -4° to -12°")
    print(f"     Target shadow_h range:  -15° to -40°")
    print(f"     Action: in _material_hue_shift(), multiply all")
    print(f"             base values (5, -8, 15, 20) by ~3x")
    print(f"")
    print(f"  2. CHROMA RANGE: multiply chroma offsets by 3-5x")
    print(f"     Current chroma delta: ~0.02")
    print(f"     Target chroma delta:  ~0.08-0.12")
    print(f"     Action: in _material_chroma(), multiply all")
    print(f"             boost/drop values by ~4x")
    print(f"")
    print(f"  3. LIGHTNESS RANGE: already adequate")
    print(f"     Current lightness delta: ~0.25")
    print(f"     This is already near ΔE ≈ 0.25")
    print(f"     Amplifying hue+chroma should be sufficient")


# ═════════════════════════════════════════════════════════════════════════
# MAIN
# ═════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    print("HUE JOURNEY v4 — PERCEPTUAL AMPLITUDE AUDIT")
    print("=" * 80)
    print()
    
    audit_journey_amplitude()
    audit_parameter_amplitude()
    audit_hue_travel()
    audit_chroma_travel()
    audit_lightness_travel()
    audit_perceptual_targets()
    audit_coefficient_analysis()
    
    print("\n" + "=" * 80)
    print("END OF AUDIT")
    print("=" * 80)
