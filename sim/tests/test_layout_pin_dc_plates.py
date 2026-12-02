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
