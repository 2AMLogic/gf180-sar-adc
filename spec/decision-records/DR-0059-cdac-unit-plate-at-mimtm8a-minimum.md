# DR-0059: CDAC unit plate at the MIMTM.8a minimum — one 5 × 5 µm MiM plate per unit (C_u = 54.516 fF), superseding DR-0019's 4.0 µm unit

- **Status**: proposed — requires EE and market review before
  ratification (three published, user-facing drive figures change; see
  Decision)
- **Date**: 2026-12-26
- **Decided by**: Builder agent, issue #1403 (proposing, under the
  operator's 2026-12-26 ruling there: a design study; no waiver of
  `MIMTM.8a` without written foundry support; no ratified row relaxed
  without the EE and market reviews)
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
law, and 512 per side load the input with 27.9 pF. No single-plate unit
satisfies both the DRM and the ratified Input row. Either a published
drive figure moves, or the unit stops being a single plate. The operator
ruled on 2026-12-26 that this is a study: compare (1) a direct unit of at
least 5 × 5 µm with (2) an array whose every drawn plate is at least
25 µm² by another topology, give the effect of each on input drive, area,
matching and settling, and recommend one. This record is that comparison.
It changes no layout and no generated artifact.

## Decision

**Adopt design A: the CDAC unit becomes one 5.0 × 5.0 µm FuseTop plate —
`C_u = 54.516 fF`, `σ_u = 0.400 %`, `C_in = C_side = 27.912 pF` — and the
two drive rows whose worked figures it invalidates are re-published on
ratification: Input, `≤ 230 Ω` at `C_pin = 100 pF` (from `≤ 250 Ω`); V_CM,
decoupling `≥ 60 nF` (from `≥ 40 nF`) and source impedance `≤ 145 Ω` (from
`≤ 220 Ω`).** The exact derived values are 234.5 Ω, 57.2 nF and 146.9 Ω;
the published figures round against the user, DR-0002's and DR-0026's own
convention.

Nothing else in the array changes: 512 unit positions per side (511
weighted + the `V_cm` terminator, DR-0011/DR-0014), the common-centroid
tiling, the dummy ring (100 single plates per side), the per-weight
bottom-plate interconnect and the Metal5 top-plate mesh. The pitch moves
6.4 → 7.4 µm because the plate does (`MIMTM.3` + `MIMTM.1` add a fixed
2.4 µm). Design B (a series pair per unit) is **not** adopted; it is the
documented fallback on the condition stated under Alternatives considered.

This is a spec change, flagged for **EE review** (the three drive figures
and the dynamic-row consequence under Consequences) and **market review**
(the user's `V_cm` network must supply ≈ 50 % more decoupling and a
stiffer source; the input source-impedance ceiling at 100 pF drops 8 %).
No ratified limit is relaxed: the rows that move tighten the requirement
on the user, not the block's own target.

## The two designs

| | A — direct unit (adopted) | B — series pair (fallback) |
|---|---|---|
| FuseTop plate | 5.0 × 5.0 µm = 25.0 µm² | 5.0 × 5.0 µm = 25.0 µm² |
| plates per unit | 1 | 2 |
| real plates per side / both sides | 512 / 1,024 | 1,024 / 2,048 |
| dummy plates per side (one-tile ring) | 100 (34 × 18 − 512) | 132 (34² − 32²) |
| plates under 25 µm² | 0 | 0 |
| unit realization | as built: FuseTop → Via4 → Metal5 top-plate mesh is the sampled node; the Metal4 bottom plate is the switched node | plate 1's Metal4 is the switched node; plate 2's FuseTop → Metal5 joins the top-plate mesh; the mid node (plate 1 FuseTop → Via4 → Metal5 strap → Via4 → plate 2 Metal4) floats |
| weights and termination | DR-0011/DR-0014 unchanged: per side 256 + 128 + 64 + 32 + 16 + 8 + 4 + 2 + 1 switched units on the four-leg decode T-gates, plus 1 unit on `V_cm` | identical at the unit level; the terminator is one series pair with plate 1's Metal4 on `V_cm` |
| array core per side | 32 × 16 tiles | 32 × 32 tiles (two plates per unit position) |
| `C_u` (density law `1.99·A + 0.9532·s`) | 54.516 fF | 27.258 fF = `C_p / 2` at `C_m = 0` |

