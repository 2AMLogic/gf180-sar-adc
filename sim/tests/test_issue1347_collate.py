#!/usr/bin/env python3
"""Issue #1347: the collator's verdict rule, partial resume, report identity and submit receipts."""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import math
import os
import shutil
import subprocess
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
        body = sub.get("body_sha256") or json.loads((self.data / "bodies.json").read_text())[name]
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
        rep["environment"].update(override.get("env", {}))
        rep["environment"]["remote"].update(override.get("remote", {}))
        (out / "report.json").write_text(json.dumps(rep))
        k = self.mod.TONES[tone]
        log.write_text("".join(
            f"m_code_s{i:03d} = {round(512 + 480 * math.sin(2 * math.pi * k * i / 256))}\n"
            for i in range(256)))

    def new_slot(self, name: str = "w175-t125-tt-27c-2p97v"):
        """Make `name` a submitted, uncollected slot, whatever the dataset holds."""
        receipt = self.data / "jobs" / f"{name}.submit.json"
        receipt.write_text(json.dumps({"job_id": "klt-sim-pending", "launched_at": "2026-01-01T00:00:00Z",
                                       "request_sha256": "0" * 64}))
        width, tone, *_ = name.split("-")
        temp = int(name[len("w175-t125-tt-"):-len("c-2p97v")])
        corner = self.mod.cid(name.split("-")[2], temp)
        self.points = [
            {k: p[k] for k in ("leg", "width", "scale", "tone", "corner_id", "n", "bin")} | {"status": "uncollected"}
            if (p["leg"], p["corner_id"]) == (f"{width}/{tone}", corner) else p
            for p in self.points]
        (self.data / "points.json").write_text(json.dumps(self.points, indent=1) + "\n")
        return name

    def test_resume_without_any_report_keeps_published_points(self):
        before = self.snapshot()
        self.collate()
        self.assertEqual(before, self.snapshot())

    def test_resume_with_only_a_new_report_adds_one_point(self):
        name = self.new_slot()
        self.report(name)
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

    def test_attach_from_another_pdk_path_needs_klt_verification(self):
        name = self.new_slot()
        other = {"netlist_sha256": "1" * 64, "netlist_sha256_scope": "client-at-collection"}
        for basis in ("worker", "receipt"):
            with self.subTest(basis=basis):
                shutil.rmtree(self.work, ignore_errors=True)
                self.new_slot()
                self.report(name, env=other, remote={"netlist_closure_verified_by": basis})
                self.collate()
                (row,) = [p for p in self.read_points() if p.get("job_id") == "klt-sim-pending"]
                self.assertEqual(row["status"], "collected")
                self.assertNotEqual(row["body_sha256"], other["netlist_sha256"])

    def test_unverified_or_staged_body_mismatch_is_refused(self):
        name = self.new_slot()
        for env, remote in (
                ({"netlist_sha256_scope": "client-at-collection"}, {}),
                ({"netlist_sha256_scope": "staged"}, {"netlist_closure_verified_by": "worker"})):
            with self.subTest(env=env, remote=remote):
                shutil.rmtree(self.work, ignore_errors=True)
                self.report(name, env={"netlist_sha256": "1" * 64, **env}, remote=remote)
                before = self.snapshot()
                with self.assertRaises(self.mod.CollateError):
                    self.collate()
                self.assertEqual(before, self.snapshot())


STUB_KLT = """#!/usr/bin/env bash
echo launch >> "$STUB_LOG"
sleep "${STUB_DELAY_S:-0}"
echo '{"status": "submitted", "job_id": "klt-sim-stub"}'
"""


class SubmitRecordTests(unittest.TestCase):
    """submit.sh with a stub klt, in a throwaway tree."""

    NAME = "w150-t125-ss-27c-2p97v"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        data = self.root / "sim" / "adc-enob-fft" / "investigations" / DATA.name
        self.jobs = data / "jobs"
        self.jobs.mkdir(parents=True)
        shutil.copy(DATA / "submit.sh", data / "submit.sh")
        self.script = data / "submit.sh"
        req = self.root / "sim" / ".work" / "issue-1347" / "req" / "w150-t125"
        req.mkdir(parents=True)
        (req / f"{self.NAME}.json").write_text("{}")
        (req / f"{self.NAME}.spice").write_bytes(b"* body\n")
        stub = self.root / "bin" / "klt"
        stub.parent.mkdir()
        stub.write_text(STUB_KLT)
        stub.chmod(0o755)
        self.log = self.root / "launches"
        self.env = {**os.environ, "PATH": f"{stub.parent}{os.pathsep}{os.environ['PATH']}",
                    "STUB_LOG": str(self.log)}
        self.receipt = self.jobs / f"{self.NAME}.submit.json"

    def submit(self):
        return subprocess.run(["bash", str(self.script)], env=self.env, capture_output=True, text=True)

    def assert_recorded_once(self):
        d = json.loads(self.receipt.read_text())
        self.assertEqual(d["job_id"], "klt-sim-stub")
        self.assertEqual(d["body_sha256"], hashlib.sha256(b"* body\n").hexdigest())
        self.assertEqual(self.log.read_text().count("launch"), 1)

    def test_receipt_carries_the_body_digest(self):
        for _ in range(2):
            self.assertEqual(self.submit().returncode, 0)
        self.assert_recorded_once()

    def test_overlapping_runs_launch_once(self):
        env = {**self.env, "STUB_DELAY_S": "2"}
        runs = [subprocess.Popen(["bash", str(self.script)], env=env,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                for _ in range(2)]
        self.assertEqual([r.wait(timeout=60) for r in runs], [0, 0])
        self.assert_recorded_once()

    def test_failed_record_is_reported_and_finished_without_a_second_launch(self):
        self.receipt.mkdir()  # the rename onto it fails
        first = self.submit()
        self.assertNotEqual(first.returncode, 0)
        self.assertNotIn(" OK ", first.stdout)
        self.assertIn("failed: 1", first.stdout)
        self.receipt.rmdir()
        # A rebuilt body must not replace the digest of the one launched.
        (self.root / "sim/.work/issue-1347/req/w150-t125" / f"{self.NAME}.spice").write_text("* other\n")
        self.assertEqual(self.submit().returncode, 0)
        self.assert_recorded_once()


if __name__ == "__main__":
    unittest.main()
