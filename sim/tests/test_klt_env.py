#!/usr/bin/env python3
"""Anti-drift tests for `layout/klt_env.py`, the `layout/` tree's shared
helper module (issue #808).

`layout/klt_env.py` owns the provenance plumbing every `layout/` runner and
generator uses to stamp its evidence records -- most importantly `sha256`,
the one file hasher the tree's committed `gds_sha256` digests may come from.
Its `design/sar-logic/flow/` counterpart has been guarded since #801/#802
(`test_flow_env.NoFlowModuleDefinesItsOwnFileHasherTests`), but that guard
matches on *definition names*, and the one real `layout/`-side copy it needs
to catch is not a definition at all: `array_edge_margin.py` minted its
`gds_sha256` with an inline `hashlib.sha256(open(GDS, "rb").read())`
expression -- invisible to any name predicate, however wide, because there
is no `def` to name (the measured refutation of the name-shaped net this
issue was filed with: 2 false positives, 0 true positives).

So the net here is keyed on the mechanism, not the name: **no module under
`layout/` other than `klt_env.py` itself may import or reference
`hashlib`.** Every reimplementation of a file hasher needs `hashlib` under
some spelling -- `_sha256`, `_gds_sha`, or a nameless inline expression --
so the net cannot be evaded by naming, while every measured legitimate
pattern passes untouched: a delegating wrapper
(`run_sar_ctrl_lvs.py`'s `sha()`), a git-commit helper whose name merely
contains "sha" (`run_extract_parasitics.py`'s `_git_sha`), and per-runner
partial applications (`run_erc.py`/`run_power.py`'s `resolve_klt`). No
pinned-driver exemption is needed: no `layout/**.py` is byte-pinned by
`signoff/*.json` (verified at curation, issue #808).

The detector tests pin the detector itself against both measured shapes --
the inline expression that slipped through, and the delegating wrapper that
must keep passing -- so the scan above cannot pass vacuously.

The `sim/` side (issue #1180): the same net over the three `sim/` modules
that stamp `*_sha256` fields into evidence records and had re-grown a local
`hashlib.sha256(<bytes>).hexdigest()` copy each -- `sim/tools/
yield_evidence.py`, `sim/adc-offset-mc/testbench/record_writer.py` and
`sim/vdd-switching-event/testbench/make_record.py`. Deliberately a named
module list, not a tree scan: `sim/harness/evidence_store.py` returns
`(digest, size)`, `sim/harness/batch.py` hashes text rather than a file,
and the tests and the dated `investigations/` scripts are legitimately
their own `hashlib` users. Each listed module is also held to the positive
half -- it must take `sha256` from `klt_env` -- so a module that dropped
`hashlib` for some other digest library would not pass by process of
elimination.

No PDK, no `klt`, no ngspice needed:

    python3 -m unittest discover -s sim/tests -t sim/tests -v
"""

from __future__ import annotations

import argparse
import ast
import datetime
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from functools import partial
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from _loadmod import load_module  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
LAYOUT_DIR = REPO / "layout"
KLT_ENV = LAYOUT_DIR / "klt_env.py"
RUN_EXTRACT_PARASITICS = (
    LAYOUT_DIR / "adc-top" / "parasitics" / "run_extract_parasitics.py"
)

#: The `sim/` modules that stamp `*_sha256` fields into evidence records and
#: so must take the file hasher from `layout/klt_env.py` (issue #1180). A
#: named list on purpose -- see the module docstring for why this is not a
#: tree scan the way the `layout/` net above is.
SIM_EVIDENCE_MODULES = (
    REPO / "sim" / "tools" / "yield_evidence.py",
    REPO / "sim" / "adc-offset-mc" / "testbench" / "record_writer.py",
    REPO / "sim" / "vdd-switching-event" / "testbench" / "make_record.py",
)


def _hashlib_uses(tree: ast.AST) -> list[tuple[int, str]]:
    """Every way a module can bring `hashlib` in, as (line, spelling) pairs.

    The import statements catch `import hashlib`, `import hashlib as h`,
    `from hashlib import sha256` and `from hashlib import *` at the line the
    module acquires the dependency; the attribute net additionally catches a
    bare `hashlib.sha256(...)` reference even if the module object reached
    the code some other way than its own import statement.
    """
    uses: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "hashlib":
                    bound = alias.asname or alias.name
                    uses.append((node.lineno, f"import hashlib as {bound}"))
        elif isinstance(node, ast.ImportFrom):
            if node.module == "hashlib":
                names = ", ".join(alias.name for alias in node.names)
                uses.append((node.lineno, f"from hashlib import {names}"))
        elif (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == "hashlib"
        ):
            uses.append((node.lineno, f"hashlib.{node.attr}"))
    return uses


def _takes_sha256_from_klt_env(tree: ast.AST) -> bool:
    """Whether a module binds its file hasher to `klt_env`'s: either
    `from klt_env import sha256` (under any alias) or `klt_env.sha256(...)`
    off an `import klt_env`. The positive half of the `sim/` net."""
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "klt_env":
            if any(alias.name == "sha256" for alias in node.names):
                return True
        elif (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == "klt_env"
            and node.attr == "sha256"
        ):
            return True
    return False


class NoLayoutModuleUsesHashlibDirectlyTests(unittest.TestCase):
    r"""The `layout/`-side half of the invariant #802 closed for
    `design/sar-logic/flow/`: one file hasher, one implementation.

    `klt_env.py` is the single exemption because owning `sha256` is its job;
    the test pins that it actually uses `hashlib`, so the exemption cannot
    mask a broken detector.
    """

    def test_klt_env_is_the_only_layout_module_using_hashlib(self):
        offenders: dict[str, list[str]] = {}
        for path in sorted(LAYOUT_DIR.rglob("*.py")):
            if path == KLT_ENV:
                continue
            tree = ast.parse(path.read_text(), filename=str(path))
            uses = [f"line {line}: {what}" for line, what in _hashlib_uses(tree)]
            if uses:
                offenders[str(path.relative_to(REPO))] = uses
        self.assertEqual(
            offenders,
            {},
            "these layout/ modules import or reference hashlib directly: "
            f"{offenders} -- layout/klt_env.py owns the file hasher; import "
            "`sha256` from it instead (issue #808: the digest an evidence "
            "record stamps must come from the audited shared implementation).",
        )

    def test_klt_env_itself_uses_hashlib(self):
        """The exemption is load-bearing: the exempted module is a real
        `hashlib` user, so this scan can never pass by matching nothing."""
        self.assertTrue(_hashlib_uses(ast.parse(KLT_ENV.read_text())))


class SimEvidenceModulesDelegateTheirFileHasherTests(unittest.TestCase):
    r"""The `sim/` half of the same invariant (issue #1180): a `sim/` module
    that stamps `*_sha256` into a record takes the hasher from `klt_env`.

    Two-sided on purpose. No `hashlib` under any spelling (the mechanism
    net, so a copy cannot hide behind a new name), AND a binding to
    `klt_env.sha256` (so the module cannot pass merely by hashing with
    something else). `sim/harness/evidence_store.py`'s `(digest, size)`
    helper and `sim/harness/batch.py`'s text hasher are different contracts
    and are not listed.
    """

    def test_every_listed_module_exists(self):
        """A renamed or moved module must fail here, not quietly drop out of
        the scan below -- an empty scan is a green scan."""
        missing = [
            str(p.relative_to(REPO)) for p in SIM_EVIDENCE_MODULES if not p.is_file()
        ]
        self.assertEqual(
            missing, [], f"listed sim/ evidence modules are missing: {missing}"
        )

    def test_no_listed_module_uses_hashlib_directly(self):
        offenders: dict[str, list[str]] = {}
        for path in SIM_EVIDENCE_MODULES:
            tree = ast.parse(path.read_text(), filename=str(path))
            uses = [f"line {line}: {what}" for line, what in _hashlib_uses(tree)]
            if uses:
                offenders[str(path.relative_to(REPO))] = uses
        self.assertEqual(
            offenders,
            {},
            "these sim/ modules import or reference hashlib directly: "
            f"{offenders} -- layout/klt_env.py owns the file hasher; import "
            "`sha256` from it instead (issue #1180: the digest an evidence "
            "record stamps must come from the audited shared implementation).",
        )

    def test_every_listed_module_takes_sha256_from_klt_env(self):
        not_delegating = [
            str(path.relative_to(REPO))
            for path in SIM_EVIDENCE_MODULES
            if not _takes_sha256_from_klt_env(
                ast.parse(path.read_text(), filename=str(path))
            )
        ]
        self.assertEqual(
            not_delegating,
            [],
            "these sim/ modules stamp digests without binding to klt_env.sha256: "
            f"{not_delegating} -- import `sha256` from layout/klt_env.py "
            "(issue #1180: one file hasher, one implementation).",
        )


