# DR-0056: The gate-level functional deck loads every CDAC-array `rel`/`hi`/`lo` control leg with the extracted T-gate's gate — the four raw `nside_cells_df` overshoots shrink when the legs are loaded, the source of the positive charge is not identified, and the raw 8.9–9.1 check is unchanged

- **Status**: proposed — approach selected by the design owner (operator
  ruling 2026-12-19 on #1319, `/fleet:decide` round `20261219-r44`, `r44-q01`);
  the record awaits sign-off
- **Date**: 2026-12-20
- **Correction**: 2026-12-22, the load wiring (Decision 1). Text resting on
  record `20261220-045145-1088783` describes the earlier, cross-wired load.
- **Decided by**: Design owner (@rjwalters), operator ruling 2026-12-19;
  recorded by Builder agent, issue #1319
- **Supersedes**: none — first record for this decision. It executes the
  "realistic-load deck variant" that [DR-0048](DR-0048-nside-witness-above-rail-attribution.md)
  left as a follow-up instrument change and does not supersede it, nor
  [DR-0027](DR-0027-gate-decode-one-hot-hazard-budget.md),
  [DR-0046](DR-0046-one-hot-checks-power-up-window.md) or
  [DR-0054](DR-0054-gate-deck-clock-edge-resolution.md): no bound, window or
  clock card moves.
- **Superseded by**: (none while this record stands)
- **Related**: #1319 (this record's own issue), #910 / #913 (DR-0048's
  measurement and the committed `--tgate-load` reconstruction of it),
  #854 / DR-0054 (the first complete grid this record re-scores), #1320
  (the independent expected-code reference failure, untouched here),
  sim records
  [`20261210-110820-cc9f63b`](../../sim/sar-logic-functional-gates/records/20261210-110820-cc9f63b.md)
  (the unloaded baseline) and
  [`20261220-045145-1088783`](../../sim/sar-logic-functional-gates/records/20261220-045145-1088783.md)
  (the loaded deck's 45-point grid), and
  `sim/sar-logic-functional-gates/investigations/20261220-issue-1319-cdac-leg-load-replay.md`
  (the four-corner select replay, both decks).

## Context

Record `20261210-110820-cc9f63b`, the first complete 45-point grid of the
explicit-clock functional gate deck, scores 40 PASS / 5 FAIL. Four
slow-NMOS points fail `nside_cells_df` above its 9.1 ceiling:
`ss_-40c_2.97v` 9.16026, `ss_-40c_3.30v` 9.15974, `ss_27c_3.63v` 9.14065
and `sf_125c_2.97v` 9.12987. The committed select replay locates each peak
after 1.5 µs and reads the nine `sel_hi_n` / `sel_lo_n` pairs separately:
at every peak exactly one leg per weight is above VDD/2 and no weight has
both legs above it on any accepted row within ±0.4 ns. The boolean one-hot
pattern is intact; the raw voltage sum is over the bound only because the
rising drivers sit above the supply rail (worst leg 3.4855 V on a 3.30 V
rail at `ss_-40c_3.30v`).

DR-0048 (proposed) attributed the excursion, on the earlier deck, to
gate-drain overlap capacitance inside the driver coupling its input edge
onto its output. This record does not rely on that path, and its
measurements do not establish it: at the worst leg the driver is a NOR
whose input `q3` falls as its output rises, and direct feedthrough across
the `q3`-output overlap would pull the output down. **The source of the
positive charge is open**; identifying it needs signed node and current
traces. What is measured is a dependence on load. The
select legs carry *no external CDAC load*: outside the controller only
`bdftopn` / `bdfnside` / `bdfconf` read them, inside B-source expressions,
which sense voltage with infinite impedance. Some legs already have
physical load from fan-out inside the controller: each of the nine p-side
`sel_hi_n` nets also drives one gate input (`X_096_` drives `sel_hi_n_4p`
into `X_127_`), and `sel_in_n` drives 18 release-decode gate inputs. The real
bit cell (`design/cdac/cdac_array.sch`) loads every control leg with one
transmission gate (`adc_cdac_cell` in `design/adc-top/adc_top.spice` is the
implemented topology). Issue #910's E1 arm hung that extracted cell,
cross-wired (27 T-gates shared between the two array sides, no inverters;
not the load this record adopts), on all 27
legs and measured the same excursion fall to 9.0463, inside the bound
(`sim/sar-logic-functional-gates/investigations/20261118-issue-910-above-rail-ringing.md`
§5; committed as `probe_code_readout.py --tgate-load` by #913). DR-0048
left the deck change as a dedicated instrument decision. This record is
that decision.

## Decision

**The deck's load model, and nothing else. No bound change, no controller
change.**

1. **The functional gate deck loads every CDAC-array `rel`/`hi`/`lo` control
   leg, on each array side, as the bit cell does** (rel / hi / lo × 9 weights × p / n ×
   `se` / `df` = 108 legs): a local `adc_drv` inverter
   (`design/adc-top/adc_top.spice`, schematic level) and one extracted
   `ADC_TGATE`, `gn` on the leg's active-high select `<tag>_<leg>_<w><p|n>`
   and `gp` on the inverter output. The `p` / `n` suffix names the array
   side, not a gate polarity. `vdd` sits on the DUT's own `vdd_gate`, both
   channel terminals on one mid-rail node the deck never switches
   (`vgcm vcm_tg 0 dc {vdd_val/2}`), `vsubs` grounded. Emitted by
   `design/sar-logic/flow/gen_sar_ctrl_gates_tb.py::functional_gates()` as
   one section; `sim/tests/test_sar_ctrl_gates_tb.py::CdacLegLoadTests`
   pins the counts, the wiring, the terminations and the section's
   isolation from the rest of the deck.
   **Not loaded: the fourth leg.** `adc_cdac_cell` has four control legs
   (`gn_in` / `gn_rel` / `gn_hi` / `gn_lo`); this load covers the last three.
   The `gn_in` select (`se|df_sel_in_n` in the deck) carries no inverter and
   no T-gate. `sw_conflict_*` and `iso_*` read that select, so those checks
   see it with no external CDAC load (it still drives its controller
   fan-out, 18 release-decode inputs among it), and their results say
   nothing about its loaded edge. `nside_cells_*` does not sum it.
   *Why it is left out:* the load's scope is that of the excursion this
   record answers. `rel` / `hi` / `lo` are the legs that issue #910's E1 arm
   loaded, and `nside_cells_*`, the check the ruling
   is about, does not read `gn_in`. This is a choice of scope, not a finding
   that the leg's load does not matter.
   *Direction of the bias: open.* Each `rel_n_<w><side>` is a `nor2_1` or
   `aoi21_1` output with `sel_in_n` as an input, so loading `sel_in_n` would
   move the `rel` leg's rise as well as the select's own fall. The check
   scores the peak of a voltage sum over the 18 cells, not the timing of two
   edges, so the netlist alone does not give the sign for `sw_conflict_*`.
   No committed arm loads `gn_in`, and this record claims no direction for
   `sw_conflict_*` or `iso_*`. (A review comparison on PR #1337 read lower
   `sw_conflict_*` peaks with the fourth leg also loaded, over 1.5–2.6 µs at
   two −40 °C / 2.97 V corners. It was a scratch deck, says nothing about
   the full window or other corners, and no result here rests on it.)
   **No single-factor arm.** The load adds three things at once: the
   inverter's input capacitance, the T-gate's gate capacitance, and T-gate
   channels parked at mid-rail. None has been varied on its own on this
   deck. They are adopted together as this deck's model of a bit cell's
   load on a leg, so this record does not select among
   them or tune any of them. The cost is that no change in a check can be
   attributed to one of the three. This record claims no such attribution,
   and issue #1471's acceptance criteria (the grid) do not include these
   arms.
   **Parked channels are a bench choice, not the cell's wiring.** In
   `adc_cdac_cell` the release, high and low T-gates connect the bottom
   plate to `vcm`, `vref` and `vss` respectively. The deck's CDAC is
   behavioural and has no bottom-plate node for them to switch, so both
   channel terminals sit on one mid-rail source, the termination issue
   #910's E1 arm used. Bottom-plate transients, and any difference in gate
   load between the three channel voltages, are not modelled or measured.
2. **The leaf is pinned by content.** The inlined `.SUBCKT` block is that
   of `layout/adc-top/parasitics/reports/20261117-165510-3a3d361/adc_tgate.para.spice`
   (sha256 `44e9023872ae42b77b0139abdd4ce8fa46360015806a435fd56aa7fdeb6f9acf`),
   byte-identical to the leaf in
   `layout/adc-top/parasitics/reports/20261121-133413-c352cac/adc_tgate.para.spice`.
   (`sim/device-switch-ron/testbench/tb_switch_ron_extracted.spice` now
   inlines a later, `20261228-055304-8695734b`, extraction and is not the
   identity reference here.)
   It is inlined rather than included because the harness owns every
   `.include` of a committed fragment (`sim/harness/testbench.py`,
   `FORBIDDEN_DIRECTIVES`), and the generator refuses a leaf whose digest
   or pin order differs from the pinned ones.
   The leaf (nfet 10 µm, one pfet 20 µm, unshared source/drain) is the
   unfolded `adc_tgate`; the bit cell is ratified as the folded
   `adc_tgate_f` ([DR-0050](DR-0050-decode-bank-tgate-pmos-shared-sd-fold.md):
   nfet 10 µm, two 10 µm pfet fingers). Total gate width is the same. The
   fold changes source/drain diffusion, which in this deck sits on the
   parked `vcm_tg` node. No folded leaf was extracted for this deck, so the
   difference in gate load between the two layouts is not measured.
3. **The raw sum stays the pass/fail measure.** `meas tran nside_df MAX
   v(df_nside) FROM=1.5u` and the `nside_cells_df` check at 8.9–9.1 are
   byte-identical; above-rail samples stay in the measurement, and no
   thresholded or rail-capped count substitutes for the raw sum. A
   thresholded one-hot count may accompany it as a diagnostic only.
4. **Nothing else in the deck moves.** No bound, measurement window,
   supply, stimulus, `tran` line or clock card; the controller gate netlist
   (`sar_ctrl.mcu7t5v0.synth.v`, sha256 `69d5e68d…`) is unchanged. The six
   gate-level timing decks and the rung-1 ideal decks are not loaded: their
   committed records stay evidence for the decks as recorded.
5. **Disposition of the four points: open.** Record
   `20261220-045145-1088783` ran an earlier load that wired one T-gate
   between the p-side and n-side selects (54 instances, no inverters), found
   by the EE-key review of PR #1337. It is not evidence for the load in
   item 1. All four corners have been replayed on the corrected deck, and
   each replay window's raw maximum is inside the bound
   (`ss_-40c_2.97v` 9.02849, `ss_-40c_3.30v` 9.02751, `sf_125c_2.97v`
   9.02426, each to 2.6 µs; `ss_27c_3.63v` 9.02303, to 33.5 µs; see the
   replay investigation's correction section). The check scores 1.5–64.5 µs,
   so these are not corner passes.
   **The 45-point grid on the corrected
   deck has not been run**: two batch submissions on 2026-12-29 did not get
   the grid launched within the step's time limit, and a third the same day was
   cancelled with its first shard still unlaunched. Issue #1471 tracks the grid.
   `cc9f63b` keeps its text and verdicts as written.
6. **Stop condition.** *The owner's ruling:* the load is adopted to model
   what the select drivers see, not to hide an overshoot. If a raw
   `nside_cells_df` excursion above 9.1 survives this load, the work stops
   and returns to the design owner for a driver-path decision rather than
   tuning the load model. Such an excursion would not by itself isolate the
   cause in the select driver: the load parks both T-gate channels at
   mid-rail, uses the unfolded leaf and omits select-routing RC, and each of
   these can change the measured excursion. The
   physical cause stays open until it is discriminated.
   *Added in review of PR #1337, before any grid of the corrected deck (not
   part of the ruling):* the same stop applies to every check the load can
   move. That is any check, at any point, that passed on
   `20261210-110820-cc9f63b` and fails on this deck, and it names
   [DR-0027](DR-0027-gate-decode-one-hot-hazard-budget.md)'s budgets:
   `sw_conflict_se` above 15, `sw_conflict_df` above 20 (and
   `nside_cells_se` above 0.1). The work then returns to the design owner;
   neither the load model nor a budget or bound is tuned to pass. The risk
   is concrete for `sw_conflict_*`: the `rel` legs are now loaded while
   `sel_in_n`, which feeds the gates that drive them, is not, and on the
   earlier cross-wired load `sw_conflict_se` already reached 12.86 of 15
   (Consequences). Neither budget has been measured over the grid on this
   deck.

## Alternatives considered

- **Change the select drivers (`driver-change`).** Not chosen by the design
  owner: it changes the circuit and re-opens timing, function and one-hot
  behaviour, to answer an excursion that the extracted load brings inside the
  bound in the four replay windows, without touching silicon. It stays the option the stop
  condition in Decision 6 routes to.
- **A thresholded boolean one-hot witness alone.** Rejected: it diagnoses
  the hazard family the check was derived for, but the existing
  executable check (the bound of DR-0027, the deck of DR-0054, both
  `proposed`) scores the raw sum, and a parallel
  count leaves the four raw failures in place.
- **Move the ceiling** (to 9.2 or the measured cold envelope). Rejected:
  relaxing the existing executable ceiling to pass a result (CLAUDE.md), and the cold
  envelope is set by the zero-load witness, a deck-model quantity.
- **Load the `df` loop only.** Rejected: both loops drive the same array
  legs with the same cells; a one-loop load would leave the `se` loop's
  witness with the artifact this record removes and make the deck
  asymmetric for no physical reason.
- **`.include` the leaf from the committed fragment.** Not available: the
  harness forbids `.include` in a fragment so one netlist sweeps the whole
  grid, and a deck that leaves the host spells only three file references.
- **Cap the legs at the rail inside the measurement.** Rejected: it would
  delete the above-rail term the raw sum exists to carry.

## Consequences

*The overshoot, full-grid, `err_*`, earlier-records, residual and cost
figures below (the first four bullets, the residual bullet and **Cost**) were taken on the
earlier cross-wired load (see Decision 5) and do not describe the corrected
deck. The `--tgate-load` bullet and "Spec lines affected" describe the
current tree.*

- **The four overshoots clear on the loaded deck, at the same instants.**
  The four-corner select replay
  (`sim/sar-logic-functional-gates/investigations/20261220-issue-1319-cdac-leg-load-replay.md`)
  reproduces the baseline maxima to six significant figures and reads on
  the loaded deck: `ss_-40c_2.97v` **9.04803** at 2.0008412539 µs,
  `ss_-40c_3.30v` **9.04625** at 2.0007628136 µs, `ss_27c_3.63v` **9.03905**
  at 33.0007809670 µs, `sf_125c_2.97v` **9.04016** at 2.0008581105 µs — all
  inside 8.9–9.1, the above-rail term at the peak shrunk 3.5–3.8×, one leg
  per weight asserted at every peak and no high/low overlap on any of the
  20 accepted rows in the four windows. `ss_-40c_3.30v` reproduces issue
  #910's E1 re-verification (9.04625, worst leg 3.35159 V) to five
  significant figures.
- **Full grid, record `20261220-045145-1088783` (earlier cross-wired load, not evidence for item 1):** 45 of 45 points completed, 44 PASS / 1 FAIL; the record's overall verdict is FAIL for that one point, against the baseline's 40 PASS / 5 FAIL..
  `nside_cells_df` is inside 8.9–9.1 at all 45 points, spanning 9.00017 (`fs_125c_3.30v`) to 9.04803 (`ss_-40c_2.97v`, the grid maximum) against 9.0054–9.16026 unloaded: `ss_-40c_2.97v` 9.16026 → 9.04803, `ss_-40c_3.30v` 9.15974 → 9.04625, `ss_27c_3.63v` 9.14065 → 9.03905, `sf_125c_2.97v` 9.12987 → 9.04016, each reproducing its local replay to six significant figures. Every other previously passing check still passes: `code_*` and `conv_period_ns` are identical at all 45 points; `nside_cells_se` moves −0.014 … +0.006 (0.0287–0.0579 against a 0.1 bound); `sw_conflict_se` rises +1.76 … +2.47 at every point to 9.24–12.86 against its 15 budget (86 % used at `fs_-40c_2.97v`, 69 % unloaded) a one-hot gap (DR-0027's budget) sampled wider on slower edges is an untested hypothesis, since threshold-crossing times were not measured; `sw_conflict_df` moves −2.42 … +2.71 to 9.65–13.33 against 20; `acq_window_ns`, `iso_gap_ns` and `iso_gap_df_ns` move by at most 0.017 ns; `iso_skew_ns` reads +0.0005 … +0.0017 against ±0.01.
- **`err_*` against the baseline:** identical corner by corner. `err_se_max` and `err_df_max` are 0 everywhere in both records; `err_se_min` and `err_df_min` are 0 at 44 points in both and −1 at `ss_125c_2.97v` in both. Every baseline zero stays zero.
- **What earlier records mean.** Every record of this experiment through
  `cc9f63b` is evidence for an unloaded instrument, with the deck digest,
  measurement windows and disposition that record states. They are not
  edited. The four-peak diagnosis applies to `20261210-110820-cc9f63b`
  (deck sha256 `3a386afe…`) only: its four `nside_cells_df` FAIL rows
  measured legs with no external CDAC load and are not decode failures of
  the controller (DR-0048's attribution; the one-hot pattern is intact at
  each of those peaks). Earlier records ran other decks (for example
  `20261116-012005-d0b5171`, `f73d1220…`, whose two largest peaks fall in
  the first conversion after power-up, DR-0046), and this record does not
  re-diagnose them.
- **A residual stays, stated.** Into this load model the rising legs still
  cross the rail at the peak sample (the worst leg, `sel_hi_n_4n`, by 46.4, 51.6, 48.6 and 40.2 mV at the four replayed corners), the family every corner
  already carried at nominal temperature inside the bound. The load
  models the bit cells' gate, not the select routing: no interconnect RC
  of the controller-to-array path, no place-and-route, and the channels are
  parked rather than switched. This record is not evidence about silicon
  overshoot; that is the post-route record's claim.
- **Cost.** The 45-point grid took 2649.78 s of harness wall against 1951.35 s; 401–652 s of ngspice per point, median 488 s (331–512 s, median 387 s unloaded), 22 871 s against 18 035 s summed — about a quarter more simulation time for 108 extra devices and their parasitics.
- **`probe_code_readout.py --tgate-load` builds the corrected load, not
  E1's.** E1 used 27 cross-wired T-gates and no inverters per selected loop;
  the flag now emits 54 T-gates and 54 `adc_drv` inverters per selected loop,
  as Decision 1. To reproduce E1, run the probe and deck as committed at
  `09e0c207c2edf7f3695b0de78fe9c02b2cc54de0` (deck sha256 `f73d1220…`). On
  the current tree the flag is an A/B knob against an *unloaded* `--netlist`
  fragment; it refuses a deck that already carries the load's devices or
  declares a subcircuit the load defines. It accepts only the leaf of
  Decision 2, by sha256, and keeps the load's own nodes inside a probe-only
  subcircuit.
- **#1320 is untouched.** The `ss_125c_2.97v` `err_se_min` / `err_df_min`
  failure is the expected-code reference's own instrument bias; whether it
  reads −1 or 0 here depends only on whether #1320's fix is in the tested
  base (it does not: PR #1322 was unmerged when record `20261220-045145-1088783` ran, and both minima read −1 there, as in the baseline.).

## Spec lines affected

- `README.md#target-specification` — **none changed**. No row is added,
  widened, relaxed or removed.
- `sim/sar-logic-functional-gates/testbench/tb_sar_logic_functional_gates.spice`
  — **new** control-leg load section (108 `ADC_TGATE` instances, 108
  `adc_drv` inverters, the leaf subckt, two tie sources); every other line
  unchanged. sha256 `3a386afe…` → `086b8919…`. Of the select replays of
  Decision 5, `ss_27c_3.63v` ran at `f8cff014…` and the other three at
  `c854b16c…`; both differ from `086b8919…` only in comment lines. (The earlier cross-wired load, 54 `ADC_TGATE`, was
  `9d823880…`; it is not this deck.)
- `sim/sar-logic-functional-gates/testbench/tb.json` — `netlist_provenance`,
  `checks.nside_cells_df.description`, `evidence.notes` — **clarified (no
  value change)**: the deck names its load and the check states that the
  bound, window and raw sum are unchanged. `analyses`, every bound, the
  corner set and the `tran` line are byte-identical (manifest sha256
  `a9e8b4e7…` → `f1c3fdcf…`).
- `design/sar-logic/flow/gen_sar_ctrl_gates_tb.py` — emits the load
  (`functional_gates()`); every timing target byte-identical.
- `design/sar-logic/flow/probe_code_readout.py` — `--tgate-load`
  **construction changed** to the corrected load of Decision 1, with a
  refusal for conflicting subcircuit definitions.
- `sim/sar-logic-functional-gates/records/*` — `cc9f63b` and earlier
  **untouched**; `20261220-045145-1088783` is new, ran the earlier cross-wired
  load, and does not supersede `cc9f63b` (grid on this deck: issue #1471).
- `spec/decision-records/DR-0048-nside-witness-above-rail-attribution.md`,
  `DR-0027-gate-decode-one-hot-hazard-budget.md`,
  `DR-0054-gate-deck-clock-edge-resolution.md` — **not superseded, not
  edited**.
