#!/usr/bin/env python3
"""Run `klt erc` over ADC_BLOCK's supply spec and its controls, and mint an
append-only evidence record.

This is the reproducible invocation of `klt erc` for this repository -- the
structural power-delivery read T1 item 11 grades (klayout-tools#2025, issue
#330). The underlying command is deliberately unremarkable --

    klt erc layout/adc-top/adc_block.gds \\
      layout/erc/adc_block.supply-spec.json --deck gf180mcu --format json

-- and you can always run that by hand. What this script adds is the part
that makes a run *evidence* rather than a screenful of output:

  * it runs every case in `cases.json` -- the supply spec itself, the
    negative control that proves the `erc.unconnected_net` rule was live,
    the controls for tap marking and rail connectivity, and the known
    gaps when devices or tap narrowing are omitted;
  * it **asserts** each case against its expected `status`/`erc_status`,
    exit code, per-rule finding counts, coverage skips and carved device
    areas, so a run that silently stops reproducing a known gap fails
    instead of looking green;
  * it verifies the committed GDS hash against `cases.json` AND against
    each report's own `provenance.input.content_hash`, so a report provably
    belongs to the committed geometry;
  * it refuses to run under a `klt` that is not the build `toolchain.json`
    pins, because `klt erc`'s spec schema and its finding semantics both
    moved several times across the upstream issues that pin names;
  * it stamps the toolchain and the repo's git sha into the record;
  * it writes into a fresh `<record-id>` directory and refuses to overwrite
    an existing one, per this repo's append-only evidence rule.

Usage
-----
    python3 layout/erc/run_erc.py            # run, assert, mint a record
    python3 layout/erc/run_erc.py --check    # run, assert, write nothing
    python3 layout/erc/run_erc.py --verify   # re-derive the COMMITTED
                                             # reports, stdlib only, no klt

Exit codes
----------
    0  every case matched its expectation
    1  tooling problem (klt missing or not the pinned build, bad manifest)
    2  at least one case did not match its expectation, or a hash mismatch

Exit 0 does NOT mean "the layout is ERC-clean": several controls are
*expected* to report findings or a partial status. It means "`klt erc`
reported exactly what it was supposed to report". `klt erc`'s own exit code
(0 clean / 3 violations / 4 no antenna check possible) is recorded per case
but is not this script's exit code.

`--verify` is the stdlib-only half, for CI: it re-reads the committed
reports under `reports/<record-id>/` and re-asserts every expectation in
`cases.json` against them, plus the committed GDS hash. It cannot re-run the
tool, so it cannot catch an upstream behaviour change -- that is what a
re-run under the pinned build is for -- but it does catch a committed report
drifting away from the geometry or the expectations it claims to describe.
It is the same division of labour `signoff/run_signoff.py --check` draws.

Requirements
------------
`klt` (2AMLogic/klayout-tools) on PATH at the exact commit `toolchain.json`
pins. Headless: neither the KLayout GUI application nor the gf180mcu PDK
install is needed. See ./README.md.
"""

from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CASES = os.path.join(HERE, "cases.json")
TOOLCHAIN = os.path.join(HERE, "toolchain.json")
REPORTS_DIR = os.path.join(HERE, "reports")
RECORDS_DIR = os.path.join(HERE, "records")
LAYOUT_DIR = os.path.abspath(os.path.join(HERE, os.pardir))
REPO_ROOT = os.path.abspath(os.path.join(LAYOUT_DIR, os.pardir))

# `layout/` is a plain directory, not an installed package, and this script
# is run as `python3 layout/erc/run_erc.py` (sys.path[0] is layout/erc), so
# the shared helper module has to be put on the path explicitly -- the same
# two lines layout/drc/run_drc.py and layout/lvs/run_lvs.py use.
if LAYOUT_DIR not in sys.path:
    sys.path.insert(0, LAYOUT_DIR)

