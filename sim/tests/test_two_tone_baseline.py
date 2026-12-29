"""Guards for the 27-corner two-tone 1x extracted baseline (issue #1348).

* the capture index covers exactly the 27-corner grid at two tones, with the
  four #943 governing corners marked reused and 46 left to run;
* the #943 resolution rule: the per-corner figure is the min over the tone
  set, and a pass is claimed only when its margin to the row clears the
  measured tone spread -- two passing tones whose margin the spread covers are
  `unresolved by capture`, as is a straddling pair; the narrower straddle
  reading is reported beside it;
* a report is accepted only as the receipt's job, on the pinned PDK, models
  and captured design kit, on inputs klt bound to the submit receipt or the
  worker -- including a collection made on a host with another PDK path;
* a partial resume keeps every published point and refuses to write when one
  would be lost or no longer matches its receipt -- a missing receipt included;
* a reused capture keeps its storage reference and recorded re-analysis on a
  host that has not restored its raw log;
* a refused collation or request regeneration replaces nothing: not a stored
  raw log, not an output, not a published request;
* submission completes the low-supply set and whole corners first, runs klt
  in the grid's staging form, and records the submitted digests on the receipt;
* the committed table agrees with the rule recomputed from the committed
  points.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import math
import os
import re
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from _loadmod import load_module

REPO = Path(__file__).resolve().parents[2]
DATA = REPO / "sim/adc-enob-fft/investigations/20261221-issue-1348-data"

COLLATE = load_module("issue1348_collate", DATA / "collate.py")
SUBMIT = load_module("issue1348_submit", DATA / "submit_collect.py")
BUILD = load_module("issue1348_build", DATA / "build_requests.py")

GOVERNING = {"ss_-40c_2.97v", "ss_27c_2.97v", "ss_125c_2.97v", "ff_125c_2.97v"}
PIN = json.loads((REPO / "sim/toolchain.json").read_text())["open_pdks"]


def receipt_of(name: str) -> dict:
    return json.loads((DATA / "jobs" / f"{name}.submit.json").read_text())


def points() -> list:
    return json.loads((DATA / "points.json").read_text())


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
        self.assertEqual(COLLATE.GOVERNING_943, tuple(sorted(GOVERNING, key=COLLATE.sort_key)))

    def test_decks_are_the_943_record_hashes(self):
        self.assertEqual(COLLATE.CAPS["deck_sha256"], {
            "t125": "541582aca616e78eed76cc20ae65bbf2ba9168c2ba97d7451c7f652c02ceda97",
            "t115": "7e209f47060d3893af748cf0f8c9e06f94c3af5909e0a2bdc708d901263fb646",
        })

    def test_capture_index_pins_the_request_files(self):
        for c in COLLATE.CAPTURES:
            self.assertEqual(len(c["body_sha256_nopdk"]), 64, c["name"])
            if c["governing"]:
                continue
            digest = hashlib.sha256((DATA / "requests" / f"{c['name']}.json").read_bytes()).hexdigest()
            self.assertEqual(c["request_sha256_file"], digest, c["name"])


class ResolutionRuleTests(unittest.TestCase):
    def test_margin_inside_spread_is_unresolved_even_when_both_tones_pass(self):
        # tt_-40c_2.97v as measured: 62.07 / 64.99 dB, margin 0.07 dB, spread 2.92 dB
        self.assertEqual(COLLATE.verdict(62.07, 64.99, 62.0, above=False),
                         "unresolved by capture")
        self.assertEqual(COLLATE.verdict(9.045, 9.269, 9.0, above=True),
                         "unresolved by capture")
        # bin 115 below bin 125 reads the same: the rule is on the spread, not its sign
        self.assertEqual(COLLATE.verdict(63.10, 62.48, 62.0, above=False),
                         "unresolved by capture")

    def test_clear_pass_fail_and_straddle(self):
        self.assertEqual(COLLATE.verdict(64.0, 65.0, 62.0, above=False), "pass")
        self.assertEqual(COLLATE.verdict(58.0, 60.0, 62.0, above=False), "fail")
        self.assertEqual(COLLATE.verdict(58.59, 63.24, 62.0, above=False),
                         "unresolved by capture")
        self.assertEqual(COLLATE.verdict(9.5, 9.6, 9.0, above=True), "pass")
        self.assertEqual(COLLATE.verdict(8.7, 8.9, 9.0, above=True), "fail")
        self.assertEqual(COLLATE.verdict(8.844, 9.070, 9.0, above=True),
                         "unresolved by capture")

    def test_row_edges_follow_the_ratified_comparators(self):
        """SFDR >= 62 passes at exactly 62; ENOB > 9.0 fails at exactly 9.0.

        Two tones reading exactly the SFDR row leave no margin to clear even a
        zero spread, so the resolved verdict is unresolved by capture."""
        self.assertEqual(COLLATE.per_tone(62.0, 62.0, 62.0, above=False), ("pass", "pass"))
        self.assertEqual(COLLATE.verdict(62.0, 62.0, 62.0, above=False), "unresolved by capture")
        self.assertEqual(COLLATE.verdict(9.0, 9.0, 9.0, above=True), "fail")
        self.assertEqual(COLLATE.verdict(9.0, 9.1, 9.0, above=True),
                         "unresolved by capture")

    def test_the_straddle_reading_is_reported_beside_the_rule(self):
        self.assertEqual(COLLATE.straddle(62.07, 64.99, 62.0, above=False), "pass")
        self.assertEqual(COLLATE.verdict(62.07, 64.99, 62.0, above=False),
                         "unresolved by capture")
        cases = ((58.59, 63.24, 62.0, False), (58.0, 60.0, 62.0, False), (64.0, 65.0, 62.0, False),
                 (9.0, 9.1, 9.0, True), (9.5, 9.6, 9.0, True), (62.07, 64.99, 62.0, False))
        for a, b, row, above in cases:
            rule = COLLATE.verdict(a, b, row, above)
            if COLLATE.straddle(a, b, row, above) != "pass":
                self.assertEqual(rule, COLLATE.straddle(a, b, row, above), (a, b))
                continue
            lo, hi = min(a, b), max(a, b)
            self.assertEqual(rule == "pass", (lo - row) > (hi - lo), (a, b))
            self.assertIn(rule, ("pass", "unresolved by capture"), (a, b))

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


class StagingFormTests(unittest.TestCase):
    """Every job of the grid was staged with the design kit include captured
    into the job (PDK_ROOT unset at submit); the tooling keeps that form."""

    def test_klt_runs_without_pdk_root_whatever_the_caller_exported(self):
        with mock.patch.dict(os.environ, {"PDK_ROOT": "/elsewhere/gf180mcuD"}):
            env = SUBMIT.klt_env()
        self.assertNotIn("PDK_ROOT", env)
        self.assertIn("PATH", env)

    def test_body_digests_replace_the_pdk_include_by_the_captured_name(self):
        body = ('* deck\n.include "/some/where/gf180mcuD/libs.tech/ngspice/design.ngspice"\n'
                '.tran 1n 258u\n')
        with tempfile.TemporaryDirectory() as tmp:
            req = Path(tmp) / "c1-x.spice"
            req.with_suffix(".json").write_text("{}")
            req.write_text(body)
            body_sha, staged_sha = SUBMIT.body_digests(req.with_suffix(".json"))
        self.assertEqual(body_sha, hashlib.sha256(body.encode()).hexdigest())
        self.assertEqual(staged_sha, hashlib.sha256(
            body.replace('.include "/some/where/gf180mcuD/libs.tech/ngspice/design.ngspice"',
                         '.include "design.ngspice"').encode()).hexdigest())
        with tempfile.TemporaryDirectory() as tmp:
            req = Path(tmp) / "c1-x.spice"
            req.with_suffix(".json").write_text("{}")
            req.write_text("* no include here\n")
            with self.assertRaises(SystemExit):
                SUBMIT.body_digests(req.with_suffix(".json"))

    def test_request_prefix_selects_the_tone_directory(self):
        self.assertEqual(SUBMIT.LEGS, {"c1": "t125", "t115": "t115"})
        d = SUBMIT.leg_dir("t115-ss--40c-3p3v")
        self.assertEqual(d, SUBMIT.REQ / "t115")
        self.assertEqual(d.name, "t115")


class EnvelopeTests(unittest.TestCase):
    def test_every_envelope_names_its_job(self):
        envs = sorted((DATA / "jobs").glob("*.submit.json"))
        self.assertGreaterEqual(len(envs), 27)
        self.assertLessEqual(len(envs), 46)
        for env in envs:
            payload = json.loads(env.read_text())
            self.assertTrue(payload["job_id"].startswith("klt-sim-"), env.name)
            self.assertEqual(payload["unit_count"], 1, env.name)
            self.assertTrue(payload["launched_at"], env.name)

    def test_envelopes_written_by_the_tooling_carry_the_submitted_digests_together(self):
        """A receipt naming the body digests has both, and its staged digest is
        the one the runner reported for that capture."""
        by_job = {r["job_id"]: r for r in points() if r.get("source") == "new"}
        carried = 0
        for env in sorted((DATA / "jobs").glob("*.submit.json")):
            payload = json.loads(env.read_text())
            if "body_sha256" not in payload:
                continue
            carried += 1
            self.assertEqual(len(payload["body_sha256"]), 64, env.name)
            self.assertEqual(len(payload["staged_netlist_sha256"]), 64, env.name)
            row = by_job.get(payload["job_id"])
            if row is not None:
                self.assertEqual(row["staged_netlist_sha256"], payload["staged_netlist_sha256"], env.name)
        self.assertGreater(carried, 0)

    def test_the_first_steps_envelopes_are_left_as_the_fleet_wrote_them(self):
        old = receipt_of("t115-tt--40c-2p97v")
        self.assertEqual(old["job_id"], "klt-sim-15850ab33617")
        self.assertIn("timing probe", old["note"])
        archived = sorted((DATA / "jobs").glob("*.submit.interrupted-*.json"))
        self.assertEqual(len(archived), 1)
        self.assertEqual(json.loads(archived[0].read_text())["job_id"], "klt-sim-5613c652efe7")


class ReceiptRecoveryTests(unittest.TestCase):
    """A launch whose envelope could not be written is finished later from the
    pending record, with the digests of the body that was launched."""

    NAME = "t115-tt-27c-3p63v"
    BODY = '.include "/first/libs.tech/ngspice/design.ngspice"\n.end\n'

    @contextlib.contextmanager
    def slot(self, *, stdout='{"job_id": "klt-sim-launched"}', stderr="", code=0):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for sub in ("jobs", "pending", "out", "req/t115"):
                (root / sub).mkdir(parents=True)
            (root / "req/t115" / f"{self.NAME}.json").write_text("{}")
            (root / "req/t115" / f"{self.NAME}.spice").write_text(self.BODY)
            launch = mock.Mock(return_value=mock.Mock(stdout=stdout, stderr=stderr, returncode=code))
            with mock.patch.multiple(SUBMIT, JOBS=root / "jobs", PEND=root / "pending",
                                     OUT=root / "out", REQ=root / "req",
                                     PUBLISHED=root / "points.json"), \
                    mock.patch.object(SUBMIT.subprocess, "run", launch):
                yield root, launch

    def submit_one(self):
        return SUBMIT._submit_one({"name": self.NAME})

    def test_a_failed_record_write_after_launch_never_launches_again(self):
        real = Path.write_text

        def disk_full(path, data, *a, **k):
            if path.name.startswith(f"{self.NAME}.json") and "klt-sim-launched" in data:
                real(path, data[:5])
                raise OSError("disk full")
            return real(path, data, *a, **k)

        with self.slot() as (root, launch):
            with mock.patch.object(Path, "write_text", disk_full):
                self.assertIn("could not be recorded", self.submit_one()[2])
            self.assertIn("IN DOUBT", self.submit_one()[2])
            self.assertEqual(launch.call_count, 1)

    def test_a_failed_record_write_before_launch_launches_nothing(self):
        with self.slot() as (root, launch):
            with mock.patch.object(SUBMIT, "_write_pending", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    self.submit_one()
            self.assertEqual(launch.call_count, 0)

    def test_a_truncated_pending_record_stops_the_slot(self):
        with self.slot() as (root, launch):
            (root / "pending" / f"{self.NAME}.json").write_text('{"job')
            self.assertIn("IN DOUBT", self.submit_one()[2])
            self.assertEqual(launch.call_count, 0)

    def test_only_a_capacity_refusal_is_retried(self):
        refusal = '{"error": {"code": "batch_no_capacity"}}'
        for stderr, launches in ((refusal, 2), ("connection reset", 1)):
            with self.subTest(stderr=stderr), self.slot(stdout="", stderr=stderr, code=1) as (_, launch):
                self.submit_one()
                self.submit_one()
                self.assertEqual(launch.call_count, launches)

    def test_the_recorded_digest_is_of_the_bytes_submitted(self):
        """req/ is regenerated while klt is starting: klt reads the snapshot."""
        with self.slot() as (root, launch):
            read = []

            def client(cmd, **_):
                (root / "req/t115" / f"{self.NAME}.spice").write_text(self.BODY.replace("first", "second"))
                read.append(Path(cmd[2]).with_suffix(".spice").read_bytes())
                return mock.DEFAULT

            launch.side_effect = client
            self.submit_one()
            record = json.loads((root / "jobs" / f"{self.NAME}.submit.json").read_text())
        self.assertEqual(record["body_sha256"], hashlib.sha256(read[0]).hexdigest())

    def test_an_old_format_pending_record_keeps_the_body_digest_unknown(self):
        with self.slot() as (root, launch):
            (root / "pending" / f"{self.NAME}.json").write_text('{"job_id": "klt-sim-old"}')
            self.submit_one()
            record = json.loads((root / "jobs" / f"{self.NAME}.submit.json").read_text())
            self.assertEqual(launch.call_count, 0)
        self.assertIsNone(record["body_sha256"])
        cap = next(c for c in COLLATE.CAPTURES if c["name"] == self.NAME)
        self.assertIsNone(COLLATE.check_receipt(self.NAME, cap, record))

    def test_a_published_capture_without_its_receipt_is_never_launched(self):
        row = next(r for r in points() if r.get("source") == "new"
                   and (r["leg"], r["corner_id"]) == ("t115", "tt_27c_3.63v"))
        cap = next(c for c in COLLATE.CAPTURES if c["name"] == self.NAME)
        with self.slot() as (root, launch):
            (root / "points.json").write_text(json.dumps([row]))
            with mock.patch.object(SUBMIT, "new_captures", return_value=[cap]), \
                    mock.patch.object(SUBMIT, "STALE", root / "stale"), \
                    mock.patch.object(SUBMIT, "fleet_headroom_vcpu", return_value=64):
                for run, code in ((SUBMIT.submit, 1), (SUBMIT.cycle, 0)):
                    text = io.StringIO()
                    with contextlib.redirect_stdout(text):
                        self.assertEqual(run(), code)
                    self.assertIn(row["job_id"], text.getvalue())
                self.assertIn(row["job_id"], self.submit_one()[2])
                self.assertEqual(launch.call_count, 0)
                # The published job's own pending record restores the envelope.
                (root / "pending" / f"{self.NAME}.json").write_text(
                    json.dumps({"job_id": row["job_id"]}))
                self.assertEqual(self.submit_one()[1], row["job_id"])
                self.assertEqual(launch.call_count, 0)

    def test_recovery_records_the_launched_body_without_a_second_launch(self):
        name = "t115-tt-27c-3p63v"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for sub in ("jobs", "pending", "out", "req/t115"):
                (root / sub).mkdir(parents=True)
            body_path = root / "req/t115" / f"{name}.spice"
            body_path.with_suffix(".json").write_text("{}")
            body = '.include "/first/libs.tech/ngspice/design.ngspice"\n.end\n'
            body_path.write_text(body)
            launch = mock.Mock(return_value=mock.Mock(
                stdout=json.dumps({"job_id": "klt-sim-launched"}), stderr="", returncode=0))
            with mock.patch.multiple(SUBMIT, JOBS=root / "jobs", PEND=root / "pending",
                                     OUT=root / "out", REQ=root / "req",
                                     PUBLISHED=root / "points.json"), \
                    mock.patch.object(SUBMIT.subprocess, "run", launch):
                with mock.patch.object(SUBMIT, "_write_envelope", side_effect=OSError("disk full")):
                    self.assertIn("not written", SUBMIT._submit_one({"name": name})[2])
                body_path.write_text(body.replace("/first/", "/second/"))
                self.assertEqual(SUBMIT._submit_one({"name": name})[1], "klt-sim-launched")
            record = json.loads((root / "jobs" / f"{name}.submit.json").read_text())
        self.assertEqual(launch.call_count, 1)
        self.assertEqual(record["body_sha256"], hashlib.sha256(body.encode()).hexdigest())
        self.assertEqual(record["staged_netlist_sha256"], hashlib.sha256(
            b'.include "design.ngspice"\n.end\n').hexdigest())


class CollectTests(unittest.TestCase):
    """`collect` on one slot, with the fleet calls stubbed."""

    CAP = {"name": "t115-tt--40c-2p97v", "proc": "tt", "temp_c": -40}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.jobs, self.out = root / "jobs", root / "out"
        self.jobs.mkdir()
        self.envelope = self.jobs / f"{self.CAP['name']}.submit.json"
        self.envelope.write_text('{"job_id": "klt-sim-first"}')
        self.published = root / "points.json"
        for patcher in (
                mock.patch.multiple(SUBMIT, JOBS=self.jobs, PEND=root / "pending",
                                    OUT=self.out, STALE=root / "stale",
                                    PUBLISHED=self.published),
                mock.patch.object(SUBMIT, "new_captures", return_value=[self.CAP])):
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_collect(self):
        text = io.StringIO()
        with contextlib.redirect_stdout(text):
            code = SUBMIT.collect()
        return code, text.getvalue()

    LOG = "".join(f"m_code_s{i:03d} = {i % 7}\n" for i in range(256))

    def attach_tree(self, *, log: bool | str):
        corner = self.out / self.CAP["name"] / "tt_novdd_n40C"
        corner.mkdir(parents=True, exist_ok=True)
        (corner.parent / "report.json").write_text(
            json.dumps({"environment": {"remote": {"job_id": "klt-sim-first"}}}))
        if log:
            (corner / "ngspice.log").write_text(self.LOG if log is True else log)

    def test_overlapping_runs_replace_an_interrupted_job_once(self):
        """A second run archives and re-launches while the first is polling."""
        replacement = '{"job_id": "klt-sim-second"}'
        polls = []

        def status(name, job_id):
            polls.append(job_id)
            if len(polls) == 1:
                self.run_collect()
                self.envelope.write_text(replacement)
            return {"state": "interrupted"}

        with mock.patch.object(SUBMIT, "job_status", status):
            self.run_collect()
        self.assertEqual(self.envelope.read_text(), replacement)
        archive = self.jobs / f"{self.CAP['name']}.submit.interrupted-klt-sim-first.json"
        self.assertEqual(json.loads(archive.read_text())["job_id"], "klt-sim-first")

    def test_a_cached_report_without_its_log_is_attached_again(self):
        self.attach_tree(log=False)
        for restored, code in ((False, 1), (True, 0)):
            def attach(cmd, **_):
                if restored:
                    self.attach_tree(log=True)
                return mock.Mock(stdout="", stderr="", returncode=0)

            with self.subTest(restored=restored), \
                    mock.patch.object(SUBMIT, "job_status", return_value={"state": "succeeded"}), \
                    mock.patch.object(SUBMIT.subprocess, "run", side_effect=attach) as run:
                got, text = self.run_collect()
                self.assertEqual(run.call_count, 1)
                self.assertEqual(got, code)
                self.assertIn(f"collected {int(restored)}/1", text)

    def test_an_invalid_cached_log_stays_pending_until_re_attached(self):
        truncated = self.LOG.rsplit("m_code_s255", 1)[0]
        altered = self.LOG.replace("m_code_s000 = 0", "m_code_s000 = 1")
        published = [{"source": "new", "leg": "t115", "corner_id": "tt_-40c_2.97v",
                      "job_id": "klt-sim-first",
                      "log_sha256": hashlib.sha256(self.LOG.encode()).hexdigest()}]
        cap = dict(self.CAP, leg="t115", corner_id="tt_-40c_2.97v")
        for rows, bad in (([], truncated), (published, altered)):
            self.published.write_text(json.dumps(rows))
            self.attach_tree(log=bad)
            with self.subTest(published=bool(rows)), \
                    mock.patch.object(SUBMIT, "new_captures", return_value=[cap]), \
                    mock.patch.object(SUBMIT, "job_status", return_value={"state": "succeeded"}), \
                    mock.patch.object(SUBMIT.subprocess, "run", return_value=mock.Mock(
                        stdout="", stderr="", returncode=0)) as run:
                for attempt in (1, 2):
                    code, text = self.run_collect()
                    self.assertEqual((code, run.call_count), (1, attempt))
                    self.assertIn("collected 0/1; pending 1", text)
                self.attach_tree(log=True)
                self.assertEqual(self.run_collect()[0], 0)
                self.assertEqual(run.call_count, 2)

    def test_an_unusable_receipt_is_an_error(self):
        for receipt in ('{"job', "{}", "[]"):
            with self.subTest(receipt=receipt), mock.patch.object(SUBMIT, "job_status") as poll:
                self.envelope.write_text(receipt)
                code, text = self.run_collect()
                self.assertEqual(code, 1)
                self.assertIn("unusable receipt", text)
                poll.assert_not_called()


class ReportIdentityTests(unittest.TestCase):
    NAME = "c1-tt--40c-2p97v"

    def report(self, receipt=None, **over):
        rec = receipt or {"job_id": "klt-sim-abc", "staged_netlist_sha256": "s" * 64}
        rep = {
            "environment": {
                "models_lib_sha256": COLLATE.MODEL_LIB_SHA,
                "netlist_sha256": "b" * 64,
                "netlist_sha256_scope": "client-at-collection",
                "remote": {
                    "job_id": rec["job_id"],
                    "runner_models_lib_sha256": COLLATE.MODEL_LIB_SHA,
                    "runner_netlist_closure": [{"sha256": "s" * 64},
                                               {"sha256": COLLATE.DESIGN_INCLUDE_SHA}],
                    "netlist_closure_verified_by": "worker",
                    "worker_environment": {
                        "pdk": {"stamp_text": f"open_pdks {PIN}", "stamp_scope": "executed"},
                        "pdk_stamp_comparison": {"status": "match"}},
                },
            },
        }
        env = over.pop("env", {})
        rem = over.pop("remote", {})
        we = over.pop("worker_environment", {})
        rep["environment"].update(env)
        rep["environment"]["remote"].update(rem)
        rep["environment"]["remote"]["worker_environment"].update(we)
        rep.update(over)
        return rep

    def check(self, rep, receipt=None):
        return COLLATE.check_report(self.NAME, rep, receipt or {"job_id": "klt-sim-abc",
                                                                "staged_netlist_sha256": "s" * 64},
                                    "b" * 64)

    def test_a_verified_collection_is_accepted_and_its_identity_returned(self):
        ident = self.check(self.report())
        self.assertEqual(ident["pdk_stamp"], f"open_pdks {PIN}")
        self.assertEqual(ident["netlist_sha256_runner"], "s" * 64)
        self.assertEqual(ident["design_include_sha256_runner"], COLLATE.DESIGN_INCLUDE_SHA)
        self.assertEqual(ident["netlist_closure_verified_by"], "worker")

    def test_cross_host_attach_with_another_pdk_path_is_accepted(self):
        """The collecting host's body digest differs; klt bound the staged
        inputs to the worker, so the report is the submitted body's."""
        rep = self.report()
        rep["environment"]["netlist_sha256"] = "0" * 64
        self.assertEqual(self.check(rep)["netlist_closure_verified_by"], "worker")
        rep["environment"]["remote"]["netlist_closure_verified_by"] = "receipt"
        self.assertEqual(self.check(rep)["netlist_closure_verified_by"], "receipt")

    def test_a_report_of_another_job_is_refused(self):
        rep = self.report(remote={"job_id": "klt-sim-other"})
        with self.assertRaises(COLLATE.CollateError):
            self.check(rep)

    def test_pdk_drift_is_refused_even_with_agreeing_stamps(self):
        rep = self.report(worker_environment={"pdk": {"stamp_text": f"open_pdks {'f' * 40}",
                                                      "stamp_scope": "executed"}})
        with self.assertRaises(COLLATE.CollateError):
            self.check(rep)

    def test_another_design_kit_or_a_drifted_model_library_is_refused(self):
        rep = self.report(remote={"runner_netlist_closure": [{"sha256": "s" * 64}, {"sha256": "d" * 64}]})
        with self.assertRaises(COLLATE.CollateError):
            self.check(rep)
        rep = self.report(remote={"runner_models_lib_sha256": "0" * 64})
        with self.assertRaises(COLLATE.CollateError):
            self.check(rep)

    def test_unverified_staged_inputs_are_refused(self):
        rep = self.report(remote={"netlist_closure_verified_by": None})
        with self.assertRaises(COLLATE.CollateError):
            self.check(rep)
        # a local digest that is not the submitted one, on a report klt did not mark
        # client-at-collection, is a staged run of another body
        rep = self.report(env={"netlist_sha256": "0" * 64, "netlist_sha256_scope": "staged"})
        with self.assertRaises(COLLATE.CollateError):
            self.check(rep)

    def test_a_staged_deck_that_is_not_the_receipt_s_is_refused(self):
        rep = self.report(remote={"runner_netlist_closure": [{"sha256": "e" * 64},
                                                             {"sha256": COLLATE.DESIGN_INCLUDE_SHA}]})
        with self.assertRaises(COLLATE.CollateError):
            self.check(rep)
        # receipts from before the field was recorded carry no staged digest: klt's
        # own check is the evidence, and the report is still accepted
        receipt = {"job_id": "klt-sim-abc"}
        self.check(rep, receipt)


