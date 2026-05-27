"""
Cluster Engine — groups local colors into OKLCH-based clusters.

Each cluster becomes a mini Hue Journey with its own anchor.
"""

import math
from dataclasses import dataclass, field
from typing import List, Optional, Tuple


def _to_lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _rgb_to_oklch(r: float, g: float, b: float) -> Tuple[float, float, float]:
    rl, gl, bl = _to_lin(r), _to_lin(g), _to_lin(b)
    l_ = (0.4122214708 * rl + 0.5363325363 * gl + 0.0514459929 * bl) ** (1 / 3)
    m_ = (0.2119034982 * rl + 0.6806995451 * gl + 0.1073969566 * bl) ** (1 / 3)
    s_ = (0.0883024619 * rl + 0.2817188376 * gl + 0.6299787005 * bl) ** (1 / 3)
    L = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    b_ok = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    hue = math.atan2(b_ok, a)
    chroma = math.sqrt(a * a + b_ok * b_ok)
    return L, chroma, hue


def _oklch_distance(
    L1: float, C1: float, h1: float,
    L2: float, C2: float, h2: float,
) -> float:
    """Weighted OKLCH distance. Hue wraps around 2pi."""
    dL = L1 - L2
    dC = C1 - C2
    dh = abs(h1 - h2)
    if dh > math.pi:
        dh = 2 * math.pi - dh
    return math.sqrt(dL * dL * 1.0 + dC * dC * 0.5 + dh * dh * 0.8)


@dataclass
class ColorCluster:
    colors: List  # list of ManagedColor
    oklch_values: List[Tuple[float, float, float]]
    centroid: Tuple[float, float, float]  # avg L, C, h
    anchor_idx: int  # index into colors closest to centroid
    name: str = ""


def _compute_centroid(oklch_list: List[Tuple[float, float, float]]) -> Tuple[float, float, float]:
    n = len(oklch_list)
    avg_L = sum(o[0] for o in oklch_list) / n
    avg_C = sum(o[1] for o in oklch_list) / n
    avg_h = sum(o[2] for o in oklch_list) / n
    return avg_L, avg_C, avg_h


def _closest_to_centroid(
    colors: list, oklch_list: List[Tuple[float, float, float]], centroid: Tuple[float, float, float]
) -> int:
    best_idx = 0
    best_dist = float("inf")
    for i, o in enumerate(oklch_list):
        d = _oklch_distance(o[0], o[1], o[2], centroid[0], centroid[1], centroid[2])
        if d < best_dist:
            best_dist = d
            best_idx = i
    return best_idx


def cluster_colors(
    local_colors: list,
    max_clusters: int = 4,
    min_clusters: int = 2,
) -> List[ColorCluster]:
    """
    Group local colors into clusters using hierarchical merging.
    
    Args:
        local_colors: list of LocalColorSlot objects (must have .color attribute)
        max_clusters: maximum number of clusters to produce
        min_clusters: minimum number of clusters
    
    Returns:
        List of ColorCluster objects
    """
    n = len(local_colors)
    if n == 0:
        return []
    if n <= min_clusters:
        # One cluster with everything
        oklch_list = [_managed_to_oklch(s) for s in local_colors]
        centroid = _compute_centroid(oklch_list)
        anchor = _closest_to_centroid(local_colors, oklch_list, centroid)
        return [ColorCluster(
            colors=[s.color for s in local_colors],
            oklch_values=oklch_list,
            centroid=centroid,
            anchor_idx=anchor,
            name="A",
        )]

    # Convert all to OKLCH
    oklch_data = []
    for slot in local_colors:
        r, g, b, a = _get_slot_rgba(slot)
        L, C, h = _rgb_to_oklch(r, g, b)
        oklch_data.append((L, C, h, slot))

    # Greedy hierarchical merging
    clusters = [[i] for i in range(n)]

    while len(clusters) > max_clusters:
        # Find closest pair of clusters
        best_pair = None
        best_dist = float("inf")
        for i in range(len(clusters)):
            for j in range(i + 1, len(clusters)):
                # Compute inter-cluster distance (average linkage)
                dist = 0.0
                count = 0
                for ci in clusters[i]:
                    for cj in clusters[j]:
                        L1, C1, h1, _ = oklch_data[ci]
                        L2, C2, h2, _ = oklch_data[cj]
                        dist += _oklch_distance(L1, C1, h1, L2, C2, h2)
                        count += 1
                avg_dist = dist / count
                if avg_dist < best_dist:
                    best_dist = avg_dist
                    best_pair = (i, j)

        if best_pair is None:
            break
        i, j = best_pair
        clusters[i].extend(clusters[j])
        clusters.pop(j)

    cluster_names = ["A", "B", "C", "D"]
    result = []
    for idx, cluster_indices in enumerate(clusters):
        slot_list = [oklch_data[i][3] for i in cluster_indices]
        oklch_list = [(oklch_data[i][0], oklch_data[i][1], oklch_data[i][2]) for i in cluster_indices]
        color_list = [slot.color for slot in slot_list]
        centroid = _compute_centroid(oklch_list)
        anchor = _closest_to_centroid(color_list, oklch_list, centroid)
        result.append(ColorCluster(
            colors=color_list,
            oklch_values=oklch_list,
            centroid=centroid,
            anchor_idx=anchor,
            name=cluster_names[idx] if idx < len(cluster_names) else f"Cluster {idx+1}",
        ))

    return result


def _get_slot_rgba(slot) -> Tuple[float, float, float, float]:
    """Extract (r, g, b, a) from a slot, falling back to raw_rgba if color is None."""
    if slot.color is not None:
        return _get_managed_color_comps(slot.color)
    if slot._raw_rgba is not None:
        return slot._raw_rgba
    return (0.5, 0.5, 0.5, 1.0)


def _get_managed_color_comps(managed):
    """Extract (r, g, b, a) from a ManagedColor."""
    return (managed.components()[0], managed.components()[1],
            managed.components()[2], managed.components()[3] if len(managed.components()) > 3 else 1.0)


def _managed_to_oklch(slot_or_managed) -> Tuple[float, float, float]:
    if hasattr(slot_or_managed, '_raw_rgba'):
        r, g, b, _ = _get_slot_rgba(slot_or_managed)
    else:
        r, g, b, _ = _get_managed_color_comps(slot_or_managed)
    return _rgb_to_oklch(r, g, b)
