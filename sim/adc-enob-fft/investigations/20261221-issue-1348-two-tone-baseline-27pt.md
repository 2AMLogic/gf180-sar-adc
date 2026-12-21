# Issue #1348 -- 1x extracted two-tone 256-sample baseline at the 27 #430 corners (2026-12-21)

- **Date**: 2026-12-21 (UTC); fleet jobs submitted 18:46-21:07 UTC as the shared fleet admitted them, collected in-step through 21:11 UTC.
- **Base commit**: `648b215f` (main). Decks rebuilt from git `b281aa8` exactly as #943 did.
- **Scope**: the reference side of the #867/#886 comparison -- the original 1x extracted input, model and stimulus of #943, captured at N = 256 on both tones (bin 125 and bin 115) at every one of the 27 process x temperature x supply points of the #430 baseline (`20261105-125230-b281aa8`). **Evidence only**: no `spec/`, README row, ratified bound or existing `sim/` record is edited.
- **Status: PARTIAL -- the grid is not complete.** Of the 46 new corner-jobs, 22 were collected in this step; the other 24 are either running on the fleet (envelopes in `20261221-issue-1348-data/jobs/`) or not yet submitted, because the shared Spot fleet ran over its `BATCH_MAX_VCPU` budget for most of the step and admitted roughly one job every few minutes (every refusal was `batch_no_capacity`; one job was reclaimed by Spot mid-run and re-submitted). The 2.97 V set is complete at 8 of its 9 corners (`ff_27c_2.97v` at bin 115 is re-running after a Spot reclaim). The table below is complete only where it says so; no cell is filled from another corner, another tone or an earlier capture. **Resuming is two commands** (Sec 6).

## 1. What ran

