# Issue #1434 -- the extracted ENOB/SFDR re-take on the current extraction, before/after

The extracted ENOB/SFDR campaign (`sim/adc-enob-fft/`) was re-run on the batch fleet
after the extracted deck had been regenerated from parasitics record
`layout/adc-top/parasitics/records/20261227-181227-015a77f8.md` (nothing had been
re-simulated: `layout/adc-top/README.md`, "What this made stale"). The spectral
figures below are `sim/tools/fft_record_delta.py` output over the two records' own
stored logs -- each log re-hashed against its record's artifact manifest before a
single figure is read -- and the scalar columns are `sim/tools/schematic_vs_extracted.py`
output with its labels left as printed (both sides are extracted, so its `--schematic`
slot holds the superseded record). Nothing is transcribed by hand; each block's command
is printed above it.

| | superseded record | re-take record |
|---|---|---|
| record | `20261123-074332-78a2985` (**dirty tree**, 27/27) | `20261228-041442-a70a81e` (clean tree at `a70a81e0`, 27/27, `Supersedes: 20261123-074332-78a2985`) |
| extraction | `20261121-133413-c352cac` (ADC_TOP 1392 devices, 3520 parasitic R + 156 parasitic C, sum-R 151455.76 ohm, sum-C 6626.946 fF) | `20261227-181227-015a77f8` (same device and parasitic counts, sum-R 135575.41 ohm, sum-C 6682.77 fF) |
| deck sha256 | `5865e66660927f1ce4577a7c880cae89546bc6ed889c15b089b05c730ada1d66` | `d9a196fa4268965921e34b5b574e9048314686d6a5a788c1a4f636ad7b88c69f` |
| fleet jobs | `klt-sim-f047d6c76e5d` / `klt-sim-0d6162dd4c4c` / `klt-sim-014758a81ae4` (m7i.4xlarge spot, core-derived width 8, runner klt 0.9.0) | `klt-sim-5de23e72af67` / `klt-sim-bb3c010f8fcf` / `klt-sim-24f736b442a3` (m6i.4xlarge spot, `--max-workers 4 --mem-per-worker-mb 4096`, runner klt 0.10.0) |
| wall | 1039.47 s | 2429.23 s |

Both: the same unmodified `tb.json`, the same 27-point `tt`/`ss`/`ff` x -40/27/125 C x
2.97/3.30/3.63 V grid (`--corners tt ss ff`), 64 samples at coherent bin 31 (484375 Hz)
with no window, so every figure is comparable corner for corner. Runner klt 0.10.0 with
`runner_compatibility: match` on every job; client klt 0.10.14.dev1524+g726c726c001a.

