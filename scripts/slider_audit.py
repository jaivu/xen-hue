#!/usr/bin/env python3
"""Continuity audit for every lighting/material slider.

A slider should change the palette smoothly. This tool sweeps one control at a
time across its full UI range, rebuilds the palette at each sample, and reports
how far the palette moves per step of the slider:

  worst dE     largest OKLab distance any swatch travels between two
               adjacent samples (the shortest distance a colour can jump)
  median dE    typical movement of the worst swatch -- the local slope
  x            worst / median.  A smooth slider has a low ratio; a real
               discontinuity shows up as a spike no matter how fine the grid
  hue          largest OKLab hue rotation of a coloured swatch (>30 deg reads
               as a different colour, not a different shade)
  dead%        share of the travel where the palette does not move at all
  clip%        share of samples with a channel pinned at 0 or 1, i.e. a colour
               the gamut or the tonemapper is silently clamping

The palette is the visible one: the 12-step Shading Ramp plus the Key / Shadow
/ Rim chips from the 4-colour mix, for six anchors (red, yellow, blue, purple,
taupe, warm grey). Every slider is sampled at 1/100 of its range, so "dE per
step" means "dE per 1% of the slider", which is comparable across controls.

Flagged intervals are re-sampled 20x finer. If most of the movement happens in
one sub-interval the slider has a step (a jump); if it is spread evenly the
slider is merely steep.

Usage
    python3 scripts/slider_audit.py
    python3 scripts/slider_audit.py --samples 201 --json out.json
    python3 scripts/slider_audit.py --only AO,Exposure
    python3 scripts/slider_audit.py --anchor-scan

Runs without Krita. The ramp path is pure Python; the 4-colour mix path is
loaded through the same package bootstrap the standalone engine tests use, so
the native hue shift is exercised when lib_xen.so is importable.
"""

import argparse
import importlib
import json
import math
import os
import sys
import types

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)


# ── package bootstrap (no Krita) ─────────────────────────────────────────────

def _bootstrap():
    for name, path in (("xhpkg", _ROOT),
                       ("xhpkg.compute", os.path.join(_ROOT, "compute")),
                       ("xhpkg.core", os.path.join(_ROOT, "core"))):
        pkg = types.ModuleType(name)
        pkg.__path__ = [path]
        sys.modules[name] = pkg
    return importlib.import_module("xhpkg.compute.shading_ramp"), \
        importlib.import_module("xhpkg.compute.color_engine"), \
        importlib.import_module("xhpkg.compute.color_kernel")


ramp_mod, engine_mod, kernel = _bootstrap()
build_render_ramp = ramp_mod.build_render_ramp
rgb_to_oklch = kernel.rgb_to_oklch
kelvin_to_rgb = kernel.kelvin_to_rgb


# ── state for the 4-colour mix ───────────────────────────────────────────────

class MixState:
    """Minimal stand-in for ApplicationState (same surface as the engine test)."""

    def __init__(self, p):
        self._p = p
        self._cache = (None, None)
        self.main_light = types.SimpleNamespace(color=p["key_rgb"], intensity=p["key_i"])
        self.ambient_light = types.SimpleNamespace(color=p["amb_rgb"], intensity=p["amb_i"])
        self.sync()

    def sync(self):
        p = self._p
        self.main_light.color = p["key_rgb"]
        self.main_light.intensity = p["key_i"]
        self.ambient_light.color = p["amb_rgb"]
        self.ambient_light.intensity = p["amb_i"]
        self.ground_color = p["ground_rgb"]
        self.bounce_intensity = p["bounce"]
        self.exposure_ev = p["ev"]
        self.ior = p["ior"]
        self.tonemap_mode = p["tonemap"]
        self.surface_roughness = p["rough"]
        self.metallic = p["metal"]
        self.subsurface_scattering = p["sss"]
        self.ao_factor = p["ao"]
        self.atmospheric_depth = p["haze"]
        self.hue_shift_amount = p["hue_amt"]
        self.hue_shift_warmth = p["hue_warmth"]
        self.shadow_chroma_compression = p["shadow_comp"]
        self.highlight_expansion = p["high_exp"]

    def get_color_mix_cache(self):
        return self._cache

    def set_color_mix_cache(self, key, result):
        self._cache = (result, key)


