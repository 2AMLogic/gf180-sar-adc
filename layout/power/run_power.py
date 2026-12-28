#!/usr/bin/env python3
"""Run `klt power` over ADC_BLOCK's supply geometry and mint an append-only
IR-drop / electromigration evidence record.

This is the reproducible invocation of `klt power` for this repository --
the *analysis* half of the power-delivery question, the half T1 item 11 and
`layout/erc/` deliberately leave alone (issue #346). The underlying command
is unremarkable --

    klt power layout/adc-top/adc_block.gds \\
      layout/power/<composed-spec>.json --format json

-- and the composed spec every case was run with is committed beside its
report, so you can always run that by hand. What this script adds is the
part that makes a run *evidence* rather than a screenful of output:

  * it **composes** each case's spec from one committed base spec
    (`adc_block.power-spec.json`, geometry + PDK numbers) plus one named set
    of assumptions from `cases.json` (which resistance corner, where the
    supply is landed, what each sub-block draws). Assumptions never hide
    inside the geometry spec, and the composed result is committed so an
    outside reader re-runs exactly what was run;
  * it **asserts** each case against its expected network shape, per-site
    droop, EM roll-up and budget verdict, so a case that silently stops
    solving -- or starts solving differently -- fails instead of looking
    green;
  * it reports what `klt power` cannot: the solved **current density in the
    Poly2 risers**, in A/um, by recovering each segment's drawn width from
    its own reported resistance and endpoint nodes (see `poly_width_um`
    below and README.md's "What klt power did not report");
  * it verifies the committed GDS hash against `cases.json` AND against each
    report's own `provenance.input.content_hash`;
  * it refuses to run under a `klt` that is not the build `toolchain.json`
    pins, because two 2026-09-22 `klt power` fixes are load-bearing for this
    block specifically (klayout-tools#2259/#2260 -- see that file);
  * it stamps the toolchain and the repo's git sha into the record, and
    writes into a fresh `<record-id>` directory it refuses to overwrite.

Usage
-----
    python3 layout/power/run_power.py            # run, assert, mint a record
    python3 layout/power/run_power.py --check    # run, assert, write nothing
    python3 layout/power/run_power.py --verify   # re-derive the COMMITTED
                                                 # reports, stdlib only, no klt

Exit codes
----------
    0  every case matched its expectation
    1  tooling problem (klt missing or not the pinned build, bad manifest)
    2  at least one case did not match its expectation, or a hash mismatch

Exit 0 does NOT mean "the supply geometry is adequate". Several cases are
*expected* to exceed the DR-0034 budget: that is the finding, and the
expectations encode it. It means "`klt power` reported exactly what it was
supposed to report". `klt power`'s own exit code (0 pass, 3 a `fail`
status, 4 nothing checked) is recorded per case but is not this script's
exit code.

`--verify` is the stdlib-only half, for CI: it re-composes every case's
spec from the committed inputs, checks it against the composed spec
committed beside that case's report, re-reads the report and re-asserts
every expectation -- network shape, per-site droop, the EM roll-up, the
Poly2 current density, and the DR-0034 verdict -- plus the committed GDS
hash. It cannot re-run the tool, so it cannot catch an upstream behaviour
change; it does catch a committed verdict drifting away from the geometry,
the PDK numbers, the current model or the budget it claims to rest on. Same
division of labour `layout/erc/run_erc.py --verify` and
`signoff/run_signoff.py --check` draw.

Requirements
------------
`klt` (2AMLogic/klayout-tools) on PATH at the exact release `toolchain.json`
pins. Headless: neither the KLayout GUI application nor the gf180mcu PDK
install is needed. See ./README.md.
"""

from __future__ import annotations

import copy
import json
import math
import os
import sys
import tempfile
from contextlib import nullcontext

HERE = os.path.dirname(os.path.abspath(__file__))
CASES = os.path.join(HERE, "cases.json")
TOOLCHAIN = os.path.join(HERE, "toolchain.json")
REPORTS_DIR = os.path.join(HERE, "reports")
RECORDS_DIR = os.path.join(HERE, "records")
LAYOUT_DIR = os.path.abspath(os.path.join(HERE, os.pardir))
REPO_ROOT = os.path.abspath(os.path.join(LAYOUT_DIR, os.pardir))

# `layout/` is a plain directory, not an installed package, and this script
# is run as `python3 layout/power/run_power.py` (sys.path[0] is
# layout/power), so the shared helper module has to be put on the path
# explicitly -- the same two lines layout/erc/run_erc.py uses.
if LAYOUT_DIR not in sys.path:
    sys.path.insert(0, LAYOUT_DIR)

from klt_env import (  # noqa: E402  (import follows the sys.path setup above)
    EXIT_MISMATCH,
    EXIT_OK,
    EXIT_TOOLING,
    ToolingError,
    author_line,
    case_failures_section,
    load_manifest,
    prepare_report_run,
    record_id,
    report_runner_parser,
    reserve_record_slot,
    resolve_klt as _resolve_klt,
    run_klt_report,
    sha256,
    timestamp_line,
    toolchain_section,
    verify_committed_reports,
    write_case_reports,
    write_record_text,
)

# `klt power`'s exit codes on a run that produced a report at all: 0 a
# `pass`/`pass_partial` envelope, 3 a `fail` one, 4 nothing was checked
# (extraction-only). 1 and 2 mean the tool could not answer.
POWER_REPORT_EXITS = (0, 3, 4)

# Droop/current comparisons are floats out of an iterative solve. The solver
# is deterministic for a given build+network (Jacobi-preconditioned CG to a
# 1e-6 relative residual, ties in node ordering resolved by extraction
# order), so these tolerances are a round-off budget, not slack: 1e-6
# RELATIVE is six orders looser than the solver's own convergence criterion
# and many orders tighter than any difference that could change a verdict.
# The absolute floor exists only so a quantity that is exactly zero by
# construction (a pad node's own droop) does not demand bit equality; it is
# deliberately far below the smallest number this flow reports (the smallest
# non-zero droop in the committed set is 1.3e-2 mV, the smallest edge
# current 1e-7 A). It is NOT unit-aware, which is why it is this small --
# the same function compares millivolts and amperes.
ABS_FLOOR = 1e-9
REL_TOL = 1e-6


def close(actual, expected) -> bool:
    if actual is None or expected is None:
        return actual is expected
    return abs(actual - expected) <= max(ABS_FLOOR, REL_TOL * abs(expected))


# --------------------------------------------------------------------------- #
# toolchain
# --------------------------------------------------------------------------- #


def resolve_klt(pin: dict, override: str | None) -> tuple[str, dict]:
    """Locate a `klt` and refuse one that is not the pinned build.

    Unlike layout/erc/run_erc.py this also asserts the pip `klayout`
    version, because `klt power`'s network IS klayout's LayoutToNetlist
    output and this flow's committed numbers are solved on that network --
    see toolchain.json's `_comment`.
    """
    return _resolve_klt(
        pin,
        override,
        fields=(
            ("git_commit", pin["klt_git_commit"]),
            ("version", pin["klt_version"]),
            ("klayout_version", pin["klayout_package"]),
        ),
        toolchain_path="layout/power/toolchain.json",
        hint=(
            f"    pip install 'klayout=={pin['klayout_package']}'\n"
            "See that file's _comment for the fixes required by the droop calculation."
        ),
    )


# --------------------------------------------------------------------------- #
# spec composition: base geometry + one case's named assumptions
# --------------------------------------------------------------------------- #