**How this run was scheduled, and what that does not change.** The re-take's worker pool
was bounded with `--max-workers 4 --mem-per-worker-mb 4096` (issue #1445, PR #1446): the
first attempt at this grid, on 2026-12-27, had its 3.63 V member OOM-killed on 3 of 9
units at the core-derived width 8 on a 32 GiB `c7i.4xlarge`. Every re-take job below
reports `requested_max_workers: 4` and `worker_max_workers: 4`. The width is a
scheduling knob: it changes how many `ngspice` share an instance, not any unit's deck,
budget or result (PR #1446 A/B'd every measured value at widths 1, 3 and 8 on
`smoke-sar-bias`: identical). A single-corner runner probe preceded the grid
(`klt-sim-27ffc5c2a39f`, `c7i.4xlarge` spot, `tt_27c_3.30v`, 1 unit in 385 s, pass).

**Fleet-infrastructure trail (re-submitted and documented).** A first grid on 2026-12-28
(work dir `20261228-031121-03464cb`, git `03464cbc`, `--max-in-flight 2`; **not
recorded**) completed its 2.97 V and 3.30 V members (`klt-sim-463a89a23612`,
`klt-sim-dbe39fb59a68`: 9/9 pass each, `m6i.4xlarge` spot, width 4, ~1670 s each), but
its 3.63 V member `klt-sim-1af124a20a3a` was accepted at 03:42:25Z and never issued an
instance: `pending`, `never_started: true`, klt's own diagnostic "no status.json after
1979s ... it may never run", while other sweeps' jobs launched every minute. That is
klayout-tools#10053 -- infrastructure, not a result. It was cancelled by hand at 04:14Z
after 33 min and the whole grid was re-submitted with all three members in flight
(`--max-in-flight 3`). The first grid's figures are not a record and are not cited
anywhere in this file.


## 1. Composed ENOB and SFDR, per corner

```
$ python3 sim/tools/fft_record_delta.py --baseline 20261123-074332-78a2985 --retake 20261228-041442-a70a81e \
      --baseline-logs <20261123-074332-78a2985 restored from its manifest> --retake-logs <20261228-041442-a70a81e likewise>
# adc-enob-fft: baseline vs re-take (both computed from stored logs)

- baseline record: `20261123-074332-78a2985` -- 27 log(s), every sha256 verified against `manifests/artifacts/adc-enob-fft-20261123-074332-78a2985.manifest.json`
- re-take record: `20261228-041442-a70a81e` -- 27 log(s), every sha256 verified against `manifests/artifacts/adc-enob-fft-20261228-041442-a70a81e.manifest.json`
- re-take Supersedes chain: 20261123-074332-78a2985 -> 20261123-071902-3703e3a -> 20261105-125230-b281aa8
- shared corners (27): `ff_-40c_2.97v`, `ff_-40c_3.30v`, `ff_-40c_3.63v`, `ff_125c_2.97v`, `ff_125c_3.30v`, `ff_125c_3.63v`, `ff_27c_2.97v`, `ff_27c_3.30v`, `ff_27c_3.63v`, `ss_-40c_2.97v`, `ss_-40c_3.30v`, `ss_-40c_3.63v`, `ss_125c_2.97v`, `ss_125c_3.30v`, `ss_125c_3.63v`, `ss_27c_2.97v`, `ss_27c_3.30v`, `ss_27c_3.63v`, `tt_-40c_2.97v`, `tt_-40c_3.30v`, `tt_-40c_3.63v`, `tt_125c_2.97v`, `tt_125c_3.30v`, `tt_125c_3.63v`, `tt_27c_2.97v`, `tt_27c_3.30v`, `tt_27c_3.63v`
- composition (table 1): `analyze_fft.py` with `--sigma-extra-lsb 0.0488` at every corner
- fail rule: ENOB at or below 9.0 bits fails `> 9.0`; SFDR below 62 dB fails `>= 62`; delta = re-take minus baseline

## 1. Composed ENOB (one noise figure) and SFDR, per corner

| corner-id | baseline ENOB composed | re-take ENOB composed | delta ENOB | baseline SFDR dB | re-take SFDR dB | delta SFDR dB |
|---|---|---|---|---|---|---|
| `ff_-40c_2.97v` | 9.305 | 9.270 | −0.036 | 64.41 | 65.85 | +1.43 |
| `ff_-40c_3.30v` | 9.100 | 9.293 | +0.193 | 62.34 | 65.68 | +3.34 |
| `ff_-40c_3.63v` | 9.054 | 9.020 | −0.034 | 61.63 | 61.30 | −0.33 |
| `ff_125c_2.97v` | 9.120 | 9.451 | +0.332 | 62.09 | 66.89 | +4.80 |
| `ff_125c_3.30v` | 9.069 | 9.234 | +0.165 | 62.47 | 64.55 | +2.08 |
| `ff_125c_3.63v` | 9.076 | 9.124 | +0.048 | 60.67 | 63.48 | +2.80 |
| `ff_27c_2.97v` | 9.251 | 9.251 | +0.000 | 64.52 | 64.50 | −0.01 |
| `ff_27c_3.30v` | 9.137 | 9.198 | +0.061 | 63.74 | 62.78 | −0.96 |
| `ff_27c_3.63v` | 8.948 | 9.319 | +0.371 | 60.28 | 63.71 | +3.43 |
| `ss_-40c_2.97v` | 9.091 | 9.141 | +0.050 | 60.68 | 60.44 | −0.24 |
| `ss_-40c_3.30v` | 9.533 | 9.615 | +0.081 | 69.62 | 68.97 | −0.66 |
| `ss_-40c_3.63v` | 9.393 | 9.247 | −0.147 | 65.19 | 65.50 | +0.31 |
| `ss_125c_2.97v` | 9.309 | 9.213 | −0.096 | 61.70 | 61.27 | −0.43 |
| `ss_125c_3.30v` | 9.579 | 9.358 | −0.220 | 66.93 | 63.32 | −3.61 |
| `ss_125c_3.63v` | 9.198 | 9.413 | +0.215 | 63.92 | 65.56 | +1.63 |
| `ss_27c_2.97v` | 9.264 | 9.246 | −0.018 | 61.19 | 63.59 | +2.40 |
| `ss_27c_3.30v` | 9.542 | 9.473 | −0.069 | 67.13 | 68.88 | +1.76 |
| `ss_27c_3.63v` | 9.366 | 9.343 | −0.023 | 64.30 | 66.54 | +2.25 |
| `tt_-40c_2.97v` | 9.746 | 9.282 | −0.464 | 65.48 | 66.90 | +1.42 |
| `tt_-40c_3.30v` | 9.117 | 9.328 | +0.211 | 62.33 | 65.56 | +3.23 |
| `tt_-40c_3.63v` | 9.044 | 9.276 | +0.233 | 62.04 | 65.46 | +3.42 |
| `tt_125c_2.97v` | 9.189 | 9.453 | +0.264 | 65.29 | 64.40 | −0.89 |
| `tt_125c_3.30v` | 9.382 | 9.490 | +0.108 | 66.57 | 65.69 | −0.88 |
| `tt_125c_3.63v` | 8.924 | 9.597 | +0.673 | 60.42 | 64.52 | +4.10 |
| `tt_27c_2.97v` | 9.350 | 9.426 | +0.075 | 66.02 | 65.41 | −0.60 |
| `tt_27c_3.30v` | 9.269 | 9.314 | +0.045 | 63.82 | 65.82 | +2.00 |
| `tt_27c_3.63v` | 9.144 | 9.262 | +0.118 | 62.99 | 64.98 | +1.99 |

- ENOB worst: baseline 8.924 bits (`tt_125c_3.63v`) -> re-take 9.020 bits (`ff_-40c_3.63v`); at or below 9.0: baseline 2 of 27, re-take 0 of 27
- largest per-corner ENOB move: +0.673 bits (`tt_125c_3.63v`); corners moving at all (|delta| >= 0.0005): 26 of 27
- corners whose ENOB fail state changed: `ff_27c_3.63v`, `tt_125c_3.63v`
- SFDR worst: baseline 60.28 dB (`ff_27c_3.63v`) -> re-take 60.44 dB (`ss_-40c_2.97v`); below 62: baseline 7 of 27, re-take 3 of 27
- largest per-corner SFDR move: +4.80 dB (`ff_125c_2.97v`); corners moving at all (|delta| >= 0.005): 27 of 27
- corners whose SFDR fail state changed: `ff_125c_3.63v`, `ff_27c_3.63v`, `ss_27c_2.97v`, `tt_125c_3.63v`

## 2. Composed ENOB (per-corner composition, `compose_enob_by_corner.py`: same-corner comparator noise + same-T kT/C), per corner

| corner-id | baseline ENOB composed | re-take ENOB composed | delta ENOB |
|---|---|---|---|
| `ff_-40c_2.97v` | 9.311 | 9.275 | −0.036 |
| `ff_-40c_3.30v` | 9.105 | 9.299 | +0.194 |
| `ff_-40c_3.63v` | 9.058 | 9.024 | −0.034 |
| `ff_125c_2.97v` | 9.120 | 9.451 | +0.331 |
| `ff_125c_3.30v` | 9.069 | 9.234 | +0.165 |
| `ff_125c_3.63v` | 9.076 | 9.124 | +0.048 |
| `ff_27c_2.97v` | 9.254 | 9.254 | +0.000 |
| `ff_27c_3.30v` | 9.140 | 9.201 | +0.061 |
| `ff_27c_3.63v` | 8.950 | 9.322 | +0.372 |
| `ss_-40c_2.97v` | 9.096 | 9.146 | +0.050 |
| `ss_-40c_3.30v` | 9.542 | 9.625 | +0.083 |
| `ss_-40c_3.63v` | 9.401 | 9.253 | −0.148 |
| `ss_125c_2.97v` | 9.312 | 9.216 | −0.096 |
| `ss_125c_3.30v` | 9.583 | 9.361 | −0.222 |
| `ss_125c_3.63v` | 9.200 | 9.416 | +0.216 |
| `ss_27c_2.97v` | 9.269 | 9.251 | −0.018 |
| `ss_27c_3.30v` | 9.550 | 9.480 | −0.070 |
| `ss_27c_3.63v` | 9.372 | 9.348 | −0.024 |
| `tt_-40c_2.97v` | 9.758 | 9.288 | −0.470 |
| `tt_-40c_3.30v` | 9.122 | 9.335 | +0.213 |
| `tt_-40c_3.63v` | 9.048 | 9.282 | +0.234 |
| `tt_125c_2.97v` | 9.190 | 9.455 | +0.265 |
| `tt_125c_3.30v` | 9.384 | 9.492 | +0.108 |
| `tt_125c_3.63v` | 8.925 | 9.600 | +0.675 |
| `tt_27c_2.97v` | 9.355 | 9.431 | +0.076 |
| `tt_27c_3.30v` | 9.274 | 9.319 | +0.045 |
| `tt_27c_3.63v` | 9.148 | 9.266 | +0.118 |

- ENOB worst: baseline 8.925 bits (`tt_125c_3.63v`) -> re-take 9.024 bits (`ff_-40c_3.63v`); at or below 9.0: baseline 2 of 27, re-take 0 of 27
- largest per-corner ENOB move: +0.675 bits (`tt_125c_3.63v`); corners moving at all (|delta| >= 0.0005): 26 of 27
- corners whose ENOB fail state changed: `ff_27c_3.63v`, `tt_125c_3.63v`
```

## 2. The capture-validity scalars the record itself carries

```
$ python3 sim/tools/schematic_vs_extracted.py adc-enob-fft --schematic 20261123-074332-78a2985 --extracted 20261228-041442-a70a81e \
      --only code_max code_min vref_droop_mv
# adc-enob-fft: schematic vs extracted

- schematic record: `20261123-074332-78a2985`
- extracted record: `20261228-041442-a70a81e`
- shared corners (27): `ff_-40c_2.97v`, `ff_-40c_3.30v`, `ff_-40c_3.63v`, `ff_125c_2.97v`, `ff_125c_3.30v`, `ff_125c_3.63v`, `ff_27c_2.97v`, `ff_27c_3.30v`, `ff_27c_3.63v`, `ss_-40c_2.97v`, `ss_-40c_3.30v`, `ss_-40c_3.63v`, `ss_125c_2.97v`, `ss_125c_3.30v`, `ss_125c_3.63v`, `ss_27c_2.97v`, `ss_27c_3.30v`, `ss_27c_3.63v`, `tt_-40c_2.97v`, `tt_-40c_3.30v`, `tt_-40c_3.63v`, `tt_125c_2.97v`, `tt_125c_3.30v`, `tt_125c_3.63v`, `tt_27c_2.97v`, `tt_27c_3.30v`, `tt_27c_3.63v`
- per-corner verdicts (read from the records, not recomputed): schematic ['PASS'], extracted ['PASS']
- corners whose verdict CHANGED schematic -> extracted: none

| measurement | schematic worst | extracted worst | delta (worst) | delta % | max per-corner delta |
|---|---|---|---|---|---|
| `code_max` | 990 (`ff_-40c_2.97v`) | 990 (`ff_-40c_2.97v`) | +0 | +0 | 0 |
| `code_min` | 34 (`ss_125c_2.97v`) | 34 (`ss_125c_2.97v`) | +0 | +0 | 0 |
| `vref_droop_mv` | 4.89467 (`ss_125c_3.63v`) | 4.89618 (`ss_125c_3.63v`) | +0.00151 | +0.03085 | 0.04023 |
```

## 3. What moved, and what the moves do and do not say

Read with §1 and §2 open. ENOB below is the row's own composition (§2,
`compose_enob_by_corner.py`); the one-figure composition (§1) agrees with every
statement to within 0.005 bits (worst 9.020 bits at the same corner).

