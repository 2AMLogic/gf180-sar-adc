#!/usr/bin/env python3
"""Tests for the #655 campaign tooling: decision-request generation and the cross-stage seed
schedule, the screening reducer (ranking, r_max, decision size, run order), the decision grader
(normality gate both ways, identical-seed rerun, censoring, failure rate, DR-0038 block verdict)
and the grouped chi-square of DR-0051. Stdlib only; no ngspice, klt or network.

    python3 -m unittest discover -s sim/tests -p 'test_adc_offset_mc_campaign.py' -v
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

TB = Path(__file__).resolve().parents[1] / "adc-offset-mc" / "testbench"
sys.path.insert(0, str(TB))

import analyze_campaign as C  # noqa: E402
import gen_pilot as G  # noqa: E402
import merge_rerun as M  # noqa: E402
import record_writer as W  # noqa: E402
import sample_size as S  # noqa: E402

NU = G.SCR_N_UP
LSB33 = 3.3 / 1024 * 1e3


def quant(x_mv):
    """The estimator's bin midpoint for a true threshold `x_mv` on the screening staircase."""
    k = max(0, min(NU - 1, math.floor((x_mv + 6.0) / 0.5)))
    return -6.0 + k * 0.5 + 0.25


def corner(idx, up_at, seed, mm_seed, vref, down_at=None, status="pass"):
    down_at = up_at if down_at is None else down_at
    up = [vref if k <= up_at else 0.0 for k in range(NU)]
    dn = [vref if k <= down_at else 0.0 for k in range(NU)][::-1]
    meas = [{"name": f"u{k:02d}", "value": v} for k, v in enumerate(up)] + [{"name": f"r{k:02d}", "value": v} for k, v in enumerate(dn)]
    return {"corner_id": f"c/mc{idx}", "status": status, "diagnostics": [], "supply_v": {"Vdd": vref, "Vref": vref, "Vcm": vref / 2},
            "monte_carlo": {"sample_index": idx, "seed": seed, "mismatch_seed": mm_seed},
            "measurements": meas}


def make_report(name, values_mv, vref, request_seed, n=None, status="pass", runner="match"):
    """A klt screening-layout report for one PVT point; values are true thresholds (quantised here)."""
    proc, vdd, temp = C.parse_point(name)
    n = len(values_mv) if n is None else n
    seeds = G.mc_sample_seeds(request_seed, max(n, len(values_mv)))
    corners = []
    for i, v in enumerate(values_mv):
        if v is None:
            c = corner(i, NU, seeds[i][2], seeds[i][1], vref, status="error")
        else:
            k = math.floor((v + 6.0) / 0.5)
            c = corner(i, k, seeds[i][2], seeds[i][1], vref)
        corners.append(c)
    return {"status": status, "corners": corners, "environment": {
        "monte_carlo": {"n": n, "seed": request_seed, "vary": "mismatch"},
        "remote": {"provider": "aws-batch-fleet", "job_id": "klt-sim-000000000000", "runner_compatibility": runner,
                   "runner_klt_version": "0.9.0", "elapsed_seconds": 1},
        "netlist_sha256": "0" * 64, "models_lib_sha256": "0" * 64, "netlist_closure": [], "engine_version": "47"},
        "provenance": {"klt_version": "x", "klayout_version": "x", "pdk": {"name": "gf180mcuD", "version": "x"}}}


def sharded(report, shard_ids):
    """The `environment.remote` of a request the fleet split into shards (README 6.7 item 3): a `fleet[]`
    array and a `job_ids` roll-up, and no single `job_id`."""
    report["environment"]["remote"] = {
        "job_ids": list(shard_ids), "runner_compatibility": "match",
        "fleet": [{"job_id": j, "instance_type": "c7i.4xlarge", "state": "done", "exit_code": "0", "elapsed_seconds": 1,
                   "runner_compatibility": "match", "runner_klt_version": "0.9.0"} for j in shard_ids]}
    return report


def normal_values(n, mean=3.7, sd=1.2, seed=0):
    rng = random.Random(seed)
    return [quant(rng.gauss(mean, sd)) for _ in range(n)]


def bimodal_values(n, seed=0, split=2.0, sd=0.9):
    rng = random.Random(seed)
    return [quant(rng.gauss(3.7 + (split if rng.random() < 0.5 else -split), sd)) for _ in range(n)]


# ---- generator: decision stage --------------------------------------------------
class DecisionRequests(unittest.TestCase):
    def test_decision_n_is_fixed_at_490_before_any_decision_draw(self):
        # README 6.5: every r_max > 0.90 takes N = 490; the completed screening stage found r_max > 0.90
        self.assertEqual(G.DEC_N, 490)
        self.assertEqual(len(G.decision_outputs()), 45)
        with mock.patch.object(G, "DEC_N", None):
            self.assertEqual(G.decision_outputs(), {})
            with self.assertRaises(ValueError):
                G.decision_request("tt", 3.3, 27)

    def test_45_requests_at_decision_reference_per_section_6_3(self):
        outs = G.decision_outputs() if G.DEC_N else {k: v for k, v in self._with_n(150).items()}
        n = G.DEC_N or 150
        self.assertEqual(len(outs), 45)
        for p, v, t in G.screen_points():
            req = json.loads(outs[f"request_decision_{G.point_name(p, v, t)}.json"])
            sv = req["corners"]["supply_v"]
            vref = 2.97 if v == 2.97 else 3.30
            self.assertEqual(sv, {"Vdd": [v], "Vref": [vref], "Vcm": [round(vref / 2, 4)]}, (p, v, t))
            self.assertEqual(req["netlist"], G.SCREEN_NETLIST)
            self.assertEqual(req["monte_carlo"], {"n": n, "seed": G.point_seed(G.point_name(p, v, t), G.DEC_BASE_SEED), "vary": "mismatch"})
            self.assertNotEqual(req["monte_carlo"]["seed"], G.point_seed(G.point_name(p, v, t)))
            self.assertEqual(len(req["measurements"]), 82)
            self.assertNotIn("batch", req)

    def test_decision_request_is_the_screening_request_minus_its_stage_specific_fields(self):
        """Both stages share one netlist, measurement list, analysis and runner options: `decision_request`
        builds on `screen_request`, so a change there lands in both. Only the comments, the supply map and
        the seed schedule are the decision stage's own."""
        for p, v, t in G.screen_points():
            scr, dec = G.screen_request(p, v, t), G.decision_request(p, v, t)
            for req in (scr, dec):
                del req["_comment"]
                del req["corners"]["supply_v"]
                del req["monte_carlo"]["seed"]
                del req["monte_carlo"]["n"]
            self.assertEqual(dec, scr, (p, v, t))
        self.assertEqual(G.decision_request("tt", 3.3, 27, n=7)["monte_carlo"]["n"], 7)

    @staticmethod
    def _with_n(n):
        old, G.DEC_N = G.DEC_N, n
        try:
            return G.decision_outputs()
        finally:
            G.DEC_N = old

    def test_mc_sample_seeds_reproduce_klt(self):
        """The derivation reproduces the committed pilot/gate seed schedule (record 20261105-143700)."""
        self.assertEqual(G.mc_sample_seeds(20261009, 4), [(341215995, 676181226, 1189634286), (341215995, 2083000830, 328376976),
                                                          (341215995, 17898354, 1668344203), (341215995, 1620484244, 754629558)])

    def test_campaign_seed_schedule_clean_at_both_candidate_n(self):
        for n in (150, 490):
            old, G.DEC_N = G.DEC_N, n
            try:
                self.assertEqual(G.check_campaign_seed_schedule(), [], f"DEC_N={n}")
            finally:
                G.DEC_N = old

    def test_schedule_check_catches_a_shared_base_and_a_collision(self):
        old_base, old_n = G.DEC_BASE_SEED, G.DEC_N
        G.DEC_N = 150
        try:
            G.DEC_BASE_SEED = G.SCR_BASE_SEED
            bad = G.check_campaign_seed_schedule()
            self.assertTrue(any("request seed" in b and "shared by" in b for b in bad))
            G.DEC_BASE_SEED = 20261455          # two draw-seed collisions at N = 490 (found before any draw)
            G.DEC_N = 490
            self.assertEqual(len(G.check_campaign_seed_schedule()), 2)
        finally:
            G.DEC_BASE_SEED, G.DEC_N = old_base, old_n


