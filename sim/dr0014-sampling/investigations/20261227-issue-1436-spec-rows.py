#!/usr/bin/env python3
"""Before/after verdict table for the spec-bearing rows of a dr0014-sampling pair.

    python3 sim/dr0014-sampling/investigations/20261227-issue-1436-spec-rows.py OLD_ID NEW_ID

Companion to sim/dr0014-sampling/requal_delta.py (which reports the largest
|new - old| per measurement over the matched corner ids): this one reads the
same two per-corner tables through sim/tools/corner_table.py and, for each
spec-bearing measurement, reports the worst corner of EACH record against the
existing threshold, the largest absolute old-vs-new delta with its corner, and
the verdict before and after. Thresholds are the manifest's own `checks`
(sim/dr0014-sampling/testbench-extracted/tb.json) except for
tp_inj_signal_dep_lsb, which the manifest carries in its claim text only
(README.md "Gain error, systematic": <= 0.5 LSB) and which is read here from
the manifest claim so the number is not restated. A verdict is PASS when every
matched corner of that record lies inside the closed interval [min, max].
Stdlib only.
"""

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXPERIMENT = HERE.parent
sys.path.insert(0, str(EXPERIMENT.parent / "tools"))
from corner_table import parse_record  # noqa: E402

RECORDS = EXPERIMENT / "records"
MANIFEST = EXPERIMENT / "testbench-extracted" / "tb.json"

#: (measurement, spec row, threshold source). `None` limits are filled from
#: the manifest; tp_inj_signal_dep_lsb is parsed from the claim text.
ROWS = (
    ("tp_inj_signal_dep_lsb", "Gain error, systematic (README target specification)",
     "claim: <= 0.5 LSB"),
    ("bp_inj_mis_lsb", "Offset (side-to-side injection mismatch)", "manifest checks"),
    ("samp_inl_l1_lsb", "INL, endpoint fit at 1/4 scale", "manifest checks"),
    ("samp_inl_l2_lsb", "INL, endpoint fit at 1/2 scale", "manifest checks"),
    ("samp_inl_l3_lsb", "INL, endpoint fit at 3/4 scale", "manifest checks"),
    ("hold_l4_lsb", "end-to-end liveness window (not a spec row)", "manifest checks"),
)


def limits_for(name, checks, claim_limit):
    if name == "tp_inj_signal_dep_lsb":
        return -claim_limit, claim_limit
    spec = checks[name]
    return float(spec["min"]), float(spec["max"])


def claim_gain_limit(claim: str) -> float:
    m = re.search(r"Gain error, systematic \(\s*<=\s*([0-9.]+)\s*LSB", claim)
    if not m:
        sys.exit("could not read the Gain error, systematic limit from the manifest claim")
    return float(m.group(1))


def worst(rows, name):
    corner, value = None, None
    for c, r in rows.items():
        v = r[name]
        if not isinstance(v, float):
            sys.exit(f"{c}/{name}: non-numeric cell {v!r}; the grid is incomplete")
        if value is None or abs(v) > abs(value):
            corner, value = c, v
    return corner, value


def max_delta(old, new, name):
    corner, best = None, None
    for c in old:
        if c not in new:
            continue
        d = new[c][name] - old[c][name]
        if best is None or abs(d) > abs(best):
            corner, best = c, d
    return corner, best


def verdict(rows, name, lo, hi):
    bad = [c for c, r in rows.items() if not (lo <= r[name] <= hi)]
    return "PASS" if not bad else "FAIL (" + ", ".join(bad) + ")"


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__.splitlines()[0])
    old_id, new_id = sys.argv[1], sys.argv[2]
    manifest = json.loads(MANIFEST.read_text())
    checks = manifest["checks"]
    claim_limit = claim_gain_limit(manifest["claim"])
    old, new = parse_record(RECORDS / f"{old_id}.md"), parse_record(RECORDS / f"{new_id}.md")
    paired = [c for c in old if c in new]
    print(f"old {old_id}: {len(old)} corners; new {new_id}: {len(new)} corners; paired {len(paired)}")
    print(f"threshold for tp_inj_signal_dep_lsb read from the manifest claim: |x| <= {claim_limit:g} LSB")
    print()
    print("| measurement | spec row | threshold | worst old (corner) | worst new (corner) "
          "| largest abs delta (corner) | old | new | before | after |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for name, row, source in ROWS:
        lo, hi = limits_for(name, checks, claim_limit)
        oc, ov = worst(old, name)
        nc, nv = worst(new, name)
        dc, dv = max_delta(old, new, name)
        print(f"| `{name}` | {row} | [{lo:g}, {hi:g}] ({source}) "
              f"| {ov:.6g} (`{oc}`) | {nv:.6g} (`{nc}`) "
              f"| {dv:+.6g} (`{dc}`) | {old[dc][name]:.6g} | {new[dc][name]:.6g} "
              f"| {verdict(old, name, lo, hi)} | {verdict(new, name, lo, hi)} |")
    print()
    print("Measurements with no threshold of their own (reported, not graded): "
          "`samp_inl_worst_lsb`, `samp_gain_err_lsb`, `samp_gain_ratio`.")


if __name__ == "__main__":
    main()
