"""
Visual Distinctiveness Audit — Material Library v4
===================================================
Generates Hue Journey outputs for all materials using diverse test colors,
then computes perceptual distances, clustering, and confusion matrices.

Output: Pure data analysis of generated colors. No equation analysis.
"""

import math
import sys
import types
import importlib.util
from collections import defaultdict
from typing import Dict, List, Tuple

# ── Load engine and models ──────────────────────────────────────────────
_ENGINE_PATH = "compute/hue_journey_engine.py"
_MODELS_PATH = "core/models.py"

_pkg = types.ModuleType("compute")
_pkg.__path__ = ["compute"]
sys.modules["compute"] = _pkg
_spec_ck = importlib.util.spec_from_file_location("compute.color_kernel", "compute/color_kernel.py")
_ck = importlib.util.module_from_spec(_spec_ck)
sys.modules["compute.color_kernel"] = _ck
_spec_ck.loader.exec_module(_ck)

spec = importlib.util.spec_from_file_location("compute.hue_journey_engine", _ENGINE_PATH)
hje = importlib.util.module_from_spec(spec)
sys.modules["compute.hue_journey_engine"] = hje
spec.loader.exec_module(hje)

spec2 = importlib.util.spec_from_file_location("models", _MODELS_PATH)
models = importlib.util.module_from_spec(spec2)
spec2.loader.exec_module(models)


# ── Test anchor colors (OKLCH: L, C, h) ────────────────────────────────
ANCHORS = {
    "red":    (0.50, 0.25, 1.0),
    "blue":   (0.40, 0.15, 4.5),
    "green":  (0.60, 0.15, 2.5),
    "yellow": (0.85, 0.15, 1.8),
    "purple": (0.40, 0.20, 5.0),
    "neutral": (0.55, 0.02, 2.5),
}

# Journey zones with t-positions
ZONES = {
    "Key":          0.0,
    "Midtone":      0.15,
    "Local":        0.30,
    "Shadow":       0.70,
    "Bounce":       0.90,
    "Deep_Shadow":  1.00,
}


# ── OKLCH helpers ───────────────────────────────────────────────────────

def oklch_to_lab(L, C, h):
    """Convert OKLCH to CIELAB for DeltaE 2000."""
    a = C * math.cos(h)
    b = C * math.sin(h)
    return L, a, b


def delta_e_cie76_oklch(p1, p2):
    """Euclidean distance in OKLCH space (CIE76 approximation)."""
    L1, C1, h1 = p1
    L2, C2, h2 = p2
    dL = L1 - L2
    dC = C1 - C2
    # Hue difference: shortest arc on the circle
    dh = h1 - h2
    if dh > math.pi:
        dh -= 2 * math.pi
    elif dh < -math.pi:
        dh += 2 * math.pi
    # Weight hue by chroma (approximate perceptual weighting)
    Cm = (C1 + C2) / 2
    dH = 2 * Cm * math.sin(dh / 2)
    return math.sqrt(dL * dL + dC * dC + dH * dH)


def oklch_distance(p1, p2):
    """Pure OKLCH Euclidean (no hue weighting)."""
    L1, C1, h1 = p1
    L2, C2, h2 = p2
    dL = L1 - L2
    dC = C1 - C2
    dh = h1 - h2
    if dh > math.pi:
        dh -= 2 * math.pi
    elif dh < -math.pi:
        dh += 2 * math.pi
    return math.sqrt(dL * dL + dC * dC + dh * dh)


def journey_shape_vector(journey_values):
    """Convert 6-zone journey to a shape vector (normalized deltas).
    
    Shape = relative progression: how L/C/h change across zones.
    """
    if len(journey_values) < 2:
        return (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    
    L_vals = [v[0] for v in journey_values]
    C_vals = [v[1] for v in journey_values]
    h_vals = [v[2] for v in journey_values]
    
    # Shape = key deltas across the journey
    L_range = max(L_vals) - min(L_vals) if len(L_vals) > 1 else 0
    C_range = max(C_vals) - min(C_vals) if len(C_vals) > 1 else 0
    h_range = max(h_vals) - min(h_vals) if len(h_vals) > 1 else 0
    
    # Relative positions: fraction of total range at each zone
    L_spread = [(v - min(L_vals)) / (L_range + 1e-9) for v in L_vals]
    C_spread = [(v - min(C_vals)) / (C_range + 1e-9) for v in C_vals]
    h_spread = [(v - min(h_vals)) / (h_range + 1e-9) for v in h_vals]
    
    return tuple(L_spread + C_spread + h_spread)


def shape_distance(s1, s2):
    """Euclidean distance between two shape vectors."""
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(s1, s2)))


