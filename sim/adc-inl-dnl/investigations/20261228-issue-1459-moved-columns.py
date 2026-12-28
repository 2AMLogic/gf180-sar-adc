#!/usr/bin/env python3
"""Moved-column disposition tables for the INL / DNL V_DD-network re-take (issue #1459).

    python3 sim/adc-inl-dnl/investigations/20261228-issue-1459-moved-columns.py \
        [--old-ideal ID] [--old-vddnet ID] [--new-ideal ID] [--new-vddnet ID] \
        [--lead LABEL OLD_ID NEW_ID ...]

Reads the four committed records of the September -> 2026-12-28 re-take of
`sim/adc-inl-dnl`'s V_DD-network pair through sim/tools/corner_table.py and
prints, per arm, every measurement column with the corner of its largest
|new - old|, the old and new value there and whether it is *moved*:
|new - old| > max(1e-3, 1 % of the larger magnitude) in the column's own unit,
the same reporting tolerance as sim/dr0014-sampling/requal_delta.py. It is a
reporting threshold, not a spec bound.

Columns are grouped into families (inl_t*, dnl_*, decerr_t*, terr_t*, code_t*,
gain_err_lsb, vref_droop_mv) and each family is summarised by its largest
move. It then re-reads every record's per-corner verdict and re-checks every
corner of the 65 limited measurements against the manifest `checks` block
(sim/adc-inl-dnl/testbench/tb.json), so the disposition text can say 27/27
PASS and inside-bounds from the records rather than from prose.

`--lead LABEL OLD NEW` (repeatable) adds the same per-family largest-move
table for any other pair of adc-inl-dnl records; the disposition note uses it
for the pairs that change one factor between their baselines. Nothing is
transcribed by hand. Stdlib only.

Only complete comparisons are scored: a record with a non-numeric measurement
cell (for example a corner that ended in ERROR), or two records whose corner or
column sets differ, stop the script with a message naming what is missing.
"""

import argparse
import json
import sys
from pathlib import Path

EXPERIMENT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(EXPERIMENT.parent / "tools"))
from corner_table import parse_record  # noqa: E402

RECORDS = EXPERIMENT / "records"
MANIFEST = EXPERIMENT / "testbench" / "tb.json"

DEFAULT_PAIRS = {
    "old-ideal": "20261007-044826-800bf53",
    "old-vddnet": "20261007-044830-800bf53",
    "new-ideal": "20261228-034026-58677e0",
    "new-vddnet": "20261228-031735-58677e0",
}

REL, ABS = 0.01, 1e-3
FAMILIES = (
    ("inl_t*", "inl_t"), ("dnl_*", "dnl_"), ("decerr_t*", "decerr_t"),
    ("terr_t*", "terr_t"), ("code_t*", "code_t"),
    ("gain_err_lsb", "gain_err_lsb"), ("vref_droop_mv", "vref_droop_mv"),
)


def family(col):
    for label, prefix in FAMILIES:
        if col.startswith(prefix):
            return label
    return "other"


def load(record_id):
    try:
        rows = parse_record(RECORDS / f"{record_id}.md")
    except (OSError, ValueError) as exc:
        sys.exit(f"{record_id}: {exc}")
    bad = {c: n for c, r in rows.items()
           if (n := sum(1 for k, v in r.items() if k != "pass/fail" and not isinstance(v, float)))}
    if bad:
        sys.exit(f"{record_id}: incomplete record, {sum(bad.values())} non-numeric measurement "
                 f"cells at {len(bad)} of {len(rows)} corners: {', '.join(bad)}")
    return rows


def load_pair(old_id, new_id):
    """Two records over the same corners and columns, or exit."""
    old, new = load(old_id), load(new_id)
    for what, a, b in (("corner", set(old), set(new)),
                       ("column", {k for r in old.values() for k in r},
                        {k for r in new.values() for k in r})):
        if a != b:
            sys.exit(f"{old_id} -> {new_id}: {what} sets differ: {', '.join(sorted(a ^ b))}")
    return old, new


