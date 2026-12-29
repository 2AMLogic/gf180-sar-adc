# DR-0059: CDAC unit plate at the MIMTM.8a minimum — one 5 × 5 µm MiM plate per unit (C_u = 54.516 fF), superseding DR-0019's 4.0 µm unit

- **Status**: proposed — requires EE and market review before
  ratification (published, user-facing drive figures are affected: the Input
  limit must tighten and the V_CM limits are open; see Decision)
- **Date**: 2026-12-26
- **Decided by**: Builder agent, issue #1403 (proposing, within the study
  scope recorded there on 2026-12-26, auto-selected under `--yolo` and
  not an operator ruling: a design study; no waiver of `MIMTM.8a` without
  written foundry support; no ratified row relaxed without the EE and
  market reviews)
- **Supersedes**: DR-0019 (its `C_u = 35.6528 fF` / 4.0 µm unit; itself
  `proposed`). DR-0019's `Status` / `Superseded by` back-pointer is
  applied at ratification, not by this proposed record (DR-0024's own
  precedent). DR-0013 and DR-0026 are **not** superseded: their decisions
  (the 30 ns input budget; a derived `V_cm` budget) stand, and only their
  worked figures move — listed under Spec lines affected.
- **Superseded by**: (none while this record stands)
- **Related**: #1403 (this study), #1396 (the native-deck run that found
  the markers; its runner is not on `main` yet), #1404 (`MIMTM.7` on the
  same dummy ring), #1402 and #838 (the other changes to the same
  streams), #211 and `sim/dr0019-cu-sweep-findings.md` (the `C_u` axis
  the dynamic rows follow), DR-0025 (the acquisition-leg lever, not
  adopted), DR-0013 (Input row), DR-0026 (V_CM row), DR-0002 (V_REF row),
  DR-0036 (supply decoupling, proposed), DR-0024 / DR-0017 (area),
  DR-0011 / DR-0014 (the array topology both designs keep),
  `spec/cdac-sizing-memo.md` §2–§5.5, `spec/timing-budget-memo.md` §3.1,
  `sim/characterization-summary.md` (INL/DNL and ENOB/SFDR rows),
  `layout/adc-top/area.json`, `layout/adc-top/area_feasibility.py`,
  `layout/adc-top/gen_adc_top.py`, `layout/adc-top/lib/geometry.py`,
  `layout/adc-top/parasitics/README.md`

## Context

