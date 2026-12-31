#!/usr/bin/env python3
"""The committed gate-level SAR-sequencer replay testbenches must match a
fresh run of `design/sar-logic/flow/gen_sar_ctrl_gates_tb.py` (issue #273).

    python3 -m unittest discover -s sim/tests -v

Same "generator is the source of truth, diff a fresh run against the
committed artifact" discipline as `test_sar_logic_netlist.py` (rung-1 ideal
model) and `test_sar_ctrl_gate_netlist.py` (the gate netlist itself, issue
#272), applied to the gate-level replay testbenches this issue adds.

## Why this test SKIPS (not fails) without a PDK, but does NOT need `klt`

`gen_sar_ctrl_gates_tb.py` translates the already-committed gate netlist
(`design/sar-logic/flow/sar_ctrl/netlist/sar_ctrl.mcu7t5v0.synth.v`) into
SPICE via `gate_netlist_to_spice.py` -- pure Python, no external tool. It
DOES need the gf180mcu PDK's own standard-cell SPICE library text
(`libs.ref/gf180mcu_fd_sc_mcu7t5v0/spice/gf180mcu_fd_sc_mcu7t5v0.spice`) as
an input, which `.github/workflows/ci.yml`'s default PR path does not
install (same constraint `test_sar_ctrl_gate_netlist.py`'s own docstring
explains). Unlike that sibling test, this one does NOT need `klt`/Yosys at
all -- so it is one step closer to running on the headless PR path than the
netlist-synthesis check is, and should move there first if/when the PDK
itself becomes CI-installable independently of `klt`.

## Per-loop timing decks (issue #311)

`gen_sar_ctrl_gates_tb.py` emits the gate-level timing deck in two
compositions: the original five-loop
`sim/sar-logic-timing-gates/testbench/tb_sar_logic_timing_gates.spice`, and
one single-loop deck per tag under
`sim/sar-logic-timing-gates-<tag>/testbench/`. The split exists because
ngspice advances one GLOBAL timestep per deck, so five clock-sharing
`sar_ctrl_a` instances in one file force each other's step down to the union
of their switching activity -- ~100x the per-simulated-ns cost of one loop
alone (`sim/sar-logic-timing-gates/investigations/
20260917-issue-303-five-loop-composition-cost.md`).

The whole point of that split is that it is a **composition** change and not
a modelling change, so the tests below assert exactly that, on the committed
artifacts and without a PDK:

- `PerLoopTimingDeckCompositionTests` -- each per-loop deck contains exactly
  one `* ---- loop <tag> ----` block and that block is **byte-identical** to
  the corresponding block of the five-loop deck, and the five-loop deck
  still carries all five.
- `PerLoopManifestBoundsTests` -- the five per-loop `tb.json` manifests
  partition the five-loop manifest's `measure`/`checks` exactly: same nine
  measurement names, same expressions, same numeric limits (descriptions may
  differ), same PVT axes and same `tran` line, with `bad` still the negative
  control whose check asserts the conversion IS wrong.

If either property is broken, the split has stopped being a re-composition
of the ratified deck and has become a different experiment.
"""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
GEN = REPO / "design" / "sar-logic" / "flow" / "gen_sar_ctrl_gates_tb.py"

#: Issue #311: the five loops of the gate-level timing deck, in emission
#: order. Mirrors `gen_sar_logic.TIMING_LOOP_TAGS` -- deliberately restated
#: here rather than imported, so the no-PDK half of this file (which never
#: execs the generator module) can use it too, and so a silent reordering or
#: renaming upstream shows up as a test failure rather than as a test that
#: quietly checks a different set.
TIMING_LOOP_TAGS = ("ok", "lt", "xl", "bad", "tie")
FIVE_LOOP_SLUG = "sar-logic-timing-gates"
FIVE_LOOP_DECK = f"sim/{FIVE_LOOP_SLUG}/testbench/tb_sar_logic_timing_gates.spice"


def _per_loop_slug(tag: str) -> str:
    return f"{FIVE_LOOP_SLUG}-{tag}"


def _per_loop_deck(tag: str) -> str:
    return (
        f"sim/{_per_loop_slug(tag)}/testbench/"
        f"tb_sar_logic_timing_gates_{tag}.spice"
    )


def _enable_lets(tag: str) -> list[str]:
    return [
        f"let {tag}_en = (time ge 1e-07) * (time le 1.5e-06) * "
        f"(v({tag}_drdy) gt v(vdd_gate)/2) * (v({tag}_drdyg) gt v(vdd_gate)/2)",
        f"let {tag}_en_max = vecmax({tag}_en)",
    ]


def _manifest(slug: str) -> dict:
    return json.loads((REPO / "sim" / slug / "testbench" / "tb.json").read_text())


def _loop_blocks(lines: list[str]) -> dict[str, list[str]]:
    """Split a timing deck's text into its `* ---- loop <tag> ----` blocks.

    A block runs from its own marker to the next marker, or -- for the last
    loop in the deck -- to the `.global vdd_gate` declaration (and the
    comment paragraph that introduces it) which separates the loop region
    from the standard-cell subckt library `_assemble()` appends after it.
    Trailing blank lines are dropped so the blocks of a five-loop and a
    one-loop deck are directly comparable.
    """
    starts = [
        (i, line.split()[3])
        for i, line in enumerate(lines)
        if line.startswith("* ---- loop ")
    ]
    blocks: dict[str, list[str]] = {}
    for n, (i, tag) in enumerate(starts):
        if n + 1 < len(starts):
            end = starts[n + 1][0]
        else:
            end = next(
                (
                    j
                    for j in range(i, len(lines))
                    if lines[j].startswith((".global", "* Externally-supplied"))
                ),
                len(lines),
            )
        block = lines[i:end]
        while block and not block[-1].strip():
            block.pop()
        blocks[tag] = block
    return blocks

_spec = importlib.util.spec_from_file_location("gen_sar_ctrl_gates_tb", GEN)
gen_gates = importlib.util.module_from_spec(_spec)
sys.modules["gen_sar_ctrl_gates_tb"] = gen_gates


def _pdk_available() -> bool:
    sys.path.insert(0, str(REPO))
    from sim.harness.pdk import PdkNotFound, find_pdk  # noqa: PLC0415

    try:
        find_pdk()
    except PdkNotFound:
        return False
    return True


