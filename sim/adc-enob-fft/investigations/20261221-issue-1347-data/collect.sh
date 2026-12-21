#!/usr/bin/env bash
# Issue #1347: collect every submitted job whose fleet state is terminal.
#
# For each jobs/<name>.submit.json: read the job state with --job-status; a
# terminal job (completed / failed) that has no report yet is attached into
# sim/.work/issue-1347/out/<name>/ (klt's exit 4 is the known `error` rollup
# of the decerr_* expr gap on the 0.9.0/0.10.0 runner -- the report is still
# complete); a job still running or interrupted is listed and left alone.
# Safe to re-run; a cached report of the receipt's job is kept, one from any
# other job (the receipt was replaced) is moved aside and the new job attached.
#
# Export PDK_ROOT: klt then stages the PDK include as $PDK_ROOT/..., so a host
# with the PDK somewhere else can attach, and inputs that really differ from
# the submitted ones are refused as `batch_netlist_digest_mismatch`. (The first
# job of this record was submitted before PDK_ROOT was exported -- attach it
# with PDK_ROOT unset, on the same PDK path, see the record.)
#
#   export PDK_ROOT=<pdk root with gf180mcuD at the pinned open_pdks commit>
#   bash sim/adc-enob-fft/investigations/20261221-issue-1347-data/collect.sh
set -u
WT="$(cd "$(dirname "$0")/../../../.." && pwd)"
REQ="$WT/sim/.work/issue-1347/req"
OUT="$WT/sim/.work/issue-1347/out"
JOBS="$WT/sim/adc-enob-fft/investigations/20261221-issue-1347-data/jobs"
mkdir -p "$OUT"

for R in "$JOBS"/*.submit.json; do
  N="$(basename "$R" .submit.json)"
  sub="$(echo "$N" | cut -d- -f1,2)"
  J="$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['job_id'])" "$R")"
  if [ -s "$OUT/$N/report.json" ]; then
    CACHED="$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['environment']['remote']['job_id'])" "$OUT/$N/report.json" 2>/dev/null)"
    if [ "$CACHED" = "$J" ]; then echo "$N: collected"; continue; fi
    STALE="$WT/sim/.work/issue-1347/stale/$N-$(date -u +%Y%m%dT%H%M%SZ)"
    mkdir -p "$(dirname "$STALE")"
    mv "$OUT/$N" "$STALE" || continue
    echo "$N: cached report is job ${CACHED:-unknown}, receipt is $J -- moved to $STALE"
  fi
  STATE="$(timeout 120 klt sim --job-status "$J" --format json 2>/dev/null \
           | python3 -c "import json,sys; d=json.load(sys.stdin); print(d.get('state','?'), d.get('terminal'))" 2>/dev/null)"
  case "$STATE" in
    *True*)
      klt sim "$REQ/$sub/$N.json" --backend batch --attach "$J" -o "$OUT/$N" --format json \
        > "$OUT/$N.attach.json" 2> "$OUT/$N.attach.err"
      rc=$?
      if [ -s "$OUT/$N/report.json" ]; then echo "$N: attached ($J, exit $rc)";
      else echo "$N: attach FAILED ($J, exit $rc): $(grep -o '"message": "[^"]*"' "$OUT/$N.attach.json" "$OUT/$N.attach.err" 2>/dev/null | head -1 | cut -c1-200)"; fi
      ;;
    *) echo "$N: $J $STATE" ;;
  esac
done
echo "reports: $(ls "$OUT"/*/report.json 2>/dev/null | wc -l) of $(ls "$JOBS"/*.submit.json | wc -l) submitted"
