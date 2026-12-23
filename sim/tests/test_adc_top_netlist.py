#!/usr/bin/env python3
"""The committed ADC-top netlist and issue #13's testbench suite must match
their generator.

    python3 -m unittest discover -s sim/tests -v

Same anti-drift argument as `test_sar_logic_netlist.py`, one level up:
`sim/harness/testbench.py` rejects `.include` in a testbench fragment, so each
of the three spec-line testbenches (`sim/adc-inl-dnl/`, `sim/adc-enob-fft/`,
`sim/adc-power/`) has to carry the whole converter inline. That is four copies
of the comparator, four of the SAR controller and four of the CDAC array. A
testbench that has quietly drifted from the design it claims to verify still
passes -- and certifies a circuit that is no longer in `design/`.

`design/adc-top/gen_adc_top.py` is the single source of truth and these tests
are the guard. They need neither ngspice nor the PDK, so they run on the
PDK-free CI path on every pull request.
"""

from __future__ import annotations

import json
import math
import sys
import unittest
from pathlib import Path
from unittest import mock
from _loadmod import load_module

REPO = Path(__file__).resolve().parents[2]
GEN = REPO / "design" / "adc-top" / "gen_adc_top.py"

gen = load_module("gen_adc_top", GEN)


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


class NetlistFragmentRuleTests(unittest.TestCase):
    """The generated testbenches must stay loadable by the corner runner."""

    def test_fragments_contain_no_forbidden_directives(self):
        sys.path.insert(0, str(REPO / "sim"))
        from harness.testbench import FORBIDDEN_DIRECTIVES  # noqa: PLC0415

        for name in ("inl", "fft", "power", "cpar", "dr14", "low-rate"):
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

    def test_manifests_load_under_the_harness_loader(self):
        """A manifest the loader rejects is a testbench that cannot be run at
        all -- catch it here rather than at the start of a multi-hour sweep."""
        sys.path.insert(0, str(REPO / "sim"))
        from harness.testbench import load  # noqa: PLC0415

        for slug in (
            "adc-inl-dnl",
            "adc-enob-fft",
            "adc-power",
            "top-plate-cpar",
            "dr0014-sampling",
            "adc-low-rate-8bit",
        ):
            with self.subTest(experiment=slug):
                tb = load(REPO / "sim" / slug)
                self.assertEqual(tb.name, slug)
                self.assertTrue(tb.checks, f"{slug} asserts nothing")


class InlinedCopyTests(unittest.TestCase):
    """Every deck carries the SAME comparator, controller and array text."""

    def _decks(self) -> dict[str, str]:
        return {
            name: (REPO / gen.TARGETS[name][0]).read_text()
            for name in ("inl", "fft", "power", "low-rate")
        }

    def test_every_deck_carries_the_canonical_comparator(self):
        block = gen.comparator_block()
        for name, text in self._decks().items():
            with self.subTest(target=name):
                self.assertIn(block, text)

    def test_every_deck_carries_the_canonical_controller(self):
        block = gen.sar.library()
        for name, text in self._decks().items():
            with self.subTest(target=name):
                self.assertIn(block, text)

    def test_every_deck_carries_the_committed_adc_library(self):
        block = (REPO / "design" / "adc-top" / "adc_top.spice").read_text()
        for name, text in self._decks().items():
            with self.subTest(target=name):
                self.assertIn(block, text)


