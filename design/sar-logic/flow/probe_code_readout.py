#!/usr/bin/env python3
"""Readout instrument for the `abs_err_*` code-error family (issue #320).

`sim/sar-logic-timing-gates-ok/`'s first scored 45-point grid
(`records/20260918-233547-1d81aa1.md`) reported `abs_err_delay_0ns` up to
**512 LSB** at 10 of 45 PVT points, with `ok_conv_period_ns` at exactly
1000 ns everywhere -- a converter that keeps its cadence and (apparently)
produces a wrong code. The manifest's measurement is a single scalar,

    meas tran aerr_ok MAX v(ok_aerr) FROM=0.1u

over the whole 8.5 us run, so the record says *how big* the worst excursion
is and *nothing* about **when** it happens, **which bit** carries it, or
whether the code was still **settling** at that instant. This script is the
missing readout: it re-composes exactly the deck `sim/run_corners.py` would
compose for one PVT point (same `sim/harness` code path, same PDK
resolution, same corner sections, same committed testbench text), prints the
code register timepoint by timepoint, and then reports, per conversion:

  * the **instantaneous** worst `|code - exp|` inside the `drdy` window --
    the quantity `meas ... MAX` takes its maximum over;
  * the **settled** `|code - exp|` at the END of the same window, after the
    output register has finished updating -- the quantity a reader means by
    "did this conversion convert correctly";
  * the **register settling time**: how long after `drdy` crosses mid-rail
    the last `c<i>` bit stops moving.

Those three numbers separate the two readings of a large `abs_err_*`:

  instantaneous large + settled zero  -> the register was caught MID-UPDATE
                                          by the measurement's own `drdy`
                                          gate; the conversion is correct.
  instantaneous large + settled large -> the conversion really is wrong.

It writes nothing under `sim/<slug>/records|corners|netlist-snapshots/` --
it is a debugging instrument, not an evidence writer. Only
`sim/run_corners.py` writes evidence.

## Usage

    # the worst point of the grid (512 LSB), full ratified window
    python3 design/sar-logic/flow/probe_code_readout.py \
        sar-logic-timing-gates-ok --corner sf --temp 125 --vdd 3.30

    # a cheap cut: the first conversion only (the 1.125 us excursion that
    # 8 of the 10 failing points report)
    python3 design/sar-logic/flow/probe_code_readout.py \
        sar-logic-timing-gates-ok --corner ss --temp 125 --vdd 3.63 \
        --until 1.3u

    # per-bit detail around the worst instant
    python3 design/sar-logic/flow/probe_code_readout.py \
        sar-logic-timing-gates-ok --corner sf --temp 125 --vdd 3.30 --bits

    # the `tie` loop, whose reference code is the constant 512 rather than
    # a `tie_exp` node (issue #337)
    python3 design/sar-logic/flow/probe_code_readout.py \
        sar-logic-timing-gates-tie --corner tt --temp -40 --vdd 3.63 --bits

    # issue #910's E1 load-swap A/B, re-runnable as a flag (issue #913):
    # the composed deck + one extracted ADC_TGATE per CDAC control leg
    # (the DR-0056 gate-load model). Since DR-0056 (issue #1319) the
    # committed functional-gates deck carries this load itself, so the
    # flag needs an UNLOADED deck named with --netlist (the probe refuses
    # an already-loaded one). The pre-DR-0056 deck is reproducible from git:
    git show c2fe001e:sim/sar-logic-functional-gates/testbench/tb_sar_logic_functional_gates.spice \
        > /tmp/unloaded_functional_gates.spice
    python3 design/sar-logic/flow/probe_code_readout.py \
        sar-logic-functional-gates --tag df --corner ss --temp -40 \
        --vdd 3.30 --until 4.2u --netlist /tmp/unloaded_functional_gates.spice \
        --tgate-load layout/adc-top/parasitics/reports/20261117-165510-3a3d361/adc_tgate.para.spice

`--until` shortens the transient stop time only; it never touches the
committed testbench, the manifest, or any bound. `--tag` selects the loop
when a deck carries more than one (the five-loop parent, or the functional
deck's `se`/`df`).

## Probing below the DUT top level (`--nodes`, issue #911)

Every net in the composed hierarchy is reachable through `--nodes`,
including nets declared INSIDE a cell `.subckt` (the `dffq_1` flop's
`net0..net8`, a gate's `net_0`/`net_1`): ngspice names such a vector by
the instance path AS WRITTEN IN THE NETLIST, dot-separated from the deck
top level. In the functional-gates deck the `df` DUT is instance `xdf`
of `sar_ctrl_a` and the `q4` flop is instance `X_214_` of
`gf180mcu_fd_sc_mcu7t5v0__dffq_1`, so its master-latch net is

    python3 design/sar-logic/flow/probe_code_readout.py \
        sar-logic-functional-gates --tag df --corner tt \
        --nodes xdf.x_214_.net4

(verified on ngspice-47, tt/27C/3.30V: the net reads out). Two rules the
first attempt at this (the #910 investigation, which concluded these
nets were unreachable) got wrong, recorded so they are not re-derived:

  * the FULL instance name is part of the path -- `x_214_`, with the
    underscore between `x` and `204`, not `x214_`;
  * a wrong name does NOT error at `save` time; the run completes and
    only the `print` warns `vector ... is not available or has zero
    length`. Names are case-folded (`XDF.X_214_.NET4` reads the same
    vector).

Each `--nodes` expression prints its own table, so one unresolvable
name cannot empty the others': it is reported by name (with the ngspice
warning and the naming rule above) and the run ends with a nonzero exit
instead of silently printing nothing.

## Decks whose reference code is a constant, not a node (issue #337)

Every ramped loop (`ok`/`lt`/`xl`/`bad`, `se`/`df`) carries its own
`b<tag>exp <tag>_exp` B-source, and the readout reads it. The `tie` loop
does not: its input is pinned on the free-MSB threshold for the whole run,
so its manifest measures `abs(v(tie_code) - 512)` against the literal
mid-scale code (`btiedev` in `design/sar-logic/gen_sar_logic.py`) and no
`tie_exp` node exists. When the composed deck has no `<tag>_exp`, this probe
adds a **probe-only** `b<tag>exp <tag>_exp 0 V = <const>` to its own
temporary deck — 512 by default for `tie`, `--exp-const` otherwise — so
`exp`, `settled |err|` and the guard sweep below mean exactly what
`tie_code_deviation` means. It is emitted into the throwaway deck alongside
`--ic-eng-zero`'s `.ic` lines and writes nothing: no testbench, no manifest,
no bound changes.

`--tol` is the deviation a conversion is still counted "wrong" at in the
guard sweep. It defaults to the deck's own bound — 1.0 LSB for `tie`
(`tie_code_deviation`: on an exact tie either adjacent code is correct),
0.5 LSB for every other loop — and the value in force is printed with the
table.

## What it measured (issue #320, `sar-logic-timing-gates-ok`)

    probe_code_readout.py sar-logic-timing-gates-ok \
        --corner sf --temp 125 --vdd 3.30 --bits
    -> conv #1: exp 507, settled code 479  (28 LSB -- a REAL wrong code)
       conv #2..#8: settled error 0 at every one
       conv #6: inst max 512 LSB, settled 0  (the 511->512 major carry,
                caught 0 s after the drdy rise, register settling 0.186 ns)
       guard sweep: 0.00 ns -> 512 LSB / 8 conversions flagged
                    0.25 ns ->  28 LSB / 1 conversion  flagged

Two mechanisms, neither of them the setup-time violation issue #320
hypothesised: the first conversion after power-up is genuinely invalid
(`start` seeds the `ph` ring and not the `eng`/`q`/`c` registers, so
conversion 1 searches against arbitrary already-engaged weights), and the
manifest's `drdy`-gated comparison samples the output register inside its
own clk->Q window. Full root cause, the 45-point correlation, the
`--ic-eng-zero` A/B and STA's verdict:
`sim/sar-logic-timing-gates-ok/investigations/20260919-issue-320-first-conversion-and-decode-transient.md`.
Disposition: `spec/decision-records/DR-0031-power-up-first-conversion-validity.md`.
"""

