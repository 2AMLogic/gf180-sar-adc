#!/usr/bin/env python3
"""Record tests for `layout/adc-top/parasitics/run_extract_parasitics.py`
(issue #1255).

A record is public, permanent and append-only, so it identifies the
environment and never the machine (`sim/README.md` "Environment provenance"):
no `platform.platform()` string, no absolute `klt` path and no absolute PDK
root, neither in the PDK-binding line nor in the reproduction commands. The
host is `klt env-provenance`'s pseudonymous id; the PDK is known by variant,
open_pdks revision and discovery mechanism, its install located only relative
to the repo. `PUBLIC` is what `klt env-provenance emit` returns for a PDK
outside the repo, in the documented shape (the install path is
`{path: null, scope: external}`).

Every test finds the PDK under one distinctive local search root and gives
the host a platform string and the `klt` binary a path of their own. None of
the three may reach the record, while the `klt` version, the pin and the PDK
revision a reader needs to compare environments must. No `klt`, no PDK
needed:

    python3 -m unittest discover -s sim/tests -t sim/tests
"""

from __future__ import annotations

import contextlib
import io
import os
import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from _loadmod import load_module

REPO = Path(__file__).resolve().parents[2]

mod = load_module(
    "run_extract_parasitics_record",
    REPO / "layout" / "adc-top" / "parasitics" / "run_extract_parasitics.py",
)

REC_ID = "20261204-093000-abcdef12"
SYN_LOGIN = "synth_login_1255"
SYN_ROOT = f"/home/{SYN_LOGIN}/pdks"
SYN_PLATFORM = "Linux-9.9.9-synth-1255-x86_64"
SYN_KLT = f"/home/{SYN_LOGIN}/.local/bin/klt"
KLT_V = "klt 0.6.0"
PIN = "c622e8addb362491664d44ba4d717f354ca88bbd"
OPEN_PDKS = "open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"
BUNDLE = "307fa030469edc6d1f7b3b8fa42d10dc41d19525bad49cb26a8572bf45fa4918"
HOST_ID = "host-5e21c9b7"
NOT_COLLECTED = "`klt env-provenance emit` exited 2"
IDENTIFIERS = (SYN_ROOT, SYN_LOGIN, SYN_PLATFORM, SYN_KLT)

PUBLIC = {
    "schema_version": 1,
    "host_id": HOST_ID,
    "os": {"system": "Linux", "release": "7.0.0-1018-aws", "machine": "x86_64"},
    "python_version": "3.13.17",
    "klt_version": "0.10.1",
    "klayout_version": "0.30.13",
    "paths": {"pdk": {"path": None, "scope": "external"}},
}

MANIFEST = {
    "_pin_commit": PIN,
    "blocks": {
        "adc_top": {"gds": "../adc_top.gds", "top": "ADC_TOP"},
        "adc_tgate": {"gds": "../cells/adc_tgate.gds", "top": "ADC_TGATE"},
    },
}

NETLIST = (
    ".SUBCKT ADC_TOP vdd vss in out\n"
    "X$1 in vdd out vss nfet_03v3 L=0.28U W=10U\n"
    "X$2 in vdd out vdd pfet_03v3 L=0.28U W=20U\n"
    ".ENDS\n"
)


def _pdk(resolved_via=f"search root: {SYN_ROOT}", *, install=True) -> dict:
    return {
        "variant": "gf180mcuD",
        "version": OPEN_PDKS,
        "root": SYN_ROOT,
        "resolved_via": resolved_via,
        "install": (
            {"sha256": BUNDLE, "via": "artifact-broker", "synced": "2026-11-20T03:16:16Z"}
            if install
            else None
        ),
    }


def _text(pdk=None, **kwargs) -> str:
    """The record's lines joined, for a PDK at the distinctive root."""
    with mock.patch.object(mod, "klt_version", return_value=KLT_V), \
         mock.patch("platform.platform", return_value=SYN_PLATFORM):
        lines = mod._record_lines(REC_ID, SYN_KLT, MANIFEST, {}, pdk or _pdk(), **kwargs)
    return "\n".join(lines)


