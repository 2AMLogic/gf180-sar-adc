#!/usr/bin/env python3
"""Where `synth_sar_ctrl.py` reads this run's `klt synthesize` artifacts from
(issue #1312).

`synthesize_artifacts()` resolves the netlist and the Yosys script that `klt
synthesize` just wrote; `synthesize_one()` copies the netlist it resolves to
`netlist/sar_ctrl.<lib>.synth.v` and records it as this run's output. The
request lives in `reports/` -- a stable directory every run reuses -- and
`reports/.klt/` is gitignored scratch nothing clears. On a worker whose `klt`
was upgraded from the flat `.klt/synthesize/` layout to the per-run
`.klt/synthesize/<run_id>/` one, a flat netlist left by the older `klt`
outlives it. Resolved flat-first, that leftover shadowed the artifact the
current run had just written: no error, no warning, and a previous run's
bytes committed under the new run's id.

Pinned here against a scratch tree that stands in for `reports/`:

- with a `run_id` in hand, the run directory wins over a populated flat layout;
- a `klt` that reports no `run_id` (every flat-writing build) is served from
  the flat layout, as before;
- the flat layout is the fallback only when the run directory holds no netlist;
- netlist and script come from one layout or the call fails -- a run directory
  that holds no script never borrows the flat layout's;
- the one call site passes the response's `run_id`, and `synthesize_one()`
  commits the run directory's bytes, not the stale flat ones.

No `klt`, no PDK needed:

    python3 -m unittest discover -s sim/tests -t sim/tests -p test_synth_sar_ctrl_artifacts.py
"""

from __future__ import annotations

import ast
import datetime as dt
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from _loadmod import load_module

REPO = Path(__file__).resolve().parents[2]
FLOW = REPO / "design" / "sar-logic" / "flow"

sys.path.insert(0, str(REPO))

from sim.harness.pdk import Pdk  # noqa: E402

synth = load_module("synth_sar_ctrl_artifacts", FLOW / "synth_sar_ctrl.py")

TOP = synth.TOP
RUN_ID = "run-deadbeef"
STALE = "// STALE netlist from a previous run"
FRESH = "// FRESH netlist from this run"
RID = "20261210-090000-abcdef12"
WHEN = dt.datetime(2026, 12, 10, 9, 0, 0, tzinfo=dt.timezone.utc)


def _netlist(marker: str) -> str:
    """A fully mapped netlist -- `assert_fully_mapped` passes it -- whose one
    instance is named after `marker`, so two of them differ in their bytes
    and not only in a comment."""
    return (
        f"module {TOP} (\n"
        "  a,\n"
        "  y\n"
        ");\n"
        f"  gf180mcu_fd_sc_mcu7t5v0__inv_1 u_{marker} (\n"
        "    .A(a),\n"
        "    .Y(y)\n"
        "  );\n"
        "endmodule\n"
    )


def _write_layout(synth_dir: Path, subdir: str | None, netlist: str, script: str) -> Path:
    """Write one layout's two artifacts under `synth_dir/[subdir]/` and
    return their directory; `subdir=None` is the flat layout."""
    out = synth_dir if subdir is None else synth_dir / subdir
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{TOP}_synth.v").write_text(netlist)
    (out / f"synth_{TOP}.ys").write_text(script)
    return out


class SynthesizeArtifactsTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.reports = Path(self._tmp.name) / "reports"
        self.reports.mkdir()
        self.req = self.reports / f"{RID}.mcu7t5v0.synthesize_request.json"
        self.req.write_text("{}\n")
        self.synth_dir = self.reports / ".klt" / "synthesize"

    def test_the_run_directory_wins_over_a_stale_flat_layout(self):
        """The issue's reproduction: both layouts populated, the flat one
        stale. Both artifacts come from `<run_id>/`."""
        _write_layout(self.synth_dir, None, STALE, "# STALE script")
        nested = _write_layout(self.synth_dir, RUN_ID, FRESH, "# FRESH script")

        netlist, script = synth.synthesize_artifacts(self.req, RUN_ID)

        self.assertEqual((netlist.parent, script.parent), (nested, nested))
        self.assertEqual((netlist.name, script.name), (f"{TOP}_synth.v", f"synth_{TOP}.ys"))
        self.assertEqual((netlist.read_text(), script.read_text()), (FRESH, "# FRESH script"))

    def test_a_klt_that_reports_no_run_id_is_served_from_the_flat_layout(self):
        flat = _write_layout(self.synth_dir, None, FRESH, "# FRESH script")

        netlist, script = synth.synthesize_artifacts(self.req)

        self.assertEqual((netlist.parent, script.parent), (flat, flat))
        self.assertEqual((netlist.read_text(), script.read_text()), (FRESH, "# FRESH script"))

    def test_falls_back_to_the_flat_layout_when_the_run_directory_holds_no_netlist(self):
        """The fallback the issue names: a `run_id` is in hand, but its
        directory holds no netlist to prefer."""
        flat = _write_layout(self.synth_dir, None, FRESH, "# FRESH script")
        (self.synth_dir / RUN_ID).mkdir()
        (self.synth_dir / RUN_ID / f"synth_{TOP}.ys").write_text("# orphaned script")

        netlist, script = synth.synthesize_artifacts(self.req, RUN_ID)

        self.assertEqual((netlist.parent, script.parent), (flat, flat))
        self.assertEqual((netlist.read_text(), script.read_text()), (FRESH, "# FRESH script"))

    def test_no_artifacts_in_either_layout_is_an_error(self):
        """Nothing to fall back to either: the call fails naming the files it
        expected, rather than returning paths that do not exist."""
        for run_id in (None, RUN_ID):
            with self.subTest(run_id=run_id), self.assertRaises(synth.SynthError) as caught:
                synth.synthesize_artifacts(self.req, run_id)
            self.assertIn(str(self.synth_dir), str(caught.exception))
            for name in (f"{TOP}_synth.v", f"synth_{TOP}.ys"):
                self.assertIn(name, str(caught.exception))

    def test_never_pairs_the_run_directories_netlist_with_the_flat_script(self):
        """The netlist picks the layout and the script must sit beside it: a
        run directory without its script is an error, not a reason to read a
        layout no `run_id` names."""
        _write_layout(self.synth_dir, None, STALE, "# STALE script")
        nested = self.synth_dir / RUN_ID
        nested.mkdir()
        (nested / f"{TOP}_synth.v").write_text(FRESH)

        with self.assertRaises(synth.SynthError) as caught:
            synth.synthesize_artifacts(self.req, RUN_ID)

        self.assertIn(str(nested / f"synth_{TOP}.ys"), str(caught.exception))
        self.assertNotIn(str(nested / f"{TOP}_synth.v"), str(caught.exception))

    def test_no_run_id_never_guesses_a_run_directory(self):
        """With no `run_id` there is nothing to prefer: a populated run
        directory is not scanned for, and the absent flat artifacts are the
        error."""
        _write_layout(self.synth_dir, RUN_ID, FRESH, "# FRESH script")

        with self.assertRaises(synth.SynthError) as caught:
            synth.synthesize_artifacts(self.req)

        self.assertIn(str(self.synth_dir / f"{TOP}_synth.v"), str(caught.exception))
        self.assertNotIn(RUN_ID, str(caught.exception))


class CallSiteTests(unittest.TestCase):
    def test_the_one_call_site_passes_the_responses_run_id(self):
        """The precedence lives in `synthesize_artifacts()` and is reached
        only through the `run_id` its caller hands over; a call that dropped
        it would read the flat layout first again, silently."""
        tree = ast.parse((FLOW / "synth_sar_ctrl.py").read_text(), filename="synth_sar_ctrl.py")
        calls = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "synthesize_artifacts"
        ]
        expected = ast.parse(
            'synthesize_artifacts(synth_req_path, synth_resp.get("run_id"))', mode="eval"
        ).body

        self.assertEqual(len(calls), 1)
        self.assertEqual(ast.dump(calls[0]), ast.dump(expected))


class SynthesizeOneTests(unittest.TestCase):
    """Where the shadowing did its harm: `synthesize_one()` copies whichever
    netlist `synthesize_artifacts()` resolves to
    `netlist/sar_ctrl.<lib>.synth.v`, the file every downstream artifact is
    pinned to. Both `klt` invocations are stood in for, so no tool runs."""

    def test_commits_the_run_directories_netlist_not_the_stale_flat_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            reports = root / "reports"
            reports.mkdir()
            _write_layout(reports / ".klt" / "synthesize", None, _netlist("stale"), "# STALE script")

            cell_library = synth.LIBRARIES[0]
            pdk = Pdk(path=root / "pdk", variant="gf180mcuD", source="GF180_PDK_PATH")
            liberty = pdk.path / "libs.ref" / cell_library / "lib" / f"{cell_library}__{synth.CORNER}.lib"
            liberty.parent.mkdir(parents=True)
            liberty.write_text("/* not read: `klt equiv` is stood in for */\n")

            def klt_synthesize(_pdk, _cell_library, req_path):
                """What a nesting `klt` does: reserve `<run_id>/` and write
                both artifacts into it."""
                _write_layout(
                    req_path.parent / ".klt" / "synthesize", RUN_ID, _netlist("fresh"), "# FRESH script"
                )
                return {"run_id": RUN_ID, "status": "ok"}

            with mock.patch.object(synth, "run_synthesize", klt_synthesize), mock.patch.object(
                synth, "run_equiv", return_value={"status": "equivalent"}
            ):
                result = synth.synthesize_one(
                    pdk,
                    cell_library,
                    RID,
                    WHEN,
                    write_record=False,
                    netlist_dir=root / "netlist",
                    reports_dir=reports,
                    records_dir=root / "records",
                )

            self.assertEqual(result["netlist_path"].read_text(), _netlist("fresh"))
            self.assertEqual((reports / f"{RID}.mcu7t5v0.synth.ys").read_text(), "# FRESH script")


if __name__ == "__main__":
    unittest.main()
