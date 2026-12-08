#!/usr/bin/env python3
"""The record `layout/lvs/run_sar_ctrl_lvs.py` writes (issue #754).

A re-qualification record names the record it replaces and, when minted under
a Spot `repo-script` job, that job; it states the klayout-tools#1063 anonymous
net-numbering caveat; and it carries neither of the two unconditional
sentences the writer used to mint into every record -- that the signoff
manifest cites nothing from this flow (false since #559: 4.digital and
11.digital cite `gatelevel.lvs.json`) and that the STA records describe
pre-repair geometry (false since the committed DEF was re-timed).

No `klt`, no PDK, no klayout: `klt_identity` and the git reads are patched.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from _loadmod import load_module  # noqa: E402

REPO = HERE.parents[1]
mod = load_module("sar_ctrl_record_under_test", REPO / "layout/lvs/run_sar_ctrl_lvs.py")

IDENT = {"klt_version": "0.9.0", "package_version": "0.9.0", "git_commit": "feedface"}
COUNTS = {"devices": {"layout": 3, "reference": 3, "matched": 3},
          "nets": {"layout": 2, "reference": 2, "matched": 2},
          "pins": {"layout": 1, "reference": 1, "matched": 1}}


def _compare(status: str, power: str | None = None) -> dict:
    rep = {
        "status": status,
        "mismatch_count": 0 if status == "match" else 4,
        "category_counts": {},
        "counts": dict(COUNTS),
        "mismatches": [],
        "environment": {"engine_version": "0.30.13"},
        "engine": "klayout",
    }
    if power is not None:
        rep["power_connectivity"] = {"status": power, "findings": []}
    return rep


def _extract(vdd: int, vss: int) -> dict:
    return {
        "device_count": vdd + vss,
        "device_counts": {"nfet": vdd, "pfet": vss},
        "net_count": 2,
        "pin_count": 2,
        "provenance": {"deck": {"content_hash": "sha256:deck"}},
        "nets": [{"name": "VDD", "pin": True, "device_count": vdd},
                 {"name": "VSS", "pin": True, "device_count": vss}],
    }


def _res(wd: Path) -> tuple[dict, Path]:
    pdk_spice = wd / "cells.spice"
    pdk_spice.write_text("* cells\n")
    for name in ("sar_ctrl.extract.spice", "sar_ctrl.golden.spice"):
        (wd / name).write_text(f"* {name}\n")
    res = {
        "klt": "klt",
        "pdk": {"variant": "gf180mcuD", "version": "open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"},
        "pdk_spice": str(pdk_spice),
        "golden_facts": {"instances": 3, "golden_ports": 3, "verilog_ports": 1, "cell_counts": {},
                         "open_output_pins": []},
        "extract": _extract(3, 2),
        "committed": _compare("match"),
        "gatelevel": _compare("match", "match"),
        "negctrl_supply": _compare("mismatch"),
        "negctrl_supply_desc": {"removed": 2, "x_um": [20.0, 160.0]},
        "negctrl_supply_extract": _extract(1, 1),
        "negctrl_supply_gatelevel": _compare("mismatch", "mismatch"),
        "negctrl_wire": _compare("mismatch"),
        "negctrl_wire_desc": "wire",
        "negctrl_width": _compare("mismatch"),
        "negctrl_width_desc": "width",
    }
    return res, pdk_spice


class SarCtrlRecordTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.records = Path(self.tmp.name) / "records"
        self.wd = Path(self.tmp.name) / "wd"
        self.wd.mkdir()
        self.res, self.pdk_spice = _res(self.wd)
        self.rec_id = "20261208-030000-abcdef12"
        stubs = (
            patch.object(mod, "RECORDS_DIR", str(self.records)),
            patch.object(mod.klt_env, "klt_identity", return_value=IDENT),
            patch.object(mod.klt_env, "sha256", side_effect=lambda path: "sha256:" + Path(path).name),
        )
        for stub in stubs:
            stub.start()
            self.addCleanup(stub.stop)

    def render(self, supersedes: str = "", env: dict | None = None) -> str:
        environment = dict(os.environ)
        environment.pop("EDA_JOB_ID", None)
        environment.update(env or {})
        with patch.dict(os.environ, environment, clear=True):
            path = mod.write_record(self.res, self.rec_id, str(self.wd), False, "754", supersedes=supersedes)
        text = Path(path).read_text()
        Path(path).unlink()  # the slot is append-only; a second render in one test needs it free
        return text

    def test_supersedes_line_names_the_record_replaced(self):
        with self.subTest(given="20261015-222058-0a0ab20b"):
            text = self.render(supersedes="20261015-222058-0a0ab20b")
            self.assertIn("- **Supersedes**: `20261015-222058-0a0ab20b`\n", text)
            lines = text.splitlines()
            self.assertEqual(lines[2], "- **Verdict (committed GDS vs golden)**: **`match`** -- 0 entries "
                             "`{}` (all severity warning when `match`). Transistor-level compare of the "
                             "actual GDS, no netlist edits. Signoff status: see \"What this does and does "
                             "not establish\".")
            self.assertEqual(lines[3], "- **Supersedes**: `20261015-222058-0a0ab20b`")
        with self.subTest(given=""):
            self.assertNotIn("Supersedes", self.render())

    def test_fleet_job_is_named_only_under_a_repo_script_job(self):
        env = {"EDA_JOB_ID": "rs-20261208T030000Z-s00", "RS_COMMIT": "c0ffee",
               "RS_SRC_SHA256": "ab" * 32}
        text = self.render(env=env)
        self.assertIn("  - fleet job `rs-20261208T030000Z-s00`", text)
        self.assertIn(f"tarball sha256 `{'ab' * 32}`, cut from commit `c0ffee`", text)
        self.assertNotIn("fleet job", self.render())

    def test_states_the_1063_caveat_as_a_documented_non_guarantee(self):
        text = self.render()
        self.assertIn("2AMLogic/klayout-tools#1063", text)
        self.assertIn("closed by klayout-tools#1072, a documentation-only change", text)
        self.assertIn("no build -- the one above included -- repairs it", text)
        self.assertIn("pairs nets and devices by connectivity, never by label", text)

    def test_the_two_stale_sentences_are_gone(self):
        text = self.render()
        self.assertNotIn("stay uncited", text)
        self.assertNotIn("PRE-repair geometry", text)
        self.assertIn("Which reports each tier item cites is", text)
        self.assertIn("`signoff/gf180-sar-adc.manifest.json`'s to say, not this record's", text)

    def test_the_request_binds_the_5v_wrappers_klt_0_9_0_does_not_know(self):
        """klt 0.9.0 (the heavy image) refuses `nfet_05v0`/`pfet_05v0` as
        unknown devices for the `gf180mcu` deck; its own remedy is an
        explicit `reference.device_map`, whose bare-string shape is the
        4-terminal MOS `l`/`w` binding."""
        req = mod.lvs_request("sar_ctrl.extract.spice", "sar_ctrl.golden.spice")
        self.assertEqual(req["reference"]["device_map"], {"nfet_05v0": "nfet", "pfet_05v0": "pfet"})
        self.assertEqual(req["reference"]["form"], "subckt-call")
        self.assertEqual(req["reference"]["deck"], "gf180mcu")
        req["reference"]["device_map"]["nfet_05v0"] = "pfet"
        self.assertEqual(mod.REFERENCE_DEVICE_MAP["nfet_05v0"], "nfet")
        text = self.render()
        self.assertIn('- Reference `device_map`: {"nfet_05v0": "nfet", "pfet_05v0": "pfet"}', text)
        self.assertIn("klayout-tools#9070", text)


if __name__ == "__main__":
    unittest.main()