from __future__ import annotations

import argparse
import re
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "sim"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from harness import corners as C  # noqa: E402
from harness import pdk as P  # noqa: E402
from harness import runner as R  # noqa: E402
from harness import testbench as T  # noqa: E402
from gen_sar_ctrl_gates_tb import (  # noqa: E402
    TGATE_LEAF_SHA256,
    TGATE_MODEL,
    TGATE_PINS,
    _driver_subckt_text,
    _tgate_subckt_text,
)
from flow_env import sha256  # noqa: E402
from probe_common import (  # noqa: E402  (issue #973: shared probe harness)
    _LOOP_BANNER_RE,
    add_pvt_args,
    add_workspace_args,
    build_control_block,
    classify_run,
    parse_section_tables,
    resolve_workspace,
    run_deck,
)

#: Loop tags per deck, used only as a fallback when the composed testbench
#: carries no `* ---- loop <tag> ----` banners.
EXPERIMENTS = {
    "sar-logic-timing-gates": ("ok", "lt", "xl", "bad", "tie"),
    "sar-logic-timing-gates-ok": ("ok",),
    "sar-logic-timing-gates-lt": ("lt",),
    "sar-logic-timing-gates-xl": ("xl",),
    "sar-logic-timing-gates-bad": ("bad",),
    "sar-logic-timing-gates-tie": ("tie",),
    "sar-logic-timing": ("ok", "lt", "xl", "bad", "tie"),
    "sar-logic-functional-gates": ("se", "df"),
    "sar-logic-functional": ("se", "df"),
}

_SECTION = "---READOUT"

#: The ten code-register outputs, MSB first, as `_loop` names them.
BITS = tuple(f"c{i}" for i in range(9, -1, -1))

#: The nine `engaged` flags inside the DUT, MSB weight first. `sar_ctrl.v`
#: clears them only at `endconv = ph[13]` -- `start` does NOT -- so their
#: POWER-UP value is carried through the whole of the first conversion's
#: sample and bit trials. `--ic-eng-zero` overrides exactly these.
ENG = tuple(f"eng{i}" for i in range(9, 0, -1))

#: Settling guards swept by the summary table: how long after `drdy`
#: crosses mid-rail the code comparison is suppressed. 0 ns is the
#: committed `b<tag>err` gate.
GUARDS_NS = (0.0, 0.25, 0.5, 1.0, 2.0, 5.0)

#: Loops whose reference code is a CONSTANT rather than a `<tag>_exp` node,
#: and what that constant is. `tie`'s input is pinned on the free-MSB
#: threshold for the whole run, so `btiedev` measures `abs(code - 512)`
#: against the literal mid-scale code (`gen_sar_logic.py`, `_loop("tie")`).
#: `--exp-const` overrides; any other exp-less loop must pass it explicitly.
EXP_CONST_BY_TAG: dict[str, float] = {"tie": 512.0}

#: Per-loop default for `--tol`, the deviation at which the guard sweep
#: still counts a conversion wrong: each deck's own committed bound.
#: `tie_code_deviation` is `max 1.0` (either adjacent code answers an exact
#: tie); every other code-error check is the +-0.5 LSB `abs_err_*`/`err_*`.
TOL_BY_TAG: dict[str, float] = {"tie": 1.0}
DEFAULT_TOL = 0.5

#: A top-level B-source emitting `<name>` -- how the composed deck declares
#: `<tag>_exp` when the loop has none of its own.
_EXP_SOURCE_RE = r"(?m)^\S+\s+{name}\s+0\s+V\s*="

