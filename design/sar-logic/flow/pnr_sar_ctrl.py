#!/usr/bin/env python3
"""`klt place-and-route` driver for the synthesized `sar_ctrl_a` gate netlist
(DR-0023 follow-on (b), issue #274).

Issue #272 (`synth_sar_ctrl.py`, this file's own sibling) synthesized
`design/sar-logic/rtl/sar_ctrl.v` against `gf180mcu_fd_sc_mcu7t5v0` (the
library `design/sar-logic/rtl/README.md` chose) and committed the gate
netlist this script places and routes:
`design/sar-logic/flow/sar_ctrl/netlist/sar_ctrl.mcu7t5v0.synth.v`.

This script's whole job is to answer the question DR-0023's own
Consequences section deferred to this follow-on: does the ROUTED macro fit
inside the footprint `layout/adc-top/`'s floorplan already reserves and
rings for it (`layout/adc-top/gen_adc_top.py`'s `SAR_RESERVED_W`/
`SAR_RESERVED_H` constants), not just the raw synthesized cell area
`design/sar-logic/rtl/README.md`'s "Library choice" section already
compared against that reservation as a lower bound. Per `CLAUDE.md`
("no claim without a testbench" / append-only evidence), the answer is
recorded either way -- a macro that does NOT fit is exactly as reportable a
result as one that does.

## Deriving the reserved footprint without re-running the block generator

`layout/adc-top/gen_adc_top.py` draws the SAR-logic reserved region as a
guard-ringed box: an inner "digital_box" (`SAR_RESERVED_W` wide, unless the
analog core's own guard-ringed width divided by three is larger -- see that
module's own `digital_box = kdb.Box(...)` call -- by `SAR_RESERVED_H` tall)
enlarged by `GUARD_RING_W` on every side. Re-deriving `digital_box`'s exact
width the same way `gen_adc_top.py` does would mean re-running the full
analog-block generator (seconds of KLayout work, and a second, divergent
implementation of that formula to keep in sync). Instead this script inverts
the *committed* `layout/adc-top/area.json`'s own `areas_um2.sar_logic_reserved`
figure (the ring-enclosive area `gen_adc_top.py` itself reports,
regenerated and diffed byte-identical against `origin/main` at commit time
of this issue) algebraically, using only `gen_adc_top.py`'s two constants
this needs (`SAR_RESERVED_H`, `GUARD_RING_W`) rather than re-running the
generator:

    h_ring_um  = SAR_RESERVED_H_um + 2 * GUARD_RING_W_um
    w_ring_um  = area.json['areas_um2']['sar_logic_reserved'] / h_ring_um
    w_core_um  = w_ring_um - 2 * GUARD_RING_W_um
    h_core_um  = SAR_RESERVED_H_um

This self-corrects if `area.json` is ever regenerated at a different analog
core width (which drives `digital_box`'s own width via the `analog_ring.
width() // 3` term) -- this script never hardcodes the 199.21 x 40.0 um box
it measured at the commit this was built against, only the formula that
derives it from whatever `area.json` says today.

**`layout/adc-top/README.md`'s Area table's own "SAR-logic reserved region
incl. its ring" row is stale as of this issue** -- it still reads the
7,624 um^2 issue #274 itself was filed quoting (the value as of DR-0019's
unit-cap resize, issue #202/#196), but issue #223's later strap-corridor
re-derivation grew the analog core (and, through the `// 3` term above, the
reserved digital footprint with it) to the current, regenerated
`area.json` figure -- see that file's own git history
(`git log -p -- layout/adc-top/area.json`) for the exact commit. This
script and this issue's own evidence record use the CURRENT, re-verified
`area.json` figure (8,646.028 um^2 incl. ring / 7,968.4 um^2 core, at the
commit this ran against), not the stale cited number -- and this issue's
PR corrects that one stale table cell in the same change, per
`.claude/commands/loom/builder.md`'s "Re-Verify Date-Stamped Facts Before
Acting".

## Why the PDN is Metal1-`followpins` plus one VDD/VSS Metal4 strap pair, not the full platform grid

`platforms/gf180/openROAD/pdn/pdn_grid_strategy_7t_6M.cfg` (ORFS's own 7-track
PDN config, `The-OpenROAD-Project/OpenROAD-flow-scripts@master`, fetched
2026-09-14) straps Metal4 at a 44.8 um pitch and Metal5 at an 89.6 um pitch --
geometry sized for a full chip-scale block, not a 40 um-tall macro. Feeding
that config's Metal4/Metal5 stripes verbatim into `request.power.straps`
against this macro's own die height fails immediately
(`[ERROR PDN-0185] Insufficient width (39.20 um) to add straps on layer
Metal5 ...`) -- the strap's own declared width (4.48 um) plus its offset
(44.8 um) already exceeds the whole macro height. This script instead uses
just that same config's Metal1 `-followpins` stripe (`width 0.600 pitch
3.92 offset 0`, this macro's own row pitch) -- a plain row-rail PDN, which
is what `klt place-and-route` itself falls back to even when `request.power`
is omitted entirely for a `sky130_fd_sc_hd` design (the "row-rail fallback",
`docs/cli/place-and-route.md` issue #1442) -- the standard treatment for a
macro too small to host a multi-layer chip-level grid. `tapcell`/
`global_connect`/`filler_placement` all still run (this macro DOES get
well-tie/PG-pin/row-gap treatment), just with a single strap layer.

**Issue #485 repair.** Metal1 `followpins` alone left the five VDD row-rail
segments electrically disjoint (transistor-level LVS `mismatch`, issue #480).
The PDN therefore adds one VDD and one VSS vertical Metal4 strap
(`pitch 280 / width 1 / offset 20 um`: VDD at x = 20 um, VSS at x = 160 um),
each spanning every row, with `pdngen`'s plain Metal1<->Metal4 via stack. This
is macro-sized (2 straps, not the 44.8/89.6 um chip grid); `pdngen`'s strap
group width (141 um) plus offset fits the 199 um macro width. The x positions
are chosen clear of the IO pins (bottom edge, x ~ 58.8..140.6 um): the pin
placer skips a strap-overlapping slot but keeps no Metal4 spacing margin, and
a first attempt with pitch 40 um put a strap edge 0.04 um from a pin
(`metal4.space.1`). A Metal5 strap was tried first and fails in `pdngen`
(`PDN-0179`, unrepairable channels).

## Tap pitch: 15 um, the deck's own 5 V / 6 V reach (issue #1305)

The `gf180mcu` DRC deck enforces latch-up as DRM DF.13 / DF.14, the maximum
distance from a diffusion to a well / substrate tap, in two voltage columns.
Every 5 V standard-cell library's devices carry the `Dualgate` marker, so for
`gf180mcu_fd_sc_mcu7t5v0` the deck selects the 5 V / 6 V column, 15 um, as
`comp.tap_distance.nwell.mv.1` / `comp.tap_distance.psub.mv.1`. The request
knob is `power.tapcell.distance_um` (klt #3051), the `tapcell -distance`
pitch, and the response echoes it as `power.tapcell_distance_um`.

Until this issue the request named no pitch and took the built-in one, ORFS's
own `tapcell.tcl` value of 100 um on every klt up to #9238 (the later default
is 15 um, this same value). At 100 um a 199 x 40 um die carries 6 `filltie`
cells and the deck flagged 365 markers on the committed macro (183 nwell /
182 psub), every one on a logical cell -- the macro read `status: "ok"` with
0 route violations and failed the foundry rule on essentially every
diffusion, the same shape klt's own documentation records for its `gcd`.
The worst diffusion-to-tap distance measures at about half the pitch, so
`TAPCELL_PITCH_UM` (`flow_env`, 15) is both the deck's reach and a 2x margin.
The cost is `filltie` area, several times the 100 um run's 6 cells; the
record carries the placed count (`power.placed.tapcells`).

The record states both rule counts, and the driver exits 1 unless each reads
0 from a deck that evaluated it (`flow_env.tap_distance_counts`): the pitch
is the one DRC input this request controls, so the driver asserts what its
own knob produced, and a later re-route that regresses it cannot mint a
passing record. Measure the counts on the merged stream, never infer them
from the pitch. Other DRC families stay a warning, as before.

The deck's rule selects whole polygons (its D1 approximation), so the driver
also measures the DRM limit at every point with `klt tap-distance`, once per
rule, on the terms the deck names (COMP 22/0, Nwell 21/0, Nplus 32/0, Pplus
31/0): PCOMP inside Nwell against NCOMP inside Nwell, per well, and NCOMP
outside Nwell against PCOMP outside Nwell. Each run writes its response and
the record quotes the measured maximum with its error bound. The worst
distance came out near half the pitch on this macro: 7.0 um against the
15 um limit; the 100 um macro measured 49.5 um and failed both (a control
run of the same two commands on the superseded GDS, not a committed report).

## No SDC/STA claim

Like `synth_sar_ctrl.py`, this script names a `constraints.clock_period_ns`
only because `klt place-and-route` structurally requires one once
`target_stage` reaches `"place"` (CTS/timing-driven placement need a clock to
target) -- 62.5 ns (16 MHz), `spec/timing-budget-memo.md`'s own DR-0008/
DR-0003-derived nominal SAR clock at M=16, 1 MS/s (the memo's own stretch
case is 32 MHz/2 MS/s). This is deliberately generous relative to what real
signoff will ask for, and is NOT a timing-closure claim: DR-0023 follow-on
(c) (issue #275, SDC/STA closure) is the follow-on that actually derives and
asserts a signoff clock period. `worst_slack_ns`/`setup_violation_count`/
etc. are recorded in this run's evidence purely as informational context that
falls out of running the "route" stage at all, not as a claim this design
meets a real timing budget.

Cold-start invocation (PDK installed, `klt`/`openroad` on `$PATH` --
`openroad` has no apt/pip package; see `docs/cli/place-and-route.md`
"Installing OpenROAD" in the `klayout-tools` repo for the Docker-wrapper
recipe this issue's own evidence record used):

    python3 design/sar-logic/flow/pnr_sar_ctrl.py
    python3 design/sar-logic/flow/pnr_sar_ctrl.py --supersedes 20261015-221946-0a0ab20b.mcu7t5v0.pnr

`--supersedes` (issue #754) names the record this run replaces in the new
record's `Supersedes` line; a re-qualification under a new open_pdks pin
carries it, and names its Spot fleet job when run under `repo-script`.

Writes:

  - the request/response JSON + `klt drc` response:
                          design/sar-logic/flow/sar_ctrl/reports/<rid>.mcu7t5v0.pnr_*.json
  - the two `klt tap-distance` responses (issue #1305):
                          design/sar-logic/flow/sar_ctrl/reports/<rid>.mcu7t5v0.tap_distance_{nwell,psub}.json
  - the routed layout artifacts (DEF, merged GDS, as-built Verilog):
                          layout/adc-top/sar_ctrl/sar_ctrl.{def,gds,v}
  - an append-only evidence record:
                          design/sar-logic/flow/sar_ctrl/records/<rid>.mcu7t5v0.pnr.md
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "layout" / "adc-top"))
#: This directory too, for the shared `flow_env` module beside this file --
#: `design/sar-logic/flow/` is a plain directory, not an installed package,
#: the same situation `layout/drc/run_drc.py` handles for `klt_env`.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from sim.harness.pdk import Pdk, PdkNotFound, find_pdk  # noqa: E402

from flow_env import (  # noqa: E402  (import follows the sys.path setup above)
    CELL_LIBRARY,
    CLOCK_PERIOD_NS,
    CLOCK_PORT,
    LIB_TAG,
    OUT_DIR,
    RECORDS_DIR,
    REPORTS_DIR,
    TAPCELL_PITCH_UM,
    TAP_DISTANCE_RULES,
    TOP,
    add_supersedes_argument,
    fleet_run_lines,
    klt_version,
    record_id,
    run,
    run_klt_json,
    source_commit,
    supersedes_line,
    tap_distance_counts,
    working_tree_dirty,
    write_record,
)

CORNER = "tt_025C_3v30"

NETLIST = OUT_DIR / "netlist" / f"sar_ctrl.{LIB_TAG}.synth.v"
AREA_JSON = REPO_ROOT / "layout" / "adc-top" / "area.json"

LAYOUT_OUT_DIR = REPO_ROOT / "layout" / "adc-top" / "sar_ctrl"

#: `gen_adc_top.py`'s own reserved-footprint constants (DBU = 1 nm, i.e.
#: `* 0.001` converts to um) -- imported, not retyped, so this script cannot
#: silently drift from the generator that actually draws the footprint.
import gen_adc_top as _g  # noqa: E402

SAR_RESERVED_H_UM = _g.SAR_RESERVED_H * 0.001
GUARD_RING_W_UM = _g.GUARD_RING_W * 0.001

#: `platforms/gf180/openROAD/pdn/pdn_grid_strategy_7t_6M.cfg`'s own Metal1
#: `-followpins` stripe (`The-OpenROAD-Project/OpenROAD-flow-scripts@master`,
#: fetched 2026-09-14) -- see this module's own docstring, "Why the PDN is
#: Metal1-`followpins` only", for why the sibling Metal4/Metal5 stripes that
#: same file names are NOT used here.
POWER = {
    "power_net": "VDD",
    "ground_net": "VSS",
    # Issue #1305: the `tapcell -distance` pitch, the deck's own 5 V / 6 V
    # reach (DRM DF.13 / DF.14) -- see this module's own docstring, "Tap
    # pitch". Omitted, klt up to #9238 uses ORFS's 100 um and the routed
    # macro fails `comp.tap_distance.*.mv.1` on every logical cell.
    "tapcell": {"distance_um": TAPCELL_PITCH_UM},
    "straps": [
        {"layer": "Metal1", "width_um": 0.6, "pitch_um": 3.92, "offset_um": 0, "followpins": True},
        # Issue #485: one VDD and one VSS vertical Metal4 strap tie the Metal1 row
        # rails together. pitch 280 / offset 20 puts VDD at x=20 um and VSS at
        # x=160 um -- both clear of the IO pins (x ~ 58.8..140.6 um along the
        # bottom edge), which the pin placer does not keep a Metal4 spacing
        # margin from (pitch 40 put a strap edge 0.04 um from a pin).
        {"layer": "Metal4", "width_um": 1.0, "pitch_um": 280.0, "offset_um": 20.0},
    ],
    "connects": [],
}

#: `spec/timing-budget-memo.md` Sec "Sync vs. async and the clock
#: multiplier": DR-0008 ratifies M=16, 16 MHz @ 1 MS/s nominal (32 MHz @
#: 2 MS/s stretch). See this module's own docstring, "No SDC/STA claim".

SEED = 1

#: The per-point diffusion-to-tap measurements (issue #1305), one per deck
#: rule, as `klt tap-distance` arguments: subject, taps, and the island that
#: partitions the check. gf180mcuD layers: COMP 22/0, Nwell 21/0, Nplus 32/0,
#: Pplus 31/0 (the table `layout/erc/sar_ctrl.supply-spec.json` names too).
#: The n-well rule is graded per well (`--island 21/0`); the p-substrate has
#: no drawn well, so its rule is graded over the whole stream.
TAP_DISTANCE_CHECKS = (
    ("nwell", ("--subject", "22/0 & 21/0"), ("--taps", "32/0 & 21/0"), ("--island", "21/0")),
    ("psub", ("--subject", "22/0 - 21/0"), ("--taps", "31/0 - 21/0"), ()),
)


class PnrError(RuntimeError):
    """A place-and-route or DRC run failed, or its output failed a check."""


OWN_OUTPUT_PREFIXES = (
    "design/sar-logic/flow/sar_ctrl/",
    "layout/adc-top/sar_ctrl/",
)


def openroad_version() -> str:
    if shutil.which("openroad") is None:
        raise PnrError(
            "no `openroad` binary on $PATH -- `klt place-and-route` requires one. "
            "There is no apt/pip package; see klayout-tools' docs/cli/place-and-route.md "
            "\"Installing OpenROAD\" for the Docker-wrapper recipe this evidence record used."
        )
    result = run(REPO_ROOT, ["openroad", "-version"])
    return (result.stdout or result.stderr).strip()


def derive_reserved_footprint() -> dict:
    """Invert the committed `area.json`'s `sar_logic_reserved` figure into
    the ring-exclusive core box `digital_box` this run's floorplan targets --
    see this module's own docstring, "Deriving the reserved footprint"."""
    if not AREA_JSON.is_file():
        raise PnrError(f"{AREA_JSON} not found -- run layout/adc-top/gen_adc_top.py first")
    area = json.loads(AREA_JSON.read_text())
    ring_area_um2 = area["areas_um2"]["sar_logic_reserved"]
    h_ring_um = SAR_RESERVED_H_UM + 2 * GUARD_RING_W_UM
    w_ring_um = ring_area_um2 / h_ring_um
    w_core_um = w_ring_um - 2 * GUARD_RING_W_UM
    h_core_um = SAR_RESERVED_H_UM
    return {
        "ring_area_um2": ring_area_um2,
        "core_w_um": round(w_core_um, 6),
        "core_h_um": round(h_core_um, 6),
        "core_area_um2": round(w_core_um * h_core_um, 6),
    }


