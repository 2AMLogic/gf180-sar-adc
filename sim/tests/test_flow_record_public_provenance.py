#!/usr/bin/env python3
"""Record tests for the public-provenance rule in the `design/sar-logic/`
writers (issue #1255).

`sim/README.md` "Environment provenance": a record identifies the
environment and never the author or the machine. The flow drivers rendered
`Pdk.source`, which spells a search-root hit `search_root:<root>` -- and the
root is machine-local configuration (`sim/pdk.local.json` may name a home
directory). A record carries `Pdk.discovery`, the mechanism alone, in its
Markdown and, for `--spef` mode, in the committed audit JSON.

Every render here finds the PDK under one distinctive local search root: it
must not reach the output, while the variant, the open_pdks revision and the
discovery mechanism (`VIA`) a reader needs must. `pnr_sar_ctrl.py` needs the pip `klayout` package and is
skipped where it is absent; the source-level net in
`NoRecordWriterReadsTheMachineTests` covers it there, and every writer added
later. No `klt`, no OpenROAD, no PDK needed:

    python3 -m unittest discover -s sim/tests -t sim/tests
"""

from __future__ import annotations

import ast
import datetime
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from _loadmod import load_module

REPO = Path(__file__).resolve().parents[2]
FLOW = REPO / "design" / "sar-logic" / "flow"
TB = REPO / "design" / "sar-logic" / "tb"
PARASITICS = REPO / "layout" / "adc-top" / "parasitics"
REPORTS = FLOW / "sar_ctrl" / "reports"

sys.path.insert(0, str(REPO / "sim"))
sys.path.insert(0, str(FLOW))

from harness.pdk import Pdk  # noqa: E402
import flow_env  # noqa: E402
import sta_postroute_spef_record  # noqa: E402

SYN_LOGIN = "synth_login_1255"
SYN_ROOT = f"/home/{SYN_LOGIN}/pdks"
VARIANT = "gf180mcuD"
OPEN_PDKS = "open_pdks-unit-test-1255"
KLT_V = "9.9.9.dev1+gfeedface"
RID = "20261204-090000-abcdef12"
SHA = "c0ffee0000000000000000000000000000000000"
WHEN = datetime.datetime(2026, 12, 4, 9, 0, 0, tzinfo=datetime.timezone.utc)
AUDIT_JSON = REPORTS / "20261104-212437-9cde5a64.mcu7t5v0.sta_postroute_spef.audit.json"


class _Pdk(Pdk):
    """The harness `Pdk` with its real `discovery`; `version` is fixed because
    no install sits under the distinctive root."""

    @property
    def version(self) -> str:
        return OPEN_PDKS


def _pdk(source=f"search_root:{SYN_ROOT}") -> _Pdk:
    return _Pdk(path=Path(SYN_ROOT) / VARIANT, variant=VARIANT, source=source)


def _corners(stage_fields: dict) -> dict[str, dict]:
    responses = {}
    for index, (corner, _desc) in enumerate(flow_env.CORNERS):
        responses[corner] = {
            "worst_slack_ns": 1.5 + index / 10,
            "total_negative_slack_ns": 0.0,
            "setup_violation_count": 0,
            "hold_violation_count": 0,
            "fmax_mhz": 70.0 + index,
            "estimated_power_mw": 1.0,
            **stage_fields,
        }
    return responses


VIA = {
    "synth": f"variant `{VARIANT}`, open_pdks `{OPEN_PDKS}` (via search_root)",
    "flow": f"open_pdks `{OPEN_PDKS}` (via search_root)",
    "sdf": "(via search_root)",
    "spef": f"PDK `{VARIANT}`, open_pdks `{OPEN_PDKS}` (via search_root)",
    "gate": f"(open_pdks `{OPEN_PDKS}`, resolved via `search_root`;",
}


def assert_names_no_machine(test: unittest.TestCase, text: str, writer: str) -> None:
    test.assertNotIn(SYN_ROOT, text)
    test.assertNotIn(SYN_LOGIN, text)
    test.assertIn(VARIANT, text)
    test.assertIn(OPEN_PDKS, text)
    test.assertIn(VIA[writer], text)


def _load(name: str, path: Path):
    sys.path.insert(0, str(path.parent))
    return load_module(f"{name}_public_provenance", path)


synth = _load("synth_sar_ctrl", FLOW / "synth_sar_ctrl.py")
sta = _load("sta_sar_ctrl", FLOW / "sta_sar_ctrl.py")
post = _load("sta_sar_ctrl_postroute", FLOW / "sta_sar_ctrl_postroute.py")
sdf = _load("sdf_sar_ctrl", FLOW / "sdf_sar_ctrl.py")
spef = _load("sta_postroute_spef", FLOW / "sta_postroute_spef.py")
gate = _load("run_functional_gate", TB / "run_functional_gate.py")


