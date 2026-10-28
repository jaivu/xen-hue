"""The slider continuity audit must find real steps and ignore steep slopes.

scripts/slider_audit.py exists because moving a slider must not jump a swatch to
an unrelated colour. The tests pin the properties that make its output
trustworthy:

* a real hard step is reported as a step (synthetic palette + bisection probe);
* a merely steep stretch (the cube root of OKLab near black) is NOT reported as
  a step, because the finite-difference probe goes to zero there;
* the old neutral-colour cut at hsv s 0.12 is gone: the anchor scan through that
  band must now be a slope (the gate is smoothstep 0.10..0.14), not a step.

They also pin the OKLab metric and the CLI contract so the tool keeps working
as a standalone command.
"""
import importlib.util
import json
import math
import subprocess
import sys
import tempfile
import types
import unittest
import unittest.mock
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]

# ── kernel bootstrap (same pattern as test_hue_journey_engine.py) ────────────
for _name, _path in (("xhpkg", _ROOT), ("xhpkg.compute", _ROOT / "compute"),
                     ("xhpkg.core", _ROOT / "core")):
    _pkg = types.ModuleType(_name)
    _pkg.__path__ = [str(_path)]
    sys.modules[_name] = _pkg
_ck = importlib.import_module("xhpkg.compute.color_kernel")

# ── the audit script (not a package, load by path) ──────────────────────────
_SCRIPT = _ROOT / "scripts" / "slider_audit.py"
_spec = importlib.util.spec_from_file_location("slider_audit", str(_SCRIPT))
audit = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(audit)

ANCHORS = {"blue": audit.ANCHORS["blue"]}


def gate_config(**overrides):
    """A material where the neutral gate actually does something."""
    p = audit.defaults()
    p.update(sss=0.55, sss_warmth=True)
    p.update(overrides)
    return p


class TestMetric(unittest.TestCase):
    def test_oklab_distance_matches_the_kernel(self):
        a = (0.9, 0.3, 0.2)
        b = (0.2, 0.4, 0.8)
        la, ha, ca = _ck.rgb_to_oklch(*a)
        lb, hb, cb = _ck.rgb_to_oklch(*b)
        want = math.sqrt((la - lb) ** 2
                         + (ca * math.cos(ha) - cb * math.cos(hb)) ** 2
                         + (ca * math.sin(ha) - cb * math.sin(hb)) ** 2)
        self.assertAlmostEqual(audit.de(a, b), want, places=12)

    def test_hue_delta_ignores_near_neutral_colours(self):
        grey = (0.5, 0.5, 0.5)
        self.assertEqual(audit.hue_delta(grey, (0.5, 0.4, 0.6)), 0.0)

    def test_clamp_detection(self):
        self.assertTrue(audit.any_clamped((1.0, 0.0, 0.5)))
        self.assertFalse(audit.any_clamped((0.5, 0.4, 0.3)))


class TestSyntheticSequence(unittest.TestCase):
    def _seq(self, colours):
        return [(float(i), {"a": (["X"], [c])}) for i, c in enumerate(colours)]

    def test_a_single_step_dominates_the_median(self):
        dark = (0.30, 0.30, 0.30)
        seq = self._seq([dark] * 5 + [(0.60, 0.30, 0.30)] + [(0.60, 0.30, 0.30)] * 5)
        s = audit.summarise(audit.measure(seq, {"a": None}), len(seq))
        self.assertGreater(s["ratio"], 10.0)
        self.assertGreater(s["worst"], 0.1)

    def test_a_smooth_sequence_has_no_spike(self):
        seq = self._seq([(i / 20, 0.5, 0.5) for i in range(21)])
        s = audit.summarise(audit.measure(seq, {"a": None}), 21)
        self.assertLess(s["ratio"], 1.5)


