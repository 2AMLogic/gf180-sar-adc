# Issue #854 — the first complete 45-point grid of the explicit-clock deck, and the two residues it left

Evidence note for DR-0054, #1319 and #1320. Not a `sim/run_corners.py` evidence
record: the record is
[`../records/20261210-110820-cc9f63b.md`](../records/20261210-110820-cc9f63b.md).
This file holds the single-corner probe output behind the claims those three
make, so a reader does not have to take them from prose.

Provenance: committed deck sha256
`3a386afecccf3c537f18bfff5e6681341ceeac3d4ff1e24fbd66a2bc2a1a914c` at
`cc9f63b9` (controller gate netlist unchanged,
`sar_ctrl.mcu7t5v0.synth.v` sha256 `69d5e68d…`); ngspice-47 (KLU compiled in,
run logs report the SPARSE 1.3 solver), gf180mcuD/open_pdks `f6eeac7`, default
deck options; local single-corner runs on a 22-core worker, one `ngspice -b`
per probe. The four-corner accepted-sample replay in part B and the differential trace
in part F used the same deck hash, ngspice-47 (SPARSE 1.3) and PDK revision.
All probes are independent runs.

## What was run

```
probe=design/sar-logic/flow/probe_code_readout.py
# A: the committed deck before and after the clock card, 12.6 us, se loop
python3 "$probe" sar-logic-functional-gates --tag se --corner tt --temp -40 --vdd 3.30 \
    --until 12.6u --ring [--netlist <the pulse-card deck>] --keep <dir>
# B: the four-point replay command is in part B below.
# C: the real hold, the expected-code reference hold and the two sampling controls
python3 "$probe" sar-logic-functional-gates --tag se --corner ss --temp 125 --vdd 2.97 \
    --until 2.3u --nodes se_shp,se_shxp,se_sampd,se_samp_tp_n,se_vinp --keep <dir>
# D: comparator input before every clock edge of one conversion
python3 "$probe" sar-logic-functional-gates --tag se --corner ss --temp 125 --vdd 2.97 \
    --until 2.3u --analog --bits --keep <dir>
# E: the whole 64.3 us at the one point whose code is low
python3 "$probe" sar-logic-functional-gates --tag se --corner ss --temp 125 --vdd 2.97 \
    --until 64.3u --analog --bits --ring --keep <dir>
```

The excerpts below are the probes' own output, trimmed to the lines that
carry the numbers quoted elsewhere. In the per-conversion tables the first
row is the power-up window at t = 0, not a conversion. For D the comparator
input is `v(se_topp) - v(se_topn)` at the last accepted timepoint before each
rising clock edge, in LSB of 2.97 V / 1024 = 2.900391 mV.

#### A. 12.6 µs at −40 °C / 3.30 V, `se` loop — A is the `pulse(...)` card, B the explicit card

