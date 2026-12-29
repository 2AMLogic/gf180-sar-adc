#!/usr/bin/env python3
"""The MiM contact check and its negative control build one checker command
(issue #1464).

    python3 -m unittest discover -s sim/tests -v

Why this file exists. `layout/drc/run_drc.py` runs `mim_contacts.py` twice
per `--check`: once on every cell the manifest marks `mim_contacts`, and
once as a negative control, on a scratch copy with one Via3 planted in an
active plate's Metal4 rim, which the check must report. Until #1464 the two
paths each built the checker command line themselves, so a change to the
checker's protocol took two edits -- and a `--cell` selection (or any later
option) forwarded on only one path would have the control exercise
different geometry from the cell under test, silently: the control would
still plant a Via3 and still see it reported, on the wrong cell.

`run_mim_contacts` now owns the command, with a keyword-only `planted`
destination that inserts `--plant-via3-on-rim`; `mim_contact_control` calls
it. This suite pins what the consolidation promised to keep:

| Class | Claim |
|---|---|
| `CheckerCommandTests` | the ordinary path and the control build the exact command lines they built before, over default/named cell and exit 0/2 -- same interpreter, script, `--cell` and stream, the planted pair ahead of the cell argument |
| `ToolingErrorTests` | exit 1 is a `ToolingError` on both paths, with the two messages and the 2000-character stderr tail unchanged |
| `ControlPassTests` | the control passes only on exit 2, exactly one virtual-plate Via3 and an MIMTM.10 finding -- each alone is not enough -- and its result carries the census plus `exit_code` and `passes`, nothing else |
| `ControlWiringTests` | the control reaches the checker only through `run_mim_contacts`, forwarding the cell under test and its scratch destination under `mim_via3_control.gds` |

Stdlib only, by construction: `subprocess.run` is replaced by a recorder,
so nothing here runs `klt` or needs the pip `klayout` package, and the
suite runs on this repo's CI path (`.github/workflows/ci.yml`) rather than
only where a full layout environment exists.
"""

from __future__ import annotations

import inspect
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _loadmod import load_module  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
RUN_DRC = REPO / "layout" / "drc" / "run_drc.py"

PYTHON = "/nonexistent/python"
GDS = "/nonexistent/adc_top.gds"
CELL = "ADC_TOP"
WORK = "/nonexistent/work"
PLANTED = WORK + "/mim_via3_control.gds"

#: The census `mim_contacts.py` prints for a clean `ADC_TOP`
#: (`layout/drc/cells/cells.json`), in the shape `write_record` stores.
CLEAN = {
    "fusetop_plates": 1224,
    "active_plates": 1024,
    "dummy_plates": 200,
    "via3_on_virtual_plate": 0,
    "via3_on_bottom_metal": 0,
    "via4_contacts_outside_fusetop": 1024,
    "active_plates_with_contact": 1024,
    "active_plates_without_contact": 0,
    "dummy_plates_with_cut": 0,
    "shorted_top_and_bottom_metal5": 0,
    "violations": [],
}

MIMTM10 = "1 Via3 cut(s) touch a MiM bottom plate (MIMTM.10); first at (26900,13930;27160,14190)"

#: The same stream with the control's Via3 planted: what the checker
#: reports for the scratch copy, and the finding that must come with it.
REPORTED = {**CLEAN, "via3_on_virtual_plate": 1, "violations": [MIMTM10]}

STDERR_TAIL = 2000


class _Recorder:
    """Stands in for `subprocess.run`: records every call's argv and
    keyword arguments, answering each from `replies` -- `(exit, census,
    stderr)` triples, with a `None` census for a run that printed nothing."""

    def __init__(self, replies):
        self.calls = []
        self._replies = list(replies)

    def __call__(self, argv, **kwargs):
        self.calls.append((list(argv), kwargs))
        code, census, stderr = self._replies.pop(0)
        stdout = "" if census is None else json.dumps(census)
        return subprocess.CompletedProcess(argv, code, stdout=stdout, stderr=stderr)

    @property
    def argvs(self):
        return [argv for argv, _ in self.calls]


class _MimRunnerCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.drc = load_module("run_drc_mim_contacts", RUN_DRC)

    def setUp(self):
        self.enterContext(mock.patch.object(subprocess, "run", _Recorder([])))

    def _run(self, path, cell):
        """Drive `path` ("ordinary" / "control") the way the manifest loop
        at `run_drc.py` does, with the cell selection it forwards."""
        if path == "ordinary":
            return self.drc.run_mim_contacts(PYTHON, GDS, cell)
        return self.drc.mim_contact_control(PYTHON, GDS, cell, WORK)


