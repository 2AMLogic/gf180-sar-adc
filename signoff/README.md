# `signoff/` — this block's gap to T1, graded rather than hand-read

**This directory is the verdict of record for "how far is this block from
T1?"** The answer is not prose here; it is
[`gf180-sar-adc.manifest.json`](gf180-sar-adc.manifest.json) graded by `klt
signoff --manifest`, with the grader's own output committed under
[`reports/`](reports/) and re-derived by CI on every pull request.

Current verdict — record <!-- signoff:current-record -->
[`20261229-204950-99b08d72`](records/20261229-204950-99b08d72.md):

```
block: gf180-sar-adc  kind: mixed-signal
tier: none
T1: 20/22 items met, 1 not applicable
```

| # | T1 item | analog | digital |
|---|---|---|---|
| 1 | Design sources | **met** [^item1] | **met** [^item1] |
| 2 | Layout | **met** [^item2] | **met** [^item2] |
| 3 | DRC clean | **met** [^drcanalog] | **met** [^drcdig] |
| 4 | LVS clean | **met** | **met** [^lvsdig] |
| 5 | Full corner verification vs a ratified spec | `no_evidence` | **met** [^item5dig] |
| 6 | Statistical claims carry Monte Carlo evidence | **met** | **`not_applicable`** [^item6] |
| 7 | Post-layout verification | **met** [^item7] | **met** [^item7dig] |
| 8 | Characterization report | **met** [^item8] | **met** [^item8] |
| 9 | Testbenches shipped | **met** [^item9] | **met** [^item9] |
| 10 | Repo hygiene | **met** [^item10] | **met** [^item10] |
| 11 | Power delivery (structural) | **met** [^erc] | **met** [^ercdig] |

