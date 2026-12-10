#!/usr/bin/env python3
"""Provenance plumbing shared by the `design/sar-logic/flow/` drivers.

Every driver in this directory -- `synth_sar_ctrl.py` (issue #272),
`pnr_sar_ctrl.py` (#274), `sta_sar_ctrl.py` / `sta_sar_ctrl_postroute.py`
(#275) -- mints append-only evidence records under
`design/sar-logic/flow/sar_ctrl/records/`, and every one of those records
names the commit it was minted from, the `klt` build that produced it, and a
record ID in `sim/README.md`'s ratified `<YYYYMMDD>-<HHMMSS>-<short-sha>`
grammar. This module is the single implementation of that plumbing.

Why it lives here rather than in either driver (issue #352): `_git`,
`_git_status_porcelain`, `_run`, and `klt_version` were **byte-identical**
copies in `synth_sar_ctrl.py` and `pnr_sar_ctrl.py`, and `record_id` differed
only by a docstring line. These helpers decide what a recorded number
*means* -- which commit a record claims, whether the working tree that
produced it was clean, which `klt` stamped it -- so two forks of them would
let one driver's provenance drift from the other's under the same repo state,
silently, on the next edit to either. That is the same argument
`layout/klt_env.py` (issues #194/#253) makes for the `layout/` runners, and
this module deliberately mirrors its shape.

`repo_root` is a parameter on every function rather than a module constant
even though this file sits beside its callers (so it *could* compute
`parents[3]` for itself). Two reasons: each driver already computes its own
`REPO_ROOT` and stays the single source of truth for it, and a parameter
makes these functions exercisable against a throwaway checkout --
`sim/tests/test_flow_env.py` runs `git`/`git_status_porcelain`/`record_id`
against a temp-directory git repo, which a module-level constant pinned to
this working copy would make impossible.

This module is import-only -- it runs no tool at import time and has no side
effects, so `python3 -m compileall design` (this repo's CI) covers it without
`klt` installed.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

# `layout/` is a plain directory, so its shared `klt_env` helper module has to
# be put on the path explicitly (this file is also loaded by path from tests).
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "layout"))

import klt_env  # noqa: E402  (import follows the sys.path setup above)

# --- sar_ctrl design-point constants (issue #569) ---------------------------
# Previously retyped in each driver and kept in sync by hand; one driver
# drifting would silently stamp its evidence records with a different clock
# budget or corner set than the others.

TOP = "sar_ctrl_a"
CELL_LIBRARY = "gf180mcu_fd_sc_mcu7t5v0"
LIB_TAG = "mcu7t5v0"

# DR-0003: 16 MHz external clock (M = 16 at 1 MS/s) -> 62.5 ns bit-cycle period.
CLOCK_PORT = "clk"
CLOCK_PERIOD_NS = 62.5

# DR-0023's own ratified 3.3 V corner set (first 3) + the two remaining 3.3 V
# corners gf180mcu_fd_sc_mcu7t5v0 also ships (last 2).
CORNERS: list[tuple[str, str]] = [
    ("tt_025C_3v30", "typical process, 25 C, 3.30 V (DR-0023's own corner; #272's synthesis corner)"),
    ("ss_125C_3v00", "slow process, 125 C, 3.00 V (worst case for setup; DR-0023-named)"),
    ("ff_n40C_3v60", "fast process, -40 C, 3.60 V (worst case for hold; DR-0023-named)"),
    ("ss_n40C_3v00", "slow process, -40 C, 3.00 V (supplementary -- ships in the library, not named by DR-0023)"),
    ("ff_125C_3v60", "fast process, 125 C, 3.60 V (supplementary -- ships in the library, not named by DR-0023)"),
]

OUT_DIR = Path(__file__).resolve().parent / "sar_ctrl"
REPORTS_DIR = OUT_DIR / "reports"
RECORDS_DIR = OUT_DIR / "records"

# Latch-up (issue #1305). The `gf180mcu` DRC deck enforces DRM DF.13 / DF.14
# -- the maximum distance from a diffusion to a well / substrate tap -- as two
# voltage columns, and every 5 V standard-cell library's devices carry the
# `Dualgate` marker, so the deck selects the 5 V / 6 V column (15 um) for
# `CELL_LIBRARY`. `TAPCELL_PITCH_UM` is that reach, and the `tapcell -distance`
# pitch a `request.power` run asks for: the worst diffusion-to-tap distance on
# a routed stream measures at about half the pitch, so 15 um leaves a 2x
# margin where ORFS's own 100 um left every logical cell beyond the limit.
# One value for the request (`pnr_sar_ctrl.py`) and for the verdict the
# record states, so the knob and the rule it answers cannot drift apart.
TAPCELL_PITCH_UM = 15
TAP_DISTANCE_RULES = (
    "comp.tap_distance.nwell.mv.1",
    "comp.tap_distance.psub.mv.1",
)


def tap_distance_counts(drc: dict) -> dict[str, int | None]:
    """Per `TAP_DISTANCE_RULES` rule, the marker count of a `klt drc` response.

    The count is `rule_counts[rule]`, or 0 for a rule the deck evaluated and
    found nothing on. A rule the deck did not evaluate at all -- neither
    checked nor declared inapplicable, as under a klt older than the rule --
    reads `None`, never 0: a deck without the rule cannot vouch for the
    stream, and a caller grading latch-up must refuse that as a claim.
    """
    counts = drc.get("rule_counts") or {}
    coverage = drc.get("coverage") or {}
    evaluated = set(coverage.get("checked") or []) | set(coverage.get("rules_checked") or [])
    evaluated |= {entry.get("id") for entry in coverage.get("inapplicable") or [] if isinstance(entry, dict)}
    return {rule: counts[rule] if rule in counts else (0 if rule in evaluated else None) for rule in TAP_DISTANCE_RULES}


def run(repo_root: Path, cmd: list[str]) -> subprocess.CompletedProcess:
    """Run `cmd` from `repo_root`, capturing both streams; never raises on a
    non-zero exit -- every caller here inspects `returncode` itself and
    reports the tool's own stdout/stderr in the failure it raises."""
    return subprocess.run(cmd, cwd=repo_root, capture_output=True, text=True, check=False)