# ---- screening ------------------------------------------------------------------
class Screening(unittest.TestCase):
    def test_estimate_is_in_the_corner_s_own_lsb(self):
        rep = make_report("tt_v3.30_tp27", normal_values(30, sd=1.2), 3.3, 11)
        pop = C.corner_population(rep, ("tt", 3.3, 27))
        est = C.screen_estimate(pop)
        self.assertAlmostEqual(est["sigma_u_factor"], S.sigma_upper_factor(30, 0.05))
        self.assertAlmostEqual(est["bound_lsb"], 3 * est["sigma_u_mv"] / LSB33)
        self.assertAlmostEqual(est["ratio"], est["bound_mv"] / (2 * LSB33))
        self.assertAlmostEqual(pop["lsb_mv"], LSB33, places=6)

    def test_choose_n_boundary(self):
        self.assertEqual(C.choose_n(0.5)["n"], 150)
        self.assertEqual(C.choose_n(0.80)["n"], 150)
        self.assertEqual(C.choose_n(0.800001)["n"], 490)
        self.assertEqual(C.choose_n(1.3)["n"], 490)

    def test_ranking_order_and_size(self):
        names = ["tt_v3.30_tp27", "ff_v2.97_tm40", "ss_v3.63_tp125"]
        pops = [C.corner_population(make_report(n, normal_values(30, sd=sd, mean=mean), 3.3, i + 1), C.parse_point(n))
                for i, (n, sd, mean) in enumerate(zip(names, (0.8, 1.5, 0.8), (3.7, 3.7, 7.0)))]
        res = C.grade_screening(pops)
        self.assertEqual(res["r_max_corner"], "ff_v2.97_tm40")
        self.assertEqual(res["decision_n"], 490 if res["r_max"] > 0.8 else 150)
        order = res["decision_order"]
        self.assertEqual(order[0], "ff_v2.97_tm40")        # highest screening ratio first
        self.assertEqual(set(order), set(names))
        self.assertEqual(order[1], "ss_v3.63_tp125")       # then the largest |mean| + 3 s, a different corner
        self.assertEqual(order[2], "tt_v3.30_tp27")        # then the rest in descending spread order
        self.assertEqual(max(pops, key=lambda p: p["estimate"]["mean_plus_3s_lsb"])["point"]["name"], "ss_v3.63_tp125")
        # when the top-ratio corner also has the largest |mean| + 3 s it is listed once, not twice
        self.assertEqual(C.decision_order([pops[1], dict(pops[2], estimate=dict(pops[2]["estimate"], mean_plus_3s_lsb=-1))]),
                         ["ff_v2.97_tm40", "ss_v3.63_tp125"])
        self.assertEqual(C.decision_order([dict(pops[1], estimate=dict(pops[1]["estimate"], mean_plus_3s_lsb=-1)), pops[2]]),
                         ["ff_v2.97_tm40", "ss_v3.63_tp125"])
        self.assertTrue(res["all_usable"] is False)        # 3 corners are not the 45-point grid

    def test_unusable_screens_are_listed_not_ranked(self):
        good = C.corner_population(make_report("tt_v3.30_tp27", normal_values(30), 3.3, 1), ("tt", 3.3, 27))
        failed = C.corner_population(make_report("ff_v3.30_tp27", normal_values(30, sd=1.2)[:-1] + [None], 3.3, 2), ("ff", 3.3, 27))
        short = C.corner_population(make_report("ss_v3.30_tp27", normal_values(29), 3.3, 3, n=30), ("ss", 3.3, 27))
        tight = C.corner_population(make_report("fs_v3.30_tp27", [3.25] * 30, 3.3, 4), ("fs", 3.3, 27))
        self.assertIsNone(C.usable_screen(good))
        self.assertIn("1 failed draw", C.usable_screen(failed))
        self.assertIn("not returned", C.usable_screen(short))
        self.assertIn("path failure", C.usable_screen(tight))
        res = C.grade_screening([good, failed, short, tight])
        self.assertEqual(res["n_usable"], 1)
        self.assertEqual(set(res["unusable"]), {"ff_v3.30_tp27", "ss_v3.30_tp27", "fs_v3.30_tp27"})
        self.assertEqual(res["ranked"], ["tt_v3.30_tp27"])

    def test_no_usable_screen_reports_no_size(self):
        rep = make_report("tt_v3.30_tp27", normal_values(30), 3.3, 1, status="error")
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "request_screen_tt_v3.30_tp27"
            d.mkdir()
            (d / "report.json").write_text(json.dumps(rep))
            rc = C.main(["screen", "--reports-dir", tmp])
        self.assertEqual(rc, 1)
        res = C.grade_screening([C.corner_population(rep, ("tt", 3.3, 27))])
        self.assertEqual((res["n_usable"], res["r_max"], res["decision_n"], res["decision_order"]), (0, None, None, []))

    def test_censored_side_is_recorded(self):
        rep = make_report("tt_v3.30_tp27", normal_values(30), 3.3, 1)
        rep["corners"][3] = corner(3, NU - 1, 99, 98, 3.3)       # never flips: offset above +14 mV
        rep["corners"][4] = corner(4, -1, 97, 96, 3.3)           # low from the start: offset below -6 mV
        pop = C.corner_population(rep, ("tt", 3.3, 27))
        sides = {f["sample_index"]: f["censored_side"] for f in pop["failed"]}
        self.assertEqual(sides, {3: "high", 4: "low"})
        self.assertEqual(pop["n_valid"], 28)


