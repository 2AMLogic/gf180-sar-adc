#!/usr/bin/env python3
"""The committed SAR-logic netlists must match their generator.

    python3 -m unittest discover -s sim/tests -v

`sim/harness/testbench.py` rejects `.include` in a testbench fragment, so a
testbench cannot reference the DUT -- it has to carry it inline. That leaves
`design/sar-logic/sar_ctrl.spice` and the two testbench fragments holding three
copies of the same 9-slice, 54-control decode, and a testbench that has quietly
drifted from the design it claims to verify is worse than no testbench: it
still passes, and it certifies something that is no longer in `design/`.

`design/sar-logic/gen_sar_logic.py` is the single source of truth and these
tests are the guard. They need neither ngspice nor the PDK, so they run on the
PDK-free CI path (`.github/workflows/ci.yml`) on every pull request.
"""

from __future__ import annotations

import re
import re
import sys
import unittest
from pathlib import Path
from typing import ClassVar
from _loadmod import load_module

REPO = Path(__file__).resolve().parents[2]
GEN = REPO / "design" / "sar-logic" / "gen_sar_logic.py"

gen = load_module("gen_sar_logic", GEN)


class GeneratedNetlistTests(unittest.TestCase):
    def test_committed_files_match_the_generator(self):
        """The anti-drift check. Regenerate and diff, do not just re-parse."""
        for name, (rel, fn) in sorted(gen.TARGETS.items()):
            with self.subTest(target=name):
                path = REPO / rel
                self.assertTrue(path.is_file(), f"{rel} is missing")
                self.assertEqual(
                    path.read_text(),
                    fn(),
                    f"{rel} is stale -- run: python3 {GEN.relative_to(REPO)}",
                )

    def test_check_mode_agrees(self):
        self.assertEqual(gen.main(["--check"]), 0)

    @staticmethod
    def _guard_lines(module_ns: dict) -> dict:
        """The `se` loop's guard R and C component lines, keyed by name."""
        text = module_ns["TARGETS"]["functional"][1]()
        lines = {ln.split()[0]: ln.split() for ln in text.splitlines() if ln.strip()}
        return {k: lines[k] for k in ("rsedrdyg", "csedrdyg")}

    def test_guard_capacitor_follows_the_settle_delay(self):
        """`--check` compares the decks to the generator's CURRENT output, so
        collapsing CODE_GUARD_C_F back to a literal and regenerating would
        pass it. Re-evaluate the generator with only the delay doubled and
        inspect the component line itself."""
        default = self._guard_lines(vars(gen))
        self.assertEqual(default["rsedrdyg"][3], "1k")
        self.assertEqual(default["csedrdyg"][3], "721.348f")

        src = GEN.read_text()
        needle = "CODE_SETTLE_GUARD_NS = 0.5\n"
        self.assertEqual(src.count(needle), 1, "delay assignment moved")
        doubled_src = src.replace(needle, "CODE_SETTLE_GUARD_NS = 1.0\n")
        ns = {"__name__": "gen_sar_logic_doubled_delay", "__file__": str(GEN)}
        exec(compile(doubled_src, str(GEN), "exec"), ns)  # noqa: S102
        doubled = self._guard_lines(ns)
        self.assertEqual(doubled["rsedrdyg"][3], "1k")
        self.assertEqual(doubled["csedrdyg"][3], "1442.695f")


class NetlistFragmentRuleTests(unittest.TestCase):
    """The generated testbenches must stay loadable by the corner runner."""

    def test_fragments_contain_no_forbidden_directives(self):
        sys.path.insert(0, str(REPO / "sim"))
        from harness.testbench import FORBIDDEN_DIRECTIVES  # noqa: PLC0415

        for name in ("functional", "timing"):
            rel, _ = gen.TARGETS[name]
            with self.subTest(target=name):
                for lineno, raw in enumerate(
                    (REPO / rel).read_text().splitlines(), start=1
                ):
                    directive = raw.strip().split()[0].lower() if raw.strip() else ""
                    self.assertNotIn(
                        directive,
                        FORBIDDEN_DIRECTIVES,
                        f"{rel}:{lineno} uses {directive}, which the harness rejects",
                    )


