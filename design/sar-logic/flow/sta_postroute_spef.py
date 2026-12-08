"""`sta_sar_ctrl_postroute.py --spef`: extracted-SPEF, five-corner STA of the
committed routed `sar_ctrl_a` macro, with an annotation gate and negative
controls (issue #481). See that driver's module docstring, "Extracted-SPEF
mode", for the contract. This module holds the orchestration; the pure
parsing/audit/gate logic is in `spef_audit.py` (unit-tested without tools).

Import-only: nothing runs at import time.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import spef_audit as audit
import sta_sar_ctrl_postroute as base
import sta_toolchain_pin as toolchain_pin
from flow_env import (
    CLOCK_PORT,
    CORNERS,
    LIB_TAG,
    RECORDS_DIR,
    REPORTS_DIR,
    TOP,
    git,
    klt_version,
    liberty_path,
    run_klt_json,
    sha256,
    sta_request,
    working_tree_dirty,
    # `run_spef_mode`'s `write_record: bool` parameter shadows the bare name inside it.
    write_record as _write_record,
)

REPO_ROOT = base.REPO_ROOT
ROUTED_DEF = base.ROUTED_DEF
ROUTED_GDS = REPO_ROOT / "layout" / "adc-top" / "sar_ctrl" / "sar_ctrl.gds"
ROUTED_V = REPO_ROOT / "layout" / "adc-top" / "sar_ctrl" / "sar_ctrl.v"

#: Scratch for the derived negative-control SPEFs and the extraction's SPICE
#: side output. `design/sar-logic/flow/**/.klt/` is gitignored, and it sits
#: under the request directory, which the `openroad` Docker wrapper mounts.
SCRATCH = REPORTS_DIR / ".klt" / "spef_481"

#: The no-SPEF post-route baseline the reference run is compared against, by
#: default: the per-corner record the #481 receipt read (`--baseline-rid`
#: names another -- a re-route's own baseline, minted on the same DEF). The
#: record states which, and the klt it ran on, from the responses themselves.
BASELINE_RID = "20260915-093934-7ab8971"

#: The negative-control net. In the routed DEF, `_010_` is `( _219_ D ) (
#: _171_ Z )`: a flop D pin, i.e. a timed setup/hold endpoint, and it is fully
#: annotated in the real SPEF. `_check_negctl_net` asserts both properties
#: rather than trusting this comment.
NEGCTL_NET = "_010_"
NEGCTL_CORNER = "tt_025C_3v30"

#: Lists in the `klt extract` response longer than this are replaced by their
#: length in the committed copy (`devices`/`nets` are ~4 MB). The extraction
#: is deterministic and re-runnable, and the SPEF itself is committed in full.
TRIM_LIST_OVER = 200


class SpefModeError(RuntimeError):
    pass


def _rel(p: Path) -> str:
    return str(p.relative_to(REPO_ROOT))


def extract_argv(spef: Path, netlist: Path, *, def_pins: bool) -> list[str]:
    argv = [
        "klt", "extract", _rel(ROUTED_GDS),
        "--deck", "gf180mcu", "--top", TOP,
        "--parasitics", "--spef", _rel(spef),
        "--def-net-names", "--def-net-connections", _rel(ROUTED_DEF),
    ]
    if def_pins:
        argv += ["--def-pins", _rel(ROUTED_DEF)]
    return argv + ["-o", _rel(netlist), "--format", "json"]


def run_extract(pdk, argv: list[str]) -> dict:
    # `argv` is the full recorded command line; run_klt_json re-adds `klt` and `--format json`.
    assert argv[0] == "klt" and argv[-2:] == ["--format", "json"], argv
    resp = run_klt_json(REPO_ROOT, pdk, argv[1:-2], error_cls=SpefModeError, label="klt extract", pass_pdk=False)
    for w in resp.get("warnings") or []:
        if "found no DEF net-name" in w:
            raise SpefModeError(f"klt extract --def-net-names recovered no DEF net names: {w}")
    promo = resp.get("def_pin_promotion")
    if promo is not None and promo.get("unmatched"):
        raise SpefModeError(f"--def-pins: DEF PINS with no extracted net: {promo['unmatched']}")
    return resp


def trim(obj, path: str = "", trimmed: dict | None = None):
    """Copy of `obj` with long lists replaced by their length; `trimmed`
    collects `{json_path: original_length}`."""
    if isinstance(obj, dict):
        return {k: trim(v, f"{path}.{k}" if path else k, trimmed) for k, v in obj.items()}
    if isinstance(obj, list) and len(obj) > TRIM_LIST_OVER:
        if trimmed is not None:
            trimmed[path] = len(obj)
        return f"<trimmed: {len(obj)} entries>"
    if isinstance(obj, list):
        return [trim(v, path, trimmed) for v in obj]
    return obj


def build_request(corner: str, spef: Path | None) -> dict:
    """Same request as the baseline mode, but with paths relative to the
    request file's own directory (`docs/cli/sta.md`), so the committed JSON
    re-runs from any checkout rather than naming this host's paths."""
    return sta_request(ROUTED_DEF, corner=corner, request_dir=REPORTS_DIR, spef=spef)