class HashlibNetDetectorTests(unittest.TestCase):
    """Guards the detector itself: if it stopped matching these shapes, the
    scan above would pass vacuously and #801 could recur silently."""

    def test_flags_the_inline_expression_that_slipped_through(self):
        # `layout/adc-top/array_edge_margin.py:210` as it was before this
        # issue's fix -- an inline expression, not a definition, which is
        # exactly what the name-shaped alternative was blind to.
        synthetic = (
            "import hashlib\n"
            'result = {"gds_sha256": hashlib.sha256(open(GDS, "rb").read()).hexdigest()}\n'
        )
        self.assertTrue(_hashlib_uses(ast.parse(synthetic)))

    def test_flags_every_import_spelling(self):
        for spelling in (
            "import hashlib\n",
            "import hashlib as h\nh.sha256(b'').hexdigest()\n",
            "from hashlib import sha256\nsha256(b'').hexdigest()\n",
            "from hashlib import sha256 as digest\ndigest(b'')\n",
            "from hashlib import *\nsha256(b'')\n",
        ):
            with self.subTest(first_line=spelling.splitlines()[0]):
                self.assertTrue(_hashlib_uses(ast.parse(spelling)))

    def test_flags_a_hashlib_reference_without_an_import(self):
        synthetic = 'digest = hashlib.sha256(open(path, "rb").read()).hexdigest()\n'
        self.assertTrue(_hashlib_uses(ast.parse(synthetic)))

    def test_does_not_flag_delegating_consumers(self):
        # `layout/lvs/run_sar_ctrl_lvs.py`'s `sha()`: a thin path-joining
        # wrapper delegating to the shared hasher is the *correct* consumer
        # pattern this net exists to leave alone.
        delegating = (
            "import os\n"
            "import klt_env\n"
            "\n"
            'REPO_ROOT = "/repo"\n'
            "\n"
            "def sha(path: str) -> str:\n"
            "    return klt_env.sha256(os.path.join(REPO_ROOT, path))\n"
        )
        self.assertEqual(_hashlib_uses(ast.parse(delegating)), [])

    def test_does_not_flag_sha_sounding_names_without_hashlib(self):
        # `layout/adc-top/parasitics/run_extract_parasitics.py`'s `_git_sha`:
        # a git-commit helper that matched the name-shaped net only because
        # "sha" is one of its underscore parts (a measured false positive of
        # the rejected alternative, recorded in issue #808).
        git_sha = (
            "import subprocess\n"
            "\n"
            "def _git_sha() -> str:\n"
            "    return subprocess.run(\n"
            '        ["git", "rev-parse", "HEAD"], capture_output=True, text=True\n'
            "    ).stdout.strip()\n"
        )
        self.assertEqual(_hashlib_uses(ast.parse(git_sha)), [])

    def test_delegation_detector_accepts_both_spellings(self):
        # `sim/tools/yield_evidence.py` and `make_record.py` bind the name
        # directly; a module that keeps its own wrapper (`signoff/
        # run_signoff.py`'s prefixing `sha256`) reaches it off the module.
        from_import = "from klt_env import sha256\nprint(sha256('x'))\n"
        aliased = "from klt_env import sha256 as digest\nprint(digest('x'))\n"
        via_module = "import klt_env\nprint(klt_env.sha256('x'))\n"
        for spelling in (from_import, aliased, via_module):
            with self.subTest(spelling=spelling.splitlines()[0]):
                self.assertTrue(_takes_sha256_from_klt_env(ast.parse(spelling)))

    def test_delegation_detector_rejects_other_klt_env_imports_and_hashlib(self):
        # Binding `git` from klt_env is not binding the hasher; a bare
        # `hashlib` copy -- the exact shape #1180 removed -- must not pass.
        other_helper = "from klt_env import git, record_id\nprint(git('.'))\n"
        local_copy = "import hashlib\nprint(hashlib.sha256(b'').hexdigest())\n"
        for spelling in (other_helper, local_copy):
            with self.subTest(spelling=spelling.splitlines()[0]):
                self.assertFalse(_takes_sha256_from_klt_env(ast.parse(spelling)))


class RunExtractParasiticsDelegationTests(unittest.TestCase):
    """Issue #955: `run_extract_parasitics.py` delegates provenance, manifest
    loading, append-only slot reservation, and record writing to `klt_env`,
    and carries no dead `pdk=None` fallback path."""

    @classmethod
    def setUpClass(cls):
        cls.mod = load_module(
            "run_extract_parasitics_under_test", RUN_EXTRACT_PARASITICS
        )
        cls.klt_env = sys.modules["klt_env"]

    def _setup_fixture(
        self,
        root: Path,
        *,
        bad_device_count: bool = False,
        klt_file_shape: str = "absolute-string",
    ) -> dict:
        here = root / "layout" / "adc-top" / "parasitics"
        (here / "cells").mkdir(parents=True)
        gds = here / "cells" / "adc_tgate.gds"
        gds.write_bytes(b"FAKEGDS")
        gds_sha = hashlib.sha256(b"FAKEGDS").hexdigest()
        toolchain_path = root / "layout" / "toolchain.json"
        toolchain_path.write_text(
            json.dumps(
                {"klt_last_verified_commit": "abc1234"}
            ),
            encoding="utf-8",
        )
        netlist_text = (
            ".SUBCKT ADC_TGATE gn gp vdd vin vout vsubs\n"
            "X$1 vin gn vout vsubs nfet_03v3 L=0.28U W=10U\n"
            "X$2 vin gp vout vdd pfet_03v3 L=0.28U W=20U\n"
            ".ENDS\n"
        )
        netlist_sha = hashlib.sha256(netlist_text.encode("utf-8")).hexdigest()
        manifest = {
            "blocks": {
                "adc_tgate": {
                    "gds": "cells/adc_tgate.gds",
                    "top": "ADC_TGATE",
                    "gds_sha256": gds_sha,
                    "expect": {
                        "device_count": 999 if bad_device_count else 2,
                        "net_count": 6,
                        "pin_count": 6,
                        "device_counts": {"nfet": 1, "pfet": 1},
                        "parasitics": {
                            "r_count": 7,
                            "c_count": 5,
                            "total_resistance_ohm": 757.833,
                            "total_capacitance_ff": 13.607496,
                        },
                    },
                }
            }
        }
        manifest_path = here / "cells.json"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

        real_run = self.mod.subprocess.run

        def fake_subprocess_run(cmd, *args, **kwargs):
            if not (isinstance(cmd, list) and len(cmd) >= 2 and cmd[1] == "extract"):
                return real_run(cmd, *args, **kwargs)
            out_idx = cmd.index("-o") + 1
            Path(cmd[out_idx]).write_text(netlist_text, encoding="utf-8")
            reported_file = cmd[2]
            if klt_file_shape == "path-scope-object":
                reported_file = {"path": os.path.relpath(cmd[2], root), "scope": "repo"}
            summary = {
                "file": reported_file,
                "netlist_path": cmd[out_idx],
                "top": "ADC_TGATE",
                "pdk": "gf180mcuD",
                "netlist_sha256": netlist_sha,
                "device_count": 2,
                "net_count": 6,
                "pin_count": 6,
                "device_counts": {"nfet": 1, "pfet": 1},
                "parasitics": {
                    "r_count": 7,
                    "c_count": 5,
                    "total_resistance_ohm": 757.833,
                    "total_capacitance_ff": 13.607496,
                },
            }
            return mock.Mock(returncode=0, stdout=json.dumps(summary), stderr="")

        return {
            "here": here,
            "layout_dir": root / "layout",
            "repo_root": root,
            "manifest_path": manifest_path,
            "reports_dir": here / "reports",
            "records_dir": here / "records",
            "fake_run": fake_subprocess_run,
            "pdk": {
                "variant": "gf180mcuD",
                "version": "open_pdks pin",
                "root": "/pdk",
                "resolved_via": "search root: /pdk",
            },
        }

    def test_delegates_provenance_and_slot_helpers_to_klt_env(self):
        mod = self.mod
        ke = self.klt_env
        self.assertFalse(hasattr(mod, "_git_sha"))
        self.assertFalse(hasattr(mod, "_load_manifest"))
        self.assertFalse(hasattr(mod, "_require_klt"))
        self.assertFalse(hasattr(mod, "toolchain_pin"))
        self.assertFalse(hasattr(mod, "published_summary"))
        for attr in (
            "EXIT_OK",
            "EXIT_TOOLING",
            "EXIT_MISMATCH",
            "git",
            "load_manifest",
            "published_extract_summary",
            "record_id",
            "require_klt",
            "reserve_record_slot",
            "write_record_text",
        ):
            with self.subTest(attr=attr):
                self.assertIs(getattr(mod, attr, None), getattr(ke, attr))

        source = RUN_EXTRACT_PARASITICS.read_text(encoding="utf-8")
        self.assertNotIn("PDK binding**: none", source)
        self.assertNotIn("pdk: dict | None", source)

    def test_occupied_slot_is_refused_without_touching_existing_files(self):
        mod = self.mod
        rec_id = "20261122-120000-deadbeef"
        for scenario in (
            "report_dir_only",
            "record_and_report",
            "mismatch_with_existing_report",
        ):
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as td:
                fx = self._setup_fixture(
                    Path(td),
                    bad_device_count=(scenario == "mismatch_with_existing_report"),
                )
                occupied_report = fx["reports_dir"] / rec_id
                occupied_report.mkdir(parents=True)
                old_spice = occupied_report / "adc_tgate.para.spice"
                old_spice.write_text("OLD SPICE\n", encoding="utf-8")
                sentinel = occupied_report / "sentinel.txt"
                sentinel.write_text("KEEP\n", encoding="utf-8")
                record_file = fx["records_dir"] / f"{rec_id}.md"
                if scenario == "record_and_report":
                    fx["records_dir"].mkdir(parents=True)
                    record_file.write_text("OLD RECORD\n", encoding="utf-8")

                with (
                    mock.patch.multiple(
                        mod,
                        HERE=str(fx["here"]),
                        LAYOUT_DIR=str(fx["layout_dir"]),
                        REPO_ROOT=str(fx["repo_root"]),
                        MANIFEST_PATH=str(fx["manifest_path"]),
                        REPORTS_DIR=str(fx["reports_dir"]),
                        RECORDS_DIR=str(fx["records_dir"]),
                    ),
                    mock.patch.object(
                        mod,
                        "require_klt",
                        return_value=(
                            "/bin/klt",
                            {"klt_last_verified_commit": "abc1234"},
                        ),
                    ),
                    mock.patch.object(mod, "resolve_pdk", return_value=fx["pdk"]),
                    mock.patch.object(mod, "record_id", return_value=rec_id),
                    mock.patch.object(
                        mod.subprocess, "run", side_effect=fx["fake_run"]
                    ),
                    redirect_stdout(io.StringIO()),
                    redirect_stderr(io.StringIO()),
                ):
                    rc = mod.run(check_only=False)

                expected_rc = (
                    self.klt_env.EXIT_MISMATCH
                    if scenario == "mismatch_with_existing_report"
                    else self.klt_env.EXIT_TOOLING
                )
                self.assertEqual(rc, expected_rc)
                self.assertEqual(old_spice.read_text(encoding="utf-8"), "OLD SPICE\n")
                self.assertEqual(sentinel.read_text(encoding="utf-8"), "KEEP\n")
                if scenario == "record_and_report":
                    self.assertEqual(
                        record_file.read_text(encoding="utf-8"), "OLD RECORD\n"
                    )
                else:
                    self.assertFalse(record_file.exists())

    def test_corrupt_manifest_returns_exit_tooling(self):
        mod = self.mod
        with tempfile.TemporaryDirectory() as td:
            bad_manifest = Path(td) / "cells.json"
            bad_manifest.write_text("{not valid json", encoding="utf-8")
            with (
                mock.patch.object(mod, "MANIFEST_PATH", str(bad_manifest)),
                mock.patch.object(
                    mod,
                    "require_klt",
                    return_value=("/bin/klt", {"klt_last_verified_commit": "abc1234"}),
                ),
                redirect_stderr(io.StringIO()),
            ):
                self.assertEqual(mod.run(check_only=True), self.klt_env.EXIT_TOOLING)
                self.assertEqual(mod.regen_manifest(), self.klt_env.EXIT_TOOLING)

    def test_published_summary_names_paths_that_outlive_staging(self):
        for klt_file_shape in ("absolute-string", "path-scope-object"):
            with self.subTest(klt_file_shape=klt_file_shape):
                self._assert_published_paths_resolve(klt_file_shape)

    def _assert_published_paths_resolve(self, klt_file_shape: str) -> None:
        mod = self.mod
        rec_id = "20261122-120002-feedface"
        with tempfile.TemporaryDirectory() as td:
            fx = self._setup_fixture(Path(td), klt_file_shape=klt_file_shape)
            with (
                mock.patch.multiple(
                    mod,
                    HERE=str(fx["here"]),
                    LAYOUT_DIR=str(fx["layout_dir"]),
                    REPO_ROOT=str(fx["repo_root"]),
                    MANIFEST_PATH=str(fx["manifest_path"]),
                    REPORTS_DIR=str(fx["reports_dir"]),
                    RECORDS_DIR=str(fx["records_dir"]),
                ),
                mock.patch.object(
                    mod,
                    "require_klt",
                    return_value=("/bin/klt", {"klt_last_verified_commit": "abc1234"}),
                ),
                mock.patch.object(mod, "resolve_pdk", return_value=fx["pdk"]),
                mock.patch.object(mod, "record_id", return_value=rec_id),
                mock.patch.object(mod, "git", return_value="feedface" * 5),
                mock.patch.object(mod, "klt_version", return_value="klt 0.8.0"),
                mock.patch.object(mod.subprocess, "run", side_effect=fx["fake_run"]),
                redirect_stdout(io.StringIO()),
                redirect_stderr(io.StringIO()),
            ):
                rc = mod.run(check_only=False)

            self.assertEqual(rc, self.klt_env.EXIT_OK)
            report_dir = fx["reports_dir"] / rec_id
            published = json.loads(
                (report_dir / "adc_tgate.extract.json").read_text(encoding="utf-8")
            )
            manifest = json.loads(fx["manifest_path"].read_text(encoding="utf-8"))
            for field in ("file", "netlist_path"):
                with self.subTest(field=field):
                    self.assertIsInstance(published[field], str)
                    self.assertFalse(os.path.isabs(published[field]))
            gds = fx["repo_root"] / published["file"]
            self.assertEqual(gds, fx["here"] / manifest["blocks"]["adc_tgate"]["gds"])
            self.assertTrue(gds.is_file())
            netlist = report_dir / published["netlist_path"]
            self.assertEqual(netlist, report_dir / "adc_tgate.para.spice")
            self.assertEqual(
                hashlib.sha256(netlist.read_bytes()).hexdigest(),
                published["netlist_sha256"],
            )

    def test_happy_path_mints_record_via_klt_env(self):
        mod = self.mod
        rec_id = "20261122-120001-cafebabe"
        full_sha = "cafebabe" * 5
        with tempfile.TemporaryDirectory() as td:
            fx = self._setup_fixture(Path(td))
            with (
                mock.patch.multiple(
                    mod,
                    HERE=str(fx["here"]),
                    LAYOUT_DIR=str(fx["layout_dir"]),
                    REPO_ROOT=str(fx["repo_root"]),
                    MANIFEST_PATH=str(fx["manifest_path"]),
                    REPORTS_DIR=str(fx["reports_dir"]),
                    RECORDS_DIR=str(fx["records_dir"]),
                ),
                mock.patch.object(
                    mod,
                    "require_klt",
                    return_value=("/bin/klt", {"klt_last_verified_commit": "abc1234"}),
                ),
                mock.patch.object(mod, "resolve_pdk", return_value=fx["pdk"]),
                mock.patch.object(mod, "record_id", return_value=rec_id),
                mock.patch.object(mod, "git", return_value=full_sha),
                mock.patch.object(mod, "klt_version", return_value="klt 0.8.0"),
                mock.patch.object(
                    mod,
                    "klt_env_provenance",
                    return_value=(
                        {
                            "schema_version": 1,
                            "host_id": "host-5e21c9b7",
                            "os": {
                                "system": "Linux",
                                "release": "7.0.0-1018-aws",
                                "machine": "x86_64",
                            },
                            "python_version": "3.13.17",
                            "klt_version": "0.8.0",
                            "klayout_version": "0.30.13",
                            "paths": {"pdk": {"path": None, "scope": "external"}},
                        },
                        "",
                    ),
                ),
                mock.patch.object(mod.subprocess, "run", side_effect=fx["fake_run"]),
                redirect_stdout(io.StringIO()),
                redirect_stderr(io.StringIO()),
            ):
                rc = mod.run(check_only=False)

            self.assertEqual(rc, self.klt_env.EXIT_OK)
            report_dir = fx["reports_dir"] / rec_id
            self.assertTrue((report_dir / "adc_tgate.para.spice").is_file())
            self.assertTrue((report_dir / "adc_tgate.extract.json").is_file())
            self.assertTrue((report_dir / "toolchain.json").is_file())
            rec_text = (fx["records_dir"] / f"{rec_id}.md").read_text(encoding="utf-8")
            self.assertTrue(rec_text.endswith("\n"))
            self.assertIn("pin `abc1234`;", rec_text)
            self.assertIn(f"- **Repo git sha**: `{full_sha}`", rec_text)
            self.assertIn("klt pdk find --pdk gf180mcuD --format json", rec_text)
            self.assertIn("found via `search root`; install location `<outside repo>`", rec_text)
            self.assertIn(
                "  - host id: `host-5e21c9b7` (Linux x86_64, release 7.0.0-1018-aws)", rec_text
            )
            self.assertNotIn("--pdk-root /pdk", rec_text)
            self.assertNotIn("root `/pdk`", rec_text)
            self.assertNotIn("/bin/klt", rec_text)
            self.assertIn("| `adc_tgate` | `vdd` x1 | `vsubs` x1 | 0 | 0 |", rec_text)


