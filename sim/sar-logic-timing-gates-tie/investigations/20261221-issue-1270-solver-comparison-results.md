# Solver comparison at `sf_27c_2.97v`: one of four profiles completed

**Re-run 2026-12-21 under the operator's ruling.** The `default` and `reltol`
profiles ran again, isolated on one worker each with a 7200 s bound: the
default control completed alone in 2352 s and reproduced this record's
default result, and the `reltol` job was reclaimed by Spot before any
readout. See [the retry results](20261221-issue-1270-solver-retry-results.md).

**Measured 2026-12-21 on fleet job `klt-sim-476e430d0ca5`.** The default
profile completed the 8.5 µs transient in 2329 s. It settled at code 512 on
conversions 2 to 8, with a maximum deviation of 0 LSB and a five-interval mean
period of 1000.0004 ns, and it matched the November reference on everything
November measured. The other three
profiles were killed at the 2400 s budget before reaching any measurement.
`reltol=1e-4` alone was still advancing, at 5.4015 µs. `method=gear`, alone
and with `reltol=1e-4`, crossed the clock's rising edge (62.5 ns, 100 ps rise,
complete at 62.6 ns) and then advanced slowly: their last printed times were
63.0473 ns and 63.0327 ns, and they covered 36 ps and 26 ps in the last 1680 s
and 1200 s of their budgets. Whether either would leave that slow region with
a longer budget is not established. For this corner the settled code and the mean period are therefore
known under the defaults only. No change to simulation policy is proposed.
[Per-run record and stored evidence](../campaigns/20261221-solver-comparison-476e430d0ca5.md)

## What ran

The request staged on December 4
([wrappers, digests and replay command](20261204-issue-1270-solver-comparison.md))
was submitted unchanged: `decks.json` with sha256
`e5c6221c9c3797734af38e38542b4ec1ee37a671023f1f154cb26618a25231c0`, four
wrapper decks that differ by one `.options` card each, 2400 s per unit, the
four units concurrent on one c7i.4xlarge Spot worker. All seven input digests
matched the December 4 record before submission. Each worker's `unit.json`
names the deck it ran and confirms the staged fragment and model files. The
fleet ran ngspice 47 with `set num_threads=1` and reported
`runner_compatibility: match`. The dry run and the live request are the same
request file.

## Per-run record

| Profile | Extra card | Completed | Duration | Settled codes, conversions 2–8 | Maximum deviation | Five-interval mean period | Last simulated time | Solver diagnostic |
|---|---|---|---:|---|---|---|---|---|
| `default` | none | yes, 8.5 µs | 2329.469 s | 512, 512, 512, 512, 512, 512, 512 | 0 LSB | 1000.0004 ns | 8.5 µs | none |
| `reltol` | `.options reltol=1e-4` | no, killed at 2400 s | 2400.005 s | unavailable | unavailable | unavailable | 5.40149 µs (last printed) | `timeout` |
| `gear` | `.options method=gear` | no, killed at 2400 s | 2400.004 s | unavailable | unavailable | unavailable | 63.0473 ns (last printed) | `timeout` |
| `reltol-gear` | `.options reltol=1e-4 method=gear` | no, killed at 2400 s | 2400.004 s | unavailable | unavailable | unavailable | 63.0327 ns (last printed) | `timeout` |

- **Default profile.** `dev_tie` is 0 at 8.5 µs, inside the inclusive 1 LSB
  bound; `tie_a` is 2.06312 µs and `tie_b` is 7.06312 µs, so the mean period is
  1000.0004 ns, inside the inclusive 999.9–1000.1 ns bounds. The engine's
  post-transient `option` listing shows what "defaults" were: trapezoidal
  integration, `MaxOrder` 2, `reltol` 0.001, `itl4` 10, `trtol` 7. The
  transient accepted 48,616 points.
- **Killed profiles.** The measurements and the `option` listing run after
  `tran`, so a killed unit printed neither. The card in the table is what its
  deck requested. That the cards took effect is inferred, not echoed: the two
  Gear units behave alike and unlike the two trapezoidal units, and `reltol`
  separates from `default` inside the first conversion, on decks that are
  byte-identical but for that card.