class PartialResumeTests(unittest.TestCase):
    """`collate.py` on a host that holds some, other or no reports."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name) / "data"
        self.work = Path(tmp.name) / "work"
        shutil.copytree(DATA, self.data, ignore=shutil.ignore_patterns("requests", "__pycache__", "logs"))
        shutil.copyfile(COLLATE.MANIFEST, self.data / "manifest.json")
        for name, value in (("DATA", self.data), ("WORK", self.work), ("OUT", self.work / "out"),
                            ("STORE935", self.work / "store935"),
                            ("MANIFEST", self.data / "manifest.json")):
            patcher = mock.patch.object(COLLATE, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def read_points(self):
        return json.loads((self.data / "points.json").read_text())

    def snapshot(self):
        return {n: (self.data / n).read_bytes()
                for n in ("points.json", "points.md", "baseline.md", "summary.txt")}

    def collate(self):
        with contextlib.redirect_stdout(io.StringIO()):
            return COLLATE.main([])

    def key(self, r):
        return (r["leg"], r["corner_id"], r["job_id"], r["log_sha256"], r["sfdr_db"], r["enob_composed"])

    def published_new(self):
        return [r for r in self.read_points() if r.get("source") == "new"]

    def reused(self):
        return [r for r in self.read_points() if r.get("source") == "reused:issue-943"]

    def test_a_concurrent_collation_cannot_drop_a_newer_point(self):
        """One collator pauses before its first write; the last report arrives
        and a second one runs."""
        name = "t115-tt--40c-2p97v"
        cap = next(c for c in COLLATE.CAPTURES if c["name"] == name)
        key = (cap["leg"], cap["corner_id"])
        (self.data / "points.json").write_text(json.dumps(
            [r for r in self.read_points()
             if not (r["source"] == "new" and (r["leg"], r["corner_id"]) == key)]))
        self.unpin(cap)
        real, paused, resume = COLLATE.write_atomic, threading.Event(), threading.Event()
        codes = []

        def write(path, data):
            if threading.current_thread().name == "first" and not paused.is_set():
                paused.set()
                resume.wait(30)
            real(path, data)

        def run():
            codes.append(COLLATE.main([]))

        with mock.patch.object(COLLATE, "write_atomic", write), \
                contextlib.redirect_stdout(io.StringIO()):
            first = threading.Thread(target=run, name="first")
            first.start()
            self.assertTrue(paused.wait(30))
            self.synthetic(name)
            second = threading.Thread(target=run, name="second")
            second.start()
            second.join(1)
            resume.set()
            first.join(30)
            second.join(30)
        self.assertEqual(codes, [0, 0])
        rows = self.read_points()
        self.assertEqual(len(rows), 54)
        job = receipt_of(name)["job_id"]
        self.assertIn(job, (self.data / "points.md").read_text())
        self.assertIn("corners with both tones: 27/27", (self.data / "summary.txt").read_text())
        self.assertNotIn("missing", (self.data / "baseline.md").read_text())

    def capture_of(self, row: dict) -> dict:
        return next(c for c in COLLATE.CAPTURES
                    if not c["governing"] and (c["leg"], c["corner_id"]) == (row["leg"], row["corner_id"]))

    def attached_log(self, cap: dict) -> Path:
        """The capture's ngspice.log in the attach tree under the temp work tree."""
        proc, temp = cap["proc"], cap["temp_c"]
        return (self.work / "out" / cap["name"]
                / f"{proc}_novdd_{'n' if temp < 0 else ''}{abs(temp)}C" / "ngspice.log")

    def stored_log(self, cap: dict) -> Path:
        """Where collate.py keeps the capture's raw log under the temp data tree."""
        return self.data / "logs" / cap["leg"] / f"{cap['corner_id']}.log"

    def unpin(self, cap: dict) -> None:
        """Drop the capture's log from the temp manifest: a first collection."""
        path = self.data / "manifest.json"
        manifest = json.loads(path.read_text())
        manifest["entries"] = [e for e in manifest["entries"] if not e["name"].endswith(
            f"/logs/{cap['leg']}/{cap['corner_id']}.log")]
        path.write_text(json.dumps(manifest))

    def synthetic(self, name: str, *, pinned: bool = False) -> dict:
        """A report and log for `name` from its receipt, with a synthetic
        sample train at the leg's bin."""
        sub = receipt_of(name)
        cap = next(c for c in COLLATE.CAPTURES if c["name"] == name)
        proc, temp = cap["proc"], cap["temp_c"]
        rep = {
            "environment": {
                "models_lib_sha256": COLLATE.MODEL_LIB_SHA,
                "netlist_sha256": cap["body_sha256"], "netlist_sha256_scope": "client-at-collection",
                "remote": {
                    "job_id": sub["job_id"], "runner_models_lib_sha256": COLLATE.MODEL_LIB_SHA,
                    "runner_netlist_closure": [{"sha256": COLLATE.staged_deck_sha(cap)},
                                               {"sha256": COLLATE.DESIGN_INCLUDE_SHA}],
                    "netlist_closure_verified_by": "worker",
                    "runner_klt_version": "0.10.0", "client_klt_version": "test",
                    "instance_type": "test.4xlarge",
                    "worker_environment": {
                        "pdk": {"stamp_text": f"open_pdks {PIN}", "stamp_scope": "executed"},
                        "pdk_stamp_comparison": {"status": "match"}},
                },
                "engine_version": 47,
            },
            "corners": [{"corner_id": f"{proc}/novdd/{temp}C",
                         "status": "error", "measurements": [], "runtime_s": 1.0}],
        }
        if not pinned:
            self.unpin(cap)
        out = self.work / "out" / name
        log = self.attached_log(cap)
        log.parent.mkdir(parents=True)
        (out / "report.json").write_text(json.dumps(rep))
        k = COLLATE.LEG_BIN[cap["leg"]]
        log.write_text("".join(
            f"m_code_s{i:03d} = {round(512 + 480 * math.sin(2 * math.pi * k * i / 256))}\n"
            for i in range(256)))
        return cap

    def misfile(self, name: str, slot: str) -> None:
        """File `name`'s own receipt and a matching report and log of it in
        `slot`: the pair agrees with itself and is another capture's."""
        self.synthetic(name)
        (self.work / "out" / name).rename(self.work / "out" / slot)
        shutil.copyfile(self.data / "jobs" / f"{name}.submit.json",
                        self.data / "jobs" / f"{slot}.submit.json")

    def other_tone(self, cap: dict) -> dict:
        """The capture of the same corner at the other tone."""
        return next(c for c in COLLATE.CAPTURES
                    if c["corner_id"] == cap["corner_id"] and c["leg"] != cap["leg"])

    def refused_untouched(self, cap: dict, expect: str) -> None:
        """The collation is refused naming `expect`, with the slot's stored
        raw log and the four outputs byte-identical."""
        stored = self.stored_log(cap)
        stored.parent.mkdir(parents=True, exist_ok=True)
        stored.write_bytes(b"the stored log\n")
        before = self.snapshot()
        with self.assertRaises(COLLATE.CollateError) as refusal:
            self.collate()
        self.assertIn(expect, str(refusal.exception))
        self.assertEqual(stored.read_bytes(), b"the stored log\n")
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(len({r["job_id"] for r in self.read_points()}), len(self.read_points()))

    def pending_slot(self) -> str:
        """Make one capture a submitted-but-uncollected slot, whatever the
        dataset holds: its published point is dropped from the temp copy, its
        receipt stays, and no report exists for it under the temp work tree."""
        row = self.published_new()[0]
        name = self.capture_of(row)["name"]
        pts = [r for r in self.read_points()
               if (r["leg"], r["corner_id"]) != (row["leg"], row["corner_id"])]
        (self.data / "points.json").write_text(json.dumps(pts, indent=1) + "\n")
        return name

    def test_rebuilt_point_conflicting_with_its_manifest_pin_writes_nothing(self):
        name = self.pending_slot()
        cap = self.synthetic(name, pinned=True)
        for argv in ([], ["--store"]):
            with self.subTest(argv=argv), mock.patch.object(COLLATE.subprocess, "run") as put:
                before = self.snapshot()
                with self.assertRaises(COLLATE.CollateError) as refusal, \
                        contextlib.redirect_stdout(io.StringIO()):
                    COLLATE.main(argv)
                self.assertIn("the manifest pins", str(refusal.exception))
                self.assertFalse(self.stored_log(cap).exists())
                self.assertEqual(self.snapshot(), before)
                put.assert_not_called()

    def test_report_without_its_corner_log_is_refused(self):
        cap = self.synthetic(self.pending_slot())
        self.attached_log(cap).unlink()
        before = self.snapshot()
        with self.assertRaises(COLLATE.CollateError) as refusal:
            self.collate()
        self.assertIn("without its corner log", str(refusal.exception))
        self.assertEqual(self.snapshot(), before)

    def test_store_refuses_a_local_log_that_is_not_the_published_one(self):
        cap = self.capture_of(self.published_new()[0])
        self.stored_log(cap).parent.mkdir(parents=True)
        self.stored_log(cap).write_bytes(b"stale bytes\n")
        with mock.patch.object(COLLATE.subprocess, "run") as put:
            with self.assertRaises(COLLATE.CollateError), contextlib.redirect_stdout(io.StringIO()):
                COLLATE.main(["--store"])
        put.assert_not_called()

    def test_store_ignores_stray_logs_and_leaves_pinned_entries(self):
        stray = self.data / "logs" / "t115" / "stray.log"
        stray.parent.mkdir(parents=True)
        stray.write_bytes(b"stray\n")
        with mock.patch.object(COLLATE.subprocess, "run") as put, \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(COLLATE.main(["--store"]), 0)
        put.assert_not_called()

    def test_resume_without_any_report_keeps_every_published_point(self):
        before = {self.key(r) for r in self.published_new()}
        self.collate()
        after = {self.key(r) for r in self.published_new()}
        self.assertEqual(after, before)
        self.assertTrue(all(r["report_on_host"] is False for r in self.published_new()))

    def test_resume_with_only_a_new_report_adds_one_point(self):
        name = self.pending_slot()
        before = {self.key(r) for r in self.published_new()}
        cap = self.synthetic(name)
        self.collate()
        rows = self.published_new()
        after = {self.key(r) for r in rows}
        self.assertTrue(before <= after)
        self.assertEqual(len(after), len(before) + 1)
        row = next(r for r in rows if (r["leg"], r["corner_id"]) == (cap["leg"], cap["corner_id"]))
        self.assertTrue(row["report_on_host"])
        self.assertEqual(row["job_id"], receipt_of(name)["job_id"])
        self.assertEqual(row["body_sha256"], cap["body_sha256"])

    def submitted_elsewhere(self, name: str, **fields) -> str:
        """Rewrite `name`'s receipt as a submission from another PDK path: its
        raw body digest is not the ledger's, its staged deck is the slot's."""
        cap = next(c for c in COLLATE.CAPTURES if c["name"] == name)
        other = hashlib.sha256(b"body with another PDK include path").hexdigest()
        path = self.data / "jobs" / f"{name}.submit.json"
        sub = {**json.loads(path.read_text()), "body_sha256": other,
               "staged_netlist_sha256": COLLATE.staged_deck_sha(cap), **fields}
        path.write_text(json.dumps({k: v for k, v in sub.items() if v is not None}))
        return other

    def test_partial_grid_continued_from_another_pdk_path(self):
        name = self.pending_slot()
        other = self.submitted_elsewhere(name)
        before = {self.key(r) for r in self.published_new()}
        cap = self.synthetic(name)
        report = self.work / "out" / name / "report.json"
        rep = json.loads(report.read_text())
        # A staged report names the submitted body itself: it must be the receipt's.
        rep["environment"]["netlist_sha256"] = other
        del rep["environment"]["netlist_sha256_scope"]
        report.write_text(json.dumps(rep))
        self.collate()
        rows = self.published_new()
        self.assertTrue(before <= {self.key(r) for r in rows})
        row = next(r for r in rows if (r["leg"], r["corner_id"]) == (cap["leg"], cap["corner_id"]))
        self.assertEqual(row["body_sha256"], other)
        self.assertNotEqual(row["body_sha256"], cap["body_sha256"])
        report.unlink()
        self.collate()
        self.assertIn(other, {r["body_sha256"] for r in self.published_new()})

    def test_unledgered_body_without_a_staged_deck_digest_is_refused(self):
        name = self.pending_slot()
        self.submitted_elsewhere(name, staged_netlist_sha256=None)
        cap = self.synthetic(name)
        self.refused_untouched(cap, "no staged-deck digest")

    def test_published_point_keeps_its_submitted_body(self):
        cap = self.capture_of(self.published_new()[0])
        self.submitted_elsewhere(cap["name"])
        self.refused_untouched(cap, "published point is body")

    def test_replaced_receipt_of_a_published_point_refuses_before_writing(self):
        row = self.published_new()[0]
        name = self.capture_of(row)["name"]
        receipt = self.data / "jobs" / f"{name}.submit.json"
        sub = json.loads(receipt.read_text())
        receipt.write_text(json.dumps({**sub, "job_id": "klt-sim-replacement"}))
        before = self.snapshot()
        with self.assertRaises(COLLATE.CollateError):
            self.collate()
        self.assertEqual(self.snapshot(), before)

    def test_missing_receipt_of_a_published_point_refuses_before_writing(self):
        """Without its receipt a published point cannot be attributed: it is
        neither dropped nor carried, and no output is rewritten."""
        row = self.published_new()[0]
        name = self.capture_of(row)["name"]
        (self.data / "jobs" / f"{name}.submit.json").unlink()
        before = self.snapshot()
        with self.assertRaises(COLLATE.CollateError) as refusal:
            self.collate()
        self.assertIn(f"jobs/{name}.submit.json is missing", str(refusal.exception))
        self.assertEqual(self.snapshot(), before)

    def test_slot_with_neither_receipt_nor_published_point_is_reported_missing(self):
        """The other case: nothing was published for the slot and it has no
        receipt, so it was never submitted and the tables say one is missing."""
        name = self.pending_slot()
        (self.data / "jobs" / f"{name}.submit.json").unlink()
        published = {self.key(r) for r in self.published_new()}
        self.assertEqual(self.collate(), 0)
        self.assertEqual({self.key(r) for r in self.published_new()}, published)
        self.assertEqual(len(self.read_points()), 53)
        self.assertIn("missing new captures: 1", (self.data / "summary.txt").read_text())

    def test_report_without_a_receipt_is_refused_before_writing(self):
        name = self.pending_slot()
        self.synthetic(name)
        (self.data / "jobs" / f"{name}.submit.json").unlink()
        before = self.snapshot()
        with self.assertRaises(COLLATE.CollateError):
            self.collate()
        self.assertEqual(self.snapshot(), before)
        self.assertFalse((self.data / "logs").exists())

    def test_published_point_outside_the_capture_index_is_refused_before_writing(self):
        """No published row is dropped by a path that never looks it up."""
        stray = {**self.published_new()[0], "corner_id": "ss_27c_2.97v"}
        (self.data / "points.json").write_text(json.dumps(self.read_points() + [stray], indent=1) + "\n")
        before = self.snapshot()
        with self.assertRaises(COLLATE.CollateError) as refusal:
            self.collate()
        self.assertIn("would be lost", str(refusal.exception))
        self.assertEqual(self.snapshot(), before)

    def test_report_of_another_job_or_pdk_is_refused_before_writing(self):
        name = self.pending_slot()
        self.synthetic(name)
        rep_path = self.work / "out" / name / "report.json"
        good = json.loads(rep_path.read_text())
        before = self.snapshot()
        rep_path.write_text(json.dumps({**good, "environment": {
            **good["environment"], "remote": {**good["environment"]["remote"],
                                              "job_id": "klt-sim-other"}}}))
        with self.assertRaises(COLLATE.CollateError):
            self.collate()
        drifted = json.loads(json.dumps(good))
        drifted["environment"]["remote"]["worker_environment"]["pdk"]["stamp_text"] = f"open_pdks {'f' * 40}"
        rep_path.write_text(json.dumps(drifted))
        with self.assertRaises(COLLATE.CollateError):
            self.collate()
        self.assertEqual(self.snapshot(), before)
        self.assertFalse((self.data / "logs").exists())

    def test_misfiled_pair_of_the_other_tone_is_refused_for_a_published_slot(self):
        """The other tone's receipt with its matching report and log, filed in
        a slot that has a published point: one job must not count for both
        tones, and the published job, log and outputs stay."""
        cap = next(c for c in COLLATE.CAPTURES if c["name"] == "t115-tt-27c-3p63v")
        self.misfile(self.other_tone(cap)["name"], cap["name"])
        self.refused_untouched(cap, "one job is the receipt of more than one capture")

    def test_misfiled_pair_of_the_other_tone_is_refused_on_first_collection(self):
        """The same misfiled pair in a slot with nothing published yet (a
        partial resume): refused, not counted as the missing capture."""
        name = self.pending_slot()
        cap = next(c for c in COLLATE.CAPTURES if c["name"] == name)
        self.misfile(self.other_tone(cap)["name"], name)
        self.refused_untouched(cap, "one job is the receipt of more than one capture")

    def test_moved_pair_of_another_capture_is_refused_in_either_path(self):
        """The pair moved rather than copied, so no job is filed twice: the
        receipt is still not this slot's request, body or staged deck."""
        for publish in (True, False):
            with self.subTest(published=publish):
                self.setUp()
                cap = next(c for c in COLLATE.CAPTURES if c["name"] == "t115-tt-27c-3p63v")
                donor = self.other_tone(cap)
                keep = [r for r in self.read_points() if r.get("source") != "new" or (
                    (r["leg"], r["corner_id"]) != (donor["leg"], donor["corner_id"])
                    and (publish or (r["leg"], r["corner_id"]) != (cap["leg"], cap["corner_id"])))]
                (self.data / "points.json").write_text(json.dumps(keep, indent=1) + "\n")
                self.misfile(donor["name"], cap["name"])
                (self.data / "jobs" / f"{donor['name']}.submit.json").unlink()
                self.refused_untouched(cap, "it is the receipt of another capture")

    def test_report_of_another_tone_under_the_slots_own_receipt_is_refused(self):
        """An envelope with no digests binds nothing by itself (the first
        step's): the deck the runner staged still has to be this slot's, on a
        first collection and against a published point."""
        for publish in (True, False):
            with self.subTest(published=publish):
                self.setUp()
                name = self.capture_of(self.published_new()[0])["name"] if publish else self.pending_slot()
                cap = next(c for c in COLLATE.CAPTURES if c["name"] == name)
                donor = self.other_tone(cap)
                receipt = self.data / "jobs" / f"{cap['name']}.submit.json"
                own = json.loads(receipt.read_text())
                self.synthetic(donor["name"])
                (self.work / "out" / donor["name"]).rename(self.work / "out" / cap["name"])
                rep_path = self.work / "out" / cap["name"] / "report.json"
                rep = json.loads(rep_path.read_text())
                rep["environment"]["remote"]["job_id"] = own["job_id"]
                rep_path.write_text(json.dumps(rep))
                receipt.write_text(json.dumps({k: v for k, v in own.items() if k not in (
                    "request_sha256", "body_sha256", "staged_netlist_sha256")}))
                self.refused_untouched(cap, "the report is of another tone or supply")

    def test_report_of_another_corner_is_refused_not_filed_under_that_corner(self):
        """Same tone and supply, so the same staged deck: the report's corner
        is not the slot's, and it is neither accepted nor re-keyed."""
        name = self.pending_slot()
        cap = self.synthetic(name)
        rep_path = self.work / "out" / name / "report.json"
        rep = json.loads(rep_path.read_text())
        other = next(t for t in (-40, 27, 125) if t != cap["temp_c"])
        rep["corners"][0]["corner_id"] = f"{cap['proc']}/novdd/{other}C"
        rep_path.write_text(json.dumps(rep))
        self.refused_untouched(cap, "this capture is the one corner")
        rep["corners"] = rep["corners"] * 2
        rep["corners"][0]["corner_id"] = f"{cap['proc']}/novdd/{cap['temp_c']}C"
        rep_path.write_text(json.dumps(rep))
        self.refused_untouched(cap, "this capture is the one corner")

    def test_replaced_receipt_with_its_report_does_not_replace_a_published_point(self):
        """A published point keeps its job when a report of the receipt's new
        job is on the host: the collected-report path enforces it too."""
        row = self.published_new()[0]
        cap = self.capture_of(row)
        receipt = self.data / "jobs" / f"{cap['name']}.submit.json"
        receipt.write_text(json.dumps({**json.loads(receipt.read_text()), "job_id": "klt-sim-replacement"}))
        self.synthetic(cap["name"])
        self.refused_untouched(cap, f"published point is job {row['job_id']!r}")

    def test_recollecting_keeps_the_published_measurement(self):
        """A published point whose report is on the host is re-read from the
        log; a different log for the same job is refused, and the refusal
        replaces neither the stored log nor an output.

        Runs on a fixture, so it does not depend on which reports this host
        holds or on what an earlier collation left in `report_on_host`."""
        cap = self.synthetic(self.pending_slot())
        self.collate()

        def published():
            return next(r for r in self.published_new()
                        if (r["leg"], r["corner_id"]) == (cap["leg"], cap["corner_id"]))

        accepted = self.attached_log(cap).read_bytes()
        row = published()
        self.assertEqual(row["log_sha256"], hashlib.sha256(accepted).hexdigest())
        self.assertEqual(self.stored_log(cap).read_bytes(), accepted)
        self.collate()
        self.assertEqual(self.key(published()), self.key(row))
        self.assertTrue(published()["report_on_host"])
        self.assertEqual(self.stored_log(cap).read_bytes(), accepted)

        before = self.snapshot()
        self.attached_log(cap).write_bytes(accepted.replace(b"m_code_s000 = ", b"m_code_s000 = 1", 1))
        self.assertNotEqual(self.attached_log(cap).read_bytes(), accepted)
        with self.assertRaises(COLLATE.CollateError):
            self.collate()
        self.assertEqual(self.stored_log(cap).read_bytes(), accepted)
        self.assertEqual(self.snapshot(), before)

    def test_refused_recollection_of_a_published_log_leaves_the_stored_copy(self):
        """logs/ holds a published capture's bytes and a report of the same
        job arrives with other bytes: the digest mismatch is raised with the
        stored copy still in place."""
        row = self.published_new()[0]
        cap = self.capture_of(row)
        self.stored_log(cap).parent.mkdir(parents=True)
        self.stored_log(cap).write_bytes(b"the published log\n")
        self.synthetic(cap["name"])
        before = self.snapshot()
        with self.assertRaises(COLLATE.CollateError) as refusal:
            self.collate()
        self.assertIn(row["log_sha256"], str(refusal.exception))
        self.assertEqual(self.stored_log(cap).read_bytes(), b"the published log\n")
        self.assertEqual(self.snapshot(), before)

    def test_refused_capture_leaves_every_accepted_log_unwritten(self):
        """One capture is accepted and a later one refused: the accepted log
        is not stored either, because nothing is written until all pass."""
        order = [c["name"] for c in COLLATE.CAPTURES]
        good, bad = sorted((self.pending_slot(), self.pending_slot()), key=order.index)
        good, bad = self.synthetic(good), self.synthetic(bad)
        self.assertLess(order.index(good["name"]), order.index(bad["name"]))
        rep_path = self.work / "out" / bad["name"] / "report.json"
        rep = json.loads(rep_path.read_text())
        rep["environment"]["remote"]["job_id"] = "klt-sim-other"
        rep_path.write_text(json.dumps(rep))
        before = self.snapshot()
        with self.assertRaises(COLLATE.CollateError):
            self.collate()
        self.assertFalse((self.data / "logs").exists())
        self.assertEqual(self.snapshot(), before)

    def test_clean_checkout_keeps_the_reused_storage_reference_and_reanalysis(self):
        """No #935 log is restored on this host: each reused bin-125 row keeps
        the manifest it is stored under and the two recorded re-analysis
        values, marked as carried; the bin-115 rows stay unstored (#974)."""
        before = {(r["leg"], r["corner_id"]): r for r in self.reused()}
        self.collate()
        first = self.reused()
        self.assertEqual(len(first), 8)
        for r in first:
            old = dict(before[(r["leg"], r["corner_id"])])
            old.pop("reanalysis_carried", None)
            new = dict(r)
            if r["leg"] == "t125":
                self.assertEqual(r["raw_log"], COLLATE.RAW_LOG_935, r["corner_id"])
                self.assertEqual(r["reanalysis_sfdr_db"], r["sfdr_db"], r["corner_id"])
                self.assertEqual(r["reanalysis_enob_composed"], r["enob_composed"], r["corner_id"])
                self.assertIs(new.pop("reanalysis_carried"), True, r["corner_id"])
            else:
                self.assertEqual(r["raw_log"], COLLATE.RAW_LOG_UNSTORED, r["corner_id"])
                self.assertNotIn("reanalysis_sfdr_db", r)
            self.assertEqual(list(new.items()), list(old.items()), r["corner_id"])
        self.collate()
        self.assertEqual(self.reused(), first)

    def test_reused_log_the_935_manifest_does_not_pin_is_refused_before_writing(self):
        manifest = json.loads(COLLATE.MANIFEST_935.read_text())
        name = COLLATE.LOGS_935 + "ss_27c_2.97v.log"
        self.assertEqual(sum(1 for e in manifest["entries"] if e["name"] == name), 1)
        for e in manifest["entries"]:
            if e["name"] == name:
                e["sha256"] = "0" * 64
        other = Path(self.work) / "935.manifest.json"
        other.parent.mkdir(parents=True, exist_ok=True)
        other.write_text(json.dumps(manifest))
        before = self.snapshot()
        with mock.patch.object(COLLATE, "MANIFEST_935", other):
            with self.assertRaises(COLLATE.CollateError):
                self.collate()
        self.assertEqual(self.snapshot(), before)

    def test_restored_935_log_with_other_bytes_is_refused_before_writing(self):
        restored = (self.work / "store935" / COLLATE.LOGS_935 / "ss_27c_2.97v.log")
        restored.parent.mkdir(parents=True)
        restored.write_text("not the stored log\n")
        before = self.snapshot()
        with self.assertRaises(SystemExit):
            self.collate()
        self.assertEqual(self.snapshot(), before)

    def test_restored_935_logs_reproduce_the_published_reused_rows(self):
        """With the four #935 logs restored (Sec 6 of the record), the
        re-analysis is repeated from the raw bytes and nothing is carried."""
        real = REPO / "sim/.work/issue-1348/store935"
        logs = [real / COLLATE.LOGS_935 / f"{cid}.log" for cid in sorted(GOVERNING)]
        if not all(p.exists() for p in logs):
            self.skipTest("the #935 logs are not restored on this host")
        before = {(r["leg"], r["corner_id"]): r for r in self.reused()}
        with mock.patch.object(COLLATE, "STORE935", real):
            self.collate()
        for r in self.reused():
            old = dict(before[(r["leg"], r["corner_id"])])
            old.pop("reanalysis_carried", None)
            self.assertEqual(list(r.items()), list(old.items()), r["corner_id"])


