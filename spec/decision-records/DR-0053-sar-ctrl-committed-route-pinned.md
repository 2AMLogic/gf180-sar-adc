# DR-0053: `sar_ctrl` ships the committed `0a0ab20b` route as a fixed artifact — the reproducible `f6eeac7` re-route is not adopted

- **Status**: proposed — requires operator sign-off
- **Date**: 2026-12-08
- **Decided by**: (pending operator ratification); drafted by Builder agent,
  issue #1304, on the Curator's option-2 recommendation and the Champion's
  approval recorded there
- **Supersedes**: none — first record on which `sar_ctrl` layout ships. It
  does not reopen [DR-0022](DR-0022-layout-pdk-variant-pin.md),
  [DR-0023](DR-0023-digital-interface-device-flavor.md),
  [DR-0044](DR-0044-standard-cell-device-under-f6eeac7.md) or
  [DR-0052](DR-0052-osu-3v3-libraries-and-dr-0023-premise.md): the tooling
  pin, the cell library and the device all stand unchanged.
- **Superseded by**: (none while this record stands)
- **Related**: #1304 (this decision), #754 (the re-qualification that
  surfaced it), #596, #274, #485, #486, #1028, #1305, PR #1306,
  [DR-0003](DR-0003-clocking.md) and [DR-0008](DR-0008-sar-logic-synchronous.md)
  (the 62.5 ns clock both routes meet, informationally),
  [DR-0050](DR-0050-decode-bank-tgate-pmos-shared-sd-fold.md) (the reserved
  footprint change below), `sim/requalification-596-sar-logic.md` §
  "Re-qualified on the heavy fleet (issue #754)"

## Context

`layout/adc-top/sar_ctrl/sar_ctrl.{def,gds,v}` is the routed `sar_ctrl` macro
every downstream citation reads, and they read it **by hash**: the
SPEF-annotated STA records, the SDF replays, the LVS and no-net records, the
`klt erc` supply report and signoff items 2, 3, 4, 5, 7 and 11 (digital, in
`signoff/freshness.json`) all pin the committed bytes. It was routed by the
`0a0ab20b` run under open_pdks `c6d73a3`
([`20261015-221946-0a0ab20b.mcu7t5v0.pnr`](../../design/sar-logic/flow/sar_ctrl/records/20261015-221946-0a0ab20b.mcu7t5v0.pnr.md))
and has been byte-unchanged since `a90cb5ba`, the #485 Metal4 supply repair.

Issue #754 re-qualified the flow under the pinned `f6eeac7`
([`20261208-195221-4fb91900.mcu7t5v0.pnr`](../../design/sar-logic/flow/sar_ctrl/records/20261208-195221-4fb91900.mcu7t5v0.pnr.md),
Spot job `rs-20261208T194806Z-4fb91900-s00`). Same synthesized netlist
(`sha256:69d5e68d…`), same seed (1), request documents that differ only in the
floorplan box — and a different macro. `pnr_sar_ctrl.py` writes the trio in
place, so **the shipped macro is not reproducible from the flow as
committed** (current tools *and* the current `area.json` box together): the
documented reproduce command replaces it. #754 kept the committed files and
filed the choice here. This record does **not** attribute the divergence to
the toolchain: the request diff moved a design input (the floorplan box) at
the same time as the tools, and no run here separates the two (see
"Alternatives considered", third bullet).

| file | committed — **ships** (since `a90cb5ba`) | regenerated (`4fb91900`) — not in git |
|---|---|---|
| `sar_ctrl.def` | `96c8e30acde436cbcbf6f700f057f3eba68983b16acce69611ccc970cd87e53f` | `2bcf9d6ec4c0205fcdc95cad30f82870d204d47a78f0542a9a39befb14691859` |
| `sar_ctrl.gds` | `b261719520ff0c769bd76c0851718ee4269e2ca27834dd263d4b0ebed205081a` | `e225bf81786d0e259c467819de3c070c32c29ce1652146a90c7d69f0a01299e4` |
| `sar_ctrl.v` | `6d32ab0ed1cd1ccb4b1d2c953060afbe3e5947bf634398661c2a04423023304b` | `e2fa406da2bf5c3d1e888dc9281bcf75b558717ed5b583eb790c26057f9d2016` |

