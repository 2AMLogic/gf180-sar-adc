"""Input handling of the #1459 moved-column disposition script."""

import subprocess
import sys
import unittest
from pathlib import Path

SIM = Path(__file__).resolve().parents[1]
INVESTIGATIONS = SIM / "adc-inl-dnl" / "investigations"
SCRIPT = INVESTIGATIONS / "20261228-issue-1459-moved-columns.py"


def run(*args):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args], capture_output=True, text=True
    )


class MovedColumnsTest(unittest.TestCase):
    def test_incomplete_record_is_rejected(self):
        result = run("--lead", "partial", "20261227-221453-77e01c9",
                     "20261228-034026-58677e0")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("747 non-numeric measurement cells at 9 of 27 corners", result.stderr)

    def test_mismatched_corner_sets_are_rejected(self):
        result = run("--lead", "grids", "20261105-065009-758b973",
                     "20261228-034026-58677e0")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("corner sets differ", result.stderr)

    def test_identical_control_reports_zero_movement(self):
        result = run("--old-ideal", "20261227-230925-d87a7b2")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("| **all columns** | 0 of 83 | none |", result.stdout)

    def test_committed_transcript_matches_its_command(self):
        transcript = SCRIPT.with_suffix(".txt").read_text(encoding="utf-8")
        command, output = transcript.split("\n\n", 1)
        command = command.replace("python3 ", f"'{sys.executable}' ", 1)
        result = subprocess.run(
            ["bash", "-c", command], cwd=SIM.parent, capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.rstrip(), output.rstrip())


if __name__ == "__main__":
    unittest.main()
