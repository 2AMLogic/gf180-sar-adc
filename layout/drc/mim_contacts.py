#!/usr/bin/env python3
"""Geometric check of how every MiM capacitor's bottom plate is contacted
(issue #1419), independent of any DRC deck.

WHY THIS EXISTS
---------------
gf180mcu's MiM option B rule `MIMTM.10` says (a) no Via3 may touch the MiM
bottom-plate metal and (b) the bottom plate "can only be connected through
the higher Via". The PDK's native deck implements (a) as
`topmin1_via.and(topmin1_metal.and(fusetop))` -- a Via3 counts only where it
overlaps FuseTop itself. A Via3 in the Metal4 ring *outside* FuseTop is on
the rule's "virtual bottom plate" (`FuseTop.sized(1.06um) & Metal4`, the
plate MIMTM.1/.2/.3 all scope to) yet the native check never sees it, and
the curated `klt drc` deck has no MIMTM.10 at all. Until #1419 this block
contacted all 1024 bottom plates with exactly such a Via3, under two decks
that both reported zero.

So the rule is re-stated here as geometry over the drawn layers, the way the
issue states it:

  1. no Via3 touches the virtual bottom plate, nor the whole Metal4
     polygon that carries a FuseTop plate (its "continuous conductor",
     landing tab included);
  2. every ACTIVE plate (CAP_MK and MIM_L_MK over FuseTop) has a Via4
     contact on that polygon, outside FuseTop by `MIMTM.5` (0.4 um) and
     enclosed by Metal4 by `MIMTM.2` (0.4 um), and FuseTop is enclosed by
     Metal4 by `MIMTM.3` (0.6 um);
  3. no DUMMY plate (no marks) carries any cut, Via3 or Via4, on its metal;
  4. a plate's top and bottom contacts reach DIFFERENT Metal5 polygons --
     the same polygon would short the two plates.

Nothing here reads a netlist: 4 is a geometric stand-in for the connectivity
LVS proves, kept because it is cheap and catches the one drawing error (a
bottom-plate Metal5 strip grown into the top-plate mesh) that would
otherwise be invisible to 1-3.

WHAT RUNS IT
------------
`run_drc.py` runs it beside `klt drc` on every cell its manifest marks
`mim_contacts`, and exercises the negative control described in
`plant_via3_on_rim` on a scratch copy. Needs the pip `klayout` package only
(no `klt`, no PDK). By hand:

    python3 layout/drc/mim_contacts.py --json layout/adc-top/adc_block.gds

Exit 0 when the stream is clean, 2 when it has findings, 1 on a tooling
error. The JSON is the stable contract: a `census` of what was counted and
a `violations` list.
"""

from __future__ import annotations

import argparse
import json
import signal
import sys

import klayout.db as kdb

L_METAL4 = (46, 0)
L_VIA3 = (40, 0)
L_VIA4 = (41, 0)
L_FUSETOP = (75, 0)
L_METAL5 = (81, 0)
L_CAP_MK = (117, 5)
L_MIM_L_MK = (117, 10)

#: The DRM's own MiM option B numbers, in nm at this layout's 1 nm dbu.
VIRTUAL_OVERSIZE = 1060  # FuseTop.sized(1.06 um) -- the virtual bottom plate
VIA4_TO_FUSETOP = 400  # MIMTM.5
VIA4_IN_BOTTOM = 400  # MIMTM.2
FUSETOP_IN_BOTTOM = 600  # MIMTM.3

CENSUS_KEYS = (
    "fusetop_plates",
    "active_plates",
    "dummy_plates",
    "via3_on_virtual_plate",
    "via3_on_bottom_metal",
    "via4_contacts_outside_fusetop",
    "active_plates_with_contact",
    "active_plates_without_contact",
    "dummy_plates_with_cut",
    "shorted_top_and_bottom_metal5",
)


def _region(layout: kdb.Layout, layer: tuple[int, int], cell: kdb.Cell) -> kdb.Region:
    index = layout.find_layer(layer)
    if index is None:
        return kdb.Region()
    return kdb.Region(cell.begin_shapes_rec(index))


def plant_via3_on_rim(layout: kdb.Layout, cell_name: str | None = None) -> kdb.Box:
    """Draw one Via3 in the Metal4 rim of the first active plate, outside
    FuseTop: the negative control.

    It lands in the LEFT rim, between FuseTop's edge and Metal4's, at the
    plate's mid-height -- on the virtual bottom plate, clear of every other
    cut, and invisible to the native `MIMTM.10`, which only looks under
    FuseTop. Returns the Via3 box drawn.
    """
    top = layout.top_cell() if cell_name is None else layout.cell(cell_name)
    fuse = _region(layout, L_FUSETOP, top)
    marks = _region(layout, L_CAP_MK, top) & _region(layout, L_MIM_L_MK, top)
    active = (fuse & marks).merged()
    if active.is_empty():
        raise ValueError("no active MiM plate to plant a Via3 beside")
    plate = active[0].bbox()
    metal4 = _region(layout, L_METAL4, top).merged()
    under = metal4.interacting(kdb.Region(plate))
    bottom = under[0].bbox()
    x = (plate.left + bottom.left) // 2
    y = plate.center().y
    via = kdb.Box(x - 130, y - 130, x + 130, y + 130)
    layer = layout.layer(*L_VIA3)
    top.shapes(layer).insert(via)
    return via


