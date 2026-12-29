# Stage D pre-launch record (issue #303), 2026-12-25 and 2026-12-26

**Stage D was not launched.** No job was submitted, nothing was simulated and
nothing was spent, in four sessions. Both of the approved single attempts are
unused.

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
| `launch-stage-d.sh` | steps 3 to 5 of "Launching later" and the §6.2 `--batch-set` command, as a script; since 2026-12-26 it checks which `design.ngspice` the job would carry (below) |
| `test-launch-stage-d.sh` | offline regression test for `launch-stage-d.sh`: local bare repositories and a stand-in `klt`, no submit |
| `runner-image-recheck-20261226T054410Z.json` | the image identity re-read at 05:44 UTC on 2026-12-26 (third session) |
| `fleet-status-20261226T054458Z.json`, `fleet-status-20261226T054811Z.json` | two raw `status --json` readings from the third session |
| `capacity-readings.txt`, third section | 05:58 to 06:43 UTC on 2026-12-26 |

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
  and not retried. A no-wait submit here risked a refusal that would have ended
  the approval without a job. 2AMLogic/2am#10334 tracks the stale holds and the
  counted evaluation holds; 2AMLogic/klayout-tools#11274 tracks that the members
  of one `--batch-set` count each other's hold.

## Why it was not submitted a third time, 05:45 to 06:43 UTC on 2026-12-26

2AMLogic/2am#10334 was closed by 2AMLogic/2am#10346 (merged 05:23 UTC) and
#303 was promoted again. The receipts were checked once more and the fleet was
read 59 times, every 36 to 57 s. No job was submitted; both single attempts
are still unused.

- **Receipts still on file.** The image is unchanged at 05:44 UTC: the S3
  pointer and the launch template's v16 default both read
  `ami-001472b34c8e75632`, klt `0.10.0`, open_pdks `f6eeac7d…`
  (`runner-image-recheck-20261226T054410Z.json`). The §6.2 script reproduces
  `a6df36bd…` and `4b18935b…`; with client `0.10.13.dev94` both `--dry-run`
  outputs equal the committed ones except the client version string.
- **Three `request-` holds of ended jobs still count 96 vCPU.**
  `klt-sim-462908d2e9bc` (gate armed, job status unknown, written 2026-12-25
  02:06 UTC), `klt-sim-6fae6101b8f5` (armed, done, 13:23 UTC) and
  `klt-sim-afdb52ff84a3` (failed, 21:51 UTC) were in all 59 readings. The first
  two are the holds 2AMLogic/2am#10309 asked an operator to release by hand;
  2AMLogic/2am#10329 only made `reconcile` name them, and nothing releases an
  armed hold otherwise. 2AMLogic/2am#10366 tracks their release.
- **The queue behind them never cleared.** `capacity-readings.txt`, third
  section: 1 to 7 instances (16 to 112 vCPU in use), `in use + request holds`
  between 128 and 256, and 1 to 17 dated holds of other launches in every
  reading. The screening rule for submitting (step 2 below) is that sum plus
  32 vCPU per dated hold at 176 or less; its least reading was 224, at
  06:12:13 UTC. Nineteen readings had the sum at 160 or less, room for the pair
  if nothing had been waiting, and each had 2 to 15 dated holds ahead of it.
  Room that appeared was taken within a minute (06:01:40 UTC: 1 instance,
  16 vCPU in use, three new requests and eight waiting holds).
- **What the readings do and do not show.** Every reading missed the screening
  rule, which counts each dated hold as if it will take 32 vCPU. That is the
  worst case, not an admission result. A launcher preflight re-reads those holds
  and drops the ones released while it waits: at 05:59:52 UTC the sum was 144
  and all 14 dated holds were waiting. Nothing was submitted, so how they would
  have resolved for this pair is not known.
- **So no submit.** §6.4 makes a capacity refusal a hard stop that is
  reported, not retried. The risk was that one or both members would be refused,
  ending the approval without the A/B pair.
