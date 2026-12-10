#!/usr/bin/env python3
"""Issue #320's readout instrument, and the structural facts its conclusion
rests on.

    python3 -m unittest discover -s sim/tests -v

Two groups, for two different failure modes of the same investigation:

* **`ReadoutRewriteTests` / `SummaryTests`** guard
  `design/sar-logic/flow/probe_code_readout.py` the same way
  `test_probe_cmp_convergence.py` guards the convergence probe: it *rewrites
  the committed testbench's control block* before handing it to ngspice, and
  `sim/sar-logic-timing-gates-ok/investigations/20260919-issue-320-...`
  cites its output as evidence. If a rename in the generator silently
  desynchronises the rewrite, the probe does not crash -- it composes a deck
  that is quietly not the readout the document describes.

* **`ConstantReferenceCodeTests`** pins issue #337's addition: the `tie`
  loop has no `tie_exp` node, so the probe supplies the reference code its
  manifest measures against (the literal 512 inside `btiedev`) into its own
  throwaway deck. Both halves are asserted against the committed text — the
  constant and the tolerance must keep tracking `btiedev` and
  `tie_code_deviation`'s own bound, and a `tie_exp` node appearing later
  must stop the substitution rather than be shadowed by it.

* **`TgateLoadTests`** pins issue #913's `--tgate-load`: investigation
  #910's E1 arm (the benign-demonstration-into-the-real-load numbers
  DR-0048 leans on) was a hand edit to a composed probe deck kept only
  under `/tmp` on one host, so a reader had to re-invent its construction.
  The flag must rebuild that construction from the committed tree — 27
  extracted `ADC_TGATE` instances on the CDAC control legs — and must add
  nothing to the deck when absent.

* **`KeepWorkspaceTests` / `TruncatedRunTests`** pin issue #973's two drift
  fixes: the workspace/classifier plumbing this script forked from the
  convergence probe (pre-#343) now comes from `probe_common.py`, so a
  relative `--keep` resolves absolute before ngspice runs inside it, and a
  truncated / OOM / fatal run exits 3 instead of printing
  `RESULT  : completed`.

* **`ExtraNodesTests`** pins issue #911's outcome: cell-internal nets
  ARE reachable through `--nodes` -- the #910 investigation's
  `xdf.x204_.net4` failed only because the flop instance is `X_204_`
  (the underscore between `x` and `204` is part of the name), and one
  bad name on a grouped `print` silently emptied every table. The tests
  guard the per-name print isolation, the named diagnostic for an
  unresolvable name, and every component of the documented example
  path against the committed functional deck, so the help text cannot
  drift back into the ambiguity that caused the misdiagnosis.

* **`MaxStepFlagTests` / `ExpectedCodeReferenceAbTests`** pin issue
  #1320: `--max-step` rewrites the transient's maximum step and nothing
  else, and the expected-code reference of the functional gate deck is
  a matched A/B whose sim half is opt-in (`SAR_LOGIC_SIM_AB=1`).

* **`ResetStructureTests`** pins the *design* facts DR-0031 rests on, read
  off the committed RTL and the committed gate netlist rather than asserted
  in prose: `start` reaches the D-cone of every `ph`/`drdy` flop and of no
  `eng`/`q`/`c` flop, so a `start` pulse of any length re-establishes the
  phase ring but leaves the engaged-weight state at its power-up value.
  That asymmetry is the entire reason the first conversion after power-up is
  not valid. If someone later adds a reset (the follow-on DR-0031 routes to
  an issue rather than doing here), these tests fail and point at the record
  that has to be revisited -- which is the intended behaviour, not a bug.

No PDK and no ngspice needed: every assertion reads committed text and
exercises pure-Python rewriting.
"""

from __future__ import annotations

import collections
import contextlib
import hashlib
import importlib.util
import io
import json
import math
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from _loadmod import load_module

REPO = Path(__file__).resolve().parents[2]
PROBE = REPO / "design" / "sar-logic" / "flow" / "probe_code_readout.py"
RTL = REPO / "design" / "sar-logic" / "rtl" / "sar_ctrl.v"
GATE_DECK = (REPO / "sim" / "sar-logic-timing-gates-ok" / "testbench"
             / "tb_sar_logic_timing_gates_ok.spice")
TIE_DECK = (REPO / "sim" / "sar-logic-timing-gates-tie" / "testbench"
            / "tb_sar_logic_timing_gates_tie.spice")
FUNC_DECK = (REPO / "sim" / "sar-logic-functional-gates" / "testbench"
             / "tb_sar_logic_functional_gates.spice")
#: The extracted leaf E1 instantiated verbatim (note #910 SS5): the
#: `20261117-165510-3a3d361` report's remediated T-gate cell.
PARA_SPICE = (REPO / "layout" / "adc-top" / "parasitics" / "reports"
              / "20261117-165510-3a3d361" / "adc_tgate.para.spice")

probe = load_module("probe_code_readout", PROBE)


class _Tb:
    """The two `Testbench` attributes `_control` reads, nothing else."""

    def __init__(self, analyses):
        self.analyses = analyses


TRAN = ["tran 5n 8.5u 0 5n", "meas tran aerr_ok MAX v(ok_aerr) FROM=0.1u"]


class ReadoutRewriteTests(unittest.TestCase):
    def test_netlist_override_drives_loop_discovery_and_deck_composition(self):
        with tempfile.TemporaryDirectory() as tmp:
            fragment = Path(tmp) / "candidate.spice"
            fragment.write_text("* ---- loop alt ----\nbaltexp alt_exp 0 V = 37\n")
            with contextlib.redirect_stdout(io.StringIO()), \
                 mock.patch.object(probe.P, "find_pdk"), \
                 mock.patch.object(probe.R, "compose_deck", return_value=".control\n") as compose, \
                 mock.patch.object(probe, "run_deck", return_value=("", True)):
                probe.main(["sar-logic-functional-gates", "--tag", "alt",
                            "--netlist", str(fragment)])
            self.assertEqual(compose.call_args.args[0].netlist, fragment.resolve())

    def test_netlist_override_rejects_a_fragment_that_sets_temperature(self):
        with tempfile.TemporaryDirectory() as tmp:
            fragment = Path(tmp) / "wrong-corner.spice"
            fragment.write_text(".temp 27\n")
            with self.assertRaisesRegex(ValueError, r"line 1: \.temp 27"):
                probe.main(["sar-logic-functional-gates", "--netlist", str(fragment)])

    def test_control_block_replaces_the_manifest_measurements(self):
        lines = probe._control(_Tb(TRAN), "ok", None, False, False)
        text = "\n".join(lines)
        self.assertIn("tran 5n 8.5u 0 5n", text)
        self.assertNotIn("meas tran", text,
                         "the readout must not re-run the manifest's scored "
                         "measurements -- only run_corners.py writes evidence")

    def test_until_rewrites_only_the_stop_time(self):
        lines = probe._control(_Tb(TRAN), "ok", "1.3u", False, False)
        tran = next(l for l in lines if l.strip().startswith("tran "))
        self.assertEqual(tran.split(), ["tran", "5n", "1.3u", "0", "5n"])

    def test_core_readout_names_the_three_nodes_the_error_is_built_from(self):
        text = "\n".join(probe._control(_Tb(TRAN), "ok", None, False, False))
        for node in ("v(ok_drdy)", "v(ok_code)", "v(ok_exp)"):
            self.assertIn(node, text)

    def test_bits_and_analog_are_opt_in(self):
        plain = "\n".join(probe._control(_Tb(TRAN), "ok", None, False, False))
        self.assertNotIn("v(ok_c9)", plain)
        self.assertNotIn("v(ok_topp)", plain)
        full = "\n".join(probe._control(_Tb(TRAN), "ok", None, True, True))
        for b in probe.BITS:
            self.assertIn(f"v(ok_{b})", full)
        for node in ("v(clk)", "v(ok_topp)", "v(ok_topn)", "v(ok_cmpo)"):
            self.assertIn(node, full)

    def test_every_printed_vector_is_also_saved(self):
        """The `save` list is what keeps an 8.5 us run inside memory; a
        printed-but-unsaved vector is an empty column, not an error."""
        for bits, analog in ((False, False), (True, False), (True, True)):
            lines = probe._control(_Tb(TRAN), "ok", None, bits, analog)
            saved = set(next(l for l in lines
                             if l.strip().startswith("save ")).split()[1:])
            printed = set()
            for line in lines:
                if line.strip().startswith("print "):
                    printed.update(line.split()[1:])
            printed.discard("n")
            self.assertLessEqual(printed, saved,
                                 f"printed but not saved (bits={bits}, "
                                 f"analog={analog}): {printed - saved}")

    def test_the_readout_nodes_all_exist_in_the_committed_deck(self):
        text = GATE_DECK.read_text()
        for node in ["ok_drdy", "ok_code", "ok_exp", "ok_topp", "ok_topn",
                     "ok_cmpo", *(f"ok_{b}" for b in probe.BITS)]:
            self.assertRegex(text, rf"\b{re.escape(node)}\b",
                             f"{node} is gone from the committed deck -- the "
                             "readout would print an empty column")

    def test_eng_nodes_the_ab_knob_forces_exist_inside_the_dut(self):
        text = GATE_DECK.read_text()
        for eng in probe.ENG:
            self.assertRegex(text, rf"\b{eng}\b",
                             f"--ic-eng-zero would force a non-existent node "
                             f"{eng}")

    def test_every_per_loop_deck_is_readable(self):
        for slug in probe.EXPERIMENTS:
            self.assertTrue((REPO / "sim" / slug / "testbench" / "tb.json")
                            .is_file(), f"sim/{slug} has no manifest")