# ---- normality gate -------------------------------------------------------------
class Normality(unittest.TestCase):
    def test_anderson_darling_on_continuous_normal_and_integral_identity(self):
        rng = random.Random(1)
        xs = [rng.gauss(3.7, 1.2) for _ in range(200)]
        ad = C.anderson_darling(xs)
        self.assertTrue(ad["consistent"], ad)
        self.assertAlmostEqual(ad["critical"], 0.787)

    def test_midpoint_anderson_darling_rejects_a_quantised_normal_premise_of_dr_0051(self):
        rng = random.Random(5)
        rejected = sum(not C.anderson_darling([quant(rng.gauss(3.7, 1.2)) for _ in range(150)])["consistent"] for _ in range(25))
        self.assertGreaterEqual(rejected, 24, "DR-0051's premise no longer holds; re-derive before grading")

    def test_grouped_chi2_keeps_nominal_level_on_a_quantised_normal(self):
        rng = random.Random(11)
        rejected = sum(not C.grouped_chi2([quant(rng.gauss(3.7, 1.2)) for _ in range(150)])["consistent"] for _ in range(60))
        self.assertLessEqual(rejected, 9, "grouped chi-square is not calibrated at the 5 % level")

    def test_grouped_chi2_rejects_real_shape_departures(self):
        rng = random.Random(13)
        bimodal = bimodal_values(150, seed=13)
        uniform = [quant(rng.uniform(1.0, 6.4)) for _ in range(150)]
        self.assertFalse(C.grouped_chi2(bimodal)["consistent"])
        self.assertFalse(C.grouped_chi2(uniform)["consistent"])

    def test_grouped_chi2_pooling_and_df(self):
        xs = normal_values(150, sd=1.2, seed=2)
        gc = C.grouped_chi2(xs)
        self.assertEqual(gc["df"], gc["pooled_bins"] - 3)
        self.assertAlmostEqual(gc["critical"], S.chi2_ppf(0.95, gc["df"]))
        self.assertIsNone(C.grouped_chi2([3.25] * 10))

    def test_gate_reports_both_modes_and_defaults_to_the_protocol(self):
        xs = normal_values(150, sd=1.2, seed=3)
        g = C.normality_gate(xs)
        self.assertEqual(g["mode"], "protocol")
        self.assertEqual(g["verdict_by_mode"]["protocol"], False)
        self.assertEqual(g["verdict_by_mode"]["grouped"], True)
        self.assertEqual(g["verdict"], "rejected")
        self.assertEqual(C.normality_gate(xs, "grouped")["verdict"], "consistent")
        self.assertTrue(g["checks"]["skewness"]["within"] and g["checks"]["excess_kurtosis"]["within"])
        self.assertAlmostEqual(g["checks"]["skewness"]["z_band"], 1.96, places=2)
        self.assertGreater(g["checks"]["grouped_chi2"]["p_value"], 0.05)
        self.assertFalse(C.normality_gate(bimodal_values(150), "grouped")["verdict_by_mode"]["grouped"])
        self.assertEqual(C.normality_gate([3.25] * 10)["verdict"], "degenerate")

    def test_three_draws_are_insufficient_samples_not_a_zero_division(self):
        """The excess-kurtosis term divides by (n - 3), so a 3-draw sample must read insufficient_samples
        (the 5 % shape check and kurtosis both need n >= 4), not raise ZeroDivisionError."""
        g = C.normality_gate([3.25, 3.75, 4.25])
        self.assertEqual((g["n"], g["verdict"]), (3, "insufficient_samples"))
        self.assertNotIn("checks", g)


