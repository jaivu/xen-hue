"""All tunable parameters in one place."""
from dataclasses import dataclass
from typing import Tuple


@dataclass(frozen=True)
class Config:
    # --- color model (see model.py docstring) ---
    l_dark: float = 0.12        # OKLab L at the far-left of the cube
    l_light: float = 0.97       # OKLab L at the far-right of the cube
    warm_hue: float = 65.0      # OKLCH hue the "warm" side pulls toward
    cool_hue: float = 255.0     # OKLCH hue the "cool" side pulls toward
    temp_strength: float = 0.5  # 0 disables the temperature pull entirely
    # --- hue ring ---
    ring_l: float = 0.75
    ring_c: float = 0.13
    ring_inner: float = 1.08    # x R
    ring_outer: float = 1.25    # x R
    # --- rendering ---
    preview_res: Tuple[int, int] = (40, 46)    # used while dragging the ring
    full_res: Tuple[int, int] = (96, 111)      # final quality
    show_edges: bool = True
    debug: bool = False
