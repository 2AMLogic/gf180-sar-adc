#!/usr/bin/env python3
"""The re-attest procedure in `signoff/README.md` and `--regen`'s handling of a
failed item 1 attestation.

The procedure is run as published, in a scratch tree, against a stub `klt` and
a stub `--regen`. One test uses the released `klt` named by the signoff pin and
is skipped when that build is not the one on `PATH`. No PDK.

    python3 -m unittest sim/tests/test_signoff_reattest_procedure.py
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))

from _loadmod import load_module  # noqa: E402

mod = load_module("run_signoff_reattest_under_test",
                  REPO / "signoff" / "run_signoff.py")

ANALOG = "signoff/testbench-inventory.analog.envelope.json"

# Stands in for `klt signoff --attest N --inventory I ... -o OUT`. For analog
# item 9 it plays cold_start: every recorded envelope digest and artifact pin of
# the attested citations must be current.
STUB_KLT = """#!/usr/bin/env python3
import hashlib, json, os, pathlib, sys
if "testbench-inventory.analog.json" in " ".join(sys.argv):
    fresh = json.loads(pathlib.Path("signoff/freshness.json").read_text())
    for key in ("9.analog", "9.digital", "10.analog", "10.digital"):
        cite = fresh["citations"][key]
        data = pathlib.Path(cite["file"]).read_bytes()
        if "sha256:" + hashlib.sha256(data).hexdigest() != cite["envelope_sha256"]:
            sys.exit("stale envelope digest: " + key)
        for path, pin in cite.get("artifacts", {}).items():
            data = pathlib.Path(path).read_bytes()
            if "sha256:" + hashlib.sha256(data).hexdigest() != pin:
                sys.exit("stale artifact pin: " + key + " " + path)
    sys.exit(int(os.environ["STUB_EXIT"]))
out = pathlib.Path(sys.argv[sys.argv.index("-o") + 1])
out.write_text(out.read_text() + "\\n")
"""


def published_block() -> str:
    text = (REPO / "signoff" / "README.md").read_text(encoding="utf-8")
    text = text[text.index("## Changing the verdict"):]
    start = text.index("```bash\n") + len("```bash\n")
    return textwrap.dedent(text[start:text.index("\n   ```\n", start)])


def pinned_klt() -> str | None:
    klt = shutil.which("klt")
    if klt is None:
        return None
    pin = json.loads((REPO / mod.TOOLCHAIN_REL).read_text(encoding="utf-8"))
    out = subprocess.run([klt, "--version"], capture_output=True, text=True)
    return klt if out.stdout.split() == ["klt", pin["klt_version"]] else None


class ReattestProcedureTests(unittest.TestCase):
    def _run(self, exit_status: int, item10_only: bool = False):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        mod._overlay(str(REPO), str(tmp))
        fresh = json.loads((tmp / mod.FRESHNESS_REL).read_text())
        moved = next(c["path"] for c in json.loads(
            (tmp / ANALOG).read_text())["attestation"]["checks"]
            if c.get("path") in fresh["citations"]["9.analog"]["artifacts"])
        if item10_only:
            moved = "docs/environment-setup.md"
            for key in ("10.analog", "10.digital"):
                self.assertIn(moved, fresh["citations"][key]["artifacts"])
            self.assertNotIn(moved, fresh["citations"]["9.analog"]["artifacts"])
        with open(tmp / moved, "a", encoding="utf-8") as fh:
            fh.write("\n# moved\n")
        (tmp / mod.RUN_SIGNOFF_REL).write_text(
            "open('regen-ran', 'w').close()\n")
        stub = tmp / "bin" / "klt"
        stub.parent.mkdir()
        stub.write_text(STUB_KLT)
        stub.chmod(0o755)
        script = published_block()
        self.assertIn("set -- 'path/to/moved/file'", script)
        # An item-10-only change names no file, as the block instructs.
        script = script.replace("'path/to/moved/file'",
                                "" if item10_only else f"'{moved}'")
        watched = [tmp / mod.FRESHNESS_REL, *tmp.glob("signoff/*.envelope.json")]
        before = {p: p.read_bytes() for p in watched}
        proc = subprocess.run(
            ["bash", "-c", script], cwd=tmp, capture_output=True, text=True,
            env={**os.environ, "STUB_EXIT": str(exit_status),
                 "PATH": f"{stub.parent}{os.pathsep}{os.environ['PATH']}"})
        return tmp, proc, before

    def test_failed_item9_attestation_leaves_the_grade_and_skips_regen(self):
        tmp, proc, before = self._run(3)
        self.assertEqual(proc.returncode, 3, proc.stderr)
        self.assertFalse((tmp / "regen-ran").exists())
        self.assertEqual({p: p.read_bytes() for p in before}, before)

    def test_digests_are_current_at_cold_start_and_regen_runs(self):
        tmp, proc, _before = self._run(0)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue((tmp / "regen-ran").exists())

    def test_item10_only_change_refreshes_artifact_pins_unaided(self):
        tmp, proc, _before = self._run(0, item10_only=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue((tmp / "regen-ran").exists())


class FailedItem1EnvelopeTests(unittest.TestCase):
    LIVE = {"output_tail": "/abs/path", "duration_s": 1.5, "hint": "h"}

    def test_live_only_fields_are_not_written(self):
        check = {"check": "command", "passed": False, "exit_status": 1,
                 "target": "t"}
        stdout = json.dumps(
            {"attestation": {"checks": [{**check, **self.LIVE}]},
             "manifest_entry": {"file": "f"}})
        done = subprocess.CompletedProcess([], 3, stdout=stdout, stderr="")
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(mod.subprocess, "run", return_value=done):
                self.assertEqual(mod._attest_item1(tmp, "klt", "1.analog"), ["t"])
            rel = mod.ITEM1_ATTESTATIONS["1.analog"][1]
            written = json.loads((Path(tmp) / rel).read_text())
        self.assertEqual(written, {"attestation": {"checks": [check]}})

    @unittest.skipUnless(pinned_klt(), "the pinned klt release is not on PATH")
    def test_released_klt_failure_writes_stable_fields_only(self):
        inventory, envelope = mod.ITEM1_ATTESTATIONS["1.analog"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q", tmp], check=True)
            (root / "a.py").write_text("x\n")
            (root / "b.txt").write_text("y\n")
            mod._write_json(tmp, inventory, {
                "schema_version": 1, "kind": "t1-attestation-inventory",
                "t1_item": 1, "description": "failing check",
                "sources": ["a.py"],
                "derived": [{"path": "b.txt", "generator": "g", "check": {
                    "argv": ["python3", "-c",
                             "import os,sys; print(os.getcwd()); sys.exit(1)"]}}],
            })
            self.assertTrue(mod._attest_item1(tmp, pinned_klt(), "1.analog"))
            text = (root / envelope).read_text()
            doc = json.loads(text)
            self.assertEqual(doc["status"], "fail")
            failed = [c for c in doc["attestation"]["checks"] if not c["passed"]]
            self.assertEqual([c["exit_status"] for c in failed], [1])
            for field in self.LIVE:
                self.assertNotIn(field, failed[0])
            self.assertNotIn("manifest_entry", doc)
            self.assertNotIn(os.path.realpath(tmp), text)


if __name__ == "__main__":
    unittest.main()
