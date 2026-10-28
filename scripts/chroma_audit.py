#!/usr/bin/env python3
"""Chroma budget audit: how much colour is actually in a painting?

Measures the same quantities that decide whether a palette reads as
"painterly realistic" or "cartoon saturated":

  C50 / C90 / C99 / C99.9  OKLab chroma percentiles over the whole canvas
  shadow/lit               median, over local blocks, of (chroma in the dark
                           quarter of the block) / (chroma in the light
                           quarter). Local blocks make the ratio independent of
                           composition: a big bright sky cannot masquerade as
                           "the lit side", and it measures the shading behaviour
                           inside an object instead of across the canvas.
  EV span                  90% of the pixels, in stops (p5 -> p95 luminance)
  area C>0.10 / C>0.14     share of the canvas above an absolute chroma budget
  peak L bin               lightness where the coloured pixels peak in chroma

Why those: the reference paintings (site: artstation, artist supplied by the
user) sit at C50 ~0.02, C99 ~0.08, shadows at ~0.8x the lit chroma, and only
~0.5% of the canvas above C 0.10. A render whose objects sit at C 0.14-0.22
across their whole surface is 2-3x above that budget even when every individual
colour relationship is correct.

Usage
    python3 scripts/chroma_audit.py                       # default dirs
    python3 scripts/chroma_audit.py --reference DIR --own DIR
    python3 scripts/chroma_audit.py --json run.json
    python3 scripts/chroma_audit.py --baseline run.json    # show deltas

Default directories: $XENHUE_AUDIT_DIR (or ~/xen_hue_audit) with
`reference/` for the target paintings and `own/` for your renders. Images are
never copied into the repo: they stay in that directory.

Exit codes: 0 analysed at least one image, 2 nothing found, 1 bad arguments.
"""

import argparse
import json
import math
import os
import sys
from typing import Dict, List, Optional

# Single-threaded BLAS: the matrices here are (N,3), so threads only add
# overhead (measured 8.3 s -> 6.5 s wall, 54 s -> 6 s CPU for 16 images).
for _var in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_var, "1")

try:
    import numpy as np
    from PIL import Image
except ImportError as exc:  # pragma: no cover - environment guard
    print(f"chroma_audit needs numpy + Pillow: {exc}", file=sys.stderr)
    raise SystemExit(1)

# Rec.709 luma weights, matching compute/color_kernel.light_radiance.
_LUMA = np.array([0.2126, 0.7152, 0.0722], dtype=np.float64)

# The OKLab matrices from Björn Ottosson's reference implementation. These are
# the same constants as compute/oklch.py; tests/test_chroma_audit.py pins this
# array path against the scalar kernel converter so the two cannot drift.
_M1 = np.array([
    [0.4122214708, 0.5363325363, 0.0514459929],
    [0.2119034982, 0.6806995451, 0.1073969566],
    [0.0883024619, 0.2817188376, 0.6299787005],
], dtype=np.float64)
_M2 = np.array([
    [0.2104542553, 0.7936177850, -0.0040720468],
    [1.9779984951, -2.4285922050, 0.4505937099],
    [0.0259040371, 0.7827717662, -0.8086757660],
], dtype=np.float64)

_CHROMA_BINS = [0.20, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 1.01]
_BIN_LABELS = ["<.20", ".20-.30", ".30-.40", ".40-.50",
               ".50-.60", ".60-.70", ".70-.80", ">.80"]


# ── color maths (vectorized; verified against the kernel in the tests) ────────

def srgb_to_linear(c):
    """sRGB [0,1] -> linear [0,1], element-wise for NumPy arrays."""
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def rgb_to_oklab(rgb):
    """(N,3) sRGB [0,1] -> (N,3) OKLab (L, a, b)."""
    lin = srgb_to_linear(np.asarray(rgb, dtype=np.float64))
    lms = lin @ _M1.T
    lms = np.cbrt(np.clip(lms, 0.0, None))
    return lms @ _M2.T


def luminance(rgb):
    """(N,3) sRGB [0,1] -> (N,) relative luminance."""
    lin = srgb_to_linear(np.asarray(rgb, dtype=np.float64))
    return lin @ _LUMA


