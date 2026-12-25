#!/usr/bin/env bash
# Issue #303 Stage D launch: plan §6.2 step 1 with its flags verbatim.
#
# Two single-unit jobs, never more than 2 in flight, --capacity-retries 0 and no
# --wait-for-capacity: plan §6.4 reports a fleet capacity refusal and never
# retries or waits on it. Run it at most once per approval; it refuses to start
# when an earlier run directory under this data directory already started one.
#
#   bash sim/sar-logic-timing-gates-bad/investigations/20261225-issue-303-stage-d-data/launch-stage-d.sh <run-dir>
#
# <run-dir> is created and receives launch-environment.txt, launch-started-at.txt,
# set.stdout.json, set.stderr.txt, set.exit.txt, launch-finished-at.txt, the member
# directories klt names after the request stems, and set-report.json. klt prints
# each job id to stderr as it launches; that line is the recovery handle.
#
# The launch needs a 0.10.x klt client (the runner image refuses another minor,
# exit 87) and PDK_ROOT at the pinned open_pdks tree: batch takes the client
# stamp from there, so the approved request files stay as committed.
#
# The committed netlist body includes
# /home/ubuntu/.volare/gf180mcuD/libs.tech/ngspice/design.ngspice, a store this
# host does not have. While klt runs, that one path is a symlink to the pinned
# tree's design.ngspice; it is removed on exit. klt ships the file with the job
# and rewrites the include to "design.ngspice", so the runner never needs the
# host path.
set -u

WT="$(cd "$(dirname "$0")/../../../.." && pwd)"
D="$WT/sim/sar-logic-timing-gates-bad/investigations/20261225-issue-303-stage-d-data"
PIN="$HOME/.ciel/ciel/gf180mcu/versions/f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"
VOL="/home/ubuntu/.volare"
DESIGN_SHA="7e222f050318388f37543a64fbd0be55cc15e4b93f57501a09f7c159c4c9e561"

[ $# -eq 1 ] || { echo "usage: $0 <run-dir>" >&2; exit 2; }
OUT="$1"
[ -e "$OUT" ] && { echo "$OUT already exists" >&2; exit 2; }
for f in "$D"/run-*/launch-started-at.txt; do
    [ -e "$f" ] || continue
    echo "a launch already started at $(cat "$f") ($f); plan section 6.4 allows no resubmission" >&2
    exit 2
done
mkdir -p "$OUT" || exit 2
OUT="$(cd "$OUT" && pwd)"

case "$(klt --version 2>/dev/null | awk '{print $2}')" in
    0.10.*) ;;
    *) echo "klt client is not 0.10.x: $(klt --version 2>&1)" >&2; exit 2 ;;
esac
[ "$(sha256sum "$PIN/gf180mcuD/libs.tech/ngspice/design.ngspice" | cut -d' ' -f1)" = "$DESIGN_SHA" ] \
    || { echo "pinned design.ngspice is not $DESIGN_SHA" >&2; exit 2; }

{
    echo "klt --version: $(klt --version 2>&1)"
    echo "launcher: $(git -C "$HOME/GitHub/2am" rev-parse HEAD) infra/aws/batch-fleet-provision.sh"
    echo "PDK_ROOT: $PIN"
    echo "netlist body sha256: $(sha256sum "$D/vdd2-3p63v.spice" | cut -d' ' -f1)"
    for arm in A-save-netlist B-save-all; do
        echo "$arm request sha256: $(sha256sum "$D/$arm.request.json" | cut -d' ' -f1)"
    done
} > "$OUT/launch-environment.txt"

export PDK_ROOT="$PIN"
created=0
if [ ! -e "$VOL/gf180mcuD" ]; then
    mkdir -p "$VOL" && ln -s "$PIN/gf180mcuD" "$VOL/gf180mcuD" && created=1
fi
cleanup() {
    [ "$created" = 1 ] || return 0
    [ -L "$VOL/gf180mcuD" ] && rm -f "$VOL/gf180mcuD"
    rmdir "$VOL" 2>/dev/null
}
trap cleanup EXIT

cd "$WT"
date -u +%Y-%m-%dT%H:%M:%SZ > "$OUT/launch-started-at.txt"
klt sim --batch-set "$D/A-save-netlist.request.json" "$D/B-save-all.request.json" \
        --max-in-flight 2 --capacity-retries 0 \
        --report-out "$OUT/set-report.json" -o "$OUT" --format json \
        > "$OUT/set.stdout.json" 2> "$OUT/set.stderr.txt"
rc=$?
echo "$rc" > "$OUT/set.exit.txt"
date -u +%Y-%m-%dT%H:%M:%SZ > "$OUT/launch-finished-at.txt"
exit "$rc"
