#!/usr/bin/env python3
"""Issue #1347: the collator's verdict rule, partial resume and report identity."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import math
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "sim" / "adc-enob-fft" / "investigations" / "20261221-issue-1347-data"


def load():
    spec = importlib.util.spec_from_file_location("issue1347_collate", DATA / "collate.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class VerdictTests(unittest.TestCase):
    def test_margin_inside_spread_is_unresolved_even_when_both_tones_pass(self):
        mod = load()
        self.assertEqual(mod.verdict(9.052, 9.320, 9.0, True), "unresolved by capture")
        self.assertEqual(mod.verdict(63.31, 66.94, 62.0, False), "unresolved by capture")

    def test_clear_pass_fail_and_straddle(self):
        mod = load()
        self.assertEqual(mod.verdict(64.87, 65.57, 62.0, False), "pass")
        self.assertEqual(mod.verdict(58.0, 61.0, 62.0, False), "fail")
        self.assertEqual(mod.verdict(61.92, 65.28, 62.0, False), "unresolved by capture")

    def test_thresholds(self):
        mod = load()
        self.assertEqual(mod.verdict(62.0, 62.0, 62.0, False), "unresolved by capture")
        self.assertEqual(mod.verdict(9.0, 9.0, 9.0, True), "fail")


class ResumeAndIdentityTests(unittest.TestCase):
    def setUp(self):
        self.mod = load()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name) / "data"
        self.work = Path(tmp.name) / "work"
        shutil.copytree(DATA, self.data, ignore=shutil.ignore_patterns("requests", "__pycache__"))
        for name, value in (("DATA", self.data), ("WORK", self.work)):
            patcher = mock.patch.object(self.mod, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.points = self.read_points()

    def read_points(self):
        return json.loads((self.data / "points.json").read_text())

    def snapshot(self):
        return {n: (self.data / n).read_bytes()
                for n in ("points.json", "points.md", "screen.json", "screen.md")}

    def collate(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.mod.main()

    def report(self, name: str, **override):
        """A synthetic report and log for a slot that has a receipt."""
        sub = json.loads((self.data / "jobs" / f"{name}.submit.json").read_text())
        body = json.loads((self.data / "bodies.json").read_text())[name]
        v = {"job_id": sub["job_id"], "pdk": f"open_pdks {self.mod.PDK_PIN}", **override}
        _, tone, proc, *_ = name.split("-")
        temp = int(name[len("w175-t125-ss-"):-len("c-2p97v")])
        rep = {
            "environment": {
                "models_lib_sha256": self.mod.MODEL_LIB_SHA, "netlist_sha256": body,
                "remote": {
                    "job_id": v["job_id"], "runner_models_lib_sha256": self.mod.MODEL_LIB_SHA,
                    "worker_environment": {"pdk": {"stamp_text": v["pdk"]},
                                           "pdk_stamp_comparison": {"status": "match"}}}},
            "corners": [{"corner_id": f"{proc}/novdd/{temp}C", "status": "pass", "measurements": [], "runtime_s": 1.0}],
        }
        out = self.work / "out" / name
        log = out / f"{proc}_novdd_{'n' if temp < 0 else ''}{abs(temp)}C" / "ngspice.log"
        log.parent.mkdir(parents=True)
        (out / "report.json").write_text(json.dumps(rep))
        k = self.mod.TONES[tone]
        log.write_text("".join(
            f"m_code_s{i:03d} = {round(512 + 480 * math.sin(2 * math.pi * k * i / 256))}\n"
            for i in range(256)))

    def new_slot(self):
        receipts = {p.name.removesuffix(".submit.json") for p in (self.data / "jobs").iterdir()}
        published = {(p["leg"].replace("/", "-"), p["job_id"]) for p in self.points
                     if p["status"] == "collected"}
        ids = {job for _, job in published}
        return next(n for n in sorted(receipts) if json.loads(
            (self.data / "jobs" / f"{n}.submit.json").read_text())["job_id"] not in ids)

    def test_resume_without_any_report_keeps_published_points(self):
        before = self.snapshot()
        self.collate()
        self.assertEqual(before, self.snapshot())

    def test_resume_with_only_a_new_report_adds_one_point(self):
        self.report(self.new_slot())
        self.collate()
        after = self.read_points()
        old = [p for p in self.points if p["status"] == "collected"]
        for p in old:
            self.assertIn(p, after)
        self.assertEqual(sum(p["status"] == "collected" for p in after), len(old) + 1)

    def test_replaced_receipt_of_a_published_point_refuses_before_writing(self):
        receipt = self.data / "jobs" / "w150-t125-ss--40c-2p97v.submit.json"
        sub = json.loads(receipt.read_text())
        receipt.write_text(json.dumps({**sub, "job_id": "klt-sim-replacement"}))
        before = self.snapshot()
        with self.assertRaises(self.mod.CollateError):
            self.collate()
        self.assertEqual(before, self.snapshot())

    def test_report_of_another_job_or_pdk_is_refused(self):
        name = self.new_slot()
        for override in ({"job_id": "klt-sim-other"}, {"pdk": "open_pdks 0000"}):
            with self.subTest(override=override):
                shutil.rmtree(self.work, ignore_errors=True)
                self.report(name, **override)
                before = self.snapshot()
                with self.assertRaises(self.mod.CollateError):
                    self.collate()
                self.assertEqual(before, self.snapshot())


if __name__ == "__main__":
    unittest.main()
