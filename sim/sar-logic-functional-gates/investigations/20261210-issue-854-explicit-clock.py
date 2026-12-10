"""Print the issue #854 control deck with each clock edge specified through 64.5 µs."""

import sys
from pathlib import Path

PULSE = "vclk clk 0 pulse(0 {vdd_val} 0 100p 100p 31.25n 62.5n)"


def with_explicit_clock(fragment: str) -> str:
    """`fragment` with its one `pulse(...)` clock card replaced by explicit edges."""
    if fragment.splitlines().count(PULSE) != 1:
        raise SystemExit("The reference clock has changed. Check its edge times before comparing.")

    # Integer picoseconds. PULSE holds high for 31.25 ns *after* its rise.
    period = 62_500
    stop = 64_500_000
    clock = ["vclk clk 0 PWL("]
    for start in range(0, stop, period):
        clock.append(f"+ {start}p 0 {start + 100}p {{vdd_val}} "
                     f"{start + 31_350}p {{vdd_val}} {start + 31_450}p 0")
    clock.append(f"+ {stop}p 0 )")
    return fragment.replace(PULSE, "\n".join(clock))


def main() -> None:
    testbench = Path(__file__).resolve().parents[1] / "testbench"
    fragment = (testbench / "tb_sar_logic_functional_gates.spice").read_text()
    sys.stdout.write(with_explicit_clock(fragment))


if __name__ == "__main__":
    main()