class ControllerStructureTests(unittest.TestCase):
    """Structural facts the decision records depend on, asserted here so a
    later edit to the generator cannot silently invalidate them."""

    def test_sixteen_phases_four_sample_ten_trials_two_tail(self):
        """README Latency row / DR-0003: M = 16 = 4 + 10 + 2."""
        self.assertEqual(len(gen.PH_SAMPLE), 4)
        n_trials = gen.PH_LAST_TRIAL - gen.PH_TRIAL0 + 1
        self.assertEqual(n_trials, 10)
        tail = 16 - len(gen.PH_SAMPLE) - n_trials
        self.assertEqual(tail, 2)
        self.assertEqual((gen.PH_LOAD, gen.PH_DRDY), (14, 15))

    def test_nine_switched_weights_free_msb(self):
        """DR-0011: 2^(N-1) array, MSB resolved with no array switching, so
        nine binary weights 256..1 remain to be switched, not ten."""
        self.assertEqual(gen.WEIGHTS, [256, 128, 64, 32, 16, 8, 4, 2, 1])
        self.assertEqual(sum(gen.WEIGHTS), 511)

    def test_controller_drives_one_control_bus_not_two(self):
        """55 active-high controls leave the controller: 3 per cell x 9
        weights x 2 sides, plus DR-0014's single broadcast V_in leg. The
        complementary PMOS gate is made locally by sar_tgate_drv, so the
        array control bus is 55 wires wide, not 110 -- and DR-0014's fourth
        leg costs ONE wire, not 18, because all bottom plates sample
        together."""
        ports = gen._ports_ctrl_analog()
        controls = [p for p in ports if p.startswith(("rel_", "sel_"))]
        self.assertEqual(len(controls), 55)
        self.assertEqual([p for p in controls if "_p_" in p], [])
        self.assertIn("sel_hi_n_256p", controls)
        self.assertIn("sel_lo_n_1n", controls)
        self.assertEqual(controls.count("sel_in_n"), 1)

    def test_library_defines_the_expected_subckts(self):
        text = gen.library()
        for sub in (
            "sar_bitreg",
            "sar_slice",
            "sar_seq",
            "sar_ctrl",
            "sar_ctrl_a",
            "sar_tgate_drv",
        ):
            with self.subTest(subckt=sub):
                self.assertIn(f".subckt {sub} ", text)


class BottomPlateSamplingTests(unittest.TestCase):
    """DR-0014's two structural consequences for the controller: a fourth
    one-hot leg per cell, and a two-phase sample in which the top-plate
    switch opens strictly BEFORE the bottom plates leave V_in. Both are
    asserted here so a later edit to the generator cannot quietly undo the
    decision record while leaving every simulation still passing."""

    def test_top_plate_switch_opens_before_the_bottom_plates_release(self):
        """The ordering IS the record. The top-plate control covers a strict
        prefix of the sample window and the bottom-plate control covers all
        of it, so samp_tp falls at least one whole clock before samp_bp."""
        self.assertEqual(
            tuple(gen.PH_SAMPLE_TOP), tuple(gen.PH_SAMPLE[: len(gen.PH_SAMPLE_TOP)])
        )
        self.assertLess(len(gen.PH_SAMPLE_TOP), len(gen.PH_SAMPLE))
        lead_clocks = len(gen.PH_SAMPLE) - len(gen.PH_SAMPLE_TOP)
        self.assertGreaterEqual(lead_clocks, 1)

    def test_the_two_phase_sample_costs_no_extra_clock(self):
        """DR-0014: 'Both fit inside DR-0003's existing 4-clock sample phase
        and M = 16'. The sample window is still four clocks and the trials
        still start at ph4."""
        self.assertEqual(len(gen.PH_SAMPLE), 4)
        self.assertEqual(gen.PH_SAMPLE[-1] + 1, gen.PH_TRIAL0)
        self.assertEqual(gen.CONV_NS, 16 * gen.CLK_PERIOD_NS)

    def test_both_sample_controls_are_ports_of_both_wrappers(self):
        self.assertIn("samp_tp", gen._ports_ctrl_digital())
        self.assertIn("samp_bp", gen._ports_ctrl_digital())
        self.assertIn("samp_tp_n", gen._ports_ctrl_analog())
        self.assertIn("sel_in_n", gen._ports_ctrl_analog())

    def test_the_comparator_is_inverted_exactly_once(self):
        """Bottom-plate sampling inverts the residue, so the controller takes
        the inversion at its own boundary and the slices consume `dec`. Two
        inversions would diverge; none would emit the one's complement."""
        text = gen.library()
        self.assertIn("a_dec cmp dec sarl_inv", text)
        self.assertEqual(text.count(" sarl_inv\na_dec"), 0)
        for w in gen.WEIGHTS:
            self.assertIn(f"xs{w} clk dec mode ", text)
        self.assertNotIn("xdir clk cmp arm", text)

    def test_the_cell_decode_has_four_one_hot_legs(self):
        """`in` and `rel` are complementary across the sample boundary, and
        the generator must emit them at the SAME logic depth -- otherwise
        every cell drives V_in and V_cm together for one gate delay, which is
        a real short and not a modelling artifact."""
        text = gen.library()
        self.assertIn("a_smpb samp4 smpb sarl_inv", text)
        self.assertIn("a_sampbp smpb samp_bp sarl_inv", text)
        self.assertIn("a_relp [engb smpb] rel_p sarl_and", text)
        self.assertIn("a_reln [engnb smpb] rel_n sarl_and", text)

    def test_no_gated_or_inverted_clock_in_the_sample_path(self):
        """DR-0008 is synchronous on one clock's rising edge. The two-phase
        sample is built from one-hot phase ORs, not from a half-clock gate --
        an earlier draft used `clk` combinationally and glitched the V_in leg
        back on after the top plate had been released."""
        text = gen.library()
        for line in text.splitlines():
            if line.startswith("a_") and " sarl_dff" in line:
                # d_dff arg order: <d> <clk> <set> <reset> <q> <qb> <model>
                self.assertEqual(line.split()[2], "clk", line)
        self.assertNotIn("clkb", text)

    def test_every_loop_carries_the_two_phase_sample_instrument(self):
        """The ordering claim is only checkable if the two duty-cycle nodes
        exist in every closed loop of every deck. They replaced a pair of
        `meas WHEN ... FALL=k` edge times that sim/sar-logic-functional/'s
        20 ns maximum timestep could not resolve (record
        20260802-094246-16ec0f1 read the same design as 61.28 ns and 63.30 ns
        on two different conversions), so a revert to the edge form would look
        like a simplification and would silently un-check the record."""
        for target in ("functional", "timing", "budget-closure"):
            text = gen.TARGETS[target][1]()
            tags = sorted(
                ln.split()[0][1:-3]
                for ln in text.splitlines()
                if ln.startswith("b") and ln.split()[0].endswith("iso")
            )
            with self.subTest(target=target):
                self.assertTrue(tags, text[:400])
                for tag in tags:
                    self.assertIn(
                        f"b{tag}acq {tag}_acq 0 V = v({tag}_samp_tp_n)/vdd_val",
                        text,
                    )
                    self.assertIn(
                        f"b{tag}iso {tag}_iso 0 V = (v({tag}_sel_in_n)"
                        f"-v({tag}_samp_tp_n))/vdd_val",
                        text,
                    )