class ConstantReferenceCodeTests(unittest.TestCase):
    """Issue #337: the `tie` loop measures against the literal 512, not
    against a `tie_exp` node, so the readout supplies one for its own
    throwaway deck. If the generator ever gives `tie` a real `tie_exp`, the
    probe must read THAT and not shadow it with a constant -- these tests
    pin both directions of that switch."""

    def test_the_ramped_loop_drives_its_own_exp_node(self):
        self.assertTrue(probe._has_exp_node(GATE_DECK.read_text(), "ok"),
                        "ok_exp is gone from the committed deck -- the "
                        "readout would silently substitute a constant")

    def test_the_tie_loop_drives_no_exp_node(self):
        self.assertFalse(
            probe._has_exp_node(TIE_DECK.read_text(), "tie"),
            "the tie deck grew a tie_exp node -- drop the constant "
            "reference and read the node instead")

    def test_the_tie_constant_is_the_code_the_manifest_measures_against(self):
        """512 is not a probe preference: it is the literal in `btiedev`."""
        text = TIE_DECK.read_text()
        m = re.search(r"^btiedev tie_dev 0 V = .*abs\(v\(tie_code\)-(\d+)\)",
                      text, re.MULTILINE)
        self.assertIsNotNone(m, "btiedev's form changed -- the readout's "
                                "constant reference code has to follow it")
        self.assertEqual(float(m.group(1)), probe.EXP_CONST_BY_TAG["tie"])

    def test_the_tie_tolerance_is_the_manifest_bound(self):
        """`--tol`'s default for `tie` is `tie_code_deviation`'s own max,
        not a rounder number: on an exact tie either adjacent code is a
        correct answer, so 1 LSB is a PASS and only >1 is wrong."""
        manifest = json.loads(
            (REPO / "sim" / "sar-logic-timing-gates-tie" / "testbench"
             / "tb.json").read_text())
        bound = manifest["checks"]["tie_code_deviation"]["max"]
        self.assertEqual(bound, probe.TOL_BY_TAG["tie"])
        self.assertEqual(probe.DEFAULT_TOL, 0.5,
                         "every other code-error check is the +-0.5 LSB "
                         "abs_err_*/err_* family")

    def test_the_injected_source_names_the_node_the_readout_prints(self):
        line = probe._exp_source("tie", 512.0)
        self.assertRegex(line, r"(?m)^btieexp tie_exp 0 V = 512$")
        self.assertTrue(
            probe._has_exp_node(line, "tie"),
            "_has_exp_node must recognise the source _exp_source emits -- "
            "otherwise the detection and the injection have drifted apart")

    def test_the_injected_source_is_a_top_level_element(self):
        """It is appended after the deck's `.ends`, so it must not be a
        control-block or subckt-scoped line."""
        line = probe._exp_source("tie", 512.0).strip().splitlines()[-1]
        self.assertFalse(line.startswith("."), line)


class TgateLoadTests(unittest.TestCase):
    """Issue #913: `--tgate-load` rebuilds note #910's E1 deck text from
    the committed tree, and touches nothing when absent. Every structural
    fact the note's benign-demonstration numbers rest on is pinned here
    against committed text, so a rename in the generator that silently
    desynchronised the flag fails a test instead of quietly loading the
    wrong nets."""

    def _instances(self, tag: str) -> list[list[str]]:
        return [l.split()
                for l in probe._tgate_load(tag, PARA_SPICE).splitlines()
                if l.startswith("Xtg_")]

    def test_one_instance_per_family_and_weight(self):
        self.assertEqual(len(self._instances("df")), 27,
                         "E1 is rel/hi/lo x 9 weights -- one transmission "
                         "gate per control leg, each consuming the leg's "
                         "own _n and _p gate legs")

    def test_every_gate_net_exists_in_the_committed_functional_deck(self):
        """`gn`/`gp` must land on THIS deck's leg nets, for both loops the
        flag may target -- a net that has drifted would silently leave the
        T-gate gate on a floating 0-V node instead of loading the leg."""
        text = FUNC_DECK.read_text()
        for tag in ("df", "se"):
            for net in probe._tgate_nets(tag):
                self.assertRegex(
                    text, rf"\b{re.escape(net)}\b",
                    f"{net} is gone from the committed deck -- "
                    f"--tgate-load would not load the leg it names")

    def test_the_pin_wiring_matches_the_extracted_subckt(self):
        """Positional pin order against the leaf's own `.SUBCKT ADC_TGATE`
        line: gn<-<leg>n, gp<-<leg>p, vdd<-vdd_gate, vin/vout<-vcm_tg,
        vsubs<-vsubs."""
        subckt = next(l for l in PARA_SPICE.read_text().splitlines()
                      if l.lower().startswith(".subckt adc_tgate"))
        pins = subckt.split()[2:]
        self.assertEqual(pins,
                         ["gn", "gp", "vdd", "vin", "vout", "vsubs"],
                         "the extracted leaf's pin order changed -- "
                         "_tgate_load's positional wiring must follow it")
        for f in self._instances("df"):
            name, model, conns = f[0], f[-1], f[1:-1]
            self.assertEqual(model, "ADC_TGATE")
            leg = name[len("Xtg_df_"):]
            self.assertEqual(
                conns, [f"df_{leg}n", f"df_{leg}p",
                        "vdd_gate", "vcm_tg", "vcm_tg", "vsubs"],
                f"{name}: pin wiring diverged from the E1 construction")

    def test_channels_body_and_supply_are_tied_as_the_note_describes(self):
        """Channels on one mid-rail node the probe never switches, `vsubs`
        grounded the way the committed extracted bench grounds it, `vdd`
        on the DUT supply -- the three terminations a reconstruction
        differing in any one of which could land the other side of the
        8.9-9.1 bound (issue #913's 'why it matters')."""
        text = probe._tgate_load("df", PARA_SPICE)
        self.assertIn("vgcm vcm_tg 0 dc {vdd_val/2}", text)
        self.assertIn("vsubsrc vsubs 0 dc 0", text)
        deck = FUNC_DECK.read_text()
        self.assertRegex(
            deck, r"(?m)^\.global vdd_gate$",
            "the T-gate vdd pin ties to the DUT supply; without the .global "
            "declaration SPICE would scope vdd_gate locally and the pfet "
            "body would float")
        self.assertRegex(
            deck, r"(?m)^vvdd_gate vdd_gate 0 dc \{vdd_val\}$",
            "the deck's own supply for the T-gate vdd pin moved -- "
            "vdd_gate is where the legs' driver is powered, not a "
            "probe preference")

    def test_the_leaf_is_included_by_resolved_absolute_path(self):
        line = next(l for l in probe._tgate_load("df", PARA_SPICE)
                    .splitlines() if l.startswith(".include "))
        self.assertEqual(
            Path(line.split('"')[1]),
            PARA_SPICE.resolve(),
            "the include must name the leaf the flag was given, resolved "
            "against the CWD the probe was invoked from")

    def test_flag_is_rejected_for_a_missing_file(self):
        with self.assertRaises(SystemExit):
            probe.main(["sar-logic-functional-gates",
                        "--tgate-load", "/nonexistent/adc_tgate.spice"])

    def test_flag_absent_leaves_the_composed_deck_byte_identical(self):
        """Without `--tgate-load` the deck handed to ngspice is exactly
        the pre-#913 composition: composed head, probe control block,
        nothing between -- asserted end-to-end against a canned
        `compose_deck` result, no PDK and no ngspice needed."""
        canned = ("* canned composed deck\n"
                  ".param vdd_val=3.3\n"
                  '.include "tb.spice"\n'
                  ".control\n  tran 1n 1u 0 1n\n.endc\n.end\n")
        written: dict[str, str] = {}

        def fake_run(argv, **kw):
            written["deck"] = Path(argv[2]).read_text()
            return mock.Mock(stdout="", stderr="", returncode=0)

        tb = probe.T.load(REPO / "sim" / "sar-logic-functional-gates")
        expected = canned[:canned.index(".control")] + "\n".join(
            probe._control(tb, "df", None, False, False))
        with mock.patch.object(probe.R, "compose_deck",
                               return_value=canned), \
             mock.patch.object(probe.R, "NGSPICE", "ngspice"), \
             mock.patch.object(probe.P, "find_pdk", return_value=object()), \
             mock.patch.object(probe.subprocess, "run", fake_run):
            rc = probe.main(["sar-logic-functional-gates", "--tag", "df"])
        # issue #973: the empty fake log carries no `n = <count>` sentinel,
        # so the shared classifier rejects it as a run that never finished
        # (exit 3) instead of falling through to "no readout table" (1)
        self.assertEqual(rc, 3)
        self.assertEqual(written["deck"], expected,
                         "the flag-absent path must add nothing to the "
                         "composed deck -- E1's A/B baseline is whatever "
                         "the committed testbench composes to, byte for "
                         "byte")

    def test_flag_combines_with_until_analog_and_nodes(self):
        """The flag appends to the composed HEAD only; `--until`,
        `--analog` and `--nodes` keep rewriting the control block
        independently of it (the note's E1 invocations use all four)."""
        canned = ("* canned composed deck\n"
                  ".param vdd_val=3.3\n"
                  '.include "tb.spice"\n'
                  ".control\n  tran 1n 64.5u 0 5n\n.endc\n.end\n")
        written: dict[str, str] = {}

        def fake_run(argv, **kw):
            written["deck"] = Path(argv[2]).read_text()
            return mock.Mock(stdout="", stderr="", returncode=0)

        with mock.patch.object(probe.R, "compose_deck",
                               return_value=canned), \
             mock.patch.object(probe.R, "NGSPICE", "ngspice"), \
             mock.patch.object(probe.P, "find_pdk", return_value=object()), \
             mock.patch.object(probe.subprocess, "run", fake_run):
            probe.main(["sar-logic-functional-gates", "--tag", "df",
                        "--until", "4.2u", "--analog", "--nodes",
                        "v(df_nside),df_drdy",
                        "--tgate-load", str(PARA_SPICE)])
        deck = written["deck"]
        self.assertIn("\nXtg_df_rel_n_256 ", deck)
        self.assertLess(deck.index("Xtg_df_rel_n_256"),
                        deck.index(".control"),
                        "the load must be wired into the netlist, not the "
                        "control block")
        tb = probe.T.load(REPO / "sim" / "sar-logic-functional-gates")
        tran = next(a for a in tb.analyses if a.split()[0] == "tran")
        fields = tran.split()
        fields[2] = "4.2u"
        self.assertIn(" ".join(fields), deck,
                      "--until must keep rewriting the stop time exactly as "
                      "it does without the flag")
        self.assertIn("v(df_nside)", deck)
        self.assertIn("v(df_drdy)", deck)


