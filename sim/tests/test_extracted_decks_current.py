#!/usr/bin/env python3
"""Every post-layout `gen_extracted_*_tb.py` generator and its committed
deck must agree -- issue #123, extended to the last two generators by #131.

    python3 -m unittest discover -s sim/tests -v

`layout/adc-top/parasitics/gen_extracted_{inl_dnl,enob_fft,power,
switch_ron,dr0014_sampling,timing_budget}_tb.py` each implement a `--check`
mode (mirroring
`design/adc-top/gen_adc_top.py --check`, guarded by
`test_adc_top_netlist.py`), but nothing wired those checks into CI: three of
the first four decks drifted a full extraction generation (158 -> 2938
parasitic R elements, i.e. the pre-`875eac3`-pin star-split topology vs the
`klayout-tools#593` in-path topology that pin bump landed) without anyone
noticing until issue #123 was filed, because no test or workflow ever called
`--check`.

Issue #123's fix covered four of the six generators in that directory;
`dr0014_sampling` and `timing_budget` were left uncovered, which is exactly
the "silent gap" the `GENERATORS` comment below warns about -- the next
`layout/toolchain.json` pin bump could have drifted them a full extraction
generation in silence. Issue #131 closes that: all six are guarded here.

Like `test_adc_top_netlist.py`, this needs neither ngspice nor the PDK --
each generator only re-derives its output text from
`layout/adc-top/parasitics/reports/` (committed) and diffs it against the
committed `sim/*/testbench/*.spice` file, so it runs on the PDK-free CI path
on every pull request (`sim/selftest.sh` stage 1 /
`python3 -m unittest discover -s sim/tests -t sim/tests`).
"""

from __future__ import annotations

import ast
import contextlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

REPO = Path(__file__).resolve().parents[2]
PARASITICS_DIR = REPO / "layout" / "adc-top" / "parasitics"

#: (generator script, committed output it checks) -- kept explicit rather than
#: globbed, so a generator added to the directory without a matching entry
#: here is a silent gap, not a silently-covered one.
GENERATORS = {
    "inl_dnl": (
        "gen_extracted_inl_dnl_tb.py",
        "sim/adc-inl-dnl/testbench/tb_adc_inl_dnl_extracted.spice",
    ),
    "enob_fft": (
        "gen_extracted_enob_fft_tb.py",
        "sim/adc-enob-fft/testbench/tb_adc_enob_fft_extracted.spice",
    ),
    "power": (
        "gen_extracted_power_tb.py",
        "sim/adc-power/testbench/tb_adc_power_extracted.spice",
    ),
    "switch_ron": (
        "gen_extracted_switch_ron_tb.py",
        "sim/device-switch-ron/testbench/tb_switch_ron_extracted.spice",
    ),
    # Writes into a SIBLING testbench directory (`testbench-extracted/`), not
    # `testbench/`, because its manifest is explicitly scoped to Groups A+C --
    # see gen_extracted_dr0014_sampling_tb.py's "Why a second testbench
    # directory" section. Same experiment directory either way.
    "dr0014_sampling": (
        "gen_extracted_dr0014_sampling_tb.py",
        "sim/dr0014-sampling/testbench-extracted/tb_dr0014_sampling_extracted.spice",
    ),
    "timing_budget": (
        "gen_extracted_timing_budget_tb.py",
        "sim/timing-budget-closure/testbench/tb_timing_budget_closure_extracted.spice",
    ),
}

#: Every name the committed `ADC_BLOCK` extractions give the comparator's two
#: load-resistor pins, and the tag-less net each must land on: the dotted pair
#: of the older reports (issue #118) and the underscored pair of the newest,
#: which `_latest_report("ADC_BLOCK")` selects (issue #1044).
COMPARATOR_LOAD_PINS = {
    "XCMP.pon": "xcmp_pon",
    "XCMP.pop": "xcmp_pop",
    "XCMP_pon": "xcmp_pon",
    "XCMP_pop": "xcmp_pop",
}


