#!/usr/bin/env python3
"""`--check` ties the committed grade to what `--regen` graded: the manifest
and every envelope it cites.

A grading option such as `require_coverage_disclosure` changes the verdict
without moving any citation, so only a digest of the manifest catches it.
Runs on a scratch overlay of the committed tree; no `klt`, no PDK.

    python3 -m unittest sim/tests/test_signoff_manifest_digest.py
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

from _loadmod import load_module  # noqa: E402

mod = load_module("run_signoff_manifest_digest_under_test",
                  REPO / "signoff" / "run_signoff.py")


class ManifestDigestTests(unittest.TestCase):
    def test_toggling_require_coverage_disclosure_fails_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod._overlay(str(REPO), tmp)
            self.assertEqual(mod.check(tmp, verbose=False), [])
            path = Path(tmp) / mod.MANIFEST_REL
            doc = json.loads(path.read_text(encoding="utf-8"))
            doc["require_coverage_disclosure"] = not doc.get(
                "require_coverage_disclosure", False
            )
            path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
            failures = mod.check(tmp, verbose=False)
            self.assertEqual(len(failures), 1, failures)
            self.assertIn("is not the manifest", failures[0])

    def test_dropping_an_item1_input_member_fails_check(self):
        rel = mod.ITEM1_ATTESTATIONS["1.analog"][1]
        with tempfile.TemporaryDirectory() as tmp:
            mod._overlay(str(REPO), tmp)
            mod._mutate_json(str(Path(tmp) / rel),
                             lambda d: d["provenance"]["input"]["paths"].pop(0))
            failures = mod.check(tmp, verbose=False)
            self.assertEqual(len(failures), 1, failures)
            self.assertIn("is not the envelope", failures[0])

    def test_every_predecessor_in_a_merge_record_is_refused_as_current(self):
        """A merge record names both parents under one `**Supersedes:**`."""
        freshness = mod.load_json(str(REPO), mod.FRESHNESS_REL)
        current = freshness["report"]["record_id"]
        first, second = "20000101-000000-aaaaaaa", "20000102-000000-bbbbbbb"
        with tempfile.TemporaryDirectory() as tmp:
            mod._overlay(str(REPO), tmp)
            records = Path(tmp) / mod.RECORDS_REL
            for rid in (first, second):
                (records / f"{rid}.md").write_text("# old\n", encoding="utf-8")
            (records / "20000103-000000-ccccccc.md").write_text(
                f"**Supersedes:** [`{first}`]({first}.md), one parent. It also\n"
                f"replaces [`{second}`]({second}.md), the other.\n\n"
                f"Compare [`{current}`]({current}.md).\n",
                encoding="utf-8",
            )
            successors = mod.record_successors(tmp)
            self.assertIn(first, successors)
            self.assertIn(second, successors)
            self.assertNotIn("20000103-000000-ccccccc",
                             successors.get(current, []))


if __name__ == "__main__":
    unittest.main()
