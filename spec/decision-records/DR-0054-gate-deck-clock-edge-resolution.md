# DR-0054: The gate-level functional deck's clock is written with explicit edge times — the −40 °C "sequencing failures" were the solver stepping over the testbench's own clock edges, and the controller RTL is not changed

- **Status**: proposed — requires operator sign-off
- **Date**: 2026-12-10
- **Decided by**: Builder agent, issue #854
- **Supersedes**: none — first record for this decision. It moves no
  window and no bound of [DR-0027](DR-0027-gate-decode-one-hot-hazard-budget.md),
  [DR-0030](DR-0030-functional-deck-acquisition-isolation-bounds.md),
  [DR-0031](DR-0031-power-up-first-conversion-validity.md),
  [DR-0046](DR-0046-one-hot-checks-power-up-window.md) or
  [DR-0048](DR-0048-nside-witness-above-rail-attribution.md); it corrects one
  premise of DR-0048 (see Consequences).
- **Superseded by**: (none while this record stands)
- **Related**: #854 (this record's own issue), #844 (the characterisation),
  #910 / PR #912 (the above-rail facet, DR-0048), PR #1311, PR #1316, PR #1317
  (the ring, trial-latch and clock-source increments; #1317 holds the matched
  clock A/B and the clock-only control this record rests on:
  `sim/sar-logic-functional-gates/investigations/20261210-issue-854-cold-hold-paths.md`),
  sim records
  [`20261116-012005-d0b5171`](../../sim/sar-logic-functional-gates/records/20261116-012005-d0b5171.md)
  (the failing baseline) and
  [`20261210-110820-cc9f63b`](../../sim/sar-logic-functional-gates/records/20261210-110820-cc9f63b.md)
  (the first complete 45-point grid of this deck), #1319 and #1320
  (the remaining select-sum and code-error failures), and
  `sim/sar-logic-functional-gates/investigations/20261210-issue-854-full-grid-residue.md`
  (the single-corner probe output behind this record's residue paragraphs).

## Context

Record `20261116-012005-d0b5171` (PR #843 for #779) put this deck's first
−40 °C data on the **unmodified** controller and failed three cold points:
`tt_-40c_3.30v` (the phase ring leaves one-hot and stays off it: `err_se_max`
523, `err_se_min` −513, `nside_cells_df` 15.56, `conv_period_ns` 992.045),
`sf_-40c_3.30v` (the sequencer stops after seven conversions: `tdr_b` never
fires, the point is an ERROR) and `ss_-40c_3.30v` (`err_se_max` 15 at
conversion 3). #844 characterised them; #854 was filed to change the RTL —
one-hot ring enforcement first, a Gray-coded sequencer later.

PR #1317 separated the clock from the logic. With **only** the clock card
rewritten — the same 62.5 ns period, 100 ps rise and fall and 31.25 ns high
plateau, as a PWL card with each edge's corner times written out — all three
failures cleared in matched short probes on the unmodified controller, and
the stored traces show why: at each failing edge the simulator's first
accepted timepoint after the clock edge landed **after the whole 100 ps
ramp**, so a real standard-cell flip-flop evaluated a D input that had
already moved. On a resistor fed by this clock alone, 64 of the 1,031 rising
edges before 64.5 µs had no accepted point inside the ramp with `pulse(...)`
and none were missed with the explicit card. A 1 ns and a 0.5 ns maximum
step gave the same answer as the explicit card at TT and SS. That is a
property of the deck's `tran 20n 64500n 0 20n` interacting with an
independent source's edges, not of `sar_ctrl.v`.

What PR #1317 lacked was full-deck evidence: its probes covered 4.1–8.2 µs
windows, and its fleet submission stopped on a worker without an artifact
broker. Record `20261210-110820-cc9f63b` is that evidence: the complete
45-point grid (5 processes × 3 temperatures × 3 supplies), 64.5 µs each, on
the batch fleet, 45 of 45 points completed.

## Decision

**The testbench clock, and nothing else. No silicon change, no bound change.**

1. **The functional gate deck's clock is written with explicit edge
   times.** In `sim/sar-logic-functional-gates/testbench/
   tb_sar_logic_functional_gates.spice` the `vclk` card is the waveform every
   other deck emits from `pulse(...)`, expressed as the four corner times of
   each period (`design/sar-logic/gen_sar_logic.py`,
   `explicit_edge_clock()`; emitted by
   `design/sar-logic/flow/gen_sar_ctrl_gates_tb.py`). The card spans the
   manifest's own transient stop time, and `sim/tests/
   test_sar_ctrl_gates_tb.py::ExplicitClockTests` pins three things: the
   card is the `pulse(...)` card's own corner times, it covers the `tran`
   window, and in ngspice, on a 1 kΩ resistor under the deck's `tran` line,
   each of the 1,031 rising edges after t = 0 gets an accepted timepoint `t`
   with `k·period < t ≤ k·period + 100 ps` with the explicit card, where some
   of the `pulse(...)` card's rising edges get none. The test counts rising
   edges only and accepts a sample at the ramp endpoint; falling edges and
   strictly interior samples are not tested.
2. **The controller is not changed.** `design/sar-logic/rtl/sar_ctrl.v`, the
   committed gate netlists and their synthesis, equivalence, STA and
   post-route records stand as they are. The ring-hardening and
   Gray-sequencer candidates are **not adopted**; they stay unapplied
   patches under `sim/sar-logic-functional-gates/investigations/`.
3. **Nothing else in the deck moves.** `tb.json` is byte-identical: every
   bound, every measurement window, the corner set and the `tran` line.
4. **Scope is the functional gate deck alone.** The rung-1 ideal decks and
   the six gate-level timing decks keep `pulse(...)` (see Alternatives).
5. **Disposition of the three −40 °C failures:** instrument artifacts of the
   old deck's clock card, cleared by (1) at every supply — see Consequences.

## Alternatives considered

- **Enforce one-hot in the ring, or reseed it when it leaves one-hot** (PR
  #1311's candidate). Rejected on measurement: it bounds the damage of an
  extra or lost token but cannot prevent it, because the fault is a
  same-edge capture and a ring checked *after* the edge is already wrong.
  Applied, it still left one-clock injection events (TT: three between 2.7
  and 3.5 µs) and wrong conversions (3/11/59 LSB), and its netlist had to
  be built with an unpinned Yosys, so it could not have been committed as
  it stood.
- **Re-encode the sequencer in Gray code** (PR #1317's candidate). Rejected:
  same reason — it removes the persistent multi-token state, not the
  same-edge capture — and it changes the D path into the phase state and the
  trial registers, so it would need the pinned synthesis and a full
  downstream re-mint to adopt, for a fault the clock card removes.
- **Tighten the deck's maximum timestep instead** (`tran 1n ...` or
  `0.5n`). Rejected: it clears TT and SS in the short probes, but it caps
  every step across the whole 64.5 µs so that 100 ps events at 4,128
  instants cannot be skipped, and it changes the `tran` line every record's
  provenance carries. The explicit card fixes the cause — the clock's own
  edges — for a measured 9–21 % more simulation time.
- **Pad the failing paths in silicon.** Rejected: PR #1317 measured that
  padding one receiver (phase 7 at TT) does not fix it — the first
  two-token state moves to another handoff — and with the clock edges
  resolved the committed netlist has no fault to pad.
- **Leave the deck as it was and carry the −40 °C points as open design
  defects.** Rejected: three independent controls (explicit edges, a finer
  maximum step, a resistor on the clock alone) attribute them to the
  instrument, and record `20261210-110820-cc9f63b` shows the unmodified
  controller converting exactly at every −40 °C point.
- **Write every deck's clock with explicit edges now.** Not chosen for this
  record: the six gate-level timing decks keep `pulse(...)` clocks and have
  not been qualified with the explicit card. Their most recent records do
  not all cover a grid: the combined deck and `-bad` scored 0 of 45 points;
  `-lt` and `-xl` scored 10 and 6 rows only because the old harness scored an
  aborted run (`Timestep too small` mid-transient), and zero points on
  either deck reached the specified 8.5 µs stop (`-lt`: 10 aborts + 35
  `TIMEOUT`; `-xl`: 6 + 39); the latest `-tie` record is a single point
  (1 of 1 PASS); only `-ok` records 45 of 45 PASS. Changing the
  clocks would retire those records without replacing them. It is a
  follow-up with its own evidence pass (see Consequences).

## Consequences

**Cleared, at full deck length and at every supply.** In
`20261210-110820-cc9f63b` every −40 °C point of the slow-NMOS corners
converts exactly and keeps cadence:

| point | `20261116-012005-d0b5171` | `20261210-110820-cc9f63b` |
|---|---|---|
| `tt_-40c_3.30v` | FAIL — `err_se_max` 523, `err_se_min` −513, `sw_conflict_df` 26.5382, `nside_cells_df` 15.5594, `conv_period_ns` 992.045, `acq_window_ns` 667.495 | **PASS** — `err_*` 0, `sw_conflict_df` 11.4017, `nside_cells_df` 9.02141, `conv_period_ns` 1000, `acq_window_ns` 186.322 |
| `sf_-40c_3.30v` | ERROR — seven `drdy` rises, `conv_period_ns` `n/a` | **PASS** — `tdr_b` = 60.063 µs, `conv_period_ns` 1000, `code_se_max` 101 → 1013 |
| `ss_-40c_3.30v` | FAIL — `err_se_max`/`err_df_max` 15, `nside_cells_df` 9.16096 | FAIL on `nside_cells_df` alone (9.15974) — `err_*` **0** |
| `tt_-40c`, `sf_-40c` at 2.97 V and 3.63 V | never completed | PASS |
| `ss_-40c` at 2.97 V / 3.63 V | never completed | FAIL on `nside_cells_df` (9.16026) / PASS (9.09027) |

`err_se_*`, `err_df_*`, `code_*` and `conv_period_ns` read 0, in range and
1000 at all 45 points but one (below); the 60th `drdy` rise exists at all
45; DR-0003's sample window and isolation gap sit inside DR-0030's bounds at
all 45.

**No regression where the old deck passed.** On the ten 3.30 V points both
records score as PASS, `err_*`, `code_*` and `conv_period_ns` are identical;
`acq_window_ns` moves by +0.022 to +0.101 ns and `iso_gap_ns` by −0.048 to
+0.012 ns, because a 100 ps ramp that is now integrated instead of stepped
over is 0.16 % of a clock. On the same ten the one-hot transient peaks move
by at most 0.054 (`sw_conflict_se`, `ff_-40c_3.30v`) and `nside_cells_df`
by at most 0.047. Those peak comparisons are against `d0b5171`, whose deck
(`f73d1220…`) is not this PR's base deck (`dc0bfdfd…`): DR-0046 moved the
start of `conf_se`, `conf_df`, `nside_se` and `nside_df` from 0.1 µs to
1.5 µs between them, so they are not a clock-only comparison and are not
offered as a measure of run-to-run spread. (The earlier `sw_conflict_se`
change 7.96063 → 7.7076 at `sf_-40c_3.30v` between `d0b5171` and `44bd78d`
is the same window move — its first maximum fell at 0.376 µs, outside the
later window — not noise.) The two
125 °C points that failed the old window (`ss_125c_3.30v`,
`sf_125c_3.30v`) pass, as DR-0046's corrected window already showed on
`20261116-082605-974d249`.

**The record's verdict is FAIL, and it should be read as 40 PASS / 5 FAIL.**
The probe output behind the two families below is committed in
`sim/sar-logic-functional-gates/investigations/20261210-issue-854-full-grid-residue.md`.
This is the first time the supply axis has been measured at all — the
earlier 45-point attempt (`20261113-080712-3eed6a0`) completed no point — so
the 30 points at 2.97 V and 3.63 V are first data. Five points fail in two families.

- **`nside_cells_df` above 9.1 at four slow-NMOS points** (`ss_-40c_2.97v`
  9.16026, `ss_-40c_3.30v` 9.15974, `ss_27c_3.63v` 9.14065,
  `sf_125c_2.97v` 9.12987). The four local replays in part B locate the
  peak after 1.5 µs and read `sel_hi_n` and `sel_lo_n` separately for each
  of the nine weights at the accepted samples within ±0.4 ns. The maxima
  reproduce the fleet results to six significant figures. Each peak has one
  asserted leg per weight, and no high/low pair exceeds VDD/2 simultaneously
  on any of the 20 accepted samples in the four windows. For example,
  at `ss_-40c_3.30v` the peak sample is at 2.0007627995 µs. Weight 4 reads
  3.485477 V on its high leg and 0.0000036 V on its low leg. Capping
  each leg at the 3.30 V rail in
  that sample gives a normalized sum of 9.006413, compared with the measured
  raw sum of 9.159743. Part B lists the corresponding samples at the other
  corners and distinguishes them from lookups at the rounded peak time.
  **DR-0027's 9.1 ceiling applies to the raw voltage sum.** All four points
  remain FAIL under that check (#1319). DR-0048 separately measured a
  peak of 9.0463 with an extracted T-gate load on the earlier SS cold deck.
- **`err_se_min` = `err_df_min` = −1 at `ss_125c_2.97v`**, at 64.1257 µs.
  In the single-ended replay of the conversion ending at 2.063 µs the comparator
  input before the ten trial edges reads +490.1485, +234.1485, +106.1485,
  +42.1485, +10.1485, −5.8515, +2.1485, −1.8515, +0.1485 and −0.8516 LSB —
  integers plus a constant — every decision matches its sign, the ring is
  one-hot to within 1.02 ns, and 21 is the correct truncation of a
  21.8516 LSB sample.
  What is high is the *expected* code. The deck takes it from a second,
  deliberately delayed sampler: `se_shxp` holds 22.0406 LSB there, **+0.189
  LSB above the real hold** `se_shp`, because that sampler opens 10–15 ns
  after the real one and the ramp rises 0.016 LSB per ns. The same bias
  measures +0.1887 LSB at `tt_27c_3.30v` and +0.1862 LSB at
  `ss_125c_3.30v`, where the real samples (21.6053 and 21.7977 LSB) sit far
  enough below a code boundary for `floor(real + 0.19)` to equal the
  converted code; at 2.97 V the sample sits 0.148 LSB below one. The
  generator sized that delay against the rung-1 deck's 1 LSB/µs ramp
  ("~0.007 LSB in 7 ns"); this deck's 64-conversion ramp is 16× faster, so
  the instrument is worth 0.19 LSB. It is also resolved only to the
  solver's accepted timepoints (an analog threshold crossing opens the
  reference switch). The fleet record reports only full-run extrema at this
  point — `err_se_max` = `err_df_max` = 0 and `err_se_min` = `err_df_min` =
  −1 — and the deck forces both error signals to zero outside settled
  data-ready windows, so those extrema are equally consistent with −1 in
  every scored conversion. No per-window samples of the batch run are
  committed, so this record does not claim the batch error varies between 0
  and −1 from one conversion to the next. The per-conversion evidence is
  local: a 64.3 µs single-ended probe (part E) reads −1 on every one of the
  64 conversions in the run, 63 of them inside the manifest's scoring window
  (`FROM=1.5u`; the first conversion, at about 1.063 µs, falls before it).
  The committed excerpt shows 8 of the 64 rows, conversions 1–3 and 60–64,
  with the middle elided; the full table reproduces with the committed
  part E command.
  Part F traces the differential loop's own sampling controls and both
  pairs of hold nodes for the same conversion. At 2.086668 µs the actual
  differential voltage is −2.843243465 V and its reference is −2.842147162 V.
  With a 2.97 V / 512 differential LSB and midscale 512, these quantize to
  21 and 22. The settled output is 21 and the gated error is −1. This
  establishes the reference crossing for that scored differential conversion.
  Both modes retain the ±0.5 LSB bound and the grid point remains FAIL (#1320).

**DR-0048's premise about `ss_-40c` is corrected, its attribution stands.**
DR-0048 kept that corner FAIL partly because it "also fails `err_*` via the
trial-flop hold race". With the clock edges resolved, `err_*` is 0 there:
the hold race was the same clock artifact. The explicit-clock replay still measures above-rail
select voltages at the raw peak. DR-0048's disposition keeps the corner FAIL
pending a netlist or instrument change.

**What every earlier record of this deck now means.** The deck's bytes
changed, so `20260915-214338-912a8ec` through `20261118-040726-44bd78d` are
evidence for the `pulse(...)` instrument. They are not edited. Their −40 °C
verdicts were true of what the simulator was asked to solve, and are not
defects of the controller.

**Cost.** Matched 12.6 µs probes at −40 °C took 245 → 268 s (TT) and 217 →
262 s (SF) per loop with the explicit card, four probes concurrent. The
45-point grid ran in 1951 s of harness wall on the fleet with one point per
instance and 12 instances in flight: 331–512 s of ngspice per point (median
387 s), 18 035 s summed.

**Limits of this record, stated.**

- A PWL card is finite where `pulse(...)` repeats forever: a run longer
  than 64.5 µs on this deck would silently stop clocking. The test named in
  Decision 1 fails if the manifest's `tran` outgrows the card.
- The six gate-level timing decks still clock the same standard cells from
  `pulse(...)` under a 5 ns maximum step. Their latest records cover the grid only
  for `-ok` (45 of 45 PASS); the others are partial or single-point, and
  the 10 (`-lt`) and 6 (`-xl`) scored rows are post-abort scores, not
  completed transients (see the alternatives above). They are not shown to be affected, and not
  shown to be free of it. Qualifying them with
  explicit edges is a separate evidence pass.
- This record fixes what the simulator was asked to solve; it is not
  evidence of silicon hold margin. That remains the STA and post-route
  records' claim, which this record does not touch.
- The peak checks cover accepted samples in the four local windows. The
  differential hold comparison covers one scored conversion. The batch
  code-error evidence at `ss_125c_2.97v` is its full-run extrema (max 0,
  min −1), not a per-conversion trace. The grid verdict remains 40 PASS /
  5 FAIL (#1319, #1320).
- The clock regression in Decision 1 covers rising edges after t = 0 and
  accepts any sample in the half-open ramp `(k·period, k·period + 100 ps]`,
  endpoint included; it does not test falling edges or require a strictly
  interior sample.

## Spec lines affected

- `README.md#target-specification` — **none changed**. No row is added,
  widened, relaxed or removed.
- `sim/sar-logic-functional-gates/testbench/tb_sar_logic_functional_gates.spice`
  — `vclk` card **changed representation, not waveform** (`pulse(...)` →
  PWL corner times through 64.5 µs); sha256 `dc0bfdfd…` → `3a386afe…`.
- `sim/sar-logic-functional-gates/testbench/tb.json` — **unchanged, by
  decision** (Decision 3).
- `design/sar-logic/gen_sar_logic.py` — new `explicit_edge_clock()` and the
  `clock_lines` argument of `_functional_body()`; every default emission
  byte-identical.
- `design/sar-logic/flow/gen_sar_ctrl_gates_tb.py` — the functional deck
  passes `explicit_edge_clock(FUNCTIONAL_CLOCK_STOP_NS)`.
- `design/sar-logic/rtl/sar_ctrl.v` and `design/sar-logic/flow/sar_ctrl/**`
  — **unchanged, by decision** (Decision 2).
- `sim/sar-logic-functional-gates/records/*` — **untouched**;
  `20261210-110820-cc9f63b` is new and supersedes `20261116-012005-d0b5171`.
