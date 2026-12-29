#!/usr/bin/env python3
"""Reduce the #655 ADC_BLOCK offset campaign: grade the 45 screening screens, fix the one
decision size, then grade the decision samples under DR-0038 (option 1).

Implements sim/adc-offset-mc/README.md 6.3-6.6 with the statistics of testbench/sample_size.py.
Standard library only; no ngspice, klt or network. Nothing here invents a number: every input is a
committed `klt sim` report and every output is re-derivable from it.

    analyze_campaign.py screen  --reports-dir DIR [--null REPORT.json] --out screen.json
    analyze_campaign.py decide  --screen screen.json --reports-dir DIR [--rerun-dir DIR]
                                 --out decision.json [--draws-csv draws.csv]

`screen` reads the 45 per-corner screening reports (one `request_screen_<point>` member each),
ranks the corners by the screening estimate of `3 * sigma_U / B` in each corner's own LSB units
(6.3; B = 2 LSB at the screening reference V_REF = V_DD), reports the largest unrounded ratio
`r_max` and fixes the ONE decision size N (6.5: 150 through 0.80, otherwise 490) and the decision
run order (6.3: highest-ranked corner first, then the largest `|mean| + 3 s` in LSB if different,
then the remaining corners in descending spread order).

`decide` reads the 45 per-corner decision reports collected with that N at the decision-run
reference of 6.3, applies the 6.6 data-quality rules (identical-seed rerun of a failed draw,
censoring, failure rate), the 6.6 normality gate (Anderson-Darling at 5 %, skewness and excess
kurtosis within two standard errors of a normal of that N, with the 99.5th-percentile ratio
reported beside them) and grades the one-sided 95 % upper bound `3 * sigma_U` about the mean in
the corner's own LSB. The block verdict is DR-0038's: a valid bound above 2 LSB fails the block;
a pass needs a valid bound at or below 2 LSB at all 45 corners; anything else is inconclusive
with the unresolved corners listed. Raw `|offset|` yield (Claim B) is NOT graded here -- the
per-draw table `--draws-csv` feeds `yield-evidence/build_yield_evidence.py` for that.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import json
import math
import re
import statistics
import sys
from pathlib import Path
from statistics import NormalDist

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyze_pilot as A  # noqa: E402
import gen_pilot as G  # noqa: E402
import record_writer as W  # noqa: E402
import sample_size as S  # noqa: E402

TB_DIR = Path(__file__).resolve().parent
ALPHA = 0.05                 # one-sided 95 % upper bound on sigma; two-sided 95 % bands on skew / kurtosis
AD_CRITICAL = 0.787          # Anderson-Darling A2* at 5 %, both parameters estimated (Stephens)
BOUND_LSB = 2.0              # DR-0006 / DR-0038: 3 sigma about the mean <= 2 LSB
N_SMALL, N_LARGE = 150, 490  # README 6.5
R_MAX_SMALL = 0.80           # r_max <= 0.80 -> N_SMALL, otherwise N_LARGE
MIN_USABLE_FRACTION = 1.0    # a usable screen returned every requested draw valid (6.3: complete the rest)
POINT_RE = re.compile(r"(request_(?:screen|decision)_)?([a-z]{2})_v(\d\.\d\d)_t([mp])(\d+)")


def parse_point(path_or_name: str) -> tuple[str, float, int] | None:
    m = POINT_RE.search(str(path_or_name))
    if not m:
        return None
    return m.group(2), float(m.group(3)), int(m.group(5)) * (1 if m.group(4) == "p" else -1)


def lsb_mv(vref: float) -> float:
    """LSB = V_REF / 1024 (DR-0006) in mV at the reference the sample was taken with."""
    return vref / 1024 * 1e3


def vref_of(c: dict, default: float) -> float:
    sv = c.get("supply_v")
    if isinstance(sv, dict) and sv.get("Vref") is not None:
        v = sv["Vref"]
        return float(v[0] if isinstance(v, list) else v)
    return default


# ---- per-corner population ----------------------------------------------------
def corner_population(report: dict, point: tuple[str, float, int]) -> dict:
    """One PVT point's draws reduced to the quantities 6.1-6.6 name. Failed and censored draws are
    counted and listed, never dropped. `vos_v` (the ascending threshold) is the offset."""
    proc, vdd, temp = point
    corners = report.get("corners", [])
    samples = [A.sample_from_corner(c, vdd) for c in corners]
    vrefs = {vref_of(c, vdd) for c in corners}
    if len(vrefs) != 1:
        raise ValueError(f"{proc}/{vdd}/{temp}: corners carry more than one V_REF: {sorted(vrefs)}")
    vref = vrefs.pop()
    n_req = (report.get("environment", {}).get("monte_carlo") or {}).get("n") or len(samples)
    valid = sorted((s for s in samples if s["vos_v"] is not None), key=lambda s: s["sample_index"])
    failed = [s for s in samples if s["vos_v"] is None]
    vals = [s["vos_v"] for s in valid]
    st = A.stats(vals)
    seeds = [s["seed"] for s in samples]
    hyst = [s["hysteresis_v"] for s in valid if "hysteresis_v" in s]
    flagged = [s["sample_index"] for s in valid if s.get("hysteresis_flag")]
    distinct = len({round(v, 9) for v in vals})
    return {
        "point": {"process": proc, "vdd_v": vdd, "temperature_c": temp, "name": G.point_name(proc, vdd, temp)},
        "path_failure": (f"all {len(vals)} valid draws read the identical value {vals[0] * 1e3:.3f} mV: a failure of "
                         "the path (seed not applied / mismatch inactive), not a tight distribution")
        if len(vals) >= 2 and distinct == 1 else None,
        "vref_v": vref,
        "lsb_mv": lsb_mv(vref),
        "n_requested": n_req, "n_returned": len(samples), "n_valid": len(valid), "n_failed": len(failed),
        "n_missing": max(n_req - len(samples), 0),
        "failure_rate": (len(failed) + max(n_req - len(samples), 0)) / n_req if n_req else None,
        "seeds_distinct": len(set(seeds)) == len(seeds) and None not in seeds,
        "stats": st,
        "lag1_autocorrelation": W.lag1_autocorrelation(vals),
        "lag1_band": 2 / math.sqrt(len(vals)) if vals else None,
        "hysteresis": {"n": len(hyst), "mean_mv": statistics.fmean(hyst) * 1e3 if hyst else None,
                       "max_abs_mv": max(map(abs, hyst)) * 1e3 if hyst else None,
                       "draws_exceeding_one_step": flagged} if hyst else None,
        "failed": [{"sample_index": s["sample_index"], "seed": s["seed"], "mismatch_seed": s["mismatch_seed"],
                    "reason": s["failure"],
                    "censored_side": (("high" if s["bits"][0] == "1" else "low") if s["failure"] and s["failure"].startswith("censored") and s.get("bits") else None)}
                   for s in failed],
        "draws": [{"sample_index": s["sample_index"], "seed": s["seed"], "mismatch_seed": s["mismatch_seed"],
                   "vos_mv": None if s["vos_v"] is None else s["vos_v"] * 1e3,
                   "vos_down_mv": None if s.get("vos_down_v") is None else s["vos_down_v"] * 1e3,
                   "hysteresis_mv": s["hysteresis_v"] * 1e3 if "hysteresis_v" in s else None,
                   "status": s["klt_status"], "failure": s["failure"]} for s in sorted(samples, key=lambda s: s["sample_index"])],
        "report_status": report.get("status"),
        "corner_grid": [[c.get("process"), json.dumps(c.get("supply_v"), sort_keys=True), c.get("temperature_c")] for c in corners[:1]],
    }


def provenance(report: dict, path: Path) -> dict:
    """The record writer's provenance block (netlist closure, model deck, toolchain, backend, job, runner)
    for one report, with the report's own path and sha256. A request submitted as shards (the fleet runs
    `--max-units-per-job`, see README 6.7 item 3) reports `environment.remote` as a `fleet[]` array with a
    `job_ids` roll-up instead of one `job_id`; every shard's job id, runner compatibility and instance are
    kept, and the compatibility is the worst shard's."""
    prov = W.population_provenance(report, Path(path))
    remote = report.get("environment", {}).get("remote") or {}
    fleet = remote.get("fleet") or []
    if fleet:
        live = [f for f in fleet if f]
        prov["job_id"] = None
        prov["job_ids"] = list(remote.get("job_ids") or [f.get("job_id") for f in live])
        prov["runner_compatibility"] = "mismatch" if any(
            (f.get("runner_compatibility") == "mismatch") or (remote.get("runner_compatibility") == "mismatch") for f in live
        ) else (remote.get("runner_compatibility") or "match")
        prov["runner_klt_version"] = ", ".join(sorted({str(f.get("runner_klt_version")) for f in live})) or None
        prov["elapsed_seconds"] = sum(f.get("elapsed_seconds") or 0 for f in live)
        prov["fleet"] = [{k: f.get(k) for k in ("job_id", "instance_type", "state", "exit_code", "elapsed_seconds",
                                               "runner_compatibility", "runner_klt_version")} for f in live]
        prov["runner_request_features"] = remote.get("runner_request_features")
    else:
        prov["job_ids"] = [prov.get("job_id")] if prov.get("job_id") else []
    return prov


