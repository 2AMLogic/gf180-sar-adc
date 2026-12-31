#!/usr/bin/env python3
"""Collate the issue #1502 matrix: codes, FFT figures, factor effects.

Usage: collate.py --repo ROOT --restored DIR --runs RUNS --out results.json

RUNS holds the deck-list outputs of build_decks.py in either layout:

  fresh   `<name>.report.json` beside `<name>/.../<unit-id>/stdout.bin`
  stored  `reports/<name>.report.json` and `logs/<unit-id>.log` (the
          investigation directory of a restored issue #1502 manifest)

A unit is read only from the attempt its report marks `pass`, so a killed
attempt's partial stdout is never paired with another attempt's job.
--restored is a restore of the December manifest.
"""
import argparse, hashlib, json, re, sys
from pathlib import Path

SIM = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(SIM), str(SIM / "adc-enob-fft/testbench")]
from analyze_fft import analyze, extract_codes  # noqa: E402
from harness.report import _spread_pct  # noqa: E402

# Every PVT point both historical records hold.
BASELINE_CORNERS = tuple(f"{p}_125c_{v}v" for p in ("tt", "ss", "ff")
                         for v in ("2.97", "3.30", "3.63"))
CORNERS = ("tt_125c_3.63v", "ff_125c_2.97v", "ff_125c_3.63v", "ss_125c_2.97v")
ANALOG = tuple(f"d{i:03d}" for i in range(0, 64, 8)) + ("vrefhi", "vreflo")


def measure(text, name):
    m = re.search(rf"(?m)^\s*{name}\s*=\s*([-+0-9.eE]+)", text)
    if m is None:
        raise ValueError(f"no `{name}` measure in capture")
    return float(m.group(1))


def read(path):
    """Codes, analog points, full-window witnesses and compat line of a capture."""
    text = path.read_text(errors="replace")
    codes = extract_codes(text, 64)
    analog = {name: measure(text, name) for name in ANALOG}
    window = {"code_max": measure(text, "cmax"), "code_min": measure(text, "cmin"),
              "vref_droop_mv": (analog["vrefhi"] - analog["vreflo"]) * 1e3}
    compat = re.search(r"Note: (?:No c|C)ompatibility mode[^\n]*", text)
    return codes, analog, window, compat.group(0) if compat else None


def out_of_bounds(window, checks):
    """Names of the witnesses outside their tb.json min/max limits."""
    return [name for name, value in window.items()
            if not checks[name].get("min", value) <= value <= checks[name].get("max", value)]


def apply_witnesses(units, checks):
    """Set each unit's verdict: its own bounds and its group's process spread.

    The spread floor is evaluated inside one fixed deck/PDK/mode, over the
    slices that hold supply fixed and vary process; the weakest slice counts.
    """
    floor = checks["vref_droop_mv"]["min_spread_pct_by_axis"]["process"]
    groups = {}
    for x in units.values():
        key = x["deck"], x["pdk"], x["mode"]
        supply = x["corner"].rsplit("_", 1)[1]
        groups.setdefault(key, {}).setdefault(supply, []).append(x)
    for slices in groups.values():
        spreads = [_spread_pct([x["capture_witness"]["vref_droop_mv"] for x in cell])
                   for cell in slices.values()]
        spread = min((s for s in spreads if s is not None), default=None)
        for x in (x for cell in slices.values() for x in cell):
            w = x["capture_witness"]
            failed = out_of_bounds({k: w[k] for k in
                                    ("code_max", "code_min", "vref_droop_mv")}, checks)
            if spread is None or spread < floor:
                failed.append("vref_droop_mv process spread")
            w.update(process_spread_pct=spread, failed=failed, **{"pass": not failed})


def passing_attempts(runs):
    """{unit id: (stdout path, provenance)} taken from each passing report row."""
    stored = (runs / "reports").is_dir()
    found = {}
    for path in sorted((runs / "reports" if stored else runs).glob("*.report.json")):
        rep = json.loads(path.read_text())
        env = rep["environment"]
        for r in rep["units"]:
            if r["status"] != "pass":
                continue
            uid = r["id"]
            if uid in found:
                raise ValueError(f"{uid}: more than one passing attempt")
            if stored:
                outs = [runs / "logs" / f"{uid}.log"]
            else:
                outdir = runs / path.name.removesuffix(".report.json")
                outs = [o for o in outdir.rglob("stdout.bin") if o.parent.name == uid]
            if len(outs) != 1 or not outs[0].is_file():
                raise ValueError(f"{uid}: no unique stdout for the attempt in {path.name}")
            found[uid] = outs[0], {
                "job_id": env["remote"]["job_id"],
                "engine_version": r["engine_version"],
                "ngspice_binary_sha256": env["engine_build"]["binary_sha256"],
                "deck_sha256": r["deck_sha256"],
                "input_sha256": r["input_sha256"],
                "include_sha256": r["include_sha256"],
            }
    return found


