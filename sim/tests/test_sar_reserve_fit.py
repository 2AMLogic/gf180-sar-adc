"""`layout/adc-top/sar_reserve_fit.py` -- issue #1349's SAR-reserve fit calculation.

    python3 -m unittest discover -s sim/tests -v

The DEF census, the Liberty parser, the tap model and the landmark arithmetic
are pure Python and run everywhere against the committed routed DEF. The
parts that need the real `klayout.db` (the generator rebuild) or the PDK's
Liberty are skipped when either is absent, the way `test_notched_guard_ring.py`
skips: the stage-1 CI job installs neither, the nightly `klt-layout` job has
KLayout.
"""

from __future__ import annotations

import contextlib
import io
import json
import math
import re
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

from _loadmod import load_module, stub_klayout

try:
    import klayout.db as kdb
except ImportError:  # pragma: no cover
    kdb = None
else:
    if not all(hasattr(kdb, n) for n in ("Box", "Region")):  # pragma: no cover
        kdb = None

REPO = Path(__file__).resolve().parents[2]
stub_klayout()
fit = load_module("sar_reserve_fit", REPO / "layout" / "adc-top" / "sar_reserve_fit.py")

DEF = REPO / "layout" / "adc-top" / "sar_ctrl" / "sar_ctrl.def"
AREA_JSON = REPO / "layout" / "adc-top" / "area.json"

#: The shipped build's landmarks, as `Generator.landmarks` measured them on
#: `main` at 648b215f and as economy record 20261221-... cites them. The
#: KLayout-gated class below asserts the live generator still returns these.
#: RE-PINNED at issue #838: the comparator-side ring grew 0.88 um wider for its load
#: resistors' SB.10 SAB overhang, so the analog ring's east side moved 0.88 um
#: (core_right, notch_w, analog_right, full_ring_w), the reserve-width rule
#: `full_ring_w // 3` took the shipped reserve 199.985 -> 200.28 um, and the
#: block is 672.0 x 174.8 um (117,465.6 um^2, reserve 8,691.824 um^2). The
#: 648b215f economy record's figures are the pre-#838 ones.
#: RE-PINNED at issue #1419: the MiM bottom-plate landing tab and its routing
#: channel grew the CDAC row pitch 6.4 -> 8.6 um, so the block is 35.66 um
#: taller -- core_top 159.02 -> 194.68, block_top 160.58 -> 196.24, 672.0 x
#: 210.46 um (141,429.12 um^2). Width, notch, reserve and ring are unchanged.
SHIPPED = dict(
    core_top=194.68,
    core_right=590.14,
    notch_left=439.30,
    notch_bottom=89.22,
    notch_w=150.84,
    digital_left=460.70,
    block_left=-9.46,
    block_bottom=-14.22,
    block_top=196.24,
    analog_right=591.70,
    ring_w=1.4,
    clearance=1.5,
    gap=20.0,
    right_margin=0.16,
    floor_w=200.28,
    shipped_w=200.28,
    shipped_h=40.0,
    shipped_block_w=672.0,
    shipped_block_h=210.46,
    shipped_block_area_um2=141429.12,
    shipped_sar_logic_reserved_um2=8691.824,
    full_ring_w=600.84,
)

#: The routed macro's census, read from the DEF against the PDK Liberty
#: (`filltie` and `endcap` are two sites each). Pinned here so the model's
#: arithmetic is tested without the PDK; the PDK-gated class re-derives them.
LOGICAL_UM2 = 5479.2192
CELL_UM2 = 4.3904
#: (logical + 78 taps + 20 endcaps) / (10 rows x 357 sites x 0.56 x 3.92),
#: exact; the P&R response rounds it to `utilization_pct` 75.4062.
DEMONSTRATED = (LOGICAL_UM2 + 98 * CELL_UM2) / (10 * 357 * 0.56 * 3.92)