class TwoPhaseSampleManifestTests(unittest.TestCase):
    """The manifests that consume the instrument above. The tight bound must
    live in the deck whose timestep can carry it, and the coarse deck must
    not quietly re-acquire one."""

    def _manifest(self, slug: str) -> dict:
        import json

        return json.loads(
            (REPO / "sim" / slug / "testbench" / "tb.json").read_text()
        )

    def test_the_tight_bound_lives_in_the_fine_timestep_deck(self):
        fine = self._manifest("sar-logic-timing")
        coarse = self._manifest("sar-logic-functional")
        # 5 ns vs 20 ns maximum timestep -- the reason for the split.
        self.assertIn("tran 5n 8.5u 0 5n", fine["analyses"])
        self.assertIn("tran 20n 1024.5u 0 20n", coarse["analyses"])
        for key, nominal in (("iso_gap_ns", 62.5), ("acq_window_ns", 187.5)):
            with self.subTest(key=key):
                f = fine["checks"][key]
                c = coarse["checks"][key]
                f_width = f["max"] - f["min"]
                c_width = c["max"] - c["min"]
                self.assertLess(f_width, c_width, (f, c))
                self.assertLessEqual(f_width, 1.0, f)
                for w in (f, c):
                    self.assertLess(w["min"], nominal)
                    self.assertGreater(w["max"], nominal)

    def test_the_isolation_gap_is_required_to_be_positive(self):
        """The sign IS the ordering claim: a swapped pair reads about -62.5
        and a dropped second phase reads 0. Both bounds must exclude them."""
        for slug in ("sar-logic-timing", "sar-logic-functional"):
            checks = self._manifest(slug)["checks"]
            for key in [k for k in checks if k.startswith("iso_gap")]:
                with self.subTest(slug=slug, key=key):
                    self.assertGreater(checks[key]["min"], 0.0)

    def test_both_modes_are_checked_in_the_exhaustive_deck(self):
        """DR-0014's fourth leg is deliberately not mode-gated, so the gap has
        to be measured on both loops -- otherwise gating it by mode later
        would pass."""
        checks = self._manifest("sar-logic-functional")["checks"]
        self.assertIn("iso_gap_ns", checks)
        self.assertIn("iso_gap_df_ns", checks)