class LowRateConditionTests(unittest.TestCase):
    """Issue #1359: the 8-bit condition with no external reference parts."""

    def _elements(self, text: str) -> dict[str, list[str]]:
        """Top-level element lines of a deck, by lower-case name."""
        out: dict[str, list[str]] = {}
        depth = 0
        for line in text.splitlines():
            word = line.split()[0].lower() if line.split() else ""
            if word == ".subckt":
                depth += 1
            elif word == ".ends":
                depth -= 1
            elif depth == 0 and word and word[0].isalpha():
                out[word] = line.split()[1:]
        return out

    def test_the_condition_is_the_requested_one(self):
        el = self._elements(gen.low_rate_deck())
        # V_REF is the V_DD node, through a 0 V ammeter only.
        self.assertEqual(el["vrefa"], ["vrefn", "vdd_pin", "dc", "0"])
        # 10 kohm input, the negative input on the V_cm node, no pin capacitor.
        self.assertEqual(el["rsesp"], ["se_vinp", "se_pinp", "10000"])
        self.assertEqual(el["vsesn"], ["se_pinn", "vcmn", "dc", "0"])
        self.assertEqual(el["rvcm"], ["vcms", "vcmn", "{r_vcm}"])
        caps = {n: a for n, a in el.items() if n.startswith("c")}
        self.assertEqual(caps, {"cvddpin": ["vdd_pin", "0", "40n"]})

    def test_the_ratified_decks_keep_their_input_network(self):
        el = self._elements(gen.inl_deck())
        self.assertEqual(el["rsesp"][2], str(gen.TRACK_RS_OHM))
        self.assertEqual(el["csexp"][2], gen.TRACK_CPIN)
        self.assertEqual(el["cref"], ["vrefn", "0", gen.VREF_CDEC])

    def test_the_clock_gives_7p5_us_to_sample_and_55_us_in_all(self):
        phases = [gen._lr_phase_ns(ph) for ph in range(16)]
        for (t0, dt), (t1, _dt) in zip(phases, phases[1:]):
            self.assertAlmostEqual(t0 + dt, t1)
        self.assertAlmostEqual(phases[4][0], 7500.0)
        self.assertAlmostEqual(sum(phases[15]), 55000.0)
        el = self._elements(gen.low_rate_deck())
        self.assertEqual(len([n for n in el if n.startswith("vclk")]), 16)
        self.assertEqual(len([n for n in el if n.startswith("vcmpclk")]), 16)

    def test_probed_transitions_are_8_bit_and_steps_are_large(self):
        self.assertTrue(all(k % 4 == 0 for k in gen.LR_TRANSITIONS))
        self.assertEqual(sorted(gen.LR_ORDER), gen.LR_TRANSITIONS)
        self.assertIn((252, 256), gen.LR_DNL_PAIRS)
        self.assertIn((256, 260), gen.LR_DNL_PAIRS)
        steps = [abs(b - a) for a, b in zip(gen.LR_ORDER, gen.LR_ORDER[1:])]
        self.assertGreaterEqual(min(steps), 380)

    def test_transition_errors_match_a_brute_force_converter(self):
        """Give every decision its own error, find each transition by sweeping
        a model of the converter, and compare with the manifest's expression."""
        for seed in range(4):
            for k in [t + d for t in gen.LR_TRANSITIONS for d in (0, 2)]:
                errs = [((seed * 7919 + k * 31 + t * 104729) % 97 - 48) / 8.0
                        for t in range(1, 11)]
                below = 0
                steps = 64 * 16
                for i in range(-steps, steps + 1):
                    v = k + i / 16.0
                    code = 0
                    for t, e in enumerate(errs, start=1):
                        if v > code + 2 ** (10 - t) - e:
                            code += 2 ** (10 - t)
                    if code >= k:
                        break
                    below = v
                names = {f"e{k}_{t}": e for t, e in enumerate(errs, start=1)}
                got = eval(  # noqa: S307  (our own generated expression)
                    gen._lr_transition_expr(k), {"min": min, "max": max}, names)
                with self.subTest(seed=seed, transition=k):
                    self.assertAlmostEqual(got, k - below, delta=0.07)

    def test_a_vcm_error_changes_only_the_vcm_source(self):
        base = gen.low_rate_deck().splitlines()
        moved = gen.low_rate_deck(8700, -1).splitlines()
        diff = [b for a, b in zip(base, moved) if a != b]
        self.assertEqual(len(base), len(moved))
        self.assertEqual(diff, [".param r_vcm=8700", ".param vcm_err_lsb8=-1"])