# ── metrics ──────────────────────────────────────────────────────────────────

def load_rgb(path, max_side=900):
    """Load an image as an (H,W,3) float array, downsampled for speed."""
    with Image.open(path) as im:
        im = im.convert("RGB")
        w, h = im.size
        scale = max_side / max(w, h)
        if scale < 1.0:
            im = im.resize((max(1, int(w * scale)), max(1, int(h * scale))),
                           Image.BOX)
        return np.asarray(im, dtype=np.float64) / 255.0, (w, h)


def block_chroma_ratios(rgb, block=24, min_chroma=0.03, min_contrast=0.06):
    """Local shadow/lit chroma ratios, one per qualifying block.

    A block qualifies when it has both a real value step (p75-p25 in OKLab L
    above ``min_contrast``) and colour on both sides (mean chroma above
    ``min_chroma``). Neutral background and flat fills drop out, so the median
    describes how shading behaves inside the objects, not across the canvas.
    """
    h, w, _ = rgb.shape
    lab = rgb_to_oklab(rgb.reshape(-1, 3))
    L = lab[:, 0].reshape(h, w)
    C = np.hypot(lab[:, 1], lab[:, 2]).reshape(h, w)

    ratios = []
    for y in range(0, h - block + 1, block):
        for x in range(0, w - block + 1, block):
            lb = L[y:y + block, x:x + block].ravel()
            cb = C[y:y + block, x:x + block].ravel()
            lo, hi = np.percentile(lb, 25), np.percentile(lb, 75)
            if hi - lo < min_contrast:
                continue
            dark, light = lb <= lo, lb >= hi
            if cb[dark].mean() < min_chroma or cb[light].mean() < min_chroma:
                continue
            lit_c = float(np.median(cb[light]))
            if lit_c <= 1e-9:
                continue
            ratios.append(float(np.median(cb[dark])) / lit_c)
    return ratios


def analyze_rgb(rgb, size=(0, 0)):
    """Compute the audit metrics for an (H,W,3) sRGB array."""
    lab = rgb_to_oklab(rgb.reshape(-1, 3))
    L = lab[:, 0]
    C = np.hypot(lab[:, 1], lab[:, 2])
    Y = luminance(rgb.reshape(-1, 3))
    pct = np.percentile

    c50, c90, c99, c999 = (float(v) for v in pct(C, [50, 90, 99, 99.9]))

    # Local shadow vs lit chroma: per-block, so the composition cannot bias it.
    ratios = block_chroma_ratios(rgb)
    ratio = float(np.median(ratios)) if len(ratios) >= 8 else None

    # "coloured" = the top decile of chroma; used only for the peak bin.
    coloured = C >= pct(C, 90)

    # Lightness where the coloured pixels peak in chroma.
    peak = "n/a"
    best = -1.0
    for i in range(len(_CHROMA_BINS) - 1):
        m = coloured & (L >= _CHROMA_BINS[i]) & (L < _CHROMA_BINS[i + 1])
        if m.sum() < 50:
            continue
        med = float(np.median(C[m]))
        if med > best:
            best, peak = med, _BIN_LABELS[i]

    ev = None
    # Near-black pixels are ignored so a few pure-black outlines or UI padding
    # cannot invent 15+ stops of range. If most of the image *is* black, keep it.
    ys = Y[Y > 1e-4]
    ys = ys if ys.size >= 0.5 * Y.size else Y
    y_lo, y_hi = float(pct(ys, 5)), float(pct(ys, 95))
    if y_lo > 1e-9 and y_hi > 0:
        ev = math.log2(y_hi / y_lo)

    return {
        "size": f"{size[0]}x{size[1]}" if size[0] else "",
        "C50": c50, "C90": c90, "C99": c99, "C999": c999,
        "C_shadow": float(np.median(C[L <= pct(L, 20)])),
        "C_lit": float(np.median(C[L >= pct(L, 80)])),
        "ratio": ratio, "blocks": len(ratios),
        "ev": ev,
        "area_010": float((C > 0.10).mean() * 100.0),
        "area_014": float((C > 0.14).mean() * 100.0),
        "area_014_dark": float(((C > 0.14) & (L < 0.50)).mean() * 100.0),
        "L5": float(pct(L, 5)), "L50": float(pct(L, 50)), "L95": float(pct(L, 95)),
        "peak": peak,
    }