from klt_env import (  # noqa: E402  (import follows the sys.path setup above)
    EXIT_MISMATCH,
    EXIT_OK,
    EXIT_TOOLING,
    ToolingError,
    author_line,
    case_failures_section,
    load_manifest,
    prepare_report_run,
    record_id,
    report_runner_parser,
    reserve_record_slot,
    resolve_klt as _resolve_klt,
    run_klt_report,
    sha256,
    timestamp_line,
    toolchain_section,
    verify_committed_reports,
    write_case_reports,
    write_record_text,
)

# `klt erc`'s documented exit codes: 0 clean / clean_partial, 3 violations,
# 4 nothing gradeable on the antenna side. 1 and 2 mean the tool could not
# answer at all.
ERC_REPORT_EXITS = (0, 3, 4)

# A case's optional `deck` in cases.json is passed as `--deck`. Without it
# `klt erc` cannot decide substrate isolation and lists the substrate-path
# `erc.supply_short` as inapplicable (`substrate_isolation_undecidable`);
# with it the rule is checked. The deck also supplies the foundry devices,
# so the `no-devices` known gap is reproduced deck-free on purpose.


# --------------------------------------------------------------------------- #
# toolchain
# --------------------------------------------------------------------------- #


def resolve_klt(pin: dict, override: str | None) -> tuple[str, dict]:
    """Locate a `klt` and refuse one that is not the pinned build."""
    return _resolve_klt(
        pin,
        override,
        fields=(
            ("git_commit", pin["klt_git_commit"]),
            ("version", pin["klt_version"]),
        ),
        toolchain_path="layout/erc/toolchain.json",
        hint=f"    pip install 'klayout=={pin['klayout_package']}'",
    )


# --------------------------------------------------------------------------- #
# the run
# --------------------------------------------------------------------------- #


def run_case(
    klt: str,
    layout_rel: str,
    spec_rel: str,
    deck: str | None = None,
    *,
    want_text: bool = True,
) -> tuple[dict, str, int]:
    """Run `klt erc` for JSON (the contract) and, under `want_text`, again
    for text (a courtesy view, wanted by a record run only -- #1420).

    Invoked from the repo root with repo-relative paths, so the report's own
    `file`/`spec` fields are portable: an absolute path would bake this
    machine's checkout location into committed evidence.
    """
    return run_klt_report(
        klt,
        "erc",
        (layout_rel, spec_rel, *(("--deck", deck) if deck else ())),
        ERC_REPORT_EXITS,
        label=spec_rel,
        repo_root=REPO_ROOT,
        want_text=want_text,
    )


def finding_counts(report: dict) -> dict:
    counts: dict = {}
    for finding in report.get("erc_findings") or []:
        counts[finding["rule"]] = counts.get(finding["rule"], 0) + 1
    return counts


def skipped_reasons(report: dict) -> dict:
    counts: dict = {}
    for entry in (report.get("erc_coverage") or {}).get("skipped") or []:
        counts[entry["reason"]] = counts.get(entry["reason"], 0) + 1
    return counts


def checked_rule_counts(report: dict) -> dict:
    """`erc_coverage.checked` ids (`<rule>:[<scope>]`), counted per rule.

    A rule that fired zero times and a rule that never ran produce the SAME
    empty `finding_counts`; which rules `klt erc` actually evaluated lives
    only in this list, so the record reads it from here rather than stating
    it from the template (issue #1239).
    """
    counts: dict = {}
    for entry in (report.get("erc_coverage") or {}).get("checked") or []:
        rule = entry.split(":", 1)[0]
        counts[rule] = counts.get(rule, 0) + 1
    return counts


def finding_counts_by_tie(report: dict) -> dict:
    """`erc_findings` counted per `<rule>|<layer>|<net>`.

    A rule count cannot say WHICH tie fired: with two `ties[]` entries active
    in one run, six findings on the substrate tie and six on the n-well tie
    look identical to `finding_counts`. The finding's `layer` carries the tie
    id and `net` the rail it was graded against (review of #1333).
    """
    counts: dict = {}
    for finding in report.get("erc_findings") or []:
        key = f"{finding['rule']}|{finding.get('layer')}|{finding.get('net')}"
        counts[key] = counts.get(key, 0) + 1
    return counts