def build_request(pdk: Pdk, footprint: dict, req_path: Path) -> dict:
    w, h = footprint["core_w_um"], footprint["core_h_um"]
    request = {
        "schema": "klt.place_and_route.request/1",
        "engine": "openroad",
        "netlist": str(NETLIST),
        "hdl_toplevel": TOP,
        "pdk": {"cell_library": CELL_LIBRARY, "corner": CORNER},
        "floorplan": {
            "method": "explicit",
            "die_area_um": [0, 0, w, h],
            "core_area_um": [0, 0, w, h],
            "site": "GF018hv5v_mcu_sc7",
        },
        "io": {"layer_h": "Metal3", "layer_v": "Metal4"},
        "power": POWER,
        "constraints": {"clock_port": CLOCK_PORT, "clock_period_ns": CLOCK_PERIOD_NS},
        "seed": SEED,
        "target_stage": "route",
    }
    req_path.write_text(json.dumps(request, indent=2) + "\n")
    return request


def run_place_and_route(pdk: Pdk, req_path: Path) -> dict:
    return run_klt_json(
        REPO_ROOT, pdk, ["place-and-route", str(req_path)], error_cls=PnrError, label="klt place-and-route"
    )


def run_drc(pdk: Pdk, gds_path: Path) -> dict:
    # Exit 3 is "violations found" -- a verdict the caller reports, not a crash.
    return run_klt_json(
        REPO_ROOT,
        pdk,
        ["drc", str(gds_path), "--deck", "gf180mcu"],
        error_cls=PnrError,
        label="klt drc",
        ok_codes=(0, 3),
        pass_pdk=False,
    )