def _set_resistance(
    entry: dict,
    value_key: str,
    source_key: str,
    value: float,
    corner_name: str,
    corner: dict,
) -> None:
    """Set one role's resistance and keep its citation true.

    `klt power` echoes the citation onto every edge it solves. The base
    spec's citation describes the base number, so it stays only while the
    corner leaves that number alone; an overridden value cites the corner
    (or seeded control) that set it.
    """
    if value != entry[value_key]:
        entry[value_key] = value
        entry[source_key] = (
            f"layout/power/cases.json resistance_corners.{corner_name}: "
            f"{corner['source']}"
        )


def compose_spec(base: dict, manifest: dict, case: dict) -> dict:
    """Return the full `klt power` spec for one case.

    Deterministic and stdlib-only on purpose: `--verify` re-runs exactly
    this function against the committed inputs and compares the result to
    the composed spec committed beside the report, so an edit to the base
    spec, a resistance corner or a current model cannot leave a stale
    verdict standing.
    """
    spec = copy.deepcopy(base)
    spec.pop("_comment", None)

    corner_name = case["resistance_corner"]
    corner = manifest["resistance_corners"][corner_name]
    for entry in spec["stackup"]:
        if entry["name"] not in corner["sheet_resistance_ohm_per_sq"]:
            raise ToolingError(
                f"resistance corner {corner_name!r} declares no sheet "
                f"resistance for stackup role {entry['name']!r}"
            )
        _set_resistance(
            entry,
            "sheet_resistance_ohm_per_sq",
            "sheet_resistance_source",
            corner["sheet_resistance_ohm_per_sq"][entry["name"]],
            corner_name,
            corner,
        )
    for entry in spec["vias"]:
        if entry["name"] not in corner["via_resistance_ohm"]:
            raise ToolingError(
                f"resistance corner {corner_name!r} declares no resistance "
                f"for via role {entry['name']!r}"
            )
        _set_resistance(
            entry,
            "resistance_ohm",
            "resistance_ohm_source",
            corner["via_resistance_ohm"][entry["name"]],
            corner_name,
            corner,
        )

    sites = manifest["sites"]
    pad_site = sites[case["pad_site"]]
    supply_v = manifest["supply"]["pad_voltage_v"]
    spec["pads"] = [
        {
            "name": f"pad_vdd_{case['pad_site']}",
            "net": "vdd",
            "x_um": pad_site["vdd"][0],
            "y_um": pad_site["vdd"][1],
            "voltage_v": supply_v,
        },
        {
            "name": f"pad_vss_{case['pad_site']}",
            "net": "vss",
            "x_um": pad_site["vss"][0],
            "y_um": pad_site["vss"][1],
            "voltage_v": 0.0,
        },
    ]

    model = manifest["current_models"][case["current_model"]]
    spec["current_model"] = {
        "supply_net": "vdd",
        "ground_net": "vss",
        # Every instance sits at its own sub-block's `vdd` LABEL, the only
        # place this block declares its supply is reachable. `klt power`
        # snaps an instance to the nearest node on each of its nets
        # independently, so the vss return attaches at the nearest vss node
        # to that same point -- which is where that sub-block's own ground
        # current actually leaves.
        "instances": [
            {
                "name": name,
                "x_um": sites[name]["vdd"][0],
                "y_um": sites[name]["vdd"][1],
                "current_a": model["instance_current_a"][name],
            }
            for name in sorted(model["instance_current_a"])
        ],
    }
    return spec


# --------------------------------------------------------------------------- #
# deriving the numbers this flow reports
# --------------------------------------------------------------------------- #


def node_index(report: dict, net: str) -> dict:
    """`{node_id: (x_um, y_um)}` for `net`'s single island."""
    network = next(n for n in report["networks"] if n["net"] == net)
    islands = network["islands"]
    if len(islands) != 1:
        raise ToolingError(
            f"net {net!r} resolved to {len(islands)} islands, not 1 -- the "
            "whole premise of this flow (one island per rail, per "
            "layout/erc/) no longer holds; re-check the geometry before "
            "trusting any droop number"
        )
    return {n["id"]: (n["x_um"], n["y_um"]) for n in islands[0]["nodes"]}


def nearest_node(index: dict, x: float, y: float) -> str:
    """The node `klt power` would snap a pad/instance at (x, y) to.

    Same rule the tool documents: nearest by straight-line distance, ties
    resolved by extraction order (which `index`, built from the report's own
    node array, preserves).
    """
    best, best_d2 = None, None
    for nid, (nx, ny) in index.items():
        d2 = (nx - x) ** 2 + (ny - y) ** 2
        if best_d2 is None or d2 < best_d2:
            best, best_d2 = nid, d2
    return best


def droop_index(report: dict, net: str) -> dict:
    island = next(
        n for n in report["ir_drop_map"]["nets"] if n["net"] == net
    )["islands"][0]
    return {n["id"]: n["droop_mv"] for n in island["nodes"]}


def poly_width_um(edge: dict, index: dict, sheet_r: float) -> float | None:
    """Recover a metal segment's own drawn cross-width, in um.

    A role whose PDK publishes no EM limit (Poly2 and Contact here) has no
    pass/fail threshold, though `klt power` still reports its current
    density. The width is recovered from the segment's own `resistance_ohm` and two endpoint nodes. The model is documented
    and invertible: the endpoints sit at the merged polygon's bounding-box
    ends along its longer axis, so `length_um` is their separation and
    `cross_um = sheet_r * length_um / resistance_ohm`.

    `klt power` reports `length_um`/`cross_um` directly since
    klayout-tools#2345 (in the pinned 0.10.0); the inversion is kept
    because it is the derivation the committed Poly2 densities rest on,
    and at the 0.10.0 re-baseline it agreed with the tool's own
    `cross_um` on every metal edge to 1.5e-8 relative.

    Validated on this very report rather than assumed: for every Metal1
    edge -- the role that DOES declare a limit -- this expression reproduces
    `current_limit_a / current_limit_a_per_um` exactly (see
    `check_case`'s width cross-check, which asserts it every run).

    Returns None for a zero-resistance edge (an ideal short, no width to
    recover). See README.md.
    """
    if not edge.get("resistance_ohm"):
        return None
    length = math.dist(index[edge["from"]], index[edge["to"]])
    return sheet_r * length / edge["resistance_ohm"]