def moved(old, new):
    """Per column: moved flag from the tolerance ratio; the corner of the largest |new - old|.

    A column is moved when |new - old| > max(ABS, REL * larger magnitude) at any
    corner. The row reported for it is the corner of the largest ABSOLUTE move,
    which can be another corner (a small value moving by its own 1 % scores a
    higher ratio than a large value moving ten times further).
    """
    corners = [c for c in old if c in new]
    cols = list(dict.fromkeys(n for c in corners for n in old[c] if n != "pass/fail"))
    rows = {}
    for col in cols:
        best, top = None, None
        for c in corners:
            o, n = old[c][col], new[c][col]
            if not (isinstance(o, float) and isinstance(n, float)):
                continue
            tol = max(ABS, REL * max(abs(o), abs(n)))
            score = abs(n - o) / tol
            if best is None or score > best[0]:
                best = (score, c, o, n)
            if top is None or round(abs(n - o), 10) > round(abs(top[3] - top[2]), 10):
                top = (score, c, o, n)
        if best is not None:
            rows[col] = (best[0],) + top[1:]
    return corners, cols, rows


def table(title, old_id, new_id, only_moved=False):
    old, new = load_pair(old_id, new_id)
    corners, cols, rows = moved(old, new)
    print(f"### {title}")
    print()
    print(f"old `{old_id}`: {len(old)} corners; new `{new_id}`: {len(new)} corners; "
          f"paired {len(corners)}")
    print()
    print("| column | family | old | new | \\|new - old\\| | corner | moved |")
    print("|---|---|---:|---:|---:|---|---|")
    n_moved = 0
    for col in cols:
        score, c, o, n = rows[col]
        flag = score > 1
        n_moved += flag
        if only_moved and not flag:
            continue
        print(f"| `{col}` | `{family(col)}` | {o:.6g} | {n:.6g} | {abs(n - o):.6g} | "
              f"`{c}` | {'yes' if flag else 'no'} |")
    print()
    print(f"{n_moved} of {len(cols)} columns moved beyond the tolerance "
          f"(max({ABS:g}, {REL:g} x larger magnitude)) in this arm.")
    print()
    return cols, rows, n_moved


def top_move(cols, rows):
    """(column, corner, old, new) of the largest |new - old| among the MOVED columns,
    or None when none moved. Ties at 10 decimal places resolve to the first corner
    in record order."""
    fam = [c for c in cols if rows[c][0] > 1]
    if not fam:
        return None
    col = max(fam, key=lambda c: round(abs(rows[c][3] - rows[c][2]), 10))
    _, c, o, n = rows[col]
    return col, c, o, n


def family_summary(title, pairs):
    """Largest move per family per arm; `pairs` is [(arm label, cols, rows)]."""
    print(f"### {title}")
    print()
    head = " | ".join(f"{arm}: moved | largest \\|new - old\\| | column | corner | old | new"
                     for arm, _, _ in pairs)
    print(f"| family | {head} |")
    print("|---|" + "---|---:|---|---|---:|---:|" * len(pairs))
    for label, _ in FAMILIES + (("other", ""),):
        cells = []
        for _, cols, rows in pairs:
            fam = [c for c in cols if family(c) == label]
            if not fam:
                cells += ["—", "—", "—", "—", "—", "—"]
                continue
            nm = sum(1 for c in fam if rows[c][0] > 1)
            top = top_move(fam, rows)
            if top is None:
                cells += [f"0 of {len(fam)}", "none", "—", "—", "—", "—"]
                continue
            col, c, o, n = top
            cells += [f"{nm} of {len(fam)}", f"{abs(n - o):.6g}", f"`{col}`", f"`{c}`",
                      f"{o:.6g}", f"{n:.6g}"]
        print(f"| `{label}` | " + " | ".join(cells) + " |")
    tot = []
    for _, cols, rows in pairs:
        nm = sum(1 for c in cols if rows[c][0] > 1)
        top = top_move(cols, rows)
        if top is None:
            tot += [f"0 of {len(cols)}", "none", "—", "—", "—", "—"]
            continue
        col, c, o, n = top
        tot += [f"{nm} of {len(cols)}", f"{abs(n - o):.6g}", f"`{col}`", f"`{c}`",
                f"{o:.6g}", f"{n:.6g}"]
    print("| **all columns** | " + " | ".join(tot) + " |")
    print()