Both columns: `routed_trio_sha256` in
[`rs-20261208T194806Z-4fb91900-s00.fleet.json`](../../design/sar-logic/flow/sar_ctrl/reports/rs-20261208T194806Z-4fb91900-s00.fleet.json).
Per `sim/requalification-596-sar-logic.md`, a second job on another instance
type (`m6i.4xlarge`) produced the same three regenerated hashes; only the
`m7i.4xlarge` job's `fleet.json` is committed.

**Confounds — the bytes did not move for one reason.** From the two P&R
responses; no digit is attributed to the PDK alone.

| | committed run (`0a0ab20b`) | regenerated (`4fb91900`) | kind |
|---|---|---|---|
| OpenROAD | `26Q3-1510-g6cb3f2b704` | `26Q4-1310-g98c6045c72` | tool |
| `klt` | `0.7.1.dev531+g99d95a0da59e` | `0.9.0` (`5dbbad05ff42`) | tool |
| open_pdks | `c6d73a3` | `f6eeac7` | PDK re-pin |
| floorplan box (`area.json` `sar_logic_reserved`) | 199.210 × 40 µm; ringed footprint 8646.028 µm² (= (199.210 + 2.8) × 42.8, `GUARD_RING_W` = 1400 dbu in `gen_adc_top.py`); box alone 7968.4 µm² | 199.985 × 40 µm; ringed footprint 8679.198 µm² (`91b296ad`); box alone 7999.4 µm² | design input |
| die / core (µm²); utilization | 7968.4 / 7792.96; 67.7183 % | 7999.4 / 7836.86; 67.3389 % | |
| wirelength | 7285 µm | 6880 µm | |
| components / fillers | 460 / 246 | 455 / 241 | |
| route DRC / antenna | 0 / 0 | 0 / 0 | |
| nominal slack / Fmax | 59.3335 ns / 315.801 MHz | 59.4046 ns / 323.064 MHz | informational |
| 15-corner worst setup / hold | 41.0121 / 0.51978 ns | 41.2714 / 0.49746 ns | informational |
| estimated power | 0.3018 mW | 0.2793 mW | engine-default activity |
| `klt drc --deck gf180mcu` | 208 (0.7.1 deck `9babf6fd…`) | 391 (0.9.0 deck `cf44de63…`) | different decks |