def finding_nets(report: dict) -> dict:
    """The distinct nets each rule's findings name, in first-seen order.

    A count says a rule fired; the nets say where. Findings with no net
    (`erc.floating_gate` names a gate, not a net) contribute nothing.
    """
    nets: dict = {}
    for finding in report.get("erc_findings") or []:
        net = finding.get("net")
        if net is None:
            continue
        named = nets.setdefault(finding["rule"], [])
        if net not in named:
            named.append(net)
    return nets


def antenna_skip_reasons(report: dict) -> dict:
    """The antenna half's `coverage.skipped`, counted per reason.

    This is the observed reason behind a `status` of `not_checked`. The
    record used to assert that every gf180mcu run exits 4 for this cause;
    reporting the list is the same information, and it is true whatever
    this particular run did.
    """
    counts: dict = {}
    for entry in (report.get("coverage") or {}).get("skipped") or []:
        counts[entry["reason"]] = counts.get(entry["reason"], 0) + 1
    return counts


def check_case(
    case: dict, report: dict, exit_code: int, spec: dict, layout_sha: str
) -> list[str]:
    """Return a list of failure strings; empty means the case matched.

    `erc_finding_counts_by_tie` pins findings by `rule|layer|net`, so a
    wrong-rail control proves the tie it targets is the one that fired.

    Three expectations read `erc_coverage` rather than a finding count,
    because a rule that fired zero times and a rule that never ran produce
    the same empty `erc_finding_counts`:

    - `erc_coverage_checked_rules` -- each `<rule>:[<scope>]` id must be in
      `checked` (the rule was evaluated, issue #356);
    - `erc_coverage_checked_by_well_assertion` -- each id must be in the
      list naming ties whose well side is a caller's `well_boxes` assertion
      rather than drawn geometry, so that weaker provenance cannot be read
      as a drawn-well verdict (issue #1327);
    - `erc_well_assertion_coverage` -- the whole `well_assertion_coverage`
      list, which is how much of the drawn `tap_layer` lies OUTSIDE the
      asserted boxes. T1 item 11 asks a claimant to quote it: zero
      `erc.missing_tie` covers only what the assertion covers.
    """
    failures: list[str] = []
    expect = case["expect"]

    def cmp(name: str, actual) -> None:
        if name in expect and actual != expect[name]:
            failures.append(f"{name}: expected {expect[name]!r}, got {actual!r}")

    cmp("exit_code", exit_code)
    cmp("status", report.get("status"))
    cmp("erc_status", report.get("erc_status"))
    cmp("gate_count", report.get("gate_count"))
    cmp("erc_finding_counts", finding_counts(report))
    cmp("erc_finding_counts_by_tie", finding_counts_by_tie(report))
    cmp("erc_coverage_skipped_reasons", skipped_reasons(report))
    cmp(
        "erc_coverage_inapplicable_ids",
        [e.get("id") for e in (report.get("erc_coverage") or {}).get("inapplicable") or []],
    )
    cmp("missing_tie_checked", (report.get("erc_coverage") or {}).get("missing_tie_checked"))

    if "device_body_area_um2" in expect:
        actual = {
            entry["name"]: entry["body_area_um2"]
            for entry in (report.get("provenance") or {}).get("devices") or []
        }
        if actual != expect["device_body_area_um2"]:
            failures.append(
                f"device_body_area_um2: expected {expect['device_body_area_um2']}, "
                f"got {actual}"
            )

    for net in expect.get("finding_nets", []):
        if not any(f.get("net") == net for f in report.get("erc_findings") or []):
            failures.append(f"no finding names net {net!r}")

    for net in expect.get("gate_nets_present", []):
        if not any(g.get("net") == net for g in report.get("gates") or []):
            failures.append(f"no gates[] entry carries net {net!r}")

    # A rule that fired zero times and a rule that never ran produce the
    # SAME empty `erc_finding_counts`. Only `erc_coverage.checked` tells
    # them apart, so the supply case asserts its tie rule is in there --
    # otherwise the clean well-tie verdict issue #356 earns would be
    # indistinguishable from the uncomputed one it replaced (#340).
    checked = set((report.get("erc_coverage") or {}).get("checked") or [])
    for rule_id in expect.get("erc_coverage_checked_rules", []):
        if rule_id not in checked:
            failures.append(
                f"erc_coverage.checked does not contain {rule_id!r} -- the "
                "rule was not evaluated, so a zero finding count for it is "
                "an absence of evidence rather than evidence of absence"
            )

    coverage = report.get("erc_coverage") or {}
    well_asserted = set(coverage.get("checked_by_well_assertion") or [])
    for rule_id in expect.get("erc_coverage_checked_by_well_assertion", []):
        if rule_id not in well_asserted:
            failures.append(
                f"erc_coverage.checked_by_well_assertion does not contain "
                f"{rule_id!r} -- the tie's well side was not graded as a "
                "caller assertion"
            )
    cmp("erc_well_assertion_coverage", coverage.get("well_assertion_coverage") or [])

    if "spec_declares_ties" in expect:
        declares = bool(spec.get("ties"))
        if declares != expect["spec_declares_ties"]:
            failures.append(
                f"spec_declares_ties: expected {expect['spec_declares_ties']}, "
                f"got {declares}"
            )

    # The report must describe the committed geometry, not some other stream.
    reported = ((report.get("provenance") or {}).get("input") or {}).get(
        "content_hash"
    )
    if reported != f"sha256:{layout_sha}":
        failures.append(
            f"provenance.input.content_hash {reported!r} != committed layout "
            f"sha256:{layout_sha}"
        )

    # ... and the declarations it was actually run with.
    spec_hash = ((report.get("provenance") or {}).get("spec") or {}).get("content_hash")
    if not spec_hash:
        failures.append(
            "report carries no provenance.spec.content_hash "
            "(klayout-tools#2036) -- it cannot be re-verified against its spec"
        )

    return failures


