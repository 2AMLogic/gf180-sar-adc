# Issue #1319 — the extracted T-gate load on the functional gate deck's CDAC control legs: four-corner replay and the loaded 45-point grid

Evidence note for DR-0056. Not a `sim/run_corners.py` evidence record: the
record is
[`../records/20261220-015005-bfd84ec.md`](../records/20261220-015005-bfd84ec.md).
This file holds the single-corner probe output behind the claims the decision
record makes about the four overshoot corners, so a reader does not have to
take them from prose.

Provenance. The baseline deck is the one record `20261210-110820-cc9f63b`
measured: committed deck sha256
`3a386afecccf3c537f18bfff5e6681341ceeac3d4ff1e24fbd66a2bc2a1a914c`. The
candidate deck is commit `bfd84ec3`'s, sha256
`df6a20d3854f257304a81aa704f40a97f58bde73f0cc3d08f00512b1fc0f1f79`; it
differs from the baseline by one appended block and nothing else
(`sim/tests/test_sar_ctrl_gates_tb.py::CdacLegLoadTests` deletes the block
and checks that the deck hashes back to `3a386afe…`). The block is the
extracted leaf
`layout/adc-top/parasitics/reports/20261117-165510-3a3d361/adc_tgate.para.spice`
(sha256 `44e9023872ae42b77b0139abdd4ce8fa46360015806a435fd56aa7fdeb6f9acf`)
inlined verbatim, its two terminations, and 54 `ADC_TGATE` instances, one per
control leg of each loop. The controller gate netlist is unchanged
(`sar_ctrl.mcu7t5v0.synth.v` sha256 `69d5e68d…`). ngspice-47, gf180mcuD /
open_pdks `f6eeac7`, default deck options. The replays are local
single-corner runs on a shared dispatch worker, one probe at a time, each
through the harness's own deck composition for that point (its `.lib`
sections, temperature and supply). The grid ran on the batch fleet, one
point per job.

## What was run

The replay is the committed script of record `cc9f63b`'s residue note, run
once per point on each deck. It shortens the transient to include the
maximum each fleet job reported (`tran 20n <stop> 0 20n`), saves `df_nside`
and both select legs at each weight, and from the manifest's 1.5 µs scoring
boundary finds the accepted row with the largest raw sum.

```sh
out=$(mktemp -d)
replay=sim/sar-logic-functional-gates/investigations/20261210-issue-854-select-replay.py
python3 "$replay" <point> "$out/<point>"     # once per point, per deck
```

The baseline arm ran on the deck as committed at `c2fe001e` (sha256
`3a386afe…`); the candidate arm on the same tree after `python3
design/sar-logic/flow/gen_sar_ctrl_gates_tb.py` had written the load block.
No flag was passed: the candidate is the committed deck, so the same script
reads it. The four points ran one after another; the three 2.6 µs transients
took about half a minute each and the 33.5 µs one a few minutes.

The capped sum is the diagnostic the script computes on the peak row,
`sum(min(V_leg, VDD)) / VDD` over the 18 legs; raw minus capped is the
voltage above the rail. The fleet verdict uses the raw sum only.

## A. Baseline: the zero-load deck

| Corner | Fleet maximum (`cc9f63b`) | Replay maximum | Peak time (µs) | Capped sum at peak | Above-rail term | Asserted legs at peak | Accepted rows in ±0.4 ns | Rows with a high/low overlap |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `ss_-40c_2.97v` | 9.16026 | 9.16025565 | 2.0008412498 | 9.005510 | 0.154746 | 9 | 5 | 0 |
| `ss_-40c_3.30v` | 9.15974 | 9.15974337 | 2.0007627995 | 9.006413 | 0.153331 | 9 | 5 | 0 |
| `ss_27c_3.63v` | 9.14065 | 9.14065100 | 33.0007808330 | 9.006361 | 0.134290 | 9 | 5 | 0 |
| `sf_125c_2.97v` | 9.12987 | 9.12987078 | 2.0008579219 | 9.007615 | 0.122255 | 9 | 5 | 0 |

This reproduces the committed baseline samples of part B of
[`20261210-issue-854-full-grid-residue.md`](20261210-issue-854-full-grid-residue.md)
to every printed digit: the same four maxima, the same peak times, the same
capped sums, nine asserted legs at every peak and no high/low pair above
VDD/2 on any of the 20 accepted rows.

## B. Candidate: the deck with the extracted T-gate load

| Corner | Baseline maximum | Candidate maximum | Peak time (µs) | Capped sum at peak | Above-rail term | Asserted legs at peak | Accepted rows in ±0.4 ns | Rows with a high/low overlap |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `ss_-40c_2.97v` | 9.16025565 | 9.04803319 | 2.0008412539 | 9.003654 | 0.044379 | 9 | 5 | 0 |
| `ss_-40c_3.30v` | 9.15974337 | 9.04624891 | 2.0007628136 | 9.004306 | 0.041943 | 9 | 5 | 0 |
| `ss_27c_3.63v` | 9.14065100 | 9.03904554 | 33.0007809670 | 9.004018 | 0.035028 | 9 | 5 | 0 |
| `sf_125c_2.97v` | 9.12987078 | 9.04016152 | 2.0008581105 | 9.004746 | 0.035416 | 9 | 5 | 0 |