# ---- decision grading -----------------------------------------------------------
class Decision(unittest.TestCase):
    def pop(self, values, name="tt_v3.30_tp27", vref=3.3, seed=21, **kw):
        return C.corner_population(make_report(name, values, vref, seed, **kw), C.parse_point(name))

    def test_small_spread_normal_corner_passes_in_local_lsb(self):
        g = C.grade_decision(self.pop(normal_values(150, sd=1.2, seed=1)), 150, True, "grouped")
        self.assertEqual(g["verdict"], "pass", g.get("reason"))
        self.assertLess(g["bound_lsb"], 2.0)
        self.assertAlmostEqual(g["bound_lsb"], 3 * S.sigma_upper_factor(150, 0.05) * g["sd_mv"] / LSB33)
        self.assertAlmostEqual(g["mean_lsb"], g["mean_mv"] / LSB33)

    def test_wide_normal_corner_fails(self):
        g = C.grade_decision(self.pop(normal_values(150, sd=2.6, seed=2)), 150, True, "grouped")
        self.assertEqual(g["verdict"], "fail")
        self.assertGreater(g["bound_lsb"], 2.0)

    def test_protocol_gate_makes_a_normal_corner_inconclusive(self):
        """Default mode is §6.6 as written: the verdict is inconclusive (normality), not pass/fail (DR-0038)."""
        g = C.grade_decision(self.pop(normal_values(150, sd=1.2, seed=1)), 150, True)
        self.assertEqual(g["verdict"], "inconclusive")
        self.assertIn("normality gate rejected (anderson_darling)", g["reason"])
        self.assertTrue(g["normality_verdict_by_mode"]["grouped"])

    def test_ungraded_conditions(self):
        good = self.pop(normal_values(150, sd=1.2, seed=1))
        self.assertIn("!= the fixed decision size", C.grade_decision(good, 490, True, "grouped")["reason"])
        self.assertEqual(C.grade_decision(good, 490, True, "grouped")["verdict"], "ungraded")
        self.assertIn("runner/client klt mismatch", C.grade_decision(good, 150, False, "grouped")["reason"])
        short = self.pop(normal_values(149, seed=1), n=150)
        self.assertIn("not returned", C.grade_decision(short, 150, True, "grouped")["reason"])

    def test_gate_without_failed_checks_grades_inconclusive_not_a_crash(self):
        """A gate that returns early (too few draws for its checks, or a sample too coarse for the grouped
        chi-square) carries no `failed_checks`; the corner is inconclusive with the gate's reason, and
        `decide` is not aborted by a KeyError or a ZeroDivisionError."""
        for vals, n, mode in (([3.25, 3.75], 2, "grouped"), ([3.25, 3.75, 4.25], 3, "grouped"),
                              ([3.25, 3.75] * 75, 150, "grouped")):
            g = C.grade_decision(self.pop(vals, n=n), None, True, mode)
            self.assertEqual(g["verdict"], "inconclusive", (n, g.get("reason")))
            self.assertIn("normality gate", g["reason"])
            self.assertIsNotNone(g["bound_lsb"])                 # the bound is still reported beside the verdict

    def test_failure_rate_above_one_percent_blocks_the_verdict(self):
        vals = normal_values(150, sd=1.2, seed=1)
        vals[3] = vals[7] = None
        g = C.grade_decision(self.pop(vals), 150, True, "grouped")
        self.assertEqual(g["verdict"], "ungraded")
        self.assertIn("failure rate 1.33% exceeds 1%", g["reason"])
        self.assertEqual(g["n_failed"], 2)

    def test_identical_seed_rerun_separates_transient_from_deterministic(self):
        vals = normal_values(150, sd=1.2, seed=1)
        vals[5] = vals[9] = None
        prim = make_report("tt_v3.30_tp27", vals, 3.3, 21)
        pop = C.corner_population(prim, ("tt", 3.3, 27))
        self.assertEqual(pop["n_failed"], 2)
        # rerun: sample 5 reads a value (transient), sample 9 fails again (deterministic)
        rr = make_report("tt_v3.30_tp27", vals, 3.3, 21)
        rr["corners"][5] = corner(5, 20, prim["corners"][5]["monte_carlo"]["seed"], prim["corners"][5]["monte_carlo"]["mismatch_seed"], 3.3)
        out = C.apply_rerun(pop, rr)
        self.assertEqual([t["sample_index"] for t in out["rerun"]["transient"]], [5])
        self.assertEqual([d["sample_index"] for d in out["rerun"]["deterministic"]], [9])
        self.assertEqual((out["n_valid"], out["n_failed"]), (149, 1))
        self.assertIsNone(out["draws"][5]["failure"])
        self.assertEqual(out["draws"][5]["vos_mv"], 4.25)
        # a rerun with a different seed for that draw is not an identical-seed rerun
        rr2 = make_report("tt_v3.30_tp27", vals, 3.3, 21)
        rr2["corners"][5]["monte_carlo"]["seed"] += 1
        self.assertEqual(len(C.apply_rerun(pop, rr2)["rerun"]["deterministic"]), 2)
        # no rerun report: both stay failed and are reported
        self.assertEqual(len(C.apply_rerun(pop, None)["rerun"]["deterministic"]), 2)

    def test_single_unit_reruns_are_tied_to_their_original_draws(self):
        """A rerun sent as its own n = 1 request carries sample_index 0 and a fresh mismatch_seed."""
        vals = normal_values(490, sd=1.2, seed=1)
        failed = [140, 141, 142, 143, 144]
        for i in failed:
            vals[i] = None
        prim = make_report("tt_v3.30_tp27", vals, 3.3, 21)
        pop = C.corner_population(prim, ("tt", 3.3, 27))
        zero = "0" * 64                                                 # make_report's recorded hashes

        def runner(job, **extra):
            return {"job_id": job, "runner_compatibility": "match", "runner_models_lib_sha256": zero,
                    "models_lib_comparison": {"status": "match"}, "runner_netlist_closure": [{"sha256": zero}],
                    "worker_environment": {"pdk_stamp_comparison": {"status": "match"},
                                           "pdk": {"stamp_sha256": zero, "stamp_scope": "executed", "models_staged": False},
                                           "simulator": {"binary_sha256": zero}}} | extra

        prim["environment"]["remote"] = {"fleet": [None, runner("orig", corner_ids=[c["corner_id"] for c in prim["corners"]])]}

        def deck(label, seed, load="1p"):
            return f"* t\n.param mc_sample_index={label}\n.param mc_mismatch_seed={label + 7}\n.options seed={seed}\nC1 a 0 {load}\n"

        with tempfile.TemporaryDirectory() as tmp:
            units, root = Path(tmp) / "units", Path(tmp) / "reruns"
            for i in failed + [145]:
                seed = prim["corners"][i]["monte_carlo"]["seed"]
                up_at = 20 if i != 145 else math.floor((vals[i] + 6.0) / 0.5)
                rr = make_report("tt_v3.30_tp27", [0.0], 3.3, 21)
                rr["corners"] = [corner(0, up_at, seed, 5000 + i, 3.3)]
                rr["environment"]["remote"] = runner(f"rerun{i}")
                for path, text in ((units / f"c_mc{i}" / "corner.cir", deck(i, seed)),
                                   (root / f"rerun_tt_v3.30_tp27_mc{i}" / "c_mc0" / "corner.cir", deck(0, seed)),
                                   (root / f"rerun_tt_v3.30_tp27_mc{i}" / "report.json", json.dumps(rr))):
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(text)

            audited = {"engine_version": "47", "models_lib_sha256": zero, "netlist_closure": {}}

            def run():
                return M.merge("tt_v3.30_tp27", prim, units, root, set(failed), {145}, audited)

            merged = run()
            out = C.apply_rerun(pop, merged)
            self.assertEqual([t["sample_index"] for t in out["rerun"]["transient"]], failed)
            self.assertEqual((out["rerun"]["deterministic"], out["n_valid"], len(merged["corners"])), ([], 490, 5))
            self.assertEqual(out["rerun"]["transient"][0]["rerun_identity"]["monte_carlo"]["mismatch_seed"], 5140)
            self.assertEqual(out["draws"][145], pop["draws"][145])          # the control replaces nothing
            # negative controls: a rerun under another model library, netlist or engine is not identical
            path = root / "rerun_tt_v3.30_tp27_mc140" / "report.json"
            good = path.read_text()
            for key, value in (("models_lib_sha256", "1" * 64), ("engine_version", "46"),
                               ("netlist_closure", [{"path": "a.spice", "sha256": zero}])):
                bad = json.loads(good)
                bad["environment"][key] = value
                path.write_text(json.dumps(bad))
                with self.assertRaisesRegex(ValueError, f"{key} is not the audited one"):
                    run()
            path.write_text(good)
            # the producing shard of a sharded original must agree with the rerun about the models
            shard = prim["environment"]["remote"]["fleet"][1]
            kept = json.loads(json.dumps(shard))
            for key, value, message in (
                    ("runner_models_lib_sha256", "1" * 64, "original shard orig: runner_models_lib_sha256"),
                    ("models_lib_comparison", {"status": "mismatch"}, "original shard orig: models_lib_comparison"),
                    ("runner_netlist_closure", [{"sha256": "1" * 64}], "differ from the original shard"),
                    ("corner_ids", [], "expected one producing shard")):
                shard[key] = value
                with self.assertRaisesRegex(ValueError, message):
                    run()
                shard.update(kept)
            # provisional recoveries are counted as draws but give the corner no verdict
            self.assertTrue(all(t["rerun_identity"]["provisional"] == M.PROVISIONAL for t in out["rerun"]["transient"]))
            graded = C.grade_decision(out, 490, True, "grouped")
            self.assertEqual(graded["verdict"], "ungraded")
            self.assertIn("rerun result(s) provisional", graded["reason"])
            # the unpatched default refuses the fixture: the pin is what the command line enforces
            with self.assertRaisesRegex(ValueError, "not the audited one"):
                M.merge("tt_v3.30_tp27", prim, units, root, set(failed), {145})
            # SPICE names are case-insensitive: an upper-case reference still consumes the label
            used = "R1 a 0 {MC_SAMPLE_INDEX}\n"
            with self.assertRaisesRegex(ValueError, "consumes an mc_"):
                M.deck_seed(deck(1, 9) + used, deck(0, 9) + used, "d")
            # a withheld recovery is missing evidence, never a deterministic failure
            held = root / "rerun_tt_v3.30_tp27_mc142"
            held.rename(Path(tmp) / "held")
            with self.assertRaisesRegex(ValueError, "still needed.*mc142"):
                run()
            (Path(tmp) / "held").rename(held)
            # negative control: a rerun deck that differs in the circuit is not an identical rerun
            seed = prim["corners"][142]["monte_carlo"]["seed"]
            (root / "rerun_tt_v3.30_tp27_mc142" / "c_mc0" / "corner.cir").write_text(deck(0, seed, load="2p"))
            with self.assertRaisesRegex(ValueError, "decks differ"):
                run()

    def test_censored_draw_is_imputed_at_its_range_edge_for_claim_a(self):
        vals = normal_values(150, sd=1.2, seed=1)
        prim = make_report("tt_v3.30_tp27", vals, 3.3, 21)
        prim["corners"][2] = corner(2, NU - 1, 991, 990, 3.3)
        pop = C.apply_rerun(C.corner_population(prim, ("tt", 3.3, 27)), None)
        g = C.grade_decision(pop, 150, True, "grouped")
        self.assertEqual((g["n_censored"], g["n_failed"]), (1, 1))
        self.assertEqual(g["censored_imputation"]["n_censored"], 1)
        self.assertGreater(g["censored_imputation"]["imputed_bound_lsb"], g["bound_lsb"])

    def test_claim_b_exceedance_uses_the_worse_bin_edge(self):
        vals = normal_values(150, sd=0.6, seed=1)
        self.assertEqual(C.grade_decision(self.pop(vals), 150, True, "grouped")["abs_offset_exceedances"], 0)
        vals[0] = 6.3                                   # midpoint 6.25 mV; |6.25| + 0.25 = 6.50 > 6.445
        self.assertEqual(C.grade_decision(self.pop(vals), 150, True, "grouped")["abs_offset_exceedances"], 1)
        vals[0] = 5.9                                   # midpoint 5.75; 5.75 + 0.25 = 6.00 < 6.445
        self.assertEqual(C.grade_decision(self.pop(vals), 150, True, "grouped")["abs_offset_exceedances"], 0)

    def test_high_supply_corner_is_graded_at_its_3_30_v_reference(self):
        g = C.grade_decision(self.pop(normal_values(150, sd=1.2, seed=1), "ff_v3.63_tm40", vref=3.3, seed=5), 150, True, "grouped")
        self.assertEqual((g["vref_v"], g["point"]["vdd_v"]), (3.3, 3.63))
        self.assertAlmostEqual(g["lsb_mv"], LSB33, places=6)


