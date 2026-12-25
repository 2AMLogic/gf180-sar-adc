# Issue #1320 — expected-code reference of the functional gate deck: matched A/B at `ss_125c_2.97v`

Status: **evidence for [DR-0058](../../../spec/decision-records/DR-0058-functional-deck-expected-code-reference.md).**
The instrument changed (`design/sar-logic/gen_sar_logic.py` `_loop(expected_ref="captured")`,
selected by `gen_sar_ctrl_gates_tb.EXPECTED_REF`). Both arms keep the original 10 kΩ / 1 pF
load on each sampling-control output. The [local extract](20261210-issue-1320-expected-code-reference.log.txt)
covers both loops through conversion 2 in six probes. The
[partial fleet extract](20261210-issue-1320-expected-code-reference.fleet-partial.txt)
covers 40 of 45 units for the earlier candidate that removed those loads.
The 45-point `sim/` record for the load-matched candidate is still owed.

## The two arms

Both are the same controller gate netlist, stimulus, loads, PVT settings and clock card, and
both are built from the generator rather than kept as files. The clock is the pinned
explicit-edge card of issue #854 / DR-0054
(`20261210-issue-854-explicit-clock.py`, `with_explicit_clock`):

| arm | deck | deck sha256 | with the clock card |
|---|---|---|---|
| baseline | `functional_gates(pdk, expected_ref="delayed")` = the deck committed at `0804c112` | `dc0bfdfd…eedb` | `3a386afecccf3c537f18bfff5e6681341ceeac3d4ff1e24fbd66a2bc2a1a914c` |
| candidate | `functional_gates(pdk, expected_ref="captured")` | `3d813847cac9ce72f1191884e643260a637f76a1ffd8588eb4debb65e1eba228` | `ad16b106522bd02af2b0d1bc6a8bff9aa111506befac3d1cbec4437cf996bf91` |

The baseline's hash with the clock card is the one issue #1320 names, and
`sim/tests/test_sar_ctrl_gates_tb.py` (`ExpectedCodeReferenceBaselineTests`) re-derives it from
the generator so no second copy of the deck exists. The same test class takes the line
difference between the arms. The candidate replaces the two delayed sampling switches in
each loop with a five-element retained copy. The RC load lines match byte for byte.
The header gains eight comment lines. `tb.json` is byte-identical on both sides
(sha256 `a9e8b4e7…94a9`).

## What was run

Single corner, local, ngspice-47, one thread, one save list for every run:

```sh
NODES=df_drdy,df_code,df_exp,se_shp,se_shxp,df_shp,df_shn,df_shxp,df_shxn,se_samp_tp_n,se_drdyg,df_samp_tp_n,df_drdyg
python3 design/sar-logic/flow/probe_code_readout.py sar-logic-functional-gates \
  --tag se --corner ss --temp 125 --vdd 2.97 --until 2.15u \
  --netlist <arm>.spice --nodes $NODES --keep <dir> [--max-step 1n]
```

`--tag se` supplies the `se` core table. The `--nodes` list adds the `df` loop's
`drdy`, `code` and `exp`, plus both loops' sampling controls and delayed scoring
gate voltages. `--max-step` sets the transient's maximum step. Run the six probes with
`SAR_LOGIC_SIM_AB=1 python3 -m unittest discover -s sim/tests -t sim/tests -p test_probe_code_readout.py`
(`ExpectedCodeReferenceAbTests`; `sim/selftest.sh` sets the variable).

## Findings

1. **The baseline reproduces the code error.** At conversion 2 (the first the manifest
   scores), the baseline holds 21.8516 LSB at 20 ns and 21.8640 LSB at 1 ns. Its reference
   reads 22.0406 LSB at both steps. The reference bias is +0.1890 and +0.1767 LSB,
   respectively. Both loops report expected 22 and converted 21.