def analyze_file(path, max_side=900):
    rgb, size = load_rgb(path, max_side)
    out = analyze_rgb(rgb, size)
    out["file"] = os.path.basename(path)
    return out


def iter_images(directory):
    if not directory or not os.path.isdir(directory):
        return []
    exts = (".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp")
    return [os.path.join(directory, n) for n in sorted(os.listdir(directory))
            if n.lower().endswith(exts)]


# ── reporting ────────────────────────────────────────────────────────────────

_HEAD = ("image", "size", "n", "C50", "C90", "C99", "C99.9", "sh/lit",
         "C>0.10%", "C>0.14%", "dark%", "EV", "peak")
_WIDTH = (22, 11, 5, 7, 6, 6, 7, 7, 9, 9, 7, 8, 9)
_LEFT = (0, 1, 2, 12)


def _cells(row):
    ratio = row["ratio"]
    ev = row["ev"]
    return (
        row.get("file", "")[:22], row.get("size", ""),
        str(row.get("blocks", 0)) if row.get("blocks") else "-",
        f"{row['C50']:.3f}", f"{row['C90']:.3f}", f"{row['C99']:.3f}",
        f"{row['C999']:.3f}",
        "n/a" if ratio is None else f"{ratio:.2f}",
        f"{row['area_010']:.2f}", f"{row['area_014']:.2f}",
        f"{row['area_014_dark']:.2f}",
        "n/a" if ev is None else f"{ev:.2f}",
        row["peak"],
    )


def format_table(rows, title=None):
    lines = []
    if title:
        lines.append(title)

    def pad(cell, width, left):
        body = cell.ljust(width - 1) if left else cell.rjust(width - 1)
        return body + " "

    header = "".join(pad(h, w, i in _LEFT) for i, (h, w) in enumerate(zip(_HEAD, _WIDTH)))
    lines.append(header.rstrip())
    lines.append("-" * len(header.rstrip()))
    for row in rows:
        line = "".join(pad(cell, w, i in _LEFT)
                       for i, (cell, w) in enumerate(zip(_cells(row), _WIDTH)))
        lines.append(line.rstrip())
    return "\n".join(lines)


def median_row(rows, label="reference median"):
    """Median of every numeric metric across a reference set."""
    def med(key):
        vals = [r[key] for r in rows if r.get(key) is not None]
        return float(np.median(vals)) if vals else None

    peaks = [r["peak"] for r in rows if r["peak"] != "n/a"]
    peak = max(sorted(set(peaks)), key=peaks.count) if peaks else "n/a"
    return {
        "file": label, "size": "", "blocks": 0,
        "C50": med("C50"), "C90": med("C90"), "C99": med("C99"),
        "C999": med("C999"), "C_shadow": med("C_shadow"),
        "C_lit": med("C_lit"), "ratio": med("ratio"), "ev": med("ev"),
        "area_010": med("area_010"), "area_014": med("area_014"),
        "area_014_dark": med("area_014_dark"), "peak": peak,
    }


def markdown_table(rows, label="image"):
    head = ("| " + label + " | size | blocks | C50 | C90 | C99 | C99.9 | sh/lit | "
            "C>0.10% | C>0.14% | C>0.14 & L<0.5 | EV | chroma peak |")
    sep = ("|---" * 13) + "|"
    lines = [head, sep]
    for row in rows:
        cells = _cells(row)
        lines.append("| " + " | ".join(str(c) for c in cells) + " |")
    return "\n".join(lines)