def git(repo_root: Path, *args: str) -> str:
    """`git <args...>` from `repo_root`; stripped stdout, or `""` on failure.

    One implementation, shared with the `layout/` runners: `klt_env.git`.
    """
    return klt_env.git(repo_root, *args)


def git_status_porcelain(repo_root: Path) -> str:
    """`git status --porcelain` from `repo_root`, trailing newline stripped.

    Returns `""` on any failure, same as :func:`git`. Kept separate from
    `git()` because it must NOT strip leading whitespace: porcelain status
    codes are column-significant (` M path` vs `M  path`), and each driver's
    own `working_tree_dirty()` slices `line[3:]` to get the path.
    """
    try:
        result = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return ""
    return result.stdout.rstrip("\n") if result.returncode == 0 else ""


def working_tree_dirty(repo_root: Path, own_prefixes: tuple[str, ...]) -> bool:
    """True if `git status` shows any change outside `own_prefixes`.

    `own_prefixes` are repo-relative path prefixes of the calling driver's own
    output tree, excluded so a clean re-run of that driver does not report
    itself as evidence of an unclean checkout. Renames count by destination.
    """
    for line in git_status_porcelain(repo_root).splitlines():
        path = line[3:].strip().strip('"')
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        if path and not path.startswith(own_prefixes):
            return True
    return False


def liberty_path(pdk, corner: str) -> Path:
    """The `CELL_LIBRARY` Liberty file for `corner` under `pdk`."""
    return pdk.path / "libs.ref" / CELL_LIBRARY / "lib" / f"{CELL_LIBRARY}__{corner}.lib"


def klt_version(repo_root: Path) -> str:
    """`klt --version` as the evidence records stamp it (`klt_env.klt_version`)."""
    return klt_env.klt_version("klt")


def record_id(repo_root: Path, when: _dt.datetime) -> str:
    """``<YYYYMMDD>-<HHMMSS>-<short-git-sha>``, matching sim/README.md's grammar.

    `when` is passed in, not read from the clock here, so that one driver run
    naming several artifacts (`synth_sar_ctrl.py` synthesizes two libraries
    under a single record ID) stamps them all with the same instant.
    """
    return klt_env.record_id(repo_root, when)


