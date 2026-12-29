"""Input handling of the #1459 moved-column disposition script."""

import re
import shlex
import subprocess
import sys
import tempfile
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
        self.assertIn("747 non-numeric or non-finite measurement cells at 9 of 27 corners", result.stderr)

    def test_non_finite_cells_are_rejected(self):
        source = SIM / "adc-inl-dnl" / "records" / "20261228-034026-58677e0.md"
        lines = source.read_text(encoding="utf-8").split("\n")
        column = None
        for i, line in enumerate(lines):
            cells = [c.strip() for c in line.split("|")]
            if "inl_t768_lsb" in cells:
                column = cells.index("inl_t768_lsb")
            elif column is not None and re.search(r"_-?\d+c_", line):
                parts = line.split("|")
                parts[column] = " nan "
                lines[i] = "|".join(parts)
            elif column is not None and not line.lstrip().startswith("|"):
                column = None
        with tempfile.TemporaryDirectory() as tmp:
            # An absolute record id overrides the script's records directory.
            record = Path(tmp) / "nonfinite"
            record.with_suffix(".md").write_text("\n".join(lines), encoding="utf-8")
            result = run("--new-ideal", str(record))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(
            "27 non-numeric or non-finite measurement cells at 27 of 27", result.stderr
        )

    def test_bounds_table_counts_distinct_corners(self):
        result = run("--old-ideal", "20260801-144717-d407dfe")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("| 27 (264 limit violations: ", result.stdout)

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
        # The transcript is data: its command is parsed, never handed to a shell.
        python, script, *args = shlex.split(command.replace("\\\n", " "))
        self.assertEqual(python, "python3")
        self.assertEqual(script, SCRIPT.relative_to(SIM.parent).as_posix())
        self.assertTrue(args)
        self.assertEqual(len(args) % 4, 0, args)
        self.assertEqual(set(args[::4]), {"--lead"})
        result = run(*args)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.rstrip(), output.rstrip())


if __name__ == "__main__":
    unittest.main()
