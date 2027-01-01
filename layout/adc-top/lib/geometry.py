#!/usr/bin/env python3
"""Shared gf180mcu layout primitives for the `design/adc-top/` block layout
(issue #57).

WHAT THIS IS
------------
A small, hand-rolled cell library -- MOSFET generation, a two-layer
(Metal1 trunk / Poly2 riser) channel router, guard rings, and a MiM
capacitor footprint drawer -- built directly against the pip `klayout`
package's batch database API. Same API and same reason as
`layout/drc/cells/gen_sw_unit.py` and `layout/lvs/cells/gen_lvs_unit.py`
already use: `klt` has no layout-generation verb for arbitrary geometry
(`klt gen`'s PCell harness generates single parametrised primitives, not a
placed-and-routed block; the general capability is upstream epic
2AMLogic/klayout-tools#152). This module generalises that one-proof-device
pattern into the reusable devices and routing this block's schematic
(`design/adc-top/adc_top.spice`) actually instantiates -- see
`../README.md` for the full design-to-layout mapping and every stated
deviation.

THE ROUTING MODEL, AND WHY IT LOOKS LIKE THIS
---------------------------------------------
When this library was written, `klt extract`'s gf180mcu `ExtractionDeck`
declared exactly ONE metal level (`metals=((34, 0),)`) and no via layers, so
the only interconnect the LVS flow could see was **Metal1 plus Poly2** (poly
is a registered, connected region, joined to Metal1 only through Contact).
Every net therefore had to close in a *two-layer planar* graph, which is the
single biggest shape driver in this directory.

The pinned deck now carries the full Metal1-Metal5 / Via1-Via4 stack
(upstream klayout-tools#220/#238, picked up by the pin bump in issue #70),
so that constraint is no longer forced. The transistor-level routing below
is nevertheless left exactly as it was: it is drawn, DRC-clean and
LVS-matched, and re-routing 323 devices onto a five-level stack is a
distinct piece of work with its own evidence to produce -- not a free
side-effect of a toolchain bump. What DOES use the upper levels is the MiM
capacitor stack at the bottom of this file, which cannot be a recognised
device without them.

The construction that makes two layers sufficient, applied uniformly to
every cell here:

* **Devices sit in one row**, gate heads pointing DOWN, NMOS columns first
  then PMOS columns (so a single Nwell island covers every PMOS in the row
  and `nwell.space.1` never applies inside a cell at all).
* **Every net gets one horizontal Metal1 "trunk"**, stacked in a routing
  channel below the device row, one trunk per net, at its own Y slot.
* **Every device terminal drops to its trunk on a vertical Poly2 "riser"**
  at that terminal's own X. Poly2 passes *under* every foreign trunk
  without connecting to it (there is no poly<->metal1 connect in the deck;
  only Contact joins them), and touches its own trunk through exactly one
  Contact. A gate riser is simply the gate head's own poly extended
  downward -- no contact needed at the device end.

This is a real, if deliberately unclever, channel-routing discipline: it is
correct by construction for any net list, and every crossing it makes is a
Metal1-over-Poly2 crossing, which carries no connectivity. A first cut of
this library instead ran per-net Metal1 buses with Metal1 stubs; `klt
extract` caught it merging four nets into one (`"clk,clkb,vin,vout"`), which
is exactly the defect this scheme cannot express.

DEVICE CONSTRUCTION: single-finger, not classic interdigitated multi-finger
--------------------------------------------------------------------------
Every MOSFET below is drawn as ONE gate stripe crossing ONE active island at
its full drawn channel width `W` -- not as N parallel narrow fingers tied by
a shared source/drain bus, which is the layout style a real tapeout of a
40/80 um device would use. Deliberate and stated (see `../README.md`
"Deviation: single-finger devices"), driven by two independent facts:

1. `design/adc-top/adc_top.spice` itself models every switch leg as ONE
   lumped SPICE device at its full W -- that is this issue's literal LVS
   target.
2. `klt`'s LVS engine (`klayout_tools/lvs.py`, wrapping
   `klayout.db.NetlistComparer`) never calls `Netlist.combine_devices()` on
   either side. A finger-interleaved layout extracts as N parallel MOSFETs
   per leg, which the comparer reports as `device.unmatched` against a
   single-lumped-device reference -- confirmed by reading `lvs.py` in the
   pinned `klt`, not assumed.

CONTACT RULE (CO.1): exact 0.22 x 0.22 um squares, everywhere
--------------------------------------------------------------
The real gf180mcu DRM (`CO.1`) draws contacts as a fixed 0.22 x 0.22 um
square in an array, and every Contact-layer shape this module draws is now
that exact square: source/drain terminals are tiled by `contact_array`
(the tiler the well taps have used since issue #356) and the riser/strap
cut is `CO_SIDE` square. History: the S/D contacts were once drawn as one
wide bar spanning the terminal, which the pinned 0.6.0 deck accepted
because its `contact.width.1` enforces only the MINIMUM-width half of the
rule -- but the 0.8.0 deck enforces both halves (fixed-size max,
klayout-tools#2370) and fired `contact.width.1` 2336 times on `adc_block`
alone, so the bars were replaced (issue #837; measured cost there:
`adc_block` Contact shapes 7570 -> 20328, S/D contact area down to 38 %
of the bars'). `assert_contacts_exact()` at every generator write site is
the write-time guard. See `../README.md`.

DATABASE UNIT
-------------
Written at the KLayout default dbu of 0.001 um (1 nm), same convention as
`layout/drc/cells/gen_sw_unit.py` / `layout/lvs/cells/gen_lvs_unit.py`, for
the same reason: `klt`'s decks author their thresholds in nanometres.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field

import klayout.db as kdb

# `layout/` is a plain directory, not an installed package. This module is
# imported as `lib.geometry` by callers that have already put `layout/adc-top`
# (not `layout/`) on `sys.path`, so `klt_env` -- three directories up from
# this file -- needs its own explicit path setup, same pattern
# `run_lvs.py`/`run_drc.py` use for the same module.
_LAYOUT_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), os.pardir, os.pardir)
)
if _LAYOUT_DIR not in sys.path:
    sys.path.insert(0, _LAYOUT_DIR)

from klt_env import save_options  # noqa: E402  (import follows the sys.path setup above)

DBU_UM = 0.001  # 1 nm; every coordinate in this module is in nanometres.

#: gf180mcu manufacturing grid (nm): the PDK runset's `OFFGRID` group under
#: klayout-tools 0.8.0 rejects any vertex that is not a multiple of 5 nm.
#: The pinned 0.6.0 deck has no such rule, so nothing downstream catches an
#: off-grid vertex -- `assert_on_grid()` at every generator write site is
#: this repo's stand-in for it (issue #839).
GRID_NM = 5

#: `CO.1`: gf180mcu draws a contact as an EXACT 0.22 x 0.22 um square. The
#: 0.8.0 deck's `contact.width.1` enforces BOTH halves of that
#: (`threshold_dbu=220` and `threshold_max_dbu=220`, klayout-tools#2370);
#: the pinned 0.6.0 deck checks only the minimum half, which is why the
#: source/drain contact bars this module once drew passed it. Every
#: Contact-layer shape is now this square (issue #837): `contact_array`
#: tiles the source/drain, tap and guard-ring bands with it, and the
#: riser/strap cut is it. `assert_contacts_exact()` guards it at write
#: time. This constant is the rule itself; it lives above the construction
#: constants because they assert against it.
CO_SIDE = 220

# --- gf180mcu drawn layers (layer/datatype) ------------------------------
# The five the `klt drc` / `klt extract` gf180mcu decks actually read, plus
# the Metal1 text purpose used for net naming.
L_NWELL = (21, 0)
L_COMP = (22, 0)
L_POLY2 = (30, 0)
L_CONTACT = (33, 0)
L_METAL1 = (34, 0)
L_METAL1_LABEL = (34, 10)  # text/label purpose -- EXTRACTION_DECK.metal_labels

# --- implant layers (gf180mcu) -------------------------------------------
# Drawn on the tap structures below -- the n+ well taps inside each Nwell
# island and the p+ substrate-tie guard rings -- AND, since DR-0047 (issue
# #836), as one merged source/drain implant region per polarity per
# placement group (`draw_sd_implants`): NMOS S/D carries `Nplus`, PMOS S/D
# carries `Pplus`, no Nwell predicate on either (NMOS sits in the undrawn
# p-substrate). DR-0032's second revisit trigger -- "the curated deck gains
# implant rules" -- fired when klayout-tools 0.8.0 added the DRM's
# `7.8 Nplus` / `7.9 Pplus` sections (width/space 400, gate-region
# enclosure 230, COMP enclosure 160, cross-space to the opposite implant's
# diffusion 160), and with it DR-0032's "geometry no rule in the pinned
# deck checks" rationale and DR-0035's taps-only scope both lapsed; the
# committed 0.6.0 deck still names neither layer, which is why the pinned
# flow's `clean` verdicts are unaffected by drawing them.
L_PPLUS = (31, 0)  # p+ implant -- PMOS S/D, substrate ties
L_NPLUS = (32, 0)  # n+ implant -- NMOS S/D, Nwell taps (`klt erc` ties[].tap_requires)

# --- Upper routing stack (gf180mcu) --------------------------------------
# Metal1-Metal5 and Via1-Via4 are ALL part of `klt extract`'s gf180mcu
# `ExtractionDeck` connectivity at this repo's pinned commit (upstream
# klayout-tools#220/#238) -- `vias[i]` joins `metals[i]` to `metals[i+1]`.
# Anything drawn on them is real connectivity, not decoration.
L_VIA1 = (35, 0)
L_METAL2 = (36, 0)
L_METAL2_LABEL = (36, 10)  # text/label purpose -- EXTRACTION_DECK.metal_labels
L_VIA2 = (38, 0)
L_METAL3 = (42, 0)
L_VIA3 = (40, 0)

# --- MiM capacitor stack (gf180mcu, DRM 10.4.2 "MIM Option B") -----------
# The bottom plate is Metal4, the top plate is FuseTop, and Via4 lands on
# FuseTop to bring the top plate up to Metal5 -- the 5LM stack this repo's
# `gf180mcuD` variant is wired for (sim/harness/pdk.py's
# `MIM_STACK_BY_VARIANT`). `CAP_MK` + `MIM_L_MK` over the FuseTop plate are
# what make the stack a recognised `cap_mim_2f0_m4m5_noshield` DEVICE rather
# than three inert polygons: the gf180mcu extraction deck derives
# `fusetop.interacting(cap_mk).interacting(mim_l_mk)` exactly as the PDK's
# own KLayout LVS deck does. Both the DRC rules (`mim.enclosing.fusetop.1`,
# `mim.space.1`, `mim.enclosing.via4.1`) and the device recognition arrived
# upstream AFTER this directory was first written -- see ../toolchain.json.
L_METAL4 = (46, 0)  # MiM bottom plate
L_VIA4 = (41, 0)  # top-plate via, FuseTop -> Metal5
L_FUSETOP = (75, 0)  # MiM top plate
L_METAL5 = (81, 0)  # top-plate routing metal
L_METAL5_LABEL = (81, 10)  # text/label purpose -- EXTRACTION_DECK.metal_labels
L_CAP_MK = (117, 5)  # capacitor mark
L_MIM_L_MK = (117, 10)  # MiM-L mark

# --- Drawn-resistor markers (gf180mcu, issue #118) ------------------------
# `klt extract`'s gf180mcu `ResistorDevice` entries (klayout-tools#222/#299,
# see `../README.md` "Resistors" and `place.draw_poly_resistor`) recognise a
# marked Poly2 body as a real device instead of an ordinary conductor:
#   SAB (49/0) + RES_MK (110/5), no Resistor       -> `ppolyf_u`    350 ohm/sq
#   SAB (49/0) + RES_MK (110/5) + Resistor (62/0)  -> `ppolyf_u_1k` 1000 ohm/sq
# The PDK's own `_2k`/`_3k` high-sheet-rho flavours share the SAME drawn
# `Resistor`-marked geometry (selected only by a build-time deck option this
# curated deck does not model) and are therefore NOT reachable by drawing
# anything different -- `2AMLogic/klayout-tools#595`, open upstream.
L_SAB = (49, 0)  # salicide block -- REQUIRED, not optional, for either flavour
L_RES_MK = (110, 5)  # resistor mark
L_RESISTOR = (62, 0)  # high-sheet-rho selector -> ppolyf_u_1k (this deck's only wired flavour)

LAYER_NAMES = {
    L_NWELL: "Nwell",
    L_COMP: "Comp",
    L_POLY2: "Poly2",
    L_CONTACT: "Contact",
    L_METAL1: "Metal1",
    L_METAL1_LABEL: "Metal1.label",
    L_PPLUS: "Pplus",
    L_NPLUS: "Nplus",
    L_VIA1: "Via1",
    L_METAL2: "Metal2",
    L_METAL2_LABEL: "Metal2.label",
    L_VIA2: "Via2",
    L_METAL3: "Metal3",
    L_VIA3: "Via3",
    L_VIA4: "Via4",
    L_METAL4: "Metal4",
    L_FUSETOP: "FuseTop",
    L_METAL5: "Metal5",
    L_METAL5_LABEL: "Metal5.label",
    L_CAP_MK: "CAP_MK",
    L_MIM_L_MK: "MIM_L_MK",
    L_SAB: "SAB",
    L_RES_MK: "RES_MK",
    L_RESISTOR: "Resistor",
}

# --- Construction constants (nm; dbu = 1 nm) -----------------------------
# Every margin is chosen with headroom over the gf180mcu deck's own
# thresholds (poly2.width 180, poly2.space 240, comp.width 220,
# comp.space 280, contact.width 220, contact.space 250, metal1.width 230,
# metal1.space 230, *.enclosing.contact 70, nwell.space 600,
# nwell.enclosing.comp 120 -- read from `klayout_tools.decks.get_deck`,
# not from the DRM) so DRC-cleanliness is a property of the construction
# rather than a per-instance balancing act.
SD_EXT = 1100  # source/drain active extension beyond the gate edge, each side
GATE_TO_SD_CONTACT_GAP = 650  # gate edge -> near edge of the S/D contact band (and its Metal1 pad)
SD_CONTACT_THICKNESS = 260  # S/D contact band thickness along the channel-length axis (the band the CO.1 array tiles; it still sizes the Metal1 pad)
SD_CONTACT_Y_MARGIN = 150  # inset from the active island's Y edges to the S/D contact
GATE_HEAD_H = 600  # active island's bottom edge -> gate head's bottom edge
#: `PL.4_LV`: Poly2 extends at least 0.22 um beyond COMP (gate end cap). Drawn
#: with 10 nm of headroom, which also stops short of a well tap's `Nplus`
#: (240 nm above the tallest PMOS active). Neither this nor the next rule is in
#: the curated `klt drc` deck (issue #1402); `assert_gate_geometry()` is the
#: guard.
GATE_END_CAP = 230
#: `PL.5a_LV`/`PL.5b_LV`: field Poly2 to COMP at least 0.1 um. The gate head's
#: top edge sits this far below the active island, again with headroom. The
#: head's bottom edge (`GATE_HEAD_H`) does not move, so the risers and routing
#: channel below it are unaffected.
GATE_HEAD_GAP = 150
_PL4_END_CAP_MIN = 220
_PL5_POLY_COMP_SPACE_MIN = 100
assert GATE_END_CAP >= _PL4_END_CAP_MIN, "gate end cap violates PL.4"
assert GATE_HEAD_GAP >= _PL5_POLY_COMP_SPACE_MIN, "gate head violates PL.5a/PL.5b"
GATE_HEAD_MARGIN = 300  # poly2 head overhang beyond the gate stripe, each side
METAL_PAD_MARGIN = 60  # metal1 pad overhang beyond its contact band, each side
#: Gap between adjacent device columns' active islands. This is the single
#: multiplier on every placed row's width -- a device row here is N columns
#: of `2 * SD_EXT + L` active plus N of these -- so it is the constant that
#: decides whether the assembled block fits its ratified area row (issue
#: #67). Set at `comp.space.1` (280) + 120 nm of headroom rather than at the
#: 900 nm this library was first written with: 900 was three times the rule
#: with no stated reason, and at 144 columns per decode bank it spent 72 um
#: of bank width on nothing. Every OTHER clearance across a column boundary
#: is looser than this one by construction and is asserted below, so
#: `comp.space.1` really is the binding rule here -- and it is a rule the
#: deck checks, so the choice is verified rather than argued.
COLUMN_GAP = 400
NWELL_MARGIN = 500  # Nwell overhang beyond the PMOS active it covers

RISER_W = 400  # Poly2 riser width (>= contact 240 + 2 x 70 enclosure)
RISER_CONTACT = CO_SIDE  # square contact side, riser <-> Metal1: CO.1's exact square (was 240, issue #837)
DROP_H = 600  # metal drop-stub reach below the gate head's bottom edge
RISER_CONTACT_TOP_OFF = 260  # head bottom -> top of the riser's upper contact
TRUNK_H = 340  # Metal1 trunk thickness
TRUNK_GAP = 280  # vertical gap between adjacent trunks (> metal1.space 230)
TRUNK_PITCH = TRUNK_H + TRUNK_GAP
CHANNEL_TOP_GAP = 500  # riser-zone height between DROP level and the first trunk

# Symbolic clearance checks, asserted at import so a future constant edit
# cannot quietly produce a DRC-dirty library. Each is independent of L and W.
_METAL1_SPACE_MIN = 230
_METAL1_WIDTH_MIN = 230
_POLY2_SPACE_MIN = 240
_CONTACT_SPACE_MIN = 250
_COMP_SPACE_MIN = 280
#: `nwell.space.1`. Not used by anything in THIS module (a row draws one
#: Nwell island per placed group -- see `draw_shared_nwell`), but `place.py`
#: sizes its inter-group keepout against it and asserts the drawn result, so
#: the threshold lives here beside the other four rather than in two places.
_NWELL_SPACE_MIN = 600
# `nwell.enclosing.comp.1` is a *containment* rule (satisfied by
# `NWELL_MARGIN`); the DRM's separate "Nwell to unrelated COMP" rule is NOT
# in the pinned deck at all, so it cannot be verified here. `place.py` keeps
# its own keepout at `_NWELL_SPACE_MIN` + headroom anyway, which is the same
# by-construction discipline the MiM stack's spacing uses -- a design-time
# argument, stated as such, not a checked result.

#: X distance from the gate stripe's own edge to the centre of the nearest
#: source/drain riser, i.e. how far apart the gate poly (head) and an S/D
#: poly riser sit.
_GATE_EDGE_TO_SD_RISER = GATE_TO_SD_CONTACT_GAP + SD_CONTACT_THICKNESS // 2
assert _GATE_EDGE_TO_SD_RISER - GATE_HEAD_MARGIN - RISER_W // 2 >= _POLY2_SPACE_MIN, (
    "gate head / S-D poly riser clearance violates poly2.space.1"
)
#: Metal1 S/D drop stub (pad width) vs. the gate head's Metal1 -- there is
#: no Metal1 in the head in this construction (the gate riser is poly all
#: the way down), so the only Metal1-to-Metal1 clearance inside a device is
#: source stub vs. drain stub, which is 2 x _GATE_EDGE_TO_SD_RISER apart.
_SD_PAD_W = SD_CONTACT_THICKNESS + 2 * METAL_PAD_MARGIN
assert 2 * _GATE_EDGE_TO_SD_RISER - _SD_PAD_W >= _METAL1_SPACE_MIN, (
    "source/drain drop stubs violate metal1.space.1"
)
assert RISER_W - RISER_CONTACT >= 2 * 70, "riser too narrow for poly2.enclosing.contact.1"
assert TRUNK_GAP >= _METAL1_SPACE_MIN, "trunk pitch violates metal1.space.1"
assert TRUNK_H - RISER_CONTACT >= 0, "trunk too thin to hold a riser contact"
#: `comp.enclosing.contact.1` (70nm) on the source/drain contact array's
#: outer edge: the array's containing band is the old bar footprint, whose
#: far edge sits `GATE_TO_SD_CONTACT_GAP + SD_CONTACT_THICKNESS` past the
#: gate edge, inside an active island that reaches `SD_EXT`; the cuts
#: themselves land 20 nm inside that band, so the band bound below is the
#: conservative one.
assert SD_EXT - GATE_TO_SD_CONTACT_GAP - SD_CONTACT_THICKNESS >= 70 + 100, (
    "source/drain contact array violates comp.enclosing.contact.1"
)

#: Everything that crosses a COLUMN boundary, so `COLUMN_GAP` can be set
#: from the one rule that actually binds it (`comp.space.1`) instead of from
#: a round number three times larger than any of them. Distance between the
#: nearest risers of two adjacent columns: A's drain riser to B's source
#: riser, both inset `SD_EXT - _GATE_EDGE_TO_SD_RISER` from their own active
#: island's outer edge.
_COLUMN_RISER_PITCH = 2 * SD_EXT + COLUMN_GAP - 2 * _GATE_EDGE_TO_SD_RISER
assert COLUMN_GAP >= _COMP_SPACE_MIN + 100, (
    "adjacent device columns' active islands violate comp.space.1"
)
assert _COLUMN_RISER_PITCH - RISER_W >= _POLY2_SPACE_MIN, (
    "adjacent device columns' S/D poly risers violate poly2.space.1"
)
assert _COLUMN_RISER_PITCH - _SD_PAD_W >= _METAL1_SPACE_MIN, (
    "adjacent device columns' S/D drop stubs violate metal1.space.1"
)
#: The cut is `CO_SIDE` wide and the containing band `SD_CONTACT_THICKNESS`
#: (260), so replacing the bar with an array only widened every cut-to-cut
#: gap across a column boundary; asserted at the cut width, the binding
#: dimension.
assert _COLUMN_RISER_PITCH - CO_SIDE >= _CONTACT_SPACE_MIN, (
    "adjacent device columns' S/D contact arrays violate contact.space.1"
)
assert 2 * SD_EXT + COLUMN_GAP - 2 * GATE_HEAD_MARGIN >= _POLY2_SPACE_MIN, (
    "adjacent device columns' gate heads violate poly2.space.1"
)

# --- tap structures (nm) --------------------------------------------------
# Everything in this section feeds the same `contact_array` tiler the
# source/drain terminals now use (issue #837). Before that tiler existed
# the taps were the ONE structure already drawn to the DRM's exact square
# (issue #356), because a tap ring or strip is not multiplied by the
# device count: a decode bank draws 224 source/drain terminals per side,
# but there are only 25 well taps and two guard rings in the whole block,
# so drawing them manufacturably (~5.4 k shapes) rather than merely
# deck-clean cost nothing that mattered.
#: `CO.2a` (`contact.space.1`, 250 nm) plus 10 nm, so the array does not sit
#: exactly on the threshold it is checked against -- the same "rule plus
#: stated headroom" discipline every other constant in this module follows.
CO_SPACE = 260
#: Array pitch: one cut plus one space. Both halves are rules the pinned
#: deck checks, so the pitch is a falsifiable claim rather than a choice.
CO_PITCH = CO_SIDE + CO_SPACE
#: `comp.enclosing.contact.1` / `poly2.enclosing.contact.1` (70 nm). Used as
#: the minimum inset of a contact array from the diffusion that holds it.
CO_ENCLOSURE = 70

#: Height of the n+ well-tap strip `draw_shared_nwell` draws above the PMOS
#: actives its island covers. One contact row plus `comp.enclosing.contact.1`
#: on both edges, rounded up to leave 90 nm rather than the bare 70.
TAP_COMP_H = 400
#: Gap between the tallest PMOS active in a group and the tap strip above
#: it. `comp.space.1` (280) plus 120 nm, matching `COLUMN_GAP`'s discipline.
TAP_ACTIVE_GAP = 400
#: Extra Nwell height one tap strip costs, per island. THIS is the number
#: that reopens the DR-0024 area budget: it is added once per stacked device
#: row in the block, not once per island.
TAP_STRIP_H = TAP_ACTIVE_GAP + TAP_COMP_H
#: Implant (`Nplus`/`Pplus`) overhang beyond the TAP diffusion it marks.
#: The real DRM asks for 0.16 um (the 0.8.0 deck's `nplus.enclosing.comp.1`
#: / `pplus.enclosing.comp.1`, NP.5b/PP.5b); the pinned 0.6.0 deck names
#: 31/0 and 32/0 in no rule at all (checked, not assumed -- see DR-0032's
#: second revisit trigger), so before the S/D derivation existed this was a
#: by-construction number. It is now the checked threshold itself, drawn
#: exactly: the only `Nplus`/`Pplus` it sizes is the 25 tap strips and the
#: two guard rings, none of which carries a gate, so the larger
#: `SD_IMPLANT_MARGIN` below cannot apply to them.
IMPLANT_MARGIN = 160

# --- source/drain implants (nm) -------------------------------------------
# One merged implant region per polarity per placement group (DR-0047,
# issue #836), sized against the 0.8.0 deck's DRM 7.8 Nplus / 7.9 Pplus
# sections -- enumerated from `klayout_tools.decks.get_deck("gf180mcu")`
# at klayout-tools==0.8.0 before any geometry was chosen, per that issue's
# first acceptance criterion:
#
#   nplus.width.1 / pplus.width.1            (NP.1/PP.1)   400
#   nplus.space.1 / pplus.space.1            (NP.2/PP.2)   400
#   nplus.space.pcomp.1  near a well         (NP.3a)       160
#   nplus.space.pcomp.far.1                  (NP.3cii)      80
#   pplus.space.ncomp.1                      (PP.3a)       160
#   nplus.enclosing.poly2.1 / pplus.…        (NP.5a/PP.5a) 230
#   nplus.enclosing.comp.1 / pplus.… near    (NP.5b/PP.5b) 160
#   pplus.enclosing.comp.far.1               (PP.5di)       20
#   nplus.ongrid.1 / pplus.ongrid.1          (OFFGRID)       5
#
# The binding one is the gate-region enclosure (230): a transistor gate is
# a full-height Poly2 stripe over COMP, so an implant that covers a device
# must clear the ACTIVE's top and bottom edges by the full 230, not just
# the 160 the diffusion enclosure asks for. No rule spaces Nplus against
# Pplus directly -- the cross-spaces are measured to the opposite
# implant's DIFFUSION (PCOMP = Pplus & COMP, NCOMP = Nplus & COMP) -- so
# the only cross constraint at the PMOS-to-tap boundary is
# TAP_ACTIVE_GAP against 160 on both sides.
_IMPLANT_SPACE_MIN = 400  # nplus.space.1 / pplus.space.1
_IMPLANT_GATE_ENCL_MIN = 230  # nplus/pplus.enclosing.poly2.1 (NP.5a/PP.5a)
_IMPLANT_COMP_ENCL_MIN = 160  # nplus/pplus.enclosing.comp.1 (NP.5b/PP.5b)
_IMPLANT_CROSS_SPACE_MIN = 160  # nplus.space.pcomp.1 / pplus.space.ncomp.1
#: S/D implant overhang beyond the merged active region it covers, every
#: side. Exactly NP.5a/PP.5a's 230: the Y margins face the gate stripes'
#: own edges (gate meets active top/bottom), so 230 is the minimum legal
#: value, and going larger would eat the Pplus-to-tap-NCOMP cross-space
#: (`TAP_ACTIVE_GAP - SD_IMPLANT_MARGIN >= 160` leaves at most 240).
SD_IMPLANT_MARGIN = 230

assert SD_IMPLANT_MARGIN >= _IMPLANT_GATE_ENCL_MIN, (
    "S/D implant overhang violates nplus/pplus.enclosing.poly2.1 (NP.5a/PP.5a)"
)
assert SD_IMPLANT_MARGIN >= _IMPLANT_COMP_ENCL_MIN, (
    "S/D implant overhang violates nplus/pplus.enclosing.comp.1 (NP.5b/PP.5b)"
)
assert SD_IMPLANT_MARGIN % GRID_NM == 0, (
    "S/D implant overhang is off the 5 nm manufacturing grid (pplus.ongrid.1)"
)
assert TAP_ACTIVE_GAP - SD_IMPLANT_MARGIN >= _IMPLANT_CROSS_SPACE_MIN, (
    "PMOS Pplus to the tap strip's NCOMP is under pplus.space.ncomp.1 (PP.3a)"
)
assert TAP_ACTIVE_GAP - IMPLANT_MARGIN >= _IMPLANT_CROSS_SPACE_MIN, (
    "tap Nplus to the PMOS PCOMP is under nplus.space.pcomp.1 (NP.3a)"
)
assert NWELL_MARGIN >= SD_IMPLANT_MARGIN, (
    "PMOS Pplus escapes the Nwell island it must stay inside"
)

assert TAP_COMP_H >= CO_SIDE + 2 * CO_ENCLOSURE, (
    "well-tap strip too thin for comp.enclosing.contact.1"
)
assert TAP_COMP_H >= _METAL1_WIDTH_MIN, (
    "well-tap strip's Metal1 bar violates metal1.width.1"
)
assert TAP_ACTIVE_GAP >= _COMP_SPACE_MIN, (
    "well-tap strip violates comp.space.1 against the PMOS active below it"
)
assert CO_PITCH - CO_SIDE >= _CONTACT_SPACE_MIN, "contact array violates contact.space.1"

#: The DRM latch-up tap reach at the 3.3 V column (nm): every COMP polygon
#: inside a well must come within 20 um of an n+ well tap (DF.13_LV, the
#: 0.8.0 deck's `comp.tap_distance.nwell.lv.1`), and every COMP polygon
#: outside every well within 20 um of a p+ substrate tie (DF.14_LV,
#: `comp.tap_distance.psub.lv.1`). The pinned 0.6.0 deck carries neither
#: rule -- this constant cites the DRM number the 0.8.0 deck transcribes,
#: not anything the pinned flow checks, which is exactly why the structures
#: sized from it are drawn unconditionally rather than gated on a deck
#: version.
TAP_DISTANCE_LV = 20000
#: Tallest PMOS active column that ONE top tap strip still covers. The
#: 0.8.0 deck selects whole COMP polygons: an S/D stripe is legal iff it
#: intersects the tap strip's reach region (the strip grown down by
#: `TAP_DISTANCE_LV`), so a column is covered iff its top edge is above the
#: reach's bottom edge, i.e. iff its height exceeds
#: `TAP_DISTANCE_LV - TAP_ACTIVE_GAP - TAP_COMP_H` (19200 nm) -- measured
#: on `adc_tgate_dum`, whose 35 um stripe under an 80 um neighbour was the
#: one DF.13 marker of issue #885. The extra 200 nm keeps the last covered
#: height clear of the exact boundary.
SECOND_WELL_TAP_MAX_COVERED = TAP_DISTANCE_LV - TAP_ACTIVE_GAP - TAP_COMP_H - 200
assert SECOND_WELL_TAP_MAX_COVERED >= TAP_COMP_H, (
    "second well-tap threshold is under one strip height"
)

#: Vertical clearance (nm) between the channel's lowest Metal1 trunk and the
#: per-row substrate-tie strip `place._draw_substrate_tie_strip` draws below
#: it: `metal1.space.1` (230) plus 270 nm of headroom, the same
#: threshold-plus-stated-headroom discipline as `COLUMN_GAP`. The strip's
#: Metal1, Comp and Pplus all sit this far below the deepest trunk, so every
#: one of them clears the packed channel by construction.
SUBTIE_M1_GAP = 500
#: X clearance (nm) between the tie strip's `Comp` right edge and the Poly2
#: stitch riser that carries the strip to the `vss` trunk: the riser's drawn
#: corridor reaches `RISER_W // 2 + 100` past the column centre (the
#: corridor `stitch` draws), and the Comp edge must clear it by
#: `comp.space.1` (280) -- the conservative stand-in for a comp-to-poly2
#: spacing the curated deck does not transcribe, argued the way
#: `NWELL_KEEPOUT` argues its unmodelled DRM rule. `stitch` also REFUSES a
#: corridor crossing Comp (a Poly2 strap over diffusion is a parasitic
#: MOSFET), so this constant is what keeps the riser column legal at all.
SUBTIE_RISER_COMP_CLEAR = (RISER_W // 2 + 100) + _COMP_SPACE_MIN
#: Clearance (nm) the strip's stitch corridor keeps from the flanking drop
#: risers of the column it occupies: `find_stitch_column`'s own demand, and
#: comfortably over `poly2.space.1`'s 240. The corridor sits in the widest
#: inter-riser gap of the row (`place._subtie_riser_column`), sized here so
#: the assertion below states the real requirement.
SUBTIE_RISER_COLUMN_CLEAR = 300
assert SUBTIE_RISER_COLUMN_CLEAR >= _POLY2_SPACE_MIN + 50, (
    "substrate-tie stitch corridor clearance is under poly2.space.1 plus "
    "stated headroom"
)
#: How far LEFT of `row_x0` (nm) a row without a wide-enough inter-riser gap
#: puts its strip stitch column instead (`place._draw_substrate_tie_strip`).
#: Rows whose devices share source/drain buses -- the decode banks, the
#: top-plate switch, the CDAC decode cell -- have no inter-riser gap wider
#: than the corridor plus its clearance anywhere between the first and last
#: riser, but NOTHING in this library draws Poly2 left of the row: the
#: only things there are Metal1 escape extensions (different layer, no
#: connectivity without a Contact). 1750 keeps the corridor and
#: `find_stitch_column`'s probe fully clear of the Comp, which ends at
#: `row_x0` on that side.
SUBTIE_FALLBACK_REACH = 1750
assert SUBTIE_FALLBACK_REACH >= SUBTIE_RISER_COMP_CLEAR + RISER_W // 2 + 100 + _COMP_SPACE_MIN, (
    "fallback stitch column is not clear of the strip's Comp"
)
assert CO_SIDE >= 220, "contact array violates contact.width.1"

# --- MiM capacitor construction (nm) -------------------------------------
# Unlike every constant above, these three are not "a threshold plus stated
# headroom": they are the DRM's own MiM numbers taken exactly, because the
# unit capacitor's PITCH is `plate + 2*MIM_M4_ENCLOSURE + MIM_M4_SPACE` and
# every nanometre of headroom here is multiplied by 1024 unit positions.
# Each is a rule the pinned deck CHECKS (`../toolchain.json`), so drawing at
# the threshold is a claim `klt drc` can falsify rather than an argument.
#: `mim.enclosing.fusetop.1` / DRM `MIMTM.3`: minimum MiM bottom-plate
#: (Metal4) overlap of the top plate (FuseTop), 0.6 um on every side.
MIM_M4_ENCLOSURE = 600
#: `mim.space.1` / DRM `MIMTM.1`: minimum MiM bottom-plate spacing to any
#: other bottom-plate metal, 1.2 um.
MIM_M4_SPACE = 1200
#: `mim.enclosing.via4.1` / DRM `MIMTM.2`: minimum MiM (virtual) bottom-plate
#: overlap of Via4, 0.4 um. The virtual bottom plate is `FuseTop` sized by
#: 1.06 um intersected with `Metal4`, which for this construction is exactly
#: the drawn Metal4 (it sits 0.6 um < 1.06 um outside FuseTop), so the drawn
#: rule is "Via4 at least 0.4 um inside the drawn Metal4".
MIM_VIA4_ENCLOSURE = 400
#: Via4 / Via3 / Via2 / Via1 side. No width or spacing rule in the pinned
#: deck covers any of the four (only `mim.enclosing.via4.1` mentions Via4 at
#: all), so this is sized from the DRM's own 0.26 um `Vn.1` square rather
#: than from anything the deck could check -- stated, not implied.
VIA_SIDE = 260
#: Metal enclosure of a via in the plate down-stack, each side.
VIA_METAL_MARGIN = 140
_METAL2_WIDTH_MIN = 280
_METAL2_SPACE_MIN = 280
_METAL5_WIDTH_MIN = 280
assert VIA_SIDE + 2 * VIA_METAL_MARGIN >= _METAL2_WIDTH_MIN, (
    "via landing pad narrower than metal2.width.1/metal3.width.1"
)
assert VIA_SIDE + 2 * VIA_METAL_MARGIN >= _METAL5_WIDTH_MIN, (
    "top-plate Via4 landing pad narrower than metal5.width.1"
)
#: `MIMTM.10(b)` (issue #1419): the MiM bottom plate "can only be connected
#: through the higher Via", and no Via3 may touch it. So the bottom plate's
#: contact is a **Via4 on a Metal4 landing tab** below the FuseTop plate,
#: where `MIMTM.5` (Via4 to FuseTop, 0.4 um) and `MIMTM.2` (virtual-plate
#: overlap of Via4, 0.4 um) leave exactly a 0.26 um cut:
#: 0.4 + 0.26 + 0.4 = 1.06 um of Metal4 beyond the plate. The 0.6 um ring
#: of `MIM_M4_ENCLOSURE` cannot hold it, which is why the footprint is no
#: longer square. The pinned deck checks both halves (`mim.enclosing.via4.1`
#: scopes to the virtual plate `FuseTop.sized(1.06) & Metal4`, which for a
#: tab of exactly this depth is the whole drawn Metal4); the Via3
#: prohibition itself is `layout/drc/mim_contacts.py`'s own check, because
#: the native `MIMTM.10` only sees a Via3 under FuseTop.
MIM_M4_LANDING = MIM_VIA4_ENCLOSURE + VIA_SIDE + MIM_VIA4_ENCLOSURE
assert MIM_M4_LANDING >= 1060, "bottom-plate landing shallower than MIMTM.5 + V4.1 + MIMTM.2"
#: The Metal4 patch that carries the Via4/Via3 pair of the down-stack
#: (`draw_mim_bottom_riser`). It is ROUTING metal, not the bottom plate: it
#: is electrically separate on Metal4 and joins the plate only through the
#: Metal5 strip, so its Via3 touches no plate conductor. `MIMTM.1` requires
#: `MIM_M4_SPACE` between routing Metal4 and every virtual bottom plate --
#: the cap's own tab above it and the next row's ring below it -- which is
#: what sets the array's row pitch.
MIM_DROP_PAD = VIA_SIDE + 2 * VIA_METAL_MARGIN
MIM_DROP_CHANNEL = MIM_M4_SPACE + MIM_DROP_PAD + MIM_M4_SPACE
#: Depth from the landing tab's bottom edge to the down-stack patch's
#: bottom edge: `MIMTM.1`'s clearance, then the patch.
MIM_DROP_DEPTH = MIM_M4_SPACE + MIM_DROP_PAD

#: Width of a top-level **Metal2 supply strap** (`stitch_metal2`, issue
#: #378). Deliberately the SAME width as the Poly2 riser it replaces, so a
#: strap drops into the existing corridor plan without moving a column: it
#: clears `metal2.width.1` (280) with 120 nm to spare and encloses its Via1
#: by 70 nm against a `metal2.enclosing.via1.1` of 10. Wider would be
#: lower-resistance, but resistance is not the limiting term once the strap
#: is metal at all -- 400 nm of Metal2 over a ~70 um corridor is ~16 ohm
#: nominal against the ~1.3 kohm the same corridor costs on Poly2 -- and
#: every extra nanometre is width the corridor has to find between whatever
#: else is already drawn there.
STRAP_W = RISER_W
_METAL2_VIA1_ENCLOSURE_MIN = 10  # `metal2.enclosing.via1.1` (V1.4a)
assert STRAP_W >= _METAL2_WIDTH_MIN, "supply strap violates metal2.width.1"
assert (STRAP_W - VIA_SIDE) // 2 >= _METAL2_VIA1_ENCLOSURE_MIN, (
    "supply strap too narrow to enclose its Via1 (metal2.enclosing.via1.1)"
)
#: `via1.width.1` (Vn.1, 260 nm) is an EXACT-size rule the pinned 0.6.0 deck
#: checks only the minimum half of; `VIA_SIDE` is already that exact 0.26 um
#: square, so the 0.8.0 deck's both-halves enforcement of `via1..via4.width.1`
#: (klayout-tools#2370) leaves it clean -- zero via markers measured under
#: 0.8.0 on this layout. No via geometry moved for issue #837.
assert VIA_SIDE >= 260, "supply-strap Via1 violates via1.width.1"
#: The strap lands its Via1 in the middle of a `TRUNK_H` Metal1 trunk.
#: `metal1.enclosing.via1.1` (V1.3a) is 0 nm in the pinned deck -- the
#: conductor BELOW the cut needs no overlap -- but the trunk still has to be
#: able to hold the cut at all.
assert TRUNK_H >= VIA_SIDE, "trunk too thin to hold a supply-strap Via1"


def snap(v: int) -> int:
    """Floor `v` onto the manufacturing grid (`GRID_NM`), in place-valued
    nanometres.

    Flooring, never rounding to nearest: a floored reserve or centring offset
    only ever *shrinks* the geometry it feeds, so every "rule plus stated
    headroom" claim in this module keeps its headroom across the snap
    (issue #839 -- `reserve_w`'s `// 3` in gen_adc_top.py is the origin this
    exists for, and the `// 2` centring in `contact_array` below is the
    propagation path it closes). That shrink argument covers `reserve_w` and
    the `contact_array` run origins; the `contact_array` *centre* snaps
    (`snap(band.center().x/.y)`) are translations, not shrinks -- flooring a
    centre shifts the whole run toward lower coordinates by up to
    `GRID_NM - 1` nm, giving one side's inset to the other instead of
    shrinking symmetrically -- so their rule margins are argued from the
    band's `CO_ENCLOSURE` inset plus the leftover modulo, not from this
    docstring.
    """
    return v - v % GRID_NM


def assert_on_grid(layout: kdb.Layout) -> None:
    """Assert every geometric vertex in `layout` is a multiple of `GRID_NM`.

    The pinned deck has no `OFFGRID` rule, so an off-grid vertex would
    otherwise ship invisibly: issue #839 measured 3100 violations under the
    0.8.0 deck on a stream the pinned deck called clean. Called immediately
    before every committed `layout.write(...)`; raises naming the offending
    cell, layer and vertex. Text labels are exempt -- a label position is
    not manufactured geometry, and no grid rule reads it.
    """
    for cell in layout.each_cell():
        for info in layout.layer_infos():
            shapes = cell.shapes(layout.find_layer(info))
            for shape in shapes.each():
                if shape.is_text():
                    continue
                if shape.is_box():
                    box = shape.box
                    points = (box.p1, box.p2)
                elif shape.is_polygon():
                    polygon = shape.polygon
                    points = list(polygon.each_point_hull())
                    for hole in range(polygon.holes()):
                        points.extend(polygon.each_point_hole(hole))
                elif shape.is_path():
                    points = [p for p in shape.path.each_point()]
                else:
                    raise AssertionError(
                        f"unchecked shape type in cell {cell.name} on layer "
                        f"{info}: teach assert_on_grid about it"
                    )
                for pt in points:
                    if pt.x % GRID_NM or pt.y % GRID_NM:
                        raise AssertionError(
                            f"off-grid vertex ({pt.x}, {pt.y}) in cell "
                            f"{cell.name} on layer {info}: not a multiple of "
                            f"the {GRID_NM} nm manufacturing grid (issue #839)"
                        )


def assert_contacts_exact(layout: kdb.Layout) -> None:
    """Assert every Contact-layer shape in `layout` is an exactly
    `CO_SIDE` x `CO_SIDE` axis-aligned box.

    CO.1's fixed 0.22 x 0.22 um square, BOTH halves of it: the 0.8.0
    deck's `contact.width.1` measures each shape's bounding box against a
    maximum as well as a minimum (`threshold_max_dbu`, klayout-tools#2370),
    so an over-long bar -- the shape this module used to draw on a
    source/drain terminal -- fired it 2336 times on `adc_block` alone
    (issue #837). Called beside `assert_on_grid()` immediately before
    every committed `layout.write(...)`: a constant edit that
    reintroduces a bar or a wrong-sized square fails the generator run
    itself, the same role the import-time clearance asserts play for
    spacing. Text is exempt, as in `assert_on_grid`.
    """
    layer = layout.find_layer(L_CONTACT)
    if layer is None:
        return
    for cell in layout.each_cell():
        for shape in cell.shapes(layer).each():
            if shape.is_text():
                continue
            if shape.is_box():
                box = shape.box
                ok = box.width() == CO_SIDE and box.height() == CO_SIDE
            else:
                box = shape.bbox()
                ok = False
            if not ok:
                raise AssertionError(
                    f"Contact shape {box.width()} x {box.height()} nm in "
                    f"cell {cell.name} on layer {L_CONTACT} is not the "
                    f"exact {CO_SIDE} x {CO_SIDE} nm square CO.1 fixes "
                    "(issue #837)"
                )


def assert_gate_geometry(layout: kdb.Layout) -> None:
    """Assert every MOSFET gate in `layout` has its Poly2 end caps and no
    Poly2 edge runs closer to COMP than `PL.5a/b` allows.

    The curated `klt drc` deck reports neither (issue #1402), so this is
    called beside `assert_on_grid()` before every committed
    `layout.write(...)`. A gate is `Poly2 AND COMP`; current flows along X
    everywhere in this library, so the end caps are the `PL.4` rectangles
    above and below it (below, the stripe running into the head covers it).
    """
    comp_i = layout.find_layer(L_COMP)
    poly_i = layout.find_layer(L_POLY2)
    if comp_i is None or poly_i is None:
        # `make_layout()` registers both, so this is a renamed layer spec or a
        # foreign layout: fail closed rather than check nothing.
        raise AssertionError("gate guard: COMP or Poly2 layer is not registered")
    for top in layout.top_cells():
        comp = kdb.Region(top.begin_shapes_rec(comp_i)).merged()
        poly = kdb.Region(top.begin_shapes_rec(poly_i)).merged()
        caps = kdb.Region()
        for gate in (poly & comp).each():
            box = gate.bbox()
            for y0, y1 in (
                (box.top, box.top + _PL4_END_CAP_MIN),
                (box.bottom - _PL4_END_CAP_MIN, box.bottom),
            ):
                caps.insert(kdb.Box(box.left, y0, box.right, y1))
        missing = caps.merged() - poly
        if not missing.is_empty():
            raise AssertionError(
                f"cell {top.name}: gate Poly2 end cap shorter than "
                f"{_PL4_END_CAP_MIN} nm (PL.4) at {missing.bbox()}"
            )
        # Field Poly2 is all of it but the gate stripes continuing out of
        # their own gates. The space is Euclidean, as the native deck
        # measures it, so a diagonal neighbour is judged by its corner
        # distance. `interacting` adds the abutting case, which the
        # separation check does not report.
        stripes = kdb.Region()
        for gate in (poly & comp).each():
            box = gate.bbox()
            stripes.insert(box.enlarged(0, _PL5_POLY_COMP_SPACE_MIN))
        field = poly - stripes.merged()
        close = field.interacting(comp)
        close += field.separation_check(
            comp, _PL5_POLY_COMP_SPACE_MIN, False, kdb.Region.Euclidian
        ).polygons()
        if not close.is_empty():
            raise AssertionError(
                f"cell {top.name}: field Poly2 within {_PL5_POLY_COMP_SPACE_MIN} nm "
                f"of COMP (PL.5a/PL.5b) at {close.bbox()}"
            )


def make_layout() -> tuple[kdb.Layout, dict[tuple[int, int], int]]:
    """A fresh `Layout` at this module's `DBU_UM`, with every layer above
    registered and named. Returns `(layout, layer_index_by_spec)`."""
    layout = kdb.Layout()
    layout.dbu = DBU_UM
    layers: dict[tuple[int, int], int] = {}
    for spec, name in LAYER_NAMES.items():
        idx = layout.layer(*spec)
        layout.set_info(idx, kdb.LayerInfo(spec[0], spec[1], name))
        layers[spec] = idx
    return layout, layers


# --------------------------------------------------------------------------- #
# devices
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Mosfet:
    """One drawn single-finger MOSFET and the three riser X positions its
    terminals present to the channel router below it."""

    active: kdb.Box
    is_pmos: bool
    w: int
    l: int
    source_x: int
    gate_x: int
    drain_x: int
    #: Y at which every riser leaves this device (bottom of the Metal1 drop
    #: stubs / of the gate head's poly extension).
    riser_y: int


def column_pitch(l: int) -> int:
    """X pitch between adjacent device columns for gate length `l`."""
    return 2 * SD_EXT + l + COLUMN_GAP


def draw_mosfet(
    cell: kdb.Cell,
    layers: dict[tuple[int, int], int],
    x0: int,
    y0: int,
    w: int,
    l: int,
    is_pmos: bool,
) -> Mosfet:
    """Draw one single-finger MOSFET with its gate head pointing DOWN and
    all three terminals dropped to a common riser level below the head.

    `x0`/`y0` are the active island's lower-left corner; current flows along
    +X (source low, drain high), channel width `w` runs along +Y, `l` is the
    drawn gate length. Nwell for a PMOS is the caller's job (see
    `draw_shared_nwell`) because a real row shares one well island rather
    than drawing one per device -- which sidesteps `nwell.space.1` entirely
    instead of satisfying it per device.

    Returns the `Mosfet` record the channel router consumes. Connectivity is
    purely geometric here; there is no separate net abstraction, exactly how
    `klt extract`'s `l2n.connect(...)` graph reads a stream.
    """
    comp = layers[L_COMP]
    poly2 = layers[L_POLY2]
    contact = layers[L_CONTACT]
    metal1 = layers[L_METAL1]

    total_l = 2 * SD_EXT + l
    active = kdb.Box(x0, y0, x0 + total_l, y0 + w)
    cell.shapes(comp).insert(active)

    gate_x0 = x0 + SD_EXT
    gate_x1 = gate_x0 + l
    # The stripe runs from the head, across the active, to the end cap.
    head_y1 = y0 - GATE_HEAD_GAP
    cell.shapes(poly2).insert(
        kdb.Box(gate_x0, head_y1, gate_x1, y0 + w + GATE_END_CAP)
    )

    head_y0 = y0 - GATE_HEAD_H
    cell.shapes(poly2).insert(
        kdb.Box(gate_x0 - GATE_HEAD_MARGIN, head_y0, gate_x1 + GATE_HEAD_MARGIN, head_y1)
    )

    riser_y = head_y0 - DROP_H

    # Gate riser: the head's own poly, continued down to the riser level.
    gate_x = (gate_x0 + gate_x1) // 2
    cell.shapes(poly2).insert(
        kdb.Box(gate_x - RISER_W // 2, riser_y, gate_x + RISER_W // 2, head_y0)
    )

    def sd(terminal_x: int) -> None:
        """Source/drain CO.1 contact array, Metal1 pad, Metal1 drop stub
        down to `riser_y`, the Poly2 riser stub, and the Contact joining
        them."""
        # `bar` is the terminal's contact BAND: still the footprint that
        # sizes the Metal1 pad and the drop stub below, but no longer a
        # Contact-layer shape itself. Do not pass it to `contact_array`
        # directly -- the tiler wants the diffusion band, and its guard
        # (across < CO_SIDE + 2 * CO_ENCLOSURE) rejects a band this thin
        # by returning 0 and drawing NOTHING, silently (DRC-clean,
        # LVS-open). Enlarged by `CO_ENCLOSURE` across the channel axis
        # the cuts land at `terminal_x +/- 110`, 20 nm inside this band's
        # own footprint, so no other clearance moves.
        bar = kdb.Box(
            terminal_x - SD_CONTACT_THICKNESS // 2,
            y0 + SD_CONTACT_Y_MARGIN,
            terminal_x + SD_CONTACT_THICKNESS // 2,
            y0 + w - SD_CONTACT_Y_MARGIN,
        )
        cuts = contact_array(
            cell, layers, bar.enlarged(CO_ENCLOSURE, 0), along_x=False
        )
        # The 0-cut trap above is the one way this change could pass DRC
        # while opening a net, so it is asserted rather than trusted: a
        # terminal too short to tile one square fails the generator run
        # itself (issue #837).
        assert cuts >= 1, (
            f"S/D terminal at x={terminal_x}, w={w} nm tiled 0 contact cuts"
            " -- contact_array rejected the terminal band"
        )
        pad = bar.enlarged(METAL_PAD_MARGIN, METAL_PAD_MARGIN)
        cell.shapes(metal1).insert(pad)
        # Drop stub: from the pad's bottom edge past the head, to riser_y.
        cell.shapes(metal1).insert(
            kdb.Box(pad.left, riser_y, pad.right, pad.bottom)
        )
        # Poly2 riser stub under it, plus the Contact that joins the two.
        cell.shapes(poly2).insert(
            kdb.Box(
                terminal_x - RISER_W // 2,
                riser_y,
                terminal_x + RISER_W // 2,
                head_y0 - RISER_CONTACT_TOP_OFF + RISER_CONTACT // 2,
            )
        )
        ctop = head_y0 - RISER_CONTACT_TOP_OFF
        cell.shapes(contact).insert(
            kdb.Box(
                terminal_x - RISER_CONTACT // 2,
                ctop - RISER_CONTACT,
                terminal_x + RISER_CONTACT // 2,
                ctop,
            )
        )

    source_x = gate_x0 - _GATE_EDGE_TO_SD_RISER
    drain_x = gate_x1 + _GATE_EDGE_TO_SD_RISER
    sd(source_x)
    sd(drain_x)

    return Mosfet(
        active=active,
        is_pmos=is_pmos,
        w=w,
        l=l,
        source_x=source_x,
        gate_x=gate_x,
        drain_x=drain_x,
        riser_y=riser_y,
    )


def _union_box(boxes: list[kdb.Box]) -> kdb.Box:
    """Bounding box of every box in `boxes`, which must not be empty."""
    out = boxes[0]
    for a in boxes[1:]:
        out = out + a
    return out


def contact_array(
    cell: kdb.Cell,
    layers: dict[tuple[int, int], int],
    band: kdb.Box,
    *,
    along_x: bool,
) -> int:
    """Tile `band` with `CO_SIDE`-square contacts at `CO_PITCH`, centred
    across the band's short axis. Returns the number of cuts drawn.

    `band` is the diffusion (or metal) the cuts have to sit inside; the
    array is inset from it by `CO_ENCLOSURE` on every side, so the caller
    passes the shape it wants contacted rather than pre-computing an inset.

    Every Contact-layer shape this module draws is either a cut this
    tiler produced or a single `CO_SIDE` square: the source/drain
    terminals (issue #837), the well taps and both guard rings (#356).
    """
    contact = layers[L_CONTACT]
    if along_x:
        length, across = band.width(), band.height()
    else:
        length, across = band.height(), band.width()
    usable = length - 2 * CO_ENCLOSURE
    if usable < CO_SIDE or across < CO_SIDE + 2 * CO_ENCLOSURE:
        return 0
    count = (usable - CO_SIDE) // CO_PITCH + 1
    # Centre the whole run, so a band is contacted symmetrically instead of
    # accumulating the modulo at one end. Both origin expressions snap onto
    # the manufacturing grid: `(length - span)` can be an odd multiple of 5
    # even for an on-grid band, and `// 2` of that is off-grid (issue #839's
    # propagation path; a no-op wherever the band already centres on grid).
    span = (count - 1) * CO_PITCH + CO_SIDE
    if along_x:
        x = snap(band.left + (length - span) // 2)
        cy = snap(band.center().y)
        for _ in range(count):
            cell.shapes(contact).insert(
                kdb.Box(x, cy - CO_SIDE // 2, x + CO_SIDE, cy + CO_SIDE // 2)
            )
            x += CO_PITCH
    else:
        y = snap(band.bottom + (length - span) // 2)
        cx = snap(band.center().x)
        for _ in range(count):
            cell.shapes(contact).insert(
                kdb.Box(cx - CO_SIDE // 2, y, cx + CO_SIDE // 2, y + CO_SIDE)
            )
            y += CO_PITCH
    return count


def draw_tap_strip(
    cell: kdb.Cell,
    layers: dict[tuple[int, int], int],
    box: kdb.Box,
    implant_layer: tuple[int, int],
    *,
    draw_metal1: bool = True,
    strip_name: str = "tap strip",
) -> int:
    """Draw ONE contacted, implant-marked diffusion strip and return the
    number of contact cuts in it.

    The single tap/tie primitive of this library: `box` on `Comp`, `box`
    grown by `IMPLANT_MARGIN` on `implant_layer` (`L_NPLUS` for an Nwell
    tap, `L_PPLUS` for a substrate tie), tiled along X by
    :func:`contact_array` with `CO_SIDE` squares, and -- unless
    `draw_metal1` is false -- `Metal1` exactly over it. Both the Nwell tap
    strips :func:`draw_shared_nwell` draws and the per-row substrate-tie
    strip `place._draw_substrate_tie_strip` draws are this. (The guard
    rings are not: their bars are contacted through :func:`contact_array`
    directly and their `Metal1` is inset from the `Comp` it sits on.)

    `Metal1` exactly over the diffusion: `metal1.enclosing.contact.1` is
    then the same `CO_ENCLOSURE` the diffusion gives, and the bar is the
    strip's own height, over `metal1.width.1`. Pass `draw_metal1=False` for
    a strip whose cuts land on a `Metal1` bar the caller draws instead --
    the two Comp segments of a `trunk`-mode substrate tie share one
    unbroken bar across their stitch corridor.

    The cuts are tiled FIRST, and a strip that cannot hold one is refused
    BEFORE anything is inserted, so a rejected strip leaves no orphan
    diffusion or implant behind. The minimum is :func:`contact_array`'s
    own: `CO_SIDE + 2 * CO_ENCLOSURE`, along X and across.
    """
    cuts = contact_array(cell, layers, box, along_x=True)
    if cuts == 0:
        raise RuntimeError(
            f"{strip_name} {box} is too short to hold a single "
            f"{CO_SIDE} nm contact with {CO_ENCLOSURE} nm enclosure"
        )
    cell.shapes(layers[L_COMP]).insert(box)
    cell.shapes(layers[implant_layer]).insert(
        box.enlarged(IMPLANT_MARGIN, IMPLANT_MARGIN)
    )
    if draw_metal1:
        cell.shapes(layers[L_METAL1]).insert(box)
    return cuts


@dataclass(frozen=True)
class SharedNwell:
    """What :func:`draw_shared_nwell` drew for one placement group."""

    #: The drawn Nwell island, tap strip included.
    box: kdb.Box
    #: The n+ tap diffusion inside it -- `Comp` that is deliberately NOT part
    #: of any transistor, which is exactly what `layout/erc/well_tap_audit.py`
    #: counts and what `klt erc`'s `tap_requires: ["32/0"]` narrows to.
    tap_comp: kdb.Box
    #: The `Metal1` bar over `tap_comp`. The caller routes THIS to the supply
    #: the well is biased at -- drawing the tap without routing it would give
    #: `klt erc` a tap on no net, which is the other half of the same finding.
    tap_metal1: kdb.Box
    #: Cuts in the tap's contact array (CO.1 squares, not a bar).
    tap_contacts: int
    #: Additional tap strips below the top one (DR-0049, issue #885), each
    #: `(comp, metal1, contacts)` like the top strip's triple. Drawn only
    #: when the island holds PMOS columns too short to reach the top strip's
    #: DF.13 reach; empty for every island whose columns the top strip
    #: already covers.
    extra_taps: tuple[tuple[kdb.Box, kdb.Box, int], ...] = ()


def draw_shared_nwell(
    cell: kdb.Cell, layers: dict[tuple[int, int], int], actives: list[kdb.Box]
) -> SharedNwell | None:
    """Draw ONE Nwell rectangle enclosing every PMOS active in `actives`,
    plus the n+ **well tap** that biases it -- instead of one well per
    device and no tap at all.

    Correct as well as convenient: every PMOS in a row here sits on the same
    electrical well, so merging them into one island makes `nwell.space.1`
    inapplicable rather than merely satisfied. No-op (returns None) for an
    all-NMOS row.

    THE TAP, AND WHY IT SITS WHERE IT DOES (issue #356). A well tap is
    diffusion inside the well that is not part of a transistor, so it needs
    its own area inside the island. There is none between the PMOS columns:
    they clear each other by `COLUMN_GAP` (400 nm), which cannot hold a
    220 nm diffusion with `comp.space.1` (280 nm) on both sides. So the tap
    is a horizontal strip **above** the device row -- the one direction in
    which the island has nothing on the other side of it -- and the island
    grows by `TAP_STRIP_H` to enclose it. That growth is the whole area cost
    of tapping this block: it is paid once per stacked device row, not once
    per island, because every island in a row shares the row's Y.

    The strip is inset from the island's own left/right edges by
    `NWELL_MARGIN`, which does three things at once: it keeps
    `nwell.enclosing.comp.1` satisfied by the same margin the actives get,
    it keeps the `Nplus` marker (drawn `IMPLANT_MARGIN` outside the strip)
    inside the well, and it leaves the inter-group gap clear for the Poly2
    riser that routes `tap_metal1` down to the supply trunk -- see
    `place.finish_block`.
    """
    if not actives:
        return None
    core = _union_box(actives)

    tap_y0 = core.top + TAP_ACTIVE_GAP
    tap_y1 = tap_y0 + TAP_COMP_H
    box = kdb.Box(
        core.left - NWELL_MARGIN,
        core.bottom - NWELL_MARGIN,
        core.right + NWELL_MARGIN,
        tap_y1 + NWELL_MARGIN,
    )
    tap_comp = kdb.Box(core.left, tap_y0, core.right, tap_y1)

    cell.shapes(layers[L_NWELL]).insert(box)
    cuts = draw_tap_strip(
        cell, layers, tap_comp, L_NPLUS, strip_name="well tap strip"
    )

    # EXTRA TAP STRIPS (DR-0049, issue #885). The 0.8.0 deck's
    # `comp.tap_distance.nwell.lv.1` (DF.13_LV) flags a whole PMOS S/D
    # polygon whose top edge sits further than `TAP_DISTANCE_LV` below the
    # one top strip, so an island that mixes an 80 um dummy column with a
    # 35 um working column (`adc_tgate_dum`) needs a second strip over the
    # short columns. Each extra strip is the SAME construction as the top
    # strip -- one `TAP_COMP_H` diffusion band `TAP_ACTIVE_GAP` above the
    # tallest column it serves, `Nplus`-marked, contact-arrays, Metal1 over
    # it -- placed inside the island the top strip already grew, so the
    # island itself needs no new margin. Successive strips stack downward,
    # one per remaining height band, until every column's top edge is
    # inside some strip's reach.
    extra_taps: list[tuple[kdb.Box, kdb.Box, int]] = []
    served_tops = tap_y1 - TAP_DISTANCE_LV
    uncovered = [a for a in actives if a.top <= served_tops]
    while uncovered:
        sub = _union_box(uncovered)
        y0 = sub.top + TAP_ACTIVE_GAP
        y1 = y0 + TAP_COMP_H
        if y1 >= tap_y0:
            raise RuntimeError(
                f"second well-tap strip at {y0}..{y1} would collide with "
                f"the top strip at {tap_y0} -- SECOND_WELL_TAP_MAX_COVERED "
                "is inconsistent with the drawn heights"
            )
        # The strip's Comp spans `sub`'s whole union box, so a COVERED
        # (tall) column inside that X span would reach up through the
        # strip's Y band and merge its diffusion into the tap's. A
        # well-formed row cannot draw that (the tops separate into height
        # bands -- that is how `uncovered` is built), but a row mixing
        # heights non-monotonically would short silently, so it fails
        # loudly here instead; DRC would only see it after the fact.
        for a in actives:
            if a in uncovered:
                continue
            if a.left < sub.right and a.right > sub.left and a.top > y0:
                raise RuntimeError(
                    f"extra well-tap strip {sub.left}..{sub.right} would "
                    f"cross covered PMOS column {a} -- this row's column "
                    "heights do not separate into height bands, so the "
                    "one-strip-per-band construction cannot tap it"
                )
        strip = kdb.Box(sub.left, y0, sub.right, y1)
        strip_cuts = draw_tap_strip(
            cell, layers, strip, L_NPLUS, strip_name="extra well tap strip"
        )
        extra_taps.append((strip, strip, strip_cuts))
        served_tops = y1 - TAP_DISTANCE_LV
        uncovered = [a for a in actives if a.top <= served_tops]

    return SharedNwell(
        box=box,
        tap_comp=tap_comp,
        tap_metal1=tap_comp,
        tap_contacts=cuts,
        extra_taps=tuple(extra_taps),
    )


@dataclass(frozen=True)
class SdImplants:
    """What :func:`draw_sd_implants` drew for one placement group."""

    #: The merged `Nplus` region over the group's NMOS source/drain (and
    #: channels -- an implant blankets the whole device row it covers), or
    #: None for a group with no NMOS columns.
    nplus: kdb.Box | None
    #: The merged `Pplus` region over the group's PMOS source/drain, or
    #: None for a group with no PMOS columns.
    pplus: kdb.Box | None


def draw_sd_implants(
    cell: kdb.Cell,
    layers: dict[tuple[int, int], int],
    nfet_actives: list[kdb.Box],
    pfet_actives: list[kdb.Box],
    tap_comp: kdb.Box | None,
) -> SdImplants:
    """Draw ONE merged implant region per polarity for a placement group:
    `Nplus` over the NMOS actives, `Pplus` over the PMOS actives (DR-0047,
    issue #836 -- DR-0032's second revisit trigger, *the curated deck gains
    implant rules*, fired at klayout-tools 0.8.0).

    MERGED, not per device, and that is not a convenience -- it is what
    satisfies the 7.8/7.9 families by construction:

    * Per-device implants would leave 80 nm same-polarity slivers between
      adjacent columns (`COLUMN_GAP` 400 vs 2 x 160 enclosure), under
      `nplus.space.1`/`pplus.space.1` (400) once two implants get that
      close. One box per contiguous polarity run has no interior edges at
      all.
    * A transistor gate is a full-height Poly2 stripe over COMP, so the
      gate-region enclosure rules (`nplus/pplus.enclosing.poly2.1`, 230)
      bind at the ACTIVE's own top and bottom edges: the region is enlarged
      by `SD_IMPLANT_MARGIN` (230) on every side, which also clears the
      diffusion enclosure (`nplus/pplus.enclosing.comp.1`, 160) everywhere.
      Gates the implant does NOT touch are exempt from the enclosure check
      (the deck's zero-overlap escape), which is what keeps the NMOS `Nplus`
      and the PMOS `Pplus` from constraining each other's gates: they never
      touch, separated by `NWELL_KEEPOUT - 2 * SD_IMPLANT_MARGIN` = 440 nm
      of substrate.

    The PMOS region's top edge stops `TAP_ACTIVE_GAP -
    SD_IMPLANT_MARGIN` = 170 nm short of the island's tap diffusion (the
    deck spaces an implant from the OPPOSITE implant's diffusion, not from
    the implant), and the tap's own `Nplus` in turn stops 240 nm short of
    the PMOS actives -- both over the 160 nm cross-space threshold, both
    asserted below so a future constant change fails here rather than in
    DRC. No Nwell predicate is applied to either region: in this library
    `Nwell` is drawn only around PMOS actives, so the NMOS `Nplus` sits in
    the undrawn p-substrate by construction.

    Electrically the shapes are redundant -- the extraction deck types
    devices by well context, not by implant, which is why the LVS reference
    and the extracted netlists are byte-stable across this change (see the
    LVS record). They are NOT redundant to the deck: `comp.coverage.1`
    (DF.12) forbids COMP not covered by `Nplus` or `Pplus`, and every
    marker it was reporting on this block was transistor diffusion.
    """
    nplus_box: kdb.Box | None = None
    if nfet_actives:
        nplus_box = _union_box(nfet_actives).enlarged(
            SD_IMPLANT_MARGIN, SD_IMPLANT_MARGIN
        )
        cell.shapes(layers[L_NPLUS]).insert(nplus_box)
    pplus_box: kdb.Box | None = None
    if pfet_actives:
        pplus_box = _union_box(pfet_actives).enlarged(
            SD_IMPLANT_MARGIN, SD_IMPLANT_MARGIN
        )
        cell.shapes(layers[L_PPLUS]).insert(pplus_box)
    _assert_implant_clearances(pplus_box, tap_comp, pfet_actives)
    return SdImplants(nplus=nplus_box, pplus=pplus_box)


def _assert_implant_clearances(
    pplus_box: kdb.Box | None,
    tap_comp: kdb.Box | None,
    pfet_actives: list[kdb.Box],
) -> None:
    """Fail if the S/D implant regions do not clear the deck's 7.8/7.9
    thresholds against the one structure they can actually collide with:
    the group's own well tap.

    The constant-level asserts beside `SD_IMPLANT_MARGIN` cover everything
    the construction constants decide (gate/diffusion enclosure, the
    Nwell-vs-Pplus containment, the group-to-group spacings). What they
    cannot see is the relationship between THIS group's drawn boxes, so it
    is checked here, raising rather than warning for the same reason
    :func:`place._assert_nwell_clearances` does: geometry that violates a
    deck rule should not reach a GDS to be caught downstream.
    """
    if pplus_box is None or tap_comp is None:
        return
    gap = tap_comp.bottom - pplus_box.top
    if gap < _IMPLANT_CROSS_SPACE_MIN:
        raise RuntimeError(
            f"PMOS Pplus top {pplus_box.top} is {gap} nm from the well tap's "
            f"diffusion bottom {tap_comp.bottom}, under pplus.space.ncomp.1 "
            f"({_IMPLANT_CROSS_SPACE_MIN}) -- raise TAP_ACTIVE_GAP or lower "
            "SD_IMPLANT_MARGIN"
        )
    # The tap's Nplus reaches IMPLANT_MARGIN below its diffusion; the
    # constant-level assert covers that side, but only against the tallest
    # PMOS active this group actually drew -- re-check it on the real boxes.
    tap_nplus_bottom = tap_comp.bottom - IMPLANT_MARGIN
    for active in pfet_actives:
        gap = tap_nplus_bottom - active.top
        if gap < _IMPLANT_CROSS_SPACE_MIN:
            raise RuntimeError(
                f"tap Nplus bottom {tap_nplus_bottom} is {gap} nm from a "
                f"PMOS active top {active.top}, under nplus.space.pcomp.1 "
                f"({_IMPLANT_CROSS_SPACE_MIN}) -- raise TAP_ACTIVE_GAP"
            )

# --------------------------------------------------------------------------- #
# the channel router
# --------------------------------------------------------------------------- #

#: Minimum X gap between two different nets sharing one horizontal track.
#: Above `metal1.space.1` (230) with margin.
TRACK_SEP = 500

#: Extra X each trunk reaches past the outermost riser that lands on it, so a
#: riser contact is never at the trunk's own edge.
TRUNK_OVERHANG = RISER_W // 2 + 80


@dataclass
class _Drop:
    net: str
    x: int
    from_y: int
    riser_w: int


@dataclass
class Channel:
    """A left-edge-packed horizontal Metal1 routing channel fed by vertical
    Poly2 risers -- see this module's docstring for why the interconnect has
    to be exactly two layers.

    Usage: `drop()` every terminal, then `finish()`.

    **Track assignment is left-edge, not one-track-per-net.** Each net's
    horizontal span is only as wide as the risers that land on it, and two
    nets whose spans do not overlap share a track. That matters a lot here
    and not at all for a toy cell: in the CDAC decode bank, 63 of the 67
    nets are cell-local (a `gp_*` gate net spans two adjacent device
    columns), so one-track-per-net would spend ~40 um of channel height on
    nets that between them use a few percent of each track. Left-edge
    packing turns that into single-digit micrometres and is the difference
    between this block fitting its ratified area row and not.

    The packing is the classical left-edge algorithm restricted to the case
    this router actually has -- every connection is a vertical riser, so
    there are no vertical constraints between tracks and no dogleg is ever
    needed. It is therefore both optimal (it uses exactly the channel
    density, the maximum number of nets live at any X) and trivially
    correct.
    """

    cell: kdb.Cell
    layers: dict[tuple[int, int], int]
    #: Y of the top edge of the topmost track. Tracks stack downward.
    y_top: int
    _drops: list[_Drop] = field(default_factory=list, init=False)
    _forced: dict[str, list[int]] = field(default_factory=dict, init=False)
    _pins: set[str] = field(default_factory=set, init=False)
    _tracks: dict[str, int] = field(default_factory=dict, init=False)
    _boxes: dict[str, kdb.Box] = field(default_factory=dict, init=False)
    _finished: bool = field(default=False, init=False)

    # -- construction ----------------------------------------------------- #

    def drop(self, net: str, x: int, from_y: int, riser_w: int = RISER_W) -> None:
        """Record a Poly2 riser at `x`, running from `from_y` down to `net`'s
        track. Drawn by `finish()` (the track's Y is not known until every
        net's span is)."""
        if self._finished:
            raise RuntimeError("Channel.drop() after finish()")
        self._drops.append(_Drop(net=net, x=x, from_y=from_y, riser_w=riser_w))

    def extend(self, net: str, x: int) -> None:
        """Force `net`'s trunk to reach `x` even if no riser lands there --
        used to bring a trunk out to a cell's pin-escape column."""
        self._forced.setdefault(net, []).append(x)

    def mark_pin(self, net: str) -> None:
        """Emit a Metal1 (34/10) label on this net's trunk, i.e. make it a
        named pin in the extracted netlist."""
        self._pins.add(net)

    # -- geometry queries (valid after finish()) --------------------------- #

    def track_y(self, index: int) -> tuple[int, int]:
        y1 = self.y_top - index * TRUNK_PITCH
        return y1 - TRUNK_H, y1

    def trunk_box_y(self, net: str) -> tuple[int, int]:
        return self.track_y(self._tracks[net])

    @property
    def track_count(self) -> int:
        return (max(self._tracks.values()) + 1) if self._tracks else 0

    @property
    def y_bottom(self) -> int:
        return self.y_top - max(0, self.track_count - 1) * TRUNK_PITCH - TRUNK_H

    def height(self) -> int:
        return self.y_top - self.y_bottom

    def trunks(self) -> dict[str, kdb.Box]:
        return dict(self._boxes)

    # -- the pack-and-draw pass -------------------------------------------- #

    def _spans(self) -> dict[str, tuple[int, int]]:
        spans: dict[str, tuple[int, int]] = {}
        for drop in self._drops:
            lo, hi = drop.x - TRUNK_OVERHANG, drop.x + TRUNK_OVERHANG
            if drop.net in spans:
                a, b = spans[drop.net]
                spans[drop.net] = (min(a, lo), max(b, hi))
            else:
                spans[drop.net] = (lo, hi)
        for net, xs in self._forced.items():
            lo, hi = min(xs) - TRUNK_OVERHANG, max(xs) + TRUNK_OVERHANG
            if net in spans:
                a, b = spans[net]
                spans[net] = (min(a, lo), max(b, hi))
            else:
                spans[net] = (lo, hi)
        return spans

    def extend_span(self, net: str, x: int) -> kdb.Box:
        """The trunk `extend_drawn(net, x)` would leave behind, computed and
        checked but NOT drawn -- the same track-mate assertion included.

        For a caller that has to carry the extension somewhere other than
        this cell: `gen_adc_top._route_edge_pins` continues a bank trunk out
        to a block-edge pin with a top-level Metal1 bar, so the bank cell --
        and with it the committed `area.json` entry measured from its bbox --
        does not move. Deferring to the same arithmetic keeps the two paths
        from disagreeing about where the grown trunk ends.
        """
        if not self._finished:
            raise RuntimeError("Channel.extend_span() before finish()")
        box = self._boxes[net]
        track = self._tracks[net]
        # Pad past `x` so a stitch corridor centred on `x` lands fully inside
        # the grown trunk rather than on its edge.
        pad = RISER_W // 2 + 100
        target = x - pad if x < box.left else x + pad
        lo, hi = min(target, box.left), max(target, box.right)
        for other, other_track in self._tracks.items():
            if other == net or other_track != track:
                continue
            ob = self._boxes[other]
            if ob.right >= lo - TRACK_SEP and ob.left <= hi + TRACK_SEP:
                raise RuntimeError(
                    f"cannot extend trunk {net!r} to x={x}: net {other!r} "
                    f"shares its track at {ob.left}..{ob.right}"
                )
        return kdb.Box(lo, box.bottom, hi, box.top)

    def extend_drawn(self, net: str, x: int) -> kdb.Box:
        """Grow an already-drawn trunk out to `x` in Metal1, for a top-level
        strap corridor.

        **Asserts no other net shares the track over the new span.** Tracks
        here are left-edge packed, so one track usually carries several
        nets; growing a trunk along its own track without checking is a
        direct short to whichever net sits next along it. That is not
        hypothetical -- it produced `cmpclk,ibias,topn` in the extracted
        block netlist the first time this strap was drawn.
        """
        grown = self.extend_span(net, x)
        self.cell.shapes(self.layers[L_METAL1]).insert(grown)
        self._boxes[net] = grown
        return grown

    def finish(self) -> dict[str, kdb.Box]:
        """Pack every net onto a track, then draw the risers, their contacts,
        the trunks and the pin labels. Returns the trunk boxes by net."""
        if self._finished:
            raise RuntimeError("Channel.finish() called twice")
        self._finished = True

        spans = self._spans()
        # Left-edge: sweep nets by left edge, put each on the first track
        # whose current right edge clears it.
        track_right: list[int] = []
        for net, (lo, hi) in sorted(spans.items(), key=lambda kv: (kv[1][0], kv[0])):
            for index, right in enumerate(track_right):
                if lo - right >= TRACK_SEP:
                    self._tracks[net] = index
                    track_right[index] = hi
                    break
            else:
                self._tracks[net] = len(track_right)
                track_right.append(hi)

        poly2 = self.layers[L_POLY2]
        contact = self.layers[L_CONTACT]
        metal1 = self.layers[L_METAL1]
        label_layer = self.layers[L_METAL1_LABEL]

        for drop in self._drops:
            ty0, _ty1 = self.trunk_box_y(drop.net)
            riser_bottom = ty0 + (TRUNK_H - RISER_CONTACT) // 2 - 100
            self.cell.shapes(poly2).insert(
                kdb.Box(
                    drop.x - drop.riser_w // 2,
                    riser_bottom,
                    drop.x + drop.riser_w // 2,
                    drop.from_y,
                )
            )
            cy0 = ty0 + (TRUNK_H - RISER_CONTACT) // 2
            self.cell.shapes(contact).insert(
                kdb.Box(
                    drop.x - RISER_CONTACT // 2,
                    cy0,
                    drop.x + RISER_CONTACT // 2,
                    cy0 + RISER_CONTACT,
                )
            )

        for net, (lo, hi) in spans.items():
            ty0, ty1 = self.trunk_box_y(net)
            box = kdb.Box(lo, ty0, hi, ty1)
            self.cell.shapes(metal1).insert(box)
            self._boxes[net] = box
            if net in self._pins:
                self.cell.shapes(label_layer).insert(
                    kdb.Text(net, kdb.Trans(box.center()))
                )
        return dict(self._boxes)


# --------------------------------------------------------------------------- #
# guard rings, capacitors, labels
# --------------------------------------------------------------------------- #


def _stitch_corridor(
    cell: kdb.Cell,
    layers: dict[tuple[int, int], int],
    x: int,
    trunks: list[kdb.Box],
    width: int,
    *,
    metal2: bool,
    clearance: int = 0,
) -> None:
    if metal2:
        caller = "stitch_metal2"
        strap, cut, cut_side = L_METAL2, L_VIA1, VIA_SIDE
        forbidden = (L_METAL2, L_VIA1)
    else:
        caller = "stitch"
        strap, cut, cut_side = L_POLY2, L_CONTACT, RISER_CONTACT
        forbidden = (L_COMP, L_POLY2)

    if len(trunks) < 2:
        raise ValueError(f"{caller} needs at least two trunks")
    half_width = width // 2
    for box in trunks:
        if not (box.left + half_width <= x <= box.right - half_width):
            raise RuntimeError(
                f"{caller} x={x} is outside trunk {box.left}..{box.right}; "
                "extend the trunk into the corridor first "
                "(Channel.extend_drawn / the placer's `escape` argument)"
            )

    y_lo = min(b.bottom for b in trunks)
    y_hi = max(b.top for b in trunks)
    corridor = kdb.Box(x - half_width, y_lo - 100, x + half_width, y_hi + 100)
    probe = kdb.Region(corridor.enlarged(clearance, clearance))
    for layer in forbidden:
        drawn = kdb.Region(cell.begin_shapes_rec(layers[layer]))
        if not (drawn & probe).is_empty():
            name = LAYER_NAMES[layer]
            if metal2:
                raise RuntimeError(
                    f"Metal2 strap corridor at x={x} comes within {clearance} nm "
                    f"of existing {name} -- it would short this net to whatever "
                    "already occupies that column, or violate metal2.space.1"
                )
            raise RuntimeError(
                f"stitch corridor at x={x} crosses existing {name} -- a Poly2 "
                "strap there would create a parasitic device or a short"
            )

    cell.shapes(layers[strap]).insert(corridor)
    cut_half = cut_side // 2
    for box in trunks:
        cy = box.center().y
        cell.shapes(layers[cut]).insert(
            kdb.Box(x - cut_half, cy - cut_half, x + cut_half, cy + cut_half)
        )


def stitch(
    cell: kdb.Cell,
    layers: dict[tuple[int, int], int],
    x: int,
    trunks: list[kdb.Box],
    riser_w: int = RISER_W,
) -> None:
    """Tie two or more separately-placed blocks' trunks for the SAME net
    together with one vertical Poly2 stitch at `x`, contacting each of them.

    The same Metal1-trunk / Poly2-riser discipline the in-block router uses,
    lifted to the top level -- and for the same reason: the extraction deck
    exposes one metal level, so a top-level strap has to cross every trunk
    between its endpoints on a layer that carries no connectivity across
    those crossings.

    Asserts three things rather than reasoning about them, because each has
    already been a real defect in this bring-up:

    1. `x` lies inside every trunk's own X range -- so the strap contacts
       drawn Metal1, not empty substrate (a contact in the air is silent:
       DRC-clean, and simply leaves the nets unconnected -- which is how two
       `vdd` pins first showed up in the extracted netlist);
    2. the corridor crosses no `Comp` -- a Poly2 strap over diffusion is a
       parasitic MOSFET;
    3. the corridor crosses no existing `Poly2` -- it would short this net to
       whatever riser already occupies that column.
    """
    _stitch_corridor(cell, layers, x, trunks, riser_w, metal2=False)


def stitch_metal2(
    cell: kdb.Cell,
    layers: dict[tuple[int, int], int],
    x: int,
    trunks: list[kdb.Box],
    strap_w: int = STRAP_W,
    clearance: int = _METAL2_SPACE_MIN + 100,
) -> None:
    """Tie two or more separately-placed blocks' trunks for the SAME net
    together with one vertical **Metal2** strap at `x`, landing on each of
    them with a single Via1.

    The Metal2 twin of :func:`stitch`, and the difference is the whole point
    (issue #378). A Poly2 strap is 7.3 ohm/sq nominal and 15.0 ohm/sq at the
    PDK's high-resistance corner; Metal2 is 0.09 / 0.104 -- ~81x and ~144x
    lower. For an in-block terminal riser that is irrelevant (it carries one
    device's own current over a few microns). For a BLOCK-LEVEL supply strap
    it is the dominant term: these corridors are tens of microns long and
    carry every ampere one sub-block draws from a supply landed at another.

    Three structural consequences, all measured in `layout/power/`:

    1. the block-level droop stops depending on which labelled site a parent
       lands the supply at (the failure #378 was filed on);
    2. the strap current moves onto Metal1/Metal2/Via1 -- roles gf180mcuD
       *does* publish a DC current-density limit for -- so `klt power` can
       CHECK the edges that carry the most current instead of counting them
       `unchecked` (see `layout/power/README.md` on the `pass_partial` EM
       verdict, which the in-cell Poly2 risers keep in place regardless);
    3. the corridor constraint relaxes. :func:`stitch` must clear every
       `Comp` (a Poly2 strap over diffusion is a parasitic MOSFET) and every
       `Poly2` (a same-layer short). Metal2 has neither hazard: it carries no
       connectivity to anything below it except through a drawn Via1, so
       crossing diffusion, poly and even another net's Metal1 trunk is free.
       What it MUST clear is other Metal2 -- so that is what is asserted,
       with `metal2.space.1` clearance rather than mere non-intersection,
       because a corridor that misses a neighbouring Metal2 shape by 1 nm is
       DRC-dirty rather than wrong. `Via1` is checked with it: a via always
       sits under someone's Metal2 pad, but checking the cut layer too costs
       nothing and states the requirement directly.

    The same "`x` lies inside every trunk" assertion :func:`stitch` makes is
    made here for the same reason: a via landed on empty substrate is
    silent -- DRC-clean, and simply leaves the nets unconnected.
    """
    _stitch_corridor(cell, layers, x, trunks, strap_w, metal2=True, clearance=clearance)


def find_stitch_column(
    cell: kdb.Cell,
    layers: dict[tuple[int, int], int],
    candidates: list[int],
    y_lo: int,
    y_hi: int,
    *,
    riser_w: int = RISER_W,
    clearance: int = 300,
) -> int | None:
    """First `x` in `candidates` where a `riser_w`-wide Poly2 corridor from
    `y_lo` to `y_hi` clears every drawn `Comp` and `Poly2` by `clearance`.

    :func:`stitch` asserts only that its corridor does not *intersect*
    either layer, which is the correctness condition (a parasitic device, a
    short). `clearance` is the manufacturability condition on top of it:
    `poly2.space.1` is 240 nm, so a corridor that merely misses an existing
    riser by 1 nm is DRC-dirty rather than wrong. Callers that place a
    corridor into a gap they do not fully control -- the guard-ring strap,
    and any tap whose group abuts a later-drawn structure such as the
    comparator's load-resistor columns -- search with this first and hand
    the winner to `stitch`, which re-checks the strict condition anyway.

    Returns `None` when no candidate is clear, so the caller can raise with
    its own context rather than inherit a generic message.
    """
    drawn = {
        name: kdb.Region(cell.begin_shapes_rec(layers[layer]))
        for layer, name in ((L_COMP, "Comp"), (L_POLY2, "Poly2"))
    }
    for x in candidates:
        probe = kdb.Region(
            kdb.Box(
                x - riser_w // 2 - clearance,
                y_lo - clearance,
                x + riser_w // 2 + clearance,
                y_hi + clearance,
            )
        )
        if all((region & probe).is_empty() for region in drawn.values()):
            return x
    return None


def assert_no_bar_shorts(bars: list[tuple[str, kdb.Box]]) -> None:
    """Fail if two Metal1 extension bars belonging to DIFFERENT nets touch.

    Top-level straps run at whatever Y their own block's channel packer gave
    them, so two blocks placed at the same Y can hand two different nets the
    same track. Cheap to check, and the failure it prevents (a silent short
    between two top-level nets) is expensive to find any other way.
    """
    for i, (net_a, box_a) in enumerate(bars):
        for net_b, box_b in bars[i + 1:]:
            if net_a == net_b:
                continue
            if box_a.touches(box_b):
                raise RuntimeError(
                    f"top-level strap for {net_a!r} touches the strap for "
                    f"{net_b!r} at {box_a & box_b} -- shift one block's Y"
                )


def guard_ring_metal1_annulus(box: kdb.Box, width: int) -> tuple[kdb.Box, kdb.Box]:
    """`(outer, hole)` of the Metal1 annulus :func:`draw_guard_ring` draws
    around `box` at ring width `width`.

    Derived from the same `width // 4` inset the drawing code uses, so a
    caller that has to land a strap on the ring (`gen_adc_top.py`) reads the
    geometry off one expression instead of re-deriving it. `hole` is the
    annulus' inner boundary: Metal1 stops `width // 4` *outside* `box`,
    because each bar is inset from the `Comp` bar it sits on.
    """
    inset = width // 4
    return box.enlarged(width - inset, width - inset), box.enlarged(inset, inset)


def _draw_guard_ring_layers(
    cell: kdb.Cell,
    layers: dict[tuple[int, int], int],
    box: kdb.Box,
    width: int,
    label_net: str | None,
    *,
    bars: list[kdb.Box],
    metal1_shapes: Iterable[kdb.Box | kdb.Polygon],
    runs: list[tuple[kdb.Box, bool]],
    ring_name: str,
) -> kdb.Box:
    """Draw the supplied ring outline. The first Comp bar is the bottom bar."""
    comp = cell.shapes(layers[L_COMP])
    metal1 = cell.shapes(layers[L_METAL1])
    for bar in bars:
        comp.insert(bar)
        cell.shapes(layers[L_PPLUS]).insert(
            bar.enlarged(IMPLANT_MARGIN, IMPLANT_MARGIN)
        )
    for shape in metal1_shapes:
        metal1.insert(shape)

    cuts = 0
    for band_box, along_x in runs:
        # The runs describe the cuts themselves. Include the enclosure that
        # contact_array removes before tiling each band.
        cuts += contact_array(
            cell, layers, band_box.enlarged(CO_ENCLOSURE, CO_ENCLOSURE), along_x=along_x
        )
    if cuts == 0:
        raise RuntimeError(f"{ring_name} around {box} drew no contacts")

    if label_net is not None:
        # The symmetric Metal1 inset preserves the bottom Comp bar's center.
        cell.shapes(layers[L_METAL1_LABEL]).insert(
            kdb.Text(label_net, kdb.Trans(bars[0].center()))
        )
    return box.enlarged(width, width)


def draw_guard_ring(
    cell: kdb.Cell,
    layers: dict[tuple[int, int], int],
    box: kdb.Box,
    width: int = 1200,
    label_net: str | None = None,
) -> kdb.Box:
    """A contacted, **closed**, p+-marked Comp/Contact/Metal1 substrate-tie
    ring around `box`.

    Drawn as a real, contacted diffusion ring on the same `Comp` layer this
    PDK uses for transistor active -- gf180mcu's curated deck has no
    distinct tap layer (`ExtractionDeck.tap is None`), which is exactly why
    a substrate tie cannot be *extracted* here even though it can be
    *drawn* (see `../README.md`). The ring is drawn outside `box`, so `box`
    must already include whatever clearance the enclosed geometry needs.

    WHAT ISSUE #356 CHANGED, and why each half was necessary rather than
    tidy (the measurements are `layout/erc/well_tap_audit.py`'s, issue
    #340):

    * **The `Metal1` ring now closes at all four corners.** It used to be
      four mutually disjoint bars, each inset by `width // 4` from a `Comp`
      bar that meets its neighbours only at the corners -- 0 touching pairs
      out of 4. `Comp` 22/0 is deliberately NOT a conducting role in
      `layout/erc/adc_block.supply-spec.json`'s stackup (source and drain of
      every device here share one `COMP` polygon), so the diffusion ring
      underneath did not join them in the connectivity model either:
      labelling one bar would have strapped a quarter of the ring and left
      the other three as floating islands under the same supply name. The
      left and right bars are now drawn at the ring's FULL outer height, so
      they overlap the bottom and top bars at every corner and the annulus
      merges into one polygon.
    * **The contacts are an array of `CO_SIDE` squares, not four bars.**
      The bars were 0.468 um x up to 596.698 um. They passed the curated
      deck's `contact.width.1`, whose own description calls itself an
      approximation of gf180mcu's `CO.1` *exact* min/max size rule -- so
      DRC-clean did not mean manufacturable. See `contact_array`.
    * **`Pplus` 31/0 marks the ring.** A substrate tie is p+ diffusion in
      the p-substrate; without the implant the ring is just undifferentiated
      `Comp`. Drawn `IMPLANT_MARGIN` outside the `Comp` ring, which is what
      makes the block's own bounding box 0.16 um larger on each side.

    `label_net` now does what its name says: it labels the single closed
    annulus. It is still only half the job -- the caller must also ROUTE the
    ring into the rest of that net's island, or `klt erc` resolves the ring
    as a second island under the same supply name and fires
    `erc.unconnected_net`. `gen_adc_top.py` does both.

    Returns the ring's outer box.
    """
    outer = box.enlarged(width, width)
    inner = box
    # Four Comp bars (a ring drawn as rectangles keeps every edge
    # axis-aligned and every corner a simple overlap).
    bars = [
        kdb.Box(outer.left, outer.bottom, outer.right, inner.bottom),  # bottom
        kdb.Box(outer.left, inner.top, outer.right, outer.top),  # top
        kdb.Box(outer.left, inner.bottom, inner.left, inner.top),  # left
        kdb.Box(inner.right, inner.bottom, outer.right, inner.top),  # right
    ]

    # Metal1: a CLOSED annulus. The left/right bars span the ring's full
    # outer height, so each overlaps the bottom and top bars at the corner.
    inset = width // 4
    metal1_shapes = [
        kdb.Box(outer.left + inset, outer.bottom + inset, inner.left - inset, outer.top - inset),
        kdb.Box(inner.right + inset, outer.bottom + inset, outer.right - inset, outer.top - inset),
        kdb.Box(outer.left + inset, outer.bottom + inset, outer.right - inset, inner.bottom - inset),
        kdb.Box(outer.left + inset, inner.top + inset, outer.right - inset, outer.top - inset),
    ]

    # Contact array. The horizontal runs span the ring's full width; the
    # vertical runs stop `CO_SIDE + CO_SPACE` short of them at each end, so
    # `contact.space.1` holds around the corners too rather than only along
    # a straight run.
    band = (width - CO_SIDE) // 2
    corner = CO_SIDE + CO_SPACE
    runs = [
        (
            kdb.Box(
                outer.left + band, outer.bottom + band,
                outer.right - band, outer.bottom + band + CO_SIDE,
            ),
            True,
        ),
        (
            kdb.Box(
                outer.left + band, outer.top - band - CO_SIDE,
                outer.right - band, outer.top - band,
            ),
            True,
        ),
        (
            kdb.Box(
                outer.left + band, outer.bottom + band + corner,
                outer.left + band + CO_SIDE, outer.top - band - corner,
            ),
            False,
        ),
        (
            kdb.Box(
                outer.right - band - CO_SIDE, outer.bottom + band + corner,
                outer.right - band, outer.top - band - corner,
            ),
            False,
        ),
    ]
    return _draw_guard_ring_layers(
        cell, layers, box, width, label_net,
        bars=bars, metal1_shapes=metal1_shapes, runs=runs, ring_name="guard ring",
    )


def notched_ring_bars(box: kdb.Box, notch: kdb.Box, width: int) -> list[kdb.Box]:
    """The six `Comp` bars of an L-shaped guard ring.

    The ringed region is `box` minus `notch`, where `notch` is a rectangle
    in `box`'s TOP-RIGHT corner (`notch.right == box.right`,
    `notch.top == box.top`, `box.left < notch.left`, `box.bottom <
    notch.bottom`). The ring is drawn outside that L, `width` wide, so it
    follows the notch's left wall and floor instead of cutting across them.

    Bars overlap at every corner, so their union is one closed polygon
    (same corner discipline as :func:`draw_guard_ring`).
    """
    if not (
        notch.right == box.right
        and notch.top == box.top
        and box.left < notch.left
        and box.bottom < notch.bottom
    ):
        raise ValueError(f"notch {notch} is not in the top-right corner of {box}")
    w = width
    return [
        kdb.Box(box.left - w, box.bottom - w, box.right + w, box.bottom),  # bottom
        kdb.Box(box.left - w, box.bottom, box.left, box.top + w),  # left
        kdb.Box(box.left - w, box.top, notch.left + w, box.top + w),  # top
        kdb.Box(notch.left, notch.bottom, notch.left + w, box.top + w),  # notch wall
        kdb.Box(notch.left, notch.bottom, box.right + w, notch.bottom + w),  # notch floor
        kdb.Box(box.right, box.bottom, box.right + w, notch.bottom + w),  # right
    ]


def notched_ring_floor_metal1(notch: kdb.Box, width: int) -> kdb.Box:
    """Metal1 of the notch-floor bar of :func:`draw_notched_guard_ring`
    (the bar a strap from a ring sitting IN the notch lands on)."""
    inset = width // 4
    return kdb.Box(
        notch.left + inset, notch.bottom + inset,
        notch.right + width - inset, notch.bottom + width - inset,
    )


def draw_notched_guard_ring(
    cell: kdb.Cell,
    layers: dict[tuple[int, int], int],
    box: kdb.Box,
    notch: kdb.Box,
    width: int = 1200,
    label_net: str | None = None,
) -> kdb.Box:
    """:func:`draw_guard_ring` for the L-shaped region `box` minus `notch`.

    Same layers, same CO.1 contact array, same closed Metal1 annulus, same
    `Pplus` marking and `label_net` placement (on the bottom bar, as there).
    Only the outline differs. Returns the ring's outer BOUNDING box; the
    L-shaped outer polygon's area is that minus the part of the notch the
    ring does not occupy, see `notched_ring_outer_area_dbu2`.
    """
    bars = notched_ring_bars(box, notch, width)

    # Metal1: the merged Comp annulus shrunk by `width // 4` on every side,
    # exactly the per-bar inset draw_guard_ring uses; the bars overlap at
    # the corners, so the shrunk polygon stays one closed ring.
    inset = width // 4
    ring = kdb.Region()
    for bar in bars:
        ring.insert(bar)
    ring.merge()
    metal1_shapes = ring.sized(-inset)

    # Contact bands: horizontal runs full length, vertical runs stop
    # `CO_SIDE + CO_SPACE` short of the horizontal run they meet.
    band = (width - CO_SIDE) // 2
    corner = CO_SIDE + CO_SPACE
    b_bot, b_left, b_top, b_wall, b_floor, b_right = bars
    runs = [
        (kdb.Box(b_bot.left + band, b_bot.bottom + band,
                 b_bot.right - band, b_bot.bottom + band + CO_SIDE), True),
        (kdb.Box(b_top.left + band, b_top.top - band - CO_SIDE,
                 b_top.right - band, b_top.top - band), True),
        (kdb.Box(b_floor.left + band, b_floor.bottom + band,
                 b_floor.right - band, b_floor.bottom + band + CO_SIDE), True),
        (kdb.Box(b_left.left + band, b_bot.bottom + band + corner,
                 b_left.left + band + CO_SIDE, b_top.top - band - corner), False),
        (kdb.Box(b_wall.left + band, b_floor.bottom + band + corner,
                 b_wall.left + band + CO_SIDE, b_top.top - band - corner), False),
        (kdb.Box(b_right.right - band - CO_SIDE, b_bot.bottom + band + corner,
                 b_right.right - band, b_floor.bottom + band - CO_SPACE), False),
    ]
    return _draw_guard_ring_layers(
        cell, layers, box, width, label_net,
        bars=bars, metal1_shapes=metal1_shapes, runs=runs, ring_name="notched guard ring",
    )


def notched_ring_outer_area_dbu2(box: kdb.Box, notch: kdb.Box, width: int) -> int:
    """Area (dbu^2) of the L-shaped outer boundary of the notched ring:
    its bounding box minus the part of the notch the ring does not cover."""
    outer = box.enlarged(width, width)
    cut = kdb.Box(notch.left + width, notch.bottom + width, outer.right, outer.top)
    return outer.area() - cut.area()


@dataclass(frozen=True)
class MimCap:
    """One drawn `cap_mim_2f0fF` MiM capacitor and the boxes a caller needs
    in order to wire it."""

    #: FuseTop. This IS the device: its width x length are the PDK subckt's
    #: own `c_width`/`c_length`, and the extraction deck computes
    #: `C = area_cap * area(plate)` from it.
    plate: kdb.Box
    #: Metal4 bottom plate: `MIM_M4_ENCLOSURE` outside `plate` on three
    #: sides and a `MIM_M4_LANDING` tab below it. Its lower-left corner is
    #: the tile origin `(x0, y0)` the stack was drawn at.
    bottom: kdb.Box
    #: Via4 on the plate centre, present only when the cap was drawn as a
    #: recognised device (`device=True`).
    top_via: kdb.Box | None
    #: Metal5 landing pad over `top_via` -- the top terminal's routing metal.
    top_pad: kdb.Box | None

    @property
    def footprint(self) -> kdb.Box:
        """The stack's own drawn extent (== `bottom`). What tiling pitches
        against, via `mim_pitch`."""
        return self.bottom


def mim_footprint(cw: int, cl: int) -> tuple[int, int]:
    """Drawn `(width, height)` of a `cw` x `cl`-plate MiM stack: the plate,
    `MIM_M4_ENCLOSURE` on the left, right and top, and the `MIM_M4_LANDING`
    tab below (`MIMTM.10(b)` -- see `draw_mim_cap`)."""
    return cw + 2 * MIM_M4_ENCLOSURE, cl + MIM_M4_ENCLOSURE + MIM_M4_LANDING


def mim_pitch(cw: int, cl: int) -> tuple[int, int]:
    """Minimum legal tiling `(x_pitch, y_pitch)` for a `cw` x `cl`-plate MiM
    unit.

    X: the drawn footprint plus `mim.space.1`'s bottom-plate spacing.

    Y: the footprint plus `MIM_DROP_CHANNEL` -- the routing channel every
    row needs BELOW it for its units' down-stack patches. `MIMTM.1` keeps
    routing Metal4 `MIM_M4_SPACE` from every virtual bottom plate, so the
    channel is that clearance, the `MIM_DROP_PAD` patch, and the clearance
    again; the pad is the only thing between two rows' Metal4 that is not
    itself a plate. Since issue #1419 the pitch is therefore not square:
    this layout's ratified 4.0 um plate (DR-0019) tiles at 6.4 x 8.6 um
    (it was 6.4 x 6.4 um with the Via3-in-the-ring contact that `MIMTM.10`
    forbids, and 5.1136 um square at the pre-DR-0019 2.7136 um plate).
    """
    w, h = mim_footprint(cw, cl)
    return w + MIM_M4_SPACE, h + MIM_DROP_CHANNEL


def draw_mim_cap(
    cell: kdb.Cell,
    layers: dict[tuple[int, int], int],
    x0: int,
    y0: int,
    cw: int,
    cl: int,
    *,
    device: bool = False,
) -> MimCap:
    """Draw one `cap_mim_2f0fF` MiM capacitor whose PLATE is `cw` x `cl`,
    with the stack's drawn footprint starting at `(x0, y0)`.

    `cw`/`cl` are the PDK subcircuit's own `c_width`/`c_length` -- the
    FuseTop top plate -- NOT the drawn footprint. That distinction is the
    whole point of this function's current shape, and getting it backwards
    is exactly the defect this replaced (issue #70): the previous version
    took `cw`/`cl` as the *Metal4* size and derived FuseTop by insetting it,
    which (a) drew a plate 0.6 um smaller than the ratified device on every
    side and (b) could not satisfy `mim.enclosing.fusetop.1` at all, because
    its inset was capped at 0.3 um against a 0.6 um rule.

    The stack, outward from the plate:

    * **FuseTop** = the plate, `cw` x `cl`, at `(x0 + MIM_M4_ENCLOSURE,
      y0 + MIM_M4_LANDING)`;
    * **Metal4** = the bottom plate, `MIM_M4_ENCLOSURE` (`MIMTM.3`, 0.6 um)
      outside the plate on the left, right and top, and a tab
      `MIM_M4_LANDING` (1.06 um) deep below it -- the landing the bottom
      plate's Via4 needs under `MIMTM.10(b)` (issue #1419; see the
      constant). A rule each, so the footprint is derived rather than
      chosen;
    * with `device=True`, **CAP_MK** (117/5) and **MIM_L_MK** (117/10) over
      the plate, plus a **Via4** on the plate centre and a **Metal5** landing
      pad over it.

    `device=True` is what makes `klt extract` recognise the stack as a
    `cap_mim_2f0_m4m5_noshield` device rather than inert geometry: the
    gf180mcu extraction deck derives its top plate as
    `fusetop.interacting(cap_mk).interacting(mim_l_mk)`, exactly as the PDK's
    own KLayout LVS deck does. It is deliberately opt-in: a marked cap whose
    two plates are not wired to anything extracts as a real device on two
    floating nets, which is an LVS mismatch, not a result. Draw the markers
    only where the caller also draws the connectivity (`../README.md`).

    Without `device=True` no Via4 is drawn either -- Via4 is an ordinary
    `metals[3] <-> metals[4]` via to the extraction deck unless it belongs to
    a *recognised* capacitor (upstream klayout-tools#368 excludes exactly
    that overlap), so a Via4 on an unmarked stack would short the bottom
    plate to the top-plate metal. The dummy ring draws the same Metal4 tab
    as a real unit so an edge unit sees the same geometry, and nothing else.
    """
    if cw <= 0 or cl <= 0:
        raise ValueError(f"MiM plate must be positive, got {cw} x {cl}")
    plate = kdb.Box(
        x0 + MIM_M4_ENCLOSURE,
        y0 + MIM_M4_LANDING,
        x0 + MIM_M4_ENCLOSURE + cw,
        y0 + MIM_M4_LANDING + cl,
    )
    bottom = kdb.Box(
        x0, y0, x0 + cw + 2 * MIM_M4_ENCLOSURE, y0 + MIM_M4_LANDING + cl + MIM_M4_ENCLOSURE
    )
    cell.shapes(layers[L_METAL4]).insert(bottom)
    cell.shapes(layers[L_FUSETOP]).insert(plate)
    if not device:
        return MimCap(plate=plate, bottom=bottom, top_via=None, top_pad=None)

    cell.shapes(layers[L_CAP_MK]).insert(plate)
    cell.shapes(layers[L_MIM_L_MK]).insert(plate)
    via_half = VIA_SIDE // 2
    if min(cw, cl) < VIA_SIDE + 2 * VIA_METAL_MARGIN:
        raise ValueError(
            f"MiM plate {cw} x {cl} too small to land a top-plate Via4"
        )
    centre = plate.center()
    top_via = kdb.Box(
        centre.x - via_half, centre.y - via_half,
        centre.x + via_half, centre.y + via_half,
    )
    # `mim.enclosing.via4.1` (MIMTM.2, 0.4 um) is measured against the
    # virtual bottom plate, which for this construction is the drawn Metal4.
    assert top_via.left - bottom.left >= MIM_VIA4_ENCLOSURE, (
        "top-plate Via4 violates mim.enclosing.via4.1"
    )
    cell.shapes(layers[L_VIA4]).insert(top_via)
    top_pad = top_via.enlarged(VIA_METAL_MARGIN, VIA_METAL_MARGIN)
    cell.shapes(layers[L_METAL5]).insert(top_pad)
    return MimCap(plate=plate, bottom=bottom, top_via=top_via, top_pad=top_pad)


def draw_mim_bottom_riser(
    cell: kdb.Cell,
    layers: dict[tuple[int, int], int],
    cap: MimCap,
    trunk: kdb.Box,
) -> None:
    """Wire `cap`'s Metal4 bottom plate down to the Metal1 `trunk` it belongs
    to: Via4 up to Metal5, then a separate Metal4 patch, then
    Via3/Via2/Via1 on Metal3/Metal2.

    WHY THE BOTTOM PLATE GOES UP BEFORE IT GOES DOWN (`MIMTM.10`, issue
    #1419). The DRM's MiM option B forbids any Via3 on the bottom plate and
    says the plate "can only be connected through the higher Via". Until
    #1419 this riser put its Via3 in the Metal4 ring below the FuseTop
    plate -- outside FuseTop, which is where the native deck's `MIMTM.10`
    stops looking, but inside the virtual bottom plate `FuseTop.sized(1.06)
    & Metal4`, which the rule's text covers. So the plate is now contacted
    through the Via4 on the landing tab `draw_mim_cap` draws for it, onto a
    Metal5 pad, and the down-stack lands on a **routing** Metal4 patch
    `MIM_M4_SPACE` below the tab. That patch is a different Metal4 polygon
    -- it touches no plate conductor on Metal4, and joins the plate only
    through Metal5 -- so the Via3 on it is the "separate routing metal"
    `MIMTM.10(b)` permits, and its `MIM_M4_SPACE` clearances to the tab above
    and to the next row's ring below are `MIMTM.1`.

    The riser runs on **Metal2** below the patch for its whole vertical span,
    because that span crosses whatever lies between: Metal2 carries no
    connectivity to Metal1 except through a Via1, so the crossing is free,
    whereas a Metal1 riser would short into every stub it passed. It lands on
    `trunk` with a single Via1 -- the same "exactly one contact per terminal"
    discipline the Poly2 risers in `Channel` use.

    Stack, top to bottom, all on the cap's centre column: the tab's Via4 and
    its Metal5 pad; a Metal5 strip down to the patch; the patch's Via4; the
    `MIM_DROP_PAD`-square Metal4 patch; a Via3; the same-square Metal3 pad; a
    Via2; the Metal2 strip; a Via1 on `trunk`. `trunk` is expected at or
    below the patch (`gen_adc_top.py` places each row's trunks just under
    its channel); a trunk above it would still be legal, only longer.
    """
    x = cap.bottom.center().x
    if not (trunk.left + VIA_SIDE <= x <= trunk.right - VIA_SIDE):
        raise ValueError(
            f"bottom-plate riser at x={x} does not land inside its trunk "
            f"({trunk.left}..{trunk.right}) -- the cap is not over its own net"
        )
    pad = VIA_SIDE // 2 + VIA_METAL_MARGIN
    half = VIA_SIDE // 2
    y0 = cap.bottom.bottom

    # 1: the landing Via4 on the tab. `MIMTM.5` keeps it `MIM_VIA4_ENCLOSURE`
    #    below FuseTop and `MIMTM.2` the same above the tab's bottom edge.
    y_land = y0 + MIM_VIA4_ENCLOSURE + half
    assert cap.plate.bottom - (y_land + half) >= MIM_VIA4_ENCLOSURE, (
        "bottom-plate Via4 violates MIMTM.5 (FuseTop to Via4)"
    )
    landing_via = kdb.Box(x - half, y_land - half, x + half, y_land + half)
    cell.shapes(layers[L_VIA4]).insert(landing_via)
    cell.shapes(layers[L_METAL5]).insert(
        landing_via.enlarged(VIA_METAL_MARGIN, VIA_METAL_MARGIN)
    )

    # 2: the routing Metal4 patch, `MIM_M4_SPACE` below the virtual plate.
    patch_top = y0 - MIM_M4_SPACE
    patch = kdb.Box(x - pad, patch_top - MIM_DROP_PAD, x + pad, patch_top)
    y_drop = patch.center().y
    cell.shapes(layers[L_METAL4]).insert(patch)
    cell.shapes(layers[L_METAL5]).insert(
        kdb.Box(x - pad, y_drop - pad, x + pad, y_land + pad)
    )
    cell.shapes(layers[L_VIA4]).insert(
        kdb.Box(x - half, y_drop - half, x + half, y_drop + half)
    )

    # 3: the down-stack off the patch, in separate routing metal.
    for via_layer in (L_VIA3, L_VIA2):
        cell.shapes(layers[via_layer]).insert(
            kdb.Box(x - half, y_drop - half, x + half, y_drop + half)
        )
    cell.shapes(layers[L_METAL3]).insert(patch)
    y_bot = trunk.center().y
    cell.shapes(layers[L_METAL2]).insert(
        kdb.Box(x - pad, min(y_bot, y_drop) - pad, x + pad, max(y_bot, y_drop) + pad)
    )
    cell.shapes(layers[L_VIA1]).insert(
        kdb.Box(x - half, y_bot - half, x + half, y_bot + half)
    )




def label_metal5(
    cell: kdb.Cell, layers: dict[tuple[int, int], int], box: kdb.Box, name: str
) -> None:
    """Metal5 (81/10) text at `box`'s centre naming the terminal. Every metal
    level in the pinned extraction deck has its own datatype-10 label purpose;
    the MiM top plate's terminal is reached on Metal5, so that is where its
    pin name has to be drawn."""
    cell.shapes(layers[L_METAL5_LABEL]).insert(kdb.Text(name, kdb.Trans(box.center())))


# --------------------------------------------------------------------------- #
# block-edge pins (issue #1382)
# --------------------------------------------------------------------------- #

#: Width of the Metal2 strap that carries a block-edge pin in from the trunk
#: it lands on: the same via-landing width the CDAC plate routes use
#: (`VIA_SIDE + 2 * VIA_METAL_MARGIN`), so every strap encloses its Via1 by
#: 140 nm a side against `metal2.enclosing.via1.1`'s 10 and clears
#: `metal2.width.1` (280) by 260.
PIN_STRAP_W = VIA_SIDE + 2 * VIA_METAL_MARGIN
assert (PIN_STRAP_W - VIA_SIDE) // 2 >= _METAL2_VIA1_ENCLOSURE_MIN, (
    "edge-pin strap too narrow to enclose its Via1 (metal2.enclosing.via1.1)"
)
assert PIN_STRAP_W >= _METAL2_WIDTH_MIN, "edge-pin strap violates metal2.width.1"

#: Clearance an edge-pin strap keeps from every other net's Metal2:
#: `metal2.space.1` plus the 100 nm of headroom `stitch_metal2` demands of
#: its own corridors.
PIN_METAL2_CLEARANCE = _METAL2_SPACE_MIN + 100

#: How far short of the pad's centre a strap entering the pad stops. The
#: pad's centre carries the label, and `klt lef-abstract` makes a pin's
#: `PORT` the bounding box of every drawn polygon containing the declared
#: point: with the strap running through the centre that box would be the
#: whole drop, advertising metal that is not there (issue #1381's
#: `port_box_unfaithful`). Stopping here leaves the pad itself as the
#: `PORT`, overlapping the strap by the same 500 nm on the way in.
PAD_STRAP_STOP = 500


def draw_via1(
    cell: kdb.Cell, layers: dict[tuple[int, int], int], x: int, y: int
) -> kdb.Box:
    """One square Via1 of the block's standard `VIA_SIDE`, centred at
    `(x, y)`."""
    half = VIA_SIDE // 2
    box = kdb.Box(x - half, y - half, x + half, y + half)
    cell.shapes(layers[L_VIA1]).insert(box)
    return box


def draw_edge_pin(
    cell: kdb.Cell,
    layers: dict[tuple[int, int], int],
    name: str,
    pad: kdb.Box,
    trunk: kdb.Box,
    via_x: int,
) -> list[kdb.Box]:
    """A block-edge pin: a Metal2 pad named by a Metal2 label, carried in to
    ONE Via1 on `trunk` by a Metal2 strap.

    The strap is an "L" with its corner at `(via_x, pad`'s centre line)`: a
    vertical leg from the Via1 on `trunk`'s own track up or down to that
    line, and a horizontal leg along it into the pad. For a pad centred on
    the Via1's own column the horizontal leg has no length and only the
    vertical leg is drawn. Every leg is `PIN_STRAP_W` wide, so the Via1 is
    enclosed by 140 nm on every side. The leg that enters the pad stops
    short of the pad's centre (`PAD_STRAP_STOP` at the leg's end, or at its
    centre line for a straight drop), which leaves the centre -- where the
    label goes -- on the pad alone.

    Metal2 over the guard ring is what makes a pad on the block BOUNDARY
    possible at all: the ring is the outermost drawn geometry on every edge
    and its Metal1 annulus is `vss`, and a Metal2 pad sits over it without
    connecting to it (no Via1 there), the same property every other top-level
    Metal2 strap in this block relies on.

    Asserts the cut lands inside `trunk` -- a Via1 on empty substrate is
    silent (DRC-clean, and simply leaves the pad unconnected), the failure
    `stitch`'s own docstring records from this block's first assembled run.

    Returns the boxes drawn (pad first), for the caller's clearance check
    and pin manifest.
    """
    half = PIN_STRAP_W // 2
    via_y = trunk.center().y
    via = draw_via1(cell, layers, via_x, via_y)
    if not trunk.contains(via.p1) or not trunk.contains(via.p2):
        raise RuntimeError(
            f"edge pin {name!r}: Via1 at {via} is not inside its trunk "
            f"{trunk} -- the pad would connect to nothing"
        )
    pad_c = pad.center()
    cell.shapes(layers[L_METAL2]).insert(pad)
    if via_x == pad_c.x:
        corner_y = pad_c.y + (PAD_STRAP_STOP if via_y > pad_c.y else -PAD_STRAP_STOP)
    else:
        corner_y = pad_c.y
    vertical = kdb.Box(
        via_x - half, min(via_y, corner_y) - half,
        via_x + half, max(via_y, corner_y) + half,
    )
    cell.shapes(layers[L_METAL2]).insert(vertical)
    drawn = [pad, vertical]
    if via_x != pad_c.x:
        toward_via = PAD_STRAP_STOP if via_x > pad_c.x else -PAD_STRAP_STOP
        horizontal = kdb.Box(
            pad_c.x + toward_via, pad_c.y - half, via_x, pad_c.y + half
        )
        cell.shapes(layers[L_METAL2]).insert(horizontal)
        drawn.append(horizontal)
    cell.shapes(layers[L_METAL2_LABEL]).insert(kdb.Text(name, kdb.Trans(pad_c)))
    return drawn


def assert_metal2_clear(
    before: kdb.Region, groups: list[tuple[str, list[kdb.Box]]]
) -> None:
    """Fail if two Metal2 boxes of DIFFERENT nets come within
    `PIN_METAL2_CLEARANCE` of each other, or if any of them comes within it
    of `before` -- every Metal2 shape that was already drawn.

    The edge-pin straps are laid out by hand (an L per pin, at chosen
    columns), outside any `Channel`, so nothing downstream would notice two
    differently-named nets' straps landing on top of each other -- and a
    Metal2-over-Metal2 touch is a merged net that `klt lvs` reports, not a
    DRC violation. This is the same "searched or asserted, never assumed"
    discipline `_pick_column` and `geo.assert_no_bar_shorts` apply to the
    Metal1 routes, one metal level up. Same-net shapes may overlap freely
    (the legs of one pin's L do); different nets must keep the clearance.
    """
    for index, (net, boxes) in enumerate(groups):
        grown = kdb.Region()
        for box in boxes:
            grown.insert(box.enlarged(PIN_METAL2_CLEARANCE, PIN_METAL2_CLEARANCE))
        hit = before & grown
        if not hit.is_empty():
            raise RuntimeError(
                f"edge pin {net!r} comes within {PIN_METAL2_CLEARANCE} nm of "
                f"Metal2 already drawn at {hit.bbox()} -- move its strap"
            )
        for other_net, other_boxes in groups[index + 1:]:
            other = kdb.Region()
            for box in other_boxes:
                other.insert(box)
            hit = other & grown
            if not hit.is_empty():
                raise RuntimeError(
                    f"edge pin straps for {net!r} and {other_net!r} come "
                    f"within {PIN_METAL2_CLEARANCE} nm of each other at "
                    f"{hit.bbox()} -- they would merge"
                )


def area_um2(box: kdb.Box) -> float:
    """`box`'s area in um^2, from a dbu-unit box at this module's DBU_UM."""
    return box.width() * DBU_UM * box.height() * DBU_UM