The PDK's own deck (`rule_decks/mim_b.rb`, open_pdks `f6eeac7d`) checks
`MIMTM.8a` as `fusetop.with_area(nil, 25.um)`: every FuseTop polygon under
25 µm² is a violation, marked or not. On the committed `adc_block.gds`
(`ce0a4a8d…`) a KLayout census finds 1,224 FuseTop polygons, every one
exactly 4.0 × 4.0 µm = 16.0 µm² — the 1,024 real units and the 200
dummy-ring plates — so all 1,224 fire (#1396, #1403). A square plate needs
a 5.0 µm side.

That plate is DR-0019's, sized into a window `spec/cdac-sizing-memo.md`
§5.5 closes from both sides: the gain-error matching floor below
(`σ_u ≤ 0.5208 %`, `s ≥ 3.840 µm`) and DR-0013's drive contract above
(`C_in ≤ 20 pF`, `s ≤ 4.1975 µm`). The DRM floor sits **above that
window's ceiling**: a 25.0 µm² plate is 54.5 fF by the measured density
law, and the intrinsic side total of 512 is 27.9 pF at nominal density. No single-plate unit
satisfies both the DRM and the published Input row. Either a published
drive figure moves, or the unit stops being a single plate. Issue #1403
records (2026-12-26, auto-selected) that this is a study: compare (1) a direct unit of at
least 5 × 5 µm with (2) an array whose every drawn plate is at least
25 µm² by another topology, give the effect of each on input drive, area,
matching and settling, and recommend one. This record is that comparison.
It changes no layout and no generated artifact.

## Decision

**Recommend design A (proposed): the CDAC unit becomes one 5.0 × 5.0 µm
FuseTop plate — `C_u = 54.516 fF` nominal (60.0219 fF at the measured
`mim_ss_125c_3.30v` corner), `σ_u = 0.400 %` (conditional on the assumed
`A_C = 2.0 %·µm`; no foundry value or Monte Carlo), intrinsic side total
`C_side` 27.912 pF nominal / 30.731 pF at the corner. The published Input drive limit must
tighten, the V_CM limits are open, and this record proposes no replacement
figure for either.**
The 30.731 pF is the intrinsic MiM capacitance, not the load. That Input at
`C_pin = 100 pF` cannot stay at the published `≤ 250 Ω` follows from the
committed corner capacitance alone: intrinsic arithmetic already caps `R` at
229.6 Ω, and parasitics only lower the cap. How far below is **not
established**. An exploratory, single-corner, analog-core probe with no
committed bench or `sim/` record reads 34.54 / 35.17 pF (single-ended /
differential) and a cap near 222 Ω; these are not evidence for a spec figure
(Track-mode pin load, under Estimates). An earlier `≤ 225 Ω` study value is
**withdrawn**.

**What the preference for A over B rests on.** Not performance: B is better on
settling, acquisition, drive and the dynamic rows. It rests on area and on
B's mid-node parasitic having no model. The area ranking does not depend on
the open routing: B's two arrays before any Via4 allowance (≈ 125,400 µm²)
already exceed A's with it (≈ 69,800 µm²), so A's routing would have to add
≈ 55,600 µm² more than B's to reverse it. Neither design meets the area row.
A 6 + 3 bridge array at the 5 µm plate **fails** the gain-mismatch screen
(≈ 1.08 LSB against `≤ 0.5 LSB`). Resized to pass it, the coarse plates are
at least 10.78 µm on a side and the coarse bank alone is ≈ 15.2 pF per side,
about half of A, not an eighth. A bridge at that size is **not excluded** and
not designed (Alternatives considered), so this record does not show that the
growth in area, ENOB and SFDR misses under A is unavoidable. For V_CM (published: `≥ 40 nF`, `≤ 220 Ω`), DR-0026's
sizing assumption, that both whole arrays release in one clock and load
`V_cm` with their full capacitance, calculates ≈ 67 nF and ≈ 125 Ω with the
extracted bottom-plate capacitance. **That is arithmetic on an assumption, not
a required network.** The top switch opens before the release, so the
floating top plate follows the bottom plates and the release phase presents
much less than the array capacitance. The acquisition-phase (track) load
depends on how the negative input is driven: about 63 pF, nearly the whole of
both arrays, with `pinp` and `pinn` on independent AC-grounded sources, but
about 36–37 pF with `pinn` tied to `V_cm` as in the single-ended low-rate
bench (V_CM load by phase, under Estimates). The necessary impedance,
decoupling and 2 MS/s figures are open, and the earlier `≥ 68 nF` / `≤ 130 Ω`
study values are withdrawn.
Publishable figures wait for **resized evidence**: full-block PVT pin load, a
transient on the resized extraction with the chosen source network, a 1 MS/s
transient of the chosen `V_cm` network including its resonance, and, for the
2 MS/s stretch figure, a separate 2 MS/s run. The recommendation is conditional. Acquisition with the
on-chip switches and the charge left by the previous conversion misses ½ LSB
at the sampling edge (B misses too, by much less), and the bit trial settles
with only 0.23 ns of corner margin when the other bottom plates are ideal
clamps and misses when their release switches are included. At the
1 nF / 25 Ω input endpoint A also leaves 0.741 LSB at the sampling edge, and
its end-to-end track bandwidth is below 5.3 MHz on this record's own lumped
model (snippet under Estimates). Both designs
also need a compliant bottom-plate contact that no footprint here has drawn
(`MIMTM.10`, under Area). The switch
resistance behind both is a proxy measured on a different gate geometry;
the folded leg's own resistance is open. A is not to be
implemented until those are closed on a resized extraction or another design
is chosen. The 5.000 µm side is the smallest legal square, not a settled
optimum: a square just above 5 µm takes different model-card voltage
coefficients, and that comparison is open (Alternatives considered).

Nothing else in the array changes: 512 unit positions per side (511
weighted + the `V_cm` terminator, DR-0011/DR-0014), the common-centroid
tiling, the dummy ring (100 single plates per side) and the Metal5
top-plate mesh. The per-weight bottom-plate interconnect keeps its topology,
but its plate contact has to be redrawn (`MIMTM.10`, Area). The pitch moves
6.4 → 7.4 µm because the plate does (`MIMTM.3` + `MIMTM.1` add a fixed
2.4 µm). Design B (a series pair per unit) is **not** adopted; it is the
documented fallback on the condition stated under Alternatives considered.

This is a proposed spec change, flagged for **EE review** (the Input and V_CM
drive figures and the dynamic-row consequence under Consequences) and **market
review**. The supported reduction in the input source-impedance ceiling at
100 pF is **at least 8.2 %** (`250 Ω` → at most 229.6 Ω, intrinsic corner
capacitance). A reduction above 10 % (≈ 11 %, cap near 222 Ω) is
**exploratory**: one corner, bench not committed, and no drive requirement
follows from it without committed full-block PVT evidence. The `V_cm` network
a user must supply is also not yet known. The drive figures concerned are published ones (DR-0013 and DR-0026
are themselves `proposed`); they are requirements on the user, not the block's
own target. The block's measured FAILs on area, ENOB and SFDR would be
carried and widened.

## The two designs

| | A — direct unit (recommended) | B — series pair (fallback) |
|---|---|---|
| FuseTop plate | 5.0 × 5.0 µm = 25.0 µm² | 5.0 × 5.0 µm = 25.0 µm² |
| plates per unit | 1 | 2 |
| real plates per side / both sides | 512 / 1,024 | 1,024 / 2,048 |
| dummy plates per side (one-tile ring) | 100 (34 × 18 − 512) | 132 (34² − 32²) |
| plates under 25 µm² | 0 | 0 |
| unit realization | as built: FuseTop → Via4 → Metal5 top-plate mesh is the sampled node; the Metal4 bottom plate is the switched node, whose contact must move from Via3 to Via4 | plate 1's Metal4 is the switched node; plate 2's FuseTop → Metal5 joins the top-plate mesh; the mid node (plate 1 FuseTop → Via4 → Metal5 strap → Via4 → plate 2 Metal4) floats |
| weights and termination | DR-0011/DR-0014 unchanged: per side 256 + 128 + 64 + 32 + 16 + 8 + 4 + 2 + 1 switched units on the four-leg decode T-gates, plus 1 unit on `V_cm` | identical at the unit level; the terminator is one series pair with plate 1's Metal4 on `V_cm` |
| array core per side | 32 × 16 tiles | 32 × 32 tiles (two plates per unit position) |
| `C_u` (density law `1.99·A + 0.9532·s`) | 54.516 fF | 27.258 fF = `C_p / 2` at `C_m = 0` |

## Estimates

All first-order arithmetic from the sources the sizing memo already uses
(density law and `A_C = 2.0 %·µm`: `sim/device-characterization-report.md`
§1.2/§5.1; coefficients `σ(DNL) = 22.61·σ_u`, `σ(INL) = 11.31·σ_u`,
`σ(gain) = 32·σ_u`: memo §3; `R_on = 647.278 Ω` in-path worst, `ss_125c_2.97v`,
`sim/device-switch-ron/`, a proxy for the folded leg (below); `ln(256/0.5) = 6.24 τ` to ½ LSB of the weight-256 trial). A's block
area starts from an in-memory candidate rebuild and B's from pitch arithmetic
on the same basis; both add an allowance for Via4 landings, and both final
footprints are open. Reproduce with the snippets at the end of this section.

### Capacitance basis

The drive limits use the largest unit capacitance this repository has
measured: 60.0219 fF for a 5 µm plate at `mim_ss_125c_3.30v`
(`sim/device-cdac-cap/records/20261126-223814-c0e9a48.md`), 1.1010 × the `tt_27c` value. The
same ratio is applied to the 4 µm and series-pair units. Two different
intrinsic totals follow. The **intrinsic array load** is the 511 switched units; the terminator
`Xterm` stays between the top plate and `V_cm`
(`design/adc-top/adc_top.spice`) and draws no input charge in track mode.
The **side total** is the intrinsic MiM sum of all 512 units. It is not the load
on `V_cm` at release: the top plate floats then, and the release-phase probe on
A reads 6.44 pF (9.77 pF with a stiff substrate return; V_CM load by phase).

| nominal / corner, per side | as built | A | B |
|---|---|---|---|
| intrinsic array load, 511 units (pF) | 18.219 / 20.059 | 27.858 / 30.671 | 13.929 / 15.336 |
| side total, 512 units (pF) | 18.254 / 20.097 | 27.912 / 30.731 | 13.956 / 15.366 |

### Input drive — DR-0013's 30 ns budget, at the corner

| `τ_in = R_source·(C_pin + intrinsic load)`, **no parasitics** | as built | A | B |
|---|---|---|---|
| at `C_pin = 100 pF`, `R = 250 Ω` (row: ≤ 250 Ω) | 30.01 ns, **fails marginally** | **32.67 ns, fail** | 28.83 ns, pass |
| largest `R` at 100 pF | 249.9 Ω | **229.6 Ω** (225 Ω gives 29.40 ns) | 260.1 Ω |
| at `C_pin = 1 nF`, `R = 25 Ω` (row: ≤ 25 Ω) | 25.50 ns, pass | 25.77 ns, pass | 25.38 ns, pass |
| largest `R` at 1 nF | 29.41 Ω | 29.10 Ω | 29.55 Ω |

**The table above omits every parasitic, so its limits are upper bounds, not
allowances.** The track-mode probe below supersedes it for A and as built.

#### Track-mode pin load on the connected extraction

Behind the nine input switches sit the plates, the bottom-plate interconnect's
capacitance to substrate (the nine switched nets of one side carry about 2 pF)
and device capacitances. Small-signal AC on the extracted `ADC_TOP` at
`mim_ss_125c_3.30v`, midscale, no external capacitor:

| per positive input, corner | as built (4 µm) | A (5 µm) |
|---|---|---|
| pin load, single-ended / differential (pF) | 23.78 / 24.32 | **34.54 / 35.17** |
| `τ_in` at 100 pF, 250 Ω (ns) | 30.95 / 31.08, fail | 33.64 / 33.79, fail |
| `τ_in` at 100 pF, 225 Ω (ns) | 27.85 / 27.97 | **30.27 / 30.41, fail** |
| largest `R` at 100 pF (Ω) | 242.4 / 241.3 | **223.0 / 221.9** |
| `τ_in` at 1 nF, 25 Ω (ns) | 25.59 / 25.61, pass | 25.86 / 25.88, pass |

**These figures assume the extractor's default substrate return.** A's
extracted netlist has two kinds of parasitic capacitor: 156 to a global
substrate node `vsubs` and 418 directly between signal nets. Only the first
kind returns through `vsubs`, which is tied to ground only by `Rvsubs_dctie` (1 TΩ), so at 10 kHz it floats.
Adding `RbulkTie vsubs vss 1m` to the testbench, a stiff return, gives for A
**35.18 / 35.18 pF** (`τ_in` 33.80 ns at 250 Ω and 30.42 ns at 225 Ω; largest
`R` 221.9 Ω at 100 pF). This is a sensitivity between two idealised returns;
the tapped block's real substrate return is not modelled. The as-built column
was not re-run with it.

These are analog-core, single-corner figures, not a full-block PVT result, so
no maximum `R` is proposed for publication. B has not been extracted: its
intrinsic "pass" at 250 Ω is **not established** with parasitics. Acquisition
and conversion accuracy need their own transient checks.

Reproduction: write the layout returned by snippet 3 below to `probe.gds`,
then

```bash
klt extract probe.gds --deck gf180mcu --parasitics --top ADC_TOP \
  --pdk gf180mcuD --pdk-root "$PDK_ROOT" -o probe.spice --format json
```

In ngspice 47, include `design.ngspice`, the `sm141064.ngspice` sections
`typical`, `res_typical`, `bjt_typical`, `diode_typical`, `moscap_typical`,
`mimcap_ss` (the repository's `mim_ss`), and `probe.spice`; set 125 °C. Hold
`sel_in`, `tp_gn`, `vdd` and `vref` at 3.3 V, every `rel_*`, `hi_*` and
`lo_*` at 0 V, `vss` at ground, and `vcm`, `pinp`, `pinn` at 1.65 V, with
`topp`/`topn` left on their on-chip switches. Drive `pinp` with AC 1 (`pinn`
AC 0 for single-ended, AC 1 at 180° for differential) and read
`-imag(i(Vpinp))/(2πf)` at 10 kHz. For the as-built control, leave the three
overrides out of snippet 3.

### Acquisition — evaluated at the sampling edge

The top-plate switch opens on entry to `ph3`, **187.5 ns** into the
conversion (`DR14_TP_FALL_NS`, `design/adc-top/gen_adc_top.py`), not at
the end of a 300 ns window. From the source alone, with full-scale
nominal kicks (158 / 224 / 125 LSB for as built / A / B) and `τ_in = 30 ns`,
the residual there is 0.305 / **0.432** / 0.241 LSB.

The source figures above, and the network and bit-trial solves below, use
intrinsic capacitance and the withdrawn 225 Ω for A; none includes the
bottom-plate capacitance to substrate. They are kept as sensitivity estimates.

The source is not the only resistance. Charge reaches each weight through
that cell's input-leg T-gate (the same size at every weight) and returns
through the top-plate `V_cm` switch, which all weights share. A linear
network with `R_leg = 647.278 Ω` (in-path, `ss_125c_2.97v`; the proxy
described under Settling and timing), `R_tp = 520.853 Ω` (`ron_t_f50`, the
same record; measured on the single-PMOS gate, which is the topology of the
top-plate switch at `V_cm`), `C_pin = 100 pF`, the `Xterm` unit from the top plate to `V_cm`
and 0.2 pF of top-plate parasitic (the extracted `topp` mesh is 249 fF) is
solved for the following transition.

**Initial state.** The previous conversion sampled the low rail. After ph13
the controller releases every bottom plate to `V_cm` while the top plate
stays floating until ph0 (`design/sar-logic/rtl/sar_ctrl.v`: `samp_tp_n`,
`endconv`, `rel_n_*`), so charge conservation puts the top plate about half
of full scale above `V_cm` (125 ns of release settles the bottom plates).
At ph0 the pin is taken to be already at the high rail. The bottom plates
then start at `V_cm`, and both they and the top plate have to move:

| residual at 187.5 ns (LSB) | as built (250 Ω) | A (225 Ω) | B (250 Ω) |
|---|---|---|---|
| nominal capacitance | 1.17 | 3.81 | 0.51 |
| corner capacitance | 1.61 | **5.51** | **0.68** |

The residual is the charge error on the whole sampled node (switched units,
terminator and top-plate parasitic), referred to the 511 switched units. B's
column has no mid-node parasitic (`C_m = 0`); 2–10 % of `C_p` moves its
corner figure only between 0.68 and 0.67 LSB.

The columns do not share a source resistance. At the common published
endpoint, 100 pF / 250 Ω, the corner residuals are 1.61 / **7.04** / 0.68 LSB
(as built / A / B); A's 5.51 LSB is at 225 Ω.

All three designs are above ½ LSB at the corner, B included. These are
first-order estimates, not bounds: the leg resistance is a proxy, the
release is taken as complete, and a linear lag appears largely as gain and delay rather
than code error. They do show that the source-only figure overstates the
margin, that the as-built design also misses on this model, and that A
widens the miss. A transient on the resized extraction, with the source
network attached, is the closure check.

**The 1 nF endpoint, and which bandwidth the row means.** The same network
and transition at the other published endpoint, `C_pin = 1 nF`, `R = 25 Ω`,
corner capacitance:

| residual at 187.5 ns (LSB) | as built | A | B |
|---|---|---|---|
| 100 pF (250 / 225 / 250 Ω, from the table above) | 1.61 | 5.51 | 0.68 |
| 1 nF, 25 Ω | 0.083 | **0.741** | 0.033 |

So A misses ½ LSB at both endpoints, although the external pole at 1 nF /
25 Ω stays inside 30 ns. The −3 dB frequencies of the same linear network
(midscale track state, source excited ahead of `R_source`, `C_pin` at the
pin) are:

| source to sampled charge / source to pin (MHz) | as built | A | B |
|---|---|---|---|
| 25 Ω, 1 nF | 4.94 / 6.22 | **4.16** / 6.17 | 5.35 / 6.25 |
| 221.9 Ω, 100 pF | 4.65 / 5.77 | **3.72** / 5.29 | 5.19 / 6.04 |
| 250 Ω, 100 pF | 4.27 / 5.11 | **3.46** / 4.66 | 4.74 / 5.37 |

The bandwidth of the extracted core is **unevaluated**: no bench for it is
committed. The figures above are from the lumped model only.

The published `≥ 5.3 MHz` is derived as `1/(2π·30 ns)`: the single external
pole of `R_source` with a lumped `C_pin + C_in`. It guarantees that budget
pole only, **not** the source-to-sampled-charge response, which adds the
switch resistances. The Input structure row words it as a T/H bandwidth, so
ratification has to say which is meant.

**Observable used here:** the −3 dB frequency from the source, ahead of
`R_source`, to the sampled charge, with `C_pin` at the pin. It is the stricter
of the two readings and does not re-word or lower the row. Against `≥ 5.3 MHz`
A's calculated values are **4.16 MHz** (25 Ω, 1 nF) and **3.72 MHz** (221.9 Ω,
100 pF): a miss at both endpoints (this lumped model puts the as-built array
and some B cases below it too). Neither endpoint is qualified on a resized
extraction.

Three resistances are kept apart here. The README's `R_on` 21.3–60.0 Ω
(Input structure row, re-pointed by DR-0016) is the **bank**: nine parallel
`adc_tgate` acquisition gates per side, forced-voltage / measured-current on
the schematic netlist (Group D of
`sim/dr0014-sampling/testbench/tb_dr0014_sampling.spice`; record
`20260802-141402-1224e11`, 21.3293–60.0218 Ω). The **individual weighted
leg** in the network above is represented by the 647.278 Ω extracted proxy.
The **folded leg** (`adc_tgate_f`) is unmeasured. The bank figure cannot stand
in for a per-leg resistance, so it is not used in this solve.

### Area

**The routing under these footprints is not `MIMTM.10` compliant.** On this
five-metal stack the Metal4 bottom plate may be contacted only through Via4,
and no Via3 may touch it. `draw_mim_bottom_riser` puts a Via3 in the Metal4
rim. A census of the committed block (snippet 4) finds 1,024 Via3 cuts inside
the virtual bottom plates (FuseTop sized 1.06 µm, on Metal4), none touching
FuseTop, and no Via4 bottom contact; A's candidate keeps that riser (the
review at `57652f2d` counts 512 per array there too). The pinned deck tests
Via3 only where Metal4 overlaps FuseTop, so it reports nothing. This is an
existing layout defect (#1419), and it applies to A and B alike.

A straight Via4 landing needs 0.4 µm clearance to FuseTop (`MIMTM.5`) +
0.26 µm Via4 + 0.4 µm enclosure (`MIMTM.2`) = 1.06 µm beyond FuseTop, and the
tile provides 0.6 µm. The allowance below adds the missing 0.46 µm once per
landing row, along one axis: 16 rows for A's switched and termination
contacts, and 32 for B (16 for switched and termination contacts, 16 for the
midpoints). It covers the first landing only. The Metal5 jumper out of the
plate has to share that layer with the top-plate mesh and come back down
clear of every virtual plate. None of that is drawn or routed, so **both
footprints are open and the allowance is a candidate estimate.**

| | as built (`area.json`) | A | B |
|---|---|---|---|
| CDAC array per side, without → with allowance (µm²) | 24,669.6 → not estimated | 33,052.8 → ≈ 34,900 | 62,700.2 → ≈ 66,400 |
| both arrays with allowance | 49,339.2 µm² (no allowance) | ≈ 69,800 µm² (+41 %) | ≈ 132,800 µm² (+169 %) |
| `ADC_TOP` with allowance | 114,196.8 µm² (no allowance) | ≈ 144,900 µm² (rebuild 139,501.9 without) | ≈ 236,300 µm² |
| `ADC_BLOCK` with allowance | 117,414.034 µm² = 0.117 mm² (no allowance) | ≈ 152,100 µm² = **0.152 mm²** (+30 %; rebuild 0.146 without) | ≈ 248,100 µm² = **0.248 mm²** (+111 %) |
| vs ratified `< 0.1 mm²` (DR-0006) | 117 %, FAIL | ≥ 152 %, FAIL | ≥ 248 %, FAIL |
| vs proposed `< 0.16 mm²` (DR-0024) | 73 %, on non-compliant routing | ≈ 95 % on the candidate estimate; **open** | **≈ 155 %, outside** |

A's rebuild (snippet 3) is built in memory with three geometry overrides for
the plate and `SOUTH_CMPCLK_PITCHES = -7`. The committed value (3) is tuned to
the 4.0 µm floorplan, and `_route_edge_pins` raises with it at 5.0 µm. It is
not a DRC- or LVS-checked layout. B's figures are A's candidate width times
its height plus the taller array's 118.4 µm and the allowance. The PR #1416
review at `561f45d1` reports, from a two-plate native-deck probe not re-run
here, that a via in the 0.6 µm rim fires `MIMTM.2`/`MIMTM.5`, that extending
Metal4 0.46 µm at this pitch fires `MIMTM.1`, and that widening the gap by
0.46 µm clears all three. The extracted bottom-plate capacitances and pin
loads in this record come from the present Via3 routing and may move with it.

### Matching and gain error (`A_C = 2.0 %·µm`, 3σ)

| | as built | A | B |
|---|---|---|---|
| matching area per unit | 16.0 µm² | 25.0 µm² | 50.0 µm² (two plates' errors average) |
| `σ_u` | 0.500 % | 0.400 % | 0.283 % (0.30–0.56 % with a mid-node parasitic: below) |
| gain error, 3σ = 96·σ_u (row ≤ 0.5 LSB) | 0.480 LSB (3.13σ measured) | 0.384 LSB (3.9σ, analytic estimate) | 0.272 LSB (5.5σ, analytic estimate) |
| DNL, 3σ = 67.8·σ_u (stretch < 0.5 LSB) | 0.339 LSB | 0.271 LSB | 0.192 LSB |
| INL, 3σ = 33.9·σ_u | 0.170 LSB | 0.136 LSB | 0.096 LSB |
| largest `A_C` the gain row tolerates at its exact boundary | 2.08 %·µm | 2.60 %·µm | 3.68 %·µm |

The as-built 3.13σ is from the sizing memo's 20,000-draw run. The A and B
figures are first-order propagation of the assumed `A_C = 2.0 %·µm`; no
Monte Carlo has been run on either, so they are not achieved margin.

### Settling and timing (worst trial `w = 256`, `Ceq = 128·C_u`, 256-LSB step)

The comparator is strobed **31.25 ns** into each 62.5 ns bit cycle
(`CMP_STROBE_NS`; `vcmpclk` in
`sim/adc-enob-fft/testbench/tb_adc_enob_fft_extracted.spice`), so that,
not the whole cycle, is the settling window this record evaluates.

**That edge is a bench choice, not something the assembled block generates.**
`cmpclk` is an external pin of `ADC_BLOCK` (`layout/adc-top/gen_adc_top.py`),
`design/sar-logic/rtl/sar_ctrl.v` has no strobe output, and
`CMP_STROBE_NS = CLK_PERIOD_NS / 2` in `design/adc-top/gen_adc_top.py` is the
half-cycle split the benches drive. `spec/timing-budget-memo.md` §3.0 says the
controller has no mid-cycle strobe and budgets settling, regeneration and logic
against the whole 62.5 ns cycle. The two describe different things: the
controller's one clock edge per trial, and the comparator clock its integrator
supplies. No ratified line states a `cmpclk` timing. This record keeps the
31.25 ns window of the extracted benches, whose results the README rows cite,
and does not lengthen it to make A pass. The implementation must state the
`cmpclk` timing it requires and reconcile §3.0.

**`R_on = 647.278 Ω` is a proxy, not a measurement of the folded leg.** It is
the worst in-path value of
`sim/device-switch-ron/records/20261127-000612-fcd059f.md`, whose bench
(`fcd059f:sim/device-switch-ron/testbench/tb_switch_ron_extracted.spice`)
measures the extracted `ADC_TGATE` with one 20 µm PMOS. The weighted input,
release and rail legs instantiate `adc_tgate_f`, two 10 µm PMOS fingers
(`design/adc-top/adc_top.spice`). Equal total width does not establish equal
extracted series resistance. The record also missed its own supply-axis
sensitivity check (9.737 % against 10 %), and the bench has changed since.
With ideal clamps at the corner capacitance, A reaches ½ LSB at the strobe
only if `R_on ≤ 31.25 ns / (ln 512 × 128 × 60.0219 fF)` = **652.02 Ω**,
4.74 Ω (0.7 %) above the proxy. The folded-path result is therefore open. The
weight-256
trial moves one top plate by `(V_REF/2)·256/512` = 0.825 V at 3.3 V, which
is 256 LSB of 3.223 mV; DR-0011 gives the same 256 LSB in either input mode.
½ LSB therefore takes `ln(256/0.5)` = 6.24 τ.

| nominal / corner capacitance | as built | A | B |
|---|---|---|---|
| `τ = R_on·Ceq` (ns) | 2.95 / 3.25 | 4.52 / 4.97 | 2.26 / 2.49 |
| 6.24 τ, ½ LSB, ideal clamps (ns) | 18.4 / 20.3 | 28.2 / 31.0 | 14.1 / 15.5 |
| margin to the 31.25 ns strobe (ns) | +12.8 / +11.0 | +3.1 / **+0.23** | +17.2 / +15.7 |
| unsettled at the strobe, ideal clamps (LSB) | 0.006 / 0.017 | 0.253 / 0.478 | < 0.001 |
| unsettled at the strobe, release switches included (LSB) | 0.04 / 0.09 | **0.66 / 1.06** | < 0.01 |
| unsettled at a 2 MS/s strobe, 15.625 ns, ideal clamps (LSB) | 1.3 / 2.1 | 8.1 / 11.1 | 0.25 / 0.48 |

B's column is the ideal pair, `C_m = 0`; the mid-node scenarios follow below.

"Ideal clamps" holds the eight other switched bottom plates at fixed
potentials. "Release switches included" puts each of them behind 520.853 Ω
(also a single-PMOS proxy; linear model, no top-plate parasitic, no mesh RC).
The first omits a known resistance; the second is a sensitivity, and neither
is a measured margin.

After the strobe, regeneration (0.86 ns) and ≈ 6 ns of logic
(`spec/timing-budget-memo.md` §3.1) fit the second half-cycle at 1 MS/s.
**On the proxy resistance, A meets ½ LSB at the bench edge only with
ideal clamps, by 0.23 ns at the corner, and misses it with the release
switches included**, even at nominal capacitance. Neither case carries switch-drive delay or mesh RC. A
settling check on the resized extraction is what closes or confirms this.
At 2 MS/s only B comes within ½ LSB, and only with ideal clamps and either
no mid-node parasitic or, at nominal capacitance, about 2 % (table below).

B adds one floating node per unit, with a parasitic `C_m`. It is the one
quantity in this record with no model behind it, and neither is where it
returns. The table below takes all of it from the midpoint to ground
(substrate). With `r = C_m/C_p`,
eliminating the node leaves a capacitance `C_p/(2 + r)` between the two
terminals (`C_u`, the charge a unit delivers) **and a shunt to ground at each
terminal** of `r·C_p/(2 + r)`. The shunts load the pin and the reference
nodes and slow the bit trial:

| `C_m / C_p` | 0 | 2 % | 5 % | 10 % |
|---|---|---|---|---|
| `C_u` | 27.258 fF | 26.988 (−1.0 %) | 26.593 (−2.4 %) | 25.960 fF (−4.8 %) |
| `σ_u` if `C_m` varies 10 % unit-to-unit | 0.283 % | 0.302 % | 0.379 % | **0.561 %** |
| gain error 3σ | 0.272 LSB | 0.290 | 0.364 | **0.538, FAIL** |
| intrinsic load, corner (pF) | 15.336 | 15.487 | 15.710 | 16.066 |
| `τ_in` at 100 pF, 250 Ω, corner (ns) | 28.83 | 28.87 | 28.93 | 29.02 |
| V_CM `C_dec,min` / `Z_vcm,max`, corner | 31.5 nF / 267 Ω | 31.8 / 264 | 32.2 / 260 | 33.0 / 255 |
| at 31.25 ns, corner, ideal / switched clamps (LSB) | 0.001 / 0.009 | 0.002 / 0.011 | 0.003 / 0.016 | 0.009 / 0.026 |
| at 15.625 ns, nominal, ideal clamps (LSB) | 0.26 | 0.35 | **0.53** | **0.93** |
| at 15.625 ns, corner, ideal / switched clamps (LSB) | 0.48 / **1.07** | **0.65 / 1.22** | **0.94 / 1.49** | **1.55 / 2.00** |

The `σ_u` row is first-order propagation through
`C_u = C_1·C_2/(C_1 + C_2 + C_m)` with equal nominal plates: each plate has
fractional sensitivity `(1 + r)/(2 + r)` and `C_m` has `r/(2 + r)`. With
independent 0.4 % plate mismatch and 10 % variation of `C_m`,
`σ_u = hypot(√2·0.4 %·(1 + r)/(2 + r), 10 %·r/(2 + r))` (snippet under
Estimates). The gain row crosses 0.5 LSB at about 9 % (0.501 LSB).

**That verdict depends on the return path.** B's midpoint strap runs through
the top-plate mesh. If `C_m` instead couples the midpoint to the top plate (or
to the switched terminal), it is in parallel with one series plate:
`C_eff = C_1·(C_2 + C_m)/(C_1 + C_2 + C_m)`, with `C_2` the plate it
parallels. The same method (independent 0.4 % plate mismatch, 10 % variation
of `C_m`, 3σ = 96·σ_u) then gives **0.491 LSB** at `r = 0.10`, just inside
the row, against 0.538 LSB for the ground case. These are two limiting cases,
not a measurement. Only the gain figure was recomputed for the coupled case;
the other rows of the table are for the ground shunt. A representative
extracted pair must separate midpoint-to-substrate, midpoint-to-top and
midpoint-to-switched-terminal capacitance. B's return path is unmeasured.

Settling residuals are referred to the settled 256-LSB step. A uniform `C_m`
leaves the weight ratios alone, as the die-global `mim_ff`/`mim_ss` corners
do in `sim/cdac-bit-settling/`; its local variation does not, and even a
uniform `C_m` changes settling. On intrinsic capacitance B keeps the
Input row and the V_CM arithmetic, and it keeps the 1 MS/s strobe, in all four cases. **Its 2 MS/s bit trial passes at the corner
only at `C_m = 0` with ideal clamps, so 2 MS/s is not established for B.**

### The other rows that scale with `C_u`

| at corner capacitance (nominal in brackets) | as built | A | B |
|---|---|---|---|
| V_REF (DR-0002): `C_dec,min` (row ≥ 40 nF) | 10.3 (9.35) nF | 15.7 (14.3) nF, pass | 7.9 (7.15) nF, pass |
| V_REF: `Z_ref,max` (row ≤ 240 Ω) | 815 (898) Ω | 534 (588) Ω, pass | 1,067 (1,175) Ω, pass |
| V_CM (DR-0026, both arrays), intrinsic only: calculated `C_dec,min` (row ≥ 40 nF) | **41.2** (37.4) nF, over at corner | **62.9** (57.2) nF, over | 31.5 (28.6) nF, pass |
| V_CM: calculated `Z_vcm,max` (row ≤ 220 Ω) | **204** (224.5) Ω, under at corner | **133.4** (146.9) Ω, under | 267 (294) Ω, pass |
| V_CM at 2 MS/s (stretch column, ≈ ≤ 112 Ω), intrinsic only | 102 Ω | 66.7 Ω (≈ 63 Ω with bottom-plate parasitics; publish only after a resized 2 MS/s run) | 133 Ω |
| `V_REF` peak-to-peak over 64 conversions, maximum over the sweep's 9-corner 125 °C grid (`ss_125c_3.63v`; 50 mV check) | 4.03 mV | 6.17 mV | 3.12 mV |
| CDAC peak current on `vddd`, DR-0036's binding corner | 34.38 mA | open, not estimated | open, not estimated |
| power (§11.9.3: +13.4 % for ×2.068; estimate) | 207.9 µW schematic / 218.6 extracted | ≈ +7 % | ≈ −5 % |
| kT/C noise, RMS (∝ 1/√C) | — | × 0.81 | × 1.14 (variance × 1.31) |
| sampled-node `C_par` divider on node swing (∝ 1/C to first order) | — | smaller | larger; DR-0014 cancels the common divider from matched-side code decisions, so only the mismatched residual reaches the code (not estimated) |
| `tp_inj` systematic gain (∝ 1/C) | — | improves | worsens × 1.31, estimated inside its row |

The `Z_ref,max` row is DR-0002's sizing arithmetic: 7.62 τ in a **full
62.5 ns bit cycle**. The same criterion in the 31.25 ns bench strobe window
halves it: about 408 / 267 / 534 Ω (as built / A / B) at the corner, on
`256·C_u`. A's margin to 240 Ω is then **1.11×**, not the full-cycle 2.2×.
The operating margin at the decision edge is open. The droop row is
`V(vrefn)` maximum minus minimum from 2 to 66 µs
(`sim/dr0019-cu-sweep/testbench/tb.json`), 64 conversions, not a
per-conversion droop; A's and B's entries are projections of that observable.

The extracted figure is the governing one, 218.628 µW at `ff_125c_3.63v`
(`sim/adc-power/records/20260923-102440-904af96.md`); the 246.5 µW of the
issue #218 extraction is historical. The percentages come from the earlier
schematic scaling.

The V_CM rows above apply DR-0026's sizing assumption (both whole arrays
loading `V_cm` in one release clock) and are comparisons under that assumption,
including every V_CM "pass" or "over" in this record. They also omit
parasitics. The nine switched bottom-plate nets are
released with the plates; adding their ≈ 2.05 pF of extracted capacitance to
substrate to A's 30.731 pF intrinsic side total gives ≈ 67 nF and ≈ 125 Ω (≈ 63 Ω at
2 MS/s). That is an estimate, without junction capacitance, not a transient.