class KeepWorkspaceTests(unittest.TestCase):
    """Issue #973 drift bug 1: this probe forked the convergence probe's
    workspace handling BEFORE #343 fixed the relative `--keep` bug there, so
    `--keep keepdir` wrote `keepdir/readout_<point>.spice` but launched
    ngspice with `cwd=keepdir` holding the same RELATIVE path -- which
    ngspice then resolved a second time against the keep directory itself:
    "No such file or directory", then `no readout table in the log`, with
    the deck sitting right where it was written. The workspace must be
    resolved absolute before anything is composed in it."""

    CANNED = ("* canned composed deck\n"
              ".param vdd_val=3.3\n"
              '.include "tb.spice"\n'
              ".control\n  tran 1n 1u 0 1n\n.endc\n.end\n")

    def test_relative_keep_hands_ngspice_an_absolute_deck_path(self):
        seen: dict[str, object] = {}

        def fake_run(argv, **kw):
            seen["argv"] = list(argv)
            seen["cwd"] = kw["cwd"]
            # recorded at invocation time: the tempdir below is gone by the
            # time the assertions run
            seen["deck_existed"] = Path(argv[2]).is_file()
            return mock.Mock(stdout="", stderr="", returncode=0)

        with tempfile.TemporaryDirectory() as td:
            self.addCleanup(os.chdir, os.getcwd())
            os.chdir(td)        # a relative --keep resolves against HERE
            with mock.patch.object(probe.R, "compose_deck",
                                   return_value=self.CANNED), \
                 mock.patch.object(probe.R, "NGSPICE", "ngspice"), \
                 mock.patch.object(probe.P, "find_pdk", return_value=object()), \
                 mock.patch.object(probe.subprocess, "run", fake_run):
                probe.main(["sar-logic-timing-gates-ok",
                            "--keep", "keepdir"])
        keep = Path(td).resolve() / "keepdir"
        deck = Path(seen["argv"][2])
        self.assertTrue(deck.is_absolute(),
                        "ngspice got a RELATIVE deck path -- with cwd=work "
                        "it resolves a second time against the keep "
                        "directory itself and the run dies with 'No such "
                        "file or directory'")
        self.assertEqual(deck, keep / "readout_tt_27c_3.30v.spice")
        self.assertEqual(Path(seen["cwd"]), keep,
                         "ngspice must run inside the (resolved) keep dir")
        self.assertTrue(seen["deck_existed"],
                        "the deck ngspice was pointed at did not exist at "
                        "invocation time")