class SignoffRunnerTests(unittest.TestCase):
    """The four runners' per-case wrappers around `klt_env.run_klt_report`.

    `MODES` is both ways a runner asks its wrapper for a report (issue
    #1420): the record run, which keeps the courtesy text, and the `--check`
    run, which asks for the JSON contract alone. Every assertion below runs
    in both, so the JSON launch is held identical whether or not the
    courtesy launch follows it.
    """

    @classmethod
    def setUpClass(cls):
        cls.runners = {
            name: load_module(f"report_{name}", LAYOUT_DIR / name / f"run_{name}.py")
            for name in ("drc", "lvs", "erc", "power")
        }

    MODES = (True, False)

    def _assert_report(
        self, invoke, command, *, label, rc, cwd=str(REPO), report=None, want_text=True
    ):
        if report is None:
            report = {"status": "ok"}
        launches = [subprocess.CompletedProcess([], rc, json.dumps(report), "")]
        if want_text:
            launches.append(subprocess.CompletedProcess([], 0, "text report", ""))
        with mock.patch("subprocess.run") as launch:
            launch.side_effect = launches
            result = invoke(want_text=want_text)
            # A skipped courtesy launch leaves an empty text in its place.
            self.assertEqual(
                result[:3], (report, "text report" if want_text else "", rc)
            )
            json_call, *text_calls = launch.call_args_list
            self.assertEqual(json_call.args[0], ["klt", *command, "--format", "json"])
            self.assertEqual(json_call.kwargs.get("cwd"), cwd)
            self.assertEqual(len(text_calls), int(want_text))
            for text_call in text_calls:
                self.assertEqual(
                    text_call.args[0], ["klt", *command, "--format", "text"]
                )
                self.assertEqual(text_call.kwargs.get("cwd"), cwd)
                self.assertEqual(text_call.kwargs.get("env", {}).get("NO_COLOR"), "1")

        with mock.patch(
            "subprocess.run",
            return_value=subprocess.CompletedProcess([], 1, "", "bad input"),
        ) as launch:
            with self.assertRaises(self.runners[command[0]].ToolingError) as error:
                invoke(want_text=want_text)
            self.assertEqual(
                str(error.exception),
                f"klt {command[0]} failed on {label} (exit 1):\nbad input",
            )
            launch.assert_called_once()
        return result

    def test_drc_report_uses_relative_gds_and_labels_errors_with_input_path(self):
        gds = "layout/cell.gds"
        path = str(REPO / gds)
        for want_text in self.MODES:
            with self.subTest(want_text=want_text):
                self._assert_report(
                    partial(self.runners["drc"].run_cell, "klt", path, "deck"),
                    ["drc", gds, "--deck", "deck"],
                    label=path,
                    rc=3,
                    want_text=want_text,
                )

    def test_lvs_report_accepts_expected_mismatch(self):
        lvs = self.runners["lvs"]
        case = {
            "request": "case.json",
            "expect_status": "mismatch",
            "expect_mismatch_count": 1,
            "expect_category_counts": {"net": 1},
        }
        request = str(Path(lvs.CELLS_DIR) / case["request"])
        for want_text in self.MODES:
            with self.subTest(want_text=want_text):
                result = self._assert_report(
                    partial(lvs.run_lvs_case, "klt", case),
                    ["lvs", request],
                    label=request,
                    rc=3,
                    report={
                        "status": "mismatch",
                        "mismatch_count": 1,
                        "category_counts": {"net": 1},
                    },
                    want_text=want_text,
                )
                self.assertEqual(result[3], [])

    def test_erc_and_power_reports_use_relative_paths_and_accept_exit_four(self):
        gds, spec = "layout/cell.gds", "layout/spec.json"
        for name, spec_arg in (("erc", spec), ("power", str(REPO / spec))):
            for want_text in self.MODES:
                with self.subTest(runner=name, want_text=want_text):
                    run_case = self.runners[name].run_case
                    self._assert_report(
                        partial(run_case, "klt", gds, spec_arg),
                        [name, gds, spec],
                        label=spec,
                        rc=4,
                        want_text=want_text,
                    )

    def test_version_from_stderr_reaches_drc_and_lvs_records(self):
        pin = {"klt_last_verified_commit": "abc1234"}
        for name in ("drc", "lvs"):
            runner = self.runners[name]
            with (
                self.subTest(runner=name),
                mock.patch.object(sys, "argv", [name]),
                mock.patch.object(runner, "require_klt", return_value=("klt", pin)),
                mock.patch(
                    "subprocess.run",
                    return_value=subprocess.CompletedProcess(
                        ["klt", "--version"], 0, "", "klt 1.2.3\n"
                    ),
                ) as launch,
                mock.patch.object(
                    runner, "toolchain_record", side_effect=StopIteration
                ) as record,
            ):
                with self.assertRaises(StopIteration):
                    runner.main()
                launch.assert_called_once_with(
                    ["klt", "--version"], capture_output=True, text=True, cwd=str(REPO)
                )
                self.assertEqual(
                    record.call_args.args, ("klt", pin, runner.REPO_ROOT, "klt 1.2.3")
                )

    def test_erc_and_power_build_their_toolchain_only_when_minting(self):
        """The pinned-build provenance dict (#1129) is built from exactly the
        runner's resolved inputs, and not at all under `--check`: it launches
        two `git` processes a run that writes no record has no use for. The
        `--check` guard lives in `klt_env.prepare_report_run` (issue #1211),
        so it is that module's name the runners resolve at runtime."""
        identity = {"git_commit": "abc1234", "version": "1.2.3"}
        klt_env = sys.modules["klt_env"]
        for name in ("erc", "power"):
            runner = self.runners[name]
            for argv in ([], ["--check"]):
                with (
                    self.subTest(runner=name, argv=argv),
                    mock.patch.object(sys, "argv", [name, *argv]),
                    mock.patch.object(
                        runner, "resolve_klt",
                        return_value=("/nonexistent/klt", identity),
                    ),
                    mock.patch.object(
                        klt_env, "pinned_toolchain_record", side_effect=StopIteration
                    ) as record,
                    mock.patch.object(
                        runner, "run_case", side_effect=RuntimeError("case loop")
                    ) as run_case,
                ):
                    if argv:
                        with self.assertRaises(RuntimeError):
                            runner.main()
                        record.assert_not_called()
                    else:
                        with self.assertRaises(StopIteration):
                            runner.main()
                        run_case.assert_not_called()
                        self.assertEqual(
                            record.call_args.args,
                            (
                                "/nonexistent/klt",
                                runner.load_manifest(runner.TOOLCHAIN),
                                identity,
                                runner.REPO_ROOT,
                            ),
                        )
                        self.assertEqual(
                            record.call_args.kwargs,
                            {"include_git_tag": name == "power"},
                        )

    def test_erc_and_power_verify_still_walk_every_committed_case(self):
        """`verify()` keeps its `[ok]`/`[FAIL]` bytes after delegating the loop
        (issue #1211): the layout line, power's budget-record line, and one
        line per manifest case, all `[ok]` against the committed reports --
        the stdlib-only check CI runs as `--verify`."""
        for name, extra_ok in (("erc", 0), ("power", 1)):
            runner = self.runners[name]
            manifest = runner.load_manifest(runner.CASES)
            out, err = io.StringIO(), io.StringIO()
            with self.subTest(runner=name):
                with redirect_stdout(out), redirect_stderr(err):
                    self.assertEqual(runner.verify(manifest, None), runner.EXIT_OK)
                self.assertEqual(err.getvalue(), "")
                lines = out.getvalue().splitlines()
                self.assertRegex(
                    lines[0],
                    r"^verifying committed reports in reports/\S+ \(no klt needed\)$",
                )
                self.assertEqual(
                    lines[1], f"  [ok] {manifest['layout']} sha256 matches cases.json"
                )
                self.assertEqual(
                    sum(line.startswith("  [ok] ") for line in lines),
                    1 + extra_ok + len(manifest["cases"]),
                )
                for case in manifest["cases"]:
                    self.assertIn(f"  [ok] {case['name']}", lines)
                self.assertNotIn("[FAIL]", out.getvalue())