2. **The retained copy corrects the code at the original sampling edge.** At 1 ns
   the interpolation of the falling `samp_tp_n` mid-rail crossing is 1335.570 ns
   for both arms and both loops. They hold the same 21.8640 LSB sample. The captured
   reference reads code 21 and its largest scored deviation from the hold node is
   below 8e-7 LSB (DR-0058's limit is 1e-4 LSB). At 20 ns the interpolated edge is
   1335.543 ns in the baseline and 1335.694 ns in the candidate, which holds
   21.8764 LSB. The switch takes its sample from the accepted timepoint grid.
   Removing the original RC branch advanced the edge by 21.814 ns.
   [Reviewer's three-arm probe](https://github.com/2AMLogic/gf180-sar-adc/pull/1322#issuecomment-7595812036)
3. **The regression uses the deck's scoring gate.** It includes every accepted
   point at which both `drdy` and `drdyg` exceed `vdd/2`. For conversion 2 at 1 ns
   it includes 89 points per loop, starting at 2063.952 ns. Every scored point
   in the restored-load candidate agrees across the reference, the held sample
   and the converter output. Raw `drdy` falls through the threshold at
   2125.882 ns and closes the gate. In the next acquisition, the live hold
   node reads 34.8525 LSB while the copy still reads 21.8640 LSB.
4. **The buffered copy isolates the hold node.** An early unbuffered attempt
   charge-shared the stale copy into the real sample, shifting it from 21.87
   to 12.23 LSB. The generator tests pin both the hold-node connections and
   the sampling-control RC loads.
5. **The offset probe covers a sample just below code 22.** A +0.1190 LSB
   probe-only offset parks conversion 2 at 21.99538 LSB at 20 ns and
   21.98298 LSB at 1 ns. The held sample, reference and converter read code
   21 throughout the scored window in both loops. Changing the decoded
   converter code at the first scored point of the 1 ns candidate or at
   an interior point of its offset trace caused the corresponding assertion
   to fail in each loop.

## Decomposition of the baseline bias (2026-12-23)

Two further probes of the delayed arm (deck sha256 `3a386afe…a914c`), local, ngspice-47,
`ss_125c_2.97v`, SE loop, the sample scored as conversion 2, with the second run adding `--max-step 1n`:

```sh
python3 design/sar-logic/flow/probe_code_readout.py sar-logic-functional-gates \
  --tag se --corner ss --temp 125 --vdd 2.97 --until 1.45u --netlist <baseline>.spice \
  --nodes se_shp,se_shxp,se_vinp,se_samp_tp_n,se_sampd --keep <dir> [--max-step 1n]
```

Times are linear interpolations of the printed table. "Input time" is when the `se_vinp`
ramp equals the value the hold node or reference retained.

| quantity (ns) | 20 ns | 1 ns |
|---|---|---|
| `samp_tp_n` falls through 90 % / 50 % / 10 % | 1313.85 / 1335.54 / 1383.91 | 1313.85 / 1335.57 / 1383.94 |
| `se_sampd` falls through mid-rail | 1346.10 | 1346.08 |
| input time of the real hold | 1334.48 | 1335.25 |
| input time of the reference | 1346.29 | 1346.29 |
| reference minus real | 11.81 | 11.04 |

The bias is the RC copy's mid-rail lag (10.56 / 10.51 ns), plus the reference freezing
0.19 / 0.20 ns after its crossing, plus the real sampler freezing 1.07 / 0.32 ns before
its own. The lag exceeds the 6.93 ns step response because `samp_tp_n` falls slowly.

## Fleet grid for the earlier candidate without the sampling-control RC loads

The earlier candidate was submitted as a 45-point grid on the batch fleet
(`20261210-165554-b7b0dc7`, launched 16:55:52 UTC on `b7b0dc77`, clean tree; fragment
sha256 `2735e93c…`, the manifest above). **It did not complete.** Five units did not
finish — one two-unit shard refused for fleet capacity (`batch_no_capacity`,
`ff_27c_2.97v` and `ff_125c_2.97v`), one unit killed at the per-unit timeout
(`ss_-40c_3.63v`, > 1700 s), two on a Spot instance the fleet reclaimed
(`fs_27c_3.63v`, `fs_125c_3.63v`) — so the harness exited 3 and wrote no
`sim/` record. The 40 completed units are kept as an extract, not as a record:
`20261210-issue-1320-expected-code-reference.fleet-partial.txt` (all 17 manifest
measurements per corner, reduced with `tb.json`'s own `measure` expressions, and each
missing unit's klt diagnostic). **The 45-point record the issue asks for is still
owed.**

Comparison of those 40 units with baseline `20261210-110820-cc9f63b`:

- **Code error for the earlier candidate.** All four `err_*` extrema are 0 at every completed
  unit. `err_se_max`, `err_df_max` and all four `code_*` witnesses are identical to the
  baseline's at 40 of 40; `err_se_min` and `err_df_min` are identical at 39 of 40, the
  exception being `ss_125c_2.97v`: −1 → 0 in both loops.
- **Timepoint-sensitive measurements.** The earlier deck dropped a sampling-control load,
  and the solver uses different accepted timepoints. The measured differences include the
  `MAX` of a sub-nanosecond hazard (`sw_conflict_*`, `nside_*`) and duty-cycle averages
  (`acq_window_ns`, `iso_gap_*`) sampled on a grid of at most 20 ns. Largest
  differences over the 40 units: `sw_conflict_se` 2.3 %, `nside_cells_se` 34.9 % (on a
  0.05 scale against a 0.1 bound), `sw_conflict_df` 12.3 %, `nside_cells_df` 1.08 %,
  `acq_window_ns` 5.9 %, `iso_gap_ns` / `iso_gap_df_ns` 18.6 %, `conv_period_ns`
  9e-5 %, `iso_skew_ns` 0.0013 ns absolute.
- **Duty-cycle measurements.** The earlier candidate's
  `acq_window_ns` / `iso_gap_ns` sit within 0.5 ns of nominal (187.2–187.4 ns /
  62.9–63.4 ns) at nearly every corner, where the baseline's spread is 177.0–197.2 ns /
  53.3–73.3 ns. The runs differ in load, job shape and accepted timepoints. The
  load-matched candidate still needs comparable fleet measurements.
- **One adverse status change, disclosed.** `nside_cells_df` (bound 9.1, issue #1319's
  above-rail overshoot) reads 9.07235 → 9.17069 at `ss_125c_3.30v`: passing in the
  baseline, failing in this run. It fails at the same four other corners in both. This
  run cannot isolate the effects of sampling-control load and timepoint placement on the
  overshoot peak. The load-matched 45-point run owes that comparison.

Taking the record: the baseline's job shape — one unit per job, `--timeout 3300` (the
slowest unit here needed more than 1700 s) — with concurrency bounded for the shared
`BATCH_MAX_VCPU` and `--capacity-retries` set. Expect 70–90 minutes of fleet time with
the budget free; the completed units took 883–1428 s each (median 1061 s).

## Not done

* The 45-point `sim/` record (above): the issue's third criterion is open.
* A second 45-point **baseline** fleet record from this branch. The matched baseline
  measurement is `20261210-110820-cc9f63b` (PR #1321): same fragment hash, same manifest
  hash, same thread and retention settings, but taken five hours earlier and with a
  different job shape than this run.
* The baseline arm on the offset ramp and a repeat of issue #1320's full-deck 64.3 µs
  local baseline probe.
* The retained copy on any deck other than the functional gate deck (DR-0058, last
  alternative).

## Note (2026-12-16): after merging `main`

This record was written before DR-0054's explicit-edge clock card was merged into the generator.
The `with_explicit_clock` helper cited above no longer exists: `20261210-issue-854-explicit-clock.py`
is now `main`'s `pulse|pwl` two-arm script, and `functional_gates(pdk, expected_ref="delayed")` emits the
explicit-edge deck directly. Its SHA-256 is `3a386afe…a914c`, the same baseline hash named above. The
measurements in this record are unchanged.
