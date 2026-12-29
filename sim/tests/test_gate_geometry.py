"""MOSFET gate end cap and head-to-COMP space in `lib/geometry.py` (#1402).

The curated `klt drc` deck reports neither rule (`PL.4`, `PL.5a/b`), so
`assert_gate_geometry()` is what guards them.

    python3 -m unittest discover -s sim/tests -v

Skipped when the pip `klayout` package is absent or is not the real one.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from _loadmod import load_module

try:
    import klayout.db as kdb
except ImportError:  # pragma: no cover
    kdb = None
else:
    if not all(hasattr(kdb, n) for n in ("Box", "Region")):  # pragma: no cover
        kdb = None

LIB = Path(__file__).resolve().parents[2] / "layout" / "adc-top" / "lib"


@unittest.skipIf(kdb is None, "needs the pip klayout package")
class GateGeometry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(LIB.parent))
        cls.geo = load_module("layout_geometry_gate", LIB / "geometry.py")

    def _draw(self, **constants):
        layout, layers = self.geo.make_layout()
        cell = layout.create_cell("T")
        with patch.multiple(self.geo, GATE_HEAD_H=self.geo.GATE_HEAD_H, **constants):
            for l in (280, 2000):
                self.geo.draw_mosfet(cell, layers, l * 20, 0, 1000, l, False)
        return layout

    def test_drawn_mosfet_passes(self):
        self.geo.assert_gate_geometry(self._draw())

    def test_flush_top_edge_is_reported(self):
        with self.assertRaisesRegex(AssertionError, "PL.4"):
            self.geo.assert_gate_geometry(self._draw(GATE_END_CAP=0))

    def test_short_end_cap_is_reported(self):
        with self.assertRaisesRegex(AssertionError, "PL.4"):
            self.geo.assert_gate_geometry(self._draw(GATE_END_CAP=215))

    def test_head_abutting_comp_is_reported(self):
        with self.assertRaisesRegex(AssertionError, "PL.5"):
            self.geo.assert_gate_geometry(self._draw(GATE_HEAD_GAP=0))

    def test_head_too_close_to_comp_is_reported(self):
        with self.assertRaisesRegex(AssertionError, "PL.5"):
            self.geo.assert_gate_geometry(self._draw(GATE_HEAD_GAP=95))

    def _with_corner_square(self, dx, dy):
        """A field Poly2 square off the upper-right COMP corner."""
        layout = self._draw()
        cell = layout.top_cell()
        comp = kdb.Region(
            cell.begin_shapes_rec(layout.find_layer(self.geo.L_COMP))
        ).merged()
        corner = max((p.bbox() for p in comp.each()), key=lambda b: b.right)
        x, y = corner.right + dx, corner.top + dy
        cell.shapes(layout.find_layer(self.geo.L_POLY2)).insert(
            kdb.Box(x, y, x + 500, y + 500)
        )
        return layout

    def test_legal_diagonal_space_passes(self):
        # 106.1 nm corner to corner, though each axis offset is only 75 nm.
        self.geo.assert_gate_geometry(self._with_corner_square(75, 75))

    def test_short_diagonal_space_is_reported(self):
        # 84.9 nm corner to corner.
        with self.assertRaisesRegex(AssertionError, "PL.5"):
            self.geo.assert_gate_geometry(self._with_corner_square(60, 60))

    def test_corner_touching_is_reported(self):
        with self.assertRaisesRegex(AssertionError, "PL.5"):
            self.geo.assert_gate_geometry(self._with_corner_square(0, 0))


if __name__ == "__main__":
    unittest.main()
