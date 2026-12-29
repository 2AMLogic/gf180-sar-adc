#!/usr/bin/env python3
"""Tie single-unit identical-seed reruns (README 6.6) to the failed draws they rerun, offline.

A rerun is sent as its own n = 1 request, so klt labels it `sample_index` 0 with a fresh
`mismatch_seed`; `analyze_campaign.apply_rerun` matches on the ORIGINAL identity and would count
every such draw as a deterministic failure. This step writes the `decide --rerun-dir` input with the
original identity on each rerun's measurements and keeps the rerun's own identity beside it.

    merge_rerun.py --point ss_v2.97_tm40 --original REPORT.json --original-units DIR \\
                   --rerun-root DIR --expect 140 [--expect ...] --control 145 --out-dir DIR

`--original` is the member's report holding the failed draws; `--original-units` its per-unit
directories (`*_mc<i>/corner.cir`); `--rerun-root` holds `rerun_<point>_mc<i>/{report.json,
*_mc0/corner.cir}`. A rerun is tied to draw i only if the two decks differ in nothing but the
`.param mc_*` labels, which nothing else in the deck references, and carry one equal
`.options seed`. Equal deck text does not fix what `.lib`/`.include` load, so both reports must
also record the audited closure (`AUDITED`: top-level model library, netlists, engine), in which
nothing reads an `mc_*` label, and the original draw's own producing shard must report the same
runner model evidence as its rerun. Neither archive hashes the model files the library includes
(e.g. `sm141064_mim.spice`), so every recovery is written PROVISIONAL (`PROVISIONAL`) and the
reducer gives its corner no verdict. `--expect` names the failed draws to replace: each must be present, and no
other. `--control` draws were already valid: each must reproduce exactly and is not written out.
Standard library only; any mismatch is an error, never a skip.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyze_campaign as C  # noqa: E402
import analyze_pilot as A  # noqa: E402

LABEL = re.compile(r"^\.param (mc_(?:sample_index|process_seed|mismatch_seed))=\d+\n", re.M)
# SPICE names are case-insensitive.
REFERENCE = re.compile(r"mc_(sample_index|process_seed|mismatch_seed)", re.I)

# The closure of the #655 decision stage, audited for `mc_*` references (none, in any case): the two
# repository netlists, and the gf180mcuD model library `sm141064.ngspice` of open_pdks f6eeac7d. The
# library hash covers that top-level file only, not the files its `.lib` sections include, hence
# `PROVISIONAL`. A new hash needs a new audit.
AUDITED = {
    "engine_version": "47",
    "models_lib_sha256": "f6f4a96e18fc5ad11270ad3451aaecc7ac37fc81eb61e15b0d7d94c7bc594a24",
    "netlist_closure": {
        "sim/adc-offset-mc/testbench/tb_adc_offset_screen.spice":
            "563cd954565f5f3068e7d22a6225f36e5294e928623ea9f9c4347a0aac827b34",
        "sim/adc-block-pex/netlist-snapshots/20261008-185501-c618a90d.spice":
            "91c044dc66ce3e2fc3913abe634349e69a5838226a4f2691de81ae7ab5fcbaf0",
    },
}


PROVISIONAL = ("executed PDK files not verified: the runs record the top-level model library hash and the runner's "
               "PDK install stamp, not the bytes of the model files the library includes")


def runner_evidence(remote: dict, audited: dict, what: str) -> dict:
    """What one fleet job (an original shard or a rerun) reports about the models it executed."""
    env = remote.get("worker_environment") or {}
    pdk, simulator = env.get("pdk") or {}, env.get("simulator") or {}
    for key, value, wanted in (
            ("runner_compatibility", remote.get("runner_compatibility"), "match"),
            ("runner_models_lib_sha256", remote.get("runner_models_lib_sha256"), audited["models_lib_sha256"]),
            ("models_lib_comparison", (remote.get("models_lib_comparison") or {}).get("status"), "match"),
            ("pdk_stamp_comparison", (env.get("pdk_stamp_comparison") or {}).get("status"), "match"),
            ("pdk stamp_scope", pdk.get("stamp_scope"), "executed"),
            ("pdk models_staged", pdk.get("models_staged"), False)):
        if value != wanted:
            raise ValueError(f"{what}: {key} is {value!r}, not {wanted!r}")
    evidence = {"pdk_stamp_sha256": pdk.get("stamp_sha256"), "ngspice_binary_sha256": simulator.get("binary_sha256"),
                "runner_netlist_closure": sorted(c.get("sha256") or "" for c in remote.get("runner_netlist_closure") or [])}
    absent = [k for k, v in evidence.items() if not v]
    if absent:
        raise ValueError(f"{what}: the runner does not report {absent}")
    return evidence


def producing_shard(report: dict, corner_id: str, what: str) -> dict:
    """The one fleet entry of a sharded report that ran `corner_id`."""
    fleet = ((report.get("environment") or {}).get("remote") or {}).get("fleet") or []
    found = [s for s in fleet if s and corner_id in (s.get("corner_ids") or [])]
    if len(found) != 1:
        raise ValueError(f"{what}: expected one producing shard for {corner_id}, found {len(found)}")
    return found[0]


def check_closure(report: dict, audited: dict, what: str) -> None:
    """The report's recorded engine, model library and netlists are the audited ones."""
    env = report.get("environment") or {}
    recorded = {"engine_version": env.get("engine_version"), "models_lib_sha256": env.get("models_lib_sha256"),
                "netlist_closure": {c.get("path"): c.get("sha256") for c in env.get("netlist_closure") or []}}
    for key, value in audited.items():
        if recorded[key] != value:
            raise ValueError(f"{what}: {key} is not the audited one: {recorded[key]}")
    runner = (env.get("remote") or {}).get("runner_models_lib_sha256")
    if runner is not None and runner != audited["models_lib_sha256"]:
        raise ValueError(f"{what}: the runner's models_lib_sha256 is not the audited one: {runner}")


