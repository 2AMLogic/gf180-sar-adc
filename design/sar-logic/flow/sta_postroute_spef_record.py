"""Render the `<rid>.mcu7t5v0.sta_postroute_spef.md` evidence record from the
`.audit.json` that `sta_postroute_spef.py` writes (issue #481). Pure
formatting: every number comes from that JSON, so the record and the JSON
cannot disagree. Import-only.

The summary block states the exit status the driver returns for the evidence
being rendered (issue #1028): before that, "exits 1" and "every corner is
rejected" were printed unconditionally, including for an accepted run.
"""

from __future__ import annotations

#: The corner whose gate reasons lead the "Why rejected" bullet.
TT = "tt_025C_3v30"

_NO_REASON = "(no gate reason recorded)"


def exit_status(ev: dict) -> int:
    """The status `sta_postroute_spef.run_spef_mode` exits with for this
    evidence, re-derived from the two decisions its tail makes, in its order:
    a negative control that was not rejected for its own defect is 2 and
    outranks the corners; otherwise a rejected corner is 1; otherwise 0."""
    if not all(c["meaningful"] for c in ev["negative_controls"]):
        return 2
    if not all(c["accepted"] for c in ev["corners"]):
        return 1
    return 0


def _why_rejected(cs: list) -> str:
    """The "Why rejected" bullet. `TT`'s reasons lead whenever it is rejected;
    every other rejected corner's own reasons follow when they differ, so no
    rejected corner is left undescribed (issue #1028)."""
    tt = next(c for c in cs if c["corner"] == TT)
    rejected = [c for c in cs if not c["accepted"]]
    if not rejected:
        return f"- **Why rejected**: no corner is rejected; `{TT}` recorded no gate reasons."
    groups: dict[tuple, list] = {}
    for c in rejected:
        groups.setdefault(tuple(c["gate_reasons"]), []).append(c["corner"])
    # Flat (unlabelled) reasons only when one group covers every rejected corner.
    flat: set[tuple] = set()
    if tt["accepted"]:
        head = f"- **Why rejected**: `{TT}` is accepted and recorded no gate reasons. The rejected corners' own gate reasons:"
    else:
        if len(groups) == 1:
            flat.add(tuple(tt["gate_reasons"]))
            same = (
                "every corner is rejected for these same reasons"
                if len(rejected) == len(cs)
                else "every rejected corner is rejected for these same reasons"
            )
        else:
            same = "rejected corners' reasons differ; each group of corners follows"
        head = f"- **Why rejected** (`{TT}`; {same}):"
    lines = []
    for key, names in groups.items():
        reasons = list(key) or [_NO_REASON]
        if key in flat:
            lines += [f"  - {r}" for r in reasons]
        else:
            lines.append("  - " + ", ".join(f"`{n}`" for n in names) + ":")
            lines += [f"    - {r}" for r in reasons]
    return "\n".join([head] + lines)


def _supersedes(ev: dict, code: int) -> str:
    """The baseline bullet. Only a run that passed the gate from a clean tree
    takes over from the no-SPEF baseline as the cited bounded evidence."""
    base = f"`{_baseline(ev)}`"
    # This run only establishes its own outcome; which record is currently cited
    # is stated by the live README, never by a later run's receipt.
    if code == 2:
        # A broken negative control disqualifies the run whatever the corners did,
        # so do not claim a corner was rejected (all five may have passed).
        return (
            f"- **This record does not supersede** {base}: this run's negative control\n"
            "  was not rejected for its own defect (the gate is broken), so it does not\n"
            "  qualify as bounded timing evidence whichever way the corners went. The\n"
            "  record currently cited is named by the README, not by this run."
        )
    if code != 0:
        return (
            f"- **This record does not supersede** {base}: this run's gate rejected at\n"
            "  least one corner, so it does not qualify as bounded timing evidence. The\n"
            "  record currently cited is named by the README, not by this run."
        )
    if ev["working_tree_dirty"]:
        return (
            f"- **This record does not supersede** {base} on its own: every corner passed this\n"
            "  gate, but the working tree was DIRTY at run time, so this run is a\n"
            "  qualification run only. The record currently cited is named by the README,\n"
            "  not by this run."
        )
    return (
        f"- **This record supersedes** {base} as the cited bounded timing evidence, within\n"
        "  the limits stated here: SPEF-annotated, ideal clock, one nominal lumped no-R\n"
        "  extraction. It is not propagated-clock or RC closure."
    )