# ---- screening stage (6.3 ranking, 6.5 size) -------------------------------------
def screen_estimate(pop: dict) -> dict:
    """The screening estimate of the Claim A bound, in mV and in the corner's own LSB."""
    n, s = pop["stats"].get("n_valid", 0), pop["stats"].get("sd_mv", 0.0)
    if n < 2:
        return {"sigma_u_factor": None, "sigma_u_mv": None, "bound_mv": None, "bound_lsb": None, "ratio": None,
                "limit_mv": BOUND_LSB * pop["lsb_mv"]}
    f = S.sigma_upper_factor(n, ALPHA)
    su = s * f
    bound = 3 * su
    return {"sigma_u_factor": f, "sigma_u_mv": su, "bound_mv": bound, "bound_lsb": bound / pop["lsb_mv"],
            "ratio": bound / (BOUND_LSB * pop["lsb_mv"]), "limit_mv": BOUND_LSB * pop["lsb_mv"],
            "mean_plus_3s_lsb": (abs(pop["stats"]["mean_mv"]) + 3 * s) / pop["lsb_mv"]}


def usable_screen(pop: dict) -> str | None:
    """None when the screen is usable for ranking; otherwise why it is not (6.3: complete it)."""
    if pop["report_status"] not in ("pass", "ok"):
        return f"klt report status {pop['report_status']}"
    if pop["n_missing"]:
        return f"{pop['n_missing']} requested draw(s) not returned"
    if pop["n_failed"]:
        return f"{pop['n_failed']} failed draw(s)"
    if not pop["seeds_distinct"]:
        return "per-sample seeds not distinct"
    if pop["stats"].get("n_valid", 0) < 2 or pop["stats"].get("distinct_values", 0) < 2:
        return "all valid draws identical (path failure, not a tight distribution)"
    return None


def choose_n(r_max: float) -> dict:
    """README 6.5 Claim A decision size from the largest unrounded screening ratio."""
    if r_max <= R_MAX_SMALL:
        return {"n": N_SMALL, "rule": f"r_max {r_max:.6f} <= {R_MAX_SMALL:.2f}: N = {N_SMALL} (95 % assurance row with a floor of 150 for the normality test)"}
    return {"n": N_LARGE, "rule": f"r_max {r_max:.6f} > {R_MAX_SMALL:.2f}: N = {N_LARGE} (the largest size in the table; at a TRUE ratio above 0.90 this cap gives less than 95 % assurance)"}