```
--- A-tt
ring popcount (ph[15:0], 9576 timepoints scored from first drdy rise at index 884, t=1063.0 ns, of 10460 accepted): min 0 max 7; timepoints with popcount != 1: 7642; longest != 1 run 8474.39 ns; histogram {0: 38, 1: 1934, 2: 548, 3: 1028, 4: 1437, 5: 325, 6: 2188, 7: 2078}
ring popcount != 1 runs longer than 5 ns: 8
rc=0 wall=245.390681429
 #   drdy rise (s)    exp  settled code  settled |err|  inst max |err|          at (s)  dt after rise
 1    0.000000e+00      0          1020           1020            1020    0.000000e+00      0.000e+00
 2    1.062993e-06      5             5              0               0    1.062993e-06      0.000e+00
 3    2.062993e-06     21            21              0               0    2.062993e-06      0.000e+00
 4    3.062992e-06     37            48             11              11    3.062992e-06      0.000e+00
 5    4.000492e-06     66            64              2              11    4.000492e-06      0.000e+00
 6    4.937992e-06     82           256            174             187    4.937992e-06      0.000e+00
 7    5.875492e-06     98           512            414             427    5.875492e-06      0.000e+00
 8    6.875492e-06    114           512            398             411    6.875492e-06      0.000e+00
 9    7.750511e-06    130           640            510             523    7.750511e-06      0.000e+00
10    8.750492e-06    146           512            366             379    8.750492e-06      0.000e+00
11    9.750492e-06    162           512            350             363    9.750492e-06      0.000e+00
12    1.068799e-05    178           512            334             347    1.068799e-05      0.000e+00
13    1.168799e-05    194           512            318             331    1.168799e-05      0.000e+00
--- B-tt
ring popcount (ph[15:0], 9932 timepoints scored from first drdy rise at index 884, t=1063.0 ns, of 10816 accepted): min 0 max 2; timepoints with popcount != 1: 228; longest != 1 run 0.37 ns; histogram {0: 206, 1: 9704, 2: 22}
ring popcount != 1 runs longer than 5 ns: 0
rc=0 wall=267.821929662
 #   drdy rise (s)    exp  settled code  settled |err|  inst max |err|          at (s)  dt after rise
 1    0.000000e+00      0          1020           1020            1020    0.000000e+00      0.000e+00
 2    1.062993e-06      5             5              0               0    1.062993e-06      0.000e+00
 3    2.062993e-06     21            21              0               0    2.062993e-06      0.000e+00
 4    3.062993e-06     37            37              0               0    3.062993e-06      0.000e+00
 5    4.062993e-06     53            53              0               0    4.062993e-06      0.000e+00
 6    5.062993e-06     69            69              0               0    5.062993e-06      0.000e+00
 7    6.062993e-06     85            85              0               0    6.062993e-06      0.000e+00
 8    7.062993e-06    101           101              0               0    7.062993e-06      0.000e+00
 9    8.062993e-06    117           117              0               0    8.062993e-06      0.000e+00
10    9.062993e-06    133           133              0               0    9.062993e-06      0.000e+00
11    1.006299e-05    149           149              0               0    1.006299e-05      0.000e+00
12    1.106299e-05    165           165              0               0    1.106299e-05      0.000e+00
13    1.206299e-05    181           181              0               0    1.206299e-05      0.000e+00
--- A-sf
ring popcount (ph[15:0], 8377 timepoints scored from first drdy rise at index 886, t=1063.0 ns, of 9263 accepted): min 0 max 2; timepoints with popcount != 1: 3114; longest != 1 run 5037.22 ns; histogram {0: 3100, 1: 5263, 2: 14}
ring popcount != 1 runs longer than 5 ns: 1
rc=0 wall=217.068568788
 #   drdy rise (s)    exp  settled code  settled |err|  inst max |err|          at (s)  dt after rise
 1    1.062992e-06      5             5              0               0    1.062992e-06      0.000e+00
 2    2.062991e-06     21            21              0               0    2.062991e-06      0.000e+00
 3    3.062991e-06     37            37              0               0    3.062991e-06      0.000e+00
 4    4.062991e-06     53            53              0               0    4.062991e-06      0.000e+00
 5    5.062991e-06     69            69              0               0    5.062991e-06      0.000e+00
 6    6.062991e-06     85            85              0               0    6.062991e-06      0.000e+00
 7    7.062991e-06    101           101              0               0    7.062991e-06      0.000e+00
--- B-sf
ring popcount (ph[15:0], 9945 timepoints scored from first drdy rise at index 891, t=1063.0 ns, of 10836 accepted): min 0 max 2; timepoints with popcount != 1: 116; longest != 1 run 0.27 ns; histogram {0: 92, 1: 9829, 2: 24}
ring popcount != 1 runs longer than 5 ns: 0
rc=0 wall=261.878441601
 #   drdy rise (s)    exp  settled code  settled |err|  inst max |err|          at (s)  dt after rise
 1    1.062992e-06      5             5              0               0    1.062992e-06      0.000e+00
 2    2.062992e-06     21            21              0               0    2.062992e-06      0.000e+00
 3    3.062992e-06     37            37              0               0    3.062992e-06      0.000e+00
 4    4.062992e-06     53            53              0               0    4.062992e-06      0.000e+00
 5    5.062992e-06     69            69              0               0    5.062992e-06      0.000e+00
 6    6.062992e-06     85            85              0               0    6.062992e-06      0.000e+00
 7    7.062992e-06    101           101              0               0    7.062992e-06      0.000e+00
 8    8.062992e-06    117           117              0               0    8.062992e-06      0.000e+00
 9    9.062992e-06    133           133              0               0    9.062992e-06      0.000e+00
10    1.006299e-05    149           149              0               0    1.006299e-05      0.000e+00
11    1.106299e-05    165           165              0               0    1.106299e-05      0.000e+00
12    1.206299e-05    181           181              0               0    1.206299e-05      0.000e+00
```

#### B. Differential n-side selects at the raw peak

Run from the repository root. This writes each shortened deck and its raw
ngspice log to a separate scratch directory.

