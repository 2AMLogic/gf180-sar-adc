"""The two instruments of issue #1270's isolated solver retry.

    python3 -m unittest discover -s sim/tests -v

`sim/sar-logic-timing-gates-tie/investigations/prepare_solver_retry.py`
turns the four-profile request of #1274 into the two-unit, one-worker-per-unit
request the operator ruling of 2026-12-21 authorized, and
`read_solver_comparison.py` reads either collection back. The retry record
(`investigations/20261221-issue-1270-solver-retry-results.md`) cites both, so
the facts the record rests on are pinned here against the committed tree:

* the retry keeps the `default` and `reltol` wrappers, the netlist fragment
  and the staged PDK models byte for byte, drops the two Gear wrappers, and
  changes only the execution conditions (one unit per job, a pool of one,
  `simlong`, a 7200 s job bound, a 7080 s engine timeout, one paid launch);
* a request whose digest is not #1274's, or a wrapper that differs from the
  recorded one, is refused before the output directory is written;
* the retry is reproducible: the same inputs give the same `decks.json`
  bytes;
* the reader reads a split collection whose interrupted unit has no
  transcript, and still reads a one-job collection exactly as before.

No PDK and no ngspice needed: every assertion is pure Python over text.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from _loadmod import load_module

REPO = Path(__file__).resolve().parents[2]
INVESTIGATIONS = REPO / "sim" / "sar-logic-timing-gates-tie" / "investigations"
PREPARE = load_module(
    "prepare_solver_retry", INVESTIGATIONS / "prepare_solver_retry.py"
)
READER = load_module("read_solver_retry", INVESTIGATIONS / "read_solver_comparison.py")

#: The #1274 wrappers in request order, as `prepare_solver_comparison.py`
#: names them; the retry keeps the first two.
FOUR_PROFILES = ("default", "reltol", "gear", "reltol-gear")
STAGED = (
    "tb.spice",
    "pdk/design.ngspice",
    "pdk/sm141064.ngspice",
    "pdk/sm141064.spice",
    "pdk/sm141064_mim.spice",
)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _four_profile_inputs(root: Path) -> tuple[Path, dict[str, str]]:
    """A stand-in for what ``prepare_solver_comparison.py`` writes: four
    wrapper decks, the staged inputs and a ``decks.json``, each with its own
    content, so a digest mismatch has something to detect."""
    inputs = root / "inputs"
    (inputs / "pdk").mkdir(parents=True)
    wrappers = {}
    for name in FOUR_PROFILES:
        wrappers[name] = f"* wrapper {name}\n.options\n"
        (inputs / f"{name}.spice").write_text(wrappers[name])
    for name in STAGED:
        (inputs / name).write_text(f"* staged {name}\n")
    request = {
        "backend": "batch",
        "batch": {"job_timeout_s": 3600},
        "decks": [
            {
                "deck": f"{name}.spice",
                "id": name,
                "inputs": [{"name": n, "path": n} for n in STAGED],
                "timeout_s": 2400,
            }
            for name in FOUR_PROFILES
        ],
        "engine": "ngspice",
        "models": {"pdk": "gf180mcuD"},
        "options": {"max_workers": 4, "timeout_s": 2400},
    }
    text = PREPARE.batch.request_text(request)
    (inputs / "decks.json").write_text(text)
    return inputs, wrappers


def _pinned(inputs: Path, wrappers: dict[str, str]):
    """Patch the module's #1274 digests to the stand-in's, as they are read."""
    return (
        mock.patch.object(
            PREPARE, "FOUR_PROFILE_SHA", _sha((inputs / "decks.json").read_bytes())
        ),
        mock.patch.object(
            PREPARE,
            "WRAPPER_SHA",
            {name: _sha(wrappers[name].encode()) for name in PREPARE.PROFILES},
        ),
        mock.patch.object(
            PREPARE,
            "STAGED_SHA",
            {n: _sha((inputs / n).read_bytes()) for n in STAGED},
        ),
    )


class RetryRequestTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.inputs, self.wrappers = _four_profile_inputs(Path(self._tmp.name))
        for patcher in _pinned(self.inputs, self.wrappers):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_only_execution_conditions_change(self):
        out = Path(self._tmp.name) / "retry"
        with contextlib.redirect_stdout(io.StringIO()) as printed:
            path = PREPARE.prepare(self.inputs, out)
        self.assertEqual(path, out / "decks.json")
        self.assertEqual(
            printed.getvalue().split(),
            [_sha((out / "decks.json").read_bytes()), str(path)],
        )

        request = json.loads(path.read_text())
        self.assertEqual(
            [unit["id"] for unit in request["decks"]], ["default", "reltol"]
        )
        for unit in request["decks"]:
            self.assertEqual(unit["timeout_s"], 7080)
            self.assertEqual(unit["inputs"], [{"name": n, "path": n} for n in STAGED])
        self.assertEqual(request["options"], {"timeout_s": 7080, "max_workers": 1})
        self.assertEqual(
            request["batch"],
            {
                "image_profile": "simlong",
                "job_timeout_s": 7200,
                "max_launch_attempts": 1,
                "max_units_per_job": 1,
            },
        )
        self.assertEqual(request["engine"], "ngspice")
        self.assertEqual(request["models"], {"pdk": "gf180mcuD"})
        self.assertEqual(request["backend"], "batch")

    def test_engine_timeout_is_the_job_bound_less_the_reserve(self):
        self.assertEqual(
            PREPARE.UNIT_TIMEOUT_S, PREPARE.JOB_BOUND_S - PREPARE.RUNNER_RESERVE_S
        )
        self.assertEqual(PREPARE.JOB_BOUND_S, 7200)

    def test_wrappers_and_staged_inputs_are_copied_byte_for_byte(self):
        out = Path(self._tmp.name) / "retry"
        with contextlib.redirect_stdout(io.StringIO()):
            PREPARE.prepare(self.inputs, out)
        for name in PREPARE.PROFILES:
            self.assertEqual(
                (out / f"{name}.spice").read_bytes(),
                (self.inputs / f"{name}.spice").read_bytes(),
            )
        for name in STAGED:
            self.assertEqual(
                (out / name).read_bytes(), (self.inputs / name).read_bytes()
            )
        for name in ("gear", "reltol-gear"):
            self.assertFalse((out / f"{name}.spice").exists())
        self.assertEqual(
            sorted(
                p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()
            ),
            sorted(["decks.json", "default.spice", "reltol.spice", *STAGED]),
        )

    def test_request_text_is_the_hashed_bytes(self):
        out = Path(self._tmp.name) / "retry"
        with contextlib.redirect_stdout(io.StringIO()):
            path = PREPARE.prepare(self.inputs, out)
        self.assertEqual(
            path.read_text(), PREPARE.batch.request_text(json.loads(path.read_text()))
        )

    def test_same_inputs_give_the_same_request(self):
        first = Path(self._tmp.name) / "a"
        second = Path(self._tmp.name) / "b"
        with contextlib.redirect_stdout(io.StringIO()):
            PREPARE.prepare(self.inputs, first)
            PREPARE.prepare(self.inputs, second)
        self.assertEqual(
            (first / "decks.json").read_bytes(), (second / "decks.json").read_bytes()
        )

    def test_a_foreign_request_is_refused_before_anything_is_written(self):
        (self.inputs / "decks.json").write_text("{}\n")
        out = Path(self._tmp.name) / "retry"
        with self.assertRaisesRegex(ValueError, "not the #1274 request"):
            PREPARE.prepare(self.inputs, out)
        self.assertFalse(out.exists())

    def test_a_changed_wrapper_is_refused_before_anything_is_written(self):
        (self.inputs / "reltol.spice").write_text(".options reltol=1e-3\n")
        out = Path(self._tmp.name) / "retry"
        with self.assertRaisesRegex(
            ValueError, "reltol.spice differs from the #1274 wrapper"
        ):
            PREPARE.prepare(self.inputs, out)
        self.assertFalse(out.exists())

    def test_a_changed_staged_input_is_refused_before_anything_is_written(self):
        for name in STAGED:
            with self.subTest(name=name):
                target = self.inputs / name
                original = target.read_bytes()
                target.write_text("* changed\n")
                out = Path(self._tmp.name) / f"retry-changed-{name.replace('/', '_')}"
                with self.assertRaisesRegex(ValueError, f"staged input {name} differs"):
                    PREPARE.prepare(self.inputs, out)
                self.assertFalse(out.exists())
                target.write_bytes(original)

    def test_a_missing_staged_input_is_refused_before_anything_is_written(self):
        for name in STAGED:
            with self.subTest(name=name):
                target = self.inputs / name
                original = target.read_bytes()
                target.unlink()
                out = Path(self._tmp.name) / f"retry-missing-{name.replace('/', '_')}"
                with self.assertRaisesRegex(
                    ValueError, f"staged input {name} is missing"
                ):
                    PREPARE.prepare(self.inputs, out)
                self.assertFalse(out.exists())
                target.write_bytes(original)


def _report(remote: dict, units: list[dict]) -> dict:
    return {
        "schema_version": 4,
        "mode": "decks",
        "backend": "batch",
        "engine": "ngspice",
        "status": "error",
        "unit_count": len(units),
        "passed": sum(u["status"] == "pass" for u in units),
        "errored": sum(u["status"] == "error" for u in units),
        "timed_out": sum(u["status"] == "timeout" for u in units),
        "units": units,
        "environment": {
            "engine": "ngspice",
            "engine_version": "47",
            "klt_version": "0.10.0",
            "max_workers": 1,
            "remote": remote,
        },
    }


DEFAULT_UNIT = {
    "id": "default",
    "status": "pass",
    "exit_code": 0,
    "timed_out": False,
    "duration_s": 2352.394,
    "engine_version": "47",
    "deck": "default.spice",
    "deck_sha256": "5be74bdc0e84cdf2",
    "stdout": "default/stdout.bin",
    "stderr": "default/stderr.bin",
    "diagnostics": [],
}
INTERRUPTED_UNIT = {
    "id": "reltol",
    "status": "error",
    "exit_code": None,
    "timed_out": False,
    "duration_s": None,
    "engine_version": None,
    "deck": "reltol.spice",
    "deck_sha256": None,
    "stdout": "reltol/stdout.bin",
    "stderr": "reltol/stderr.bin",
    "diagnostics": [
        {"severity": "error", "code": "batch_job_interrupted", "message": "reclaimed"}
    ],
}
TRANSCRIPT = (
    "Note: No compatibility mode selected!\n\n"
    "Reference value : 0.000000e+00\rReference value : 8.448500e-06\r"
    "\nNo. of Data Rows : 48616\n"
    "Integration Method = TRAPEZOIDAL\n\n"
    "reltol      (current) = 0.001\n\n"
    "code_2              =  5.12000e+02\n\n"
    "last_time = 8.5000000000e-06\n"
    "m_tie_code_deviation = 0.0000000000e+00\n"
    "m_tie_conv_period_ns = 1.0000004000e+03\n"
)


def _write_run(root: Path, report: dict, transcripts: dict[str, str]) -> Path:
    (root / "results").mkdir(parents=True)
    for unit_id, text in transcripts.items():
        (root / "results" / unit_id).mkdir()
        (root / "results" / unit_id / "stdout.bin").write_text(text)
    (root / "report.json").write_text(json.dumps(report))
    return root


class ReaderTests(unittest.TestCase):
    def test_an_interrupted_unit_has_no_transcript_but_others_must(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "u").mkdir()
            (root / "u" / "stdout.bin").write_text("x")
            self.assertEqual(
                READER.transcript_of(root, {"id": "u", "stdout": "u/stdout.bin"}), "x"
            )
            self.assertIsNone(READER.transcript_of(root, INTERRUPTED_UNIT))
            with self.assertRaises(FileNotFoundError):
                READER.transcript_of(root, DEFAULT_UNIT)

    def test_a_missing_transcript_on_a_unit_that_ran_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            remote = {"provider": "aws-batch-fleet", "job_id": "klt-sim-dddd"}
            report = _report(remote, [DEFAULT_UNIT])
            root = _write_run(Path(tmp) / "run", report, {})
            with (
                contextlib.redirect_stdout(io.StringIO()),
                self.assertRaises(FileNotFoundError),
            ):
                READER.main([str(root)])

    def test_split_collection_with_an_interrupted_unit_is_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            remote = {
                "provider": "aws-batch-fleet",
                "split": True,
                "shard_count": 2,
                "image_profile": "simlong",
                "max_launch_attempts": 1,
                "shards": [
                    {
                        "index": 0,
                        "job_id": "klt-sim-aaaa",
                        "state": "collected",
                        "unit_ids": ["default"],
                    },
                    {
                        "index": 1,
                        "job_id": "klt-sim-bbbb",
                        "state": "failed",
                        "unit_ids": ["reltol"],
                    },
                ],
            }
            report = _report(remote, [DEFAULT_UNIT, INTERRUPTED_UNIT])
            root = _write_run(Path(tmp) / "run", report, {"default": TRANSCRIPT})
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(READER.main([str(root)]), 0)
        lines = out.getvalue().splitlines()
        self.assertEqual(lines[0], "jobs 2 | simlong profile | max_workers 1")
        self.assertEqual(lines[1], "shard 0 klt-sim-aaaa | collected | units default")
        self.assertEqual(lines[2], "shard 1 klt-sim-bbbb | failed | units reltol")
        self.assertEqual(
            lines[3], "status error: 1 passed, 1 errored, 0 timed_out of 2"
        )
        text = out.getvalue()
        self.assertIn(
            "| `default` | `none` | pass | 2352.394 | 47 | `5be74bdc0e84…` | none |",
            text,
        )
        self.assertIn(
            "| `reltol` | `.options reltol=1e-4` | error | — | not probed | — | batch_job_interrupted |",
            text,
        )
        self.assertIn(
            "| `default` | 2 | 2352.394 | 0.000000e+00 | 8.448500e-06 | 8448500.000 ps |",
            text,
        )
        self.assertIn("| `reltol` | — | — | — | — | — |", text)
        # No transcript: options and comparisons are unavailable, never "not reached".
        self.assertIn("| `reltol` | — | — |\n", text)
        self.assertNotIn("| `reltol` | not reached", text)
        self.assertIn("| `reltol` | — | — |", text.split("Estimated wall seconds")[1])
        self.assertIn(
            "| `default` | 2352 | — |", text.split("Estimated wall seconds")[1]
        )
        self.assertIn(
            "| `default` | 512.000000 | — | — | — | — | — | — | — | — | — | 0.0000000 | 1000.0004000 | 0.0000085000 | 48616 |",
            text,
        )
        self.assertIn("| `reltol` | — | — | — | — | — | — | — |", text)

    def _compare(self, units, transcripts):
        with tempfile.TemporaryDirectory() as tmp:
            report = _report({"provider": "aws-batch-fleet", "job_id": "j"}, units)
            root = _write_run(Path(tmp) / "run", report, transcripts)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                READER.main([str(root)])
        return out.getvalue()

    def test_unknown_wall_time_is_not_reported_as_not_reached(self):
        """Samples at 1 us and 8.4485 us, no duration: both units reached their
        own and each other's last printed time; only the wall time is unknown."""
        trace = "Reference value : 1.000000e-06\rReference value : 8.448500e-06\r\n"
        units = [
            {**DEFAULT_UNIT, "duration_s": None},
            {**INTERRUPTED_UNIT, "duration_s": None},
        ]
        text = self._compare(units, {"default": trace, "reltol": trace})
        comparison = text.split("Estimated wall seconds")[1].split("\n\n")[-1]
        self.assertNotIn("not reached", comparison)
        self.assertIn("| `default` | — | — |", comparison)
        self.assertIn("| `reltol` | — | — |", comparison)
        # The observed first and last simulated times are preserved.
        self.assertIn("| `default` | 2 | — | 1.000000e-06 | 8.448500e-06 | — |", text)

    def test_single_sample_with_known_duration_is_not_not_reached(self):
        trace = "Reference value : 8.448500e-06\r\n"
        text = self._compare([DEFAULT_UNIT], {"default": trace})
        comparison = text.split("Estimated wall seconds")[1].split("\n\n")[-1]
        self.assertNotIn("not reached", comparison)
        self.assertIn("| `default` | — |", comparison)
        self.assertIn("| `default` | 1 | — | 8.448500e-06 | 8.448500e-06 | — |", text)

    def test_a_target_beyond_the_samples_is_still_not_reached(self):
        slow = "Reference value : 1.000000e-06\rReference value : 2.000000e-06\r\n"
        fast = "Reference value : 1.000000e-06\rReference value : 8.000000e-06\r\n"
        units = [
            DEFAULT_UNIT,
            {**DEFAULT_UNIT, "id": "reltol", "stdout": "reltol/stdout.bin"},
        ]
        text = self._compare(units, {"default": slow, "reltol": fast})
        row = next(
            line
            for line in text.split("Estimated wall seconds")[1].splitlines()
            if line.startswith("| `default` |")
        )
        self.assertIn("not reached", row)

    def test_one_job_collection_keeps_its_header(self):
        with tempfile.TemporaryDirectory() as tmp:
            remote = {
                "provider": "aws-batch-fleet",
                "job_id": "klt-sim-cccc",
                "instance_type": "c7i.4xlarge",
                "lifecycle": "spot",
                "state": "failed",
                "client_klt_version": "0.10.10",
                "runner_klt_version": "0.10.0",
            }
            report = _report(remote, [DEFAULT_UNIT])
            report["environment"]["max_workers"] = 4
            root = _write_run(Path(tmp) / "run", report, {"default": TRANSCRIPT})
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                READER.main([str(root)])
        self.assertEqual(
            out.getvalue().splitlines()[0],
            "job klt-sim-cccc | c7i.4xlarge spot | state failed | client klt 0.10.10 | runner klt 0.10.0 | max_workers 4",
        )


if __name__ == "__main__":
    unittest.main()