class AuditedRerunClosure(unittest.TestCase):
    def test_the_repository_netlists_are_the_audited_ones_and_read_no_label(self):
        for name, digest in M.AUDITED["netlist_closure"].items():
            data = (TB.parents[2] / name).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), digest, name)
            self.assertIsNone(M.REFERENCE.search(data.decode()), name)


class BlockVerdict(unittest.TestCase):
    def graded(self, name, verdict, bound):
        return {"point": {"name": name}, "verdict": verdict, "bound_lsb": bound, "bound_mv": bound * LSB33,
                "reason": "r", "n_failed": 0, "n_valid": 150}

    def test_one_failing_corner_fails_the_block(self):
        b = C.block_verdict([self.graded(f"c{i}", "pass", 1.0) for i in range(44)] + [self.graded("c44", "fail", 2.1)])
        self.assertEqual((b["verdict"], b["failing_corners"], b["largest_valid_bound_corner"]), ("fail", ["c44"], "c44"))

    def test_pass_needs_all_45(self):
        self.assertEqual(C.block_verdict([self.graded(f"c{i}", "pass", 1.0 + i / 1000) for i in range(45)])["verdict"], "pass")
        b = C.block_verdict([self.graded(f"c{i}", "pass", 1.0) for i in range(44)])
        self.assertEqual(b["verdict"], "inconclusive")
        self.assertEqual(b["unresolved"], {})
        b = C.block_verdict([self.graded("a", "pass", 1.0), self.graded("b", "inconclusive", 0.5)])
        self.assertEqual(b["verdict"], "inconclusive")
        self.assertEqual(list(b["unresolved"]), ["b"])

    def test_largest_valid_bound_ignores_inconclusive_corners(self):
        b = C.block_verdict([self.graded("a", "pass", 1.2), self.graded("b", "inconclusive", 3.0)])
        self.assertEqual(b["largest_valid_bound_corner"], "a")