- **ENOB `> 9.0`: FAIL -> PASS on the governing extracted record, by a margin
  that must be read with the capture.** Worst composed ENOB goes 8.925 bits
  (`tt_125c_3.63v`, dirty-tree baseline) -> **9.024 bits (`ff_-40c_3.63v`)**,
  and the corners at or below 9.0 go **2 of 27 -> 0 of 27** (`ff_27c_3.63v`
  8.950 -> 9.322 and `tt_125c_3.63v` 8.925 -> 9.600 both clear it). The pass
  margin at the new worst corner is **0.024 bits (0.27 %)**. That is smaller
  than the tone sensitivity this campaign has measured on a sibling capture
  (#1347: a 0.32-bit / 3.64 dB band across two tones on the same deck family),
  so the pass belongs to *this* ratified capture (64 samples, bin 31, no
  window) and must not be read as 0.024 bits of design margin. It is the
  ratified testbench's result and is reported as such; it is not smoothed
  into a stronger claim. The schematic side is unchanged and still FAILs
  (8.506 bits at `ss_125c_2.97v`, 2 of 9).
- **SFDR `>= 62 dB`: still FAIL, with fewer failing corners and a slightly
  worse worst value.** Worst SFDR goes 60.28 dB (`ff_27c_3.63v`) -> **60.44 dB
  (`ss_-40c_2.97v`)**: the worst *corner* moves from hot `ff` to cold `ss`,
  and the worst *value* is 0.16 dB worse, so the shortfall against the row is
  1.72 -> **1.56 dB**. Corners below 62 dB go **7 of 27 -> 3 of 27**: the
  three that remain are `ss_-40c_2.97v` (60.44), `ss_125c_2.97v` (61.27) and
  `ff_-40c_3.63v` (61.30, which entered the failing set: 61.63 -> 61.30); the
  four that clear it are `ff_27c_3.63v` (60.28 -> 63.71), `tt_125c_3.63v`
  (60.42 -> 64.52), `ff_125c_3.63v` (60.67 -> 63.48) and `ss_27c_2.97v`
  (61.19 -> 63.59). All four sit at 2.97 V or 3.63 V, the two supply rails
  that carry every remaining failure too.
- **Every corner moves, and the moves are not one-directional.** Per-corner
  ENOB moves span **-0.470 ... +0.675 bits** (largest: `tt_125c_3.63v`;
  26 of 27 corners move, `ff_27c_2.97v` alone reproduces to three decimals)
  and SFDR moves span **-3.61 ... +4.80 dB** (larger: `ff_125c_2.97v`; smaller:
  `ss_125c_3.30v`; 27 of 27 move). ENOB improves at 17 corners and degrades at
  9; SFDR improves at 17 and degrades at 10. A move that goes both ways across a
  grid is what a small parasitic change does to a converter whose distortion
  sits at the 1-LSB level: the per-sample codes differ from the baseline at
  **12 to 30 of the 64 samples at every corner** -- 556 of the 1728 samples,
  555 by exactly 1 LSB and one by 2 -- and a 64-point windowless FFT turns a few such flips into
  tenths of a bit. The static picture did not move: `code_max`, `code_min` are
  identical at every corner and `vref_droop_mv` moves +0.03 % at worst (the record-derived
  block above).
- **Attribution.** Between the two records the extracted deck changed
  (sum-R 151455.76 -> 135575.41 ohm, -10.5 %; sum-C 6626.946 -> 6682.77 fF,
  +0.8 %; same 1392 devices and 3520 R + 156 C counts) and so did the klt
  toolchain that ran it (runner 0.9.0 / client 0.9.3 -> runner 0.10.0 / client
  0.10.14; worker width 8 -> 4). Engine (ngspice-47) and PDK (open_pdks
  `f6eeac7`) are the same on both sides. PR #1446 A/B'd the pool width on
  measured values and found it inert, but no run here isolates the toolchain
  change from the layout change on *this* deck, so the moves are attributed to
  "the current extraction as run today", not to parasitics alone. One run per
  side: whether any individual corner's move reproduces is unmeasured.
- **Nothing was changed to obtain these figures.** Same `tb.json`, same deck
  bytes as committed, same grid and tone, no spec value or limit touched. The
  ENOB verdict change and the SFDR fail-count change are carried into
  `sim/characterization-summary.md`'s two rows and `sim/extracted-delta-summary.md`
  §4.16; the records themselves say PASS only for capture validity.