def run_tap_distance(pdk: Pdk, gds_path: Path, rule: str, subject: tuple, taps: tuple, extra: tuple) -> dict:
    # Exit 3 is "a point lies beyond the limit" -- a verdict, not a crash.
    return run_klt_json(
        REPO_ROOT,
        pdk,
        ["tap-distance", str(gds_path), *subject, *taps, *extra, "--max-distance-um", str(TAPCELL_PITCH_UM)],
        error_cls=PnrError,
        label=f"klt tap-distance ({rule})",
        ok_codes=(0, 3),
        pass_pdk=False,
    )


def tap_distance_line(checks: list[tuple[str, dict]] | None, rid: str = "") -> str:
    """The record's per-point bullet (issue #1305): for each `TAP_DISTANCE_CHECKS`
    response, its status and the measured maximum distance, as the tool
    reports them, and where each response is committed. `None` (no run) says
    so; it never reads as a pass."""
    if not checks:
        return (
            "- **Diffusion-to-tap distance, every point (`klt tap-distance`)**: not measured in this run."
        )
    rows = "; ".join(
        f"`{name}` {r.get('status', 'unknown')} ({r.get('violation_count', 'unknown')} point(s) beyond "
        f"{r.get('max_distance_um', TAPCELL_PITCH_UM)} um), max "
        f"{(r.get('measurement') or {}).get('measured_max_distance_um', 'unknown')} um"
        for name, r in checks
    )
    hashes = {r.get("input_hash") for _, r in checks}
    links = " / ".join(f"`{rid}.{LIB_TAG}.tap_distance_{name}.json`" for name, _ in checks)
    return (
        f"- **Diffusion-to-tap distance, every point (`klt tap-distance`, DRM limit "
        f"{TAPCELL_PITCH_UM} um)**: {rows}. Measured with an inscribed-polygon Minkowski sum "
        f"(error bound in each response), on `{hashes.pop() if len(hashes) == 1 else sorted(hashes)}`, "
        f"the same stream `klt drc` read. The deck's rule selects whole polygons; this measures "
        f"every point. Responses: {links}."
    )


