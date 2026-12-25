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
| `capacity-readings.txt` | shared-fleet vCPU budget readings while waiting to submit, both sessions |
| `runner-image-recheck-20261225T220600Z.json` | the image identity re-read at 22:05 UTC (`prelaunch-recheck.sh`) |
| `fleet-status-20261225T214712Z.json`, `fleet-status-20261225T220431Z.json` | two raw `batch-fleet-provision.sh status --json` readings, each hold named |
| `prelaunch-recheck.sh` | step 1 of "Launching later", as a script |
| `launch-stage-d.sh` | steps 3 to 5 of "Launching later" and the §6.2 `--batch-set` command, as a script |

Receipt 1 is `sim/adc-enob-fft/investigations/20261221-issue-1347-data/points.json`,
receipt 2 is 2AMLogic/2am#10048, receipt 4 is the 2026-10-29 approval on #303.

## Why it was not submitted, 16:29 to 17:23 UTC

The shared batch budget (224 vCPU) read between 640 and 2336 vCPU reserved, with
0 in use, in the samples from 16:29 to 17:23 UTC (2AMLogic/2am#10289). §6.4
allows no capacity retry or wait-on-refusal, so a submit against a known refusal
would have used up the single attempt. The waiting here was read-only polling
before any submit.

## Why it was not submitted a second time, 21:43 to 22:18 UTC

2am#10289 was closed by 2AMLogic/2am#10314. The receipts were checked again and
the fleet read again from this worker. No job was submitted.

- **Receipts still on file.** The image is unchanged: the S3 pointer and the
  launch template's default version (v16) both read `ami-001472b34c8e75632`,
  klt `0.10.0`, open_pdks `f6eeac7d…`, which is also the newest row of 2am
  `batch-image.md` at `c7afa619`. Both `--dry-run` outputs are byte-identical
  to the committed ones, and the §6.2 derivation script reproduces both
  request hashes. The stager ships the `.volare` include as `design.ngspice`
  (sha256 `7e222f05…`) and rewrites it to `.include "design.ngspice"`.
- **The fleet is over-reserved.** `capacity-readings.txt`, second section: 27
  readings from 21:52 to 22:18 UTC. 1 to 6 instances ran (16 to 96 vCPU).
  Three `request-` holds of jobs that are finished or have no live instance
  were in every reading (96 vCPU): `klt-sim-462908d2e9bc` (armed, written
  02:06 UTC), `klt-sim-6fae6101b8f5` (armed, job done, 13:23 UTC) and
  `klt-sim-afdb52ff84a3` (job failed, 21:51 UTC). A fourth, `rs-20261225T213908Z-d5694014-s00`,
  was in 26. On top of those, 1 to 4 holds of other launches were counted and
  up to 17 more were being evaluated.
- **What a launch is judged on never left room.** Running vCPU plus the counted
  holds read 192 to 272 against the 224 budget. Two single-unit jobs need 176
  or less, which narrows the second to the 16-vCPU types; 160 admits both on
  the full pool. No reading was at or below 176.
- **So no submit.** §6.4 makes a capacity refusal a hard stop that is reported
  and not retried. A no-wait submit here would have been refused and would
  have ended the approval without a job. 2AMLogic/2am#10334 tracks the stale
  holds and the counted evaluation holds; 2AMLogic/klayout-tools#11274 tracks
  that the members of one `--batch-set` count each other's hold.

## Launching later

1. Re-check the image:
   `bash prelaunch-recheck.sh <run-dir>/runner-image-recheck.json`. Exit 0 means
   it is still `ami-001472b34c8e75632` with klt `0.10.0`. Any other exit, stop
   and report: receipts 1 and 2 do not carry over.
2. Read the fleet: `batch-fleet-provision.sh status --json --profile batch-runner-submit`
   (2am checkout). Submit only when running vCPU plus every hold that is not a
   dated hold still being evaluated is 176 or less. The reading takes 13 to 23 s
   and another launch's evaluation hold lives 3 to 50 s, so it shows whether
   the fleet has room, not the instant to fire.
3. Launch: `bash launch-stage-d.sh <run-dir>`. It exports `PDK_ROOT` as the
   pinned open_pdks tree, requires a `0.10.x` klt client, and runs the §6.2
   `--batch-set` command with `--max-in-flight 2 --capacity-retries 0`. It
   refuses to start once a `run-*` directory here has started a launch.

Step 3's `.volare` shim: the netlist's `.include` of
`/home/ubuntu/.volare/gf180mcuD/libs.tech/ngspice/design.ngspice` does not
resolve on a host without that store, so the script symlinks that one path to
the pinned tree's `design.ngspice` (sha256 begins `7e222f05`) while klt runs
and removes it on exit. klt's netlist stager (`sim_staging.stage_netlist`,
called directly, no submit) ships the file with the job and rewrites the
include to `"design.ngspice"`, so the runner does not need the host path.
`--dry-run` does not list it in `staged_files`.

klt does not create the `--report-out` directory; the script creates `<run-dir>`
first.