```sh
out=$(mktemp -d)
replay=sim/sar-logic-functional-gates/investigations/20261210-issue-854-select-replay.py
for point in ss_-40c_2.97v ss_-40c_3.30v ss_27c_3.63v sf_125c_2.97v; do
    python3 "$replay" "$point" "$out/$point" || exit 1
done
```

The replay uses the committed functional gate deck and the harness's corner
libraries, temperature and supply. It saves `df_nside` and
both select voltages at each weight from 256 down to 1. Starting at the
manifest's 1.5 µs scoring boundary, the replay finds the accepted row with the
largest `df_nside` and reads all 18 voltages at that row index. For every
accepted row within ±0.4 ns it checks each high/low pair for simultaneous
assertion (both strictly above VDD/2). This also detects a double selection
on one weight when another weight has neither leg asserted.

The capped sum is a diagnostic computed on the peak row as
`sum(min(V_leg, VDD) for each of the 18 legs) / VDD`. Subtracting it from
the raw sum gives the contribution from voltage above the rail. The fleet
verdict uses the raw sum.

| Corner | Fleet maximum | Replay maximum | Peak time (µs) | Capped sum at peak | Asserted legs at peak | Accepted rows in ±0.4 ns | Rows with a high/low overlap |
|---|---:|---:|---:|---:|---:|---:|---:|
| `ss_-40c_2.97v` | 9.16026 | 9.16025565 | 2.0008412498 | 9.005510 | 9 | 5 | 0 |
| `ss_-40c_3.30v` | 9.15974 | 9.15974337 | 2.0007627995 | 9.006413 | 9 | 5 | 0 |
| `ss_27c_3.63v` | 9.14065 | 9.14065100 | 33.0007808330 | 9.006361 | 9 | 5 | 0 |
| `sf_125c_2.97v` | 9.12987 | 9.12987078 | 2.0008579219 | 9.007615 | 9 | 5 | 0 |

All four maxima reproduce the fleet values to six significant figures.
At each peak exactly one of the two legs per weight exceeds VDD/2. No
weight has both legs above that threshold on any of the 20 accepted rows
in the four windows. The capped values lie below 9.1 on those peak rows.
These observations concern the sampled points in the shortened transients.

The original shortened fleet-deck replays below used two additional
behavioral sources. The committed replay obtains the leg count and voltages
directly from the saved nodes. In the original transcript, “at that instant”
uses the six-significant-digit peak **time** printed by ngspice. A lookup
there interpolates between accepted rows. At `ss_27c_3.63v` the original
lookup at 33.0008 µs gave 8.93853. Interpolating the new printed trace
gives 8.93852 there. Both are below the accepted peak of 9.14065 at
33.0007808330 µs. At `sf_125c_2.97v` both lookups give 9.11459 against
the peak of 9.12987. The replay prints that interpolated value separately
from the accepted peak sample and lists the per-weight voltages for both.

