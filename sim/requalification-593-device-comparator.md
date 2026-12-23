# Device and comparator re-qualification under open_pdks f6eeac7

Issue #593 covers 18 experiment directories in the #515 PDK re-qualification.
Seventeen have measurements under the pinned open_pdks revision
`f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` as of 2026-12-23. The retired
comparator PEX experiment accounts for the eighteenth directory.

## Measurements on the pinned PDK

| Experiment | Child issue | Recorded result | Measurement record |
|---|---|---|---|
| `device-cdac-cap` | #599 | PASS | [20261126-223814-c0e9a48](device-cdac-cap/records/20261126-223814-c0e9a48.md) |
| `device-comparator-flicker-noise` | #599 | PASS | [20261126-224110-6808a6a](device-comparator-flicker-noise/records/20261126-224110-6808a6a.md) |
| `device-comparator-gm-id` | #599 | PASS | [20261126-223400-5188a25](device-comparator-gm-id/records/20261126-223400-5188a25.md) |
| `device-mismatch-mc` | #599 | PASS | [20261126-224321-01ac126](device-mismatch-mc/records/20261126-224321-01ac126.md) |
| `device-switch-charge-injection` | #599 | PASS | [20261126-223612-b864f6e](device-switch-charge-injection/records/20261126-223612-b864f6e.md) |
| `device-switch-leakage` | #599 | PASS | [20261126-222336-51b6bb1](device-switch-leakage/records/20261126-222336-51b6bb1.md) |
| `device-switch-ron` | #599 | PASS (schematic) | [20261126-222612-2a6a335](device-switch-ron/records/20261126-222612-2a6a335.md) |
| `comparator-kickback` | #600 | PASS | [20261116-050139-42785df](comparator-kickback/records/20261116-050139-42785df.md) |
| `comparator-offset` | #600 | PASS | [20261020-212041-fe5ceca](comparator-offset/records/20261020-212041-fe5ceca.md) |
| `comparator-offset-gof` | #593 | PASS | [20261223-105717-e393bd5](comparator-offset-gof/records/20261223-105717-e393bd5.md) |
| `comparator-offset-mc` | #593 | PASS | [20261223-110957-a72fd97](comparator-offset-mc/records/20261223-110957-a72fd97.md) |
| `comparator-preamp-noise` | #609 | PASS | [20261108-031240-6ba19f6](comparator-preamp-noise/records/20261108-031240-6ba19f6.md) |
| `comparator-regeneration` | #600 | PASS (schematic) | [20261020-212335-05bb9f5](comparator-regeneration/records/20261020-212335-05bb9f5.md) |
| `cdac-bit-settling` | #601 | PASS | [20261123-071939-3703e3a](cdac-bit-settling/records/20261123-071939-3703e3a.md) |
| `top-plate-cpar` | #601 | PASS | [20261105-061018-e5489fc](top-plate-cpar/records/20261105-061018-e5489fc.md) |
| `smoke-sar-bias` | #601 | PASS | [20261105-050948-bca53f9](smoke-sar-bias/records/20261105-050948-bca53f9.md) |
| `adc-block-pex` | #601 | 468/468 delta checks passed | [20261123-074242-78a29859](adc-block-pex/records/20261123-074242-78a29859.md) |