def decision_order(corners: list[dict]) -> list[str]:
    """README 6.3: highest screening ratio first, then the largest |mean| + 3 s in LSB if different,
    then the remaining corners in descending spread order."""
    by_ratio = sorted(corners, key=lambda c: -(c["estimate"]["ratio"] or -1.0))
    order = [by_ratio[0]["point"]["name"]]
    by_mean = max(corners, key=lambda c: c["estimate"]["mean_plus_3s_lsb"])
    if by_mean["point"]["name"] != order[0]:
        order.append(by_mean["point"]["name"])
    order += [c["point"]["name"] for c in by_ratio[1:] if c["point"]["name"] not in order]
    return order


def grade_screening(pops: list[dict]) -> dict:
    usable = [p for p in pops if usable_screen(p) is None]
    for p in pops:
        p["estimate"] = screen_estimate(p)
        p["unusable_reason"] = usable_screen(p)
    ranked = sorted(usable, key=lambda c: -(c["estimate"]["ratio"]))
    r_max = ranked[0]["estimate"]["ratio"] if ranked else None
    out = {
        "stage": "screening",
        "n_corners": len(pops), "n_usable": len(usable),
        "unusable": {p["point"]["name"]: p["unusable_reason"] for p in pops if p["unusable_reason"]},
        "r_max": r_max, "r_max_corner": ranked[0]["point"]["name"] if ranked else None,
        "decision_n": choose_n(r_max)["n"] if r_max is not None else None,
        "decision_rule": choose_n(r_max)["rule"] if r_max is not None else "no usable screen: nothing to size",
        "decision_order": decision_order(usable) if usable else [],
        "ranked": [c["point"]["name"] for c in ranked],
    }
    out["all_usable"] = len(usable) == len(pops) == 45
    return out


# ---- decision stage (6.6 checks, DR-0038 grading) ---------------------------------
def anderson_darling(xs: list[float]) -> dict | None:
    """A2 with both parameters estimated and Stephens' finite-n adjustment A2* against the 5 % critical
    value; None when degenerate. This is the §6.6 step as written and is always reported at 5 % (the
    only tabulated level). On this estimator's bin midpoints it rejects a NORMAL population outright
    (DR-0051: a ten-atom discrete distribution is not a continuous normal), so the verdict follows `mode`."""
    n = len(xs)
    if n < 2:
        return None
    m, s = statistics.fmean(xs), statistics.stdev(xs)
    if s <= 1e-12 * max(abs(m), 1e-300):
        return None
    phi = NormalDist().cdf
    z = sorted((x - m) / s for x in xs)
    a2 = -n - sum((2 * i - 1) * (math.log(phi(zi)) + math.log1p(-phi(z[n - i]))) for i, zi in enumerate(z, 1)) / n
    a2s = a2 * (1 + 0.75 / n + 2.25 / n ** 2)
    return {"a2": a2, "a2_star": a2s, "critical": AD_CRITICAL, "significance": ALPHA, "consistent": a2s <= AD_CRITICAL}


def grouped_chi2(xs: list[float], step: float = G.STEP_V * 1e3, min_expected: float = 5.0, alpha: float = ALPHA) -> dict | None:
    """Grouped-data goodness-of-fit on the estimator's own bins (DR-0051, proposed): observed counts per
    `step` against a normal with the midpoint mean and the Sheppard-corrected sd, tail bins pooled until
    every expected count is >= `min_expected`, df = pooled bins - 1 - 2. Deterministic; ~5 % on a
    quantised normal, which the midpoint Anderson-Darling is not."""
    n = len(xs)
    if n < 3:
        return None
    m = statistics.fmean(xs)
    var = statistics.variance(xs) - step ** 2 / 12
    if var <= 0:
        return None
    sd = math.sqrt(var)
    counts = Counter(round(x, 9) for x in xs)
    lo = min(counts) - step / 2
    k = int(round((max(counts) + step / 2 - lo) / step))
    obs = [counts.get(round(lo + step * (j + 0.5), 9), 0) for j in range(k)]
    phi = NormalDist().cdf
    exp = [n * (phi((lo + step * (j + 1) - m) / sd) - phi((lo + step * j - m) / sd)) for j in range(k)]
    kept_o, kept_e, o, e = [], [], 0.0, 0.0
    for ob, ex in zip(obs, exp):
        o += ob
        e += ex
        if e >= min_expected:
            kept_o.append(o)
            kept_e.append(e)
            o = e = 0.0
    if e > 0:
        if not kept_o:
            return None
        kept_o[-1] += o
        kept_e[-1] += e
    df = len(kept_o) - 1 - 2
    if df < 1:
        return None
    chi2 = sum((a - b) ** 2 / b for a, b in zip(kept_o, kept_e))
    crit = S.chi2_ppf(1 - alpha, df)
    return {"chi2": chi2, "df": df, "critical": crit, "significance": alpha, "consistent": chi2 <= crit,
            "p_value": 1 - S.chi2_cdf(chi2, df), "pooled_bins": len(kept_o), "mean_mv": m, "sd_sheppard_mv": sd,
            "min_expected": min_expected}