```
== ss_-40c_2p97v: vdd0-2p97v .temp -40.0 stop=2.6u wall=21s
   probe  (tran to 2.6u): nside_df = ('9.16026e+00', '2.00084e-06')
   at 2.00084 us: nside=('9.15920e+00', None), boolean select-leg count max/min in +-0.4 ns = ('9.00000e+00', '2.00084e-06') / ('2.00000e+00', '2.00123e-06')
   sel_hi_n / sel_lo_n per weight at that instant (V): {256: ('3.01000e+00', '4.82851e-07'), 128: ('3.01000e+00', '4.82874e-07'), 64: ('3.01000e+00', '4.82900e-07'), 32: ('3.01000e+00', '4.82931e-07'), 16: ('3.01000e+00', '4.82968e-07'), 8: ('6.70309e-03', '2.97009e+00'), 4: ('3.13396e+00', '2.41464e-06'), 2: ('9.54800e-03', '2.97012e+00'), 1: ('3.06242e+00', '2.34923e-06')}
   per-weight PEAK of sel_hi_n / sel_lo_n within +-0.4 ns (V): {256: ('3.01026e+00', '3.80329e-06'), 128: ('3.01026e+00', '3.80326e-06'), 64: ('3.01026e+00', '3.80323e-06'), 32: ('3.01026e+00', '3.80319e-06'), 16: ('3.01026e+00', '3.80314e-06'), 8: ('1.28887e-02', '3.05738e+00'), 4: ('3.13504e+00', '2.43756e-06'), 2: ('1.15214e-02', '2.97612e+00'), 1: ('3.06303e+00', '2.37163e-06')}
   err_df hi/lo = ('0.00000e+00', '2.60000e-06') / ('0.00000e+00', '2.60000e-06'); err_se_hi = ('0.00000e+00', '2.60000e-06')
== ss_-40c_3p30v: vdd1-3p3v .temp -40.0 stop=2.6u wall=22s
   probe  (tran to 2.6u): nside_df = ('9.15974e+00', '2.00076e-06')
   at 2.00076 us: nside=('9.15708e+00', None), boolean select-leg count max/min in +-0.4 ns = ('9.00000e+00', '2.00076e-06') / ('2.00000e+00', '2.00110e-06')
   sel_hi_n / sel_lo_n per weight at that instant (V): {256: ('3.34340e+00', '9.20547e-07'), 128: ('3.34340e+00', '9.20585e-07'), 64: ('3.34340e+00', '9.20629e-07'), 32: ('3.34340e+00', '9.20680e-07'), 16: ('3.34340e+00', '9.20741e-07'), 8: ('8.43789e-03', '3.30011e+00'), 4: ('3.48237e+00', '3.50848e-06'), 2: ('1.23607e-02', '3.30015e+00'), 1: ('3.39791e+00', '3.41430e-06')}
   per-weight PEAK of sel_hi_n / sel_lo_n within +-0.4 ns (V): {256: ('3.34413e+00', '4.07547e-06'), 128: ('3.34413e+00', '4.07542e-06'), 64: ('3.34413e+00', '4.07537e-06'), 32: ('3.34413e+00', '4.07530e-06'), 16: ('3.34413e+00', '4.07523e-06'), 8: ('1.44553e-02', '3.32694e+00'), 4: ('3.48548e+00', '3.59338e-06'), 2: ('1.25690e-02', '3.31418e+00'), 1: ('3.39957e+00', '3.49724e-06')}
   err_df hi/lo = ('0.00000e+00', '2.60000e-06') / ('0.00000e+00', '2.60000e-06'); err_se_hi = ('0.00000e+00', '2.60000e-06')
== sf_125c_2p97v: vdd0-2p97v .temp 125.0 stop=2.6u wall=23s
   probe  (tran to 2.6u): nside_df = ('9.12987e+00', '2.00086e-06')
   at 2.00086 us: nside=('9.11459e+00', None), boolean select-leg count max/min in +-0.4 ns = ('9.00000e+00', '2.00104e-06') / ('2.00000e+00', '2.00125e-06')
   sel_hi_n / sel_lo_n per weight at that instant (V): {256: ('2.99498e+00', '-3.81462e-07'), 128: ('2.99498e+00', '-3.81441e-07'), 64: ('2.99498e+00', '-3.81418e-07'), 32: ('2.99498e+00', '-3.81391e-07'), 16: ('2.99498e+00', '-3.81358e-07'), 8: ('9.21820e-03', '2.97008e+00'), 4: ('3.09484e+00', '2.60970e-06'), 2: ('1.36644e-02', '2.97015e+00'), 1: ('3.03749e+00', '2.47141e-06')}
   per-weight PEAK of sel_hi_n / sel_lo_n within +-0.4 ns (V): {256: ('3.00067e+00', '1.21129e-05'), 128: ('3.00067e+00', '1.21130e-05'), 64: ('3.00067e+00', '1.21130e-05'), 32: ('3.00067e+00', '1.21130e-05'), 16: ('3.00067e+00', '1.21131e-05'), 8: ('2.12011e-02', '2.99633e+00'), 4: ('3.10613e+00', '8.34220e-06'), 2: ('2.51048e-02', '2.97189e+00'), 1: ('3.04338e+00', '8.80399e-06')}
   err_df hi/lo = ('0.00000e+00', '2.60000e-06') / ('0.00000e+00', '2.60000e-06'); err_se_hi = ('0.00000e+00', '2.60000e-06')
== ss_27c_3p63v: vdd2-3p63v .temp 27.0 stop=33.5u wall=305s
   probe  (tran to 33.5u): nside_df = ('9.14065e+00', '3.30008e-05')
   at 33.0008 us: nside=('8.93853e+00', None), boolean select-leg count max/min in +-0.4 ns = ('9.00000e+00', '3.30009e-05') / ('2.00000e+00', '3.30011e-05')
   sel_hi_n / sel_lo_n per weight at that instant (V): {256: ('1.04437e-02', '3.62977e+00'), 128: ('3.58434e+00', '1.55919e-06'), 64: ('3.58434e+00', '1.55924e-06'), 32: ('3.58434e+00', '1.55931e-06'), 16: ('3.58434e+00', '1.55939e-06'), 8: ('3.58433e+00', '1.55948e-06'), 4: ('3.60784e+00', '4.13325e-06'), 2: ('1.42325e-02', '3.63029e+00'), 1: ('3.63259e+00', '4.05620e-06')}
   per-weight PEAK of sel_hi_n / sel_lo_n within +-0.4 ns (V): {256: ('1.92109e-02', '3.72337e+00'), 128: ('3.67134e+00', '9.45495e-06'), 64: ('3.67134e+00', '9.45489e-06'), 32: ('3.67134e+00', '9.45482e-06'), 16: ('3.67134e+00', '9.45474e-06'), 8: ('3.67134e+00', '9.45465e-06'), 4: ('3.81350e+00', '4.16292e-06'), 2: ('1.72798e-02', '3.69829e+00'), 1: ('3.72692e+00', '4.44325e-06')}
   err_df hi/lo = ('0.00000e+00', '3.35000e-05') / ('0.00000e+00', '3.35000e-05'); err_se_hi = ('0.00000e+00', '3.35000e-05')
```

