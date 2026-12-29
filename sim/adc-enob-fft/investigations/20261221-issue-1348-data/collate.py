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
  manifests/artifacts/adc-enob-fft-20261121-issue-935.manifest.json
                                              where those four logs are stored
                                              (name and sha256 per log)
  20261123-issue-943-data/points.json         the eight reused captures
  20261105-issue-430-27pt-temperature-coverage-result.md
                                              the #430 N = 64 per-corner table
  jobs/<name>.submit.json                     each new capture's batch receipt
  captures.json                               the body ledger (the
                                              harness-composed body's sha256 per
                                              capture; written once by
                                              build_requests.py and not
                                              rewritten on another host). A
                                              receipt's own body_sha256, when it
                                              has one, is what was submitted

Each new corner's ngspice.log is read from the attach tree with
sim/adc-enob-fft/testbench/analyze_fft.py's analyze() at the leg's bin and,
once the whole collation is accepted, copied to logs/<leg>/<corner-id>.log
(git-ignored; stored with `klt artifact put`, see --store).
Composed ENOB uses the same noise terms compose_enob_by_corner.py uses
(same-corner comparator noise record + same-temperature kT/C at C_side 8.827 pF).

A report is accepted only if it is the receipt's job, the worker executed the
sim/toolchain.json PDK pin (stamp `match`) with the pinned model library, and
it ran the submitted body. `environment.netlist_sha256` is the digest of the
body on the collecting host, which embeds that host's PDK include path; klt's
`--attach` compares what it would stage with what the runner hashed, refuses a
difference (`batch_netlist_digest_mismatch`) and otherwise records who verified
it -- so a report is accepted only on a collection klt marked verified against
the worker or the receipt, and a different local digest is fine on one.

A receipt and a report are also checked against the slot they are filed in,
on a first collection as on a later one, so a matching receipt and report of
another capture cannot stand in for it: the receipt's request hash is klt's
hash of the slot's committed requests/<name>.json, its staged-deck digest
(when the envelope carries it) is the slot's, no job is the receipt
of two slots, the report holds the slot's one corner, and the deck the runner
staged is the slot's tone and supply. A slot with a published point keeps that
point's job and log: a receipt naming another job, or a log with other bytes,
is refused whether or not a report is on this host. A new point whose log
digest differs from this grid's artifact-manifest pin is refused too, before
anything is written, with or without `--store`.

