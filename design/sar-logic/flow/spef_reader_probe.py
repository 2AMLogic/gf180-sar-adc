#!/usr/bin/env python3
"""OpenSTA reader probe for the aliased timed nets of the routed `sar_ctrl_a`
macro (issue #1028's AC 2, made a driver by issue #1305).

    python3 design/sar-logic/flow/spef_reader_probe.py --receipt <spef-record-id>

The SPEF receipt (`sta_sar_ctrl_postroute.py --spef`) gates on what klt
reports of OpenSTA's reader: every design net annotated, and each driver's
unannotated pins. klt caps that listing at 20 entries, which cuts the
eleventh of the eleven aliased timed nets, so issue #1028 hand-wrote one
OpenSTA session that printed the whole listing (`report_net` per net) and
committed its transcript. This driver is that session, reproducible: it
reads the receipt, writes the same Tcl against the receipt's own SPEF, runs
`openroad` once, parses the transcript and commits it beside the receipt.

It is a reader probe and nothing else -- no gate reads it, it mints no
timing evidence, and its numbers are cited only as reader accounting. The
timing evidence is the receipt.

The probed nets are the DEF's own: every top-level pin named differently
from its net, with the instance output that drives it identified by the
Liberty -- the same identification `spef_audit`'s proof makes. klt's sample
of the same listing stops at 20 entries; this one does not.

What it refuses: a DEF, Verilog or GDS that is not the one the receipt read
(the probe must read the geometry the receipt qualified), a receipt that is
not ACCEPTED, a transcript it cannot parse, and -- as exit 1, with the two
files still written -- a reader listing that disagrees with the receipt's
own accounting (a pair of its sample missing, a driver other than the DEF's
aliased-net drivers, an unannotated driver the receipt did not class as
floating), or a probed net whose wire capacitance the reader did not keep.
The hand-written script would then have left the reader in a state klt's
generated script does not.

Needs `openroad` on `$PATH` and the PDK resolved as every flow here resolves
it. On a dispatch worker that is the Spot fleet's heavy image
(`design/sar-logic/flow/fleet/run_flows.py`); the Docker wrapper works too.

Writes, under `design/sar-logic/flow/sar_ctrl/reports/`:

  - `<rid>.mcu7t5v0.sar_ctrl.spef_reader_probe_tt.tcl`    the script it ran
  - `<rid>.mcu7t5v0.sar_ctrl.spef_reader_probe_tt.json`   the parsed transcript
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "design" / "sar-logic" / "flow"))

from flow_env import (  # noqa: E402
    CELL_LIBRARY,
    CLOCK_PERIOD_NS,
    LIB_TAG,
    REPORTS_DIR,
    liberty_path,
    record_id,
    sha256,
    source_commit,
)
import spef_audit  # noqa: E402

from sim.harness.pdk import PdkNotFound, find_pdk  # noqa: E402

ROUTED_DEF = "layout/adc-top/sar_ctrl/sar_ctrl.def"
#: The corner the probe reads at: the nominal one, as issue #1028's did.
PROBE_CORNER = "tt_025C_3v30"
#: The stem's corner tag, as the hand-written probe's file name carried it.
PROBE_TAG = PROBE_CORNER.split("_")[0]

BEGIN_ANNOTATION = "===PROBE_PARASITIC_ANNOTATION_BEGIN==="
END_ANNOTATION = "===PROBE_PARASITIC_ANNOTATION_END==="
BEGIN_NETS = "===PROBE_REPORT_NET_BEGIN==="
END_NETS = "===PROBE_REPORT_NET_END==="


class ProbeError(RuntimeError):
    pass


def aliased_drivers(def_, lib_pins: dict) -> dict[str, str]:
    """`{top-level pin: the instance output that drives its net}` for every
    DEF top-level pin named differently from its net -- the aliased timed
    nets. The direction comes from the Liberty, so the driver is identified
    the way `spef_audit`'s proof identifies it, and the set is the DEF's
    own: never a sample a tool capped."""
    out = {}
    for pin, net in sorted(def_.pins.items()):
        if pin == net:
            continue
        outputs = [
            f"{inst}/{p}" for inst, p in def_.nets[net]
            if inst != "PIN" and lib_pins[def_.components[inst]].get(p, "").startswith("output")
        ]
        if len(outputs) != 1:
            raise ProbeError(f"aliased net {net} (pin {pin}) has {len(outputs)} output drivers: {outputs}")
        out[pin] = outputs[0]
    if not out:
        raise ProbeError("the DEF has no top-level pin named differently from its net")
    return out


def script(spef: str, drivers: list[str]) -> str:
    """The OpenSTA Tcl: the design-loading steps of klt's generated
    post-route script (LEF, DEF, Liberty, the clock, the SPEF), then the
    reader's annotation listing and `report_net` for each driver's net."""
    return f"""\
