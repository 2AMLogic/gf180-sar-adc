# Investigation 20261227-issue-1436-extraction-refresh

This is not a `sim/run_corners.py` evidence record and scores no grid of its
own. It is the old-vs-new comparison of two committed pairs of records, so an
outside reader can re-derive every number below from `records/` with the two
scripts named here. It sits in `investigations/`, next to `records/`, so the
append-only `records/` tree is not edited.

- **Date**: 2026-12-27 (UTC)
- **Issue**: #1436 (part of #886: refresh the extracted campaigns the 2026-12-27 layout made stale)
- **Base commit**: `77e01c96c9c371332d04f37724d109c29da1b6d1` (`origin/main`), clean tree; the records below were taken on branch `feature/issue-1436` at `77e01c96` (arm 1) and `ee255f62` (arm 2, arm 1's record committed), both clean.
- **ADC_TOP extraction**: `20261227-181227-015a77f8` ([layout/adc-top/parasitics/records/20261227-181227-015a77f8.md](../../../layout/adc-top/parasitics/records/20261227-181227-015a77f8.md))
- **Companion files** (outputs committed verbatim): the batch probes and the same-deck control in [`20261227-issue-1436-batch-probe.txt`](20261227-issue-1436-batch-probe.txt); the spec-row verdict script in [`20261227-issue-1436-spec-rows.py`](20261227-issue-1436-spec-rows.py); the paired V_DD-effect script in [`20261227-issue-1436-paired-effect.py`](20261227-issue-1436-paired-effect.py).
- **Tools**: `sim/dr0014-sampling/requal_delta.py OLD NEW` (largest |new - old| per measurement over the matched corner ids; tolerance max(1e-3, 1 % of the larger magnitude), a reporting threshold that relaxes no spec value) and `20261227-issue-1436-spec-rows.py OLD NEW` (worst corner of each record against the existing thresholds, and the verdict before and after).

## The two arms

| arm | deck (testbench sha256 as recorded) | superseded record (old) | new record (this refresh) | fleet jobs (new) | grid | overall |
|---|---|---|---|---|---|---|
| 1, ideal V_DD control | committed `testbench-extracted/tb_dr0014_sampling_extracted.spice`, `3fb220867a4acc50d4510d76a6d9dd4553763764381a66ea88a0d3a0f86477e6` | [`20261020-231428-0bf0747`](../records/20261020-231428-0bf0747.md) (deck `4fea809d68eba487643e166fb30011b5bbf3c32056644778afab98ecfdf1dd2f`) | [`20261227-221925-77e01c9`](../records/20261227-221925-77e01c9.md) | `klt-sim-cd979c206602`, `-9268f5842f5b`, `-daeeadf4f537`, `-5584b0286962`, `-95a71312a082`, `-407657cdad0d` | 27/27 | PASS |
| 2, shared V_DD pin network | `gen_vdd_variant.py` of the same deck (3 ohm || 477.46 nH, 40 nF, 1 MHz corner; #393 / DR-0036), `0ff7a61b6516dd15044b5f6b11bee33a704691f3a87d4a09d62b54de492e2808` | [`20261020-235636-0bf0747`](../records/20261020-235636-0bf0747.md) (variant `cc6d2b44b73b0da359196a95ba42f0cdc86b8cb89cb81b66b6e2dba0854b465c` of deck `4fea809d`) | [`20261227-223624-ee255f6`](../records/20261227-223624-ee255f6.md) | `klt-sim-2221abd8acff`, `-7590923033d9`, `-06485492d7ef`, `-6fd6b729c702`, `-648228f04107`, `-1ba00972b195` | 27/27 | PASS |

Both new records: tt/ss/ff x -40/27/125 C x 2.97/3.30/3.63 V, 27 distinct completed points each (54 total, no `n/a` cell, no error point, no reclaimed or failed fleet member; every job `done`, runner klt 0.10.0 `match`), ngspice 47 on the fleet, client klt `0.10.14.dev1254+g7a6dc17f8b51`, open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (pins satisfied), manifest sha256 `8eab6926ae7baacd94d66a255fc9556ce345440fa089562f72458e15392a8819` (unchanged since the superseded records). The grid was submitted as `--timeout 600 --max-units-per-job 5 --max-in-flight 2 --max-concurrent-jobs 2 --capacity-retries 2` with the harness's 600 s capacity wait; see the probe file for why 600 s.

The superseded deck `4fea809d` is the deck as committed at `800bf53` (2026-10-06). Between that commit and `77e01c96` the generator re-emitted it nine times over layout changes (git log of the file: CO.1 contact tiling 2026-11-16, the DR-0048 latch-up tap lattice 2026-11-17, the DR-0050 decode-bank shared-S/D fold 2026-11-21, the klt 0.10.0 re-baseline 2026-12-18, the edge-pin interface of #1382 2026-12-24). Counted on the two deck files' `.SUBCKT ADC_TOP` blocks: pfet 148 -> 220, nfet 148 -> 148, parasitic R 3233 -> 3521, parasitic C 586 -> 576, 1024 MiM unit caps in both.

## Spec-bearing rows: verdict before and after

Thresholds are the manifest's own `checks` (`bp_inj_mis_lsb` within +/-2 LSB, `samp_inl_l1/l2/l3_lsb` within +/-1 LSB, the `hold_l4_lsb` liveness window) except `tp_inj_signal_dep_lsb`, which the manifest carries in its claim text only (README.md "Gain error, systematic": <= 0.5 LSB) and which the script reads from that claim. A verdict is PASS when every matched corner lies inside the closed interval. Both tables are `20261227-issue-1436-spec-rows.py` output.

### Arm 1, ideal V_DD: `20261020-231428-0bf0747` -> `20261227-221925-77e01c9`

old 20261020-231428-0bf0747: 27 corners; new 20261227-221925-77e01c9: 27 corners; paired 27

| measurement | spec row | threshold | worst old (corner) | worst new (corner) | largest abs delta (corner) | old | new | before | after |
|---|---|---|---|---|---|---|---|---|---|
| `tp_inj_signal_dep_lsb` | Gain error, systematic (README target specification) | [-0.5, 0.5] (claim: <= 0.5 LSB) | 0.00098101 (`ff_-40c_3.63v`) | 0.0010629 (`ff_-40c_3.63v`) | +0.000197221 (`ff_125c_2.97v`) | 0.00039146 | 0.000588681 | PASS | PASS |
| `bp_inj_mis_lsb` | Offset (side-to-side injection mismatch) | [-2, 2] (manifest checks) | -0.00567326 (`ff_27c_3.30v`) | -0.00788518 (`ff_-40c_3.63v`) | -0.00221899 (`ff_-40c_3.63v`) | -0.00566619 | -0.00788518 | PASS | PASS |
| `samp_inl_l1_lsb` | INL, endpoint fit at 1/4 scale | [-1, 1] (manifest checks) | 0.306898 (`ss_-40c_2.97v`) | 0.306292 (`ss_-40c_2.97v`) | -0.00062156 (`ff_125c_2.97v`) | 0.00514096 | 0.0045194 | PASS | PASS |
| `samp_inl_l2_lsb` | INL, endpoint fit at 1/2 scale | [-1, 1] (manifest checks) | -0.000718224 (`ss_-40c_2.97v`) | -0.000661956 (`ss_-40c_2.97v`) | +0.000102273 (`tt_125c_2.97v`) | -0.000502412 | -0.000400139 | PASS | PASS |
| `samp_inl_l3_lsb` | INL, endpoint fit at 3/4 scale | [-1, 1] (manifest checks) | -0.308349 (`ss_-40c_2.97v`) | -0.307657 (`ss_-40c_2.97v`) | +0.0007271 (`ff_27c_2.97v`) | -0.0177385 | -0.0170114 | PASS | PASS |
| `hold_l4_lsb` | end-to-end liveness window (not a spec row) | [-1200, -700] (manifest checks) | -904.485 (`ss_125c_3.63v`) | -904.021 (`ss_125c_3.63v`) | +0.574 (`ff_-40c_2.97v`) | -901.797 | -901.223 | PASS | PASS |

### Arm 2, shared V_DD pin network: `20261020-235636-0bf0747` -> `20261227-223624-ee255f6`

old 20261020-235636-0bf0747: 27 corners; new 20261227-223624-ee255f6: 27 corners; paired 27

| measurement | spec row | threshold | worst old (corner) | worst new (corner) | largest abs delta (corner) | old | new | before | after |
|---|---|---|---|---|---|---|---|---|---|
| `tp_inj_signal_dep_lsb` | Gain error, systematic (README target specification) | [-0.5, 0.5] (claim: <= 0.5 LSB) | 0.000834666 (`ff_-40c_3.63v`) | 0.00106567 (`ff_-40c_3.63v`) | +0.000231004 (`ff_-40c_3.63v`) | 0.000834666 | 0.00106567 | PASS | PASS |
| `bp_inj_mis_lsb` | Offset (side-to-side injection mismatch) | [-2, 2] (manifest checks) | -0.00577765 (`ff_-40c_3.63v`) | -0.00797845 (`ff_-40c_3.30v`) | -0.00221602 (`ff_125c_2.97v`) | -0.0057347 | -0.00795072 | PASS | PASS |
| `samp_inl_l1_lsb` | INL, endpoint fit at 1/4 scale | [-1, 1] (manifest checks) | 0.305854 (`ss_-40c_2.97v`) | 0.305238 (`ss_-40c_2.97v`) | +0.0032646 (`ff_-40c_3.63v`) | -0.0166484 | -0.0133838 | PASS | PASS |
| `samp_inl_l2_lsb` | INL, endpoint fit at 1/2 scale | [-1, 1] (manifest checks) | -0.000702956 (`ss_-40c_2.97v`) | -0.000681268 (`ss_-40c_2.97v`) | +0.000142935 (`ff_-40c_2.97v`) | -0.000503278 | -0.000360343 | PASS | PASS |
| `samp_inl_l3_lsb` | INL, endpoint fit at 3/4 scale | [-1, 1] (manifest checks) | -0.307291 (`ss_-40c_2.97v`) | -0.306673 (`ss_-40c_2.97v`) | -0.0033867 (`ff_-40c_3.63v`) | 0.0166275 | 0.0132408 | PASS | PASS |
| `hold_l4_lsb` | end-to-end liveness window (not a spec row) | [-1200, -700] (manifest checks) | -904.492 (`ss_125c_3.63v`) | -904.029 (`ss_125c_3.63v`) | +0.584 (`ff_-40c_3.63v`) | -902.244 | -901.66 | PASS | PASS |

**Every spec-bearing row passes before and after, in both arms.** The worst corner of each row is unchanged in identity (`ff_-40c_3.63v` for `tp_inj_signal_dep_lsb`, `ss_-40c_2.97v` for the INL rows) except `bp_inj_mis_lsb`, whose worst corner moves from `ff_27c_3.30v` / `ff_-40c_3.63v` (old) to `ff_-40c_3.63v` / `ff_27c_3.30v` (new) at a magnitude that grew from 0.0057 to 0.0079 LSB against a 2 LSB bound. Margins after the refresh (bound / worst new magnitude): `tp_inj_signal_dep_lsb` 470x (arm 1) / 469x (arm 2); `bp_inj_mis_lsb` 254x / 251x; `samp_inl_l1_lsb` 3.26x / 3.28x; `samp_inl_l3_lsb` 3.25x / 3.26x; `samp_inl_l2_lsb` 1510x / 1470x.

## What moved, per arm (every measurement, largest |new - old| over the 27 matched corner ids)

`requal_delta.py` output. "moved" is the tool's reporting tolerance, not a spec verdict; the spec-bearing verdicts are the tables above.

### Arm 1: old 20261020-231428-0bf0747: 27 corners; new 20261227-221925-77e01c9: 27 corners; paired 27

| metric | corner of max \|delta\| | old | new | delta | tolerance | moved |
|---|---|---|---|---|---|---|
| `tp_inj_p_l0_lsb` | `ss_-40c_2.97v` | 0.0183498 | 0.0253363 | +0.00699 | 0.001 | yes |
| `tp_inj_n_l0_lsb` | `ss_-40c_2.97v` | 0.0174903 | 0.0244989 | +0.00701 | 0.001 | yes |
| `tp_inj_mis_l0_lsb` | `ff_125c_3.63v` | -0.000543593 | 0.000637799 | +0.00118 | 0.001 | yes |
| `tp_inj_p_l1_lsb` | `ss_-40c_2.97v` | 0.01852 | 0.0255022 | +0.00698 | 0.001 | yes |
| `tp_inj_n_l1_lsb` | `ss_-40c_2.97v` | 0.0177443 | 0.0247899 | +0.00705 | 0.001 | yes |
| `tp_inj_mis_l1_lsb` | `ff_125c_3.63v` | -0.000454227 | 0.000570124 | +0.00102 | 0.001 | yes |
| `tp_inj_p_l2_lsb` | `ss_-40c_2.97v` | 0.0185645 | 0.0255573 | +0.00699 | 0.001 | yes |
| `tp_inj_n_l2_lsb` | `ss_-40c_2.97v` | 0.0176717 | 0.0248017 | +0.00713 | 0.001 | yes |
| `tp_inj_mis_l2_lsb` | `ff_125c_3.63v` | -0.000654678 | 0.000151896 | +0.000807 | 0.001 | no |
| `tp_inj_p_l3_lsb` | `ss_-40c_2.97v` | 0.0186538 | 0.0255655 | +0.00691 | 0.001 | yes |
| `tp_inj_n_l3_lsb` | `ss_-40c_2.97v` | 0.0176497 | 0.0247702 | +0.00712 | 0.001 | yes |
| `tp_inj_mis_l3_lsb` | `ff_125c_3.63v` | -0.000861406 | -0.000273823 | +0.000588 | 0.001 | no |
| `tp_inj_p_l4_lsb` | `ss_-40c_2.97v` | 0.0183995 | 0.0252757 | +0.00688 | 0.001 | yes |
| `tp_inj_n_l4_lsb` | `ss_-40c_2.97v` | 0.017485 | 0.0246102 | +0.00713 | 0.001 | yes |
| `tp_inj_mis_l4_lsb` | `tt_-40c_2.97v` | 0.000627016 | 0.00106739 | +0.00044 | 0.001 | no |
| `tp_inj_signal_dep_lsb` | `ff_125c_2.97v` | 0.00039146 | 0.000588681 | +0.000197 | 0.001 | no |
| `bp_inj_p_lsb` | `ss_-40c_3.63v` | -0.0832035 | -0.120311 | -0.0371 | 0.0012 | yes |
| `bp_inj_n_lsb` | `ss_-40c_3.63v` | -0.0785497 | -0.113846 | -0.0353 | 0.00114 | yes |
| `bp_inj_mis_lsb` | `ff_-40c_3.63v` | -0.00566619 | -0.00788518 | -0.00222 | 0.001 | yes |
| `hold_l0_lsb` | `ff_-40c_2.97v` | 901.788 | 901.21 | -0.578 | 9.02 | no |
| `res_l0_lsb` | `ss_125c_3.63v` | 1276.44 | 1275.55 | -0.89 | 12.8 | no |
| `hold_l1_lsb` | `ff_-40c_2.97v` | 450.955 | 450.664 | -0.291 | 4.51 | no |
| `res_l1_lsb` | `ff_-40c_2.97v` | 952.718 | 952.106 | -0.612 | 9.53 | no |
| `hold_l2_lsb` | `ff_-40c_3.30v` | -0.00496191 | -0.00702203 | -0.00206 | 0.001 | yes |
| `res_l2_lsb` | `ff_-40c_2.97v` | 502.057 | 501.733 | -0.324 | 5.02 | no |
| `hold_l3_lsb` | `ff_27c_2.97v` | -450.948 | -450.661 | +0.287 | 4.51 | no |
| `res_l3_lsb` | `ff_-40c_3.30v` | 50.9681 | 50.9319 | -0.0362 | 0.51 | no |
| `hold_l4_lsb` | `ff_-40c_2.97v` | -901.797 | -901.223 | +0.574 | 9.02 | no |
| `res_l4_lsb` | `ff_125c_3.63v` | -399.958 | -399.704 | +0.254 | 4 | no |
| `samp_span_lsb` | `ff_-40c_2.97v` | -1803.59 | -1802.43 | +1.16 | 18 | no |
| `samp_gain_ratio` | `ff_-40c_2.97v` | 0.978508 | 0.977883 | -0.000625 | 0.00979 | no |
| `samp_gain_err_lsb` | `ff_-40c_3.63v` | 38.7407 | 39.8925 | +1.15 | 0.399 | yes |
| `samp_inl_l1_lsb` | `ff_125c_2.97v` | 0.00514096 | 0.0045194 | -0.000622 | 0.001 | no |
| `samp_inl_l2_lsb` | `tt_125c_2.97v` | -0.000502412 | -0.000400139 | +0.000102 | 0.001 | no |
| `samp_inl_l3_lsb` | `ff_27c_2.97v` | -0.0177385 | -0.0170114 | +0.000727 | 0.001 | no |
| `samp_inl_worst_lsb` | `ff_27c_2.97v` | 0.0177385 | 0.0170114 | -0.000727 | 0.001 | no |
| `dhold_dc0_lsb` | `ff_125c_3.30v` | 0.133546 | 0.133933 | +0.000387 | 0.00134 | no |
| `dres_dc0_lsb` | `tt_27c_3.30v` | -0.0136263 | -0.0136467 | -2.04e-05 | 0.001 | no |
| `dhold_dc1_lsb` | `ff_125c_3.63v` | 0.400246 | 0.401418 | +0.00117 | 0.00401 | no |
| `dres_dc1_lsb` | `ss_27c_3.63v` | -0.0372535 | -0.037301 | -4.75e-05 | 0.001 | no |
| `dhold_dc2_lsb` | `ff_125c_3.30v` | 1.32838 | 1.33222 | +0.00384 | 0.0133 | no |
| `dres_dc2_lsb` | `ss_27c_3.30v` | -0.123553 | -0.123623 | -7e-05 | 0.00124 | no |
| `dres_per_ff_lsb` | `ss_27c_3.30v` | -0.00123553 | -0.00123623 | -7e-07 | 0.001 | no |

### Arm 2: old 20261020-235636-0bf0747: 27 corners; new 20261227-223624-ee255f6: 27 corners; paired 27

| metric | corner of max \|delta\| | old | new | delta | tolerance | moved |
|---|---|---|---|---|---|---|
| `tp_inj_p_l0_lsb` | `ff_-40c_3.63v` | 0.100806 | 0.109354 | +0.00855 | 0.00109 | yes |
| `tp_inj_n_l0_lsb` | `ff_-40c_3.63v` | 0.0994778 | 0.107873 | +0.0084 | 0.00108 | yes |
| `tp_inj_mis_l0_lsb` | `ff_27c_3.63v` | 5.59464e-05 | 0.00103416 | +0.000978 | 0.001 | no |
| `tp_inj_p_l1_lsb` | `ff_-40c_3.63v` | 0.100933 | 0.109569 | +0.00864 | 0.0011 | yes |
| `tp_inj_n_l1_lsb` | `ff_-40c_3.63v` | 0.0997972 | 0.108167 | +0.00837 | 0.00108 | yes |
| `tp_inj_mis_l1_lsb` | `tt_-40c_3.63v` | 0.000750783 | 0.00156105 | +0.00081 | 0.001 | no |
| `tp_inj_p_l2_lsb` | `ff_-40c_3.63v` | 0.100098 | 0.108503 | +0.0084 | 0.00109 | yes |
| `tp_inj_n_l2_lsb` | `ff_-40c_3.63v` | 0.0992107 | 0.107631 | +0.00842 | 0.00108 | yes |
| `tp_inj_mis_l2_lsb` | `tt_-40c_3.30v` | 0.0006313 | 0.00135728 | +0.000726 | 0.001 | no |
| `tp_inj_p_l3_lsb` | `ff_-40c_3.63v` | 0.100765 | 0.109124 | +0.00836 | 0.00109 | yes |
| `tp_inj_n_l3_lsb` | `ff_-40c_3.63v` | 0.100076 | 0.10877 | +0.00869 | 0.00109 | yes |
| `tp_inj_mis_l3_lsb` | `tt_-40c_3.30v` | 0.000580309 | 0.00125079 | +0.00067 | 0.001 | no |
| `tp_inj_p_l4_lsb` | `ff_-40c_3.63v` | 0.100454 | 0.10883 | +0.00838 | 0.00109 | yes |
| `tp_inj_n_l4_lsb` | `ff_-40c_3.63v` | 0.0999703 | 0.108577 | +0.00861 | 0.00109 | yes |
| `tp_inj_mis_l4_lsb` | `tt_-40c_3.30v` | 0.000382551 | 0.000978728 | +0.000596 | 0.001 | no |
| `tp_inj_signal_dep_lsb` | `ff_-40c_3.63v` | 0.000834666 | 0.00106567 | +0.000231 | 0.001 | no |
| `bp_inj_p_lsb` | `ss_27c_2.97v` | -0.0833361 | -0.121436 | -0.0381 | 0.00121 | yes |
| `bp_inj_n_lsb` | `ss_27c_2.97v` | -0.0786739 | -0.114941 | -0.0363 | 0.00115 | yes |
| `bp_inj_mis_lsb` | `ff_125c_2.97v` | -0.0057347 | -0.00795072 | -0.00222 | 0.001 | yes |
| `hold_l0_lsb` | `ff_-40c_3.63v` | 902.234 | 901.646 | -0.588 | 9.02 | no |
| `res_l0_lsb` | `ff_-40c_3.63v` | 1266.9 | 1266.03 | -0.87 | 12.7 | no |
| `hold_l1_lsb` | `ff_-40c_3.63v` | 451.098 | 450.806 | -0.292 | 4.51 | no |
| `res_l1_lsb` | `ff_-40c_2.97v` | 952.718 | 952.107 | -0.611 | 9.53 | no |
| `hold_l2_lsb` | `ff_-40c_3.30v` | -0.00494406 | -0.00737663 | -0.00243 | 0.001 | yes |
| `res_l2_lsb` | `ff_-40c_2.97v` | 502.057 | 501.732 | -0.325 | 5.02 | no |
| `hold_l3_lsb` | `ff_-40c_3.63v` | -451.108 | -450.82 | +0.288 | 4.51 | no |
| `res_l3_lsb` | `ff_-40c_3.30v` | 50.9676 | 50.9312 | -0.0364 | 0.51 | no |
| `hold_l4_lsb` | `ff_-40c_3.63v` | -902.244 | -901.66 | +0.584 | 9.02 | no |
| `res_l4_lsb` | `ff_27c_2.97v` | -399.848 | -399.594 | +0.254 | 4 | no |
| `samp_span_lsb` | `ff_-40c_3.63v` | -1804.48 | -1803.31 | +1.17 | 18 | no |
| `samp_gain_ratio` | `ff_-40c_3.63v` | 0.978992 | 0.978356 | -0.000636 | 0.00979 | no |
| `samp_gain_err_lsb` | `ff_-40c_3.63v` | 38.7226 | 39.8935 | +1.17 | 0.399 | yes |
| `samp_inl_l1_lsb` | `ff_-40c_3.63v` | -0.0166484 | -0.0133838 | +0.00326 | 0.001 | yes |
| `samp_inl_l2_lsb` | `ff_-40c_2.97v` | -0.000503278 | -0.000360343 | +0.000143 | 0.001 | no |
| `samp_inl_l3_lsb` | `ff_-40c_3.63v` | 0.0166275 | 0.0132408 | -0.00339 | 0.001 | yes |
| `samp_inl_worst_lsb` | `ff_-40c_3.63v` | 0.0166484 | 0.0133838 | -0.00326 | 0.001 | yes |
| `dhold_dc0_lsb` | `ff_125c_3.30v` | 0.133549 | 0.133936 | +0.000387 | 0.00134 | no |
| `dres_dc0_lsb` | `tt_27c_2.97v` | -0.013596 | -0.0136155 | -1.95e-05 | 0.001 | no |
| `dhold_dc1_lsb` | `ff_125c_3.30v` | 0.400174 | 0.401345 | +0.00117 | 0.00401 | no |
| `dres_dc1_lsb` | `ss_27c_3.63v` | -0.0372452 | -0.0372891 | -4.39e-05 | 0.001 | no |
| `dhold_dc2_lsb` | `ff_125c_3.30v` | 1.32841 | 1.33225 | +0.00384 | 0.0133 | no |
| `dres_dc2_lsb` | `ff_-40c_3.63v` | -0.150797 | -0.150947 | -0.00015 | 0.00151 | no |
| `dres_per_ff_lsb` | `ff_-40c_3.63v` | -0.00150797 | -0.00150947 | -1.5e-06 | 0.001 | no |

### Reading the movers

17 of 43 measurements moved in arm 1 and 18 of 43 in arm 2. They fall into five groups; none is a ratified-spec quantity except where said.

| group | measurements | arm 1 largest move (corner) | arm 2 largest move (corner) | what it is |
|---|---|---|---|---|
| top-plate switch injection, per level | `tp_inj_p_l0..l4_lsb`, `tp_inj_n_l0..l4_lsb` (10) | +0.00713 (`ss_-40c_2.97v`, `tp_inj_n_l2_lsb`), old 0.0176717 -> new 0.0248017 (+40 %) | +0.00869 (`ff_-40c_3.63v`, `tp_inj_n_l3_lsb`), old 0.100076 -> new 0.10877 (+8.7 %) | intermediate per-level terms; their signal-dependent spread is the spec-bearing `tp_inj_signal_dep_lsb`, which did not move (max +0.00023) |
| per-level side-to-side mismatch | `tp_inj_mis_l0_lsb`, `tp_inj_mis_l1_lsb` (arm 1 only) | +0.00118 / +0.00102 (`ff_125c_3.63v`), sign flip at about 5e-4 LSB | not moved (max +0.00098, below tolerance) | intermediate; the spec-bearing sum of mismatches is `bp_inj_mis_lsb` |
| bottom-plate switch injection | `bp_inj_p_lsb`, `bp_inj_n_lsb` | -0.0371 / -0.0353 (`ss_-40c_3.63v`), -0.0832 -> -0.1203 (-45 %) | -0.0381 / -0.0363 (`ss_27c_2.97v`), -0.0833 -> -0.1214 | the common-mode part of the bottom-plate injection; cancels side to side, so only its mismatch is graded |
| **spec-bearing** side-to-side mismatch | `bp_inj_mis_lsb` | -0.00222 (`ff_-40c_3.63v`), -0.00567 -> -0.00789 | -0.00222 (`ff_125c_2.97v`), -0.00573 -> -0.00795 | Offset row, +/-2 LSB: PASS before and after (above) |
| held value at mid-scale | `hold_l2_lsb` | -0.00206 (`ff_-40c_3.30v`), -0.00496 -> -0.00702 | -0.00243 (`ff_-40c_3.30v`) | the f = 0.5 held top plate, a value that is ~0 LSB by construction; the INL rows are built from it and did not move beyond 0.0007 LSB (arm 1) |
| sampling-path gain error | `samp_gain_err_lsb` | +1.15 (`ff_-40c_3.63v`), 38.7407 -> 39.8925 (+3.0 %) | +1.17 (`ff_-40c_3.63v`), 38.7226 -> 39.8935 | NOT a ratified row: the full k = C_arr/(C_arr+C_par) attenuation, which DR-0014 shows cancels from the comparator decision (the manifest says so in its `hold_l4_lsb` check); `samp_gain_ratio` 0.978508 -> 0.977883 |
| INL at the 1/4 and 3/4 points (arm 2 only) | `samp_inl_l1_lsb`, `samp_inl_l3_lsb`, `samp_inl_worst_lsb` | not moved (max 0.00073) | +0.00326 / -0.00339 (`ff_-40c_3.63v`), -0.0166 -> -0.0134 (smaller) | spec-bearing INL row: PASS before and after (above); the worst corner `ss_-40c_2.97v` is unchanged at 0.3059 -> 0.3052 LSB |

Not moved in either arm: `tp_inj_signal_dep_lsb` (spec-bearing; at most +0.00023 LSB), `samp_inl_l2_lsb`, `samp_span_lsb`, `samp_gain_ratio`, the `hold_*`/`res_*` levels other than `hold_l2_lsb` (every move below 0.08 % of the value, largest on `res_l3_lsb`), and all seven Group C residue terms (`dhold_*`, `dres_*`, every move below 0.3 %).

## Attribution: the deck, not the toolchain

Between each old/new pair the manifest bytes (sha256 `8eab6926...`), the PDK pin (`f6eeac7...`), the models library (`f6f4a96e...`) and the harness formulas are identical; the deck differs, and so does the fleet toolchain (ngspice 46 / runner klt 0.7.0 then, ngspice 47 / runner klt 0.10.0 now). A same-deck control separates the two: the superseded deck `4fea809d` re-run on today's fleet at `ss_-40c_2.97v` (job `klt-sim-a0b6ad192f5e`, [`20261227-issue-1436-batch-probe.txt`](20261227-issue-1436-batch-probe.txt), CONTROL) reproduced all 43 printed values of the superseded record's `ss_-40c_2.97v` row exactly, at the corner where 10 of the arm-1 movers are largest. The toolchain change therefore contributes nothing visible at the printed precision at that corner, and the deltas above are attributable to the deck. This is one corner; the #623 note's cross-host offset (~0.007 LSB on `tp_inj_p/n`, macOS vs Linux, same deck bytes) is a different comparison and does not apply to two fleet runs.

The direction is consistent with what the newer extraction carries -- more parasitic capacitance and resistance around the array and its pins (layout/adc-top/README.md, "What this made stale": about 2.5-2.8 fF and 6-8 ohm on each of `pinp`, `pinn`, `vcm`, `vref`; about 4.2 fF and 9 ohm on each comparator pin): a larger top-plate parasitic lowers k, which raises `(1 - k) * 1843.2` in `samp_gain_err_lsb`, and a larger bottom-plate switch injection raises `bp_inj_p/n`. That reading is not proven here; what is established is the measured sign and size of each move, with the engine change excluded at one corner.

## The V_DD pin network's paired effect, old pair vs new pair

Effect = (V_DD-network arm) - (ideal arm) at the same corner, computed for both the old pair and the new pair, as `sim/requalification-595-dr0014-sampling.md` did for the old pair alone. Output of [`20261227-issue-1436-paired-effect.py`](20261227-issue-1436-paired-effect.py), verbatim:

```

| measurement | V_DD-network effect old (V_DD arm - ideal arm) at its largest-abs corner | same corner, new | largest |old effect - new effect| (corner) |
|---|---|---|---|---|
| `res_l0_lsb` | +0.48 (`ff_-40c_3.63v`) | +0.02 | -0.46 (`ff_-40c_3.63v`) |
| `samp_span_lsb` | -0.03 (`tt_-40c_3.30v`) | -0.03 | +0.02 (`ff_-40c_3.63v`) |
| `samp_gain_err_lsb` | -0.0309 (`ff_-40c_2.97v`) | -0.0306 | +0.0191 (`ff_-40c_3.63v`) |
| `tp_inj_n_l0_lsb` | -0.0131102 (`ff_-40c_3.63v`) | -1.7e-05 | +0.01309 (`ff_-40c_3.63v`) |
| `tp_inj_n_l1_lsb` | -0.0128718 (`ff_-40c_3.63v`) | -1.8e-05 | +0.01285 (`ff_-40c_3.63v`) |
| `tp_inj_n_l3_lsb` | -0.012825 (`ff_-40c_3.63v`) | -1.7e-05 | +0.01281 (`ff_-40c_3.63v`) |
| `tp_inj_n_l4_lsb` | -0.0127777 (`ff_-40c_3.63v`) | -1.8e-05 | +0.01276 (`ff_-40c_3.63v`) |
| `tp_inj_n_l2_lsb` | -0.0126613 (`ff_-40c_3.63v`) | -2e-05 | +0.01264 (`ff_-40c_3.63v`) |
| `tp_inj_p_l4_lsb` | -0.012612 (`ff_-40c_3.63v`) | -1.8e-05 | +0.01259 (`ff_-40c_3.63v`) |
| `tp_inj_p_l3_lsb` | -0.012385 (`ff_-40c_3.63v`) | -1.9e-05 | +0.01237 (`ff_-40c_3.63v`) |
| `tp_inj_p_l1_lsb` | -0.012328 (`ff_-40c_3.63v`) | -1.8e-05 | +0.01231 (`ff_-40c_3.63v`) |
| `tp_inj_p_l0_lsb` | -0.012283 (`ff_-40c_3.63v`) | -1.9e-05 | +0.01226 (`ff_-40c_3.63v`) |

24 of 43 measurements have a V_DD-network effect that itself moved beyond the requal_delta tolerance between the old and new pair; largest ratio to tolerance 95.8 (`res_l0_lsb`).

samp_gain_err_lsb V_DD-network effect at tt_-40c_3.63v: old -0.0302 new -0.0304

Spec-bearing rows: largest |effect| over the grid in each pair, and the largest change of the effect between the pairs:
- `tp_inj_signal_dep_lsb`: old -0.000279526 LSB (`tt_-40c_3.63v`), new -0.000113076 LSB (`ff_-40c_3.30v`); largest change +0.0002975 LSB (`tt_-40c_3.63v`)
- `bp_inj_mis_lsb`: old -0.00011146 LSB (`ff_-40c_3.63v`), new -9.758e-05 LSB (`ff_-40c_3.30v`); largest change +9.992e-05 LSB (`ff_-40c_3.63v`)
- `samp_inl_l1_lsb`: old -0.0070119 LSB (`ff_-40c_2.97v`), new -0.0068735 LSB (`ff_-40c_2.97v`); largest change +0.003579 LSB (`ff_-40c_3.63v`)
- `samp_inl_l2_lsb`: old +0.000111968 LSB (`ff_27c_2.97v`), new +5.654e-05 LSB (`ff_125c_3.30v`); largest change -0.0001091 LSB (`ff_27c_2.97v`)
- `samp_inl_l3_lsb`: old +0.0069797 LSB (`ff_-40c_2.97v`), new +0.0070048 LSB (`ff_-40c_2.97v`); largest change -0.003754 LSB (`ff_-40c_3.63v`)
- `samp_inl_worst_lsb`: old -0.0069797 LSB (`ff_-40c_2.97v`), new -0.0070048 LSB (`ff_-40c_2.97v`); largest change -0.003579 LSB (`ff_-40c_3.63v`)
- `samp_gain_err_lsb`: old -0.0309 LSB (`ff_-40c_2.97v`), new -0.0306 LSB (`ff_-40c_2.97v`); largest change +0.0191 LSB (`ff_-40c_3.63v`)
```

Reading: the V_DD-network effect on the spec-bearing rows is small in both pairs, and unchanged at the corner the #615 note quoted (`samp_gain_err_lsb` -0.0302 -> -0.0304 LSB at `tt_-40c_3.63v`; its grid-largest effect -0.0309 -> -0.0306 LSB at `ff_-40c_2.97v`). It is not identical everywhere: for `tp_inj_signal_dep_lsb`, `bp_inj_mis_lsb` and `samp_inl_l2_lsb` the effect changed by at most 0.0003 LSB; for `samp_inl_l1_lsb`, `samp_inl_l3_lsb` and `samp_inl_worst_lsb` it changed by 0.0036 to 0.0038 LSB at `ff_-40c_3.63v` (old effect -0.0034 / +0.0035 LSB, new effect +0.0002 / -0.0002 LSB); for `samp_gain_err_lsb` by 0.019 LSB at the same corner (old -0.018, new +0.001 LSB). The per-level `tp_inj_p/n_l*` terms show a -0.013 LSB effect at `ff_-40c_3.63v` in the old pair that the new pair does not have (about -2e-5 LSB). None of this approaches a bound: the largest V_DD-network effect on a ratified row in either pair is `samp_inl_l1/l3_lsb` at 0.0070 LSB against 1 LSB (`tp_inj_signal_dep_lsb` 0.0003 LSB against 0.5 LSB; `bp_inj_mis_lsb` 0.0001 LSB against 2 LSB).

## Recheck against the build base (hand-off for #886)

Re-run before handing the records off, against a fresh `origin/main` (`git fetch origin main`; `origin/main` had moved from `77e01c96` to `b9c7c78f`, four documentation commits ahead, merge base `77e01c96`):

- `git show origin/main:sim/dr0014-sampling/testbench-extracted/tb_dr0014_sampling_extracted.spice | sha256sum` -> `3fb220867a4acc50d4510d76a6d9dd4553763764381a66ea88a0d3a0f86477e6`: the base deck on `origin/main` is byte-identical to the deck arm 1 ran (its record's **Testbench netlist sha256**) and to the deck arm 2's variant `0ff7a61b...` was generated from.
- The newest ADC_TOP extraction record on `origin/main` is still `layout/adc-top/parasitics/records/20261227-181227-015a77f8.md`, the extraction both records name.
- No record of `sim/dr0014-sampling/records/` newer than `20261117-023531-9318a2c` exists on `origin/main`; these two are the newest.

`sim/characterization-summary.md` still cites `20261020-233008-0bf0747` (the pre-refresh extracted record of the same deck bytes as the superseded `20261020-231428-0bf0747`) for the Gain error, systematic row: repointing it needs the signoff re-attest of the summary hash, which is #886's. Until then the two new records are classified by exact entries in `sim/tools/characterization_citation_exceptions.json` (`sim/tools/check_characterization_summary.py`), which state the new worst figures.

## Reproduce

```bash
python3 sim/dr0014-sampling/requal_delta.py 20261020-231428-0bf0747 20261227-221925-77e01c9
python3 sim/dr0014-sampling/requal_delta.py 20261020-235636-0bf0747 20261227-223624-ee255f6
python3 sim/dr0014-sampling/investigations/20261227-issue-1436-spec-rows.py 20261020-231428-0bf0747 20261227-221925-77e01c9
python3 sim/dr0014-sampling/investigations/20261227-issue-1436-spec-rows.py 20261020-235636-0bf0747 20261227-223624-ee255f6
python3 sim/dr0014-sampling/investigations/20261227-issue-1436-paired-effect.py \
    20261020-231428-0bf0747 20261020-235636-0bf0747 20261227-221925-77e01c9 20261227-223624-ee255f6
```

The grids themselves:

```bash
# arm 1 (ideal V_DD control)
python3 sim/run_corners.py sim/dr0014-sampling/testbench-extracted --backend batch \
    --timeout 600 --max-units-per-job 5 --max-in-flight 2 --max-concurrent-jobs 2 --capacity-retries 2 \
    --supersedes 20261020-231428-0bf0747 --netlist-provenance 'extracted (...)' --note '...'
# arm 2 (shared V_DD pin network): the variant deck first, then the same grid with --netlist/--netlist-provenance
python3 sim/vdd-drive-impedance/gen_vdd_variant.py \
    --deck sim/dr0014-sampling/testbench-extracted/tb_dr0014_sampling_extracted.spice \
    --z-ohm 3 --c-dec-nf 40 --corner-hz 1e6 --out sim/.work/<dir>/tb_dr0014_sampling_extracted_vddnet.spice
```

The exact `--netlist-provenance` and `--note` texts of each record are the record's own fields; the netlist snapshots and raw logs are in the artifact store under each record's manifest (`manifests/artifacts/dr0014-sampling-<record-id>.manifest.json`), and the arm-2 deck is reproduced byte-for-byte by the `gen_vdd_variant.py` line above (sha256 `0ff7a61b...`).
