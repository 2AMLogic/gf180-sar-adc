# Work Log Archive — 2026-10

Sections moved byte-for-byte from [WORK_LOG.md](../WORK_LOG.md) by `loom-daemon work-docs archive`.

### 2026-10-15

- **PR #521**: docs: classify sar_ctrl macro DRC markers via isolated PDK-cell runs
- **PR #519**: fix: add Metal4 VDD/VSS straps to SAR macro PDN and verify with LVS supply control
- **Issue #520** (closed): sar_ctrl macro: 208 klt drc violations (nplus.space.pcomp.1 / pplus.enclosing.comp.1) from PDK endcap/filltie/fill cells
- **Issue #485** (closed): Repair disconnected SAR macro supply rails with a macro-sized PDN
- **PR #510**: signoff: re-take T1 item 7 (block-scoped klt pex) across the committed 117-point grid on the batch fleet
- **PR #508**: Bump Repo Skills 0.19.5 -> 0.24.1
- **Issue #439** (closed): signoff: re-take T1 item 7 (block-scoped klt pex) across the committed 117-point grid once the batch fleet accepts the pinned klt
- **PR #507**: sim(vcm): extracted V_cm pair re-taken on the post-#381 netlist (#392)
- **Issue #392** (closed): sim(vcm): re-take the extracted V_cm pair against the post-#381 re-extraction

### 2026-10-14

- **PR #506**: sim/harness: export the supply axis as one klt request per vdd_val (#505)
- **Issue #505** (closed): sim/harness: batch export keys corners.supply_v by .param, rejected by current klt

### 2026-10-13

- **PR #501**: ci(nightly-pdk): record selftest failures on loom-ui

### 2026-10-10

- **Issue #499** (closed): Check: extracted comparator netlists with bare M model cards bypass the PDK mismatch subckt (zero Monte-Carlo spread)

### 2026-10-09

- **Issue #494** (closed): Guard decision review: keep git clean -fd protected
- **PR #493**: signoff: correct sar_ctrl baseline STA parasitics wording (#484)
- **PR #492**: docs(readme): cap line length at 600 and relocate spec-table narrative
- **Issue #484** (closed): signoff: correct sar_ctrl STA parasitics wording in characterization-summary.digital.json (no RC estimate was applied)
- **Issue #475** (closed): docs: cap README spec-table cell length and machine-check it (longest line is 5,238 chars)
- **PR #490**: docs(sim): #430 batch preflight still blocked by runner version mismatch
- **Issue #480** (closed): Qualify standalone routed SAR macro LVS against its golden circuit
- **PR #488**: sim: fail characterization on incomplete or aborted V_CM sweeps
- **PR #487**: sim(adc-enob-fft): #430 preflight re-check 2 -- batch runner mismatch persists (0/27)
- **PR #483**: feat(sta): extracted-SPEF mode for routed sar_ctrl STA with annotation gate; SPEF rejected, limits retained
- **PR #482**: LVS qualification for standalone sar_ctrl macro: path works, committed GDS is mismatch (VDD split) (#480)
- **PR #479**: sim(adc-offset-mc): #478 screening qualification attempt (refused by fleet runner skew)
- **PR #477**: sim: evidence footprint report + DR-0039 retention proposal (#476)
- **PR #474**: ci: machine-check relative markdown links (#472)
- **Issue #481** (closed): Close routed SAR timing evidence gaps with extracted SPEF and propagated clock
- **Issue #478** (closed): sim(adc-offset-mc): qualify the bidirectional screening null and measured runtime before the population
- **Issue #476** (closed): sim: measure evidence footprint (~440 MB of tracked logs) and draft a retention decision record
- **Issue #472** (closed): ci: machine-check relative markdown links (18 currently broken)
- **Issue #456** (closed): sim: fail characterization on incomplete or aborted V_CM sweeps
- **PR #470**: Issue #429: second fleet probe of acq-leg width sweep (still blocked on PDK include)
- **PR #469**: sim(dr0014-sampling): isolate the #393 gain-error control-arm delta (#459)
- **PR #467**: docs: reconcile SAR routing/STA status and the fixed #266 power-corner warning
- **PR #466**: Issue #430: preflight re-check, both 0.7.0 and 0.6.0 clients blocked (no points run)
- **PR #465**: spec: assess input-pair cascode applicability vs ADC kickback evidence (#443)
- **PR #462**: sim: machine-check characterization-summary evidence citations (#437)
- **PR #463**: Issue #430: preflight re-check, runner version mismatch persists (partial)
- **PR #461**: Issue #430: batch preflight refused by fleet concurrency cap (no points run)
- **PR #458**: Issue #454: campaign-ready offset-MC estimator, per-corner requests, record writer
- **PR #455**: Issue #453: DR-0038 (proposed) offset-error definition
- **PR #452**: Issue #427: qualify batch path for ADC_BLOCK offset Monte Carlo (pilot + campaign protocol)
- **Issue #459** (closed): sim(dr0014-sampling): isolate why the #393 ideal-supply control arm reads 0.001006 LSB vs the governing 0.000981 LSB
- **Issue #457** (closed): docs: reconcile live SAR routing and STA status and the fixed power-corner reproduction warning
- **Issue #443** (closed): Assess input-pair cascode applicability against ADC kickback evidence and budget
- **Issue #437** (closed): sim: machine-check characterization-summary evidence citations against the newest campaign records
- **Issue #454** (closed): sim(adc-offset-mc): build the campaign-ready estimator, per-corner request split and record writer ahead of the screening population
- **Issue #453** (closed): Decide the ADC offset-error definition (spread vs. mean-plus-spread) before the comparator-inclusive population runs
- **Issue #427** (closed): Qualify a faithful batch path for ADC_BLOCK offset Monte Carlo before the full population

