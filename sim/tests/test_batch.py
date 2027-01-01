#!/usr/bin/env python3
"""Unit tests for the `klt sim` batch exporter (harness/batch.py).

One optional test evaluates exported probes with ngspice. The exporter and report -> record
conversion are pure functions over dicts, and the CLI routing is exercised with
`klt` and the local runner both mocked.

    python3 -m unittest discover -s sim/tests -p 'test_batch.py' -v
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import weakref
from pathlib import Path
from unittest import mock

SIM_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SIM_DIR))

from harness import batch, cli, corners, report, runner, testbench  # noqa: E402
from harness.pdk import Pdk  # noqa: E402

PINNED_PDK = json.loads((SIM_DIR / "toolchain.json").read_text())["open_pdks"]
PINS = {"open_pdks": PINNED_PDK, "ngspice_min_major": 46}


def make_pdk(root: Path, source: str = "test") -> Pdk:
    (root / "libs.tech" / "ngspice").mkdir(parents=True, exist_ok=True)
    (root / "libs.tech" / "ngspice" / "sm141064.ngspice").write_text("* fake\n")
    (root / "libs.tech" / "ngspice" / "design.ngspice").write_text("* fake\n")
    (root / "SOURCES").write_text(f"open_pdks {PINNED_PDK}\n")
    return Pdk(path=root, variant="gf180mcuD", source=source)


def make_tb(root: Path, manifest: dict, netlist: str = "v1 out 0 dc {vdd_val}\n"):
    tb_dir = root / "exp" / "testbench"
    tb_dir.mkdir(parents=True, exist_ok=True)
    (tb_dir / "x.spice").write_text(netlist)
    body = {"name": "x", "netlist": "x.spice"}
    body.update(manifest)
    (tb_dir / "tb.json").write_text(json.dumps(body))
    return testbench.load(tb_dir)


def make_artifacts(root: Path, tag: str, log_text: str | None = "fine\n") -> dict:
    d = root / "art" / tag
    d.mkdir(parents=True, exist_ok=True)
    deck = d / "corner.cir"
    deck.write_text(f"* deck {tag}\n")
    log = d / "ngspice.log"
    if log_text is not None:
        log.write_text(log_text)
    return {"log": str(log) if log_text is not None else None, "deck": str(deck),
            "raw": None, "waveform": None}


TRAN_MANIFEST = {
    "analyses": [
        "tran 5n 1u",
        "meas tran a MAX v(out) FROM=0.1u",
        "meas tran b WHEN v(out)=1.4 RISE=2",
    ],
    "measure": {"amax": "a", "span_ns": "(b-a)*1e9", "vout_end": "v(out)[0]"},
}


class RoutingTests(unittest.TestCase):
    def test_dispatch_host_sends_a_multi_point_grid_to_klt(self):
        env = {"KLT_SIM_BACKEND": "batch"}
        self.assertEqual(batch.resolve_backend("auto", 45, env), "klt")

    def test_dispatch_host_keeps_a_single_point_local(self):
        env = {"KLT_SIM_BACKEND": "batch"}
        self.assertEqual(batch.resolve_backend("auto", 1, env), "local")

    def test_plain_host_stays_local(self):
        self.assertEqual(batch.resolve_backend("auto", 45, {}), "local")
        self.assertEqual(batch.resolve_backend("auto", 45, {"KLT_SIM_BACKEND": "local"}), "local")

    def test_explicit_backend_beats_the_environment(self):
        env = {"KLT_SIM_BACKEND": "batch"}
        self.assertEqual(batch.resolve_backend("local", 1, env), "local")
        self.assertEqual(batch.resolve_backend("local", 45, env, allow_local_grid=True), "local")
        self.assertEqual(batch.resolve_backend("batch", 2, {}), "klt")
        self.assertEqual(batch.resolve_backend("remote", 2, {}), "klt")

    def test_explicit_local_multipoint_grid_refused_on_dispatch_host(self):
        for host in ("batch", "remote"):
            with self.assertRaises(batch.BatchError):
                batch.resolve_backend("local", 45, {"KLT_SIM_BACKEND": host})
        # no dispatch-host marker: unchanged historical behaviour
        self.assertEqual(batch.resolve_backend("local", 45, {}), "local")

    def test_auto_resolves_the_env_backend_to_an_explicit_name(self):
        """Old klt releases ignore $KLT_SIM_BACKEND and would run locally."""
        self.assertEqual(batch.klt_backend_name("auto", {"KLT_SIM_BACKEND": "batch"}), "batch")
        self.assertEqual(batch.klt_backend_name("remote", {"KLT_SIM_BACKEND": "batch"}), "remote")
        self.assertEqual(batch.klt_backend_name("auto", {}), "")

    def test_klt_flag_is_only_passed_when_explicit(self):
        self.assertEqual(batch.klt_backend_flag(""), [])
        self.assertEqual(batch.klt_backend_flag("batch"), ["--backend", "batch"])

    def test_unknown_backend_is_rejected(self):
        with self.assertRaises(batch.BatchError):
            batch.resolve_backend("fleet", 3, {})


class ExportabilityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_op_manifest_maps_to_a_single_op_analysis(self):
        tb = make_tb(self.root, {"analyses": ["op"], "measure": {"vout": "v(out)"}})
        plan = batch.check_exportable(tb)
        self.assertEqual((plan.kind, plan.args), ("op", ""))
        self.assertEqual(plan.measurements, ({"name": "vout", "expr": "v(out)"},))

    def test_tran_meas_lines_become_meas_cards(self):
        tb = make_tb(self.root, TRAN_MANIFEST)
        plan = batch.check_exportable(tb)
        self.assertEqual(plan.kind, "tran")
        self.assertEqual(plan.args, "5n 1u")
        self.assertEqual(plan.measurements[:2], (
            {"name": "a", "spice": ".meas tran a MAX v(out) FROM=0.1u"},
            {"name": "b", "spice": ".meas tran b WHEN v(out)=1.4 RISE=2"},
        ))

    def test_grouping_analysis_and_measurements_preserves_the_scalar_export(self):
        separate = batch.check_exportable(make_tb(self.root, TRAN_MANIFEST))
        grouped = {**TRAN_MANIFEST, "analyses": ["\n".join(TRAN_MANIFEST["analyses"])]}
        self.assertEqual(batch.check_exportable(make_tb(self.root, grouped)), separate)

    def test_a_measure_that_is_a_meas_name_reads_that_meas_directly(self):
        plan = batch.check_exportable(make_tb(self.root, TRAN_MANIFEST))
        self.assertEqual(plan.value_names["amax"], "a")
        self.assertEqual(plan.value_names["span_ns"], "span_ns")

    def test_control_steps_klt_cannot_express_are_refused_not_approximated(self):
        for step in ("setseed 1", "linearize v(out)", "alterparam c=1", "noise v(o) vin dec 10 1 1k"):
            with self.subTest(step=step):
                tb = make_tb(self.root, {"analyses": ["tran 1n 1u", step], "measure": {"m": "v(out)"}})
                with self.assertRaises(batch.NotExportable):
                    batch.check_exportable(tb)

    def test_linearize_and_lets_map_onto_klt_fields(self):
        manifest = {
            "analyses": ["tran 1n 1u", "linearize", "let ph = 2*pi*1e6*time",
                         "let a1 = 2*mean(v(out)*cos(ph))", "let b1 = 2*mean(v(out)*sin(ph))"],
            "measure": {"amp": "sqrt(a1*a1+b1*b1)"},
        }
        tb = make_tb(self.root, manifest)
        plan = batch.check_exportable(tb)
        self.assertTrue(plan.linearize)
        lets = [m for m in plan.measurements if m["name"] in ("a1", "b1")]
        self.assertEqual([m["name"] for m in lets], ["a1", "b1"])
        self.assertIn("(2*pi*1e6*time)", lets[0]["expr"])
        request = batch.build_request(
            tb, make_pdk(self.root / "pdk"), plan, corners.resolve_corners(["tt"]),
            [27.0], netlist_name="x.spice", timeout_s=60,
        )
        self.assertTrue(request["analysis"]["linearize"])
        names = [m["name"] for m in request["measurements"]]
        self.assertEqual(names, ["h_end_1", "a1", "b1", "amp"])
        self.assertEqual(request["measurements"][0]["expr"], "tran1.time[length(tran1.time)-1]")

    def test_a_let_over_meas_results_becomes_a_meas_param_card(self):
        manifest = {
            "analyses": ["tran 1n 1u", "meas tran vm FIND v(out) AT=0.5u", "let lsb = vm/1024"],
            "measure": {"m": "lsb"},
        }
        tb = make_tb(self.root, manifest)
        plan = batch.check_exportable(tb)
        request = batch.build_request(
            tb, make_pdk(self.root / "pdk"), plan, corners.resolve_corners(["tt"]),
            [27.0], netlist_name="x.spice", timeout_s=60,
        )
        lsb = [m for m in request["measurements"] if m["name"] == "lsb"][0]
        self.assertEqual(lsb["spice"], ".meas tran lsb param='vm/1024'")
        self.assertNotIn("expr", lsb)

    def test_m_aliased_sibling_references_are_rewritten_for_the_runner(self):
        # The local runner aliases each measure entry to an m_<name> vector
        # (sim/harness/runner.py) and manifests reference siblings through
        # that alias; klt's runner names the same vectors unprefixed, so the
        # exported expressions must carry the unprefixed names (regression:
        # device-switch-ron's ron_t_max, batch record 20261123-071924-3703e3a).
        manifest = {
            "analyses": ["op"],
            "measure": {
                "ron_a": "10e-3/abs(i(vd_a))",
                "ron_b": "10e-3/abs(i(vd_b))",
                "ron_max": "max(m_ron_a, m_ron_b)",
                "ron_flat": "m_ron_max/m_ron_a",
            },
        }
        tb = make_tb(self.root, manifest)
        plan = batch.check_exportable(tb)
        request = batch.build_request(
            tb, make_pdk(self.root / "pdk"), plan, corners.resolve_corners(["tt"]),
            [27.0], netlist_name="x.spice", timeout_s=60,
        )
        by_name = {m["name"]: m for m in request["measurements"]}
        self.assertEqual(by_name["ron_max"]["expr"], "max(ron_a, ron_b)")
        self.assertEqual(by_name["ron_flat"]["expr"], "ron_max/ron_a")

    def test_unknown_m_references_are_left_alone_not_renamed(self):
        # m_<x> where <x> is not a sibling of this manifest is not an alias
        # reference; renaming it would silently repoint the expression.
        tb = make_tb(self.root, {
            "analyses": ["op"],
            "measure": {"m": "m_stranger + 1", "m_keep": "v(out)", "twice": "m_m_keep*2"},
        })
        plan = batch.check_exportable(tb)
        request = batch.build_request(
            tb, make_pdk(self.root / "pdk"), plan, corners.resolve_corners(["tt"]),
            [27.0], netlist_name="x.spice", timeout_s=60,
        )
        by_name = {m["name"]: m for m in request["measurements"]}
        self.assertEqual(by_name["m"]["expr"], "m_stranger + 1")
        self.assertEqual(by_name["twice"]["expr"], "m_keep*2")

    def test_linearize_on_a_non_tran_analysis_is_refused(self):
        tb = make_tb(self.root, {"analyses": ["op", "linearize"], "measure": {"m": "v(out)"}})
        with self.assertRaises(batch.NotExportable):
            batch.check_exportable(tb)

    def test_a_non_analysis_first_line_is_refused(self):
        tb = make_tb(self.root, {"analyses": ["setseed 1", "op"], "measure": {"m": "v(out)"}})
        with self.assertRaises(batch.NotExportable):
            batch.check_exportable(tb)

    def test_temp_c_param_is_refused_because_klt_only_sets_dot_temp(self):
        tb = make_tb(self.root, {"analyses": ["op"], "measure": {"m": "v(out)"}},
                     netlist="v1 out 0 dc {temp_c/100}\n")
        with self.assertRaisesRegex(batch.NotExportable, "temp_c"):
            batch._fragment_text(tb)

    def test_temp_c_in_a_comment_is_not_a_reference(self):
        tb = make_tb(self.root, {"analyses": ["op"], "measure": {"m": "v(out)"}},
                     netlist="* uses temp_c? no\nv1 out 0 dc 1\n")
        self.assertIn("v1 out", batch._fragment_text(tb))

    def test_measure_name_colliding_with_a_different_meas_is_refused(self):
        tb = make_tb(self.root, {
            "analyses": ["tran 1n 1u", "meas tran a MAX v(out)"],
            "measure": {"a": "a*2"},
        })
        with self.assertRaises(batch.NotExportable):
            batch.check_exportable(tb)


STEPS_MANIFEST = {
    "analyses": ["op", "noise v(o) vin dec 10 1 1k", "ac dec 10 1 1k"],
    "measure": {"vn": "x", "gain": "y"},
    "klt_sim": {
        "analysis_steps": [
            {"name": "n", "analysis": {"kind": "noise", "args": "v(o) vin dec 10 1 1k"},
             "measurements": [{"name": "tot", "expr": "onoise_total"}]},
            {"name": "g", "analysis": {"kind": "ac", "args": "dec 10 1 1k"},
             "measurements": [{"name": "av", "expr": "mag(v(o))[0]"}]},
        ],
        "measurements": [
            {"name": "vn", "expr": "n.tot/g.av"},
            {"name": "gain", "expr": "g.av"},
        ],
    },
    # klt_sim_pin_digest over the three keys above. An edit to any of them
    # must re-take this pin -- the guard test below fails naming the new one.
    "klt_sim_pin": "558a08817ad171fabd4680e72595fa0c2715b52cbe73ba53ba37569d36a58631",
}


class KltSimStepsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_klt_sim_block_exports_as_analysis_steps_not_a_refusal(self):
        tb = make_tb(self.root, STEPS_MANIFEST)
        plan = batch.check_exportable(tb)
        self.assertEqual(plan.kind, "steps")
        request = batch.build_request(
            tb, make_pdk(self.root / "pdk"), plan, corners.resolve_corners(["tt"]),
            [27.0], netlist_name="body.spice", timeout_s=60,
        )
        self.assertNotIn("analysis", request)
        self.assertEqual([s["name"] for s in request["analysis_steps"]], ["n", "g"])
        self.assertEqual([m["name"] for m in request["measurements"]], ["vn", "gain"])

    def test_a_measure_the_steps_do_not_produce_is_refused(self):
        manifest = json.loads(json.dumps(STEPS_MANIFEST))
        manifest["measure"]["extra"] = "z"
        del manifest["klt_sim_pin"]  # edit re-taken: the pin now covers the edited pair
        manifest["klt_sim_pin"] = batch.klt_sim_pin_digest(make_tb(self.root, manifest))
        with self.assertRaisesRegex(batch.NotExportable, "extra"):
            batch.check_exportable(make_tb(self.root, manifest))

    def test_malformed_klt_sim_block_is_rejected_at_load(self):
        for bad in ({"analysis_steps": []}, {"analysis_steps": [], "measurements": []},
                    {"analysis_steps": [{}], "measurements": {}}):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    make_tb(self.root, {**STEPS_MANIFEST, "klt_sim": bad})

    def test_without_the_block_a_noise_line_is_still_refused(self):
        manifest = {k: v for k, v in STEPS_MANIFEST.items() if k != "klt_sim"}
        with self.assertRaises(batch.NotExportable):
            batch.check_exportable(make_tb(self.root, manifest))

    def test_steps_manifest_pin_matches_its_own_content(self):
        tb = make_tb(self.root, {k: v for k, v in STEPS_MANIFEST.items() if k != "klt_sim_pin"})
        self.assertEqual(batch.klt_sim_pin_digest(tb), STEPS_MANIFEST["klt_sim_pin"])

    def test_missing_pin_is_refused_naming_manifest_and_expected_digest(self):
        manifest = {k: v for k, v in STEPS_MANIFEST.items() if k != "klt_sim_pin"}
        tb = make_tb(self.root, manifest)
        with self.assertRaisesRegex(batch.NotExportable, "klt_sim_pin") as ctx:
            batch.check_exportable(tb)
        message = str(ctx.exception)
        self.assertIn(str(tb.directory / "tb.json"), message)
        self.assertIn(STEPS_MANIFEST["klt_sim_pin"], message)

    def test_stale_pin_is_refused_whenever_either_side_edited_alone(self):
        edits = (
            ("analyses", lambda m: m["analyses"].__setitem__(0, "op2")),
            ("measure", lambda m: m["measure"].__setitem__("vn", "x2")),
            ("klt_sim", lambda m: m["klt_sim"]["measurements"][0].__setitem__("expr", "n.tot*2")),
        )
        for field, edit in edits:
            with self.subTest(field=field):
                manifest = json.loads(json.dumps(STEPS_MANIFEST))
                edit(manifest)
                tb = make_tb(self.root, manifest)
                with self.assertRaisesRegex(batch.NotExportable, "stale"):
                    batch.check_exportable(tb)

    def test_key_order_and_whitespace_only_edits_do_not_change_the_digest(self):
        reordered = json.loads(json.dumps(STEPS_MANIFEST, sort_keys=True))
        self.assertEqual(
            batch.klt_sim_pin_digest(make_tb(self.root / "a", STEPS_MANIFEST)),
            batch.klt_sim_pin_digest(make_tb(self.root / "b", reordered)),
        )
        # and the reordered file still exports: same canonical pair, same pin
        plan = batch.check_exportable(make_tb(self.root / "b", reordered))
        self.assertEqual(plan.kind, "steps")

    def test_malformed_pin_is_rejected_at_load(self):
        bad_pins = (
            "", "abc",
            STEPS_MANIFEST["klt_sim_pin"][:-1],                      # 63 chars
            STEPS_MANIFEST["klt_sim_pin"].upper(),                   # not lowercase hex
            "0" * 64 + "0",                                          # 65 chars
        )
        for bad in bad_pins:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    make_tb(self.root, {**STEPS_MANIFEST, "klt_sim_pin": bad})

    def test_a_pin_without_klt_sim_is_carried_but_ignored(self):
        tb = make_tb(self.root, {
            "analyses": ["op"],
            "measure": {"m": "v(out)"},
            "klt_sim_pin": STEPS_MANIFEST["klt_sim_pin"],
        })
        self.assertEqual(tb.klt_sim_pin, STEPS_MANIFEST["klt_sim_pin"])
        self.assertIsNone(tb.klt_sim)
        self.assertEqual(batch.check_exportable(tb).kind, "op")

    def test_every_committed_klt_sim_manifest_carries_a_current_pin(self):
        pinned = 0
        for directory in testbench.discover(SIM_DIR):
            tb = testbench.load(directory)
            if tb.klt_sim is None:
                continue
            pinned += 1
            with self.subTest(manifest=str(directory)):
                self.assertEqual(batch.check_exportable(tb).kind, "steps")
        self.assertGreater(pinned, 0, "no committed manifest carries a klt_sim block")


class ParamExpressibleTests(unittest.TestCase):
    NAMES = {"a", "b"}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_arithmetic_over_meas_results(self):
        for expr in ("(b-a)*1e9", "a*1e-3", "abs(a-b)*1e6", "max(a,b)", "1.5e3/a"):
            with self.subTest(expr=expr):
                self.assertTrue(batch.param_expressible(expr, self.NAMES))

    def test_vectors_and_unknown_names_need_expr(self):
        for expr in ("v(out)", "v(out)[0]", "i(vsup)*1e6", "c", "foo(a)", "a'b"):
            with self.subTest(expr=expr):
                self.assertFalse(batch.param_expressible(expr, self.NAMES))
        self.assertFalse(batch.param_expressible("V(a)", {"v", "a"}))

    def test_request_uses_param_cards_where_possible_and_expr_otherwise(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tb = make_tb(root, TRAN_MANIFEST)
            plan = batch.check_exportable(tb)
            request = batch.build_request(
                tb, make_pdk(root / "pdk"), plan, corners.resolve_corners(["tt"]),
                [27.0], "body.spice", 60,
            )
        by_name = {m["name"]: m for m in request["measurements"]}
        self.assertEqual(by_name["span_ns"]["spice"], ".meas tran span_ns param='(b-a)*1e9'")
        self.assertEqual(by_name["vout_end"], {"name": "vout_end", "expr": "v(out)[0]"})
        self.assertNotIn("amax", by_name)  # read straight off the 'a' card
        self.assertIn("a", by_name)

    CHAINED_MANIFEST = {
        "analyses": ["tran 200p 1.5u", "meas tran pre FIND v(h) AT=1u",
                     "meas tran post FIND v(h) AT=1.5u"],
        # `share` reads `ped_small_mv`, which the manifest declares AFTER it.
        "measure": {
            "ped_mv": "(post-pre)*1e3",
            "ped_small_mv": "(post-pre)*1e2",
            "share": "m_ped_mv/m_ped_small_mv",
            "spread_mv": "max(m_ped_mv, m_ped_small_mv)-min(m_ped_mv, m_ped_small_mv)",
            "v_end": "v(h)[0]",
        },
    }

    def _measurements(self, manifest):
        tb = make_tb(self.root, manifest)
        plan = batch.check_exportable(tb)
        request = batch.build_request(
            tb, make_pdk(self.root / "pdk"), plan, corners.resolve_corners(["tt"]),
            [27.0], "body.spice", 60,
        )
        return request["measurements"]

    def test_vector_reads_preserve_node_names_in_both_expression_sources(self):
        measurements = self._measurements({
            "analyses": ["tran 1n 1u", "meas tran sample FIND v(sample) AT=0",
                         "let phase = 2*time", "let first = V(sample)[0] + V(phase)[0]"],
            "measure": {"pre": "sample", "start": "V(sample)[0] + v(m_pre)[0]"},
        })
        by_name = {m["name"]: m for m in measurements}
        self.assertEqual(by_name["first"]["expr"], "V(sample)[0] + V(phase)[0]")
        self.assertEqual(by_name["start"]["expr"], "V(sample)[0] + v(m_pre)[0]")

    def test_bare_indexed_vector_can_share_a_derived_measurement_name(self):
        tb = testbench.load(SIM_DIR / "device-switch-charge-injection")
        tb.measure = {"nhn_f50": "(vpre_n_f50+vpost_n_f50)/2", "start": "nhn_f50[0]"}

        def export():
            member, = batch.build_supply_set(
                tb, make_pdk(self.root / "pdk"), batch.check_exportable(tb),
                corners.resolve_corners(["tt"]), [27.0], [3.3], timeout_s=60,
            )
            return {m["name"]: m for m in member.request["measurements"]}

        by_name = export()
        self.assertEqual(by_name["nhn_f50"]["spice"],
                         ".meas tran nhn_f50 param='(vpre_n_f50+vpost_n_f50)/2'")
        self.assertEqual(by_name["start"]["expr"], "nhn_f50[0]")

        # The sibling really is file-scope, even when used inside an index.
        tb.measure["start"] = "nhn_f50[m_nhn_f50]"
        with self.assertRaisesRegex(batch.NotExportable, "start.*nhn_f50"):
            export()

    def test_analysis_let_reads_the_circuit_before_manifest_aliases_exist(self):
        manifest = {
            "analyses": ["tran 1n 1u", "meas tran sample FIND v(out) AT=0",
                         "let first = m_pre[0]"],
            "measure": {"pre": "sample", "start": "first"},
        }
        by_name = {m["name"]: m for m in self._measurements(manifest)}
        self.assertEqual(by_name["first"]["expr"], "m_pre[0]")

        manifest["analyses"][-1] = "let first = m_pre[sample]"
        with self.assertRaisesRegex(batch.NotExportable, "first.*sample"):
            self._measurements(manifest)

    def test_sibling_references_use_the_exported_name_of_a_direct_alias(self):
        measurements = self._measurements({
            "analyses": ["tran 1n 1u", "meas tran vpre FIND v(out) AT=0",
                         "let first = v(out)[0]"],
            "measure": {"pre": "vpre", "scaled": "2*m_pre",
                        "start": "first", "twice_start": "2*M_START"},
        })
        by_name = {m["name"]: m for m in measurements}
        self.assertNotIn("pre", by_name)
        self.assertEqual(by_name["scaled"]["spice"], ".meas tran scaled param='2*vpre'")
        self.assertEqual(by_name["twice_start"]["expr"], "2*first")

    def test_sibling_alias_resolves_against_manifest_order(self):
        """The local deck runs `let m_x = ...` in manifest order: a reference
        to an earlier sibling sees its value, a later one still sees the
        analysis result of the same name."""
        manifest = {
            "analyses": ["tran 1n 1u", "meas tran m_pre FIND v(out) AT=0",
                         "meas tran vpre FIND v(out) AT=1n"],
            "measure": {"before": "2*m_pre", "pre": "vpre", "after": "2*m_pre"},
        }
        by_name = {m["name"]: m for m in self._measurements(manifest)}
        self.assertEqual(by_name["before"]["spice"], ".meas tran before param='2*m_pre'")
        self.assertEqual(by_name["after"]["spice"], ".meas tran after param='2*vpre'")

    def _export_and_convert(self, manifest, reported):
        tb = make_tb(self.root, manifest)
        plan = batch.check_exportable(tb)
        request = batch.build_request(
            tb, make_pdk(self.root / "pdk"), plan, corners.resolve_corners(["tt"]),
            [27.0], "body.spice", 60,
        )
        art = self.root / "art"
        art.mkdir(parents=True, exist_ok=True)
        (art / "ngspice.log").write_text("ok\n")
        (art / "corner.cir").write_text("* deck\n")
        points = corners.build_grid(corners.resolve_corners(["tt"]), [27.0], [3.3])
        outs = outcomes([
            # plus the stop-time probe's verdict: every manifest here is a tran
            klt_corner("tt", 27, 3.3, measurements={**reported, "h_end_1": plan.stops[0][0].tstop},
                       artifacts={"log": str(art / "ngspice.log"),
                                  "deck": str(art / "corner.cir")}),
        ])
        result, = batch.to_point_results(tb, plan, points, outs, self.root / "w", self.root / "l", 60)
        return {m["name"]: m for m in request["measurements"]}, result

    def test_bare_alias_rebinds_value_and_result_lookup_in_manifest_order(self):
        base = [
            "tran 200p 1.5u",
            "meas tran vpre_n_f50 FIND v(nhn_f50) AT=0.9999u",
            "meas tran vpost_n_f50 FIND v(nhn_f50) AT=1.5u",
        ]
        measure = {
            "before": "m_pre",
            "pre": "vpre_n_f50",
            "after": "m_pre",
            "double": "2*m_after",
        }
        cases = (
            ("meas_card", "meas tran m_pre FIND v(nhn_f50) AT=0", 0.08527301, "spice"),
            ("param_let", "let m_pre = vpost_n_f50", 1.64464, "spice"),
            ("expr_let", "let m_pre = nhn_f50[0]", 0.08527301, "expr"),
        )
        for label, extra, m_pre_val, expected_form in cases:
            with self.subTest(case=label):
                by_name, result = self._export_and_convert(
                    {"analyses": [*base, extra], "measure": measure},
                    {"vpre_n_f50": 1.65, "vpost_n_f50": 1.64464,
                     "m_pre": m_pre_val, "double": 3.3},
                )
                self.assertIn(expected_form, by_name["m_pre"])
                self.assertEqual(by_name["double"]["spice"],
                                 ".meas tran double param='2*vpre_n_f50'")
                self.assertNotIn("before", by_name)
                self.assertNotIn("pre", by_name)
                self.assertNotIn("after", by_name)
                self.assertEqual(result.status, "ok")
                self.assertEqual(
                    result.measurements,
                    {"before": m_pre_val, "pre": 1.65, "after": 1.65, "double": 3.3},
                )

    def test_control_sibling_shadowing_file_scope_card_moves_later_reads_to_expr_scope(self):
        by_name, result = self._export_and_convert(
            {
                "analyses": [
                    "tran 200p 1.5u",
                    "meas tran vpre_n_f50 FIND v(nhn_f50) AT=0.9999u",
                    "meas tran m_pre FIND v(nhn_f50) AT=0",
                ],
                "measure": {"pre": "nhn_f50[0]", "after": "2*m_pre"},
            },
            {"vpre_n_f50": 1.65, "m_pre": 0.08527301,
             "pre": 0.085273009941, "after": 0.17054601988},
        )
        self.assertEqual(by_name["pre"], {"name": "pre", "expr": "nhn_f50[0]"})
        self.assertEqual(by_name["after"], {"name": "after", "expr": "2*pre"})
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.measurements, {"pre": 0.085273009941, "after": 0.17054601988})

    def test_ambiguous_case_or_control_vector_clobber_is_refused(self):
        tb = make_tb(self.root, {
            "analyses": ["tran 1n 1u", "meas tran a FIND v(out) AT=0"],
            "measure": {"pre": "a"},
        })
        tb.measure = {"pre": "a", "PRE": "2*a"}
        with self.assertRaisesRegex(batch.NotExportable, "duplicate measurement"):
            batch.check_exportable(tb)
        with self.assertRaisesRegex(batch.NotExportable, "start.*nhn_f50"):
            self._measurements({
                "analyses": ["tran 1n 1u"],
                "measure": {"nhn_f50": "2*nhn_f50[0]", "start": "nhn_f50[0]"},
            })

    def test_forward_or_self_sibling_reference_without_a_binding_is_refused(self):
        manifest = {
            "analyses": ["tran 1n 1u", "meas tran vpre FIND v(out) AT=0",
                         "meas tran vpost FIND v(out) AT=1n"],
            "measure": {"scaled": "2*m_pre", "pre": "(vpre+vpost)/2"},
        }
        with self.assertRaisesRegex(batch.NotExportable, "scaled.*m_pre"):
            self._measurements(manifest)
        manifest["measure"] = {"selfref": "2*m_selfref"}
        with self.assertRaisesRegex(batch.NotExportable, "selfref.*m_selfref"):
            self._measurements(manifest)

    def test_a_derived_measurement_over_param_cards_is_itself_a_param_card(self):
        """device-switch-charge-injection on the fleet (PR #1005): the spreads
        went out as `expr`s over file-scope `.meas ... param` results, which a
        control-block `let` cannot see, so every point "produced no value"
        (klayout-tools#7659). A chain of file-scope results stays file-scope."""
        measurements = self._measurements(self.CHAINED_MANIFEST)
        by_name = {m["name"]: m for m in measurements}
        for name in ("ped_mv", "ped_small_mv", "share", "spread_mv"):
            with self.subTest(measurement=name):
                self.assertIn("spice", by_name[name], by_name[name])
                self.assertNotIn("expr", by_name[name])
        self.assertEqual(by_name["spread_mv"]["spice"],
                         ".meas tran spread_mv param='max(ped_mv, ped_small_mv)"
                         "-min(ped_mv, ped_small_mv)'")

    def test_a_card_never_reads_a_name_declared_later_in_the_manifest(self):
        """Dependency order, not manifest order: ngspice evaluates the cards
        as written, so a dependent card must follow the cards it reads."""
        measurements = self._measurements(self.CHAINED_MANIFEST)
        plain = [m for m in measurements if "param='" not in m.get("spice", "")]
        seen = {m["name"].lower() for m in plain}  # the analysis's own cards come first
        for entry in measurements:
            if "param='" not in entry.get("spice", ""):
                continue  # the analysis's own FIND/MAX cards read vectors, not results
            expr = entry["spice"].split("param='", 1)[1].rstrip("'")
            refs = {i.lower() for i in batch._IDENT_RE.findall(batch._NUMBER_RE.sub("0", expr))}
            refs -= batch._PARAM_FUNCS
            self.assertFalse(refs - seen, f"{entry['name']} reads {refs - seen} too early")
            seen.add(entry["name"].lower())

    def test_an_expr_over_a_file_scope_result_is_refused_before_the_fleet_round_trip(self):
        """An `expr` cannot read a `.meas` result on any backend, so a chain
        that mixes the two scopes is refused here, naming both ends, instead
        of coming back from the fleet as 45 error points."""
        tb = make_tb(self.root, {
            "analyses": ["tran 1n 1u", "meas tran a MAX v(out)"],
            "measure": {"x": "a*2", "y": "v(out)[0]+m_x", "z": "v(y)*2"},
        })
        with self.assertRaisesRegex(batch.NotExportable, "y.*x") as ctx:
            batch.build_request(
                tb, make_pdk(self.root / "pdk"), batch.check_exportable(tb),
                corners.resolve_corners(["tt"]), [27.0], "body.spice", 60,
            )
        # `y` is an expr, so `z` reading it is the allowed expr -> expr chain.
        self.assertNotIn("'z'", str(ctx.exception))

    def test_committed_charge_injection_spreads_are_param_cards(self):
        tb = testbench.load(SIM_DIR / "device-switch-charge-injection")
        plan = batch.check_exportable(tb)
        request = batch.build_request(
            tb, make_pdk(self.root / "pdk"), plan,
            corners.resolve_corners(["tt"]), [27.0], "body.spice", 60,
        )
        by_name = {m["name"]: m for m in request["measurements"]}
        # one stop-time probe rides along after the manifest's (issue #1291)
        cards = sum(line.split()[0].lower() == "meas" for line in tb.analysis_lines if line.split())
        self.assertEqual(len(plan.measurements), cards + len(tb.measure))
        self.assertEqual(len(by_name), len(plan.measurements) + 1)
        for name in tb.measure:
            with self.subTest(measurement=name):
                self.assertIn("param='", by_name[name]["spice"], by_name[name])

    def test_every_committed_corner_exportable_manifest_builds_a_request(self):
        """No committed manifest trips the mixed-scope refusal."""
        built = 0
        for directory in testbench.discover(SIM_DIR):
            tb = testbench.load(directory)
            try:
                plan = batch.check_exportable(tb)
                batch._fragment_text(tb)
            except batch.NotExportable:
                continue  # a deck the corner engine cannot express: refused, as before
            if plan.steps is not None:
                continue
            with self.subTest(manifest=str(directory)):
                batch.build_request(
                    tb, make_pdk(self.root / "pdk" / directory.name), plan,
                    corners.resolve_corners(["tt"]), [27.0], "body.spice", 60,
                )
            built += 1
        self.assertGreater(built, 20)


class RequestShapeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.pdk = make_pdk(self.root / "pdk")
        self.tb = make_tb(self.root, TRAN_MANIFEST)
        self.plan = batch.check_exportable(self.tb)

    def _request(self, **kw):
        cl = corners.resolve_corners(["mos"])
        args = dict(netlist_name="body.spice", timeout_s=900)
        args.update(kw)
        return batch.build_request(
            self.tb, self.pdk, self.plan, cl, [-40.0, 27.0, 125.0], **args
        )

    def _set(self, supplies=(2.97, 3.3, 3.63), **kw):
        return batch.build_supply_set(
            self.tb, self.pdk, self.plan, corners.resolve_corners(["mos"]),
            [-40.0, 27.0, 125.0], list(supplies), timeout_s=900, **kw
        )

    def test_grid_axes_match_the_local_grid(self):
        request = self._request()
        process = request["corners"]["process"]
        self.assertEqual([p["name"] for p in process], ["tt", "ff", "ss", "fs", "sf"])
        self.assertEqual(process[1]["sections"], list(corners.CORNERS["ff"].sections))
        self.assertEqual(request["corners"]["temperature_c"], [-40.0, 27.0, 125.0])

    def test_one_request_per_supply_and_no_supply_v_axis(self):
        """Issue #505: vdd_val is a .param; klt's supply_v can only alter a source."""
        members = self._set()
        self.assertEqual([m.supply_v for m in members], [2.97, 3.3, 3.63])
        stems = [m.stem for m in members]
        self.assertEqual(len(set(stems)), 3)
        for member in members:
            with self.subTest(supply=member.supply_v):
                self.assertNotIn("supply_v", member.request["corners"])
                self.assertNotIn("supply_v", json.dumps(member.request))
                self.assertEqual(member.request["netlist"], member.body_name)
                self.assertNotIn(".", member.stem)  # --batch-set names out dirs by stem
        # 3 requests x (5 process x 3 temperatures) == the local factorial grid.
        self.assertEqual(
            sum(len(m.request["corners"]["process"]) * len(m.request["corners"]["temperature_c"])
                for m in members),
            len(corners.build_grid(corners.resolve_corners(["mos"]), [-40, 27, 125], [2.97, 3.3, 3.63])),
        )

    def test_each_body_binds_vdd_val_to_its_own_supply(self):
        """Every supply-derived quantity (rails, clocks, vref, thresholds) reads the .param."""
        for member in self._set():
            with self.subTest(supply=member.supply_v):
                params = [ln for ln in member.body.splitlines() if ln.startswith(".param vdd_val=")]
                self.assertEqual(params, [f".param vdd_val={member.supply_v!r}"])
                self.assertIn(".param vdd_nom=3.3", member.body)
                self.assertIn("v1 out 0 dc {vdd_val}", member.body)

    def test_single_supply_is_one_request_and_repeats_collapse(self):
        self.assertEqual(len(self._set(supplies=[3.3])), 1)
        self.assertEqual([m.supply_v for m in self._set(supplies=[3.3, 3.3000000001])], [3.3])

    def test_set_members_share_everything_but_the_body(self):
        a, b, _ = self._set(num_threads=1, save_vectors=["v(out)"], batch={"runner_version_check": "warn"})
        strip = lambda r: {k: v for k, v in r.items() if k != "netlist"}  # noqa: E731
        self.assertEqual(strip(a.request), strip(b.request))
        self.assertEqual(a.request["options"]["save_mode"], "netlist")
        self.assertEqual(a.request["batch"], {"runner_version_check": "warn"})

    def test_the_plan_is_resolved_once_and_copied_into_every_supply_request(self):
        """Issue #1447: preflight resolves the manifest once and keeps both of
        the resolver's outputs on the plan; the per-supply builder copies the
        resolved entries instead of walking the same ordering and scope logic
        again for every supply."""
        with mock.patch.object(batch, "_resolve_measurements",
                               wraps=batch._resolve_measurements) as resolve:
            plan = batch.check_exportable(self.tb)
            members = self._set()
        self.assertEqual(resolve.call_count, 1)
        self.assertEqual(plan, self.plan)
        emitted = [{"name": "h_end_1", "expr": runner.final_time_expr()}, *plan.measurements]
        for member in members:
            with self.subTest(supply=member.supply_v):
                self.assertEqual(member.request["measurements"], emitted)

    def test_each_supply_request_owns_its_measurement_entries(self):
        """The supplies of one set share the plan, so each request is handed
        its own list of its own entry dicts: an edit to one request's list or
        entries reaches neither its siblings nor the plan (issue #1447)."""
        first, second, third = self._set()
        expected = [dict(m) for m in second.request["measurements"]]
        first.request["measurements"].append({"name": "extra", "expr": "1"})
        first.request["measurements"][1]["spice"] = ".meas tran a MAX v(out) FROM=9u"
        for other in (second, third):
            with self.subTest(supply=other.supply_v):
                self.assertEqual(other.request["measurements"], expected)
        self.assertEqual(self.plan.measurements[0]["spice"], ".meas tran a MAX v(out) FROM=0.1u")

    def test_a_request_emits_the_plan_that_was_validated(self):
        """The entries a request emits were resolved beside the names its
        report is scored by, so the two cannot disagree -- a manifest edited
        after preflight does not reach a request unvalidated (issue #1447)."""
        self.tb.measure["span_ns"] = "(b-a)*1e6"
        span = {m["name"]: m for m in self._request()["measurements"]}["span_ns"]
        self.assertEqual(span, {"name": "span_ns", "spice": ".meas tran span_ns param='(b-a)*1e9'"})

    def test_the_requests_name_the_variant_only_never_an_install_root(self):
        """Issue #1343: the install the harness selected reaches klt through
        the child's ``PDK_ROOT``; the request stays portable and names the
        variant alone, because batch forwards ``models.pdk_root`` to a runner
        where this host's path does not exist."""
        for member in self._set():
            with self.subTest(supply=member.supply_v):
                text = batch.request_text(member.request)
                self.assertEqual(member.request["models"],
                                 {"pdk": self.pdk.variant, "lib": batch.MODEL_LIB_REL})
                self.assertNotIn("pdk_root", text)
                for host_path in (str(self.pdk.path.parent), str(self.pdk.path)):
                    self.assertNotIn(host_path, text)

    def test_per_point_timeout_is_the_timeout_flag(self):
        self.assertEqual(self._request(timeout_s=3000)["options"]["timeout_s"], 3000)

    def test_artifacts_are_kept_for_the_raw_log_and_the_abort_scan(self):
        self.assertTrue(self._request()["options"]["keep_artifacts"])

    def test_models_are_resolved_by_pdk_variant_on_the_runner(self):
        request = self._request()
        self.assertEqual(request["models"]["pdk"], "gf180mcuD")
        self.assertEqual(request["models"]["lib"], batch.MODEL_LIB_REL)

    def test_threads_and_save_list_are_opt_in(self):
        base = self._request()
        self.assertNotIn("save_mode", base["options"])
        self.assertEqual(base["options"]["ngspice_init"], ["set numdgt=10"])
        tuned = self._request(num_threads=1, save_measured=True)
        self.assertIn("set num_threads=1", tuned["options"]["ngspice_init"])
        self.assertEqual(tuned["options"]["save_mode"], "netlist")

    def test_version_check_override_rides_in_the_batch_block(self):
        request = self._request(batch={"runner_version_check": "warn"})
        self.assertEqual(request["batch"], {"runner_version_check": "warn"})

    def test_batch_block_is_absent_when_every_knob_is_default(self):
        """No ``batch`` key at all, so klt resolves every setting from the fleet."""
        self.assertIsNone(batch.batch_block())
        self.assertNotIn("batch", self._request(batch=batch.batch_block()))

    def test_batch_block_carries_only_the_knobs_that_were_asked_for(self):
        self.assertEqual(batch.batch_block(max_units_per_job=5),
                         {"max_units_per_job": 5})
        self.assertEqual(batch.batch_block(max_concurrent_jobs=3),
                         {"max_concurrent_jobs": 3})
        self.assertEqual(
            batch.batch_block("warn", max_units_per_job=5, max_concurrent_jobs=3),
            {"runner_version_check": "warn",
             "max_units_per_job": 5, "max_concurrent_jobs": 3},
        )

    def test_job_split_knobs_reach_every_member_of_the_supply_set(self):
        """The ceiling knob has to be on each per-supply request, not the set."""
        block = batch.batch_block(max_units_per_job=5, max_concurrent_jobs=3)
        for member in self._set(batch=block):
            with self.subTest(supply=member.supply_v):
                self.assertEqual(member.request["batch"], block)

    def test_pool_options_write_only_what_was_asked_for(self):
        """Issue #1445: the pool bound is ``options.max_workers`` /
        ``options.mem_per_worker_mb``, and neither key exists unless asked."""
        self.assertIsNone(batch.pool_options())
        self.assertEqual(batch.pool_options(max_workers=4), {"max_workers": 4})
        self.assertEqual(batch.pool_options(mem_per_worker_mb=3072.0),
                         {"mem_per_worker_mb": 3072.0})
        self.assertEqual(batch.pool_options(max_workers=4, mem_per_worker_mb=3072.0),
                         {"max_workers": 4, "mem_per_worker_mb": 3072.0})

    def test_an_unset_pool_bound_leaves_the_request_unchanged(self):
        """With the option unset the generated request is what it was before
        issue #1445: no pool key anywhere, and the same document whether the
        bound is omitted or passed as ``None``."""
        base = self._request()
        self.assertEqual(base["options"], {
            "timeout_s": 900, "keep_artifacts": True, "ngspice_init": ["set numdgt=10"],
        })
        for text in (batch.request_text(base), *(batch.request_text(m.request) for m in self._set())):
            self.assertNotIn("max_workers", text)
            self.assertNotIn("mem_per_worker_mb", text)
        self.assertEqual(self._request(pool=None), base)
        self.assertEqual(self._request(pool=batch.pool_options()), base)
        self.assertEqual(
            [batch.request_text(m.request) for m in self._set(pool=None)],
            [batch.request_text(m.request) for m in self._set()],
        )

    def test_the_pool_bound_reaches_every_member_of_the_supply_set(self):
        """The bound is on each per-supply request -- the unit a
        ``--batch-set`` member and a ``--submit-only`` launch both hand klt --
        beside the options the harness always sets, never instead of them."""
        pool = batch.pool_options(max_workers=4, mem_per_worker_mb=3072.0)
        self.assertEqual(self._request(pool=pool)["options"], {
            "timeout_s": 900, "keep_artifacts": True, "ngspice_init": ["set numdgt=10"],
            "max_workers": 4, "mem_per_worker_mb": 3072.0,
        })
        for member in self._set(pool=pool):
            with self.subTest(supply=member.supply_v):
                self.assertEqual(member.request["options"]["max_workers"], 4)
                self.assertEqual(member.request["options"]["mem_per_worker_mb"], 3072.0)
                self.assertEqual(member.request["options"]["timeout_s"], 900)
        self.assertEqual(self._request(num_threads=1, save_measured=True, pool=pool)["options"], {
            "timeout_s": 900, "keep_artifacts": True,
            "ngspice_init": ["set numdgt=10", "set num_threads=1"], "save_mode": "netlist",
            "max_workers": 4, "mem_per_worker_mb": 3072.0,
        })

    def test_a_non_positive_or_non_integer_worker_count_is_refused(self):
        """Refused by the harness, before a request is built or submitted: klt
        refuses the same values, but only once ``klt sim`` is staging a job."""
        for bad in (0, -1, 2.5, 4.0, "4", True):
            with self.subTest(max_workers=bad), self.assertRaises(batch.BatchError) as refused:
                batch.pool_options(max_workers=bad)
            self.assertIn("options.max_workers must be a positive integer, got",
                          str(refused.exception))
        for bad in (0, -1, float("nan"), float("inf"), "3072", True):
            with self.subTest(mem_per_worker_mb=bad), self.assertRaises(batch.BatchError) as refused:
                batch.pool_options(mem_per_worker_mb=bad)
            self.assertIn("options.mem_per_worker_mb must be a positive number, got",
                          str(refused.exception))
        # what klt accepts: a positive integer width, a positive finite footprint
        self.assertEqual(batch.pool_options(max_workers=1, mem_per_worker_mb=0.5),
                         {"max_workers": 1, "mem_per_worker_mb": 0.5})
        self.assertEqual(batch.pool_options(max_workers=4, mem_per_worker_mb=3072),
                         {"max_workers": 4, "mem_per_worker_mb": 3072})

    def test_body_carries_the_harness_params_and_the_fragment(self):
        body = batch.build_body(self.tb, self.pdk, save_vectors=["v(out)"])
        self.assertIn(".param vdd_nom=3.3", body)
        self.assertIn(".param vdd_val=3.3", body)
        self.assertIn("design.ngspice", body)
        self.assertIn(".subckt mim_cap_2f0", body)
        self.assertIn(".save v(out)", body)
        self.assertIn("v1 out 0 dc {vdd_val}", body)
        for forbidden in (".control", ".endc", ".end\n", "\n.temp", "\n.lib "):
            self.assertNotIn(forbidden, body)


def klt_corner(process, temp, vdd, status="pass", measurements=None, diagnostics=None,
               artifacts=None, runtime=1.5):
    """A klt report corner. ``vdd`` only labels it: the per-supply requests carry
    no supply_v axis, so klt reports ``supply_v: {}`` (issue #505)."""
    return {
        "corner_id": f"{process}/{temp:g}C",
        "process": process,
        "supply_v": {},
        "temperature_c": float(temp),
        "status": status,
        "runtime_s": runtime,
        "measurements": [
            {"name": k, "value": v, "unit": None, "status": "pass", "margin": None}
            for k, v in (measurements or {}).items()
        ],
        "diagnostics": diagnostics or [],
        "artifacts": artifacts or {"log": None, "raw": None, "waveform": None, "deck": None},
        "monte_carlo": None,
    }


def reached(measurements: dict) -> dict:
    """Report the final sample for a completed 1 µs transient."""
    return {**measurements, "h_end_1": 1e-06}


def outcomes(corner_list, supply=3.3):
    """Wrap one supply's klt corners as the per-supply outcome list."""
    return [batch.SupplyOutcome(supply, f"vdd-{supply}.json", report={"corners": corner_list})]


class ThreeSupplyMatchingTests(unittest.TestCase):
    """Issue #505: results map back by (process, temp, the request's supply)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.tb = make_tb(self.root, {
            "analyses": ["tran 5n 1u", "meas tran a MAX v(out)"],
            "measure": {"amax": "a"},
        })
        self.plan = batch.check_exportable(self.tb)
        self.supplies = corners.supply_points(3.3, 0.1)
        self.points = corners.build_grid(corners.resolve_corners(["tt", "ss"]), [27.0], self.supplies)

    def _supply_outcome(self, vdd, status="pass"):
        # Value = the supply, so a mis-mapping is visible in the result.
        return batch.SupplyOutcome(vdd, f"vdd-{vdd}.json", report={"status": status, "corners": [
            klt_corner(p, 27, vdd, measurements=reached({"a": vdd}),
                       artifacts=make_artifacts(self.root, f"{p}{vdd}"))
            for p in ("ss", "tt")
        ]})

    def _convert(self, outs):
        return batch.to_point_results(
            self.tb, self.plan, self.points, outs, self.root / "w", self.root / "l", 60
        )

    def test_each_point_reads_the_report_of_its_own_supply(self):
        # Reports arrive in a different order than the grid.
        res = self._convert([self._supply_outcome(v) for v in reversed(self.supplies)])
        self.assertEqual(len(res), 6)
        for r in res:
            with self.subTest(point=r.point.corner_id):
                self.assertEqual(r.status, "ok")
                self.assertEqual(r.measurements["amax"], r.point.vdd)
                self.assertIn(f"{r.point.corner.name}{r.point.vdd}",
                              (self.root / "w" / f"{r.point.corner_id}.spice").read_text())

    def test_nominal_supply_matches_despite_float_noise(self):
        outs = [self._supply_outcome(v) for v in self.supplies]
        outs[1] = self._supply_outcome(3.3000000000001)
        self.assertEqual([r.status for r in self._convert(outs)], ["ok"] * 6)

    def test_a_supply_whose_request_failed_is_error_points_not_dropped_or_ok(self):
        outs = [self._supply_outcome(v) for v in self.supplies]
        outs[2] = batch.SupplyOutcome(self.supplies[2], "vdd2.json", error="capacity: refused")
        res = self._convert(outs)
        self.assertEqual(len(res), 6)
        by_vdd = {}
        for r in res:
            by_vdd.setdefault(r.point.vdd, set()).add(r.status)
        self.assertEqual(by_vdd[self.supplies[0]], {"ok"})
        self.assertEqual(by_vdd[self.supplies[2]], {"error"})
        failed = [r for r in res if r.status == "error"]
        self.assertTrue(all("capacity: refused" in r.message for r in failed))
        self.assertTrue(all("vdd2.json" in r.message for r in failed))

    def test_a_failed_unit_inside_one_request_is_an_error_point(self):
        outs = [self._supply_outcome(v) for v in self.supplies]
        diag = {"severity": "error", "code": "ngspice_failed", "message": "exit 1"}
        outs[0].report["corners"][0] = klt_corner("ss", 27, self.supplies[0], status="error",
                                                  diagnostics=[diag])
        res = self._convert(outs)
        bad = [r for r in res if r.status != "ok"]
        self.assertEqual([(r.point.corner.name, r.point.vdd, r.status) for r in bad],
                         [("ss", self.supplies[0], "error")])


#: An inherited ``PDK_ROOT`` naming some other install -- what a dispatch host
#: may carry -- plus one unrelated variable that must reach the child as is.
CONFLICTING_PDK_ROOT = "/stale/another-install"
INHERITED_VAR = "HARNESS_TEST_INHERITED"


def conflicting_pdk_root(test):
    """Give ``test`` the inherited environment above for its duration."""
    patch = mock.patch.dict(os.environ, {"PDK_ROOT": CONFLICTING_PDK_ROOT, INHERITED_VAR: "kept"})
    patch.start()
    test.addCleanup(patch.stop)


def assert_child_env(test, env, root):
    """``env`` is the inherited environment with ``PDK_ROOT`` alone replaced by
    ``root``, as a copy; the parent's ``PDK_ROOT`` still names the other install."""
    inherited = {k: v for k, v in os.environ.items() if k != "PDK_ROOT"}
    test.assertEqual(env, {**inherited, "PDK_ROOT": str(root)})
    test.assertIsNot(env, os.environ)
    test.assertEqual(env[INHERITED_VAR], "kept")
    test.assertEqual(os.environ["PDK_ROOT"], CONFLICTING_PDK_ROOT)


class SubmitSetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        tb = make_tb(self.root, {"analyses": ["op"], "measure": {"vout": "v(out)"}})
        self.members = batch.build_supply_set(
            tb, make_pdk(self.root / "pdk"), batch.check_exportable(tb),
            corners.resolve_corners(["tt"]), [27.0], [2.97, 3.3, 3.63], timeout_s=60,
        )

    def _write_report(self, stem, status="pass"):
        path = self.root / "out" / stem / "report.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"status": status, "corners": []}))
        return str(path)

    def _envelope(self, entries):
        return json.dumps({"schema_version": 1, "status": "error", "requests": entries})

    def _run(self, stdout, returncode=0, backend="batch", **kw):
        proc = mock.Mock(stdout=stdout, stderr="", returncode=returncode)
        with mock.patch.object(batch, "klt_available", return_value=["klt"]), \
                mock.patch.object(batch.subprocess, "run", return_value=proc) as run, \
                mock.patch.object(runner, "run_grid", side_effect=AssertionError("local")):
            got = batch.submit_set(self.members, self.root, self.root / "out", backend, **kw)
        self.launch = run
        return got, run.call_args.args[0]

    def test_one_batch_set_invocation_carries_every_supply_request(self):
        entries = [{"index": i, "status": "pass", "report": self._write_report(m.stem),
                    "error": None, "job_ids": [f"j{i}"]} for i, m in enumerate(self.members)]
        (outs, envelope), cmd = self._run(self._envelope(entries))
        self.assertEqual(cmd[:3], ["klt", "sim", "--batch-set"])
        self.assertEqual(cmd[3:6], [str(self.root / m.request_name) for m in self.members])
        self.assertNotIn("--backend", cmd)  # --batch-set is always batch
        self.assertEqual([o.supply_v for o in outs], [2.97, 3.3, 3.63])
        self.assertTrue(all(o.report is not None and o.error is None for o in outs))
        self.assertEqual(envelope["schema_version"], 1)

    def test_partial_set_failure_is_an_error_outcome_and_never_ok(self):
        entries = [
            {"index": 0, "status": "pass", "report": self._write_report(self.members[0].stem),
             "error": None},
            {"index": 1, "status": "error", "report": None,
             "error": {"message": "fleet at capacity", "code": "capacity"}},
            {"index": 2, "status": "pass", "report": self._write_report(self.members[2].stem),
             "error": None},
        ]
        (outs, _), _ = self._run(self._envelope(entries), returncode=4)
        self.assertIsNone(outs[1].report)
        self.assertEqual(outs[1].error, "capacity: fleet at capacity")
        self.assertEqual(batch._set_status(outs), "error")
        execution = batch.execution_summary(outs, self.members, "batch")
        self.assertEqual(execution["klt_status"], "error")
        self.assertEqual(execution["requests"][1]["klt_status"], "error")
        self.assertIn("capacity", execution["requests"][1]["error"])

    def test_a_set_with_no_report_at_all_raises_and_runs_nothing_locally(self):
        entries = [{"index": i, "status": "error", "report": None,
                    "error": {"message": "rejected", "code": None}} for i in range(3)]
        with self.assertRaisesRegex(batch.BatchError, "rejected"):
            self._run(self._envelope(entries), returncode=4)
        with self.assertRaisesRegex(batch.BatchError, "no set report"):
            self._run("", returncode=1)

    def test_remote_backend_submits_each_request_explicitly(self):
        with mock.patch.object(batch, "submit", side_effect=[
            ({"status": "pass", "corners": []}, ""), batch.BatchError("boom"),
            ({"status": "pass", "corners": []}, ""),
        ]) as sub:
            outs, envelope = batch.submit_set(self.members, self.root, self.root / "out", "remote")
        self.assertIsNone(envelope)
        self.assertEqual([c.args[2] for c in sub.call_args_list], ["remote"] * 3)
        self.assertEqual(outs[1].error, "boom")

    def test_in_flight_and_capacity_retries_bound_what_the_set_occupies(self):
        entries = [{"index": i, "status": "pass", "report": self._write_report(m.stem),
                    "error": None} for i, m in enumerate(self.members)]
        proc = mock.Mock(stdout=self._envelope(entries), stderr="", returncode=0)
        with mock.patch.object(batch, "klt_available", return_value=["klt"]), \
                mock.patch.object(batch.subprocess, "run", return_value=proc) as run, \
                mock.patch.object(runner, "run_grid", side_effect=AssertionError("local")):
            batch.submit_set(self.members, self.root, self.root / "out", "batch",
                             max_in_flight=1, capacity_retries=2)
        cmd = run.call_args.args[0]
        self.assertEqual(cmd[-4:], ["--max-in-flight", "1", "--capacity-retries", "2"])

    def test_capacity_retries_is_only_passed_when_asked_for(self):
        entries = [{"index": i, "status": "pass", "report": self._write_report(m.stem),
                    "error": None} for i, m in enumerate(self.members)]
        _, cmd = self._run(self._envelope(entries))
        self.assertNotIn("--capacity-retries", cmd)

    def test_capacity_retries_rides_on_the_batch_set_invocation(self):
        entries = [{"index": i, "status": "pass", "report": self._write_report(m.stem),
                    "error": None} for i, m in enumerate(self.members)]
        proc = mock.Mock(stdout=self._envelope(entries), stderr="", returncode=0)
        with mock.patch.object(batch, "klt_available", return_value=["klt"]), \
                mock.patch.object(batch.subprocess, "run", return_value=proc) as run, \
                mock.patch.object(runner, "run_grid", side_effect=AssertionError("local")):
            batch.submit_set(self.members, self.root, self.root / "out", "batch",
                             capacity_retries=2)
        cmd = run.call_args.args[0]
        self.assertEqual(cmd[-2:], ["--capacity-retries", "2"])
        self.assertIn("--wait-for-capacity", cmd)

    def test_set_refuses_an_implicit_backend(self):
        with self.assertRaises(batch.BatchError):
            batch.submit_set(self.members, self.root, self.root / "out", "")

    def test_the_set_is_launched_with_the_selected_install_root_in_pdk_root(self):
        """Issue #1343: klt stamps the client PDK from ``$PDK_ROOT``, so the
        launch carries the root the harness selected -- not the inherited one."""
        conflicting_pdk_root(self)
        entries = [{"index": i, "status": "pass", "report": self._write_report(m.stem),
                    "error": None} for i, m in enumerate(self.members)]
        _, cmd = self._run(self._envelope(entries), pdk_root=self.root / "pdk")
        self.assertNotIn("--pdk-root", cmd)  # the root rides in the environment, never the argv
        assert_child_env(self, self.launch.call_args.kwargs.get("env"), self.root / "pdk")

    def test_without_a_selected_root_the_set_inherits_the_environment_as_is(self):
        entries = [{"index": i, "status": "pass", "report": self._write_report(m.stem),
                    "error": None} for i, m in enumerate(self.members)]
        self._run(self._envelope(entries))
        self.assertIsNone(self.launch.call_args.kwargs.get("env"))

    def test_the_remote_backend_launches_each_request_with_the_selected_install_root(self):
        """The ``remote`` backend goes through ``submit`` per member rather
        than the ``--batch-set`` launch; its children get the same overlay."""
        conflicting_pdk_root(self)
        proc = mock.Mock(stdout=json.dumps({"status": "pass", "corners": []}), stderr="",
                         returncode=0)
        with mock.patch.object(batch, "klt_available", return_value=["klt"]), \
                mock.patch.object(batch.subprocess, "run", return_value=proc) as run, \
                mock.patch.object(runner, "run_grid", side_effect=AssertionError("local")):
            outs, envelope = batch.submit_set(self.members, self.root, self.root / "out", "remote",
                                              pdk_root=self.root / "pdk")
        self.assertIsNone(envelope)
        self.assertTrue(all(o.report is not None and o.error is None for o in outs))
        self.assertEqual(run.call_count, len(self.members))
        for call, member in zip(run.call_args_list, self.members):
            cmd = call.args[0]
            self.assertEqual(cmd[:3], ["klt", "sim", str(self.root / member.request_name)])
            self.assertEqual(cmd[cmd.index("--backend") + 1], "remote")
            self.assertEqual(cmd[cmd.index("--wait-for-capacity") + 1], str(batch.CAPACITY_WAIT_S))
            self.assertNotIn("--pdk-root", cmd)
            assert_child_env(self, call.kwargs.get("env"), self.root / "pdk")


#: A manifest the corner engine cannot express (a seeded control-script
#: loop, as sim/device-mismatch-mc carries) that opts into deck transport.
DECK_MANIFEST = {
    "analyses": ["setseed 20260731", "let n = 0", "dowhile n < 3", "  reset", "  op",
                 "  let n = n + 1", "end"],
    "measure": {"n": "n", "vout_mv": "v(out)[0]*1e3"},
    "klt_decks": True,
}


def deck_unit(outdir: Path, unit_id: str, deck_text: str, stdout: str, stderr: str = "",
              status: str = "pass", exit_code=0, deck_sha256: str | None = None,
              inputs: dict | None = None, timed_out: bool = False):
    """Write one deck-transport unit the way klt collects it -- streams, the
    worker's ``unit.json`` (when ``inputs`` is given: staged name -> sha256)
    -- and return its ``units[]`` entry."""
    unit_dir = outdir / unit_id
    unit_dir.mkdir(parents=True, exist_ok=True)
    (unit_dir / "stdout.bin").write_text(stdout)
    (unit_dir / "stderr.bin").write_text(stderr)
    digest = deck_sha256 or hashlib.sha256(deck_text.encode()).hexdigest()
    if inputs is not None:
        (unit_dir / "unit.json").write_text(json.dumps({
            "record_version": 1,
            "key": {"deck_sha256": digest, "inputs": inputs},
        }))
    return {
        "id": unit_id, "status": status, "exit_code": exit_code, "timed_out": timed_out,
        "duration_s": 1.25, "engine_version": "46", "deck": f"{unit_id}.spice",
        "deck_sha256": digest,
        "stdout": f"{unit_id}/stdout.bin", "stderr": f"{unit_id}/stderr.bin",
        "outputs": [], "missing_outputs": [], "diagnostics": [],
    }


@contextlib.contextmanager
def counted_log_writes():
    """Count the ``Path.write_text`` calls made inside the block, per
    ``*.log`` path: ``{path: writes}``. A log nothing wrote has no entry."""
    counts: dict[Path, int] = {}
    write_text = Path.write_text

    def counting(path, *args, **kwargs):
        if path.suffix == ".log":
            counts[path] = counts.get(path, 0) + 1
        return write_text(path, *args, **kwargs)

    with mock.patch.object(Path, "write_text", counting):
        yield counts


def deck_report(units, engine_version="46", remote=None):
    report = {
        "schema_version": 3, "mode": "decks", "status": "pass", "backend": "batch",
        "engine": "ngspice", "unit_count": len(units), "passed": len(units),
        "errored": 0, "timed_out": 0,
        "units": units,
        "environment": {"engine": "ngspice", "engine_version": engine_version,
                        "klt_version": "0.9.3.dev1"},
    }
    if remote is not None:
        report["environment"]["remote"] = remote
    return report


FLEET_JOB = {"provider": "aws-batch-fleet", "job_id": "klt-sim-deckjob01",
             "instance_type": "m7i.4xlarge", "availability_zone": "us-east-1a",
             "lifecycle": "spot", "state": "done",
             "runner_klt_version": "0.9.0", "client_klt_version": "0.9.3.dev1",
             "runner_compatibility": "match"}


class DeckTransportTests(unittest.TestCase):
    """``klt_decks``: the grid as a ``klt sim`` deck-list request.

    The corner engine cannot express a ``setseed`` loop, an ``alterparam`` +
    ``reset`` between analyses or a ``.param`` the harness rebinds per point.
    Deck transport does not re-express them: each PVT point's deck is the one
    ``runner.compose_deck`` renders for the local runner, run verbatim off
    host, with its model files staged beside it.
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        search_root = self.root / "synthetic-launcher-pdks"
        self.pdk = make_pdk(search_root / "gf180mcuD", source=f"search_root:{search_root}")
        # The reference structure of the real gf180mcu deck: the corner
        # library pulls device sections out of a second file by a relative,
        # quoted name, and the capacitor sections out of a third.
        ng = self.pdk.ngspice_dir
        (ng / "sm141064.ngspice").write_text(
            ".lib typical\n.lib 'sm141064.spice' nfet_03v3_t\n.endl typical\n"
            ".lib mimcap_typical\n.lib sm141064_mim.spice cap_mim_new\n.endl mimcap_typical\n")
        (ng / "sm141064.spice").write_text(
            ".include smbb000149.spice\n.lib nfet_03v3_t\n.endl nfet_03v3_t\n")
        (ng / "sm141064_mim.spice").write_text("* mim\n")
        (ng / "smbb000149.spice").write_text("* bjt\n")
        self.tb = make_tb(self.root, DECK_MANIFEST)
        self.points = corners.build_grid(corners.resolve_corners(["tt", "ss"]), [-40.0], [3.3])
        self.work = self.root / "work"
        self.logs = self.root / "logs"

    def _build(self, **kw):
        kw.setdefault("timeout_s", 60)
        return batch.build_deck_request(self.tb, self.pdk, self.points, **kw)

    def _local_deck(self, point):
        return runner.compose_deck(self.tb, self.pdk, point)

    def test_the_decks_flag_is_a_boolean_exclusive_with_klt_sim(self):
        self.assertFalse(make_tb(self.root, {"analyses": ["op"], "measure": {"m": "v(out)"}}).klt_decks)
        for bad in ("true", 1, None, "decks"):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "klt_decks"):
                make_tb(self.root, {"analyses": ["op"], "measure": {"m": "v(out)"}, "klt_decks": bad})
        with self.assertRaisesRegex(ValueError, "klt_sim"):
            make_tb(self.root, {**STEPS_MANIFEST, "klt_decks": True})

    def test_a_deck_request_is_one_local_deck_per_point(self):
        build = self._build()
        request = build.request
        self.assertEqual([d["id"] for d in request["decks"]], [p.corner_id for p in self.points])
        for banned in ("netlist", "corners", "analysis", "analysis_steps", "measurements",
                       "monte_carlo", "exclude"):
            self.assertNotIn(banned, request)
        self.assertEqual(request["engine"], "ngspice")
        self.assertEqual(request["models"], {"pdk": "gf180mcuD"})  # image selection only
        self.assertEqual(request["options"], {"timeout_s": 60})
        for entry in request["decks"]:
            self.assertEqual(entry["deck"], f"{entry['id']}.spice")
            self.assertEqual(entry["timeout_s"], 60)
        self.assertEqual(sorted(build.decks), sorted(p.corner_id for p in self.points))

    def test_each_deck_is_the_local_runners_deck_with_staged_file_refs(self):
        """Only the spelling of the three file references differs from the
        deck ``ngspice -b`` would have read on this host."""
        build = self._build()
        for point in self.points:
            with self.subTest(corner=point.corner_id):
                expected = (
                    self._local_deck(point)
                    .replace(f'"{self.pdk.design_include}"', '"pdk/design.ngspice"')
                    .replace(f'"{self.pdk.model_lib}"', '"pdk/sm141064.ngspice"')
                    .replace(f'.include "{self.tb.netlist}"', '.include "tb.spice"')
                )
                self.assertEqual(build.decks[point.corner_id], expected)
                deck = build.decks[point.corner_id]
                self.assertIn(f"pdk=gf180mcuD@{PINNED_PDK}", deck)      # revision named in the deck
                self.assertIn(f".temp {point.temp_c!r}", deck)          # the point's own PVT
                self.assertIn("setseed 20260731", deck)                  # the control script verbatim
                for path in (str(self.pdk.path), str(self.root), "$PDK_ROOT"):
                    self.assertNotIn(path, deck)

    def test_thread_and_save_flags_reach_the_deck(self):
        plain = self._build().decks[self.points[0].corner_id]
        tuned = self._build(num_threads=1).decks[self.points[0].corner_id]
        self.assertNotIn("set num_threads", plain)
        self.assertIn("set num_threads=1", tuned)

    def test_a_handed_save_list_composes_every_deck_from_it_without_a_derivation_per_deck(self):
        """Issue #1451: ``save_measured`` alone derives the list once per
        deck; with ``save_vectors`` handed in the decks are byte for byte the
        same and the manifest is not scanned. ``[]`` -- the flag on a manifest
        that reads no ``v(node)`` -- composes the unflagged decks, and a list
        handed in without the flag is not read."""
        derived = self._build(save_measured=True).decks
        for deck in derived.values():
            self.assertIn("  save v(out)", deck.splitlines())
        with mock.patch.object(runner, "measured_vectors",
                               side_effect=AssertionError("derived again")):
            handed = self._build(save_measured=True, save_vectors=["v(out)"])
            empty = self._build(save_measured=True, save_vectors=[])
            unflagged = self._build(save_vectors=["v(out)"])
        self.assertEqual(handed.decks, derived)
        self.assertEqual(empty.decks, self._build().decks)
        self.assertEqual(unflagged.decks, self._build().decks)
        with mock.patch.object(runner, "measured_vectors", wraps=runner.measured_vectors) as scan:
            self.assertEqual(self._build(save_measured=True).decks, derived)
        self.assertEqual(scan.call_count, len(self.points), "the keyword default derives per deck")

    def test_every_input_the_deck_reads_is_staged_and_listed(self):
        build = self._build()
        staged = {name: path for name, path in build.staged.items()}
        self.assertEqual(
            sorted(staged),
            sorted(["tb.spice", "pdk/design.ngspice", "pdk/sm141064.ngspice",
                    "pdk/sm141064.spice", "pdk/sm141064_mim.spice", "pdk/smbb000149.spice"]),
        )
        self.assertEqual(staged["tb.spice"], self.tb.netlist)
        self.assertEqual(staged["pdk/design.ngspice"], self.pdk.design_include)
        self.assertEqual(staged["pdk/sm141064.ngspice"], Path(self.pdk.model_lib))
        inputs = sorted(i["name"] for i in build.request["decks"][0]["inputs"])
        self.assertEqual(inputs, sorted(staged))
        for entry in build.request["decks"]:
            self.assertEqual(sorted(i["name"] for i in entry["inputs"]), inputs)

    def test_the_model_closure_is_followed_from_the_pdk_not_listed_by_name(self):
        ng = self.pdk.ngspice_dir
        (ng / "sm141064.ngspice").write_text(
            (ng / "sm141064.ngspice").read_text()
            + "* a commented reference is not one: .include 'never.spice'\n"
            "+ a continuation line is not a card either\n")
        (ng / "sm141064.spice").write_text(
            (ng / "sm141064.spice").read_text() + '.inc "nested/deep.spice"\n')
        (ng / "nested").mkdir()
        (ng / "nested" / "deep.spice").write_text("* reached through a quoted .inc\n")
        for decoy in ("sm141064_mim.ngspice", "never.spice", "unreferenced.spice"):
            (ng / decoy).write_text("* must not be staged\n")
        build = self._build()
        self.assertEqual(
            sorted(n for n in build.staged if n.startswith("pdk/")),
            ["pdk/design.ngspice", "pdk/nested/deep.spice", "pdk/sm141064.ngspice",
             "pdk/sm141064.spice", "pdk/sm141064_mim.spice", "pdk/smbb000149.spice"],
        )

    def test_a_model_reference_that_leaves_the_pdk_directory_is_refused(self):
        (self.pdk.ngspice_dir / "sm141064.ngspice").write_text(
            ".lib '../../outside.spice' typical\n")
        with self.assertRaisesRegex(batch.BatchError, "outside.spice"):
            self._build()

    def test_a_model_reference_that_resolves_nowhere_is_refused(self):
        (self.pdk.ngspice_dir / "sm141064.spice").write_text(
            (self.pdk.ngspice_dir / "sm141064.spice").read_text()
            + ".include 'missing_model.spice'\n")
        with self.assertRaisesRegex(batch.BatchError, "missing_model.spice"):
            self._build()

    def test_writing_the_request_lays_out_the_staging_tree(self):
        build = self._build()
        directory = self.work / "klt-decks"
        path = batch.write_deck_request(build, directory)
        self.assertEqual(path, directory / "decks.json")
        written = json.loads(path.read_text())
        self.assertEqual(written, build.request)
        for point in self.points:
            self.assertEqual((directory / f"{point.corner_id}.spice").read_text(),
                             build.decks[point.corner_id])
        for name, source in build.staged.items():
            self.assertEqual((directory / name).read_bytes(), source.read_bytes(), name)
        self.assertEqual(build.request_sha256, batch._sha256(batch.request_text(build.request)))

    def test_submit_calls_klt_sim_once_with_an_explicit_offhost_backend(self):
        directory = self.work / "klt-decks"
        path = batch.write_deck_request(self._build(batch={"max_units_per_job": 5}), directory)
        report = deck_report([deck_unit(self.root / "out", "x", "d", "m_n = 3\n")])
        proc = mock.Mock(stdout=json.dumps(report), stderr="", returncode=4)
        with mock.patch.object(batch, "klt_available", return_value=["klt"]), \
                mock.patch.object(batch.subprocess, "run", return_value=proc) as run:
            got = batch.submit_decks(path, self.root / "out", "batch")
        self.assertEqual(got, report)  # exit 4 still carries every unit: gate on the payload
        self.assertEqual(run.call_args.args[0], [
            "klt", "sim", str(path), "--outdir", str(self.root / "out"), "--format", "json",
            "--wait-for-capacity", str(batch.CAPACITY_WAIT_S), "--backend", "batch",
        ])
        self.assertEqual(json.loads(path.read_text())["batch"], {"max_units_per_job": 5})

    def test_the_pool_bound_rides_in_the_deck_request_options(self):
        """Issue #1445: klt applies ``options.max_workers`` /
        ``options.mem_per_worker_mb`` to a deck list's pool too, so deck
        transport carries the same bound; unset, ``options`` is unchanged."""
        pool = batch.pool_options(max_workers=4, mem_per_worker_mb=3072.0)
        request = self._build(pool=pool).request
        self.assertEqual(request["options"], {
            "timeout_s": 60, "max_workers": 4, "mem_per_worker_mb": 3072.0})
        self.assertEqual(self._build(pool=None).request["options"], {"timeout_s": 60})
        self.assertNotIn("max_workers", batch.request_text(self._build().request))

    def test_the_deck_launch_gets_the_selected_install_root_in_pdk_root(self):
        """Issue #1343: deck transport's ``klt sim`` child is told the install
        the harness staged its model files from, the same way as the set."""
        conflicting_pdk_root(self)
        path = batch.write_deck_request(self._build(), self.work / "klt-decks")
        report = deck_report([deck_unit(self.root / "out", "x", "d", "m_n = 3\n")])
        proc = mock.Mock(stdout=json.dumps(report), stderr="", returncode=0)
        with mock.patch.object(batch, "klt_available", return_value=["klt"]), \
                mock.patch.object(batch.subprocess, "run", return_value=proc) as run:
            batch.submit_decks(path, self.root / "out", "batch", pdk_root=self.pdk.path.parent)
        cmd = run.call_args.args[0]
        self.assertNotIn("--pdk-root", cmd)
        self.assertEqual(cmd[cmd.index("--backend") + 1], "batch")
        self.assertEqual(cmd[cmd.index("--wait-for-capacity") + 1], str(batch.CAPACITY_WAIT_S))
        assert_child_env(self, run.call_args.kwargs.get("env"), self.pdk.path.parent)

    def test_the_deck_request_names_the_variant_only_never_an_install_root(self):
        text = batch.request_text(self._build().request)
        self.assertEqual(json.loads(text)["models"], {"pdk": self.pdk.variant})
        self.assertNotIn("pdk_root", text)
        for host_path in (str(self.pdk.path.parent), str(self.pdk.path)):
            self.assertNotIn(host_path, text)

    def test_submit_decks_refuses_an_implicit_backend_and_a_corner_report(self):
        path = batch.write_deck_request(self._build(), self.work / "klt-decks")
        with self.assertRaises(batch.BatchError):
            batch.submit_decks(path, self.root / "out", "")
        corner = mock.Mock(stdout=json.dumps({"corners": []}), stderr="", returncode=0)
        nothing = mock.Mock(stdout="", stderr="klt: batch_no_capacity", returncode=1)
        for proc in (corner, nothing):
            with self.subTest(stdout=proc.stdout), \
                    mock.patch.object(batch, "klt_available", return_value=["klt"]), \
                    mock.patch.object(batch.subprocess, "run", return_value=proc), \
                    self.assertRaisesRegex(batch.BatchError, "nothing was simulated locally"):
                batch.submit_decks(path, self.root / "out", "batch")

    def _deck_results(self, build, units, timeout=60, outdir=None):
        """Score ``units`` the way the CLI does: one pass, returning the
        results and the attestation they were judged on. Returns
        ``(results, klt report, attestation)``."""
        report = deck_report(units)
        results, attested = batch.deck_results(self.tb, self.points, build, report,
                                               outdir or self.root / "out", self.logs, timeout)
        return results, report, attested

    def _unit(self, point, stdout, **kw):
        """A collected unit for ``point``; ``record`` True/False/dict sets the
        worker's ``unit.json`` (the true hashes, none, or a given map)."""
        build = kw.pop("build", None) or self._build()
        record = kw.pop("record", True)
        if record is True:
            kw["inputs"] = self._record(build)
        elif record is False:
            kw["inputs"] = None
        else:
            kw["inputs"] = record
        return deck_unit(self.root / "out", point.corner_id, build.decks[point.corner_id], stdout, **kw)

    @staticmethod
    def _record(build):
        return {name: batch._sha256_raw(path.read_bytes()) for name, path in build.staged.items()}

    def test_a_passing_unit_scores_from_its_streams_like_a_local_run(self):
        """stdout and stderr are concatenated exactly as ``runner.run_point``
        does, then scored by the same code."""
        build = self._build()
        tt, ss = self.points
        units = [
            self._unit(tt, "m_n = 3.0000000000e+00\n", stderr="m_vout_mv = 1.2345678901e+03\n",
                       build=build),
            self._unit(ss, "m_n = 3\nm_vout_mv = 1.1\n", build=build),
        ]
        results, _report, _attested = self._deck_results(build, units)
        self.assertEqual([r.status for r in results], ["ok", "ok"])
        self.assertEqual(results[0].measurements, {"n": 3.0, "vout_mv": 1234.5678901})
        self.assertEqual(results[0].seconds, 1.25)
        self.assertEqual(results[0].deck, "tt_-40c_3.30v.spice")
        log = self.logs / "tt_-40c_3.30v.log"
        self.assertEqual(results[0].log, log.name)
        self.assertEqual(log.read_text(), "m_n = 3.0000000000e+00\n\nm_vout_mv = 1.2345678901e+03\n")

    def test_deck_and_local_scoring_agree_on_the_same_transcript(self):
        build = self._build()
        transcript = ("No compatibility mode selected!\nm_n = 3.0\nm_vout_mv = 1.5\n"
                      "Error: measure something : out of interval\n")
        unit = self._unit(self.points[0], transcript, build=build, exit_code=1, status="error")
        remote = self._deck_results(build, [unit])[0][0]
        proc = mock.Mock(stdout=transcript, stderr="", returncode=1)
        with mock.patch.object(runner.subprocess, "run", return_value=proc):
            local = runner.run_point(self.tb, self.pdk, self.points[0], self.root / "w", timeout_s=60)
        for attr in ("status", "measurements", "missing", "message", "compat_note"):
            self.assertEqual(getattr(remote, attr), getattr(local, attr), attr)

    def test_a_timed_out_unit_is_an_error_point_stating_the_budget(self):
        build = self._build()
        unit = self._unit(self.points[0], "partial transcript\n", build=build, status="timeout",
                          timed_out=True, exit_code=None)
        results = self._deck_results(build, [unit])[0]
        self.assertEqual(results[0].status, "error")
        self.assertEqual(results[0].message, "ngspice timed out after 60s")
        log = (self.logs / "tt_-40c_3.30v.log").read_text()
        self.assertTrue(log.startswith("TIMEOUT after 60s\n"))
        self.assertIn("partial transcript", log)

    def test_a_timed_out_unit_with_no_streams_says_so_instead_of_a_stub(self):
        """The deck-transport counterpart of the corner path's no-log timeout
        (issue #879): neither engine stream came back, so the log is the
        status line plus a note that says so -- never a stub that reads as a
        transcript in the record's log column -- and the message agrees."""
        build = self._build()
        point = self.points[0]
        unit = self._unit(point, "never read", build=build, status="timeout", timed_out=True,
                          exit_code=None)
        (self.root / "out" / point.corner_id / "stdout.bin").unlink()
        results = self._deck_results(build, [unit])[0]
        self.assertEqual(results[0].status, "error")
        self.assertEqual(
            results[0].message,
            "ngspice timed out after 60s; no transcript retained: "
            "the runner returns no streams for a timed-out unit",
        )
        self.assertEqual(results[0].log, "tt_-40c_3.30v.log")
        self.assertEqual(
            (self.logs / "tt_-40c_3.30v.log").read_text(),
            "TIMEOUT after 60s\n"
            "NO TRANSCRIPT: the runner returns no streams for a timed-out unit\n",
        )

    def test_a_point_klt_reported_no_unit_for_is_an_error_not_dropped(self):
        results = self._deck_results(self._build(), [])[0]
        self.assertEqual([r.status for r in results], ["error", "error"])
        self.assertIn("no result", results[0].message)
        self.assertTrue((self.logs / results[0].log).is_file())

    def test_a_unit_that_ran_a_different_deck_is_an_error_not_a_measurement(self):
        build = self._build()
        unit = self._unit(self.points[0], "m_n = 3\nm_vout_mv = 1.5\n", build=build,
                          deck_sha256="f" * 64)
        results = self._deck_results(build, [unit])[0]
        self.assertEqual(results[0].status, "error")
        self.assertEqual(results[0].measurements, {})
        self.assertIn("f" * 64, results[0].message)
        self.assertIn(batch._sha256(build.decks[self.points[0].corner_id]), results[0].message)

    def test_a_unit_whose_worker_record_names_other_include_bytes_is_an_error(self):
        build = self._build()
        point = self.points[0]
        good = self._record(build)
        unit = self._unit(point, "m_n = 3\nm_vout_mv = 1.5\n", build=build,
                          record={**good, "pdk/sm141064.ngspice": "e" * 64})
        results = self._deck_results(build, [unit])[0]
        self.assertEqual(results[0].status, "error")
        self.assertIn("pdk/sm141064.ngspice", results[0].message)

    def test_a_unit_with_no_transcript_is_an_error_naming_the_diagnostic(self):
        build = self._build()
        point = self.points[0]
        unit = self._unit(point, "never read", build=build, status="error", exit_code=None)
        (self.root / "out" / point.corner_id / "stdout.bin").unlink()
        unit["diagnostics"] = [{"severity": "error", "code": "engine_not_found",
                                "message": "ngspice: not found"}]
        results = self._deck_results(build, [unit])[0]
        self.assertEqual(results[0].status, "error")
        self.assertIn("engine_not_found", results[0].message)
        self.assertIn("no transcript", results[0].message)

    def test_a_truncated_analysis_is_failed_even_if_every_value_parsed(self):
        build = self._build()
        unit = self._unit(self.points[0], "m_n = 3\nm_vout_mv = 1.5\n"
                          "doAnalyses: TRAN:  Timestep too small; time = 1.4e-06\n"
                          "tran simulation(s) aborted\n", build=build)
        results = self._deck_results(build, [unit])[0]
        self.assertEqual(results[0].status, "failed")
        self.assertIn("truncated data", results[0].message)

    def test_a_unit_that_never_launched_the_engine_is_an_error(self):
        build = self._build()
        unit = self._unit(self.points[0], "", build=build, status="error", exit_code=None)
        results = self._deck_results(build, [unit])[0]
        self.assertEqual(results[0].status, "error")

    def test_execution_summary_names_the_job_the_staged_models_and_the_engine(self):
        build = self._build()
        units = [self._unit(p, "m_n = 3\nm_vout_mv = 1.5\n", build=build) for p in self.points]
        results, klt_report, attested = self._deck_results(build, units)
        klt_report["environment"]["remote"] = dict(FLEET_JOB)
        execution = batch.deck_execution_summary(build, klt_report, self.pdk, "batch", attested)
        self.assertEqual(execution["transport"], "decks")
        self.assertEqual(execution["backend"], "aws-batch-fleet")
        self.assertEqual(execution["engine_version"], "46")
        self.assertEqual(execution["pdk"]["version"], f"open_pdks {PINNED_PDK}")
        staged = {s["name"]: s["sha256"] for s in execution["staged_models"]}
        self.assertEqual(staged["pdk/design.ngspice"],
                         batch._sha256_raw(self.pdk.design_include.read_bytes()))
        self.assertEqual(execution["units"], {
            "decks": 2, "reported": 2, "with_transcript": 2, "deck_sha256_match": 2,
            "worker_record": 2, "worker_record_match": 2})
        self.assertEqual([b["job_id"] for b in batch.fleet_blocks(execution["remote"])],
                         ["klt-sim-deckjob01"])
        self.assertEqual(batch.ngspice_label(klt_report),
                         "ngspice-46 (run by aws-batch-fleet, job klt-sim-deckjob01)")
        record = report_mod_record(self.tb, self.pdk, self.points, results, execution,
                                   ngspice=batch.ngspice_label(klt_report))
        md = report.render_record(record, "exp")
        self.assertNotIn(str(self.pdk.path.parent), json.dumps(record))
        self.assertNotIn(str(self.pdk.path.parent), md)
        self.assertIn("(source search_root)", md)
        self.assertIn("launcher host id: `host-5e21c9b7`", md)
        self.assertIn("install location `<outside repo>`", md)
        self.assertIn("deck transport", md)
        self.assertIn("klt-sim-deckjob01", md)
        self.assertIn(f"`open_pdks {PINNED_PDK}`", md)
        self.assertIn(staged["pdk/sm141064.ngspice"], md)
        self.assertIn("fleet image's own PDK is not read", md)
        self.assertIn("ngspice-46 (run by aws-batch-fleet, job klt-sim-deckjob01)", md)
        environment = md.split("## Environment")[1]
        for absent in ("runner PDK as reported by klt", "vdd_val=", "None"):
            self.assertNotIn(absent, environment)
        self.assertIn("deck sha256 the runner executed equals the composed one for 2", environment)

    def test_the_recorded_submission_digest_follows_deck_text_and_staged_bytes(self):
        """Issue #1371: the request document names decks and staged files but
        carries none of their bytes, so its sha256 is shared by every grid
        with the same corner ids. The record needs a digest that is not."""
        def recorded():
            build = self._build()
            units = [self._unit(p, "m_n = 3\nm_vout_mv = 1.5\n", build=build) for p in self.points]
            results, klt_report, attested = self._deck_results(build, units)
            execution = batch.deck_execution_summary(build, klt_report, self.pdk, "batch", attested)
            md = report.render_record(
                report_mod_record(self.tb, self.pdk, self.points, results, execution), "exp")
            self.assertIn(f"submission sha256 `{execution['submission_sha256']}`", md)
            self.assertIn(f"request sha256 `{execution['request_sha256']}`, which names "
                          "the decks and files but does not cover their contents", md)
            return build, execution

        base, first = recorded()
        self.assertEqual(recorded()[1]["submission_sha256"], first["submission_sha256"])

        # What the digest is, recomputed from the tree klt was handed: the
        # sha256 of its `sha256sum` listing in name order.
        tree = self.work / "klt-decks"
        batch.write_deck_request(base, tree)
        names = sorted(p.relative_to(tree).as_posix() for p in tree.rglob("*") if p.is_file())
        listing = "".join(f"{batch._sha256_raw((tree / n).read_bytes())}  {n}\n" for n in names)
        self.assertEqual(first["submission_sha256"], batch._sha256(listing))

        def other_deck_text():
            self.tb = make_tb(self.root, {
                **DECK_MANIFEST, "analyses": ["setseed 1", *DECK_MANIFEST["analyses"][1:]]})

        def other_netlist():
            self.tb.netlist.write_text(self.tb.netlist.read_text() + "* other testbench\n")

        def other_model():
            model = self.pdk.ngspice_dir / "smbb000149.spice"
            model.write_text(model.read_text() + "* other model\n")

        seen = {first["submission_sha256"]}
        for change, new_decks in ((other_deck_text, True), (other_netlist, False), (other_model, False)):
            with self.subTest(change=change.__name__):
                before = self._build().decks
                change()
                build, execution = recorded()
                self.assertEqual(list(build.decks), list(base.decks))  # same corner ids
                self.assertEqual(build.decks != before, new_decks)
                self.assertEqual(execution["request_sha256"], first["request_sha256"])
                self.assertNotIn(execution["submission_sha256"], seen)
                seen.add(execution["submission_sha256"])

    def test_the_engine_pin_is_checked_on_what_the_fleet_reported(self):
        """The PDK is the launcher's own bytes, pin-checked before the run, so
        only the engine can differ from what was checked on this host."""
        self.assertEqual(batch.deck_toolchain_drifts(deck_report([], engine_version="46"), PINS), [])
        old = deck_report([], engine_version="42")
        self.assertEqual([d.tool for d in batch.deck_toolchain_drifts(old, PINS)], ["ngspice"])
        silent = deck_report([], engine_version="")
        self.assertEqual([d.tool for d in batch.deck_toolchain_drifts(silent, PINS)], ["ngspice"])

    def test_only_scored_units_supply_the_engine_identity_including_failed_scores(self):
        build = self._build()
        units = [self._unit(self.points[0], "", build=build, record=False),
                 self._unit(self.points[1], "m_n = 3\n", build=build)]
        units[0]["engine_version"] = "42"
        results, klt_report, attested = self._deck_results(build, units)
        klt_report["environment"]["engine_version"] = "42"
        self.assertEqual([r.status for r in results], ["error", "failed"])
        self.assertEqual(batch.deck_toolchain_drifts(klt_report, PINS, results), [])
        execution = batch.deck_execution_summary(
            build, klt_report, self.pdk, "batch", attested, results)
        self.assertEqual(execution["engine_version"], "46")
        del units[1]["engine_version"]
        drift, = batch.deck_toolchain_drifts(klt_report, PINS, results)
        self.assertEqual(drift.found, "unknown")
        self.assertIn(self.points[1].corner_id, drift.detail)

    def test_missing_or_invalid_worker_evidence_prevents_scoring_only_its_point(self):
        build = self._build()
        transcript = "m_n = 3\nm_vout_mv = 1.5\n"
        units = [self._unit(p, transcript, build=build) for p in self.points]
        path = self.root / "out" / units[0]["id"] / "unit.json"
        key = json.loads(path.read_text())["key"]
        staged = dict(key["inputs"])
        fragment = staged.pop("tb.spice")
        # klt can place file hashes in either part of its worker key.
        key.update(inputs=staged, includes={"tb.spice": fragment})
        path.write_text(json.dumps({"key": key}))
        self.assertEqual([r.status for r in self._deck_results(build, units)[0]], ["ok", "ok"])
        for case, contents, diagnostic in (
            ("absent file", None, "unit.json"),
            ("invalid JSON", "{", "unit.json"),
            ("absent key", "{}", "unit.json"),
            ("missing deck hash", {"inputs": self._record(build)}, "deck_sha256"),
            ("wrong deck hash", dict(key, deck_sha256="0" * 64), "deck_sha256"),
            ("malformed inputs", dict(key, inputs=["tb.spice"]), "inputs"),
            ("malformed includes", dict(key, includes="tb.spice"), "includes"),
            ("missing file hash", dict(key, includes={}), "tb.spice"),
            ("conflicting file hash", dict(key, inputs={**staged, "tb.spice": "bad"}), "tb.spice"),
        ):
            with self.subTest(case=case):
                if contents is None:
                    path.unlink()
                elif isinstance(contents, str):
                    path.write_text(contents)
                else:
                    path.write_text(json.dumps({"key": contents}))
                results, klt_report, attested = self._deck_results(build, units)
                self.assertEqual([r.status for r in results], ["error", "ok"])
                self.assertEqual(results[0].measurements, {})
                self.assertIn(diagnostic, results[0].message)
                self.assertIn(transcript, (self.logs / results[0].log).read_text())
                counts = batch.deck_execution_summary(
                    build, klt_report, self.pdk, "batch", attested)["units"]
                self.assertEqual(counts["worker_record_match"], 1)

    def test_the_summary_counts_the_attestation_the_points_were_scored_on(self):
        """One attestation serves both consumers (issue #1330). Whatever
        changes under ``out/`` after it -- here a worker record and a stream
        go missing -- the summary reports the facts the points were judged
        on, never a second read that could see different bytes."""
        build = self._build()
        units = [self._unit(p, "m_n = 3\nm_vout_mv = 1.5\n", build=build) for p in self.points]
        results, klt_report, attested = self._deck_results(build, units)
        self.assertEqual([r.status for r in results], ["ok", "ok"])
        (self.root / "out" / units[0]["id"] / "unit.json").unlink()
        (self.root / "out" / units[1]["id"] / "stdout.bin").unlink()
        execution = batch.deck_execution_summary(build, klt_report, self.pdk, "batch", attested)
        self.assertEqual(execution["units"], {
            "decks": 2, "reported": 2, "with_transcript": 2, "deck_sha256_match": 2,
            "worker_record": 2, "worker_record_match": 2})
        self.assertEqual([(s["name"], s["sha256"]) for s in execution["staged_models"]],
                         list(attested.staged.items()))
        self.assertEqual(attested.staged, self._record(build))

    def test_the_scoring_pass_loads_each_transcript_and_record_once_and_hashes_staged_once(self):
        """Issue #1438: attestation was a separate pass that loaded each
        unit's streams for presence alone, then scoring loaded them again --
        and a stream that vanished in between was counted present yet scored
        missing. The scoring pass is now the only reader: one transcript load
        and one worker record per reported point, the staged inputs hashed
        once before it, and the returned attestation carries what the points
        were judged on.

        Issue #1514: it is also the only writer of each log, once. The
        launcher used to write the transcript and then hand the same text
        and path to the scorer, which writes it first thing."""
        build = self._build()
        units = [self._unit(p, "m_n = 3\nm_vout_mv = 1.5\n", build=build) for p in self.points]
        report = deck_report(units)
        (self.root / "out" / units[1]["id"] / "unit.json").unlink()
        with mock.patch.object(batch, "_unit_transcript", wraps=batch._unit_transcript) as streams, \
                mock.patch.object(batch, "_worker_record", wraps=batch._worker_record) as records, \
                mock.patch.object(batch, "_sha256_raw", wraps=batch._sha256_raw) as digests, \
                counted_log_writes() as writes:
            results, attested = batch.deck_results(
                self.tb, self.points, build, report, self.root / "out", self.logs, 60)
        self.assertEqual(streams.call_count, 2, "one transcript load per point")
        self.assertEqual(records.call_count, 2, "one worker record per point")
        self.assertEqual([c.args[0] for c in digests.call_args_list],
                         [path.read_bytes() for path in build.staged.values()], "staged, hashed once")
        self.assertEqual([r.status for r in results], ["ok", "error"])
        self.assertEqual(sorted(attested.units), sorted(p.corner_id for p in self.points))
        self.assertEqual(attested.staged, self._record(build))
        good, bad = (attested.units[p.corner_id] for p in self.points)
        self.assertEqual((good.transcript, good.deck_sha256_match, good.worker_key_present, good.worker_error),
                         (True, True, True, None))
        self.assertTrue(bad.transcript and bad.deck_sha256_match)
        self.assertEqual((bad.worker_key_present, results[1].message),
                         (False, "the worker's unit.json is missing, unreadable, or has no usable key"))
        self.assertEqual(writes, {self.logs / result.log: 1 for result in results},
                         "one write per log, scored or rejected")
        for result in results:  # the streams exist: kept whatever the checks say
            self.assertEqual((self.logs / result.log).read_text(), "m_n = 3\nm_vout_mv = 1.5\n\n")

    def test_a_log_is_written_once_by_the_scorer_or_once_by_the_launcher(self):
        """Issue #1514: a unit that reaches the scorer is filed by the scorer
        alone -- also when it scores ``failed`` -- and a unit the launcher
        rejects is filed by the launcher. Either way the log is the whole
        transcript, written once, and a unit rejected on more than one count
        still reports the first: another deck, then the worker's evidence,
        then an engine that never launched."""
        build = self._build()
        tt, ss = self.points
        good = "m_n = 3\nm_vout_mv = 1.5\n"
        other_deck, no_record = {"deck_sha256": "f" * 64}, {"record": False}
        never_ran = {"status": "error", "exit_code": None}
        ran_another = (f"the runner executed deck sha256 {'f' * 64}, not the deck the harness "
                       f"composed ({build.deck_sha256(tt.corner_id)})")
        for name, stdout, kw, status, message in (
            ("scored ok", good, {}, "ok", None),
            ("scored failed", "m_n = 3\n", {}, "failed", None),
            ("another deck", good, {**other_deck, **no_record, **never_ran}, "error", ran_another),
            ("worker evidence", good, {**no_record, **never_ran}, "error",
             "the worker's unit.json is missing, unreadable, or has no usable key"),
            ("never launched", good, never_ran, "error", "the engine never launched for this unit"),
        ):
            with self.subTest(first=name):
                for earlier in (self.root / "out", self.logs):  # no record or log from the last case
                    shutil.rmtree(earlier, ignore_errors=True)
                units = [self._unit(tt, stdout, build=build, **kw), self._unit(ss, good, build=build)]
                with counted_log_writes() as writes, \
                        mock.patch.object(runner, "score_output", wraps=runner.score_output) as scorer:
                    results = self._deck_results(build, units)[0]
                self.assertEqual([r.status for r in results], [status, "ok"])
                if message is not None:
                    self.assertEqual(results[0].message, message)
                    self.assertEqual(results[0].measurements, {})
                self.assertEqual([call.args[1] for call in scorer.call_args_list],
                                 [ss] if status == "error" else [tt, ss])
                self.assertEqual(writes, {self.logs / r.log: 1 for r in results})
                self.assertEqual([(self.logs / r.log).read_text() for r in results],
                                 [stdout + "\n", good + "\n"])

    def test_each_transcript_is_released_before_the_next_one_is_read(self):
        """Issue #1438: only one point's transcript is resident. After a
        scored, a timed-out and an evidence-error point alike, the previous
        text is dead by the time the next load starts."""

        class Text(str):  # a plain str cannot be weak-referenced
            pass

        build = self._build()
        good = "m_n = 3\nm_vout_mv = 1.5\n"
        load = batch._unit_transcript
        for name, first in (("scored", {}),
                            ("timed out", {"status": "timeout", "timed_out": True, "exit_code": None}),
                            ("evidence error", {"deck_sha256": "f" * 64})):
            with self.subTest(first=name):
                units = [self._unit(self.points[0], good, build=build, **first),
                         self._unit(self.points[1], good, build=build)]
                loaded, alive = [], []

                def tracked(outdir, unit):
                    alive.append([ref() is not None for ref in loaded])
                    text = Text(load(outdir, unit))
                    loaded.append(weakref.ref(text))
                    return text

                with mock.patch.object(batch, "_unit_transcript", tracked):
                    self._deck_results(build, units)
                self.assertEqual(alive, [[], [False]])

    def test_each_units_check_is_the_fact_its_point_was_scored_on(self):
        """A timed-out unit with partial streams and one with none: the
        attestation returned with the results states, per unit, exactly what
        its log and message say -- so the summary's transcript and
        worker-record counts agree with the points on an incomplete run."""
        build = self._build()
        tt, ss = self.points
        units = [
            self._unit(tt, "partial transcript\n", build=build, status="timeout", timed_out=True,
                       exit_code=None),
            self._unit(ss, "never read", build=build, status="error", exit_code=None),
        ]
        (self.root / "out" / ss.corner_id / "stdout.bin").unlink()
        with mock.patch.object(batch, "_unit_transcript", wraps=batch._unit_transcript) as streams, \
                mock.patch.object(batch, "_worker_record", wraps=batch._worker_record) as records:
            results, attested = batch.deck_results(
                self.tb, self.points, build, deck_report(units), self.root / "out", self.logs, 60)
        self.assertEqual(streams.call_count, 2)
        self.assertEqual(records.call_count, 1, "nothing to verify for a unit without its streams")
        timed, streamless = (attested.units[p.corner_id] for p in self.points)
        self.assertEqual(
            (timed.transcript, timed.deck_sha256_match, timed.worker_key_present, timed.worker_error),
            (True, True, True, None))
        self.assertEqual(
            (streamless.transcript, streamless.deck_sha256_match, streamless.worker_key_present),
            (False, None, False))
        self.assertIn("unit.json", streamless.worker_error)
        self.assertEqual([r.status for r in results], ["error", "error"])
        self.assertEqual(results[0].message, "ngspice timed out after 60s")
        self.assertTrue((self.logs / results[0].log).read_text().startswith(
            "TIMEOUT after 60s\npartial transcript\n"))
        self.assertIn("no transcript", results[1].message)
        self.assertTrue((self.logs / results[1].log).read_text().startswith("NO TRANSCRIPT:"))

    def test_committed_decks_manifests_are_ones_the_corner_engine_refuses(self):
        """Deck transport is for decks a corner request cannot carry. An
        exportable manifest that set the flag would bypass the corner path
        (its ``klt_sim`` pin, its smaller fleet job) for nothing."""
        flagged = []
        for directory in testbench.discover(SIM_DIR):
            tb = testbench.load(directory)
            if not tb.klt_decks:
                continue
            flagged.append(tb.experiment)
            with self.subTest(experiment=tb.experiment), self.assertRaises(batch.NotExportable):
                batch.check_exportable(tb)
                batch._fragment_text(tb)
        self.assertEqual(sorted(flagged), ["comparator-offset-gof",
                                           "comparator-offset-mc",
                                           "device-cdac-cap",
                                           "device-comparator-flicker-noise",
                                           "device-mismatch-mc"])

    def test_runner_skew_caveats_apply_to_deck_transport_too(self):
        skewed = dict(FLEET_JOB, runner_compatibility="mismatch", runner_klt_version="0.5.0")
        execution: dict = {}
        batch.apply_runner_caveats(execution, deck_report([], remote=skewed), needs_honored_options=False)
        self.assertIn("0.5.0", execution["caveats"][0])
        with self.assertRaises(batch.BatchError):
            batch.apply_runner_caveats({}, deck_report([], remote=skewed), needs_honored_options=True)
        matched: dict = {}
        batch.apply_runner_caveats(matched, deck_report([], remote=FLEET_JOB), needs_honored_options=True)
        self.assertNotIn("caveats", matched)

    # -- stop-time verification (issue #1291) --------------------------- #

    TRAN_DECK_MANIFEST = {
        "analyses": ["set autostop\ntran 5n 1u", "meas tran a MAX v(out) FROM=0.1u TO=1u"],
        "measure": {"amax": "a"},
        "klt_decks": True,
    }
    PROBE_REACHED = "h_end_1 = 1.0000000000e-06\n"
    PROBE_SHORT = "h_end_1 = 4.0000000000e-07\n"

    def _tran_build(self):
        """A one-point deck-transport build over a transient manifest."""
        tb = make_tb(self.root / "tran-deck", self.TRAN_DECK_MANIFEST)
        build = batch.build_deck_request(tb, self.pdk, self.points[:1], timeout_s=60)
        return tb, build

    def _tran_results(self, tb, build, stdout):
        point = self.points[0]
        unit = self._unit(point, stdout, build=build)
        report = deck_report([unit])
        return batch.deck_results(
            tb, self.points[:1], build, report, self.root / "out", self.logs, 60,
        )[0]

    def test_the_transported_deck_carries_the_probe_right_after_its_tran(self):
        _, build = self._tran_build()
        lines = build.decks[self.points[0].corner_id].splitlines()
        at = lines.index("  tran 5n 1u")
        self.assertEqual(
            lines[at + 1:at + 3],
            ["  let h_end_1 = time[length(time)-1]", "  print h_end_1"],
        )

    def test_a_deck_that_stopped_short_without_an_abort_line_is_failed(self):
        """THE regression (issue #1291), on deck transport: the bounded `MAX`
        parsed, no `_ABORT_RE` marker anywhere, and the transient still ended
        at 0.4 us of a declared 1 us. Only the deck's own probe says so."""
        tb, build = self._tran_build()
        results = self._tran_results(tb, build, self.PROBE_SHORT + "m_amax = 9.9e-01\n")
        self.assertEqual(results[0].status, "failed")
        self.assertIn("stopped at 4e-07", results[0].message)
        self.assertIn("short of its declared stop time 1e-06", results[0].message)
        self.assertIn("truncated data", results[0].message)
        self.assertEqual(results[0].measurements, {"amax": 0.99}, "kept as evidence, not scored")

    def test_a_transcript_that_never_printed_the_probe_is_not_trusted(self):
        """`m_amax` alone is not a finished run: with no `h_end_1` line the
        finish is unverified, and unverified is never `ok`."""
        tb, build = self._tran_build()
        results = self._tran_results(tb, build, "m_amax = 9.9e-01\n")
        self.assertEqual(results[0].status, "failed")
        self.assertIn("reported no h_end_1", results[0].message)

    def test_the_same_deck_reaching_its_stop_time_scores_alike_off_host_and_locally(self):
        """The control: the fix must not disqualify a run that finished, and
        the two paths must agree on its transcript."""
        tb, build = self._tran_build()
        transcript = self.PROBE_REACHED + "m_amax = 9.9e-01\n"
        remote = self._tran_results(tb, build, transcript)[0]
        proc = mock.Mock(stdout=transcript, stderr="", returncode=0)
        with mock.patch.object(runner.subprocess, "run", return_value=proc):
            local = runner.run_point(tb, self.pdk, self.points[0], self.root / "w", timeout_s=60)
        self.assertEqual(remote.status, "ok")
        for attr in ("status", "measurements", "missing", "message", "compat_note"):
            self.assertEqual(getattr(remote, attr), getattr(local, attr), attr)
        self.assertEqual(remote.measurements, {"amax": 0.99})


def report_mod_record(tb, pdk, points, results, execution, ngspice="ngspice-46"):
    return report.build_record(
        tb=tb, pdk=pdk, points=points, results=results, ngspice=ngspice,
        repo_root=SIM_DIR.parent, record_id="20260101-000000-abcdef0",
        started_utc="2026-01-01T00:00:00+00:00", wall_seconds=1.0,
        subset_reason="unit test", git={"commit": "c" * 40, "short": "ccccccc", "branch": "b", "dirty": False},
        allow_unswept_axes=True, execution=execution,
        env_provenance={"host_id": "host-5e21c9b7",
                        "paths": {"pdk": {"path": None, "scope": "external"}}},
    )


class ConversionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.tb = make_tb(self.root, {
            "analyses": ["tran 5n 1u", "meas tran a MAX v(out)", "meas tran b MAX v(o2)"],
            "measure": {"amax": "a", "bmax": "b"},
        })
        self.plan = batch.check_exportable(self.tb)
        self.points = corners.build_grid(corners.resolve_corners(["tt", "ss"]), [27.0], [3.3])
        self.work = self.root / "work"
        self.logs = self.root / "logs"

    def _convert(self, corner_list, timeout=300):
        return batch.to_point_results(
            self.tb, self.plan, self.points, outcomes(corner_list),
            self.work, self.logs, timeout,
        )

    def test_clean_corner_is_ok_with_values_log_and_deck(self):
        res = self._convert([
            klt_corner("tt", 27, 3.3, measurements=reached({"a": 1.5, "b": 2.5}),
                       artifacts=make_artifacts(self.root, "tt", "ngspice-46\nall fine\n")),
            klt_corner("ss", 27, 3.3, measurements=reached({"a": 1.4, "b": 2.4}),
                       artifacts=make_artifacts(self.root, "ss", "ok\n")),
        ])
        self.assertEqual([r.status for r in res], ["ok", "ok"])
        self.assertEqual(res[0].measurements, {"amax": 1.5, "bmax": 2.5})
        self.assertEqual(res[0].seconds, 1.5)
        self.assertEqual(res[0].log, "tt_27c_3.30v.log")
        self.assertIn("all fine", (self.logs / "tt_27c_3.30v.log").read_text())
        self.assertEqual((self.work / "tt_27c_3.30v.spice").read_text(), "* deck tt\n")

    def test_results_come_back_in_grid_order_whatever_klt_returned(self):
        res = self._convert([
            klt_corner("ss", 27, 3.3, measurements=reached({"a": 1, "b": 2}),
                       artifacts=make_artifacts(self.root, "ss", "x")),
            klt_corner("tt", 27, 3.3, measurements=reached({"a": 3, "b": 4}),
                       artifacts=make_artifacts(self.root, "tt", "x")),
        ])
        self.assertEqual([r.point.corner.name for r in res], ["tt", "ss"])
        self.assertEqual(res[0].measurements["amax"], 3)

    def test_timeout_is_an_error_point_that_states_the_budget(self):
        """No log artifact came back: the wording says no transcript was
        retained, and the log is a status note -- not a stub that reads as a
        transcript in the record's log column (issue #879)."""
        timeout = {"severity": "error", "code": "timeout", "message": "exceeded 300s"}
        res = self._convert([
            klt_corner("tt", 27, 3.3, status="error", diagnostics=[timeout], runtime=300.0),
            klt_corner("ss", 27, 3.3, measurements=reached({"a": 1, "b": 2}),
                       artifacts=make_artifacts(self.root, "ss", "x")),
        ], timeout=300)
        self.assertEqual(res[0].status, "error")
        self.assertEqual(
            res[0].message,
            "ngspice timed out after 300s; no transcript retained: "
            "the runner returns no log for a timed-out point",
        )
        self.assertEqual(
            (self.logs / "tt_27c_3.30v.log").read_text(),
            "TIMEOUT after 300s\n"
            "NO TRANSCRIPT: the runner returns no log for a timed-out point\n",
        )

    def test_timeout_with_a_log_artifact_keeps_the_partial_transcript(self):
        """klt's engine writes its own log (`ngspice -o`), so a timed-out
        corner still reports a `log` artifact -- measured against klt
        0.9.3.dev472: a `timeout` corner at runtime == budget carries the
        partial `ngspice.log`. Copy it; `TIMEOUT after Ns` stays the
        greppable first line, ahead of the partial transcript, and the
        message wording is unchanged from the plain-budget form."""
        timeout = {"severity": "error", "code": "timeout", "message": "exceeded 300s"}
        partial = (
            "banner\nDoing analysis at TEMP = 27\n"
            "doAnalyses: TRAN: Timestep too small; time = 1.4e-06\n"
        )
        res = self._convert([
            klt_corner("tt", 27, 3.3, status="error", diagnostics=[timeout], runtime=300.0,
                       artifacts=make_artifacts(self.root, "tt", partial)),
            klt_corner("ss", 27, 3.3, measurements=reached({"a": 1, "b": 2}),
                       artifacts=make_artifacts(self.root, "ss", "x")),
        ], timeout=300)
        self.assertEqual(res[0].status, "error", "a timed-out point is never reclassified")
        self.assertEqual(res[0].message, "ngspice timed out after 300s")
        text = (self.logs / "tt_27c_3.30v.log").read_text()
        self.assertTrue(text.startswith("TIMEOUT after 300s\n"))
        self.assertIn("Timestep too small", text)
        self.assertEqual(text[len("TIMEOUT after 300s\n"):], partial,
                         "the transcript is copied verbatim under the status line")

    def test_timeout_message_matches_the_local_runner_wording(self):
        """Same string runner.run_point writes, so the record reads alike."""
        with mock.patch.object(runner.subprocess, "run",
                               side_effect=runner.subprocess.TimeoutExpired("ngspice", 7)):
            local = runner.run_point(
                self.tb, make_pdk(self.root / "pdk"), self.points[0], self.root / "w", timeout_s=7
            )
        timeout = {"severity": "error", "code": "timeout", "message": "x"}
        remote = batch.to_point_results(
            self.tb, self.plan, self.points[:1],
            outcomes([klt_corner("tt", 27, 3.3, status="error", diagnostics=[timeout],
                                 artifacts=make_artifacts(self.root, "tt", "partial\n"))]),
            self.work, self.logs, 7,
        )[0]
        self.assertEqual((remote.status, remote.message), (local.status, local.message))

    def test_aborted_analysis_is_failed_even_if_every_value_parsed(self):
        """Issue #341, on the batch path: a truncated transient is never ok."""
        log = "doAnalyses: TRAN:  Timestep too small; time = 1.4e-06\ntran simulation(s) aborted\n"
        res = self._convert([
            klt_corner("tt", 27, 3.3, measurements=reached({"a": 1, "b": 2}),
                       artifacts=make_artifacts(self.root, "tt", log)),
            klt_corner("ss", 27, 3.3, measurements=reached({"a": 1, "b": 2}),
                       artifacts=make_artifacts(self.root, "ss", "ok")),
        ])
        self.assertEqual(res[0].status, "failed")
        self.assertIn("truncated data", res[0].message)
        self.assertEqual(res[1].status, "ok")

    def test_error_corner_without_values_reports_the_abort_line(self):
        """Issue #585: klt's generic error text must not hide ngspice's abort."""
        log = ('doAnalyses: TRAN:  Timestep too small; time = 1.4e-06, '
               'trouble with node "vvdd_gate#branch"\ntran simulation(s) aborted\n')
        diag = {"severity": "error", "code": "no_measurements", "message": "klt generic"}
        res = self._convert([
            klt_corner("tt", 27, 3.3, status="error", diagnostics=[diag],
                       artifacts=make_artifacts(self.root, "tt", log)),
            klt_corner("ss", 27, 3.3, status="error", diagnostics=[diag],
                       artifacts=make_artifacts(self.root, "ss", "plain log")),
        ])
        self.assertEqual(res[0].status, "error")
        self.assertIn("vvdd_gate#branch", res[0].message)
        self.assertNotIn("klt generic", res[0].message)
        self.assertEqual(res[1].status, "error")
        self.assertIn("klt generic", res[1].message)

    def test_error_corner_without_log_does_not_crash_the_abort_scan(self):
        res = self._convert([
            klt_corner("tt", 27, 3.3, status="error",
                       artifacts=make_artifacts(self.root, "tt", None)),
            klt_corner("ss", 27, 3.3, measurements=reached({"a": 1, "b": 2}),
                       artifacts=make_artifacts(self.root, "ss", "ok")),
        ])
        self.assertEqual(res[0].status, "error")
        self.assertTrue((self.logs / res[0].log).is_file())

    def test_deck_is_retained_beside_the_log_for_non_ok_points_only(self):
        timeout = {"severity": "error", "code": "timeout", "message": "x"}
        res = self._convert([
            klt_corner("tt", 27, 3.3, status="error", diagnostics=[timeout],
                       artifacts=make_artifacts(self.root, "tt", None)),
            klt_corner("ss", 27, 3.3, measurements=reached({"a": 1, "b": 2}),
                       artifacts=make_artifacts(self.root, "ss", "ok")),
        ])
        self.assertEqual(res[0].status, "error")
        self.assertTrue((self.logs / res[0].deck).is_file())
        self.assertEqual(res[1].status, "ok")
        self.assertFalse((self.logs / res[1].deck).exists())

    def test_non_ok_deck_is_left_alone_when_log_dir_is_the_workdir(self):
        """Issue #783: ``--no-write`` passes ``log_dir or workdir``, so the two
        are one directory and the deck is already where it belongs; copying it
        onto itself used to raise ``shutil.SameFileError`` and discard a fleet
        run that had already been paid for."""
        timeout = {"severity": "error", "code": "timeout", "message": "x"}
        res = batch.to_point_results(
            self.tb, self.plan, self.points,
            outcomes([
                klt_corner("tt", 27, 3.3, status="error", diagnostics=[timeout],
                           artifacts=make_artifacts(self.root, "tt", None)),
                klt_corner("ss", 27, 3.3, measurements=reached({"a": 1, "b": 2}),
                           artifacts=make_artifacts(self.root, "ss", "ok")),
            ]),
            self.work, self.work, 300,
        )
        self.assertEqual([r.status for r in res], ["error", "ok"])
        self.assertEqual(res[0].deck, "tt_27c_3.30v.spice")
        self.assertEqual((self.work / res[0].deck).read_text(), "* deck tt\n")

    def test_missing_log_is_failed_not_trusted(self):
        res = self._convert([
            klt_corner("tt", 27, 3.3, measurements=reached({"a": 1, "b": 2}),
                       artifacts=make_artifacts(self.root, "tt", None)),
            klt_corner("ss", 27, 3.3, measurements=reached({"a": 1, "b": 2}),
                       artifacts=make_artifacts(self.root, "ss", "ok")),
        ])
        self.assertEqual(res[0].status, "failed")
        self.assertIn("no ngspice log", res[0].message)

    def test_missing_measurement_is_failed_and_named(self):
        res = self._convert([
            klt_corner("tt", 27, 3.3, measurements=reached({"a": 1}),
                       artifacts=make_artifacts(self.root, "tt", "ok")),
            klt_corner("ss", 27, 3.3, measurements=reached({"a": 1, "b": None}),
                       artifacts=make_artifacts(self.root, "ss", "ok")),
        ])
        self.assertEqual([r.status for r in res], ["failed", "failed"])
        self.assertEqual(res[0].missing, ["bmax"])

    def test_a_point_klt_did_not_report_is_an_error_not_dropped(self):
        res = self._convert([
            klt_corner("tt", 27, 3.3, measurements=reached({"a": 1, "b": 2}),
                       artifacts=make_artifacts(self.root, "tt", "ok")),
        ])
        self.assertEqual(len(res), 2)
        self.assertEqual(res[1].status, "error")
        self.assertIn("no result", res[1].message)

    def test_job_level_failure_marks_every_point_error(self):
        diag = {"severity": "error", "code": "batch_job_failed", "message": "job exited 87"}
        res = self._convert([
            klt_corner("tt", 27, 3.3, status="error", diagnostics=[diag]),
            klt_corner("ss", 27, 3.3, status="error", diagnostics=[diag]),
        ])
        self.assertEqual([r.status for r in res], ["error", "error"])
        self.assertIn("batch_job_failed", res[0].message)

    def test_converted_results_build_the_same_record_as_a_local_run(self):
        res = self._convert([
            klt_corner("tt", 27, 3.3, measurements=reached({"a": 1.5, "b": 2.5}),
                       artifacts=make_artifacts(self.root, "tt", "ok")),
            klt_corner("ss", 27, 3.3, measurements=reached({"a": 1.4, "b": 2.4}),
                       artifacts=make_artifacts(self.root, "ss", "ok")),
        ])
        klt_report = {
            "status": "not_checked",
            "environment": {"engine": "ngspice", "engine_version": "46", "netlist_sha256": "n",
                            "models_lib_sha256": "m",
                            "remote": {"provider": "aws-batch-fleet", "job_id": "klt-sim-1",
                                       "runner_compatibility": "match"}},
            "provenance": {"klt_version": "0.6.0", "pdk": {"name": "gf180mcuD", "version": PINNED_PDK}},
        }
        klt_report["corners"] = []
        members = batch.build_supply_set(
            self.tb, make_pdk(self.root / "pdk"), self.plan, corners.resolve_corners(["tt", "ss"]),
            [27.0], [3.3], timeout_s=60,
        )
        execution = batch.execution_summary(
            [batch.SupplyOutcome(3.3, members[0].request_name, report=klt_report)], members, "batch"
        )
        record = report.build_record(
            tb=self.tb, pdk=make_pdk(self.root / "pdk"), points=self.points, results=res,
            ngspice=batch.ngspice_label(klt_report), repo_root=SIM_DIR.parent,
            record_id="20260101-000000-abcdef0", started_utc="2026-01-01T00:00:00+00:00",
            wall_seconds=1.0, subset_reason="unit test", git={"commit": "c" * 40, "short": "ccccccc",
                                                              "branch": "b", "dirty": False},
            allow_unswept_axes=True, execution=execution,
        )
        local_keys = set(report.build_record.__code__.co_varnames)  # sanity: function importable
        self.assertTrue(local_keys)
        self.assertEqual(record["status"], "pass")
        self.assertEqual(record["grid"]["points_ok"], 2)
        for key in ("netlist_sha256", "manifest_sha256", "netlist_provenance"):
            self.assertIn(key, record["testbench"])
        env = record["environment"]
        for key in ("git", "pdk", "toolchain", "ngspice"):
            self.assertIn(key, env)
        self.assertEqual(env["execution"]["remote"]["job_id"], "klt-sim-1")
        self.assertEqual(len(env["execution"]["requests"]), 1)
        self.assertEqual(len(env["execution"]["requests"][0]["generated_body_sha256"]), 64)
        self.assertEqual(env["execution"]["requests"][0]["remote"]["job_id"], "klt-sim-1")
        md = report.render_record(record, "exp")
        self.assertIn("Executed via", md)
        self.assertIn("klt-sim-1", md)
        self.assertIn("Testbench netlist sha256", md)
        self.assertIn("vdd_val=3.3 V", md)
        self.assertIn("ngspice-46 (run by aws-batch-fleet, job klt-sim-1)", md)

    def test_a_local_record_has_no_execution_block(self):
        res = [
            runner.PointResult(point=p, status="ok", measurements={"amax": 1.0, "bmax": 2.0})
            for p in self.points
        ]
        record = report.build_record(
            tb=self.tb, pdk=make_pdk(self.root / "pdk"), points=self.points, results=res,
            ngspice="ngspice-46", repo_root=SIM_DIR.parent, record_id="r",
            started_utc="t", wall_seconds=1.0, allow_unswept_axes=True,
            git={"commit": "c", "short": "c", "branch": "b", "dirty": False},
        )
        self.assertNotIn("execution", record["environment"])
        self.assertNotIn("Executed via", report.render_record(record, "exp"))


#: A transient spelled as a `klt_sim` block: the steps-path form of a deck
#: whose one analysis is a `tran`. The pin is taken by the test that builds it.
STEPS_TRAN_MANIFEST = {
    "analyses": ["tran 5n 1u", "meas tran a MAX v(out) FROM=0.1u TO=1u"],
    "measure": {"amax": "a"},
    "klt_sim": {
        "analysis_steps": [
            {"name": "tran0", "analysis": {"kind": "tran", "args": "5n 1u"},
             "measurements": [
                 {"name": "a", "spice": ".meas tran a MAX v(out) FROM=0.1u TO=1u"},
             ]},
        ],
        "measurements": [{"name": "amax", "expr": "tran0.a"}],
    },
}

#: A diagnostic from the earlier FIND-card probe, retained in archived reports --
#: wording as measured on klt 0.10.1.dev550 / ngspice-47, `tran 50n 3.0u`
#: under a `.meas tran h_end_1 FIND time AT=8.5u`: the corner grades `error`.
OUT_OF_INTERVAL = {
    "severity": "error", "code": "measurement",
    "message": "measurement 'h_end_1' produced no value -- ngspice reported: out of "
               "interval -- the analysis completed but the target was never reached "
               "inside the analysis window",
}


class StopTimeProbeTests(unittest.TestCase):
    """Issue #1291: a transient that stops early *without announcing it* is never `ok`.

    The abort scan of issue #341 catches the stop ngspice announces. This is
    the one it does not. Measured on `klt sim --backend local` (klt
    0.10.1.dev550, ngspice-47) with the `tie` manifest's measurement *shape*
    on a trivial RC deck -- `tran 50n 3.0u` under `meas tran a MAX v(out)
    FROM=1.5u TO=8.5u` -- a corner comes back `pass`: the bounded `MAX` is a
    number over the truncated window like any other, and the log holds no
    abort marker. The harness compares the reported final timepoint with
    the stop declared by the manifest.
    """

    MANIFEST = {
        "analyses": ["tran 5n 1u", "meas tran a MAX v(out) FROM=0.1u TO=1u",
                     "meas tran b MAX v(o2)"],
        "measure": {"amax": "a", "bmax": "b"},
    }
    VALUES = {"a": 1.5, "b": 2.5}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.pdk = make_pdk(self.root / "pdk")
        self.points = corners.build_grid(corners.resolve_corners(["tt", "ss"]), [27.0], [3.3])
        self.work = self.root / "work"
        self.logs = self.root / "logs"

    def _pinned_tb(self, manifest: dict) -> testbench.Testbench:
        """``manifest`` with a `klt_sim_pin` attesting its own content."""
        manifest = json.loads(json.dumps(manifest))
        manifest.pop("klt_sim_pin", None)
        manifest["klt_sim_pin"] = batch.klt_sim_pin_digest(make_tb(self.root, manifest))
        return make_tb(self.root, manifest)

    def _plan_and_request(self, tb):
        plan = batch.check_exportable(tb)
        request = batch.build_request(
            tb, self.pdk, plan, corners.resolve_corners(["tt"]), [27.0],
            netlist_name="body.spice", timeout_s=60,
        )
        return plan, request

    def _convert(self, tb, plan, corner_list):
        return batch.to_point_results(
            tb, plan, self.points, outcomes(corner_list), self.work, self.logs, 60
        )

    # -- the request ----------------------------------------------------- #

    def test_a_tran_request_captures_the_endpoint_before_manifest_expressions(self):
        tb = make_tb(self.root, self.MANIFEST)
        plan, request = self._plan_and_request(tb)
        self.assertEqual(
            request["measurements"][0],
            {"name": "h_end_1", "expr": "time[length(time)-1]"},
        )
        self.assertEqual([m["name"] for m in request["measurements"]], ["h_end_1", "a", "b"])
        ((stop, name),) = plan.stops
        self.assertEqual((name, stop.probe, stop.line, stop.tstop),
                         ("h_end_1", "h_end_1", "tran 5n 1u", 1e-06))

    def test_a_request_without_a_tran_carries_no_probe(self):
        tb = make_tb(self.root, {"analyses": ["op"], "measure": {"vout": "v(out)"}})
        plan, request = self._plan_and_request(tb)
        self.assertEqual(plan.stops, ())
        self.assertEqual([m["name"] for m in request["measurements"]], ["vout"])

    def test_seconds_units_keep_the_probe_in_both_request_forms(self):
        for token in ("1e-6s", "1s", "1.0e3n"):
            with self.subTest(token=token):
                manifest = json.loads(json.dumps(STEPS_TRAN_MANIFEST))
                manifest["analyses"][0] = f"tran 50n {token}"
                manifest["klt_sim"]["analysis_steps"][0]["analysis"]["args"] = f"50n {token}"
                _, stepped = self._plan_and_request(self._pinned_tb(manifest))
                del manifest["klt_sim"]
                _, scalar = self._plan_and_request(make_tb(self.root, manifest))
                for section in (scalar, stepped["analysis_steps"][0]):
                    self.assertIn({"name": "h_end_1", "expr": "time[length(time)-1]"},
                                  section["measurements"])

    def test_every_committed_tran_exportable_manifest_probes_its_own_stop_time(self):
        probed = 0
        for directory in testbench.discover(SIM_DIR):
            tb = testbench.load(directory)
            try:
                plan, request = self._plan_and_request(tb)
            except batch.NotExportable:
                continue  # a deck the corner engine cannot express: refused, as before
            if plan.steps is not None:
                continue
            if plan.kind != "tran":
                self.assertEqual(plan.stops, (), tb.experiment)
                continue
            with self.subTest(experiment=tb.experiment):
                token = tb.analyses[0].split()[2]
                self.assertEqual(request["measurements"][0]["name"], "h_end_1")
                (stop, name), = plan.stops
                self.assertEqual((name, stop.token), ("h_end_1", token))
            probed += 1
        self.assertGreater(probed, 20)

    @unittest.skipUnless(shutil.which("ngspice"), "requires ngspice to evaluate the exported probe")
    def test_exported_probes_measure_the_final_sample_in_ngspice(self):
        # Exercise the expressions from real requests. Use a resistor so this
        # checks the probe independently of PDK availability or circuit budgets.
        cases = set()
        for directory in testbench.discover(SIM_DIR):
            tb = testbench.load(directory)
            try:
                plan, request = self._plan_and_request(tb)
            except batch.NotExportable:
                continue
            sections = request.get("analysis_steps", [request])
            for section in sections:
                analysis = section["analysis"]
                if analysis["kind"] == "tran":
                    probe = next(m for m in section["measurements"] if runner.is_stop_probe(m["name"]))
                    cases.add((analysis["args"], analysis.get("linearize", False), probe["expr"]))
        # The mixed exponent/suffix failed in both request forms. Linearize
        # also ends on a different sample when tstop is off the tstep grid.
        for args, linearize in (("50n 1.0e3n", False), ("50n 8.553u", True)):
            analyses = [f"tran {args}"] + (["linearize"] if linearize else [])
            tb = make_tb(self.root, {"analyses": analyses, "measure": {"vout": "v(out)[0]"}})
            _, request = self._plan_and_request(tb)
            cases.add((args, linearize, request["measurements"][0]["expr"]))
        self.assertTrue(any(args == "5n 8.55u 0 5n" for args, _, _ in cases))
        deck = self.root / "probe.cir"
        for args, linearize, expr in sorted(cases):
            with self.subTest(args=args, linearize=linearize, expr=expr):
                lines = ["Probe", "V1 out 0 1", "R1 out 0 1k", ".control",
                         "set numdgt=10", f"tran {args}", "let expected = time[length(time)-1]",
                         "print expected"]
                if linearize:
                    lines.append("linearize")
                lines += [f"let h_end_1 = {expr}", "print h_end_1", "quit", ".endc", ".end"]
                deck.write_text("\n".join(lines) + "\n")
                run = subprocess.run(["ngspice", "-b", str(deck)], cwd=self.root,
                                     capture_output=True, text=True, check=True, timeout=10)
                stops = runner.transient_stops([f"tran {args}"])
                endpoints = runner.parse_stop_times(run.stdout)
                expected = next(line.split("=")[1].strip() for line in run.stdout.splitlines()
                                if line.startswith("expected ="))
                self.assertEqual([float(v) for v in endpoints.get("h_end_1", [])],
                                 [float(expected)], run.stdout + run.stderr)
                self.assertEqual(runner.transient_shortfall(stops, endpoints), "")

    def test_a_tran_step_gains_the_probe_without_touching_the_manifests_block(self):
        tb = self._pinned_tb(STEPS_TRAN_MANIFEST)
        before = json.dumps(tb.klt_sim, sort_keys=True)
        plan, request = self._plan_and_request(tb)
        self.assertEqual(
            request["analysis_steps"][0]["measurements"][0],
            {"name": "h_end_1", "expr": "time[length(time)-1]"},
        )
        self.assertEqual(request["measurements"], [{"name": "amax", "expr": "tran0.a"}])
        self.assertEqual(json.dumps(tb.klt_sim, sort_keys=True), before)
        self.assertEqual(batch.klt_sim_pin_digest(tb), tb.klt_sim_pin)
        ((stop, name),) = plan.stops
        self.assertEqual((name, stop.probe, stop.tstop), ("tran0.h_end_1", "h_end_1", 1e-06))

    def test_a_tran_step_without_a_name_is_refused(self):
        manifest = json.loads(json.dumps(STEPS_TRAN_MANIFEST))
        del manifest["klt_sim"]["analysis_steps"][0]["name"]
        with self.assertRaisesRegex(batch.NotExportable, "must carry a name"):
            batch.check_exportable(self._pinned_tb(manifest))

    def test_a_measurement_named_like_a_probe_is_refused_before_submission(self):
        """The verdict is read back by name; a manifest measurement spelled
        like it would be read as that verdict."""
        for manifest in (
            {"analyses": ["tran 5n 1u", "meas tran h_end_1 MAX v(out)"], "measure": {"a": "h_end_1"}},
            {"analyses": ["tran 5n 1u", "meas tran a MAX v(out)"], "measure": {"h_end_1": "a"}},
            {"analyses": ["tran 5n 1u", "let h_end_2 = 1"], "measure": {"a": "h_end_2"}},
        ):
            with self.subTest(manifest=manifest), \
                    self.assertRaisesRegex(batch.NotExportable, "reserved"):
                batch.check_exportable(make_tb(self.root, manifest))
        block = json.loads(json.dumps(STEPS_TRAN_MANIFEST))
        # a step measurement spelled like the probe: klt would report both
        # under the same qualified name
        block["klt_sim"]["analysis_steps"][0]["measurements"].append(
            {"name": "h_end_1", "spice": ".meas tran h_end_1 MAX v(out)"})
        with self.assertRaisesRegex(batch.NotExportable, "reserved"):
            batch.check_exportable(self._pinned_tb(block))

    # -- reading the verdict back ---------------------------------------- #

    def test_a_manifest_measurement_cannot_supply_a_missing_scalar_probe(self):
        tb = make_tb(self.root, {
            "analyses": ["tran 5n 1u", "meas tran gain_h_end_1 MAX v(out)"],
            "measure": {"gain": "gain_h_end_1"},
        })
        plan, _ = self._plan_and_request(tb)
        corner = klt_corner("tt", 27, 3.3, measurements={"gain_h_end_1": 1.5},
                            artifacts=make_artifacts(self.root, "tt"))
        result = self._convert(tb, plan, [corner])[0]
        self.assertEqual(result.measurements, {"gain": 1.5})
        self.assertEqual(result.status, "failed")
        self.assertIn("reported no h_end_1", result.message)

    def test_only_this_steps_probe_can_verify_its_transient(self):
        manifest = json.loads(json.dumps(STEPS_TRAN_MANIFEST))
        step = manifest["klt_sim"]["analysis_steps"][0]
        step["measurements"] = [{"name": "gain_h_end_1", "spice": ".meas tran gain_h_end_1 MAX v(out)"}]
        manifest["klt_sim"]["measurements"][0]["expr"] = "tran0.gain_h_end_1"
        tb = self._pinned_tb(manifest)
        plan, _ = self._plan_and_request(tb)
        for extra in ({}, {"other.h_end_1": 1e-6}, {"other__h_end_1": 1e-6},
                      {"tran0__h_end_1": None, "h_end_1": 1e-6}):
            with self.subTest(extra=extra):
                measurements = {"tran0.gain_h_end_1": 1.5, "amax": 1.5, **extra}
                corner = klt_corner("tt", 27, 3.3, measurements=measurements,
                                    artifacts=make_artifacts(self.root, "tt"))
                result = self._convert(tb, plan, [corner])[0]
                self.assertEqual(result.measurements, {"amax": 1.5})
                self.assertEqual(result.status, "failed")
                self.assertIn("reported no h_end_1", result.message)

    def test_a_flattened_step_probe_name_is_reserved_at_export(self):
        for location in ("step", "derived"):
            with self.subTest(location=location):
                manifest = json.loads(json.dumps(STEPS_TRAN_MANIFEST))
                block = manifest["klt_sim"]
                section = block if location == "derived" else block["analysis_steps"][0]
                section["measurements"].append({"name": "TRAN0__H_END_1", "expr": "1.5"})
                with self.assertRaisesRegex(batch.NotExportable, "reserved"):
                    batch.check_exportable(self._pinned_tb(manifest))

    def test_a_silent_early_stop_is_failed_though_every_manifest_value_parsed(self):
        """THE regression: klt graded it `error` only because of the probe; the
        manifest's own two measurements both have values and the log has no
        abort marker."""
        tb = make_tb(self.root, self.MANIFEST)
        plan, _ = self._plan_and_request(tb)
        res = self._convert(tb, plan, [
            klt_corner("tt", 27, 3.3, status="error",
                       measurements={**self.VALUES, "h_end_1": None},
                       diagnostics=[OUT_OF_INTERVAL],
                       artifacts=make_artifacts(self.root, "tt",
                                                "a                   =  6.66678e-01 at=  4.00000e-07\n")),
            klt_corner("ss", 27, 3.3, measurements=reached(self.VALUES),
                       artifacts=make_artifacts(self.root, "ss", "ok\n")),
        ])
        self.assertEqual(res[0].status, "failed")
        self.assertIn("transient 'tran 5n 1u' reported no h_end_1", res[0].message)
        self.assertIn("declared stop time 1.000000e-06", res[0].message)
        self.assertIn("out of interval", res[0].message, "klt's own diagnosis is kept")
        self.assertEqual(res[0].measurements, {"amax": 1.5, "bmax": 2.5},
                         "kept as evidence, not scored")
        self.assertEqual(res[1].status, "ok")
        self.assertEqual(res[1].measurements, {"amax": 1.5, "bmax": 2.5})

    def test_the_gate_holds_whatever_klt_graded_the_corner(self):
        """`pass` from klt is not a finish either: a corner graded `pass` whose
        probe is null -- or absent from the report -- is still unverified."""
        tb = make_tb(self.root, self.MANIFEST)
        plan, _ = self._plan_and_request(tb)
        for reported in ({**self.VALUES, "h_end_1": None}, {**self.VALUES, "h_end_1": float("inf")},
                         dict(self.VALUES)):
            with self.subTest(reported=reported):
                res = self._convert(tb, plan, [
                    klt_corner("tt", 27, 3.3, measurements=reported,
                               artifacts=make_artifacts(self.root, "tt", "all fine\n")),
                ])
                self.assertEqual(res[0].status, "failed")
                self.assertIn("not verified to have reached", res[0].message)
                self.assertNotIn("; klt:", res[0].message, "no diagnostic to append")

    def test_reported_endpoint_decides_even_when_klt_grades_both_corners_pass(self):
        # ngspice-47 prints the first endpoint on a completed timing-budget
        # transient even though FIND time AT=8.55u reports "out of interval".
        for stepped in (False, True):
            with self.subTest(stepped=stepped):
                manifest = json.loads(json.dumps(STEPS_TRAN_MANIFEST))
                manifest["analyses"][0] = "tran 5n 8.55u 0 5n"
                manifest["klt_sim"]["analysis_steps"][0]["analysis"]["args"] = "5n 8.55u 0 5n"
                if stepped:
                    tb = self._pinned_tb(manifest)
                else:
                    del manifest["klt_sim"]
                    tb = make_tb(self.root, manifest)
                plan, _ = self._plan_and_request(tb)
                (_, probe), = plan.stops
                rows = []
                for corner, endpoint in (("tt", "8.5500000000e-06"), ("ss", "8.5499950000e-06")):
                    rows.append(klt_corner(
                        corner, 27, 3.3, measurements={"a": 1.5, "amax": 1.5, probe: float(endpoint)},
                        artifacts=make_artifacts(self.root, corner, f"{probe.replace('.', '__')} = {endpoint}\n"),
                    ))
                complete, short = self._convert(tb, plan, rows)
                self.assertEqual(complete.status, "ok", complete.message)
                self.assertEqual(short.status, "failed", short.message)
                self.assertIn("stopped at 8.549995e-06", short.message)

    def test_step_endpoint_uses_the_precision_of_its_own_print(self):
        manifest = json.loads(json.dumps(STEPS_TRAN_MANIFEST))
        args = "5n 8.55000012344u"
        manifest["analyses"][0] = f"tran {args}"
        manifest["klt_sim"]["analysis_steps"][0]["analysis"]["args"] = args
        tb = self._pinned_tb(manifest)
        plan, _ = self._plan_and_request(tb)
        for printed, status in (("8.5500001234e-06", "ok"), ("8.5500001233e-06", "failed")):
            with self.subTest(printed=printed):
                values = {"amax": 1.5, "tran0.h_end_1": float(printed)}
                log = f"other__h_end_1 = 9.0000e-06\ntran0__h_end_1 = {printed}\n"
                row = klt_corner("tt", 27, 3.3, measurements=values,
                                 artifacts=make_artifacts(self.root, "tt", log))
                result = self._convert(tb, plan, [row])[0]
                self.assertEqual(result.status, status, result.message)

    def test_a_completed_transient_is_ok_and_the_probe_stays_out_of_the_measurements(self):
        tb = make_tb(self.root, self.MANIFEST)
        plan, _ = self._plan_and_request(tb)
        res = self._convert(tb, plan, [
            klt_corner("tt", 27, 3.3, measurements=reached(self.VALUES),
                       artifacts=make_artifacts(self.root, "tt", "ok\n")),
        ])
        self.assertEqual(res[0].status, "ok")
        self.assertEqual(res[0].measurements, {"amax": 1.5, "bmax": 2.5})

    def test_a_truncated_transient_keeps_the_record_out_of_pass(self):
        tb = make_tb(self.root, self.MANIFEST)
        plan, _ = self._plan_and_request(tb)
        res = self._convert(tb, plan, [
            klt_corner("tt", 27, 3.3, measurements={**self.VALUES, "h_end_1": None},
                       diagnostics=[OUT_OF_INTERVAL],
                       artifacts=make_artifacts(self.root, "tt", "a = 6.66678e-01 at=  4.00000e-07\n")),
            klt_corner("ss", 27, 3.3, measurements=reached(self.VALUES),
                       artifacts=make_artifacts(self.root, "ss", "ok\n")),
        ])
        record = report.build_record(
            tb=tb, pdk=self.pdk, points=self.points, results=res,
            ngspice="ngspice-47", repo_root=SIM_DIR.parent,
            record_id="20261206-000000-abcdef0", started_utc="2026-12-06T00:00:00+00:00",
            wall_seconds=1.0, allow_unswept_axes=True,
            git={"commit": "c" * 40, "short": "ccccccc", "branch": "b", "dirty": False},
        )
        self.assertEqual(record["status"], "error")
        self.assertEqual(record["grid"]["points_ok"], 1)
        text = report.render_record(record, "exp")
        self.assertIn("| `tt_27c_3.30v` | n/a | n/a | ERROR — transient 'tran 5n 1u'", text)
        self.assertNotIn("| 1.5 | 2.5 | ERROR", text)

    def test_a_tran_step_is_scored_on_its_qualified_probe(self):
        tb = self._pinned_tb(STEPS_TRAN_MANIFEST)
        plan, _ = self._plan_and_request(tb)
        res = self._convert(tb, plan, [
            klt_corner("tt", 27, 3.3, measurements={"a": 0.5, "amax": 0.5, "tran0.h_end_1": None},
                       diagnostics=[OUT_OF_INTERVAL],
                       artifacts=make_artifacts(self.root, "tt", "a = 5.0e-01 at= 4.0e-07\n")),
            klt_corner("ss", 27, 3.3,
                       measurements={"a": 0.5, "amax": 0.5, "tran0.h_end_1": 1e-06},
                       artifacts=make_artifacts(self.root, "ss", "ok\n")),
        ])
        self.assertEqual([r.status for r in res], ["failed", "ok"])
        self.assertIn("reported no h_end_1", res[0].message)
        self.assertEqual(res[1].measurements, {"amax": 0.5})

    def test_a_step_probe_is_found_however_the_runner_qualifies_its_name(self):
        """The name is reserved, so anything answering to ``h_end_1`` is the
        probe -- a runner that reports it unqualified still scores, while a
        null verdict under the expected name is never overridden."""
        tb = self._pinned_tb(STEPS_TRAN_MANIFEST)
        plan, _ = self._plan_and_request(tb)
        for reported in ("h_end_1", "tran0__h_end_1"):
            with self.subTest(reported=reported):
                res = self._convert(tb, plan, [
                    klt_corner("tt", 27, 3.3, measurements={"a": 0.5, "amax": 0.5, reported: 1e-06},
                               artifacts=make_artifacts(self.root, "tt", "ok\n")),
                ])
                self.assertEqual(res[0].status, "ok")
        res = self._convert(tb, plan, [
            klt_corner("tt", 27, 3.3,
                       measurements={"a": 0.5, "amax": 0.5, "tran0.h_end_1": None, "h_end_1": 1e-06},
                       artifacts=make_artifacts(self.root, "tt", "ok\n")),
        ])
        self.assertEqual(res[0].status, "failed")


class FleetToolchainTests(unittest.TestCase):
    def _report(self, engine="46", pdk_version=f"open_pdks {PINNED_PDK}"):
        return {"environment": {"engine_version": engine},
                "provenance": {"pdk": {"name": "gf180mcuD", "version": pdk_version}}}

    def test_pinned_fleet_has_no_drift(self):
        self.assertEqual(batch.fleet_toolchain_drifts(self._report(), PINS), [])

    def test_older_fleet_ngspice_is_a_drift(self):
        drifts = batch.fleet_toolchain_drifts(self._report(engine="42"), PINS)
        self.assertEqual([d.tool for d in drifts], ["ngspice"])

    def test_different_or_unreported_fleet_pdk_is_a_drift(self):
        other = batch.fleet_toolchain_drifts(self._report(pdk_version="open_pdks deadbeef"), PINS)
        self.assertEqual([d.tool for d in other], ["open_pdks"])
        none = batch.fleet_toolchain_drifts({"environment": {"engine_version": "46"}}, PINS)
        self.assertEqual([d.tool for d in none], ["open_pdks"])

    def test_pdk_version_is_the_bare_hash_the_pin_compares_against(self):
        """klt reports 'open_pdks <hash>'; the pin is the bare hash."""
        self.assertEqual(batch.fleet_toolchain_drifts(self._report(), PINS), [])

    def test_a_scored_member_reporting_no_engine_is_still_a_drift(self):
        """Issue #760 narrows *which* members are checked, not what counts as drift."""
        unidentifiable = {"provenance": {"pdk": {"version": f"open_pdks {PINNED_PDK}"}}}
        drifts = batch.fleet_toolchain_drifts(unidentifiable, PINS)
        self.assertEqual([d.tool for d in drifts], ["ngspice"])


class ScoredOutcomeScopingTests(unittest.TestCase):
    """Issue #760: the pin check sees only the members whose points are banked."""

    SUPPLIES = (2.97, 3.3, 3.63)

    def _outcomes(self):
        return [
            batch.SupplyOutcome(v, f"vdd-{v}.json", report={
                "environment": {"engine_version": "46" if v != 2.97 else None},
                "provenance": {"pdk": {"version": f"open_pdks {PINNED_PDK}"}},
            })
            for v in self.SUPPLIES
        ]

    def _results(self, statuses):
        """One result per supply, in supply order, with the given status."""
        corner = corners.resolve_corners(["tt"])[0]
        return [
            runner.PointResult(point=corners.PvtPoint(corner, 27.0, v), status=status)
            for v, status in zip(self.SUPPLIES, statuses)
        ]

    def test_an_unscored_member_is_dropped_from_the_pin_check(self):
        outs = batch.scored_outcomes(
            self._outcomes(), self._results(["error", "ok", "ok"])
        )
        self.assertEqual([o.supply_v for o in outs], [3.3, 3.63])
        self.assertEqual(batch.fleet_toolchain_drifts(outs, PINS), [])

    def test_a_failed_point_still_counts_as_scored(self):
        """``failed`` is a measured out-of-bound number -- it is banked evidence."""
        outs = batch.scored_outcomes(
            self._outcomes(), self._results(["failed", "ok", "ok"])
        )
        self.assertEqual([o.supply_v for o in outs], list(self.SUPPLIES))
        self.assertEqual([d.tool for d in batch.fleet_toolchain_drifts(outs, PINS)], ["ngspice"])

    def test_position_in_the_set_does_not_matter(self):
        """The unreportable member last in supply order is scoped out just the same."""
        outs = list(reversed(self._outcomes()))
        kept = batch.scored_outcomes(outs, self._results(["error", "ok", "ok"]))
        self.assertEqual([o.supply_v for o in kept], [3.63, 3.3])

    def test_no_member_scored_keeps_every_outcome(self):
        outs = self._outcomes()
        self.assertEqual(batch.scored_outcomes(outs, self._results(["error"] * 3)), outs)
        self.assertEqual(batch.scored_outcomes(outs, []), outs)

    def test_float_noise_in_the_reported_supply_still_matches(self):
        outs = self._outcomes()
        outs[1] = batch.SupplyOutcome(3.3000000000001, "vdd-nom.json", report=outs[1].report)
        kept = batch.scored_outcomes(outs, self._results(["error", "ok", "error"]))
        self.assertEqual([o.request for o in kept], ["vdd-nom.json"])

    def test_identity_comes_from_a_member_that_reported_one(self):
        """A reclaimed member first in supply order must not stamp ngspice-unknown."""
        outs = self._outcomes()
        outs[0].report["environment"]["remote"] = {"provider": "aws-batch-fleet", "job_id": "j0"}
        outs[1].report["environment"]["remote"] = {"provider": "aws-batch-fleet", "job_id": "j1"}
        label = batch.ngspice_label(outs)
        self.assertNotIn("unknown", label)
        self.assertIn("ngspice-46", label)
        # Every job that ran is still named, including the interrupted one.
        self.assertIn("j0", label)
        self.assertIn("j1", label)

    def test_execution_summary_identity_skips_the_unreportable_member(self):
        outs = self._outcomes()
        members = [
            batch.SupplyRequest(v, batch.supply_stem(i, v), "*\n", {})
            for i, v in enumerate(self.SUPPLIES)
        ]
        execution = batch.execution_summary(outs, members, "batch")
        self.assertEqual(execution["engine_version"], "46")
        # The per-request rows still show every member, in supply order.
        self.assertEqual([r["supply_v"] for r in execution["requests"]], list(self.SUPPLIES))

    def test_identity_falls_back_to_the_first_report_when_none_states_one(self):
        outs = self._outcomes()
        for outcome in outs:
            outcome.report["environment"]["engine_version"] = None
        self.assertIn("ngspice-unknown", batch.ngspice_label(outs))


class ShardedFleetBlockTests(unittest.TestCase):
    """A request klt split into shard jobs reports `remote.fleet` as a list."""

    FLAT = {"provider": "aws-batch-fleet", "job_id": "j-flat",
            "instance_type": "m6i.4xlarge", "runner_compatibility": "match"}
    SHARDED = {"fleet": [
        {"provider": "aws-batch-fleet", "job_id": "j-0", "instance_type": "c7i.8xlarge",
         "availability_zone": "us-east-1a", "lifecycle": "spot",
         "runner_klt_version": "0.9.0", "runner_compatibility": "match", "state": "done"},
        {"provider": "aws-batch-fleet", "job_id": "j-1", "instance_type": "c7i.8xlarge",
         "availability_zone": "us-east-1a", "lifecycle": "spot",
         "runner_klt_version": "0.9.0", "runner_compatibility": "match", "state": "done"},
    ]}

    def test_both_shapes_normalise_to_a_list_of_job_blocks(self):
        self.assertEqual(batch.fleet_blocks(self.FLAT), [self.FLAT])
        self.assertEqual(
            [b["job_id"] for b in batch.fleet_blocks(self.SHARDED)], ["j-0", "j-1"])
        self.assertEqual(batch.fleet_blocks(None), [])
        self.assertEqual(batch.fleet_blocks({}), [])

    def _report(self, remote):
        return {"environment": {"engine_version": "47", "remote": remote},
                "provenance": {}}

    def test_every_shard_job_is_named_in_the_engine_label(self):
        label = batch.ngspice_label(self._report(self.SHARDED))
        self.assertIn("j-0", label)
        self.assertIn("j-1", label)
        self.assertIn("aws-batch-fleet", label)
        self.assertIn("jobs", label)

    def test_a_single_job_report_still_reads_flat(self):
        self.assertIn("j-flat", batch.ngspice_label(self._report(self.FLAT)))

    def test_execution_summary_finds_the_provider_behind_the_shards(self):
        member = batch.SupplyRequest(3.3, "vdd0-3p3v", "*\n", {})
        execution = batch.execution_summary(
            [batch.SupplyOutcome(3.3, "vdd0-3p3v.json", report=self._report(self.SHARDED))],
            [member], "batch",
        )
        self.assertEqual(execution["backend"], "aws-batch-fleet")

    def test_skew_on_one_shard_is_not_lost(self):
        """Pre-fix this read runner_compatibility off the wrapper and saw None."""
        remote = {"fleet": [
            dict(self.SHARDED["fleet"][0]),
            {**self.SHARDED["fleet"][1], "runner_compatibility": "mismatch",
             "client_klt_version": "0.9.2"},
        ]}
        execution: dict = {}
        batch.apply_runner_caveats(
            execution, self._report(remote), needs_honored_options=False)
        self.assertIn("numdgt", execution["caveats"][0])
        with self.assertRaises(batch.BatchError):
            batch.apply_runner_caveats({}, self._report(remote), needs_honored_options=True)

    def test_the_record_names_every_shard_job(self):
        lines = report._fleet_job_lines(self.SHARDED, "  - ")
        self.assertEqual(len(lines), 2)
        self.assertIn("`j-0`", lines[0])
        self.assertIn("`j-1`", lines[1])
        self.assertNotIn("None", "".join(lines))


class RunnerSkewTests(unittest.TestCase):
    def _report(self, compat):
        return {"environment": {"remote": {
            "runner_compatibility": compat, "runner_klt_version": "0.5.0",
            "client_klt_version": "0.6.0"}}}

    def test_match_adds_no_caveat(self):
        execution: dict = {}
        batch.apply_runner_caveats(execution, self._report("match"), needs_honored_options=True)
        self.assertNotIn("caveats", execution)

    def test_skew_is_stamped_into_the_record(self):
        execution: dict = {}
        batch.apply_runner_caveats(execution, self._report("mismatch"), needs_honored_options=False)
        self.assertIn("numdgt", execution["caveats"][0])
        self.assertIn("0.5.0", execution["caveats"][0])

    def test_skew_with_options_the_runner_may_ignore_refuses_to_record(self):
        with self.assertRaises(batch.BatchError):
            batch.apply_runner_caveats({}, self._report("mismatch"), needs_honored_options=True)


class SubmitTests(unittest.TestCase):
    def _proc(self, stdout="", stderr="", returncode=0):
        return mock.Mock(stdout=stdout, stderr=stderr, returncode=returncode)

    def test_report_is_read_even_on_exit_4(self):
        """Gate on the payload, not the exit code (klt's documented rule)."""
        payload = json.dumps({"status": "error", "corners": []})
        with mock.patch.object(batch, "klt_available", return_value=["klt"]), \
                mock.patch.object(batch.subprocess, "run", return_value=self._proc(payload, "", 4)) as run:
            got, _ = batch.submit(Path("r.json"), Path("out"), "batch")
        self.assertEqual(got["status"], "error")
        cmd = run.call_args.args[0]
        self.assertEqual(cmd[:3], ["klt", "sim", "r.json"])
        self.assertIn("--format", cmd)
        self.assertEqual(cmd[cmd.index("--backend") + 1], "batch")
        # Host rule: every batch submit waits for fleet capacity (backoff)
        # rather than failing the step on batch_no_capacity.
        self.assertEqual(cmd[cmd.index("--wait-for-capacity") + 1], str(batch.CAPACITY_WAIT_S))

    def test_submit_refuses_an_implicit_backend(self):
        with mock.patch.object(batch, "klt_available", return_value=["klt"]), \
                mock.patch.object(batch.subprocess, "run") as run:
            with self.assertRaises(batch.BatchError):
                batch.submit(Path("r.json"), Path("out"), "")
        run.assert_not_called()

    def test_a_rejected_submit_raises_with_klts_message_and_never_runs_locally(self):
        with mock.patch.object(batch, "klt_available", return_value=["klt"]), \
                mock.patch.object(batch.subprocess, "run",
                                  return_value=self._proc("", "klt sim: no capacity", 1)), \
                mock.patch.object(runner, "run_grid") as run_grid:
            with self.assertRaisesRegex(batch.BatchError, "no capacity"):
                batch.submit(Path("r.json"), Path("out"), "batch")
        run_grid.assert_not_called()

    def test_klt_cmd_may_be_a_throwaway_uvx_invocation(self):
        with mock.patch.object(batch.shutil, "which", return_value="/usr/bin/uvx"):
            self.assertEqual(
                batch.klt_available("uvx --from klayout-tools==0.5.0 klt"),
                ["uvx", "--from", "klayout-tools==0.5.0", "klt"],
            )
        with mock.patch.object(batch.shutil, "which", return_value=None):
            with self.assertRaises(batch.BatchError):
                batch.klt_available("klt")


class KltSaidTests(unittest.TestCase):
    """Issue #1414: a ``klt sim`` that produced no usable document raises with
    klt's own words -- its stderr, else its stdout, trimmed and cut to its last
    4,000 characters -- and the request, set and deck paths say it alike."""

    SAID = "klt: batch_no_capacity: the fleet is full"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        tb = make_tb(self.root, {"analyses": ["op"], "measure": {"vout": "v(out)"}})
        self.members = batch.build_supply_set(
            tb, make_pdk(self.root / "pdk"), batch.check_exportable(tb),
            corners.resolve_corners(["tt"]), [27.0], [2.97, 3.3, 3.63], timeout_s=60,
        )

    def _launches(self):
        return {
            "request": (
                lambda: batch.submit(Path("r.json"), Path("out"), "batch"),
                "`klt sim` returned no corner report (exit 1); nothing was simulated "
                "locally. klt said:\n",
            ),
            "set": (
                lambda: batch.submit_set(self.members, self.root, self.root / "out", "batch"),
                "`klt sim --batch-set` returned no set report (exit 1); nothing was "
                "simulated locally. klt said:\n",
            ),
            "deck": (
                lambda: batch.submit_decks(Path("decks.json"), Path("out"), "batch"),
                "`klt sim` returned no deck report (exit 1); nothing was simulated "
                "locally. klt said:\n",
            ),
        }

    def _message(self, launch, stdout="", stderr=""):
        proc = mock.Mock(stdout=stdout, stderr=stderr, returncode=1)
        with mock.patch.object(batch, "klt_available", return_value=["klt"]), \
                mock.patch.object(batch.subprocess, "run", return_value=proc):
            with self.assertRaises(batch.BatchError) as caught:
                launch()
        return str(caught.exception)

    def test_stderr_is_quoted_over_a_stdout_that_is_not_a_document(self):
        for name, (launch, head) in self._launches().items():
            with self.subTest(name):
                got = self._message(launch, stdout="not a document", stderr=f"  {self.SAID}\n")
                self.assertEqual(got, head + self.SAID)

    def test_stdout_is_quoted_when_stderr_is_empty(self):
        for name, (launch, head) in self._launches().items():
            with self.subTest(name):
                got = self._message(launch, stdout=f"  {self.SAID}  \n", stderr="")
                self.assertEqual(got, head + self.SAID)

    def test_a_long_saying_is_trimmed_then_cut_to_its_last_4000_characters(self):
        said = "x" * 4000 + self.SAID
        for name, (launch, head) in self._launches().items():
            with self.subTest(name):
                got = self._message(launch, stderr=f"  {said}\n")
                self.assertEqual(got, head + said[-4000:])
                self.assertEqual(len(got), len(head) + 4000)

    def test_a_silent_klt_is_quoted_as_nothing(self):
        for name, (launch, head) in self._launches().items():
            with self.subTest(name):
                self.assertEqual(self._message(launch, stdout="  \n", stderr=""), head)


class KltChildEnvTests(unittest.TestCase):
    """Issue #1343: the environment a ``klt sim`` child is started with."""

    INHERITED = {"PATH": "/usr/bin", "KLT_SIM_BACKEND": "batch",
                 "PDK_ROOT": "/stale/another-install"}

    def test_the_selected_root_replaces_a_conflicting_inherited_one_and_nothing_else(self):
        env = batch.klt_child_env(Path("/selected/install"), self.INHERITED)
        self.assertEqual(env, {**self.INHERITED, "PDK_ROOT": "/selected/install"})
        self.assertIsNot(env, self.INHERITED)
        self.assertEqual(self.INHERITED["PDK_ROOT"], "/stale/another-install")

    def test_the_parent_environment_is_the_one_inherited(self):
        conflicting_pdk_root(self)
        env = batch.klt_child_env(Path("/selected/install"))
        assert_child_env(self, env, "/selected/install")

    def test_without_a_selected_root_the_environment_is_inherited_as_is(self):
        self.assertIsNone(batch.klt_child_env(None, self.INHERITED))

    def test_the_root_is_made_absolute_without_following_symlinks(self):
        """The helper only absolutises what it is given; the caller passes the
        captured, already-resolved root (see ``CliPdkRootTests``)."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        make_pdk(root / "store" / "gf180mcuD")
        (root / "linked").symlink_to(root / "store")
        self.assertEqual(batch.klt_child_env(root / "linked", {})["PDK_ROOT"], str(root / "linked"))
        relative = batch.klt_child_env(Path("relative/root"), {})["PDK_ROOT"]
        self.assertEqual(relative, os.path.join(os.getcwd(), "relative", "root"))


class KltPdkRootTests(unittest.TestCase):
    """Issue #1343: the root under which ``<variant>`` is the captured tree.

    klt opens ``$PDK_ROOT/<variant>`` by the variant's name. The captured
    (symlink-resolved) directory need not carry that name -- the resolver
    accepts ``gf180mcuD -> gf180mcuD-<rev>`` -- so its parent is the root only
    when it does; otherwise a run-private root holds a variant-named link
    straight to the captured directory.
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_a_variant_named_directory_is_reached_through_its_own_parent(self):
        captured = make_pdk(self.root / "versions" / "rev" / "gf180mcuD").path
        before = sorted(self.root.rglob("*"))
        with batch.klt_pdk_root(captured, "gf180mcuD") as root:
            self.assertEqual(root, captured.parent)
            self.assertFalse((root / "gf180mcuD").is_symlink())
        self.assertEqual(sorted(self.root.rglob("*")), before)  # nothing made, nothing removed

    def test_a_revision_named_directory_gets_a_private_root_with_a_variant_named_link(self):
        captured = make_pdk(self.root / "store" / "gf180mcuD-f6eeac7d").path
        with batch.klt_pdk_root(captured, "gf180mcuD") as root:
            self.assertNotIn(root, (captured.parent, captured))
            self.assertEqual(os.listdir(root), ["gf180mcuD"])
            self.assertEqual(os.readlink(root / "gf180mcuD"), str(captured))
            self.assertEqual((root / "gf180mcuD" / "SOURCES").read_text(),
                             f"open_pdks {PINNED_PDK}\n")
            self.assertEqual(os.stat(root).st_mode & 0o777, 0o700)
        self.assertFalse(os.path.lexists(root))

    def test_removing_the_private_root_leaves_the_captured_tree_alone(self):
        captured = make_pdk(self.root / "store" / "gf180mcuD-f6eeac7d").path
        before = sorted(str(path) for path in captured.rglob("*"))
        with batch.klt_pdk_root(captured, "gf180mcuD") as root:
            pass
        self.assertFalse(os.path.lexists(root))
        self.assertEqual(sorted(str(path) for path in captured.rglob("*")), before)
        self.assertEqual((captured / "SOURCES").read_text(), f"open_pdks {PINNED_PDK}\n")

    def test_the_private_root_is_removed_when_the_submit_raises(self):
        captured = make_pdk(self.root / "store" / "gf180mcuD-f6eeac7d").path
        with self.assertRaises(batch.BatchError):
            with batch.klt_pdk_root(captured, "gf180mcuD") as root:
                raise batch.BatchError("submit failed")
        self.assertFalse(os.path.lexists(root))
        self.assertTrue((captured / "SOURCES").is_file())

    def test_a_relative_captured_directory_is_linked_by_its_absolute_path(self):
        captured = make_pdk(self.root / "store" / "gf180mcuD-f6eeac7d").path
        relative = Path(os.path.relpath(captured))
        self.assertFalse(relative.is_absolute())
        with batch.klt_pdk_root(relative, "gf180mcuD") as root:
            self.assertEqual(os.readlink(root / "gf180mcuD"), os.path.abspath(relative))
        with batch.klt_pdk_root(relative, "gf180mcuD-f6eeac7d") as root:
            self.assertEqual(root, Path(os.path.abspath(relative.parent)))

    def test_a_root_that_cannot_be_prepared_is_a_batch_error_not_a_bare_launch(self):
        captured = make_pdk(self.root / "store" / "gf180mcuD-f6eeac7d").path
        with mock.patch.object(batch.tempfile, "mkdtemp", side_effect=OSError("no space")):
            with self.assertRaisesRegex(batch.BatchError, "no space"):
                with batch.klt_pdk_root(captured, "gf180mcuD"):
                    self.fail("the block ran without a root")

    def test_a_link_that_cannot_be_made_is_a_batch_error_and_leaves_no_root(self):
        captured = make_pdk(self.root / "store" / "gf180mcuD-f6eeac7d").path
        made = []
        real_mkdtemp = tempfile.mkdtemp

        def mkdtemp(*args, **kwargs):
            made.append(real_mkdtemp(*args, **kwargs))
            return made[-1]

        with mock.patch.object(batch.tempfile, "mkdtemp", side_effect=mkdtemp), \
                mock.patch.object(Path, "symlink_to", side_effect=OSError("links refused")):
            with self.assertRaisesRegex(batch.BatchError, "links refused"):
                with batch.klt_pdk_root(captured, "gf180mcuD"):
                    self.fail("the block ran without a link")
        self.assertEqual(len(made), 1)
        self.assertFalse(os.path.lexists(made[0]))


class _MockedCliTestCase(unittest.TestCase):
    """Shared temp-dir, PDK, testbench, parser-args, and CLI patch setup."""

    MANIFEST: dict = {}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.pdk = make_pdk(self.root / "gf180mcuD")
        make_tb(self.root, self.MANIFEST)
        self.experiment = self.root / "exp"

    def _args(self, extra, *, quiet=True):
        return cli.build_parser().parse_args(
            [str(self.experiment), "--no-write", "--subset-reason", "test"]
            + (["--quiet"] if quiet else []) + list(extra)
        )

    def _edit_manifest(self, **changes):
        """Rewrite the testbench's manifest with ``changes`` merged in."""
        tb_json = self.experiment / "testbench" / "tb.json"
        tb_json.write_text(json.dumps({**json.loads(tb_json.read_text()), **changes}))

    def _start_cli_patches(self, extra_patches=()):
        patches = [
            mock.patch.object(cli, "find_pdk", return_value=self.pdk),
            mock.patch.object(cli.runner, "ngspice_version", return_value="ngspice-46"),
            mock.patch.object(cli, "installer_tools", return_value={}),
            mock.patch.object(cli.report, "klt_env_provenance", return_value=(None, "unit test")),
            mock.patch.object(cli.toolchain_mod, "load_pins", return_value=PINS),
            mock.patch.object(cli.batch_mod, "klt_available", return_value=["klt"]),
            mock.patch.object(cli.batch_mod, "client_version_text", return_value="klt 0.10.0"),
            mock.patch.object(cli.runner, "run_grid", side_effect=AssertionError("ran locally")),
            mock.patch.object(cli, "WORK_DIR", self.root / "work"),
            *extra_patches,
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)


class CliBatchTests(_MockedCliTestCase):
    """End-to-end through cli.run with the PDK, klt and the local runner mocked."""

    MANIFEST = {"analyses": ["op"], "measure": {"vout": "v(out)"},
                "temperatures_c": [27], "supply_tolerance": 0.0, "corners": ["tt", "ss"]}

    def _run(self, extra, env, submit_effect, quiet=True):
        self._start_cli_patches([
            mock.patch.object(cli.batch_mod, "submit_set", side_effect=submit_effect),
            mock.patch.dict(cli.os.environ, env, clear=False),
        ])
        return cli.run(self._args(extra, quiet=quiet))

    def test_dispatch_host_never_falls_back_to_local_when_submit_fails(self):
        code = self._run([], {"KLT_SIM_BACKEND": "batch"}, batch.BatchError("no capacity"))
        self.assertEqual(code, cli.EXIT_ENVIRONMENT)
        cli.runner.run_grid.assert_not_called()

    def test_dispatch_host_routes_the_grid_through_submit(self):
        def fake_submit(members, request_dir, outdir, requested, klt_cmd="klt", max_in_flight=None, capacity_retries=0, pdk_root=None):
            self.assertEqual(requested, "batch")
            self.assertEqual(len(members), 1)
            request = json.loads((request_dir / members[0].request_name).read_text())
            self.assertEqual([p["name"] for p in request["corners"]["process"]], ["tt", "ss"])
            self.assertNotIn("supply_v", request["corners"])
            body = (request_dir / request["netlist"]).read_text()
            self.assertIn(".param vdd_val=3.3", body)
            return [batch.SupplyOutcome(3.3, members[0].request_name, report={
                "status": "not_checked",
                "corners": [klt_corner(p, 27, 3.3, measurements={"vout": 1.0},
                                       artifacts=make_artifacts(self.root, p)) for p in ("tt", "ss")],
                "environment": {"engine_version": "46", "remote": {
                    "provider": "aws-batch-fleet", "job_id": "j", "runner_compatibility": "match"}},
                "provenance": {"klt_version": "0.6.0",
                               "pdk": {"name": "gf180mcuD", "version": f"open_pdks {PINNED_PDK}"}},
            })], {"schema_version": 1, "status": "pass", "requests": []}

        code = self._run([], {"KLT_SIM_BACKEND": "batch"}, fake_submit)
        self.assertEqual(code, cli.EXIT_OK)
        cli.runner.ngspice_version.assert_not_called()

    def test_fleet_toolchain_drift_blocks_the_record(self):
        def old_fleet(members, request_dir, outdir, requested, klt_cmd="klt", max_in_flight=None, capacity_retries=0, pdk_root=None):
            return [batch.SupplyOutcome(3.3, members[0].request_name, report={
                "status": "not_checked",
                "corners": [klt_corner(p, 27, 3.3, measurements={"vout": 1.0},
                                       artifacts=make_artifacts(self.root, p)) for p in ("tt", "ss")],
                "environment": {"engine_version": "42"},
                "provenance": {"pdk": {"version": f"open_pdks {PINNED_PDK}"}}})], None

        self.assertEqual(self._run([], {"KLT_SIM_BACKEND": "batch"}, old_fleet), cli.EXIT_ENVIRONMENT)
        # ... unless the drift is deliberately accepted, in which case it is stamped.
        self.assertEqual(
            cli.run(self._args(["--allow-toolchain-drift"])), cli.EXIT_OK
        )

    def test_no_write_run_with_a_timed_out_point_summarises_instead_of_raising(self):
        """Issue #783: the probe path a fleet timeout actually lands on.

        ``--no-write`` leaves ``log_dir`` unset, so the harness used to copy the
        timed-out point's deck onto itself and die with ``SameFileError`` --
        discarding the summary of fleet work already paid for.
        """
        timeout = {"severity": "error", "code": "timeout", "message": "exceeded"}

        def timed_out_fleet(members, request_dir, outdir, requested, klt_cmd="klt", max_in_flight=None, capacity_retries=0, pdk_root=None):
            return [batch.SupplyOutcome(3.3, members[0].request_name, report={
                "status": "not_checked",
                "corners": [
                    klt_corner("tt", 27, 3.3, status="error", diagnostics=[timeout],
                               artifacts=make_artifacts(self.root, "tt")),
                    klt_corner("ss", 27, 3.3, measurements={"vout": 1.0},
                               artifacts=make_artifacts(self.root, "ss")),
                ],
                "environment": {"engine_version": "46", "remote": {
                    "provider": "aws-batch-fleet", "job_id": "klt-sim-04a1623057ab",
                    "runner_compatibility": "match"}},
                "provenance": {"klt_version": "0.6.0",
                               "pdk": {"name": "gf180mcuD", "version": f"open_pdks {PINNED_PDK}"}},
            })], {"schema_version": 1, "status": "pass", "requests": []}

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = self._run([], {"KLT_SIM_BACKEND": "batch"}, timed_out_fleet, quiet=False)
        printed = out.getvalue()
        self.assertEqual(code, cli.EXIT_SIM_ERROR)
        self.assertIn("ngspice timed out", printed)
        self.assertIn("summary (1/2 points ok", printed)
        self.assertIn("not recorded (--no-write)", printed)

    def test_explicit_local_backend_runs_the_local_runner(self):
        with self.assertRaisesRegex(AssertionError, "ran locally"):
            self._run(["--backend", "local", "--allow-local-grid"],
                      {"KLT_SIM_BACKEND": "batch"}, AssertionError("no"))
        cli.batch_mod.submit_set.assert_not_called()

    def test_explicit_local_multipoint_refused_without_override(self):
        code = self._run(["--backend", "local"], {"KLT_SIM_BACKEND": "batch"},
                         AssertionError("no"))
        self.assertEqual(code, cli.EXIT_ENVIRONMENT)
        cli.batch_mod.submit_set.assert_not_called()

    def test_unexportable_manifest_is_refused_with_a_named_reason_and_runs_nothing(self):
        tb_json = self.experiment / "testbench" / "tb.json"
        manifest = json.loads(tb_json.read_text())
        manifest["analyses"] = ["tran 1n 1u", "setseed 3"]
        tb_json.write_text(json.dumps(manifest))
        code = self._run([], {"KLT_SIM_BACKEND": "batch"}, AssertionError("must not submit"))
        self.assertEqual(code, cli.EXIT_ENVIRONMENT)

    def test_backend_flag_defaults_to_auto(self):
        self.assertEqual(cli.build_parser().parse_args(["x"]).backend, "auto")
        self.assertEqual(cli.build_parser().parse_args(["x"]).runner_version_check, "enforce")
        self.assertIsNone(cli.build_parser().parse_args(["x"]).max_workers)
        self.assertIsNone(cli.build_parser().parse_args(["x"]).mem_per_worker_mb)

    def test_the_pool_bound_flags_reach_the_request_klt_is_handed(self):
        """Issue #1445: ``--max-workers`` / ``--mem-per-worker-mb`` on a
        blocking run land in ``options`` of the request ``klt sim`` receives."""
        seen = {}

        def fake_submit(members, request_dir, outdir, requested, klt_cmd="klt", max_in_flight=None, capacity_retries=0, pdk_root=None):
            seen["options"] = json.loads((request_dir / members[0].request_name).read_text())["options"]
            return [batch.SupplyOutcome(3.3, members[0].request_name, report={
                "status": "not_checked",
                "corners": [klt_corner(p, 27, 3.3, measurements={"vout": 1.0},
                                       artifacts=make_artifacts(self.root, p)) for p in ("tt", "ss")],
                "environment": {"engine_version": "46", "remote": {
                    "provider": "aws-batch-fleet", "job_id": "j", "runner_compatibility": "match"}},
                "provenance": {"klt_version": "0.6.0",
                               "pdk": {"name": "gf180mcuD", "version": f"open_pdks {PINNED_PDK}"}},
            })], {"schema_version": 1, "status": "pass", "requests": []}

        code = self._run(["--max-workers", "4", "--mem-per-worker-mb", "3072"],
                         {"KLT_SIM_BACKEND": "batch"}, fake_submit)
        self.assertEqual(code, cli.EXIT_OK)
        self.assertEqual(seen["options"], {
            "timeout_s": cli.build_parser().parse_args(["x"]).timeout,
            "keep_artifacts": True, "ngspice_init": ["set numdgt=10"],
            "max_workers": 4, "mem_per_worker_mb": 3072.0})

    def test_a_non_positive_worker_count_is_refused_before_anything_is_submitted(self):
        """Issue #1445: refused on the klt route before klt is invoked, before
        a record id is reserved -- the run has nothing to submit and nothing
        to withdraw afterwards."""
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            for bad in ("0", "-1"):
                with self.subTest(max_workers=bad):
                    code = self._run(["--max-workers", bad], {"KLT_SIM_BACKEND": "batch"},
                                     AssertionError("must not submit"))
                    self.assertEqual(code, cli.EXIT_ENVIRONMENT)
            code = self._run(["--mem-per-worker-mb", "0"], {"KLT_SIM_BACKEND": "batch"},
                             AssertionError("must not submit"))
            self.assertEqual(code, cli.EXIT_ENVIRONMENT)
        printed = err.getvalue()
        self.assertEqual(printed.count("must be a positive integer, got 0"), 1)
        self.assertEqual(printed.count("must be a positive integer, got -1"), 1)
        self.assertIn("options.mem_per_worker_mb must be a positive number, got 0.0", printed)
        self.assertEqual(printed.count("nothing was launched, and no point was run on this host."), 3)
        cli.batch_mod.submit_set.assert_not_called()
        cli.runner.run_grid.assert_not_called()
        self.assertFalse((self.root / "work").exists())  # no record id reserved

    def test_a_pool_bound_the_remote_backend_would_drop_is_refused(self):
        """klt's remote launcher overwrites ``options.max_workers``: refused
        whether ``remote`` is named or ``auto`` resolves to it."""
        for extra, host in ((["--backend", "remote"], "batch"), ([], "remote")):
            for flag in (["--max-workers", "1"], ["--mem-per-worker-mb", "3072"]):
                with self.subTest(extra=extra, host=host, flag=flag):
                    err = io.StringIO()
                    with contextlib.redirect_stderr(err):
                        code = self._run(extra + flag, {"KLT_SIM_BACKEND": host},
                                         AssertionError("must not submit"))
                    self.assertEqual(code, cli.EXIT_ENVIRONMENT)
                    self.assertIn("need the batch backend, not 'remote'", err.getvalue())
        cli.batch_mod.submit_set.assert_not_called()
        self.assertFalse((self.root / "work").exists())

    def test_a_pool_bound_on_a_local_run_is_refused_before_any_point_starts(self):
        """The local runner never reads the bound, so it is refused whether
        ``local`` is named or ``auto`` resolves to it."""
        for extra in (["--backend", "local"], []):
            for flag in (["--max-workers", "1"], ["--max-workers", "0"],
                         ["--mem-per-worker-mb", "3072"], ["--mem-per-worker-mb", "0"]):
                with self.subTest(extra=extra, flag=flag):
                    err = io.StringIO()
                    with contextlib.redirect_stderr(err):
                        code = self._run(extra + flag, {"KLT_SIM_BACKEND": ""},
                                         AssertionError("must not submit"))
                    self.assertEqual(code, cli.EXIT_ENVIRONMENT)
                    self.assertIn("nothing was launched, and no point was run on this host.",
                                  err.getvalue())
        cli.runner.run_grid.assert_not_called()
        cli.batch_mod.submit_set.assert_not_called()
        self.assertFalse((self.root / "work").exists())

    def test_a_non_integer_worker_count_is_refused_at_the_flag(self):
        """``--max-workers`` is an integer flag: a fractional or non-numeric
        value is argparse's refusal, before ``run`` is entered at all."""
        for bad in ("2.5", "four", ""):
            with self.subTest(max_workers=bad):
                err = io.StringIO()
                with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as stopped:
                    self._run(["--max-workers", bad], {"KLT_SIM_BACKEND": "batch"},
                              AssertionError("must not submit"))
                self.assertEqual(stopped.exception.code, 2)
                self.assertIn("--max-workers", err.getvalue())
        cli.batch_mod.submit_set.assert_not_called()
        self.assertFalse((self.root / "work").exists())


class CliDeckTests(_MockedCliTestCase):
    """``klt_decks`` end to end through ``cli.run`` with the PDK, klt and the
    local runner mocked."""

    MANIFEST = {**DECK_MANIFEST, "temperatures_c": [27], "supply_tolerance": 0.0,
                "corners": ["tt", "ss"]}

    def _run(self, extra, submit_effect, export="never"):
        """``export="never"`` makes the corner export fail the test if it is
        consulted (a ``klt_decks`` manifest must not need it); ``"real"``
        leaves it in place."""
        export_patch = (
            mock.patch.object(cli.batch_mod, "check_exportable",
                              side_effect=AssertionError("the corner export was consulted"))
            if export == "never" else
            mock.patch.object(cli.batch_mod, "check_exportable",
                              wraps=batch.check_exportable)
        )
        self._start_cli_patches([
            mock.patch.object(cli.batch_mod, "submit_decks", side_effect=submit_effect),
            mock.patch.object(cli.batch_mod, "submit_set", side_effect=AssertionError("corner path")),
            export_patch,
        ])
        return cli.run(self._args(["--backend", "batch"] + list(extra)))

    def _fleet(self, versions=("46", "46")):
        """A submit_decks stand-in: collect each deck the way klt does."""
        def submit(request_path, outdir, requested, klt_cmd="klt", pdk_root=None):
            self.assertEqual(requested, "batch")
            request = json.loads(request_path.read_text())
            self.assertNotIn("corners", request)
            build = batch.DeckRequest(
                request, {d["id"]: (request_path.parent / d["deck"]).read_text()
                          for d in request["decks"]},
                {i["name"]: request_path.parent / i["name"] for i in request["decks"][0]["inputs"]},
                "0" * 64,
            )
            units = [
                deck_unit(outdir, d["id"], build.decks[d["id"]], "m_n = 3\nm_vout_mv = 1.5\n",
                          inputs={name: batch._sha256_raw(path.read_bytes())
                                  for name, path in build.staged.items()})
                for d in request["decks"]
            ]
            self.assertEqual(len(units), len(versions))
            for unit, version in zip(units, versions):
                unit["engine_version"] = version
            return deck_report(units, engine_version=versions[0], remote=dict(FLEET_JOB))
        return submit

    def test_dispatch_host_routes_a_decks_manifest_through_deck_transport(self):
        code = self._run([], self._fleet())
        self.assertEqual(code, cli.EXIT_OK)
        cli.runner.run_grid.assert_not_called()

    def test_the_corner_export_is_not_consulted_for_a_decks_manifest(self):
        """The analyses here begin with `setseed`; the corner engine would
        refuse them, and deck transport has nothing to re-express."""
        self.assertEqual(self._run([], self._fleet()), cli.EXIT_OK)

    def test_without_the_flag_the_same_manifest_is_refused_by_the_corner_export(self):
        tb_json = self.experiment / "testbench" / "tb.json"
        manifest = json.loads(tb_json.read_text())
        del manifest["klt_decks"]
        tb_json.write_text(json.dumps(manifest))
        cli.batch_mod.submit_decks.side_effect = None
        self.assertEqual(self._run([], AssertionError("must not submit"), export="real"),
                         cli.EXIT_ENVIRONMENT)

    def test_a_failed_deck_submit_never_falls_back_to_local(self):
        code = self._run([], batch.BatchError("no capacity"))
        self.assertEqual(code, cli.EXIT_ENVIRONMENT)
        cli.runner.run_grid.assert_not_called()

    def _fleet_decks(self, seen):
        """:meth:`_fleet`, keeping in ``seen`` the decks klt was handed."""
        inner = self._fleet()

        def submit(request_path, outdir, requested, klt_cmd="klt", pdk_root=None):
            request = json.loads(request_path.read_text())
            seen.update({d["id"]: (request_path.parent / d["deck"]).read_text()
                         for d in request["decks"]})
            return inner(request_path, outdir, requested, klt_cmd, pdk_root)

        return submit

    def test_the_save_list_is_derived_once_and_reaches_every_deck(self):
        """Issue #1451: under ``--save-measured-vectors`` the manifest is
        scanned once, in preflight, and that one list is composed into every
        transported deck -- byte for byte what the per-deck derivation of a
        direct ``build_deck_request`` call gives."""
        seen = {}
        with mock.patch.object(runner, "measured_vectors", wraps=runner.measured_vectors) as scan:
            self.assertEqual(self._run(["--save-measured-vectors"], self._fleet_decks(seen)),
                             cli.EXIT_OK)
        self.assertEqual(scan.call_count, 1, "one derivation per invocation, not one per deck")
        tb = testbench.load(self.experiment)
        points = corners.build_grid(corners.resolve_corners(["tt", "ss"]), [27.0], [3.3])
        self.assertEqual(sorted(seen), sorted(p.corner_id for p in points))
        self.assertEqual(seen, batch.build_deck_request(
            tb, self.pdk, points, timeout_s=cli.build_parser().parse_args(["x"]).timeout,
            save_measured=True,
        ).decks)
        for deck in seen.values():
            self.assertIn("  save v(out)", deck.splitlines())

    def test_an_empty_save_list_composes_no_save_line_but_the_caveat_still_goes_by_the_flag(self):
        """A deck request has no ``save_mode`` to key on, so deck transport's
        runner caveat goes by the flag, as before: a skewed fleet runner
        refuses a run that asked for the list -- also when the manifest's
        list is empty, which composes no ``save`` line. Without the flag the
        same skew is a caveat on the record, never a refusal."""
        self._edit_manifest(measure={"n": "n"})
        skewed = dict(FLEET_JOB, runner_compatibility="mismatch", runner_klt_version="0.5.0")
        seen = {}
        fleet = self._fleet_decks(seen)

        def skew(request_path, outdir, requested, klt_cmd="klt", pdk_root=None):
            report = fleet(request_path, outdir, requested, klt_cmd, pdk_root)
            report["environment"]["remote"] = skewed
            return report

        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(self._run(["--save-measured-vectors"], skew), cli.EXIT_ENVIRONMENT)
        self.assertIn("--save-measured-vectors", err.getvalue())
        self.assertEqual(len(seen), 2)
        for deck in seen.values():
            self.assertNotIn("  save ", deck.splitlines())
        self.assertEqual(self._run([], skew), cli.EXIT_OK)

    def test_mixed_fleet_engines_require_an_explicit_override_naming_the_corner(self):
        for second, found in (("42", "42"), (None, "unknown")):
            fleet = self._fleet(("46", second))
            with self.subTest(version=second), contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(self._run([], fleet), cli.EXIT_ENVIRONMENT)
                self.assertIn("ss_27c_3.30v", err.getvalue())
                with mock.patch.object(report, "build_record", wraps=report.build_record) as record:
                    self.assertEqual(self._run(["--allow-toolchain-drift"], fleet), cli.EXIT_OK)
                summary = record.call_args.kwargs["toolchain"]
                self.assertTrue(summary["drift_allowed"])
                self.assertEqual([d["found"] for d in summary["drift"]], [found])
                self.assertIn("ss_27c_3.30v", summary["drift"][0]["detail"])
                versions = record.call_args.kwargs["execution"]["engine_version"]
                self.assertEqual(set(versions.split(", ")), {"46", found})
                self.assertIn(f"ngspice-{versions}", record.call_args.kwargs["ngspice"])

    def test_a_recording_run_files_the_decks_as_snapshots_and_the_report_beside_the_logs(self):
        """The evidence-writing path (no ``--no-write``). Regression: a local
        name shadowed the ``report`` module here, after the fleet run had
        already been paid for, and no test ran this path."""
        args = cli.build_parser().parse_args(
            [str(self.experiment), "--subset-reason", "test", "--backend", "batch", "--quiet"])
        tb = testbench.load(self.experiment)
        points = corners.build_grid(corners.resolve_corners(["tt", "ss"]), [27.0], [3.3])
        workdir = self.root / "work" / "rid"
        log_dir = self.root / "stage" / "exp" / "corners" / "rid"
        stage_exp = self.root / "stage" / "exp"
        with mock.patch.object(cli.batch_mod, "submit_decks", side_effect=self._fleet()), \
                mock.patch.object(cli, "WORK_DIR", self.root / "work"), \
                counted_log_writes() as writes:
            results, execution, label, drifts = cli._run_decks_through_klt(
                args, tb, self.pdk, points, workdir, log_dir, stage_exp, "rid",
                False, lambda result: None, PINS,
            )
        self.assertEqual([r.status for r in results], ["ok", "ok"])
        snap = stage_exp / report.SNAPSHOT_DIR
        self.assertEqual(
            sorted(p.name for p in snap.iterdir()),
            sorted(f"rid.deck.{p.corner_id}.spice" for p in points),
        )
        self.assertIn("setseed 20260731", (snap / f"rid.deck.{points[0].corner_id}.spice").read_text())
        stored = sorted(p.name for p in log_dir.iterdir())
        self.assertEqual(
            stored,
            sorted(["klt-request.json", "klt-report.json"] + [f"{p.corner_id}.log" for p in points]),
        )
        self.assertEqual(len(json.loads((log_dir / "klt-request.json").read_text())["decks"]), 2)
        self.assertEqual(json.loads((log_dir / "klt-report.json").read_text())["unit_count"], 2)
        # A recorded run's logs are staged, each written once (issue #1514).
        self.assertEqual(writes, {log_dir / f"{p.corner_id}.log": 1 for p in points})
        for point in points:
            self.assertEqual((log_dir / f"{point.corner_id}.log").read_text(),
                             "m_n = 3\nm_vout_mv = 1.5\n\n")
        self.assertEqual(label, "ngspice-46 (run by aws-batch-fleet, job klt-sim-deckjob01)")
        self.assertEqual(drifts, [])
        self.assertEqual(execution["units"], {
            "decks": 2, "reported": 2, "with_transcript": 2, "deck_sha256_match": 2,
            "worker_record": 2, "worker_record_match": 2})

    def _recorded(self, fleet, code=cli.EXIT_OK):
        """``cli.run`` against ``fleet``: the record's point results and
        execution block, as ``report.build_record`` received them."""
        with mock.patch.object(report, "build_record", wraps=report.build_record) as record:
            self.assertEqual(self._run([], fleet), code)
        kwargs = record.call_args.kwargs
        return kwargs["results"], kwargs["execution"]

    def test_the_report_is_read_once_for_the_scorer_and_the_summary(self):
        """Regression (issues #1330, #1438): the report used to be attested
        in one pass and scored in another, loading each unit's streams
        twice -- presence first, text second -- so a stream that vanished in
        between was counted as present yet scored as missing. The scoring
        pass is now the only one: per unit its streams are loaded once (that
        text is checked, scored and retained) and its worker record read
        once; the attestation it returns is the one the summary counts.

        It is the only writer too (issue #1514): under ``--no-write`` each
        log goes to the run's work directory, once."""
        produced = []
        score_points = batch.deck_results  # captured: patching cli.batch_mod patches batch too

        def scored(*args, **kwargs):
            results, attestation = score_points(*args, **kwargs)
            produced.append(attestation)
            return results, attestation

        self.assertFalse(hasattr(batch, "check_units"), "the separate attestation pass is gone")
        with mock.patch.object(batch, "_unit_transcript", wraps=batch._unit_transcript) as streams, \
                mock.patch.object(batch, "_worker_record", wraps=batch._worker_record) as records, \
                mock.patch.object(cli.batch_mod, "deck_results", side_effect=scored) as score, \
                mock.patch.object(cli.batch_mod, "deck_execution_summary",
                                  wraps=batch.deck_execution_summary) as summary, \
                counted_log_writes() as writes:
            results, execution = self._recorded(self._fleet())
        workdir, = (self.root / "work" / "exp").iterdir()
        self.assertEqual(writes, {workdir / f"{r.point.corner_id}.log": 1 for r in results})
        for log in writes:
            self.assertEqual(log.read_text(), "m_n = 3\nm_vout_mv = 1.5\n\n")
        self.assertEqual(score.call_count, 1)
        self.assertNotIn("attestation", score.call_args.kwargs)
        self.assertEqual(streams.call_count, 2, "one transcript load per point")
        self.assertEqual(records.call_count, 2, "one worker-record read per point")
        self.assertEqual(summary.call_count, 1)
        self.assertIs(summary.call_args.kwargs["attestation"], produced[0])
        self.assertEqual(sorted(produced[0].units), ["ss_27c_3.30v", "tt_27c_3.30v"])
        self.assertEqual([r.status for r in results], ["ok", "ok"])
        self.assertEqual(execution["units"], {
            "decks": 2, "reported": 2, "with_transcript": 2, "deck_sha256_match": 2,
            "worker_record": 2, "worker_record_match": 2})

    def test_the_stream_count_agrees_with_the_scored_points_on_an_incomplete_run(self):
        """The agreement the single pass buys (issue #1438): on the same
        incomplete fleet result, each unit's streams are still loaded once,
        the stream-less point is an ``error`` with no transcript, and the
        summary counts exactly the points that were scored with one."""
        def fleet(request_path, outdir, requested, klt_cmd="klt", pdk_root=None):
            collected = self._fleet()(request_path, outdir, requested, klt_cmd)
            (outdir / "tt_27c_3.30v" / "stdout.bin").unlink()
            (outdir / "ss_27c_3.30v" / "unit.json").unlink()
            return collected

        with mock.patch.object(batch, "_unit_transcript", wraps=batch._unit_transcript) as streams, \
                mock.patch.object(batch, "_worker_record", wraps=batch._worker_record) as records:
            results, execution = self._recorded(fleet, code=cli.EXIT_SIM_ERROR)
        self.assertEqual(streams.call_count, 2, "one transcript load per point")
        self.assertEqual(records.call_count, 1, "the stream-less unit's record is not read")
        self.assertEqual([r.status for r in results], ["error", "error"])
        self.assertIn("no transcript", results[0].message)
        self.assertIn("unit.json", results[1].message)
        self.assertEqual(execution["units"], {
            "decks": 2, "reported": 2, "with_transcript": 1, "deck_sha256_match": 1,
            "worker_record": 0, "worker_record_match": 0})

    def test_a_unit_without_its_streams_is_counted_as_it_is_scored(self):
        """The agreement check on an incomplete run: the stream-less unit is
        an ``error`` point, and the summary counts that same unit -- and only
        that one -- as transcript-less, from the one attestation."""
        def fleet(request_path, outdir, requested, klt_cmd="klt", pdk_root=None):
            collected = self._fleet()(request_path, outdir, requested, klt_cmd)
            (outdir / "tt_27c_3.30v" / "stdout.bin").unlink()
            return collected

        results, execution = self._recorded(fleet, code=cli.EXIT_SIM_ERROR)
        self.assertEqual([r.status for r in results], ["error", "ok"])
        self.assertIn("no transcript", results[0].message)
        self.assertEqual(results[1].measurements, {"n": 3.0, "vout_mv": 1.5})
        self.assertEqual(execution["units"], {
            "decks": 2, "reported": 2, "with_transcript": 1, "deck_sha256_match": 1,
            "worker_record": 1, "worker_record_match": 1})

    def test_a_unit_with_mismatched_worker_evidence_is_counted_as_it_is_scored(self):
        """The same agreement for a worker record that names another deck:
        the deck hash klt reported still matches, so the point is lost on the
        worker's evidence alone and the summary says exactly that."""
        def fleet(request_path, outdir, requested, klt_cmd="klt", pdk_root=None):
            collected = self._fleet()(request_path, outdir, requested, klt_cmd)
            path = outdir / "ss_27c_3.30v" / "unit.json"
            key = json.loads(path.read_text())
            key["key"]["deck_sha256"] = "0" * 64
            path.write_text(json.dumps(key))
            return collected

        results, execution = self._recorded(fleet, code=cli.EXIT_SIM_ERROR)
        self.assertEqual([r.status for r in results], ["ok", "error"])
        self.assertIn("0" * 64, results[1].message)
        self.assertEqual(results[1].measurements, {})
        self.assertEqual(execution["units"], {
            "decks": 2, "reported": 2, "with_transcript": 2, "deck_sha256_match": 2,
            "worker_record": 2, "worker_record_match": 1})

    def test_switch_before_staging_keeps_the_selected_bundle_at_the_same_revision(self):
        self._check_pdk_switch(before_staging=True, replacement_revision=PINNED_PDK)

    def test_switch_after_submit_keeps_the_staged_bundles_revision(self):
        self._check_pdk_switch(before_staging=False, replacement_revision="1" * 40)

    def _check_pdk_switch(self, *, before_staging, replacement_revision):
        store = self.root / "store"
        for key, revision in (("a", PINNED_PDK), ("b", replacement_revision)):
            tree = make_pdk(store / key / "gf180mcuD")
            tree.model_lib.write_bytes(f"* bundle {key}\n".encode())
            (tree.path / "SOURCES").write_text(f"open_pdks {revision}\n")
            (tree.path.parent / ".pdk-store.json").write_text(json.dumps({
                "name": "gf180mcu", "sha256": key * 64, "version": revision,
            }))
        link = self.root / "linked" / "gf180mcuD"
        link.parent.mkdir()
        link.symlink_to(store / "a" / "gf180mcuD")
        self.pdk = Pdk(path=link, variant="gf180mcuD", source="test")

        def switch_install():
            link.unlink()
            link.symlink_to(store / "b" / "gf180mcuD")

        build_decks = batch.build_deck_request
        fleet = self._fleet()
        build_record = report.build_record

        def stage(*args, **kwargs):
            if before_staging:
                switch_install()
            return build_decks(*args, **kwargs)

        def submit(request_path, outdir, requested, klt_cmd="klt", pdk_root=None):
            inputs = json.loads(request_path.read_text())["decks"][0]["inputs"]
            model = next(i["name"] for i in inputs if i["name"].endswith("sm141064.ngspice"))
            self.assertEqual((request_path.parent / model).read_bytes(), b"* bundle a\n")
            result = fleet(request_path, outdir, requested, klt_cmd)
            if not before_staging:
                switch_install()
            return result

        def check_record(**kwargs):
            record = build_record(**kwargs)
            pdk = record["environment"]["pdk"]
            self.assertEqual(link.resolve(), (store / "b" / "gf180mcuD").resolve())
            # The install is bound by its bundle, never by its path (#1252):
            # `a` was selected, `b` is what the link points at now.
            self.assertNotIn("path", pdk)
            self.assertNotIn(str(store), json.dumps(pdk))
            self.assertEqual(pdk["installer"]["bundle_sha256"], "a" * 64)
            self.assertEqual(pdk["open_pdks_version"], PINNED_PDK)
            self.assertEqual(pdk["pin_status"], "match")
            return record

        with mock.patch.object(batch, "build_deck_request", side_effect=stage), \
                mock.patch.object(report, "build_record", side_effect=check_record) as record:
            self.assertEqual(self._run([], submit), cli.EXIT_OK)
            record.assert_called_once()

    def test_the_split_knobs_ride_in_the_requests_batch_block(self):
        seen = {}

        def submit(request_path, outdir, requested, klt_cmd="klt", pdk_root=None):
            seen["batch"] = json.loads(request_path.read_text()).get("batch")
            return deck_report([], engine_version="46")

        self._run(["--max-units-per-job", "5", "--max-concurrent-jobs", "2"], submit)
        self.assertEqual(seen["batch"], {"max_units_per_job": 5, "max_concurrent_jobs": 2})

    def test_the_pool_bound_rides_in_the_deck_requests_options(self):
        """Issue #1445: deck transport is bounded by the same flags, in the
        request's ``options`` -- where klt reads a deck list's pool width."""
        seen = {}

        def submit(request_path, outdir, requested, klt_cmd="klt", pdk_root=None):
            seen["options"] = json.loads(request_path.read_text()).get("options")
            return deck_report([], engine_version="46")

        self._run([], submit)
        self.assertEqual(seen["options"], {"timeout_s": self._args([]).timeout})
        self._run(["--max-workers", "4", "--mem-per-worker-mb", "3072"], submit)
        self.assertEqual(seen["options"], {
            "timeout_s": self._args([]).timeout, "max_workers": 4, "mem_per_worker_mb": 3072.0})


class CliSaveListTests(_MockedCliTestCase):
    """``--save-measured-vectors`` through ``cli.run`` (issue #1451): the
    list is derived once per invocation, in preflight, and every deck of the
    local route is composed from it; the PDK, the pins and ngspice mocked."""

    MANIFEST = {"analyses": ["op"], "measure": {"vout": "v(out)"},
                "temperatures_c": [27], "supply_tolerance": 0.0, "corners": ["tt", "ss"]}

    @staticmethod
    def _ngspice_stand_in(**effect):
        """A ``subprocess.run`` that intercepts ``ngspice -b`` alone with
        ``effect`` (a mock's return value or side effect); every other child
        -- the git calls the record's provenance makes -- runs for real."""
        real_run = subprocess.run
        intercepted = mock.Mock(**effect)

        def run(cmd, *args, **kwargs):
            if [str(a) for a in cmd][:1] == ["ngspice"]:
                return intercepted(cmd, *args, **kwargs)
            return real_run(cmd, *args, **kwargs)

        return run

    def _run_local(self, extra, stdout):
        """``cli.run`` on the local route with the real ``run_grid`` and a
        canned ngspice transcript. Returns ``(code, decks by corner id)``."""
        real_grid = runner.run_grid
        completed = subprocess.CompletedProcess(args=["ngspice"], returncode=0,
                                                stdout=stdout, stderr="")
        self._start_cli_patches([
            mock.patch.object(cli.runner, "run_grid", wraps=real_grid),
            mock.patch.object(runner.subprocess, "run",
                              side_effect=self._ngspice_stand_in(return_value=completed)),
            mock.patch.dict(cli.os.environ, {"KLT_SIM_BACKEND": ""}, clear=False),
        ])
        code = cli.run(self._args(["--backend", "local", "--allow-local-grid", *extra]))
        return code, {path.stem: path.read_text()
                      for path in (self.root / "work").rglob("*.spice")}

    def _decks(self, tb, **kw):
        points = corners.build_grid(corners.resolve_corners(["tt", "ss"]), [27.0], [3.3])
        return {p.corner_id: runner.compose_deck(tb, self.pdk, p, **kw) for p in points}

    def test_the_local_route_composes_every_deck_from_the_one_derived_list(self):
        """One manifest scan for the grid, not one per point; each deck
        ``ngspice -b`` read carries the list, byte for byte the deck the
        per-point derivation gives."""
        with mock.patch.object(runner, "measured_vectors", wraps=runner.measured_vectors) as scan:
            code, decks = self._run_local(["--save-measured-vectors"], "m_vout = 1.0\n")
        self.assertEqual(code, cli.EXIT_OK)
        self.assertEqual(scan.call_count, 1, "one derivation per invocation, not one per point")
        expected = self._decks(testbench.load(self.experiment), save_measured_only=True)
        self.assertEqual(decks, expected)
        self.assertIn("  save v(out)", decks["tt_27c_3.30v"].splitlines())

    def test_an_empty_save_list_composes_the_unflagged_decks(self):
        """The flag on a manifest that reads no ``v(node)`` is a validated
        ``[]``: still one scan, and no deck changes."""
        self._edit_manifest(measure={"vdd": "vdd_val"})
        with mock.patch.object(runner, "measured_vectors", wraps=runner.measured_vectors) as scan:
            code, decks = self._run_local(["--save-measured-vectors"], "m_vdd = 3.3\n")
        self.assertEqual(code, cli.EXIT_OK)
        self.assertEqual(scan.call_count, 1)
        self.assertEqual(decks, self._decks(testbench.load(self.experiment)))
        self.assertEqual(len(decks), 2)

    def test_without_the_flag_the_manifest_is_never_scanned(self):
        with mock.patch.object(runner, "measured_vectors",
                               side_effect=AssertionError("scanned")) as scan:
            code, decks = self._run_local([], "m_vout = 1.0\n")
        self.assertEqual(code, cli.EXIT_OK)
        scan.assert_not_called()
        self.assertEqual(decks, self._decks(testbench.load(self.experiment)))

    def test_an_unsupported_reference_is_refused_once_before_anything_launches_on_every_route(self):
        """The preflight derivation is the only one: on a manifest the list
        cannot express, every route exits 3 with the diagnostic -- before a
        point runs, a request is staged or a deck is composed."""
        self._edit_manifest(measure={"iq": "-i(v1)"})
        self._start_cli_patches([
            mock.patch.object(cli.batch_mod, "submit_set", side_effect=AssertionError("submitted")),
            mock.patch.object(cli.batch_mod, "submit_decks", side_effect=AssertionError("submitted")),
            mock.patch.object(runner.subprocess, "run",
                              side_effect=self._ngspice_stand_in(side_effect=AssertionError("ran ngspice"))),
        ])
        for route, extra in (("local", ["--backend", "local", "--allow-local-grid"]),
                             ("corner", ["--backend", "batch"]),
                             ("decks", ["--backend", "batch"])):
            with self.subTest(route=route):
                if route == "decks":
                    self._edit_manifest(klt_decks=True)
                with mock.patch.object(runner, "measured_vectors",
                                       wraps=runner.measured_vectors) as scan, \
                        contextlib.redirect_stderr(io.StringIO()) as err:
                    code = cli.run(self._args([*extra, "--save-measured-vectors"]))
                self.assertEqual(code, cli.EXIT_ENVIRONMENT)
                self.assertEqual(scan.call_count, 1, "the refusing derivation is the only one")
                self.assertIn("error: --save-measured-vectors: measure expression references a "
                              "vector the save list cannot cover: '-i(v1)'", err.getvalue())
        self.assertEqual(list((self.root / "work").rglob("*.spice")), [])


class CliPdkRootTests(_MockedCliTestCase):
    """Issue #1343, through ``cli.run`` with the fixture-based CLI patches
    (``find_pdk``, ``load_pins`` and the other stand-ins of
    ``_start_cli_patches``) and the klt process launch stubbed. Real
    discovery is exercised separately, by the dry runs in the verification
    record.

    klt reads ``$PDK_ROOT`` for the client PDK stamp it compares with the
    worker's, and its own search order is not the harness's. Every ``klt sim``
    child the harness starts -- the ``--batch-set`` launch of the corner path,
    the single ``klt sim`` of deck transport, and each per-request launch of
    the ``remote`` backend -- is therefore started with a root under which
    ``<variant>`` is the tree the harness captured, whatever ``PDK_ROOT`` the
    host inherited: the captured directory's parent when that directory is
    named for the variant, else a run-private root holding a variant-named
    link to it (``batch.klt_pdk_root``).
    """

    MANIFEST = {"analyses": ["op"], "measure": {"vout": "v(out)"},
                "temperatures_c": [27], "supply_tolerance": 0.0, "corners": ["tt", "ss"]}
    THREE_SUPPLIES = {**MANIFEST, "supply_tolerance": 0.1}
    DECKS = {**DECK_MANIFEST, "temperatures_c": [27], "supply_tolerance": 0.0,
             "corners": ["tt", "ss"]}

    def setUp(self):
        super().setUp()
        conflicting_pdk_root(self)
        self.launches = []
        self.selected_root = self.pdk.path.resolve().parent

    def _launch(self, answer):
        """Stub ``subprocess.run``: a ``klt`` invocation is recorded with the
        environment it was given and answered by ``answer(cmd)``; anything
        else (git, for the record's provenance) runs for real."""
        real_run = subprocess.run

        def run(cmd, *args, **kwargs):
            if not str(cmd[0]).endswith("klt"):
                return real_run(cmd, *args, **kwargs)
            self.launches.append((list(cmd), kwargs.get("env")))
            return answer(cmd)

        patch = mock.patch.object(batch.subprocess, "run", side_effect=run)
        patch.start()
        self.addCleanup(patch.stop)

    def _corner_report(self, supply):
        return {
            "status": "not_checked",
            "corners": [klt_corner(p, 27, supply, measurements={"vout": 1.0},
                                   artifacts=make_artifacts(self.root, f"{p}-{supply:g}"))
                        for p in ("tt", "ss")],
            "environment": {"engine_version": "46", "remote": {
                "provider": "aws-batch-fleet", "job_id": "j", "runner_compatibility": "match"}},
            "provenance": {"klt_version": "0.6.0",
                           "pdk": {"name": "gf180mcuD", "version": f"open_pdks {PINNED_PDK}"}},
        }

    @staticmethod
    def _supply_of(request_path):
        """The ``vdd_val`` a corner request's body binds: the supply it sweeps."""
        request = json.loads(Path(request_path).read_text())
        body = (Path(request_path).parent / request["netlist"]).read_text()
        return float(next(line.split("=", 1)[1] for line in body.splitlines()
                          if line.startswith(".param vdd_val=")))

    def _proc(self, payload):
        return mock.Mock(stdout=json.dumps(payload), stderr="", returncode=0)

    def _batch_set(self, cmd):
        """Answer ``klt sim --batch-set`` the way klt does: one report file per
        request under ``--outdir``, and the envelope that lists them."""
        outdir = Path(cmd[cmd.index("--outdir") + 1])
        entries = []
        for index, request in enumerate(cmd[3:cmd.index("--outdir")]):
            path = outdir / Path(request).stem / "report.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(self._corner_report(self._supply_of(request))))
            entries.append({"index": index, "status": "pass", "report": str(path), "error": None})
        return self._proc({"schema_version": 1, "status": "pass", "requests": entries})

    def _deck_sim(self, cmd):
        """Answer deck transport's ``klt sim``: collect each deck the way klt does."""
        request_path = Path(cmd[2])
        outdir = Path(cmd[cmd.index("--outdir") + 1])
        request = json.loads(request_path.read_text())
        build = batch.DeckRequest(
            request, {d["id"]: (request_path.parent / d["deck"]).read_text() for d in request["decks"]},
            {i["name"]: request_path.parent / i["name"] for i in request["decks"][0]["inputs"]},
            "0" * 64,
        )
        units = [
            deck_unit(outdir, d["id"], build.decks[d["id"]], "m_n = 3\nm_vout_mv = 1.5\n",
                      inputs={name: batch._sha256_raw(path.read_bytes())
                              for name, path in build.staged.items()})
            for d in request["decks"]
        ]
        return self._proc(deck_report(units, remote=dict(FLEET_JOB)))

    def _run(self, extra, answer):
        self._start_cli_patches()
        self._launch(answer)
        code = cli.run(self._args(extra))
        self.assertEqual(code, cli.EXIT_OK)
        cli.runner.run_grid.assert_not_called()
        return [cmd for cmd, _ in self.launches]

    def _assert_launches(self, backend):
        """Every launch: ``backend``, the capacity wait, no ``--pdk-root``, the
        selected root in ``PDK_ROOT``, and nothing else changed -- in the child
        or, afterwards, in the parent."""
        self.assertTrue(self.launches)
        for cmd, env in self.launches:
            self.assertEqual(cmd[1], "sim")
            self.assertEqual(cmd[cmd.index("--backend") + 1] if "--backend" in cmd else "batch",
                             backend)
            self.assertEqual(cmd[cmd.index("--wait-for-capacity") + 1], str(batch.CAPACITY_WAIT_S))
            self.assertNotIn("--pdk-root", cmd)
            assert_child_env(self, env, self.selected_root)

    def _assert_requests_portable(self, *more_host_paths):
        """Every request the run laid down names the variant, never the install."""
        requests = [path for klt_dir in (self.root / "work").rglob("klt")
                    for path in klt_dir.glob("vdd*.json") if ".report." not in path.name]
        requests += list((self.root / "work").rglob("klt-decks/decks.json"))
        self.assertTrue(requests)
        for path in requests:
            text = path.read_text()
            self.assertNotIn("pdk_root", text, path.name)
            for host_path in (self.selected_root, self.selected_root / self.pdk.variant,
                              *more_host_paths):
                self.assertNotIn(str(host_path), text, path.name)
            self.assertEqual(json.loads(text)["models"]["pdk"], self.pdk.variant)

    def test_the_batch_set_launch_carries_the_selected_install_root(self):
        [cmd] = self._run(["--backend", "batch"], self._batch_set)
        self.assertEqual(cmd[:3], ["klt", "sim", "--batch-set"])
        self.assertNotIn("--backend", cmd)  # --batch-set is always batch
        self._assert_launches("batch")
        self._assert_requests_portable()

    def test_the_deck_transport_launch_carries_the_selected_install_root(self):
        make_tb(self.root, self.DECKS)
        [cmd] = self._run(["--backend", "batch"], self._deck_sim)
        self.assertNotIn("--batch-set", cmd)
        self._assert_launches("batch")
        self._assert_requests_portable()

    def test_the_remote_backend_launches_every_request_with_the_selected_install_root(self):
        make_tb(self.root, self.THREE_SUPPLIES)
        cmds = self._run(["--backend", "remote"],
                         lambda cmd: self._proc(self._corner_report(self._supply_of(cmd[2]))))
        self.assertEqual(len(cmds), 3)
        self._assert_launches("remote")

    def _linked_install(self):
        """The variant reached through a link, plus a second install carrying
        another revision's ``SOURCES``; returns ``(link, other_store)``."""
        store = make_pdk(self.root / "store" / "gf180mcuD")
        other = make_pdk(self.root / "other" / "gf180mcuD")
        (other.path / "SOURCES").write_text("open_pdks " + "c6d73a35" * 5 + "\n")
        link = self.root / "linked" / "gf180mcuD"
        link.parent.mkdir()
        link.symlink_to(store.path)
        self.pdk = Pdk(path=link, variant="gf180mcuD", source="test")
        self.selected_root = store.path.parent
        return link, other

    def _observing(self, answer, move=None):
        """Answer a launch after ``move()`` (a link switch, when given), and
        record what klt would find at ``$PDK_ROOT/<variant>`` at that moment:
        the directory it reaches and that tree's ``SOURCES`` text."""
        self.client_trees, self.client_sources = [], []

        def observed(cmd):
            if move is not None:
                move()
            variant_dir = Path(self.launches[-1][1]["PDK_ROOT"]) / self.pdk.variant
            self.client_trees.append(Path(os.path.realpath(variant_dir)))
            self.client_sources.append((variant_dir / "SOURCES").read_text())
            return answer(cmd)
        return observed

    @staticmethod
    def _repoint(link, target):
        link.unlink()
        link.symlink_to(target)

    def _switching(self, link, other, answer):
        """Answer a launch after moving the variant link to ``other``, and
        record the ``SOURCES`` text klt would read through the child's root."""
        return self._observing(answer, move=lambda: self._repoint(link, other.path))

    def test_the_root_is_the_captured_install_not_the_variant_link(self):
        link, other = self._linked_install()
        self._run(["--backend", "batch"], self._batch_set)
        self._assert_launches("batch")

    def test_a_link_moved_after_capture_does_not_change_the_batch_set_stamp(self):
        link, other = self._linked_install()
        self._run(["--backend", "batch"], self._switching(link, other, self._batch_set))
        self.assertEqual(self.client_sources, [f"open_pdks {PINNED_PDK}\n"])
        self._assert_launches("batch")

    def test_a_link_moved_after_capture_does_not_change_the_deck_stamp(self):
        link, other = self._linked_install()
        make_tb(self.root, self.DECKS)
        self._run(["--backend", "batch"], self._switching(link, other, self._deck_sim))
        self.assertEqual(self.client_sources, [f"open_pdks {PINNED_PDK}\n"])
        self._assert_launches("batch")

    def test_a_link_moved_after_capture_does_not_change_the_remote_stamps(self):
        link, other = self._linked_install()
        make_tb(self.root, self.THREE_SUPPLIES)
        self._run(["--backend", "remote"], self._switching(
            link, other, lambda cmd: self._proc(self._corner_report(self._supply_of(cmd[2])))))
        self.assertEqual(self.client_sources, [f"open_pdks {PINNED_PDK}\n"] * 3)

    def _revision_named_install(self, store="active"):
        """The variant link the resolver accepts, pointing at a directory named
        for its revision rather than for the variant (``active/gf180mcuD ->
        <store>/gf180mcuD-<rev>``), beside a tree carrying another revision's
        ``SOURCES``; returns ``(link, captured, other)``."""
        captured = make_pdk(self.root / store / f"gf180mcuD-{PINNED_PDK[:8]}").path.resolve()
        other = make_pdk(self.root / store / "gf180mcuD-c6d73a35").path
        (other / "SOURCES").write_text("open_pdks " + "c6d73a35" * 5 + "\n")
        link = self.root / "active" / "gf180mcuD"
        link.parent.mkdir(exist_ok=True)
        link.symlink_to(captured)
        self.pdk = Pdk(path=link, variant="gf180mcuD", source="test")
        return link, captured, other

    def _assert_children_read(self, captured, backend, launches=1):
        """Every child reached ``captured`` at ``$PDK_ROOT/<variant>`` and read
        the pinned ``SOURCES`` there, through one run-private root that is gone
        once the run returns; the rest of each launch is as for any install."""
        self.assertEqual(self.client_trees, [captured] * launches)
        self.assertEqual(self.client_sources, [f"open_pdks {PINNED_PDK}\n"] * launches)
        roots = {env["PDK_ROOT"] for _, env in self.launches}
        self.assertEqual(len(roots), 1, roots)
        self.selected_root = Path(roots.pop())
        self.assertNotIn(self.selected_root, (captured.parent, self.pdk.path.parent))
        self.assertFalse(os.path.lexists(self.selected_root))
        self.assertEqual((captured / "SOURCES").read_text(), f"open_pdks {PINNED_PDK}\n")
        self._assert_launches(backend)

    def _remote_answer(self, cmd):
        return self._proc(self._corner_report(self._supply_of(cmd[2])))

    # ``active/gf180mcuD -> store/gf180mcuD-<rev>``: the captured directory's
    # parent holds no ``gf180mcuD`` at all, so as ``PDK_ROOT`` it would leave
    # klt no ``SOURCES`` to stamp (``not_comparable``) with no link ever moving.

    def test_a_revision_named_target_is_what_the_batch_set_child_reads(self):
        link, captured, _ = self._revision_named_install(store="store")
        self._run(["--backend", "batch"], self._observing(self._batch_set))
        self._assert_children_read(captured, "batch")
        self._assert_requests_portable(captured, link)

    def test_a_revision_named_target_is_what_the_deck_child_reads(self):
        link, captured, _ = self._revision_named_install(store="store")
        make_tb(self.root, self.DECKS)
        self._run(["--backend", "batch"], self._observing(self._deck_sim))
        self._assert_children_read(captured, "batch")
        self._assert_requests_portable(captured, link)

    def test_a_revision_named_target_is_what_every_remote_child_reads(self):
        _, captured, _ = self._revision_named_install(store="store")
        make_tb(self.root, self.THREE_SUPPLIES)
        self._run(["--backend", "remote"], self._observing(self._remote_answer))
        self._assert_children_read(captured, "remote", launches=3)

    # ``active/gf180mcuD -> active/gf180mcuD-<rev>``: the captured directory's
    # parent does hold ``gf180mcuD`` -- the movable link itself -- so as
    # ``PDK_ROOT`` it would follow a link repointed after the pin check.

    def test_a_link_moved_off_a_revision_named_target_does_not_change_the_batch_set_stamp(self):
        link, captured, other = self._revision_named_install()
        self._run(["--backend", "batch"],
                  self._observing(self._batch_set, move=lambda: self._repoint(link, other)))
        self._assert_children_read(captured, "batch")

    def test_a_link_moved_off_a_revision_named_target_does_not_change_the_deck_stamp(self):
        link, captured, other = self._revision_named_install()
        make_tb(self.root, self.DECKS)
        self._run(["--backend", "batch"],
                  self._observing(self._deck_sim, move=lambda: self._repoint(link, other)))
        self._assert_children_read(captured, "batch")

    def test_a_link_moved_off_a_revision_named_target_does_not_change_the_remote_stamps(self):
        link, captured, other = self._revision_named_install()
        make_tb(self.root, self.THREE_SUPPLIES)
        self._run(["--backend", "remote"],
                  self._observing(self._remote_answer, move=lambda: self._repoint(link, other)))
        self._assert_children_read(captured, "remote", launches=3)


class SpotInterruptedMemberCliTests(_MockedCliTestCase):
    """Issue #760: one unreportable member must not discard the whole set.

    A three-member set through ``cli.run`` with klt and the PDK mocked. The
    record is captured from ``report.build_record`` rather than written: these
    tests must never touch the append-only evidence tree under ``sim/``.
    """

    MANIFEST = {"analyses": ["op"], "measure": {"vout": "v(out)"},
                "temperatures_c": [27], "supply_tolerance": 0.1, "corners": ["tt", "ss"]}
    PINNED_ENV = {"engine_version": "46", "remote": {
        "provider": "aws-batch-fleet", "job_id": "j-ok", "runner_compatibility": "match"}}
    PINNED_PROV = {"klt_version": "0.6.0",
                   "pdk": {"name": "gf180mcuD", "version": f"open_pdks {PINNED_PDK}"}}

    def setUp(self):
        super().setUp()
        self.supplies = corners.supply_points(3.3, 0.1)
        self.records = []

    def _ok_member(self, vdd, engine="46"):
        env = dict(self.PINNED_ENV)
        env["engine_version"] = engine
        return {
            "status": "pass",
            "corners": [klt_corner(p, 27, vdd, measurements={"vout": 1.0},
                                   artifacts=make_artifacts(self.root, f"{p}-{vdd}")) for p in ("tt", "ss")],
            "environment": env,
            "provenance": self.PINNED_PROV,
        }

    def _interrupted_member(self, vdd):
        """What a Spot reclaim leaves behind: error corners, and no engine banner.

        Inferred shape (the #753 report was not kept): ``corners`` present and
        all ``error``, a pinned ``provenance.pdk``, and no
        ``environment.engine_version``, which is what makes only the ngspice
        pin fire.
        """
        diag = {"severity": "error", "code": "batch_job_interrupted",
                "message": "the Spot instance running this unit was reclaimed"}
        return {
            "status": "error",
            "corners": [klt_corner(p, 27, vdd, status="error", diagnostics=[diag])
                        for p in ("tt", "ss")],
            "environment": {"remote": {"provider": "aws-batch-fleet",
                                       "job_id": "klt-sim-c84442dd528a"}},
            "provenance": self.PINNED_PROV,
        }

    def _run(self, reports_by_supply, extra=()):
        """Run the grid with one stubbed report per supply; capture the record."""
        def fake_submit(members, request_dir, outdir, requested, klt_cmd="klt", max_in_flight=None, capacity_retries=0, pdk_root=None):
            self.assertEqual([m.supply_v for m in members], self.supplies)
            return [
                batch.SupplyOutcome(m.supply_v, m.request_name,
                                    report=reports_by_supply[m.supply_v])
                for m in members
            ], None

        real_build = report.build_record

        def spy(**kwargs):
            record = real_build(**kwargs)
            self.records.append(record)
            return record

        self._start_cli_patches([
            mock.patch.object(cli.batch_mod, "submit_set", side_effect=fake_submit),
            mock.patch.object(cli.report, "build_record", side_effect=spy),
            mock.patch.dict(cli.os.environ, {"KLT_SIM_BACKEND": "batch"}, clear=False),
        ])
        return cli.run(self._args(extra))

    def _mixed_set(self, interrupted=0, engines=("46", "46", "46")):
        """The three reports, with ``interrupted`` as the reclaimed member."""
        out = {}
        for index, vdd in enumerate(self.supplies):
            out[vdd] = (self._interrupted_member(vdd) if index == interrupted
                        else self._ok_member(vdd, engine=engines[index]))
        return out

    def test_an_interrupted_member_no_longer_discards_the_set(self):
        code = self._run(self._mixed_set(interrupted=0))
        # The run is NOT refused as toolchain drift: it reaches the record and
        # exits on the four error points it genuinely has, not EXIT_ENVIRONMENT.
        self.assertEqual(code, cli.EXIT_SIM_ERROR)
        record = self.records[-1]
        self.assertEqual(record["grid"]["points_ok"], 4)
        by_vdd = {}
        for point in record["points"]:
            by_vdd.setdefault(point["vdd"], set()).add(point["status"])
        self.assertEqual(by_vdd[self.supplies[0]], {"error"})
        self.assertEqual(by_vdd[self.supplies[1]], {"ok"})
        self.assertEqual(by_vdd[self.supplies[2]], {"ok"})

    def test_the_banked_record_conforms_and_is_not_labelled_unknown(self):
        self._run(self._mixed_set(interrupted=0))
        env = self.records[-1]["environment"]
        self.assertTrue(env["toolchain"]["conforms"])
        self.assertEqual(env["toolchain"]["drift"], [])
        self.assertEqual(env["execution"]["engine_version"], "46")
        self.assertNotIn("ngspice-unknown", env["ngspice"])
        self.assertIn("ngspice-46", env["ngspice"])

    def test_the_interrupted_members_reason_survives_into_the_record(self):
        self._run(self._mixed_set(interrupted=0))
        errors = [p for p in self.records[-1]["points"] if p["status"] == "error"]
        self.assertEqual(len(errors), 2)
        self.assertTrue(all("reclaimed" in p["message"] for p in errors))

    def test_the_interrupted_member_may_be_last_in_supply_order(self):
        code = self._run(self._mixed_set(interrupted=2))
        self.assertEqual(code, cli.EXIT_SIM_ERROR)
        env = self.records[-1]["environment"]
        self.assertTrue(env["toolchain"]["conforms"])
        self.assertIn("ngspice-46", env["ngspice"])

    def test_an_unscored_members_banner_does_not_stamp_the_record(self):
        """AC 2: the identity comes from the subset the pin check covers.

        The interrupted member sorts first (2.97 V is index 0) and reports an
        off-pin ``42``. All four of its points are errors, so it is exempt
        from the pin check -- an off-pin engine is a plausible reason every
        one of them errored. If it could still name the engine, the record
        would read ``conforms: true``, carry no drift and be labelled
        ``ngspice-42`` while all four banked points ran on 46. ``sim/``
        records are append-only, so that label could never be corrected.
        """
        reports = self._mixed_set(interrupted=0)
        reports[self.supplies[0]]["environment"]["engine_version"] = "42"
        code = self._run(reports)
        self.assertEqual(code, cli.EXIT_SIM_ERROR)
        env = self.records[-1]["environment"]
        self.assertTrue(env["toolchain"]["conforms"])
        self.assertEqual(env["toolchain"]["drift"], [])
        self.assertEqual(env["execution"]["engine_version"], "46")
        self.assertIn("ngspice-46", env["ngspice"])
        self.assertNotIn("ngspice-42", env["ngspice"])
        # the unscored member's job id is still listed, as before
        self.assertIn("klt-sim-c84442dd528a", env["ngspice"])

    def test_an_unscored_members_provenance_does_not_stamp_the_record(self):
        """The top-level klt/PDK fields follow the same identity report."""
        reports = self._mixed_set(interrupted=0)
        reports[self.supplies[0]]["environment"]["engine_version"] = "42"
        reports[self.supplies[0]]["provenance"] = {
            "klt_version": "0.0.1",
            "pdk": {"name": "gf180mcuD", "version": "open_pdks deadbeef"},
        }
        self._run(reports)
        execution = self.records[-1]["environment"]["execution"]
        self.assertEqual(execution["klt_version"], "0.6.0")
        self.assertEqual(execution["pdk"]["version"], f"open_pdks {PINNED_PDK}")
        # the per-request block still reports what each member itself said
        by_supply = {r["supply_v"]: r for r in execution["requests"]}
        self.assertEqual(by_supply[self.supplies[0]]["klt_version"], "0.0.1")
        self.assertEqual(by_supply[self.supplies[1]]["klt_version"], "0.6.0")

    def test_a_scored_member_on_an_off_pin_ngspice_still_refuses_the_run(self):
        code = self._run(self._mixed_set(interrupted=0, engines=("46", "42", "46")))
        self.assertEqual(code, cli.EXIT_ENVIRONMENT)
        self.assertEqual(self.records, [])

    def test_a_scored_member_with_no_engine_identity_still_refuses_the_run(self):
        """AC 4: results that would be banked must be identifiable."""
        reports = self._mixed_set(interrupted=0)
        reports[self.supplies[1]]["environment"] = {
            "remote": dict(self.PINNED_ENV["remote"])}
        code = self._run(reports)
        self.assertEqual(code, cli.EXIT_ENVIRONMENT)
        self.assertEqual(self.records, [])

    def test_every_member_unscored_keeps_the_unchanged_note_path(self):
        """AC 5: nothing scored -> the drift is noted, not applied as a refusal."""
        reports = {v: self._interrupted_member(v) for v in self.supplies}
        code = self._run(reports)
        self.assertEqual(code, cli.EXIT_SIM_ERROR)
        env = self.records[-1]["environment"]
        self.assertFalse(env["toolchain"]["conforms"])
        self.assertEqual([d["tool"] for d in env["toolchain"]["drift"]], ["ngspice"])

    def test_allow_toolchain_drift_still_records_through_a_scored_drift(self):
        code = self._run(self._mixed_set(interrupted=0, engines=("46", "42", "46")),
                         extra=["--allow-toolchain-drift"])
        self.assertEqual(code, cli.EXIT_SIM_ERROR)
        toolchain = self.records[-1]["environment"]["toolchain"]
        self.assertTrue(toolchain["drift_allowed"])
        self.assertEqual([d["tool"] for d in toolchain["drift"]], ["ngspice"])


# --------------------------------------------------------------------------
# Issue #1373: --submit-only, then --collect from a later session
# --------------------------------------------------------------------------

REAL_RUN = subprocess.run
TERMINAL = {"done", "failed", "timeout", "cancelled"}


class FakeFleet:
    """A ``klt`` standing in for the batch fleet: ``subprocess.run`` is patched
    with it, and nothing touches a fleet.

    It answers the three ``klt sim`` forms the deferred path uses.
    ``--submit-only`` records one job per request as ``running`` and writes
    klt's receipt (and, for a sharded submit, its shard map) under ``-o``.
    ``--job-status`` reads a job's state from :attr:`jobs`, which the test
    edits between the submit and the collect. ``--attach`` lays each corner's
    deck and log under ``-o`` the way klt does and prints the member's report;
    a shard map is known by its text, so it is found wherever it has moved to.
    Every other command (git, ``klt env-provenance``) runs for real.
    """

    def __init__(self, reports):
        """``reports``: request file name -> a report, or a callable making one
        from the member's ``-o``."""
        self.reports = reports
        self.jobs: dict[str, dict] = {}
        self.targets: dict[str, str] = {}
        self.shard_maps: dict[str, str] = {}
        self.launches: list[list[str]] = []
        self.fail_submit: set[str] = set()
        self.sharded: set[str] = set()
        self.attach_error: dict[str, tuple[str, str, int]] = {}

    def __call__(self, cmd, **kwargs):
        argv = [str(a) for a in cmd]
        if argv[0] != "klt":
            return REAL_RUN(cmd, **kwargs)
        self.launches.append(argv)
        if "--submit-only" in argv:
            return self._submit(argv)
        if "--job-status" in argv:
            return self._status(argv)
        if "--attach" in argv:
            return self._attach(argv)
        raise AssertionError(f"unexpected klt argv: {argv}")

    @staticmethod
    def _flag(argv, flag):
        return argv[argv.index(flag) + 1]

    @staticmethod
    def _ok(stdout):
        return mock.Mock(stdout=json.dumps(stdout), stderr="", returncode=0)

    @staticmethod
    def _error(code, message, returncode=1):
        envelope = {"schema_version": 1, "error": {"command": "sim", "code": code,
                                                   "message": message}}
        return mock.Mock(stdout="", stderr=json.dumps(envelope), returncode=returncode)

    def _submit(self, argv):
        request = Path(argv[argv.index("sim") + 1])
        outdir = Path(self._flag(argv, "--outdir"))
        if request.name in self.fail_submit:
            return self._error("batch_no_capacity", "fleet at capacity")
        outdir.mkdir(parents=True, exist_ok=True)
        common = {
            "schema_version": 1, "status": "submitted", "bucket": "b", "region": "r",
            "launched_at": "2026-12-23T00:00:00Z", "unit_count": 5,
            "request_sha256": hashlib.sha256(request.read_bytes()).hexdigest(),
        }

        def launch():
            job_id = f"klt-sim-{len(self.jobs) + 1:012d}"
            self.jobs[job_id] = {"state": "running", "request": request.name}
            return job_id

        if request.name in self.sharded:
            manifest = outdir / "batch-shards.json"  # where klt writes it: under -o
            receipt = {**common, "sharded": True, "manifest_path": str(manifest), "shards": [
                {"index": i, "job_id": launch(), "unit_start": i * 3, "unit_count": 3}
                for i in range(2)
            ]}
            manifest.write_text(json.dumps({"request_sha256": common["request_sha256"]}))
            self.targets[str(manifest)] = request.name
            self.shard_maps[manifest.read_text()] = request.name
        else:
            job_id = launch()
            receipt = {**common, "job_id": job_id}
            self.targets[job_id] = request.name
        (outdir / "batch-receipt.json").write_text(json.dumps(receipt))
        return self._ok(receipt)

    def _status(self, argv):
        job_id = self._flag(argv, "--job-status")
        job = self.jobs.get(job_id)
        if job is None:
            return self._error("batch_job_not_found", f"no batch job '{job_id}'")
        return self._ok({"schema_version": 1, "job_id": job_id, "state": job["state"],
                         "terminal": job["state"] in TERMINAL})

    def _attach(self, argv):
        target = self._flag(argv, "--attach")
        if target in self.attach_error:
            return self._error(*self.attach_error[target])
        request_name = self.targets.get(target)
        if request_name is None and Path(target).is_file():
            request_name = self.shard_maps.get(Path(target).read_text())
        if request_name is None:
            return self._error("batch_unknown_job", f"{target} is not a job")
        report = self.reports[request_name]
        return self._ok(report(Path(self._flag(argv, "--outdir")))
                        if callable(report) else report)

    def job_of(self, request_name):
        """The job id a request was launched under (its first shard, if split)."""
        return next(job for job, entry in self.jobs.items() if entry["request"] == request_name)

    def finish(self, *request_names, state="done"):
        for entry in self.jobs.values():
            if not request_names or entry["request"] in request_names:
                entry["state"] = state

    def argv_with(self, flag):
        return [argv for argv in self.launches if flag in argv]


def fleet_report(outdir: Path, vdd: float, diag=None, engine="46", processes=("tt", "ss")):
    """A member's corner report, with each corner's deck and log laid under
    ``outdir`` as ``--attach`` installs them. ``diag`` turns every corner into
    an error carrying that diagnostic."""
    def report(outdir):
        corners = [
            klt_corner(p, 27, vdd, status="error" if diag else "pass",
                       measurements=None if diag else {"vout": 1.0},
                       diagnostics=[diag] if diag else None,
                       artifacts=make_artifacts(outdir, f"{p}-{vdd:g}"))
            for p in processes
        ]
        return {
            "schema_version": 1, "status": "error" if diag else "pass", "corners": corners,
            "environment": {"engine_version": engine, "remote": {
                "provider": "aws-batch-fleet", "job_id": f"klt-sim-{vdd:g}",
                "runner_compatibility": "match"}},
            "provenance": {"klt_version": "0.6.0",
                           "pdk": {"name": "gf180mcuD", "version": f"open_pdks {PINNED_PDK}"}},
        }
    return report


def fake_put(files, repo_root):
    """``store_mod.put_files`` stand-in: a manifest of what was staged, stored nowhere."""
    return {"schema_version": 1, "entries": [
        {"name": name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
         "size": path.stat().st_size}
        for path, name in files
    ]}, []


class DeferredHelperTests(unittest.TestCase):
    def test_receipt_jobs_names_one_job_or_every_shard(self):
        self.assertEqual(batch.receipt_jobs({"job_id": "j1"}), ["j1"])
        split = {"sharded": True, "shards": [{"job_id": "a"}, {"index": 1}, {"job_id": "c"}]}
        self.assertEqual(batch.receipt_jobs(split), ["a", "c"])

    def test_receipt_complete_refuses_a_receipt_that_names_no_job_or_half_its_shards(self):
        self.assertTrue(batch.receipt_complete({"status": "submitted", "job_id": "j1"}))
        self.assertFalse(batch.receipt_complete({"status": "submitted"}))
        self.assertFalse(batch.receipt_complete({"status": "error", "job_id": "j1"}))
        self.assertFalse(batch.receipt_complete({"status": "submitted", "job_id": "j1",
                                                 "sharded": True, "shards": [{"job_id": "a"}]}))
        self.assertFalse(batch.receipt_complete(
            {"sharded": True, "shards": [{"job_id": "a"}, {"job_id": "b"}]}))
        self.assertTrue(batch.receipt_complete(
            {"status": "submitted", "sharded": True, "manifest_path": "/x/batch-shards.json",
             "shards": [{"job_id": "a"}, {"job_id": "b"}]}))

    def test_job_finished_reads_terminal_first_then_the_known_states(self):
        self.assertTrue(batch.job_finished({"state": "failed", "terminal": True}))
        self.assertFalse(batch.job_finished({"state": "done", "terminal": False}))
        self.assertTrue(batch.job_finished({"state": "timeout"}))  # a klt without `terminal`
        for state in ("pending", "running", "interrupted", "something-new", None):
            self.assertFalse(batch.job_finished({"state": state}), state)

    def test_unfinished_units_collects_the_never_observed_codes_only(self):
        def corner(cid, *codes):
            return {"corner_id": cid, "diagnostics": [{"code": c} for c in codes]}
        report = {"corners": [
            corner("a", "batch_job_interrupted"), corner("b", "timeout"),
            corner("c", "lost_shard"), corner("d", "measurement", "engine_exit"),
            corner("e", "batch_poll_timeout"), "junk",
        ]}
        self.assertEqual(batch.unfinished_units(report), ["a", "c", "e"])
        self.assertEqual(batch.unfinished_units({"corners": [
            {"process": "tt", "temperature_c": 27, "diagnostics": [{"code": "batch_job_failed"}]}
        ]}), ["tt/27C"])

    def test_attach_target_takes_the_shard_map_from_the_members_outdir_before_the_recorded_path(
            self):
        """The map under the member's ``-o`` is the one used, over a recorded
        path that still resolves; that path is what an ``-o`` tree that lost
        its own falls back to."""
        self.assertEqual(batch.attach_target({"job_id": "j1"}, Path("/o")), "j1")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        outdir = Path(tmp.name) / "vdd0-2p97v"
        outdir.mkdir()
        local = str(outdir / "batch-shards.json")
        moved = {"sharded": True, "manifest_path": "/elsewhere/on/the/submitting/host/batch-shards.json"}
        with self.assertRaisesRegex(batch.BatchError, "shard map"):
            batch.attach_target(moved, outdir)
        (outdir / "batch-shards.json").write_text("{}")
        self.assertEqual(batch.attach_target(moved, outdir), local)
        original = Path(tmp.name) / "original" / "vdd0-2p97v"
        original.mkdir(parents=True)
        (original / "batch-shards.json").write_text("{}")
        copied = {"sharded": True, "manifest_path": str(original / "batch-shards.json")}
        self.assertEqual(batch.attach_target(copied, outdir), local)
        (outdir / "batch-shards.json").unlink()
        self.assertEqual(batch.attach_target(copied, outdir), copied["manifest_path"])

    def test_a_submission_round_trips_its_receipts_and_refuses_a_foreign_document(self):
        members = [batch.MemberSubmission(2.97, "vdd0-2p97v", "b" * 64, "r" * 64),
                   batch.MemberSubmission(3.3, "vdd1-3p3v", "c" * 64, "s" * 64)]
        sub = batch.Submission("exp", "/tb", "20261223-000000-abc1234", "2026-12-23T00:00:00+00:00",
                               {"commit": "abc"}, {"quiet": True}, "/tb/x.spice", "n" * 64,
                               "m" * 64, "gf180mcuD", PINNED_PDK, "batch", members)
        sub.record_receipt("vdd0-2p97v", {"status": "submitted", "job_id": "j0"})
        sub.record_receipt("vdd1-3p3v", {"status": "submitted", "job_id": "j1"})
        sub.finish(1.5)
        self.assertEqual(sub.launched_jobs(), ["j0", "j1"])
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / batch.SUBMISSION_NAME
        batch.write_submission(sub, path)
        self.assertEqual(batch.load_submission(Path(tmp.name)), sub)
        self.assertEqual(sub.to_dict()["members"][0]["receipt"]["job_id"], "j0")
        for foreign in ({}, {"schema": 2, "kind": "klt-sim-submit-only"},
                        {"schema": 1, "kind": "something-else"},
                        {**sub.to_dict(), "members": []}):
            path.write_text(json.dumps(foreign))
            with self.assertRaises(batch.BatchError):
                batch.load_submission(Path(tmp.name))
        path.write_text("not json")
        with self.assertRaisesRegex(batch.BatchError, "readable submission"):
            batch.load_submission(Path(tmp.name))

    def test_an_incomplete_submit_is_marked_failed_and_names_what_launched(self):
        sub = batch.Submission("exp", "/tb", "rid", "t", {}, {}, "/x", "n", "m", "v", "1", "batch",
                               [batch.MemberSubmission(2.97, "s0", "b", "r")])
        sub.record_receipt("s0", {"status": "submitted", "job_id": "j0"})
        sub.fail("member 1: no capacity", 2.0)
        self.assertEqual((sub.state, sub.error, sub.submit_wall_s),
                         (batch.SUBMISSION_FAILED, "member 1: no capacity", 2.0))
        self.assertEqual(sub.launched_jobs(), ["j0"])


class SubmitCollectTests(unittest.TestCase):
    """``--submit-only`` then ``--collect`` from a fresh invocation, through
    ``cli.main`` with the PDK, the store and the fleet mocked."""

    MANIFEST = {"analyses": ["op"], "measure": {"vout": "v(out)"},
                "temperatures_c": [27], "supply_tolerance": 0.1, "corners": ["tt", "ss"]}
    SUPPLIES = (2.97, 3.3, 3.63)
    STEMS = tuple(batch.supply_stem(i, v) for i, v in enumerate(SUPPLIES))

    def setUp(self):
        self.klt_version = "klt 0.10.0"
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.repo = self.root / "repo"
        self.pdk = make_pdk(self.root / "gf180mcuD")
        make_tb(self.repo, self.MANIFEST)
        self.experiment = self.repo / "exp"
        self.work = self.repo / "sim" / ".work"
        self.stage = self.work / ".stage"
        self.fleet = FakeFleet({
            f"{stem}.json": fleet_report(self.work / "out" / stem, v)
            for stem, v in zip(self.STEMS, self.SUPPLIES, strict=True)
        })
        self.records = []
        for patch in self._patches():
            patch.start()
            self.addCleanup(patch.stop)
        real_build = report.build_record

        def spy(**kwargs):
            record = real_build(**kwargs)
            self.records.append(record)
            return record

        build = mock.patch.object(report, "build_record", side_effect=spy)
        build.start()
        self.addCleanup(build.stop)

    def _patches(self):
        return [
            mock.patch.object(cli, "REPO_ROOT", self.repo),
            mock.patch.object(cli, "WORK_DIR", self.work),
            mock.patch.object(cli, "STAGE_DIR", self.stage),
            mock.patch.object(cli, "find_pdk", return_value=self.pdk),
            mock.patch.object(cli, "installer_tools", return_value={}),
            mock.patch.object(cli.report, "klt_env_provenance", return_value=(None, "unit test")),
            mock.patch.object(cli.toolchain_mod, "load_pins", return_value=PINS),
            mock.patch.object(cli.batch_mod, "klt_available", return_value=["klt"]),
            mock.patch.object(cli.runner, "run_grid", side_effect=AssertionError("ran locally")),
            mock.patch.object(cli.store_mod, "preflight", return_value=None),
            mock.patch.object(cli.store_mod, "put_files", side_effect=fake_put),
            mock.patch.object(cli.batch_mod, "client_version_text",
                              side_effect=lambda argv: self.klt_version),
            mock.patch.object(batch.subprocess, "run", side_effect=self.fleet),
            mock.patch.dict(cli.os.environ, {"KLT_SIM_BACKEND": "batch"}, clear=False),
        ]

    def _main(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(argv)
        return code, out.getvalue(), err.getvalue()

    def _submit(self, extra=(), quiet=("--quiet",)):
        return self._main([str(self.experiment), "--submit-only", "--subset-reason", "test",
                           *quiet, *extra])

    def _collect(self, directory, extra=(), quiet=("--quiet",)):
        return self._main(["--collect", str(directory), *quiet, *extra])

    def _submission_dir(self, out):
        return Path(next(line.split(": ", 1)[1] for line in out.splitlines()
                         if line.startswith("submission: ")))

    def _record_files(self):
        records = self.experiment / "records"
        return sorted(p.name for p in records.glob("*.md")) if records.is_dir() else []

    def _staged_bytes(self, klt_dir: Path) -> dict[str, bytes]:
        """The bodies and requests laid down under ``klt_dir``, by file name."""
        return {f"{stem}{suffix}": (klt_dir / f"{stem}{suffix}").read_bytes()
                for stem in self.STEMS for suffix in (".spice", ".json")}

    def _count_derivations(self):
        """Wrap the manifest scan behind ``--save-measured-vectors`` (issue
        #1451) to count how many times an invocation derives the list."""
        patch = mock.patch.object(runner, "measured_vectors", wraps=runner.measured_vectors)
        scan = patch.start()
        self.addCleanup(patch.stop)
        return scan

    def _skew_the_fleet(self, measurements):
        """Every member's report: a fleet runner older than the client, with
        ``measurements`` (name -> value) on each corner."""
        def skewed(vdd):
            def report(outdir):
                report = fleet_report(outdir, vdd)(outdir)
                report["environment"]["remote"] = {
                    **report["environment"]["remote"],
                    "runner_compatibility": "mismatch",
                    "runner_klt_version": "0.5.0", "client_klt_version": "0.10.0",
                }
                for corner in report["corners"]:
                    corner["measurements"] = [
                        {"name": k, "value": v, "unit": None, "status": "pass", "margin": None}
                        for k, v in measurements.items()
                    ]
                return report
            return report
        for stem, vdd in zip(self.STEMS, self.SUPPLIES, strict=True):
            self.fleet.reports[f"{stem}.json"] = skewed(vdd)

    def _assert_collected_through(self, directory, jobs=3, since=0):
        """Every job was read, and every member attached, through ``directory``:
        its requests, and the ``-o`` the submit gave each member under it.
        ``since`` skips the klt commands recorded before the collect at hand."""
        directory = Path(directory).resolve()
        launches = self.fleet.launches[since:]
        reads = [a for a in launches if "--job-status" in a]
        attaches = [a for a in launches if "--attach" in a]
        self.assertEqual((len(reads), len(attaches)), (jobs, 3))
        for argv in reads + attaches:
            self.assertEqual(Path(argv[2]).parent, directory / "klt")
        for argv in attaches:
            self.assertEqual(Path(argv[argv.index("--outdir") + 1]).parent, directory / "klt" / "out")

    def test_a_collect_from_a_session_with_another_work_dir_reads_the_submission_where_it_is(self):
        """The bodies and requests are under the directory ``--collect`` names.
        A session whose ``WORK_DIR`` is another checkout's must not go looking
        for them under its own."""
        code, out, _ = self._submit()
        directory = self._submission_dir(out)
        self.fleet.finish()
        other = self.root / "other-checkout" / "sim" / ".work"
        with mock.patch.object(cli, "WORK_DIR", other), \
                mock.patch.object(cli, "STAGE_DIR", other / ".stage"):
            code, _, err = self._collect(directory)
        self.assertEqual(code, cli.EXIT_OK, err)
        self.assertEqual(len(self.records), 1)
        self.assertEqual(self.records[0]["grid"]["points_ok"], 6)
        self.assertEqual(len(self._record_files()), 1)
        self._assert_collected_through(directory)

    def test_a_submission_moved_out_of_the_work_dir_collects_from_its_new_path(self):
        code, out, _ = self._submit()
        directory = self._submission_dir(out)
        self.fleet.finish()
        moved = self.root / "kept" / directory.name
        shutil.move(directory, moved)
        code, out, err = self._collect(moved)
        self.assertEqual(code, cli.EXIT_OK, err)
        self.assertEqual(len(self.records), 1)
        self.assertEqual(self.records[0]["grid"]["points_ok"], 6)
        self.assertEqual(len(self._record_files()), 1)
        self._assert_collected_through(moved)
        self.assertIn(f"work dir  : {moved.resolve()}", out)

    def test_a_moved_submission_keeps_its_digest_and_unfinished_job_refusals(self):
        """Relocating the directory changes where the files are read from and
        nothing else: an edited request is refused before any job is read, a
        job the fleet has not finished waits, and neither writes a record."""
        code, out, _ = self._submit()
        directory = self._submission_dir(out)
        moved = self.root / "kept" / directory.name
        shutil.move(directory, moved)
        request = moved / "klt" / f"{self.STEMS[1]}.json"
        submitted = request.read_text()
        request.write_text("{}\n")
        code, _, err = self._collect(moved)
        self.assertEqual(code, cli.EXIT_ENVIRONMENT)
        self.assertIn(f"{self.STEMS[1]}.json changed since the grid was submitted", err)
        self.assertEqual(self.fleet.argv_with("--job-status"), [])
        request.write_text(submitted)
        code, _, err = self._collect(moved)
        self.assertEqual(code, cli.EXIT_ENVIRONMENT)
        self.assertIn("the fleet has not finished this grid", err)
        self.assertEqual(self.fleet.argv_with("--attach"), [])
        self.assertEqual(self.records, [])
        self.assertEqual(self._record_files(), [])
        self.fleet.finish()
        since = len(self.fleet.launches)
        self.assertEqual(self._collect(moved)[0], cli.EXIT_OK)
        self._assert_collected_through(moved, since=since)

    def test_a_relocated_split_member_attaches_through_the_shard_map_under_the_directory_given(self):
        """The receipt records the shard map by the absolute path the submit
        wrote it at. Once the submission leaves its work dir -- moved, or
        copied and the original left behind, edited -- everything is taken
        from the directory given: its bodies, and the map that travelled
        with it."""
        stem = self.STEMS[1]
        for how in ("moved", "copied"):
            with self.subTest(how=how):
                self.setUp()
                self.fleet.sharded.add(f"{stem}.json")
                code, out, _ = self._submit()
                directory = self._submission_dir(out)
                recorded = batch.load_submission(directory).members[1].receipt["manifest_path"]
                self.fleet.finish()
                relocated = self.root / "kept" / directory.name
                if how == "moved":
                    shutil.move(directory, relocated)
                else:
                    shutil.copytree(directory, relocated)
                    (directory / "klt" / f"{stem}.spice").write_text("* edited\n")
                code, _, err = self._collect(relocated)
                self.assertEqual(code, cli.EXIT_OK, err)
                self.assertEqual(self.records[0]["grid"]["points_ok"], 6)
                self._assert_collected_through(relocated, jobs=4)
                [split] = [a for a in self.fleet.argv_with("--attach")
                           if Path(a[2]).name == f"{stem}.json"]
                self.assertEqual(
                    split[split.index("--attach") + 1],
                    str(relocated.resolve() / "klt" / "out" / stem / "batch-shards.json"))
                self.assertNotEqual(split[split.index("--attach") + 1], recorded)

    def test_submit_launches_each_member_once_and_writes_no_record(self):
        code, out, _ = self._submit(extra=["--note", "deferred"])
        self.assertEqual(code, cli.EXIT_OK)
        self.assertEqual(self.records, [])
        self.assertEqual(self._record_files(), [])
        self.assertIn("status    : SUBMITTED (no record written)", out)
        directory = self._submission_dir(out)
        self.assertIn(f"collect   : python3 sim/run_corners.py --collect {directory}", out)
        sub = batch.load_submission(directory)
        self.assertEqual(sub.state, batch.SUBMISSION_SUBMITTED)
        self.assertEqual(sub.experiment, "exp")
        self.assertEqual(sub.args["note"], ["deferred"])
        self.assertEqual(sub.netlist_sha256, testbench.load(self.experiment).netlist_sha256)
        launches = self.fleet.argv_with("--submit-only")
        self.assertEqual(len(launches), 3)
        for argv, stem in zip(launches, self.STEMS, strict=True):
            self.assertEqual(argv[:3], ["klt", "sim", str(directory / "klt" / f"{stem}.json")])
            self.assertEqual(argv[argv.index("--outdir") + 1],
                             str(directory / "klt" / "out" / stem))
            self.assertEqual(argv[argv.index("--backend") + 1], "batch")
            self.assertEqual(argv[argv.index("--wait-for-capacity") + 1],
                             str(batch.CAPACITY_WAIT_S))
            self.assertNotIn("--batch-set", argv)
        self.assertEqual(sub.launched_jobs(),
                         [self.fleet.job_of(f"{s}.json") for s in self.STEMS])

    def test_a_submit_only_run_stages_the_bytes_a_blocking_run_sends(self):
        """Issue #1422: both fresh routes prepare a grid through one step. For
        the same grid and flags, the bodies and requests a ``--submit-only``
        run leaves for a later ``--collect`` are byte for byte the ones a
        blocking run hands ``klt sim --batch-set``: the flags a submission
        records are the flags its requests carry. Issue #1451: each invocation
        derives the save list once, in preflight, and stages every member from
        that one list."""
        extra = ["--timeout", "900", "--ngspice-threads", "2", "--save-measured-vectors",
                 "--max-units-per-job", "4", "--max-concurrent-jobs", "2"]
        scan = self._count_derivations()
        code, out, err = self._submit(extra=extra)
        self.assertEqual(code, cli.EXIT_OK, err)
        self.assertEqual(scan.call_count, 1, "one derivation for the submit, not one per member")
        deferred = self._staged_bytes(self._submission_dir(out) / "klt")
        blocking = {}

        def capture(members, request_dir, outdir, requested, **kwargs):
            blocking.update(self._staged_bytes(request_dir))
            return ([batch.SupplyOutcome(
                m.supply_v, m.request_name,
                report=fleet_report(self.work / "out" / m.stem, m.supply_v)(outdir / m.stem),
            ) for m in members], {"schema_version": 1, "status": "pass", "requests": []})

        with mock.patch.object(cli.batch_mod, "submit_set", side_effect=capture):
            code, _, err = self._main([str(self.experiment), "--quiet", "--subset-reason", "test",
                                       *extra])
        self.assertEqual(code, cli.EXIT_OK, err)
        self.assertEqual(scan.call_count, 2, "one more derivation for the blocking run")
        self.assertEqual(deferred, blocking)
        # What was compared carries the flags, not the defaults.
        request = json.loads(deferred[f"{self.STEMS[0]}.json"])
        self.assertEqual(request["options"]["timeout_s"], 900)
        self.assertEqual(request["options"]["ngspice_init"],
                         ["set numdgt=10", "set num_threads=2"])
        self.assertEqual(request["options"]["save_mode"], "netlist")
        self.assertEqual(request["batch"], {"max_units_per_job": 4, "max_concurrent_jobs": 2})
        body = deferred[f"{self.STEMS[0]}.spice"]
        self.assertIn(b".save v(out)", body)
        self.assertIn(b".param vdd_val=2.97", body)

    def test_a_submit_and_its_collect_each_derive_the_save_list_once(self):
        """Issue #1451: the submit validates the manifest and stages every
        member from one list; the collect re-validates the manifest it
        checked by digest and reads the digest-checked requests back,
        rebuilding nothing -- so the pair scans twice, not once per member
        and per pass, and the collected record is the ordinary one."""
        scan = self._count_derivations()
        code, out, err = self._submit(extra=["--save-measured-vectors"])
        self.assertEqual(code, cli.EXIT_OK, err)
        directory = self._submission_dir(out)
        self.assertEqual(scan.call_count, 1)
        klt = directory / "klt"
        request = json.loads((klt / f"{self.STEMS[0]}.json").read_text())
        self.assertEqual(request["options"]["save_mode"], "netlist")
        self.assertIn(b".save v(out)", (klt / f"{self.STEMS[0]}.spice").read_bytes())
        self.fleet.finish()
        code, _, err = self._collect(directory)
        self.assertEqual(code, cli.EXIT_OK, err)
        self.assertEqual(scan.call_count, 2, "one more derivation, for the collect")
        self.assertEqual(len(self.records), 1)
        self.assertEqual(self.records[0]["grid"]["points_ok"], 6)

    def test_a_skewed_runner_refuses_a_collected_record_whose_requests_carried_save_mode(self):
        """The scalar route keys its runner caveat on whether the derived
        list has entries: a request that carries ``save_mode`` makes a skewed
        fleet runner a refusal -- the numbers would not be the ones asked
        for -- and the collect, which reads those very requests, refuses too."""
        self._skew_the_fleet({"vout": 1.0})
        code, out, err = self._submit(extra=["--save-measured-vectors"])
        self.assertEqual(code, cli.EXIT_OK, err)
        self.fleet.finish()
        code, _, err = self._collect(self._submission_dir(out))
        self.assertEqual(code, cli.EXIT_ENVIRONMENT)
        self.assertIn("--save-measured-vectors", err)
        self.assertEqual(self.records, [])

    def test_a_validated_empty_save_list_sets_no_save_mode_and_needs_no_honoured_option(self):
        """The flag on a manifest that reads no ``v(node)`` derives ``[]``:
        no request carries ``save_mode`` and no body a ``.save`` line, and
        the same skew that refused a dependent run is only a caveat on the
        record."""
        tb_json = self.experiment / "testbench" / "tb.json"
        tb_json.write_text(json.dumps({
            **json.loads(tb_json.read_text()), "measure": {"vdd": "vdd_val"}}))
        self._skew_the_fleet({"vdd": 3.3})
        scan = self._count_derivations()
        code, out, err = self._submit(extra=["--save-measured-vectors"])
        self.assertEqual(code, cli.EXIT_OK, err)
        self.assertEqual(scan.call_count, 1)
        directory = self._submission_dir(out)
        for stem in self.STEMS:
            request = json.loads((directory / "klt" / f"{stem}.json").read_text())
            self.assertNotIn("save_mode", request["options"])
            self.assertNotIn(b".save ", (directory / "klt" / f"{stem}.spice").read_bytes())
        self.fleet.finish()
        code, _, err = self._collect(directory)
        self.assertEqual(code, cli.EXIT_OK, err)
        self.assertEqual(scan.call_count, 2)
        [record] = self.records
        self.assertEqual(record["grid"]["points_ok"], 6)
        self.assertIn("numdgt", record["environment"]["execution"]["caveats"][0])

    def test_collect_from_a_fresh_invocation_writes_the_ordinary_record(self):
        code, out, _ = self._submit()
        directory = self._submission_dir(out)
        self.fleet.finish()
        code, out, err = self._collect(directory)
        self.assertEqual(code, cli.EXIT_OK, err)
        self.assertEqual(len(self.records), 1)
        record = self.records[0]
        self.assertEqual(record["grid"], {
            "corners": record["grid"]["corners"], "temperatures_c": [27.0],
            "supplies_v": list(self.SUPPLIES), "points": 6, "points_ok": 6,
        })
        self.assertEqual([p["status"] for p in record["points"]], ["ok"] * 6)
        self.assertIn("summary (6/6 points ok", out)
        [rid] = self._record_files()
        self.assertEqual(rid, f"{record['record_id']}.md")
        text = (self.experiment / "records" / rid).read_text()
        self.assertIn("Executed via: `klt sim` backend `aws-batch-fleet`", text)
        self.assertIn("collected with --attach at", text)
        for vdd in self.SUPPLIES:
            self.assertIn(f"klt-sim-{vdd:g}", text)
        manifests = self.repo / "manifests" / "artifacts"
        self.assertTrue((manifests / f"exp-{record['record_id']}.manifest.json").is_file())
        # what the record stored: the snapshot, the batch bodies, the requests and the reports
        stored = sorted(p.name for p in self.stage.rglob("*") if p.is_file())
        self.assertEqual(stored, [])

    def test_the_collected_record_is_bound_to_the_submit_time_inputs(self):
        code, out, _ = self._submit()
        directory = self._submission_dir(out)
        sub = batch.load_submission(directory)
        self.fleet.finish()
        self.assertEqual(self._collect(directory)[0], cli.EXIT_OK)
        record = self.records[0]
        self.assertEqual(record["record_id"], sub.record_id)
        self.assertEqual(record["started_utc"], sub.started_utc)
        self.assertEqual(record["environment"]["git"], sub.git)
        self.assertEqual(record["testbench"]["netlist_sha256"], sub.netlist_sha256)
        self.assertEqual(record["testbench"]["manifest_sha256"], sub.manifest_sha256)
        execution = record["environment"]["execution"]
        self.assertIn(f"klt sim --submit-only at {sub.started_utc}", execution["submission"])
        self.assertIn("collected with --attach at", execution["submission"])
        self.assertEqual([r["supply_v"] for r in execution["requests"]], list(self.SUPPLIES))
        # the submit's launch time is part of the collected run's wall
        self.assertGreaterEqual(record["wall_seconds"], round(sub.submit_wall_s, 2))

    def test_the_pool_bound_flags_reach_every_submitted_request(self):
        """Issue #1445: a ``--submit-only`` run puts ``--max-workers`` /
        ``--mem-per-worker-mb`` into every per-supply request it launches, and
        records the flags in the submission a later ``--collect`` replays."""
        code, out, err = self._submit(extra=["--max-workers", "4", "--mem-per-worker-mb", "3072"])
        self.assertEqual(code, cli.EXIT_OK, err)
        directory = self._submission_dir(out)
        for stem in self.STEMS:
            with self.subTest(stem=stem):
                options = json.loads((directory / "klt" / f"{stem}.json").read_text())["options"]
                self.assertEqual((options["max_workers"], options["mem_per_worker_mb"]), (4, 3072.0))
                self.assertIn("ngspice_init", options)
        sub = batch.load_submission(directory)
        self.assertEqual((sub.args["max_workers"], sub.args["mem_per_worker_mb"]), (4, 3072.0))
        self.assertEqual(len(self.fleet.argv_with("--submit-only")), 3)
        self.fleet.finish()
        self.assertEqual(self._collect(directory)[0], cli.EXIT_OK)
        self.assertEqual(self.records[0]["grid"]["points_ok"], 6)

    def test_a_submission_without_a_pool_bound_carries_none(self):
        """The default: no pool key in any request, so the staged bytes are
        what they were before issue #1445."""
        code, out, err = self._submit()
        self.assertEqual(code, cli.EXIT_OK, err)
        directory = self._submission_dir(out)
        for name, text in self._staged_bytes(directory / "klt").items():
            with self.subTest(name=name):
                self.assertNotIn(b"max_workers", text)
                self.assertNotIn(b"mem_per_worker_mb", text)
        self.assertIsNone(batch.load_submission(directory).args["max_workers"])

    def test_a_non_positive_worker_count_launches_nothing(self):
        """Issue #1445, on the deferred path: refused before the submission
        document exists, so there is no job to cancel and nothing to collect."""
        for flag, value in (("--max-workers", "0"), ("--max-workers", "-3"),
                            ("--mem-per-worker-mb", "0")):
            with self.subTest(flag=flag, value=value):
                code, out, err = self._submit(extra=[flag, value])
                self.assertEqual(code, cli.EXIT_ENVIRONMENT)
                self.assertIn(f"options.{flag[2:].replace('-', '_')}", err)
                self.assertIn("nothing was launched, and no point was run on this host.", err)
                self.assertNotIn("submission: ", out)
                self.assertEqual(self.fleet.launches, [])
                self.assertEqual(self._record_files(), [])
        self.assertFalse(self.work.exists())

    def test_an_old_or_unreadable_client_refuses_a_bounded_submit(self):
        for said in ("klt 0.9.2.dev111+g978f7464fae1", "klt 0.9.9", ""):
            with self.subTest(said=said):
                self.klt_version = said
                code, out, err = self._submit(extra=["--max-workers", "4"])
                self.assertEqual(code, cli.EXIT_ENVIRONMENT)
                self.assertIn("uvx --from klayout-tools==0.10.0 klt", err)
                self.assertEqual(self.fleet.launches, [])
                self.assertEqual(self._record_files(), [])
        self.assertFalse(self.work.exists())

    def test_only_klts_own_version_line_opens_the_bounded_submit(self):
        for said in ("Python 3.12.3\nklt 0.9.2.dev111+g978f7464fae1", "Python 3.12.3",
                     "klt 0.10.0\nklt 0.9.2"):
            with self.subTest(said=said):
                self.klt_version = said
                code, _, err = self._submit(extra=["--max-workers", "4"])
                self.assertEqual(code, cli.EXIT_ENVIRONMENT, err)
                self.assertEqual(self.fleet.launches, [])
        self.klt_version = "Python 3.12.3\nklt 0.10.0"
        code, _, err = self._submit(extra=["--max-workers", "4"])
        self.assertEqual(code, cli.EXIT_OK, err)

    def test_the_client_version_gates_neither_unbounded_runs_nor_collect(self):
        self.klt_version = "klt 0.9.2"
        code, _, err = self._submit()
        self.assertEqual(code, cli.EXIT_OK, err)
        self.klt_version = "klt 0.10.14.dev1513+gb59cebbb0021"
        code, out, err = self._submit(extra=["--max-workers", "4"])
        self.assertEqual(code, cli.EXIT_OK, err)
        self.klt_version = "klt 0.9.2"
        self.fleet.finish()
        code, _, err = self._collect(self._submission_dir(out))
        self.assertEqual(code, cli.EXIT_OK, err)

    def test_collect_replays_the_submitting_runs_flags(self):
        code, out, _ = self._submit(extra=["--supersedes", "20260101-000000-0000000",
                                           "--subset-reason", "why not", "--note", "n1",
                                           "--max-units-per-job", "5"])
        directory = self._submission_dir(out)
        self.fleet.finish()
        self.assertEqual(self._collect(directory, extra=["--note", "ignored"])[0], cli.EXIT_OK)
        record = self.records[0]
        self.assertEqual(record["supersedes"], "20260101-000000-0000000")
        self.assertEqual(record["subset_reason"], "why not")
        self.assertEqual(record["evidence"]["notes"], ["n1"])
        request = json.loads((directory / "klt" / f"{self.STEMS[0]}.json").read_text())
        self.assertEqual(request["batch"], {"max_units_per_job": 5})

    def test_an_edited_netlist_is_refused_and_attaches_nothing(self):
        code, out, _ = self._submit()
        directory = self._submission_dir(out)
        self.fleet.finish()
        (self.experiment / "testbench" / "x.spice").write_text("v2 out 0 dc {vdd_val}\n")
        code, _, err = self._collect(directory)
        self.assertEqual(code, cli.EXIT_ENVIRONMENT)
        self.assertIn("x.spice changed since the grid was submitted", err)
        self.assertIn("refusing to collect a grid other than the one submitted", err)
        self.assertEqual(self.records, [])
        self.assertEqual(self._record_files(), [])
        self.assertEqual(self.fleet.argv_with("--attach"), [])
        self.assertEqual(self.fleet.argv_with("--job-status"), [])

    def test_an_edited_manifest_is_refused_and_attaches_nothing(self):
        code, out, _ = self._submit()
        directory = self._submission_dir(out)
        self.fleet.finish()
        tb_json = self.experiment / "testbench" / "tb.json"
        manifest = json.loads(tb_json.read_text())
        manifest["description"] = "edited after the submit"
        tb_json.write_text(json.dumps(manifest))
        code, _, err = self._collect(directory)
        self.assertEqual(code, cli.EXIT_ENVIRONMENT)
        self.assertIn("tb.json changed since the grid was submitted", err)
        self.assertEqual(self.records, [])
        self.assertEqual(self.fleet.argv_with("--attach"), [])

    def test_a_changed_request_file_is_refused_before_any_job_is_read(self):
        code, out, _ = self._submit()
        directory = self._submission_dir(out)
        self.fleet.finish()
        (directory / "klt" / f"{self.STEMS[1]}.json").write_text("{}\n")
        code, _, err = self._collect(directory)
        self.assertEqual(code, cli.EXIT_ENVIRONMENT)
        self.assertIn(f"{self.STEMS[1]}.json changed since the grid was submitted", err)
        self.assertEqual(self.fleet.argv_with("--job-status"), [])
        self.assertEqual(self.records, [])

    def test_an_unfinished_member_writes_no_record_and_a_later_collect_does(self):
        code, out, _ = self._submit()
        directory = self._submission_dir(out)
        running = self.fleet.job_of(f"{self.STEMS[1]}.json")
        self.fleet.finish(f"{self.STEMS[0]}.json", f"{self.STEMS[2]}.json")
        code, _, err = self._collect(directory)
        self.assertEqual(code, cli.EXIT_ENVIRONMENT)
        self.assertIn("the fleet has not finished this grid "
                      f"({self.STEMS[1]}.json: {running} running)", err)
        self.assertIn("collect again later", err)
        self.assertEqual(self.records, [])
        self.assertEqual(self._record_files(), [])
        self.assertEqual(self.fleet.argv_with("--attach"), [])  # refused without blocking
        # ... and the same submission collects once the fleet is done with it.
        self.fleet.finish()
        self.assertEqual(self._collect(directory)[0], cli.EXIT_OK)
        self.assertEqual(len(self.records), 1)

    def test_a_lost_member_writes_no_record(self):
        for diag in ({"severity": "error", "code": "batch_job_interrupted",
                      "message": "the Spot instance running this unit was reclaimed"},
                     {"severity": "error", "code": "batch_job_timeout", "message": "killed"},
                     {"severity": "error", "code": "lost_shard", "message": "never returned"}):
            with self.subTest(code=diag["code"]):
                self.setUp()
                code, out, _ = self._submit()
                directory = self._submission_dir(out)
                self.fleet.finish()
                stem = self.STEMS[1]
                self.fleet.reports[f"{stem}.json"] = fleet_report(
                    self.work / "out" / stem, self.SUPPLIES[1], diag=diag)
                code, _, err = self._collect(directory)
                self.assertEqual(code, cli.EXIT_ENVIRONMENT)
                self.assertIn(
                    f"{stem}.json: 2 of its units never reported a result (tt/27C, ss/27C)", err)
                self.assertIn("Nothing was recorded; submit the grid again", err)
                self.assertEqual(self.records, [])
                self.assertEqual(self._record_files(), [])

    def test_a_job_the_fleet_no_longer_knows_is_lost(self):
        code, out, _ = self._submit()
        directory = self._submission_dir(out)
        self.fleet.finish()
        del self.fleet.jobs[self.fleet.job_of(f"{self.STEMS[2]}.json")]
        code, _, err = self._collect(directory)
        self.assertEqual(code, cli.EXIT_ENVIRONMENT)
        self.assertIn("read no state", err)
        self.assertIn("batch_job_not_found", err)
        self.assertEqual(self.records, [])
        self.assertEqual(self.fleet.argv_with("--attach"), [])

    def test_an_attach_that_yields_no_report_is_lost(self):
        code, out, _ = self._submit()
        directory = self._submission_dir(out)
        self.fleet.finish()
        self.fleet.attach_error[self.fleet.job_of(f"{self.STEMS[0]}.json")] = (
            "batch_job_cancelled", "cancelled", 1)
        code, _, err = self._collect(directory)
        self.assertEqual(code, cli.EXIT_ENVIRONMENT)
        self.assertIn("returned no corner report", err)
        self.assertIn("batch_job_cancelled", err)
        self.assertEqual(self.records, [])

    def test_a_split_member_attaches_through_its_shard_map_after_every_shard_is_terminal(self):
        self.fleet.sharded.add(f"{self.STEMS[1]}.json")
        code, out, _ = self._submit()
        directory = self._submission_dir(out)
        sub = batch.load_submission(directory)
        split = sub.members[1].receipt
        self.assertTrue(split["sharded"])
        self.assertEqual(len(batch.receipt_jobs(split)), 2)
        self.fleet.finish()
        self.assertEqual(self._collect(directory)[0], cli.EXIT_OK)
        statuses = self.fleet.argv_with("--job-status")
        self.assertEqual(len(statuses), 4)  # 1 + 2 + 1 jobs
        for argv in statuses:
            self.assertNotIn("--wait-for-capacity", argv)
            self.assertNotIn("--outdir", argv)
        attaches = self.fleet.argv_with("--attach")
        self.assertEqual(len(attaches), 3)
        self.assertEqual(attaches[1][attaches[1].index("--attach") + 1], split["manifest_path"])
        # every job is read before any is attached
        flags = [next(f for f in ("--job-status", "--attach") if f in argv)
                 for argv in self.fleet.launches if "--submit-only" not in argv]
        self.assertEqual(flags, ["--job-status"] * 4 + ["--attach"] * 3)
        self.assertEqual(self.records[0]["grid"]["points_ok"], 6)

    def test_attach_carries_no_capacity_wait_and_the_submits_own_request_backend_and_outdir(self):
        code, out, _ = self._submit()
        directory = self._submission_dir(out)
        self.fleet.finish()
        self.assertEqual(self._collect(directory)[0], cli.EXIT_OK)
        launches = {Path(a[2]).name: a for a in self.fleet.argv_with("--submit-only")}
        for argv in self.fleet.argv_with("--attach"):
            launch = launches[Path(argv[2]).name]
            self.assertEqual(argv[:4], launch[:4])  # klt sim <request> --outdir <dir>
            self.assertEqual(argv[argv.index("--backend") + 1], "batch")
            self.assertNotIn("--wait-for-capacity", argv)
            self.assertNotIn("--submit-only", argv)

    def test_submit_refuses_by_name_before_launching_what_the_deferred_path_does_not_carry(self):
        manifest_path = self.experiment / "testbench" / "tb.json"
        base = json.loads(manifest_path.read_text())

        def manifest(**changes):
            manifest_path.write_text(json.dumps({**base, **changes}))

        cases = [
            (["--backend", "remote"], "remote"),
            (["--max-in-flight", "1"], "--max-in-flight"),
            (["--capacity-retries", "2"], "--capacity-retries"),
        ]
        for extra, named in cases:
            with self.subTest(extra=extra):
                code, _, err = self._submit(extra=extra)
                self.assertEqual(code, cli.EXIT_ENVIRONMENT)
                self.assertIn(named, err)
                self.assertIn("nothing was launched", err)
        manifest(klt_decks=True, analyses=["setseed 1"])
        code, _, err = self._submit()
        self.assertEqual(code, cli.EXIT_ENVIRONMENT)
        self.assertIn("does not carry deck transport", err)
        self.assertEqual(self.fleet.launches, [])
        self.assertEqual(self.records, [])

    def test_submit_only_needs_the_batch_route(self):
        # a one-point grid on a dispatch host resolves to the local runner
        with mock.patch.dict(cli.os.environ, {"KLT_SIM_BACKEND": ""}, clear=False):
            code, _, err = self._submit(extra=["--corners", "tt"])
        self.assertEqual(code, cli.EXIT_ENVIRONMENT)
        self.assertIn("--submit-only hands the grid to the batch fleet", err)
        self.assertIn("pass --backend batch", err)
        self.assertEqual(self.fleet.launches, [])

    def test_a_partial_submit_failure_keeps_earlier_receipts_and_cannot_be_collected(self):
        self.fleet.fail_submit.add(f"{self.STEMS[2]}.json")
        code, _, err = self._submit()
        self.assertEqual(code, cli.EXIT_ENVIRONMENT)
        self.assertIn("batch_no_capacity", err)
        self.assertIn("cancel each with `klt sim --cancel <job-id>`", err)
        launched = [self.fleet.job_of(f"{self.STEMS[i]}.json") for i in (0, 1)]
        for job in launched:
            self.assertIn(job, err)
        self.assertNotIn("klt-sim-000000000003", err)
        self.assertEqual(self.records, [])
        directory = next(self.work.glob("exp/*/submission.json")).parent
        sub = batch.load_submission(directory)
        self.assertEqual(sub.state, batch.SUBMISSION_FAILED)
        self.assertEqual(sub.launched_jobs(), launched)
        self.assertIsNone(sub.receipts()[2])
        self.fleet.finish()
        code, _, err = self._collect(directory)
        self.assertEqual(code, cli.EXIT_ENVIRONMENT)
        self.assertIn("is not a complete submission (state 'failed'", err)
        self.assertIn(launched[0], err)
        self.assertEqual(self.fleet.argv_with("--attach"), [])

    def test_collect_refuses_a_submission_for_another_experiment(self):
        code, out, _ = self._submit()
        directory = self._submission_dir(out)
        self.fleet.finish()
        other = self.repo / "other" / "exp"
        make_tb(self.repo / "other", self.MANIFEST)
        code, _, err = self._main(["--collect", str(directory), "--quiet", str(other)])
        self.assertEqual(code, cli.EXIT_ENVIRONMENT)
        self.assertIn("holds a submission of 'exp', not", err)
        self.assertIn(str(other), err)
        # ... and takes the experiment from the submission when none is named
        self.assertEqual(self._collect(directory)[0], cli.EXIT_OK)

    def test_a_collect_that_failed_to_store_can_be_collected_again(self):
        code, out, _ = self._submit()
        directory = self._submission_dir(out)
        self.fleet.finish()
        with mock.patch.object(cli.store_mod, "put_files",
                               side_effect=cli.store_mod.StoreError("broker down")):
            code, _, err = self._collect(directory)
        self.assertEqual(code, cli.EXIT_NOT_STORED)
        self.assertIn("broker down", err)
        self.assertEqual(self._record_files(), [])
        self.assertTrue(any(self.stage.rglob("*.spice")))  # kept, uncommitted
        code, _, err = self._collect(directory)
        self.assertEqual(code, cli.EXIT_OK, err)
        self.assertIn("cleared", err)
        self.assertEqual(len(self._record_files()), 1)

    def test_a_no_write_submission_collects_to_a_summary_and_no_record(self):
        code, out, _ = self._submit(extra=["--no-write"])
        directory = self._submission_dir(out)
        self.fleet.finish()
        code, out, err = self._collect(directory)
        self.assertEqual(code, cli.EXIT_OK, err)
        self.assertIn("summary (6/6 points ok", out)
        self.assertIn("not recorded (--no-write)", out)
        self.assertEqual(self._record_files(), [])

    def test_submit_and_collect_together_are_refused(self):
        code, _, err = self._main(["--submit-only", "--collect", "/nowhere"])
        self.assertEqual(code, cli.EXIT_ENVIRONMENT)
        self.assertIn("alternatives", err)
        self.assertEqual(self.fleet.launches, [])

    def test_a_pdk_that_moved_since_the_submit_is_refused(self):
        code, out, _ = self._submit()
        directory = self._submission_dir(out)
        self.fleet.finish()
        moved = make_pdk(self.root / "other-pdk")
        (moved.path / "SOURCES").write_text(f"open_pdks {'0' * 40}\n")
        with mock.patch.object(cli, "find_pdk", return_value=moved):
            code, _, err = self._collect(directory)
        self.assertEqual(code, cli.EXIT_ENVIRONMENT)
        self.assertIn(f"not the gf180mcuD @ {PINNED_PDK} the grid was submitted from", err)
        self.assertEqual(self.fleet.argv_with("--job-status"), [])

    def test_a_submission_named_by_a_relative_path_collects_from_another_working_directory(self):
        """The submission stores resolved paths: the collecting session may run
        from anywhere, and a relative testbench or ``--netlist`` path would
        resolve differently there."""
        cwd = os.getcwd()
        self.addCleanup(os.chdir, cwd)
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()
        (elsewhere / "alt.spice").write_text("v1 out 0 dc {vdd_val}\n")
        os.chdir(self.repo)
        code, out, _ = self._main(["exp", "--submit-only", "--quiet", "--subset-reason", "test",
                                   "--netlist", str(elsewhere / "alt.spice"),
                                   "--netlist-provenance", "schematic (alternate)"])
        self.assertEqual(code, cli.EXIT_OK)
        directory = self._submission_dir(out)
        sub = batch.load_submission(directory)
        self.assertEqual(directory, (self.work / "exp" / sub.record_id).resolve())
        self.assertTrue(Path(sub.testbench_path).is_absolute())
        os.chdir(elsewhere)
        self.fleet.finish()
        code, _, err = self._collect(directory)
        self.assertEqual(code, cli.EXIT_OK, err)
        self.assertEqual(
            self.records[0]["testbench"]["netlist_provenance"], "schematic (alternate)")


if __name__ == "__main__":
    unittest.main()
