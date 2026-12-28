#!/usr/bin/env python3
"""`--check` must not launch the record-only provenance probes (issue #1007),
and must ask its cases for the JSON contract alone (issue #1420).

The four `layout/` signoff runners (DRC, LVS, ERC, power) stamp a toolchain
provenance block into the record they mint.  `--check` writes no record, so
the probes that only feed that block -- the `git` launches (inside
`klt_env.pinned_toolchain_record` for ERC/power and `klt_env.toolchain_record`
for DRC/LVS) and the interpreter probes for the `klayout` package (DRC/LVS
`toolchain_record`) -- are guarded by `if args.check` (#1001, #1004).  Nothing
else pins those guards, so moving a probe back above its guard would silently
regress `--check` latency.

The same goes for the courtesy text rendering (#1420).  Each case is a JSON
`klt` launch that carries the verdict, followed by a second, text-format
launch whose only reader is `klt_env.write_case_reports`, so every runner
passes `want_text=not args.check` to its per-case wrapper.  `--check` must
pass `False` there and a record run `True`: a record run that passed `False`
would mint empty `.txt` artifacts into append-only evidence.

The test is hermetic: `subprocess.run` is replaced by a recorder that never
launches anything, so no `klt`, `git` or network is needed.  Each runner's
`main()` is driven with the tool-resolution stubs it needs and is stopped by a
sentinel raised from the first per-case wrapper call, which proves the pre-loop
section (where the guards live) was fully executed and reveals the mode that
call was asked for.  Every runner is also run without `--check` as a control:
the same probes must appear there and the wrapper must be asked for text, so
neither `--check` assertion can pass vacuously.

LVS is the one runner whose `klt lvs` cases are preceded by extractions.  Those
are the other `klt` client (`_run_extract_json`: one JSON launch that has to
produce a netlist to byte-compare), not the one the text gate is in, so the
sentinel sits on `run_lvs_case` and the extractions are stepped over --
recording that `--check` still runs every one of them.

NOT asserted: "zero subprocesses".  DRC/LVS legitimately run `klt --version`
before the guard; only record-only probes are counted.
"""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _loadmod import load_module  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
LAYOUT = REPO / "layout"


class CaseLoopReached(Exception):
    """Raised from the first per-case wrapper call; carries its `want_text`."""

    def __init__(self, want_text):
        super().__init__(want_text)
        self.want_text = want_text


class _Sentinel:
    """Stands in for a runner's per-case wrapper: records the `want_text` it
    was asked for, then stops `main()` before any `klt` launch.

    `extractions` collects the LVS extraction calls stepped over on the way,
    in order.
    """

    def __init__(self):
        self.extractions: list = []

    def __call__(self, *_args, **kwargs):
        raise CaseLoopReached(kwargs.get("want_text"))

    def extract(self, kind: str):
        """A stand-in for an extraction entry point: report no devices."""
        def run(*_args, **_kwargs):
            self.extractions.append(kind)
            return {}, "", []

        return run


class _Patcher:
    """`monkeypatch.setattr` stand-in: patches unwind via `addCleanup`."""

    def __init__(self, case: unittest.TestCase):
        self._case = case

    def setattr(self, obj, name, value):
        patcher = mock.patch.object(obj, name, value)
        patcher.start()
        self._case.addCleanup(patcher.stop)


def _is_record_probe(argv) -> bool:
    argv = [str(a) for a in argv]
    if argv and argv[0] == "git":
        return True
    # klt_env.find_klayout_python / klayout_version: `<python> -c <klayout ...>`
    return len(argv) >= 3 and argv[1] == "-c" and "klayout" in argv[2]


def _stub_klt_pin(mod, monkeypatch):
    monkeypatch.setattr(
        mod, "require_klt", lambda: ("/nonexistent/klt", {"klt_last_verified_commit": "abc1234"})
    )
    monkeypatch.setattr(mod, "find_klayout_python", lambda: "/nonexistent/python")


def _stub_drc(mod, monkeypatch, sentinel):
    _stub_klt_pin(mod, monkeypatch)
    monkeypatch.setattr(mod, "run_cell", sentinel)


def _stub_lvs(mod, monkeypatch, sentinel):
    _stub_klt_pin(mod, monkeypatch)
    monkeypatch.setattr(mod, "run_extract", sentinel.extract("proof"))
    monkeypatch.setattr(mod, "run_block_extract", sentinel.extract("block"))
    monkeypatch.setattr(mod, "run_lvs_case", sentinel)


