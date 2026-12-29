#!/usr/bin/env python3
"""Build the `klt yield` sample set + spec limits for the #655 ADC_BLOCK offset campaign's
**Claim B**: the raw absolute-offset yield per PVT corner, reported SEPARATELY from the DR-0038
option 1 spread verdict (Claim A, graded by `testbench/analyze_campaign.py decide`) and never
entering it (README 6.1, 6.5; DR-0038 option 3).

This is a pure reformatting step -- it invents no numbers. It reads two committed outputs of the
same `analyze_campaign.py decide` run:

  - `draws-decision.csv` (`--draws-csv`): one row per decision draw -- corner, V_REF, seed,
    mismatch seed, ascending threshold, failure, censoring side, rerun and provisional flags;
  - `decision.json` (`--out`): the grader's per-corner summary (valid / failed / censored counts).

A corner with any `provisional` draw (a 6.6 rerun, passed or failed, whose executed models are
unverified) is withheld: no samples and no limits, so no yield verdict; `limit_source` names it.
The other corners are emitted as usual.

and emits, per other PVT corner, one measurement `offset_abs_<point>_lsb`:

  - `samples`: the valid draws' ascending thresholds in that corner's OWN LSB (V_REF / 1024 at its
    6.3 decision reference), so the 2 LSB limit is the same number everywhere;
  - `errored`: draws the fleet never returned (tooling; excluded from the yield denominator);
  - `failed_unmeasurable`: deterministic circuit failures (failed again on the identical-seed
    rerun, 6.6) AND censored draws -- README 6.6 counts both as an exceedance for Claim B, which
    is `failed_unmeasurable`'s treatment, not klt's `censored` (excluded);
  - limits `+/- (2 LSB - 0.25 mV)` in LSB: 6.6 judges an exceedance on `|offset| + 0.25 mV`, the
    worse edge of the estimator's bin, which is the same statement as `|offset| <= 2 LSB - 0.25 mV`,
    so quantisation can add exceedances, never hide them;
  - `target_yield` and `target_ci_halfwidth` from `sample_size.claim_b_plan(N)`, fixed by the
    decision size before any decision draw, so a zero-exceedance corner reads
    `sample_size.verdict: sufficient` (the one-sided 6.5 table would read `insufficient` under
    klt's two-sided interval);
  - `negative_control`: `not_applicable` -- the campaign's control is mismatch-OFF, which removes
    the spread this row measures and can only improve it; its zero-spread result is in the record.

Usage: `python3 build_yield_evidence.py [--draws-csv D] [--decision J]`. Deterministic and
idempotent (a derived view, like every `yield-evidence*/` bundle). Run `klt yield` with the
`[yield]` extra in a throwaway environment (`uvx --from "klayout-tools[yield]" klt yield ...`);
the committed report records the klt and `klt-yield-native` versions it was produced with, and
the next run must pin the same ones to reproduce the bytes.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
TB = HERE.parent / "testbench"
sys.path.insert(0, str(TB))
sys.path.insert(0, str(HERE.parents[1] / "tools"))

import yield_evidence as ye  # noqa: E402
from sample_size import claim_b_plan  # noqa: E402

STEP_MV = 0.5                 # testbench/gen_pilot.STEP_V
BOUND_LSB = 2.0               # DR-0006 / DR-0038
NEGATIVE_CONTROL_REASON = (
    "the campaign's control is mismatch-OFF (sw_stat_mismatch=0, the batch-compatibility gate): it removes "
    "the offset spread this row measures and so can only improve it; its zero-spread result is in the "
    "campaign record, it is not a yield-degradation control"
)
LIMIT_SOURCE = (
    "README.md target specification Offset error <= 2 LSB, untrimmed (DR-0006), read for Claim B as raw "
    "|offset| (DR-0038 option 3: reported separately, never the option 1 verdict); limits are 2 LSB minus "
    "half the 0.5 mV estimator step because README 6.6 judges an exceedance on |offset| + 0.25 mV"
)


def read_draws(path: Path) -> dict[str, dict]:
    """Per corner: valid samples in LSB, and the klt yield count categories."""
    by: dict[str, dict] = defaultdict(lambda: {"samples_mv": [], "errored": 0, "failed_unmeasurable": 0, "vref": None, "provisional": []})
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            c = by[row["point"]]
            c["vref"] = float(row["vref_v"])
            if row["provisional"] == "True":
                c["provisional"].append(int(row["sample_index"]))
            if row["failure"] in ("", "None"):
                c["samples_mv"].append(float(row["vos_mv"]))
            elif row["failure"].startswith("missing"):
                c["errored"] += 1
            else:
                c["failed_unmeasurable"] += 1        # deterministic failure or censored: an exceedance (6.6)
    return by


def build(draws_csv: Path, decision_json: Path, out_dir: Path) -> dict:
    decision = json.loads(decision_json.read_text())
    n = decision["decision_n"]
    plan = claim_b_plan(n)
    by = read_draws(draws_csv)
    missing = {g["point"]["name"]: g["n_valid"] + g["n_failed"] for g in decision["corners"]}
    measurements, limits, withheld = [], {}, []
    for g in decision["corners"]:                       # the graded corners only: one still on the fleet has no V_REF
        name = g["point"]["name"]
        c = by[name]
        if c["provisional"]:
            withheld.append(f"{name} (draws {', '.join(map(str, c['provisional']))})")
            continue
        lsb_mv = c["vref"] / 1024 * 1e3
        c["errored"] += max(n - missing.get(name, n), 0)   # draws the fleet never returned
        lim = BOUND_LSB - STEP_MV / 2 / lsb_mv
        mname = f"offset_abs_{name}_lsb"
        entry = {
            "name": mname,
            "unit": "LSB",
            "samples": [v / lsb_mv for v in c["samples_mv"]],
            "errored": c["errored"],
        }
        if c["failed_unmeasurable"]:
            entry["failed_unmeasurable"] = c["failed_unmeasurable"]
        entry["negative_control"] = {"not_applicable": True, "reason": NEGATIVE_CONTROL_REASON}
        entry["source_corners"] = [name]
        measurements.append(entry)
        limits[mname] = {"min": -lim, "max": lim, "target_yield": plan["target_yield"]}
    limit_source = LIMIT_SOURCE
    if withheld:
        note = "Withheld, no yield verdict: provisional 6.6 rerun results at " + "; ".join(withheld)
        if not measurements:
            raise ValueError(f"nothing to emit. {note}")
        limit_source += f". {note}"
        print(f"  {note}")
    out_dir.mkdir(parents=True, exist_ok=True)
    inputs = [draws_csv.resolve(), decision_json.resolve()]
    rel_to = TB.parent if all(i.is_relative_to(TB.parent.resolve()) for i in inputs) else Path(os.path.commonpath(inputs))
    ye.write_bundle(out_dir, measurements, limits, inputs, rel_to=rel_to,
                    limit_source=limit_source, target_ci_halfwidth=plan["target_ci_halfwidth"])
    print(f"  {len(measurements)} corners x N={n}; target_yield {plan['target_yield']} at CI half-width "
          f"{plan['target_ci_halfwidth']} ({plan['rule']})")
    return plan


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--draws-csv", type=Path, default=HERE / "draws-decision.csv")
    ap.add_argument("--decision", type=Path, default=HERE / "decision.json")
    ap.add_argument("--out", type=Path, default=None, help="default: beside this script")
    a = ap.parse_args(argv)
    build(a.draws_csv, a.decision, a.out or HERE)


if __name__ == "__main__":
    main()
