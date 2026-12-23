#!/usr/bin/env python3
"""SUPERSEDES handling of sim/adc-low-rate-8bit/run_sweep.sh (issue #1359).

    python3 -m unittest discover -s sim/tests -t sim/tests

Runs the real script in a throwaway tree with a stub `python3` that prints its
arguments, so nothing is simulated or written under sim/.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SIM = Path(__file__).resolve().parents[1]
STUB = '#!/usr/bin/env bash\nprintf "[%s]" "$@"\necho\n'


class Supersedes(unittest.TestCase):
    def setUp(self) -> None:
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        for name in ("sweep_common.sh", "adc-low-rate-8bit/run_sweep.sh"):
            (self.root / "sim" / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(SIM / name, self.root / "sim" / name)
        (self.root / "bin").mkdir()
        stub = self.root / "bin" / "python3"
        stub.write_text(STUB)
        stub.chmod(0o755)

    def sweep(self, *argv: str, **env: str) -> subprocess.CompletedProcess:
        base = {k: v for k, v in os.environ.items() if k != "SUPERSEDES"}
        base["PATH"] = f"{self.root / 'bin'}:{base['PATH']}"
        return subprocess.run(
            ["bash", str(self.root / "sim/adc-low-rate-8bit/run_sweep.sh"), *argv],
            capture_output=True, text=True, env={**base, **env}, cwd=self.root,
        )

    def test_passed_to_the_harness_for_one_point(self) -> None:
        r = self.sweep("sch-r5000", SUPERSEDES="20261223-083054-5538de3")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("[--supersedes][20261223-083054-5538de3]", r.stdout)

    def test_absent_by_default(self) -> None:
        r = self.sweep("sch-r5000")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("[adc-low-rate-8bit]", r.stdout)
        self.assertNotIn("--supersedes", r.stdout)

    def test_refused_for_the_whole_sweep(self) -> None:
        r = self.sweep(SUPERSEDES="20261223-083054-5538de3")
        self.assertEqual(r.returncode, 2)
        self.assertEqual(r.stdout, "")


if __name__ == "__main__":
    unittest.main()