# --------------------------------------------------------------------------- #
# --verify (stdlib only: re-read the committed reports)
# --------------------------------------------------------------------------- #


def verify(manifest: dict, rec_id: str | None) -> int:
    """Re-assert the committed ERC reports; the loop itself is
    `klt_env.verify_committed_reports`.

    What stays here is the ERC half: read `<name>.erc.json` and the spec
    on disk, run `check_case`, and insist the spec on disk is still the one
    the report was run against.
    """

    def check_committed_case(case: dict, report_dir: str) -> list[str] | str:
        path = os.path.join(report_dir, f"{case['name']}.erc.json")
        if not os.path.exists(path):
            return f"{case['name']}: no committed report at {path}"
        with open(path, encoding="utf-8") as fh:
            report = json.load(fh)
        spec_path = os.path.join(HERE, case["spec"])
        with open(spec_path, encoding="utf-8") as fh:
            spec = json.load(fh)
        exit_code = report.pop("_klt_exit_code", None)
        case_failures = check_case(
            case, report, exit_code, spec, manifest["layout_sha256"]
        )
        # The spec on disk must still be the one the report was run against.
        spec_hash = ((report.get("provenance") or {}).get("spec") or {}).get(
            "content_hash"
        )
        actual_spec_hash = f"sha256:{sha256(spec_path)}"
        if spec_hash != actual_spec_hash:
            case_failures.append(
                f"spec {case['spec']} has changed since the report was minted "
                f"({actual_spec_hash} != {spec_hash})"
            )
        return case_failures

    return verify_committed_reports(
        manifest,
        rec_id,
        reports_dir=REPORTS_DIR,
        repo_root=REPO_ROOT,
        runner_rel="layout/erc/run_erc.py",
        check_committed_case=check_committed_case,
        ok_message=(
            "\nall committed ERC reports still describe the committed geometry "
            "and match cases.json"
        ),
    )


# --------------------------------------------------------------------------- #
# the record
# --------------------------------------------------------------------------- #