class ArraySizingTests(unittest.TestCase):
    """Sizing facts consumed from ratified records. A later edit to the
    generator must not silently move them."""

    def test_nine_switched_weights_and_a_terminating_unit(self):
        """DR-0011: 2^(N-1) = 512 unit positions per side, MSB free."""
        self.assertEqual(gen.WEIGHTS, [256, 128, 64, 32, 16, 8, 4, 2, 1])
        self.assertEqual(sum(gen.WEIGHTS) + 1, gen.N_UNIT_PER_SIDE)

    def test_track_mode_c_in_matches_the_ratified_input_structure_row(self):
        """README#target-specification Input-structure row: C_in = 18.254 pF
        per side, which is exactly 512 x C_u at spec/cdac-sizing-memo.md's
        C_u = 35.6528 fF (DR-0019's resize, superseding the 17.24 fF /
        8.827 pF pair). If this drifts, the published drive contract
        (DR-0013's R_source x (C_pin + C_in) <= 30 ns) is wrong."""
        c_in_pf = gen.N_UNIT_PER_SIDE * gen.C_UNIT_FF / 1000.0
        self.assertAlmostEqual(c_in_pf, 18.254, places=3)

    def test_mim_density_law_inverts_correctly(self):
        """mim_side_um() must be the exact inverse of the measured density law
        C(s) = A s^2 + B s (devchar Sec 1.2) -- a sizing error here is a
        silent capacitance error in every weight of the array."""
        for c_ff in (gen.C_UNIT_FF, 16 * gen.C_UNIT_FF, 256 * gen.C_UNIT_FF):
            s = gen.mim_side_um(c_ff)
            self.assertAlmostEqual(gen.MIM_A * s * s + gen.MIM_B * s, c_ff, places=6)