# ── Generate all journeys ───────────────────────────────────────────────

def get_zone_values(anchor, params, steps=16):
    """Generate journey and extract values at each zone t-position."""
    journey = hje.generate_hue_journey(anchor, params)
    result = {}
    for zone_name, t in ZONES.items():
        idx = min(int(t * (steps - 1)), steps - 1)
        result[zone_name] = journey[idx]
    return result


def compute_all_journeys():
    """Generate journeys for every material × every anchor."""
    all_data = {}
    for key, profile in models.MATERIAL_FLAT.items():
        all_data[key] = {}
        for anchor_name, anchor in ANCHORS.items():
            params = hje.HueJourneyParams(
                roughness=profile.roughness,
                metallic=profile.metallic,
                subsurface_scattering=profile.subsurface_scattering,
                shadow_chroma_compression=profile.shadow_chroma_compression,
                highlight_expansion=profile.highlight_expansion,
                hue_shift_amount=profile.hue_shift_amount,
                warm_cool_bias=profile.hue_shift_warmth,
                steps=16,
            )
            zones = get_zone_values(anchor, params)
            all_data[key][anchor_name] = zones
    return all_data


# ── Analysis functions ──────────────────────────────────────────────────

def compute_pairwise_distances(all_data):
    """Compute DeltaE and OKLCH distance between every material pair, averaged across anchors and non-anchor zones."""
    materials = sorted(all_data.keys())
    n = len(materials)
    de_matrix = [[0.0] * n for _ in range(n)]
    oklch_matrix = [[0.0] * n for _ in range(n)]
    
    # Exclude "Local" (anchor) from average — it's identical for all materials
    active_zones = [z for z in ZONES if z != "Local"]
    
    for i in range(n):
        for j in range(i + 1, n):
            k1, k2 = materials[i], materials[j]
            total_de = 0.0
            total_oklch = 0.0
            count = 0
            
            for anchor_name in ANCHORS:
                z1 = all_data[k1][anchor_name]
                z2 = all_data[k2][anchor_name]
                for zone in active_zones:
                    p1 = z1[zone]
                    p2 = z2[zone]
                    total_de += delta_e_cie76_oklch(p1, p2)
                    total_oklch += oklch_distance(p1, p2)
                    count += 1
            
            avg_de = total_de / count
            avg_oklch = total_oklch / count
            de_matrix[i][j] = avg_de
            de_matrix[j][i] = avg_de
            oklch_matrix[i][j] = avg_oklch
            oklch_matrix[j][i] = avg_oklch
    
    return materials, de_matrix, oklch_matrix


def compute_zone_specific_distances(all_data):
    """Compute per-zone DeltaE between every material pair."""
    materials = sorted(all_data.keys())
    zone_distances = {}
    
    for zone in ZONES:
        n = len(materials)
        matrix = [[0.0] * n for _ in range(n)]
        
        for i in range(n):
            for j in range(i + 1, n):
                k1, k2 = materials[i], materials[j]
                total = 0.0
                count = 0
                for anchor_name in ANCHORS:
                    p1 = all_data[k1][anchor_name][zone]
                    p2 = all_data[k2][anchor_name][zone]
                    total += delta_e_cie76_oklch(p1, p2)
                    count += 1
                avg = total / count
                matrix[i][j] = avg
                matrix[j][i] = avg
        
        zone_distances[zone] = (materials, matrix)
    
    return zone_distances


def compute_shape_distances(all_data):
    """Compute journey shape similarity between materials (averaged across anchors)."""
    materials = sorted(all_data.keys())
    n = len(materials)
    
    # Compute average shape vector per material
    shape_vectors = {}
    for key in materials:
        all_shapes = []
        for anchor_name in ANCHORS:
            zones = all_data[key][anchor_name]
            ordered = [zones[z] for z in ["Key", "Midtone", "Local", "Shadow", "Bounce", "Deep_Shadow"]]
            all_shapes.append(journey_shape_vector(ordered))
        # Average shape vector
        avg = tuple(sum(s[i] for s in all_shapes) / len(all_shapes) 
                    for i in range(len(all_shapes[0])))
        shape_vectors[key] = avg
    
    # Pairwise shape distances
    matrix = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            d = shape_distance(shape_vectors[materials[i]], shape_vectors[materials[j]])
            matrix[i][j] = d
            matrix[j][i] = d
    
    return materials, matrix, shape_vectors