- **PR #450**: Issue #438: deterministic decision-record status index
- **PR #448**: Issue #430: record 0.7.0-client batch preflight version mismatch (no points run)
- **Issue #438** (closed): spec: generate and CI-check a deterministic decision-record status index
- **Issue #441** (closed): Auditor guard review: retain git clean -fd protection
- **PR #447**: Issue #429: fleet re-check of x1.0 control still fails on PDK include (blocker evidence)
- **PR #446**: Issue #430: fleet re-opened (preflight passes), cold leg refused for capacity
- **PR #444**: adc-enob-fft: #430 preflight re-check, fleet still blocked (partial increment)

### 2026-10-08

- **PR #440**: Intermediate acquisition-leg widths: layout screened, spectral blocked (#429)
- **PR #436**: adc-enob-fft: #430 temperature-coverage campaign attempt (blocked; partial, 0/27 new points)
- **PR #435**: docs: bring klt pex statements current in the two summaries after #428; re-anchor signoff item 8
- **Issue #432** (closed): docs: characterization-summary and extracted-delta-summary section 9 still describe klt pex as blocked after #428
- **PR #433**: Reconcile klt pins (PyPI 0.6.0 where tested) and run layout runners nightly (#426)
- **PR #431**: signoff: block-scoped klt pex retry for T1 item 7, met on one PVT point (#428)
- **PR #425**: README: relocate over-long State-table cells to docs/, check Layout area (#421)
- **PR #424**: Dedupe resolve_klt()/latest_record() into klt_env.py
- **PR #423**: sim(vcm): extracted V_cm pair re-take blocked on fleet runner klt skew (Part of #392)
- **PR #419**: sim/harness: export run_corners.py grids as klt sim requests for the batch fleet
- **PR #418**: README: signoff-checked Status summary; archive DR-0019-era narrative (#415)
- **PR #417**: CI: enforce the 'sim/ results are append-only' rule mechanically
- **Issue #428** (closed): signoff: retry block-scoped klt pex for T1 item 7 now that klayout-tools#1030 is closed
- **Issue #426** (closed): Reconcile klt pins (docs say 0.4.0/no PyPI; layout and signoff pin different commits) and run the klt layout checks in nightly CI
- **Issue #421** (closed): README: relocate the over-long State-table cells (Schematics/Layout/Verification suite) to docs/ and check the Layout area figure
- **Issue #420** (closed): Dedupe resolve_klt()/latest_record() from run_erc.py and run_power.py into klt_env.py
- **Issue #412** (closed): sim/harness: export run_corners.py grids as klt sim requests so they run on the batch fleet
- **Issue #415** (closed): README: lead Status with a signoff-derived current summary; move the DR-0019-era narrative to docs/
- **Issue #414** (closed): CI: enforce the 'sim/ results are append-only' rule mechanically

### 2026-10-07

- **Issue #409** (closed): Auditor guard review: keep git clean -fd confirmation
- **PR #407**: sim(supply): measure the converter behind a real V_DD drive network at DR-0036's budget
- **Issue #393** (closed): sim(supply): measure the converter behind a real V_DD drive network at DR-0036's budget
- **PR #405**: sim: measure the V_DD switching-event charge and width (#386)
- **Issue #386** (closed): sim/adc-rail-current/ never integrates the CDAC switching event, so DR-0036's charge budget is bounded 4.3x loose