class BottomPlateSamplingTests(unittest.TestCase):
    """DR-0014's topology, asserted on the generated text so that a later
    edit cannot revert the ratified sampling phase while every deck still
    simulates and every check still passes."""

    def _library(self) -> str:
        return gen.library()

    def test_each_cell_has_a_fourth_leg_driven_to_vin(self):
        """A fourth T-gate and its own local driver, alongside the existing
        V_cm / V_REF / GND legs -- DR-0014's Decision, per cell. DR-0050:
        all four legs are the folded `adc_tgate_f` (PMOS as two parallel
        wp=10u fingers), so a revert to the unfolded parametrised call
        fails here, not at LVS."""
        text = self._library()
        self.assertIn(
            ".subckt adc_cdac_cell top vin vref vcm vss vdd"
            " gn_in gn_rel gn_hi gn_lo",
            text,
        )
        cell = text.split(".subckt adc_cdac_cell")[1].split(".ends")[0]
        self.assertEqual(cell.count("adc_drv"), 4, cell)
        self.assertEqual(cell.count(" adc_tgate_f"), 4, cell)
        self.assertIn("Xsi vin  bp gn_in  gp_in  vdd adc_tgate_f", cell)
        # the folded subckt itself: NMOS + TWO parallel half-width PMOS
        # (parallel W unchanged, 20u = 2 x 10u -- DR-0050's Decision)
        folded = text.split(".subckt adc_tgate_f")[1].split(".ends")[0]
        self.assertIn("XN  vin gn vout 0   nfet_03v3 w=10u l=0.28u", folded)
        self.assertIn("XP1 vin gp vout vdd pfet_03v3 w=10u l=0.28u", folded)
        self.assertIn("XP2 vin gp vout vdd pfet_03v3 w=10u l=0.28u", folded)
        self.assertNotIn("wn=", folded)

    def test_the_array_side_carries_the_input_and_one_shared_leg_control(self):
        """`vin` and `sel_in` are ports of the side, and `sel_in` is ONE port
        rather than one per cell: all bottom plates sample together."""
        text = self._library()
        side = text.split(".subckt adc_cdac_side")[1].split(".ends")[0]
        self.assertIn("top vin vref vcm vss vdd sel_in", side.splitlines()[0])
        cells = [
            ln for ln in side.splitlines() if " adc_cdac_cell " in ln
        ]
        self.assertEqual(len(cells), len(gen.WEIGHTS))
        for ln in cells:
            self.assertEqual(ln.split().count("sel_in"), 1, ln)

    def test_a_top_plate_vcm_switch_exists_and_is_not_dummy_compensated(self):
        """DR-0014 adds one top-plate switch per side. It opens with its node
        at V_cm every time, so its injection is signal-independent and the
        DR-0013 dummies would only re-hang MOS capacitors on the node that
        record measured as 66 % of C_par."""
        text = self._library()
        self.assertIn(".subckt adc_tp_sw top vcm gn vdd vss", text)
        tp = text.split(".subckt adc_tp_sw")[1].split(".ends")[0]
        self.assertIn("adc_tgate ", tp)
        self.assertNotIn("adc_tgate_dum", tp)

    def test_the_converter_no_longer_carries_a_dedicated_sampling_switch(self):
        """The whole point: the converter and the cpar deck sample on the
        bottom plates -- the input reaches the array through the cells'
        fourth legs -- so no adc_tgate_dum is INSTANTIATED in any adc-* deck.
        The library still defines the switch, and the standalone layout is
        checked against that definition."""
        for name in ("inl", "fft", "power"):
            text = (REPO / gen.TARGETS[name][0]).read_text()
            with self.subTest(target=name):
                instantiations = [
                    ln
                    for ln in text.splitlines()
                    if ln.lower().startswith("x") and "adc_tgate_dum" in ln
                ]
                self.assertEqual(instantiations, [])
                self.assertIn("adc_tp_sw", text)

    def test_both_sides_share_one_top_plate_switch_control(self):
        """Side-to-side skew of that switch is exactly the term bottom-plate
        sampling cannot cancel, so it must not be manufactured by routing two
        controls."""
        for name in ("inl", "fft", "power"):
            text = (REPO / gen.TARGETS[name][0]).read_text()
            with self.subTest(target=name):
                lines = [
                    ln
                    for ln in text.splitlines()
                    if ln.lower().startswith("x") and ln.endswith(" adc_tp_sw")
                ]
                self.assertEqual(len(lines), 2, lines)
                ctrl = {ln.split()[3] for ln in lines}
                self.assertEqual(len(ctrl), 1, lines)

    def test_the_error_node_stays_input_referred_under_the_inverted_residue(self):
        """DR-0014 makes d(top_p - top_n)/dV_in negative, so the input-referred
        error is (ideal - actual). If this silently flipped, every INL sign in
        the suite would flip with it and nothing would say so."""
        for name in ("inl", "fft", "power"):
            text = (REPO / gen.TARGETS[name][0]).read_text()
            with self.subTest(target=name):
                self.assertIn(
                    "bsee se_err 0 V = (v(se_di)-(v(se_topp)-v(se_topn)))/lsb",
                    text,
                )
                self.assertIn(
                    "bsedi se_di 0 V = v(se_vinn)-v(se_vinp)"
                    "+v(se_dacp)-v(se_dacn)",
                    text,
                )


