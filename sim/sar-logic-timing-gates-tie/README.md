# `sim/sar-logic-timing-gates-tie/` — Record Index and DR-0033 Errata

This directory holds the append-only PVT simulation records and root-cause
investigations for the single-loop gate-level exact-tie (`tie`) testbench of
`sar_ctrl_a` (split from `sim/sar-logic-timing-gates/` under #311).

Governing decision record:
[DR-0033](../../spec/decision-records/DR-0033-tie-loop-nonconvergence-coverage-hole.md)
(supersedes [DR-0029](../../spec/decision-records/DR-0029-tie-loop-decision-chatter.md)).

## Evidence rung and coverage

- **Evidence rung**: pre-layout gate-level schematic simulation (synthesized
  `gf180mcu_fd_sc_mcu7t5v0` netlist wrapped in SPICE; no place-and-route, no
  extracted parasitics, no STA). Under a forced exact tie, a passing
  `tie_code_deviation` places the scored codes within 1 LSB of 512. Datasheet
  DNL, INL and missing-code specifications require different measurements.
- **Governing 45-point grid** (`open_pdks f6eeac7`, `ngspice-47`, deck
  `2a6bfef4…`): [`records/20261117-094722-0185db3.md`](records/20261117-094722-0185db3.md)
  — **39 of 45** points scored (**39/39 PASS**, 0 FAIL, 6 ERROR). Three points
  timed out at 900 s (`ss_125c_2.97v`, `ss_27c_3.63v`, `sf_27c_2.97v`).
  One Spot interruption in job `klt-sim-475afca7e317` left three points
  unscored (`sf_-40c_3.63v`, `sf_27c_3.63v`, `sf_125c_3.63v`).
- **Supplemental single-corner re-measure** (same deck `2a6bfef4…`,
  `ngspice-47`, `timeout_s = 2400`):
  [`records/20261125-193834-c361768.md`](records/20261125-193834-c361768.md) —
  `sf_27c_2.97v` **PASSES** (`tie_code_deviation = 0`, five-interval mean
  `tie_conv_period_ns = 1000.0 ns`). The corner log timestamps `dev_tie` at
  the 8.5 µs stop time. [Endpoint evidence and retrieval command](../../spec/decision-records/DR-0033-tie-loop-nonconvergence-coverage-hole.md#single-corner)
  The November grid remains 39/45; full-PVT phrasing is gated on the planned
  2400 s grid re-run (#303) recovering the remaining unmeasured corners
  (`ss_125c_2.97v` first, then `ss_27c_3.63v` and the three `sf` points).
- **Historical 45-point grid** (`open_pdks c6d73a3`, `ngspice-46`, pre-#327
  deck `cd57d203…`): [`records/20260920-020802-2043286.md`](records/20260920-020802-2043286.md)
  — **29 of 45** points scored (`tie_conv_period_ns` 29/29 PASS;
  `tie_code_deviation` 23 PASS and 6 decode-transient FAILs explained by #337;
  15 timeouts; 1 solver abort at `sf_27c_2.97v` explained by #332).

## Standing errata for append-only records

Records under `records/` are append-only ([`sim/README.md`](../README.md)) and
are never edited in place. All three records above —
`20260920-020802-2043286`, `20261117-094722-0185db3`, and
`20261125-193834-c361768` — copied their **Claim** and **Note** fields verbatim
from [`testbench/tb.json`](testbench/tb.json) prior to #363 Part B's wording
update, which has since landed: the manifest's `claim`, both measurement
descriptions and its chatter `Note` now carry the corrected wording, and the
manifest gained a `SCORED COVERAGE` note. The corrections below therefore apply
to the records' inherited text — and to any citation of it — under
[DR-0033](../../spec/decision-records/DR-0033-tie-loop-nonconvergence-coverage-hole.md):

1. **Cadence wording (`Claim` and `tie_conv_period_ns` description)**: the
   copied text says `"drdy exactly 16 clocks apart"`. The actual measurement
   in `tb.json` is `(tie_b - tie_a) / 5 * 1e9` across `RISE=2`..`RISE=7`, which
   is the **five-interval mean `drdy` period** (999.9–1000.1 ns), not a
   per-conversion check of each individual 16-clock interval. Per DR-0033
   Decision item 6, every citation of `tie_conv_period_ns` (and every sibling
   `*_conv_period_ns` sharing `(b - a) / 5 * 1e9`, tracked in #1290) must
   identify it as a five-interval mean.
2. **Chatter regime and exposure (`Note: DECISION CHATTER IS EXPECTED HERE`)**:
   the copied text inherits superseded DR-0029's statement that the comparator
   differential sits at `"~1e-7 V — below the model's own resolution"` (i.e.
   `vntol`) and that the exposure is the DUT's `cmp` port dwelling mid-rail.
   #332 measured on deck `cd57d203…` that the differential decays seven orders
   further to the IEEE-754 floating-point floor (`0 … 3.8e-13 V`, median
   `3.4e-14 V` with two bit-identical timepoints), that `v(tie_cmpo)` stayed at
   `2.96980 V` during the terminal window, and that each reversal drove a real
   `197.8 µA` `cmp_out_rc` displacement current into `vvdd_gate` through the
   DUT's input cells on a `4.8 nA` quiescent row (scaling as `826 / 197.8 / 78
   µA` across `1k,10f` / `1k,100f` / `10k,10f`), inferred to defeat
   `vvdd_gate#branch`'s `reltol·|I| + abstol` convergence test. Record
   `20261125-193834-c361768` itself measured code deviation and cadence only.
3. **Settled code (the records' `Note` and inherited `tie_code_deviation`
   description)**. The text those records inherited named 511 and 512. The
   readout takes the maximum of
   `abs(v(tie_code)-512)` in the scored windows, so the inclusive 1 LSB bound
   admits 511, 512 and 513. On November 17, 21 of the 39 passing rows report
   a maximum deviation of 1. Either 511 or 513 can produce that value. The
   six historical corners in #337 have separate bit-by-bit decodes showing
   settled codes of 511 or 512. [Readout expression](testbench/tb_sar_logic_timing_gates_tie.spice) · [Historical decoded samples](investigations/20260921-issue-337-tie-code-deviation-decode-transient.md#evidence-3--instantaneous-vs-settled-all-six-failing-points-plus-a-control)

**Citation hold (DR-0033 item 6) — its Part B condition is met.** The hold
barred external and buyer-facing citations from quoting
`testbench/tb.json`'s unamended `claim` or measurement descriptions, or the
verbatim `Claim`/`Note` strings inherited by the three records above, until
#363 Part B updated `testbench/tb.json` and refreshed this README. #363 Part B
has now reworded the manifest's `claim`, `tie_code_deviation` and
`tie_conv_period_ns` descriptions and its `Note` together to the corrections
below, and refreshed this README. Two things still hold for any citation: the
manifest's numbers must be quoted with what item 6 requires — scored points
out of 45, the record ID or deck hash, the evidence rung, and the simulator
version and solver settings — and the three records above still carry the
unamended `Claim`/`Note` text, so a quote of their strings is a quote of
superseded wording unless it goes through the errata below.

## Investigations and follow-on tracking

- [`investigations/20260921-issue-332-quiescent-supply-row-nonconvergence.md`](investigations/20260921-issue-332-quiescent-supply-row-nonconvergence.md)
  — root cause of the `cd57d203…` `sf_27c_2.97v` abort (#332).
- [`investigations/20260921-issue-337-tie-code-deviation-decode-transient.md`](investigations/20260921-issue-337-tie-code-deviation-decode-transient.md)
  — root cause of the six `cd57d203…` `tie_code_deviation = 512` readings (#337).
- [`investigations/20261008-issue-413-two-deck-comparison.md`](investigations/20261008-issue-413-two-deck-comparison.md)
  — paired October 8 probes comparing `cd57d203…` and `9a9405e6…`.
- [`investigations/20261204-issue-1270-solver-comparison.md`](investigations/20261204-issue-1270-solver-comparison.md)
  — staged four-profile `reltol`/Gear solver comparison at `sf_27c_2.97v` (#1270).
- [`investigations/20261221-issue-1270-solver-comparison-results.md`](investigations/20261221-issue-1270-solver-comparison-results.md)
  — the measured four-profile `reltol`/Gear solver comparison at
  `sf_27c_2.97v` (#1270): the default profile completed and reproduced the
  November reference; the other three hit the 2400 s budget
  ([stored evidence](campaigns/20261221-solver-comparison-476e430d0ca5.md)).
- [`investigations/20261221-issue-1270-solver-retry-results.md`](investigations/20261221-issue-1270-solver-retry-results.md)
  — the authorized isolated retry of the `default` and `reltol` profiles at
  `sf_27c_2.97v` (#1270), one unit per worker on `simlong` with a 7200 s
  bound: the default control completed alone and reproduced the reference
  again; the `reltol` job was reclaimed by Spot before any readout
  ([stored evidence](campaigns/20261221-solver-retry-2483faa8ca74.md)).
- Follow-on issues: #363 Part B (`tb.json` wording + RTL README + this
  README's refresh) — landed; #1290 (sibling `*_conv_period_ns` manifest
  descriptions) and #1291 (`sim/harness/` transient stop-time check and
  aborted-row printout suppression) — closed; #1270 (the `reltol`/Gear solver
  comparison that decision item 6's solver-setting scope defers to) —
  run on 2026-12-21 (above), retried under the operator's ruling the same
  day; the `reltol` and Gear profiles are still unmeasured and the next
  step is undecided.
