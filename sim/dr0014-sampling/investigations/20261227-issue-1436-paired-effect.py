#!/usr/bin/env python3
"""V_DD pin-network paired effect, old pair vs new pair, for the dr0014-sampling records.

    python3 sim/dr0014-sampling/investigations/20261227-issue-1436-paired-effect.py \
        OLD_IDEAL OLD_VDDNET NEW_IDEAL NEW_VDDNET

Effect = (V_DD-network arm) - (ideal arm) at the same corner, computed for the
old pair and the new pair of records through sim/tools/corner_table.py. For
each measurement the table gives the old effect at the corner where it is
largest in magnitude, the new effect at that same corner, and the corner where
the two effects differ most (with that difference). The footer line counts the
measurements whose effect differs by more than the requal_delta tolerance,
max(1e-3, 1 % of the larger effect magnitude), and prints the spec-bearing
effect at the corner sim/requalification-595-dr0014-sampling.md quoted.
Stdlib only.
"""

import sys
from pathlib import Path

EXPERIMENT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(EXPERIMENT.parent / "tools"))
from corner_table import parse_record  # noqa: E402

RECORDS = EXPERIMENT / "records"
SPEC_ROWS = ("tp_inj_signal_dep_lsb", "bp_inj_mis_lsb", "samp_inl_l1_lsb", "samp_inl_l2_lsb",
             "samp_inl_l3_lsb", "samp_inl_worst_lsb", "samp_gain_err_lsb")


def load(record_id):
    return parse_record(RECORDS / f"{record_id}.md")


def main():
    if len(sys.argv) != 5:
        sys.exit(__doc__.splitlines()[0])
    old_ideal, old_vdd, new_ideal, new_vdd = (load(r) for r in sys.argv[1:5])
    corners = [c for c in old_ideal if c in old_vdd and c in new_ideal and c in new_vdd]
    cols = [c for c in old_ideal[corners[0]] if c != "pass/fail"]
    print(f"paired corners: {len(corners)}; measurements: {len(cols)}")
    print()
    print("| measurement | V_DD-network effect old (V_DD arm - ideal arm) at its largest-abs corner "
          "| same corner, new | largest |old effect - new effect| (corner) |")
    print("|---|---|---|---|---|")
    rows = []
    for m in cols:
        co = max(corners, key=lambda c: abs(old_vdd[c][m] - old_ideal[c][m]))
        oe = old_vdd[co][m] - old_ideal[co][m]
        ne = new_vdd[co][m] - new_ideal[co][m]
        best = None
        for c in corners:
            o = old_vdd[c][m] - old_ideal[c][m]
            n = new_vdd[c][m] - new_ideal[c][m]
            tol = max(1e-3, 0.01 * max(abs(o), abs(n)))
            if best is None or abs(n - o) / tol > best[0]:
                best = (abs(n - o) / tol, c, n - o)
        rows.append((best[0], m, co, oe, ne, best[1], best[2]))
    for _, m, co, oe, ne, cd, dd in sorted(rows, reverse=True)[:12]:
        print(f"| `{m}` | {oe:+.6g} (`{co}`) | {ne:+.6g} | {dd:+.4g} (`{cd}`) |")
    print()
    moved = [r for r in rows if r[0] > 1]
    top = max(rows)
    print(f"{len(moved)} of {len(cols)} measurements have a V_DD-network effect that itself moved beyond "
          f"the requal_delta tolerance between the old and new pair; largest ratio to tolerance "
          f"{top[0]:.3g} (`{top[1]}`).")
    print()
    c = "tt_-40c_3.63v"
    m = "samp_gain_err_lsb"
    print(f"{m} V_DD-network effect at {c}: old {old_vdd[c][m] - old_ideal[c][m]:+.6g} "
          f"new {new_vdd[c][m] - new_ideal[c][m]:+.6g}")
    print()
    print("Spec-bearing rows: largest |effect| over the grid in each pair, and the largest change of "
          "the effect between the pairs:")
    for m in SPEC_ROWS:
        oe_max = max(corners, key=lambda c: abs(old_vdd[c][m] - old_ideal[c][m]))
        ne_max = max(corners, key=lambda c: abs(new_vdd[c][m] - new_ideal[c][m]))
        ch = max(rows, key=lambda r: abs(r[6]) if r[1] == m else -1)
        print(f"- `{m}`: old {old_vdd[oe_max][m] - old_ideal[oe_max][m]:+.6g} LSB (`{oe_max}`), "
              f"new {new_vdd[ne_max][m] - new_ideal[ne_max][m]:+.6g} LSB (`{ne_max}`); "
              f"largest change {ch[6]:+.4g} LSB (`{ch[5]}`)")


if __name__ == "__main__":
    main()
