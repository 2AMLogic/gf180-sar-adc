# Investigation 20261228-issue-1459-moved-measurement-disposition

This is not a `sim/run_corners.py` evidence record and scores no grid of its
own. No simulation was run for it. It is the disposition that #617 asked for
after its 2026-12-28 re-take of the INL / DNL V_DD-network pair moved 58 of
the 83 measurement columns beyond the reporting tolerance: whether that
movement is accepted without attribution or attributed, and on what evidence.
Every number below is read out of the four committed records by the companion
script named here, so an outside reader can re-derive it. It sits in
`investigations/`, next to `records/`, so the append-only `records/` tree is
not edited.

- **Date**: 2026-12-28 (UTC)
- **Issue**: #1459 (follow-up to #617; PR #1454 landed the records this note dispositions)
- **Base commit**: `8dc967b1ea89a9aa144244d404b2638036e3ef36` (`origin/main`), clean tree
- **Companion files** (output committed verbatim): the per-column and per-family tables in [`20261228-issue-1459-moved-columns.txt`](20261228-issue-1459-moved-columns.txt), produced by [`20261228-issue-1459-moved-columns.py`](20261228-issue-1459-moved-columns.py) (the exact command is its first line).
- **Tools**: `sim/tools/corner_table.py` (the shared record reader) and the manifest `sim/adc-inl-dnl/testbench/tb.json` (sha256 `24043c60…`, the same bytes all four records pin).

## Disposition

**Accepted without attribution.** The 58 moved columns are accepted as the
current evidence for the INL / DNL row's V_DD-network pair, and the cause of
their movement is **not attributed**. Between the September baseline and the
2026-12-28 re-take, the **layout, parasitic extractor, ngspice and open_pdks changed together**:
the extracted deck was regenerated over new parasitics extractions between
`800bf53` and `58677e0c` (extraction `20260923-094816-904af96` became
`20261227-181227-015a77f8`), the extractor went from klayout-tools 0.5.0
(`b15edf5e`) to 0.10.0, the engine from ngspice 46 to 47, and the PDK from
open_pdks `c6d73a3` to `f6eeac7`; execution also moved from local to the batch
fleet. Committed comparisons isolate some factors
over part of this (the extracted deck, meaning layout and extractor together,
between two later extractions; the engine alone on the schematic deck; no pair
isolates the PDK, see the leads below), but none splits the
full September → December movement on the extracted deck, so its cause is
unresolved and this note does not run the comparison that would narrow it (see
"Why not attributed here").

The acceptance rests on what the four records themselves show, not on a
cause:

- Every record is **PASS at 27 of 27 corners**, and every one of the **65
  limited measurements is inside its manifest bound at every corner in all
  four records** (0 corners outside, re-read from the records).
- The ratified verdict (< 1 LSB, untrimmed, full PVT) is unchanged in both
  arms. No spec bound, manifest bound or existing record is edited.
- The worst linearity figures shrink: worst \|INL\| 0.517545 →
  0.256979 LSB and worst \|DNL\| 0.681240 → 0.206147 LSB in the ideal arm
  (0.517513 → 0.256954 / 0.681199 → 0.206152 under the network), all at
  `ss_125c_2.97v`, which was the one corner outside the 0.5 LSB stretch target
  in September and is inside it now (1 of 27 → 0 of 27, in both arms).
- Not every column moved toward zero: **36 of the 58 moved columns have a
  larger worst magnitude** in December, in both arms (all 18 `decerr_t*`
  among them). The bounded ones remain inside their limits.
