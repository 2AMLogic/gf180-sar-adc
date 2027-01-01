"""Parse-only checks for the input T-gates in raw ADC_TOP extractions."""

import sys
import unittest
from pathlib import Path

PARASITICS = Path(__file__).resolve().parents[2] / "layout" / "adc-top" / "parasitics"
sys.path.insert(0, str(PARASITICS))

import remediate_extracted as R
from verify_layout_pin_dc import _rail_to_plates


class LayoutPinBottomPlates(unittest.TestCase):
    def test_nine_plates_per_input_before_and_after_terminal_legs(self):
        before_legs = (
            PARASITICS / "reports" / "20260806-140411-968d138" / "adc_top.para.spice"
        )
        for src in (before_legs, R._latest_report("ADC_TOP")):
            with self.subTest(report=src.parent.name):
                nl = R.parse(src.read_text(), "ADC_TOP")
                rails = _rail_to_plates(nl, R._collect_bottom_plates(nl))
                counts = {pin: len(rails.get(pin, set())) for pin in ("pinp", "pinn")}
                self.assertEqual(counts, {"pinp": 9, "pinn": 9})
                self.assertTrue(rails["pinp"].isdisjoint(rails["pinn"]))

    def test_no_plates(self):
        nl = R.parse(
            ".SUBCKT ADC_TOP pinp sel_in vss\n"
            "X1 pinp sel_in n1 vss nfet_03v3\n.ENDS ADC_TOP\n",
            "ADC_TOP",
        )
        self.assertEqual(_rail_to_plates(nl, R._collect_bottom_plates(nl)), {})

    def test_one_connection_walk_feeds_both_callers(self):
        nl = R.parse(
            ".SUBCKT ADC_TOP pinn pinp sel_in topn topp vdd vss\n"
            "X1 bp1__t0 sel_in pinp__t0 vss nfet_03v3\n"  # plate on the drain
            "X2 pinp__t1 sel_in bp1__t1 vdd pfet_03v3\n"  # plate on the source
            "X3 bp1__t2 sel_in bp2__t0 vss nfet_03v3\n"  # two plates: not a leg
            "X4 n1 sel_in n2 vss nfet_03v3\n"  # no plate
            "X5 vss sel_in bp2__t1 vss nfet_03v3\n"  # a supply leg
            "X6 bp2__t2 sel_in pinn__t0 vss nfet_03v3\n"
            f"X7 topp bp1__t3 {R.MIM_SUBCKT}\n"
            f"X8 topn bp2__t3 {R.MIM_SUBCKT}\n"
            ".ENDS ADC_TOP\n",
            "ADC_TOP",
        )
        plates = R._collect_bottom_plates(nl)
        self.assertEqual(plates, {"bp1", "bp2"})
        self.assertEqual(
            list(R._bottom_plate_connections(nl, plates)),
            [("pinp", "bp1"), ("pinp", "bp1"), ("vss", "bp2"), ("pinn", "bp2")],
        )
        # The raw-pin check keeps every leg source; remediation drops the supply.
        self.assertEqual(
            _rail_to_plates(nl, plates),
            {"pinp": {"bp1"}, "vss": {"bp2"}, "pinn": {"bp2"}},
        )
        self.assertEqual(R._find_input_rails(nl, plates), ["pinp", "pinn"])
