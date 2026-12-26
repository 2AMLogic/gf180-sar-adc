#!/usr/bin/env bash
# Issue #303 Stage D launch: plan §6.2 step 1 with its flags verbatim.
#
# Two single-unit jobs, never more than 2 in flight, --capacity-retries 0 and no
# --wait-for-capacity: plan §6.4 reports a fleet capacity refusal and never
# retries or waits on it. Run it at most once per approval; it refuses to start
# when an earlier run directory under this data directory already started one, or
# when another launch on this host holds the claim file.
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
# /home/ubuntu/.volare/gf180mcuD/libs.tech/ngspice/design.ngspice. klt's stager
# copies the file at that path on THIS host into the job and rewrites the
# include to "design.ngspice", so what the runner reads is what this host has
# there, whatever PDK_ROOT says. Three cases:
#   the path is absent            the link is created to the pinned tree for the
#                                  run and removed on exit;
#   it holds the pinned file      nothing is changed;
#   it holds any other file       the launch refuses. That is a worker with a
#                                  legacy ~/.volare (an older open_pdks tree).
#                                  The script does not repoint the link: every
#                                  other job on the host reads through it.
#                                  Launch from another worker.
# In every case the sha256 of the file at that path is checked against the
# pinned one before anything is submitted, and written to launch-environment.txt.
#
# The attempt is claimed by creating $HOME/.gf180-sar-adc-303-stage-d.claim
# atomically, before the include path is read or created. The claim is removed
# if the script stops before submitting and kept once it submits. It binds this
# host only; across hosts the committed run-* directory is the record. A killed
# script can leave the claim behind: read it before removing it.
#
# Exit status: klt's after a submit; 2 for a refusal before it; 3 if the link or
# the claim this run made could not be removed.
set -u

WT="$(cd "$(dirname "$0")/../../../.." && pwd)"
D="$WT/sim/sar-logic-timing-gates-bad/investigations/20261225-issue-303-stage-d-data"
PIN="$HOME/.ciel/ciel/gf180mcu/versions/f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"
VOL="/home/ubuntu/.volare"
LINK="$VOL/gf180mcuD"
INC="$LINK/libs.tech/ngspice/design.ngspice"
DESIGN_SHA="7e222f050318388f37543a64fbd0be55cc15e4b93f57501a09f7c159c4c9e561"
CLAIM="$HOME/.gf180-sar-adc-303-stage-d.claim"

USAGE="usage: $0 <run-dir>"
[ "$#" = 1 ] || { echo "$USAGE" >&2; exit 2; }
case "$1" in
    ""|-*) echo "$USAGE" >&2; exit 2 ;;
esac
OUT="$1"
[ -e "$OUT" ] && { echo "$OUT already exists" >&2; exit 2; }
for f in "$D"/run-*/launch-started-at.txt; do
    [ -e "$f" ] || continue
    echo "a launch already started at $(cat "$f") ($f); plan section 6.4 allows no resubmission" >&2
    exit 2
done

case "$(klt --version 2>/dev/null | awk '{print $2}')" in
    0.10.*) ;;
    *) echo "klt client is not 0.10.x: $(klt --version 2>&1)" >&2; exit 2 ;;
esac
[ "$(sha256sum "$PIN/gf180mcuD/libs.tech/ngspice/design.ngspice" | cut -d' ' -f1)" = "$DESIGN_SHA" ] \
    || { echo "pinned design.ngspice is not $DESIGN_SHA" >&2; exit 2; }

token="pid $$ on $(hostname) at $(date -u +%Y-%m-%dT%H:%M:%SZ), run dir $OUT"
creating=0
submitted=0
# Everything cleanup undoes is recognised by its content, so the traps are in
# place before the first change and a signal at any point is covered.
# shellcheck disable=SC2317  # reached through the EXIT trap
cleanup() {
    rc=$?
    if [ "$creating" = 1 ]; then
        if [ -L "$LINK" ] && [ "$(readlink "$LINK")" = "$PIN/gf180mcuD" ]; then
            rm -f "$LINK" || { echo "could not remove $LINK; remove it by hand" >&2; rc=3; }
        fi
        rmdir "$VOL" 2>/dev/null
    fi
    if [ "$submitted" = 0 ] && [ "$(cat "$CLAIM" 2>/dev/null)" = "$token" ]; then
        rm -f "$CLAIM" || { echo "could not remove $CLAIM; remove it by hand" >&2; rc=3; }
    fi
    exit "$rc"
}
trap cleanup EXIT
# A signal the script does not trap would end it without the EXIT trap, and
# with it the cleanup; these end it through the trap instead.
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

(set -C; printf '%s\n' "$token" > "$CLAIM") 2>/dev/null || {
    echo "cannot claim the launch attempt, $CLAIM: $(cat "$CLAIM" 2>/dev/null)" >&2
    exit 2
}

sha_at_inc=""
[ -e "$INC" ] && sha_at_inc="$(sha256sum "$INC" | cut -d' ' -f1)"
before="absent"
[ -e "$LINK" ] && before="$(readlink -f "$LINK")"
case "$sha_at_inc" in
    "$DESIGN_SHA") ;;
    "")
        { [ -e "$LINK" ] || [ -L "$LINK" ]; } && { echo "$LINK exists but has no libs.tech/ngspice/design.ngspice" >&2; exit 2; } ;;
    *)
        echo "$INC is not the pinned file: sha256 $sha_at_inc, via $before" >&2
        echo "klt would ship that file with both jobs. Launch from a worker without a legacy ~/.volare." >&2
        exit 2 ;;
esac

mkdir -p "$OUT" || exit 2
OUT="$(cd "$OUT" && pwd)"

if [ -z "$sha_at_inc" ]; then
    creating=1
    mkdir -p "$VOL" && ln -s "$PIN/gf180mcuD" "$LINK" || exit 2
fi

shipped="$(sha256sum "$INC" | cut -d' ' -f1)"
[ "$shipped" = "$DESIGN_SHA" ] || { echo "$INC is $shipped, not the pinned $DESIGN_SHA; not launching" >&2; exit 2; }

{
    echo "klt --version: $(klt --version 2>&1)"
    echo "launcher: $(git -C "$HOME/GitHub/2am" rev-parse HEAD) infra/aws/batch-fleet-provision.sh"
    echo "PDK_ROOT: $PIN"
    echo "netlist body sha256: $(sha256sum "$D/vdd2-3p63v.spice" | cut -d' ' -f1)"
    for arm in A-save-netlist B-save-all; do
        echo "$arm request sha256: $(sha256sum "$D/$arm.request.json" | cut -d' ' -f1)"
    done
    echo "include path: $INC"
    echo "include link before this launch: $before (design.ngspice sha256 ${sha_at_inc:-absent})"
    echo "include link during this launch: $(readlink -f "$LINK") (created=$creating)"
    echo "design.ngspice to be shipped, sha256: $shipped"
} > "$OUT/launch-environment.txt"

export PDK_ROOT="$PIN"
cd "$WT" || exit 2
date -u +%Y-%m-%dT%H:%M:%SZ > "$OUT/launch-started-at.txt" || exit 2
submitted=1
klt sim --batch-set "$D/A-save-netlist.request.json" "$D/B-save-all.request.json" \
        --max-in-flight 2 --capacity-retries 0 \
        --report-out "$OUT/set-report.json" -o "$OUT" --format json \
        > "$OUT/set.stdout.json" 2> "$OUT/set.stderr.txt"
rc=$?
echo "$rc" > "$OUT/set.exit.txt"
date -u +%Y-%m-%dT%H:%M:%SZ > "$OUT/launch-finished-at.txt"
exit "$rc"