#: Width in sites -> count of the 192 logical cells, from the Liberty areas
#: over the 0.56 x 3.92 um site; the PDK-gated class re-derives it.
WIDTHS = ((4, 25), (6, 37), (7, 1), (8, 58), (10, 1), (13, 10), (14, 5), (18, 9), (26, 1), (29, 45))


def shipped_model() -> fit.MacroModel:
    return fit.MacroModel(
        site_w_um=0.56,
        row_h_um=3.92,
        logical_um2=LOGICAL_UM2,
        tap_um2=CELL_UM2,
        endcap_um2=CELL_UM2,
        tap_pitch_sites=26,
        shipped_utilization=DEMONSTRATED,
        logical_instances=192,
        logical_widths=WIDTHS,
    )


def shipped_landmarks() -> fit.AnalogLandmarks:
    return fit.AnalogLandmarks(floor_rule="pinned", **SHIPPED)


class DefCensus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.census = fit.parse_def(DEF.read_text())

    def test_die_rows_and_site_grid(self):
        c = self.census
        self.assertAlmostEqual(c.die_w_um, 200.28)
        self.assertAlmostEqual(c.die_h_um, 40.0)
        self.assertEqual(c.site_name, "GF018hv5v_mcu_sc7")
        self.assertAlmostEqual(c.site_w_um, 0.56)
        self.assertAlmostEqual(c.row_h_um, 3.92)
        self.assertEqual((c.n_rows, c.sites_per_row), (10, 357))
        self.assertAlmostEqual(c.row_area_um2, 7836.864)

    def test_component_census(self):
        c = self.census
        self.assertEqual(c.n_components, 509)
        p = fit.LIB_PREFIX
        self.assertEqual(c.masters[p + "filltie"], 78)
        self.assertEqual(c.masters[p + "endcap"], 20)
        self.assertEqual(c.masters[p + "dffq_1"], 45)
        self.assertEqual(sum(n for m, n in c.masters.items() if m.startswith(p + "fill_")), 219)
        logical = sum(n for m, n in c.masters.items()
                      if not (m.endswith(("filltie", "endcap")) or m.startswith(p + "fill_")))
        self.assertEqual(logical, 192)
        self.assertEqual(sum(c.masters.values()), 509)

    def test_taps_are_the_tapcell_pattern_at_26_sites(self):
        c = self.census
        self.assertEqual((c.n_taps, c.n_endcaps), (78, 20))
        self.assertEqual(len(c.tap_rows), 10)
        ys = sorted(c.tap_rows)
        self.assertEqual(ys, [7840 * i / 2000 for i in range(10)])  # DEF y / dbu
        for y in (ys[0], ys[-1]):
            self.assertEqual(len(c.tap_rows[y]), 13)
            self.assertAlmostEqual(c.tap_rows[y][0], 14.56)
            self.assertAlmostEqual(c.tap_rows[y][-1], 189.28)
        interior = [len(c.tap_rows[y]) for y in ys[1:-1]]
        self.assertEqual(interior, [6, 7, 6, 7, 6, 7, 6, 7])
        self.assertAlmostEqual(c.tap_rows[ys[1]][0], 29.12)
        self.assertAlmostEqual(c.tap_rows[ys[2]][0], 14.56)
        for y, xs in c.endcap_rows.items():
            self.assertEqual(xs, [0.0, 198.8])

    def test_a_single_row_def_is_refused(self):
        with self.assertRaises(ValueError):
            fit.parse_def(
                "UNITS DISTANCE MICRONS 2000 ;\nDIEAREA ( 0 0 ) ( 1000 3920 ) ;\n"
                "ROW ROW_0 S 0 0 N DO 5 BY 1 STEP 200 0 ;\n"
            )