class TruncatedRunTests(unittest.TestCase):
    """Issue #973 drift bug 2: this probe's fork never received #343's run
    classifier, so its only failure tests were the `Timestep too small`
    regex and `if not rows:`. An ngspice that died some other way AFTER
    printing its `core` table -- out of memory while printing
    `--bits`/`--analog`/`--nodes`, or a non-timestep `doAnalyses:` abort
    after the first conversion's `drdy` window -- reported
    `RESULT  : completed` and exited 0. A run that produced output is not a
    run that finished (issue #341's defect class, in the instrument).

    Issue #1258 closes the consolidation #973 started: the `Timestep too
    small` branch -- the one failure test this fork DID have, kept as its own
    `_ABORT_RE` search ahead of the shared classifier -- now goes through
    `probe_common.classify_run` too, so the abort message has ONE definition
    for both probes. The exit code, the `RESULT  : ABORT ...` line and the
    readout-table check a successful classification falls into are all
    pinned here through `main()`, not just the classifier."""

    CANNED = ("* canned composed deck\n"
              ".param vdd_val=3.3\n"
              '.include "tb.spice"\n'
              ".control\n  tran 1n 1u 0 1n\n.endc\n.end\n")

    #: A log whose `core` table already carries rows -- exactly the shape
    #: that used to sail past `if not rows:` into "completed".
    CORE = "\n".join([
        "---READOUT core v(ok_drdy) v(ok_code) v(ok_exp)",
        "Index\ttime\tv(ok_drdy)\tv(ok_code)\tv(ok_exp)",
        "0\t0.000000e+00\t0.0\t0.0\t507.0",
        "1\t1.000000e-06\t3.3\t507.0\t507.0",
    ])
    OOM = ("\nError: memory required (608134128 Bytes)\n"
           "       is more than memory available (607293440 Bytes)!\n"
           "\nERROR: fatal error in ngspice, exit(1)\n")
    #: The one abort this probe family exists to measure, in ngspice's own
    #: wording (the same canned line `test_probe_cmp_convergence.py` reads).
    ABORT = ("doAnalyses: TRAN:  Timestep too small; time = 1.28656e-06, "
             'timestep = 6.25e-21: trouble with node "vvdd_gate#branch"\n')
    ABORT_LINE = ("RESULT  : ABORT at t = 1.28656e-06 s (timestep 6.25e-21), "
                  "trouble node vvdd_gate#branch")

    def _readout(self, log: str) -> tuple[int, str]:
        buf = io.StringIO()

        def fake_run(argv, **kw):
            return mock.Mock(stdout=log, stderr="", returncode=1)

        with mock.patch.object(probe.R, "compose_deck",
                               return_value=self.CANNED), \
             mock.patch.object(probe.R, "NGSPICE", "ngspice"), \
             mock.patch.object(probe.P, "find_pdk", return_value=object()), \
             mock.patch.object(probe.subprocess, "run", fake_run), \
             contextlib.redirect_stdout(buf):
            rc = probe.main(["sar-logic-timing-gates-ok"])
        return rc, buf.getvalue()

    def test_oom_after_the_core_table_is_failed_not_completed(self):
        rc, out = self._readout(self.CORE + self.OOM)
        self.assertEqual(rc, 3, "an OOM kill after the core table printed "
                                "must not read as a completed run")
        self.assertIn("RESULT  : FAILED", out)
        self.assertIn("memory required", out)
        self.assertNotIn("RESULT  : completed", out)

    def test_a_log_missing_the_timepoint_count_is_failed_not_completed(self):
        """No fatal line at all -- ngspice just never reached the control
        block's last statement, so the transient did not finish either."""
        rc, out = self._readout(self.CORE)
        self.assertEqual(rc, 3)
        self.assertIn("never reached the end of the control block", out)
        self.assertNotIn("RESULT  : completed", out)

    def test_a_non_timestep_abort_line_is_failed_not_completed(self):
        """`tran simulation(s) aborted` and a non-timestep `doAnalyses:`
        line are hard-analysis-failure markers in `sim/harness/runner.py`'s
        own net; the shared classifier rejects them here too instead of
        reading the already-printed rows as a verdict."""
        rc, out = self._readout(
            self.CORE + "\ndoAnalyses: TRAN: tran: internal timestep too "
            "small\ntran simulation(s) aborted\n")
        self.assertEqual(rc, 3)
        self.assertNotIn("RESULT  : completed", out)

    def test_a_completed_log_still_completes(self):
        """The guard must not over-reject: a log carrying the `n = <count>`
        end-of-control sentinel reports `completed` exactly as before."""
        rc, out = self._readout(self.CORE + "\nn = 2.000000e+00\n")
        self.assertEqual(rc, 0)
        self.assertIn("RESULT  : completed", out)

    def test_a_timestep_abort_exits_1_with_time_timestep_and_node(self):
        """The verdict the cold-corner investigation (#844) reads off this
        entry point: exit 1 and the abort's own three fields, even though
        the log already carries `core` rows a `completed` reading would
        have used."""
        rc, out = self._readout(self.CORE + "\n" + self.ABORT)
        self.assertEqual(rc, 1)
        self.assertIn(self.ABORT_LINE, out)
        self.assertNotIn("RESULT  : completed", out)
        self.assertNotIn("RESULT  : FAILED", out)

    def test_the_abort_wins_over_a_trailing_fatal_banner(self):
        """ngspice prints its own `fatal error` banner after some aborts.
        The fatal net is exit 3 and the abort is exit 1, so the order the
        shared classifier checks them in IS this probe's exit code: the
        abort is the more specific diagnosis and must win, with its fields
        intact."""
        rc, out = self._readout(self.CORE + "\n" + self.ABORT
                                + "ERROR: fatal error in ngspice, exit(1)\n")
        self.assertEqual(rc, 1)
        self.assertIn(self.ABORT_LINE, out)
        self.assertNotIn("RESULT  : FAILED", out)
        self.assertNotIn("RESULT  : completed", out)

    def test_a_completed_log_without_the_core_table_exits_1(self):
        """A successful classification continues into readout-table
        validation: the sentinel says the run finished, but a finished run
        that printed no `core` table is the readout's own exit-1 message,
        not the classifier's `FAILED` (3)."""
        rc, out = self._readout("\nn = 2.000000e+00\n")
        self.assertEqual(rc, 1)
        self.assertIn("no readout table in the log", out)
        self.assertNotIn("RESULT  : FAILED", out)

    def test_the_abort_verdict_comes_from_the_shared_classifier(self):
        """One abort message, one definition (the point of #1258): the
        readout binds no `_ABORT_RE` of its own and classifies with
        `probe_common.classify_run` -- a change to the abort wording in the
        shared module reaches both probes with a single edit."""
        self.assertFalse(hasattr(probe, "_ABORT_RE"),
                         "probe_code_readout must not import _ABORT_RE; "
                         "route the abort through probe_common.classify_run")
        self.assertEqual(probe.classify_run.__module__, "probe_common")


class SummaryTests(unittest.TestCase):
    """`_windows` is what separates "the conversion was wrong" from "the
    output register was caught mid-update"; getting it wrong silently
    reattributes one mechanism to the other."""

    def test_windows_finds_each_contiguous_drdy_high_run(self):
        rows = [(0.0, 0.0, 0, 0), (1.0, 3.3, 0, 0), (2.0, 3.3, 0, 0),
                (3.0, 0.0, 0, 0), (4.0, 3.3, 0, 0)]
        self.assertEqual(probe._windows(rows, 1.65), [(1, 2), (4, 4)])

    def test_a_window_open_at_the_end_of_the_run_is_still_reported(self):
        rows = [(0.0, 0.0, 0, 0), (1.0, 3.3, 0, 0)]
        self.assertEqual(probe._windows(rows, 1.65), [(1, 1)])

    def test_settle_time_is_the_last_bit_crossing_after_the_rise(self):
        # c9 crosses at t=1.2, c0 at t=1.5; nothing after.
        bits = [(1.0, 0.0, 0.0), (1.2, 3.3, 0.0), (1.5, 3.3, 3.3),
                (2.0, 3.3, 3.3)]
        self.assertAlmostEqual(
            probe._settle_time(bits, 1.0, 2.0, 1.65), 0.5)

    def test_settle_time_is_none_when_no_bit_moves(self):
        bits = [(1.0, 3.3, 0.0), (1.5, 3.3, 0.0), (2.0, 3.3, 0.0)]
        self.assertIsNone(probe._settle_time(bits, 1.0, 2.0, 1.65))

    def test_guard_sweep_starts_at_the_committed_gate(self):
        self.assertEqual(probe.GUARDS_NS[0], 0.0,
                         "the 0 ns row IS the committed b<tag>err gate -- "
                         "without it the table has no baseline")