def normality_gate(xs: list[float], mode: str = "protocol", alpha: float = ALPHA) -> dict:
    """README 6.6: a normality check at 5 %, plus skewness and excess kurtosis within two standard errors
    of a normal of that N, with the ratio of the empirical 99.5th percentile of |x - mean| to 3 s reported
    beside them (a normal's is 2.807 / 3 = 0.936; at N = 150 it cannot gate anything -- a normal sample's
    largest |z| exceeds 3 with probability 33 % -- so it informs, it does not decide).

    The 5 % check is computed both ways on every sample and both are reported. `mode` picks which one
    the verdict follows: "protocol" is §6.6 as written (Anderson-Darling on the bin midpoints, which
    rejects a quantised normal outright, DR-0051); "grouped" is the grouped chi-square on the
    estimator's bins (DR-0051, proposed). The default is the protocol as written, so nothing is graded
    on an unratified test. Fewer than 4 draws read `insufficient_samples`: the excess-kurtosis term
    divides by (n - 3)."""
    n = len(xs)
    if n < 4:
        return {"n": n, "verdict": "insufficient_samples", "mode": mode, "reason": "fewer than 4 valid draws"}
    m, s = statistics.fmean(xs), statistics.stdev(xs)
    if s <= 0:
        return {"n": n, "verdict": "degenerate", "mode": mode, "reason": "zero spread: path failure, not a tight distribution"}
    z = [(x - m) / s for x in xs]
    skew = sum(zi ** 3 for zi in z) * n / ((n - 1) * (n - 2))
    kurt = n * (n + 1) / ((n - 1) * (n - 2) * (n - 3)) * sum(zi ** 4 for zi in z) - 3 * (n - 1) ** 2 / ((n - 2) * (n - 3))
    se_skew, se_kurt = math.sqrt(6 / n), math.sqrt(24 / n)
    z_band = NormalDist().inv_cdf(1 - alpha / 2)        # two-sided at `alpha`; 1.96 at 5 % (the "2 SE" of 6.6)
    band_skew, band_kurt = z_band * se_skew, z_band * se_kurt
    p_skew, p_kurt = 2 * (1 - NormalDist().cdf(abs(skew) / se_skew)), 2 * (1 - NormalDist().cdf(abs(kurt) / se_kurt))
    abs_dev = sorted(abs(x - m) for x in xs)
    p995 = abs_dev[max(math.ceil(0.995 * n) - 1, 0)] / (3 * s)
    ad, gc = anderson_darling(xs), grouped_chi2(xs, alpha=alpha)
    checks = {
        "anderson_darling": ad,
        "grouped_chi2": gc,
        "skewness": {"value": skew, "band": band_skew, "z_band": z_band, "within": abs(skew) <= band_skew, "p_value": p_skew},
        "excess_kurtosis": {"value": kurt, "band": band_kurt, "z_band": z_band, "within": abs(kurt) <= band_kurt, "p_value": p_kurt},
        "p99_5_abs_dev_over_3s": {"value": p995, "normal_reference": 2.807 / 3},
    }
    shape = "anderson_darling" if mode == "protocol" else "grouped_chi2"
    others_ok = checks["skewness"]["within"] and checks["excess_kurtosis"]["within"]
    by_mode = {"protocol": bool(ad and ad["consistent"] and others_ok),
               "grouped": bool(gc and gc["consistent"] and others_ok)}
    if checks[shape] is None:
        return {"n": n, "verdict": "insufficient_samples", "mode": mode, "checks": checks, "verdict_by_mode": by_mode,
                "reason": f"{shape} undefined on this sample (too few populated bins)"}
    return {"n": n, "verdict": "consistent" if by_mode[mode] else "rejected", "mode": mode, "alpha": alpha, "checks": checks,
            "verdict_by_mode": by_mode,
            "failed_checks": [k for k in (shape, "skewness", "excess_kurtosis")
                              if not (checks[k]["consistent"] if k == shape else checks[k]["within"])]}


def apply_rerun(pop: dict, rerun_report: dict | None) -> dict:
    """README 6.6: a failed draw is rerun once with the identical seed. A rerun that reads a valid threshold
    was a transient infrastructure failure and its value is used; one that fails again is a deterministic
    circuit failure -- excluded from the sigma estimate, reported with its seed, an exceedance for Claim B.
    Either outcome keeps the rerun's `rerun_identity`, including a `provisional` mark."""
    out = json.loads(json.dumps(pop))
    out["rerun"] = {"applied": rerun_report is not None, "transient": [], "deterministic": []}
    if not pop["failed"]:
        return out
    by_seed = {}
    identity = {}   # merge_rerun.py: the single-unit request's own labels, kept beside the original's
    if rerun_report is not None:
        identity = {c["monte_carlo"]["seed"]: c["rerun_identity"] for c in rerun_report.get("corners", []) if "rerun_identity" in c}
        for c in rerun_report.get("corners", []):
            s = A.sample_from_corner(c, pop["point"]["vdd_v"])
            by_seed[s["seed"]] = s
    for f in pop["failed"]:
        r = by_seed.get(f["seed"])
        tied = {"rerun_identity": identity[f["seed"]]} if f["seed"] in identity else {}
        if r is not None and r["seed"] == f["seed"] and r["mismatch_seed"] == f["mismatch_seed"] and r["vos_v"] is not None:
            out["rerun"]["transient"].append({"sample_index": f["sample_index"], "seed": f["seed"], "first_failure": f["reason"],
                                              "vos_mv": r["vos_v"] * 1e3} | tied)
            out["draws"][f["sample_index"]].update(vos_mv=r["vos_v"] * 1e3, status=r["klt_status"],
                                                   failure=None, vos_down_mv=r["vos_down_v"] * 1e3, hysteresis_mv=r["hysteresis_v"] * 1e3)
        else:
            out["rerun"]["deterministic"].append(f | {"rerun_failure": r["failure"] if r is not None else "not in the rerun report"} | tied)
    det = {d["seed"] for d in out["rerun"]["deterministic"]}
    out["failed"] = [f for f in out["failed"] if f["seed"] in det]
    out["n_failed"] = len(out["failed"])
    out["n_valid"] = out["n_returned"] - out["n_failed"]
    out["failure_rate"] = (out["n_failed"] + out["n_missing"]) / out["n_requested"] if out["n_requested"] else None
    vals_mv = [d["vos_mv"] for d in out["draws"] if d["failure"] is None]
    out["stats"] = A.stats([v * 1e-3 for v in vals_mv])
    out["lag1_autocorrelation"] = W.lag1_autocorrelation(vals_mv)
    return out


def provisional_draws(pop: dict) -> list[int]:
    """Sample indices whose 6.6 rerun, passed or failed, is marked `provisional`."""
    rerun = pop.get("rerun", {})
    return sorted(t["sample_index"] for t in rerun.get("transient", []) + rerun.get("deterministic", [])
                  if t.get("rerun_identity", {}).get("provisional"))


