#!/usr/bin/env bash
# The runs behind sim/adc-low-rate-8bit/README.md (issue #1359): one recorded
# harness run per point.
#
#   ./sim/adc-low-rate-8bit/run_sweep.sh              # every point, in series
#   ./sim/adc-low-rate-8bit/run_sweep.sh sch-r5000    # one point
#   SUPERSEDES=<record id> ./sim/adc-low-rate-8bit/run_sweep.sh sch-r5000
#                                    # one point, whose record replaces another
#
# A point that FAILS a check is data: the points above the settling limit are
# meant to fail. The exit status is the number of points that did not pass
# (sim/sweep_common.sh).
#
# The record of one point makes the tree dirty for the next. To get clean-tree
# records, commit in between, or start the points together, a few seconds apart.
set -euo pipefail

VARIANT_DIR="sim/.work/adc-low-rate-8bit/variants"
NGSPICE_THREADS="${NGSPICE_THREADS:-1}"
TIMEOUT="${TIMEOUT:-1800}"
SUPERSEDES="${SUPERSEDES:-}"

if [ -n "$SUPERSEDES" ] && [ -z "${1:-}" ]; then
  echo "run_sweep.sh: SUPERSEDES names one record, so it needs one point" >&2
  exit 2
fi

# shellcheck source=sim/sweep_common.sh
source "$(dirname "${BASH_SOURCE[0]}")/../sweep_common.sh"

# tag, core, V_cm source resistance (ohm), its DC error (8-bit LSB), grid.
#   full  the manifest's own 63 points
#   pvt   tt/ss/ff over every temperature and supply: 27 points
#   vcm   tt/ss/ff over every temperature at 2.97 V: 9 points
POINTS=(
  "sch-r5000 schematic 5000 0 full"
  "ext-r5000 extracted 5000 0 pvt"
  "sch-r1000 schematic 1000 0 vcm"
  "sch-r8700 schematic 8700 0 vcm"
  "sch-r12000 schematic 12000 0 vcm"
  "sch-r16000 schematic 16000 0 vcm"
  "sch-r22000 schematic 22000 0 vcm"
  "sch-r5000-err+1 schematic 5000 1 vcm"
  "sch-r5000-err-1 schematic 5000 -1 vcm"
)

PVT_REASON="tt/ss/ff over the full temperature and supply axes, the grid this \
repository's other extracted ADC records use. The ss and ff bundles carry the \
MiM extremes."
VCM_REASON="tt/ss/ff over the full temperature axis at 2.97 V only. This run \
varies the V_cm source, whose settling is set by its resistance and the array \
capacitance; the ss and ff bundles carry the MiM extremes. The supply axis is \
covered at 5 kohm by the 63-point run."

sweep_describe() { read -r SWEEP_TAG _ <<<"$1"; SWEEP_ALIASES=(); }

sweep_run_point() {
  local tag core r err grid variant args
  read -r tag core r err grid <<<"$1"
  echo "=== sweep point ${tag} ==="
  variant="${VARIANT_DIR}/tb_low_rate_${tag}.spice"
  sweep_gen_variant "$tag" python3 sim/adc-low-rate-8bit/gen_variant.py \
    --core "$core" --r-vcm "$r" --vcm-err-lsb8 "$err" --out "$variant" || return $?
  args=(
    --capacity-retries "${CAPACITY_RETRIES:-3}"
    --max-in-flight "${MAX_IN_FLIGHT:-1}"
    --netlist "$variant"
    --netlist-provenance "${core} (V_cm source: ${r} ohm, no capacitor, DC error ${err} LSB at 8 bits; sim/adc-low-rate-8bit/gen_variant.py)"
    --note "V_cm SOURCE of this record: ${r} ohm, no capacitor, DC error ${err} LSB at 8 bits."
  )
  case "$grid" in
    full) ;;
    pvt) args+=(--corners tt ss ff --subset-reason "$PVT_REASON") ;;
    vcm) args+=(--corners tt ss ff --supply 2.97 --supply-tol 0
                --subset-reason "$VCM_REASON") ;;
    *) echo "unknown grid ${grid}" >&2; return 2 ;;
  esac
  if [ "$core" = extracted ]; then
    args+=(--note "EXTRACTED core: the layout re-extraction issue #867 was still open when this ran.")
  fi
  if [ -n "$SUPERSEDES" ]; then args+=(--supersedes "$SUPERSEDES"); fi
  sweep_run_corners adc-low-rate-8bit "${args[@]}"
}

sweep_main "$@"