#: The CDAC-array control-leg families the DUT drives, as the committed
#: testbench names them (`<tag>_rel_n_<w>`, `<tag>_sel_hi_n_<w>`,
#: `<tag>_sel_lo_n_<w>`, each in an `_n` nfet-gate and `_p` pfet-gate
#: leg), and the nine bit weights -- the legs the real CDAC bit cell
#: (`design/cdac/cdac_array.sch`) loads with one transmission gate each.
TGATE_LEGS = ("rel_n", "sel_hi_n", "sel_lo_n")
TGATE_WEIGHTS = (256, 128, 64, 32, 16, 8, 4, 2, 1)


#: The `print`-time shape of the warning ngspice emits for a `--nodes`
#: expression that resolved to no vector (a wrong hierarchical name does
#: NOT error at `save` time -- the run completes and only the print
#: warns; verified on ngspice-47, issue #911).
_CHECKVALID_RE = re.compile(
    r"Warning from checkvalid: (?P<warning>vector (?P<vec>\S+) "
    r"is not available or has zero length)"
)


def _vwrap(node: str) -> str:
    """A `--nodes` expression as it appears inside `v(...)`."""
    return node if node.startswith("v(") else f"v({node})"


def _control(tb: T.Testbench, tag: str, until: str | None,
             bits: bool, analog: bool,
             extra_nodes: list[str] | None = None) -> list[str]:
    """Our own control block: the manifest's `meas` lines are replaced by a
    raw print of the readout nodes, so nothing here can be mistaken for a
    scored measurement.

    Each `--nodes` expression gets its OWN `echo`/`print` pair (table
    `extra<k>`): ngspice kills a whole `print` when any one name on it is
    unresolvable (issue #911), so grouping them would let one bad name
    silently empty every extra table. The `.control` shell itself is
    `probe_common.build_control_block` (issue #973), byte-identical to the
    convergence probe's.
    """
    core = [f"v({tag}_drdy)", f"v({tag}_code)", f"v({tag}_exp)"]
    bitv = [f"v({tag}_{b})" for b in BITS]
    anav = ["v(clk)", f"v({tag}_topp)", f"v({tag}_topn)", f"v({tag}_cmpo)"]
    xtra = [_vwrap(n) for n in (extra_nodes or [])]
    save = core + (bitv if bits else []) + (anav if analog else []) + xtra
    prints: list[tuple[str, str]] = [
        ("core", " ".join(core))]
    if bits:
        prints.append(("bits", " ".join(bitv)))
    if analog:
        prints.append(("analog", " ".join(anav)))
    prints += [(f"extra{k}", node) for k, node in enumerate(xtra)]
    return build_control_block(tb, until=until, section=_SECTION,
                               prints=prints, save=save)


def _has_exp_node(netlist_text: str, tag: str) -> bool:
    """Does this deck drive `<tag>_exp` itself?

    True for every ramped loop (`b<tag>exp` is emitted next to `b<tag>err`),
    False for `tie`, whose reference code is the literal 512 inside
    `btiedev` and which therefore has no such node to read.
    """
    return re.search(_EXP_SOURCE_RE.format(name=re.escape(f"{tag}_exp")),
                     netlist_text) is not None


def _exp_source(tag: str, value: float) -> str:
    """The probe-only B-source that stands in for a missing `<tag>_exp`.

    Emitted into the THROWAWAY deck only, next to `--ic-eng-zero`'s `.ic`
    lines -- the committed testbench, the manifest and every bound are
    untouched.
    """
    return (f"\n* probe-only expected-code reference (issue #337): this "
            f"loop\n* has no {tag}_exp node, its manifest measures against "
            f"a constant.\n* Written to this temporary deck only -- nothing "
            f"committed changes.\n"
            f"b{tag}exp {tag}_exp 0 V = {value:g}\n")


def _tgate_nets(tag: str) -> list[str]:
    """Every gate net `--tgate-load` wires: `<tag>_<leg>_<w><n|p>`."""
    return [f"{tag}_{leg}_{w}{pol}"
            for leg in TGATE_LEGS for w in TGATE_WEIGHTS
            for pol in ("n", "p")]


def _top_level_devices(text: str) -> set[str]:
    """Lower-cased names of the devices a deck defines at TOP LEVEL.

    Device names are only global outside a `.subckt`: an instance named
    `Xtg_*` inside a cell is scoped to it and cannot collide with the
    load's, so lines between `.subckt` and its `.ends` are skipped. Leading
    whitespace is insignificant to ngspice, `*` lines are comments and `+`
    lines continue the previous card, so none of those start a device.
    """
    return {line.split(None, 1)[0].lower()
            for line in _top_level_lines(text)
            if line[0] not in ".+"}


def _strip_inline_comment(line: str) -> str:
    """`line` without ngspice's inline comment (`;`, or a spaced `$`/`//`)."""
    return re.split(r";|(?:^|\s)(?:\$|//)", line, maxsplit=1)[0]


def _top_level_lines(text: str) -> list[str]:
    """The stripped, comment-free lines of `text` outside every `.subckt`
    (`.subckt`/`.ends` cards excluded; `+` continuations kept)."""
    lines: list[str] = []
    depth = 0
    for raw in text.splitlines():
        line = _strip_inline_comment(raw).strip()
        if not line or line[0] == "*":
            continue
        word = line.split(None, 1)[0].lower()
        if word == ".subckt":
            depth += 1
        elif word == ".ends":
            depth = max(depth - 1, 0)
        elif depth == 0:
            lines.append(line)
    return lines


def _tgate_load_devices(tag: str) -> set[str]:
    """Top-level device names (lower-cased) that mean `<tag>`'s legs cannot
    take the load: one `Xtg_*`/`Xdrv_*` per leg net (the deck already
    carries it) and the probe's own wrapper instance. The load's tie sources
    sit inside `TGATE_WRAPPER`, so a deck's `vgcm`/`vsubsrc` is no clash."""
    return {f"x{TGATE_WRAPPER}_{tag}"} | {
        f"{kind}_{net}".lower() for kind in ("xtg", "xdrv")
        for net in _tgate_nets(tag)}