## C. Reading the two arms together

- **The raw peak lands inside the bound at all four points**, 9.039–9.048
  against the 8.9–9.1 check, where the nominal-temperature points of the
  zero-load deck already sat (9.005–9.062 across the `tt`, `ff` and `fs`
  rows of `cc9f63b`). At `ss_-40c_3.30v` the candidate reads 9.04624891 at
  2.0007628136 µs with its worst leg at 3.3515910 V, which is the E1
  measurement DR-0048 cites (9.04625 at 2.00076 µs, worst leg 3.35159 V)
  reproduced on the committed deck.
- **What moved is the above-rail term and nothing else.** The capped sum at
  the peak stays at the one-hot baseline (9.004–9.008 in both arms), while
  the voltage above the rail falls from 0.122–0.155 to 0.035–0.044 per unit
  of VDD, a factor of 3.5–3.8. The worst leg above its rail in the ±0.4 ns
  window is `sel_hi_n_4n` in every case: +0.136 to +0.185 V unloaded, +0.040
  to +0.052 V loaded.
- **The select pattern is the same.** At every candidate peak the nine
  asserted legs are the same weights on the same sides as at the baseline
  peak: `hi` on 256, 128, 64, 32, 16, 4 and 1, `lo` on 8 and 2 at the two
  cold points and at `sf_125c_2.97v`; at `ss_27c_3.63v`, `hi` on 128…1 and
  `lo` on 256 and 2. No weight has both legs above VDD/2 on any of the 20
  accepted rows in the four candidate windows.
- **The legs release later.** On the zero-load deck the two accepted rows
  after the peak already show the pattern breaking (8 and then 2 asserted
  legs at the two cold points); on the loaded deck all five rows in the
  window still show 9. The gate capacitance slows the drivers' falling edges
  by more than the 0.4 ns the window spans. No overlap appears in either
  arm.
- **`err_*` is untouched in these windows.** `df_err` and `se_err` read 0 to
  0 over the scored portion of every shortened transient in both arms.
- **Peak times move by at most 0.19 ns** (`ss_27c_3.63v`,
  33.0007808330 → 33.0007809670 µs) and the raw sum at the rounded peak
  time moves with the peak: 9.15920 → 9.04772 at `ss_-40c_2.97v`,
  9.15708 → 9.04547 at `ss_-40c_3.30v`, 8.93852 → 9.00193 at `ss_27c_3.63v`
  and 9.11459 → 9.03715 at `sf_125c_2.97v`.

The four maxima are the peaks of shortened transients. Whether any other
instant of the 64.5 µs run exceeds them is the fleet grid's question, which
part D answers.

## Probe output

Each block is the replay's own output from its `peak` line to its last
line, unedited.

### Baseline

