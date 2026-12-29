"""`layout/power/run_power.py` asserts the `provenance` block `klt power`
emits since klayout-tools#2349 (in the pinned 0.10.0), and records what
moved against the previous record.

Until that release `klt power` echoed `file`/`spec` as bare paths and nothing
else, so the runner stamped its own `_layout_sha256` and failed any report
that carried a `provenance` block -- a stand-in designed to be retired the
day the tool grew the real thing. These tests pin the retired form: the
tool's own `provenance.input.content_hash` and `provenance.spec.content_hash`
are what tie a report to the bytes it read, and the runner's stamp is gone.

No `klt` needed: every case replays a committed report.
"""

import copy
import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from _loadmod import load_module

POWER = Path(__file__).resolve().parents[2] / "layout" / "power"
power = load_module("power_provenance", POWER / "run_power.py")

# run_power.py puts layout/ on sys.path for its own klt_env import.
from klt_env import latest_record, sha256  # noqa: E402

LAYOUT_SHA = "0" * 64
SPEC_SHA = "1" * 64


def provenance_block(layout_sha: str = LAYOUT_SHA, spec_sha: str = SPEC_SHA) -> dict:
    return {
        "klt_version": "0.10.0",
        "klayout_version": "0.30.13",
        "input": {"content_hash": f"sha256:{layout_sha}", "role": "layout"},
        "spec": {"content_hash": f"sha256:{spec_sha}"},
    }


class CommittedReportFixture(unittest.TestCase):
    """One committed report, re-composed spec and manifest, loaded once."""

    @classmethod
    def setUpClass(cls):
        cls.manifest = power.load_manifest(power.CASES)
        cls.case = cls.manifest["cases"][0]
        cls.report_dir = Path(power.REPORTS_DIR) / latest_record(power.REPORTS_DIR)
        name = cls.case["name"]
        with open(cls.report_dir / f"{name}.power.json", encoding="utf-8") as fh:
            cls.report = json.load(fh)
        cls.report.pop("_klt_exit_code", None)
        cls.report.pop("_layout_sha256", None)
        # Each test supplies the provenance block it asserts against.
        cls.report.pop("provenance", None)
        with open(cls.report_dir / f"{name}.power-spec.json", encoding="utf-8") as fh:
            cls.spec = json.load(fh)
        cls.layout_sha = cls.manifest["layout_sha256"]

    def failures(self, report, spec_path=None):
        failures, _derived = power.check_case(
            self.case, report, 0, self.spec, self.manifest, self.layout_sha,
            spec_path=spec_path,
        )
        return failures

    def only_provenance_failures(self, failures):
        return [f for f in failures if "provenance" in f or "_layout_sha256" in f]