def baseline_logs(hist_dirs):
    """{era: {corner: log path}}; every era must hold all of BASELINE_CORNERS."""
    logs = {era: {c: d / f"{c}.log" for c in BASELINE_CORNERS}
            for era, d in hist_dirs.items()}
    missing = [str(p) for by_corner in logs.values()
               for p in by_corner.values() if not p.is_file()]
    if missing:
        raise ValueError("missing baseline logs: " + ", ".join(missing))
    return logs


def figures(codes):
    r = analyze(codes, 31, sigma_extra_lsb=0.0488)
    return {"enob_composed_bits": r["enob_composed_bits"], "sfdr_db": r["sfdr_db"]}


def against(codes, analog, ref):
    rc, ra = ref[:2]
    return {
        "codes_differing": sum(a != b for a, b in zip(codes, rc)),
        "max_abs_delta_analog": max(abs(analog[k] - ra[k]) for k in ANALOG),
    }


def main(argv=None):
    p = argparse.ArgumentParser()
    for a in ("repo", "restored", "runs", "out"):
        p.add_argument("--" + a, required=True, type=Path)
    args = p.parse_args(argv)
    checks = json.loads(
        (args.repo / "sim/adc-enob-fft/testbench/tb.json").read_text())["checks"]

    logs = baseline_logs({
        "october": args.repo / "sim/adc-enob-fft/corners/20261007-072721-800bf53",
        "december": args.restored / "sim/adc-enob-fft/corners/20261231-173416-a70a81e",
    })
    hist = {era: {c: read(logs[era][c]) for c in CORNERS} for era in logs}
    baseline = {c: {era: figures(extract_codes(logs[era][c].read_text(), 64))
                    for era in logs} for c in BASELINE_CORNERS}

    units = {}
    for uid, (out, run) in sorted(passing_attempts(args.runs).items()):
        deck, pdk, mode, proc, vtag = uid.split("-")
        corner = f"{proc}_125c_{vtag.replace('p', '.')}v"
        codes, analog, window, compat = read(out)
        units[uid] = {
            "deck": deck, "pdk": pdk, "mode": mode, "corner": corner,
            "stdout_sha256": hashlib.sha256(out.read_bytes()).hexdigest(),
            "compat_line": compat, "codes": codes, "capture_witness": window,
            **figures(codes),
            **{f"vs_{era}": against(codes, analog, hist[era][corner]) for era in hist},
            "run": run,
        }
    if len(units) != 32:
        sys.exit(f"expected 32 passing units, got {len(units)}: {sorted(units)}")
    apply_witnesses(units, checks)
    invalid = {u: x["capture_witness"]["failed"] for u, x in units.items()
               if not x["capture_witness"]["pass"]}
    if invalid:
        sys.exit(f"invalid captures, nothing written: {invalid}")

    effects = {}
    for corner in CORNERS:
        for mode in ("hsa", "nocompat"):
            def u(deck, pdk):
                proc, _, v = corner.split("_")
                return units[f"{deck}-{pdk}-{mode}-{proc}-{v[:-1].replace('.', 'p')}"]
            cell = {(d, k): u(d, k) for d in ("deckold", "decknew") for k in ("pdkold", "pdknew")}
            row = {}
            for m in ("enob_composed_bits", "sfdr_db"):
                oo, on = cell["deckold", "pdkold"][m], cell["deckold", "pdknew"][m]
                no, nn = cell["decknew", "pdkold"][m], cell["decknew", "pdknew"][m]
                row[m] = {"pdk_at_old_deck": on - oo, "pdk_at_new_deck": nn - no,
                          "deck_at_old_pdk": no - oo, "deck_at_new_pdk": nn - on,
                          "interaction": (nn - no) - (on - oo)}
            effects[f"{corner}/{mode}"] = row

    args.out.write_text(json.dumps(
        {"baseline": baseline, "units": units, "effects": effects}, indent=1) + "\n")

    for uid, x in units.items():
        print(f"{uid:36s} {x['enob_composed_bits']:.3f} {x['sfdr_db']:.2f} "
              f"oct={x['vs_october']['codes_differing']:2d}/{x['vs_october']['max_abs_delta_analog']:.3g} "
              f"dec={x['vs_december']['codes_differing']:2d}/{x['vs_december']['max_abs_delta_analog']:.3g} "
              f"wit={x['capture_witness']['pass']} {x['compat_line']}")
    for k, v in effects.items():
        print(k, {m: {a: round(b, 3) for a, b in r.items()} for m, r in v.items()})


if __name__ == "__main__":
    main()