def analyze(report: dict, manifest: dict, spec: dict) -> dict:
    """Everything this flow claims, derived from one report.

    Pure and stdlib-only: `--check` and `--verify` call it on the same
    report and must get the same answer.
    """
    sites = manifest["sites"]
    sheet_r = {e["name"]: e["sheet_resistance_ohm_per_sq"] for e in spec["stackup"]}

    out: dict = {"nets": {}, "sites": {}}

    index = {net: node_index(report, net) for net in ("vdd", "vss")}
    droop = {net: droop_index(report, net) for net in ("vdd", "vss")}

    for net in ("vdd", "vss"):
        network = next(n for n in report["networks"] if n["net"] == net)
        island = network["islands"][0]
        kinds: dict = {}
        for edge in island["edges"]:
            kinds[edge["layer"]] = kinds.get(edge["layer"], 0) + 1
        solved = next(
            n for n in report["ir_drop_map"]["nets"] if n["net"] == net
        )["islands"][0]
        out["nets"][net] = {
            "island_count": len(network["islands"]),
            "node_count": len(island["nodes"]),
            "edge_count": len(island["edges"]),
            "edge_count_by_layer": kinds,
            "solved": solved["solved"],
            "pad_current_a": solved["pad_current_a"],
            # Aggregates over the WHOLE solved field, not just the handful
            # of nodes this flow reports. Without them `--verify` asserts
            # ~9 of 870 node voltages and an edit to any of the other 861
            # goes uncaught; a sum moves for any single-value edit and,
            # unlike a checksum, still compares with a tolerance, so it
            # cannot false-fail on a cross-platform round-off difference.
            "droop_sum_mv": sum(
                n["droop_mv"] for n in solved["nodes"] if n["droop_mv"] is not None
            ),
            "abs_current_sum_a": sum(
                abs(e["current_a"])
                for e in solved["edges"]
                if e.get("current_a") is not None
            ),
        }

    worst_site, worst_combined = None, -1.0
    for name in sorted(sites):
        # The sub-block's own load point: where its instance attaches, which
        # is its own `vdd` label on both nets (see compose_spec).
        x, y = sites[name]["vdd"]
        per = {}
        for net in ("vdd", "vss"):
            per[net] = droop[net][nearest_node(index[net], x, y)]
        per["combined_mv"] = per["vdd"] + per["vss"]
        out["sites"][name] = per
        if per["combined_mv"] > worst_combined:
            worst_site, worst_combined = name, per["combined_mv"]

    budget = manifest["budget"]["combined_droop_mv_max"]
    out["worst_site"] = worst_site
    out["worst_combined_mv"] = worst_combined
    out["budget_mv"] = budget
    out["budget_status"] = "pass" if worst_combined <= budget else "fail"

    em = report["em_verdict"]
    out["em"] = {
        "status": em["status"],
        "fail_count": em["fail_count"],
        "checked_edge_count": em["checked_edge_count"],
        "unchecked_edge_count": em["unchecked_edge_count"],
    }

    # The current density klt power cannot report: Poly2 has no published
    # limit, so its edges come back `unchecked`. Recover the width and do
    # the division here, per rail.
    worst_j, worst_j_edge = -1.0, None
    for net in ("vdd", "vss"):
        island = next(
            n for n in report["ir_drop_map"]["nets"] if n["net"] == net
        )["islands"][0]
        geo = next(n for n in report["networks"] if n["net"] == net)["islands"][0]
        by_id = {e["id"]: e for e in geo["edges"]}
        for edge in island["edges"]:
            shape = by_id[edge["id"]]
            if shape["layer"] != "Poly2" or edge.get("current_a") is None:
                continue
            width = poly_width_um(shape, index[net], sheet_r["Poly2"])
            if not width:
                continue
            j = abs(edge["current_a"]) / width
            if j > worst_j:
                worst_j, worst_j_edge = j, {
                    "net": net,
                    "edge_id": edge["id"],
                    "current_a": edge["current_a"],
                    "width_um": width,
                }
    out["poly2_worst_current_density_a_per_um"] = worst_j if worst_j >= 0 else None
    out["poly2_worst_edge"] = worst_j_edge
    return out


def _island(nets: list, net: str) -> dict:
    return next(n for n in nets if n["net"] == net)["islands"][0]


def same_network(previous: dict, report: dict) -> bool:
    """Whether both reports' node and edge ids name the same physical things.

    `klt power` numbers nodes and edges per solve, so a changed layout can
    hand an old id to different metal while the id sets still match. An id
    corresponds only if the node sits on the same layer at the same point,
    and the edge has the same kind, layer and endpoints.
    """

    def shape(run: dict) -> dict:
        return {
            key: (
                {
                    i: (n["layer"], n["x_um"], n["y_um"])
                    for i, n in _by_id(island["nodes"]).items()
                },
                {
                    i: (e["kind"], e["layer"], e["from"], e["to"])
                    for i, e in _by_id(island["edges"]).items()
                },
            )
            for key, island in _islands(run["networks"]).items()
        }

    try:
        return shape(previous) == shape(report)
    except (KeyError, TypeError, ValueError):
        return False


def _keyed(pairs) -> dict:
    """`dict(pairs)`, refusing a repeated key with `ValueError`.

    A plain dict keeps the last of two entries while other readers take the
    first, so a repeated id would let them judge different solutions.
    """
    pairs = list(pairs)
    out = dict(pairs)
    if len(out) != len(pairs):
        raise ValueError("duplicate island, node or edge id")
    return out


def _islands(nets: list) -> dict:
    return _keyed(((n["net"], i["island_id"]), i) for n in nets for i in n["islands"])


def _by_id(entries: list) -> dict:
    return _keyed((entry["id"], entry) for entry in entries)


def _island_values_present(geometry: dict, solved: dict) -> bool:
    """Whether every number a comparison reads off a solved island is there.

    A null `current_a` is what `klt power` reports across a zero-ohm edge,
    whose current the solve cannot determine; every other null means the
    value was lost. A value is a finite JSON number: `false`, `NaN` and
    `1e400` all parse, and a NaN delta vanishes inside `max`.
    """

    def number(value) -> bool:
        return type(value) in (int, float) and abs(value) <= sys.float_info.max

    resistance = {e["id"]: e["resistance_ohm"] for e in geometry["edges"]}
    if not all(map(number, resistance.values())):
        return False
    if not solved["solved"]:
        return True
    return (
        number(solved["pad_current_a"])
        and all(
            number(n[field])
            for n in solved["nodes"]
            for field in ("droop_mv", "voltage_v")
        )
        and all(
            number(e["current_a"])
            or (e["current_a"] is None and resistance[e["id"]] == 0)
            for e in solved["edges"]
        )
    )


def solved_covers_network(run: dict) -> bool:
    """Whether every node and edge of the network has exactly one solved
    sample, every sample names one of them, and each solved island's samples
    carry their values (see `_island_values_present`). A repeated island,
    node or edge id is refused on either side (see `_keyed`).

    `ir_drop_map` holds the voltages and currents apart from the geometry in
    `networks`, so matching geometry says nothing about which were solved.
    """
    try:
        geometry = _islands(run["networks"])
        solved = _islands(run["ir_drop_map"]["nets"])
        return geometry.keys() == solved.keys() and all(
            _by_id(island[kind]).keys() == _by_id(solved[key][kind]).keys()
            for key, island in geometry.items()
            for kind in ("nodes", "edges")
        ) and all(
            _island_values_present(island, solved[key])
            for key, island in geometry.items()
        )
    except (KeyError, TypeError, ValueError):
        return False


def report_deltas(previous: dict | None, report: dict) -> dict | None:
    """Largest absolute change in every solved field, old report to new.

    Compares the whole solved field rather than the handful of sites the
    record tables show: every node's droop and voltage, every edge's
    current and resistance, each net's pad current. A sum or a checksum
    would also move for any single edit, but this names WHICH quantity
    moved and by how much, which is what a pin bump has to record. Returns
    None when the two reports do not describe the same network (see
    `same_network`), or either one's solved samples do not cover it (see
    `solved_covers_network`) -- there is no number to report then, and the
    record says so instead of comparing unlike or partial solves.
    """
    if previous is None or not same_network(previous, report):
        return None
    if not (solved_covers_network(previous) and solved_covers_network(report)):
        return None
    deltas = {
        "droop_mv": 0.0,
        "voltage_v": 0.0,
        "current_a": 0.0,
        "resistance_ohm": 0.0,
        "pad_current_a": 0.0,
    }

    def widest(key: str, old, new) -> bool:
        """Widen `key`'s delta; False when only one side is null, so the
        two reports are not comparable on that field at all."""
        if (old is None) != (new is None):
            return False
        if old is not None:
            deltas[key] = max(deltas[key], abs(old - new))
        return True

    try:
        old_geos = _islands(previous["networks"])
        new_geos = _islands(report["networks"])
        old_sols = _islands(previous["ir_drop_map"]["nets"])
        new_sols = _islands(report["ir_drop_map"]["nets"])
        for key, old_geo in old_geos.items():
            new_geo = new_geos[key]
            old_sol, new_sol = old_sols[key], new_sols[key]
            if not widest("pad_current_a", old_sol["pad_current_a"], new_sol["pad_current_a"]):
                return None
            for old, new, fields in (
                (old_geo["edges"], new_geo["edges"], ("resistance_ohm",)),
                (old_sol["nodes"], new_sol["nodes"], ("droop_mv", "voltage_v")),
                (old_sol["edges"], new_sol["edges"], ("current_a",)),
            ):
                new_by_id = {entry["id"]: entry for entry in new}
                for entry in old:
                    other = new_by_id[entry["id"]]
                    for field in fields:
                        if not widest(field, entry.get(field), other.get(field)):
                            return None
    except (KeyError, TypeError):
        return None
    return deltas


