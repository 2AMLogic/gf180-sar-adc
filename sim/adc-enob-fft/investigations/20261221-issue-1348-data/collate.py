#!/usr/bin/env python3
"""Issue #1348: collate the 27-corner two-tone 1x extracted baseline (N = 256,
bins 125 and 115) from the 46 new fleet captures and the 8 #943 reused ones.

Inputs
  sim/.work/issue-1348/out/<name>/            the klt --attach tree of a new
                                              capture (report.json + the
                                              corner's ngspice.log)
  sim/.work/issue-1348/store935/...           the four bin-125 governing logs
                                              restored from the artifact store
                                              (#935's manifest; byte-identical
                                              to #943's c1 leg) -- optional
  20261123-issue-943-data/points.json         the eight reused captures
  20261105-issue-430-27pt-temperature-coverage-result.md
                                              the #430 N = 64 per-corner table

Each new corner's ngspice.log is copied to logs/<leg>/<corner-id>.log
(git-ignored; stored with `klt artifact put`, see --store) and read with
sim/adc-enob-fft/testbench/analyze_fft.py's analyze() at the leg's bin.
Composed ENOB uses the same noise terms compose_enob_by_corner.py uses
(same-corner comparator noise record + same-temperature kT/C at C_side 8.827 pF).

Outputs (this directory)
  points.json   one row per capture, 54 when the grid is complete
  points.md     the same as a table
  baseline.md   the 27-corner table: per-tone SFDR / composed ENOB, the
                per-corner min over the tone set and the tone spread, each
                ratified row's verdict per tone and under the #943 resolution
                rule, and the grid summary

A capture that has not been collected is reported missing and the table says
so; nothing is interpolated, and the script never fills a cell from another
corner or another tone.
"""
import argparse
import hashlib
import json
import math
import pathlib
import re
import shutil
import subprocess
import sys

DATA = pathlib.Path(__file__).resolve().parent
SIM = DATA.parents[2]
WORK = SIM / ".work" / "issue-1348"
OUT = WORK / "out"
STORE935 = WORK / "store935"
REF943 = DATA.parent / "20261123-issue-943-data"
REF430 = DATA.parent / "20261105-issue-430-27pt-temperature-coverage-result.md"
sys.path.insert(0, str(SIM / "adc-enob-fft" / "testbench"))
import analyze_fft as af  # noqa: E402
import compose_enob_by_corner as ce  # noqa: E402

N = 256
LEG_BIN = {"t125": 125, "t115": 115}
LEG_DIR = {"t125": "c1", "t115": "t115"}
C_SIDE_PF = 8.827
LSB_UV = 3.3 / 1024 * 1e6
SFDR_ROW_DB = 62.0     # README: SFDR @ Nyquist >= 62 dB
ENOB_ROW_BITS = 9.0    # README: ENOB @ Nyquist > 9.0
CAPS = json.loads((DATA / "captures.json").read_text())
GRID = CAPS["grid"]
CAPTURES = CAPS["captures"]


