#!/usr/bin/env python3
"""Issue #1348: submit the 46 new per-corner requests to the batch fleet
(`submit`) and read their reports back (`collect`).

One request (one corner unit, N = 256) per job, timeout 3300 s, as #943:

  submit   klt sim <request> --backend batch --submit-only
            --wait-for-capacity 600 --format json
            The submit envelope (job_id, request_sha256, launched_at, and the
            digests of the body it submitted: body_sha256 and
            staged_netlist_sha256, taken at launch) is written to jobs/<name>.submit.json in
            one rename. A request that already has an envelope is never
            re-submitted; a submit the fleet refuses for capacity is reported
            and left without one, so re-running `submit` retries exactly
            those. An in-flight record (sim/.work/issue-1348/pending/) is
            written before klt is run, from a private snapshot of the request
            and body that is what gets hashed and submitted. A launch whose
            envelope could not be written is finished from that record by the
            next run, without a second launch. A record that names no job (the
            launch's outcome is unknown) or cannot be read stops the slot until
            it is reconciled by hand: look for the job (`klt sim --list-jobs`,
            out/<name>/batch-receipt.json); add its "job_id" to the record if
            it exists, delete the record if it does not. Overlapping runs in one
            checkout are serialised per
            request by a lock held from the envelope check to the write; `collect`
            takes the same lock to archive an interrupted job's envelope.
            A slot with a published point in points.json is never launched
            without its envelope: the published job id is reported, and the
            envelope has to be restored.
  collect  klt sim <request> --backend batch --attach <job_id>
            -o sim/.work/issue-1348/out/<name> --format json
            --attach waits for the job and never re-launches it. A job still
            running is skipped (so `collect` can be polled); a report already
            collected for the envelope's job is kept if its corner log is the
            published one (before publication: holds all 256 samples) and is
            attached again if not; one from any other job (an interrupted job's
            replacement) is moved aside and re-attached.

Nothing is ever run locally: both paths pass --backend batch explicitly.

Staging form. Every `klt sim` child here runs with PDK_ROOT removed from its
environment. klt then captures the body's design.ngspice include into the job
(`.include "design.ngspice"`, the pinned install's file) instead of leaving it
to the runner's $PDK_ROOT, and `--attach` re-derives the staged digest from the
environment at collection time -- so a collection with PDK_ROOT exported is
refused (`batch_netlist_digest_mismatch`). All 27 jobs of the first step were
submitted in this form (their runner-reported digests say so), and the grid
keeps one form so that every capture's closure reads alike.
"""
from __future__ import annotations

import concurrent.futures
import contextlib
import fcntl
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys
import time

DATA = pathlib.Path(__file__).resolve().parent
SIM = DATA.parents[2]
WORK = SIM / ".work" / "issue-1348"
REQ = WORK / "req"
OUT = WORK / "out"
JOBS = DATA / "jobs"
PUBLISHED = DATA / "points.json"
PEND = WORK / "pending"
STALE = WORK / "stale"
sys.path.insert(0, str(SIM / "adc-enob-fft" / "testbench"))
import analyze_fft as af  # noqa: E402

N = 256
#: klt's error codes for a launch the fleet refused: no job is running.
REFUSED_LAUNCH = re.compile(r'"code"\s*:\s*"batch_(no_capacity|concurrency_cap)"')
CAPACITY_WAIT_S = 600
POLL_TIMEOUT_S = 3300
SUBMIT_WORKERS = 3
VCPU_PER_JOB = 16
MAX_WAVE = 8

LEGS = {"c1": "t125", "t115": "t115"}
PDK_INCLUDE = re.compile(r'^\.include ".*?/libs\.tech/ngspice/design\.ngspice"$', re.M)
STAGED_INCLUDE = '.include "design.ngspice"'


def captures():
    return json.loads((DATA / "captures.json").read_text())["captures"]


def new_captures():
    return [c for c in captures() if not c["governing"]]


def leg_dir(name: str) -> pathlib.Path:
    return REQ / LEGS[name.split("-")[0]]


def klt_env() -> dict[str, str]:
    """This process's environment without PDK_ROOT (see "Staging form")."""
    return {k: v for k, v in os.environ.items() if k != "PDK_ROOT"}


def body_digests(req: pathlib.Path) -> tuple[str, str]:
    """`(body_sha256, staged_netlist_sha256)` of the body beside `req`: the
    file as the harness composed it, and as klt stages it (the design.ngspice
    include line replaced by the captured name), which is the digest the
    runner reports first in its netlist closure."""
    body = req.with_suffix(".spice").read_text()
    staged, n = PDK_INCLUDE.subn(STAGED_INCLUDE, body)
    if n != 1:
        raise SystemExit(f"{req.name}: expected one PDK include line in the body, found {n}")
    return (hashlib.sha256(body.encode()).hexdigest(),
            hashlib.sha256(staged.encode()).hexdigest())


