# Issue #1320 — expected-code reference of the functional gate deck: matched A/B at `ss_125c_2.97v`

Status: **evidence for [DR-0055](../../../spec/decision-records/DR-0055-functional-deck-expected-code-reference.md).**
The instrument changed (`design/sar-logic/gen_sar_logic.py` `_loop(expected_ref="captured")`,
selected by `gen_sar_ctrl_gates_tb.EXPECTED_REF`); no controller, stimulus, load, bound or
scoring window did. Evidence extract:
`20261210-issue-1320-expected-code-reference.log.txt` — both loops' `drdy` windows through
conversion 2 for six local probes, and
`20261210-issue-1320-expected-code-reference.fleet-partial.txt` — the candidate on the
batch fleet, 40 of 45 units. Both are extracts, not full per-timestep dumps; the
45-point `sim/` record is still owed.

## The two arms

Both are the same controller gate netlist, stimulus, loads, PVT settings and clock card, and
both are built from the generator rather than kept as files. The clock is the pinned
explicit-edge card of issue #854 / DR-0054
(`20261210-issue-854-explicit-clock.py`, `with_explicit_clock`):

| arm | deck | deck sha256 | with the clock card |
|---|---|---|---|
| baseline | `functional_gates(pdk, expected_ref="delayed")` = the deck committed at `0804c112` | `dc0bfdfd…eedb` | `3a386afecccf3c537f18bfff5e6681341ceeac3d4ff1e24fbd66a2bc2a1a914c` |
| candidate | the committed deck at `129b5a20` | `86643bd5b1d3c52458e0eb251349906826e668d6ddb9fa29a5f1defe712b3ee0` | `2735e93c70fb96a205e917a5476f9f2d1659ae148d6607291ea2893879f3b570` |

The baseline's hash with the clock card is the one issue #1320 names, and
`sim/tests/test_sar_ctrl_gates_tb.py` (`ExpectedCodeReferenceBaselineTests`) re-derives it from
the generator so no second copy of the deck exists. The same test class takes the line
difference between the arms: the candidate removes exactly the two delayed samplers (four
elements each) and adds exactly the two retained copies (five elements each) plus eight
comment lines. `tb.json` is byte-identical on both sides (sha256 `a9e8b4e7…94a9`).

## What was run

Single corner, local, ngspice-47, one thread, one save list for every run:

```sh
NODES=df_drdy,df_code,df_exp,se_shp,se_shxp,df_shp,df_shn,df_shxp,df_shxn
python3 design/sar-logic/flow/probe_code_readout.py sar-logic-functional-gates \
  --tag se --corner ss --temp 125 --vdd 2.97 --until 2.15u \
  --netlist <arm>.spice --nodes $NODES --keep <dir> [--max-step 1n]
```

`--tag se` supplies the `se` core table; the `df` loop's own `drdy`/`code`/`exp` ride on
`--nodes`, so one run reads both loops. `--max-step` (added for this issue) rewrites the
transient's maximum step and nothing else. The same six probes run as a regression:
`SAR_LOGIC_SIM_AB=1 python3 -m unittest discover -s sim/tests -t sim/tests -p test_probe_code_readout.py`
(`ExpectedCodeReferenceAbTests`; `sim/selftest.sh` sets the variable).

## Findings

1. **Reproduces the failure, and it is the reference.** At conversion 2 (the first the
   manifest scores) the baseline holds 21.8516 LSB, its reference reads 22.0406 LSB, and it
   reports expected 22 against converted 21 — `err = -1` — in both loops. The converted code
   is the ideal code of the real hold node in every run of either arm: the converter is right.
   The discarded conversion 1 misreads the same way (5.8541 held, 6.0406 referenced).
2. **The bias is the ramp rate times the reference's delay, and it moves with the solver.**
   `samp_tp_n` crosses mid-rail at 1334–1335 ns; the delayed copy at ≈1346 ns. The reference
   freezes at 22.0406 LSB at both maximum steps, the real sample at 21.8516 LSB at
   20 ns and 21.8640 LSB at 1 ns, so the bias is 0.1890 and 0.1767 LSB. An ideal switch
   has no breakpoint: the hold node takes the input's value at the midpoint of the last
   accepted step before it opens (21.8137 + 4.7384 ns / 2 × 0.016 LSB/ns = 21.8516).
3. **The retained copy is the hold node.** In every scored window of the candidate, both
   loops, at 20 ns and at 1 ns (1721 vs 3208 accepted timepoints to 2.15 µs; the baseline
   1739 vs 3207), `max |reference − hold|` is 7.8e-7 LSB, reference and hold quantize to one
   code at every timepoint of the window, and the settled code is that code. DR-0055's limit is
   1e-4 LSB.