class RungPartitionedTwoPhaseSampleBoundsTests(unittest.TestCase):
    """DR-0030 (issue #324): these limits follow the RUNG OF THE DUT, not the
    deck that measures it.

    Every deck wrapping the synthesized gf180mcu netlist carries DR-0028's
    derived margin bounds, because it is measuring a physical margin with a
    real PVT spread. Every deck wrapping the rung-1 ideal XSPICE model keeps
    its own window, because there is no physical margin in it to bound --
    only a deterministic generator to guard.

    Before #324 the partition ran the other way for two of the five decks:
    the 20 ns-timestep functional decks held a tighter window than the 5 ns
    timing deck that owns the tight claim. This is the check that makes
    DR-0030 enforceable rather than a promise -- the same job
    `test_sar_ctrl_gates_tb.py::PerLoopManifestBoundsTests` does for #311.
    No PDK needed -- committed files only.
    """

    #: DR-0028's derived pair. Every gate-level deck must carry it exactly.
    MARGIN_BOUNDS = {
        "acq_window_ns": (175.0, 218.7),
        "iso_gap_ns": (31.3, 75.0),
        "iso_gap_df_ns": (31.3, 75.0),
    }

    GATE_LEVEL = (
        "sar-logic-timing-gates",
        "sar-logic-timing-gates-ok",
        "sar-logic-functional-gates",
    )
    IDEAL = ("sar-logic-timing", "sar-logic-functional")

    def _checks(self, slug: str) -> dict:
        import json

        return json.loads(
            (REPO / "sim" / slug / "testbench" / "tb.json").read_text()
        )["checks"]

    def test_every_gate_level_deck_carries_dr0028s_derived_bounds(self):
        for slug in self.GATE_LEVEL:
            checks = self._checks(slug)
            for key, bounds in self.MARGIN_BOUNDS.items():
                if key not in checks:
                    continue  # the timing pair does not measure the df loop
                with self.subTest(slug=slug, check=key):
                    self.assertEqual(
                        bounds,
                        (checks[key]["min"], checks[key]["max"]),
                        "DR-0030: a deck wrapping the synthesized netlist "
                        "bounds a physical margin, so it carries DR-0028's "
                        "derived pair -- not an inherited ideal-model window",
                    )

    def test_no_ideal_deck_silently_adopts_the_margin_bounds(self):
        """The rung-1 decks keep their generator guards deliberately. A
        widening here would discard a working regression guard on a DUT that
        cannot move with process, which is what DR-0028 declined to do for
        `sim/sar-logic-timing/` and DR-0030 declines for its sibling."""
        for slug in self.IDEAL:
            checks = self._checks(slug)
            for key, bounds in self.MARGIN_BOUNDS.items():
                if key not in checks:
                    continue
                with self.subTest(slug=slug, check=key):
                    self.assertNotEqual(
                        bounds,
                        (checks[key]["min"], checks[key]["max"]),
                        "DR-0030: the rung-1 ideal decks guard a "
                        "deterministic generator; DR-0028's margin bounds "
                        "are not theirs to carry",
                    )

    def test_the_coarse_deck_is_never_tighter_than_its_gate_level_sibling(self):
        """The inversion #324 was filed on: a 20 ns-timestep deck must not
        hold the synthesized netlist to a tighter window than the 5 ns deck
        that owns the tight claim."""
        coarse = self._checks("sar-logic-functional-gates")
        fine = self._checks("sar-logic-timing-gates")
        for key in ("acq_window_ns", "iso_gap_ns"):
            with self.subTest(check=key):
                c, f = coarse[key], fine[key]
                self.assertGreaterEqual(
                    c["max"] - c["min"], f["max"] - f["min"], (c, f)
                )

    def test_the_isolation_floor_still_fails_both_real_failure_modes(self):
        """DR-0028's whole justification for a 31.3 ns floor: a dropped second
        phase reads 0 ns and a swapped pair reads about -62.5 ns. Widening the
        bound must never cost the sign requirement, on either loop."""
        for slug in (*self.GATE_LEVEL, *self.IDEAL):
            checks = self._checks(slug)
            for key in [k for k in checks if k.startswith("iso_gap")]:
                with self.subTest(slug=slug, check=key):
                    self.assertGreater(checks[key]["min"], 0.0)

    def test_the_acquisition_bound_still_fails_a_dropped_or_added_clock(self):
        """DR-0030's answer to #324's third option: DR-0028's window already
        IS the '+/- one whole clock phase' guard the functional decks' own
        descriptions claim to be, so no third set of numbers is needed."""
        phase = 62.5
        nominal = 3 * phase  # DR-0014's 3-clock acquisition sub-phase
        for slug in (*self.GATE_LEVEL, *self.IDEAL):
            check = self._checks(slug)["acq_window_ns"]
            with self.subTest(slug=slug):
                self.assertLess(nominal - phase, check["min"], check)
                self.assertGreater(nominal + phase, check["max"], check)