- The 2026-12-28 ideal control reproduces the governing citation
  `20261227-230925-d87a7b2` (deck `0ecb3eec…`, #1433): **0 of 2,241 stored
  measurement cells differ** (pair E below), so the ideal arm's new figures are
  repeatable on the same extraction.

## The two baselines

| arm | September record | 2026-12-28 record | deck sha256 (old → new) | extraction | engine / PDK |
|---|---|---|---|---|---|
| ideal V_DD control | [`20261007-044826-800bf53`](../records/20261007-044826-800bf53.md) | [`20261228-034026-58677e0`](../records/20261228-034026-58677e0.md) (`Supersedes:` the September one) | `5be8dedb…` → `0ecb3eec…` | `20260923-094816-904af96` → `20261227-181227-015a77f8` | ngspice 46 / `c6d73a3` → ngspice 47 / `f6eeac7` |
| V_DD pin network (DR-0036 budget) | [`20261007-044830-800bf53`](../records/20261007-044830-800bf53.md) | [`20261228-031735-58677e0`](../records/20261228-031735-58677e0.md) (`Supersedes:` the September one) | `d60cd458…` → `b8f8ac33…` (the same two base decks through `gen_vdd_variant.py`) | same | same |

September: git `800bf53` on `feature/issue-393`, clean. 2026-12-28: git
`58677e0c` on `feature/issue-617`, clean, run on the batch fleet. (The
September records' provenance line carries an inherited "dirty working tree at
`904af96`" remark about the deck's 2026-09-23 generation, not about the
records, whose own git lines are clean.) All four
carry manifest sha256 `24043c60…`, so the measurement definitions and the
bounds did not change between them. The committed deck on `main` is now
`db6abd10…` (#1458 re-extracted it after these runs), so **neither baseline
measures the layout as currently committed**; a run on today's deck would be a
third layout and is outside this note.

## Tolerance, and the 58 moved columns by family

**Tolerance** (the one #1436 used, `sim/dr0014-sampling/requal_delta.py`): a
column is *moved* when |new − old| > max(0.001, 1 % of the larger magnitude)
at any of the 27 paired corners, in the column's own unit. It is a reporting
threshold, not a spec bound. Every largest move in this table, the "all 83
columns" row included, is taken **among the moved columns only**. A column
inside its tolerance can move further in its own unit: `code_t767` goes 768 →
766 at `tt_125c_2.97v` in both arms, two codes against a 7.68-code tolerance.
Each cell is the corner of that family's largest
absolute move; LSB except `vref_droop_mv` (mV). Script output, "Per family".

| family | ideal: moved | largest \|new − old\| among moved | column | corner | old → new | network: moved | largest \|new − old\| among moved | column | corner | old → new |
|---|---:|---:|---|---|---|---:|---:|---|---|---|
| `inl_t*` | 16 of 18 | 0.450837 | `inl_t768_lsb` | `ss_125c_2.97v` | 0.517545 → 0.0667082 | 16 of 18 | 0.450794 | `inl_t768_lsb` | `ss_125c_2.97v` | 0.517513 → 0.066719 |
| `dnl_*` | 9 of 9 | 0.528343 | `dnl_t767_t768_lsb` | `ss_125c_2.97v` | 0.68124 → 0.152897 | 9 of 9 | 0.528283 | `dnl_t767_t768_lsb` | `ss_125c_2.97v` | 0.681199 → 0.152916 |
| `decerr_t*` | 18 of 18 | 0.3248 | `decerr_t1023_lsb` | `ff_-40c_2.97v` | 11.1549 → 11.4797 | 18 of 18 | 0.3248 | `decerr_t1023_lsb` | `ff_-40c_2.97v` | 11.1549 → 11.4797 |
| `terr_t*` | 14 of 18 | 0.446504 | `terr_t768_lsb` | `ss_125c_2.97v` | 0.0345993 → −0.411905 | 14 of 18 | 0.446482 | `terr_t768_lsb` | `ss_125c_2.97v` | 0.0345831 → −0.411899 |
| `vref_droop_mv` | 1 of 1 | 0.052265 | `vref_droop_mv` | `ff_125c_3.63v` | 0.602 → 0.549735 | 1 of 1 | 0.052231 | `vref_droop_mv` | `ff_125c_3.63v` | 0.602 → 0.549769 |
| `code_t*`, `gain_err_lsb` | 0 of 19 | none | — | — | — | 0 of 19 | none | — | — | — |
| **all 83 columns** | **58 of 83** | 0.528343 | `dnl_t767_t768_lsb` | `ss_125c_2.97v` | 0.68124 → 0.152897 | **58 of 83** | 0.528283 | `dnl_t767_t768_lsb` | `ss_125c_2.97v` | 0.681199 → 0.152916 |

25 linearity terms (16 INL, 9 DNL; `inl_t1_lsb` and `inl_t1023_lsb`, the two
endpoint-fit anchors, stay at 0), 18 `decerr_t*`, 14 `terr_t*` and
`vref_droop_mv` moved, in both arms. The 25 that did not are the 18 `code_t*`
columns, 4 `terr_t*`, `gain_err_lsb` and those 2 anchors. The 18 `terr_t*`
columns carry no manifest limit (14 of them moved); the other 44 moved columns
are bounded and inside their bounds everywhere. The same count, 58 of 83 in
each arm, was reached at curation (`ae165621`) and by #1454; this note
reproduces it from the merged records. The per-column table for every moved
column is in the companion output, and the same per-term figures are in
`sim/requalification-617-vdd-vcm-switching-fullpvt.md`.

Direction, comparing each column's largest magnitude over the 27 corners
(equal at 10 decimal places counts as equal), in both arms:

- **All moved columns**: 36 of 58 are larger in December: `decerr_t*` 18 of 18,
  `terr_t*` 8 of 14, `inl_t*` 6 of 16, `dnl_*` 3 of 9 and `vref_droop_mv`.
  For example, the peak of `decerr_t1023_lsb` grows from 11.1949 to
  11.5181 LSB.
- **The 27 linearity columns**: 16 smaller, 9 larger, 2 equal (the endpoint
  anchors `inl_t1_lsb` and `inl_t1023_lsb`). The 9 larger ones are small in
  magnitude (worst ≤ 0.18 LSB); the largest is `inl_t640_lsb`: 0.151067
  (`ss_-40c_2.97v`) → 0.178637 (`ss_125c_2.97v`) in the ideal arm, +18 %,
  5.6× inside its bound.

## Verdicts and bounds

Script output, "Verdicts and manifest bounds", re-read from the records: 27
corners, verdict `PASS` on every one, 65 limited columns, **0 corners outside
a limit**, in each of the four records. The margin the moved columns keep in
the new records, at the corner of each column's largest magnitude:

| column (bound) | ideal old | ideal new | network old | network new |
|---|---|---|---|---|
| `inl_t768_lsb` (±1 LSB) | +0.517545, 0.4825 from the bound | +0.0667082, 0.9333 | +0.517513, 0.4825 | +0.066719, 0.9333 |
| `inl_t896_lsb` (±1 LSB) | −0.508205, 0.4918 | −0.192506, 0.8075 | −0.508218, 0.4918 | −0.192478, 0.8075 |
| `dnl_t767_t768_lsb` (±1 LSB) | +0.68124, 0.3188 | +0.152897, 0.8471 | +0.681199, 0.3188 | +0.152916, 0.8471 |
| `vref_droop_mv` (≤ 50 mV) | +0.635, 49.37 | +0.675937, 49.32 | +0.635, 49.37 | +0.675962, 49.32 |

This table is a selection. `vref_droop_mv`'s worst value grows (0.635 →
0.676 mV, +6 %) against a 50 mV bound, and it is not the only column that
grows (see "Direction" above): `decerr_t1023_lsb` goes from 11.1949 to
11.5181 LSB against its 45 LSB bound.

## What the committed records show about the cause (leads, not proof)

`20261228-issue-1459-moved-columns.py --lead` runs the same family table over
other pairs of committed `adc-inl-dnl` records. The pairs that exist, each
with the factor(s) that changed between its two records:

| pair (records) | deck | what changed | corners | largest linearity move | columns moved |
|---|---|---|---:|---:|---|
| A. `20261105-065009-758b973` → `20261117-023919-9318a2c` | schematic, plain deck, `881bdef3…` byte-identical | **engine only**: ngspice 46 → 47, PDK `f6eeac7` unchanged | 63 | 0.00021 LSB | 0 of 83 |
| B. `20260923-071835-664c8dc` → `20261122-153841-58fdbe8` | schematic, V_cm network, `a56faec6…` → `b76e7c67…` (3 comment lines differ, `sim/vcm-full-pvt/README.md` pins table) | **engine + PDK**, with execution also moved from local to fleet: `c6d73a3` / ngspice 46 → `f6eeac7` / ngspice 47 | 63 | 0.000241 LSB | 0 of 83 |
| C. `20261007-044826-800bf53` → `20261123-071742-3703e3a` | extracted, plain deck (ideal V_cm, ideal V_DD), `5be8dedb…` → `f7c162d7…` | **layout + extractor + engine + PDK together**, with execution also moved from local to fleet: 20260923 extraction / klt 0.5.0 / `c6d73a3` / 46 → the 2026-11-21 regeneration (`91b296ad`) / klt 0.6.0 / `f6eeac7` / 47 | 27 | 0.503 LSB | 43 of 83 |
| D. `20261123-071742-3703e3a` → `20261227-230925-d87a7b2` | extracted, plain deck, `f7c162d7…` → `0ecb3eec…` | **layout + extractor**: → extraction `20261227-181227-015a77f8`, klt 0.6.0 → 0.10.0; `f6eeac7` / 47 unchanged | 27 | 0.0255 LSB | 54 of 83 |
| E. `20261227-230925-d87a7b2` → `20261228-034026-58677e0` | extracted, plain deck, `0ecb3eec…` byte-identical | **nothing** in deck, engine or PDK (re-run at another commit, another fleet job) | 27 | 0 | 0 of 83 (0 of 2,241 cells differ) |
| F. `20260923-072117-664c8dc` → `20261105-065009-758b973` | schematic, plain deck, `881bdef3…` byte-identical | **PDK**, with execution also moved from local to fleet: `c6d73a3` → `f6eeac7`, ngspice 46 unchanged | 63 | 0.000001 LSB | 0 of 83 |
| G. `20261007-044826-800bf53` → `20261015-000027-74685b3` | extracted, plain deck, `5be8dedb…` byte-identical | **execution only** among deck, engine and PDK: local → fleet, `c6d73a3` / ngspice 46 unchanged | 27 | 0.0000059 LSB | 0 of 83 (921 of 2,241 cells differ) |

C, D and E are one arm across the three steps: `20261007-044826-800bf53` is
byte-identical (`5be8dedb…`) to the governing ideal-V_cm record
`20260923-095400-904af96`, and E's new side is the ideal control this note
dispositiones. Per-step maxima are each step's own largest move at its own
corner; they are not additive.

What these do and do not license:

- **A, B and F** show that on the *schematic* deck none of the 83 columns moves
  beyond the tolerance under an engine change alone (A), an engine, PDK and
  local → fleet execution change together (B), or a PDK and local → fleet
  execution change together (F):
  the linearity terms move by at most 0.00021 LSB (A), 0.000241 LSB (B) and
  0.000001 LSB (F), and the largest move of any column is 0.00135 LSB
  (`decerr_t257_lsb`, a 1.5 LSB value, 0.09 %) in A, 0.0008 mV
  (`vref_droop_mv`) in B and 0.00084 mV (`vref_droop_mv`) in F. A and B are the
  lead `sim/characterization-summary.md` (V_CM row) carries, now checked over
  all 83 columns. B's new side, `20261122-153841-58fdbe8`, was taken on a
  **dirty tree** (`58fdbe8`) and says so; its old side is clean. None of the
  three covers an extracted deck: a PDK or engine effect that needs the
  extracted parasitics would not appear in them.
- **C** is where the linearity movement sits: the September → 2026-11-23 step
  moves the linearity terms by up to 0.503 LSB of the 0.528 LSB total, and in
  that step all four factors, and the execution backend, changed at once. It
  isolates nothing.
- **D** is the one comparison on an extracted deck that holds the engine and
  PDK fixed, over one interval. It is a comparison of two extracted decks, not
  of geometry alone: the extractor moved from klayout-tools 0.6.0 to 0.10.0
  alongside the layout. On identical November GDS, that extractor change alone
  moves ADC_TOP series resistance from 151,455.7632 to 135,546.3109 Ω and
  coupling capacitance from 189.505712 to 60.560354 fF
  ([`20261218-223925-39959be2`](../../../layout/adc-top/parasitics/records/20261218-223925-39959be2.md)),
  so none of D's deltas can be assigned to the geometry. D moves the linearity
  terms by at most 0.0255 LSB, but `decerr_t*` by 0.322 LSB and `vref_droop_mv`
  by 0.0547 mV: the non-linearity movement is not confined to the four-factor
  step. It covers only the last regeneration (2026-11-21 → 2026-12-27), not the
  September → 2026-11 change.
- **E** is repeatability, not attribution (the issue says so).
- **G** is the execution-backend control for the September ideal arm: the
  same deck, engine and PDK, run locally on 2026-10-07 and on the fleet on
  2026-10-15, moves none of the 83 columns beyond the tolerance.
- The **V_DD-network arm has no intermediate record on the extracted deck**:
  only the September and 2026-12-28 pair exists there, so nothing isolates any
  factor for the arm that carries the DR-0036 budget. (A schematic record of
  that arm, `20261117-024356-9318a2c`, has no September counterpart.)

For the full September → December movement the cause remains unresolved. No
pair isolates the engine on an extracted deck (A isolates it on the schematic
deck); no pair isolates the PDK on any deck (B and F both change the execution
backend with it); and no pair isolates the layout from the extractor. Reading A, B and F as "the deck
change did it" would be an inference across decks, which is exactly what
#1459's attribution bar ("a comparison that changes only that factor")
excludes. The leads point there; they do not prove it.

## Why not attributed here

Separating the deck change from the engine and PDK over the full interval needs
a comparison that does not exist: **the September deck `5be8dedb…` (and its
V_DD variant `d60cd458…`) on open_pdks `f6eeac7` / ngspice 47**, at the 27
corners, on the batch fleet. In the ideal arm, the fleet-to-fleet control for
"engine + PDK" is `20261015-000027-74685b3` (the same `5be8dedb…` deck and
manifest on `c6d73a3` / ngspice 46, run on the fleet; pair G), not
`20261007-044826-800bf53`, which ran locally and would add the execution
backend to the comparison. Comparing the run with
`20261123-071742-3703e3a` or `20261228-034026-58677e0` gives the deck change up
to that extraction, which is layout and extractor together. For the network arm
the only committed record on `d60cd458…` is `20261007-044830-800bf53`, which
ran locally, so its "engine + PDK" comparison would also be local → fleet; its
deck-change comparison is with `20261228-031735-58677e0`. That run would separate neither the layout from the
extractor nor the engine from the PDK on the extracted deck. The first split
would need decks from one extractor release over both geometries; the second
would need the old PDK or the old engine on the fleet. Neither was checked to
be available.

It was not run for this note because (1) the September deck governs nothing
now: the committed deck is `db6abd10…` (#1458), so a record minted on
`5be8dedb…` would sit outside the governing chain, and the campaign's preflight
gate exists to stop a run whose deck bytes match no governing record; (2) the
answer changes no verdict: all four records PASS at 27/27, every limited
column is inside its bound, and the worst linearity figures shrink, so the attribution
would inform the margin's provenance, not pass or fail; and (3) #1458 has
since re-extracted the deck, so the margin a split would explain is no longer
the committed margin. If the margin by cause is wanted, that run is the one
to request, and its record must state the extraction
(`20260923-094816-904af96`) and the deck hash.

## Alternatives considered

- **Attribute to the layout from pairs A, B and F.** Rejected: they are
  schematic-deck comparisons, and the issue's bar is a comparison that changes
  only the claimed factor. On the extracted deck no pair changes only the
  layout: D changes the extractor with it, and the network arm has no
  intermediate record at all there. Stating the
  inference as a cause would make the margin's provenance look settled when it
  is not.
- **Run the September deck on `f6eeac7` / 47 now.** Rejected for this issue,
  for the three reasons above; it is a campaign with its own records, not a
  note's side effect.
- **Keep the September figures as the cited evidence and park the new
  records.** Rejected: the September decks are no longer the committed
  testbench deck (their frozen copies remain in
  [`netlist-snapshots/`](../netlist-snapshots/)), the
  2026-12-28 pair is the current evidence for the V_DD-network arm (its ideal
  control reproduces the governing citation cell for cell), and the September
  worst linearity figures are the higher ones (one corner outside the 0.5 LSB
  stretch, which the re-take clears).
- **Leave the movement undispositioned.** Rejected: #617 requires a
  disposition through a follow-up issue or record, and an unattributed
  movement left open invites the next reader to re-run the September deck
  ad hoc.

## What this note does not change

No spec bound, no manifest bound (`24043c60…` in all four records), no
testbench, and no existing record. The ratified INL / DNL verdict is PASS in
both arms before and after. The September records stay as committed; the
2026-12-28 pair stays the current evidence for the V_DD-network arm on
extraction `20261227-181227-015a77f8`, superseding the September pair as its
records already state.
