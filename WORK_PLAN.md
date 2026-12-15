# Work Plan

Current queue from GitHub labels. Updated through Guide document maintenance.

<!-- guide:plan-body:start -->
_Generated: 2026-12-15T06:20:42Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#1321**: fix(sar-logic): clock the gate-level functional deck with explicit edge times; first complete 45-point grid (DR-0054) *(held: champion ratification hold)*
- **#1322**: fix(sar-logic): read the gate deck's expected code from a retained copy of the hold node *(held: champion ratification hold)*
- **#1323**: build(erc): adopt klayout-tools 0.10.0 for analog supply checks *(held: champion merge-risk hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#854**: Fix cold-corner sequencing failures on sar_ctrl_a (tt_-40c ring degeneration, sf_-40c stall, ss_-40c wrong decision + sel overshoot)

## Important

`loom:important`; taken before unlabelled work.

- **#593**: Re-qualify device/comparator characterization records under open_pdks f6eeac7 (part of #515) *(held)*
- **#617**: Re-qualify vdd-switching-event, vdd-full-pvt, vcm-full-pvt, vdd-drive-impedance under open_pdks f6eeac7 (part of #595) *(held)*
- **#643**: T1 item 5 (corner verification, analog): emit the harness PVT sweeps for the ratified rows as klt sim envelopes and cite them as 5.analog *(held)*
- **#652**: Bump klayout-tools pin 0.6.0, 0.7.0, 4 dev commits → 0.8.0
- **#838**: layout: clear SB.10 on the comparator load resistors with the fixed extraction deck *(held)*
- **#867**: Re-take the block PEX and the five extracted campaigns after the 0.8.0 layout family (T1 item 7 reports input: CHANGED) *(held)*
- **#937**: T1 item 5 (analog), first increment of #643: cite the klt sim envelopes that already exist for campaigns re-qualified under open_pdks f6eeac7, declare every other ratified row a gap *(held)*
- **#1226**: Route the next ADC offset collection pass to a batch launcher with artifact-store access *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

- **#652**: Bump klayout-tools pin 0.6.0, 0.7.0, 4 dev commits → 0.8.0 — open PR #1323 (held)

## In Progress

Issues currently being built (`loom:building`).

- **#854**: Fix cold-corner sequencing failures on sar_ctrl_a (tt_-40c ring degeneration, sf_-40c stall, ss_-40c wrong decision + sel overshoot)
- **#1304**: sar_ctrl: the f6eeac7 P&R re-route is byte-reproducible but differs from the committed macro — adopt it, or pin the committed trio as the shipped layout (from #754)
- **#1320**: Expected-code reference of the 64-conversion functional deck is biased +0.19 LSB by the ramp rate — err_* = −1 at ss_125c_2.97v

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

_None._

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#1321**: fix(sar-logic): clock the gate-level functional deck with explicit edge times; first complete 45-point grid (DR-0054) — closes #854 *(held: champion ratification hold)*
- **#1322**: fix(sar-logic): read the gate deck's expected code from a retained copy of the hold node *(held: champion ratification hold)*
- **#1323**: build(erc): adopt klayout-tools 0.10.0 for analog supply checks *(held: champion merge-risk hold)*

## Proposed

Issues carrying `loom:curated`.

- **#303**: Execute the full 45-point mos grid for sim/sar-logic-timing-gates/ now that #296's convergence fix has landed *(curated)* *(held)*
- **#464**: Auditor Capability Request: Python 3 unavailable on audit host *(curated)* *(held)*
- **#593**: Re-qualify device/comparator characterization records under open_pdks f6eeac7 (part of #515) *(curated)* *(held)*
- **#595**: Re-qualify timing/switching/sampling records under open_pdks f6eeac7 (part of #515) *(curated)* *(held)*
- **#596**: Re-qualify sar-logic flow, parasitics and LVS reports under open_pdks f6eeac7 (part of #515) *(curated)* *(held)*
- **#617**: Re-qualify vdd-switching-event, vdd-full-pvt, vcm-full-pvt, vdd-drive-impedance under open_pdks f6eeac7 (part of #595) *(curated)* *(held)*
- **#652**: Bump klayout-tools pin 0.6.0, 0.7.0, 4 dev commits → 0.8.0 *(curated)*
- **#654**: T1 item 6 (Monte Carlo, analog): declare the statistical row set and run the comparator-inclusive ADC_BLOCK offset population *(curated)* *(held)*
- **#655**: ADC_BLOCK comparator-inclusive offset 3σ Monte Carlo population + klt yield report (split from #654) *(curated)* *(held)*
- **#753**: Re-qualify the seven gate-level SAR-logic grids under open_pdks f6eeac7 (part of #596) *(curated)* *(held)*
- **#838**: layout: clear SB.10 on the comparator load resistors with the fixed extraction deck *(curated)* *(held)*
- **#854**: Fix cold-corner sequencing failures on sar_ctrl_a (tt_-40c ring degeneration, sf_-40c stall, ss_-40c wrong decision + sel overshoot) *(curated)*
- **#863**: tb_kickback.spice header still calls the fixed-V_cm excitation the converter's 'actual operating condition' *(curated)* *(held)*
- **#937**: T1 item 5 (analog), first increment of #643: cite the klt sim envelopes that already exist for campaigns re-qualified under open_pdks f6eeac7, declare every other ratified row a gap *(curated)* *(held)*
- **#1067**: check_artifact_manifests.py verify stops at the artifact broker's per-caller rate limit after about 69 objects *(curated)* *(held)*
- **#1270**: Compare ngspice defaults, tighter tolerance and Gear on the GF180 exact-tie deck *(curated)* *(held)*
- **#1304**: sar_ctrl: the f6eeac7 P&R re-route is byte-reproducible but differs from the committed macro — adopt it, or pin the committed trio as the shipped layout (from #754) *(curated)*
- **#1320**: Expected-code reference of the 64-conversion functional deck is biased +0.19 LSB by the ramp rate — err_* = −1 at ss_125c_2.97v *(curated)*

## Proposed (Architect / Hermit)

_None._

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 3 |
| Very important | 1 |
| Important | 8 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 3 |
| Held, no other bucket | 7 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 3 |
| Curated | 18 |
| Architect / Hermit proposals | 0 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