class GateTbDriftTests(unittest.TestCase):
    """PDK-dependent -- see module docstring for why this SKIPS (not fails)
    without one."""

    @classmethod
    def setUpClass(cls):
        if not REPO.joinpath(
            "design", "sar-logic", "flow", "sar_ctrl", "netlist", "sar_ctrl.mcu7t5v0.synth.v"
        ).is_file():
            raise unittest.SkipTest("committed gate netlist missing -- run synth_sar_ctrl.py (issue #272)")
        if not _pdk_available():
            raise unittest.SkipTest(
                "gf180mcu PDK not resolvable -- see sim/harness/pdk.py and docs/environment-setup.md"
            )
        _spec.loader.exec_module(gen_gates)
        for name, (rel, _fn) in gen_gates.TARGETS.items():
            if not (REPO / rel).is_file():
                raise AssertionError(f"committed gate-level testbench missing for {name}: {rel}")

    def test_committed_testbenches_match_a_fresh_generation(self):
        for name, (rel, fn) in sorted(gen_gates.TARGETS.items()):
            with self.subTest(target=name):
                path = REPO / rel
                self.assertEqual(
                    path.read_text(),
                    fn(),
                    f"{rel} is stale -- run: python3 {GEN.relative_to(REPO)}",
                )

    def test_check_mode_agrees(self):
        self.assertEqual(gen_gates.main(["--check"]), 0)

    def test_targets_cover_the_five_loop_deck_and_every_per_loop_deck(self):
        """Issue #311: adding a loop tag upstream without giving it its own
        target would silently leave one fifth of the timing claim ungenerated
        (and, worse, unscored) -- so the target set is asserted exactly."""
        expected = {
            "functional-gates":
                "sim/sar-logic-functional-gates/testbench/"
                "tb_sar_logic_functional_gates.spice",
            "timing-gates": FIVE_LOOP_DECK,
        }
        for tag in TIMING_LOOP_TAGS:
            expected[f"timing-gates-{tag}"] = _per_loop_deck(tag)
        self.assertEqual(
            expected,
            {name: rel for name, (rel, _fn) in gen_gates.TARGETS.items()},
        )

    def test_default_loop_tags_reproduce_the_five_loop_deck(self):
        """The decomposition must be opt-in: `timing_gates()` with no
        `loop_tags` is still byte-for-byte the ratified five-loop deck."""
        self.assertEqual(
            (REPO / FIVE_LOOP_DECK).read_text(),
            gen_gates.timing_gates(loop_tags=TIMING_LOOP_TAGS),
        )
        self.assertEqual(
            gen_gates.timing_gates(),
            gen_gates.timing_gates(loop_tags=TIMING_LOOP_TAGS),
        )

    def test_rung1_ideal_timing_deck_is_unaffected(self):
        """`gen_sar_logic.timing()` shares `_timing_body` with the gate-level
        generator; issue #311 added a parameter to it, and the rung-1 ideal
        deck's committed text must not have moved by one byte."""
        sys.path.insert(0, str(REPO / "design" / "sar-logic"))
        import gen_sar_logic as gen  # noqa: PLC0415

        self.assertEqual(TIMING_LOOP_TAGS, gen.TIMING_LOOP_TAGS)
        rel = "sim/sar-logic-timing/testbench/tb_sar_logic_timing.spice"
        if not (REPO / rel).is_file():
            self.skipTest(f"{rel} not present")
        self.assertEqual((REPO / rel).read_text(), gen.timing())

    def test_unknown_or_empty_loop_tags_are_rejected(self):
        """A typo'd tag must not silently emit a deck with fewer loops than
        the caller asked for -- that would score a partial claim as a whole
        one."""
        sys.path.insert(0, str(REPO / "design" / "sar-logic"))
        import gen_sar_logic as gen  # noqa: PLC0415

        with self.assertRaises(ValueError):
            gen._timing_body(loop_tags=())
        with self.assertRaises(ValueError):
            gen._timing_body(loop_tags=("ok", "nosuchloop"))


class GateTbFragmentRuleTests(unittest.TestCase):
    """The generated fragments must stay loadable by the corner runner --
    same guard `test_sar_logic_netlist.py`'s `NetlistFragmentRuleTests`
    applies to the rung-1 fragments, applied here to the gate-level ones.
    This half needs no PDK: it only inspects the already-committed files."""

    def test_fragments_contain_no_forbidden_directives(self):
        sys.path.insert(0, str(REPO / "sim"))
        from harness.testbench import FORBIDDEN_DIRECTIVES  # noqa: PLC0415

        decks = [
            "sim/sar-logic-functional-gates/testbench/tb_sar_logic_functional_gates.spice",
            FIVE_LOOP_DECK,
            *(_per_loop_deck(tag) for tag in TIMING_LOOP_TAGS),
        ]
        for rel in decks:
            path = REPO / rel
            if not path.is_file():
                self.skipTest(f"{rel} not committed yet")
            with self.subTest(target=rel):
                for lineno, raw in enumerate(path.read_text().splitlines(), start=1):
                    directive = raw.strip().split()[0].lower() if raw.strip() else ""
                    self.assertNotIn(
                        directive,
                        FORBIDDEN_DIRECTIVES,
                        f"{rel}:{lineno} uses {directive}, which the harness rejects",
                    )

    def test_manifests_load_cleanly(self):
        sys.path.insert(0, str(REPO))
        from sim.harness.testbench import load  # noqa: PLC0415

        slugs = [
            "sar-logic-functional-gates",
            FIVE_LOOP_SLUG,
            *(_per_loop_slug(tag) for tag in TIMING_LOOP_TAGS),
        ]
        for slug in slugs:
            with self.subTest(slug=slug):
                tb = load(REPO / "sim" / slug)
                self.assertEqual(tb.corners, ("mos",))
                self.assertEqual(tb.temperatures_c, (-40.0, 27.0, 125.0))


class PerLoopTimingDeckCompositionTests(unittest.TestCase):
    """Issue #311: the per-loop timing decks are a RE-COMPOSITION of the
    ratified five-loop deck, not a re-modelling of it.

    That distinction is the entire licence for scoring the split decks
    against the five-loop deck's ratified bounds, so it is asserted on the
    committed text rather than argued in a comment: each per-loop deck holds
    exactly one loop, and that loop's SPICE is byte-identical to the same
    loop in the five-loop deck. No PDK needed -- committed files only.
    """

    @classmethod
    def setUpClass(cls):
        missing = [
            rel
            for rel in (FIVE_LOOP_DECK, *(_per_loop_deck(t) for t in TIMING_LOOP_TAGS))
            if not (REPO / rel).is_file()
        ]
        if missing:
            raise unittest.SkipTest(f"timing deck(s) not committed yet: {missing}")
        cls.five = _loop_blocks((REPO / FIVE_LOOP_DECK).read_text().splitlines())

    def test_the_five_loop_deck_still_holds_all_five_loops(self):
        self.assertEqual(list(TIMING_LOOP_TAGS), list(self.five))

    def test_each_per_loop_deck_instantiates_exactly_one_loop(self):
        for tag in TIMING_LOOP_TAGS:
            with self.subTest(tag=tag):
                lines = (REPO / _per_loop_deck(tag)).read_text().splitlines()
                self.assertEqual([tag], list(_loop_blocks(lines)))
                for other in TIMING_LOOP_TAGS:
                    if other == tag:
                        continue
                    self.assertNotIn(
                        f"{other}_drdy", "\n".join(lines),
                        f"{_per_loop_deck(tag)} still references loop {other}'s "
                        "nodes -- the split leaked a second loop into this deck",
                    )

    def test_each_loop_block_is_byte_identical_to_the_five_loop_deck(self):
        for tag in TIMING_LOOP_TAGS:
            with self.subTest(tag=tag):
                lines = (REPO / _per_loop_deck(tag)).read_text().splitlines()
                self.assertEqual(
                    self.five[tag],
                    _loop_blocks(lines)[tag],
                    f"loop {tag} differs between {FIVE_LOOP_DECK} and "
                    f"{_per_loop_deck(tag)} -- the per-loop split has stopped "
                    "being a pure re-composition, so the five-loop deck's "
                    "ratified bounds no longer transfer to it",
                )

    def test_the_shared_pvt_preamble_and_clock_are_unchanged(self):
        """Everything ahead of the first loop (`.param` block, `.model`, the
        clock source) is the loops' shared environment; a per-loop deck that
        drifted here would be simulating a different stimulus."""
        five = (REPO / FIVE_LOOP_DECK).read_text().splitlines()
        head = five[: next(i for i, l in enumerate(five) if l.startswith("* ---- loop "))]
        preamble = [l for l in head if l.startswith((".param", ".model", "vclk "))]
        self.assertTrue(preamble, "five-loop deck preamble not found")
        for tag in TIMING_LOOP_TAGS:
            with self.subTest(tag=tag):
                lines = (REPO / _per_loop_deck(tag)).read_text().splitlines()
                self.assertEqual(
                    preamble,
                    [l for l in lines if l.startswith((".param", ".model", "vclk "))],
                )