The extracted `device-switch-ron` record from #940 also used `f6eeac7`.
It reports a 9.737% supply-axis spread for `ron_t_max` against the
manifest's 10% floor. Its clean-tree retake landed as
[20261127-000612-fcd059f](device-switch-ron/records/20261127-000612-fcd059f.md)
(PR #1073, issue #1066), with all 24 measurements identical at 45 corners.
[Extracted switch record](device-switch-ron/records/20261123-072950-78a2985.md)

## Comparator offset measurements (2026-12-23)

| Experiment | Coverage | Fleet job | Record | Supersedes |
|---|---|---|---|---|
| `comparator-offset-gof` | `tt`, 27 °C, three supplies, 300 draws each | `klt-sim-cf77318051b3` | [20261223-105717-e393bd5](comparator-offset-gof/records/20261223-105717-e393bd5.md) | `20260806-233111-56be937` |
| `comparator-offset-mc` | Five processes × three temperatures × three supplies, 150 draws each | `klt-sim-915383d01638` | [20261223-110957-a72fd97](comparator-offset-mc/records/20261223-110957-a72fd97.md) | `20260816-050001-d002e66` |

Both grids ran by batch deck transport from clean trees (`e393bd5b` and
`a72fd970`), one verbatim deck per point, with the launcher's pinned PDK
staged beside it. The runner was klt 0.10.0 (match) on ngspice 47. Each
record names the PDK store bundle that placed the launcher's tree. All 48
points passed. The logs, decks and klt reports are in the artifact store:
9 objects for goodness of fit and 93 for Monte Carlo. `klt artifact verify`
passes for both manifests.

### Old to new

**The draw sequence follows the host platform.** `setseed 20260801` gives
the same draws on Linux hosts across ngspice 46 and 47 and across open_pdks
`c6d73a3` and `f6eeac7`. The two macOS-host records drew a different
sequence: their draws correlate 0.01 to 0.05 with the Linux ones. Within
each platform the two benches share the sequence. The first 150 goodness-of-
fit draws equal the Monte Carlo draws at `tt_27c_3.30v`.

| Prior record | Host, engine, PDK | Tree | Offset sigma | Mean offset | Against the new record |
|---|---|---|---|---|---|
| Monte Carlo `20260806-233042-56be937` | Linux, ngspice 46, `c6d73a3` | dirty | 1.17923–1.19478 mV | 146.69–151.22 µV | Identical: all 13 fields at 45 corners, largest difference 0 |
| Monte Carlo `20260801-035221-90d7e67` | Linux, ngspice 46, `c6d73a3` | clean | 1.17926–1.19477 mV over 38 of 45 points | 146.7–151.2 µV | Seven points errored there, including both cold corners that govern CMRR |
| Monte Carlo `20260816-050001-d002e66` (superseded) | macOS, ngspice 47, `c6d73a3` | clean | 1.27899–1.28089 mV | −31.76 to −29.01 µV | Sigma −7.82% to −6.65%, mean −6.96%; 0.85 combined standard errors |
| Goodness of fit `20260806-233111-56be937` (superseded) | Linux, ngspice 46, `c6d73a3` | dirty | 1.19920–1.19937 mV | 35.95–36.05 µV | Identical: every draw and all seven measurements at three supplies |
| Goodness of fit `20260801-093644-c033611` | macOS, ngspice 46, `c6d73a3` | clean | 1.18934 mV | 106.70 µV | Sigma +0.83%; a different 300-draw sample |

Against the superseded Monte Carlo record, at 45 matching corners:

| Measurement | Superseded `20260816-050001-d002e66` | New `20261223-110957-a72fd97` | Change |
|---|---|---|---|
| `sig_vos_mv` | 1.27899–1.28089 | 1.17923–1.19478 | −7.82% to −6.65% |
| `vos_3sig_lsb` | 1.19061–1.19237 | 1.09774–1.11222 | −7.82% to −6.65% |
| `avt_back_mv_um` | 7.46704–7.47812 | 6.88463–6.97542 | −7.82% to −6.65% |
| `mean_vos_uv` | −31.76 to −29.01 | 146.69–151.22 | Both within 1.6 standard errors of zero (97 µV) |
| `av_mean` | 10.0217–22.5094 | 10.087–22.4889 | −0.16% to +0.91% |
| `ptail_anchor_mv` | 613.734–936.304 | 611.861–934.420 | −0.33% to −0.20% |
| `sig_dvos_dn_uv` | 0.111214–0.792676 | 0.0997039–2.95871 | See the CMRR table |
| `sig_dvos_up_uv` | 0.108365–0.875414 | 0.0968825–2.79622 | See the CMRR table |

A sigma estimated from 150 draws carries a 5.77% standard error, so the
6.96% sigma move is 0.85 standard errors of the difference. Every change in
that table is a platform difference, not a PDK one: against the Linux
record `20260806-233042-56be937` all 13 fields are identical, gain and
tail-node anchor included. The testbench fragment is byte-identical to the
superseded record's (sha256 `6e353485...`).

**Goodness of fit.** `testbench/analyze_gof.py` on the stored logs gives:

| Supply | Draws | Offset sigma (sample) | Shapiro-Wilk W / p | Anderson-Darling statistic / 5% critical value |
|---|---|---|---|---|
| 2.97 V | 300 | 1.20120 mV | 0.9916 / 0.085 | 0.806 / 0.750 |
| 3.30 V | 300 | 1.20123 mV | 0.9916 / 0.085 | 0.806 / 0.750 |
| 3.63 V | 300 | 1.20137 mV | 0.9916 / 0.085 | 0.805 / 0.750 |

Shapiro-Wilk does not reject normality. Anderson-Darling crosses its 5%
critical value and stays under the 2.5% value (0.871). The population is
light-tailed: skew +0.17, excess kurtosis +0.06, 22 draws beyond 2σ against
13.7 expected and 2 beyond 2.5σ against 3.7 expected. Light extreme tails
are the conservative direction for a 3σ bound. The figures in
`spec/monte-carlo-methodology-memo.md` §3.2 (0.9936 / 0.230 and
0.391 / 0.750) come from the macOS record and do not describe this
population. Issue #1369 tracks the disposition.

**Differential CMRR.** Recalculated from the new record's common-mode step
deltas over ±50 mV, worst over the 45 points:

| Quantity | Superseded `20260816-050001-d002e66` | New `20261223-110957-a72fd97` |
|---|---|---|
| Systematic Δoffset, worst mean step delta | 0.0615 µV (`ss_-40c_3.63v`) | 0.524 µV (`ss_-40c_3.63v`, high side) |
| Implied CMRR, systematic | 118.2 dB | **99.6 dB** |
| 3σ mismatch Δoffset, worst 3 × sigma | 2.626 µV (`ss_-40c_3.63v`) | 8.876 µV (`sf_-40c_3.30v`, low side) |
| Implied CMRR, 3σ mismatch | 85.6 dB | **75.0 dB** |
| Margin to ≥ 60 dB | ≥ 25.6 dB | ≥ 15.0 dB |
| Margin to ≥ 65 dB stretch | ≥ 20.6 dB | ≥ 10.0 dB |
| Verdict | PASS | PASS |

The 3σ figure is set by two cold corners. At `sf_-40c_3.30v`, 8 low-side
and 10 high-side draws of 150 exceed 5 µV (largest 18.5 µV). At
`ss_-40c_3.63v`, 8 high-side draws exceed 5 µV (largest 20.4 µV). The other
43 points have none, and their median step sigma of 0.147 µV alone would
imply 101 dB. The same two corners govern on the superseded record. The
direct ±100 mV measurement remains not performed; this is a linear
extrapolation from the ±50 mV band, as before.

**Tolerance.** No measurement left a manifest check band or a ratified
bound. Offset sigma is inside 0.6 to 2.1 mV, 3σ offset peaks at 1.112 LSB
against the manifest's 1.75 LSB, and CMRR clears both targets. The one
criterion that moved is the methodology memo's goodness-of-fit statement,
now tracked in #1369. No decision record is needed for the CMRR move.

**Not rebuilt.** The derived yield record
[20260816-050504-66a0e2e](comparator-offset-mc/records/20260816-050504-66a0e2e.md)
still derives from the superseded record's samples. Rebuilding it from the
new record belongs to #654 and #655.

## Exceptions

- **Comparator PEX.** Its only record documents a structural error before
  measurement (klayout-tools#1030). Commit `662f0a9f` retired the
  comparator-only runner. [Error record](comparator-pex/records/20260815-230715-56fbe50.md)
- **Extracted comparator regeneration.** Only the schematic variant is
  counted above. The extracted driver invokes local ngspice twice per
  point across a 45-point grid and writes working files. Re-qualification
  requires a fleet execution path and an evidence-record writer for this
  driver. [Extracted record](comparator-regeneration/records/20260814-215626-f613571.md)
  · [Driver](../layout/adc-top/parasitics/measure_extracted_regeneration.py)