def print_deltas(current, baseline):
    """Print per-image deltas against a previous --json run."""
    base = {r["file"]: r for r in baseline.get("own", [])}
    for row in current:
        old = base.get(row["file"])
        if not old:
            continue
        print(f"  {row['file']} vs baseline:")
        for key, fmt in (("C50", "{:+.3f}"), ("C99", "{:+.3f}"),
                         ("ratio", "{:+.2f}"), ("ev", "{:+.2f}"),
                         ("area_010", "{:+.2f}")):
            a, b = row.get(key), old.get(key)
            if a is None or b is None:
                continue
            print(f"     {key:<9} {old[key]:.3f} -> {a:.3f}   {fmt.format(a - b)}")


# ── CI ───────────────────────────────────────────────────────────────────────

def main(argv=None):
    default_root = os.environ.get(
        "XENHUE_AUDIT_DIR", os.path.expanduser("~/xen_hue_audit"))
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--reference", default=os.path.join(default_root, "reference"),
                    help="directory of target paintings (default: %(default)s)")
    ap.add_argument("--own", default=os.path.join(default_root, "own"),
                    help="directory of your renders (default: %(default)s)")
    ap.add_argument("--json", default=None, help="write the raw metrics here")
    ap.add_argument("--markdown", default=None, help="write a markdown table here")
    ap.add_argument("--baseline", default=None, help="previous --json for deltas")
    ap.add_argument("--max-side", type=int, default=900,
                    help="downsample longer side to this many pixels (default: 900)")
    args = ap.parse_args(argv)

    ref_paths = iter_images(args.reference)
    own_paths = iter_images(args.own)
    if not ref_paths and not own_paths:
        print(f"No images in {args.reference!r} or {args.own!r}.", file=sys.stderr)
        print("Put target paintings in reference/ and your renders in own/, "
              "or pass --reference/--own.", file=sys.stderr)
        return 2

    refs = [analyze_file(p, args.max_side) for p in ref_paths]
    own = [analyze_file(p, args.max_side) for p in own_paths]

    if refs:
        print(format_table(refs, f"REFERENCE  ({len(refs)} images)  {args.reference}"))
        print()
        m = median_row(refs)
        print(format_table([m]))
        print()

    if own:
        print(format_table(own, f"OWN RENDERS  ({len(own)} images)  {args.own}"))
        print()

    if args.baseline and os.path.exists(args.baseline):
        with open(args.baseline, "r", encoding="utf-8") as fh:
            print_deltas(own, json.load(fh))

    if refs:
        med = median_row(refs)
        ratio_txt = "n/a" if med["ratio"] is None else f"{med['ratio']:.2f}"
        ev_txt = "n/a" if med["ev"] is None else f"{med['ev']:.2f}"
        print("reference budget:  "
              f"C50 {med['C50']:.3f}  C99 {med['C99']:.3f}  "
              f"shadow/lit {ratio_txt}  "
              f"area>C0.10 {med['area_010']:.2f}%  EV {ev_txt}")
        for row in own:
            flags = []
            if row["C99"] > 2 * med["C99"]:
                flags.append(f"C99 {row['C99'] / med['C99']:.1f}x reference")
            if row["ratio"] is not None and med["ratio"] is not None \
                    and row["ratio"] > 1.15 * med["ratio"]:
                flags.append("shadow keeps more chroma than the reference")
            if row["ev"] is not None and med["ev"] is not None \
                    and row["ev"] < 0.6 * med["ev"]:
                flags.append(f"only {row['ev']:.2f} EV (reference {med['ev']:.2f})")
            if flags:
                print(f"  ! {row['file']}: " + "; ".join(flags))
        print()

    if args.json:
        payload = {"reference": refs, "own": own,
                   "reference_median": median_row(refs) if refs else None}
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=1)
        print(f"json -> {args.json}")

    if args.markdown:
        chunks = []
        if refs:
            chunks.append("## Reference paintings\n\n"
                          + markdown_table(refs, "painting") + "\n\n"
                          + markdown_table([median_row(refs)], "median"))
        if own:
            chunks.append("## Renders\n\n" + markdown_table(own, "render"))
        with open(args.markdown, "w", encoding="utf-8") as fh:
            fh.write("\n\n".join(chunks) + "\n")
        print(f"markdown -> {args.markdown}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
