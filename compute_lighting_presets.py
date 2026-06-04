#!/usr/bin/env python3
"""Compute scientifically accurate lighting preset values from CCT.

Uses blackbody spectral integration for Planckian locus and CIE daylight
formulas for CCT >= 4000K. This ensures correct chromaticity for all
temperatures, especially warm sources like tungsten.
"""

import math

# ── CIE 1931 2° color matching functions ─────────────────────────────────────
# Sampled at 5nm intervals from 380nm to 780nm.
# x_bar, y_bar, z_bar for each wavelength.
CIE_CMFS = [
    (380, 0.0014, 0.0000, 0.0065),
    (385, 0.0022, 0.0001, 0.0105),
    (390, 0.0042, 0.0002, 0.0201),
    (395, 0.0076, 0.0004, 0.0362),
    (400, 0.0143, 0.0006, 0.0679),
    (405, 0.0232, 0.0012, 0.1102),
    (410, 0.0435, 0.0022, 0.2074),
    (415, 0.0776, 0.0040, 0.3713),
    (420, 0.1344, 0.0073, 0.6456),
    (425, 0.2148, 0.0116, 1.0391),
    (430, 0.2839, 0.0168, 1.3856),
    (435, 0.3285, 0.0230, 1.6230),
    (440, 0.3483, 0.0298, 1.7471),
    (445, 0.3481, 0.0380, 1.7826),
    (450, 0.3362, 0.0480, 1.7721),
    (455, 0.3187, 0.0600, 1.7441),
    (460, 0.2908, 0.0739, 1.6692),
    (465, 0.2511, 0.0910, 1.5281),
    (470, 0.1954, 0.1126, 1.2876),
    (475, 0.1421, 0.1390, 1.0419),
    (480, 0.0956, 0.1693, 0.8130),
    (485, 0.0580, 0.2080, 0.6162),
    (490, 0.0320, 0.2586, 0.4652),
    (495, 0.0147, 0.3230, 0.3533),
    (500, 0.0049, 0.4073, 0.2720),
    (505, 0.0024, 0.5030, 0.2123),
    (510, 0.0093, 0.6082, 0.1582),
    (515, 0.0291, 0.7100, 0.1117),
    (520, 0.0633, 0.7932, 0.0782),
    (525, 0.1096, 0.8620, 0.0573),
    (530, 0.1655, 0.9149, 0.0422),
    (535, 0.2258, 0.9540, 0.0298),
    (540, 0.2904, 0.9803, 0.0203),
    (545, 0.3597, 0.9950, 0.0134),
    (550, 0.4335, 1.0002, 0.0087),
    (555, 0.5121, 0.9950, 0.0057),
    (560, 0.5945, 0.9786, 0.0039),
    (565, 0.6784, 0.9520, 0.0027),
    (570, 0.7621, 0.9154, 0.0021),
    (575, 0.8425, 0.8700, 0.0018),
    (580, 0.9163, 0.8163, 0.0017),
    (585, 0.9786, 0.7570, 0.0014),
    (590, 1.0263, 0.6949, 0.0011),
    (595, 1.0567, 0.6310, 0.0010),
    (600, 1.0622, 0.5668, 0.0008),
    (605, 1.0456, 0.5030, 0.0006),
    (610, 1.0026, 0.4412, 0.0003),
    (615, 0.9384, 0.3810, 0.0002),
    (620, 0.8544, 0.3210, 0.0002),
    (625, 0.7514, 0.2650, 0.0001),
    (630, 0.6424, 0.2170, 0.0000),
    (635, 0.5419, 0.1750, 0.0000),
    (640, 0.4479, 0.1382, 0.0000),
    (645, 0.3608, 0.1070, 0.0000),
    (650, 0.2835, 0.0816, 0.0000),
    (655, 0.2187, 0.0610, 0.0000),
    (660, 0.1649, 0.0446, 0.0000),
    (665, 0.1212, 0.0320, 0.0000),
    (670, 0.0874, 0.0232, 0.0000),
    (675, 0.0636, 0.0170, 0.0000),
    (680, 0.0468, 0.0119, 0.0000),
    (685, 0.0329, 0.0082, 0.0000),
    (690, 0.0227, 0.0057, 0.0000),
    (695, 0.0158, 0.0041, 0.0000),
    (700, 0.0114, 0.0029, 0.0000),
    (705, 0.0081, 0.0021, 0.0000),
    (710, 0.0058, 0.0015, 0.0000),
    (715, 0.0041, 0.0010, 0.0000),
    (720, 0.0029, 0.0007, 0.0000),
    (725, 0.0020, 0.0005, 0.0000),
    (730, 0.0014, 0.0004, 0.0000),
    (735, 0.0010, 0.0002, 0.0000),
    (740, 0.0007, 0.0002, 0.0000),
    (745, 0.0005, 0.0001, 0.0000),
    (750, 0.0003, 0.0001, 0.0000),
    (755, 0.0002, 0.0001, 0.0000),
    (760, 0.0002, 0.0000, 0.0000),
    (765, 0.0001, 0.0000, 0.0000),
    (770, 0.0001, 0.0000, 0.0000),
    (775, 0.0001, 0.0000, 0.0000),
    (780, 0.0000, 0.0000, 0.0000),
]