class ExtraNodesTests(unittest.TestCase):
    """Issue #911: cell-internal nets ARE reachable through `--nodes`; the
    #910 name failed only because the instance is `X_204_`, and the probe
    then died silently -- one bad name on a grouped `print` empties the
    whole table while the run still reports success."""

    def test_each_extra_node_prints_its_own_table(self):
        lines = probe._control(_Tb(TRAN), "ok", None, False, False,
                               ["ok_drdy", "xok.x_204_.net4"])
        self.assertIn("  echo ---READOUT extra0 v(ok_drdy)", lines)
        self.assertIn("  echo ---READOUT extra1 v(xok.x_204_.net4)", lines)
        self.assertIn("  print v(xok.x_204_.net4)", lines)
        self.assertIn("  print v(ok_drdy)", lines)
        self.assertNotIn("  print v(ok_drdy) v(xok.x_204_.net4)", lines,
                         "ngspice kills a whole `print` when any one name "
                         "on it is unresolvable -- grouping the extra "
                         "nodes reintroduces issue #911's silent empty "
                         "table")

    def test_extra_nodes_are_saved_verbatim(self):
        lines = probe._control(_Tb(TRAN), "ok", None, False, False,
                               ["ok_drdy", "v(ok_cmpo)"])
        saved = next(l for l in lines if l.strip().startswith("save "))
        self.assertIn("v(ok_drdy)", saved)
        self.assertIn("v(ok_cmpo)", saved,
                      "a pre-wrapped v(...) expression must pass through "
                      "unchanged")

    def test_a_bad_name_is_diagnosed_and_the_good_one_still_prints(self):
        log = "\n".join([
            "---READOUT core v(df_drdy) v(df_code) v(df_exp)",
            "0\t0.000000e+00\t1.0\t2.0\t3.0",
            "---READOUT extra0 v(df_drdy)",
            "0\t0.000000e+00\t1.0",
            "---READOUT extra1 v(xdf.x204_.net4)",
            "Warning from checkvalid: vector xdf.x204_.net4 is not "
            "available or has zero length.",
        ])
        tables = probe._tables(log)
        self.assertEqual(len(tables["extra0"]), 1)
        quoted = ('ngspice: "vector xdf.x204_.net4 is not available or '
                  'has zero length"')
        verdicts = {}
        for bad in ("xdf.x204_.net4", "v(xdf.x204_.net4)"):
            with self.subTest(bad=bad):
                lines, unresolved = probe._extra_report(
                    tables, ["df_drdy", bad], log)
                verdicts[bad] = [l for l in lines if "NO TABLE" in l]
                self.assertEqual(unresolved, [bad],
                                 "the unresolved list must carry the "
                                 "argument as spelled on the command line")
                joined = "\n".join(lines)
                self.assertIn("v(df_drdy): 1 timepoints", joined,
                              "the resolvable name's table must still be "
                              "reported")
                self.assertIn("x_204_", joined,
                              "the diagnostic must state the naming rule the "
                              "name violated (the underscore in x_204_ is "
                              "part of the instance name)")
                self.assertEqual(
                    verdicts[bad],
                    [f"  v(xdf.x204_.net4): NO TABLE -- {quoted}"],
                    "the diagnostic must quote ngspice's own warning")
        self.assertEqual(verdicts["v(xdf.x204_.net4)"],
                         verdicts["xdf.x204_.net4"],
                         "ngspice emits the same warning whichever way the "
                         "name is wrapped on the command line")

    def test_incomplete_wrapper_does_not_match_a_shorter_node(self):
        log = "\n".join([
            "---READOUT extra0 v(df_drdy)",
            "0\t0.000000e+00\t1.0",
            "---READOUT extra1 v(net1)",
            "Warning from checkvalid: vector net1 is not available "
            "or has zero length.",
            "---READOUT extra2 v(net10",
            "Error: Missing ')' in token  v(net10",
        ])
        lines, unresolved = probe._extra_report(
            probe._tables(log), ["df_drdy", "net1", "v(net10"], log)
        self.assertEqual(unresolved, ["net1", "v(net10"])
        self.assertIn("  v(df_drdy): 1 timepoints", lines)
        self.assertIn('  v(net1): NO TABLE -- ngspice: "vector net1 is not '
                      'available or has zero length"', lines)
        self.assertIn("  v(net10: NO TABLE -- ngspice printed no table "
                      "for this name", lines)

    def test_the_documented_example_path_exists_in_the_committed_deck(self):
        """The help/docstring example `xdf.x_204_.net4` is not invented:
        every path component is read off the committed functional deck,
        so a netlist regeneration that renames any of them fails here
        instead of leaving the docs teaching a wrong name."""
        text = FUNC_DECK.read_text()
        self.assertRegex(text, r"(?m)^xdf clk df_start ",
                         "the df DUT instance is no longer `xdf` -- the "
                         "--nodes example in the help/docstring is stale")
        self.assertRegex(
            text,
            r"(?m)^X_204_ _025_ clk q4 .*gf180mcu_fd_sc_mcu7t5v0__dffq_1",
            "the q4 flop is no longer instance `X_204_` of dffq_1 -- the "
            "documented example name xdf.x_204_.net4 is stale")
        dffq = text.split(".SUBCKT gf180mcu_fd_sc_mcu7t5v0__dffq_1")[1] \
                   .split(".ENDS")[0]
        self.assertRegex(dffq, r"\bnet4\b",
                         "dffq_1 no longer declares net4 -- the documented "
                         "example node is stale")

    def test_help_and_docstring_state_the_instance_path_rule(self):
        text = PROBE.read_text()
        for fragment in ("x_204_", "case-fold"):
            self.assertIn(fragment, text,
                          f"the --nodes naming guidance lost {fragment!r} "
                          "-- issue #911 was a wrong-name misdiagnosis; "
                          "the rule must stay in the help and docstring")


class RingReportTests(unittest.TestCase):
    """`--ring` (issue #854): `_ring_report` scores ph[15:0] popcount from
    the first drdy RISE; it is the instrument behind the committed A/B."""

    VTH = 1.65
    HI, LO = 3.3, 0.0

    def _run(self, ph_at, drdy, dt=1e-9):
        """ph_at[i] = set of ring indices high at timepoint i (0..14; 15 is
        taken from `drdy`). Returns the _ring_report lines."""
        n = len(drdy)
        tables = {}
        for k in range(15):
            tables[f"extra{k}"] = [
                (i * dt, self.HI if k in ph_at[i] else self.LO)
                for i in range(n)]
        core = [(i * dt, self.HI if drdy[i] else self.LO, 0.0, 0.0)
                for i in range(n)]
        return probe._ring_report(tables, core, 0, self.VTH)

    def test_clean_one_hot_walk_is_popcount_one_everywhere(self):
        drdy = [0, 0, 1, 1, 0, 0]
        ph = [{3}, {3}, set(), set(), {5}, {6}]
        out = self._run(ph, drdy)
        self.assertIn("min 1 max 1", out[0])
        self.assertIn("timepoints with popcount != 1: 0", out[0])
        self.assertIn("runs longer than 5 ns: 0", out[1])

    def test_an_all_zero_stretch_reports_min_zero(self):
        drdy = [0, 1, 0, 0, 0]
        ph = [{1}, set(), set(), set(), {2}]
        out = self._run(ph, drdy)
        self.assertIn("min 0", out[0])
        self.assertIn("timepoints with popcount != 1: 2", out[0])

    def test_an_injected_adjacent_token_is_one_run_of_its_length(self):
        # 20 timepoints at 1 ns; ph[2] doubled for 8 ns -> one long run
        n = 20
        drdy = [0] * n
        drdy[1] = 1          # first rise at index 1
        drdy[2] = 0
        ph = [{2} for _ in range(n)]
        for i in range(6, 14):
            ph[i] = {2, 3}
        out = self._run(ph, drdy)
        self.assertIn("max 2", out[0])
        self.assertIn("runs longer than 5 ns: 1", out[1])
        self.assertIn("len=8.0 ns peak=2", out[1])

    def test_drdy_never_rising_is_the_early_return_line(self):
        out = self._run([{1}] * 4, [0, 0, 0, 0])
        self.assertEqual(len(out), 1)
        self.assertIn("drdy never rose", out[0])

    def test_drdy_high_only_at_index_zero_is_not_a_rise(self):
        out = self._run([{1}] * 4, [1, 0, 0, 0])
        self.assertEqual(len(out), 1)
        self.assertIn("drdy never rose", out[0])

    def test_drdy_already_high_at_index_zero_is_scored_from_the_real_rise(
            self):
        # Regression for the guard that was a no-op when drdy is high at
        # t=0: the power-up stretch (indices 0..3, popcount 3) must NOT be
        # scored; scoring starts at the first low->high edge (index 5).
        drdy = [1, 1, 0, 0, 0, 1, 0, 0]
        ph = [{1, 2}, {1, 2}, {1, 2}, {1, 2}, {1}, set(), {3}, {4}]
        out = self._run(ph, drdy)
        self.assertIn("scored from first drdy rise at index 5", out[0])
        self.assertIn("3 timepoints scored", out[0])
        self.assertIn("min 1 max 1", out[0])
        self.assertIn("timepoints with popcount != 1: 0", out[0])

    def test_printed_window_start_makes_every_row_comparable(self):
        out = self._run([{1}] * 6, [0, 0, 0, 1, 0, 0])
        self.assertIn("index 3, t=3.0 ns, of 6 accepted", out[0])

    def test_long_run_list_is_marked_when_truncated(self):
        n = 2 + 2 * 14 * 8
        drdy = [0, 1] + [0] * (n - 2)
        ph = [{1}] * n
        for r in range(14):          # 14 separate 8 ns doubled runs
            for i in range(8):
                ph[2 + r * 16 + i] = {1, 2}
        out = self._run(ph, drdy)
        self.assertIn("runs longer than 5 ns: 14", out[1])
        self.assertIn(f"(first {probe.RING_RUNS_SHOWN} of 14 shown)", out[1])

    def test_alias_map_matches_the_rtl(self):
        rtl = RTL.read_text()
        for k, name in probe.RING_ALIAS.items():
            if name == "endconv":
                self.assertIn(f"wire endconv = ph[{k}];", rtl)
            else:
                self.assertIn(f"wire {name} = ph[{k}];", rtl)
        self.assertIn("assign drdy = ph[15];", rtl)


