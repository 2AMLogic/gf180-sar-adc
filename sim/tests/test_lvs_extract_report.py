"""Issue #1265: the `*.extract.json` reports `layout/lvs/run_lvs.py` mints
must link files a reader of the archived record can still open.

Why this test exists: the runner extracts every cell into a scratch
directory that is deleted before the record is written, and `write_record`
then copied the extractor's JSON verbatim. `klt` reports `netlist_path` as
that deleted scratch path and `file` as this run's checkout location of
the GDS, so every committed `layout/lvs/reports/*/*.extract.json` named a
home directory and a netlist that no longer existed. `write_record` now
publishes a copy whose `file` is relative to the repository root and whose
`netlist_path` names the sibling `<name>.extract.spice` -- for the proof
cell and for every block-level extraction, whatever shape `klt` reported
the two paths in.

The end-to-end test drives `main()` against a fixture repository, so the
real scratch directory is created and removed exactly as in a run, and
resolves both published fields once it is gone. The fake `klt` reports
`file` the three ways the runner has seen -- an absolute string, the raw
path given (which only differs from an absolute one when the runner hands
`klt` a relative path, so that shape hands it one), and a `{path, scope}`
object on newer builds (issue #1262) -- and `netlist_path` as the
resolved absolute output path, per the documented JSON contract.

Nothing here runs `klt`, needs the PDK, or imports `klayout`: the module's
directory constants are pointed at a temporary fixture and
`subprocess.run` is replaced by the fake. Stdlib only.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
LAYOUT = REPO / "layout"
sys.path.insert(0, str(HERE))

from _loadmod import load_module  # noqa: E402

# run_lvs does `from klt_env import ...` / `import toolchain_pin`; both live in layout/.
if str(LAYOUT) not in sys.path:
    sys.path.insert(0, str(LAYOUT))

mod = load_module("run_lvs_published_paths_under_test", LAYOUT / "lvs" / "run_lvs.py")

KLT = "/bin/klt"
DECK = "gf180mcu"
REC_ID = "20261204-120000-feedface"
PATH_FIELDS = ("file", "netlist_path")

# One cell per writer in `write_record`: the manifest's `extract` entry, the
# proof cell, whose files sit in lvs/cells/; and one `block_extractions[]`
# entry whose manifest paths reach into ../adc-top/, as the committed ones do.
CELLS = {
    "lvs_unit": {
        "home": "lvs",
        "gds": "lvs_unit.gds",
        "netlist": "lvs_unit.spice",
        "published_file": "layout/lvs/cells/lvs_unit.gds",
        "netlist_text": "* proof-cell netlist\n.subckt LVS_UNIT D G S\n.ends\n",
    },
    "adc_drv": {
        "home": "adc-top",
        "gds": "../../adc-top/cells/adc_drv.gds",
        "netlist": "../../adc-top/cells/adc_drv.spice",
        "published_file": "layout/adc-top/cells/adc_drv.gds",
        "netlist_text": "* block netlist\n.subckt ADC_DRV D VIN VIP VON VSUBS\n.ends\n",
    },
}

SCALARS = ("top", "dbu_um", "device_count", "net_count", "pin_count", "device_counts")

# What the fake `klt` reports for either cell, before the two path fields.
REPORT = {
    "status": "extracted",
    "top": "LVS_UNIT",
    "dbu_um": 0.001,
    "device_count": 1,
    "net_count": 3,
    "pin_count": 3,
    "device_counts": {"nfet": 1},
    "devices": [{"name": "M1", "model": "nfet", "nets": ["D", "G", "S"]}],
    "nets": [{"name": "D", "pin": True}, {"name": "G", "pin": True}, {"name": "S", "pin": True}],
    "warnings": [],
    "device_classes": ["nfet", "pfet"],
}

KLT_FILE_SHAPES = ("absolute", "raw-given-path", "path-scope-object")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _strings(value):
    """Every string in a decoded JSON document, at any depth."""
    if isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)
    elif isinstance(value, str):
        yield value


def _fixture(root: Path, klt_file_shape: str) -> dict:
    """A miniature `layout/` tree -- one proof cell, one block cell, and a
    manifest pinning their hashes -- plus the fake `klt` answering the
    runner's extracts.

    `raw-given-path` also hands the runner a cwd-relative `CELLS_DIR`: the
    runner builds every path it gives `klt` from that directory, so that is
    the one way a run makes the raw path given differ from an absolute one.
    """
    cells = root / "layout" / "lvs" / "cells"
    gds: dict[str, Path] = {}
    for name, cell in CELLS.items():
        home = root / "layout" / cell["home"] / "cells"
        home.mkdir(parents=True, exist_ok=True)
        (home / f"{name}.gds").write_bytes(f"FAKE GDS {name}\n".encode("utf-8"))
        (home / f"{name}.spice").write_bytes(cell["netlist_text"].encode("utf-8"))
        gds[name] = home / f"{name}.gds"
    proof, block = CELLS["lvs_unit"], CELLS["adc_drv"]
    manifest = {
        "deck": DECK,
        "extract": {
            "name": "lvs_unit",
            "gds": proof["gds"],
            "netlist": proof["netlist"],
            "sha256": _sha256(gds["lvs_unit"]),
            "expect": {
                field: REPORT[field]
                for field in (*SCALARS, "devices", "nets", "device_classes")
            },
        },
        "block_extractions": [
            {
                "name": "adc_drv",
                "gds": block["gds"],
                "netlist": block["netlist"],
                "sha256": _sha256(gds["adc_drv"]),
                "netlist_sha256": _sha256(gds["adc_drv"].with_suffix(".spice")),
                "expect": {**{field: REPORT[field] for field in SCALARS}, "warnings": []},
            }
        ],
        "lvs_cases": [],
    }
    manifest_path = cells / "cells.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    scratch_dirs: list[str] = []
    real_run = subprocess.run

    def fake_run(cmd, *args, **kwargs):
        if list(cmd)[:2] != [KLT, "extract"]:
            return real_run(cmd, *args, **kwargs)
        gds_arg = cmd[2]
        scratch = cmd[cmd.index("-o") + 1]
        Path(scratch).write_text(
            CELLS[Path(gds_arg).stem]["netlist_text"], encoding="utf-8"
        )
        scratch_dirs.append(os.path.dirname(scratch))
        if klt_file_shape == "absolute":
            reported_file = os.path.abspath(gds_arg)
        elif klt_file_shape == "raw-given-path":
            reported_file = gds_arg
        else:
            reported_file = {"path": os.path.relpath(gds_arg, root), "scope": "repo"}
        report = {
            **REPORT,
            "file": reported_file,
            "netlist_path": os.path.abspath(scratch),
        }
        return subprocess.CompletedProcess(cmd, 0, json.dumps(report), "")

    return {
        "repo_root": root,
        "gds": gds,
        "scratch_dirs": scratch_dirs,
        "fake_run": fake_run,
        "manifest_path": manifest_path,
        "reports_dir": root / "layout" / "lvs" / "reports",
        "records_dir": root / "layout" / "lvs" / "records",
        "cells_dir": os.path.relpath(cells) if klt_file_shape == "raw-given-path" else str(cells),
    }


class PublishedExtractReportTest(unittest.TestCase):
    def test_every_writer_publishes_paths_that_outlive_the_staging_directory(self):
        for klt_file_shape in KLT_FILE_SHAPES:
            with (
                self.subTest(klt_file_shape=klt_file_shape),
                tempfile.TemporaryDirectory() as td,
            ):
                self._assert_published_paths_resolve(Path(td), klt_file_shape)

    def _assert_published_paths_resolve(self, root: Path, klt_file_shape: str) -> None:
        fx = _fixture(root, klt_file_shape)
        pin = {"klt_required_commands": []}
        with (
            mock.patch.multiple(
                mod,
                HERE=str(root / "layout" / "lvs"),
                CELLS_DIR=fx["cells_dir"],
                MANIFEST=str(fx["manifest_path"]),
                REPORTS_DIR=str(fx["reports_dir"]),
                RECORDS_DIR=str(fx["records_dir"]),
                REPO_ROOT=str(root),
            ),
            mock.patch.object(mod, "require_klt", return_value=(KLT, pin)),
            mock.patch.object(mod, "klt_version", return_value="klt 0.6.0"),
            mock.patch.object(
                mod, "toolchain_record", return_value={"klt_version": "klt 0.6.0"}
            ),
            mock.patch.object(mod, "record_id", return_value=REC_ID),
            mock.patch.object(mod.subprocess, "run", side_effect=fx["fake_run"]),
            mock.patch.object(sys, "argv", ["run_lvs.py"]),
            redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(mod.main(), mod.EXIT_OK)

        self.assertEqual(len(fx["scratch_dirs"]), len(CELLS))
        for scratch_dir in fx["scratch_dirs"]:
            self.assertFalse(os.path.exists(scratch_dir), scratch_dir)

        report_dir = fx["reports_dir"] / REC_ID
        for name, cell in CELLS.items():
            with self.subTest(cell=name):
                published = json.loads(
                    (report_dir / f"{name}.extract.json").read_text(encoding="utf-8")
                )
                self.assertEqual(
                    [s for s in _strings(published) if os.path.isabs(s)], []
                )
                self.assertEqual(published["file"], cell["published_file"])
                self.assertEqual(published["netlist_path"], f"{name}.extract.spice")
                self.assertEqual(
                    {k: v for k, v in published.items() if k not in PATH_FIELDS}, REPORT
                )
                self.assertTrue((root / published["file"]).is_file())
                self.assertEqual(
                    (report_dir / published["netlist_path"]).read_text(encoding="utf-8"),
                    cell["netlist_text"],
                )

    def test_published_summary_is_a_copy_naming_the_runners_own_paths(self):
        klt_env = sys.modules["klt_env"]
        self.assertIs(mod.published_extract_summary, klt_env.published_extract_summary)
        self.assertFalse(hasattr(mod, "published_summary"))
        summary = {
            "file": "/Users/someone/elsewhere/lvs_unit.gds",
            "netlist_path": "/var/folders/xx/T/klt-extract-abc123/lvs_unit.spice",
            "device_count": 1,
        }
        checkout = "/Users/someone/GitHub/gf180-sar-adc"
        published = klt_env.published_extract_summary(
            summary,
            checkout,
            f"{checkout}/layout/lvs/cells/lvs_unit.gds",
            f"{checkout}/layout/lvs/reports/{REC_ID}/lvs_unit.extract.spice",
        )
        self.assertEqual(
            published,
            {
                "file": "layout/lvs/cells/lvs_unit.gds",
                "netlist_path": "lvs_unit.extract.spice",
                "device_count": 1,
            },
        )
        self.assertEqual(summary["file"], "/Users/someone/elsewhere/lvs_unit.gds")
        self.assertEqual(
            summary["netlist_path"], "/var/folders/xx/T/klt-extract-abc123/lvs_unit.spice"
        )


if __name__ == "__main__":
    unittest.main()