class SynthRecordTests(unittest.TestCase):
    def test_pdk_is_found_by_mechanism_never_by_root(self):
        text = synth.render_record(
            rid=RID,
            when=WHEN,
            cell_library=flow_env.CELL_LIBRARY,
            pdk=_pdk(),
            liberty=_pdk().path / "libs.ref" / flow_env.CELL_LIBRARY / "lib" / "x.lib",
            klt_v=KLT_V,
            yosys_v="Yosys 0.5.x",
            synth_resp={"engine_version": "0.5.x"},
            counts={"mux2_1": 3, "dfrbp_1": 2},
            equiv_resp={"status": "equivalent"},
            dirty=False,
            netlist_rel="n.v",
            ys_rel="s.ys",
            synth_req_rel="q.json",
            equiv_req_rel="e.json",
        )
        assert_names_no_machine(self, text, "synth")


def _has_real_klayout() -> bool:
    """Whether ``klayout.db`` is the pip package and not the empty
    placeholder another test may have installed for a klayout-less runner."""
    try:
        import klayout.db as kdb
    except ImportError:
        return False
    return hasattr(kdb, "Layout")


class PnrRecordTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not _has_real_klayout():
            raise unittest.SkipTest("pnr_sar_ctrl.py needs the pip klayout package")
        try:
            cls.pnr = _load("pnr_sar_ctrl", FLOW / "pnr_sar_ctrl.py")
        except AttributeError as exc:
            raise unittest.SkipTest(
                f"another test's stand-in is registered for gen_adc_top: {exc!r}"
            ) from exc

    def test_pdk_is_found_by_mechanism_never_by_root(self):
        response = {"die_area_um2": 6400.0, "core_area_um2": 6400.0, "utilization_pct": 50.0}
        footprint = {"ring_area_um2": 8000.0, "core_w_um": 80.0, "core_h_um": 80.0, "core_area_um2": 6400.0}
        text = self.pnr.render_record(
            rid=RID,
            when=WHEN,
            pdk=_pdk(),
            klt_v=KLT_V,
            openroad_v="OpenROAD v2",
            footprint=footprint,
            response=response,
            drc={"status": "pass", "violation_count": 0},
            dirty=False,
            req_rel="r.json",
            resp_rel="p.json",
            drc_rel="d.json",
            gds_rel="s.gds",
            def_rel="s.def",
            verilog_rel="s.v",
        )
        assert_names_no_machine(self, text, "flow")

    def test_the_request_sets_the_tap_pitch(self):
        """Issue #1305: `power.tapcell.distance_um` is the deck's own 5 V / 6 V
        reach (DRM DF.13 / DF.14), so a `request.power` run on this library
        never again falls back to ORFS's 100 um."""
        footprint = {"ring_area_um2": 8000.0, "core_w_um": 80.0, "core_h_um": 80.0, "core_area_um2": 6400.0}
        with tempfile.TemporaryDirectory() as tmp:
            request = self.pnr.build_request(_pdk(), footprint, Path(tmp) / "req.json")
            written = json.loads((Path(tmp) / "req.json").read_text())
        self.assertEqual(request["power"]["tapcell"], {"distance_um": 15})
        self.assertEqual(request["power"]["tapcell"]["distance_um"], flow_env.TAPCELL_PITCH_UM)
        self.assertEqual(written["power"]["tapcell"], {"distance_um": 15})

    def test_latch_up_line_reads_counts_from_the_deck_never_the_pitch(self):
        """The record's bullet carries the response's own echo of the pitch
        and tap count and the deck's own marker counts; a deck that did not
        evaluate a rule reads NOT MET, as markers do."""
        response = {"power": {"tapcell_distance_um": 15.0, "tapcell_master": "gf180mcu_fd_sc_mcu7t5v0__filltie",
                              "placed": {"evidence": "def", "tapcells": {"gf180mcu_fd_sc_mcu7t5v0__filltie": 138}}}}
        drc = {"rule_counts": {}, "coverage": {"checked": list(flow_env.TAP_DISTANCE_RULES)},
               "provenance": {"klt_version": "0.9.0", "deck": {"content_hash": "sha256:deck"},
                              "input": {"content_hash": "sha256:gds"}}}
        text = self.pnr.latch_up_line(response, drc)
        self.assertIn("`power.tapcell_distance_um` = 15.0", text)
        self.assertIn('`filltie`: 138 {"gf180mcu_fd_sc_mcu7t5v0__filltie": 138}', text)
        self.assertIn("`comp.tap_distance.nwell.mv.1` = 0, `comp.tap_distance.psub.mv.1` = 0 -- **met**", text)
        self.assertIn("`sha256:gds`", text)
        self.assertIn("klt `0.9.0`", text)
        # klt 0.9.0 (the heavy image) reports a plain count.
        counted = dict(response, power={**response["power"], "placed": {"evidence": "def", "tapcells": 78}})
        self.assertIn("placed `filltie`: 78 (tapcell master", self.pnr.latch_up_line(counted, drc))
        old = self.pnr.latch_up_line({}, {"rule_counts": {"nplus.space.pcomp.1": 104}})
        self.assertIn("= None, `comp.tap_distance.psub.mv.1` = None -- **NOT MET**", old)
        self.assertIn("`power.tapcell_distance_um` = unknown", old)
        self.assertIn("`filltie`: unknown", old)
        self.assertIn("a rule was not evaluated by this deck", old)
        marked = self.pnr.latch_up_line(
            {}, {"rule_counts": {"comp.tap_distance.nwell.mv.1": 183, "comp.tap_distance.psub.mv.1": 182},
                 "coverage": {"checked": list(flow_env.TAP_DISTANCE_RULES)}})
        self.assertIn("`comp.tap_distance.nwell.mv.1` = 183", marked)
        self.assertIn("markers remain on the routed stream", marked)

    def test_tap_distance_line_quotes_each_measurement(self):
        """The per-point bullet names each check's status and measured maximum
        as the tool reported them, and the stream both read; no run says so."""
        measurement = {"method": "minkowski_inscribed_polygon", "measured_max_distance_um": 7.0365,
                       "lower_bound_um": 7.0265, "error_bound_um": 0.00997}
        checks = [
            ("nwell", {"status": "pass", "violation_count": 0, "max_distance_um": 15.0,
                       "input_hash": "sha256:gds", "measurement": measurement}),
            ("psub", {"status": "fail", "violation_count": 20, "max_distance_um": 15.0,
                      "input_hash": "sha256:gds", "measurement": {**measurement, "measured_max_distance_um": 16.5}}),
        ]
        text = self.pnr.tap_distance_line(checks, "20261208-205514-abcdef12")
        self.assertIn("`nwell` pass (0 point(s) beyond 15.0 um), max 7.0365 um", text)
        self.assertIn("`psub` fail (20 point(s) beyond 15.0 um), max 16.5 um", text)
        self.assertIn("on `sha256:gds`, the same stream `klt drc` read", text)
        self.assertIn("Responses: `20261208-205514-abcdef12.mcu7t5v0.tap_distance_nwell.json` / "
                      "`20261208-205514-abcdef12.mcu7t5v0.tap_distance_psub.json`.", text)
        self.assertIn("not measured in this run", self.pnr.tap_distance_line(None))
        self.assertEqual(
            [name for name, *_ in self.pnr.TAP_DISTANCE_CHECKS], ["nwell", "psub"])
        self.assertEqual(self.pnr.TAP_DISTANCE_CHECKS[0][1:], (
            ("--subject", "22/0 & 21/0"), ("--taps", "32/0 & 21/0"), ("--island", "21/0")))
        self.assertEqual(self.pnr.TAP_DISTANCE_CHECKS[1][1:], (
            ("--subject", "22/0 - 21/0"), ("--taps", "31/0 - 21/0"), ()))


