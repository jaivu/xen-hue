#!/usr/bin/env python3
"""
Multi-Anchor ΔE Sweep — Xen-Hue Material System v3

Tests whether perceptual separation (ΔE₂₀₀₀) is stable across
different lighting anchors in the OKLCH space.

Anchors chosen to span the key dimensions:
  1. Neutral red (baseline) — L=0.50, C=0.25, h=25°
  2. Dark — L=0.15, C=0.20, h=25°
  3. Bright — L=0.85, C=0.15, h=25°
  4. Desaturated — L=0.50, C=0.05, h=25°
  5. Warm orange — L=0.60, C=0.20, h=55°
"""

import math
import sys
import os
import importlib.util

# ── Load modules ──────────────────────────────────────────────────────────────

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import types as _types
_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_pkg = _types.ModuleType("compute")
_pkg.__path__ = [os.path.join(_root, "compute")]
sys.modules["compute"] = _pkg
_spec_ck = importlib.util.spec_from_file_location(
    "compute.color_kernel", os.path.join(_root, "compute", "color_kernel.py"))
_ck = importlib.util.module_from_spec(_spec_ck)
sys.modules["compute.color_kernel"] = _ck
_spec_ck.loader.exec_module(_ck)

spec_hje = importlib.util.spec_from_file_location(
    "compute.hue_journey_engine", os.path.join(_root, "compute", "hue_journey_engine.py"))
hje = importlib.util.module_from_spec(spec_hje)
sys.modules["compute.hue_journey_engine"] = hje
spec_hje.loader.exec_module(hje)

spec_m = importlib.util.spec_from_file_location(
    'models', os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            'core', 'models.py'))
models = importlib.util.module_from_spec(spec_m)
spec_m.loader.exec_module(models)

MATERIAL_FLAT = models.MATERIAL_FLAT
MATERIAL_LIBRARY = models.MATERIAL_LIBRARY


# ── CIEDE2000 implementation ─────────────────────────────────────────────────

def oklch_to_lab(L, C, h):
    r, g, b = hje.oklch_to_srgb(L, C, h)
    def lin(v):
        v = max(0, min(1, v))
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    rl, gl, bl = lin(r), lin(g), lin(b)
    x = 0.4124564 * rl + 0.3575761 * gl + 0.1804375 * bl
    y = 0.2126729 * rl + 0.7151522 * gl + 0.0721750 * bl
    z = 0.0193339 * rl + 0.1191920 * gl + 0.9503041 * bl
    f = lambda t: t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116
    xn, yn, zn = 0.95047, 1.0, 1.08883
    return 116 * f(y / yn) - 16, 500 * (f(x / xn) - f(y / yn)), 200 * (f(y / yn) - f(z / zn))


def de2000(lab1, lab2):
    L1, a1, b1 = lab1
    L2, a2, b2 = lab2
    C1 = math.sqrt(a1 ** 2 + b1 ** 2)
    C2 = math.sqrt(a2 ** 2 + b2 ** 2)
    Cab = (C1 + C2) / 2
    Cab7 = Cab ** 7
    G = 0.5 * (1 - math.sqrt(Cab7 / (Cab7 + 25 ** 7)))
    a1p, a2p = a1 * (1 + G), a2 * (1 + G)
    C1p = math.sqrt(a1p ** 2 + b1 ** 2)
    C2p = math.sqrt(a2p ** 2 + b2 ** 2)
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
    T = (1 - 0.17 * math.cos(math.radians(hp - 30))
         + 0.24 * math.cos(math.radians(2 * hp))
         + 0.32 * math.cos(math.radians(3 * hp + 6))
         - 0.20 * math.cos(math.radians(4 * hp - 63)))
    SL = 1 + 0.015 * (Lp - 50) ** 2 / math.sqrt(20 + (Lp - 50) ** 2)
    SC = 1 + 0.045 * Cp
    SH = 1 + 0.015 * Cp * T
    Cp7 = Cp ** 7
    RT = (-math.sin(2 * math.radians(61 * math.sqrt(Cp7 / (Cp7 + 25 ** 7))))
          * math.sqrt(Cp7 / (Cp7 + 25 ** 7)))
    return math.sqrt((dLp / SL) ** 2 + (dCp / SC) ** 2 + (dHp / SH) ** 2
                     + RT * (dCp / SC) * (dHp / SH))


