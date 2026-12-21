#!/usr/bin/env python3
"""Issue #1347: collate the collected batch outputs into points.json / points.md
and the two-tone screen verdicts (screen.md).

Reads sim/.work/issue-1347/out/ (the klt --attach layout) and
<DATA>/jobs/*.submit.json (the batch receipts). A slot with no report.json
keeps its published `collected` row from <DATA>/points.json when that row
matches the receipt, and is otherwise written as `uncollected`; the script
stops before writing anything if a published point would be lost, so it is safe
to re-run from a fresh checkout or while the fleet is still draining. A report
is accepted only if its remote job id is the receipt's and its executed PDK
stamp is the sim/toolchain.json pin. The submitted body is the one recorded on
the receipt (`body_sha256`; bodies.json for the receipts written before that
field). A report collected on a host whose PDK path differs carries that host's
body digest; it is accepted only when klt marked the staged inputs verified
against the worker or the submit receipt. SFDR is sim/adc-enob-fft/testbench/
analyze_fft.py's analyze() at N = 256 and the leg's bin; composed ENOB uses the
same noise terms as compose_enob_by_corner.py (same-corner comparator noise
record + same-temperature kT/C at C_side 8.827 pF), as in #935 and #943.

Resolution rule (#943 Sec 5): the per-corner figure is the MIN over the tone
set {bin 125, bin 115}, and a pass/fail verdict is only claimed when its margin
to the row clears the measured tone spread at that point. A pass needs
min - row > spread; a fail needs both tones to miss the row; everything else,
including two passing tones whose margin the spread covers, is recorded as
"unresolved by capture".

Comparison columns (not claims re-measured here):
  *_943_two_tone  the 1x baseline's N = 256 two-tone figures at the four
      governing points, from the committed 20261123-issue-943-data/points.json
      (c1 = bin 125, t115 = bin 115).
  *_430_n64       the 1x baseline's N = 64 / bin 31 figures at all nine
      points, from the #430 27-point record (a single-tone capture that #943
      measured as unresolved against the tone band -- context only).
"""
from __future__ import annotations

import hashlib
import json
import math
import pathlib
import re
import sys

DATA = pathlib.Path(__file__).resolve().parent
SIM = DATA.parents[2]
WORK = SIM / ".work" / "issue-1347"
REF943 = DATA.parent / "20261123-issue-943-data"
sys.path.insert(0, str(SIM / "adc-enob-fft" / "testbench"))
import analyze_fft as af  # noqa: E402
import compose_enob_by_corner as ce  # noqa: E402

WIDTHS = {"w150": 1.5, "w175": 1.75}
TONES = {"t125": 125, "t115": 115}
PROCS = ("ss", "tt", "ff")
TEMPS = (-40, 27, 125)
N = 256
ENOB_ROW = 9.0       # composed ENOB > 9.0
SFDR_ROW = 62.0      # SFDR >= 62 dB
GOVERNING = "ss_-40c_2.97v"
PDK_PIN = json.loads((SIM / "toolchain.json").read_text())["open_pdks"]
MODEL_LIB_SHA = "f6f4a96e18fc5ad11270ad3451aaecc7ac37fc81eb61e15b0d7d94c7bc594a24"
# Corners the #430 27-point record flags for "Dynamic gmin stepping failed" at
# 2.97 V on the 1x baseline (its Sec 2) -- a property of the corner, not of a width.
GMIN_FLAGGED_430 = {"tt_-40c_2.97v", "tt_27c_2.97v", "ff_-40c_2.97v", "ff_27c_2.97v"}
# #430 baseline (N = 64, bin 31, extracted 1x), 2.97 V rows of its Sec 4 table.
SFDR_430 = {"ff_-40c_2.97v": 62.06, "ff_27c_2.97v": 62.65, "ff_125c_2.97v": 60.41,
            "ss_-40c_2.97v": 57.96, "ss_27c_2.97v": 59.53, "ss_125c_2.97v": 61.09,
            "tt_-40c_2.97v": 64.37, "tt_27c_2.97v": 65.45, "tt_125c_2.97v": 62.58}