class ToolchainRecordTests(unittest.TestCase):
    """`toolchain_record` is the one eight-field provenance schema (#999)."""

    KEYS = [
        "klt_version",
        "klt_path",
        "klt_git_commit",
        "klayout_package",
        "python",
        "platform",
        "repo_git_sha",
        "repo_dirty",
    ]

    def _record(self, py, ver, sha="", status=""):
        if str(LAYOUT_DIR) not in sys.path:
            sys.path.insert(0, str(LAYOUT_DIR))
        mod = load_module("klt_env_toolchain_record", KLT_ENV)
        find = (
            mock.Mock(side_effect=mod.ToolingError("no klayout"))
            if py is None
            else mock.Mock(return_value=py)
        )
        with (
            mock.patch.object(mod, "find_klayout_python", find),
            mock.patch.object(mod, "klayout_version", return_value="0.30.1"),
            mock.patch.object(mod, "git", side_effect=[sha, status]),
        ):
            pin = {"klt_last_verified_commit": "abc1234"}
            return mod.toolchain_record("/bin/true", pin, REPO, ver)

    def test_key_order_and_values(self):
        rec = self._record("/py", "klt 1", "abc", " M x")
        self.assertEqual(list(rec), self.KEYS)
        self.assertEqual(rec["klt_version"], "klt 1")
        self.assertEqual(rec["klayout_package"], "0.30.1")
        self.assertEqual(rec["klt_git_commit"], "abc1234")
        self.assertEqual(rec["repo_git_sha"], "abc")
        self.assertIs(rec["repo_dirty"], True)

    def test_fallbacks(self):
        rec = self._record(None, "")
        self.assertEqual(list(rec), self.KEYS)
        self.assertEqual(rec["klt_version"], "unknown")
        self.assertEqual(rec["klayout_package"], "not installed")
        self.assertEqual(rec["repo_git_sha"], "unknown")
        self.assertIs(rec["repo_dirty"], False)


class PinnedToolchainRecordTests(unittest.TestCase):
    """`pinned_toolchain_record` is the one pinned-build provenance schema
    `run_erc.py` (nine fields) and `run_power.py` (ten) stamp (#1129).

    Unlike `toolchain_record` above it, nothing here is probed: the `klt`
    build is identified by the `identity` its resolver already compared
    against the pin, so the `klayout` version is read from that rather than
    from an interpreter probe, and the only processes launched are the two
    `git` calls that are why `--check` must not call this at all.
    """

    #: `layout/erc/run_erc.py`'s schema, in record order.
    KEYS = [
        "klt_version",
        "klt_git_commit",
        "klt_install",
        "klt_path",
        "klayout_package",
        "python",
        "platform",
        "repo_git_sha",
        "repo_dirty",
    ]
    #: `layout/power/run_power.py` adds exactly one key, right after the commit.
    POWER_KEYS = KEYS[:2] + ["klt_git_tag"] + KEYS[2:]

    PIN = {"klt_install": "klayout-tools==0.6.0", "klt_git_commit": "c622e8ad"}
    IDENTITY = {
        "version": "0.6.0",
        "git_commit": "c622e8addb362491664d44ba4d717f354ca88bbd",
        "git_tag": "v0.6.0",
        "klayout_version": "0.30.10",
    }

    def _record(self, identity, *, sha="", status="", **kwargs):
        if str(LAYOUT_DIR) not in sys.path:
            sys.path.insert(0, str(LAYOUT_DIR))
        mod = load_module("klt_env_pinned_toolchain_record", KLT_ENV)
        with (
            mock.patch.object(mod, "git", side_effect=[sha, status]),
            mock.patch.object(
                mod, "find_klayout_python",
                side_effect=AssertionError("pinned_toolchain_record probed an interpreter"),
            ),
        ):
            return mod.pinned_toolchain_record("/bin/true", self.PIN, identity, REPO, **kwargs)

    def test_erc_schema_is_nine_keys_and_drops_the_tag(self):
        """ERC's resolver verifies the commit, not the tag, so an identity
        that carries one still mints the nine-key record."""
        rec = self._record(self.IDENTITY, sha="abc", status=" M x")
        self.assertEqual(list(rec), self.KEYS)
        self.assertEqual(rec["klt_version"], "0.6.0")
        self.assertEqual(rec["klt_git_commit"], self.IDENTITY["git_commit"])
        self.assertEqual(rec["klt_install"], "klayout-tools==0.6.0")
        self.assertEqual(rec["klt_path"], os.path.realpath("/bin/true"))
        self.assertEqual(rec["klayout_package"], "0.30.10")
        self.assertEqual(rec["repo_git_sha"], "abc")
        self.assertIs(rec["repo_dirty"], True)

    def test_power_schema_inserts_the_tag_after_the_commit(self):
        rec = self._record(self.IDENTITY, include_git_tag=True)
        self.assertEqual(list(rec), self.POWER_KEYS)
        self.assertEqual(rec["klt_git_tag"], "v0.6.0")

    def test_fallbacks(self):
        """An identity with nothing resolved, and a tree without `git`."""
        rec = self._record({})
        self.assertEqual(list(rec), self.KEYS)
        for key in ("klt_version", "klt_git_commit", "klayout_package", "repo_git_sha"):
            self.assertEqual(rec[key], "unknown")
        self.assertIs(rec["repo_dirty"], False)

    def test_a_missing_tag_reads_none_not_unknown(self):
        """The one fallback that is not `"unknown"`: an untagged build is
        reported as `none`, which is a fact about the build rather than a
        failure to read it."""
        for identity in ({}, {"git_tag": None}, {"git_tag": ""}):
            with self.subTest(identity=identity):
                rec = self._record(identity, include_git_tag=True)
                self.assertEqual(list(rec), self.POWER_KEYS)
                self.assertEqual(rec["klt_git_tag"], "none")


