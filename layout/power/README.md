# `layout/power/` — IR drop and electromigration (`klt power`)

**Is the supply adequate for what it powers?** `layout/erc/` answered the
structural half of that question (T1 item 11: `vdd` and `vss` each resolve
to exactly one electrical island) and stopped there, deliberately — IR drop
and electromigration are `klt power`'s question, not `klt erc`'s. This
directory is the analysis half. Issue #346.

The premise it priced at issue #346 was the finding `layout/erc/` surfaced
on the way past: **neither rail had any geometry above Metal1.** Block-level
continuity ran through Metal1 trunks stitched by **Poly2 risers** — the
Metal1-trunk / Poly2-riser channel router in
`layout/adc-top/lib/geometry.py`.

**That premise is no longer true, because this flow's own numbers retired
it.** The droop it measured depended on *which* labelled site a parent
landed the supply at, by a factor of six, and one of the four missed the
budget (issue #378). The three block-level `vdd`/`vss` straps run on
**Metal2** since [DR-0037][dr0037], landing on each sub-block's Metal1 trunk
through a single Via1. What is still Poly2 is every *in-sub-block* terminal
riser — one per device terminal, the channel router itself — which is why
the EM verdict below is still `pass_partial` and why this flow still reports
a Poly2 current density at all.

```
layout/power/
  README.md                    this file
  adc_block.power-spec.json    geometry + PDK numbers only (runnable bare,
                               extraction-only: no pads, no current model)
  cases.json                   the ASSUMPTIONS, named and sourced — where the
                               supply is landed, which resistance corner, what
                               each sub-block draws — plus what is asserted
  toolchain.json               pinned klt build, asserted before anything runs
  run_power.py                 composes, runs, asserts, mints a record
  reports/<record-id>/         klt power output verbatim + the composed spec
                               each case was actually run with, append-only
  records/<record-id>.md       append-only summary record
```

## Install and run

The power toolchain pin includes the two fixes from 2026-09-22 that affect
this block's droop calculation. `run_power.py` refuses to run under any
other build. See `toolchain.json`'s `_comment`.

```bash
pip install 'klayout-tools==0.10.0'
pip install 'klayout==0.30.13'

python3 layout/power/run_power.py            # run, assert, mint a record
python3 layout/power/run_power.py --check    # run, assert, write nothing
python3 layout/power/run_power.py --verify   # re-derive the committed reports, no klt
```

Headless: no KLayout GUI, no gf180mcu PDK install. `--verify` is stdlib-only
and is what CI runs: it **re-composes** every case's spec from
`adc_block.power-spec.json` + `cases.json` and compares it to the composed
spec committed beside that case's report, then re-reads the report and
re-asserts every expectation — network shape, droop at every site, the EM
roll-up, the Poly2 riser current density, the budget verdict — plus the
sha256 of the committed GDS and the report's own `provenance` block: the
layout and spec hashes `klt power` read, and the build identity against
`toolchain.json`. Edit the geometry, a sheet resistance, a
resistance corner or the measured current model, and that lane goes red
instead of leaving a droop verdict on file that describes none of them.

## The three inputs, and where each one comes from

A droop number is a joint function of geometry, PDK constants, and
assumptions. They are kept in separate files on purpose.

| Input | Lives in | Source |
|---|---|---|
| Layer numbers, device carve-outs | `adc_block.power-spec.json` | identical to `layout/erc/adc_block.supply-spec.json`'s, derived there from the PDK's own `gf180mcu.lyp` |
| Sheet resistance, via resistance | `adc_block.power-spec.json` (nominal) + `cases.json` `resistance_corners` (all three) | `gf180mcuD.tech` § *Layer resistance*, its own three `variants` blocks, citing foundry doc `180MCU_YI-141-EP059-01_10.pdf`; metals cross-checked against `gf180mcu_fd_sc_mcu9t5v0__{nom,max,min}.tlef`'s `RESISTANCE RPERSQ` |
| EM current-density limits | `adc_block.power-spec.json` | `gf180mcu_fd_sc_mcu9t5v0__nom.tlef` `DCCURRENTDENSITY AVERAGE` (`UNITS CURRENT MILLIAMPS 1`) |
| Where the supply is landed | `cases.json` `sites` + each case's `pad_site` | the eight `Metal1_Label` 34/10 texts in `adc_block.gds` itself, and, since issue #1382, the `vdd`/`vss` labels on the two supply pads the block draws on its south boundary (36/10) — this block's entire declared supply interface |
| What each sub-block draws | `cases.json` `current_models` | measured: `sim/adc-rail-current/`, 27-point PVT grid |
| The budget it is graded against | `cases.json` `budget` | [DR-0034][dr0034] — **proposed**, not ratified |

### Poly2 is ~80× Metal1, not ~1000×

Issue #346's body states that Poly2's sheet resistance is *"roughly three
orders of magnitude above Metal1's"*. It is not, and the number matters
enough to correct in the flow that measures it:

| | Poly2 | Metal1 | ratio |
|---|---:|---:|---:|
| nominal | 7.3 Ω/sq | 0.090 Ω/sq | **81×** |
| pessimistic | 15.0 Ω/sq | 0.104 Ω/sq | **144×** |

The likely origin of the ~1000× claim is the techfile's separate
poly-**resistor** flavours (`rpp` 350 Ω/sq, `rnp` 310 Ω/sq — the ones
`layout/adc-top/lib/geometry.py` quotes, because they are what the
comparator's load resistors are made of). Routing poly is
`resist (allpolynonres)`. The two differ by ~48×, and conflating them would
have overstated every riser in this flow by that factor.

## What the committed run says

Against `layout/adc-top/adc_block.gds` (top cell `ADC_BLOCK`, sha256
`fc10bb28…` since the SAR-reserve notch, [DR-0043][dr0043] — the same bytes `layout/erc/cases.json` and
`signoff/gf180-sar-adc.manifest.json` pin), at the **worst-corner average
supply current** the block was measured to draw (40.12 µA total,
`ff_125c_3.63v`), graded against [DR-0034][dr0034]'s 33 mV combined budget.
Record: `records/20260923-084734-5f13cf9.md`, the issue #378 re-run against
the Metal2-strapped geometry; the "was" column is the figure the previous
record (`20260923-070149-e84ad26`, Poly2 straps) reported, kept beside it
because the delta is the point:

| Supply landed at | R corner | Worst site | `vdd` + `vss` | was | Budget |
|---|---|---|---:|---:|---|
| `COMPARATOR` | nominal | `ADC_DECODE_BANK_N` | **1.703 mV** | 5.722 | PASS (19× margin) |
| `ADC_DECODE_BANK_N` | nominal | `COMPARATOR` | 12.770 mV | 14.907 | PASS (2.6×) |
| `ADC_TOP_SW` | nominal | `COMPARATOR` | 5.962 mV | 21.390 | PASS (5.5×) |
| `ADC_DECODE_BANK_P` | nominal | `COMPARATOR` | **13.227 mV** | 33.552 **FAIL** | PASS (2.5×) |
| `COMPARATOR` | pessimistic | `ADC_DECODE_BANK_N` | 2.767 mV | 10.877 | PASS (12×) |
| `ADC_DECODE_BANK_N` | pessimistic | `COMPARATOR` | 16.697 mV | (not run) | PASS (2.0×) |
| `ADC_TOP_SW` | pessimistic | `COMPARATOR` | 11.485 mV | (not run) | PASS (2.9×) |
| `ADC_DECODE_BANK_P` | pessimistic | `COMPARATOR` | **17.184 mV** | 58.552 **FAIL** | PASS (1.9×) |
| `COMPARATOR` | optimistic | `ADC_DECODE_BANK_N` | 0.772 mV | 1.248 | PASS |

**The verdict is: adequate as drawn, at every labelled landing site.**
This block has no supply pad — it has four labelled sites, and until issue
#378 which one a parent connected decided whether the budget was met.
It no longer does: all four meet DR-0034 at both the nominal and the
pessimistic resistance corner, the worst of the eight at 17.184 mV, 1.9×
inside budget. Both pessimistic-corner cases that did not exist before
(`ADC_DECODE_BANK_N`, `ADC_TOP_SW`) were added at #378 for exactly that
reason: "at every labelled site" is a claim about four sites, so four sites
are run.

**What that does and does not say.** The droop still varies by site —
13.227 mV at the worst landing against 1.703 mV at the best is a factor of
7.8 — so this is not a flat rail and the flow does not claim one. What
changed is that no labelled site misses the budget, which is what makes the
block integrable without an unstated, uncheckable constraint on the parent.
And the margins are still margins against a current that is a **lower
bound** (see "Two things" below), which is why 1.9× is reported as adequate
rather than comfortable.

**What issue #378 changed, and what it did not.** [DR-0037][dr0037] moved
the three block-level `vdd`/`vss` straps from Poly2 to **Metal2** with a
Via1 at each trunk. The solved networks keep their shape — `vdd` 476 nodes /
477 edges, `vss` 610 / 613, one island each — with 3 Metal2 and 8 Via1 edges
per rail replacing the same count of Poly2 and Contact edges. **`vcm` was
deliberately left on Poly2**: it is a reference, not a supply, and sources
no standing current in the measured model. **The extracted netlists are
byte-identical** — this moves conductors, not connectivity.

**What issue #356 did before it**, kept because the two deltas are
independent: drawing 25 n-well taps and strapping both substrate-tie rings
into `vss` ([DR-0035][dr0035]) grew both solved networks (`vdd` 376 → 476
nodes, `vss` 494 → 610) and made every droop figure ~1.6 % worse, with no
verdict flipped. Those taps are still Poly2 risers — #378 changed the
block-level straps only.

### Where the droop actually is

Two counterfactual corners bracket it, and both are committed cases rather
than arguments:

- **`control.metal2-as-poly2`** (retired from `cases.json`, see "Re-baseline
  at the SAR-reserve notch" below; still in records up to
  `20260923-084734-5f13cf9`) re-solved the *new* geometry with Metal2
  given Poly2's sheet resistance — i.e. #378 un-done — and returns
  **33.177 mV, FAIL**, at the same site and corner that read 33.552 mV
  before the change. That is the attribution: the improvement is the
  straps, not some other movement in the network.
- **`control.poly-as-metal1`** re-solves the `COMPARATOR` landing with
  Poly2 given Metal1's sheet resistance. It used to move the worst combined
  droop from 5.722 mV to 1.681 mV — **~71 %** of the block-level droop was
  the poly stitching. It now moves it from 1.703 mV to 1.574 mV: **~8 %**.
  The poly term is no longer the story; what remains is Metal1 trunk and
  Contact.

One line does not move at all between the two: the `COMPARATOR` site's own
`vss` bounce, 1.4421 mV in both. That is the comparator's *local* access
resistance — its own 30.7 µA through its own contacts and short Metal1 runs
— not the block-level rail. (At the optimistic corner, where contacts are
0 Ω, it halves to 0.739 mV, which says roughly half of it is Contact.)

### Electromigration: `pass_partial`, and why it can never be `pass`

| | |
|---|---|
| `em_verdict.status` | `pass_partial` at every average-current case |
| failing edges | **0** |
| checked edges | 375 |
| unchecked edges | **715** |

Every unchecked edge is on **Poly2 or Contact**, because gf180mcuD publishes
no current-density limit for either: `Poly2` is `TYPE MASTERSLICE` and `CON`
is a bare `TYPE CUT` in the standard-cell tech LEF, with no
`DCCURRENTDENSITY` line, and nothing else in the install has one. `klt power`
counts them unchecked rather than guessing — correctly. This verdict cannot
become `pass` without a published poly limit, and no amount of re-running
will change that.

**Issue #378 moved the counts and not the verdict, which is worth being
exact about because #378's own acceptance criteria hoped otherwise.**
Carrying the block-level straps on Metal2 moved 22 edges per solve onto
roles that *do* publish a limit (353 → 375 checked, 737 → 715 unchecked),
so the edges carrying the most block-level current are now checked ones.
But every in-sub-block terminal riser is still Poly2 — one per device
terminal, by construction of the channel router — so `pass_partial` is
structural here, not a re-run away. Making it `pass` needs either a
published poly limit or a rewrite of `lib/place.Channel`, and
[DR-0037][dr0037] says so rather than implying the strap change settled it.

What *can* be said is the measured density. `run_power.py` derives it from
each segment's own reported resistance and endpoint nodes (see "What
`klt power` did not report" below):

| Case | Worst Poly2 riser | Width | Density |
|---|---:|---:|---:|
| `COMPARATOR` landing, nominal | 4.53 µA | 0.40 µm | **1.13 × 10⁻⁵ A/µm** |
| `ADC_DECODE_BANK_P` landing, nominal | 4.53 µA | 0.40 µm | **1.13 × 10⁻⁵ A/µm** |
| `ADC_TOP_SW` landing, nominal | 4.53 µA | 0.40 µm | **1.13 × 10⁻⁵ A/µm** |
| `ADC_DECODE_BANK_P` landing, `control.metal2-as-poly2` | 17.31 µA | 0.40 µm | 4.33 × 10⁻⁵ A/µm |

The worst Poly2 density is now the **same edge at the same current for every
landing site** — a `vss` riser carrying 4.53 µA — because no Poly2 edge is
on the block-level path any more; the site-dependent figures this table used
to carry (17.32 µA at the `ADC_DECODE_BANK_P` landing, 39.79 µA at
`ADC_TOP_SW`) were the block-level straps, and they are Metal2 now. The
counterfactual row is those straps put back on poly, kept so the number that
used to be here is still readable. Earlier edge-count history: 213 → 353
checked at issue #356, as the 25 well-tap risers and two strapped ring
annuli joined the rails.

For scale, and **not** as a verdict: Metal1's own published DC limit is
6.7 × 10⁻⁴ A/µm, so the worst Poly2 riser carries about a seventh of what
the same width of Metal1 would be allowed. Polysilicon's real DC limit is
not Metal1's and is not published here, so this is context for a human
reading the number, not a pass.

### The peak-current case is an upper bound, not a prediction

`sim/adc-rail-current/` also measures the **peak** current — 34.38 mA worst
corner (`ff_-40c_3.63v`), ~860× the average, because the CDAC's bottom-plate
T-gate legs switch together. Solving the same static network at that current
reports **4.93 V** of combined droop on a 3.3 V rail (17.99 V before the
Metal2 straps), and an EM verdict of `fail` with 30 failing edges.

That is not a prediction of the rail voltage. It is what a purely resistive
network with **no charge storage in it** would develop if asked to source a
sub-nanosecond switching transient as a DC current — i.e. a statement that
the DC path alone cannot source the peak. That is true of essentially every
block, and it is what decoupling is for. **This block neither draws nor
specifies any decoupling**, and that gap is now recorded rather than
implied: see [DR-0034][dr0034]'s Consequences, and issue #379, which
asks for the decoupling budget this flow deliberately does not claim.

That budget is now written — [DR-0036][dr0036], issue #379 — and it uses
this case, without changing it: read as an effective resistance rather than
as a droop, `17.987806 V / 34.383980 mA = 523 Ω` is the resistance between
the landing site and the decode banks *at the peak's own load distribution*
(the average case's same path is `5.616 mV / 40.120 µA = 140 Ω`; the two
differ because the average is comparator-dominated and the peak is
CDAC-dominated, which is exactly why the peak case is not a scaled average
case). DR-0036 is what concludes from that number that any local decoupling
has to be drawn **inside** `ADC_BLOCK`. Nothing in this flow changes: the
case stays an upper bound, and DR-0034 stays the static budget.

The case is kept in the committed set, with `budget_status: fail`, precisely
so that the gap is visible in the evidence rather than resting on a sentence
in a README.

### Two things that make the measured current a LOWER bound

Both travel with the verdict because both push the droop the wrong way:

1. **The SAR sequencer and output register draw nothing.** They are DR-0010
   rung-1 ideal XSPICE primitives in the deck, so their flip-flop and decode
   current is absent from every number here. The dominant digital term —
   driving the array's 72 T-gate legs — *is* measured; the sequencer's own
   consumption is not.
2. **2 ns is the deck's maximum timestep.** A switching spike shorter than
   that is averaged over the step it lands in.

So the margins quoted above are margins against a current that is smaller
than the real one, which is why 1.9× at the worst site and corner is
reported as adequate rather than as comfortable.

## The controls

A clean number is worth its verdict only if it could have come out
differently. Three cases exist for the three ways it could have been a lie:

- **`control.doubled-current`** doubles every instance current and asserts,
  site by site, that every combined droop is **exactly** 2× the case it
  perturbs (1.703 → 3.406 mV). A linear resistive network must do that; a
  solve that had quietly stopped consuming the current model, or that was
  reporting some other network, cannot. The assertion is on the *factor*,
  not merely on the numbers differing.
- **`control.poly-as-metal1`** is the attribution counterfactual described
  above. When #346 filed it, an answer close to the real one would have
  meant the poly risers were not the story and #346's premise was wrong. It
  now IS close to the real one (1.574 vs 1.703 mV) — which is the same
  statement read from the other side, after [DR-0037][dr0037] took the
  block-level current off poly.
- **`control.metal2-at-4x-poly2`** replaced `control.metal2-as-poly2`
  at the notch re-baseline (below). It is the control on issue #378: the
  current geometry with Metal2 at 4× Poly2's sheet resistance (29.2 Ω/sq),
  which must FAIL the budget (45.901 mV vs 33 mV). Its predecessor, kept
  here for the history, was the control on issue #378 itself: the
  new geometry with Metal2 given Poly2's sheet resistance, which must
  return this block to the pre-#378 verdict (33.177 mV, FAIL, against
  33.552 mV measured on the Poly2-strapped geometry). If it did not, the
  improvement would be coming from something other than the straps and the
  whole change would be unattributed.

## Re-baseline at the SAR-reserve notch ([DR-0043][dr0043], #692)

Record `records/20261106-202719-e38687e0.md` re-runs every case on
`adc_block.gds` sha256 `fc10bb28…` (pinned `klayout-tools==0.6.0`, klayout
0.30.10). Earlier records are untouched; the tables above describe the
pre-notch geometry (`501f3985…`) they were minted on.

- **Network.** `vss` grew from 610 nodes / 613 edges to 630 / 633 (+20
  Metal1); EM checked edges 375 → 395. `vdd` is unchanged.
- **Droop moved, still well inside budget.** The `COMPARATOR` landing's
  worst site moved from `ADC_DECODE_BANK_N` to `ADC_DECODE_BANK_P` and its
  worst combined droop rose 1.703 → 3.048 mV: the notch lengthens the `vss`
  path to that bank. The `ADC_DECODE_BANK_P` landing's worst is 12.653 mV
  (was 13.227) and the worst pessimistic case is 16.697 mV (1.98× inside
  33 mV). A consequence of the notch, cross-referenced to #692; no verdict
  changed except the control below.
- **The old negative control stopped discriminating.**
  `control.metal2-as-poly2` returned 33.177 mV (FAIL) before the notch and
  32.60 mV (PASS, 0.4 mV under the 33 mV budget) after it. Its expectation
  was **not** flipped to pass. It was replaced by
  `control.metal2-at-4x-poly2` (Metal2 at 29.2 Ω/sq, a larger seeded
  defect), which fails the budget at 45.901 mV, a margin of 12.9 mV.
- **Peak upper-bound case.** Still `fail` by construction (static solve of a
  switching peak, no decoupling; see above).

## Re-baseline at the decode-bank fold ([DR-0050][dr0050], #940)

Record `records/20261121-134351-c352caca.md` re-runs every case on
`adc_block.gds` sha256 `b70635c8…` (pinned `klayout-tools==0.6.0`, klayout
0.30.10). Earlier records are untouched; the tables above describe the
geometries they were minted on (`fc10bb28…` and, for the #926 re-pin, the
stream `e34ae69a…` carried by record `20261119-085256-4c7c398b`).

**This re-baseline changes budget verdicts, not just numbers.** The fold's
wider bank rows (480.66 → 532.77 um; row right edge 434.66 → 523.94 um)
move every supply-path X derived from that edge, lengthening the solved
paths to the `COMPARATOR` site and the opposite bank at unchanged pad
landings. The solved network keeps its shape (`vdd` 476 nodes / 477 edges,
one island, same per-layer edge histogram) — only geometry moved.

| Supply landed at | R corner | Worst site | `vdd` + `vss` | was | Budget |
|---|---|---|---:|---:|---|
| `COMPARATOR` | nominal | `ADC_DECODE_BANK_P` | 7.214 mV | 1.706 | PASS (4.6×) |
| `ADC_DECODE_BANK_N` | nominal | `COMPARATOR` | 25.566 mV | 12.825 | PASS (1.29×) |
| `ADC_TOP_SW` | nominal | `COMPARATOR` | 24.537 mV | 6.083 | PASS (1.34×) |
| `ADC_DECODE_BANK_P` | nominal | `COMPARATOR` | 24.399 mV | 13.294 | PASS (1.35×) |
| `COMPARATOR` | pessimistic | `ADC_DECODE_BANK_P` | 13.411 mV | 2.770 | PASS (2.5×) |
| `ADC_DECODE_BANK_N` | pessimistic | `COMPARATOR` | 42.260 mV | 16.762 | **FAIL** (was PASS 2.0×) |
| `ADC_TOP_SW` | pessimistic | `COMPARATOR` | 46.772 mV | 11.630 | **FAIL** (was PASS 2.9×) |
| `ADC_DECODE_BANK_P` | pessimistic | `COMPARATOR` | 39.889 mV | 17.263 | **FAIL** (was PASS 1.9×) |
| `COMPARATOR` | optimistic | `ADC_DECODE_BANK_N` | 1.943 mV | 0.775 | PASS |

- **Nominal still passes everywhere, at reduced margin** (1.29× at the
  worst, vs 1.9× pre-fold). [DR-0034][dr0034] remains **proposed**, not
  ratified; the budget's binding conditions are the nominal-corner cases.
- **The pessimistic resistance corner now exceeds the proposed 33 mV
  budget at three of the four landings** (39.9–46.8 mV). This is the
  fold's disclosed cost, stated rather than smoothed over: the
  −13,434.100 um² (−10.26 %) area saving trades power-delivery margin at
  the pessimistic corner. Recovery (wider bank trunk, added far-hop
  columns) belongs to a future power-delivery iteration, not to this
  adoption — the same split the Area row's remaining gap takes.
- **`control.metal2-at-4x-poly2` stopped failing** (47.409 → 24.819 mV,
  FAIL → PASS). The control still moves the answer (network-wide droop_sum
  2149.4 → 2266.3 mV under the seeded 29.2 Ω/sq Metal2, +5.4 %), so the
  solve demonstrably consumes the Metal2 sheet-R, but its discriminating
  power collapsed: post-fold the binding path is in-bank (Poly2 risers,
  Contact, the longer Metal1 trunk), and the 3 Metal2 bridge edges no
  longer dominate any landing's verdict. `vcm`'s far hop joining the
  supplies on Metal2 (DR-0050) is not on a solved net and contributes
  nothing to this control. A future power-delivery iteration that makes
  Metal2 load-bearing again should re-examine whether this control still
  seeds a large-enough defect to discriminate.
- **Electromigration**: still `pass_partial`, 0 failing edges; checked
  edges 413 → 451, unchecked 718 → 772 (the +72 folded PMOS devices add
  contacts and edges).
- `control.doubled-current`'s exact-2× assertion and the
  `control.poly-as-metal1` attribution both still hold (2.641 vs 7.214 mV
  at the reference landing: the poly term is ~10 % of the block-level
  droop — the Metal1 trunk and Contact now carry it, consistent with the
  in-bank attribution above).

## Re-baseline at the edge pins (issue #1382)

Record `records/20261224-034552-8379d190.md` re-runs every case on
`adc_block.gds` sha256 `ce0a4a8d…` (pinned `klayout-tools==0.6.0`, klayout
0.30.10). Issue #1382 drew two supply pads on the block's south boundary,
each a Metal2 drop with one Via1 onto decode bank P's own `vdd`/`vss` trunk,
and labelled them on 36/10. The solved networks grew (`vdd` 476 → 487
nodes, `vss` 743 → 754; 13 and 14 Metal2 edges, was 3 and 4; 473
EM-checked edges, was 451, unchecked unchanged at 772) and `cases.json`
gained a fifth site, `ADC_BLOCK`, and two cases.

**No existing figure moved.** With the supply landed at any of the four
sub-block sites, the droop at every site is the figure in the tables above,
to the printed digit: the new stubs carry no current unless the supply is
landed on them. All thirteen pre-existing verdicts stand, including the
three pessimistic-corner failures the fold left.

**The pads are the second-best landing at the nominal corner and the only
other one under budget at the pessimistic corner.** The two cases added,
with the supply on the pads:

| Supply landed at | R corner | Worst site | `vdd` + `vss` | Budget |
|---|---|---|---:|---|
| `ADC_BLOCK` (south-edge pads) | nominal | `COMPARATOR` | 14.468 mV | PASS (2.3×) |
| `ADC_BLOCK` (south-edge pads) | pessimistic | `COMPARATOR` | 28.763 mV | PASS (1.1×) |

At the nominal corner that sits between `COMPARATOR` (7.214 mV) and the
three other sub-block sites (24.4–25.6 mV); at the pessimistic corner it
is the only landing other than `COMPARATOR` under the budget, at 1.1×
rather than over it. The margin is thin and [DR-0034][dr0034] remains
**proposed**. The pads are where `layout/adc-top/README.md` ("The interface
as drawn") tells an integrator to enter the supply; these two cases are
the check that the entry offered is one that meets the budget.

## Re-baseline at the klayout-tools 0.10.0 pin (issue #652)

Record `records/20261223-235854-67541419.md` re-runs every case on the same
`adc_block.gds` sha256 `b70635c8…` under the published wheel
`klayout-tools==0.10.0` (tag `v0.10.0`, commit `9152898a`, KLayout
`0.30.13`) — the build `layout/toolchain.json` and
`layout/erc/toolchain.json` already pin, so the three `klt-layout` venvs
install one build again.

- **Nothing moved.** The solve is bit-identical to the 0.6.0 record
  `20261121-134351-c352caca`: across all 13 cases the largest absolute
  change in any node droop, node voltage, edge current, edge resistance or
  pad current is exactly 0, and no budget, EM or worst-site verdict moved.
  That comparison is the record's own "Change against the previous record"
  table, recomputed by `run_power.py` from the two records' committed
  reports rather than copied by hand.
  Records minted from here on also name changed failing and worst EM edges
  (from each report's `em_verdict`) where a case's EM status is unchanged.
  They also match nodes and edges by id only where layer, position, kind and
  endpoints agree and both reports carry a solved sample for every node and
  edge (otherwise the comparison reads n/a), and list cases that only the
  previous run had.
- **Spec schema.** 0.10.0 rejects the private `_sheet_resistance_source`,
  `_resistance_source` and `_current_limit_absent` keys (#799 counted nine
  in a composed spec, reported one per run). They moved to the tool's
  first-class `sheet_resistance_source`, `resistance_ohm_source` and
  `current_limit_source` (klayout-tools#5791) with every string verbatim
  and no number changed. Poly2 and Contact declare `current_limit_source`
  with no limit beside it — the honest form for "no published number" —
  and their edges still grade `unchecked`, so EM stays `pass_partial`.
- **Provenance.** Every report now carries `klt power`'s own `provenance`
  block (klayout-tools#2349); the runner's `_layout_sha256` stand-in is
  retired and `--check`/`--verify` assert the tool's hashes instead. See
  "What `klt power` did not report" below.
- **Not a re-adoption of the budget.** [DR-0034][dr0034] remains
  **proposed**; the pessimistic-corner failures above are unchanged and
  are still the open power-delivery finding.

### Resistance citations in the corner and control cases

Record `records/20261224-031519-c0fcaecf.md` supersedes
`20261223-235854-67541419`. That record's numbers stand, but
where a corner or seeded control overrode a resistance, its composed specs
and reports still cited the nominal value. `compose_spec` now keeps the base
citation only where the number is unchanged and otherwise cites the
`cases.json` `resistance_corners` entry that set it. No solved value moved.

The record's comparison section also changed: it reads the verdicts the
previous completed record reported, instead of re-grading that record's
reports with the current sites and budget.

### The edge-pin stream under 0.10.0

Record `records/20261224-131719-da2a7a0f.md` re-runs
all 15 cases of the issue #1382 stream (`adc_block.gds` sha256
`ce0a4a8d…`) under `klayout-tools==0.10.0`. Against the 0.6.0 record
`20261224-034552-8379d190`, the largest absolute change in any solved field
is 0 and no budget, EM or worst-site verdict moved.

### The contacted-bottom-plate stream under 0.10.0

Record `records/20261228-175034-c7b42b1a.md` is the current one. It re-runs
all 15 cases of the issue #1419 stream (`adc_block.gds` sha256
`42ee7a73…`) under `klayout-tools==0.10.0`. Against the 0.6.0 record
`20261228-055324-8695734b`, the largest absolute change in any solved field
is 0 and no budget, EM or worst-site verdict moved.

## What `klt power` did not report (and what was done about it)

Two gaps were found standing this flow up. Both were filed upstream per this
repo's friction protocol and worked around here in a way that failed loudly
if the workaround stopped being valid. **Both are closed in the pinned
0.10.0** (issue #652). The layout-hash stamp is retired; the Poly2 width
calculation is retained, as item 1 explains.

1. **Per-edge geometry** —
   [klayout-tools#2345][ktp2345]. Before 0.10.0 an edge carried
   `resistance_ohm` and `current_limit_a` but not the
   `length_um`/`cross_um` both were computed from, so a role with **no**
   published limit (Poly2, Contact — exactly the
   ones this block's rail runs through) had no derivable current density at
   all. `run_power.py` inverted the documented model instead:
   `cross_um = sheet_r × dist(node_from, node_to) / resistance_ohm`. The
   inversion **is still what the Poly2 densities rest on, and is asserted
   every run** against the roles that *do* publish a
   limit — for every Metal1 edge it must reproduce
   `current_limit_a / current_limit_a_per_um` to 1 part in 10⁶ — so an
   upstream change to the segment model fails the run rather than silently
   rescaling a density. 0.10.0 reports `cross_um` directly; at the
   re-baseline the inversion agreed with the tool's own value on all 703
   metal edges of a case to 1.5×10⁻⁸ relative.
2. **No `provenance` block** — [klayout-tools#2349][ktp2349].
   Before 0.10.0 `klt power` echoed `file`/`spec` as bare paths and
   nothing else, so a committed report could not be tied to the bytes it
   was solved against. `run_power.py` stamped `_layout_sha256` into each
   committed report and committed the composed spec beside it —
   *this runner's* attestation, not the tool's, weaker for
   exactly that reason — and `check_case` failed the run if a `provenance`
   block ever appeared, so the stand-in was retired
   deliberately rather than left to rot. That is what happened at the
   0.10.0 pin: every report now carries
   `provenance.input.content_hash` (the layout) and
   `provenance.spec.content_hash` (the composed spec); `--check` and
   `--verify` assert both against the files on disk, `--verify` holds the
   block's build identity against `toolchain.json`, and no `_layout_sha256`
   is written. Records up to `20261121-134351-c352caca` keep their stamp:
   it is history, not a live check.

Two further `klt power` defects were found, filed, and **fixed** before this
flow's first record: [klayout-tools#2259][ktp2259] (a via attached to the
nearest node on the whole net instead of the polygon it lands on —
which fragments exactly this trunk-and-stub topology and reported ~0 mV
droop) and [klayout-tools#2260][ktp2260] (no `devices[]` carve-out, so the
comparator's poly load resistors and the CDAC's MiM caps were solved as
wire). Both are in every release since `v0.6.0`, the pinned `v0.10.0`
included. Both would have produced a *wrong
answer* rather than no answer, which is why `toolchain.json` asserts the
build instead of merely recording it.

## Scope: what this flow does not claim

- **Nothing transient.** A static DC solve prices the average current. See
  the peak-current section above; the transient half is budgeted separately
  by [DR-0036][dr0036] (issue #379), which cites this flow's numbers and
  changes nothing in it.
- **No substrate or well path.** Only the declared conductor roles are
  modelled. `ADC_BLOCK`'s guard rings reach diffusion, not a labelled
  supply (`layout/erc/well-tap-audit.json`, [DR-0032][dr0032]) — so the 203
  `Contact` shapes `klt power` warns it skipped are diffusion contacts, not
  a missing supply path. Any real parallel conduction through substrate or
  well would *lower* the droop, so omitting it is conservative.
- **No package or board.** The pad is an ideal source at 3.3 V.
- **`VSUBS` is not modelled**, for the same reason `layout/erc/` does not
  declare it: it carries no label text in this stream.

[dr0032]: ../../spec/decision-records/DR-0032-implant-layers-not-drawn.md
[dr0043]: ../../spec/decision-records/DR-0043-sar-reserve-notch-placement.md
[dr0035]: ../../spec/decision-records/DR-0035-well-taps-and-tie-straps.md
[dr0034]: ../../spec/decision-records/DR-0034-supply-droop-budget.md
[dr0036]: ../../spec/decision-records/DR-0036-vdd-decoupling-budget.md
[dr0037]: ../../spec/decision-records/DR-0037-block-level-supply-straps-on-metal2.md
[dr0050]: ../../spec/decision-records/DR-0050-decode-bank-tgate-pmos-shared-sd-fold.md
[ktp2259]: https://github.com/2AMLogic/klayout-tools/issues/2259
[ktp2260]: https://github.com/2AMLogic/klayout-tools/issues/2260
[ktp2345]: https://github.com/2AMLogic/klayout-tools/issues/2345
[ktp2349]: https://github.com/2AMLogic/klayout-tools/issues/2349
