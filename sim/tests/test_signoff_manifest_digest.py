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
    def test_adding_require_coverage_disclosure_fails_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod._overlay(str(REPO), tmp)
            self.assertEqual(mod.check(tmp, verbose=False), [])
            path = Path(tmp) / mod.MANIFEST_REL
            doc = json.loads(path.read_text(encoding="utf-8"))
            doc["require_coverage_disclosure"] = True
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


if __name__ == "__main__":
    unittest.main()