At this corner the budget calculation puts the as-built array past both
published V_CM limits (DR-0026, itself `proposed`), and the 250 Ω input pair
marginally past its 30 ns. These are calculated shortfalls against assumed
release-charge and settling budgets, not observed failures: no record shows
the as-built droop or recovery exceeding those budgets. The folded extraction
with the 40 nF / 220 Ω network itself reports worst |INL| / |DNL| of 0.669 /
0.671 LSB (`sim/adc-inl-dnl/records/20261123-081333-78a2985.md`), inside the
`< 1 LSB` row. Those are code-error measurements, not rail measurements.
Resized rail droop, recovery and conversion error are open at 1 MS/s and
2 MS/s.

#### V_CM load by phase

The top switch opens one clock before the bottom plates release
(`design/sar-logic/rtl/sar_ctrl.v`), so the floating top moves with them and
the summed MiM capacitance is not what `V_cm` drives then. On A's connected
`ADC_TOP` extraction (same models and corner as the pin-load probe), a 10 kHz
AC probe at `vcm` gives:

| switch state (input termination) | default return (`vsubs` floating) | stiff return (`RbulkTie`) |
|---|---|---|
| release: every `rel_*` high; `hi_*`, `lo_*`, `sel_in`, `tp_gn` low (independent sources) | **6.44 pF** | **9.77 pF** |
| control: the same, `topp`/`topn` each held by an ideal 1.65 V source (independent sources) | 68.00 pF | 70.62 pF |
| track: `sel_in`, `tp_gn` high; `rel_*`, `hi_*`, `lo_*` low (`pinp`, `pinn` on independent sources, both AC ground) | **63.15 pF** | **63.26 pF** |
| track: same switches, `pinn` tied to `vcm` (`Vsense pinn vcm 0`; `pinp` an independent AC ground) | **35.79 pF** | **37.01 pF** |