def _global_nodes(text: str) -> set[str]:
    """Every node `text` declares `.global`, lower-cased, at any depth
    (`+` continuations included)."""
    names: set[str] = set()
    in_global = False
    for raw in text.splitlines():
        words = _strip_inline_comment(raw).strip().lower().split()
        if not words or words[0].startswith("*"):
            continue
        if words[0].startswith("+"):
            words = [words[0][1:], *words[1:]]
        else:
            in_global = words[0] == ".global"
            words = words[1:]
        if in_global:
            names.update(w for w in words if w)
    return names


def _load_nodes(load: str) -> set[str]:
    """Every node name used inside the load's subcircuits, lower-cased:
    their ports and their device terminals (`R`/`C`/`V` cards have two; an
    `X` card's last bare word is the subcircuit it instantiates)."""
    nodes: set[str] = set()
    depth = 0
    for line in load.lower().splitlines():
        words = [w for w in line.split() if "=" not in w]
        if not words or words[0][0] in "*+":
            continue
        if words[0] == ".subckt":
            depth += 1
            nodes.update(words[2:])
        elif words[0] == ".ends":
            depth -= 1
        elif depth:
            nodes.update(words[1:-1] if words[0][0] == "x" else words[1:3])
    return nodes


def _check_tgate_globals(netlist_text: str, load: str, tag: str) -> None:
    """Refuse a deck whose `.global` cards would rewire the load.

    ngspice resolves a `.global` name to the deck-wide node even where a
    subcircuit declares it as a port, so `.global vsubs` moves every
    extracted NMOS body off the load's ground tie and still completes.
    `vdd_gate`, the DUT supply, is the one global the load relies on.
    """
    declared = _global_nodes(netlist_text)
    private = _load_nodes(load) - {"0", "vdd_gate"} - {
        n.lower() for n in _tgate_nets(tag)}
    clash = sorted(declared & private)
    if clash:
        raise SystemExit(
            f"--tgate-load: the deck declares .global {', '.join(clash)}, "
            f"which would rewire nodes inside the load")


#: The probe's own name for its `adc_drv` copy. A deck may already declare
#: an `adc_drv` (with any pin order), and ngspice keeps the first definition.
TGATE_DRIVER = "tgload_adc_drv"

#: The subcircuit the whole load sits in, so its internal nodes are private:
#: the deck's cards cannot drive them, and they cannot reach into its cells.
TGATE_WRAPPER = "tgload"


def _tgate_driver_text() -> str:
    """The design's `adc_drv` block, renamed to `TGATE_DRIVER`."""
    head, *body = _driver_subckt_text().splitlines()
    words = head.split()
    words[1] = TGATE_DRIVER
    tail = [f".ends {TGATE_DRIVER}" if l.lower().startswith(".ends") else l
            for l in body]
    return "\n".join([" ".join(words), *tail])


def _subckt_names(text: str) -> set[str]:
    """Every `.subckt` name `text` declares, lower-cased (ngspice folds
    case)."""
    return {m.lower() for m in
            re.findall(r"(?im)^[ \t]*\.subckt[ \t]+(\S+)", text)}


def _check_tgate_leaf(para: Path) -> None:
    """Refuse a `--tgate-load` file that is not the pinned extracted leaf.

    Only that content is supported (DR-0056 Decision 2): another netlist can
    carry pin orders, `.global` cards or relative `.include`s that change
    meaning once composed into the probe deck, and ngspice still completes.
    """
    digest = sha256(para)
    if digest != TGATE_LEAF_SHA256:
        raise SystemExit(
            f"--tgate-load: {para} sha256 {digest} is not the pinned "
            f"{TGATE_MODEL} leaf {TGATE_LEAF_SHA256}; other netlists are "
            f"not supported")


def _tgate_load(tag: str, para: Path) -> str:
    """The probe-only CDAC control-leg load for one loop's legs.

    Per control-leg family, bit weight and array side (3 x 9 x 2 = 54), as
    `design/adc-top/adc_top.spice`'s `adc_cdac_cell` wires a leg: a local
    `adc_drv` inverter on the active-high select, and one extracted
    `ADC_TGATE` with `gn` on the select and `gp` on the inverter's output.
    The `p`/`n` suffix of a leg net names the array side. `vdd` sits on the
    DUT supply `vdd_gate`, both channel terminals on one common mid-rail
    node the probe never switches, `vsubs` grounded. All of it sits in one
    subcircuit whose only ports are the leg nets. Emitted into the
    THROWAWAY deck only -- the committed testbench, the manifest and every
    bound are untouched.
    """
    _check_tgate_leaf(para)
    nets = _tgate_nets(tag)
    ports = " ".join(nets)
    lines = [
        "* --tgate-load (issue #913, this run only): one local adc_drv and",
        f"* one extracted ADC_TGATE per CDAC control leg ({tag} loop, 54 legs),",
        "* channels parked on a mid-rail node the probe never switches.",
        f"* leaf: {para.resolve()}",
        *_tgate_subckt_text().splitlines(),
        *_tgate_driver_text().splitlines(),
        f".subckt {TGATE_WRAPPER} {ports}",
        "vgcm tgload_vcm 0 dc {vdd_val/2}",
        "vsubsrc tgload_vsubs 0 dc 0",
    ]
    for net in nets:
        gp = f"tgload_gp_{net}"
        lines.append(f"Xdrv_{net} {net} {gp} vdd_gate 0 {TGATE_DRIVER}")
        pins = {"gn": net, "gp": gp, "vdd": "vdd_gate", "vin": "tgload_vcm",
                "vout": "tgload_vcm", "vsubs": "tgload_vsubs"}
        lines.append(f"Xtg_{net} " + " ".join(pins[p] for p in TGATE_PINS)
                     + f" {TGATE_MODEL}")
    lines += [f".ends {TGATE_WRAPPER}",
              f"X{TGATE_WRAPPER}_{tag} {ports} {TGATE_WRAPPER}"]
    return "\n".join(lines) + "\n"