ENOB_430 = {"ff_-40c_2.97v": 9.184, "ff_27c_2.97v": 9.241, "ff_125c_2.97v": 9.247,
            "ss_-40c_2.97v": 8.734, "ss_27c_2.97v": 8.873, "ss_125c_2.97v": 8.970,
            "tt_-40c_2.97v": 9.173, "tt_27c_2.97v": 9.433, "tt_125c_2.97v": 9.120}
# #943's two-tone 1x baseline: per corner, {bin: (sfdr, composed enob)}.
ref943: dict = {}
for row in json.loads((REF943 / "points.json").read_text()):
    ref943.setdefault(row["corner_id"], {})[row["bin"]] = (row["sfdr_db"], row["enob_composed"])

noise = ce.read_noise_rows(ce.DEFAULT_NOISE)
LSB_UV = 3.3 / 1024 * 1e6


class CollateError(RuntimeError):
    """Refuse to write: unverifiable report, or a published point would be lost."""


def cid(proc: str, temp: int) -> str:
    return f"{proc}_{temp}c_2.97v"


def slot(wleg: str, tleg: str, proc: str, temp: int) -> str:
    return f"{wleg}-{tleg}-{proc}-{temp}c-2p97v"


def check_report(name: str, rep: dict, sub: dict, body_sha: str) -> None:
    """The report is the receipt's job, run on the pinned PDK and models."""
    env = rep["environment"]
    rem = env["remote"]
    stamp_cmp = pdk_stamp_comparison(env)
    pdk_stamp = ((rem.get("worker_environment") or {}).get("pdk") or {}).get("stamp_text")
    for what, got, want in (
            ("remote job id", rem.get("job_id"), sub["job_id"]),
            ("executed PDK stamp", pdk_stamp, f"open_pdks {PDK_PIN}"),
            ("PDK stamp comparison", stamp_cmp.get("status"), "match"),
            ("client model library", env.get("models_lib_sha256"), MODEL_LIB_SHA),
            ("runner model library", rem.get("runner_models_lib_sha256"), MODEL_LIB_SHA)):
        if got != want:
            raise CollateError(f"{name}: {what} is {got!r}, expected {want!r}")
    check_body(name, env, body_sha)


def check_body(name: str, env: dict, body_sha: str) -> None:
    """The job ran the submitted inputs.

    `environment.netlist_sha256` is the digest of the body on the collecting
    host, which embeds its PDK include path. klt's `--attach` compares what it
    would stage (PDK paths rewritten to $PDK_ROOT) with what the runner hashed,
    refuses a difference (`batch_netlist_digest_mismatch`) and otherwise records
    who verified it. So a different local digest is fine on a collection that
    carries that record, and nowhere else.
    """
    if env.get("netlist_sha256") == body_sha:
        return
    scope = env.get("netlist_sha256_scope")
    basis = env["remote"].get("netlist_closure_verified_by")
    if scope == "client-at-collection" and basis in ("worker", "receipt"):
        return
    raise CollateError(f"{name}: submitted body is {body_sha!r}, the report has "
                       f"{env.get('netlist_sha256')!r} (scope {scope!r}, verified by {basis!r})")


def pdk_stamp_comparison(env: dict) -> dict:
    rem = env["remote"]
    return ((rem.get("worker_environment") or {}).get("pdk_stamp_comparison")
            or rem.get("pdk_stamp_comparison") or env.get("pdk_stamp_comparison") or {})


