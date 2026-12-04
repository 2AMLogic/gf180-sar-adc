#!/usr/bin/env python3
"""Run `klt extract --parasitics` on the adc-top blocks and mint an
append-only evidence record.

This is issue #17's Scope item 1: parasitic extraction of the DRC/LVS-clean
`layout/adc-top/` block to a netlist, done reproducibly with the extraction
path (tool, command, version) recorded so an outside reader can re-run it and
reach the same numbers. It is the parasitic-extraction half of the flow
`layout/lvs/run_lvs.py` stood up for LVS (issue #51): the same `klt extract`
verb, the same commit-pinned toolchain (`../../toolchain.json`), the same
append-only evidence discipline -- with the `--parasitics` flag turned on, so
the written netlist additionally carries the first-order lumped RC the
schematic-equivalent LVS extraction deliberately omits.

From layout/adc-top/parasitics/, the following commands reproduce the netlists:

    pdk_root=$(klt pdk find --pdk gf180mcuD --format json | python3 -c 'import json, sys; print(json.load(sys.stdin)["root"])')
    klt extract ../adc_top.gds   --deck gf180mcu --parasitics --top ADC_TOP   \
        --pdk gf180mcuD --pdk-root "${pdk_root:?}" -o adc_top.para.spice --format json
    klt extract ../adc_block.gds --deck gf180mcu --parasitics --top ADC_BLOCK \
        --pdk gf180mcuD --pdk-root "${pdk_root:?}" -o adc_block.para.spice --format json
    klt extract ../cells/adc_tgate.gds --deck gf180mcu --parasitics          \
        --top ADC_TGATE --pdk gf180mcuD --pdk-root "${pdk_root:?}"          \
        -o adc_tgate.para.spice --format json

The block list is `cells.json`'s `blocks` map, not a constant here, so a new
target is a manifest entry plus its asserted counts. It carries whole blocks
(`adc_top`, `adc_block`) and drawn LEAF cells (`adc_tgate`) alike: the leaf is
there because `sim/extracted-delta-summary.md` SS6.3's post-layout
switch-R_on re-take needs a real extracted netlist of the drawn transmission
gate, and `layout/adc-top/cells/` is where the only standalone drawn cells
live.

`--pdk`/`--pdk-root` bind every extracted MOS device to the real PDK
subcircuit (`X ... nfet_03v3`/`pfet_03v3` -- verified directly, the exact
syntax `design/adc-top/adc_top.spice`'s own `.subckt`s use) instead of a
bare `M ... nfet` device-class card that cannot bind to `sm141064.ngspice`
at all. This closes the *model-name* half of the simulation-integration gap
described below. `resolve_pdk()` calls `klt pdk find --pdk gf180mcuD` the
same way `sim/harness/pdk.py` resolves `PDK_ROOT`/`PDK`, pinned to the
fleet-ratified `gf180mcuD` variant (`gf180-tmds-tx#9` DR-0006; this repo's
own `spec/decision-records/`) rather than whatever `gf180mcu*` variant the
host happens to have installed (issue #228: observed live resolving
`gf180mcuA` via ciel/volare instead). When `gf180mcuD` fails to resolve,
`resolve_pdk()` raises `ToolingError` and the run fails loudly instead of
silently degrading to bare `M ... nfet` device-class cards against an
unpinned or wrong-variant PDK.

What this script adds is the part that makes a run *evidence* rather than a
screenful of output:

  * it runs `klt extract` live on every invocation, so a run proves the verb
    itself, not a previously-cached netlist;
  * it **asserts** each block's extraction summary -- device_count, net_count,
    pin_count, the per-class device tally, and crucially that the `parasitics`
    block populated with the expected R/C counts -- against `cells.json`, so a
    deck that silently stops extracting the CDAC MiM caps as devices, or whose
    parasitic table stops populating, fails instead of looking green;
  * it verifies each source GDS's sha256 against `cells.json`, so a record
    provably belongs to the committed geometry, not something that happened to
    be lying around;
  * it re-hashes the written netlist and checks it against the extractor's own
    reported `netlist_sha256`, so the committed `.para.spice` is provably the
    file the summary describes;
  * it probes `klt`'s capabilities against `../../toolchain.json`'s
    `klt_required_commands` before running anything -- see that file for why
    this is a capability probe and not a version-string comparison;
  * it stamps the toolchain (`klt` version and pin, interpreter) and the repo
    git sha into the record, and identifies the host and the PDK install the
    way `sim/README.md` "Environment provenance" requires (#1255): a
    pseudonymous host id from `klt env-provenance`, and the PDK by variant,
    open_pdks revision and discovery mechanism -- never the `klt` path, the
    platform string or the install path;
  * it writes into a fresh `<record-id>` directory and refuses to overwrite an
    existing one, per this repo's append-only evidence rule.

WHAT THIS DOES NOT DO -- and why #17 is only partly closed by it. Producing
the parasitic netlist is Scope item 1. Scope items 2-5 (re-running the #13
testbench suite, the #14 Monte Carlo, and the schematic-vs-extracted delta
summary against it) need the extracted netlist to be *simulatable* by the
sim/ harness. The `--pdk` binding above closes the model-name half of that gap
(devices are `X ... nfet_03v3`/`pfet_03v3`, a drop-in against
`sm141064.ngspice`), but NOT all of it: every PMOS device's body (Nwell)
terminal still lands on an anonymous, un-biased net (gf180mcu's curated
extraction deck has no tap/well-label layer), not the `vdd` tie the schematic
assumes -- verified directly with a reproduced ngspice smoke test (a
one-PMOS-device extraction's anonymous body net settles to ~0 V against a
driven-low source, not 3.3 V). See README.md in this directory, section
"Extracted-netlist resimulation", for the full writeup and the filed upstream
issue (2AMLogic/klayout-tools#555). This runner produces and substantiates the
netlist that follow-up work (issue #89) consumes; it does not itself make a
spec-line claim.

Usage
-----
    python3 layout/adc-top/parasitics/run_extract_parasitics.py            # run, mint a record
    python3 layout/adc-top/parasitics/run_extract_parasitics.py --check    # run, assert, write nothing
    python3 layout/adc-top/parasitics/run_extract_parasitics.py --regen-manifest
                                                                           # rewrite cells.json's
                                                                           # counts + GDS hashes from a
                                                                           # live run (deliberate layout
                                                                           # change only)

Exit codes
----------
    0  every assertion matched (record written unless --check)
    1  tooling problem (klt missing/incomplete, klayout missing, bad manifest,
       GDS not found, ...)
    2  at least one assertion did not match (a summary field, a parasitic
       count, or a committed artifact's hash)
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
ADC_TOP_DIR = os.path.abspath(os.path.join(HERE, os.pardir))
LAYOUT_DIR = os.path.abspath(os.path.join(ADC_TOP_DIR, os.pardir))
REPO_ROOT = os.path.abspath(os.path.join(LAYOUT_DIR, os.pardir))

# klt_env.py lives in layout/ and owns the capability-checked `klt` bootstrap
# (`require_klt`) and provenance helpers shared across the layout/ runners.
sys.path.insert(0, LAYOUT_DIR)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO_ROOT, "sim"))
import remediate_extracted  # noqa: E402  (same directory; import-only)
from harness.pdk import discovery_method  # noqa: E402
from harness.report import (  # noqa: E402
    host_id_text,
    klt_env_provenance,
    pdk_location_text,
    provenance_line,
)
from klt_env import (  # noqa: E402  (import follows the sys.path setup above)
    EXIT_MISMATCH,
    EXIT_OK,
    EXIT_TOOLING,
    ToolingError,
    git,
    klt_version,
    load_manifest,
    record_id,
    require_klt,
    reserve_record_slot,
    resolve_pdk,
    sha256,
    write_record_text,
)

MANIFEST_PATH = os.path.join(HERE, "cells.json")
RECORDS_DIR = os.path.join(HERE, "records")
REPORTS_DIR = os.path.join(HERE, "reports")
DECK = "gf180mcu"


def extract_block(
    klt: str, name: str, spec: dict, out_dir: str, pdk: dict
) -> dict:
    """Run `klt extract --parasitics` for one block; return its JSON summary.

    Writes `<out_dir>/<name>.para.spice` and `<out_dir>/<name>.extract.json`,
    the latter with the path fields `published_summary()` stores.

    Passes `--pdk`/`--pdk-root` from `resolve_pdk()`, which makes `klt` bind
    every extracted MOS device to the real PDK subcircuit
    (`nfet_03v3`/`pfet_03v3` -- verified directly:
    `grep '^X' adc_top.para.spice` shows `X$1 ... nfet_03v3 L=... W=...`, the
    exact device syntax `design/adc-top/adc_top.spice`'s own `.subckt`s use)
    instead of the bare `M ... nfet` device-class card a `--deck`-only
    extraction writes. This closes the *model-name* half of the
    "simulation-integration gap" this directory's README describes -- see
    README.md's "Extracted-netlist resimulation" section for what it does
    *not* close (the open PMOS-body net, upstream
    2AMLogic/klayout-tools#555).
    """
    gds = os.path.normpath(os.path.join(HERE, spec["gds"]))
    if not os.path.isfile(gds):
        raise ToolingError(f"{name}: source GDS not found: {gds}")

    netlist_out = os.path.join(out_dir, f"{name}.para.spice")
    cmd = [
        klt,
        "extract",
        gds,
        "--deck",
        DECK,
        "--parasitics",
        "--top",
        spec["top"],
        "-o",
        netlist_out,
        "--format",
        "json",
        "--pdk",
        pdk["variant"],
        "--pdk-root",
        pdk["root"],
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise ToolingError(
            f"{name}: `klt extract` exited {proc.returncode}\n"
            f"  cmd: {' '.join(cmd)}\n  stderr: {proc.stderr.strip()}"
        )
    try:
        summary = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise ToolingError(f"{name}: klt did not emit JSON: {exc}") from exc
    if summary.get("error"):
        raise ToolingError(f"{name}: klt reported an error: {summary['error']}")

    # persist the summary next to the netlist
    with open(os.path.join(out_dir, f"{name}.extract.json"), "w", encoding="utf-8") as fh:
        json.dump(
            published_summary(summary, gds, netlist_out), fh, indent=2, sort_keys=True
        )
        fh.write("\n")

    summary["_netlist_path"] = netlist_out
    summary["_gds_path"] = gds
    return summary


def published_summary(summary: dict, gds: str, netlist_out: str) -> dict:
    """A copy of the extractor's summary whose path fields outlive the run.

    `klt` reports `netlist_path` as the absolute path it wrote this run, a
    netlist inside a staging directory that is deleted once the record is
    written, and `file` as this run's location of the GDS: an absolute
    checkout path on the pinned klt, a `{path, scope}` object on newer ones
    (issue #1262). The published copy stores both as plain strings -- `file`
    relative to the repository root, `netlist_path` relative to the summary's
    own directory -- so a reader of the archived `*.extract.json` can open
    both whatever `klt` version minted it. The summary itself keeps the run's
    absolute paths for the hash checks and the record's tables.
    """
    return {
        **summary,
        "file": os.path.relpath(gds, REPO_ROOT),
        "netlist_path": os.path.basename(netlist_out),
    }


def check_block(name: str, spec: dict, summary: dict, pdk: dict) -> list[str]:
    """Return a list of human-readable assertion failures for one block."""
    problems: list[str] = []
    expect = spec["expect"]

    # `--pdk`/`--pdk-root` are always passed (extract_block) -- confirm `klt`
    # actually bound it (summary["pdk"] populated) rather than silently falling
    # back to bare device-class cards, which would make the netlist unusable
    # against sm141064.ngspice without anyone noticing.
    if not summary.get("pdk"):
        problems.append(
            f"{name}: --pdk {pdk['variant']} was passed but the extraction "
            "summary's `pdk` field is empty -- the PDK binding did not take "
            "(netlist devices would be written as bare `M ... nfet` cards, "
            "not `X ... nfet_03v3`)"
        )

    gds = summary["_gds_path"]
    want_gds_sha = spec.get("gds_sha256")
    if want_gds_sha:
        got = sha256(gds)
        if got != want_gds_sha:
            problems.append(
                f"{name}: source GDS sha256 {got} != manifest {want_gds_sha} "
                f"(the committed geometry changed; re-baseline with --regen-manifest)"
            )

    # the netlist klt wrote is the artifact we commit -- prove it is the file
    # the summary describes.
    netlist = summary["_netlist_path"]
    got_netlist_sha = sha256(netlist)
    reported = summary.get("netlist_sha256")
    if reported and got_netlist_sha != reported:
        problems.append(
            f"{name}: written netlist sha256 {got_netlist_sha} != reported "
            f"netlist_sha256 {reported}"
        )

    for field in ("device_count", "net_count", "pin_count"):
        got = summary.get(field)
        want = expect.get(field)
        if got != want:
            problems.append(f"{name}: {field} = {got}, expected {want}")

    got_counts = summary.get("device_counts", {})
    for cls, want in expect.get("device_counts", {}).items():
        got = got_counts.get(cls)
        if got != want:
            problems.append(f"{name}: device_counts[{cls}] = {got}, expected {want}")
    extra = set(got_counts) - set(expect.get("device_counts", {}))
    if extra:
        problems.append(f"{name}: unexpected device classes extracted: {sorted(extra)}")

    para = summary.get("parasitics")
    if not isinstance(para, dict):
        problems.append(
            f"{name}: no `parasitics` block in the extraction summary -- "
            f"was --parasitics honored? (this is the whole point of this run)"
        )
    else:
        for field in ("r_count", "c_count"):
            got = para.get(field)
            want = expect.get("parasitics", {}).get(field)
            if got != want:
                problems.append(
                    f"{name}: parasitics.{field} = {got}, expected {want}"
                )
            elif not want:
                problems.append(
                    f"{name}: parasitics.{field} is {got} -- expected a "
                    f"nonzero count of extracted RC elements"
                )
        # `r_count`/`c_count` only assert the NUMBER of extracted RC
        # elements, not their VALUES -- issue #178 found live that this is
        # not enough: upstream `klayout-tools#764` ("model vertical-overlap
        # (crossover) coupling capacitance for --parasitics") changed how
        # `adc_top`/`adc_block`'s total extracted capacitance is computed
        # (some net-to-ground fringe area is now correctly attributed as
        # net-to-net coupling instead) WITHOUT changing `c_count` -- the
        # element count stayed identical while `total_capacitance_ff` moved
        # (`adc_top`: 5215.82fF -> 5154.95fF, adc_block: 5622.31fF ->
        # 5561.44fF, ~1.1-1.2% down; `adc_tgate`, small enough that no net
        # has two coupled conductors, was unaffected). `total_resistance_ohm`
        # was unaffected by that change in this repo's blocks but is
        # asserted here for the same reason: a magnitude regression with an
        # unchanged element count is exactly the "new shape masks a real
        # behavior change" gap `r_count`/`c_count` alone cannot catch.
        for field in ("total_resistance_ohm", "total_capacitance_ff"):
            got = para.get(field)
            want = expect.get("parasitics", {}).get(field)
            if got != want:
                problems.append(
                    f"{name}: parasitics.{field} = {got}, expected {want}"
                )
    return problems


def body_terminal_disposition(netlist_path: str, top: str) -> dict:
    """Where this block's MOS body terminals land, read off the written netlist.

    Recorded because it is the fact `layout/adc-top/parasitics/README.md` and
    `remediate_extracted.py` both turn on, and it moved with DR-0035 (issue
    #381): an untapped stream puts every PMOS body on an anonymous, un-pinned
    Nwell net, a tapped one reports the drawn `vdd`/`vss` tie directly. Stating
    it per-record means a reader can see which vintage a record belongs to
    without re-running anything -- and a silent regression (a tap deleted, a
    strap broken) shows up as a nonzero `anonymous` count in the next record.
    """
    text = open(netlist_path, encoding="utf-8").read()
    nl = remediate_extracted.parse(text, top)
    pins = set(nl.pins)
    out: dict = {"pfet": {}, "nfet": {}, "anonymous_nets": 0, "anonymous_terminals": 0}
    for card in nl.cards:
        kind = remediate_extracted._is_mos(card)
        if kind is None:
            continue
        body = remediate_extracted._hub(remediate_extracted._mos_terminals(card)[3])
        out[kind][body] = out[kind].get(body, 0) + 1
    anon = {
        net: n
        for kind in ("pfet", "nfet")
        for net, n in out[kind].items()
        if net not in pins and net not in remediate_extracted.SUPPLY_LIKE
    }
    out["anonymous_nets"] = len(anon)
    out["anonymous_terminals"] = sum(anon.values())
    return out


def _record_lines(
    rec_id: str,
    klt: str,
    manifest: dict,
    summaries: dict,
    pdk: dict,
    *,
    env_provenance: dict | None = None,
    env_provenance_error: str = "",
) -> list[str]:
    """The lines of one evidence record.

    The record identifies the environment and never the machine
    (`sim/README.md` "Environment provenance", #1255). `env_provenance` is
    what `klt_env_provenance()` collected on the host that mints the record
    and `env_provenance_error` the reason it is ``None``; without the block
    the record says so, and nothing falls back to the platform string, the
    `klt` path or the PDK install path. The reproduction commands resolve
    the PDK root on the host running them.
    """
    lines: list[str] = []
    a = lines.append
    a(f"# Record {rec_id}")
    a("")
    a(f"- **Record ID**: {rec_id}")
    a(
        "- **Claim**: issue #17 Scope item 1 -- parasitic extraction of the "
        "DRC/LVS-clean `layout/adc-top/` blocks (DR-0014 four-leg bottom-plate "
        "topology), plus every leaf cell `cells.json` names, to a netlist, "
        "with the extraction path recorded for "
        "reproducibility. This record substantiates that the extracted "
        "netlist EXISTS and belongs to the committed geometry; it makes NO "
        "spec-line performance claim (that needs the netlist to be "
        "simulatable -- see ../README.md, 'The simulation-integration gap')."
    )
    a("- **Netlist provenance**: extracted (`klt extract --parasitics`)")
    a(f"- **Extraction deck**: `{DECK}`")
    a(
        "- **Toolchain**: "
        f"klt `{klt_version(klt)}`; "
        f"pin `{manifest.get('_pin_commit', 'see ../../toolchain.json')}`; "
        f"python {platform.python_version()}"
    )
    a(f"  - host id: {host_id_text(env_provenance, env_provenance_error)}")
    if env_provenance:
        a(f"  {provenance_line(env_provenance)}")
    bundle = (pdk.get("install") or {}).get("sha256")
    a(
        f"- **PDK binding**: `--pdk {pdk['variant']}` resolved via "
        f"`klt pdk find` ({pdk['version']}; found via "
        f"`{discovery_method(pdk.get('resolved_via'))}`; install location "
        f"{pdk_location_text(env_provenance, env_provenance_error)}"
        + (f"; install bundle sha256 `{bundle}`" if bundle else "")
        + ") -- every "
        "extracted MOS device is written as `X ... nfet_03v3`/`pfet_03v3` "
        "(the real PDK subcircuit), not a bare `M ... nfet` class card. "
        "The body/Nwell terminal is reported per block in "
        "'Body-terminal disposition' below rather than asserted here in "
        "prose; see ../README.md 'Extracted-netlist resimulation'."
    )
    git_sha = git(REPO_ROOT, "rev-parse", "HEAD") or "unknown"
    a(f"- **Repo git sha**: `{git_sha}`")
    a("")
    a("## Extraction commands (reproducible)")
    a("")
    a("Run from `layout/adc-top/parasitics/`.")
    a("")
    a("```sh")
    variant = shlex.quote(pdk["variant"])
    a(
        f"pdk_root=$(klt pdk find --pdk {variant} --format json | "
        """python3 -c 'import json, sys; print(json.load(sys.stdin)["root"])')"""
    )
    for name, spec in manifest["blocks"].items():
        a(
            f"klt extract {shlex.quote(spec['gds'])} --deck {DECK} --parasitics "
            f"--top {shlex.quote(spec['top'])} -o {shlex.quote(name + '.para.spice')} --format json "
            f'--pdk {variant} --pdk-root "${{pdk_root:?}}"'
        )
    a("```")
    a("")
    a(
        "Run through `run_extract_parasitics.py`, which additionally asserts "
        "every field below against `cells.json` and refuses to overwrite an "
        "existing record directory."
    )
    a("")
    a("## Extracted summary (asserted against `cells.json`)")
    a("")
    a(
        "| block | top | devices | nets | pins | MiM caps | nfet | pfet | "
        "para R | para C | total R (Ω) | total C (fF) |"
    )
    a("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for name, summary in summaries.items():
        # A class the deck extracted NONE of is reported as 0, not `None`: the
        # leaf-cell target (`adc_tgate`) legitimately has no MiM capacitor, and
        # "0" is the honest reading of that row -- `None` reads like a missing
        # measurement.
        dc = summary.get("device_counts", {})
        para = summary.get("parasitics", {})
        a(
            f"| `{name}` | {summary.get('top')} | {summary.get('device_count')} "
            f"| {summary.get('net_count')} | {summary.get('pin_count')} "
            f"| {dc.get('cap_mim_2f0_m4m5_noshield', 0)} | {dc.get('nfet', 0)} "
            f"| {dc.get('pfet', 0)} | {para.get('r_count')} | {para.get('c_count')} "
            f"| {para.get('total_resistance_ohm')} "
            f"| {para.get('total_capacitance_ff')} |"
        )
    a("")
    a("## Body-terminal disposition (read off the written netlists)")
    a("")
    a(
        "Where every MOS body terminal lands. An *anonymous* body is one on "
        "neither a declared `.SUBCKT` pin nor a supply/substrate global -- the "
        "klayout-tools#555 gap `remediate_extracted.py` was written to patch. "
        "DR-0035's drawn n-well taps and tie straps close it in the layout "
        "(issue #381), so a post-2026-09-23 record reports zero; the count is "
        "stated per record so a later regression shows up here first."
    )
    a("")
    a("| block | PMOS bodies | NMOS bodies | anonymous nets | anonymous terminals |")
    a("|---|---|---|---|---|")
    for name, summary in summaries.items():
        try:
            disp = body_terminal_disposition(
                summary["_netlist_path"], manifest["blocks"][name]["top"]
            )
        except (OSError, ValueError) as exc:
            print(f"{name}: cannot read body-terminal disposition: {exc}", file=sys.stderr)
            a(f"| `{name}` | (unreadable) | | | |")
            continue
        fmt = lambda d: ", ".join(  # noqa: E731
            f"`{net}` x{n}" for net, n in sorted(d.items())
        ) or "none"
        a(
            f"| `{name}` | {fmt(disp['pfet'])} | {fmt(disp['nfet'])} "
            f"| {disp['anonymous_nets']} | {disp['anonymous_terminals']} |"
        )
    a("")
    a("## Artifacts in this record")
    a("")
    for name in summaries:
        a(
            f"- `reports/{rec_id}/{name}.para.spice` -- extracted netlist "
            "with RC parasitics"
        )
        a(
            f"- `reports/{rec_id}/{name}.extract.json` -- full structured "
            "extraction summary"
        )
    a(
        f"- `reports/{rec_id}/toolchain.json` -- the toolchain pin this run "
        "resolved against"
    )
    a("")
    a(
        "Append-only per `sim/README.md`'s evidence rule: this record is never "
        "overwritten. A later extraction (new geometry, new deck) mints a new "
        "`<record-id>` beside it."
    )
    a("")
    return lines


def run(check_only: bool) -> int:
    try:
        klt, pin = require_klt()
        manifest = load_manifest(MANIFEST_PATH)
        manifest["_pin_commit"] = pin.get("klt_last_verified_commit", "unknown")

        pdk = resolve_pdk(klt)

        summaries: dict = {}
        problems: list[str] = []
        with tempfile.TemporaryDirectory(prefix="para-extract-") as stage:
            for name, spec in manifest["blocks"].items():
                summary = extract_block(klt, name, spec, stage, pdk)
                summaries[name] = summary
                problems += check_block(name, spec, summary, pdk)

            if problems:
                print("ASSERTION FAILURES:", file=sys.stderr)
                for p in problems:
                    print(f"  - {p}", file=sys.stderr)
                return EXIT_MISMATCH

            if check_only:
                print(
                    "OK: every extraction assertion matched "
                    "(--check, nothing written)."
                )
                return EXIT_OK

            env_provenance, env_provenance_error = klt_env_provenance(
                shlex.join([klt]), REPO_ROOT, {"pdk": Path(pdk["root"])}
            )
            if env_provenance_error:
                print(
                    f"note: environment provenance not collected ({env_provenance_error}); "
                    "the record carries no host id and no PDK location",
                    file=sys.stderr,
                )

            rec_id = record_id(REPO_ROOT)
            out_dir = reserve_record_slot(rec_id, REPORTS_DIR, RECORDS_DIR)
            for name, summary in summaries.items():
                dst_netlist = os.path.join(out_dir, f"{name}.para.spice")
                shutil.move(os.path.join(stage, f"{name}.para.spice"), dst_netlist)
                shutil.move(
                    os.path.join(stage, f"{name}.extract.json"),
                    os.path.join(out_dir, f"{name}.extract.json"),
                )
                summary["_netlist_path"] = dst_netlist
            shutil.copyfile(
                os.path.join(LAYOUT_DIR, "toolchain.json"),
                os.path.join(out_dir, "toolchain.json"),
            )
            record_path = write_record_text(
                os.path.join(RECORDS_DIR, f"{rec_id}.md"),
                _record_lines(
                    rec_id,
                    klt,
                    manifest,
                    summaries,
                    pdk,
                    env_provenance=env_provenance,
                    env_provenance_error=env_provenance_error,
                ),
            )
    except (ToolingError, OSError, json.JSONDecodeError) as exc:
        print(f"ERROR (tooling): {exc}", file=sys.stderr)
        return EXIT_TOOLING

    print(f"OK: minted record {rec_id}")
    print(f"  record : {os.path.relpath(record_path, REPO_ROOT)}")
    print(f"  reports: {os.path.relpath(out_dir, REPO_ROOT)}/")
    return EXIT_OK


def regen_manifest() -> int:
    """Rewrite cells.json's asserted counts + GDS hashes from a live run."""
    try:
        klt, _pin = require_klt()
        manifest = load_manifest(MANIFEST_PATH)
        pdk = resolve_pdk(klt)
        with tempfile.TemporaryDirectory(prefix="para-regen-") as stage:
            for name, spec in manifest["blocks"].items():
                summary = extract_block(klt, name, spec, stage, pdk)
                gds = os.path.normpath(os.path.join(HERE, spec["gds"]))
                spec["gds_sha256"] = sha256(gds)
                spec["expect"] = {
                    "device_count": summary["device_count"],
                    "net_count": summary["net_count"],
                    "pin_count": summary["pin_count"],
                    "device_counts": summary["device_counts"],
                    "parasitics": {
                        "r_count": summary["parasitics"]["r_count"],
                        "c_count": summary["parasitics"]["c_count"],
                        "total_resistance_ohm": summary["parasitics"][
                            "total_resistance_ohm"
                        ],
                        "total_capacitance_ff": summary["parasitics"][
                            "total_capacitance_ff"
                        ],
                    },
                }
        with open(MANIFEST_PATH, "w", encoding="utf-8") as fh:
            json.dump(manifest, fh, indent=2)
            fh.write("\n")
    except (ToolingError, OSError, json.JSONDecodeError) as exc:
        print(f"ERROR (tooling): {exc}", file=sys.stderr)
        return EXIT_TOOLING

    print(f"regenerated {os.path.relpath(MANIFEST_PATH, REPO_ROOT)} from a live run.")
    return EXIT_OK


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="run, assert, write nothing")
    ap.add_argument(
        "--regen-manifest",
        action="store_true",
        help="rewrite cells.json counts + hashes from a live run (deliberate layout change)",
    )
    args = ap.parse_args()
    if args.regen_manifest:
        return regen_manifest()
    return run(check_only=args.check)


if __name__ == "__main__":
    sys.exit(main())
