# Work Plan

Current queue from GitHub labels. Updated through Guide document maintenance.

<!-- guide:plan-body:start -->
_Generated: 2026-12-31T10:00:28Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#1489**: sim: 45-point grid of record for the corrected CDAC leg-load deck (#1471) *(held: champion ratification hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

_None._

## Important

`loom:important`; taken before unlabelled work.

- **#303**: sar-logic-timing-gates: run the approved Stage D `bad`-loop diagnostic (scored `bad` record still open) *(held)*
- **#617**: Re-qualify vdd-switching-event, vdd-full-pvt, vcm-full-pvt, vdd-drive-impedance under open_pdks f6eeac7 (part of #595)
- **#643**: T1 item 5 (corner verification, analog): emit the harness PVT sweeps for the ratified rows as klt sim envelopes and cite them as 5.analog *(held)*
- **#652**: Adopt klayout-tools 0.10.0 for power analysis and the signoff grader
- **#654**: T1 item 6 (Monte Carlo, analog): declare the statistical row set and run the comparator-inclusive ADC_BLOCK offset population *(held)*
- **#655**: ADC_BLOCK comparator-inclusive offset 3σ Monte Carlo population + klt yield report (split from #654)
- **#937**: T1 item 5 (analog), first increment of #643: cite the klt sim envelopes that already exist for campaigns re-qualified under open_pdks f6eeac7, declare every other ratified row a gap *(held)*
- **#1320**: Expected-code reference of the 64-conversion functional deck is biased +0.19 LSB by the ramp rate — err_* = −1 at ss_125c_2.97v
- **#1402**: layout: MOSFETs have no Poly2 end cap and field Poly2 abuts COMP (native DRC PL.4/PL.5/DF.6 on adc_block)
- **#1404**: layout: CDAC dummy caps have FuseTop without CAP_MK (native DRC MIMTM.7)
- **#1471**: Run the 45-point grid on the corrected CDAC leg-load deck (DR-0056, follow-up to #1319)

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

- **#1320**: Expected-code reference of the 64-conversion functional deck is biased +0.19 LSB by the ramp rate — err_* = −1 at ss_125c_2.97v — open PR #1322 (held)
- **#1404**: layout: CDAC dummy caps have FuseTop without CAP_MK (native DRC MIMTM.7) — open PR #1474 (held)

## In Progress

Issues currently being built (`loom:building`).

- **#328**: Clear sar_ctrl state on start and verify the first conversion after power-up
- **#652**: Adopt klayout-tools 0.10.0 for power analysis and the signoff grader
- **#655**: ADC_BLOCK comparator-inclusive offset 3σ Monte Carlo population + klt yield report (split from #654)
- **#1367**: Use the exact-build klt check for the DRC, LVS and parasitics runners
- **#1402**: layout: MOSFETs have no Poly2 end cap and field Poly2 abuts COMP (native DRC PL.4/PL.5/DF.6 on adc_block)
- **#1403**: CDAC unit MiM cap is 16 um2, below the 25 um2 minimum (native DRC MIMTM.8a) -- needs a spec decision
- **#1471**: Run the 45-point grid on the corrected CDAC leg-load deck (DR-0056, follow-up to #1319)

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#1415**: sim(adc-enob-fft): record the #974 bin-115 raw-log reproduction attempt (0/4 pinned hashes reproduce; figures do)
- **#1472**: sim(sar-logic-timing-gates-bad): Stage D not launched a fourth time; no fleet room in 69 readings

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

- **#1489**: sim: 45-point grid of record for the corrected CDAC leg-load deck (#1471) — closes #1471 *(held: champion ratification hold)*

## Proposed

Issues carrying `loom:curated`.

- **#303**: sar-logic-timing-gates: run the approved Stage D `bad`-loop diagnostic (scored `bad` record still open) *(curated)* *(held)*
- **#328**: Clear sar_ctrl state on start and verify the first conversion after power-up *(curated)*
- **#464**: Auditor Capability Request: Python 3 unavailable on audit host *(curated)* *(held)*
- **#595**: Re-qualify timing/switching/sampling records under open_pdks f6eeac7 (part of #515) *(curated)* *(held)*
- **#617**: Re-qualify vdd-switching-event, vdd-full-pvt, vcm-full-pvt, vdd-drive-impedance under open_pdks f6eeac7 (part of #595) *(curated)*
- **#652**: Adopt klayout-tools 0.10.0 for power analysis and the signoff grader *(curated)*
- **#654**: T1 item 6 (Monte Carlo, analog): declare the statistical row set and run the comparator-inclusive ADC_BLOCK offset population *(curated)* *(held)*
- **#655**: ADC_BLOCK comparator-inclusive offset 3σ Monte Carlo population + klt yield report (split from #654) *(curated)*
- **#753**: Re-qualify the seven gate-level SAR-logic grids under open_pdks f6eeac7 (part of #596) *(curated)* *(held)*
- **#863**: tb_kickback.spice header still calls the fixed-V_cm excitation the converter's 'actual operating condition' *(curated)* *(held)*
- **#937**: T1 item 5 (analog), first increment of #643: cite the klt sim envelopes that already exist for campaigns re-qualified under open_pdks f6eeac7, declare every other ratified row a gap *(curated)* *(held)*
- **#974**: Store the four bin-115 raw logs from #943 in the artifact store *(curated)* *(held)*
- **#1320**: Expected-code reference of the 64-conversion functional deck is biased +0.19 LSB by the ramp rate — err_* = −1 at ss_125c_2.97v *(curated)*
- **#1402**: layout: MOSFETs have no Poly2 end cap and field Poly2 abuts COMP (native DRC PL.4/PL.5/DF.6 on adc_block) *(curated)*
- **#1403**: CDAC unit MiM cap is 16 um2, below the 25 um2 minimum (native DRC MIMTM.8a) -- needs a spec decision *(curated)*
- **#1404**: layout: CDAC dummy caps have FuseTop without CAP_MK (native DRC MIMTM.7) *(curated)*
- **#1426**: PEX runner probes klt identity and runs klt pex from different working directories *(curated)* *(held)*
- **#1471**: Run the 45-point grid on the corrected CDAC leg-load deck (DR-0056, follow-up to #1319) *(curated)*

## Proposed (Architect / Hermit)

- **#1468**: Remove sar_reserve_placement.py: the DR-0042 fit check no longer runs on the current adc_block.gds *(hermit)* *(held)*
- **#1485**: Use one campaign result handler in sim/characterize.sh *(hermit)*
- **#1487**: Use the shared SAR cell-library constant in LEF and fleet staging *(hermit)*
- **#1490**: Drop the unused corner argument from SAR gate replay verdicts *(hermit)*
- **#1493**: Drop the unused repo_root argument from flow_env.klt_version *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 1 |
| Very important | 0 |
| Important | 11 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 7 |
| Held, no other bucket | 4 |
| PRs awaiting review | 2 |
| Approved PRs awaiting merge | 1 |
| Curated | 18 |
| Architect / Hermit proposals | 5 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
