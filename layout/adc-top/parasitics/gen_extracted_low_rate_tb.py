#!/usr/bin/env python3
"""The 8-bit low-rate deck (issue #1359) against the extracted `ADC_TOP` core.

    python3 layout/adc-top/parasitics/gen_extracted_low_rate_tb.py
    python3 layout/adc-top/parasitics/gen_extracted_low_rate_tb.py --check

Writes `sim/adc-low-rate-8bit/testbench/tb_adc_low_rate_8bit_extracted.spice`.
It runs under the schematic deck's own `tb.json`:

    python3 sim/run_corners.py adc-low-rate-8bit --netlist <that file> \\
        --netlist-provenance 'extracted (...)'

Rails, clocks, input ladder and input network come from
`design/adc-top/gen_adc_top.py`; the core, its wiring and the ideal shadow come
from `gen_extracted_core_tb.py`. Nothing is retyped here, so the two decks
differ in the analog core only. The comparator and the controller stay at
schematic level, as in the other extracted ADC decks.
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE))

import gen_extracted_core_tb as G  # noqa: E402  (same directory)

gtop = G.gtop
TAG = "se"
OUT_PATH = (
    REPO / "sim" / "adc-low-rate-8bit" / "testbench"
    / "tb_adc_low_rate_8bit_extracted.spice"
)


def low_rate_netlist_extracted(
    top: str = "ADC_TOP",
    r_vcm_ohm: float = gtop.LR_RVCM_OHM,
    vcm_err_lsb8: float = 0.0,
) -> str:
    return G.compose_se_deck(
        top,
        gtop.low_rate_manifest(),
        header_lines=[
            *gtop.LR_HEADER,
            "* EXTRACTED core: one ADC_TOP instance from",
            "* layout/adc-top/parasitics/ in place of the schematic arrays and",
            "* top-plate switches. Comparator and controller are schematic.",
        ],
        stimulus_lines=gtop.low_rate_stimulus(),
        tag=TAG,
        shadow_gated=True,
        preamble=gtop.low_rate_preamble(r_vcm_ohm, vcm_err_lsb8),
        drive=gtop.low_rate_drive(TAG),
    )


def main(argv: list[str] | None = None) -> int:
    return G.se_deck_main(low_rate_netlist_extracted, OUT_PATH, __doc__, argv)


if __name__ == "__main__":
    raise SystemExit(main())