def grade_decision(pop: dict, expected_n: int | None, runner_ok: bool, mode: str = "protocol", alpha: float = ALPHA) -> dict:
    """DR-0038 option 1 on one corner's decision sample: `3 * sigma_U` about the mean in the corner's own
    LSB, gated by 6.6 normality, censoring and failure rate."""
    xs = [d["vos_mv"] for d in pop["draws"] if d["failure"] is None]
    n = len(xs)
    gate = normality_gate(xs, mode, alpha)
    problems = []
    if pop["n_missing"]:
        problems.append(f"{pop['n_missing']} requested draw(s) not returned")
    if expected_n is not None and pop["n_requested"] != expected_n:
        problems.append(f"n_requested {pop['n_requested']} != the fixed decision size {expected_n}")
    if not pop["seeds_distinct"]:
        problems.append("per-sample seeds not distinct (a duplicated draw is not an independent sample)")
    if not runner_ok:
        problems.append("fleet runner/client klt mismatch (README 6.7 item 2)")
    provisional = provisional_draws(pop)
    if provisional:
        problems.append(f"{len(provisional)} 6.6 rerun result(s) provisional, executed models unverified: draws {provisional}")
    if pop["failure_rate"] is not None and pop["failure_rate"] > W.FAILURE_RATE_LIMIT:
        problems.append(f"failure rate {pop['failure_rate']:.2%} exceeds {W.FAILURE_RATE_LIMIT:.0%} (6.6: no verdict)")
    if n >= 2 and pop["stats"].get("distinct_values", 0) == 1:
        problems.append("all valid draws identical (path failure)")
    out = {
        "point": pop["point"], "vref_v": pop["vref_v"], "lsb_mv": pop["lsb_mv"], "n_valid": n,
        "n_failed": pop["n_failed"], "n_censored": sum(1 for f in pop["failed"] if f.get("censored_side")),
        "failure_rate": pop["failure_rate"],
        "mean_mv": pop["stats"].get("mean_mv"), "mean_lsb": pop["stats"].get("mean_mv", float("nan")) / pop["lsb_mv"] if n else None,
        "sd_mv": pop["stats"].get("sd_mv"), "sd_lsb": pop["stats"].get("sd_mv", float("nan")) / pop["lsb_mv"] if n else None,
        "sd_sheppard_mv": pop["stats"].get("sd_quantisation_corrected_mv"),
        "lag1_autocorrelation": pop["lag1_autocorrelation"], "lag1_within_band": (
            abs(pop["lag1_autocorrelation"]) <= pop["lag1_band"] if pop["lag1_autocorrelation"] is not None else None),
        "hysteresis": pop["hysteresis"],
        "normality": gate,
        "normality_verdict_by_mode": gate.get("verdict_by_mode"),
        "abs_offset_max_mv": max(map(abs, xs)) if xs else None,
        "abs_offset_exceedances": sum(1 for x in xs if abs(x) + G.STEP_V * 1e3 / 2 > BOUND_LSB * pop["lsb_mv"]),
    }
    if n >= 2:
        f = S.sigma_upper_factor(n, ALPHA)
        out.update(sigma_u_factor=f, sigma_u_mv=f * out["sd_mv"], bound_mv=3 * f * out["sd_mv"],
                   bound_lsb=3 * f * out["sd_mv"] / pop["lsb_mv"])
        imp = [d["vos_mv"] for d in pop["draws"] if d["failure"] is None] + [
            (G.screen_up()[-1] if f_["censored_side"] == "high" else G.screen_up()[0]) * 1e3
            for f_ in pop["failed"] if f_.get("censored_side")]
        if len(imp) > n:
            si = statistics.stdev(imp)
            out["censored_imputation"] = {"n_censored": len(imp) - n, "imputed_sd_mv": si, "imputed_bound_lsb": 3 * f * si / pop["lsb_mv"],
                                          "rule": "each censored draw placed at the range edge it disappeared beyond (6.6 worst case)"}
        out["point_bound_lsb"] = 3 * out["sd_mv"] / pop["lsb_mv"]
    if problems or n < 2:
        out["verdict"], out["reason"] = "ungraded", "; ".join(problems) or "fewer than 2 valid draws"
    elif gate["verdict"] != "consistent":
        why = ", ".join(gate.get("failed_checks") or [gate.get("reason", gate["verdict"])])
        out["verdict"], out["reason"] = "inconclusive", (
            f"normality gate rejected ({why}): the option 1 spread verdict is "
            "inconclusive until a record specifies a justified confidence bound on the same spread (6.1)")
    else:
        out["verdict"] = "fail" if out["bound_lsb"] > BOUND_LSB else "pass"
        out["reason"] = f"3*sigma_U {out['bound_lsb']:.4f} LSB {'>' if out['verdict'] == 'fail' else '<='} {BOUND_LSB:g} LSB"
    return out


def block_verdict(graded: list[dict]) -> dict:
    """README 6.3 / DR-0038: a valid bound above 2 LSB fails the block; a pass needs all 45 valid bounds at
    or below 2 LSB; otherwise inconclusive with the unresolved corners named."""
    valid = [g for g in graded if g["verdict"] in ("pass", "fail")]
    fails = [g["point"]["name"] for g in graded if g["verdict"] == "fail"]
    unresolved = {g["point"]["name"]: f"{g['verdict']}: {g['reason']}" for g in graded if g["verdict"] not in ("pass", "fail")}
    worst = max(valid, key=lambda g: g["bound_lsb"]) if valid else None
    campaign_failure_rate = (sum(g["n_failed"] for g in graded) / sum(g["n_valid"] + g["n_failed"] for g in graded)) if graded else None
    if fails:
        verdict = "fail"
    elif len(graded) == 45 and not unresolved:
        verdict = "pass"
    else:
        verdict = "inconclusive"
    return {"verdict": verdict, "failing_corners": fails, "unresolved": unresolved,
            "largest_valid_bound_lsb": worst["bound_lsb"] if worst else None,
            "largest_valid_bound_corner": worst["point"]["name"] if worst else None,
            "largest_valid_bound_mv": worst["bound_mv"] if worst else None,
            "n_graded": len(graded), "n_valid": len(valid),
            "campaign_failure_rate": campaign_failure_rate,
            "rule": ("a valid corner bound above 2 LSB fails the block; a pass requires all 45 valid bounds at or "
                     "below 2 LSB; otherwise inconclusive, unresolved corners listed (README 6.3, DR-0038)")}