def _f(x, fmt="+.4f"):
    return "n/a" if x is None else format(x, fmt)


def _ann_row(c: dict) -> str:
    a = c["spef_annotation"] or {}
    w = c["reader_warnings"] or {}
    return (
        f"| `{c['corner']}` | {c['clock_mode']} | {a.get('nets_annotated')}/{a.get('nets_total')} "
        f"| {a.get('design_nets_annotated')}/{a.get('design_nets_total')} "
        f"| {a.get('reader_warning_count')} ({w.get('touching_design_records', 'n/a')} on design nets) "
        f"| {a.get('unannotated_driver_count')} | {a.get('partially_unannotated_driver_count')} "
        f"| {a.get('delay_changed')} | {a.get('annotation_complete')} "
        f"| **{'ACCEPTED' if c['accepted'] else 'REJECTED'}** |"
    )


def _timing_row(c: dict) -> str:
    s, r, d = c["spef"], c["ref"], c["delta_spef_minus_ref"]
    return (
        f"| `{c['corner']}` | {s.get('timing_status')} "
        f"| {_f(r['worst_slack_ns'])} | {_f(s['worst_slack_ns'])} | {_f(d['worst_slack_ns'])} "
        f"| {_f(r['worst_hold_slack_ns'])} | {_f(s['worst_hold_slack_ns'])} | {_f(d['worst_hold_slack_ns'])} "
        f"| {s.get('setup_violation_count')}/{s.get('hold_violation_count')} "
        f"| {_f(r['fmax_mhz'], '.2f')} / {_f(s['fmax_mhz'], '.2f')} |"
    )


def _repro_row(c: dict) -> str:
    d = c["delta_ref_minus_baseline"]
    nonzero = {k: v for k, v in d.items() if v not in (0, 0.0, None)}
    return (
        f"| `{c['corner']}` | {_f(c['baseline']['worst_slack_ns'])} | {_f(c['ref']['worst_slack_ns'])} "
        f"| {_f(c['baseline']['worst_hold_slack_ns'])} | {_f(c['ref']['worst_hold_slack_ns'])} "
        f"| {'identical' if not nonzero else ', '.join(f'{k} {v:+g}' for k, v in nonzero.items())} |"
    )


def _static_lines(st: dict) -> str:
    out = []
    by: dict[str, list] = {}
    for e in st["errors"]:
        by.setdefault(e["check"], []).append(e)
    for check, es in sorted(by.items()):
        nets = [e.get("net") for e in es if e.get("net")]
        pins = sorted({p for e in es for p in e.get("def_pins_on_net", [])})
        extra = f" (DEF top-level pins on those nets: {', '.join(pins)})" if pins else ""
        ports = sorted({p for e in es for p in e.get("ports", [])})
        extra += f" (ports: {', '.join(ports)})" if ports else ""
        out.append(f"  - **error `{check}`** x{len(es)}" + (f": {', '.join(nets)}" if nets else "") + extra)
    for i in st["info"]:
        detail = {k: v for k, v in i.items() if k not in ("check", "detail")}
        out.append(f"  - info `{i['check']}`: {detail}" + (f" -- {i['detail']}" if i.get("detail") else ""))
    return "\n".join(out) if out else "  - none"


