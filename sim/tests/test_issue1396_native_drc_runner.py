"""The native-DRC runner compares against the curated report of the same GDS
(#1396), not a fixed one that goes stale when the layout moves."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "layout" / "drc" / "native"))

import run_native_drc as runner  # noqa: E402


class CuratedReportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for name, digest in (("20260101-a", "old"), ("20260102-b", "new"),
                             ("20260103-c", "new"), ("20260104-d", "other")):
            (self.root / name).mkdir()
            (self.root / name / "adc_block.drc.json").write_text(
                json.dumps({"provenance": {"input": {"content_hash": f"sha256:{digest}"}}}))

    def test_newest_report_of_this_gds(self):
        self.assertEqual(runner.curated_report("new", self.root).parent.name, "20260103-c")
        self.assertEqual(runner.curated_report("old", self.root).parent.name, "20260101-a")

    def test_no_report_of_this_gds_fails(self):
        with self.assertRaises(runner.Failure):
            runner.curated_report("unseen", self.root)


class Sb10VerdictTests(unittest.TestCase):
    def test_no_markers_is_not_a_confirmation(self):
        text = runner.sb10_verdict({"identical_boxes": True, "native_sb10_markers": 0})
        self.assertNotIn("confirmed", text)


if __name__ == "__main__":
    unittest.main()