class RecordIdentifiesTheEnvironmentNeverTheMachine(unittest.TestCase):
    def setUp(self):
        self.text = _text(env_provenance=PUBLIC)

    def test_no_machine_identifier_reaches_the_record(self):
        for identifier in IDENTIFIERS:
            self.assertNotIn(identifier, self.text)

    def test_klt_version_pin_and_python_version_remain(self):
        self.assertIn(f"- **Toolchain**: klt `{KLT_V}`; pin `{PIN}`; python ", self.text)

    def test_host_is_the_klt_block(self):
        self.assertIn(
            "  - host id: `host-5e21c9b7` (Linux x86_64, release 7.0.0-1018-aws)",
            self.text,
        )
        self.assertIn(
            "- Environment provenance: `klt env-provenance` schema 1 — python 3.13.17, "
            "klt `0.10.1` (klayout 0.30.13)",
            self.text,
        )

    def test_pdk_is_found_by_mechanism_never_by_root(self):
        self.assertIn(
            f"`--pdk gf180mcuD` resolved via `klt pdk find` ({OPEN_PDKS}; found via `search root`; "
            f"install location `<outside repo>`; install bundle sha256 `{BUNDLE}`)",
            self.text,
        )

    def test_reproduction_commands_resolve_the_rerunning_hosts_root_once(self):
        block = self.text.split("```", 2)[1].split("\n", 1)[1]
        self.assertNotIn(SYN_ROOT, block)
        subprocess.run(["bash", "-n"], input=block, text=True, check=True)

        # Log each argument on its own line so an unquoted root fails the comparison.
        fake_klt = """
klt() {
    printf '%s\\n' "$@" >&2
    if [ "$1" = pdk ]; then printf '%s\\n' '{"root": "/rerun host/pdks"}'; fi
}
"""
        replay = subprocess.run(
            ["bash", "-eu"], input=fake_klt + block, text=True, capture_output=True, check=True
        )
        expected = ["pdk", "find", "--pdk", "gf180mcuD", "--format", "json"]
        for name, spec in MANIFEST["blocks"].items():
            expected.extend([
                "extract", spec["gds"], "--deck", "gf180mcu", "--parasitics",
                "--top", spec["top"], "-o", f"{name}.para.spice", "--format", "json",
                "--pdk", "gf180mcuD", "--pdk-root", "/rerun host/pdks",
            ])
        self.assertEqual(replay.stderr.splitlines(), expected)


class WithoutTheKltBlock(unittest.TestCase):
    """No `klt env-provenance` (none on PATH, an old klt, a refusal): the
    record says so and loses the host id and the PDK location. It never falls
    back to the platform string, the `klt` path or the install path."""

    def test_with_a_reason_the_record_says_so_and_names_no_identifier(self):
        text = _text(env_provenance=None, env_provenance_error=NOT_COLLECTED)
        self.assertIn(f"  - host id: not collected ({NOT_COLLECTED})", text)
        self.assertIn(f"install location not collected ({NOT_COLLECTED})", text)
        self.assertNotIn("Environment provenance:", text)
        self.assertNotIn(HOST_ID, text)
        for identifier in IDENTIFIERS:
            self.assertNotIn(identifier, text)

    def test_without_a_reason_it_still_names_no_identifier(self):
        text = _text()
        self.assertIn("  - host id: not collected\n", text)
        self.assertIn("install location not collected;", text)
        for identifier in IDENTIFIERS:
            self.assertNotIn(identifier, text)

    def test_versions_remain(self):
        text = _text(env_provenance=None, env_provenance_error=NOT_COLLECTED)
        self.assertIn(f"klt `{KLT_V}`; pin `{PIN}`", text)
        self.assertIn(f"({OPEN_PDKS}; found via `search root`; ", text)
        self.assertIn(f"install bundle sha256 `{BUNDLE}`", text)


class PdkWordingTests(unittest.TestCase):
    def test_discovery_label_is_the_mechanism_of_each_klt_label(self):
        for resolved_via, label in (
            (f"search root: {SYN_ROOT}", "search root"),
            ("search root: ~/.ciel", "search root"),
            ("PDK_ROOT environment variable", "PDK_ROOT environment variable"),
            ("--pdk-root flag", "--pdk-root flag"),
            (None, "unknown"),
            ("/home/someone/pdks", "unknown"),
        ):
            with self.subTest(resolved_via=resolved_via):
                text = _text(_pdk(resolved_via))
                self.assertIn(f"found via `{label}`;", text)
                self.assertNotIn("/home/someone", text)

    def test_install_location_follows_the_klt_block(self):
        for entry, shown in (
            ({"path": "pdk/gf180mcuD", "scope": "repo"}, "`pdk/gf180mcuD`"),
            ({"path": None, "scope": "external"}, "`<outside repo>`"),
            ({"path": None, "scope": "absent"}, "`<unresolved>`"),
        ):
            with self.subTest(entry=entry):
                provenance = dict(PUBLIC, paths={"pdk": entry})
                self.assertIn(f"install location {shown};", _text(env_provenance=provenance))

    def test_no_store_bundle_is_claimed_when_klt_reported_none(self):
        self.assertNotIn("install bundle", _text(_pdk(install=False), env_provenance=PUBLIC))


