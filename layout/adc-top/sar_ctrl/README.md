# layout/adc-top/sar_ctrl/ — the SAR-logic sequencer's placed-and-routed macro

Issue #274 (DR-0023 follow-on (b)). This directory holds the **placed and
routed** digital macro for the SAR-logic sequencer — the physical
implementation of `design/sar-logic/rtl/sar_ctrl.v`'s `sar_ctrl_a`, one
step past issue #272's synthesized gate netlist
(`design/sar-logic/flow/sar_ctrl/netlist/sar_ctrl.mcu7t5v0.synth.v`).

Unlike every other cell under `layout/adc-top/`, this macro's "source" is
not hand-placed KLayout primitives — it is `klt place-and-route`
(OpenROAD's native Tcl API) driven from the synthesized netlist plus a
fixed request document. The **reviewable source** is
[`design/sar-logic/flow/pnr_sar_ctrl.py`](../../../design/sar-logic/flow/pnr_sar_ctrl.py)
(the driver script) and the request/response JSON it writes under
[`design/sar-logic/flow/sar_ctrl/reports/`](../../../design/sar-logic/flow/sar_ctrl/reports/)
— the files in *this* directory are that run's output, exactly the same
"generated, not hand-edited" convention the rest of `layout/adc-top/`
follows for its own `.gds`/`.spice` pairs. The run in question is the
`7c1e260f` one; "Which route ships" below names the two earlier routes it
replaces.

```
layout/adc-top/sar_ctrl/
  sar_ctrl.gds   merged, routed GDS (DEF + standard-cell GDS views, KLayout pya, in-process)
  sar_ctrl.def   routed DEF (OpenROAD's own write_def)
  sar_ctrl.v     as-built gate-level Verilog (CTS buffers/resizes/fillers/tapcells included --
                 NOT byte-identical to design/sar-logic/flow/sar_ctrl/netlist/sar_ctrl.mcu7t5v0.synth.v)
```

## Reproduce

```bash
python3 design/sar-logic/flow/pnr_sar_ctrl.py
```

Requires `klt`/`openroad` on `$PATH` and the gf180mcu PDK resolvable the
same way `sim/harness/pdk.py` resolves it everywhere else in this repo
(`docs/environment-setup.md` §4). `openroad` has no apt/pip package — see
`klayout-tools`' `docs/cli/place-and-route.md` "Installing OpenROAD" for
the Docker-wrapper recipe this macro's own evidence record was produced
with. On a dispatch worker, where the OpenROAD-backed steps run on the Spot
batch fleet's heavy image instead, the committed route is reproduced by
`design/sar-logic/flow/fleet/stage.py --commit <sha> --flows
design/sar-logic/flow/fleet/flows-1305.json --issue 1305` and the submit
command it prints (`fleet/run_flows.py` runs the driver unchanged there).

## Current geometry: rebuilt with the start clear (issue #328, 2026-12-31)

The files in this directory are the rebuild of the `sar_ctrl.v` that clears
`eng[9:1]` on `start` (DR-0060, proposed), minted by Spot `repo-script` job
`rs-20261231T003245Z-19b7a87c-...-s00` (klt 0.10.9, OpenROAD
`26Q4-1310-g98c6045c72`, open_pdks `f6eeac7`) on `flows-328.json`:

| file | sha256 | replaces |
|---|---|---|
| `sar_ctrl.def` | `fbaef97b790b9d862ee949b055300ba31c2be6a620fe30ecfdcec6714aa94a3d` | `7887ab64…` |
| `sar_ctrl.gds` | `5db702c38e109347947c7bcd821244497ba39eb9a74580c534715a3e3bafb356` | `6463fa6b…` |
| `sar_ctrl.v` | `cf02c2bccbc4cf6e1a9269b5ee793248ca5b817ebd73539c85a1e18f99539f9c` | `acea9f25…` |

The die is 200.280 × 40 µm (the reserved box as `area.json` now gives it), 509
components, 75.41 % utilization, 78 tap cells at the 15 µm pitch, with 0 route,
antenna and deck DRC violations and `klt tap-distance` at most 7.04 µm
(n-well) / 7.01 µm (p-substrate). Records:
[P&R](../../../design/sar-logic/flow/sar_ctrl/records/20261231-003504-19b7a87c.mcu7t5v0.pnr.md),
[LVS](../../lvs/sar_ctrl/records/20261231-003555-19b7a87c.md) (`match`, 1988
devices / 998 nets / 73 pins), STA
([nominal](../../../design/sar-logic/flow/sar_ctrl/records/20261231-003613-19b7a87c.mcu7t5v0.sta_postroute.md),
[five corners](../../../design/sar-logic/flow/sar_ctrl/records/20261231-003620-19b7a87c.mcu7t5v0.sta_postroute_multicorner.md),
[SPEF](../../../design/sar-logic/flow/sar_ctrl/records/20261231-003632-19b7a87c.mcu7t5v0.sta_postroute_spef.md)).

[`DR-0055`](../../../spec/decision-records/DR-0055-sar-ctrl-ships-tap-pitch-reroute.md)
(proposed) fixed the previous route C by hash. Those hashes no longer ship;
its 15 µm tap-pitch choice stands. **The sections below that describe route C
(`7c1e260f`) or earlier routes are history**, except the live SPEF-timing claim,
which has been re-taken on this rebuild.

## Previous geometry: re-routed for latch-up (issue #1305, 2026-12-08)

Route C was the **15 µm tap-pitch re-route**, minted by
Spot `repo-script` job `rs-20261208T210336Z-7c1e260f-s00` on the heavy
image (klt 0.9.0 at `5dbbad05ff42`, OpenROAD `26Q4-1310-g98c6045c72`, KLayout
0.30.13, open_pdks `f6eeac7`), through
[`design/sar-logic/flow/fleet/run_flows.py`](../../../design/sar-logic/flow/fleet/run_flows.py)
on `flows-1305.json`:

| file | sha256 | replaces |
|---|---|---|
| `sar_ctrl.def` | `7887ab644bcac4ebe81d544ca7831f64d0e510ee7e98fb0603bd5d9adb73c772` | `96c8e30a…` |
| `sar_ctrl.gds` | `6463fa6be608980981e6d4a0ca1391106f0022d0bea36a9f0d7e26a59d6bc168` | `b2617195…` |
| `sar_ctrl.v` | `acea9f2576b55347b5ab9b2941961a2fd5e391f99c6c095979fccbf70bcd63fa` | `6d32ab0e…` |

What changed is one request field. The P&R request now sets
`power.tapcell.distance_um` to **15 µm**, DRM DF.13 / DF.14's 5 V / 6 V reach
on this library (every 5 V device carries the `Dualgate` marker); before it
took klt's built-in pitch, ORFS's 100 µm, and placed 6 `filltie` cells on a
die where no diffusion may sit more than 15 µm from a tap. The re-route
places 78, at 71.26 % utilization (from 67.34 %) in the same
199.985 × 40 µm box, with 0 route and 0 antenna violations. The job table in
[`sim/requalification-596-sar-logic.md`](../../../sim/requalification-596-sar-logic.md)
(issue #1305 section) reports the same three hashes from two jobs on the heavy
image; only the kept job's receipt is committed.

On this GDS, `klt drc --deck gf180mcu` (deck `sha256:cf44de63…`, klt 0.9.0)
is **clean, 0 violations**: `comp.tap_distance.nwell.mv.1` 0 and
`comp.tap_distance.psub.mv.1` 0, where the macro this replaces carried 365
(183 + 182). The deck checked the routing as well: the tarball now ships the
KLayout layer map, so the merge put every routing layer where the deck
looks (#754's job carried none, and its GDS had its metal on KLayout's
default layer numbers). The P&R driver also measures the DRM limit at every
point with `klt tap-distance` on the same GDS: n-well max **7.04 µm**, p-
substrate max **7.01 µm** against 15. (A control run of the same two commands
on the superseded GDS `b2617195`, klt 0.9.0 on the dispatch host and not a
committed report, measured 49.5 µm on both and failed both.) Record:
[`20261208-210523-7c1e260f.mcu7t5v0.pnr.md`](../../../design/sar-logic/flow/sar_ctrl/records/20261208-210523-7c1e260f.mcu7t5v0.pnr.md).

What the re-route forces was re-taken on it, each a dated record: LVS
[`layout/lvs/sar_ctrl/records/20261208-210607-7c1e260f.md`](../../lvs/sar_ctrl/records/20261208-210607-7c1e260f.md)
(`match`), the no-SPEF STA at five corners
([`…210627…`](../../../design/sar-logic/flow/sar_ctrl/records/20261208-210627-7c1e260f.mcu7t5v0.sta_postroute.md),
[`…210631…`](../../../design/sar-logic/flow/sar_ctrl/records/20261208-210631-7c1e260f.mcu7t5v0.sta_postroute_multicorner.md)),
the SPEF receipt below, the no-net proof, the SDFs and their gate-level
replay, and `klt erc`. **Every hash, count and claim further down this page
that names `96c8e30a…`, `b2617195…`, `6d32ab0e…`, 1852 devices or 208
violations describes the superseded 100 µm macro**; where a passage states
the live claim it has been re-taken, and the history it replaced stays as
dated prose.

## Which route ships (DR-0055, issue #1304)

**Until the #328 rebuild the shipped macro was route C below**, the
`7c1e260f` re-route. It is a **fixed artifact**, fixed by
[`DR-0055`](../../../spec/decision-records/DR-0055-sar-ctrl-ships-tap-pitch-reroute.md),
and it is the output of `pnr_sar_ctrl.py`, with the request as committed, in
the kept #1305 job on the heavy image. The committed bytes came from that job,
so no independent reproduction is claimed: the second job the record reports
has no committed receipt.

The files now in this directory are the #328 rebuild
([P&R record](../../../design/sar-logic/flow/sar_ctrl/records/20261231-003504-19b7a87c.mcu7t5v0.pnr.md)).
It is on this branch for review; its acceptance is open (DR-0060, DR-0056
section 6). Committed sha256:

| file | sha256 |
|---|---|
| `sar_ctrl.def` | `fbaef97b790b9d862ee949b055300ba31c2be6a620fe30ecfdcec6714aa94a3d` |
| `sar_ctrl.gds` | `5db702c38e109347947c7bcd821244497ba39eb9a74580c534715a3e3bafb356` |
| `sar_ctrl.v` | `cf02c2bccbc4cf6e1a9269b5ee793248ca5b817ebd73539c85a1e18f99539f9c` |

The comparison below is history: three routes of one earlier synthesized
netlist (`sha256:69d5e68d…`) and one seed (1). Of the three, only C was
committed.

| | A — `0a0ab20b` (2026-10-15) | B — `4fb91900` (#754, 2026-12-08) | C — `7c1e260f` (#1305, 2026-12-08) |
|---|---|---|---|
| P&R record | [`20261015-221946-0a0ab20b`](../../../design/sar-logic/flow/sar_ctrl/records/20261015-221946-0a0ab20b.mcu7t5v0.pnr.md) | [`20261208-195221-4fb91900`](../../../design/sar-logic/flow/sar_ctrl/records/20261208-195221-4fb91900.mcu7t5v0.pnr.md) | [`20261208-210523-7c1e260f`](../../../design/sar-logic/flow/sar_ctrl/records/20261208-210523-7c1e260f.mcu7t5v0.pnr.md) |
| request | 100 µm tap pitch, 199.210 × 40 µm box | 100 µm tap pitch, 199.985 × 40 µm box | **15 µm tap pitch**, 199.985 × 40 µm box |
| open_pdks / OpenROAD / klt | `c6d73a3` / `26Q3-1510-g6cb3f2b704` / 0.7.1 | `f6eeac7` / `26Q4-1310-g98c6045c72` / 0.9.0 | the same image as B |
| `sar_ctrl.def` | `96c8e30acde436cbcbf6f700f057f3eba68983b16acce69611ccc970cd87e53f` | `2bcf9d6ec4c0205fcdc95cad30f82870d204d47a78f0542a9a39befb14691859` | `7887ab644bcac4ebe81d544ca7831f64d0e510ee7e98fb0603bd5d9adb73c772` |
| `sar_ctrl.gds` | `b261719520ff0c769bd76c0851718ee4269e2ca27834dd263d4b0ebed205081a` | `e225bf81786d0e259c467819de3c070c32c29ce1652146a90c7d69f0a01299e4` | `6463fa6be608980981e6d4a0ca1391106f0022d0bea36a9f0d7e26a59d6bc168` |
| `sar_ctrl.v` | `6d32ab0ed1cd1ccb4b1d2c953060afbe3e5947bf634398661c2a04423023304b` | `e2fa406da2bf5c3d1e888dc9281bcf75b558717ed5b583eb790c26057f9d2016` | `acea9f2576b55347b5ab9b2941961a2fd5e391f99c6c095979fccbf70bcd63fa` |
| `klt drc --deck gf180mcu` (klt 0.9.0 deck) | 365 | 391 | **0** |
| status | **superseded**: in the tree until PR #1308 (`6772bace`) | **never committed, not adopted** | **superseded** by the #328 rebuild (historical) |

Hash sources: A and B are `routed_trio_sha256` in the #754 job's
[`fleet.json`](../../../design/sar-logic/flow/sar_ctrl/reports/rs-20261208T194806Z-4fb91900-s00.fleet.json);
C is `routed_trio_sha256.regenerated` in the #1305 job's
[`fleet.json`](../../../design/sar-logic/flow/sar_ctrl/reports/rs-20261208T210336Z-7c1e260f-s00.fleet.json)
and the table above.

**Why neither A nor B ships.** Both were routed at klt's built-in 100 µm tap
pitch against DRM DF.13 / DF.14's 15 µm reach, and both fail latch-up on the
deck that evaluates those rules (#1305). B reproduced across two jobs, but
adopting it would have re-taken nine records onto a macro with 391 markers.
The issue #1304 choice — adopt B, or pin A as a fixed artifact — was made
moot by the #1305 re-route, which shipped until the #328 rebuild. The full
comparison of the three routes is in `DR-0055`.

What this means for the rest of this page: every hash, count and claim below
that names `96c8e30a…`, `b2617195…` or `6d32ab0e…` describes route A, and
each such record was superseded on C by PR #1308. B was never the shipped
signoff reference.

`pnr_sar_ctrl.py` writes `sar_ctrl.{def,gds,v}` in place. A run that does
not re-mint the same bytes replaces the shipped files, and
`git checkout -- layout/adc-top/sar_ctrl/sar_ctrl.def
layout/adc-top/sar_ctrl/sar_ctrl.gds layout/adc-top/sar_ctrl/sar_ctrl.v`
restores them (the README is left alone). Nothing in the driver refuses the
overwrite.

## What is and is not claimed

**Verified, by a committed record** (the driver script's own evidence
record under
[`design/sar-logic/flow/sar_ctrl/records/`](../../../design/sar-logic/flow/sar_ctrl/records/),
named `<rid>.mcu7t5v0.pnr.md`):

* the routed macro **fits** the reserved SAR-logic footprint
  `layout/adc-top/gen_adc_top.py` carves out and rings, at zero floorplan
  margin — `target_stage: "route"` reached `status: "ok"` inside an
  EXPLICIT floorplan sized to exactly that footprint's current
  ring-exclusive core box (see `../README.md`'s "Area, as drawn" section,
  issue #274 update, for why that box is 199.21 × 40.0 µm and not the
  7,624 µm²-derived box the issue that filed this work originally cited);
* `route_drc_violation_count: 0` and `antenna_violation_count: 0`
  (OpenROAD's own TritonRoute/antenna checks);
* `klt drc --deck gf180mcu` against the merged GDS in this directory (klt
  0.9.0, deck `sha256:cf44de63…`, heavy image): **clean, 0 violations**
  (issue #1305; record
  [`20261208-210523-7c1e260f…`](../../../design/sar-logic/flow/sar_ctrl/records/20261208-210523-7c1e260f.mcu7t5v0.pnr.md)).
  Both latch-up rules, `comp.tap_distance.nwell.mv.1` and
  `comp.tap_distance.psub.mv.1`, read 0 on a stream where the deck checked
  them, and the P&R driver now exits 1 unless they do. The deck's coverage
  on this stream, as its own report declares it: 64 rules checked over 16
  drawn layers, 62 rules inapplicable, 210 foundry rules unmodeled and
  19 DRM chapters in scope; 6 drawn layers carry no rule (text and
  annotation datatypes). That is a curated starter deck, not the foundry's,
  and a clean run of it is not a foundry signoff. History: under klt
  0.7.1's deck this macro read **208 violations** (`nplus.space.pcomp.1` and
  `pplus.enclosing.comp.1` on the PDK `endcap`/`filltie`/`fill` cells, which
  issue #520 classified as a deck over-approximation,
  [`20261015-230646-1dbc6282.mcu7t5v0.cell_drc.md`](../../../design/sar-logic/flow/sar_ctrl/records/20261015-230646-1dbc6282.mcu7t5v0.cell_drc.md)),
  and under klt 0.9.0's deck the 100 µm-tap macro read **365**, every one a
  latch-up marker (#1305). The same curated deck `layout/drc/run_drc.py`
  exercises over every other cell in this directory is run directly against
  this macro's GDS rather than folded into that runner's own
  `cells/cells.json` manifest (that manifest is sha256-pinned,
  hand-authored-expected-violation-count infrastructure built around the
  full-custom analog cells; wedging a P&R-generated macro into it is a
  bigger, separable piece of work);
* **Supply connectivity (issue #485, re-taken at #1305).** The PDN is Metal1
  `followpins` plus one VDD and one VSS vertical Metal4 strap (x = 20 um and
  160 um), each joined to the row rails by `pdngen`'s Metal1-Metal4 via
  stack. The transistor-level LVS runner
  [`layout/lvs/run_sar_ctrl_lvs.py`](../../lvs/run_sar_ctrl_lvs.py) compares
  this GDS to a golden built from the unmodified `sar_ctrl.v` and the PDK
  circuits and reports `match` (1846 devices, 961 nets, one `VDD` and one
  `VSS` pin net), with the gate-level `power_connectivity` also `match`. A
  geometry-edited copy with the Metal4 straps deleted is `mismatch` in both
  modes. The dated record is under
  [`layout/lvs/sar_ctrl/records/`](../../lvs/sar_ctrl/records/) (latest
  `20261208-210607-7c1e260f`; the earlier `20261009-*` record is the
  pre-repair `mismatch`).
  No netlist hand-short is involved.

**Not verified, and not claimable here:**

* **Signoff LVS.** The macro-level compare above is a match against a
  golden derived from the macro's own routed netlist; it is cited in
  `signoff/gf180-sar-adc.manifest.json` as `4.digital` and as the LVS part
  of `11.digital` (since #559; re-pinned at #1305 to the record above), and
  the analog block's LVS is not substituted. Whether the single
  transistor-level `VSS` net is carried by metal or only by the
  substrate is not isolated (klayout-tools#2971).
* **Timing closure, by the P&R run itself.** `constraints.clock_period_ns`
  in the request this macro was routed against (62.5 ns / 16 MHz,
  `spec/timing-budget-memo.md`'s DR-0008/DR-0003 nominal SAR clock) is
  present only because `klt place-and-route` requires *a* clock once past
  the floorplan stage. It is deliberately generous, not a signoff target,
  and the P&R record makes no timing claim. Timing for this routed macro
  is the subject of a separate record, described below.
* **Composition into `adc_top.gds`/`adc_block.gds`.** This macro is a
  standalone artifact, physically separate from the analog block's own
  top-cell GDS. Merging the two (`klt place-and-route`'s own
  `request.macros` hard-macro-placement field, or an equivalent top-level
  GDS assembly step) is not this issue's scope.

## Timing of the routed macro (separate, later record)

> **Stale geometry (issue #485).** The September no-SPEF record
> (`20260915-093934-7ab8971`) and the 2026-10-09 SPEF audit
> (`20261009-131918-bf22e71c`, DEF `1d88b614...`, GDS `89b045a1...`) describe
> the PRE-repair `sar_ctrl.def`/`.gds` (no Metal4 straps). The supply repair
> regenerated those artifacts. The 2026-11-04 SPEF audits record DEF
> `96c8e30a...` and GDS `b2617195...`, the same hashes as the repaired files
> (Metal4 repair commit `a90cb5ba`), so they time the repaired geometry.
> The #1305 re-route (issue #1305) regenerated them once more; its SPEF
> receipt records DEF `7887ab64...` and GDS `6463fa6b...`, the files in this
> directory, and supersedes both November receipts.

DR-0023 follow-on (c) (issue #275) has since timed this macro's committed
routed DEF. The dated record of that run is
[`design/sar-logic/flow/sar_ctrl/records/20260915-093934-7ab8971.mcu7t5v0.sta_postroute.md`](../../../design/sar-logic/flow/sar_ctrl/records/20260915-093934-7ab8971.mcu7t5v0.sta_postroute.md).
It supersedes the pre-route, placement-estimate record
`20260914-235615-7022eab.mcu7t5v0.sta.md`. The record measured the
following:

* `klt sta` (klt 0.4.0) ran against the one fixed `sar_ctrl.def` in this
  directory, which was not re-placed per corner. The constraint was
  `create_clock -period 62.5000` on `clk`, the DR-0003 16 MHz clock.
* It covered five `gf180mcu_fd_sc_mcu7t5v0` library corners: the three
  DR-0023 names (`tt_025C_3v30`, `ss_125C_3v00`, `ff_n40C_3v60`) plus
  `ss_n40C_3v00` and `ff_125C_3v60`.
* Setup and hold **PASS** at all five corners. Worst setup slack is
  +56.3650 ns (`ss_125C_3v00`) and worst hold slack is +0.6512 ns
  (`ff_n40C_3v60`).

The record discloses these limits. The first no longer applies to this macro's
cited evidence (see "Bounded claim" below); the second still does:

* **No extracted SPEF.** That record's slack includes no wire parasitics at
  all, only Liberty pin capacitance. The record itself says OpenSTA
  "estimated RC from the DEF geometry", but the `klt sta` script it ran has
  no RC-estimation step. Issue #481's record (below) corrects this and shows
  a same-toolchain re-run reproduces the record exactly. The record judges
  that the margins are wide enough that missing parasitics are unlikely to
  flip the verdict, but states that this is a judgment, not a proof. Lifted
  for this macro by the SPEF receipts below (issue #1028): wire capacitance
  from an extracted SPEF is now annotated at all five corners.
* **Ideal clock.** The clock is an ideal SDC clock, not a propagated one.
  `klt sta` has no propagated-clock mode (klayout-tools#2739, open).
  `fmax_mhz` is OpenSTA's extrapolation, not a bisected value.

Issue #481 attempted to close the SPEF limit. The attempt is recorded at
[`design/sar-logic/flow/sar_ctrl/records/20261009-131918-bf22e71c.mcu7t5v0.sta_postroute_spef.md`](../../../design/sar-logic/flow/sar_ctrl/records/20261009-131918-bf22e71c.mcu7t5v0.sta_postroute_spef.md)
(`sta_sar_ctrl_postroute.py --spef`). It extracted a SPEF from this
directory's GDS with `klt extract` and ran `klt sta` with it at the same five
corners. The annotation gate **rejected every corner**, so the "No extracted
SPEF" limit still stands, and that record does not supersede the one above.
The reason is a known extractor gap (klayout-tools#2880). Eleven timed nets
have a top-level pin whose name differs from the net (`c0`..`c9` on
`c0_r`..`c9_r`, and `drdy` on `ph[15]`). OpenSTA drops all of their
parasitics, and the floating outputs of the two CTS dummy loads have none.
That record also gives the partially annotated slack movement, but it is not
a timing result. Its negative controls show the gate rejects a dropped net, a
renamed net, and a SPEF that annotates nothing.

**Retry (issue #486, 2026-10-16): still REJECTED at all five corners.**
Upstream klayout-tools#2880 closed after PR #3512 (SPEF ports named by DEF PIN,
floating duplicate nets skipped), and the `klt` used here
(`0.7.1.dev1440+gbc4f028aafd6`) is 650 commits past that merge. The rerun is
[`design/sar-logic/flow/sar_ctrl/records/20261016-173027-b36376fe.mcu7t5v0.sta_postroute_spef.md`](../../../design/sar-logic/flow/sar_ctrl/records/20261016-173027-b36376fe.mcu7t5v0.sta_postroute_spef.md),
on the current `sar_ctrl.def`/`.gds` (DEF sha256 `96c8e30a...`), so it is not
the stale pre-repair geometry. The alias gap is closed: all 192 design nets are
annotated and `c0`..`c9`/`drdy` are written as `*P c0` with a `c0_r:1` hub. The
strict gate still rejects, because `annotation_complete` is false: 2 drivers
(the CTS dummy-load outputs) have no parasitics, 11 drivers are partially
unannotated, and 2 intra-cell labels (`Z`, `ZN`) draw STA-1650. The gate was
not relaxed, the three negative controls still reject their specific defects,
and the clock is still ideal (klayout-tools#2739 is closed, but the installed
`klt sta` exposes no propagated-clock option, so that mode was not run). The record's
boilerplate that calls the port-name gap "open" predates the fix and is
superseded by this paragraph. The remaining upstream gaps are tracked in
klayout-tools#3662. The "No extracted SPEF" limit above still stands, and
`20260915-093934-7ab8971` remains the cited bounded evidence.

**Second retry (issue #486, 2026-10-16, after klayout-tools#3662 closed):
still REJECTED at all five corners, with a smaller gap.** The `klt` used is
`0.7.1.dev1525+g973b3242904a`, 38 commits past the #3663 merge that closed
#3662. The rerun is
[`design/sar-logic/flow/sar_ctrl/records/20261016-201820-0d4bba91.mcu7t5v0.sta_postroute_spef.md`](../../../design/sar-logic/flow/sar_ctrl/records/20261016-201820-0d4bba91.mcu7t5v0.sta_postroute_spef.md),
on the same `sar_ctrl.def`/`.gds`. All 192 design nets are annotated, there are
no reader warnings, and the `Z`/`ZN` intra-cell label warnings are gone. What
remains is 2 unannotated drivers (`clkload0/Z`, `clkload1/ZN`, the CTS
dummy-load outputs, which have no DEF net), so `annotation_complete` is still
false. The 11 partially unannotated drivers are reported but do not gate. The
gate was not relaxed, the three negative controls still reject their specific
defects, and the clock is still ideal. The remaining gap is tracked in
klayout-tools#3669. The "No extracted SPEF" limit above still stands.

**Third retry (issue #486, 2026-10-16, after klayout-tools#3668/#3669
closed): still REJECTED at all five corners, but the cause is now a gate
question.** The `klt` used is `0.7.1.dev1600+g786dd097e1db`, a throwaway
build of klayout-tools `main` at `786dd097e` (not a release and not a host
install), because the host `klt` (`dev1588`) lacks the #3673 fix. The rerun is
[`design/sar-logic/flow/sar_ctrl/records/20261016-231433-2f9469f7.mcu7t5v0.sta_postroute_spef.md`](../../../design/sar-logic/flow/sar_ctrl/records/20261016-231433-2f9469f7.mcu7t5v0.sta_postroute_spef.md),
on the same `sar_ctrl.def`/`.gds`. klt itself now reports
`annotation_complete: true` with 192/192 nets annotated and the 2 dummy-load
outputs (`clkload0/Z`, `clkload1/ZN`) classed as `floating_driver_count: 2`.
This repository's own gate (`spef_audit.py`, `unannotated_driver_count > 0`)
still counts them and rejects. It was **not** relaxed here: treating
floating-only unannotated drivers as acceptable is a gate change that needs
its own decision. The 11 partially unannotated drivers are the port-alias
flops and do not gate. Negative controls still reject their specific defects,
the clock is still ideal, and the "No extracted SPEF" limit above still
stands.

**Fourth run (issue #486, 2026-11-04, after DR-0040): 5 of 5 corners pass the
annotation gate, as a qualification run only.** DR-0040 lets the gate exempt
an unannotated output only when klt calls it floating *and* an independent
DEF/Verilog/Liberty proof finds it on no net (`clkload0/Z`, `clkload1/ZN`).
The run used `klt 0.8.0` from a throwaway `klayout-tools==0.8.0` environment
against the same `sar_ctrl.def`/`.gds`. Record:
[`design/sar-logic/flow/sar_ctrl/records/20261104-195336-b4950aa2.mcu7t5v0.sta_postroute_spef.md`](../../../design/sar-logic/flow/sar_ctrl/records/20261104-195336-b4950aa2.mcu7t5v0.sta_postroute_spef.md).
Limits that still apply: the working tree was **dirty** at run time (the record
says so), the clock is still ideal, and there is one nominal extraction. The
run timed the repaired geometry (see the stale-geometry note above). It is not timing closure, so
the "No extracted SPEF" limit above stands and `20260915-093934-7ab8971`
remains the cited bounded evidence until a clean-tree re-run is accepted.

**Clean-tree re-run (issue #486, 2026-11-04):** the same `klt 0.8.0` pin, run
from a clean checkout at `9cde5a64`, reproduced the fourth run byte for byte
(identical SPEF sha256 and identical setup/hold at all five corners, 5 of 5
annotation-gate accepts, three negative controls rejecting). Record:
[`design/sar-logic/flow/sar_ctrl/records/20261104-212437-9cde5a64.mcu7t5v0.sta_postroute_spef.md`](../../../design/sar-logic/flow/sar_ctrl/records/20261104-212437-9cde5a64.mcu7t5v0.sta_postroute_spef.md).
This removes only the dirty-tree caveat. The ideal clock, the single nominal
extraction and the missing wire resistance (lumped-star model) still apply, so
this is not timing closure.

**Bounded claim (issue #1028; closes #486 per the operator ruling of
2026-11-26. Re-taken on the #328 rebuild, 2026-12-31).** From the rebuild's
receipt
[`20261231-003632-19b7a87c`](../../../design/sar-logic/flow/sar_ctrl/records/20261231-003632-19b7a87c.mcu7t5v0.sta_postroute_spef.md)
the routed macro's timing is **SPEF-annotated, ideal clock, lumped no-R
extraction, 5 corners met (setup/hold, 0 violators); not propagated-clock or RC
closure.** Earlier receipts
([`20261208-210641-7c1e260f`](../../../design/sar-logic/flow/sar_ctrl/records/20261208-210641-7c1e260f.mcu7t5v0.sta_postroute_spef.md),
[`20261104-195336-b4950aa2`](../../../design/sar-logic/flow/sar_ctrl/records/20261104-195336-b4950aa2.mcu7t5v0.sta_postroute_spef.md),
[`20261104-212437-9cde5a64`](../../../design/sar-logic/flow/sar_ctrl/records/20261104-212437-9cde5a64.mcu7t5v0.sta_postroute_spef.md))
describe superseded geometry. The receipt ran under the pinned `klt 0.8.0` in a
per-flow venv on the heavy fleet, against the no-SPEF baseline minted in the
same job on the same DEF (`20261231-003613-19b7a87c`). SPEF run at the ratified
62.5 ns clock, with the change against the same-toolchain unannotated
reference:

| Corner | Setup slack (ns) | Hold slack (ns) | Setup/hold violators | Setup delta vs. no SPEF (ns) | Hold delta vs. no SPEF (ns) |
|---|---|---|---|---|---|
| `tt_025C_3v30` | +59.1092 | +1.3162 | 0/0 | -0.3699 | +0.0859 |
| `ss_125C_3v00` | +55.6752 | +2.6326 | 0/0 | -0.6898 | +0.1605 |
| `ff_n40C_3v60` | +60.5620 | +0.7493 | 0/0 | -0.2258 | +0.0543 |
| `ss_n40C_3v00` | +57.6580 | +1.8847 | 0/0 | -0.5121 | +0.1233 |
| `ff_125C_3v60` | +59.7952 | +1.0531 | 0/0 | -0.2980 | +0.0746 |

Worst setup slack is +55.6752 ns (`ss_125C_3v00`) and worst hold slack
+0.7493 ns (`ff_n40C_3v60`). Wire capacitance costs 0.23 to 0.69 ns of setup
slack per corner and adds 0.05 to 0.16 ns of hold slack. What the claim does
not cover:

* **Ideal clock**, as above.
* **One nominal extraction, lumped star with no wire resistance** between
  driver and loads. It is evidence about wire capacitance, not RC closure: no
  RC corners, no distributed wire R (klayout-tools#2858).
* **Unconstrained endpoints.** The request sets no I/O delays, as the baseline
  did not: the 67 output ports are unconstrained endpoints and the 3 non-clock
  inputs (`cmp`, `mode`, `start`) are unconstrained startpoints. Only
  register-to-register paths are timed.
* **Geometry:** the #328 receipt records DEF `fbaef97b...` / GDS
  `5db702c3...`, which match `sar_ctrl.def`/`.gds` in this directory.

**AC 2 reconciliation: the aliased timed nets.** #486 AC 2 requires "the
eleven aliased timed nets receive parasitics, audited pin mappings agree". In
the #328 netlist there are ten: `drdy` is now driven by a net of its own name,
so it is no longer an alias of `ph[15]`. The receipt reports **10 partially
unannotated drivers** at every corner, and each net carries its extracted
parasitics.

| Timed net | Port alias | Driver | Timed load | `*D_NET` cap (fF) | Reader wire cap (fF) | Pin the reader flags |
|---|---|---|---|---|---|---|
| `c0_r` | `c0` | `_221_/Q` | `_204_/I0` | 4.002 | 4.00 | `c0` |
| `c1_r` | `c1` | `_222_/Q` | `_205_/I0` | 5.098 | 5.10 | `c1` |
| `c2_r` | `c2` | `_223_/Q` | `_212_/I0` | 6.115 | 6.12 | `c2` |
| `c3_r` | `c3` | `_224_/Q` | `_183_/I0` | 3.828 | 3.83 | `c3` |
| `c4_r` | `c4` | `_225_/Q` | `_188_/I0` | 5.904 | 5.90 | `c4` |
| `c5_r` | `c5` | `_226_/Q` | `_189_/I0` | 4.773 | 4.77 | `c5` |
| `c6_r` | `c6` | `_227_/Q` | `_192_/I0` | 3.973 | 3.97 | `c6` |
| `c7_r` | `c7` | `_228_/Q` | `_193_/I0` | 3.794 | 3.79 | `c7` |
| `c8_r` | `c8` | `_229_/Q` | `_194_/I0` | 4.008 | 4.01 | `c8` |
| `c9_r` | `c9` | `_230_/Q` | `_197_/I0` | 4.092 | 4.09 | `c9` |

Each column answers a different question:

* **Pin mappings agree.** These are the only ten DEF nets whose top-level
  PIN is named differently from the net, the only ten `assign` aliases in
  the routed Verilog, and all are among the eleven nets the October 9 audit
  names as on a timed register path. The
  receipt's SPEF writes `*P <alias>`, `*I <driver>` and `*I <load>` for each,
  and the static audit finds no error.
* **Extracted capacitance.** The `*D_NET` header of each net carries the
  capacitance shown, in the receipt's SPEF. (The November receipts' values
  were another route's.)
* **The reader kept it.** At all five corners of the receipt, 195 of 195
  design nets are named, the reader discards no record (0 warnings) and
  `delay_changed` is true. That is run-wide. Per net, OpenSTA's `report_net`
  gives the wire capacitance shown, equal to the `*D_NET` value.
* **"Partially unannotated" is the port pin, not the net.** For each net the
  reader lists the driver and exactly one pin it holds no parasitic for: the
  DEF top-level pin, which is this macro's output port. The port has no pin
  capacitance of its own. The net's lumped wire capacitance is attached, and
  the timed load hangs on that net. Every output port is an unconstrained
  endpoint, so the flagged pin is on no timed path.

The DR-0040 exemptions are separate: the only unannotated drivers are the three
CTS dummy-load outputs `clkload0/ZN`, `clkload1/ZN` and `clkload2/ZN`, which the
independent DEF/Verilog/Liberty proof puts on no net
([`20261231-005100-4c6f7543.mcu7t5v0.no_net_prover`](../../../design/sar-logic/flow/sar_ctrl/records/20261231-005100-4c6f7543.mcu7t5v0.no_net_prover.md)).

The full listing and the per-net capacitance come from a single-corner reader
probe,
[`20261231-005119-4c6f7543.mcu7t5v0.sar_ctrl.spef_reader_probe_tt.json`](../../../design/sar-logic/flow/sar_ctrl/reports/20261231-005119-4c6f7543.mcu7t5v0.sar_ctrl.spef_reader_probe_tt.json)
(its [`.tcl`](../../../design/sar-logic/flow/sar_ctrl/reports/20261231-005119-4c6f7543.mcu7t5v0.sar_ctrl.spef_reader_probe_tt.tcl)),
produced by `design/sar-logic/flow/spef_reader_probe.py --receipt
20261231-003632-19b7a87c`. It is reader accounting, not a receipt, and no gate
reads it. `sim/tests/test_sta_postroute_spef_record.py` re-derives both tables
above from the committed DEF, Verilog, SPEF, receipt and probe.

Both committed November records were rendered before the record renderer was
fixed. Their summary lines read "every corner is rejected ... exits 1" beside
"5 of 5 corners passed", which is wrong for them: every corner is accepted and
every negative control detected its defect, so the driver's exit logic gives 0,
and each audit JSON records `verdict: ACCEPTED`. Records are append-only, so
they are not re-rendered; re-rendering either audit now prints "exits 0"
(tested).

This is bounded timing evidence, not full digital signoff. LVS and
composition into `adc_top`/`adc_block` (both listed above) are still not
done. The gate-level SPICE functional/timing replay over the PVT grid is a
separate check from STA, and its open items are tracked in
[`design/sar-logic/rtl/README.md`](../../../design/sar-logic/rtl/README.md).
This STA record does not resolve them.
