# Work Plan

Current queue from GitHub labels. Updated through Guide document maintenance.

<!-- guide:plan-body:start -->
_Generated: 2026-12-23T20:06:37Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#1334**: build(layout): adopt klayout-tools 0.10.0 for DRC, LVS and parasitic extraction *(held: champion critical-file hold)*
- **#1336**: docs(spec): pin the tap-pitch re-route as the shipped sar_ctrl macro *(held: champion ratification hold)*
- **#1362**: refactor: share nightly ngspice and PDK setup through local actions *(held: champion critical-file hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

_None._

## Important

`loom:important`; taken before unlabelled work.

- **#593**: Re-qualify device/comparator characterization records under open_pdks f6eeac7 (part of #515) *(held)*
- **#617**: Re-qualify vdd-switching-event, vdd-full-pvt, vcm-full-pvt, vdd-drive-impedance under open_pdks f6eeac7 (part of #595) *(held)*
- **#643**: T1 item 5 (corner verification, analog): emit the harness PVT sweeps for the ratified rows as klt sim envelopes and cite them as 5.analog *(held)*
- **#652**: Adopt klayout-tools 0.10.0 for shared layout, power, and signoff
- **#655**: ADC_BLOCK comparator-inclusive offset 3σ Monte Carlo population + klt yield report (split from #654) *(held)*
- **#838**: layout: clear SB.10 on the comparator load resistors with the fixed extraction deck *(held)*
- **#867**: Re-take the block PEX and the five extracted campaigns after the 0.8.0 layout family (T1 item 7 reports input: CHANGED) *(held)*
- **#937**: T1 item 5 (analog), first increment of #643: cite the klt sim envelopes that already exist for campaigns re-qualified under open_pdks f6eeac7, declare every other ratified row a gap *(held)*
- **#1348**: Complete the 1× extracted FFT baseline at both tones for the remaining 23 corners
- **#1357**: Fetch Git history for the nightly stage 1 width-variant tests

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#652**: Adopt klayout-tools 0.10.0 for shared layout, power, and signoff
- **#1304**: sar_ctrl: the f6eeac7 P&R re-route is byte-reproducible but differs from the committed macro — adopt it, or pin the committed trio as the shipped layout (from #754)
- **#1319**: Resolve raw nside_cells_df overshoot at four functional gate-deck corners
- **#1320**: Expected-code reference of the 64-conversion functional deck is biased +0.19 LSB by the ramp rate — err_* = −1 at ss_125c_2.97v
- **#1348**: Complete the 1× extracted FFT baseline at both tones for the remaining 23 corners
- **#1360**: Share the ngspice and PDK setup steps across the nightly-pdk.yml jobs
- **#1376**: sim harness: resolve deferred batch files from the --collect directory

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

_None._

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#1334**: build(layout): adopt klayout-tools 0.10.0 for DRC, LVS and parasitic extraction *(held: champion critical-file hold)*
- **#1336**: docs(spec): pin the tap-pitch re-route as the shipped sar_ctrl macro — closes #1304 *(held: champion ratification hold)*
- **#1362**: refactor: share nightly ngspice and PDK setup through local actions — closes #1360 *(held: champion critical-file hold)*
- **#1377**: fix(harness): collect a deferred submission from the directory given — closes #1376

## Proposed

Issues carrying `loom:curated`.

- **#464**: Auditor Capability Request: Python 3 unavailable on audit host *(curated)* *(held)*
- **#593**: Re-qualify device/comparator characterization records under open_pdks f6eeac7 (part of #515) *(curated)* *(held)*
- **#595**: Re-qualify timing/switching/sampling records under open_pdks f6eeac7 (part of #515) *(curated)* *(held)*
- **#596**: Re-qualify sar-logic flow, parasitics and LVS reports under open_pdks f6eeac7 (part of #515) *(curated)* *(held)*
- **#617**: Re-qualify vdd-switching-event, vdd-full-pvt, vcm-full-pvt, vdd-drive-impedance under open_pdks f6eeac7 (part of #595) *(curated)* *(held)*
- **#652**: Adopt klayout-tools 0.10.0 for shared layout, power, and signoff *(curated)*
- **#654**: T1 item 6 (Monte Carlo, analog): declare the statistical row set and run the comparator-inclusive ADC_BLOCK offset population *(curated)* *(held)*
- **#655**: ADC_BLOCK comparator-inclusive offset 3σ Monte Carlo population + klt yield report (split from #654) *(curated)* *(held)*
- **#753**: Re-qualify the seven gate-level SAR-logic grids under open_pdks f6eeac7 (part of #596) *(curated)* *(held)*
- **#838**: layout: clear SB.10 on the comparator load resistors with the fixed extraction deck *(curated)* *(held)*
- **#863**: tb_kickback.spice header still calls the fixed-V_cm excitation the converter's 'actual operating condition' *(curated)* *(held)*
- **#937**: T1 item 5 (analog), first increment of #643: cite the klt sim envelopes that already exist for campaigns re-qualified under open_pdks f6eeac7, declare every other ratified row a gap *(curated)* *(held)*
- **#1067**: check_artifact_manifests.py verify stops at the artifact broker's per-caller rate limit after about 69 objects *(curated)* *(held)*
- **#1304**: sar_ctrl: the f6eeac7 P&R re-route is byte-reproducible but differs from the committed macro — adopt it, or pin the committed trio as the shipped layout (from #754) *(curated)*
- **#1319**: Resolve raw nside_cells_df overshoot at four functional gate-deck corners *(curated)*
- **#1320**: Expected-code reference of the 64-conversion functional deck is biased +0.19 LSB by the ramp rate — err_* = −1 at ss_125c_2.97v *(curated)*
- **#1357**: Fetch Git history for the nightly stage 1 width-variant tests *(curated)*
- **#1376**: sim harness: resolve deferred batch files from the --collect directory *(curated)*

## Proposed (Architect / Hermit)

- **#1365**: Remove the unread LVS expectation constants from gen_lvs_unit.py *(hermit)* *(held)*
- **#1367**: Use the exact-build klt check for the DRC, LVS and parasitics runners *(hermit)* *(held)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 3 |
| Very important | 0 |
| Important | 10 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 7 |
| Held, no other bucket | 9 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 4 |
| Curated | 18 |
| Architect / Hermit proposals | 2 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