# ---- I/O ---------------------------------------------------------------------------
def find_reports(directory: Path, stage: str) -> dict[str, tuple[Path, dict]]:
    """Every `request_<stage>_<point>/report.json` under `directory` (a --batch-set -o parent), keyed by point."""
    out = {}
    for p in sorted(Path(directory).glob(f"request_{stage}_*/report.json")):
        pt = parse_point(p.parent.name)
        if pt is None:
            continue
        out[G.point_name(*pt)] = (p, json.loads(p.read_text()))
    return out


def run_screen(args) -> int:
    reps = find_reports(args.reports_dir, "screen")
    pops = []
    for name, (path, rep) in reps.items():
        pop = corner_population(rep, parse_point(name))
        pop["provenance"] = provenance(rep, path)
        pops.append(pop)
    res = grade_screening(pops)
    res["corners"] = pops
    if args.null:
        null = json.loads(Path(args.null).read_text())
        np = corner_population(null, parse_point("tt_v3.30_tp27"))
        # the mismatch-off control is EXPECTED to read one identical value on every draw (no spread with
        # mismatch off): that is the negative control passing, not a path failure of a mismatch-on population
        np["path_failure"] = None
        np["mismatch_on"] = False
        np["provenance"] = provenance(null, args.null)
        res["null_control"] = np
    text = json.dumps(res, indent=2, default=str) + "\n"
    if args.out:
        args.out.write_text(text)
    r_max = f"{res['r_max']:.6f}" if res['r_max'] is not None else "n/a"
    print(f"usable screens {res['n_usable']}/{res['n_corners']}; r_max {r_max} at {res['r_max_corner']}; N = {res['decision_n']}")
    for name, why in res["unusable"].items():
        print(f"  UNUSABLE {name}: {why}")
    return 0 if res["all_usable"] else 1


def run_decide(args) -> int:
    screen = json.loads(args.screen.read_text())
    mode = getattr(args, "normality", "protocol")
    alpha = getattr(args, "normality_alpha", ALPHA)
    expected_n = screen.get("decision_n")
    reps = find_reports(args.reports_dir, "decision")
    reruns = find_reports(args.rerun_dir, "decision") if args.rerun_dir else {}
    graded, pops = [], []
    for name in screen["decision_order"]:
        if name not in reps:
            continue
        path, rep = reps[name]
        pop = corner_population(rep, parse_point(name))
        pop = apply_rerun(pop, reruns[name][1] if name in reruns else None)
        pop["provenance"] = provenance(rep, path)
        pop["decision_supplies_ok"] = (pop["vref_v"] == G.decision_supplies(pop["point"]["vdd_v"])["Vref"][0])
        pops.append(pop)
        g = grade_decision(pop, expected_n, bool(pop["provenance"].get("runner_compatibility", "match") == "match"), mode, alpha)
        if not pop["decision_supplies_ok"]:
            g["verdict"], g["reason"] = "ungraded", f"V_REF {pop['vref_v']} is not the 6.3 decision reference"
        graded.append(g)
    res = {"stage": "decision", "decision_n": expected_n, "decision_rule": screen["decision_rule"], "normality_mode": mode, "normality_alpha": alpha,
           "decision_order": screen["decision_order"], "corners": graded, "block": block_verdict(graded), "populations": pops}
    text = json.dumps(res, indent=2, default=str) + "\n"
    if args.out:
        args.out.write_text(text)
    if args.draws_csv:
        with open(args.draws_csv, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["point", "process", "vdd_v", "vref_v", "temperature_c", "sample_index", "seed", "mismatch_seed",
                        "vos_mv", "vos_down_mv", "hysteresis_mv", "klt_status", "failure", "censored_side", "rerun", "provisional"])
            for p in pops:
                transient = {d["sample_index"] for d in p["rerun"]["transient"]}
                provisional = set(provisional_draws(p))
                for d in p["draws"]:
                    side = next((x["censored_side"] for x in p["failed"] if x["seed"] == d["seed"]), None)
                    w.writerow([p["point"]["name"], p["point"]["process"], p["point"]["vdd_v"], p["vref_v"], p["point"]["temperature_c"],
                                d["sample_index"], d["seed"], d["mismatch_seed"], d["vos_mv"], d["vos_down_mv"], d["hysteresis_mv"],
                                d["status"], d["failure"], side, d["sample_index"] in transient,
                                d["sample_index"] in provisional])
    b = res["block"]
    print(f"graded {b['n_graded']}/45 corners; block verdict: {b['verdict'].upper()}; largest valid bound "
          f"{b['largest_valid_bound_lsb'] if b['largest_valid_bound_lsb'] is None else round(b['largest_valid_bound_lsb'], 4)} LSB at {b['largest_valid_bound_corner']}")
    for n_, why in b["unresolved"].items():
        print(f"  UNRESOLVED {n_}: {why}")
    return 0 if b["verdict"] == "pass" else 1


def record_populations(screen: dict) -> list[dict]:
    """The record writer's population shape for every screening corner plus the mismatch-off gate, so
    `record_writer.build_record` enforces the same rules as every other record: duplicate draw seeds
    across ALL populations are rejected, an all-identical mismatch-on population is a path failure,
    failed draws are counted, a runner mismatch and a failure rate above 1 % are flagged."""
    pops = [{"label": f"screen_{p['point']['name']}", "mismatch_on": True, "provenance": p["provenance"], "summary": p}
            for p in screen["corners"]]
    if screen.get("null_control"):
        n = screen["null_control"]
        pops.append({"label": "null_gate", "mismatch_on": False, "provenance": n["provenance"], "summary": n})
    return pops