def verdicts_and_bounds(ids):
    checks = json.loads(MANIFEST.read_text(encoding="utf-8"))["checks"]
    print("### Verdicts and manifest bounds, re-read from the records")
    print()
    print(f"manifest `{MANIFEST.relative_to(EXPERIMENT.parents[1])}`: "
          f"{len(json.loads(MANIFEST.read_text(encoding='utf-8'))['measure'])} measurements, "
          f"{len(checks)} with a limit")
    print()
    print("| record | corners | verdicts | limited columns | corners outside a limit |")
    print("|---|---:|---|---:|---:|")
    worst = []
    for rid in ids:
        rows = load(rid)
        vs = sorted({str(r["pass/fail"]).split()[0] for r in rows.values()})
        outside, n_lim = [], 0
        for name, lim in checks.items():
            if not any(name in r for r in rows.values()):
                continue
            n_lim += 1
            for c, r in rows.items():
                v = r.get(name)
                if not isinstance(v, float):
                    continue
                lo, hi = lim.get("min"), lim.get("max")
                if (lo is not None and v < lo) or (hi is not None and v > hi):
                    outside.append(f"`{name}` `{c}` {v:.6g}")
        print(f"| `{rid}` | {len(rows)} | {', '.join(vs)} | {n_lim} | "
              f"{len(outside)}{' (' + '; '.join(outside) + ')' if outside else ''} |")
        worst.append((rid, rows))
    print()
    for name in ("inl_t255_lsb", "inl_t768_lsb", "inl_t896_lsb", "dnl_t767_t768_lsb",
                 "dnl_t128_t129_lsb", "vref_droop_mv"):
        lim = checks[name]
        parts = []
        for rid, rows in worst:
            c = max(rows, key=lambda k: abs(rows[k][name]))
            v = rows[c][name]
            lo, hi = lim.get("min"), lim.get("max")
            if lo is None:
                span = hi - v
            elif hi is None:
                span = v - lo
            else:
                span = min(abs(v - lo), abs(hi - v))
            parts.append(f"`{rid}` {v:+.6g} (`{c}`), {span:.4g} from its bound")
        print(f"- `{name}` (bound {lim.get('min', '—')} … {lim.get('max', '—')}): "
              + "; ".join(parts))
    print()