# --------------------------------------------------------------------------- #
# the run
# --------------------------------------------------------------------------- #


def run_case(
    klt: str, layout_rel: str, spec_path: str, *, want_text: bool = True
) -> tuple[dict, str, int]:
    """Run `klt power` for JSON (the contract) and, under `want_text`, again
    for text (a courtesy view, wanted by a record run only -- #1420).

    Invoked from the repo root with a repo-relative layout path so the
    report's own `file` field is portable.
    """
    spec_rel = os.path.relpath(spec_path, REPO_ROOT)
    return run_klt_report(
        klt,
        "power",
        (layout_rel, spec_rel),
        POWER_REPORT_EXITS,
        label=spec_rel,
        repo_root=REPO_ROOT,
        want_text=want_text,
    )


def check_case(
    case: dict,
    report: dict,
    exit_code: int,
    spec: dict,
    manifest: dict,
    layout_sha: str,
    previous: dict | None = None,
    spec_path: str | None = None,
) -> tuple[list[str], dict]:
    """Return (failures, derived); an empty list means the case matched.

    `previous` maps already-checked case names to their `derived` blocks, so
    a case whose `expect` declares `scales_case` can be asserted against the
    case it is a seeded perturbation of. `spec_path` is the composed spec
    file `klt power` was handed, whose bytes the report's own
    `provenance.spec.content_hash` is checked against.
    """
    failures: list[str] = []
    expect = case["expect"]
    derived = analyze(report, manifest, spec)

    def cmp(name: str, actual) -> None:
        if name in expect and actual != expect[name]:
            failures.append(f"{name}: expected {expect[name]!r}, got {actual!r}")

    def cmp_num(name: str, actual, expected) -> None:
        if not close(actual, expected):
            failures.append(f"{name}: expected {expected!r}, got {actual!r}")

    # Live and committed reports alike: a partial solved field still reaches
    # the same verdicts, but cannot be compared with another run's.
    if not solved_covers_network(report):
        failures.append(
            "ir_drop_map does not hold exactly one solved sample for every "
            "node and edge in `networks`, with its values"
        )

    cmp("exit_code", exit_code)
    cmp("status", report.get("status"))
    cmp("budget_status", derived["budget_status"])
    cmp("worst_site", derived["worst_site"])
    if "em" in expect:
        cmp("em", derived["em"])
    if "worst_case_droop_mv" in expect:
        # klt power's OWN roll-up, asserted beside this runner's derived
        # figures so the two cannot drift apart silently.
        cmp_num(
            "report.worst_case_droop_mv",
            report.get("worst_case_droop_mv"),
            expect["worst_case_droop_mv"],
        )
    if "nets" in expect:
        float_keys = ("pad_current_a", "droop_sum_mv", "abs_current_sum_a")
        for net, want in expect["nets"].items():
            got = derived["nets"][net]
            for key, value in want.items():
                if key in float_keys:
                    cmp_num(f"nets.{net}.{key}", got.get(key), value)
                elif got.get(key) != value:
                    failures.append(
                        f"nets.{net}.{key}: expected {value!r}, got {got.get(key)!r}"
                    )
    if "worst_combined_mv" in expect:
        cmp_num("worst_combined_mv", derived["worst_combined_mv"],
                expect["worst_combined_mv"])
    for name, want in (expect.get("sites") or {}).items():
        got = derived["sites"].get(name)
        if got is None:
            failures.append(f"sites.{name}: absent from the solved report")
            continue
        for key, value in want.items():
            cmp_num(f"sites.{name}.{key}", got.get(key), value)
    if "poly2_worst_current_density_a_per_um" in expect:
        cmp_num(
            "poly2_worst_current_density_a_per_um",
            derived["poly2_worst_current_density_a_per_um"],
            expect["poly2_worst_current_density_a_per_um"],
        )

    # A seeded control's whole point is that it MUST move the answer, and
    # move it by a known factor. Asserting the factor -- not merely that the
    # number differs -- is what makes a solve that quietly stopped consuming
    # the current model fail here instead of looking plausible.
    scales = expect.get("scales_case")
    if scales:
        other = (previous or {}).get(scales["case"])
        if other is None:
            failures.append(
                f"scales_case: case {scales['case']!r} was not solved before "
                "this one -- order the cases so the reference comes first"
            )
        else:
            for site, per in derived["sites"].items():
                want = other["sites"][site]["combined_mv"] * scales["factor"]
                if not close(per["combined_mv"], want):
                    failures.append(
                        f"scales_case: sites.{site}.combined_mv "
                        f"{per['combined_mv']!r} != {scales['factor']}x "
                        f"{scales['case']}'s {other['sites'][site]['combined_mv']!r} "
                        f"(= {want!r}) -- this control no longer proves the "
                        "solve responds to the current model"
                    )

    # The width recovery poly2 current density rests on, asserted against
    # the one role that publishes a limit -- so a change in klt power's
    # segment model is caught here instead of silently rescaling a density.
    sheet_r = {e["name"]: e["sheet_resistance_ohm_per_sq"] for e in spec["stackup"]}
    limit_per_um = {
        e["name"]: e.get("current_limit_a_per_um") for e in spec["stackup"]
    }
    for net in ("vdd", "vss"):
        index = node_index(report, net)
        geo = next(n for n in report["networks"] if n["net"] == net)["islands"][0]
        for edge in geo["edges"]:
            role = edge["layer"]
            if edge["kind"] != "metal" or not limit_per_um.get(role):
                continue
            if not edge.get("current_limit_a"):
                continue
            recovered = poly_width_um(edge, index, sheet_r[role])
            reported = edge["current_limit_a"] / limit_per_um[role]
            if recovered is None or abs(recovered - reported) > 1e-6 * max(
                1.0, reported
            ):
                failures.append(
                    f"{net}/{edge['id']}: width recovered from resistance "
                    f"({recovered}) != width implied by the reported EM limit "
                    f"({reported}) -- klt power's segment model has moved, so "
                    "the Poly2 current density in this record is no longer "
                    "derivable the way README.md says it is"
                )
                break

    # The report must describe the committed geometry, not some other
    # stream -- and the bytes it read are now the TOOL's own attestation:
    # `klt power` carries the shared `provenance` block since
    # klayout-tools#2349 (in the pinned 0.10.0), the same one `klt erc` has
    # carried since klayout-tools#1968/#2036. Before that the runner hashed
    # the inputs itself and stamped `_layout_sha256` into the committed
    # report, which proved only that the report had not been separated from
    # the geometry it was minted against, not that `klt power` read those
    # bytes. That stand-in is retired here rather than left to rot.
    provenance = report.get("provenance")
    if not isinstance(provenance, dict):
        failures.append(
            "report carries no `provenance` block (klayout-tools#2349) -- it "
            "cannot be tied to the bytes it was solved against"
        )
    else:
        reported = (provenance.get("input") or {}).get("content_hash")
        if reported != f"sha256:{layout_sha}":
            failures.append(
                f"provenance.input.content_hash {reported!r} != committed layout "
                f"sha256:{layout_sha}"
            )
        spec_hash = (provenance.get("spec") or {}).get("content_hash")
        if not spec_hash:
            failures.append(
                "report carries no provenance.spec.content_hash -- it cannot be "
                "re-verified against the spec it was handed"
            )
        elif spec_path is not None:
            actual = f"sha256:{sha256(spec_path)}"
            if spec_hash != actual:
                failures.append(
                    f"provenance.spec.content_hash {spec_hash!r} != the composed "
                    f"spec {spec_path} it was handed ({actual})"
                )
    if report.get("file") != manifest["layout"]:
        failures.append(
            f"report `file` {report.get('file')!r} != {manifest['layout']!r}"
        )

    # ... and each declared device body must actually have bitten.
    want_areas = case.get("expect", {}).get("device_body_area_um2")
    if want_areas is not None:
        got = {d["name"]: d["body_area_um2"] for d in report.get("devices") or []}
        if got != want_areas:
            failures.append(
                f"device_body_area_um2: expected {want_areas}, got {got}"
            )

    return failures, derived