class LinearityCodeSetTests(unittest.TestCase):
    """The INL/DNL code set must stay targeted at DR-0011's OWN array."""

    def test_probes_the_weight_256_sub_array_carry_from_both_sides(self):
        """The largest charge-division ratio this array forms is the weight-256
        sub-array MSB, i.e. transitions 255->256 and 767->768 -- NOT the
        mid-scale 511->512 a plain binary-weighted array would make worst.
        Both, and their immediate neighbours, must be probed."""
        for k in (255, 256, 257, 767, 768, 769):
            self.assertIn(k, gen.INL_TRANSITIONS)

    def test_probes_the_free_msb_transition_and_both_endpoints(self):
        for k in (511, 512, 513):
            self.assertIn(k, gen.INL_TRANSITIONS)
        self.assertEqual(gen.INL_TRANSITIONS[0], 1)
        self.assertEqual(gen.INL_TRANSITIONS[-1], 1023)

    def test_transitions_are_sorted_and_unique(self):
        self.assertEqual(
            gen.INL_TRANSITIONS, sorted(set(gen.INL_TRANSITIONS))
        )

    def test_dnl_pairs_are_adjacent_probed_transitions(self):
        for lo, hi in gen.INL_DNL_PAIRS:
            with self.subTest(pair=(lo, hi)):
                self.assertEqual(hi, lo + 1)
                self.assertIn(lo, gen.INL_TRANSITIONS)
                self.assertIn(hi, gen.INL_TRANSITIONS)

    def test_each_transition_is_read_at_the_trial_that_resolves_it(self):
        """Transition k is set by the first bit where k-1 and k differ. Trial 1
        is the free MSB (bit 9), trial 10 the LSB (bit 0)."""
        self.assertEqual(gen._inl_trial(512), 1)  # bit 9, the free MSB
        self.assertEqual(gen._inl_trial(256), 2)  # bit 8, weight 256
        self.assertEqual(gen._inl_trial(768), 2)  # bit 8 again, MSB = 1
        self.assertEqual(gen._inl_trial(128), 3)  # bit 7, weight 128
        self.assertEqual(gen._inl_trial(1), 10)  # bit 0, weight 1

    def test_manifest_declares_the_reduced_code_set_tag(self):
        ev = gen.inl_manifest()["evidence"]
        self.assertTrue(
            ev["linearity_method"].startswith("reduced-code-set-major-carry"),
            ev["linearity_method"],
        )

    def test_inl_and_dnl_claims_are_actually_checked(self):
        """`sim/README.md` requires the record to substantiate the spec line;
        that only happens if the manifest bounds the derived quantities."""
        checks = gen.inl_manifest()["checks"]
        for k in gen.INL_TRANSITIONS:
            self.assertIn(f"inl_t{k}_lsb", checks)
        for lo, hi in gen.INL_DNL_PAIRS:
            self.assertIn(f"dnl_t{lo}_t{hi}_lsb", checks)


class CoherentSamplingTests(unittest.TestCase):
    """The FFT deck's coherence is a property of two integers. Assert it,
    because `window = none` is only valid while it holds."""

    def test_cycle_count_is_coprime_to_the_record_length(self):
        self.assertEqual(math.gcd(gen.FFT_CYCLES, gen.FFT_N), 1)

    def test_record_length_is_a_power_of_two(self):
        self.assertEqual(gen.FFT_N & (gen.FFT_N - 1), 0)

    def test_input_is_near_nyquist(self):
        """The ratified ENOB/SFDR rows are specified at Nyquist; a
        comfortably-low-frequency input would not substantiate them."""
        f_in_over_nyquist = 2 * gen.FFT_CYCLES / gen.FFT_N
        self.assertGreater(f_in_over_nyquist, 0.9)
        self.assertLess(f_in_over_nyquist, 1.0)

    def test_input_frequency_equals_bin_times_fs_over_n(self):
        f_s = 1e9 / gen.CONV_NS
        self.assertAlmostEqual(
            gen.fft_input_hz(), gen.FFT_CYCLES * f_s / gen.FFT_N, places=6
        )

    def test_manifest_declares_window_none_and_the_matching_bin(self):
        ev = gen.fft_manifest()["evidence"]
        self.assertEqual(ev["fft_window"], "none")
        self.assertEqual(ev["fft_n"], gen.FFT_N)
        self.assertEqual(ev["fft_bin"], gen.FFT_CYCLES)
        self.assertAlmostEqual(ev["fft_fs_hz"], 1e9 / gen.CONV_NS, places=3)

    def test_one_sample_is_exported_per_conversion(self):
        m = gen.fft_manifest()["measure"]
        exported = [k for k in m if k.startswith("code_s")]
        self.assertEqual(len(exported), gen.FFT_N)