def _tables(out: str) -> dict[str, list[tuple[float, ...]]]:
    """Parse every `---READOUT` table in the log into numeric rows.

    The parser is `probe_common.parse_section_tables` (issue #973), shared
    byte-for-byte with the convergence probe's `---PROBE` tables -- the two
    used to carry duplicate copies until they drifted.
    """
    return parse_section_tables(out, _SECTION)


def _extra_report(tables: dict[str, list[tuple[float, ...]]],
                  nodes: list[str], out: str
                  ) -> tuple[list[str], list[str]]:
    """Per-`--nodes`-name status lines, plus the unresolvable raw names.

    A name that produced a table reports its timepoint count; a name that
    did not reports ngspice's own `checkvalid` warning for it (matched
    case-insensitively -- ngspice folds netlist names) so the diagnostic
    names the exact expression that failed, never a silent empty table
    (issue #911).
    """
    warnings = {f"v({m['vec'].lower()})": m["warning"]
                for m in _CHECKVALID_RE.finditer(out)}
    lines = ["extra node readout (raw --nodes, one table per name):"]
    unresolved: list[str] = []
    for k, raw in enumerate(nodes):
        expr = _vwrap(raw)
        rows = tables.get(f"extra{k}", [])
        if rows:
            lines.append(f"  {expr}: {len(rows)} timepoints")
            continue
        unresolved.append(raw)
        warning = warnings.get(expr.lower())
        why = (f'ngspice: "{warning}"' if warning
               else "ngspice printed no table for this name")
        lines.append(f"  {expr}: NO TABLE -- {why}")
    if unresolved:
        lines.append("  a node inside a cell .subckt is named by its instance "
                     "path AS WRITTEN IN THE")
        lines.append("  NETLIST, dot-separated from the deck top level "
                     "(ngspice case-folds names): the df")
        lines.append("  DUT is xdf of sar_ctrl_a, its q4 flop is X_214_ of "
                     "gf180mcu_fd_sc_mcu7t5v0__dffq_1, so its")
        lines.append("  master-latch net is xdf.x_214_.net4 -- the underscore "
                     "in x_214_ is part of the name.")
    return lines, unresolved


#: `--ring`: a != 1 popcount run must exceed this to be listed (a sub-ns
#: transition glitch is not a ring fault); the printed label says "5 ns".
RING_RUN_MIN_S = 5e-9
#: `--ring`: at most this many long runs are listed (the count is complete).
RING_RUNS_SHOWN = 12

#: `--ring` ph[k] -> synthesizer alias, when the flop net is not `ph_<k>`.
#: Mirrors design/sar-logic/rtl/sar_ctrl.v (arm9..arm1 = ph[4]..ph[12],
#: endconv = ph[13]); a structural test pins it to the RTL.
RING_ALIAS = {4: "arm9", 5: "arm8", 6: "arm7", 7: "arm6", 8: "arm5",
              9: "arm4", 10: "arm3", 11: "arm2", 12: "arm1", 13: "endconv"}


def _ring_report(tables: dict[str, list[tuple[float, ...]]],
                 core_rows: list[tuple[float, ...]], first: int,
                 vth: float) -> list[str]:
    """Ring popcount from the 15 `--ring` node tables plus the drdy column
    of the core table (ph[15]). Each table is a separate ngspice `print`, so
    rows are paired by index (same accepted-timepoint grid for every print).
    """
    cols = [tables[f"extra{first + k}"] for k in range(15)]
    n = min([len(c) for c in cols] + [len(core_rows)])
    counts = [sum(1 for c in cols if c[i][1] > vth)
              + (1 if core_rows[i][1] > vth else 0) for i in range(n)]
    # score from the first conversion's drdy RISE on (a low -> high edge, not
    # merely the first sample that is high): before that the power-up `start`
    # pulse is still seeding an arbitrary initial state. A deck that comes up
    # with drdy already above vth at t=0 has no rise at index 0, so that
    # leading high stretch is excluded too and every corner is scored from
    # the same kind of anchor.
    seen = next((i for i in range(1, n)
                 if core_rows[i][1] > vth >= core_rows[i - 1][1]), None)
    if seen is None:
        return ["ring: drdy never rose -- no conversion completed (ring "
                "dead or stalled before the first drdy)"]
    tail = counts[seen:]
    bad = [i for i, c in enumerate(tail) if c != 1]
    # ignore sub-clock transition glitches: a run counts as long only if it
    # exceeds RING_RUN_MIN_S (5 ns, ~0.08 of the 62.5 ns clock period);
    # report both the raw counts and the longest bad run in seconds.
    longest = 0.0
    run0 = None
    runs: list[tuple[float, float, int]] = []   # (start s, length s, peak)
    peak = 0
    for i, c in enumerate(tail):
        t = core_rows[seen + i][0]
        if c != 1 and run0 is None:
            run0, peak = t, c
        if c != 1:
            peak = max(peak, c)
        if c == 1 and run0 is not None:
            longest = max(longest, t - run0)
            runs.append((run0, t - run0, peak))
            run0 = None
    if run0 is not None:
        t = core_rows[seen + len(tail) - 1][0]
        longest = max(longest, t - run0)
        runs.append((run0, t - run0, peak))
    long_runs = [r for r in runs if r[1] > RING_RUN_MIN_S]
    hist: dict[int, int] = {}
    for c in tail:
        hist[c] = hist.get(c, 0) + 1
    return [f"ring popcount (ph[15:0], {len(tail)} timepoints scored from "
            f"first drdy rise at index {seen}, t={core_rows[seen][0]*1e9:.1f}"
            f" ns, of {n} accepted): min {min(tail)} max {max(tail)}; timepoints with "
            f"popcount != 1: {len(bad)}; longest != 1 run "
            f"{longest * 1e9:.2f} ns; histogram "
            f"{dict(sorted(hist.items()))}",
            f"ring popcount != 1 runs longer than 5 ns: {len(long_runs)}"
            + "".join(f"\n  t={a*1e9:.1f} ns len={b*1e9:.1f} ns peak={c}"
                      for a, b, c in long_runs[:RING_RUNS_SHOWN])
            + (f"\n  (first {RING_RUNS_SHOWN} of {len(long_runs)} shown)"
               if len(long_runs) > RING_RUNS_SHOWN else "")]


