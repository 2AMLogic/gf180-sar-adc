"""Issue #867: the `input_artifact` input-hash join in `run_signoff.py`, and
the PEX record's worker-engine line.

    python3 -m unittest sim/tests/test_signoff_input_artifact.py
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "sim"))

from _loadmod import load_module  # noqa: E402

signoff = load_module("run_signoff_input_artifact_under_test",
                      REPO / "signoff/run_signoff.py")
pex = load_module("run_pex_adc_block_env_under_test",
                  REPO / "layout/adc-top/parasitics/run_pex_adc_block.py")


class InputArtifact(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        self.gds = self.root / "a.gds"
        self.gds.write_bytes(b"old")
        digest = signoff.sha256(str(self.gds))
        (self.root / "e.json").write_text(
            json.dumps({"provenance": {"input": {"content_hash": digest}}}))
        self.spec = {"file": "e.json", "artifacts": {"a.gds": digest},
                     "input_artifact": "a.gds"}

    def failures(self):
        found = []
        signoff._check_envelope_and_artifacts(
            str(self.root), "item X", self.spec, found.append, lambda _m: None)
        return found

    def test_matching_input_passes(self):
        self.assertEqual(self.failures(), [])

    def test_repinned_input_is_stale(self):
        self.gds.write_bytes(b"new")
        self.spec["artifacts"]["a.gds"] = signoff.sha256(str(self.gds))
        (message,) = self.failures()
        self.assertTrue(message.startswith("item X: e.json says it read a.gds at "))

    def test_missing_input_is_reported_not_raised(self):
        self.gds.unlink()
        self.assertEqual(self.failures(), ["item X: pinned artifact is missing: a.gds"])


class WorkerEngineLine(unittest.TestCase):
    def test_reads_engine_and_job_from_each_side(self):
        env = {"engine_host": "worker", "engine_version": "47",
               "remote": {"job_id": "klt-sim-abc"}}
        line = pex._worker_engine_line(
            {"testbenches": [{"sides": {"schematic": {"environment": env}}}]})
        self.assertIn("schematic: `engine_host=worker`, `engine_version=47`, "
                      "job `klt-sim-abc`", line)

    def test_report_without_environment_says_so(self):
        self.assertIn("no per-side `environment`", pex._worker_engine_line({}))


if __name__ == "__main__":
    unittest.main()