## Estimates

All first-order arithmetic from the sources the sizing memo already uses
(density law and `A_C = 2.0 %·µm`: `sim/device-characterization-report.md`
§1.2/§5.1; coefficients `σ(DNL) = 22.61·σ_u`, `σ(INL) = 11.31·σ_u`,
`σ(gain) = 32·σ_u`: memo §3; `R_on = 570 Ω` worst, `ss_125c_2.97v`,
`sim/device-switch-ron/`; `ln 2¹¹ = 7.62 τ` to ½ LSB: DR-0002). A's block
area is an in-memory rebuild; B's is pitch arithmetic on the model that
rebuild validates. Reproduce with the snippets at the end of this section.

### Input drive — DR-0013's 30 ns budget at both published pairs

| `τ_in = R_source·(C_pin + C_in)` | as built | A | B |
|---|---|---|---|
| `C_in` per side | 18.254 pF | 27.912 pF | 13.956 pF |
| at `C_pin = 100 pF`, `R = 250 Ω` (row: ≤ 250 Ω) | 29.56 ns, pass | **31.98 ns, fail** | 28.49 ns, pass |
| largest `R` at 100 pF | 253.7 Ω | **234.5 Ω** | 263.3 Ω |
| at `C_pin = 1 nF`, `R = 25 Ω` (row: ≤ 25 Ω) | 25.46 ns, pass | 25.70 ns, pass | 25.35 ns, pass |
| largest `R` at 1 nF | 29.46 Ω | 29.19 Ω | 29.59 Ω |
| charge kick at 100 pF, and residual after 300 ns at `τ_in = 30 ns` | 158 LSB → 0.0072 LSB | 224 LSB → 0.0101 LSB | 125 LSB → 0.0057 LSB |
| acquisition `R_on·C_in` (60.0 Ω worst) | 1.10 ns | 1.68 ns | 0.84 ns |

Parasitic assumptions: `C_in = 512·C_u` is the array alone, the memo's
convention (§5.2). Held fixed and not scaled: the sampled node's extracted
parasitic (104.6 fF on `pinp`/`pinn`, `layout/adc-top/parasitics/README.md`)
and the fourth-leg T-gates' overlap and junction capacitance on the input
path (itemized in no record) — together ≈ 0.1–0.2 pF, 0.4–0.7 % of `C_in`
at 27.9 pF, omitted as §5.5's own table omits it. The bottom-plate wiring
that the `V_REF`/`V_cm` networks charge grows with the Metal4 plate area
(×1.44) at an unchanged plate count; it sits inside the DR-0002/DR-0026
margins below and is not separately estimated.

### Area

| | as built (`area.json`) | A | B |
|---|---|---|---|
| CDAC array per side | 216.4 × 114.0 = 24,669.6 µm² | 250.4 × 132.0 = 33,052.8 µm² | 250.4 × 250.4 = 62,700.2 µm² |
| both arrays | 49,339.2 µm² | 66,105.6 µm² (+34.0 %) | 125,400.3 µm² (+154 %) |
| `ADC_TOP` | 653.3 × 174.8 = 114,196.8 µm² | 727.330 × 191.800 = 139,501.9 µm² (rebuild) | ≈ 727.3 × 310.2 ≈ 225,600 µm² (arithmetic) |
| `ADC_BLOCK` | 117,414.034 µm² = 0.117 mm² | ≈ 142,700 µm² = **0.143 mm²** (+21.6 %) | ≈ 228,800 µm² = **0.229 mm²** (+94.9 %) |
| vs ratified `< 0.1 mm²` (DR-0006) | 117 %, FAIL | 143 %, FAIL | 229 %, FAIL |
| vs proposed `< 0.16 mm²` (DR-0024) | 73 % | **89 %, inside** | **143 %, outside** |