```
== baseline ss_-40c_2.97v
peak 9.16025565 at 2.0008412498 us
sum with each leg capped at VDD on the peak sample: 9.00551013
rounded 2.00084 us, interpolated raw sum 9.15920
weight   hi@peak(V)   lo@peak(V)   hi_max(V)   lo_max(V)   hi@rounded(V)   lo@rounded(V)
   256    3.0102587    0.0000005   3.0102587   0.0000038       3.0099954       0.0000005
   128    3.0102593    0.0000005   3.0102593   0.0000038       3.0099961       0.0000005
    64    3.0102600    0.0000005   3.0102600   0.0000038       3.0099968       0.0000005
    32    3.0102609    0.0000005   3.0102609   0.0000038       3.0099976       0.0000005
    16    3.0102619    0.0000005   3.0102619   0.0000038       3.0099986       0.0000005
     8    0.0067472    2.9700918   0.0128887   3.0573794       0.0067031       2.9700912
     4    3.1350447    0.0000024   3.1350447   0.0000024       3.1339576       0.0000024
     2    0.0096106    2.9701248   0.0115214   2.9761237       0.0095480       2.9701239
     1    3.0630322    0.0000024   3.0630322   0.0000024       3.0624201       0.0000023
time(us)       raw sum      asserted legs   weights with both above VDD/2
2.0004699554   8.99967519            9   none
2.0006448626   8.99499409            9   none
2.0008412498   9.16025565            9   none
2.0010226480   6.81882075            8   none
2.0012294021   2.25721982            2   none
df_err over the scored portion: 0 to 0
se_err over the scored portion: 0 to 0

== baseline ss_-40c_3.30v
peak 9.15974337 at 2.0007627995 us
sum with each leg capped at VDD on the peak sample: 9.00641273
rounded 2.00076 us, interpolated raw sum 9.15708
weight   hi@peak(V)   lo@peak(V)   hi_max(V)   lo_max(V)   hi@rounded(V)   lo@rounded(V)
   256    3.3441338    0.0000009   3.3441338   0.0000041       3.3434000       0.0000009
   128    3.3441336    0.0000009   3.3441336   0.0000041       3.3433998       0.0000009
    64    3.3441334    0.0000009   3.3441334   0.0000041       3.3433996       0.0000009
    32    3.3441331    0.0000009   3.3441331   0.0000041       3.3433993       0.0000009
    16    3.3441328    0.0000009   3.3441328   0.0000041       3.3433990       0.0000009
     8    0.0085812    3.3001160   0.0144553   3.3269443       0.0084379       3.3001140
     4    3.4854768    0.0000036   3.4854768   0.0000036       3.4823707       0.0000035
     2    0.0125690    3.3001575   0.0125690   3.3141792       0.0123607       3.3001548
     1    3.3995742    0.0000035   3.3995742   0.0000035       3.3979064       0.0000034
time(us)       raw sum      asserted legs   weights with both above VDD/2
2.0004405623   8.99986593            9   none
2.0005888941   8.99410301            9   none
2.0007627995   9.15974337            9   none
2.0009219478   6.67606671            8   none
2.0011038154   2.14473440            2   none
df_err over the scored portion: 0 to 0
se_err over the scored portion: 0 to 0

== baseline ss_27c_3.63v
peak 9.14065100 at 33.0007808330 us
sum with each leg capped at VDD on the peak sample: 9.00636096
rounded 33.0008 us, interpolated raw sum 8.93852
weight   hi@peak(V)   lo@peak(V)   hi_max(V)   lo_max(V)   hi@rounded(V)   lo@rounded(V)
   256    0.0092590    3.6301447   0.0192109   3.7233678       0.0104437       3.6297653
   128    3.6713430    0.0000005   3.6713430   0.0000095       3.5843386       0.0000016
    64    3.6713431    0.0000005   3.6713431   0.0000095       3.5843372       0.0000016
    32    3.6713432    0.0000005   3.6713432   0.0000095       3.5843356       0.0000016
    16    3.6713434    0.0000005   3.6713434   0.0000095       3.5843337       0.0000016
     8    3.6713435    0.0000005   3.6713435   0.0000095       3.5843313       0.0000016
     4    3.8135007    0.0000042   3.8135007   0.0000042       3.6078364       0.0000041
     2    0.0138207    3.6301942   0.0172798   3.6982894       0.0142325       3.6302866
     1    3.7269169    0.0000040   3.7269169   0.0000044       3.6325858       0.0000041
time(us)       raw sum      asserted legs   weights with both above VDD/2
33.0004564380   8.99972761            9   none
33.0006114310   8.99409591            9   none
33.0007808330   9.14065100            9   none
33.0009418410   7.44273039            9   none
33.0010984860   2.88596205            2   none
df_err over the scored portion: 0 to 0
se_err over the scored portion: 0 to 0

== baseline sf_125c_2.97v
peak 9.12987078 at 2.0008579219 us
sum with each leg capped at VDD on the peak sample: 9.00761542
rounded 2.00086 us, interpolated raw sum 9.11459
weight   hi@peak(V)   lo@peak(V)   hi_max(V)   lo_max(V)   hi@rounded(V)   lo@rounded(V)
   256    3.0006701   -0.0000005   3.0006701   0.0000121       2.9949774      -0.0000004
   128    3.0006703   -0.0000005   3.0006703   0.0000121       2.9949775      -0.0000004
    64    3.0006705   -0.0000005   3.0006705   0.0000121       2.9949776      -0.0000004
    32    3.0006707   -0.0000005   3.0006707   0.0000121       2.9949777      -0.0000004
    16    3.0006710   -0.0000005   3.0006710   0.0000121       2.9949778      -0.0000004
     8    0.0090815    2.9701026   0.0212011   2.9963310       0.0092182       2.9700804
     4    3.1061309    0.0000025   3.1061309   0.0000083       3.0948406       0.0000026
     2    0.0135340    2.9701337   0.0251048   2.9718866       0.0136644       2.9701535
     1    3.0433786    0.0000024   3.0433786   0.0000088       3.0374928       0.0000025
time(us)       raw sum      asserted legs   weights with both above VDD/2
2.0004841288   8.99959098            9   none
2.0006576429   8.99573647            9   none
2.0008579219   9.12987078            9   none
2.0010421963   7.77511573            9   none
2.0012497548   3.13353190            2   none
df_err over the scored portion: 0 to 0
se_err over the scored portion: 0 to 0

```

### Candidate

```
== candidate ss_-40c_2.97v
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

== candidate ss_-40c_3.30v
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

== candidate ss_27c_3.63v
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

== candidate sf_125c_2.97v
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
```