set pdk_root $env(OPENROAD_PDK_ROOT)
set pdk $env(OPENROAD_PDK)
read_lef $pdk_root/$pdk/libs.ref/{CELL_LIBRARY}/techlef/{CELL_LIBRARY}__nom.tlef
read_lef $pdk_root/$pdk/libs.ref/{CELL_LIBRARY}/lef/{CELL_LIBRARY}.lef
read_def {ROUTED_DEF}
read_liberty $pdk_root/$pdk/libs.ref/{CELL_LIBRARY}/lib/{CELL_LIBRARY}__{PROBE_CORNER}.lib
set_cmd_units -time ns -capacitance fF
create_clock -name clk -period {CLOCK_PERIOD_NS} [get_ports clk]
read_spef {spef}
puts "{BEGIN_ANNOTATION}"
report_parasitic_annotation -report_unannotated
puts "{END_ANNOTATION}"
puts "{BEGIN_NETS}"
foreach p {{{' '.join(drivers)}}} {{
  report_net [get_full_name [get_nets -of_objects [get_pins $p]]]
}}
puts "{END_NETS}"
"""


def _between(transcript: str, begin: str, end: str, what: str) -> str:
    """The text between two markers; a missing marker at either end is an
    error, never the rest of the transcript read as the section."""
    head, sep, tail = transcript.partition(begin)
    if not sep:
        raise ProbeError(f"transcript carries no {what}: {begin} not found")
    body, sep, _ = tail.partition(end)
    if not sep:
        raise ProbeError(f"transcript carries no {what}: {end} not found")
    return body


_FOUND = re.compile(r"Found (\d+) (unannotated|partially unannotated) drivers?\.")


def parse_annotation(transcript: str) -> dict:
    """`report_parasitic_annotation -report_unannotated`'s listing: the
    unannotated drivers, and each partially unannotated driver with the pins
    the reader holds no parasitic for. A driver sits one space in; its pins
    two."""
    body = _between(transcript, BEGIN_ANNOTATION, END_ANNOTATION, "parasitic-annotation listing")
    unannotated: list[str] = []
    partial: list[list] = []
    section = None
    for line in body.splitlines():
        stripped = line.strip()
        m = _FOUND.match(stripped)
        if m:
            section = "unannotated" if m.group(2) == "unannotated" else "partially unannotated"
            continue
        if not stripped:
            continue
        depth = len(line) - len(line.lstrip(" "))
        if depth == 1:
            if section == "unannotated":
                unannotated.append(stripped)
            else:
                partial.append([stripped, []])
        elif depth >= 2 and partial:
            partial[-1][1].append(stripped)
    return {"unannotated_drivers": unannotated, "partially_unannotated_drivers": partial}


_NET = re.compile(r"^Net (\S+)$")
_CAP = re.compile(r"^ (Pin|Wire|Total) capacitance: ([\d.]+)$")
_PIN = re.compile(r"^ (\S+) (input|output|inout) \((\S+)\)(?: ([\d.]+))?")
_PORT = re.compile(r"^ (\S+) output port \(")


def parse_nets(transcript: str) -> dict:
    """`report_net` for each probed net: the capacitances the reader kept,
    its driver and its loads. Keyed by net name."""
    body = _between(transcript, BEGIN_NETS, END_NETS, "report_net listing")
    nets: dict[str, dict] = {}
    net = None
    part = None
    for line in body.splitlines():
        if not line.strip() or line.startswith(" Number of"):
            continue
        m = _NET.match(line)
        if m:
            net = {"pin_capacitance_ff": None, "wire_capacitance_ff": None, "total_capacitance_ff": None,
                   "driver": None, "driver_cell": None, "port": None, "loads": []}
            nets[m.group(1)] = net
            part = None
            continue
        if net is None:
            raise ProbeError(f"report_net line before any net header: {line!r}")
        if line in ("Driver pins", "Load pins"):
            part = line.split()[0].lower()
            continue
        if part == "load" and _PORT.match(line):
            net["port"] = line.split()[0]
            continue
        m = _CAP.match(line)
        if m:
            net[f"{m.group(1).lower()}_capacitance_ff"] = float(m.group(2))
            continue
        m = _PIN.match(line)
        if m and part:
            pin, direction, cell, cap = m.groups()
            capacitance = float(cap) if cap else None
            if cell == "port":
                net["port"] = pin
            elif part == "driver" and direction == "output":
                net["driver"], net["driver_cell"] = pin, cell
            else:
                net["loads"].append({"pin": pin, "cell": cell, "pin_capacitance_ff": capacitance})
            continue
        raise ProbeError(f"unparsed report_net line: {line!r}")
    return nets


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--receipt", required=True, metavar="SPEF-RECORD-ID",
                    help="id of the `sta_sar_ctrl_postroute.py --spef` record whose SPEF the probe reads")
    args = ap.parse_args()

    try:
        pdk = find_pdk()
    except PdkNotFound as exc:
        print(str(exc), file=sys.stderr)
        return 3
    audit_path = REPORTS_DIR / f"{args.receipt}.{LIB_TAG}.sta_postroute_spef.audit.json"
    if not audit_path.is_file():
        print(f"ERROR: no SPEF receipt {audit_path}", file=sys.stderr)
        return 1
    receipt = json.loads(audit_path.read_text())
    if receipt.get("verdict") != "ACCEPTED":
        print(f"ERROR: receipt {args.receipt} is {receipt.get('verdict')}, not ACCEPTED", file=sys.stderr)
        return 1
    spef = receipt["extraction"]["spef"]
    inputs = receipt["inputs_sha256"]
    # The probe must read the geometry the receipt qualified.
    for rel, want in inputs.items():
        got = sha256(REPO_ROOT / rel)
        if got != want:
            print(f"ERROR: {rel} hashes {got}, receipt {args.receipt} read {want}", file=sys.stderr)
            return 1
    corner = next(c for c in receipt["corners"] if c["corner"] == PROBE_CORNER)
    ann = corner["spef_annotation"]
    sample = ann.get("partially_unannotated_driver_sample") or []
    if not sample or len(sample) % 2:
        print(f"ERROR: receipt's partially-unannotated sample is not (driver, pin) pairs: {sample}", file=sys.stderr)
        return 1
    # The probed nets are the DEF's own aliased nets, drivers identified by
    # the Liberty -- the whole set, where klt's sample stops at 20 entries.
    try:
        def_ = spef_audit.parse_def((REPO_ROOT / ROUTED_DEF).read_text())
        lib_pins = spef_audit.parse_liberty_pins(
            liberty_path(pdk, PROBE_CORNER).read_text(), set(def_.components.values()))
        drivers_by_port = aliased_drivers(def_, lib_pins)
    except (ProbeError, OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    drivers = list(drivers_by_port.values())

    when = _dt.datetime.now(_dt.timezone.utc)
    rid = record_id(REPO_ROOT, when)
    stem = f"{rid}.{LIB_TAG}.sar_ctrl.spef_reader_probe_{PROBE_TAG}"
    tcl_path = REPORTS_DIR / f"{stem}.tcl"
    tcl_path.write_text(script(spef, drivers))
    proc = subprocess.run(
        ["openroad", "-no_init", "-exit", str(tcl_path.relative_to(REPO_ROOT))],
        cwd=REPO_ROOT, capture_output=True, text=True, check=False,
        env={**os.environ, "OPENROAD_PDK_ROOT": str(pdk.path.parent), "OPENROAD_PDK": pdk.variant},
    )
    transcript = proc.stdout
    if proc.returncode != 0:
        print(f"ERROR: openroad exited {proc.returncode}:\n{proc.stderr[-2000:]}", file=sys.stderr)
        return 1
    try:
        listing = parse_annotation(transcript)
        nets = parse_nets(transcript)
    except ProbeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    problems = []
    # The receipt's sample is capped; every pair it kept must be in the
    # reader's own listing, and that listing must name exactly the DEF's
    # aliased-net drivers -- the cap cut nothing but the tail.
    listed = {d: pins for d, pins in listing["partially_unannotated_drivers"]}
    if any(listed.get(d) != [p] for d, p in zip(sample[0::2], sample[1::2])):
        problems.append("a (driver, pin) pair of the receipt's sample is missing from the reader's listing")
    if sorted(listed) != sorted(drivers):
        problems.append(f"the reader's partially-unannotated drivers {sorted(listed)} are not the DEF's {sorted(drivers)}")
    want_unannotated = sorted((ann.get("floating_driver_sample") or []) + (ann.get("unannotated_driver_sample") or []))
    if sorted(listing["unannotated_drivers"]) != want_unannotated:
        problems.append(f"unannotated drivers {listing['unannotated_drivers']} are not the receipt's {want_unannotated}")
    for net, n in nets.items():
        port = n["port"]
        if drivers_by_port.get(port) != n["driver"]:
            problems.append(f"net {net}: reader driver {n['driver']} at port {port}, DEF {drivers_by_port.get(port)}")
        if not n["wire_capacitance_ff"] or n["wire_capacitance_ff"] <= 0:
            problems.append(f"net {net}: the reader kept no wire capacitance")

    record = {
        "schema": "gf180-sar-adc.spef-reader-probe/2",
        "record_id": stem,
        "issue": 1305,
        "_comment": [
            "Single-corner READER PROBE (issue #1028's AC 2, for the re-routed macro of issue #1305): what",
            "OpenSTA's reader kept for the aliased timed nets when it reads the qualified SPEF of the",
            "receipt named below. Not a qualification receipt; no gate reads it; cited only as reader",
            "accounting, never as timing evidence -- the timing evidence is the receipt.",
            "Produced by design/sar-logic/flow/spef_reader_probe.py from the committed DEF, Verilog and",
            "SPEF the receipt read (hashes below, re-checked before the run). The probed nets are the",
            "DEF's own aliased nets, every one; klt's sample of the same listing stops at 20 entries.",
        ],
        "receipt": {"record_id": f"{args.receipt}.{LIB_TAG}.sta_postroute_spef",
                    "audit_json": str(audit_path.relative_to(REPO_ROOT)), "audit_sha256": sha256(audit_path),
                    "spef": spef, "spef_sha256": receipt["extraction"]["spef_sha256"]},
        "aliased_nets": {pin: {"net": def_.pins[pin], "driver": drivers_by_port[pin]} for pin in drivers_by_port},
        "inputs_sha256": inputs,
        "liberty_sha256": f"sha256:{corner['liberty_sha256']}",
        "toolchain": {"openroad": next((l.strip() for l in transcript.splitlines() if l.startswith("OpenROAD ")), "unknown"),
                      "pdk": {"name": pdk.variant, "version": pdk.version, "source": pdk.discovery}},
        "corner": PROBE_CORNER,
        "run_at_utc": when.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source_commit": source_commit(REPO_ROOT),
        "parasitic_annotation": {**listing, "agrees_with_receipt": not problems},
        "report_net": nets,
        "tcl": str(tcl_path.relative_to(REPO_ROOT)),
        "tcl_sha256": sha256(tcl_path),
        "openroad_exit_code": proc.returncode,
        "openroad_stdout": transcript,
        "problems": problems,
    }
    json_path = REPORTS_DIR / f"{stem}.json"
    json_path.write_text(json.dumps(record, indent=2) + "\n")
    print(f"reader probe written to {json_path}")
    for net, n in nets.items():
        print(f"  {net}: wire {n['wire_capacitance_ff']} fF, pin {n['pin_capacitance_ff']} fF, "
              f"driver {n['driver']}, port {n['port']}")
    for problem in problems:
        print(f"ERROR: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