With `pinn` tied, both terminals of the negative-side sampling capacitors
follow `V_cm`, so they draw little charge from it. The tie is the connection
in `sim/adc-low-rate-8bit/testbench/tb_adc_low_rate_8bit_extracted.spice`.
All of these are bare-core loads with no external pin capacitor, and this
record does not choose the external input network.

In the release probe with the default return, `vsubs` moves 0.68 V per volt of
`vcm` excitation. The stiff return (see the pin-load probe above) raises the
release load by 52 %, so the release figure depends strongly on an assumption
this record has not validated.

To repeat it, use the pin-load probe's deck with `vdd`, `vref` at 3.3 V,
`pinp`, `pinn`, `vcm` at 1.65 V, AC 1 on `vcm` only, and read
`-imag(i(Vvcm))/(2π·10 kHz)`. For the tied row, replace the `pinn` source with
`Vsense pinn vcm 0`.

The charge each phase draws through a real network, and the resulting `V_cm`
excursion against the 1.61 mV budget, are **unevaluated**: no transient is
committed for either input mode. The AC loads above are exploratory (no
committed bench), and nothing here shows that ≈ 67 nF / ≈ 125 Ω, or the
published network, meets the budget.

The peak current is not scaled with `C_u`: `vddd` powers the switch
drivers, while the plates are charged from the analog rails, which
`sim/adc-power/testbench/tb_adc_power.spice` meters separately. A resized
`vddd` waveform and its charge integral are needed before DR-0036's
decoupling is sized.

### The dynamic rows (ENOB, SFDR) — schematic axis, worst corner `ss_125c_2.97v`

`sim/dr0019-cu-sweep-findings.md` measured the resize's cost on the two
rows that FAIL and isolated it to the acquisition-leg `R_on(V_in)·C_arr`
lag: worst-corner SFDR falls −19.00 dB per decade of `C_u` (Pearson
−0.925), composed ENOB −2.421 bits per decade.

| | `C_u` | SFDR (row ≥ 62 dB) | ENOB (row > 9.0) |
|---|---|---|---|
| as built, measured | 35.653 fF | 56.41 dB | 8.507 bits |
| A, extrapolated 0.18 decades from the as-built anchor (0.113 past the 42.0 fF probe, the last measurement) | 54.516 fF | **≈ 52.9 dB (−3.5)** | **≈ 8.06 bits (−0.45)** |
| B, interpolated between the 26.0 and 30.0 fF corner minima | 27.258 fF | ≈ 59.6 dB (+3.2) | ≈ 8.90 bits (+0.39) |

Each sweep point is its minimum over corners. That is `ss_125c_2.97v`
everywhere except SFDR at 30 fF, where `ss_125c_3.30v` is 0.25 dB lower
(59.19 dB); B's SFDR figure therefore interpolates corner minima, not one
corner.

The table above is schematic-axis throughout. The governing extracted
results for the adopted DR-0050 fold, on the 27-corner grid, are
**8.925 bits** (`tt_125c_3.63v`) and **60.28 dB** (`ff_27c_3.63v`)
(`sim/adc-enob-fft/records/20261123-074332-78a2985.md`). These are
**historical 4 µm evidence**: that run's bench hash starts `5865e666`, the
current `tb_adc_enob_fft_extracted.spice` starts `d9a196fa`, and
`layout/adc-top/parasitics/README.md` documents the intervening changes. The
README rows'
8.734 bits and 57.96 dB are the preceding unfolded extraction
(`20261105-125230-b281aa8`), 27 corners. The folded FFT record above and the
folded finite-`V_cm` INL/DNL record (`20261123-081333-78a2985`) were both
**taken against a dirty working tree** and say they are not citable as
clean-tree results; the resized comparison needs clean, pinned inputs. Neither resized design has an
extracted point, and one 1-LSB code flip is ≈ 1 dB on this 64-sample FFT.
`sim/dr0019-cu-sweep/run_sweep.sh` has no 54.516 fF point and rejects one
(exit 2); adding and running that point is work owed, and A's projected loss
stays an extrapolation until then.

### Reproducing the estimates

The acquisition and bit-trial networks (backward Euler, standard library
only). Voltages are relative to `V_cm`, in units of full scale:

```python
W = [256, 128, 64, 32, 16, 8, 4, 2, 1]
TOP, N = len(W) + 1, len(W) + 2                       # nodes: 0 = pin, 1..9 = bottom plates, top

def stamp(X, i, j, y):
    X[i][i] += y
    if j is not None: X[j][j] += y; X[i][j] -= y; X[j][i] -= y

def solve(G, M, b, v, t, dt):
    n = len(v)
    I = [[M[i][j]/dt + G[i][j] for j in range(n)] + [float(i == j) for j in range(n)] for i in range(n)]
    for i in range(n):
        I[i] = [x/I[i][i] for x in I[i]]
        for r in range(n):
            if r != i: I[r] = [a - I[r][i]*q for a, q in zip(I[r], I[i])]
    for _ in range(round(t/dt)):
        rhs = [sum(M[i][j]*v[j] for j in range(n))/dt + b[i] for i in range(n)]
        v = [sum(I[i][n+j]*rhs[j] for j in range(n)) for i in range(n)]
    return v

def network(cu, cpar, sh=0.0):                       # sh: B's per-unit terminal shunt
    G = [[0.0]*N for _ in range(N)]; M = [[0.0]*N for _ in range(N)]
    stamp(M, TOP, None, cpar + cu + 512*sh)           # parasitic + Xterm to V_CM
    for k, w in enumerate(W): stamp(M, k+1, TOP, w*cu); stamp(M, k+1, None, w*sh)
    return G, M

def acquisition(cu, rs, sh=0.0, rleg=647.278, rtp=520.853, cpin=100e-12, cpar=0.2e-12):
    G, M = network(cu, cpar, sh)
    stamp(G, 0, None, 1/rs); stamp(M, 0, None, cpin); stamp(G, TOP, None, 1/rtp)
    for k in range(len(W)): stamp(G, 0, k+1, 1/rleg)
    pin = 0.5                                         # source and pin already at the high rail
    v = [pin] + [0.0]*len(W) + [0.5*511*cu/(512*(cu+sh) + cpar)]  # previous sample: low rail
    v = solve(G, M, [pin/rs] + [0.0]*(N-1), v, 187.5e-9, 0.05e-9)
    err = sum(w*(pin - (v[k+1] - v[TOP])) for k, w in enumerate(W))
    return 1024*(err + (cu + cpar + 512*sh)/cu*v[TOP])/511  # + terminator and top parasitic

def trial(cu, rother, sh=0.0, t=31.25e-9, rleg=647.278):
    G, M = network(cu, 0.0, sh)
    stamp(G, 0, None, 1.0)                            # pin node unused here
    for k in range(len(W)): stamp(G, k+1, None, 1/(rleg if k == 0 else rother))
    b = [0.0, 1/rleg] + [0.0]*len(W)                  # weight 256 driven through its switch
    v = solve(G, M, b, [0.0]*N, t, 0.005e-9)
    return 256*(1 - v[TOP]/(0.5*cu/(cu + sh)))         # referred to the settled step

for cu, rs in ((35.6528, 250), (39.253, 250), (54.516, 225), (60.0219, 225), (27.258, 250), (30.011, 250)):
    c = cu*1e-15
    print(cu, rs, f"acq {acquisition(c, rs):.3f}  trial: ideal {trial(c, 1e-3):.3f} switched {trial(c, 520.853):.3f}")

for cp in (54.516, 60.0219):                          # B: plate capacitance, mid-node ratio r
    for r in (0.0, 0.02, 0.05, 0.10):
        cu, sh = cp*1e-15/(2 + r), r*cp*1e-15/(2 + r)
        pin, side = 511*(cu + sh)*1e12, 512*(cu + sh)*1e12
        print(cp, r, f"pin {pin:.3f} pF tau_in {250*(100+pin)/1e3:.2f} ns"
              f" Vcm {2*side*1.65/1.6113:.1f} nF/{8.2e3/(2*side):.0f} ohm  acq {acquisition(cu, 250, sh):.3f}",
              *(f" trial@{t*1e9} {trial(cu, 1e-3, sh, t):.3f}/{trial(cu, 520.853, sh, t):.3f}"
                for t in (31.25e-9, 15.625e-9)))

import cmath, math
def bandwidth(cu, rs, cpin, rleg=647.278, rtp=520.853, cpar=0.2e-12):
    G, M = network(cu, cpar)
    stamp(G, 0, None, 1/rs); stamp(M, 0, None, cpin); stamp(G, TOP, None, 1/rtp)
    for k in range(len(W)): stamp(G, 0, k+1, 1/rleg)
    def response(f):                                  # (sampled charge, pin) per source volt
        A = [[G[i][j] + 2j*math.pi*f*M[i][j] for j in range(N)] + [1/rs if i == 0 else 0] for i in range(N)]
        for i in range(N):
            A[i] = [x/A[i][i] for x in A[i]]
            for r in range(N):
                if r != i: A[r] = [a - A[r][i]*q for a, q in zip(A[r], A[i])]
        v = [A[i][N] for i in range(N)]
        q = sum(w*(v[k+1] - v[TOP]) for k, w in enumerate(W))
        return (q - (cu + cpar)/cu*v[TOP])/511, v[0]  # same held charge as acquisition()
    out = []
    for n in (0, 1):
        h0, lo, hi = abs(response(1.0)[n]), 1e4, 1e9
        for _ in range(60):
            f = math.sqrt(lo*hi)
            lo, hi = (f, hi) if abs(response(f)[n]) > h0/math.sqrt(2) else (lo, f)
        out.append(round(lo/1e6, 3))
    return out

for name, cu in (("built", 39.253e-15), ("A", 60.0219e-15), ("B", 30.011e-15)):
    print(name, f"acq@1nF {acquisition(cu, 25, cpin=1e-9):.3f}",
          *(bandwidth(cu, rs, cp) for rs, cp in ((25, 1e-9), (221.9, 100e-12), (250, 100e-12))))
```

The area and matching snippets:

```bash
# From the repository root. The klt interpreter carries klayout.db.
KP="$(dirname "$(readlink -f "$(command -v klt)")")/python"
# 1. The MIMTM.8a premise on the committed stream -> "1224 1224":
"$KP" - <<'EOF'
import klayout.db as kdb
ly = kdb.Layout(); ly.read("layout/adc-top/adc_block.gds")
reg = kdb.Region(ly.cell("ADC_BLOCK").begin_shapes_rec(ly.layer(75, 0)))
print(reg.count(), sum(p.area() * ly.dbu**2 < 25.0 for p in reg.each()))
EOF
# 2. The rule at equality, through the pinned toolchain: the native deck
#    (gf180mcuD, open_pdks f6eeac7d; klt resolves it from $PDK_ROOT) on FuseTop
#    plates of 4.0, 5.0, 5.001 and 5.005 um square -> exactly one MIMTM.8a
#    marker, bbox (0,0)-(4000,4000): exactly 25.000 um^2 does not fire (max
#    exclusive). FuseTop off-grid markers appear only on 5.001 (5 nm grid).
#    --pdk is required: the variant deck-var alone does not select the deck.
REPO="$PWD"; cd "$(mktemp -d)"
"$KP" - <<'EOF'
import klayout.db as kdb
ly = kdb.Layout(); ly.dbu = 0.001; top = ly.create_cell("TOP"); li = ly.layer(75, 0)
for i, s in enumerate((4000, 5000, 5001, 5005)): top.shapes(li).insert(kdb.Box(i*20000, 0, i*20000 + s, s))
ly.write("probe_8a.gds")
EOF
klt drc --engine klayout --pdk gf180mcuD --top TOP -o probe_8a.drc.json probe_8a.gds \
  --deck-var variant=gf180mcuD --deck-var metal_top=11K --deck-var metal_level=5LM \
  --deck-var mim_option=B --deck-var decks=all --deck-var run_mode=deep --deck-var threads=2
python3 -c 'import json; r = json.load(open("probe_8a.drc.json")); print([(m["rule"], m["bbox"]["right"]) for m in r["violations"] if m["rule"] in ("MIMTM.8a", "fusetop_OFFGRID")])'
cd "$REPO"
# 3. A's ADC_TOP at a 5.0 um plate: gen_adc_top.build() in memory (draws and
#    writes nothing), then an ADC_BLOCK candidate with cmpclk's pitch moved.
#    To extract, write the first return value: ly, info = g.build(...);
#    ly.write(path).
#    -> [727.33, 191.8] um, 139501.9 um^2; [763.705, 191.8] um, 146478.6 um^2:
PYTHONPATH=layout/adc-top "$KP" - <<'EOF'
import os, sys; sys.argv = [sys.argv[0]]
import gen_adc_top as g, lib.geometry as geo, lib.netlist as nl
d = nl.design_dir(g.HERE); s = nl.parse(os.path.join(d, "adc-top", "adc_top.spice")); g.block_subckt(s)
g.UNIT_CAP_NM, g.UNIT_PITCH = 5000, geo.mim_pitch(5000, 5000)[0]
g.SPINE_EXIT_Y = -g.UNIT_PITCH  # derived at import; stale, it leaves every spine open
_, info = g.build(s, None, cell_name=g.CELL_NAME)
print(info["dimensions_um"]["block"], info["areas"]["block_total"])
c = nl.parse(os.path.join(d, "comparator", "comparator.spice"))
g.SOUTH_CMPCLK_PITCHES = -7                             # committed value raises at 5.0 um
_, info = g.build(s, c, cell_name=g.BLOCK_CELL_NAME)
print(info["dimensions_um"]["block"], info["areas"]["block_total"])
EOF
# 4. MIMTM.10 census on the committed stream -> "1024 0 0": Via3 in virtual
#    bottom plates, those touching FuseTop, Via4 bottom contacts.
"$KP" - <<'EOF'
import klayout.db as kdb
ly = kdb.Layout(); ly.read("layout/adc-top/adc_block.gds")
R = lambda l: kdb.Region(ly.cell("ADC_BLOCK").begin_shapes_rec(ly.layer(l, 0))).merged()
ft, m4, v3, v4 = R(75), R(46), R(40), R(41)
virt = ft.sized(1060) & m4.interacting(ft)
hit = v3.interacting(virt)
print(hit.count(), hit.interacting(ft).count(), v4.interacting(virt).not_interacting(ft).count())
EOF
```