# ── defaults (fresh install: core/state.py + core/models.py) ─────────────────

def defaults():
    p = dict(
        key_rgb=kelvin_to_rgb(5500.0, 0.0), key_i=0.70,
        amb_rgb=(184 / 255, 220 / 255, 1.0), amb_i=0.20,
        ground_rgb=(0.0, 0.0, 0.0), bounce=0.0,
        ev=2.32, ior=1.50, tonemap="reinhard",
        rough=0.50, metal=0.0, sss=0.0, ao=0.40,
        haze=0.0, rim=0.0,
        temp_k=5500.0, tint=0.0,
        hue_amt=0.35, hue_warmth=-0.20, hue_grid=0,
        shadow_comp=1.0, high_exp=1.0,
        equal_l=False, p3=False, sss_warmth=False,
    )
    return p


def saved_preset():
    """The state actually saved in the user's kritarc when the jump was seen."""
    p = defaults()
    p.update(
        amb_i=0.121, bounce=0.20, ev=1.5975, tonemap="aces",
        rough=0.45, sss=0.55, ao=1.0,
        ground_rgb=(1.0, 0.0012, 0.0),
        hue_amt=0.45, hue_warmth=-0.30, hue_grid=2,
        shadow_comp=0.40,
        equal_l=True, p3=True, sss_warmth=True,
    )
    return p


ANCHORS = {
    "red":    (0xE3 / 255, 0x1F / 255, 0x26 / 255),
    "yellow": (0xFC / 255, 0xB3 / 255, 0x15 / 255),
    "blue":   (0x00 / 255, 0x6E / 255, 0xB8 / 255),
    "purple": (0xA3 / 255, 0x6A / 255, 0xA5 / 255),
    # hue 0.14 saturation: at the top of the neutral fade band (0.10..0.14)
    "taupe":  (0xA6 / 255, 0x97 / 255, 0x8E / 255),
    "grey":   (0x9C / 255, 0x94 / 255, 0x8C / 255),
}

STEPS = 12


# ── palette construction ─────────────────────────────────────────────────────

def build_palette(p, anchor):
    """(labels, rgb tuples): 12 ramp steps + Key/Shadow/Rim chips."""
    ramp = build_render_ramp(
        anchor,
        key_rgb=p["key_rgb"], key_i=p["key_i"],
        amb_rgb=p["amb_rgb"], amb_i=p["amb_i"],
        ground_rgb=p["ground_rgb"], bounce_intensity=p["bounce"],
        exposure_ev=p["ev"], ior=p["ior"], tonemap_mode=p["tonemap"],
        roughness=p["rough"], metallic=p["metal"], subsurface=p["sss"],
        ao_factor=p["ao"], atmospheric_depth=p["haze"], rim_strength=p["rim"],
        steps=STEPS, temp_k=p["temp_k"],
        hue_shift_amount=p["hue_amt"],
        hue_shift_grid_mode=p["hue_grid"],
        equal_lightness_steps=p["equal_l"],
        subsurface_warmth=p["sss_warmth"],
        to_p3=p["p3"],
    )
    st = MixState(p)
    st.active_local_srgb = (*anchor, 1.0)
    st.active_local_color = None
    chips = engine_mod.ColorEngine(st).get_current_color_mix(rim_boost=p["rim"])
    labels = [f"R{i + 1}" for i in range(STEPS)]
    colors = list(ramp) + [chips[1][:3], chips[2][:3], chips[3][:3]]
    labels += ["Key chip", "Shadow chip", "Rim chip"]
    return labels, colors


def oklab(rgb):
    L, h, C = rgb_to_oklch(*rgb)
    return L, C * math.cos(h), C * math.sin(h)