def latch_up_line(response: dict, drc: dict) -> str:
    """The record's latch-up bullet (issue #1305): the pitch asked for, the
    pitch and tap count the response says were placed, and the deck's own
    marker counts per `TAP_DISTANCE_RULES`. Every field is read with a
    default so a response or DRC document lacking it renders as `unknown`
    rather than raising."""
    power = response.get("power") or {}
    placed = power.get("placed") or {}
    tapcells = placed.get("tapcells")
    # klt 0.9.0 reports a count; later builds a `{master: count}` map.
    if isinstance(tapcells, int) and not isinstance(tapcells, bool):
        shown = f"{tapcells}"
    elif isinstance(tapcells, dict) and tapcells:
        shown = f"{sum(tapcells.values())} {json.dumps(tapcells)}"
    else:
        shown = "none" if placed.get("evidence") == "def" else "unknown"
    counts = tap_distance_counts(drc)
    nwell, psub = counts[TAP_DISTANCE_RULES[0]], counts[TAP_DISTANCE_RULES[1]]
    met = nwell == 0 and psub == 0
    verdict = (
        "**met** -- both rules 0, from a deck that evaluated them"
        if met
        else "**NOT MET** -- "
        + (
            "a rule was not evaluated by this deck, so it cannot vouch for the stream"
            if nwell is None or psub is None
            else "markers remain on the routed stream"
        )
    )
    prov = drc.get("provenance") or {}
    return (
        f"- **Latch-up (DRM DF.13 / DF.14, issue #1305)**: `request.power.tapcell.distance_um` = "
        f"{TAPCELL_PITCH_UM} um, the deck's own 5 V / 6 V reach; the response echoes "
        f"`power.tapcell_distance_um` = {power.get('tapcell_distance_um', 'unknown')} and placed "
        f"`filltie`: {shown} (tapcell master `{power.get('tapcell_master')}`). `klt drc` markers on the "
        f"routed stream: `{TAP_DISTANCE_RULES[0]}` = {nwell}, `{TAP_DISTANCE_RULES[1]}` = {psub} -- {verdict}. "
        f"The counts are the deck's own on this GDS (`provenance.input.content_hash` "
        f"`{prov.get('input', {}).get('content_hash', 'unknown')}`, deck "
        f"`{prov.get('deck', {}).get('content_hash', 'unknown')}`, klt `{prov.get('klt_version', 'unknown')}`), "
        f"never inferred from the pitch."
    )