class WriteCaseReportsTests(unittest.TestCase):
    """`write_case_reports` is the one per-case report serializer the four
    signoff runners delegate to (#1129)."""

    @classmethod
    def setUpClass(cls):
        if str(LAYOUT_DIR) not in sys.path:
            sys.path.insert(0, str(LAYOUT_DIR))
        cls.mod = load_module("klt_env_write_case_reports", KLT_ENV)

    @staticmethod
    def _results():
        return [
            {
                "name": "a",
                "report": {"status": "clean"},
                "text": "A report\n",
                "exit_code": 0,
            },
            {
                "name": "b",
                "report": {"status": "violations", "count": 2},
                "text": "B report\n",
                "exit_code": 3,
            },
        ]

    def _write(self, tmp, results, **kwargs):
        report_dir = Path(tmp) / "rec"
        report_dir.mkdir()
        self.mod.write_case_reports(
            str(report_dir), "erc", results, {"klt_version": "1"}, **kwargs
        )
        return report_dir

    def test_without_stamping_the_report_is_written_verbatim(self):
        """DRC/LVS: the report dict as `klt` produced it, `indent=2` plus a
        trailing newline; the courtesy text as-is; then `toolchain.json`."""
        results = self._results()
        with tempfile.TemporaryDirectory() as tmp:
            out = self._write(tmp, results)
            self.assertEqual(
                sorted(p.name for p in out.iterdir()),
                ["a.erc.json", "a.erc.txt", "b.erc.json", "b.erc.txt", "toolchain.json"],
            )
            self.assertEqual(
                (out / "b.erc.json").read_bytes(),
                b'{\n  "status": "violations",\n  "count": 2\n}\n',
            )
            self.assertEqual((out / "b.erc.txt").read_bytes(), b"B report\n")
            self.assertEqual(
                (out / "toolchain.json").read_bytes(), b'{\n  "klt_version": "1"\n}\n'
            )
            self.assertEqual(results[1]["report"], {"status": "violations", "count": 2})

    def test_with_stamping_the_exit_code_is_appended_to_a_copy(self):
        """ERC/power: `_klt_exit_code` is the last key, and the caller's
        report dict -- which `check_case` already asserted against -- is
        left exactly as it was."""
        results = self._results()
        with tempfile.TemporaryDirectory() as tmp:
            out = self._write(tmp, results, stamp_exit_code=True)
            self.assertEqual(
                (out / "a.erc.json").read_bytes(),
                b'{\n  "status": "clean",\n  "_klt_exit_code": 0\n}\n',
            )
            self.assertEqual(
                (out / "b.erc.json").read_bytes(),
                b'{\n  "status": "violations",\n  "count": 2,\n  "_klt_exit_code": 3\n}\n',
            )
            self.assertEqual(results[1]["report"], {"status": "violations", "count": 2})
            self.assertNotIn("_klt_exit_code", results[1]["report"])

    def test_every_committed_report_is_reproduced_byte_for_byte(self):
        """Against the real evidence, not a synthetic fixture. Every file
        under `layout/{drc,erc,lvs,power}/reports/` was written by one of
        the four inlined loops this helper replaces, so re-serialising each
        record's parsed content through it must give back the exact bytes on
        disk -- key order, `indent=2`, the trailing newline, the stamped
        exit code and the courtesy text alike. Committed evidence is
        append-only, so this stays deterministic as records accumulate.

        Case names contain dots (`adc_block.supply`), so only the kind
        suffix is stripped to recover one. The stamp the inlined loop added
        is undone first, so the helper has to put it back itself.
        """
        for kind, stamp in (
            ("erc", True),
            ("power", True),
            ("drc", False),
            ("lvs", False),
        ):
            reports_dir = LAYOUT_DIR / kind / "reports"
            slots = sorted(p for p in reports_dir.iterdir() if p.is_dir())
            self.assertTrue(slots, f"no report slots under {reports_dir}")
            suffix = f".{kind}.json"
            for committed in slots:
                with self.subTest(runner=kind, record=committed.name):
                    results = []
                    for path in sorted(committed.glob(f"*{suffix}")):
                        report = json.loads(path.read_bytes())
                        name = path.name[: -len(suffix)]
                        exit_code = report.pop("_klt_exit_code", None) if stamp else None
                        text = (committed / f"{name}.{kind}.txt").read_bytes()
                        results.append(
                            {
                                "name": name,
                                "report": report,
                                "text": text.decode("utf-8"),
                                "exit_code": exit_code,
                            }
                        )
                    toolchain = json.loads((committed / "toolchain.json").read_bytes())
                    with tempfile.TemporaryDirectory() as tmp:
                        out = Path(tmp) / "rec"
                        out.mkdir()
                        self.mod.write_case_reports(
                            str(out), kind, results, toolchain, stamp_exit_code=stamp
                        )
                        self.assertEqual(
                            sorted(p.name for p in out.iterdir()),
                            sorted(
                                [f"{r['name']}.{kind}.{ext}"
                                 for r in results for ext in ("json", "txt")]
                                + ["toolchain.json"]
                            ),
                        )
                        for path in out.iterdir():
                            self.assertEqual(
                                path.read_bytes(), (committed / path.name).read_bytes()
                            )