class StaRecordTests(unittest.TestCase):
    def test_pre_route_record(self):
        responses = _corners({"stage_reached": sta.TARGET_STAGE, "wirelength_um": 100.0})
        results = [sta.CornerResult(corner, desc, responses[corner]) for corner, desc in flow_env.CORNERS]
        text = sta.render_record(
            rid=RID, when=WHEN, pdk=_pdk(), klt_v=KLT_V, results=results, dirty=False, sha=SHA,
            friction_issue="2AMLogic/klayout-tools#0000",
        )
        assert_names_no_machine(self, text, "flow")

    def test_post_route_record(self):
        responses = _corners({"worst_hold_slack_ns": 0.1, "total_negative_hold_slack_ns": 0.0})
        results = [
            post.CornerResult(corner, desc, responses[corner]) for corner, desc in flow_env.CORNERS
        ]
        text = post.render_record(
            rid=RID, when=WHEN, pdk=_pdk(), klt_v=KLT_V, results=results, dirty=False, sha=SHA
        )
        assert_names_no_machine(self, text, "flow")

    def test_post_route_multicorner_record(self):
        entries = [
            {"corner": corner, "timing_status": "constrained", "worst_slack_ns": 1.5,
             "worst_hold_slack_ns": 0.1, "setup_violation_count": 0, "hold_violation_count": 0}
            for corner, _ in flow_env.CORNERS
        ]
        response = {"corners": entries, "engine": "openroad", "engine_version": "v2", "clock_mode": "ideal"}
        text = post.render_multicorner_record(
            rid=RID, when=WHEN, pdk=_pdk(), klt_v=KLT_V, response=response, dirty=False, sha=SHA
        )
        assert_names_no_machine(self, text, "flow")

    def test_env_selectors_render_verbatim(self):
        for source in ("GF180_PDK_PATH", "PDK_ROOT"):
            with self.subTest(source=source):
                responses = _corners({"worst_hold_slack_ns": 0.1, "total_negative_hold_slack_ns": 0.0})
                results = [post.CornerResult(c, d, responses[c]) for c, d in flow_env.CORNERS]
                text = post.render_record(
                    rid=RID, when=WHEN, pdk=_pdk(source), klt_v=KLT_V, results=results, dirty=False, sha=SHA
                )
                self.assertIn(f"(via {source})", text)


