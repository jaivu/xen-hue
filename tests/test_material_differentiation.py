"""V1.3.1 Material Mixing Differentiation Test.

Two measurements:
1. Material vs no-material: Does material mixing produce visible change?
2. Cross-material: Can artist distinguish skin from metal from velvet from wax?

Thresholds:
- ΔOKLCH < 0.02: INVISIBLE (reject)
- ΔOKLCH 0.02-0.05: BARELY (weak)
- ΔOKLCH 0.05-0.10: USEFUL (acceptable)
- ΔOKLCH > 0.10: STRONG (clearly visible)
"""

import math
import sys
sys.path.insert(0, "/home/Jaivu/.var/app/org.kde.krita/data/krita/pykrita/xen_hue")

import importlib.util
_spec = importlib.util.spec_from_file_location(
    "mix_engine",
    "/home/Jaivu/.var/app/org.kde.krita/data/krita/pykrita/xen_hue/compute/mix_engine.py"
)
me = importlib.util.module_from_spec(_spec)
sys.modules["mix_engine"] = me
_spec.loader.exec_module(me)

from dataclasses import dataclass

@dataclass
class MP:
    roughness: float = 0.5
    metallic: float = 0.0
    subsurface_scattering: float = 0.0
    ao_factor: float = 1.0
    hue_shift_amount: float = 0.35
    hue_shift_warmth: float = -0.2
    shadow_chroma_compression: float = 1.0
    highlight_expansion: float = 1.0


MATERIALS = {
    "skin_light": MP(roughness=0.45, metallic=0.0, subsurface_scattering=0.55,
                     ao_factor=1.0, hue_shift_amount=0.45, hue_shift_warmth=-0.30,
                     shadow_chroma_compression=0.4, highlight_expansion=1.3),
    "silver": MP(roughness=0.10, metallic=1.0, subsurface_scattering=0.0,
                 ao_factor=1.0, hue_shift_amount=0.50, hue_shift_warmth=-0.40,
                 shadow_chroma_compression=0.6, highlight_expansion=1.4),
    "velvet": MP(roughness=0.75, metallic=0.0, subsurface_scattering=0.20,
                 ao_factor=0.95, hue_shift_amount=0.50, hue_shift_warmth=-0.45,
                 shadow_chroma_compression=0.5),
    "wax": MP(roughness=0.35, metallic=0.0, subsurface_scattering=0.75,
              ao_factor=1.0, hue_shift_amount=0.20, hue_shift_warmth=0.30,
              highlight_expansion=1.4),
}

COLORS = {
    "yellow": (1.0, 1.0, 0.0),
    "red":    (1.0, 0.0, 0.0),
    "blue":   (0.0, 0.0, 1.0),
    "orange": (1.0, 0.5, 0.0),
    "cyan":   (0.0, 1.0, 1.0),
    "purple": (0.5, 0.0, 0.5),
    "green":  (0.0, 1.0, 0.0),
    "magenta":(1.0, 0.0, 1.0),
}


def oklch_dist(a, b):
    dL = a[0] - b[0]
    a1 = a[2] * math.cos(a[1])
    b1 = a[2] * math.sin(a[1])
    a2 = b[2] * math.cos(b[1])
    b2 = b[2] * math.sin(b[1])
    return math.sqrt(dL**2 + (a2-a1)**2 + (b2-b1)**2)


def verdict(d):
    if d < 0.02: return "INVISIBLE"
    elif d < 0.05: return "BARELY"
    elif d < 0.10: return "USEFUL"
    else: return "STRONG"


COLOR_PAIRS = [
    ("yellow", "red"),
    ("blue", "orange"),
    ("purple", "yellow"),
    ("green", "magenta"),
]


def run():
    print("=" * 72)
    print("PART 1: MATERIAL vs NO-MATERIAL (does material mixing change the result?)")
    print("=" * 72)

    for mat_name, mat in MATERIALS.items():
        print(f"\n  {mat_name}:")
        for ca, cb in COLOR_PAIRS:
            a, b = COLORS[ca], COLORS[cb]
            deltas = []
            for i in range(11):
                r = i / 10.0
                no_mat = me.mix(a, b, r, me.MixMode.PERCEPTUAL)
                with_mat = me.mix_material(a, b, r, me.MixMode.PERCEPTUAL, mat)
                ok_no = me._rgb_to_oklch(*no_mat)
                ok_mat = me._rgb_to_oklch(*with_mat)
                deltas.append(oklch_dist(ok_no, ok_mat))
            mean_d = sum(deltas) / len(deltas)
            max_d = max(deltas)
            # Show at ratio=0.5 specifically
            mid_d = deltas[5]
            print(f"    {ca}↔{cb}: mean={mean_d:.4f} max={max_d:.4f} mid={mid_d:.4f}  [{verdict(mid_d)}]")

    print("\n" + "=" * 72)
    print("PART 2: CROSS-MATERIAL (can artist distinguish materials from each other?)")
    print("=" * 72)

    mat_names = list(MATERIALS.keys())
    for ca, cb in COLOR_PAIRS:
        a, b = COLORS[ca], COLORS[cb]
        print(f"\n  {ca}↔{cb}:")
        for r_val in [0.3, 0.5, 0.7]:
            results = {}
            for name, mat in MATERIALS.items():
                res = me.mix_material(a, b, r_val, me.MixMode.PERCEPTUAL, mat)
                results[name] = me._rgb_to_oklch(*res)
            pairs_d = []
            for i in range(len(mat_names)):
                for j in range(i+1, len(mat_names)):
                    d = oklch_dist(results[mat_names[i]], results[mat_names[j]])
                    pairs_d.append((mat_names[i], mat_names[j], d))
            pairs_d.sort(key=lambda x: -x[2])
            all_d = [d for _, _, d in pairs_d]
            min_d = min(all_d)
            print(f"    r={r_val:.1f}: max={pairs_d[0][2]:.4f} min={min_d:.4f} mean={sum(all_d)/len(all_d):.4f}  [{verdict(min_d)}]")


if __name__ == "__main__":
    run()
