#!/usr/bin/env python3
"""Generate the gate-level SAR-sequencer functional/timing replay testbenches
(issue #273 -- DR-0023 follow-on (a)'s own follow-on, filed from #272's PR).

#272 landed the RTL (`../rtl/sar_ctrl.v`), the `klt synthesize` flow, both
gate netlists, and the translator this script depends on
(`gate_netlist_to_spice.py`), but deliberately deferred the "load-bearing"
half of that work: actually replaying the closed-loop functional/timing
testbenches against the *synthesized* netlist instead of the ideal
rung-1 XSPICE model. This script builds that replay.

Single source of truth for two committed artifacts:

  sim/sar-logic-functional-gates/testbench/tb_sar_logic_functional_gates.spice
  sim/sar-logic-timing-gates/testbench/tb_sar_logic_timing_gates.spice

It does not reimplement the closed-loop composition or the translation --
both already exist and are reused directly:

  - `gen_sar_logic.py`'s `_functional_body`/`_timing_body` -- the SAME
    controller + behavioural-CDAC + comparator loop, one-hot invariant,
    two-phase-sample duty-cycle instrument and code-error checks the ideal
    rung-1 decks use, now accepting `dut_subckt` (which subckt each loop
    instantiates in place of the ideal `sar_ctrl_a`) and `start_pulse_clocks`
    (see both functions' docstrings, and "Seeding `start`" below).
  - `gate_netlist_to_spice.translate()` -- turns the committed
    `sar_ctrl.<lib>.synth.v` gate netlist into a flat SPICE `.subckt` named
    `sar_ctrl_a`, with the SAME 71-net port order as the ideal model it
    replaces (`../rtl/sar_ctrl.v`'s own port-compatibility requirement,
    `../rtl/README.md`) -- so `_loop`'s existing `x<tag> ... sar_ctrl_a`
    instantiation line needs no other change to wrap the real netlist.

Which library: `../rtl/README.md` names `gf180mcu_fd_sc_mcu7t5v0` as the
*chosen* library (smaller, more P&R headroom against the reserved SAR-logic
footprint) and explicitly says the gate-level replay "should run against
this chosen library's netlist only" -- running both would double the
replay's already-substantial simulation cost (see below) for a library this
design does not build against, and the two netlists are already proven
register-correspondence equivalent to the same RTL (#272's `klt equiv`
records), so a functional divergence between them is not a possibility
either replay could newly discover.

## Seeding `start`

`../rtl/README.md`'s "Real hardware note" is explicit: a real standard-cell
flip-flop (`dffq_1` in both libraries) carries no reset pin at all, so
`sar_ctrl.v`'s `ph` ring powers up in an arbitrary state rather than the
rung-1 ideal model's `ic=1`-seeded one-hot state. `start` must be asserted
for at least one whole clock after power-up before any other output can be
trusted. `START_PULSE_CLOCKS` below drives `start` high with a `pwl` ramp
(not an ideal step -- a real transistor gate should not be asked to chase a
literal discontinuity) from t=0 for that many whole clock periods before
dropping it back to 0 for the remainder of the run, comfortably exceeding
the "at least one clock" the README requires so the very first sampled edge
is not also the edge `start` itself is transitioning on.

## Comparator output slew (issue #296)

`gen_sar_logic._loop`'s comparator is an ideal behavioural voltage source
whose VALUE is a hard ternary on `v(top_p) > v(top_n)` -- it steps
rail-to-rail in literally zero time. That is harmless in the rung-1 ideal
decks (the XSPICE `cmp` bridge presents no analog load at all) and harmless
in this deck's three DELAYED timing loops (`lt`/`xl`/`bad`, whose `t...d`
transmission line presents a matched 50 ohm resistive load). It is NOT
harmless when the same source drives the `cmp` gate input of a *real*
synthesized standard cell, which is a pure capacitance: the source's own
branch current is then `i = C dV/dt` with `dV` fixed at `vdd_val`, so `i`
grows without bound as the step shrinks. ngspice's adaptive step control has
no way out of that -- the discontinuity is exactly as large at `h = 6.25e-21`
as it was at `h = 5e-9` -- and it halves the step to its floor and aborts
with `Timestep too small ... trouble with node "b<tag>cmp#branch"`.

Measured, not assumed (issue #296's own instrumentation, on
`sim/sar-logic-timing-gates/` @ `tt_27c_3.30v`): the run aborts at
t = 11.66 ps with `v(tie_topp)` and `v(tie_topn)` equal to ten printed
digits and converging on each other -- i.e. right on the `tie` loop's
comparator crossing, with a differential slope near zero, which is exactly
the case a zero-time step function cannot be stepped over. Across all 45
points of #289's grid the trouble node is ALWAYS one of `bokcmp` / `btiecmp`
(the two loops whose comparator drives the DUT gate input directly) or a
collateral ideal source in the same block (`vtiemode` / `vltmode`) -- and
NEVER `bltcmp` / `bxlcmp` / `bbadcmp`, the three that drive the 50 ohm
terminated line. That contrast is the confirmation.

`CMP_OUT_RC` therefore interposes a first-order output network on the
undelayed comparators only, leaving the hard decision itself -- and all
three delayed loops -- exactly as they were.

A SOFT comparator (a narrow high-gain/`tanh` transition band instead of the
ternary) was prototyped first and REJECTED on measurement: it does move the
abort from t = 11.66 ps to t = 112.6 ps, but it then aborts with
`trouble with node "vvdd_gate#branch"`, because it makes the `tie` loop's
comparator output sit *statically* near mid-rail, holding real standard-cell
inputs in their linear region. That converts a numerical problem into a
physical one, and it also silently changes what the `tie` loop claims: the
loop exists to show that a near-metastable comparator input still yields a
conversion that COMPLETES on schedule, which presupposes a comparator that
always resolves to a rail. Keeping the hard ternary and slewing only its
output preserves that.

## Clock source (issue #854)

The FUNCTIONAL deck's clock is the same waveform every other deck here
emits -- 62.5 ns period, 100 ps rise and fall, 31.25 ns high plateau,
`{vdd_val}` amplitude -- written as a PWL card with the four corner times
of each period spelled out (`gen_sar_logic.explicit_edge_clock`), not as a
`pulse(...)` card. Only the clock card differs; supply, stimulus, both
loops, `tran 20n 64500n 0 20n` and every scoring bound are unchanged.

Measured, not assumed: under that `tran` line's 20 ns maximum step an
independent source's edge is not a breakpoint, so ngspice's first accepted
point after a clock edge can land after the whole 100 ps ramp (64 of the
1,031 rising edges before 64.5 us on a resistor fed by this clock alone).
A real standard-cell flip-flop then samples data that only became valid
after the edge it was clocked by. At -40 C and 3.30 V the `pulse(...)` card
reproduced all three cold-corner failures of record
`20261116-012005-d0b5171` on the UNMODIFIED controller -- the `tt` extra
phase token, the `sf` token loss and `ss`'s wrong `q4` decision -- and the
explicit card cleared each one in matched short probes
(`sim/sar-logic-functional-gates/investigations/20261210-issue-854-cold-hold-paths.md`;
disposition `spec/decision-records/DR-0054-gate-deck-clock-edge-resolution.md`).
A PWL corner IS a breakpoint, so every edge is sampled.

`FUNCTIONAL_CLOCK_STOP_NS` is that manifest's own transient stop time; a
PWL card is finite where `pulse(...)` repeats forever, so a run longer than
the card would silently stop clocking. The timing decks keep `pulse(...)`:
they have not been qualified with the explicit card, and changing them
would retire their committed 45-point records.

## Why the exhaustive functional sweep does NOT run at nconv=1024 here

`sim/sar-logic-functional/`'s ideal-XSPICE sibling converts 1024 times (one
per code) because XSPICE digital primitives cost the same whether the deck
"does something" that instant or not. A synthesized gate netlist is real
gf180mcu thick-oxide transistors (`nfet_05v0`/`pfet_05v0` under the pinned
open_pdks `f6eeac7` -- subcircuit wrappers on the `*fet_06v0` model cards,
i.e. the same 6 V-oxide device under a new name, DR-0044; ~15 devices per
standard cell, 181 cells for `mcu7t5v0` -- one per closed loop), and ngspice
transient analysis of a circuit that size is not free the way an XSPICE
event is. Measured directly while building this script, on the two-loop
(`se`+`df`) functional composition, nominal corner (`tt`/27 C/3.30 V):
**~7.9 s of wall-clock per simulated conversion** (31.5 s for a 4-conversion
probe). At `nconv=1024` that is ~2.25 **hours** for a single PVT point, which
would make the full ratified `mos` corner-set grid (5 process corners x 3
temperatures x 3 supplies = 45 points) cost on the order of **100 hours**
serial CPU-time even before accounting for the timing deck's own (larger,
see below) per-point cost -- not something a single verification pass can
run to completion.

`FUNCTIONAL_NCONV` below is deliberately reduced to keep the *whole ratified
corner grid* tractable rather than running the full 1024-conversion sweep at
only one or two PVT points and leaving most of the grid unswept -- the
corner-grid claim (does gf180mcu process/temperature/supply skew move any of
these numbers) is the one #273 was actually filed to answer, and the
grid coverage matters more here than per-point code-exhaustiveness that the
rung-1 ideal sibling (which runs unmodified, at full nconv=1024, on every
PR) already owns. The ramp still covers the SAME full range (half an LSB
above 0 through half an LSB above full scale, `_functional_body`'s own `pwl`
construction), just at a coarser step -- `1024 // FUNCTIONAL_NCONV` codes per
conversion instead of one -- so the coverage-witness checks (`code_se_max`/
`code_se_min` and their `df` counterparts) still exercise both ends of the
range, and the error/one-hot/mode/cadence checks still run on every
conversion actually taken. This is the same "documented, reasoned reduction
in coverage, not a relaxed pass/fail bound" this repo's own
`sim/README.md` "Subset-corner justification" convention blesses for PVT
subsets, applied here to conversion count instead: the record this script's
caller (`sim/run_corners.py`) produces states the reduction and the measured
cost that justifies it, per CLAUDE.md ("no claim without a testbench" cuts
both ways -- an infeasible claim is not owed a fabricated result either).

The timing deck's (`sim/sar-logic-timing-gates/`) 8.5 us duration and
5-loop (`ok`/`lt`/`xl`/`bad`/`tie`) *measurement* structure are NOT
shortened: they are fixed by the measurement definitions themselves
(`tie_conv_period_ns` needs `RISE=2`..`RISE=7` on `tie_drdy`, i.e. seven
whole conversions; the delay brackets are a bisected boundary, not swept).
Its cost is real too -- but issue #303/#311 measured that almost all of it
is NOT the five loops' own arithmetic (5x the one-loop cost would be
expected and is fine): it is that all five loops used to share ONE deck and
therefore one ngspice clock-sharing global timestep, so their combined
circuit saw near-continuous switching activity rather than each loop's own
quieter, well-separated edges -- measured at up to two orders of magnitude
slower than a single loop's own per-ns cost
(`sim/sar-logic-timing-gates/investigations/
20260917-issue-303-five-loop-composition-cost.md`).

## CDAC control-leg load (issue #1319)

The FUNCTIONAL deck's select legs carry no external CDAC load: the
behavioural CDAC reads them inside B-source expressions, which sense voltage
with infinite impedance. The controller's own fan-out is already there (each
p-side `sel_hi_n` also drives one gate input, `sel_in_n` 18 release-decode
inputs). Without the CDAC load a rising leg peaks tenths of a volt above the
rail, and `nside_cells_df` -- the raw 18-leg voltage sum DR-0027 bounds at
8.9-9.1 -- overshot 9.1 at four
slow-NMOS points of record `20261210-110820-cc9f63b` (9.1299-9.1603) with
the boolean one-hot pattern intact at every peak. The real bit cell
(`design/cdac/cdac_array.sch`) loads every control leg with one
transmission gate. The peak falls when the legs are loaded; the source of
the positive charge is open (DR-0056 Context). DR-0048 measured the same excursion at 9.0463 into that
load (issue #910's E1). E1's load was 27 cross-wired T-gates and no inverters
per selected loop; today's `probe_code_readout.py --tgate-load` builds the
corrected load below instead. To reproduce E1, run the probe and deck as
committed at `09e0c207c2edf7f3695b0de78fe9c02b2cc54de0` (DR-0056).

`functional_gates()` therefore emits, per CDAC-array control leg and array
side of each loop (rel/hi/lo x 9 weights x p/n x `se`/`df`), one local
`adc_drv` inverter and one extracted `ADC_TGATE` (108 of each), as
`design/adc-top/adc_top.spice`'s `adc_cdac_cell` wires them: `gn` on the
active-high select, `gp` on the inverter's output. The `p`/`n` suffix of a
leg net names the array side, not a gate polarity. The leaf's `.SUBCKT`
block is inlined verbatim (the harness owns every `.include`, so a
committed fragment cannot include the leaf) and pinned by sha256 so an
edited or re-extracted leaf is refused rather than silently loaded.
Channels are parked on one mid-rail node the deck never switches (the gate
capacitance is the load), `vsubs` is grounded and the `vdd` pin sits on the
DUT's own `vdd_gate`. The design owner
selected this over a driver change (issue #1319, operator ruling
2026-12-19; `spec/decision-records/
DR-0056-functional-deck-cdac-control-leg-load.md`). It is a deck change
only: no bound, measurement window, stimulus, `tran` line or controller
netlist moves, the raw sum stays the pass/fail measure, and the timing
decks and the rung-1 ideal decks are not loaded (their committed records
stay evidence for the decks as recorded).

## Per-loop timing decomposition (issue #311)

Nothing in the five loops' measurement definitions requires them to share
one deck -- each owns its own `sar_ctrl_a` instance, behavioural CDAC/
comparator and stimulus, and shares only the `clk` stimulus source and the
`.global vdd_gate` supply with the others. `timing_gates()` above therefore
now accepts `loop_tags` (forwarded to `gen._timing_body`), and `TARGETS`
below adds one `timing-gates-<tag>` target per tag in
`gen.TIMING_LOOP_TAGS` (`ok`/`lt`/`xl`/`bad`/`tie`) alongside the original,
unchanged five-loop `timing-gates` target.

**Evidence-tree shape, decided**: five experiment slugs
(`sim/sar-logic-timing-gates-ok/`, `-lt/`, `-xl/`, `-bad/`, `-tie/`), each
carrying its own `testbench/tb.json` with only the measurements/checks that
read its own loop's nodes -- NOT a deck-variant axis on the existing
`sim/sar-logic-timing-gates/` manifest. Chosen over the axis alternative
because `sim/harness/testbench.py`'s manifest schema has no notion of
"more than one netlist fragment per experiment" today (one `tb.json` names
exactly one `netlist`); a deck-variant axis would mean teaching the shared
harness (`Testbench`, `run_corners.py`, the record writer) a new
composition primitive general enough not to be special-cased to this one
block, which is a harness-design decision with its own review, not a
byte-for-byte-safe generator change. Five slugs need none of that -- every
existing harness code path (`sim.harness.testbench.load`, `run_corners.py`,
the `records/`/`corners/`/`netlist-snapshots/` layout) already handles
"one experiment, one deck" and needs no change to run the split decks.
The ORIGINAL five-loop `sim/sar-logic-timing-gates/` experiment (and its
already-committed 0-of-45 record from issue #289) is kept, unchanged, as
the full-composition deck used for the nominal-PVT cross-check against the
split decks (issue #311's acceptance criteria) -- it is not deleted or
repurposed, and its `records/`/`corners/`/`netlist-snapshots/` stay exactly
as issue #289 left them (append-only, `sim/README.md`).

Usage:
    python3 design/sar-logic/flow/gen_sar_ctrl_gates_tb.py            # write all files
    python3 design/sar-logic/flow/gen_sar_ctrl_gates_tb.py --check    # exit 1 if stale
    python3 design/sar-logic/flow/gen_sar_ctrl_gates_tb.py --stdout functional-gates
    python3 design/sar-logic/flow/gen_sar_ctrl_gates_tb.py --stdout timing-gates-ok

Needs the gf180mcu PDK resolvable (`sim/harness/pdk.py`'s resolution order)
for the standard-cell SPICE library text `gate_netlist_to_spice.translate()`
reads -- it does NOT need `klt`/Yosys, since the gate netlist it wraps is
already committed (`../flow/sar_ctrl/netlist/sar_ctrl.mcu7t5v0.synth.v`).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sim.harness.pdk import Pdk, PdkNotFound, find_pdk  # noqa: E402

import gate_netlist_to_spice as g2s  # noqa: E402
import gen_sar_logic as gen  # noqa: E402
from flow_env import LIB_TAG, TOP, sha256  # noqa: E402

#: The chosen library, per ../rtl/README.md -- see module docstring.
LIBRARY = "gf180mcu_fd_sc_mcu7t5v0"
NETLIST_PATH = REPO / "design" / "sar-logic" / "flow" / "sar_ctrl" / "netlist" / f"sar_ctrl.{LIB_TAG}.synth.v"

#: Internal net the translated subckt's power pins tie to -- driven by an
#: explicit `vdd_val`-referenced source appended after the subckt text (the
#: translated subckt has no power PORTS of its own, see
#: `gate_netlist_to_spice.py`'s "Power/ground convention").
SUPPLY_NET = "vdd_gate"
GROUND_NET = "0"

#: >=1 whole clock, per ../rtl/README.md's "Real hardware note" -- see module
#: docstring's "Seeding `start`". 2 clocks of margin, not the bare minimum of
#: 1, so the very first edge a check would actually measure is never also the
#: edge `start` itself last transitioned on.
START_PULSE_CLOCKS = 2

#: See module docstring's "Why the exhaustive functional sweep does NOT run
#: at nconv=1024 here" -- measured ~7.9 s/conversion (2-loop composition,
#: nominal corner); 64 keeps the full ratified `mos` corner grid tractable.
FUNCTIONAL_NCONV = 64

#: Where the functional deck's explicit clock card ends (issue #854 -- see
#: module docstring's "Clock source"): the `tran` stop time of
#: sim/sar-logic-functional-gates/testbench/tb.json, in ns.
FUNCTIONAL_CLOCK_STOP_NS = 64_500

#: `(R, C)` for the UNDELAYED comparators' output network -- see
#: "Comparator output slew" below and `gen_sar_logic._loop`'s `cmp_out_rc`.
#: 1 kohm * 100 fF = 100 ps, i.e. a ~220 ps 10-90% output edge: the same
#: order as a gf180mcu 5 V standard cell's own output transition, and
#: 0.35 % of the 62.5 ns bit cycle these decks measure margins in.
CMP_OUT_RC = ("1k", "100f")

#: The extracted CDAC T-gate leaf whose gate loads the FUNCTIONAL deck's
#: control legs (issue #1319 -- see module docstring, "CDAC control-leg
#: load"): the leaf DR-0048's E1 measurement was taken with and the one
#: `probe_code_readout.py --tgate-load` names. Its `.SUBCKT` block is
#: inlined, and its digest is pinned so the deck cannot drift with a later
#: re-extraction of the same path.
TGATE_LEAF = (
    REPO / "layout" / "adc-top" / "parasitics" / "reports"
    / "20261117-165510-3a3d361" / "adc_tgate.para.spice"
)
TGATE_LEAF_SHA256 = "44e9023872ae42b77b0139abdd4ce8fa46360015806a435fd56aa7fdeb6f9acf"
TGATE_MODEL = "ADC_TGATE"

#: The leaf's pin order, which every instance below wires positionally. The
#: generator refuses a leaf whose `.SUBCKT` line differs rather than
#: connecting a reordered pin set to the wrong net.
TGATE_PINS = ("gn", "gp", "vdd", "vin", "vout", "vsubs")

#: The CDAC-array control-leg families, as the committed testbench names
#: them (`<tag>_<leg>_<w><n|p>`), and the nine bit weights -- the legs
#: `design/cdac/cdac_array.sch` loads with one transmission gate each.
TGATE_LEGS = ("rel_n", "sel_hi_n", "sel_lo_n")
TGATE_WEIGHTS = (256, 128, 64, 32, 16, 8, 4, 2, 1)

#: Where the instances' channel terminals park (a mid-rail source the deck
#: never switches -- the gate capacitance is the load) and the substrate
#: net the leaf's parasitic capacitors return to (grounded).
TGATE_PARK_NET = "vcm_tg"
TGATE_SUBS_NET = "vsubs"

#: The loops `gen_sar_logic._functional_body` composes (`se`, `df`), each
#: of which drives its own full set of CDAC control legs. Mirrors that
#: function's two `_loop(...)` calls -- deliberately restated, so a loop
#: added there without a load here is a test failure, not a silent gap.
TGATE_LOADED_LOOPS = ("se", "df")

#: Where each leg's local driver inverter comes from, and its subckt name:
#: `adc_cdac_cell` gives every leg of every array side its own `adc_drv`,
#: which makes the T-gate's PMOS gate from the routed active-high select.
DRIVER_SOURCE = REPO / "design" / "adc-top" / "adc_top.spice"
DRIVER_MODEL = "adc_drv"

#: The two array sides. A leg net's `p`/`n` suffix names the side, not a
#: transistor gate polarity: both selects are active-high NMOS gate drives.
TGATE_SIDES = ("p", "n")

TGATE_LOAD_BANNER = "* ---- CDAC control-leg load (issue #1319, DR-0056) ----"

GENERATOR_PATH = "design/sar-logic/flow/gen_sar_ctrl_gates_tb.py"


class GateTbError(RuntimeError):
    """The PDK or the committed gate netlist did not have the expected shape."""


def _gate_subckt_text(pdk: Pdk) -> tuple[str, str]:
    """`(sar_ctrl_a_subckt_text, used_pdk_subckts_text)` -- see
    `gate_netlist_to_spice.translate`'s own docstring for the return shape.
    """
    spice_lib = pdk.path / "libs.ref" / LIBRARY / "spice" / f"{LIBRARY}.spice"
    if not spice_lib.is_file():
        raise GateTbError(
            f"standard-cell SPICE library not found at {spice_lib}\n"
            f"(expected the gf180mcu {LIBRARY} library -- check the PDK install / variant)"
        )
    if not NETLIST_PATH.is_file():
        raise GateTbError(
            f"gate netlist not found at {NETLIST_PATH} -- run "
            "design/sar-logic/flow/synth_sar_ctrl.py first (issue #272)"
        )
    return g2s.translate(
        NETLIST_PATH,
        spice_lib,
        subckt_name=TOP,
        supply_net=SUPPLY_NET,
        ground_net=GROUND_NET,
        expected_top=TOP,
    )


def _assemble(body: list[str], subckt_text: str, used_subckts_text: str) -> str:
    text = (
        "\n".join(body)
        + "\n\n"
        + subckt_text
        + "\n"
        + used_subckts_text
        + f"\nvvdd_gate {SUPPLY_NET} {GROUND_NET} dc {{vdd_val}}\n"
    )
    _assert_supply_is_globally_scoped(text)
    return text


def _assert_supply_is_globally_scoped(text: str) -> None:
    """The deck's single `vvdd_gate` source sits at the TOP level while every
    standard cell that draws from it sits inside `.subckt sar_ctrl_a` -- so
    `SUPPLY_NET` only actually connects the two if it is globally scoped.

    Issue #282: without that, SPICE gives each `sar_ctrl_a` instance its own
    private, undriven copy of the net and the whole DUT simulates as an
    unpowered network sitting at ~0 V -- which reads as a solver/power-up
    failure rather than as a wiring one. `gate_netlist_to_spice` emits the
    `.global` line (and has its own guard for it); this re-checks the
    property on the *assembled deck*, where it is actually load-bearing,
    because that is the artifact `sim/run_corners.py` consumes.
    """
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.lower().startswith(".global") and SUPPLY_NET in stripped.split()[1:]:
            return
    raise GateTbError(
        f"assembled deck never declares `.global {SUPPLY_NET}` -- the top-level "
        f"vvdd_gate source would not reach the cells inside .subckt {TOP} "
        "(issue #282: the DUT would simulate unpowered at ~0 V)"
    )


def _tgate_subckt_text() -> str:
    """The pinned leaf's `.SUBCKT <TGATE_MODEL> ... .ENDS` block, verbatim.

    The leaf is read by content and refused unless its sha256 is the pinned
    one: every record of this deck rests on exactly that gate load, so an
    edited or re-extracted leaf must be re-pinned deliberately, not picked
    up by the next regeneration (issue #1319).
    """
    raw = TGATE_LEAF.read_bytes()
    digest = sha256(TGATE_LEAF)
    if digest != TGATE_LEAF_SHA256:
        raise GateTbError(
            f"{TGATE_LEAF} sha256 {digest} is not the pinned leaf "
            f"{TGATE_LEAF_SHA256} -- the functional deck's control-leg load "
            "would change under every record; re-pin it deliberately"
        )
    lines = raw.decode().splitlines()
    model = TGATE_MODEL.lower()
    starts = [i for i, line in enumerate(lines)
              if line.lower().startswith(f".subckt {model}")]
    ends = [i for i, line in enumerate(lines)
            if line.lower().startswith(f".ends {model}")]
    if len(starts) != 1 or len(ends) != 1 or ends[0] < starts[0]:
        raise GateTbError(
            f"{TGATE_LEAF} does not carry exactly one {TGATE_MODEL} subckt "
            f"(starts {starts}, ends {ends})"
        )
    return "\n".join(lines[starts[0]:ends[0] + 1])


def _tgate_leaf_pins() -> tuple[str, ...]:
    """The inlined leaf's pin order, as its own `.SUBCKT` line declares it."""
    return tuple(_tgate_subckt_text().splitlines()[0].split()[2:])


def _driver_subckt_text() -> str:
    """The integrated design's `.subckt adc_drv ... .ends` block, verbatim."""
    lines = DRIVER_SOURCE.read_text().splitlines()
    starts = [i for i, line in enumerate(lines)
              if line.lower().split()[:2] == [".subckt", DRIVER_MODEL]]
    if len(starts) != 1:
        raise GateTbError(
            f"{DRIVER_SOURCE} does not carry exactly one {DRIVER_MODEL} subckt"
        )
    if lines[starts[0]].split()[2:] != ["a", "y", "vdd", "vss"]:
        raise GateTbError(
            f"{DRIVER_MODEL}'s pin order is not a y vdd vss -- the instance "
            "lines wire it positionally"
        )
    for end in range(starts[0], len(lines)):
        if lines[end].lower().startswith(".ends"):
            return "\n".join(lines[starts[0]:end + 1])
    raise GateTbError(f"{DRIVER_SOURCE}: {DRIVER_MODEL} has no .ends")


def _tgate_load_lines() -> list[str]:
    """The control-leg load emitted after `TGATE_LOAD_BANNER` -- see the
    module docstring's "CDAC control-leg load". Per leg and per array side,
    as `adc_cdac_cell` wires it: one local `adc_drv` inverter on the select
    and one extracted `ADC_TGATE` with `gn` on the select and `gp` on the
    inverter's output. Same construction as
    `probe_code_readout._tgate_load`.
    """
    pins = _tgate_leaf_pins()
    if pins != TGATE_PINS:
        raise GateTbError(
            f"the leaf's pin order {list(pins)} is not {list(TGATE_PINS)} -- "
            "the instance lines wire it positionally; reorder TGATE_PINS "
            "deliberately"
        )
    nets = {"gn": "{leg}", "gp": "{leg}_gp", "vdd": SUPPLY_NET,
            "vin": TGATE_PARK_NET, "vout": TGATE_PARK_NET,
            "vsubs": TGATE_SUBS_NET}
    L: list[str] = []
    a = L.append
    a("* Every CDAC-array rel/hi/lo control leg of both loops, on each array")
    a("* side (the bit cell's fourth leg, gn_in, is NOT loaded here),")
    a("* drives what one design/adc-top/adc_top.spice adc_cdac_cell leg")
    a("* puts on it: the local adc_drv inverter's input and the NMOS gate of")
    a("* its own T-gate. The inverter output drives that T-gate's PMOS gate.")
    a("* Outside the controller a leg otherwise drives only B-source")
    a("* expressions (infinite impedance), so it has no external CDAC load.")
    a("* Controller fan-out is there already (each p-side sel_hi_n also")
    a("* drives one gate input, sel_in_n 18). Without the CDAC load a")
    a("* rising leg peaks tenths of a volt above the rail:")
    a("* nside_cells_df's raw sum overshot 9.1 at four slow-NMOS")
    a("* points (record 20261210-110820-cc9f63b). The peak falls when the")
    a("* legs are loaded; the source of the positive charge is open")
    a("* (DR-0056). The 8.9-9.1 bound, the 1.5 us window and")
    a("* the raw sum are unchanged; the load is the whole change")
    a("* (issue #1319, DR-0056).")
    a(f"* Leaf: {TGATE_LEAF.relative_to(REPO)}")
    a("* (klt extract --parasitics), sha256")
    a(f"* {TGATE_LEAF_SHA256}.")
    a(f"* Driver: {DRIVER_SOURCE.relative_to(REPO)} (schematic level).")
    a("* Both .subckt blocks are inlined verbatim: the harness owns every")
    a("* .include of a committed fragment.")
    a("* Channels parked on vcm_tg = VDD/2 and never switched. vsubs")
    a("* grounded, vdd on the DUT's vdd_gate.")
    L += _tgate_subckt_text().splitlines()
    L += _driver_subckt_text().splitlines()
    a(f"vgcm {TGATE_PARK_NET} 0 dc {{vdd_val/2}}")
    a(f"vsubsrc {TGATE_SUBS_NET} 0 dc 0")
    for tag in TGATE_LOADED_LOOPS:
        for leg in TGATE_LEGS:
            for w in TGATE_WEIGHTS:
                for side in TGATE_SIDES:
                    name = f"{tag}_{leg}_{w}{side}"
                    a(f"Xdrv_{name} {name} {name}_gp {SUPPLY_NET} {GROUND_NET} "
                      f"{DRIVER_MODEL}")
                    a(f"Xtg_{name} " + " ".join(nets[p].format(leg=name) for p in pins)
                      + f" {TGATE_MODEL}")
    return L


def functional_gates(pdk: Pdk | None = None) -> str:
    pdk = pdk or find_pdk()
    subckt_text, used = _gate_subckt_text(pdk)
    body = gen._functional_body(
        FUNCTIONAL_NCONV,
        dut_subckt=TOP,
        start_pulse_clocks=START_PULSE_CLOCKS,
        generator_path=GENERATOR_PATH,
        cmp_out_rc=CMP_OUT_RC,
        clock_lines=gen.explicit_edge_clock(FUNCTIONAL_CLOCK_STOP_NS),
    )
    body += ["", TGATE_LOAD_BANNER, *_tgate_load_lines()]
    return _assemble(body, subckt_text, used)


def timing_gates(pdk: Pdk | None = None, *, loop_tags: tuple[str, ...] | None = None) -> str:
    """The gate-level timing-margin deck. `loop_tags` (default: all five,
    `gen.TIMING_LOOP_TAGS`) selects which loops this deck instantiates --
    see `gen._timing_body`'s docstring (issue #311). The default reproduces
    the original five-loop deck byte-for-byte.
    """
    pdk = pdk or find_pdk()
    subckt_text, used = _gate_subckt_text(pdk)
    body = gen._timing_body(
        dut_subckt=TOP,
        start_pulse_clocks=START_PULSE_CLOCKS,
        generator_path=GENERATOR_PATH,
        cmp_out_rc=CMP_OUT_RC,
        loop_tags=loop_tags or gen.TIMING_LOOP_TAGS,
    )
    return _assemble(body, subckt_text, used)


def _timing_gates_loop(tag: str):
    """Bind a single-loop `timing_gates` variant for `TARGETS` below --
    issue #311's per-loop decomposition (see that function's docstring)."""

    def _fn(pdk: Pdk | None = None) -> str:
        return timing_gates(pdk, loop_tags=(tag,))

    _fn.__name__ = f"timing_gates_{tag}"
    return _fn


TARGETS = {
    "functional-gates": (
        "sim/sar-logic-functional-gates/testbench/tb_sar_logic_functional_gates.spice",
        functional_gates,
    ),
    "timing-gates": (
        "sim/sar-logic-timing-gates/testbench/tb_sar_logic_timing_gates.spice",
        timing_gates,
    ),
}
#: Issue #311: one single-loop deck per tag, each its own experiment slug
#: (`sar-logic-timing-gates-<tag>/`) -- see sim/sar-logic-timing-gates/
#: investigations/20260917-issue-303-five-loop-composition-cost.md for why,
#: and this module's own header docstring / the PR that added this block for
#: the "five slugs vs one deck-variant axis" decision record.
for _tag in gen.TIMING_LOOP_TAGS:
    TARGETS[f"timing-gates-{_tag}"] = (
        f"sim/sar-logic-timing-gates-{_tag}/testbench/tb_sar_logic_timing_gates_{_tag}.spice",
        _timing_gates_loop(_tag),
    )
del _tag


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--check", action="store_true", help="exit 1 if any committed file differs from generated")
    p.add_argument("--stdout", choices=sorted(TARGETS), help="print one artifact instead of writing files")
    args = p.parse_args(argv)

    try:
        pdk = find_pdk()
    except PdkNotFound as exc:
        print(str(exc), file=sys.stderr)
        return 3

    if args.stdout:
        rel, fn = TARGETS[args.stdout]
        sys.stdout.write(fn(pdk))
        return 0

    stale = []
    try:
        for name, (rel, fn) in sorted(TARGETS.items()):
            path = REPO / rel
            text = fn(pdk)
            if args.check:
                if not path.is_file() or path.read_text() != text:
                    stale.append(rel)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text)
                print(f"wrote {rel}")
    except GateTbError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if args.check:
        for rel in stale:
            print(f"STALE: {rel}", file=sys.stderr)
        if stale:
            print(f"run: python3 {GENERATOR_PATH}", file=sys.stderr)
            return 1
        print("all generated gate-level testbenches are up to date")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