def render(ev: dict, when) -> str:
    cs = ev["corners"]
    tc = ev["toolchain"]
    ex = ev["extraction"]
    st = ev["static_audit"]
    accepted = [c for c in cs if c["accepted"]]
    rejected = [c for c in cs if not c["accepted"]]
    code = exit_status(ev)
    why = _why_rejected(cs)
    # The rejected-nets failure mode (klayout-tools#2880 gap 1) is narrated only
    # when this run's own static audit found something to narrate.
    has_findings = bool(st["nets_with_errors"] or st["errors"])
    witness = st.get("timed_path_witness") or {}
    witness_lines = "\n".join(f"  - `{w}`" if w else f"  - `{n}`: no register reached" for n, w in witness.items())
    conn_sentence = (
        f"All {st['counts']['def_signal_nets']} DEF signal nets have a `*D_NET` whose `*I` set equals the DEF's own `NETS` connections."
        if st.get("conn_sets_all_match")
        else "Some DEF signal nets' `*I` sets differ from the DEF's `NETS` connections (`conn_mismatch` above)."
    )
    tt_w = (next(c for c in cs if c["corner"] == TT)["reader_warnings"]) or {}
    ctl_rows = "\n".join(
        f"| `{c['name']}` | {c['derivation']} | `{c['spef_sha256'][:16]}...` "
        f"| {(c['spef_annotation'] or {}).get('design_nets_annotated')}/{(c['spef_annotation'] or {}).get('design_nets_total')}, "
        f"missing sample {(c['spef_annotation'] or {}).get('design_nets_missing_sample')}, "
        f"delay_changed {(c['spef_annotation'] or {}).get('delay_changed')} "
        f"| {'REJECTED' if c['rejected'] else 'ACCEPTED'} | {'yes' if c['detected_specifically'] else 'NO'} |"
        for c in ev["negative_controls"]
    )
    lib_rows = "\n".join(f"  - `{name}`: `{h}`" for name, h in ev["liberty_sha256"].items())
    in_rows = "\n".join(f"  - `{p}`: `{h}`" for p, h in ev["inputs_sha256"].items())
    deck = tc.get("extract_deck") or {}
    totals = ex["totals"]
    outs = ev["output_ports_without_output_delay"]
    ins = ev["input_ports_without_input_delay"]

    if has_findings:
        how_to_read = f"""How to read this: {conn_sentence} The `port_name_mismatch`
nets are the findings that matter. On each of them the DEF attaches a
top-level PIN with a *different* name (e.g. PIN `c0` on NET `c0_r`; Verilog
`assign c0 = c0_r`). The SPEF declares `*P <net>` and writes the net's hub as
the bare net name, which OpenSTA resolves as a non-existent port. This is
klayout-tools#2880 gap 1 (open). The floating-output pins are CTS dummy-load
outputs with no net (gap 2). They are not on any timed path, but OpenSTA
counts them as unannotated drivers, which by itself keeps
`annotation_complete` false on this macro."""
        witness_block = f""" The STA-1656
records are every RC element on the `port_name_mismatch` nets, so those
nets carry **no** parasitics in the SPEF runs. Each is on a timed register path
(computed by `spef_audit.timed_path_witness` from the Verilog and Liberty
pin directions):

{witness_lines}"""
        timing_note = f"""These SPEF numbers are **partially annotated**: real lumped C on the
accepted nets, nothing on the {len(st['nets_with_errors'])} rejected nets. They are shown so that the
measured movement is visible. They are not a timing-closure result."""
        close_first = """1. klayout-tools#2880 gaps 1 and 2: `*P` under the DEF PIN name with an
   internal hub, and no `*D_NET` for floating cell outputs. Then a re-run of
   this driver, unchanged. The gate and controls are already in place."""
    else:
        how_to_read = f"""How to read this: {conn_sentence} The static audit reported no
error findings in this run, so any gate rejection comes from the reasons listed
under "Why rejected" and in the annotation table below."""
        witness_block = ""
        timing_note = (
            f"""The static audit rejected no nets in this run. {len(rejected)} of {len(cs)} corners are
nonetheless REJECTED by the annotation gate (reasons above), so their slack is not a
real-parasitics measurement. The numbers are shown so that the measured movement is
visible. They are not a timing-closure result."""
            if rejected
            else """The static audit rejected no nets and every corner passed the annotation gate. The
ideal-clock and nominal-extraction limits above still apply, so this is not a signoff result."""
        )
        uniq = list(dict.fromkeys(r for c in rejected for r in c["gate_reasons"]))
        close_first = (
            "1. Resolve the gate reasons this run recorded (rejected corners: "
            + ", ".join(f"`{c['corner']}`" for c in rejected)
            + "), then re-run this driver, unchanged. The gate and controls are already in place:\n"
            + "\n".join("   - " + r for r in uniq)
            if rejected
            else "1. Nothing: every corner passed the annotation gate in this run."
        )

    return f"""\
# Record {ev['record_id']}

- **Record ID**: {ev['record_id']}
- **Claim under test**: the committed routed `sar_ctrl_a` macro (#274/#279), with
  interconnect parasitics extracted from its own routed GDS by `klt extract`
  and annotated into `klt sta` through the `spef` request field, meets
  DR-0003's 62.5 ns clock at the same five `gf180mcu_fd_sc_mcu7t5v0` corners
  as the baseline record `{_baseline(ev)}`. Issue #481.
- **Verdict**: **{ev['verdict']}**. {len(accepted)} of {len(cs)} corners passed the annotation
  gate ({', '.join(c['corner'] for c in rejected) or 'none'} rejected). A rejected corner's slack is
  **not** a real-parasitics measurement and is not quoted as one. The driver
  does not fall back to the unannotated timing, and exits {code}.
{why}
- **Negative controls**: {ev['controls_verdict']}.
- **Clock mode (every run, both SPEF and reference)**: ideal SDC clock, read from
  each retained generated script (hash-matched to `engine_log.script_sha256`).
  It contains `create_clock` and no `set_propagated_clock`. `klt sta` has no
  propagated-clock mode: klayout-tools#2739 (open). The propagated-clock half of
  #481 was **not run**.
- **Interconnect corner**: one nominal extraction, used at all five Liberty
  corners. No RC-corner sweep is claimed (klayout-tools#2858, open).
{_supersedes(ev, code)}

## Provenance

- **Inputs (sha256)**: the fixed routed macro, read only and unchanged.
{in_rows}
  - The DEF hash equals the baseline responses' `provenance.input.content_hash`{_same_def(ev)}.
    The GDS hash equals `klt extract`'s own `provenance.input.content_hash` and
    the P&R record's DRC report ({_drc_report(ev)}).
- **SPEF**: `{ex['spef']}`, sha256 `{ex['spef_sha256']}`
  (`*DATE` is a fixed placeholder, klayout-tools#1627, so a re-run on the same
  inputs and toolchain should reproduce these bytes). SPICE side-output
  sha256 `{ex['netlist_sha256']}` (not committed).
- **Extraction command** (run from the repo root, with `PDK_ROOT`/`PDK` set):
  `{' '.join(ex['argv'])}`
- **Liberty (sha256)**, each equal to `klt sta`'s per-corner `provenance.deck.content_hash`:
{lib_rows}
- **Toolchain**: `{tc['klt']}`; KLayout `{tc['klayout']}`; OpenROAD `{tc['openroad']}`;
  PDK `{tc['pdk']['variant']}`, open_pdks `{tc['pdk']['open_pdks']}` (via {tc['pdk']['source']});
  extraction deck `{deck.get('name')}` `{deck.get('content_hash')}` (options `{deck.get('options')}`).
  The baseline record ran on klt {_baseline_klt(ev)}. `layout/toolchain.json` pins
  `klayout-tools==0.10.0` for the `layout/` DRC/LVS flow. This run used the
  `{tc['klt']}` build recorded above, which provides every flag this mode checks for.
- **Reproducibility**: working tree {'DIRTY at run time: re-run against a clean checkout before trusting this record' if ev['working_tree_dirty'] else 'clean'} at commit
  `{ev['commit']}`. Re-run: `python3 design/sar-logic/flow/sta_sar_ctrl_postroute.py --spef`,
  with the `{tc['klt']}` build recorded above first on `PATH`, ahead of any other
  `klt` (a different build, e.g. a host-provisioned one, may not reproduce this record).
- **Timestamp / author**: {when.strftime('%Y-%m-%d %H:%M:%S UTC')}, `design/sar-logic/flow/sta_postroute_spef.py` (agent-run)

## Extraction model (what the SPEF is, and is not)

`klt extract --parasitics` on the `gf180mcu` deck, which is a curated starter
subset (not foundry RCX). It extracted {totals['r_count']} R, {totals['c_count']} ground C and {totals['cc_count']}
coupling C: total {_f(totals['total_capacitance_ff'], '.1f')} fF ground and {_f(totals['total_coupling_capacitance_ff'], '.2f')} fF
coupling. The model is a lumped star per net. Each `*I inst:pin` hangs off
the net's hub through a 0-ohm leg (klayout-tools `docs/cli/extract.md`,
`--def-net-connections`), so OpenSTA sees each net as a lumped capacitance
with **no wire resistance between driver and loads** (klayout-tools#2880 gap
3). Lateral same-layer coupling is modelled only for `--critical-net` nets,
and none were named. Even a fully accepted run of this model would be
evidence about wire *capacitance*, not signoff-grade RCX.

Extraction warnings, verbatim:
{chr(10).join('- ' + w for w in ex['warnings'] or [])}

`--def-pins` is the documented automatic port-set source for a
DEF-to-GDS-merged layout (`docs/cli/extract.md`, "Pair `--spef` with
`--pins`"). Without it, every routed net is declared a top-level port.
OpenSTA then resolves each bare hub node as a missing port and drops every
RC element, which control `nodefpins` below demonstrates.

## Static SPEF / DEF / Verilog / Liberty agreement audit

`spef_audit.audit_agreement`. It runs before STA, needs no tool, and names
what OpenSTA's counts only total.

- Units/delimiters: SPEF `*C_UNIT {st['spef_header'].get('C_UNIT')}`, `*R_UNIT {st['spef_header'].get('R_UNIT')}`,
  `*T_UNIT {st['spef_header'].get('T_UNIT')}`, `*DIVIDER {st['spef_header'].get('DIVIDER')}`, `*DELIMITER {st['spef_header'].get('DELIMITER')}`,
  `*BUS_DELIMITER {st['spef_header'].get('BUS_DELIMITER')}`. These are checked against FF/OHM and the DEF's
  `DIVIDERCHAR`/`BUSBITCHARS`.
- Counts: {st['counts']}
- Liberty signal-pin sets identical across the five corners: {ev['liberty_signal_pins_identical_across_corners']}
- Findings:
{_static_lines(st)}

{how_to_read}

## Annotation evidence per corner (SPEF runs)

| Corner | Clock | SPEF nets named in design | Design nets named by SPEF | Reader warnings discarded | Unannotated drivers | Partially unannotated drivers | delay_changed | klt annotation_complete | Gate |
|---|---|---|---|---|---|---|---|---|---|
{chr(10).join(_ann_row(c) for c in cs)}

Reader-warning classification (`tt_025C_3v30`, from the retained OpenROAD
log): {tt_w.get('by_code')}. Records on design nets: {tt_w.get('touching_design')}.
Non-design: {tt_w.get('non_design')}. The STA-1650 records are SPEF nets the
design does not have (flat extraction's intra-cell `$N` nets and the
sub-cell labels `Z`/`ZN`). They are expected and not timed.{witness_block}

## Timing, SPEF run vs. same-toolchain unannotated reference

{timing_note}

| Corner | timing_status | Setup ref (ns) | Setup SPEF (ns) | delta | Hold ref (ns) | Hold SPEF (ns) | delta | SPEF setup/hold violators | Fmax ref / SPEF (MHz) |
|---|---|---|---|---|---|---|---|---|---|
{chr(10).join(_timing_row(c) for c in cs)}

## Reference reproduces the committed baseline

The reference request is the baseline's request with relative paths, run on
this record's toolchain:

| Corner | Baseline setup | Reference setup | Baseline hold | Reference hold | Other field deltas |
|---|---|---|---|---|---|
{chr(10).join(_repro_row(c) for c in cs)}

**{_baseline_note_head(ev)}.** {_baseline_note_body(ev, tc)}

## Unconstrained endpoints

`timing_status` is `constrained` at every corner (table above). `klt sta`
reports no count of unconstrained endpoints (klayout-tools#2780, open).
Structurally, the request sets no `input_delay_ns`/`output_delay_ns`, which is
the same as the baseline. So the {len(outs)} output ports ({', '.join(outs[:6])}, ...) are unconstrained
endpoints and the {len(ins)} non-clock inputs are unconstrained startpoints,
by construction, in both this run and the baseline. Only register-to-register
paths are timed. This is unchanged from the baseline and not a regression.

## Negative controls (`tt_025C_3v30`)

Each control must be rejected by the same gate, *for its own defect*: the
specific net is reported missing, or `delay_changed` goes false while the
real SPEF's is true. Control SPEFs are scratch files under the gitignored
`design/sar-logic/flow/sar_ctrl/reports/.klt/spef_481/`, re-derived by the
driver. Their hashes are listed, and their `klt sta` request/response JSON is
committed as `{ev['record_id'].rsplit('.', 1)[0]}.sta_postroute_spef_negctl_<name>.sta_{{request,response}}.json`.
They are never the real SPEF.

| Control | Derivation | SPEF sha256 | klt annotation evidence | Gate | Detected its own defect |
|---|---|---|---|---|---|
{ctl_rows}

## What would close this

{close_first}
2. klayout-tools#2739 for a propagated clock, and #2858 for interconnect
   corners. Until then the "ideal clock" and "nominal extraction" limits
   stand.

## Links

- Driver: `design/sar-logic/flow/sta_sar_ctrl_postroute.py --spef` (`sta_postroute_spef.py`, `spef_audit.py`)
- Machine-readable evidence: `design/sar-logic/flow/sar_ctrl/reports/{ev['record_id']}.audit.json`
- Per-corner requests/responses: `.../reports/{ev['record_id'].rsplit('.', 1)[0]}.sta_postroute_{{ref,spef}}_<corner>.sta_{{request,response}}.json`
- `klt extract` response (long lists trimmed to their length): `.../reports/{ev['record_id'].rsplit('.', 1)[0]}.sar_ctrl.extract_response.json`
- Baseline: `design/sar-logic/flow/sar_ctrl/records/{_baseline(ev)}.md`
"""


