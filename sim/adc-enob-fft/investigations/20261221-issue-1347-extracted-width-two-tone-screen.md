# Issue #1347 -- Extracted 1.5x vs 1.75x acquisition-leg width at 2.97 V under the two-tone 256-sample capture (2026-12-21)

- **Date**: 2026-12-21 (UTC); fleet jobs submitted 18:47-21:01 UTC, collected 19:48-21:08 UTC.
- **Base commit**: `648b215f` (main). Deck base: `b281aa8` -- the same extracted baseline the #935 C1 leg and the #943 record ran.
- **Scope**: the #943 record's re-sized **A2(i)** measurement, as #1347 states it: the extracted baseline and the #943 capture protocol (N = 256 at bins 125 and 115), **only** the acquisition-leg width varied between candidates (1.5x and 1.75x), at 2.97 V over ss/tt/ff x -40/27/125 C. **Evidence only**: no `spec/` file, README row, ratified bound or existing `sim/` record is edited, and no width is adopted, ratified or recommended here.
- **Status**: ****PARTIAL** -- 19 of the 36 corner-jobs collected and analysed in this record (25 submitted to the fleet; 6 submitted but not collected; 11 not yet submitted). The tooling is complete and idempotent and the remaining jobs are fleet-capacity work only (Sec. 7). **No full-grid verdict is claimed**: the screen verdicts below cover only the width x corner cells that have both tones.**
- **Verdict (as measured)**: - **1.5x**, on the 7 of 9 corners with both tones: worst SFDR (min over tones) `ss_-40c_2.97v` 61.92 dB, worst composed ENOB (min over tones) `ss_-40c_2.97v` 9.052 b; SFDR verdicts 3 pass / 0 fail / 4 unresolved, ENOB verdicts 5 pass / 0 fail / 2 unresolved. Governing point `ss_-40c_2.97v`: SFDR 61.92 / 65.28 -> min 61.92 dB vs >= 62 dB: **unresolved by capture**; ENOB 9.052 / 9.320 -> min 9.052 b vs > 9.0: **unresolved by capture** (margin 0.052 b, tone spread 0.268 b) (1x two-tone baseline: 58.62 dB / 8.781 b).
- **1.75x**: no corner has both tones yet -- nothing to read.
Read together: at 1.5x both tones at the governing point read above 9 bits of composed ENOB (9.052 / 9.320 b against 8.781 / 8.905 b at 1x), but the margin to the row is inside the tone spread, and the cold SFDR tones straddle 62 dB -- the two-tone protocol resolves neither row there. Whether 1.5x recovers **both** rows at cold ss, and whether 1.75x does better, is **not answered by this record**.

## 1. What ran

