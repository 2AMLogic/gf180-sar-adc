"""Behaviour of the `start` clear on `sar_ctrl.v` (issue #328, DR-0060).

A plain Icarus bench over the sign-off RTL. Every case first loads an
arbitrary state into all 45 registers (what a flop without a reset pin may
power up as), then applies `start` and checks that no weight stays engaged
and that the first word after it equals the one the comparator dictated.
Skips when `iverilog` is not on PATH.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

RTL = (Path(__file__).resolve().parents[2]
       / "design" / "sar-logic" / "rtl" / "sar_ctrl.v")

ENG = ", ".join(f"dut.eng{i}" for i in range(9, 0, -1))
STATE = (f"dut.ph, {ENG}, "
         + ", ".join(f"dut.q{i}" for i in range(9, -1, -1)) + ", "
         + ", ".join(f"dut.c{i}_r" for i in range(9, -1, -1)))

BENCH = """
`timescale 1ns/1ps
module tb;
  reg clk = 0, start = 0, cmp = 0;
  wire drdy;
  wire [9:0] c;
  integer seed = 1, trial, k, hold, failures = 0;
  reg [9:0] want;

  sar_ctrl_a dut (.clk(clk), .start(start), .mode(1'b1), .cmp(cmp),
                  .drdy(drdy), .c9(c[9]), .c8(c[8]), .c7(c[7]), .c6(c[6]),
                  .c5(c[5]), .c4(c[4]), .c3(c[3]), .c2(c[2]), .c1(c[1]),
                  .c0(c[0]));

  task tick; begin #5 clk = 1; #5 clk = 0; end endtask

  task check(input ok, input [255:0] what);
    if (ok !== 1'b1) begin
      failures = failures + 1;
      $display("FAIL trial %0d: %0s", trial, what);
    end
  endtask

  // One conversion, entered in ph0. Decision k is taken on the edge leaving
  // ph(4+k); cmp is inverted at the controller boundary.
  task convert(input [9:0] code);
    begin
      for (k = 0; k < 15; k = k + 1) begin
        check(!drdy, "drdy early");
        if (k < 4) check({@ENG@} === 9'b0, "weight engaged in sample");
        cmp = (k >= 4 && k <= 13) ? ~code[13 - k] : $random(seed);
        tick;
        if (k == 13) check({@ENG@} === 9'b0, "no release at endconv");
      end
      check(drdy, "drdy not at ph15");
      check(c === code, "first word wrong");
    end
  endtask

  initial begin
    for (trial = 0; trial < 200; trial = trial + 1) begin
      {@STATE@} = {$random(seed), $random(seed)};
      // Restart with active weights: every flag set, mid-conversion ring.
      if (trial % 4 == 1) {@ENG@} = 9'h1ff;
      want = $random(seed);
      start = 1; tick;
      check({@ENG@} === 9'b0, "start did not clear eng");
      check(dut.ph === 16'h0001, "start did not seed ph0");
      hold = (trial % 2) ? 1 + (trial % 23) : 0;
      for (k = 0; k < hold; k = k + 1) begin
        tick;
        check({@ENG@} === 9'b0 && dut.ph === 16'h0001, "held start");
      end
      start = 0;
      convert(want);
    end
    $display("failures=%0d trials=%0d", failures, trial);
    $finish;
  end
endmodule
""".replace("@ENG@", ENG).replace("@STATE@", STATE)


# Restart contract: previous word 0x000, interrupted word 0x3ff (cmp low keeps
# every bit), `start` sampled on the edge leaving each phase in turn.
RESTART_BENCH = BENCH.split("  initial begin")[0] + """  initial begin
    for (trial = 0; trial < 15; trial = trial + 1) begin
      start = 1; tick; start = 0;
      convert(10'h000);
      start = 1; tick; start = 0;  // ph0 of the conversion to interrupt
      cmp = 0;
      for (k = 0; k < trial; k = k + 1) tick;
      start = 1; tick; start = 0;
      check(!drdy, "drdy not suppressed");
      check(c === (trial == 14 ? 10'h3ff : 10'h000), "output bus on restart");
    end
    $display("failures=%0d trials=%0d", failures, trial);
    $finish;
  end
endmodule
"""


def run_bench(bench: str) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        tb = Path(tmp) / "tb.v"
        tb.write_text(bench)
        out = Path(tmp) / "tb.vvp"
        subprocess.run(["iverilog", "-g2012", "-o", str(out), str(tb),
                        str(RTL)], check=True, capture_output=True)
        return subprocess.run(["vvp", str(out)], check=True,
                              capture_output=True, text=True).stdout


@unittest.skipUnless(shutil.which("iverilog") and shutil.which("vvp"),
                     "iverilog not on PATH")
class StartClearBehaviourTests(unittest.TestCase):
    def test_start_from_arbitrary_state_gives_a_clean_first_conversion(self):
        out = run_bench(BENCH)
        self.assertIn("failures=0 trials=200", out, out[-2000:])

    def test_output_bus_across_a_restart_from_every_phase(self):
        out = run_bench(RESTART_BENCH)
        self.assertIn("failures=0 trials=15", out, out[-2000:])


if __name__ == "__main__":
    unittest.main()