def _windows(rows: list[tuple[float, ...]], vth: float
             ) -> list[tuple[int, int]]:
    """Index ranges [i0, i1] of each contiguous run of `drdy > vth`."""
    spans: list[tuple[int, int]] = []
    start: int | None = None
    for i, row in enumerate(rows):
        high = row[1] > vth
        if high and start is None:
            start = i
        elif not high and start is not None:
            spans.append((start, i - 1))
            start = None
    if start is not None:
        spans.append((start, len(rows) - 1))
    return spans


def _settle_time(bit_rows: list[tuple[float, ...]], t0: float, t1: float,
                 vth: float) -> float | None:
    """Last time in (t0, t1] at which ANY `c<i>` crosses `vth`, minus t0."""
    last: float | None = None
    prev: tuple[float, ...] | None = None
    for row in bit_rows:
        if prev is not None and t0 <= row[0] <= t1:
            for a, b in zip(prev[1:], row[1:]):
                if (a > vth) != (b > vth):
                    last = row[0]
                    break
        prev = row
    return None if last is None else last - t0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("experiment", choices=sorted(EXPERIMENTS))
    p.add_argument("--netlist", type=Path, metavar="FRAGMENT",
                   help="use this testbench fragment with the selected "
                        "experiment's manifest for a probe A/B")
    p.add_argument("--tag", default=None,
                   help="loop tag to read out (default: the deck's first)")
    add_pvt_args(p, until_example="1.3u")
    p.add_argument("--bits", action="store_true",
                   help="also read out c9..c0 individually and report the "
                        "output register's settling time per conversion")
    p.add_argument("--analog", action="store_true",
                   help="also read out clk and the comparator's own inputs "
                        "and output, so a wrong bit can be attributed to the "
                        "decision (topp-topn had the wrong sign) or to its "
                        "capture (the sign was right but arrived late)")
    p.add_argument("--trials", metavar="T0,T1",
                   help="with --analog, dump every accepted timepoint in the "
                        "window [T0,T1] seconds -- the bit-trial detail")
    p.add_argument("--ic-eng-zero", action="store_true",
                   help="A/B knob: add `.ic v(x<tag>.eng<i>)=0` for all nine "
                        "engaged flags, i.e. start the run from the state a "
                        "power-on reset would leave them in. Writes NOTHING "
                        "-- neither the RTL, the netlist, the testbench nor "
                        "any bound changes; this only answers whether the "
                        "power-up value of those flags is what corrupts the "
                        "first conversion")
    p.add_argument("--ring", action="store_true",
                   help="read out the sequencer's 16 one-hot phase nets "
                        "(ph[15:0], issue #854) and report the ring's "
                        "popcount: min/max over the run and the number of "
                        "sampled timepoints after the first drdy at which "
                        "it is not exactly 1. ph[4..12] are the arm9..arm1 "
                        "nets, ph[13] is endconv, ph[15] is the deck's "
                        "<tag>_drdy; ph[14], ph[0..3] are their own nets. "
                        "Probe-only readout; writes nothing")
    p.add_argument("--tgate-load", default=None, metavar="PARA.SPICE",
                   help="A/B knob (issue #910's E1, issue #913): append one "
                        "local adc_drv and one extracted ADC_TGATE per "
                        "CDAC-array control leg and array side (rel/hi/lo x 9 "
                        "weights x p/n, 54 legs) from the pinned parasitic "
                        "leaf (any other content is refused), gn on the <tag>_<leg>_<w><p|n> select, gp on "
                        "the inverter output, vdd pin on vdd_gate, "
                        "channels parked on a private mid-rail node, vsubs "
                        "grounded -- the DR-0056 gate-load model (unfolded "
                        "leaf, channels parked, no select-routing RC), not "
                        "the implemented cell's post-P&R load. Since "
                        "DR-0056 the committed functional-gates deck "
                        "carries this load itself: pass --netlist an "
                        "unloaded fragment, or the legs get it twice. "
                        "Writes NOTHING; this only answers what the control "
                        "legs' ringing looks like into that load")
    p.add_argument("--exp-const", type=float, default=None, metavar="CODE",
                   help="reference code for a loop that has no <tag>_exp "
                        "node of its own (the `tie` loop measures against "
                        "the literal 512). Adds a probe-only B-source to "
                        "THIS run's deck; writes nothing")
    p.add_argument("--tol", type=float, default=None, metavar="LSB",
                   help="deviation at which the guard sweep still counts a "
                        "conversion wrong (default: the deck's own bound -- "
                        "1.0 LSB for `tie`, 0.5 LSB otherwise)")
    p.add_argument("--nodes", default=None,
                   help="comma-separated extra node expressions to save and "
                        "print as per-node raw timepoint tables, e.g. "
                        "xse.ph_0 or xdf.x_214_.net4 -- names are used "
                        "verbatim inside v(...). A node inside a cell "
                        ".subckt is named by its instance path AS WRITTEN "
                        "IN THE NETLIST, dot-separated from the deck top "
                        "level (ngspice case-folds names): the df DUT is "
                        "xdf of sar_ctrl_a, its q4 flop is X_214_ of "
                        "gf180mcu_fd_sc_mcu7t5v0__dffq_1, so its "
                        "master-latch net is xdf.x_214_.net4 (the "
                        "underscore in x_214_ is part of the name). Each "
                        "name prints its own table; an unresolvable one is "
                        "reported by name and exits nonzero instead of "
                        "silently printing nothing. Probe-only readout; "
                        "writes nothing")
    p.add_argument("--rows", type=int, default=0, metavar="N",
                   help="print the N raw timepoints around each conversion's "
                        "worst instant (0 = none, the default)")
    add_workspace_args(p, timeout=86400)
    args = p.parse_args(argv)

    tb = T.load(REPO / "sim" / args.experiment)
    if args.netlist is not None:
        if not args.netlist.is_file():
            p.error(f"--netlist: no such file: {args.netlist}")
        tb.netlist = args.netlist.resolve()
        T.validate_netlist(tb)
        print(f"netlist : {tb.netlist}")
    nodes = [n.strip() for n in args.nodes.split(",")] if args.nodes else []
    n_user_nodes = len(nodes)
    point = C.PvtPoint(corner=C.CORNERS[args.corner], temp_c=args.temp,
                       vdd=args.vdd)
    netlist_text = Path(tb.netlist).read_text()
    tags = tuple(m["tag"] for m in _LOOP_BANNER_RE.finditer(netlist_text)) \
        or EXPERIMENTS[args.experiment]
    tag = args.tag or tags[0]
    if tag not in tags:
        raise SystemExit(f"--tag {tag!r} not in this deck's loops: {tags}")
    if args.ring:
        # ph[4..12] = arm9..arm1, ph[13] = endconv when the synthesizer
        # aliased them; otherwise the flop net is its own `ph_<k>`.
        alias = RING_ALIAS
        for k in range(15):
            nm = f"ph_{k}"
            if k in alias and not re.search(rf"\b{nm}\b", netlist_text):
                nm = alias[k]
            nodes.append(f"x{tag}.{nm}")
    vth = args.vdd / 2.0
    tol = args.tol if args.tol is not None else TOL_BY_TAG.get(tag,
                                                               DEFAULT_TOL)
    exp_const: float | None = None
    if not _has_exp_node(netlist_text, tag):
        exp_const = args.exp_const if args.exp_const is not None \
            else EXP_CONST_BY_TAG.get(tag)
        if exp_const is None:
            raise SystemExit(
                f"loop {tag!r} has no {tag}_exp node in "
                f"{tb.netlist} and no default reference code is known for "
                f"it -- pass --exp-const <code> (the value this loop's "
                f"manifest measures |code - exp| against)")
    elif args.exp_const is not None:
        raise SystemExit(
            f"--exp-const would shadow this deck's own {tag}_exp node; "
            f"the loop already carries a reference code")

    tgate_para: Path | None = None
    if args.tgate_load is not None:
        tgate_para = Path(args.tgate_load)
        if not tgate_para.is_file():
            raise SystemExit(f"--tgate-load: no such file: {tgate_para}")
        _check_tgate_leaf(tgate_para)
        missing = [n for n in _tgate_nets(tag)
                   if not re.search(rf"\b{re.escape(n)}\b", netlist_text)]
        if missing:
            raise SystemExit(
                f"--tgate-load: {len(missing)} of the CDAC control legs "
                f"this flag wires are missing from {tb.netlist} (first: "
                f"{missing[0]}) -- the <{tag}> loop does not carry the "
                f"array's leg nets")
        clash = sorted(_top_level_devices(netlist_text)
                       & _tgate_load_devices(tag))
        if clash:
            raise SystemExit(
                f"--tgate-load: {tb.netlist} already carries top-level "
                f"device(s) the CDAC control-leg load would add again "
                f"({len(clash)}, first: {clash[0]}; the committed "
                f"functional-gates deck carries the whole load since "
                f"DR-0056) -- ngspice bails out on a duplicate device. "
                f"Pass --netlist an UNLOADED deck (e.g. the one at "
                f"c2fe001e)")
        # ngspice keeps the FIRST definition of a redeclared subckt and
        # only warns, so the load would run on the deck's model instead.
        redefined = sorted(
            _subckt_names(netlist_text)
            & (_subckt_names(_tgate_driver_text())
               | {TGATE_MODEL.lower(), TGATE_WRAPPER}))
        if redefined:
            raise SystemExit(
                f"--tgate-load: {tb.netlist} already declares .subckt "
                f"{', '.join(redefined)}, which the CDAC control-leg load "
                f"defines itself -- ngspice would ignore the load's "
                f"definition and report on the deck's")
        if not re.search(r"(?m)^\.global vdd_gate$", netlist_text):
            raise SystemExit(
                "--tgate-load: this deck has no .global vdd_gate supply "
                "node to tie the T-gate vdd pin to")
        _check_tgate_globals(netlist_text, _tgate_load(tag, tgate_para), tag)


    with tempfile.TemporaryDirectory() as tmp:
        # Resolved ABSOLUTE (issue #973 drift bug 1): ngspice runs with
        # `cwd=work`, so a relative `--keep` used to hand it a deck path it
        # resolved a second time against the keep directory itself -- "No
        # such file or directory", then `no readout table` -- while the deck
        # sat right there. See `probe_common.resolve_workspace`.
        work = resolve_workspace(args.keep, tmp)
        work.mkdir(parents=True, exist_ok=True)
        deck = R.compose_deck(tb, P.find_pdk(), point, num_threads=1)
        head = deck[: deck.index(".control")]
        if exp_const is not None:
            head += _exp_source(tag, exp_const)
            print(f"exp     : {tag}_exp = {exp_const:g} (constant reference "
                  f"code; this deck drives no {tag}_exp node, writes "
                  f"nothing)")
        if args.ic_eng_zero:
            head += "\n* --ic-eng-zero (issue #320 A/B, this run only)\n"
            head += "".join(f".ic v(x{tag}.{e})=0\n" for e in ENG)
            print("--ic-eng-zero: " + ", ".join(f"x{tag}.{e}" for e in ENG)
                  + " forced to 0 in the operating point (writes nothing)")
        if tgate_para is not None:
            head += _tgate_load(tag, tgate_para)
            print(f"--tgate-load: 54 extracted ADC_TGATE instances (each with its adc_drv) on the "
                  f"{tag} control legs, leaf {tgate_para} (writes nothing)")

        deck = head + "\n".join(
            _control(tb, tag, args.until, args.bits, args.analog, nodes)
        )
        deck_path = work / f"readout_{point.corner_id}.spice"
        deck_path.write_text(deck)
        print(f"deck    : {deck_path}")
        print(f"point   : {point.corner_id}  loop={tag}  (stop="
              f"{args.until or 'manifest default'})")
        out, timed_out = run_deck(R.NGSPICE, deck_path, work, args.timeout)
        if timed_out:
            print(f"RESULT  : TIMEOUT after {args.timeout}s")
            return 2
        if args.keep:
            (work / f"readout_{point.corner_id}.log").write_text(out)

        # Issue #973 drift bug 2: a log that parsed is not a run that
        # finished. Before the shared classifier this script's only failure
        # tests were the abort regex and `if not rows:`, so a truncated /
        # OOM / fatal ngspice that had already printed its `core` table (but
        # never reached the control block's `print n`) reported
        # `RESULT  : completed` and exited 0 -- the #341 defect class in the
        # instrument. Same doctrine as `sim/harness/runner.py`: the partial
        # tables are disqualified, not reported.
        label, code = classify_run(out)
        if code:
            print(f"RESULT  : {label}")
            return code

        tables = _tables(out)
        rows = tables.get("core", [])
        if not rows:
            print("RESULT  : no readout table in the log -- did the run "
                  "produce output?")
            return 1
        bit_rows = tables.get("bits", [])
        unresolved: list[str] = []
        if nodes:
            report, unresolved = _extra_report(tables, nodes, out)
            for line in report:
                print(line)
            if args.ring and not unresolved:
                for line in _ring_report(tables, rows, n_user_nodes, vth):
                    print(line)

        print()
        print(f"conversions read out on v({tag}_drdy) > {vth:g} V; "
              f"{len(rows)} accepted timepoints")
        print()
        head = (f"{'#':>2}  {'drdy rise (s)':>14}  {'exp':>5}  "
                f"{'settled code':>12}  {'settled |err|':>13}  "
                f"{'inst max |err|':>14}  {'at (s)':>14}  {'dt after rise':>13}")
        if args.bits:
            head += f"  {'reg settle':>11}"
        print(head)
        worst_inst = 0.0
        worst_settled = 0.0
        for n, (i0, i1) in enumerate(_windows(rows, vth), start=1):
            t0 = rows[i0][0]
            span = rows[i0:i1 + 1]
            inst = max(span, key=lambda r: abs(r[2] - r[3]))
            inst_err = abs(inst[2] - inst[3])
            settled = span[-1]
            settled_err = abs(settled[2] - settled[3])
            worst_inst = max(worst_inst, inst_err)
            worst_settled = max(worst_settled, settled_err)
            line = (f"{n:>2}  {t0:>14.6e}  {settled[3]:>5.0f}  "
                    f"{settled[2]:>12.0f}  {settled_err:>13.0f}  "
                    f"{inst_err:>14.0f}  {inst[0]:>14.6e}  "
                    f"{inst[0] - t0:>13.3e}")
            if args.bits:
                st = _settle_time(bit_rows, t0, rows[i1][0], vth)
                line += f"  {'n/a' if st is None else f'{st:.3e}':>11}"
            print(line)
            if args.rows:
                lo = max(i0, rows.index(inst) - args.rows // 2)
                for r in rows[lo:lo + args.rows]:
                    print(f"      t={r[0]:.6e}  drdy={r[1]:7.4f}  "
                          f"code={r[2]:6.0f}  exp={r[3]:6.0f}  "
                          f"|err|={abs(r[2] - r[3]):6.0f}")
        print()
        print(f"worst INSTANTANEOUS |code-exp| over all windows : "
              f"{worst_inst:.0f} LSB   <- what `meas MAX v({tag}_aerr)` reports")
        print(f"worst SETTLED       |code-exp| over all windows : "
              f"{worst_settled:.0f} LSB   <- what the conversions actually "
              f"produced")

        print()
        print("what `meas tran MAX v(%s_aerr)` would report if the drdy gate "
              "were held off" % tag)
        print("for a settling guard after each drdy rise (0 ns = the "
              "committed b%serr gate):" % tag)
        print(f"  {'guard (ns)':>10}  {'MAX |code-exp| (LSB)':>21}  "
              f"{'conversions still wrong':>23}   (wrong = |code-exp| > "
              f"{tol:g} LSB, this deck's bound)")
        spans = _windows(rows, vth)
        for g in GUARDS_NS:
            worst = 0.0
            wrong = 0
            for i0, i1 in spans:
                t0 = rows[i0][0]
                kept = [r for r in rows[i0:i1 + 1] if r[0] - t0 >= g * 1e-9]
                if not kept:
                    continue
                m = max(abs(r[2] - r[3]) for r in kept)
                worst = max(worst, m)
                if m > tol:
                    wrong += 1
            print(f"  {g:>10.2f}  {worst:>21.0f}  {wrong:>23d}")

        if args.bits and bit_rows:
            print()
            print("output register at the END of each drdy window "
                  "(MSB c9 .. LSB c0):")
            for n, (_, i1) in enumerate(_windows(rows, vth), start=1):
                t1 = rows[i1][0]
                near = min(bit_rows, key=lambda r: abs(r[0] - t1))
                word = "".join("1" if v > vth else "0" for v in near[1:])
                print(f"  #{n:<2} t={near[0]:.6e}  c9..c0 = {word}  "
                      f"= {int(word, 2):>4}")

        if args.analog and args.trials:
            t0s, _, t1s = args.trials.partition(",")
            lo, hi = float(t0s), float(t1s)
            print()
            print(f"bit-trial detail over [{lo:g}, {hi:g}] s "
                  f"(clk / topp-topn / cmpo):")
            for r in tables.get("analog", []):
                if lo <= r[0] <= hi:
                    print(f"  t={r[0]:.7e}  clk={r[1]:7.4f}  "
                          f"topp-topn={(r[2] - r[3]) * 1e3:+11.6f} mV  "
                          f"cmpo={r[4]:7.4f}")
        if unresolved:
            print(f"RESULT  : completed with {len(unresolved)} unresolvable "
                  f"--nodes name(s) -- see the extra node readout above "
                  f"(nonzero exit)")
            return 1
        print("RESULT  : completed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