def _baseline(ev: dict) -> str:
    """The no-SPEF baseline record this run's reference is compared against.
    A receipt minted before the driver recorded its baseline (#481's own)
    names the one its prose always named."""
    return (ev.get("baseline") or {}).get("record") or _LEGACY_BASELINE


#: The baseline of every receipt minted before `--baseline-rid` existed.
_LEGACY_BASELINE = "20260915-093934-7ab8971.mcu7t5v0.sta_postroute"
_LEGACY_DRC_REPORT = "20260915-000027-3a9a8ba.mcu7t5v0.pnr_drc.json"


def _baseline_klt(ev: dict) -> str:
    """The klt the baseline responses were minted on, from their own
    `provenance.klt_version`; the legacy baseline's for an older receipt."""
    return (ev.get("baseline") or {}).get("klt") or "0.4.0"


def _same_def(ev: dict) -> str:
    """What the run checked about its baseline's DEF, or nothing for a
    receipt minted before it checked. A baseline on another DEF is named, not
    papered over: the reference column then describes another geometry."""
    baseline = ev.get("baseline") or {}
    if "same_def" not in baseline:
        return ""
    if baseline["same_def"]:
        return " (checked this run: the same DEF)"
    return f" (checked this run: NOT the same DEF -- the baseline read `{baseline['input_content_hash']}`)"