class PerLoopManifestBoundsTests(unittest.TestCase):
    """Issue #311: the five per-loop `tb.json` manifests must PARTITION the
    five-loop manifest's measurements -- same names, same expressions, same
    numeric limits -- with nothing dropped, duplicated, widened or tightened.
    The one addition is issue #328's conversion-1 measurement, which the split
    decks carry and the five-loop cross-check deck does not.

    Issue #311 forbids changing any bound; this is the check that makes that
    prohibition enforceable rather than a promise. Descriptions are allowed
    to differ (each split manifest explains its own loop), numbers are not.
    No PDK needed -- committed files only.
    """

    @classmethod
    def setUpClass(cls):
        missing = [
            slug
            for slug in (FIVE_LOOP_SLUG, *(_per_loop_slug(t) for t in TIMING_LOOP_TAGS))
            if not (REPO / "sim" / slug / "testbench" / "tb.json").is_file()
        ]
        if missing:
            raise unittest.SkipTest(f"manifest(s) not committed yet: {missing}")
        cls.base = _manifest(FIVE_LOOP_SLUG)
        cls.split = {t: _manifest(_per_loop_slug(t)) for t in TIMING_LOOP_TAGS}

    #: Issue #328 (DR-0060): conversion 1 scored on its own, split decks only.
    FIRST_CONV = (
        "abs_err_first_conv", "tie_first_conv_deviation", "first_cmp_en",
    )

    @staticmethod
    def _limits(check: dict) -> dict:
        return {k: v for k, v in check.items() if k != "description"}

    def test_the_split_manifests_partition_the_measurements(self):
        seen: dict[str, str] = {}
        for tag, man in self.split.items():
            for name in man["measure"]:
                if name in self.FIRST_CONV:
                    continue
                self.assertNotIn(
                    name, seen,
                    f"{name} is measured by both {seen.get(name)} and {tag} -- "
                    "the split must partition the measurements, not duplicate them",
                )
                seen[name] = tag
        self.assertEqual(sorted(self.base["measure"]), sorted(seen))

    def test_every_measurement_expression_is_carried_over_unchanged(self):
        for tag, man in self.split.items():
            for name, expr in man["measure"].items():
                if name in self.FIRST_CONV:
                    continue
                with self.subTest(tag=tag, measurement=name):
                    self.assertEqual(self.base["measure"][name], expr)

    def test_every_bound_is_carried_over_unchanged(self):
        union = {}
        for man in self.split.values():
            for name, check in man["checks"].items():
                if name not in self.FIRST_CONV:
                    union[name] = self._limits(check)
        self.assertEqual(
            {n: self._limits(c) for n, c in self.base["checks"].items()},
            union,
            "issue #311 explicitly forbids changing any tb.json bound; a limit "
            "moved between the five-loop deck and the per-loop split",
        )

    def test_first_word_measurements_witness_the_comparison_enable(self):
        """A first-word error of 0 is vacuous unless the error was compared."""
        cases = [
            (man, tag, "first_cmp_en")
            for tag, man in self.split.items()
            if set(man["measure"]) & {"abs_err_first_conv", "tie_first_conv_deviation"}
        ]
        loaded = _manifest("sar-logic-functional-gates")
        cases += [(loaded, mode, f"first_cmp_en_{mode}") for mode in ("se", "df")]
        self.assertEqual(6, len(cases))
        for man, tag, name in cases:
            with self.subTest(tag=tag):
                for line in _enable_lets(tag):
                    self.assertIn(line, man["analyses"])
                self.assertEqual(f"{tag}_en_max", man["measure"][name])
                self.assertEqual({"min": 0.5}, self._limits(man["checks"][name]))

    @unittest.skipUnless(shutil.which("ngspice"), "ngspice not installed")
    def test_the_enable_witness_rejects_missing_and_short_ready_strobes(self):
        """A 450 ps strobe crosses the settled copy's edge threshold but never
        enables the comparison; a full-width strobe does."""
        strobes = {
            "missing": "0",
            "short": "pulse(0 3.3 1u 10p 10p 450p 10u)",
            "full": "pulse(0 3.3 1u 100p 100p 62.5n 10u)",
        }
        for label, source in strobes.items():
            with self.subTest(strobe=label), tempfile.TemporaryDirectory() as tmp:
                deck = Path(tmp) / "witness.spice"
                deck.write_text("\n".join([
                    "* first-word enable witness",
                    "vvdd vdd_gate 0 3.3",
                    f"vd ok_drdy 0 {source}",
                    "bdb ok_drdyb 0 V = v(ok_drdy)>1.65 ? 3.3 : 0",
                    "rg ok_drdyb ok_drdyg 1k",
                    "cg ok_drdyg 0 721.348f",
                    ".control",
                    "tran 50p 2u 0 50p",
                    *_enable_lets("ok"),
                    "echo witness $&ok_en_max",
                    ".endc",
                    ".end",
                ]) + "\n")
                out = subprocess.run(
                    ["ngspice", "-b", str(deck)], capture_output=True, text=True,
                    timeout=60, cwd=tmp,
                ).stdout
                got = re.search(r"^witness (\S+)", out, re.MULTILINE)
                self.assertIsNotNone(got, out)
                self.assertEqual(1.0 if label == "full" else 0.0, float(got.group(1)))

    def test_bad_stays_the_negative_control(self):
        check = self.split["bad"]["checks"]["abs_err_delay_70ns"]
        self.assertEqual({"min": 0.9}, self._limits(check))
        self.assertNotIn(
            "max", check,
            "`bad` must assert the conversion IS wrong -- a max bound here "
            "would turn the family's only negative control into a pass case",
        )

    def test_each_manifest_only_reads_its_own_loops_nodes(self):
        for tag, man in self.split.items():
            others = [t for t in TIMING_LOOP_TAGS if t != tag]
            for line in man["analyses"]:
                with self.subTest(tag=tag, analysis=line):
                    for other in others:
                        self.assertNotIn(
                            f"v({other}_", line,
                            f"{_per_loop_slug(tag)} measures loop {other}'s nodes, "
                            "which its own deck does not instantiate",
                        )

    def test_the_tran_line_and_pvt_axes_are_unchanged(self):
        for tag, man in self.split.items():
            with self.subTest(tag=tag):
                self.assertEqual(self.base["analyses"][0], man["analyses"][0])
                self.assertTrue(man["analyses"][0].startswith("tran "))
                for field in (
                    "nominal_supply_v",
                    "supply_tolerance",
                    "temperatures_c",
                    "corners",
                ):
                    self.assertEqual(self.base[field], man[field], field)

    def test_each_analysis_meas_name_is_used_and_each_measure_name_defined(self):
        for tag, man in self.split.items():
            defined = {
                line.split()[2]
                for line in man["analyses"]
                if line.lower().startswith("meas ")
            }
            used = set()
            for expr in man["measure"].values():
                used.update(n for n in defined if n in expr)
            with self.subTest(tag=tag):
                self.assertEqual(
                    defined, used,
                    f"{_per_loop_slug(tag)} runs meas lines no measurement reads "
                    "(or reads one it does not run) -- dead simulated time",
                )