class SourceCommitTests(unittest.TestCase):
    """Issue #754: `source_commit` / `fleet_run_lines` are the one
    implementation `design/sar-logic/flow/flow_env.py` delegates to; a
    record's commit is the repo's even when HEAD is a fleet job's synthetic
    commit, and `record_id` embeds that commit's abbreviation."""

    @classmethod
    def setUpClass(cls):
        if str(LAYOUT_DIR) not in sys.path:
            sys.path.insert(0, str(LAYOUT_DIR))
        cls.mod = load_module("klt_env_source_commit", KLT_ENV)
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)

        def git(*args):
            subprocess.run(["git", "-C", str(cls.root), *args], check=True, capture_output=True)

        git("init", "-q")
        (cls.root / "a").write_text("a\n")
        git("add", "a")
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "initial")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_on_a_checkout_it_is_head(self):
        head = self.mod.git(self.root, "rev-parse", "HEAD")
        self.assertEqual(self.mod.source_commit(self.root), head)
        self.assertEqual(self.mod.source_commit(self.root, short=True),
                         self.mod.git(self.root, "rev-parse", "--short", "HEAD"))

    def test_record_id_names_the_submitted_commit_under_a_repo_script_job(self):
        submitted = "c0ffee0000000000000000000000000000000000"
        when = datetime.datetime(2026, 12, 8, 3, 0, 0, tzinfo=datetime.timezone.utc)
        with mock.patch.dict(os.environ, {"RS_SYNTHETIC_HEAD": "1", "RS_SOURCE_COMMIT": submitted}):
            self.assertEqual(self.mod.source_commit(self.root), submitted)
            self.assertEqual(self.mod.source_commit(self.root, short=True), "c0ffee00")
            self.assertEqual(self.mod.record_id(self.root, when), "20261208-030000-c0ffee00")

    def test_synthetic_head_without_a_submitted_commit_is_empty_not_head(self):
        """The synthetic HEAD exists in no repository: a record must say
        `unknown` (the callers' rendering of `""`), not name it."""
        with mock.patch.dict(os.environ, {"RS_SYNTHETIC_HEAD": "1", "RS_SOURCE_COMMIT": "", "RS_COMMIT": ""}):
            self.assertEqual(self.mod.source_commit(self.root), "")
            self.assertEqual(self.mod.source_commit(self.root, short=True), "")

    def test_without_the_synthetic_marker_the_exports_are_ignored(self):
        """Only the runner's marker turns the exports on: a stray `RS_COMMIT`
        on a developer checkout cannot rename a record's commit."""
        head = self.mod.git(self.root, "rev-parse", "HEAD")
        with mock.patch.dict(os.environ, {"RS_SYNTHETIC_HEAD": "0", "RS_SOURCE_COMMIT": "c0ffee"}):
            self.assertEqual(self.mod.source_commit(self.root), head)

    def test_fleet_lines_need_a_job_and_name_no_path(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("EDA_JOB_ID", None)
            self.assertEqual(self.mod.fleet_run_lines(), [])
        env = {"EDA_JOB_ID": "rs-20261208T030000Z-s00", "RS_COMMIT": "c0ffee", "RS_SRC_SHA256": "ab" * 32}
        with mock.patch.dict(os.environ, env):
            lines = self.mod.fleet_run_lines()
        self.assertEqual(len(lines), 3)
        self.assertIn("`rs-20261208T030000Z-s00`", lines[1])
        self.assertIn(f"`{'ab' * 32}`", lines[2])
        self.assertIn("`c0ffee`", lines[2])
        self.assertNotIn("/", "\n".join(lines))


class RequireKltTests(unittest.TestCase):
    """`klt_env.require_klt` is the one pinned-build `klt` bootstrap shared by
    the DRC, LVS and parasitics runners (issues #1203, #1367)."""

    PIN = {
        "klt_last_verified_commit": "deadbeef",
        "klt_install": "klayout-tools==0.6.0",
        "klayout_package": "0.30.1",
    }

    @classmethod
    def setUpClass(cls):
        if str(LAYOUT_DIR) not in sys.path:
            sys.path.insert(0, str(LAYOUT_DIR))
        cls.mod = load_module("klt_env_require_klt", KLT_ENV)

    def _identity(self, commit, dirty=False):
        return subprocess.CompletedProcess(
            ["/bin/klt"], 0, json.dumps({"git_commit": commit, "dirty": dirty}), ""
        )

    def _require(self, commit, pin_path=None, dirty=False):
        with (
            mock.patch.object(self.mod.shutil, "which", return_value="/bin/klt"),
            mock.patch(
                "subprocess.run", return_value=self._identity(commit, dirty)
            ) as probe,
        ):
            result = self.mod.require_klt(pin_path)
        probe.assert_called_once_with(
            ["/bin/klt", "version", "--format", "json"],
            capture_output=True,
            text=True,
            cwd=str(REPO),
        )
        return result

    def test_the_pinned_build_is_returned_with_the_pin(self):
        with tempfile.TemporaryDirectory() as td:
            pin_path = Path(td) / "toolchain.json"
            pin_path.write_text(json.dumps(self.PIN), encoding="utf-8")
            self.assertEqual(
                self._require("deadbeef", str(pin_path)), ("/bin/klt", self.PIN)
            )

    def test_default_pin_path_is_the_layout_pin(self):
        with mock.patch.object(
            self.mod, "load_toolchain_pin", return_value=self.PIN
        ) as loader:
            self.assertEqual(self._require("deadbeef"), ("/bin/klt", self.PIN))
        loader.assert_called_once_with(str(LAYOUT_DIR / "toolchain.json"))

    def test_another_build_is_refused_with_the_install_command(self):
        with mock.patch.object(self.mod, "load_toolchain_pin", return_value=self.PIN):
            with self.assertRaises(self.mod.ToolingError) as ctx:
                self._require("0123abcd")
        message = str(ctx.exception)
        self.assertIn("0123abcd", message)
        self.assertIn("deadbeef", message)
        self.assertIn("pip install 'klayout-tools==0.6.0'", message)
        self.assertIn("--with klayout==0.30.1", message)

    def test_the_pinned_commit_is_refused_unless_the_build_is_clean(self):
        for dirty in (True, None):
            with (
                self.subTest(dirty=dirty),
                mock.patch.object(
                    self.mod, "load_toolchain_pin", return_value=self.PIN
                ),
            ):
                with self.assertRaises(self.mod.ToolingError) as ctx:
                    self._require("deadbeef", dirty=dirty)
                self.assertIn(f"dirty: {dirty!r}", str(ctx.exception))

    def test_an_unusable_pinned_commit_is_a_tooling_error(self):
        """A `null` pin must not match a `klt` that reports a `null` commit."""
        for commit in (None, ""):
            pin = {**self.PIN, "klt_last_verified_commit": commit}
            with (
                self.subTest(commit=commit),
                mock.patch.object(self.mod, "load_toolchain_pin", return_value=pin),
                mock.patch.object(self.mod.shutil, "which", return_value="/bin/klt"),
                mock.patch("subprocess.run", return_value=self._identity(commit)),
            ):
                with self.assertRaises(self.mod.ToolingError) as ctx:
                    self.mod.require_klt()
                self.assertIn("pins no usable git_commit", str(ctx.exception))

    def test_missing_klt_raises_tooling_error(self):
        with (
            mock.patch.object(self.mod, "load_toolchain_pin", return_value=self.PIN),
            mock.patch.object(self.mod.shutil, "which", return_value=None),
        ):
            with self.assertRaises(self.mod.ToolingError) as ctx:
                self.mod.require_klt()
        message = str(ctx.exception)
        self.assertIn("no `klt` on PATH", message)
        # None of these runners has a `--klt` option.
        self.assertNotIn("--klt", message)
        self.assertIn("uvx --from 'klayout-tools==0.6.0'", message)

    def test_the_runners_exit_tooling_on_a_wrong_commit(self):
        """A non-pinned `klt` is a tooling problem (1), never a layout
        mismatch (2) -- issue #1367."""
        drc = load_module("drc_wrong_klt", LAYOUT_DIR / "drc" / "run_drc.py")
        lvs = load_module("lvs_wrong_klt", LAYOUT_DIR / "lvs" / "run_lvs.py")
        para = load_module("para_wrong_klt", RUN_EXTRACT_PARASITICS)
        with tempfile.TemporaryDirectory() as td:
            fake = Path(td) / "klt"
            fake.write_text(
                "#!/bin/sh\necho '{\"git_commit\": \"0123abcd\"}'\n", encoding="utf-8"
            )
            fake.chmod(0o755)
            for name, runner in (("drc", drc), ("lvs", lvs), ("para", para)):
                err = io.StringIO()
                with (
                    self.subTest(runner=name),
                    mock.patch.dict(os.environ, {"PATH": td}),
                    mock.patch.object(sys, "argv", [name, "--check"]),
                    redirect_stderr(err),
                ):
                    self.assertEqual(runner.main(), self.mod.EXIT_TOOLING)
                    self.assertIn("0123abcd", err.getvalue())

    def test_a_relative_path_entry_runs_the_verified_klt_from_any_cwd(self):
        """The runners launch `klt` with the repo root as `cwd`, where a
        relative path can name another installation."""
        with tempfile.TemporaryDirectory() as td:
            for name, commit in (("caller", "deadbeef"), ("other", "0123abcd")):
                fake = Path(td) / name / ".venv" / "bin" / "klt"
                fake.parent.mkdir(parents=True)
                fake.write_text(
                    "#!/bin/sh\n"
                    f"echo '{{\"git_commit\": \"{commit}\", \"dirty\": false}}'\n",
                    encoding="utf-8",
                )
                fake.chmod(0o755)
            start = os.getcwd()
            self.addCleanup(os.chdir, start)
            os.chdir(Path(td) / "caller")
            with (
                mock.patch.dict(os.environ, {"PATH": ".venv/bin"}),
                mock.patch.object(
                    self.mod, "load_toolchain_pin", return_value=self.PIN
                ),
            ):
                found = (self.mod.require_klt()[0], self.mod.find_klt())
            os.chdir(Path(td) / "other")
            for klt in found:
                self.assertTrue(os.path.isabs(klt), klt)
                self.assertEqual(
                    self.mod.klt_identity(klt)["git_commit"], "deadbeef"
                )
            os.chdir(start)

    def test_a_drc_record_stamps_the_build_that_wrote_its_reports(self):
        """One executable, two packages: a relative `PYTHONPATH` entry selects
        another build from the caller's directory than from the repo root,
        where the reports are written."""
        drc = load_module("drc_relative_pythonpath", LAYOUT_DIR / "drc" / "run_drc.py")
        pinned, other = "deadbeef", "0123abcd"
        for installed, in_caller_dir in ((pinned, other), (other, pinned)):
            with (
                self.subTest(installed=installed),
                tempfile.TemporaryDirectory() as td,
            ):
                root = Path(td)
                fake = root / "bin" / "klt"
                fake.parent.mkdir()
                fake.write_text(
                    f"#!{sys.executable}\n"
                    "import json, sys\n"
                    "try:\n"
                    "    from kltbuild import COMMIT\n"
                    "except ImportError:\n"
                    f"    COMMIT = {installed!r}\n"
                    "print(json.dumps({'git_commit': COMMIT, 'dirty': False,\n"
                    "    'status': 'clean', 'rule_counts': {}, 'violation_count': 0,\n"
                    "    'dbu_um': 0.001, 'provenance': {'klt_git_commit': COMMIT}}))\n",
                    encoding="utf-8",
                )
                fake.chmod(0o755)
                source = root / "caller" / "src" / "kltbuild.py"
                source.parent.mkdir(parents=True)
                source.write_text(f"COMMIT = {in_caller_dir!r}\n", encoding="utf-8")
                reports, records = root / "reports", root / "records"
                env = {
                    "PATH": f"{fake.parent}{os.pathsep}{os.environ['PATH']}",
                    "PYTHONPATH": "src",
                    "PYTHONDONTWRITEBYTECODE": "1",
                }
                start = os.getcwd()
                os.chdir(root / "caller")
                try:
                    with (
                        mock.patch.dict(os.environ, env),
                        mock.patch.object(sys, "argv", ["run_drc"]),
                        mock.patch.dict(
                            drc.require_klt.__globals__,
                            {"load_toolchain_pin": lambda path: self.PIN},
                        ),
                        mock.patch.object(drc, "REPORTS_DIR", str(reports)),
                        mock.patch.object(drc, "RECORDS_DIR", str(records)),
                        redirect_stdout(io.StringIO()),
                        redirect_stderr(io.StringIO()),
                    ):
                        code = drc.main()
                finally:
                    os.chdir(start)
                if installed != pinned:
                    self.assertEqual(code, self.mod.EXIT_TOOLING)
                    self.assertFalse(reports.exists())
                    self.assertFalse(records.exists())
                    continue
                (slot,) = reports.iterdir()
                stamp = json.loads((slot / "toolchain.json").read_text())
                written = {
                    json.loads(path.read_text())["provenance"]["klt_git_commit"]
                    for path in slot.glob("*.drc.json")
                }
                self.assertEqual({stamp["klt_git_commit"]}, written)
                self.assertEqual(written, {pinned})

    def test_an_lvs_record_stamps_the_build_that_wrote_its_comparisons(self):
        """The LVS half of the DRC case above, run from outside the repo.
        Extraction is stubbed: it already runs from the repo root."""
        lvs = load_module("lvs_relative_pythonpath", LAYOUT_DIR / "lvs" / "run_lvs.py")
        pinned, other = "deadbeef", "0123abcd"
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            fake = root / "bin" / "klt"
            fake.parent.mkdir()
            fake.write_text(
                f"#!{sys.executable}\n"
                "import json\n"
                "try:\n"
                "    from kltbuild import COMMIT\n"
                "except ImportError:\n"
                f"    COMMIT = {pinned!r}\n"
                "print(json.dumps({'git_commit': COMMIT, 'dirty': False,\n"
                "    'status': 'match', 'mismatch_count': 0, 'category_counts': {},\n"
                "    'provenance': {'klt_git_commit': COMMIT}}))\n",
                encoding="utf-8",
            )
            fake.chmod(0o755)
            source = root / "caller" / "src" / "kltbuild.py"
            source.parent.mkdir(parents=True)
            source.write_text(f"COMMIT = {other!r}\n", encoding="utf-8")
            reports, records = root / "reports", root / "records"
            env = {
                "PATH": f"{fake.parent}{os.pathsep}{os.environ['PATH']}",
                "PYTHONPATH": "src",
                "PYTHONDONTWRITEBYTECODE": "1",
            }
            start = os.getcwd()
            os.chdir(root / "caller")
            try:
                with (
                    mock.patch.dict(os.environ, env),
                    mock.patch.object(sys, "argv", ["run_lvs"]),
                    mock.patch.dict(
                        lvs.require_klt.__globals__,
                        {"load_toolchain_pin": lambda path: self.PIN},
                    ),
                    mock.patch.object(lvs, "run_extract", return_value=({}, "", [])),
                    mock.patch.object(
                        lvs, "run_block_extract", return_value=({}, "", [])
                    ),
                    mock.patch.object(lvs, "REPORTS_DIR", str(reports)),
                    mock.patch.object(lvs, "RECORDS_DIR", str(records)),
                    redirect_stdout(io.StringIO()),
                    redirect_stderr(io.StringIO()),
                ):
                    lvs.main()
            finally:
                os.chdir(start)
            (slot,) = reports.iterdir()
            stamp = json.loads((slot / "toolchain.json").read_text())
            written = {
                json.loads(path.read_text())["provenance"]["klt_git_commit"]
                for path in slot.glob("*.lvs.json")
            }
            self.assertEqual(stamp["klt_git_commit"], pinned)
            self.assertEqual(written, {pinned})

    def test_a_relative_pdk_root_selects_the_callers_install(self):
        """`klt pdk find` is launched from the repo root; `PDK_ROOT` is the
        caller's."""
        with tempfile.TemporaryDirectory() as td:
            caller = Path(td).resolve() / "caller"
            (caller / "pdks").mkdir(parents=True)
            fake = caller / "klt"
            fake.write_text(
                f"#!{sys.executable}\n"
                "import json, os\n"
                "root = os.path.abspath(os.environ['PDK_ROOT'])\n"
                "if not os.path.isdir(root):\n"
                "    root = '/fallback'\n"
                "print(json.dumps({'root': root}))\n",
                encoding="utf-8",
            )
            fake.chmod(0o755)
            start = os.getcwd()
            os.chdir(caller)
            try:
                with (
                    mock.patch.dict(os.environ, {"PDK_ROOT": "./pdks"}),
                    mock.patch.object(self.mod, "pdk_pin_error", return_value=None),
                ):
                    found = self.mod.resolve_pdk(str(fake))
                    self.assertEqual(os.environ["PDK_ROOT"], "./pdks")
            finally:
                os.chdir(start)
            self.assertEqual(found["root"], str(caller / "pdks"))

    def test_a_klt_name_not_on_path_is_never_read_from_the_current_directory(self):
        with tempfile.TemporaryDirectory() as td:
            stray = Path(td) / "klt"
            stray.write_text("#!/bin/sh\n", encoding="utf-8")
            stray.chmod(0o755)
            empty = Path(td) / "empty"
            empty.mkdir()
            start = os.getcwd()
            self.addCleanup(os.chdir, start)
            os.chdir(td)
            resolve = partial(
                self.mod.resolve_klt,
                self.PIN,
                fields=(("git_commit", "deadbeef"),),
                toolchain_path="toolchain.json",
                hint="",
            )
            with (
                mock.patch.dict(os.environ, {"PATH": str(empty)}),
                mock.patch("subprocess.run", return_value=self._identity("deadbeef"))
                as probe,
            ):
                with self.assertRaises(self.mod.ToolingError) as ctx:
                    resolve("klt")
                probe.assert_not_called()
                self.assertIn("pip install 'klayout-tools==0.6.0'", str(ctx.exception))
                self.assertEqual(
                    resolve("./klt")[0], os.path.join(os.getcwd(), "./klt")
                )
            os.chdir(start)

    def test_a_klt_without_the_version_command_gets_the_install_hint(self):
        failed = subprocess.CompletedProcess(
            ["/bin/klt"], 2, "", "invalid choice: 'version'"
        )
        with (
            mock.patch.object(self.mod, "load_toolchain_pin", return_value=self.PIN),
            mock.patch.object(self.mod.shutil, "which", return_value="/bin/klt"),
            mock.patch("subprocess.run", return_value=failed),
        ):
            with self.assertRaises(self.mod.ToolingError) as ctx:
                self.mod.require_klt()
        message = str(ctx.exception)
        self.assertIn("invalid choice: 'version'", message)
        self.assertIn("pip install 'klayout-tools==0.6.0'", message)
        self.assertIn("uvx --from 'klayout-tools==0.6.0'", message)

    def test_missing_or_corrupt_toolchain_json_raises_tooling_error(self):
        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / "absent.json"
            corrupt = Path(td) / "corrupt.json"
            corrupt.write_text("{not valid json", encoding="utf-8")
            for label, bad_path in (("missing", missing), ("corrupt", corrupt)):
                with self.subTest(case=label):
                    with self.assertRaises(self.mod.ToolingError) as ctx:
                        self.mod.require_klt(str(bad_path))
                    self.assertIn(str(bad_path), str(ctx.exception))

    def test_a_pin_without_the_commit_or_install_keys_is_a_tooling_error(self):
        for absent in ("klt_last_verified_commit", "klt_install"):
            pin = {k: v for k, v in self.PIN.items() if k != absent}
            with (
                self.subTest(absent=absent),
                mock.patch.object(self.mod, "load_toolchain_pin", return_value=pin),
            ):
                with self.assertRaises(self.mod.ToolingError) as ctx:
                    self.mod.require_klt()
                self.assertIn(absent, str(ctx.exception))

    def test_the_runners_turn_pin_load_failures_into_exit_tooling(self):
        drc = load_module("drc_pin_err", LAYOUT_DIR / "drc" / "run_drc.py")
        lvs = load_module("lvs_pin_err", LAYOUT_DIR / "lvs" / "run_lvs.py")
        para = load_module("para_pin_err", RUN_EXTRACT_PARASITICS)
        klt_env_mod = sys.modules["klt_env"]

        for exc in (
            FileNotFoundError("missing layout/toolchain.json"),
            json.JSONDecodeError("bad json", "{", 1),
        ):
            with (
                self.subTest(exc=type(exc).__name__),
                mock.patch.object(
                    klt_env_mod, "load_toolchain_pin", side_effect=exc
                ),
            ):
                for label, argv, call in (
                    ("drc", ["run_drc.py", "--check"], drc.main),
                    ("lvs", ["run_lvs.py", "--check"], lvs.main),
                    ("lvs-regen-manifest", ["run_lvs.py", "--regen-manifest"], lvs.main),
                    ("para-check", ["run_extract_parasitics.py", "--check"], para.main),
                    (
                        "para-regen-manifest",
                        ["run_extract_parasitics.py", "--regen-manifest"],
                        para.main,
                    ),
                ):
                    err = io.StringIO()
                    with (
                        self.subTest(runner=label),
                        mock.patch.object(sys, "argv", argv),
                        redirect_stderr(err),
                    ):
                        self.assertEqual(call(), klt_env_mod.EXIT_TOOLING)
                    self.assertTrue(err.getvalue().strip())


class LayoutRunnerKltBootstrapTests(unittest.TestCase):
    """AST guard (issue #1203): the `layout/toolchain.json` runners delegate
    the pinned-build `klt` bootstrap to `klt_env.require_klt` and
    `--verify-generators` to `klt_env.run_verify_generators`."""

    TOOLCHAIN_RUNNERS = (
        (LAYOUT_DIR / "drc" / "run_drc.py", 1, True),
        (LAYOUT_DIR / "lvs" / "run_lvs.py", 2, True),
        (RUN_EXTRACT_PARASITICS, 2, False),
    )

    @staticmethod
    def _called_names(tree: ast.AST) -> list[str]:
        names: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name):
                    names.append(node.func.id)
                elif isinstance(node.func, ast.Attribute):
                    names.append(node.func.attr)
        return names

    @staticmethod
    def _imported_names(tree: ast.AST) -> set[str]:
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name)
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    imported.add(node.module)
                for alias in node.names:
                    imported.add(alias.name)
        return imported

    def test_runners_delegate_bootstrap_and_verify_generators(self):
        for path, expected_require_calls, has_verify_generators in self.TOOLCHAIN_RUNNERS:
            rel = str(path.relative_to(REPO))
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            calls = self._called_names(tree)
            imports = self._imported_names(tree)
            defs = {
                node.name
                for node in ast.walk(tree)
                if isinstance(node, ast.FunctionDef)
            }
            with self.subTest(runner=rel):
                self.assertEqual(
                    calls.count("require_klt"),
                    expected_require_calls,
                    f"{rel}: expected {expected_require_calls} require_klt() call(s)",
                )
                self.assertNotIn("_require_klt", defs, rel)
                for forbidden in (
                    "toolchain_pin",
                    "load_toolchain_pin",
                    "find_klt",
                    "resolve_klt",
                    "control_cells",
                    "verify_generators",
                ):
                    self.assertNotIn(forbidden, imports, f"{rel} still imports {forbidden}")
                    self.assertNotIn(forbidden, calls, f"{rel} still calls {forbidden}")
                if has_verify_generators:
                    self.assertIn("run_verify_generators", imports, rel)
                    self.assertEqual(calls.count("run_verify_generators"), 1, rel)