def read_point(name: str, bodies: dict, decks: dict, prior: dict | None) -> dict:
    """One slot's row. `prior` is its published `collected` row, if any."""
    rep_path = WORK / "out" / name / "report.json"
    receipt = DATA / "jobs" / f"{name}.submit.json"
    if not receipt.exists():
        if prior:
            raise CollateError(f"{name}: published point has no receipt")
        wleg, tleg, proc, temp = re.match(r"^(w\d+)-(t\d+)-(ss|tt|ff)-(-?\d+)c-2p97v$", name).groups()
        return {"leg": f"{wleg}/{tleg}", "width": wleg, "scale": WIDTHS[wleg], "tone": tleg,
                "corner_id": cid(proc, int(temp)), "n": N, "bin": TONES[tleg], "status": "not_submitted"}
    sub = json.loads(receipt.read_text())
    m = re.match(r"^(w\d+)-(t\d+)-(ss|tt|ff)-(-?\d+)c-2p97v$", name)
    assert m, name
    body_sha = sub.get("body_sha256") or bodies[name]
    wleg, tleg, proc, temp = m.group(1), m.group(2), m.group(3), int(m.group(4))
    corner = cid(proc, temp)
    base = {"leg": f"{wleg}/{tleg}", "width": wleg, "scale": WIDTHS[wleg], "tone": tleg,
            "corner_id": corner, "n": N, "bin": TONES[tleg],
            "job_id": sub["job_id"], "launched_at": sub["launched_at"],
            "request_sha256": sub["request_sha256"],
            "body_sha256": body_sha,
            "netlist_sha256": decks[f"{wleg}/{tleg}"]["deck_sha256"]}
    if prior:
        changed = [k for k in ("job_id", "launched_at", "request_sha256", "body_sha256", "netlist_sha256")
                   if prior.get(k) != base[k]]
        if changed:
            raise CollateError(f"{name}: published point no longer matches its receipt/identity: {changed}")
    if not rep_path.exists():
        return prior if prior else {**base, "status": "uncollected"}
    rep = json.loads(rep_path.read_text())
    check_report(name, rep, sub, body_sha)
    env = rep["environment"]
    rem = env["remote"]
    stamp_cmp = pdk_stamp_comparison(env)
    (c,) = rep["corners"]
    assert c["corner_id"] == f"{proc}/novdd/{temp}C", (name, c["corner_id"])
    sign = "n" if temp < 0 else ""
    log = next((WORK / "out" / name).glob(f"{proc}_novdd_{sign}{abs(temp)}C/ngspice.log"))
    text = log.read_text()
    codes = af.extract_codes(text, N)
    r = af.analyze(codes, TONES[tleg])
    ktc = math.sqrt(2 * ce.K_B * (temp + 273.15) / (8.827e-12)) * 1e6
    sig_lsb = math.hypot(noise[corner], ktc) / LSB_UV
    enob_c = af.analyze(codes, TONES[tleg], sigma_extra_lsb=sig_lsb)["enob_composed_bits"]
    h_end = [m["value"] for m in c["measurements"] if m["name"] == "h_end_1"]
    log_sha = hashlib.sha256(log.read_bytes()).hexdigest()
    if prior and prior["log_sha256"] != log_sha:
        raise CollateError(f"{name}: log differs from the published point's")
    return {
        **base, "status": "collected",
        "sfdr_db": r["sfdr_db"], "thd_db": r["thd_db"], "sndr_db": r["sndr_db"],
        "enob_distortion_only": r["enob_bits"], "enob_composed": enob_c,
        "sigma_noise_lsb": sig_lsb,
        "gmin_stepping_failed": "gmin stepping failed" in text.lower(),
        "h_end_1_ns": h_end[0] * 1e9 if h_end else None,
        "klt_status": c["status"], "runtime_s": c.get("runtime_s"),
        "peak_rss_gib": (c.get("peak_rss_bytes") or 0) / 2**30,
        "fleet_state": rem.get("state"), "fleet_exit_code": rem.get("exit_code"),
        "log_sha256": log_sha,
        "runner_netlist_closure_sha256": (rem.get("runner_netlist_closure") or [{}])[0].get("sha256"),
        "models_lib_sha256": env["models_lib_sha256"],
        "ngspice": env.get("engine_version"),
        "ngspice_binary_sha256": (env.get("engine_build") or {}).get("binary_sha256"),
        "runner_klt": rem.get("runner_klt_version"),
        # A later re-attach of the same log keeps the publishing client's stamp.
        "client_klt": prior["client_klt"] if prior else rem.get("client_klt_version"),
        "runner_compatibility": rem.get("runner_compatibility"),
        "instance_type": rem.get("instance_type"), "lifecycle": rem.get("lifecycle"),
        "pdk_stamp": ((rem.get("worker_environment") or {}).get("pdk") or {}).get("stamp_text"),
        "pdk_stamp_comparison": stamp_cmp,
    }


def verdict(lo: float, hi: float, row: float, strict: bool) -> str:
    ok = (lambda x: x > row) if strict else (lambda x: x >= row)
    if not ok(hi):
        return "fail"
    if ok(lo) and lo - row > hi - lo:
        return "pass"
    return "unresolved by capture"