class ComparatorOutputSlewTests(unittest.TestCase):
    """Issue #296: the UNDELAYED comparators in the gate-level decks must not
    drive a real standard-cell gate input from a zero-time ideal step.

    This is the structural half of #296's fix and it is asserted here, on the
    committed artifacts, because the failure it prevents is silent in code
    review: reverting the network re-introduces an ngspice
    `Timestep too small ... trouble with node "b<tag>cmp#branch"` abort that
    only shows up hours into a corner run. No PDK needed -- this only reads
    files that are already committed.

    Three separate properties, each of which #296 depends on:

    1. Every undelayed gate-level comparator reaches the DUT through the
       first-order network (`b...cmp -> <tag>_cmpd`, `r...cmps`, `c...cmpl`),
       never straight onto `<tag>_cmpo`.
    2. The DECISION is still the original hard ternary. A soft/high-gain
       comparator was measured and rejected (it holds real cell inputs at
       mid-rail and aborts on `vvdd_gate#branch` instead) -- and it would also
       quietly invalidate the timing deck's `tie` loop, whose claim
       presupposes a comparator that always resolves to a rail.
    3. The rung-1 IDEAL decks are NOT changed: they drive an XSPICE bridge
       with no analog load, so they keep the original single-line form and
       stay byte-identical to their committed, already-ratified text.

    Issue #311 note: the per-loop split decks are covered here too. The
    split re-emits the same loop blocks, so #296's fix travels with them for
    free -- but a regression in the split's composition could drop it
    silently on decks nobody had asserted anything about, and those are
    precisely the decks the 45-point grid now runs.
    """

    GATE_DECKS = (
        ("sim/sar-logic-functional-gates/testbench/tb_sar_logic_functional_gates.spice",
         ("se", "df")),
        (FIVE_LOOP_DECK, ("ok", "tie")),
        (_per_loop_deck("ok"), ("ok",)),
        (_per_loop_deck("tie"), ("tie",)),
    )
    #: loops whose comparator drives a matched 50 ohm terminated T-line
    #: instead of a bare gate input -- deliberately left alone by #296.
    DELAYED_TAGS = ("lt", "xl", "bad")
    IDEAL_DECKS = (
        "design/sar-logic/sar_ctrl.spice",
        "sim/sar-logic-functional/testbench/tb_sar_logic_functional.spice",
        "sim/sar-logic-timing/testbench/tb_sar_logic_timing.spice",
    )

    @staticmethod
    def _decision(tag: str, out: str) -> str:
        return f"b{tag}cmp {out} 0 V = v({tag}_topp) > v({tag}_topn) ? vdd_val : 0"

    def test_undelayed_gate_level_comparators_drive_through_an_rc(self):
        for rel, tags in self.GATE_DECKS:
            lines = (REPO / rel).read_text().splitlines()
            for tag in tags:
                with self.subTest(deck=rel, tag=tag):
                    self.assertIn(
                        self._decision(tag, f"{tag}_cmpd"), lines,
                        f"{rel}: {tag} comparator decision line missing or altered",
                    )
                    self.assertNotIn(
                        self._decision(tag, f"{tag}_cmpo"), lines,
                        f"{rel}: {tag} comparator drives the DUT gate input directly "
                        "again -- issue #296's zero-time-step abort is back",
                    )
                    series = [l for l in lines if l.startswith(f"r{tag}cmps ")]
                    shunt = [l for l in lines if l.startswith(f"c{tag}cmpl ")]
                    self.assertEqual(len(series), 1, f"{rel}: {tag} series R missing")
                    self.assertEqual(len(shunt), 1, f"{rel}: {tag} shunt C missing")
                    self.assertTrue(
                        series[0].startswith(f"r{tag}cmps {tag}_cmpd {tag}_cmpo "),
                        f"{rel}: {tag} series R is not between the decision node and "
                        f"the DUT-facing net: {series[0]!r}",
                    )
                    self.assertTrue(
                        shunt[0].startswith(f"c{tag}cmpl {tag}_cmpo 0 "),
                        f"{rel}: {tag} shunt C is not on the DUT-facing net: {shunt[0]!r}",
                    )

    def test_delayed_timing_loops_are_untouched(self):
        for rel, tag in (
            *((FIVE_LOOP_DECK, t) for t in self.DELAYED_TAGS),
            *((_per_loop_deck(t), t) for t in self.DELAYED_TAGS),
        ):
            self._assert_delayed_loop_untouched(rel, tag)

    def _assert_delayed_loop_untouched(self, rel: str, tag: str):
        lines = (REPO / rel).read_text().splitlines()
        with self.subTest(deck=rel, tag=tag):
            self.assertIn(self._decision(tag, f"{tag}_cmpi"), lines)
            self.assertTrue(
                any(l.startswith(f"t{tag}d {tag}_cmpi 0 {tag}_cmpo 0 z0=50 td=")
                    for l in lines),
                f"{rel}: {tag}'s delay T-line changed -- the 50 ohm termination is "
                "what makes this loop immune to #296 in the first place",
            )
            self.assertIn(f"r{tag}term {tag}_cmpo 0 50", lines)
            self.assertEqual(
                [], [l for l in lines if l.startswith((f"r{tag}cmps ", f"c{tag}cmpl "))],
                f"{rel}: {tag} gained a #296 output network it does not need",
            )

    def test_ideal_rung1_decks_keep_the_original_single_line_comparator(self):
        for rel in self.IDEAL_DECKS:
            path = REPO / rel
            if not path.is_file():
                self.skipTest(f"{rel} not present")
            text = path.read_text()
            with self.subTest(deck=rel):
                self.assertNotIn(
                    "cmps ", text,
                    f"{rel}: a #296 comparator output network leaked into a rung-1 "
                    "ideal deck, whose committed text must stay byte-identical",
                )
                self.assertNotIn("cmpl ", text)
                self.assertNotIn("_cmpd ", text)


class SharedSupplyRowTests(unittest.TestCase):
    """Issue #310: the second `Timestep too small` abort on the five-loop
    timing deck lands on `vvdd_gate#branch`, and the investigation
    (`sim/sar-logic-timing-gates/investigations/
    20260918-issue-310-tie-loop-decision-chatter.md`) measured it to be a
    **composition** artifact, not a circuit or comparator defect: at the abort
    every comparator output is at a rail, every differential is static, and
    `i(vvdd_gate)` is 98 nA. What is left is the one matrix row that couples
    all five otherwise-independent DUT instances -- the branch current of the
    single source feeding `.global vdd_gate`, i.e. the sum of 5 x 181 cells'
    supply currents.

    The structural property that makes that reading true, and that these tests
    pin, is the **instance count on that one row**: the five-loop parent puts
    five `sar_ctrl_a` instances on it, and each per-loop deck puts exactly one.
    That is why the five-loop deck aborts and the per-loop decks reach the full
    ratified 8.5 us (Evidence 5 of the investigation).

    This matters as a regression guard rather than as documentation: if a
    future generator change re-merged loops into a shared deck, or gave a
    per-loop deck a second DUT instance, #310's abort would come back --
    silently, hours into a corner run, on decks the 45-point grid now depends
    on. No PDK needed; this only reads committed text.
    """

    #: `.global vdd_gate` is what makes the supply a single shared node across
    #: every `sar_ctrl_a` instance in a deck (issue #282's fix). It is the
    #: precondition for there being a shared row at all.
    GLOBAL_LINE = ".global vdd_gate"
    #: The single independent source driving that node.
    SUPPLY_LINE = "vvdd_gate vdd_gate 0 dc {vdd_val}"

    @staticmethod
    def _dut_instances(text: str) -> list[str]:
        """Instance names of every `sar_ctrl_a` instantiation in a deck.

        A subckt call spans continuation lines, so the instance name is on the
        line starting with `x` and the `sar_ctrl_a` subckt name is on whatever
        continuation line ends the port list -- counting `sar_ctrl_a`
        occurrences directly would also catch the `.subckt` definition itself.
        """
        names: list[str] = []
        current: str | None = None
        for line in text.splitlines():
            if line.startswith(".subckt "):
                current = None
            elif line[:1] == "x":
                current = line.split()[0]
            elif line.startswith("+") and current is not None:
                if line.split()[-1] == "sar_ctrl_a":
                    names.append(current)
                    current = None
        return names

    def test_five_loop_parent_puts_all_five_duts_on_one_supply_row(self):
        text = (REPO / FIVE_LOOP_DECK).read_text()
        self.assertIn(self.GLOBAL_LINE, text.splitlines())
        self.assertIn(self.SUPPLY_LINE, text.splitlines())
        self.assertEqual(
            self._dut_instances(text),
            [f"x{tag}" for tag in TIMING_LOOP_TAGS],
            f"{FIVE_LOOP_DECK}: #310's abort is read as a five-instance "
            "shared-supply-row artifact. If this deck no longer carries "
            "exactly those five instances, the investigation's Evidence 4/5 "
            "are about a deck that no longer exists",
        )

    def test_each_per_loop_deck_puts_exactly_one_dut_on_its_own_supply_row(self):
        for tag in TIMING_LOOP_TAGS:
            rel = _per_loop_deck(tag)
            path = REPO / rel
            with self.subTest(deck=rel):
                self.assertTrue(path.is_file(), f"{rel} is missing")
                text = path.read_text()
                lines = text.splitlines()
                self.assertIn(self.GLOBAL_LINE, lines)
                self.assertEqual(
                    lines.count(self.SUPPLY_LINE), 1,
                    f"{rel}: expected exactly one vvdd_gate source",
                )
                self.assertEqual(
                    self._dut_instances(text), [f"x{tag}"],
                    f"{rel}: #310's Evidence 5 is that a per-loop deck reaches "
                    f"the full 8.5 us because exactly ONE sar_ctrl_a instance "
                    f"sits on its vvdd_gate row. A second instance here "
                    f"re-creates the five-loop deck's non-convergence",
                )

    def test_no_manifest_papers_over_the_abort_with_a_solver_option(self):
        """#310 forbids silencing its abort rather than explaining it.

        The investigation's tolerance sweep runs through
        `probe_cmp_convergence.py --spice-option`, which writes nothing. This
        asserts the corollary on the committed side: no timing-gates manifest
        gained an `options` entry as a result, so nothing in the scored path
        has had its solver tolerance moved to make a point converge.
        """
        for slug in (FIVE_LOOP_SLUG, *(_per_loop_slug(t) for t in TIMING_LOOP_TAGS)):
            with self.subTest(slug=slug):
                self.assertNotIn(
                    "options", _manifest(slug),
                    f"sim/{slug}/testbench/tb.json gained a solver `options` "
                    "entry. #310's abort is explained, not silenced -- a "
                    "tolerance change here needs its own decision record",
                )