def one(paths, what: str) -> Path:
    found = list(paths)
    if len(found) != 1:
        raise ValueError(f"{what}: expected exactly one file, found {len(found)}")
    return found[0]


def deck_seed(original: str, rerun: str, what: str) -> int:
    """The one ngspice seed both decks consume, after proving nothing else differs."""
    bodies = [LABEL.sub("", d) for d in (original, rerun)]
    if bodies[0] != bodies[1]:
        raise ValueError(f"{what}: decks differ beyond the mc_* labels")
    if REFERENCE.search(bodies[0]):
        raise ValueError(f"{what}: the deck consumes an mc_* label, so the rerun is not identical")
    seeds = re.findall(r"^\.options seed=(\d+)\s*$", bodies[0], re.M)
    if len(seeds) != 1:
        raise ValueError(f"{what}: expected one `.options seed`, found {len(seeds)}")
    return int(seeds[0])


def merge(point: str, original: dict, original_units: Path, rerun_root: Path, expected: set[int],
          controls: set[int], audited: dict = AUDITED) -> dict:
    if expected & controls:
        raise ValueError(f"{point}: draw(s) {sorted(expected & controls)} are both expected and control")
    check_closure(original, audited, f"{point} original report")
    vdd = C.parse_point(point)[1]
    by_index = {c["monte_carlo"]["sample_index"]: c for c in original["corners"]}
    corners, seen_controls = [], set()
    dirs = sorted(rerun_root.glob(f"rerun_{point}_mc*"))
    for d in dirs:
        i = int(d.name.rsplit("_mc", 1)[1])
        what = f"{point} mc{i}"
        report = json.loads((d / "report.json").read_text())
        if len(report["corners"]) != 1 or i not in by_index:
            raise ValueError(f"{what}: need a one-unit rerun of a draw in the original report")
        if i not in expected | controls:
            raise ValueError(f"{what}: rerun is neither an expected replacement nor a control")
        check_closure(report, audited, f"{what} rerun report")
        new, old = report["corners"][0], by_index[i]
        remote = report.get("environment", {}).get("remote") or {}
        shard = producing_shard(original, old.get("corner_id"), what)
        produced = runner_evidence(shard, audited, f"{what} original shard {shard.get('job_id')}")
        reran = runner_evidence(remote, audited, f"{what} rerun")
        differs = [k for k in produced if produced[k] != reran[k]]
        if differs:
            raise ValueError(f"{what}: the rerun's {differs} differ from the original shard's")
        for key in ("process", "supply_v", "temperature_c"):
            if new.get(key) != old.get(key):
                raise ValueError(f"{what}: {key} differs from the original draw")
        seed = deck_seed(one(original_units.glob(f"*_mc{i}/corner.cir"), what).read_text(),
                         one(d.glob("*_mc0/corner.cir"), what).read_text(), what)
        if not seed == old["monte_carlo"]["seed"] == new["monte_carlo"]["seed"]:
            raise ValueError(f"{what}: ngspice seed differs between deck, original report and rerun report")
        was, now = A.sample_from_corner(old, vdd), A.sample_from_corner(new, vdd)
        if i in controls:
            if was["vos_v"] is None or (was["vos_v"], was.get("vos_down_v")) != (now["vos_v"], now.get("vos_down_v")):
                raise ValueError(f"{what}: control did not reproduce a valid original draw")
            seen_controls.add(i)
            continue
        if was["vos_v"] is not None:
            raise ValueError(f"{what}: the original draw is already valid; only failed draws are rerun")
        corners.append(new | {"corner_id": old.get("corner_id"), "monte_carlo": old["monte_carlo"],
                              "rerun_identity": {"monte_carlo": new["monte_carlo"], "job_id": remote.get("job_id"),
                                                 "corner_id": new.get("corner_id"), "original_job_id": shard.get("job_id"),
                                                 "provisional": PROVISIONAL}})
    if seen_controls != controls:
        raise ValueError(f"{point}: control draw(s) {sorted(controls - seen_controls)} not found under {rerun_root}")
    found = [c["monte_carlo"]["sample_index"] for c in corners]
    if sorted(found) != sorted(expected):
        missing = [f"rerun_{point}_mc{i}/" for i in sorted(expected - set(found))]
        raise ValueError(f"{point}: each expected draw needs exactly one rerun; found {sorted(found)}, "
                         f"expected {sorted(expected)}; still needed under {rerun_root}: {missing}")
    return {"corners": corners}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--point", required=True)
    ap.add_argument("--original", type=Path, required=True)
    ap.add_argument("--original-units", type=Path, required=True)
    ap.add_argument("--rerun-root", type=Path, required=True)
    ap.add_argument("--expect", type=int, action="append", required=True)
    ap.add_argument("--control", type=int, action="append", default=[])
    ap.add_argument("--out-dir", type=Path, required=True)
    args = ap.parse_args(argv)
    out = merge(args.point, json.loads(args.original.read_text()), args.original_units, args.rerun_root,
                set(args.expect), set(args.control))
    path = args.out_dir / f"request_decision_{args.point}" / "report.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=2) + "\n")
    print(f"{path}: {len(out['corners'])} rerun draw(s) " + str([c["monte_carlo"]["sample_index"] for c in out["corners"]]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
