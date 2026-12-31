# Work Log Archive — 2026-10

Sections moved byte-for-byte from [WORK_LOG.md](../WORK_LOG.md) by `loom-daemon work-docs archive`.

### 2026-10-31

- **PR #686**: sim: measure intermediate acquisition-leg width spectral points (1.1x-2.068x)
- **Issue #429** (closed): Measure intermediate acquisition-leg widths before choosing an ENOB/SFDR recovery candidate
- **PR #684**: sim: re-take sar-logic-timing supply grid on corrected deck
- **Issue #460** (closed): sim(sar-logic-timing): re-take the Clock row's supply-axis grid on the #371-corrected deck
- **PR #680**: docs: index superseded evidence records outside records/
- **Issue #679** (closed): Follow-on from PR #676: list superseding records next to the record they supersede
- **PR #676**: docs: append correction for ADC_TOP 10 µm fold-point area (+5.3 %, not +7 %)
- **Issue #674** (closed): Correct '+7 %' ADC_TOP figure in decode-bank folding record 20261030-223000-be1c350

### 2026-10-30

- **PR #670**: docs(layout): area-limit analysis of adc_block per sub-block
- **Issue #644** (closed): T1 item 5 (analog, Area row): resolve adc_block 0.151827 mm^2 against the ratified < 0.1 mm^2 (DR-0024 is proposed, not ratified)
- **PR #673**: docs(layout): record decode-bank folding as a null area result
- **PR #672**: analysis(layout): CDAC array edge margin is the dummy ring; keep it
- **PR #671**: docs: SAR-reserve right-column placement analysis and DR-0042
- **Issue #669** (closed): layout: quantify the CDAC array edge-margin area against its matching role
- **Issue #668** (closed): layout: fold the decode banks to recover their non-drawn bbox area

### 2026-10-28

- **PR #663**: refactor(flow): route synth_sar_ctrl klt calls through run_klt_json
- **PR #661**: refactor(flow): route sar_ctrl klt calls through run_klt_json
- **PR #657**: sim: add post-resize klt yield evidence for INL/DNL 3σ row
- **Issue #656** (closed): INL/DNL 3σ Monte Carlo klt yield evidence for T1 item 6 (split from #654)

### 2026-10-27

- **PR #649**: refactor: share liberty_path and working_tree_dirty via flow_env
- **PR #648**: feat(signoff): cite multi-corner STA and cocotb suite as 5.digital
- **Issue #646** (closed): Consolidate duplicated liberty_path/working_tree_dirty helpers into flow_env.py
- **Issue #642** (closed): T1 item 5 (corner verification, digital): one multi-corner klt sta citation and a klt functional-verification envelope for sar_ctrl
### 2026-10-23

- **PR #637**: feat(sim): store new run evidence in the artifact store, commit manifests
- **Issue #636** (closed): Adopt the common artifact store for sim evidence (manifests in git, bytes via klt artifact)

### 2026-10-21

- **PR #630**: Bump Repo Skills 0.24.3 -> 0.24.7
- **PR #577**: ci: drop loom-ui OIDC result step from nightly-pdk
- **Issue #576** (closed): Drop the loom-ui result step from nightly-pdk (CI pushes nothing; no OIDC)
- **PR #626**: sim(dr0014-sampling): narrow the Linux-vs-macOS tp_inj offset to the host ngspice environment
- **Issue #623** (closed): Explain ~0.007 LSB tp_inj offset between extracted dr0014-sampling records 20261007-0719/0721 and 20260923-1044 (same deck bytes)
- **PR #624**: sim(dr0014-sampling): re-qualify the 7 live records under open_pdks f6eeac7 on the batch fleet
- **Issue #615** (closed): Re-qualify dr0014-sampling records under open_pdks f6eeac7 (part of #595)
- **PR #620**: docs: record #617 re-qualification refused by saturated batch fleet

### 2026-10-20