# ---- end to end on synthetic reports ---------------------------------------------
class EndToEnd(unittest.TestCase):
    def test_screen_then_decide_over_a_temp_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            names = [G.point_name(p, v, t) for p, v, t in G.screen_points()]
            for i, n in enumerate(names):
                vdd = C.parse_point(n)[1]
                d = root / "screen" / f"request_screen_{n}"
                d.mkdir(parents=True)
                (d / "report.json").write_text(json.dumps(make_report(n, normal_values(30, sd=1.2, seed=i), vdd, G.point_seed(n))))
            out = root / "screen.json"
            rc = C.main(["screen", "--reports-dir", str(root / "screen"), "--out", str(out)])
            self.assertEqual(rc, 0)
            screen = json.loads(out.read_text())
            self.assertEqual(screen["n_usable"], 45)
            self.assertTrue(screen["all_usable"])
            self.assertEqual(screen["decision_n"], 490 if screen["r_max"] > 0.8 else 150)
            self.assertEqual(len(screen["decision_order"]), 45)
            # decision reports at the decision reference with that N
            n = screen["decision_n"]
            for i, name in enumerate(screen["decision_order"]):
                vdd = C.parse_point(name)[1]
                vref = G.decision_supplies(vdd)["Vref"][0]
                d = root / "dec" / f"request_decision_{name}"
                d.mkdir(parents=True)
                (d / "report.json").write_text(json.dumps(make_report(name, normal_values(n, sd=1.2, seed=500 + i), vref,
                                                                       G.point_seed(name, G.DEC_BASE_SEED))))
            dout, csvp = root / "decision.json", root / "draws.csv"
            rc = C.main(["decide", "--screen", str(out), "--reports-dir", str(root / "dec"), "--out", str(dout),
                         "--draws-csv", str(csvp), "--normality", "grouped"])
            dec = json.loads(dout.read_text())
            self.assertEqual(dec["block"]["n_graded"], 45)
            # every corner is a normal population with a small spread: no valid bound can fail, and the
            # only way the block is not "pass" is a corner the 5 % gate rejected by chance (DR-0051's
            # multiplicity point), which must then be listed under `unresolved` with a normality reason
            self.assertIn(dec["block"]["verdict"], ("pass", "inconclusive"))
            self.assertEqual(dec["block"]["failing_corners"], [])
            self.assertEqual(dec["block"]["verdict"] == "pass", dec["block"]["unresolved"] == {})
            self.assertTrue(all("normality gate rejected" in w for w in dec["block"]["unresolved"].values()))
            self.assertEqual(rc, 0 if dec["block"]["verdict"] == "pass" else 1)
            self.assertEqual(dec["normality_mode"], "grouped")
            self.assertLess(dec["block"]["largest_valid_bound_lsb"], 2.0)
            # at the Bonferroni level for 45 separately gated corners the same normal block passes
            bout = root / "decision-bonferroni.json"
            rc = C.main(["decide", "--screen", str(out), "--reports-dir", str(root / "dec"), "--out", str(bout),
                         "--normality", "grouped", "--normality-alpha", str(0.05 / 45)])
            bonf = json.loads(bout.read_text())
            self.assertEqual((bonf["block"]["verdict"], bonf["block"]["unresolved"], rc), ("pass", {}, 0))
            self.assertAlmostEqual(bonf["normality_alpha"], 0.05 / 45)
            rows = csvp.read_text().splitlines()
            self.assertEqual(len(rows) - 1, 45 * n)
            self.assertEqual(len(rows[0].split(",")), 16)
            # the screening-stage record: compact .md + full .json, writer rules enforced, append-only
            stage = root / "stage"
            old_n = G.DEC_N
            G.DEC_N = n
            try:
                reqs = root / "reqs"
                reqs.mkdir()
                for name, text in G.decision_outputs().items():
                    (reqs / name).write_text(text)
                rc = C.main(["record", "--screen", str(out), "--requests-dir", str(reqs), "--record-id", "20990101-000000-abcdef12",
                             "--out-dir", str(stage), "--timestamp", "2099-01-01T00:00:00Z"])
                self.assertEqual(rc, 0)
                rec = json.loads((stage / "20990101-000000-abcdef12.json").read_text())
                self.assertEqual(rec["schema"], W.SCHEMA)
                self.assertEqual(rec["kind"], "campaign")
                self.assertEqual(W.validate_record(rec), [])
                self.assertEqual(len(rec["populations"]), 45)
                self.assertEqual(rec["decision_stage"]["n"], n)
                self.assertEqual(len(rec["decision_stage"]["requests_sha256"]), 64)
                md = (stage / "20990101-000000-abcdef12.md").read_text()
                self.assertIn(f"**N = {n}**", md)
                self.assertIn("r_max =", md)
                rows = [l for l in md.splitlines() if l.startswith("| ") and l[2:3].isdigit() and l.count("|") == 14]
                self.assertEqual(len(rows), 45)                           # one ranked row per corner
                self.assertIn("`klt-sim-000000000000`", rows[0])
                self.assertIn("Toolchain and provenance", md)
                self.assertEqual(W.check_seeds(rec["populations"]), None)   # every draw seed unique across the 45
                # append-only: a second write with the same id is refused and writes nothing new
                with self.assertRaises(FileExistsError):
                    C.main(["record", "--screen", str(out), "--requests-dir", str(reqs), "--record-id", "20990101-000000-abcdef12",
                            "--out-dir", str(stage)])
            finally:
                G.DEC_N = old_n
            # the protocol-as-written gate reports inconclusive at every corner and says why
            pout = root / "decision-protocol.json"
            C.main(["decide", "--screen", str(out), "--reports-dir", str(root / "dec"), "--out", str(pout)])
            prot = json.loads(pout.read_text())
            self.assertEqual(prot["block"]["verdict"], "inconclusive")
            self.assertTrue(all("anderson_darling" in w for w in prot["block"]["unresolved"].values()))
            self.assertEqual(prot["block"]["largest_valid_bound_corner"], None)


# ---- Claim B yield evidence (sim/adc-offset-mc/yield-evidence) -----------------------
    def test_all_identical_mismatch_off_control_is_not_a_path_failure(self):
        # The negative control PASSES when every mismatch-off draw reads one value. The first record of
        # the real 2026-12-01 screening stage came back `path_failure` on its own gate before this rule.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            names = [G.point_name(p, v, t) for p, v, t in G.screen_points()]
            for i, n in enumerate(names):
                d = root / "screen" / f"request_screen_{n}"
                d.mkdir(parents=True)
                (d / "report.json").write_text(json.dumps(make_report(n, normal_values(30, sd=1.2, seed=i),
                                                                        C.parse_point(n)[1], G.point_seed(n))))
            null = root / "null-report.json"
            null.write_text(json.dumps(make_report("tt_v3.30_tp27", [3.25] * 4, 3.3, G.MC_SEED)))
            out = root / "screen.json"
            rc = C.main(["screen", "--reports-dir", str(root / "screen"), "--null", str(null), "--out", str(out)])
            self.assertEqual(rc, 0)
            gate = json.loads(out.read_text())["null_control"]
            self.assertEqual(gate["stats"]["spread_mv"], 0.0)
            self.assertIsNone(gate["path_failure"])
            self.assertFalse(gate["mismatch_on"])
            # graded as a mismatch-ON population the same draws are still a path failure
            self.assertIsNotNone(C.corner_population(json.loads(null.read_text()), C.parse_point("tt_v3.30_tp27"))["path_failure"])
            pops = C.record_populations(json.loads(out.read_text()))
            rec = W.build_record(pops, "20261201-000000-00000000", "campaign")
            self.assertEqual((rec["status"], rec["flags"]), ("recorded", []))
            # a caller that hands the writer a flagged mismatch-off summary cannot fail the record either
            pops[-1]["summary"]["path_failure"] = "all identical"
            self.assertEqual(W.build_record(pops, "20261201-000000-00000000", "campaign")["status"], "recorded")
            pops[-1]["mismatch_on"] = True
            self.assertEqual(W.build_record(pops, "20261201-000000-00000000", "campaign")["status"], "path_failure")