def census(layout: kdb.Layout, cell_name: str | None = None) -> dict:
    """Count what the four rules above are stated over, and list every
    finding. A stream is clean when `violations` is empty."""
    top = layout.top_cell() if cell_name is None else layout.cell(cell_name)
    fuse = _region(layout, L_FUSETOP, top).merged()
    metal4 = _region(layout, L_METAL4, top).merged()
    via3 = _region(layout, L_VIA3, top).merged()
    via4 = _region(layout, L_VIA4, top).merged()
    metal5 = _region(layout, L_METAL5, top).merged()
    marks = _region(layout, L_CAP_MK, top) & _region(layout, L_MIM_L_MK, top)

    out = dict.fromkeys(CENSUS_KEYS, 0)
    out["violations"] = []
    if fuse.is_empty():
        return out

    # The whole Metal4 polygon under every FuseTop plate: the plate's own
    # continuous conductor, tab included. The virtual plate is the DRM's
    # sized-FuseTop clip of it.
    bottom_metal = metal4.interacting(fuse)
    virtual = fuse.sized(VIRTUAL_OVERSIZE) & metal4
    out["fusetop_plates"] = fuse.count()
    out["via3_on_virtual_plate"] = (via3 & virtual).count()
    out["via3_on_bottom_metal"] = (via3 & bottom_metal).count()
    if out["via3_on_virtual_plate"] or out["via3_on_bottom_metal"]:
        hit = via3 & (virtual | bottom_metal)
        out["violations"].append(
            f"{hit.count()} Via3 cut(s) touch a MiM bottom plate (MIMTM.10); "
            f"first at {hit[0].bbox()}"
        )

    active = fuse & marks
    dummy = fuse - marks
    out["active_plates"] = active.count()
    out["dummy_plates"] = dummy.count()

    for plate in active.each():
        plate = kdb.Region(plate)
        metal = metal4.interacting(plate)
        # MIMTM.3: the drawn Metal4 must enclose FuseTop on every side.
        if not (plate.sized(FUSETOP_IN_BOTTOM) - metal).is_empty():
            out["violations"].append(
                f"active plate at {plate.bbox()} is not enclosed by Metal4 "
                f"by {FUSETOP_IN_BOTTOM} nm (MIMTM.3)"
            )
        # The bottom-plate contact: a Via4 on the plate's own Metal4, clear
        # of FuseTop (MIMTM.5), enclosed by that Metal4 (MIMTM.2).
        outside = (via4 & metal).not_interacting(plate)
        inner = metal.sized(-VIA4_IN_BOTTOM)
        good = kdb.Region()
        for via in outside.each():
            via = kdb.Region(via)
            if (via & plate.sized(VIA4_TO_FUSETOP)).is_empty() and (via - inner).is_empty():
                good.insert(via)
        n = good.count()
        out["via4_contacts_outside_fusetop"] += n
        if n:
            out["active_plates_with_contact"] += 1
        else:
            out["active_plates_without_contact"] += 1
            out["violations"].append(
                f"active plate at {plate.bbox()} has no Via4 contact on its "
                f"Metal4 outside FuseTop by {VIA4_TO_FUSETOP} nm, enclosed by "
                f"{VIA4_IN_BOTTOM} nm (MIMTM.5/MIMTM.2)"
            )
        # 4: the top contact (under FuseTop) and the bottom contact must not
        # share a Metal5 polygon.
        top_via = via4 & plate
        if not top_via.is_empty() and n:
            shared = metal5.interacting(top_via) & metal5.interacting(good)
            if not shared.is_empty():
                out["shorted_top_and_bottom_metal5"] += 1
                out["violations"].append(
                    f"plate at {plate.bbox()}: its top and bottom Via4 reach "
                    "the same Metal5 polygon -- the plates are shorted"
                )

    # 3: a dummy carries no cut at all.
    dummy_cuts = (via3 + via4) & metal4.interacting(dummy)
    if not dummy_cuts.is_empty():
        out["dummy_plates_with_cut"] = metal4.interacting(dummy_cuts).count()
        out["violations"].append(
            f"{dummy_cuts.count()} cut(s) on a dummy (no MIM_L_MK) plate's Metal4 "
            f"at {dummy_cuts[0].bbox()}"
        )
    return out


def check_file(path: str, cell_name: str | None = None) -> dict:
    layout = kdb.Layout()
    layout.read(path)
    return census(layout, cell_name)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true", help="print the census as JSON")
    parser.add_argument("--cell", help="check this cell instead of the top cell")
    parser.add_argument(
        "--plant-via3-on-rim",
        metavar="DST",
        help="negative control: write a copy with one Via3 planted in an "
        "active plate's Metal4 rim, then check that copy",
    )
    parser.add_argument("gds")
    args = parser.parse_args()
    try:
        layout = kdb.Layout()
        layout.read(args.gds)
        if args.plant_via3_on_rim:
            plant_via3_on_rim(layout, args.cell)
            layout.write(args.plant_via3_on_rim)
        result = census(layout, args.cell)
    except Exception as exc:  # klayout raises plain RuntimeError subclasses
        print(f"mim_contacts: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        for key in CENSUS_KEYS:
            print(f"  {key:<36} {result[key]}")
        for violation in result["violations"]:
            print(f"  VIOLATION: {violation}")
    return 2 if result["violations"] else 0


if __name__ == "__main__":
    # A downstream `head` closing the pipe is not a finding (CLI idiom).
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    sys.exit(main())