class ResetStructureTests(unittest.TestCase):
    """The facts DR-0031 is built on, read off the committed sources."""

    #: Flop output -> whether `start` must reach its D cone.
    START_REACHES = {"ph": True, "drdy": True,
                     "eng": False, "q": False, "c": False}

    def setUp(self) -> None:
        self.rtl = RTL.read_text()
        self.deck = GATE_DECK.read_text()

    # ---- RTL ----------------------------------------------------------
    def test_rtl_phase_ring_is_the_only_start_seeded_state(self):
        ph_block = self.rtl.split("reg [15:0] ph;")[1].split("endmodule")[0]
        ph_always = ph_block.split("always @(posedge clk) begin")[1] \
                            .split("end")[0]
        self.assertIn("ph[0] <= start | ph[15];", ph_always)
        self.assertEqual(ph_always.count("~start"), 15,
                         "every non-zero phase must be cleared by start")

    def test_rtl_engaged_flags_are_cleared_only_by_endconv(self):
        for i in range(1, 10):
            m = re.search(rf"eng{i} <= \(arm{i} \| eng{i}\) & ~endconv;",
                          self.rtl)
            self.assertIsNotNone(
                m, f"eng{i}'s update equation changed -- DR-0031's "
                   "first-conversion contract has to be revisited")
        self.assertIn("wire endconv = ph[13];", self.rtl,
                      "endconv moved; DR-0031 derives 'exactly one "
                      "conversion' from it being ph[13]")

    def test_rtl_bit_and_output_registers_carry_no_reset_term(self):
        body = self.rtl.split("reg eng9,")[1].split("// Switch decode")[0]
        self.assertNotIn("start", body,
                         "a reset term appeared on the eng/q slices -- "
                         "DR-0031 says there is none")
        out = self.rtl.split("reg c9_r,")[1].split("assign c9 =")[0]
        self.assertNotIn("start", out,
                         "a reset term appeared on the output register -- "
                         "DR-0031 says there is none")

    # ---- gate netlist -------------------------------------------------
    def _netlist(self):
        """(driver-inputs by output net, set of flop Q nets) for the DUT.

        Every instance line is `X_<id> <pins...> <subckt>`; a
        `gf180mcu_fd_sc_mcu7t5v0` combinational cell's last five pins are
        `Z VDD VNW VPW VSS`, and `dffq_1`'s pins are `D CLK Q VDD ...`.
        """
        body = self.deck.split(".subckt sar_ctrl_a")[1].split("\n.ends")[0]
        driver: dict[str, list[str]] = {}
        flop_q: set[str] = set()
        for line in body.splitlines():
            f = line.split()
            if not f or not f[0].startswith("X_"):
                continue
            pins, model = f[1:-1], f[-1]
            if "__dffq" in model:
                driver.setdefault(pins[2], [pins[0]])    # Q <- D
                flop_q.add(pins[2])
            else:
                driver.setdefault(pins[-5], pins[:-5])   # Z <- inputs
        return driver, flop_q

    def _d_cone(self, d_net):
        """Every net feeding `d_net` combinationally (stops at a flop Q)."""
        driver, flop_q = self._netlist()
        cone, stack = set(), [d_net]
        while stack:
            net = stack.pop()
            if net in cone:
                continue
            cone.add(net)
            if net in flop_q:
                continue
            stack.extend(driver.get(net, ()))
        return cone

    def test_start_reaches_the_phase_ring_and_nothing_else(self):
        body = self.deck.split(".subckt sar_ctrl_a")[1].split("\n.ends")[0]
        flops = []
        for line in body.splitlines():
            f = line.split()
            if f and f[0].startswith("X_") and "__dffq" in f[-1]:
                flops.append((f[1], f[3]))               # D net, Q net
        self.assertEqual(len(flops), 45,
                         "the DUT no longer has 45 flops -- klt equiv's "
                         "register correspondence (rtl/README.md) changed")
        seen = {k: 0 for k in self.START_REACHES}
        for d_net, q_net in flops:
            kind = ("ph" if q_net.startswith("ph_") else
                    "drdy" if q_net == "drdy" else
                    "eng" if q_net.startswith("eng") else
                    "q" if re.fullmatch(r"q\d", q_net) else
                    "c" if re.fullmatch(r"c\d", q_net) else None)
            self.assertIsNotNone(kind, f"unclassified flop output {q_net}")
            seen[kind] += 1
            reached = "start" in self._d_cone(d_net)
            self.assertEqual(
                reached, self.START_REACHES[kind],
                f"{q_net}: start {'reaches' if reached else 'does not reach'}"
                f" its D cone, DR-0031 expects the opposite. A reset was "
                f"added or removed -- revisit spec/decision-records/"
                f"DR-0031-power-up-first-conversion-validity.md")
        self.assertEqual(seen, {"ph": 15, "drdy": 1, "eng": 9, "q": 10,
                                "c": 10},
                         "the flop census changed")


#: Issue #1320: the one sim-running regression in this file
#: (`ExpectedCodeReferenceAbTests`) is opt-in. It needs ngspice and the
#: gf180mcu PDK and takes minutes, and `unittest discover` is the harness's
#: "no PDK required, seconds" tier (`make check`, headless CI), so it is
#: enabled by `SAR_LOGIC_SIM_AB=1`, which `sim/selftest.sh` sets for its own
#: stage-1 run.
SIM_AB_ENV = "SAR_LOGIC_SIM_AB"
GATES_GENERATOR = REPO / "design" / "sar-logic" / "flow" / "gen_sar_ctrl_gates_tb.py"
EXPLICIT_CLOCK = (REPO / "sim" / "sar-logic-functional-gates" / "investigations"
                  / "20261210-issue-854-explicit-clock.py")


