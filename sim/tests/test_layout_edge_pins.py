#!/usr/bin/env python3
"""ADC_BLOCK's interface as drawn (issue #1382): `adc_block.pins.json`
against the GDS it describes.

    python3 -m unittest discover -s sim/tests -v

Why this file exists. The issue's acceptance criteria are stated as
geometry -- four analog nets "reachable by drawn pin geometry at one short
end", three comparator nets "reachable from one long side", and P/N
symmetry of the input routes "stated". `layout/adc-top/gen_adc_top.py`
now writes each of those as a number in `adc_block.pins.json` (layer, pad
rectangle, edge, the Via1 the pad lands through, and for every pin the
block still keeps as an interior label a computed column a strap to the
south edge would fit down). A manifest is a claim; this module is the
check, in two halves:

* stdlib only, so it runs in CI: the manifest's own consistency -- the
  seven moved pins and the supplies are on the edges the issue names,
  every port of the LVS reference is accounted for, no two pads touch,
  and `pinn`'s written route is `pinp`'s translated by the bank pitch;
* against the committed GDS, needing the pip `klayout` package (skipped
  where it is absent, like every other test here that measures geometry):
  each pad is a full Metal2 rectangle flush with the boundary and named
  on 36/10, its Via1 sits inside Metal1 and inside the pad's own Metal2
  polygon (a geometric connectivity chain, pad to trunk), the pinp/pinn
  routes are equal as drawn shapes under the translation, and every
  interior pin's reach column really is clear of Metal2.

What it does NOT show: that the Metal1 under a pad's Via1 is the right
NET. That is `klt lvs`'s to say (`layout/lvs/`), and the extracted
netlists' pin positions are the tool's own reading of the same labels.
"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from _loadmod import load_module

try:
    import klayout.db as kdb
except ImportError:  # pragma: no cover
    kdb = None
else:
    if not all(hasattr(kdb, n) for n in ("Layout", "Box", "Region")):  # pragma: no cover
        kdb = None

REPO = Path(__file__).resolve().parents[2]
ADC_TOP = REPO / "layout" / "adc-top"
GDS = ADC_TOP / "adc_block.gds"
MANIFEST = ADC_TOP / "adc_block.pins.json"
REFERENCE = ADC_TOP / "adc_block.ref.spice"

#: The pins the issue names, and the edge each was moved to.
WEST = ("vref", "vcm", "pinp", "pinn")
SOUTH = ("cmpclk", "dout", "doutb")
SUPPLIES = ("vdd", "vss")
PAD_DEPTH_UM = 2.0
METAL2_SPACE_UM = 0.28
STRAP_HALF_UM = 0.27


def _load_manifest() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def _reference_ports() -> list[str]:
    for line in REFERENCE.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^\.SUBCKT\s+(\S+)\s+(.*)$", line, re.IGNORECASE)
        if match and match.group(1).upper() == "ADC_BLOCK":
            return match.group(2).split()
    raise AssertionError("no ADC_BLOCK .SUBCKT in the LVS reference")


def _pins(manifest: dict, edge: str) -> dict[str, dict]:
    return {p["name"]: p for p in manifest["pins"] if p["edge"] == edge}


def _shifted(rect: list[float], dx: float, dy: float) -> list[float]:
    """A `[left, bottom, right, top]` (or `[x, y]`) rectangle translated."""
    return [round(v + (dx if i % 2 == 0 else dy), 3) for i, v in enumerate(rect)]


def _translated(a: kdb.Region, dy: int, b: kdb.Region) -> bool:
    """True when `b` is exactly `a` moved by `dy` (Region `==` is not a
    geometric comparison; a symmetric difference is)."""
    return (a.moved(0, dy) ^ b).is_empty()


class PinManifest(unittest.TestCase):
    """The manifest on its own: stdlib only, so CI runs it."""

    @classmethod
    def setUpClass(cls):
        cls.manifest = _load_manifest()

    def test_every_reference_port_is_accounted_for(self):
        named = {p["name"] for p in self.manifest["pins"]}
        missing = sorted(set(_reference_ports()) - named)
        self.assertEqual(
            missing, [], f"ports of adc_block.ref.spice with no pin entry: {missing}"
        )

    def test_the_analog_nets_are_on_the_west_short_end(self):
        west = _pins(self.manifest, "west")
        self.assertEqual(sorted(west), sorted(WEST))
        left = self.manifest["outline_um"][0]
        for name, pin in west.items():
            self.assertEqual(pin["layer"], "36/0", name)
            self.assertEqual(pin["pad_um"][0], left, f"{name}: not flush west")
            self.assertEqual(
                pin["pad_um"][2], round(left + PAD_DEPTH_UM, 3), f"{name}: pad depth"
            )
            self.assertEqual(pin["vias"], 1, name)

    def test_clock_outputs_and_supplies_are_on_the_south_long_side(self):
        south = _pins(self.manifest, "south")
        self.assertEqual(sorted(south), sorted(SOUTH + SUPPLIES))
        bottom = self.manifest["outline_um"][1]
        for name, pin in south.items():
            self.assertEqual(pin["layer"], "36/0", name)
            self.assertEqual(pin["pad_um"][1], bottom, f"{name}: not flush south")
            self.assertEqual(
                pin["pad_um"][3], round(bottom + PAD_DEPTH_UM, 3), f"{name}: pad depth"
            )
            self.assertEqual(pin["vias"], 1, name)
        self.assertEqual(
            {n: south[n]["use"] for n in SUPPLIES}, {"vdd": "supply", "vss": "supply"}
        )

    def test_no_other_edge_carries_a_pin_and_the_outline_is_unchanged(self):
        edges = {p["edge"] for p in self.manifest["pins"]}
        self.assertEqual(edges, {"west", "south", "interior"})
        # The outline did not move at #1382 (its area row); it moved 662.245 ->
        # 662.54 at issue #838, whose comparator load-resistor SAB overhang widened the
        # block's east side by 0.295 um.
        self.assertEqual(self.manifest["outline_um"], [-9.46, -14.22, 662.54, 196.24])

    def test_pads_do_not_touch_each_other(self):
        pads = [p for p in self.manifest["pins"] if p["edge"] != "interior"]
        for i, a in enumerate(pads):
            for b in pads[i + 1:]:
                ax0, ay0, ax1, ay1 = a["pad_um"]
                bx0, by0, bx1, by1 = b["pad_um"]
                overlap_x = min(ax1, bx1) - max(ax0, bx0)
                overlap_y = min(ay1, by1) - max(ay0, by0)
                touching = overlap_x > -METAL2_SPACE_UM and overlap_y > -METAL2_SPACE_UM
                self.assertFalse(
                    touching,
                    f"pads {a['name']!r} and {b['name']!r} are nearer than "
                    f"{METAL2_SPACE_UM} um (metal2.space.1)",
                )

    def test_pinn_route_is_pinn_translated_by_the_bank_pitch(self):
        west = _pins(self.manifest, "west")
        symmetry = self.manifest["input_route_symmetry"]
        self.assertEqual(symmetry["nets"], ["pinp", "pinn"])
        dy = symmetry["dy_um"]
        self.assertEqual(dy, 24.96, "the decode-bank pitch")
        pinp, pinn = west["pinp"], west["pinn"]
        self.assertEqual(pinn["pad_um"], _shifted(pinp["pad_um"], 0.0, dy))
        self.assertEqual(pinn["via_um"], _shifted(pinp["via_um"], 0.0, dy))
        self.assertEqual(
            pinn["trunk_continuation_um"], _shifted(pinp["trunk_continuation_um"], 0.0, dy)
        )
        self.assertEqual(
            pinn["strap_um"], [_shifted(s, 0.0, dy) for s in pinp["strap_um"]]
        )
        self.assertEqual(
            pinn["lands_on"].replace("_N", "_P").replace("`pinn`", "`pinp`"),
            pinp["lands_on"],
        )

    def test_every_interior_pin_has_a_south_reach_column_inside_its_trunk(self):
        interior = _pins(self.manifest, "interior")
        controls = [
            name for name in interior if name.startswith(("hi_", "lo_", "rel_"))
        ]
        self.assertEqual(len(controls), 54, "the switch controls, both banks")
        bottom = self.manifest["outline_um"][1]
        stranded = []
        for pin in interior.values():
            self.assertEqual(pin["layer"], "34/0", pin["name"])
            self.assertEqual(pin["reached_from"], "south", pin["name"])
            if pin["clear_column_um"] is None:
                stranded.append(f"{pin['name']}@{pin['cell']}")
                continue
            left, _bottom, right, top = pin["trunk_um"]
            self.assertLessEqual(left, pin["clear_column_um"], pin["name"])
            self.assertGreaterEqual(right, pin["clear_column_um"], pin["name"])
            expected = round(pin["label_um"][1] + STRAP_HALF_UM - bottom, 3)
            self.assertEqual(pin["metal2_length_um"], expected, pin["name"])
            self.assertEqual(pin["label_um"][1], round((_bottom + top) / 2, 3))
        self.assertEqual(stranded, [], f"interior pins with no clear south column: {stranded}")

    def test_added_metal_is_inside_the_outline_so_the_area_row_does_not_move(self):
        # Every pad is flush with the boundary, so #1382 left the area tally
        # where it found it; issue #838's SAB overhang moved it to the comparator's new
        # width (117,414.034 -> 117,465.6 um^2, 671.705 -> 672.0 um); issue #1419's
        # MiM landing tab then grew the height (117,465.6 -> 141,429.12 um^2, 174.8 ->
        # 210.46 um).
        areas = json.loads((ADC_TOP / "area.json").read_text(encoding="utf-8"))
        self.assertEqual(areas["areas_um2"]["block_total"], 141429.12)
        self.assertEqual(areas["dimensions_um"]["block"], [672.0, 210.46])
        self.assertEqual(self.manifest["cell"], "ADC_BLOCK")
        added = self.manifest["added_metal_um2"]
        self.assertGreater(added["Metal1"], 0.0)
        self.assertGreater(added["Metal2"], 0.0)


@unittest.skipIf(kdb is None, "needs the pip klayout package")
class PinsAgainstTheGds(unittest.TestCase):
    """The manifest against `adc_block.gds`."""

    @classmethod
    def setUpClass(cls):
        cls.manifest = _load_manifest()
        cls.layout = kdb.Layout()
        cls.layout.read(str(GDS))
        cls.top = cls.layout.top_cell()
        cls.dbu = cls.layout.dbu
        cls.gen = load_module("edge_pins_gen_adc_top", ADC_TOP / "gen_adc_top.py")

    def _region(self, spec: str) -> kdb.Region:
        layer, datatype = map(int, spec.split("/"))
        index = self.layout.find_layer(layer, datatype)
        if index is None:
            return kdb.Region()
        return kdb.Region(self.top.begin_shapes_rec(index)).merged()

    def _texts(self, spec: str) -> dict[tuple[str, str], list[tuple[float, float]]]:
        layer, datatype = map(int, spec.split("/"))
        index = self.layout.find_layer(layer, datatype)
        found: dict[tuple[str, str], list[tuple[float, float]]] = {}
        if index is None:
            return found
        it = self.top.begin_shapes_rec(index)
        while not it.at_end():
            shape = it.shape()
            if shape.is_text():
                text = shape.text.transformed(it.trans())
                found.setdefault((it.cell().name, text.string), []).append(
                    (round(text.x * self.dbu, 3), round(text.y * self.dbu, 3))
                )
            it.next()
        return found

    def _box(self, rect: list[float]) -> kdb.Box:
        return kdb.Box(*(round(v / self.dbu) for v in rect))

    def _contains_fully(self, region: kdb.Region, box: kdb.Box) -> bool:
        return (region & kdb.Region(box)).area() == box.area()

    def test_outline_matches_the_cell_bounding_box(self):
        box = self.top.bbox()
        self.assertEqual(
            self.manifest["outline_um"],
            [round(v * self.dbu, 3) for v in (box.left, box.bottom, box.right, box.top)],
        )

    def test_every_edge_pin_is_a_named_metal2_pad_chained_to_its_trunk(self):
        metal1 = self._region("34/0")
        metal2 = self._region("36/0")
        via1 = self._region("35/0")
        labels = self._texts("36/10")
        outline = self.top.bbox()
        for pin in (p for p in self.manifest["pins"] if p["edge"] != "interior"):
            name = pin["name"]
            with self.subTest(pin=name):
                pad = self._box(pin["pad_um"])
                # A full rectangle, flush with its boundary.
                self.assertTrue(self._contains_fully(metal2, pad), "pad is not solid Metal2")
                if pin["edge"] == "west":
                    self.assertEqual(pad.left, outline.left)
                else:
                    self.assertEqual(pad.bottom, outline.bottom)
                # Named once, on the pad, on the Metal2 label purpose.
                lx, ly = pin["label_um"]
                self.assertEqual(labels.get((self.top.name, name), []), [(lx, ly)])
                self.assertTrue(pad.contains(kdb.Point(round(lx / self.dbu), round(ly / self.dbu))))
                # One Via1, inside Metal1 and inside the pad's own Metal2 polygon.
                vx, vy = (round(v / self.dbu) for v in pin["via_um"])
                cut = kdb.Box(vx - 130, vy - 130, vx + 130, vy + 130)
                self.assertTrue(self._contains_fully(via1, cut), "no Via1 at via_um")
                self.assertTrue(self._contains_fully(metal1, cut), "Via1 not on Metal1")
                self.assertTrue(self._contains_fully(metal2, cut), "Via1 not on Metal2")
                pad_polygon = metal2.interacting(kdb.Region(pad))
                self.assertTrue(self._contains_fully(pad_polygon, cut), "pad and Via1 are on different Metal2")
                # West pins say which Metal1 bar continues their trunk: it is
                # real Metal1 and it carries the cut.
                bar = pin.get("trunk_continuation_um")
                if bar is not None:
                    self.assertTrue(self._contains_fully(metal1, self._box(bar)))
                    self.assertTrue(self._box(bar).contains(cut.p1) and self._box(bar).contains(cut.p2))

    def test_moved_nets_are_no_longer_labelled_inside_the_block(self):
        metal1_labels = self._texts("34/10")
        for name in WEST + SOUTH:
            where = [key[0] for key in metal1_labels if key[1] == name]
            if name == "vcm":
                # `vcm` keeps its label on the top-plate switch cell; what
                # moved is the decode banks' two.
                self.assertEqual(where, ["ADC_TOP_SW"])
            else:
                self.assertEqual(where, [], name)
        banks = [c.name for c in self.layout.each_cell() if "DECODE_BANK" in c.name]
        for cell in banks:
            self.assertEqual(
                [key for key in metal1_labels if key[0] == cell and key[1] in WEST], []
            )

    def test_pinp_and_pinn_routes_are_equal_shapes_under_the_pitch(self):
        west = _pins(self.manifest, "west")
        dy = round(self.manifest["input_route_symmetry"]["dy_um"] / self.dbu)
        metal1 = self._region("34/0")
        metal2 = self._region("36/0")
        # The Metal1 polygon under each input's Via1 -- trunk and continuation.
        trunks = {}
        for name in ("pinp", "pinn"):
            vx, vy = (round(v / self.dbu) for v in west[name]["via_um"])
            probe = kdb.Region(kdb.Box(vx, vy, vx + 1, vy + 1))
            trunks[name] = metal1.interacting(probe)
        self.assertEqual(trunks["pinp"].count(), 1)
        self.assertEqual(trunks["pinn"].count(), 1)
        self.assertTrue(
            _translated(trunks["pinp"], dy, trunks["pinn"]),
            "the pinp and pinn trunks are not the same shape one bank pitch apart",
        )
        routes = {}
        for name in ("pinp", "pinn"):
            routes[name] = metal2.interacting(kdb.Region(self._box(west[name]["pad_um"])))
        self.assertEqual(routes["pinp"].count(), 1)
        self.assertEqual(routes["pinn"].count(), 1)
        self.assertTrue(
            _translated(routes["pinp"], dy, routes["pinn"]),
            "the pinp and pinn Metal2 routes are not the same shape one bank pitch apart",
        )

    def test_every_interior_reach_column_is_clear_of_metal2(self):
        metal1 = self._region("34/0")
        metal2 = self._region("36/0")
        labels = self._texts("34/10")
        south = self.top.bbox().bottom
        half = round(STRAP_HALF_UM / self.dbu)
        clearance = self.gen.geo.PIN_METAL2_CLEARANCE
        for pin in _pins(self.manifest, "interior").values():
            with self.subTest(pin=f"{pin['name']}@{pin['cell']}"):
                lx, ly = pin["label_um"]
                self.assertIn((pin["cell"], pin["name"]), labels)
                self.assertIn((lx, ly), labels[(pin["cell"], pin["name"])])
                if pin["clear_column_um"] is None:
                    self.skipTest("manifest records no clear column")
                x = round(pin["clear_column_um"] / self.dbu)
                y = round(ly / self.dbu)
                strap = kdb.Box(x - half, south, x + half, y + half)
                grown = kdb.Region(strap.enlarged(clearance, clearance))
                self.assertTrue(
                    (metal2 & grown).is_empty(),
                    f"{pin['name']}: drawn Metal2 inside the recorded clear column",
                )
                cut = kdb.Box(x - 130, y - 130, x + 130, y + 130)
                self.assertTrue(self._contains_fully(metal1, cut), "Via1 would miss its trunk")

if __name__ == "__main__":
    unittest.main()