# --------------------------------------------------------------------------- #
# --verify (stdlib only: re-compose, re-read, re-assert)
# --------------------------------------------------------------------------- #


def verify(manifest: dict, rec_id: str | None) -> int:
    """Re-compose, re-read and re-assert the committed IR/EM reports; the
    loop itself is `klt_env.verify_committed_reports`.

    What stays here is the power half: the budget record every verdict is
    graded against must exist, and each case's report is checked against
    the spec re-composed from the committed base spec + `cases.json`.
    """
    base = load_manifest(os.path.join(HERE, manifest["base_spec"]))
    pin = load_manifest(TOOLCHAIN)
    previous: dict = {}

    def budget_present(failures: list[str]) -> None:
        budget_path = os.path.join(REPO_ROOT, manifest["budget"]["record"])
        if not os.path.exists(budget_path):
            failures.append(
                f"budget record {manifest['budget']['record']} does not exist -- "
                "every case below is graded against a budget with no decision "
                "record behind it"
            )
        else:
            print(f"  [ok] budget record {manifest['budget']['record']} present")

    def check_committed_case(case: dict, report_dir: str) -> list[str] | str:
        name = case["name"]
        path = os.path.join(report_dir, f"{name}.power.json")
        spec_path = os.path.join(report_dir, f"{name}.power-spec.json")
        if not os.path.exists(path) or not os.path.exists(spec_path):
            return f"{name}: no committed report/spec under {report_dir}"
        with open(path, encoding="utf-8") as fh:
            report = json.load(fh)
        with open(spec_path, encoding="utf-8") as fh:
            committed_spec = json.load(fh)

        case_failures: list[str] = []
        recomposed = compose_spec(base, manifest, case)
        if recomposed != committed_spec:
            case_failures.append(
                "the spec re-composed from the committed base spec + "
                "cases.json does not match the spec committed beside this "
                "report -- an input moved after the report was minted"
            )
        exit_code = report.pop("_klt_exit_code", None)
        # The report's own `provenance` names the build that produced it.
        # Hold it to the pin here, in the stdlib-only check CI runs, so a
        # report minted under any other build is refused on re-read and not
        # only by `resolve_klt` at mint time.
        provenance = report.get("provenance") or {}
        for field, pinned in (
            ("klt_version", pin["klt_version"]),
            ("klt_git_commit", pin["klt_git_commit"]),
            ("klayout_version", pin["klayout_package"]),
        ):
            if provenance.get(field) != pinned:
                case_failures.append(
                    f"provenance.{field} {provenance.get(field)!r} is not the "
                    f"build layout/power/toolchain.json pins ({pinned!r})"
                )
        more, derived = check_case(
            case,
            report,
            exit_code,
            committed_spec,
            manifest,
            manifest["layout_sha256"],
            previous,
            spec_path=spec_path,
        )
        previous[name] = derived
        case_failures.extend(more)
        return case_failures

    return verify_committed_reports(
        manifest,
        rec_id,
        reports_dir=REPORTS_DIR,
        repo_root=REPO_ROOT,
        runner_rel="layout/power/run_power.py",
        check_committed_case=check_committed_case,
        ok_message=(
            "\nevery committed IR/EM report still describes the committed "
            "geometry, the committed PDK numbers and the committed current "
            "model, and still reaches the verdict cases.json records"
        ),
        pre_checks=budget_present,
    )


# --------------------------------------------------------------------------- #
# the record
# --------------------------------------------------------------------------- #


def _moved(old, new, fmt: str = "{:.3f}") -> str:
    """`new` with `=` when it did not move, else `new (was old)`."""
    if old is None or new is None:
        return "n/a"
    same = close(old, new) if isinstance(new, float) else old == new
    return fmt.format(new) + (" =" if same else f" (was {fmt.format(old)})")


def previous_record_id(rec_id: str) -> str | None:
    """The latest completed record preceding `rec_id`, or None.

    A slot is reserved before the solve runs, so a report directory alone
    may belong to an interrupted or still-running mint. The record file is
    written last.
    """
    done = [
        name
        for name in os.listdir(REPORTS_DIR)
        if name < rec_id and os.path.isfile(os.path.join(RECORDS_DIR, f"{name}.md"))
    ]
    return max(done, default=None)


def recorded_verdicts(record_path: str) -> dict:
    """`{case: verdict}` as a committed record's Result table states it.

    Read from the record rather than re-graded: today's sites and budget
    are not necessarily the ones that record was graded against. A record
    without that table yields `{}`.
    """
    header = None
    out: dict = {}
    with open(record_path, encoding="utf-8") as fh:
        for line in fh:
            if not line.startswith("|"):
                if out:
                    break
                header = None
                continue
            cells = [c.strip().strip("`*") for c in line.strip().strip("|").split("|")]
            if header is None:
                header = cells
                continue
            if all(c and not c.strip("-: ") for c in cells):
                continue  # the header's `|---|` separator is not a case
            row = dict(zip(header, cells))
            try:
                out[row["Case"]] = {
                    "worst_combined_mv": row["Worst combined"].removesuffix(" mV"),
                    "budget_status": row["Budget"].lower(),
                    "em_status": row["EM"],
                    "worst_site": row["Worst site"],
                }
            except KeyError:
                continue
    return out


def _em_edge(edge: dict | None) -> str:
    return f"{edge['net']}/{edge['edge_id']}" if edge else "none"


def _em_edge_moved(old: dict | None, new: dict | None) -> bool:
    """Whether two EM edge entries name a different edge or different numbers."""
    if old is None or new is None:
        return old is not new
    if any(old.get(k) != new.get(k) for k in ("net", "island_id", "edge_id", "status")):
        return True
    return any(
        not close(old[k], new[k]) for k in ("current_a", "current_limit_a", "margin_a")
    )


