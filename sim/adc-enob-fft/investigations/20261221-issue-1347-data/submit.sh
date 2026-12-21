#!/usr/bin/env bash
# Issue #1347: submit the 36 requests to the batch fleet, one job per corner.
#
# Each `klt sim --submit-only` prints its receipt (job_id, request_sha256,
# job_ceiling) on stdout; it is kept verbatim as jobs/<name>.submit.json. A
# request that already has a receipt with a job_id is skipped, so the script is
# safe to re-run for the ones a transient AWS/IMDS failure or a capacity
# refusal left behind (every attempt carries --wait-for-capacity 600).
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
mkdir -p "$JOBS"
failed="$WT/sim/.work/issue-1347/submit-failed-$$.txt"
: > "$failed"

has_job() { python3 -c "import json,sys; d=json.load(open(sys.argv[1])); sys.exit(0 if d.get('job_id') else 1)" "$1" 2>/dev/null; }
want() { [ $# -eq 0 ] && return 0; local n; for n in "$@"; do [ "$n" = "$NAM" ] && return 0; done; return 1; }
NAMES=("$@")
# Each attempt carries --wait-for-capacity 600, so one request can hold this
# loop for a while; the retries here are for the fleet's short AWS/IMDS/S3
# read failures, which a 15 s pause usually clears.
for sub in w150-t125 w150-t115 w175-t125 w175-t115; do
  for j in "$REQ/$sub"/*.json; do
    N="$(basename "$j" .json)"
    NAM="$N"; want "${NAMES[@]}" || continue
    R="$JOBS/$N.submit.json"
    if [ -s "$R" ] && has_job "$R"; then echo "skip $N (already submitted)"; continue; fi
    ok=0
    for i in 1 2 3 4 5 6 7 8; do
      klt sim "$j" --backend batch --submit-only --wait-for-capacity 600 --format json > /tmp/issue1347-submit-$$.json 2> /tmp/issue1347-submit-$$.err
      rc=$?
      if [ $rc -eq 0 ] && has_job /tmp/issue1347-submit-$$.json; then
        cp /tmp/issue1347-submit-$$.json "$R"
        # Record the body this receipt submitted; existing receipts' entries
        # are never rewritten.
        python3 - "$WT/sim/adc-enob-fft/investigations/20261221-issue-1347-data/bodies.json" "$N" "${j%.json}.spice" <<'PY'
import hashlib, json, pathlib, sys
p, name, body = pathlib.Path(sys.argv[1]), sys.argv[2], pathlib.Path(sys.argv[3])
d = json.loads(p.read_text())
d[name] = hashlib.sha256(body.read_bytes()).hexdigest()
p.write_text(json.dumps(d, indent=1, sort_keys=True) + "\n")
PY
        echo "$(date -u +%H:%M:%SZ) OK $N $(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['job_id'])" "$R")"
        ok=1; break
      fi
      echo "$(date -u +%H:%M:%SZ) FAIL($rc) $N: $(grep -o '"message": "[^"]*"' /tmp/issue1347-submit-$$.json /tmp/issue1347-submit-$$.err 2>/dev/null | head -1 | cut -c1-240)"
      sleep 15
    done
    [ $ok -eq 0 ] && echo "$N" >> "$failed"
  done
done
echo "receipts: $(ls "$JOBS"/*.submit.json 2>/dev/null | wc -l)  failed: $(wc -l < "$failed")"
cat "$failed"
