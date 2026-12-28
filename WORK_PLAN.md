# Work Plan

Current queue from GitHub labels. Updated through Guide document maintenance.

<!-- guide:plan-body:start -->
_Generated: 2026-12-27T21:54:15Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#1385**: build: adopt klayout-tools 0.10.0 for power IR/EM and signoff *(held: champion critical-file hold)*
- **#1428**: ci: verify the ngspice release tarball's SHA-256 before building it *(held: champion critical-file hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

_None._

## Important

`loom:important`; taken before unlabelled work.

- **#617**: Re-qualify vdd-switching-event, vdd-full-pvt, vcm-full-pvt, vdd-drive-impedance under open_pdks f6eeac7 (part of #595) *(held)*
- **#643**: T1 item 5 (corner verification, analog): emit the harness PVT sweeps for the ratified rows as klt sim envelopes and cite them as 5.analog *(held)*
- **#652**: Adopt klayout-tools 0.10.0 for power analysis and the signoff grader
- **#654**: T1 item 6 (Monte Carlo, analog): declare the statistical row set and run the comparator-inclusive ADC_BLOCK offset population *(held)*
- **#655**: ADC_BLOCK comparator-inclusive offset 3σ Monte Carlo population + klt yield report (split from #654)
- **#867**: Re-take the 117-corner block PEX and re-point T1 item 7 (analog), which reports input: CHANGED
- **#886**: sim: re-run the five extracted PVT campaigns over the post-implant PEX netlists (stale since #836)
- **#937**: T1 item 5 (analog), first increment of #643: cite the klt sim envelopes that already exist for campaigns re-qualified under open_pdks f6eeac7, declare every other ratified row a gap *(held)*
- **#1348**: Complete the 1× extracted FFT baseline at both tones for the remaining 23 corners
- **#1402**: layout: MOSFETs have no Poly2 end cap and field Poly2 abuts COMP (native DRC PL.4/PL.5/DF.6 on adc_block) *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

- **#1320**: Expected-code reference of the 64-conversion functional deck is biased +0.19 LSB by the ramp rate — err_* = −1 at ss_125c_2.97v — open PR #1322 (held)

## In Progress

Issues currently being built (`loom:building`).

- **#652**: Adopt klayout-tools 0.10.0 for power analysis and the signoff grader
- **#655**: ADC_BLOCK comparator-inclusive offset 3σ Monte Carlo population + klt yield report (split from #654)
- **#1319**: Resolve raw nside_cells_df overshoot at four functional gate-deck corners
- **#1348**: Complete the 1× extracted FFT baseline at both tones for the remaining 23 corners
- **#1363**: Verify the ngspice release tarball's SHA-256 before building it in CI
- **#1367**: Use the exact-build klt check for the DRC, LVS and parasitics runners
- **#1396**: Run the PDK's native DRC deck on adc_block before the comparator resistor fix is drawn
- **#1403**: CDAC unit MiM cap is 16 um2, below the 25 um2 minimum (native DRC MIMTM.8a) -- needs a spec decision

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#1415**: sim(adc-enob-fft): record the #974 bin-115 raw-log reproduction attempt (0/4 pinned hashes reproduce; figures do)

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

- **#1385**: build: adopt klayout-tools 0.10.0 for power IR/EM and signoff — closes #652 *(held: champion critical-file hold)*
- **#1428**: ci: verify the ngspice release tarball's SHA-256 before building it — closes #1363 *(held: champion critical-file hold)*

## Proposed

Issues carrying `loom:curated`.

- **#303**: sar-logic-timing-gates: run the approved Stage D `bad`-loop diagnostic (scored `bad` record still open) *(curated)* *(held)*
- **#464**: Auditor Capability Request: Python 3 unavailable on audit host *(curated)* *(held)*
- **#595**: Re-qualify timing/switching/sampling records under open_pdks f6eeac7 (part of #515) *(curated)* *(held)*
- **#596**: Re-qualify sar-logic flow, parasitics and LVS reports under open_pdks f6eeac7 (part of #515) *(curated)* *(held)*
- **#617**: Re-qualify vdd-switching-event, vdd-full-pvt, vcm-full-pvt, vdd-drive-impedance under open_pdks f6eeac7 (part of #595) *(curated)* *(held)*
- **#652**: Adopt klayout-tools 0.10.0 for power analysis and the signoff grader *(curated)*
- **#654**: T1 item 6 (Monte Carlo, analog): declare the statistical row set and run the comparator-inclusive ADC_BLOCK offset population *(curated)* *(held)*
- **#655**: ADC_BLOCK comparator-inclusive offset 3σ Monte Carlo population + klt yield report (split from #654) *(curated)*
- **#753**: Re-qualify the seven gate-level SAR-logic grids under open_pdks f6eeac7 (part of #596) *(curated)* *(held)*
- **#863**: tb_kickback.spice header still calls the fixed-V_cm excitation the converter's 'actual operating condition' *(curated)* *(held)*
- **#867**: Re-take the 117-corner block PEX and re-point T1 item 7 (analog), which reports input: CHANGED *(curated)*
- **#937**: T1 item 5 (analog), first increment of #643: cite the klt sim envelopes that already exist for campaigns re-qualified under open_pdks f6eeac7, declare every other ratified row a gap *(curated)* *(held)*
- **#974**: Store the four bin-115 raw logs from #943 in the artifact store *(curated)* *(held)*
- **#1319**: Resolve raw nside_cells_df overshoot at four functional gate-deck corners *(curated)*
- **#1320**: Expected-code reference of the 64-conversion functional deck is biased +0.19 LSB by the ramp rate — err_* = −1 at ss_125c_2.97v *(curated)*
- **#1363**: Verify the ngspice release tarball's SHA-256 before building it in CI *(curated)*
- **#1396**: Run the PDK's native DRC deck on adc_block before the comparator resistor fix is drawn *(curated)*
- **#1402**: layout: MOSFETs have no Poly2 end cap and field Poly2 abuts COMP (native DRC PL.4/PL.5/DF.6 on adc_block) *(curated)* *(held)*
- **#1403**: CDAC unit MiM cap is 16 um2, below the 25 um2 minimum (native DRC MIMTM.8a) -- needs a spec decision *(curated)*
- **#1404**: layout: CDAC dummy caps have FuseTop without CAP_MK (native DRC MIMTM.7) *(curated)* *(held)*
- **#1426**: PEX runner probes klt identity and runs klt pex from different working directories *(curated)* *(held)*

## Proposed (Architect / Hermit)

_None._

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 2 |
| Very important | 0 |
| Important | 10 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 8 |
| Held, no other bucket | 5 |
| PRs awaiting review | 1 |
| Approved PRs awaiting merge | 2 |
| Curated | 21 |
| Architect / Hermit proposals | 0 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