def linearity_shape(ids, pairs):
    """Worst |INL| / |DNL| per record, and toward / away from zero per arm."""
    print("### Linearity terms: worst magnitudes, and direction of the move")
    print()
    print("| record | worst \\|INL\\| (column, corner) | worst \\|DNL\\| (column, corner) | "
          "corners with any \\|INL\\| or \\|DNL\\| > 0.5 LSB | > 1 LSB |")
    print("|---|---|---|---:|---:|")
    for rid in ids:
        rows = load(rid)
        worst = {}
        for fam in ("inl_t", "dnl_"):
            cols = [n for n in next(iter(rows.values())) if n.startswith(fam) and n != "pass/fail"]
            col, c = max(((n, k) for k in rows for n in cols),
                         key=lambda t: abs(rows[t[1]][t[0]]))
            worst[fam] = (abs(rows[c][col]), col, c)
        over05 = over1 = 0
        for k, r in rows.items():
            m = max(abs(r[n]) for n in r if (n.startswith("inl_t") or n.startswith("dnl_"))
                    and isinstance(r[n], float))
            over05 += m > 0.5
            over1 += m > 1.0
        w1, w2 = worst["inl_t"], worst["dnl_"]
        print(f"| `{rid}` | {w1[0]:.6g} (`{w1[1]}`, `{w1[2]}`) | {w2[0]:.6g} (`{w2[1]}`, "
              f"`{w2[2]}`) | {over05} of {len(rows)} | {over1} of {len(rows)} |")
    print()
    for arm, old_id, new_id in pairs:
        old, new = load_pair(old_id, new_id)
        _, cols, rows = moved(old, new)

        def worst_mag(rows_, col):
            k = max(rows_, key=lambda q: abs(rows_[q][col]))
            return abs(rows_[k][col]), k

        def direction(col):
            d = round(worst_mag(new, col)[0] - worst_mag(old, col)[0], 10)
            return "smaller" if d < 0 else "larger" if d > 0 else "equal"

        lin = [c for c in cols if family(c) in ("inl_t*", "dnl_*")]
        split = {d: [c for c in lin if direction(c) == d] for d in ("smaller", "larger", "equal")}
        away = split["larger"]
        detail = ""
        if away:
            big_away = max(away, key=lambda c: worst_mag(new, c)[0])
            (mo, co), (mn, cn) = worst_mag(old, big_away), worst_mag(new, big_away)
            detail = (f"; largest of those `{big_away}`: worst magnitude {mo:.6g} (`{co}`) -> "
                      f"{mn:.6g} (`{cn}`)")
        print(f"- {arm} arm, {len(lin)} linearity columns, worst magnitude in `{new_id}` "
              f"against `{old_id}`: {len(split['smaller'])} smaller, {len(away)} larger"
              f"{detail}, {len(split['equal'])} equal. Larger: "
              + (", ".join(f"`{c}`" for c in away) or "none") + ". Equal: "
              + (", ".join(f"`{c}`" for c in split["equal"]) or "none") + ".")
        moved_cols = [c for c in cols if rows[c][0] > 1]
        by_family = []
        for flabel, _ in FAMILIES:
            fam = [c for c in moved_cols if family(c) == flabel]
            if fam:
                n_larger = sum(1 for c in fam if direction(c) == "larger")
                by_family.append(f"`{flabel}` {n_larger} of {len(fam)}")
        total = sum(1 for c in moved_cols if direction(c) == "larger")
        print(f"- {arm} arm, moved columns with a larger worst magnitude: {total} of "
              f"{len(moved_cols)}" + (f" ({', '.join(by_family)})" if by_family else "") + ".")
    print()


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for key in DEFAULT_PAIRS:
        ap.add_argument(f"--{key}", default=DEFAULT_PAIRS[key])
    ap.add_argument("--lead", nargs=3, action="append", default=[], metavar=("LABEL", "OLD", "NEW"))
    ap.add_argument("--full", action="store_true",
                    help="print every column per arm, not only the moved ones")
    args = ap.parse_args()

    ids = [args.old_ideal, args.old_vddnet, args.new_ideal, args.new_vddnet]
    verdicts_and_bounds(ids)
    print("## Largest move per family, September -> 2026-12-28, both arms")
    print()
    pairs = []
    for arm, old_id, new_id in (("ideal", args.old_ideal, args.new_ideal),
                                ("V_DD network", args.old_vddnet, args.new_vddnet)):
        cols, rows, _ = table(f"{arm} arm: `{old_id}` -> `{new_id}`", old_id, new_id,
                              only_moved=not args.full)
        pairs.append((arm, cols, rows))
    family_summary("Per family", pairs)
    linearity_shape(ids, (("ideal", args.old_ideal, args.new_ideal),
                          ("V_DD network", args.old_vddnet, args.new_vddnet)))
    for label, old_id, new_id in args.lead:
        old, new = load_pair(old_id, new_id)
        corners, cols, rows = moved(old, new)
        print(f"### Lead: {label} (`{old_id}` -> `{new_id}`, {len(corners)} paired corners)")
        print()
        print("| family | columns | moved | largest \\|new - old\\| among moved | column | corner | old | new |")
        print("|---|---:|---:|---:|---|---|---:|---:|")
        for flabel, _ in FAMILIES + (("other", ""),):
            fam = [c for c in cols if family(c) == flabel]
            if not fam:
                continue
            nm = sum(1 for c in fam if rows[c][0] > 1)
            top = top_move(fam, rows)
            if top is None:
                print(f"| `{flabel}` | {len(fam)} | 0 | none | — | — | — | — |")
                continue
            col, c, o, n = top
            print(f"| `{flabel}` | {len(fam)} | {nm} | {abs(n - o):.6g} | `{col}` | `{c}` | "
                  f"{o:.6g} | {n:.6g} |")
        big = max(cols, key=lambda c: round(abs(rows[c][3] - rows[c][2]), 10))
        _, c, o, n = rows[big]
        differing = sum(1 for k in corners for col in cols if old[k][col] != new[k][col])
        lin = [c for c in cols if family(c) in ("inl_t*", "dnl_*")]
        bl = max(lin, key=lambda c: round(abs(rows[c][3] - rows[c][2]), 10))
        print()
        print(f"Largest \\|new - old\\| over all {len(cols)} columns: {abs(n - o):.3g} (`{big}` at "
              f"`{c}`, {o:.6g} -> {n:.6g}); over the {len(lin)} linearity columns: "
              f"{abs(rows[bl][3] - rows[bl][2]):.3g} (`{bl}`); {differing} of "
              f"{len(corners) * len(cols)} cells differ at all.")
        print()


if __name__ == "__main__":
    main()