def _toolchain_lines(pops: list[dict]) -> list[str]:
    def vals(key, sub=None):
        out = set()
        for p in pops:
            v = p["provenance"].get(key)
            if sub and isinstance(v, dict):
                v = v.get(sub)
            out.add(str(v))
        return ", ".join(sorted(out))
    return [
        f"- Client klt `{vals('klt_version')}`, KLayout `{vals('klayout_version')}`, {vals('engine')} `{vals('engine_version')}`",
        f"- Fleet runner klt `{vals('runner_klt_version')}` (compatibility `{vals('runner_compatibility')}`), backend `{vals('backend')}`",
        f"- PDK `{vals('pdk', 'name')}` ({vals('pdk', 'version')}); model deck sha256 `{vals('models_lib_sha256')}`",
        "- Netlist closure: " + "; ".join(f"`{c['path']}` `{c['sha256'][:12]}`" for c in pops[0]["provenance"]["netlist_closure"] or []),
        f"- Screening deck sha256 `{vals('netlist_sha256')}`",
    ]


def render_campaign_markdown(rec: dict, screen: dict, meta: dict) -> str:
    """The compact, human record of the screening stage; every draw is in the stored `.json`."""
    pops = rec["populations"]
    by_name = {p["label"][len("screen_"):]: p["summary"] for p in pops if p["label"].startswith("screen_")}
    ranked = screen["ranked"]
    L = [f"# Record {rec['record_id']}", "",
         f"- **Record ID**: {rec['record_id']}",
         f"- **Kind**: `{rec['kind']}` (screening stage of #655); **status**: `{rec['status']}`",
         f"- **Claim**: {rec['claim']}",
         f"- **Claim note**: {rec['claim_note']}",
         "- **Offset row touched**: no (`spec/` row, README spec row and `sim/characterization-summary.md` unchanged)",
         f"- **Supersedes**: {rec['supersedes'] or 'none'}",
         f"- **Timestamp / author**: {rec['timestamp']} / agent (loom builder)",
         f"- **Protocol**: `sim/adc-offset-mc/README.md` §§6.3–6.6 under DR-0038 option 1; normality gate for the decision stage: DR-0051 (`{meta['dr_0051_status']}`)",
         "", "## Toolchain and provenance", ""] + _toolchain_lines([p for p in pops if p["mismatch_on"]]) + [
        f"- Estimator: step {rec['estimator']['step_mv']:.2f} mV, LSB_se {rec['estimator']['lsb_se_mv']:.4f} mV, screening range "
        f"{rec['estimator']['screening_range_mv'][0]:.1f} .. {rec['estimator']['screening_range_mv'][1]:.1f} mV, ascending + descending staircase",
        "", "## Flags", ""] + ([f"- {f}" for f in rec["flags"]] or ["- none"]) + [
        "", "## Batch-compatibility gate (ran first, mismatch-off)", ""]
    gate = screen.get("null_control")
    if gate:
        gp = gate["provenance"]
        L += [f"- Job `{W.job_label(gp)}`, runner klt `{gp['runner_klt_version']}` vs client `{gp['klt_version']}`: "
              f"`runner_compatibility: {gp['runner_compatibility']}`",
              f"- {gate['n_valid']}/{gate['n_requested']} draws valid, all at {gate['stats']['mean_mv']:.2f} mV "
              f"(spread {gate['stats']['spread_mv']:.3f} mV), hysteresis max {gate['hysteresis']['max_abs_mv']:.3f} mV: "
              "no offset spread with mismatch off (negative control)"]
    L += ["", "## Screening result (README 6.3, 6.5)", "",
          f"- Usable screens: {screen['n_usable']}/{screen['n_corners']}" + (
              "; unusable: " + ", ".join(f"{k} ({v})" for k, v in screen["unusable"].items()) if screen["unusable"] else ""),
          f"- Largest screening ratio `r_max = {screen['r_max']:.6f}` at `{screen['r_max_corner']}`",
          f"- Decision size fixed from it, before any decision draw: **N = {screen['decision_n']}** ({screen['decision_rule']})",
          f"- Decision run order (6.3): {', '.join(screen['decision_order'][:6])}, ... (all 45 in the stored `.json`)",
          "", r"| rank | corner | V_REF (V) | valid/req | mean (mV) | sd (mV) | 3σ_U (mV) | 3σ_U (LSB) | ratio | \|mean\|+3s (LSB) | hyst max (mV) | lag-1 r1 | job |",
          "|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
    for i, name in enumerate(ranked, 1):
        p, e = by_name[name], by_name[name]["estimate"]
        h = p["hysteresis"]["max_abs_mv"] if p["hysteresis"] else float("nan")
        r1 = p["lag1_autocorrelation"]
        L.append(f"| {i} | `{name}` | {p['vref_v']:.2f} | {p['n_valid']}/{p['n_requested']} | {p['stats']['mean_mv']:.3f} | "
                 f"{p['stats']['sd_mv']:.3f} | {e['bound_mv']:.3f} | {e['bound_lsb']:.4f} | {e['ratio']:.4f} | "
                 f"{e['mean_plus_3s_lsb']:.3f} | {h:.3f} | {'n/a' if r1 is None else format(r1, '.3f')} | `{W.job_label(p['provenance'])}` |")
    L += ["", "Each corner's limit B is 2 LSB at its screening reference V_REF = V_DD (5.801 / 6.445 / 7.090 mV); the decision "
          "runs use the 6.3 reference (3.30 V at V_DD = 3.63 V), so the 3.63 V screening ratios are screening-only.", "",
          "## Decision stage, fixed before any draw (README 6.4, 6.5, 6.7 item 7)", "",
          f"- N = {screen['decision_n']} per corner, {45 * screen['decision_n']} draws; base seed {G.DEC_BASE_SEED} (request seeds "
          f"`sha256('{G.DEC_BASE_SEED}:<point>')`), per-draw `timeout_s` {G.SCREEN_TIMEOUT_S} s, deck `{G.SCREEN_NETLIST}`",
          f"- 45 requests `testbench/{G.DECISION_PREFIX}<point>.json`, combined sha256 `{meta['decision_requests_sha256']}`; "
          f"cross-stage draw-seed schedule problems: {len(G.check_campaign_seed_schedule())}",
          "- Grading: `analyze_campaign.py decide --normality ... --normality-alpha ...` after the DR-0051 ruling; both gates "
          "and every check's p-value are reported for every corner either way.",
          "", "## Failed / censored draws (reported, never dropped)", ""]
    bad = [(p["label"], p["summary"]["failed"]) for p in pops if p["summary"]["failed"]]
    L += [f"- {lbl}: " + "; ".join(f"[{f['sample_index']}] seed {f['seed']}: {f['reason']}" for f in fl) for lbl, fl in bad] or ["- none"]
    return "\n".join(L) + "\n"


def run_record(args) -> int:
    import hashlib
    screen = json.loads(args.screen.read_text())
    if not screen.get("all_usable"):
        print(f"REFUSED: {len(screen['unusable'])} unusable screen(s); complete them before recording a size", file=sys.stderr)
        return 2
    if not G.DEC_N:
        print("REFUSED: set gen_pilot.DEC_N to the screening decision size and generate the requests first", file=sys.stderr)
        return 2
    if G.DEC_N != screen["decision_n"]:
        print(f"REFUSED: gen_pilot.DEC_N {G.DEC_N} != screening decision size {screen['decision_n']}", file=sys.stderr)
        return 2
    probs = G.check_campaign_seed_schedule()
    if probs:
        print("REFUSED: " + "; ".join(probs[:3]), file=sys.stderr)
        return 2
    pops = record_populations(screen)
    try:
        rec = W.build_record(pops, args.record_id, "campaign", args.note, None, args.timestamp)
    except W.RecordError as e:
        print(f"REJECTED: {e}", file=sys.stderr)
        return 2
    bad = W.validate_record(rec)
    if bad:
        print("REJECTED: " + "; ".join(bad), file=sys.stderr)
        return 2
    rec["claim"] = ("Screening stage of the #655 campaign: the 45-corner screening estimates, the ONE decision size N and the "
                    "decision run order, fixed before any decision draw was collected. No spec verdict is given here.")
    rec["claim_note"] = ("Statistics and the fixed decision size only; the Offset row stays Unmeasured until the decision "
                         "samples are graded under DR-0038 option 1 (and DR-0051 for the normality gate).")
    rec["screening"] = {k: screen[k] for k in ("n_usable", "n_corners", "unusable", "r_max", "r_max_corner", "decision_n",
                                               "decision_rule", "decision_order", "ranked")}
    reqs = sorted(Path(args.requests_dir).glob(f"{G.DECISION_PREFIX}*.json"))
    if len(reqs) != 45:
        print(f"REFUSED: {len(reqs)} decision requests under {args.requests_dir}, expected 45", file=sys.stderr)
        return 2
    h = hashlib.sha256()
    for q in reqs:
        h.update(q.name.encode() + q.read_bytes())
    meta = {"decision_requests_sha256": h.hexdigest(), "dr_0051_status": args.dr_0051_status}
    rec["decision_stage"] = {"n": G.DEC_N, "base_seed": G.DEC_BASE_SEED, "requests_sha256": h.hexdigest(),
                             "per_draw_timeout_s": G.SCREEN_TIMEOUT_S, "seed_schedule_problems": 0}
    args.out_dir.mkdir(parents=True, exist_ok=True)
    jp, mp = args.out_dir / f"{args.record_id}.json", args.out_dir / f"{args.record_id}.md"
    with open(jp, "x") as f:
        f.write(json.dumps(rec, indent=2, sort_keys=True, default=str) + "\n")
    with open(mp, "x") as f:
        f.write(render_campaign_markdown(rec, screen, meta))
    for f_ in rec["flags"]:
        print("FLAG", f_)
    print(f"wrote {jp}\nwrote {mp}")
    return 0 if rec["status"] == "recorded" else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("screen", help="grade the 45 screening screens: r_max, decision N, run order")
    s.add_argument("--reports-dir", type=Path, required=True)
    s.add_argument("--null", type=Path, help="the mismatch-off gate report (negative control)")
    s.add_argument("--out", type=Path)
    d = sub.add_parser("decide", help="grade the 45 decision samples under DR-0038")
    d.add_argument("--screen", type=Path, required=True)
    d.add_argument("--reports-dir", type=Path, required=True)
    d.add_argument("--rerun-dir", type=Path, help="identical-seed rerun reports (6.6)")
    d.add_argument("--out", type=Path)
    d.add_argument("--draws-csv", type=Path)
    d.add_argument("--normality", choices=("protocol", "grouped"), default="protocol",
                   help="which 5%% shape check the verdict follows: the README 6.6 text as written (default), or the "
                        "grouped chi-square on the estimator's bins (DR-0051, proposed). Both are always reported.")
    d.add_argument("--normality-alpha", type=float, default=ALPHA,
                   help="significance level of every gate check (default 0.05, the README 6.6 text). With 45 corners gated "
                        "separately, a normal design clears all 45 about 90 %% of the time at one 5 %% check per corner and "
                        "about 1 %% with three (DR-0051); 0.05/45 is the Bonferroni level for a 5 %% block-level gate.")
    r = sub.add_parser("record", help="append-only record of the screening stage (full .json + compact .md into a staging dir)")
    r.add_argument("--screen", type=Path, required=True)
    r.add_argument("--requests-dir", type=Path, default=TB_DIR, help="where the 45 decision requests live")
    r.add_argument("--record-id", required=True)
    r.add_argument("--out-dir", type=Path, required=True, help="staging directory outside the tracked tree")
    r.add_argument("--note", default="")
    r.add_argument("--timestamp", default="")
    r.add_argument("--dr-0051-status", default="proposed")
    a = ap.parse_args(argv)
    return {"screen": run_screen, "decide": run_decide, "record": run_record}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