- **A second defect, found and fixed before any launch.** This worker has a
  legacy `~/.volare`, so the job would have carried the older tree's
  `design.ngspice` (`091cb530…`, the include the #582 jobs carried) while the
  models came from the pinned tree. The previous `launch-stage-d.sh` only
  supplied the path when it was absent. It now also checks what will ship, and
  refuses any other file (step 3 below).

## Why it was not submitted a fourth time, 06:47 to 08:31 UTC on 2026-12-29

From `loom-crew-11`, after the 2026-12-29 promotion (shared limit raised from
224 to 1,024 vCPU). Files: `runner-image-recheck-20261229T064710Z.json` and
`…T083003Z.json`, `fleet-status-20261229T064922Z.json`,
`capacity-readings-20261229.txt`, `watch-and-launch.sh`.

- **Receipts still on file.** The image read unchanged at both ends of the
  session (`ami-001472b34c8e75632`, klt `0.10.0`, open_pdks `f6eeac7d…`). The
  request and netlist hashes match §6.2.
- **Dry run with this worker's client** (`0.10.15.dev961+ged0128f4ade4`). This
  worker has no `~/.volare`, so a dry run of the committed requests fails on the
  `design.ngspice` include. A scratch copy with only that include line pointed
  at the pinned tree passed for both requests. `launch-stage-d.sh` creates the
  link itself for a real launch. `test-launch-stage-d.sh` passed.
- **No room.** `watch-and-launch.sh` took 69 read-only `admission` readings
  from 06:51 to 08:31 UTC. All 69 were `capacity_refused`. The shared vCPU room
  read from -1488 to -16 (two jobs need +64). The instance cap had room for two
  in 25 readings, never together with vCPU room.
- **What this does and does not show.** `admission` counts every unconfirmed
  launch hold in full, so it can refuse where a real launch, which waits for
  those holds to resolve, would be admitted. Whether a submit would have been
  refused is not known. §6.4 allows one attempt with no wait, so none was made.
- **The launch branch of `watch-and-launch.sh` has never run.**

## Launching later

Run steps 1 and 3 from this directory. The image receipt and the run directory
are separate paths: the launch script refuses a `<run-dir>` that already exists.

1. Re-check the image:
   `bash prelaunch-recheck.sh runner-image-recheck-<UTC>.json`. Exit 0 means
   it is still `ami-001472b34c8e75632` with klt `0.10.0`. Any other exit, stop
   and report: receipts 1 and 2 do not carry over.
2. Read the fleet: `batch-fleet-provision.sh status --json --profile batch-runner-submit`
   (2am checkout). As a conservative screening rule, not a prediction of
   admission, submit only when `in_use + request holds + 32 × dated holds`
   is 176 or less. With the 2am#10346 launcher (2am `9b79b0db2` or later) a
   launch counts, at dispatch, the running vCPU and every `request-` hold, with
   its own 32 vCPU on top, and no unmarked dated hold; before that, at its
   preflight, it waits up to 20 s for the dated holds ahead of it and then
   counts each one still undecided at 32 vCPU. klt runs the two members of one
   `--batch-set` at the same time, so each also counts the other's hold. At 160
   or less with no dated hold both jobs take the full pool; at 176 the second is
   narrowed to the 16-vCPU types. A `request-` hold whose gate is `armed` stays
   counted until released by hand (`batch-fleet.md`, "Finding an old request
   hold"), so three such holds take 96 of the 224 for as long as they stand.
   The reading takes 15 to 35 s and room that appears is taken within a minute,
   so it shows whether the fleet has room, not the instant to fire.
3. Launch: `bash launch-stage-d.sh run-<UTC>`, a directory not yet there. It exports `PDK_ROOT` as the
   pinned open_pdks tree, requires a `0.10.x` klt client, checks which
   `design.ngspice` the job would carry (below), and runs the §6.2 `--batch-set`
   command with `--max-in-flight 2 --capacity-retries 0`. It refuses to start
   once a `run-*` directory here has started a launch, or once
   `refs/claims/issue-303-stage-d` exists in
   `https://github.com/2AMLogic/gf180-sar-adc.git`. It creates that ref with
   a push that fails if the ref exists, so one caller wins across all workers
   and checkouts. The ref is removed if the script stops before submitting and
   kept once it submits, so a second worker refuses even if the first is lost
   before it publishes its run directory. The ref is made, read and removed at
   that URL, not at the checkout's `origin`; a git configuration that rewrites
   it for fetch or push refuses, without printing the rewrite's destination.
  The two requests and the netlist body must hash to the §6.2 values. A killed
  script can leave the ref behind:
   establish that no job was submitted before removing it. It also requires
   `KLT_BATCH_PROVISION_SCRIPT` to name an executable tracked in a checkout
   with no uncommitted change beside it, gives klt that path, and requires
   `launch-environment.txt` (with the provisioner's path, checkout revision and
   sha256) to be written in full and both batch logs to be open before the
   attempt counts as started. `test-launch-stage-d.sh` exercises these refusals
   with local repositories and a stand-in for klt.

Step 3's `.volare` include. The netlist body's `.include` of
`/home/ubuntu/.volare/gf180mcuD/libs.tech/ngspice/design.ngspice` is copied by
klt's netlist stager (`sim_staging.stage_netlist`) from the submitting host
into the job, and rewritten there to `.include "design.ngspice"`. So the runner
reads whatever file that path holds on the launching host, whatever `PDK_ROOT`
says, and `--dry-run` does not show it: `staged_files` is empty
(2AMLogic/klayout-tools#11335). The script checks the sha256 of that path
against the pinned file (`7e222f05…`) before anything is submitted and writes
it to `launch-environment.txt`:

- The path is absent (a worker without `~/.volare`): the script links it to the
  pinned tree while klt runs and removes the link on exit.
- The path holds the pinned file: nothing is changed.
- The path holds any other file: the script refuses. That is a worker with a
  legacy `~/.volare`, where the link points at the older `c6d73a35…` tree and
  the file is `091cb530…`, the include the #582 jobs carried. The link is
  shared by every job on the host, so the script does not repoint it. Launch
  from another worker.

Checked on 2026-12-26 on a worker with the legacy link, with the stager called
directly and no submit: it ships `091cb530…`.

After collection, read `environment.netlist_closure[]` in each member's
report: the `scope: "external"` entry is the shipped include, and its sha256
must be `7e222f05…`, the pinned file. The three #582 reports carry
`091cb530…` there, so #582 ran with the legacy file. The two spell the same
parameters with the same values (`sw_stat_global=0`, `sw_stat_mismatch=0`,
`mc_skew=3`, `res_mc_skew=3`, `cap_mc_skew=3`, `fnoicor=0`): the legacy file
writes `.param` over `+` continuation lines, the pinned file one
`.param name=value` per line, and the rest of the diff is comment whitespace.
A Stage D report should still name it when it compares its abort time with
#582's.

klt does not create the `--report-out` directory; the script creates `<run-dir>`
first.