4. **The copy never sees the next acquisition.** At the window's closing edge (≈2126.7 ns)
   `samp_tp_n` has risen and the hold node re-acquires (21.52 → 34.45 LSB) while the copy
   still reads 21.5183 LSB: the copy is closed only while `samp_tp_n` *and* `drdy` are both
   below the switch threshold, which is exactly while the real sampler is open.
5. **An unbuffered copy is not neutral.** The first form connected the copy's capacitor to
   the hold node and charge-shared the stale copy into the real sample: 21.87 LSB read back as
   12.23, converted as 12. The copy now tracks a B-source buffer; the hold node's connections
   are the delayed deck's (its sampler and capacitor), which
   `test_sar_logic_netlist.py` asserts on the generator's output.
6. **A sample at a code boundary still quantizes to one code.** With a probe-only ramp offset
   of +0.4807 LSB (`candoff` in the extract) the conversion-2 sample parks at **21.9990 LSB,
   0.0010 below code 22**, in both loops and at both maximum steps: expected 21, converted 21,
   bias 7.9e-7 LSB. The baseline's +0.19 LSB would read that sample as code 22.
7. **The two arms do not share an accepted-timepoint grid**, so the real sample itself
   differs between them (21.85 vs 21.52 LSB): the ideal sampler's aperture is quantized the
   same way (finding 2). That is why the reference must follow the hold node rather than
   re-sample the input, and why this A/B asserts each arm's expected code against that arm's
   own hold node instead of comparing converted codes across arms.

## Fleet grid: candidate against the matched baseline (partial: 40 of 45 units)

The candidate arm was submitted as the full 45-point grid on the batch fleet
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

What the 40 units do and do not show, against `20261210-110820-cc9f63b`:

- **The fix holds on the fleet.** All four `err_*` extrema are 0 at every completed
  unit. `err_se_max`, `err_df_max` and all four `code_*` witnesses are identical to the
  baseline's at 40 of 40; `err_se_min` and `err_df_min` are identical at 39 of 40, the
  exception being `ss_125c_2.97v`: −1 → 0 in both loops.
- **The other checks are not digit-for-digit comparable between the two runs**, and
  this A/B cannot make them so. The arms' decks do not share an accepted-timepoint
  sequence (finding 7), and the remaining checks are instruments of that sequence: the
  `MAX` of a sub-nanosecond hazard (`sw_conflict_*`, `nside_*`) and duty-cycle averages
  (`acq_window_ns`, `iso_gap_*`) sampled on a grid of at most 20 ns. Largest
  differences over the 40 units: `sw_conflict_se` 2.3 %, `nside_cells_se` 34.9 % (on a
  0.05 scale against a 0.1 bound), `sw_conflict_df` 12.3 %, `nside_cells_df` 1.08 %,
  `acq_window_ns` 5.9 %, `iso_gap_ns` / `iso_gap_df_ns` 18.6 %, `conv_period_ns`
  9e-5 %, `iso_skew_ns` 0.0013 ns absolute.
- **One difference is systematic and is not explained here.** The candidate's
  `acq_window_ns` / `iso_gap_ns` sit within 0.5 ns of nominal (187.2–187.4 ns /
  62.9–63.4 ns) at nearly every corner, where the baseline's spread is 177.0–197.2 ns /
  53.3–73.3 ns. That is how the duty-cycle averages landed on the two grids, not corner
  physics: locally the two arms' `drdy` windows open and close on the same nanosecond
  (2063.5 / 2125.7 ns at `ss_125c_2.97v`). A same-day baseline re-run would separate a
  deck effect from drift between the 11:08 and 16:55 fleet runs.
- **One adverse status change, disclosed.** `nside_cells_df` (bound 9.1, issue #1319's
  above-rail overshoot) reads 9.07235 → 9.17069 at `ss_125c_3.30v`: passing in the
  baseline, failing in this run. It fails at the same four other corners in both. This
  run does not establish whether that is the overshoot peak sampled on a different grid
  or a real move; until the matched 45-point record does, "no regression on the existing
  checks" is **not** claimed.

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
* The baseline arm on the offset ramp (in the `se` loop it does not cross there on its
  own timepoint grid: 22.3323 held, 22.5213 referenced, both code 22), and the whole-deck
  64.3 µs local probe that reads −1 on all 64 conversions (issue #1320's own
  measurement, not repeated here).
* The retained copy on any deck other than the functional gate deck (DR-0055, last
  alternative).