def expected_section(results: list[dict]) -> list[str]:
    """`## Expected (cases.json)`: each case's claim and the `expect` block
    `check_case` asserts, copied from `cases.json`.

    The record used to carry its own prose description of what the supply
    case and its controls were expected to show. It drifted: the template
    still described the discrimination control as narrowed on `Pplus` after
    #836 had moved it to `Poly2`, which `cases.json` recorded. The
    expectation has exactly one home, so the record quotes that.
    """
    lines = [
        "",
        "## Expected (cases.json)",
        "",
        "What `check_case` asserts each case against; the **Match** column "
        "above is that comparison's verdict.",
        "",
    ]
    for result in results:
        case = result["case"]
        claim = case.get("claim") or "(no claim in cases.json)"
        lines.append(f"- `{result['name']}` — {case['role']}: {claim}")
        lines.append(f"  - `expect`: `{json.dumps(case['expect'])}`")
    lines += [
        "",
        "A check that reports nothing is evidence only if it could have "
        "reported something: the controls above are what make the supply "
        "case's result mean something, and each is asserted against its own "
        "expected outcome in `cases.json`. `layout/erc/README.md` carries "
        "the reasoning behind each one.",
    ]
    return lines


def supply_observation_section(supply: dict) -> list[str]:
    """`## Supply case: observed`: what the supply report retains, and
    nothing else.

    Every value here is read from `supply['report']` (issue #1239). The
    template used to restate the expected outcome as an observation --
    "`erc_status`: `clean` -- no connectivity rule fired", "`erc.missing_tie`:
    zero", "`vdd`: one island" -- so a failing supply case minted a record
    whose table said `violations`, `{"erc.missing_tie": 1}`, `FAIL` and
    whose prose said nothing fired. The JSON report carries no per-net
    island or label data, so island counts are not stated at all: they
    belong to the claim, which `## Expected` labels as an expectation.

    The two assertion lists are quoted verbatim since issue #1327: a tie
    whose well side is a `well_boxes` assertion is named in
    `checked_by_well_assertion`, and `well_assertion_coverage` is where the
    report says how much of the drawn tap layer lies outside those boxes.
    """
    report = supply["report"]
    coverage = report.get("erc_coverage") or {}
    antenna = report.get("coverage") or {}
    findings = finding_counts(report)
    checked = coverage.get("checked") or []
    skipped = coverage.get("skipped") or []
    inapplicable = coverage.get("inapplicable") or []
    well_asserted = coverage.get("checked_by_well_assertion") or []
    well_assertion = coverage.get("well_assertion_coverage") or []
    return [
        "",
        "## Supply case: observed",
        "",
        f"- `klt erc` exit `{supply['exit_code']}`; `status`: "
        f"`{report.get('status')}` -- the antenna half of the envelope: "
        f"`coverage` lists {len(antenna.get('checked') or [])} checked and "
        f"{len(antenna.get('skipped') or [])} skipped, by reason "
        f"`{json.dumps(antenna_skip_reasons(report))}`.",
        f"- `erc_status`: `{report.get('erc_status')}` -- the connectivity "
        "half of the envelope.",
        f"- `erc_findings`: {sum(findings.values())} -- by rule "
        f"`{json.dumps(findings)}`; nets `{json.dumps(finding_nets(report))}`.",
        f"- `erc_coverage.checked`: {len(checked)} -- by rule "
        f"`{json.dumps(checked_rule_counts(report))}`.",
        f"- `erc_coverage.skipped`: {len(skipped)} -- by reason "
        f"`{json.dumps(skipped_reasons(report))}`.",
        f"- `erc_coverage.inapplicable`: {len(inapplicable)} -- "
        f"`{json.dumps([e.get('id') for e in inapplicable])}`.",
        f"- `erc_coverage.checked_by_well_assertion`: {len(well_asserted)} -- "
        f"`{json.dumps(well_asserted)}`.",
        f"- `erc_coverage.well_assertion_coverage`: {len(well_assertion)} -- "
        f"`{json.dumps(well_assertion)}`.",
        f"- `--deck`: `{supply['case'].get('deck')}`.",
        f"- `gate_count`: {report.get('gate_count')} gate nets.",
        "- **Match** — "
        + (
            "yes, the report matched `cases.json`."
            if not supply["failures"]
            else "**NO**, see the failure list below."
        ),
    ]