# Physical constants for Planck's law
h = 6.62607015e-34    # Planck's constant (J·s)
c = 2.99792458e8      # Speed of light (m/s)
k_B = 1.380649e-23    # Boltzmann constant (J/K)


# ── Blackbody spectrum ───────────────────────────────────────────────────────

def planck_wavelength(lam_nm, T):
    """Planck spectral radiance B(λ,T) in W·sr⁻¹·m⁻³ (arbitrary scale OK for chromaticity)."""
    lam = lam_nm * 1e-9  # convert nm to m
    # B(λ,T) = (2*h*c^2 / λ^5) * 1/(exp(hc/(λkT)) - 1)
    expon = h * c / (lam * k_B * T)
    if expon > 500:
        return 0.0  # avoid overflow
    return (2.0 * h * c**2 / lam**5) / (math.exp(expon) - 1.0)


# ── CCT → xy via spectral integration ───────────────────────────────────────

def cct_to_xy_blackbody(cct):
    """Compute xy chromaticity for a blackbody at cct Kelvin by spectral integration."""
    X, Y, Z = 0.0, 0.0, 0.0
    for lam, x_bar, y_bar, z_bar in CIE_CMFS:
        B = planck_wavelength(lam, cct)
        X += x_bar * B
        Y += y_bar * B
        Z += z_bar * B
    # Δλ = 5nm step
    X *= 5.0
    Y *= 5.0
    Z *= 5.0
    denom = X + Y + Z
    if denom == 0:
        return 0.3333, 0.3333
    return X / denom, Y / denom


def cct_to_xy_daylight(cct):
    """CIE daylight locus for CCT >= 4000K (Hernandez-Andres et al.)."""
    t = cct
    t2 = t * t
    t3 = t2 * t
    x = -4.6070e9 / t3 + 2.9678e6 / t2 + 0.09911e3 / t + 0.244063
    y = -3.0 * x * x + 2.87 * x - 0.278
    return x, y


def cct_to_xy(cct):
    """Convert CCT to CIE 1931 xy chromaticity."""
    if cct >= 4000:
        return cct_to_xy_daylight(cct)
    else:
        return cct_to_xy_blackbody(cct)


# ── Color space conversions ──────────────────────────────────────────────────

def xy_to_XYZ(x, y):
    """Convert xy chromaticity to XYZ with Y=1."""
    if y == 0:
        return 0, 0, 0
    return x / y, 1.0, (1.0 - x - y) / y


def XYZ_to_linear_sRGB(X, Y, Z):
    """Convert CIE XYZ (D65 reference white) to linear sRGB."""
    R =  3.2406 * X - 1.5372 * Y - 0.4986 * Z
    G = -0.9689 * X + 1.8758 * Y + 0.0415 * Z
    B =  0.0557 * X - 0.2040 * Y + 1.0570 * Z
    return R, G, B


def linear_to_srgb(c):
    """Apply sRGB gamma companding."""
    if c <= 0.0031308:
        return 12.92 * c
    else:
        return 1.055 * c ** (1.0 / 2.4) - 0.055


def clamp01(v):
    return max(0.0, min(1.0, v))


def srgb_to_hex(r, g, b):
    ri = round(clamp01(r) * 255)
    gi = round(clamp01(g) * 255)
    bi = round(clamp01(b) * 255)
    return f"#{ri:02X}{gi:02X}{bi:02X}"


def compute_srgb(cct):
    """Full pipeline: CCT → xy → XYZ → linear sRGB → gamma sRGB."""
    x, y = cct_to_xy(cct)
    X, Y, Z = xy_to_XYZ(x, y)
    linR, linG, linB = XYZ_to_linear_sRGB(X, Y, Z)
    r = linear_to_srgb(linR)
    g = linear_to_srgb(linG)
    b = linear_to_srgb(linB)
    return {
        "cct": cct,
        "x": x, "y": y,
        "r": clamp01(r), "g": clamp01(g), "b": clamp01(b),
        "hex": srgb_to_hex(r, g, b),
        "lin_r": linR, "lin_g": linG, "lin_b": linB,
    }


# ── Lighting conditions ──────────────────────────────────────────────────────

conditions = [
    ("Direct Sunlight",   5500, "Key light – warm daylight"),
    ("Sky Ambient",       10000, "Ambient skylight – blue"),
    ("Overcast Key",      7000, "Key light – cool white"),
    ("Overcast Ambient",  8000, "Ambient – soft blue"),
    ("Moonlight Key",     4100, "Key light – pale blue-white"),
    ("Moonlight Ambient", 12000, "Ambient – deep blue"),
    ("Tungsten Key",      2700, "Key light – warm orange"),
    ("Tungsten Ambient",  3500, "Ambient – warm"),
]


