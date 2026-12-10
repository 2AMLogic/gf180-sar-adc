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
  (the candidate on the batch fleet, 40 of 45 units — the 45-point record is
  still owed).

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
sized against the rung-1 deck, which converts 1024 times in 1024 µs: at
1 LSB/µs the 6.93 ns to the switch threshold is 0.007 LSB. The gate deck
converts 64 times in 64 µs, so its ramp is 16 LSB/µs, and the same
instrument is worth 0.19 LSB. Measured on the pinned toolchain at
`ss_125c_2.97v`, conversion 2 (the first one the manifest scores):

| arm | maximum step | real hold (LSB) | reference (LSB) | reference − real | expected | converted | `err` |
|---|---|---|---|---|---|---|---|
| baseline | 20 ns (manifest) | 21.8516 | 22.0406 | +0.1890 | 22 | 21 | **−1** |
| baseline | 1 ns | 21.8640 | 22.0406 | +0.1767 | 22 | 21 | **−1** |
| candidate | 20 ns (manifest) | 21.5183 | 21.5183 | −8e-7 | 21 | 21 | 0 |
| candidate | 1 ns | 21.5183 | 21.5183 | −8e-7 | 21 | 21 | 0 |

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
`"delayed"` and stays byte-identical. Per loop `<t>`, in place of the RC and
the second sampler:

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
   above it, i.e. while **both** controls are below it — which is exactly
   while the real sampler is open. Both switches use the one `sarl_sw`
   model, with a single threshold and no hysteresis, so the copy can never
   track while the sampler acquires: it cannot see the next acquisition,
   which is the race the delayed copy was introduced to avoid.
2. **The captured value is valid through the whole scored window.** The
   copy opens when `drdy` rises through `vth`, half a settle guard before
   the `min(drdy, drdyg)` gate opens, and re-closes only when *both*
   controls are low again at the next sampling instant. Measured: the hold
   node re-acquires (21.52 → 34.45 LSB) at the window's closing edge while
   the copy stays at 21.5183 LSB.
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
  (`ph14 → ph15`): 729 ns measured at the pinned corner (2063.5 − 1334.5 ns;
  twelve clocks less the DUT's output delays), so `e^(−729000)`, below
  double precision.
- *Droop while open* — the copy's only paths are `roff = 1e12 Ω` to a buffer
  sitting at the same voltage (no current) and `gmin`, under which the hold
  node droops at the same rate, so the difference does not move.
- *Solver residual* — measured at **7.7e-7 to 7.9e-7 LSB** in every scored
  window, both loops, at 20 ns and at 1 ns maximum step.

The limit this record adopts for the instrument is **1e-4 LSB**, 126× the
largest measured residual and 5000× inside the ±0.5 LSB `err_*` bound. It
is what the regression pins.

**Margin to code boundaries.** With no delay term left, there is no bias to
fit inside a margin: any held sample further than 1e-4 LSB from an integer
quantizes to one code. Measured distances at the pinned corner,
conversion 2: the baseline arm holds 21.8516–21.8640 LSB, 0.136–0.148 below
code 22, which the +0.177–0.189 LSB bias crosses; the candidate arm holds
21.5183 LSB on its own timepoint grid, 0.482 below it; and a probe-only
ramp offset that parks the sample at **21.9990 LSB, 0.0010 below code 22**,
still reads expected 21, converted 21 in both loops.

**Solver timepoint variation.** The candidate's sample is 21.5183 LSB and
its bias 7.8e-7 LSB at the manifest's 20 ns maximum step and again at 1 ns,
where the grid is materially different (3207 and 3208 accepted timepoints
to 2.15 µs on the two arms, against 1739 and 1721 at the default). The
baseline's bias, by contrast, moves from 0.1890 to 0.1767 LSB between the
same two steps.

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
- **Read the live hold node directly** — re-acquires as `samp_tp_n` rises
  with the `drdy` window still closing; the spurious one-LSB errors this
  produced are why the delayed copy exists (DR-0031 part 2's window closes
  with `drdyg`, half a guard after `drdy`).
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

- `err_se_*` / `err_df_*` on this deck now measure the converter alone. On the
  batch fleet the candidate reads all four `err_*` extrema 0 at each of the
  40 units that completed of 45 — including `ss_125c_2.97v`, where the
  matched baseline read −1. **The 45-point record is not yet taken**: that
  run lost five units (fleet capacity, a Spot reclaim, a per-unit timeout)
  and the harness recorded nothing.
- "No regression on the existing checks" is **not yet established**. The
  arms do not share an accepted-timepoint sequence, and the peak and
  duty-cycle checks are instruments of that sequence; one adverse status
  change is on the table (`nside_cells_df` 9.072 → 9.171 at
  `ss_125c_3.30v`, bound 9.1, #1319's check). The matched 45-point record
  owes that comparison; until it exists this record is proposed on the
  strength of the local A/B.
- **The reference now follows whatever the ideal sampler froze**, including
  the sampler's timepoint-quantized aperture (up to ±0.16 LSB at the 20 ns
  step). The deck therefore cannot detect "sampled at the wrong instant"
  through `err_*`; it could not before either, because the old reference
  had the same dependence. Sampling timing is asserted by
  `acq_window_ns` / `iso_gap_ns` / `iso_gap_df_ns`, which do not change.
- **Records before and after are not digit-for-digit comparable on
  `err_*`.** The deck's netlist sha256 changed (`86643bd5…`), so every
  earlier `sar-logic-functional-gates` record is evidence for the old
  instrument and stays committed as written.
- The node `<t>_sampd` no longer exists in this deck; probes and documents
  that name it must not. `<t>_shxp` / `<t>_shxn` keep their names.
- The retained copy costs two B-sources and one switch per side. On the
  fleet a unit took 883–1428 s (median 1061 s); the 1-unit-per-job,
  3300 s shape of the baseline grid is the one that fits it.
- The committed deck still carries the `pulse(...)` clock card; the fleet
  evidence is for the pinned explicit-edge A/B input (issue #854 owns the
  clock card), and the matched regression builds both arms from the
  generator at run time.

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