def confusion_matrix(materials, de_matrix, thresholds):
    """Build confusion matrices at multiple DeltaE thresholds."""
    n = len(materials)
    results = {}
    
    for threshold in thresholds:
        confused = []
        total_pairs = 0
        confused_pairs = 0
        
        for i in range(n):
            for j in range(i + 1, n):
                total_pairs += 1
                if de_matrix[i][j] < threshold:
                    confused_pairs += 1
                    confused.append((materials[i], materials[j], de_matrix[i][j]))
        
        confused.sort(key=lambda x: x[2])
        results[threshold] = {
            "confused_pairs": confused,
            "total_pairs": total_pairs,
            "confused_count": confused_pairs,
            "confused_pct": 100.0 * confused_pairs / total_pairs if total_pairs > 0 else 0,
        }
    
    return results


def cluster_by_shape(materials, shape_matrix, distance_threshold):
    """Simple agglomerative clustering by shape distance."""
    n = len(materials)
    # Start with each material as its own cluster
    clusters = [[i] for i in range(n)]
    
    def cluster_distance(c1, c2):
        """Average linkage distance between clusters."""
        total = 0.0
        count = 0
        for i in c1:
            for j in c2:
                if i != j:
                    total += shape_matrix[i][j]
                    count += 1
        return total / count if count > 0 else 0.0
    
    while len(clusters) > 1:
        # Find closest pair of clusters
        best_dist = float('inf')
        best_pair = (0, 1)
        for i in range(len(clusters)):
            for j in range(i + 1, len(clusters)):
                d = cluster_distance(clusters[i], clusters[j])
                if d < best_dist:
                    best_dist = d
                    best_pair = (i, j)
        
        if best_dist > distance_threshold:
            break
        
        # Merge
        i, j = best_pair
        clusters[i] = clusters[i] + clusters[j]
        clusters.pop(j)
    
    return [[materials[idx] for idx in c] for c in clusters]


def category_analysis(materials, de_matrix):
    """Analyze within-category vs between-category distinctiveness."""
    # Map material to category
    mat_to_cat = {}
    for cat, mats in models.MATERIAL_LIBRARY.items():
        for key, name, profile in mats:
            mat_to_cat[key] = cat
    
    n = len(materials)
    within_dists = defaultdict(list)
    between_dists = defaultdict(list)
    
    for i in range(n):
        for j in range(i + 1, n):
            k1, k2 = materials[i], materials[j]
            cat1 = mat_to_cat.get(k1, "?")
            cat2 = mat_to_cat.get(k2, "?")
            
            if cat1 == cat2:
                within_dists[cat1].append(de_matrix[i][j])
            else:
                pair_key = tuple(sorted([cat1, cat2]))
                between_dists[pair_key].append(de_matrix[i][j])
    
    return within_dists, between_dists


# ── Main audit ──────────────────────────────────────────────────────────