def _drc_report(ev: dict) -> str:
    """The P&R DRC report whose input hash equals the GDS, as the run
    checked it; a receipt minted before the check keeps the name its prose
    always used."""
    drc = ev.get("pnr_drc")
    if not drc:
        return f"`{_LEGACY_DRC_REPORT}`"
    return f"`{drc['report']}`, whose `provenance.input.content_hash` this run checked equal to the GDS"


def _baseline_note_head(ev: dict) -> str:
    if ev.get("baseline") is None:
        return "Correction to how the baseline is described"
    return "How the baseline is described"


def _baseline_note_body(ev: dict, tc: dict) -> str:
    if ev.get("baseline") is None:
        return f"""The baseline record and
`layout/adc-top/sar_ctrl/README.md` say OpenSTA "estimated RC from the DEF
geometry". The generated `klt sta` script ({tc['klt']} here, and `post_route_sta.py`
at klt v0.4.0) has no `estimate_parasitics`/`set_wire_rc` step. `docs/cli/sta.md`
describes the no-`spef` case as "unannotated, LEF-capacitance-only". The
`nodefpins` control below also shows that a SPEF which annotates nothing
leaves every path byte-identical to the reference. The baseline numbers
therefore include **no wire parasitics at all**, only Liberty pin
capacitance. The 20260915 record is append-only and is not edited. This
record and the macro README carry the correction."""
    baseline = ev["baseline"]
    geometry = (
        "on the same DEF as this run"
        if baseline["same_def"]
        else f"on another DEF (`{baseline['input_content_hash']}`), so its numbers time another geometry"
    )
    return f"""The baseline is the no-SPEF post-route record
`{_baseline(ev)}`, minted on klt `{baseline['klt']}` {geometry}. The generated
`klt sta` script ({tc['klt']} here) has no `estimate_parasitics`/`set_wire_rc`
step: `docs/cli/sta.md` describes the no-`spef` case as "unannotated,
LEF-capacitance-only", and the `nodefpins` control below shows that a SPEF
which annotates nothing leaves every path byte-identical to the reference.
The baseline numbers therefore include **no wire parasitics at all**, only
Liberty pin capacitance -- the correction issue #481's records state about
the 20260915 baseline's "estimated RC" description, which
`layout/adc-top/sar_ctrl/README.md` carries."""