#### C. Single-ended real hold against reference hold, conversion ending at the second `drdy` rise

```
--- ss / 125 / 2.97
 #   drdy rise (s)    exp  settled code  settled |err|  inst max |err|          at (s)  dt after rise
 1    0.000000e+00      0          1023           1023            1023    0.000000e+00      0.000e+00
 2    1.063465e-06      6             5              1               1    1.063465e-06      0.000e+00
 3    2.063465e-06     22            21              1               1    2.063465e-06      0.000e+00
LSB = 2.900391 mV; ramp at 1.3 us = 0.061862 V = 21.3290 LSB
real  samp_tp_n falls through vdd/2 between 1.332108 and 1.336847 us (accepted points 4.738 ns apart); v(in) there = 21.8896 LSB
ref   sampd    falls through vdd/2 between 1.345857 and 1.346722 us (accepted points 0.865 ns apart); v(in) there = 22.0476 LSB
v(se_shp) held at 1.6 us = 0.063378 V = 21.8516 LSB
v(se_shxp) held at 1.6 us = 0.063926 V = 22.0406 LSB
reference minus real hold = +0.1890 LSB
--- tt / 27 / 3.30
 #   drdy rise (s)    exp  settled code  settled |err|  inst max |err|          at (s)  dt after rise
 1    1.063050e-06      5             5              0               0    1.063050e-06      0.000e+00
 2    2.063050e-06     21            21              0               0    2.063050e-06      0.000e+00
LSB = 3.222656 mV; ramp at 1.3 us = 0.068830 V = 21.3581 LSB
real  samp_tp_n falls through vdd/2 between 1.318209 and 1.319956 us (accepted points 1.746 ns apart); v(in) there = 21.6193 LSB
ref   sampd    falls through vdd/2 between 1.330242 and 1.331516 us (accepted points 1.274 ns apart); v(in) there = 21.8043 LSB
v(se_shp) held at 1.6 us = 0.069626 V = 21.6053 LSB
v(se_shxp) held at 1.6 us = 0.070235 V = 21.7940 LSB
reference minus real hold = +0.1887 LSB
--- ss / 125 / 3.30
 #   drdy rise (s)    exp  settled code  settled |err|  inst max |err|          at (s)  dt after rise
 1    1.063383e-06      5           512            507             507    1.063383e-06      0.000e+00
 2    2.063383e-06     21            21              0               0    2.063383e-06      0.000e+00
LSB = 3.222656 mV; ramp at 1.3 us = 0.068576 V = 21.2793 LSB
real  samp_tp_n falls through vdd/2 between 1.329079 and 1.333141 us (accepted points 4.062 ns apart); v(in) there = 21.8303 LSB
ref   sampd    falls through vdd/2 between 1.342378 and 1.343114 us (accepted points 0.736 ns apart); v(in) there = 21.9898 LSB
v(se_shp) held at 1.6 us = 0.070247 V = 21.7977 LSB
v(se_shxp) held at 1.6 us = 0.070847 V = 21.9839 LSB
reference minus real hold = +0.1862 LSB
```

#### D. Single-ended comparator input before each clock edge, conversion ending at 2.063465 µs, `ss_125c_2.97v`