def engine_evidence(response: dict) -> tuple[str | None, str]:
    """(retained OpenROAD log text or None, clock mode). The clock mode is
    read from the generated script itself, accepted only if its hash matches
    the response's own `engine_log.script_sha256`."""
    el = response.get("engine_log") or {}
    klt_dir = REPORTS_DIR / ".klt" / "sta"
    log = None
    inv = el.get("invocation_id")
    if inv:
        d = klt_dir / "openroad-logs" / inv
        parts = [d / "stdout.log", d / "stderr.log"]
        if all(p.is_file() for p in parts):
            log = "\n".join(p.read_text(errors="replace") for p in parts)
    clock = "unverified (generated script not retained or hash mismatch)"
    script = klt_dir / (el.get("script_name") or "")
    if el.get("script_name") and script.is_file() and sha256(script) == el.get("script_sha256"):
        text = script.read_text()
        if "create_clock" not in text:
            clock = "none (no create_clock in generated script)"
        elif "set_propagated_clock" in text:
            clock = "propagated"
        else:
            clock = "ideal"
    return log, clock


def sta(pdk, name: str, request: dict) -> dict:
    req_path = REPORTS_DIR / f"{name}.sta_request.json"
    resp_path = REPORTS_DIR / f"{name}.sta_response.json"
    response = base.run_sta(pdk, request, req_path)
    log, clock = engine_evidence(response)
    resp_path.write_text(json.dumps(response, indent=2) + "\n")
    return {"name": name, "response": response, "log": log, "clock_mode": clock}


_FIELDS = (
    "worst_slack_ns", "total_negative_slack_ns", "worst_hold_slack_ns", "total_negative_hold_slack_ns",
    "setup_violation_count", "hold_violation_count", "fmax_mhz", "clock_skew_ns", "estimated_power_mw",
)


def _delta(a: dict, b: dict) -> dict:
    out = {}
    for f in _FIELDS:
        x, y = a.get(f), b.get(f)
        out[f] = None if x is None or y is None else round(y - x, 6)
    return out


def _check_negctl_net(def_: audit.Def, real_resp: dict) -> None:
    conns = def_.nets.get(NEGCTL_NET)
    if not conns or not any(p == "D" for _, p in conns):
        raise SpefModeError(f"negative-control net {NEGCTL_NET} is not a flop-D net in the DEF: {conns}")
    missing = (real_resp.get("spef_annotation") or {}).get("design_nets_missing_sample") or []
    if NEGCTL_NET in missing:
        raise SpefModeError(f"negative-control net {NEGCTL_NET} is already missing from the real SPEF")


def check_pnr_drc(report: str, gds_hash: str) -> dict:
    """The P&R run's `klt drc` report this receipt is bound to, and the one
    fact the record states about it: that its `provenance.input.content_hash`
    is this run's GDS. Checked here, never asserted -- a report naming
    another stream is refused (`--drc-report` named the wrong file)."""
    doc = json.loads((REPO_ROOT / report).read_text())
    got = ((doc.get("provenance") or {}).get("input") or {}).get("content_hash")
    if got != gds_hash:
        raise SpefModeError(
            f"--drc-report {report} read {got}, not this run's GDS {gds_hash}: it grades another stream"
        )
    return {"report": report, "input_content_hash": got, "matches_gds": True}


def record_toolchain(pdk, ext: dict, openroad_version) -> dict:
    """The evidence's `toolchain` block: the tools, and the PDK by identity.

    The block enters the committed audit JSON and, through
    `sta_postroute_spef_record.render`, the record. `Pdk.discovery` names how
    the install was found (`search_root`, `PDK_ROOT`, ...) and never the
    search root it was found under, which is machine-local configuration
    (#1255).
    """
    return {
        "klt": klt_version(REPO_ROOT),
        "klayout": ext.get("provenance", {}).get("klayout_version"),
        "openroad": openroad_version,
        "pdk": {"variant": pdk.variant, "open_pdks": pdk.version, "source": pdk.discovery},
        "extract_deck": ext.get("provenance", {}).get("deck"),
    }