class VerifyLayoutDigestTests(unittest.TestCase):
    """`klt_env.verify_layout_digest` is the one pre-run layout-digest gate
    of the two `cases.json` report runners (issue #1211): `main()` refuses to
    mint a record against geometry `cases.json` no longer describes."""

    @classmethod
    def setUpClass(cls):
        if str(LAYOUT_DIR) not in sys.path:
            sys.path.insert(0, str(LAYOUT_DIR))
        cls.mod = load_module("klt_env_verify_layout_digest", KLT_ENV)

    def test_matching_digest_is_returned(self):
        with tempfile.TemporaryDirectory() as td:
            gds = Path(td) / "layout" / "top.gds"
            gds.parent.mkdir()
            gds.write_bytes(b"gds bytes")
            digest = hashlib.sha256(b"gds bytes").hexdigest()
            manifest = {"layout": "layout/top.gds", "layout_sha256": digest}
            self.assertEqual(self.mod.verify_layout_digest(manifest, td), digest)

    def test_moved_geometry_is_a_tooling_error_naming_what_is_at_stake(self):
        digest = hashlib.sha256(b"moved").hexdigest()
        zeros = "0" * 64
        manifest = {"layout": "layout/top.gds", "layout_sha256": zeros}
        for noun in ("report", "droop verdict"):
            with self.subTest(verdict_noun=noun), tempfile.TemporaryDirectory() as td:
                gds = Path(td) / "layout" / "top.gds"
                gds.parent.mkdir()
                gds.write_bytes(b"moved")
                kwargs = {} if noun == "report" else {"verdict_noun": noun}
                with self.assertRaises(self.mod.ToolingError) as ctx:
                    self.mod.verify_layout_digest(manifest, td, **kwargs)
                self.assertEqual(
                    str(ctx.exception),
                    f"layout/top.gds sha256 {digest} != cases.json {zeros}. "
                    "The geometry moved; update cases.json deliberately and mint "
                    "a new record -- do not leave a "
                    f"{noun} describing a GDS this repo no longer holds.",
                )