class LibertyParser(unittest.TestCase):
    def test_reads_area_per_cell_and_strips_the_prefix(self):
        text = """
        library (x) {
          cell (gf180mcu_fd_sc_mcu7t5v0__filltie) {
            area : 4.3904;
            pin (A) { timing () { cell_rise (x) { index_1 ("cell ( not_a_cell )"); } } }
          }
          cell (gf180mcu_fd_sc_mcu7t5v0__dffq_1) { area : 63.660800; }
          cell (other__nand2_1) { area : 1.0; }
          cell (noarea) { }
        }
        """
        areas = fit.parse_liberty_areas(text)
        self.assertEqual(areas, {"filltie": 4.3904, "dffq_1": 63.660800, "other__nand2_1": 1.0})


class MacroModel(unittest.TestCase):
    def test_tap_pattern_reproduces_the_shipped_def(self):
        m = shipped_model()
        self.assertEqual(m.tap_count(357, 10), 78)
        self.assertEqual(m.tap_count(357, 1), 13)
        self.assertEqual(m.tap_count(357, 2), 26)
        self.assertEqual(m.tap_count(357, 11), 78 + 6)
        self.assertEqual(m.tap_count(229, 12), 56)

    def test_shipped_die_is_the_shipped_utilization(self):
        f = shipped_model().evaluate(200.28, 40.0)
        self.assertEqual((f.n_rows, f.n_sites, f.tap_count, f.endcap_count), (10, 357, 78, 20))
        self.assertAlmostEqual(f.required_um2, 5909.4784)
        self.assertAlmostEqual(f.utilization, DEMONSTRATED, places=12)
        self.assertEqual(round(100 * f.utilization, 4), 75.4062)
        self.assertTrue(f.fits_hard and f.at_shipped_utilization)

    def test_the_records_110um_reserve_has_no_hard_fit(self):
        f = shipped_model().evaluate(110.0, 40.0)
        self.assertEqual((f.n_rows, f.n_sites), (10, 196))
        self.assertGreater(f.required_um2, f.row_area_um2)
        self.assertFalse(f.fits_hard)

    def test_twelve_rows_at_the_clamp_width_hold_only_40_flip_flops(self):
        m = shipped_model()
        f = m.evaluate(128.56, 47.04)
        self.assertEqual((f.n_rows, f.n_sites), (12, 229))
        self.assertAlmostEqual(100 * f.utilization, 96.65, places=2)
        # area alone would admit it; the legal free spans hold 40 of 45 dffq_1
        self.assertEqual((f.widest_slots, f.widest_needed), (40, 45))
        self.assertFalse(f.packs)
        self.assertFalse(f.fits_hard)
        self.assertFalse(f.at_shipped_utilization)

    def test_interior_row_spans_at_229_sites(self):
        spans = shipped_model().free_spans(229, 12)
        self.assertEqual([max(r) for r in (spans[0], spans[-1])], [24, 24])
        self.assertEqual(spans[1], [50, 50, 50, 50, 17])
        self.assertEqual(spans[2], [24, 50, 50, 50, 43])
        self.assertEqual(sum(s // 29 for r in spans for s in r), 40)

    def test_no_tap_overlaps_an_endcap_or_leaves_the_row(self):
        m = shipped_model()
        for n_sites in (209, 214, 229, 357):
            for row in m.tap_starts(n_sites, 12):
                for s in row:
                    self.assertGreaterEqual(s, m.endcap_sites)
                    self.assertLessEqual(s + m.tap_sites, n_sites - m.endcap_sites)
        # site 208 + 2 > 209 - 2: the tap the unfiltered pattern placed is dropped
        self.assertNotIn(208, m.tap_starts(209, 12)[0])

    def test_the_shipped_die_packs_its_flip_flops(self):
        f = shipped_model().evaluate(200.28, 40.0)
        self.assertTrue(f.packs)
        self.assertGreaterEqual(f.widest_slots, 45)

    def test_min_width_per_cap(self):
        m = shipped_model()
        self.assertEqual(m.min_width(10, 1.0).n_sites, 319)
        self.assertEqual(m.min_width(11, 1.0).n_sites, 290)
        self.assertEqual(m.min_width(12, 1.0).n_sites, 264)
        self.assertEqual(m.min_width(10, DEMONSTRATED).n_sites, 357)
        self.assertEqual(m.min_width(11, DEMONSTRATED).n_sites, 326)
        self.assertEqual(m.min_width(12, DEMONSTRATED).n_sites, 299)
        for n in (10, 11, 12):
            self.assertLessEqual(m.min_width(n, 1.0).utilization, 1.0)
            one_less = m.evaluate((m.min_width(n, 1.0).n_sites - 1) * 0.56, n * 3.92)
            self.assertFalse(one_less.fits_hard)

    def test_packing_needs_the_cells_to_fit_jointly(self):
        # Two 33-site rows leave spans [24, 3] each: every width class passes
        # its own count bound, but 50 sites of cells cannot use 48 sites.
        m = replace(shipped_model(), logical_um2=50 * CELL_UM2 / 2, logical_widths=((4, 2), (7, 2), (14, 2)))
        self.assertEqual(m.free_spans(33, 2), [[24, 3], [24, 3]])
        f = m.evaluate(18.48, 7.84)
        self.assertLessEqual(f.utilization, 1.0)
        self.assertEqual((f.status, f.fits_hard, f.packs), ("rejected", False, False))

    def test_a_failed_search_is_inconclusive_not_a_rejection(self):
        # Spans [10] and [10]: 4+3+3 twice fits, but best-fit puts both 4s
        # in one span and then strands a 3.
        m = replace(shipped_model(), logical_um2=20 * CELL_UM2 / 2, logical_widths=((3, 4), (4, 2)),
                    tap_pitch_sites=1000)
        self.assertIsNone(m.place(14, 2))
        f = m.evaluate(14 * 0.56, 7.84)
        self.assertEqual((f.status, f.fits_hard, f.packs), ("inconclusive", False, True))
        m.check_placement(14, 2, [(r, s, w) for r in (0, 1) for s, w in ((2, 4), (6, 3), (9, 3))])

    def test_the_best_reserve_has_a_checked_placement_of_all_192_cells(self):
        m = shipped_model()
        for n_sites, n_rows in ((264, 12), (290, 11), (319, 10), (357, 10)):
            placed = m.place(n_sites, n_rows)
            self.assertEqual(len(placed), 192)
            m.check_placement(n_sites, n_rows, placed)

    def test_check_placement_refuses_illegal_assignments(self):
        m = shipped_model()
        placed = m.place(264, 12)
        row, _, width = placed[0]
        for bad in (placed[1:],                                 # a cell missing
                    [(row, 0, width), *placed[1:]],             # over the endcap
                    [(row, 264 - 3, width), *placed[1:]],       # past the row
                    [(12, 2, width), *placed[1:]],              # no such row
                    [placed[1], *placed[1:]]):                  # overlap
            with self.assertRaises(ValueError):
                m.check_placement(264, 12, bad)

    def test_every_narrower_reserve_than_the_minima_is_proved_out(self):
        m = shipped_model()
        for n in (10, 11, 12):
            for cap in (1.0, DEMONSTRATED):
                self.assertEqual(m.inconclusive_below(m.min_width(n, cap), cap), [])

    def test_from_census_rejects_a_tap_pattern_it_cannot_reproduce(self):
        census = fit.parse_def(DEF.read_text())
        areas = {m.split(fit.LIB_PREFIX)[1]: CELL_UM2 for m in census.masters}
        areas["dffq_1"] = 63.6608
        model = fit.MacroModel.from_census(census, areas)
        self.assertEqual(model.tap_pitch_sites, 26)
        # Five taps on an edge row is not `tapcell -distance 15`'s pattern.
        broken = fit.DefCensus(**{**census.__dict__, "tap_rows": {
            y: (xs[:5] if len(xs) == 13 else xs) for y, xs in census.tap_rows.items()
        }})
        with self.assertRaises(ValueError):
            fit.MacroModel.from_census(broken, areas)

    def test_from_census_needs_every_master_in_the_liberty(self):
        census = fit.parse_def(DEF.read_text())
        with self.assertRaises(KeyError):
            fit.MacroModel.from_census(census, {})


class Landmarks(unittest.TestCase):
    def test_shipped_block_is_reproduced(self):
        lm = shipped_landmarks()
        self.assertAlmostEqual(lm.shipped_block_w, 672.0)
        self.assertAlmostEqual(lm.shipped_block_h, 210.46)
        self.assertAlmostEqual(lm.block_area_um2(200.28), 141429.12)
        for want, got in zip(lm.block_bbox(200.28), (-9.46, -14.22, 662.54, 196.24)):
            self.assertAlmostEqual(want, got, places=9)

    def test_width_tracks_the_reserve_only_down_to_the_clamp(self):
        lm = shipped_landmarks()
        self.assertAlmostEqual(lm.clamp_w, 129.44)
        self.assertAlmostEqual(lm.block_area_um2(129.44), 126520.1336)
        self.assertAlmostEqual(lm.block_area_um2(128.56), 126520.1336)
        self.assertAlmostEqual(lm.block_area_um2(110.0), 126520.1336)
        self.assertAlmostEqual(lm.block_area_um2(1.0), 126520.1336)
        self.assertEqual(lm.block_bbox(110.0)[2], 591.70)
        self.assertAlmostEqual(lm.analog_block_w, 601.16)
        self.assertGreater(lm.block_area_um2(129.44), 100_000.0)

    def test_reserve_height_never_moves_the_block(self):
        # The reserve sits in the notch flush with the ring's top, so the
        # block's bottom and top are the analog ring's for every width; the
        # height enters only through the notch-floor rule, tested above.
        lm = shipped_landmarks()
        for w in (1.0, 110.0, 129.44, 199.985, 200.28):
            left, bottom, right, top = lm.block_bbox(w)
            self.assertEqual((left, bottom, top), (lm.block_left, lm.block_bottom, lm.block_top))
        self.assertAlmostEqual(lm.block_top - lm.block_bottom, lm.shipped_block_h)

    def test_notch_floor_rule(self):
        lm = shipped_landmarks()
        self.assertAlmostEqual(lm.max_h, 84.06)  # 48.4 + #1419's 35.66 um
        self.assertAlmostEqual(lm.floor_clear(40.0), 64.06)  # 28.4 + 35.66
        self.assertAlmostEqual(lm.floor_clear(47.04), 57.02)  # 21.36 + 35.66
        self.assertAlmostEqual(lm.floor_clear(84.06), 20.0)
        self.assertLess(lm.floor_clear(84.065), 20.0)
        self.assertEqual(math.floor(lm.max_h / 3.92 + 1e-9), 21)  # was 12

    def test_width_floor_and_wall_isolation(self):
        lm = shipped_landmarks()
        self.assertAlmostEqual(lm.wall_clear, 20.0)
        self.assertTrue(lm.below_floor(199.98))
        self.assertTrue(lm.below_floor(129.44))
        # The routed macro's 199.985 um die (issue #838 moved the floor past it).
        self.assertTrue(lm.below_floor(199.985))
        self.assertFalse(lm.below_floor(200.28))
        self.assertFalse(lm.below_floor(200.29))


@unittest.skipIf(kdb is None, "needs the real klayout package (klt's interpreter)")
class GeneratorRebuild(unittest.TestCase):
    """The live generator: the pinned landmarks and a few rebuilt candidates."""

    @classmethod
    def setUpClass(cls):
        cls.gen = fit.Generator()
        cls.lm = cls.gen.landmarks()

    def test_generator_reserve_constants_are_the_shipped_ones(self):
        g = self.gen.g
        self.assertEqual((g.SAR_RESERVED_W, g.SAR_RESERVED_H, g.SAR_RESERVED_W_RING_DIVISOR),
                         (120000, 40000, 3))
        self.assertEqual((g.GUARD_RING_W, g.GUARD_CLEARANCE, g.ANALOG_DIGITAL_GAP), (1400, 1500, 20000))

    def test_live_landmarks_are_the_pinned_ones(self):
        for key, value in SHIPPED.items():
            with self.subTest(key):
                self.assertAlmostEqual(getattr(self.lm, key), value, places=9)

    def test_shipped_build_reproduces_area_json(self):
        built = self.gen.build()
        self.assertAlmostEqual(built["block_area_um2"], 141429.12)
        self.assertAlmostEqual(built["sar_logic_reserved_um2"], 8691.824)
        self.assertAlmostEqual(built["block_bbox_um"][2] - built["block_bbox_um"][0], 672.0)
        self.assertAlmostEqual(built["floor_clear_um"], 64.06)  # 28.4 + #1419's 35.66 um

    def test_rebuilt_candidates_match_the_analytic_model(self):
        for w, h in ((200.28, 40.0), (199.985, 40.0), (140.0, 40.0), (129.44, 47.04), (110.0, 40.0)):
            with self.subTest((w, h)):
                built = self.gen.build(w, h)
                for want, got in zip(self.lm.block_bbox(w), built["block_bbox_um"]):
                    self.assertAlmostEqual(want, got, places=9)
                self.assertAlmostEqual(built["block_area_um2"], self.lm.block_area_um2(w))
                self.assertAlmostEqual(built["floor_clear_um"], self.lm.floor_clear(h))
        self.assertAlmostEqual(self.gen.build(129.44, 47.04)["block_area_um2"], 126520.1336)

    def test_notch_floor_check_refuses_a_taller_reserve_and_restores_the_module(self):
        g = self.gen.g
        with self.assertRaises(RuntimeError) as ctx:
            self.gen.build(199.985, 84.065)
        self.assertIn("does not fit the notch", str(ctx.exception))
        self.assertEqual((g.SAR_RESERVED_W, g.SAR_RESERVED_H, g.SAR_RESERVED_W_RING_DIVISOR),
                         (120000, 40000, 3))
        self.assertAlmostEqual(self.gen.build()["block_area_um2"], 141429.12)


class _PinnedGenerator:
    """Stands in for `fit.Generator`: the pinned landmarks, no geometry."""

    def landmarks(self):
        return shipped_landmarks()

    def build(self, w_um=None, h_um=None):
        lm = shipped_landmarks()
        w = lm.shipped_w if w_um is None else w_um
        h = lm.shipped_h if h_um is None else h_um
        if h > lm.max_h + 1e-9:
            raise RuntimeError("SAR reserve does not fit the notch")
        return {
            "block_area_um2": lm.block_area_um2(w),
            "block_bbox_um": list(lm.block_bbox(w)),
            "digital_box_um": [lm.digital_left, lm.core_top - h, lm.digital_left + w, lm.core_top],
            "sar_logic_reserved_um2": lm.shipped_sar_logic_reserved_um2,
            "floor_clear_um": lm.floor_clear(h),
        }


#: Master -> width in sites, for the Liberty the report test writes.
MASTER_SITES = dict(
    and2_1=8, aoi21_1=8, buf_4=14, clkinv_1=4, clkinv_2=6, dffq_1=29, endcap=2, fill_1=1, fill_2=2, fill_16=16,
    fill_4=4, fill_8=8, filltie=2,
    inv_3=8, mux2_1=13, buf_1=6, clkinv_4=10, nor2_4=18, or4_4=26, nand3_1=7, nor2_1=6, nor3_1=8, or2_1=8, or4_1=12,
)


class Report(unittest.TestCase):
    """`main()` end to end, with the generator and the stream pinned."""

    def test_an_inconclusive_narrower_width_is_reported(self):
        # Make the placement search give up at the area minimum (264 sites on
        # 12 rows), as best-fit packing can: the report must call that width
        # inconclusive and name the next one as verified. No substitution on
        # the shipped census produces such a failure by itself.
        real_place = fit.MacroModel.place

        def place(model, n_sites, n_rows):
            return None if (n_sites, n_rows) == (264, 12) else real_place(model, n_sites, n_rows)

        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "cells.lib").write_text("".join(
                f"cell ({fit.LIB_PREFIX}{name}) {{ area : {sites * CELL_UM2 / 2:.4f}; }}\n"
                for name, sites in MASTER_SITES.items()
            ))
            argv = ["sar_reserve_fit.py", "--def", str(DEF), "--pnr-response", str(fit.PNR_RESPONSE),
                    "--liberty", str(tmp / "cells.lib"), "--json", str(tmp / "report.json")]
            area = json.loads(AREA_JSON.read_text())
            w, h = area["dimensions_um"]["block"]
            out = io.StringIO()
            with mock.patch.object(sys, "argv", argv), \
                    mock.patch.object(fit.MacroModel, "place", place), \
                    mock.patch.object(fit, "Generator", _PinnedGenerator), \
                    mock.patch.object(fit, "measure_stream_bbox", return_value=(0.0, 0.0, w, h)), \
                    mock.patch.object(fit, "toolchain_provenance", return_value={}), \
                    contextlib.redirect_stdout(out):
                self.assertEqual(fit.main(), 0)
            report = json.loads((tmp / "report.json").read_text())

        self.assertTrue(report["part_b"]["cross_check_ok"])
        row = next(r for r in report["part_d"]["minima"] if r["note"] == "12 rows, cap 100 %")
        self.assertEqual(row["inconclusive_narrower_sites"], [264])
        self.assertEqual((row["fit"]["n_sites"], row["fit"]["status"]), (265, "placed"))
        self.assertRegex(out.getvalue(), re.escape(
            "12 rows, cap 100 %: inconclusive at [264] sites (narrowest verified placement: 265 sites)"))


def _pdk_liberty():
    try:
        return fit.resolve_liberty(None)[0]
    except Exception:  # noqa: BLE001 - no PDK on this machine
        return None


#: The PDK's Liberty, or `None` when no PDK is installed (the end-to-end
#: census is pure Python and needs the Liberty, not KLayout).
LIBERTY = _pdk_liberty()


@unittest.skipIf(LIBERTY is None or not LIBERTY.is_file(), "needs the PDK's mcu7t5v0 Liberty")
class EndToEnd(unittest.TestCase):
    """The DEF census against the real Liberty, and the candidate arithmetic."""

    @classmethod
    def setUpClass(cls):
        cls.census = fit.parse_def(DEF.read_text())
        cls.areas = fit.parse_liberty_areas(LIBERTY.read_text())
        cls.model = fit.MacroModel.from_census(cls.census, cls.areas)
        cls.area = json.loads(AREA_JSON.read_text())

    def test_census_against_the_liberty(self):
        m = self.model
        self.assertEqual(m.logical_instances, 192)
        self.assertAlmostEqual(m.logical_um2, LOGICAL_UM2)
        self.assertAlmostEqual(m.tap_um2, CELL_UM2)
        self.assertAlmostEqual(m.endcap_um2, CELL_UM2)
        self.assertAlmostEqual(m.shipped_utilization, DEMONSTRATED, places=12)
        self.assertEqual(round(100 * m.shipped_utilization, 4), 75.4062)
        self.assertAlmostEqual(self.areas["dffq_1"], 63.6608)

    def test_the_row_is_not_reachable_by_any_reserve(self):
        m, lm = self.model, shipped_landmarks()
        self.assertAlmostEqual(lm.block_area_um2(lm.clamp_w), 126520.1336)
        self.assertGreater(lm.analog_block_w * lm.shipped_block_h, fit.BUDGET_UM2)
        self.assertEqual(m.min_width(12, 1.0).n_sites, 264)
        self.assertFalse(m.evaluate(lm.clamp_w, 12 * 3.92).fits_hard)
        self.assertTrue(m.evaluate(264 * 0.56, 12 * 3.92).fits_hard)


if __name__ == "__main__":
    unittest.main()