class RunCollectsTheBlockOnce(unittest.TestCase):
    """`run()` takes the block from `klt_env_provenance()` once, on the host
    that builds the record, and hands it to the record; it announces on
    stderr when there is none."""

    def _run(self, collected: tuple) -> tuple[str, object, str]:
        def extract_block(klt, name, spec, out_dir, pdk):
            Path(out_dir, f"{name}.para.spice").write_text(NETLIST, encoding="utf-8")
            Path(out_dir, f"{name}.extract.json").write_text("{}\n", encoding="utf-8")
            return {}

        with tempfile.TemporaryDirectory() as td, \
             mock.patch.multiple(
                 mod,
                 REPORTS_DIR=os.path.join(td, SYN_LOGIN, "reports"),
                 RECORDS_DIR=os.path.join(td, "records"),
             ), \
             mock.patch.object(
                 mod, "require_klt", return_value=(SYN_KLT, {"klt_last_verified_commit": PIN})
             ), \
             mock.patch.object(
                 mod, "load_manifest", return_value={"blocks": {"adc_top": MANIFEST["blocks"]["adc_top"]}}
             ), \
             mock.patch.object(mod, "resolve_pdk", return_value=_pdk()), \
             mock.patch.object(mod, "extract_block", side_effect=extract_block), \
             mock.patch.object(mod, "check_block", return_value=[]), \
             mock.patch.object(mod, "record_id", return_value=REC_ID), \
             mock.patch.object(mod, "klt_version", return_value=KLT_V), \
             mock.patch.object(mod, "klt_env_provenance", return_value=collected) as collect, \
             mock.patch("platform.platform", return_value=SYN_PLATFORM), \
             contextlib.redirect_stdout(io.StringIO()), \
             contextlib.redirect_stderr(io.StringIO()) as err:
            rc = mod.run(check_only=False)
            text = (Path(td) / "records" / f"{REC_ID}.md").read_text(encoding="utf-8")
            call = collect.call_args
        self.assertEqual(rc, mod.EXIT_OK)
        collect.assert_called_once()
        return text, call, err.getvalue()

    def test_unreadable_netlist_path_goes_only_to_stderr(self):
        read_disposition = mod.body_terminal_disposition

        def remove_then_read(path, top):
            Path(path).unlink()
            return read_disposition(path, top)

        with mock.patch.object(mod, "body_terminal_disposition", side_effect=remove_then_read):
            text, _, stderr = self._run((PUBLIC, ""))
        self.assertIn("| `adc_top` | (unreadable) | | | |", text)
        self.assertNotIn(SYN_LOGIN, text)
        self.assertNotIn("[Errno", text)
        self.assertIn(f"/{SYN_LOGIN}/reports/{REC_ID}/adc_top.para.spice", stderr)

    def test_the_block_is_collected_from_the_repo_root_with_the_resolved_root(self):
        text, call, stderr = self._run((PUBLIC, ""))
        self.assertEqual(
            call, mock.call(shlex.join([SYN_KLT]), mod.REPO_ROOT, {"pdk": Path(SYN_ROOT)})
        )
        self.assertNotIn("environment provenance not collected", stderr)
        self.assertIn("  - host id: `host-5e21c9b7`", text)
        self.assertIn("install location `<outside repo>`", text)
        for identifier in IDENTIFIERS:
            self.assertNotIn(identifier, text)

    def test_an_uncollected_block_is_announced_and_recorded_as_absent(self):
        text, _, stderr = self._run((None, NOT_COLLECTED))
        self.assertIn(
            f"note: environment provenance not collected ({NOT_COLLECTED}); the record carries "
            "no host id and no PDK location",
            stderr,
        )
        self.assertIn(f"host id: not collected ({NOT_COLLECTED})", text)
        self.assertNotIn(HOST_ID, text)
        for identifier in IDENTIFIERS:
            self.assertNotIn(identifier, text)


if __name__ == "__main__":
    unittest.main()
