#!/usr/bin/env bash
# Issue #1347: submit the 36 requests to the batch fleet, one job per corner.
#
# Each `klt sim --submit-only` prints its receipt (job_id, request_sha256,
# job_ceiling) on stdout. jobs/<name>.submit.json is that receipt plus
# `body_sha256`, the digest of the body it submitted, written in one rename. A
# request that already has a receipt with a job_id is skipped, so the script is
# safe to re-run for the ones a transient AWS/IMDS failure or a capacity
# refusal left behind (every attempt carries --wait-for-capacity 600).
#
# klt's output and the body digest stay in sim/.work/issue-1347/pending/ until
# the receipt is written. If that write fails, the script exits non-zero and a
# re-run finishes the record from there without launching a second job.
# Overlapping runs in one checkout are serialized per request by a lock.
#
# Run from the repo root after setup_variants.py and build_requests.py:
#   export PDK_ROOT=<pdk root with gf180mcuD at the pinned open_pdks commit>
#   bash sim/adc-enob-fft/investigations/20261221-issue-1347-data/submit.sh [<name> ...]
#
# With names, only those requests are tried (e.g. the ones a previous pass
# left in its failed list).
set -u
WT="$(cd "$(dirname "$0")/../../../.." && pwd)"
REQ="$WT/sim/.work/issue-1347/req"
JOBS="$WT/sim/adc-enob-fft/investigations/20261221-issue-1347-data/jobs"
PEND="$WT/sim/.work/issue-1347/pending"
mkdir -p "$JOBS" "$PEND"
failed="$WT/sim/.work/issue-1347/submit-failed-$$.txt"
: > "$failed"

has_job() { python3 -c "import json,sys; d=json.load(open(sys.argv[1])); sys.exit(0 if d.get('job_id') else 1)" "$1" 2>/dev/null; }
want() { [ $# -eq 0 ] && return 0; local n; for n in "$@"; do [ "$n" = "$NAM" ] && return 0; done; return 1; }
NAMES=("$@")
# Receipt + submitted-body digest -> jobs/<name>.submit.json, atomically.
record() {
  python3 - "$PEND/$1.json" "$PEND/$1.body_sha256" "$JOBS/$1.submit.json" <<'PY' || return 1
import json, os, pathlib, sys
out, body, receipt = map(pathlib.Path, sys.argv[1:])
d = json.loads(out.read_text())
d["body_sha256"] = body.read_text().strip()
tmp = receipt.with_name(receipt.name + ".tmp")
tmp.write_text(json.dumps(d, indent=2) + "\n")
os.replace(tmp, receipt)
PY
  rm -f "$PEND/$1.json" "$PEND/$1.body_sha256" "$PEND/$1.err"
}
finish() {
  if record "$1"; then
    echo "$(date -u +%H:%M:%SZ) OK $1 $(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['job_id'])" "$JOBS/$1.submit.json")"
  else
    echo "$(date -u +%H:%M:%SZ) FAIL $1: job launched but its receipt was not written; kept in $PEND/$1.json, re-run to record it"
    echo "$1" >> "$failed"
  fi
}
# Each attempt carries --wait-for-capacity 600, so one request can hold this
# loop for a while; the retries here are for the fleet's short AWS/IMDS/S3
# read failures, which a 15 s pause usually clears.
for sub in w150-t125 w150-t115 w175-t125 w175-t115; do
  for j in "$REQ/$sub"/*.json; do
    [ -e "$j" ] || continue
    N="$(basename "$j" .json)"
    NAM="$N"; want "${NAMES[@]}" || continue
    R="$JOBS/$N.submit.json"
    # One run per slot from the receipt check to the receipt write: an
    # overlapping run waits here, then finds the receipt. The lock belongs to
    # fd 9, so it outlasts this python and is freed when the run moves on.
    if ! { exec 9>"$PEND/$N.lock" && python3 -c "import fcntl; fcntl.flock(9, fcntl.LOCK_EX)"; }; then
      echo "$(date -u +%H:%M:%SZ) FAIL $N: could not lock the slot"; echo "$N" >> "$failed"; continue
    fi
    if [ -s "$R" ] && has_job "$R"; then echo "skip $N (already submitted)"; continue; fi
    # Launched by an earlier run that could not write the receipt.
    if has_job "$PEND/$N.json"; then finish "$N"; continue; fi
    ok=0
    for i in 1 2 3 4 5 6 7 8; do
      # Before the launch, so a job never exists without its body's digest.
      if ! python3 -c "import hashlib,pathlib,sys; print(hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest())" \
           "${j%.json}.spice" > "$PEND/$N.body_sha256"; then break; fi
      klt sim "$j" --backend batch --submit-only --wait-for-capacity 600 --format json > "$PEND/$N.json" 2> "$PEND/$N.err"
      rc=$?
      # A job_id means a job exists, whatever the exit code: never relaunch it.
      if has_job "$PEND/$N.json"; then finish "$N"; ok=1; break; fi
      echo "$(date -u +%H:%M:%SZ) FAIL($rc) $N: $(grep -o '"message": "[^"]*"' "$PEND/$N.json" "$PEND/$N.err" 2>/dev/null | head -1 | cut -c1-240)"
      sleep "${SUBMIT_RETRY_SLEEP_S:-15}"
    done
    [ $ok -eq 0 ] && echo "$N" >> "$failed"
  done
done
echo "receipts: $(ls "$JOBS"/*.submit.json 2>/dev/null | wc -l)  failed: $(wc -l < "$failed")"
cat "$failed"
[ ! -s "$failed" ]