def de(a, b):
    la, aa, ba = oklab(a)
    lb, ab, bb = oklab(b)
    return math.sqrt((la - lb) ** 2 + (aa - ab) ** 2 + (ba - bb) ** 2)


def hue_delta(a, b):
    _, ha, ca = rgb_to_oklch(*a)
    _, hb, cb = rgb_to_oklch(*b)
    if ca < 0.03 or cb < 0.03:
        return 0.0
    d = math.degrees(hb - ha)
    return (d + 180.0) % 360.0 - 180.0


def any_clamped(rgb):
    return any(c <= 1e-6 or c >= 1.0 - 1e-6 for c in rgb)


def hexc(rgb):
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(round(c * 255)))) for c in rgb)


# ── sweeps ───────────────────────────────────────────────────────────────────

def _set(p, field, value):
    q = dict(p)
    q[field] = value
    return q


def _set_temp(p, field, value):
    """Temp slider also rebuilds the key colour from the blackbody curve."""
    q = _set(p, field, value)
    q["key_rgb"] = kelvin_to_rgb(value, q.get("tint", 0.0))
    return q


def _set_tint(p, field, value):
    q = _set(p, field, value)
    q["key_rgb"] = kelvin_to_rgb(q["temp_k"], value)
    return q


SWEEPS = [
    ("AO",            "ao",          0.0, 1.0,  _set),
    ("Exposure EV",   "ev",         -6.0, 6.0,  _set),
    ("Key intensity", "key_i",       0.0, 1.0,  _set),
    ("Ambient int.",  "amb_i",       0.0, 1.0,  _set),
    ("Rim intensity", "bounce",      0.0, 1.0,  _set),
    ("Temperature",   "temp_k",   1000.0, 20000.0, _set_temp),
    ("Tint",          "tint",       -1.0, 1.0,  _set_tint),
    ("Roughness",     "rough",       0.0, 1.0,  _set),
    ("Metallic",      "metal",       0.0, 1.0,  _set),
    ("Subsurface",    "sss",         0.0, 1.0,  _set),
    ("Hue shift amt", "hue_amt",     0.0, 1.0,  _set),
    ("Warm/Cool",     "hue_warmth", -1.0, 1.0,  _set),
    ("IOR",           "ior",         1.0, 2.5,  _set),
    ("Haze",          "haze",        0.0, 1.0,  _set),
    ("Shadow chroma", "shadow_comp", 0.0, 1.0,  _set),
    ("Highlight exp", "high_exp",    0.0, 1.0,  _set),
]

DISCRETE = [
    ("Hue grid mode", "hue_grid", [0, 1, 2, 3], _set),
    ("Tonemap",       "tonemap",  ["reinhard", "reinhard_lum", "aces"], _set),
]


def sweep(p, field, lo, hi, setter, samples, anchors):
    """Palette sequence across one control, for every anchor."""
    out = []
    for i in range(samples):
        t = i / (samples - 1)
        value = lo + (hi - lo) * t
        q = setter(p, field, value)
        out.append((value, {a: build_palette(q, rgb) for a, rgb in anchors.items()}))
    return out


def measure(seq, anchors):
    """Per-interval metrics for one sweep."""
    intervals = []
    for (v0, pal0), (v1, pal1) in zip(seq, seq[1:]):
        worst = (0.0, "", 0, None)
        total = 0.0
        count = 0
        hue = 0.0
        hue_where = None
        for a in anchors:
            labels, cols0 = pal0[a]
            _, cols1 = pal1[a]
            for lbl, c0, c1 in zip(labels, cols0, cols1):
                d = de(c0, c1)
                total += d
                count += 1
                if d > worst[0]:
                    worst = (d, a, lbl, (c0, c1))
                hd = abs(hue_delta(c0, c1))
                if hd > hue:
                    hue, hue_where = hd, (a, lbl)
        intervals.append(dict(
            v0=v0, v1=v1, mid=(v0 + v1) / 2.0,
            worst=worst[0], where=f"{worst[1]} {worst[2]}" if worst[1] else "",
            colors=worst[3], mean=total / max(count, 1),
            hue=hue, hue_where=f"{hue_where[0]} {hue_where[1]}" if hue_where else "",
        ))
    return intervals


