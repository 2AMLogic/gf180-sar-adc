# Stage D pre-launch record (issue #303), 2026-12-25

**Stage D was not launched.** No job was submitted, nothing was simulated and
nothing was spent. Both of the approved single attempts are unused.

Plan: [`../20261020-issue-584-bad-loop-abort-diagnosis-and-pilot-plan.md`](../20261020-issue-584-bad-loop-abort-diagnosis-and-pilot-plan.md) §6.

## Files

| file | content |
|---|---|
| `A-save-netlist.request.json`, `B-save-all.request.json` | the two §6.2 requests (sha256 `a6df36bd…`, `4b18935b…`, as the plan states) |
| `vdd2-3p63v.spice` | the committed netlist body under the requests' expected name (sha256 `8c08c6d1…`) |
| `*.dry-run.json` | §6.2 receipt 3: `klt sim --dry-run --backend batch`, client klt `0.10.12.dev16+g9ff9a5764e1a` |
| `runner-image-at-launch.json` | the sim image manifest as read on 2026-12-25 (receipt 2 companion) |
| `capacity-readings.txt` | shared-fleet vCPU budget readings while waiting to submit |

Receipt 1 is `sim/adc-enob-fft/investigations/20261221-issue-1347-data/points.json`,
receipt 2 is 2AMLogic/2am#10048, receipt 4 is the 2026-10-29 approval on #303.

## Why it was not submitted

The shared batch budget (224 vCPU) read between 640 and 1824 vCPU reserved, with
0 in use, in the samples from 16:29 to 17:23 UTC (2AMLogic/2am#10289). §6.4
allows no capacity retry or wait-on-refusal, so a submit against a known refusal
would have used up the single attempt. The waiting here was read-only polling
before any submit.

## Launching later

1. Check that the current sim image is still `ami-001472b34c8e75632`. If it is
   not, receipts 1 and 2 do not carry over: stop and report.
2. Check that `klt sim --list-jobs` leaves room for both jobs.
3. Export `PDK_ROOT` as the pinned open_pdks tree (`sim/toolchain.json`), and
   use a `0.10.x` klt client.
4. On a host without `/home/ubuntu/.volare`, the netlist's `.include` of
   `/home/ubuntu/.volare/gf180mcuD/libs.tech/ngspice/design.ngspice` does not
   resolve. Symlink that one path to the pinned tree's `design.ngspice` (sha256
   begins `7e222f05`) while klt runs, then remove it. klt's netlist stager
   (`sim_staging.stage_netlist`, called directly, no submit) then ships the file
   with the job and rewrites the include to `"design.ngspice"`, so the runner
   does not need the host path. `--dry-run` does not list it in `staged_files`.
5. Submit with the §6.2 `--batch-set` command.
