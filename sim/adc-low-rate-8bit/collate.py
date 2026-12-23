#!/usr/bin/env python3
"""Collate this experiment's records: per-record worst cases, how far each one
moves the result from a reference run, and the total error at 8 bits.

    python3 sim/adc-low-rate-8bit/collate.py REFERENCE RECORD [RECORD ...]

Arguments are record ids. REFERENCE is the run every other one is compared with:
the lowest V_cm source resistance to find the settling limit, or the schematic
5 kohm run for the extracted core and the V_cm DC error. Only committed records
are read, so anyone can repeat it without a simulator.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "sim" / "tools"))

import corner_table  # noqa: E402  (path-dependent)

#: The mismatch and offset terms the simulations leave out, in LSB at 8 bits,
#: from records that already exist. 10-bit LSB divided by 4, except the last.
OUTSIDE_TERMS = {
    # vos_3sig_lsb, worst of 45 corners
    "comparator offset, 3 sigma (20260816-050001-d002e66)": 1.19237 / 4,
    # max_inl_empirical_3sigma_lsb
    "CDAC mismatch INL, 3 sigma (20260816-125421-737d16e)": 0.2755772 / 4,
    # 3 x measured_sigma_gain_error_lsb
    "CDAC mismatch gain, 3 sigma (20260816-125421-737d16e)": 3 * 0.1595104 / 4,
    # -4.3549 mV at ff_125c_3.3v, the worst of 45 corners in LSB
    "extracted comparator's fixed offset (20260814-215626-f613571)":
        4.3549 / (3.3 / 256 * 1e3),
}
DRAFT_BOUND_LSB8 = 2.0
COLUMNS = ("offset_lsb8", "gain_err_lsb8", "inl_worst_lsb8", "dnl_worst_lsb8",
           "err_min_lsb8", "err_max_lsb8", "rnd_worst_lsb8", "dec_worst_lsb8")

_TEMP = re.compile(r"_(-?\d+)c_")
Points = dict[str, dict[str, "float | None"]]


def read(record_id: str) -> Points:
    path = HERE / "records" / f"{record_id}.md"
    points = corner_table.numeric_points(corner_table.parse_record(path))
    gaps = [c for c, row in points.items() if row.get("err_worst_lsb8") is None]
    if len(gaps) == len(points):
        raise SystemExit(f"{record_id}: no point has a result")
    if gaps:
        print(f"{record_id}: LEFT OUT, no result at {len(gaps)} points: {', '.join(gaps)}")
    return {c: row for c, row in points.items() if c not in gaps}


def cold(points: Points) -> Points:
    """The points up to 27 C: the part of the grid inside -40..85 C."""
    return {c: r for c, r in points.items() if int(_TEMP.search(c)[1]) <= 85}


def worst(points: Points, name: str) -> tuple[float, str]:
    corner = max(points, key=lambda c: abs(points[c][name]))
    return points[corner][name], corner


def wrong_codes(points: Points) -> list[str]:
    """`corner: transition` where the top 8 bits are not the expected code."""
    return [
        f"{corner}: {name[6:]}"
        for corner, row in points.items() for name, value in row.items()
        if name.startswith("code_t") and int(value) // 4 != int(name[6:]) // 4
    ]


def largest_move(points: Points, reference: Points) -> tuple[float, str]:
    """Largest change of any transition against the reference, over the corners
    both runs have."""
    moves = {
        f"{corner} t{name[5:-5]}": points[corner][name] - reference[corner][name]
        for corner in points if corner in reference
        for name in points[corner] if re.fullmatch(r"err_t\d+_lsb8", name)
    }
    where = max(moves, key=lambda k: abs(moves[k]))
    return moves[where], where


def total_errors(points: Points) -> dict[str, float]:
    """Largest |code - input| in LSB at 8 bits, for both ways to get 8 bits.

    A plain sum: every term outside the simulation at its worst, with the sign
    that hurts. Dropping two bits only ever makes the code too low, by up to
    1 LSB, so there the lowest simulated error adds to it and the highest does
    not. Adding 2 first makes quantization +/- 1/2 LSB.
    """
    low = min(row["err_min_lsb8"] for row in points.values())
    high = max(row["err_max_lsb8"] for row in points.values())
    outside = sum(OUTSIDE_TERMS.values())
    return {
        "top 8 bits": max(1.0 - low, high) + outside,
        "add 2, then top 8 bits":
            0.5 + abs(worst(points, "rnd_worst_lsb8")[0]) + outside,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("reference")
    p.add_argument("records", nargs="*")
    args = p.parse_args(argv)
    runs = {r: read(r) for r in [args.reference, *args.records]}
    reference = runs[args.reference]

    for record_id, points in runs.items():
        print(f"\n== {record_id}: {len(points)} points")
        for label, subset in (("all", points), ("up to 27 C", cold(points))):
            cells = []
            for name in COLUMNS:
                value, corner = worst(subset, name)
                cells.append(f"{name} {value:+.4f} ({corner})")
            print(f"  {label}: " + "; ".join(cells))
        for label, subset in (("all", points), ("up to 27 C", cold(points))):
            move, where = largest_move(subset, reference)
            print(f"  largest move against {args.reference} ({label}):"
                  f" {move:+.4f} LSB ({where})")
        bad = wrong_codes(points)
        print(f"  wrong 8-bit codes: {len(bad)}" + (f" ({'; '.join(bad[:6])})" if bad else ""))
        for label, subset in (("all", points), ("up to 27 C", cold(points))):
            for name, total in total_errors(subset).items():
                verdict = "inside" if total <= DRAFT_BOUND_LSB8 else "OUTSIDE"
                shared = {c: r for c, r in reference.items() if c in subset}
                print(f"  total ({label}), {name}: {total:.3f} LSB,"
                      f" {verdict} +/- {DRAFT_BOUND_LSB8:g}"
                      f" (reference at the same corners: {total_errors(shared)[name]:.3f})")

    print("\n== terms added to every total (LSB at 8 bits)")
    for name, value in OUTSIDE_TERMS.items():
        print(f"  {value:.4f}  {name}")
    print(f"  {sum(OUTSIDE_TERMS.values()):.4f}  sum")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
