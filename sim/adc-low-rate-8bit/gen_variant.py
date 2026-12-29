#!/usr/bin/env python3
"""Write one variant of the low-rate deck with another V_cm source.

    python3 sim/adc-low-rate-8bit/gen_variant.py --core schematic \\
        --r-vcm 8700 --vcm-err-lsb8 0 --out sim/.work/x.spice

`--r-vcm` is the source resistance in ohms. `--vcm-err-lsb8` is the source's DC
error in 8-bit LSB (0.390625 % of V_DD each). Everything else is the committed
deck: both are written by the same generator functions.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "layout" / "adc-top" / "parasitics"))

import gen_extracted_low_rate_tb as X  # noqa: E402  (path-dependent)


def variant(core: str, r_vcm_ohm: float, vcm_err_lsb8: float) -> str:
    if r_vcm_ohm <= 0:
        raise ValueError("--r-vcm must be > 0")
    if core == "extracted":
        return X.low_rate_netlist_extracted("ADC_TOP", r_vcm_ohm, vcm_err_lsb8)
    if core == "schematic":
        return X.gtop.low_rate_deck(r_vcm_ohm, vcm_err_lsb8)
    raise ValueError(f"unknown core {core!r}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--core", required=True, choices=["schematic", "extracted"])
    p.add_argument("--r-vcm", type=float, required=True)
    p.add_argument("--vcm-err-lsb8", type=float, default=0.0)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)
    text = variant(args.core, args.r_vcm, args.vcm_err_lsb8)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