def source_commit(repo_root: Path, *, short: bool = False) -> str:
    """The commit a record names as its source (`klt_env.source_commit`).

    `git rev-parse HEAD` on a checkout; under a Spot `repo-script` job, whose
    HEAD is a synthetic commit, the submitted commit the runner exports.
    """
    return klt_env.source_commit(repo_root, short=short)


def fleet_run_lines() -> list[str]:
    """The `Executed via` bullets of a record minted on the fleet, else ``[]``."""
    return klt_env.fleet_run_lines()


# --- `--supersedes` (issue #754) ---------------------------------------------
# A re-qualification record names the record it replaces, as `sim/`'s harness
# records do (`sim/harness/report.py`'s `Supersedes` field); the flow drivers
# had no such field, so a re-run could only stand beside its predecessor and
# leave the chain to be inferred from dates. One argument and one line, shared
# by every driver that mints one, so the spelling cannot drift between them.


def add_supersedes_argument(parser: argparse.ArgumentParser) -> None:
    """`--supersedes <record-id>`: the record this run replaces (optional)."""
    parser.add_argument(
        "--supersedes",
        default="",
        metavar="RECORD-ID",
        help="id of the record this run replaces (issue #754); written as the record's Supersedes line",
    )


def supersedes_line(supersedes: str) -> list[str]:
    """`- **Supersedes**: `<id>``, or `[]` when the run replaces nothing."""
    return [f"- **Supersedes**: `{supersedes}`"] if supersedes else []


