"""gamut_max_chroma: keep the fast solver honest against the 40-step bisection.

Contract (both gamuts, full sweeps):
  a. the result is inside the gamut (same predicate as the solver);
  b. L >= 0.08: |new - ref| <= 1e-9 and identical 8-bit output;
  c. L <  0.08: |new - ref| <= 7e-3 and at most 1 LSB per channel, at the
     boundary and after project_to_gamut(L, max(new, ref) + 0.05, h);
  d. no ordering: the near-black tolerance band lets either solver land on the
     interval or on the spurious island, so neither is always larger. At L=0.015
     the reference returns the island top; at L=0.026 the new solver does.
Anything worse than (b)/(c) is a STOP, not a threshold to loosen.

compute/oklch.py is kernel-private: it is reached through the package (see OKLCH
below), never imported directly, because scripts/audit_color_kernel.py forbids
that outside the gateway.
"""
import math, os, random, sys, time, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
pkg = types.ModuleType("xhpkg"); pkg.__path__ = [ROOT]; sys.modules["xhpkg"] = pkg
comp = types.ModuleType("xhpkg.compute"); comp.__path__ = [os.path.join(ROOT, "compute")]
sys.modules["xhpkg.compute"] = comp
from xhpkg import geometry as G
from xhpkg.compute import color_kernel as K, ldt_physical as P, shading_ramp as SR

OKLCH = sys.modules["xhpkg.compute.oklch"]
solver, reference = K.gamut_max_chroma, K._gamut_max_chroma_bisect
GAMUTS = (("sRGB", OKLCH._oklch_to_linear_rgb), ("P3", K._oklch_to_linear_p3))
EPS = 1e-6
DARK_LIMIT = 0.08          # from here up, exact agreement with the bisection is required
ISLAND_DC = 7e-3           # near-black gap/island: both solvers pick a valid boundary
ISLAND_LSB = 1             # ... and in the darkest corners the 8-bit colour moves by 1
L_EDGES = (0.0, 1e-6, 1e-3, 0.5, 0.999, 1 - 1e-6, 1.0)
L_SWEEPS = (0.01, 0.1, 0.35, 0.5, 0.65, 0.9, 0.99)
# The six seed bisections matter here: five seeds reintroduce ~3.7e-3 errors at
# the L=0.01 island hues. Do not shorten the seed.
DARK_SWEEP = tuple(0.001 + i * 0.079 / 79 for i in range(80))
# Traced regressions, in both divergence directions; the last two are 1-LSB cases.
#   L=0.015: feasible [0, 0.009616] + gap + island [0.011420, 0.012248]. The
#            reference's steps hop the gap and return the island top 0.012247;
#            the new solver returns the first boundary 0.009615.
#   L=0.026: feasible [0, 0.016228] + gap [0.016228, 0.017645] + island
#            [0.017645, 0.018627]. The reference's step lands IN the gap and
#            returns 0.016228; the new solver's bracket contains the island and
#            returns its top 0.018627. Opposite direction on purpose.
#   L=0.031, L=0.049: same island structure, and the resulting colours differ by
#            exactly 1/255 in blue: (0,0,0) vs (0,0,1) and (0,0,3) vs (0,0,4).
ISLAND_EXAMPLES = (("sRGB", 0.015, 4.50294947014537),
                   ("sRGB", 0.026, 4.590215932745087),
                   ("sRGB", 0.031, 4.598942579005058),
                   ("sRGB", 0.049, 4.60766922526503))


def _counted(fn):
    calls = [0]

    def wrapped(L, C, h):
        calls[0] += 1
        return fn(L, C, h)
    return wrapped, calls


def _cases():
    """20,000 random (L, h), the edge lightnesses, and 3600-step hue sweeps."""
    rnd = random.Random(7)
    out = [(rnd.random(), rnd.uniform(0.0, 2 * math.pi)) for _ in range(20000)]
    out += [(L, rnd.uniform(0.0, 2 * math.pi)) for L in L_EDGES for _ in range(360)]
    out += [(L, i * 2 * math.pi / 3600) for L in L_SWEEPS for i in range(3600)]
    return out


def _in_gamut(fn, L, C, h):
    return all(-EPS <= ch <= 1.0 + EPS for ch in fn(L, C, h))


def _encode8(fn, L, C, h):
    """The 8-bit colour of an OKLCH boundary in the gamut's own encoding.

    Mirrors render_bgra / _srgb_to_p3_widened: clamp the linear channels at 0,
    gamma-encode, clamp to [0, 1], truncate to 8 bits.
    """
    return tuple(int(max(0.0, min(1.0, K.linear_to_srgb(max(0.0, v)))) * 255)
                 for v in fn(L, C, h))


def _lsb(a, b):
    return max(abs(x - y) for x, y in zip(a, b))


def _patched(module, name, fn):
    old = getattr(module, name)
    setattr(module, name, fn)
    return old