# ── Anchors ───────────────────────────────────────────────────────────────────

ANCHORS = {
    "baseline_red":   (0.50, 0.25, 25.0),
    "dark":           (0.15, 0.20, 25.0),
    "bright":         (0.85, 0.15, 25.0),
    "desaturated":    (0.50, 0.05, 25.0),
    "warm_orange":    (0.60, 0.20, 55.0),
}

ZONE_INDICES = {
    "Key": 0,
    "Midtone": 2,
    "Shadow": 11,
    "Bounce": 14,
    "Deep_Shadow": 15,
}


def get_pair_de(anchor, m1_key, m2_key):
    """Compute per-zone CIEDE2000 between two materials at a given anchor."""
    p1 = MATERIAL_FLAT[m1_key]
    p2 = MATERIAL_FLAT[m2_key]
    jp1 = hje.HueJourneyParams(
        roughness=p1.roughness, metallic=p1.metallic,
        subsurface_scattering=p1.subsurface_scattering,
        shadow_chroma_compression=p1.shadow_chroma_compression,
        highlight_expansion=p1.highlight_expansion,
        hue_shift_amount=p1.hue_shift_amount,
        warm_cool_bias=p1.hue_shift_warmth, steps=16)
    jp2 = hje.HueJourneyParams(
        roughness=p2.roughness, metallic=p2.metallic,
        subsurface_scattering=p2.subsurface_scattering,
        shadow_chroma_compression=p2.shadow_chroma_compression,
        highlight_expansion=p2.highlight_expansion,
        hue_shift_amount=p2.hue_shift_amount,
        warm_cool_bias=p2.hue_shift_warmth, steps=16)
    j1 = hje.generate_hue_journey(anchor, jp1)
    j2 = hje.generate_hue_journey(anchor, jp2)
    results = {}
    for zname, idx in ZONE_INDICES.items():
        lab1 = oklch_to_lab(*j1[idx])
        lab2 = oklch_to_lab(*j2[idx])
        results[zname] = de2000(lab1, lab2)
    return results


# ── Main sweep ────────────────────────────────────────────────────────────────