FUNCTIONAL_GATES_SLUG = "sar-logic-functional-gates"
FUNCTIONAL_GATES_DECK = (
    f"sim/{FUNCTIONAL_GATES_SLUG}/testbench/tb_sar_logic_functional_gates.spice"
)

#: The clock card every deck but the gate-level functional one emits, and
#: the explicit form that deck now carries (issue #854, DR-0054).
PULSE_CLOCK_CARD = "vclk clk 0 pulse(0 {vdd_val} 0 100p 100p 31.25n 62.5n)"
PWL_CLOCK_HEAD = "vclk clk 0 PWL("
_PULSE_RE = re.compile(
    r"vclk clk 0 pulse\(0 \{vdd_val\} 0 (\d+)p (\d+)p ([\d.]+)n ([\d.]+)n\)"
)
_PWL_ROW_RE = re.compile(
    r"\+ (\d+)p (0|\{vdd_val\}) (\d+)p (0|\{vdd_val\}) "
    r"(\d+)p (0|\{vdd_val\}) (\d+)p (0|\{vdd_val\})"
)


def _clock_card(lines: list[str]) -> list[str]:
    """The deck's `vclk` card: its first line and every `+` continuation."""
    start = next(i for i, line in enumerate(lines) if line.startswith("vclk "))
    card = [lines[start]]
    for line in lines[start + 1:]:
        if not line.startswith("+"):
            break
        card.append(line)
    return card


def _tran_stop_ns(manifest: dict) -> Decimal:
    """The stop time of a manifest's `tran` line, in ns."""
    stop = next(a for a in manifest["analyses"] if a.startswith("tran ")).split()[2]
    scale = {"p": Decimal("0.001"), "n": Decimal(1), "u": Decimal(1000), "m": Decimal(1_000_000)}
    return Decimal(stop[:-1]) * scale[stop[-1]]


def _edges_without_a_ramp_sample(log: str, period_ps: int, rise_ps: int, edges: int) -> int:
    """Rising edges k = 1..`edges` with no accepted timepoint inside the ramp.

    Reads an ngspice `print v(clk)` table exactly as the issue #854 control
    does: the printed times are exact decimals, and an edge k counts as
    sampled when some timepoint t satisfies k*period < t <= k*period + rise.
    """
    times: list[Decimal] = []
    lines = log.splitlines()
    i = 0
    while i < len(lines):
        if lines[i].startswith("Index") and "v(clk)" in lines[i]:
            i += 2
            while i < len(lines):
                parts = lines[i].split()
                if len(parts) != 3 or not parts[0].isdigit():
                    break
                times.append(Decimal(parts[1]) * Decimal(10**12))
                i += 1
        else:
            i += 1
    if not times:
        raise AssertionError("no `print v(clk)` table in the ngspice log")
    missed = 0
    for k in range(1, edges + 1):
        start = period_ps * k
        if not any(start < t <= start + rise_ps for t in times):
            missed += 1
    return missed


def _ngspice_skip_reason() -> str:
    """Why the simulator-backed clock control cannot run here, or ``""``.

    Both guards resolve ``ngspice`` the way the deck run itself does, on
    PATH. Missing is the long-standing skip. Present but older than the
    floor ``sim/toolchain.json`` records skips the same way (issue #1452):
    the timepoint behaviour the control pins was validated on that engine
    and ``harness.toolchain.check`` refuses to simulate below it -- and
    ngspice-42 steps over 382 of the 1031 explicit PWL ramps, so there the
    control measures the engine, not the deck. Only a major positively
    read below the floor skips: a probe that yields none (say a launcher
    that prints its banner on stderr, or a broken install) is inconclusive,
    and the control runs so that its own exit-status assertions decide.
    Asked at run time rather than through a decorator, so importing this
    module never spawns the ``--version`` probe.
    """
    if shutil.which("ngspice") is None:
        return "ngspice not on PATH"
    sys.path.insert(0, str(REPO))
    from sim.harness import runner, toolchain  # noqa: PLC0415

    floor = toolchain.load_pins(REPO / "sim").get("ngspice_min_major")
    if floor is None:
        return ""
    major = toolchain.parse_ngspice_major(runner.ngspice_version())
    if major is not None and major < int(floor):
        return f"ngspice-{major} on PATH; sim/toolchain.json requires ngspice >= {floor}"
    return ""


