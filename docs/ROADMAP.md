# Roadmap

A 10-bit, 1 MS/s SAR ADC on gf180mcu, designed end to end by AI agents on the
open-source flow and published so that every number can be re-run, whose second
job is to expose gaps in `klayout-tools` (`klt`). It is driving toward T1
(sim-validated) on the design-evidence ladder that `klt signoff` grades (#640),
with every ratified spec row (DR-0006) passing over PVT and no row relaxed to
get there.

Status as of 2026-12-21, `main` @ `bc8880cf`. `#N` is this repository's
tracker; `klayout-tools#N` is the tool's. This file is a map, not evidence: the
verdict of record is [`signoff/README.md`](../signoff/README.md), per-row
performance is [`sim/characterization-summary.md`](../sim/characterization-summary.md),
and the live queue is [`WORK_PLAN.md`](../WORK_PLAN.md), a generated snapshot
of the tracker rather than direction.

## Where it stands

Pre-tapeout, not a converged design, no silicon. Signoff record
`20261218-224947-47ca8944` grades `tier: none`, **20 of 22 T1 items met**, one
not applicable (6, digital).

| T1 item | analog (`ADC_BLOCK`) | digital (`sar_ctrl`) |
|---|---|---|
| 1 sources, 2 layout, 3 DRC, 4 LVS, 7 post-layout, 8 report, 9 testbenches, 10 hygiene, 11 power | met | met |
| 5 corner verification | **`no_evidence`**: no `klt sim` envelope cited (#643) | met (ideal clock, no SPEF) |
| 6 Monte Carlo | met on one cited row only (#654) | not applicable |

Since the previous snapshot (2026-11-16, 18 of 22) the digital partition
closed: `sar_ctrl` was re-qualified under the pinned PDK and re-routed at the
15 µm tap pitch, taking 3.digital to met (#754, #1305), and the SDF-annotated
gate-level replay passed at all five corners, taking 7.digital to met. The
four layout fixes the DRC adjudication filed are landed except SB.10 (#838).
The live `klt synthesize` + `klt equiv` run (#659) has its evidence on `main`.

Ratified spec rows (DR-0006) that do not pass, from the README status table:

- **ENOB** 8.734 bits against `> 9.0` and **SFDR** 57.96 dB against `>= 62 dB`,
  both extracted, both governed by `ss_-40c_2.97v` on the 27-point grid
  ([record](../sim/adc-enob-fft/records/20261105-125230-b281aa8.md)). The one
  evaluated fix was not adopted
  ([DR-0025](../spec/decision-records/DR-0025-acquisition-leg-widening-not-adopted.md)).
- **Area** 0.117414 mm² against `< 0.1 mm²` (`layout/adc-top/area.json`,
  `block_total`), after the decode-bank fold
  ([DR-0050](../spec/decision-records/DR-0050-decode-bank-tgate-pmos-shared-sd-fold.md)).
  The row stands by
  [operator ruling](https://github.com/2AMLogic/gf180-sar-adc/issues/644#issuecomment-6533121272)
  on #644: DR-0024's `< 0.16 mm²` revision stays `proposed` and is not taken
  to review.
- **Offset error** has no comparator-inclusive 3σ population (#655); INL/DNL
  pass `< 1 LSB` and miss the `< 0.5 LSB` stretch.

Re-qualification under the re-pinned PDK (open_pdks `f6eeac7`, #513/#515) is
partly done; the per-family accounts are the `sim/requalification-*.md` files.
The T1 tracker #640 still describes record `20261119-101257-e6bd3485` (18 of
22, with 3.digital and 7.digital open), behind the table above.

## Now

1. **Finish adopting `klayout-tools` 0.10.0** (#652). ERC is on 0.10.0; the
   shared layout toolchain and power are still on 0.6.0 and the signoff grader
   on a commit pin (`layout/toolchain.json`, `layout/power/toolchain.json`,
   `signoff/toolchain.json`). PR #1334 carries DRC, LVS and parasitic
   extraction. Done when all three increments land with regenerated evidence.
   This is the gate for most of Next.
2. **Settle the gate-level functional deck.** Four corners overshoot the raw
   `nside_cells_df` bound (#1319, PR #1337: load the CDAC legs with the
   extracted T-gate, per the operator ruling on that issue) and one corner
   reads `err_* = -1` from a biased expected-code reference (#1320, PR #1322).
3. **Pin the shipped `sar_ctrl` macro** (#1304, PR #1336): the PR proposes
   DR-0055, which pins the committed 15 µm tap-pitch re-route (#1305, GDS
   `6463fa6b…`) by hash. The byte-reproducible `f6eeac7` re-route from #754
   that opened the issue is an earlier layout and is not the one pinned.
4. **Send the pinned PDK to the `klt` client** so batch stamp comparison is
   observable (#1343, PR #1345). #303's Stage D launch is parked on it.
5. **Solver comparison on the exact-tie deck** (#1270): one bounded retry of
   the default and tighter-tolerance profiles is authorized; Gear is not.

PRs #1322, #1336 and #1337 are approved and held as ratification-by-merge
(#269); see Blocked and waiting.

## Next

Each of these waits on the item named. None is dispatchable as a whole today;
the one part that can start early is #937's row mapping.

- **Clear SB.10 on the comparator load resistors** (#838): the operator
  selected a 220 nm Poly2 halo; 28 markers stay a named open finding until the
  layout pin carries the fixed deck (#652).
- **Re-take the block PEX and the five extracted campaigns** on the current
  layout (#867, #886), after #838. #617's four supply and V_cm re-runs wait on
  #867.
- **Cite `klt sim` envelopes as 5.analog** (#937 first, then #643). #937's
  row-to-testbench mapping can start now; publishing the manifest and minting
  the record wait on #652's signoff-pin increment. That increment's honest
  result is unmet, either `check_failed` on a cited envelope or a declared
  coverage gap, and not `met` while ENOB, SFDR and Area fail.
- **Declare the statistical row set for item 6** (#654), after #652. Expected
  honest outcome: 6.analog `unmet` with the gaps named.
- **Offset-error 3σ population** (#655): needs all 45 corners complete from a
  launcher with artifact-store access, and a ruling on DR-0051.
- **Remaining gate-level grids** under the pinned PDK (#753, then #596): the
  `-bad` grid and the five-loop grid stay behind #303.
- **Last two comparator offset re-qualifications** (#593), then close the
  #515/#513 tree.

## Later

- **Close ENOB and SFDR.** Which admissible change removes the cold
  acquisition-lag distortion without a spec change? The next experiment is
  chosen and has no owner. The
  [candidate ranking](../sim/adc-enob-fft/investigations/20261114-issue-800-cold-distortion-candidate-ranking.md)
  (#800) put a capture check first; it ran (#935) and failed two of three
  pass conditions. The
  [#943 record](../sim/adc-enob-fft/investigations/20261123-issue-943-resized-deciding-measurements.md)
  (one verdict cell corrected by an
  [erratum](../sim/adc-enob-fft/investigations/20261123-issue-976-erratum-resized-deciding-measurements.md))
  retires that step and selects the extracted comparison at 1.5× and 1.75×
  acquisition-leg width, 256 samples at each of two tones. It rules out a
  single-tone capture because at `ss_125c_2.97v` the 62 dB row flips
  pass/fail on tone choice alone, and it decides that the 27-point baseline
  grid is re-taken at the two-tone capture before #867 and #886 rely on it.
  #643's increment map treats this measurement and design work as
  independent of the #937 export, so it does not wait for 5.analog to be
  cited. No open issue carries it (#640 names design recovery a facet with
  no owner). The 1.75× leg carries an inferred area cost
  ([lever ranking](../layout/adc-top/economy/records/20261120-191014-2dd7403e.md),
  Part 3).
- **Area.** The `< 0.1 mm²` row stands (#644), so what is open is the next
  layout iteration, not ratification. The
  [post-fold accounting](../layout/adc-top/economy/records/20261123-072010-3703e3a.md)
  puts forced content at ≥ 94,170 µm², under the row, against 117,414 µm²
  assembled, and named the `sar_ctrl` reserve as the next width constraint.
  The [reserve fit calculation](../layout/adc-top/economy/records/20261221-190248-648b215f.md)
  (#1349) rules that lever out on their own: the block's width tracks the
  reserve only down to a 128.56 µm reserve, below which its right edge is
  the analog guard ring's own (the comparator's right edge) and the block is
  600.28 × 174.8 µm = 104,928.944 µm² with no SAR logic at all, and the best
  geometrically feasible reserve holds the cells only at 87 % utilization with
  no flip-flop slack, against the 71 % the shipped outline reached (the only
  outline routed; routability of any other is unverified). The next iteration is therefore a comparator/floorplan
  change worth ≥ 28.2 µm of analog width or ≥ 8.2 µm of height, plus a
  denser `sar_ctrl` — not a `sar_ctrl` re-P&R. No open issue owns it.
- **Top-level integration** of routed `sar_ctrl` with `ADC_BLOCK`: pending per
  the README; reserve placement is DR-0042/DR-0043, both proposed. The
  standard-cell device stays `mcu7t5v0` under DR-0052, also proposed.
- **Clear `sar_ctrl` state on start** (#328): operator ruling is "later", at
  the next netlist rerun or before tapeout freeze, whichever comes first.
- **Silicon.** `measurements/` stays empty until there is a die to measure.

## Blocked and waiting

- **Operator decisions:** the ratification-by-merge holds on PRs #1322, #1336
  and #1337 (#269); DR-0051 (gates #655). DR-0024 is not among them: the
  Area row was kept (#644). In all, 26 of 53 decision records read
  `proposed`, per the generated tally in
  [`spec/decision-records/STATUS.md`](../spec/decision-records/STATUS.md)
  (as of 2026-12-10), cited rather than counted here so it cannot drift.
- **A launcher with batch-submit and artifact-store access:** #593, #655.
  Grids are never run locally. #974 (four raw logs to store) and #1067
  (manifest verify stops at the store's rate limit) are operator-held too.
- **`klayout-tools` release adoption** (#652): #838, #937 (its publishing
  step; the row mapping can start now), #654, and through them #867, #886,
  #617 and #643.
- **Stage D diagnostic** (#303): approved with a dollar cap, not launched;
  parked on #1343 by operator ruling rather than waiving the receipt.
- **Housekeeping:** #464 is a host request, not repo work; #863 folds into the
  next re-mint of the kickback deck record.

The citation that takes the last T1 row off `no_evidence` is behind the waits
above. #643 treats the ENOB/SFDR measurement and the area iteration as
independent of that citation, and neither has an open owner (Open direction
questions 2 and 3). Which work is dispatchable at any given moment is
[`WORK_PLAN.md`](../WORK_PLAN.md), cited rather than enumerated here so it
cannot drift.

## Not planned

- A mux variant or comparator-only fast path (DR-0020); an internal reference
  or clock (DR-0002, DR-0003); an SPI interface (deferred by DR-0005).
- Relaxing a ratified spec row so a result passes.

## Open direction questions

1. The README names this block the Phase-1 entry for Chipalooza Challenge #3,
   and [`docs/chipalooza/challenge-3-proposal.md`](chipalooza/challenge-3-proposal.md)
   gives a tape-out date of 2026-12-14, now past, with the block still at
   `tier: none`. Is there a tape-out target this roadmap should order work
   toward, or is T1 the only goal for now?
2. Who owns ENOB and SFDR recovery? The next experiment is already chosen by
   the
   [#943 record](../sim/adc-enob-fft/investigations/20261123-issue-943-resized-deciding-measurements.md):
   the extracted comparison at 1.5× and 1.75× acquisition-leg width, 256
   samples at each of two tones, sized there at 36 corner-jobs (about 12.6
   fleet-hours) at 2.97 V or 108 on the full grid. No open issue carries it,
   and #643 runs it independently of the #937 export, so it does not wait for
   5.analog to be cited. Who is assigned it, and at which size?
3. Area: `< 0.1 mm²` stands and DR-0024 is not being ratified (#644). The
   [post-fold accounting](../layout/adc-top/economy/records/20261123-072010-3703e3a.md)
   names the `sar_ctrl` reserve as the next width constraint: no wider than
   about 110 µm against the 199.21 µm macro, a `sar_ctrl` re-P&R. Is that the
   next layout iteration, and is it opened now or after the shipped macro is
   pinned (#1304, PR #1336), which a re-P&R would replace?
4. After T1, is T2 on the same evidence ladder the next goal for this block?
   The repository does not say.