def em_changes(old: dict, new: dict) -> list[str]:
    """What moved between two reports' `em_verdict`s, beyond its status.

    A case that grades `fail` on both sides can still have gained or lost
    failing edges, or moved its worst one, with every solved field unchanged
    (a current limit is an input, not a solved value). Empty means the two
    verdicts agree. Edges are named by id, so worst and failing edges are
    compared only when `same_network` holds; otherwise only the counts and
    statuses are.
    """
    before, after = old.get("em_verdict"), new.get("em_verdict")
    if before is None or after is None:
        return [] if before is after else ["`em_verdict` on one side only"]
    out = [
        f"{label} {before[key]} -> {after[key]}"
        for key, label in (
            ("fail_count", "failing edges"),
            ("checked_edge_count", "checked edges"),
            ("unchecked_edge_count", "unchecked edges"),
        )
        if before[key] != after[key]
    ]
    nets_before = {n["net"]: n for n in before["nets"]}
    nets_after = {n["net"]: n for n in after["nets"]}
    matched = same_network(old, new)
    scopes = [("worst edge", before, after)]
    for net in sorted(set(nets_before) | set(nets_after)):
        was, now = nets_before.get(net, {}), nets_after.get(net, {})
        if was.get("status") != now.get("status"):
            out.append(f"{net} status {was.get('status')} -> {now.get('status')}")
        scopes.append((f"{net} worst edge", was, now))
    for label, was, now in scopes if matched else []:
        a, b = was.get("worst_case"), now.get("worst_case")
        if _em_edge_moved(a, b):
            same = _em_edge(a) == _em_edge(b)
            out.append(
                f"{label} {_em_edge(a)} values changed"
                if same
                else f"{label} {_em_edge(a)} -> {_em_edge(b)}"
            )

    if not matched:
        return out

    def failing(nets: dict) -> dict:
        return {
            (e["net"], e["island_id"], e["edge_id"]): e
            for n in nets.values()
            for e in n.get("failing_edges", [])
        }

    was, now = failing(nets_before), failing(nets_after)
    for label, keys in (
        ("newly failing", now.keys() - was.keys()),
        ("no longer failing", was.keys() - now.keys()),
        ("still failing with changed values", {
            k for k in was.keys() & now.keys() if _em_edge_moved(was[k], now[k])
        }),
    ):
        if keys:
            names = [_em_edge(was.get(k) or now[k]) for k in sorted(keys)]
            more = f" and {len(names) - 5} more" if len(names) > 5 else ""
            out.append(f"{len(names)} {label}: {', '.join(names[:5])}{more}")
    return out


def change_against_previous(rec_id: str, manifest: dict, results: list[dict]) -> list[str]:
    """The record's comparison against the record before it.

    A pin bump is reviewable only if what moved is written where the
    numbers live, so the previous slot's reports are re-read and each case
    is compared on three levels: the verdict a reader acts on (budget, EM,
    worst site), the headline numbers, through `em_changes` the failing and
    worst EM edges behind an unchanged status, and through `report_deltas`
    every solved node and edge on both nets. Cases are the union of the two
    runs', and node or edge values are matched only where `same_network`
    holds. Mechanical for the same reason
    the tables above are: a hand-copied "unchanged" is a claim, a recomputed
    one is evidence.
    """
    prev_id = previous_record_id(rec_id)
    lines = ["", "## Change against the previous record", ""]
    if prev_id is None:
        lines += [
            "No earlier record exists under `layout/power/records/`; this is "
            "the first.",
            "",
        ]
        return lines

    prev_dir = os.path.join(REPORTS_DIR, prev_id)
    prev_chain = load_manifest(os.path.join(prev_dir, "toolchain.json"))
    recorded = recorded_verdicts(os.path.join(RECORDS_DIR, f"{prev_id}.md"))
    lines += [
        f"Previous record `{prev_id}` (klt `{prev_chain.get('klt_version')}`, "
        f"KLayout `{prev_chain.get('klayout_package')}`), compared with this "
        "run case by case. The verdict columns compare with what that record "
        "itself reported; `=` means "
        "the value did not move (for EM that covers the status and, re-read "
        "from its committed reports, the failing and worst edges); the last "
        "three columns, from the same reports, are the largest "
        "absolute change over EVERY solved node and edge on both nets "
        "(`report_deltas`), not only the sites tabulated above. Ids are "
        "matched only where every node keeps its layer and position and "
        "every edge its kind, layer and endpoints; otherwise those columns "
        "read n/a and no edge is compared. They also read n/a where either "
        "report lacks a solved sample or its value for any node or edge.",
        "",
        "| Case | Worst combined, mV | Budget | EM | Worst site | "
        "max abs Δ droop, mV | max abs Δ current, A | max abs Δ R, Ω |",
        "|---|---|---|---|---|---:|---:|---:|",
    ]
    widest: dict = {}
    moved_verdicts: list[str] = []
    unavailable: list[str] = []
    uncompared: list[str] = []
    unmatched: list[str] = []
    matched_count = 0
    for result in results:
        name = result["name"]
        path = os.path.join(prev_dir, f"{name}.power.json")
        if not os.path.exists(path):
            unavailable.append(f"`{name}`")
            uncompared.append(f"`{name}`")
            lines.append(f"| `{name}` | absent from `{prev_id}` | | | | | | |")
            continue
        old = load_manifest(path)
        old.pop("_klt_exit_code", None)
        new = result["derived"]
        if not same_network(old, result["report"]):
            unmatched.append(f"`{name}`")
        deltas = report_deltas(old, result["report"])
        if deltas is None:
            cells = ["n/a"] * 3
            uncompared.append(f"`{name}`")
        else:
            cells = [f"{deltas[k]:.3g}" for k in ("droop_mv", "current_a", "resistance_ohm")]
            for key, value in deltas.items():
                widest[key] = max(widest.get(key, 0.0), value)
        em_moved = em_changes(old, result["report"])
        if em_moved:
            moved_verdicts.append(f"`{name}` EM detail: {'; '.join(em_moved)}")
        before = recorded.get(name)
        if before is None:
            unavailable.append(f"`{name}`")
            lines.append(
                f"| `{name}` | n/a | n/a | n/a | n/a | " + " | ".join(cells) + " |"
            )
            continue
        matched_count += 1
        verdict = (
            f"budget {before['budget_status']} / em {before['em_status']} / "
            f"worst {before['worst_site']}"
        )
        now = (
            f"budget {new['budget_status']} / em {new['em']['status']} / "
            f"worst {new['worst_site']}"
        )
        if verdict != now:
            moved_verdicts.append(f"`{name}`: {verdict} -> {now}")
        em_cell = _moved(before["em_status"], new["em"]["status"], "{}")
        notes = ["detail moved"] if em_moved else []
        if f"`{name}`" in unmatched:
            notes.append("edges n/a")
        if notes:
            em_cell = em_cell.removesuffix(" =") + f" ({'; '.join(notes)})"
        lines.append(
            "| `{name}` | {mv} | {budget} | {em} | {site} | {d} |".format(
                name=name,
                mv=_moved(
                    before["worst_combined_mv"],
                    f"{new['worst_combined_mv']:.3f}",
                    "{}",
                ),
                budget=_moved(before["budget_status"], new["budget_status"], "{}"),
                em=em_cell,
                site=_moved(before["worst_site"], new["worst_site"], "{}"),
                d=" | ".join(cells),
            )
        )
    current = {result["name"] for result in results}
    previous_cases = set(recorded) | {
        f.removesuffix(".power.json")
        for f in os.listdir(prev_dir)
        if f.endswith(".power.json")
    }
    removed = sorted(previous_cases - current)
    for name in removed:
        before = recorded.get(name)
        was = (
            [
                f"{before['worst_combined_mv']} mV",
                before["budget_status"],
                before["em_status"],
                before["worst_site"],
            ]
            if before
            else ["n/a"] * 4
        )
        cells = [f"{v} -> removed" for v in was] + ["n/a"] * 3
        lines.append(f"| `{name}` | " + " | ".join(cells) + " |")
    total = len(results) + len(removed)
    if widest:
        scope = (
            f"the {len(results) - len(uncompared)} of {total} cases compared"
            if uncompared or removed
            else "every case"
        )
        lines += [
            "",
            f"Largest absolute change in any solved field, over {scope}: "
            f"droop {widest.get('droop_mv', 0.0):.3g} mV, node voltage "
            f"{widest.get('voltage_v', 0.0):.3g} V, pad current "
            f"{widest.get('pad_current_a', 0.0):.3g} A, edge current "
            f"{widest.get('current_a', 0.0):.3g} A, edge resistance "
            f"{widest.get('resistance_ohm', 0.0):.3g} Ω.",
        ]
    if uncompared:
        lines += [
            "",
            f"Not compared: {', '.join(uncompared)} (absent from `{prev_id}`, "
            "or the solved fields do not line up).",
        ]
    if removed:
        lines += [
            "",
            f"Removed cases (in `{prev_id}`, not in this run): "
            f"{', '.join(f'`{n}`' for n in removed)}.",
        ]
    if unmatched:
        lines += [
            "",
            "Node and edge ids do not correspond, so no per-node or per-edge "
            f"value or EM edge was compared for: {', '.join(unmatched)}.",
        ]
    lines.append("")
    if moved_verdicts:
        lines += ["Verdicts that moved:"] + [f"- {v}" for v in moved_verdicts]
    elif not (unavailable or removed or unmatched):
        lines.append("No budget, EM or worst-site verdict moved in any case.")
    elif matched_count:
        lines.append(
            f"Among the {matched_count} cases matched by name, no budget, EM "
            "status or worst-site verdict moved"
            + (" (EM edges as noted above)." if unmatched else ".")
        )
    if unavailable:
        lines.append(f"Verdict comparison unavailable for: {', '.join(unavailable)}.")
    lines.append("")
    return lines