class ExplicitClockTests(unittest.TestCase):
    """Issue #854, DR-0054: the gate-level FUNCTIONAL deck's clock is the
    same waveform as before, written as explicit PWL edge times.

    Under the functional deck's `tran 20n ... 0 20n` an independent source's
    edge is not a breakpoint, so ngspice can accept its next timepoint after
    the whole 100 ps ramp and a real standard-cell flip-flop then samples
    data that only became valid after the edge that clocked it. At -40 C
    that reproduced the `tt` extra phase token, the `sf` token loss and the
    `ss` wrong bit on the UNMODIFIED controller. A PWL corner IS a
    breakpoint. These tests pin what the change may and may not touch:

    * the explicit card is the `pulse(...)` card's own corner times;
    * it spans the manifest's transient -- a finite card on a longer run
      would silently stop clocking;
    * only the functional gate deck carries it: the rung-1 ideal decks and
      the six timing gate decks keep `pulse(...)`, so their committed
      records stay evidence for the decks as recorded;
    * in ngspice, every explicit edge gets an accepted timepoint inside its
      ramp where the `pulse(...)` card's edges are stepped over (the
      negative control: skipped when ngspice is not installed, or is older
      than the floor `sim/toolchain.json` records -- see
      `_ngspice_skip_reason`).
    """

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(REPO / "design" / "sar-logic"))
        import gen_sar_logic as gen  # noqa: PLC0415

        cls.gen = gen

    def test_explicit_card_is_the_pulse_card_written_out(self):
        """Level for level and edge for edge: rise, high plateau, fall and
        low gap of every period, read off the default card's own numbers."""
        (pulse,) = [l for l in self.gen._functional_body(64) if l.startswith("vclk ")]
        self.assertEqual(PULSE_CLOCK_CARD, pulse)
        match = _PULSE_RE.fullmatch(pulse)
        self.assertIsNotNone(match, pulse)
        rise_ps, fall_ps = int(match[1]), int(match[2])
        width_ps = int(Decimal(match[3]) * 1000)
        period_ps = int(Decimal(match[4]) * 1000)
        stop_ns = 64_500
        stop_ps = stop_ns * 1000

        expected: list[tuple[int, str]] = []
        for start in range(0, stop_ps, period_ps):
            high = start + rise_ps
            low = high + width_ps
            expected += [
                (start, "0"), (high, "{vdd_val}"),
                (low, "{vdd_val}"), (low + fall_ps, "0"),
            ]

        card = self.gen.explicit_edge_clock(stop_ns)
        self.assertEqual(PWL_CLOCK_HEAD, card[0])
        self.assertEqual(f"+ {stop_ps}p 0 )", card[-1])
        points: list[tuple[int, str]] = []
        for row in card[1:-1]:
            match = _PWL_ROW_RE.fullmatch(row)
            self.assertIsNotNone(match, row)
            points += [(int(match[2 * n + 1]), match[2 * n + 2]) for n in range(4)]
        self.assertEqual(expected, points)

    def test_card_length_must_be_whole_clock_periods(self):
        for stop_ns in (0, -62.5, 64_499, 62.5 / 2):
            with self.subTest(stop_ns=stop_ns), self.assertRaises(ValueError):
                self.gen.explicit_edge_clock(stop_ns)

    def test_card_covers_the_manifest_transient(self):
        manifest = _manifest(FUNCTIONAL_GATES_SLUG)
        stop_ns = _tran_stop_ns(manifest)
        last = self.gen.explicit_edge_clock(float(stop_ns))[-1]
        self.assertEqual(f"+ {int(stop_ns * 1000)}p 0 )", last)

    def test_committed_functional_deck_carries_the_explicit_card(self):
        card = _clock_card((REPO / FUNCTIONAL_GATES_DECK).read_text().splitlines())
        self.assertEqual(PWL_CLOCK_HEAD, card[0])
        self.assertNotIn(PULSE_CLOCK_CARD, card)
        manifest = _manifest(FUNCTIONAL_GATES_SLUG)
        self.assertEqual(
            self.gen.explicit_edge_clock(float(_tran_stop_ns(manifest))), card
        )

    def test_rung1_ideal_and_timing_gate_decks_keep_the_pulse_clock(self):
        decks = [
            "sim/sar-logic-functional/testbench/tb_sar_logic_functional.spice",
            "sim/sar-logic-timing/testbench/tb_sar_logic_timing.spice",
            FIVE_LOOP_DECK,
            *(_per_loop_deck(tag) for tag in TIMING_LOOP_TAGS),
        ]
        for rel in decks:
            with self.subTest(deck=rel):
                self.assertEqual(
                    [PULSE_CLOCK_CARD],
                    _clock_card((REPO / rel).read_text().splitlines()),
                )

    def test_every_explicit_edge_gets_an_accepted_timepoint(self):
        """The clock-only control of PR #1317, as a regression test: the
        same clock driving only a 1 kohm resistor, under the functional
        deck's own `tran` line."""
        reason = _ngspice_skip_reason()
        if reason:
            self.skipTest(reason)
        edges = 1031
        period_ps = 62_500
        decks = {
            "explicit": self.gen.explicit_edge_clock(64_500),
            "pulse": [PULSE_CLOCK_CARD],
        }
        missed: dict[str, int] = {}
        with tempfile.TemporaryDirectory() as tmp:
            for name, card in decks.items():
                deck = Path(tmp) / f"{name}.spice"
                deck.write_text(
                    "\n".join([
                        f"* issue #854 clock-only control ({name})",
                        ".param vdd_val=3.3",
                        *card,
                        "rload clk 0 1k",
                        ".tran 20n 64.5u 0 20n",
                        ".control",
                        "set numdgt=10",
                        "run",
                        "print v(clk)",
                        "quit",
                        ".endc",
                        ".end",
                    ]) + "\n"
                )
                log = Path(tmp) / f"{name}.log"
                proc = subprocess.run(
                    ["ngspice", "-b", "-o", str(log), str(deck)],
                    capture_output=True, text=True, check=False, timeout=300,
                )
                self.assertEqual(0, proc.returncode, proc.stderr[-2000:])
                missed[name] = _edges_without_a_ramp_sample(
                    log.read_text(), period_ps, self.gen.CLK_EDGE_PS, edges
                )
        self.assertEqual(0, missed["explicit"])
        self.assertGreater(
            missed["pulse"], 0,
            "the `pulse(...)` control no longer skips a ramp -- this test no "
            "longer demonstrates why the functional deck's clock is explicit",
        )
        self.assertLess(missed["pulse"], edges)


class NgspiceSkipReasonTests(unittest.TestCase):
    """The guard `ExplicitClockTests`' simulator-backed control runs behind
    (issue #1452), checked through stand-ins so it holds on any host's PATH:
    a missing tool, an engine below the floor, an inconclusive version
    probe, and a supported one. The floor is read from
    `sim/toolchain.json`, never restated."""

    def test_reason_by_what_path_resolves_to(self):
        sys.path.insert(0, str(REPO))
        from sim.harness import runner, toolchain  # noqa: PLC0415

        floor = int(toolchain.load_pins(REPO / "sim")["ngspice_min_major"])
        banner = "ngspice-{} : Circuit level simulation program"
        required = f"sim/toolchain.json requires ngspice >= {floor}"
        exe = "/usr/bin/ngspice"
        cases = {
            "missing": (None, None, "ngspice not on PATH"),
            "older": (exe, banner.format(floor - 1), f"ngspice-{floor - 1} on PATH; {required}"),
            # Inconclusive probes run the control rather than skipping it.
            "unparseable": (exe, "some other banner", ""),
            "nothing on stdout": (exe, "unknown", ""),
            "at the floor": (exe, banner.format(floor), ""),
            "newer": (exe, banner.format(floor + 1), ""),
        }
        for name, (resolved, version, expected) in cases.items():
            with self.subTest(case=name), \
                 mock.patch.object(shutil, "which", return_value=resolved), \
                 mock.patch.object(runner, "ngspice_version", return_value=version):
                self.assertEqual(expected, _ngspice_skip_reason())


FUNCTIONAL_DECKS = (
    "sar-logic-functional",
    "sar-logic-functional-gates",
)

#: DR-0031 part 2(a) window, and the window this record keeps.
POST_POWERUP_FROM = "FROM=1.5u"      # err_* (DR-0031) and conf_*/nside_* (DR-0046)
COVERAGE_WITNESS_FROM = "FROM=0.1u"  # code_* range witnesses keep conversion 1

#: The one-hot family DR-0046 moves past the discarded conversion
#: (gate-level deck only).
ONE_HOT_MEAS = ("conf_se", "conf_df", "nside_se", "nside_df")
#: The code-error family DR-0031 part 2 already moved.
ERR_MEAS = ("err_se_hi", "err_se_lo", "err_df_hi", "err_df_lo")
#: The coverage witnesses DR-0046 deliberately leaves on the wide window.
CODE_MEAS = (
    "code_se_hi", "code_se_lo", "code_df_hi", "code_df_lo",
)


