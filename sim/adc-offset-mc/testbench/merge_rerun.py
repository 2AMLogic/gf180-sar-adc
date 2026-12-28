#!/usr/bin/env python3
"""Tie single-unit identical-seed reruns (README 6.6) to the failed draws they rerun, offline.

A rerun is sent as its own n = 1 request, so klt labels it `sample_index` 0 with a fresh
`mismatch_seed`; `analyze_campaign.apply_rerun` matches on the ORIGINAL identity and would count
every such draw as a deterministic failure. This step writes the `decide --rerun-dir` input with the
original identity on each rerun's measurements and keeps the rerun's own identity beside it.

    merge_rerun.py --point ss_v2.97_tm40 --original REPORT.json --original-units DIR \\
                   --rerun-root DIR --control 145 --out-dir DIR

`--original` is the member's report holding the failed draws; `--original-units` its per-unit
directories (`*_mc<i>/corner.cir`); `--rerun-root` holds `rerun_<point>_mc<i>/{report.json,
*_mc0/corner.cir}`. A rerun is tied to draw i only if the two decks differ in nothing but the
`.param mc_*` labels, which nothing else in the deck references, and carry one equal
`.options seed`. `--control` draws were already valid: each must reproduce exactly and is not
written out. Standard library only; any mismatch is an error, never a skip.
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
    if re.search(r"mc_(sample_index|process_seed|mismatch_seed)", bodies[0]):
        raise ValueError(f"{what}: the deck consumes an mc_* label, so the rerun is not identical")
    seeds = re.findall(r"^\.options seed=(\d+)\s*$", bodies[0], re.M)
    if len(seeds) != 1:
        raise ValueError(f"{what}: expected one `.options seed`, found {len(seeds)}")
    return int(seeds[0])


def merge(point: str, original: dict, original_units: Path, rerun_root: Path, controls: set[int]) -> dict:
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
        new, old = report["corners"][0], by_index[i]
        remote = report.get("environment", {}).get("remote") or {}
        if remote.get("runner_compatibility") != "match":
            raise ValueError(f"{what}: rerun runner_compatibility is {remote.get('runner_compatibility')}")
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
                                                 "corner_id": new.get("corner_id")}})
    if seen_controls != controls:
        raise ValueError(f"{point}: control draw(s) {sorted(controls - seen_controls)} not found under {rerun_root}")
    if not corners:
        raise ValueError(f"{point}: no reruns under {rerun_root}")
    return {"corners": corners}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--point", required=True)
    ap.add_argument("--original", type=Path, required=True)
    ap.add_argument("--original-units", type=Path, required=True)
    ap.add_argument("--rerun-root", type=Path, required=True)
    ap.add_argument("--control", type=int, action="append", default=[])
    ap.add_argument("--out-dir", type=Path, required=True)
    args = ap.parse_args(argv)
    out = merge(args.point, json.loads(args.original.read_text()), args.original_units, args.rerun_root, set(args.control))
    path = args.out_dir / f"request_decision_{args.point}" / "report.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=2) + "\n")
    print(f"{path}: {len(out['corners'])} rerun draw(s) " + str([c["monte_carlo"]["sample_index"] for c in out["corners"]]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
