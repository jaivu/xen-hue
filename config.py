"""All tunable parameters in one place."""
from dataclasses import dataclass
from typing import Tuple


@dataclass(frozen=True)
class Config:
    # --- color model (see model.py docstring) ---
    l_dark: float = 0.12        # OKLab L at the far-left of the cube
    l_light: float = 0.97       # OKLab L at the far-right of the cube
    # top face = temperature, at constant lightness. Fitted to the reference LDT cube (RMS dE 0.009):
    l_top: float = 0.65         # OKLab L of the whole top face
    top_warm_hue: float = 50.0  # hue the warm end mixes toward
    top_cool_hue: float = 255.0  # hue the cool end mixes toward
    top_mix_max: float = 0.40   # strength of the mix at the two ends of the top face
    top_mix_gamma: float = 0.80
    # --- hue ring ---
    ring_l: float = 0.75
    ring_c: float = 0.13
    ring_inner: float = 1.12    # x R
    ring_outer: float = 1.40    # x R
    # --- rendering ---
    preview_res: Tuple[int, int] = (48, 43)    # used while dragging the ring
    full_res: Tuple[int, int] = (112, 100)     # final quality (cube bbox is 1.12:1)
    show_edges: bool = True
    debug: bool = False