class PowerBreakdownTests(unittest.TestCase):
    """The power row is a per-block claim, not one lumped number."""

    def test_every_block_is_measured_separately(self):
        m = gen.power_manifest()["measure"]
        for blk in ("cmp", "cdac", "trk", "ref", "vcm"):
            with self.subTest(block=blk):
                self.assertTrue(
                    any(k.startswith(f"p_{blk}_") for k in m),
                    f"no per-block power measurement for {blk}",
                )

    def test_the_total_is_bounded_at_every_input_level(self):
        """MCS switching energy is code-dependent, so one level is one point of
        a curve -- the 1 mW claim has to hold at all of them."""
        checks = gen.power_manifest()["checks"]
        bounded = [k for k in checks if k.startswith("p_total_")]
        self.assertEqual(len(bounded), len(gen.PWR_LEVELS))
        for k in bounded:
            self.assertEqual(checks[k]["max"], 1000.0)

    def test_header_states_the_conversion_count_the_schedule_runs(self):
        """The deck header is what a reader interprets the per-level averages
        by, so its count has to follow PWR_CONV_PER_LEVEL rather than repeat
        a number typed when the dwell was longer (#1031)."""
        for convs in (gen.PWR_CONV_PER_LEVEL, gen.PWR_CONV_PER_LEVEL + 2):
            with self.subTest(convs_per_level=convs), mock.patch.object(
                gen, "PWR_CONV_PER_LEVEL", convs
            ):
                header = gen.power_netlist().split("\n.param", 1)[0]
                self.assertIn(f"{convs} conversions each", header)
                self.assertIn(
                    "first conversion at each level re-acquires", header
                )
                self.assertIn(f"covers the {convs - 1} that follow", header)


class DR0014RiskTermTests(unittest.TestCase):
    """`sim/dr0014-sampling/` exists to answer DR-0014's own Consequences,
    which name four quantities the charge-balance derivation assumes away and
    require each to be MEASURED rather than argued (#61). A deck that quietly
    stopped measuring one of them would still pass every other test here."""

    def _deck(self) -> str:
        return (REPO / gen.TARGETS["dr14"][0]).read_text()

    def test_each_of_the_four_assumed_away_terms_has_a_measurement(self):
        m = gen.dr14_manifest()["measure"]
        for term, prefix in (
            ("1: top-plate switch injection", "tp_inj_"),
            ("1b: its side-to-side mismatch", "tp_inj_mis_"),
            ("2: bottom-plate switch injection", "bp_inj_"),
            ("3: the fourth leg's settling cost", "set_err_"),
            ("4: second-order C_par-mismatch residue", "dres_"),
        ):
            with self.subTest(term=term):
                self.assertTrue(
                    [k for k in m if k.startswith(prefix)],
                    f"DR-0014 risk term {term} has no measurement",
                )

    def test_the_signal_dependence_of_term_one_is_measured_not_asserted(self):
        """DR-0014's claim is that the top-plate switch's injection is an
        OFFSET. That is only shown by a number spanning the input range."""
        m = gen.dr14_manifest()["measure"]
        self.assertIn("tp_inj_signal_dep_lsb", m)
        for i in range(len(gen.DR14_LEVELS)):
            self.assertIn(f"tp_inj_mis_l{i}_lsb", m)

    def test_term_two_is_read_at_the_zero_differential_level(self):
        """At f = 0 the ideal sampled step is exactly zero, so the differential
        top plate after the bottom plates move IS their injection mismatch --
        no difference of two large numbers, no `meas` precision floor."""
        self.assertIn(0.0, gen.DR14_LEVELS)

    def test_the_top_plate_switch_opens_a_whole_bit_cycle_first(self):
        """The two-phase sample is the mechanism DR-0014 rests on: if the two
        edges ever coincided, the deck would be measuring top-plate sampling
        again and nothing would say so."""
        self.assertLess(gen.DR14_TP_FALL_NS, gen.DR14_BP_FALL_NS)
        self.assertAlmostEqual(
            gen.DR14_BP_FALL_NS - gen.DR14_TP_FALL_NS, gen.CLK_PERIOD_NS
        )

    def test_the_three_leg_ab_partner_is_the_shipped_cell_minus_one_leg(self):
        """Term 3 is attributable to the fourth leg only if the A/B partner
        differs from the shipped cell by exactly that leg and its driver."""
        deck = self._deck()
        four = deck.split(".subckt adc_cdac_cell")[1].split(".ends")[0]
        three = deck.split(".subckt tb3_cdac_cell")[1].split(".ends")[0]

        def devices(block: str) -> list[str]:
            return [
                " ".join(ln.split())
                for ln in block.splitlines()
                if ln.lower().startswith("x")
            ]

        dropped = [d for d in devices(four) if d not in devices(three)]
        self.assertEqual(len(dropped), 2, dropped)  # the leg and its driver
        self.assertTrue(any(d.startswith("Xsi ") for d in dropped), dropped)
        self.assertTrue(any(d.startswith("Xdi ") for d in dropped), dropped)
        # and nothing was added or resized on the way
        self.assertEqual(
            [d for d in devices(three) if d not in devices(four)], []
        )

    def test_the_reon_path_is_nine_parallel_cell_tgates_per_side(self):
        """The Input-structure row's R_on is re-taken for the path DR-0014
        BUILT -- one T-gate per switched weight in parallel, not one dedicated
        switch. A miscount here silently rescales the published ohms."""
        deck = self._deck()
        for j in range(len(gen.DR14_RON_FRACS)):
            legs = [
                ln
                for ln in deck.splitlines()
                if ln.startswith(f"Xr{j}g") and ln.endswith(f"wn={gen.CDAC_SW_WN} wp={gen.CDAC_SW_WP}")
            ]
            with self.subTest(level=j):
                self.assertEqual(len(legs), len(gen.WEIGHTS))
        self.assertEqual(len(gen.WEIGHTS), 9)

    def test_the_deck_carries_the_committed_dut_verbatim(self):
        """This is a VERIFICATION deck: it must not be a second, divergent copy
        of the converter. Same guard the three spec-line decks carry."""
        deck = self._deck()
        self.assertIn((REPO / "design" / "adc-top" / "adc_top.spice").read_text(), deck)
        self.assertIn(gen.comparator_block(), deck)

    def test_it_does_not_instantiate_the_superseded_sampling_switch(self):
        deck = self._deck()
        self.assertEqual(
            [
                ln
                for ln in deck.splitlines()
                if ln.lower().startswith("x") and "adc_tgate_dum" in ln
            ],
            [],
        )
        self.assertIn("adc_tp_sw", deck)