def summarise(intervals, samples):
    import statistics
    worst = max(intervals, key=lambda r: r["worst"])
    med = statistics.median(r["worst"] for r in intervals)
    dead = sum(1 for r in intervals if r["mean"] < 1e-5) / len(intervals)
    return dict(
        worst=worst["worst"], median=med,
        ratio=worst["worst"] / med if med > 1e-12 else float("inf"),
        at=worst["mid"], where=worst["where"], colors=worst["colors"],
        hue=max(r["hue"] for r in intervals),
        hue_where=max(intervals, key=lambda r: r["hue"])["hue_where"],
        dead=dead * 100.0,
    )


def _palettes(p, field, setter, value, anchors):
    q = setter(p, field, value)
    return {n: build_palette(q, rgb) for n, rgb in anchors.items()}


def _worst_delta(p0, p1, anchors):
    worst = (0.0, "", None)
    for n in anchors:
        for lbl, x, y in zip(p0[n][0], p0[n][1], p1[n][1]):
            d = de(x, y)
            if d > worst[0]:
                worst = (d, f"{n} {lbl}", (x, y))
    return worst


def probe_jump(p, field, setter, v0, v1, anchors, floor=0.002, depth=26):
    """Bisect one interval for a C0 jump.

    A continuous slider shrinks its movement to zero as the bracket narrows; a
    threshold keeps the full distance no matter how small the bracket gets. That
    separates a gate from a merely steep stretch (near black the OKLab cube root
    makes tiny radiance changes look big, which is physics, not a discontinuity).
    """
    pa = _palettes(p, field, setter, v0, anchors)
    pb = _palettes(p, field, setter, v1, anchors)
    d, where, colors = _worst_delta(pa, pb, anchors)
    a, b = v0, v1
    for _ in range(depth):
        m = 0.5 * (a + b)
        pm = _palettes(p, field, setter, m, anchors)
        d_lo, where_lo, col_lo = _worst_delta(pa, pm, anchors)
        d_hi, where_hi, col_hi = _worst_delta(pm, pb, anchors)
        if d_lo >= d_hi:
            b, pb, d, where, colors = m, pm, d_lo, where_lo, col_lo
        else:
            a, pa, d, where, colors = m, pm, d_hi, where_hi, col_hi
        if d < floor:
            break
    return dict(dE=d, where=where, colors=colors, at=0.5 * (a + b),
                window=b - a)


def probe_worst_intervals(p, field, lo, hi, setter, intervals, anchors,
                          threshold=3.0, min_dE=0.02, top=2):
    """Bisect the intervals that look like spikes; return the worst real jump."""
    import statistics
    med = statistics.median(r["worst"] for r in intervals) or 1e-12
    suspects = [r for r in intervals
                if r["worst"] >= min_dE and r["worst"] >= threshold * med]
    suspects = sorted(suspects, key=lambda r: r["worst"], reverse=True)[:top]
    best = dict(dE=0.0, where="", colors=None, at=0.0, window=0.0)
    for r in suspects:
        found = probe_jump(p, field, setter, r["v0"], r["v1"], anchors)
        if found["dE"] > best["dE"]:
            best = found
    return best


def clipped_share(seq, anchors):
    total = clipped = 0
    for _, pal in seq:
        for a in anchors:
            for rgb in pal[a][1]:
                total += 1
                clipped += 1 if any_clamped(rgb) else 0
    return clipped / max(total, 1) * 100.0


def palette_delta(base, anchor_a, anchor_b):
    """Largest per-swatch dE between the palettes of two anchors."""
    _, pa = build_palette(base, anchor_a)
    _, pb = build_palette(base, anchor_b)
    return max(de(x, y) for x, y in zip(pa, pb))