class CrossLoopSkewCheckTests(unittest.TestCase):
    """Issue #334: DR-0030 moved iso_gap_ns/iso_gap_df_ns to DR-0028's wide
    margin bounds on the gate-level functional deck (31.3..75.0 ns each),
    which leaves the two loops free to part company by tens of ns with both
    still passing. iso_skew_ns measures the difference directly, so it can
    carry a bound the per-loop checks cannot."""

    #: Same numeric bound on both decks, deliberately -- this is an
    #: instrument-resolution bound (the AVG-over-N-whole-conversions
    #: integral), not a rung-dependent physical-margin bound like
    #: acq_window_ns/iso_gap_ns/iso_gap_df_ns are.
    SKEW_BOUND = (-0.01, 0.01)

    #: Worst cross-loop agreement measured across every scored point
    #: committed under sim/sar-logic-functional-gates/records/ (issue #334).
    WORST_OBSERVED_SKEW_NS = 0.0004

    def _manifest(self, slug: str) -> dict:
        import json

        return json.loads(
            (REPO / "sim" / slug / "testbench" / "tb.json").read_text()
        )

    def test_iso_skew_ns_is_measured_on_both_functional_decks(self):
        for slug in ("sar-logic-functional", "sar-logic-functional-gates"):
            with self.subTest(slug=slug):
                manifest = self._manifest(slug)
                self.assertEqual(
                    manifest["measure"].get("iso_skew_ns"),
                    "(iso_av_df-iso_av)*1000",
                )
                self.assertIn("iso_skew_ns", manifest["checks"])

    def test_iso_skew_ns_bound_is_symmetric_about_zero(self):
        """Unlike iso_gap_ns, the sign is not a claim here -- the two loops
        are nominally identical, not ordered."""
        for slug in ("sar-logic-functional", "sar-logic-functional-gates"):
            with self.subTest(slug=slug):
                check = self._manifest(slug)["checks"]["iso_skew_ns"]
                self.assertEqual(check["min"], -check["max"])
                self.assertEqual((check["min"], check["max"]), self.SKEW_BOUND)

    def test_iso_skew_ns_bound_is_far_tighter_than_the_per_loop_bounds(self):
        """The whole point: a quantity with no PVT-spread term to bound can
        carry a bound orders of magnitude tighter than iso_gap_ns/
        iso_gap_df_ns, which must fit a real +/-10 ns physical margin."""
        for slug in ("sar-logic-functional", "sar-logic-functional-gates"):
            with self.subTest(slug=slug):
                checks = self._manifest(slug)["checks"]
                skew_width = checks["iso_skew_ns"]["max"] - checks["iso_skew_ns"]["min"]
                loop_width = checks["iso_gap_ns"]["max"] - checks["iso_gap_ns"]["min"]
                self.assertLess(skew_width, loop_width / 100)

    def test_iso_skew_ns_bound_clears_every_committed_record(self):
        """The bound must actually hold the worst-case skew this issue's own
        evidence names, with headroom for PVT points not yet scored."""
        for slug in ("sar-logic-functional", "sar-logic-functional-gates"):
            with self.subTest(slug=slug):
                check = self._manifest(slug)["checks"]["iso_skew_ns"]
                self.assertGreater(check["max"], self.WORST_OBSERVED_SKEW_NS)
                self.assertLess(check["min"], -self.WORST_OBSERVED_SKEW_NS)


