#!/usr/bin/env python3
"""`geometry.find_stitch_column` searches with the checked clearance
constant (issue #1515).

    python3 -m unittest discover -s sim/tests -p 'test_stitch_column_clearance.py' -v

Skipped when the pip `klayout` package is absent or is not the real one
(no `Box`/`Region`; it needs real regions).

`place._subtie_riser_column` reserves a stitch column's gap from
`geometry.RISER_W` and `geometry.SUBTIE_RISER_COLUMN_CLEAR`, and
`find_stitch_column` then vets that column against the drawn `Comp` and
`Poly2`. The search used to carry its own 300 nm default, so an edit to the
constant moved the reservation and not the check, and the import-time
assertion against `poly2.space.1` covered a number the search did not
read. Pinned here:

* a `RISER_W`-wide corridor exactly `SUBTIE_RISER_COLUMN_CLEAR` from a
  drawn shape is accepted and one a grid step closer is refused, on either
  layer, beside the corridor and past its end;
* the search follows the constant when the constant changes;
* the first clear candidate wins, and `None` comes back when none is.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

try:
    import klayout.db as kdb
except ImportError:  # pragma: no cover
    kdb = None
else:
    # A `klayout.db` that imports but lacks the real geometry API (a stub or a
    # different package under the same name) must skip, not error in setUpClass.
    if not all(hasattr(kdb, n) for n in ("Layout", "Box", "Region")):  # pragma: no cover
        kdb = None

REPO = Path(__file__).resolve().parents[2]
LIB = REPO / "layout" / "adc-top" / "lib"

#: The candidate column and the corridor's Y extent (nm), clear of the origin
#: so a sign slip in the probe cannot hide behind a zero.
X, Y_LO, Y_HI = 10_000, 2_000, 7_000


def _load_geometry():
    """Import `lib.geometry` as the generators do: through the package path."""
    if str(LIB.parent) not in sys.path:
        sys.path.insert(0, str(LIB.parent))
    from lib import geometry  # noqa: PLC0415

    return geometry


@unittest.skipIf(kdb is None, "needs the pip klayout package")
class FindStitchColumn(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.geo = _load_geometry()

    def _find(self, layer, obstacle, candidates=(X,)):
        """`find_stitch_column` over `candidates` in a cell whose only shape
        is `obstacle` on `layer`."""
        layout, layers = self.geo.make_layout()
        cell = layout.create_cell("T")
        cell.shapes(layers[layer]).insert(obstacle)
        return self.geo.find_stitch_column(cell, layers, list(candidates), Y_LO, Y_HI)

    def _beside(self, gap, x=X):
        """A shape `gap` nm right of the corridor a column at `x` would draw."""
        left = x + self.geo.RISER_W // 2 + gap
        return kdb.Box(left, Y_LO, left + 500, Y_HI)

    def _above(self, gap):
        """A shape `gap` nm past the corridor's top end, in its own column."""
        return kdb.Box(X - 200, Y_HI + gap, X + 200, Y_HI + gap + 500)

    def test_accepts_exactly_the_constant_and_refuses_a_grid_step_less(self):
        geo = self.geo
        clear = geo.SUBTIE_RISER_COLUMN_CLEAR
        for layer in (geo.L_POLY2, geo.L_COMP):
            for shape in (self._beside, self._above):
                with self.subTest(layer=layer, shape=shape.__name__):
                    self.assertEqual(self._find(layer, shape(clear)), X)
                    self.assertIsNone(self._find(layer, shape(clear - geo.GRID_NM)))

    def test_follows_the_constant(self):
        geo = self.geo
        wider = geo.SUBTIE_RISER_COLUMN_CLEAR + 500
        # Clear at today's value (the test above), refused once the constant
        # asks for more: the search reads the constant, not a copy of it.
        with mock.patch.object(geo, "SUBTIE_RISER_COLUMN_CLEAR", wider):
            self.assertIsNone(self._find(geo.L_POLY2, self._beside(wider - geo.GRID_NM)))
            self.assertEqual(self._find(geo.L_POLY2, self._beside(wider)), X)

    def test_other_layers_do_not_block_a_column(self):
        # Metal1 straight through the corridor: a different layer, and no
        # connection without a Contact.
        self.assertEqual(self._find(self.geo.L_METAL1, self._beside(-400)), X)

    def test_returns_the_first_clear_candidate(self):
        geo = self.geo
        blocked = self._beside(geo.SUBTIE_RISER_COLUMN_CLEAR - geo.GRID_NM)
        # The obstacle sits just right of X's corridor; 5 um either side is
        # clear of it, and the nearer-listed of the two is the one returned.
        self.assertEqual(
            self._find(geo.L_POLY2, blocked, (X, X - 5_000, X + 5_000)), X - 5_000
        )
        self.assertIsNone(self._find(geo.L_POLY2, blocked, (X,)))
        self.assertIsNone(self._find(geo.L_POLY2, blocked, ()))


if __name__ == "__main__":
    unittest.main()