class ExtractedDecksCurrentTests(unittest.TestCase):
    """Anti-drift check: each generator's `--check` must exit 0 against the
    committed deck it targets. Regenerate (no flags) and diff, not just
    re-parse -- same discipline as `test_adc_top_netlist.py`."""

    def test_all_generator_scripts_exist(self):
        for name, (script, _out) in sorted(GENERATORS.items()):
            with self.subTest(target=name):
                self.assertTrue(
                    (PARASITICS_DIR / script).is_file(), f"missing {script}"
                )

    def test_committed_decks_match_their_generator(self):
        for name, (script, out_rel) in sorted(GENERATORS.items()):
            with self.subTest(target=name):
                out_path = REPO / out_rel
                self.assertTrue(out_path.is_file(), f"{out_rel} is missing")
                result = subprocess.run(
                    [sys.executable, str(PARASITICS_DIR / script), "--check"],
                    cwd=REPO,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(
                    result.returncode,
                    0,
                    f"{out_rel} is stale -- run: python3 "
                    f"{(PARASITICS_DIR / script).relative_to(REPO)}\n"
                    f"stdout: {result.stdout}\nstderr: {result.stderr}",
                )


class ComparatorLoadPinWiringTests(unittest.TestCase):
    """`gen_extracted_core_tb._wire_pin()` wires each extracted-core pin by
    exact name and raises on one it does not know, so a renamed pin is a loud
    failure rather than a silent misconnection (issue #118).

    Issue #1044 is that refusal firing: the newest committed `ADC_BLOCK`
    extractions name the comparator's two load-resistor pins
    `XCMP_pon`/`XCMP_pop`, without the dot, so both composition entry points
    for that core raised before any simulation ran -- and every test in this
    file stayed green throughout, because all six guarded decks are `ADC_TOP`
    decks, which expose neither pin. These tests compose both entry points
    against the committed extraction itself.

    Stdlib-only like the rest of this file: deck composition reads nothing but
    the committed report, so the `Pdk` is a path-only stand-in and nothing is
    simulated."""

    @staticmethod
    def _core():
        sys.path.insert(0, str(PARASITICS_DIR))
        import gen_extracted_core_tb  # noqa: PLC0415  (path-dependent import)

        return gen_extracted_core_tb

    @staticmethod
    def _harness():
        sys.path.insert(0, str(REPO / "sim"))
        from harness import corners, pdk  # noqa: PLC0415  (path-dependent import)

        return corners, pdk

    @staticmethod
    def _smoke_verifier():
        sys.path.insert(0, str(PARASITICS_DIR))
        import verify_extracted_core_conversion  # noqa: PLC0415  (path-dependent)

        return verify_extracted_core_conversion

    @staticmethod
    def _subckt_pins(deck: str, top: str) -> list[str]:
        """The pin list of the `.SUBCKT <top>` line, in order -- the positional
        reference its `Xdut` instance is wired against."""
        for line in deck.splitlines():
            tokens = line.split()
            if [t.upper() for t in tokens[:2]] == [".SUBCKT", top.upper()]:
                return tokens[2:]
        raise AssertionError(f"no .SUBCKT {top} line in the deck")

    def _instance(self, deck: str, name: str) -> list[str]:
        """`name`'s tokens: its own line plus the `+` continuation lines
        `gen_sar_logic._wrap()` splits a long instance over."""
        lines = deck.splitlines()
        starts = [i for i, line in enumerate(lines) if line.split()[:1] == [name]]
        self.assertEqual(len(starts), 1, f"expected one {name} instance")
        tokens = lines[starts[0]].split()
        for line in lines[starts[0] + 1 :]:
            if not line.startswith("+"):
                break
            tokens += line[1:].split()
        return tokens

    def assert_load_pins_wired(self, deck: str) -> None:
        """`Xdut ... ADC_BLOCK` connects each comparator load pin, at its own
        `.SUBCKT` position, to its dedicated net."""
        pins = self._subckt_pins(deck, "ADC_BLOCK")
        dut = self._instance(deck, "Xdut")
        self.assertEqual(dut[-1], "ADC_BLOCK")
        nets = dut[1:-1]
        self.assertEqual(len(nets), len(pins), "Xdut arity differs from .SUBCKT")
        self.assertEqual(
            {pin: net for pin, net in zip(pins, nets) if pin in COMPARATOR_LOAD_PINS},
            {"XCMP_pon": "ex_xcmp_pon", "XCMP_pop": "ex_xcmp_pop"},
        )

    def test_every_spelling_lands_on_its_own_dedicated_net(self):
        """The dotted spellings map to the same nets the underscored ones do."""
        core = self._core()
        for pin, net in COMPARATOR_LOAD_PINS.items():
            with self.subTest(pin=pin):
                self.assertEqual(core._wire_pin(pin, "t9"), f"t9_{net}")

    def test_unknown_comparator_pin_still_raises(self):
        """The branch stays an exact match: a near-miss falls through to the
        refuse-to-guess `ValueError` instead of being caught by it."""
        core = self._core()
        for pin in ("XCMP_pom", "XCMP.pom"):
            with self.subTest(pin=pin):
                with self.assertRaises(ValueError):
                    core._wire_pin(pin, "t9")

    def test_library_and_core_composes_the_committed_adc_block(self):
        """`gen_extracted_core_tb.library_and_core("ADC_BLOCK")` -- the deck
        behind that generator's own `--top ADC_BLOCK`."""
        text, _pins = self._core().library_and_core("ADC_BLOCK")
        self.assert_load_pins_wired(text)

    def test_conversion_smoke_deck_composes_the_committed_adc_block(self):
        """`verify_extracted_core_conversion.compose_deck("ADC_BLOCK", ...)` --
        the deck behind that script's `--top ADC_BLOCK`."""
        corners, pdk = self._harness()
        path_only = pdk.Pdk(
            path=Path("/nonexistent/gf180mcuD"), variant="gf180mcuD", source="test"
        )
        deck, _decode_ns = self._smoke_verifier().compose_deck(
            "ADC_BLOCK", path_only, corners.CORNERS["tt"], 27.0, 3.3
        )
        self.assert_load_pins_wired(deck)


class DerivedSaveSetTests(unittest.TestCase):
    """`gen_extracted_core_tb.measured_vectors()` derives each deck's `.save`
    set from its manifest with a regex that matches only single-node `v(x)` /
    `i(x)`. A differential `v(a,b)` or a `par('<expr>')` entry would fall
    OUTSIDE that regex and simply not appear in the `.save` line -- so the
    deck would be generated, committed and `--check`-clean while quietly not
    retaining a vector the run measures, surfacing much later as ngspice's
    "no such vector" plus a missing measurement.

    Issue #131 made that refusal explicit rather than silent; these tests keep
    it that way, so a future manifest cannot reintroduce the silent drop by
    deleting a comment.

    Issue #1027 closed a second silent drop of the same shape: the `v(x)`
    half of that regex was a private copy of `harness.runner`'s, and the two
    disagreed on a node name beginning with a digit (`v(12)`). The harness
    now owns the one definition and this module imports it; the tests below
    keep the two save lists agreeing and keep the private copy gone."""

    @staticmethod
    def _core():
        sys.path.insert(0, str(PARASITICS_DIR))
        import gen_extracted_core_tb  # noqa: PLC0415  (path-dependent import)

        return gen_extracted_core_tb

    @staticmethod
    def _harness():
        sys.path.insert(0, str(REPO / "sim"))
        from harness import runner, testbench  # noqa: PLC0415  (path-dependent import)

        return runner, testbench

    def test_single_node_refs_are_derived(self):
        core = self._core()
        self.assertEqual(
            core.measured_vectors(
                {
                    "analyses": ["meas tran a MAX v(topp) FROM=1u", "tran 1n 1u"],
                    "measure": {"m": "i(vvdd)"},
                }
            ),
            ["i(vvdd)", "v(topp)"],
        )

    def test_differential_and_par_refs_raise(self):
        core = self._core()
        for text in (
            "meas tran d MAX v(topp,topn)",
            "meas tran d MAX v(12,ref)",
            "meas tran d MAX par('v(a)*2')",
        ):
            with self.subTest(form=text):
                with self.assertRaises(ValueError):
                    core.measured_vectors({"analyses": [text]})

    def test_digit_leading_node_names_are_derived(self):
        """An extracted netlist can name a node `12`. The harness's save list
        already reads `v(12)`, but the private matcher this module used to
        keep required a leading letter or underscore -- so beside another
        recognised reference, `v(12)` dropped out of the derived `.save` set
        without a word and the deck failed at run time on "no such vector"
        (issue #1027)."""
        core = self._core()
        manifest = {
            "analyses": [
                "tran 1n 1u",
                "meas tran peak MAX v(out)",
                "meas tran extra MAX v(12)",
            ],
            "measure": {"delta": "extra-peak"},
        }
        self.assertEqual(core.measured_vectors(manifest), ["v(12)", "v(out)"])
        self.assertEqual(
            core.saved_vectors_lines(manifest)[-1], ".save v(12) v(out)"
        )

    def test_reads_the_same_node_voltages_as_the_harness_save_list(self):
        """The two save lists keep their own policies -- this one also saves
        `i(...)`, sorts, and raises `ValueError`; the harness refuses
        `i(...)`, keeps first-seen order, and raises `UnsupportedSaveList` --
        but they must not disagree about WHICH node voltages a manifest reads,
        nor about refusing a differential one (issue #1027)."""
        core = self._core()
        runner, testbench = self._harness()

        def both(form):
            analyses = ["tran 1n 1u", f"meas tran m MAX {form}"]
            tb = testbench.Testbench(
                directory=REPO, name="x", netlist=Path("x.spice"),
                analyses=tuple(analyses), measure={},
            )
            return analyses, tb

        for form in ("v(out)", "v(12)", "v(out)-v(12)", "V(out)", "v( 12 )"):
            with self.subTest(form=form):
                analyses, tb = both(form)
                self.assertEqual(
                    sorted(runner.measured_vectors(tb)),
                    core.measured_vectors({"analyses": analyses}),
                )
        for form in ("v(topp,topn)", "v(12,topn)", "v(out,12)"):
            with self.subTest(form=form):
                analyses, tb = both(form)
                with self.assertRaises(runner.UnsupportedSaveList):
                    runner.measured_vectors(tb)
                with self.assertRaises(ValueError):
                    core.measured_vectors({"analyses": analyses})

    def test_generator_owns_no_node_voltage_matcher_of_its_own(self):
        """`harness.runner.NODE_REF_RE` is the ONE definition of what a
        node-voltage reference looks like. Checked on behaviour rather than on
        a name -- a private matcher can be spelled anything, the lesson
        `test_probes_call_the_shared_helper_and_define_no_private_copy`
        records from #954 -- so any regex this module defines that recognises
        a single-node `v(...)` fails here, whatever it is called."""
        core = self._core()
        runner, _ = self._harness()
        # Distinct compiled patterns compare equal when their source and flags match.
        private = sorted(
            name
            for name, attr in vars(core).items()
            if isinstance(attr, re.Pattern)
            and attr is not runner.NODE_REF_RE
            and attr is not runner.DIFF_NODE_REF_RE
            and attr.search("v(out) v(12)")
        )
        self.assertEqual(
            private, [],
            "re-forked the node-voltage matcher; derive .save voltages from "
            "harness.runner.NODE_REF_RE",
        )

    def test_generator_derives_saved_voltages_with_the_harness_matcher(self):
        """A cached re.compile() can give a private definition the shared identity."""
        core = self._core()
        runner, _ = self._harness()
        manifest = {"analyses": ["meas tran m MAX v(out)-v(ref)"]}
        with patch.object(runner, "NODE_REF_RE", re.compile(r"v\((ref)\)")):
            self.assertEqual(core.saved_vectors_lines(manifest)[-1], ".save v(ref)")

    def test_every_guarded_deck_saves_its_manifests_vectors(self):
        """The committed `.save` line of each deck that carries one must name
        exactly the vectors that deck's own manifest reads -- the derivation
        actually reaching the committed artefact, not just the function."""
        core = self._core()
        pairs = {
            "dr0014_sampling": (
                "sim/dr0014-sampling/testbench-extracted/tb.json",
                GENERATORS["dr0014_sampling"][1],
            ),
            "timing_budget": (
                "sim/timing-budget-closure/testbench/tb.json",
                GENERATORS["timing_budget"][1],
            ),
        }
        for name, (manifest_rel, deck_rel) in sorted(pairs.items()):
            with self.subTest(target=name):
                manifest = json.loads((REPO / manifest_rel).read_text())
                saved = [
                    line
                    for line in (REPO / deck_rel).read_text().splitlines()
                    if line.startswith(".save ")
                ]
                self.assertEqual(len(saved), 1, f"{deck_rel}: expected one .save")
                self.assertEqual(
                    saved[0].split()[1:], core.measured_vectors(manifest)
                )


class SharedMeasHelperTests(unittest.TestCase):
    """`gen_extracted_core_tb.meas()` is the single copy of the ngspice
    result-scraper that `probe_gain_err_settling.py`,
    `probe_comparator_load_short.py` and `probe_power_cmp_anomaly.py` each
    used to define privately, byte-identically, as `_meas()` (issue #176).

    These tests pin the exact semantics those three probes were relying on,
    so the consolidation is demonstrably behaviour-preserving and a future
    tightening (anchoring to `^name = value$` the way
    `harness.runner.parse_measurements` does, accepting `inf` literals) has
    to change them deliberately rather than silently altering what three
    recorded PVT campaigns' numbers meant. Stdlib-only: no ngspice, no PDK,
    so it runs on the PDK-free CI path."""

    @staticmethod
    def _core():
        sys.path.insert(0, str(PARASITICS_DIR))
        import gen_extracted_core_tb  # noqa: PLC0415  (path-dependent import)

        return gen_extracted_core_tb

    def test_parses_the_forms_ngspice_actually_prints(self):
        meas = self._core().meas
        for text, name, want in (
            ("elo = 1.5", "elo", 1.5),
            ("elo=1.5", "elo", 1.5),  # no surrounding whitespace
            ("elo   =   -4.5e-05", "elo", -4.5e-05),  # padded, sci notation
            ("other = 1\nicmp00 = 2.5e-06\n", "icmp00", 2.5e-06),  # multiline
            ("  elo = 3 (trailing text)", "elo", 3.0),  # unanchored on both ends
            ("elo = 1.0\nelo = 2.0", "elo", 1.0),  # first match wins
        ):
            with self.subTest(text=text, name=name):
                self.assertEqual(meas(text, name), want)

    def test_absent_name_is_nan_not_an_exception(self):
        """A corner that did not converge prints no line at all. The probes
        propagate the `nan` through their arithmetic and report it as a
        failed point -- they do not catch an exception, so returning `nan`
        rather than raising is load-bearing."""
        value = self._core().meas("nothing here", "elo")
        self.assertNotEqual(value, value)  # nan != nan

    def test_name_must_start_on_a_word_boundary(self):
        """The leading `\\b` is what keeps `d1` from matching inside `xd1`.
        `probe_comparator_load_short.py` scrapes single-character-suffixed
        names (`d0`..`dN`, `p0`.., `n0`..) out of a log that also carries
        node names containing them, so this is not hypothetical."""
        value = self._core().meas("xelo = 9.0", "elo")
        self.assertNotEqual(value, value)  # nan != nan

    def test_probes_call_the_shared_helper_and_define_no_private_copy(self):
        """The point of #176: no probe may carry its own fork again. #954
        extended this to the two scripts #176's `def _meas(` grep missed --
        they spelled the same unanchored regex `_CODE_RE_TMPL` /
        `_MEAS_RE_TMPL`, so a name-based grep alone could not flag them."""
        for script, private in (
            ("probe_gain_err_settling.py", ("def _meas(",)),
            ("probe_comparator_load_short.py", ("def _meas(",)),
            ("probe_power_cmp_anomaly.py", ("def _meas(",)),
            ("verify_extracted_core_conversion.py", ("_CODE_RE_TMPL",)),
            ("measure_extracted_gain_err.py", ("_MEAS_RE_TMPL",)),
        ):
            with self.subTest(script=script):
                text = (PARASITICS_DIR / script).read_text()
                for fragment in private:
                    self.assertNotIn(fragment, text)
                self.assertIn("G.meas(", text)
                self.assertIn("import gen_extracted_core_tb as G", text)


class SharedPvtPreambleTests(unittest.TestCase):
    """`gen_extracted_core_tb.pvt_preamble()` is the single emitter of the
    PVT-corner preamble (`.param`/`.include`/`.lib`/`.temp`) for this
    directory (issue #162) -- two earlier hand-typed copies silently omitted
    `.temp` and ran PVT sweeps at ngspice's default 27 C (see
    `pvt_temp_line`'s docstring), which is the failure mode centralising the
    block exists to make fixable once. Issue #954 removed the last private
    copy, `measure_extracted_regeneration.py`'s byte-identical
    `_common_head`; this keeps any script from growing a new one."""

    def test_no_parasitics_script_hand_emits_the_preamble(self):
        for path in sorted(PARASITICS_DIR.glob("*.py")):
            if path.name == "gen_extracted_core_tb.py":
                continue
            with self.subTest(script=path.name):
                text = path.read_text()
                self.assertNotIn(
                    "design_include", text,
                    "hand-emits the PDK include line; call "
                    "gen_extracted_core_tb.pvt_preamble()/pvt_includes()",
                )
                self.assertNotIn(
                    ".temp ", text,
                    "hand-emits the .temp directive; call "
                    "gen_extracted_core_tb.pvt_preamble()/pvt_temp_line()",
                )


class ExtractedRegenerationDeckTests(unittest.TestCase):
    """`measure_extracted_regeneration.py` runs TWO ngspice decks per PVT
    point against the same extracted `ADC_BLOCK` comparator: an offset ramp
    (`compose_offset_deck()`) and #9's overdrive ladder referred to that
    measured offset (`compose_ladder_deck()`). `vos_v` from the first pass
    only means something for the second if both decks drive the exact same
    core, so issue #1194 routes both composers through ONE `_compose_deck()`
    skeleton and reuses `gen_extracted_core_tb.gtop` instead of re-executing
    `design/adc-top/gen_adc_top.py` into a second module object (which left
    `G.gtop is gtop` False and `sys.modules["gen_adc_top"]` clobbered), as
    every sibling parasitics script already does.

    Stdlib-only like the rest of this file: deck composition reads nothing but
    the committed extraction, so the `Pdk` is a path-only stand-in and nothing
    is simulated."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(PARASITICS_DIR))
        sys.path.insert(0, str(REPO / "sim"))
        import measure_extracted_regeneration  # noqa: PLC0415  (path-dependent import)
        from harness import corners, pdk  # noqa: PLC0415  (path-dependent import)

        cls.regen = measure_extracted_regeneration
        path_only = pdk.Pdk(
            path=Path("/nonexistent/gf180mcuD"), variant="gf180mcuD", source="test"
        )
        tt = corners.CORNERS["tt"]
        cls.vos_v = 0.0032
        cls.offset = cls.regen.compose_offset_deck(path_only, tt, 27.0, 3.3)
        cls.ladder, _timing = cls.regen.compose_ladder_deck(
            path_only, tt, 27.0, 3.3, cls.vos_v, cls.regen._read_ladder()
        )

    def test_reuses_the_shared_gen_adc_top_module(self):
        """`gtop` IS the module `gen_extracted_core_tb` already loaded: no
        second execution of `gen_adc_top.py`, no clobbered registration."""
        self.assertIs(self.regen.gtop, self.regen.G.gtop)
        self.assertIs(sys.modules["gen_adc_top"], self.regen.G.gtop)

    def test_both_passes_assemble_the_deck_through_one_skeleton(self):
        """The structural tell: every skeleton step is written ONCE, in
        `_compose_deck()` -- never once per pass -- so a change to the library
        block, bias preamble, differential driver or `.control` header cannot
        land in one deck and silently miss the other."""
        text = (PARASITICS_DIR / "measure_extracted_regeneration.py").read_text()
        for step in ("G.core_pins(", "G.pvt_preamble(", "gtop.comparator_block()",
                     "gtop.sar.library()", "gtop._preamble(",
                     "_dut_and_biases(pins)", '".control"', '".endc"', '".end"'):
            with self.subTest(step=step):
                self.assertEqual(
                    text.count(step), 1,
                    f"{step} appears {text.count(step)}x -- a pass re-forked the "
                    "deck skeleton instead of routing through _compose_deck()",
                )

    def _pwl_line(self, deck: str) -> int:
        """Index of the pass-specific `v<TAG>da ... pwl(...)` source line."""
        return next(i for i, line in enumerate(deck.splitlines())
                    if line.startswith(f"v{self.regen.TAG}da "))

    @staticmethod
    def _header_len(lines: list[str]) -> int:
        """The deck's leading block of `*` comment lines: its pass-specific
        header, which the shared skeleton does not own."""
        n = 0
        while lines[n].startswith("*"):
            n += 1
        return n

    def test_both_decks_drive_the_same_extracted_comparator(self):
        """Byte-level: apart from the pass-specific header, PWL source and
        `.control` body, the two decks are the same text -- corner line, PVT
        preamble, library, remediated core, bias preamble, `Xdut` + array
        ties, then the differential driver and the `.control` header."""
        off = self.offset.splitlines()
        lad = self.ladder.splitlines()
        i_off = self._pwl_line(self.offset)
        i_lad = self._pwl_line(self.ladder)
        self.assertEqual(off[1], lad[1])
        self.assertTrue(off[1].startswith("* corner="))
        self.assertEqual(off[self._header_len(off):i_off],
                         lad[self._header_len(lad):i_lad])
        tag = self.regen.TAG
        self.assertEqual(off[i_off + 1:i_off + 7], lad[i_lad + 1:i_lad + 7])
        self.assertEqual(off[i_off + 1:i_off + 7], [
            f"E{tag}p {tag}_topp vcmn {tag}_da 0 0.5",
            f"E{tag}n {tag}_topn vcmn {tag}_da 0 -0.5",
            "",
            ".control",
            "set numdgt=10",
            "set noaskquit",
        ])
        self.assertEqual(off[-2:], [".endc", ".end"])
        self.assertEqual(lad[-2:], [".endc", ".end"])

    def test_ladder_pwl_is_referred_to_the_measured_offset(self):
        """The skeleton takes the PWL body from its caller: the ladder's first
        point sits at `vos_v + dv_halfn`, not at the bare ladder step."""
        dv_halfn = self.regen._read_ladder()["dv_halfn"]
        first = self.ladder.splitlines()[self._pwl_line(self.ladder)].split("pwl(")[1]
        self.assertTrue(first.startswith(f"0.000n {self.vos_v + dv_halfn!r} "),
                        f"ladder PWL does not start at vos_v + dv_halfn: {first[:40]!r}")


class ExtractedTimingBudgetModuleTests(unittest.TestCase):
    """`gen_extracted_timing_budget_tb.py` reads its timing constants from the
    SAME `gen_sar_logic` module `gen_extracted_core_tb.gtop` already loaded --
    issue #1199.

    Its `import gen_extracted_core_tb as G` already brings `gen_adc_top.py`
    (and with it `gen_sar_logic.py`) along as `G.gtop.sar`, yet the script
    re-executed `design/sar-logic/gen_sar_logic.py` through a private
    `importlib.util.spec_from_file_location()` and overwrote
    `sys.modules["gen_sar_logic"]`, so `TB.gsar is G.gtop.sar` was False: the
    deck's constants and the netlist it re-derives came from two executions of
    one file. Every sibling reuses `G.gtop.sar` directly (#1194 did the same
    for `measure_extracted_regeneration.py`); this keeps it that way.

    Kept out of `SharedConversionChainTests` on purpose: that class guards
    the three `ex`-tagged chain scripts, a different contract."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(PARASITICS_DIR))
        import gen_extracted_timing_budget_tb  # noqa: PLC0415  (path-dependent import)

        cls.tb = gen_extracted_timing_budget_tb

    def test_reuses_the_shared_gen_sar_logic_module(self):
        """`gsar` IS `G.gtop.sar`: no second execution of `gen_sar_logic.py`
        into a module of the script's own."""
        self.assertIs(self.tb.gsar, self.tb.G.gtop.sar)

    def test_import_leaves_the_gen_sar_logic_registration_alone(self):
        """The old script hard-set `sys.modules["gen_sar_logic"]` to its own
        re-executed copy. Pinned in a fresh interpreter on purpose: this
        suite's `_loadmod.py` legitimately re-registers `gen_sar_logic` by
        path in later-discovered test modules, which an in-process check
        could not tell apart from the script clobbering it."""
        probe = (
            "import sys\n"
            f"sys.path.insert(0, {str(PARASITICS_DIR)!r})\n"
            "import gen_extracted_core_tb as G\n"
            "before = sys.modules['gen_sar_logic']\n"
            "import gen_extracted_timing_budget_tb as TB\n"
            "assert TB.gsar is G.gtop.sar, 'gsar is not G.gtop.sar'\n"
            "assert sys.modules['gen_sar_logic'] is before, 're-registered'\n"
            "assert sys.modules['gen_sar_logic'] is G.gtop.sar, 'not G.gtop.sar'\n"
        )
        result = subprocess.run(
            [sys.executable, "-c", probe],
            cwd=REPO, capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_loads_no_private_copy_of_gen_sar_logic(self):
        """The structural tell: nothing in the script names `importlib` or a
        file-path module load any more."""
        text = (PARASITICS_DIR / "gen_extracted_timing_budget_tb.py").read_text()
        self.assertNotIn("importlib", text)
        self.assertNotIn("spec_from_file_location", text)


class SharedEmitHelperTests(unittest.TestCase):
    """`gen_extracted_core_tb.emit_generated()` is the single copy of the
    check-or-write `main()` tail that all six generators in `GENERATORS` used
    to carry privately -- three byte-identically, one with an extra `OK:`
    print, and two as hand-rolled `MISSING`/`STALE`/`up to date` variants
    (issue #780, the same consolidation as `meas()` in #176 and `run_op()`
    in #180).

    These tests pin the three things the consolidation is allowed to decide,
    because `ExtractedDecksCurrentTests` above asserts on the return code
    alone and so cannot see them:

    1. the exit status of each mode (what CI actually gates on),
    2. that `--check` writes NOTHING, ever (the committed decks under `sim/`
       are append-only evidence, so a `--check` that wrote would be a bug no
       staleness test could catch), and
    3. that a plain run writes only when the bytes would change -- the
       behaviour two of the six did not have, and the reason a regeneration
       now leaves `git status` clean.

    Stdlib-only (`tempfile`, no ngspice, no PDK), so it runs on the PDK-free
    CI path with the rest of this file."""

    @staticmethod
    def _core():
        sys.path.insert(0, str(PARASITICS_DIR))
        import gen_extracted_core_tb  # noqa: PLC0415  (path-dependent import)

        return gen_extracted_core_tb

    def setUp(self):
        self.emit = self._core().emit_generated
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        # A not-yet-created parent, so the write path's mkdir is exercised.
        self.out = self.tmp / "testbench" / "tb.spice"

    def test_check_on_a_missing_file_is_stale_and_writes_nothing(self):
        with contextlib.redirect_stderr(io.StringIO()) as err:
            status = self.emit("deck\n", self.out, check=True)
        self.assertEqual(status, 1)
        self.assertIn("STALE:", err.getvalue())
        self.assertFalse(self.out.exists(), "--check must never write")
        self.assertFalse(self.out.parent.exists(), "--check must not mkdir")

    def test_check_on_a_differing_file_is_stale_and_leaves_it_alone(self):
        self.out.parent.mkdir(parents=True)
        self.out.write_text("stale deck\n")
        with contextlib.redirect_stderr(io.StringIO()) as err:
            status = self.emit("deck\n", self.out, check=True)
        self.assertEqual(status, 1)
        self.assertIn("STALE:", err.getvalue())
        self.assertEqual(self.out.read_text(), "stale deck\n")

    def test_check_on_a_current_file_is_clean_and_silent(self):
        self.out.parent.mkdir(parents=True)
        self.out.write_text("deck\n")
        with contextlib.redirect_stdout(io.StringIO()) as out, \
                contextlib.redirect_stderr(io.StringIO()) as err:
            status = self.emit("deck\n", self.out, check=True)
        self.assertEqual(status, 0)
        self.assertEqual(out.getvalue(), "", "the majority behaviour is silent")
        self.assertEqual(err.getvalue(), "")

    def test_plain_run_creates_the_file_and_its_parent(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            status = self.emit("deck\n", self.out)
        self.assertEqual(status, 0)
        self.assertEqual(self.out.read_text(), "deck\n")
        self.assertIn("wrote", out.getvalue())

    def test_plain_run_does_not_rewrite_an_already_current_file(self):
        """Two of the six rewrote unconditionally. `sim/` is append-only
        evidence, so a no-op regeneration must not touch the file at all --
        asserted on mtime, not just on content, because content alone cannot
        tell a skipped write from an identical one."""
        self.out.parent.mkdir(parents=True)
        self.out.write_text("deck\n")
        before = self.out.stat().st_mtime_ns
        with contextlib.redirect_stdout(io.StringIO()) as out:
            status = self.emit("deck\n", self.out)
        self.assertEqual(status, 0)
        self.assertEqual(self.out.stat().st_mtime_ns, before)
        self.assertIn("unchanged", out.getvalue())

    def test_stdout_mode_prints_the_text_and_touches_no_file(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            status = self.emit("deck\n", self.out, check=True, stdout=True)
        self.assertEqual(status, 0)
        self.assertEqual(out.getvalue(), "deck\n")
        self.assertFalse(self.out.exists())
        self.assertFalse(self.out.parent.exists())

    def test_message_path_is_repo_relative_for_a_path_inside_the_repo(self):
        """The generators' own messages named the deck repo-relatively; the
        absolute-path fallback exists only for a path outside the repo (the
        tmpdirs above would otherwise raise instead of printing)."""
        core = self._core()
        deck_rel = GENERATORS["timing_budget"][1]
        self.assertEqual(core._repo_rel(REPO / deck_rel), deck_rel)
        self.assertEqual(core._repo_rel(self.out), str(self.out))

    def test_generators_call_the_shared_helper_and_define_no_private_tail(self):
        """The point of #780: no generator may carry its own fork again.

        `write_text` is the structural tell rather than a list of the removed
        message strings -- a generator that still decides for itself whether
        to write the deck has re-forked the tail no matter how it words the
        status line, and none of the six has any other reason to write a
        file (verified: zero `write_text` call sites across all six).

        The three `se` generators reach `emit_generated()` through
        `se_deck_main()`, which owns the whole CLI for them (#1202), so for
        those the tail they must call is that; the other three call
        `emit_generated()` directly."""
        se_scripts = {GENERATORS[name][0] for name in SharedLibraryAndCoreTests.SE_DECKS}
        for script, _out in sorted(GENERATORS.values()):
            with self.subTest(script=script):
                text = (PARASITICS_DIR / script).read_text()
                tail = "G.se_deck_main(" if script in se_scripts else "G.emit_generated("
                self.assertIn(tail, text)
                self.assertIn("import gen_extracted_core_tb as G", text)
                self.assertNotIn(
                    "write_text", text,
                    f"{script} writes its own deck -- re-forked the #780 tail",
                )


class SharedShadowReferenceTests(unittest.TestCase):
    """`gen_adc_top` holds the ONE definition of the ideal-shadow reference
    both benches measure converter error against: the two weighted DAC
    sources, the differential residue, the input-referred error and the
    strobe-gated |err| (issue #1043).

    `gen_extracted_core_tb.shadow_dac_and_error()` used to carry all five as a
    byte-identical copy. Byte-identical is not shared: the copy agreed because
    someone kept it in step by hand, so a change to the DAC weights, the
    residue sign or the strobe gate took two matching edits that nothing tied
    together -- and an extracted-vs-schematic comparison could have measured
    two different references with no check the wiser. The extracted emitter
    now calls the schematic generator's functions; these tests keep it that
    way, and keep the two emitters agreeing, whatever a copy is called."""

    #: The schematic generator's four emitters, and which of the five sources
    #: each one owns.
    SOURCES = (
        "shadow_dac",
        "shadow_residue",
        "shadow_error",
        "shadow_gated_error",
    )

    #: One source-level tell per B-source: a formula retyped under any
    #: function or variable name still carries its own.
    TELLS = (
        ("b{tag}dac<p|n>", (")*vcm+v(", "(1.0/512)*(")),
        ("b{tag}di", ("dacp)-v(",)),
        ("b{tag}e", ("di)-(v(",)),
        ("b{tag}ea", ("abs(v(",)),
    )

    @staticmethod
    def _core():
        sys.path.insert(0, str(PARASITICS_DIR))
        import gen_extracted_core_tb  # noqa: PLC0415  (path-dependent import)

        return gen_extracted_core_tb

    @staticmethod
    def _spice(lines) -> list[str]:
        return [ln for ln in lines if ln.strip() and not ln.startswith("*")]

    def test_extracted_block_follows_the_schematic_generator(self):
        """Replace one of the schematic generator's definitions and the
        extracted block must carry the replacement -- each of the four in
        turn, so the block keeps no private copy of any of the five sources."""

        def sentinel(_name):
            def emit(tag):
                return [f"sentinel {_name} {tag}"]

            return emit

        core = self._core()
        for name in self.SOURCES:
            with self.subTest(source=name), patch.object(
                core.gtop, name, sentinel(name)
            ):
                lines = self._spice(core.shadow_dac_and_error("ex", gated=True))
                self.assertIn(f"sentinel {name} ex", lines)

    def test_both_emitters_agree_for_the_same_tag(self):
        """The comparison contract: for one tag, the extracted block's SPICE
        lines are exactly the five B-sources `_core()` emits, comments aside.
        Only then are the extracted core and the schematic core measured
        against the same reference."""
        core = self._core()
        for tag in ("se", "ex"):
            with self.subTest(tag=tag):
                core_text = "\n".join(core.gtop._core(tag, "{vdd_val}")) + "\n"
                shadow = core_text.split("* ---- the ideal shadow", 1)[1]
                shadow = shadow.split("\n", 1)[1]
                schematic = self._spice(
                    shadow.split("* Decoded output code", 1)[0].splitlines()
                )
                extracted = self._spice(
                    core.shadow_dac_and_error(tag, gated=True)
                )
                self.assertEqual(extracted, schematic)
                self.assertEqual(
                    sum(line.startswith(f"b{tag}") for line in extracted), 5,
                    "expected the five shadow sources",
                )

    def test_no_parasitics_script_owns_a_copy_of_the_shadow_sources(self):
        """The next bench that needs the reference calls
        `shadow_dac_and_error()`; it does not retype the formula. A copy
        agrees on the day it is made and drifts after, which is the whole
        failure mode, so this reads the formula's own text: a copy survives it
        only by being a different formula."""
        for path in sorted(PARASITICS_DIR.glob("*.py")):
            with self.subTest(script=path.name):
                text = path.read_text()
                for source, tells in self.TELLS:
                    for tell in tells:
                        self.assertFalse(
                            tell in text,
                            f"{path.name} retypes {source}'s formula "
                            f"({tell!r}); call "
                            "gen_extracted_core_tb.shadow_dac_and_error()",
                        )


class SharedLibraryAndCoreTests(unittest.TestCase):
    """`gen_extracted_core_tb.library_and_core()` is the single emitter of the
    comparator + SAR-controller library, the extracted core's `.SUBCKT` and
    the wired conversion chain for the three `se`-tagged #13 decks (issue
    #1091), and `compose_se_deck()` the single emitter of the deck skeleton
    around it, with `se_deck_main()` the single copy of their CLI (issue
    #1202) -- the `se`-tagged counterparts of `compose_transient_deck()`
    (#1196) for the three generators in `GENERATORS`.

    Each of the three generators assembled the library's four pieces, then
    the whole deck around it and the same 14-line `argparse` tail, itself.
    They agreed because someone kept three copies in step by hand -- the
    failure mode behind the emit tail (#780) and the shadow sources (#1043).
    The helpers now take the caller's tag, header, stimulus and trailing
    lines, and these tests keep the three generators on them.

    Scoped to those three on purpose: their manifests read `se_*` nets and
    their committed decks are byte-guarded above, which is what the second
    test compares against; the helpers' own skeleton and CLI are
    `SharedSeDeckTests`'."""

    SE_DECKS = ("inl_dnl", "enob_fft", "power")

    FORK_TELLS = (
        "G.core_pins(",
        "G._core_extracted(",
        "gtop.comparator_block()",
        "gtop.sar.library()",
    )

    #: The deck skeleton and CLI `compose_se_deck()` / `se_deck_main()`
    #: assemble around the library (issue #1202), each piece of which the
    #: three generators used to emit themselves, byte-identically: the
    #: `.save` block, the supply/clock/network preamble, the shadow
    #: reference, the library call and the last line of the CLI.
    DECK_FORK_TELLS = (
        "G.library_and_core(",
        "G.saved_vectors_lines(",
        "gtop._preamble(",
        "G.shadow_dac_and_error(",
        "G.emit_generated(",
    )

    @staticmethod
    def _core():
        sys.path.insert(0, str(PARASITICS_DIR))
        import gen_extracted_core_tb  # noqa: PLC0415  (path-dependent import)

        return gen_extracted_core_tb

    def test_se_decks_assemble_the_library_through_the_shared_helper(self):
        """A generator that fetches the pins or the library pieces itself has
        re-forked the assembly, whatever order and separators it gives them
        -- and so has one that emits any piece of the deck around the
        library, or any line of the CLI around the deck, itself instead of
        calling `compose_se_deck()` / `se_deck_main()`, which make those
        calls on its behalf (issue #1202). `--check` cannot see that while
        the copy still agrees."""
        for name in self.SE_DECKS:
            script, _out = GENERATORS[name]
            with self.subTest(deck=name):
                text = (PARASITICS_DIR / script).read_text()
                for helper in ("G.compose_se_deck(", "G.se_deck_main("):
                    self.assertIn(
                        helper,
                        text,
                        f"{script} does not call gen_extracted_core_tb."
                        f"{helper[2:-1]}()",
                    )
                for fork in self.FORK_TELLS + self.DECK_FORK_TELLS:
                    self.assertNotIn(
                        fork,
                        text,
                        f"{script} assembles the library, the chain, the deck "
                        f"or the CLI itself ({fork!r}); call "
                        "gen_extracted_core_tb.compose_se_deck(top, manifest, "
                        "..., tag=TAG) and gen_extracted_core_tb.se_deck_main()",
                    )

    def test_each_se_deck_carries_the_helpers_se_text_once(self):
        """What the three decks are made of: `library_and_core(tag="se")`,
        inserted verbatim, single terminating newline included, so its
        library and chain occur once, under the `se` names the manifests
        read."""
        text, _pins = self._core().library_and_core("ADC_TOP", tag="se")
        for name in self.SE_DECKS:
            with self.subTest(deck=name):
                deck = (REPO / GENERATORS[name][1]).read_text()
                self.assertEqual(
                    deck.count(text),
                    1,
                    f"{GENERATORS[name][1]} does not carry the helper's `se` "
                    "text exactly once",
                )


class SharedConversionChainTests(unittest.TestCase):
    """`gen_extracted_core_tb.conversion_chain_lines()` is the single emitter
    of the comparator + SAR-controller library and the wired conversion chain
    for the three `ex`-tagged scripts (issue #1134) -- the line-list
    counterpart of `library_and_core()` (#1091), for the decks that helper
    cannot serve: `verify_extracted_core_conversion.py`,
    `measure_extracted_gain_err.py` and `probe_gain_err_settling.py`.

    Each of the three assembled the four pieces itself, and the two gain-error
    decks also assembled issue #98's `--core schematic` control arm, so the
    copies drifted: the settling probe bound the MiM wrapper into extracted
    decks that never reference it, and both arms fell through a silent
    `else:` to the extracted core on an unrecognised `core`. The helper owns
    both arms now; these tests keep the three scripts on it and pin what each
    arm is made of.

    The deck each script wraps around the chain is
    `compose_transient_deck()`'s (#1196, `SharedTransientDeckTests`), so the
    first test below keeps the three scripts on that skeleton too: a script
    that emits the preamble, the staircase source or the `.control` block
    itself has re-forked the deck, not just the chain."""

    EX_SCRIPTS = (
        "verify_extracted_core_conversion.py",
        "measure_extracted_gain_err.py",
        "probe_gain_err_settling.py",
    )

    #: The four pieces `library_and_core()` already owns, plus the schematic
    #: arm's two, which only this helper emits.
    FORK_TELLS = SharedLibraryAndCoreTests.FORK_TELLS + (
        "gtop.library()",
        "gtop._core(",
    )

    #: The deck skeleton `compose_transient_deck()` assembles around the
    #: chain (issue #1196), each piece of which the three scripts used to
    #: emit themselves, byte-identically: the chain call, the PVT preamble,
    #: the supply/clock/network preamble, the staircase source and every
    #: line of the `.control` header.
    DECK_FORK_TELLS = (
        "G.conversion_chain_lines(",
        "G.pvt_preamble(",
        "G.pvt_includes(",
        "gtop._preamble(",
        "G.stair_pwl(",
        ".control",
        "set noaskquit",
        "set numdgt=",
        "set num_threads=",
        "tran 1n",
    )

    @staticmethod
    def _core():
        sys.path.insert(0, str(PARASITICS_DIR))
        import gen_extracted_core_tb  # noqa: PLC0415  (path-dependent import)

        return gen_extracted_core_tb

    @staticmethod
    def _harness():
        sys.path.insert(0, str(REPO / "sim"))
        from harness import corners, pdk  # noqa: PLC0415  (path-dependent import)

        return corners, pdk

    @staticmethod
    def _scripts():
        sys.path.insert(0, str(PARASITICS_DIR))
        import measure_extracted_gain_err  # noqa: PLC0415  (path-dependent)
        import probe_gain_err_settling  # noqa: PLC0415  (path-dependent)
        import verify_extracted_core_conversion  # noqa: PLC0415  (path-dependent)

        return verify_extracted_core_conversion, measure_extracted_gain_err, probe_gain_err_settling

    @staticmethod
    def _spice(lines) -> list[str]:
        return [ln for ln in lines if ln.strip() and not ln.startswith("*")]

    @staticmethod
    def _flat(chain) -> list[str]:
        """`chain` one line per element. The three libraries are each one
        multi-line string, the way every caller appends them."""
        return [ln for item in chain for ln in item.split("\n")]

    @staticmethod
    def _pdk():
        """A path-only `Pdk`: the MiM binder reads the variant and nothing
        on disk, so no PDK install is needed to compose either arm."""
        _corners, pdk = SharedConversionChainTests._harness()
        return pdk.Pdk(
            path=Path("/nonexistent/gf180mcuD"), variant="gf180mcuD", source="test"
        )

    def test_ex_scripts_assemble_the_chain_through_the_shared_helper(self):
        """A script that fetches the pins, a library piece or the schematic
        core itself has re-forked the assembly, on either arm, whatever order
        and separators it gives them -- and so has one that emits any piece
        of the deck around the chain itself instead of calling
        `compose_transient_deck()`, which makes that call on its behalf
        (issue #1196). `--check` cannot see either while the copy still
        agrees."""
        for script in self.EX_SCRIPTS:
            with self.subTest(script=script):
                text = (PARASITICS_DIR / script).read_text()
                self.assertIn(
                    "G.compose_transient_deck(",
                    text,
                    f"{script} does not call "
                    "gen_extracted_core_tb.compose_transient_deck()",
                )
                for fork in self.FORK_TELLS + self.DECK_FORK_TELLS:
                    self.assertNotIn(
                        fork,
                        text,
                        f"{script} assembles the library, the chain, the "
                        f"schematic core or the deck around them itself "
                        f"({fork!r}); call "
                        "gen_extracted_core_tb.compose_transient_deck()",
                    )

    def test_extracted_chain_is_the_se_decks_chain_plus_the_optional_shadow(self):
        """Both tops, with and without the shadow reference: the extracted arm
        is exactly what `library_and_core()` hands the three `se` decks --
        the four pieces, in its order -- and appends the reference only when
        asked, so the `ex` and `se` chains cannot drift apart."""
        core = self._core()
        for top in ("ADC_TOP", "ADC_BLOCK"):
            text, _pins = core.library_and_core(top, tag="ex")
            chain_lines = self._spice(text.splitlines())
            for shadow in (False, True):
                with self.subTest(top=top, shadow=shadow):
                    want = chain_lines + (
                        self._spice(core.shadow_dac_and_error("ex")) if shadow else []
                    )
                    chain = core.conversion_chain_lines(top, tag="ex", shadow=shadow)
                    self.assertEqual(self._spice(self._flat(chain)), want)

    def test_schematic_chain_follows_the_shared_emitters_in_order(self):
        """Replace each emitter the schematic arm draws on and the chain must
        carry the replacement in its position: the harness's MiM binder sits
        between the two libraries, immediately ahead of the schematic one
        whose `adc_cdac_cell` instantiates `mim_cap_2f0` -- ngspice needs the
        definition before the instance -- and the binder must receive the
        caller's `Pdk`, since the alias it binds is a variant property."""
        core = self._core()
        gtop = core.gtop
        pdk = self._pdk()
        seen: list = []

        def binder(given):
            seen.append(given)
            return ["sentinel mim"]

        replacements = {
            (gtop, "comparator_block"): lambda: "sentinel comparator",
            (gtop.sar, "library"): lambda: "sentinel controller",
            (core.RUN, "mim_wrapper_subckts"): binder,
            (gtop, "library"): lambda: "sentinel library",
            (gtop, "_core"): lambda tag, mode: ["sentinel core"],
        }
        with contextlib.ExitStack() as stack:
            for (owner, name), replacement in replacements.items():
                stack.enter_context(patch.object(owner, name, replacement))
            chain = core.conversion_chain_lines(
                "ADC_TOP", tag="ex", core="schematic", pdk=pdk
            )
        self.assertEqual(
            chain,
            [
                "sentinel comparator",
                "sentinel controller",
                "",
                "sentinel mim",
                "sentinel library",
                "sentinel core",
            ],
        )
        self.assertEqual(len(seen), 1)
        self.assertIs(seen[0], pdk)

    def test_schematic_chain_already_carries_the_shadow_reference(self):
        """`shadow=True` adds nothing on the schematic arm: `_core()` emits
        the ideal-shadow sources itself (the comparison contract
        `SharedShadowReferenceTests` pins), so appending the block again
        would double-define `b{tag}dac*` / `b{tag}di` / `b{tag}e`."""
        core = self._core()
        pdk = self._pdk()

        def schematic(**kwargs):
            chain = core.conversion_chain_lines(
                "ADC_TOP", tag="ex", core="schematic", pdk=pdk, **kwargs
            )
            return self._spice(self._flat(chain))

        plain = schematic()
        self.assertEqual(schematic(shadow=True), plain)
        sources = ("bexdacp", "bexdacn", "bexdi", "bexe", "bexea")
        self.assertEqual(
            [sum(line.split()[0] == name for line in plain) for name in sources],
            [1] * len(sources),
            "expected _core()'s five shadow sources, each exactly once",
        )

    def test_unknown_core_raises_instead_of_wiring_the_extracted_core(self):
        """Both gain-error decks used to branch `if core == "schematic"` and
        fall through an `else:` to the extracted core, so a typo in `core`
        silently measured the wrong analog core."""
        core = self._core()
        for bad in ("schematics", "Schematic", "", "layout"):
            with self.subTest(core=bad), self.assertRaises(ValueError):
                core.conversion_chain_lines("ADC_TOP", core=bad, pdk=self._pdk())

    def test_schematic_chain_without_a_pdk_raises(self):
        core = self._core()
        with self.assertRaises(ValueError):
            core.conversion_chain_lines("ADC_TOP", core="schematic")

    def test_each_ex_deck_carries_the_helpers_chain_once(self):
        """What the three decks are made of: `conversion_chain_lines()`'s
        output, verbatim and in order, for every arm each script composes --
        the smoke deck on both tops, the gain-error deck and the settling
        probe on both cores."""
        core = self._core()
        corners, _ = self._harness()
        pdk = self._pdk()
        corner = corners.CORNERS["tt"]
        smoke, gain, settling = self._scripts()

        def chain(top="ADC_TOP", **kwargs):
            return core.conversion_chain_lines(top, tag=core.TAG, **kwargs)

        def settling_deck(arm):
            return settling.compose_deck(
                "ADC_TOP", pdk, corner, 27.0, 2.97, 8, 1, arm
            )[0]

        decks = {
            ("smoke", "ADC_TOP", "extracted"): (
                smoke.compose_deck("ADC_TOP", pdk, corner, 27.0, 3.3)[0],
                chain(),
            ),
            ("smoke", "ADC_BLOCK", "extracted"): (
                smoke.compose_deck("ADC_BLOCK", pdk, corner, 27.0, 3.3)[0],
                chain("ADC_BLOCK"),
            ),
            ("gain", "ADC_TOP", "extracted"): (
                gain.compose_deck("ADC_TOP", pdk, corner, 27.0, 3.3)[0],
                chain(shadow=True),
            ),
            ("gain", "ADC_TOP", "schematic"): (
                gain.compose_deck(
                    "ADC_TOP", pdk, corner, 27.0, 3.3, core="schematic"
                )[0],
                chain(core="schematic", pdk=pdk, shadow=True),
            ),
            ("settling", "ADC_TOP", "extracted"): (
                settling_deck("extracted"),
                chain(shadow=True),
            ),
            ("settling", "ADC_TOP", "schematic"): (
                settling_deck("schematic"),
                chain(core="schematic", pdk=pdk, shadow=True),
            ),
        }
        for (script, top, arm), (deck, expected) in decks.items():
            with self.subTest(script=script, top=top, core=arm):
                self.assertEqual(
                    deck.count("\n".join(expected)),
                    1,
                    f"{script} ({top}, {arm}) does not carry the helper's "
                    "chain exactly once",
                )

    def test_settling_probe_binds_the_mim_alias_only_where_it_is_used(self):
        """The drift the consolidation removes: the settling probe split its
        preamble to bind the MiM aliases on every run, so `--core extracted`
        decks carried the `.subckt mim_cap_*` wrappers that nothing
        instantiates (the extracted `.SUBCKT` calls the native PDK subckt).
        Its preamble is the shared unsplit one now, and the binder runs on
        the schematic arm alone."""
        core = self._core()
        corners, _ = self._harness()
        pdk = self._pdk()
        corner = corners.CORNERS["tt"]
        _smoke, _gain, settling = self._scripts()

        def wrappers(lines):
            return [ln for ln in lines if ln.startswith(".subckt mim_cap_")]

        bound = len(wrappers(core.RUN.mim_wrapper_subckts(pdk)))
        self.assertGreater(bound, 0)
        for arm, expected in (("extracted", 0), ("schematic", bound)):
            with self.subTest(core=arm):
                lines = settling.compose_deck(
                    "ADC_TOP", pdk, corner, 27.0, 2.97, 8, 1, arm
                )[0].splitlines()
                preamble = core.pvt_preamble(pdk, corner, 27.0, 2.97)
                start = lines.index(preamble[0])
                self.assertEqual(lines[start : start + len(preamble)], preamble)
                self.assertEqual(len(wrappers(lines)), expected)


class SharedTransientDeckTests(unittest.TestCase):
    """`gen_extracted_core_tb.compose_transient_deck()` is the single emitter
    of the transient staircase deck skeleton the three `ex`-tagged scripts
    wrap around `conversion_chain_lines()` (issue #1196) -- the transient
    counterpart of `compose_dc_op_deck()` (#183): the header and provenance
    line, the PVT preamble, the supply/clock/network preamble, the
    single-ended staircase on `v{tag}vinp` against a `vcm`-tied `v{tag}vinn`,
    the chain, and the `.control` block (`numdgt`, `noaskquit`, an optional
    `num_threads`, `tran`, the caller's `meas` lines).

    Each of the three scripts assembled all of that itself, byte-identically
    apart from what is now a parameter, so a change to the deck plumbing
    needed three matching edits nothing tied together -- the hand-kept
    agreement behind `pvt_preamble()` (#162) and `conversion_chain_lines()`
    (#1134). These tests pin the skeleton and its `.control` knobs, the
    delegation to the chain, the refusals that come back through it, and --
    byte for byte -- the head and tail of the seven decks the scripts
    compose, as literals taken from the decks before the helper existed.

    Stdlib-only like the rest of this file: with the chain replaced by a
    sentinel nothing is read from disk, and the real decks are composed
    against the committed extraction with a path-only `Pdk`; nothing is
    simulated."""

    @staticmethod
    def _core():
        sys.path.insert(0, str(PARASITICS_DIR))
        import gen_extracted_core_tb  # noqa: PLC0415  (path-dependent import)

        return gen_extracted_core_tb

    @staticmethod
    def _harness():
        sys.path.insert(0, str(REPO / "sim"))
        from harness import corners, pdk  # noqa: PLC0415  (path-dependent import)

        return corners, pdk

    @staticmethod
    def _pdk():
        corners, pdk = SharedTransientDeckTests._harness()
        return pdk.Pdk(
            path=Path("/nonexistent/gf180mcuD"), variant="gf180mcuD", source="test"
        )

    @staticmethod
    def _sentinel(name):
        def emit(*_args, **_kwargs):
            return [f"sentinel {name}"]

        return emit

    def _skeleton(self, gen, pdk, corner, **overrides) -> str:
        """`compose_transient_deck()` with every shared emitter replaced by a
        one-line sentinel, so the text is the skeleton alone. `gen` is the
        `gen_extracted_core_tb` module; `overrides` are the composer's own
        keyword arguments, `core=` included."""
        kwargs = dict(
            header_lines=["* header one", "* header two"],
            stimulus_comment="* stimulus",
            levels=["{(1+0.25)*lsb}", "{(1023+0.25)*lsb}"],
            starts_ns=[2000.0, 3000.0],
            end_ns=4000.0,
            meas_lines=["meas tran e1 FIND v(ex_err) AT=1.5n"],
        )
        kwargs.update(overrides)
        with contextlib.ExitStack() as stack:
            for name in ("pvt_preamble", "stair_pwl", "conversion_chain_lines"):
                stack.enter_context(patch.object(gen, name, self._sentinel(name)))
            stack.enter_context(
                patch.object(gen.gtop, "_preamble", self._sentinel("_preamble"))
            )
            return gen.compose_transient_deck(
                "ADC_TOP", pdk, corner, 27.0, 3.3, **kwargs
            )

    def test_transient_deck_is_the_shared_skeleton_around_the_chain(self):
        """With every shared emitter a one-line sentinel, the deck is the
        skeleton in order and nothing else: header, the provenance line, the
        extra header when given, the PVT preamble, a blank, the network
        preamble, a blank, the stimulus comment, the staircase, the
        `vcm`-tied `v{tag}vinn`, a blank, the chain, a blank, `.control`
        and `.end` -- closed by a single newline."""
        core = self._core()
        corners, _ = self._harness()
        pdk = self._pdk()
        tt = corners.CORNERS["tt"]
        skeleton = [
            "* header one",
            "* header two",
            "* corner=tt temp=27.0C vdd=3.3V pdk=gf180mcuD",
            "sentinel pvt_preamble",
            "",
            "sentinel _preamble",
            "",
            "* stimulus",
            "sentinel stair_pwl",
            "vexvinn ex_vinn 0 dc {vcm}",
            "",
            "sentinel conversion_chain_lines",
            "",
            ".control",
            "set numdgt=8",
            "set noaskquit",
            "tran 1n 4.000u 0 2n",
            "meas tran e1 FIND v(ex_err) AT=1.5n",
            ".endc",
            ".end",
        ]
        self.assertEqual(self._skeleton(core, pdk, tt), "\n".join(skeleton) + "\n")
        with_header = skeleton[:3] + ["* extra header"] + skeleton[3:]
        self.assertEqual(
            self._skeleton(core, pdk, tt, extra_header_lines=["* extra header"]),
            "\n".join(with_header) + "\n",
        )

    def test_transient_deck_forwards_the_stimulus_and_the_core_arm(self):
        """What is the caller's reaches the shared emitters unchanged: the
        staircase goes to `stair_pwl()` under the caller's `tag`, and
        `core`, `pdk` and `shadow` go to `conversion_chain_lines()` -- so the
        two gain-error decks' `--core schematic` control arm and the
        ideal-shadow reference are wired by the one helper that owns them,
        not re-derived here. The corner, the PVT preamble and the `tran`
        ceiling carry the caller's corner, temperature, supply and `end_ns`
        rather than anything of the skeleton's own."""
        core = self._core()
        corners, _ = self._harness()
        pdk = self._pdk()
        tt = corners.CORNERS["tt"]
        seen: dict[str, tuple] = {}

        def recorder(name):
            def record(*args, **kwargs):
                seen[name] = (args, kwargs)
                return [f"sentinel {name}"]

            return record

        with contextlib.ExitStack() as stack:
            for name in ("pvt_preamble", "stair_pwl", "conversion_chain_lines"):
                stack.enter_context(patch.object(core, name, recorder(name)))
            stack.enter_context(
                patch.object(core.gtop, "_preamble", recorder("_preamble"))
            )
            deck = core.compose_transient_deck(
                "ADC_BLOCK", pdk, tt, 125.0, 2.97,
                header_lines=["* header"],
                stimulus_comment="* stimulus",
                levels=["a", "b"],
                starts_ns=[0.0, 3000.0],
                end_ns=11000.0,
                meas_lines=["meas"],
                tag="se", core="schematic", shadow=True,
            )
        self.assertEqual(seen["pvt_preamble"], ((pdk, tt, 125.0, 2.97), {}))
        self.assertEqual(seen["_preamble"], (("{vdd_val/1024}",), {}))
        self.assertEqual(
            seen["stair_pwl"],
            (("vsevinp", "se_vinp", ["a", "b"], [0.0, 3000.0], 11000.0), {}),
        )
        self.assertEqual(
            seen["conversion_chain_lines"],
            (("ADC_BLOCK",), {"tag": "se", "core": "schematic", "pdk": pdk,
                              "shadow": True}),
        )
        lines = deck.splitlines()
        self.assertEqual(lines, [
            "* header",
            "* corner=tt temp=125.0C vdd=2.97V pdk=gf180mcuD",
            "sentinel pvt_preamble",
            "",
            "sentinel _preamble",
            "",
            "* stimulus",
            "sentinel stair_pwl",
            "vsevinn se_vinn 0 dc {vcm}",
            "",
            "sentinel conversion_chain_lines",
            "",
            ".control",
            "set numdgt=8",
            "set noaskquit",
            "tran 1n 11.000u 0 2n",
            "meas",
            ".endc",
            ".end",
        ])

    def test_control_block_carries_the_callers_knobs(self):
        """`.control` is `numdgt`, `noaskquit`, an optional `num_threads`,
        `tran` and the caller's `meas` lines, in that order. `numdgt` is
        whatever the caller asked for -- 8 by default, the settling probe's
        10 on request -- and `set num_threads=` appears only for a non-zero
        count, so the probe's `--ngspice-threads 0` deck carries no such
        line, exactly as it did before the helper existed."""
        core = self._core()
        corners, _ = self._harness()
        pdk = self._pdk()
        tt = corners.CORNERS["tt"]
        tran = "tran 1n 4.000u 0 2n"
        meas = "meas tran e1 FIND v(ex_err) AT=1.5n"

        def control(**overrides):
            lines = self._skeleton(core, pdk, tt, **overrides).splitlines()
            return lines[lines.index(".control") + 1 : lines.index(".endc")]

        plain = ["set numdgt=8", "set noaskquit", tran, meas]
        self.assertEqual(control(), plain)
        self.assertEqual(control(num_threads=0), plain)
        self.assertEqual(
            control(numdgt=10), ["set numdgt=10", "set noaskquit", tran, meas]
        )
        for threads in (1, 4):
            with self.subTest(num_threads=threads):
                self.assertEqual(
                    control(num_threads=threads),
                    ["set numdgt=8", "set noaskquit",
                     f"set num_threads={threads}", tran, meas],
                )

    def test_transient_deck_propagates_the_chain_refusals(self):
        """Nothing is caught on the way through: an unrecognised `core`
        still raises `ValueError` out of the chain, so a typo in `core`
        cannot wire either analog core silently -- the drift #1134 closed in
        the two gain-error decks, which the skeleton must not reopen by
        absorbing the error. The real emitters are in place here, since the
        refusal is the chain's to make. (`core="schematic"` without a `Pdk`
        cannot get this far: the provenance line reads `pdk.variant` first,
        and every caller's `Pdk` comes from `find_pdk()`; the chain's own
        refusal is pinned by `SharedConversionChainTests`.)"""
        core = self._core()
        corners, _ = self._harness()
        pdk = self._pdk()
        tt = corners.CORNERS["tt"]
        for bad in ("schematics", "Schematic", "", "layout"):
            with self.subTest(core=bad), self.assertRaises(ValueError):
                core.compose_transient_deck(
                    "ADC_TOP", pdk, tt, 27.0, 3.3,
                    header_lines=["* header"], stimulus_comment="* stimulus",
                    levels=["a"], starts_ns=[0.0], end_ns=4000.0,
                    meas_lines=["meas"], core=bad,
                )

    def test_each_ex_decks_head_and_tail_are_unchanged(self):
        """Byte-level, pinned from the decks as the three scripts emitted
        them BEFORE `compose_transient_deck()` existed: each deck opens with
        exactly its header, the provenance line and the shared PVT preamble;
        its staircase source is named on the line after its stimulus comment;
        the chain sits between the `vcm`-tied `v{tag}vinn` source and
        `.control`, one blank line on each side; and it closes with exactly
        this `.control` block -- the `numdgt` each script asks for,
        `set num_threads=` only on the settling probe and only when asked,
        its own `meas` lines -- then `.endc`, `.end`."""
        core = self._core()
        corners, _ = self._harness()
        pdk = self._pdk()
        tt = corners.CORNERS["tt"]
        smoke, gain, settling = SharedConversionChainTests._scripts()
        tag = core.TAG
        vinn = f"v{tag}vinn {tag}_vinn 0 dc {{vcm}}"
        stair = f"v{tag}vinp {tag}_vinp 0 pwl("
        provenance = "* corner=tt temp=27.0C vdd={}V pdk=gf180mcuD"

        smoke_stimulus = (
            "* ---- input: three known transitions, one conversion each ----------"
        )
        smoke_tail = [
            "", ".control", "set numdgt=8", "set noaskquit", "tran 1n 4.000u 0 2n",
            "meas tran cd2 FIND v(ex_code) AT=1950.000n",
            "meas tran cd512 FIND v(ex_code) AT=2950.000n",
            "meas tran cd1022 FIND v(ex_code) AT=3950.000n",
            ".endc", ".end",
        ]
        gain_stimulus = (
            "* ---- input: the two endpoint transitions gain_err_lsb "
            "extrapolates from ------"
        )
        gain_tail = [
            "", ".control", "set numdgt=8", "set noaskquit", "tran 1n 4.000u 0 2n",
            "meas tran e1 FIND v(ex_err) AT=2843.700n",
            "meas tran e1023 FIND v(ex_err) AT=3843.700n",
            ".endc", ".end",
        ]
        held = [
            "meas tran ehi0 FIND v(ex_err) AT=3843.700n",
            "meas tran ehi1 FIND v(ex_err) AT=4843.700n",
            "meas tran ehi2 FIND v(ex_err) AT=5843.700n",
            "meas tran ehi3 FIND v(ex_err) AT=6843.700n",
            "meas tran ehi4 FIND v(ex_err) AT=7843.700n",
            "meas tran ehi5 FIND v(ex_err) AT=8843.700n",
            "meas tran ehi6 FIND v(ex_err) AT=9843.700n",
            "meas tran ehi7 FIND v(ex_err) AT=10843.700n",
        ]
        settle_extra = [
            "* transition 1023 held for 8 conversion(s) after a 1022 LSB step",
        ]
        settle_stimulus = "* ---- input: transition 1, then a full-scale step to 1023 ----"
        settle_meas = ["tran 1n 11.000u 0 2n",
                       "meas tran elo FIND v(ex_err) AT=2843.700n", *held,
                       ".endc", ".end"]

        def settling_deck(arm, threads):
            return settling.compose_deck(
                "ADC_TOP", pdk, tt, 27.0, 2.97, 8, threads, arm
            )[0]

        def chain(top="ADC_TOP", **kwargs):
            lines = core.conversion_chain_lines(top, tag=tag, **kwargs)
            return "\n".join(SharedConversionChainTests._flat(lines))

        # (label, deck, vdd, header, extra header, stimulus, chain kwargs, tail)
        decks = (
            ("smoke ADC_TOP", smoke.compose_deck("ADC_TOP", pdk, tt, 27.0, 3.3)[0],
             3.3, ["* extracted-core functional smoke test -- issue #89 Scope item 0"],
             [], smoke_stimulus, {}, smoke_tail),
            ("smoke ADC_BLOCK", smoke.compose_deck("ADC_BLOCK", pdk, tt, 27.0, 3.3)[0],
             3.3, ["* extracted-core functional smoke test -- issue #89 Scope item 0"],
             [], smoke_stimulus, {"top": "ADC_BLOCK"}, smoke_tail),
            ("gain extracted", gain.compose_deck("ADC_TOP", pdk, tt, 27.0, 3.3)[0],
             3.3, ["* extracted-core gain-error measurement -- issue #89 Scope items 3/8"],
             [], gain_stimulus, {"shadow": True}, gain_tail),
            ("gain schematic",
             gain.compose_deck("ADC_TOP", pdk, tt, 27.0, 3.3, core="schematic")[0],
             3.3, ["* schematic-core gain-error measurement -- issue #89 Scope "
                   "items 3/8 / #98 decisive control"],
             [], gain_stimulus, {"core": "schematic", "pdk": pdk, "shadow": True},
             gain_tail),
            ("settling extracted, 0 threads", settling_deck("extracted", 0),
             2.97, ["* extracted-core gain-error SETTLING probe -- issue #89, "
                    "diagnostic only"],
             settle_extra, settle_stimulus, {"shadow": True},
             ["", ".control", "set numdgt=10", "set noaskquit", *settle_meas]),
            ("settling extracted, 1 thread", settling_deck("extracted", 1),
             2.97, ["* extracted-core gain-error SETTLING probe -- issue #89, "
                    "diagnostic only"],
             settle_extra, settle_stimulus, {"shadow": True},
             ["", ".control", "set numdgt=10", "set noaskquit",
              "set num_threads=1", *settle_meas]),
            ("settling schematic, 1 thread", settling_deck("schematic", 1),
             2.97, ["* schematic-core gain-error SETTLING probe -- issue #89, "
                    "diagnostic only"],
             settle_extra, settle_stimulus,
             {"core": "schematic", "pdk": pdk, "shadow": True},
             ["", ".control", "set numdgt=10", "set noaskquit",
              "set num_threads=1", *settle_meas]),
        )
        for label, deck, vdd, header, extra, stimulus, kwargs, tail in decks:
            with self.subTest(deck=label):
                head = [
                    *header, provenance.format(vdd), *extra,
                    *core.pvt_preamble(pdk, tt, 27.0, vdd),
                ]
                self.assertTrue(
                    deck.startswith("\n".join(head) + "\n"),
                    f"{label}: header or PVT preamble changed",
                )
                self.assertIn(f"{stimulus}\n{stair}", deck,
                              f"{label}: staircase source does not follow the "
                              "stimulus comment")
                self.assertIn(
                    f"{vinn}\n\n{chain(**kwargs)}\n\n.control\n",
                    deck,
                    f"{label}: the chain is not between the vcm-tied vinn "
                    "source and .control, one blank line on each side",
                )
                self.assertTrue(deck.endswith("\n".join(tail) + "\n"),
                                f"{label}: .control tail changed")


class SharedSeDeckTests(unittest.TestCase):
    """`gen_extracted_core_tb.compose_se_deck()` is the single emitter of the
    #13 deck skeleton the three `se`-tagged generators wrap around
    `library_and_core()` (issue #1202) -- the `se`-tagged counterpart of
    `compose_transient_deck()` (#1196): the header, the manifest-derived
    `.save` block, the supply/clock/network preamble, the caller's stimulus
    against a `vcm`-tied `v{tag}vinn`, the library banner and the chain, the
    strobe-gated ideal-shadow reference when the deck's manifest reads it,
    and the caller's trailing lines. No `.control` block: a `se` deck runs
    under its experiment's own `tb.json` manifest, which owns that.

    `se_deck_main()` is the single copy of the CLI all three carried
    character-for-character, and owns the `emit_generated()` call (#780)
    at its end the way `compose_se_deck()` owns the `library_and_core()`
    call (#1091). These tests pin the skeleton and its delegation, the
    flag-to-emit wiring, and -- byte for byte -- the three committed decks
    the generators compose, so the consolidation cannot change a deck that
    PVT records were measured against.

    Stdlib-only like the rest of this file: with the shared emitters
    replaced by sentinels nothing is read from disk, and the real decks are
    composed against the committed extraction; nothing is simulated."""

    #: (deck, generator module, public deck builder) -- `SE_DECKS` order.
    BUILDERS = (
        ("inl_dnl", "gen_extracted_inl_dnl_tb", "inl_netlist_extracted"),
        ("enob_fft", "gen_extracted_enob_fft_tb", "fft_netlist_extracted"),
        ("power", "gen_extracted_power_tb", "power_netlist_extracted"),
    )

    #: The skeleton as `compose_se_deck()` emits it around the shared
    #: pieces, with the shadow reference and one trailing line.
    BANNER = "* ---- library: comparator + SAR controller + extracted core -------"
    SHADOW = "sentinel shadow_dac_and_error"
    TRAILING = "* trailing"
    SKELETON = [
        "* header one",
        "* header two",
        "",
        "sentinel saved_vectors_lines",
        "",
        "sentinel _preamble",
        "",
        "* stimulus",
        "vsevinp se_vinp 0 pwl(0 0)",
        "vsevinn se_vinn 0 dc {vcm}",
        "",
        BANNER,
        "sentinel library_and_core",
        SHADOW,
        TRAILING,
    ]

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    @staticmethod
    def _core():
        sys.path.insert(0, str(PARASITICS_DIR))
        import gen_extracted_core_tb  # noqa: PLC0415  (path-dependent import)

        return gen_extracted_core_tb

    @staticmethod
    def _generators():
        """`[(deck, module, builder)]` for the three `se` generators, in
        `BUILDERS` order; `builder` is the generator's public deck function,
        `probe_power_cmp_anomaly.py`'s entry point among them."""
        sys.path.insert(0, str(PARASITICS_DIR))
        import gen_extracted_enob_fft_tb  # noqa: PLC0415  (path-dependent)
        import gen_extracted_inl_dnl_tb  # noqa: PLC0415  (path-dependent)
        import gen_extracted_power_tb  # noqa: PLC0415  (path-dependent)

        modules = {
            "gen_extracted_inl_dnl_tb": gen_extracted_inl_dnl_tb,
            "gen_extracted_enob_fft_tb": gen_extracted_enob_fft_tb,
            "gen_extracted_power_tb": gen_extracted_power_tb,
        }
        return [
            (deck, modules[name], getattr(modules[name], builder))
            for deck, name, builder in SharedSeDeckTests.BUILDERS
        ]

    @staticmethod
    def _sentinel(name):
        def emit(*_args, **_kwargs):
            return [f"sentinel {name}"]

        return emit

    def _skeleton(self, gen, **overrides) -> str:
        """`compose_se_deck()` with every shared emitter replaced by a
        one-line sentinel, so the text is the skeleton alone. `gen` is the
        `gen_extracted_core_tb` module; `overrides` are the composer's own
        keyword arguments, `shadow_gated=` and `trailing_lines=` included.
        The manifest is a placeholder: `saved_vectors_lines()` is one of the
        sentinels, so nothing is derived from it."""
        kwargs = dict(
            header_lines=["* header one", "* header two"],
            stimulus_lines=["* stimulus", "vsevinp se_vinp 0 pwl(0 0)"],
        )
        kwargs.update(overrides)
        with contextlib.ExitStack() as stack:
            for name in ("saved_vectors_lines", "library_and_core",
                         "shadow_dac_and_error"):
                stack.enter_context(patch.object(gen, name, self._sentinel(name)))
            stack.enter_context(
                patch.object(gen.gtop, "_preamble", self._sentinel("_preamble"))
            )
            return gen.compose_se_deck(
                "ADC_TOP", {"meas": ["v(se_code)"]}, **kwargs
            )

    def test_se_deck_is_the_shared_skeleton_around_the_library(self):
        """With every shared emitter a one-line sentinel, the deck is the
        skeleton in order and nothing else: header, a blank, the `.save`
        block, a blank, the network preamble, a blank, the stimulus, the
        `vcm`-tied `v{tag}vinn`, a blank, the library banner, the chain,
        the shadow reference and the trailing lines -- closed by a single
        newline. The shadow reference sits between the chain and the
        trailing lines, only when asked; the trailing lines come last, only
        when given; and neither knob moves anything else."""
        core = self._core()
        skeleton = self.SKELETON

        def without(*drop):
            return [ln for ln in skeleton if ln not in drop]

        self.assertEqual(
            self._skeleton(core, shadow_gated=True, trailing_lines=[self.TRAILING]),
            "\n".join(skeleton) + "\n",
        )
        self.assertEqual(
            self._skeleton(core, trailing_lines=[self.TRAILING]),
            "\n".join(without(self.SHADOW)) + "\n",
        )
        self.assertEqual(
            self._skeleton(core, shadow_gated=True),
            "\n".join(without(self.TRAILING)) + "\n",
        )
        self.assertEqual(self._skeleton(core), "\n".join(without(self.SHADOW, self.TRAILING)) + "\n")

    def test_se_deck_forwards_the_callers_top_tag_and_manifest(self):
        """What is the caller's reaches the shared emitters unchanged: the
        manifest goes to `saved_vectors_lines()`, the network preamble is
        asked for the same `{vdd_val/1024}` LSB scale every `gen_adc_top`
        deck uses, the caller's `top` and `tag` go to `library_and_core()`,
        and the shadow reference is wired under the same `tag` with its
        strobe gate on -- the `se_aerrh` / `se_err` nodes the #13 manifests
        read -- only when `shadow_gated` is set, so the power deck's chain
        is not followed by a reference nothing in its manifest reads. `tag`
        defaults to `se`, the tag those manifests are written against."""
        core = self._core()
        seen: dict[str, tuple] = {}

        def recorder(name):
            def record(*args, **kwargs):
                seen[name] = (args, kwargs)
                return [f"sentinel {name}"]

            return record

        manifest = {"meas": ["v(se_code)"]}
        with contextlib.ExitStack() as stack:
            for name in ("saved_vectors_lines", "library_and_core",
                         "shadow_dac_and_error"):
                stack.enter_context(patch.object(core, name, recorder(name)))
            stack.enter_context(
                patch.object(core.gtop, "_preamble", recorder("_preamble"))
            )
            gated_deck = core.compose_se_deck(
                "ADC_BLOCK", manifest,
                header_lines=["* header"], stimulus_lines=["* stimulus"],
                shadow_gated=True, trailing_lines=["* trailing"],
            )
            shadow_call = seen.pop("shadow_dac_and_error")
            plain_deck = core.compose_se_deck(
                "ADC_BLOCK", manifest,
                header_lines=["* header"], stimulus_lines=["* stimulus"],
            )
        self.assertIn("sentinel shadow_dac_and_error", gated_deck)
        self.assertNotIn("sentinel shadow_dac_and_error", plain_deck)
        self.assertNotIn("shadow_dac_and_error", seen)
        self.assertEqual(shadow_call, ((), {"tag": "se", "gated": True}))
        self.assertEqual(seen["saved_vectors_lines"], ((manifest,), {}))
        self.assertEqual(seen["_preamble"], (("{vdd_val/1024}",), {}))
        self.assertEqual(seen["library_and_core"], (("ADC_BLOCK",), {"tag": "se"}))

    def test_se_deck_main_passes_each_flag_to_emit_generated(self):
        """The CLI is the three flags the generators always had, no more:
        plain, `--check`, `--stdout` and both at once reach
        `emit_generated()` with the builder's text and the generator's
        `OUT_PATH`, and with both keywords spelled out every time -- the
        exact call the three generators made (`check=args.check,
        stdout=args.stdout`), so a `--check` cannot be wired to write by a
        swapped or dropped keyword: `sim/` is append-only evidence."""
        core = self._core()
        out = self.tmp / "testbench" / "tb.spice"
        seen: list = []

        def record(text, out_path, **kwargs):
            seen.append((text, out_path, kwargs))
            return 0

        with patch.object(core, "emit_generated", record):
            for argv, check, stdout in (
                ([], False, False),
                (["--check"], True, False),
                (["--stdout"], False, True),
                (["--check", "--stdout"], True, True),
            ):
                with self.subTest(argv=argv):
                    status = core.se_deck_main(
                        lambda top: "deck\n", out, "description", argv
                    )
                    self.assertEqual(status, 0)
                    self.assertEqual(
                        seen.pop(0),
                        ("deck\n", out, {"check": check, "stdout": stdout}),
                    )

    def test_se_deck_main_forwards_the_top_and_the_description(self):
        """`--top` is `ADC_TOP` by default and is what the builder receives;
        nothing else is accepted (`choices`, so `--top ADC_BLOCK` is an
        argparse error rather than a deck wired against a top the `se`
        manifests were never written for, and the builder is never called);
        `argv=None` reads `sys.argv`, the way each generator's own
        `main(argv=None)` always has; and the `description` the generator
        passes is its `--help` text, so the shared parser prints each
        generator's own docstring above the same three flags."""
        core = self._core()
        seen: list = []

        def build(top):
            seen.append(top)
            return "deck\n"

        out = self.tmp / "tb.spice"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(core.se_deck_main(build, out, "generated description", []), 0)
        self.assertEqual(out.read_text(), "deck\n")
        self.assertEqual(seen, ["ADC_TOP"])

        with patch.object(sys, "argv", ["gen", "--stdout", "--top", "ADC_TOP"]):
            with contextlib.redirect_stdout(io.StringIO()) as stdout:
                self.assertEqual(
                    core.se_deck_main(build, out, "generated description"), 0
                )
        self.assertEqual(stdout.getvalue(), "deck\n")
        self.assertEqual(seen, ["ADC_TOP", "ADC_TOP"])

        for bad in (["--top", "ADC_BLOCK"], ["--top", "adc_top"], ["--unknown"]):
            with self.subTest(argv=bad), self.assertRaises(SystemExit) as raised:
                with contextlib.redirect_stderr(io.StringIO()):
                    core.se_deck_main(build, out, "generated description", bad)
            self.assertEqual(raised.exception.code, 2)
        self.assertEqual(seen, ["ADC_TOP", "ADC_TOP"], "a refused CLI builds no deck")

        with contextlib.redirect_stdout(io.StringIO()) as stdout, \
                self.assertRaises(SystemExit) as raised:
            core.se_deck_main(build, out, "generated description", ["--help"])
        self.assertEqual(raised.exception.code, 0)
        self.assertIn("generated description", stdout.getvalue())
        for flag in ("--check", "--top {ADC_TOP}", "--stdout"):
            self.assertIn(flag, stdout.getvalue())

    def test_each_se_deck_composes_its_committed_deck_byte_for_byte(self):
        """The consolidation's one promise: every generator's public deck
        builder returns exactly the committed deck, byte for byte, so the
        INL/DNL, ENOB and power records measured against those bytes stay
        valid for the deck the generator emits today -- and its `main()`
        says the same through the shared CLI: `--check` is clean against
        that file and `--stdout` prints it."""
        for deck, module, builder in self._generators():
            with self.subTest(deck=deck):
                out_rel = GENERATORS[deck][1]
                committed = (REPO / out_rel).read_text()
                self.assertEqual(builder("ADC_TOP"), committed)
                self.assertEqual(module.OUT_PATH, REPO / out_rel)
                with contextlib.redirect_stderr(io.StringIO()) as err:
                    status = module.main(["--check"])
                self.assertEqual(status, 0, err.getvalue())
                with contextlib.redirect_stdout(io.StringIO()) as stdout:
                    status = module.main(["--stdout"])
                self.assertEqual(status, 0)
                self.assertEqual(stdout.getvalue(), committed)


class SharedDcVerifyTests(unittest.TestCase):
    """`gen_extracted_core_tb.run_dc_op_sweep()` and `.dc_verify_main()` are
    the single copies of the PVT-sweep loop and the CLI tail that
    `verify_layout_pin_dc.py` and `verify_remediation_dc.py` each carried
    (issue #1214) -- the DC-op counterpart of `se_deck_main()` (#1202). #164,
    #180 and #183 had already moved the preamble, `run_op()` and the deck
    under both verifiers; the loop around them and the 19-line `main()`
    stayed hand-rolled in each, with no test on either.

    These tests pin what the shared pair promises -- the grid and its order,
    the per-point row (a `nan` supply current recorded as `None`), `all_ok`,
    the per-point hook the layout-pin probe needs, the no-PDK skip, flag
    forwarding, the exit code -- and that neither verifier carries its own
    copy again. Stdlib-only like the rest of this file: `run_op` is a stub
    and the PDK a stand-in, so nothing is simulated."""

    #: (verifier module, the core filename its sweep writes, whether its
    #: sweep passes an `on_point` hook) -- only the layout-pin verifier
    #: reads a point's rawfile back.
    VERIFIERS = (
        ("verify_layout_pin_dc", "adc_top.raw_core.spice", True),
        ("verify_remediation_dc", "adc_top.remediated.spice", False),
    )

    #: One result carrying every key either verifier's summary reads; the
    #: layout-pin probe has one plate the rawfile did not name (`None`).
    RESULT = {
        "top": "ADC_TOP",
        "corner_set": "cdac",
        "grid_points": 3,
        "all_converged": True,
        "source_extraction": "reports/x/adc_top.spice",
        "pin_declared_in_raw_extraction": True,
        "reaches_fourth_leg_t_gate_source": True,
        "bottom_plates_reached_by_pinp": ["$10"],
        "bottom_plates_reached_by_pinn": ["$11"],
        "probe": {
            "corner_id": "tt_27c_3.30v",
            "pinp_driven_v": 1.0,
            "pinn_driven_v": 2.3,
            "bottom_plates_p": {"$10": 1.000001, "$10__t": None},
            "bottom_plates_n": {"$11": 2.299999},
        },
        "body_tie_invariant_holds": True,
        "body_tie": {
            "pmos_bodies_rewritten_to_vdd": 0,
            "pmos_bodies_already_tied_in_layout": 5,
            "pmos_body_terminals": 5,
            "disposition": "drawn",
            "pmos_body_nets_after": ["vdd"],
        },
        "remediation": {
            "input_rails_promoted": {"vinp": "$8", "vinn": "$91"},
            "mim_caps_native_pdk_subckt": 2,
            "mim_subckt": "mimcap",
        },
    }

    #: Each verifier's stdout for `RESULT`, byte for byte -- the two pad
    #: `RESULT` differently, which is why `report_fn` owns that line.
    LAYOUT_PIN_STDOUT = (
        "top                        : ADC_TOP\n"
        "source extraction          : reports/x/adc_top.spice\n"
        "pinp/pinn declared (raw)   : True\n"
        "corner set                 : cdac\n"
        "grid points                : 3\n"
        "all converged              : True\n"
        "bottom plates via pinp     : 1\n"
        "bottom plates via pinn     : 1\n"
        "probe corner               : tt_27c_3.30v\n"
        "  pinp driven 1.0 V -> bottom plates [1.000001]\n"
        "  pinn driven 2.3 V -> bottom plates [2.299999]\n"
        "reaches T-gate source      : True\n"
        "RESULT                     : PASS\n"
    )
    REMEDIATION_STDOUT = (
        "top               : ADC_TOP\n"
        "corner set        : cdac\n"
        "grid points       : 3\n"
        "all converged     : True\n"
        "body tie -> vdd   : True (0 rewritten + 5 already tied in layout "
        "of 5 PMOS bodies, drawn -> ['vdd'])\n"
        "input rails        : {'vinp': '$8', 'vinn': '$91'}\n"
        "MiM PDK subckts    : 2 x mimcap\n"
        "RESULT            : PASS\n"
    )
    #: The layout-pin summary with no probe block to print (the first point
    #: did not converge, so nothing was probed and nothing was reached).
    LAYOUT_PIN_NO_PROBE_STDOUT = "".join(
        line for line in LAYOUT_PIN_STDOUT.splitlines(keepends=True)
        if not line.startswith(("probe corner", "  pinp driven", "  pinn driven"))
    ).replace("reaches T-gate source      : True", "reaches T-gate source      : False").replace(
        "RESULT                     : PASS", "RESULT                     : FAIL"
    )

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    @staticmethod
    def _core():
        sys.path.insert(0, str(PARASITICS_DIR))
        import gen_extracted_core_tb  # noqa: PLC0415  (path-dependent import)

        return gen_extracted_core_tb

    @staticmethod
    def _verifiers():
        sys.path.insert(0, str(PARASITICS_DIR))
        import verify_layout_pin_dc  # noqa: PLC0415  (path-dependent import)
        import verify_remediation_dc  # noqa: PLC0415  (path-dependent import)

        return (verify_layout_pin_dc, verify_remediation_dc)

    def _grid(self, core):
        """The grid both verifiers always asked for: `cdac`, every default
        temperature, every supply point."""
        return core.C.build_grid(
            core.C.resolve_corners(["cdac"]),
            core.C.DEFAULT_TEMPERATURES_C,
            core.C.supply_points(),
        )

    def test_sweep_runs_the_corner_grid_in_order_through_compose_and_run_op(self):
        """The grid is `C.resolve_corners([corner_set])` x
        `C.DEFAULT_TEMPERATURES_C` x `C.supply_points()` through
        `C.build_grid`, run in that order; `compose_fn` receives the written
        core's path, the grid point and its index; `run_op` receives the
        returned deck, that same directory and the point's `corner_id`."""
        core = self._core()
        grid = self._grid(core)
        self.assertEqual(len(grid), 63)
        composed, ran = [], []

        def compose(core_path, pt, index):
            composed.append((core_path, pt, index))
            return f"deck {index} {pt.corner_id}"

        def run_op(deck, work, name):
            ran.append((deck, work, name, (work / "adc_top.x.spice").read_text()))
            return True, 1e-3, ""

        with patch.object(core.C, "resolve_corners", wraps=core.C.resolve_corners) as corners, \
                patch.object(core.C, "build_grid", wraps=core.C.build_grid) as build, \
                patch.object(core, "run_op", run_op):
            points, all_ok = core.run_dc_op_sweep(
                "core text", "adc_top.x.spice", "cdac", compose
            )
        corners.assert_called_once_with(["cdac"])
        build.assert_called_once()
        self.assertEqual(
            build.call_args.args,
            (core.C.resolve_corners(["cdac"]), core.C.DEFAULT_TEMPERATURES_C,
             core.C.supply_points()),
        )

        work = ran[0][1]
        self.assertEqual(
            composed, [(work / "adc_top.x.spice", pt, i) for i, pt in enumerate(grid)]
        )
        self.assertEqual(
            ran,
            [(f"deck {i} {pt.corner_id}", work, pt.corner_id, "core text")
             for i, pt in enumerate(grid)],
        )
        self.assertEqual(
            points,
            [{"corner_id": pt.corner_id, "converged": True, "isupply_a": 1e-3}
             for pt in grid],
        )
        self.assertTrue(all_ok)
        self.assertFalse(work.exists(), "the temp directory goes with the sweep")

    def test_sweep_records_a_nan_supply_current_as_none_and_fails_the_sweep(self):
        """A point `run_op` could not measure (`nan`) is a row with
        `isupply_a: None`, whatever `converged` says, and any non-converged
        point fails `all_ok`. One failure does not stop the sweep: the record
        lists every point, so every point still runs."""
        core = self._core()
        grid = self._grid(core)
        nan = float("nan")
        outcomes = {0: (False, nan, ""), 4: (True, 2.5e-3, ""), 7: (True, nan, "")}
        names = []

        def run_op(_deck, _work, name):
            names.append(name)
            return outcomes.get(len(names) - 1, (True, 1e-3, ""))

        with patch.object(core, "run_op", run_op):
            points, all_ok = core.run_dc_op_sweep(
                "c", "x.spice", "cdac", lambda _core_path, _pt, _index: "deck"
            )
        self.assertEqual(names, [pt.corner_id for pt in grid])
        self.assertEqual(points[0], {"corner_id": grid[0].corner_id,
                                     "converged": False, "isupply_a": None})
        self.assertEqual(points[1], {"corner_id": grid[1].corner_id,
                                     "converged": True, "isupply_a": 1e-3})
        self.assertEqual(points[4], {"corner_id": grid[4].corner_id,
                                     "converged": True, "isupply_a": 2.5e-3})
        self.assertEqual(points[7], {"corner_id": grid[7].corner_id,
                                     "converged": True, "isupply_a": None})
        self.assertFalse(all_ok)

    def test_sweep_on_point_runs_after_each_point_inside_the_live_workdir(self):
        """`on_point(index, pt, ok, work)` is the only window in which a
        caller can read back what its own deck wrote: it runs once per point
        with that point's result and the directory `run_op` ran in -- which
        persists across the sweep, so a file one point wrote is still there
        for the next -- and is gone once the sweep returns."""
        core = self._core()
        grid = self._grid(core)
        calls = []

        def run_op(_deck, _work, name):
            return name != grid[3].corner_id, 1e-3, ""

        def on_point(index, pt, ok, work):
            marker = work / "probe.raw"
            calls.append((index, pt.corner_id, ok,
                          marker.read_text() if marker.exists() else None))
            if index == 0:
                marker.write_text("left by point 0")

        with patch.object(core, "run_op", run_op):
            points, all_ok = core.run_dc_op_sweep(
                "c", "x.spice", "cdac", lambda _core_path, _pt, _index: "deck",
                on_point=on_point,
            )
        self.assertEqual(
            calls,
            [(i, pt.corner_id, i != 3, "left by point 0" if i else None)
             for i, pt in enumerate(grid)],
        )
        self.assertEqual([p["converged"] for p in points].count(False), 1)
        self.assertFalse(all_ok)

    def test_dc_verify_main_skips_without_a_pdk(self):
        """No PDK: the `SKIP:` line on stderr and a `0` exit, so a PDK-less
        run is clean without fabricating a result -- and neither `verify_fn`
        nor `report_fn` runs, nor is the `--json` file written."""
        core = self._core()
        verify, report = Mock(return_value=self.RESULT), Mock(return_value=True)
        out = self.tmp / "never.json"
        with patch.object(core.PDK, "pdk_available", return_value=False), \
                contextlib.redirect_stdout(io.StringIO()) as stdout, \
                contextlib.redirect_stderr(io.StringIO()) as stderr:
            status = core.dc_verify_main("d", verify, report, ["--json", str(out)])
        self.assertEqual(status, 0)
        self.assertEqual(stdout.getvalue(), "")
        self.assertEqual(
            stderr.getvalue(),
            "SKIP: no gf180mcu PDK found (see sim/harness/pdk.py). "
            "This verification needs the PDK to run ngspice.\n",
        )
        verify.assert_not_called()
        report.assert_not_called()
        self.assertFalse(out.exists())

    def test_dc_verify_main_forwards_each_flag_and_writes_json_before_the_report(self):
        """`--corners` (`cdac` by default) and `--top` (`ADC_TOP` by default,
        or `ADC_BLOCK`) are what `verify_fn(corners, top=...)` receives, and
        `report_fn` gets the very `dict` it returned. `--json` writes
        `json.dumps(result, indent=2) + "\\n"` -- on disk before `report_fn`
        runs, as both `main()`s always wrote it -- and nothing is written
        without it. `argv=None` reads `sys.argv`."""
        core = self._core()
        result = dict(self.RESULT)
        out = self.tmp / "result.json"
        for argv, corners, top, wants_json in (
            ([], "cdac", "ADC_TOP", False),
            (["--corners", "full"], "full", "ADC_TOP", False),
            (["--corners", "full", "--top", "ADC_BLOCK"], "full", "ADC_BLOCK", False),
            (["--top", "ADC_BLOCK", "--json", str(out)], "cdac", "ADC_BLOCK", True),
        ):
            with self.subTest(argv=argv):
                out.unlink(missing_ok=True)
                seen = []

                def report_fn(_result, seen=seen, out=out):
                    seen.append(out.exists())
                    return True

                verify, report = Mock(return_value=result), Mock(side_effect=report_fn)
                with patch.object(core.PDK, "pdk_available", return_value=True), \
                        contextlib.redirect_stdout(io.StringIO()):
                    status = core.dc_verify_main("d", verify, report, argv)
                self.assertEqual(status, 0)
                verify.assert_called_once_with(corners, top=top)
                report.assert_called_once_with(result)
                self.assertIs(report.call_args.args[0], result)
                self.assertEqual(seen, [wants_json])
                if wants_json:
                    self.assertEqual(out.read_text(), json.dumps(result, indent=2) + "\n")
                else:
                    self.assertFalse(out.exists())

        verify, report = Mock(return_value=result), Mock(return_value=True)
        with patch.object(sys, "argv", ["verify", "--corners", "mc"]), \
                patch.object(core.PDK, "pdk_available", return_value=True), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(core.dc_verify_main("d", verify, report), 0)
        verify.assert_called_once_with("mc", top="ADC_TOP")

    def test_dc_verify_main_exit_code_is_the_reports_verdict(self):
        """`report_fn` owns the summary and returns the verdict; the shared
        main prints nothing of its own and turns that verdict into `0`/`1`."""
        core = self._core()
        for verdict in (True, False):
            with self.subTest(verdict=verdict), \
                    patch.object(core.PDK, "pdk_available", return_value=True), \
                    contextlib.redirect_stdout(io.StringIO()) as stdout, \
                    contextlib.redirect_stderr(io.StringIO()) as stderr:
                status = core.dc_verify_main(
                    "d", Mock(return_value=self.RESULT),
                    Mock(return_value=verdict), [],
                )
            self.assertEqual(status, 0 if verdict else 1)
            self.assertEqual(stdout.getvalue() + stderr.getvalue(), "")

    def test_dc_verify_main_refuses_an_unknown_top_and_prints_the_description_on_help(self):
        """`--top` is a choice, so a top the verifiers were never written for
        is a usage error that never reaches `verify_fn`; `--help` prints the
        verifier's own description above the same three flags."""
        core = self._core()
        verify = Mock(return_value=self.RESULT)
        with patch.object(core.PDK, "pdk_available", return_value=True):
            for bad in (["--top", "adc_top"], ["--top", "TOP"], ["--unknown"]):
                with self.subTest(argv=bad), self.assertRaises(SystemExit) as raised:
                    with contextlib.redirect_stderr(io.StringIO()):
                        core.dc_verify_main("d", verify, Mock(return_value=True), bad)
                self.assertEqual(raised.exception.code, 2)
            verify.assert_not_called()

            with contextlib.redirect_stdout(io.StringIO()) as stdout, \
                    self.assertRaises(SystemExit) as raised:
                core.dc_verify_main(
                    "verifier description", verify, Mock(return_value=True), ["--help"]
                )
        self.assertEqual(raised.exception.code, 0)
        self.assertIn("verifier description", stdout.getvalue())
        for flag in ("--corners CORNERS", "--top {ADC_TOP,ADC_BLOCK}", "--json JSON"):
            self.assertIn(flag, stdout.getvalue())

    def test_each_verifier_delegates_its_sweep_and_cli_and_keeps_no_copy(self):
        """The point of #1214: neither verifier carries the loop or the CLI
        again. Checked against the parsed module, not a substring scan --
        the docstrings still cite the sweep and the probe. No `argparse` /
        `json` / `tempfile` import, no grid builder, no `run_op`, no
        `TemporaryDirectory`, no `MIM_SECTION`; `verify()` calls
        `G.run_dc_op_sweep` and `main()` calls `G.dc_verify_main`."""
        def dotted(node):
            parts = []
            while isinstance(node, ast.Attribute):
                parts.append(node.attr)
                node = node.value
            return ".".join([node.id, *parts]) if isinstance(node, ast.Name) else None

        for script, _core_filename, _hooks in self.VERIFIERS:
            with self.subTest(script=script):
                tree = ast.parse((PARASITICS_DIR / f"{script}.py").read_text())
                imported = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import)
                            for a in n.names}
                self.assertTrue(imported.isdisjoint({"argparse", "json", "tempfile"}), imported)
                assigned = {t.id for n in ast.walk(tree) if isinstance(n, ast.Assign)
                            for t in n.targets if isinstance(t, ast.Name)}
                self.assertNotIn("MIM_SECTION", assigned)

                functions = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
                calls = {name: {dotted(c.func) for c in ast.walk(fn) if isinstance(c, ast.Call)}
                         for name, fn in functions.items()}
                self.assertIn("G.run_dc_op_sweep", calls["verify"])
                self.assertIn("G.dc_verify_main", calls["main"])
                referenced = {dotted(n) for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
                for made in calls.values():
                    referenced |= made
                self.assertTrue(referenced.isdisjoint({
                    "C.resolve_corners", "C.build_grid", "C.supply_points",
                    "C.DEFAULT_TEMPERATURES_C", "G.run_op",
                    "tempfile.TemporaryDirectory", "argparse.ArgumentParser",
                    "json.dumps",
                }), referenced)

    def test_each_verifiers_sweep_goes_through_the_shared_helper(self):
        """`verify()` hands the shared sweep its own core filename and corner
        set, composes each deck through its own public `compose_dc_deck`, and
        only the layout-pin verifier passes the per-point hook -- and makes
        the index-0 deck alone the one that carries `write probe.raw`. Run
        against the committed extraction with the shared sweep replaced by a
        recorder, so nothing is simulated."""
        class StubPdk:
            variant = "gf180mcuSTUB"
            design_include = "/stub/design.include"
            model_lib = "/stub/models.spice"

            def provenance(self):
                return {"variant": self.variant}

        core = self._core()
        point = self._grid(core)[1]
        row = {"corner_id": point.corner_id, "converged": True, "isupply_a": 1e-3}
        for V, (name, core_filename, hooks) in zip(self._verifiers(), self.VERIFIERS):
            with self.subTest(verifier=name):
                seen = []

                def sweep(_core_text, filename, corner_set, compose_fn, *,
                          on_point=None):
                    seen.append((filename, corner_set, on_point is not None,
                                 compose_fn(Path("core.spice"), point, 0)))
                    return [dict(row)], True

                with patch.object(core, "run_dc_op_sweep", sweep), \
                        patch.object(V.PDK, "find_pdk", return_value=StubPdk()):
                    result = V.verify("cdac", top="ADC_TOP")
                self.assertEqual(seen[0][:3], (core_filename, "cdac", hooks))
                self.assertEqual("write probe.raw" in seen[0][3], hooks)
                self.assertIn(f"* corner={point.corner.name} ", seen[0][3])
                self.assertEqual(result["points"], [row])
                self.assertEqual(result["grid_points"], 1)
                self.assertIs(result["all_converged"], True)

    def test_each_verifier_keeps_its_own_summary_and_exit_code_through_the_shared_cli(self):
        """Through the real shared CLI, each verifier's `main()` forwards
        `--corners`/`--top` to its own `verify()`, prints its own summary --
        `RESULT` included, which the two pad differently, which is why
        `report_fn` owns that line -- and exits on its own pass criteria: the
        layout-pin verifier needs the pin declared, every point converged and
        the probe to reach the T-gate; the remediation verifier needs every
        point converged and the body tie to hold."""
        pin, rem = self._verifiers()
        stdout_of = {pin.__name__: self.LAYOUT_PIN_STDOUT,
                     rem.__name__: self.REMEDIATION_STDOUT}
        result_line = {name: text.splitlines(keepends=True)[-1]
                       for name, text in stdout_of.items()}
        # (override, what the verifier's own summary prints, exit code)
        failing = {
            pin.__name__: (
                ({"all_converged": False}, "all converged              : False"),
                ({"pin_declared_in_raw_extraction": False}, "pinp/pinn declared (raw)   : False"),
                ({"reaches_fourth_leg_t_gate_source": False},
                 "reaches T-gate source      : False"),
            ),
            rem.__name__: (
                ({"all_converged": False}, "all converged     : False"),
                ({"body_tie_invariant_holds": False}, "body tie -> vdd   : False ("),
            ),
        }
        for V in (pin, rem):
            name = V.__name__
            with self.subTest(verifier=name):
                out = io.StringIO()
                with patch.object(V.PDK, "pdk_available", return_value=True), \
                        patch.object(V, "verify", return_value=dict(self.RESULT)) as verify, \
                        contextlib.redirect_stdout(out):
                    status = V.main([])
                verify.assert_called_once_with("cdac", top="ADC_TOP")
                self.assertEqual(status, 0, out.getvalue())
                self.assertEqual(out.getvalue(), stdout_of[name])

                # no probe block at all is its own path through the summary
                if V is pin:
                    out = io.StringIO()
                    with patch.object(V.PDK, "pdk_available", return_value=True), \
                            patch.object(V, "verify", return_value=dict(
                                self.RESULT, probe={},
                                reaches_fourth_leg_t_gate_source=False)), \
                            contextlib.redirect_stdout(out):
                        status = V.main([])
                    self.assertEqual(status, 1)
                    self.assertEqual(out.getvalue(), self.LAYOUT_PIN_NO_PROBE_STDOUT)

                for override, line in failing[name]:
                    with self.subTest(override=override):
                        out = io.StringIO()
                        with patch.object(V.PDK, "pdk_available", return_value=True), \
                                patch.object(V, "verify", return_value=dict(self.RESULT, **override)), \
                                contextlib.redirect_stdout(out):
                            status = V.main([])
                        self.assertEqual(status, 1)
                        self.assertEqual(out.getvalue().splitlines(keepends=True)[-1],
                                         result_line[name].replace("PASS", "FAIL"))
                        self.assertIn(line, out.getvalue())


if __name__ == "__main__":
    unittest.main()