```python
import math
N = math.log(256/0.5)                                 # 6.238 tau = 1/2 LSB of the 256-LSB w=256 trial
K = 60.0219/54.5176                                   # measured mim_ss_125c / tt_27c, 5 um plate
cap = lambda s: 1.99*s*s + 0.9532*s                   # fF, square plate side s in um (devchar Sec 1.2)
pitch = lambda s: s + 2*0.6 + 1.2                     # um: MIMTM.3 enclosure x2 + MIMTM.1 space
for name, s, n in (("built", 4.0, 1), ("A", 5.0, 1), ("B", 5.0, 2)):
    cp = cap(s); su = 2.0/math.sqrt(n*s*s)            # % : Pelgrom, A_C = 2.0 %*um, A_eff = n*s^2
    print(f"{name}: sigma_u {su:.3f} %  gain3s {96*su/100:.3f} DNL3s {67.83*su/100:.3f} LSB")
    for k in (1.0, K):
        cu = k*cp/n                                   # fF
        pin, side = 511*cu/1e3, 512*cu/1e3            # pF
        tau = 647.278*128*cu*1e-6                     # ns : adopted-fold R_on * Ceq(w=256)
        print(f"  k={k:.4f} C_u {cu:.3f} pin {pin:.3f} side {side:.3f} pF"
              f"  tau_in@100pF,250 {250*(100+pin)/1e3:.2f} ns (R<={30e3/(100+pin):.1f})"
              f"  @1nF,25 {25*(1000+pin)/1e3:.2f} ns (R<={30e3/(1000+pin):.2f})"
              f"  6.24tau {N*tau:.2f} ns  resid@31.25 {256*math.exp(-31.25/tau):.4f}"
              f"  @15.625 {256*math.exp(-15.625/tau):.2f} LSB"
              f"  Vref {256*cu*1.65e-3/1.6113:.2f} nF/{8.2e3/(256*cu/1e3):.0f} ohm"
              f"  Vcm {2*side*1.65/1.6113:.1f} nF/{8.2e3/(2*side):.1f} ohm")
p = pitch(5.0)
w, h0 = 33*p+6.2, 17*p+6.2
for name, h, rows in (("A", h0, 16), ("B", w, 32)):   # one 0.46 um gap per Via4 landing row
    extra_h = h - h0 + rows*(1.06 - 0.6)
    print(f"{name}: array/side {w*(h + rows*0.46):.0f}  ADC_TOP {727.33*(191.8+extra_h):.0f}"
          f"  ADC_BLOCK {763.705*(191.8+extra_h):.0f} um^2")
for r in (0, 0.02, 0.05, 0.09, 0.10):                 # B: r = C_m/C_p, C_m varies 10 %
    s_u = math.hypot(math.sqrt(2)*0.4*(1+r)/(2+r), 10*r/(2+r))   # %
    print(f"B r={r:.2f} sigma_u {s_u:.3f} %  gain3s {96*s_u/100:.4f} LSB")
    # same r, but C_m parallel to one plate: C1*(C2+Cm)/(C1+C2+Cm)
    c_u = math.hypot(0.4*(1+r)/(2+r), 0.4/((1+r)*(2+r)), 10*r/((1+r)*(2+r)))
    print(f"B r={r:.2f} coupled to a terminal: sigma_u {c_u:.3f} %  gain3s {96*c_u/100:.4f} LSB")
d = math.log10(cap(5.0)/35.6528); f = math.log10(cap(5.0)/2/26.0)/math.log10(30/26)
print(f"SFDR A {56.41-19.00*d:.2f} dB ENOB {8.507-2.421*d:.3f}; B {59.75+f*(59.19-59.75):.2f} dB {8.960+f*(8.780-8.960):.3f}")
```

## Alternatives considered