def _load_module_at(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class MaxStepFlagTests(unittest.TestCase):
    """Issue #1320 added `--max-step` for the accepted-timepoint half of its
    A/B. It must rewrite the transient's maximum step and nothing else: the
    print step, the start time, the devices, the sources and every bound are
    the experiment, and a probe that touched them would no longer be probing
    the committed deck."""

    def _tran(self, until, max_step):
        lines = probe._control(_Tb(TRAN), "ok", until, False, False, max_step=max_step)
        return next(l for l in lines if l.strip().startswith("tran ")).split()

    def test_max_step_rewrites_only_the_maximum_step(self):
        self.assertEqual(self._tran(None, "1n"), ["tran", "5n", "8.5u", "0", "1n"])

    def test_until_and_max_step_rewrite_their_own_fields(self):
        self.assertEqual(self._tran("1.3u", "1n"), ["tran", "5n", "1.3u", "0", "1n"])

    def test_no_flag_leaves_the_transient_alone(self):
        self.assertEqual(self._tran(None, None), ["tran", "5n", "8.5u", "0", "5n"])

    def test_max_step_refuses_a_transient_that_declares_none(self):
        with self.assertRaisesRegex(ValueError, "declares no maximum step"):
            probe._control(_Tb(["tran 1n 135n"]), "ok", None, False, False,
                           max_step="1n")

    def test_max_step_reaches_the_deck_ngspice_is_given(self):
        written: dict[str, str] = {}

        def fake_run(argv, **kw):
            written["deck"] = Path(argv[2]).read_text()
            return mock.Mock(stdout="", stderr="", returncode=0)

        canned = "* canned composed deck\n.control\n  tran 20n 64.5u 0 20n\n.endc\n.end\n"
        with contextlib.redirect_stdout(io.StringIO()), \
             mock.patch.object(probe.R, "compose_deck", return_value=canned), \
             mock.patch.object(probe.R, "NGSPICE", "ngspice"), \
             mock.patch.object(probe.P, "find_pdk", return_value=object()), \
             mock.patch.object(probe.subprocess, "run", fake_run):
            probe.main(["sar-logic-functional-gates", "--tag", "se",
                        "--until", "2.15u", "--max-step", "1n"])
        self.assertIn("\n  tran 20n 2.15u 0 1n\n", written["deck"])

    def test_help_and_docstring_state_the_flag(self):
        text = PROBE.read_text()
        for fragment in ('"--max-step"', "max step=", "--max-step 1n"):
            self.assertIn(fragment, text,
                          f"the --max-step guidance lost {fragment!r}")


class ExpectedCodeReferenceAbTests(unittest.TestCase):
    """Issue #1320 / DR-0055: the expected-code reference of the 64-conversion
    functional gate deck, as a matched A/B on real ngspice.

    OPT-IN (needs ngspice + the gf180mcu PDK, about four minutes on the host
    the issue was measured on):

        SAR_LOGIC_SIM_AB=1 python3 -m unittest discover -s sim/tests \\
            -t sim/tests -p test_probe_code_readout.py

    Both arms are built from the generator at test time and clocked by the
    pinned explicit-edge card (`20261210-issue-854-explicit-clock.py`):

    * baseline -- `expected_ref="delayed"`: the pre-#1320 deck, a SECOND
      sampler on an RC-delayed copy of `samp_tp_n`. Pinned by content: its
      SHA-256 must be the `3a386afe…a914c` the issue names.
    * candidate -- the committed deck, `expected_ref="captured"`: a buffered,
      retained copy of each loop's own hold node.

    One run covers both loops: `--tag se` supplies the `se` core table and
    `--nodes` carries the `df` readout plus both loops' scoring, sampling
    control, hold and reference nodes, with one save list for every arm
    (the save list perturbs accepted timepoints on gate-level decks, #309).

    What is asserted, on `ss_125c_2.97v` through conversion 2:

    * the converter is right in BOTH arms -- the settled code is the ideal
      code of the real hold node at every conversion, SE-normalized and
      DF difference-and-midscale-normalized the way the deck's own
      `bseexp`/`bdfexp` normalize;
    * negative control -- the delayed reference crosses the code boundary at
      conversion 2 in both loops (expected 22, converted 21), which is the
      failure the issue was filed for;
    * the captured reference stays within DR-0055's limit of the hold node
      through the scored window, reference and real sample quantize to one
      code at every point of it, and the settled code is that code;
    * the answer does not depend on the accepted timepoints: it holds at the
      manifest's 20 ns maximum step and again at 1 ns, which lands a
      materially different grid;
    * a sample parked within 0.05 LSB below a code boundary -- from a probe-only
      ramp offset that touches nothing in either committed stimulus -- still
      quantizes to one code.

    It writes nothing under `sim/`: the probes' decks and logs live in a
    temporary directory, and only `sim/run_corners.py` mints evidence."""

    #: The PVT point the issue was filed on.
    CORNER, TEMP, VDD = "ss", "125", 2.97
    #: `(fragment, maximum step)`: both arms at the manifest's own maximum
    #: step (`tran 20n 64500n 0 20n`) and at a finer one, then the candidate
    #: alone on the ramp-offset stimulus.
    RUNS = (("baseline", "default"), ("baseline", "finer"),
            ("candidate", "default"), ("candidate", "finer"),
            ("candidate-offset", "default"), ("candidate-offset", "finer"))
    MAX_STEP = {"default": None, "finer": "1n"}
    #: Conversion 2 is the first the manifest scores (FROM=1.5u); conversion 1
    #: is the discarded power-up conversion (DR-0031) and is read too.
    CONVERSIONS = (1, 2)
    LOOPS = ("se", "df")
    #: One save list for every arm. The core table already saves se_drdy.
    NODES = ("df_drdy", "df_code", "df_exp",
             "se_shp", "se_shxp", "df_shp", "df_shn", "df_shxp", "df_shxn",
             "se_samp_tp_n", "se_drdyg", "df_samp_tp_n", "df_drdyg")
    PINNED_BASELINE_SHA256 = (
        "3a386afecccf3c537f18bfff5e6681341ceeac3d4ff1e24fbd66a2bc2a1a914c")
    #: DR-0055: |reference - hold node| inside the scored window. The largest
    #: value measured is 7.9e-7 LSB (this test, both maximum steps).
    REFERENCE_BIAS_LIMIT_LSB = 1e-4
    #: The delayed reference's bias cannot be less than its RC's own delay
    #: times the ramp (6.93 ns x 0.016 LSB/ns), and cannot be more than that
    #: plus one 20 ns maximum step of solver timepoint placement.
    DELAYED_BIAS_RANGE_LSB = (0.10, 0.45)
    #: Probe-only ramp offset that parks this corner's conversion-2 sample
    #: just below code 22 with the baseline sampling-control load.
    RAMP_OFFSET_LSB = 0.1190
    NEAR_BOUNDARY_LSB = 0.05
    STIMULUS = (
        ("vsein se_vinp 0 pwl(0 {lsbse/2} 64000.0n {vref+lsbse/2})",
         "vsein se_vinp 0 pwl(0 {{lsbse*{p:.4f}}} 64000.0n {{vref+lsbse*{p:.4f}}})"),
        ("vdfp df_vinp 0 pwl(0 {vcm-vref/2+lsbdf/4} 64000.0n {vcm+vref/2+lsbdf/4})",
         "vdfp df_vinp 0 pwl(0 {{vcm-vref/2+lsbdf*{q:.5f}}} 64000.0n "
         "{{vcm+vref/2+lsbdf*{q:.5f}}})"),
        ("vdfn df_vinn 0 pwl(0 {vcm+vref/2-lsbdf/4} 64000.0n {vcm-vref/2-lsbdf/4})",
         "vdfn df_vinn 0 pwl(0 {{vcm+vref/2-lsbdf*{q:.5f}}} 64000.0n "
         "{{vcm-vref/2-lsbdf*{q:.5f}}})"),
    )

    @classmethod
    def setUpClass(cls):
        if os.environ.get(SIM_AB_ENV) != "1":
            raise unittest.SkipTest(
                f"{SIM_AB_ENV} is not 1 -- this A/B runs six 2.15 us gate-level "
                "probes (minutes); see the class docstring")
        if not shutil.which("ngspice"):
            raise unittest.SkipTest("ngspice is not on PATH")
        sys.path.insert(0, str(REPO))
        from sim.harness.pdk import PdkNotFound, find_pdk  # noqa: PLC0415

        try:
            pdk = find_pdk()
        except PdkNotFound as exc:
            raise unittest.SkipTest(str(exc)) from exc
        gates = _load_module_at("gen_sar_ctrl_gates_tb_ab", GATES_GENERATOR)
        cls._clock = _load_module_at("explicit_clock_ab", EXPLICIT_CLOCK)

        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.dir = Path(tmp.name)
        cls.fragments = {
            "baseline": cls.clock_with(gates.functional_gates(pdk, expected_ref="delayed")),
            "candidate": cls.clock_with(gates.functional_gates(pdk)),
        }
        shifted = cls.fragments["candidate"]
        for line, template in cls.STIMULUS:
            assert shifted.count(line) == 1, line
            shifted = shifted.replace(line, template.format(
                p=0.5 + cls.RAMP_OFFSET_LSB, q=0.25 + cls.RAMP_OFFSET_LSB / 2))
        cls.fragments["candidate-offset"] = shifted

        cls.runs: dict[tuple[str, str], dict] = {}
        for arm, step_name in cls.RUNS:
            path = cls.dir / f"{arm}.spice"
            path.write_text(cls.fragments[arm])
            keep = cls.dir / f"{arm}-{step_name}"
            argv = ["sar-logic-functional-gates", "--tag", "se",
                    "--corner", cls.CORNER, "--temp", cls.TEMP,
                    "--vdd", f"{cls.VDD:g}", "--until", "2.15u",
                    "--netlist", str(path), "--nodes", ",".join(cls.NODES),
                    "--keep", str(keep), "--timeout", "1800"]
            if cls.MAX_STEP[step_name]:
                argv += ["--max-step", cls.MAX_STEP[step_name]]
            with contextlib.redirect_stdout(io.StringIO()):
                rc = probe.main(argv)
            log = keep / f"readout_{cls.CORNER}_{cls.TEMP}c_{cls.VDD:g}v.log"
            cls.runs[(arm, step_name)] = cls._read(log, rc)

    @classmethod
    def _read(cls, log: Path, rc: int) -> dict:
        text = log.read_text() if log.is_file() else ""
        tables = probe.parse_section_tables(text, probe._SECTION)
        header = dict(re.findall(r"^---READOUT (\S+) (.*)$", text, re.M))
        columns: dict[str, list[float]] = {"time": [row[0] for row in tables["core"]]}
        for key, expressions in header.items():
            for k, expression in enumerate(expressions.split()):
                columns[expression] = [row[k + 1] for row in tables[key]]
        return {"rc": rc, "columns": columns, "points": len(tables["core"]),
                "log": text}

    @staticmethod
    def _ideal(sample: float) -> int:
        """`min(max(floor(x), 0), 1023)` -- the deck's own clamp."""
        return min(max(math.floor(sample), 0), 1023)

    def _loop(self, run: dict, tag: str) -> dict:
        """One loop of one run in LSB of its own mode: the real hold node and
        the reference, normalized exactly as the deck's `b<tag>exp` does
        (`v/lsbse`; `512 + (p - n)/lsbdf` with `lsbdf = 2*lsbse`)."""
        columns = run["columns"]
        lsb = self.VDD / 1024

        def normalized(name: str) -> list[float]:
            p = columns[f"v({tag}_{name}p)"]
            if tag == "se":
                return [v / lsb for v in p]
            return [(a - b) / (2 * lsb) + 512
                    for a, b in zip(p, columns[f"v({tag}_{name}n)"])]

        return {"time": columns["time"], "drdy": columns[f"v({tag}_drdy)"],
                "drdyg": columns[f"v({tag}_drdyg)"],
                "code": columns[f"v({tag}_code)"], "exp": columns[f"v({tag}_exp)"],
                "real": normalized("sh"), "reference": normalized("shx")}

    def _conversion(self, run: dict, tag: str, number: int) -> dict:
        """Conversion `number`'s drdy window and what it reads (DR-0031: a
        stretch on which drdy is already high at t=0 is the power-up state,
        not a conversion). The deck scores every accepted point where both
        raw `drdy` and its delayed copy `drdyg` exceed `vth`."""
        loop = self._loop(run, tag)
        vth = self.VDD / 2
        rows = list(zip(loop["time"], loop["drdy"]))
        spans = [span for span in probe._windows(rows, vth) if span[0] > 0]
        self.assertGreaterEqual(len(spans), number, "fewer conversions than expected")
        i0, i1 = spans[number - 1]
        scored = [i for i in range(i0, i1 + 1)
                  if min(loop["drdy"][i], loop["drdyg"][i]) > vth]
        self.assertTrue(scored, "no scored timepoint in the window")
        last = scored[-1]
        real, reference = loop["real"], loop["reference"]
        held_code = self._ideal(real[last])
        return {
            "real": real[last], "reference": reference[last],
            "code": loop["code"][last], "exp": loop["exp"][last],
            "bias": max(abs(reference[i] - real[i]) for i in scored),
            "one_code": all(self._ideal(reference[i]) == self._ideal(real[i]) == held_code
                            for i in scored),
            "code_is_ideal": all(loop["code"][i] == self._ideal(real[i])
                                 for i in scored),
            "exp_is_ideal": all(loop["exp"][i] == self._ideal(real[i])
                                for i in scored),
        }

    def test_every_probe_completed(self):
        for key, run in self.runs.items():
            with self.subTest(arm=key):
                self.assertEqual(run["rc"], 0, run["log"][-600:])

    def test_the_arms_are_the_pinned_decks(self):
        self.assertEqual(
            hashlib.sha256(self.fragments["baseline"].encode()).hexdigest(),
            self.PINNED_BASELINE_SHA256,
            "the baseline arm no longer reproduces the deck issue #1320 pinned")
        self.assertEqual(self.fragments["candidate"],
                         self.clock_with(FUNC_DECK.read_text()))
        self.assertNotIn("_refc", self.fragments["baseline"])
        self.assertIn("_refc", self.fragments["candidate"])
        for tag in self.LOOPS:
            for line in (f"r{tag}sd {tag}_samp_tp_n {tag}_sampd 10k",
                         f"c{tag}sd {tag}_sampd 0 1p"):
                self.assertIn(line, self.fragments["baseline"])
                self.assertIn(line, self.fragments["candidate"])

    @classmethod
    def clock_with(cls, text: str) -> str:
        return cls._clock.with_explicit_clock(text)

    def test_the_offset_touches_only_the_three_stimulus_lines(self):
        before = collections.Counter(self.fragments["candidate"].splitlines())
        after = collections.Counter(self.fragments["candidate-offset"].splitlines())
        self.assertEqual(sorted((before - after).elements()),
                         sorted(line for line, _ in self.STIMULUS))
        self.assertEqual(len(after - before), len(self.STIMULUS))

    def test_the_converter_is_right_in_both_arms(self):
        """The -1 is the instrument's, not the converter's: in every arm the
        settled code is the ideal code of the real hold node."""
        for arm, step in self.RUNS[:4]:
            for tag in self.LOOPS:
                for number in self.CONVERSIONS:
                    with self.subTest(arm=arm, step=step, loop=tag, conversion=number):
                        got = self._conversion(self.runs[(arm, step)], tag, number)
                        self.assertEqual(got["code"], self._ideal(got["real"]),
                                         f"a {got['real']:.4f} LSB sample converted "
                                         f"to {got['code']}")
                        self.assertTrue(got["code_is_ideal"])

    def test_negative_control_the_delayed_reference_crosses_at_conversion_2(self):
        for step in ("default", "finer"):
            for tag in self.LOOPS:
                with self.subTest(step=step, loop=tag):
                    got = self._conversion(self.runs[("baseline", step)], tag, 2)
                    lo, hi = self.DELAYED_BIAS_RANGE_LSB
                    bias = got["reference"] - got["real"]
                    self.assertTrue(lo <= bias <= hi,
                                    f"delayed bias {bias:+.4f} LSB left {lo}..{hi}")
                    self.assertEqual(self._ideal(got["real"]), 21,
                                     "the sample is no longer below code 22")
                    self.assertEqual(self._ideal(got["reference"]), 22,
                                     "the delayed reference no longer crosses the boundary")
                    self.assertEqual((got["code"], got["exp"]), (21, 22))
                    self.assertFalse(got["one_code"])

    def _assert_captured_reference_holds(self, arm: str):
        for step in ("default", "finer"):
            for tag in self.LOOPS:
                for number in self.CONVERSIONS:
                    with self.subTest(arm=arm, step=step, loop=tag, conversion=number):
                        got = self._conversion(self.runs[(arm, step)], tag, number)
                        self.assertLess(got["bias"], self.REFERENCE_BIAS_LIMIT_LSB)
                        self.assertTrue(got["one_code"],
                                        "reference and hold node must quantize "
                                        "to one code throughout the scored window")
                        self.assertTrue(got["exp_is_ideal"])
                        self.assertTrue(got["code_is_ideal"],
                                        "converter and hold node codes differ "
                                        "at a scored timepoint")

    def test_the_captured_reference_holds_through_the_scored_window(self):
        self._assert_captured_reference_holds("candidate")

    def test_a_finer_maximum_step_moves_the_timepoints_and_not_the_answer(self):
        for arm in ("baseline", "candidate"):
            with self.subTest(arm=arm):
                coarse = self.runs[(arm, "default")]["points"]
                fine = self.runs[(arm, "finer")]["points"]
                self.assertGreater(fine, 1.5 * coarse,
                                   f"{fine} timepoints at 1 ns is not a materially "
                                   f"different grid from {coarse} at 20 ns")
        self.test_negative_control_the_delayed_reference_crosses_at_conversion_2()
        self.test_the_captured_reference_holds_through_the_scored_window()

    def test_a_sample_at_a_code_boundary_still_quantizes_to_one_code(self):
        self._assert_captured_reference_holds("candidate-offset")
        for step in ("default", "finer"):
            for tag in self.LOOPS:
                with self.subTest(step=step, loop=tag):
                    got = self._conversion(self.runs[("candidate-offset", step)], tag, 2)
                    margin = 22 - got["real"]
                    self.assertGreater(margin, 0, "the sample reached code 22")
                    self.assertLess(margin, self.NEAR_BOUNDARY_LSB,
                                    f"a {got['real']:.4f} LSB sample is too far below code 22")


if __name__ == "__main__":
    unittest.main()