def _project8(fn, L, h, C):
    """project_to_gamut with the new solver, then with the reference (patched)."""
    got = OKLCH.project_to_gamut(L, C, h, fn)[1]
    old_impl = _patched(OKLCH, "gamut_max_chroma", reference)
    try:
        want = OKLCH.project_to_gamut(L, C, h, fn)[1]
    finally:
        OKLCH.gamut_max_chroma = old_impl
    return got, want


def _check_case(name, fn, L, h):
    """Properties (a)-(d) for one (L, h). Returns (|dC|, 8-bit LSB)."""
    got, want = solver(L, h, fn), reference(L, h, fn)
    assert got <= 0.6, (name, L, h, got)
    assert _in_gamut(fn, L, got, h), (name, L, h, got, fn(L, got, h))
    delta = abs(got - want)
    lsb = _lsb(_encode8(fn, L, got, h), _encode8(fn, L, want, h))
    if L >= DARK_LIMIT:
        assert delta <= 1e-9, (f"STOP: divergence outside the dark cusp at L={L!r} "
                               f"h={h!r} ({name}): |dC|={delta:.3e}")
        assert lsb == 0, (f"STOP: 8-bit differs outside the dark cusp at L={L!r} "
                          f"h={h!r} ({name}): {lsb}/255")
        return delta, lsb
    assert delta <= ISLAND_DC, (f"STOP: island divergence {delta:.3e} > {ISLAND_DC} "
                                f"at L={L!r} h={h!r} ({name})")
    assert lsb <= ISLAND_LSB, (f"STOP: island 8-bit differs by {lsb}/255 at the "
                               f"boundary, L={L!r} h={h!r} ({name})")
    got_p, want_p = _project8(fn, L, h, max(got, want) + 0.05)
    lsb_p = _lsb(_encode8(fn, L, got_p, h), _encode8(fn, L, want_p, h))
    assert lsb_p <= ISLAND_LSB, (f"STOP: island 8-bit differs by {lsb_p}/255 after "
                                 f"project_to_gamut, L={L!r} h={h!r} ({name})")
    return delta, max(lsb, lsb_p)


def test_matches_reference_on_random_edges_and_hue_sweeps():
    cases = _cases()
    for name, fn in GAMUTS:
        worst, wc = 0.0, None
        for L, h in cases:
            got = solver(L, h, fn)
            d = abs(got - reference(L, h, fn))
            if d > worst:
                worst, wc = d, (L, h)
            assert got <= 0.6, (name, L, h, got)
            assert _in_gamut(fn, L, got, h), (name, L, h, got, fn(L, got, h))
        assert worst <= 1e-9, f"{name}: max |dC| {worst:.3e} at {wc} over {len(cases)} cases"


def test_full_range_sweep_is_in_gamut_and_8bit_identical():
    """L 0..1 in 0.0005 steps x 720 hues, both gamuts, plus the edge lightnesses."""
    for name, fn in GAMUTS:
        points = []
        worst_dc, worst_lsb, worst_at = 0.0, 0, None
        for i in range(2001):
            L = i * 0.0005
            for k in range(720):
                h = k * 2 * math.pi / 720
                delta, lsb = _check_case(name, fn, L, h)
                if delta > 1e-9:
                    points.append(L)
                    if delta > worst_dc:
                        worst_dc, worst_at = delta, (L, h)
                worst_lsb = max(worst_lsb, lsb)
        for L in L_EDGES:
            for k in range(720):
                h = k * 2 * math.pi / 720
                delta, lsb = _check_case(name, fn, L, h)
                if delta > 1e-9:
                    points.append(L)
                worst_lsb = max(worst_lsb, lsb)
        assert not points or max(points) < DARK_LIMIT, (name, min(points), max(points))
        print(f"    {name}: {len(points)} divergent points, "
              f"L {min(points) if points else '-'}..{max(points) if points else '-'}, "
              f"worst |dC| {worst_dc:.2e}" + (f" at {worst_at}" if worst_at else "") +
              f", worst 8-bit {worst_lsb}/255")


def test_dark_cusp_regression_examples():
    """The traced island points must keep their documented behaviour."""
    for name, L, h in ISLAND_EXAMPLES:
        fn = dict(GAMUTS)[name]
        delta, lsb = _check_case(name, fn, L, h)
        assert delta > 1e-9, (f"the island example ({name}, L={L}, h={h}) no longer "
                              f"diverges: the gap/island path is gone, re-trace before "
                              f"changing the seeds")
        assert lsb <= ISLAND_LSB, (name, L, h, lsb)


def test_evaluation_budget():
    cases = _cases()
    for name, fn in GAMUTS:
        total = peak = 0
        for L, h in cases:
            counted, calls = _counted(fn)
            solver(L, h, counted)
            total += calls[0]
            peak = max(peak, calls[0])
        mean = total / len(cases)
        assert mean <= 14, f"{name}: {mean:.2f} to_linear calls per solve (budget 14)"
        assert peak <= 45, f"{name}: {peak} to_linear calls for one solve (budget 45)"


