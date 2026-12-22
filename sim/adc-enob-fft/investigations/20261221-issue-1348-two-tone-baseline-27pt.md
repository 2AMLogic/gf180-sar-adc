# Issue #1348 -- 1x extracted two-tone 256-sample baseline at the 27 #430 corners (2026-12-21/22)

- **Date**: 2026-12-21/22 (UTC). Step 1 (2026-12-21, 18:46-21:11 UTC): decks, requests, identity checks, 27 of the 46 new jobs submitted and 22 collected, parked on fleet capacity. Step 2 (2026-12-22, 12:40-14:13 UTC, another host): the 27 re-attached, the other 19 submitted as the shared fleet admitted them, all 46 collected, collated and stored.
- **Base commit**: `648b215f` (main) for the decks and requests; step 2 ran on that branch with `origin/main` at `419f02f0` merged in (no change to `sim/harness`, `analyze_fft.py`, `compose_enob_by_corner.py` or the #943/#430/#935 records this builds on). Decks rebuilt from git `b281aa873d4b580ad426d10bc584a2c7621e21c6` exactly as #943 did.
- **Scope**: the reference side of the #867/#886 comparison -- the original 1x extracted input, model and stimulus of #943, captured at N = 256 on both tones (bin 125 and bin 115) at every one of the 27 process x temperature x supply points of the #430 baseline (`20261105-125230-b281aa8`). **Evidence only**: no `spec/`, README row, ratified bound or existing `sim/` record is edited.
- **Status: COMPLETE -- 54 of 54 captures (46 new + 8 reused); 27 of 27 corners have both tones.** No cell is filled from another corner, another tone or an earlier capture.

## 1. What ran

| Item | Value |
|---|---|
| Grid | tt/ss/ff x -40/27/125 C x 2.97/3.30/3.63 V = 27 corners, each at N = 256 on **bin 125** (488281.25 Hz) and **bin 115** (449218.75 Hz), `window = none`, 1 MS/s |
| Reused (8) | the four 2.97 V governing corners `ss_-40c`, `ss_27c`, `ss_125c`, `ff_125c` at both tones: #943's `c1` (bin 125) and `t115` (bin 115) legs, re-used after the identity checks in Sec 2, **not re-run** |
| New (46) | the other 23 corners x 2 tones, one corner per `klt sim` request, `timeout_s` 3300, `--backend batch --submit-only --wait-for-capacity 600` then `--attach`; launched 2026-12-21T18:46:44Z .. 2026-12-22T13:50:54Z as the fleet admitted them (every refusal was `batch_no_capacity`) |
| Stimulus | amplitude `vref/2 * 0.94`, initial phase 0, 2 us stimulus delay, 1 us sample pitch, `tran 1n 258.000u 0 2n` -- unchanged from #943 and the #430 baseline; the harness's stop-time probe (`h_end_1`, issue #1291) is the only addition to the request and reads 258.0 us on all 46 new captures |
| Backend | Spot batch fleet: runner klt 0.10.0 (`runner_compatibility: match`) and **ngspice 47** on all 46 (= #943; the #430 baseline ran 46); c7i/m6i/m7i 4xlarge (45) and one c6i.8xlarge (the timing probe); 1104-2150 s and 16.5-18.3 GiB RSS per corner; about 16.3 fleet-hours in total. One Spot interruption in step 1 (`klt-sim-5613c652efe7`, archived as `*.submit.interrupted-<job>.json` and re-submitted), none in step 2 |

## 2. Provenance

| Item | Value |
|---|---|
| **Baseline deck / manifest** | `sim/adc-enob-fft/testbench/tb_adc_enob_fft_extracted.spice` and `tb.json` at git `b281aa873d4b580ad426d10bc584a2c7621e21c6` (the #430 27-point record's extraction), SHA-256 `b0baf1325167d110677bf5f5d8ce4156c8b138ba9d6c9f64fe1846ef5c04ef75` / `4be757c33797e8bc5d6553c2e5a8239d806382e5d2ca2729af34bc3042677961`, recovered by #943's `setup_variants.py` (loaded, not copied) and asserted |
| t125 netlist | `541582aca616e78eed76cc20ae65bbf2ba9168c2ba97d7451c7f652c02ceda97` -- **equal to #943's c1 netlist** (asserted by `build_requests.py`) |
| t115 netlist | `7e209f47060d3893af748cf0f8c9e06f94c3af5909e0a2bdc708d901263fb646` -- **equal to #943's t115 netlist** (asserted) |
| Request identity | all eight governing requests rebuilt here equal #943's committed `requests/*.json` measurement for measurement, analysis, corners, options and models, after removing `h_end_1` and canonicalising the measurement order (`build_requests.py` refuses otherwise). The 46 new request JSONs are committed under `20261221-issue-1348-data/requests/` and are host-independent; `captures.json` carries each one's SHA-256 |
| Body identity | the harness-composed body embeds the client's PDK include path (as #943 said of its own bodies vs #935's), so its raw SHA-256 is not comparable across hosts. Everything else in it derives from hash-asserted inputs: the deck fragment above, the `b281aa8` manifest for params/options, and the PDK model library below for the MIM wrapper subckts. Per capture, `captures.json` (the submitted-body ledger, written once) carries the raw hash and the hash with the include line replaced by the literal `$PDK_ROOT` (`body_sha256_nopdk`), which is constant per (tone, supply) |
| Staging form | every job of this grid was submitted with `PDK_ROOT` unset: klt captured the body's design-kit include into the job as `.include "design.ngspice"` instead of leaving it to the runner's `$PDK_ROOT`. The runner's netlist closure on all 46 reports lists that captured file second with one digest, `7e222f050318388f37543a64fbd0be55cc15e4b93f57501a09f7c159c4c9e561` = the pinned install's `libs.tech/ngspice/design.ngspice`; the staged deck's digest (first in the closure) is one of six values, one per (tone, supply), and equals the receipt's `staged_netlist_sha256` wherever the receipt carries one (the 19 step-2 receipts) and the pure-Python form of the committed body elsewhere. `submit_collect.py` runs klt with `PDK_ROOT` removed so a collection on a host that exports it stages the same bytes (`--attach` otherwise refuses with `batch_netlist_digest_mismatch`, as the first collection here did) |
| Cross-host collection | the 27 step-1 jobs were re-attached on the step-2 host; klt bound the staged inputs to the runner's own report on every collection (`netlist_closure_verified_by: worker`, 46 of 46), and `collate.py` accepts a report only as the receipt's job, with the worker's executed PDK stamp equal to the `sim/toolchain.json` pin (`stamp_scope: executed`, comparison `match`), the model library hash equal on client and runner, and the captured design kit equal to the pinned file |
| Model library | `libs.tech/ngspice/sm141064.ngspice`, SHA-256 `f6f4a96e18fc5ad11270ad3451aaecc7ac37fc81eb61e15b0d7d94c7bc594a24` -- local install, runner stamp on all 46 new jobs, and #943's runner stamp: all equal |
| PDK | gf180mcuD, open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (= the `sim/toolchain.json` pin, `pin_status: match` on both hosts; = #943 and #430) |
| Receipts | `20261221-issue-1348-data/jobs/<name>.submit.json`: job id, `request_sha256` (klt's normalised request hash), launch time; the 19 step-2 receipts also carry `body_sha256` and `staged_netlist_sha256`, written in one rename with the job id. The timing probe's envelope (the first job) was reconstructed from klt's stdout and has a null `request_sha256`; that request's file hash is in `captures.json` |
| Job ids, log SHA-256, tool versions | per capture in `points.json` (`job_id`, `request_sha256`, `request_sha256_file`, `body_sha256`, `body_sha256_nopdk`, `staged_netlist_sha256`, `design_include_sha256_runner`, `log_sha256`, `netlist_identity`, `netlist_closure_verified_by`, `pdk_stamp`, `pdk_stamp_comparison`, `runner_klt`, `client_klt`, `first_collected_by_klt`, `ngspice`, `instance_type`, `runtime_s`, `peak_rss_bytes`) |
| Client versions | the runner (which ran the solver) is klt 0.10.0 on all 46. The clients only submitted and collected: step 1 `0.10.10.dev246+gee6e74a21e78` (21 points) and `0.10.11.dev33+gcaa7195755de` (1 point, and the stored logs); step 2 `0.10.11.dev254+gbac42b3ebdb9` (27 collections), `0.10.11.dev316+g8daa2870cf2d` (18) and `0.10.11.dev333+g53b824ab1c71` (1): the second host's pinned client was re-pointed twice during the step. `points.json` records the collecting client per row and, where a point was collected before, the client that collected it first |
| Raw evidence, new | `20261221-issue-1348-data/logs/<tone>/<corner-id>.log` (git-ignored per #636), stored with `klt artifact put` under `manifests/artifacts/adc-enob-fft-20261221-issue-1348.manifest.json`: 46 entries, each `sha256` equal to the `log_sha256` in `points.json`. The 22 step-1 entries are byte-identical to the step-1 manifest; the 24 step-2 entries are appended. (`klt artifact put` re-stamps `producer` on an entry it finds already stored; those 22 objects were kept as committed -- 2AMLogic/klayout-tools#10416) |
| Raw evidence, reused | the four **bin-125** governing logs are the objects already in the store under #935's manifest (`adc-enob-fft-20261121-issue-935.manifest.json`); fetched hash-verified on both hosts and **re-analysed**, reproducing #943's SFDR (delta 0.00 dB) and composed ENOB to the bit (`reanalysis_*` in `points.json`). The four **bin-115** governing logs were never stored (#943's host was refused by the broker); their figures are #943's recorded ones and their full log SHA-256s in `points.json` pin the bytes. Storing them is #974's |
| Analysis | `analyze_fft.analyze()` at `--n 256`, bin per leg; composed ENOB with the same-corner comparator noise record and same-temperature kT/C (C_side 8.827 pF) that `compose_enob_by_corner.py` uses -- the composition of #430 and #943, so the tables read alike |

klt status is `error` (exit 4) on all 46 new captures, **solely** the known runner gap #935/#943 documented: the manifest's eight `decerr_c*_lsb` `expr` measurements produce no value (the runner reports the `expr` feature as supported, but `d000`..`d056` are vectors, not scalars). Every `sNNN` sample printed, every transient reached 258 us, and the FFT reads only the `sNNN` lines. `gmin_stepping_failed` is recorded per capture; the flagged points are all at -40 C or 27 C, none at 125 C, the same character as #430's set.

## 3. The baseline table (`baseline.md` and `summary.txt` verbatim)

Per corner: SFDR and composed ENOB at each tone, the **spread** (bin 115 minus bin 125), the **min over the tone set** (the baseline figure) and its **margin** to the ratified row (min minus 62 dB, min minus 9.0 bits), each row's verdict per tone and **resolved** under the #943 resolution rule (Sec 4), the #430 N = 64 figures for context, and whether each capture is new or reused. SFDR columns are dB, ENOB columns bits.

| corner-id | SFDR bin 125 | SFDR bin 115 | SFDR spread | **SFDR min** | SFDR margin | ENOB bin 125 | ENOB bin 115 | ENOB spread | **ENOB min** | ENOB margin | 62 dB @125 | 62 dB @115 | **62 dB resolved** | 9.0 @125 | 9.0 @115 | **9.0 resolved** | #430 N=64 SFDR / ENOB | captures (125 / 115) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---|---|---|---|---:|---|
| `tt_-40c_2.97v` | 62.07 | 64.99 | +2.92 | **62.07** | +0.07 | 9.045 | 9.269 | +0.224 | **9.045** | +0.045 | pass | pass | **unresolved by capture** | pass | pass | **unresolved by capture** | 64.37 / 9.173 | new / new |
| `tt_-40c_3.30v` | 62.93 | 64.35 | +1.42 | **62.93** | +0.93 | 9.127 | 9.241 | +0.114 | **9.127** | +0.127 | pass | pass | **unresolved by capture** | pass | pass | **pass** | 63.27 / 9.023 | new / new |
| `tt_-40c_3.63v` | 62.21 | 62.15 | -0.06 | **62.15** | +0.15 | 9.000 | 9.048 | +0.048 | **9.000** | +0.000 | pass | pass | **pass** | pass | pass | **unresolved by capture** | 63.08 / 9.166 | new / new |
| `tt_27c_2.97v` | 62.90 | 64.34 | +1.45 | **62.90** | +0.90 | 9.127 | 9.268 | +0.141 | **9.127** | +0.127 | pass | pass | **unresolved by capture** | pass | pass | **unresolved by capture** | 65.45 / 9.433 | new / new |
| `tt_27c_3.30v` | 63.08 | 63.72 | +0.64 | **63.08** | +1.08 | 9.104 | 9.251 | +0.147 | **9.104** | +0.104 | pass | pass | **pass** | pass | pass | **unresolved by capture** | 64.03 / 9.151 | new / new |
| `tt_27c_3.63v` | 61.33 | 62.90 | +1.58 | **61.33** | -0.67 | 9.032 | 9.175 | +0.144 | **9.032** | +0.032 | fail | pass | **unresolved by capture** | pass | pass | **unresolved by capture** | 58.75 / 8.949 | new / new |
| `tt_125c_2.97v` | 63.66 | 63.77 | +0.10 | **63.66** | +1.66 | 9.215 | 9.305 | +0.090 | **9.215** | +0.215 | pass | pass | **pass** | pass | pass | **pass** | 62.58 / 9.120 | new / new |
| `tt_125c_3.30v` | 63.62 | 63.52 | -0.10 | **63.52** | +1.52 | 9.122 | 9.215 | +0.093 | **9.122** | +0.122 | pass | pass | **pass** | pass | pass | **pass** | 62.82 / 9.229 | new / new |
| `tt_125c_3.63v` | 61.93 | 62.68 | +0.75 | **61.93** | -0.07 | 9.072 | 9.165 | +0.094 | **9.072** | +0.072 | fail | pass | **unresolved by capture** | pass | pass | **unresolved by capture** | 61.47 / 8.856 | new / new |
| `ss_-40c_2.97v` | 58.62 | 60.46 | +1.85 | **58.62** | -3.38 | 8.781 | 8.905 | +0.124 | **8.781** | -0.219 | fail | fail | **fail** | fail | fail | **fail** | 57.96 / 8.734 | reused / reused |
| `ss_-40c_3.30v` | 60.72 | 64.95 | +4.24 | **60.72** | -1.28 | 8.894 | 9.164 | +0.270 | **8.894** | -0.106 | fail | pass | **unresolved by capture** | fail | pass | **unresolved by capture** | 64.71 / 9.198 | new / new |
| `ss_-40c_3.63v` | 63.53 | 63.70 | +0.17 | **63.53** | +1.53 | 9.016 | 9.142 | +0.126 | **9.016** | +0.016 | pass | pass | **pass** | pass | pass | **unresolved by capture** | 63.48 / 8.938 | new / new |
| `ss_27c_2.97v` | 57.13 | 60.55 | +3.42 | **57.13** | -4.87 | 8.560 | 8.936 | +0.376 | **8.560** | -0.440 | fail | fail | **fail** | fail | fail | **fail** | 59.53 / 8.873 | reused / reused |
| `ss_27c_3.30v` | 61.65 | 64.45 | +2.80 | **61.65** | -0.35 | 9.016 | 9.172 | +0.155 | **9.016** | +0.016 | fail | pass | **unresolved by capture** | pass | pass | **unresolved by capture** | 61.28 / 9.041 | new / new |
| `ss_27c_3.63v` | 63.01 | 63.50 | +0.49 | **63.01** | +1.01 | 8.966 | 9.205 | +0.239 | **8.966** | -0.034 | pass | pass | **pass** | fail | pass | **unresolved by capture** | 61.63 / 9.149 | new / new |
| `ss_125c_2.97v` | 58.59 | 63.24 | +4.64 | **58.59** | -3.41 | 8.844 | 9.070 | +0.227 | **8.844** | -0.156 | fail | pass | **unresolved by capture** | fail | pass | **unresolved by capture** | 61.09 / 8.970 | reused / reused |
| `ss_125c_3.30v` | 62.11 | 64.49 | +2.38 | **62.11** | +0.11 | 9.059 | 9.251 | +0.193 | **9.059** | +0.059 | pass | pass | **unresolved by capture** | pass | pass | **unresolved by capture** | 62.96 / 9.175 | new / new |
| `ss_125c_3.63v` | 62.06 | 63.24 | +1.18 | **62.06** | +0.06 | 9.037 | 9.114 | +0.077 | **9.037** | +0.037 | pass | pass | **unresolved by capture** | pass | pass | **unresolved by capture** | 64.08 / 9.127 | new / new |
| `ff_-40c_2.97v` | 62.76 | 64.57 | +1.80 | **62.76** | +0.76 | 9.163 | 9.316 | +0.153 | **9.163** | +0.163 | pass | pass | **unresolved by capture** | pass | pass | **pass** | 62.06 / 9.184 | new / new |
| `ff_-40c_3.30v` | 61.68 | 62.17 | +0.49 | **61.68** | -0.32 | 9.152 | 9.240 | +0.088 | **9.152** | +0.152 | fail | pass | **unresolved by capture** | pass | pass | **pass** | 60.75 / 9.066 | new / new |
| `ff_-40c_3.63v` | 60.33 | 60.11 | -0.22 | **60.11** | -1.89 | 9.097 | 9.066 | -0.031 | **9.066** | +0.066 | fail | fail | **fail** | pass | pass | **pass** | 61.38 / 8.980 | new / new |
| `ff_27c_2.97v` | 63.07 | 63.77 | +0.69 | **63.07** | +1.07 | 9.085 | 9.225 | +0.140 | **9.085** | +0.085 | pass | pass | **pass** | pass | pass | **unresolved by capture** | 62.65 / 9.241 | new / new |
| `ff_27c_3.30v` | 61.99 | 62.33 | +0.33 | **61.99** | -0.01 | 9.096 | 9.284 | +0.188 | **9.096** | +0.096 | fail | pass | **unresolved by capture** | pass | pass | **unresolved by capture** | 60.81 / 9.147 | new / new |
| `ff_27c_3.63v` | 60.63 | 60.44 | -0.19 | **60.44** | -1.56 | 9.105 | 9.077 | -0.027 | **9.077** | +0.077 | fail | fail | **fail** | pass | pass | **pass** | 58.96 / 8.997 | new / new |
| `ff_125c_2.97v` | 61.81 | 63.74 | +1.93 | **61.81** | -0.19 | 9.114 | 9.353 | +0.239 | **9.114** | +0.114 | fail | pass | **unresolved by capture** | pass | pass | **unresolved by capture** | 60.41 / 9.247 | reused / reused |
| `ff_125c_3.30v` | 60.74 | 61.12 | +0.37 | **60.74** | -1.26 | 9.089 | 9.259 | +0.171 | **9.089** | +0.089 | fail | fail | **fail** | pass | pass | **unresolved by capture** | 63.64 / 9.281 | new / new |
| `ff_125c_3.63v` | 60.28 | 61.30 | +1.02 | **60.28** | -1.72 | 9.110 | 9.176 | +0.066 | **9.110** | +0.110 | fail | fail | **fail** | pass | pass | **pass** | 60.48 / 9.247 | new / new |

### Summary (`summary.txt`)

```
captures: 46 new + 8 reused = 54 of 54; corners with both tones: 27/27; missing new captures: 0
SFDR worst per tone: bin 125 57.13 dB `ss_27c_2.97v`; bin 115 60.11 dB `ff_-40c_3.63v`; min over tone set 57.13 dB `ss_27c_2.97v`
composed ENOB worst per tone: bin 125 8.560 `ss_27c_2.97v`; bin 115 8.905 `ss_-40c_2.97v`; min over tone set 8.560 `ss_27c_2.97v`
SFDR tone spread (115 - 125): min -0.22 (`ff_-40c_3.63v`), max +4.64 (`ss_125c_2.97v`), mean +1.34 dB over 27 corners; per-corner |spread| 0.06 .. 4.64 dB
composed-ENOB tone spread (115 - 125): min -0.031, max +0.376, mean +0.143 bits over 27 corners
row failures at bin 125: SFDR < 62 dB at 14/27; composed ENOB <= 9.0 at 5/27
row failures at bin 115: SFDR < 62 dB at 6/27; composed ENOB <= 9.0 at 2/27
row failures on the min over the tone set: SFDR < 62 dB at 14/27; composed ENOB <= 9.0 at 5/27
verdicts, SFDR row, straddle reading: pass 13, fail 6, unresolved by capture 8 over 27 corners
verdicts, ENOB row, straddle reading: pass 22, fail 2, unresolved by capture 3 over 27 corners
verdicts, SFDR row, #943 resolution rule: pass 7, fail 6, unresolved by capture 14 over 27 corners
verdicts, ENOB row, #943 resolution rule: pass 8, fail 2, unresolved by capture 17 over 27 corners
governing `ss_-40c_2.97v` SFDR: 58.62 / 60.46 -> min 58.62 dB vs >= 62: margin -3.385 dB, tone spread 1.845 dB: fail
governing `ss_-40c_2.97v` ENOB: 8.781 / 8.905 -> min 8.781 b vs > 9: margin -0.219 b, tone spread 0.124 b: fail
governing `ss_27c_2.97v` SFDR: 57.13 / 60.55 -> min 57.13 dB vs >= 62: margin -4.869 dB, tone spread 3.420 dB: fail
governing `ss_27c_2.97v` ENOB: 8.560 / 8.936 -> min 8.560 b vs > 9: margin -0.440 b, tone spread 0.376 b: fail
governing `ss_125c_2.97v` SFDR: 58.59 / 63.24 -> min 58.59 dB vs >= 62: margin -3.405 dB, tone spread 4.643 dB: unresolved by capture
governing `ss_125c_2.97v` ENOB: 8.844 / 9.070 -> min 8.844 b vs > 9: margin -0.156 b, tone spread 0.227 b: unresolved by capture
governing `ff_125c_2.97v` SFDR: 61.81 / 63.74 -> min 61.81 dB vs >= 62: margin -0.188 dB, tone spread 1.926 dB: unresolved by capture
governing `ff_125c_2.97v` ENOB: 9.114 / 9.353 -> min 9.114 b vs > 9: margin +0.114 b, tone spread 0.239 b: unresolved by capture
governing corners under the rule: lowest min-over-tone-set SFDR `ss_27c_2.97v` (57.13 dB), lowest min-over-tone-set composed ENOB `ss_27c_2.97v` (8.560); their verdicts are the resolved columns of the table
```

## 4. Reading the grid

- **The baseline figure is the min over the tone set**, as the #943 protocol reports it: worst SFDR 57.13 dB (`ss_27c_2.97v`), worst composed ENOB 8.560 bits (`ss_27c_2.97v`). Per tone, bin 125 is the harder one: 23 of 27 corners read lower SFDR there, and the worst bin-125 reading (57.13 dB, `ss_27c_2.97v`) is 2.98 dB below the worst bin-115 reading (60.11 dB, `ff_-40c_3.63v`). The four corners where bin 115 reads lower SFDR are `ff_-40c_3.63v` (-0.22 dB), `ff_27c_3.63v` (-0.19), `tt_125c_3.30v` (-0.10) and `tt_-40c_3.63v` (-0.06).
- **The tone band, re-measured over all 27 corners**: the SFDR spread (bin 115 minus bin 125) runs -0.22 .. +4.64 dB, mean +1.34 dB, with a per-corner magnitude of 0.06 .. 4.64 dB; the composed-ENOB spread -0.031 .. +0.376 bits, mean +0.143. #943's +1.85..+4.64 dB at its four governing points is the low-supply ss/ff part of this band; at 3.63 V the ff corners move the other way, so the sign of the tone-to-tone move is not a fixed property of a corner -- the finding #1347 made at 1.5x, now on the 1x reference. This is why the rule reads the spread and not a signed offset.
- **The resolution rule** (#943 Sec 5, as the sibling #1347 record applies it): a pass is claimed only when the min clears the row by more than the corner's own tone spread; a fail when neither tone meets the row; everything else -- a straddling pair, or two tones on one side whose margin the spread covers -- is **unresolved by capture**. Under it, the SFDR row (`>= 62 dB`) resolves at 7 pass / 6 fail of 27 corners and the ENOB row (`> 9.0`) at 8 pass / 2 fail; the rest are unresolved by capture. The narrower straddle reading (a verdict whenever both tones lie on one side) would call 13 and 22 corners pass; the difference -- 6 SFDR corners and 14 ENOB corners -- are corners that read above the row at both tones by less than the tone spread, which this capture cannot resolve.
- **Definite failures** (both tones miss the row): SFDR at `ss_-40c_2.97v`, `ss_27c_2.97v`, `ff_-40c_3.63v`, `ff_27c_3.63v`, `ff_125c_3.30v`, `ff_125c_3.63v`; composed ENOB at `ss_-40c_2.97v`, `ss_27c_2.97v`. **Clear passes**: SFDR at `tt_-40c_3.63v`, `tt_27c_3.30v`, `tt_125c_2.97v`, `tt_125c_3.30v`, `ss_-40c_3.63v`, `ss_27c_3.63v`, `ff_27c_2.97v`; composed ENOB at `tt_-40c_3.30v`, `tt_125c_2.97v`, `tt_125c_3.30v`, `ff_-40c_2.97v`, `ff_-40c_3.30v`, `ff_-40c_3.63v`, `ff_27c_3.63v`, `ff_125c_3.63v`. No other corner carries a verdict on that row.
- **The governing corners under the rule** (the four 2.97 V points of #943): `ss_-40c_2.97v` **fails both rows** (58.62 / 60.46 dB; 8.781 / 8.905 b); `ss_27c_2.97v` **fails both rows** (57.13 / 60.55 dB; 8.560 / 8.936 b) and is the grid's lowest min-over-tone-set figure on both metrics; `ss_125c_2.97v` is **unresolved on both** (the tones straddle 62 dB, 58.59 / 63.24; ENOB 8.844 / 9.070 straddles 9.0); `ff_125c_2.97v` is **unresolved on both** (61.81 / 63.74 dB straddle the row; ENOB 9.114 / 9.353 b clears it by 0.114 b, inside the 0.239 b spread). These four are #943's own captures and read exactly as #943 recorded them.
- **Against the #430 N = 64 single-tone baseline** (last table column, from `20261105-issue-430-27pt-temperature-coverage-result.md` Sec 4): the N = 64 SFDR sits inside the two-tone band at 7 of 27 corners, above it at 6 and below it at 14; N = 64 minus the two-tone min runs -2.58 .. +3.99 dB (mean +0.36). The N = 64 tone is one more phase set inside the band, not a reference to upgrade from -- the #943 finding at grid scale.
- **For the #867/#886 campaigns**: the comparator is the per-corner pair in `points.json` (bin 125 / bin 115, `source` new or reused) against the netlist identity in Sec 2. A change against this baseline is read as #1347 reads a width: its **direction** is tone-robust when both tones move the same way, and its **size** is resolved only when it clears the tone band at that corner. A later re-extraction that reads "above 62 dB at both tones" at a corner the table marks unresolved has not passed the row.

## 5. Not done / limits

- The reused bin-115 governing figures are #943's recorded values, not a re-analysis here (their raw logs are unstored; Sec 2).
- Body identity with #943 is established on every component except the client PDK include path (Sec 2), which klt rewrites to the captured name at staging in any case.
- The runner is klt 0.10.0 / ngspice 47 for the new captures and was 0.9.0 / 47 for the reused ones; #943's bit-identical same-tone repeat (two runner instances, two days apart) is the evidence that the client/runner version does not move the solver path.
- The 27 step-1 receipts carry no `body_sha256` / `staged_netlist_sha256` (written before the tooling recorded them): for those, klt's own `--attach` check and the report's `netlist_closure_verified_by: worker` are the evidence that the submitted inputs ran, and `captures.json` is the body ledger.
- No decoder-error (`decerr_*`) columns (the runner `expr` gap above); no coverage-witness verdicts; the `error`/exit-4 status is that gap only.
- One tone pair. Whether a third tone widens the band is unmeasured; the rule's spread is the two-tone spread, a lower bound on the true band. The two tones differ in frequency as well as phase set; the band bounds "tone choice near this band", as #943 recorded.
- The client klt on both hosts was re-pointed during the step (Sec 2); that touches submission and collection only.

## 6. Reproducing this record

From the repo root with the pinned PDK installed (`PDK_ROOT` may be exported or not; the tooling runs klt in the grid's staging form):

```
python3 sim/adc-enob-fft/investigations/20261221-issue-1348-data/build_requests.py     # asserts deck + request identity; keeps the published body ledger
python3 sim/adc-enob-fft/investigations/20261221-issue-1348-data/submit_collect.py collect   # re-attaches the 46 receipts; never launches
python3 sim/adc-enob-fft/investigations/20261221-issue-1348-data/collate.py            # regenerates points.{json,md}, baseline.md, summary.txt
python3 -m unittest discover -s sim/tests -t sim/tests -p test_two_tone_baseline.py
klt artifact get manifests/artifacts/adc-enob-fft-20261221-issue-1348.manifest.json --all -o <dir>   # the 46 raw logs, hash-verified
```

`collate.py` reproduces the three table files from a collected `sim/.work/issue-1348/out/` tree and refuses to write if a published point would be lost or no longer matches its receipt (a published point whose receipt file is missing is refused, not dropped), so it also runs on a fresh checkout: every published point is kept (`report_on_host: false`), and each reused bin-125 row keeps its #935 manifest reference and its two recorded re-analysis values, marked `reanalysis_carried: true` -- the committed #935 manifest pins those four logs whether or not a copy is restored locally. To repeat the reused bin-125 re-analysis from the raw bytes, restore the four #935 logs with `klt artifact get manifests/artifacts/adc-enob-fft-20261121-issue-935.manifest.json --all --prefix sim/adc-enob-fft/investigations/20261121-issue-935-data/logs/c1/<corner-id>.log -o sim/.work/issue-1348/store935` for the four governing corner ids; the rows then carry no `reanalysis_carried`. A refused regeneration replaces nothing: `collate.py` checks a re-collected log against the published `log_sha256` before it touches `logs/` and writes the logs and the four outputs only after every capture is accepted, and `build_requests.py` checks the whole regenerated index against `captures.json` before it copies a request. A re-run of the grid itself is `submit_collect.py cycle` (collect, then submit only what the fleet can admit) until it prints `collected 46/46`.