Both runs match on a 188 logical-cell count (460 − 246 − 26 and 455 − 241 − 26:
components minus fillers, 6 tapcells and 20 endcaps; the committed Verilog
carries 188 instances). This is a **count match only**: the regenerated
`.v` is not in git, so the cell mix of the two routes was not compared. The `tt_025C_3v30`
Liberty the request reads is byte-identical across the re-pin
(`sha256:f9dee07c…` in both responses); the LEF / tech-LEF side was not
compared file by file. The committed GDS under the 0.9.0 deck gives 365, so the
re-route neither introduced nor cleared the `comp.tap_distance.*.mv.1` family
(#1305).

## Decision

1. **The shipped `sar_ctrl` layout is the committed trio** — DEF `96c8e30a…`,
   GDS `b2617195…`, Verilog `6d32ab0e…`: the `0a0ab20b` route with the #485
   Metal4 straps. It is a **fixed artifact**. Every record bound to those
   hashes stands; nothing is re-taken.
2. **The regenerated trio is not adopted.** Its record supersedes
   `20261015-221946-0a0ab20b` as the **flow's** qualification under
   `f6eeac7`; it does not re-mint the macro. The flow is qualified, the
   artifact is pinned — two statements, kept apart on purpose.
3. **`pnr_sar_ctrl.py` is no longer a reproduction of the shipped macro.**
   Under the current image and the current `area.json` box it routes a different layout and writes it over the
   committed files in place. `layout/adc-top/sar_ctrl/README.md` says so, with
   both hash columns, so a reader can tell the two routes apart.
4. **No ratified spec line, bound, margin or budget changes.** The DR-0003
   period is met by both routes at all 15 P&R-sweep corners (informational,
   no SDC claim); the DRC, LVS and STA verdicts on the shipped GDS are
   untouched.

## Alternatives considered

- **Adopt the regenerated trio and re-take what the GDS hash binds** (the
  issue's option 1) — not chosen. It voids the ERC, LVS, SPEF-annotated STA,
  SDF and signoff records for a route that differs in wirelength (−5.6 %) and
  placement only: the same 188 logical-cell count (the cell mix is not
  compared, see Context), same 0 / 0 route and antenna count, same
  library. The re-take buys no claim the spec makes. It stays the honest path
  **if the macro is re-timed or re-placed for another reason** — then adopt a
  re-route and re-take in the same change.
- **Pin the old toolchain to make the committed bytes reproducible** — not
  chosen. It reverses the `f6eeac7` re-pin the evidence base was re-qualified
  under, and is not shown to suffice: the committed run was taken in a dirty
  tree (its record says so) and nothing here re-ran the old tools.
- **Re-run under the current tools at the old 199.210 µm box to recover the
  committed bytes** — not chosen, and **untried**. This is the frozen-input
  test that would separate toolchain from design input. The sibling record
  `sky130-modexp` 0009 §1–2 ran it across the same `c6d73a3` → `f6eeac7`
  re-pin: it reproduced its committed DEF byte-identically with inputs frozen
  and pinned its non-reproducing leg on a changed input, not the tools. This
  record diverges from that precedent only in not spending a fleet run on the
  test; the consequence is that the cause of the divergence here stays
  **unknown** (box, tools, or both), which is why Decision 3 and the README say
  "the flow as committed". Nothing in the decision depends on the answer: the
  committed trio ships either way.
- **Leave the README as it was** — not chosen. It told a reader that
  `pnr_sar_ctrl.py` reproduces this directory's files; that is now false, and
  following it destroys the shipped artifact in the working tree.

## Consequences

- What stays valid on the shipped GDS: the `klt erc` supply report
  (`layout/erc/sar_ctrl/reports/20261017-193247-9869b69`), the LVS record
  `20261208-195154-4fb91900` (taken under `f6eeac7` / klt 0.9.0 on this GDS),
  the SPEF-annotated STA receipts `20261104-195336-b4950aa2` and
  `20261104-212437-9cde5a64`, the SDF replays `20261121-074733-ccac27a2` and
  `20261123-084121-ef8cc306`, the baseline STA `20261208-195212-4fb91900` and
  the signoff pins above. `signoff/`'s `11.digital` P&R citation stays on the
  `0a0ab20b` response, the run that produced the stream.
- **Hash erratum.** `sim/requalification-596-sar-logic.md` (line 826, the
  committed-`sar_ctrl.v` row of the #754 table) carries a 61-character
  hash, `6d32ab0ed1ccb4b1d2c953060afbe3e5947bf634398661c2a04423023304b`, which is not a SHA-256. The correct
  value is `6d32ab0ed1cd1ccb4b1d2c953060afbe3e5947bf634398661c2a04423023304b` (the table above;
  `sha256sum layout/adc-top/sar_ctrl/sar_ctrl.v`). That record is
  append-only, so an erratum is appended to it rather than the row edited.
- **Bad consequence, stated plainly: the shipped macro is not reproducible
  from the flow as committed** (cause unseparated, see Context). Its provenance is a record minted in a dirty
  tree under tools no longer installed, plus the committed bytes. The only
  P&R record under `f6eeac7` describes a layout this repository does not ship.
- **Bad consequence: a documented hazard.** Anyone running the reproduce
  command on the heavy image gets the regenerated trio in place of the shipped
  one; `git checkout -- layout/adc-top/sar_ctrl/` restores it. No guard in
  `pnr_sar_ctrl.py` refuses the overwrite; that is a follow-on, not part of
  this record.
- The committed die (199.210 × 40.0 µm) sits inside today's reserved core box
  (199.985 × 40.0 µm) with 0.775 µm to spare in x — arithmetic on the two
  request documents, not a new placement check. The tap-distance DRC family
  (#1305) is on both layouts.

## Spec lines affected

- `README.md#target-specification` — **none**. No row is added, changed,
  relaxed or removed; this record fixes which physical implementation of the
  DR-0023 library choice ships, not a target.
- `layout/adc-top/sar_ctrl/README.md` — "Which route ships" section — **new**:
  names the committed trio as shipped with both hash columns, and states that
  the reproduce command re-mints a different layout in place.
