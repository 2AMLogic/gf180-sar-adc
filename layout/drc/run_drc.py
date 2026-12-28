#!/usr/bin/env python3
"""Run the gf180mcu DRC deck over this repo's proof cells and mint an
append-only evidence record.

This is the reproducible invocation of `klt drc` for this repository. The
underlying command is deliberately unremarkable --

    klt drc <file> --deck gf180mcu --format json

-- and you can always run that by hand. What this script adds is the part
that makes a run *evidence* rather than a screenful of output:

  * it runs every proof cell in `cells/cells.json`, control cells and
    block-level cells alike -- see that manifest for each cell's `role` and
    its active `expect`/`expect_status`, the sole source of what is asserted;
  * it **asserts** each cell's reported `rule_counts` against the expected
    mapping in that manifest, so a run that silently stops catching the
    seeded violations fails instead of looking green;
  * on every cell that manifest marks `mim_contacts`, it runs the MiM
    bottom-plate contact check (`mim_contacts.py`, issue #1419) beside the
    deck and asserts its census: no Via3 on any MiM plate metal, every
    active plate contacted through a Via4 outside FuseTop, no dummy with a
    cut. Neither deck sees the Via3 that rule forbids. A Via3 planted on an
    active plate's Metal4 rim, on a scratch copy, must be reported;
  * it verifies the committed GDS hashes, so the report provably belongs to
    the committed geometry;
  * it probes `klt`'s own capabilities against `../toolchain.json`'s
    `klt_required_commands` before running anything (shared implementation
    in `../toolchain_pin.py`, used identically by `../lvs/run_lvs.py`) -- see
    that file for why this is a capability probe and not a version-string
    comparison;
  * it stamps the toolchain (klt version and path, klayout package version,
    interpreter, platform) and the repo's git sha into the record, because a
    DRC report means nothing without the deck version that produced it --
    the deck is upstream-owned and grows;
  * it writes into a fresh `<record-id>` directory and refuses to overwrite
    an existing one, per this repo's append-only evidence rule.

Usage
-----
    python3 layout/drc/run_drc.py            # run and mint a new record
    python3 layout/drc/run_drc.py --check    # run, assert, write nothing
    python3 layout/drc/run_drc.py --regen    # regenerate the GDS first
    python3 layout/drc/run_drc.py --verify-generators
                                            # prove the control-cell
                                            # generators still reproduce
                                            # the committed GDS (writes
                                            # nothing; issue #821)

Exit codes
----------
    0  every cell matched its expectation
    1  tooling problem (klt missing/incomplete, klayout missing, bad
       manifest, ...)
    2  at least one cell's report did not match its expectation, or a
       committed GDS hash did not match

Note that exit 0 does NOT mean "no violations": the positive-control cell is
*expected* to report violations. It means "the deck reported exactly what it
was supposed to report". `klt drc`'s own exit code (0 clean / 3 violations)
is recorded per cell but is not this script's exit code.

Requirements
------------
`klt` (2AMLogic/klayout-tools) on PATH with every verb in
`../toolchain.json`'s `klt_required_commands`; an interpreter with the pip
`klayout` package for `--regen`, `--verify-generators` and the MiM contact
check (`--verify-generators` needs no `klt` at all). Both
are headless; neither the KLayout GUI application nor the gf180mcu PDK
install is needed. See ../README.md.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
CELLS_DIR = os.path.join(HERE, "cells")
MANIFEST = os.path.join(CELLS_DIR, "cells.json")
REPORTS_DIR = os.path.join(HERE, "reports")
RECORDS_DIR = os.path.join(HERE, "records")
REPO_ROOT = os.path.abspath(os.path.join(HERE, os.pardir, os.pardir))
LAYOUT_DIR = os.path.abspath(os.path.join(HERE, os.pardir))

# `layout/` is a plain directory, not an installed package, and this script is
# run as `python3 layout/drc/run_drc.py` (sys.path[0] is layout/drc), so the
# shared pin module has to be put on the path explicitly.
if LAYOUT_DIR not in sys.path:
    sys.path.insert(0, LAYOUT_DIR)

from klt_env import (  # noqa: E402  (import follows the sys.path setup above)
    EXIT_MISMATCH,
    EXIT_OK,
    EXIT_TOOLING,
    ToolingError,
    add_issue_argument,
    author_line,
    case_failures_section,
    find_klayout_python,
    klt_version,
    load_manifest,
    record_id,
    require_klt,
    reserve_record_slot,
    run_generator_once,
    run_klt_report,
    run_verify_generators,
    sha256,
    timestamp_line,
    toolchain_record,
    toolchain_section,
    write_case_reports,
    write_record_text,
)


# --------------------------------------------------------------------------- #
# the run
# --------------------------------------------------------------------------- #


def regenerate(manifest: dict, python: str) -> None:
    launched: set[str] = set()
    for cell in manifest["cells"]:
        run_generator_once(cell, CELLS_DIR, python, launched)
        print(f"  regenerated {cell['gds']}")


def run_cell(
    klt: str, gds_path: str, deck: str, *, want_text: bool = True
) -> tuple[dict, str, int]:
    """Run `klt drc` for JSON (the contract) and, under `want_text`, again
    for text (a courtesy view, wanted by a record run only -- #1420).

    Invoked from the repo root with a repo-relative path, so the report's
    ``file`` field is portable: an absolute path would bake this machine's
    checkout location into committed evidence and make every report differ
    across machines for no reason.
    """
    rel_path = os.path.relpath(gds_path, REPO_ROOT)
    # Exit 3 is a valid report with violations.
    return run_klt_report(
        klt,
        "drc",
        (rel_path, "--deck", deck),
        (0, 3),
        label=gds_path,
        repo_root=REPO_ROOT,
        want_text=want_text,
    )


def check_cell(cell: dict, report: dict) -> list[str]:
    """Return a list of failure strings; empty means the cell matched."""
    failures = []

    expected_counts = cell["expect"]
    actual_counts = report.get("rule_counts", {})
    if actual_counts != expected_counts:
        failures.append(
            f"rule_counts mismatch: expected {expected_counts}, got {actual_counts}"
        )

    expected_status = cell["expect_status"]
    if report.get("status") != expected_status:
        failures.append(
            f"status mismatch: expected {expected_status!r}, "
            f"got {report.get('status')!r}"
        )

    expected_total = sum(expected_counts.values())
    if report.get("violation_count") != expected_total:
        failures.append(
            f"violation_count mismatch: expected {expected_total}, "
            f"got {report.get('violation_count')}"
        )

    # The deck this bring-up pins authors its thresholds in nanometres and
    # (in that release) does not rescale them by the stream's dbu, so a dbu
    # drift would silently redefine every threshold.
    if report.get("dbu_um") != 0.001:
        failures.append(f"unexpected dbu_um {report.get('dbu_um')} (want 0.001)")

    return failures


# --------------------------------------------------------------------------- #
# the MiM bottom-plate contact check (issue #1419)
# --------------------------------------------------------------------------- #
#
# `mim_contacts.py` re-states gf180mcu's `MIMTM.10` as geometry over the
# drawn layers, because neither deck sees a Via3 in the Metal4 ring outside
# FuseTop: the native rule only looks under FuseTop, the curated deck has no
# MIMTM.10 at all. It runs beside `klt drc` on every cell the manifest marks
# `mim_contacts`, with the census that manifest expects, and once per run on
# a scratch copy with one such Via3 planted, which it must report. Pure
# `klayout.db` -- run under the interpreter `find_klayout_python` finds, the
# same one `--regen` uses.

MIM_CONTACTS = os.path.join(HERE, "mim_contacts.py")


def run_mim_contacts(
    python: str, gds_path: str, cell_name: str | None, *, planted: str | None = None
) -> tuple[int, dict]:
    """Run `mim_contacts.py` on `gds_path` and return its exit code and census.

    With `planted`, the checker first writes that scratch copy with one Via3
    planted in an active plate's Metal4 rim and checks the copy instead -- the
    negative control. Both paths build the one checker command, so a new
    checker option cannot reach the cell under test and miss its control.
    """
    cmd = [python, MIM_CONTACTS, "--json"]
    if planted is not None:
        cmd += ["--plant-via3-on-rim", planted]
    if cell_name:
        cmd += ["--cell", cell_name]
    proc = subprocess.run([*cmd, gds_path], capture_output=True, text=True)
    if proc.returncode not in (0, 2):
        where = (
            f"control exit {proc.returncode}"
            if planted is not None
            else f"exit {proc.returncode} on {gds_path}"
        )
        raise ToolingError(f"mim_contacts.py {where}:\n{proc.stderr[-2000:]}")
    return proc.returncode, json.loads(proc.stdout)


def mim_contact_failures(cell: dict, result: dict) -> list[str]:
    failures = list(result["violations"])
    expect = cell["mim_contacts"]["expect"]
    counted = {k: v for k, v in result.items() if k not in ("violations", "exit_code")}
    if counted != expect:
        failures.append(f"mim_contacts census mismatch: expected {expect}, got {counted}")
    return failures


def mim_contact_control(python: str, gds_path: str, cell_name: str | None, work: str) -> dict:
    """Plant one Via3 in an active plate's Metal4 rim, outside FuseTop, on a
    scratch copy of `gds_path`, and require the check to report it."""
    planted = os.path.join(work, "mim_via3_control.gds")
    code, result = run_mim_contacts(python, gds_path, cell_name, planted=planted)
    result["exit_code"] = code
    result["passes"] = (
        code == 2
        and result["via3_on_virtual_plate"] == 1
        and any("MIMTM.10" in v for v in result["violations"])
    )
    return result


def write_record(
    rec_id: str,
    manifest: dict,
    results: list[dict],
    toolchain: dict,
    overall_ok: bool,
    issue: str | None = None,
    mim_control: dict | None = None,
) -> str:
    report_dir = reserve_record_slot(rec_id, REPORTS_DIR, RECORDS_DIR)
    record_path = os.path.join(RECORDS_DIR, f"{rec_id}.md")

    write_case_reports(report_dir, "drc", results, toolchain)
    for result in results:
        if result.get("mim_contacts") is not None:
            with open(
                os.path.join(report_dir, f"{result['name']}.mim_contacts.json"),
                "w",
                encoding="utf-8",
            ) as fh:
                json.dump(result["mim_contacts"], fh, indent=2, sort_keys=True)
                fh.write("\n")
    if mim_control is not None:
        with open(
            os.path.join(report_dir, "mim_via3_control.json"), "w", encoding="utf-8"
        ) as fh:
            json.dump(mim_control, fh, indent=2, sort_keys=True)
            fh.write("\n")

    lines = [
        f"# DRC record {rec_id}",
        "",
        "Append-only evidence record for the gf180mcu DRC flow "
        "(`layout/drc/`). Generated by `layout/drc/run_drc.py`; never edited "
        "in place -- a re-run mints a new record.",
        "",
        f"- **Record ID** — `{rec_id}`",
        "- **Claim** — the `klt drc` gf180mcu flow runs headless in this repo "
        "and reports exactly the violations its proof cells seed (and nothing "
        "on the layers it does not cover), and every MiM-bearing cell passes the "
        "`MIMTM.10` contact check in `mim_contacts.py`, which issue #1419 added.",
        "- **Geometry provenance** — synthetic proof cells built by the "
        "committed generators under `layout/drc/cells/`, via the `klayout.db` "
        "API. Not extracted from, and not representative of, this block's "
        "real layout. The MiM contact check runs on the block's own streams.",
        f"- **Deck** — `{manifest['deck']}` (upstream-owned curated subset; "
        "see the deck-coverage note in `layout/README.md`)",
        "- **Overall** — "
        + (
            "PASS (every cell's report matched its expected `rule_counts` and "
            "every MiM contact census matched)"
            if overall_ok
            else "FAIL (at least one cell's report did not match its expectation)"
        ),
    ]
    lines += toolchain_section(toolchain)

    lines += [
        "",
        "## Result",
        "",
        "| Cell | Role | Expected `rule_counts` | Reported `rule_counts` | "
        "`klt drc` exit | Match |",
        "|---|---|---|---|---|---|",
    ]
    for result in results:
        cell = result["cell"]
        lines.append(
            "| `{name}` | {role} | `{exp}` | `{act}` | {code} | {ok} |".format(
                name=result["name"],
                role=cell["role"],
                exp=json.dumps(cell["expect"]),
                act=json.dumps(result["report"].get("rule_counts", {})),
                code=result["exit_code"],
                ok="yes" if not result["failures"] else "**NO**",
            )
        )

    lines += [
        "",
        "`klt drc` exit codes: `0` clean, `3` violations found. The positive "
        "control is *supposed* to exit 3 — a `0` there would mean the deck "
        "stopped catching the seeded violations.",
        "",
        "## Artifacts",
        "",
        "| Cell | GDS | sha256 | JSON report | text report |",
        "|---|---|---|---|---|",
    ]
    for result in results:
        cell = result["cell"]
        lines.append(
            "| `{name}` | `cells/{gds}` | `{sha}` | "
            "`reports/{rid}/{name}.drc.json` | `reports/{rid}/{name}.drc.txt` |".format(
                name=result["name"],
                gds=cell["gds"],
                sha=result["sha256"],
                rid=rec_id,
            )
        )

    lines += case_failures_section(results)

    mim_results = [r for r in results if r.get("mim_contacts") is not None]
    if mim_results:
        lines += [
            "",
            "## MiM bottom-plate contact check (`mim_contacts.py`, from #1419)",
            "",
            "gf180mcu `MIMTM.10` re-stated as geometry: no Via3 may touch a MiM "
            "bottom plate's virtual plate or its whole Metal4 polygon, every active "
            "plate needs a Via4 contact outside FuseTop (`MIMTM.5`) enclosed by "
            "Metal4 (`MIMTM.2`), FuseTop enclosed by Metal4 (`MIMTM.3`), no dummy "
            "carries a cut, and a plate's top and bottom contacts reach different "
            "Metal5 polygons. Neither deck reports the Via3 this replaces: the "
            "native rule only looks under FuseTop, the curated deck has no "
            "MIMTM.10.",
            "",
            "| Cell | FuseTop plates | active / dummy | Via3 on plate metal | "
            "Via4 contacts outside FuseTop | active without contact | "
            "dummy with cut | shorted Metal5 | Match |",
            "|---|---:|---|---:|---:|---:|---:|---:|---|",
        ]
        for result in mim_results:
            m = result["mim_contacts"]
            bad = [f for f in result["failures"] if "mim_contacts" in f or "MIMTM" in f]
            lines.append(
                f"| `{result['name']}` | {m['fusetop_plates']} | "
                f"{m['active_plates']} / {m['dummy_plates']} | "
                f"{m['via3_on_bottom_metal']} | {m['via4_contacts_outside_fusetop']} | "
                f"{m['active_plates_without_contact']} | {m['dummy_plates_with_cut']} | "
                f"{m['shorted_top_and_bottom_metal5']} | "
                f"{'yes' if not bad else '**NO**'} |"
            )
        if mim_control is not None:
            verdict = (
                "was reported as a `MIMTM.10` finding"
                if mim_control["passes"]
                else "was **NOT** reported -- the check is blind to the defect it exists for"
            )
            lines += [
                "",
                f"**Negative control**: one Via3 planted on the Metal4 rim of an "
                f"active plate, outside FuseTop (`--plant-via3-on-rim`, copy of "
                f"`{mim_results[0]['name']}`): {mim_control['via3_on_virtual_plate']} "
                f"cut on the virtual plate, and it {verdict}. The compliant streams "
                "above are the positive control: the same check passes on them.",
                "",
                "Per-cell census: `reports/"
                + rec_id
                + "/<name>.mim_contacts.json`; the planted copy's: "
                "`reports/" + rec_id + "/mim_via3_control.json`.",
            ]

    lines += [
        "",
        "## Reproduce",
        "",
        "```bash",
        "python3 layout/drc/run_drc.py --check",
        "```",
        "",
        "`--check` runs the same assertions without minting a record. The "
        "JSON report is the stable contract; the `.txt` capture beside it is "
        "a courtesy view, not the source of truth.",
        "",
        timestamp_line(),
        author_line(issue),
        "",
    ]

    return write_record_text(record_path, lines)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__.splitlines()[0],
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="run the cells and assert expectations, but write no record",
    )
    parser.add_argument(
        "--regen",
        action="store_true",
        help="regenerate the proof-cell GDS from its generators first "
        "(needs the pip `klayout` package)",
    )
    parser.add_argument(
        "--verify-generators",
        action="store_true",
        help="regenerate each control cell into a temp dir and byte-compare "
        "against the committed GDS (issue #821; needs the pip `klayout` "
        "package but no `klt`, and writes nothing in the repo)",
    )
    add_issue_argument(parser)
    args = parser.parse_args()

    try:
        manifest = load_manifest(MANIFEST)

        if args.verify_generators:
            return run_verify_generators(manifest["cells"], CELLS_DIR)

        klt, pin = require_klt()
        version = klt_version(klt)

        if args.regen:
            print("regenerating proof cells:")
            regenerate(manifest, find_klayout_python())

        toolchain = (
            None if args.check else toolchain_record(klt, pin, REPO_ROOT, version)
        )

        results = []
        overall_ok = True
        deck = manifest["deck"]
        mim_python = None
        if any("mim_contacts" in cell for cell in manifest["cells"]):
            mim_python = find_klayout_python()
        mim_control = None

        print(f"deck: {deck}   klt: {version}")
        with tempfile.TemporaryDirectory() as work:
            for cell in manifest["cells"]:
                gds_path = os.path.join(CELLS_DIR, cell["gds"])
                if not os.path.exists(gds_path):
                    raise ToolingError(
                        f"{gds_path} missing -- run with --regen to build it"
                    )

                digest = sha256(gds_path)
                report, text, exit_code = run_cell(
                    klt, gds_path, deck, want_text=not args.check
                )
                failures = check_cell(cell, report)
                if digest != cell["sha256"]:
                    failures.append(
                        f"GDS sha256 mismatch: manifest says {cell['sha256']}, "
                        f"file is {digest}"
                    )

                mim = None
                if "mim_contacts" in cell:
                    spec = cell["mim_contacts"]
                    code, mim = run_mim_contacts(mim_python, gds_path, spec.get("cell"))
                    mim["exit_code"] = code
                    failures += mim_contact_failures(cell, mim)
                    if mim_control is None:
                        mim_control = mim_contact_control(
                            mim_python, gds_path, spec.get("cell"), work
                        )
                        if not mim_control["passes"]:
                            failures.append(
                                "negative control: a Via3 planted on the Metal4 "
                                "rim was not reported"
                            )
                if failures:
                    overall_ok = False

                results.append(
                    {
                        "name": cell["name"],
                        "cell": cell,
                        "report": report,
                        "text": text,
                        "exit_code": exit_code,
                        "sha256": digest,
                        "failures": failures,
                        "mim_contacts": mim,
                    }
                )

                status = "ok" if not failures else "FAIL"
                print(
                    f"  {cell['name']:<24} {report['status']:<10} "
                    f"{json.dumps(report.get('rule_counts', {})):<40} [{status}]"
                )
                if mim is not None:
                    print(
                        f"      mim_contacts: {mim['active_plates']} active plates, "
                        f"{mim['via3_on_bottom_metal']} Via3 on plate metal, "
                        f"{mim['active_plates_without_contact']} without a Via4 contact"
                    )
                for failure in failures:
                    print(f"      - {failure}")
            if mim_control is not None:
                verdict = "reported" if mim_control["passes"] else "MISSED"
                print(
                    f"  mim_contacts control: a Via3 planted on the Metal4 rim "
                    f"outside FuseTop was {verdict} ({mim_control['via3_on_virtual_plate']} "
                    "on the virtual plate)"
                )

        if args.check:
            print("--check: no record written")
        else:
            rec_id = record_id(REPO_ROOT)
            path = write_record(
                rec_id, manifest, results, toolchain, overall_ok, args.issue, mim_control
            )
            print(f"wrote {os.path.relpath(path, REPO_ROOT)}")

        return EXIT_OK if overall_ok else EXIT_MISMATCH

    except ToolingError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_TOOLING


if __name__ == "__main__":
    raise SystemExit(main())