def not_claimed_lines(supply: dict) -> list[str]:
    """The record's `- **Not claimed**` line, read from the supply report.

    What a `klt erc` run cannot corroborate is a tie's caller-asserted well
    region: `well_boxes` names coordinates, and nothing in the stream says
    they are a well. `klt erc` lists every tie whose well side rested that
    way in `erc_coverage.checked_by_well_assertion` (issue #1327), so the
    line names exactly those ties and nothing else. Until #1327 this was
    template prose -- "the substrate tie ... never by `erc.missing_tie`" --
    which became false the moment the supply spec declared the substrate
    tie and would have contradicted the coverage lists quoted beside it.
    """
    asserted = (supply["report"].get("erc_coverage") or {}).get(
        "checked_by_well_assertion"
    ) or []
    if not asserted:
        return [
            "- **Not claimed** — nothing rests on an asserted well region: "
            "`erc_coverage.checked_by_well_assertion` is empty, so no tie "
            "graded `checked` has a well side the caller asserted."
        ]
    return [
        "- **Not claimed** — that an asserted well region is drawn geometry. "
        "`erc_coverage.checked_by_well_assertion` names the ties whose well "
        "side is the caller's `well_boxes` assertion: "
        + ", ".join(f"`{name}`" for name in asserted)
        + ". `klt erc` grades every merged asserted polygon for a tap that "
        "reaches the declared net; it cannot corroborate the region itself. "
        "Each box's provenance is recorded in the supply spec, and "
        "`layout/erc/well_tap_audit.py` measures the same structures from "
        "the drawn layers independently."
    ]


def write_record(
    rec_id: str,
    manifest: dict,
    results: list[dict],
    toolchain: dict,
    overall_ok: bool,
    issue: str | None = None,
) -> str:
    report_dir = reserve_record_slot(rec_id, REPORTS_DIR, RECORDS_DIR)
    record_path = os.path.join(RECORDS_DIR, f"{rec_id}.md")

    write_case_reports(report_dir, "erc", results, toolchain, stamp_exit_code=True)

    supply = next(r for r in results if r["name"] == "adc_block.supply")
    supply_claim = supply["case"].get("claim") or "(no claim in cases.json)"
    lines = [
        f"# ERC record {rec_id}",
        "",
        "Append-only evidence record for the `klt erc` structural "
        "power-delivery flow (`layout/erc/`). Generated by "
        "`layout/erc/run_erc.py`; never edited in place -- a re-run mints a "
        "new record.",
        "",
        f"- **Record ID** — `{rec_id}`",
        "- **Expected claim** — what `layout/erc/cases.json` expects of the "
        f"supply case, not what this run observed: {supply_claim}",
        "- **Overall** — "
        + (
            "PASS (every case reported exactly what it was expected to)"
            if overall_ok
            else "FAIL (at least one case did not match its expectation)"
        ),
        *not_claimed_lines(supply),
        "- **Separate geometry audit** — `layout/erc/well_tap_audit.py` "
        "(`layout/erc/well-tap-audit.json`) re-derives the well-tap and "
        "substrate-tie picture from the drawn layers alone, with no "
        "extraction deck and no net model. Its findings are that record's "
        "and are not restated here.",
        f"- **Geometry** — `{manifest['layout']}` "
        f"(sha256 `{manifest['layout_sha256']}`), top cell "
        f"`{manifest['layout_top']}`.",
    ]
    lines += toolchain_section(toolchain)

    lines += [
        "",
        "## Result",
        "",
        "| Case | Role | `status` | `erc_status` | findings | `klt erc` exit "
        "| Match |",
        "|---|---|---|---|---|---|---|",
    ]
    for result in results:
        report = result["report"]
        lines.append(
            "| `{name}` | {role} | `{status}` | `{erc_status}` | `{counts}` | "
            "{code} | {ok} |".format(
                name=result["name"],
                role=result["case"]["role"],
                status=report.get("status"),
                erc_status=report.get("erc_status"),
                counts=json.dumps(finding_counts(report)) or "{}",
                code=result["exit_code"],
                ok="yes" if not result["failures"] else "**NO**",
            )
        )

    lines += [
        "",
        "`status` is the antenna half of `klt erc`'s envelope and "
        "`erc_status` is the connectivity half; Item 11 grades the "
        "connectivity rules -- `erc_status`, `erc_findings` and "
        "`erc_coverage` -- not `status`. `klt erc`'s own exit code (`0` "
        "clean/clean_partial, `3` violations, `4` no antenna level could be "
        "graded) is recorded per case above and is not this runner's exit "
        "code.",
    ]
    lines += expected_section(results)
    lines += supply_observation_section(supply)

    lines += [
        "",
        "## Artifacts",
        "",
        "| Case | Spec | JSON report | text report |",
        "|---|---|---|---|",
    ]
    for result in results:
        lines.append(
            "| `{name}` | `layout/erc/{spec}` | "
            "`reports/{rid}/{name}.erc.json` | "
            "`reports/{rid}/{name}.erc.txt` |".format(
                name=result["name"], spec=result["case"]["spec"], rid=rec_id
            )
        )

    lines += case_failures_section(results)

    lines += [
        "",
        "## Reproduce",
        "",
        "```bash",
        f"pip install '{toolchain['klt_install']}' 'klayout=={toolchain['klayout_package']}'",
        "python3 layout/erc/run_erc.py --check    # re-run and assert",
        "python3 layout/erc/run_erc.py --verify   # re-read this record, no klt",
        "```",
        "",
        "The JSON report is the stable contract; the `.txt` capture beside "
        "it is a courtesy view, not the source of truth. Each committed "
        "JSON carries one added key, `_klt_exit_code`, which is this "
        "runner's record of the process exit status rather than part of "
        "`klt erc`'s own envelope — `--verify` strips it before asserting.",
        "",
        timestamp_line(),
        author_line(issue),
        "",
    ]

    return write_record_text(record_path, lines)


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #


def main() -> int:
    args = report_runner_parser(__doc__.splitlines()[0]).parse_args()

    try:
        manifest = load_manifest(CASES)

        if args.verify:
            return verify(manifest, args.record)

        klt, _identity, layout_sha, toolchain = prepare_report_run(
            manifest, TOOLCHAIN, resolve_klt, args, REPO_ROOT
        )
        layout_rel = manifest["layout"]
        results = []
        overall_ok = True
        for case in manifest["cases"]:
            spec_rel = os.path.join("layout", "erc", case["spec"])
            spec_path = os.path.join(HERE, case["spec"])
            with open(spec_path, encoding="utf-8") as fh:
                spec = json.load(fh)

            report, text, exit_code = run_case(
                klt, layout_rel, spec_rel, case.get("deck"),
                want_text=not args.check,
            )
            failures = check_case(case, report, exit_code, spec, layout_sha)
            if failures:
                overall_ok = False

            results.append(
                {
                    "name": case["name"],
                    "case": case,
                    "report": report,
                    "text": text,
                    "exit_code": exit_code,
                    "failures": failures,
                }
            )
            print(
                f"  {case['name']:<34} {str(report.get('status')):<13}"
                f"{str(report.get('erc_status')):<15}"
                f"{json.dumps(finding_counts(report)):<32}"
                f"[{'ok' if not failures else 'FAIL'}]"
            )
            for failure in failures:
                print(f"      - {failure}")

        if args.check:
            print("--check: no record written")
        else:
            rec_id = record_id(REPO_ROOT)
            path = write_record(
                rec_id, manifest, results, toolchain, overall_ok, args.issue
            )
            print(f"wrote {os.path.relpath(path, REPO_ROOT)}")

        return EXIT_OK if overall_ok else EXIT_MISMATCH

    except ToolingError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_TOOLING


if __name__ == "__main__":
    raise SystemExit(main())