def write_record(
    rec_id: str,
    report_dir: str,
    manifest: dict,
    results: list[dict],
    toolchain: dict,
    overall_ok: bool,
    issue: str | None = None,
) -> str:
    """Write the committed reports and the append-only summary record.

    `report_dir` is already reserved by `reserve_record_slot()` below --
    unlike the other `layout/` runners, this flow writes each case's
    *composed spec* into the record slot before `klt power` runs (the spec
    is the tool's input), so the slot cannot be created here. The record
    file's own append-only guard is likewise not here: `write_record_text`
    opens it with `"x"`, so an existing record is refused by the OS in the
    same call that would have created it (issue #1186) rather than by an
    `os.path.exists` check that `reserve_record_slot` had already made and
    that left a window between the check and the write.
    """
    record_path = os.path.join(RECORDS_DIR, f"{rec_id}.md")

    write_case_reports(report_dir, "power", results, toolchain, stamp_exit_code=True)

    budget = manifest["budget"]
    lines = [
        f"# Power (IR drop / EM) record {rec_id}",
        "",
        "Append-only evidence record for the `klt power` IR-drop and "
        "electromigration flow (`layout/power/`). Generated by "
        "`layout/power/run_power.py`; never edited in place -- a re-run "
        "mints a new record.",
        "",
        f"- **Record ID** — `{rec_id}`",
        "- **Claim** — the worst-case static IR drop (`vdd` droop + `vss` "
        "bounce) at each of ADC_BLOCK's four labelled sub-block sites, and "
        "the current density in the Poly2 risers the rails still run on "
        "inside each sub-block (the block-level straps between them are "
        "Metal2 since issue #378), against the "
        f"{budget['combined_droop_mv_max']} mV combined budget "
        f"[`{os.path.basename(budget['record'])}`](../../../{budget['record']}) "
        f"sets. **That record's status is `{budget['status']}`** — every "
        "verdict below is graded against a budget that is not yet ratified.",
        "- **Not claimed** — anything transient. This is a **static** (DC) "
        "solve: it prices the average current the rail must deliver "
        "continuously. The peak-current case below is an upper bound on a "
        "network with no decoupling in it, not a prediction of the "
        "instantaneous rail voltage. See `layout/power/README.md`.",
        f"- **Geometry** — `{manifest['layout']}` "
        f"(sha256 `{manifest['layout_sha256']}`), top cell "
        f"`{manifest['layout_top']}`.",
        "- **Overall** — "
        + (
            "PASS (every case reported exactly what it was expected to)"
            if overall_ok
            else "FAIL (at least one case did not match its expectation)"
        ),
    ]
    lines += toolchain_section(toolchain)

    lines += [
        "",
        "## Current model",
        "",
        "| Model | Source | Corner | Total `vdd` current |",
        "|---|---|---|---|",
    ]
    for name in sorted(manifest["current_models"]):
        model = manifest["current_models"][name]
        total = sum(model["instance_current_a"].values())
        lines.append(
            f"| `{name}` | {model['source']} | `{model.get('corner', '-')}` | "
            f"{total * 1e6:.3f} µA |"
        )

    lines += [
        "",
        "## Result",
        "",
        f"Budget: **{budget['combined_droop_mv_max']} mV** combined "
        f"(`vdd` droop + `vss` bounce) at any labelled site — "
        f"{budget['record']} (`{budget['status']}`).",
        "",
        "| Case | Supply landed at | R corner | Current | Worst site | "
        "Worst combined | Budget | EM |",
        "|---|---|---|---|---|---:|---|---|",
    ]
    for result in results:
        case, derived = result["case"], result["derived"]
        lines.append(
            "| `{name}` | {pad} | {corner} | {model} | {site} | {mv:.3f} mV | "
            "{verdict} | `{em}` |".format(
                name=result["name"],
                pad=case["pad_site"],
                corner=case["resistance_corner"],
                model=case["current_model"],
                site=derived["worst_site"],
                mv=derived["worst_combined_mv"],
                verdict="**PASS**"
                if derived["budget_status"] == "pass"
                else "**FAIL**",
                em=derived["em"]["status"],
            )
        )

    lines += [
        "",
        "### Per-site droop, every case",
        "",
        "`vdd` droop / `vss` bounce / combined, in mV, at each sub-block's "
        "own load point (its `vdd` label, where `klt power` attaches that "
        "instance on both nets).",
        "",
    ]
    site_names = sorted(manifest["sites"])
    lines.append("| Case | " + " | ".join(f"`{s}`" for s in site_names) + " |")
    lines.append("|---|" + "---|" * len(site_names))
    for result in results:
        cells = []
        for site in site_names:
            per = result["derived"]["sites"][site]
            cells.append(
                f"{per['vdd']:.3f} / {per['vss']:.3f} / **{per['combined_mv']:.3f}**"
            )
        lines.append(f"| `{result['name']}` | " + " | ".join(cells) + " |")

    lines += [
        "",
        "### Poly2 riser current density",
        "",
        "`klt power` reports every Poly2 and Contact edge as **unchecked**: "
        "gf180mcuD publishes no current-density limit for either role (see "
        "`adc_block.power-spec.json`). The density below is derived by "
        "`run_power.py` from each segment's own reported resistance and "
        "endpoint nodes, and is reported **without** a pass/fail verdict, "
        "because there is no published limit to have a verdict against.",
        "",
        "| Case | Worst Poly2 edge | Current | Width | Density |",
        "|---|---|---:|---:|---:|",
    ]
    for result in results:
        worst = result["derived"]["poly2_worst_edge"]
        if worst is None:
            lines.append(f"| `{result['name']}` | (none solved) | — | — | — |")
            continue
        lines.append(
            "| `{name}` | `{net}`/`{eid}` | {i:.6g} A | {w:.3f} µm | "
            "{j:.6g} A/µm |".format(
                name=result["name"],
                net=worst["net"],
                eid=worst["edge_id"],
                i=abs(worst["current_a"]),
                w=worst["width_um"],
                j=result["derived"]["poly2_worst_current_density_a_per_um"],
            )
        )

    lines += change_against_previous(rec_id, manifest, results)

    first = results[0]["derived"]
    lines += [
        "",
        "## The network that was solved",
        "",
        "| Net | Islands | Nodes | Edges | Poly2 | Metal1 | Contact | "
        "Metal2 | Via1 | other above Metal1 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for net in ("vdd", "vss"):
        stats = first["nets"][net]
        by_layer = stats["edge_count_by_layer"]
        named = ("Poly2", "Metal1", "Contact", "Metal2", "Via1")
        other = sum(v for k, v in by_layer.items() if k not in named)
        lines.append(
            "| `{net}` | {isl} | {n} | {e} | {p} | {m1} | {c} | {m2} | "
            "{v1} | {up} |".format(
                net=net,
                isl=stats["island_count"],
                n=stats["node_count"],
                e=stats["edge_count"],
                p=by_layer.get("Poly2", 0),
                m1=by_layer.get("Metal1", 0),
                c=by_layer.get("Contact", 0),
                m2=by_layer.get("Metal2", 0),
                v1=by_layer.get("Via1", 0),
                up=other,
            )
        )

    lines += [
        "",
        "The `Metal2`/`Via1` columns are issue #378's change, restated by "
        "the tool that measures its consequence: the block-level straps "
        "between the four labelled sub-blocks run on Metal2 now, so the "
        "current that crosses from one sub-block to another no longer "
        "crosses Poly2. What is still Poly2 is every in-sub-block terminal "
        "riser -- which is why the EM verdict stays `pass_partial` (see "
        "`layout/power/README.md`). Issue #346's finding, which this "
        "column used to restate, was that there was NO supply geometry "
        "above Metal1 at all.",
        "",
        "## Artifacts",
        "",
        "| Case | Composed spec | JSON report | text report |",
        "|---|---|---|---|",
    ]
    for result in results:
        lines.append(
            "| `{name}` | `reports/{rid}/{name}.power-spec.json` | "
            "`reports/{rid}/{name}.power.json` | "
            "`reports/{rid}/{name}.power.txt` |".format(name=result["name"], rid=rec_id)
        )

    lines += case_failures_section(results)

    lines += [
        "",
        "## Reproduce",
        "",
        "```bash",
        f"pip install '{toolchain['klt_install']}'",
        f"pip install 'klayout=={toolchain['klayout_package']}'",
        "python3 layout/power/run_power.py --check    # re-run and assert",
        "python3 layout/power/run_power.py --verify   # re-read this record, no klt",
        "```",
        "",
        "The JSON report is the stable contract; the `.txt` capture beside "
        "it is a courtesy view, not the source of truth. Each committed "
        "JSON carries one added key that is **this runner's** record, not "
        "part of `klt power`'s own envelope: `_klt_exit_code` (the process "
        "exit status, which `--verify` strips before asserting). The bytes "
        "each report was solved against are the TOOL's own attestation: "
        "`provenance.input.content_hash` is the sha256 of the layout it read "
        "and `provenance.spec.content_hash` the sha256 of the composed spec "
        "it was handed (klayout-tools#2349). `--check` and `--verify` assert "
        "both against the files on disk, and `--verify` holds the build "
        "identity in the same block against `toolchain.json`. Before the "
        "0.10.0 pin the runner stamped its own `_layout_sha256` instead, "
        "which proved only that a report had not been separated from the "
        "geometry it was minted against. The composed spec committed beside "
        "each report is the exact file `klt power` was handed, and "
        "`--verify` re-composes it from `adc_block.power-spec.json` + "
        "`cases.json` and compares it byte for byte.",
        "",
        timestamp_line(),
        author_line(issue),
        "",
    ]

    return write_record_text(record_path, lines)


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #


def main() -> int:
    args = report_runner_parser(__doc__.splitlines()[0]).parse_args()

    try:
        manifest = load_manifest(CASES)

        if args.verify:
            return verify(manifest, args.record)

        base = load_manifest(os.path.join(HERE, manifest["base_spec"]))
        klt, _identity, layout_sha, toolchain = prepare_report_run(
            manifest,
            TOOLCHAIN,
            resolve_klt,
            args,
            REPO_ROOT,
            include_git_tag=True,
            verdict_noun="droop verdict",
        )
        layout_rel = manifest["layout"]

        # The composed specs have to live somewhere `klt power` can read and
        # the record can keep. Write them straight into the record slot when
        # minting. Each --check owns its scratch directory.
        if args.check:
            rec_id = None
            spec_directory = tempfile.TemporaryDirectory(
                prefix=".check-specs-", dir=HERE
            )
        else:
            rec_id = record_id(REPO_ROOT)
            spec_directory = nullcontext(
                reserve_record_slot(rec_id, REPORTS_DIR, RECORDS_DIR)
            )

        results = []
        previous: dict = {}
        overall_ok = True
        with spec_directory as spec_dir:
            for case in manifest["cases"]:
                spec = compose_spec(base, manifest, case)
                spec_path = os.path.join(spec_dir, f"{case['name']}.power-spec.json")
                with open(spec_path, "w", encoding="utf-8") as fh:
                    json.dump(spec, fh, indent=2)
                    fh.write("\n")

                report, text, exit_code = run_case(
                    klt, layout_rel, spec_path, want_text=not args.check
                )
                # Nothing is stamped: the report's own `provenance` block
                # (klayout-tools#2349) ties it to the layout bytes and to
                # this very spec file, and `check_case` asserts both.
                failures, derived = check_case(
                    case,
                    report,
                    exit_code,
                    spec,
                    manifest,
                    layout_sha,
                    previous,
                    spec_path=spec_path,
                )
                previous[case["name"]] = derived
                if failures:
                    overall_ok = False

                results.append(
                    {
                        "name": case["name"],
                        "case": case,
                        "report": report,
                        "text": text,
                        "exit_code": exit_code,
                        "failures": failures,
                        "derived": derived,
                    }
                )
                print(
                    f"  {case['name']:<34} worst "
                    f"{derived['worst_combined_mv']:9.3f} mV @ "
                    f"{derived['worst_site']:<18} "
                    f"budget {derived['budget_status']:<5} "
                    f"em {derived['em']['status']:<13} "
                    f"[{'ok' if not failures else 'FAIL'}]"
                )
                for failure in failures:
                    print(f"      - {failure}")

        if args.check:
            print("--check: no record written")
        else:
            path = write_record(
                rec_id, spec_dir, manifest, results, toolchain, overall_ok, args.issue
            )
            print(f"wrote {os.path.relpath(path, REPO_ROOT)}")

        return EXIT_OK if overall_ok else EXIT_MISMATCH

    except ToolingError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_TOOLING


if __name__ == "__main__":
    raise SystemExit(main())