def anchor_probe(base, c_lo, c_hi, depth=8):
    """Bisect one anchor-scan interval: a hard gate survives, a slope collapses.

    Returns the largest per-swatch dE of the narrowest interval reached.
    """
    def anchor_at(c):
        return kernel.oklch_to_rgb(0.62, c, math.radians(35.0))

    lo, hi = c_lo, c_hi
    for _ in range(depth):
        mid = 0.5 * (lo + hi)
        if palette_delta(base, anchor_at(lo), anchor_at(mid)) > \
                palette_delta(base, anchor_at(mid), anchor_at(hi)):
            hi = mid
        else:
            lo = mid
    return palette_delta(base, anchor_at(lo), anchor_at(hi))


def anchor_scan(base, samples=81):
    """Does crossing the neutral band make the palette jump for a fixed light?

    Sweeps an orange local from grey to saturated at constant OKLCH L/h and
    measures the per-step movement of the whole palette. SSS, shadow chroma
    compression and hue shift fade with color_kernel.neutral_weight across
    hsv s 0.10..0.14, so the palette must move gradually there: a step means a
    hard gate came back (this scan was the regression test for exactly that).
    """
    rows = []
    for i in range(samples):
        C = 0.005 + (0.20 - 0.005) * i / (samples - 1)
        anchor = kernel.oklch_to_rgb(0.62, C, math.radians(35.0))
        labels, cols = build_palette(base, anchor)
        rows.append((C, anchor, labels, cols))

    import colorsys
    out = []
    for (c0, a0, l0, p0), (c1, a1, l1, p1) in zip(rows, rows[1:]):
        deltas = [(de(x, y), lbl, x, y) for lbl, x, y in zip(l0, p0, p1)]
        worst = max(deltas, key=lambda r: r[0])
        out.append(dict(
            c0=c0, c1=c1, d=worst[0], label=worst[1], colors=(worst[2], worst[3]),
            anchor=(a0, a1), s0=colorsys.rgb_to_hsv(*a0)[1],
            s1=colorsys.rgb_to_hsv(*a1)[1],
            moved=[(lbl, d) for d, lbl, _, _ in deltas if d > 0.02],
        ))
    return out


def report_anchor_scan(base, samples):
    rows = anchor_scan(base, samples)
    import statistics
    med = statistics.median(r["d"] for r in rows) or 1e-9
    worst = max(rows, key=lambda r: r["d"])
    crosses = [r for r in rows if (r["s0"] - 0.12) * (r["s1"] - 0.12) <= 0.0]
    print(f"ANCHOR SCAN  grey -> saturated orange at L 0.62, {len(rows)} steps")
    print(f"  median step dE {med:.5f}")
    print(f"  worst  step dE {worst['d']:.4f} at C {worst['c0']:.4f}-{worst['c1']:.4f}"
          f"  ({worst['d'] / med:.0f}x median)")
    if worst["moved"]:
        names = ", ".join(lbl for lbl, _ in worst["moved"])
        print(f"    {len(worst['moved'])} swatches move: {names}")
        c0, c1 = worst["colors"]
        print(f"    {worst['label']} {hexc(c0)} -> {hexc(c1)}")
        print(f"    base colour barely moves: {hexc(worst['anchor'][0])} -> "
              f"{hexc(worst['anchor'][1])}")
    for r in crosses:
        print(f"  crosses hsv s 0.12: {r['s0']:.4f} -> {r['s1']:.4f} at "
              f"C {r['c0']:.4f} (step dE {r['d']:.4f})")
    if not crosses:
        print("  no sampler step crosses hsv s 0.12")
    fine = anchor_probe(base, worst["c0"], worst["c1"])
    verdict = "STEP" if fine > 0.01 else "continuous slope"
    print(f"  bisected: dE {fine:.5f} over 1/256 of the interval -- {verdict}")
    print(f"  neutral fade is smoothstep hsv s "
          f"{kernel.NEUTRAL_SAT_LO:.2f}..{kernel.NEUTRAL_SAT_HI:.2f}")
    return dict(median=med, worst=worst, bisected=fine)