- **PR #619**: test: collect qualification-request seed-schedule test under unittest
- **Issue #613** (closed): Fix inert test: qualification-request test in test_adc_offset_mc.py is never collected
- **PR #612**: sim(harness): export klt_sim analysis steps; record blocked fleet re-run of comparator noise/offset decks
- **PR #611**: sim(comparator): re-qualify offset and regeneration under f6eeac7 on the batch fleet
- **Issue #600** (closed): Re-qualify comparator-* characterization records under open_pdks f6eeac7 (part of #593)
- **PR #604**: sim(comparator-kickback): re-qualify under open_pdks f6eeac7 via batch fleet
- **PR #603**: sim: re-qualify timing-budget-closure and acq-leg-width-sweep x1.0 under open_pdks f6eeac7 (partial)
- **PR #602**: fix(signoff): re-pin T1 evidence after #517 changed pinned files
- **Issue #598** (closed): main CI red: signoff freshness check fails with 4 stale evidence pins
- **PR #597**: ci: request standard-cell library in ciel enable and guard its SPICE file
- **PR #517**: feat(pdk): re-pin open_pdks to f6eeac7 and move PDK install/search to ciel
- **Issue #514** (closed): Re-pin open_pdks to f6eeac7 and move PDK install/search to ciel (part of #513)
- **PR #590**: refactor: consolidate evidence-record helpers into layout/klt_env
- **Issue #589** (closed): Dedupe git()/record_id()/klt_version()/sha256() between layout/klt_env.py and design/sar-logic/flow/flow_env.py
- **PR #587**: fix(sim): surface ngspice abort on error corners and retain non-ok decks
- **Issue #585** (closed): sim/harness/batch.py: abort scan is unreachable for klt error corners, and the generated corner deck is not kept as evidence
- **PR #586**: docs(sim): reconcile the bad-loop grid with its raw logs and plan a capped one-point pilot
- **Issue #584** (closed): Diagnose #303 bad-loop aborts from existing evidence and prepare a costed one-point pilot
- **PR #582**: sim(sar-logic-timing-gates-bad): batch-fleet 45-point grid ran, 0 of 45 scored
- **PR #581**: refactor(layout): retire comparator-only klt pex runner with verified recovery recipe
- **Issue #550** (closed): Remove or de-duplicate run_pex_comparator.py: superseded by run_pex_adc_block.py

### 2026-10-17

- **PR #573**: refactor: import sar_ctrl flow constants from flow_env in signoff-pinned drivers
- **Issue #572** (closed): Finish hoisting sar_ctrl constants into flow_env.py for signoff-pinned drivers
- **PR #570**: refactor: hoist shared sar_ctrl flow constants into flow_env.py
- **Issue #569** (closed): Consolidate duplicated sar_ctrl flow constants into flow_env.py
- **PR #568**: docs(signoff): drop hard-coded tampered-input count from prose
- **Issue #567** (closed): signoff: selftest control count in docs drifts from run_signoff.py --selftest
- **PR #566**: signoff: record T1 item 6 not applicable for the digital partition
- **Issue #562** (closed): signoff: record T1 item 6 as not applicable for the digital partition, with every digital row classified
- **PR #565**: feat(signoff): attest T1 items 9 and 10 with klt signoff --attest
- **Issue #561** (closed): signoff: attest T1 items 9 and 10 for both partitions with klt signoff --attest envelopes
- **PR #564**: feat(signoff): attest T1 items 1 and 2 for both partitions, bump grader pin
- **Issue #560** (closed): signoff: attest T1 items 1 and 2 for both partitions with artifact-anchored envelopes
- **PR #563**: signoff: cite sar_ctrl gate-level LVS and ERC supply run for digital items 4 and 11
- **Issue #559** (closed): signoff: cite the routed sar_ctrl gate-level LVS and add its klt erc supply run (T1 items 4 and 11, digital)
- **PR #547**: refactor(sim/tests): share one import-by-path helper across tests
- **Issue #544** (closed): Remove 17 copies of the importlib load-by-path boilerplate in sim/tests: share one helper
- **PR #553**: refactor: share one stair-PWL stimulus helper across extracted-core deck generators
- **Issue #552** (closed): Consolidate copy-pasted stair-PWL stimulus loop across five extracted-core deck generators
- **PR #546**: refactor(layout): share klt JSON+text report runner in klt_env
- **Issue #542** (closed): Dedupe run_case() klt-report runner between run_erc.py and run_power.py into klt_env.py
- **PR #551**: feat(spef-audit): record and regression-test no-net prover on committed sar_ctrl
- **PR #545**: refactor(parasitics): share one ngspice -b runner across extraction scripts
- **Issue #548** (closed): Record and regression-test the no-net prover on the committed sar_ctrl inputs
- **Issue #541** (closed): Dedupe NGSPICE constant and ngspice -b wrapper across parasitics scripts
- **PR #543**: feat(spef-audit): exempt unannotated outputs only with an independent no-net proof
- **PR #539**: refactor(signoff): import klt provenance helpers from klt_env instead of forking them
- **Issue #538** (closed): Dedupe klt_env helpers still forked in signoff/run_signoff.py
- **PR #540**: refactor(flow): share klt JSON runner and STA result classes in flow_env
- **Issue #537** (closed): Consolidate duplicated klt runner and CornerResult in sar_ctrl flow drivers

### 2026-10-16

- **PR #536**: fix(sta): condition SPEF record prose on audit data
- **Issue #533** (closed): sta_postroute_spef record template emits stale/contradictory prose when annotation is complete
- **PR #532**: docs(sta): record third gated SPEF retry, rejected only by repo floating-driver gate
- **PR #530**: docs(sta): record second gated SPEF retry, still rejected on annotation
- **PR #528**: docs: record extracted-SPEF timing retry on fixed klt, still rejected on annotation_complete
- **Issue #376** (closed): README: embed the fleet burndown chart (one line)
- **PR #523**: Bump Repo Skills 0.24.1 -> 0.24.3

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

