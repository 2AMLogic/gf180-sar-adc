# DR-0033: Exact-tie claims cover scored grid points and solver-abort attributions apply to the measured run

- **Status**: ratified — two-key ratification PR #413 (routed by agent
  decision option (a) on issue #363, 2026-10-08)
- **Date**: 2026-09-21
- **Decided by**: Builder agent, issue #345
- **Supersedes**: [DR-0029](DR-0029-tie-loop-decision-chatter.md) — same
  question (what the `tie` loop's decision chatter is, and what to do about
  it), decided on a strictly larger evidence base. DR-0029's disposition of
  the stimulus, the comparator and `CMP_OUT_RC` is carried forward unchanged;
  its characterisation of the chatter regime, its statement of where the
  chatter's exposure lies, and its "no evidence record is invalidated"
  consequence are replaced.
- **Superseded by**: (none while this record stands)
- **Related**: #345 (this record's own issue), #332 (the `cd57d203…` abort,
  root-caused), #337 (the sibling bound "failure" on `cd57d203…`, root-caused),
  #303 (the initial `c6d73a3` grid), #322 (DR-0029's own issue), #310, #296,
  #327 (DR-0031 part 2's execution, commit `60336f22`), #341 (closed; added
  `runner.analysis_aborted` so hard aborts never score `ok`), #1291 (follow-on
  harness transient stop-time check and aborted-row printout suppression),
  #343 (`lt`/`xl`'s
  aborts — **not** this record's business), #363 (the citation reconciliation
  this record gates on its own sign-off), #1290 (sibling timing-manifest
  `*_conv_period_ns` description reconciliation), #596 / #777 (the `f6eeac7` deck
  regeneration and re-qualification grid),
  [DR-0008](DR-0008-sar-logic-synchronous.md) (the record that defines the
  `tie` loop and the near-metastable consequence it measures — **not**
  superseded, see Spec lines affected),
  [DR-0010](DR-0010-mixed-signal-sim-strategy.md) (the bisected 50 ns / 52 ns
  `cmp_delay` boundary candidate 2 would invalidate),
  [DR-0031](DR-0031-power-up-first-conversion-validity.md) (whose mechanism B
  explains #337 and whose part 2 is the correction #327 executes; note DR-0031
  itself remains `proposed`),
  `sim/sar-logic-timing-gates-tie/README.md` (standing experiment-directory
  errata reachable by standalone readers of the append-only `tie` records),
  `sim/sar-logic-timing-gates-tie/investigations/20260921-issue-332-quiescent-supply-row-nonconvergence.md`
  (the `cd57d203…` abort measurement),
  `sim/sar-logic-timing-gates-tie/investigations/20260921-issue-337-tie-code-deviation-decode-transient.md`
  (the `cd57d203…` decode-transient measurement that retires the other half of
  the trigger),
  `sim/sar-logic-timing-gates-tie/records/20260920-020802-2043286.md` (the
  45-point grid on deck `cd57d203…`, 29/45 scored),
  `sim/sar-logic-timing-gates-tie/records/20261117-094722-0185db3.md` (the
  45-point grid on current `f6eeac7` deck `2a6bfef4…`, 39/45 scored, all PASS),
  `sim/sar-logic-timing-gates-tie/records/20261125-193834-c361768.md` (the
  `sf_27c_2.97v` single-corner re-measure on current deck `2a6bfef4…`,
  PASS through the [8.5 µs endpoint](#single-corner)),
  `sim/sar-logic-timing-gates-tie/testbench/tb.json` (the manifest whose
  numeric pass/fail bounds this record leaves **unchanged**; #363 Part B
  rewords its `claim`, measurement descriptions and `Note` text, and non-relaxing
  completion guards are not frozen)

## Ratification note

Ratified by two-key ratification PR #413, routed by the 2026-10-08 agent
decision (option (a)) on issue #363. This record supersedes DR-0029. DR-0029
entered this review as `proposed` and is superseded without itself being
ratified. DR-0033 carries its stimulus, comparator and output-network
decisions forward as its own Decision items 1 to 3. Readers following an
older citation can use its supersession link to find the corrected chatter
measurements and coverage in DR-0033. Prior to ratification (while still
`proposed`, per `spec/decision-records/README.md`), this record was updated
in PR #413 in response to the engineering-key and market-key reviews: every
#332, #337 and `20260920-020802-2043286` measurement was pinned to its
testbench netlist sha256 (`cd57d203…`); Decision item 5 gained the rule that
an attribution lapses when the deck hash changes; and the title, Context,
Decision items 3–6, Alternatives and Consequences were updated against the
current `f6eeac7` deck (`2a6bfef4…`), its 45-point grid
(`20261117-094722-0185db3`, 39/45 PASS), the single-corner `sf_27c_2.97v`
re-measure (`20261125-193834-c361768`, PASS), and #332 Evidence 4's
`cmp_out_rc` displacement-current scaling. DR-0029's `Superseded by`
back-pointer is now in force. Because append-only records under
`sim/sar-logic-timing-gates-tie/records/` cannot be edited, PR #413 adds
[`sim/sar-logic-timing-gates-tie/README.md`](../../sim/sar-logic-timing-gates-tie/README.md)
so any standalone reader of `20261125-193834-c361768`,
`20261117-094722-0185db3` or `20260920-020802-2043286` immediately reaches
the DR-0033 errata for their inherited `Claim` and `Note` text. The citation
edits this record gates are issue #363 Part B (and #1290 for the three
sibling `*_conv_period_ns` timing manifests). After ratification, #363 Part B
rewords `sim/sar-logic-timing-gates-tie/testbench/tb.json`'s `claim`,
measurement descriptions and `Note`, updates
`sim/sar-logic-timing-gates-tie/README.md` to record that completion,
updates the RTL README entry to qualify citations of DR-0008's Consequences
sentence about `drdy` arriving every 16 clocks, and rechecks the convergence
probe.

## Context

DR-0029 nominated its own supersede trigger: *"If #303's remaining coverage
finds a corner where `tie_conv_period_ns` or `tie_code_deviation` actually
fails **and** the chatter is implicated, this record is the one to supersede —
with the measurement, not with a relaxation."* #303's `tie` grid ran on the
pre-#327 `c6d73a3` testbench deck (**netlist sha256
`cd57d203850b1c88529f20eedfab3c75358ec33405965470cfee1d2cacc9f69d`**, record
`20260920-020802-2043286`), and two candidate firings arrived. Only one of
them is real, and saying which — pinned to the exact deck hash each
measurement came from — is the first thing this record has to do.

