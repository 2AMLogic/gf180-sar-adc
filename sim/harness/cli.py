"""Command line front end: ``python3 sim/run_corners.py <testbench> [...]``.

STORED EVIDENCE (issue #636): an evidence-writing run does not commit its
bytes. The netlist snapshot(s) and per-corner logs are written to a
git-ignored staging tree under ``sim/.work/.stage/``, stored through
``klt artifact put`` (``harness/evidence_store.py``), and only the manifest
``manifests/artifacts/<bench>-<record-id>.manifest.json`` and the Markdown
record reach the repo. The store is checked BEFORE simulating, and any store
failure exits 10 with nothing committed (fail closed; the staged bytes are
kept). ``--no-write`` runs need no store.

SUBMIT NOW, COLLECT LATER (issue #1373): a grid longer than one session is
launched with ``--submit-only`` (``klt sim --submit-only`` per supply request,
no record) and recorded by a later ``--collect <submission dir>`` (``klt sim
--job-status`` then ``--attach``). The submission under ``sim/.work/`` holds
the submitting run's record inputs -- record id, git state, start time, flags,
netlist and manifest sha256, and each receipt as it arrived -- so the record
is built from them, and is refused if the netlist or manifest changed, if a
job is still running, or if a unit never reported.
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as _dt
import json
import os
import shutil
import sys
import time
from pathlib import Path

from . import HARNESS_VERSION, corners as corners_mod, evidence as evidence_mod
from . import batch as batch_mod
from . import evidence_store as store_mod
from . import report, runner, testbench as tb_mod, toolchain as toolchain_mod
from .evidence import EvidenceFormatError
from .pdk import (
    PdkNotFound,
    UnknownVariant,
    describe_installer,
    find_pdk,
    installer_tools,
)
from .runner import NgspiceMissing

REPO_ROOT = Path(__file__).resolve().parents[2]
SIM_DIR = REPO_ROOT / "sim"
WORK_DIR = SIM_DIR / ".work"
#: Staging tree for an evidence-writing run's bytes before they are stored.
#: Under WORK_DIR, so git-ignored: these bytes are never committed.
STAGE_DIR = WORK_DIR / ".stage"

EXIT_OK = 0
EXIT_CHECK_FAILED = 1
EXIT_SIM_ERROR = 2
EXIT_ENVIRONMENT = 3
#: Aliased from the store module so both minters exit identically when
#: evidence is not stored (issue #884).
EXIT_NOT_STORED = store_mod.EXIT_NOT_STORED


def _has_manifest(candidate: Path) -> bool:
    if candidate.is_file() and candidate.name == tb_mod.MANIFEST_NAME:
        return True
    if (candidate / tb_mod.MANIFEST_NAME).is_file():
        return True
    return (candidate / tb_mod.TESTBENCH_DIRNAME / tb_mod.MANIFEST_NAME).is_file()


def _resolve_tb_path(argument: str) -> Path:
    """Accept an experiment slug, an experiment dir, or a testbench dir."""
    candidates = [Path(argument), SIM_DIR / argument]
    for candidate in candidates:
        if _has_manifest(candidate):
            return candidate
    raise FileNotFoundError(
        f"no experiment {argument!r}; tried: "
        + ", ".join(str(c) for c in candidates)
        + ".\nAvailable: "
        + ", ".join(p.name for p in tb_mod.discover(SIM_DIR))
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="run_corners.py",
        description="Run a testbench across the gf180mcu PVT corner grid.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python3 sim/run_corners.py smoke-sar-bias\n"
            "  python3 sim/run_corners.py smoke-sar-bias --corners tt --temps 27 \\\n"
            "      --subset-reason 'debugging convergence, not evidence'\n"
            "  python3 sim/run_corners.py smoke-sar-bias --corner-set full -j 8\n"
            "  python3 sim/run_corners.py --list\n"
            "  python3 sim/run_corners.py --check-env\n"
        ),
    )
    parser.add_argument(
        "testbench",
        nargs="?",
        metavar="EXPERIMENT",
        help="experiment slug under sim/ (i.e. sim/<slug>/testbench/tb.json)",
    )
    parser.add_argument("--list", action="store_true", help="list testbenches and corners")
    parser.add_argument(
        "--check-env",
        action="store_true",
        help="report ngspice / PDK availability and exit",
    )
    parser.add_argument(
        "--print-env",
        action="store_true",
        help="print shell exports for the resolved PDK (used by sim/env.sh)",
    )
    parser.add_argument(
        "--corners",
        nargs="+",
        metavar="NAME",
        help="explicit corner or corner-set names (overrides the manifest)",
    )
    parser.add_argument(
        "--corner-set",
        choices=sorted(corners_mod.CORNER_SETS),
        help="shorthand for --corners <set>",
    )
    parser.add_argument(
        "--temps",
        nargs="+",
        type=float,
        metavar="C",
        help="temperatures in degrees C (overrides the manifest)",
    )
    parser.add_argument(
        "--supply",
        type=float,
        metavar="V",
        help="nominal supply in volts (overrides the manifest)",
    )
    parser.add_argument(
        "--supply-tol",
        type=float,
        metavar="FRAC",
        help="supply tolerance as a fraction, e.g. 0.10 (0 disables the V axis)",
    )
    parser.add_argument("-j", "--jobs", type=int, default=0, help="parallel ngspice runs")
    parser.add_argument(
        "--backend",
        choices=batch_mod.BACKEND_CHOICES,
        default="auto",
        help="where the grid runs. 'local' = ngspice on this host (the historical "
        "behaviour). 'batch' / 'remote' = export the grid as a `klt sim` request and "
        "run it on the Spot batch fleet / an EC2 instance (sim/README.md 'Batch "
        "backend'). 'auto' (default) follows $KLT_SIM_BACKEND: when it names an "
        "off-host backend and the grid has more than one point, the grid goes through "
        "`klt sim` and is NEVER run on this host; otherwise local. A failed submit is "
        "an error, not a local fallback. Pass --backend local to run a multi-corner "
        "grid on this host on purpose.",
    )
    parser.add_argument(
        "--allow-local-grid",
        action="store_true",
        help="permit --backend local for a multi-point grid even though "
        "$KLT_SIM_BACKEND marks this as a dispatch host (default: refused).",
    )
    parser.add_argument(
        "--runner-version-check",
        choices=("enforce", "warn"),
        default="enforce",
        help="batch/remote path only: klt sim's runner/client version-skew policy "
        "(`batch.runner_version_check`). 'enforce' (default) refuses to simulate when "
        "the fleet image's klt differs from the submitting client's. 'warn' runs "
        "anyway; the skew is stamped into the record's Environment section and a run "
        "that used --ngspice-threads / --save-measured-vectors (which an older runner "
        "silently ignores) is refused after the fact rather than recorded.",
    )
    parser.add_argument(
        "--max-units-per-job",
        type=int,
        default=None,
        metavar="N",
        help="batch path only (`batch.max_units_per_job`): split each supply's "
        "request into batch jobs of at most N corner units. klt bounds a job at "
        "`--timeout x units + 120 s` and the fleet kills anything past its whole-job "
        "ceiling (BATCH_MAX_JOB_SECONDS, 3600 s by default), so a long per-point "
        "budget over a 15-point per-supply request does not fit in one job. "
        "Splitting also bounds the cost of a Spot reclamation: `klt sim` does not "
        "re-launch a reclaimed job, so an interrupted job loses exactly its own "
        "units. Default: no split.",
    )
    parser.add_argument(
        "--max-in-flight",
        type=int,
        default=None,
        metavar="N",
        help="batch path only (`klt sim --batch-set --max-in-flight`): how many of "
        "the per-supply requests are in flight at once (klt's default: 4). The grid "
        "is one request per supply value, so the instances this run can occupy is "
        "--max-in-flight x --max-concurrent-jobs. The fleet is vCPU-budgeted "
        "(BATCH_MAX_VCPU), and a job submitted past the budget sits `pending` and is "
        "reported `not_launched` once --wait-for-capacity is spent -- so a split that "
        "asks for more instances than the budget allows loses whole supplies. "
        "Default: klt's.",
    )
    parser.add_argument(
        "--max-concurrent-jobs",
        type=int,
        default=None,
        metavar="N",
        help="batch path only (`batch.max_concurrent_jobs`): keep at most N of a "
        "split request's jobs in flight at once, so the split does not exhaust the "
        "fleet's instance cap. Default: every shard is submitted at once.",
    )
    parser.add_argument(
        "--max-workers",
        type=int,
        default=None,
        metavar="N",
        help="batch path only (`options.max_workers`): run at most N "
        "ngspice at once inside each fleet job, replacing the core-derived "
        "width (one per physical core: 8 on a c7i.4xlarge). A memory-heavy "
        "deck -- an extracted transient peaking at a few GB per ngspice -- is "
        "OOM-killed (`engine_killed`) at that width on a ~32 GiB instance, and "
        "its units are lost; N=4 trades wall time for completeness. Scheduling "
        "only: no measured value changes. A klt client newer than 0.10.0 may "
        "report `requested_max_workers` and `worker_max_workers` under "
        "`environment.remote`; 0.10.0 enforces the limit but reports neither. "
        "Default: klt's core-derived width. Refused on --backend local and "
        "remote (including when auto resolves to either) and on a klt client "
        "older than 0.10.0, which would not keep the limit.",
    )
    parser.add_argument(
        "--mem-per-worker-mb",
        type=float,
        default=None,
        metavar="MIB",
        help="batch path only (`options.mem_per_worker_mb`): declare "
        "the per-ngspice peak footprint in MiB (e.g. one unit's peak RSS) and "
        "the job's host lowers the pool to "
        "max(1, min(width, floor((available - 2 GiB) / MIB))) from its own "
        "MemAvailable, so the bound follows the instance type the fleet hands "
        "out instead of assuming one. Stacks with --max-workers (the cap "
        "applies on top) and replaces neither a job ceiling nor --timeout. "
        "Scheduling only. Default: unset -- klt sizes the pool from cores "
        "alone.",
    )
    parser.add_argument(
        "--capacity-retries",
        type=int,
        default=0,
        metavar="N",
        help="batch path only: re-submit a member the fleet refused for capacity "
        "(batch_no_capacity / batch_concurrency_cap) up to N more times with doubling "
        "backoff, after the --wait-for-capacity window has already been spent. Other "
        "failures are never retried. Default: 0 (off).",
    )
    parser.add_argument(
        "--klt-cmd",
        default="klt",
        metavar="CMD",
        help="the klt invocation for the batch path (default: `klt` on PATH). The "
        "runner/client version must match under 'enforce'; use e.g. "
        "`uvx --from klayout-tools==X.Y.Z klt` for a throwaway matching client "
        "instead of changing the host's tool.",
    )
    deferred = parser.add_argument_group(
        "submit now, collect later (issue #1373)",
        "A grid longer than one session: `--submit-only` launches it on the batch "
        "fleet and exits; `--collect` attaches to the jobs later and writes the "
        "ordinary record, from the flags, record id and netlist/manifest digests "
        "the submitting run laid down.",
    )
    deferred.add_argument(
        "--submit-only",
        action="store_true",
        help="batch path only: launch every per-supply request with `klt sim "
        "--submit-only` and exit 0 without waiting -- no record is written. The "
        "requests, receipts and the record inputs (record id, git state, start "
        "time, flags, netlist and manifest sha256) are saved under the work dir, "
        "which is printed as the submission to hand to a later `--collect`. Every "
        "request is launched at once (`--submit-only` cannot be combined with "
        "`--batch-set`), so `--max-in-flight` and `--capacity-retries` are refused; "
        "bound what the grid occupies with `--max-concurrent-jobs` instead. Deck "
        "transport and `--backend remote` are refused by name.",
    )
    deferred.add_argument(
        "--collect",
        metavar="SUBMISSION_DIR",
        help="collect a `--submit-only` submission into an ordinary record: reads "
        "every job with `klt sim --job-status`, attaches with `--attach`, and "
        "scores the reports exactly as the blocking path. Refuses, writing "
        "nothing, a netlist or manifest that changed since the submit, a job the "
        "fleet has not finished (collect again later), or a unit whose result was "
        "never observed. The record takes the submitting run's flags; EXPERIMENT, "
        "when given, must name the same experiment.",
    )
    parser.add_argument(
        "--ngspice-threads",
        type=int,
        default=0,
        metavar="N",
        help="cap ngspice's OWN OpenMP thread count per point ('set num_threads=N'); "
        "0 leaves its default (one thread per processor). A scheduling knob: it "
        "changes neither the circuit nor the analysis, only how ngspice schedules "
        "the solve. On a contended host, 3.4x faster wall / 16x less CPU at N=1 for "
        "a ~1300-device deck, because the default makes concurrent -j points fight "
        "for cores and spin. Grid throughput comes from -j; this stops each point "
        "from oversubscribing the machine. MEASURED VALUES are unaffected on every "
        "deck A/B'd so far, including a full-length gate-level one: identical to all "
        "ten printed digits at N=1 vs N=4 on sim/sar-logic-timing (ideal XSPICE), "
        "sim/cdac-bit-settling (real PDK devices) and all 16 measurements of "
        "sim/sar-logic-functional-gates (synthesized standard cells, full 64.5 us "
        "run). The ACCEPTED-TIMESTEP SEQUENCE is a separate claim and is NOT "
        "invariant: on the two small decks the timepoint counts match exactly, but "
        "on gate-level decks N perturbs the sequence from the 2nd accepted point "
        "(11590 vs 11538 points on sar-logic-functional-gates; 2039 vs 4311 on "
        "sar-logic-timing-gates). Both are valid solutions within the solver's "
        "tolerance -- see sim/sar-logic-functional-gates/investigations/"
        "20260918-issue-309-flag-measurement-neutrality.md. Note also that under a "
        "tight CPU share N>1 buys nothing: N=4 accrues the same total CPU as N=1, "
        "split four ways.",
    )
    parser.add_argument(
        "--save-measured-vectors",
        action="store_true",
        help="retain ONLY the node voltages this manifest's own meas lines read "
        "(emits an ngspice 'save v(a) v(b) ...' line) instead of ngspice's default "
        "'keep every node voltage and branch current'. It restricts OUTPUT only: the "
        "solver is handed the identical network either way. Buy it for memory, not "
        "speed -- on decks where retention rather than CPU is the binding constraint, "
        "e.g. sar-logic-timing-gates grows ~4.6 MB of resident set per simulated ns "
        "(~39 GB for its ratified 8.5 us run) without it and a flat ~160 MiB with it. "
        "MEASURED VALUES are unaffected on every deck A/B'd so far, including a "
        "full-length gate-level one: identical to all ten printed digits on "
        "sim/sar-logic-timing (ideal XSPICE), sim/cdac-bit-settling (real PDK "
        "devices) and all 16 measurements of sim/sar-logic-functional-gates "
        "(synthesized standard cells, full 64.5 us run, zero 'out of interval' "
        "meas lines). The ACCEPTED-TIMESTEP SEQUENCE is a separate claim and is NOT "
        "invariant: on the two small decks the timepoint counts match exactly, but "
        "on gate-level decks the save list perturbs the sequence from the 3rd "
        "accepted point (11589 vs 11590 points on sar-logic-functional-gates; 2574 "
        "vs 2039 to the same 250 ns on sar-logic-timing-gates). Both are valid "
        "solutions within the solver's tolerance, so compare two records "
        "digit-for-digit only at matching retention AND thread settings -- see "
        "sim/sar-logic-functional-gates/investigations/"
        "20260918-issue-309-flag-measurement-neutrality.md. Refuses (exit 3) on a "
        "manifest that references a differential v(a,b), a branch current i(...), or "
        "a device parameter, rather than silently omitting a vector a meas line needs.",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=runner.DEFAULT_TIMEOUT_S,
        help="per-point ngspice timeout in seconds",
    )
    parser.add_argument(
        "--sabotage-corners",
        action="store_true",
        help="NEGATIVE CONTROL (self-test only): keep the corner names but force every "
        "model section to typical, reproducing a runner that only *looks* like it "
        "sweeps process corners. A healthy testbench MUST fail its per-axis "
        "sensitivity checks under this flag. Implies --no-write.",
    )

    record = parser.add_argument_group(
        "evidence record (sim/README.md)",
        "Fields written into records/<record-id>.md. Evidence-block fields "
        "come from the manifest's committed 'evidence' block -- the single "
        "reviewable route (#810) -- so only the run-scoped flags below apply.",
    )
    record.add_argument(
        "--claim",
        default="",
        help="spec line this run substantiates, e.g. 'spec/adc.md#inl-dnl' "
        "(overrides the manifest's 'claim')",
    )
    record.add_argument(
        "--supersedes",
        default="",
        metavar="RECORD_ID",
        help="prior record-id this record corrects or replaces",
    )
    record.add_argument(
        "--subset-reason",
        default="",
        metavar="TEXT",
        help="why this run is not the full mandated PVT matrix; required before "
        "a subset run may be recorded as evidence",
    )
    record.add_argument(
        "--note",
        action="append",
        default=[],
        metavar="TEXT",
        help="free-text note carried verbatim into the record (repeatable)",
    )

    parser.add_argument(
        "--netlist",
        metavar="PATH",
        help="run the manifest's measure/check/analyses machinery against an "
        "ALTERNATE netlist fragment instead of the one named in tb.json -- "
        "e.g. a post-layout extracted core wired with the same tag convention "
        "(sim/README.md 'Extracted vs schematic semantics': the extracted "
        "record lives in the SAME experiment directory as the schematic one, "
        "so this reuses the schematic manifest's methodology byte-for-byte "
        "rather than hand-duplicating it). Re-validated against the same "
        "forbidden-directive rule as the manifest's own netlist.",
    )
    parser.add_argument(
        "--netlist-provenance",
        metavar="TEXT",
        help="override the manifest's netlist_provenance ('schematic' by default) -- "
        "'extracted' / 'extracted (<detail>)' for a post-layout netlist, or "
        "'schematic (<detail>)' for a parametric variant of the schematic deck "
        "(e.g. the same generator run at a different device value). Required "
        "in practice whenever --netlist is used, so the record's 'Netlist "
        "provenance' field is not silently wrong.",
    )
    parser.add_argument(
        "--allow-toolchain-drift",
        action="store_true",
        help="proceed even though the installed ngspice / PDK revision does not match "
        "sim/toolchain.json. The drift is stamped into every record written under "
        "this flag; without it, a drifted toolchain is a hard error and nothing is "
        "simulated.",
    )
    parser.add_argument(
        "--no-write",
        action="store_true",
        help="run but do not record evidence (debugging only)",
    )
    parser.add_argument("--quiet", action="store_true", help="only print the summary")
    parser.add_argument(
        "--version", action="version", version=f"gf180-sar-adc harness {HARNESS_VERSION}"
    )
    return parser


def cmd_list() -> int:
    print("Experiments (sim/<slug>/testbench/tb.json):")
    for directory in tb_mod.discover(SIM_DIR):
        try:
            tb = tb_mod.load(directory)
            print(f"  {directory.name:<20} {tb.description or tb.name}")
        except Exception as exc:  # noqa: BLE001 - surface bad manifests, keep listing
            print(f"  {directory.name:<20} !! {exc}")
    print("\nCorner sets:")
    for name, members in sorted(corners_mod.CORNER_SETS.items()):
        print(f"  {name:<20} {', '.join(members)}")
    print("\nCorners:")
    for name, corner in corners_mod.CORNERS.items():
        print(f"  {name:<20} {corner.description}")
        print(f"  {'':<20} sections: {' '.join(corner.sections)}")
    return EXIT_OK


def cmd_check_env() -> int:
    """Report the resolved toolchain.

    Two distinct failure exit codes, because the callers need to tell them
    apart: ``3`` means something is **missing** (install it), ``1`` means
    everything is present but a pinned version **drifted** (a real problem
    that must not be reported as "tools unavailable, skipping").
    """
    status = EXIT_OK
    ngspice_version = ""
    pdk_version = ""
    try:
        ngspice_version = runner.ngspice_version()
        print(f"ngspice : OK   {ngspice_version}")
    except NgspiceMissing as exc:
        print(f"ngspice : MISSING\n{exc}")
        status = EXIT_ENVIRONMENT
    try:
        pdk = find_pdk()
        pdk_version = pdk.version
        print(f"PDK     : OK   {pdk.path} (open_pdks {pdk_version}, via {pdk.source})")
        print(f"  models: {pdk.model_lib}")
        print(f"  xschem: {pdk.xschem_dir}")
        try:
            print(f"  MIM   : stack {pdk.mim_stack}, unit cap {pdk.mim_subckt('2f0')}")
        except UnknownVariant as exc:
            print(f"  MIM   : UNKNOWN\n{exc}")
            status = EXIT_ENVIRONMENT
        print(f"  installer: {describe_installer(pdk.installer)}")
    except PdkNotFound as exc:
        print(f"PDK     : MISSING\n{exc}")
        status = EXIT_ENVIRONMENT

    pins = toolchain_mod.load_pins()
    if not pins:
        print("pins    : NONE  (sim/toolchain.json absent or empty — nothing is pinned)")
        return status
    if status == EXIT_ENVIRONMENT:
        print("pins    : SKIPPED (install the missing tool above first)")
        return status
    drifts = toolchain_mod.check(
        pdk_version, ngspice_version, sys.version.split()[0], pins=pins
    )
    if not drifts:
        print(
            "pins    : OK   " + ", ".join(f"{k}={v}" for k, v in pins.items())
        )
        return status
    print("pins    : DRIFT")
    print(toolchain_mod.format_drifts(drifts))
    return EXIT_CHECK_FAILED


def cmd_print_env() -> int:
    """Emit shell exports so xschem/ngspice see the same PDK the harness picked."""
    try:
        pdk = find_pdk()
    except PdkNotFound as exc:
        print(f"# gf180mcu PDK not found\n# {exc.args[0].splitlines()[0]}", file=sys.stderr)
        return EXIT_ENVIRONMENT
    library_path = ":".join(
        str(p)
        for p in [REPO_ROOT / "design"]
        + [d / tb_mod.TESTBENCH_DIRNAME for d in tb_mod.discover(SIM_DIR)]
    )
    print(f'export PDK_ROOT="{pdk.path.parent}"')
    print(f'export PDK="{pdk.variant}"')
    print(f'export GF180_PDK_PATH="{pdk.path}"')
    print(f'export GF180_MODELS="{pdk.ngspice_dir}"')
    print(f'export XSCHEM_USER_LIBRARY_PATH="{library_path}"')
    return EXIT_OK


def merge_extensions(
    manifest_extensions: evidence_mod.Extensions, args: argparse.Namespace
) -> evidence_mod.Extensions:
    """Extend the manifest's ``evidence`` block with ``--note`` appends.

    Every evidence field travels the committed, reviewable manifest route
    (``harness/evidence.py`` ``from_manifest``); the withdrawn per-run CLI
    overrides are gone (#810), so the only per-run addition is a note.
    """
    merged = dataclasses.replace(manifest_extensions)
    if getattr(args, "note", None):
        merged.notes = list(merged.notes) + list(args.note)
    merged.validate()
    return merged


def _klt_batch_and_backend(args):
    """The request's ``batch`` block and the resolved off-host backend name.

    Shared by the corner-set and the deck-transport submits, so a batch-block
    flag or a backend rule has one place to land. Raises
    :class:`batch.BatchError` when no off-host backend resolved.
    """
    block = batch_mod.batch_block(
        runner_version_check=args.runner_version_check,
        max_units_per_job=args.max_units_per_job,
        max_concurrent_jobs=args.max_concurrent_jobs,
    )
    requested = batch_mod.klt_backend_name(args.backend)
    if requested not in batch_mod.OFFHOST_BACKENDS:
        raise batch_mod.BatchError("no off-host backend resolved; refusing to call klt sim without one")
    return block, requested


def _write_json(path: Path, payload) -> None:
    path.write_text(json.dumps(payload, indent=2) + "\n")


def _prepare_supply_set(args, tb, pdk, plan, corner_list, temperatures, supplies,
                        klt_dir: Path, block: dict, pool: dict | None = None,
                        save_vectors: list[str] | None = None):
    """Build a fresh grid's per-supply requests and lay them down; return the members.

    The one place a run's flags reach a ``klt sim`` request
    (:func:`batch.build_supply_set`), so a blocking run
    (:func:`_run_through_klt`) and a ``--submit-only`` one
    (:func:`_submit_through_klt`) send the same request for the same grid and
    flags. One request per supply value, each body binding ``.param
    vdd_val=<V>`` (issue #505): klt's corners.supply_v axis can only alter a
    source, and vdd_val also sets the clocks, references and thresholds at
    parse time. What becomes of the members -- launched and read back, or
    launched and receipted -- stays with the caller. ``pool`` is the
    worker-pool bound (:func:`batch.pool_options`), validated by the caller
    before anything is launched. ``save_vectors`` is the save list ``run``
    derived once for the grid under ``--save-measured-vectors`` (``None``
    with the flag off); it is not derived here again.
    """
    members = batch_mod.build_supply_set(
        tb, pdk, plan, corner_list, temperatures, supplies,
        timeout_s=args.timeout,
        num_threads=args.ngspice_threads,
        save_vectors=save_vectors,
        batch=block,
        pool=pool,
    )
    klt_dir.mkdir(parents=True, exist_ok=True)
    for member in members:
        (klt_dir / member.body_name).write_text(member.body)
        (klt_dir / member.request_name).write_text(batch_mod.request_text(member.request))
    return members


def _check_deferred_route(args, tb, route: str, decks: bool, requested_backend: str) -> None:
    """Refuse, by name and before anything launches, a shape the deferred path
    (:func:`_submit_through_klt` / :func:`collect`) does not carry.

    Raises :class:`batch.BatchError`. A collecting run re-checks the manifest
    it verified by digest, so in practice this guards the submit.
    """
    what = "--collect" if not args.submit_only else "--submit-only"
    if route != "klt":
        raise batch_mod.BatchError(
            f"{what} hands the grid to the batch fleet, but this run resolved to the "
            f"local runner (--backend {args.backend}); pass --backend batch, or drop the flag"
        )
    if decks:
        raise batch_mod.BatchError(
            f"{what} does not carry deck transport ({tb.directory / tb_mod.MANIFEST_NAME} "
            "sets \"klt_decks\": true): this path submits and attaches the per-supply "
            "corner requests only. Run the grid as a blocking `klt sim` run instead."
        )
    if requested_backend != "batch":
        raise batch_mod.BatchError(
            f"{what} needs the batch fleet, but the backend resolved to "
            f"{requested_backend!r}: `--backend remote` provisions an instance for one "
            "blocking run and cannot be attached to later. Pass --backend batch."
        )
    if args.max_in_flight is not None or args.capacity_retries:
        raise batch_mod.BatchError(
            f"{what} cannot take --max-in-flight or --capacity-retries: both bound "
            "`klt sim --batch-set`, which `--submit-only` cannot be combined with, so "
            "every request is launched at once. Bound what the grid occupies with "
            "--max-concurrent-jobs instead."
        )


def _submit_through_klt(
    args, tb, pdk, plan, corner_list, temperatures, supplies, workdir, record_id,
    started_utc, git, pdk_root=None, pool=None, save_vectors=None,
) -> Path:
    """Launch the grid with ``klt sim --submit-only`` and leave it to a later ``--collect``.

    Returns the submission directory (the work dir). The submission document
    (:class:`batch.Submission`) is written before anything launches and
    rewritten as each receipt arrives, so the job ids survive a submit that is
    killed or fails part-way; a failed submit leaves it marked ``failed`` for
    :func:`collect` to refuse. Nothing is recorded here, and nothing runs on
    this host. ``save_vectors`` is the save list ``run`` derived once for
    the grid (:func:`_prepare_supply_set`).
    """
    block, requested = _klt_batch_and_backend(args)
    klt_dir = workdir / "klt"
    members = _prepare_supply_set(
        args, tb, pdk, plan, corner_list, temperatures, supplies, klt_dir, block, pool,
        save_vectors=save_vectors,
    )
    submission = batch_mod.Submission(
        experiment=tb.experiment,
        # Resolved: a later session may run from another working directory.
        testbench_path=str(tb.directory.resolve()),
        record_id=record_id,
        started_utc=started_utc,
        git=git,
        args=vars(args),
        netlist_path=str(tb.netlist.resolve()),
        netlist_sha256=tb.netlist_sha256,
        manifest_sha256=tb.manifest_sha256,
        pdk_variant=pdk.variant,
        pdk_version=pdk.version,
        requested_backend=requested,
        members=[batch_mod.MemberSubmission.of(m) for m in members],
    )
    path = workdir / batch_mod.SUBMISSION_NAME
    wall_start = time.monotonic()
    batch_mod.write_submission(submission, path)

    def note(member, receipt):
        submission.record_receipt(member.stem, receipt)
        batch_mod.write_submission(submission, path)
        if not args.quiet:
            print(f"[{len(submission.launched_jobs())} launched] {member.request_name}: "
                  f"{batch_mod.describe_receipt(receipt)}")

    try:
        batch_mod.submit_only(
            members, klt_dir, klt_dir / "out", requested, klt_cmd=args.klt_cmd,
            pdk_root=pdk_root, on_receipt=note,
        )
    except batch_mod.BatchError as exc:
        submission.fail(str(exc), time.monotonic() - wall_start)
        batch_mod.write_submission(submission, path)
        launched = submission.launched_jobs()
        raise batch_mod.BatchError(
            f"{exc}\nThe submission {path} is incomplete and cannot be collected; "
            "submit the grid again."
            + (
                f" Its earlier requests are left running on the fleet -- cancel each "
                f"with `klt sim --cancel <job-id>`: {', '.join(launched)}."
                if launched else ""
            )
        ) from exc
    submission.finish(time.monotonic() - wall_start)
    batch_mod.write_submission(submission, path)
    return workdir


def _run_through_klt(
    args, tb, pdk, plan, corner_list, temperatures, supplies, points,
    workdir, log_dir, stage_exp, record_id, no_write, progress, pins, pdk_root=None,
    submission=None, pool=None, save_vectors=None,
):
    """Submit the grid as a ``klt sim`` request and read the report back.

    Returns ``(results, execution, ngspice_label, fleet_toolchain_drifts)``.
    Raises :class:`batch.BatchError` on any failure to export or submit; there
    is no local fallback (see ``harness/batch.py``). ``pdk_root`` is the root
    under which the variant is the captured ``pdk`` tree
    (``batch.klt_pdk_root``); the ``klt sim`` child gets it in ``PDK_ROOT`` so
    its client PDK stamp describes that install (issue #1343).

    With ``submission`` (:class:`batch.Submission`, issue #1373) this is the
    collecting half of a ``--submit-only`` run: the members are the files the
    submit laid down, read back and checked against their digests, and the
    reports come from ``--attach`` instead of a fresh submit. From the
    outcomes on, both paths are one.

    ``save_vectors`` is the save list ``run`` derived once for the grid under
    ``--save-measured-vectors`` (``None`` with the flag off). A fresh run
    stages its requests with it; either run's runner caveat is raised when it
    has entries, exactly as a request's ``save_mode`` is set when it does.
    """
    block, requested = _klt_batch_and_backend(args)
    klt_dir = workdir / "klt"
    deferred = None
    if submission is not None:
        members = batch_mod.load_submitted_set(submission, klt_dir)
        outcomes = batch_mod.collect_set(
            members, submission.receipts(), klt_dir, klt_dir / "out", requested,
            klt_cmd=args.klt_cmd, pdk_root=pdk_root,
        )
        envelope = None
        deferred = {
            "submitted_utc": submission.started_utc,
            "collected_utc": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
        }
    else:
        members = _prepare_supply_set(
            args, tb, pdk, plan, corner_list, temperatures, supplies, klt_dir, block, pool,
            save_vectors=save_vectors,
        )
        outcomes, envelope = batch_mod.submit_set(
            members, klt_dir, klt_dir / "out", requested, klt_cmd=args.klt_cmd,
            max_in_flight=args.max_in_flight,
            capacity_retries=args.capacity_retries,
            pdk_root=pdk_root,
        )
    if envelope is not None:
        _write_json(klt_dir / "set-report.json", envelope)
    for member, outcome in zip(members, outcomes):
        if outcome.report is not None:
            _write_json(klt_dir / f"{member.stem}.report.json", outcome.report)

    results = batch_mod.to_point_results(
        tb, plan, points, outcomes, workdir, log_dir or workdir, args.timeout
    )
    for result in results:
        progress(result)
    # The members whose points are actually banked. They alone are checked
    # against the pins below, so they alone may name the engine and PDK the
    # record claims to have run on (issue #760).
    scored = batch_mod.scored_outcomes(outcomes, results)
    execution = batch_mod.execution_summary(
        outcomes, members, requested, identity=scored, deferred=deferred
    )
    if not no_write:
        snap_dir = stage_exp / report.SNAPSHOT_DIR
        snap_dir.mkdir(parents=True, exist_ok=True)
        for member, outcome in zip(members, outcomes):
            (snap_dir / f"{record_id}.batch-body.{member.stem}.spice").write_text(member.body)
            (log_dir / f"klt-request.{member.stem}.json").write_text(
                batch_mod.request_text(member.request)
            )
            if outcome.report is not None:
                _write_json(log_dir / f"klt-report.{member.stem}.json", outcome.report)
        if envelope is not None:
            _write_json(log_dir / "klt-set-report.json", envelope)
    batch_mod.apply_runner_caveats(
        execution, outcomes,
        needs_honored_options=bool(args.ngspice_threads or save_vectors),
    )
    # Only the members whose points are being banked can make this record
    # incomparable with the existing ones. A member that scored nothing --
    # a Spot reclaim returns no banner to parse -- is absence, not drift, and
    # must not discard the good points of the members that did run (issue
    # #760). A *scored* member that is off-pin or unidentifiable still refuses.
    fleet_drifts = batch_mod.fleet_toolchain_drifts(scored, pins)
    return (results, execution,
            batch_mod.ngspice_label(outcomes, identity=scored), fleet_drifts)


def _run_decks_through_klt(args, tb, pdk, points, workdir, log_dir, stage_exp, record_id,
                           no_write, progress, pins, pdk_root=None, pool=None,
                           save_vectors=None):
    """Submit the grid as one ``klt sim`` deck-list request and score it back.

    The deck-transport twin of :func:`_run_through_klt`: nothing about the
    measurement is re-expressed, so there is no corner plan to check -- each
    PVT point's deck is the local runner's, and :func:`batch.deck_results`
    scores each unit with the local runner's own rule once it has verified
    that the deck which ran is the deck which was composed. Raises
    :class:`batch.BatchError` on any failure to submit; there is no local
    fallback. ``pdk_root`` is the root under which the variant is the
    captured tree the model files were staged from (``batch.klt_pdk_root``);
    the ``klt sim`` child gets it in ``PDK_ROOT`` (issue #1343).

    ``save_vectors`` is the save list ``run`` derived once for the grid under
    ``--save-measured-vectors`` (``None`` with the flag off); every deck is
    composed with it. The runner caveat goes by the flag, as before.

    The report is scored once (:func:`batch.deck_results`), right after it
    comes back: one transcript read per point, which the point's check is
    derived from and which is then scored and retained. The scorer returns
    that :class:`batch.DeckAttestation` beside the results, and the
    execution summary reads it, so the counts the record carries are the
    facts the points were judged on.
    """
    block, requested = _klt_batch_and_backend(args)
    build = batch_mod.build_deck_request(
        tb, pdk, points, timeout_s=args.timeout,
        num_threads=args.ngspice_threads, save_measured=bool(args.save_measured_vectors),
        batch=block, pool=pool, save_vectors=save_vectors,
    )
    deck_dir = workdir / "klt-decks"
    request_path = batch_mod.write_deck_request(build, deck_dir)
    outdir = deck_dir / "out"
    klt_report = batch_mod.submit_decks(request_path, outdir, requested, klt_cmd=args.klt_cmd,
                                        pdk_root=pdk_root)
    results, attestation = batch_mod.deck_results(
        tb, points, build, klt_report, outdir, log_dir or workdir, args.timeout,
    )
    for result in results:
        progress(result)
    if not no_write:
        # The decks are the netlist snapshots of this record: one per point,
        # exactly as the runner read them. The request and klt's report go
        # next to the logs, as on the corner path.
        snap_dir = stage_exp / report.SNAPSHOT_DIR
        snap_dir.mkdir(parents=True, exist_ok=True)
        for corner_id, deck in build.decks.items():
            (snap_dir / f"{record_id}.deck.{corner_id}.spice").write_text(deck)
        (log_dir / "klt-request.json").write_text(batch_mod.request_text(build.request))
        _write_json(log_dir / "klt-report.json", klt_report)
    execution = batch_mod.deck_execution_summary(
        build, klt_report, pdk, requested, attestation=attestation, results=results,
    )
    batch_mod.apply_runner_caveats(
        execution, klt_report,
        needs_honored_options=bool(args.ngspice_threads or args.save_measured_vectors),
    )
    engine_label = batch_mod.ngspice_label(klt_report, engine_version=execution["engine_version"])
    return results, execution, engine_label, batch_mod.deck_toolchain_drifts(klt_report, pins, results)


def _clear_staged(stage_exp: Path, log_dir: Path, record_id: str) -> int:
    """Remove what an earlier, failed collect of this record staged, and count it.

    A collect that failed after staging (the store refused, say) leaves this
    record's bytes under the git-ignored stage tree, and the record id is the
    submission's -- a retry cannot mint another. They are regenerated from the
    same reports, so they are cleared here rather than tripping the append-only
    guard on its own leftovers. Only this record id's files are touched.
    """
    cleared = 0
    for path in (stage_exp / report.SNAPSHOT_DIR).glob(f"{record_id}.*"):
        path.unlink()
        cleared += 1
    if log_dir.is_dir():
        cleared += sum(1 for _ in log_dir.rglob("*"))
        shutil.rmtree(log_dir, ignore_errors=True)
    return cleared


def run(args: argparse.Namespace, submission: batch_mod.Submission | None = None) -> int:
    """One grid. With ``submission`` this is the collecting half of a
    ``--submit-only`` run (issue #1373): the record is built from what the
    submitting session laid down, and the reports come from ``--attach``.
    ``args.collect`` names the directory holding it and is this run's work
    dir, whatever this session's ``WORK_DIR`` (issue #1376)."""
    collecting = submission is not None
    tb_path = Path(submission.testbench_path) if collecting else _resolve_tb_path(args.testbench)
    tb = tb_mod.load(tb_path)

    if args.netlist:
        netlist_override = Path(args.netlist).resolve()
        if not netlist_override.is_file():
            print(f"error: --netlist {args.netlist!r} does not exist", file=sys.stderr)
            return EXIT_ENVIRONMENT
        tb = dataclasses.replace(tb, netlist=netlist_override)
        tb_mod.validate_netlist(tb)
    if args.netlist_provenance:
        netlist_provenance = args.netlist_provenance
        if not tb_mod.valid_netlist_provenance(netlist_provenance):
            print(
                "error: --netlist-provenance must be 'schematic', "
                "'schematic (<detail>)' or start with 'extracted'; "
                f"got {netlist_provenance!r}",
                file=sys.stderr,
            )
            return EXIT_ENVIRONMENT
        tb = dataclasses.replace(tb, netlist_provenance=netlist_provenance)
    if args.netlist and tb.netlist_provenance == "schematic":
        print(
            "error: --netlist points at an alternate netlist but "
            "netlist_provenance is still 'schematic' -- pass --netlist-provenance "
            "explicitly (sim/README.md 'Netlist provenance' is required so "
            "post-layout re-runs are distinguishable from the schematic record)",
            file=sys.stderr,
        )
        return EXIT_ENVIRONMENT
    if collecting:
        # The grid that ran was exported from these two files; refuse an edit.
        try:
            batch_mod.check_submission_inputs(submission, tb)
        except batch_mod.BatchError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return EXIT_ENVIRONMENT

    extensions = merge_extensions(tb.evidence, args)

    try:
        # Capture the installer before anything is staged or read, so the
        # record names the install the grid used, not whatever the variant
        # symlink points at when the grid returns. `klt sim` is told a root
        # under which the variant is this captured (symlink-resolved) tree, so
        # a variant link that moves mid-run cannot make klt stamp a different
        # install than the one this run checked and prepared its requests
        # from (batch.klt_pdk_root, at the submit below).
        pdk = find_pdk().capture_installer()
        pdk.mim_stack  # fail loudly here, not mid-grid  # noqa: B018
    except (PdkNotFound, UnknownVariant) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ENVIRONMENT
    if collecting:
        try:
            batch_mod.check_submission_pdk(submission, pdk)
        except batch_mod.BatchError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return EXIT_ENVIRONMENT
    try:
        pins = toolchain_mod.load_pins()
    except toolchain_mod.PinsError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ENVIRONMENT

    corner_names = args.corners or ([args.corner_set] if args.corner_set else list(tb.corners))
    corner_list = corners_mod.resolve_corners(corner_names)

    # The negative control must never be able to enter the evidence tree.
    no_write = args.no_write or args.sabotage_corners
    if args.sabotage_corners:
        corner_list = corners_mod.sabotage(corner_list)

    temperatures = args.temps if args.temps is not None else list(tb.temperatures_c)
    nominal = args.supply if args.supply is not None else tb.nominal_supply_v
    tolerance = args.supply_tol if args.supply_tol is not None else tb.supply_tolerance
    supplies = corners_mod.supply_points(nominal, tolerance)
    points = corners_mod.build_grid(corner_list, temperatures, supplies)

    # sim/README.md: an evidence record must cover the full mandated PVT
    # matrix unless it states why a subset was used. Refuse to record a thin
    # run without that justification rather than quietly banking weak evidence.
    conformance = report.matrix_conformance(tb, points)
    if not no_write and not conformance["full"] and not args.subset_reason:
        print(
            "error: this run is a subset of the PVT matrix CLAUDE.md mandates:\n  - "
            + "\n  - ".join(conformance["missing"])
            + "\nRecord it with --subset-reason '<why>', or re-run the full matrix,"
            "\nor use --no-write if this is just a debugging run.",
            file=sys.stderr,
        )
        return EXIT_ENVIRONMENT

    # A run that is already declared non-evidence, or that carries a written
    # subset justification, may leave an axis unswept; a recorded full-matrix
    # run may not.
    allow_unswept_axes = no_write or bool(args.subset_reason)

    # Route the grid. On a dispatch host ($KLT_SIM_BACKEND=batch) a multi-point
    # grid goes to `klt sim` and never runs on this host's cores.
    try:
        route = batch_mod.resolve_backend(
            args.backend, len(points), allow_local_grid=args.allow_local_grid
        )
    except batch_mod.BatchError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ENVIRONMENT
    # The pool bound is checked on every route, before klt is invoked, a record
    # id is reserved or a point starts. A collect replays the flags of jobs
    # already launched: nothing to gate there.
    try:
        pool = batch_mod.pool_options(args.max_workers, args.mem_per_worker_mb)
        if pool and not collecting and route != "klt":
            batch_mod.check_pool_support("local")
    except batch_mod.BatchError as exc:
        print(f"error: {exc}", file=sys.stderr)
        print("nothing was launched, and no point was run on this host.", file=sys.stderr)
        return EXIT_ENVIRONMENT
    plan = None
    decks = route == "klt" and tb.klt_decks
    if args.submit_only or collecting:
        # Issue #1373: a shape the deferred path does not carry is refused by
        # name here, before anything is launched.
        try:
            _check_deferred_route(
                args, tb, route, decks, batch_mod.klt_backend_name(args.backend)
            )
        except batch_mod.BatchError as exc:
            print(f"error: {exc}", file=sys.stderr)
            print("nothing was launched, and no point was run on this host.", file=sys.stderr)
            return EXIT_ENVIRONMENT
    if route == "klt":
        try:
            if decks:
                # Deck transport runs the composed decks verbatim; nothing is
                # re-expressed, so there is no corner export to check.
                batch_mod.klt_available(args.klt_cmd)
            else:
                plan = batch_mod.check_exportable(tb)
                batch_mod._fragment_text(tb)
                batch_mod.klt_available(args.klt_cmd)
        except batch_mod.BatchError as exc:
            print(
                f"error: cannot run {tb.experiment} through klt sim: {exc}\n"
                "(nothing was simulated, and nothing was run locally; "
                "--backend local runs it on this host on purpose). A manifest "
                "the corner request cannot carry can set \"klt_decks\": true to "
                "run its composed decks verbatim instead (sim/harness/README.md, "
                "\"Deck transport\").",
                file=sys.stderr,
            )
            return EXIT_ENVIRONMENT
        if pool and not collecting:
            try:
                batch_mod.check_pool_support(
                    batch_mod.klt_backend_name(args.backend), args.klt_cmd
                )
            except batch_mod.BatchError as exc:
                print(f"error: {exc}", file=sys.stderr)
                print("nothing was launched, and no point was run on this host.", file=sys.stderr)
                return EXIT_ENVIRONMENT
        if args.sabotage_corners:
            print("error: --sabotage-corners is a local self-test; use --backend local",
                  file=sys.stderr)
            return EXIT_ENVIRONMENT
        # The engine that runs the points is the fleet's: it is checked after the
        # run, from klt's own report. Here only what this host contributes (the
        # staged design.ngspice and the PDK it resolves) is checked.
        drifts = [d for d in toolchain_mod.check(
            pdk.version, "ngspice-99", sys.version.split()[0], pins=pins
        ) if d.tool != "ngspice"]
    else:
        try:
            ngspice = runner.ngspice_version()
        except NgspiceMissing as exc:
            print(f"error: {exc}", file=sys.stderr)
            return EXIT_ENVIRONMENT
        drifts = toolchain_mod.check(pdk.version, ngspice, sys.version.split()[0], pins=pins)
    # Pinned-toolchain gate. Checked before a single point is simulated -- so a
    # drifted toolchain can never emit partial results or bank numbers that are
    # not comparable with the existing records.
    if drifts and not args.allow_toolchain_drift:
        print("error: " + toolchain_mod.format_drifts(drifts), file=sys.stderr)
        return EXIT_ENVIRONMENT
    toolchain_summary = toolchain_mod.summary(
        drifts, pins, allowed=bool(args.allow_toolchain_drift)
    )

    experiment_dir = tb.experiment_dir
    records_dir = experiment_dir / report.RECORDS_DIR
    stage_exp = STAGE_DIR / tb.experiment

    # Issue #636: an evidence-writing run must be storable before any
    # simulation time is spent. No broker, no `klt artifact put`, or a broker
    # that is unreachable or refuses: refuse now. Never fall back to blobs.
    if not no_write:
        try:
            store_mod.preflight(REPO_ROOT, klt=args.klt_cmd)
        except store_mod.StoreError as exc:
            print(
                f"EVIDENCE STORE UNAVAILABLE -- refusing to simulate: {exc}. "
                "Evidence bytes go to the artifact store only (sim/README.md, "
                "\"Stored evidence\"); --no-write runs need no store.",
                file=sys.stderr,
            )
            return EXIT_NOT_STORED

    jobs = args.jobs or min(8, (os.cpu_count() or 2))
    work_base = WORK_DIR / tb.experiment
    if collecting:
        # The record id, git state and start time are the submitting run's:
        # they describe the tree the grid was exported from, and the id is
        # already reserved under the work dir that holds the submission.
        record_id = submission.record_id
        git = submission.git
        started_utc = submission.started_utc
        workdir = Path(args.collect).resolve()
    else:
        started = _dt.datetime.now(_dt.timezone.utc)
        # Sample git state *before* the run: the harness writes its own per-corner
        # logs into the tracked evidence tree, so sampling afterwards would mark
        # every record as taken against a dirty tree.
        git = report.git_provenance(REPO_ROOT)
        # reserve_dir: every run -- --no-write included -- creates its own
        # workdir, so reserving the id there atomically (rather than against
        # records_dir, which is only written at the very end of a run) stops two
        # concurrent runs of the same experiment started in the same second from
        # minting the same record-id (#377). It is scratch (sim/.work/, never
        # tracked as evidence), so a --no-write run reserving here still never
        # touches the evidence tree.
        record_id = report.allocate_record_id(
            REPO_ROOT, records_dir, started, git=git, reserve_dir=work_base
        )
        started_utc = started.isoformat(timespec="seconds")
        workdir = work_base / record_id
    log_dir = None if no_write else stage_exp / report.CORNERS_DIR / record_id
    if collecting and not no_write:
        cleared = _clear_staged(stage_exp, log_dir, record_id)
        if cleared:
            print(
                f"note: cleared {cleared} staged leftover(s) of an earlier collect of "
                f"{record_id} that did not store", file=sys.stderr,
            )

    if not args.quiet:
        print(f"experiment: {tb.experiment}"
              + (f"  ({tb.description})" if tb.description else ""))
        print(f"pdk       : {pdk.variant} @ {pdk.version}  ({pdk.path}, MIM {pdk.mim_stack})")
        if route == "klt":
            print(f"backend   : klt sim ({args.backend if args.backend != 'auto' else '$KLT_SIM_BACKEND=' + os.environ.get('KLT_SIM_BACKEND', '')})"
                  + (", deck transport (one verbatim deck per point)" if decks else "")
                  + " -- grid runs off this host; engine/PDK checked from klt's report")
        else:
            print(f"ngspice   : {ngspice}")
        if collecting:
            print(f"collect   : {args.collect}  (submitted {submission.started_utc})")
        print(f"corners   : {', '.join(c.name for c in corner_list)}")
        print(f"temps (C) : {', '.join(report._fmt(t) for t in temperatures)}")
        print(f"supply (V): {', '.join(report._fmt(v) for v in supplies)} "
              f"(nominal {report._fmt(nominal)} +/-{tolerance * 100:g}%)")
        print(f"points    : {len(points)}  (jobs={jobs})")
        print(f"record id : {record_id}")
        if drifts:
            print()
            print("*** TOOLCHAIN DRIFT accepted via --allow-toolchain-drift: ***")
            for drift in drifts:
                print(f"***   {drift}")
            print("*** Any record written below is stamped as not comparable with  ***")
            print("*** records taken against the pinned toolchain.                 ***")
        if args.sabotage_corners:
            print()
            print("*** NEGATIVE CONTROL: every corner forced to the typical sections. ***")
            print("*** A healthy testbench MUST report FAIL below. Nothing is recorded. ***")
        print()

    completed = 0

    def progress(result):
        nonlocal completed
        completed += 1
        if args.quiet:
            return
        flag = {"ok": "ok  ", "failed": "FAIL", "error": "ERR "}[result.status]
        if result.status == "ok":
            detail = "  ".join(
                f"{name}={report._fmt(result.measurements[name])}"
                for name in tb.measure
                if name in result.measurements
            )
        else:
            detail = result.message
        print(f"[{completed:>3}/{len(points)}] {flag} {result.point.corner_id:<26} {detail}")

    # Fail fast on a save list this manifest cannot express, before any point
    # runs -- the alternative is discovering it at the far end of a long grid.
    save_vectors = None
    if args.save_measured_vectors:
        try:
            save_vectors = runner.measured_vectors(tb)
        except runner.UnsupportedSaveList as exc:
            print(f"error: --save-measured-vectors: {exc}", file=sys.stderr)
            return EXIT_ENVIRONMENT

    execution = None
    wall_start = time.monotonic()
    if route == "klt":
        try:
            # klt opens $PDK_ROOT/<variant> by the variant's name; the captured
            # directory's parent leads there only when that directory carries
            # the name (a variant link may point at `<variant>-<rev>`).
            with batch_mod.klt_pdk_root(pdk.path, pdk.variant) as pdk_root:
                if args.submit_only:
                    submission_dir = _submit_through_klt(
                        args, tb, pdk, plan, corner_list, temperatures, supplies,
                        workdir, record_id, started_utc, git, pdk_root=pdk_root, pool=pool,
                        save_vectors=save_vectors,
                    )
                elif decks:
                    results, execution, ngspice, fleet_drifts = _run_decks_through_klt(
                        args, tb, pdk, points,
                        workdir, log_dir, stage_exp, record_id, no_write, progress, pins,
                        pdk_root=pdk_root, pool=pool, save_vectors=save_vectors,
                    )
                else:
                    results, execution, ngspice, fleet_drifts = _run_through_klt(
                        args, tb, pdk, plan, corner_list, temperatures, supplies, points,
                        workdir, log_dir, stage_exp, record_id, no_write, progress, pins,
                        pdk_root=pdk_root, submission=submission, pool=pool,
                        save_vectors=save_vectors,
                    )
        except batch_mod.BatchError as exc:
            print(f"error: {exc}", file=sys.stderr)
            print("nothing was recorded, and no point was run on this host.", file=sys.stderr)
            return EXIT_ENVIRONMENT
        if args.submit_only:
            # Issue #1373: launched, not recorded. The grid is the fleet's now;
            # a later session turns it into the record.
            print()
            print(f"submission: {submission_dir}")
            print(f"collect   : python3 sim/run_corners.py --collect {submission_dir}")
            print(f"work dir  : {workdir}")
            print("status    : SUBMITTED (no record written)")
            return EXIT_OK
        scored = any(r.status in ("ok", "failed") for r in results)
        if fleet_drifts and not scored:
            print("note: no point produced a result, so klt reported no engine/PDK "
                  "identity; the pin check is recorded as drift but did not mask the "
                  "per-point errors above.", file=sys.stderr)
        if fleet_drifts and scored and not args.allow_toolchain_drift:
            print("error: the fleet's toolchain, as klt reported it, does not match the pins.\n"
                  + toolchain_mod.format_drifts(fleet_drifts), file=sys.stderr)
            return EXIT_ENVIRONMENT
        toolchain_summary = toolchain_mod.summary(
            list(drifts) + list(fleet_drifts), pins, allowed=bool(args.allow_toolchain_drift)
        )
    else:
        try:
            results = runner.run_grid(
                tb,
                pdk,
                points,
                workdir,
                jobs=jobs,
                timeout_s=args.timeout,
                on_result=progress,
                log_dir=log_dir,
                num_threads=args.ngspice_threads,
                save_measured_only=args.save_measured_vectors,
                save_vectors=save_vectors,
            )
        except NgspiceMissing as exc:
            print(f"error: {exc}", file=sys.stderr)
            return EXIT_ENVIRONMENT
        except runner.UnsupportedSaveList as exc:
            print(f"error: --save-measured-vectors: {exc}", file=sys.stderr)
            return EXIT_ENVIRONMENT
    # A collected run's wall is both of its sessions -- the submit's launch and
    # this attach -- not the hours the fleet ran unattended in between.
    wall = time.monotonic() - wall_start
    if collecting:
        wall += submission.submit_wall_s

    # Public environment provenance (#1252), collected where the record is
    # built -- the launcher for a batch run, which is the host the lines
    # describe. Its absence costs the record its host id; it never falls
    # back to a hostname, a login or the install path.
    env_provenance, env_provenance_error = report.klt_env_provenance(
        args.klt_cmd, REPO_ROOT, {"pdk": pdk.path}
    )
    if env_provenance_error:
        print(
            f"note: environment provenance not collected ({env_provenance_error}); "
            "the record carries no host id and no PDK location",
            file=sys.stderr,
        )

    record = report.build_record(
        tb=tb,
        pdk=pdk,
        points=points,
        results=results,
        ngspice=ngspice,
        repo_root=REPO_ROOT,
        record_id=record_id,
        started_utc=started_utc,
        wall_seconds=wall,
        claim=args.claim,
        supersedes=args.supersedes,
        subset_reason=args.subset_reason,
        git=git,
        extensions=extensions,
        allow_unswept_axes=allow_unswept_axes,
        toolchain=toolchain_summary,
        execution=execution,
        ngspice_banner=runner.ngspice_banner() if route != "klt" else "",
        installer_tools=installer_tools(),
        env_provenance=env_provenance,
        env_provenance_error=env_provenance_error,
    )

    print()
    print(f"summary ({record['grid']['points_ok']}/{len(points)} points ok, {wall:.1f}s):")
    if record.get("supersedes_withheld"):
        print(
            f"note: --supersedes {record['supersedes_withheld']} was withheld: no point "
            "reached ok, so this record measured nothing and cannot replace a record "
            "that did; it is written as superseding nothing.",
            file=sys.stderr,
        )
    header = f"  {'measurement':<16}{'min':>16}{'max':>16}{'mean':>16}{'spread %':>12}"
    print(header)
    for name, stats in record["summary"].items():
        if not stats.get("n"):
            print(f"  {name:<16}{'no data':>16}")
            continue
        print(
            f"  {name:<16}{report._fmt(stats['min']):>16}"
            f"{report._fmt(stats['max']):>16}"
            f"{report._fmt(stats['mean']):>16}"
            f"{report._fmt(stats['spread_pct']):>12}"
        )

    print()
    print("per-axis sensitivity (weakest .. strongest slice, % spread):")
    print(f"  {'measurement':<16}{'process':>22}{'temperature':>22}{'supply':>22}")
    for name, axes in record["sensitivity"].items():
        cells = []
        for axis in tb_mod.AXES:
            stats = axes.get(axis) or {}
            if stats.get("levels", 0) < 2:
                cells.append("not swept")
            elif stats.get("min_pct") is None:
                cells.append("n/a")
            else:
                cells.append(
                    f"{report._fmt(stats['min_pct'])} .. "
                    f"{report._fmt(stats['max_pct'])}"
                )
        print(f"  {name:<16}" + "".join(f"{c:>22}" for c in cells))

    for failure in record["checks"]["failures"]:
        print("  CHECK FAIL " + report.describe_failure(failure) + f" at {failure['at']}")

    if not no_write:
        snap_dir = stage_exp / report.SNAPSHOT_DIR
        report.write_netlist_snapshot(tb, experiment_dir, record_id, out_dir=snap_dir)
        prefix = f"sim/{tb.experiment}"
        files = [(path, f"{prefix}/{report.SNAPSHOT_DIR}/{path.name}")
                 for path in sorted(snap_dir.glob(f"{record_id}.*spice"))]
        files += store_mod.stage_files(log_dir, f"{prefix}/{report.CORNERS_DIR}/{record_id}")
        staged_count = len(files)
        files, committed_dup = store_mod.drop_committed_duplicates(files, repo_root=REPO_ROOT)
        for name, hit in committed_dup:
            print(f"already committed, not re-stored: {name} == {hit}", file=sys.stderr)
        if not files and staged_count:
            print(
                f"EVIDENCE NOT STORED -- nothing committed: every staged byte of "
                f"record {record_id} is already committed (nothing left to store, "
                f"and a manifest must list at least one object). The staged bytes "
                f"are kept under {stage_exp.relative_to(REPO_ROOT)}/.",
                file=sys.stderr,
            )
            return EXIT_NOT_STORED
        manifest_rel = store_mod.manifest_path(
            REPO_ROOT, tb.experiment, record_id).relative_to(REPO_ROOT).as_posix()
        try:
            manifest = store_mod.store_files(
                files, repo_root=REPO_ROOT, bench=tb.experiment, rid=record_id,
                summary_text=report.render_record(
                    record, tb.experiment, manifest_rel=manifest_rel),
                summary_path=records_dir / f"{record_id}.md",
                dropped=committed_dup)
        except store_mod.StoreError as exc:
            print(
                f"EVIDENCE NOT STORED -- nothing committed (fail closed): {exc}. "
                f"The staged bytes are kept, uncommitted, under "
                f"{stage_exp.relative_to(REPO_ROOT)}/ (record id {record_id}).",
                file=sys.stderr,
            )
            return EXIT_NOT_STORED
        for path, _name in files:
            path.unlink(missing_ok=True)
        shutil.rmtree(log_dir, ignore_errors=True)
        print()
        print(f"record    : {records_dir / (record_id + '.md')}")
        print(f"manifest  : {manifest}  ({len(files)} object(s) stored, not committed)")
    else:
        print()
        reason = "--sabotage-corners" if args.sabotage_corners else "--no-write"
        print(f"evidence  : not recorded ({reason})")
    print(f"work dir  : {workdir}")
    print(f"status    : {record['status'].upper()}")

    if record["status"] == "error":
        return EXIT_SIM_ERROR
    if record["status"] == "fail":
        return EXIT_CHECK_FAILED
    return EXIT_OK


def collect(args: argparse.Namespace) -> int:
    """Collect a ``--submit-only`` submission into an ordinary record (issue #1373).

    The submission is self-describing: the experiment, the flags that shape
    the record and the files ``--attach`` needs all come from it, and
    :func:`run` builds the record under the submitting run's flags. Only
    ``--quiet`` is this invocation's. An ``EXPERIMENT`` given beside
    ``--collect`` must name the same experiment. The bodies, requests and
    attach outputs are read from ``<dir>/klt`` -- the directory as given, not
    one rebuilt from this session's ``WORK_DIR`` -- so a submission collects
    from wherever it is handed over (issue #1376).
    """
    directory = Path(args.collect).resolve()
    try:
        submission = batch_mod.load_submission(directory)
    except batch_mod.BatchError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ENVIRONMENT
    document = directory / batch_mod.SUBMISSION_NAME
    if submission.state != batch_mod.SUBMISSION_SUBMITTED:
        launched = submission.launched_jobs()
        print(
            f"error: {document} is not a complete submission (state {submission.state!r}"
            + (f": {submission.error}" if submission.error else "")
            + "); it cannot be collected -- submit the grid again."
            + (
                " Its earlier requests are left running on the fleet -- cancel each with "
                f"`klt sim --cancel <job-id>`: {', '.join(launched)}."
                if launched else ""
            ),
            file=sys.stderr,
        )
        return EXIT_ENVIRONMENT
    if args.testbench:
        try:
            named = _resolve_tb_path(args.testbench)
        except FileNotFoundError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return EXIT_ENVIRONMENT
        if named.resolve() != Path(submission.testbench_path).resolve():
            print(
                f"error: --collect {args.collect} holds a submission of "
                f"{submission.experiment!r}, not {args.testbench!r}; the submission names "
                "its experiment, so drop EXPERIMENT",
                file=sys.stderr,
            )
            return EXIT_ENVIRONMENT
    # Replay the submitting run's flags. New ones take their defaults, so a
    # harness that gained a flag since the submit still collects.
    replay = argparse.Namespace(
        **{**vars(build_parser().parse_args([])), **submission.args}
    )
    replay.collect, replay.submit_only, replay.quiet = args.collect, False, args.quiet
    if replay.netlist:
        # As absolute as it was when the submit resolved it, whatever this
        # session's working directory is.
        replay.netlist = submission.netlist_path
    return run(replay, submission=submission)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.list:
        return cmd_list()
    if args.check_env:
        return cmd_check_env()
    if args.print_env:
        return cmd_print_env()
    if args.collect and args.submit_only:
        print(
            "error: --collect and --submit-only are alternatives: one launches the "
            "grid, the other records it",
            file=sys.stderr,
        )
        return EXIT_ENVIRONMENT
    if args.collect:
        return collect(args)
    if not args.testbench:
        parser.print_help()
        return EXIT_ENVIRONMENT
    try:
        return run(args)
    except (
        FileNotFoundError,
        ValueError,
        KeyError,
        EvidenceFormatError,
        report.RecordExists,
    ) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ENVIRONMENT