def write_record(
    path: Path, text: str, *, error_cls: type[Exception] = FileExistsError
) -> Path:
    """Write `text` to the evidence record at `path` as a new file; return `path`.

    This is the append-only guard `sim/README.md` asks every record under
    `records/` to carry (issue #1148). It was open-coded at eight sites in
    seven drivers as `RECORDS_DIR.mkdir(...)` + ``if path.exists(): refuse``
    + `path.write_text(text)` -- three steps, with a window between the
    check and the write in which a second run minting the same record ID
    could create the file and be overwritten silently. Here the file is
    opened with ``"x"``: exclusive creation, so the OS refuses an existing
    `path` in the same call that would have created it.

    `path` is the full path to the record, not a name under `RECORDS_DIR`,
    so the directory is taken from it and a test can redirect a driver's
    `RECORDS_DIR` to a temp directory. A refusal raises `error_cls` with the
    one message every copy raised, so each driver keeps its own error type
    (`pnr_sar_ctrl.PnrError`; the default `FileExistsError`, which the
    remaining drivers report as their own ``ERROR:`` line) and wording. The
    text is UTF-8 whatever the locale, as the committed records are.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(path, "x", encoding="utf-8") as fh:
            fh.write(text)
    except FileExistsError as exc:
        raise error_cls(f"record {path} already exists -- refusing to overwrite") from exc
    return path


def sha256(path: "str | os.PathLike") -> str:
    """The SHA-256 hex digest of a file, as the evidence records stamp it.

    One implementation, shared with the `layout/` runners: `klt_env.sha256`.
    Every `*_sha256` field in a `design/sar-logic/flow/` record is this
    function's output, so a reader re-deriving one gets the same digest from
    `sha256sum` -- which is the whole point of recording it.

    Issue #801: the flow tree reached this helper as `spef_audit.sha256_file`
    for a while, a chunked copy living in a SPEF *parsing* module. The digest
    never differed (SHA-256 is defined over the byte stream, so the read-chunk
    size cannot change it), but provenance plumbing belongs here, beside the
    other helpers that decide what a recorded number means.
    """
    return klt_env.sha256(path)


def pdk_env(pdk) -> dict:
    """The process environment with `PDK_ROOT`/`PDK` pointed at `pdk`.

    The openroad Docker wrapper behind `klt place-and-route`/`klt sta`/
    `klt extract` mounts whichever install these name, regardless of the
    caller's own shell.
    """
    env = dict(os.environ)
    env["PDK_ROOT"] = str(pdk.path.parent)
    env["PDK"] = pdk.variant
    return env


def run_klt_json(
    repo_root: Path,
    pdk,
    argv: list[str],
    *,
    error_cls: type[Exception],
    label: str,
    ok_codes: tuple[int, ...] = (0,),
    pass_pdk: bool = True,
) -> dict:
    """`klt <argv...> [--pdk <variant>] --format json`; the parsed response.

    Raises `error_cls` (message prefixed with `label`, e.g. ``klt sta (corner
    tt_025C_3v30)``) when stdout is not JSON, the response carries an
    ``error`` envelope, or the exit code is not in `ok_codes`. A verdict-style
    subcommand whose non-zero exit is data (`klt drc` 3, `klt equiv` 3/4)
    lists those codes in `ok_codes`. `pass_pdk=False` omits ``--pdk`` for
    subcommands that select by ``--deck`` or take no PDK selector.
    """
    result = subprocess.run(
        ["klt", *argv, *(["--pdk", pdk.variant] if pass_pdk else []), "--format", "json"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        env=pdk_env(pdk),
        check=False,
    )
    try:
        response = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise error_cls(
            f"{label} did not print JSON "
            f"(exit {result.returncode}): {exc}\nstdout: {result.stdout}\nstderr: {result.stderr}"
        ) from exc
    if "error" in response:
        raise error_cls(f"{label} failed: {response['error'].get('message')}")
    if result.returncode not in ok_codes:
        raise error_cls(
            f"{label} exited "
            f"{result.returncode} with no error envelope:\nstdout: {result.stdout}\nstderr: {result.stderr}"
        )
    return response


class StaError(RuntimeError):
    """A `klt place-and-route` / `klt sta` corner run that cannot be recorded."""


class CornerResult:
    """One corner's STA response, with the fields both STA drivers record.

    Each driver subclasses this to add what only its stage reports
    (pre-route: `wirelength_um`; post-route: hold slack/TNS).
    """

    def __init__(self, corner: str, desc: str, response: dict):
        self.corner = corner
        self.desc = desc
        self.response = response
        self.setup_slack_ns = response["worst_slack_ns"]
        self.setup_tns_ns = response["total_negative_slack_ns"]
        self.setup_violations = response["setup_violation_count"]
        self.hold_violations = response["hold_violation_count"]
        self.fmax_mhz = response.get("fmax_mhz")
        self.estimated_power_mw = response.get("estimated_power_mw")

    @property
    def setup_pass(self) -> bool:
        return self.setup_violations == 0 and self.setup_slack_ns is not None and self.setup_slack_ns >= 0

    @property
    def hold_pass(self) -> bool:
        return self.hold_violations == 0


def verdict_table(results: list[CornerResult], middle_columns: list[tuple[str, object]]) -> str:
    """Markdown per-corner table: Corner, setup slack/TNS, `middle_columns`,
    then Fmax and estimated power. Each middle column is a `(header, fn)`
    pair where `fn(result)` returns the cell text."""
    headers = [
        "Corner",
        "Setup slack (ns)",
        "Setup TNS (ns)",
        *(h for h, _ in middle_columns),
        "Fmax (MHz)",
        "Est. power (mW)",
    ]
    rows = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    for r in results:
        cells = [
            f"`{r.corner}`",
            f"{'PASS' if r.setup_pass else 'FAIL'} {r.setup_slack_ns:+.4f}",
            f"{r.setup_tns_ns:+.4f}",
            *(fn(r) for _, fn in middle_columns),
            f"{r.fmax_mhz:.2f}",
            f"{r.estimated_power_mw:.4f}",
        ]
        rows.append("| " + " | ".join(cells) + " |")
    return "\n".join(rows)


# --- `klt sta` request, corner verdict and slack cell (issue #1133) ---------
# Previously hand-built in four functions across three post-route STA drivers
# (`sta_sar_ctrl_postroute.build_sta_request` / `.build_multicorner_request`,
# `sta_postroute_spef.build_request`, `sdf_sar_ctrl.build_request`), each
# retyping the same `klt.sta.request/1` dict, and decided by two predicates
# that had already drifted apart on a slack `klt sta` does not report:
# `_corner_ok` indexed it directly (TypeError on None, KeyError on an absent
# key) while `corner_ok` guarded it. One builder and one predicate, so a
# schema or clock-budget change lands here and an unreported slack is a FAIL
# that renders as `n/a` in every record.


def sta_request(
    def_path: Path,
    *,
    corner: str | None = None,
    corners: Sequence[str] | None = None,
    request_dir: Path | None = None,
    spef: Path | None = None,
    sdf: bool = False,
) -> dict:
    """A `klt.sta.request/1` for the routed `sar_ctrl_a` DEF at `def_path`.

    `corner` emits the single-corner ``pdk: {cell_library, corner}`` form and
    `corners` the ``pdk.corners`` sweep; with neither, every `CORNERS` entry
    is swept. Passing both is a `ValueError`. With `request_dir` -- the
    directory the request file is written to, which is what `klt sta`
    resolves `def` and `spef` against -- both paths are written relative to
    it, so the committed JSON re-runs from any checkout; without it, they are
    written as absolute paths. `spef` annotates with that SPEF; `sdf` asks
    `klt sta` to write an SDF per corner.
    """
    if corner is not None and corners is not None:
        raise ValueError("sta_request(): pass `corner` or `corners`, not both")
    if corner is not None:
        pdk = {"cell_library": CELL_LIBRARY, "corner": corner}
    else:
        swept = [c for c, _ in CORNERS] if corners is None else list(corners)
        pdk = {"cell_library": CELL_LIBRARY, "corners": swept}

    def _path(path: Path) -> str:
        return str(path) if request_dir is None else os.path.relpath(path, request_dir)

    request = {
        "schema": "klt.sta.request/1",
        "def": _path(def_path),
        "hdl_toplevel": TOP,
        "pdk": pdk,
        "constraints": {"clock_port": CLOCK_PORT, "clock_period_ns": CLOCK_PERIOD_NS},
        "geometry_source": "routed",
    }
    if spef is not None:
        request["spef"] = _path(spef)
    if sdf:
        request["sdf"] = True
    return request


def corner_timing_ok(entry: dict, *, require_spef_annotation: bool = False) -> bool:
    """Whether one `klt sta` corner entry meets timing: `constrained`, with a
    reported, non-negative setup and hold slack.

    A slack `klt sta` did not report (`None`, or the key absent -- an
    `unconstrained` corner has none) is a FAIL, never a verdict error. With
    `require_spef_annotation` the corner must also report
    ``spef_annotation.annotation_complete: true`` (the SDF driver's rule).
    """
    setup, hold = entry.get("worst_slack_ns"), entry.get("worst_hold_slack_ns")
    if entry.get("timing_status") != "constrained" or setup is None or hold is None:
        return False
    annotation = (entry.get("spef_annotation") or {}).get("annotation_complete")
    if require_spef_annotation and annotation is not True:
        return False
    return setup >= 0 and hold >= 0


def fmt_slack(value: object) -> str:
    """A setup or hold slack for an evidence-record table cell: ``+1.1464``,
    as every record has rendered it, or ``n/a`` when `klt sta` reported none
    (`None` -- also what an absent key reads as through `dict.get`)."""
    return "n/a" if value is None else f"{value:+.4f}"


# --- request write and per-corner sweep (issue #1206) ------------------------
# The two STA drivers' last parallel copies, around the helpers above: the
# request-JSON write + `run_klt_json` call (`sta_sar_ctrl.run_pnr`,
# `sta_sar_ctrl_postroute.run_sta` and `run_multicorner_mode`) and the
# 54-line per-corner loop each `main()` carried -- build the request, run it,
# write the response, build the result, print the progress lines, mint the
# record, exit on the failing corners. Kept open-coded twice, the loops had
# already drifted on the one thing they differed in by accident: the
# pre-route copy caught only `StaError` around its result (a response missing
# a field escaped as a `KeyError` traceback), the post-route copy only
# `KeyError`. One loop catches both, for both.


def run_klt_request(
    repo_root: Path,
    pdk,
    subcommand: str,
    request: dict,
    request_path: Path,
    *,
    error_cls: type[Exception] = StaError,
    label: str | None = None,
) -> dict:
    """Write `request` to `request_path`, run ``klt <subcommand> <request_path>``.

    The request is written as every committed ``*_request.json`` under
    `reports/` reads: `json.dumps(request, indent=2)` and one trailing
    newline -- the file stays on disk whatever `klt` answers, as the drivers
    always left it. Everything else is :func:`run_klt_json`'s (the PDK
    environment, the ``--format json`` envelope, the error wording);
    `error_cls` and `label` are passed through, and an unnamed `label` is
    ``klt <subcommand>``.
    """
    request_path.write_text(json.dumps(request, indent=2) + "\n")
    return run_klt_json(
        repo_root,
        pdk,
        [subcommand, str(request_path)],
        error_cls=error_cls,
        label=f"klt {subcommand}" if label is None else label,
    )


def run_sta_corner_sweep(
    *,
    repo_root: Path,
    pdk,
    own_prefixes: tuple[str, ...],
    stage_label: str,
    build_request: Callable[[str], dict],
    run_corner: Callable[..., dict],
    result_cls: type[CornerResult],
    corner_paths: Callable[[str], tuple[Path, Path]],
    render_record: Callable[..., str],
    record_path: Path | None,
    pass_message: str,
) -> int:
    """Sweep every `CORNERS` entry and mint the record; the driver's exit code.

    What only the driver knows comes in as callbacks. Per corner,
    ``build_request(corner)`` is run through ``run_corner(pdk, request,
    request_path)`` -- a driver's :func:`run_klt_request` delegate -- with the
    request and response JSON written to the ``(request_path, response_path)``
    pair ``corner_paths(corner)`` returns; the response becomes
    ``result_cls(corner, desc, response)``; one ``STA ({stage_label}): corner
    <corner> ...`` line and one ``setup ... hold ... Fmax ... MHz`` summary
    are printed. The summary carries the hold slack only when the result
    object has a ``hold_slack_ns`` attribute (the post-route `CornerResult`;
    pre-route reports hold as a violation count alone).

    A `StaError` from the runner or from `result_cls` (the pre-route stage
    check) and a `KeyError` from `result_cls` (a field `klt` did not report)
    are each an ``ERROR:`` line on stderr and exit 1, at the corner they
    happened; the response JSON already written stays.

    `record_path` `None` is ``--no-record``. Otherwise, once every corner has
    run, the provenance is read here -- ``source_commit(repo_root)``
    (``"unknown"`` when that fails), `working_tree_dirty(repo_root,
    own_prefixes)` and `klt_version(repo_root)` -- and the record is the text
    ``render_record(results=, klt_v=, dirty=, sha=)`` returns, written
    through :func:`write_record`: an existing record is refused with its
    ``ERROR:`` line and exit 1, as every driver reported it. The record is
    minted before the verdict, as both drivers always did.

    Exit 1 with ``FAIL at corner(s): ...`` on stderr for any corner failing
    setup or hold; otherwise `pass_message` on stdout and 0.
    """
    results: list[CornerResult] = []
    for corner, desc in CORNERS:
        request = build_request(corner)
        request_path, response_path = corner_paths(corner)
        print(f"STA ({stage_label}): corner {corner} ...")
        try:
            response = run_corner(pdk, request, request_path)
        except StaError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        response_path.write_text(json.dumps(response, indent=2) + "\n")
        try:
            result = result_cls(corner, desc, response)
        except KeyError as exc:
            print(f"ERROR: corner {corner}: response missing field {exc}", file=sys.stderr)
            return 1
        except StaError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        results.append(result)
        hold = f"(worst {result.hold_slack_ns:+.4f} ns, " if hasattr(result, "hold_slack_ns") else "("
        print(
            f"  setup {'PASS' if result.setup_pass else 'FAIL'} "
            f"(worst {result.setup_slack_ns:+.4f} ns, {result.setup_violations} violating endpoints), "
            f"hold {'PASS' if result.hold_pass else 'FAIL'} "
            f"{hold}{result.hold_violations} violating endpoints), "
            f"Fmax {result.fmax_mhz:.2f} MHz"
        )

    if record_path is not None:
        sha = source_commit(repo_root) or "unknown"
        dirty = working_tree_dirty(repo_root, own_prefixes)
        try:
            write_record(
                record_path, render_record(results=results, klt_v=klt_version(repo_root), dirty=dirty, sha=sha)
            )
        except FileExistsError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        print(f"Evidence record written to {record_path}")

    bad = [r for r in results if not (r.setup_pass and r.hold_pass)]
    if bad:
        print(f"FAIL at corner(s): {', '.join(r.corner for r in bad)}", file=sys.stderr)
        return 1
    print(pass_message)
    return 0