def run_spef_mode(
    *, pdk, rid: str, when, write_record: bool, baseline_rid: str = BASELINE_RID,
    drc_report: str | None = None,
) -> int:
    pin_err = toolchain_pin.pin_error()
    if pin_err:
        print(f"ERROR: {pin_err}", file=sys.stderr)
        return 1
    SCRATCH.mkdir(parents=True, exist_ok=True)
    prefix = f"{rid}.{LIB_TAG}"

    inputs = {_rel(p): sha256(p) for p in (ROUTED_DEF, ROUTED_GDS, ROUTED_V)}
    libs = {c: liberty_path(pdk, c) for c, _ in CORNERS}
    lib_hashes = {c: sha256(p) for c, p in libs.items()}
    pnr_drc = None
    if drc_report:
        try:
            pnr_drc = check_pnr_drc(drc_report, "sha256:" + inputs[_rel(ROUTED_GDS)])
        except (SpefModeError, OSError, ValueError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
    #: What the record says of its baseline, read from the baseline responses
    #: themselves: the record id, the klt that minted them and the DEF they
    #: read -- so a baseline from another geometry is visible, not implied.
    baseline = {"record": f"{baseline_rid}.{LIB_TAG}.sta_postroute", "klt": None, "input_content_hash": None}

    # 1. Extraction (the real SPEF, committed) ---------------------------------
    spef = REPORTS_DIR / f"{prefix}.sar_ctrl.spef"
    argv = extract_argv(spef, SCRATCH / f"{prefix}.sar_ctrl.spice", def_pins=True)
    print("extract: " + " ".join(argv))
    try:
        ext = run_extract(pdk, argv)
    except SpefModeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    trimmed: dict = {}
    slim = trim(ext, "", trimmed)
    (REPORTS_DIR / f"{prefix}.sar_ctrl.extract_response.json").write_text(
        json.dumps({"_trimmed_lists": trimmed, **slim}, indent=2) + "\n"
    )
    spef_sha = sha256(spef)
    if ext.get("provenance", {}).get("input", {}).get("content_hash") != "sha256:" + inputs[_rel(ROUTED_GDS)]:
        print("ERROR: klt extract's input content_hash does not match the committed GDS", file=sys.stderr)
        return 1

    # 2. Static agreement audit ------------------------------------------------
    def_ = audit.parse_def(ROUTED_DEF.read_text())
    ver = audit.parse_verilog(ROUTED_V.read_text())
    cells = set(def_.components.values())
    lib_pins = {c: audit.parse_liberty_pins(p.read_text(), cells) for c, p in libs.items()}
    pinsets = {c: {k: sorted(v) for k, v in lp.items()} for c, lp in lib_pins.items()}
    lib_pins_agree = all(pinsets[c] == pinsets[CORNERS[0][0]] for c in pinsets)
    real_spef = audit.parse_spef(spef.read_text())
    static = audit.audit_agreement(real_spef, def_, ver, lib_pins[CORNERS[0][0]])
    # DR-0040: independent no-net proof, valid only if every corner's Liberty
    # agrees on signal pins (it is computed once, from the first corner's).
    proof_inputs = {
        "def_sha256": inputs[_rel(ROUTED_DEF)],
        "verilog_sha256": inputs[_rel(ROUTED_V)],
        "liberty_sha256": lib_hashes[CORNERS[0][0]],
    }
    no_net_proof = (
        audit.prove_no_net_outputs(def_, ver, lib_pins[CORNERS[0][0]], proof_inputs) if lib_pins_agree else None
    )
    design_nets = set(def_.nets) | set(def_.special_nets)
    design_insts = set(def_.components)
    print(f"static audit: {'OK' if static['ok'] else 'ERRORS'} on nets {static['nets_with_errors']}")

    # 3. Per-corner reference (no SPEF) and SPEF runs ---------------------------
    corners = []
    for corner, desc in CORNERS:
        print(f"STA corner {corner}: reference (no spef) ...")
        ref = sta(pdk, f"{prefix}.sta_postroute_ref_{corner}", build_request(corner, None))
        print(f"STA corner {corner}: extracted SPEF ...")
        sp = sta(pdk, f"{prefix}.sta_postroute_spef_{corner}", build_request(corner, spef))
        warns = audit.classify_reader_warnings(sp["log"], design_nets, design_insts) if sp["log"] is not None else None
        reasons = audit.gate(sp["response"], static, warns, no_net_proof, proof_inputs)
        deck_hash = (sp["response"].get("provenance", {}).get("deck") or {}).get("content_hash")
        if deck_hash != "sha256:" + lib_hashes[corner]:
            reasons.append(f"klt sta resolved Liberty {deck_hash}, not the hashed {libs[corner].name}")
        if sp["clock_mode"] != "ideal" or ref["clock_mode"] != "ideal":
            reasons.append(f"clock mode not verified ideal (spef: {sp['clock_mode']}, ref: {ref['clock_mode']})")
        bl_path = REPORTS_DIR / f"{baseline_rid}.{LIB_TAG}.sta_postroute_{corner}.sta_response.json"
        bl = json.loads(bl_path.read_text())
        bl_prov = bl.get("provenance") or {}
        baseline["klt"] = bl_prov.get("klt_version")
        baseline["input_content_hash"] = (bl_prov.get("input") or {}).get("content_hash")
        corners.append({
            "corner": corner,
            "desc": desc,
            "liberty": libs[corner].name,
            "liberty_sha256": lib_hashes[corner],
            "clock_mode": sp["clock_mode"],
            "ref_clock_mode": ref["clock_mode"],
            "spef": {f: sp["response"].get(f) for f in _FIELDS + ("timing_status",)},
            "ref": {f: ref["response"].get(f) for f in _FIELDS + ("timing_status",)},
            "baseline": {f: bl.get(f) for f in _FIELDS},
            "delta_spef_minus_ref": _delta(ref["response"], sp["response"]),
            "delta_ref_minus_baseline": _delta(bl, ref["response"]),
            "spef_annotation": sp["response"].get("spef_annotation"),
            "reader_warnings": warns,
            "engine_version": sp["response"].get("engine_version"),
            "gate_reasons": reasons,
            "accepted": not reasons,
        })
        print(f"  {'ACCEPTED' if not reasons else 'REJECTED'}: setup {sp['response'].get('worst_slack_ns')} ns, "
              f"hold {sp['response'].get('worst_hold_slack_ns')} ns; {len(reasons)} rejection reason(s)")

    # 4. Negative controls at one corner ----------------------------------------
    tt_real = next(c for c in corners if c["corner"] == NEGCTL_CORNER)
    try:
        _check_negctl_net(def_, {"spef_annotation": tt_real["spef_annotation"]})
    except SpefModeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    real_text = spef.read_text()
    controls = []
    for mode in ("drop", "rename"):
        ctl_spef = SCRATCH / f"{prefix}.negctl_{mode}_{NEGCTL_NET}.spef"
        ctl_spef.write_text(audit.derive_negative_control(real_text, NEGCTL_NET, mode))
        controls.append({"name": f"{mode}_{NEGCTL_NET}", "spef": ctl_spef,
                         "derivation": f"real SPEF with net {NEGCTL_NET} "
                                       + ("removed (whole *D_NET block)" if mode == "drop"
                                          else f"renamed to {NEGCTL_NET}_negctl everywhere"),
                         "expect": "net_missing"})
    nodefpins = SCRATCH / f"{prefix}.negctl_nodefpins.spef"
    nd_argv = extract_argv(nodefpins, SCRATCH / f"{prefix}.negctl_nodefpins.spice", def_pins=False)
    try:
        run_extract(pdk, nd_argv)
    except SpefModeError as exc:
        print(f"ERROR: control extraction failed: {exc}", file=sys.stderr)
        return 1
    controls.append({"name": "nodefpins", "spef": nodefpins,
                     "derivation": "tool-default extraction without --def-pins: " + " ".join(nd_argv),
                     "expect": "delay_unchanged"})
    for ctl in controls:
        print(f"negative control {ctl['name']} ({NEGCTL_CORNER}) ...")
        r = sta(pdk, f"{prefix}.sta_postroute_spef_negctl_{ctl['name']}", build_request(NEGCTL_CORNER, ctl["spef"]))
        ctl_static = audit.audit_agreement(audit.parse_spef(ctl["spef"].read_text()), def_, ver, lib_pins[NEGCTL_CORNER])
        warns = audit.classify_reader_warnings(r["log"], design_nets, design_insts) if r["log"] is not None else None
        reasons = audit.gate(r["response"], ctl_static, warns, no_net_proof, proof_inputs)
        ann = r["response"].get("spef_annotation") or {}
        real_ann = tt_real["spef_annotation"] or {}
        if ctl["expect"] == "net_missing":
            specific = (
                NEGCTL_NET in (ann.get("design_nets_missing_sample") or [])
                and ann.get("design_nets_annotated") == (real_ann.get("design_nets_annotated") or 0) - 1
                and NEGCTL_NET in ctl_static["nets_with_errors"]
                and NEGCTL_NET not in static["nets_with_errors"]
            )
        else:
            specific = ann.get("delay_changed") is False and real_ann.get("delay_changed") is True
        ctl.update({
            "spef_sha256": sha256(ctl["spef"]),
            "spef": _rel(ctl["spef"]),
            "spef_annotation": ann,
            "static_errors_on": ctl_static["nets_with_errors"],
            "reader_warnings": warns,
            "result": {f: r["response"].get(f) for f in ("worst_slack_ns", "worst_hold_slack_ns", "timing_status")},
            "gate_reasons": reasons,
            "rejected": bool(reasons),
            "detected_specifically": specific,
            "meaningful": bool(reasons) and specific,
        })
        print(f"  {'REJECTED' if reasons else 'ACCEPTED (gate broken!)'}; specific detection: {specific}")

    # 5. Evidence ---------------------------------------------------------------
    sha = git(REPO_ROOT, "rev-parse", "HEAD") or "unknown"
    dirty = working_tree_dirty(REPO_ROOT, base.OWN_OUTPUT_PREFIXES)
    ev = {
        "record_id": f"{prefix}.sta_postroute_spef",
        "issue": 481,
        "commit": sha,
        "working_tree_dirty": dirty,
        "toolchain": record_toolchain(pdk, ext, corners[0]["engine_version"]),
        "inputs_sha256": inputs,
        "liberty_sha256": {libs[c].name: h for c, h in lib_hashes.items()},
        "liberty_signal_pins_identical_across_corners": lib_pins_agree,
        "extraction": {
            "argv": argv,
            "spef": _rel(spef),
            "spef_sha256": spef_sha,
            "netlist_sha256": ext.get("netlist_sha256"),
            "warnings": ext.get("warnings"),
            "parasitics_model": (ext.get("parasitics") or {}).get("model"),
            "totals": {k: (ext.get("parasitics") or {}).get(k) for k in (
                "r_count", "c_count", "cc_count", "total_resistance_ohm", "total_capacitance_ff",
                "total_coupling_capacitance_ff")},
            "def_pin_promotion": ext.get("def_pin_promotion"),
        },
        "static_audit": static,
        "no_net_proof": no_net_proof,
        "baseline": {
            **baseline,
            "same_def": baseline["input_content_hash"] == "sha256:" + inputs[_rel(ROUTED_DEF)],
        },
        "pnr_drc": pnr_drc,
        "corners": corners,
        "negative_controls": controls,
        "output_ports_without_output_delay": sorted(p for p, d in def_.pin_dirs.items() if d == "OUTPUT"),
        "input_ports_without_input_delay": sorted(
            p for p, d in def_.pin_dirs.items() if d == "INPUT" and p != CLOCK_PORT),
    }
    all_ok = all(c["accepted"] for c in corners)
    controls_ok = all(c["meaningful"] for c in controls)
    ev["verdict"] = "ACCEPTED" if all_ok else "REJECTED"
    ev["controls_verdict"] = "all rejected, each for its specific defect" if controls_ok else "GATE BROKEN"
    (REPORTS_DIR / f"{prefix}.sta_postroute_spef.audit.json").write_text(json.dumps(ev, indent=2, default=str) + "\n")

    if write_record:
        rec = RECORDS_DIR / f"{prefix}.sta_postroute_spef.md"
        import sta_postroute_spef_record as render

        try:
            _write_record(rec, render.render(ev, when))
        except FileExistsError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        print(f"Evidence record written to {rec}")

    if not controls_ok:
        print("GATE BROKEN: a negative control was not rejected for its specific defect", file=sys.stderr)
        return 2
    if not all_ok:
        print("REJECTED: SPEF annotation incomplete on timed nets at "
              + ", ".join(c["corner"] for c in corners if not c["accepted"])
              + " -- no fallback to unannotated timing; see the record.", file=sys.stderr)
        return 1
    print("All corners: SPEF annotation accepted; see the record for slack and limits.")
    return 0
