#!/usr/bin/env python3
"""Issue #1348: submit the 46 new per-corner requests to the batch fleet
(`submit`) and read their reports back (`collect`).

One request (one corner unit, N = 256) per job, timeout 3300 s, as #943:

  submit   klt sim <request> --backend batch --submit-only
           --wait-for-capacity 600 --format json
           The submit envelope (job_id, request_sha256, launched_at) is
           written to jobs/<name>.submit.json. A request that already has
           an envelope is never re-submitted; a submit the fleet refuses for
           capacity is reported and left without one, so re-running `submit`
           retries exactly those.
  collect  klt sim <request> --backend batch --attach <job_id>
           -o sim/.work/issue-1348/out/<name> --format json
           --attach waits for the job and never re-launches it. A job still
           running is skipped (so `collect` can be polled); a job whose
           report.json already exists is not re-attached.

Nothing is ever run locally: both paths pass --backend batch explicitly.
"""
import concurrent.futures
import json
import pathlib
import subprocess
import sys
import time

DATA = pathlib.Path(__file__).resolve().parent
SIM = DATA.parents[2]
WORK = SIM / ".work" / "issue-1348"
REQ = WORK / "req"
OUT = WORK / "out"
JOBS = DATA / "jobs"
CAPACITY_WAIT_S = 600
POLL_TIMEOUT_S = 3300
SUBMIT_WORKERS = 3

LEGS = {"c1": "t125", "t115": "t115"}


def captures():
    return json.loads((DATA / "captures.json").read_text())["captures"]


def new_captures():
    return [c for c in captures() if not c["governing"]]


def leg_dir(name: str) -> pathlib.Path:
    return REQ / LEGS[name.split("-")[0]]


def _submit_one(c: dict) -> tuple[str, str | None, str]:
    """`(name, job_id | None, message)` for one request's --submit-only."""
    name = c["name"]
    env = JOBS / f"{name}.submit.json"
    if env.exists():
        return name, json.loads(env.read_text()).get("job_id"), "already submitted"
    req = leg_dir(name) / f"{name}.json"
    # -o gives each submit its own output-directory lock (klt refuses a second
    # run in the same .klt/sim) and is where --attach later collects.
    cmd = ["klt", "sim", str(req), "--backend", "batch", "--submit-only",
           "-o", str(OUT / name),
           "--wait-for-capacity", str(CAPACITY_WAIT_S), "--format", "json"]
    t0 = time.time()
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    try:
        payload = json.loads(proc.stdout) if proc.stdout.strip() else None
    except json.JSONDecodeError:
        payload = None
    dt = time.time() - t0
    if proc.returncode == 0 and isinstance(payload, dict) and payload.get("job_id"):
        env.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
        return name, payload["job_id"], f"launched {payload.get('launched_at')} ({dt:.0f}s)"
    tail = (proc.stderr or proc.stdout or "").strip()[-600:]
    return name, None, f"SUBMIT REFUSED exit={proc.returncode} ({dt:.0f}s)\n{tail}"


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
    """Submit every new request that has no envelope, three at a time.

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
    if limit is not None:
        todo = todo[:limit]
    refused = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=SUBMIT_WORKERS) as pool:
        for name, job_id, msg in pool.map(_submit_one, todo):
            print(f"{name}: {job_id or msg}")
            if job_id is None and msg != "already submitted":
                refused.append(name)
    print(f"submitted {len(todo) - len(refused)}, refused {len(refused)}: {refused}")
    return 0 if not refused else 1


def job_status(name: str, job_id: str) -> dict | None:
    req = leg_dir(name) / f"{name}.json"
    proc = subprocess.run(
        ["klt", "sim", "--job-status", job_id, "--format", "json", str(req)],
        capture_output=True, text=True, check=False)
    try:
        return json.loads(proc.stdout) if proc.stdout.strip() else None
    except json.JSONDecodeError:
        return None


def collect() -> int:
    pending = []
    for c in new_captures():
        name = c["name"]
        env = JOBS / f"{name}.submit.json"
        if not env.exists():
            pending.append((name, "not-submitted"))
            continue
        if (OUT / name / "report.json").exists():
            continue
        job_id = json.loads(env.read_text())["job_id"]
        st = job_status(name, job_id)
        state = (st or {}).get("state") or (st or {}).get("status") or "unknown"
        if state == "interrupted":
            # Spot reclaimed the instance mid-run: klt does not re-launch a
            # job, so the request is submitted again as a new job. The old
            # envelope is kept beside the new one for the record.
            env.rename(JOBS / f"{name}.submit.interrupted-{job_id}.json")
            print(f"{name}: {job_id} interrupted by Spot -> envelope archived, will re-submit")
            pending.append((name, "interrupted"))
            continue
        if state not in ("succeeded", "failed", "error", "cancelled", "timeout"):
            pending.append((name, state))
            continue
        req = leg_dir(name) / f"{name}.json"
        cmd = ["klt", "sim", str(req), "--backend", "batch", "--attach", job_id,
               "-o", str(OUT / name), "--format", "json"]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        ok = (OUT / name / "report.json").exists()
        print(f"{name}: {job_id} {state} -> attach {'ok' if ok else 'NO REPORT'} "
              f"(exit {proc.returncode})")
        if not ok:
            print((proc.stderr or proc.stdout or "").strip()[-600:])
            pending.append((name, f"attach-failed:{state}"))
    done = sum(1 for c in new_captures() if (OUT / c["name"] / "report.json").exists())
    print(f"collected {done}/{len(new_captures())}; pending {len(pending)}")
    for name, why in pending:
        if why not in ("not-submitted", "running", "pending"):
            print(f"  {name}: {why}")
    return 0 if not pending else 1


def fleet_headroom_vcpu() -> int | None:
    proc = subprocess.run(["klt", "sim", "--list-jobs", "--format", "json"],
                          capture_output=True, text=True, check=False)
    try:
        return int(json.loads(proc.stdout)["fleet"]["vcpu_headroom"])
    except (ValueError, KeyError, TypeError):
        return None


def cycle() -> int:
    """One poll pass: collect what finished, then submit only what the fleet
    can admit right now (its reported free vCPU budget, 16 vCPU per job).

    The fleet is shared and vCPU-budgeted; a submit the budget cannot admit
    parks in --wait-for-capacity for its whole budget and then fails, so the
    wave is sized from the fleet's own headroom instead of submitted blind.
    """
    collect()
    headroom = fleet_headroom_vcpu()
    n = 0 if headroom is None else min(SUBMIT_WORKERS, headroom // 16)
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
