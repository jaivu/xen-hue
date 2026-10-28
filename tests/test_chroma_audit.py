"""The chroma budget audit must agree with the kernel and stay re-runnable.

scripts/chroma_audit.py measures how much chroma a painting actually spends
(percentiles, shadow/lit ratio, EV span, area above a budget). It has its own
vectorized OKLab path for speed, so the first test pins that path against
compute/color_kernel.rgb_to_oklch -- if the kernel's math ever changes, the
audit cannot silently drift.

The rest pin the metrics on synthetic images with a known answer, and the CLI
on a temporary directory so the tool keeps working as a standalone command.
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path

import numpy as np

_ROOT = Path(__file__).resolve().parents[1]

# ── kernel bootstrap (same pattern as test_hue_journey_engine.py) ────────────
_pkg = types.ModuleType("compute")
_pkg.__path__ = [str(_ROOT / "compute")]
sys.modules["compute"] = _pkg
_ck_spec = importlib.util.spec_from_file_location(
    "compute.color_kernel", str(_ROOT / "compute" / "color_kernel.py"))
_ck = importlib.util.module_from_spec(_ck_spec)
sys.modules["compute.color_kernel"] = _ck
_ck_spec.loader.exec_module(_ck)

# ── the audit script (not a package, load by path) ──────────────────────────
_SCRIPT = _ROOT / "scripts" / "chroma_audit.py"
_audit_spec = importlib.util.spec_from_file_location("chroma_audit", str(_SCRIPT))
audit = importlib.util.module_from_spec(_audit_spec)
_audit_spec.loader.exec_module(audit)


def solid(width, height, hex_color):
    h = hex_color.lstrip("#")
    rgb = np.array([int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)])
    return np.tile(rgb, (height, width, 1))


def bands(width, height, c_dark, c_light, l_dark=0.30, l_light=0.55, hue=0.5):
    """Alternating 12px rows: a dark and a light step in every 24px block.

    Gives each block a real value contrast with a known chroma on both sides,
    which is exactly what block_chroma_ratios() measures.
    """
    img = np.zeros((height, width, 3))
    for y in range(height):
        chroma = c_dark if (y // 12) % 2 == 0 else c_light
        lightness = l_dark if (y // 12) % 2 == 0 else l_light
        img[y, :, :] = _ck.oklch_to_rgb(float(lightness), float(chroma), hue)
    return img


class TestKernelAgreement(unittest.TestCase):
    def test_array_oklab_matches_the_scalar_kernel(self):
        rng = np.random.default_rng(7)
        rgb = rng.random((400, 3))
        lab = audit.rgb_to_oklab(rgb)
        for i, (r, g, b) in enumerate(rgb):
            L, h, C = _ck.rgb_to_oklch(r, g, b)
            self.assertAlmostEqual(lab[i, 0], L, places=9)
            self.assertAlmostEqual(float(np.hypot(lab[i, 1], lab[i, 2])), C, places=9)
            if C > 1e-6:
                hue = float(np.arctan2(lab[i, 2], lab[i, 1]))
                delta = (hue - h + np.pi) % (2 * np.pi) - np.pi
                self.assertLess(abs(delta), 1e-6)

    def test_luminance_matches_the_rec709_definition(self):
        y = audit.luminance(np.array([[1.0, 1.0, 1.0], [0.0, 0.0, 0.0]]))
        self.assertAlmostEqual(float(y[0]), 1.0, places=12)
        self.assertAlmostEqual(float(y[1]), 0.0, places=12)


class TestMetrics(unittest.TestCase):
    def test_grey_has_no_chroma_and_no_ratio(self):
        r = audit.analyze_rgb(solid(64, 64, "#808080"))
        self.assertLess(r["C50"], 1e-6, "float residue only, not real chroma")
        self.assertIsNone(r["ratio"], "no coloured blocks -> no ratio")
        self.assertEqual(r["area_010"], 0.0)

    def test_flat_chroma_gives_a_ratio_of_one(self):
        """Shading that keeps its chroma must read as 1.0, not as desaturation."""
        r = audit.analyze_rgb(bands(240, 240, c_dark=0.08, c_light=0.08))
        self.assertGreaterEqual(r["blocks"], 8)
        self.assertAlmostEqual(r["ratio"], 1.0, delta=0.06)

    def test_shadow_desaturation_is_detected_locally(self):
        r = audit.analyze_rgb(bands(240, 240, c_dark=0.04, c_light=0.08))
        self.assertAlmostEqual(r["ratio"], 0.5, delta=0.08,
                               msg="half the chroma on the dark side must read ~0.5")

    def test_a_bright_neutral_sky_cannot_bias_the_ratio(self):
        """The block gate keeps flat bright areas out: only object shading counts."""
        img = bands(240, 240, c_dark=0.04, c_light=0.08)
        sky = np.tile(_ck.oklch_to_rgb(0.85, 0.004, 0.5), (120, 240, 1))
        img[:120] = sky
        r = audit.analyze_rgb(img)
        self.assertAlmostEqual(r["ratio"], 0.5, delta=0.10)

    def test_area_budget_counts_only_the_coloured_rows(self):
        img = solid(100, 100, "#808080")
        img[:10] = solid(100, 10, "#E31F26")      # C 0.225, L 0.586
        r = audit.analyze_rgb(img)
        self.assertAlmostEqual(r["area_010"], 10.0, delta=1.5)
        self.assertAlmostEqual(r["area_014"], 10.0, delta=1.5)
        self.assertEqual(r["area_014_dark"], 0.0, "L 0.586 is not a shadow")

    def test_ev_span_of_a_ramp_matches_the_linear_ratio(self):
        n = 256
        vals = np.linspace(0.05, 0.95, n)
        img = np.tile(vals[:, None, None], (1, 8, 3))
        r = audit.analyze_rgb(img)
        def lin(x):
            return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4
        # p5/p95 of a uniform ramp in sRGB, so use the ramp endpoints at 5/95%
        want = np.log2(lin(0.05 + 0.90 * 0.95) / lin(0.05 + 0.90 * 0.05))
        self.assertAlmostEqual(r["ev"], float(want), delta=0.10)

    def test_dark_coloured_area_is_separated_from_lit(self):
        img = solid(100, 100, "#808080")
        img[:10] = solid(100, 10, "#3A0103")      # deep red shadow, C 0.088
        img[10:20] = solid(100, 10, "#EF3034")    # lit red, C 0.225
        r = audit.analyze_rgb(img)
        self.assertAlmostEqual(r["area_014"], 10.0, delta=1.5,
                               msg="only the lit red clears C 0.14")
        self.assertAlmostEqual(r["area_014_dark"], 0.0, delta=0.5)


class TestCommandLine(unittest.TestCase):
    def _run(self, *args):
        return subprocess.run([sys.executable, str(_SCRIPT), *args],
                              capture_output=True, text=True, timeout=180)

    def test_cli_writes_json_and_markdown(self):
        with tempfile.TemporaryDirectory() as tmp:
            ref = Path(tmp) / "reference"
            own = Path(tmp) / "own"
            ref.mkdir()
            own.mkdir()
            from PIL import Image
            Image.fromarray((solid(40, 40, "#7FA0C0") * 255).astype("uint8")).save(
                ref / "target.png")
            Image.fromarray((solid(40, 40, "#E31F26") * 255).astype("uint8")).save(
                own / "render.png")
            out_json = Path(tmp) / "run.json"
            out_md = Path(tmp) / "run.md"
            proc = self._run("--reference", str(ref), "--own", str(own),
                             "--json", str(out_json), "--markdown", str(out_md))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("REFERENCE", proc.stdout)
            self.assertIn("OWN RENDERS", proc.stdout)
            data = json.loads(out_json.read_text())
            self.assertEqual(len(data["reference"]), 1)
            self.assertEqual(len(data["own"]), 1)
            self.assertIn("reference_median", data)
            self.assertIn("## Renders", out_md.read_text())

    def test_cli_reports_an_empty_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = self._run("--reference", tmp, "--own", tmp)
            self.assertEqual(proc.returncode, 2)
            self.assertIn("No images", proc.stderr)

    def test_baseline_deltas_are_printed(self):
        with tempfile.TemporaryDirectory() as tmp:
            own = Path(tmp) / "own"
            empty = Path(tmp) / "reference"
            own.mkdir()
            empty.mkdir()
            from PIL import Image
            Image.fromarray((solid(40, 40, "#E31F26") * 255).astype("uint8")).save(
                own / "render.png")
            first = Path(tmp) / "a.json"
            self.assertEqual(
                self._run("--reference", str(empty), "--own", str(own),
                          "--json", str(first)).returncode, 0)
            second = self._run("--reference", str(empty), "--own", str(own),
                               "--baseline", str(first))
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertIn("vs baseline", second.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
