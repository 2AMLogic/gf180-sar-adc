# Work Log Archive — 2026-10

Sections moved byte-for-byte from [WORK_LOG.md](../WORK_LOG.md) by `loom-daemon work-docs archive`.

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