def test_zero_chroma_early_out():
    outside = lambda L, C, h: (1.4, 0.5, 0.5)
    assert solver(0.5, 1.0, outside) == 0.0
    counted, calls = _counted(outside)
    assert solver(0.5, 1.0, counted) == 0.0 and calls[0] == 1
    assert solver(1.2, 0.3) == 0.0                     # L above the sRGB cube: C=0 is outside


def test_downstream_8bit_parity_outside_the_dark_band():
    """20,000 in-range colours with L >= 0.08: identical 8-bit output everywhere."""
    rnd = random.Random(5)
    colours = []
    while len(colours) < 20000:
        c = (rnd.random(), rnd.random(), rnd.random())
        if K.rgb_to_oklch(*c)[0] >= DARK_LIMIT:
            colours.append(c)

    # project_to_gamut in both gamuts (rgb_to_oklch returns (L, hue, chroma)).
    worst = 0.0
    for name, fn in GAMUTS:
        new = [OKLCH.project_to_gamut(L, C, H, fn)
               for L, H, C in (K.rgb_to_oklch(*c) for c in colours)]
        old_impl = _patched(OKLCH, "gamut_max_chroma", reference)
        try:
            old = [OKLCH.project_to_gamut(L, C, H, fn)
                   for L, H, C in (K.rgb_to_oklch(*c) for c in colours)]
        finally:
            OKLCH.gamut_max_chroma = old_impl
        worst = max(worst, max(abs(a - b) for c, d in zip(new, old) for a, b in zip(c, d)))
        for c, d in zip(new, old):
            assert _encode8(fn, c[0], c[1], c[2]) == _encode8(fn, d[0], d[1], d[2]), \
                f"STOP: project_to_gamut 8-bit differs for {c} vs {d} ({name})"
    assert worst <= 1e-8, f"project_to_gamut drifts by {worst:.3e}"

    # srgb_to_p3_widened (the P3 button).
    new = [SR.srgb_to_p3_widened(c) for c in colours]
    old_impl = _patched(SR, "gamut_max_chroma", reference)
    try:
        old = [SR.srgb_to_p3_widened(c) for c in colours]
    finally:
        SR.gamut_max_chroma = old_impl
    worst = max(abs(a - b) for c, d in zip(new, old) for a, b in zip(c, d))
    assert worst <= 1e-8, f"srgb_to_p3_widened drifts by {worst:.3e}"
    assert [(int(a * 255), int(b * 255), int(c * 255)) for a, b, c in new] == \
           [(int(a * 255), int(b * 255), int(c * 255)) for a, b, c in old], \
           "STOP: srgb_to_p3_widened 8-bit differs"


def test_ramp_cube_and_render_are_8bit_identical():
    lt = P.Lighting(key_rgb=(1, .953, .881), key_i=.7, amb_rgb=(.723, .864, 1), amb_i=.2,
                    ground_rgb=(1, .9216, .8235), bounce_i=.2, rim=0.6, to_p3=True)
    bases = [(.55, .37, .29), (.50, .54, .64), (.87, .44, .15)]
    unit = [G.front_unit(-1 + 2 * i / 12, -1 + 2 * j / 12) for i in range(13) for j in range(13)]
    new_cube = [P.cube_rgb(b, *u, lt) for b in bases for u in unit]
    new_render = []
    for base in bases:
        P._ramp_cached.cache_clear()
        new_render.append(P.render_bgra(base, lt, 36, 32))
    old_impl = _patched(SR, "gamut_max_chroma", reference)
    try:
        old_cube = [P.cube_rgb(b, *u, lt) for b in bases for u in unit]
        old_render = []
        for base in bases:
            P._ramp_cached.cache_clear()
            old_render.append(P.render_bgra(base, lt, 36, 32))
    finally:
        SR.gamut_max_chroma = old_impl
        P._ramp_cached.cache_clear()
    for a, b in zip(new_cube, old_cube):
        assert tuple(int(v * 255) for v in a) == tuple(int(v * 255) for v in b), \
            f"STOP: cube colour 8-bit differs: {a} vs {b}"
    for base, a, b in zip(bases, new_render, old_render):
        assert a == b, f"STOP: render of {base} differs from the reference"


def test_faster_than_bisection():
    rnd = random.Random(11)
    pts = [(rnd.random(), rnd.uniform(0.0, 2 * math.pi)) for _ in range(2000)]
    for name, fn in GAMUTS:
        ratios = []
        for _ in range(5):                          # interleaved median-of-5
            t0 = time.perf_counter()
            for L, h in pts:
                reference(L, h, fn)
            ref_s = time.perf_counter() - t0
            t0 = time.perf_counter()
            for L, h in pts:
                solver(L, h, fn)
            new_s = time.perf_counter() - t0
            ratios.append(ref_s / new_s)
        ratios.sort()
        median = ratios[len(ratios) // 2]
        assert median >= 2.0, (f"{name}: median {median:.2f}x faster than the 41-eval "
                              f"bisection (samples {[round(r, 2) for r in ratios]})")
        print(f"    {name}: median {median:.2f}x faster "
              f"(samples {[round(r, 2) for r in ratios]})")


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"): f()
    print("test_gamut_max_chroma: PASS")
