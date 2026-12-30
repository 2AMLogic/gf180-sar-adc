# Issue #1319 — the extracted CDAC T-gate load on the functional gate deck: four-corner select replay and the second 45-point grid

Evidence note for DR-0056 (#1319). Not a `sim/run_corners.py` evidence
record: the record is
[`../records/20261220-045145-1088783.md`](../records/20261220-045145-1088783.md), and
the baseline it is read against is
[`../records/20261210-110820-cc9f63b.md`](../records/20261210-110820-cc9f63b.md).
This file holds the single-corner probe output behind the claims DR-0056
makes, so a reader does not have to take them from prose.

Provenance: two decks. **Baseline** — the committed deck of record `cc9f63b`
at `c2fe001e` (testbench sha256 `3a386afecccf3c537f18bfff5e6681341ceeac3d4ff1e24fbd66a2bc2a1a914c`).
**Loaded** — the same deck with the control-leg load section of DR-0056 at
`10887838` (sha256 `9d823880605146eef320b422387a164718181970d6864e365fd84f2d1cb517d4`):
against the baseline only that section differs, 54 `Xtg_*` instances of the
inlined `ADC_TGATE` leaf
`layout/adc-top/parasitics/reports/20261117-165510-3a3d361/adc_tgate.para.spice`
(sha256 `44e9023872ae42b77b0139abdd4ce8fa46360015806a435fd56aa7fdeb6f9acf`),
`vgcm vcm_tg 0 dc {vdd_val/2}` and `vsubsrc vsubs 0 dc 0`; the controller
gate netlist is unchanged (`sar_ctrl.mcu7t5v0.synth.v` sha256 `69d5e68d…`).
gf180mcuD/open_pdks `f6eeac7`, ngspice-47 (SPARSE 1.3 solver in every log),
default deck options; local single-corner runs on a 22-core worker, one
`ngspice -b` per probe, the four points of each arm concurrent. The two
arms are independent runs. Every probe composes its deck from the committed
tree through `design/sar-logic/flow/probe_code_readout.py`.

## What was run

The committed select replay of #854, once per point per arm, from the
repository root. The baseline arm ran on the worktree at `c2fe001e`; the
loaded arm ran after committing the deck change.

```
out=<scratch>
replay=sim/sar-logic-functional-gates/investigations/20261210-issue-854-select-replay.py
for point in ss_-40c_2.97v ss_-40c_3.30v ss_27c_3.63v sf_125c_2.97v; do
    python3 "$replay" "$point" "$out/$point" &
done; wait
```

Each run writes its composed deck and raw ngspice log to `$out/$point/`.
The replay finds the accepted row with the largest `df_nside` from 1.5 µs
on and reads all 18 leg voltages at that row; for every accepted row within
±0.4 ns it counts the legs above VDD/2 and lists any weight with both legs
above it.

## Part A — the four corners, baseline against loaded deck

| Corner | Fleet max (`cc9f63b`) | Replay max, baseline | Peak time, baseline (µs) | Replay max, loaded | Peak time, loaded (µs) | Rail (V) |
|---|---:|---:|---:|---:|---:|---:|
| `ss_-40c_2.97v` | 9.16026 | 9.16025565 | 2.0008412498 | **9.04803319** | 2.0008412539 | 2.97 |
| `ss_-40c_3.30v` | 9.15974 | 9.15974337 | 2.0007627995 | **9.04624891** | 2.0007628136 | 3.30 |
| `ss_27c_3.63v` | 9.14065 | 9.14065100 | 33.0007808330 | **9.03904554** | 33.0007809670 | 3.63 |
| `sf_125c_2.97v` | 9.12987 | 9.12987078 | 2.0008579219 | **9.04016152** | 2.0008581105 | 2.97 |

The four baseline maxima reproduce the fleet values to six significant
figures, as in part B of
[`20261210-issue-854-full-grid-residue.md`](20261210-issue-854-full-grid-residue.md).
With the load every maximum lands inside 8.9–9.1, at the same trial-boundary
instant to within 0.2 ns.

| Corner | Above-rail term at the peak, baseline → loaded (raw − capped) | Worst leg at the peak | Worst-leg voltage, baseline → loaded | Capped sum, baseline → loaded |
|---|---:|---|---|---|
| `ss_-40c_2.97v` | 0.15475 → 0.04438 | `sel_hi_n_4n` | 3.1350447 → 3.0163511 | 9.00551013 → 9.00365415 |
| `ss_-40c_3.30v` | 0.15333 → 0.04194 | `sel_hi_n_4n` | 3.4854768 → 3.3515910 | 9.00641273 → 9.00430582 |
| `ss_27c_3.63v` | 0.13429 → 0.03503 | `sel_hi_n_4n` | 3.8135007 → 3.6786130 | 9.00636096 → 9.00401792 |
| `sf_125c_2.97v` | 0.12226 → 0.03542 | `sel_hi_n_4n` | 3.1061309 → 3.0102083 | 9.00761542 → 9.00474567 |

The above-rail term is the raw sum minus the sum with each leg capped at
the rail on the peak row; it is a diagnostic, and the fleet verdict uses the
raw sum. The load shrinks that term 3.5–3.8×. It does not remove it: into
the real load the rising legs still cross the rail at the peak
sample (the worst leg, `sel_hi_n_4n`, by 46.35, 51.59, 48.61 and 40.21 mV at the four corners above, read from the worst-leg column), the family every corner of this deck already carries at nominal
temperature inside the bound (DR-0048).

At `ss_-40c_3.30v` the loaded deck reads 9.04624891 at 2.0007628136 µs with
`sel_hi_n_4n` at 3.3515910 V. Issue #910's re-verification of its E1 arm
through the committed `--tgate-load` flag read 9.04625 at 2.00076 µs with
the worst leg at 3.35159 V (`20261118-issue-910-above-rail-ringing.md` §5)
— the deck's inlined construction reproduces the probe's flag to five
significant figures.

One-hot witnesses, loaded deck: at each peak exactly nine n-side legs are
asserted, one per weight, the same nine as in the baseline; no weight has
both legs above VDD/2 on any of the 5 accepted rows in each ±0.4 ns window
(20 rows over the four corners; 0 overlaps, against 0 in the baseline's 20).
`df_err` and `se_err` read 0 to 0 over the scored portion of all four loaded
probes, as in the baseline.

Per-weight voltages at the peak sample (V), loaded deck:

```
weight   hi@peak(V)   lo@peak(V)     | baseline hi@peak  lo@peak
ss_-40c_2.97v  (rail 2.97)
   256    2.9817200   -0.0000001     |   3.0102587   0.0000005
   128    2.9817202   -0.0000001     |   3.0102593   0.0000005
    64    2.9817204   -0.0000001     |   3.0102600   0.0000005
    32    2.9817206   -0.0000001     |   3.0102609   0.0000005
    16    2.9817209   -0.0000001     |   3.0102619   0.0000005
     8    0.0043313   2.9700167      |   0.0067472   2.9700918
     4    3.0163511   0.0000003      |   3.1350447   0.0000024
     2    0.0065213   2.9700213      |   0.0096106   2.9701248
     1    2.9968147   0.0000003      |   3.0630322   0.0000024
ss_-40c_3.30v  (rail 3.30)
   256    3.3117492   -0.0000000     |   3.3441338   0.0000009
   128    3.3117490   -0.0000000     |   3.3441336   0.0000009
    64    3.3117489   -0.0000000     |   3.3441334   0.0000009
    32    3.3117487   -0.0000000     |   3.3441331   0.0000009
    16    3.3117484   -0.0000000     |   3.3441328   0.0000009
     8    0.0055639   3.3000208      |   0.0085812   3.3001160
     4    3.3515910   0.0000005      |   3.4854768   0.0000036
     2    0.0086445   3.3000263      |   0.0125690   3.3001575
     1    3.3280299   0.0000005      |   3.3995742   0.0000035
ss_27c_3.63v  (rail 3.63)
   256    0.0056519   3.6300227      |   0.0092590   3.6301447
   128    3.6405260   -0.0000004     |   3.6713430   0.0000005
    64    3.6405259   -0.0000004     |   3.6713431   0.0000005
    32    3.6405259   -0.0000004     |   3.6713432   0.0000005
    16    3.6405258   -0.0000004     |   3.6713434   0.0000005
     8    3.6405257   -0.0000004     |   3.6713435   0.0000005
     4    3.6786130   0.0000002      |   3.8135007   0.0000042
     2    0.0089347   3.6300284      |   0.0138207   3.6301942
     1    3.6558569   0.0000002      |   3.7269169   0.0000040
sf_125c_2.97v  (rail 2.97)
   256    2.9786600   -0.0000006     |   3.0006701  -0.0000005
   128    2.9786600   -0.0000006     |   3.0006703  -0.0000005
    64    2.9786600   -0.0000006     |   3.0006705  -0.0000005
    32    2.9786600   -0.0000005     |   3.0006707  -0.0000005
    16    2.9786599   -0.0000005     |   3.0006710  -0.0000005
     8    0.0055081   2.9700209      |   0.0090815   2.9701026
     4    3.0102083   -0.0000002     |   3.1061309   0.0000025
     2    0.0085897   2.9700255      |   0.0135340   2.9701337
     1    2.9916304   -0.0000002     |   3.0433786   0.0000024
```

Per-weight maxima inside the ±0.4 ns window and the voltages interpolated
at the six-significant-digit peak time are in the transcripts below.

Accepted rows in the ±0.4 ns windows (raw sum / asserted legs / weights with
both legs above VDD/2), baseline → loaded:

```
ss_-40c_2.97v
2.0004699554   8.99967519   9   none   ->   8.99996042   9   none
2.0006448626   8.99499409   9   none   ->   8.99851353   9   none
2.0008412498   9.16025565   9   none   ->   9.04803319   9   none
2.0010226480   6.81882075   8   none   ->   8.65048958   9   none
2.0012294021   2.25721982   2   none   ->   7.13373149   9   none
ss_-40c_3.30v
2.0004405623   8.99986593   9   none   ->   8.99998605   9   none
2.0005888941   8.99410301   9   none   ->   8.99832553   9   none
2.0007627995   9.15974337   9   none   ->   9.04624891   9   none
2.0009219478   6.67606671   8   none   ->   8.63235444   9   none
2.0011038154   2.14473440   2   none   ->   7.21254909   9   none
sf_125c_2.97v
2.0004841288   8.99959098   9   none   ->   8.99996770   9   none
2.0006576429   8.99573647   9   none   ->   8.99873095   9   none
2.0008579219   9.12987078   9   none   ->   9.04016152   9   none
2.0010421963   7.77511573   9   none   ->   8.74624682   9   none
2.0012497548   3.13353190   2   none   ->   7.41055859   9   none
ss_27c_3.63v
33.0004564380   8.99972761   9   none   ->   8.99996138   9   none
33.0006114310   8.99409591   9   none   ->   8.99837423   9   none
33.0007808330   9.14065100   9   none   ->   9.03904554   9   none
33.0009418410   7.44273039   9   none   ->   8.72498344   9   none
33.0010984860   2.88596205   2   none   ->   7.58511745   9   none
```

The accepted timepoints are the trial-boundary rows, and in both arms the
rows after the peak catch the legs falling toward the next trial's pattern.
At the same row positions the
loaded arm's rows read 8.65 and 7.13 where the baseline reads 6.82 and 2.26. In the
loaded arm nine legs are still above VDD/2 on those rows; it is the same
one-hot pattern, never two legs of one weight. Threshold-crossing times were
not measured, so this is not a measured change in falling-edge delay. The two arms
have slightly different accepted-timepoint sequences, so rows are compared
by position in the window, not as matched instants.

Comparison with the committed baseline samples: the baseline arm reproduces
every number in part B of `20261210-issue-854-full-grid-residue.md` — the
four maxima, the four peak times, the capped sums (9.005510, 9.006413,
9.006361, 9.007615), nine asserted legs at each peak and 5 rows per window
with no overlap. The loaded arm changes the leg voltages and the raw sum at
every row. The two arms share these observations: one asserted leg per weight
at each peak, and no weight with both legs asserted on any sampled row. The
number of asserted legs on the later rows differs (at the last sample of
`ss_-40c_2.97v`, two unloaded and nine loaded).

Cost, four probes concurrent per arm: 39–55 s per 2.6 µs probe and 458 s
for the 33.5 µs probe in the baseline; 46–84 s and 607 s loaded.

## Part B — the 45-point grid, `cc9f63b` against `20261220-045145-1088783`

20261220-045145-1088783 is the full grid on the cross-wired load (see the
correction below), submitted as one point per instance with
`--wait-for-capacity 600`. It was launched with `--supersedes` on `cc9f63b`;
**that supersession is withdrawn** (the record says so itself), and this
comparison is history only.

    python3 sim/run_corners.py sar-logic-functional-gates --backend batch \
        --timeout 2400 --max-units-per-job 1 --max-in-flight 3 \
        --max-concurrent-jobs 4 --capacity-retries 6 \
        --supersedes 20261210-110820-cc9f63b --note "<provenance note>"

Launched from the record's own commit `10887838` (clean) with testbench
sha256 `9d823880605146eef320b422387a164718181970d6864e365fd84f2d1cb517d4`
and manifest sha256
`589add00fe3b05eaaffd7d3822ccb63acf68b32e4ac6a02be58cb9fb4f39a01f`; 45
fleet jobs (m6i.4xlarge / c7i.4xlarge, spot), all `done`; artifact
manifest `manifests/artifacts/sar-logic-functional-gates-20261220-045145-1088783.manifest.json`
(56 objects). The harness record's verdict is **FAIL, read as 44 PASS / 1
FAIL**; the baseline's was 40 PASS / 5 FAIL.

`nside_cells_df` is inside 8.9–9.1 at all 45 points, and the grid maximum
moves to the worst of the four former failures:

| Corner | `cc9f63b` (unloaded) | `20261220-045145-1088783` (loaded) | Local replay, loaded | Verdict |
|---|---:|---:|---:|---|
| `ss_-40c_2.97v` | 9.16026 | **9.04803** | 9.04803319 | FAIL → PASS |
| `ss_-40c_3.30v` | 9.15974 | **9.04625** | 9.04624891 | FAIL → PASS |
| `ss_27c_3.63v` | 9.14065 | **9.03905** | 9.03904554 | FAIL → PASS |
| `sf_125c_2.97v` | 9.12987 | **9.04016** | 9.04016152 | FAIL → PASS |

The four fleet maxima on the loaded deck reproduce the local replays to six
significant figures. Over the grid `nside_cells_df` spans 9.00017
(`fs_125c_3.30v`) to 9.04803 (`ss_-40c_2.97v`), against 9.0054 to 9.16026
unloaded: 41 of the 45 maxima fall, by up to 0.113 (the four former
failures) and typically 0.00–0.06, and four rise by at most 0.013
(`tt_125c_3.63v` 9.0054 → 9.0188). These are observed changes in the raw
maximum; their cause was not isolated. Slower leg edges and different
accepted-timepoint sequences are hypotheses that would need time-aligned
waveforms or a timestep-convergence check.

`err_*` against the baseline, corner by corner: identical at all 45 points.
`err_se_max` and `err_df_max` are 0 everywhere in both records; `err_se_min`
and `err_df_min` are 0 at 44 points in both and −1 at `ss_125c_2.97v` in
both. Every baseline zero stays zero. The two −1 minima are the
expected-code reference's own bias (#1320, PR #1322 unmerged on this base)
and the point is the record's one FAIL.

Every other previously passing check still passes. `code_se_max`,
`code_se_min`, `code_df_max`, `code_df_min` and `conv_period_ns` are
identical at all 45 points. The checks that read the loaded legs' timing
move by less than a clock percent and stay inside DR-0027's and DR-0030's
bounds:

| Measure | Bound | `cc9f63b` range | `20261220-045145-1088783` range | Move, loaded − baseline |
|---|---|---|---|---|
| `nside_cells_se` | max 0.1 | 0.0298526 … 0.0678295 | 0.0286537 … 0.057879 | −0.0136 … +0.0056 |
| `sw_conflict_se` | max 15 | 7.12482 … 10.4135 | 9.23815 … 12.858 | +1.76 … +2.47 |
| `sw_conflict_df` | max 20 | 9.33484 … 12.644 | 9.64587 … 13.3267 | −2.42 … +2.71 |
| `acq_window_ns` | 175 … 218.7 | 176.952 … 197.239 | 176.954 … 197.241 | −0.003 … +0.017 |
| `iso_gap_ns` | 31.3 … 75 | 53.2947 … 73.3328 | 53.2829 … 73.3477 | −0.013 … +0.015 |
| `iso_gap_df_ns` | 31.3 … 75 | 53.2943 … 73.3329 | 53.2841 … 73.349 | −0.011 … +0.016 |
| `iso_skew_ns` | ±0.01 | −0.00168 … +0.00046 | +0.00054 … +0.00174 | +0.00009 … +0.0029 |

`sw_conflict_se` rises at every point (one hypothesis is that slower edges sample
the De Morgan-folded one-hot gap DR-0027 budgets wider; threshold-crossing
times were not measured); its
grid maximum 12.858 at `fs_-40c_2.97v` uses 86 % of the 15 budget, against
69 % unloaded. `sw_conflict_df` moves both ways and peaks at 13.3267
(`fs_-40c_2.97v`), 67 % of 20. The acquisition window and isolation gap are
measured on `samp_tp_n` and `sel_in_n`, which carry none of the added load.
The loaded release-decode cells couple capacitively back to `sel_in_n`, and
the accepted-timepoint sequences also differ; which of these moves the times
was not isolated (hypotheses, pending time-aligned waveforms or a
timestep-convergence check).

Cost: 2649.78 s of harness wall against 1951.35 s; 401–652 s of ngspice per
point, median 488 s (baseline 331–512 s, median 387 s), 22 871 s summed
against 18 035 s — the load costs about a quarter more simulation time.

## Part C — replay transcripts

The replay's own output for the loaded arm, trimmed to the lines that carry
the numbers quoted above. `hi_max`/`lo_max` are the per-leg maxima over the
window's accepted rows; `@rounded` interpolates at the printed peak time.

```
== ss_-40c_2.97v (stop=stop=2.6u)
peak 9.04803319 at 2.0008412539 us
sum with each leg capped at VDD on the peak sample: 9.00365415
rounded 2.00084 us, interpolated raw sum 9.04772
weight   hi@peak(V)   lo@peak(V)   hi_max(V)   lo_max(V)   hi@rounded(V)   lo@rounded(V)
   256    2.9817200   -0.0000001   2.9817200   0.0000017       2.9816431      -0.0000001
   128    2.9817202   -0.0000001   2.9817202   0.0000017       2.9816433      -0.0000001
    64    2.9817204   -0.0000001   2.9817204   0.0000017       2.9816435      -0.0000001
    32    2.9817206   -0.0000001   2.9817206   0.0000017       2.9816437      -0.0000001
    16    2.9817209   -0.0000001   2.9817209   0.0000017       2.9816439      -0.0000001
     8    0.0043313    2.9700167   0.0135605   2.9700167       0.0043029       2.9700166
     4    3.0163511    0.0000003   3.0163511   0.0000015       3.0160447       0.0000003
     2    0.0065213    2.9700213   0.0130407   2.9700213       0.0064788       2.9700211
     1    2.9968147    0.0000003   2.9968147   0.0000015       2.9966378       0.0000003
time(us)       raw sum      asserted legs   weights with both above VDD/2
2.0004699566   8.99996042            9   none
2.0006448635   8.99851353            9   none
2.0008412539   9.04803319            9   none
2.0010226536   8.65048958            9   none
2.0011981513   7.13373149            9   none
df_err over the scored portion: 0 to 0
se_err over the scored portion: 0 to 0
== ss_-40c_3.30v (stop=stop=2.6u)
peak 9.04624891 at 2.0007628136 us
sum with each leg capped at VDD on the peak sample: 9.00430582
rounded 2.00076 us, interpolated raw sum 9.04547
weight   hi@peak(V)   lo@peak(V)   hi_max(V)   lo_max(V)   hi@rounded(V)   lo@rounded(V)
   256    3.3117492   -0.0000000   3.3117492   0.0000020       3.3115526      -0.0000000
   128    3.3117490   -0.0000000   3.3117490   0.0000020       3.3115524      -0.0000000
    64    3.3117489   -0.0000000   3.3117489   0.0000020       3.3115522      -0.0000000
    32    3.3117487   -0.0000000   3.3117487   0.0000020       3.3115520      -0.0000000
    16    3.3117484   -0.0000000   3.3117484   0.0000020       3.3115518      -0.0000000
     8    0.0055639    3.3000208   0.0154909   3.3000208       0.0054711       3.3000204
     4    3.3515910    0.0000005   3.3515910   0.0000017       3.3507234       0.0000005
     2    0.0086445    3.3000263   0.0139310   3.3005804       0.0085015       3.3000259
     1    3.3280299    0.0000005   3.3280299   0.0000017       3.3275588       0.0000005
time(us)       raw sum      asserted legs   weights with both above VDD/2
2.0004405670   8.99998605            9   none
2.0005889010   8.99832553            9   none
2.0007628136   9.04624891            9   none
2.0009219662   8.63235444            9   none
2.0010767845   7.21254909            9   none
df_err over the scored portion: 0 to 0
se_err over the scored portion: 0 to 0
== sf_125c_2.97v (stop=stop=2.6u)
peak 9.04016152 at 2.0008581105 us
sum with each leg capped at VDD on the peak sample: 9.00474567
rounded 2.00086 us, interpolated raw sum 9.03715
weight   hi@peak(V)   lo@peak(V)   hi_max(V)   lo_max(V)   hi@rounded(V)   lo@rounded(V)
   256    2.9786600   -0.0000006   2.9786600   0.0000030       2.9772920      -0.0000005
   128    2.9786600   -0.0000006   2.9786600   0.0000030       2.9772920      -0.0000005
    64    2.9786600   -0.0000006   2.9786600   0.0000030       2.9772920      -0.0000005
    32    2.9786600   -0.0000005   2.9786600   0.0000030       2.9772919      -0.0000005
    16    2.9786599   -0.0000005   2.9786599   0.0000030       2.9772918      -0.0000005
     8    0.0055081    2.9700209   0.0190732   2.9717289       0.0056472       2.9700186
     4    3.0102083   -0.0000002   3.0102083   0.0000032       3.0090687      -0.0000002
     2    0.0085897    2.9700255   0.0222403   2.9733392       0.0087296       2.9700223
     1    2.9916304   -0.0000002   2.9916304   0.0000032       2.9903896      -0.0000002
time(us)       raw sum      asserted legs   weights with both above VDD/2
2.0004841288   8.99996770            9   none
2.0006576429   8.99873095            9   none
2.0008581105   9.04016152            9   none
2.0010424636   8.74624682            9   none
2.0012455394   7.41055859            9   none
df_err over the scored portion: 0 to 0
se_err over the scored portion: 0 to 0
== ss_27c_3.63v (stop=stop=33.5u)
peak 9.03904554 at 33.0007809670 us
sum with each leg capped at VDD on the peak sample: 9.00401792
rounded 33.0008 us, interpolated raw sum 9.00193
weight   hi@peak(V)   lo@peak(V)   hi_max(V)   lo_max(V)   hi@rounded(V)   lo@rounded(V)
   256    0.0056519    3.6300227   0.0188170   3.6300227       0.0072076       3.6299960
   128    3.6405260   -0.0000004   3.6405260   0.0000033       3.6203337       0.0000000
    64    3.6405259   -0.0000004   3.6405259   0.0000033       3.6203333       0.0000000
    32    3.6405259   -0.0000004   3.6405259   0.0000033       3.6203329       0.0000000
    16    3.6405258   -0.0000004   3.6405258   0.0000033       3.6203325       0.0000000
     8    3.6405257   -0.0000004   3.6405257   0.0000033       3.6203319       0.0000000
     4    3.6786130    0.0000002   3.6786130   0.0000031       3.6607006       0.0000006
     2    0.0089347    3.6300284   0.0186087   3.6300284       0.0100779       3.6299891
     1    3.6558569    0.0000002   3.6558569   0.0000032       3.6373788       0.0000006
time(us)       raw sum      asserted legs   weights with both above VDD/2
33.0004564380   8.99996138            9   none
33.0006114310   8.99837423            9   none
33.0007809670   9.03904554            9   none
33.0009420310   8.72498344            9   none
33.0010961600   7.58511745            9   none
df_err over the scored portion: 0 to 0
se_err over the scored portion: 0 to 0
```

## Correction, 2026-12-22: the load above was cross-wired

Everything above was measured with one `ADC_TGATE` wired between the p-side
and n-side selects of each leg. Both are active-high selects, so that is not
what the bit cell presents (EE-key review of PR #1337). The deck now gives
each array side its own `adc_drv` inverter and T-gate (108 of each). The
figures above are kept as measured and do not describe the corrected deck.

Same replay script, one point per invocation, corrected deck:

| Corner | Raw maximum, unloaded | Cross-wired load | Corrected load | Peak time, corrected (µs) | Sum with legs capped at VDD |
|---|---:|---:|---:|---:|---:|
| `ss_-40c_2.97v` | 9.16026 | 9.04803 | **9.02849** | 2.0008412543 | 9.00220 |
| `ss_-40c_3.30v` | 9.15974 | 9.04625 | **9.02751** | 2.0007628134 | 9.00263 |
| `sf_125c_2.97v` | 9.12987 | 9.04016 | **9.02426** | 2.0008581087 | 9.00265 |

All three are inside 8.9–9.1, with nine n-side legs asserted and no weight
with both legs above VDD/2 on any printed row; `df_err` and `se_err` read 0.
`ss_27c_3.63v` had not finished when those three rows were written. It is
reported below. The 45-point grid on the corrected deck has not been run.

#### Which leg asserted at each weight (three 2.6 µs replays)

Re-run 2026-12-29 on head `9bb5bacf`, deck sha256 `c854b16c…` (differs from
`f8cff014…` only in comment lines), ngspice-47; the three maxima reproduce
the table above (9.02848943, 9.02750802, 9.02426021). Each row of the table
below is the set of weights whose n-side `hi` or `lo` leg is above VDD/2.
The set is the same on all five accepted rows within ±0.4 ns at that corner.

| Corner | `hi` above VDD/2 | `lo` above VDD/2 | Accepted rows | Weights with both |
|---|---|---|---:|---|
| `ss_-40c_2.97v` | 256, 128, 64, 32, 16, 4, 1 | 8, 2 | 5 | none |
| `ss_-40c_3.30v` | 256, 128, 64, 32, 16, 4, 1 | 8, 2 | 5 | none |
| `sf_125c_2.97v` | 256, 128, 64, 32, 16, 4, 1 | 8, 2 | 5 | none |

### `ss_27c_3.63v`, corrected deck (2026-12-29)

Local single-corner run of the same script (ngspice-47p1), head `069ed08d`,
deck sha256 `f8cff014…`, `--until 33.5u`. Raw maximum **9.02303** at
33.0007809710 µs (unloaded 9.14065, cross-wired load 9.03905). On every
printed row within ±0.4 ns, nine legs are asserted and no weight has both
above VDD/2; at the peak they are `hi` for weights 128, 64, 32, 16, 8, 4, 1
and `lo` for 256 and 2.

```
peak 9.02303274 at 33.0007809710 us
sum with each leg capped at VDD on the peak sample: 9.00233407
rounded 33.0008 us, interpolated raw sum 8.99860
weight   hi@peak(V)   lo@peak(V)   hi_max(V)   lo_max(V)   hi@rounded(V)   lo@rounded(V)
   256    0.0032110    3.6300094   0.0134608   3.6300094       0.0042935       3.6299984
   128    3.6362110   -0.0000004   3.6362110   0.0000021       3.6229434      -0.0000001
    64    3.6362109   -0.0000004   3.6362109   0.0000021       3.6229432      -0.0000001
    32    3.6362109   -0.0000004   3.6362109   0.0000021       3.6229430      -0.0000001
    16    3.6362108   -0.0000004   3.6362108   0.0000021       3.6229427      -0.0000001
     8    3.6362108   -0.0000004   3.6362108   0.0000021       3.6229424      -0.0000001
     4    3.6587131   -0.0000000   3.6587131   0.0000021       3.6467158       0.0000002
     2    0.0052637    3.6300115   0.0139642   3.6300115       0.0061825       3.6299965
     1    3.6453478   -0.0000000   3.6453478   0.0000021       3.6330202       0.0000002
time(us)       raw sum      asserted legs   weights with both above VDD/2
33.0004564380   8.99998415            9   none
33.0006114300   8.99904109            9   none
33.0007809710   9.02303274            9   none
33.0009611540   8.79169151            9   none
33.0011307220   8.02216716            9   none
df_err over the scored portion: 0 to 0
se_err over the scored portion: 0 to 0
```

These four maxima cover the replay windows only (up to 2.6 µs, or 33.5 µs for
`ss_27c_3.63v`). The check scores 1.5–64.5 µs, so none of them is a corner
pass.