class SolvedSampleTests(CommittedReportFixture):
    def test_an_omitted_zero_current_sample_is_refused(self):
        report = copy.deepcopy(self.report)
        report["provenance"] = provenance_block(self.layout_sha)
        coverage = lambda: [f for f in self.failures(report) if "solved sample" in f]
        self.assertEqual(coverage(), [])
        samples, index = next(
            (island["edges"], i)
            for net in report["ir_drop_map"]["nets"]
            for island in net["islands"]
            for i, edge in enumerate(island["edges"])
            if edge["current_a"] == 0
        )
        del samples[index]
        self.assertEqual(len(coverage()), 1)

    def test_a_null_value_on_a_solved_sample_is_refused(self):
        coverage = lambda r: [f for f in self.failures(r) if "solved sample" in f]
        for where, kind, field in (
            ("ir_drop_map", "nodes", "voltage_v"),
            ("ir_drop_map", "nodes", "droop_mv"),
            ("ir_drop_map", "edges", "current_a"),
            ("ir_drop_map", None, "pad_current_a"),
            ("networks", "edges", "resistance_ohm"),
        ):
            with self.subTest(field=field):
                report = copy.deepcopy(self.report)
                report["provenance"] = provenance_block(self.layout_sha)
                nets = report[where]["nets"] if where == "ir_drop_map" else report[where]
                islands = [i for net in nets for i in net["islands"]]
                for island in islands:
                    for entry in island[kind] if kind else [island]:
                        entry[field] = None
                # Compare: two equally incomplete reports are not a zero delta.
                self.assertIsNone(power.report_deltas(report, copy.deepcopy(report)))
                self.assertIsNone(power.report_deltas(self.report, report))
                # Verify: the committed-report check refuses it.
                self.assertFalse(power.solved_covers_network(report))
                if field == "voltage_v":
                    self.assertEqual(len(coverage(report)), 1)

    def test_a_non_finite_or_boolean_sample_is_refused(self):
        for value in (float("nan"), float("inf"), False, 10**400):
            with self.subTest(value=str(value)[:8]):
                report = copy.deepcopy(self.report)
                nets = report["ir_drop_map"]["nets"]
                nets[0]["islands"][0]["nodes"][0]["voltage_v"] = value
                self.assertFalse(power.solved_covers_network(report))
                self.assertIsNone(power.report_deltas(self.report, report))

    def test_a_duplicate_id_is_refused_in_either_order(self):
        """A lookup map keeps one of two entries; which one is position."""

        def nets(report, where):
            return report[where]["nets"] if where == "ir_drop_map" else report[where]

        def duplicate(wheres, kind, position):
            report = copy.deepcopy(self.report)
            report["provenance"] = provenance_block(self.layout_sha)
            for where in wheres:
                island = nets(report, where)[0]["islands"][0]
                entries = island[kind] if kind else nets(report, where)[0]["islands"]
                copied = copy.deepcopy(entries[0])
                if where == "ir_drop_map" and kind != "edges":
                    node = copied["nodes"][0] if kind is None else copied
                    node["voltage_v"] -= 1.0
                entries.insert(position * len(entries), copied)
            return report

        both = ("networks", "ir_drop_map")
        for wheres, kind in (
            (("ir_drop_map",), None),
            (("networks",), None),
            (both, None),
            (both, "nodes"),
            (both, "edges"),
        ):
            for position in (0, 1):
                with self.subTest(wheres=wheres, kind=kind, position=position):
                    report = duplicate(wheres, kind, position)
                    self.assertFalse(power.solved_covers_network(report))
                    if kind is None and "networks" in wheres:
                        # A second geometry island is already refused outright.
                        with self.assertRaises(power.ToolingError):
                            self.failures(report)
                    else:
                        self.assertEqual(
                            len([f for f in self.failures(report) if "solved sample" in f]),
                            1,
                        )
                    self.assertIsNone(power.report_deltas(self.report, report))
                    self.assertIsNone(power.report_deltas(report, self.report))
                    self.assertIsNone(
                        power.report_deltas(report, copy.deepcopy(report))
                    )
                    if "networks" in wheres:
                        self.assertFalse(power.same_network(report, report))

    def test_a_null_current_across_a_zero_ohm_edge_is_accepted(self):
        report = copy.deepcopy(self.report)
        edge = report["networks"][0]["islands"][0]["edges"][0]
        edge["resistance_ohm"] = 0.0
        samples = report["ir_drop_map"]["nets"][0]["islands"][0]["edges"]
        next(e for e in samples if e["id"] == edge["id"])["current_a"] = None
        self.assertTrue(power.solved_covers_network(report))


