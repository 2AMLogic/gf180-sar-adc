# DR-0055: `sar_ctrl` ships the 15 µm tap-pitch re-route, fixed by hash — the superseded `0a0ab20b` route and the unadopted `f6eeac7` re-route `4fb91900` do not ship

- **Status**: proposed — requires operator sign-off
- **Date**: 2026-12-19
- **Decided by**: Builder agent, issue #1304. The route itself was taken,
  verified and committed by PR #1308 (issue #1305); this record fixes which
  layout ships.
- **Supersedes**: none — first record on which `sar_ctrl` layout ships. It
  reopens no decision of [DR-0022](DR-0022-layout-pdk-variant-pin.md),
  [DR-0023](DR-0023-digital-interface-device-flavor.md),
  [DR-0044](DR-0044-standard-cell-device-under-f6eeac7.md) or
  [DR-0052](DR-0052-osu-3v3-libraries-and-dr-0023-premise.md): the tooling
  pin, the cell library and the device stand unchanged. It amends none of
  [DR-0049](DR-0049-latch-up-tap-lattice.md), the analog block's own tap
  lattice: both answer the same rule pair, DRM DF.13 / DF.14, in different
  voltage columns — MV, 15 µm, here (the `mcu7t5v0` cells are
  `Dualgate`-marked; `comp.tap_distance.*.mv.1`), LV, 20 µm, in DR-0049
  (`comp.tap_distance.*.lv.1`). #1305 set the macro's pitch in code.