class PowerUpWindowContractTests(unittest.TestCase):
    """DR-0031 part 1(b) ratifies conversion 1 (drdy #1 rises at 1.063 us,
    window closes ~1.126 us) as an arbitrary function of the power-up flop
    state, and DR-0031 part 2(a) moved the gate-level deck's code-error
    family window past it. Issue #844's first measured -40/125 C grid showed the one-hot family
    (`conf_*`/`nside_*`) still scoring conversion 1: at ss_125c_3.30v and
    sf_125c_3.30v the `nside_cells_df` maximum lands at 0.75-0.94 us --
    inside conversion 1, where no one-hot invariant exists to violate
    (eng/q/c have no reset, DR-0008) -- against DR-0027 budgets derived for
    the steady-state sub-nanosecond hazard. DR-0046 extends the window to
    that family on the gate-level deck only (the rung-1 ideal deck's first
    conversion is valid, DR-0031:171-174) and records why the code
    witnesses stay put; this asserts
    the contract mechanically so the asymmetry cannot silently return.
    """

    def _analyses(self, slug: str) -> dict[str, str]:
        manifest = _manifest(slug)
        stmts: dict[str, str] = {}
        for line in manifest["analyses"]:
            parts = line.split()
            if parts[:2] == ["meas", "tran"]:
                stmts[parts[2]] = line
        return stmts

    def test_one_hot_family_starts_after_the_discarded_conversion(self):
        """Gate-level deck only. The rung-1 ideal deck keeps FROM=0.1u
        (DR-0031:171-174) -- see the next test."""
        stmts = self._analyses("sar-logic-functional-gates")
        for name in ONE_HOT_MEAS:
            with self.subTest(meas=name):
                self.assertIn(
                    POST_POWERUP_FROM, stmts[name],
                    f"sim/sar-logic-functional-gates: `{name}` still scores "
                    "conversion 1 (DR-0031 part 1(b): its word is an "
                    "arbitrary power-up state) -- DR-0046 moves it to "
                    f"{POST_POWERUP_FROM}",
                )

    def test_rung1_ideal_deck_keeps_conversion_1_on_the_one_hot_family(self):
        """DR-0031:171-174: the rung-1 ideal decks keep FROM=0.1u because
        their XSPICE `sar_ctrl_a` powers up deterministically, so their
        first conversion is valid and discarding it would cost coverage for
        nothing. DR-0046 therefore scopes its window move to the gate-level
        deck; this pins the rung-1 half of that decision."""
        stmts = self._analyses("sar-logic-functional")
        for name in (*ONE_HOT_MEAS, *ERR_MEAS):
            with self.subTest(meas=name):
                self.assertIn(COVERAGE_WITNESS_FROM, stmts[name])

    def test_code_error_family_window_matches_dr0031s_own_scope(self):
        """DR-0031 part 2(a) moved the code-error family only on the
        gate-level decks: the rung-1 ideal decks keep FROM=0.1u because
        their XSPICE `sar_ctrl_a` seeds the ring with `ph15`'s `ic=1` and
        powers every other flop up at `ic=0`, so their first conversion is
        valid (DR-0031's own Execution note). Both halves asserted."""
        gates = self._analyses("sar-logic-functional-gates")
        ideal = self._analyses("sar-logic-functional")
        for name in ERR_MEAS:
            with self.subTest(deck="gates", meas=name):
                self.assertIn(POST_POWERUP_FROM, gates[name])
            with self.subTest(deck="ideal", meas=name):
                self.assertIn(COVERAGE_WITNESS_FROM, ideal[name])

    def test_code_coverage_witnesses_keep_conversion_1(self):
        """DR-0031 part 2: code_se_lo needs conversion 1 -- it is the
        witness that the sweep reached the bottom of the range -- and the
        code bounds were derived with conversion 1 scored (code_*_min's
        `max=15` widening names the first conversion's acquisition instant
        explicitly). A window "fix" here would silently narrow coverage."""
        for slug in FUNCTIONAL_DECKS:
            stmts = self._analyses(slug)
            for name in CODE_MEAS:
                with self.subTest(slug=slug, meas=name):
                    self.assertIn(COVERAGE_WITNESS_FROM, stmts[name])

    def test_code_witnesses_are_identical_across_rungs(self):
        """The code_* range witnesses stay identical on both rungs (both
        keep conversion 1). The one-hot and code-error families legitimately
        differ -- DR-0031:171-174 is the stated reason; see the two tests
        above."""
        a = self._analyses(FUNCTIONAL_DECKS[0])
        b = self._analyses(FUNCTIONAL_DECKS[1])
        for name in CODE_MEAS:
            with self.subTest(meas=name):
                self.assertEqual(a[name], b[name])


#: Issue #1319 / DR-0056: the extracted CDAC T-gate leaf whose gate
#: capacitance loads the functional gate deck's control legs -- the same
#: leaf `probe_code_readout.py --tgate-load` names (issue #913) and the one
#: DR-0048's E1 measurement rests on. Restated here rather than imported
#: so a silent repoint of the generator shows up as a failure.
TGATE_LEAF = (
    REPO / "layout" / "adc-top" / "parasitics" / "reports"
    / "20261117-165510-3a3d361" / "adc_tgate.para.spice"
)
TGATE_LEGS = ("rel_n", "sel_hi_n", "sel_lo_n")
TGATE_WEIGHTS = (256, 128, 64, 32, 16, 8, 4, 2, 1)
TGATE_PINS = ("gn", "gp", "vdd", "vin", "vout", "vsubs")
TGATE_LOAD_BANNER = "* ---- CDAC control-leg load (issue #1319, DR-0056) ----"


def _leaf_subckt_block(text: str) -> str:
    """The `.SUBCKT ADC_TGATE ... .ENDS ADC_TGATE` block of a leaf file."""
    lines = text.splitlines()
    start = [i for i, l in enumerate(lines)
             if l.lower().startswith(".subckt adc_tgate")]
    end = [i for i, l in enumerate(lines)
           if l.lower().startswith(".ends adc_tgate")]
    if len(start) != 1 or len(end) != 1 or end[0] < start[0]:
        raise AssertionError(f"leaf has no single ADC_TGATE block: {start} {end}")
    return "\n".join(lines[start[0]:end[0] + 1])


def _loaded_instances(deck: str) -> dict[str, list[str]]:
    """Every `Xtg_*` instance of a deck as `{name: [nodes..., model]}`."""
    rows = [l.split() for l in deck.splitlines() if l.startswith("Xtg_")]
    names = [r[0] for r in rows]
    assert len(names) == len(set(names)), "duplicate Xtg_ instance"
    return {r[0]: r[1:] for r in rows}


