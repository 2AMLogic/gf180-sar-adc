"""What `layout/power/run_power.py` cites and compares against (PR #1385).

An overridden resistance must carry the citation of the corner that set it,
and the record's "change against the previous record" must read an earlier,
completed record's own verdicts. No `klt` needed.
"""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from _loadmod import load_module

POWER = Path(__file__).resolve().parents[2] / "layout" / "power"
power = load_module("power_record_evidence", POWER / "run_power.py")

ROLES = (
    ("stackup", "sheet_resistance_ohm_per_sq", "sheet_resistance_source"),
    ("vias", "resistance_ohm", "resistance_ohm_source"),
)


class ResistanceCitationTests(unittest.TestCase):
    def test_each_case_cites_whatever_set_the_value(self):
        manifest = power.load_manifest(power.CASES)
        base = power.load_manifest(str(POWER / manifest["base_spec"]))
        for case in manifest["cases"]:
            spec = power.compose_spec(base, manifest, case)
            corner = manifest["resistance_corners"][case["resistance_corner"]]
            for section, value, source in ROLES:
                for before, after in zip(base[section], spec[section]):
                    with self.subTest(case=case["name"], role=before["name"]):
                        if after[value] == before[value]:
                            self.assertEqual(after.get(source), before.get(source))
                        else:
                            self.assertIn(case["resistance_corner"], after[source])
                            self.assertIn(corner["source"], after[source])


RECORD = """## Result

| Case | Supply landed at | R corner | Current | Worst site | Worst combined | Budget | EM |
|---|---|---|---|---|---:|---|---|
| `a` | X | nominal | avg | COMPARATOR | 24.399 mV | **PASS** | `pass_partial` |
"""


class PreviousRecordTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.reports = Path(tmp.name) / "reports"
        self.records = Path(tmp.name) / "records"
        self.reports.mkdir()
        self.records.mkdir()
        for name, value in (("REPORTS_DIR", self.reports), ("RECORDS_DIR", self.records)):
            patcher = mock.patch.object(power, name, str(value))
            patcher.start()
            self.addCleanup(patcher.stop)

    def slot(self, rec_id, record=None):
        os.mkdir(self.reports / rec_id)
        if record is not None:
            (self.records / f"{rec_id}.md").write_text(record, encoding="utf-8")
            (self.reports / rec_id / "toolchain.json").write_text("{}")
            (self.reports / rec_id / "a.power.json").write_text('{"networks": []}')

    def compare(self, budget_status="pass"):
        derived = {
            "worst_combined_mv": 24.399,
            "budget_status": budget_status,
            "em": {"status": "pass_partial"},
            "worst_site": "COMPARATOR",
        }
        results = [{"name": "a", "derived": derived, "report": {"networks": []}}]
        return "\n".join(power.change_against_previous("3-c", {}, results))

    def test_interrupted_and_later_slots_are_not_the_previous_record(self):
        self.slot("1-a", RECORD)
        self.slot("2-b")  # interrupted mint: reserved, never completed
        self.slot("4-d", RECORD)  # concurrent, later
        self.assertIn("Previous record `1-a`", self.compare())

    def test_no_earlier_completed_record(self):
        self.slot("2-b")
        self.assertIn("No earlier record", self.compare())

    def test_the_verdict_is_the_one_the_previous_record_reached(self):
        self.slot("1-a", RECORD)
        self.assertIn("No budget, EM or worst-site verdict moved", self.compare())
        text = self.compare(budget_status="fail")
        self.assertIn("fail (was pass)", text)
        self.assertIn("Verdicts that moved:", text)

    def test_an_unreadable_previous_verdict_is_reported_not_assumed(self):
        self.slot("1-a", "no result table here\n")
        text = self.compare()
        self.assertIn("Verdict comparison unavailable for: `a`", text)
        self.assertNotIn("verdict moved", text)

    def test_the_largest_change_names_the_cases_it_covers(self):
        def report(droop, node="n1"):
            node_row = {"id": node, "droop_mv": droop, "voltage_v": 3.3}
            nets = ("vdd", "vss")
            return {
                "networks": [
                    {
                        "net": n,
                        "islands": [
                            {
                                "island_id": f"{n}#0",
                                "nodes": [
                                    {"id": node, "layer": "M1", "x_um": 0, "y_um": 0}
                                ],
                                "edges": [],
                            }
                        ],
                    }
                    for n in nets
                ],
                "ir_drop_map": {
                    "nets": [
                        {
                            "net": n,
                            "islands": [
                                {
                                    "island_id": f"{n}#0",
                                    "solved": True,
                                    "pad_current_a": 0.0,
                                    "nodes": [node_row],
                                    "edges": [],
                                }
                            ],
                        }
                        for n in nets
                    ]
                },
            }

        self.slot("1-a", RECORD)
        for name in ("a", "reshaped"):
            (self.reports / "1-a" / f"{name}.power.json").write_text(
                json.dumps(report(1.0))
            )
        derived = {
            "worst_combined_mv": 24.399,
            "budget_status": "pass",
            "em": {"status": "pass_partial"},
            "worst_site": "COMPARATOR",
        }

        def compare(*cases):
            results = [
                {"name": name, "derived": derived, "report": new}
                for name, new in cases
            ]
            return "\n".join(power.change_against_previous("3-c", {}, results))

        full = compare(("a", report(1.5)), ("reshaped", report(1.0)))
        self.assertIn("over every case: droop 0.5 mV", full)
        self.assertNotIn("Not compared", full)

        partial = compare(
            ("a", report(1.5)),
            ("reshaped", report(1.0, node="n2")),
            ("new-landing", report(1.0)),
        )
        self.assertNotIn("every case", partial)
        self.assertIn("over the 1 of 3 cases compared: droop 0.5 mV", partial)
        self.assertIn("Not compared: `reshaped`, `new-landing`", partial)

        none = compare(("new-landing", report(1.0)))
        self.assertNotIn("Largest absolute change", none)
        self.assertIn("Not compared: `new-landing`", none)


if __name__ == "__main__":
    unittest.main()