def _job_id(path: pathlib.Path) -> str | None:
    """The job a receipt or pending record names; None when it names none or
    cannot be read."""
    try:
        record = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    job = record.get("job_id") if isinstance(record, dict) else None
    return job if isinstance(job, str) and job else None


def published_point(name: str) -> dict | None:
    """The points.json row publishing new capture `name`, or None. A file that
    cannot be read raises: it cannot be taken to publish nothing."""
    if not PUBLISHED.exists():
        return None
    slot = next(((c["leg"], c["corner_id"]) for c in new_captures() if c["name"] == name), None)
    return next((r for r in json.loads(PUBLISHED.read_text())
                 if r.get("source") == "new" and (r["leg"], r["corner_id"]) == slot), None)


def _restore_receipt(name: str, row: dict) -> str:
    return (f"RECEIPT MISSING: points.json publishes this capture as job {row.get('job_id')}; "
            f"restore {JOBS / f'{name}.submit.json'}; not launching")


@contextlib.contextmanager
def _slot_lock(name: str):
    """Exclusive per-request lock, shared by `submit` and `collect`: whoever
    holds it is the only one changing the slot's envelope."""
    PEND.mkdir(parents=True, exist_ok=True)
    with open(PEND / f"{name}.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def _write_envelope(name: str, record: dict) -> None:
    """jobs/<name>.submit.json = klt's receipt + the submitted digests, in one
    rename, so the envelope never names a job without its body's identity."""
    envp = JOBS / f"{name}.submit.json"
    tmp = envp.with_name(envp.name + ".tmp")
    tmp.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
    os.replace(tmp, envp)


def _write_pending(path: pathlib.Path, record: dict) -> None:
    """One rename, so a failed write leaves the earlier record whole."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(record))
    os.replace(tmp, path)


def _finish(name: str, payload_path: pathlib.Path) -> tuple[str, str, str]:
    """Record a launched job from the pending record on `payload_path`: klt's
    receipt and the digests taken at launch. The body file is not read again --
    it may have been regenerated since, and would not be what was submitted."""
    payload = json.loads(payload_path.read_text())
    payload.pop("state", None)
    # A record without the launch-time digest (written by earlier tooling)
    # stays unknown: an explicit null, which collate.py does not fill from the
    # body ledger.
    payload.setdefault("body_sha256", None)
    try:
        _write_envelope(name, payload)
    except OSError as exc:
        return (name, payload["job_id"],
                f"LAUNCHED {payload['job_id']} but its envelope was not written ({exc}); "
                f"receipt kept in {payload_path}, re-run `submit` to record it")
    payload_path.unlink()
    return name, payload["job_id"], f"launched {payload.get('launched_at')}"


def _submit_one(c: dict) -> tuple[str, str | None, str]:
    """`(name, job_id | None, message)` for one request's --submit-only."""
    name = c["name"]
    # One run per slot from the envelope check to the envelope write: an
    # overlapping run waits here, then finds the envelope.
    with _slot_lock(name):
        envp = JOBS / f"{name}.submit.json"
        if envp.exists():
            job_id = _job_id(envp)
            return name, job_id, ("already submitted" if job_id else
                                  f"UNUSABLE RECEIPT: {envp} names no job or cannot be read")
        pend = PEND / f"{name}.json"
        row = published_point(name)
        # A published capture is never launched again. Only the pending record
        # of that very job may still be turned back into its envelope.
        if row is not None and not (pend.exists() and _job_id(pend) == row.get("job_id")):
            return name, None, _restore_receipt(name, row)
        if pend.exists():
            # An earlier run got as far as launching.
            if _job_id(pend):
                return _finish(name, pend)
            return name, None, (f"IN DOUBT: {pend} names no job or cannot be read, so the slot "
                                "may already be launched; not launching (see \"submit\" above)")
        src = leg_dir(name) / f"{name}.json"
        # The builder may rewrite req/ at any time: hash and submit a private copy.
        snap = PEND / f"{name}.snapshot"
        snap.mkdir(exist_ok=True)
        req = snap / src.name
        for path in (src, src.with_suffix(".spice")):
            (snap / path.name).write_bytes(path.read_bytes())
        # -o gives each submit its own output-directory lock (klt refuses a second
        # run in the same .klt/sim) and is where --attach later collects.
        cmd = ["klt", "sim", str(req), "--backend", "batch", "--submit-only",
               "-o", str(OUT / name),
               "--wait-for-capacity", str(CAPACITY_WAIT_S), "--format", "json"]
        # The identity of what is about to be submitted, on disk before the launch:
        # if it cannot be written, nothing is launched.
        body_sha, staged_sha = body_digests(req)
        digests = {"body_sha256": body_sha, "staged_netlist_sha256": staged_sha}
        _write_pending(pend, {"state": "launching", **digests})
        t0 = time.time()
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, check=False, env=klt_env())
        except OSError:
            pend.unlink()  # klt never started
            raise
        try:
            payload = json.loads(proc.stdout) if proc.stdout.strip() else None
        except json.JSONDecodeError:
            payload = None
        dt = time.time() - t0
        if isinstance(payload, dict) and payload.get("job_id"):
            # A job exists, whatever the exit code: it is never launched again.
            job_id = payload["job_id"]
            try:
                _write_pending(pend, {**payload, **digests})
            except OSError as exc:
                return (name, job_id,
                        f"LAUNCHED {job_id} but it could not be recorded ({exc}); add "
                        f"\"job_id\": \"{job_id}\" to {pend}, then re-run `submit`")
            return _finish(name, pend)
        tail = (proc.stderr or proc.stdout or "").strip()[-600:]
        if REFUSED_LAUNCH.search(proc.stderr or ""):
            pend.unlink()
            return name, None, f"SUBMIT REFUSED exit={proc.returncode} ({dt:.0f}s)\n{tail}"
        return name, None, (f"IN DOUBT exit={proc.returncode} ({dt:.0f}s): no job id and no capacity "
                            f"refusal; {pend} is kept and the slot is not launched again\n{tail}")


