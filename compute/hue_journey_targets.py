"""Zone target blending shared by the engine and Hue Journey panel.

Kept independent of the engine parameter schema so the panel also works when
Krita has an older lighting/material engine loaded.
"""
import math
from typing import List, Optional, Tuple


def _ease_cubic(t: float) -> float:
    return t * t * (3.0 - 2.0 * t) if 0.0 <= t <= 1.0 else t


def _interpolate_curve(keyframes: List[Tuple[float, float]], steps: int) -> List[float]:
    if not keyframes:
        return [0.0] * steps
    if len(keyframes) == 1:
        return [keyframes[0][1]] * steps

    keyframes = sorted(keyframes, key=lambda kv: kv[0])
    result = []
    for i in range(steps):
        t = i / (steps - 1) if steps > 1 else 0.0
        if t <= keyframes[0][0]:
            result.append(keyframes[0][1])
            continue
        if t >= keyframes[-1][0]:
            result.append(keyframes[-1][1])
            continue
        for j in range(len(keyframes) - 1):
            t0, v0 = keyframes[j]
            t1, v1 = keyframes[j + 1]
            if t0 <= t <= t1:
                local_t = _ease_cubic((t - t0) / (t1 - t0))
                result.append(v0 + (v1 - v0) * local_t)
                break
    return result


def apply_zone_targets(
    journey: List[Tuple[float, float, float]], *,
    highlight_target: Optional[Tuple[float, float, float]] = None,
    shadow_target: Optional[Tuple[float, float, float]] = None,
    bounce_target: Optional[Tuple[float, float, float]] = None,
    highlight_target_strength: float = 0.0,
    shadow_target_strength: float = 0.0,
    bounce_target_strength: float = 0.0,
    preserve_value: bool = True,
) -> List[Tuple[float, float, float]]:
    """Blend target colours in OKLab, avoiding undefined neutral hues and hue wrap.

    Influence vanishes at the anchor (t=.3). Deep shadow shares the shadow
    target. Preserve Value keeps the original journey's OKLab lightness;
    display conversion reduces chroma to fit sRGB rather than clipping RGB.
    """
    zones = (
        (highlight_target, highlight_target_strength,
         [(0.0, 1.0), (0.3, 0.0), (1.0, 0.0)]),
        (shadow_target, shadow_target_strength,
         [(0.0, 0.0), (0.3, 0.0), (0.7, 1.0), (0.9, 0.0), (1.0, 1.0)]),
        (bounce_target, bounce_target_strength,
         [(0.0, 0.0), (0.7, 0.0), (0.9, 1.0), (1.0, 0.0)]),
    )
    active = [(target, max(0.0, min(1.0, strength)),
               _interpolate_curve(keys, len(journey)))
              for target, strength, keys in zones
              if target is not None and strength > 0.0]
    if not active:
        return journey
    result = []
    for i, (L, C, h) in enumerate(journey):
        weights = [(target, strength * curve[i]) for target, strength, curve in active]
        total = sum(weight for _, weight in weights)
        if total == 0.0:
            result.append((L, C, h))
            continue
        a = C * math.cos(h) * (1.0 - total)
        b = C * math.sin(h) * (1.0 - total)
        target_L = L * (1.0 - total)
        for (Lt, Ct, ht), weight in weights:
            a += Ct * math.cos(ht) * weight
            b += Ct * math.sin(ht) * weight
            target_L += Lt * weight
        chroma = math.hypot(a, b)
        hue = math.atan2(b, a) if chroma > 1e-10 else h
        result.append((L if preserve_value else target_L, chroma, hue))
    return result