`ADC_BLOCK` for A is the `ADC_TOP` rebuild plus the comparator-column
delta `ADC_BLOCK − ADC_TOP` carries at 4.0 µm (3,217.2 µm²): `gen_adc_top.py`
does not rebuild `ADC_BLOCK` at 5.0 µm, because `_route_edge_pins` puts
`cmpclk` at a fixed pitch (`SOUTH_CMPCLK_PITCHES`) tuned to the 4.0 µm
floorplan and raises. That is an implementation item, not an area
uncertainty larger than the comparator column itself. B's block keeps A's
width and adds the array's extra height (118.4 µm).

### Matching and gain error (`A_C = 2.0 %·µm`, 3σ)

| | as built | A | B |
|---|---|---|---|
| matching area per unit | 16.0 µm² | 25.0 µm² | 50.0 µm² (two plates' errors average) |
| `σ_u` | 0.500 % | 0.400 % | 0.283 % (0.30–0.55 % with a mid-node parasitic: below) |
| gain error, 3σ = 96·σ_u (row ≤ 0.5 LSB) | 0.480 LSB (3.13σ measured) | 0.384 LSB (3.9σ) | 0.272 LSB (5.5σ) |
| DNL, 3σ = 67.8·σ_u (stretch < 0.5 LSB) | 0.339 LSB | 0.271 LSB | 0.192 LSB |
| INL, 3σ = 33.9·σ_u | 0.170 LSB | 0.136 LSB | 0.096 LSB |
| largest `A_C` the gain row tolerates at its exact boundary | 2.08 %·µm | 2.60 %·µm | 3.68 %·µm |

### Settling and timing (worst trial `w = 256`, `Ceq = 128·C_u`)

| | as built | A | B |
|---|---|---|---|
| `Ceq` | 4.564 pF | 6.978 pF | 3.489 pF |
| `τ = 570 Ω·Ceq` | 2.60 ns | 3.98 ns | 1.99 ns |
| 7.62 τ (½ LSB, DR-0002's convention) | 19.8 ns | 30.3 ns | 15.2 ns |
| share of the 62.5 ns bit cycle (1 MS/s) | 32 % | 48 % | 24 % |
| share of 31.25 ns (2 MS/s stretch) | 63 % | **97 %** | 49 % |
| unsettled at the cycle's end, 1 MS/s / stretch | 2e-8 / 0.003 LSB | 8e-5 / **0.198 LSB** | ~0 / ~0 |
| serial budget: settling + 0.86 ns regeneration + ≈ 6 ns logic (`spec/timing-budget-memo.md` §3.1; logic from the post-route STA's +56.37 ns slack) | 26.8 ns, closes at both rates | 37.3 ns: closes at 1 MS/s (25 ns spare), **not at the stretch** | 22.2 ns, closes at both |

B adds one floating node per unit. With ideal capacitors it adds no pole:
the switch sees `C_p` in series with `(C_p + C_m)`, so the only time
constant is `R_on·C_p(C_p + C_m)/(2C_p + C_m) ≈ R_on·C_u`, the row above.
What the node does change is the charge a unit delivers,
`C_p²/(2C_p + C_m)·ΔV`, and `C_m` is the one quantity in this record with
no model behind it:

| `C_m / C_p` | 0 | 2 % | 5 % | 10 % |
|---|---|---|---|---|
| `C_u` | 27.258 fF | 26.988 (−1.0 %) | 26.593 (−2.4 %) | 25.960 fF (−4.8 %) |
| `σ_u` if `C_m` varies 10 % unit-to-unit | 0.283 % | 0.300 % | 0.373 % | **0.554 %** |
| gain error 3σ | 0.272 LSB | 0.288 | 0.358 | **0.532, FAIL** |

A uniform `C_m` is ratiometric and cancels, as the die-global `mim_ff`/`mim_ss`
corners cancel in `sim/cdac-bit-settling/`. Its local variation does not.

### The other rows that scale with `C_u`

| | as built | A | B |
|---|---|---|---|
| V_REF (DR-0002): `C_dec,min` (row ≥ 40 nF) / `Z_ref,max` (row ≤ 240 Ω) | 9.35 nF / 898 Ω | 14.3 nF, pass / 588 Ω, pass | 7.15 nF, pass / 1,175 Ω, pass |
| V_CM (DR-0026): `C_dec,min` (row ≥ 40 nF) / `Z_vcm,max` (row ≤ 220 Ω) | 37.4 nF / 224.6 Ω | **57.2 nF, fail / 146.9 Ω, fail** | 28.6 nF / 293.8 Ω, pass |
| `V_REF` droop per conversion (sweep axis; 50 mV check) | 4.03 mV | 6.17 mV | 3.12 mV |
| CDAC peak current at DR-0036's binding corner | 34.38 mA | ≈ 52.6 mA | ≈ 26.3 mA |
| power (§11.9.3: +13.4 % for ×2.068; estimate) | 207.9 µW schematic / 246.5 extracted | ≈ +7 % | ≈ −5 % |
| kT/C, sampled-node `C_par` divider, `tp_inj` systematic gain (all ∝ 1/C) | — | improve | worsen ×1.31, all far inside |

### The dynamic rows (ENOB, SFDR) — schematic axis, worst corner `ss_125c_2.97v`

`sim/dr0019-cu-sweep-findings.md` measured the resize's cost on the two
rows that FAIL and isolated it to the acquisition-leg `R_on(V_in)·C_arr`
lag: worst-corner SFDR falls −19.00 dB per decade of `C_u` (Pearson
−0.925), composed ENOB −2.421 bits per decade.

| | `C_u` | SFDR (row ≥ 62 dB) | ENOB (row > 9.0) |
|---|---|---|---|
| as built, measured | 35.653 fF | 56.41 dB | 8.507 bits |
| A, extrapolated 0.18 decades past the sweep's last point | 54.516 fF | **≈ 52.9 dB (−3.5)** | **≈ 8.06 bits (−0.45)** |
| B, interpolated between the 26.0 and 30.0 fF points | 27.258 fF | ≈ 59.6 dB (+3.2) | ≈ 8.90 bits (+0.39) |

The governing (extracted) results are 60.40 dB / 8.857 bits as built;
neither design has an extracted point, and one 1-LSB code flip is ≈ 1 dB
on this 64-sample FFT.

### Reproducing the estimates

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
#    plates of 4.0, 5.0 and 5.001 um square -> exactly one MIMTM.8a marker,
#    bbox (0,0)-(4000,4000): exactly 25.000 um^2 does not fire (max exclusive).
REPO="$PWD"; cd "$(mktemp -d)"
"$KP" - <<'EOF'
import klayout.db as kdb
ly = kdb.Layout(); ly.dbu = 0.001; top = ly.create_cell("TOP"); li = ly.layer(75, 0)
for i, s in enumerate((4000, 5000, 5001)): top.shapes(li).insert(kdb.Box(i*20000, 0, i*20000 + s, s))
ly.write("probe_8a.gds")
EOF
klt drc --engine klayout --top TOP -o probe_8a.drc.json probe_8a.gds \
  --deck-var variant=gf180mcuD --deck-var metal_top=11K --deck-var metal_level=5LM \
  --deck-var mim_option=B --deck-var decks=all --deck-var run_mode=deep --deck-var threads=2
python3 -c 'import json; r = json.load(open("probe_8a.drc.json")); print([(m["rule"], m["bbox"]["right"]) for m in r["violations"] if m["rule"] == "MIMTM.8a"])'
cd "$REPO"
# 3. A's ADC_TOP at a 5.0 um plate: gen_adc_top.build() in memory (draws and
#    writes nothing) -- the call area_feasibility.py's unit_cap_sweep makes.
#    -> [727.33, 191.8] um, 139501.9 um^2:
PYTHONPATH=layout/adc-top "$KP" - <<'EOF'
import os, sys; sys.argv = [sys.argv[0]]
import gen_adc_top as g, lib.geometry as geo, lib.netlist as nl
d = nl.design_dir(g.HERE); s = nl.parse(os.path.join(d, "adc-top", "adc_top.spice")); g.block_subckt(s)
g.UNIT_CAP_NM, g.UNIT_PITCH = 5000, geo.mim_pitch(5000, 5000)[0]
_, info = g.build(s, None, cell_name=g.CELL_NAME)
print(info["dimensions_um"]["block"], info["areas"]["block_total"])
EOF
```


```python
import math
N = math.log(2**11)                                   # 7.6246 tau = 1/2 LSB of an 11-bit step (DR-0002)
cap = lambda s: 1.99*s*s + 0.9532*s                   # fF, square plate side s in um (devchar Sec 1.2)
pitch = lambda s: s + 2*0.6 + 1.2                     # um: MIMTM.3 enclosure x2 + MIMTM.1 space
for name, s, n in (("built", 4.0, 1), ("A", 5.0, 1), ("B", 5.0, 2)):
    cp, cu = cap(s), cap(s)/n                         # n plates in series per unit
    su = 2.0/math.sqrt(n*s*s)                         # % : Pelgrom, A_C = 2.0 %*um, A_eff = n*s^2
    cin = 512*cu/1e3                                  # pF, per side (511 weighted + 1 terminator)
    tau = 570*128*cu*1e-6                             # ns : R_on,worst * Ceq(w=256) = 128*C_u (ohm*fF*1e-6 = ns)
    print(f"{name}: C_u {cu:.3f} fF  sigma_u {su:.3f} %  gain3s {96*su/100:.3f} DNL3s {67.83*su/100:.3f} LSB"
          f"  C_in {cin:.3f} pF  tau_in@100pF,250ohm {250*(100+cin)/1e3:.2f} ns (R<={30e3/(100+cin):.1f} ohm)"
          f"  @1nF,25ohm {25*(1000+cin)/1e3:.2f} ns (R<={30e3/(1000+cin):.2f})  7.62tau {N*tau:.1f} ns"
          f"  resid@2MS/s {512*math.exp(-31.25/tau):.3f} LSB"
          f"  Vref {256*cu*1.65e-3/1.6113:.2f} nF/{8.2e3/(256*cu/1e3):.0f} ohm"
          f"  Vcm {2*cin*1.65/1.6113:.1f} nF/{8.2e3/(2*cin):.1f} ohm")
p = pitch(5.0); aA, aB = (33*p+6.2)*(17*p+6.2), (33*p+6.2)**2
blk = lambda top: top + (117414.034 - 114196.8)       # ADC_BLOCK - ADC_TOP at 4.0 um (comparator column)
print(f"array/side A {aA:.1f} B {aB:.1f} um^2; ADC_BLOCK A~{blk(727.330*191.800):.0f}"
      f" B~{blk(727.330*(191.8 + math.sqrt(aB) - (17*p+6.2))):.0f} um^2")
d = math.log10(cap(5.0)/35.6528); f = math.log10(cap(5.0)/2/26.0)/math.log10(30/26)
print(f"SFDR A {56.41-19.00*d:.2f} dB ENOB {8.507-2.421*d:.3f}; B {59.75+f*(59.19-59.75):.2f} dB {8.960+f*(8.780-8.960):.3f}")
```

## Alternatives considered

- **B — a series pair of 5 × 5 µm plates per unit (the fallback).** Not
  adopted, on three grounds. (1) *Area*: twice the as-built block at
  ≈ 0.229 mm², outside DR-0024's proposed `< 0.16 mm²` and 2.3× the
  ratified row; a new area record would have to precede any layout work.
  (2) *Its matching claim rests on a quantity with no model*: the mid
  node's parasitic `C_m`. The sensitivity table above shows the gain-error
  row at 3σ = 0.53 LSB — a FAIL — if `C_m` is 10 % of `C_p` with 10 %
  unit-to-unit variation. The repo's own extraction bounds only the
  magnitude (the sampled node's 104.6 fF over ≈ 8,200 µm² of top-plate
  surface, ≈ 13 aF/µm², suggests `C_m ≈ 1 fF ≈ 2 %` of `C_p`) and says
  nothing about its variation; `gf180mcu.lyt` carries no parasitic data.
  (3) *Structure*: 2,048 MiM devices instead of 1,024, 1,024 floating
  nodes per side, 1,024 Metal5 mid-node straps to thread through the
  top-plate mesh, and a stack no `klt drc` run has seen. It is the better
  design on every row the drive question touches — the only one that
  leaves the Input and V_CM rows intact, and it moves ENOB/SFDR toward
  their targets — so its adoption condition is stated rather than left
  implicit: if the EE and market review judges the three drive figures in
  Decision, or the dynamic-row loss under Consequences, to be worth
  ≈ +0.086 mm² of block area, B replaces A — and only after `C_m` is
  characterized from an extracted test structure.
- **A bridge / coupling-capacitor array** (two sub-DACs joined by a
  `2^k/(2^k − 1)·C` coupling capacitor: ≈ 49 unit plates per side instead
  of 512, `C_in ≈ 2.7 pF`). Not chosen: it re-opens DR-0011 and DR-0014 —
  a new internal floating node, a new switching sequence, and a fractional
  coupling capacitor whose mismatch lands as an INL/DNL step at the
  sub-array carry. That is a topology decision, not the plate decision
  this record exists to make; it is the direction a later `C_in`-limited
  design would take.
- **A shared Metal4 bottom plate under two FuseTops** (`MIMTM.11` permits
  it for common nodes). Two capacitors in parallel with a common terminal
  do not reduce `C_u`, and the switched terminal moves onto FuseTop/Metal5,
  the top-plate mesh's own layer. Not a series unit; not pursued.
- **A rectangular 25 µm² plate** (e.g. 4 × 6.25 µm). No gain: the density
  law is area-dominated (54.6 vs 54.5 fF), Pelgrom's law is area-only, and
  a square minimizes the pitch area at fixed plate area because the 2.4 µm
  ring-and-space is per side.
- **A plate above the minimum for rule margin** (e.g. 5.2 µm, 27.0 µm²).
  Costs ∝ `C_u` on every row above for no electrical benefit; 5.000 µm on
  the 1 nm grid is exactly 25.000 µm² and the deck's `with_area(nil, 25.um)`
  does not fire at equality (the native deck run through `klt drc --engine
  klayout` on a three-plate probe; snippet under Estimates). Left as an implementation parameter: an implementation
  that wants margin against a deck revision pays the proportional price
  knowingly.
- **Waive `MIMTM.8a`.** Outside this study by the operator's ruling: a DRM
  minimum area, not waived without written foundry support; the dummy
  plates fire it as well as the real ones.
- **Keep the 4.0 µm unit and carry the 1,224 markers as a known finding.**
  Not chosen: it leaves a block that cannot be fabricated as drawn, and
  every DRC record after #1396 would have to re-state it.

## Consequences

**What A buys**

- Every FuseTop plate on the block is 25.000 µm², real and dummy alike:
  `MIMTM.8a` goes from 1,224 markers to 0 by construction. The dummy ring
  stays 100 single unconnected plates per side, so #1404's `CAP_MK`
  treatment applies to it unchanged.
- Matching margin grows on all three rows with no new structure: gain
  error 3.13σ → 3.9σ, and the largest `A_C` the gain row tolerates rises
  from 2.08 to 2.60 %·µm — the exposure to the `A_C` placeholder halves in
  the direction that matters.
- kT/C, the sampled-node `C_par` divider and the systematic charge-injection
  gain term all improve (∝ 1/`C_in`).
- No new node, device type or DRC structure: `gen_adc_top.py` changes one
  constant (`UNIT_CAP_NM` 4000 → 5000), the pitch follows from
  `mim_pitch`, and the tiling, centroid assignment, interconnect, LVS
  recognition and dummy treatment are untouched.

**What A costs — stated, not absorbed**

1. **Three published drive figures change (EE and market review).**
   Input: `≤ 250 Ω` → `≤ 230 Ω` at `C_pin = 100 pF` (the 1 nF / ≤ 25 Ω pair
   still passes). V_CM: `≥ 40 nF` → `≥ 60 nF` and `≤ 220 Ω` → `≤ 145 Ω` —
   DR-0026's whole-array release genuinely happens in one bit cycle, so
   both of its numbers scale with `C_total`. The 30 ns budget, the 5.3 MHz
   bandwidth derived from it, the 100 pF–1 nF `C_pin` range and the V_REF
   row's targets do not change; V_REF's margins shrink to 2.8× (decoupling)
   and 2.4× (impedance).
2. **The two FAILing dynamic rows get worse (EE review).** At ≈ 52.9 dB /
   ≈ 8.06 bits (schematic worst corner, extrapolated) the SFDR miss widens
   from 5.6 to ≈ 9.1 dB. The lever the sweep identified — widening the
   acquisition leg — was not adopted for area (DR-0025) and would now have
   to be 1.53× wider again; re-opening DR-0025 is a separate decision this
   record does not make.
3. **The 2 MS/s stretch bit-cycle budget stops closing.** 7.62 τ = 30.3 ns
   of the 31.25 ns cycle leaves 0.198 LSB of the 512-LSB step unsettled at
   the worst corner, and the serial budget is ≈ 37 ns. The stretch column
   was already unresolved for drive (DR-0002, DR-0013); this adds settling
   to that list. The ratified 1 MS/s rate closes with ≈ 25 ns (40 %) spare
   and 8e-5 LSB of residual.
4. **Area grows to ≈ 0.143 mm²** (+21.6 %): inside DR-0024's proposed
   `< 0.16 mm²` (89 %), further outside the ratified `< 0.1 mm²` (143 %).
   The Area row's verdict does not change and DR-0024's bound still holds,
   so no new area record is needed.
5. **The post-layout INL/DNL interaction is re-exposed.** The ×2.068 resize
   moved the extracted worst INL/DNL from 0.148/0.098 to 0.528/0.728 LSB
   through the drawn in-path resistance (2.07× the charge through the same
   R), and DR-0050's fold recovered it to 0.267/0.216. A at ×1.53 sits
   between those points on an axis nobody has swept post-layout. The
   27-point extracted INL/DNL campaign is owed before that row is claimed.
6. **Power and the supply-decoupling budget grow with `C_u`.** ≈ +7 % on
   power (estimate from §11.9.3's decomposition; `< 1 mW` holds at ≥ 3.8×)
   and 34.4 → ≈ 52.6 mA of CDAC peak current at DR-0036's binding corner.
   DR-0036's on-die decoupling is proposed and not yet sized; it must be
   sized at the new figure.
7. **Every downstream artifact re-mints.** The regeneration moves every
   coordinate in both arrays and everything placed relative to them, so
   the GDS-hash-keyed DRC, LVS, ERC, parasitics, PEX and signoff records
   all re-take, and the design netlist (`C_UNIT_FF`), the spec-line
   testbenches and every `C_u`-bearing deck re-generate.

**Unverified model assumptions, and the checks owed before implementation**

- `A_C = 2.0 %·µm` is a derated literature placeholder, not foundry data
  (devchar §5.1) — as for every matching row in this repo. The perimeter
  term is 8.7 % of `C_u` at 5 µm (10.7 % at 4 µm) and Pelgrom's law models
  the area term only.
- The ENOB/SFDR figures are a schematic-axis extrapolation 0.18 decades
  past the sweep's last point. Re-run the sweep at 54.516 fF
  (`sim/dr0019-cu-sweep/run_sweep.sh`) before quoting them as numbers.
- The settling and area figures are first-order: one lumped `R_on`, no
  top-plate mesh RC (the extracted `pinp` net carries 3.9 kΩ of lumped
  series R), and a bounding box that `gen_adc_top.py` cannot yet complete
  for `ADC_BLOCK` at 5.0 µm.
- The −81 ppm/V voltage coefficient of plates at or below 5 µm (devchar
  §1.5) applies at 5.0 µm as at 4.0 µm and is still in no simulated path.
- For B only: `C_m` and its local variation have no model; a B
  implementation needs an extracted test structure before any matching
  claim.
- Checks owed: the native deck (`MIMTM.8a` = 0, no new rule), `klt lvs`
  (1,024 MiM devices, counts unchanged), extraction, `sim/dr0014-sampling`,
  `sim/top-plate-cpar`, `sim/cdac-bit-settling`, `sim/adc-power`,
  `sim/vcm-drive-impedance` at the new `C_total`, the 27-point extracted
  INL/DNL, and the full PVT suite issue #197 lists.

**Coordination and implementation pointers (not done by this record).**
The regeneration should be one layout change with #838 (comparator
resistors), #1402 (poly end caps) and #1404 (`CAP_MK` on dummies): all four
move `adc_top.gds`/`adc_block.gds` and every record keyed to their hashes.
#1402's and #838's changes do not depend on the plate, so the order does
not matter, but doing them separately multiplies the re-minting.
Implementation touches `UNIT_CAP_NM` (`layout/adc-top/gen_adc_top.py`,
`layout/adc-top/cells/gen_adc_cells.py`), `C_UNIT_FF` 35.6528 → 54.516
(`design/adc-top/gen_adc_top.py`), `SOUTH_CMPCLK_PITCHES`, and
`area_feasibility.py`'s as-drawn baseline (2714 nm, which no longer
builds).

## Spec lines affected

- `README.md#target-specification` — Input row — changed (`≤ 250 Ω` →
  `≤ 230 Ω` at `C_pin = 100 pF`; exact 234.5 Ω). The 30 ns budget, the
  1 nF / ≤ 25 Ω pair and the 100 pF–1 nF range are unchanged. **Applied on
  ratification, with the implementation that draws the 5.0 µm unit — not
  by this proposed record.**
- `README.md#target-specification` — V_CM row — changed (external
  decoupling `≥ 40 nF` → `≥ 60 nF`; effective source impedance `≤ 220 Ω` →
  `≤ 145 Ω`; exact 57.2 nF / 146.9 Ω). **Applied on ratification, not by
  this proposed record.**
- `README.md#target-specification` — Input structure row — changed
  (`C_in` `18.254 pF` → `27.912 pF`; `R_on` range and the 5.3 MHz figure
  unchanged), with the implementation.
- `README.md#target-specification` — Area row — not changed: A stays
  inside DR-0024's proposed `< 0.16 mm²`; the row's measured figure becomes
  ≈ 0.143 mm² on implementation and the ratified `< 0.1 mm²` stays FAIL.
- `README.md#target-specification` — ENOB, SFDR, INL/DNL, Power,
  Reference and both Gain error rows — **no target change**; measured
  figures and margins move as stated under Consequences.
- `spec/cdac-sizing-memo.md` §4 / §5.5 / §6 — changed: the
  `3.840 µm ≤ s ≤ 4.1975 µm` window is replaced. The DRM's 25 µm² plate
  floor is the binding lower bound, the DR-0013 ceiling gives way to the
  re-published Input figure, and the chosen unit is `C_u = 54.516 fF`.
- `spec/timing-budget-memo.md` §3.1 — `T_CDAC_settle` — clarified (no
  target change): re-derived at 54.516 fF it is 30.3 ns, and the 2 MS/s
  stretch column no longer closes.
- `spec/decision-records/DR-0019-cdac-unit-cap-resize-for-gain-error-margin.md`
  — Status / Superseded by — changed (`proposed` → `superseded-by
  DR-0059` / `DR-0059`) **at ratification, not by this proposed record**.