# ── reporting ────────────────────────────────────────────────────────────────

HEAD = ("slider", "worst dE", "median", "x", "at", "swatch", "hue",
        "dead%", "clip%")
WIDTH = (16, 9, 8, 6, 9, 20, 8, 7, 7)


def fmt_row(name, s, clip):
    return (name[:15], f"{s['worst']:.4f}", f"{s['median']:.4f}",
            "inf" if s["ratio"] == float("inf") else f"{s['ratio']:.1f}",
            f"{s['at']:.3f}", s["where"][:19],
            f"{s['hue']:.1f}", f"{s['dead']:.0f}", f"{clip:.0f}")


def _pad(cell, width, left):
    return (cell.ljust(width - 1) if left else cell.rjust(width - 1)) + " "


def print_table(rows):
    left = (0, 5)
    header = "".join(_pad(h, w, i in left)
                     for i, (h, w) in enumerate(zip(HEAD, WIDTH)))
    print(header.rstrip())
    print("-" * len(header.rstrip()))
    for r in rows:
        print("".join(_pad(c, w, i in left)
                      for i, (c, w) in enumerate(zip(r, WIDTH))).rstrip())


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--samples", type=int, default=101,
                    help="samples per slider (default: 101, i.e. dE per 1%%)")
    ap.add_argument("--json", default=None, help="write raw metrics here")
    ap.add_argument("--only", default=None,
                    help="comma-separated slider names to run")
    ap.add_argument("--anchors", default=None,
                    help="comma-separated anchor names (default: all six)")
    ap.add_argument("--threshold", type=float, default=3.0,
                    help="flag worst/median above this (default: 3.0)")
    ap.add_argument("--min-dE", type=float, default=0.02,
                    help="also require this much movement per 1%% to look at "
                         "an interval (default 0.02)")
    ap.add_argument("--min-jump", type=float, default=0.01,
                    help="dE within 0.01%% of travel that counts as a real "
                         "step (default 0.01)")
    ap.add_argument("--anchor-scan", action="store_true",
                    help="only run the NEUTRAL_CHROMA anchor sweep")
    ap.add_argument("--preset", choices=("fresh", "saved"), default="fresh",
                    help="base configuration (default: fresh install defaults)")
    ap.add_argument("--p3", action="store_true", help="ramp in Display-P3")
    ap.add_argument("--equal-l", action="store_true", help="equal-lightness steps")
    ap.add_argument("--sss-warmth", action="store_true",
                    help="apply subsurface warmth to the ramp shadow")
    ap.add_argument("--rim-boost", action="store_true", help="RIM+ boost")
    ap.add_argument("--tonemap", choices=("reinhard", "reinhard_lum", "aces"),
                    default=None)
    args = ap.parse_args(argv)

    base = saved_preset() if args.preset == "saved" else defaults()
    if args.p3:
        base["p3"] = True
    if args.equal_l:
        base["equal_l"] = True
    if args.sss_warmth:
        base["sss_warmth"] = True
    if args.rim_boost:
        base["rim"] = 0.6
    if args.tonemap:
        base["tonemap"] = args.tonemap

    names = list(ANCHORS)
    if args.anchors:
        names = [n.strip() for n in args.anchors.split(",") if n.strip()]
        bad = [n for n in names if n not in ANCHORS]
        if bad:
            print(f"unknown anchors: {bad}", file=sys.stderr)
            return 1
    anchors = {n: ANCHORS[n] for n in names}

    if args.anchor_scan:
        report_anchor_scan(base, samples=max(21, args.samples))
        return 0

    wanted = None
    if args.only:
        wanted = {n.strip().lower() for n in args.only.split(",") if n.strip()}

    def wanted_name(name):
        if not wanted:
            return True
        low = name.lower()
        return any(low == w or low.startswith(w) for w in wanted)

    print(f"SLIDER CONTINUITY AUDIT  —  {args.preset} config, {STEPS}-step ramp + "
          f"Key/Shadow/Rim chips")
    print(f"anchors: {', '.join(anchors)}   samples: {args.samples} "
          f"(dE per 1% of travel)")
    print(f"tonemap {base['tonemap']}   p3 {base['p3']}   equal-L {base['equal_l']}"
          f"   sss-warmth {base['sss_warmth']}   rim+ {base['rim']}\n")

    rows = []
    detail = []
    payload = {"anchors": list(anchors), "samples": args.samples, "sliders": {}}

    for name, field, lo, hi, setter in SWEEPS:
        if not wanted_name(name):
            continue
        seq = sweep(base, field, lo, hi, setter, args.samples, anchors)
        intervals = measure(seq, anchors)
        s = summarise(intervals, args.samples)
        clip = clipped_share(seq, anchors)
        rows.append(fmt_row(name, s, clip))
        entry = dict(field=field, lo=lo, hi=hi, clip=clip, **{
            k: (list(v) if isinstance(v, tuple) else v) for k, v in s.items()})
        probe = probe_worst_intervals(base, field, lo, hi, setter, intervals,
                                      anchors, threshold=args.threshold,
                                      min_dE=args.min_dE)
        entry["jump"] = probe
        payload["sliders"][name] = entry
        steep = s["ratio"] >= args.threshold and s["worst"] >= args.min_dE
        jump = probe["dE"] >= args.min_jump
        if jump or steep or s["hue"] > 30.0:
            detail.append((name, s, clip, None, probe, steep))

    print_table(rows)
    print()

    if detail:
        print("FLAGGED\n")
        for name, s, clip, fine, probe, steep in detail:
            c0, c1 = s["colors"] if s["colors"] else ((0, 0, 0), (0, 0, 0))
            if probe["dE"] >= args.min_jump:
                print(f"! {name}: STEP  dE {probe['dE']:.4f} survives bisection to "
                      f"{probe['window'] * 100:.5f}% of travel at {probe['at']:.3f} "
                      f"({probe['where']})")
                pc0, pc1 = probe.get("colors") or ((0, 0, 0), (0, 0, 0))
                print(f"    {hexc(pc0)} -> {hexc(pc1)}")
            elif steep:
                print(f"~ {name}: steep, {s['worst']:.4f} dE/1% = {s['ratio']:.1f}x "
                      f"median at {s['at']:.3f} ({s['where']}) -- continuous "
                      f"(shrinks to {probe['dE']:.4f})")
                print(f"    {hexc(c0)} -> {hexc(c1)}")
            if s["hue"] > 30.0:
                print(f"! {name}: hue rotates {s['hue']:.1f} deg in one step "
                      f"({s['hue_where']})")
        print()
    else:
        print("no discontinuity above the threshold\n")

    # discrete controls: a mode switch is expected to move, report the size
    print("MODE SWITCHES (expected to move; reported so the size is known)\n")
    for name, field, values, setter in DISCRETE:
        if not wanted_name(name):
            print(f"{name}: skipped by --only")
            continue
        pals = [(v, {a: build_palette(setter(base, field, v), rgb)
                     for a, rgb in anchors.items()}) for v in values]
        cells = []
        for (v0, p0), (v1, p1) in zip(pals, pals[1:]):
            worst = (0.0, "")
            for a in anchors:
                for lbl, x, y in zip(p0[a][0], p0[a][1], p1[a][1]):
                    d = de(x, y)
                    if d > worst[0]:
                        worst = (d, f"{a} {lbl}")
            cells.append(f"{v0}->{v1}: {worst[0]:.3f} ({worst[1]})")
        print(f"  {name:<15} " + ";  ".join(cells))
        payload.setdefault("modes", {})[name] = cells
    print()

    scan = report_anchor_scan(base, samples=max(21, min(args.samples, 121)))
    payload["anchor_scan"] = dict(median=scan["median"], worst=scan["worst"])
    print()

    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=1, default=str)
        print(f"json -> {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