- **Superseded by**: (none while this record stands)
- **Related**: #1304 (this record's issue), #754 / PR #1306, #1305 / PR #1308,
  PR #1307 (closed unmerged: its DR-0053 pinned the route retired here),
  #274, #485, #1028, [DR-0003](DR-0003-clocking.md) and
  [DR-0008](DR-0008-sar-logic-synchronous.md) (the 62.5 ns clock, cited
  informationally), [DR-0050](DR-0050-decode-bank-tgate-pmos-shared-sd-fold.md)
  (the reserved footprint below),
  `sim/requalification-596-sar-logic.md` § "Re-qualified on the heavy fleet
  (issue #754)" and § "Re-routed and re-qualified for latch-up on the heavy
  fleet (issue #1305)", and the three P&R records linked in Context.

## Context

`layout/adc-top/sar_ctrl/sar_ctrl.{def,gds,v}` is the routed `sar_ctrl` macro
every downstream citation reads **by hash**: LVS, ERC, the STA and SDF
records, the gate-level replay, and signoff items 2, 3, 4, 5, 7 and 11
(digital) in `signoff/freshness.json`. Three routes of one synthesized
netlist (`sha256:69d5e68d…`) and one seed (1) exist:

| | A — `0a0ab20b` | B — `4fb91900` | C — `7c1e260f` |
|---|---|---|---|
| P&R record | [`20261015-221946-0a0ab20b.mcu7t5v0.pnr`](../../design/sar-logic/flow/sar_ctrl/records/20261015-221946-0a0ab20b.mcu7t5v0.pnr.md) | [`20261208-195221-4fb91900.mcu7t5v0.pnr`](../../design/sar-logic/flow/sar_ctrl/records/20261208-195221-4fb91900.mcu7t5v0.pnr.md) | [`20261208-210523-7c1e260f.mcu7t5v0.pnr`](../../design/sar-logic/flow/sar_ctrl/records/20261208-210523-7c1e260f.mcu7t5v0.pnr.md) |
| tap pitch; floorplan box | 100 µm (klt's built-in); 199.210 × 40 µm | 100 µm; 199.985 × 40 µm | **15 µm**; 199.985 × 40 µm |
| open_pdks / OpenROAD / klt | `c6d73a3` / `26Q3-1510-g6cb3f2b704` / 0.7.1 | `f6eeac7` / `26Q4-1310-g98c6045c72` / 0.9.0 | the same image as B |
| in git | until PR #1308 (`6772bace`) | never | **since `6772bace`** |

| file | A | B | C — **ships** |
|---|---|---|---|
| `sar_ctrl.def` | `96c8e30acde436cbcbf6f700f057f3eba68983b16acce69611ccc970cd87e53f` | `2bcf9d6ec4c0205fcdc95cad30f82870d204d47a78f0542a9a39befb14691859` | `7887ab644bcac4ebe81d544ca7831f64d0e510ee7e98fb0603bd5d9adb73c772` |
| `sar_ctrl.gds` | `b261719520ff0c769bd76c0851718ee4269e2ca27834dd263d4b0ebed205081a` | `e225bf81786d0e259c467819de3c070c32c29ce1652146a90c7d69f0a01299e4` | `6463fa6be608980981e6d4a0ca1391106f0022d0bea36a9f0d7e26a59d6bc168` |
| `sar_ctrl.v` | `6d32ab0ed1cd1ccb4b1d2c953060afbe3e5947bf634398661c2a04423023304b` | `e2fa406da2bf5c3d1e888dc9281bcf75b558717ed5b583eb790c26057f9d2016` | `acea9f2576b55347b5ab9b2941961a2fd5e391f99c6c095979fccbf70bcd63fa` |

Hash sources: columns A and B are `routed_trio_sha256` in
[`rs-20261208T194806Z-4fb91900-s00.fleet.json`](../../design/sar-logic/flow/sar_ctrl/reports/rs-20261208T194806Z-4fb91900-s00.fleet.json),
and A re-hashed from the blobs at `4c0bd01d^1`. Column C is
`routed_trio_sha256.regenerated` in
[`rs-20261208T210336Z-7c1e260f-s00.fleet.json`](../../design/sar-logic/flow/sar_ctrl/reports/rs-20261208T210336Z-7c1e260f-s00.fleet.json)
and `sha256sum` of the three files on `main`.

**How the question arose.** #754 re-qualified the flow under the pinned
`f6eeac7` and got B where it expected A, and filed the choice as #1304: adopt
B and re-take what the GDS hash binds, or keep A as a fixed artifact. Before
either was decided, #1305 showed that neither can ship. The request named no
tap pitch, so `klt place-and-route` used ORFS's 100 µm against a foundry reach
of 15 µm (DRM DF.13 / DF.14, on this library's 5 V / 6 V devices). On the
deck that evaluates those rules, klt 0.9.0's, A carries **365**
`comp.tap_distance.*.mv.1` markers
([`…4fb91900-s00.committed_drc.json`](../../design/sar-logic/flow/sar_ctrl/reports/rs-20261208T194806Z-4fb91900-s00.committed_drc.json),
183 + 182) and B **391**
([`…4fb91900.mcu7t5v0.pnr_drc.json`](../../design/sar-logic/flow/sar_ctrl/reports/20261208-195221-4fb91900.mcu7t5v0.pnr_drc.json),
196 + 195, on a stream whose routing went unchecked: #754's tarball shipped
no KLayout layer map). #1305 set the pitch to 15 µm, re-routed, and got C:
**0 violations**, with every routing layer checked
([`…7c1e260f.mcu7t5v0.pnr_drc.json`](../../design/sar-logic/flow/sar_ctrl/reports/20261208-210523-7c1e260f.mcu7t5v0.pnr_drc.json)).

| | A | B | C |
|---|---|---|---|
| `filltie` placed / components | 6 / 460 | 6 / 455 | 78 / 531 |
| logical cells | 188 | 188 | 189 |
| die / core (µm²); utilization | 7968.4 / 7792.96; 67.7183 % | 7999.4 / 7836.86; 67.3389 % | 7999.4 / 7836.86; 71.2605 % |
| wirelength | 7285 µm | 6880 µm | 7611 µm |
| route DRC / antenna | 0 / 0 | 0 / 0 | 0 / 0 |
| nominal slack / Fmax | 59.3335 ns / 315.801 MHz | 59.4046 ns / 323.064 MHz | 59.426 ns / 325.31 MHz |
| 15-corner worst setup / hold | 41.0121 / 0.51978 ns | 41.2714 / 0.49746 ns | 40.818 / 0.50481 ns |
| estimated power | 0.3018 mW | 0.2793 mW | 0.2745 mW |
| `klt drc --deck gf180mcu` | 208 under the 0.7.1 deck `9babf6fd…`; **365** under 0.9.0's | **391** under the 0.9.0 deck | **0** under the 0.9.0 deck `cf44de63…` |

Every figure is the three P&R responses' own, except the DRC counts, which
are the DRC reports'. Timing and power are the engine's informational numbers
at DR-0003's deliberately generous clock (engine-default activity); no SDC
claim is made. The logical-cell counts are components minus fillers, tap
cells and endcaps; C's as-built Verilog is committed, and its mix against A's
is `buf_4` 6 → 5, `clkinv_1` 25 → 26 and one new `clkinv_2` (a CTS dummy
load). B's Verilog was never committed, so its cell mix was not compared.

**Confounds.** The A → B bytes did not move for one reason. OpenROAD, klt and
the PDK pin all changed, and so did a design input: the reserved box,
199.210 → 199.985 × 40 µm (`area.json`'s `sar_logic_reserved` ringed
footprint 8646.028 → 8679.198 µm², DR-0050). The `tt_025C_3v30` Liberty is
byte-identical in all three responses (`sha256:f9dee07c…`); the LEF /
tech-LEF side of the re-pin was not compared file by file, and no run
separates the tools from the box. B → C moved two things, not one: the tap
pitch (the placement change) and the layer map. The fleet restored
`gf180mcu.map` for the DEF-to-GDS conversion, so `layer_map.resolution` in the
archived P&R responses is `family`, `none`, `family` for A, B and C. B's
response warns that its routing and vias landed on sequential layer numbers,
and its DRC report checks 10 layers against C's 16. B's and C's DRC counts
therefore differ in coverage as well as in placement.

## Decision

1. **The shipped `sar_ctrl` layout is route C** — DEF
   `7887ab644bcac4ebe81d544ca7831f64d0e510ee7e98fb0603bd5d9adb73c772`, GDS
   `6463fa6be608980981e6d4a0ca1391106f0022d0bea36a9f0d7e26a59d6bc168`,
   Verilog `acea9f2576b55347b5ab9b2941961a2fd5e391f99c6c095979fccbf70bcd63fa`:
   `pnr_sar_ctrl.py`'s output with `power.tapcell.distance_um` = 15 µm, the
   `7c1e260f` run. It is a **fixed artifact**, identified by those three
   hashes.
2. **A and B are not shipped and are not to be restored.** Each fails
   DRM DF.13 / DF.14 on the deck that evaluates it.
3. **The shipped macro is the committed flow's output under the heavy
   image's pins** (klt 0.9.0 at `5dbbad05ff42`, OpenROAD
   `26Q4-1310-g98c6045c72`, KLayout 0.30.13, open_pdks `f6eeac7`), on the
   evidence of the one committed receipt, the kept job's
   `rs-20261208T210336Z-7c1e260f-s00.fleet.json`. The committed bytes came
   from that job, so **this record does not claim the macro has been
   independently reproduced**, under these pins or any other.
4. **Every record a GDS hash binds was re-taken on C by PR #1308 and
   stands.** This record re-takes nothing and edits no evidence.
5. **No ratified spec line, bound, margin or budget changes.**

## Alternatives considered

- **Ship B and re-take what the hash binds** (#1304's option 1) — not
  chosen. B carries 391 latch-up markers at the same 100 µm pitch as A, and
  its DRC never checked the routing. Adopting it would have re-taken nine
  records onto a macro that fails the rule #1305 was filed for.
- **Keep A as a fixed artifact** (#1304's option 2, the Curator's
  recommendation; DR-0053 in PR #1307, approved by Judge and closed unmerged
  as superseded) — not chosen. A carries 365 latch-up markers under the 0.9.0
  deck: a foundry rule, not a deck artifact (DR-0049's precedent). It is not
  what the flow as committed produced under the heavy image (#754 got B),
  and its own P&R record was minted
  in a dirty tree under tools no longer installed. Pinning it would have
  kept a macro that cannot pass DRC.
- **Re-run A's flow at the old 199.210 µm box with inputs frozen, to
  separate the tools from the box before deciding** (the ratification
  reviewer's request on PR #1307) — not chosen, and **untried**. The test
  would explain why A and B differ; it cannot make either shippable, and no
  record relies on the attribution. The cause of the A → B placement and
  routing differences therefore stays **unknown**. Why B's GDS uses different
  layer numbers is not unknown: the layer map was missing (see above).
- **Record no decision** — let PR #1308's description and the macro's README
  speak. Not chosen: a decision that fixes which physical implementation
  ships belongs in `spec/` (CLAUDE.md), PR #1308 left it here on purpose,
  and a reader would otherwise have to reconstruct three routes from two
  evidence sections and a closed PR.

## Consequences

- **What C carries, by committed record (PR #1308).** `klt drc --deck
  gf180mcu` clean, 0 violations, and `klt tap-distance` at most 7.04 µm
  (n-well) and 7.01 µm (p-substrate) against 15 at every point; LVS `match`,
  1846 devices / 961 nets / 73 pins; `klt erc` clean; STA at five corners
  without a SPEF, in one five-corner request (every corner
  `constrained`), and SPEF-annotated 5 of 5 corners accepted (worst setup
  +55.6262 ns, hold +0.7206 ns); five SDFs and a gate-level
  replay passing 4 of 4 at all five corners; signoff 20 of 22 met, with
  `3.digital` moving `unmet` → `met`.
- **What that does not claim.** A clean run of klt's curated deck is not a
  foundry signoff (210 DRM rules unmodelled); the STA keeps an ideal clock
  and a lumped, no-resistance extraction; the gate replay ran without SDF
  timing checks.
- **T1 item 2 (digital)** keeps the standing `signoff/README.md` gives it:
  the row rests on the pinned hash and the committed flow, which the grader
  does not re-run. With C the shipped bytes are a recorded output of the
  committed flow, which #754 had found was not shown for A.
- **Bad: less room in the box.** The 78 tap cells raised utilization from
  67.34 % to 71.26 % and wirelength from 6880 to 7611 µm against B's
  placement. SPEF-annotated setup slack sits 0.03 to 0.05 ns below the
  November receipts taken on A.
- **Bad: the pin is fragile by nature.** A tool-pin bump, a PDK re-pin or
  any request change that moves one of the three hashes voids item 1 and
  needs a superseding record plus the nine records and the signoff re-pin
  PR #1308 re-took.
- **Bad: no committed evidence of reproduction.** Only the kept job's
  `fleet.json` is committed. The job table in
  `sim/requalification-596-sar-logic.md` reports that an earlier job
  (`rs-20261208T205314Z-59c91328-s00`, its record discarded for a renderer
  defect) produced the same three hashes, on the same `m7i.4xlarge` instance
  type, but its receipt was not committed, so this record does not rely on
  it. Showing reproduction takes a re-run whose receipt is committed.
- **Bad: a hazard that stays.** `pnr_sar_ctrl.py` writes the trio in place
  and nothing refuses the overwrite. Run under other pins it replaces the
  shipped files in the working tree (`git checkout -- layout/adc-top/sar_ctrl/sar_ctrl.def
  layout/adc-top/sar_ctrl/sar_ctrl.gds layout/adc-top/sar_ctrl/sar_ctrl.v`
  restores them without touching the README). A guard is a code change outside this record.
- **What A's records mean now.** They are not edited. Each one that names
  `96c8e30a…`, `b2617195…` or `6d32ab0e…` is evidence about a macro that no
  longer ships; PR #1308 superseded each with a record on C.
- **Hash erratum.** The committed-Verilog row of the #754 old-vs-new table in
  `sim/requalification-596-sar-logic.md` carries a 61-character hash for A.
  An erratum naming the 64-character value is appended to that record, which
  is append-only, so the next citation does not copy the truncation.

## Spec lines affected

- `README.md#target-specification` — **none**. No row is added, changed,
  relaxed or removed; this record fixes which physical implementation of the
  DR-0023 library choice ships, not a target.
- `layout/adc-top/sar_ctrl/sar_ctrl.{def,gds,v}` — **unchanged**: already
  route C since `6772bace`. This record pins them and edits none.
- `design/sar-logic/flow/pnr_sar_ctrl.py` — **unchanged**: it already sets
  `power.tapcell.distance_um` to 15.
- `layout/adc-top/sar_ctrl/README.md` — "Which route ships" section —
  **new**: all nine hashes, so a reader can tell A, B and C apart.
