# Isolated two-profile exact-tie solver retry at `sf_27c_2.97v`: `default` completed, `reltol` was Spot-reclaimed

Append-only evidence for #1270, collected 2026-12-21 under the operator
ruling of 2026-12-21 (`/fleet:decide` round `20261220-r46`, `r46-w15`, option
`reltol-only`): one bounded retry of the `default` and `reltol` profiles,
matched and isolated, at 7200 s each, with no retries. The reading of these
numbers is in
[`20261221-issue-1270-solver-retry-results.md`](../investigations/20261221-issue-1270-solver-retry-results.md);
the first collection, which this run changes the execution conditions of, is
[`20261221-solver-comparison-476e430d0ca5.md`](20261221-solver-comparison-476e430d0ca5.md)
(PR #1340).

| Item | Value |
|---|---|
| Request | built by `investigations/prepare_solver_retry.py` from the #1274 inputs regenerated at `b471950cc27cfe011c238a30e023c93d9f3aac7e`; all seven input digests matched the December 4 record before the retry request was written. `inputs/decks.json` sha256 `e22c06f8ed8bde5e13ea82ffdb6b364340cdfc137ebe66889b3543f2f6ef6592` |
| Dry run | `--dry-run --backend batch --wait-for-capacity 600`: `valid (2 unit(s), engine=ngspice, backend=batch)`, no warnings |
| Submit | `klt sim inputs/decks.json --backend batch --submit-only --wait-for-capacity 600 -o results --format json`; 2026-12-21T15:43:00Z to 15:43:54Z, exit 0, two shard jobs. Client klt `0.10.10.dev226+g08cecc673f3b` |
| Placement | fleet profile `simlong` (the sim image, 7200 s whole-job ceiling; `job_ceiling.max_job_seconds_source: fleet_config`, `exceeds_ceiling: false`); `max_units_per_job` 1, so one job and one unit per worker; `options.max_workers` 1; every deck sets `num_threads=1`; `max_launch_attempts` 1 |
| Fleet jobs | shard 0 `klt-sim-2483faa8ca74` (`default`) and shard 1 `klt-sim-a05c3ffc4b48` (`reltol`), both m7i.4xlarge spot in us-east-1, 16 vCPU, 8 physical cores, harness concurrency 1, launched 15:43:54Z |
| Budget | `batch.job_timeout_s` 7200 per job; per-unit engine timeout 7080 s (`job_ceiling.per_unit_timeout_s: 7080`) |
| Collect | `klt sim inputs/decks.json --backend batch --attach results/batch-shards.json -o results --format json`; 17:07:27Z to 17:38:04Z, exit 4 |
| Outcome | `default` passes in 2352.394 s on engine 47. `reltol` reports `batch_job_interrupted`: its job was reclaimed by Spot 3997 s after it started and was not relaunched |
| Instance time | harness `elapsed_seconds` 2362 s and 3997 s: 1.766 instance-hours. From launch to the end of each job, 2372 s and 4009 s: 6381 s, 1.7725 instance-hours; with a 120 s allowance for the reclaim notice, 6501 s, 1.806 instance-hours. The second figure is an estimate, not a bound on billing |
| Cost | m7i.4xlarge spot at the last price before launch, USD 0.3557 to 0.5191 per hour by availability zone (`spot-prices-m7i.4xlarge.txt`); klt does not forward the zone. 1.766 instance-hours cost USD 0.63 to 0.92; the 1.806 launch-to-end estimate costs USD 0.64 to 0.94. The on-demand list rate for the type is USD 0.8064 per hour, USD 1.42 and 1.46 for the same times. Actual billing was not observed |

## Per-unit readout

Output of `read_solver_comparison.py` on the stored run, abridged to the
per-run record. The `reltol` unit never produced a transcript: its job's
runner was still executing when the reclaim notice arrived, and the
`outputs/` the harness uploaded hold the staged inputs and an empty
`report.json`, so every readout for it is unavailable.

| unit | extra card | status | duration s | engine | deck sha256 | diagnostic |
|---|---|---|---:|---|---|---|
| `default` | `none` | pass | 2352.394 | 47 | `5be74bdc0e84…` | none |
| `reltol` | `.options reltol=1e-4` | error | — | not probed | — | batch_job_interrupted |

| unit | code_2 | code_3 | code_4 | code_5 | code_6 | code_7 | code_8 | dev_tie | tie_a | tie_b | m_tie_code_deviation | m_tie_conv_period_ns | last_time | rows |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `default` | 512.000000 | 512.000000 | 512.000000 | 512.000000 | 512.000000 | 512.000000 | 512.000000 | 0.000000 | 0.000002 | 0.000007 | 0.0000000 | 1000.0004000 | 0.0000085000 | 48616 |
| `reltol` | — | — | — | — | — | — | — | — | — | — | — | — | — | — |

| unit | Integration Method | MaxOrder | reltol | itl4 | trtol |
|---|---|---|---|---|---|
| `default` | TRAPEZOIDAL | 2 | 0.001 | 10 | 7.000000 |
| `reltol` | — | — | — | — | — |

Each `unit.json` names the deck it ran and records the sha256 of the staged
fragment (`2a6bfef48cd5ae0c…`) and of the four staged PDK model files; the
fragment and the model files are not stored here. The collected report for a
deck-list split carries no per-job `worker_environment` block, so this run's
ngspice banner creation date and CPU model were not captured; the engine
version is the worker probe's `47`.

## Read the evidence back

From the repository root:

```sh
klt artifact get manifests/artifacts/sar-logic-timing-gates-tie-20261221-solver-retry-2483faa8ca74.manifest.json --all -o <dir>
python3 sim/sar-logic-timing-gates-tie/investigations/read_solver_comparison.py \
    <dir>/sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-retry-2483faa8ca74
```

**Correction to the stored `readout.txt`.** The archived `readout.txt`
(`ff264728…`, 2,202 B) is the output of the reader as of commit `70762728`,
before the no-transcript and unknown-wall-time handling. Re-running the
current reader on the stored `report.json` and `results/` differs from it for
the interrupted `reltol` unit only: the five option cells read `—` (not
`not reached`), the printed-line count reads `—` (not `0`), and the endpoint
comparison reads `—` (not `not reached`), because that unit has no transcript
and its progress is unknown. Values for the `default` unit are unchanged. The
stored object is left as archived (the store is append-only); use the command
above for the corrected readout. The PR's byte comparison of the restored
retry run against the launcher's copy was made with the `70762728` reader, so
it covers `readout.txt` as archived, not the corrected output.

`jobstatus-*.json` are `klt sim --job-status <id> --format json` reads of the
two jobs at about 17:40Z. `fleet-records.txt` is the fleet ledger listing for
the two jobs at 17:48Z: the `default` job's record was closed by the fleet's
reconcile at 16:38:03Z, the `reltol` job's record was still open.

## Stored evidence

The bytes of this run are in the fleet artifact store, not in git (issue #636). Manifest: `manifests/artifacts/sar-logic-timing-gates-tie-20261221-solver-retry-2483faa8ca74.manifest.json` (18 objects, 278657 B). Paths above are the manifest `name`s. Fetch one, hash-verified, with:

```
klt artifact get manifests/artifacts/sar-logic-timing-gates-tie-20261221-solver-retry-2483faa8ca74.manifest.json#<name> -o <out>
python3 scripts/check_artifact_manifests.py verify manifests/artifacts/sar-logic-timing-gates-tie-20261221-solver-retry-2483faa8ca74.manifest.json
```

| name | size (B) | sha256 |
|---|---:|---|
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-retry-2483faa8ca74/attach.stderr` | 673 | `b3d13e5f03d64ccbe857ec3accfe2d77b0ce0111750890d0eb9875dbfa752d93` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-retry-2483faa8ca74/batch-shards.json` | 2048 | `b57f41e2432f56165970ac8ad09320fa0760a5faa107d957f686eddba3ebcf38` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-retry-2483faa8ca74/dryrun.json` | 1081 | `d9446b6fcc9e3e153ac7319d9c6b8fc36f6e96fc915cef4c617a87a77878e2fc` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-retry-2483faa8ca74/dryrun.txt` | 531 | `d3631f8c2d343e1576e8613f916ce25f3efef839c1c76d330236f4574b9fd293` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-retry-2483faa8ca74/fleet-records.txt` | 679 | `91ffb1d378bf91287c50647986e959ee6f0e874f8f2e0f51b378b4ba74d18167` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-retry-2483faa8ca74/inputs/decks.json` | 1521 | `e22c06f8ed8bde5e13ea82ffdb6b364340cdfc137ebe66889b3543f2f6ef6592` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-retry-2483faa8ca74/inputs/default.spice` | 2381 | `5be74bdc0e84cdf2652264dcbe43a25ac477742e5ccd2cee737fd26464b2ae73` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-retry-2483faa8ca74/inputs/reltol.spice` | 2402 | `2271df598046b50bcba541a35dc0ea190f59a81cb6ebbc280e472586ba3ebc59` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-retry-2483faa8ca74/jobstatus-klt-sim-2483faa8ca74.json` | 627 | `e10eb6612aca29f336cec0b6e074fbb3ba5f0a95cf12747c9ab75359c5164c94` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-retry-2483faa8ca74/jobstatus-klt-sim-a05c3ffc4b48.json` | 741 | `387ae11d73de1b400bd6336841904ab71d14fa8f6f4b602dfb3e82033e3ec793` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-retry-2483faa8ca74/readout.txt` | 2202 | `ff26472855d320f6f0cb15ed6c3daef412927576568a37ecbb0650a7b5ee7f7f` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-retry-2483faa8ca74/report.json` | 3435 | `6a8faf0dbd567c72931286524af96923d4a8b6f08b85d25e19aaedfd9f55241f` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-retry-2483faa8ca74/results/default/stdout.bin` | 256789 | `d852c8e96810865a901c99e9688dea1500d3d9249b09082267a3f51dbe4382c8` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-retry-2483faa8ca74/results/default/unit.json` | 1539 | `2a93a06ca6379422764a673e0b9eadd6092aef445faf364a1169f915a35ca85f` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-retry-2483faa8ca74/spot-prices-m7i.4xlarge.txt` | 460 | `907f49906bfeba7f128d67c9e9f1d24c80c2213fa72a74ee5ce63d752be76d7f` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-retry-2483faa8ca74/submit-only.json` | 1226 | `fb76f17acc264b150af8e785a0afb47e0a7ac07c2478580c34a260050bcbf25b` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-retry-2483faa8ca74/submit-only.stderr` | 180 | `48f32bc7064e62cc4a712a92a273c09bc80f00b63c12dc220c06c115867b5112` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-retry-2483faa8ca74/timeline.txt` | 142 | `800dd8540f7b1cc015540d33baae340aa241fa4a30cb6f1ec5c7b77535d96421` |
