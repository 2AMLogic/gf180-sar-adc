# Solver retry at `sf_27c_2.97v`: `default` completed alone, `reltol=1e-4` was Spot-reclaimed before any readout

**Measured 2026-12-21 on fleet jobs `klt-sim-2483faa8ca74` and
`klt-sim-a05c3ffc4b48`.** Under the operator ruling of 2026-12-21
(`/fleet:decide` round `20261220-r46`, `r46-w15`, option `reltol-only`), the
`default` and `reltol` profiles were re-run matched and isolated, one unit per
worker, with a 7200 s bound each and no retries. The `default` control
completed the 8.5 µs transient in 2352 s and reproduced the November
reference's maximum deviation (0 LSB) and five-interval mean period
(1000.0004 ns) and the December 21 result's settled code 512 on conversions 2
to 8 (a December sample; November did not probe the codes individually), from
the same 48,616 accepted points. The `reltol` unit did not complete and did not
time out: Spot reclaimed its instance 3997 s after the job started, and the
unit left no transcript, so how far it had come is unknown. The `reltol`
profile's settled codes and mean period are therefore still unmeasured. The
run took 1.77 instance-hours by the harness's own clocks and an estimated
1.81 from launch to the end of each job plus a 120 s allowance (USD 0.64 to
0.94 at the listed Spot rates), of the four the ruling allowed; actual
billing was not observed. No change to simulation policy is proposed.
[Per-run record and stored evidence](../campaigns/20261221-solver-retry-2483faa8ca74.md)

## What ran

The request was built by
[`prepare_solver_retry.py`](prepare_solver_retry.py) from the #1274 inputs,
regenerated at commit `b471950cc27cfe011c238a30e023c93d9f3aac7e` with all seven
input digests matched to the December 4 record before anything was written.
The two wrappers are the #1274 bytes unchanged (`default` `5be74bdc…`,
`reltol` `2271df59…`), with the same fragment `2a6bfef4…`, the same staged
gf180mcuD models at open_pdks `f6eeac7d…`, the same stimulus, measured nodes
and bounds, and `num_threads=1` in each deck. The corner, the deck and the
measurements did not change; only the execution conditions did.