- **B — a series pair of 5 × 5 µm plates per unit (the fallback).** Not
  adopted, on three grounds. (1) *Area*: twice the as-built block at
  ≈ 0.248 mm² with the Via4-landing allowance (a candidate estimate), outside DR-0024's proposed `< 0.16 mm²` and 2.4× the
  ratified row; a new area record would have to precede any layout work.
  (2) *Its matching claim rests on a quantity with no model*: the mid
  node's parasitic `C_m`. The sensitivity table above shows the gain-error
  row at 3σ = 0.54 LSB — a FAIL — if `C_m` is 10 % of `C_p` with 10 %
  unit-to-unit variation and returns to ground (0.491 LSB, just inside, if it
  couples to a terminal instead). The repo's own extraction bounds only the
  magnitude: no extracted structure resembles the mid node, so the `C_m`
  values in that table are scenarios pending a representative extracted
  pair, and `gf180mcu.lyt` carries no parasitic data.
  (3) *Structure*: 2,048 MiM devices instead of 1,024, 512 floating
  mid nodes per side (1,024 across the array), 512 Metal5 mid-node straps
  per side to thread through the
  top-plate mesh, and a stack no `klt drc` run has seen. It is the better
  design on every row the drive and settling questions touch — on intrinsic
  capacitance it leaves the Input row, and the V_CM arithmetic under DR-0026's
  assumption, intact at the corner (not
  established with parasitics or a transient), settles by the strobe, and
  moves ENOB/SFDR toward their targets — but it is not a closed fallback:
  its 2 MS/s bit trial holds only for an ideal pair, its acquisition residual is 0.68 LSB at the corner on the carry-over
  model, so it owes the same resized-extraction check. Its adoption condition is
  stated rather than left implicit: if the EE and market review judges the
  drive figures in Decision, the settling and acquisition shortfalls
  of A (with B's own acquisition shown to meet ½ LSB), or the dynamic-row loss under Consequences, to be worth
  ≈ +0.096 mm² of block area (both candidate estimates), B replaces A — and only after `C_m` is
  characterized from an extracted test structure.
- **A bridge / coupling-capacitor array** (two sub-DACs joined by a
  `2^k/(2^k − 1)·C` coupling capacitor, `k` the LSB sub-DAC bits). **Screened
  to first order only: fails at the 5 µm plate; a larger-plate version is not
  excluded, and neither is designed.** With the nine
  switched bits split `m + k`, the MSB sub-DAC has `2^m − 1` switched units of
  `2^k` LSB each, so the major-carry DNL from unit mismatch alone is
  `σ = 2^k·√(2^m − 1)·σ_u` (the memo's `22.61·σ_u` at `k = 0`). At the 5 µm
  plate (`σ_u = 0.400 %`, same assumed `A_C`):

  | split `m + k` | switched units per side, MSB / LSB | MSB sub-DAC, nominal | DNL 3σ (row `< 1 LSB`) | gain 3σ, coarse units only (row `≤ 0.5 LSB`) |
  |---|---|---|---|---|
  | 5 + 4 | 31 / 15 | ≈ 1.7 pF | 1.07 LSB, **misses** | 1.51 LSB, **misses** |
  | 6 + 3 | 63 / 7 | ≈ 3.4 pF | 0.76 LSB, inside | 1.08 LSB, **misses** |

  The gain column is the total-capacitance metric A and B are scored on
  (sizing memo §3.6): each coarse unit carries `2^k` LSB and both sides add
  independently, `3σ = 3·2^k·√(2·(2^m − 1))·σ_u`. It takes the fine bank and
  coupling capacitor as perfect and leaves out the terminators, so it is a
  floor. No other gain observable has been derived for a split topology.

  ```python
  for m, k in ((9, 0), (5, 4), (6, 3)):  # DNL 3σ, then gain 3σ
      print(m, k, 3 * 2**k * (2**m - 1)**0.5 * 0.004, 3 * 2**k * (2 * (2**m - 1))**0.5 * 0.004)
  s = 2.0 / (100 * 0.5 / (3 * 8 * 126**0.5))       # µm, 6 + 3 gain floor
  C = 1.99 * s * s + 0.9532 * s                    # fF per coarse unit
  print(s, C, 63 * C / 1000, 63 * C * 60.0219 / 54.516 / 1000)
  ```

  **6 + 3 at a gain-qualified size.** The same Pelgrom law needs
  `σ_u ≤ 0.186 %`, a coarse plate of side **at least 10.78 µm**
  (≈ 241.5 fF). The fine bank and coupling capacitor can only raise that.

  - *Input load*: the 63 coarse units are ≈ 15.2 pF per side nominal, 16.8 pF
    at the corner; an ideal bridge and equal-size fine bank add about one
    coarse unit. Intrinsic arithmetic at 100 pF then allows roughly 256 Ω,
    little above the published 250 Ω and with no parasitics: near B
    (15.366 pF), and not shown to pass.
  - *Area*: 64 coarse tiles per side (63 + terminator) at a 13.18 µm pitch
    are ≈ 22,200 µm² for both sides, against ≈ 56,100 µm² for A's two array
    cores; with a one-tile ring, ≈ 34,700 against ≈ 67,000 µm². This is tile
    arithmetic on the coarse bank only: no fine bank, coupling capacitor,
    routing or `MIMTM.10` landing, and no block figure.

  The omissions that remain are the coupling capacitor's mismatch, the
  parasitic on the internal LSB node (a systematic error at each sub-array
  carry), INL, the switching sequence and layout, so this is not a pass. A
  bridge at about half of A's capacitance is not ruled out by this screen and
  could relieve the area, drive, settling and dynamic rows, by less than the
  eighth-size array would have. Adopting it re-opens DR-0011 and DR-0014.
  **That study is owed before A is ratified**, or ratification has to accept
  that A's wider misses may be avoidable.
- **A shared Metal4 bottom plate under two FuseTops** (`MIMTM.11` permits
  it for common nodes). If the shared plate is the switched node, the two
  capacitors are in parallel and `C_u` doubles. If it floats and the two
  FuseTops go to distinct terminals, they are a series pair, a variant of B.
  That variant puts both terminals on FuseTop/Metal5, the top-plate mesh's
  layer, so its routing and mid-node parasitic differ from B's. It is not
  evaluated here and would need its own assessment.
- **A rectangular 25 µm² plate** (e.g. 4 × 6.25 µm). Not preferred on area:
  the density law is area-dominated (54.6 vs 54.5 fF), Pelgrom's law is
  area-only, and a square minimizes the pitch area at fixed plate area because
  the 2.4 µm ring-and-space is per side. Its voltage response is distinct,
  though: with one side above 5 µm and one not, both geometry predicates in
  the model card are true and their terms add (`c_vcr1` = −72.258e-6,
  `c_vcr2` = +25.888e-6). Include it in the charge-linearity comparison below;
  the active capacitance expression omits these terms.
- **A square just above 5 µm** (next legal size 5.005 µm: the deck's
  manufacturing grid is 5 nm). **Not ruled out.** The model card switches both
  voltage coefficients when both sides exceed 5 µm (`sm141064_mim.ngspice`;
  devchar §1.5): `c_vcr1`/`c_vcr2` go from −81e-6 / +16.7e-6 to +8.742e-6 /
  +9.188e-6. `c_vcr1·V + c_vcr2·V²` at +1.65 / −1.65 V is −88 / +179 ppm at
  5.000 µm and +39 / +11 ppm at 5.005 µm, while the density law gives
  54.620 fF, 0.19 % above 54.516 fF. These are model-card capacitance shifts:
  the active ngspice model comments the bias-dependent line out, so no
  simulation here contains either. Their charge and linearity effect over the
  actual plate swing has not been compared with the added load and settling
  cost (small beside the 0.23 ns corner margin, but not zero). The choice
  between 5.000 and 5.005 µm is open for ratification. A larger margin (e.g.
  5.2 µm, 27.0 µm²) costs ∝ `C_u` on every row above.
  At 5.000 µm the plate is exactly 25.000 µm² and the deck's
  `with_area(nil, 25.um)` does not fire at equality (four-plate probe, snippet
  under Estimates).
- **Sibling precedent.** `sky130-sar-adc` DR-019 also resized a CDAC plate
  for process legality, but by +0.126 % (as the EE review reports it). Here the
  forced step is 25.0 / 16.0 in plate area, so the argument that rounding up
  costs nothing does not carry over.
- **Waive `MIMTM.8a`.** Outside this study by the study's recorded scope: a DRM
  minimum area, not waived without written foundry support; the dummy
  plates fire it as well as the real ones.
- **Keep the 4.0 µm unit and carry the 1,224 markers as a known finding.**
  Not chosen: it leaves a block that cannot be fabricated as drawn, and
  every DRC record after #1396 would have to re-state it.

## Consequences

**What A buys**

- Every FuseTop plate on the block is 25.000 µm², real and dummy alike:
  `MIMTM.8a` goes from 1,224 markers to 0 by construction. It does not fix
  `MIMTM.10` (#1419). The dummy ring
  stays 100 single unconnected plates per side, so #1404's `CAP_MK`
  treatment applies to it unchanged.
- Matching margin grows on all three rows with no new structure: gain
  error 3.13σ → an estimated 3.9σ, and the largest `A_C` the gain row tolerates rises
  from 2.08 to 2.60 %·µm — the exposure to the `A_C` placeholder halves in
  the direction that matters.
- kT/C noise variance (∝ 1/`C_in`; RMS voltage ∝ 1/√`C_in`, × 0.81), the
  sampled-node `C_par` divider and the systematic charge-injection gain term
  (both ∝ 1/`C_in` to first order) all improve.
- No new node or device type: the plate constant moves 4000 → 5000 nm (with
  the pitch-dependent edits listed under Coordination and implementation
  pointers), and the tiling, centroid assignment, LVS recognition and dummy
  treatment are untouched. The bottom-plate contact has to change for
  `MIMTM.10`, with or without the new plate.

**What A costs — stated, not absorbed**

1. **Published drive figures are affected (EE and market review).**
   Input at `C_pin = 100 pF`: `≤ 250 Ω` → at most the intrinsic cap of 229.6 Ω, figure open (the
   1 nF / ≤ 25 Ω pair stays inside 30 ns in the probe, but still leaves
   0.741 LSB at the sampling edge and 4.16 MHz end to end on the lumped model). V_CM (`≥ 40 nF`,
   `≤ 220 Ω`): open. DR-0026's whole-array assumption calculates ≈ 67 nF /
   ≈ 125 Ω, but release and acquisition load the rail very differently and
   the necessary network at 1 and 2 MS/s is not known. The 30 ns budget, the
   100 pF–1 nF `C_pin` range and the V_REF row's targets do not change;
   V_REF's margins shrink to 2.5× (decoupling) and 2.2× (impedance). Both are
   full-cycle sizing arithmetic; at the 31.25 ns strobe the impedance figure
   is about 1.11× and the operating margin is open.
2. **The two FAILing dynamic rows get worse (EE review).** At ≈ 52.9 dB /
   ≈ 8.06 bits (schematic worst corner, extrapolated) the SFDR miss widens
   from 5.6 to ≈ 9.1 dB. The lever the sweep identified — widening the
   acquisition leg — was not adopted for area (DR-0025) and would now have
   to be 1.53× wider again; re-opening DR-0025 is a separate decision this
   record does not make.
3. **Acquisition misses ½ LSB and bit-trial settling is unproven.** On the
   proxy switch resistance, with
   release switches included the trial leaves 1.06 LSB at the corner (0.478
   with ideal clamps), and the on-chip acquisition network leaves 5.51 LSB
   (carry-over transition, corner, 100 pF) and 0.741 LSB (1 nF) at the
   sampling edge. The 1 MS/s rate is the target, not a demonstrated
   property of the resized array; 2 MS/s is unresolved.
4. **Area grows to ≈ 0.152 mm²** (+30 %, a candidate estimate: rebuild plus
   the Via4-landing allowance). Further outside the ratified `< 0.1 mm²`;
   whether it stays inside DR-0024's proposed `< 0.16 mm²` is open until the
   compliant contact is routed, and if it does not, a new area record is
   needed. `ADC_TOP` alone already exceeds the ratified whole-block limit.
5. **The post-layout INL/DNL interaction is re-exposed, beyond the measured
   range.** Capacitance and switch geometry moved separately. The DR-0019
   resize (17.245 → 35.6528 fF, unfolded switches) took the extracted worst
   INL/DNL from 0.148/0.098 to 0.528/0.728 LSB. DR-0050's fold then changed
   switch geometry at a fixed 35.6528 fF and gave 0.267/0.216 LSB in the
   ideal-`V_cm` control; with the 40 nF / 220 Ω network the same folded
   extraction gives 0.669/0.671 LSB. A's 54.516 fF lies beyond both measured
   capacitances, so this is an extrapolation on an axis nobody has swept
   post-layout. The 27-point extracted INL/DNL campaign is owed before that
   row is claimed.
6. **Power grows with `C_u`; the supply-decoupling input is open.** ≈ +7 %
   on power (estimate from §11.9.3's schematic decomposition). Applied to the
   governing extracted 218.628 µW that projects ≈ 234 µW, ≈ 4.3× inside
   `< 1 mW`; a headroom claim waits for resized PVT power data. The `vddd` peak at DR-0036's binding corner is not known for
   the resized array; measure it before that decoupling is sized.
7. **Every downstream artifact re-mints.** The regeneration moves every
   coordinate in both arrays and everything placed relative to them, so
   the GDS-hash-keyed DRC, LVS, ERC, parasitics, PEX and signoff records
   all re-take, and the design netlist (`C_UNIT_FF`), the spec-line
   testbenches and every `C_u`-bearing deck re-generate.

**No accepted loss.** `MIMTM.8a` explains why the 4 µm plate must change. It
gives no basis for how much ENOB, SFDR or area may be lost. Those three FAILs
stay open: ratification needs an independent bound on the allowable loss and a
measured resized response, and this record supplies neither.

**Unverified model assumptions, and the checks owed before implementation**

- `A_C = 2.0 %·µm` is a derated literature placeholder, not foundry data
  (devchar §5.1) — as for every matching row in this repo. The perimeter
  term is 8.7 % of `C_u` at 5 µm (10.7 % at 4 µm) and Pelgrom's law models
  the area term only.
- The ENOB/SFDR figures are a schematic-axis extrapolation 0.18 decades
  from the as-built anchor (0.113 past the last point). Re-run the sweep at 54.516 fF
  (`sim/dr0019-cu-sweep/run_sweep.sh`) before quoting them as numbers.
- A 20,000-draw mismatch Monte Carlo at the resized unit, before any
  achieved gain-error margin is claimed.
- The folded leg's extracted `R_on` (`adc_tgate_f`) has not been measured;
  every settling and acquisition figure here uses the single-PMOS proxy.
- The settling, acquisition and area figures are first-order: lumped `R_on`, no
  top-plate mesh RC (the extracted `topp` mesh totals 249.08 fF / 485 Ω,
  `topn` 235.41 fF / 460 Ω, in
  `layout/adc-top/parasitics/reports/20261224-034421-8379d190/adc_block.extract.json`;
  the resistances are net totals distributed over terminal legs), and an `ADC_BLOCK` bounding box taken from an unchecked
  candidate that needs a `SOUTH_CMPCLK_PITCHES` change.
- The −81 ppm/V voltage coefficient of plates at or below 5 µm (devchar
  §1.5) applies at 5.0 µm as at 4.0 µm and is still in no simulated path; the
  5.000 vs 5.005 µm comparison is owed.
- For B only: `C_m`, its return path and its local variation have no model; a
  B implementation needs an extracted test structure, separating
  midpoint-to-substrate, midpoint-to-top and midpoint-to-switched-terminal
  capacitance, before any matching claim.
- Checks owed: a `MIMTM.10` virtual-plate check (the deck does not make it),
  the native deck (`MIMTM.8a` = 0, no new rule), `klt lvs`
  (1,024 MiM devices, counts unchanged), extraction, `sim/dr0014-sampling`,
  `sim/top-plate-cpar`, `sim/cdac-bit-settling`, `sim/adc-power`,
  `sim/vcm-drive-impedance` at the new `C_total` with the chosen network at
  1 MS/s (and separately at 2 MS/s), full-block PVT pin load, the tapped
  block's substrate return (it moves the pin and `V_cm` loads), the 54.516 fF sweep
  point, the input source network at the sampling edge, settling at
  the strobe, the resized `vddd` current, mismatch Monte Carlo, the 27-point extracted
  INL/DNL, and the full PVT suite issue #197 lists.

**Coordination and implementation pointers (not done by this record).**
The regeneration should be one layout change with #1419 (Via4 bottom-plate
contact), #838 (comparator
resistors), #1402 (poly end caps) and #1404 (`CAP_MK` on dummies): all five
move `adc_top.gds`/`adc_block.gds` and every record keyed to their hashes.
#1402's and #838's changes do not depend on the plate, so the order does
not matter, but doing them separately multiplies the re-minting.
Implementation touches `UNIT_CAP_NM` (`layout/adc-top/gen_adc_top.py`,
`layout/adc-top/cells/gen_adc_cells.py`), the fixed
`assert UNIT_PITCH == _UNIT_PITCH_Y == 6400` in
`layout/adc-top/gen_adc_top.py` (changing `UNIT_CAP_NM` alone fails a
fresh import) and other pitch-dependent geometry, `C_UNIT_FF` 35.6528 → 54.516
(`design/adc-top/gen_adc_top.py`), `SOUTH_CMPCLK_PITCHES`, and
`area_feasibility.py`'s as-drawn baseline (2714 nm, which no longer
builds).

## Review findings still open (keys at `74b9ad1d`)

Nothing below is waived and no target is changed. EE F1–F6 are blocking for the
EE key and none is closed here: each needs layout, simulation or a qualified
coefficient that this text-only record does not contain.

| finding | target | what is known | what closes it |
|---|---|---|---|
| EE F1, market F1, area | `< 0.1 mm²` | A **misses**: 0.146479 mm² candidate rebuild before any Via4 landing, ≈ 0.152 mm² with the allowance. No overrun is proposed for acceptance. | route the `MIMTM.10` contact (#1419), measure the compliant block, then meet the limit or justify an overrun independently |
| EE F2, market F1, ENOB and SFDR | `> 9.0` bits, `≥ 62 dB` | **Both miss** already at 4 µm (8.734 bits, 57.96 dB in the README, unfolded; 8.925, 60.28 folded, dirty tree). A projects to ≈ 8.06 bits, ≈ 52.9 dB, an extrapolation. No loss is accepted. | resized clean extraction across the corners at both input frequencies, and closure or an independently bounded loss for each |
| EE F3, market F2 and F3, input | ½ LSB; `≥ 5.3 MHz`; 100 pF and 1 nF endpoints | A **misses** on the model: 7.04 LSB (100 pF, 250 Ω), 0.741 LSB (1 nF, 25 Ω). Together: pin load 34.54 / 35.17 pF (one corner), and source to sampled charge 3.72 / 4.16 MHz (221.9 Ω / 25 Ω, lumped model). | both endpoints and input modes on the resized extraction, with previous-conversion charge; source limits that pass; 2 MS/s separately |
| EE F4, market F2, rate | ½ LSB at the strobe | Ideal clamps pass by 0.23 ns on a proxy `R_on`; release switches included **miss** (1.06 LSB). The folded leg is unmeasured, and no ratified line states the `cmpclk` edge. | measure `adc_tgate_f`; specify the external `cmpclk` edge; verify the residue there on the resized mesh |
| EE F5, market F4, V_CM, V_REF, supply | V_CM budget 1.61 mV; V_REF and supply rows | The `V_cm` excursion is unevaluated (no committed transient). V_REF at the strobe and resized `vddd` current are open. | committed phase-resolved transients on the chosen network, both input modes, each claimed rate |
| EE F6, gain error from mismatch | `≤ 0.5 LSB`, 3σ | 0.384 LSB is **conditional** on the assumed `A_C = 2.0 %·µm` (`σ_u = 0.400 %`), not an achieved margin. | qualify the coefficient, then run the resized mismatch Monte Carlo |
| market F5, gain, linearity, power | each gain row `≤ 0.5 LSB`; INL/DNL `< 1 LSB`; `< 1 mW` | The mismatch and systematic gain rows add. No combined figure for A, and no resized INL/DNL or power result. | resized corner results with the qualified networks |
| market F1 and F6, competitiveness | named public parts; a comparable macro footprint | Not established, and this record names no comparable macro. It stays with `loom:operator`. | operator decision, on routed area and resized results |

EE F7 (advisory, the `512 C_u` total) is answered in the text: it is labelled
intrinsic and is no longer called the `V_cm` release load.

### EE key at `0761d76c`

Numbering differs from the table above.

| finding | state after this revision |
|---|---|
| F1, bridge array or loss bound | **open**: 6 + 3 at 5 µm fails the gain screen; a gain-sized bridge (≥ 10.78 µm) is not designed or extracted; no loss bound |
| F2, A over B | basis stated (area ranking and B's unmodeled node, not performance); no routed footprints |
| F3, drive figures from an uncommitted probe | **open**: probe labelled exploratory, the row movement rests on intrinsic arithmetic; no `sim/` record or full-block PVT |
| F4, figures taken from review comments | removed from the argument and marked unevaluated; the transients are still owed |

## Spec lines affected

- `README.md#target-specification` — Input row — changed (`≤ 250 Ω` at
  `C_pin = 100 pF` must tighten, to no more than the intrinsic cap of
  229.6 Ω; replacement figure open).
  The 30 ns budget, the 1 nF / ≤ 25 Ω pair and the 100 pF–1 nF range are
  not changed by this record, but A's acquisition at 1 nF / 25 Ω misses ½ LSB,
  so that endpoint is not qualified. **Applied on ratification, with the implementation that draws the
  5.0 µm unit and only once resized evidence supports a figure — not by this
  proposed record.**
- `README.md#target-specification` — V_CM row — open (external decoupling
  `≥ 40 nF` and source impedance `≤ 220 Ω`; DR-0026's assumption calculates
  ≈ 67 nF / ≈ 125 Ω at the resized array, but the necessary figures, 2 MS/s
  included, await phase-resolved transients on the chosen network). **Any
  change is applied on ratification and only once resized evidence supports
  it, not by this proposed record.**
- `README.md#target-specification` — Input structure row — changed
  (the row publishes `18.254 pF`, all 512 units; its A equivalent is
  `27.912 pF` nominal. Intrinsic switched capacitance, 511 units, is
  `18.219 pF` → `27.858 pF` nominal,
  `30.671 pF` at the corner, per side. The
  track-mode pin load is larger: 34.54 / 35.17 pF at the corner,
  single-ended / differential, on the analog core; exploratory). The same
  probe reads 23.78 / 24.32 pF as built, so the published `18.254 pF` is not
  the pin load even at 4 µm; word the row accordingly at ratification. Its `R_on` range is the nine-leg bank measurement (see
  Acquisition) and is re-measured with the implementation. Its 5.3 MHz is the
  external-pole bound derived from the unchanged 30 ns budget
  (`1/(2π·30 ns)`), not a source-to-sampled-charge response: on the lumped
  model A is at 4.16 MHz (1 nF) and 3.72 MHz (221.9 Ω, 100 pF). Which of the
  two the row guarantees must be stated at ratification.
- `README.md#target-specification` — Area row — no target change proposed.
  A's candidate estimate is ≈ 0.152 mm²; the ratified
  `< 0.1 mm²` stays FAIL, and whether DR-0024's proposed `< 0.16 mm²` holds is
  open until the `MIMTM.10` contact is routed.
- `README.md#target-specification` — ENOB, SFDR, INL/DNL, Power,
  Reference and both Gain error rows — **no target change**; measured
  figures and margins move as stated under Consequences. Resized area,
  linearity and dynamic performance are open for implementation and
  ratification.
- `spec/cdac-sizing-memo.md` §4 / §5.5 / §6 — changed: the
  `3.840 µm ≤ s ≤ 4.1975 µm` window is replaced. The DRM's 25 µm² plate
  floor is the binding lower bound, the DR-0013 ceiling gives way to the
  re-published Input figure, and the chosen unit is `C_u = 54.516 fF`.
- `spec/timing-budget-memo.md` §3.1 — `T_CDAC_settle` — flagged (no target
  change): re-derived at 54.516 fF with the proxy `R_on` it is
  28.2 ns nominal / 31.0 ns corner for the 256-LSB trial with ideal clamps,
  against the 31.25 ns comparator strobe. §3.0's whole-cycle budget and that
  bench strobe are to be reconciled with the implementation.
- `spec/decision-records/DR-0019-cdac-unit-cap-resize-for-gain-error-margin.md`
  — Status / Superseded by — changed (`proposed` → `superseded-by
  DR-0059` / `DR-0059`) **at ratification, not by this proposed record**.

## Decision history

- 2026-12-26 — study scope recorded on #1403 (auto-selected under `--yolo`,
  not an operator ruling); record proposed in PR #1416 recommending A with
  `≤ 230 Ω`, `≥ 60 nF`, `≤ 145 Ω` derived at nominal capacitance.
- 2026-12-26 — EE-key review at `09260ad`: **request changes** (corner
  capacitance, sampling and strobe edges, extraction baseline, supply and
  matching claims). Judge: changes requested.
- 2026-12-26 — market-key review at `09260ad`: **escalate** to
  `loom:operator`; the named public parts do not establish that the
  narrower drive choices and the carried ENOB, SFDR and area FAILs remain
  competitive. That question stays open.
- 2026-12-26 — figures revised in PR #1416. The design recommendation
  remains proposed; neither key has passed the revised text.
- 2026-12-26 — EE-key review at `22fe5c9d`: **request changes** (bit-trial
  amplitude, unproven drive figures, historical extraction). Market key:
  escalate again. Judge: changes requested (also previous-conversion charge
  and extracted net names).
- 2026-12-26 — revised in PR #1416: 256-LSB trial, carry-over acquisition,
  `topp`/`topn` mesh values, drive figures held as study values. The market
  escalation stays open.
- 2026-12-26 — EE-key review at `69721c5`: **request changes** (resistance
  measured on a different gate geometry, B's terminal shunts, historical
  power figure). Judge: changes requested on the same points. Market key:
  escalate again.
- 2026-12-26 — revised in PR #1416: resistance labelled a proxy with its
  652.02 Ω threshold, B's shunts carried and its 2 MS/s claim withdrawn,
  governing extracted power, whole-node acquisition error. The folded-path
  resistance and the market escalation stay open.
- 2026-12-26 — EE-key review at `4eaadd44`: **request changes** (drive
  evidence, V_CM shortfall wording, carried FAILs, INL/DNL axis, plates above
  5 µm). Judge: changes requested. Market key: escalate again.
- 2026-12-26 — revised in PR #1416: 5.000 vs 5.005 µm left open, bank / leg
  proxy / folded-leg resistances separated, V_CM deficits labelled as
  calculations, INL/DNL axis corrected. No new extraction or simulation; the
  resized-evidence items and the market escalation stay open.
- 2026-12-26 — at `30bc6f06`, EE key: request changes; market key: escalate;
  Judge: changes requested (pin load omitted the extracted load behind the
  input switches; the rebuild snippet left every spine open).
- 2026-12-26 — revised in PR #1416: track-mode load taken from a connected
  extraction, the 225 Ω and 68 nF / 130 Ω study values withdrawn, snippet
  fixed, dirty-tree and rectangular-plate qualifications added. Full-block
  PVT drive figures, the transient checks and the market escalation stay open.
- 2026-12-26 — at `561f45d1`, EE key: request changes; market key: escalate;
  Judge: changes requested (V_CM inferred from summed array capacitance, no
  room for B's midpoint contact, A's block area on an old-delta projection,
  RMS noise ratio).
- 2026-12-26 — revised in PR #1416: V_CM figures restated as a sizing
  assumption with release and track loads measured and the necessary network
  left open; B's area given as an unrouted estimate plus a landing allowance;
  A's block area taken from a candidate rebuild; noise row split. The EE
  requests for an independent bound on the area, ENOB and SFDR losses and for
  resized full-block PVT evidence, and the market escalation, stay open.
- 2026-12-26 — at `57652f2d`, EE key: request changes; market key: escalate;
  Judge: changes requested (bottom plates contacted by Via3 against
  `MIMTM.10`; the 1 nF input endpoint unqualified).
- 2026-12-26 — revised in PR #1416: both footprints carry a Via4-landing
  allowance and are left open (#1419), and the 1 nF acquisition and end-to-end
  bandwidth shortfalls are stated. The open items above and the market
  escalation stay open.
- 2026-12-26 — at `74573517`, EE key: request changes; market key: escalate;
  Judge: changes requested (B's matching propagation with a mid-node
  parasitic, the substrate return behind A's loads, reference margin and
  droop windows).
- 2026-12-26 — revised in PR #1416: B's matching columns recomputed, both
  substrate returns reported, reference windows labelled. The compliant
  footprint, resized PVT evidence, the carried FAILs and the market escalation
  stay open.
- 2026-12-26 — at `440690d1`, EE key: request changes; market key: escalate;
  Judge: changes requested (V_CM track load depends on the negative input's
  termination; net-to-net extracted capacitance and B's midpoint return path).
- 2026-12-26 — revised in PR #1416: tied-`pinn` track load added, extraction
  description corrected, B's terminal-coupled gain case added, common-endpoint
  acquisition residuals and corner labels stated. The EE requests for bounds on
  area, ENOB and SFDR losses and resized evidence, and the market escalation,
  stay open.
- 2026-12-26 — at `e025b354`, EE key: request changes; market key: escalate;
  Judge: approved.
- 2026-12-29 — revised in PR #1416 under a one-cycle Doctor grant: comparator
  edge source stated, bandwidth observable defined, noise wording corrected,
  open findings and their measured misses tabulated. No new extraction or
  simulation.
- 2026-12-29 — at `74b9ad1d`, EE key: request changes; market key: escalate;
  Judge: approved.
- 2026-12-29 — revised in PR #1416 under a second one-cycle Doctor grant: the
  512-unit total labelled intrinsic, `σ_u` marked conditional on the assumed
  `A_C`, and the open-findings table re-keyed. No new extraction or simulation;
  EE F1–F6 and the market escalation stay open.
- 2026-12-29 — at `0761d76c`, EE key: request changes; market key: escalate.
- 2026-12-29 — revised in PR #1416: bridge array screened for unit matching,
  basis for A over B stated, uncommitted and review-comment figures no longer
  relied on. No new extraction or simulation.
- 2026-12-29 — at `73245a46`, EE key: request changes; market key: escalate;
  Judge: changes requested (bridge fails the gain-mismatch screen; drive
  reduction above 10 % stated as if supported).
- 2026-12-29 — revised in PR #1416: bridge gain screen and gain-qualified
  size added, supported drive reduction stated as at least 8.2 %, resized area
  labelled a candidate estimate throughout. No new extraction or simulation;
  the resized-evidence items and the market escalation stay open.