PROC_RANK = {"ss": 0, "ff": 1, "tt": 2}
TEMP_RANK = {-40: 0, 125: 1, 27: 2}


def priority(c: dict):
    """Submission order when the fleet admits only a few at a time: the 2.97 V
    set first (the low-supply grid #1347/#867/#886 compare against), then
    3.30 V, then 3.63 V; ss and ff before tt; -40 and 125 C before 27 C; and
    both tones of a corner before the next corner, so the table completes row
    by row instead of scattering single-tone cells."""
    supply = {2.97: 0, 3.30: 1, 3.63: 2}[c["supply_v"]]
    return (supply, PROC_RANK[c["proc"]], TEMP_RANK[c["temp_c"]], c["bin"])


def submit(limit: int | None = None) -> int:
    """Submit every new request that has no envelope, three clients at a time.

    Each --submit-only is an S3 upload plus a launch request (no local
    simulation); three concurrent clients keep the fleet fed without crowding
    the shared host. A request the fleet refuses for capacity is reported
    with klt's message and left without an envelope for the next pass.
    ``limit`` caps how many this pass submits, so a wave can be sized to the
    fleet's free vCPU budget instead of parking requests in a capacity wait.
    Requests are taken in :func:`priority` order.
    """
    JOBS.mkdir(exist_ok=True)
    todo = [c for c in new_captures()
            if not (JOBS / f"{c['name']}.submit.json").exists()]
    todo.sort(key=priority)
    # Published slots without an envelope take no place in the wave.
    lost = {c["name"]: row for c in todo
            if (row := published_point(c["name"])) is not None
            and not (PEND / f"{c['name']}.json").exists()}
    for name, row in lost.items():
        print(f"{name}: {_restore_receipt(name, row)}")
    todo = [c for c in todo if c["name"] not in lost]
    if limit is not None:
        todo = todo[:limit]
    refused, unrecorded = [], []
    with concurrent.futures.ThreadPoolExecutor(max_workers=SUBMIT_WORKERS) as pool:
        for name, job_id, msg in pool.map(_submit_one, todo):
            print(f"{name}: {job_id or msg}")
            if job_id is None and msg != "already submitted":
                refused.append(name)
            elif job_id is not None and msg.startswith("LAUNCHED"):
                unrecorded.append(name)
    print(f"submitted {len(todo) - len(refused) - len(unrecorded)}, refused {len(refused)}: {refused}"
          f"; launched but unrecorded {len(unrecorded)}: {unrecorded}")
    return 0 if not (refused or unrecorded or lost) else 1


def job_status(name: str, job_id: str) -> dict | None:
    req = leg_dir(name) / f"{name}.json"
    proc = subprocess.run(
        ["klt", "sim", "--job-status", job_id, "--format", "json", str(req)],
        capture_output=True, text=True, check=False, env=klt_env())
    try:
        return json.loads(proc.stdout) if proc.stdout.strip() else None
    except json.JSONDecodeError:
        return None


def _cached_report_job(name: str) -> str | None:
    """The job a collected report belongs to, or None when there is none."""
    try:
        return json.loads((OUT / name / "report.json").read_text())["environment"]["remote"]["job_id"]
    except (OSError, KeyError, ValueError):
        return None


def _corner_log(c: dict) -> pathlib.Path:
    """The capture's one corner log in its attach tree."""
    temp = c["temp_c"]
    return (OUT / c["name"] / f"{c['proc']}_novdd_{'n' if temp < 0 else ''}{abs(temp)}C"
            / "ngspice.log")


