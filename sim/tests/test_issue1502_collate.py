#!/usr/bin/env python3
"""Issue #1502: capture witnesses, attempt binding and baseline completeness."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from _loadmod import load_module

SIM = Path(__file__).resolve().parents[1]
collate = load_module(
    "issue1502_collate",
    SIM / "adc-enob-fft" / "investigations" / "20261231-issue-1502-data" / "collate.py",
)
CHECKS = json.loads((SIM / "adc-enob-fft" / "testbench" / "tb.json").read_text())["checks"]


def capture(cmax=990, cmin=33, hi=3.304, lo=3.300):
    lines = [f"s{i:03d} = {500 + i}" for i in range(64)]
    lines += [f"{n} = 1.0" for n in collate.ANALOG if n.startswith("d")]
    lines += [f"cmax = {cmax} at= 1e-6", f"cmin = {cmin} at= 2e-6",
              f"vrefhi = {hi} at= 3e-6", f"vreflo = {lo} at= 4e-6"]
    return "\n".join(lines) + "\n"


def units(droops):
    return {
        f"{proc}-{v}": {
            "deck": "d", "pdk": "p", "mode": "m", "corner": f"{proc}_125c_{v}v",
            "capture_witness": {"code_max": 990, "code_min": 33, "vref_droop_mv": mv},
        }
        for (proc, v), mv in droops.items()
    }


GOOD = {("tt", "3.63"): 4.0, ("ff", "3.63"): 4.4,
        ("ff", "2.97"): 3.4, ("ss", "2.97"): 3.7}


class WitnessTests(unittest.TestCase):
    def test_full_window_measures_override_the_sampled_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.log"
            path.write_text(capture(cmax=1024, cmin=-1, hi=3.36, lo=3.30))
            codes, _, window, _ = collate.read(path)
        self.assertEqual((min(codes), max(codes)), (500, 563))
        self.assertEqual(collate.out_of_bounds(window, CHECKS),
                         ["code_max", "code_min", "vref_droop_mv"])

    def test_droop_ceiling_fails_the_unit(self):
        u = units({**GOOD, ("tt", "3.63"): 60.0})
        collate.apply_witnesses(u, CHECKS)
        self.assertFalse(u["tt-3.63"]["capture_witness"]["pass"])
        self.assertTrue(u["ss-2.97"]["capture_witness"]["pass"])

    def test_one_flat_supply_slice_fails_the_group(self):
        u = units({**GOOD, ("ss", "2.97"): 3.4})
        collate.apply_witnesses(u, CHECKS)
        self.assertEqual([x["capture_witness"]["pass"] for x in u.values()], [False] * 4)

    def test_moving_corners_pass(self):
        u = units(GOOD)
        collate.apply_witnesses(u, CHECKS)
        self.assertTrue(all(x["capture_witness"]["pass"] for x in u.values()))


class AttemptTests(unittest.TestCase):
    def attempt(self, root, name, status):
        out = root / name / "deep" / "u1" / "stdout.bin"
        out.parent.mkdir(parents=True)
        out.write_text(name)
        (root / f"{name}.report.json").write_text(json.dumps({
            "environment": {"remote": {"job_id": f"job-{name}"},
                            "engine_build": {"binary_sha256": "x"}},
            "units": [{"id": "u1", "status": status, "engine_version": "47",
                       "deck_sha256": "x", "input_sha256": {}, "include_sha256": {}}],
        }))

    def test_stdout_and_job_come_from_the_passing_attempt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.attempt(root, "a-first", "pass")
            self.attempt(root, "z-retry", "error")
            out, run = collate.passing_attempts(root)["u1"]
            self.assertEqual(out.read_text(), "a-first")
            self.assertEqual(run["job_id"], "job-a-first")

    def test_two_passing_attempts_are_ambiguous(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.attempt(root, "a", "pass")
            self.attempt(root, "b", "pass")
            with self.assertRaisesRegex(ValueError, "more than one"):
                collate.passing_attempts(root)


class BaselineTests(unittest.TestCase):
    def test_a_missing_corner_is_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for corner in collate.CORNERS:
                (root / f"{corner}.log").write_text("")
            with self.assertRaisesRegex(ValueError, "tt_125c_2.97v.log"):
                collate.baseline_logs({"december": root})


if __name__ == "__main__":
    unittest.main()