```
edge    1.4376 us: residue before = +1421.6217 mV = +490.148 LSB  (cmpo 2.970)
edge    1.5001 us: residue before = +679.1217 mV = +234.148 LSB  (cmpo 2.970)
edge    1.5626 us: residue before = +307.8718 mV = +106.148 LSB  (cmpo 2.970)
edge    1.6251 us: residue before = +122.2468 mV = +42.148 LSB  (cmpo 2.970)
edge    1.6876 us: residue before =  +29.4343 mV = +10.148 LSB  (cmpo 2.970)
edge    1.7501 us: residue before =  -16.9720 mV =  -5.852 LSB  (cmpo -0.000)
edge    1.8126 us: residue before =   +6.2311 mV =  +2.148 LSB  (cmpo 2.970)
edge    1.8751 us: residue before =   -5.3704 mV =  -1.852 LSB  (cmpo 0.000)
edge    1.9376 us: residue before =   +0.4304 mV =  +0.148 LSB  (cmpo 2.970)
edge    2.0001 us: residue before =   -2.4699 mV =  -0.852 LSB  (cmpo -0.000)
```

#### E. The whole 64.3 µs at `ss_125c_2.97v`, `se` loop

```
ring popcount (ph[15:0], 51889 timepoints scored from first drdy rise at index 849, t=1063.5 ns, of 52738 accepted): min 0 max 2; timepoints with popcount != 1: 1265; longest != 1 run 1.02 ns; histogram {0: 1137, 1: 50624, 2: 128}
ring popcount != 1 runs longer than 5 ns: 0
rc=0 wall=820s
 #   drdy rise (s)    exp  settled code  settled |err|  inst max |err|          at (s)  dt after rise   reg settle
 1    0.000000e+00      0          1023           1023            1023    0.000000e+00      0.000e+00          n/a
 2    1.063465e-06      6             5              1               1    1.063465e-06      0.000e+00    0.000e+00
 3    2.063465e-06     22            21              1               1    2.063465e-06      0.000e+00    0.000e+00
 4    3.063465e-06     38            37              1               1    3.063465e-06      0.000e+00    0.000e+00
   ...
61    6.006347e-05    950           949              1               1    6.006347e-05      0.000e+00    0.000e+00
62    6.106347e-05    966           965              1               1    6.106347e-05      0.000e+00    0.000e+00
63    6.206347e-05    982           981              1               1    6.206347e-05      0.000e+00    0.000e+00
64    6.306347e-05    998           997              1               1    6.306347e-05      0.000e+00    0.000e+00
65    6.406347e-05   1014          1013              1               1    6.406347e-05      0.000e+00    0.000e+00
```

#### F. Differential hold and settled code at SS, 125 °C, 2.97 V

Run from the repository root with the same deck and PDK as part B.

```sh
out=$(mktemp -d)
python3 design/sar-logic/flow/probe_code_readout.py sar-logic-functional-gates \
    --tag df --corner ss --temp 125 --vdd 2.97 --until 2.3u \
    --nodes df_shp,df_shn,df_shxp,df_shxn,df_samp_tp_n,df_sampd,df_err --keep "$out"
# First accepted sample at or after 2.08 us in each printed table
awk '/^---READOUT/ {name=$0; shown=0} /^[0-9]+[[:space:]]/ && $2 >= 2.08e-6 && !shown {print name, $0; shown=1}' \
    "$out/readout_ss_125c_2.97v.log"
```

The differential loop's `df_samp_tp_n` falls through VDD/2 between 1.332108
and 1.336847 µs. Its delayed reference control `df_sampd` crosses between
1.345857 and 1.346722 µs. The second conversion's `df_drdy` rises at
2.063465 µs. The following values share one accepted sample at
2.0866676551 µs, inside its settled, scored window.

| Hold | Positive (V) | Negative (V) | Difference (V) | 512 + difference / LSB | Quantized code |
|---|---:|---:|---:|---:|---:|
| Actual (`df_shp`, `df_shn`) | 0.063378268 | 2.906621732 | −2.843243465 | 21.85163 | 21 |
| Reference (`df_shxp`, `df_shxn`) | 0.063926419 | 2.906073581 | −2.842147162 | 22.04062 | 22 |

Here the differential LSB is 2.97 V / 512. The deck floors the normalized
difference, adds midscale (512), and clips to [0, 1023]. The delayed
reference moves the differential input by +0.18899 LSB across an integer
boundary. At this sample `df_code` is 21, `df_exp` is 22 and the gated
`df_err` is −1. This local replay explains a scored differential conversion.
The fleet record reports extrema over the full 64.5 µs transient.