class ShardedMembers(unittest.TestCase):
    """A request the fleet split into shards (README 6.7 item 3) has no single `job_id`: the committed
    record must still state every shard's fleet job id (issue #655 AC), never `None`. The first record of
    the real 2026-12-01 screening stage printed `None` for its 29 sharded corners and stubbed a second,
    empty "Stored evidence" heading ahead of the one the store tool appends."""

    def test_campaign_record_states_every_shard_job_id_and_stubs_no_stored_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            names = [G.point_name(p, v, t) for p, v, t in G.screen_points()]
            shard_ids = {}
            for i, n in enumerate(names):
                d = root / "screen" / f"request_screen_{n}"
                d.mkdir(parents=True)
                rep = make_report(n, normal_values(30, sd=1.2, seed=i), C.parse_point(n)[1], G.point_seed(n))
                if i % 2:                                   # every other screen went to the fleet in shards
                    shard_ids[n] = [f"klt-sim-{i:06d}{k:06d}" for k in range(6)]
                    rep = sharded(rep, shard_ids[n])
                (d / "report.json").write_text(json.dumps(rep))
            gate_ids = ["klt-sim-gate0000000", "klt-sim-gate0000001"]
            null = root / "null-report.json"
            null.write_text(json.dumps(sharded(make_report("tt_v3.30_tp27", [3.25] * 4, 3.3, G.MC_SEED), gate_ids)))
            out = root / "screen.json"
            self.assertEqual(C.main(["screen", "--reports-dir", str(root / "screen"), "--null", str(null), "--out", str(out)]), 0)
            screen = json.loads(out.read_text())
            self.assertEqual(screen["n_usable"], 45)
            sharded_prov = [p["provenance"] for p in screen["corners"] if p["provenance"].get("fleet")]
            self.assertEqual(len(sharded_prov), 22)
            self.assertTrue(all(p["job_id"] is None and len(p["job_ids"]) == 6 for p in sharded_prov))
            stage = root / "stage"
            old_n, G.DEC_N = G.DEC_N, screen["decision_n"]
            try:
                reqs = root / "reqs"
                reqs.mkdir()
                for name, text in G.decision_outputs().items():
                    (reqs / name).write_text(text)
                rc = C.main(["record", "--screen", str(out), "--requests-dir", str(reqs), "--record-id",
                             "20990101-000000-abcdef12", "--out-dir", str(stage), "--timestamp", "2099-01-01T00:00:00Z"])
            finally:
                G.DEC_N = old_n
            self.assertEqual(rc, 0)
            md = (stage / "20990101-000000-abcdef12.md").read_text()
            rows = [l for l in md.splitlines() if l.startswith("| ") and l[2:3].isdigit() and l.count("|") == 14]
            self.assertEqual(len(rows), 45)                           # one ranked row per corner
            self.assertNotIn("`None`", "\n".join(rows))
            for row in rows:
                for j in shard_ids.get(row.split("`")[1], ["klt-sim-000000000000"]):
                    self.assertIn(j, row, row)
            # the gate line states both of its shard ids too
            self.assertIn(f"Job `{', '.join(gate_ids)}`", md)
            # the store tool appends its own "Stored evidence" section: the generator must not stub one
            self.assertEqual(md.count("## Stored evidence"), 0)
            self.assertTrue(md.rstrip("\n").endswith("- none"))