class FunctionalHeaderConversionCountTests(unittest.TestCase):
    """Issue #1281: `_functional_body`'s header is shared by the rung-1 ideal
    deck (1024 conversions) and the gate-level replay (64,
    `gen_sar_ctrl_gates_tb.FUNCTIONAL_NCONV`), so every number it states has
    to be derived from the `nconv` it is handed.

    It used to carry one fixed text for both callers -- "ramps by exactly
    one LSB per conversion ... exercises every one of the 1024 output codes
    ... All 1024 conversions are checked" -- so the 64-conversion gate-level
    deck told a reader investigating a wrong code that it had held all 1,024
    codes one LSB apart, when its samples are 16 codes apart. Which codes a
    bench is meant to hold is that bench's own tb.json's statement (all 1024
    for sim/sar-logic-functional/, a disclosed subset for
    sim/sar-logic-functional-gates/), so the header describes the ramp and
    stops there. No PDK needed: the generator is pure Python and the
    committed decks are text."""

    #: The conversion count each committed functional deck is generated with.
    NCONV_BY_SLUG: ClassVar[dict[str, int]] = {
        "sar-logic-functional": 1024, "sar-logic-functional-gates": 64,
    }
    #: Phrases that are true only of the 1024-conversion sweep. None of them
    #: may appear at ANY count: the header states the count it was given, not
    #: a clause that switches on when that count happens to be 1024.
    FIXED_SWEEP_CLAIMS = (
        "exhaustive",
        "exactly one",
        "every one of the 1024",
        "All 1024 conversions",
        "1024 assertions",
    )

    @staticmethod
    def _leading_comment_block(lines: list[str]) -> str:
        """A deck's header: the run of comment lines it opens with."""
        head = []
        for line in lines:
            if not line.startswith("*"):
                break
            head.append(line)
        return "\n".join(head)

    @classmethod
    def _generated_header(cls, nconv: int) -> str:
        return cls._leading_comment_block(gen._functional_body(nconv))

    @classmethod
    def _committed_header(cls, slug: str) -> str:
        rel = REPO / "sim" / slug / "testbench" / f"tb_{slug.replace('-', '_')}.spice"
        return cls._leading_comment_block(rel.read_text().splitlines())

    def test_the_stated_count_and_step_follow_the_supplied_nconv(self):
        """1024 codes of full scale spread over `nconv` conversions is a
        1024/nconv-LSB step, stated as that quotient -- 100 is in the list
        to pin that it is the quotient and not `1024 // nconv`."""
        for nconv in (64, 100, 128, 1024):
            with self.subTest(nconv=nconv):
                header = self._generated_header(nconv)
                self.assertIn(f"* Each loop converts {nconv} times.", header)
                self.assertIn("At time zero the ramp starts", header)
                self.assertIn("half an LSB above", header)
                self.assertIn(f"{1024 / nconv:g} LSB per nominal conversion period", header)
                self.assertNotIn("mid-code", header)

    def test_no_fixed_sweep_claim_survives_at_any_count(self):
        for nconv in self.NCONV_BY_SLUG.values():
            with self.subTest(nconv=nconv):
                header = self._generated_header(nconv)
                for phrase in self.FIXED_SWEEP_CLAIMS:
                    self.assertNotIn(phrase, header)

    def test_the_headers_differ_only_in_the_derived_numbers(self):
        """Re-expressed with the 1024-conversion numbers, the 64-conversion
        header must BE the 1024-conversion header: nothing else in the text
        may depend on the conversion count."""
        coarse = self._generated_header(64).replace(
            "Each loop converts 64 times.", "Each loop converts 1024 times."
        ).replace("16 LSB", "1 LSB")
        self.assertEqual(self._generated_header(1024), coarse)

    def test_the_settled_window_explanation_is_retained(self):
        """The half of the paragraph that is not about the count: the
        code-error instrument, and why one scalar pair can stand in for
        per-conversion assertions."""
        header = self._generated_header(64)
        self.assertIn("SETTLED drdy window", header)
        self.assertIn("DR-0031 part 2b, issue #327", header)
        self.assertIn("MAX and MIN", header)
        self.assertIn("measurement interval specified in tb.json", header)
        self.assertNotIn("whole run", header)
        self.assertNotIn("wrong conversion anywhere", header)

    def test_each_committed_deck_header_states_its_own_sweep(self):
        """End to end on the committed decks, not only on the generator."""
        for slug, nconv in self.NCONV_BY_SLUG.items():
            with self.subTest(slug=slug):
                header = self._committed_header(slug)
                self.assertIn(f"* Each loop converts {nconv} times.", header)
                self.assertIn(f"{1024 / nconv:g} LSB", header)
                for phrase in self.FIXED_SWEEP_CLAIMS:
                    self.assertNotIn(phrase, header)