class RequestPublicationTests(unittest.TestCase):
    """`build_requests.publish` on a regenerated index: nothing under the
    published directory changes unless the whole index is accepted."""

    NAME = "c1-tt--40c-2p97v"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name) / "data"
        self.work = Path(tmp.name) / "work"
        shutil.copytree(DATA, self.data, ignore=shutil.ignore_patterns("__pycache__", "logs"))
        self.index = json.loads((DATA / "captures.json").read_text())["captures"]
        for e in self.index:
            if not e["governing"]:
                self.candidate(e).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(DATA / "requests" / f"{e['name']}.json", self.candidate(e))
        for name, value in (("SIM", Path(tmp.name)), ("DATA", self.data), ("WORK", self.work),
                            ("REQ", self.work / "req"), ("OUT_REQ", self.data / "requests"),
                            ("OUT_JOBS", self.data / "jobs")):
            patcher = mock.patch.object(BUILD, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def candidate(self, e: dict) -> Path:
        """The regenerated request in the work tree, as build_all() leaves it."""
        return self.work / "req" / e["leg"] / f"{e['name']}.json"

    def entry(self, name: str) -> dict:
        return next(e for e in self.index if e["name"] == name)

    def published(self) -> dict:
        files = [self.data / "captures.json", *sorted((self.data / "requests").iterdir())]
        return {p.name: p.read_bytes() for p in files}

    def publish(self):
        with contextlib.redirect_stdout(io.StringIO()):
            BUILD.publish(self.index)

    def refused(self) -> str:
        before = self.published()
        with self.assertRaises(SystemExit) as refusal:
            self.publish()
        self.assertEqual(self.published(), before)
        return str(refusal.exception)

    def test_unchanged_regeneration_reproduces_the_published_files(self):
        before = self.published()
        self.assertEqual(len(before), 47)
        self.publish()
        self.assertEqual(self.published(), before)

    def test_regeneration_on_the_943_hosts_pdk_path_keeps_the_ledger(self):
        """A host whose PDK include path is #943's regenerates the governing
        bodies with #943's raw hashes, so the identity check adds no note:
        the ledger's hash and its recorded comparison with #943's are kept."""
        governing = [e for e in self.index if e["governing"]]
        self.assertEqual(len(governing), 8)
        for e in governing:
            e["body_sha256"] = e.pop("body_sha256_943")
            del e["body_sha256_note"]
        before = self.published()
        self.publish()
        self.assertEqual(self.published(), before)

    def test_request_the_ledger_refuses_is_not_published(self):
        """A regenerated request whose bytes changed, with the index naming
        the new bytes: the ledger refuses it and requests/ keeps the old file."""
        e = self.entry(self.NAME)
        self.candidate(e).write_bytes(self.candidate(e).read_bytes() + b"\n")
        e["request_sha256_file"] = hashlib.sha256(self.candidate(e).read_bytes()).hexdigest()
        self.assertIn(f"{self.NAME}: request_sha256_file changed", self.refused())

    def test_request_that_is_not_the_indexed_file_is_not_published(self):
        e = self.entry(self.NAME)
        self.candidate(e).write_bytes(self.candidate(e).read_bytes() + b"\n")
        self.assertIn(f"{self.NAME}: the generated request is not the file the index names",
                      self.refused())

    def test_changed_body_is_refused_before_any_request_is_published(self):
        """The refusal comes from the last entry of the index, after every
        other candidate was accepted: still nothing is published, not even
        a request the published directory lacks."""
        new = [e for e in self.index if not e["governing"]]
        (self.data / "requests" / f"{new[0]['name']}.json").unlink()
        new[-1]["body_sha256_nopdk"] = "0" * 64
        self.assertIn(f"{new[-1]['name']}: body_sha256_nopdk changed", self.refused())
        self.assertFalse((self.data / "requests" / f"{new[0]['name']}.json").exists())

    def test_index_without_a_published_capture_is_refused(self):
        self.index.remove(self.entry(self.NAME))
        self.assertIn(self.NAME, self.refused())

    def test_first_publication_writes_the_requests_and_the_ledger(self):
        shutil.rmtree(self.data / "requests")
        (self.data / "captures.json").unlink()
        self.publish()
        self.assertEqual(len(self.published()), 47)
        for e in self.index:
            if not e["governing"]:
                self.assertEqual((self.data / "requests" / f"{e['name']}.json").read_bytes(),
                                 self.candidate(e).read_bytes(), e["name"])


class DatasetConsistencyTests(unittest.TestCase):
    """The committed table and points agree with the rule and the receipts."""

    def by_corner(self) -> dict:
        by = {}
        for r in points():
            by.setdefault(r["corner_id"], {})[r["leg"]] = r
        return by

    def test_every_new_point_is_its_receipt_s_job_on_the_pinned_pdk(self):
        caps = {c["name"]: c for c in COLLATE.CAPTURES}
        by_name = {(c["leg"], c["corner_id"]): c for c in COLLATE.CAPTURES}
        rows = [r for r in points() if r.get("source") == "new"]
        self.assertGreater(len(rows), 0)
        for r in rows:
            c = by_name[(r["leg"], r["corner_id"])]
            self.assertEqual(r["job_id"], receipt_of(c["name"])["job_id"], c["name"])
            self.assertEqual(r["body_sha256"],
                             receipt_of(c["name"]).get("body_sha256", c["body_sha256"]), c["name"])
            self.assertEqual(r["body_sha256_nopdk"], c["body_sha256_nopdk"], c["name"])
            self.assertEqual(r["pdk_stamp"], f"open_pdks {PIN}", c["name"])
            self.assertEqual(r["pdk_stamp_comparison"], "match", c["name"])
            self.assertEqual(r["models_lib_sha256"], COLLATE.MODEL_LIB_SHA, c["name"])
            self.assertEqual(str(r["ngspice"]), "47", c["name"])
            self.assertEqual(r["runner_klt"], "0.10.0", c["name"])
            self.assertEqual(r["netlist_closure_verified_by"], "worker", c["name"])
            self.assertEqual(r["n"], 256, c["name"])
            self.assertEqual(r["bin"], COLLATE.LEG_BIN[r["leg"]], c["name"])
            self.assertEqual(r["transient_end_s"], 258.0e-6, c["name"])
            staged = receipt_of(c["name"]).get("staged_netlist_sha256")
            if staged is not None:
                self.assertEqual(r["staged_netlist_sha256"], staged, c["name"])

    def test_every_new_point_is_its_slots_request_and_staged_deck(self):
        """What collate.py binds a slot to holds for every committed capture:
        klt's hash of the committed request, the per-(tone, supply) staged
        deck, and one job per capture over the whole grid."""
        rows = {(r["leg"], r["corner_id"]): r for r in points() if r.get("source") == "new"}
        probes = 0
        for c in COLLATE.CAPTURES:
            if c["governing"]:
                continue
            row, sub = rows[(c["leg"], c["corner_id"])], receipt_of(c["name"])
            COLLATE.check_receipt(c["name"], c, sub)
            self.assertEqual(row["staged_netlist_sha256"], COLLATE.staged_deck_sha(c), c["name"])
            self.assertEqual(row["request_sha256"], sub["request_sha256"], c["name"])
            if sub["request_sha256"] is None:
                probes += 1     # the timing probe's reconstructed envelope
            else:
                self.assertEqual(sub["request_sha256"], COLLATE.request_sha256(c["name"]), c["name"])
        self.assertEqual(probes, 1)
        self.assertEqual(len(COLLATE.STAGED_DECK_SHA), len(set(COLLATE.STAGED_DECK_SHA.values())))
        self.assertEqual(len({r["job_id"] for r in points()}), len(points()))
        self.assertEqual(len(COLLATE.read_receipts()), 46)

    def test_reused_points_are_the_943_figures(self):
        ref = {(r["leg"], r["corner_id"], r["bin"]): r
               for r in json.loads((REPO / "sim/adc-enob-fft/investigations/20261123-issue-943-data/points.json").read_text())}
        rows = [r for r in points() if r.get("source") == "reused:issue-943"]
        self.assertEqual(len(rows), 8)
        for r in rows:
            leg = {"t125": "c1", "t115": "t115"}[r["leg"]]
            o = ref[(leg, r["corner_id"], r["bin"])]
            self.assertEqual((r["sfdr_db"], r["enob_composed"]), (o["sfdr_db"], o["enob_composed"]))
            self.assertEqual(r["log_sha256"], o["log_sha256"])
            self.assertIn(r["corner_id"], GOVERNING)

    def test_reused_bin_125_logs_are_the_ones_the_935_manifest_pins(self):
        pinned = COLLATE.pinned_935()
        rows = [r for r in points() if r.get("source") == "reused:issue-943"]
        self.assertEqual({r["corner_id"] for r in rows if r["leg"] == "t125"}, GOVERNING)
        for r in rows:
            if r["leg"] == "t125":
                self.assertEqual(pinned[r["corner_id"]], r["log_sha256"], r["corner_id"])
                self.assertEqual(r["raw_log"], COLLATE.RAW_LOG_935, r["corner_id"])
                self.assertEqual(r["reanalysis_sfdr_db"], r["sfdr_db"], r["corner_id"])
                self.assertEqual(r["reanalysis_enob_composed"], r["enob_composed"], r["corner_id"])
            else:
                self.assertEqual(r["raw_log"], COLLATE.RAW_LOG_UNSTORED, r["corner_id"])

    def test_table_resolved_columns_are_the_rule_recomputed_from_the_points(self):
        by = self.by_corner()
        header = None
        seen = set()
        for line in (DATA / "baseline.md").read_text().splitlines():
            if not line.startswith("| `"):
                continue
            cells = [x.strip() for x in line.strip().strip("|").split("|")]
            cid = cells[0].strip("`")
            seen.add(cid)
            a, b = by.get(cid, {}).get("t125"), by.get(cid, {}).get("t115")
            self.assertEqual(len(cells), 19, cid)
            if not (a and b):
                self.assertEqual(cells[13].strip("*"), "incomplete", cid)
                self.assertEqual(cells[16].strip("*"), "incomplete", cid)
                continue
            self.assertEqual(cells[13].strip("*"), COLLATE.verdict(a["sfdr_db"], b["sfdr_db"], 62.0, False), cid)
            self.assertEqual(cells[16].strip("*"), COLLATE.verdict(a["enob_composed"], b["enob_composed"], 9.0, True), cid)
            self.assertEqual(cells[4].strip("*"), f"{min(a['sfdr_db'], b['sfdr_db']):.2f}", cid)
            self.assertEqual(cells[9].strip("*"), f"{min(a['enob_composed'], b['enob_composed']):.3f}", cid)
        self.assertEqual(len(seen), 27)

    def test_the_record_carries_the_generated_table_and_summary_verbatim(self):
        record = (DATA.parent / "20261221-issue-1348-two-tone-baseline-27pt.md").read_text()
        table = (DATA / "baseline.md").read_text()
        summary = (DATA / "summary.txt").read_text()
        self.assertIn(table, record)
        self.assertIn("```\n" + summary + "```", record)
        self.assertIn("**Status: COMPLETE -- 54 of 54 captures (46 new + 8 reused); 27 of 27 corners", record)

    def test_every_published_log_is_pinned_by_the_artifact_manifest(self):
        manifest = json.loads((REPO / "manifests/artifacts/adc-enob-fft-20261221-issue-1348.manifest.json").read_text())
        pinned = {e["name"]: e["sha256"] for e in manifest["entries"]}
        prefix = "sim/adc-enob-fft/investigations/20261221-issue-1348-data/logs/"
        rows = [r for r in points() if r.get("source") == "new"]
        self.assertEqual(len(pinned), len(rows))
        for r in rows:
            self.assertEqual(pinned.get(prefix + f"{r['leg']}/{r['corner_id']}.log"), r["log_sha256"], r["corner_id"])

    def test_summary_counts_agree_with_the_points(self):
        by = self.by_corner()
        complete = [cid for cid, d in by.items() if d.get("t125") and d.get("t115")]
        text = (DATA / "summary.txt").read_text()
        m = re.search(r"corners with both tones: (\d+)/27; missing new captures: (\d+)", text)
        self.assertEqual(int(m.group(1)), len(complete))
        self.assertEqual(int(m.group(2)), 46 - sum(1 for r in points() if r.get("source") == "new"))
        for metric, key, row, above in (("SFDR", "sfdr_db", 62.0, False), ("ENOB", "enob_composed", 9.0, True)):
            vs = [COLLATE.verdict(by[c]["t125"][key], by[c]["t115"][key], row, above) for c in complete]
            m = re.search(rf"verdicts, {metric} row, #943 resolution rule: pass (\d+), fail (\d+), "
                          r"unresolved by capture (\d+) over (\d+) corners", text)
            self.assertEqual([int(x) for x in m.groups()],
                             [vs.count("pass"), vs.count("fail"), vs.count("unresolved by capture"), len(complete)])
        for cid in sorted(GOVERNING, key=COLLATE.sort_key):
            self.assertIn(f"governing `{cid}`", text)


if __name__ == "__main__":
    unittest.main()