class ClaimBYield(unittest.TestCase):
    def test_plan_is_fixed_by_n_and_sufficient_under_klt_s_two_sided_interval(self):
        """klt yield gates on the two-sided Clopper-Pearson lower bound (alpha/2)^(1/n) and calls the size
        sufficient only if both required counts are <= N; the plan must clear both at zero exceedances."""
        for n, (ty, h) in ((150, (0.97, 0.025)), (490, (0.99, 0.008))):
            plan = S.claim_b_plan(n)
            self.assertEqual((plan["target_yield"], plan["target_ci_halfwidth"]), (ty, h))
            required_n = math.ceil(math.log(0.025) / math.log(1 - 2 * h))
            required_for_target = math.ceil(math.log(0.025) / math.log(ty))
            self.assertLessEqual(required_n, n)
            self.assertLessEqual(required_for_target, n)
        self.assertGreater(S.claim_b_plan(150)["one_sided_lower_bound_zero_exceedances"], 0.98)   # the 6.5 table's 0.980

    def test_bundle_from_a_decide_run(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("ye655", TB.parent / "yield-evidence" / "build_yield_evidence.py")
        B = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(B)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            names = [G.point_name(p, v, t) for p, v, t in G.screen_points()]
            for i, n in enumerate(names):
                vdd = C.parse_point(n)[1]
                d = root / "screen" / f"request_screen_{n}"
                d.mkdir(parents=True)
                (d / "report.json").write_text(json.dumps(make_report(n, normal_values(30, sd=1.2, seed=i), vdd, G.point_seed(n))))
            out = root / "screen.json"
            C.main(["screen", "--reports-dir", str(root / "screen"), "--out", str(out)])
            n = json.loads(out.read_text())["decision_n"]
            # one corner carries a deterministic failure and a censored draw: both are exceedances for Claim B
            for i, name in enumerate(json.loads(out.read_text())["decision_order"]):
                vref = G.decision_supplies(C.parse_point(name)[1])["Vref"][0]
                vals = normal_values(n, sd=0.8, seed=500 + i)
                if i == 0:
                    vals[3] = None
                d = root / "dec" / f"request_decision_{name}"
                d.mkdir(parents=True)
                rep = make_report(name, vals, vref, G.point_seed(name, G.DEC_BASE_SEED))
                if i == 1:
                    rep["corners"][2] = corner(2, NU - 1, 991, 990, vref)
                (d / "report.json").write_text(json.dumps(rep))
            dout, csvp = root / "decision.json", root / "draws.csv"
            C.main(["decide", "--screen", str(out), "--reports-dir", str(root / "dec"), "--out", str(dout),
                    "--draws-csv", str(csvp), "--normality", "grouped", "--normality-alpha", str(0.05 / 45)])
            bundle = root / "bundle"
            B.build(csvp, dout, bundle)
            doc = json.loads((bundle / "mc-samples.json").read_text())
            lim = json.loads((bundle / "spec-limits.json").read_text())
            self.assertEqual(len(doc["measurements"]), 45)
            self.assertEqual(lim["target_ci_halfwidth"], S.claim_b_plan(n)["target_ci_halfwidth"])
            self.assertIn("DR-0038", lim["limit_source"])
            order = json.loads(out.read_text())["decision_order"]
            m0, m1 = doc["measurements"][:2]
            self.assertEqual(m0["source_corners"], [order[0]])
            self.assertEqual(m0["failed_unmeasurable"], 1)              # deterministic failure
            self.assertEqual(len(m0["samples"]), n - 1)
            self.assertEqual((m1["failed_unmeasurable"], len(m1["samples"])), (1, n - 1))   # censored draw
            self.assertEqual(m0["negative_control"]["not_applicable"], True)
            lsb = G.decision_supplies(C.parse_point(order[0])[1])["Vref"][0] / 1024 * 1e3
            self.assertAlmostEqual(lim["measurements"][m0["name"]]["max"], 2 - 0.25 / lsb)
            self.assertAlmostEqual(lim["measurements"][m0["name"]]["target_yield"], S.claim_b_plan(n)["target_yield"])
            self.assertTrue(all(m["errored"] == 0 and "failed_unmeasurable" not in m for m in doc["measurements"][2:]))
            # every draw of every corner is accounted for: valid + failed_unmeasurable + errored == N
            self.assertEqual(sum(len(m["samples"]) + m.get("failed_unmeasurable", 0) + m["errored"] for m in doc["measurements"]), 45 * n)
            B.build(csvp, dout, bundle)                                 # idempotent
            self.assertEqual(json.loads((bundle / "mc-samples.json").read_text()), doc)

    def test_provisional_rerun_withholds_the_corner_s_spread_and_yield_verdicts(self):
        """Passed or failed, a provisional 6.6 rerun leaves its corner without either verdict."""
        import importlib.util
        spec = importlib.util.spec_from_file_location("ye655p", TB.parent / "yield-evidence" / "build_yield_evidence.py")
        B = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(B)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            names = [G.point_name(p, v, t) for p, v, t in G.screen_points()[:2]]
            for i, n in enumerate(names):
                d = root / "screen" / f"request_screen_{n}"
                d.mkdir(parents=True)
                (d / "report.json").write_text(json.dumps(make_report(n, normal_values(30, sd=1.2, seed=i), C.parse_point(n)[1], G.point_seed(n))))
            out = root / "screen.json"
            C.main(["screen", "--reports-dir", str(root / "screen"), "--out", str(out)])
            screen = json.loads(out.read_text())
            n, (bad, clean) = screen["decision_n"], screen["decision_order"]
            reports = {}
            for i, name in enumerate((bad, clean)):
                vref = G.decision_supplies(C.parse_point(name)[1])["Vref"][0]
                vals = normal_values(n, sd=0.8, seed=500 + i)
                if name == bad:
                    vals[140] = None
                reports[name] = make_report(name, vals, vref, G.point_seed(name, G.DEC_BASE_SEED))
                d = root / "dec" / f"request_decision_{name}"
                d.mkdir(parents=True)
                (d / "report.json").write_text(json.dumps(reports[name]))
            old = reports[bad]["corners"][140]
            vref = G.decision_supplies(C.parse_point(bad)[1])["Vref"][0]
            for outcome, up_at in (("transient", 20), ("deterministic", NU - 1)):
                new = corner(140, up_at, old["monte_carlo"]["seed"], old["monte_carlo"]["mismatch_seed"], vref)
                new["rerun_identity"] = {"provisional": M.PROVISIONAL}
                d = root / outcome / f"request_decision_{bad}"
                d.mkdir(parents=True)
                (d / "report.json").write_text(json.dumps({"corners": [new]}))
                dout, csvp, bundle = root / f"{outcome}.json", root / f"{outcome}.csv", root / f"bundle-{outcome}"
                C.main(["decide", "--screen", str(out), "--reports-dir", str(root / "dec"), "--rerun-dir", str(root / outcome),
                        "--out", str(dout), "--draws-csv", str(csvp), "--normality", "grouped"])
                dec = json.loads(dout.read_text())
                self.assertEqual([t["sample_index"] for t in dec["populations"][0]["rerun"][outcome]], [140])
                self.assertEqual(dec["corners"][0]["verdict"], "ungraded", outcome)
                self.assertIn("provisional", dec["corners"][0]["reason"])
                B.build(csvp, dout, bundle)
                doc = json.loads((bundle / "mc-samples.json").read_text())
                lim = json.loads((bundle / "spec-limits.json").read_text())
                self.assertEqual([m["source_corners"] for m in doc["measurements"]], [[clean]])
                self.assertEqual(list(lim["measurements"]), [f"offset_abs_{clean}_lsb"])
                self.assertIn(f"{bad} (draws 140)", lim["limit_source"])

    def test_incomplete_decision_run_emits_only_the_corners_with_reports(self):
        """`decide` grades only the corners that have a report; the builder iterated every name in
        `decision_order`, and the entry it created for a corner still on the fleet has `vref` None
        (TypeError on `vref / 1024`). A run in progress must emit exactly the graded corners, in
        decision order, and nothing else."""
        import importlib.util
        spec = importlib.util.spec_from_file_location("ye655c", TB.parent / "yield-evidence" / "build_yield_evidence.py")
        B = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(B)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            names = [G.point_name(p, v, t) for p, v, t in G.screen_points()[:3]]
            for i, n in enumerate(names):
                d = root / "screen" / f"request_screen_{n}"
                d.mkdir(parents=True)
                (d / "report.json").write_text(json.dumps(make_report(n, normal_values(30, sd=1.2, seed=i), C.parse_point(n)[1], G.point_seed(n))))
            out = root / "screen.json"
            C.main(["screen", "--reports-dir", str(root / "screen"), "--out", str(out)])
            screen = json.loads(out.read_text())
            n, order = screen["decision_n"], screen["decision_order"]
            for i in (0, 2):                                            # the second corner in order has not come back
                name = order[i]
                vref = G.decision_supplies(C.parse_point(name)[1])["Vref"][0]
                d = root / "dec" / f"request_decision_{name}"
                d.mkdir(parents=True)
                (d / "report.json").write_text(json.dumps(make_report(name, normal_values(n, sd=0.8, seed=500 + i), vref, G.point_seed(name, G.DEC_BASE_SEED))))
            dout, csvp = root / "decision.json", root / "draws.csv"
            C.main(["decide", "--screen", str(out), "--reports-dir", str(root / "dec"), "--out", str(dout),
                    "--draws-csv", str(csvp), "--normality", "grouped"])
            self.assertEqual([g["point"]["name"] for g in json.loads(dout.read_text())["corners"]], [order[0], order[2]])
            self.assertEqual(len(json.loads(dout.read_text())["decision_order"]), 3)
            bundle = root / "bundle"
            B.build(csvp, dout, bundle)
            doc = json.loads((bundle / "mc-samples.json").read_text())
            self.assertEqual([m["source_corners"][0] for m in doc["measurements"]], [order[0], order[2]])
            self.assertEqual(sum(len(m["samples"]) for m in doc["measurements"]), 2 * n)


if __name__ == "__main__":
    unittest.main()