| Condition | December 21 (PR #1340) | This retry |
|---|---|---|
| Units per worker | 4, concurrent on one c7i.4xlarge | 1 (`batch.max_units_per_job: 1`, two jobs) |
| Worker pool | `max_workers` 4 | `max_workers` 1 |
| Fleet profile | `sim`, 3600 s ceiling | `simlong`, the sim image with a 7200 s ceiling |
| Per-unit engine timeout | 2400 s | 7080 s |
| Whole-job bound | 3600 s | 7200 s (`batch.job_timeout_s`) |
| Paid launches per job | unlimited | 1 (`batch.max_launch_attempts`) |
| Workers | c7i.4xlarge, spot | two m7i.4xlarge, spot, 16 vCPU, 8 physical cores, harness concurrency 1 |

The engine timeout is 120 s below the job bound, the fleet's own runner
reserve, so that a unit which does not finish ends by its own timeout and
keeps its transcript and completion record. A single paid launch per job is
the ruling's "no retries": a reclaimed job is not relaunched. The budget and
placement were recorded on the issue before the launch.

`klt sim --dry-run --backend batch --wait-for-capacity 600` reported the
request valid with no warnings. `--submit-only` launched both jobs at
15:43:54Z; the pre-submit ceiling assessment reported `job_bound_s` 7200
against `max_job_seconds` 7200 from the fleet configuration, profile
`simlong`, `exceeds_ceiling: false`. The collected report echoes
`max_workers: 1`, and the `default` unit's `unit.json` records `timeout_s`
7080, the deck it ran and the digests of every staged input. The engine
version is the worker probe's `47`. The ngspice banner creation date and the
CPU model were not captured: a deck-list split collected with `--attach`
reports no per-job worker environment
([klayout-tools#10200](https://github.com/2AMLogic/klayout-tools/issues/10200)).
Both jobs were launched within a second of each other from one request on
the `simlong` profile, which resolves the sim image, so they ran the same
image; the December 21 run's image carried a banner dated 2026-12-07.

## Per-run record

| Profile | Requested | Outcome | Duration | Settled codes, conversions 2–8 | Maximum deviation | Five-interval mean period | Last simulated time | Solver diagnostic |
|---|---|---|---:|---|---|---|---|---|
| `default` | no extra card | completed, 8.5 µs | 2352.394 s | 512, 512, 512, 512, 512, 512, 512 | 0 LSB | 1000.0004 ns | 8.5 µs | none |
| `reltol` | `.options reltol=1e-4` | neither completed nor timed out: job reclaimed by Spot | — | unavailable | unavailable | unavailable | unknown | `batch_job_interrupted` |

| Profile | Integration method (observed) | `MaxOrder` | `reltol` (observed) | `itl4` | `trtol` | Accepted points |
|---|---|---|---|---|---|---:|
| `default` | TRAPEZOIDAL | 2 | 0.001 | 10 | 7 | 48616 |
| `reltol` | — | — | — | — | — | — |

- **Default profile.** `dev_tie` is 0 at 8.5 µs, inside the inclusive 1 LSB
  bound; `tie_a` is 2.06312 µs and `tie_b` is 7.06312 µs, so the mean period
  is 1000.0004 ns, inside the inclusive 999.9–1000.1 ns bounds. The engine's
  post-transient `option` listing shows the defaults it ran with.
- **`reltol` profile.** The job's harness recorded `running` at 15:44:06Z and
  `interrupted`, "spot reclamation notice received; job did not complete",
  at 16:50:43Z, 3997 s later. The `outputs/` it uploaded hold the staged
  inputs and an empty `report.json`: the runner holds a unit's streams in
  memory until the engine exits, so a unit cut off from outside leaves no
  transcript ([klayout-tools#10199](https://github.com/2AMLogic/klayout-tools/issues/10199)).
  Every readout for this profile is therefore unavailable, and the last
  simulated time is unknown rather than the last printed time. That the card
  took effect is not shown either; no `option` listing was recovered.
- **Diagnostics.** The `default` transcript contains no convergence warning,
  `Timestep too small` message, gmin or source-stepping message or abort
  notice; the only matches for those words are lines of its `option` listing.
  Its stderr stream is empty.

## Comparison with December 21 and with November

| | November 25 reference | December 21, four units on one worker | This retry, alone on one worker |
|---|---|---|---|
| Worker | one unit, klt corner deck | c7i.4xlarge, `num_threads=1`, control block | m7i.4xlarge, `num_threads=1`, control block |
| Engine | ngspice-47, banner 2026-11-13 | ngspice-47, banner 2026-12-07 | ngspice 47 by probe; banner not captured |
| Wall time | 762.564 s | 2329.469 s | 2352.394 s |
| Accepted points | 48,616 | 48,616 | 48,616 |
| `dev_tie`, `tie_a`, `tie_b` | 0, 2.06312 µs, 7.06312 µs | same | same |
| Settled codes 2–8 | not sampled (the deck measured maximum deviation and cadence) | 512 | 512 |

The November deck measured the maximum deviation and the conversion cadence
(`dev_tie`, `tie_a`, `tie_b`). The seven individual code probes were added
for the December comparison, so the settled codes 2 to 8 are December samples
and November has no counterpart for them. The `default` transcript of this run
and the `default` transcript of December 21 are identical apart from the
`Reference value` progress lines: the two December solves are the same solve.

Simulated time in ns at each tenth of the printed progress lines, from
[`read_solver_comparison.py`](read_solver_comparison.py):

| fraction | December 21 `default` | this `default` |
|---:|---:|---:|
| 0.0 | 0.0000 | 0.0000 |
| 0.1 | 400.3020 | 400.3020 |
| 0.2 | 1437.5400 | 1437.5400 |
| 0.3 | 8093.8700 | 8093.8600 |
| 0.4 | 8409.4000 | 8409.3900 |
| 0.5 | 8414.2300 | 8414.2200 |
| 0.6 | 8419.1200 | 8419.1200 |
| 0.7 | 8423.1400 | 8423.1400 |
| 0.8 | 8427.0900 | 8427.0900 |
| 0.9 | 8432.0400 | 8432.0400 |
| 1.0 | 8448.5000 | 8448.5000 |

The `reltol` profile cannot be compared. On December 21 it reached 5.4015 µs
in 2400 s as a co-tenant; here the job ran 3997 s from the harness's
`running` event to the interruption (the engine's own duration is unavailable)
and nothing it printed survived.

## Discrepancies

These are reported before any discussion of policy, as the issue asks.

1. **The `default` profile took about as long alone as it did in December.**
   Alone on an m7i.4xlarge it took 2352.394 s; with three co-tenants on a
   c7i.4xlarge it took 2329.469 s, a ratio of 1.010, and the progress traces
   agree at every tenth. Instance type and co-tenancy both changed between
   the two runs, so these timings do not isolate the effect of co-tenancy;
   they show only that the combined change did not move the wall time. The
   gap to November stands at 3.08× (3.05× in December). Its candidates remain
   co-tenancy, the instance type, the thread count (`num_threads=1` here and
   in December, unset in November), the deck form (a control-block `tran` here
   and in December, klt's generated corner deck in November) and the engine
   build (a banner dated 2026-12-07 in December against 2026-11-13 in
   November; not captured here). This run separates none of them.
2. **One Spot reclaim ended the `reltol` job at 3997 s.** That establishes
   what happened to that job: reclaimed 66.6 minutes in, with one paid launch
   and no readout. It is not evidence of a general limit; a 7080 s budget
   being unreachable on Spot would need evidence of a hard cutoff, and the
   fleet's documentation of a 60 to 70 minute reclaim window is not such a
   measurement here. `klt sim` cannot ask for on-demand
   capacity ([klayout-tools#10198](https://github.com/2AMLogic/klayout-tools/issues/10198)),
   which is the fleet's documented fallback for a deck that needs longer than
   a reclaim interval.
3. **A reclaimed unit leaves no progress trace.** On December 21 a unit killed
   by its own timeout kept a transcript that showed where it was; a unit whose
   instance was reclaimed kept nothing. The 1.11 instance-hours of the
   `reltol` job cannot be turned into evidence either way.

## Comparison with SKY130 DR-023

[DR-023](https://github.com/2AMLogic/sky130-sar-adc/blob/faac3832539b29b2de1b2b6c09ab3557a207d5c2/spec/decision-records/DR-023-full-conversion-transient-solver-policy.md)
motivated these controls; its record is linked from the
[December 21 results](20261221-issue-1270-solver-comparison-results.md#comparison-with-sky130-dr-023).
Nothing in this run changes that comparison. On this GF180 corner the default
profile again shows no error for a different setting to remove, and the
`reltol` remedy still cannot be evaluated, because it has not completed under
either placement.

## Instance-hours and cost

The ruling asked for the instance-hours and cost to be recorded.

| Job | Launched | Ended | Harness `elapsed_seconds` | From launch |
|---|---|---|---:|---:|
| `klt-sim-2483faa8ca74` (`default`) | 15:43:54Z | 16:23:26Z, `done` | 2362 s | 2372 s |
| `klt-sim-a05c3ffc4b48` (`reltol`) | 15:43:54Z | 16:50:43Z, `interrupted` | 3997 s | 4009 s |
| Total | | | 6359 s, 1.766 h | 6381 s, 1.7725 h |

The launch-to-end estimate adds a 120 s allowance for the second instance's
reclaim notice, giving 6501 s, 1.8058 h. It is an estimate from launch and end
times, not a bound on billing: a bound needs evidence of when each instance
stopped accruing charges, which this launcher does not have. The ruling
allowed about four instance-hours.

Both instances were m7i.4xlarge Spot. The last Spot price per availability
zone before the launch, from `describe-spot-price-history`, was USD 0.3557,
0.3716, 0.3754, 0.3790 and 0.5191 per hour; klt does not forward the zone a
job landed in, so the cost is a range over those five.

| Basis | Instance-hours | Spot cost | At the on-demand list rate, USD 0.8064 per hour |
|---|---:|---:|---:|
| Harness clocks | 1.766 | USD 0.63 to 0.92 | USD 1.42 |
| Launch to end, plus a 120 s allowance (estimate) | 1.806 | USD 0.64 to 0.94 | USD 1.46 |

The fleet's own ledger closed the `default` job's record at 16:38:03Z and
held the `reltol` job's record open at 17:55Z. Its `end` records carry the
authoritative `estimated_cost_usd` at the zone's own price; they are readable
with the fleet's operator profile, which this launcher does not hold. Of the
1.766 instance-hours, 0.656 produced a complete measurement and 1.110 produced
none.

## Scope and limits

- One corner of one deck, run once more. Nothing here covers another corner,
  another deck or a repetition of either job.
- The two profiles ran on the same instance type in the same launch, but the
  `reltol` job completed nothing, so "matched" is established for the
  placement and not exercised by a result.
- The `reltol` profile's progress is unknown, not zero: the unit may have
  advanced beyond December 21's 5.4015 µs or not.
- The engine build is identified by the worker's version probe only. The
  banner creation date, which distinguishes December 21's build from
  November's, was not captured for this run.
- Cost is estimated from the public Spot price history and the harness's
  and launch-to-end clocks, not from a bill.

## Not done here

Each of these needs its own decision and is outside this retry's scope:
another attempt at the `reltol` profile, on any capacity; the two Gear
profiles, which the ruling excluded and which return for their own decision;
the cause of the 3.08× slowdown against November; any change to simulation
policy.

The `reltol` job was left as the fleet had it, `interrupted` with its launch
allowance spent, for the fleet's reconcile to close. Nothing was relaunched.

## Reproduce

From the repository root, on a launcher with the pinned PDK, the fleet
provision script and the `batch-runner-submit` profile:

```sh
run_dir=$(mktemp -d)
mkdir -p "$run_dir/src"
git archive b471950cc27cfe011c238a30e023c93d9f3aac7e sim/harness sim/pdk.json \
  sim/sar-logic-timing-gates-tie | tar -x -C "$run_dir/src"
python3 "$run_dir/src/sim/sar-logic-timing-gates-tie/investigations/prepare_solver_comparison.py" "$run_dir/inputs"
python3 sim/sar-logic-timing-gates-tie/investigations/prepare_solver_retry.py "$run_dir/inputs" "$run_dir/retry-inputs"
klt sim "$run_dir/retry-inputs/decks.json" --backend batch --wait-for-capacity 600 \
  -o "$run_dir/results" --format json > "$run_dir/report.json"
```

A blocking run waits up to the request's poll bound; `--submit-only` followed
by `--attach "$run_dir/results/batch-shards.json"` collects the same report.
To read this run's stored bytes:

```sh
klt artifact get manifests/artifacts/sar-logic-timing-gates-tie-20261221-solver-retry-2483faa8ca74.manifest.json --all -o <dir>
python3 sim/sar-logic-timing-gates-tie/investigations/read_solver_comparison.py \
    <dir>/sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-retry-2483faa8ca74
```