def run_audit():
    print("=" * 80)
    print("VISUAL DISTINCTIVENESS AUDIT — Material Library v4 (24 Presets)")
    print("=" * 80)
    print()
    
    # Step 1: Generate all journeys
    print("Generating journeys for 24 materials × 6 anchors × 6 zones...")
    all_data = compute_all_journeys()
    print(f"  Generated {24 * 6 * 6} zone values.\n")
    
    # Step 2: Pairwise distances
    print("Computing pairwise DeltaE distances...")
    materials, de_matrix, oklch_matrix = compute_pairwise_distances(all_data)
    
    # Step 3: Zone-specific distances
    print("Computing zone-specific distances...")
    zone_dists = compute_zone_specific_distances(all_data)
    
    # Step 4: Shape distances
    print("Computing journey shape distances...")
    shape_mats, shape_matrix, shape_vectors = compute_shape_distances(all_data)
    
    # ── REPORT ──────────────────────────────────────────────────────────
    print()
    print("=" * 80)
    print("1. PAIRWISE DELTA-E DISTANCE MATRIX (averaged across anchors & zones)")
    print("=" * 80)
    print()
    
    # Print compact matrix
    n = len(materials)
    # Header
    abbrevs = {k: k[:6] for k in materials}
    header = "          " + " ".join(f"{abbrevs[m]:>7s}" for m in materials)
    print(header)
    for i, m in enumerate(materials):
        row = f"{abbrevs[m]:>9s}"
        for j in range(n):
            if i == j:
                row += "     -  "
            else:
                row += f"  {de_matrix[i][j]:5.2f}"
        print(row)
    
    # ── Confusion matrices ──────────────────────────────────────────────
    print()
    print("=" * 80)
    print("2. VISUAL CONFUSION MATRIX")
    print("=" * 80)
    
    thresholds = [0.005, 0.01, 0.015, 0.02, 0.03]
    confusions = confusion_matrix(materials, de_matrix, thresholds)
    
    for t in thresholds:
        c = confusions[t]
        print(f"\n--- Threshold ΔE < {t} ---")
        print(f"  Confused pairs: {c['confused_count']}/{c['total_pairs']} ({c['confused_pct']:.1f}%)")
        if c['confused_pairs']:
            for k1, k2, de in c['confused_pairs']:
                cat1 = next((cat for cat, mats in models.MATERIAL_LIBRARY.items() 
                            if any(m[0] == k1 for m in mats)), "?")
                cat2 = next((cat for cat, mats in models.MATERIAL_LIBRARY.items() 
                            if any(m[0] == k2 for m in mats)), "?")
                same = "SAME" if cat1 == cat2 else "XCAT"
                print(f"    {k1:15s} ({cat1:8s}) ↔ {k2:15s} ({cat2:8s})  ΔE={de:.3f}  [{same}]")
    
    # ── Zone-specific analysis ──────────────────────────────────────────
    print()
    print("=" * 80)
    print("3. ZONE-SPECIFIC DELTA-E (which zones separate materials most?)")
    print("=" * 80)
    
    for zone in ["Key", "Midtone", "Local", "Shadow", "Bounce", "Deep_Shadow"]:
        zone_mats, zone_mat = zone_dists[zone]
        # Compute average distance and confusion count
        total = 0.0
        count = 0
        confused_1 = 0
        confused_2 = 0
        n = len(zone_mats)
        for i in range(n):
            for j in range(i + 1, n):
                total += zone_mat[i][j]
                count += 1
                if zone_mat[i][j] < 1.0:
                    confused_1 += 1
                if zone_mat[i][j] < 2.0:
                    confused_2 += 1
        
        avg = total / count if count > 0 else 0
        print(f"\n  {zone:14s}  avg ΔE={avg:.3f}  confused@1.0: {confused_1}/{count} ({100*confused_1/count:.0f}%)  confused@2.0: {confused_2}/{count} ({100*confused_2/count:.0f}%)")
    
    # ── Journey shape clustering ────────────────────────────────────────
    print()
    print("=" * 80)
    print("4. JOURNEY SHAPE CLUSTERING")
    print("=" * 80)
    
    # Cluster at multiple thresholds
    for dist_thresh in [0.1, 0.2, 0.3, 0.5]:
        clusters = cluster_by_shape(materials, shape_matrix, dist_thresh)
        print(f"\n--- Shape distance threshold: {dist_thresh} ({len(clusters)} clusters) ---")
        for ci, cluster in enumerate(clusters):
            if len(cluster) > 1:
                # Show intra-cluster max distance
                max_d = 0.0
                for i in range(len(cluster)):
                    for j in range(i + 1, len(cluster)):
                        mi = materials.index(cluster[i])
                        mj = materials.index(cluster[j])
                        if shape_matrix[mi][mj] > max_d:
                            max_d = shape_matrix[mi][mj]
                print(f"  Cluster {ci+1} ({len(cluster)} items, max_d={max_d:.3f}): {cluster}")
            else:
                print(f"  Cluster {ci+1} (singleton): {cluster}")
    
    # ── Category analysis ───────────────────────────────────────────────
    print()
    print("=" * 80)
    print("5. CATEGORY SEPARATION ANALYSIS")
    print("=" * 80)
    
    within_dists, between_dists = category_analysis(materials, de_matrix)
    
    print("\n  Within-category average ΔE:")
    for cat in sorted(within_dists.keys()):
        dists = within_dists[cat]
        avg = sum(dists) / len(dists) if dists else 0
        mx = max(dists) if dists else 0
        mn = min(dists) if dists else 0
        print(f"    {cat:10s}  avg={avg:.3f}  min={mn:.3f}  max={mx:.3f}  pairs={len(dists)}")
    
    # Find most/least separated category pairs
    print("\n  Between-category separation (sorted by avg ΔE):")
    cat_pairs = []
    for pair_key, dists in between_dists.items():
        avg = sum(dists) / len(dists)
        cat_pairs.append((pair_key[0], pair_key[1], avg, len(dists)))
    cat_pairs.sort(key=lambda x: x[2])
    
    print("    MOST CONFUSED (lowest ΔE):")
    for c1, c2, avg, cnt in cat_pairs[:5]:
        print(f"      {c1:10s} ↔ {c2:10s}  avg ΔE={avg:.3f}  (n={cnt})")
    
    print("    MOST DISTINCT (highest ΔE):")
    for c1, c2, avg, cnt in cat_pairs[-5:]:
        print(f"      {c1:10s} ↔ {c2:10s}  avg ΔE={avg:.3f}  (n={cnt})")
    
    # ── Distinctiveness ranking ─────────────────────────────────────────
    print()
    print("=" * 80)
    print("6. MATERIAL DISTINCTIVENESS RANKING")
    print("=" * 80)
    
    # For each material, compute average distance to its nearest neighbor
    mat_to_cat = {}
    for cat, mats in models.MATERIAL_LIBRARY.items():
        for key, name, profile in mats:
            mat_to_cat[key] = cat
    
    rankings = []
    for i, m in enumerate(materials):
        min_dist = float('inf')
        nearest = ""
        for j, m2 in enumerate(materials):
            if i != j and de_matrix[i][j] < min_dist:
                min_dist = de_matrix[i][j]
                nearest = m2
        
        # Average distance to all others
        avg_dist = sum(de_matrix[i][j] for j in range(n) if j != i) / (n - 1)
        
        rankings.append((m, mat_to_cat.get(m, "?"), min_dist, nearest, avg_dist))
    
    rankings.sort(key=lambda x: x[2])  # Sort by nearest-neighbor distance
    
    print("\n  Most confused (nearest neighbor distance):")
    print(f"  {'Material':15s} {'Category':10s} {'Min ΔE':>8s} {'Nearest':15s} {'Avg ΔE':>8s}")
    for m, cat, mn, nearest, avg in rankings[:10]:
        print(f"  {m:15s} {cat:10s} {mn:8.3f} {nearest:15s} {avg:8.3f}")
    
    print("\n  Most distinct:")
    print(f"  {'Material':15s} {'Category':10s} {'Min ΔE':>8s} {'Nearest':15s} {'Avg ΔE':>8s}")
    for m, cat, mn, nearest, avg in rankings[-10:]:
        print(f"  {m:15s} {cat:10s} {mn:8.3f} {nearest:15s} {avg:8.3f}")
    
    # ── Summary ─────────────────────────────────────────────────────────
    print()
    print("=" * 80)
    print("7. SUMMARY")
    print("=" * 80)
    
    # Count visually distinct materials at various thresholds
    for t in [0.005, 0.01, 0.015, 0.02, 0.03]:
        c = confusions[t]
        distinct = n - 0  # Start with all distinct
        # Merge confused pairs
        parent = list(range(n))
        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x
        def union(x, y):
            px, py = find(x), find(y)
            if px != py:
                parent[px] = py
        
        for k1, k2, de in c['confused_pairs']:
            i = materials.index(k1)
            j = materials.index(k2)
            union(i, j)
        
        clusters_set = set(find(i) for i in range(n))
        n_clusters = len(clusters_set)
        
        print(f"\n  At ΔE < {t}: {n_clusters} visually distinct behaviors out of {n} presets")
        print(f"    ({c['confused_count']} confused pairs, {c['confused_pct']:.1f}% of all pairs)")
    
    # Which categories are clean?
    print("\n  Category distinctiveness (within-category avg ΔE):")
    for cat in sorted(within_dists.keys()):
        dists = within_dists[cat]
        avg = sum(dists) / len(dists) if dists else 0
        status = "UNIQUE" if avg > 0.03 else "DISTINCT" if avg > 0.02 else "SIMILAR" if avg > 0.01 else "CONFUSED"
        count = len(models.MATERIAL_LIBRARY.get(cat, []))
        print(f"    {cat:10s} ({count} presets)  avg ΔE={avg:.3f}  → {status}")
    
    print()
    print("=" * 80)
    print("END OF AUDIT")
    print("=" * 80)


if __name__ == "__main__":
    run_audit()
