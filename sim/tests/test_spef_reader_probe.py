#!/usr/bin/env python3
"""`design/sar-logic/flow/spef_reader_probe.py`: the OpenSTA reader probe
issue #1028 hand-wrote, as a driver (issue #1305).

The oracle is the committed hand-written probe itself: its transcript
(`openroad_stdout`) and its Tcl. The driver's parsers must read out of that
transcript exactly what the author recorded by hand, and its script must be
the one that produced it, byte for byte -- otherwise the re-taken probe is
not the same measurement. No `openroad`, no PDK, no klt:

    python3 -m unittest discover -s sim/tests -t sim/tests -p test_spef_reader_probe.py
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

from _loadmod import load_module

REPO = Path(__file__).resolve().parents[2]
FLOW = REPO / "design" / "sar-logic" / "flow"
REPORTS = FLOW / "sar_ctrl" / "reports"

HAND = "20261126-070556-780bae77.mcu7t5v0.sar_ctrl.spef_reader_probe_tt"
HAND_JSON = REPORTS / f"{HAND}.json"
HAND_TCL = REPORTS / f"{HAND}.tcl"


def _probe():
    return load_module("spef_reader_probe", FLOW / "spef_reader_probe.py")


class ParsesTheHandWrittenTranscript(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hand = json.loads(HAND_JSON.read_text())
        cls.probe = _probe()
        cls.transcript = cls.hand["openroad_stdout"]

    def test_the_annotation_listing(self):
        got = self.probe.parse_annotation(self.transcript)
        self.assertEqual(got["unannotated_drivers"], self.hand["parasitic_annotation"]["unannotated_drivers"])
        self.assertEqual(got["partially_unannotated_drivers"],
                         self.hand["parasitic_annotation"]["partially_unannotated_drivers"])

    def test_every_probed_net_as_recorded_by_hand(self):
        nets = self.probe.parse_nets(self.transcript)
        self.assertEqual(sorted(nets), sorted(self.hand["report_net"]))
        self.assertEqual(len(nets), 11)
        for net, got in nets.items():
            with self.subTest(net=net):
                want = self.hand["report_net"][net]
                for field in ("pin_capacitance_ff", "wire_capacitance_ff", "total_capacitance_ff",
                              "driver", "driver_cell", "port"):
                    self.assertEqual(got[field], want[field], field)
                self.assertEqual(got["loads"][0]["pin"], want["load"]["pin"])
                self.assertEqual(got["loads"][0]["cell"], want["load"]["cell"])
                self.assertEqual(got["loads"][0]["pin_capacitance_ff"], want["load"]["pin_capacitance_ff"])

    def test_a_transcript_without_a_marker_raises(self):
        with self.assertRaises(self.probe.ProbeError):
            self.probe.parse_nets(self.transcript.replace(self.probe.BEGIN_NETS, ""))
        with self.assertRaises(self.probe.ProbeError):
            self.probe.parse_annotation(self.transcript.replace(self.probe.END_ANNOTATION, ""))

    def test_an_unparsed_report_net_line_raises(self):
        body = self.probe.BEGIN_NETS + "\nNet n1\n something else\n" + self.probe.END_NETS
        with self.assertRaises(self.probe.ProbeError):
            self.probe.parse_nets(body)

    def test_a_three_load_listing_parses_without_a_port(self):
        """The re-routed macro's listing need not match the old one's shape:
        a net with two cell loads and no port still reads."""
        body = self.probe.BEGIN_NETS + """


Net n1
 Pin capacitance: 4.00
 Wire capacitance: 2.50
 Total capacitance: 6.50
 Number of drivers: 1
 Number of loads: 2
 Number of pins: 3

Driver pins
 u1/ZN output (lib__inv_1) (10, 10)

Load pins
 u2/A input (lib__nand2_1) 2.00 (20, 10)
 u3/B input (lib__nand2_1) 2.00 (30, 10)

""" + self.probe.END_NETS
        net = self.probe.parse_nets(body)["n1"]
        self.assertEqual((net["wire_capacitance_ff"], net["driver"], net["driver_cell"], net["port"]),
                         (2.5, "u1/ZN", "lib__inv_1", None))
        self.assertEqual([l["pin"] for l in net["loads"]], ["u2/A", "u3/B"])


class ScriptIsTheHandWrittenOne(unittest.TestCase):
    def test_the_script_is_byte_identical_to_the_committed_tcl(self):
        hand = json.loads(HAND_JSON.read_text())
        drivers = [d for d, _ in hand["parasitic_annotation"]["partially_unannotated_drivers"]]
        spef = "design/sar-logic/flow/sar_ctrl/reports/20261104-212437-9cde5a64.mcu7t5v0.sar_ctrl.spef"
        self.assertEqual(_probe().script(spef, drivers), HAND_TCL.read_text())

    def test_the_script_names_the_receipt_s_spef_and_drivers(self):
        script = _probe().script("reports/x.spef", ["u1/Q", "u2/Q"])
        self.assertIn("read_spef reports/x.spef\n", script)
        self.assertIn("foreach p {u1/Q u2/Q} {", script)
        self.assertIn("read_def layout/adc-top/sar_ctrl/sar_ctrl.def\n", script)
        self.assertIn("create_clock -name clk -period 62.5 [get_ports clk]", script)


class ProbedNetsAreTheDefSAliasedNets(unittest.TestCase):
    """The probe reads every aliased timed net of the committed DEF, drivers
    identified by the Liberty -- issue #1028's eleven, and whatever a later
    route makes of them. Needs the PDK Liberty, so it skips without it."""

    def test_the_committed_def_s_aliased_nets_and_their_drivers(self):
        sys.path.insert(0, str(FLOW))
        sys.path.insert(0, str(REPO))
        from flow_env import liberty_path
        from sim.harness.pdk import PdkNotFound, find_pdk
        import spef_audit

        try:
            pdk = find_pdk()
        except PdkNotFound as exc:
            self.skipTest(f"gf180mcu PDK Liberty not available: {exc}")
        def_ = spef_audit.parse_def((REPO / "layout/adc-top/sar_ctrl/sar_ctrl.def").read_text())
        lib_pins = spef_audit.parse_liberty_pins(
            liberty_path(pdk, "tt_025C_3v30").read_text(), set(def_.components.values()))
        drivers = _probe().aliased_drivers(def_, lib_pins)
        self.assertEqual(list(drivers), ["c0", "c1", "c2", "c3", "c4", "c5", "c6", "c7", "c8", "c9", "drdy"])
        self.assertEqual(list(drivers.values()), [
            "_211_/Q", "_212_/Q", "_213_/Q", "_214_/Q", "_215_/Q",
            "_216_/Q", "_217_/Q", "_218_/Q", "_219_/Q", "_220_/Q", "_245_/Q",
        ])
        # A net with two outputs, or none, is refused rather than guessed.
        probe = _probe()
        with self.assertRaises(probe.ProbeError):
            probe.aliased_drivers(def_, {c: {} for c in set(def_.components.values())})


if __name__ == "__main__":
    unittest.main()