def _stub_report_runner(mod, monkeypatch, sentinel):
    monkeypatch.setattr(mod, "resolve_klt", lambda pin, override: ("/nonexistent/klt", {}))
    monkeypatch.setattr(mod, "run_case", sentinel)


RUNNERS = {
    "drc": ("run_drc.py", _stub_drc),
    "lvs": ("run_lvs.py", _stub_lvs),
    "erc": ("run_erc.py", _stub_report_runner),
    "power": ("run_power.py", _stub_report_runner),
}
_loaded: dict = {}


def _module(name: str):
    if name not in _loaded:
        script = RUNNERS[name][0]
        _loaded[name] = load_module(
            f"_check_guard_{name}", LAYOUT / name / script
        )
    return _loaded[name]


def _run_main(case, name, argv, tmp_path):
    """Drive `<runner> <argv>` up to its first per-case wrapper call.

    Returns `(probes, want_text, extractions)`: the record-only probes
    launched before the loop, the text mode that call was asked for, and the
    LVS extractions run before it (`[]` for the other three).
    """
    monkeypatch = _Patcher(case)
    mod = _module(name)
    sentinel = _Sentinel()
    RUNNERS[name][1](mod, monkeypatch, sentinel)
    # Keep `klt_env.toolchain_record`'s own interpreter probe hermetic too.
    monkeypatch.setattr(sys.modules["klt_env"], "find_klayout_python",
                        lambda: "/nonexistent/python")
    if name == "power":
        # Control run reserves a record slot before the loop: keep it off the repo.
        monkeypatch.setattr(mod, "reserve_record_slot",
                            lambda *a, **k: str(tmp_path))
        monkeypatch.setattr(mod, "record_id", lambda *a, **k: "test-id")

    launched: list = []

    def fake_run(argv_, *a, **k):
        launched.append([str(x) for x in argv_])
        return subprocess.CompletedProcess(argv_, 1, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(sys, "argv", [RUNNERS[name][0], *argv])
    with case.assertRaises(CaseLoopReached) as reached:
        mod.main()
    probes = [a for a in launched if _is_record_probe(a)]
    return probes, reached.exception.want_text, sentinel.extractions


class LayoutRunnerCheckGuardTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp_path = tmp.name

    def test_check_skips_record_only_probes(self):
        for name in sorted(RUNNERS):
            with self.subTest(name=name):
                probes, _, _ = _run_main(self, name, ["--check"], self.tmp_path)
                self.assertEqual(
                    probes, [],
                    f"{name} --check launched record-only probes: {probes}")

    def test_non_check_control_launches_probes(self):
        for name in sorted(RUNNERS):
            with self.subTest(name=name):
                probes, _, _ = _run_main(self, name, [], self.tmp_path)
                self.assertTrue(
                    any(p[0] == "git" for p in probes),
                    f"{name} control launched no git probe; the --check "
                    f"assertion would be vacuous: {probes}")
                if name in ("drc", "lvs"):
                    self.assertTrue(
                        any(p[1:2] == ["-c"] for p in probes),
                        f"{name} control launched no interpreter probe: {probes}")

    def test_check_asks_for_the_json_contract_alone(self):
        for name in sorted(RUNNERS):
            with self.subTest(name=name):
                _, want_text, _ = _run_main(self, name, ["--check"], self.tmp_path)
                self.assertIs(
                    want_text, False,
                    f"{name} --check asked its cases for want_text={want_text!r}; "
                    f"the courtesy text launch would not be skipped")

    def test_non_check_control_asks_for_the_courtesy_text(self):
        for name in sorted(RUNNERS):
            with self.subTest(name=name):
                _, want_text, _ = _run_main(self, name, [], self.tmp_path)
                self.assertIs(
                    want_text, True,
                    f"{name} control asked its cases for want_text={want_text!r}; "
                    f"a record would carry empty .txt artifacts")

    def test_lvs_still_runs_every_extraction_in_both_modes(self):
        """#1420 gates the `klt lvs` courtesy launch only: extraction has to
        produce and check its netlists under --check too."""
        lvs = _module("lvs")
        blocks = len(lvs.load_manifest(lvs.MANIFEST)["block_extractions"])
        self.assertTrue(blocks, "no block extractions to step over")
        for argv in (["--check"], []):
            with self.subTest(argv=argv):
                _, _, extractions = _run_main(self, "lvs", argv, self.tmp_path)
                self.assertEqual(extractions, ["proof", *["block"] * blocks])


if __name__ == "__main__":
    unittest.main()