class ProvenanceAssertionTests(CommittedReportFixture):
    def test_matching_provenance_is_asserted_not_refused(self):
        report = dict(self.report, provenance=provenance_block(self.layout_sha))
        self.assertEqual(self.only_provenance_failures(self.failures(report)), [])

    def test_the_tool_hash_is_compared_to_the_committed_geometry(self):
        report = dict(self.report, provenance=provenance_block("f" * 64))
        failures = self.only_provenance_failures(self.failures(report))
        self.assertEqual(len(failures), 1, failures)
        self.assertIn("provenance.input.content_hash", failures[0])
        self.assertIn(f"sha256:{self.layout_sha}", failures[0])

    def test_a_report_without_provenance_is_refused(self):
        failures = self.only_provenance_failures(self.failures(dict(self.report)))
        self.assertEqual(len(failures), 1, failures)
        self.assertIn("provenance", failures[0])

    def test_the_spec_hash_is_compared_to_the_spec_file_the_tool_read(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            spec_path = Path(tmp) / "case.power-spec.json"
            with open(spec_path, "w", encoding="utf-8") as fh:
                json.dump(self.spec, fh, indent=2)
                fh.write("\n")
            good = dict(
                self.report,
                provenance=provenance_block(self.layout_sha, sha256(spec_path)),
            )
            self.assertEqual(self.only_provenance_failures(self.failures(good, spec_path)), [])

            bad = dict(
                self.report,
                provenance=provenance_block(self.layout_sha, "e" * 64),
            )
            failures = self.only_provenance_failures(self.failures(bad, spec_path))
            self.assertEqual(len(failures), 1, failures)
            self.assertIn("provenance.spec.content_hash", failures[0])

    def test_the_runners_own_layout_stamp_is_retired(self):
        report = dict(self.report, provenance=provenance_block(self.layout_sha))
        self.assertNotIn("_layout_sha256", report)
        self.assertEqual(self.only_provenance_failures(self.failures(report)), [])


class MainStampsNoStandInTests(CommittedReportFixture):
    def test_check_no_longer_writes_a_layout_sha_into_the_report(self):
        seen = []
        real_check = power.check_case

        def capture(case, report, exit_code, spec, manifest, layout_sha, previous=None, **kw):
            seen.append(dict(report))
            return real_check(case, report, exit_code, spec, manifest, layout_sha, previous, **kw)

        def replay(_klt, _layout, spec_path, *, want_text=True):
            name = Path(spec_path).name.removesuffix(".power-spec.json")
            with open(
                self.report_dir / f"{name}.power.json", encoding="utf-8"
            ) as fh:
                report = json.load(fh)
            report.pop("_layout_sha256", None)
            exit_code = report.pop("_klt_exit_code", None)
            report["provenance"] = provenance_block(self.layout_sha, sha256(spec_path))
            return report, "", exit_code

        with (
            mock.patch.object(power, "resolve_klt", return_value=("klt", {})),
            mock.patch.object(power, "run_case", replay),
            mock.patch.object(power, "check_case", capture),
            mock.patch.object(sys, "argv", ["run_power.py", "--check"]),
            redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(power.main(), power.EXIT_OK)
        self.assertEqual(len(seen), len(self.manifest["cases"]))
        for report in seen:
            self.assertNotIn("_layout_sha256", report)
            self.assertEqual(
                report["provenance"]["input"]["content_hash"], f"sha256:{self.layout_sha}"
            )


class ReportDeltaTests(CommittedReportFixture):
    def test_identical_reports_delta_zero_everywhere(self):
        deltas = power.report_deltas(self.report, copy.deepcopy(self.report))
        self.assertEqual(set(deltas), {"droop_mv", "voltage_v", "current_a",
                                       "resistance_ohm", "pad_current_a"})
        for field, value in deltas.items():
            self.assertEqual(value, 0.0, field)

    def test_a_moved_droop_is_reported_under_its_own_field(self):
        moved = copy.deepcopy(self.report)
        node = moved["ir_drop_map"]["nets"][0]["islands"][0]["nodes"][0]
        node["droop_mv"] = node["droop_mv"] + 0.5
        deltas = power.report_deltas(self.report, moved)
        self.assertAlmostEqual(deltas["droop_mv"], 0.5)
        self.assertEqual(deltas["current_a"], 0.0)
        self.assertEqual(deltas["resistance_ohm"], 0.0)

    def test_a_moved_edge_resistance_is_reported(self):
        moved = copy.deepcopy(self.report)
        edge = moved["networks"][0]["islands"][0]["edges"][0]
        edge["resistance_ohm"] = edge["resistance_ohm"] + 2.0
        self.assertAlmostEqual(power.report_deltas(self.report, moved)["resistance_ohm"], 2.0)

    def test_a_changed_network_shape_is_not_a_number(self):
        moved = copy.deepcopy(self.report)
        moved["networks"][0]["islands"][0]["edges"].pop()
        self.assertIsNone(power.report_deltas(self.report, moved))

    def test_an_unmatched_solved_sample_is_not_a_number(self):
        """Geometry intact, one voltage or current sample gone."""
        for kind in ("nodes", "edges"):
            partial = copy.deepcopy(self.report)
            partial["ir_drop_map"]["nets"][1]["islands"][0][kind].pop()
            for label, old, new in (
                ("old lacks it", partial, self.report),
                ("new lacks it", self.report, partial),
                ("both lack it", partial, copy.deepcopy(partial)),
            ):
                with self.subTest(kind=kind, case=label):
                    self.assertIsNone(power.report_deltas(old, new))

    def test_a_reused_id_is_not_a_number(self):
        """Same id sets, different metal: nothing may be subtracted."""
        for kind, field, value in (
            ("nodes", "x_um", 9999.0),
            ("nodes", "layer", "Metal9"),
            ("edges", "layer", "Metal9"),
            ("edges", "kind", "other"),
            ("edges", "to", "n-other"),
        ):
            with self.subTest(kind=kind, field=field):
                moved = copy.deepcopy(self.report)
                moved["networks"][0]["islands"][0][kind][0][field] = value
                self.assertIsNone(power.report_deltas(self.report, moved))

    def test_the_historical_renumbered_pair_is_not_compared(self):
        old, new = (
            power.load_manifest(
                str(Path(power.REPORTS_DIR) / slot / "landed.COMPARATOR.power.json")
            )
            for slot in ("20260923-070149-e84ad26", "20260923-084734-5f13cf9")
        )
        self.assertIsNone(power.report_deltas(old, new))
        text = "; ".join(power.em_changes(old, new))
        for claim in ("newly failing", "no longer failing", "still failing", "worst edge"):
            self.assertNotIn(claim, text)

    def test_no_previous_report_is_no_delta(self):
        self.assertIsNone(power.report_deltas(None, self.report))


class EmChangeTests(CommittedReportFixture):
    """A case that grades `fail` on both sides can still have moved."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        name = "peak-upper-bound.COMPARATOR"
        cls.case = next(c for c in cls.manifest["cases"] if c["name"] == name)
        with open(cls.report_dir / f"{name}.power.json", encoding="utf-8") as fh:
            cls.report = json.load(fh)
        cls.report.pop("_klt_exit_code", None)
        with open(cls.report_dir / f"{name}.power-spec.json", encoding="utf-8") as fh:
            cls.spec = json.load(fh)

    def moved_report(self):
        """One failing `vdd` edge stops failing; `vss`'s worst edge is renamed."""
        moved = copy.deepcopy(self.report)
        verdict = moved["em_verdict"]
        nets = {n["net"]: n for n in verdict["nets"]}
        gone = nets["vdd"]["failing_edges"].pop(0)
        nets["vdd"]["fail_count"] -= 1
        verdict["fail_count"] -= 1
        nets["vss"]["worst_case"]["edge_id"] = "e-moved"
        return moved, f"vdd/{gone['edge_id']}"

    def test_identical_verdicts_report_nothing(self):
        self.assertEqual(power.em_changes(self.report, copy.deepcopy(self.report)), [])

    def test_changed_failures_under_the_same_status_are_named(self):
        self.assertEqual(self.report["em_verdict"]["status"], "fail")
        moved, gone = self.moved_report()
        text = "; ".join(power.em_changes(self.report, moved))
        count = self.report["em_verdict"]["fail_count"]
        self.assertIn(f"failing edges {count} -> {count - 1}", text)
        self.assertIn(f"1 no longer failing: {gone}", text)
        self.assertIn("-> vss/e-moved", text)

    def test_the_record_comparison_does_not_call_it_unchanged(self):
        moved, gone = self.moved_report()
        name = self.case["name"]
        derived = self.check_derived()
        prev_id = self.report_dir.name
        lines = "\n".join(
            power.change_against_previous(
                "99999999-999999-00000000",
                self.manifest,
                [{"name": name, "report": moved, "derived": derived}],
            )
        )
        self.assertIn(prev_id, lines)
        self.assertIn("fail (detail moved)", lines)
        self.assertIn(f"`{name}` EM detail:", lines)
        self.assertIn(gone, lines)
        self.assertNotIn("No budget, EM or worst-site verdict moved", lines)

    def comparison(self, report):
        return "\n".join(
            power.change_against_previous(
                "99999999-999999-00000000",
                self.manifest,
                [
                    {
                        "name": self.case["name"],
                        "report": report,
                        "derived": self.check_derived(),
                    }
                ],
            )
        )

    def test_cases_only_in_the_previous_run_are_reported(self):
        """This run holds one case, so every other previous one is removed."""
        text = self.comparison(copy.deepcopy(self.report))
        names = [c["name"] for c in self.manifest["cases"]]
        gone = next(n for n in names if n != self.case["name"])
        self.assertIn("Removed cases", text)
        self.assertIn(f"| `{gone}` | ", text)
        self.assertIn("-> removed", text)
        self.assertIn("cases compared", text)
        self.assertNotIn("over every case", text)
        self.assertNotIn("verdict moved in any case", text)
        self.assertIn("Among the 1 cases matched by name", text)

    def test_unmatched_networks_are_marked_in_the_record(self):
        moved = copy.deepcopy(self.report)
        moved["networks"][0]["islands"][0]["nodes"][0]["x_um"] = 9999.0
        text = self.comparison(moved)
        self.assertIn("fail (edges n/a)", text)
        self.assertIn("do not correspond", text)
        self.assertNotIn("verdict moved in any case", text)

    def check_derived(self):
        _failures, derived = power.check_case(
            self.case, self.report, 0, self.spec, self.manifest, self.layout_sha
        )
        return derived


if __name__ == "__main__":
    unittest.main()