def render_record(
    *,
    rid: str,
    when: _dt.datetime,
    pdk: Pdk,
    klt_v: str,
    openroad_v: str,
    footprint: dict,
    response: dict,
    drc: dict,
    dirty: bool,
    req_rel: str,
    resp_rel: str,
    drc_rel: str,
    gds_rel: str,
    def_rel: str,
    verilog_rel: str,
    supersedes: str = "",
    tap_checks: list[tuple[str, dict]] | None = None,
) -> str:
    sha = source_commit(REPO_ROOT) or "unknown"
    sup = "".join(f"{line}\n" for line in supersedes_line(supersedes))
    fleet = "".join(f"{line}\n" for line in fleet_run_lines())
    die_area = response["die_area_um2"]
    core_area = response["core_area_um2"]
    util = response["utilization_pct"]
    fits_core = die_area <= footprint["core_area_um2"] + 1e-6
    fits_note = (
        f"**FITS** -- the routed die ({die_area:.3f} um^2) is exactly the reserved core box "
        f"this run's floorplan targeted ({footprint['core_area_um2']:.3f} um^2 = "
        f"{footprint['core_w_um']:.3f} x {footprint['core_h_um']:.3f} um), and `target_stage: "
        '"route"` completed with `status: "ok"` -- OpenROAD legalized every cell inside that '
        "exact box, at no floorplan margin. Had the design not fit, the same explicit-floorplan "
        "request would instead have raised a legalization/placement failure (e.g. `PL-...`) "
        "before ever writing a routed DEF -- so reaching `stage_reached: \"route\"` at all is "
        "itself the fit evidence, not merely the reported area matching."
        if fits_core
        else f"**DOES NOT FIT** -- routed die {die_area:.3f} um^2 exceeds the reserved core "
        f"{footprint['core_area_um2']:.3f} um^2."
    )
    drc_line = (
        f"**{drc['status'].upper()}**, {drc['violation_count']} violation(s)"
        if "status" in drc
        else "DRC run did not return a status"
    )
    corners_note = (
        f"{len(response['corners'])} liberty corners swept, worst setup {response['worst_setup_slack_ns']} ns "
        f"/ worst hold {response['worst_hold_slack_ns']} ns"
        if response.get("corners")
        else "no corner sweep in this response"
    )
    return f"""\
# Record {rid} ({LIB_TAG}, place-and-route)

- **Record ID**: {rid}.{LIB_TAG}.pnr
{sup}- **Claim**: `sar_ctrl_a`'s synthesized `{CELL_LIBRARY}` gate netlist
  (`design/sar-logic/flow/sar_ctrl/netlist/sar_ctrl.{LIB_TAG}.synth.v`, issue #272) has been
  placed and routed by `klt place-and-route` (OpenROAD, native Tcl API) inside an EXPLICIT
  floorplan sized to exactly match `layout/adc-top/`'s reserved SAR-logic footprint (DR-0023
  follow-on (b), issue #274) -- the ring-exclusive core box `layout/adc-top/gen_adc_top.py`'s
  own `digital_box` draws, derived from the committed `layout/adc-top/area.json` (see
  `design/sar-logic/flow/pnr_sar_ctrl.py`'s own docstring, "Deriving the reserved footprint",
  for the exact inversion and why the cited-in-issue 7,624 um^2 figure is stale as of this
  record -- `layout/adc-top/README.md`'s Area table is corrected in the same change this
  record ships in).
- **Scope**: Place-and-route (floorplan -> global/detailed placement -> CTS -> global/detailed
  routing) + power delivery (tapcell/global_connect/PDN/fillers, Metal1-`followpins` + a VDD/VSS Metal4 strap pair (issue #485) --
  see the driver script's own docstring for why) + DRC of the merged, routed GDS. No SDC/STA
  claim (follow-on (c), issue #275, a separate filed issue) -- `constraints.clock_period_ns` is
  a deliberately generous 62.5 ns (16 MHz, `spec/timing-budget-memo.md`'s DR-0008/DR-0003
  nominal SAR clock), present only because `klt place-and-route` structurally requires a clock
  once past the `"floorplan"` stage. LVS is not run here; see `layout/lvs/run_sar_ctrl_lvs.py` and its records
  under `layout/lvs/sar_ctrl/records/`.
- **Tool versions**:
  - `klt`: `{klt_v}`
  - `openroad` (resolved on `$PATH`): `{openroad_v}`
  - OpenROAD (via `klt place-and-route`'s own `engine_version`): `{response.get("engine_version")}`
  - gf180mcu PDK: variant `{pdk.variant}`, open_pdks `{pdk.version}` (via {pdk.discovery})
{fleet}- **Standard-cell library**: `{CELL_LIBRARY}`, `{CORNER}` corner (device); interconnect corner
  `{response.get("interconnect_corner")}`
- **Reserved footprint** (derived from `layout/adc-top/area.json`'s `areas_um2.sar_logic_reserved`
  = {footprint['ring_area_um2']:.3f} um^2, ring-inclusive): core box (ring-exclusive, what this
  run's floorplan targets) = {footprint['core_w_um']:.3f} x {footprint['core_h_um']:.3f} um =
  {footprint['core_area_um2']:.3f} um^2.
- **Result (place-and-route)**: `status: "{response.get('status')}"`, `stage_reached:
  "{response.get('stage_reached')}"`. `die_area_um2` = {die_area}, `core_area_um2` = {core_area},
  `utilization_pct` = {util}, `wirelength_um` = {response.get('wirelength_um')},
  `route_drc_violation_count` (OpenROAD's own TritonRoute check) =
  {response.get('route_drc_violation_count')}, `antenna_violation_count` =
  {response.get('antenna_violation_count')}. {fits_note}
- **Timing (informational only, NOT a signoff claim -- see "No SDC/STA claim" above)**:
  `worst_slack_ns` = {response.get('worst_slack_ns')} ns (nominal corner, `{CORNER}`),
  `setup_violation_count` = {response.get('setup_violation_count')}, `hold_violation_count` =
  {response.get('hold_violation_count')}, `fmax_mhz` = {response.get('fmax_mhz')}. Multi-corner
  sweep: {corners_note}.
- **Power delivery**: `{json.dumps(response.get('power'))}`
- **Result (DRC)**: `klt drc {gds_rel} --deck gf180mcu` -- {drc_line}. Full response:
  `{drc_rel}`.
{latch_up_line(response, drc)}
{tap_distance_line(tap_checks, rid)}
- **Reproducibility**: working tree {"DIRTY (uncommitted changes outside this issue's own output -- re-run against a clean checkout before trusting this record)" if dirty else "clean"} at commit `{sha}`. Content
  hashes: netlist `{response.get("provenance", {}).get("input", {}).get("content_hash")}`, deck
  `{response.get("provenance", {}).get("deck", {}).get("content_hash")}`.
- **Links**:
  - Netlist: `design/sar-logic/flow/sar_ctrl/netlist/sar_ctrl.{LIB_TAG}.synth.v`
  - `klt place-and-route` request: `{req_rel}`
  - `klt place-and-route` response: `{resp_rel}`
  - `klt drc` response: `{drc_rel}`
  - Routed layout artifacts: `{gds_rel}` (merged GDS), `{def_rel}` (DEF), `{verilog_rel}`
    (as-built gate-level Verilog, CTS buffers/resizes/fillers/tapcells included)
- **Timestamp / author**: {when.strftime("%Y-%m-%d %H:%M:%S UTC")}, `design/sar-logic/flow/pnr_sar_ctrl.py` (agent-run)
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-record", action="store_true", help="skip minting an evidence record")
    add_supersedes_argument(parser)
    args = parser.parse_args()

    try:
        pdk = find_pdk()
    except PdkNotFound as exc:
        print(str(exc), file=sys.stderr)
        return 3

    try:
        openroad_v = openroad_version()
    except PnrError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 3

    if not NETLIST.is_file():
        print(f"ERROR: {NETLIST} not found -- run design/sar-logic/flow/synth_sar_ctrl.py first", file=sys.stderr)
        return 3

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    LAYOUT_OUT_DIR.mkdir(parents=True, exist_ok=True)

    footprint = derive_reserved_footprint()
    print(f"Reserved core footprint: {footprint['core_w_um']:.3f} x {footprint['core_h_um']:.3f} um "
          f"= {footprint['core_area_um2']:.3f} um^2 (ring-inclusive {footprint['ring_area_um2']:.3f} um^2)")

    when = _dt.datetime.now(_dt.timezone.utc)
    rid = record_id(REPO_ROOT, when)

    req_path = REPORTS_DIR / f"{rid}.{LIB_TAG}.pnr_request.json"
    build_request(pdk, footprint, req_path)

    print(f"Running klt place-and-route ({CELL_LIBRARY}) ...")
    try:
        response = run_place_and_route(pdk, req_path)
    except PnrError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    resp_path = REPORTS_DIR / f"{rid}.{LIB_TAG}.pnr_response.json"
    resp_path.write_text(json.dumps(response, indent=2) + "\n")
    print(f"  stage_reached={response.get('stage_reached')} die_area_um2={response.get('die_area_um2')} "
          f"utilization_pct={response.get('utilization_pct')}")

    gds_out = LAYOUT_OUT_DIR / "sar_ctrl.gds"
    def_out = LAYOUT_OUT_DIR / "sar_ctrl.def"
    v_out = LAYOUT_OUT_DIR / "sar_ctrl.v"
    gds_out.write_bytes(Path(response["gds_path"]).read_bytes())
    def_out.write_text(Path(response["def_path"]).read_text())
    v_out.write_text(Path(response["verilog_path"]).read_text())

    print("Running klt drc (gf180mcu deck) against the routed GDS ...")
    try:
        drc = run_drc(pdk, gds_out)
    except PnrError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    drc_path = REPORTS_DIR / f"{rid}.{LIB_TAG}.pnr_drc.json"
    drc_path.write_text(json.dumps(drc, indent=2) + "\n")
    print(f"  klt drc status={drc.get('status')} violation_count={drc.get('violation_count')}")

    # Issue #1305: the same DRM limit at every point, per rule, on the stream
    # `klt drc` just read (see the docstring, "Tap pitch").
    tap_checks: list[tuple[str, dict]] = []
    for rule, subject, taps, extra in TAP_DISTANCE_CHECKS:
        print(f"Measuring diffusion-to-tap distance at every point ({rule}) ...")
        try:
            check = run_tap_distance(pdk, gds_out, rule, subject, taps, extra)
        except PnrError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        (REPORTS_DIR / f"{rid}.{LIB_TAG}.tap_distance_{rule}.json").write_text(json.dumps(check, indent=2) + "\n")
        tap_checks.append((rule, check))
        measured = (check.get("measurement") or {}).get("measured_max_distance_um")
        print(f"  klt tap-distance ({rule}) status={check.get('status')} "
              f"violation_count={check.get('violation_count')} max={measured} um")

    if not args.no_record:
        record_path = RECORDS_DIR / f"{rid}.{LIB_TAG}.pnr.md"
        write_record(
            record_path,
            render_record(
                rid=rid,
                when=when,
                pdk=pdk,
                klt_v=klt_version(REPO_ROOT),
                openroad_v=openroad_v,
                footprint=footprint,
                response=response,
                drc=drc,
                dirty=working_tree_dirty(REPO_ROOT, OWN_OUTPUT_PREFIXES),
                req_rel=str(req_path.relative_to(REPO_ROOT)),
                resp_rel=str(resp_path.relative_to(REPO_ROOT)),
                drc_rel=str(drc_path.relative_to(REPO_ROOT)),
                gds_rel=str(gds_out.relative_to(REPO_ROOT)),
                def_rel=str(def_out.relative_to(REPO_ROOT)),
                verilog_rel=str(v_out.relative_to(REPO_ROOT)),
                supersedes=args.supersedes,
                tap_checks=tap_checks,
            ),
            error_cls=PnrError,
        )
        print(f"Evidence record written to {record_path}")

    if response.get("status") != "ok" or response.get("stage_reached") != "route":
        print("ERROR: place-and-route did not reach the route stage", file=sys.stderr)
        return 1
    # Issue #1305: the tap pitch is the one DRC input this request controls,
    # so its two rules are a verdict, not a warning (see the docstring, "Tap
    # pitch"). The record above is already written either way.
    counts = tap_distance_counts(drc)
    if any(count != 0 for count in counts.values()):
        print(
            "ERROR: latch-up tap-distance rules not met on the routed GDS: "
            + ", ".join(f"{rule} = {count}" for rule, count in counts.items()),
            file=sys.stderr,
        )
        return 1
    unmeasured = [rule for rule, check in tap_checks if check.get("status") != "pass"]
    if unmeasured:
        print(
            "ERROR: klt tap-distance did not pass on the routed GDS: "
            + ", ".join(f"{rule} status={dict(tap_checks)[rule].get('status')}" for rule in unmeasured),
            file=sys.stderr,
        )
        return 1
    if drc.get("status") != "clean":
        print(f"WARNING: klt drc reported {drc.get('violation_count')} violation(s)", file=sys.stderr)

    print("Done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