def main() -> int:
    bodies = json.loads((DATA / "bodies.json").read_text())
    decks = json.loads((DATA / "decks.json").read_text())
    published = {}
    if (DATA / "points.json").exists():
        for x in json.loads((DATA / "points.json").read_text()):
            if x["status"] == "collected":
                w, t = x["leg"].split("/")
                proc, temp = re.match(r"^(ss|tt|ff)_(-?\d+)c_", x["corner_id"]).groups()
                published[slot(w, t, proc, int(temp))] = x
    # Every slot is read and verified before the first write.
    points = [read_point(n, bodies, decks, published.get(n))
              for n in (slot(w, t, p, T) for w in WIDTHS for t in TONES for p in PROCS for T in TEMPS)]
    (DATA / "points.json").write_text(json.dumps(points, indent=1) + "\n")
    with open(DATA / "points.md", "w") as f:
        f.write("| leg | corner-id | N/bin | SFDR dB | THD dB | dist-only ENOB | composed ENOB | gmin failed | fleet state | runtime s | peak RSS GiB | job id | log sha256 |\n")
        f.write("|---|---|---|---:|---:|---:|---:|---|---|---:|---:|---|---|\n")
        for x in points:
            if x["status"] != "collected":
                f.write(f"| {x['leg']} | `{x['corner_id']}` | {N}/{x['bin']} | -- | -- | -- | -- | -- | {x['status']} | -- | -- | `{x.get('job_id') or '--'}` | -- |\n")
                continue
            f.write(f"| {x['leg']} | `{x['corner_id']}` | {N}/{x['bin']} | {x['sfdr_db']:.2f} | {x['thd_db']:.2f} | "
                    f"{x['enob_distortion_only']:.3f} | {x['enob_composed']:.3f} | {'yes' if x['gmin_stepping_failed'] else 'no'} | "
                    f"{x['fleet_state']} (exit {x['fleet_exit_code']}) | {x['runtime_s']:.0f} | {x['peak_rss_gib']:.1f} | "
                    f"`{x['job_id']}` | `{x['log_sha256'][:12]}` |\n")

    # ---- the screen: per width x corner, min and spread over the tone set ----
    by = {(x["width"], x["tone"], x["corner_id"]): x for x in points}
    corners = [cid(p, T) for p in PROCS for T in TEMPS]
    screen = []
    for w in WIDTHS:
        for c in corners:
            a, b = by[(w, "t125", c)], by[(w, "t115", c)]
            both = a["status"] == b["status"] == "collected"
            row = {"width": w, "scale": WIDTHS[w], "corner_id": c, "complete": both}
            if both:
                for key in ("sfdr_db", "enob_composed"):
                    lo, hi = min(a[key], b[key]), max(a[key], b[key])
                    row[key] = {"t125": a[key], "t115": b[key], "min": lo, "max": hi, "spread": hi - lo}
                row["sfdr_verdict"] = verdict(row["sfdr_db"]["min"], row["sfdr_db"]["max"], SFDR_ROW, False)
                row["enob_verdict"] = verdict(row["enob_composed"]["min"], row["enob_composed"]["max"], ENOB_ROW, True)
                if c in ref943 and len(ref943[c]) == 2:
                    b125, b115 = ref943[c][125], ref943[c][115]
                    row["baseline_943_min_sfdr"] = min(b125[0], b115[0])
                    row["baseline_943_min_enob"] = min(b125[1], b115[1])
            row["sfdr_430_n64"] = SFDR_430[c]
            row["enob_430_n64"] = ENOB_430[c]
            row["gmin_flagged_430"] = c in GMIN_FLAGGED_430
            screen.append(row)
    (DATA / "screen.json").write_text(json.dumps(screen, indent=1) + "\n")

    L = []
    L.append("# Issue #1347 two-tone screen (generated by collate.py)\n")
    L.append(f"Points collected: {sum(x['status'] == 'collected' for x in points)} of {len(points)}. "
             f"Complete width x corner cells (both tones): {sum(r['complete'] for r in screen)} of {len(screen)}.\n")
    for w in WIDTHS:
        rows = [r for r in screen if r["width"] == w]
        done = [r for r in rows if r["complete"]]
        L.append(f"## {w} ({WIDTHS[w]}x): {len(done)} of 9 corners complete\n")
        L.append("| corner | SFDR 125 | SFDR 115 | SFDR min | spread | SFDR verdict | ENOB 125 | ENOB 115 | ENOB min | spread | ENOB verdict | gmin this run | gmin #430 | 1x #943 min SFDR | 1x #943 min ENOB | 1x #430 N=64 SFDR / ENOB |")
        L.append("|---|---:|---:|---:|---:|---|---:|---:|---:|---:|---|---|---|---:|---:|---|")
        for r in rows:
            if not r["complete"]:
                L.append(f"| `{r['corner_id']}` | incomplete | | | | | | | | | | | {'yes' if r['gmin_flagged_430'] else 'no'} | | | "
                         f"{r['sfdr_430_n64']:.2f} / {r['enob_430_n64']:.3f} |")
                continue
            s, e = r["sfdr_db"], r["enob_composed"]
            ga = by[(w, 't125', r['corner_id'])]['gmin_stepping_failed'] or by[(w, 't115', r['corner_id'])]['gmin_stepping_failed']
            b943s = f"{r['baseline_943_min_sfdr']:.2f}" if "baseline_943_min_sfdr" in r else "--"
            b943e = f"{r['baseline_943_min_enob']:.3f}" if "baseline_943_min_enob" in r else "--"
            L.append(f"| `{r['corner_id']}` | {s['t125']:.2f} | {s['t115']:.2f} | **{s['min']:.2f}** | {s['spread']:.2f} | {r['sfdr_verdict']} | "
                     f"{e['t125']:.3f} | {e['t115']:.3f} | **{e['min']:.3f}** | {e['spread']:.3f} | {r['enob_verdict']} | "
                     f"{'yes' if ga else 'no'} | {'yes' if r['gmin_flagged_430'] else 'no'} | {b943s} | {b943e} | {r['sfdr_430_n64']:.2f} / {r['enob_430_n64']:.3f} |")
        if done:
            ws = min(done, key=lambda r: r["sfdr_db"]["min"])
            we = min(done, key=lambda r: r["enob_composed"]["min"])
            L.append("")
            L.append(f"- Worst SFDR (min over tones): `{ws['corner_id']}` {ws['sfdr_db']['min']:.2f} dB ({ws['sfdr_verdict']}). "
                     f"Worst composed ENOB (min over tones): `{we['corner_id']}` {we['enob_composed']['min']:.3f} b ({we['enob_verdict']}).")
            L.append(f"- SFDR verdicts over the {len(done)} complete corners: "
                     + ", ".join(f"{k} {sum(r['sfdr_verdict'] == k for r in done)}" for k in ("pass", "fail", "unresolved by capture"))
                     + ". ENOB verdicts: "
                     + ", ".join(f"{k} {sum(r['enob_verdict'] == k for r in done)}" for k in ("pass", "fail", "unresolved by capture")) + ".")
            spreads = [r["sfdr_db"]["spread"] for r in done]
            L.append(f"- Tone band (SFDR, bin 115 minus bin 125) over the complete corners: "
                     f"{min(by[(w, 't115', r['corner_id'])]['sfdr_db'] - by[(w, 't125', r['corner_id'])]['sfdr_db'] for r in done):+.2f} .. "
                     f"{max(by[(w, 't115', r['corner_id'])]['sfdr_db'] - by[(w, 't125', r['corner_id'])]['sfdr_db'] for r in done):+.2f} dB; "
                     f"spread {min(spreads):.2f} .. {max(spreads):.2f} dB.")
            g = next((r for r in done if r["corner_id"] == GOVERNING), None)
            if g:
                s, e = g["sfdr_db"], g["enob_composed"]
                L.append("")
                L.append(f"**Governing point `{GOVERNING}` at {w}:** SFDR {s['t125']:.2f} / {s['t115']:.2f} dB -> min {s['min']:.2f} dB vs the >= {SFDR_ROW:g} dB row: **{g['sfdr_verdict']}**; "
                         f"composed ENOB {e['t125']:.3f} / {e['t115']:.3f} -> min {e['min']:.3f} b vs the > {ENOB_ROW} row: **{g['enob_verdict']}**."
                         + (f" 1x two-tone baseline (#943): min SFDR {g['baseline_943_min_sfdr']:.2f} dB, min ENOB {g['baseline_943_min_enob']:.3f} b." if "baseline_943_min_sfdr" in g else ""))
        L.append("")
    (DATA / "screen.md").write_text("\n".join(L))
    print("\n".join(L))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