class ExpectedCodeReferenceTests(unittest.TestCase):
    """Issue #1320: `_loop(expected_ref=...)` selects how a loop's
    expected-code reference `<tag>_shxp`/`<tag>_shxn` is acquired.

    `"delayed"` is the original second sampler on an RC-delayed copy of the
    sampling control, whose bias is the ramp rate times that delay.
    `"captured"` is a retained copy of the loop's own hold node. The default
    must keep every rung-1 and timing deck byte-identical (the anti-drift
    test above holds the committed files to the generator), and the captured
    form keeps the loads at the hold nodes and sampling-control outputs.
    The copy can never track while the real sampler
    acquires, the reference reads no output bit, and the scoring lines do
    not move. No PDK needed: the generator is pure Python."""

    TAGS = ("se", "df")
    BITS = tuple(range(10))

    @staticmethod
    def _elements(lines: list[str]) -> list[tuple[str, list[str], str]]:
        """A `_functional_body` as `(name, nodes, expression)` elements, with
        `+` continuations joined. A node inside `v(...)` is READ by an
        expression and is not a connection; `nodes` holds connections only."""
        joined: list[str] = []
        for line in lines:
            if line.startswith("+"):
                joined[-1] += " " + line[1:]
            else:
                joined.append(line)
        out = []
        for line in joined:
            if not line or line.startswith((".", "*")):
                continue
            head, _, tail = line.partition("=")
            tokens = head.split()
            out.append((tokens[0], tokens[1:], tail))
        return out

    @classmethod
    def _body(cls, expected_ref: str) -> list[str]:
        return gen._functional_body(64, expected_ref=expected_ref)

    def _elt(self, lines: list[str], name: str) -> tuple[str, list[str], str]:
        hits = [e for e in self._elements(lines) if e[0] == name]
        self.assertEqual(len(hits), 1, f"{name}: {len(hits)} elements")
        return hits[0]

    def _text(self, lines: list[str], name: str) -> str:
        _name, nodes, tail = self._elt(lines, name)
        return f"{name} {' '.join(nodes)} ={tail}"

    def _params(self, lines: list[str]) -> list[str]:
        return [ln for ln in lines if ln.startswith(".param")]

    def test_the_default_is_still_the_delayed_sampler(self):
        for tag in self.TAGS:
            with self.subTest(tag=tag):
                text = "\n".join(self._body("delayed"))
                self.assertIn(f"r{tag}sd {tag}_samp_tp_n {tag}_sampd 10k", text)
                self.assertIn(
                    f"s{tag}xp {tag}_vinp {tag}_shxp {tag}_sampd 0 sarl_sw", text)
                self.assertNotIn(f"{tag}_refc", text)

    def test_no_deck_outside_the_gate_functional_one_uses_the_copy(self):
        """Scope: only `gen_sar_ctrl_gates_tb.functional_gates` passes
        `"captured"`. Every deck this generator emits keeps the delayed
        sampler and carries no copy."""
        decks = {name: fn() for name, (_rel, fn) in sorted(gen.TARGETS.items())}
        self.assertIn("functional", decks)
        self.assertIn("timing", decks)
        for name, text in decks.items():
            with self.subTest(target=name):
                self.assertNotIn("_refc", text)
                if "_shxp" in text:
                    self.assertIn("_sampd 10k", text)

    def test_captured_tracks_a_buffered_copy_of_the_hold_node(self):
        lines = self._body("captured")
        for tag in self.TAGS:
            with self.subTest(tag=tag):
                self.assertEqual(
                    self._text(lines, f"b{tag}shpb"),
                    f"b{tag}shpb {tag}_shpb 0 V = v({tag}_shp)")
                self.assertEqual(
                    self._text(lines, f"b{tag}shnb"),
                    f"b{tag}shnb {tag}_shnb 0 V = v({tag}_shn)")
                self.assertEqual(
                    self._elt(lines, f"s{tag}xp")[1],
                    [f"{tag}_shpb", f"{tag}_shxp", f"{tag}_refc", "0", "sarl_sw"])
                self.assertEqual(
                    self._elt(lines, f"s{tag}xn")[1],
                    [f"{tag}_shnb", f"{tag}_shxn", f"{tag}_refc", "0", "sarl_sw"])

    def test_the_sampling_control_keeps_its_rc_load(self):
        for reference in ("delayed", "captured"):
            lines = self._body(reference)
            for tag in self.TAGS:
                with self.subTest(reference=reference, tag=tag):
                    self.assertEqual(self._elt(lines, f"r{tag}sd")[1],
                                     [f"{tag}_samp_tp_n", f"{tag}_sampd", "10k"])
                    self.assertEqual(self._elt(lines, f"c{tag}sd")[1],
                                     [f"{tag}_sampd", "0", "1p"])

    def test_the_copy_puts_no_load_on_the_hold_node(self):
        """The CDAC converts `<tag>_shp`; an instrument that charged a second
        capacitor from it would move the sample it is measuring (the first
        form of this change did: 21.87 LSB read back as 12.23). The elements
        connected to each hold node must be exactly the delayed deck's: the
        sampler and its capacitor, nothing else."""
        delayed = self._elements(self._body("delayed"))
        captured = self._elements(self._body("captured"))
        for tag in self.TAGS:
            for side in ("p", "n"):
                node = f"{tag}_sh{side}"
                with self.subTest(node=node):
                    want = sorted(e[0] for e in delayed if node in e[1])
                    got = sorted(e[0] for e in captured if node in e[1])
                    self.assertEqual(got, [f"c{tag}{side}", f"s{tag}{side}"],
                                     "the captured reference changed what is "
                                     f"connected to {node}")
                    self.assertEqual(got, want)

    def test_the_copy_is_closed_only_while_the_real_sampler_is_open(self):
        """Sampler: closed when `samp_tp_n` is above the switch threshold.
        Copy: closed when `vdd - max(samp_tp_n, drdy)` is above it, i.e. when
        BOTH controls are below it. Both use the one `sarl_sw` model, with a
        single threshold at `vdd_val/2` and no hysteresis, so the copy can
        never be closed while the sampler is: it cannot see the next
        acquisition, which is what the retained copy exists for."""
        lines = self._body("captured")
        self.assertIn(".model sarl_sw sw(vt={vdd_val/2} vh=0 ron=1 roff=1e12)", lines)
        for tag in self.TAGS:
            with self.subTest(tag=tag):
                sampler = self._elt(lines, f"s{tag}p")[1]
                self.assertEqual(
                    sampler,
                    [f"{tag}_vinp", f"{tag}_shp", f"{tag}_samp_tp_n", "0", "sarl_sw"])
                self.assertEqual(
                    self._text(lines, f"b{tag}refc"),
                    f"b{tag}refc {tag}_refc 0 V = "
                    f"vdd_val-max(v({tag}_samp_tp_n),v({tag}_drdy))")
                for copy in (f"s{tag}xp", f"s{tag}xn"):
                    self.assertEqual(self._elt(lines, copy)[1][-1], sampler[-1],
                                     "the copy and the sampler must share one switch model")

    def test_the_reference_reads_no_output_bit(self):
        """Everything `<tag>_exp` depends on, transitively: the copy, its
        buffer, the hold node, the input, the sampler control and `drdy` --
        and never a `c<i>` output bit or the decoded `<tag>_code`."""
        elements = self._elements(self._body("captured"))
        drives: dict[str, set[str]] = {}
        reads: dict[str, set[str]] = {}
        for name, nodes, tail in elements:
            nodes = [n for n in nodes if n != "0"]
            kind = name[0]
            if kind == "x":
                inputs = {n for n in nodes
                          if n == "clk" or n.endswith(("_start", "_mode", "_cmpo"))}
                drives[name], reads[name] = set(nodes) - inputs, inputs
            elif kind in "bv":
                drives[name] = {nodes[0]}
                reads[name] = set(re.findall(r"v\(([^()]*)\)", tail))
            elif kind == "s":
                drives[name], reads[name] = set(nodes[:2]), set(nodes[:3])
            else:
                drives[name], reads[name] = set(nodes[:2]), set(nodes[:2])
        for tag in self.TAGS:
            with self.subTest(tag=tag):
                reach = {f"{tag}_exp"}
                while True:
                    grown = set(reach)
                    for name in drives:
                        if drives[name] & reach:
                            grown |= reads[name]
                    if grown == reach:
                        break
                    reach = grown
                for bit in self.BITS:
                    self.assertNotIn(f"{tag}_c{bit}", reach)
                self.assertNotIn(f"{tag}_code", reach)
                for node in (f"{tag}_shxp", f"{tag}_shpb", f"{tag}_shp", f"{tag}_vinp",
                             f"{tag}_samp_tp_n", f"{tag}_drdy"):
                    self.assertIn(node, reach, f"the walk did not reach {node}")

    def test_nothing_but_the_reference_changed(self):
        """The expected-code expressions, the error gate, the `drdy` guard,
        the CDAC, the stimulus and the parameters are the same elements in
        both forms."""
        keep = ("bseexp", "bseerr", "bdfexp", "bdferr", "vsein", "vsecm", "vdfp", "vdfn",
                "bsedrdyb", "bdfdrdyb", "rsedrdyg", "rdfdrdyg", "csedrdyg", "cdfdrdyg",
                "bsetopp", "bsetopn", "bdftopp", "bdftopn", "bsecmp", "bdfcmp",
                "bsecode", "bdfcode")
        delayed, captured = self._body("delayed"), self._body("captured")
        for name in keep:
            with self.subTest(element=name):
                self.assertEqual(self._elt(captured, name), self._elt(delayed, name))
        self.assertEqual(self._params(captured), self._params(delayed))

    def test_anything_else_is_rejected(self):
        with self.assertRaisesRegex(
                ValueError, "expected_ref='offset' is not 'delayed' or 'captured'"):
            gen._loop("se", "0", expected_ref="offset")


if __name__ == "__main__":
    unittest.main()