class CheckerCommandTests(_MimRunnerCase):
    def test_both_paths_build_the_command_they_built_before(self):
        """Exit 0 and 2 are accepted on every path; the argv is literal."""
        mim = self.drc.MIM_CONTACTS
        commands = {
            ("ordinary", None): [PYTHON, mim, "--json", GDS],
            ("ordinary", CELL): [PYTHON, mim, "--json", "--cell", CELL, GDS],
            ("control", None): [
                PYTHON, mim, "--json", "--plant-via3-on-rim", PLANTED, GDS
            ],
            ("control", CELL): [
                PYTHON, mim, "--json", "--plant-via3-on-rim", PLANTED,
                "--cell", CELL, GDS,
            ],
        }
        for (path, cell), argv in commands.items():
            for code in (0, 2):
                with self.subTest(path=path, cell=cell, exit=code):
                    recorder = _Recorder([(code, REPORTED, "")])
                    with mock.patch.object(subprocess, "run", recorder):
                        result = self._run(path, cell)
                    self.assertEqual(recorder.argvs, [argv])
                    self.assertEqual(
                        recorder.calls[0][1], {"capture_output": True, "text": True}
                    )
                    if path == "ordinary":
                        self.assertEqual(result, (code, REPORTED))
                    else:
                        self.assertEqual(result["exit_code"], code)

    def test_planted_is_an_optional_keyword_only_destination(self):
        param = inspect.signature(self.drc.run_mim_contacts).parameters["planted"]
        self.assertIs(param.kind, inspect.Parameter.KEYWORD_ONLY)
        self.assertIsNone(param.default)
        with self.assertRaises(TypeError):
            self.drc.run_mim_contacts(PYTHON, GDS, CELL, PLANTED)

class ToolingErrorTests(_MimRunnerCase):
    """Exit 1 is a tooling failure, not a finding, on both paths."""

    STDERR = "mim_contacts: no active MiM plate to plant a Via3 beside\n"

    def test_exit_1_raises_on_both_paths_with_the_original_messages(self):
        messages = {
            ("ordinary", None): f"mim_contacts.py exit 1 on {GDS}:\n{self.STDERR}",
            ("ordinary", CELL): f"mim_contacts.py exit 1 on {GDS}:\n{self.STDERR}",
            ("control", None): f"mim_contacts.py control exit 1:\n{self.STDERR}",
            ("control", CELL): f"mim_contacts.py control exit 1:\n{self.STDERR}",
        }
        for (path, cell), message in messages.items():
            with self.subTest(path=path, cell=cell):
                recorder = _Recorder([(1, None, self.STDERR)])
                with mock.patch.object(subprocess, "run", recorder):
                    with self.assertRaises(self.drc.ToolingError) as ctx:
                        self._run(path, cell)
                self.assertEqual(str(ctx.exception), message)

    def test_stderr_is_kept_to_its_last_2000_characters(self):
        stderr = "x" * 5000 + "TAIL\n"
        for path, head in (("ordinary", f"mim_contacts.py exit 1 on {GDS}:\n"),
                           ("control", "mim_contacts.py control exit 1:\n")):
            with self.subTest(path=path):
                recorder = _Recorder([(1, None, stderr)])
                with mock.patch.object(subprocess, "run", recorder):
                    with self.assertRaises(self.drc.ToolingError) as ctx:
                        self._run(path, CELL)
                self.assertEqual(
                    str(ctx.exception), head + stderr[-STDERR_TAIL:]
                )
                self.assertLess(len(str(ctx.exception)), len(head) + len(stderr))

class ControlPassTests(_MimRunnerCase):
    def _control(self, code, census):
        recorder = _Recorder([(code, census, "")])
        with mock.patch.object(subprocess, "run", recorder):
            return self.drc.mim_contact_control(PYTHON, GDS, CELL, WORK)

    def test_the_planted_via3_is_reported_and_passes(self):
        result = self._control(2, REPORTED)
        self.assertIs(result["passes"], True)
        self.assertEqual(result["exit_code"], 2)
        self.assertEqual(set(result), set(REPORTED) | {"exit_code", "passes"})
        self.assertEqual({k: result[k] for k in REPORTED}, REPORTED)

    def test_exit_0_alone_does_not_pass(self):
        self.assertFalse(self._control(0, REPORTED)["passes"])

    def test_more_than_one_virtual_plate_via3_does_not_pass(self):
        two = {**REPORTED, "via3_on_virtual_plate": 2}
        self.assertFalse(self._control(2, two)["passes"])

    def test_a_virtual_plate_via3_without_mimtm10_does_not_pass(self):
        for violations in ([], ["1 plate's top and bottom contacts share a Metal5 polygon"]):
            with self.subTest(violations=violations):
                other = {**REPORTED, "violations": violations}
                self.assertFalse(self._control(2, other)["passes"])


class ControlWiringTests(_MimRunnerCase):
    def test_control_reaches_the_checker_only_through_run_mim_contacts(self):
        """Stub the helper: the control forwards its cell and destination
        and never launches the checker itself."""
        seen = {}

        def fake(python, gds_path, cell_name, *, planted=None):
            seen.update(
                python=python, gds_path=gds_path, cell_name=cell_name, planted=planted
            )
            return 2, dict(REPORTED)

        with mock.patch.object(self.drc, "run_mim_contacts", fake):
            with mock.patch.object(
                subprocess, "run", mock.Mock(side_effect=AssertionError("direct launch"))
            ):
                result = self.drc.mim_contact_control(PYTHON, GDS, CELL, WORK)
        self.assertEqual(
            seen,
            {"python": PYTHON, "gds_path": GDS, "cell_name": CELL, "planted": PLANTED},
        )
        self.assertIs(result["passes"], True)

    def test_control_on_the_default_cell_forwards_no_cell(self):
        seen = {}

        def fake(_python, _gds_path, cell_name, *, planted=None):
            seen.update(cell_name=cell_name, planted=planted)
            return 2, dict(REPORTED)

        with mock.patch.object(self.drc, "run_mim_contacts", fake):
            self.drc.mim_contact_control(PYTHON, GDS, None, WORK)
        self.assertEqual(seen, {"cell_name": None, "planted": PLANTED})


if __name__ == "__main__":
    unittest.main()