class TestGate(unittest.TestCase):
    def test_neutral_band_has_no_step(self):
        """The gate is now smoothstep 0.10..0.14, so the scan is a slope.

        A 1% change of the local colour may move the palette a little, but it
        must not stay that far apart when the interval is bisected.
        """
        p = gate_config()
        rows = audit.anchor_scan(p, samples=101)
        crossed = [r for r in rows
                   if (r["s0"] - 0.12) * (r["s1"] - 0.12) <= 0.0]
        self.assertTrue(crossed, "the scan must bracket hsv s 0.12")
        row = crossed[0]
        self.assertLess(row["d"], 0.03, "the band must not jump a swatch")

        # Bisect the crossing interval: a step keeps its size, a slope collapses.
        fine = audit.anchor_probe(p, row["c0"], row["c1"])
        self.assertLess(fine, 0.005,
                        f"still a step under bisection: dE {fine:.4f}")

        # The fade must still be doing something across the band.
        labels_lo, cols_lo = audit.build_palette(p, row["anchor"][0])
        _, cols_hi = audit.build_palette(p, row["anchor"][1])
        moved = [lbl for lbl, a, b in zip(labels_lo, cols_lo, cols_hi)
                 if audit.de(a, b) > 0.01]
        self.assertTrue(moved, "the band must move the palette gradually")
        # the local colour itself barely moves: the palette moved, not the input
        a0, a1 = row["anchor"]
        self.assertLess(audit.de(a0, a1), 0.01)

    def test_anchor_probe_still_detects_a_hard_gate(self):
        red, blue = (0.9, 0.1, 0.1), (0.1, 0.1, 0.9)

        def fake_palette(p, anchor):
            return ["R1", "Shadow chip"], [red if anchor[2] < 0.51 else blue] * 2

        with unittest.mock.patch.object(audit, "build_palette", fake_palette):
            fine = audit.anchor_probe(audit.defaults(), 0.005, 0.02)
        self.assertGreater(fine, 0.3, "a hard cut must survive bisection")

    def test_the_same_scan_is_smooth_when_the_effects_are_off(self):
        rows = audit.anchor_scan(audit.defaults(), samples=101)
        worst = max(rows, key=lambda r: r["d"])
        self.assertLess(worst["d"], 0.01,
                        "with SSS/saturation effects off the gate must be invisible")

    def test_sss_warmth_moves_the_shadow_half_of_the_ramp(self):
        """A saturated local still gets the full effect (weight 1.0)."""
        amp = gate_config()
        base = gate_config(sss_warmth=False)
        labels, warm = audit.build_palette(amp, audit.ANCHORS["blue"])
        _, plain = audit.build_palette(base, audit.ANCHORS["blue"])
        ramp = [(lbl, audit.de(a, b))
                for lbl, a, b in zip(labels, warm, plain)
                if lbl[1:].isdigit() and lbl.startswith("R")]
        shadow_half = [d for lbl, d in ramp if int(lbl[1:]) <= len(ramp) // 2]
        lit_half = [d for lbl, d in ramp if int(lbl[1:]) > len(ramp) // 2]
        self.assertGreaterEqual(sum(1 for d in shadow_half if d > 0.002), 3)
        self.assertGreater(max(shadow_half), max(lit_half),
                           "SSS warmth is a shadow-side effect")


class TestNeutralWeight(unittest.TestCase):
    def test_endpoints_and_monotonicity(self):
        w = _ck.neutral_weight
        self.assertEqual(w(0.0), 0.0)
        self.assertEqual(w(_ck.NEUTRAL_SAT_LO), 0.0)
        self.assertEqual(w(_ck.NEUTRAL_SAT_HI), 1.0)
        self.assertEqual(w(1.0), 1.0)
        prev = -1.0
        for i in range(41):
            s = i / 40
            cur = w(s)
            self.assertGreaterEqual(cur, prev)
            self.assertGreaterEqual(cur, 0.0)
            self.assertLessEqual(cur, 1.0)
            prev = cur

    def test_midpoint_is_half(self):
        mid = 0.5 * (_ck.NEUTRAL_SAT_LO + _ck.NEUTRAL_SAT_HI)
        self.assertAlmostEqual(_ck.neutral_weight(mid), 0.5, places=12)


class TestStepVersusSlope(unittest.TestCase):
    def test_near_black_is_steep_but_continuous(self):
        """AO at 0 is steep (OKLab cube root), not a discontinuity."""
        p = audit.defaults()
        seq = audit.sweep(p, "ao", 0.0, 1.0, audit._set, 21, ANCHORS)
        intervals = audit.measure(seq, ANCHORS)
        s = audit.summarise(intervals, 21)
        probe = audit.probe_worst_intervals(p, "ao", 0.0, 1.0, audit._set,
                                            intervals, ANCHORS)
        self.assertGreater(s["worst"], 0.02, "the near-black stretch does move")
        self.assertLess(probe["dE"], 0.01,
                        "but within 0.01% of travel it is continuous")

    def test_a_real_step_survives_the_probe(self):
        """A hard step must keep its distance at 1e-4 of the range."""
        red, blue = (0.9, 0.1, 0.1), (0.1, 0.1, 0.9)

        def fake_palette(p, anchor):
            return ["R1"], [red if p["ao"] < 0.5 else blue]

        with unittest.mock.patch.object(audit, "build_palette", fake_palette):
            probe = audit.probe_jump(audit.defaults(), "ao", audit._set,
                                     0.0, 1.0, ANCHORS)
        self.assertGreater(probe["dE"], 0.3)
        self.assertIn("R1", probe["where"])


class TestCommandLine(unittest.TestCase):
    def _run(self, *args):
        return subprocess.run([sys.executable, str(_SCRIPT), *args],
                              capture_output=True, text=True, timeout=300)

    def test_cli_runs_and_writes_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "run.json"
            proc = self._run("--samples", "11", "--only", "Exposure",
                             "--anchors", "blue", "--json", str(out))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("SLIDER CONTINUITY AUDIT", proc.stdout)
            self.assertIn("ANCHOR SCAN", proc.stdout)
            data = json.loads(out.read_text())
            self.assertIn("Exposure EV", data["sliders"])
            self.assertNotIn("STEP", proc.stdout,
                             "a continuous slider must not be flagged as a step")

    def test_cli_rejects_an_unknown_anchor(self):
        proc = self._run("--samples", "5", "--anchors", "nope")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("unknown anchors", proc.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
