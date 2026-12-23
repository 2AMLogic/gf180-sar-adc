#!/usr/bin/env python3
"""Wire the remediated extracted `ADC_TOP` (or `ADC_BLOCK`) core into a
complete, simulatable conversion chain -- issue #89's **Scope item 0**:

    "Give gen_adc_top.py (or a dedicated harness) a way to instantiate the
    PMOS-body-remediated, MiM-mapped extracted netlist as the analog core
    while keeping comparator/SAR-logic/stimulus schematic-level."

This is the "dedicated harness" branch of that sentence. It does not modify
`design/adc-top/gen_adc_top.py` (its `TARGETS` are guarded byte-for-byte by
`sim/tests/test_adc_top_netlist.py`, and rewiring its `_core()` to carry a
second, extracted-core code path is a larger, separately reviewable change
than this increment). Instead it *imports* the pieces that are safe to
reuse verbatim -- the comparator subckt, the rung-1 SAR controller library,
and the DR-0013 input-drive-network / reference-network preamble -- and
supplies new wiring, `_wire_pin()` / `_core_extracted()` below, for the one
piece that has to differ: the analog core itself.

    python3 layout/adc-top/parasitics/gen_extracted_core_tb.py            # to stdout
    python3 layout/adc-top/parasitics/gen_extracted_core_tb.py --top ADC_TOP
    python3 layout/adc-top/parasitics/gen_extracted_core_tb.py --top ADC_BLOCK

Why this is possible at all -- the extracted `ADC_TOP` maps cleanly onto
`gen_adc_top.py`'s own per-tag net-naming convention:

| extracted `ADC_TOP` pin | schematic net (`_core()`, tag `t`, side `s`) |
|---|---|
| `hi_<w>_<s>` / `lo_<w>_<s>` / `rel_<w>_<s>` | `t_sel_hi_n_<w><s>` / `t_sel_lo_n_<w><s>` / `t_rel_n_<w><s>` |
| `sel_in` | `t_sel_in_n` (one broadcast net, both sides) |
| `tp_gn` | `t_samp_tp_n` (one broadcast net, both sides) |
| `topp` / `topn` | `t_topp` / `t_topn` (the comparator's own inputs) |
| `vinp` / `vinn` (promoted by `remediate_extracted.py`) | `t_pinp` / `t_pinn` (post-R_s/C_pin node) |
| `vcm` / `vref` / `vss` / `vsubs` | `vcmn` / `vrefn` / `0` / `0` (shared, not tag-prefixed) |
| `vdd` | `vddd` (one of the three supply rails `_preamble()` already declares) |

Every one of those is the SAME net a schematic-core deck's controller /
input-drive-network / comparator already drives, by construction: `_wire_pin`
below is a literal restatement of `_ports_ctrl_analog()`'s own naming rule
(`design/sar-logic/gen_sar_logic.py`), not a new convention. No renaming
layer, so a wiring bug here cannot silently point at the wrong controller
net -- an unrecognised pin name raises instead of guessing.

**`ADC_BLOCK` (issue #89 Scope item 2's comparator-inclusive follow-up,
`sim/extracted-delta-summary.md` §6.4).** The physical layout draws the
comparator INSIDE `ADC_BLOCK`'s boundary (`layout/adc-top/parasitics/
README.md` "What was extracted"), so its `.SUBCKT` exposes `cmpclk` /
`dout` / `doutb` / `ibias` where `ADC_TOP` exposes nothing -- those four
pins map onto exactly the four wires a schematic-level comparator instance
would otherwise carry between the controller and the array (the strobe, the
two digital outputs, the bias current), so wiring `ADC_BLOCK` replaces
`_core_extracted()`'s separate `X<tag>cmp ... comparator` instantiation with
a direct connection, rather than adding a second, redundant comparator on
top of the one the extraction already contains. `topp`/`topn` remain real
pins on `ADC_BLOCK` too (the physical layout still brings the CDAC-to-
comparator analog node to the block boundary for testability), so the ideal
shadow-DAC error node (`shadow_dac_and_error`) reads exactly the same nets
either way -- no separate formula for the two `--top` choices.

Issue #118 adds two more `ADC_BLOCK`-only pins, `XCMP.pop` / `XCMP.pon`
(spelled `XCMP_pop` / `XCMP_pon` by the newest extractions, issue #1044) --
the comparator's two load-resistor terminals, promoted to top-level pins
purely because they now carry a Metal1 label (an LVS-disambiguation device
for `klt lvs`'s `NetlistComparer`, not a real hierarchical port -- see
`gen_comparator.draw_load_resistors`'s docstring). `_wire_pin()` gives each
its own dedicated, otherwise-unused net (`{tag}_xcmp_pop`/`{tag}_xcmp_pon`)
rather than mapping it onto any other wire.

What this buys, and what it deliberately does not:

- **Buys**: a real, `ADC_TOP`- or `ADC_BLOCK`-instantiated conversion chain
  that a smoke test (`verify_extracted_core_conversion.py`, this directory)
  can actually run a transient simulation against and read a decoded code
  back from -- the concrete substrate Scope items 1-2 (the full #13 PVT
  bench, the #14 Monte Carlo) need before they can start.
- **Does not buy**: any spec-line claim. This module only composes text; it
  makes no measurement and records no result. See
  `verify_extracted_core_conversion.py` for the (deliberately narrow) claim
  this increment DOES substantiate.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO / "sim"))

# --- reuse gen_adc_top.py (and, through it, gen_sar_logic.py) without ------
# --- retyping the comparator / SAR-controller / preamble wiring -----------
_GEN_ADC_TOP = REPO / "design" / "adc-top" / "gen_adc_top.py"
_spec = importlib.util.spec_from_file_location("gen_adc_top", _GEN_ADC_TOP)
gtop = importlib.util.module_from_spec(_spec)
sys.modules["gen_adc_top"] = gtop
_spec.loader.exec_module(gtop)  # type: ignore[union-attr]

import remediate_extracted as R  # noqa: E402  (same directory)
from harness import corners as C  # noqa: E402
from harness import pdk as PDK  # noqa: E402
from harness import runner as RUN  # noqa: E402

#: The tag every net this module emits carries, matching `_core()`'s own
#: convention (`design/adc-top/gen_adc_top.py`).
TAG = "ex"

_LEG_PIN = re.compile(r"^(hi|lo|rel)_(\d+)_([pn])$")
_LEG_PORT = {"hi": "sel_hi_n", "lo": "sel_lo_n", "rel": "rel_n"}

#: A current-probe reference in a manifest's `analyses` or `measure` text:
#: `i(<source>)`. This is the half of the derived `.save` set that is this
#: module's own -- the harness's save list refuses `i(...)` outright. The
#: single-node `v(<node>)` half is NOT retyped here: it is
#: `harness.runner.NODE_REF_RE`, imported, so the two save lists cannot
#: disagree about what a node voltage looks like again. A private copy once
#: did (issue #1027): it required a leading letter or underscore, and an
#: extracted netlist's digit-leading `v(12)` fell out of the `.save` set
#: without a word. Used by :func:`saved_vectors_lines` to derive the exact
#: `.save` set a deck needs -- deliberately derived, not hand-listed, so a
#: manifest that grows a measurement cannot leave the deck saving too little.
#:
#: **Single-node only, on purpose, and guarded** -- see
#: `_VECTOR_REF_UNSUPPORTED` below. ngspice also accepts a differential
#: `v(a,b)` and a `par('<expr>')` wrapper; neither shape matches here, so
#: extending these patterns is the only correct way to support them. Adding
#: one to a manifest without extending them would drop the vector out of the
#: derived `.save` set SILENTLY at generation time, and the deck would then
#: fail at run time with ngspice's "no such vector" and a missing measurement
#: -- a confusing failure a long way from its cause. `measured_vectors()`
#: raises instead (issue #131).
_CURRENT_REF = re.compile(r"\bi\s*\(\s*([A-Za-z_][\w.$#\[\]]*)\s*\)", re.I)

#: The two vector forms the derived `.save` set cannot express: ngspice's
#: differential `v(a,b)` -- `harness.runner.DIFF_NODE_REF_RE`, the harness's
#: own refusal, so both save lists refuse the same references -- and its
#: `par('<expr>')` expression wrapper. Matched only to REFUSE, never to
#: parse -- see `measured_vectors()`.
_VECTOR_REF_UNSUPPORTED = re.compile(
    RUN.DIFF_NODE_REF_RE.pattern + r"|\bpar\s*\(",  # par('<expr>')
    re.I,
)


def measured_vectors(manifest: dict) -> list[str]:
    """The `v(...)`/`i(...)` vectors a manifest actually reads, sorted.

    `manifest` is one of `gen_adc_top.{inl,fft,power}_manifest()` -- the same
    object that writes the committed `sim/adc-*/testbench/tb.json` -- or a
    committed `tb.json` loaded verbatim (`gen_extracted_dr0014_sampling_tb.py`),
    so this cannot drift from the manifest the run uses.

    Raises `ValueError` if the manifest uses a vector form the derived set
    cannot express (differential `v(a,b)`, `par('<expr>')`). Failing loudly
    HERE, at generation time, is the point: the alternative is a `.save` set
    that is silently missing a vector the run needs, which only surfaces
    later as ngspice's "no such vector" and a measurement that never lands.
    """
    text = "\n".join(
        list(manifest.get("analyses", ()))
        + [str(v) for v in manifest.get("measure", {}).values()]
    )
    bad = _VECTOR_REF_UNSUPPORTED.search(text)
    if bad:
        raise ValueError(
            f"manifest uses the vector form {bad.group(0).strip()!r}, which "
            "the derived .save set does not cover -- a differential v(a,b) or "
            "a par('<expr>') reference would fall out of it silently and the "
            "measurement would then fail at run time with ngspice's 'no such "
            "vector'. Extend the matcher (and this guard) to cover the new "
            "form rather than letting the vector drop."
        )
    seen = {f"v({node})" for node in RUN.NODE_REF_RE.findall(text)}
    seen |= {f"i({name})" for name in _CURRENT_REF.findall(text)}
    return sorted(seen)


#: Why the `sim/adc-*` extracted decks carry a `.save`. Split out from
#: :func:`saved_vectors_lines` so a deck whose reason DIFFERS can state its own
#: (the `rationale=` argument) rather than emit a rationale that is not true of
#: it -- the committed deck is evidence, and a false explanation in it is a
#: false claim. Default text is byte-for-byte what
#: `gen_extracted_{inl_dnl,enob_fft,power}_tb.py`'s committed decks already
#: carry, and must stay that way unless those three are re-run.
_RATIONALE_EXTRACTED_CORE = (
    "* ngspice keeps a transient waveform for EVERY node unless told which",
    "* ones matter. The in-path extraction splits every net into one leg",
    "* node per device terminal, so the full store overruns what ngspice",
    "* will allocate and the point dies before measuring anything. These",
    "* are exactly the vectors this deck's manifest reads, derived from it",
    "* rather than hand-listed. Retention only: no model, tolerance or",
    "* timestep changes, and the measurements are bit-identical with and",
    "* without this line. See gen_extracted_core_tb.saved_vectors_lines.",
)


def saved_vectors_lines(
    manifest: dict, rationale: tuple[str, ...] | list[str] | None = None
) -> list[str]:
    """`.save` + why, for an extracted ADC deck.

    **Why this is load-bearing, not an optimisation.** The star-split in-path
    extraction (`klayout-tools#593`, this repo's `layout/toolchain.json`
    `875eac3` pin) gives every device terminal on a net its own `__t<k>` leg
    node -- ~4256 new nodes on `ADC_TOP` -- and ngspice keeps a full transient
    waveform for every node in the circuit unless told otherwise. Measured on
    `adc-inl-dnl` (20 us at 2 ns max step) that store is 260 822 400 B, and
    ngspice refuses to allocate it:

        Error: memory required (260822400 Bytes)
               is more than memory available (253485056 Bytes)!
        Setting the output memory is not possible.

    killing the point before a single measurement is taken. On a 16 GB host
    every point of the 63-point grid died this way at `-j 6`, and 51 of 63 at
    `-j 4` -- the reported "available" figure collapses as concurrent points
    allocate, so the failure is load-dependent and would come and go rather
    than stay honestly broken. The 66 us `adc-enob-fft` deck is ~3.3x worse
    again.

    `.save` fixes the cause rather than the symptom: these manifests read
    between three and six vectors (see :func:`measured_vectors`), so storing
    only those cuts the run's peak RSS to 37 MB and lets the grid run at
    whatever `-j` the host's CPUs justify.

    **It cannot change a result.** `.save` selects which waveforms are
    RETAINED; it does not touch the circuit, the models, the tolerances or
    the timestep sequence. Verified directly on `tt_27c_3.30v`: the same
    point run with and without it returns bit-identical measurements
    (`m_gain_err_lsb = -1.988646536e+00` either way).

    Fragment-legal, and deliberately emitted HERE rather than added to
    `sim/adc-*/testbench/tb.json`: `sim/harness/testbench.py`'s
    `FORBIDDEN_DIRECTIVES` bans `.control`/`.end`/`.lib`/`.temp`/`.include`
    in a fragment but not `.save`; and the manifests are byte-for-byte
    guarded against `design/adc-top/gen_adc_top.py` by
    `sim/tests/test_adc_top_netlist.py` AND shared with the schematic decks,
    which do not need this and whose records must stay reproducible from an
    unmodified manifest. The need is a property of the extracted core's node
    count, so it belongs with the core -- where anyone re-running the deck
    picks it up without having to remember a CLI flag, and where
    `sim/tests/test_extracted_decks_current.py` will flag it stale if the
    manifest's vector set ever moves underneath it.

    `rationale` overrides the explanation comment block ONLY (never the
    derived `.save` line). Default is `_RATIONALE_EXTRACTED_CORE` above --
    the text the three committed `sim/adc-*` decks already carry. A caller
    whose deck carries a `.save` for a DIFFERENT reason passes its own, rather
    than emitting an extraction-node-count rationale that is not true of it;
    a committed deck is evidence, and a false explanation inside one is a
    false claim (CLAUDE.md, "Work in the open").
    """
    vectors = measured_vectors(manifest)
    if not vectors:  # pragma: no cover - every ADC manifest reads something
        raise ValueError("manifest reads no v()/i() vectors -- refusing to .save nothing")
    return [
        "* ---- retained waveforms --------------------------------------------",
        *(_RATIONALE_EXTRACTED_CORE if rationale is None else rationale),
        ".save " + " ".join(vectors),
    ]


def pvt_includes(pdk: PDK.Pdk, corner: C.Corner, vdd: float) -> list[str]:
    """`.param vdd_val=` / `.include <design_include>` / one `.lib
    <model_lib> <section>` per corner section -- the "select this PVT
    corner's models" half of the preamble every hand-rolled `compose_deck()`
    in this directory used to retype by hand (issue #162). Paired with
    :func:`pvt_temp_line` for the remaining `.temp` line rather than fused
    into one always-contiguous block, because a few callers legitimately
    need to emit their OWN content between the `.lib` loop and `.temp` --
    `mc_extracted_core.py`'s statistical-switch `.param`s (which must come
    after the model include, per that file's own comment) and
    `probe_power_cmp_anomaly.py`'s `harness.runner.mim_wrapper_subckts()`
    bind. Splitting here lets those sites keep their extra lines in the
    exact same position without reordering anything -- see
    :func:`pvt_preamble` for the common case with nothing to interleave.
    """
    lines = [f".param vdd_val={vdd!r}", f'.include "{pdk.design_include}"']
    lines += [f'.lib "{pdk.model_lib}" {section}' for section in corner.sections]
    return lines


def pvt_temp_line(temp_c: float) -> str:
    """`.temp temp_c` -- split out of :func:`pvt_includes` (see its
    docstring for why) so every `compose_deck()` in this directory calls ONE
    shared emitter for this line instead of a hand-typed
    ``f".temp {temp_c!r}"`` literal. An earlier hand-typed copy of exactly
    this preamble once accepted `temp_c` as a parameter but never emitted
    this directive at all (`verify_extracted_core_conversion.py`'s BUGFIX
    note), so every PVT corner silently ran at ngspice's default 27C instead
    of the requested temperature -- `measure_extracted_gain_err.py` needed
    the identical fix independently. Centralising the line does not make
    that omission impossible, but it does mean fixing it once fixes it
    everywhere instead of once per copy.
    """
    return f".temp {temp_c!r}"


def pvt_preamble(pdk: PDK.Pdk, corner: C.Corner, temp_c: float, vdd: float) -> list[str]:
    """`pvt_includes(pdk, corner, vdd) + [pvt_temp_line(temp_c)]` -- the full
    PVT-corner preamble for a `compose_deck()` that has nothing else to
    interleave between the `.lib` loop and `.temp`. See :func:`pvt_includes`
    for why the two halves are split rather than always fused, and for the
    callers that need the split form directly.
    """
    return pvt_includes(pdk, corner, vdd) + [pvt_temp_line(temp_c)]


# Extracted-core probes import the staircase formatter through this module.
stair_pwl = gtop.stair_pwl


#: `ngspice` binary name -- shared by :func:`run_op` and any caller that
#: invokes it directly, so there is exactly one place resolving it.
NGSPICE = "ngspice"


def run_ngspice_proc(deck_path: Path, workdir: Path,
                     timeout_s: float) -> subprocess.CompletedProcess:
    """Run `ngspice -b <deck_path>` in `workdir`; return the completed process
    (for callers that also need the return code)."""
    return subprocess.run([NGSPICE, "-b", str(deck_path)], capture_output=True,
                          text=True, cwd=workdir, timeout=timeout_s, check=False)


def run_ngspice(deck_path: Path, workdir: Path, timeout_s: float) -> str:
    """Run `ngspice -b <deck_path>` in `workdir`; return stdout + "\n" + stderr.

    The one place this directory's scripts invoke ngspice (issue #541); each
    caller keeps its own timeout.
    """
    proc = run_ngspice_proc(deck_path, workdir, timeout_s)
    return proc.stdout + "\n" + proc.stderr


_ISUP = re.compile(r"isupply\s*=\s*([-\d.eE+]+)")


def run_op(deck: str, workdir: Path, name: str) -> tuple[bool, float, str]:
    """Write `deck` to `<workdir>/<name>.spice`, run it through `ngspice -b`,
    and parse the `print isupply` this directory's DC-op decks all emit.

    De-duplicated out of `verify_remediation_dc.py` and
    `verify_layout_pin_dc.py` (issue #180) -- both defined this function,
    and its backing `_ISUP` regex, byte-identically. Body is unchanged from
    those copies, so `(ok, isup, out)` is identical by construction.

    Only the log UP TO AND INCLUDING our own `print isupply` is authoritative
    for whether OUR `.control`-block `op` converged. Found extending this
    script to ADC_BLOCK (guidance item 3's comparator adds a regenerative
    cross-coupled latch node): after that print, ngspice's own batch driver
    runs a SEPARATE, later bias-point pass for a `.tran` analysis this deck
    never asks for -- visible as "Note: Transient op started/finished" --
    and on some corners that pass hits a genuinely singular node (a latch's
    own degenerate DC equilibrium, not this remediation's problem) before
    resolving it anyway via ngspice's own fallback ("...finished
    successfully"). Scanning the FULL combined log for "singular" etc, as
    this used to, false-FAILed 63/63 ADC_BLOCK points that had already
    printed a real, corner-varying `isupply` -- confirmed by reproducing
    with an explicit `quit` added to the control script (no change) and by
    confirming ADC_TOP (no comparator, no cross-coupled node) never
    triggers this trailing pass at all.
    """
    path = workdir / f"{name}.spice"
    path.write_text(deck)
    proc = run_ngspice_proc(path, workdir, 600)
    out = proc.stdout + "\n" + proc.stderr
    m = _ISUP.search(out)
    isup = float(m.group(1)) if m else float("nan")
    authoritative = out[: m.end()] if m else out
    bad = any(s in authoritative.lower() for s in
              ("singular", "no convergence", "aborted", "iteration number"))
    ok = (proc.returncode == 0) and (not bad) and (isup == isup)  # nan check
    return ok, isup, out


def meas(out: str, name: str) -> float:
    """Pull the value of one ngspice `.meas`/`print` result named `name` out
    of a batch run's combined stdout+stderr `out`, or `nan` if it is absent
    (a corner that did not converge prints no line at all, and `nan`
    propagates through the caller's arithmetic instead of raising).

    De-duplicated out of `probe_gain_err_settling.py`,
    `probe_comparator_load_short.py`, and `probe_power_cmp_anomaly.py`
    (issue #176) -- all three defined this as a private `_meas()`,
    byte-identically. Body is unchanged from those copies, so the parsed
    float is identical by construction.

    Deliberately looser than `harness.runner.parse_measurements`'s anchored
    `^name = value$`: the probes in this directory scrape names emitted by
    their own `.control` blocks mid-line. Centralising it means a future
    tightening (anchoring, `inf` literals) happens once rather than three
    times -- the copy-paste drift that already bit `pvt_temp_line` (see its
    docstring).
    """
    m = re.search(rf"\b{name}\s*=\s*([-\d.eE+]+)", out)
    return float(m.group(1)) if m else float("nan")


def _repo_rel(path: Path) -> str:
    """`path` rendered repo-relative for a human-readable message, falling
    back to the absolute path when it sits outside the repository (a tmpdir
    in a unit test) -- a status line must never raise instead of printing.
    """
    try:
        return str(path.relative_to(REPO))
    except ValueError:
        return str(path)


def emit_generated(text: str, out_path: Path, *, check: bool = False,
                   stdout: bool = False) -> int:
    """Dispose of one generated deck `text` the way every
    `gen_extracted_*_tb.py` in this directory disposes of its own, and return
    the exit status that generator's `main()` should return:

    | mode | behaviour | status |
    |---|---|---|
    | `stdout=True` | write `text` to stdout, touch no file | 0 |
    | `check=True` | `STALE: <repo-relative path>` on stderr when `out_path` is absent or differs; silent when it matches | 1 / 0 |
    | neither | write only when the bytes would change, printing `wrote` / `unchanged` | 0 |

    De-duplicated out of `gen_extracted_enob_fft_tb.py`,
    `gen_extracted_inl_dnl_tb.py`, `gen_extracted_power_tb.py`,
    `gen_extracted_switch_ron_tb.py`, `gen_extracted_dr0014_sampling_tb.py`
    and `gen_extracted_timing_budget_tb.py` (issue #780) -- the first three
    carried this as a byte-identical 15-line tail, the fourth the same tail
    plus an `OK:` print on the `--check` success path, and the last two
    hand-rolled variants of the same job. Same consolidation this directory
    already made for `meas()` (issue #176) and `run_op()` (issue #180).

    The six copies had drifted, which is the practical cost this removes:
    `--check` against a missing deck said `STALE:` in four of them and
    `MISSING` in the other two (one absolute path, one repo-relative), the
    `--check` success path was silent in three and printed three different
    sentences in the rest, and two rewrote their deck unconditionally rather
    than only when it changed. Nothing read any of that --
    `sim/tests/test_extracted_decks_current.py`, the only automated consumer,
    runs each generator with `--check` and asserts on the return code alone
    -- so this adopts the majority behaviour, which is also exactly what
    `design/adc-top/gen_adc_top.py --check` (guarded byte-for-byte by
    `sim/tests/test_adc_top_netlist.py`) established for this repository.

    Writing only when the bytes change is the load-bearing half of that
    choice: a plain run of any of the six now leaves `git status` clean when
    the committed deck is already current, so a regeneration cannot mint a
    no-op diff in `sim/`, which is append-only evidence.

    The generated text is never touched -- the caller has already built it;
    this only decides whether to print it, compare it, or write it.
    """
    if stdout:
        sys.stdout.write(text)
        return 0
    rel = _repo_rel(out_path)
    if check:
        if not out_path.is_file() or out_path.read_text() != text:
            print(f"STALE: {rel}", file=sys.stderr)
            return 1
        return 0
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.is_file() and out_path.read_text() == text:
        print(f"  unchanged  {rel}")
        return 0
    out_path.write_text(text)
    print(f"  wrote      {rel}")
    return 0


def compose_dc_op_deck(
    core_path: Path,
    pins: list[str],
    pdk: PDK.Pdk,
    corner: C.Corner,
    temp_c: float,
    vdd: float,
    top: str,
    bias_fn: Callable[[str, float], float],
    header_comment_lines: list[str],
    isupply_source: str,
    trailing_lines: list[str] | None = None,
) -> str:
    """A DC-op verification deck: the shared PVT preamble, `.include`, one
    `V<pin> <pin> 0 dc <bias>` source per pin (from `bias_fn`), the `Xdut`
    instantiation, and the common `.control` block (`op` + `print isupply`) --
    the shape `verify_layout_pin_dc.compose_dc_deck()` and
    `verify_remediation_dc.compose_dc_deck()` each hand-rolled byte-for-byte
    identically apart from four things, all parameters here (issue #183):
    the header comment lines (before the shared `* corner=...` provenance
    line), which bias function to call per pin, which `V<pin>` source
    `isupply` measures current through (`Vpinp` for the RAW-extraction pin
    check, `Vvdd` for the remediated-core check -- NOT actually identical
    across the two callers, unlike the rest of the `.control` block), and
    what (if anything) to emit after `print isupply` (a `write <raw_name>`
    for one caller, `print <node>` probes for the other).

    Reused rather than re-typed so a future tweak to this shared shape (a
    new `set` option, an `isupply` probe change) has to be made once, not
    remembered and applied in both call sites -- the same duplication
    pattern `pvt_includes()`/`pvt_temp_line()` (#164) and `run_op()` (#180)
    already fixed once for this file pair.
    """
    lines = list(header_comment_lines)
    lines.append(f"* corner={corner.name} temp={temp_c}C vdd={vdd}V pdk={pdk.variant}")
    lines += pvt_includes(pdk, corner, vdd)
    lines.append(pvt_temp_line(temp_c))
    lines.append(f'.include "{core_path}"')
    for pin in pins:
        lines.append(f"V{pin} {pin} 0 dc {bias_fn(pin, vdd)}")
    lines.append("Xdut " + " ".join(pins) + f" {top}")
    lines.append(".control")
    lines.append("set numdgt=8")
    lines.append("set noaskquit")
    lines.append("op")
    lines.append(f"let isupply = i(V{isupply_source})")
    lines.append("print isupply")
    lines += trailing_lines or []
    lines.append(".endc")
    lines.append(".end")
    return "\n".join(lines) + "\n"


def run_dc_op_sweep(
    core_text: str,
    core_filename: str,
    corner_set: str,
    compose_fn: Callable[[Path, C.PvtPoint, int], str],
    *,
    on_point: Callable[[int, C.PvtPoint, bool, Path], None] | None = None,
) -> tuple[list[dict], bool]:
    """One DC `op` per point of the requested PVT grid against a core written
    to disk: the temp directory, the core file, the grid, the :func:`run_op`
    loop and the per-point result rows that `verify_layout_pin_dc.verify()`
    and `verify_remediation_dc.verify()` each hand-rolled identically apart
    from which deck they composed (issue #1214) -- the loop left around
    :func:`run_op` (#180) and :func:`compose_dc_op_deck` (#183) once those
    were shared.

    `core_text` is written to `<tempdir>/<core_filename>`, and that path is
    what `compose_fn(core_path, pt, index)` receives once per grid point --
    `index` is the point's position in the grid, which is how the layout-pin
    verifier makes the first deck alone the one that carries `write
    probe.raw`. Each returned deck goes through :func:`run_op` under its
    point's `corner_id`, in `C.build_grid`'s stable order over
    `C.resolve_corners([corner_set])` x `C.DEFAULT_TEMPERATURES_C` x
    `C.supply_points()`.

    Returns `(points, all_ok)`: one `{"corner_id", "converged", "isupply_a"}`
    row per point in grid order, `isupply_a` being `None` where `run_op`
    returned `nan` (a point that did not converge prints no `isupply`), and
    the conjunction of every point's `converged`. Every point runs even after
    one has failed, because the record lists them all.

    `on_point(index, pt, ok, work)` runs after each point, while `work` (the
    directory `run_op` ran in) still exists -- the only window in which a
    caller can read a file its own deck wrote back, which is what the
    layout-pin verifier's binary-rawfile bottom-plate probe needs. The temp
    directory is gone by the time this returns.
    """
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        core_path = work / core_filename
        core_path.write_text(core_text)

        corners = C.resolve_corners([corner_set])
        temps = C.DEFAULT_TEMPERATURES_C
        supplies = C.supply_points()
        grid = C.build_grid(corners, temps, supplies)

        points = []
        all_ok = True
        for index, pt in enumerate(grid):
            deck = compose_fn(core_path, pt, index)
            ok, isup, _log = run_op(deck, work, pt.corner_id)
            all_ok = all_ok and ok
            points.append({"corner_id": pt.corner_id, "converged": ok,
                           "isupply_a": None if isup != isup else isup})
            if on_point is not None:
                on_point(index, pt, ok, work)
    return points, all_ok


def compose_transient_deck(
    top: str,
    pdk: PDK.Pdk,
    corner: C.Corner,
    temp_c: float,
    vdd: float,
    *,
    header_lines: list[str],
    stimulus_comment: str,
    levels: list[str],
    starts_ns: list[float],
    end_ns: float,
    meas_lines: list[str],
    extra_header_lines: list[str] | None = None,
    tag: str = TAG,
    core: str = "extracted",
    shadow: bool = False,
    numdgt: int = 8,
    num_threads: int = 0,
) -> str:
    """A transient staircase-conversion deck: the header and shared
    `* corner=...` provenance line, the PVT preamble, `gtop._preamble()`, a
    single-ended staircase on `v{tag}vinp` against a `vcm`-tied `v{tag}vinn`,
    one conversion chain, and the common `.control` block (`tran` plus the
    caller's `meas tran` lines) -- the shape
    `verify_extracted_core_conversion.compose_deck()`,
    `measure_extracted_gain_err.compose_deck()` and
    `probe_gain_err_settling.compose_deck()` each hand-rolled byte-for-byte
    identically apart from the things that are all parameters here (issue
    #1196): the header comment lines (before, and with `extra_header_lines`
    after, the provenance line), the stimulus comment and the staircase
    itself (`levels` / `starts_ns` / `end_ns`, forwarded to
    :func:`stair_pwl`), the `meas` lines, which analog core to wire and
    whether the ideal-shadow reference is appended (`core` / `shadow`,
    forwarded to :func:`conversion_chain_lines`), and the three `.control`
    knobs -- `numdgt` (8 on the smoke and gain-error decks, 10 on the
    settling probe), an optional `set num_threads=` (emitted only when
    non-zero) and the `tran` ceiling, which is `end_ns` in microseconds: the
    same `end_ns` the staircase's last level is held to.

    The transient counterpart of :func:`compose_dc_op_deck` (#183), and for
    the same reason: the three copies agreed because someone kept them in
    step by hand, which is the drift `pvt_preamble()` (#162) and
    `conversion_chain_lines()` (#1134) each already fixed once inside these
    same three scripts. A deck-level change -- a new `set` option, the
    `tran` step, how the single-ended input is wired -- is now made once.

    Raises whatever :func:`conversion_chain_lines` raises (an unrecognised
    `core`, or `core="schematic"` without a `pdk`); nothing is caught on the
    way through, so a typo in `core` still refuses to wire either core.
    """
    lines = list(header_lines)
    lines.append(f"* corner={corner.name} temp={temp_c}C vdd={vdd}V pdk={pdk.variant}")
    lines += extra_header_lines or []
    lines += pvt_preamble(pdk, corner, temp_c, vdd)
    lines.append("")
    lines += gtop._preamble("{vdd_val/1024}")
    lines.append("")
    lines.append(stimulus_comment)
    lines += stair_pwl(f"v{tag}vinp", f"{tag}_vinp", levels, starts_ns, end_ns)
    lines.append(f"v{tag}vinn {tag}_vinn 0 dc {{vcm}}")
    lines.append("")
    lines += conversion_chain_lines(top, tag=tag, core=core, pdk=pdk, shadow=shadow)
    lines.append("")
    lines.append(".control")
    lines.append(f"set numdgt={numdgt}")
    lines.append("set noaskquit")
    if num_threads:
        lines.append(f"set num_threads={num_threads}")
    lines.append(f"tran 1n {end_ns / 1000:.3f}u 0 2n")
    lines += meas_lines
    lines.append(".endc")
    lines.append(".end")
    return "\n".join(lines) + "\n"


def compose_se_deck(
    top: str,
    manifest: dict,
    *,
    header_lines: list[str],
    stimulus_lines: list[str],
    tag: str = "se",
    shadow_gated: bool = False,
    trailing_lines: list[str] | None = None,
    preamble: list[str] | None = None,
    drive: list[str] | None = None,
) -> str:
    """A #13 `se`-tagged deck against the extracted core: the header, the
    manifest-derived `.save` block, `gtop._preamble()`, the caller's
    single-ended stimulus on `v{tag}vinp` against a `vcm`-tied `v{tag}vinn`,
    the library banner and the chain, the strobe-gated ideal-shadow
    reference when the deck's manifest reads it, and the caller's trailing
    lines -- the shape `gen_extracted_inl_dnl_tb.py`,
    `gen_extracted_enob_fft_tb.py` and `gen_extracted_power_tb.py` each
    hand-rolled byte-for-byte identically apart from the things that are
    all parameters here (issue #1202): the header comment lines, the
    stimulus (which stays each generator's own -- the input ladder, the
    coherent sine and the five-level staircase are `gen_adc_top`'s, and are
    not this module's to re-derive), whether the shadow reference follows
    the chain (`shadow_gated`, forwarded as `gated=True` to
    :func:`shadow_dac_and_error` -- on for the two decks whose manifest
    measures converter error against the ideal, off for the power deck,
    whose manifest reads supply currents only), and what closes the deck
    (a comment the INL/DNL deck carries, the `b{tag}ph` sample-and-hold the
    FFT deck keeps for parity, and the `vddt` topology tie the power deck
    needs -- none of them this module's to know about).

    The `se`-tagged counterpart of :func:`compose_transient_deck` (#1196),
    and for the same reason: the three copies agreed because someone kept
    them in step by hand, which is the drift `saved_vectors_lines()` (the
    `.save` block every extracted deck needs -- see its docstring for the
    out-of-memory failure it prevents), `library_and_core()` (#1091) and
    `emit_generated()` (#780) each already fixed once inside these same
    three generators. A deck-level change -- the `.save` rationale, the
    LSB scale the preamble is asked for, how the single-ended input is
    wired, where the shadow reference sits -- is now made once.

    No `.control` block: a `se` deck is a fragment run under its
    experiment's own `tb.json` manifest, which owns the analysis, the
    measurements and the checks (`sim/run_corners.py --netlist ...`), and
    the manifest is byte-for-byte guarded against `gen_adc_top.py`, so this
    skeleton must stay exactly what those committed decks were built from.

    `preamble` replaces `gtop._preamble()` and `drive` the input drive network,
    for a deck whose rails, clock and input differ from the ratified ones
    (issue #1359). Both default to the ratified condition.

    Raises whatever :func:`library_and_core` and :func:`saved_vectors_lines`
    raise (an unrecognised top, or a manifest that reads no vector); nothing
    is caught on the way through.
    """
    lines = list(header_lines)
    lines.append("")
    lines += saved_vectors_lines(manifest)
    lines.append("")
    lines += gtop._preamble("{vdd_val/1024}") if preamble is None else preamble
    lines.append("")
    lines += stimulus_lines
    lines.append(f"v{tag}vinn {tag}_vinn 0 dc {{vcm}}")
    lines.append("")
    lines.append("* ---- library: comparator + SAR controller + extracted core -------")
    lines.append(library_and_core(top, tag=tag, drive=drive)[0])
    if shadow_gated:
        lines += shadow_dac_and_error(tag=tag, gated=True)
    lines += trailing_lines or []
    return "\n".join(lines) + "\n"


def se_deck_main(
    build_fn: Callable[[str], str],
    out_path: Path,
    description: str,
    argv: list[str] | None = None,
) -> int:
    """The `main()` of a `se`-tagged generator: parse the three flags every
    one of them has always had, build the deck for the requested `--top`
    through `build_fn`, and dispose of it through :func:`emit_generated`
    against the generator's own `out_path` -- the 14 lines
    `gen_extracted_inl_dnl_tb.py`, `gen_extracted_enob_fft_tb.py` and
    `gen_extracted_power_tb.py` carried character-for-character identically
    apart from which deck builder they called (issue #1202), which is what
    `build_fn` is here.

    | flag | behaviour |
    |---|---|
    | `--check` | `emit_generated(check=True)`: exit 1 if `out_path` is absent or stale, writing nothing |
    | `--stdout` | `emit_generated(stdout=True)`: the deck on stdout, no file touched |
    | `--top` | `ADC_TOP` only (`choices`), so a `--top` the `se` manifests were never written for is a usage error rather than a deck wired against it |

    `description` is the generator's own `__doc__`, printed verbatim by
    `--help` (`RawDescriptionHelpFormatter`) so each generator's help reads
    as it did before the tail was shared. `argv` defaults to `sys.argv`
    the way `argparse` does.

    The CLI counterpart of the deck skeleton, and for the same reason: the
    `emit_generated()` call at the end was the one line of the tail
    :func:`emit_generated` (#780) could not own for these three, so a
    generator that re-typed the parser could still route around the shared
    disposition. `--check` on a current deck is silent and exits 0; that is
    the contract `ExtractedDecksCurrentTests` gates on.
    """
    ap = argparse.ArgumentParser(
        description=description, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--check", action="store_true", help="exit 1 if the file is stale")
    ap.add_argument(
        "--top", default="ADC_TOP", choices=["ADC_TOP"],
        help="ADC_TOP only -- see gen_extracted_core_tb.py's --top help",
    )
    ap.add_argument("--stdout", action="store_true", help="write to stdout instead")
    args = ap.parse_args(argv)

    text = build_fn(args.top)
    return emit_generated(text, out_path, check=args.check, stdout=args.stdout)


def dc_verify_main(
    description: str,
    verify_fn: Callable[..., dict],
    report_fn: Callable[[dict], bool],
    argv: list[str] | None = None,
) -> int:
    """The `main()` of a DC-op verifier: the `--corners` / `--top` / `--json`
    parser, the no-PDK skip, the `verify()` call and the `--json` write that
    `verify_layout_pin_dc.main()` and `verify_remediation_dc.main()` carried
    byte-identically (issue #1214) -- the CLI counterpart of
    :func:`run_dc_op_sweep`, and for the verifiers what :func:`se_deck_main`
    is for the `se` generators (#1202).

    | flag | behaviour |
    |---|---|
    | `--corners` | corner set from `sim/harness/corners.py`, `cdac` by default |
    | `--top` | `ADC_TOP` (default) or `ADC_BLOCK`, the extracted top cell to verify |
    | `--json` | write the full result JSON here |

    With no PDK found the script skips -- the `SKIP:` line on stderr and a
    `0` exit, so a PDK-less run is clean without fabricating a result -- and
    `verify_fn` is never called. Otherwise `verify_fn(args.corners,
    top=args.top)` runs, the `--json` file (if asked for) is written before
    `report_fn(result)` is invoked, and `report_fn` owns the rest of the
    script's stdout: its own summary and its own `RESULT` line, which the two
    verifiers pad differently. What it returns is the verdict, and the exit
    code: `0` passed, `1` failed.

    `description` is the verifier's own `__doc__`, printed verbatim by
    `--help` (`RawDescriptionHelpFormatter`) so each verifier's help reads as
    it did before the tail was shared. `argv` defaults to `sys.argv` the way
    `argparse` does.
    """
    ap = argparse.ArgumentParser(
        description=description, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--corners", default="cdac",
                    help="corner set from sim/harness/corners.py (default: cdac)")
    ap.add_argument("--top", default="ADC_TOP", choices=["ADC_TOP", "ADC_BLOCK"],
                    help="extracted top cell to verify (default: ADC_TOP)")
    ap.add_argument("--json", help="write the full result JSON here")
    args = ap.parse_args(argv)

    if not PDK.pdk_available():
        print("SKIP: no gf180mcu PDK found (see sim/harness/pdk.py). "
              "This verification needs the PDK to run ngspice.", file=sys.stderr)
        return 0

    result = verify_fn(args.corners, top=args.top)
    if args.json:
        Path(args.json).write_text(json.dumps(result, indent=2) + "\n")

    ok = report_fn(result)
    return 0 if ok else 1


def _wire_pin(pin: str, tag: str = TAG) -> str:
    """The net one extracted-core `.SUBCKT` pin connects to in this deck.

    Structural, not name-guessed: every branch below is asserted against the
    actual pin set `remediate_extracted.parse()` returns (see
    `_core_extracted`), and an unrecognised pin raises rather than being
    silently dropped or misconnected.
    """
    if pin == "vinp":
        return f"{tag}_pinp"
    if pin == "vinn":
        return f"{tag}_pinn"
    if pin in ("topp", "topn"):
        return f"{tag}_{pin}"
    if pin == "sel_in":
        return f"{tag}_sel_in_n"
    if pin == "tp_gn":
        return f"{tag}_samp_tp_n"
    if pin == "cmpclk":
        # The SAME global strobe net `_preamble()` already drives
        # (`vcmpclk cmpclk 0 pulse(...)`) -- `ADC_BLOCK`'s baked-in
        # comparator uses the identical net name, no renaming needed.
        return "cmpclk"
    if pin == "dout":
        # ADC_BLOCK-only: the extracted comparator's own decision output,
        # wired directly onto the controller's `cmp` port -- see
        # _core_extracted()'s ADC_BLOCK branch, which omits the separate
        # schematic `X<tag>cmp` instance this net would otherwise come from.
        return f"{tag}_cmp"
    if pin == "doutb":
        # ADC_BLOCK-only: the complementary decision output. No net in this
        # harness reads `cmpb` (sar_ctrl_a's own port list has no such pin --
        # design/sar-logic/gen_sar_logic.py's _ports_ctrl_analog()), so this
        # is wired to a dedicated node for probing/consistency, matching the
        # schematic comparator's own unused `{tag}_cmpb` net at the ADC_TOP
        # wiring site.
        return f"{tag}_cmpb"
    if pin in ("XCMP.pop", "XCMP.pon", "XCMP_pop", "XCMP_pon"):
        # ADC_BLOCK-only, issue #118: the comparator's two load-resistor
        # terminals (`pop`/`pon`) now carry a Metal1 label purely to give
        # `klt lvs`'s NetlistComparer a same-named net to pair -- see
        # `gen_comparator.draw_load_resistors`'s docstring. That is an
        # LVS-disambiguation device, not a real hierarchical port: nothing
        # outside the comparator ever needs to drive or read this node, so
        # it gets its own dedicated, otherwise-unused net here rather than
        # a case that maps it onto some OTHER wire (which would silently
        # create a connection this design does not have).
        #
        # Both spellings are matched, exactly: one generation of committed
        # extraction declares these pins `XCMP.pop`/`XCMP.pon` and the newest
        # declares them `XCMP_pop`/`XCMP_pon` (issue #1044). The `.lower()`
        # below puts either spelling on the same net.
        return f"{tag}_{pin.replace('.', '_').lower()}"
    if pin == "ibias":
        # ADC_BLOCK-only: the extracted comparator's own bias-current pin,
        # fed by the same 10 uA ideal source _core_extracted() already
        # instantiates for the ADC_TOP+external-comparator wiring.
        return f"{tag}_ibias"
    if pin == "vcm":
        return "vcmn"
    if pin == "vref":
        return "vrefn"
    if pin in ("vss", "vsubs"):
        return "0"
    if pin == "vdd":
        # One of the three supply rails `_preamble()` already declares
        # (vddt/vddd/vddc); ADC_TOP is drawn as a single vdd rail, so there
        # is no per-block current attribution to preserve here (that is the
        # #13 power deck's job, Scope item 1, deferred) -- any of the three
        # is electrically identical. vddd is chosen because ADC_TOP's
        # dominant device count is the CDAC bottom-plate switch network,
        # which vddd names in the schematic.
        return "vddd"
    m = _LEG_PIN.match(pin)
    if not m:
        raise ValueError(
            f"unrecognised extracted-core pin {pin!r} -- _wire_pin() does not "
            "know how to wire it; add a case rather than skip it."
        )
    leg, w, s = m.group(1), m.group(2), m.group(3)
    return f"{tag}_{_LEG_PORT[leg]}_{w}{s}"


def shadow_dac_and_error(tag: str = TAG, gated: bool = False) -> list[str]:
    """Ideal shadow DAC, input-referred error node, and (optionally) the
    strobe-gated |err| node the #13 static-linearity manifest reads.

    The SPICE expressions are `gen_adc_top`'s own, called here through this
    module's existing import rather than retyped: `gtop.shadow_dac()`,
    `gtop.shadow_residue()`, `gtop.shadow_error()` and
    `gtop.shadow_gated_error()` -- the four emitters `_core()` builds its own
    "ideal shadow" block from, so the schematic and the extracted benches
    measure against ONE definition. See `_core()`'s own comments for the full
    charge-conservation derivation. Not re-derived here: the only reason this
    works is that `_wire_pin()` above already drives the extracted core's
    `.SUBCKT` pins onto THE SAME net names those expressions expect
    (`{tag}_rel_n_<w><s>`, `{tag}_sel_hi_n_<w><s>`, `{tag}_sel_in_n`,
    `{tag}_topp`/`{tag}_topn`). The inputs are the exception: `shadow_dac()`
    and `shadow_residue()` read the source-side voltages `{tag}_vinp` and
    `{tag}_vinn`, while `_wire_pin()` connects the extracted `vinp` and
    `vinn` pins to `{tag}_pinp` and `{tag}_pinn`, across the respective
    25 Ω `R{tag}s<s>` series resistors of the DR-0013 input drive network
    (`_core_extracted()`).

    `_core_extracted()` deliberately omits this block: a "the extracted core
    converts" smoke test does not need it. Anything making an INL/DNL or
    gain-error CLAIM does, because the claim is defined as a difference
    against this ideal shadow -- so it lives here, next to the wiring it
    depends on, and is emitted by the callers that make such a claim
    (`measure_extracted_gain_err.py` and `probe_gain_err_settling.py`
    through :func:`conversion_chain_lines` with `shadow=True`;
    `mc_extracted_core.py` directly).

    `gen_extracted_inl_dnl_tb.py` (PR #97) used to carry its own
    `_shadow_dac_lines()` copy of the same block; issue #181 collapsed the two
    emitters, so it now calls this one with `gated=True`. That regenerated
    `sim/adc-inl-dnl/testbench/tb_adc_inl_dnl_extracted.spice`, whose diff was
    `*`-comment text ONLY -- every non-comment line, `b*` sources included, is
    byte-identical -- so the extracted INL/DNL records measured against the
    previous bytes (`20260807-081223-6bd9d80`, the record pinned to the deck as
    it stood before #181, and the earlier `20260805-203322-3b6d7b7`) remain
    valid evidence for the same formula, with each run's exact bytes preserved
    in its own `sim/adc-inl-dnl/netlist-snapshots/*.spice`. This remains the
    ONLY extracted-side emitter of the block: keep it that way rather than
    re-copying the formula into the next bench that needs it.

    Issue #1043 removed the verbatim copy of all five sources this function
    used to carry. The copy agreed with `_core()` byte for byte, but only
    because someone kept it in step by hand, so a change to the DAC weights,
    the residue sign or the strobe gate took two matching edits that nothing
    tied together. The emitted lines are unchanged, comments and whitespace
    included.

    `gated=True` emits the strobe-gated `|err|` node the #13 static-linearity
    manifest reads (`gen_extracted_inl_dnl_tb.py`); the smoke-test/gain-error
    callers leave it off.
    """
    L: list[str] = []
    a = L.append
    a("* ---- ideal shadow DAC + error node (issue #89 Scope items 1/3/8) ----")
    a("* Verbatim formula from gen_adc_top._core() -- see that function for")
    a("* the charge-conservation derivation. Wired onto the SAME per-weight")
    a("* nets gen_extracted_core_tb._wire_pin() already drives.")
    L += gtop.shadow_dac(tag)
    L += gtop.shadow_residue(tag)
    L += gtop.shadow_error(tag)
    if gated:
        a("* |err| gated to the ten comparator-strobe windows -- verbatim from")
        a("* gen_adc_top._core(); MAX over a trial window is that conversion's")
        a("* WORST DECISION ERROR. Gating, not holding: see _core()'s own note")
        a("* on why a track-and-hold reported the settling transient instead.")
        L += gtop.shadow_gated_error(tag)
    return L


def core_pins(top: str = "ADC_TOP") -> tuple[list[str], str]:
    """`(pins, remediated_subckt_text)` for the latest committed extraction.

    Delegates entirely to `remediate_extracted.py`: this module trusts that
    script's own safety assertions (PMOS-body rewrite exclusivity, structural
    input-rail identification) rather than re-deriving them.
    """
    src = R._latest_report(top)
    core_text, rem = R.remediate(src.read_text(), top)
    nl = R.parse(core_text, top)
    # Every PMOS body must end up on `vdd` -- either because this pass retied
    # it (pre-DR-0035 extraction) or because the layout's own drawn n-well tap
    # already put it there (post-DR-0035; issue #381). `remediate()` asserts
    # no body is left unreachable either way; what this line refuses is a
    # netlist where neither disposition applied at all.
    assert (rem.n_pmos_rewritten > 0 or rem.n_pmos_already_tied > 0) and (
        len(rem.input_rails) == 2
    ), (
        "remediation invariants did not hold for the latest extraction -- "
        "refusing to wire an unremediated core"
    )
    return nl.pins, core_text


def _core_extracted(tag: str, mode: str, pins: list[str], top: str,
                    drive: list[str] | None = None) -> list[str]:
    """One extracted-core conversion chain.

    Identical wiring to `gen_adc_top._core()` for the controller, the
    DR-0013 input drive network, the comparator, and the decoded-code node --
    those are schematic-level per Scope item 0 and are reused unmodified in
    spirit (same net names, same subckt calls). The ONLY thing that differs
    is the analog core itself: one `Xdut ... <top>` call in place of
    `_core()`'s two `adc_cdac_side` instances plus its two `adc_tp_sw`
    instances -- because the extracted layout drew both array sides AND the
    per-side top-plate switch inside the same flat block (296 FETs = 288
    switch/driver FETs + 8 top-plate-switch FETs, `parasitics/README.md`
    "What was extracted").

    `top == "ADC_BLOCK"` additionally bakes the comparator into that one
    `Xdut` call (`README.md` "What was extracted": 1347 devices = the
    `ADC_TOP` 296 + the comparator's own ~1051, `cells.json`'s `adc_block`
    row) -- so this function emits the bias-current source that feeds
    `Xdut`'s `ibias` pin either way, but omits the separate schematic
    `X<tag>cmp ... comparator` instance for `ADC_BLOCK` (its `dout`/`doutb`
    pins, wired by `_wire_pin` onto the SAME `{tag}_cmp`/`{tag}_cmpb` nets
    that instance would otherwise drive, already supply the controller's
    decision input -- instantiating both would put two comparators on one
    net).

    `drive` replaces the input drive network, as in `gen_adc_top._core()`.

    Deliberately OMITTED relative to `_core()`: the ideal-shadow DAC and the
    LSB-referred error node. Those exist to support an INL/DNL CLAIM
    (Scope item 1, deferred); this harness's own claim is narrower --
    "the extracted core converts" -- and is checked directly against the
    decoded code, so the shadow DAC is not needed to make it.
    """
    L: list[str] = []
    a = L.append
    mode_word = "differential" if mode != "0" else "single-ended"
    a(f"* ================= extracted core {tag} ({mode_word}) ==================")
    a(f"v{tag}start {tag}_start 0 dc 0")
    a(f"v{tag}mode {tag}_mode 0 dc {mode}")

    # --- controller (rung 1) -- identical wiring to gen_adc_top._core() -----
    ports = gtop.sar.ctrl_instance_nets(tag, clk_net="clk", cmp_net=f"{tag}_cmp")
    L += gtop.sar._wrap(f"x{tag}ctrl", ports + ["sar_ctrl_a"])

    # --- input drive network, DR-0013 -- identical to gen_adc_top._core() ---
    if drive is None:
        a("* Input drive network (DR-0013), same R_s/C_pin gen_adc_top._core()")
        a("* uses for the schematic core -- the drive contract is unchanged by")
        a("* which core sits behind it.")
        for s in ("p", "n"):
            a(f"R{tag}s{s} {tag}_vin{s} {tag}_pin{s} {gtop.TRACK_RS_OHM}")
            a(f"C{tag}x{s} {tag}_pin{s} 0 {gtop.TRACK_CPIN}")
    else:
        L += drive

    # --- the extracted analog core (issue #89 Scope item 0) ------------------
    a(f"* {top}: both CDAC array sides (four-leg bottom-plate switches, local")
    a("* drivers) and the per-side top-plate V_cm switch (DR-0014), all in ONE")
    a("* flat extracted instance, PMOS-body-remediated and MiM-mapped to the")
    a("* native PDK subckt (layout/adc-top/parasitics/remediate_extracted.py).")
    if top == "ADC_BLOCK":
        a("* Comparator is INSIDE this extraction (Scope item 2's")
        a("* comparator-inclusive follow-up); only the controller stays")
        a("* schematic-level.")
    else:
        a("* Comparator and controller stay schematic-level (Scope item 0).")
    dut_nets = [_wire_pin(p, tag) for p in pins]
    L += gtop.sar._wrap("Xdut", dut_nets + [top])

    # --- comparator bias current -- always needed: for ADC_TOP it feeds the
    # separate schematic X<tag>cmp instance below; for ADC_BLOCK it feeds
    # Xdut's own `ibias` pin directly (wired by _wire_pin above).
    a(f"i{tag}b vddc {tag}_ibias dc 10u")
    if top != "ADC_BLOCK":
        # --- comparator -- identical wiring to gen_adc_top._core() -----------
        a(
            f"X{tag}cmp {tag}_topp {tag}_topn cmpclk {tag}_ibias {tag}_cmp"
            f" {tag}_cmpb vddc 0 comparator"
        )

    # --- decoded output code (the parallel register, DR-0005) ---------------
    terms = [f"({2 ** b})*(v({tag}_c{b})>vth ? 1 : 0)" for b in range(9, -1, -1)]
    L += gtop.sar._wrap(f"b{tag}code {tag}_code 0 V = ", [" + ".join(terms)])
    return L


def library_and_core(top: str = "ADC_TOP", tag: str = TAG,
                     drive: list[str] | None = None) -> tuple[str, list[str]]:
    """`(text, pins)`: the comparator + SAR-controller library, the extracted
    core's own `.SUBCKT`, and one wired conversion chain, ready to append
    after `gtop._preamble(...)` and a stimulus source.

    `tag` names the chain's nets (`_core_extracted`) and defaults to this
    module's own; a deck whose manifest reads `se_*` nets passes `tag="se"`.
    The text ends with a single newline, so a deck that appends it to a list
    of lines and joins with newlines has one blank line between the chain
    and whatever follows it. `drive` is `_core_extracted`'s.
    """
    pins, core_text = core_pins(top)
    body = "\n".join(_core_extracted(tag, "0", pins, top, drive)) + "\n"
    lib = (
        gtop.comparator_block()
        + "\n"
        + gtop.sar.library()
        + "\n"
        + core_text
        + "\n"
    )
    return lib + "\n" + body, pins


def conversion_chain_lines(top: str = "ADC_TOP", *, tag: str = TAG,
                           core: str = "extracted",
                           pdk: PDK.Pdk | None = None,
                           shadow: bool = False) -> list[str]:
    """The comparator + SAR-controller library and one wired conversion
    chain, as the lines a hand-rolled `compose_deck()` in this directory
    appends after `gtop._preamble(...)` and its stimulus -- the line-list
    counterpart of :func:`library_and_core` (issue #1091), for the decks
    that helper cannot serve (issue #1134).

    `library_and_core()` returns one text block for the three `se`-tagged
    #13 decks. `verify_extracted_core_conversion.py`,
    `measure_extracted_gain_err.py` and `probe_gain_err_settling.py` build
    their decks from a list of lines -- through
    :func:`compose_transient_deck` since #1196, which forwards their
    `core` / `pdk` / `shadow` here -- the latter two add issue #98's
    `--core schematic` control arm, and both gain-error decks append the
    ideal-shadow reference. Each assembled all of that itself, and the
    copies drifted: the settling probe bound the MiM wrapper into extracted
    decks that never reference it, and both schematic arms fell through a
    silent `else:` to the extracted core on an unrecognised `core`.

    `core="extracted"` (the default) emits `gtop.comparator_block()`,
    `gtop.sar.library()`, the remediated `.SUBCKT` and `_core_extracted()`
    -- exactly :func:`library_and_core`'s SPICE lines -- plus
    `shadow_dac_and_error(tag)` when `shadow=True`, which is what a deck
    whose claim is defined against the ideal reference needs.

    `core="schematic"` (issue #98's control) emits the same two libraries,
    then `harness.runner.mim_wrapper_subckts(pdk)` immediately ahead of
    `gtop.library()` and `gtop._core(tag, "0")` -- the very body the
    schematic bench's `inl_netlist()` emits. The wrapper goes there because
    `gtop.library()`'s `adc_cdac_cell` instantiates the stable alias
    `mim_cap_2f0`, which the harness binds per PDK variant, and ngspice
    needs the definition before the instance. The extracted `.SUBCKT` calls
    the native PDK subckt directly (`remediate_extracted.py`'s `MIM_SUBCKT`),
    so the extracted arm emits no wrapper at all. `shadow` is a no-op on
    this arm: `_core()` already carries the ideal-shadow reference, and
    emitting it again would double-define the same b-sources.

    Raises `ValueError` on any `core` but those two, and on
    `core="schematic"` without a `pdk` to bind the alias from.
    """
    if core not in ("extracted", "schematic"):
        raise ValueError(
            f"unrecognised core {core!r} -- expected 'extracted' or "
            "'schematic'; refusing to guess which analog core to wire"
        )
    lines = [gtop.comparator_block(), gtop.sar.library()]
    if core == "schematic":
        if pdk is None:
            raise ValueError(
                "core='schematic' instantiates the mim_cap_* aliases, which "
                "the harness binds per PDK variant -- pass pdk="
            )
        return [
            *lines,
            "",
            *RUN.mim_wrapper_subckts(pdk),
            gtop.library(),
            *gtop._core(tag, "0"),
        ]
    pins, core_text = core_pins(top)
    lines += [core_text, *_core_extracted(tag, "0", pins, top)]
    if shadow:
        lines += shadow_dac_and_error(tag)
    return lines


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument(
        "--top", default="ADC_TOP", choices=["ADC_TOP", "ADC_BLOCK"],
        help="ADC_TOP keeps the comparator schematic-level (Scope item 0's "
             "own wording); ADC_BLOCK bakes the comparator INTO the "
             "extracted core too (its .SUBCKT exposes cmpclk/dout/doutb/"
             "ibias pins, wired directly onto the controller -- see "
             "_core_extracted()'s ADC_BLOCK branch) for the "
             "comparator-inclusive follow-up (sim/extracted-delta-summary.md "
             "SS6.4).",
    )
    args = ap.parse_args(argv)
    text, pins = library_and_core(args.top)
    sys.stdout.write(f"* {len(pins)} extracted-core pins wired, tag={TAG!r}\n")
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