- **Diagnostics.** No transcript contains a convergence warning, a
  `Timestep too small` message, a gmin or source-stepping message or an abort
  notice. The only matches for those words are lines of the default unit's
  `option` listing. Each unit's stderr stream is empty. A killed unit prints
  no point count.

## How far the killed units got

While a control-block `tran` runs, ngspice's front end prints
`Reference value : <time>`, the simulated time in seconds, at a wall-clock
cadence, so a killed unit's transcript is a progress trace. Three observations
fix that reading. In the completed unit the sequence never decreases and ends
at 8.4485 µs, one print interval short of the 8.5 µs stop. Two transients of
very different cost per point, run on the launcher, printed at the same rate:
21 lines for 3,000,008 points in 5.33 s and 37 lines for 300,008 points in
9.57 s. In this job all four units printed at 0.357 to 0.363 s per line while
covering simulated time at very different rates.

The tables below are the output of
[`read_solver_comparison.py`](read_solver_comparison.py) on the stored run.
The first gives simulated time in ns at each tenth of a unit's printed lines.
The second estimates, from a uniform cadence, the wall second at which a row
first printed a time at or beyond the last time a column printed.

| fraction | `default` | `reltol` | `gear` | `reltol-gear` |
|---:|---:|---:|---:|---:|
| 0.0 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| 0.1 | 400.3020 | 402.4770 | 0.4211 | 0.4206 |
| 0.2 | 1437.5400 | 1400.0000 | 0.4254 | 0.4260 |
| 0.3 | 8093.8700 | 1403.6600 | 63.0112 | 0.4371 |
| 0.4 | 8409.4000 | 2402.3200 | 63.0208 | 31.3824 |
| 0.5 | 8414.2300 | 2405.7600 | 63.0268 | 63.0070 |
| 0.6 | 8419.1200 | 3401.8700 | 63.0311 | 63.0136 |
| 0.7 | 8423.1400 | 3405.3200 | 63.0352 | 63.0200 |
| 0.8 | 8427.0900 | 4401.6600 | 63.0395 | 63.0243 |
| 0.9 | 8432.0400 | 4404.9700 | 63.0438 | 63.0288 |
| 1.0 | 8448.5000 | 5401.4900 | 63.0473 | 63.0327 |

| unit ↓ reaches → | `default` | `reltol` | `gear` | `reltol-gear` |
|---|---:|---:|---:|---:|
| `default` | 2329 | 604 | 20 | 19 |
| `reltol` | not reached | 2399 | 27 | 27 |
| `gear` | not reached | not reached | 2398 | 1542 |
| `reltol-gear` | not reached | not reached | not reached | 2397 |

## Discrepancies

These are reported before any discussion of policy, as the issue asks.

1. **Gear crossed the 62.5 ns edge, then advanced very slowly just after it.**
   The clock is `pulse(0 {vdd_val} 0 100p 100p 31.25n 62.5n)` and
   `tie_start` is high until 125 ns, so the rising edge at 62.5 ns is the
   second rising edge; with its 100 ps rise the transition ends at 62.6 ns.
   `gear` printed 63.0112 ns at 30% of its budget and 63.0473 ns as its last
   printed time: 36 ps in the remaining 1680 s. `reltol-gear` printed
   63.0070 ns at 50% and 63.0327 ns as its last printed time: 26 ps in the
   remaining 1200 s. Both last printed times are about 0.43 to 0.45 ns past
   the end of the edge, so both units crossed it. These are the last printed
   times, not the times at which the units were killed; the transcript does
   not show how far each had come in the last print interval. The two
   trapezoidal units passed both of those times within 27 s. Each Gear unit
   also crawled once before, between 0.42 ns and 0.44 ns just after the edge at
   time zero, and then moved on. Whether either Gear unit would progress beyond
   the slow region after 62.6 ns, or abort, with more time is not established.
2. **`reltol=1e-4` alone needs more than the budget on this worker.** It was
   killed at 5.4015 µs of 8.5 µs. Reaching that time took it 2399 s and took
   `default` an estimated 604 s, in the same job on the same worker. From 40%
   of its budget onward it advanced one conversion, 1000 ns, per 0.2 of its
   budget, about 480 s. `default` passed conversions 2 to 8 in one tenth of
   its budget, about 230 s. Both units were at about 400 ns a tenth of the
   way through their budgets. `reltol` was then just past 1.4, 2.4, 3.4 and
   4.4 µs at 30%, 50%, 70% and 90% of its budget: one slow window per
   conversion, where `default` has none.