**#337 does not fire the trigger, and this record records that as a finding
rather than passing over it.** On deck `cd57d203…` (`20260920-020802-2043286`),
six of the 29 scored points reported `tie_code_deviation = 512` against a
`max 1.0` bound. Measured on that same deck
(`…-issue-337-tie-code-deviation-decode-transient.md`), the *settled* code at
every conversion of every one of the six is **511 or 512** — inside the bound,
and exactly the "either adjacent code answers an exact tie" behaviour the
bound exists for. Each 512 LSB deviation came from decoding zero as `drdy`
rose, before the register outputs had settled. At `tt_-40c_3.63v`,
conversion 7, the register changed from 512 to 511. The high bit fell below
the decode threshold before the nine low bits crossed it, so the probe read
an intermediate zero. At `ff_27c_3.63v`, conversion 1, the probe still read
the power-up word, zero, as the register loaded 512. Both are examples of
sampling during a register load (mechanism B in
[DR-0031](DR-0031-power-up-first-conversion-validity.md)). Commit `60336f22`
(#327, merged 2026-09-22) implemented the readout correction in part 2.
**DR-0031 itself remains `proposed`.** The chatter is
implicated in the *carries* (a loop pinned on the threshold latches 511 on one
conversion and 512 on the next, so `tie` sees up to 8 ten-bit carries in 8
conversions — more than any other loop in the family) but not in the failure.
The subsequent `f6eeac7` grid (`20261117-094722-0185db3`, deck `2a6bfef4…`,
carrying #327's settled-`drdy` gate and `FROM=1.5u`) confirms zero `512`
failures across all 39 scored points (`tie_code_deviation` 0–1 everywhere).
Across the 29/45 scored points on `cd57d203…` and the 39/45 on
`2a6bfef4…`, all six recorded code-deviation failures arose from sampling
during register loads on the historical deck (#337). The 16 historical and six
November unscored points contributed no settled-code result to their grids.

**#332 fires the trigger on deck `cd57d203…`, on a reading that must be
stated plainly rather than assumed.** On deck `cd57d203…`
(`20260920-020802-2043286`, ngspice-46, open_pdks `c6d73a3`), at
`sf_27c_2.97v` the run did not *fail* a bound — it aborted
(`Timestep too small; time = 3.99655e-07, timestep = 6.25e-21: trouble with
node "vvdd_gate#branch"`) at 399.655 ns — before `tie_a`, the second `drdy`
rise that `tie_conv_period_ns` is defined from. `tie_conv_period_ns` was therefore `n/a` (so the row scored `ERROR`, not
`PASS`), and the `tie_code_deviation = 0` that grid printed on that `ERROR`
row was not a measurement at all: `dev_tie` was an unbounded-right
`meas tran … MAX v(tie_dev) FROM=0.1u`, so ngspice emitted a number from a
400 ns truncated transient in which no conversion completed. Issue #341
subsequently closed the scoring defect in `sim/harness/` by scanning ngspice
logs with `runner.analysis_aborted()` across both local and batch runners so a
hard abort can never score `ok`; #1291 tracks adding a transient stop-time
check (`last_time >= tstop`) for silent early stops and suppressing parsed
numbers on non-`ok` table rows (see Decision item 4). An ERROR is not a FAIL,
and DR-0029's trigger says "actually fails". **What fires the trigger is the
stronger condition the trigger was written to catch**: a corner of the ratified
box at which a deck hash delivers *neither* claim, with the chatter as the
implicated proximate driver. That was met once on `cd57d203…` — not, as #345
supposed, twice.

And the trigger fires on a fact DR-0029 did not have, which is why a new
record and not a re-reading is required. DR-0029 measured the `tie`
differential at "~1e-7 V — the solver's own noise floor", and built its whole
argument on the model's resolution being set by ngspice's node-voltage
tolerance `vntol` (1e-6 V). At the `cd57d203…` abort, `--numdgt 17` resolves
what the default probe could not: over the last 25 accepted timepoints
(`--tail 25`) the differential is **0 … 3.8 × 10⁻¹³ V (0 … 1690 ulp of a
1.485 V node)**, and over the 97-point terminal window (`t ≥ 399.486 ns`) its
median is **3.4 × 10⁻¹⁴ V** with **two accepted timepoints at which the two
nodes are bit-identical**. The median is about seven orders of magnitude below
`vntol`. At this scale, rounding in the last LU update could change the sign
seen by the comparator. The probe records only accepted timepoints, so it
cannot identify which Newton iteration or update caused a given reversal.

**The abort outcome changed across deck revisions.** Two later revisions of
`tb_sar_logic_timing_gates_tie.spice` have measurements at the same corner.

- **Deck `9a9405e60589b8e34e87dca34d9b8746ced365619a0aa704954d30295f6a450c`**
  (commit `60336f22`, DR-0031 part 2): five measurement-only lines (a
  behavioural copy of `drdy`, a 1 kΩ / 721.348 fF RC network on it, and the
  code-deviation gate) that load neither the DUT, the comparator, nor the
  supply row. During PR #413's engineering-key review, `sf_27c_2.97v` ran to
  410 ns without aborting (7337 accepted timepoints, 1483 reversals, 12.636 ns
  mid-rail dwell) while the differential still hit the same ulp floor in
  393–399.66 ns (median 2.7e-13 V, minimum 1 ulp). The added source and
  capacitor change the transient equations that ngspice solves even though
  the readout draws no current from the DUT. The paired runs on one host
  establish that the outcome changed across these decks. The
  [October 8 probe comparison](../../sim/sar-logic-timing-gates-tie/investigations/20261008-issue-413-two-deck-comparison.md)
  gives the deck revisions, command and limits of that comparison.
- **Current deck `2a6bfef48cd5ae0cb9677219dd39c977a34e7b634986558248d565118e454fc1`**
  (commit `a699814d`, regenerated under pinned open_pdks `f6eeac7`, swapping
  `*fet_06v0` → `*fet_05v0`): the 45-point grid `20261117-094722-0185db3`
  (ngspice-47, AWS Spot batch fleet, 900 s per-point timeout, superseding
  `20260920-020802-2043286`) scored **39 of 45 points, all 39 PASS** (0 FAIL,
  `tie_code_deviation` 0–1, `tie_conv_period_ns` 999.999–1000 ns). Three
  points timed out at 900 s (`ss_27c_3.63v`, `ss_125c_2.97v`, `sf_27c_2.97v`).
  One Spot interruption, job `klt-sim-475afca7e317`, left three more points
  unscored (`sf_-40c_3.63v`, `sf_27c_3.63v`, `sf_125c_3.63v`).
  A dedicated single-corner re-measure of
  `sf_27c_2.97v` at zero offset on this same deck (`20261125-193834-c361768`,
  fleet job `klt-sim-441a9130bdc0`, `c7i.4xlarge`, ngspice-47, `timeout_s = 2400`)
  **passed** (0 LSB code deviation, 1000.0 ns five-interval mean period).
  Its ngspice log places `dev_tie` at the [8.5 µs endpoint](#single-corner).
  The November 25 record gives **790.0 s** for the whole run.
  The original run report quotes **762.6 s** for the simulated corner.
  Both times are below the November 17 grid's 900 s per-point cap. The
  2.97 V requests used the same submitted body (sha256 `3c7175ca…`),
  ngspice-47 and PDK pin, but the grid grouped three points per job on a
  mixed fleet. The repeat ran one point on a `c7i.4xlarge` with a 2400 s
  cap. The repeat shows this corner can score. The records do not isolate
  the cause of the earlier timeout or show that increasing the cap alone
  produced the PASS. [Single-corner record](../../sim/sar-logic-timing-gates-tie/records/20261125-193834-c361768.md#environment)
  · [Original runtime report](https://github.com/2AMLogic/gf180-sar-adc/pull/413#issuecomment-7173041291)

## Decision

**Keep the exact-tie stimulus, comparator, output network and measurement
bounds. Cite the scored coverage of each grid and classify each unscored
point by the event its run actually recorded.**

1. The `tie` loop's input stays `dc {vcm}` — pinned **exactly** on the
   threshold, with no offset of any magnitude. (DR-0029 item 1, carried;
   re-argued below on the new measurement, not merely restated.)
2. The comparator stays the continuous-time hard ternary
   `v(topp) > v(topn) ? vdd_val : 0`, evaluated at every accepted timepoint
   and **not** strobed, identically for all five loops and the rung-1 ideal
   decks. (DR-0029 item 2, carried unchanged.)
3. `CMP_OUT_RC` stays `("1k", "100f")` (tau = 100 ps), pinned from below by
   #296 and from above by DR-0029. On deck `cd57d203…` at `sf_27c_2.97v`,
   `CMP_OUT_RC` sets the amplitude of the displacement current driven into
   `vvdd_gate` through the DUT's input cells (826 µA at `1k,10f`, 197.8 µA at
   committed `1k,100f`, and 78 µA at `10k,10f`, #332 Evidence 4), and three
   alternative `--cmp-rc` settings reached the 410 ns stop time at the
   current-vs-dwell trade-offs recorded in Candidate 5.
   (DR-0029 item 3, carried.)
4. `sim/sar-logic-timing-gates-tie/testbench/tb.json`'s `tie_code_deviation`
   (`max = 1.0`) and `tie_conv_period_ns` (`999.9 … 1000.1 ns`) retain their
   numeric pass/fail bounds and no-relaxation rule. Reject loosening
   `reltol` from `1e-3` to `1e-2` to clear the historical abort. The GF180
   probes leave open whether a tighter tolerance or Gear improves accuracy
   on this deck (Candidate 4). Commit `60336f22` (#327) moved the start of
   `dev_tie`'s window from `0.1u` to `1.5u` and added the settled-`drdy`
   gate per DR-0031 part 2. Two non-relaxing updates are explicitly **not**
   frozen by this item:
   - **Wording.** #363 Part B updates the `claim`, both measurement
     descriptions and the `Note` (see Spec lines affected).
   - **Truncation / completion guards**: hard solver aborts are already
     disqualified mechanically by `runner.analysis_aborted()` in
     `sim/harness/runner.py` and `sim/harness/batch.py` (#341, closed), and
     any truncation before `RISE=7` (~7.06 µs) leaves `tie_b` missing so the
     point scores `ERROR`. Both scored values can be available after that edge,
     before the requested stop time.
     Adding a harness-level transient stop-time completion check (`last_time >=
     tstop`) or a non-relaxing stop-time sentinel (and suppressing parsed
     numbers on non-`ok` table rows, tracked in #1291) is permitted without
     reopening this record.
5. **Every unscored point stays in the grid denominator.** Use the run
   log to distinguish three cases.
   - **Solver abort.** A diagnostic such as `Timestep too small` leaves
     the point unscored. Track an open convergence defect until a committed
     investigation identifies the mechanism on that run. Bind the attribution
     to the corner, testbench hash, executed body when available, PDK,
     simulator version and settings, and execution environment. A new deck
     hash or a change in those conditions requires fresh evidence. #332
     attributes the `sf_27c_2.97v` abort on `cd57d203…` under ngspice-46.
   - **Wall-clock timeout.** A caller stopping ngspice at its deadline
     establishes only that the run exceeded its budget. Retry with a
     documented budget and job configuration. This applies to the 15
     historical timeouts and the three November 17 timeouts. The November 25
     run separately scored one of those three. The two `ss` corners still
     need measurements.
   - **Spot interruption.** One reclaimed job left three November 17 points
     without results. Resume or resubmit the lost work. There is no solver
     diagnostic to attribute at those points.
6. **Cite each `tie` and timing-family cadence result with its scored
   coverage, evidence rung and measurement scope.**
   Any signoff text, spec row or record quoting `tie_conv_period_ns` or
   `tie_code_deviation` must state:
   - the number of scored points out of the full grid,
   - the record ID (or deck hash),
   - the **evidence rung / netlist provenance** — here **pre-layout gate-level
     schematic simulation** (synthesized `gf180mcu_fd_sc_mcu7t5v0` netlist
     wrapped in SPICE, no place-and-route, no extracted parasitics, no STA;
     exact-tie `tie_code_deviation` is not a datasheet DNL/INL or
     no-missing-codes measurement), and
   - the simulator version and solver settings, including use of defaults.
   Every `*_conv_period_ns` measurement computed as `(b-a)/5*1e9` across
   `RISE=2`..`RISE=7` — covering all four SAR-logic timing manifests that share
   this formula (`sim/sar-logic-timing-gates-tie/testbench/tb.json` for
   `tie_conv_period_ns`, `sim/sar-logic-timing-gates-ok/testbench/tb.json` for
   `ok_conv_period_ns`, `sim/sar-logic-timing-gates/testbench/tb.json` for both
   loops, and `sim/sar-logic-timing/testbench/tb.json` for both loops on
   DR-0008's rung-1 ideal deck; tracked in #363 Part B and #1290) — must be
   cited as the **mean of five intervals** between `drdy` rising edges 2 and 7.
   (`sim/sar-logic-functional/` and `sim/sar-logic-functional-gates/` already
   describe their `conv_period_ns` as 1000- and 55-conversion averages.)
   To claim that each conversion met DR-0008's 16-clock requirement, report
   the interval between each consecutive pair of edges in that claim.
   - **Solver-setting scope**: the 0–1 LSB `tie_code_deviation` result applies
     to the reported settings only (ngspice-47, default integration method and
     tolerances, deck `2a6bfef4…`). A claim that accuracy holds across solver
     settings (for example tighter `reltol` or Gear integration; see
     [Candidate 4](#candidate-4--loosen-relative-tolerance-to-clear-the-historical-abort))
     requires the controlled comparison tracked in #1270, run at the claimed
     corners. This record and #1290 (wording only) do not supply it.
   - **Pre-Part-B citation hold**: no external or buyer-facing citation may
     quote `sim/sar-logic-timing-gates-tie/testbench/tb.json`'s unamended
     `claim` ("drdy exactly 16 clocks apart"), its `tie_conv_period_ns` or
     `tie_code_deviation` descriptions, or the verbatim `Claim`/`Note` strings
     inherited by append-only records `20260920-020802-2043286`, `20261117-094722-0185db3`
     and `20261125-193834-c361768` until #363 Part B lands (see
     [`sim/sar-logic-timing-gates-tie/README.md`](../../sim/sar-logic-timing-gates-tie/README.md)).
   - **Full-PVT phrasing gate**: any full-PVT phrasing of `tie_code_deviation`
     or `tie_conv_period_ns` is gated on the planned 2400 s grid re-run (#303)
     recovering the remaining unmeasured corners, including slow/hot
     `ss_125c_2.97v` and `ss_27c_3.63v` (plus the three Spot-interrupted `sf`
     corners).
   - For historical record `20260920-020802-2043286` (deck `cd57d203…`,
     open_pdks `c6d73a3`, ngspice-46, default integration method and
     tolerances, pre-layout gate-level): **29 of 45** points scored
     (`tie_conv_period_ns` 29/29 PASS; `tie_code_deviation` 23 PASS and 6
     decode-transient FAILs).
   - For current governing grid `20261117-094722-0185db3` (deck `2a6bfef4…`,
     open_pdks `f6eeac7`, ngspice-47, default integration method and
     tolerances, pre-layout gate-level): **39 of 45** points scored
     (**39/39 PASS**, 0 FAIL, 6 ERROR). On the same deck and solver settings,
     the one-point record `20261125-193834-c361768` additionally confirms
     that `sf_27c_2.97v` reaches the [8.5 µs endpoint](#single-corner) and passes
     (`tie_code_deviation = 0`, five-interval mean `tie_conv_period_ns = 1000.0 ns`).
     The November grid remains 39/45. A new grid carries its own count.

At the historical abort on `cd57d203…` the measured differential reached the
floating-point floor. #332 Evidence 4 measured each reversal driving a
**197.8 µA real circuit displacement current** from the restarting `cmp_out_rc`
edge into `vvdd_gate` through the DUT's input cells (amplitude set by
`cmp_out_rc`: **826 µA** at `1k,10f`, **197.8 µA** at `1k,100f`, **78 µA** at
`10k,10f`), invariant to a 2× change in `h` on a 4.8 nA quiescent row. #332
infers (flagged as inference because per-iteration residuals are not
instrumented) that the `vvdd_gate#branch` `reltol·|I| + abstol` convergence
test cannot retire an `h`-independent circuit current four orders of magnitude
above the quiescent baseline. The measurement concerns that execution of the
exact-tie model. The six later unscored grid rows supply no evidence of the
same mechanism.

## What this record rests on

The table identifies the measured deck and source for each result. Run the
probes from the root of the indicated revision with its PDK and simulator.

| fact | deck netlist sha256 | source | re-run with |
|---|---|---|---|
| `sf_27c_2.97v` aborts at `t = 3.99655e-07`, `h = 6.25e-21`, `vvdd_gate#branch` (2446 timepoints, 481 reversals, 8.416 ns dwell) | `cd57d203…` (`f063c771`, `c6d73a3`) | #332 Evidence 1 (reproduced in PR #413 EE-key review) | `python3 design/sar-logic/flow/probe_cmp_convergence.py sar-logic-timing-gates-tie --corner sf --temp 27 --vdd 2.97 --until 410n --probe --chatter` on `f063c771` |
| differential 0 … 3.8e-13 V (0 … 1690 ulp) over last 25 timepoints; median 3.4e-14 V and two bit-identical timepoints over 97-point terminal window (`t ≥ 399.486 ns`) | `cd57d203…` | #332 Evidence 3 (median and two zeros reproduced in PR #413 EE-key review) | same, `--numdgt 17 --tail 25` on `f063c771` |
| `v(tie_cmpo)` at 2.96980 V at the abort, 200 µV below the 2.970 V supply | `cd57d203…` | #332 Evidence 2, terminal timepoints | same, `--probe --chatter --tail 40` on `f063c771` |
| 197.8 µA real `cmp_out_rc` displacement current into `vvdd_gate` through the DUT's input cells, invariant to a 2× change in `h`, on a 4.8 nA quiescent row; scales with `cmp_out_rc` as 826 µA (`1k,10f`), 197.8 µA (`1k,100f`) and 78 µA (`10k,10f`) | `cd57d203…` | #332 Evidence 4 | add `--keep /tmp/tie-332` to the abort probe on `f063c771` and follow [#332 Evidence 4](../../sim/sar-logic-timing-gates-tie/investigations/20260921-issue-332-quiescent-supply-row-nonconvergence.md#evidence-4--the-reversal-current-is-h-independent) |
| The 100 µV and 1 mV offset probes both reached their 410 ns stop time at `sf_27c_2.97v` | `cd57d203…` | [#332 Evidence 5](../../sim/sar-logic-timing-gates-tie/investigations/20260921-issue-332-quiescent-supply-row-nonconvergence.md#evidence-5--the-lethal-coincidence-and-why-one-corner-of-45) | On `f063c771`, run the 410 ns abort probe above once with `--tie-offset 100u` and once with `--tie-offset 1m` |
| settled code is 511 or 512 at every conversion of all six "failing" points | `cd57d203…` | #337 Evidence 3 | `python3 design/sar-logic/flow/probe_code_readout.py sar-logic-timing-gates-tie --corner tt --temp -40 --vdd 3.63 --bits --rows 6` on `f063c771`. Repeat with the other five triples in [#337](../../sim/sar-logic-timing-gates-tie/investigations/20260921-issue-337-tie-code-deviation-decode-transient.md#evidence-3--instantaneous-vs-settled-all-six-failing-points-plus-a-control) |
| `tie_conv_period_ns` PASSES at **29 of 29** scored points (999.999 … 1000 ns); 23 PASS, 6 `512` FAIL, 15 timeouts, 1 abort | `cd57d203…` | `records/20260920-020802-2043286.md` Result table | historical record (`c6d73a3`, ngspice-46) |
| `sf_27c_2.97v` completes to 410 ns without aborting (7337 timepoints, 1483 reversals, 12.636 ns dwell; differential median 2.7e-13 V, min 1 ulp in 393–399.66 ns) | `9a9405e6…` (`60336f22`, `c6d73a3`) | [October 8 paired probes](../../sim/sar-logic-timing-gates-tie/investigations/20261008-issue-413-two-deck-comparison.md) | `python3 design/sar-logic/flow/probe_cmp_convergence.py sar-logic-timing-gates-tie --corner sf --temp 27 --vdd 2.97 --until 410n --probe --chatter --numdgt 17` on `60336f22` |
| **39 of 45** points score and **all 39 PASS** (`tie_code_deviation` 0–1, `tie_conv_period_ns` 999.999–1000 ns). Three points timed out at 900 s, including `sf_27c_2.97v`. One Spot interruption left three more unscored. | `2a6bfef4…` (`a699814d`, `f6eeac7`) | [20261117-094722-0185db3](../../sim/sar-logic-timing-gates-tie/records/20261117-094722-0185db3.md) | [Full grid](#full-grid) |
| At zero offset, `sf_27c_2.97v` reaches the requested stop (`dev_tie` at `8.50000e-06` s) and **PASSES** (0 LSB deviation, 1000.0 ns five-interval mean) | `2a6bfef4…` (`a699814d`, `f6eeac7`) | [20261125-193834-c361768](../../sim/sar-logic-timing-gates-tie/records/20261125-193834-c361768.md#stored-evidence), corner log `9baa8fa1…` | [Single corner](#single-corner) |

DR-0008 says a near-metastable decision "corrupts at most one bit and cannot
stall the conversion". The **five-interval mean `drdy` period** met the
999.9 … 1000.1 ns bound at all 29 scored points of the 45-point historical
grid and all 39 scored points of the 45-point November grid. The separate
one-point record at `sf_27c_2.97v` reported a 1000 ns mean. Item 6 identifies
the records, decks and solver settings for each result. Testing the
per-conversion requirement would take individual edge times. The November
grid also measured a settled code within 1 LSB of mid-scale at all 39 scored
points. External comparisons should identify this as pre-layout gate-level
simulation. A datasheet DNL or missing-code limit measures a different
property from code deviation under an exact comparator tie.

### Full grid

From the repository root, reproduce the November 17 grid with five jobs per
supply, three process/temperature points per job, and 900 s per point.
The generated SPICE body includes the local PDK path. With the same PDK
installed elsewhere, its hash differs even when the request JSON matches.
Compare the PDK revision and model-library hash as well as the include path.

```sh
python3 sim/run_corners.py sar-logic-timing-gates-tie --backend batch \
    --timeout 900 --max-units-per-job 3 --max-in-flight 1 \
    --max-concurrent-jobs 3 --capacity-retries 2 \
    --supersedes 20260920-020802-2043286
```

For a new coverage run, give each point 2400 s and its own job. This fits
the default 3600 s job ceiling (2400 + 120 s overhead). It gives the two
unmeasured `ss` corners more time and lets interrupted jobs be retried
individually. Report the count that actually scores in the new grid.

```sh
python3 sim/run_corners.py sar-logic-timing-gates-tie --backend batch \
    --timeout 2400 --max-units-per-job 1 --max-in-flight 1 \
    --max-concurrent-jobs 3 --capacity-retries 2 \
    --supersedes 20261117-094722-0185db3
```

### Single corner

For the November 25 run at `sf_27c_2.97v`, the EE reviewer retrieved the
hash-verified ngspice log and found that `dev_tie` was zero at
`8.50000e-06` s. That accepted timepoint matches the requested transient
stop. The cadence measurements came earlier, at `tie_a = 2.06312 µs` and
`tie_b = 7.06312 µs`. [EE review of the stored log](https://github.com/2AMLogic/gf180-sar-adc/pull/413#issuecomment-7452066485) · [Artifact manifest](../../manifests/artifacts/sar-logic-timing-gates-tie-20261125-193834-c361768.manifest.json)

With the artifact broker configured, fetch the corner log by its SHA-256
and inspect the timestamps from the repository root.

```sh
manifest=manifests/artifacts/sar-logic-timing-gates-tie-20261125-193834-c361768.manifest.json
log_sha=9baa8fa1864cbe84fd962fae03bb21e6b501ff8ef0889270300bd6615d2a7c36
klt artifact get "$manifest#$log_sha" -o - | grep -E '^[[:space:]]*(dev_tie|tie_a|tie_b)[[:space:]]*='
```

To repeat the simulation, use the recorded 2400 s budget and subset justification.

```sh
python3 sim/run_corners.py sar-logic-timing-gates-tie --backend batch \
    --corners sf --temps 27 --supply 2.97 --supply-tol 0 \
    --timeout 2400 --runner-version-check warn \
    --subset-reason 'PR #413 / EE-key item 1 single-corner 8.5 us re-measure of sf_27c_2.97v on the current f6eeac7 deck (tb netlist sha256 2a6bfef4...4fc1) with timeout_s=2400, supplementing 45-point grid 20261117-094722-0185db3 where this corner hit the 900 s timeout.'
```

## Alternatives considered

### Candidate 1 — a sub-LSB `tie` offset at 100 µV (0.031 LSB at 3.30 V, 0.0345 LSB at 2.97 V) — **the strongest candidate, and rejected on three measured grounds**

At `sf_27c_2.97v` on base deck `cd57d203…`, #332 set a 410 ns stop time for
both probes. The last column gives the longest contiguous interval with
comparator input differential below 1 nV and supply current below 1 µA,
both in magnitude. #332 Evidence 5 reports that duration to four decimal places.

| Input offset | Probe outcome | Total accepted timepoints | Reversals | Mid-rail dwell | Longest qualifying interval |
|---|---|---:|---:|---:|---:|
| 0 | Aborted at 399.655 ns | 2446 | 481 | 8.416 ns | 0.1693 ns |
| 100 µV | Reached 410 ns | 481 | 36 | 2.748 ns | 0.0000 ns |

DR-0029's original 1 µV proposal equalled the solver's voltage tolerance
`vntol`. The proposed 100 µV input offset is 100× that tolerance and about
4.5 × 10¹¹ ulp at 1.485 V.

- **Two corners is not the evidence base for a stimulus change to a 45-point
  grid whose incidence is corner-dependent, on a knob whose own sweep is
  measurably non-monotone.** DR-0029 measured `{vcm+10u}` to be **4.4× worse**
  than committed on mid-rail dwell (11.118 ns against 2.523 ns) at
  `tt`/27 °C/3.30 V — a small offset can relocate reversal bursts into a
  worse-placed window rather than remove them. The 100 µV measurements on
  base deck `cd57d203…` cover two short windows. At `tt`/27 °C/3.30 V,
  DR-0029's 400 ns probe recorded 397 accepted timepoints, 14 reversals and
  1.083 ns of mid-rail dwell. The SF probe above reached 410 ns.
  At the same SF corner, the separate `--cmp-rc 1k,10f` probe reached 410 ns
  despite a longer qualifying interval (0.4485 ns) than the aborting baseline.
  The 45-point grid remains unmeasured at 100 µV. Adopting that offset
  would require fresh grid evidence for the changed stimulus.
- **It costs the claim, and the claim is the deliverable.** `tb.json` and
  DR-0008 both turn on the input being pinned *exactly* on the threshold. At
  `{vcm+100u}` the deck measures a 0.034 LSB input, and DR-0008's consequence
  would have to be restated as "near-metastable, where *near* means within
  1/29 of an LSB". That is a defensible experiment — it is simply not the one
  DR-0008 promised, and an honest version of it is a **sixth loop placed
  beside `tie`**, not a quiet substitution inside it. DR-0029 anticipated
  exactly this and required the successor to "adopt a redesigned loop *with
  its own stated claim*"; this record declines to pretend a 0.034 LSB offset
  leaves the stated claim intact.
- **Full-transient runtime.** On base deck `cd57d203…` at `tt`/27 °C/3.30 V,
  DR-0029 timed the full 8.5 µs at **209.07 core-s with zero offset** and
  **76.71 core-s with 1 mV**, a **2.7× speedup**. The 100 µV row in its
  400 ns sweep reports timepoints, reversals and dwell. [DR-0029 timing experiment](DR-0029-tie-loop-decision-chatter.md#the-cost-the-chatter-actually-carries)

  On the current `f6eeac7` deck `2a6bfef4…`, `sf_27c_2.97v`
  passes with zero offset (`20261125-193834-c361768`), and 39/39 scored grid
  points pass (`20261117-094722-0185db3`). Paying the experiment's definition
  while the loop is still answering its own question everywhere it is scored
  is the wrong trade.

**What would license it later, stated so a future record does not have to
invent the bar.** A record adopting a `tie` offset should carry: (a) the full
45-point grid re-run at the proposed offset, scoring **at least** the scored
coverage of the governing committed-deck grid (`29/45` on `cd57d203…`;
`39/45` on `2a6bfef4…`); (b) a measurement that the asymptotic differential
stays above `vntol` by a stated margin at every corner; (c) a restated
`claim` and a restated DR-0008 consequence that
say what "near" now means numerically; and (d) an explicit disposition of
whether the exact-tie loop is *replaced* or *joined*. None of those exists
today.

### Candidate 2 — strobe the comparator — **rejected on cost to the rest of the family, which #332 raises rather than lowers**

DR-0029 §Alternatives candidate 1 already enumerated the consequences, and
they are carried here rather than re-derived: `gen_sar_logic._loop` emits one
comparator for every loop of every deck in this family, so **strobing all
five** stops `lt`/`xl`/`bad` measuring what they exist to measure — the margin
between a *continuous-time* decision and the latching edge — forcing
re-derivation of the 40/50/70 ns `cmp_delay` brackets, **DR-0010's bisected
50 ns / 52 ns boundary**, the decks' own committed header text, and the
existing evidence in `sim/sar-logic-timing/`,
`sim/sar-logic-timing-gates-ok/`'s 45-point grid and the five-loop parent's
records. **Strobing only `tie`** destroys the `ok`-vs-`tie` control that let
#310 attribute the chatter to the stimulus in the first place — the two decks
run the identical comparator and identical `cmp_out_rc` and differ only in
stimulus. And a strobe instant has to come from somewhere: deriving it from
`clk` writes the bit-trial cadence into the stimulus of the loop whose sole
cadence claim is that the *DUT* keeps that cadence.

#332 changes the balance in two ways, one for and one against, and both are
recorded:

- **For strobing.** On `cd57d203…`, the longest measured stretch with a
  quiescent supply and a differential below 1 nV lasted 0.1693 ns, ending at
  the abort, 6.6 ns before the next clock edge (#332 Evidence 5). A comparator
  strobed only on clock edges would hold its output throughout that window.
  As DR-0029 observes, the strobe would still sample a hard sign test at the
  threshold once per bit trial.
- **Against (new, and decisive)**: `lt` and `xl` originally had **zero**
  points that completed the ratified transient across two `c6d73a3` 45-point
  grids (#303, `20260920-182006-2422cac` / `20260921-021359-2422cac`), and
  their own aborts were a separate mechanism (#343). The family cannot absorb
  a model change that re-dates `ok`'s and the parent's evidence to chase a
  `tie` corner that already completes on `2a6bfef4…`. A strobed model belongs
  to a deck designed around it, not a retrofit across an active timing family.

### Candidate 3 as a bare "no change" — **not sufficient, and not what is ratified here**

Restating DR-0029 unchanged would leave three of its statements standing that
the #332 measurement on `cd57d203…` contradicts: that the differential sits at
the solver's noise floor (it reaches the floating-point floor, confirmed on
both `cd57d203…` and `9a9405e6…`); that the exposure is the DUT's `cmp` port
sitting in the standard cells' 0.8–2.5 V switching band (at `sf_27c_2.97v` on
`cd57d203…`, `v(tie_cmpo)` stayed at 2.9698 ± 0.0001 V during the terminal
window, well above the switching band, while each restarting `cmp_out_rc` edge
drove a 197.8 µA circuit displacement current into `vvdd_gate` through the
DUT's input cells that `vvdd_gate#branch`'s `reltol·|I| + abstol` convergence
test could not retire on a 4.8 nA quiescent row — flagged as inference in #332
Evidence 4); and that "#303's remaining
`tie` coverage can be scheduled against the decks exactly as they stand"
without stating the scored coverage or attributing an abort to its run
(as #332 did for `sf_27c_2.97v` on `cd57d203…`).
Items 5 and 6 of the Decision exist because of those three.

### Candidate 4 — loosen relative tolerance to clear the historical abort

On deck `cd57d203…`, #332 Evidence 6 measured **8.416 ns of mid-rail dwell**
with default solver tolerances and 2,446 accepted timepoints through the abort
at 399.655 ns. With `reltol=1e-2`, ngspice completed 410 ns in 848 accepted
timepoints and reported **205.451 ns of mid-rail dwell**. The 24.4× ratio
compares the reported dwell durations over those two runs. The looser tolerance
changed the diagnostic as well as the convergence outcome on that corner
and deck. The existing manifest regression test preserves the settings
under which the grid was recorded. The follow-on compares full 8.5 µs
GF180 runs at `sf_27c_2.97v`, varying `reltol` and Gear independently
against the default run. [Issue #1270](https://github.com/2AMLogic/gf180-sar-adc/issues/1270)

Both cited sky130 SAR ADC decision records are **proposed** at revision
`faac3832`. DR-018 keeps the midscale stimulus and limits what a code at
the metastable MSB can establish about supply sensitivity. DR-0033 likewise
keeps the exact-tie stimulus and
limits the claim to what the measurements resolve.
[sky130 DR-018](https://github.com/2AMLogic/sky130-sar-adc/blob/faac3832539b29b2de1b2b6c09ab3557a207d5c2/spec/decision-records/DR-018-midscale-code-metastable-msb.md#decision)

In the sky130 full-conversion transient, default settings produced a
438 LSB error with unscheduled register transitions. Either tightening
`reltol` to `1e-4` or using Gear alone removed that event in a controlled
comparison. DR-023 proposes both for that experiment. The GF180 evidence
here is a truncated transient on `cd57d203…`. The six historical code
errors have a separately measured readout cause. Neither observation tests
Gear on GF180 or establishes that default integration is converged.
[sky130 DR-023](https://github.com/2AMLogic/sky130-sar-adc/blob/faac3832539b29b2de1b2b6c09ab3557a207d5c2/spec/decision-records/DR-023-full-conversion-transient-solver-policy.md#decision)

### Candidate 5 — move `CMP_OUT_RC` — **sets the displacement current, with measured current-vs-dwell trade-offs**

Because the reversal excursion on `vvdd_gate` is a real circuit displacement
current driven through the DUT's input cells by the restarting `cmp_out_rc`
edge, `CMP_OUT_RC` directly sets its amplitude (#332 Evidence 4): **826 µA**
at `1k,10f` (tau = 10 ps), **197.8 µA** at the committed `1k,100f` (tau = 100
ps), and **78 µA** at `10k,10f` (tau = 100 ps, 10× higher drive impedance).
At `sf_27c_2.97v` on base deck `cd57d203…`, the `1k,1p`, `1k,10f` and
`10k,10f` probes all reached their 410 ns stop time (#332 Evidence 5), each
trading displacement current against mid-rail dwell or hazard-window duration:

- **`1k,10f` (tau = 10 ps)**: raises the displacement current 4.2× to
  **826 µA** and lengthens the qualifying idle+sub-resolution hazard window to
  **0.4485 ns** (vs 0.1693 ns baseline), with 6.551 ns mid-rail dwell.
- **`1k,1p` (tau = 1 ns)**: accumulates **391.326 ns** of mid-rail dwell
  (46× the aborting baseline's 8.416 ns).
- **`10k,10f` (tau = 100 ps, 10× higher drive impedance)**: cuts the
  displacement current 2.5× to **78 µA** (0.0000 ns qualifying hazard window),
  but increases mid-rail dwell 6.8× to **57.232 ns** (vs 8.416 ns baseline) by
  driving the DUT input capacitance through 10× higher source resistance.

These observations apply to 410 ns single-corner probes on `cd57d203…`. None
of the three alternatives was tested through 8.5 µs or on current deck
`2a6bfef4…`, where the committed `1k,100f` network passes at
`sf_27c_2.97v` (`20261125-193834-c361768`). The committed
network addresses #296 across the timing family, and changing it would require
re-measuring all affected sibling decks (`ok`/`lt`/`xl`/`bad`).

### Candidate 6 — relax or re-scope a `tb.json` bound — **not applicable and forbidden**

Neither bound is implicated: an abort never reaches a measurement, so moving a
bound would hide an ERROR rather than change anything about convergence.

## Consequences

- **The October probes establish repeatability under the reported conditions.**
  At `sf_27c_2.97v`, the reviewer reproduced the historical
  `t = 3.99655e-07` abort on `cd57d203…`. The paired `9a9405e6…` run
  completed to 410 ns, and the November run on `2a6bfef4…` reached the
  [8.5 µs endpoint](#single-corner) and passed both bounds. Only the first
  two probed the comparator differential at the old abort time.
- **Every `tie` claim now carries its grid record's scored coverage**, and
  that is a real constraint on what this block can say, not a bookkeeping
  note. On historical record `20260920-020802-2043286` (`cd57d203…`),
  `tie_conv_period_ns` is substantiated at **29/45** points and unknown at 16.
  On current governing grid `20261117-094722-0185db3` (`2a6bfef4…`), both
  claims are substantiated at **39/45** points (all PASS) and unknown at 6;
  subset record `20261125-193834-c361768` additionally scores `sf_27c_2.97v`
  as PASS on `2a6bfef4…`. Correcting the text that presents the grid as
  full-PVT is **gated on ratification** and lands in #363 Part B (see Spec
  lines affected).
- **The six November grid gaps need execution coverage.** Two `ss` points
  still lack a measurement after the 900 s timeouts. Three `sf` points
  still lack a measurement after the Spot interruption. The separate PASS
  for `sf_27c_2.97v` supplies single-corner evidence. All six entries
  retain their original ERROR status in the November 17 grid. #363 assigns
  recovery of the five outstanding points to #303. The gaps do not rank
  alike: `ss_125c_2.97v` (slow, hot, low supply) is the worst case for setup
  at the 62.5 ns clock, so #303 recovers it first, then `ss_27c_3.63v`.
- **Bad consequence, stated plainly**: this record establishes **no predictive
  rule** for which corners or deck hashes abort. #332 explicitly declined to
  claim one on `cd57d203…` (one of its ten rows had a longer hazard window and
  reached the 410 ns stop time), and `9a9405e6…` showed that even five
  measurement-only lines could change the outcome. If a future deck hash
  returns solver aborts, item 5 forces each to be attributed individually on
  that hash, and nothing here makes that cheaper.
- **Bad consequence, stated plainly**: the strongest argument *against* this
  record is candidate 1's. At `sf_27c_2.97v` on base deck `cd57d203…`, the
  100 µV offset moved the input by 0.034 LSB and the probe reached 410 ns.
  At the same corner on current deck `2a6bfef4…`, the November 25 run
  passed both bounds at zero offset (`20261125-193834-c361768`).
  A reader who wants to trade exact-tie fidelity for
  runtime or full-box convergence should re-open it with the four items listed
  under candidate 1.
- **The DUT-facing node stayed above the switching band in the terminal
  window.** At the abort on `cd57d203…`, #332 measured `v(tie_cmpo)` at
  2.96980 V, about 200 µV below the 2.970 V rail. The ~10 µV figure is the
  estimated movement during one short reversal. The upstream hard decision
  `v(tie_cmpd)` switched between 0 and 2.970 V.
  The convergence probe in the evidence table reports both nodes with `--probe`.
- **A passing `tie_code_deviation` places the scored codes within 1 LSB of
  512.** The readout takes the maximum of `abs(v(tie_code)-512)` over the
  scored windows. The inclusive bound admits codes 511, 512 and 513. Of the
  39 passing rows in `20261117-094722-0185db3`, 21 report a deviation of 1
  and 18 report 0. A deviation of 1 loses the direction of the error. The
  separate November 25 corner reports 0. On historical deck `cd57d203…`,
  #337 decoded the bits at every settled conversion of the six failing
  corners and observed 511 or 512. Their reported 512 **LSB deviation**
  came from sampling the register during a transition. [#337 decoded samples](../../sim/sar-logic-timing-gates-tie/investigations/20260921-issue-337-tie-code-deviation-decode-transient.md#evidence-3--instantaneous-vs-settled-all-six-failing-points-plus-a-control)
- **This record licenses nothing outside this loop.** A chattering decision in
  a loop whose input is *not* pinned on the decision threshold is a defect,
  not a model property. In particular it says nothing about `lt`/`xl`'s aborts
  on the same `vvdd_gate#branch` node (#343): those are on decks whose only
  structural difference from the converging `ok` deck is an ideal lossless
  transmission line, and their leading hypothesis is unrelated to this one.
- **What becomes easier**: nothing in the testbench circuit or bounds changes,
  so no evidence record is invalidated and no bound moves. Any future `tie`
  abort investigation can test #332's displacement-current / `vvdd_gate#branch`
  mechanism against its own trace. On `cd57d203…`, the restarting `cmp_out_rc`
  edge drove a 197.8 µA real circuit displacement current into `vvdd_gate`
  through the DUT's input cells on a row carrying 4.8 nA (scaling as 826 /
  197.8 / 78 µA across `1k,10f` / `1k,100f` / `10k,10f`), an `h`-independent
  perturbation inferred to defeat `vvdd_gate#branch`'s `reltol·|I| + abstol`
  convergence test.

## Spec lines affected

- [`DR-0029`](DR-0029-tie-loop-decision-chatter.md) — `Status` /
  `Superseded by` — **changed** (superseded by this record in PR #413
  without itself being ratified; back-pointer is now in force). Its Context,
  Decision, Alternatives considered and Consequences are left exactly as
  written, per `README.md`'s append-only rule.
- [`DR-0008`](DR-0008-sar-logic-synchronous.md) — the near-metastable
  consequence ("corrupts at most one bit and cannot stall the conversion";
  "drdy keeps arriving every 16 clocks even with the comparator pinned on an
  exact tie") — **clarified (no value change)**, and **not** superseded. It
  remains DR-0008's design requirement. The records measured the mean `drdy`
  period (rise 2 to rise 7, divided by 5), which was within 999.9 … 1000.1 ns
  at 29 of 45 points on `cd57d203…` (`20260920-020802-2043286`) and at 39 of
  45 points on current deck `2a6bfef4…` (`20261117-094722-0185db3`); the
  separate zero-offset run at `sf_27c_2.97v` (`20261125-193834-c361768`)
  reported a 1000 ns mean. All four SAR-logic timing manifests sharing
  `(b-a)/5*1e9` (`sim/sar-logic-timing-gates-tie/testbench/tb.json`,
  `sim/sar-logic-timing-gates-ok/testbench/tb.json`,
  `sim/sar-logic-timing-gates/testbench/tb.json` and DR-0008's rung-1 ideal
  `sim/sar-logic-timing/testbench/tb.json`) compute this five-interval mean.
  Under item 6, citations of DR-0008's "drdy keeps arriving every 16 clocks"
  sentence — and every `*_conv_period_ns` across those four decks (#363 Part B
  and #1290) — must identify this evidence as a five-interval mean. When
  ngspice fails to converge, the solver cannot produce the transient needed to
  assess cadence. Item 5 ties that attribution to the recorded run.
- [`DR-0031`](DR-0031-power-up-first-conversion-validity.md) — mechanism B and
  part 2 — **clarified (no value change)**; #337 extended its reach to the
  `tie` deck's own corners, and its part 2 was executed in #327 (commit
  `60336f22`). Note that DR-0031 itself remains `Status: proposed` and is not
  ratified by this record.
- `sim/sar-logic-timing-gates-tie/testbench/tb.json` — `claim`,
  `tie_code_deviation`, `tie_conv_period_ns` — numeric pass/fail bounds
  **unchanged** (no relaxation; listed so the record is explicit that it moves
  none of them). Non-relaxing truncation/completion guards are not frozen
  (#1291). Wording changes land in #363 Part B, as set out next. Its `claim`
  string and the `tie_conv_period_ns` description still say "drdy exactly 16
  clocks apart", and the November 25 record copied the `claim` verbatim; the
  measurement is the five-interval mean, so Part B must reword both strings
  as well as the note. Its `Note` text still carries DR-0029's superseded
  "~1e-7 V … the solver's own noise floor" characterisation. The November 25
  record inherited that note from the manifest. Its run measured code and
  cadence only. The high-precision comparator differential and `cmp_out_rc`
  displacement current come from the historical #332 probe (Context and
  Decision above). Until #363 Part B lands, no external or buyer-facing
  citation may quote those unamended strings (Decision item 6). The #363
  Part B update must also qualify the manifest's 511/512 wording with the
  measured 1 LSB bound. It must reword the `claim` string, both measurement
  descriptions and the `Note` together, and update
  `sim/sar-logic-timing-gates-tie/README.md` before the manifest is used for
  another evidence record.
- `sim/sar-logic-timing-gates-ok/testbench/tb.json`,
  `sim/sar-logic-timing-gates/testbench/tb.json`, and
  `sim/sar-logic-timing/testbench/tb.json` — **unchanged in PR #413**;
  governed by Decision item 6's five-interval-mean rule for every
  `*_conv_period_ns` (`(b-a)/5*1e9` across `RISE=2`..`RISE=7`), with
  manifest description rewording tracked in #1290.
- [`sim/sar-logic-timing-gates-tie/README.md`](../../sim/sar-logic-timing-gates-tie/README.md) —
  **added in PR #413** (per `sim/README.md`): standing experiment-directory
  errata reachable by any standalone reader of the uneditable append-only
  records `20260920-020802-2043286`, `20261117-094722-0185db3` and
  `20261125-193834-c361768`, flagging their inherited `Claim` ("drdy exactly
  16 clocks apart") and DR-0029 `Note` ("~1e-7 V … the solver's own noise
  floor") wording as superseded by DR-0033 and documenting the pre-Part-B
  citation hold. Updated by #363 Part B when `tb.json` is reworded.
- `design/sar-logic/rtl/README.md` (the `#322` and `#303 (continued)` entries
  of *Verification performed*) — **unchanged**, same gating (#363 Part B;
  Part A merged in PR #374).
- `sim/sar-logic-timing-gates-tie/records/20260920-020802-2043286.md` and
  `sim/sar-logic-timing-gates-tie/records/20261117-094722-0185db3.md` — **not
  touched**: `sim/` records are append-only (`sim/README.md`), and a
  timestamped measurement stays true regardless of what supersedes the record
  that interprets it. `sim/sar-logic-timing-gates-tie/records/20261125-193834-c361768.md`
  is added as append-only subset evidence for `sf_27c_2.97v` on `2a6bfef4…`;
  its inherited `Claim`/`Note` errata are recorded in
  `sim/sar-logic-timing-gates-tie/README.md` because the record itself cannot
  be edited.
- `README.md#target-specification` — none. This record changes no target
  specification row.