def main():
    mats = sorted(MATERIAL_FLAT.keys())
    cat_map = {}
    for cat, mats_list in MATERIAL_LIBRARY.items():
        for key, name, profile in mats_list:
            cat_map[key] = cat

    # Build all same-category pairs
    same_cat_pairs = []
    for i in range(len(mats)):
        for j in range(i + 1, len(mats)):
            if cat_map.get(mats[i]) == cat_map.get(mats[j]):
                same_cat_pairs.append((mats[i], mats[j]))

    # Also include a few representative cross-category pairs
    cross_pairs = [
        ("gold", "skin_light"),
        ("silver", "marble"),
        ("concrete", "sand"),
        ("mahogany", "velvet"),
        ("leaf", "wax"),
    ]

    all_pairs = same_cat_pairs + cross_pairs

    print("=" * 90)
    print("MULTI-ANCHOR ΔE2000 SWEEP — Xen-Hue Material System v3")
    print("=" * 90)
    print()
    print(f"Anchors tested: {len(ANCHORS)}")
    for name, (L, C, h) in ANCHORS.items():
        print(f"  {name:20s}  L={L:.2f}  C={C:.2f}  h={h:.1f}°")
    print()
    print(f"Material pairs tested: {len(all_pairs)} ({len(same_cat_pairs)} same-category + {len(cross_pairs)} cross-category)")
    print()

    # ── Phase 1: Per-anchor summary ──────────────────────────────────────────

    print("-" * 90)
    print("PHASE 1: PER-ANCHOR SUMMARY")
    print("-" * 90)
    print()

    anchor_stats = {}
    for anchor_name, anchor in ANCHORS.items():
        des = []
        below_jnd = 0
        for m1, m2 in all_pairs:
            zone_de = get_pair_de(anchor, m1, m2)
            avg = sum(zone_de.values()) / len(zone_de)
            des.append(avg)
            if avg < 1.0:
                below_jnd += 1
        vals = sorted(des)
        n = len(vals)
        stats = {
            "min": vals[0],
            "max": vals[-1],
            "mean": sum(vals) / n,
            "median": vals[n // 2],
            "p25": vals[n // 4],
            "p75": vals[3 * n // 4],
            "jnd_pct": 100 * (n - below_jnd) / n,
            "below_jnd": below_jnd,
        }
        anchor_stats[anchor_name] = stats
        print(f"  {anchor_name:20s}  min={stats['min']:.3f}  mean={stats['mean']:.3f}  "
              f"median={stats['median']:.3f}  max={stats['max']:.3f}  "
              f"JND≥1.0: {stats['jnd_pct']:.0f}% ({stats['below_jnd']} below)")

    print()

    # ── Phase 2: Stability analysis (baseline vs other anchors) ──────────────

    print("-" * 90)
    print("PHASE 2: STABILITY ANALYSIS (vs baseline_red)")
    print("-" * 90)
    print()

    baseline = ANCHORS["baseline_red"]
    baseline_pairs = {}
    for m1, m2 in all_pairs:
        zone_de = get_pair_de(baseline, m1, m2)
        baseline_pairs[(m1, m2)] = zone_de

    for anchor_name, anchor in ANCHORS.items():
        if anchor_name == "baseline_red":
            continue
        compressions = []
        inversions = []
        for m1, m2 in all_pairs:
            bl_avg = sum(baseline_pairs[(m1, m2)].values()) / len(ZONE_INDICES)
            anchor_zone = get_pair_de(anchor, m1, m2)
            an_avg = sum(anchor_zone.values()) / len(ZONE_INDICES)
            ratio = an_avg / bl_avg if bl_avg > 0.001 else 1.0
            compressions.append((m1, m2, bl_avg, an_avg, ratio))
            if ratio < 0.5:
                inversions.append((m1, m2, bl_avg, an_avg, ratio))

        ratios = [c[4] for c in compressions]
        mean_ratio = sum(ratios) / len(ratios)
        min_ratio = min(ratios)
        max_ratio = max(ratios)
        severe = [c for c in compressions if c[4] < 0.5]

        print(f"  {anchor_name:20s}  ratio mean={mean_ratio:.3f}  min={min_ratio:.3f}  max={max_ratio:.3f}  "
              f"severe(<0.5): {len(severe)}")
        if severe:
            for m1, m2, bl, an, ratio in sorted(severe, key=lambda x: x[4]):
                print(f"    ⚠ {m1:15s} vs {m2:15s}  baseline={bl:.3f}  anchor={an:.3f}  ratio={ratio:.3f}")

    print()

    # ── Phase 3: Worst-case pairs per anchor ─────────────────────────────────

    print("-" * 90)
    print("PHASE 3: WORST-CASE PAIRS PER ANCHOR")
    print("-" * 90)
    print()

    for anchor_name, anchor in ANCHORS.items():
        pair_des = []
        for m1, m2 in all_pairs:
            zone_de = get_pair_de(anchor, m1, m2)
            avg = sum(zone_de.values()) / len(ZONE_INDICES)
            pair_des.append((m1, m2, avg, zone_de))
        pair_des.sort(key=lambda x: x[2])

        cat1 = cat_map.get(pair_des[0][0], "?")
        cat2 = cat_map.get(pair_des[0][1], "?")
        same = "same" if cat1 == cat2 else "cross"
        print(f"  {anchor_name:20s}  weakest: {pair_des[0][0]:15s} vs {pair_des[0][1]:15s}  "
              f"ΔE={pair_des[0][2]:.3f}  [{same}]")

        # Check how many fall below JND
        below = [(m1, m2, d) for m1, m2, d, _ in pair_des if d < 1.0]
        if below:
            print(f"    below JND: {len(below)} pairs")
            for m1, m2, d in below[:5]:
                c1 = cat_map.get(m1, "?")
                c2 = cat_map.get(m2, "?")
                print(f"      {c1}:{m1} vs {c2}:{m2}  ΔE={d:.3f}")

    print()

    # ── Phase 4: Same-category stability ─────────────────────────────────────

    print("-" * 90)
    print("PHASE 4: SAME-CATEGORY PAIR STABILITY ACROSS ANCHORS")
    print("-" * 90)
    print()

    for m1, m2 in same_cat_pairs:
        cat = cat_map.get(m1, "?")
        anchor_des = {}
        for anchor_name, anchor in ANCHORS.items():
            zone_de = get_pair_de(anchor, m1, m2)
            avg = sum(zone_de.values()) / len(ZONE_INDICES)
            anchor_des[anchor_name] = avg
        vals = list(anchor_des.values())
        min_val = min(vals)
        max_val = max(vals)
        min_anchor = min(anchor_des, key=anchor_des.get)
        max_anchor = max(anchor_des, key=anchor_des.get)

        # Classify by JND compliance, not absolute span
        if min_val >= 1.0:
            stable = "JND-SAFE"
        elif min_val >= 0.5:
            stable = "BORDERLINE"
        else:
            stable = "BELOW-JND"

        baseline_val = anchor_des.get("baseline_red", 0)

        print(f"  {cat:8s}  {m1:15s} vs {m2:15s}  "
              f"baseline={baseline_val:.3f}  min={anchor_des[min_anchor]:.3f}({min_anchor})  "
              f"max={anchor_des[max_anchor]:.3f}({max_anchor})  [{stable}]")

    print()

    # ── Phase 5: Verdict ─────────────────────────────────────────────────────

    print("=" * 90)
    print("VERDICT")
    print("=" * 90)
    print()

    # Collect key metrics
    all_anchor_jnd = [anchor_stats[a]["jnd_pct"] for a in ANCHORS]
    min_jnd = min(all_anchor_jnd)
    max_jnd = max(all_anchor_jnd)

    print(f"  JND rate across anchors:     {min_jnd:.0f}% — {max_jnd:.0f}%")

    # Compute per-anchor same-category JND
    all_above_jnd = {}
    for anchor_name, anchor in ANCHORS.items():
        above = 0
        for m1, m2 in same_cat_pairs:
            zone_de = get_pair_de(anchor, m1, m2)
            avg = sum(zone_de.values()) / len(ZONE_INDICES)
            if avg >= 1.0:
                above += 1
        all_above_jnd[anchor_name] = 100 * above / len(same_cat_pairs)

    print(f"  Same-category JND by anchor:")
    for a, pct in all_above_jnd.items():
        print(f"    {a:20s}  {pct:.0f}%")

    # Check if any same-category pair drops below JND at any anchor
    same_cat_below_jnd = []
    for m1, m2 in same_cat_pairs:
        for anchor_name, anchor in ANCHORS.items():
            zone_de = get_pair_de(anchor, m1, m2)
            avg = sum(zone_de.values()) / len(ZONE_INDICES)
            if avg < 1.0:
                same_cat_below_jnd.append((m1, m2, anchor_name, avg))

    if same_cat_below_jnd:
        print(f"\n  Same-category pairs below JND at some anchor:")
        for m1, m2, anchor, de_val in same_cat_below_jnd:
            print(f"    {m1} vs {m2}  at {anchor}: ΔE={de_val:.3f}")
    print()

    # Determine pass/fail
    min_same_cat_jnd = min(all_above_jnd.values())

    if min_jnd >= 85 and min_same_cat_jnd >= 85:
        print("  ✅ PASS — System is stable across all tested anchors.")
        print("     JND rate ≥ 85% at every anchor.")
        print("     Same-category pairs remain distinguishable.")
    elif min_jnd >= 75 and min_same_cat_jnd >= 75:
        print("  ⚠️  MARGINAL — Adequate under most anchors.")
        print("     Some compression at edge anchors.")
        print("     Same-category pairs mostly distinguishable.")
    else:
        print("  ❌ FAIL — Significant ΔE collapse detected.")
        print("     System requires adjustment before multi-light use.")

    print()
    print("=" * 90)
    print("END OF SWEEP")
    print("=" * 90)


if __name__ == "__main__":
    main()