class VerifyCommittedReportsTests(unittest.TestCase):
    """`klt_env.verify_committed_reports` is the one `--verify` loop of the
    two `cases.json` report runners (issue #1211): banner, layout digest,
    optional pre-checks, one `[ok]`/`[FAIL]` line per case, then the count on
    stderr and the exit code. The runner-specific half -- asserting one
    committed report -- is the callback; these tests drive it with a fake."""

    LAYOUT_OK = "  [ok] layout/top.gds sha256 matches cases.json\n"

    @classmethod
    def setUpClass(cls):
        if str(LAYOUT_DIR) not in sys.path:
            sys.path.insert(0, str(LAYOUT_DIR))
        cls.mod = load_module("klt_env_verify_committed_reports", KLT_ENV)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "layout").mkdir()
        (self.root / "layout" / "top.gds").write_bytes(b"gds bytes")
        self.digest = hashlib.sha256(b"gds bytes").hexdigest()
        self.manifest = {
            "layout": "layout/top.gds",
            "layout_sha256": self.digest,
            "cases": [{"name": "a"}, {"name": "b"}],
        }
        self.out, self.err = io.StringIO(), io.StringIO()

    def _banner(self, rec_id):
        return f"verifying committed reports in reports/{rec_id} (no klt needed)\n"

    def _verify(self, check, rec_id="rec-1", **overrides):
        kwargs = {
            "reports_dir": str(self.root / "reports"),
            "repo_root": str(self.root),
            "runner_rel": "layout/x/run_x.py",
            "check_committed_case": check,
            "ok_message": "\nx reports still hold",
        }
        kwargs.update(overrides)
        with redirect_stdout(self.out), redirect_stderr(self.err):
            return self.mod.verify_committed_reports(self.manifest, rec_id, **kwargs)

    def test_happy_path_prints_banner_digest_and_one_ok_line_per_case(self):
        seen = []

        def check(case, report_dir):
            seen.append((case["name"], report_dir))
            return []

        self.assertEqual(self._verify(check), self.mod.EXIT_OK)
        report_dir = str(self.root / "reports" / "rec-1")
        self.assertEqual(seen, [("a", report_dir), ("b", report_dir)])
        self.assertEqual(
            self.out.getvalue(),
            self._banner("rec-1") + self.LAYOUT_OK + "  [ok] a\n  [ok] b\n"
            "\nx reports still hold\n",
        )
        self.assertEqual(self.err.getvalue(), "")

    def test_moved_geometry_is_a_failure_naming_the_runner_to_re_run(self):
        self.manifest["layout_sha256"] = "0" * 64
        snapshots, checked = [], []
        expected = (
            f"layout/top.gds: sha256 {self.digest} != cases.json {'0' * 64} "
            "-- re-run layout/x/run_x.py"
        )

        def check(case, report_dir):
            checked.append(case["name"])
            return []

        def pre_checks(failures):
            snapshots.append(list(failures))

        self.assertEqual(self._verify(check, pre_checks=pre_checks), self.mod.EXIT_MISMATCH)
        self.assertEqual(snapshots, [[expected]])
        self.assertEqual(checked, ["a", "b"])
        self.assertEqual(self.out.getvalue(), self._banner("rec-1") + "  [ok] a\n  [ok] b\n")
        self.assertEqual(self.err.getvalue(), "\n1 failure(s)\n")

    def test_pre_check_failures_count_toward_the_exit_code(self):
        checked = []

        def pre_checks(failures):
            failures.append("budget record spec/x.md does not exist")

        def check(case, report_dir):
            checked.append(case["name"])
            return []

        self.assertEqual(self._verify(check, pre_checks=pre_checks), self.mod.EXIT_MISMATCH)
        self.assertEqual(checked, ["a", "b"])
        self.assertEqual(
            self.out.getvalue(),
            self._banner("rec-1") + self.LAYOUT_OK + "  [ok] a\n  [ok] b\n",
        )
        self.assertEqual(self.err.getvalue(), "\n1 failure(s)\n")

    def test_a_missing_committed_report_is_counted_but_gets_no_banner(self):
        def check(case, report_dir):
            if case["name"] == "a":
                return f"a: no committed report at {report_dir}/a.x.json"
            return []

        self.assertEqual(self._verify(check), self.mod.EXIT_MISMATCH)
        self.assertEqual(
            self.out.getvalue(), self._banner("rec-1") + self.LAYOUT_OK + "  [ok] b\n"
        )
        self.assertEqual(self.err.getvalue(), "\n1 failure(s)\n")

    def test_case_failures_are_bulleted_under_a_fail_banner_and_counted(self):
        def check(case, report_dir):
            return ["first", "second"] if case["name"] == "a" else []

        self.assertEqual(self._verify(check), self.mod.EXIT_MISMATCH)
        self.assertEqual(
            self.out.getvalue(),
            self._banner("rec-1") + self.LAYOUT_OK
            + "  [FAIL] a\n      - first\n      - second\n  [ok] b\n",
        )
        self.assertEqual(self.err.getvalue(), "\n2 failure(s)\n")

    def test_record_defaults_to_the_latest_slot(self):
        with mock.patch.object(self.mod, "latest_record", return_value="rec-latest") as latest:
            self.assertEqual(self._verify(lambda case, report_dir: [], rec_id=None), self.mod.EXIT_OK)
        latest.assert_called_once_with(str(self.root / "reports"))
        self.assertTrue(self.out.getvalue().startswith(self._banner("rec-latest")))

    def test_an_explicit_record_skips_the_latest_slot_lookup(self):
        with mock.patch.object(
            self.mod, "latest_record", side_effect=AssertionError("looked up the latest slot")
        ) as latest:
            self.assertEqual(
                self._verify(lambda case, report_dir: [], rec_id="rec-explicit"),
                self.mod.EXIT_OK,
            )
        latest.assert_not_called()
        self.assertTrue(self.out.getvalue().startswith(self._banner("rec-explicit")))


class PrepareReportRunTests(unittest.TestCase):
    """`klt_env.prepare_report_run` is the one pre-loop bootstrap of the two
    `cases.json` report runners (issue #1211): pin load, the runner's own
    `resolve_klt`, the layout-digest gate, the `--check`-guarded provenance
    record (#1007) and the `layout: ... klt: ...` header."""

    @classmethod
    def setUpClass(cls):
        if str(LAYOUT_DIR) not in sys.path:
            sys.path.insert(0, str(LAYOUT_DIR))
        cls.mod = load_module("klt_env_prepare_report_run", KLT_ENV)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "layout").mkdir()
        (self.root / "layout" / "top.gds").write_bytes(b"gds bytes")
        self.digest = hashlib.sha256(b"gds bytes").hexdigest()
        self.pin = {"klt_install": "klayout-tools==0.6.0"}
        self.pin_path = self.root / "toolchain.json"
        self.pin_path.write_text(json.dumps(self.pin), encoding="utf-8")
        self.manifest = {"layout": "layout/top.gds", "layout_sha256": self.digest}
        self.identity = {"git_commit": "abc1234", "version": "1.2.3"}
        self.resolved: list = []
        self.out = io.StringIO()

    def _resolve(self, pin, override):
        self.resolved.append((pin, override))
        return "/bin/klt", self.identity

    def _prepare(self, check=False, klt=None, **kwargs):
        with redirect_stdout(self.out):
            return self.mod.prepare_report_run(
                self.manifest,
                str(self.pin_path),
                self._resolve,
                argparse.Namespace(check=check, klt=klt),
                str(self.root),
                **kwargs,
            )

    def test_minting_resolves_the_pinned_build_and_stamps_the_record(self):
        with mock.patch.object(
            self.mod, "pinned_toolchain_record", return_value={"stamped": True}
        ) as record:
            got = self._prepare(klt="/override/klt", include_git_tag=True)
        self.assertEqual(self.resolved, [(self.pin, "/override/klt")])
        record.assert_called_once_with(
            "/bin/klt", self.pin, self.identity, str(self.root), include_git_tag=True
        )
        self.assertEqual(got, ("/bin/klt", self.identity, self.digest, {"stamped": True}))
        self.assertEqual(self.out.getvalue(), "layout: layout/top.gds   klt: 1.2.3\n")

    def test_the_default_omits_the_git_tag(self):
        with mock.patch.object(self.mod, "pinned_toolchain_record", return_value={}) as record:
            self._prepare()
        self.assertEqual(record.call_args.kwargs, {"include_git_tag": False})

    def test_an_identity_without_a_version_reads_unknown_in_the_header(self):
        self.identity = {"git_commit": "abc1234"}
        with mock.patch.object(self.mod, "pinned_toolchain_record", return_value={}):
            self._prepare()
        self.assertEqual(self.out.getvalue(), "layout: layout/top.gds   klt: unknown\n")

    def test_check_skips_the_record_but_still_prints_the_header(self):
        with mock.patch.object(
            self.mod,
            "pinned_toolchain_record",
            side_effect=AssertionError("--check built a record"),
        ) as record:
            klt, identity, layout_sha, toolchain = self._prepare(check=True)
        record.assert_not_called()
        self.assertEqual((klt, identity, layout_sha), ("/bin/klt", self.identity, self.digest))
        self.assertIsNone(toolchain)
        self.assertEqual(self.out.getvalue(), "layout: layout/top.gds   klt: 1.2.3\n")

    def test_moved_geometry_is_a_tooling_error_before_the_record_or_header(self):
        self.manifest["layout_sha256"] = "0" * 64
        with (
            mock.patch.object(self.mod, "pinned_toolchain_record") as record,
            self.assertRaises(self.mod.ToolingError) as ctx,
        ):
            self._prepare(verdict_noun="droop verdict")
        self.assertEqual(self.resolved, [(self.pin, None)])
        record.assert_not_called()
        self.assertEqual(self.out.getvalue(), "")
        message = str(ctx.exception)
        self.assertIn(f"layout/top.gds sha256 {self.digest} != cases.json {'0' * 64}", message)
        self.assertIn("do not leave a droop verdict describing a GDS", message)


class ReportRunnerBootstrapTests(unittest.TestCase):
    """AST guard (issue #1211): the two `cases.json` report runners delegate
    the `--verify` loop to `klt_env.verify_committed_reports` and the pre-loop
    bootstrap to `klt_env.prepare_report_run`, and carry no copy of the text
    those two own."""

    REPORT_RUNNERS = (
        LAYOUT_DIR / "erc" / "run_erc.py",
        LAYOUT_DIR / "power" / "run_power.py",
    )

    def test_both_runners_delegate_verify_and_bootstrap_to_klt_env(self):
        for path in self.REPORT_RUNNERS:
            rel = str(path.relative_to(REPO))
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=str(path))
            calls = LayoutRunnerKltBootstrapTests._called_names(tree)
            imports = LayoutRunnerKltBootstrapTests._imported_names(tree)
            defs = {
                node.name
                for node in ast.walk(tree)
                if isinstance(node, ast.FunctionDef)
            }
            # Only string literals (including the literal segments of
            # f-strings) can open-code a log header; a typed parameter such
            # as `klt: str` in a signature is not one.
            literals_text = "\n".join(
                node.value
                for node in ast.walk(tree)
                if isinstance(node, ast.Constant) and isinstance(node.value, str)
            )
            with self.subTest(runner=rel):
                for helper in ("verify_committed_reports", "prepare_report_run"):
                    self.assertIn(helper, imports, f"{rel} does not import {helper}")
                    self.assertEqual(
                        calls.count(helper), 1, f"{rel}: expected exactly one {helper}() call"
                    )
                for retired in ("latest_record", "pinned_toolchain_record"):
                    self.assertNotIn(retired, imports, f"{rel} still imports {retired}")
                    self.assertNotIn(retired, calls, f"{rel} still calls {retired}")
                for literal in (
                    "verifying committed reports in",
                    "sha256 matches cases.json",
                    "failure(s)",
                    "   klt: ",
                ):
                    self.assertNotIn(
                        literal, literals_text, f"{rel} open-codes {literal!r}; that is klt_env's text"
                    )
                for kept in ("verify", "resolve_klt", "main", "write_record"):
                    self.assertIn(kept, defs, f"{rel} lost its public {kept}()")


if __name__ == "__main__":
    unittest.main()
