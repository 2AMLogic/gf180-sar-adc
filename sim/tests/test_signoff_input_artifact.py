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
from unittest import mock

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


class EngineLine(unittest.TestCase):
    ENV = {"engine_host": "worker", "engine_version": "47",
           "remote": {"job_id": "klt-sim-abc"}}
    REPORT = {"testbenches": [{"sides": {"schematic": {"environment": ENV}}}]}

    def record(self, report, backend):
        with mock.patch.object(pex, "ngspice_version", lambda: "HOST-NGSPICE"), \
                mock.patch.object(pex, "git", lambda *_a: "sha"):
            return pex.record_body(
                "rid", {}, {"variant": "v", "version": "1"}, report, 0, ["klt"],
                1.0, backend, [], remote={})

    def test_report_environment_wins_over_an_empty_deck_scan(self):
        for backend in ("batch", None):
            body = self.record(self.REPORT, backend)
            self.assertIn("schematic: `engine_host=worker`, `engine_version=47`, "
                          "job `klt-sim-abc`", body)
            self.assertNotIn("HOST-NGSPICE", body)
            self.assertNotIn("Batch-fleet decks", body)

    def test_host_engine_is_named_only_for_an_unreported_local_run(self):
        self.assertIn("HOST-NGSPICE", self.record({}, "local"))
        for backend in ("batch", None):
            body = self.record({}, backend)
            self.assertNotIn("HOST-NGSPICE", body)
            self.assertIn("engine: not reported", body)


if __name__ == "__main__":
    unittest.main()
