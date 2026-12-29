"""Export a harness experiment as a ``klt sim`` request, and read the result back.

Why this exists
---------------
``runner.run_grid`` launches ``ngspice -b`` locally, one process per PVT point.
The Loom dispatch workers are shared 8-vCPU hosts that must not run
multi-corner SPICE grids themselves: they export ``KLT_SIM_BACKEND=batch`` so
that ``klt sim`` ships the grid to the Spot batch fleet. Nothing in this
harness used to emit a ``klt sim`` request, so a grid on such a host had
nowhere to go (issues #303, #392).

This module is the missing seam. It turns ``(Testbench, corners, temperatures,
supplies)`` into a ``klt sim`` request plus a generated circuit-body netlist,
and turns the JSON report ``klt sim`` returns back into the same
:class:`~harness.runner.PointResult` list the local runner produces -- so the
append-only evidence record (``report.build_record``) is built by the *same*
code on both paths and its format does not change. What the batch path adds
is an ``environment.execution`` block recording what actually ran the points
(fleet job id, runner ngspice/klt versions, the netlist and model hashes
``klt`` computed); nothing the local record carries is dropped.

Fidelity rules (the record must not get weaker)
-----------------------------------------------
* **No silent partial export.** ``klt sim`` owns the ``.control`` block, so it
  runs exactly one analysis followed by ``.meas`` cards and ``let`` expressions.
  A manifest that needs more (``setseed``/``alterparam``/``linearize``/a
  ``let`` between analyses, a ``temp_c`` .param that must follow the
  temperature axis) is refused with a named reason by
  :func:`check_exportable` -- it is never approximated.
* **A chain of derived measurements stays in one scope.** A ``.meas`` card
  and a control-block ``expr`` cannot read each other's results, so the
  exporter's card-or-expr decision is transitive (:func:`_resolve_measurements`)
  and a chain that would mix the two is refused.
* **Deck transport re-expresses nothing.** A manifest that sets ``klt_decks``
  is not exported as a corner request at all: each PVT point's deck is the
  local runner's own, run verbatim off host with its model files staged
  beside it, and scored by the local runner's own rule once the worker's
  evidence shows that deck ran (:func:`deck_results`).
* **A truncated transient is never ``ok``.** The local runner scans the
  ngspice output for ``Timestep too small`` & co. (issue #341). The batch path
  applies the same :func:`runner.analysis_aborted` scan to the per-corner log
  ``klt`` retrieves, and a corner whose log could not be retrieved is
  ``failed`` rather than trusted.
* **...and neither is one that stopped without announcing it.** An abort line
  is not the only way a transient ends early, and every measurement can parse
  over the truncated part (issue #1291). Each ``tran`` the request runs
  therefore reports its final timepoint. :func:`to_point_results` compares
  this endpoint to the declared stop before scoring the corner ``ok``. Deck
  transport uses the probe in ``runner.compose_deck`` and the same
  :func:`runner.score_output`.
* **Per-point timeouts stay honest.** ``options.timeout_s`` carries
  ``--timeout``; a corner ``klt`` reports with the ``timeout`` diagnostic
  becomes an ``error`` point whose message states the budget. Its log keeps
  the partial transcript the engine had already written (``ngspice -o``
  survives the kill) with ``TIMEOUT after <n>s`` prepended -- the same
  partial-output retention the local runner does; when no log artifact comes
  back, the message and log say ``no transcript retained`` instead of
  leaving a stub that reads as a transcript.
* **A memory-heavy deck can bound the pool that runs it.** A batch job
  without ``options.max_workers`` runs one ``ngspice -b`` per physical core,
  and a deck of a few GB per process is OOM-killed on a 32 GiB instance
  (issue #1445). ``--max-workers`` / ``--mem-per-worker-mb`` ride in every
  request as ``options.max_workers`` / ``options.mem_per_worker_mb``
  (:func:`pool_options`), trading wall time for completeness; unset, the
  request carries neither and klt sizes the pool from the core count.
* **No silent drift between the local deck and a ``klt_sim`` block.** The
  block duplicates ``analyses``/``measure`` in ``klt sim``'s own vocabulary,
  and an edit to either side alone would mint batch numbers the local runner
  would not have produced under the same measurement names. A manifest with
  the block must also carry ``klt_sim_pin`` -- a sha256 over the canonical
  JSON of the pair -- and :func:`check_exportable` refuses on a missing or
  stale pin (issue #948). The pin does not *prove* the two spellings
  equivalent (they may legitimately differ, which is why the block exists);
  it makes an edit loud by forcing a deliberate re-attestation.
* **No local fallback.** :func:`resolve_backend` sends any multi-point grid to
  ``klt sim`` when ``KLT_SIM_BACKEND`` names an off-host backend. A failed
  submit is an error, never a quiet retry on this host's cores.
* **A grid that outlasts one session is still one record.** ``--submit-only``
  launches the per-supply requests (:func:`submit_only`) and exits; a later
  ``--collect`` attaches to the jobs (:func:`collect_set`) and builds the
  record from what the submitting session laid down (:class:`Submission`) --
  its record id, git state, start time and flags, and the netlist and manifest
  digests it exported, which the collection refuses on mismatch. Only a
  finished grid is recorded: a job still running waits, a unit whose result
  was never observed is lost, and either writes no record (issue #1373).
* **The klt client stamps the PDK the harness selected.** klt compares the
  worker's PDK stamp with a client stamp it takes from
  ``$PDK_ROOT/<variant>/SOURCES`` (batch refuses a host path in
  ``models.pdk_root``, so the request cannot carry one), and its own search
  order is not the harness's. Every ``klt sim`` child is therefore started
  with ``PDK_ROOT`` naming a root under which ``<variant>`` is the tree the
  harness captured (:func:`klt_pdk_root`, :func:`klt_child_env`), overriding
  whatever the host inherited; the request itself stays portable.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass, replace
from decimal import Decimal
from pathlib import Path

from . import runner, toolchain as toolchain_mod
from .corners import Corner, PvtPoint
from .pdk import Pdk, discovery_method
from .runner import PointResult
from .testbench import MANIFEST_NAME, Testbench

KLT = "klt"

#: Backends ``klt sim`` runs away from this host.
OFFHOST_BACKENDS = ("batch", "remote")

# Seconds `klt sim` waits (with backoff) for fleet capacity before a submit
# fails with batch_no_capacity / batch_concurrency_cap. The fleet is
# vCPU-budgeted, so a burst of submits is normal; waiting is cheaper than
# failing the step. Never a licence to fall back to a local grid.
CAPACITY_WAIT_S = 600

#: Values of ``--backend`` / the resolved route.
BACKEND_CHOICES = ("auto", "local", "batch", "remote")


def batch_block(
    runner_version_check: str = "enforce",
    max_units_per_job: int | None = None,
    max_concurrent_jobs: int | None = None,
) -> dict | None:
    """The request's ``batch`` block, or ``None`` when every knob is default.

    Only non-default values are written, so a request that asks for nothing
    carries no ``batch`` key at all and klt resolves each setting from the
    fleet config as before.

    ``max_units_per_job`` caps how many corner units one batch job runs. It is
    the knob that keeps a long grid inside the fleet's whole-job ceiling
    (``BATCH_MAX_JOB_SECONDS``, 3600 s by default): klt bounds a job at
    ``timeout_s x units + 120 s``, so a 15-unit per-supply request with a
    generous per-point ``--timeout`` is over the ceiling and the fleet kills it
    mid-grid (``batch_job_timeout``). Splitting also bounds what a Spot
    reclamation costs -- ``klt sim`` does not re-launch a reclaimed job, so an
    interrupted 15-unit job loses 15 points where a 5-unit one loses 5.

    ``max_concurrent_jobs`` bounds how many of those split jobs are in flight
    at once, so a split does not itself exhaust the fleet's instance cap.
    """
    block: dict = {}
    if runner_version_check != "enforce":
        block["runner_version_check"] = runner_version_check
    if max_units_per_job is not None:
        block["max_units_per_job"] = int(max_units_per_job)
    if max_concurrent_jobs is not None:
        block["max_concurrent_jobs"] = int(max_concurrent_jobs)
    return block or None


def pool_options(
    max_workers: int | None = None,
    mem_per_worker_mb: float | None = None,
) -> dict | None:
    """The request's pool bound -- ``options.max_workers``,
    ``options.mem_per_worker_mb`` or both -- or ``None`` when neither is set.

    A batch job without a staged ``max_workers`` runs one ``ngspice -b`` per
    physical core. A deck that peaks near a few GB per ``ngspice -b`` then runs
    eight-wide on a 32 GiB instance and is OOM-killed (issue #1445): the
    ``engine_killed`` units are lost, and whether the grid completes depends on
    which instance type the fleet hands out. ``max_workers`` replaces the
    core-derived width outright, trading wall time for completeness;
    ``mem_per_worker_mb`` declares the per-worker footprint (MiB) and lets the
    host that runs the pool lower the width to what its own memory holds. klt
    forwards both unevaluated, so the job instance applies them to itself, and
    reports what it did: ``environment.remote.requested_max_workers`` (from the
    submitted options) and ``worker_max_workers`` (the width the worker ran).

    Only the knobs that were asked for are written, so a request with neither
    is byte for byte what it was before issue #1445 and klt resolves the width
    from the instance's core count as before. Neither value changes a
    measurement -- they are scheduling knobs, like ``--ngspice-threads``.

    Raises :class:`BatchError` for a ``max_workers`` that is not a positive
    integer or a ``mem_per_worker_mb`` that is not a positive finite number:
    klt refuses both, but only once ``klt sim`` has been invoked.
    """
    pool: dict = {}
    if max_workers is not None:
        if isinstance(max_workers, bool) or not isinstance(max_workers, int) or max_workers < 1:
            raise BatchError(
                f"options.max_workers must be a positive integer, got {max_workers!r}"
            )
        pool["max_workers"] = max_workers
    if mem_per_worker_mb is not None:
        if (
            isinstance(mem_per_worker_mb, bool)
            or not isinstance(mem_per_worker_mb, (int, float))
            or not math.isfinite(mem_per_worker_mb)
            or mem_per_worker_mb <= 0
        ):
            raise BatchError(
                "options.mem_per_worker_mb must be a positive number, got "
                f"{mem_per_worker_mb!r}"
            )
        pool["mem_per_worker_mb"] = mem_per_worker_mb
    return pool or None

#: The first klt release whose batch client stages ``options.max_workers`` into
#: the job (klayout-tools#8348, ``d04612718``). An older client drops it and the
#: job runs one ``ngspice -b`` per physical core, with no diagnostic.
POOL_BOUND_MIN_KLT = (0, 10, 0)


#: klt's own ``--version`` line. A wrapper may print other versions around it
#: (an interpreter's, say), so no other dotted number counts.
KLT_VERSION_LINE = re.compile(r"^klt (\d+)\.(\d+)\.(\d+)\S*$", re.MULTILINE)


def client_version_text(argv: list[str]) -> str:
    """What ``klt --version`` printed, or ``""`` when it could not be run."""
    try:
        proc = subprocess.run([*argv, "--version"], capture_output=True, text=True)
    except OSError:
        return ""
    return (proc.stdout or "").strip() if proc.returncode == 0 else ""


def check_pool_support(backend: str, klt_cmd: str = KLT) -> None:
    """Refuse a fresh submission whose pool bound would be silently lost.

    Call only for a run that asks for a bound (:func:`pool_options`). Raises
    :class:`BatchError` for any backend but ``batch`` -- the local runner sizes
    its pool from ``--jobs``, and klt's ``remote`` launcher replaces
    ``options.max_workers`` with its own wave capacity, or removes it -- and for
    a client older than :data:`POOL_BOUND_MIN_KLT`, or one whose ``--version``
    does not hold exactly one ``klt X.Y.Z`` line.
    """
    if backend != "batch":
        raise BatchError(
            f"--max-workers / --mem-per-worker-mb need the batch backend, not {backend!r}: "
            "no other route keeps the requested worker limit. Pass --backend batch, "
            "or drop the flags."
        )
    said = client_version_text(klt_available(klt_cmd))
    found = KLT_VERSION_LINE.findall(said)
    if len(found) == 1 and tuple(map(int, found[0])) >= POOL_BOUND_MIN_KLT:
        return
    want = ".".join(map(str, POOL_BOUND_MIN_KLT))
    raise BatchError(
        f"--max-workers / --mem-per-worker-mb need a klt client >= {want}, which older "
        f"batch clients silently ignore; `{klt_cmd} --version` said {said!r}. Pass "
        f"--klt-cmd 'uvx --from klayout-tools=={want} klt' (or any newer release), or "
        "drop the flags."
    )


#: The supply ``.param`` the generated netlist body defines -- the same name
#: ``compose_deck`` uses. It is a ``.param``, not a source, so ``klt sim``'s
#: ``corners.supply_v`` axis (an ngspice ``alter`` on a source) cannot move it:
#: the supply axis is exported as one request per supply value instead, each
#: body binding ``.param vdd_val=<V>`` (issue #505, see :func:`build_supply_set`).
SUPPLY_PARAM = "vdd_val"

#: The model library the corner ``.lib`` sections are read from, relative to
#: the PDK variant directory (``Pdk.model_lib``).
MODEL_LIB_REL = "libs.tech/ngspice/sm141064.ngspice"

_ANALYSIS_KINDS = ("op", "dc", "ac", "tran")
_MEAS_TYPES = ("tran", "ac", "dc")
_TEMP_C_RE = re.compile(r"\btemp_c\b", re.IGNORECASE)
_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_NUMBER_RE = re.compile(r"(?<![A-Za-z_0-9.])\d+\.?\d*(?:[eE][-+]?\d+)?|(?<![A-Za-z_0-9])\.\d+(?:[eE][-+]?\d+)?")
_IDENT_RE = re.compile(r"[A-Za-z_]\w*")
#: Functions ngspice's ``.meas ... param='...'`` expression evaluator knows and
#: the manifests use. Anything else makes a measurement an ``expr`` one.
_PARAM_FUNCS = frozenset({"abs", "max", "min", "sqrt", "ln", "log", "exp", "pow"})
_PARAM_CHARS_RE = re.compile(r"^[\s0-9A-Za-z_.+\-*/(),]*$")
# Match a vector read as a whole so a scalar substitution cannot rename its
# node, source or device (including hierarchical device names).
_VECTOR_READ_RE = re.compile(r"\b[vig]\s*\([^()]*\)|@[\w.]+\[[^\]]*\]", re.IGNORECASE)
_EXPR_NAME_RE = re.compile(_VECTOR_READ_RE.pattern + r"|\b[A-Za-z_]\w*\b", re.IGNORECASE)


def _replace_scalar_names(expr: str, names: dict[str, str]) -> str:
    return _EXPR_NAME_RE.sub(lambda m: names.get(m[0].lower(), m[0]), expr)


def param_expressible(expr: str, meas_names: set[str]) -> bool:
    """Can ``expr`` be a ``.meas <type> NAME param='expr'`` card?

    True when it only combines earlier ``.meas`` results with numbers,
    arithmetic and a few scalar functions. Such a measurement is carried as a
    plain ``spice`` card, which every ``klt`` version -- including an older
    fleet runner that predates ``measurements[].expr`` -- can run. Anything
    that touches a vector (``v(out)``, ``i(vsrc)``) or an operating point needs
    ``expr`` and a runner that has it.
    """
    if "'" in expr or not _PARAM_CHARS_RE.match(expr) or _VECTOR_READ_RE.search(expr):
        return False
    stripped = _NUMBER_RE.sub("0", expr)
    idents = {i.lower() for i in _IDENT_RE.findall(stripped)}
    # a function name must be followed by '(' ; a bare identifier must be a meas name
    for ident in idents:
        if ident in meas_names:
            continue
        if ident in _PARAM_FUNCS and re.search(rf"\b{ident}\s*\(", stripped, re.IGNORECASE):
            continue
        return False
    return True


def _scalar_refs(expr: str) -> set[str]:
    """Lower-case names ``expr`` reads as scalars: every identifier that is
    neither a number nor an allowed function, with ``v(...)`` / ``i(...)`` /
    ``@dev[param]`` reads removed first so a node or source sharing a
    measurement's name is not mistaken for it."""
    vectors_removed = _VECTOR_READ_RE.sub(" ", expr)
    idents = _IDENT_RE.findall(_NUMBER_RE.sub("0", vectors_removed))
    return {i.lower() for i in idents} - _PARAM_FUNCS


class BatchError(RuntimeError):
    """The grid could not be exported, submitted, or read back."""


class NotExportable(BatchError):
    """The manifest uses something ``klt sim`` cannot express faithfully."""


# --------------------------------------------------------------------------
# Backend selection
# --------------------------------------------------------------------------


def resolve_backend(
    requested: str, n_points: int, environ=None, allow_local_grid: bool = False
) -> str:
    """Decide ``"local"`` (this harness's ngspice runner) or ``"klt"``.

    * ``--backend batch|remote`` -> ``klt`` with that backend, explicitly.
    * ``--backend local`` -> the local runner, explicitly -- but a multi-point
      grid is refused while ``KLT_SIM_BACKEND`` marks a dispatch host, unless
      ``allow_local_grid`` (``--allow-local-grid``) is given.
    * ``--backend auto`` (default) -> follow ``KLT_SIM_BACKEND``: when it names
      an off-host backend and the grid has more than one point, hand the grid
      to ``klt`` with that backend passed explicitly (see
      :func:`klt_backend_name`). Otherwise local, which is what every
      pre-existing invocation did.
    """
    environ = os.environ if environ is None else environ
    if requested not in BACKEND_CHOICES:
        raise BatchError(f"unknown backend {requested!r}; choose from {BACKEND_CHOICES}")
    host = (environ.get("KLT_SIM_BACKEND") or "").strip()
    if requested == "local":
        if host in OFFHOST_BACKENDS and n_points > 1 and not allow_local_grid:
            raise BatchError(
                f"refusing to run a {n_points}-point grid locally: KLT_SIM_BACKEND={host} "
                "marks this as a dispatch host that must not run multi-corner ngspice "
                "grids. Drop --backend local so the grid goes through `klt sim`, or pass "
                "--allow-local-grid if this host really is a simulation box."
            )
        return "local"
    if requested in OFFHOST_BACKENDS:
        return "klt"
    if host in OFFHOST_BACKENDS and n_points > 1:
        return "klt"
    return "local"


def klt_backend_name(requested: str, environ=None) -> str:
    """The off-host backend to pass ``klt sim`` explicitly -- always, never implicit.

    ``--backend batch|remote`` -> that. ``auto`` -> the ``$KLT_SIM_BACKEND``
    value. The flag is passed explicitly because klt releases that predate
    ``$KLT_SIM_BACKEND`` (0.5.x, e.g. a ``--klt-cmd`` pinned to match the
    fleet runner) ignore the variable and would run the grid *locally*; an
    explicit ``--backend batch`` is understood by every release that has the
    batch backend and fails loudly on one that does not.
    """
    environ = os.environ if environ is None else environ
    if requested in OFFHOST_BACKENDS:
        return requested
    host = (environ.get("KLT_SIM_BACKEND") or "").strip()
    return host if host in OFFHOST_BACKENDS else ""


def klt_backend_flag(requested: str) -> list[str]:
    """The ``--backend`` argv for ``klt sim`` (empty == let klt/$KLT_SIM_BACKEND decide)."""
    return ["--backend", requested] if requested in OFFHOST_BACKENDS else []


# --------------------------------------------------------------------------
# Manifest -> klt request
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class AnalysisPlan:
    """What one grid asks ``klt sim`` to run, checked once by :func:`check_exportable`.

    For a scalar analysis the measurement entries and the names their values
    are read back by are resolved together, once, and every supply request
    (:func:`build_request`) and the readback (:func:`to_point_results`) use
    that one resolution -- so a request cannot emit under names the scoring
    was not mapped to (issue #1447). A ``klt_sim`` block is carried as
    written (:func:`_steps_plan`).
    """

    kind: str
    args: str
    #: The request's ``measurements`` for a scalar analysis, in execution
    #: order: the manifest's ``.meas`` cards, then one ``spice`` card or
    #: ``expr`` entry per ``measure`` map entry it emits. The resolver's
    #: (:func:`_resolve_measurements`) first output, kept beside its second.
    #: Unused when ``steps`` is set.
    measurements: tuple[dict, ...]
    #: harness measurement name -> klt measurement name that carries its value.
    value_names: dict
    #: Set when the manifest carries a ``klt_sim`` block: the request's
    #: ``analysis_steps`` and derived ``measurements`` -- the manifest's block
    #: with a stop-time probe added to every ``tran`` step. ``kind`` is
    #: then ``"steps"`` and ``args`` / ``measurements`` are unused.
    steps: dict | None = None
    #: A bare ``linearize`` line after a ``tran`` analysis -> klt's
    #: ``analysis.linearize`` (klayout-tools#4014).
    linearize: bool = False
    #: One ``(stop, name)`` per ``tran`` the request runs, in order: the
    #: stop it declares (:class:`runner.TransientStop`), and the name ``klt
    #: sim`` reports its probe's verdict under -- the probe's own name for a
    #: scalar analysis, ``<step>.<probe>`` inside ``analysis_steps``.
    stops: tuple[tuple[runner.TransientStop, str], ...] = ()


_LET_RE = re.compile(r"^let\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+)$", re.IGNORECASE)


def _inline_vector_lets(lets: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Drop vector-valued ``let``s (RHS reads bare ``time``), inlining them later."""
    vectors: dict[str, str] = {}
    out: list[tuple[str, str]] = []
    for name, expr in lets:
        is_vector = "time" in _scalar_refs(expr)
        expr = _replace_scalar_names(expr, vectors)
        if is_vector:
            vectors[name.lower()] = f"({expr})"
        else:
            out.append((name, expr))
    return out


def klt_sim_pin_digest(tb: Testbench) -> str:
    """The ``klt_sim_pin`` value attesting this manifest's local/batch pair.

    sha256 over the canonical JSON (``sort_keys``, compact separators) of
    ``{"analyses": ..., "measure": ..., "klt_sim": ...}`` -- the reviewed
    pair as one unit, so an edit to *either* side alone changes the digest.
    Canonical form means a JSON key-order or whitespace-only edit to the file
    does not.
    """
    material = json.dumps(
        {"analyses": list(tb.analyses), "measure": tb.measure, "klt_sim": tb.klt_sim},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _check_klt_sim_pin(tb: Testbench) -> None:
    """Refuse unless the manifest's ``klt_sim_pin`` attests the current pair.

    The pin does not prove the local ``analyses``/``measure`` cards and the
    ``klt_sim`` block equivalent -- they may legitimately differ in spelling,
    which is why the block exists -- it only proves the pair on disk is the
    pair that was last reviewed together. A missing or stale pin is refused
    rather than warned about: a batch run past a stale pin would mint
    append-only evidence under the same measurement names the local runner
    prints, with different numbers (issue #948).
    """
    expected = klt_sim_pin_digest(tb)
    manifest = tb.directory / MANIFEST_NAME
    if tb.klt_sim_pin is None:
        raise NotExportable(
            f"{manifest}: carries a 'klt_sim' block but no 'klt_sim_pin'. Re-verify "
            "that the local analyses/measure cards and the klt_sim spellings still "
            f"agree, then add \"klt_sim_pin\": \"{expected}\" to the manifest"
        )
    if tb.klt_sim_pin != expected:
        raise NotExportable(
            f"{manifest}: 'klt_sim_pin' is stale -- analyses, measure or klt_sim "
            "changed since the pin was taken. Re-verify the local and klt_sim "
            f"spellings agree, then update the pin to \"{expected}\" (manifest "
            f"says {tb.klt_sim_pin!r})"
        )


def check_exportable(tb: Testbench) -> AnalysisPlan:
    """Map ``tb.analyses`` / ``tb.measure`` onto a ``klt sim`` analysis, or refuse.

    Raises :class:`NotExportable` naming the first thing that cannot be
    expressed. The refusal is the feature: a thinner export would put numbers
    in an evidence record that the local runner would not have produced.
    A manifest with a ``klt_sim`` block must carry a current ``klt_sim_pin``
    (:func:`_check_klt_sim_pin`) -- the block bypasses the derivation below,
    so the pin is what makes an edit to either side of the pair loud.

    Both of the resolver's outputs stay on the plan -- the entries a request
    emits and the names their values are read back by -- so a grid resolves
    its measurements once here, and :func:`build_request` copies that result
    for each supply instead of resolving the same manifest again (issue #1447).
    """
    if tb.klt_sim is not None:
        _check_klt_sim_pin(tb)
        return _steps_plan(tb)
    lines = tb.analysis_lines
    if not lines:
        raise NotExportable("manifest has no analysis")
    first = lines[0].split()
    if not first or first[0].lower() not in _ANALYSIS_KINDS:
        raise NotExportable(
            f"first analysis line {lines[0]!r} is not one of "
            f"{', '.join(_ANALYSIS_KINDS)}; klt sim runs a single analysis per corner"
        )
    kind = first[0].lower()
    args = " ".join(first[1:])

    cards: list[tuple[str, str]] = []
    lets: list[tuple[str, str]] = []
    linearize = False
    for line in lines[1:]:
        tokens = line.split()
        head = tokens[0].lower() if tokens else ""
        if head == "linearize" and len(tokens) == 1 and kind == "tran" and not lets:
            linearize = True
            continue
        let_match = _LET_RE.match(line.strip())
        if let_match:
            lets.append((let_match.group(1), let_match.group(2).strip()))
            continue
        if head != "meas" or len(tokens) < 4 or tokens[1].lower() not in _MEAS_TYPES:
            raise NotExportable(
                f"analysis line {line!r} is not a 'meas <tran|ac|dc> <name> ...' line; "
                f"klt sim cannot reproduce a '{head}' control step (single analysis, "
                "then .meas cards and expressions)"
            )
        name = tokens[2]
        if not _NAME_RE.match(name):
            raise NotExportable(f"meas name {name!r} is not a plain identifier")
        cards.append((name, "." + line.strip()))
    lets = _inline_vector_lets(lets)
    meas_names = [n.lower() for n, _ in cards] + [n.lower() for n, _ in lets]
    if len(set(meas_names)) != len(meas_names):
        raise NotExportable("duplicate meas names; klt sim would read back an ambiguous value")

    measurements, value_names = _resolve_measurements(kind, tuple(cards), tuple(lets), tb.measure)
    _refuse_probe_clash(meas_names + list(tb.measure), tb)
    return AnalysisPlan(
        kind, args, tuple(measurements), value_names, linearize=linearize,
        stops=tuple((stop, stop.probe) for stop in runner.transient_stops(lines[:1])),
    )


def _refuse_probe_clash(names, tb: Testbench, aliases=()) -> None:
    """Refuse a manifest measurement spelled like a stop-time probe.

    On this path the probe is a ``klt sim`` measurement read back *by name*
    (:func:`to_point_results`), so a manifest measurement of the same name --
    or a step-qualified ``<step>.h_end_<n>`` -- would hand the harness that
    measurement's value as the verdict on whether the transient finished.
    Refused here, before anything is submitted, rather than read back as a
    confident wrong answer after the fleet has run (issue #1291).
    """
    clash = sorted({name for name in names if runner.is_stop_probe(name) or name.lower() in aliases})
    if clash:
        raise NotExportable(
            f"{tb.directory / MANIFEST_NAME}: measurement name {clash[0]!r} is reserved "
            "for the harness's stop-time probe (h_end_<n>, runner.py); rename the measurement"
        )


def _is_tran_step(step) -> bool:
    analysis = step.get("analysis") if isinstance(step, dict) else None
    return isinstance(analysis, dict) and str(analysis.get("kind", "")).lower() == "tran"


def _step_result_names(step: str, measurement: str) -> tuple[str, str, str]:
    """Canonical klt name followed by the flattened and unqualified spellings."""
    return f"{step}.{measurement}", f"{step}__{measurement}", measurement


def _steps_plan(tb: Testbench) -> AnalysisPlan:
    """The plan for a manifest that states its own ``klt_sim`` analysis steps.

    Every harness measurement must be a named derived measurement of the
    request, so the report is read back by the same names the local runner
    prints -- a measurement the request does not produce is refused here, not
    discovered missing after the grid has run.

    Each transient step captures its own solver endpoint in the request's
    copy of the block. The manifest's own block
    -- and the ``klt_sim_pin`` attesting it -- is not touched: the probe is
    the harness's, not a re-spelling of anything the manifest says.
    """
    derived = {m.get("name", "").lower() for m in tb.klt_sim["measurements"]}
    missing = sorted(n for n in tb.measure if n.lower() not in derived)
    if missing:
        raise NotExportable(
            f"klt_sim.measurements does not produce {', '.join(missing)}; every "
            "measure entry must be a derived measurement of the same name"
        )
    # A deep copy: the manifest's own block (and the pin attesting it) is not touched.
    steps = json.loads(json.dumps(tb.klt_sim["analysis_steps"]))
    tran_steps = [step for step in steps if _is_tran_step(step)]
    for step in tran_steps:
        if not (isinstance(step.get("name"), str) and step["name"]):
            raise NotExportable(
                "klt_sim.analysis_steps: a tran step must carry a name -- the harness "
                "reads its stop-time probe back as <step name>.h_end_<n>"
            )
        if not isinstance(step.get("measurements", []), list):
            raise NotExportable(
                "klt_sim.analysis_steps: a tran step's 'measurements' must be a list -- "
                f"the harness appends its stop-time probe to it (step {step.get('name')!r})"
            )
    declared = runner.transient_stops(
        f"tran {step['analysis'].get('args') or ''}" for step in tran_steps
    )
    # Check every spelling a report could give a manifest measurement before
    # inserting our own probes. Step names and measurements are case-insensitive.
    names = set(derived)
    for step in steps:
        if not isinstance(step, dict):
            continue
        for measurement in step.get("measurements") or []:
            if isinstance(measurement, dict) and isinstance(measurement.get("name"), str):
                names.update(_step_result_names(step.get("name", ""), measurement["name"]))

    reserved = set()
    stops: list[tuple[runner.TransientStop, str]] = []
    for step, stop in zip(tran_steps, declared):
        reserved.update(_step_result_names(step["name"].lower(), stop.probe))
        if stop.tstop is not None:
            step.setdefault("measurements", []).insert(0, {
                "name": stop.probe, "expr": runner.final_time_expr(),
            })
        stops.append((stop, f"{step['name']}.{stop.probe}"))
    _refuse_probe_clash(names, tb, reserved)
    return AnalysisPlan(
        "steps", "", (), {name: name for name in tb.measure},
        steps={"analysis_steps": steps, "measurements": tb.klt_sim["measurements"]},
        stops=tuple(stops),
    )


def _fragment_text(tb: Testbench) -> str:
    text = tb.netlist.read_text()
    if _TEMP_C_RE.search(re.sub(r"(?m)^\s*\*.*$", "", text)):
        raise NotExportable(
            f"{tb.netlist.name} reads the 'temp_c' .param, which the harness rebinds per "
            "point; klt sim's temperature axis sets .temp only, so the exported grid "
            "would silently hold temp_c at one value"
        )
    return text


def build_body(
    tb: Testbench,
    pdk: Pdk,
    save_vectors: list[str] | None = None,
    supply_v: float | None = None,
) -> str:
    """The circuit-body netlist ``klt sim`` ``.include``s for every corner of one request.

    Everything ``compose_deck`` puts above ``.control`` except what the klt
    request carries itself (corner ``.lib`` cards, ``.temp``, the analysis and
    the measurements). ``vdd_val`` is bound here, at parse time, to
    ``supply_v`` (default: the nominal supply) -- exactly as ``compose_deck``
    binds it per point -- so every quantity the testbench derives from it
    (rails, clock pulse amplitudes, ``.param`` references, XSPICE bridge
    thresholds, ``.meas`` expressions) follows the supply. One body per supply
    value; see :func:`build_supply_set`.
    """
    fragment = _fragment_text(tb)
    supply = tb.nominal_supply_v if supply_v is None else float(supply_v)
    lines = [
        f"* {tb.name} -- circuit body GENERATED by sim/harness/batch.py for klt sim,",
        "* do not edit. Same parameters/aliases compose_deck() emits; klt sim adds",
        "* the corner .lib cards, .temp, the analysis and the measurements.",
        "",
        "* ---- PVT parameters (one klt request per vdd_val; issue #505) -------",
        f".param vdd_nom={tb.nominal_supply_v!r}",
        f".param {SUPPLY_PARAM}={supply!r}",
    ]
    for key, value in tb.params.items():
        lines.append(f".param {key}={value}")
    lines += [
        "",
        "* ---- gf180mcu global switch params (design.ngspice) ----------------",
        f'.include "{pdk.design_include}"',
        "",
        *runner.mim_wrapper_subckts(pdk),
        "",
    ]
    for option in tb.options:
        lines.append(f".options {option}")
    if save_vectors:
        lines.append(".save " + " ".join(save_vectors))
    lines += ["", "* ---- testbench fragment ---------------------------------------------", fragment]
    if not fragment.endswith("\n"):
        lines.append("")
    return "\n".join(lines)


def corner_bundle(corner: Corner) -> dict:
    return {"name": corner.name, "sections": list(corner.sections)}


def _refuse_file_scope_read(name: str, expr: str, file_scope: set[str]) -> None:
    """Refuse a control-block ``expr`` that names a file-scope ``.meas`` result.

    klt sim evaluates a ``spice`` card at file scope, where ngspice prints its
    scalar but creates no control-block vector, so an ``expr`` over it returns
    no value at every point ("expr cannot read .meas results"). That is a
    certain fleet round trip for zero results, so it is refused here, naming
    both ends of the mixed-scope chain.
    """
    reads = sorted(_scalar_refs(expr) & file_scope)
    if reads:
        raise NotExportable(
            f"measurement {name!r} is an expression over "
            f"{', '.join(repr(r) for r in reads)}, which klt sim evaluates as a "
            "file-scope .meas card; a control-block expression cannot read a "
            ".meas result, so it would produce no value at every point. Keep "
            "each chain of derived measurements in one scope."
        )


@dataclass(frozen=True)
class _Binding:
    """Where a scalar name visible at a point in ``.control`` lives in ``klt sim``."""

    klt_name: str
    scope: str  # "file" (.meas card) or "expr" (.control let)


def _resolve_measurements(
    kind: str,
    meas_cards: tuple[tuple[str, str], ...],
    lets: tuple[tuple[str, str], ...],
    measure: dict[str, str],
) -> tuple[list[dict], dict[str, str]]:
    """Resolve ``analyses`` and ``measure`` in execution order.

    ``runner.compose_deck`` runs ``tb.analyses`` and then ``let m_<name> = expr``
    in manifest order, printing ``m_<name>`` at the end. At each manifest step a
    reference therefore sees both the value and the file-vs-control scope of
    whichever binding currently owns that name -- an analysis ``.meas``/``let``
    until ``let m_<name>`` reassigns it, and that sibling thereafter.

    File scope grows transitively across manifest entries that combine only
    file-scope bindings (klayout-tools#7659), and shrinks for a name when a
    control-scope ``let m_<name>`` shadows an earlier file-scope binding. Bare
    aliases bind directly to the visible target without emitting a duplicate
    measurement, and ``value_names`` records that target for :func:`to_point_results`.
    """
    measurements = [{"name": name, "spice": card} for name, card in meas_cards]
    bindings = {name.lower(): _Binding(name, "file") for name, _ in meas_cards}
    emitted_names = {name.lower() for name, _ in meas_cards}

    # Analysis ``let``s execute before ``let m_<name>`` aliases exist. A ``let``
    # that only combines file-scope results becomes a ``.meas ... param`` card;
    # otherwise it stays a control-block ``expr``.
    for name, expr in lets:
        file_scope = {k for k, b in bindings.items() if b.scope == "file"}
        if kind in _MEAS_TYPES and param_expressible(expr, file_scope):
            measurements.append({"name": name, "spice": f".meas {kind} {name} param='{expr}'"})
            bindings[name.lower()] = _Binding(name, "file")
        else:
            _refuse_file_scope_read(name, expr, file_scope)
            measurements.append({"name": name, "expr": expr})
            bindings[name.lower()] = _Binding(name, "expr")
        emitted_names.add(name.lower())

    order = list(measure)
    seen_measure_names: set[str] = set()
    for measure_name, expr in measure.items():
        if not _NAME_RE.match(measure_name):
            raise NotExportable(
                f"measurement name {measure_name!r} is not an identifier klt sim can "
                "emit as a vector name"
            )
        if measure_name.lower() in seen_measure_names:
            raise NotExportable(
                f"duplicate measurement name {measure_name!r} (ngspice is case-insensitive)"
            )
        seen_measure_names.add(measure_name.lower())
        if "\n" in expr:
            raise NotExportable(f"measurement {measure_name!r}: expression spans lines")

    value_names: dict[str, str] = {}
    cards: list[dict] = []
    exprs: list[dict] = []
    emitted_expr_names: set[str] = set()

    for i, (name, expr) in enumerate(measure.items()):
        hidden = {f"m_{n.lower()}" for n in order[i:]}
        refs = _scalar_refs(expr)
        unbound = (refs & hidden) - bindings.keys()
        if unbound:
            raise NotExportable(
                f"measurement {name!r} reads {', '.join(repr(r) for r in sorted(unbound))}, "
                "which is declared at or after it in the manifest; the local runner "
                "evaluates measurements in manifest order, so that name is unavailable "
                "there. Declare the dependency first."
            )

        stripped = expr.strip()
        bare = stripped.lower() if _NAME_RE.match(stripped) else ""
        if bare and bare in bindings:
            target = bindings[bare]
            value_names[name] = target.klt_name
            bindings[f"m_{name.lower()}"] = target
            continue

        if name.lower() in emitted_names:
            raise NotExportable(
                f"measurement {name!r} has the same name as a .meas card but "
                "a different expression"
            )

        file_scope = {k for k, b in bindings.items() if b.scope == "file"}
        rewritten = _replace_scalar_names(
            expr, {k: b.klt_name for k, b in bindings.items() if k != b.klt_name.lower()}
        )
        if kind in _MEAS_TYPES and param_expressible(expr, file_scope):
            cards.append({
                "name": name,
                "spice": f".meas {kind} {name} param='{rewritten}'",
            })
            scope = "file"
        else:
            _refuse_file_scope_read(name, expr, file_scope)
            clobbered = sorted((refs - bindings.keys()) & emitted_expr_names)
            if clobbered:
                raise NotExportable(
                    f"measurement {name!r} reads {', '.join(repr(r) for r in clobbered)}, "
                    "which an earlier control-expression measurement of the same name "
                    "overwrites in klt sim's .control block"
                )
            exprs.append({"name": name, "expr": rewritten})
            emitted_expr_names.add(name.lower())
            scope = "expr"

        emitted_names.add(name.lower())
        value_names[name] = name
        bindings[f"m_{name.lower()}"] = _Binding(name, scope)

    return measurements + cards + exprs, value_names


def build_request(
    tb: Testbench,
    pdk: Pdk,
    plan: AnalysisPlan,
    corner_list: list[Corner],
    temperatures: list[float],
    netlist_name: str,
    timeout_s: int,
    num_threads: int = 0,
    save_measured: bool = False,
    batch: dict | None = None,
    pool: dict | None = None,
) -> dict:
    """The ``klt sim`` request document for one supply value of this grid.

    ``corners`` is the process x temperature factorial the local runner would
    build at that supply. There is deliberately **no** ``corners.supply_v``
    key: the supply is the ``vdd_val`` ``.param`` baked into ``netlist_name``
    (see :func:`build_body`), and klt's ``supply_v`` axis can only ``alter`` a
    source -- re-keying it onto the DC rails would leave the clocks, references
    and thresholds at nominal (issue #505). klt's expansion order is
    irrelevant: results are matched back to points by value, see
    :func:`point_key`.

    ``pool`` (:func:`pool_options`) is the worker-pool bound the job runs its
    units under, merged into ``options`` after the keys the harness always
    sets; ``None`` adds nothing.

    ``tb`` is not read: the plan (:func:`check_exportable`) already carries
    everything the request takes from the manifest, resolved once per grid,
    and the parameter stays so a plan and its testbench are passed together
    as before. Each scalar request gets its own copy of the plan's entries --
    the supplies of one set (:func:`build_supply_set`) share the plan, and an
    edit to one request's list or entries must not reach its siblings.
    """
    measurements: list[dict] = []
    if plan.steps is None:
        measurements = [dict(entry) for entry in plan.measurements]
        # klt evaluates expressions after linearize, which creates a resampled
        # plot. A scalar request makes exactly one solve, so tran1 still holds
        # its original timesteps. Capture the endpoint before any manifest let.
        scale = "tran1.time" if plan.linearize else "time"
        for stop, _ in plan.stops:
            if stop.tstop is not None:
                measurements.insert(0, {"name": stop.probe, "expr": runner.final_time_expr(scale)})
    options: dict = {
        "timeout_s": timeout_s,
        # Per-corner deck + ngspice log come back through klt: they are the raw
        # evidence (corners/<record-id>/<corner-id>.log) and the abort scan.
        "keep_artifacts": True,
    }
    init = ["set numdgt=10"]
    if num_threads:
        init.append(f"set num_threads={num_threads}")
    options["ngspice_init"] = init
    if save_measured:
        options["save_mode"] = "netlist"
    if pool:
        options.update(pool)
    request: dict = {
        "netlist": netlist_name,
        "engine": "ngspice",
        "models": {"pdk": pdk.variant, "lib": MODEL_LIB_REL},
        "corners": {
            "process": [corner_bundle(c) for c in corner_list],
            "temperature_c": [float(t) for t in temperatures],
        },
        "options": options,
    }
    if plan.steps is not None:
        request["analysis_steps"] = plan.steps["analysis_steps"]
        request["measurements"] = plan.steps["measurements"]
    else:
        request["analysis"] = {"kind": plan.kind, "args": plan.args}
        if plan.linearize:
            request["analysis"]["linearize"] = True
        request["measurements"] = measurements
    if batch:
        request["batch"] = dict(batch)
    return request


def point_key(process: str, temp_c: float, vdd: float) -> tuple:
    return (process, round(float(temp_c), 6), round(float(vdd), 6))


def supply_stem(index: int, supply_v: float) -> str:
    """File stem of one supply's request/body, e.g. ``vdd0-2p97v``.

    Unique per set (the index), readable (the value), and free of ``.`` so
    ``klt sim --batch-set`` -- which names each request's output directory by
    its file stem -- gives every supply its own directory.
    """
    value = f"{float(supply_v):.6g}".replace(".", "p").replace("-", "m")
    return f"vdd{index}-{value}v"


@dataclass(frozen=True)
class SupplyRequest:
    """One member of the per-supply request set: the body and request for ``supply_v``."""

    supply_v: float
    stem: str
    body: str
    request: dict

    @property
    def body_name(self) -> str:
        return f"{self.stem}.spice"

    @property
    def request_name(self) -> str:
        return f"{self.stem}.json"


def unique_supplies(supplies: list[float]) -> list[float]:
    """``supplies`` in order with repeats (after :func:`point_key` rounding) dropped."""
    seen: set[float] = set()
    out: list[float] = []
    for value in supplies:
        key = round(float(value), 6)
        if key not in seen:
            seen.add(key)
            out.append(float(value))
    return out


def build_supply_set(
    tb: Testbench,
    pdk: Pdk,
    plan: AnalysisPlan,
    corner_list: list[Corner],
    temperatures: list[float],
    supplies: list[float],
    timeout_s: int,
    num_threads: int = 0,
    save_vectors: list[str] | None = None,
    batch: dict | None = None,
    pool: dict | None = None,
) -> list[SupplyRequest]:
    """The grid as one ``klt sim`` request per supply value (issue #505).

    Each member's body binds ``.param vdd_val=<V>`` and its request sweeps
    process x temperature with no ``corners.supply_v`` key. Together they
    cover the same process x supply x temperature factorial the local runner
    builds. Submitted together with ``klt sim --batch-set`` (:func:`submit_set`).
    """
    members: list[SupplyRequest] = []
    for index, supply in enumerate(unique_supplies(supplies)):
        stem = supply_stem(index, supply)
        members.append(SupplyRequest(
            supply_v=supply,
            stem=stem,
            body=build_body(tb, pdk, save_vectors=save_vectors, supply_v=supply),
            request=build_request(
                tb, pdk, plan, corner_list, temperatures,
                netlist_name=f"{stem}.spice",
                timeout_s=timeout_s,
                num_threads=num_threads,
                save_measured=bool(save_vectors),
                batch=batch,
                pool=pool,
            ),
        ))
    return members


# --------------------------------------------------------------------------
# Submit
# --------------------------------------------------------------------------


def klt_available(klt_cmd: str = KLT) -> list[str]:
    """The ``klt`` argv prefix (``--klt-cmd`` may be e.g. ``uvx --from ... klt``)."""
    argv = shlex.split(klt_cmd)
    if not argv or not shutil.which(argv[0]):
        raise BatchError(
            f"{klt_cmd!r} not found on PATH; the batch path needs `klt sim` "
            "(klayout-tools, see docs/environment-setup.md)."
        )
    return argv


#: The variable klt reads for the install root it stamps ``models.pdk`` from.
PDK_ROOT_VAR = "PDK_ROOT"


def klt_child_env(pdk_root: Path | None, environ=None) -> dict[str, str] | None:
    """The environment a ``klt sim`` child is started with, or ``None`` to
    inherit the parent's unchanged.

    ``pdk_root`` is the root :func:`klt_pdk_root` yields for the install the
    harness selected -- a directory in which ``<variant>`` is the captured
    tree -- and is overlaid on the inherited environment as ``PDK_ROOT``. klt
    takes the client PDK stamp it compares with the worker's from
    ``$PDK_ROOT/<variant>/SOURCES``, and hashes ``models.lib`` from that
    install (issue #1343). The overlay is a copy: a conflicting inherited
    ``PDK_ROOT`` is replaced for this child alone, every other variable reaches
    it as it was, and the parent's environment is not touched.

    The root is made absolute but its symlinks are not followed here; which
    root stays bound to the captured tree is :func:`klt_pdk_root`'s decision.
    """
    if pdk_root is None:
        return None
    environ = os.environ if environ is None else environ
    env = dict(environ)
    env[PDK_ROOT_VAR] = os.path.abspath(os.fspath(pdk_root))
    return env


@contextlib.contextmanager
def klt_pdk_root(variant_dir: Path, variant: str):
    """Yield the root to give :func:`klt_child_env`: a directory in which
    ``<variant>`` is ``variant_dir`` for as long as the block runs.

    ``variant_dir`` is the *captured* variant directory -- the one
    :meth:`harness.pdk.Pdk.capture_installer` resolved the variant link to,
    once, before the pin check -- and ``variant`` the name the requests carry
    in ``models.pdk``. klt opens ``$PDK_ROOT/<variant>/SOURCES`` itself, by
    that name, when the child runs, so the root has to lead there without
    passing through anything that can be repointed after the pin check:

    * **The captured directory is named for the variant** (a store install,
      ``.../versions/<rev>/gf180mcuD``): its parent is the root. ``<variant>``
      under it is the captured directory itself, not a link.
    * **It is named for something else.** The resolver accepts a variant-named
      link to a directory of any name (``gf180mcuD -> gf180mcuD-<rev>``), and
      the captured directory's parent then holds either no ``<variant>`` at
      all -- klt finds no ``SOURCES`` and the comparison reads
      ``not_comparable`` -- or the movable link itself, which klt would follow
      to whatever it points at by then and could report a ``match`` against a
      revision the harness never checked. So the root is a directory made for
      this block alone (mode 0700, under the system temporary directory)
      holding one link, ``<variant> -> variant_dir``, and it is removed when
      the block ends. Only that link and that directory are removed; nothing
      is deleted through the link.

    Nothing is re-resolved here: following the variant link a second time is
    the defect this exists to prevent. A root that cannot be prepared raises
    :class:`BatchError` -- the submit does not go ahead with an unbound root.
    """
    captured = Path(os.path.abspath(os.fspath(variant_dir)))
    if captured.name == variant:
        yield captured.parent
        return
    private = link = None
    try:
        try:
            private = Path(tempfile.mkdtemp(prefix="klt-pdk-root-"))
            link = private / variant
            link.symlink_to(captured, target_is_directory=True)
        except OSError as exc:
            raise BatchError(
                f"cannot prepare a private PDK root for `klt sim`: {exc}. The captured "
                f"{variant} directory is named `{captured.name}`, so klt can only reach "
                f"it at `$PDK_ROOT/{variant}` through a link made for this run."
            ) from exc
        yield private
    finally:
        # The link, then the directory that held it: never a recursive delete
        # next to a link into the PDK. A leftover is harmless and must not
        # turn a finished submit into a failure.
        if link is not None:
            with contextlib.suppress(OSError):
                link.unlink()
        if private is not None:
            with contextlib.suppress(OSError):
                private.rmdir()


def _klt_sim_argv(
    request_path: Path, outdir: Path | None, requested_backend: str, klt_cmd: str,
    *, capacity_wait: bool = True, extra: list[str] | tuple[str, ...] = (),
) -> list[str]:
    """The argv of one ``klt sim`` on a single request, refusing an implicit backend.

    ``capacity_wait`` adds the blocking submit's ``--wait-for-capacity`` (the
    capacity wait applies to ``--submit-only`` too, but ``--attach`` and
    ``--job-status`` refuse it); ``extra`` is appended after the backend.
    """
    if requested_backend not in OFFHOST_BACKENDS:
        raise BatchError(
            f"refusing to call `klt sim` without an explicit off-host backend "
            f"(got {requested_backend!r}); an implicit backend could run the grid here"
        )
    return [
        *klt_available(klt_cmd), "sim", str(request_path),
        *(["--outdir", str(outdir)] if outdir is not None else []),
        "--format", "json",
        *(["--wait-for-capacity", str(CAPACITY_WAIT_S)] if capacity_wait else []),
        *klt_backend_flag(requested_backend),
        *extra,
    ]


def _run_klt_cmd(cmd: list[str], pdk_root: Path | None = None):
    """Run one ``klt sim`` argv: the process and its stdout's JSON payload, or
    ``None`` when it is not JSON. The child's environment is
    :func:`klt_child_env` of ``pdk_root``."""
    proc = subprocess.run(
        cmd, capture_output=True, text=True, check=False, env=klt_child_env(pdk_root)
    )
    try:
        payload = json.loads(proc.stdout) if proc.stdout.strip() else None
    except json.JSONDecodeError:
        payload = None
    return proc, payload


def _klt_said(proc) -> str:
    """klt's own words for a run that produced no usable document."""
    return (proc.stderr or proc.stdout or "").strip()[-4000:]


def _run_klt_sim(
    request_path: Path, outdir: Path, requested_backend: str, klt_cmd: str,
    pdk_root: Path | None = None,
) -> tuple[subprocess.CompletedProcess[str], object]:
    """One blocking ``klt sim`` on a single request: the process and its
    stdout's JSON payload, or ``None`` when it is not JSON."""
    return _run_klt_cmd(
        _klt_sim_argv(request_path, outdir, requested_backend, klt_cmd), pdk_root
    )


def submit(
    request_path: Path, outdir: Path, requested_backend: str, klt_cmd: str = KLT,
    pdk_root: Path | None = None,
) -> tuple[dict, str]:
    """Run ``klt sim`` on the request; return ``(report, stderr)``.

    Gates on the JSON payload, not the exit code (klt's documented rule): exit
    3 (a limit failed) and 4 (an error/not_checked rollup) both still carry a
    full per-corner report that is read point by point. Anything that yields no
    report -- a rejected request (exit 1), a submit that failed -- raises
    :class:`BatchError` with klt's own message. There is deliberately no
    fallback to a local run here. ``pdk_root`` is the root of the install the
    harness captured (:func:`klt_pdk_root`); the child gets it in ``PDK_ROOT``
    (:func:`klt_child_env`).
    """
    proc, report = _run_klt_sim(request_path, outdir, requested_backend, klt_cmd, pdk_root)
    if not isinstance(report, dict) or "corners" not in report:
        raise BatchError(
            f"`klt sim` returned no corner report (exit {proc.returncode}); "
            f"nothing was simulated locally. klt said:\n{_klt_said(proc)}"
        )
    return report, proc.stderr


@dataclass
class SupplyOutcome:
    """What came back for one supply's request: its klt report, or why there is none."""

    supply_v: float
    request: str
    report: dict | None = None
    error: str | None = None


def submit_set(
    members: list[SupplyRequest],
    request_dir: Path,
    outdir: Path,
    requested_backend: str,
    klt_cmd: str = KLT,
    max_in_flight: int | None = None,
    capacity_retries: int | None = None,
    pdk_root: Path | None = None,
) -> tuple[list[SupplyOutcome], dict | None]:
    """Submit the per-supply request set; return one outcome per member, in order.

    ``batch``: one ``klt sim --batch-set`` invocation (always the batch
    backend, never local ngspice -- klt's own contract). ``remote``: one
    ``klt sim --backend remote`` per member through :func:`submit`.

    A member whose request klt refused or whose job yielded no report becomes
    an outcome with ``error`` set and no report -- its points are then
    ``error`` points (:func:`to_point_results`), never dropped and never
    ``ok``. Only when *no* member produced a report, or the set itself could
    not start, is :class:`BatchError` raised. The second value is the
    ``--batch-set`` aggregate envelope (``None`` for ``remote``).

    Every process started here -- the one ``--batch-set`` launch, or one
    ``klt sim`` per member on ``remote`` -- gets ``pdk_root`` in ``PDK_ROOT``
    (:func:`klt_child_env`); the requests themselves never carry it.
    """
    if requested_backend not in OFFHOST_BACKENDS:
        raise BatchError(
            f"refusing to call `klt sim` without an explicit off-host backend "
            f"(got {requested_backend!r}); an implicit backend could run the grid here"
        )
    paths = [request_dir / m.request_name for m in members]
    outcomes: list[SupplyOutcome] = []
    envelope: dict | None = None
    if requested_backend == "remote":
        for member, path in zip(members, paths):
            try:
                report, _ = submit(path, outdir / member.stem, "remote", klt_cmd=klt_cmd,
                                   pdk_root=pdk_root)
                outcomes.append(SupplyOutcome(member.supply_v, path.name, report=report))
            except BatchError as exc:
                outcomes.append(SupplyOutcome(member.supply_v, path.name, error=str(exc)))
    else:
        cmd = [
            *klt_available(klt_cmd), "sim", "--batch-set", *[str(p) for p in paths],
            "--outdir", str(outdir), "--format", "json",
            "--wait-for-capacity", str(CAPACITY_WAIT_S),
        ]
        if max_in_flight:
            cmd += ["--max-in-flight", str(max_in_flight)]
        if capacity_retries:
            cmd += ["--capacity-retries", str(capacity_retries)]
        proc, envelope = _run_klt_cmd(cmd, pdk_root)
        entries = envelope.get("requests") if isinstance(envelope, dict) else None
        if not isinstance(entries, list):
            raise BatchError(
                f"`klt sim --batch-set` returned no set report (exit {proc.returncode}); "
                f"nothing was simulated locally. klt said:\n{_klt_said(proc)}"
            )
        by_index = {e.get("index"): e for e in entries if isinstance(e, dict)}
        for index, (member, path) in enumerate(zip(members, paths)):
            entry = by_index.get(index)
            if entry is None:
                outcomes.append(SupplyOutcome(
                    member.supply_v, path.name,
                    error="klt sim --batch-set reported nothing for this request",
                ))
                continue
            outcomes.append(_outcome_from_entry(member, path, entry))
    if not any(o.report for o in outcomes):
        detail = "; ".join(f"vdd={o.supply_v:g}: {o.error}" for o in outcomes)
        raise BatchError(
            "no request of the per-supply set produced a corner report; nothing was "
            f"simulated locally. klt said: {detail[-4000:]}"
        )
    return outcomes, envelope


def _outcome_from_entry(member: SupplyRequest, path: Path, entry: dict) -> SupplyOutcome:
    error = entry.get("error") or None
    report_path = entry.get("report")
    report = None
    if report_path:
        try:
            report = json.loads(Path(report_path).read_text())
        except (OSError, json.JSONDecodeError) as exc:
            error = {"message": f"could not read klt's report {report_path}: {exc}"}
    if not isinstance(report, dict) or "corners" not in report:
        if error is None:
            error = {"message": f"klt sim --batch-set status {entry.get('status')!r} with no report"}
        code = error.get("code") if isinstance(error, dict) else None
        message = error.get("message") if isinstance(error, dict) else str(error)
        return SupplyOutcome(
            member.supply_v, path.name,
            error=(f"{code}: {message}" if code else str(message)),
        )
    return SupplyOutcome(member.supply_v, path.name, report=report)


# --------------------------------------------------------------------------
# Submit now, collect later (issue #1373)
# --------------------------------------------------------------------------

#: The document a ``--submit-only`` run writes at the root of its work
#: directory and a later ``--collect`` run reads back.
SUBMISSION_NAME = "submission.json"
SUBMISSION_SCHEMA = 1
#: ``Submission.state``: members are being launched; every member launched;
#: a launch failed after earlier members may already be running.
SUBMISSION_SUBMITTING = "submitting"
SUBMISSION_SUBMITTED = "submitted"
SUBMISSION_FAILED = "failed"

#: ``--job-status`` states klt marks ``terminal: true``. A collection attaches
#: to those alone; any other state (``pending``, ``running``, ``interrupted``,
#: which the fleet may still finish or re-launch) waits, never records.
TERMINAL_JOB_STATES = frozenset({"done", "failed", "timeout", "cancelled"})

#: Per-unit diagnostic codes through which ``klt sim`` says a unit's result was
#: never observed from the job it was submitted in: the job is still unfinished
#: on the fleet (``batch_poll_timeout``, ``batch_job_interrupted``,
#: ``batch_shard_unfinished``), was killed at the whole-job ceiling, failed
#: outside ``klt sim``'s own verdict exits, was cancelled, or never launched
#: (``lost_shard``, ``batch_launch_credentials``). A unit ``timeout`` is not
#: among them: that is a verdict on a unit that ran to its budget.
UNFINISHED_UNIT_CODES = frozenset({
    "batch_poll_timeout", "batch_job_interrupted", "batch_shard_unfinished",
    "batch_job_timeout", "batch_job_failed", "batch_job_cancelled",
    "lost_shard", "batch_launch_credentials",
})


def receipt_jobs(receipt: dict) -> list[str]:
    """Every job id a ``--submit-only`` receipt names: one, or one per shard."""
    shards = receipt.get("shards") if receipt.get("sharded") else None
    entries = shards if isinstance(shards, list) else [receipt]
    return [str(e["job_id"]) for e in entries if isinstance(e, dict) and e.get("job_id")]


def receipt_complete(receipt) -> bool:
    """Is this a ``--submit-only`` receipt that names every job it launched?"""
    if not isinstance(receipt, dict) or receipt.get("status") != "submitted":
        return False
    if not receipt.get("sharded"):
        return len(receipt_jobs(receipt)) == 1
    shards = receipt.get("shards")
    return (
        isinstance(shards, list) and bool(shards)
        and len(receipt_jobs(receipt)) == len(shards)
        and bool(receipt.get("manifest_path"))
    )


def describe_receipt(receipt: dict) -> str:
    """One line for a receipt: its job, or its shard jobs and their count."""
    jobs = receipt_jobs(receipt)
    units = receipt.get("unit_count")
    tail = f" ({units} units)" if units is not None else ""
    if len(jobs) == 1:
        return f"job {jobs[0]}{tail}"
    return f"{len(jobs)} shard jobs {', '.join(jobs)}{tail}"


def job_finished(state: dict) -> bool:
    """Did ``--job-status`` report the job as terminal? ``terminal`` is
    authoritative; a klt that omits it is read by the known terminal states
    alone, so an unrecognised one waits rather than attaches."""
    terminal = state.get("terminal")
    if terminal is not None:
        return bool(terminal)
    return state.get("state") in TERMINAL_JOB_STATES


def unfinished_units(report: dict) -> list[str]:
    """The corner ids in ``report`` whose result was never observed
    (:data:`UNFINISHED_UNIT_CODES`), in report order."""
    lost = []
    for corner in report.get("corners") or []:
        if not isinstance(corner, dict):
            continue
        codes = {
            diag.get("code") for diag in corner.get("diagnostics") or [] if isinstance(diag, dict)
        }
        if codes & UNFINISHED_UNIT_CODES:
            lost.append(str(
                corner.get("corner_id") or f"{corner.get('process')}/{corner.get('temperature_c')}C"
            ))
    return lost


@dataclass(frozen=True)
class MemberSubmission:
    """One member of a submitted set: its file digests, and klt's receipt."""

    supply_v: float
    stem: str
    body_sha256: str
    request_sha256: str
    #: ``klt sim --submit-only``'s receipt -- a ``job_id``, or ``shards[]`` and
    #: a ``manifest_path`` when the request was split -- or ``None`` until the
    #: member launched.
    receipt: dict | None = None

    @classmethod
    def of(cls, member: SupplyRequest) -> MemberSubmission:
        return cls(member.supply_v, member.stem, _sha256(member.body),
                   _sha256(request_text(member.request)))

    @property
    def body_name(self) -> str:
        return f"{self.stem}.spice"

    @property
    def request_name(self) -> str:
        return f"{self.stem}.json"

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data) -> MemberSubmission:
        return cls(
            supply_v=float(data["supply_v"]), stem=str(data["stem"]),
            body_sha256=str(data["body_sha256"]), request_sha256=str(data["request_sha256"]),
            receipt=data.get("receipt"),
        )


@dataclass
class Submission:
    """What a ``--submit-only`` run laid down for a later ``--collect``.

    ``sim/.work/`` is git-ignored scratch that outlives the step that wrote
    it, and that is the point: a grid longer than an agent step is submitted
    by one process that exits and collected into an ordinary record by a
    later one (issue #1373). The collecting session builds the record from
    what the submitting one knew -- the record id it reserved, the git state
    and start time it ran under, the flags that shape the record, the netlist
    and manifest it exported, and each member's receipt -- never from its own.
    Receipts are recorded as each arrives so a submit that fails after earlier
    members launched leaves their job ids on disk.
    """

    experiment: str
    testbench_path: str
    record_id: str
    started_utc: str
    git: dict
    args: dict
    netlist_path: str
    netlist_sha256: str
    manifest_sha256: str
    pdk_variant: str
    pdk_version: str
    requested_backend: str
    members: list[MemberSubmission]
    state: str = SUBMISSION_SUBMITTING
    error: str | None = None
    submit_wall_s: float = 0.0

    def record_receipt(self, stem: str, receipt: dict) -> None:
        """Note a member's receipt; the caller writes the document right after."""
        self.members = [
            replace(m, receipt=receipt) if m.stem == stem else m for m in self.members
        ]

    def fail(self, error: str, wall_s: float) -> None:
        self.state, self.error, self.submit_wall_s = SUBMISSION_FAILED, error, wall_s

    def finish(self, wall_s: float) -> None:
        self.state, self.error, self.submit_wall_s = SUBMISSION_SUBMITTED, None, wall_s

    def receipts(self) -> list[dict | None]:
        return [m.receipt for m in self.members]

    def launched_jobs(self) -> list[str]:
        """Every fleet job id this submission launched, member by member."""
        return [job for receipt in self.receipts() if receipt for job in receipt_jobs(receipt)]

    def to_dict(self) -> dict:
        return {
            "schema": SUBMISSION_SCHEMA,
            "kind": "klt-sim-submit-only",
            "experiment": self.experiment,
            "testbench_path": self.testbench_path,
            "record_id": self.record_id,
            "started_utc": self.started_utc,
            "git": self.git,
            "args": self.args,
            "netlist_path": self.netlist_path,
            "netlist_sha256": self.netlist_sha256,
            "manifest_sha256": self.manifest_sha256,
            "pdk_variant": self.pdk_variant,
            "pdk_version": self.pdk_version,
            "requested_backend": self.requested_backend,
            "members": [m.to_dict() for m in self.members],
            "state": self.state,
            "error": self.error,
            "submit_wall_s": self.submit_wall_s,
        }

    @classmethod
    def from_dict(cls, data) -> Submission:
        if not isinstance(data, dict) or data.get("schema") != SUBMISSION_SCHEMA \
                or data.get("kind") != "klt-sim-submit-only":
            raise BatchError(
                f"not a harness submission document (schema {data.get('schema')!r}, "
                f"kind {data.get('kind')!r}); a --submit-only run writes schema "
                f"{SUBMISSION_SCHEMA}, kind 'klt-sim-submit-only'"
            )
        members = data.get("members")
        required = ("experiment", "testbench_path", "record_id", "started_utc", "git", "args",
                    "netlist_path", "netlist_sha256", "manifest_sha256", "pdk_variant",
                    "pdk_version", "requested_backend", "state")
        missing = [key for key in required if not data.get(key)]
        if missing or not isinstance(members, list) or not members:
            raise BatchError(
                "the submission document is incomplete (missing: "
                + ", ".join(missing + (["members"] if not members else [])) + ")"
            )
        return cls(
            experiment=str(data["experiment"]), testbench_path=str(data["testbench_path"]),
            record_id=str(data["record_id"]), started_utc=str(data["started_utc"]),
            git=dict(data["git"]), args=dict(data["args"]),
            netlist_path=str(data["netlist_path"]), netlist_sha256=str(data["netlist_sha256"]),
            manifest_sha256=str(data["manifest_sha256"]),
            pdk_variant=str(data["pdk_variant"]), pdk_version=str(data["pdk_version"]),
            requested_backend=str(data["requested_backend"]),
            members=[MemberSubmission.from_dict(m) for m in members],
            state=str(data["state"]), error=data.get("error"),
            submit_wall_s=float(data.get("submit_wall_s") or 0.0),
        )


def write_submission(submission: Submission, path: Path) -> None:
    """Write the submission by rename, so a submit killed mid-write leaves the
    previous whole document -- and every receipt it had recorded -- in place."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(submission.to_dict(), indent=2, sort_keys=True) + "\n")
    os.replace(tmp, path)


def load_submission(directory: Path) -> Submission:
    """The submission a ``--submit-only`` run left in ``directory``."""
    path = directory / SUBMISSION_NAME
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        raise BatchError(
            f"{path} is not a readable submission ({exc}); a --submit-only run writes one"
        ) from exc
    try:
        return Submission.from_dict(data)
    except (KeyError, TypeError, ValueError) as exc:
        raise BatchError(f"{path} is not a usable submission: {exc!r}") from exc


def _read_bound(path: Path, digest: str, what: str) -> str:
    """The file's text, or :class:`BatchError` naming it when it is gone or
    no longer hashes to what was submitted."""
    try:
        text = path.read_text()
    except OSError as exc:
        raise BatchError(
            f"{what} {path} is gone ({exc.strerror}); the submitted grid cannot be collected"
        ) from exc
    found = _sha256(text)
    if found != digest:
        raise BatchError(
            f"{what} {path} changed since the grid was submitted (sha256 {found}, "
            f"submitted {digest}); refusing to collect a grid other than the one submitted"
        )
    return text


def check_submission_inputs(submission: Submission, tb: Testbench) -> None:
    """Refuse unless the netlist and the manifest are byte-for-byte what was submitted.

    The request was exported from these two files; a record collected over an
    edited one would describe a testbench that never ran.
    """
    if tb.netlist_sha256 != submission.netlist_sha256:
        raise BatchError(
            f"{tb.netlist} changed since the grid was submitted (sha256 {tb.netlist_sha256}, "
            f"submitted {submission.netlist_sha256}); refusing to collect a grid other than "
            "the one submitted"
        )
    if tb.manifest_sha256 != submission.manifest_sha256:
        manifest = tb.directory / MANIFEST_NAME
        raise BatchError(
            f"{manifest} changed since the grid was submitted (sha256 {tb.manifest_sha256}, "
            f"submitted {submission.manifest_sha256}); refusing to collect a grid other than "
            "the one submitted"
        )


def check_submission_pdk(submission: Submission, pdk: Pdk) -> None:
    """Refuse unless this checkout resolves the PDK revision the grid was
    submitted from: the record names that install, pin-checked at the submit."""
    if (pdk.variant, pdk.version) != (submission.pdk_variant, submission.pdk_version):
        raise BatchError(
            f"this checkout resolves {pdk.variant} @ {pdk.version}, not the "
            f"{submission.pdk_variant} @ {submission.pdk_version} the grid was submitted "
            "from; refusing to record the grid under another PDK"
        )


def load_submitted_set(submission: Submission, request_dir: Path) -> list[SupplyRequest]:
    """The submitted members' files, read back and checked against their digests.

    These are the bytes ``--attach`` hands klt (which checks them against its
    own receipt in turn), so a file that no longer hashes to what was submitted
    is refused here, by name, before any job is read.
    """
    members = []
    for entry in submission.members:
        body = _read_bound(request_dir / entry.body_name, entry.body_sha256, "generated body")
        request_text_ = _read_bound(
            request_dir / entry.request_name, entry.request_sha256, "request"
        )
        members.append(SupplyRequest(
            supply_v=entry.supply_v, stem=entry.stem, body=body, request=json.loads(request_text_),
        ))
    return members


def submit_member(
    request_path: Path, outdir: Path, requested_backend: str, klt_cmd: str = KLT,
    pdk_root: Path | None = None,
) -> dict:
    """``klt sim --submit-only`` on one member; return klt's receipt.

    The blocking submit's pre-submit gates run (the capacity wait included),
    then the job is launched and klt returns -- no polling, no collection.
    A receipt that does not name the job(s) it launched is refused: nothing
    is simulated locally, ever.
    """
    proc, receipt = _run_klt_cmd(
        _klt_sim_argv(request_path, outdir, requested_backend, klt_cmd, extra=["--submit-only"]),
        pdk_root,
    )
    if not receipt_complete(receipt):
        raise BatchError(
            f"`klt sim --submit-only` did not launch {request_path.name} completely -- no "
            f"receipt naming every job (exit {proc.returncode}); nothing was simulated "
            f"locally. klt said:\n{_klt_said(proc)}"
        )
    return receipt


def submit_only(
    members: list[SupplyRequest],
    request_dir: Path,
    outdir: Path,
    requested_backend: str,
    klt_cmd: str = KLT,
    pdk_root: Path | None = None,
    on_receipt=None,
) -> list[dict]:
    """Launch every member with ``klt sim --submit-only``; return the receipts in order.

    ``--submit-only`` is refused with ``--batch-set``, so each member is its
    own invocation. Each gets its own ``-o`` (a directory holds one shard
    map, and ``--attach`` reads the receipt from it). ``on_receipt(member,
    receipt)`` runs as each receipt arrives, before the next member is
    launched, so a submit that fails part-way leaves the job ids of what did
    launch on disk. A failure raises :class:`BatchError` after the earlier
    receipts were handed over.
    """
    receipts = []
    for member in members:
        receipt = submit_member(
            request_dir / member.request_name, outdir / member.stem,
            requested_backend, klt_cmd, pdk_root,
        )
        receipts.append(receipt)
        if on_receipt is not None:
            on_receipt(member, receipt)
    return receipts


def job_states(
    request_path: Path, receipt: dict, requested_backend: str, klt_cmd: str = KLT,
    pdk_root: Path | None = None,
) -> list[dict]:
    """``--job-status`` of every job the receipt names, in shard order: one
    status.json read each, submitting and launching nothing."""
    states = []
    for job_id in receipt_jobs(receipt):
        cmd = [
            *klt_available(klt_cmd), "sim", str(request_path),
            "--job-status", job_id, "--format", "json",
            *klt_backend_flag(requested_backend),
        ]
        proc, state = _run_klt_cmd(cmd, pdk_root)
        if not isinstance(state, dict) or not state.get("state"):
            raise BatchError(
                f"`klt sim --job-status {job_id}` read no state for {request_path.name} "
                f"(exit {proc.returncode}): the job is lost or unknown to the fleet. "
                f"Nothing was recorded. klt said:\n{_klt_said(proc)}"
            )
        states.append(state)
    return states


def attach_target(receipt: dict, outdir: Path) -> str:
    """What ``--attach`` takes for this receipt: its job id, or its shard map.

    The map is the one klt wrote under this member's ``-o`` (the fixed name
    ``batch-shards.json``), so a submission collected from the directory it
    was given -- moved or copied out of the work dir the submit used -- reads
    its own. The path the receipt recorded is the fallback for an ``-o`` tree
    that lost it (issue #1376).
    """
    if not receipt.get("sharded"):
        return receipt_jobs(receipt)[0]
    recorded = Path(str(receipt.get("manifest_path")))
    local = outdir / recorded.name
    if local.is_file():
        return str(local)
    if recorded.is_file():
        return str(recorded)
    raise BatchError(
        f"the shard map of this submission ({recorded}) is gone, and {local} has none; "
        "the split request cannot be collected"
    )


def attach(
    request_path: Path, outdir: Path, receipt: dict, requested_backend: str,
    klt_cmd: str = KLT, pdk_root: Path | None = None,
) -> dict:
    """``klt sim --attach`` one submitted member; return its corner report.

    Attaches to what was launched and never re-launches: no capacity wait
    (``--attach`` refuses it), the same request, backend and ``-o`` as the
    submit. A run that yields no corner report, or a report in which any
    unit's result was never observed (:data:`UNFINISHED_UNIT_CODES`), raises
    :class:`BatchError`: that unit is lost, and a partial grid is not recorded.
    """
    target = attach_target(receipt, outdir)
    proc, report = _run_klt_cmd(
        _klt_sim_argv(request_path, outdir, requested_backend, klt_cmd,
                      capacity_wait=False, extra=["--attach", target]),
        pdk_root,
    )
    if not isinstance(report, dict) or "corners" not in report:
        raise BatchError(
            f"`klt sim --attach {target}` returned no corner report for {request_path.name} "
            f"(exit {proc.returncode}); nothing was recorded, and no point was run on this "
            f"host. klt said:\n{_klt_said(proc)}"
        )
    lost = unfinished_units(report)
    if lost:
        raise BatchError(
            f"{request_path.name}: {len(lost)} of its units never reported a result "
            f"({', '.join(lost[:6])}{', ...' if len(lost) > 6 else ''}): the fleet job was "
            "reclaimed, killed or never launched. Nothing was recorded; submit the grid again."
        )
    return report


def collect_set(
    members: list[SupplyRequest],
    receipts: list[dict | None],
    request_dir: Path,
    outdir: Path,
    requested_backend: str,
    klt_cmd: str = KLT,
    pdk_root: Path | None = None,
) -> list[SupplyOutcome]:
    """Collect a submitted set: one :class:`SupplyOutcome` per member, in order.

    Every job is read with ``--job-status`` before any report is downloaded,
    so a member still running on the fleet refuses the whole collection
    without blocking -- collect again later. A job that is gone is lost. Then
    each member is attached (:func:`attach`), which refuses a unit whose
    result was never observed. Either refusal writes no record; nothing here
    re-launches anything.
    """
    if len(receipts) != len(members) or not all(receipt_complete(r) for r in receipts):
        raise BatchError("the submission does not hold a complete receipt for every member")
    waiting = []
    for member, receipt in zip(members, receipts, strict=True):
        request_path = request_dir / member.request_name
        states = job_states(request_path, receipt, requested_backend, klt_cmd, pdk_root)
        for job_id, state in zip(receipt_jobs(receipt), states, strict=True):
            if not job_finished(state):
                waiting.append(f"{member.request_name}: {job_id} {state.get('state')}")
    if waiting:
        raise BatchError(
            "the fleet has not finished this grid (" + "; ".join(waiting) + "); collect again "
            "later. Nothing was attached or recorded."
        )
    return [
        SupplyOutcome(
            member.supply_v, member.request_name,
            report=attach(request_dir / member.request_name, outdir / member.stem, receipt,
                          requested_backend, klt_cmd, pdk_root),
        )
        for member, receipt in zip(members, receipts, strict=True)
    ]


# --------------------------------------------------------------------------
# klt report -> PointResult / provenance
# --------------------------------------------------------------------------


def _diag_text(corner: dict) -> tuple[str, bool]:
    """(first error message, timed_out)."""
    timed_out = False
    message = ""
    for diag in corner.get("diagnostics") or []:
        if diag.get("severity") != "error" and diag.get("code") != "timeout":
            continue
        if diag.get("code") == "timeout":
            timed_out = True
        if not message:
            message = f"{diag.get('code')}: {diag.get('message', '')}".strip()
    return message, timed_out


def _copy_artifact(source, destination: Path) -> bool:
    if not source:
        return False
    src = Path(source)
    if not src.is_file():
        return False
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, destination)
    return True


def _stop_verdicts(
    plan: AnalysisPlan, by_name: dict[str, dict], log_text: str
) -> dict[str, list[float | Decimal]]:
    """Read the reported endpoints, preserving the precision of ngspice's print."""
    printed = runner.parse_stop_times(log_text) if plan.stops else {}
    verdicts: dict[str, list[float | Decimal]] = {}
    for stop, name in plan.stops:
        name = name.lower()
        entry = by_name.get(name)
        if entry is None and name != stop.probe:
            step = name.rsplit(".", 1)[0]
            _, flat, bare = _step_result_names(step, stop.probe)
            matches = [by_name[key] for key in (flat, bare) if key in by_name]
            if len(matches) == 1:
                entry = matches[0]
        if entry is None:
            continue
        value = entry.get("value")
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
            continue
        # JSON drops trailing zeroes. Use the matching print for the local
        # scorer's precision rule. A conflicting print cannot verify the run.
        samples = printed.get(entry["name"].lower().replace(".", "__"), [])
        if all(float(sample) == value for sample in samples):
            verdicts[stop.probe] = samples or [value]
    return verdicts


def to_point_results(
    tb: Testbench,
    plan: AnalysisPlan,
    points: list[PvtPoint],
    outcomes: list[SupplyOutcome],
    workdir: Path,
    log_dir: Path,
    timeout_s: int,
) -> list[PointResult]:
    """One :class:`PointResult` per grid point, in grid order.

    ``outcomes`` is one entry per supply request (:func:`submit_set`). A
    corner's supply is the supply *of the request that produced it* -- the
    requests carry no ``supply_v`` axis, so klt's corners do not name one. A
    point whose supply request failed, or that klt did not report, is an
    ``error`` point (never dropped); a point whose log is missing or shows an
    aborted analysis is ``failed`` (never ``ok``), mirroring
    :func:`runner.run_point`.
    """
    by_key: dict[tuple, dict] = {}
    failed_supplies: dict[float, SupplyOutcome] = {}
    for outcome in outcomes:
        if outcome.report is None:
            failed_supplies[round(float(outcome.supply_v), 6)] = outcome
            continue
        for corner in outcome.report.get("corners", []):
            if corner.get("process") is None or corner.get("temperature_c") is None:
                continue
            by_key[point_key(corner["process"], corner["temperature_c"], outcome.supply_v)] = corner

    workdir.mkdir(parents=True, exist_ok=True)
    log_dir.mkdir(parents=True, exist_ok=True)
    results: list[PointResult] = []
    for point in points:
        corner = by_key.get(point_key(point.corner.name, point.temp_c, point.vdd))
        deck_name = f"{point.corner_id}.spice"
        log_name = f"{point.corner_id}.log"
        log_path = log_dir / log_name
        failed = failed_supplies.get(round(float(point.vdd), 6))
        if corner is None and failed is not None:
            message = (
                f"klt sim request {failed.request} (vdd_val={failed.supply_v:g}) "
                f"produced no report: {failed.error}"
            )
            log_path.write_text(f"NO RESULT: {message}\n")
            results.append(PointResult(point=point, status="error", log=log_name, message=message))
            continue
        if corner is None:
            log_path.write_text("NO RESULT: klt sim's report contains no corner for this point\n")
            results.append(PointResult(
                point=point, status="error", log=log_name,
                message="klt sim returned no result for this point",
            ))
            continue

        seconds = float(corner.get("runtime_s") or 0.0)
        artifacts = corner.get("artifacts") or {}
        has_deck = _copy_artifact(artifacts.get("deck"), workdir / deck_name)
        deck = deck_name if has_deck else ""
        message, timed_out = _diag_text(corner)

        if timed_out:
            # klt's engine writes its own transcript (`ngspice -o`), so a
            # point it killed on timeout still reports a `log` artifact
            # carrying the partial output (measured; issue #879). Read it in
            # place; `TIMEOUT after <n>s` stays the greppable first line,
            # ahead of the partial transcript. When no log artifact came
            # back, say so instead of leaving a stub that reads as a
            # transcript in the record's log column.
            log_src = Path(artifacts["log"]) if artifacts.get("log") else None
            partial = (
                log_src.read_text(errors="replace")
                if log_src is not None and log_src.is_file() else None
            )
            results.append(runner.timeout_result(
                point, timeout_s, seconds, deck, log_name, log_path, partial,
                missing_reason="the runner returns no log for a timed-out point",
            ))
            continue

        has_log = _copy_artifact(artifacts.get("log"), log_path)
        log_text = log_path.read_text(errors="replace") if has_log else ""

        values: dict[str, float] = {}
        by_name = {m.get("name", "").lower(): m for m in corner.get("measurements") or []}
        for measure_name in tb.measure:
            entry = by_name.get(plan.value_names[measure_name].lower())
            value = None if entry is None else entry.get("value")
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                values[measure_name] = float(value)
        missing = [name for name in tb.measure if name not in values]

        if corner.get("status") == "error" and not values:
            if not has_log:
                log_path.write_text(f"klt sim reported this corner as error: {message}\n")
            # An aborted analysis is the cause even when klt's own diagnostic is
            # a generic "no measurements"; say so, as the has-values path does.
            aborted = runner.analysis_aborted(log_text)
            results.append(PointResult(
                point=point, status="error", seconds=seconds, deck=deck, log=log_name,
                message=(
                    f"ngspice aborted the analysis before its stop time: {aborted}"
                    if aborted
                    else message or "klt sim reported this corner as error"
                ),
            ))
            continue
        if missing:
            results.append(PointResult(
                point=point, status="failed", measurements=values, missing=missing,
                seconds=seconds, deck=deck, log=log_name,
                message=message or "klt sim returned no value for: " + ", ".join(missing),
            ))
            continue
        if not has_log:
            log_path.write_text("klt sim retrieved no ngspice log for this corner\n")
            results.append(PointResult(
                point=point, status="failed", measurements=values, seconds=seconds,
                deck=deck, log=log_name,
                message="klt sim retrieved no ngspice log for this corner, so a "
                "truncated analysis cannot be ruled out; not scoring it ok",
            ))
            continue
        aborted = runner.analysis_aborted(log_text)
        if aborted:
            results.append(PointResult(
                point=point, status="failed", measurements=values, seconds=seconds,
                deck=deck, log=log_name,
                message=(
                    "ngspice aborted the analysis before its stop time; every "
                    f"measurement it printed is over truncated data: {aborted}"
                ),
            ))
            continue
        # klt graded the manifest's measurements, not whether the transient
        # finished: a `MAX` over a truncated window is a value like any other
        # and grades `pass`. The stop-time probe's verdict is read back by
        # name (issue #1291); a corner with a missing or short endpoint is never
        # `ok`, and its cause is named here rather than left as klt's generic
        # "measurement produced no value" -- whatever klt graded the corner.
        short = runner.transient_shortfall(
            [stop for stop, _ in plan.stops], _stop_verdicts(plan, by_name, log_text)
        )
        if short:
            results.append(PointResult(
                point=point, status="failed", measurements=values, seconds=seconds,
                deck=deck, log=log_name,
                message=short + (f"; klt: {message}" if message else ""),
            ))
            continue
        if corner.get("status") == "error":
            results.append(PointResult(
                point=point, status="failed", measurements=values, seconds=seconds,
                deck=deck, log=log_name, message=message or "klt sim reported error",
            ))
            continue
        results.append(PointResult(
            point=point, status="ok", measurements=values, seconds=seconds,
            deck=deck, log=log_name,
        ))
    # The deck ngspice ran is the re-runnable evidence for a point that did not
    # score ok; keep it next to the committed log (``workdir`` is disposable).
    # ok points keep only the disposable copy: their decks are large and the
    # record's netlist/request hashes already reproduce them.
    # A no-record run (``--no-write``/``--sabotage-corners``) has no log
    # directory, so ``cli`` passes ``log_dir or workdir`` and the two are one
    # directory: the deck is already where it belongs and copying it onto
    # itself would raise ``shutil.SameFileError`` (issue #783).
    both_dirs_are_one = log_dir.resolve() == workdir.resolve()
    for result in results:
        if result.status != "ok" and result.deck and not both_dirs_are_one:
            shutil.copyfile(workdir / result.deck, log_dir / result.deck)
    return results


def request_text(request: dict) -> str:
    """The exact bytes written for a request file (and hashed into the record)."""
    return json.dumps(request, indent=2, sort_keys=True) + "\n"


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _reports(reports) -> list[dict]:
    """A single report, or the reports of a per-supply set (outcomes or dicts)."""
    if isinstance(reports, dict):
        return [reports]
    out = []
    for item in reports or []:
        report = item.report if isinstance(item, SupplyOutcome) else item
        if isinstance(report, dict):
            out.append(report)
    return out


def _identity_report(reports: list[dict], identity=None) -> dict:
    """The report whose engine/PDK identity stands for the set.

    The first report that states an ``environment.engine_version``, else the
    first report. A member that came back without an engine identity -- a Spot
    reclaim returns ``batch_job_interrupted`` corners and no banner (issue
    #760) -- must not stamp the whole record ``ngspice-unknown`` merely because
    its supply sorts first in the set (2.97 V is index 0).

    ``identity`` narrows the candidates to the members whose points are being
    banked (:func:`scored_outcomes`). Only those are checked against the pins,
    so only those may name the engine the record claims to have run on: an
    unscored member that *did* report a banner is exempt from the pin check,
    and letting it stamp the record would label a conforming set with an
    engine none of its numbers came from (issue #760). ``sim/`` records are
    append-only, so that label could never be corrected afterwards. When no
    member scored -- ``identity`` absent or empty -- the whole set stands in,
    which is the same unscored-set fallback :func:`scored_outcomes` makes.
    """
    candidates = (_reports(identity) if identity is not None else []) or reports
    for report in candidates:
        if (report.get("environment") or {}).get("engine_version"):
            return report
    return candidates[0] if candidates else {}


def scored_outcomes(
    outcomes: list[SupplyOutcome], results: list[PointResult]
) -> list[SupplyOutcome]:
    """The outcomes whose points are actually being banked by this record.

    A member every one of whose points is an ``error`` contributed no number to
    the record, so what it says -- or fails to say -- about its toolchain
    cannot make the recorded numbers incomparable. "No banner reported" from a
    Spot-reclaimed member is *absence*, not drift (issue #760), and scoping
    :func:`fleet_toolchain_drifts` to this subset is what keeps one interrupted
    member from discarding every good point in the set.

    When *no* member scored, every outcome is returned: there is nothing to
    scope to, and the caller's unscored path still wants the full drift list.
    """
    scored = {
        round(float(result.point.vdd), 6)
        for result in results
        if result.status in ("ok", "failed")
    }
    if not scored:
        return list(outcomes)
    return [o for o in outcomes if round(float(o.supply_v), 6) in scored]


def _set_status(outcomes: list[SupplyOutcome]) -> str:
    """Roll the per-request klt statuses up; a request with no report is ``error``."""
    if any(o.report is None for o in outcomes):
        return "error"
    statuses = sorted({str(o.report.get("status")) for o in outcomes})
    if "error" in statuses:
        return "error"
    return "+".join(statuses)


def _runner_pdk_provenance(pdk: dict | None) -> dict | None:
    """Keep klt's PDK identity and discovery methods in the public record."""
    if pdk is None:
        return None
    identity_fields = ("name", "version", "commit", "compatibility", "linked_trees")
    public = {key: pdk[key] for key in identity_fields if key in pdk}
    if "source" in pdk:
        public["source"] = discovery_method(pdk["source"])
    if "ambiguous_sources" in pdk:
        public["ambiguous_sources"] = [discovery_method(s) for s in pdk["ambiguous_sources"]]
    return public


def execution_summary(
    outcomes: list[SupplyOutcome],
    members: list[SupplyRequest],
    requested_backend: str,
    identity=None,
    deferred: dict | None = None,
) -> dict:
    """What actually ran the points -- the ``environment.execution`` record block.

    One ``requests`` entry per supply request (supply, request file, the
    generated body / request hashes, klt status, fleet job, or the error that
    left it without a report). The top-level engine/PDK/klt fields are those of
    the first *banked* request that reported an engine identity
    (:func:`_identity_report`, narrowed by ``identity`` -- never a member that
    came back without one, and never one whose points are not in the record,
    issue #760); ``remote`` is kept for single-job readers. The per-request
    entries below still report what each member itself said, scored or not.

    ``deferred`` marks a grid submitted in an earlier session
    (``{"submitted_utc", "collected_utc"}``, issue #1373): the ``submission``
    line then names both times instead of the blocking submit's invocation.
    """
    reports = _reports(outcomes)
    first = _identity_report(reports, identity)
    env = first.get("environment") or {}
    prov = first.get("provenance") or {}
    remote = env.get("remote")
    per_request = []
    for member, outcome in zip(members, outcomes):
        report = outcome.report or {}
        renv = report.get("environment") or {}
        per_request.append({
            "supply_v": member.supply_v,
            "request": member.request_name,
            "generated_body_sha256": _sha256(member.body),
            "request_sha256": _sha256(request_text(member.request)),
            "klt_netlist_sha256": renv.get("netlist_sha256"),
            "klt_status": report.get("status") if outcome.report is not None else "error",
            "klt_version": (report.get("provenance") or {}).get("klt_version"),
            "remote": renv.get("remote"),
            "error": outcome.error,
        })
    if deferred:
        submission = (
            f"klt sim --submit-only at {deferred.get('submitted_utc')}, one request per "
            f"{SUPPLY_PARAM} value; collected with --attach at {deferred.get('collected_utc')}"
        )
    else:
        submission = (
            "klt sim --batch-set" if requested_backend == "batch" else "klt sim per request"
        ) + f", one request per {SUPPLY_PARAM} value"
    return {
        "backend": _remote_provider(remote) or requested_backend or "klt-default",
        "requested_backend": requested_backend or "(KLT_SIM_BACKEND)",
        "submission": submission,
        "klt_status": _set_status(outcomes),
        "klt_version": prov.get("klt_version"),
        "engine": env.get("engine"),
        "engine_version": env.get("engine_version"),
        "pdk": _runner_pdk_provenance(prov.get("pdk")),
        "models_lib_sha256": env.get("models_lib_sha256"),
        "remote": remote,
        "requests": per_request,
    }


def fleet_toolchain_drifts(reports, pins: dict) -> list:
    """Check the pins against what the *runner* reported, not this host.

    ``toolchain.check`` compares the open_pdks hash and the ngspice major. On
    the batch path those are the fleet's. When the report does not state a
    value the pin needs, that is a drift ("unknown"), exactly as an
    unidentifiable local PDK is. ``reports`` is one report or the outcomes of
    a per-supply set; every reporting request is checked (the jobs may have
    landed on different runners) and the drifts are de-duplicated.

    Callers on the set path pass only the members whose points are being banked
    (:func:`scored_outcomes`). A member that scored nothing is excluded there,
    not here: this function still reads a missing identity as a drift, so a
    member whose numbers *do* enter the record and that cannot be identified is
    refused exactly as before (issue #760).
    """
    drifts: list = []
    seen: set[str] = set()
    for report in _reports(reports) or [{}]:
        for drift in _fleet_drifts_one(report, pins):
            if str(drift) not in seen:
                seen.add(str(drift))
                drifts.append(drift)
    return drifts


def fleet_blocks(remote) -> list[dict]:
    """The per-batch-job blocks of one report's ``environment.remote``.

    ``klt sim`` reports a single batch job flat -- ``remote`` *is* the job
    block -- but a request split into shard jobs (``batch.max_units_per_job``
    / ``max_concurrent_jobs``, or ``job_ceiling_check: "split"``) reports
    ``remote.fleet`` as a **list**, one entry per shard, and carries no job
    identity at the top level. A reader that only knows the flat shape silently
    reports a split run's job id, instance and runner compatibility as
    ``None`` -- the provenance a record exists to carry, and the skew check
    that protects it. Both shapes normalise here.
    """
    if not isinstance(remote, dict):
        return []
    fleet = remote.get("fleet")
    if isinstance(fleet, list):
        return [entry for entry in fleet if isinstance(entry, dict)]
    return [remote] if remote else []


def _remote_provider(remote) -> str | None:
    """The provider behind a report's ``environment.remote``, if it named one."""
    return next((b.get("provider") for b in fleet_blocks(remote) if b.get("provider")), None)


def _fleet_drifts_one(report: dict, pins: dict) -> list:
    env = report.get("environment") or {}
    prov = report.get("provenance") or {}
    engine_version = str(env.get("engine_version") or "")
    ngspice_banner = (
        engine_version if "ngspice-" in engine_version
        else (f"ngspice-{engine_version}" if engine_version else "")
    )
    pdk_info = prov.get("pdk") or {}
    pdk_version = str(pdk_info.get("version") or "unknown")
    # klt reports "open_pdks <hash>"; the pin (and Pdk.version) is the bare hash.
    if pdk_version.startswith("open_pdks "):
        pdk_version = pdk_version[len("open_pdks "):].strip()

    return toolchain_mod.check(pdk_version, ngspice_banner, sys.version.split()[0], pins=pins)


def ngspice_label(reports, identity=None, *, engine_version: str | None = None) -> str:
    """The record's engine label: the identity of the member that stated one.

    ``reports`` is one report or a per-supply set's outcomes. The version and
    the runner come from :func:`_identity_report`, narrowed by ``identity`` to
    the members whose points are banked -- the subset the pin check covers
    (issue #760). Every reported job id is still listed, including an
    interrupted member's, so the record names every job the set touched.
    """
    reports = _reports(reports)
    first = _identity_report(reports, identity)
    env = first.get("environment") or {}
    version = engine_version or env.get("engine_version") or "unknown"
    where = _remote_provider(env.get("remote")) or "klt sim"
    jobs = [
        block.get("job_id")
        for r in reports
        for block in fleet_blocks((r.get("environment") or {}).get("remote"))
    ]
    jobs = [j for j in jobs if j]
    label = "job" if len(jobs) == 1 else "jobs"
    return f"ngspice-{version} (run by {where}" + (
        f", {label} {', '.join(jobs)}" if jobs else ""
    ) + ")"


def apply_runner_caveats(
    execution: dict, reports, needs_honored_options: bool
) -> None:
    """Stamp runner/client skew into the record, or refuse to record through it.

    ``klt sim`` documents that an older fleet runner "silently ignores" newer
    request fields (``options.ngspice_init``, ``options.save_mode``). Under
    ``batch.runner_version_check: enforce`` that cannot happen (the job is
    refused). Under ``warn`` it can, so:

    * any non-``match`` skew is written into ``execution['caveats']`` and
      printed in the record, along with the one consequence that always applies
      (the ``numdgt=10`` print precision the local runner sets may not have
      been applied);
    * a run that *depends* on an ignored option (``--ngspice-threads``,
      ``--save-measured-vectors``) raises :class:`BatchError` -- its numbers
      would not be the numbers that were asked for.
    """
    caveats: list[str] = []
    skewed = None
    for report in _reports(reports):
        for remote in fleet_blocks((report.get("environment") or {}).get("remote")):
            compat = remote.get("runner_compatibility")
            if compat in (None, "match"):
                continue
            skewed = remote
            caveat = (
                f"runner/client klt skew: runner {remote.get('runner_klt_version')} vs "
                f"client {remote.get('client_klt_version')} ({compat}); request options "
                "newer than the runner (options.ngspice_init -> set numdgt=10 print "
                "precision) may have been silently ignored, so measured values may carry "
                "ngspice's default print precision rather than the 10 digits the local "
                "runner prints"
            )
            if caveat not in caveats:
                caveats.append(caveat)
    if not caveats:
        return
    remote = skewed
    execution["caveats"] = caveats
    if needs_honored_options:
        raise BatchError(
            "the fleet runner's klt differs from the client's "
            f"({remote.get('runner_klt_version')} vs {remote.get('client_klt_version')}) "
            "and this run used --ngspice-threads / --save-measured-vectors, which an "
            "older runner silently ignores; the results were NOT recorded. Use a "
            "client matching the runner (--klt-cmd) with --runner-version-check enforce."
        )


# --------------------------------------------------------------------------
# Deck transport: the composed decks themselves, through `klt sim` `decks[]`
# --------------------------------------------------------------------------

#: Request-relative names for the files staged beside a transported deck:
#: the PDK's model files under ``pdk/`` and the testbench fragment as
#: ``tb.spice``. A deck that leaves this host carries none of its paths.
DECK_PDK_DIR = "pdk"
DECK_NETLIST_NAME = "tb.spice"
DECK_REQUEST_NAME = "decks.json"

#: A file a model file references: an ``.include`` / ``.inc`` target, or the
#: file of a ``.lib <file> <section>`` line. A one-token ``.lib <name>``
#: opens a section and names no file; a ``*`` comment line is not a card.
_FILE_REF_RE = re.compile(
    r"(?im)^[ \t]*\.(?:include|inc)[ \t]+[\"']?([^\"'\s;]+)"
    r"|^[ \t]*\.lib[ \t]+[\"']?([^\"'\s;]+)[\"']?[ \t]+\S"
)


def _sha256_raw(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def model_closure(pdk: Pdk) -> list[tuple[str, Path]]:
    """Every model file a composed deck reaches, as ``(staged name, file)``.

    ``pdk.design_include``, ``pdk.model_lib`` and, transitively, every file
    they reference -- read the way the deck reads them, a relative target
    resolving against the directory of the file that names it. A target
    that leaves the PDK's model directory or resolves to no file is refused:
    on this host ngspice would quietly find it somewhere else, but a deck
    shipped without it fails on the worker.

    Following the references rather than listing names is what keeps a PDK
    pin bump from silently shipping a stale set.
    """
    root = pdk.ngspice_dir.resolve()
    staged: list[tuple[str, Path]] = []
    seen: set[Path] = set()
    pending = [pdk.design_include.resolve(), pdk.model_lib.resolve()]
    while pending:
        path = pending.pop(0)
        if path in seen:
            continue
        if root not in path.parents:
            raise BatchError(
                f"model file {path} is outside the PDK model directory {root}; "
                "a transported deck cannot stage it"
            )
        if not path.is_file():
            raise BatchError(f"model file {path} does not exist; a composed deck references it")
        seen.add(path)
        staged.append((f"{DECK_PDK_DIR}/{path.relative_to(root).as_posix()}", path))
        for target in _FILE_REF_RE.findall(path.read_text(errors="replace")):
            pending.append((path.parent / (target[0] or target[1])).resolve())
    return staged


@dataclass(frozen=True)
class DeckRequest:
    """The grid as one ``klt sim`` deck-list request."""

    request: dict
    #: corner-id -> the deck text ``ngspice -b`` reads for that point
    decks: dict[str, str]
    #: request-relative staged name -> the local file whose bytes it carries
    staged: dict[str, Path]
    #: sha256 of the request document alone. It names the decks and the staged
    #: files but carries none of their bytes, so unrelated grids share it.
    request_sha256: str

    def deck_sha256(self, corner_id: str) -> str:
        return _sha256(self.decks[corner_id])

    def submission_sha256(self, staged: dict[str, str]) -> str:
        """Identity of everything klt was handed: request, decks, staged files.

        The sha256 of the ``sha256sum`` listing (``<sha256>  <name>`` lines in
        name order) of the tree :func:`write_deck_request` lays down.
        ``staged`` maps each staged name to its sha256, as
        :class:`DeckAttestation` holds it. Every line is a digest the record
        or its stored evidence also states, so a reader can recompute it.
        """
        files = {
            DECK_REQUEST_NAME: self.request_sha256,
            **{f"{corner_id}.spice": self.deck_sha256(corner_id) for corner_id in self.decks},
            **staged,
        }
        return _sha256("".join(f"{files[name]}  {name}\n" for name in sorted(files)))


def build_deck_request(
    tb: Testbench,
    pdk: Pdk,
    points: list[PvtPoint],
    timeout_s: int,
    num_threads: int = 0,
    save_measured: bool = False,
    batch: dict | None = None,
    pool: dict | None = None,
    save_vectors: list[str] | None = None,
) -> DeckRequest:
    """One deck per PVT point: the local runner's own deck, run verbatim.

    Nothing about the measurement is re-expressed. ``runner.compose_deck``
    renders each point exactly as it would for ``ngspice -b`` here; only the
    spelling of its three file references changes, to the files staged beside
    it (:class:`runner.DeckRefs`). The PDK model files are staged from the
    launcher's install, whose ``SOURCES`` revision the pin check has already
    verified, so the worker executes those bytes and not whatever PDK its
    image carries.

    ``pool`` (:func:`pool_options`) bounds the list's worker pool the same
    way it does a corner request's -- klt applies both options to a deck
    list -- and ``None`` adds nothing.

    ``save_vectors`` is the save list ``runner.compose_deck`` emits under
    ``save_measured``, derived once for the grid
    (:func:`runner.measured_vectors`) instead of once per deck; ``None``
    lets each deck derive it (issue #1451).
    """
    staged: dict[str, Path] = {DECK_NETLIST_NAME: tb.netlist}
    staged.update(model_closure(pdk))
    relative = lambda path: f"{DECK_PDK_DIR}/{path.relative_to(pdk.ngspice_dir).as_posix()}"  # noqa: E731
    refs = runner.DeckRefs(
        design_include=relative(pdk.design_include),
        model_lib=relative(Path(pdk.model_lib)),
        netlist=DECK_NETLIST_NAME,
    )
    inputs = [{"path": name, "name": name} for name in staged]
    decks = {
        point.corner_id: runner.compose_deck(
            tb, pdk, point, num_threads=num_threads,
            save_measured_only=save_measured, refs=refs, save_vectors=save_vectors,
        )
        for point in points
    }
    options: dict = {"timeout_s": timeout_s}
    if pool:
        options.update(pool)
    request: dict = {
        "engine": "ngspice",
        # Selects the fleet image only: the model files it runs are the
        # staged ones, not the image's.
        "models": {"pdk": pdk.variant},
        "decks": [
            {"id": point.corner_id, "deck": f"{point.corner_id}.spice",
             "inputs": [dict(entry) for entry in inputs], "timeout_s": timeout_s}
            for point in points
        ],
        "options": options,
    }
    if batch:
        request["batch"] = dict(batch)
    return DeckRequest(request, decks, staged, _sha256(request_text(request)))


def write_deck_request(build: DeckRequest, directory: Path) -> Path:
    """Lay the request down: the decks, the files they read, the request."""
    directory.mkdir(parents=True, exist_ok=True)
    for corner_id, deck in build.decks.items():
        (directory / f"{corner_id}.spice").write_text(deck)
    for name, source in build.staged.items():
        target = directory / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    path = directory / DECK_REQUEST_NAME
    path.write_text(request_text(build.request))
    return path


def submit_decks(
    request_path: Path, outdir: Path, requested_backend: str, klt_cmd: str = KLT,
    pdk_root: Path | None = None,
) -> dict:
    """Run ``klt sim`` on a deck-list request; return its report.

    Like :func:`submit`, gated on the payload: klt's exit is ``4`` whenever a
    unit errored or timed out, and the report still describes every unit.
    Anything that is not a deck report -- a rejected request, a submit that
    failed -- raises :class:`BatchError` with klt's own message. No local
    fallback. The staged model files are the harness's install's, and
    ``pdk_root`` -- that install's root (:func:`klt_pdk_root`) -- is what the
    child gets in ``PDK_ROOT`` (:func:`klt_child_env`), so klt's client stamp
    describes the same tree.
    """
    proc, report = _run_klt_sim(request_path, outdir, requested_backend, klt_cmd, pdk_root)
    if not isinstance(report, dict) or report.get("mode") != "decks" or "units" not in report:
        raise BatchError(
            f"`klt sim` returned no deck report (exit {proc.returncode}); "
            f"nothing was simulated locally. klt said:\n{_klt_said(proc)}"
        )
    return report


@dataclass(frozen=True)
class UnitCheck:
    """What came back for one transported deck, checked against what was sent.

    ``deck_sha256_match`` is ``None`` when the unit's engine streams did not
    come back, so there is nothing to score whatever the report says.
    ``worker_key_present`` records whether the worker key was readable. ``worker_error`` is
    ``None`` only if that key confirms the composed deck and every staged file.
    """

    transcript: bool
    deck_sha256_match: bool | None
    worker_key_present: bool
    worker_error: str | None


@dataclass(frozen=True)
class DeckAttestation:
    """One deck report, checked once against what was sent.

    ``staged`` maps each staged file's request-relative name to the sha256 of
    the bytes the worker records were verified against, and ``units`` holds
    one :class:`UnitCheck` per deck klt reported, keyed by corner-id -- a
    timed-out, stream-less or unscorable unit included, which is what keeps
    the execution summary's counts meaningful. :func:`deck_results` derives
    it in its scoring pass, from the same transcript text each point is
    scored or retained on, and returns it beside the results so the summary
    counts the facts the points were judged on and never a second read of
    artifacts that may have changed in between.
    """

    staged: dict[str, str]
    units: dict[str, UnitCheck]


def _unit_transcript(outdir: Path, unit: dict) -> str | None:
    """stdout + newline + stderr, as :func:`runner.run_point` sees them.

    ``None`` when either stream is missing: klt captures each as a separate
    binary file, and a point without its transcript cannot be scanned for an
    aborted analysis, so it is never scored on the strength of its values.
    """
    parts = []
    for key in ("stdout", "stderr"):
        relative = unit.get(key)
        path = outdir / relative if relative else None
        if path is None or not path.is_file():
            return None
        parts.append(path.read_text(errors="replace"))
    return f"{parts[0]}\n{parts[1]}"


def _worker_record(outdir: Path, unit: dict) -> dict | None:
    """The worker's own record of what it staged and ran, or ``None``."""
    path = outdir / str(unit.get("id")) / "unit.json"
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    key = data.get("key") if isinstance(data, dict) else None
    return key if isinstance(key, dict) else None


def _worker_record_error(key: dict | None, deck_sha256: str, staged: dict[str, str]) -> str | None:
    if key is None:
        return "the worker's unit.json is missing, unreadable, or has no usable key"
    if key.get("deck_sha256") != deck_sha256:
        return (f"the worker's unit.json reports deck_sha256 {key.get('deck_sha256')!r} "
                f"for a composed deck with sha256 {deck_sha256}")
    inputs = key.get("inputs", {})
    includes = key.get("includes", {})
    if not isinstance(inputs, dict) or not isinstance(includes, dict):
        return "the worker's unit.json has malformed inputs or includes"
    wrong = []
    for name, digest in staged.items():
        hashes = [files[name] for files in (inputs, includes) if name in files]
        if not hashes or any(reported != digest for reported in hashes):
            wrong.append(name)
    if wrong:
        return "the worker's unit.json does not confirm the staged bytes for " + ", ".join(sorted(wrong))
    return None


def _unit_check(
    build: DeckRequest, outdir: Path, unit: dict, transcript: str | None, staged: dict[str, str],
) -> UnitCheck:
    """Check one reported unit against what was sent, given its transcript.

    ``transcript`` is the text :func:`deck_results` is about to score or
    retain -- loaded once per point, so the check says that text exists
    exactly when the point has it. The worker's record is read only for a
    unit whose streams came back; without them there is nothing to verify
    the run against. ``staged`` is the digests of the staged inputs, hashed
    once before the pass (:func:`deck_results`).
    """
    deck_sha256 = build.deck_sha256(unit["id"])
    record = _worker_record(outdir, unit) if transcript is not None else None
    return UnitCheck(
        transcript=transcript is not None,
        deck_sha256_match=unit.get("deck_sha256") == deck_sha256 if transcript is not None else None,
        worker_key_present=record is not None,
        worker_error=_worker_record_error(record, deck_sha256, staged),
    )


def _diagnostic_text(diags) -> str:
    """``code: message`` of a unit's first error diagnostic, or ``""``."""
    for diag in diags or []:
        if isinstance(diag, dict) and (diag.get("severity") == "error" or diag.get("code")):
            text = ": ".join(str(p) for p in (diag.get("code"), diag.get("message")) if p)
            if text:
                return text
    return ""


def deck_results(
    tb: Testbench,
    points: list[PvtPoint],
    build: DeckRequest,
    report: dict,
    outdir: Path,
    log_dir: Path,
    timeout_s: int,
) -> tuple[list[PointResult], DeckAttestation]:
    """Score the deck report: one :class:`PointResult` per grid point, in
    grid order, with the :class:`DeckAttestation` they were judged on.

    The grid was not graded by klt -- deck transport runs each deck and
    returns its streams -- so every point is scored here by the same
    :func:`runner.score_output` the local runner uses, after the evidence
    that the right deck ran has been checked: a unit that is absent from the
    report, timed out, came back without its streams, ran a deck whose
    sha256 is not the composed one, or whose worker record does not confirm
    the staged bytes is an ``error`` point, never ``ok``.

    This is the one pass over the returned artifacts. The staged inputs are
    hashed once up front (:func:`_unit_check`); each point's transcript is
    loaded once, held only while that point is checked, scored and its log
    written, and that same text is what the point's :class:`UnitCheck` is
    derived from. The attestation therefore counts a transcript exactly
    when the score and the retained log have it, and
    :func:`deck_execution_summary` reads it instead of the artifacts again.
    """
    log_dir.mkdir(parents=True, exist_ok=True)
    units = {
        unit.get("id"): unit
        for unit in report.get("units") or []
        if isinstance(unit, dict)
    }
    staged = {name: _sha256_raw(path.read_bytes()) for name, path in build.staged.items()}
    checks: dict[str, UnitCheck] = {}
    results: list[PointResult] = []
    for point in points:
        # Drop the previous point's text before the next one is read: a loop
        # local outlives its iteration, which would hold two at once.
        transcript = None
        corner_id = point.corner_id
        deck_name = f"{corner_id}.spice"
        log_name = f"{corner_id}.log"
        log_path = log_dir / log_name
        unit = units.get(corner_id)
        if unit is None:
            log_path.write_text("NO RESULT: klt sim's deck report contains no unit for this point\n")
            results.append(PointResult(
                point=point, status="error", deck=deck_name, log=log_name,
                message="klt sim returned no result for this point",
            ))
            continue
        seconds = float(unit.get("duration_s") or 0.0)
        message = _diagnostic_text(unit.get("diagnostics")) or _diagnostic_text(report.get("diagnostics"))
        transcript = _unit_transcript(outdir, unit)
        check = checks[corner_id] = _unit_check(build, outdir, unit, transcript, staged)

        if unit.get("timed_out") or unit.get("status") == "timeout":
            results.append(runner.timeout_result(
                point, timeout_s, seconds, deck_name, log_name, log_path, transcript,
                missing_reason="the runner returns no streams for a timed-out unit",
            ))
            continue
        if transcript is None:
            log_path.write_text(
                f"NO TRANSCRIPT: {message or 'klt sim returned no engine streams for this unit'}\n"
            )
            results.append(PointResult(
                point=point, status="error", seconds=seconds, deck=deck_name, log=log_name,
                message="no transcript: klt sim returned no engine streams for this unit"
                        + (f"; {message}" if message else ""),
            ))
            continue
        # From here the streams exist: keep them whatever the checks below say.
        log_path.write_text(transcript)
        if not check.deck_sha256_match:
            results.append(PointResult(
                point=point, status="error", seconds=seconds, deck=deck_name, log=log_name,
                message=(
                    f"the runner executed deck sha256 {unit.get('deck_sha256')}, not the deck "
                    f"the harness composed ({build.deck_sha256(corner_id)})"
                ),
            ))
            continue
        if check.worker_error:
            results.append(PointResult(
                point=point, status="error", seconds=seconds, deck=deck_name, log=log_name,
                message=check.worker_error,
            ))
            continue
        if unit.get("exit_code") is None:
            results.append(PointResult(
                point=point, status="error", seconds=seconds, deck=deck_name, log=log_name,
                message=message or "the engine never launched for this unit",
            ))
            continue
        results.append(runner.score_output(
            tb, point, transcript, unit.get("exit_code"), seconds, deck_name, log_name, log_path,
        ))
    return results, DeckAttestation(staged, checks)


def _deck_engine_versions(report: dict, results: list[PointResult] | None) -> dict:
    """Engine identity per scored corner, falling back to the report for an unscored run."""
    versions = {
        unit["id"]: unit.get("engine_version")
        for unit in report.get("units") or [] if isinstance(unit, dict) and unit.get("id")
    }
    if results is not None:
        versions = {
            result.point.corner_id: versions.get(result.point.corner_id)
            for result in results if result.status in ("ok", "failed")
        }
    return versions or {"deck report": (report.get("environment") or {}).get("engine_version")}


def deck_execution_summary(
    build: DeckRequest, report: dict, pdk: Pdk, requested_backend: str,
    attestation: DeckAttestation, results: list[PointResult] | None = None,
) -> dict:
    """What ran the points -- the ``environment.execution`` block, deck transport.

    A deck report states no PDK, so the block names the PDK whose files were
    staged (the launcher's, already pin-checked) and their sha256, next to
    the fleet job and the engine versions of its scored units. The staged
    hashes and the unit counts are ``attestation``'s -- the digests the
    worker records were verified against and the checks the points were
    scored on -- so the record cannot quote a second reading of the same
    artifacts.
    """
    env = report.get("environment") or {}
    remote = env.get("remote")
    checks = attestation.units
    versions = _deck_engine_versions(report, results)
    return {
        "transport": "decks",
        "backend": _remote_provider(remote) or requested_backend or "klt-default",
        "requested_backend": requested_backend or "(KLT_SIM_BACKEND)",
        "submission": "klt sim deck-list request, one deck per PVT point",
        "klt_status": str(report.get("status")),
        "klt_version": env.get("klt_version"),
        "engine": env.get("engine"),
        "engine_version": ", ".join(sorted({str(version or "unknown") for version in versions.values()})),
        "pdk": {
            "name": pdk.variant,
            "version": f"open_pdks {pdk.version}",
            "source": pdk.discovery,
        },
        "staged_models": [
            {"name": name, "sha256": digest} for name, digest in attestation.staged.items()
        ],
        "request_sha256": build.request_sha256,
        "submission_sha256": build.submission_sha256(attestation.staged),
        "remote": remote,
        "units": {
            "decks": len(build.decks),
            "reported": len(checks),
            "with_transcript": sum(1 for c in checks.values() if c.transcript),
            "deck_sha256_match": sum(1 for c in checks.values() if c.deck_sha256_match),
            "worker_record": sum(c.worker_key_present for c in checks.values()),
            "worker_record_match": sum(c.worker_error is None for c in checks.values()),
        },
    }


def deck_toolchain_drifts(
    report: dict, pins: dict, results: list[PointResult] | None = None,
) -> list[toolchain_mod.Drift]:
    """Check each scored corner's engine. klt's report banner describes only one unit."""
    engine_pin = {"ngspice_min_major": pins.get("ngspice_min_major")}
    drifts = []
    for source, version in _deck_engine_versions(report, results).items():
        banner = f"ngspice-{version}" if version else ""
        for drift in toolchain_mod.check("", banner, "", pins=engine_pin):
            drifts.append(replace(drift, detail=f"{source}: {drift.detail}"))
    return drifts