The submitted body's raw digest is bound by the submission itself (the
receipt), because it depends on the submitting host's PDK path; captures.json
supplies it only for a receipt without the field (the first step's). A receipt
recovered without a launch-time digest says so with a null, and the point's
body_sha256 is then null too. The report check and the output row both use that
bound digest.

A new capture with no report on this host keeps its published `points.json`
row when that row is the receipt's job; the script writes nothing if a
published point would be lost or no longer matches its receipt, so it is safe
to re-run from a fresh checkout or while the fleet is still draining. A
published point whose receipt is gone is such a loss and is refused; a slot
with neither a receipt nor a published point was never submitted. A capture
that was never collected is reported missing and the table says so; nothing
is interpolated, and no cell is filled from another corner or tone.

A reused bin-125 capture's storage reference is read from #935's committed
manifest, which pins its log on every checkout. Its restored bytes are
re-analysed when they are on this host; when they are not, the published
re-analysis values are kept and the row says so (`reanalysis_carried`).

Nothing is replaced before the last check has passed: a re-collected log is
verified against the published point and analysed from the attach tree, and
the logs and the four outputs are then written, each in one rename. Collations
in one checkout are serialised from the read of the published points to the last
write (and the `--store` upload), so none publishes from a stale snapshot.

Resolution rule (#943 Sec 5, as the sibling #1347 record applies it): the
per-corner figure is the MIN over the tone set {bin 125, bin 115}, and a
pass/fail verdict is claimed only when its margin to the row clears the
measured tone spread at that corner. A pass needs min - row > spread; a fail
needs neither tone to meet the row; everything else -- the tones straddling
the row, or both meeting it by a margin the spread covers -- is "unresolved by
capture". The narrower straddle reading (a verdict whenever both tones lie on
one side of the row) is counted beside it for comparison.

Outputs (this directory)
  points.json   one row per capture, 54 when the grid is complete
  points.md     the same as a table
  baseline.md   the 27-corner table: per-tone SFDR / composed ENOB, the
                per-corner min over the tone set, the tone spread and the
                margin to each row, each ratified row's verdict per tone and
                under the resolution rule
  summary.txt   the grid summary (worst corners per metric, tone band,
                verdict counts, the governing corners under the rule)
"""
from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import json
import math
import os
import pathlib
import re
import subprocess
import sys

DATA = pathlib.Path(__file__).resolve().parent
SIM = DATA.parents[2]
WORK = SIM / ".work" / "issue-1348"
OUT = WORK / "out"
STORE935 = WORK / "store935"
REF943 = DATA.parent / "20261123-issue-943-data"
REF430 = DATA.parent / "20261105-issue-430-27pt-temperature-coverage-result.md"
MANIFEST_935 = SIM.parent / "manifests" / "artifacts" / "adc-enob-fft-20261121-issue-935.manifest.json"
#: Pins this grid's raw logs; a capture conflicting with its pin is refused.
MANIFEST = SIM.parent / "manifests" / "artifacts" / "adc-enob-fft-20261221-issue-1348.manifest.json"
LOG_PREFIX = "sim/adc-enob-fft/investigations/20261221-issue-1348-data/logs"
#: Manifest name of #935's bin-125 logs, up to the corner id.
LOGS_935 = "sim/adc-enob-fft/investigations/20261121-issue-935-data/logs/c1/"
RAW_LOG_935 = "artifact store, manifest adc-enob-fft-20261121-issue-935"
RAW_LOG_UNSTORED = "not stored (unstaged on the #943 host; #974 owns it)"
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
#: The four 2.97 V governing points of #943 (its deciding-measurement corners).
GOVERNING_943 = ("ss_-40c_2.97v", "ss_27c_2.97v", "ss_125c_2.97v", "ff_125c_2.97v")
PDK_PIN = json.loads((SIM / "toolchain.json").read_text())["open_pdks"]
MODEL_LIB_SHA = "f6f4a96e18fc5ad11270ad3451aaecc7ac37fc81eb61e15b0d7d94c7bc594a24"
#: The pinned install's libs.tech/ngspice/design.ngspice, captured into every
#: job (submit_collect.py, "Staging form"): the runner's closure lists it
#: after the staged deck.
DESIGN_INCLUDE_SHA = "7e222f050318388f37543a64fbd0be55cc15e4b93f57501a09f7c159c4c9e561"
#: The committed request of each new capture. Not under DATA on purpose: a
#: collation of a copied data tree still checks against the published requests.
REQUESTS = DATA / "requests"
#: The deck klt stages for a capture (submit_collect.py, "Staging form": the
#: body with the PDK include replaced by the captured file's name). The body
#: depends on the tone and the supply only -- process and temperature are the
#: request's corner -- so there is one staged deck per (leg, supply).
STAGED_DECK_SHA = {
    ("t125", "2.97"): "13b4039b1a1dd2c809dfdf477c492c584b516956544d641fe933e2dbd2f94b88",
    ("t125", "3.30"): "66ea0e7ec0fc5e862f4b6620a2b64949c4deccd34a88dde1c625537dcd72e663",
    ("t125", "3.63"): "606e6f0c9498ba6fa4209ab4312eae5ec230e4611e0ffce5bf130bf7313e6eed",
    ("t115", "2.97"): "d552c419c0d902f48ffc4391d65ed3865395f730b4afe5d20f9398cccae89829",
    ("t115", "3.30"): "ea8f063b0ac8892b819acdb96a6e4dbcb323e0cef84397db8d4a446b49939b59",
    ("t115", "3.63"): "2437d34476df5052321c5f9f285224061a843e80531c5d542ac3175825edc811",
}


class CollateError(RuntimeError):
    """Refuse to write: an unverifiable report, or a published point would be
    lost or no longer matches its receipt."""


def sha256_file(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def write_atomic(path: pathlib.Path, data: bytes) -> None:
    """Replace `path` by `data` in one rename; a file already holding these
    bytes is left as it is."""
    if path.exists() and path.read_bytes() == data:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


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


def meets(v: float, row: float, above: bool) -> bool:
    """The ratified comparators: SFDR >= row, composed ENOB > row."""
    return v > row if above else v >= row


def pdk_stamp_comparison(env: dict) -> dict:
    rem = env["remote"]
    return ((rem.get("worker_environment") or {}).get("pdk_stamp_comparison")
            or rem.get("pdk_stamp_comparison") or env.get("pdk_stamp_comparison") or {})


def check_report(name: str, rep: dict, receipt: dict, body_sha: str | None) -> dict:
    """The report is the receipt's job, run on the pinned PDK and models, on
    the submitted body. Returns the identity fields recorded per point."""
    env = rep["environment"]
    rem = env["remote"]
    pdk = (rem.get("worker_environment") or {}).get("pdk") or {}
    cmp_ = pdk_stamp_comparison(env)
    closure = rem.get("runner_netlist_closure") or []
    for what, got, want in (
            ("remote job id", rem.get("job_id"), receipt["job_id"]),
            ("executed PDK stamp", pdk.get("stamp_text"), f"open_pdks {PDK_PIN}"),
            ("executed PDK stamp scope", pdk.get("stamp_scope"), "executed"),
            ("PDK stamp comparison", cmp_.get("status"), "match"),
            ("client model library", env.get("models_lib_sha256"), MODEL_LIB_SHA),
            ("runner model library", rem.get("runner_models_lib_sha256"), MODEL_LIB_SHA),
            ("captured design.ngspice", closure[1:2] and closure[1].get("sha256"),
             DESIGN_INCLUDE_SHA)):
        if got != want:
            raise CollateError(f"{name}: {what} is {got!r}, expected {want!r}")
    staged = receipt.get("staged_netlist_sha256")
    if staged is not None and closure[0].get("sha256") != staged:
        raise CollateError(f"{name}: runner staged netlist {closure[0].get('sha256')!r} "
                           f"is not the receipt's {staged!r}")
    # klt's --attach bound the staged inputs to what the runner hashed: by the
    # runner's own report ("worker") or by the submit receipt ("receipt"). The
    # local body digest may then differ from the submitted one (another host's
    # PDK include path) and is not what identifies the body that ran.
    verified_by = rem.get("netlist_closure_verified_by")
    if verified_by not in ("worker", "receipt"):
        raise CollateError(f"{name}: staged inputs verified by {verified_by!r}")
    if body_sha is not None and env.get("netlist_sha256") != body_sha and \
            env.get("netlist_sha256_scope") != "client-at-collection":
        raise CollateError(f"{name}: submitted body is {body_sha!r}, a staged report has "
                           f"{env.get('netlist_sha256')!r}")
    return {"pdk_stamp": pdk.get("stamp_text"), "pdk_stamp_comparison": cmp_.get("status"),
            "netlist_sha256_runner": closure[0].get("sha256"),
            "design_include_sha256_runner": closure[1].get("sha256"),
            "netlist_closure_verified_by": verified_by}


def load_published() -> dict:
    """The published points.json's rows, by (source, leg, corner_id)."""
    path = DATA / "points.json"
    if not path.exists():
        return {}
    return {(r.get("source"), r["leg"], r["corner_id"]): r
            for r in json.loads(path.read_text())}


def read_receipt(name: str):
    """jobs/<name>.submit.json, or None when the slot has no receipt."""
    path = DATA / "jobs" / f"{name}.submit.json"
    if not path.exists():
        return None
    try:
        receipt = json.loads(path.read_text())
    except ValueError as exc:
        raise CollateError(f"{name}: the receipt cannot be read ({exc})") from exc
    if not isinstance(receipt, dict):
        raise CollateError(f"{name}: the receipt is not a JSON object")
    return receipt


def staged_deck_sha(c: dict) -> str:
    """The digest of the deck klt stages for capture `c`."""
    return STAGED_DECK_SHA[(c["leg"], f"{c['supply_v']:.2f}")]


def request_sha256(name: str) -> str:
    """klt's normalised hash of the committed requests/<name>.json -- the
    sha256 of its JSON with sorted keys and no whitespace, which is what a
    submit receipt records as `request_sha256`."""
    req = json.loads((REQUESTS / f"{name}.json").read_text())
    return hashlib.sha256(
        json.dumps(req, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def read_receipts() -> dict:
    """name -> receipt (or None) for the new captures; refuses one job filed
    as the receipt of two slots, because a job is one capture."""
    receipts = {c["name"]: read_receipt(c["name"]) for c in CAPTURES if not c["governing"]}
    slots: dict = {}
    for name, receipt in receipts.items():
        if receipt is not None:
            slots.setdefault(receipt.get("job_id"), []).append(name)
    shared = {job: names for job, names in slots.items() if len(names) > 1}
    if shared:
        raise CollateError(f"one job is the receipt of more than one capture: {shared}")
    return receipts


def check_receipt(name: str, c: dict, receipt: dict) -> str | None:
    """The receipt filed in `name`'s slot is that capture's submission.
    Returns the raw digest of the body that was submitted for it.

    That digest embeds the submitting host's PDK include path, so it is the
    receipt's, not the one captures.json generated: a grid may be continued on
    a host with another path. The staged-deck digest (the same body with the
    include line replaced) is what ties such a body to this slot. A receipt
    without the body field leaves the ledger's; a null one means the submitted
    digest is unknown, and None is returned.

    A digest the envelope does not carry binds nothing: the first step's
    envelopes have no body digests, and the timing probe's reconstructed one
    has a null request hash. One it does carry must be this slot's."""
    if not receipt.get("job_id"):
        raise CollateError(f"{name}: the receipt names no job")
    for what, got, want in (
            ("request", receipt.get("request_sha256"), request_sha256(name)),
            ("staged deck", receipt.get("staged_netlist_sha256"), staged_deck_sha(c))):
        if got is not None and got != want:
            raise CollateError(f"{name}: the receipt's {what} is {got!r}, this capture's is "
                               f"{want!r}; it is the receipt of another capture")
    body = receipt.get("body_sha256")
    if body is None:
        return None if "body_sha256" in receipt else c["body_sha256"]
    if body != c["body_sha256"] and receipt.get("staged_netlist_sha256") is None:
        raise CollateError(f"{name}: the receipt's submitted body is {body!r}, the ledger's is "
                           f"{c['body_sha256']!r}, and no staged-deck digest ties it to this capture")
    return body


def prior_row(name: str, c: dict, prior: dict, receipt: dict, body_sha: str | None):
    """This capture's published row, if it is still the receipt's job and
    submitted body, and the capture index's path-free body; refuses a point that would be carried misattributed
    or replaced by another job."""
    row = prior.get((c["leg"], c["corner_id"]))
    if row is None:
        return None
    if not row.get("log_sha256") or not row.get("job_id"):
        raise CollateError(f"{name}: published row carries no log sha256 or job id")
    job = receipt.get("job_id")
    if row["job_id"] != job:
        raise CollateError(
            f"{name}: published point is job {row['job_id']!r}, the receipt names "
            f"{job!r}; a published point is not replaced or re-attributed by a collation")
    if receipt.get("request_sha256") not in (None, row.get("request_sha256")):
        raise CollateError(
            f"{name}: published point is request {row.get('request_sha256')!r}, the receipt "
            f"names {receipt.get('request_sha256')!r}")
    if row.get("body_sha256") != body_sha:
        raise CollateError(
            f"{name}: published point is body {row.get('body_sha256')!r}, the submitted body "
            f"is {body_sha!r}")
    if row.get("body_sha256_nopdk") != c["body_sha256_nopdk"]:
        raise CollateError(f"{name}: published point's path-free body digest no longer "
                           "matches the capture index")
    return dict(row)


def new_rows(published: dict) -> tuple[list, list, list]:
    """`(rows, missing, logs)` for the 46 new captures. Writes nothing: `logs`
    holds each accepted raw log as `(destination, bytes)` for main() to write
    once every capture has been accepted."""
    noise = ce.read_noise_rows(ce.DEFAULT_NOISE)
    prior = {(leg, cid): row for (source, leg, cid), row in published.items()
             if source == "new"}
    rows, missing, logs = [], [], []
    receipts = read_receipts()
    for c in CAPTURES:
        if c["governing"]:
            continue
        name, leg, bin_ = c["name"], c["leg"], c["bin"]
        rep_path = OUT / name / "report.json"
        receipt = receipts[name]
        if receipt is None:
            # Only a slot with nothing published and nothing collected was
            # never submitted. Otherwise the receipt naming its job is what
            # is missing, and the point cannot be attributed without it.
            had = prior.get((leg, c["corner_id"]))
            if had is not None:
                raise CollateError(
                    f"{name}: jobs/{name}.submit.json is missing, but points.json publishes "
                    f"this capture (job {had.get('job_id')!r}); restore the receipt")
            if rep_path.exists():
                raise CollateError(
                    f"{name}: a report is collected, but jobs/{name}.submit.json is missing")
            missing.append(name)
            continue
        # The receipt is this slot's submission, and -- when the slot has a
        # published point -- that point's job. Checked with or without a
        # report, so neither path attributes another capture's job to it.
        body_sha = check_receipt(name, c, receipt)
        old = prior_row(name, c, prior, receipt, body_sha)
        if not rep_path.exists():
            # No report on this host: keep the published point (if it is
            # still the receipt's job) rather than dropping it.
            if old is None:
                missing.append(name)
            else:
                old["report_on_host"] = False
                rows.append(old)
            continue
        rep = json.loads(rep_path.read_text())
        ident = check_report(name, rep, receipt, body_sha)
        env, rem = rep["environment"], rep["environment"]["remote"]
        # The report agrees with its receipt; it must also be this slot's
        # capture, on a first collection too: the slot's tone and supply (the
        # deck the runner staged), its request, and its one corner.
        if ident["netlist_sha256_runner"] != staged_deck_sha(c):
            raise CollateError(
                f"{name}: the runner staged deck {ident['netlist_sha256_runner']!r}, this "
                f"capture's is {staged_deck_sha(c)!r}; the report is of another tone or supply")
        if rem.get("request_sha256") not in (None, request_sha256(name)):
            raise CollateError(f"{name}: the report's request is {rem.get('request_sha256')!r}, "
                               f"this capture's is {request_sha256(name)!r}")
        ran = [cor["corner_id"] for cor in rep["corners"]]
        want = f"{c['proc']}/novdd/{c['temp_c']}C"
        if [(x.split("/")[0], x.split("/")[-1]) for x in ran] != [(c["proc"], f"{c['temp_c']}C")]:
            raise CollateError(f"{name}: the report holds corners {ran}, this capture is "
                               f"the one corner {want!r}")
        for cor in rep["corners"]:
            proc, _, tdir = cor["corner_id"].split("/")
            temp = int(tdir.replace("C", ""))
            cid = c["corner_id"]
            src = (OUT / name / f"{proc}_novdd_{'n' if temp < 0 else ''}{abs(temp)}C"
                   / "ngspice.log")
            if not src.is_file():
                raise CollateError(f"{name}: a report is collected without its corner log {src}; "
                                   "run `submit_collect.py collect` to re-attach it")
            # Read once from the attach tree: these bytes are hashed, checked
            # against the published point and analysed, and they are what
            # main() writes to logs/ if the collation is accepted.
            data = src.read_bytes()
            text = data.decode()
            codes = af.extract_codes(text, N)
            r = af.analyze(codes, bin_)
            enob_c = composed(codes, bin_, temp, noise[cid]) if cid in noise else None
            h_end = next((m["value"] for m in cor.get("measurements", [])
                          if m.get("name") == "h_end_1"), None)
            row = {
                "source": "new",
                "leg": leg, "corner_id": cid, "n": N, "bin": bin_,
                "sfdr_db": r["sfdr_db"], "thd_db": r["thd_db"], "sndr_db": r["sndr_db"],
                "enob_distortion_only": r["enob_bits"], "enob_composed": enob_c,
                "gmin_stepping_failed": "gmin stepping failed" in text.lower(),
                "klt_status": cor["status"], "runtime_s": cor.get("runtime_s"),
                "peak_rss_bytes": cor.get("peak_rss_bytes"),
                "transient_end_s": h_end,
                "job_id": rem["job_id"],
                "request_sha256": receipt.get("request_sha256") or rem.get("request_sha256"),
                "request_sha256_file": c["request_sha256_file"],
                "body_sha256": body_sha, "body_sha256_nopdk": c["body_sha256_nopdk"],
                "staged_netlist_sha256": ident["netlist_sha256_runner"],
                "design_include_sha256_runner": ident["design_include_sha256_runner"],
                "log_sha256": hashlib.sha256(data).hexdigest(),
                "netlist_identity": env.get("netlist_identity"),
                "netlist_closure_verified_by": ident["netlist_closure_verified_by"],
                "models_lib_sha256": env.get("models_lib_sha256"),
                "pdk_stamp": ident["pdk_stamp"],
                "pdk_stamp_comparison": ident["pdk_stamp_comparison"],
                "ngspice": env.get("engine_version"),
                "runner_klt": rem.get("runner_klt_version"),
                "client_klt": rem.get("client_klt_version"),
                "instance_type": rem.get("instance_type"),
                "launched_at": receipt.get("launched_at"),
                "report_on_host": True,
            }
            if old is not None:
                # prior_row() has bound the published point to this receipt's
                # job, and check_report() the report to it: the log must be
                # the published bytes, whatever job the report names.
                if old["log_sha256"] != row["log_sha256"]:
                    raise CollateError(f"{name}: re-collected log {row['log_sha256']} is not the "
                                       f"published one {old['log_sha256']}")
                # `client_klt` is the client that collected this report; the
                # one that collected it first travels beside it.
                first = old.get("first_collected_by_klt") or (
                    old["client_klt"] if old.get("client_klt") != row["client_klt"] else None)
                if first:
                    row["first_collected_by_klt"] = first
            rows.append(row)
            logs.append((DATA / "logs" / leg / f"{cid}.log", data))
    return rows, missing, logs


def pinned_935() -> dict:
    """corner-id -> sha256 of each bin-125 log #935's committed manifest pins."""
    entries = json.loads(MANIFEST_935.read_text())["entries"]
    return {e["name"][len(LOGS_935):-len(".log")]: e["sha256"] for e in entries
            if e["name"].startswith(LOGS_935) and e["name"].endswith(".log")}


def reused_rows(published: dict) -> list:
    noise = ce.read_noise_rows(ce.DEFAULT_NOISE)
    stored = pinned_935()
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
        if r["leg"] != "c1":
            # The bin-115 governing logs were never stored (#974 owns that).
            row["raw_log"] = RAW_LOG_UNSTORED
            rows.append(row)
            continue
        # The four bin-125 logs are in the artifact store under #935's manifest,
        # byte-identical to #943's c1 leg. The committed manifest says so on
        # every checkout, whether or not this host restored a copy.
        if stored.get(cid) != r["log_sha256"]:
            raise CollateError(f"{cid}: #935's manifest pins {stored.get(cid)!r} for the bin-125 "
                               f"log, #943 recorded {r['log_sha256']!r}")
        restored = (STORE935 / "sim" / "adc-enob-fft" / "investigations"
                    / "20261121-issue-935-data" / "logs" / "c1" / f"{cid}.log")
        on_host = restored.exists()
        if on_host:
            # Re-analyse the raw bytes and confirm #943's figures.
            got = sha256_file(restored)
            if got != r["log_sha256"]:
                raise SystemExit(f"{cid}: restored #935 log sha256 {got} != #943's {r['log_sha256']}")
            codes = af.extract_codes(restored.read_text(), N)
            again = (af.analyze(codes, 125)["sfdr_db"],
                     composed(codes, 125, corner_temp(cid), noise[cid]))
        else:
            # No copy on this host: keep the re-analysis the published row
            # records for these same bytes, and say it was carried.
            old = published.get((row["source"], leg, cid)) or {}
            again = (old.get("reanalysis_sfdr_db"), old.get("reanalysis_enob_composed"))
            if old.get("log_sha256") != r["log_sha256"] or None in again:
                again = None
        if again is not None:
            if abs(again[0] - r["sfdr_db"]) > 5e-3 or abs(again[1] - r["enob_composed"]) > 5e-4:
                raise SystemExit(f"{cid}: {'re-analysed #935 log' if on_host else 'published re-analysis'} "
                                 "disagrees with #943's recorded figure")
            row["reanalysis_sfdr_db"], row["reanalysis_enob_composed"] = again
        row["raw_log"] = RAW_LOG_935
        if again is not None and not on_host:
            row["reanalysis_carried"] = True
        rows.append(row)
    return rows


def rows_430() -> dict:
    """corner-id -> {sfdr_db, enob_composed} from the #430 27-point table."""
    out = {}
    for line in REF430.read_text().splitlines():
        m = re.match(r"^\s*\|\s*`([a-z]+_-?\d+c_[\d.]+v)`\s*\|\s*([\d.]+)\s*\|", line)
        if m:
            cells = [x.strip() for x in line.strip().strip("|").split("|")]
            out[m.group(1)] = {"sfdr_db": float(cells[1]), "enob_composed": float(cells[8])}
    return out


def verdict(v125: float, v115: float, row: float, above: bool) -> str:
    """The #943 resolution rule (see the module docstring).

    `v125`, `v115` are the corner's two tone readings against `row`; SFDR uses
    `above=False` (>= row), composed ENOB `above=True` (> row).
    """
    lo, hi = min(v125, v115), max(v125, v115)
    m_lo, m_hi = meets(lo, row, above), meets(hi, row, above)
    if not m_lo and not m_hi:
        return "fail"
    if m_lo and (lo - row) > (hi - lo):
        return "pass"
    return "unresolved by capture"


def straddle(v125: float, v115: float, row: float, above: bool) -> str:
    """The narrower reading, reported for comparison only: both tones on one
    side of the row is that verdict; the row between them is unresolved."""
    a, b = meets(v125, row, above), meets(v115, row, above)
    if a and b:
        return "pass"
    if not a and not b:
        return "fail"
    return "unresolved by capture"


def per_tone(v125, v115, row: float, above: bool) -> tuple:
    def one(v):
        if v is None:
            return "missing"
        return "pass" if meets(v, row, above) else "fail"
    return one(v125), one(v115)


def f2(v):
    return "—" if v is None else f"{v:.2f}"


def f3(v):
    return "—" if v is None else f"{v:.3f}"


def fs(v):
    """A signed spread / margin in dB, or the em dash."""
    return "—" if v is None else f"{v:+.2f}"


def manifest_pins() -> dict:
    """`<leg>/<corner-id>.log` -> sha256 pinned by this grid's manifest."""
    if not MANIFEST.exists():
        return {}
    return {e["name"][len(LOG_PREFIX) + 1:]: e["sha256"]
            for e in json.loads(MANIFEST.read_text())["entries"]
            if e["name"].startswith(LOG_PREFIX + "/")}


def check_pins(rows: list) -> None:
    """No new point may disagree with the manifest's pin of its log."""
    pins = manifest_pins()
    for row in rows:
        if row["source"] != "new":
            continue
        rel = f"{row['leg']}/{row['corner_id']}.log"
        if pins.get(rel) not in (None, row["log_sha256"]):
            raise CollateError(f"{rel}: the manifest pins {pins[rel]}, the point is "
                               f"{row['log_sha256']}; nothing was written")


def store_logs(rows: list) -> int:
    """`klt artifact put` the raw logs of the accepted new captures only. Every
    one is checked against its point and any manifest pin before anything is
    uploaded; pinned entries are not put again."""
    pins = manifest_pins()
    todo, absent = [], []
    for row in rows:
        if row["source"] != "new":
            continue
        rel = f"{row['leg']}/{row['corner_id']}.log"
        path = DATA / "logs" / rel
        pin = pins.get(rel)
        if not path.exists():
            if pin is None:
                absent.append(rel)
            continue
        got = sha256_file(path)
        if got != row["log_sha256"]:
            raise CollateError(f"{path}: local log is {got}, the point is {row['log_sha256']}; "
                               "nothing was stored")
        if pin is None:
            todo.append(path)
    if absent:
        print(f"not stored and not on this host: {absent}")
    if not todo:
        print("no logs to store")
        return 1 if absent else 0
    cmd = ["klt", "artifact", "put", *map(str, todo), "--manifest", str(MANIFEST),
           "--name-prefix", LOG_PREFIX, "--name-root", str(DATA / "logs")]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    print(proc.stdout[-2000:], proc.stderr[-2000:])
    return proc.returncode or (1 if absent else 0)


@contextlib.contextmanager
def publication_lock():
    """Exclusive lock on this checkout's published dataset."""
    WORK.mkdir(parents=True, exist_ok=True)
    with open(WORK / "collate.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def main(argv: list | None = None) -> int:
    """`argv` None means the command line; the tests pass an empty list."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--store", action="store_true",
                    help="after collating, store the accepted captures' logs with `klt artifact put` "
                         "into manifests/artifacts/adc-enob-fft-20261221-issue-1348.manifest.json")
    args = ap.parse_args(sys.argv[1:] if argv is None else argv)
    with publication_lock():
        return collate(args.store)


def collate(store: bool) -> int:
    """One collation; the caller holds publication_lock()."""
    published = load_published()
    new, missing, logs = new_rows(published)
    reused = reused_rows(published)
    rows = new + reused
    rows.sort(key=lambda r: (*sort_key(r["corner_id"]), r["bin"]))
    lost = sorted(set(published) - {(r["source"], r["leg"], r["corner_id"]) for r in rows})
    if lost:
        raise CollateError(f"published points would be lost: {lost}")
    jobs: dict = {}
    for r in rows:
        jobs.setdefault(r["job_id"], []).append((r["leg"], r["corner_id"]))
    shared = {job: keys for job, keys in jobs.items() if len(keys) > 1}
    if shared:
        raise CollateError(f"one job would count for more than one capture: {shared}")
    check_pins(rows)

    # ---- the 27-corner baseline table -----------------------------------
    by: dict = {}
    for r in rows:
        by.setdefault(r["corner_id"], {})[r["leg"]] = r
    ref430 = rows_430()
    corners = sorted({c["corner_id"] for c in CAPTURES}, key=sort_key)
    lines = [
        "| corner-id | SFDR bin 125 | SFDR bin 115 | SFDR spread | **SFDR min** | SFDR margin | "
        "ENOB bin 125 | ENOB bin 115 | ENOB spread | **ENOB min** | ENOB margin | 62 dB @125 | 62 dB @115 | "
        "**62 dB resolved** | 9.0 @125 | 9.0 @115 | **9.0 resolved** | #430 N=64 SFDR / ENOB | "
        "captures (125 / 115) |\n",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---|---|---|---|---:|---|\n",
    ]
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
        both = bool(a and b)
        if both:
            smin, emin = min(s125, s115), min(e125, e115)
            summary["sfdr_min"].append((smin, cid)); summary["enob_min"].append((emin, cid))
            spreads_sfdr.append((s115 - s125, cid))
            spreads_enob.append((e115 - e125, cid))
            dsp, dep = f"{s115 - s125:+.2f}", f"{e115 - e125:+.3f}"
            msp, mep = f"{smin - SFDR_ROW_DB:+.2f}", f"{emin - ENOB_ROW_BITS:+.3f}"
        else:
            smin = emin = None
            dsp = dep = msp = mep = "—"
        v125s, v115s = per_tone(s125, s115, SFDR_ROW_DB, above=False)
        v125e, v115e = per_tone(e125, e115, ENOB_ROW_BITS, above=True)
        rs = verdict(s125, s115, SFDR_ROW_DB, above=False) if both else "incomplete"
        re_ = verdict(e125, e115, ENOB_ROW_BITS, above=True) if both else "incomplete"
        src = f"{'new' if a and a['source'] == 'new' else ('reused' if a else 'missing')} / " \
              f"{'new' if b and b['source'] == 'new' else ('reused' if b else 'missing')}"
        r430 = ref430.get(cid, {})
        c430 = f"{r430['sfdr_db']:.2f} / {r430['enob_composed']:.3f}" if r430 else "—"
        lines.append(
            f"| `{cid}` | {f2(s125)} | {f2(s115)} | {dsp} | **{f2(smin)}** | {msp} | "
            f"{f3(e125)} | {f3(e115)} | {dep} | **{f3(emin)}** | {mep} | "
            f"{v125s} | {v115s} | **{rs}** | {v125e} | {v115e} | **{re_}** | {c430} | {src} |\n")
    complete = [cid for cid in corners if by.get(cid, {}).get("t125") and by.get(cid, {}).get("t115")]

    # ---- points.md -------------------------------------------------------
    pmd = [
        "| source | leg | corner-id | N/bin | SFDR dB | THD dB | dist-only ENOB | composed ENOB | gmin failed | klt | runtime s | transient end | job id | log sha256 |\n",
        "|---|---|---|---|---:|---:|---:|---:|---|---|---:|---:|---|---|\n",
    ]
    for x in rows:
        ec = "n/a" if x["enob_composed"] is None else f"{x['enob_composed']:.3f}"
        te = "n/a" if x.get("transient_end_s") is None else f"{x['transient_end_s'] * 1e6:.1f} us"
        pmd.append(f"| {x['source']} | {x['leg']} | `{x['corner_id']}` | {x['n']}/{x['bin']} | {x['sfdr_db']:.2f} | {x['thd_db']:.2f} | "
                   f"{x['enob_distortion_only']:.3f} | {ec} | {'yes' if x['gmin_stepping_failed'] else 'no'} | {x['klt_status']} | "
                   f"{x['runtime_s'] or 0:.0f} | {te} | `{x['job_id']}` | `{x['log_sha256'][:12]}` |\n")

    # ---- summary ---------------------------------------------------------
    def worst(lst):
        return min(lst) if lst else (None, None)
    s125w, s115w = worst(summary["sfdr"][125]), worst(summary["sfdr"][115])
    e125w, e115w = worst(summary["enob"][125]), worst(summary["enob"][115])
    sminw, eminw = worst(summary["sfdr_min"]), worst(summary["enob_min"])
    out = []
    out.append(f"captures: {len(new)} new + {len(reused)} reused = {len(rows)} of 54; "
               f"corners with both tones: {len(complete)}/27; missing new captures: {len(missing)}")
    out.append(f"SFDR worst per tone: bin 125 {s125w[0] and f'{s125w[0]:.2f}'} dB `{s125w[1]}`; "
               f"bin 115 {s115w[0] and f'{s115w[0]:.2f}'} dB `{s115w[1]}`; "
               f"min over tone set {sminw[0] and f'{sminw[0]:.2f}'} dB `{sminw[1]}`")
    out.append(f"composed ENOB worst per tone: bin 125 {e125w[0] and f'{e125w[0]:.3f}'} `{e125w[1]}`; "
               f"bin 115 {e115w[0] and f'{e115w[0]:.3f}'} `{e115w[1]}`; "
               f"min over tone set {eminw[0] and f'{eminw[0]:.3f}'} `{eminw[1]}`")
    if spreads_sfdr:
        vals = [v for v, _ in spreads_sfdr]
        lo_c = min(spreads_sfdr, key=lambda t: t[0])[1]
        hi_c = max(spreads_sfdr, key=lambda t: t[0])[1]
        out.append(f"SFDR tone spread (115 - 125): min {min(vals):+.2f} (`{lo_c}`), max {max(vals):+.2f} (`{hi_c}`), "
                   f"mean {sum(vals) / len(vals):+.2f} dB over {len(vals)} corners; per-corner "
                   f"|spread| {min(abs(v) for v in vals):.2f} .. {max(abs(v) for v in vals):.2f} dB")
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
    metrics = (("SFDR", "sfdr_db", SFDR_ROW_DB, False, "{:.2f}", "dB"),
               ("ENOB", "enob_composed", ENOB_ROW_BITS, True, "{:.3f}", "b"))
    for label, fn in (("straddle reading", straddle), ("#943 resolution rule", verdict)):
        for metric, key, row_v, above, _, _ in metrics:
            vs = [fn(by[cid]["t125"][key], by[cid]["t115"][key], row_v, above) for cid in complete]
            out.append(f"verdicts, {metric} row, {label}: pass {vs.count('pass')}, fail {vs.count('fail')}, "
                       f"unresolved by capture {vs.count('unresolved by capture')} over {len(complete)} corners")
    for cid in GOVERNING_943:
        if cid not in complete:
            out.append(f"governing `{cid}`: incomplete")
            continue
        a, b = by[cid]["t125"], by[cid]["t115"]
        for metric, key, row_v, above, fmt, unit in metrics:
            lo, hi = min(a[key], b[key]), max(a[key], b[key])
            op = ">" if above else ">="
            out.append(f"governing `{cid}` {metric}: {fmt.format(a[key])} / {fmt.format(b[key])} -> min "
                       f"{fmt.format(lo)} {unit} vs {op} {row_v:g}: margin {lo - row_v:+.3f} {unit}, tone "
                       f"spread {hi - lo:.3f} {unit}: {verdict(a[key], b[key], row_v, above)}")
    out.append(f"governing corners under the rule: lowest min-over-tone-set SFDR `{sminw[1]}` "
               f"({sminw[0] and f'{sminw[0]:.2f}'} dB), lowest min-over-tone-set composed ENOB `{eminw[1]}` "
               f"({eminw[0] and f'{eminw[0]:.3f}'}); their verdicts are the resolved columns of the table")
    text = "\n".join(out) + "\n"

    # ---- write -----------------------------------------------------------
    # Everything above read and computed, and every refusal has been raised
    # by now. Only here is anything replaced: the accepted raw logs, then
    # the four outputs.
    for dst, data in logs:
        write_atomic(dst, data)
    for fname, body in (("baseline.md", "".join(lines)), ("points.md", "".join(pmd)),
                        ("points.json", json.dumps(rows, indent=1) + "\n"),
                        ("summary.txt", text)):
        write_atomic(DATA / fname, body.encode())
    print(text)
    if missing:
        print("missing:", missing)

    if store:
        return store_logs(rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
