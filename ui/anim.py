"""
UI Animation Utilities — shared math for visual micro-interactions.

All functions are stateless. No timers, no state, no persistence.
Each caller owns its own timing and lifecycle.
"""

import math


def cubic_bezier(t, p1x, p1y, p2x, p2y):
    """Solve cubic bezier for x=t, return y. Newton's method."""
    if t <= 0:
        return 0
    if t >= 1:
        return 1
    x = t
    for _ in range(8):
        t2 = t * t
        t3 = t2 * t
        mt = 1 - t
        mt2 = mt * mt
        bx = 3 * mt2 * t * p1x + 3 * mt * t2 * p2x + t3
        bxd = 3 * mt2 * p1x + 6 * mt * t * (p2x - p1x) + 3 * t2 * (1 - p2x)
        if abs(bxd) < 1e-6:
            break
        t = t - (bx - x) / bxd
        t = max(0, min(1, t))
    mt = 1 - t
    return 3 * mt * mt * t * p1y + 3 * mt * t * t * p2y + t * t * t


def spring_step(current, target, dt, duration, threshold=0.001):
    """Move current toward target with cubic-bezier easing.

    Returns (new_value, is_done).
    """
    diff = target - current
    if abs(diff) < threshold:
        return target, True
    step = dt / duration
    eased = cubic_bezier(min(1.0, step * 4), 0.25, 0, 0, 1)
    return current + diff * eased, False


def linear_decay(value, dt, duration):
    """Decay value linearly toward zero.

    Returns (new_value, is_done).
    """
    new_val = value - dt / duration
    if new_val <= 0.0:
        return 0.0, True
    return new_val, False


def pulse_sine(elapsed_ms, period_ms):
    """Sinusoidal pulse: 0 → 1 → 0 over one period.

    Returns float in [0, 1].
    """
    return 0.5 * (1.0 + math.sin(2.0 * math.pi * elapsed_ms / period_ms))