3. **The default unit took 3.05 times November's wall time for the same
   solve.** 2329.469 s against 762.564 s, with the same 48,616 accepted points
   and the same `dev_tie`, `tie_a` and `tie_b`
   ([November record](../records/20261125-193834-c361768.md); November printed
   the period as `1.00000e+03`, which is 1000.0004 ns at its six digits). The
   two runs differ in four ways this comparison cannot separate:
   - four units shared the worker here; November's ran alone;
   - these decks set `num_threads=1`; November's request set no thread count;
   - these decks run `tran` from a `.control` block and save four vectors;
     November's was klt's generated corner deck;
   - the worker's ngspice 47 is a different build. Its banner is dated
     2026-12-07 here and 2026-11-13 in November's report, which records the
     binary sha256 `e12148baf532d879d2e2053cecc5b498680bd4156a0dc3f69ce4f83e741e1314`;
     this run's report carries no binary hash. The version label is the same.

The ratios in discrepancies 1 and 2 are between units of one job and do not
depend on discrepancy 3. Any comparison of an absolute wall time with November
does. If the same factor applied to all four units, their 2400 s would equal
about 790 s under November's conditions. That is an assumption, not a
measurement.

## Comparison with SKY130 DR-023

[DR-023](https://github.com/2AMLogic/sky130-sar-adc/blob/faac3832539b29b2de1b2b6c09ab3557a207d5c2/spec/decision-records/DR-023-full-conversion-transient-solver-policy.md)
motivated these controls. On the SKY130 full-conversion deck, also on
ngspice-47, all four profiles completed, and the default profile produced a
438 LSB error on conversion 9 of the coherent-sine capture that either
setting removed (DR-023 was `proposed` at the pinned commit). Its like-for-like
costs on the DC fragment were: `default` 76 s, `gear` alone 0.97×, `reltol`
alone 1.49×, both 1.66×.

| | SKY130 full-conversion, DR-023 | GF180 exact-tie `sf_27c_2.97v`, this run |
|---|---|---|
| `default` | completes; 438 LSB error on conversion 9 | completes; 0 LSB, 1000.0004 ns |
| `reltol` alone | completes; error removed; 1.49× | killed at 2400 s at 5.4015 µs; about 4× `default` to that time |
| `gear` alone | completes; error removed; 0.97× | killed at 2400 s at 63.047 ns |
| both | completes; error removed; 1.66× | killed at 2400 s at 63.033 ns |

On this GF180 corner the default profile shows no error for a different
setting to remove, and neither remedy can be evaluated, because neither
completes. The SKY130 cost ratios do not carry over to this deck.

## Scope and limits

- One corner of one deck, run once. Nothing here covers another corner,
  another deck or a repetition of this job.
- The four units shared one worker. A wall-time ratio is a statement about
  units of this job.
- A killed unit's last printed time is where it was within one print
  interval of the kill.
- Wall seconds in the second table are estimates from a uniform cadence,
  0.357 to 0.363 s per line in this job. The cadence was 0.25 s per line on
  the launcher, so it is a property of the machine, not a constant.
- For the killed profiles the engine never echoed the requested settings, and
  no timepoint count exists.

## Not done here

Each of these needs its own decision and is outside this comparison's scope:
a different budget or placement for the three profiles that did not complete;
the cause of the slow Gear progress after the 62.5 ns edge; the cause of the 3.05×
slowdown against November.

## Reproduce

The request is replayed with the command in the
[December 4 record](20261204-issue-1270-solver-comparison.md). To read this
run's stored bytes from the repository root:

```sh
klt artifact get manifests/artifacts/sar-logic-timing-gates-tie-20261221-solver-comparison-476e430d0ca5.manifest.json --all -o <dir>
python3 sim/sar-logic-timing-gates-tie/investigations/read_solver_comparison.py \
    <dir>/sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-comparison-476e430d0ca5
```
