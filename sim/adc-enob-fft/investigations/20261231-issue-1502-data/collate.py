#!/usr/bin/env python3
"""Collate the issue #1502 matrix: codes, FFT figures, factor effects.

Usage: collate.py --repo ROOT --restored DIR --runs RUNS --out results.json

RUNS holds `<unit-id>/stdout.bin` directories (the deck-list outputs of
build_decks.py), at any depth. --restored is a restore of the December
manifest. A later pass of a unit id (e.g. a rerun) replaces a failed one.
"""
import argparse, hashlib, json, re, sys
from pathlib import Path

p = argparse.ArgumentParser()
for a in ("repo", "restored", "runs", "out"):
    p.add_argument("--" + a, required=True, type=Path)
args = p.parse_args()
sys.path.insert(0, str(args.repo / "sim/adc-enob-fft/testbench"))
from analyze_fft import analyze, extract_codes  # noqa: E402

CORNERS = ("tt_125c_3.63v", "ff_125c_2.97v", "ff_125c_3.63v", "ss_125c_2.97v")
ANALOG = tuple(f"d{i:03d}" for i in range(0, 64, 8)) + ("vrefhi", "vreflo")
HIST = {
    "october": args.repo / "sim/adc-enob-fft/corners/20261007-072721-800bf53",
    "december": args.restored / "sim/adc-enob-fft/corners/20261231-173416-a70a81e",
}


def read(path):
    text = path.read_text(errors="replace")
    codes = extract_codes(text, 64)
    analog = {}
    for name in ANALOG:
        m = re.search(rf"(?m)^\s*{name}\s*=\s*([-+0-9.eE]+)", text)
        analog[name] = float(m.group(1))
    compat = re.search(r"Note: (?:No c|C)ompatibility mode[^\n]*", text)
    return codes, analog, compat.group(0) if compat else None


def figures(codes):
    r = analyze(codes, 31, sigma_extra_lsb=0.0488)
    return {"enob_composed_bits": r["enob_composed_bits"], "sfdr_db": r["sfdr_db"]}


def against(codes, analog, ref):
    rc, ra, _ = ref
    return {
        "codes_differing": sum(a != b for a, b in zip(codes, rc)),
        "max_abs_delta_analog": max(abs(analog[k] - ra[k]) for k in ANALOG),
    }


hist = {era: {c: read(d / f"{c}.log") for c in CORNERS} for era, d in HIST.items()}
units = {}
for out in sorted(args.runs.rglob("stdout.bin")):
    uid = out.parent.name
    deck, pdk, mode, proc, vtag = uid.split("-")
    corner = f"{proc}_125c_{vtag.replace('p', '.')}v"
    try:
        codes, analog, compat = read(out)
    except (ValueError, AttributeError):
        continue  # killed unit: no capture
    cap = max(codes), min(codes)
    units[uid] = {
        "deck": deck, "pdk": pdk, "mode": mode, "corner": corner,
        "stdout_sha256": hashlib.sha256(out.read_bytes()).hexdigest(),
        "compat_line": compat, "codes": codes,
        "capture_witness": {"code_max": cap[0], "code_min": cap[1],
                            "vref_droop_mv": (analog["vrefhi"] - analog["vreflo"]) * 1e3,
                            "pass": cap[0] >= 900 and cap[1] <= 124},
        **figures(codes),
        **{f"vs_{era}": against(codes, analog, hist[era][corner]) for era in hist},
    }

baseline = {}
for era, d in HIST.items():
    for log in sorted(d.glob("*.log")):
        baseline.setdefault(log.stem, {})[era] = figures(extract_codes(log.read_text(), 64))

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

assert len(units) == 32, sorted(units)

# Execution provenance from the klt deck-list reports; a rerun replaces a kill.
for path in sorted(args.runs.glob("*.report.json")):
    rep = json.loads(path.read_text())
    env = rep["environment"]
    for r in rep["units"]:
        if r["status"] != "pass":
            continue
        units[r["id"]]["run"] = {
            "job_id": env["remote"]["job_id"],
            "engine_version": r["engine_version"],
            "ngspice_binary_sha256": env["engine_build"]["binary_sha256"],
            "deck_sha256": r["deck_sha256"],
            "input_sha256": r["input_sha256"],
            "include_sha256": r["include_sha256"],
        }
assert all("run" in u for u in units.values())
args.out.write_text(json.dumps(
    {"baseline": baseline, "units": units, "effects": effects}, indent=1) + "\n")

for uid, x in units.items():
    print(f"{uid:36s} {x['enob_composed_bits']:.3f} {x['sfdr_db']:.2f} "
          f"oct={x['vs_october']['codes_differing']:2d}/{x['vs_october']['max_abs_delta_analog']:.3g} "
          f"dec={x['vs_december']['codes_differing']:2d}/{x['vs_december']['max_abs_delta_analog']:.3g} "
          f"wit={x['capture_witness']['pass']} {x['compat_line']}")
for k, v in effects.items():
    print(k, {m: {a: round(b, 3) for a, b in r.items()} for m, r in v.items()})
