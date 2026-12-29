#!/usr/bin/env python3
"""Generate the block-level layout of `design/adc-top/` (issue #57).

Writes, beside this file:

    adc_top.gds        the block layout
    adc_top.ref.spice  its flat LVS reference, generated from
                       design/adc-top/adc_top.spice
    adc_top.lvs.json   the `klt lvs` request document
    area.json          the as-drawn area tally (per region, um^2)
    adc_block.pins.json  ADC_BLOCK's interface as drawn: every pin's layer,
                       rectangle and edge (issue #1382)

WHAT THE BLOCK CONTAINS
-----------------------
Everything `design/adc-top/adc_top.spice` defines, instantiated the way the
ADC-level testbenches instantiate it (`sim/adc-enob-fft/testbench/`): two
`adc_cdac_side` arrays and the two per-side `adc_tp_sw` top-plate `V_cm`
switches DR-0014 (issue #64/#66) added in place of the superseded dedicated
input sampling switch. Concretely, drawn:

* **The CDAC arrays** -- 512 unit-capacitor positions per side (1024 total),
  common-centroid-tiled and surrounded by a full dummy ring, per
  `layout/floorplan-matching-plan.md` Sec 1.3. NOT one lumped capacitor per
  binary weight: the tiling below assigns each weight's `m` unit positions
  to centro-symmetric position PAIRS spread across the array, which is the
  whole point of the plan's Sec 1.3 and what the schematic's own `m=`
  multiplicity means physically (`spec/cdac-sizing-memo.md` Sec 5.4).
  Every real unit is a recognised `cap_mim_2f0_m4m5_noshield` with BOTH
  plates wired -- the within-array per-weight interconnect (issue #85) and
  the block-level route out to the decode banks, the `vcm` terminating tie
  and `topp`/`topn` (issue #86, `_route_cdac_plates`) -- so `klt lvs`
  compares all 1024 of them. The dummy ring carries `CAP_MK` (`MIMTM.7`) but no
  `MIM_L_MK`, so it is not a device and stays inert.
* **The bottom-plate decode switches and their local drivers** -- 288
  transistors (9 weighted positions x 16 devices x 2 sides, DR-0014's
  fourth one-hot leg to `V_in` included), in two banks, one per array side,
  with the analog supply/reference rails (`vdd`, `vss`, `vref`, `vcm`) and
  the broadcast fourth-leg control (`sel_in`) tied between them.
* **The top-plate `V_cm` switches** -- 8 transistors, the two `adc_tp_sw`
  cells DR-0014 places beside the arrays, at the same "array's input edge,
  not inside the array" floorplan slot the superseded dedicated input
  sampling switch used to occupy. Each is one local driver plus one
  CDAC-geometry T-gate, deliberately NOT dummy-compensated (see
  `design/adc-top/adc_top.spice`'s own comment on `adc_tp_sw`), and both
  sides share one control net (`tp_gn`) -- their skew is the term this
  topology cannot cancel, so it is not manufactured here by routing two
  copies.
* **Guard rings and the analog/digital split** -- a contacted substrate ring
  around the analog core, and a physically separated, separately-ringed
  region reserved for the SAR-logic sequencer with its own supply rails.
* **The interface, drawn on the block's edges** (issue #1382,
  `_route_edge_pins`) -- `vref`, `vcm`, `pinp` and `pinn` leave at the WEST
  short end, each as a Metal2 pad on the boundary carried in to its
  decode-bank trunk; `vdd` and `vss` are enterable from the SOUTH long side
  on pads over decode bank P's own rail trunks, and in `adc_block` the
  comparator's `cmpclk`, `dout` and `doutb` drop to the same side. The
  outline does not change: every pad is flush with the guard ring's own
  outer edge. `pinn`'s route is `pinp`'s translated by the bank pitch,
  asserted on the drawn shapes.

The comparator is a separate cell (`gen_comparator.py`) with its own LVS
target, because `design/adc-top/adc_top.spice` deliberately excludes it (it
is owned by `design/comparator/comparator.spice`) and this file's LVS claim
is against `adc_top.spice` exactly.

See `README.md` for the design-to-layout mapping, every stated deviation,
and what the DRC/LVS results do and do not prove.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

import klayout.db as kdb

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from lib import geometry as geo  # noqa: E402
from lib import netlist as nl  # noqa: E402
from lib import place  # noqa: E402

CELL_NAME = "ADC_TOP"
BLOCK_CELL_NAME = "ADC_BLOCK"

#: The nine binary-weighted positions `adc_cdac_side` instantiates, MSB
#: first -- read back out of the parsed netlist rather than hard-coded, so a
#: change to `adc_top.spice` cannot silently desynchronise this layout.
WEIGHT_ORDER = [256, 128, 64, 32, 16, 8, 4, 2, 1]

#: Unit capacitor PLATE: `C_u` = 35.6528 fF at 4.0 um square
#: (`spec/cdac-sizing-memo.md` Sec 4 / DR-0019; the density law is quoted in
#: `design/adc-top/adc_top.spice`'s own comment). This is the PDK subckt's
#: `c_width`/`c_length`, i.e. the FuseTop top plate -- NOT the drawn
#: footprint, which `geometry.draw_mim_cap` derives from it. DR-0019 resized
#: it from 17.24 fF / 2714 nm to close the gain-error matching gap.
UNIT_CAP_NM = 4000
#: Tiling pitch, **derived** from the MiM rules the pinned deck checks and
#: the DRM rules it does not, rather than chosen. X: the drawn footprint is
#: the plate plus `mim.enclosing.fusetop.1`'s 0.6 um Metal4 ring on either
#: side (`MIMTM.3`), and adjacent footprints must clear `mim.space.1`'s
#: 1.2 um (`MIMTM.1`): 4.0 + 2 x 0.6 + 1.2 = 6.4 um. Y: the footprint also
#: carries the 1.06 um bottom-plate landing tab `MIMTM.10(b)` needs for
#: its Via4 (issue #1419), and below it every row needs a routing channel
#: for its units' down-stack patches -- `MIMTM.1`'s 1.2 um, the 0.54 um
#: patch, 1.2 um again -- so 4.0 + 0.6 + 1.06 + 1.2 + 0.54 + 1.2 = 8.6 um.
#: It was 6.4 um square with the Via3-in-the-ring contact that `MIMTM.10`
#: forbids, 5.114 um at DR-0019's superseded 2.7136 um plate, and 3.914 um
#: before issue #70 -- that oldest construction took the plate as the
#: *Metal4* size and shrank FuseTop inside it, which drew neither the
#: ratified device nor a legal stack. Every step is a DRM number applied to
#: a ratified plate size, not a choice this layout makes.
UNIT_PITCH, UNIT_PITCH_Y = geo.mim_pitch(UNIT_CAP_NM, UNIT_CAP_NM)
assert UNIT_PITCH == 6400, f"unit pitch drifted to {UNIT_PITCH} nm in X"
assert UNIT_PITCH_Y == 8600, f"unit row pitch drifted to {UNIT_PITCH_Y} nm in Y"
#: Bottom-plate-to-bottom-plate gap between adjacent units in a row
#: (`mim.space.1`).
UNIT_CAP_GAP = geo.MIM_M4_SPACE
#: Row-to-row channel below each row's landing tabs: `mim.space.1`, the
#: down-stack's Metal4 patch, `mim.space.1` (`geo.MIM_DROP_CHANNEL`).
UNIT_ROW_GAP = geo.MIM_DROP_CHANNEL

#: The tiled array's shape, per side: 32 x 16 = 512 unit positions.
ARRAY_COLS = 32
ARRAY_ROWS = 16

# --- per-weight bottom-plate interconnect (issue #85, Part 1 of #81) ------- #
#: Width (X-extent) of a per-weight Metal2 "spine". Sized at the same
#: via-landing pad width the risers use (`VIA_SIDE + 2*VIA_METAL_MARGIN` =
#: 540 nm): comfortably inside a `MIM_M4_SPACE` (1200 nm) inter-column gap and
#: >= `metal2.width.1` (280 nm). Verified by `klt drc` against the pinned deck.
SPINE_W = geo.VIA_SIDE + 2 * geo.VIA_METAL_MARGIN
#: Y of the shallowest ("track 0") row trunk, as a drop below a row's own
#: footprint bottom (`r * UNIT_PITCH_Y`): 100 nm below the channel's
#: down-stack patches, because `geometry.draw_mim_bottom_riser` lands each
#: unit's Via3 on a Metal4 patch `geo.MIM_DROP_DEPTH` below the landing tab
#: and its Metal2 strip is shortest when the trunk sits under that patch.
#: Deeper tracks step down by `geo.TRUNK_PITCH`.
TRUNK_TRACK0_DROP = geo.MIM_DROP_DEPTH + 100 + geo.TRUNK_H // 2
#: Column index of the inter-column gap each weight's spine occupies, spread
#: every third column so no two spines share or neighbour a gap. Ten weights
#: (nine `WEIGHT_ORDER` + `term`), gaps after columns 1, 4, ... 28 -- all
#: interior to the 32-column array, clear of the dummy ring.
SPINE_GAP_STRIDE = 3
SPINE_GAP_BASE = 1
#: Y at which every per-weight spine leaves the array cell (issue #86, Part 2
#: of #81): the cell's OWN bottom edge, i.e. the dummy ring's footprint bottom
#: at `-UNIT_PITCH`.
#:
#: Part 1 (#85) stopped each spine at its own shallowest row trunk, which put
#: the ten exits at ten different, weight-dependent Y -- and left two of them
#: (`1` and `term`, one row each) stranded in the middle of the array with no
#: path out at all. Running every spine down to one common edge turns the
#: block-level route below into a straight Metal2 drop at a known Y instead of
#: ten special cases, and costs no area: the spine sits in an inter-column gap
#: it already occupies, and the array cell's bounding box is the dummy ring's.
SPINE_EXIT_Y = -UNIT_PITCH_Y

# --- block-level plate routing (issue #86, Part 2 of #81) ------------------ #
#: Width of a top-level Metal2/Metal3 route. Same via-landing-pad width the
#: spines and risers use, so one number covers "wide enough for a via" and
#: ">= metal2.width.1 / metal3.width.1" (both 280 nm) at once.
ROUTE_W = geo.VIA_SIDE + 2 * geo.VIA_METAL_MARGIN
#: Minimum centre-to-centre spacing between two DIFFERENT nets' parallel
#: routes: the full width plus `metal2.space.1`/`metal3.space.1` (280 nm).
ROUTE_SEP = ROUTE_W + 280
#: Centre-to-centre pitch of the horizontal Metal3 lanes, one per routed net.
LANE_PITCH = ROUTE_W + 300
#: Vertical clearance between the shallowest lane and the arrays' own bottom
#: edge. The lanes run UNDER both arrays, so they have to clear the lowest
#: thing either array draws -- the dummy ring's Metal4 -- by more than
#: `mim.space.1` for the one lane that carries a Metal4 via pad (the top-plate
#: down-stack), which is asserted rather than assumed below.
LANE_CLEARANCE = 2000

#: Clearances between the block's regions.
REGION_GAP = 2500
#: Gap between the top-plate switch cell and the comparator (`adc_block`
#: only), wider than `REGION_GAP` because FIVE top-level strap columns
#: (`topp`, `topn`, `vdd`, `vss`, `vcm`) have to fit in it side by side --
#: see the switch-cell rail tie's own docstring below for why the switch
#: cell's OWN `vdd`/`vss`/`vcm` are stitched to the decode banks in THIS
#: gap rather than in the far corridor past the comparator.
SWITCH_CMP_GAP = 6000
#: Pitch of the two Metal2 supply straps the comparator's own `vdd`/`vss`
#: reach the decode banks on (issue #378). It is the bridge's own 900 nm
#: rather than the 700 those columns used while they were Poly2, because
#: `metal2.space.1` (280 nm) is wider than `poly2.space.1` (240): at 900 the
#: two `geo.STRAP_W`-wide straps keep 500 nm of space, at 700 they would
#: keep 300 -- legal, but 20 nm over the rule instead of 220.
CMP_SUPPLY_PITCH = 900
GUARD_RING_W = 1400
GUARD_CLEARANCE = 1500
#: The analog-ring -> `vss`-trunk Metal2 strap's Via1 column, measured from
#: the trunk's left edge. 2 um sits the stitch's contact land inside the
#: trunk's drawn span with margin on both sides -- clear of the trunk's
#: left edge (where the decode banks' Metal1 bars land) and of anything the
#: trunk's own packed width carries -- while keeping the strap's riser
#: within `stitch_metal2`'s land-on-drawn-metal requirement. Same
#: threshold-plus-headroom discipline as `GUARD_CLEARANCE` above.
RING_STRAP_VIA_INSET = 2000
#: The net both substrate-tie guard rings are strapped to, and therefore the
#: net every NMOS body in this stream reports. NOT `nl.SUBSTRATE_NET`: since
#: issue #356 the rings are `Pplus`-marked and routed, so the pinned
#: extraction deck's own `tap_pplus` derivation claims them and
#: `connect_global` merges its synthesized `vsubs` global into the drawn
#: `vss` net. The stand-alone comparator cell draws no ring and reports
#: `vss` all the same: since DR-0049 its own `Pplus` tie strip is routed to
#: its labelled `vss` trunk, so `gen_comparator.build` passes `"vss"` too.
#: A ring is only one way to provide the tie -- see
#: `lib/netlist.SUBSTRATE_NET`.
SUBSTRATE_TIE_NET = "vss"
#: Analog-to-digital separation: the plan (Sec 2.4/3) asks for the guard
#: ring to occupy the boundary between the analog core and the SAR-logic
#: sequencer, with the blocks NOT abutting.
ANALOG_DIGITAL_GAP = 20000
#: Reserved footprint for the SAR-logic sequencer. It is NOT drawn: DR-0010
#: records that the sequencer and output register stay at rung 1 (ideal
#: XSPICE primitives). The reason that stands (DR-0052 Decision 3) is that
#: no 3.3 V standard-cell library has been shown usable for `sar_ctrl`
#: (area, power, timing, cell coverage and retarget cost are unmeasured;
#: nothing is re-targeted), so there is no transistor-level netlist to
#: place. Reserving and ringing the area is what this layout can honestly
#: do about DR-0008's isolation requirement; see README.md.
SAR_RESERVED_W = 120000
SAR_RESERVED_H = 40000
#: The reserve's other width floor: `full_ring.width() // SAR_RESERVED_W_RING_DIVISOR`,
#: so the reserve keeps pace with the analog ring it overhangs (DR-0043's "width
#: rule"). A named constant rather than an inline literal only so a feasibility
#: sweep can lower that floor per candidate by overriding it, the way
#: `area_feasibility.py` overrides `ARRAY_COLS` (`sar_reserve_fit.py`, issue
#: #1349); the shipped value is the literal the expression always carried.
SAR_RESERVED_W_RING_DIVISOR = 3


# --------------------------------------------------------------------------- #
# the block's netlist
# --------------------------------------------------------------------------- #


def block_subckt(subckts: dict[str, nl.Subckt]) -> None:
    """Add the block's own top-level `adc_top` subcircuit to `subckts`.

    `design/adc-top/adc_top.spice` is a *library*: it defines
    `adc_cdac_side` and `adc_tp_sw` but never instantiates them, because the
    ADC-level testbenches under `sim/adc-*/` do that themselves. This builds
    the SAME composition `sim/adc-enob-fft/testbench/tb_adc_enob_fft.spice`
    uses (DR-0014) -- two array sides and two per-side top-plate `V_cm`
    switches, both driven by ONE shared control net -- out of the parsed
    subcircuits' OWN port lists, so the block layout tracks the design file
    rather than a transcription of it.

    `sel_in` (each side's fourth-leg broadcast decode) and `tp_gn`
    (`adc_tp_sw`'s control) are each wired to the SAME single net across
    both `XSP`/`XSN` -- exactly like `vref`/`vcm`/`vss`/`vdd` -- because the
    testbench does (`se_sel_in_n`, `se_samp_tp_n`): both sides sample
    together by construction (`design/sar-logic/README.md`'s bus-width
    argument), and the whole point of DR-0014's shared-control top-plate
    switch is that side-to-side skew is a real, uncancellable term, not one
    manufactured here by routing two independent copies.
    """
    side = subckts["adc_cdac_side"]
    tp_sw = subckts["adc_tp_sw"]
    lines: list[list[str]] = []
    ports: list[str] = ["pinp", "pinn", "topp", "topn", "sel_in", "tp_gn",
                        "vref", "vcm", "vss", "vdd"]

    for tag in ("p", "n"):
        nets = []
        for port in side.ports:
            if port == "top":
                nets.append(f"top{tag}")
            elif port == "vin":
                nets.append(f"pin{tag}")
            elif port == "sel_in":
                nets.append("sel_in")
            elif port in ("vref", "vcm", "vss", "vdd"):
                nets.append(port)
            else:  # rel_256 / hi_256 / lo_256 / ...
                nets.append(f"{port}_{tag}")
                ports.append(f"{port}_{tag}")
        lines.append([f"XS{tag.upper()}", *nets, "adc_cdac_side"])

    for tag in ("p", "n"):
        nets = []
        for port in tp_sw.ports:
            if port == "top":
                nets.append(f"top{tag}")
            elif port == "gn":
                nets.append("tp_gn")
            else:  # vcm / vdd / vss
                nets.append(port)
        lines.append([f"XSW{tag.upper()}", *nets, "adc_tp_sw"])

    subckts["adc_top"] = nl.Subckt(
        name="adc_top", ports=ports, defaults={}, lines=lines
    )


# --------------------------------------------------------------------------- #
# common-centroid tiling
# --------------------------------------------------------------------------- #


def _bit_reverse(value: int, bits: int) -> int:
    out = 0
    for _ in range(bits):
        out = (out << 1) | (value & 1)
        value >>= 1
    return out


def centroid_tiling(
    cols: int, rows: int, groups: list[tuple[str, int]]
) -> dict[tuple[int, int], str]:
    """Assign every position of a `cols` x `rows` array to a weighted group,
    common-centroid and dispersed.

    The construction, and why it is common-centroid *by construction* rather
    than by inspection:

    1. Positions are taken in **centro-symmetric pairs**: position `(c, r)`
       is always paired with its 180-degree rotation `(cols-1-c, rows-1-r)`.
       Both members of a pair get the same group -- with exactly one
       exception, the single pair the two odd-count groups share (step 2) --
       so every EVEN-count group's centroid is the array's own centre
       exactly and cannot acquire a first-order gradient term at all.
       `cols * rows` is even and the
       centre falls between cells, so the pairing has no fixed point and
       every position is covered exactly once.
    2. Groups with an ODD unit count (here: the weight-1 position and
       DR-0011's terminating unit, one unit each) cannot own a whole pair.
       They are paired with **each other** -- one takes each half of a
       single centro-symmetric pair -- so the two odd groups' *combined*
       centroid is the array centre exactly.

       That combined centroid is the ONLY guarantee this construction makes
       about them. The pair they share is whichever pair step 3's
       bit-reversed deal happens to hand the shared pseudo-group; it is NOT
       forced to be the centre-most pair, so each odd group individually
       sits wherever that pair landed and its individual displacement is not
       bounded by half a pitch. For the array this file actually builds
       (32 x 16, `WEIGHT_ORDER` plus `term`) the shared pair is `(30, 7)` /
       `(1, 8)`: each odd group sits (14.5, 0.5) pitches -- (92.8, 4.3) um
       at `UNIT_PITCH` / `UNIT_PITCH_Y` -- off the array centre, in opposite
       directions.
       `sim/tests/test_layout_centroid_tiling.py` asserts both halves of
       this (combined centroid exact, individual offsets as measured), so
       neither can drift without a test failing.

       The residual is a `displacement x gradient x C_u` term against a
       ONE-unit weight: the weight-1 bit and DR-0011's terminating unit are
       the two smallest and least DNL-consequential positions in the array,
       which is why the deal is left alone rather than special-cased to hand
       the shared pseudo-group the centre-most pair.

       The shared pseudo-group is one pair wide, so an odd group contributes
       exactly one pair to the accounting however many units it declares:
       odd counts above 1 lose `count // 2` pairs and are refused (a
       `ValueError`, not a silently skewed centroid). Both odd groups here
       are single units, so the restriction never binds.
    3. Pairs are dealt to groups in a **bit-reversed** (van der Corput)
       order, and each group's share is spread evenly across that order, so
       a group's units are scattered over the whole array instead of
       clustering -- which is what cancels the higher-order (curvature)
       terms a pure centroid argument does not.

    Returns `{(col, row): group_name}` covering every position.
    """
    total = cols * rows
    if total % 2:
        raise ValueError("array must have an even number of positions")
    if sum(count for _, count in groups) != total:
        raise ValueError("group counts do not sum to the array size")

    odd = [name for name, count in groups if count % 2]
    if len(odd) > 2:
        raise ValueError(f"cannot pair more than two odd-count groups: {odd}")

    # Pseudo-groups measured in PAIRS. The two odd groups share one pair.
    pair_groups: list[tuple[str, int]] = []
    for name, count in groups:
        if name in odd:
            continue
        pair_groups.append((name, count // 2))
    if odd:
        pair_groups.append(("|".join(odd), 1))

    n_pairs = total // 2
    if sum(k for _, k in pair_groups) != n_pairs:
        raise ValueError("pair accounting does not close")

    # Spread each group's share evenly over the deal order (the classic
    # even-distribution trick: item i of a k-share sits at (i + 0.5)/k).
    deal: list[tuple[float, str, int]] = []
    for name, k in pair_groups:
        for i in range(k):
            deal.append(((i + 0.5) / k, name, i))
    deal.sort()

    # Bit-reversed order over the array's first half -- each entry is the
    # "low" member of one centro-symmetric pair.
    bits = max(1, (n_pairs - 1).bit_length())
    half = [(c, r) for r in range(rows // 2) for c in range(cols)]
    order = sorted(range(len(half)), key=lambda i: _bit_reverse(i, bits))

    assignment: dict[tuple[int, int], str] = {}
    for slot, (_, name, index) in enumerate(deal):
        c, r = half[order[slot]]
        partner = (cols - 1 - c, rows - 1 - r)
        if "|" in name:
            first, second = name.split("|")
            assignment[(c, r)] = first
            assignment[partner] = second
        else:
            assignment[(c, r)] = name
            assignment[partner] = name
        del index
    if len(assignment) != total:
        raise RuntimeError("tiling did not cover every position")
    return assignment


def top_plate_exit_x() -> int:
    """Array-cell-local X of the Metal5 top-plate mesh's own centre spine --
    the array's single top-plate terminal, and where `_route_cdac_plates`
    continues it down out of the cell."""
    return (ARRAY_COLS * UNIT_PITCH - UNIT_CAP_GAP) // 2


def draw_cdac_array(
    layout: kdb.Layout,
    layers: dict[tuple[int, int], int],
    name: str,
) -> tuple[kdb.Cell, dict[tuple[int, int], str], dict[str, kdb.Box]]:
    """Draw one side's tiled unit-capacitor array plus its dummy ring, the
    Metal5 top-plate mesh, and the per-weight BOTTOM-plate interconnect that
    ties every real unit of a weight onto ONE physical net (issue #85, Part 1
    of #81).

    The top plate really is one node across the whole side (DR-0011's
    top-plate sampling); the mesh is that physical net. Every REAL unit is now
    drawn as a recognised MiM device (`device=True`), so `klt extract` sees it
    as a `cap_mim_2f0_m4m5_noshield`: its top plate joins the mesh through the
    Via4 `device=True` adds, and its bottom plate joins its weight's net
    through the interconnect below. The dummy ring stays `device=False` --
    inert, floating geometry for edge matching only.

    The interconnect, entirely inside this cell (no route out to the decode
    banks -- that is #86):

    1. **Row trunks (Metal1).** For each row, one full-width Metal1 bar per
       weight PRESENT in that row, placed just below the row's routing
       channel and marching downward by `geo.TRUNK_PITCH` (a row uses at
       most six -- asserted -- of the ten weights, so the stack stays shallow
       and clears the row below). Metal1 does not interact with Metal4/
       FuseTop, so a trunk freely spans the full array width and runs under
       the row below's inert caps.
    2. **Per-unit risers.** `geo.draw_mim_bottom_riser` drops each real
       unit's Metal4 bottom plate onto its own (row, weight) trunk: through
       the landing tab's Via4 onto Metal5, down to a routing Metal4 patch in
       the channel below the row (`MIMTM.10` -- no Via3 may touch the
       plate, issue #1419), then Via3/Via2/Via1 on Metal3/Metal2.
    3. **Per-weight spines (Metal2).** One vertical Metal2 spine per weight, in
       a dedicated inter-column gap, landing a Via1 on every row's trunk for
       that weight -- which merges the per-row segments into ONE array-wide net
       -- and continuing down to `SPINE_EXIT_Y`, the cell's own bottom edge, so
       all ten present themselves at one known Y (issue #86).
    4. The ten spine boxes are RETURNED so the block-level routing can reach
       each weight's net without re-deriving geometry from the drawn cell.

    The top plate's own exit is the Metal5 mesh's centre spine, which reaches
    down to `-UNIT_CAP_GAP`; `_route_cdac_plates` continues it out of the cell
    to `topp`/`topn`.
    """
    cell = layout.create_cell(name)
    groups = [(str(w), w) for w in WEIGHT_ORDER] + [("term", 1)]
    assignment = centroid_tiling(ARRAY_COLS, ARRAY_ROWS, groups)
    group_order = [str(w) for w in WEIGHT_ORDER] + ["term"]
    group_index = {g: i for i, g in enumerate(group_order)}

    # Real units, drawn as recognised MiM devices. Keep each `MimCap` so its
    # riser can be wired onto the right trunk below.
    caps: dict[tuple[int, int], geo.MimCap] = {}
    plates: list[kdb.Box] = []
    for (c, r), _group in sorted(assignment.items()):
        cap = geo.draw_mim_cap(
            cell, layers, c * UNIT_PITCH, r * UNIT_PITCH_Y,
            UNIT_CAP_NM, UNIT_CAP_NM, device=True,
        )
        caps[(c, r)] = cap
        plates.append(cap.plate)

    # Full dummy ring: one extra tile all the way round, identical drawn
    # geometry (same MiM stack, same size, same landing tab), electrically
    # floating -- so an edge unit sees the same local etch/stress
    # environment as an interior one
    # (`layout/floorplan-matching-plan.md` Sec 1.3). Kept `device=False`:
    # `CAP_MK` only (`MIMTM.7`, issue #1404), no `MIM_L_MK`, no Via4, no
    # bottom-plate riser, so it is not a device and is unconnected.
    for c in range(-1, ARRAY_COLS + 1):
        for r in range(-1, ARRAY_ROWS + 1):
            if 0 <= c < ARRAY_COLS and 0 <= r < ARRAY_ROWS:
                continue
            geo.draw_mim_cap(
                cell, layers, c * UNIT_PITCH, r * UNIT_PITCH_Y,
                UNIT_CAP_NM, UNIT_CAP_NM,
            )

    # -- per-weight bottom-plate interconnect ---------------------------- #
    metal1 = layers[geo.L_METAL1]
    metal2 = layers[geo.L_METAL2]
    via1 = layers[geo.L_VIA1]
    foot_w, _foot_h = geo.mim_footprint(UNIT_CAP_NM, UNIT_CAP_NM)
    trunk_x0 = 0
    trunk_x1 = (ARRAY_COLS - 1) * UNIT_PITCH + foot_w

    # 1: one full-width Metal1 trunk per (row, weight present in that row).
    trunks: dict[tuple[int, str], kdb.Box] = {}
    for r in range(ARRAY_ROWS):
        present = sorted(
            {g for (c, rr), g in assignment.items() if rr == r},
            key=lambda g: group_index[g],
        )
        assert len(present) <= 6, (
            f"row {r} has {len(present)} weights; trunk stack budget is 6"
        )
        for track, g in enumerate(present):
            ty = r * UNIT_PITCH_Y - TRUNK_TRACK0_DROP - track * geo.TRUNK_PITCH
            trunks[(r, g)] = kdb.Box(
                trunk_x0, ty - geo.TRUNK_H // 2, trunk_x1, ty + geo.TRUNK_H // 2
            )
            cell.shapes(metal1).insert(trunks[(r, g)])

    # 2: one riser per real unit, onto its own (row, weight) trunk.
    for (c, r), g in assignment.items():
        geo.draw_mim_bottom_riser(cell, layers, caps[(c, r)], trunks[(r, g)])

    # 3+4: one Metal2 spine per weight, tying every row's trunk onto one net,
    # and running on down to the cell's own bottom edge (`SPINE_EXIT_Y`) so all
    # ten leave at one known Y for the block-level route (issue #86).
    spines: dict[str, kdb.Box] = {}
    for g in group_order:
        rows_with_g = [r for r in range(ARRAY_ROWS) if (r, g) in trunks]
        gap_col = SPINE_GAP_BASE + SPINE_GAP_STRIDE * group_index[g]
        x = gap_col * UNIT_PITCH + foot_w + geo.MIM_M4_SPACE // 2
        y0 = min(trunks[(r, g)].bottom for r in rows_with_g)
        assert SPINE_EXIT_Y <= y0, (
            f"spine exit {SPINE_EXIT_Y} is above weight {g}'s own lowest trunk "
            f"at {y0} -- the spine would not reach the cell edge"
        )
        y0 = SPINE_EXIT_Y
        y1 = max(trunks[(r, g)].top for r in rows_with_g)
        spine = kdb.Box(x - SPINE_W // 2, y0, x + SPINE_W // 2, y1)
        cell.shapes(metal2).insert(spine)
        for r in rows_with_g:
            cy = trunks[(r, g)].center().y
            cell.shapes(via1).insert(
                kdb.Box(
                    x - geo.VIA_SIDE // 2, cy - geo.VIA_SIDE // 2,
                    x + geo.VIA_SIDE // 2, cy + geo.VIA_SIDE // 2,
                )
            )
        spines[g] = spine

    # Top-plate mesh (Metal5): one horizontal strap per array row plus one
    # vertical spine on the array's own electrical centre, so the path from
    # any unit to the centre is short and the two sides are drawn
    # identically (plan Sec 1.4: shortest practical path from the electrical
    # centre, no daisy-chain). The dummy ring is deliberately NOT joined.
    metal5 = layers[geo.L_METAL5]
    strap = 800
    x_lo = min(p.left for p in plates)
    x_hi = max(p.right for p in plates)
    for r in range(ARRAY_ROWS):
        # On the plate centre, where `draw_mim_cap` puts the top-plate Via4:
        # the plate starts one landing tab above the unit's own origin.
        y = r * UNIT_PITCH_Y + geo.MIM_M4_LANDING + UNIT_CAP_NM // 2
        row_strap = kdb.Box(x_lo, y - strap // 2, x_hi, y + strap // 2)
        # Same-layer overlap alone merges, so neither DRC nor LVS notices a
        # strap that only clips a unit's Via4 pad (PR #1458 review).
        for (c, row), cap in caps.items():
            assert row != r or (
                row_strap.bottom <= cap.top_pad.bottom
                and cap.top_pad.top <= row_strap.top
            ), f"row {r} strap {row_strap} does not enclose unit {c}'s pad {cap.top_pad}"
        cell.shapes(metal5).insert(row_strap)
    x_centre = top_plate_exit_x()
    cell.shapes(metal5).insert(
        kdb.Box(
            x_centre - strap,
            -UNIT_CAP_GAP,
            x_centre + strap,
            (ARRAY_ROWS - 1) * UNIT_PITCH_Y + _foot_h + UNIT_ROW_GAP,
        )
    )
    return cell, assignment, spines


# --------------------------------------------------------------------------- #
# block-level CDAC plate routing (issue #86, Part 2 of #81)
# --------------------------------------------------------------------------- #


def _pick_column(
    preferred: int,
    lo: int,
    hi: int,
    taken: list[int],
    sep: int = ROUTE_SEP,
    step: int = 100,
) -> int:
    """The X nearest `preferred`, inside `[lo, hi]`, at least `sep` from every
    column already in `taken`.

    Searched rather than hand-picked, for the same reason `_clear_offset` and
    the `bridge_y0` loop below search: a top-level route is drawn OUTSIDE any
    `Channel`, so nothing downstream would notice two differently-named nets'
    columns landing on top of each other -- and a Metal2-over-Metal2 touch is a
    merged net `klt lvs` reports, not a DRC violation. This file's own history
    has that failure twice already, one metal level down.
    """
    span = max(hi - lo, 0)
    for k in range(span // step + 2):
        for candidate in dict.fromkeys((preferred + k * step, preferred - k * step)):
            if not lo <= candidate <= hi:
                continue
            if all(abs(candidate - t) >= sep for t in taken):
                return candidate
    raise RuntimeError(
        f"no free route column near x={preferred} inside {lo}..{hi} "
        f"({len(taken)} columns already placed, {sep} nm apart minimum)"
    )


def _via(
    cell: kdb.Cell, layers: dict[tuple[int, int], int], layer: tuple[int, int],
    x: int, y: int,
) -> kdb.Box:
    """One square via of the block's standard `geo.VIA_SIDE`, centred at
    `(x, y)`."""
    half = geo.VIA_SIDE // 2
    box = kdb.Box(x - half, y - half, x + half, y + half)
    cell.shapes(layers[layer]).insert(box)
    return box


def _route_cdac_plates(
    top: kdb.Cell,
    layers: dict[tuple[int, int], int],
    array_cell: kdb.Cell,
    array_x: dict[str, int],
    array_spines: dict[str, dict[str, kdb.Box]],
    array_y: int,
    banks: dict[str, place.PlacedBlock],
    bank_y: dict[str, int],
    switch: place.PlacedBlock,
    switch_x: int,
    assignment: dict[tuple[int, int], str],
) -> list[nl.Device]:
    """Wire both CDAC arrays' plates to the rest of the block, and return the
    1024 unit capacitors as `nl.Device`s for the LVS reference.

    WHAT HAS TO BE JOINED
    ---------------------
    Issue #85 left each array electrically self-contained: 512 real units per
    side on ONE Metal5 top-plate mesh and TEN disjoint Metal2 bottom-plate
    spines, none of which reach anything outside the array cell. `klt extract`
    saw exactly that -- two unnamed 512-device top nets and twenty unnamed
    bottom nets. This joins all twenty-two to the nets the schematic names:

    * each weight's spine -> that side's decode-bank trunk for the SAME
      internal node the T-gates share (`XS<P|N>.X<w>.bp`);
    * each side's single terminating unit's spine -> the shared `vcm` rail
      (DR-0011's 512th position, fixed to V_cm and never switched);
    * each side's top-plate mesh -> `topp`/`topn`, the nets the top-plate
      `V_cm` switches already drive.

    WHY THIS IS A METAL2/METAL3 ROUTE AND NOT THE FILE'S USUAL METAL1/POLY2
    ----------------------------------------------------------------------
    Every other top-level tie in this file (`geo.stitch`, the `vdd`/`vss`/`vcm`
    bridge) is a Metal1 trunk plus a Poly2 strap, because when they were drawn
    the extraction deck exposed ONE metal level. That constraint is gone at
    this repo's pinned commit (Metal1-Metal5 / Via1-Via4, klayout-tools
    #220/#238) and `geometry.draw_mim_bottom_riser` already relies on its
    replacement: **Metal2 crosses Metal1 with no connectivity at all**, so a
    Metal2 route may run straight over a decode bank's device row and over
    every trunk in its channel, and touches exactly the one trunk it drops a
    Via1 onto.

    That turns what the two-layer model would make a hard floorplan problem
    (side P's array sits at the TOP of the block while side P's decode bank
    sits at the BOTTOM, with side N's full-width transistor row physically in
    between) into an ordinary two-layer channel route, and it costs no area:
    the whole band between the decode banks and the arrays carries no Metal2
    or Metal3 whatsoever, so the lanes are drawn into space the block already
    occupies. No `escape` corridor is widened and no region gap is grown.

    THE CONSTRUCTION
    ----------------
    Twenty-two nets, each drawn as one "Z":

    1. a **vertical Metal2 drop** at the source's own X -- the spine's, which
       `SPINE_EXIT_Y` has already brought to the array cell's bottom edge;
    2. a **horizontal Metal3 lane** at a Y unique to that net;
    3. a **vertical Metal2 rise/drop** at a landing X inside the target Metal1
       trunk, ending in one Via1.

    Lanes are Metal3 and verticals are Metal2, so a vertical crossing a foreign
    lane carries no connectivity and the twenty-two routes need no ordering
    argument at all: correctness reduces to two independent, checked conditions
    -- every lane has its own Y (`LANE_PITCH`), and every vertical has its own
    X (`_pick_column`, which searches and raises). The top plate's source end
    additionally steps Metal5 -> Via4 -> Metal4 -> Via3 -> Metal3 down onto its
    lane; its lone Metal4 pad is asserted clear of the arrays' own Metal4 by
    `mim.space.1`.
    """
    metal2 = layers[geo.L_METAL2]
    metal3 = layers[geo.L_METAL3]
    metal4 = layers[geo.L_METAL4]
    metal5 = layers[geo.L_METAL5]

    half = ROUTE_W // 2
    group_order = [str(w) for w in WEIGHT_ORDER] + ["term"]
    array_bottom = array_y + array_cell.bbox().bottom

    # One lane per routed net. The top-plate lane of each side is deliberately
    # LAST (deepest): it is the only one carrying a Metal4 via pad, and depth
    # is what buys that pad its `mim.space.1` clearance from the array above.
    wires = [(tag, g) for tag in ("p", "n") for g in [*group_order, "top"]]
    lane_top = array_bottom - LANE_CLEARANCE
    lane_y = {wire: lane_top - i * LANE_PITCH for i, wire in enumerate(wires)}

    # -- 1: the source columns, which are fixed by where the spines are ----- #
    columns: list[int] = []
    src_x: dict[tuple[str, str], int] = {}
    for tag in ("p", "n"):
        for g in group_order:
            x = array_x[tag] + array_spines[tag][g].center().x
            src_x[(tag, g)] = x
            columns.append(x)
        src_x[(tag, "top")] = array_x[tag] + top_plate_exit_x()
    ordered = sorted(columns)
    for a, b in zip(ordered, ordered[1:]):
        if b - a < ROUTE_SEP:
            raise RuntimeError(
                f"two array spines exit {b - a} nm apart at x={a}/{b}, under "
                f"the {ROUTE_SEP} nm route pitch -- widen SPINE_GAP_STRIDE"
            )

    # -- 2: the target trunks, in top-level coordinates -------------------- #
    target: dict[tuple[str, str], kdb.Box] = {}
    for tag in ("p", "n"):
        for weight in WEIGHT_ORDER:
            net = f"XS{tag.upper()}.X{weight}.bp"
            target[(tag, str(weight))] = banks[tag].trunks[net].moved(0, bank_y[tag])
        target[(tag, "term")] = banks[tag].trunks["vcm"].moved(0, bank_y[tag])
        target[(tag, "top")] = switch.trunks[f"top{tag}"].moved(switch_x, array_y)

    # -- 3: the landing columns, searched inside their own trunk ----------- #
    dst_x: dict[tuple[str, str], int] = {}
    for wire in wires:
        trunk = target[wire]
        tag, g = wire
        # The two sides' decode banks are drawn identically, so their trunks
        # sit at identical X: nudge the two sides' landings apart up front so
        # the search normally succeeds on its first candidate.
        bias = -6000 if tag == "p" else 6000
        preferred = trunk.center().x + (0 if g == "top" else bias)
        x = _pick_column(
            preferred, trunk.left + ROUTE_W, trunk.right - ROUTE_W, columns
        )
        dst_x[wire] = x
        columns.append(x)

    # -- 4: draw ------------------------------------------------------------ #
    for wire in wires:
        tag, g = wire
        y = lane_y[wire]
        x_a, x_b = src_x[wire], dst_x[wire]
        trunk = target[wire]

        if g == "top":
            # Metal5 down from the mesh's own centre spine, then the via stack
            # onto this net's Metal3 lane. The drop's top edge is `array_y`,
            # i.e. `UNIT_CAP_GAP` INSIDE the mesh spine's own bottom edge
            # rather than abutting it -- an overlap, not a shared edge.
            top.shapes(metal5).insert(
                kdb.Box(x_a - half, y - half, x_a + half, array_y)
            )
            _via(top, layers, geo.L_VIA4, x_a, y)
            top.shapes(metal4).insert(
                kdb.Box(x_a - half, y - half, x_a + half, y + half)
            )
            if array_bottom - (y + half) < geo.MIM_M4_SPACE:
                raise RuntimeError(
                    f"top-plate Metal4 via pad at y={y} is "
                    f"{array_bottom - (y + half)} nm from the array's own "
                    f"Metal4 at {array_bottom}, under mim.space.1 "
                    f"({geo.MIM_M4_SPACE}) -- deepen its lane"
                )
            _via(top, layers, geo.L_VIA3, x_a, y)
        else:
            # Straight Metal2 drop from the spine's exit at the array's own
            # bottom edge; overlap it by a full route width rather than abut.
            top.shapes(metal2).insert(
                kdb.Box(x_a - half, y - half, x_a + half, array_bottom + ROUTE_W)
            )
            _via(top, layers, geo.L_VIA2, x_a, y)

        top.shapes(metal3).insert(
            kdb.Box(min(x_a, x_b) - half, y - half, max(x_a, x_b) + half, y + half)
        )
        _via(top, layers, geo.L_VIA2, x_b, y)

        ty = trunk.center().y
        top.shapes(metal2).insert(
            kdb.Box(x_b - half, min(y, ty) - half, x_b + half, max(y, ty) + half)
        )
        landing = _via(top, layers, geo.L_VIA1, x_b, ty)
        if not trunk.contains(landing.p1) or not trunk.contains(landing.p2):
            raise RuntimeError(
                f"Via1 for {tag}/{g} at {landing} is not inside its own trunk "
                f"{trunk} -- it would land on whatever else is at that track"
            )

    # -- 5: the capacitors, as devices for the LVS reference ---------------- #
    # Constructed here, one per REAL drawn unit, NOT taken from the flattened
    # schematic: `adc_cdac_side` models each weight as ONE lumped capacitor of
    # the whole weight's area (its own comment says why -- 1022 unit cells
    # would multiply simulation cost and change no number), while the layout
    # draws `m` unit-size caps in parallel. Both are the same capacitance and
    # neither is the other's device list, so the reference has to state the
    # DRAWN one.
    caps: list[nl.Device] = []
    for tag in ("p", "n"):
        for (c, r), g in sorted(assignment.items()):
            caps.append(
                nl.Device(
                    kind="cap",
                    path=f"XS{tag.upper()}.CU{c}_{r}",
                    nets=(
                        f"top{tag}",
                        "vcm" if g == "term" else f"XS{tag.upper()}.X{g}.bp",
                    ),
                    params={"w": UNIT_CAP_NM * 1e-9, "l": UNIT_CAP_NM * 1e-9},
                )
            )
    return caps


# --------------------------------------------------------------------------- #
# the block
# --------------------------------------------------------------------------- #


def _clear_offset(
    fixed: list[tuple[str, kdb.Box]],
    movable: list[tuple[str, kdb.Box]],
    base_y: int,
    span: int = 12,
) -> int:
    """Pick a Y placement for a movable block whose top-level straps do not
    collide with any already-placed block's straps.

    Straps are horizontal Metal1 bars at whatever track Y their own block's
    channel packer chose, all running to one corridor, so two blocks in the
    same row can collide. Tries `base_y` first, then +/- multiples of the
    trunk pitch. Raises rather than returning a colliding placement.
    """
    clearance = geo.TRUNK_H + 230
    candidates = [base_y] + [
        base_y + sign * k * geo.TRUNK_PITCH
        for k in range(1, span + 1)
        for sign in (1, -1)
    ]
    for candidate in candidates:
        ok = True
        for net_a, box_a in fixed:
            for net_b, box_b in movable:
                if net_a == net_b:
                    continue
                lo = box_b.bottom + candidate
                hi = box_b.top + candidate
                if hi + clearance > box_a.bottom and lo - clearance < box_a.top:
                    ok = False
                    break
            if not ok:
                break
        if ok:
            return candidate
    raise RuntimeError("no collision-free Y offset found for the strapped block")


#: Width of the Metal1 bar that ties the digital region's substrate ring to
#: the analog one. Both are tie rings, not rails -- they carry substrate
#: leakage, not supply current -- so this is sized for `metal1.width.1` plus
#: a lot of margin rather than from a current density. The same width straps
#: the analog ring to decode bank P's substrate-tie strip.
RING_STRAP_W = 1000

# --- block-edge pins (issue #1382) ------------------------------------------ #
#: Depth of an edge pin's Metal2 pad, measured in from the block boundary.
#: Deeper than the whole guard-ring band on that edge (1.4 um of ring plus
#: its 0.16 um `Pplus` margin), so a connection landed from outside meets one
#: uninterrupted Metal2 rectangle before it reaches anything below Metal2.
PIN_PAD_DEPTH = 2000
#: Along-edge size of a signal pad, and the pitch the west-end pads sit at:
#: 400 nm of Metal2 between neighbours against `metal2.space.1`'s 280.
PIN_PAD_W = 1600
WEST_PAD_PITCH = 2000
#: Along-edge size of the two supply pads. Wider than a signal pad because
#: a parent lands a rail on them, not one route.
SUPPLY_PAD_W = 3000
#: The west-end analog pins, ordered south to north along the edge. Entry
#: `k` puts its Via1 column `WEST_VIA_INSET0 + k * WEST_VIA_INSET_STEP` in
#: from the ringed core's west boundary and its pad `WEST_PAD_Y0 +
#: k * WEST_PAD_PITCH` above its own bank's row baseline, so the pad order
#: and the column order agree -- which is what makes the L-shaped straps
#: crossing-free: a strap's horizontal leg never reaches a later pin's
#: vertical leg (it stops at its own, more westerly, column), and a later
#: pin's horizontal leg runs above every earlier leg's vertical leg (every
#: pad is north of its own trunk). `geo.assert_metal2_clear` re-checks the
#: result against every Metal2 shape in the block either way.
WEST_ANALOG_PINS: tuple[tuple[str, int], ...] = (("vref", 0), ("vcm", 1), ("pinp", 2))
WEST_VIA_INSET0 = 1000
WEST_VIA_INSET_STEP = 1000
WEST_PAD_Y0 = -8000
#: `pinn` is `pinp` carried into bank N: the same entry, the same offsets,
#: and a bank that is the identical cell one bank pitch higher -- so its
#: route is `pinp`'s translated, not re-derived (asserted below, and the
#: stated P/N symmetry of the input routes).
WEST_PINN_ENTRY = 2
#: Which decode bank carries each west-end pin's trunk.
WEST_TRUNK_BANK = {"pinp": "p", "pinn": "n", "vcm": "p", "vref": "p"}
#: How much a continued trunk overlaps the trunk it continues (an overlap,
#: not a shared edge -- the same discipline `_route_cdac_plates` applies to
#: its drops). How far it reaches past its Via1 column is
#: `Channel.extend_span`'s own 300 nm.
TRUNK_OVERLAP = 1000
#: Pitch of the south-edge pin field. Each bank-fed member sits a whole
#: number of pitches west of the `vdd` far-hop column, the easternmost Metal2
#: in the decode banks; the comparator's outputs sit the same pitch apart
#: west of the east end of `doutb`'s trunk.
SOUTH_PIN_PITCH = 6000
SOUTH_SUPPLY_PITCHES = {"vdd": 2, "vss": 1}
SOUTH_CMPCLK_PITCHES = 3
#: Nets whose pin label moves out of the decode banks to a block-edge pad.
WEST_UNLABELLED = frozenset(WEST_TRUNK_BANK)
#: Nets whose pin label moves out of the comparator to a south-edge pad.
SOUTH_CMP_PINS = ("cmpclk", "dout", "doutb")


def _strap_guard_rings(
    top: kdb.Cell,
    layers: dict[tuple[int, int], int],
    core: kdb.Box,
    notch: kdb.Box,
    digital_box: kdb.Box,
    vss_trunk: kdb.Box,
    bank_strips: dict[str, kdb.Box],
) -> None:
    """Route both substrate-tie rings into the block's own `vss` island.

    Four pieces, because the rings sit at opposite ends of
    `ANALOG_DIGITAL_GAP` with nothing between them, and because the decode
    banks' substrate-tie strips (DR-0049, issue #885) have no in-cell
    connection of their own:

    1. **Digital ring -> analog ring**, a plain Metal1 bar up the empty
       analog/digital separation strip. Nothing is drawn there (that is what
       the separation is for), so this needs no riser: Metal1 to Metal1.
    2. **Analog ring -> each bank's substrate-tie strip**, one plain Metal1
       bar from the ring's left Metal1 band out to the strip's own Metal1
       bar. The banks draw their strips with `place.draw_devices(...,
       subtie_via="ring")`: their rows are too dense in drop risers (shared
       source/drain buses) to admit a Poly2 stitch corridor anywhere, so
       the strip carries no riser and this bar IS its connection. Metal
       over tie diffusion contacts nothing on its own -- only a drawn
       `Contact` couples metal to `Comp` -- so the bar may cross the ring's
       diffusion freely, which is exactly the property that made the old
       hop's Metal1 tab necessary for a Poly2 riser and unnecessary here.
    3. **Analog ring -> decode bank P's `vss` trunk**, one Metal2 strap
       (`geo.stitch_metal2`), landing a Via1 on the ring's bottom Metal1
       band and a second on the labelled trunk. It used to be a Poly2 riser
       on a stitch column threaded between the bank's drop risers; no such
       column survives the strips' diffusion spanning the rows and the
       cross-bank bridge risers saturating the escape zone at their 1000 nm
       pitch. Metal2 has neither hazard -- it crosses diffusion, Poly2 and
       foreign Metal1 without connecting to any of them, which is why the
       comparator's own supply straps went Metal2 in issue #378.
    """
    analog_m1, analog_hole = geo.guard_ring_metal1_annulus(core, GUARD_RING_W)
    digital_m1, _ = geo.guard_ring_metal1_annulus(digital_box, GUARD_RING_W)

    # 1. digital ring -> analog ring: a vertical Metal1 bar up the empty
    # strip between the digital ring and the notch-floor bar of the analog
    # ring (the reserve sits IN the notch, above its floor).
    floor_m1 = geo.notched_ring_floor_metal1(notch, GUARD_RING_W)
    strap_x = (
        max(floor_m1.left, digital_m1.left) + min(floor_m1.right, digital_m1.right)
    ) // 2
    top.shapes(layers[geo.L_METAL1]).insert(
        kdb.Box(
            strap_x - RING_STRAP_W // 2,
            floor_m1.top - RING_STRAP_W,
            strap_x + RING_STRAP_W // 2,
            digital_m1.bottom + RING_STRAP_W,
        )
    )

    # 2. analog ring -> each bank's substrate-tie strip: one horizontal
    #    Metal1 bar per strip, from the ring's LEFT Metal1 band (which spans
    #    the ring's full height, so every strip's Y lands on it) out to the
    #    strip's own bar, overlapping it by RING_STRAP_W so the two merge.
    #    No cut is drawn anywhere along it.
    if not bank_strips:
        raise RuntimeError(
            "no bank substrate-tie strips to strap -- the analog ring "
            "would be left on no net"
        )
    band_x0 = analog_m1.left + GUARD_RING_W // 2
    for tag, strip in sorted(bank_strips.items()):
        top.shapes(layers[geo.L_METAL1]).insert(
            kdb.Box(
                band_x0,
                strip.bottom,
                strip.left + RING_STRAP_W,
                strip.top,
            )
        )

    # 3. analog ring -> bank P's `vss` trunk: one Metal2 strap down to the
    #    ring's BOTTOM Metal1 band, with a Via1 on each end.
    band = kdb.Box(
        analog_m1.left,
        analog_m1.bottom,
        analog_m1.right,
        analog_hole.bottom,
    )
    x = vss_trunk.left + RING_STRAP_VIA_INSET
    geo.stitch_metal2(top, layers, x, [band, vss_trunk])


def _um(*values: int) -> list[float]:
    """Coordinates in um at this layout's dbu, rounded to the nm they are
    drawn on (for the pin manifest)."""
    return [round(v * geo.DBU_UM, 3) for v in values]


def _box_um(box: kdb.Box) -> list[float]:
    return _um(box.left, box.bottom, box.right, box.top)


def _south_reach_column(
    metal2: kdb.Region, trunk: kdb.Box, preferred: int, south: int
) -> int | None:
    """The X nearest `preferred` at which a `PIN_STRAP_W` Metal2 strap with
    one Via1 on `trunk`'s centre line could run from `trunk` straight down
    to the block's south boundary without touching any drawn Metal2.

    COMPUTED, NOT DRAWN. It answers, for every pin this block still keeps as
    an interior label, the question an integrator's abstract will be asked:
    can that net be reached from the edge the digital logic sits beside? A
    yes is a column with a length; a `None` is reported as one, never
    smoothed over. The Via1 must sit inside `trunk`, and the whole strap
    plus its cut must keep `geo.PIN_METAL2_CLEARANCE` from every Metal2
    shape in the block -- which also clears every existing Via, since each
    of them sits under Metal2 of its own.

    Same search shape as `_pick_column` (outward from the preferred column,
    first clear candidate wins), against regions instead of a list of taken
    columns because what blocks a strap here is the landing columns and
    supply straps that already cross this band. Columns are sampled on a
    200 nm grid around the preferred one, snapped to the manufacturing
    grid, so a `None` means "none on that grid" -- which is what a later
    strap would have to be drawn on.
    """
    half = geo.PIN_STRAP_W // 2
    lo = trunk.left + geo.VIA_SIDE // 2
    hi = trunk.right - geo.VIA_SIDE // 2
    clearance = geo.PIN_METAL2_CLEARANCE
    top_y = trunk.center().y + half
    for k in range((hi - lo) // 200 + 2):
        for candidate in dict.fromkeys(
            (geo.snap(preferred + k * 200), geo.snap(preferred - k * 200))
        ):
            if not lo <= candidate <= hi:
                continue
            probe = kdb.Region(
                kdb.Box(
                    candidate - half - clearance, south,
                    candidate + half + clearance, top_y + clearance,
                )
            )
            if (metal2 & probe).is_empty():
                return candidate
    return None


def _route_edge_pins(
    top: kdb.Cell,
    layers: dict[tuple[int, int], int],
    *,
    core: kdb.Box,
    banks: dict[str, place.PlacedBlock],
    bank_ys: dict[str, int],
    comparator_info: dict | None,
    cmp_origin: tuple[int, int] | None,
    far_x: int,
) -> dict:
    """Put the block's interface where an integrator can reach it, and
    return the pin manifest `main()` writes beside `area.json`.

    The request (issue #1382, from `gf180-tiny10-mcu`): a block 3.8 times
    longer than it is tall is placed with its analog nets entering at ONE
    SHORT END, so the input switches and the V_CM generator sit beside that
    end, and with the comparator's clock and outputs leaving the LONG SIDE
    the digital logic sits beside. Before this, `pinp`/`pinn` were labels in
    the middle of two 532 um decode banks and `cmpclk`/`dout`/`doutb` were
    labels 55 um inside the block.

    WEST END -- `vref`, `vcm`, `pinp`, `pinn`. Each pin's decode-bank trunk
    is continued west along its own track to a Via1 column, and from there a
    Metal2 L carries it over the guard ring to a pad flush with the
    boundary. The continuation is a TOP-LEVEL Metal1 bar overlapping the
    trunk, not a `Channel.extend_drawn` inside the bank cell: the bank cells
    -- and the `area.json` figures measured from their bounding boxes -- do
    not move, and `Channel.extend_span` still makes the track-mate
    assertion that governs an in-cell extension. The strip between the ring
    and the banks' west edge is empty except for the two `vss` ring-to-strip
    bars and one Metal2 `vss` strap at x = 2 um, all of which the straps
    cross or clear on Metal2 without a cut.

    Why the Via columns fan out eastward as the pads rise: see
    `WEST_ANALOG_PINS`. `pinn` is `pinp`'s route one bank pitch higher, and
    that is ASSERTED on the drawn shapes rather than argued -- the two input
    nets leave the block through the same geometry, so the routing adds the
    same load to each. What is NOT symmetric is stated in `../README.md`:
    the surroundings each copy sits in.

    SOUTH SIDE -- `vdd`, `vss`, and (in `adc_block`) `cmpclk`, `dout`,
    `doutb`. One straight Metal2 drop per pin from a Via1 on its trunk to a
    pad on the south boundary. The supplies land on decode bank P's own rail
    trunks, the island every other sub-block is strapped to; the comparator
    pins land on the comparator's trunks and cross nothing but lower layers
    on their way out (the band east of the decode banks and south of the
    comparator is empty). No pad moves the outline: the block's bounding box
    before and after is asserted equal.

    Everything drawn here is checked against every Metal2 shape already in
    the block (`geo.assert_metal2_clear`), and every pin the block still
    keeps as an interior label gets a computed south-edge reach column
    (`_south_reach_column`) so "reachable" is a number, not a phrase.
    """
    outline_before = top.bbox()
    west, south = outline_before.left, outline_before.bottom
    # `merged()`, not the bare region: a Region built from a shape iterator
    # is LAZY and would otherwise pull in the very shapes it is meant to
    # be the "before" of, the first time the clearance check reads it.
    metal2_before = kdb.Region(top.begin_shapes_rec(layers[geo.L_METAL2])).merged()
    groups: list[tuple[str, list[kdb.Box]]] = []
    pins: list[dict] = []
    ring_labels: list[dict] = []
    totals = {"Metal1": 0, "Metal2": 0}
    input_routes: dict[str, list[tuple[tuple[int, int], kdb.Box]]] = {}
    half_via = geo.VIA_SIDE // 2

    def union_area(boxes: list[kdb.Box]) -> int:
        union = kdb.Region()
        for box in boxes:
            union.insert(box)
        return union.merged().area()

    # -- west end: the analog inputs and references ---------------------- #
    for net, entry in (*WEST_ANALOG_PINS, ("pinn", WEST_PINN_ENTRY)):
        tag = WEST_TRUNK_BANK[net]
        via_x = core.left + WEST_VIA_INSET0 + entry * WEST_VIA_INSET_STEP
        pad_y = bank_ys[tag] + WEST_PAD_Y0 + entry * WEST_PAD_PITCH
        channel = banks[tag].channel
        grown = channel.extend_span(net, via_x).moved(0, bank_ys[tag])
        current = channel.trunks()[net].moved(0, bank_ys[tag])
        bar = kdb.Box(
            grown.left, current.bottom, current.left + TRUNK_OVERLAP, current.top
        )
        top.shapes(layers[geo.L_METAL1]).insert(bar)
        totals["Metal1"] += bar.area()
        pad = kdb.Box(
            west, pad_y - PIN_PAD_W // 2, west + PIN_PAD_DEPTH, pad_y + PIN_PAD_W // 2
        )
        drawn = geo.draw_edge_pin(top, layers, net, pad, grown, via_x)
        via = kdb.Box(
            via_x - half_via, grown.center().y - half_via,
            via_x + half_via, grown.center().y + half_via,
        )
        if not bar.contains(via.p1) or not bar.contains(via.p2):
            raise RuntimeError(
                f"west pin {net!r}: Via1 at {via} is not inside the Metal1 "
                f"continuation {bar} -- it would land on whatever the bank "
                "draws at that track"
            )
        groups.append((net, drawn))
        totals["Metal2"] += union_area(drawn)
        input_routes[net] = [
            (geo.L_METAL1, bar), (geo.L_VIA1, via),
            *[(geo.L_METAL2, box) for box in drawn],
            (geo.L_METAL2_LABEL, kdb.Box(pad.center(), pad.center())),
        ]
        pins.append(
            {
                "name": net,
                "edge": "west",
                "use": "analog input" if net in ("pinp", "pinn") else "reference",
                "layer": "36/0",
                "pad_um": _box_um(pad),
                "label_um": _um(pad.center().x, pad.center().y),
                "via_um": _um(via.center().x, via.center().y),
                "lands_on": f"{channel.cell.name} `{net}` trunk",
                "trunk_continuation_um": _box_um(bar),
                "strap_um": [_box_um(box) for box in drawn[1:]],
                "vias": 1,
            }
        )

    # -- south side: the supplies, and the comparator's clock and outputs -- #
    def south_pin(
        net: str, trunk: kdb.Box, via_x: int, width: int, use: str, lands_on: str
    ) -> None:
        pad = kdb.Box(via_x - width // 2, south, via_x + width // 2, south + PIN_PAD_DEPTH)
        drawn = geo.draw_edge_pin(top, layers, net, pad, trunk, via_x)
        groups.append((net, drawn))
        totals["Metal2"] += union_area(drawn)
        pins.append(
            {
                "name": net,
                "edge": "south",
                "use": use,
                "layer": "36/0",
                "pad_um": _box_um(pad),
                "label_um": _um(pad.center().x, pad.center().y),
                "via_um": _um(via_x, trunk.center().y),
                "lands_on": lands_on,
                "strap_um": [_box_um(box) for box in drawn[1:]],
                "vias": 1,
            }
        )

    bank_p_name = banks["p"].channel.cell.name
    for net, offset in sorted(SOUTH_SUPPLY_PITCHES.items(), key=lambda kv: kv[1]):
        south_pin(
            net,
            banks["p"].channel.trunks()[net].moved(0, bank_ys["p"]),
            far_x - offset * SOUTH_PIN_PITCH,
            SUPPLY_PAD_W,
            "supply",
            f"{bank_p_name} `{net}` trunk",
        )
    if comparator_info is not None:
        if cmp_origin is None:
            raise RuntimeError("the comparator is drawn but its origin is not stated")
        cmp_name = comparator_info["cell"].name
        cmp_trunks = {
            net: box.moved(*cmp_origin) for net, box in comparator_info["trunks"].items()
        }
        south_pin(
            "cmpclk", cmp_trunks["cmpclk"],
            far_x - SOUTH_CMPCLK_PITCHES * SOUTH_PIN_PITCH, PIN_PAD_W,
            "comparator clock", f"{cmp_name} `cmpclk` trunk",
        )
        doutb_x = cmp_trunks["doutb"].right - geo.PIN_STRAP_W
        south_pin(
            "doutb", cmp_trunks["doutb"], doutb_x, PIN_PAD_W,
            "comparator output", f"{cmp_name} `doutb` trunk",
        )
        south_pin(
            "dout", cmp_trunks["dout"], doutb_x - SOUTH_PIN_PITCH, PIN_PAD_W,
            "comparator output", f"{cmp_name} `dout` trunk",
        )

    # -- checks ------------------------------------------------------------ #
    geo.assert_metal2_clear(metal2_before, groups)
    if top.bbox() != outline_before:
        raise RuntimeError(
            "the edge pins moved the block outline: a pad is not flush with "
            f"the boundary ({top.bbox()} was {outline_before})"
        )
    pitch = bank_ys["n"] - bank_ys["p"]
    carried = [(layer, box.moved(0, pitch)) for layer, box in input_routes["pinp"]]
    if carried != input_routes["pinn"]:
        raise RuntimeError(
            "`pinn`'s west-end route is not `pinp`'s translated by the bank "
            "pitch -- the two input nets would leave the block through "
            "different geometry"
        )

    # -- every pin still labelled inside the block: can it be reached? ---- #
    metal2_all = kdb.Region(top.begin_shapes_rec(layers[geo.L_METAL2])).merged()
    metal1_all = kdb.Region(top.begin_shapes_rec(layers[geo.L_METAL1])).merged()
    half = geo.PIN_STRAP_W // 2

    def interior_pin(text: kdb.Text, source: str) -> dict:
        """The trunk a Metal1 label names, and the south-edge column a
        strap from it would fit down."""
        x, y = text.x, text.y
        under = metal1_all.interacting(
            kdb.Region(kdb.Box(x, y - half_via, x + 1, y + half_via))
        )
        if under.is_empty():
            raise RuntimeError(
                f"label {text.string!r} in {source} at ({x}, {y}) sits on no "
                "Metal1 -- it names nothing"
            )
        # The trunk is the one Metal1 polygon under the label, read along
        # the label's own line so a same-net shape stacked on the trunk at
        # another height does not widen it.
        row = under & kdb.Region(
            kdb.Box(under.bbox().left, y - half_via, under.bbox().right, y + half_via)
        )
        hit = row.interacting(kdb.Region(kdb.Box(x, y - 1, x + 1, y + 1)))
        if hit.is_empty():
            raise RuntimeError(
                f"label {text.string!r} in {source} at ({x}, {y}) is not inside "
                "the Metal1 it interacts with"
            )
        trunk = hit.bbox()
        column = _south_reach_column(metal2_all, trunk, x, south)
        return {
            "name": text.string,
            "edge": "interior",
            "layer": "34/0",
            "cell": source,
            "label_um": _um(x, y),
            "trunk_um": _box_um(trunk),
            "reached_from": "south",
            "clear_column_um": (
                None if column is None else round(column * geo.DBU_UM, 3)
            ),
            "metal2_length_um": (
                None if column is None else round((y + half - south) * geo.DBU_UM, 3)
            ),
        }

    labels = top.begin_shapes_rec(layers[geo.L_METAL1_LABEL])
    while not labels.at_end():
        shape = labels.shape()
        if shape.is_text():
            text = shape.text.transformed(labels.trans())
            if labels.cell().name == top.name:
                # The analog guard ring's own `vss` label(s): a tie ring on
                # the boundary, not a trunk -- recorded as what it is.
                ring_labels.append(
                    {
                        "name": text.string,
                        "layer": "34/0",
                        "cell": top.name,
                        "label_um": _um(text.x, text.y),
                        "where": "substrate-tie guard ring",
                    }
                )
            else:
                pins.append(interior_pin(text, labels.cell().name))
        labels.next()

    bar = input_routes["pinp"][0][1]
    strap = input_routes["pinp"][3][1]
    pad_centre = input_routes["pinp"][-1][1].p1
    return {
        "cell": top.name,
        "outline_um": _box_um(outline_before),
        "added_metal_um2": {
            layer: round(area * geo.DBU_UM**2, 3) for layer, area in totals.items()
        },
        "input_route_symmetry": {
            "nets": ["pinp", "pinn"],
            "kind": "translation by the decode-bank pitch",
            "dy_um": round(pitch * geo.DBU_UM, 3),
            "route_um": {
                "metal1_trunk_continuation": round(bar.width() * geo.DBU_UM, 3),
                "metal2_vertical_leg": round(
                    abs(strap.top - strap.bottom) * geo.DBU_UM, 3
                ),
                "metal2_horizontal_leg": round(
                    (strap.center().x - pad_centre.x) * geo.DBU_UM, 3
                ),
                "vias": 1,
            },
        },
        "edges": {
            "west": "analog inputs and references (Metal2 pads on the boundary)",
            "south": "supply entry, and the comparator's clock and outputs",
            "east": "no pins",
            "north": "no pins",
        },
        "guard_ring_labels": ring_labels,
        "pins": pins,
    }


def build(
    subckts: dict[str, nl.Subckt],
    comparator_subckts: dict[str, nl.Subckt] | None = None,
    cell_name: str = CELL_NAME,
    *,
    expected_mos: int = 368,
) -> tuple[kdb.Layout, dict]:
    """Draw the block.

    With `comparator_subckts` given, the comparator cell from
    `gen_comparator.py` is assembled into the same stream (the `adc_block`
    deliverable) and its devices join the LVS reference. Without it, the
    stream is exactly what `design/adc-top/adc_top.spice` defines, which is
    what makes `adc_top.gds`'s LVS claim a claim against that file and
    nothing else.

    The decode-bank T-gate PMOS is drawn as a shared-source/drain finger
    pair (`lib/place.draw_devices(..., fold_shared_sd=True)`) -- DR-0050's
    adoption of the measured bank-fold-2x candidate (issue #936: -13,434.100
    um^2 / -10.26 % on ADC_BLOCK, DRC clean, LVS match). The ratified
    `design/adc-top/adc_top.spice` states the same two parallel wp=10u
    fingers as `adc_tgate_f`, so the drawn stream and the netlist are one
    topology. The pre-adoption `bank_fold_shared_sd=False` path is retired,
    not merely defaulted off: with the folded netlist it could only fail
    the transistor-count assertion below (the unfolded 296-MOS stream no
    longer has a netlist), so keeping the flag would advertise a choice
    that does not exist. The candidate lever itself remains reproducible
    from `candidates/gen_bank_fold_candidate.py` and its append-only
    records.

    `expected_mos` exists for the candidates/ generators that legitimately
    vary the count: a candidate netlist that swaps a folded T-gate call
    back to the parametrised `adc_tgate` (e.g. the acquisition-leg width
    sweep's widened `Xsi`) removes one PMOS device per swapped instance
    and must pass its own count, not the ratified one.
    """
    layout, layers = geo.make_layout()
    top = layout.create_cell(cell_name)

    devices = nl.flatten(
        subckts,
        "adc_top",
        {port: port for port in subckts["adc_top"].ports},
        prefix="",
    )
    mos = [d for d in devices if d.is_mos]
    # 368 MOS: 296 at the pre-DR-0050 netlist + 72 folded PMOS fingers
    # (2 sides x 9 cells x 4 T-gates x the one extra PMOS device the
    # folded netlist states). Asserted so a netlist/layout desync on the
    # fold fails here, at the generator, rather than at LVS.
    if len(mos) != expected_mos:
        raise RuntimeError(
            f"expected {expected_mos} transistors, flattened {len(mos)}"
        )

    control_pins = [p for p in subckts["adc_top"].ports if p.startswith(("rel", "hi", "lo"))]
    rails = ["vdd", "vss", "vref", "vcm"]
    # `sel_in` is a decode bank net, not a rail -- but exactly like the
    # rails, both sides' decode banks carry the SAME single (broadcast)
    # net, so it needs the same pin-label / escape / cross-bank-stitch
    # treatment as `rails` gets, everywhere the bank itself is concerned.
    bank_shared = rails + ["sel_in"]
    # DR-0014's fourth leg (`vin`, resolved by `block_subckt` to `pinp`/
    # `pinn` -- issue #91). UNLIKE `bank_shared`, this is NOT one net shared
    # by both sides: `pinp` lives only in the P bank, `pinn` only in the N
    # bank, exactly like each side's own `rel_*_p`/`_n` control pins below,
    # so it needs no cross-bank stitch (no entry in `escape`/the rail-tie
    # loop). It DOES need the ordinary within-bank treatment every other
    # decode-bank net gets: `Xsi`'s drain terminal already resolves to this
    # literal net name at every one of a side's nine weighted cells (`nl.
    # flatten` renames `vin` to `pin{tag}` one level up, in `block_subckt`,
    # before ever reaching `adc_cdac_cell`), so `place.draw_devices`'s
    # `Channel` already merges all nine drops into ONE trunk spanning the
    # whole row -- see `lib/geometry.Channel._spans`. The only thing missing
    # was the pin label itself: `Channel.finish()` draws every net's trunk
    # unconditionally but only labels (`mark_pin`) the nets named in `pins`,
    # so the net was already a real, correctly-routed, single-piece Metal1
    # trunk with no external name -- `klt extract` reported it as an
    # anonymous net (`$8`/`$91`), not floating and not merged with anything
    # else. Confirmed directly (not assumed) against
    # `layout/adc-top/parasitics/reports/20260805-102856-1118e9a/
    # adc_top.para.spice`: every `nfet_03v3 L=0.28U W=10U` device gated by
    # `sel_in` shares one net on its drain, on both sides, matching the
    # description above exactly.
    input_pin = {"p": "pinp", "n": "pinn"}

    # -- the two decode banks ------------------------------------------- #
    # One bank per array side, each carrying that side's nine weighted
    # positions' decode T-gates and local drivers. Devices are handed to the
    # placer in the array's own MSB-to-LSB order, so a bank's column order
    # mirrors the weight order its capacitors implement.
    banks: dict[str, place.PlacedBlock] = {}
    bank_cells: dict[str, kdb.Cell] = {}
    body_net: dict[str, str] = {}
    for tag in ("p", "n"):
        side = [d for d in mos if d.path.startswith(f"XS{tag.upper()}.")]
        ordered = [
            d
            for weight in WEIGHT_ORDER
            for d in side
            if d.path.startswith(f"XS{tag.upper()}.X{weight}.")
        ]
        if len(ordered) != len(side):
            raise RuntimeError(f"weight ordering dropped devices on side {tag}")
        cell = layout.create_cell(f"ADC_DECODE_BANK_{tag.upper()}")
        # One placement group per weighted CDAC cell keeps its seven
        # internal nets local in X so the channel packs. Each cell's PMOS
        # devices share one Nwell island. Its n+ tap routes to the `vdd`
        # trunk, so every PMOS body in the bank extracts on `vdd`.
        # See lib/place.draw_devices.
        cell_groups = [
            (
                f"nw_{tag}{weight}",
                [d for d in ordered if d.path.startswith(f"XS{tag.upper()}.X{weight}.")],
            )
            for weight in WEIGHT_ORDER
        ]
        block = place.draw_devices(
            cell,
            layers,
            cell_groups,
            # `pinp`/`pinn`, `vcm` and `vref` get no label here: issue #1382
            # moves each to a Metal2 pad on the block's west boundary and
            # labels it there (`_route_edge_pins`), so the pin sits where an
            # integrator can reach it. The nets are routed exactly as
            # before and are still ports of the LVS reference.
            pins=[
                net
                for net in (
                    bank_shared
                    + [input_pin[tag]]
                    + [p for p in control_pins if p.endswith(f"_{tag}")]
                )
                if net not in WEST_UNLABELLED
            ],
            escape=bank_shared,
            substrate_net=SUBSTRATE_TIE_NET,
            # The banks' rows are too dense in drop risers (shared
            # source/drain buses) to admit the strip's stitch corridor
            # anywhere -- the strips connect to the guard ring instead,
            # via `_strap_guard_rings`' Metal1 bars (DR-0049, issue #885).
            subtie_via="ring",
            # DR-0050: every bank T-gate PMOS is drawn as one abutting
            # mirrored shared-source/drain pair, matching the ratified
            # netlist's two parallel wp=10u fingers (adc_tgate_f).
            fold_shared_sd=True,
        )
        banks[tag] = block
        bank_cells[tag] = cell
        body_net.update(block.body_net)

    # -- the top-plate V_cm switches (DR-0014) ---------------------------- #
    # One `adc_tp_sw` per side, in the same floorplan slot the superseded
    # dedicated input sampling switch used to occupy (`layout/
    # floorplan-matching-plan.md` Sec 1.5: "at the array's input edge, not
    # inside the array"). Each switch's own driver is placed immediately
    # beside its own T-gate -- one Nwell island per side. Unlike the
    # superseded switch, `adc_tp_sw` is deliberately NOT dummy-compensated
    # (`design/adc-top/adc_top.spice`'s own comment on the subckt), so there
    # is no injection-cancelling mirror ordering left to preserve between
    # the two sides.
    switch_order = {
        "p": ["XSWP.Xd.Xn", "XSWP.Xs.XN", "XSWP.Xd.Xp", "XSWP.Xs.XP"],
        "n": ["XSWN.Xd.Xn", "XSWN.Xs.XN", "XSWN.Xd.Xp", "XSWN.Xs.XP"],
    }
    by_path = {d.path: d for d in mos}
    switch_cell = layout.create_cell("ADC_TOP_SW")
    switch = place.draw_devices(
        switch_cell,
        layers,
        [
            (f"nw_sw{tag}", [by_path[p] for p in order])
            for tag, order in switch_order.items()
        ],
        pins=["topp", "topn", "tp_gn", "vcm", "vdd", "vss"],
        # `topp`/`topn` escape to stitch (when present) into the comparator;
        # `vcm`/`vdd`/`vss` escape so each lands on its OWN track during
        # packing -- they are genuinely routed nets here (the driver's real
        # supply, and the T-gate's released-side terminal), unlike the
        # superseded `adc_tgate_dum`'s body-only "vdd" -- and each is grown
        # further still, to its own stitch column, by `Channel.extend_drawn`
        # below. Declaring the escape here (rather than relying on that
        # later call alone) is what keeps them off any other net's track in
        # the first place. The margin covers every stitch column this cell
        # feeds (`topp`/`topn` plus `vdd`/`vss`/`vcm`, all inside
        # `SWITCH_CMP_GAP`).
        escape=["topp", "topn", "vcm", "vdd", "vss"],
        escape_margin=SWITCH_CMP_GAP - 2000,
        substrate_net=SUBSTRATE_TIE_NET,
    )
    body_net.update(switch.body_net)

    # -- the capacitor arrays --------------------------------------------- #
    # The per-weight spine boxes each array returns (issue #85) are the handle
    # `_route_cdac_plates` (issue #86) consumes to reach the decode banks,
    # without re-deriving any geometry from the drawn cells.
    array_cell_p, assignment, spines_p = draw_cdac_array(
        layout, layers, "ADC_CDAC_ARRAY_P"
    )
    array_cell_n, _, spines_n = draw_cdac_array(layout, layers, "ADC_CDAC_ARRAY_N")

    # -- floorplan: place the regions ------------------------------------- #
    # Bottom to top: the two decode banks (P below N, so their shared analog
    # rails abut across one stitch corridor), then the capacitor arrays with
    # the top-plate V_cm switches beside them. The switches sit between the
    # input pins (block edge, right) and the arrays' own top plates, which
    # is where `layout/floorplan-matching-plan.md` Sec 1.5 puts them: at the
    # array's input edge, NOT inside the tiled array.
    bank_h = bank_cells["p"].bbox().height()
    bank_p_y = 0
    bank_n_y = bank_p_y + bank_h + REGION_GAP
    top.insert(kdb.CellInstArray(bank_cells["p"], kdb.Vector(0, bank_p_y)))
    top.insert(kdb.CellInstArray(bank_cells["n"], kdb.Vector(0, bank_n_y)))

    array_h = array_cell_p.bbox().height()
    array_w = array_cell_p.bbox().width()
    switch_w = switch_cell.bbox().width()
    array_y = bank_n_y + bank_h + REGION_GAP
    top.insert(kdb.CellInstArray(array_cell_p, kdb.Vector(0, array_y)))
    top.insert(
        kdb.CellInstArray(
            array_cell_n, kdb.Vector(array_w + REGION_GAP * 2, array_y)
        )
    )
    switch_x = 2 * array_w + REGION_GAP * 4
    top.insert(kdb.CellInstArray(switch_cell, kdb.Vector(switch_x, array_y)))

    # -- tie both arrays' plates into the rest of the block ---------------- #
    cap_devices = _route_cdac_plates(
        top,
        layers,
        array_cell_p,
        {"p": 0, "n": array_w + REGION_GAP * 2},
        {"p": spines_p, "n": spines_n},
        array_y,
        banks,
        {"p": bank_p_y, "n": bank_n_y},
        switch,
        switch_x,
        assignment,
    )

    # -- tie the analog rails + sel_in between the two decode banks ------- #
    # One Poly2 stitch per net, in the Comp-free escape corridor to the
    # right of both banks' device rows, contacting each bank's own trunk.
    # This is the same Metal1-trunk/Poly2-riser discipline the placer uses
    # inside a bank -- see lib/geometry.py's docstring for why the
    # interconnect has to be exactly two layers.
    bank_ys = (("p", bank_p_y), ("n", bank_n_y))
    stitch_x0 = banks["p"].row_x1 + 1500
    for index, net in enumerate(bank_shared):
        geo.stitch(
            top, layers, stitch_x0 + index * 1000,
            [banks[tag].trunks[net].moved(0, y) for tag, y in bank_ys],
        )

    # -- the two top-level strap corridors, planned ONCE (issue #215 R1) --- #
    # Everything this block straps at the top level lands in one of exactly
    # two vertical corridors, and BOTH are now derived from the geometry the
    # strap has to reach rather than from `top.bbox().right`:
    #
    # * `far_x` -- where the switch cell's `vdd`/`vss`/`vcm` bridge drops
    #   into the DECODE BANKS' own trunks. It was
    #   `max(bank_w, top.bbox().right) + 6000`, i.e. "past everything placed
    #   so far". In `adc_top` that is 6 um past the top-plate switch; in
    #   `adc_block` it is past the COMPARATOR and past the comparator's own
    #   supply corridor as well -- ~152 um beyond the banks this bridge
    #   exists to reach. That bought nothing but block width, and dragged
    #   three bank rails across an otherwise empty corridor to get there
    #   (`economy/records/20260817-130012-09d8259.md` R1). The banks' own
    #   cross-bank stitch corridor is the nearest X that is already proven
    #   clear of both things `geo.stitch` asserts -- every bank device row
    #   (Comp) ends at `row_x1`, and the last cross-bank riser (Poly2) sits
    #   at `stitch_x0 + (len(bank_shared) - 1) * 1000` -- so the bridge lands
    #   one column pitch past it. Derived, not re-tuned: a change to the bank
    #   width, to `row_x1`, or to how many nets the two banks share moves this
    #   corridor with it.
    # * `SWITCH_CMP_GAP` -- the Comp-free gap between the top-plate switch
    #   cell and the comparator, which already carries `topp`/`topn` and the
    #   bridge's near end. Issue #215 moves the comparator's OWN `vdd`/`vss`
    #   strap here too (it used to sit `top.bbox().right + 2500`, i.e. past
    #   the comparator, which is what made a supply corridor -- not the
    #   comparator -- the block's rightmost drawn geometry).
    #
    # Column order in `SWITCH_CMP_GAP`, left to right, all of it inside the
    # gap's own 6 um: `topp`, `topn` (+400, +1100 from the switch cell's
    # right edge), the bridge's three near columns (+1800, +2700, +3600),
    # then the comparator's `vdd`/`vss` (+4500, +5400). The last one ends
    # 400 nm short of `cmp_x`, i.e. clear of the comparator's own row.
    #
    # Both of the comparator's own supply columns are METAL2 straps since
    # issue #378, and Metal2's space rule is wider than Poly2's (280 nm vs
    # 240), so those two columns sit on the bridge's own 900 nm pitch rather
    # than the 700 nm pitch they used while they were poly. At 900 the two
    # 400 nm straps keep 500 nm of Metal2 space -- 1.8x the rule -- which is
    # what `geo.stitch_metal2`'s own corridor check asserts before drawing
    # either of them.
    far_x = stitch_x0 + len(bank_shared) * 1000
    bridge_nets = ("vdd", "vss", "vcm")
    bridge_geometry = {
        net: (
            switch_x + switch_w + 1800 + index * 900,  # bx, the near column
            far_x + index * 900,  # fx, the far column, at the banks
        )
        for index, net in enumerate(bridge_nets)
    }
    #: The comparator's own supply columns: one pitch past the bridge's
    #: last near column, still inside `SWITCH_CMP_GAP`. `CMP_SUPPLY_PITCH`
    #: is the bridge's own 900 nm, not the 700 these columns used while they
    #: were Poly2 -- see the corridor plan above.
    cmp_supply_x0 = (
        max(bx for bx, _fx in bridge_geometry.values()) + CMP_SUPPLY_PITCH
    )

    # -- the comparator (only in the assembled `adc_block` stream) --------- #
    comparator_info = None
    cmp_origin: tuple[int, int] | None = None
    if comparator_subckts is not None:
        from gen_comparator import PINS as CMP_PINS
        from gen_comparator import build_into as build_comparator

        # The comparator's differential inputs ARE the two CDAC top plates
        # (DR-0011 top-plate sampling), so they are wired to `topp`/`topn`,
        # the same nets the top-plate switches drive -- not to fresh pins.
        comparator_info = build_comparator(
            layout,
            layers,
            comparator_subckts,
            name="COMPARATOR",
            port_nets={
                **{p: p for p in CMP_PINS},
                "vinp": "topp",
                "vinn": "topn",
                "clk": "cmpclk",
            },
            prefix="XCMP.",
            escape_left=["topp", "topn"],
            escape=["vdd", "vss"],
            # The right-hand escape has to clear the load-resistor columns,
            # which are placed past the transistor row (see
            # gen_comparator.draw_load_resistors), or the analog-supply
            # trunks would try to grow straight over them. It was 18000 nm
            # here -- a constant that had ~10 um of unexplained slack over
            # the columns it was sized for, and that a change to the drawn
            # resistor geometry could silently outgrow. `build_into` now
            # derives that floor from the columns themselves
            # (`gen_comparator.load_resistor_span`), so this call site only
            # states the ordinary stitch-corridor reach and the derivation
            # takes over whenever the resistors need more (issue #215).
            escape_margin=6000,
            escape_left_margin=3500,
            # `cmpclk`/`dout`/`doutb` are labelled on south-edge pads instead
            # (issue #1382, `_route_edge_pins`); still routed, still ports.
            unlabel=list(SOUTH_CMP_PINS),
            # The block rings both regions in `Pplus`-marked diffusion
            # strapped to `vss` (see `_strap_guard_rings`), so the deck's
            # `tap_pplus` derivation claims the tie and every NMOS body in
            # this stream -- the comparator's included -- reports `vss`
            # rather than the synthesized `vsubs` global (issue #356).
            substrate_net=SUBSTRATE_TIE_NET,
        )
        cmp_cell = comparator_info["cell"]
        cmp_x = switch_x + switch_w + SWITCH_CMP_GAP

        # The comparator and the top-plate switches sit in the same row, so
        # their channel packers can hand two DIFFERENT nets the same track Y
        # -- and then their top-level straps, which all run to one corridor,
        # would short. No single Y offset avoids that for every net pair
        # (the track pitch is smaller than twice the bar-plus-space), so the
        # offset is SEARCHED over the nets actually strapped and the first
        # clear one is used. `geo.assert_no_bar_shorts` re-checks the drawn
        # result, so a search that found nothing fails loudly instead of
        # producing a short.
        #
        # EVERY net either side escapes toward this shared gap has to be
        # checked here, not just `topp`/`topn`: `switch` escapes
        # `topp`/`topn`/`vcm`/`vdd`/`vss` (all five, toward the comparator)
        # and `COMPARATOR` escapes `topp`/`topn` left and `vdd`/`vss` right
        # -- checking only `topp`/`topn` found a `cmp_y` where those two
        # cleared but `switch`'s own `vss` trunk still landed on the exact
        # track `COMPARATOR`'s own `topn` escape column uses, so the two
        # touched once both were grown toward this corridor (`klt lvs`
        # caught it as a `topn`/`vss` merge, not a DRC violation -- a
        # same-layer Metal1 touch between two DIFFERENTLY NAMED trunks is
        # exactly what this search exists to rule out, and it cannot do
        # that for a net it was never told about).
        switch_escaped = ("topp", "topn", "vcm", "vdd", "vss")
        comparator_escaped = ("topp", "topn", "vdd", "vss")
        cmp_y = _clear_offset(
            [
                (net, switch.trunks[net].moved(switch_x, array_y))
                for net in switch_escaped
            ],
            [(net, comparator_info["trunks"][net]) for net in comparator_escaped],
            array_y,
        )
        cmp_origin = (cmp_x, cmp_y)
        # Placed immediately beside the top-plate switches, i.e. at the
        # array edge nearest the top plates: the preamp end of the row faces
        # the arrays and the regenerating latch end faces away from them
        # (`layout/floorplan-matching-plan.md` Sec 2.3).
        top.insert(
            kdb.CellInstArray(
                cmp_cell,
                kdb.Vector(cmp_x, cmp_y),
            )
        )

        # -- top-level straps into the comparator ----------------------- #
        # Every strap runs in the one vertical corridor to the RIGHT of all
        # placed geometry -- the only column in this floorplan that crosses
        # neither diffusion nor another net's riser, which `geometry.stitch`
        # asserts rather than assumes.
        #
        # `topp`/`topn`: the comparator's differential input IS the CDAC top
        # plate (DR-0011), so the preamp inputs strap to the very nets the
        # top-plate switches drive. `vdd`/`vss` reach the comparator through
        # its OWN far corridor below (the decode banks are now WIDER than
        # this whole row -- DR-0014's fourth leg -- so that corridor sits
        # well past the comparator too; it is a short hop for the
        # comparator's own trunk, never crossing anything). `topp`/`topn`
        # stitch in the short corridor BETWEEN the top-plate switches and
        # the comparator. Each trunk is first grown into its corridor with
        # `Channel.extend_drawn`, which refuses to grow a trunk over a
        # track-mate (see that method).
        # Every extended bar drawn below is collected into `extended_bars`
        # and re-checked at the end against `geo.assert_no_bar_shorts` --
        # `Channel.extend_drawn` only refuses to grow a trunk over a
        # track-mate WITHIN its own channel, so it cannot see a different
        # block's channel growing into the same Y track (exactly the gap
        # that let `switch`'s `vss` trunk land on `COMPARATOR`'s own `topn`
        # escape column, above), and `geo.stitch` only asserts the Comp/
        # Poly2 crossings, not a Metal1-vs-Metal1 short between the trunks
        # it ties together. This re-check is what turns that gap into a
        # loud, immediate error instead of a silent `klt lvs`-only catch.
        extended_bars: list[tuple[str, kdb.Box]] = []
        for index, net in enumerate(("topp", "topn")):
            x = switch_x + switch_w + 400 + index * 700
            switch_bar = switch.channel.extend_drawn(net, x - switch_x).moved(
                switch_x, array_y
            )
            comparator_bar = (
                comparator_info["channel"]
                .extend_drawn(net, x - cmp_x)
                .moved(cmp_x, cmp_y)
            )
            extended_bars += [(net, switch_bar), (net, comparator_bar)]
            geo.stitch(top, layers, x, [switch_bar, comparator_bar])
        # `vdd`/`vss`: the comparator's own analog supply, strapped to the
        # decode banks' own analog rails in `SWITCH_CMP_GAP` -- the same
        # Comp-free gap `topp`/`topn` above and the bridge below already
        # use, two columns past the bridge's own near columns (see the
        # corridor plan above).
        #
        # This corridor used to be `top.bbox().right + 2500`, i.e. PAST the
        # comparator: 4.3 um of pure corridor that became the block's own
        # right edge, reached by growing BOTH decode banks' `vdd`/`vss`
        # trunks ~112 um further right across the empty corridor issue #215
        # R1 named. Nothing required that side. What the corridor genuinely
        # has to be is Comp-free between the banks' trunks and the
        # comparator's, and `SWITCH_CMP_GAP` is exactly that by construction
        # (the switch cell's row ends at `switch_x + switch_w`, the
        # comparator's begins at `cmp_x`) while sitting ~110 um NEARER the
        # banks. The comparator's own trunk is grown LEFT into it; that
        # direction is what `Channel.extend_drawn`'s track-mate assertion
        # exists to police, so a trunk that cannot legally reach the gap
        # fails loudly here instead of shorting.
        for index, net in enumerate(("vdd", "vss")):
            x = cmp_supply_x0 + index * CMP_SUPPLY_PITCH
            bank_p_bar = banks["p"].channel.extend_drawn(net, x).moved(0, bank_p_y)
            bank_n_bar = banks["n"].channel.extend_drawn(net, x).moved(0, bank_n_y)
            comparator_bar = (
                comparator_info["channel"]
                .extend_drawn(net, x - cmp_x)
                .moved(cmp_x, cmp_y)
            )
            extended_bars += [
                (net, bank_p_bar),
                (net, bank_n_bar),
                (net, comparator_bar),
            ]
            # METAL2, not Poly2 (issue #378, see `geo.stitch_metal2`). This
            # is the single longest supply strap in the block -- it carries
            # everything the COMPARATOR draws (30.7 of the block's 40.1 uA,
            # `sim/adc-rail-current/`) whenever a parent lands the supply at
            # either decode bank's label, over a corridor that spans the
            # banks' trunks to the comparator's. On Poly2 that one strap is
            # what made the DR-0034 droop verdict depend on WHICH labelled
            # site the parent landed (5.7 mV at COMPARATOR vs 33.6 mV at
            # ADC_DECODE_BANK_P, the latter over budget).
            geo.stitch_metal2(
                top, layers, x, [bank_p_bar, bank_n_bar, comparator_bar]
            )
        geo.assert_no_bar_shorts(extended_bars)

    # -- tie vdd/vss/vcm to the top-plate switch cell ---------------------- #
    # `adc_tp_sw`'s own driver needs REAL vdd/vss -- its own inverter's
    # supply, not merely a body-only schematic reference the way the
    # superseded `adc_tgate_dum`'s "vdd" port was (see
    # `lib/place.draw_devices`'s body-terminal note) -- and its T-gate's
    # released-side terminal genuinely IS `vcm`. All three have to reach the
    # same physical net the decode banks already carry.
    #
    # NEITHER a straight reach at the switch cell's own trunk Y (it would
    # run through the comparator's row -- see below) NOR a straight drop at
    # any X inside the bank's own width (any X < the bank's row_x1 crosses
    # its OWN device columns -- there are 9 weighted cells across the FULL
    # bank width, not just at its right edge) works here. Two hops through
    # the REGION_GAP strip between bank_n's row and the array row instead,
    # which the floorplan already keeps genuinely empty (confirmed clear by
    # `geo.stitch`'s own Comp/Poly2 check on both hops below):
    #   1. straight down from the switch cell's own trunk, at an X still
    #      inside the switch cell's own escaped span (so still well before
    #      the comparator's reserved slot);
    #   2. across, in that empty strip, to X >= the bank's own row_x1 (the
    #      same "escape corridor to the right of every device column"
    #      discipline every other bank stitch in this file already uses);
    #   3. straight down from there into the bank's own trunk.
    # Steps 2+3 are exactly the shape `geo.stitch` draws for one corridor,
    # so each hop is one `geo.stitch` call joined by a plain drawn Metal1
    # "bridge" bar standing in for a third block's trunk.
    #
    # (Found during this bring-up: a first attempt grew the switch cell's
    # own trunk straight to the far corridor at its own Y, which is exactly
    # the comparator's row now that DR-0014's fourth leg makes the decode
    # banks wider than the whole array/switch/comparator row combined --
    # `klt lvs` caught it as a mass of merged nets, not a DRC violation,
    # because a Metal1-over-Metal1 short carries no Comp/Poly2 for
    # `geo.stitch`'s own check to catch. Restated in `../README.md`.)
    #
    # A SECOND instance of the same failure mode was found placing the
    # bridge itself: the REGION_GAP strip's own *midpoint* is not safe
    # either. `adc_tp_sw` and (when present) `COMPARATOR` are both placed at
    # `array_y`, but their own local bboxes dip BELOW their own row_y0=0 by
    # more than half of `REGION_GAP` -- `COMPARATOR`'s preamp/latch channel
    # in particular reaches `array_y - 7050` nm, well past the strip's
    # midpoint -- so a bridge centred there physically overlapped
    # `COMPARATOR`'s own Metal1 (a `dout`/`vcm` and `doutb`/`topn`/`vss`
    # merge in `klt lvs`, not a DRC violation, for the same Metal1-over-
    # Metal1 reason as the first instance).
    #
    # Rather than a second hand-picked constant (which the SAME class of
    # bug could silently outgrow the next time this floorplan's dimensions
    # move -- `cmp_y`'s own search above is exactly what moved them this
    # time), the bridge's Y is SEARCHED the same way `cmp_y` is: candidates
    # start hugging `bank_n`'s own row top (the shallowest offset that is
    # provably bank-free, since it IS that row's own top edge) and step
    # upward in whole `TRUNK_PITCH`s, and each candidate is accepted only
    # once every one of its three per-net boxes is checked, by construction
    # rather than assumption, against every Metal1 shape already drawn --
    # the same check `geo.stitch` already makes for Comp/Poly2, lifted to
    # Metal1 because a raw bar drawn outside a `Channel` carries no
    # Comp/Poly2 for that check to catch.
    #
    # The search is NOT bounded at `array_y`: `cmp_y`'s own search (above)
    # is free to move `COMPARATOR` far enough down that NO Y in the
    # REGION_GAP strip clears its footprint (observed directly during this
    # bring-up: `COMPARATOR`'s own bottom landed only ~640 nm above
    # `bank_row_top`, not enough for even one track). The bridge's own X
    # span (`bx`..`fx`) never crosses the CDAC arrays' own X range (the
    # arrays sit at X < `switch_x`, the bridge starts past `switch_x +
    # switch_w`), so there is nothing structural stopping the search from
    # continuing PAST `COMPARATOR`'s own top edge too, where nothing else
    # is drawn -- the same "asserted, not assumed" check just keeps
    # searching until it finds real clearance, wherever that turns out to
    # be for this run's actual placement.
    # `bank_n`'s own row top -- NOT `bank_n_y + bank_h`: `bank_h` is the
    # CELL's full bbox height (row height PLUS the channel's own depth
    # BELOW row_y0=0), so adding it to `bank_n_y` overshoots into the
    # channel-depth's worth of the array row above, not the genuinely empty
    # REGION_GAP strip below it.
    bank_row_top = bank_n_y + bank_cells["p"].bbox().top
    # `far_x` / `bridge_geometry` are planned up front, with the comparator's
    # own supply corridor, at "the two top-level strap corridors" above --
    # both are properties of the banks and the switch cell, neither depends
    # on anything placed after them, and stating them in one place is what
    # keeps the two corridors from colliding.
    #
    # (History, because the same bug has bitten twice: the far column was
    # once `bank_w + 6000`, i.e. it assumed the decode banks are the widest
    # thing in the block. That held only while the CDAC arrays were drawn at
    # an illegal MiM pitch; at the correct pitch (issue #70) the arrays are
    # 41 um wider per side, which pushes `switch_x` and with it `COMPARATOR`
    # right, past `bank_w`, and `adc_block` stopped building with exactly a
    # `stitch` "corridor crosses Comp" error. The fix at the time --
    # `max(bank_w, top.bbox().right) + 6000` -- cured the error by chasing
    # the block's own right edge, which is correct but far more than needed:
    # it reaches past every LATER-placed cell too, so in `adc_block` the
    # bridge landed 152 um past the banks. Issue #215 replaces the chase
    # with the actual requirement.)
    stack_h = len(bridge_nets) * (geo.TRUNK_H + geo.TRUNK_GAP)
    search_top = array_y - stack_h
    if comparator_info is not None:
        search_top = max(
            search_top, cmp_y + comparator_info["cell"].bbox().top + 2000
        )

    def bridge_boxes(y0: int) -> dict[str, kdb.Box]:
        boxes = {}
        for index, net in enumerate(bridge_nets):
            bx, fx = bridge_geometry[net]
            by0 = y0 + index * (geo.TRUNK_H + geo.TRUNK_GAP)
            by1 = by0 + geo.TRUNK_H
            # min/max, NOT `bx`..`fx`: the far column now sits at the decode
            # banks (issue #215), which is to the LEFT of the switch cell's
            # own near column, so this bar runs right-to-left. The overhang
            # has to grow past whichever end is actually the outer one.
            boxes[net] = kdb.Box(
                min(bx, fx) - geo.TRUNK_OVERHANG,
                by0,
                max(bx, fx) + geo.TRUNK_OVERHANG,
                by1,
            )
        return boxes

    bridge_y0 = None
    for candidate in range(bank_row_top + 800, search_top, geo.TRUNK_PITCH):
        candidate_boxes = bridge_boxes(candidate)
        existing_metal1 = kdb.Region(top.begin_shapes_rec(layers[geo.L_METAL1]))
        if all(
            (existing_metal1 & kdb.Region(box)).is_empty()
            for box in candidate_boxes.values()
        ):
            bridge_y0 = candidate
            break
    if bridge_y0 is None:
        raise RuntimeError(
            "no collision-free Y offset found for the vdd/vss/vcm bridge "
            f"between bank_row_top={bank_row_top} and search_top={search_top}"
        )

    # `vdd`/`vss` cross both of the bridge's hops on METAL2 (issue #378);
    # `vcm`'s far hop joined them there under DR-0050. The split was
    # originally by what the net IS: `vdd`/`vss` are the two supplies
    # DR-0034 budgets and the two `klt power` solves, and this bridge is
    # the whole DC path between the top-plate switch cell and the decode
    # banks; `vcm` is a REFERENCE -- the T-gates' released-side terminal
    # and the top-plate switch's common-mode node -- that sources no
    # standing current (nothing in `sim/adc-rail-current/`'s measured
    # model draws from it), so #378 left it on Poly2, whose ~81x
    # resistance costs it nothing measurable.
    #
    # DR-0050's bank fold forces the far hop off Poly2 for `vcm` too, and
    # the reference-net argument above is about strap RESISTANCE, not
    # correctness: the folded row is ~75 um wider, so it reaches PAST the
    # comparator's left edge and the far-hop corridor -- derived from the
    # row's own right edge -- lands inside the comparator's Comp span,
    # where `geo.stitch` correctly refuses a Poly2 strap (a parasitic
    # device or a short). There is no Comp-free vertical corridor left
    # anywhere between the banks and the switch row, which is exactly the
    # property that made Metal2 the answer for the supplies in #378.
    # `vcm`'s far hop therefore joins the supplies on Metal2; the near hop
    # (inside `SWITCH_CMP_GAP`, Comp-free by construction) stays Poly2.
    # The `klt power` re-baseline this move forces is recorded in
    # layout/power/records/.
    for net, bridge in bridge_boxes(bridge_y0).items():
        bx, fx = bridge_geometry[net]
        near_strap = geo.stitch_metal2 if net in ("vdd", "vss") else geo.stitch
        far_strap = geo.stitch_metal2
        top.shapes(layers[geo.L_METAL1]).insert(bridge)
        near_strap(
            top, layers, bx,
            [
                switch.channel.extend_drawn(net, bx - switch_x).moved(
                    switch_x, array_y
                ),
                bridge,
            ],
        )
        far_strap(
            top, layers, fx,
            [
                bridge,
                banks["p"].channel.extend_drawn(net, fx).moved(0, bank_p_y),
                banks["n"].channel.extend_drawn(net, fx).moved(0, bank_n_y),
            ],
        )

    # -- guard rings and the analog/digital split -------------------------- #
    # Both rings are substrate ties, so both are strapped to `vss` -- and,
    # critically, to the SAME `vss` island as the device rows. Two islands
    # carrying the same supply label is not a neutral outcome: `klt erc`'s
    # `erc.unconnected_net` fires on MORE THAN ONE match as well as on zero,
    # so a labelled-but-unrouted ring reports worse than the unlabelled,
    # unrouted ring it replaces. The two straps below are what make the
    # label true (issue #356).
    core = top.bbox().enlarged(GUARD_CLEARANCE, GUARD_CLEARANCE)
    full_ring = core.enlarged(GUARD_RING_W, GUARD_RING_W)

    # DR-0042 / issue #667: the SAR reserve sits in a NOTCH in the top-right
    # corner of the analog core instead of in a full-width band below it. The
    # notch is the empty right column above everything placed right of the
    # CDAC arrays; the analog ring follows its walls (L-shaped ring).
    arrays_right = 2 * array_w + REGION_GAP * 2
    everything = kdb.Region()
    for layer_index in layers.values():
        everything += kdb.Region(top.begin_shapes_rec(layer_index))
    right_col = everything & kdb.Region(
        kdb.Box(arrays_right + 1, core.bottom, core.right, core.top)
    )
    if right_col.is_empty():
        raise RuntimeError("no geometry right of the CDAC arrays; notch undefined")
    notch = kdb.Box(
        arrays_right + GUARD_CLEARANCE,
        right_col.bbox().top + GUARD_CLEARANCE,
        core.right,
        core.top,
    )
    geo.draw_notched_guard_ring(
        top, layers, core, notch, GUARD_RING_W, label_net="vss"
    )

    # Same reserve footprint as the old band (width from the full rectangular
    # ring), so the sar_ctrl core still fits; flush with the analog ring's top.
    # `snap` floors the `// 3` onto the manufacturing grid (issue #839):
    # flooring only ever shrinks the reserve, so the `floor_clear` fit check
    # below and the ring's clearance to the analog ring keep their headroom.
    reserve_w = geo.snap(
        max(SAR_RESERVED_W, full_ring.width() // SAR_RESERVED_W_RING_DIVISOR)
    )
    digital_box = kdb.Box(
        notch.left + GUARD_RING_W + ANALOG_DIGITAL_GAP,
        core.top - SAR_RESERVED_H,
        notch.left + GUARD_RING_W + ANALOG_DIGITAL_GAP + reserve_w,
        core.top,
    )
    floor_clear = digital_box.bottom - (notch.bottom + GUARD_RING_W)
    if floor_clear < ANALOG_DIGITAL_GAP:
        raise RuntimeError(
            f"SAR reserve does not fit the notch: {floor_clear} dbu above the "
            f"notch floor ring, need {ANALOG_DIGITAL_GAP}"
        )
    digital_ring = geo.draw_guard_ring(
        top, layers, digital_box, GUARD_RING_W, label_net="vss"
    )
    # Dedicated digital supply rails inside the reserved region, drawn on
    # Metal1 and deliberately UNLABELLED: they carry no device in this
    # layout (the sequencer is rung-1, DR-0010), so naming them would invent
    # a pin the design netlist does not have.
    for k in range(2):
        y = digital_box.bottom + 4000 + k * 3000
        top.shapes(layers[geo.L_METAL1]).insert(
            kdb.Box(digital_box.left + 2000, y, digital_box.right - 2000, y + 1200)
        )

    _strap_guard_rings(
        top, layers, core, notch, digital_box,
        banks["p"].trunks["vss"].moved(0, bank_p_y),
        {
            tag: block.subtie_metal1.moved(0, y)
            for tag, block, y in (
                ("p", banks["p"], bank_p_y),
                ("n", banks["n"], bank_n_y),
            )
            if block.subtie_metal1 is not None
        },
    )

    # -- the interface, drawn where an integrator can reach it ------------ #
    # Last, because every pad is flush with the block's boundary and that
    # boundary is the guard ring's: the pads are placed against the outline
    # the rings have just fixed, and `_route_edge_pins` asserts they leave
    # it unchanged.
    edge_pins = _route_edge_pins(
        top,
        layers,
        core=core,
        banks=banks,
        bank_ys={"p": bank_p_y, "n": bank_n_y},
        comparator_info=comparator_info,
        cmp_origin=cmp_origin,
        far_x=far_x,
    )

    ref_devices = list(mos) + cap_devices
    pin_set = {
        *rails, *control_pins,
        "pinp", "pinn", "topp", "topn", "sel_in", "tp_gn",
    }
    if comparator_info is not None:
        ref_devices += comparator_info["devices"]
        body_net.update(comparator_info["body_net"])
        pin_set |= set(comparator_info["pins"])

    info = {
        "devices": ref_devices,
        "transistor_count": sum(1 for d in ref_devices if d.is_mos),
        "cap_count": sum(1 for d in ref_devices if d.kind == "cap"),
        "body_net": body_net,
        "comparator": comparator_info,
        "edge_pins": edge_pins,
        "pins": sorted(pin_set, key=str.lower),
        "assignment": assignment,
        "areas": {
            "cdac_array_per_side": geo.area_um2(array_cell_p.bbox()),
            "cdac_arrays_total": 2 * geo.area_um2(array_cell_p.bbox()),
            "decode_bank_per_side": geo.area_um2(bank_cells["p"].bbox()),
            "decode_banks_total": 2 * geo.area_um2(bank_cells["p"].bbox()),
            "tp_switches": geo.area_um2(switch_cell.bbox()),
            "comparator": (
                geo.area_um2(comparator_info["cell"].bbox())
                if comparator_info is not None
                else 0.0
            ),
            "analog_core_with_guard_ring": geo.notched_ring_outer_area_dbu2(core, notch, GUARD_RING_W) * geo.DBU_UM**2,
            "sar_logic_reserved": geo.area_um2(digital_ring),
            "block_total": geo.area_um2(top.bbox()),
        },
        "dimensions_um": {
            # Final cell bboxes, read at the same moment the areas above
            # read them. The pre-DR-0050 entries snapshot `bank_w`/
            # `switch_w` before the channel router's later `extend_drawn`/
            # escape growth widens those cells, which is why the committed
            # file carried a decode_bank width (441.17) its own
            # `decode_bank_per_side` area (480.66 x 32.46) already
            # contradicted -- economy record 20261120-191014-2dd7403e
            # Part 0. `switch_w` itself stays the early read: placement
            # consumes it and must not see the later growth.
            "block": [top.bbox().width() * geo.DBU_UM, top.bbox().height() * geo.DBU_UM],
            "cdac_array": [array_w * geo.DBU_UM, array_h * geo.DBU_UM],
            "decode_bank": [
                bank_cells["p"].bbox().width() * geo.DBU_UM,
                bank_cells["p"].bbox().height() * geo.DBU_UM,
            ],
            "tp_switches": [
                switch_cell.bbox().width() * geo.DBU_UM,
                switch_cell.bbox().height() * geo.DBU_UM,
            ],
        },
    }
    return layout, info


def write_reference(path: str, info: dict, cell_name: str, key: str) -> None:
    header = [
        f"* Flat LVS reference for the {cell_name} block layout.",
        "*",
        "* GENERATED by layout/adc-top/gen_adc_top.py by flattening",
        "* design/adc-top/adc_top.spice's `adc_cdac_side` and `adc_tp_sw`",
        "* into the same composition the ADC-level testbenches use (DR-0014:",
        "* two array sides + two per-side top-plate V_cm switches) -- do not",
        "* edit. See layout/adc-top/lib/netlist.py for why the layout and this",
        "* reference are derived from the same parsed design netlist, and what",
        "* that does and does not let LVS prove.",
        "*",
        "* Deliberate, documented differences from the schematic, each forced by",
        "* `klt extract`'s gf180mcu ExtractionDeck and restated in",
        "* layout/adc-top/README.md:",
        "*   - the CDAC arrays' capacitors are stated as the layout DRAWS them,",
        f"*     not as the schematic writes them: {info['cap_count']} unit-size",
        "*     `cap_mim_2f0_m4m5_noshield` devices (512 real positions per side",
        f"*     -- 511 weighted plus DR-0011's terminating unit), each"
        f" {UNIT_CAP_NM * 1e-3:.4f} um",
        "*     square, in parallel per weight. `adc_cdac_side` instead models",
        "*     each weight as ONE lumped capacitor of the whole weight's area",
        "*     (its own comment says why: drawing 1022 unit cells in the",
        "*     simulation deck would multiply cost and change no number). Same",
        "*     capacitance, different device list -- so the reference states the",
        "*     drawn one, which is what `klt extract` reports. Issues #85 (the",
        "*     within-array interconnect) and #86 (the route out to the decode",
        "*     banks, the `vcm` terminating tie and the top-plate mesh's tie to",
        "*     `topp`/`topn`) are what made these capacitors reachable at all;",
        "*     before them they were absent from this reference entirely.",
        "*   - each capacitance is the extraction deck's own MiM model of the",
        f"*     drawn plate ({nl.mim_reference_farads(UNIT_CAP_NM, UNIT_CAP_NM) * 1e15:.4f} fF),"
        " not the PDK model card's own",
        "*     geometry law for the same plate. See lib/netlist.py's",
        "*     DECK_MIM_AREA_CAP_F_UM2 / DECK_MIM_PERIM_CAP_F_UM: whatever delta",
        "*     the two models carry is a modelling difference no layout change",
        "*     could close, and it is reported in layout/lvs/records/ rather than",
        "*     absorbed by resizing the ratified plate.",
    ]
    if info["comparator"] is not None:
        header += [
            "*   - the comparator's two 150 kohm p+ poly load resistors are drawn",
            "*     WITH `SAB`/`RES_MK`/`Resistor` markers (issue #118), so",
            "*     `klt extract` recognises each body as a real `ppolyf_u_1k`",
            "*     device (1000 ohm/sq) -- `pop`/`pon` stay distinct nets and",
            "*     each resistor is a genuine `R` device below, not a net merge.",
            "*     The schematic's original `ppolyf_u_2k` (2000 ohm/sq) sheet-rho",
            "*     is not reachable at this repo's pinned klt commit",
            "*     (`2AMLogic/klayout-tools#595`, open); the design is sized for",
            "*     `_1k` instead (see gen_comparator.py / ../README.md",
            "*     'Resistors').",
        ]
    request_rel = os.path.relpath(
        os.path.join(os.path.dirname(path), f"{key}.lvs.json"), nl.repo_root(HERE)
    )
    header += [
        "*",
        "* Runnable by hand:",
        f"*   klt lvs {request_rel} --format json",
    ]
    nl.write_reference(
        path,
        cell_name,
        info["devices"],
        info["pins"],
        info["body_net"],
        header,
        # The array's unit caps are drawn as RECOGNISED devices (CAP_MK /
        # MIM_L_MK + Via4, issue #85) with both plates now wired (issue #86),
        # which is exactly the precondition `netlist.write_reference` documents
        # for this flag.
        include_caps=True,
        # The comparator's load resistors are drawn as RECOGNISED devices too
        # (SAB/RES_MK/Resistor markers, issue #118) whenever this block
        # includes a comparator at all.
        include_resistors=info["comparator"] is not None,
        substrate_net=SUBSTRATE_TIE_NET,
    )


def write_request(
    path: str, cell_name: str, key: str, *, has_resistors: bool = False
) -> None:
    deck_note: list[str] = []
    if has_resistors:
        deck_note = [
            "",
            "`layout.deck` is the deck this netlist was extracted with. A fresh",
            "klayout-tools 0.10.0 extraction of ADC_BLOCK writes the embedded",
            "comparator's two drawn poly resistors as three-terminal `X` cards,",
            "which the SPICE reader would otherwise take as calls to an",
            "undefined `ppolyf_u_1k` subcircuit and report as a `topology`",
            "mismatch against the `R` devices in the reference. Older committed",
            "candidate netlists still carry `R` cards and match either way.",
        ]
    nl.write_lvs_request(
        path,
        cell_name,
        key,
        [
            f"klt lvs request for the {cell_name} layout: the extracted layout",
            "netlist against the flat reference generated from",
            "design/adc-top/adc_top.spice (and, for ADC_BLOCK,",
            "design/comparator/comparator.spice).",
            "",
            "Both sides are pre-extracted / generated SPICE so NetlistSpiceReader",
            "parses both -- see layout/lvs/cells/lvs_request_match.json for the",
            "engine artifact that avoids. Paths resolve against THIS file's",
            "directory.",
            *deck_note,
        ],
        layout_deck=nl.EXTRACT_DECK if has_resistors else None,
    )


def emit_deliverables(
    netlist_path: str, outdir: str, *, expected_mos: int = 368
) -> dict:
    """Build and write the two-stream deliverable set from `netlist_path`.

    For each of `adc_top` (the stream whose LVS target is exactly
    `netlist_path`) and `adc_block` (the same block with the comparator from
    `design/comparator/comparator.spice` assembled in), this draws the
    layout, asserts its dbu, on-grid geometry and exact contacts, and writes
    `{key}.gds`, `{key}.ref.spice` and `{key}.lvs.json` into `outdir`.

    ONE loop for this module's `main()` and both `candidates/` generators
    (issue #1111): three copies had drifted -- the acquisition-leg candidate
    shipped without the two geometry assertions, and the bank-fold candidate
    wrote `area.json` once per stream.

    `expected_mos` is the transistor count `build` asserts: the ratified 368,
    or a candidate netlist's own count.

    Returns the `adc_block` `info` dict (`build`'s tally), so the caller
    writes its `area.json` from the stream that has the comparator.
    """
    subckts = nl.parse(netlist_path)
    block_subckt(subckts)
    comparator_subckts = nl.parse(
        os.path.join(nl.design_dir(HERE), "comparator", "comparator.spice")
    )

    tally_info = None
    for key, cell_name, cmp_subckts in (
        ("adc_top", CELL_NAME, None),
        ("adc_block", BLOCK_CELL_NAME, comparator_subckts),
    ):
        layout, info = build(
            subckts, cmp_subckts, cell_name=cell_name, expected_mos=expected_mos
        )
        assert layout.dbu == geo.DBU_UM, f"dbu drifted to {layout.dbu}"
        geo.assert_on_grid(layout)
        geo.assert_contacts_exact(layout)
        layout.write(os.path.join(outdir, f"{key}.gds"), geo.save_options())
        write_reference(
            os.path.join(outdir, f"{key}.ref.spice"), info, cell_name, key
        )
        write_request(
            os.path.join(outdir, f"{key}.lvs.json"),
            cell_name,
            key,
            # The same condition `write_reference` above states the resistors
            # under: the embedded comparator's two drawn poly resistors.
            has_resistors=cmp_subckts is not None,
        )
        box = layout.cell(cell_name).bbox()
        print(
            f"wrote {key}.gds  transistors={info['transistor_count']}  "
            f"caps={info['cap_count']}  "
            f"{box.width() * geo.DBU_UM:.1f} x {box.height() * geo.DBU_UM:.1f} um "
            f"= {geo.area_um2(box) / 1e6:.5f} mm^2"
        )
        tally_info = info
    return tally_info


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--outdir", default=HERE)
    args = parser.parse_args()

    design = nl.design_dir(HERE)
    tally_info = emit_deliverables(
        os.path.join(design, "adc-top", "adc_top.spice"), args.outdir
    )

    # Per-weight unit-position census, so the tiling is auditable without
    # re-running the generator.
    census: dict[str, int] = {}
    for group in tally_info["assignment"].values():
        census[group] = census.get(group, 0) + 1
    tally = {
        "_comment": [
            "As-drawn area tally for the design/adc-top/ block layout, written",
            "by layout/adc-top/gen_adc_top.py. Areas are bounding-box areas in",
            "um^2 at this layout's 0.001 um database unit. Compared against the",
            "ratified < 0.1 mm^2 area row (DR-0006) in layout/adc-top/README.md,",
            "which supersedes layout/floorplan-matching-plan.md Sec 4's",
            "planning estimate per that section's own instruction.",
            "",
            "`block_total` is ADC_BLOCK: the assembled stream (CDAC arrays,",
            "decode banks, sampling switches, comparator, guard rings and the",
            "reserved SAR-logic region). ADC_TOP -- the same block without the",
            "comparator -- is the stream whose LVS target is exactly",
            "design/adc-top/adc_top.spice.",
        ],
        "areas_um2": tally_info["areas"],
        "dimensions_um": tally_info["dimensions_um"],
        "transistor_count": tally_info["transistor_count"],
        "unit_cap_device_count": tally_info["cap_count"],
        "unit_cap_positions_per_side": ARRAY_COLS * ARRAY_ROWS,
        "unit_cap_census_per_side": census,
    }
    with open(os.path.join(args.outdir, "area.json"), "w", encoding="utf-8") as fh:
        json.dump(tally, fh, indent=2, sort_keys=True)
        fh.write("\n")
    print(f"  unit-cap census per side: {census}")

    # The block's interface as drawn (issue #1382): every edge pin's layer,
    # pad and edge; every interior label's trunk and computed reach column.
    # Written for ADC_BLOCK, the stream an integrator places.
    manifest = dict(tally_info["edge_pins"])
    manifest["_comment"] = [
        "ADC_BLOCK's interface as drawn, written by",
        "layout/adc-top/gen_adc_top.py beside area.json. Coordinates are um",
        "in the GDS's own frame (the cell is not re-origined), rounded to the",
        "nm they are drawn on. A pin with an `edge` is a Metal2 (36/0) pad",
        "flush with that boundary, named by a 36/10 label on the pad and",
        "carried in to one Via1 on its trunk by a Metal2 strap; `pad_um` and",
        "every `strap_um` entry are [left, bottom, right, top].",
        "",
        "An `interior` pin is a Metal1 (34/0) label left where its net is",
        "routed. `clear_column_um` is a column, computed by the generator and",
        "not drawn, at which a Metal2 strap from that trunk to the SOUTH",
        "boundary touches no Metal2 in the block -- null if there is none.",
        "The stack is that of the klt gf180mcu extraction deck, so `layer`",
        "names a GDS layer/datatype, not a PDK drawing layer.",
    ]
    pins_path = os.path.join(args.outdir, "adc_block.pins.json")
    with open(pins_path, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)
        fh.write("\n")
    print(f"  edge pins: {manifest['edges']['west']}; {manifest['edges']['south']}")


if __name__ == "__main__":
    main()
