#!/usr/bin/env python3
"""The #13 static-linearity (INL/DNL) testbench, wired against the
PMOS-body-remediated, MiM-mapped **extracted** `ADC_TOP` core -- issue #89
**Scope item 1** (the static-linearity slice of it; ENOB/FFT and power are
separate decks, still deferred -- see this module's own docstring "What
this does NOT do" below).

    python3 layout/adc-top/parasitics/gen_extracted_inl_dnl_tb.py
    python3 layout/adc-top/parasitics/gen_extracted_inl_dnl_tb.py --check

Writes ONE file:

    sim/adc-inl-dnl/testbench/tb_adc_inl_dnl_extracted.spice

into the SAME experiment directory as the schematic-level deck
(`sim/adc-inl-dnl/testbench/tb_adc_inl_dnl.spice`), per sim/README.md
"Extracted vs schematic semantics": "a post-layout extracted re-run of an
existing claim lives in the *same* experiment directory ... The extracted
record appends alongside the schematic record". It deliberately does NOT
write a second `tb.json` -- see "Why reuse the schematic manifest" below.

## Why reuse the schematic manifest, not hand-duplicate it

`design/adc-top/gen_adc_top.py`'s `inl_netlist()`/`_core()` build the input
ladder AND an ideal shadow DAC (behavioural B-sources driven by the
controller's own switch-driver output nets) that computes an input-referred
error at every one of the 18 probed transitions, all tagged `se_*`. The
measure/check expressions that read that shadow DAC
(`sim/adc-inl-dnl/testbench/tb.json`'s `analyses`/`measure`/`checks`) are
themselves tag-`se`-specific text (`v(se_err)`, `v(se_code)`, ...), not a
template -- so the only way to get an EXACT, transcription-error-free reuse
of that measurement methodology against a different analog core is to make
the alternate core's conversion chain use the exact same `se_*` net names.

`gen_extracted_core_tb.py`'s `_core_extracted(tag, mode, pins, top)` and
`_wire_pin(pin, tag)` are already tag-parametrised (built for exactly this
kind of reuse, not just its own `TAG = "ex"` smoke-test constant) -- calling
them with `tag="se"` produces a wired extracted core whose controller ports,
input-drive-network nodes, and comparator inputs are named IDENTICALLY to
`_core("se", "0")`'s schematic ones. This module adds the one piece
`_core_extracted()` deliberately omits (its own docstring: "the shadow DAC
is not needed" for its narrower liveness claim) -- the ideal shadow DAC and
error node, emitted by this repo's single extracted-side emitter of that
block, `gen_extracted_core_tb.shadow_dac_and_error(tag, gated=True)`, which
composes the same `gen_adc_top` emitters `_core()` builds its own "ideal
shadow" section from: `shadow_dac()`, `shadow_residue()` and `shadow_error()`
for the DAC, residue and error sources, plus `shadow_gated_error()` for the
strobe-gated `|err|` node this deck's `tb.json` manifest reads (same
formulas, same tag parametrisation, same `WEIGHTS`) -- and the same
18-transition input ladder `inl_netlist()` drives it with.

The result: `sim/run_corners.py adc-inl-dnl --netlist
<this file's output> --netlist-provenance 'extracted (...)'` runs the
UNMODIFIED `sim/adc-inl-dnl/testbench/tb.json` manifest -- same claim, same
analyses, same measure expressions, same checks (INL < 1 LSB, DNL < 1 LSB,
gain_err_lsb, no spec relaxation per CLAUDE.md) -- against this file instead
of the schematic one. Any INL/DNL/gain_err_lsb delta between the two runs is
therefore a delta in the ANALOG CORE ALONE, not an artefact of two
independently-written measurement decks silently drifting apart.

## What this does NOT do

- Does not touch `sim/adc-inl-dnl/testbench/tb.json` or
  `tb_adc_inl_dnl.spice` (the schematic deck) -- append-only, per
  sim/README.md.
- Does not modify `design/adc-top/gen_adc_top.py` (same rationale
  `gen_extracted_core_tb.py`'s own docstring gives: its `TARGETS` are
  byte-for-byte guarded by `sim/tests/test_adc_top_netlist.py`).
- Does not re-run the #13 ENOB/FFT or power decks against the extracted
  core, or the #14 Monte Carlo re-run -- those are separate, still-deferred
  slices of issue #89's Scope items 1-2.
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE))

import gen_extracted_core_tb as G  # noqa: E402  (same directory)

gtop = G.gtop  # design/adc-top/gen_adc_top.py, already imported by G

TAG = "se"  # matches the schematic deck's tag exactly -- see module docstring
OUT_PATH = (
    REPO / "sim" / "adc-inl-dnl" / "testbench" / "tb_adc_inl_dnl_extracted.spice"
)


def inl_netlist_extracted(top: str = "ADC_TOP") -> str:
    """The extracted-core counterpart of `gen_adc_top.inl_netlist()`.

    Same 18-transition input ladder (`INL_TRANSITIONS`, `INL_WARMUP_CONV`,
    `INL_CONV_PER_POINT`, `CONV_NS` -- all imported from `gtop`, not
    retyped), the extracted core wired by `gen_extracted_core_tb._core_extracted`
    in place of `_core()`'s two `adc_cdac_side` instances, and the ideal
    shadow DAC from `gen_extracted_core_tb.shadow_dac_and_error(gated=True)`
    (the single in-tree emitter of that block -- see its docstring). The
    deck around them is `gen_extracted_core_tb.compose_se_deck()`'s (issue
    #1202), with this module's header, ladder and closing note.
    """
    return G.compose_se_deck(
        top,
        gtop.inl_manifest(),
        header_lines=[
            "* ==================================================================",
            "* tb_adc_inl_dnl_extracted -- static linearity of the extracted,",
            "* PMOS-body-remediated, MiM-mapped ADC_TOP core over the PVT grid",
            "* (issue #89 Scope item 1). GENERATED by",
            "* layout/adc-top/parasitics/gen_extracted_inl_dnl_tb.py -- do not edit.",
            "*",
            "* Reuses sim/adc-inl-dnl/testbench/tb.json UNMODIFIED (via",
            "* `run_corners.py --netlist ... --netlist-provenance extracted`): the",
            "* input ladder and the ideal-shadow-DAC error/code nodes are byte-for-",
            "* byte ports of design/adc-top/gen_adc_top.py's inl_netlist()/_core(),",
            "* tagged `se_*` to match that manifest's measure/check expressions",
            "* exactly. The ONLY thing that differs from the schematic deck is the",
            "* analog core itself: one extracted ADC_TOP instance (both CDAC array",
            "* sides + the per-side top-plate V_cm switch, PMOS-body-remediated to",
            "* vdd, MiM-mapped to the native PDK subckt) in place of two",
            "* adc_cdac_side instances + two adc_tp_sw instances. Comparator and",
            "* rung-1 controller stay schematic-level (issue #89 Scope item 0).",
            "* See gen_extracted_inl_dnl_tb.py's module docstring for the full",
            "* rationale.",
            "* ==================================================================",
        ],
        stimulus_lines=[
            "* ---- input: piecewise-constant ladder of probed transitions -------",
            "* Identical to gen_adc_top.inl_netlist() -- same INL_TRANSITIONS,",
            "* same schedule, same tag.",
            *gtop.inl_stimulus(f"v{TAG}vinp", f"{TAG}_vinp"),
        ],
        tag=TAG,
        shadow_gated=True,
        trailing_lines=[
            "* Decoded output code: NOT redefined here -- _core_extracted() (called",
            "* above, same tag) already emits `b{tag}code`, and a second B-source on",
            "* the same node is an ngspice 'device already exists' error, not a",
            "* harmless override.",
        ],
    )


def main(argv: list[str] | None = None) -> int:
    return G.se_deck_main(inl_netlist_extracted, OUT_PATH, __doc__, argv)


if __name__ == "__main__":
    raise SystemExit(main())