| Item | Value |
|---|---|
| Grid | tt/ss/ff x -40/27/125 C x 2.97/3.30/3.63 V = 27 corners, each at N = 256 on **bin 125** (488281.25 Hz) and **bin 115** (449218.75 Hz), `window = none`, 1 MS/s |
| Reused (8) | the four 2.97 V governing corners `ss_-40c`, `ss_27c`, `ss_125c`, `ff_125c` at both tones: #943's `c1` (bin 125) and `t115` (bin 115) legs, re-used after the identity checks in Sec 2, **not re-run** |
| New (46) | the other 23 corners x 2 tones, one corner per `klt sim` request, `timeout_s` 3300, `--backend batch --submit-only --wait-for-capacity 600` then `--attach` |
| Stimulus | amplitude `vref/2 * 0.94`, initial phase 0, 2 us stimulus delay, 1 us sample pitch, `tran 1n 258.000u 0 2n` -- unchanged from #943 and the #430 baseline; the harness's stop-time probe (`h_end_1`, issue #1291) is the only addition to the request and reads 258.0 us on every collected corner |
| Backend | Spot batch fleet, runner klt 0.10.0 (`runner_compatibility: match`; `measurements[].expr` now reported supported), client klt `0.10.10.dev246+gee6e74a21e78`, **ngspice 47** on the runner (= #943; the #430 baseline ran 46), c7i/m7i/c6i 4xlarge and 8xlarge Spot, 1220-1330 s and up to 18.7 GB RSS per corner |

## 2. Provenance

| Item | Value |
|---|---|
| Baseline deck / manifest | recovered from git `b281aa8` by #943's `setup_variants.py` (loaded, not copied), SHA-256 `b0baf132...` / `4be757c3...`, asserted |
| t125 netlist | `541582aca616e78eed76cc20ae65bbf2ba9168c2ba97d7451c7f652c02ceda97` -- **equal to #943's c1 netlist** (asserted by `build_requests.py`) |
| t115 netlist | `7e209f47060d3893af748cf0f8c9e06f94c3af5909e0a2bdc708d901263fb646` -- **equal to #943's t115 netlist** (asserted) |
| Request identity | all eight governing requests rebuilt here equal #943's committed `requests/*.json` measurement for measurement, analysis, corners, options and models, after removing `h_end_1` and canonicalising the measurement order (`build_requests.py` refuses otherwise). The order differs because the current harness emits the `vref_droop_mv` param card before the decerr exprs where #943's emitted it after; `.meas` cards and control exprs read nothing of each other |
| Body identity | the harness-composed body embeds the client's PDK include path (as #943 said of its own bodies vs #935's), so its raw SHA-256 is not comparable across hosts. Everything else in it derives from hash-asserted inputs: the deck fragment above, the `b281aa8` manifest for params/options, and the PDK model library below for the MIM wrapper subckts. Per capture, `captures.json` carries the body hash with the include line replaced by the literal `$PDK_ROOT` (`body_sha256_nopdk`), which is constant per (tone, supply) |
| Model library | `libs.tech/ngspice/sm141064.ngspice`, SHA-256 `f6f4a96e18fc5ad11270ad3451aaecc7ac37fc81eb61e15b0d7d94c7bc594a24` -- local install, runner stamp on every collected job, and #943's runner stamp: all equal |
| PDK | gf180mcuD, open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (= the `sim/toolchain.json` pin, `pin_status: match`; = #943 and #430) |
| Requests | the 46 new request JSONs are committed under `20261221-issue-1348-data/requests/`; `captures.json` indexes all 54 captures (corner, tone, bin, request and body hashes, reused flag) |
| Submit envelopes | `20261221-issue-1348-data/jobs/<name>.submit.json`: job id, `request_sha256` (klt's normalised request hash), launch time. The Spot-reclaimed job's envelope is kept as `*.submit.interrupted-<job>.json` beside its replacement's |
| Job ids, log SHA-256, tool versions | per capture in `points.json` (`job_id`, `request_sha256`, `log_sha256`, `netlist_identity`, `runner_klt`, `client_klt`, `ngspice`, `instance_type`, `runtime_s`, `peak_rss_bytes`) |
| Raw evidence, new | `20261221-issue-1348-data/logs/<tone>/<corner-id>.log` (git-ignored per #636), stored from this host with `klt artifact put` -- the broker accepted this host, unlike #943's -- under `manifests/artifacts/adc-enob-fft-20261221-issue-1348.manifest.json` |
| Raw evidence, reused | the four **bin-125** governing logs are the objects already in the store under #935's manifest (`adc-enob-fft-20261121-issue-935.manifest.json`); they were fetched hash-verified and **re-analysed here**, reproducing #943's SFDR (delta 0.00 dB) and composed ENOB to the bit (`reanalysis_*` in `points.json`). The four **bin-115** governing logs were never stored (#943's host was refused by the broker); their figures are #943's recorded ones and their full log SHA-256s in `points.json` pin the bytes. Storing them is #974's |
| Analysis | `analyze_fft.analyze()` at `--n 256`, bin per leg; composed ENOB with the same-corner comparator noise record and same-temperature kT/C (C_side 8.827 pF) that `compose_enob_by_corner.py` uses -- the composition of #430 and #943, so the three tables read alike |

klt status is `error` (exit 4) on every collected corner, **solely** the known runner gap #935/#943 documented: the manifest's eight `decerr_c*_lsb` `expr` measurements produce no value (the runner now says the `expr` feature is supported, but `d000`..`d056` are vectors, not scalars). Every `sNNN` sample printed, every transient reached 258 us, and the FFT reads only the `sNNN` lines. `gmin_stepping_failed` is recorded per corner; the set matches #430's (all -40 C or 27 C points, none at 125 C).

## 3. The baseline table (as collected; `baseline.md` and `summary.txt` verbatim)

Per corner: SFDR and composed ENOB at each tone, the spread (bin 115 minus bin 125), the **min over the tone set** (the baseline figure), each ratified row's verdict per tone and **resolved** under the #943 rule, the #430 N = 64 figures for context, and whether each capture is new, reused or missing. `—` / `incomplete` / `missing` mark a cell this step did not capture: 5 requests are submitted and still on the fleet, 19 are not yet submitted.

| corner-id | SFDR bin 125 | SFDR bin 115 | SFDR spread | **SFDR min** | ENOB bin 125 | ENOB bin 115 | ENOB spread | **ENOB min** | 62 dB @125 | 62 dB @115 | **62 dB resolved** | 9.0 @125 | 9.0 @115 | **9.0 resolved** | #430 N=64 SFDR / ENOB | captures (125 / 115) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---|---|---|---|---:|---|
| `tt_-40c_2.97v` | 62.07 | 64.99 | 2.92 | **62.07** | 9.045 | 9.269 | 0.224 | **9.045** | pass | pass | **pass** | pass | pass | **pass** | 64.37 / 9.173 | new / new |
| `tt_-40c_3.30v` | 62.93 | — | — | **—** | 9.127 | — | — | **—** | pass | missing | **incomplete** | pass | missing | **incomplete** | 63.27 / 9.023 | new / missing |
| `tt_-40c_3.63v` | 62.21 | — | — | **—** | 9.000 | — | — | **—** | pass | missing | **incomplete** | pass | missing | **incomplete** | 63.08 / 9.166 | new / missing |
| `tt_27c_2.97v` | 62.90 | 64.34 | 1.45 | **62.90** | 9.127 | 9.268 | 0.141 | **9.127** | pass | pass | **pass** | pass | pass | **pass** | 65.45 / 9.433 | new / new |
| `tt_27c_3.30v` | 63.08 | — | — | **—** | 9.104 | — | — | **—** | pass | missing | **incomplete** | pass | missing | **incomplete** | 64.03 / 9.151 | new / missing |
| `tt_27c_3.63v` | — | — | — | **—** | — | — | — | **—** | missing | missing | **incomplete** | missing | missing | **incomplete** | 58.75 / 8.949 | missing / missing |
| `tt_125c_2.97v` | 63.66 | 63.77 | 0.10 | **63.66** | 9.215 | 9.305 | 0.090 | **9.215** | pass | pass | **pass** | pass | pass | **pass** | 62.58 / 9.120 | new / new |
| `tt_125c_3.30v` | — | — | — | **—** | — | — | — | **—** | missing | missing | **incomplete** | missing | missing | **incomplete** | 62.82 / 9.229 | missing / missing |
| `tt_125c_3.63v` | — | — | — | **—** | — | — | — | **—** | missing | missing | **incomplete** | missing | missing | **incomplete** | 61.47 / 8.856 | missing / missing |
| `ss_-40c_2.97v` | 58.62 | 60.46 | 1.85 | **58.62** | 8.781 | 8.905 | 0.124 | **8.781** | fail | fail | **fail** | fail | fail | **fail** | 57.96 / 8.734 | reused / reused |
| `ss_-40c_3.30v` | 60.72 | 64.95 | 4.24 | **60.72** | 8.894 | 9.164 | 0.270 | **8.894** | fail | pass | **unresolved by capture** | fail | pass | **unresolved by capture** | 64.71 / 9.198 | new / new |
| `ss_-40c_3.63v` | — | — | — | **—** | — | — | — | **—** | missing | missing | **incomplete** | missing | missing | **incomplete** | 63.48 / 8.938 | missing / missing |
| `ss_27c_2.97v` | 57.13 | 60.55 | 3.42 | **57.13** | 8.560 | 8.936 | 0.376 | **8.560** | fail | fail | **fail** | fail | fail | **fail** | 59.53 / 8.873 | reused / reused |
| `ss_27c_3.30v` | 61.65 | 64.45 | 2.80 | **61.65** | 9.016 | 9.172 | 0.155 | **9.016** | fail | pass | **unresolved by capture** | pass | pass | **pass** | 61.28 / 9.041 | new / new |
| `ss_27c_3.63v` | — | — | — | **—** | — | — | — | **—** | missing | missing | **incomplete** | missing | missing | **incomplete** | 61.63 / 9.149 | missing / missing |
| `ss_125c_2.97v` | 58.59 | 63.24 | 4.64 | **58.59** | 8.844 | 9.070 | 0.227 | **8.844** | fail | pass | **unresolved by capture** | fail | pass | **unresolved by capture** | 61.09 / 8.970 | reused / reused |
| `ss_125c_3.30v` | 62.11 | 64.49 | 2.38 | **62.11** | 9.059 | 9.251 | 0.193 | **9.059** | pass | pass | **pass** | pass | pass | **pass** | 62.96 / 9.175 | new / new |
| `ss_125c_3.63v` | — | — | — | **—** | — | — | — | **—** | missing | missing | **incomplete** | missing | missing | **incomplete** | 64.08 / 9.127 | missing / missing |
| `ff_-40c_2.97v` | 62.76 | 64.57 | 1.80 | **62.76** | 9.163 | 9.316 | 0.153 | **9.163** | pass | pass | **pass** | pass | pass | **pass** | 62.06 / 9.184 | new / new |
| `ff_-40c_3.30v` | 61.68 | 62.17 | 0.49 | **61.68** | 9.152 | 9.240 | 0.088 | **9.152** | fail | pass | **unresolved by capture** | pass | pass | **pass** | 60.75 / 9.066 | new / new |
| `ff_-40c_3.63v` | — | — | — | **—** | — | — | — | **—** | missing | missing | **incomplete** | missing | missing | **incomplete** | 61.38 / 8.980 | missing / missing |
| `ff_27c_2.97v` | 63.07 | — | — | **—** | 9.085 | — | — | **—** | pass | missing | **incomplete** | pass | missing | **incomplete** | 62.65 / 9.241 | new / missing |
| `ff_27c_3.30v` | — | — | — | **—** | — | — | — | **—** | missing | missing | **incomplete** | missing | missing | **incomplete** | 60.81 / 9.147 | missing / missing |
| `ff_27c_3.63v` | — | — | — | **—** | — | — | — | **—** | missing | missing | **incomplete** | missing | missing | **incomplete** | 58.96 / 8.997 | missing / missing |
| `ff_125c_2.97v` | 61.81 | 63.74 | 1.93 | **61.81** | 9.114 | 9.353 | 0.239 | **9.114** | fail | pass | **unresolved by capture** | pass | pass | **pass** | 60.41 / 9.247 | reused / reused |
| `ff_125c_3.30v` | 60.74 | 61.12 | 0.37 | **60.74** | 9.089 | 9.259 | 0.171 | **9.089** | fail | fail | **fail** | pass | pass | **pass** | 63.64 / 9.281 | new / new |
| `ff_125c_3.63v` | — | — | — | **—** | — | — | — | **—** | missing | missing | **incomplete** | missing | missing | **incomplete** | 60.48 / 9.247 | missing / missing |

### Summary (`summary.txt`)

```
captures: 22 new + 8 reused = 30 of 54; corners with both tones: 13/27; missing new captures: 24
SFDR worst per tone: bin 125 57.13 dB `ss_27c_2.97v`; bin 115 60.46 dB `ss_-40c_2.97v`; min over tone set 57.13 dB `ss_27c_2.97v`
composed ENOB worst per tone: bin 125 8.560 `ss_27c_2.97v`; bin 115 8.905 `ss_-40c_2.97v`; min over tone set 8.560 `ss_27c_2.97v`
SFDR tone spread (115 - 125): min +0.10 (`tt_125c_2.97v`), max +4.64 (`ss_125c_2.97v`), mean +2.18 dB over 13 corners
composed-ENOB tone spread (115 - 125): min +0.088, max +0.376, mean +0.189 bits over 13 corners
row failures at bin 125: SFDR < 62 dB at 8/17; composed ENOB <= 9.0 at 4/17
row failures at bin 115: SFDR < 62 dB at 3/13; composed ENOB <= 9.0 at 2/13
row failures on the min over the tone set: SFDR < 62 dB at 8/13; composed ENOB <= 9.0 at 4/13
unresolved by capture: SFDR row at 5 corners, ENOB row at 2 corners
```

## 4. Reading the completed corners

- **Per-tone figures and minima** are in `summary.txt` above; they are recomputed over exactly the corners that have that tone, so the bin-125 and bin-115 lines cover different corner counts until the grid completes. The **min over the tone set** lines cover only corners with both tones, and that is the baseline figure the #943 protocol reports.
- **The tone band, re-measured**: the SFDR spread (bin 115 minus bin 125) per corner is in the table. At the four governing corners it is +1.85..+4.64 dB, exactly #943's figure (these are the same captures). Across the completed corners the spread's range is in `summary.txt`; every verdict below uses the per-corner straddle test, which is the #943 resolution rule applied corner by corner: both tones on one side of the row is a verdict, the row between them is **unresolved by capture**.
- **Governing corners under the rule**: the corner with the lowest min-over-tone-set SFDR and the one with the lowest min-over-tone-set composed ENOB are named in `summary.txt`. Their verdicts are read from the table's resolved columns, not from either tone alone.
- **Against the #430 N = 64 single-tone baseline** (last table column, from `20261105-issue-430-27pt-temperature-coverage-result.md` Sec 4): the per-corner deltas are the #943 finding at grid scale -- the N = 64 tone is one more phase set inside the band, not a reference to upgrade from.
- No claim in this record reaches a ratified row at an incomplete corner, and no completed-corner verdict is extended to the grid.

## 5. Not done / limits

- **The grid is incomplete** (see Status). Until every corner has both tones, the per-tone minima may move and the 27-corner baseline the issue asks for does not exist yet.
- The reused bin-115 governing figures are #943's recorded values, not a re-analysis here (their raw logs are unstored; Sec 2).
- Body identity with #943 is established on every component except the client PDK include path (Sec 2), which klt rewrites to the runner's `$PDK_ROOT` at submit in any case.
- The runner is klt 0.10.0 / ngspice 47 for the new captures and was 0.9.0 / 47 for the reused ones; #943's bit-identical same-tone repeat (two runner instances, two days apart) is the evidence that the client/runner version does not move the solver path.
- No decoder-error (`decerr_*`) columns (the runner `expr` gap above); no coverage-witness verdicts; the `error`/exit-4 status is that gap only.
- One tone pair. Whether a third tone narrows the band is unmeasured; the protocol accepts the two-tone band as the resolution limit.
- The two tones differ in frequency as well as phase set; the band bounds "tone choice near this band", as #943 recorded.

## 6. Resuming the grid

Everything needed to finish is committed; nothing depends on this host.

```
export PDK_ROOT=<pdk-root with gf180mcuD at open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7>
python3 sim/adc-enob-fft/investigations/20261221-issue-1348-data/build_requests.py   # asserts deck + request identity
python3 sim/adc-enob-fft/investigations/20261221-issue-1348-data/submit_collect.py cycle
```

`cycle` collects every job whose envelope exists and whose report is absent (a job still running is left for the next pass; an interrupted one is re-submitted), reads the fleet's free vCPU budget and submits only what it can admit, in priority order (2.97 V set, then 3.30 V, then 3.63 V; both tones of a corner before the next). Re-run it until it prints `collected 46/46`, then:

```
python3 sim/adc-enob-fft/investigations/20261221-issue-1348-data/collate.py --store
```

regenerates `points.{json,md}`, `baseline.md` and `summary.txt` over all 54 captures and stores the new logs. This record's Sec 3 is those three files' content and is to be replaced with the complete-grid output, the Status line updated, and the limits above re-read against the full table before the baseline is cited.

## Reproducing this record

As Sec 6, with `collate.py` (without `--store`) over a collected `sim/.work/issue-1348/out/` tree; `klt artifact get manifests/artifacts/adc-enob-fft-20261221-issue-1348.manifest.json --all` restores the raw logs hash-verified.