# ── CURRENT preset values from config ────────────────────────────────────────

current_presets = {
    "Direct Sunlight":   (1.000, 0.980, 0.940),
    "Sky Ambient":       (0.784, 0.863, 1.000),
    "Overcast Key":      (0.882, 0.922, 0.961),
    "Overcast Ambient":  (0.824, 0.882, 0.941),
    "Moonlight Key":     (0.706, 0.765, 0.863),
    "Moonlight Ambient": (0.647, 0.706, 0.824),
    "Tungsten Key":      (1.000, 0.843, 0.667),
    "Tungsten Ambient":  (0.941, 0.824, 0.686),
}


# ── Main ─────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    results = []
    for name, cct, desc in conditions:
        r = compute_srgb(cct)
        results.append((name, cct, desc, r))

    # ── Results table ────────────────────────────────────────────────────
    print("=" * 100)
    print("  SCIENTIFICALLY ACCURATE LIGHTING PRESETS  (Blackbody / CIE Daylight)")
    print("=" * 100)
    print(f"{'CONDITION':<22} {'CCT':>6} {'x':>8} {'y':>8} {'R':>8} {'G':>8} {'B':>8} {'HEX':>9}  NOTE")
    print("-" * 100)
    for name, cct, desc, r in results:
        print(f"{name:<22} {cct:>5}K {r['x']:>8.4f} {r['y']:>8.4f} "
              f"{r['r']:>8.4f} {r['g']:>8.4f} {r['b']:>8.4f} {r['hex']:>9}  {desc}")
    print("=" * 100)

    # ── Comparison table ─────────────────────────────────────────────────
    print()
    print("=" * 120)
    print("  COMPARISON: Current preset values  vs  scientifically correct values")
    print("=" * 120)
    hdr = (f"{'CONDITION':<22} "
           f"{'CUR R':>7} {'SCI R':>7} {'ΔR':>7}  "
           f"{'CUR G':>7} {'SCI G':>7} {'ΔG':>7}  "
           f"{'CUR B':>7} {'SCI B':>7} {'ΔB':>7}  {'ΔMAX':>6}")
    print(hdr)
    print("-" * 120)
    for name, cct, desc, r in results:
        cr, cg, cb = current_presets[name]
        dr = r['r'] - cr
        dg = r['g'] - cg
        db = r['b'] - cb
        dmax = max(abs(dr), abs(dg), abs(db))
        flag = " ***" if dmax > 0.10 else ""
        print(f"{name:<22} "
              f"{cr:>7.3f} {r['r']:>7.4f} {dr:>+7.3f}  "
              f"{cg:>7.3f} {r['g']:>7.4f} {dg:>+7.3f}  "
              f"{cb:>7.3f} {r['b']:>7.4f} {db:>+7.3f}  {dmax:>6.3f}{flag}")
    print("=" * 120)
    print("  *** ΔMAX > 0.10 – current value differs significantly from physics")
    print()

    # ── Corrected config ─────────────────────────────────────────────────
    print("=" * 100)
    print("  RECOMMENDED CORRECTED PRESET VALUES  (float 0–1)")
    print("=" * 100)
    print("config = {")
    for name, cct, desc, r in results:
        key = name.lower().replace(" ", "_")
        print(f'    "{key}": ({r["r"]:.3f}, {r["g"]:.3f}, {r["b"]:.3f}),  # {r["hex"]}  CCT {cct}K')
    print("}")
    print()

    # ── Linear values for shaders ────────────────────────────────────────
    print("=" * 100)
    print("  LINEAR sRGB  (for use in shaders / rendering pipelines)")
    print("=" * 100)
    for name, cct, desc, r in results:
        print(f"  {name:<22} lin=({r['lin_r']:.4f}, {r['lin_g']:.4f}, {r['lin_b']:.4f})  "
              f"gamma=({r['r']:.4f}, {r['g']:.4f}, {r['b']:.4f})  {r['hex']}")
    print()

    # ── Verification of Planckian locus at a few reference points ────────
    print("=" * 100)
    print("  PLANCKIAN LOCUS VERIFICATION  (CIE 1931 xy)")
    print("=" * 100)
    print(f"  {'CCT (K)':>8}  {'x':>8}  {'y':>8}  {'u\' (CIE 60)':>12}  {'v\' (CIE 60)':>12}")
    print("  " + "-" * 60)
    for T in [2000, 2500, 2700, 3000, 3500, 4000, 4500, 5000, 5500, 6500, 7000, 10000]:
        x, y = cct_to_xy(T)
        # Convert to CIE 1960 UCS u', v'
        denom = -2.0 * x + 12.0 * y + 3.0
        u_prime = 4.0 * x / denom
        v_prime = 6.0 * y / denom
        print(f"  {T:>8}  {x:>8.4f}  {y:>8.4f}  {u_prime:>12.4f}  {v_prime:>12.4f}")
    print("=" * 100)