class SdfRecordTests(unittest.TestCase):
    def test_pdk_is_found_by_mechanism_never_by_root(self):
        entries = [
            {"corner": corner, "timing_status": "constrained", "worst_slack_ns": 1.5,
             "worst_hold_slack_ns": 0.1, "fmax_mhz": 70.0,
             "spef_annotation": {"annotation_complete": True},
             "sdf": {"content_hash": "sha256:" + "ab" * 32}}
            for corner, _ in flow_env.CORNERS
        ]
        response = {"corners": entries, "engine": "openroad", "engine_version": "v2"}
        text = sdf.render_record(
            rid=RID, when=WHEN, pdk=_pdk(), klt_v=KLT_V, response=response,
            sdfs=[(e["corner"], f"{e['corner']}.sdf") for e in entries], dirty=False, sha=SHA,
        )
        assert_names_no_machine(self, text, "sdf")


class SpefEvidenceTests(unittest.TestCase):
    """`--spef` mode writes its toolchain into the committed audit JSON, and
    `sta_postroute_spef_record.render` prints that JSON's `pdk.source`. The
    renders start from the committed `AUDIT_JSON` with its `toolchain`
    replaced."""

    EXT = {"provenance": {"klayout_version": "0.30.13", "deck": {"name": "gf180mcu"}}}

    def _toolchain(self, pdk) -> dict:
        with mock.patch.object(spef, "klt_version", return_value=KLT_V):
            return spef.record_toolchain(pdk, self.EXT, "OpenROAD v2")

    def test_the_json_names_the_pdk_by_mechanism_never_by_root(self):
        toolchain = self._toolchain(_pdk())
        self.assertEqual(
            toolchain["pdk"], {"variant": VARIANT, "open_pdks": OPEN_PDKS, "source": "search_root"}
        )
        dumped = json.dumps(toolchain)
        self.assertNotIn(SYN_ROOT, dumped)
        self.assertNotIn(SYN_LOGIN, dumped)
        self.assertEqual(
            {k: toolchain[k] for k in ("klt", "klayout", "openroad", "extract_deck")},
            {"klt": KLT_V, "klayout": "0.30.13", "openroad": "OpenROAD v2",
             "extract_deck": {"name": "gf180mcu"}},
        )

    def test_env_selectors_are_written_verbatim(self):
        for source in ("GF180_PDK_PATH", "PDK_ROOT"):
            with self.subTest(source=source):
                self.assertEqual(self._toolchain(_pdk(source))["pdk"]["source"], source)

    def test_the_record_rendered_from_the_json_names_no_root(self):
        ev = json.loads(AUDIT_JSON.read_text())
        ev["toolchain"] = self._toolchain(_pdk())
        text = sta_postroute_spef_record.render(ev, WHEN)
        assert_names_no_machine(self, text, "spef")


class FunctionalGateRecordTests(unittest.TestCase):
    def test_pdk_is_found_by_mechanism_never_by_root(self):
        corners = [
            (corner, {}, Path(f"{corner}.sdf"), True, []) for corner, _ in flow_env.CORNERS
        ]
        text = gate.render_record(
            rid=RID, when=WHEN, pdk=_pdk(), klt_v=KLT_V, corners=corners, dirty=False, sha=SHA,
            sta_rid=RID,
        )
        assert_names_no_machine(self, text, "gate")


def builds_a_record(name: str) -> bool:
    return name.startswith("render") or "record" in name or name == "run_spef_mode"


