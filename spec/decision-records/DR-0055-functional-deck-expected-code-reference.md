# DR-0055: Expected-code reference of the 64-conversion functional deck — read it from a retained copy of the hold node, not from a delayed second sampler

- **Status**: proposed — requires operator sign-off
- **Date**: 2026-12-10
- **Decided by**: Builder agent, issue #1320
- **Supersedes**: none — first record for this decision.
  [DR-0031](DR-0031-power-up-first-conversion-validity.md) part 2 corrected
  *when* the code-error comparison looks; this record corrects *what it
  compares against*. DR-0031's decision, its three parts and its bounds
  stand unchanged.
- **Superseded by**: (none while this record stands)
- **Related**: #1320 (this record's own issue);
  [DR-0031](DR-0031-power-up-first-conversion-validity.md) (the ±0.5 LSB
  `err_*` bound and the settled `drdy` window this record keeps);
  #854 / PR #1321 / DR-0054 (the explicit-edge clock card used as the
  pinned A/B input, and the baseline grid
  `20261210-110820-cc9f63b`); #1319 (`nside_cells_df` above-rail overshoot,
  a separate failure this record does not touch); #309 (flag measurement
  neutrality — an instrument must not move the node it reads);
  `sim/sar-logic-functional-gates/investigations/20261210-issue-1320-expected-code-reference.md`
  (the matched local A/B and its recipe),
  `sim/sar-logic-functional-gates/investigations/20261210-issue-1320-expected-code-reference.fleet-partial.txt`
  (40 of 45 fleet units for the earlier candidate that omitted the
  sampling-control RC loads).

## Context

