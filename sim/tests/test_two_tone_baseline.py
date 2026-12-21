"""Guards for the 27-corner two-tone 1x extracted baseline (issue #1348).

* the capture index covers exactly the 27-corner grid at two tones, with the
  four #943 governing corners marked reused and 46 left to run;
* the #943 resolution rule: a row verdict is claimed only when both tones fall
  on one side of it, and is `unresolved by capture` when they straddle it;
* submission priority completes the low-supply set and whole corners first;
* the request-name prefix maps each capture onto its tone's request directory.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from _loadmod import load_module

REPO = Path(__file__).resolve().parents[2]
DATA = REPO / "sim/adc-enob-fft/investigations/20261221-issue-1348-data"

COLLATE = load_module("issue1348_collate", DATA / "collate.py")
SUBMIT = load_module("issue1348_submit", DATA / "submit_collect.py")

GOVERNING = {"ss_-40c_2.97v", "ss_27c_2.97v", "ss_125c_2.97v", "ff_125c_2.97v"}


class CaptureIndexTests(unittest.TestCase):
    def test_grid_is_27_corners_at_two_tones(self):
        caps = COLLATE.CAPTURES
        self.assertEqual(len(caps), 54)
        corners = {c["corner_id"] for c in caps}
        self.assertEqual(len(corners), 27)
        for cid in corners:
            legs = sorted(c["leg"] for c in caps if c["corner_id"] == cid)
            self.assertEqual(legs, ["t115", "t125"], cid)
        self.assertEqual({(c["leg"], c["bin"]) for c in caps},
                         {("t125", 125), ("t115", 115)})
        self.assertEqual(COLLATE.LEG_BIN, {"t125": 125, "t115": 115})

    def test_governing_corners_are_reused_and_the_rest_new(self):
        reused = [c for c in COLLATE.CAPTURES if c["governing"]]
        self.assertEqual({c["corner_id"] for c in reused}, GOVERNING)
        self.assertEqual(len(reused), 8)
        new = [c for c in COLLATE.CAPTURES if not c["governing"]]
        self.assertEqual(len(new), 46)
        self.assertEqual({c["name"] for c in new},
                         {p.stem for p in (DATA / "requests").glob("*.json")})
        self.assertEqual(COLLATE.GRID["n"], 256)
        self.assertEqual(COLLATE.GRID["timeout_s"], 3300)

    def test_decks_are_the_943_record_hashes(self):
        self.assertEqual(COLLATE.CAPS["deck_sha256"], {
            "t125": "541582aca616e78eed76cc20ae65bbf2ba9168c2ba97d7451c7f652c02ceda97",
            "t115": "7e209f47060d3893af748cf0f8c9e06f94c3af5909e0a2bdc708d901263fb646",
        })


class ResolutionRuleTests(unittest.TestCase):
    def test_both_tones_one_side_is_that_verdict(self):
        self.assertEqual(COLLATE.verdict(63.0, 64.0, 62.0, above=False), "pass")
        self.assertEqual(COLLATE.verdict(58.0, 60.0, 62.0, above=False), "fail")
        self.assertEqual(COLLATE.verdict(9.2, 9.4, 9.0, above=True), "pass")
        self.assertEqual(COLLATE.verdict(8.7, 8.9, 9.0, above=True), "fail")

    def test_straddling_the_row_is_unresolved_by_capture(self):
        self.assertEqual(COLLATE.verdict(58.59, 63.24, 62.0, above=False),
                         "unresolved by capture")
        self.assertEqual(COLLATE.verdict(8.844, 9.070, 9.0, above=True),
                         "unresolved by capture")

    def test_row_edges_follow_the_ratified_comparators(self):
        """SFDR >= 62 passes at exactly 62; ENOB > 9.0 fails at exactly 9.0."""
        self.assertEqual(COLLATE.verdict(62.0, 62.0, 62.0, above=False), "pass")
        self.assertEqual(COLLATE.verdict(9.0, 9.0, 9.0, above=True), "fail")
        self.assertEqual(COLLATE.verdict(9.0, 9.1, 9.0, above=True),
                         "unresolved by capture")

    def test_per_tone_reports_a_missing_tone_as_missing(self):
        self.assertEqual(COLLATE.per_tone(None, 63.0, 62.0, above=False), ("missing", "pass"))
        self.assertEqual(COLLATE.per_tone(61.0, None, 62.0, above=False), ("fail", "missing"))


class OrderingTests(unittest.TestCase):
    def test_table_order_is_process_then_temperature_then_supply(self):
        ids = ["ff_125c_3.63v", "ss_-40c_2.97v", "tt_27c_3.30v", "ss_27c_2.97v"]
        self.assertEqual(sorted(ids, key=COLLATE.sort_key),
                         ["tt_27c_3.30v", "ss_-40c_2.97v", "ss_27c_2.97v", "ff_125c_3.63v"])

    def test_priority_completes_low_supply_and_whole_corners_first(self):
        def cap(proc, temp, supply, leg):
            return {"proc": proc, "temp_c": temp, "supply_v": supply, "leg": leg,
                    "bin": 125 if leg == "t125" else 115}

        late = cap("tt", 27, 3.63, "t125")
        early = cap("ss", -40, 2.97, "t115")
        self.assertLess(SUBMIT.priority(early), SUBMIT.priority(late))
        # both tones of a corner come before the next corner at the same supply
        a = cap("ss", -40, 2.97, "t125")
        a2 = cap("ss", -40, 2.97, "t115")
        b = cap("ss", 27, 2.97, "t125")
        self.assertLess(max(SUBMIT.priority(a), SUBMIT.priority(a2)), SUBMIT.priority(b))

    def test_request_prefix_selects_the_tone_directory(self):
        self.assertEqual(SUBMIT.LEGS, {"c1": "t125", "t115": "t115"})
        d = SUBMIT.leg_dir("t115-ss--40c-3p3v")
        self.assertEqual(d, SUBMIT.REQ / "t115")
        self.assertEqual(d.name, "t115")


class EnvelopeTests(unittest.TestCase):
    def test_every_envelope_names_its_job(self):
        for env in sorted((DATA / "jobs").glob("*.submit.json")):
            payload = json.loads(env.read_text())
            self.assertTrue(payload["job_id"].startswith("klt-sim-"), env.name)
            self.assertEqual(payload["unit_count"], 1, env.name)


if __name__ == "__main__":
    unittest.main()