class EvidenceConformanceTests(unittest.TestCase):
    """`sim/README.md`'s ADC extension fields are validated by the harness;
    catch a non-conforming manifest here instead of after a long sweep."""

    def test_evidence_blocks_validate(self):
        sys.path.insert(0, str(REPO / "sim"))
        from harness.evidence import from_manifest  # noqa: PLC0415

        for name, manifest in (
            ("adc-inl-dnl", gen.inl_manifest()),
            ("adc-enob-fft", gen.fft_manifest()),
            ("adc-power", gen.power_manifest()),
            ("top-plate-cpar", gen.cpar_manifest()),
            ("dr0014-sampling", gen.dr14_manifest()),
        ):
            with self.subTest(experiment=name):
                from_manifest(manifest["evidence"]).validate()

    def test_committed_manifests_are_valid_json_and_name_themselves(self):
        for slug, target in (
            ("adc-inl-dnl", "inl-json"),
            ("adc-enob-fft", "fft-json"),
            ("adc-power", "power-json"),
            ("top-plate-cpar", "cpar-json"),
            ("dr0014-sampling", "dr14-json"),
        ):
            with self.subTest(experiment=slug):
                data = json.loads((REPO / gen.TARGETS[target][0]).read_text())
                self.assertEqual(data["name"], slug)

    def test_capacitor_corners_are_used_not_the_mos_default(self):
        """sim/harness/README.md: a MOS-only sweep leaves both capacitor
        families typical, and every claim in this suite rides on the CDAC."""
        for manifest in (
            gen.inl_manifest(),
            gen.fft_manifest(),
            gen.power_manifest(),
        ):
            with self.subTest(experiment=manifest["name"]):
                self.assertEqual(manifest["corners"], ["cdac"])


if __name__ == "__main__":
    unittest.main()