| Item | Value |
|---|---|
| Legs | `w150` (every CDAC cell's fourth-leg, acquisition `Xsi` T-gate at **1.5x** parallel width) and `w175` (**1.75x**), each at two tones |
| Tones | `t125` = bin 125 (488281.25 Hz), `t115` = bin 115 (449218.75 Hz) -- the #943 tone set, imported from its script (Sec 2) |
| Capture | N = 256, `tran 1n 258.000u 0 2n`, amplitude `vref/2 * 0.94`, initial phase 0, 2 us stimulus delay, 1 us sample pitch -- the #943 protocol by code reuse; coverage-witness windows through sample 255 |
| Points | ss, tt, ff x {-40, 27, 125} C, all 2.97 V: **9 per leg x 4 legs = 36 corner-jobs** |
| Analysis | `sim/adc-enob-fft/testbench/analyze_fft.py --n 256 --bin {125,115}`; composed ENOB with the same-corner comparator noise record and same-temperature kT/C at C_side 8.827 pF (`compose_enob_by_corner.py`'s terms), as in #935 and #943 |

**Completion (this record):** `w150/t125` 8 / 9 submitted / 9; `w150/t115` 8 / 9 submitted / 9; `w175/t125` 3 / 7 submitted / 9; `w175/t115` 0 / 0 submitted / 9 collected -- **19 of 36 collected**, 6 submitted and not yet collected, 11 not yet submitted. Per-point status, job id and log hash: `points.md` / `points.json`.

## 2. How "vary only acquisition-leg width" was kept, and verified

`setup_variants.py` recovers the b281aa8 deck and manifest from git (hashes asserted equal to the #943 record's: deck `b0baf132...`, manifest `4be757c3...`), then applies exactly two deltas per deck: the one stimulus-frequency line of the leg's tone, and the width scaling. The manifest builder and the tone table are **imported from the #943 script**, not copied, so the capture protocol cannot drift from #943's. Control: the same pipeline at scale 1.0 reproduces #943's two decks byte-for-byte (`541582ac...`, `7e209f47...`).

**The anchor.** The extracted `ADC_TOP` body is flat: 296 MOS X-cards and 1024 MiM caps. The input reaches the array only through the nine cell T-gates of each side's fourth leg, so the `Xsi` cards are exactly the ones with a terminal on the input rail's leg nodes `vinp__tN` / `vinn__tN`. That finds **36 cards**: 18 NMOS (`W=10U`, gate on `sel_in__tN`, the input-select control; 9 per side) and 18 PMOS (`W=20U`, the DR-0050 folded pair as one card), paired 1:1 on their cell's `bp` bottom-plate net. The script asserts all of that, and that exactly 36 lines differ from the baseline; `sim/tests/test_issue1347_width_variants.py` re-checks it, with a negative control (one renamed input leg node -> the guard refuses rather than scaling 35 of 36).

**What a scaled card is.** Each of the 36 cards is re-emitted as the device at the new width under the extractor's own junction convention, asserted on **every** MOS card of the baseline first: `AD = AS = 1.1U * W`, `PD = PS = 2W + 2.2U` (a 1.1 um diffusion extension per side). So at 1.5x the `Xsi` NMOS is `W=15U AS=16.5P AD=16.5P PS=32.2U PD=32.2U` and its PMOS `W=30U AS=33P ... PS=62.2U`; at 1.75x, `W=17.5U / 19.25P / 37.2U` and `W=35U / 38.5P / 72.2U`. Leaving `AS/AD/PS/PD` at the 1x values would model a 15 um-wide transistor with a 10 um-wide diffusion -- a device that cannot be drawn, and one whose junction capacitance flatters the candidate -- so scaling them is the conservative reading. Everything else is **byte-identical**: the other 260 MOS cards, every MiM cap, and the whole extracted parasitic network (the `__tN` leg-node split and all **3819** parasitic R/C cards), checked by removing the 36 cards from both texts and comparing the remainder. `decks.json` carries the per-deck hashes and the scaling summary.

| leg | deck | sha256 | Xsi NMOS / PMOS W |
|---|---|---|---|
| `w150/t125` | `tb_extracted256_w150_t125.spice` | `7e36e6544eed0cc52ce1f00512d9e614f0e6fdcc85a6580fc59bbe46c2e48b56` | 15U / 30U |
| `w150/t115` | `tb_extracted256_w150_t115.spice` | `cc022ed11c8733c5bf37cac4b31c8023a04ee73b676e3ef53c878ed4ae9d92f7` | 15U / 30U |
| `w175/t125` | `tb_extracted256_w175_t125.spice` | `51557d19cefa4c901895dddebf5c2dc869d28685051279a6ffdf2b91287c0a03` | 17.5U / 35U |
| `w175/t115` | `tb_extracted256_w175_t115.spice` | `ee0a2246bef301a06361a5a06aaf2a91fdf4f237e4fc577b7e2f98f2770414e3` | 17.5U / 35U |

This is a **netlist-level** width change, as #429's schematic sweep was: the parasitic network is the 1x layout's. A real re-layout at either width would also move routing parasitics and the `bp`/`vin` junction loads of the other legs' neighbours; those are not modelled here (Sec. 8).

## 3. Provenance

| Item | Value |
|---|---|
| Requests | `requests/<leg>/<name>.json` -- the exact documents submitted (`harness.batch.build_request`, sorted-key serialization); bodies are the `build_body` output (git-ignored, under `sim/.work/issue-1347/req/`). Each body carries the submitting host's PDK include path (klt rewrites it to the runner's `$PDK_ROOT` at submit, so the uploaded bytes differ there, as #943 recorded). `bodies.json` holds the SHA-256 of the body each of these receipts submitted and is not rewritten (`submit.sh` now records it on the receipt itself, as `body_sha256`); `build_requests.py` puts the regenerating host's hashes in `sim/.work/issue-1347/bodies.local.json` |
| Receipts | `jobs/<name>.submit.json` -- klt's `--submit-only` payload (job id, `launched_at`, `request_sha256`, `job_ceiling`); receipts written from now on also carry `body_sha256`. The receipt's `request_sha256` is klt's digest of the normalized upload, not of the committed file (same as #943) |
| Model library | `libs.tech/ngspice/sm141064.ngspice`, SHA-256 `f6f4a96e18fc5ad11270ad3451aaecc7ac37fc81eb61e15b0d7d94c7bc594a24` -- asserted equal on every collected point, client-side and runner-side (equals #430's, #935's and #943's) |
| PDK | gf180mcuD, open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` -- the runner's executed stamp (`open_pdks f6eeac7d...`) and `pdk_stamp_comparison: match` asserted on every collected point; client root `~/.ciel` (`PDK_ROOT`), the repo pin |
| Backend | `klt sim --backend batch --submit-only --wait-for-capacity 600`, one corner unit per job, `timeout_s` 3300, collected with `--attach`; client klt `0.10.10.dev246+gee6e74a21e78`, runner klt `0.10.0` (`runner_compatibility: match`), **ngspice 47** on the runner (binary sha256 `b53a1e33...`), c7i.4xlarge Spot, 8 physical cores, `num_threads` unset |
| Runtimes | 1118-1529 s per point, 16.7-17.5 GiB peak RSS; every transient reached its declared stop (`h_end_1` = 258.000 us) |
| Raw evidence | `sim/.work/issue-1347/out/<name>/` (git-ignored per #636). **Not stored**: in the artifact store: the step's time budget went to the fleet wait, so `klt artifact put` was not attempted (#943 recorded this host's broker roster refusal in any case). The full per-log SHA-256s in `points.json` pin the bytes |
| klt status | `error` / fleet state `failed (exit 4)` on every point, **solely** the known runner gap #935 and #943 documented: the manifest's eight `decerr_c*_lsb` `expr` measurements produce no value; the only diagnostics are those `measurement` entries (plus the gmin note below). All 256 `sNNN` samples printed at every collected point (`analyze_fft.extract_codes` raises otherwise) |
| gmin | "Dynamic gmin stepping failed" appears at the collected points of `ff_-40c_2.97v`, `ff_27c_2.97v`, `tt_-40c_2.97v`, `tt_27c_2.97v` -- exactly the corners the #430 27-point record flags at 2.97 V on the 1x baseline (`tt_-40c`, `tt_27c`, `ff_-40c`, `ff_27c`); no flagged corner came back clean. As #935's C2 leg measured, source stepping recovers the operating point and does not move the distortion figure; the flag is a property of the corner, not of a width, and is carried per point in `points.json`. |
| Re-run | `setup_variants.py` -> `build_requests.py` -> `submit.sh` -> `collect.sh` -> `collate.py` (below) |

## 4. Results -- extracted, 2.97 V, min and spread over the tone set

### 4.1 Per width x corner: min and spread over the tone set

SFDR in dB, composed ENOB in bits; **min** is the design-margin reading (#943 protocol). The 1x columns are reference, not re-measured: `#943 min` is the baseline's own two-tone min at the four governing points; `#430 N=64` is the single-tone N = 64 / bin 31 baseline at all nine (a capture #943 measured as unresolved against the tone band, so a delta against it is context only). `gmin` columns: this run / the #430 flag.

#### w150 -- 1.5x (7 of 9 corners with both tones)

| corner | SFDR 125 | SFDR 115 | SFDR min | spread | SFDR vs 62 dB | ENOB 125 | ENOB 115 | ENOB min | spread | ENOB vs 9.0 | gmin run / #430 | 1x #943 min SFDR / ENOB | 1x #430 N=64 SFDR / ENOB |
|---|---:|---:|---:|---:|---|---:|---:|---:|---:|---|---|---|---|
| `ss_-40c_2.97v` | 61.92 | 65.28 | **61.92** | 3.37 | unresolved by capture | 9.052 | 9.320 | **9.052** | 0.268 | unresolved by capture | no / no | 58.62 / 8.781 | 57.96 / 8.734 |
| `ss_27c_2.97v` | incomplete: bin 125 61.74 dB / 9.118; bin 115 uncollected | | | | | | | | | | | | -- | 59.53 / 8.873 |
| `ss_125c_2.97v` | 63.31 | 66.94 | **63.31** | 3.64 | unresolved by capture | 9.067 | 9.288 | **9.067** | 0.221 | unresolved by capture | no / no | 58.59 / 8.844 | 61.09 / 8.970 |
| `tt_-40c_2.97v` | 64.08 | 65.26 | **64.08** | 1.18 | pass | 9.175 | 9.347 | **9.175** | 0.172 | pass | yes / yes | -- | 64.37 / 9.173 |
| `tt_27c_2.97v` | 64.87 | 65.57 | **64.87** | 0.70 | pass | 9.245 | 9.352 | **9.245** | 0.107 | pass | yes / yes | -- | 65.45 / 9.433 |
| `tt_125c_2.97v` | incomplete: bin 115 64.64 dB / 9.375; bin 125 uncollected | | | | | | | | | | | | -- | 62.58 / 9.120 |
| `ff_-40c_2.97v` | 64.23 | 64.08 | **64.08** | 0.16 | pass | 9.317 | 9.313 | **9.313** | 0.004 | pass | yes / yes | -- | 62.06 / 9.184 |
| `ff_27c_2.97v` | 63.02 | 64.99 | **63.02** | 1.97 | unresolved by capture | 9.255 | 9.356 | **9.255** | 0.101 | pass | yes / yes | -- | 62.65 / 9.241 |
| `ff_125c_2.97v` | 63.10 | 62.48 | **62.48** | 0.62 | unresolved by capture | 9.314 | 9.274 | **9.274** | 0.040 | pass | no / no | 61.81 / 9.114 | 60.41 / 9.247 |

- Worst SFDR (min over tones): `ss_-40c_2.97v` **61.92 dB**; worst composed ENOB (min over tones): `ss_-40c_2.97v` **9.052 b**. Tone band (bin 115 minus bin 125) over these corners: -0.62 .. +3.64 dB; per-point spread 0.16 .. 3.64 dB.

#### w175 -- 1.75x (0 of 9 corners with both tones)

| corner | SFDR 125 | SFDR 115 | SFDR min | spread | SFDR vs 62 dB | ENOB 125 | ENOB 115 | ENOB min | spread | ENOB vs 9.0 | gmin run / #430 | 1x #943 min SFDR / ENOB | 1x #430 N=64 SFDR / ENOB |
|---|---:|---:|---:|---:|---|---:|---:|---:|---:|---|---|---|---|
| `ss_-40c_2.97v` | incomplete: ; bin 125 uncollected, bin 115 not_submitted | | | | | | | | | | | | -- | 57.96 / 8.734 |
| `ss_27c_2.97v` | incomplete: ; bin 125 not_submitted, bin 115 not_submitted | | | | | | | | | | | | -- | 59.53 / 8.873 |
| `ss_125c_2.97v` | incomplete: ; bin 125 not_submitted, bin 115 not_submitted | | | | | | | | | | | | -- | 61.09 / 8.970 |
| `tt_-40c_2.97v` | incomplete: ; bin 125 uncollected, bin 115 not_submitted | | | | | | | | | | | | -- | 64.37 / 9.173 |
| `tt_27c_2.97v` | incomplete: ; bin 125 uncollected, bin 115 not_submitted | | | | | | | | | | | | -- | 65.45 / 9.433 |
| `tt_125c_2.97v` | incomplete: ; bin 125 uncollected, bin 115 not_submitted | | | | | | | | | | | | -- | 62.58 / 9.120 |
| `ff_-40c_2.97v` | incomplete: bin 125 63.55 dB / 9.306; bin 115 not_submitted | | | | | | | | | | | | -- | 62.06 / 9.184 |
| `ff_27c_2.97v` | incomplete: bin 125 62.68 dB / 9.208; bin 115 not_submitted | | | | | | | | | | | | -- | 62.65 / 9.241 |
| `ff_125c_2.97v` | incomplete: bin 125 60.87 dB / 9.141; bin 115 not_submitted | | | | | | | | | | | | -- | 60.41 / 9.247 |

### 4.2 The governing point, explicitly

At **1.5x**, `ss_-40c_2.97v`: SFDR **61.92 dB** at bin 125 and **65.28 dB** at bin 115. The two tones **straddle the 62 dB row** (0.08 dB below it at bin 125, 3.28 dB above at bin 115), so under the #943 resolution rule the SFDR verdict is **"unresolved by capture"**: this capture cannot say whether the 1.5x cold-ss point meets the row -- the situation #943 found for the 1x baseline at `ss_125c`, now at the governing corner. Composed ENOB is **9.052 / 9.320 b -> min 9.052 b**: both tones are above 9.0, but the 0.052 b margin is covered by the 0.268 b tone spread, so the ENOB verdict is also **"unresolved by capture"**.

Against the 1x two-tone baseline at this point (#943: 58.62 / 60.46 dB, 8.781 / 8.905 b) the per-tone moves are +3.30 dB (bin 125) and +4.82 dB (bin 115) in SFDR and +0.271 / +0.415 b in composed ENOB -- every one positive at both tones, so the **direction** of the move is tone-robust; the bin-125 SFDR move (+3.30 dB) sits inside the tone band this run measures (-0.62..+3.64 dB), so the **size** of the SFDR improvement is at the resolution limit.

At **1.75x** the governing point has no collected tone yet (submitted, running at collection time) -- nothing to read.
### 4.3 Width ordering and the move from 1x

No 1.75x corner has both tones, so **the 1.75x-vs-1.5x ordering is not measured in this record**. For the next increment's convenience only, the single-tone (bin 125) readings where both widths are collected, 1.75x vs 1.5x: `ff_-40c` 63.55 vs 64.23 dB (-0.68), `ff_27c` 62.68 vs 63.02 dB (-0.34), `ff_125c` 60.87 vs 63.10 dB (-2.23); composed ENOB 9.306 vs 9.317, 9.208 vs 9.255, 9.141 vs 9.314 b. Every difference is inside the tone band and #943 Sec. 5 says a single-tone difference is not an ordering (`A2 is not to be run at N = 64 / bin 31 / single tone`); these lines carry no verdict.

Move from 1x at the other three #943 governing points, 1.5x min-over-tones minus 1x min-over-tones: `ss_27c` (bin 125 only so far: 61.74 vs 57.13, +4.61 dB), `ss_125c` 63.31 - 58.59 = **+4.72 dB** / 9.067 - 8.844 = +0.223 b, `ff_125c` 62.48 - 61.81 = **+0.67 dB** / 9.274 - 9.114 = +0.160 b. The `ss_125c` SFDR move (+4.72 dB) clears both the #943 band (+1.85..+4.64) and this run's; the `ff_125c` move (+0.67 dB) does not clear either and is **unresolved by capture**.
## 5. The resolution rule, applied

As #943 Sec. 5 states it, and as `collate.py` applies it mechanically: the per-corner figure is the **min over the tone set** {bin 125, bin 115}, and a pass/fail is claimed only when its margin to the row clears the measured tone **spread** at that point. Per cell: **pass** if min - row > spread; **fail** if neither tone meets the row (SFDR >= 62 dB, composed ENOB > 9.0); otherwise -- the tones straddle the row, or both meet it by a margin the spread covers -- **"unresolved by capture"**, recorded as neither pass nor fail.

The band, re-measured wherever the protocol runs: over the seven complete 1.5x cells, bin 115 minus bin 125 is **-0.62 .. +3.64 dB** (per-point spread 0.16 .. 3.64 dB). That differs from the 1x baseline's band at its four points (+1.85 .. +4.64 dB, all positive): at 1.5x `ff_125c` reads 0.62 dB **lower** at bin 115 than at bin 125, so the sign of the tone-to-tone move is not a fixed property of a corner -- which is the reason the rule reads the spread, not a signed offset. ENOB spreads are 0.004 .. 0.268 b over the same cells.
## 6. Which widths survive this screen

Stated exactly, on what is collected:

- **1.5x -- does not yet survive this screen.** It has **no failing cell**. Of its 7 complete corners, 3 pass both rows (`tt_-40c`, `tt_27c`, `ff_-40c`) and 4 are **unresolved by capture** on at least one: SFDR and ENOB at the governing `ss_-40c` and at `ss_125c`, SFDR at `ff_27c` and `ff_125c`. Two corners (`ss_27c`, `tt_125c`) are incomplete. A width survives when all nine corners pass both rows under the resolution rule; the question is open, not answered either way.
- **1.75x -- not evaluated.** Three single-tone (bin 125) points are collected (`ff_-40c`, `ff_27c`, `ff_125c`: 63.55 / 62.68 / 60.87 dB, 9.306 / 9.208 / 9.141 b); no corner has both tones, so no verdict cell exists.

Neither width can be adopted, ratified or recommended on this record. The screen needs the remaining 17 corner-jobs (Sec. 7) before the sentence "which widths survive" can be written; the resume procedure below is the whole of that work.

## 7. Fleet record (why this is partial)

36 single-unit jobs, each 1232-1529 s on a c7i.4xlarge Spot instance. In the 2 h 20 min this step had, the fleet launched **25 of them** (receipts `launched_at` 18:47 .. 21:02 UTC) and 19 had been collected when the record was closed. What set the pace was not the simulation but **capacity**: the fleet's shared vCPU budget and concurrency cap (`BATCH_MAX_VCPU=224`, other sweeps running on the same fleet throughout) refused launches, and every `--wait-for-capacity 600` wait held the sequential `submit.sh` loop for minutes at a time -- the first six launches alone took 52 minutes. On top of that, the provision script's AWS calls failed intermittently from this host (EC2 instance-metadata timeouts, S3 `status.json` / `job.json` read failures, `describe-instances` throttling); `submit.sh`'s per-request retries absorb those, but two requests (`w150-t115-ss--40c`, `w150-t115-ss-27c`) exhausted their first pass on them and were submitted by a targeted second pass (`submit.sh <name> ...`).

Two job-level events: **one Spot interruption** at 442 s (`klt-sim-facb6c467259`, `w150-t125-tt-125c-2p97v`) -- attaching to an interrupted job waits out the 1800 s grace, so it is left for `--resume` on the same `-o` directory (or a fresh receipt); and **one attach lesson**: the first job was submitted before `PDK_ROOT` was exported, and `--attach` re-derives the staged-netlist digest from the include path the client resolves *now*, so that job attaches only with `PDK_ROOT` unset (`batch_netlist_digest_mismatch` otherwise). Every other job was submitted and attached with `PDK_ROOT=~/.ciel`. The 0.10.10 client ran against the 0.10.0 runner with `runner_compatibility: match` and `models.pdk` stamp `match` on every collected point; no `runner_version_check` relaxation was needed.

## 8. Not done / limits

- **Partial grid**: 19 of 36 corner-jobs. No full-grid verdict; 1.75x is essentially unmeasured (three single-tone points). This record does not answer #1347's question; it lands the tooling and the first measured cells.
- **Netlist-level width scaling**: the parasitic network is the 1x layout's. A real re-layout at either width moves routing parasitics and the loads on neighbouring nodes; the junction areas of the 36 scaled cards follow the extractor's `1.1U * W` / `2W + 2.2U` convention (the conservative reading, Sec. 2), not a drawn diffusion.
- **The 1x reference is uneven**: the two-tone N = 256 baseline exists only at the four #943 governing points; at the other five corners the only 1x figure is #430's N = 64 / bin 31 capture, which #943 measured as unresolved against the tone band. The two-tone 27-point re-take #943 decided on (46 jobs) has not run, so the width-vs-1x deltas at those five corners are context only.
- **One tone pair**. The band here (-0.62 .. +3.64 dB) differs from the 1x baseline's (+1.85 .. +4.64 dB) and includes a negative value; whether a third tone narrows it is unmeasured, as in #943.
- The gmin-stepping-flagged corners (`tt_-40c`, `tt_27c`, `ff_-40c`, `ff_27c`) are carried, not dropped -- the #430 flag set, unchanged by the width (Sec. 3).
- No decoder-error (`decerr_*`) columns (the runner `expr` gap #935 documented); the `error` / exit-4 status is that gap only.
- Raw logs are **not** in the artifact store; `points.json` carries their full SHA-256, and storing them from a rostered identity remains #943's open follow-up.
- ngspice 47 on the runner vs 46 for the #430 baseline (as #935 / #943).

## Reproducing / resuming this record

```
# PDK: ~/.ciel/gf180mcuD at open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7 (the repo pin)
python3 sim/adc-enob-fft/investigations/20261221-issue-1347-data/setup_variants.py
python3 sim/adc-enob-fft/investigations/20261221-issue-1347-data/build_requests.py
python3 -m unittest sim.tests.test_issue1347_width_variants
export PDK_ROOT=~/.ciel
bash sim/adc-enob-fft/investigations/20261221-issue-1347-data/submit.sh   # skips every request that already has a receipt
bash sim/adc-enob-fft/investigations/20261221-issue-1347-data/collect.sh   # attaches every terminal job that has no report yet
python3 sim/adc-enob-fft/investigations/20261221-issue-1347-data/collate.py  # regenerates points.{json,md} and screen.{json,md}
```

`collate.py` writes every one of the 36 slots: `collected`, `uncollected` (a receipt exists, no report yet -- running, queued, interrupted) or `not_submitted`. A published point whose report is not on this host keeps its `points.json` row, so a fresh checkout can resume by attaching only the new jobs. The script writes nothing if a published point would be lost or its receipt no longer matches, or if a report's job id or executed PDK stamp is not the receipt's job and the `sim/toolchain.json` pin. Attach with `PDK_ROOT` exported (the first job excepted, Sec. 7): the PDK may then be on a different path, the report carries that host's body digest, and the collator accepts it only when klt marked the staged inputs verified against the worker or the submit receipt. The single interrupted job, `w150-t125-tt-125c-2p97v` (`klt-sim-facb6c467259`), needs `--resume` on the same `-o` directory or a fresh `submit.sh` pass after its receipt is moved aside.
