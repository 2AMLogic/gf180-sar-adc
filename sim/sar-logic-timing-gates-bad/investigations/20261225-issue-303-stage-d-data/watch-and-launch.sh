#!/usr/bin/env bash
# Issue #303 Stage D: poll the fleet read-only and run launch-stage-d.sh ONCE,
# when the launcher's `admission` preview has room for both single-unit jobs.
# It submits nothing itself and never retries: after the launch it exits with
# the launch script's status, whatever that is (plan section 6.4).
#
#   bash watch-and-launch.sh <give-up-epoch-seconds> <readings-file>
#
# Exit 75 when no reading had room before the give-up time (nothing submitted),
# 3 when the sim image is no longer the one the receipts name.
set -u
D="$(cd "$(dirname "$0")" && pwd)"
AMZ="${TWOAM_CHECKOUT:-$HOME/GitHub/2am}"
[ "$#" = 2 ] || { echo "usage: $0 <give-up-epoch-seconds> <readings-file>" >&2; exit 2; }
give_up="$1"
log="$(realpath -m -- "$2")"
cd "$D" || exit 2

while [ "$(date +%s)" -lt "$give_up" ]; do
    reading="$(timeout 180 "$AMZ/infra/aws/batch-fleet-provision.sh" admission \
        --capacity spot --instances 1 --profile batch-runner-submit 2>/dev/null)"
    line="$(printf '%s' "$reading" | jq -r '
        (.bounds | map({(.name): .}) | add) as $b
        | "\(.observed_at) \(.status) inst_left=\($b.instance_cap.left) vcpu_left=\($b.shared_vcpu_budget.left)"' 2>/dev/null)"
    echo "${line:-$(date -u +%Y-%m-%dT%H:%M:%SZ) unreadable}" >> "$log"
    # Room for BOTH jobs: 2 instances and 2 x 32 vCPU.
    if printf '%s' "$reading" | jq -e '
        (.bounds | map({(.name): .}) | add) as $b
        | .status == "admitted" and $b.instance_cap.left >= 2
          and $b.shared_vcpu_budget.left >= 64' >/dev/null 2>&1; then
        ts="$(date -u +%Y%m%dT%H%M%SZ)"
        bash prelaunch-recheck.sh "runner-image-recheck-$ts.json" >> "$log" 2>&1
        rc=$?
        if [ "$rc" = 3 ]; then exit 3; fi
        if [ "$rc" = 0 ]; then
            printf '%s\n' "$reading" > "admission-at-launch-$ts.json"
            echo "$ts launching into run-$ts" >> "$log"
            # Its own session, so it outlives this watcher if the caller is stopped.
            setsid -w bash launch-stage-d.sh "run-$ts"
            rc=$?
            echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) launch script exit $rc (run-$ts)" >> "$log"
            exit "$rc"
        fi
    fi
    sleep 20
done
echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) gave up: no reading had room for both jobs; nothing submitted" >> "$log"
exit 75