class _MachineIdentifierReader(ast.NodeVisitor):
    """The reads a record must never make: `platform.platform()` anywhere, and
    inside a function that builds a record, `pdk.source` and `pdk["root"]`."""

    def __init__(self) -> None:
        self.depth = 0
        self.findings: list[str] = []

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        inside = builds_a_record(node.name)
        self.depth += inside
        self.generic_visit(node)
        self.depth -= inside

    def visit_Call(self, node: ast.Call) -> None:
        func = node.func
        if (
            isinstance(func, ast.Attribute)
            and func.attr == "platform"
            and isinstance(func.value, ast.Name)
            and func.value.id == "platform"
        ):
            self.findings.append("platform.platform()")
        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if (
            self.depth
            and node.attr == "source"
            and isinstance(node.value, ast.Name)
            and node.value.id == "pdk"
        ):
            self.findings.append("pdk.source")
        self.generic_visit(node)

    def visit_Subscript(self, node: ast.Subscript) -> None:
        if (
            self.depth
            and isinstance(node.value, ast.Name)
            and node.value.id == "pdk"
            and isinstance(node.slice, ast.Constant)
            and node.slice.value == "root"
        ):
            self.findings.append('pdk["root"]')
        self.generic_visit(node)


def machine_identifier_reads(source: str) -> list[str]:
    reader = _MachineIdentifierReader()
    reader.visit(ast.parse(source))
    return reader.findings


class MachineIdentifierReaderTests(unittest.TestCase):
    """Pin the net against both measured shapes: the reads the writers made
    before #1255 are flagged, and the legitimate ones are not."""

    def test_flags_the_reads_a_record_must_not_make(self):
        for source, finding in (
            ("def render_record(pdk):\n    return f'(via {pdk.source})'\n", "pdk.source"),
            ("def render_record(pdk):\n    return f'--pdk-root {pdk[\"root\"]}'\n", 'pdk["root"]'),
            ("def _record_lines(pdk):\n    return platform.platform()\n", "platform.platform()"),
            ("def main():\n    return platform.platform()\n", "platform.platform()"),
            ("def run_spef_mode(pdk):\n    return {'source': pdk.source}\n", "pdk.source"),
            (
                "def render_record(pdk):\n    def line():\n        return pdk.source\n"
                "    return line()\n",
                "pdk.source",
            ),
        ):
            with self.subTest(source=source):
                self.assertEqual(machine_identifier_reads(source), [finding])

    def test_does_not_flag_what_a_record_may_read(self):
        for source in (
            "def render_record(pdk):\n    return f'(via {pdk.discovery})'\n",
            "def render_record(pdk):\n    return pdk['variant']\n",
            "def render_record(response):\n    return response['source']\n",
            "def check_env(pdk):\n    print(pdk.source)\n",
            "def run_spef_mode(pdk):\n    return record_toolchain(pdk)\n",
        ):
            with self.subTest(source=source):
                self.assertEqual(machine_identifier_reads(source), [])


class NoRecordWriterReadsTheMachineTests(unittest.TestCase):
    """Every writer outside `sim/harness` that mints an append-only record
    under `design/sar-logic/` or `layout/adc-top/parasitics/`: the render
    tests above exercise the ones CI can import; this net holds all of them,
    `pnr_sar_ctrl.py` on a `klayout`-less runner included."""

    WRITERS = tuple(
        sorted(
            [*PARASITICS.glob("*.py"), *FLOW.glob("*.py"), *TB.glob("*.py")],
            key=lambda path: str(path.relative_to(REPO)),
        )
    )

    def test_the_net_covers_every_writer_the_issue_named(self):
        names = {path.relative_to(REPO).as_posix() for path in self.WRITERS}
        for named in (
            "layout/adc-top/parasitics/run_extract_parasitics.py",
            "design/sar-logic/flow/sta_sar_ctrl.py",
            "design/sar-logic/flow/synth_sar_ctrl.py",
            "design/sar-logic/flow/pnr_sar_ctrl.py",
            "design/sar-logic/flow/sta_sar_ctrl_postroute.py",
            "design/sar-logic/flow/sdf_sar_ctrl.py",
            "design/sar-logic/flow/sta_postroute_spef.py",
            "design/sar-logic/tb/run_functional_gate.py",
        ):
            self.assertIn(named, names)

    def test_no_writer_reads_a_machine_identifier_into_a_record(self):
        for path in self.WRITERS:
            with self.subTest(writer=path.relative_to(REPO).as_posix()):
                findings = machine_identifier_reads(path.read_text(encoding="utf-8"))
                self.assertEqual(findings, [])


if __name__ == "__main__":
    unittest.main()
