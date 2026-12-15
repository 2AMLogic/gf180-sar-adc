"""Print either arm of the issue #854 clock A/B as a complete, hash-checked deck.

    20261210-issue-854-explicit-clock.py pulse   # A: pre-DR-0054 baseline
    20261210-issue-854-explicit-clock.py pwl     # B: the committed deck

Each arm is the committed functional gate deck, so the script works on this
tree and does not depend on which clock card the deck once carried. Arm A
replaces the committed PWL card with the original
``pulse(0 {vdd_val} 0 100p 100p 31.25n 62.5n)`` card and must reproduce the
pre-DR-0054 deck (merge base 0a5d969b) byte for byte. Arm B prints the
committed deck. Both arms refuse to print anything whose SHA-256 differs from
the value recorded below.
"""

import hashlib
import sys
from pathlib import Path

PULSE_SHA256 = "dc0bfdfddfb1ece7d2de696a9f1e85c6acabf65b58ab41275ce9a2e77ed4eedb"
PWL_SHA256 = "3a386afecccf3c537f18bfff5e6681341ceeac3d4ff1e24fbd66a2bc2a1a914c"
PULSE_CARD = "vclk clk 0 pulse(0 {vdd_val} 0 100p 100p 31.25n 62.5n)"
PWL_OPEN = "vclk clk 0 PWL("
# The card closes with its stop-time point; DR-0054 runs through 64.5 us.
PWL_CLOSE = "+ 64500000p 0 )"


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def main(arm: str) -> None:
    deck = Path(__file__).resolve().parents[1] / "testbench" / "tb_sar_logic_functional_gates.spice"
    committed = deck.read_text()
    if digest(committed) != PWL_SHA256:
        raise SystemExit(
            f"The committed deck hashes to {digest(committed)}, not {PWL_SHA256}. "
            "Re-derive both arms before comparing."
        )
    if arm == "pwl":
        out = committed
    elif arm == "pulse":
        lines = committed.splitlines(keepends=True)
        starts = [i for i, line in enumerate(lines) if line.rstrip("\n") == PWL_OPEN]
        ends = [i for i, line in enumerate(lines) if line.rstrip("\n") == PWL_CLOSE]
        if len(starts) != 1 or len(ends) != 1 or ends[0] < starts[0]:
            raise SystemExit("The PWL clock card is not a single block. Check its edge times.")
        out = "".join(lines[: starts[0]]) + PULSE_CARD + "\n" + "".join(lines[ends[0] + 1 :])
        if digest(out) != PULSE_SHA256:
            raise SystemExit(
                f"The PULSE arm hashes to {digest(out)}, not {PULSE_SHA256}. "
                "It is not the pre-DR-0054 deck."
            )
    else:
        raise SystemExit("usage: 20261210-issue-854-explicit-clock.py pulse|pwl")
    sys.stdout.write(out)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) == 2 else "")