[^erc]: **`met` as of issue #356 — and read the limits before reading the
    tick.** Item 11 is the one *compound* T1 item: its citation is a list
    (the `klt erc` supply run plus the LVS report item 4 already cites),
    which `run_signoff.py`'s `manifest_citations()` understands
    (`_manifest_citation_part()`, #347). The cited run says `vdd` and `vss`
    each resolve to exactly one electrical island — zero
    `erc.unconnected_net`, zero `erc.supply_short` — **and** that all 25 of
    this block's `Nwell` islands carry a tap that reaches `vdd`, and, since
    issue #1327, that each of the six asserted substrate regions — both
    guard rings and the diffusion extent of the four sub-blocks that draw a
    substrate-tie strip — holds a `Pplus`-marked tap outside every `Nwell`
    that reaches `vss`: zero
    `erc.missing_tie`, from rules that were *checked* rather than skipped
    (`erc_coverage.checked` carries `erc.missing_tie:["nwell_tap"]`,
    `erc.missing_tie:["substrate_tie"]` and
    `erc.supply_short.substrate`, with an empty `inapplicable` list; the run
    uses `--deck gf180mcu`, without which the substrate-path short is
    inapplicable. `layout/erc/cases.json` asserts all of this by name). This row read
    `supply_spec_incomplete` until #356 because the supply spec declared no
    `ties[]` — `ADC_BLOCK` drew no implant layers, so the real gf180mcu tap
    boolean `COMP ∩ Nplus` had nothing to intersect, and #340 measured the
    underlying fact directly and found **zero n-well taps in 25 wells** with
    both substrate-tie rings strapped to nothing. #356 fixed the layout
    ([DR-0035](../spec/decision-records/DR-0035-well-taps-and-tie-straps.md),
    superseding DR-0032) rather than the declaration. **What this `met` does
    not claim**: the *substrate* tie's region is asserted, not drawn. Until
    #1327 `erc.missing_tie` did not grade the substrate tie at all; the
    supply spec now declares it through `well_boxes` (klayout-tools#2255) —
    coordinates that nothing in the stream corroborates. The grader names that
    weaker provenance in the citation (`ties_checked_by_well_assertion`),
    and T1 item 11 asks a claimant to quote the tie's
    `well_assertion_coverage`: `uncovered_tap_area_um2: 0.0` of
    `drawn_tap_area_um2: 12078.438`, so every drawn diffusion polygon lies
    inside the asserted boxes. Their provenance is recorded in the supply
    spec and they are re-derived whenever the layout moves; the wrong-rail
    control that proves the substrate rule could have fired carries the
    same boxes (`adc_block.substrate-tie-wrong-rail.control.json`, six
    findings);
    `layout/erc/well_tap_audit.py` remains the direct geometric measurement
    of the same structures; `pdn` is `no` and
    `power_connectivity` `unchecked`, which item 11 does not require of an
    analog partition; and item 11 asks whether the supply is *connected*,
    not whether it is *adequate* — the IR/EM read in `layout/power/` still
    misses DR-0034's droop budget at one of the four candidate landing
    sites (#378, #379). A row is only ever moved here by a `--regen` plus a
    new record, never by editing this table.

[^item6]: **`not_applicable` as of issue #562 — a recorded outcome, not a `met`.**
    The grader (klayout-tools#2865) reports it separately and it is not in the
    `9/22` count. It is available to a digital partition only; `6.analog`
    stays on `klt yield` evidence. The claim has two hash-bound parts:
    [`evidence/digital-partition-spec.json`](evidence/digital-partition-spec.json),
    the rows of the ratified target table that `sar_ctrl` and its clocking
    own (resolution, clock, latency, interface), and
    [`evidence/digital-partition-na-statement.json`](evidence/digital-partition-na-statement.json),
    which classifies each of those four rows and says why that class is not
    statistical. `--check` also asserts that every string the projection
    quotes is verbatim from `README.md`'s ratified table. **What it does not
    claim**: that the digital rows pass (timing and the gate-level replay are
    item 5, `unmet`); that whole-ADC rows are non-statistical (they are not,
    and 6.analog covers the one it cites); or that the aperture-jitter bound
    is a digital row (it belongs to the external clock source). Which table
    rows are in or out, and why:
    [`evidence/README.md`](evidence/README.md).

[^item5dig]: **`met` as of issue #642 — on RTL functional evidence and post-route STA.** Two
    citations, both required, and both still what the row is graded on. (1) One `klt sta` request with `pdk.corners` over all five
    `gf180mcu_fd_sc_mcu7t5v0` corners on the committed routed `sar_ctrl.def` (62.5 ns ideal
    clock, Liberty pin capacitance only, **no extracted SPEF** in the graded request), every corner
    `constrained` with non-negative setup and hold slack. (2) The cocotb suite
    `design/sar-logic/tb/test_sar_ctrl.py`: every code 0..1023 in both modes, every output checked
    each cycle, zero-delay RTL only (the gate-level/SDF re-run is item 7, #645); nine RTL mutants
    are all killed.

    **SPEF-annotated timing (issue #1028, which closes #486) is later evidence, not a graded
    input of this row.** The routed macro is *SPEF-annotated, ideal clock, lumped no-R extraction,
    5 corners met (setup/hold, 0 violators); not propagated-clock or RC closure*: receipt
    [`20261208-210641-7c1e260f`](../design/sar-logic/flow/sar_ctrl/records/20261208-210641-7c1e260f.mcu7t5v0.sta_postroute_spef.md)
    on the #1305 re-route (clean tree, pinned klt 0.8.0, 5 of 5 through the gate, every negative
    control rejected), which supersedes the qualification receipt
    [`20261104-195336-b4950aa2`](../design/sar-logic/flow/sar_ctrl/records/20261104-195336-b4950aa2.mcu7t5v0.sta_postroute_spef.md)
    and clean-tree re-run
    [`20261104-212437-9cde5a64`](../design/sar-logic/flow/sar_ctrl/records/20261104-212437-9cde5a64.mcu7t5v0.sta_postroute_spef.md)
    on the superseded geometry (those two agree on every number). Worst setup slack +55.6262 ns,
    worst hold slack +0.7206 ns (+55.6796 / +0.7250 before the re-route).
    The grade rests on (1) and (2) and does not change. Not claimed: a propagated clock,
    RC-corner or wire-resistance closure, constrained I/O (the 67 output ports and 3 inputs stay
    unconstrained), or any analog row. Per-net reconciliation of the eleven aliased timed nets:
    `layout/adc-top/sar_ctrl/README.md`. The `functional-verification` citation carries no manifest `content_hash`, because that
    envelope has no `provenance` block and a pin would grade `unverifiable_provenance`; its
    bytes and inputs are pinned in `freshness.json` instead.

[^item9]: **`met` as of issue #561 — presence, hashes and pins, not a re-run.**
    Each partition cites a `klt signoff --attest 9` envelope over a committed
    inventory
    ([`testbench-inventory.analog.json`](testbench-inventory.analog.json),
    [`testbench-inventory.digital.json`](testbench-inventory.digital.json)):
    every listed bench exists, `sim/toolchain.json`'s open_pdks revision and
    tool versions are pinned, and one PDK-free cold-start command exits 0
    (`python3 -m unittest discover -s sim/tests -t sim/tests` for analog,
    `python3 design/sar-logic/gen_sar_logic.py --check` for digital). **What
    this does not claim**: that any ngspice bench succeeds. They cannot
    cold-start on a stock machine (ngspice >= 46 and the pinned gf180mcu
    models), so they are listed, not run; reproduce them with `make smoke` /
    `make characterize` (`README.md#independent-verification-chipalooza`).
    `make check` is not the attested cold start: it exits 1 where the
    installed toolchain has drifted from `sim/toolchain.json`. A reviewer
    still has to confirm the listed commands are the documented ones.

[^item10]: **`met` as of issue #561, and read the limits.** Both partitions
    cite one `klt signoff --attest 10` envelope over
    [`repo-hygiene-inventory.json`](repo-hygiene-inventory.json): the README,
    `LICENSE`, the CI workflow, `sim/README.md` and
    `docs/environment-setup.md` exist, and four hermetic commands the CI
    workflow also runs exit 0 (harness unit tests, compileall, markdown
    links, characterization citations). The repo-root `README.md` is listed
    **presence-only** (klayout-tools#5615, issue #652): it carries the
    `signoff:current-record` pointer that `--regen` re-points after the
    record id exists, and the 0.10.0 grader re-hashes every hash an
    attestation records (klayout-tools#4197), so a content hash for it
    would be `stale_evidence` after the very re-grade that cites it. Its
    links are still checked by the markdown-links command, its pointer by
    `run_signoff.py --check`. It does not attest that a CI run is
    green, and `run_signoff.py --check` is excluded because it
    re-derives this very envelope.

[^drcdig]: **`met` as of issue #1305; read the deck's scope before reading the
    tick.** The citation is the P&R run's own `klt drc --deck gf180mcu`
    report on the committed `layout/adc-top/sar_ctrl/sar_ctrl.gds`,
    [`20261208-210523-7c1e260f.mcu7t5v0.pnr_drc.json`](../design/sar-logic/flow/sar_ctrl/reports/20261208-210523-7c1e260f.mcu7t5v0.pnr_drc.json)
    (`status: clean`, 0 violations), minted on the Spot batch fleet's heavy
    image (klt 0.9.0 at `5dbbad05ff42`, KLayout 0.30.13, deck content hash
    `sha256:cf44de63…`) by the run that wrote the stream (record
    [`20261208-210523-7c1e260f`](../design/sar-logic/flow/sar_ctrl/records/20261208-210523-7c1e260f.mcu7t5v0.pnr.md)).
    The macro this replaces failed the foundry's latch-up rules on every
    logical cell: 365 markers of `comp.tap_distance.nwell.mv.1` /
    `comp.tap_distance.psub.mv.1` (DRM DF.13 / DF.14, a 15 µm reach for 5 V /
    6 V devices) under this same deck, because the P&R request took klt's
    built-in 100 µm tap pitch. The request now sets 15 µm; both rules read 0
    from a deck that checked them, the P&R driver exits 1 unless they do, and
    `klt tap-distance` measures every point of the same GDS at most
    7.04 µm (n-well) / 7.01 µm (p-substrate) from a tap. **What the tick does
    not say**: the deck is klt's curated starter deck, not the foundry's. On
    this stream it declares 64 rules checked over 16 drawn layers, 62 rules
    inapplicable, 210 foundry rules it does not model, and 19 DRM chapters in
    scope; 6 drawn layers (text and annotation datatypes) carry no rule.
    Clean against this deck is what item 3 can mean here; a foundry-deck
    signoff is not claimed. History: 208 markers under klt 0.7.1's deck
    (`nplus.space.pcomp.1`, `pplus.enclosing.comp.1`; #520), another rule
    family under another deck.

[^drcanalog]: **`met` as of issue #838.** The citation is the pinned `klt`
    0.10.0 deck's own `klt drc` report on the committed
    `layout/adc-top/adc_block.gds`,
    [`layout/drc/reports/20261227-180951-015a77f8/adc_block.drc.json`](../layout/drc/reports/20261227-180951-015a77f8/adc_block.drc.json):
    `status: clean`, no markers. The 28 `poly2.enclosing.sab.1` (DRM SB.10)
    markers that held this row `unmet` since issue #652 are cleared by a
    220 nm SAB overhang on the comparator's two poly load resistors. The `met`
    says what that curated deck checks, not what the full DRM requires; the
    report's `coverage` block, which item 3 requires be quoted, lists the rules
    checked, inapplicable and unmodelled.

[^lvsdig]: **`met` as of issue #559; re-pinned at #754 and #1305.** The citation is the
    routed `sar_ctrl` macro's gate-level LVS,
    [`layout/lvs/sar_ctrl/reports/20261208-210607-7c1e260f/gatelevel.lvs.json`](../layout/lvs/sar_ctrl/reports/20261208-210607-7c1e260f/gatelevel.lvs.json)
    (`status: match`, engine `klayout`, `error_count` 0), minted under open_pdks
    `f6eeac7` with klt 0.9.0 on the Spot batch fleet's heavy image (record
    [`20261208-210607-7c1e260f`](../layout/lvs/sar_ctrl/records/20261208-210607-7c1e260f.md))
    on the #1305 re-route, in the same job that routed it. It compares the
    netlist extracted from the routed `layout/adc-top/sar_ctrl/sar_ctrl.gds`
    against the gate-level netlist `layout/adc-top/sar_ctrl/sar_ctrl.v`, not
    the analog block's compare. Its `mismatch_count` is 13, and none is an
    error: 11 `topology.reference_port_alias_joined` (reference ports the
    comparison joins as aliases), 1 `topology.power_only_pruned` (a net
    reaching only power pins, pruned) and 1 `topology.top_level_pins_anchored`
    (top-level pins anchored to the extracted nets). Single engine, like
    4.analog.

[^ercdig]: **`met` as of issue #559; re-pinned at #1305; structural only.**
    The compound citation is three parts: the `klt erc` supply run on the
    routed `sar_ctrl` GDS
    ([`layout/erc/sar_ctrl.supply-spec.json`](../layout/erc/sar_ctrl.supply-spec.json),
    report under `layout/erc/sar_ctrl/reports/20261208-211853-6772bace/`), the P&R
    response with the PDN (`power.pdn: true`, tapcell master
    `gf180mcu_fd_sc_mcu7t5v0__filltie`, straps on `Metal1` and `Metal4`), and
    the same gate-level LVS report as 4.digital, whose
    `power_connectivity.status` is `match`. The ERC run reports `VDD` and
    `VSS` as one island each (zero `erc.unconnected_net`,
    `erc.supply_short`) and zero `erc.missing_tie`, which `erc_coverage.checked`
    shows was computed (`erc.missing_tie:["nwell_tap"]`). The spec's stackup
    covers every strap layer the P&R response lists. Like the analog run, the
    report's top-level `status` is `not_checked` (no antenna check) and `klt
    erc` exits 4; the item-11 conditions are the findings, not that status.
    This run is not committed through `layout/erc/run_erc.py` and has no
    negative control of its own. It does not grade IR drop or
    electromigration (`klt power`).

[^item7dig]: **`met` as of issue #645; re-pinned at #1305 — SDF-annotated gate-level
    replay, with the Icarus limits read before the tick.** The citation is one `klt
    functional-verification` response whose `environment.sdf.annotated` is
    `true` — the pinned grader's own separator between this row and #642's
    zero-delay RTL run (5.digital): the same cocotb bench (`test_sar_ctrl.py`,
    unmodified: every code 0..1023 in both modes, every output checked every
    cycle) re-ran against the committed post-route netlist
    `layout/adc-top/sar_ctrl/sar_ctrl.v` (the #1305 re-route's, the one
    4.digital's LVS compared) with each Liberty corner's post-route SDF
    back-annotated through `$sdf_annotate`. The SDFs were written by `klt
    sta` (`sdf: true`) from the **same committed DEF + qualified SPEF** as the
    #1305 SPEF receipt (which superseded #486's accepted receipt): record
    [`20261208-213102-f0fd954e`](../design/sar-logic/flow/sar_ctrl/records/20261208-213102-f0fd954e.mcu7t5v0.sta_sdf.md)
    (minted on the heavy fleet's klt 0.9.0; supersedes
    [`20261123-084121-ef8cc306`](../design/sar-logic/flow/sar_ctrl/records/20261123-084121-ef8cc306.mcu7t5v0.sta_sdf.md),
    whose SDFs described the 100 µm-tap macro); the minting driver refuses to
    run if any of that receipt's four input hashes moves. **All five corners
    pass 4/4**
    ([`20261208-213541-55b4d70e`](../design/sar-logic/tb/reports/20261208-213541-55b4d70e/record.md),
    clean tree, klt 0.10.0 and Icarus 13.0 on the dispatch host — the heavy
    image carries no Icarus; it supersedes
    [`20261123-084213-2e9fed0e`](../design/sar-logic/tb/reports/20261123-084213-2e9fed0e/record.md));
    the manifest cites the setup-binding slowest (`ss_125C_3v00`) because item
    7 takes a single citation, and the other four responses are pinned under
    the same citation's `freshness.json` artifacts. **What this does not
    claim**: no setup/hold violation *checking* (Icarus drops every SDF
    `TIMINGCHECK`; slack stays the SPEF receipt's OpenSTA evidence — klt
    machine-reports every dropped class per corner); the SDF inherits the
    qualified SPEF's extraction-model limits unchanged (lumped-star, 0-ohm
    legs, no wire resistance — the SDF's `INTERCONNECT` triplets are ~0 and
    the wire *capacitance* lands in the `IOPATH` delays); no gate-level
    mutants (`options.sdf` rejects `--mutations`; sensitivity rests on #642's
    nine-mutant RTL record).

[^item7]: **`met` as of issue #428, across the committed 117-point grid as
    of issue #439, re-taken on the current stream at issue #867. Read the
    scope before reading the tick.** The citation is a block-scoped `klt pex`
    run (released klt 0.10.0, the runner's pin) of the whole `ADC_BLOCK`
    against the committed GDS:
    [`sim/adc-block-pex/records/20261227-225237-77e01c96.md`](../sim/adc-block-pex/records/20261227-225237-77e01c96.md).
    It ran the full committed request on the Spot batch fleet, with 468/468
    delta rows passing over 117 corners (`CORNER_SETS['full']` × V_dd
    {2.97, 3.3, 3.63} V × {−40, 27, 125} C), `body_bias` biased.
    `freshness.json` pins `corner_count: 117`, and its `input_artifact`
    makes `--check` assert the envelope's input hash against the committed
    GDS (the grader reports `input_verified: null` on this row — see
    "strictly stronger" below). Until #867 the row rested on the
    `20261119-090400-5d1b101d` envelope, which had printed `input: CHANGED`
    on every re-grade since the GDS moved; until #439 on one PVT point,
    [`20261008-185501-c618a90d`](../sim/adc-block-pex/records/20261008-185501-c618a90d.md)
    (tt / 3.3 V / 27 C), because the fleet runner then ran klt 0.5.0 and
    refused 0.7.0 clients. The corner coverage is met, but the row is
    still narrower than the item's text, like 6.analog. The testbench is one
    sample/redistribute/decide sequence, not the spec suite: the spec-row
    post-layout evidence is still the five extracted campaigns, which item 7
    cannot grade (klayout-tools#871). What unblocked the row was #1558's
    `klt pex --pins`/`--deck-option` plus a pin-matched schematic `ADC_BLOCK`;
    #1030's closure added diagnostics only. Full reasoning:
    [`records/20261008-185541-ad38795c.md`](records/20261008-185541-ad38795c.md)
    (the #428 move),
    [`records/20261015-222800-a90cb5ba.md`](records/20261015-222800-a90cb5ba.md)
    (the #439 grid re-point, including the batch probe) and
    [`records/20261227-225418-77e01c96.md`](records/20261227-225418-77e01c96.md)
    (the #867 re-take: before/after against the 2026-11-19 envelope).

[^item1]: **`met` as of issue #560 -- read what the inventories cover.** Each
    partition cites the envelope `klt signoff --attest 1 --inventory
    signoff/design-source/inventory.<partition>.json` produced
    ([`design-source/`](design-source/)), whose `status` is derived from the
    checks it ran, not asserted. Every inventoried file is pinned by sha256 in
    the envelope and again in `freshness.json`, so `run_signoff.py --check`
    (CI) fails if any of them changes without a `--regen`; the freshness
    commands themselves re-run only under `--regen`, because CI has no `klt`.
    **Analog:** the comparator, CDAC and track-switch schematics plus
    `xschemrc` and `design/adc-top/gen_adc_top.py`; derived netlists
    `comparator.spice` (check: schematic-vs-netlist device inventory and
    testbench-copy tests) and `adc_top.spice` (check: its generator's
    `--check`; there is no `adc_top.sch`). **Not covered:** the CDAC and
    track-switch schematics have no derived netlist and no equivalence test,
    so they are pinned as sources only; netlisting any `.sch` goes through
    `klt netlist`, never raw `xschem`. **Digital:** `sar_ctrl.v`, its rung-1
    generator and the synthesis script; derived `sar_ctrl.spice` (generator
    `--check`) and both synthesized gate-level netlists. The gate-level
    freshness check is **formal equivalence to the RTL**, not byte-for-byte
    re-synthesis, which is pinned to one Yosys build and is not reproducible
    on this host (`sim/tests/test_sar_ctrl_gate_netlist.py`).

[^item2]: **`met` as of issue #560.** Each partition cites a generic
    envelope ([`layout/`](layout/)) pinning the GDS by path and sha256, the
    same stream its item-3 DRC report read (`--regen` refuses to mint a
    passing envelope if the two hashes differ). **Analog:**
    `layout/adc-top/adc_block.gds`, with a regeneration claim -- `--regen`
    re-ran `layout/adc-top/gen_adc_top.py` into an empty directory and
    recorded the hash it produced, equal to the committed stream. `klt
    signoff` grades that hash equality but never runs the generator.
    **Digital:** `layout/adc-top/sar_ctrl/sar_ctrl.gds`, generator named
    (`design/sar-logic/flow/pnr_sar_ctrl.py`) but **not re-run by the
    grader**: its output depends on the pinned Yosys/OpenROAD/PDK build, so
    the row rests on the pinned hash and the committed flow, not on a
    reproduction the grader makes. (The generator was re-run at #1305, on the
    Spot fleet's heavy image, and its output is the committed stream. Only
    that job's receipt is committed; a second job reported with the same
    hashes, on the same instance type, has none, so no independent
    reproduction is claimed.) Item 2 says
    nothing about DRC or LVS cleanliness; items 3 and 4 grade that.

[^item8]: **Read this before reading item 8 as good news.** It means *an
    aggregated, current characterization report exists and a human re-read
    it* — not that the block passes. **Three ratified rows FAIL** in the
    document those two citations wrap: ENOB (8.855 bit worst vs `> 9.0`),
    SFDR (60.41 dB vs `≥ 62 dB`) and Area (0.151827 mm² vs `< 0.1 mm²`);
    the digital partition's rung-2 gate-level replay is not passing either.
    *Does the block pass its corner set* is item **5**, `unmet` on both
    partitions, and it stays that way. Item 8 is also the only T1 item whose
    evidence this repo **writes for the grader** rather than cites — see
    [`evidence/README.md`](evidence/README.md) and
    [**#339**](records/20260921-175516-93ddfe3.md).

**Do not read those rows as a to-do list without reading the record.** Several
are `unmet` for structural reasons that no amount of work on this block
changes (items 1 and 2 were in that set until issue #560, items 9 and 10 until
issue #561, and 3.digital until issue #1305), one (6.digital) is a recorded `not_applicable` rather than a `met`,
and five are `met` on evidence narrower than the item's own text
(3.digital — clean against klt's curated deck, not a foundry's; 6.analog,
7.analog — one stimulus, not the spec suite — 7.digital — no SDF
timing-check path in Icarus, SPEF extraction-model limits carried over — and
both halves of item 8; see the
footnotes above). Each row's
reasoning — and every coverage disclosure the checklist requires the
*claimant* to make, which a `met` verdict does not discharge — is not
in <!-- signoff:current-record -->
[`records/20261229-204950-99b08d72.md`](records/20261229-204950-99b08d72.md)
alone. Each record's own title says what it re-pinned or re-pointed and
whether it moved a row, and its `**Supersedes:**` line links its predecessor,
so the chain behind the citation above is read by walking it backwards from
the record itself — one `**Supersedes:**` hop at a time — rather than from a
narration here that every re-pin would leave one record stale. Most hops are
re-pins that moved no row: a citation was re-pointed at a re-minted artifact
and the verdict re-derived to show the rows had not changed, and the record
says so in its title.

The records that moved a row, or that carry the reasoning a current row still
rests on, are these — oldest first, each named by its own id, so the list
stays true whichever record the citation above names:

- [`20260921-021722-2422cac`](records/20260921-021722-2422cac.md) — the first
  machine-graded read of the manifest (#331), and still the reasoning for the
  rows no later record moved.
- [`20260921-131851-36d405e`](records/20260921-131851-36d405e.md) — item 11's
  compound citation taught to the grader, `11.analog` graded `unmet` /
  `supply_spec_incomplete` (#347).
- [`20260921-175049-93ddfe3`](records/20260921-175049-93ddfe3.md) — item 4's
  citation gains a `content_hash` (#338).
- [`20260921-175516-93ddfe3`](records/20260921-175516-93ddfe3.md) — item 8
  cited, on evidence this repo wrote for the grader (#339). Read it with the
  item 8 footnote above, not as good news.
- [`20260923-071455-e84ad26`](records/20260923-071455-e84ad26.md) — item 11
  (analog) flips to `met` on drawn, routed well taps (#356).
- [`20261008-185541-ad38795c`](records/20261008-185541-ad38795c.md) — item 7
  (analog) moves to `met`, on one PVT point (#428). The `klt pex` grid behind
  that row was re-taken at 117 points in
  [`20261015-072035-3ff1153f`](records/20261015-072035-3ff1153f.md) (#439),
  which moved no row.
- [`20261015-222800-a90cb5ba`](records/20261015-222800-a90cb5ba.md) — item 3
  (digital) re-pointed at the post-repair DRC run after the Metal4
  supply-strap repair, `met` -> `unmet` (#485).
- the #559 / #560 / #561 fork, where three branches were graded separately and
  then re-graded as they landed:
  [`20261017-193508-9869b691`](records/20261017-193508-9869b691.md) (#559:
  items 4 and 11 digital cited, `unmet` -> `met`),
  [`20261017-193831-9869b691`](records/20261017-193831-9869b691.md) (#560:
  items 1 and 2 attested for both partitions and the grader pin bumped, four
  rows `unmet` -> `met`) and
  [`20261017-193929-9869b691`](records/20261017-193929-9869b691.md) (#561:
  items 9 and 10 attested with `klt signoff --attest`, both partitions `met`),
  re-graded on the merged chain by
  [`20261017-194455-beb05921`](records/20261017-194455-beb05921.md) (#559 and
  #560, 13/22) and then
  [`20261017-195658-8c2da250`](records/20261017-195658-8c2da250.md) (all
  three, 17/22).
- [`20261017-204434-b4588696`](records/20261017-204434-b4588696.md) —
  `6.digital` recorded `not_applicable` rather than left `unmet` /
  `no_evidence` (#562), on a newly pinned grader build that grades that
  outcome.
- [`20261027-011548-812549af`](records/20261027-011548-812549af.md) —
  `5.digital` cited on a multi-corner post-route `klt sta` run plus a
  bit-exact cocotb `klt functional-verification` run (#642), moving that row
  `no_evidence` -> `met`.
- [`20261218-224947-47ca8944`](records/20261218-224947-47ca8944.md) — item 11
  (analog) re-pointed at the ERC run that grades the substrate tie over
  asserted `well_boxes` (#1327). The row stayed `met`; the record carries
  the asserted-region disclosure that the item-11 footnote above
  summarises.
- [`20261218-225358-39959be2`](records/20261218-225358-39959be2.md) — item 3
  (analog), item 4 (analog) and item 11's LVS part re-pointed at the klt
  0.10.0 DRC and LVS runs on the unchanged GDS (#652); 3.analog moves
  `met` -> `unmet` on the 28 open SB.10 markers of #838.
- [`20261218-232129-9005d927`](records/20261218-232129-9005d927.md) — merge
  re-grade of #652's DRC/LVS re-point with main's item 11 (analog) ERC
  re-point (#1327); verdict unchanged at 19/22, no row moved.
- [`20261224-001359-4c09d014`](records/20261224-001359-4c09d014.md) — grader
  pin moved from the 0.7.1 development commit to the published
  `klayout-tools==0.10.0` (#652, its last increment); verdict unchanged at
  19/22, no row's status or reason moved. Items 1 and 2 re-minted and item 10
  re-attested under the release; the item-10 inventory now lists the
  repo-root `README.md` presence-only. The record carries the grade the
  *unchanged* manifest read first (15/22, four rows `unmet` on envelope
  shape) and the `spec_rows` partition-qualification probe (#3773).
- [`20261224-034802-8379d190`](records/20261224-034802-8379d190.md) —
  items 3/4/11 (analog) re-pointed at the issue #1382 DRC, LVS and ERC
  records on the edge-pin stream; item 9 (analog) re-attested over six
  regenerated extracted decks. Verdict unchanged at 19/22, no row moved;
  item 7's `input: CHANGED` now covers one more moved GDS.
- [`20261224-040408-3ca366e8`](records/20261224-040408-3ca366e8.md) —
  item 10 re-attested over issue #1387's `ci.yml` inventory comment; verdict
  unchanged at 19/22, no row moved.
- [`20261224-131719-2089d8e6`](records/20261224-131719-2089d8e6.md) — merge
  re-grade of the two records above; verdict unchanged at 19/22, no row moved.
- [`20261224-131813-da2a7a0f`](records/20261224-131813-da2a7a0f.md) — merge
  re-grade of the two records above under the 0.10.0 grader; verdict unchanged
  at 19/22, no row's status or reason moved.
- [`20261224-205620-0e6f2062`](records/20261224-205620-0e6f2062.md) — re-grade that records the graded
  `spec_rows` for `--check` and corrects the previous record's item 3 citation
  comparison; verdict unchanged at 19/22, no row's status or reason moved.
- [`20261225-142029-003c438a`](records/20261225-142029-003c438a.md) — merge
  re-grade that records the graded manifest's digest for `--check`; verdict
  unchanged at 19/22, no row's status or reason moved.
- [`20261226-000140-41b901c3`](records/20261226-000140-41b901c3.md) — item 10
  re-attested after merging `main` into issue #1360's shared-setup-actions
  change; verdict unchanged at 19/22, no row moved.
- [`20261227-161222-9ad0fc97`](records/20261227-161222-9ad0fc97.md) — item 10
  re-attested over issue #1363's `docs/environment-setup.md` edit (the ngspice
  tarball digest); verdict unchanged at 19/22, no row moved.
- [`20261227-184923-0e323d01`](records/20261227-184923-0e323d01.md) — items 3/4/11 (analog) re-pointed at the
  issue #838 DRC, LVS and ERC records on the SAB-overhang stream.
  **3.analog moves `unmet` -> `met`: 20/22.**
- [`20261227-225418-77e01c96`](records/20261227-225418-77e01c96.md) — 7.analog
  re-pointed at the #867 re-take of the 117-corner block PEX on the
  committed GDS (`input: CHANGED` cleared), the PEX runner's klt pin moved
  to 0.10.0, and `--check` gained the `input_artifact` input-hash join.
  Verdict unchanged at 20/22, no row moved.
- [`20261227-234103-9d357784`](records/20261227-234103-9d357784.md) — item 8
  re-pinned over issue #1433's extracted INL/DNL re-takes on the current
  extraction (both arms 27/27, clean tree); verdict unchanged at 20/22, no
  row moved.
- [`20261227-230216-13e00697`](records/20261227-230216-13e00697.md) — item 8 re-pinned at the characterization
  summary citing the re-run extracted switch R_on record (#1437); verdict
  unchanged at 20/22, no row moved.
- [`20261227-231719-77e01c96`](records/20261227-231719-77e01c96.md) — item 8 re-pinned on issue #1435's extracted
  Power re-take on the current extraction (governing citation `20261227-221712-77e01c9`,
  verdict unchanged at PASS) and item 9 re-attested over the moved `run_full_pvt.sh`
  pin; verdict unchanged at 20/22, no row moved.
- [`20261227-232544-251c67e3`](records/20261227-232544-251c67e3.md) — item 8 re-pinned after review corrections to the
  #1437 summary text (measured switch, delta bounds); verdict unchanged at
  20/22, no row moved.
- [`20261227-233247-8b1f4bc8`](records/20261227-233247-8b1f4bc8.md) — item 8 re-pinned after PR #1443's review qualified the Supply (V_DD) row's
  sensitivity wording; verdict unchanged at 20/22, no row moved.
- [`20261227-235806-fe353011`](records/20261227-235806-fe353011.md) — item 8 re-pinned on the merge of `main` (#1437) into the #1435 branch;
  verdict unchanged at 20/22, no row moved.
- [`20261227-235926-c7158678`](records/20261227-235926-c7158678.md) — re-grade of the merge of the #867
  branch with `main`: the #867 7.analog re-point together with the #1437
  item 8 re-pins. Verdict unchanged at 20/22, no row moved.
- [`20261228-003345-5e908b5f`](records/20261228-003345-5e908b5f.md) — re-grade of the merge of `main` (#867) into the
  #1435 branch (PR #1443); verdict unchanged at 20/22, no row moved.
- [`20261227-235931-c4cfd018`](records/20261227-235931-c4cfd018.md) — item 8 re-graded over the summary that
  carries both #1433 and #1437 after merging them; verdict unchanged at 20/22,
  no row moved.
- [`20261228-001633-81ccffbe`](records/20261228-001633-81ccffbe.md) — re-grade of the #1433
  branch merged with `main`'s #867 7.analog re-point; verdict unchanged at
  20/22, no row moved.
- [`20261228-003534-ffd6ebe7`](records/20261228-003534-ffd6ebe7.md) — re-grade of the merge of `main` (#1433) into the
  #1435 branch (PR #1443): item 8 re-pinned on the summary carrying both;
  verdict unchanged at 20/22, no row moved.
- [`20261228-004832-8d1d3cff`](records/20261228-004832-8d1d3cff.md) — item 8 re-pinned after PR #1443's review
  corrected the mid-scale excursion text; verdict unchanged at 20/22, no row
  moved.
- [`20261228-010634-87ba3ab1`](records/20261228-010634-87ba3ab1.md) — item 8 re-pinned after PR #1443's second review
  qualified the one-corner claim (`ff_125c_3.30v` also moved); verdict
  unchanged at 20/22, no row moved.
- [`20261228-040708-58677e0c`](records/20261228-040708-58677e0c.md) — item 9 re-attested on the re-pinned
  `run_full_pvt.sh` for the #617 INL / DNL V_DD-network re-take; verdict
  unchanged at 20/22, no row moved.
- [`20261228-050208-a70a81e0`](records/20261228-050208-a70a81e0.md) — item 8 re-pinned on the summary carrying the #1434 ENOB / SFDR re-take
  (ENOB @ Nyquist FAIL -> PASS on the governing extracted record, by 0.024 bits; SFDR still FAIL);
  verdict unchanged at 20/22, no T1 row moved.
- [`20261228-051142-00213da4`](records/20261228-051142-00213da4.md) — item 9 re-attested after #617 review
  restored the sampling preflight pin to its published citation; verdict
  unchanged at 20/22, no row moved.
- [`20261228-055938-6df20491`](records/20261228-055938-6df20491.md) — re-graded after merging `main` (#1434) into the
  #617 branch; report bytes identical to `20261228-050208-a70a81e0`, no row moved.
- [`20261228-053528-e36621c9`](records/20261228-053528-e36621c9.md) — MiM bottom plates contacted through Via4 (#1419): items 2, 3,
  4, 7, 9 and 11 re-run and re-pointed onto the new stream; verdict unchanged
  at 20/22, no row moved.
- [`20261228-060204-8695734b`](records/20261228-060204-8695734b.md) — the same items re-run after the CDAC top-plate row straps were
  re-centred on the plates (PR #1458 review); verdict unchanged at 20/22, no row moved.
- [`20261228-062918-826740e4`](records/20261228-062918-826740e4.md) — item 9 re-attested after merging `main` (#1458) into the
  #617 branch; verdict unchanged at 20/22, no row moved.
- [`20261228-074152-865e619b`](records/20261228-074152-865e619b.md) — item 9 re-attested over comment corrections in `run_full_pvt.sh`
  (PR #1454 review); verdict unchanged at 20/22, no row moved.
- [`20261228-083545-95e07563`](records/20261228-083545-95e07563.md) — item 9 re-attested after merging `main` (#1454) into the
  #1455 branch; verdict unchanged at 20/22, no row moved.
- [`20261228-062918-826740e4`](records/20261228-062918-826740e4.md) — item 9 re-attested after merging `main` (#1458) into the
  #617 branch; verdict unchanged at 20/22, no row moved.
- [`20261228-074152-865e619b`](records/20261228-074152-865e619b.md) — item 9 re-attested over comment corrections in `run_full_pvt.sh`
  (PR #1454 review); verdict unchanged at 20/22, no row moved.
- [`20261228-080448-b311fca1`](records/20261228-080448-b311fca1.md) — item 9 re-attested (165/165) over the one-FFT-per-corner change to
  `compose_enob_by_corner.py` (#1455), report output byte-identical; verdict
  unchanged at 20/22, no row moved.
- [`20261228-174806-f3e034a8`](records/20261228-174806-f3e034a8.md) — item 10 re-attested after merging `main` into
  the #1363 branch (PR #1428); verdict unchanged at 20/22, no row moved.
- [`20261228-174950-c7b42b1a`](records/20261228-174950-c7b42b1a.md) — merge of `main` into the #652
  branch (PR #1385): items 1, 2 and 10 re-minted and re-graded under the 0.10.0
  grader; verdict unchanged at 20/22, no row's status or reason moved.
- [`20261228-185755-d15e38a2`](records/20261228-185755-d15e38a2.md) — item 10 re-attested over the full-digest cache key
  wording in `docs/environment-setup.md` (PR #1428 review); verdict unchanged at 20/22, no row moved.
- [`20261229-031255-c8f16e80`](records/20261229-031255-c8f16e80.md) — item 9 re-attested over the offset-MC single-unit rerun tooling
  (PR #1467); verdict unchanged at 20/22, no row moved.
- [`20261229-034003-170981c8`](records/20261229-034003-170981c8.md) — item 9 re-attested over the rerun-merge closure and completeness checks
  (PR #1467); verdict unchanged at 20/22, no row moved.
- [`20261229-042114-45de44f5`](records/20261229-042114-45de44f5.md) — item 9 re-attested over the provisional rerun recoveries, after merging `main`
  (PR #1467); verdict unchanged at 20/22, no row moved.
- [`20261229-051933-1435c1a0`](records/20261229-051933-1435c1a0.md) — item 9 re-attested over the provisional-rerun yield withholding
  (PR #1467); verdict unchanged at 20/22, no row moved.
- [`20261229-204950-99b08d72`](records/20261229-204950-99b08d72.md) — merge of `main` into the #652
  branch (PR #1385): items 1, 2 and 10 re-minted and re-graded under the 0.10.0
  grader; verdict unchanged at 20/22, no row's status or reason moved.

## What is here

| File | What it is |
|---|---|
| `gf180-sar-adc.manifest.json` | **The block manifest.** `block`, `kind`, and one evidence citation per T1 item that has one. This is the file the fleet roll-up (2AMLogic/2am#956) reads. |
| `toolchain.json` | The pinned `klt` build that grades it — an exact release (`klayout-tools==0.10.0`), plus the grading-ruleset id and the checklist-document hash it graded against. |
| `freshness.json` | Repo-side pins: for every citation, the artifacts whose bytes it depends on, the envelope fields that must not move, and the row verdict it produced. Machine-written by `--regen`. |
| `run_signoff.py` | `--regen` (mint a report with the pinned `klt`), `--check` (re-derive it with stdlib only — what CI runs, and which also checks the repo-root `README.md`'s current-record pointer), `--selftest` (negative control: tampered-input cases). |
| `evidence/` | **The one exception to "this directory stores no evidence of its own."** T1 item 8 names no `klt` verb, so no verb's output can satisfy it; the grader ingests it through a hand-written *generic evidence envelope*, and item 8 is the only item that accepts one. Two live here, one per partition, both wrapping `sim/characterization-summary.md`. Since #562 the directory also holds the two documents behind 6.digital's `not_applicable` — [`evidence/README.md`](evidence/README.md). |
| `reports/<record-id>/` | Committed grader output: `signoff.json` byte-identical to `klt signoff --format json`, and `signoff.txt` (ANSI stripped — klayout-tools#2227). Append-only. |
| `records/<record-id>.md` | The claim: what was graded, what the verdict means, every disclosure the grader does not enforce. Append-only. |

## Reproducing the verdict

```bash
# The grader is the published 0.10.0 wheel (issue #652). It carries
# `klt signoff --attest` (#2844), item 6's `not_applicable` (#2865) and the
# per-file attestation re-hash (#4197). toolchain.json also pins the
# grading-ruleset id and the checklist-document hash the committed report
# was graded under; a released wheel is not interchangeable across those.
pip install 'klayout-tools==0.10.0' 'klayout==0.30.13'

klt signoff --manifest signoff/gf180-sar-adc.manifest.json --format json   # from the repo root
python3 signoff/run_signoff.py --check                                     # no klt needed
python3 signoff/run_signoff.py --selftest                                  # prove --check can fail
```

Run the grader **from the repo root**: a manifest's file-backed evidence paths
resolve against the invoking process's working directory, with no
manifest-relative anchoring.

## Why there is a repo-side `--check` at all

`klt signoff` is the grader; `run_signoff.py --check` is what keeps its verdict
from rotting between runs. CI installs neither `klt` nor the PDK on the
pull-request path (`.github/workflows/ci.yml` says why, at length), so a
verdict only CI *cannot* re-derive is a verdict that goes stale silently —
exactly the failure the manifest exists to end.

`--check` re-derives, with nothing but CPython: that every cited envelope still
says what the report says it said; that every repo artifact behind a citation
still hashes to its pin (**edit `layout/adc-top/adc_block.gds` without re-running
DRC and the next pull request goes red**); that, for a citation naming an
`input_artifact`, the envelope's own `provenance.input.content_hash` is still
that committed file's hash — the join the two pins before it lacked, because
`--regen` re-pins `artifacts` from the tree (until #867 an input that moved
without its flow being re-run left every pin agreeing with itself, and 7.analog
read `met` over a stale envelope with only the grader's `input: CHANGED`
disclosure); that both committed renderings of the
report (`signoff.json` and `signoff.txt`) hash to what `--regen` wrote; that the
committed report agrees with the manifest and with the toolchain pin; and that
every rendered row's status/reason is the one recorded beside it — a row
flipping to `met` is as much a drift signal as one flipping to `unmet`.

The manifest and every cited envelope must also hash to what `--regen` graded
(`report.manifest_sha256`, and `envelope_sha256` on each citation). Any byte
change to either needs a `--regen`.

**Agreement with the manifest is row by row, not just block-level.** Each graded
row in the committed report carries the `citation.file` and
`citation.content_hash` the grader read at grading time, and `--check` asserts
both against the manifest's citation for that same item key. Re-pointing a
citation and updating `freshness.json` to match — the one hand-edit the
manifest's `_comment` warns against — therefore fails, instead of leaving a
verdict on file that was graded on a file the manifest no longer cites. On a
per-partition manifest that check is what stops the *digital* partition's DRC
envelope from standing as the *analog* partition's evidence. A `met` row names
what was read in `citation`; a failed row renders `citation: null` and names it
under `detail.cited_evidence`, which `--check` compares the same way
(`3.analog` today). A row it cannot fully reach is one that names no file in
either place, or a failed multi-part row, which names only one part (that part
must still be one the manifest cites). Such a gap must be declared in
`freshness.json` (`report_citation_note`), and `--check` fails any such cited
item that has no note.

For **four** citations the repo-side check is strictly *stronger* than the
grader's — each one a case where `klt signoff` reports
`input: not re-hashed` and `--check` re-hashes the committed artifact anyway:

- **`3.digital`** — the digital DRC envelope names its input by a path inside
  the Spot batch job that produced it (a `repo-script` working tree that no
  longer exists), which does not exist anywhere in this repo. `--check` hashes
  the committed macro GDS and compares.
- **`7.analog`** — the grader re-hashes the `klt pex` envelope's layout and it
  matches, but folds that `True` into `input_verified: null` because the
  four schematic-side inputs the runner staged in scratch are
  `unverifiable` (klayout-tools#11577), and renders `not re-hashed`. The
  citation's `input_artifact` makes `--check` assert the envelope's input
  hash against the committed GDS directly.
- **`8.analog` / `8.digital`** — a `generic` envelope's author chooses their
  own field names, so the grader cannot know which key names the input and
  reports `input_verified: null` by construction (klayout-tools#2196's table
  lists `generic` among the kinds it cannot resolve). `--check` re-hashes
  `sim/characterization-summary.md` directly. That matters more here than
  anywhere else in this file: it is the only rot path where the grader would
  otherwise render `met` indefinitely over a document that had been rewritten
  underneath it. `--selftest` carries a dedicated control per generic
  citation proving the check fires.

**The "Current verdict" pointer at the top of this file — and the repo-root
[`README.md`](../README.md)'s matching citation — are checked, not
hand-maintained.** This file's pointer had gone two re-grades stale (#397) and
nothing failed, because it stayed *accidentally* true — neither intervening
re-grade moved a row; the repo-root README named the same stale drift one file
over, for the same reason (#399). `--check` now asserts that every citation
tagged — in either file, per `run_signoff.py`'s `README_CURRENT_RECORD_FILES`
— with a line-ending `<!-- signoff:current-record -->` HTML comment, which a
reader never sees, names `freshness.json`'s `report.record_id`, the record
whose report the checks above just re-derived, **and** that no other record's
`**Supersedes:**` header claims to replace it. That header is read to the next
blank line or `**` header, and every `records/` sibling it links counts as
superseded, so a merge record names both parents there and nothing it merely
compares against. The second half catches the inverse
mistake: a
`--regen` whose record was written but whose pins were never refreshed would
otherwise leave these files and `freshness.json` agreeing on the same stale
record. `README.md` cites the record as a bare `` `<record-id>` `` with no
link (unlike this file's `records/<id>.md` link); `--check` accepts both
forms. Every assertion carries a `--selftest` control.

What `--check` cannot do is re-run the grader, so it cannot see a change in
`klt`'s own grading rules. That is what `toolchain.json`'s `grading_ruleset_id`
and `source_doc_content_hash` pins are for: they name the rules and the
checklist text the committed report was graded under, and a bump is a reviewed
change with a new record, never a silent re-grade.

## Changing the verdict

Any change to what this block claims goes through the same four steps:

1. Produce or re-run the evidence, and commit it where its own flow records it
   (`layout/`, `sim/`, `design/sar-logic/flow/` — this directory stores no
   evidence of its own, only citations to it).
2. Edit `gf180-sar-adc.manifest.json`'s citation, then run
   `python3 signoff/run_signoff.py --regen`. It refuses to run under a `klt`
   that is not the pinned build, mints a new `reports/<record-id>/`, and
   rewrites `freshness.json`'s derived values.

   **`--regen` mints the item 1 and item 2 envelopes, and only those.**
   `mint_attestations()` re-runs `klt signoff --attest 1` over each
   `design-source/inventory.*.json` and re-mints `layout/layout.*.json`,
   then re-pins the manifest to them. The **item 9 and item 10** envelopes
   are *not* re-minted: you owe each one a hand re-attest, from the inventory
   it names as its own input, whenever a file that inventory names has
   changed — **not** only when the inventory itself has. Each attestation
   runs the commands its own inventory declares, and that is what fixes the
   order below (issue #1181): digital 9 and item 10 first, analog 9 only
   after a hand bridge, `--regen` last.

   ```bash
   (
   set -e
   # Every moved file the analog item-9 inventory names (and the inventory
   # itself, if it moved), one argument per file: the bridge, see below.
   # If none did, leave this empty: `set --`. Pins behind digital 9 and item
   # 10 need no argument; (b) re-reads them after (a) re-attests them.
   set -- 'path/to/moved/file'

   # A failure before (c) succeeds puts these files back as they were.
   backup=$(mktemp -d)
   cp signoff/freshness.json signoff/*.envelope.json "$backup"/
   trap 'cp "$backup"/* signoff/' EXIT

   # (a) Not cyclic. Digital 9's cold_start is `gen_sar_logic.py --check`
   #     and item 10's unit-test audit runs `-p test_harness.py`; neither
   #     runs the citation-structure tests, so these re-attest directly.
   #     Delete either command if none of its files moved.
   klt signoff --attest 9 --inventory signoff/testbench-inventory.digital.json \
     --format json -o signoff/testbench-inventory.digital.envelope.json
   klt signoff --attest 10 --inventory signoff/repo-hygiene-inventory.json \
     --format json -o signoff/repo-hygiene.envelope.json

   # (b) The bridge, then each attested citation's artifact pins, envelope
   #     digest and asserted fields (a re-attest can change its check count).
   python3 - "$@" <<'EOF'
   import hashlib, json, pathlib, sys
   sha = lambda p: "sha256:" + hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
   fresh = json.loads(pathlib.Path("signoff/freshness.json").read_text())
   keys = ("9.analog", "9.digital", "10.analog", "10.digital")
   envelope = pathlib.Path(fresh["citations"]["9.analog"]["file"])
   env = json.loads(envelope.read_text())
   for p in sys.argv[1:]:
       h = sha(p)
       for key in keys:
           pins = fresh["citations"][key].get("artifacts", {})
           if p in pins:
               pins[p] = h
       for check in env["attestation"]["checks"]:
           if check.get("path") == p:
               check["content_hash"] = h
   if sys.argv[1:]:
       envelope.write_text(json.dumps(env, indent=2) + "\n")
   for key in keys:
       cite = fresh["citations"][key]
       # (a) re-attested these three, and cold_start reads their pins.
       # Analog 9's own pins move only for the files named above.
       if key != "9.analog":
           cite["artifacts"] = {p: sha(p) for p in cite.get("artifacts", {})}
       cite["envelope_sha256"] = sha(cite["file"])
       doc = json.loads(pathlib.Path(cite["file"]).read_text())
       for field in cite["envelope_asserts"]:
           value = doc
           for part in field.split("."):
               value = value[part]
           cite["envelope_asserts"][field] = value
   pathlib.Path("signoff/freshness.json").write_text(json.dumps(fresh, indent=2) + "\n")
   EOF

   # (c) Analog 9's cold_start is the whole sim/tests suite; it can pass only
   #     once (a) and (b) have made the tree self-consistent.
   klt signoff --attest 9 --inventory signoff/testbench-inventory.analog.json \
     --format json -o signoff/testbench-inventory.analog.envelope.json
   trap - EXIT

   python3 signoff/run_signoff.py --regen          # last
   )
   ```

   **Stop on a failed attestation.** The subshell exits at the first failed
   command, so `--regen` runs only after all three attestations exit 0. A
   failure before then restores `freshness.json` and the item 9/10 envelopes,
   so no hand-edited envelope is left to grade and the committed grade stands.
   Fix what failed and re-run the whole block.

   Forgetting the hand step is no longer silent (#764): `--check` re-hashes
   every path an attested envelope records in its own `attestation.checks[]`
   and fails naming the citation, the envelope and the path, and `--regen`
   refuses to mint a report at all while one is stale, printing (c) and the
   `--regen` line. Those are still the right commands in the right order, but
   for analog 9 they are the destination, not the first step: followed
   literally on a tree with a moved analog file, (c) exits 3. The repo-root
   `README.md` is exempt from that comparison and from `freshness.json`'s
   `artifacts` pins alike, because step 4 below re-points its
   current-record citation *after* every regen — its recorded hash is meant
   to lag. Since issue #652 the item-10 inventory lists it
   **presence-only** (klayout-tools#5615), so the envelope no longer records
   a hash for it and there is nothing to lag: the 0.10.0 grader re-hashes
   every hash an attestation records (klayout-tools#4197), which would have
   graded the row `stale_evidence` after every regen.

   **Why analog 9 needs the bridge (issue #1181).** Its `cold_start` is
   `python3 -m unittest discover -s sim/tests -t sim/tests`, and six tests in
   `sim/tests/test_signoff_citation_structure.py` read the working tree: four
   run `check()` and assert that exactly their own tamper comes back, two run
   `regen()` and compare what it derives with the tree's `freshness.json`.
   Once an attested file has moved and `--regen` has not yet run, every
   attested citation disagrees with the tree in two places, those six fail,
   (c) exits 3 writing nothing, and `--regen` refuses — the cycle. Measured
   on a scratch tree at `3ccb71af` under klt `0.7.1.dev1744+g44cc42323184`:
   one moved analog file, no bridge → 5 failures + 1 error, all six in that
   module; (c) exit 3 (`158/159`, only `cold_start` red); `--regen` exit 1.
   The places (b) edits are the two below, plus, on every attested citation,
   `envelope_sha256` and `envelope_asserts`: both must describe the envelope as
   (a) or (b) left it, or `check()` rejects it.

   - `signoff/freshness.json`, `citations[<key>].artifacts[<path>]` under
     **every** attested key that pins the path — `9.analog`, and for a
     hygiene file both `10.analog` and `10.digital`, since one envelope backs
     both. Only `--regen` rewrites these, and the suite reads them for every
     attested key, so a stale item-10 pin keeps (c) red even after (a)
     (verified: analog bridged alone, 6 failures, every one naming
     `item 10.analog`). For a digital-9 or item-10 file this is the whole
     bridge.
   - `signoff/testbench-inventory.analog.envelope.json`, the one
     `attestation.checks[]` entry whose `path` is the moved file, its
     `content_hash` set to the same hash. This is the half that makes it a
     cycle: `preflight_attestations()` and `check()`'s step 4 compare the
     envelope's own recorded hashes with the tree, the freshness edit alone
     leaves 4 failures + 1 error (verified), and the only thing that
     rewrites that file is (c) — the step that is blocked.

   With both in place the suite is `OK` (1606 tests), (c) exits 0 at
   `159/159`, and `--regen` exits 0 and rewrites `freshness.json` to the
   same hashes plus the new `report` block; the envelope (c) writes is
   byte-identical to the bridged one, and the manifest and the item 1/2
   envelopes do not move. Because the envelope edit asserts a hash no
   attestation has computed yet, **never commit the bridge**: run (b)
   through `--regen` in one sitting, and confirm `git diff` on each envelope
   shows only the moved files' hashes. The bridge addresses those six tests
   and nothing else — `cold_start` must exit 0 outright, so any other
   failure (a regenerated deck whose byte-pins moved elsewhere, as in
   #1179's `Issue260PinTests`) is fixed first, by its own flow.

   **If the inventory itself changed — a file added to or removed from
   `testbench-inventory.analog.json` — the bridge above does not cover it
   (issue #1183); the cycle is a different one.** Every file the old
   envelope lists still hashes the same, so `preflight_attestations()` passes
   and nothing forces a re-attest, but the envelope is bound to the *old*
   inventory and the committed report's `T1#9.analog` row pins the old
   inventory's hash. Moving the manifest pin first — the obvious edit —
   fails `check()`'s step 1 inside `cold_start` (`manifest pins … freshness
   declares …`); leaving everything fails step 3 the moment the inventory's
   bytes change (`… has changed since this evidence was recorded`); and once
   the manifest does move, step 4b fails against the append-only report,
   which only a new `--regen` clears. What breaks the cycle is that
   `cold_start` reads the tree *during* the attestation: make the tree
   self-consistent against the **old** envelope first, and re-pin to the
   **new** one only after the attestation has written it.

   ```bash
   # (i) Edit signoff/testbench-inventory.analog.json. For an addition, put
   #     the new file on disk first. For a removal, KEEP the departing file
   #     on disk through (iii): the old envelope's checks[] still hashes it,
   #     and a missing attested file fails cold_start exactly like a moved one.
   (
   set -e
   # From the repo root, list every added or removed path, one argument per file.
   set -- 'path/to/changed/testbench'

   # (ii) The ONE pin that moves before attesting: freshness.json's artifact
   #     pin for the inventory itself, re-pinned to the edited bytes. Leave
   #     the manifest pin, freshness.json's manifest_pins and
   #     envelope_asserts, the artifacts membership, the envelope and the
   #     report exactly as committed. Working tree only -- never committed.
   python3 - <<'EOF'
   import hashlib, json, pathlib
   sha = lambda p: "sha256:" + hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
   inventory = "signoff/testbench-inventory.analog.json"
   path = pathlib.Path("signoff/freshness.json")
   fresh = json.loads(path.read_text())
   fresh["citations"]["9.analog"]["artifacts"][inventory] = sha(inventory)
   path.write_text(json.dumps(fresh, indent=2) + "\n")
   EOF

   # (iii) Re-attest. Continue ONLY on exit 0.
   klt signoff --attest 9 --inventory signoff/testbench-inventory.analog.json \
     --format json -o signoff/testbench-inventory.analog.envelope.json

   # (iv) Now re-pin to the new envelope. An anchored citation pins the
   #     artifact the envelope is bound to, not the envelope file, so the
   #     manifest's 9.analog pin becomes the new envelope's
   #     provenance.input.content_hash; and artifacts membership follows the
   #     edit -- the new path added, the departing one dropped.
   python3 - "$@" <<'EOF'
   import hashlib, json, os.path, pathlib, sys
   sha = lambda p: "sha256:" + hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
   fresh_path = pathlib.Path("signoff/freshness.json")
   manifest_path = pathlib.Path("signoff/gf180-sar-adc.manifest.json")
   fresh = json.loads(fresh_path.read_text())
   manifest = json.loads(manifest_path.read_text())
   inventory = "signoff/testbench-inventory.analog.json"
   envelope = json.loads(pathlib.Path(fresh["citations"]["9.analog"]["file"]).read_text())
   bound = envelope["provenance"]["input"]["content_hash"]
   if bound != sha(inventory):
       sys.exit(f"new envelope is bound to {bound}, but the inventory hashes to {sha(inventory)}")
   manifest["evidence"]["9.analog"]["content_hash"] = bound
   pins = fresh["citations"]["9.analog"]["artifacts"]
   attested = {c["path"] for c in envelope["attestation"]["checks"] if "path" in c}
   paths = {os.path.normpath(arg) for arg in sys.argv[1:]}
   for p in sorted(paths):
       if p in attested:
           pins[p] = sha(p)
       elif p in pins and p != inventory:
           del pins[p]
       else:
           sys.exit(f"{p}: expected an attested path or a previously pinned testbench")
   if attested != pins.keys() - {inventory}:
       sys.exit("9.analog membership differs from the envelope. Check the list of changed paths.")
   manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
   fresh_path.write_text(json.dumps(fresh, indent=2) + "\n")
   EOF

   # (v) Finish as for any verdict change: --regen last, then the record,
   #     then both current-record pointers (step 4 below), then --check.
   python3 signoff/run_signoff.py --regen
   )
   ```

   Why that pin and not the manifest's: `check()`'s step 1 compares
   `freshness.json`'s `manifest_pins` with the manifest and step 4b compares
   the committed report's citation with it, so the manifest pin is the one
   value that must *stay put* until a new report exists; step 3 compares each
   `artifacts` pin with the tree, so the inventory's artifact pin is the one
   value that must *move* before `cold_start` runs the suite. With the
   manifest, `manifest_pins`, `envelope_asserts` and the report all at the
   old hash and only `artifacts[inventory]` at the new one, every step passes
   against the old envelope and (iii) runs the suite green. (iv) deliberately
   does not touch `manifest_pins` or `envelope_asserts` — `--regen`'s
   refresh rewrites both from the new envelope — but `artifacts` membership
   *is* a hand edit, because that refresh re-hashes only the keys already
   present: a path you do not add is never pinned, and a departing path you
   do not drop makes `--regen`'s refresh raise `FileNotFoundError` on it —
   after the report directory is written but before `freshness.json` is
   updated, leaving an orphaned `reports/<record-id>/` (verified).

   **Stop on a failed attestation.** The Bash subshell exits on the first
   failed command, before any later step can write a report.
   `klt signoff --attest` exits 3 and
   writes nothing to `-o` when any check is red, so the tree is left exactly
   at (ii) — the inventory edit plus one `freshness.json` pin — with the
   committed envelope, manifest and report untouched. Fix whatever
   `cold_start` named (for a removal, usually the departing file deleted
   too early) and re-run the block. If abandoning the edit, discard the
   temporary freshness pin along with the inventory change.
   **Never `--regen` before (iii) has exited 0:** in the (ii)
   state `preflight_attestations()` passes (no attested file moved), so
   `--regen` is not refused, and it mints an interim report that renders
   `9.analog` `unmet / stale_evidence` with no citation — `18/22` — and
   consumes an append-only `reports/<record-id>/` slot doing it. Commit
   only the completed update, including the inventory and any file changes,
   the envelope (iii) wrote, the manifest, `freshness.json`, the new
   `reports/<record-id>/` and `records/<record-id>.md`, and both READMEs'
   pointers. `--regen` only adds a report directory, so every superseded
   report keeps its bytes.

   Step (iv) drops a departing path from `9.analog` only. Before deleting
   the file from disk, check the other citations in `signoff/freshness.json`
   and retain it if any still needs it. For example, `7.analog` also pins
   `adc_block_schematic.spice`, `tb_adc_block_pex.spice` and `request.json`
   in `sim/adc-block-pex/testbench/`.

   Measured on scratch trees at `90db9b4f` under klt `0.7.1.dev1744+g44cc42323184`
   (`--klt` at a venv built from the pinned commit), following (i)–(v)
   literally:

   | Inventory edit | (iii) attestation | Final report | `--check` |
   | --- | --- | --- | --- |
   | One file added | exit 0, `160/160` | `9.analog` `met`, input verified, `19/22` | exit 0 |
   | One entry removed, file retained through (iii) | exit 0, `158/158` | `9.analog` `met`, input verified, `19/22` | exit 0 |

   In both, the new envelope's `provenance.input.content_hash`, the manifest
   pin, the report row's citation and `freshness.json`'s `artifacts` pin for
   the inventory all equal the edited inventory's raw-byte hash; the added
   path is in the new envelope's `checks[]` and in `artifacts` (`158` keys),
   the removed one in neither (`156` keys); and `reports/` and `records/`
   each grew by exactly one entry. Two controls: with the departing file
   deleted before (iii), the attestation exits 3 (`157/158`, only
   `cold_start` red) and the envelope and manifest are byte-identical to
   their committed selves; with `--regen` run in the (ii) state, it exits 0
   and mints that `18/22` interim report. `e74cc007` is still not a
   template (its own committed `--check` fails with 56 problems — the
   envelope was re-attested, `freshness.json` was caught up only by
   `04a9303c`'s `--regen`).
3. Write the new `records/<record-id>.md`: what moved, why, and every
   disclosure the grader does not enforce (item 3's deck-coverage gaps, item
   7's `body_bias`, the scope of anything cited). A `--regen` without a record
   is half a change.
4. Re-point every `<!-- signoff:current-record -->` citation at the new
   record — in this file, **and** in the repo-root [`README.md`](../README.md)
   (`run_signoff.py`'s `README_CURRENT_RECORD_FILES`). Not a courtesy —
   `--check` fails until you do (#397, #399), and it fails the same way if the
   new record is missing entirely.

`reports/` and `records/` are **append-only**, like `sim/` and
`layout/*/reports/`: a superseded verdict is superseded by a new record that
says so, never by an edit. `run_signoff.py --regen` enforces this by refusing
to overwrite an existing record slot.

### Open work that will move a row

| Row | Blocked on |
|---|---|
| ~~11 (analog)~~ | **MOVED TO `met` AT ISSUE #356 — this row is closed.** It read `unmet` / `supply_spec_incomplete` for as long as the committed supply spec declared no `ties[]`, which the grader reads as an incomplete declaration regardless of what else is clean. That was not a spec defect to edit around: `ADC_BLOCK` drew no implant layers, so the real gf180mcu tap boolean (`COMP ∩ Nplus`) had nothing to intersect, and the only declarable alternative is classified *degenerate* by klayout-tools#2199 (filed generically upstream as klayout-tools#2234). #340 answered the same question from geometry and found **no n-well tap in any of the 25 wells**, both substrate-tie rings strapped to nothing — *failed on evidence*, not uncomputed. #356 drew and routed the taps, closed and strapped both rings, and marked them with implants (`spec/decision-records/DR-0035-well-taps-and-tie-straps.md`, superseding DR-0032), so the declaration became expressible and its verdict clean in the same change. Both failure modes remain committed as re-run controls under `layout/erc/controls/`, joined by a discrimination control that proves the new zero could have been non-zero. Left in this table, struck, rather than deleted, for the same reason items 4 and 8 are: this table is the map of where the block's gap to T1 is, and a row that closed is part of that map. |
| ~~4 (analog, its missing `content_hash`)~~ | **Done, #338** — `layout/toolchain.json`'s `klt` pin moved to `b15edf5e` (past klayout-tools#1969/#2027), the LVS proof-cell suite was re-run under it, and the re-pointed citation now carries a real `provenance.input.content_hash`. The repo-side `environment.layout_sha256` / `environment.reference_sha256` pins that stood in for it are kept anyway, belt-and-suspenders. Left in this table, struck, rather than deleted, for the same reason item 8's row is. |
| ~~4 (digital), 11 (digital)~~ | **Done, #559** — the routed `sar_ctrl` gate-level LVS (#480, #519) is cited as `4.digital`, and `11.digital` cites it with a new `klt erc` supply run and the P&R response's PDN. Left in this table, struck, like the other closed rows. |
| ~~8 (both)~~ | **Done, #339** — `signoff/evidence/characterization-summary.{analog,digital}.json` now wrap `sim/characterization-summary.md`, one envelope per partition, and both rows render `met`. What that does *and does not* mean is the footnote above and [`records/20260921-175516-93ddfe3.md`](records/20260921-175516-93ddfe3.md). Left in this table, struck, rather than deleted: this table is the map of where the block's gap to T1 is, and a row that closed is part of that map. |
| ~~7 (analog)~~ | **MOVED TO `met` AT ISSUE #428, on one PVT point; grid re-taken at issue #439 (117/117 corners, 468/468 rows pass, `sim/adc-block-pex/records/20261015-071816-0dacd542.md`). This row is closed for corner coverage; it remains one stimulus, not the spec suite (footnote 7).** The history below is kept as written: The citation was re-pointed from the errored, comparator-scoped 2026-08-15 run to a block-scoped `klt pex` 0.7.0 run against the current GDS (`sim/adc-block-pex/`). #1030 closed with diagnostics only. What unblocked the run was #1558's `--pins`/`--deck-option`, plus a pin-matched schematic `ADC_BLOCK`. **What remains** is the committed 117-point grid. It is blocked on the batch fleet's runner image (klt 0.5.0 refuses 0.7.0 clients, `batch_runner_version_mismatch`), which is a worker-spec change, not a repo change: `run_pex_adc_block.py --backend batch` re-runs it. Two generic frictions from the retry are filed as klayout-tools#2871 (the multi-`.include` remedy advice drops a PDK switch-parameter file from the extracted side) and #2872 (`klt pex` drops `klt sim`'s per-corner diagnostics). |
| 5 (analog) | Three ratified spec rows FAIL on the governing extracted side (ENOB, SFDR, Area), and no `klt sim` envelope exists for the harness's own PVT sweeps. |
| ~~5 (digital)~~ | **MOVED TO `met` AT ISSUE #642 — this row is closed** ([`records/20261027-011548-812549af.md`](records/20261027-011548-812549af.md)). One `pdk.corners` `klt sta` request over all five corners plus a bit-exact cocotb suite; footnote 5.digital says what that does and does not cover. Left in this table, struck, like the other closed rows. |

## Relationship to this repo's earlier T1 reads

`sim/t1-checklist-reread-20260825.md` and `sim/t1-drc-lvs-spec-verification.md`
are dated, append-only evidence records and stay exactly as they are. **They
are no longer the verdict of record** — this directory is. Two things had
already invalidated a hand-maintained checklist by the time it was written
down: the T1 checklist itself grew an eleventh item on 2026-09-17
(klayout-tools#2025), and this block's digital partition went from a
behavioural model to RTL + synthesis + STA + a routed macro, which changes its
`kind` from `analog` to `mixed-signal`. A hand-read cannot notice either
without someone remembering to re-read it; a graded manifest notices the first
automatically (the checklist hash moves) and CI refuses to go green on the
second.

**Item 8 is where that argument gets tested rather than asserted**, because
it is the one row a machine cannot grade for itself. The 2026-08-25 re-read
scored `sim/characterization-summary.md` PASS while that document's own
Freshness banner named a commit five weeks and ~40 commits behind the tree —
the re-read quoted the banner instead of checking it, and nothing noticed.
Issue #339's re-read found that, five other currency defects, and a missing
ratified spec row. The lesson the `evidence/` envelopes are built around:
`--check` proves **the bytes graded are the bytes committed**; it cannot
prove the bytes are still *true*. Only a re-read does that, which is why each
envelope records `assertion.reread_commit` and why re-asserting one means
re-reading the document, not editing a hash.