class CdacLegLoadTests(unittest.TestCase):
    """Issue #1319, DR-0056: the FUNCTIONAL gate deck loads every
    CDAC-array control leg with the extracted T-gate's gate.

    The deck's select legs drive nothing physical -- the behavioural CDAC
    reads them inside B-source expressions, which sense voltage with
    infinite impedance -- and the rising drivers peaked tenths of a volt
    above the rail (source of the charge open, DR-0056), so `nside_cells_df`'s
    raw sum overshot 9.1 at four slow-NMOS points (record `cc9f63b`). The
    real bit cell loads each leg with one `ADC_TGATE`; DR-0048 measured the
    same excursion falling to 9.0463 into that load (E1's cross-wired
    construction, reproducible at commit `09e0c207`, not with today's
    `--tgate-load`). The design owner put
    that load in the deck (operator ruling 2026-12-19) rather than move the
    bound or the driver. These tests pin what the change may and may not
    touch, on committed text and without a PDK:

    * one local `adc_drv` inverter and one extracted `ADC_TGATE` per control
      leg and array side per loop (3 families x 9 weights x p/n x `se`/`df`
      = 108 of each), `gn` on the select and `gp` on the inverter output;
    * the inlined leaf is the extracted subckt verbatim, and a leaf that
      is not the pinned one is refused instead of silently loaded;
    * channels parked on one mid-rail node, body and substrate grounded,
      supply on the DUT's own `vdd_gate` -- the three terminations the
      E1 construction measured;
    * only the functional gate deck carries the load, and everything in
      it that is not the load section is byte-identical to the unloaded
      composition: no bound, window, stimulus or controller netlist moves.
    """

    @classmethod
    def setUpClass(cls):
        # This class runs before GateTbDriftTests (alphabetical order) and
        # needs no PDK, so it loads the generator module itself.
        if not hasattr(gen_gates, "TGATE_LEAF"):
            _spec.loader.exec_module(gen_gates)

    def _legs(self) -> list[str]:
        return [f"{tag}_{leg}_{w}{side}"
                for tag in ("se", "df") for leg in TGATE_LEGS
                for w in TGATE_WEIGHTS for side in ("p", "n")]

    def _expected_instances(self) -> dict[str, list[str]]:
        return {
            f"Xtg_{n}": [n, f"{n}_gp", "vdd_gate", "vcm_tg", "vcm_tg",
                         "vsubs", "ADC_TGATE"]
            for n in self._legs()
        }

    def test_one_extracted_tgate_per_leg_and_array_side(self):
        got = _loaded_instances((REPO / FUNCTIONAL_GATES_DECK).read_text())
        self.assertEqual(108, len(got), "3 families x 9 weights x p/n x 2 loops")
        self.assertEqual(self._expected_instances(), got)

    def test_every_leg_has_its_own_local_inverter(self):
        lines = (REPO / FUNCTIONAL_GATES_DECK).read_text().splitlines()
        got = [l for l in lines if l.startswith("Xdrv_")]
        self.assertEqual(
            sorted(f"Xdrv_{n} {n} {n}_gp vdd_gate 0 adc_drv"
                   for n in self._legs()),
            sorted(got))
        design = (REPO / "design" / "adc-top" / "adc_top.spice").read_text()
        block = gen_gates._driver_subckt_text()
        self.assertIn(block, design)
        self.assertEqual(1, "\n".join(lines).count(block))

    def test_every_loaded_select_is_a_leg_the_dut_port_drives(self):
        """Each load's select net must be a port of that loop's own `x<tag>`
        DUT instance -- a renamed leg would leave the gate on a floating
        node and load nothing."""
        deck = (REPO / FUNCTIONAL_GATES_DECK).read_text()
        for tag in ("se", "df"):
            start = next(i for i, l in enumerate(deck.splitlines())
                         if l.startswith(f"x{tag} "))
            port_nets: list[str] = []
            for line in deck.splitlines()[start:]:
                port_nets += line.split()
                if line.rstrip().endswith("sar_ctrl_a"):
                    break
            for name, conns in _loaded_instances(deck).items():
                if name.startswith(f"Xtg_{tag}_"):
                    self.assertIn(conns[0], port_nets, name)

    def test_inlined_leaf_is_the_extracted_subckt_verbatim(self):
        block = _leaf_subckt_block(TGATE_LEAF.read_text())
        deck = (REPO / FUNCTIONAL_GATES_DECK).read_text()
        self.assertEqual(block, gen_gates._tgate_subckt_text())
        self.assertEqual(1, deck.count(block), "the leaf block appears once")
        self.assertNotIn(".GLOBAL vsubs", deck,
                         "vsubs reaches the instances through the leaf's own "
                         "pin, not a second global declaration")

    def test_leaf_pin_order_is_the_one_the_instances_wire(self):
        self.assertEqual(list(TGATE_PINS), list(gen_gates._tgate_leaf_pins()))
        self.assertEqual(TGATE_LOAD_BANNER, gen_gates.TGATE_LOAD_BANNER)

    def test_channels_body_and_supply_are_tied_as_e1_measured_them(self):
        lines = (REPO / FUNCTIONAL_GATES_DECK).read_text().splitlines()
        self.assertEqual(1, lines.count("vgcm vcm_tg 0 dc {vdd_val/2}"))
        self.assertEqual(1, lines.count("vsubsrc vsubs 0 dc 0"))
        self.assertEqual(1, lines.count(".global vdd_gate"))
        self.assertEqual(1, lines.count("vvdd_gate vdd_gate 0 dc {vdd_val}"))

    def test_a_leaf_that_is_not_the_pinned_one_is_refused(self):
        """The generator inlines the leaf by content, so its identity is
        enforced by digest: an edited or re-extracted leaf fails loudly
        rather than re-baselining every record through a silent drift."""
        other = TGATE_LEAF.read_text().replace("W=10U", "W=11U")
        pinned = gen_gates.TGATE_LEAF
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "adc_tgate.para.spice"
            path.write_text(other)
            gen_gates.TGATE_LEAF = path
            try:
                with self.assertRaises(gen_gates.GateTbError):
                    gen_gates._tgate_subckt_text()
            finally:
                gen_gates.TGATE_LEAF = pinned

    def test_only_the_functional_gate_deck_is_loaded(self):
        decks = [
            "sim/sar-logic-functional/testbench/tb_sar_logic_functional.spice",
            "sim/sar-logic-timing/testbench/tb_sar_logic_timing.spice",
            FIVE_LOOP_DECK,
            *(_per_loop_deck(tag) for tag in TIMING_LOOP_TAGS),
        ]
        for rel in decks:
            with self.subTest(deck=rel):
                text = (REPO / rel).read_text()
                self.assertNotIn("Xtg_", text)
                self.assertNotIn("ADC_TGATE", text)

    def test_everything_outside_the_load_section_is_the_unloaded_deck(self):
        """The deck is the pre-DR-0056 composition with exactly one block
        inserted: the body before the banner is `gen._functional_body`'s
        own text, and the controller subckt follows the banner's section
        unchanged. No bound, window or stimulus moves with the load."""
        deck = (REPO / FUNCTIONAL_GATES_DECK).read_text()
        sys.path.insert(0, str(REPO / "design" / "sar-logic"))
        import gen_sar_logic as gen  # noqa: PLC0415

        body = gen._functional_body(
            gen_gates.FUNCTIONAL_NCONV,
            dut_subckt=gen_gates.TOP,
            start_pulse_clocks=gen_gates.START_PULSE_CLOCKS,
            generator_path=gen_gates.GENERATOR_PATH,
            cmp_out_rc=gen_gates.CMP_OUT_RC,
            clock_lines=gen.explicit_edge_clock(gen_gates.FUNCTIONAL_CLOCK_STOP_NS),
        )
        self.assertEqual(1, deck.count(TGATE_LOAD_BANNER + "\n"))
        head, _, tail = deck.partition(TGATE_LOAD_BANNER + "\n")
        self.assertEqual("\n".join(body) + "\n\n", head)
        marker = "* Externally-supplied net(s) this subckt's cells bind but nothing"
        load, _, rest = tail.partition(marker)
        self.assertEqual("\n".join(gen_gates._tgate_load_lines()) + "\n\n", load)
        self.assertTrue(rest.startswith("\n* inside it drives."))
        self.assertIn(".subckt sar_ctrl_a clk start mode cmp", marker + rest)
        self.assertTrue(rest.rstrip().endswith("vvdd_gate vdd_gate 0 dc {vdd_val}"))

    def test_every_loop_of_the_deck_is_loaded(self):
        """A loop `gen._functional_body` composes without a load here
        would keep the zero-load witness this change exists to remove."""
        deck = (REPO / FUNCTIONAL_GATES_DECK).read_text()
        loops = set(re.findall(r"(?m)^\* ---- loop (\w+) ----$", deck))
        self.assertEqual({"se", "df"}, loops)
        self.assertEqual(sorted(loops), sorted(gen_gates.TGATE_LOADED_LOOPS))
        loaded = {name.split("_")[1] for name in _loaded_instances(deck)}
        self.assertEqual(loops, loaded)

    def test_scoring_and_bounds_are_untouched(self):
        """The raw `nside_cells_df` check keeps its expression, its 1.5 us
        window and its 8.9-9.1 bound: the load changes what the legs drive,
        not what the check measures."""
        manifest = _manifest(FUNCTIONAL_GATES_SLUG)
        self.assertIn("meas tran nside_df MAX v(df_nside) FROM=1.5u",
                      manifest["analyses"])
        self.assertEqual({"min": 8.9, "max": 9.1},
                         {k: manifest["checks"]["nside_cells_df"][k]
                          for k in ("min", "max")})


if __name__ == "__main__":
    unittest.main()