The first complete 45-point grid of the functional gate deck on the
explicit-edge clock (`20261210-110820-cc9f63b`, PR #1321) failed
`err_se_min` = `err_df_min` = −1 at exactly one point, `ss_125c_2.97v`,
bound ±0.5 LSB. The converter is not wrong there. The **expected-code
reference** is.

Each loop of the deck computes its expected code from a *second*
sample-and-hold, clocked by a 10 kΩ·1 pF RC copy of the DUT's `samp_tp_n`
instead of from the loop's own hold node. That delay exists so the
reference outlives the `drdy` window (`samp_tp_n` rises as `drdy` falls,
and a live hold node would re-acquire while the window closes). It was
sized against the rung-1 deck, which converts 1024 times in 1024 µs, using
the 6.93 ns step response (`τ·ln 2`, 0.007 LSB at 1 LSB/µs). The gate deck
converts 64 times in 64 µs, so its ramp is 16 LSB/µs, and the step figure
alone would be 0.11 LSB. The measured bias is larger, 0.19 LSB, because
`samp_tp_n` does not step: it takes 70 ns to fall from 90 % to 10 %, so the
RC copy crosses mid-rail 10.5 ns after it, close to `τ` = 10 ns. The rest is
where each switch freezes relative to its own control crossing. At 20 ns the
reference sample corresponds to the input 0.19 ns after the delayed crossing
and the real sample to the input 1.07 ns before the real one:
10.56 + 0.19 + 1.07 = 11.81 ns, or 0.189 LSB. At 1 ns the same terms are
10.51 + 0.20 + 0.32 = 11.04 ns, or 0.176 LSB. Measured on the pinned toolchain at
`ss_125c_2.97v`, conversion 2 (the first one the manifest scores):

| arm | maximum step | real hold (LSB) | reference (LSB) | reference − real | expected | converted | `err` |
|---|---|---|---|---|---|---|---|
| baseline | 20 ns (manifest) | 21.8516 | 22.0406 | +0.1890 | 22 | 21 | **−1** |
| baseline | 1 ns | 21.8640 | 22.0406 | +0.1767 | 22 | 21 | **−1** |
| candidate | 20 ns (manifest) | 21.8764 | 21.8764 | −7.6e-7 | 21 | 21 | 0 |
| candidate | 1 ns | 21.8640 | 21.8640 | −7.6e-7 | 21 | 21 | 0 |

Single-ended and differential read the same normalized sample (the
differential ramp moves twice the voltage against twice the LSB), so both
loops fail together.

Two properties of the old reference make this worse than one bad point:

- **Every conversion at that corner is near a boundary.** The ramp advances
  16 LSB per conversion and every conversion samples at the same phase, so
  the fractional part of the sample is the same for all 63: ≈ 0.85 at
  `ss_125c_2.97v`, i.e. 0.15 LSB below a code boundary — inside the 0.19 LSB
  bias. A local probe through the whole deck reads −1 on **all 64**
  conversions (issue #1320's own 64.3 µs probe, with more saved nodes than
  the fleet run); the fleet grid read −1 in enough of them to fail.
- **The bias moves with the solver's accepted timepoints.** An ideal switch
  has no breakpoint: the hold node freezes at the input's value at the
  midpoint of the last accepted step before the switch opened (21.8137 +
  4.7384 ns / 2 × 0.016 LSB/ns = 21.8516, the measured value). The delayed
  reference freezes on its own grid, one maximum step of which is worth
  0.32 LSB. Whether a given conversion fails therefore depends on where the
  timepoints land, not only on the circuit.

No change to the ±0.5 LSB bound can make a timepoint-dependent instrument
sound, and the bound is not this record's to move.

## Decision

**The expected-code reference of `sim/sar-logic-functional-gates` is a
retained copy of each loop's own hold node.** `gen_sar_logic._loop`
gains `expected_ref`, and only `gen_sar_ctrl_gates_tb.functional_gates`
selects the new form (`EXPECTED_REF = "captured"`); every other deck keeps
`"delayed"` and stays byte-identical. Each `samp_tp_n` output keeps its original
10 kΩ / 1 pF branch, so the sampler driver sees the baseline load. Per loop
`<t>`, the retained copy replaces the second sampler:

```
b<t>shpb <t>_shpb 0 V = v(<t>_shp)
b<t>shnb <t>_shnb 0 V = v(<t>_shn)
b<t>refc <t>_refc 0 V = vdd_val-max(v(<t>_samp_tp_n),v(<t>_drdy))
s<t>xp <t>_shpb <t>_shxp <t>_refc 0 sarl_sw
s<t>xn <t>_shnb <t>_shxn <t>_refc 0 sarl_sw
```

The expected-code expressions (`floor(v(<t>_shxp)/lsbse)`, clamped; the
differential one, `512 + floor((v(<t>_shxp) − v(<t>_shxn))/lsbdf)`) do not
change, and neither do the error gate, the scored window, the settle guard
or any bound. Three properties carry the decision:

1. **Acquisition is tied to the actual sampling aperture.** The real
   sampler is closed while `samp_tp_n` is above the switch threshold
   (`vdd_val/2`). The copy is closed while `vdd − max(samp_tp_n, drdy)` is
   above it, i.e. while **both** controls are below it. Both switches use
   `sarl_sw` with a single threshold and no hysteresis, so the copy can never
   track while the sampler acquires: it cannot see the next acquisition,
   which is the race the delayed copy was introduced to avoid.
2. **The captured value is valid through the whole scored window.** The
   copy opens when raw `drdy` rises through `vth`. The scoring gate
   `min(drdy, drdyg) > vth` opens when delayed `drdyg` also crosses above
   `vth` and closes when raw `drdy` falls below it. The copy re-closes when
   both controls are low again at the next sampling instant. The regression
   checks every accepted timepoint inside that gate in both loops.
   For conversion 2 at 1 ns, the gate closes at 2125.882 ns. In the next
   acquisition the real hold node reaches 34.8525 LSB while the reference
   retains 21.8640 LSB.
3. **It puts no load on the node it reads.** The copy tracks a B-source
   buffer of the hold node. The first form of this change connected the
   copy's capacitor to the hold node directly and charge-shared the stale
   copy into the real sample: 21.87 LSB read back as 12.23. The hold node's
   connections are now exactly the delayed deck's — its sampler and its
   capacitor — and the reference reads no `c<i>` output bit or `<t>_code`.

**Worst-case reference-minus-real bias.** For a delayed reference the bias
is the ramp rate times an effective delay, and the ramp rate of this deck
is 16 LSB/µs. For the retained copy the effective delay is zero by
construction, whatever the ramp rate; what remains is:

- *Tracking residual* — `ΔV·e^(−T/τ)` with `τ = ron·C = 1 ps` and `T` the
  span from the sampling instant (`ph2 → ph3`) to the `drdy` rise
  (`ph14 → ph15`): 727.9 ns measured at the pinned corner at 1 ns maximum
  step (2063.450 − 1335.570 ns for conversion 2), so `e^(−727900)`, below
  double precision.
- *Off-state leakage* — for the ideal switch, `roff·C = 1 s`. The input
  moves less than 16 LSB in the microsecond following sampling. Over the
  less than 65 ns from the copy opening to the scoring gate closing, the
  real hold node can therefore drift by at most roughly `16 LSB·65 ns / 1 s`,
  or 1.04e-6 LSB from that path. The copy's off-state path goes to the
  buffer of that hold node.
- *Measured residual* — the local ngspice measurements include the solver
  and circuit together. The largest difference in either scored loop
  at 20 ns or 1 ns was below **8e-7 LSB**.

The regression limits the instrument to **1e-4 LSB**, more than 125× the
largest measured residual and 5000× smaller than the ±0.5 LSB `err_*` bound.

**Margin to code boundaries.** With no delay term left, there is no bias to
fit inside a margin: any held sample further than 1e-4 LSB from an integer
quantizes to one code. Measured distances at the pinned corner,
conversion 2: the baseline arm holds 21.8516–21.8640 LSB, 0.136–0.148 below
code 22, which the +0.177–0.189 LSB bias crosses. The candidate holds
21.8764 LSB at 20 ns and 21.8640 LSB at 1 ns. A probe-only ramp offset
of +0.1190 LSB parks conversion 2 at **21.99538 LSB** at 20 ns and
**21.98298 LSB** at 1 ns. In both loops the held sample, reference and
converter agree at code 21 throughout the scored window.

**Sampling edge and solver timepoints.** The earlier candidate without the
10 kΩ / 1 pF loads sampled 21.814 ns earlier at the 1 ns maximum step.
Restoring the loads brings the interpolated falling mid-rail crossing to
1335.570 ns in both arms, where they hold the same 21.8640 LSB sample.
At 20 ns the two crossings are 1335.543 ns and 1335.694 ns. The finer
step changes the accepted timepoint counts from 1739 to 3207 for the
baseline and from 1737 to 3206 for the candidate. The candidate reads the
correct code at both steps.

## Alternatives considered

- **Keep the delayed sampler and derive a tolerable delay from the ramp
  rate and the ±0.5 LSB bound** (0.5 LSB / 16 LSB/µs = 31 ns) — a bound on
  |bias| does not bound the false-failure rate: `err` is ±1 whenever a
  sample lies within bias ± timepoint placement (up to 0.32 LSB at the
  20 ns step) of a boundary, and at `ss_125c_2.97v` every sample does.
- **Shorten the delay to a ~1 ns guard** — removes the 0.19 LSB but keeps
  a threshold crossing with no breakpoint: the reference still freezes on
  its own timepoint grid, up to one maximum step × 0.016 LSB/ns = 0.32 LSB
  from the real sample, which still flips near-boundary conversions.
- **Read the live hold node directly** — the hold node starts re-acquiring
  as `samp_tp_n` rises around the closing edge. The retained copy remains
  valid through the raw-`drdy` fall that closes the DR-0031 part 2 gate.
- **Copy the hold node without a buffer** — measured to move the sample it
  measures (21.87 → 12.23 LSB); rejected on the #309 doctrine that an
  instrument may not load the node it reads.
- **An event-driven sample in ngspice** — behavioural sources and switches
  have no analogue-crossing breakpoint; not available.
- **Apply the captured reference to every deck** — the rung-1 functional
  deck's ramp is 1 LSB/µs (0.007 LSB bias) and the timing decks were not
  failing; re-instrumenting them would change five committed decks and
  their records for no measured gain. Not taken; the option stays open
  through `_loop(expected_ref=...)`.

## Consequences

- `err_se_*` / `err_df_*` on this deck now compare the converter code against
  the captured sample. The earlier candidate without the RC loads read
  zero for all four `err_*` extrema at its 40 completed fleet points,
  including `ss_125c_2.97v`. Five fleet units were lost to capacity, a Spot
  reclaim and a per-unit timeout. **The current candidate's 45-point fleet
  record is still pending.**
- "No regression on the existing checks" is **not yet established**. The
  earlier candidate also dropped a driver load, and the peak and duty-cycle
  measurements are sensitive to the solver's accepted timepoints. In that
  run `nside_cells_df` moved from 9.072 to 9.171 at `ss_125c_3.30v`
  (bound 9.1, #1319). The load-matched 45-point run is needed for that
  comparison.
- **The reference now follows whatever the ideal sampler froze**, including
  the sampler's timepoint-quantized aperture (up to ±0.16 LSB at the 20 ns
  step). The deck therefore cannot detect "sampled at the wrong instant"
  through `err_*`; it could not before either, because the old reference
  had the same dependence. Sampling timing is asserted by
  `acq_window_ns` / `iso_gap_ns` / `iso_gap_df_ns`, which do not change.
- **`err_*` no longer witnesses the `<t>_vinp` → hold-node path.** The old
  reference sampled `<t>_vinp` through its own switches, so a hold node that
  failed to acquire, drooped or was disturbed could disagree with it. The copy
  follows the hold node, so such an error moves the expected and converted
  codes together. `acq_window_ns` / `iso_gap_ns` / `iso_gap_df_ns` cover the
  timing of the controls on that path, not the voltage it delivers. The
  `code_*` range witnesses would catch only an error that moves the run's
  lowest or highest code out of bounds. No measurement in this deck compares
  the hold node with `<t>_vinp`. The sampler and hold capacitor are deck
  elements (ideal switch, 1 pF), not part of the gate netlist under test.
- **Records before and after are not digit-for-digit comparable on
  `err_*`.** The deck's netlist sha256 changed (`ad16b106…`), so every
  earlier `sar-logic-functional-gates` record is evidence for the old
  instrument and stays committed as written.
- The RC node `<t>_sampd` remains as a load. The expected-code switches use
  `<t>_refc` and keep the reference nodes `<t>_shxp` / `<t>_shxn`.
- The retained copy uses two buffer sources, one control source and two
  switches per loop. The earlier fleet run took 883–1428 s per completed
  unit (median 1061 s). The baseline grid used one unit per job and a
  3300 s timeout.
- The committed deck carries DR-0054's explicit-edge (`PWL`) clock card and
  is byte-identical to the candidate A/B arm (sha256 `ad16b106…`). The
  matched regression builds both arms from the generator at run time; the
  delayed arm hashes to the pinned `3a386afe…`.
- **This record is proposed ahead of its grid.** The committed deck has no
  `sim/` record at any corner. The A/B above is a single-corner investigation,
  and the 40-unit fleet extract is for a different netlist. The sibling
  harness decision sky130-sar-adc DR-023 was proposed with its supporting
  runs committed as `sim/` records; this record departs from that. The
  45-point record stays owed under #1320, and the `err_*` result is not
  established over PVT until it lands.

## Spec lines affected

- `README.md#target-specification` — **none changed**. No ratified row is
  added, widened, relaxed or removed; the ±0.5 LSB `err_*` bound is
  untouched.
- `sim/sar-logic-functional-gates/testbench/tb_sar_logic_functional_gates.spice`
  — expected-code reference — **changed** (RC-delayed second sampler →
  retained copy of the hold node, per loop); nothing else in the deck.
- `sim/sar-logic-functional-gates/testbench/tb.json` — **unchanged**
  (sha256 `a9e8b4e7…`, identical to the baseline grid's): same 17
  measurements, same windows, same bounds.
- `design/sar-logic/gen_sar_logic.py` — `_loop` / `_functional_body` gain
  `expected_ref` (default `"delayed"`); **new**, all default outputs
  byte-identical.
- `design/sar-logic/flow/gen_sar_ctrl_gates_tb.py` — `EXPECTED_REF =
  "captured"` for the functional gate deck; **new**.
- `sim/sar-logic-functional/`, `sim/sar-logic-timing/`,
  `sim/sar-logic-timing-gates*/` testbenches and manifests — **unchanged**.
- `spec/decision-records/DR-0031-power-up-first-conversion-validity.md` —
  **not edited**; part 2's decision stands, this record changes its
  reference input.