def sha256_file(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def composed(codes, bin_: int, temp: int, uv: float) -> float:
    """Composed ENOB with the same-corner comparator noise and the corner's
    own kT/C at C_side -- the composition compose_enob_by_corner.py does."""
    ktc = math.sqrt(2 * ce.K_B * (temp + 273.15) / (C_SIDE_PF * 1e-12)) * 1e6
    sig = math.hypot(uv, ktc) / LSB_UV
    return af.analyze(codes, bin_, sigma_extra_lsb=sig)["enob_composed_bits"]


def corner_temp(cid: str) -> int:
    return int(re.match(r"^[a-z]+_(-?\d+)c_", cid).group(1))


def sort_key(cid: str):
    m = re.match(r"^([a-z]+)_(-?\d+)c_([\d.]+)v$", cid)
    return (("tt", "ss", "ff").index(m.group(1)), int(m.group(2)), float(m.group(3)))


def new_rows() -> list[dict]:
    noise = ce.read_noise_rows(ce.DEFAULT_NOISE)
    rows, missing = [], []
    for c in CAPTURES:
        if c["governing"]:
            continue
        name, leg, bin_ = c["name"], c["leg"], c["bin"]
        rep_path = OUT / name / "report.json"
        if not rep_path.exists():
            missing.append(name)
            continue
        rep = json.loads(rep_path.read_text())
        env, rem = rep["environment"], rep["environment"]["remote"]
        env_sub = json.loads((DATA / "jobs" / f"{name}.submit.json").read_text())
        for cor in rep["corners"]:
            proc, _, tdir = cor["corner_id"].split("/")
            temp = int(tdir.replace("C", ""))
            cid = f"{proc}_{temp}c_{c['supply_v']:.2f}v"
            src = next(OUT.joinpath(name).glob(
                f"{proc}_novdd_{'n' if temp < 0 else ''}{abs(temp)}C/ngspice.log"))
            dst = DATA / "logs" / leg / f"{cid}.log"
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
            text = dst.read_text()
            codes = af.extract_codes(text, N)
            r = af.analyze(codes, bin_)
            enob_c = composed(codes, bin_, temp, noise[cid]) if cid in noise else None
            h_end = next((m["value"] for m in cor.get("measurements", [])
                          if m.get("name") == "h_end_1"), None)
            rows.append({
                "source": "new",
                "leg": leg, "corner_id": cid, "n": N, "bin": bin_,
                "sfdr_db": r["sfdr_db"], "thd_db": r["thd_db"], "sndr_db": r["sndr_db"],
                "enob_distortion_only": r["enob_bits"], "enob_composed": enob_c,
                "gmin_stepping_failed": "gmin stepping failed" in text.lower(),
                "klt_status": cor["status"], "runtime_s": cor.get("runtime_s"),
                "peak_rss_bytes": cor.get("peak_rss_bytes"),
                "transient_end_s": h_end,
                "job_id": rem["job_id"],
                "request_sha256": env_sub.get("request_sha256") or rem.get("request_sha256"),
                "body_sha256": c["body_sha256"], "body_sha256_nopdk": c["body_sha256_nopdk"],
                "log_sha256": sha256_file(dst),
                "netlist_identity": env.get("netlist_identity"),
                "netlist_sha256_runner": (rem.get("runner_netlist_closure") or [{}])[0].get("sha256"),
                "models_lib_sha256": env.get("models_lib_sha256"),
                "ngspice": env.get("engine_version"),
                "runner_klt": rem.get("runner_klt_version"),
                "client_klt": rem.get("client_klt_version"),
                "instance_type": rem.get("instance_type"),
                "launched_at": env_sub.get("launched_at"),
            })
    return rows, missing


def reused_rows() -> list[dict]:
    noise = ce.read_noise_rows(ce.DEFAULT_NOISE)
    rows = []
    for r in json.loads((REF943 / "points.json").read_text()):
        leg = {"c1": "t125", "t115": "t115"}[r["leg"]]
        cid = r["corner_id"]
        row = {
            "source": "reused:issue-943",
            "leg": leg, "corner_id": cid, "n": r["n"], "bin": r["bin"],
            "sfdr_db": r["sfdr_db"], "thd_db": r["thd_db"], "sndr_db": r["sndr_db"],
            "enob_distortion_only": r["enob_distortion_only"],
            "enob_composed": r["enob_composed"],
            "gmin_stepping_failed": r["gmin_stepping_failed"],
            "klt_status": r["klt_status"], "runtime_s": r["runtime_s"],
            "job_id": r["job_id"], "request_sha256": r["request_sha256"],
            "body_sha256": r["body_sha256"], "log_sha256": r["log_sha256"],
            "netlist_identity": r.get("netlist_identity"),
            "models_lib_sha256": r.get("models_lib_sha256"),
            "ngspice": r.get("ngspice"), "runner_klt": r.get("runner_klt"),
            "client_klt": r.get("client_klt"), "instance_type": r.get("instance_type"),
        }
        # The four bin-125 logs are in the artifact store under #935's manifest,
        # byte-identical to #943's c1 leg: re-analyse the raw bytes and confirm.
        restored = (STORE935 / "sim" / "adc-enob-fft" / "investigations"
                    / "20261121-issue-935-data" / "logs" / "c1" / f"{cid}.log")
        if r["leg"] == "c1" and restored.exists():
            got = sha256_file(restored)
            if got != r["log_sha256"]:
                raise SystemExit(f"{cid}: restored #935 log sha256 {got} != #943's {r['log_sha256']}")
            codes = af.extract_codes(restored.read_text(), N)
            rr = af.analyze(codes, 125)
            ec = composed(codes, 125, corner_temp(cid), noise[cid])
            if abs(rr["sfdr_db"] - r["sfdr_db"]) > 5e-3 or abs(ec - r["enob_composed"]) > 5e-4:
                raise SystemExit(f"{cid}: re-analysed #935 log disagrees with #943's recorded figure")
            row["reanalysis_sfdr_db"] = rr["sfdr_db"]
            row["reanalysis_enob_composed"] = ec
            row["raw_log"] = "artifact store, manifest adc-enob-fft-20261121-issue-935"
        else:
            row["raw_log"] = "not stored (unstaged on the #943 host; #974 owns it)"
        rows.append(row)
    return rows


def rows_430() -> dict[str, dict]:
    """corner-id -> {sfdr_db, enob_composed} from the #430 27-point table."""
    out = {}
    for line in REF430.read_text().splitlines():
        m = re.match(r"^\s*\|\s*`([a-z]+_-?\d+c_[\d.]+v)`\s*\|\s*([\d.]+)\s*\|", line)
        if m:
            cells = [x.strip() for x in line.strip().strip("|").split("|")]
            out[m.group(1)] = {"sfdr_db": float(cells[1]), "enob_composed": float(cells[8])}
    return out


def verdict(lo: float, hi: float, row: float, above: bool) -> str:
    """Both tones on one side -> that verdict; the row between them ->
    'unresolved by capture' (the #943 resolution rule)."""
    if above:
        a, b = lo > row, hi > row
    else:
        a, b = lo >= row, hi >= row
    if a and b:
        return "pass"
    if not a and not b:
        return "fail"
    return "unresolved by capture"


def per_tone(v125: float | None, v115: float | None, row: float, above: bool) -> tuple[str, str]:
    def one(v):
        if v is None:
            return "missing"
        return "pass" if (v > row if above else v >= row) else "fail"
    return one(v125), one(v115)


def verdict(lo: float, hi: float, row: float, above: bool) -> str:
    """Both tones on one side -> that verdict; the row between them ->
    'unresolved by capture' (the #943 resolution rule)."""
    if above:
        a, b = lo > row, hi > row
    else:
        a, b = lo >= row, hi >= row
    if a and b:
        return "pass"
    if not a and not b:
        return "fail"
    return "unresolved by capture"


def per_tone(v125: float | None, v115: float | None, row: float, above: bool) -> tuple[str, str]:
    def one(v):
        if v is None:
            return "missing"
        return "pass" if (v > row if above else v >= row) else "fail"
    return one(v125), one(v115)


def f2(v):
    return "—" if v is None else f"{v:.2f}"


def f3(v):
    return "—" if v is None else f"{v:.3f}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--store", action="store_true",
                    help="after collating, store logs/<leg>/*.log with `klt artifact put` "
                         "into manifests/artifacts/adc-enob-fft-20261221-issue-1348.manifest.json")
    args = ap.parse_args()
    new, missing = new_rows()
    reused = reused_rows()
    rows = new + reused
    rows.sort(key=lambda r: (*sort_key(r["corner_id"]), r["bin"]))
    (DATA / "points.json").write_text(json.dumps(rows, indent=1) + "\n")

    with open(DATA / "points.md", "w") as f:
        f.write("| source | leg | corner-id | N/bin | SFDR dB | THD dB | dist-only ENOB | composed ENOB | gmin failed | klt | runtime s | transient end | job id | log sha256 |\n")
        f.write("|---|---|---|---:|---:|---:|---:|---:|---|---|---:|---:|---|---|\n")
        for x in rows:
            ec = "n/a" if x["enob_composed"] is None else f"{x['enob_composed']:.3f}"
            te = "n/a" if x.get("transient_end_s") is None else f"{x['transient_end_s'] * 1e6:.1f} us"
            f.write(f"| {x['source']} | {x['leg']} | `{x['corner_id']}` | {x['n']}/{x['bin']} | {x['sfdr_db']:.2f} | {x['thd_db']:.2f} | "
                    f"{x['enob_distortion_only']:.3f} | {ec} | {'yes' if x['gmin_stepping_failed'] else 'no'} | {x['klt_status']} | "
                    f"{x['runtime_s'] or 0:.0f} | {te} | `{x['job_id']}` | `{x['log_sha256'][:12]}` |\n")

    # ---- the 27-corner baseline table -----------------------------------
    by = {}
    for r in rows:
        by.setdefault(r["corner_id"], {})[r["leg"]] = r
    ref430 = rows_430()
    corners = sorted({c["corner_id"] for c in CAPTURES}, key=sort_key)
    lines = []
    lines.append("| corner-id | SFDR bin 125 | SFDR bin 115 | SFDR spread | **SFDR min** | ENOB bin 125 | ENOB bin 115 | ENOB spread | **ENOB min** | 62 dB @125 | 62 dB @115 | **62 dB resolved** | 9.0 @125 | 9.0 @115 | **9.0 resolved** | #430 N=64 SFDR / ENOB | captures (125 / 115) |\n")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---|---|---|---|---:|---|\n")
    summary = {"sfdr": {125: [], 115: []}, "enob": {125: [], 115: []}, "sfdr_min": [], "enob_min": []}
    spreads_sfdr, spreads_enob = [], []
    for cid in corners:
        a, b = by.get(cid, {}).get("t125"), by.get(cid, {}).get("t115")
        s125 = a["sfdr_db"] if a else None
        s115 = b["sfdr_db"] if b else None
        e125 = a["enob_composed"] if a else None
        e115 = b["enob_composed"] if b else None
        if a:
            summary["sfdr"][125].append((s125, cid)); summary["enob"][125].append((e125, cid))
        if b:
            summary["sfdr"][115].append((s115, cid)); summary["enob"][115].append((e115, cid))
        if a and b:
            smin, emin = min(s125, s115), min(e125, e115)
            summary["sfdr_min"].append((smin, cid)); summary["enob_min"].append((emin, cid))
            spreads_sfdr.append((s115 - s125, cid)); spreads_enob.append((e115 - e125, cid))
        else:
            smin = emin = None
        v125s, v115s = per_tone(s125, s115, SFDR_ROW_DB, above=False)
        v125e, v115e = per_tone(e125, e115, ENOB_ROW_BITS, above=True)
        rs = verdict(s125, s115, SFDR_ROW_DB, above=False) if (a and b) else "incomplete"
        re_ = verdict(e125, e115, ENOB_ROW_BITS, above=True) if (a and b) else "incomplete"
        src = f"{'new' if a and a['source'] == 'new' else ('reused' if a else 'missing')} / {'new' if b and b['source'] == 'new' else ('reused' if b else 'missing')}"
        r430 = ref430.get(cid, {})
        c430 = (f"{r430['sfdr_db']:.2f} / {r430['enob_composed']:.3f}" if r430 else "—")
        lines.append(f"| `{cid}` | {f2(s125)} | {f2(s115)} | {f2(s115 - s125) if (a and b) else '—'} | **{f2(smin)}** | "
                     f"{f3(e125)} | {f3(e115)} | {f3(e115 - e125) if (a and b) else '—'} | **{f3(emin)}** | "
                     f"{v125s} | {v115s} | **{rs}** | {v125e} | {v115e} | **{re_}** | {c430} | {src} |\n")
    complete = sum(1 for cid in corners if by.get(cid, {}).get("t125") and by.get(cid, {}).get("t115"))
    (DATA / "baseline.md").write_text("".join(lines))

    # ---- summary ---------------------------------------------------------
    def worst(lst):
        return min(lst) if lst else (None, None)
    s125w, s115w = worst(summary["sfdr"][125]), worst(summary["sfdr"][115])
    e125w, e115w = worst(summary["enob"][125]), worst(summary["enob"][115])
    sminw, eminw = worst(summary["sfdr_min"]), worst(summary["enob_min"])
    out = []
    out.append(f"captures: {len(new)} new + {len(reused)} reused = {len(rows)} of 54; "
               f"corners with both tones: {complete}/27; missing new captures: {len(missing)}")
    out.append(f"SFDR worst per tone: bin 125 {s125w[0] and f'{s125w[0]:.2f}'} dB `{s125w[1]}`; "
               f"bin 115 {s115w[0] and f'{s115w[0]:.2f}'} dB `{s115w[1]}`; "
               f"min over tone set {sminw[0] and f'{sminw[0]:.2f}'} dB `{sminw[1]}`")
    out.append(f"composed ENOB worst per tone: bin 125 {e125w[0] and f'{e125w[0]:.3f}'} `{e125w[1]}`; "
               f"bin 115 {e115w[0] and f'{e115w[0]:.3f}'} `{e115w[1]}`; "
               f"min over tone set {eminw[0] and f'{eminw[0]:.3f}'} `{eminw[1]}`")
    if spreads_sfdr:
        vals = [v for v, _ in spreads_sfdr]
        out.append(f"SFDR tone spread (115 - 125): min {min(vals):+.2f} (`{min(spreads_sfdr)[1]}`), "
                   f"max {max(vals):+.2f} (`{max(spreads_sfdr)[1]}`), mean {sum(vals) / len(vals):+.2f} dB over {len(vals)} corners")
        vals = [v for v, _ in spreads_enob]
        out.append(f"composed-ENOB tone spread (115 - 125): min {min(vals):+.3f}, max {max(vals):+.3f}, "
                   f"mean {sum(vals) / len(vals):+.3f} bits over {len(vals)} corners")
    for bin_ in (125, 115):
        ns = sum(1 for v, _ in summary["sfdr"][bin_] if v < SFDR_ROW_DB)
        ne = sum(1 for v, _ in summary["enob"][bin_] if v <= ENOB_ROW_BITS)
        out.append(f"row failures at bin {bin_}: SFDR < 62 dB at {ns}/{len(summary['sfdr'][bin_])}; "
                   f"composed ENOB <= 9.0 at {ne}/{len(summary['enob'][bin_])}")
    ns = sum(1 for v, _ in summary["sfdr_min"] if v < SFDR_ROW_DB)
    ne = sum(1 for v, _ in summary["enob_min"] if v <= ENOB_ROW_BITS)
    out.append(f"row failures on the min over the tone set: SFDR < 62 dB at {ns}/{len(summary['sfdr_min'])}; "
               f"composed ENOB <= 9.0 at {ne}/{len(summary['enob_min'])}")
    un_s = sum(1 for cid in corners if by.get(cid, {}).get("t125") and by.get(cid, {}).get("t115")
               and verdict(by[cid]["t125"]["sfdr_db"], by[cid]["t115"]["sfdr_db"], SFDR_ROW_DB, False) == "unresolved by capture")
    un_e = sum(1 for cid in corners if by.get(cid, {}).get("t125") and by.get(cid, {}).get("t115")
               and verdict(by[cid]["t125"]["enob_composed"], by[cid]["t115"]["enob_composed"], ENOB_ROW_BITS, True) == "unresolved by capture")
    out.append(f"unresolved by capture: SFDR row at {un_s} corners, ENOB row at {un_e} corners")
    text = "\n".join(out) + "\n"
    (DATA / "summary.txt").write_text(text)
    print(text)
    if missing:
        print("missing:", missing)

    if args.store:
        logs = sorted((DATA / "logs").glob("*/*.log"))
        if not logs:
            print("no logs to store")
            return 0
        manifest = SIM.parent / "manifests" / "artifacts" / "adc-enob-fft-20261221-issue-1348.manifest.json"
        cmd = ["klt", "artifact", "put", *map(str, logs), "--manifest", str(manifest),
               "--name-prefix", "sim/adc-enob-fft/investigations/20261221-issue-1348-data/logs",
               "--name-root", str(DATA / "logs")]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        print(proc.stdout[-2000:], proc.stderr[-2000:])
        return proc.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