def _collected(c: dict, job_id: str) -> bool:
    """The attach tree holds `job_id`'s report and a usable corner log: the
    published bytes when `job_id` is published, else all N samples."""
    if _cached_report_job(c["name"]) != job_id:
        return False
    try:
        data = _corner_log(c).read_bytes()
    except OSError:
        return False
    row = published_point(c["name"])
    if row is not None and row.get("job_id") == job_id:
        return hashlib.sha256(data).hexdigest() == row.get("log_sha256")
    try:
        af.extract_codes(data.decode(), N)
    except ValueError:
        return False
    return True


def collect() -> int:
    pending, done = [], 0
    for c in new_captures():
        name = c["name"]
        envp = JOBS / f"{name}.submit.json"
        with _slot_lock(name):
            if not envp.exists():
                row = published_point(name)
                pending.append((name, "not-submitted" if row is None else
                                _restore_receipt(name, row)))
                continue
            job_id = _job_id(envp)
            if job_id is None:
                pending.append((name, f"unusable receipt {envp}: it names no job or cannot be read"))
                continue
            if _collected(c, job_id):
                done += 1
                continue
            cached = _cached_report_job(name)
            if cached not in (None, job_id):
                # A report of another job (this request's interrupted predecessor):
                # keep it beside the tree and attach the envelope's job.
                STALE.mkdir(parents=True, exist_ok=True)
                aside = STALE / f"{name}-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}"
                (OUT / name).rename(aside)
                print(f"{name}: cached report is job {cached}, envelope is {job_id} -> moved to {aside}")
        st = job_status(name, job_id)
        state = (st or {}).get("state") or (st or {}).get("status") or "unknown"
        if state == "interrupted":
            # Spot reclaimed the instance mid-run: klt does not re-launch a
            # job, so the request is submitted again as a new job. The old
            # envelope is kept beside the new one for the record.
            with _slot_lock(name):
                # The poll ran unlocked: an overlapping run may already have
                # archived this job's envelope and launched its replacement.
                if _job_id(envp) != job_id:
                    pending.append((name, "receipt-changed"))
                    continue
                envp.rename(JOBS / f"{name}.submit.interrupted-{job_id}.json")
            print(f"{name}: {job_id} interrupted by Spot -> envelope archived, will re-submit")
            pending.append((name, "interrupted"))
            continue
        if state not in ("succeeded", "failed", "error", "cancelled", "timeout"):
            pending.append((name, state))
            continue
        req = leg_dir(name) / f"{name}.json"
        cmd = ["klt", "sim", str(req), "--backend", "batch", "--attach", job_id,
               "-o", str(OUT / name), "--format", "json"]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False, env=klt_env())
        ok = _collected(c, job_id)
        print(f"{name}: {job_id} {state} -> attach {'ok' if ok else 'INCOMPLETE (report or log missing or invalid)'} "
              f"(exit {proc.returncode})")
        if ok:
            done += 1
        else:
            print((proc.stderr or proc.stdout or "").strip()[-600:])
            pending.append((name, f"attach-failed:{state}"))
    print(f"collected {done}/{len(new_captures())}; pending {len(pending)}")
    for name, why in pending:
        if why not in ("not-submitted", "running", "pending"):
            print(f"  {name}: {why}")
    return 0 if not pending else 1


def fleet_headroom_vcpu() -> int | None:
    proc = subprocess.run(["klt", "sim", "--list-jobs", "--format", "json"],
                          capture_output=True, text=True, check=False, env=klt_env())
    try:
        return int(json.loads(proc.stdout)["fleet"]["vcpu_headroom"])
    except (ValueError, KeyError, TypeError):
        return None


def cycle() -> int:
    """One poll pass: collect what finished, then submit only what the fleet
    can plausibly admit (its reported free vCPU budget, 16 vCPU per job).

    The fleet is shared and vCPU-budgeted; a submit the budget cannot admit
    parks in --wait-for-capacity for its whole budget and then fails. With
    headroom the wave is sized to it; at zero headroom SUBMIT_WORKERS clients
    still wait, because a slot frees only when another sweep's job ends and
    the wait is what catches it.
    """
    collect()
    headroom = fleet_headroom_vcpu()
    n = SUBMIT_WORKERS if headroom is None else min(MAX_WAVE, max(SUBMIT_WORKERS, headroom // VCPU_PER_JOB))
    print(f"fleet vcpu_headroom={headroom} -> submitting {n}")
    if n > 0:
        submit(n)
    return 0


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1] not in ("submit", "collect", "cycle"):
        print(__doc__)
        return 2
    if sys.argv[1] == "submit":
        limit = int(sys.argv[2]) if len(sys.argv) > 2 else None
        return submit(limit)
    if sys.argv[1] == "cycle":
        return cycle()
    return collect()


if __name__ == "__main__":
    raise SystemExit(main())
