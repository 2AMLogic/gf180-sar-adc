"""Summaries, spec checks, and append-only evidence records.

The output format here is the one ratified in ``sim/README.md``: a run
produces a Markdown summary record at

    sim/<experiment-slug>/records/<record-id>.md

alongside a frozen netlist at ``netlist-snapshots/<record-id>.spice`` and the
raw per-corner ngspice logs at ``corners/<record-id>/<corner-id>.log``.

``<record-id>`` is ``<YYYYMMDD>-<HHMMSS>-<short-git-sha>``.

CLAUDE.md and ``sim/README.md``: "sim/ results are append-only evidence."
This module never overwrites an existing record -- on a collision it mints a
new (still conforming) record-id rather than clobbering, and corrections are
expected to reference the prior record via ``Supersedes``. Deleting evidence
is a human decision, not a script's.

Divergence from upstream gf180-bandgap: :func:`axis_sensitivity` and the
``*_spread_pct_by_axis`` checks. Upstream's grid-wide ``min_spread_pct``
only asserts that a measurement moved *somewhere* across the grid -- it
passes happily when the temperature axis moves and the process axis is stuck
on typical, which is precisely the silent failure this repo cannot afford.
Per-axis sensitivity pins each of process / temperature / supply separately.

A record is public and permanent, so it identifies the environment and never
the author or the machine (#1252, ``sim/README.md`` "Environment
provenance"): the host is a pseudonymous id from ``klt env-provenance``, the
author slot names the entry point, and a PDK is known by variant, revision
and installer bundle -- never by where it is installed. The writers outside
the harness render from the same block through :func:`klt_env_provenance`,
:func:`host_id_text`, :func:`pdk_location_text` and :func:`provenance_line`
(#1255).
"""

from __future__ import annotations

import datetime as _dt
import json
import shlex
import shutil
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

from . import HARNESS_VERSION, UPSTREAM_PATTERN
from . import batch as batch_mod
from .corners import (
    DEFAULT_SUPPLY_TOLERANCE,
    DEFAULT_TEMPERATURES_C,
    PvtPoint,
)
from .evidence import Extensions
from .pdk import STORE_MARKER, Pdk, discovery_method, marker_place
from .runner import PointResult
from .testbench import AXES, Testbench

#: Subdirectories of ``sim/<experiment-slug>/`` defined by ``sim/README.md``.
TESTBENCH_DIR = "testbench"
SNAPSHOT_DIR = "netlist-snapshots"
CORNERS_DIR = "corners"
RECORDS_DIR = "records"

#: What the **Timestamp / author** field names as the record's author: the
#: entry point that wrote it. Never the OS login of the account that ran it
#: (#1252) -- the commit that adds the record carries authorship once.
RECORD_AUTHOR = "sim/run_corners.py"

#: The ``klt`` verb a record's public environment provenance comes from
#: (klayout-tools ``docs/cli/env-provenance.md``): a pseudonymous host id,
#: the OS, the tool versions, and every path normalised to ``{path, scope}``
#: so an external one is ``null``. It refuses to emit a payload carrying a
#: local identifier, which is what makes the hygiene rule a mechanism.
ENV_PROVENANCE_VERB = ("env-provenance", "emit", "--format", "json")

#: Bounds a hung ``klt env-provenance emit``; the verb takes well under a second.
ENV_PROVENANCE_TIMEOUT_S = 60

#: Minimum number of distinct process corners for the matrix to count as
#: "full" without a written justification.
MIN_PROCESS_CORNERS = 3

#: How each axis slices the grid: the axis varies *within* a group, and the
#: other two axes are held fixed to form the group key.
_AXIS_GROUP_KEY = {
    "process": lambda p: (p["temp_c"], p["vdd"]),
    "temperature": lambda p: (p["corner"], p["vdd"]),
    "supply": lambda p: (p["corner"], p["temp_c"]),
}
_AXIS_LEVEL = {
    "process": lambda p: p["corner"],
    "temperature": lambda p: p["temp_c"],
    "supply": lambda p: p["vdd"],
}


def _git(*args: str, cwd: Path) -> str:
    try:
        out = subprocess.run(
            ["git", *args], cwd=cwd, capture_output=True, text=True, check=False
        )
        return out.stdout.strip()
    except OSError:  # pragma: no cover - git always present in this repo
        return ""


def git_provenance(repo_root: Path) -> dict:
    commit = _git("rev-parse", "HEAD", cwd=repo_root)
    dirty = bool(_git("status", "--porcelain", cwd=repo_root))
    return {
        "commit": commit or "unknown",
        "short": (commit[:7] if commit else "unknown"),
        "branch": _git("rev-parse", "--abbrev-ref", "HEAD", cwd=repo_root) or "unknown",
        "dirty": dirty,
    }


def _is_env_provenance(payload) -> bool:
    return (
        isinstance(payload, dict)
        and isinstance(payload.get("host_id"), str)
        and isinstance(payload.get("os"), dict)
        and isinstance(payload.get("paths"), dict)
    )


def klt_env_provenance(
    klt_cmd: str = batch_mod.KLT,
    repo_root: Path | None = None,
    paths: dict[str, Path] | None = None,
    run=subprocess.run,
    which=shutil.which,
) -> tuple[dict | None, str]:
    """The public environment block for a record, from ``klt env-provenance emit``.

    This is the one source of a record's host identity (#1252). The harness
    reads no hostname, login or home directory itself; it asks ``klt`` for
    the block it is documented to emit -- a pseudonymous ``host-<8hex>``, the
    OS, the ``klt`` / klayout / python versions and, per ``paths`` entry, a
    ``{path, scope}`` with an external path as ``null``. ``paths`` maps a
    label to a path the record should locate (``{"pdk": pdk.path}``); the
    repo root is ``repo_root``, the one the record's git provenance uses.

    ``klt_cmd`` is ``--klt-cmd`` and may be several words. Returns
    ``(payload, "")``, or ``(None, reason)`` when the block could not be
    collected: no ``klt`` on PATH, a ``klt`` without the verb, a refusal, a
    hang, or output that is not the block. The caller records the reason; it
    never falls back to the local identifiers -- the failure mode is losing
    the host id, never leaking the host.
    """
    verb = "`klt env-provenance emit`"
    argv = shlex.split(klt_cmd)
    if not argv or not which(argv[0]):
        return None, "`klt` is not on PATH"
    cmd = [*argv, *ENV_PROVENANCE_VERB]
    for label, path in (paths or {}).items():
        cmd += ["--path", f"{label}={path}"]
    try:
        proc = run(
            cmd,
            cwd=None if repo_root is None else str(repo_root),
            capture_output=True,
            text=True,
            check=False,
            timeout=ENV_PROVENANCE_TIMEOUT_S,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return None, f"{verb} did not run ({type(exc).__name__})"
    if proc.returncode != 0:
        return None, f"{verb} exited {proc.returncode}"
    try:
        payload = json.loads(proc.stdout)
    except ValueError:
        payload = None
    if not _is_env_provenance(payload):
        return None, f"{verb} printed no environment-provenance object"
    return payload, ""


def format_record_id(short_sha: str, when: _dt.datetime) -> str:
    """``<YYYYMMDD>-<HHMMSS>-<short-git-sha>`` -- see ``sim/README.md``.

    The git sha is the *only* provenance carried in the id; a dirty tree is
    reported inside the record body instead, so the id keeps the exact shape
    the ratified convention specifies.
    """
    return f"{when.strftime('%Y%m%d-%H%M%S')}-{short_sha}"


def allocate_record_id(
    repo_root: Path,
    records_dir: Path,
    when: _dt.datetime | None = None,
    git: dict | None = None,
    reserve_dir: Path | None = None,
) -> str:
    """Mint a fresh, unused ``<record-id>``.

    Append-only: if a record with this id already exists (same second, same
    commit) we advance the timestamp until the id is free rather than
    overwriting or inventing a non-conforming suffix.

    A record file is only written at the *end* of a run, so checking only
    ``records/<id>.md`` existence is not enough to stop two concurrent runs
    of the *same* experiment, started in the same wall-clock second, from
    minting the same id -- neither has written its record yet when the other
    allocates. When ``reserve_dir`` is given, each candidate id is reserved
    *atomically* by ``mkdir``ing ``reserve_dir / <record-id>`` (``mkdir`` is
    an atomic create-if-absent at the filesystem level, unlike an existence
    check followed by a later write); a losing concurrent caller sees
    ``FileExistsError`` and advances the timestamp exactly as it would for a
    pre-existing record. Callers should pass a scratch directory that every
    run of the experiment creates unconditionally (e.g. its ``.work``
    directory) so the reservation itself never lands in the tracked evidence
    tree.
    """
    when = when or _dt.datetime.now(_dt.timezone.utc)
    short_sha = (git or git_provenance(repo_root))["short"]
    while True:
        record_id = format_record_id(short_sha, when)
        if not (records_dir / f"{record_id}.md").exists():
            if reserve_dir is None:
                return record_id
            try:
                (reserve_dir / record_id).mkdir(parents=True)
            except FileExistsError:
                pass
            else:
                return record_id
        when += _dt.timedelta(seconds=1)


def summarize(results: list[PointResult], measure_names: list[str]) -> dict:
    """Min / max / mean / spread of each measurement across the PVT grid."""
    summary: dict[str, dict] = {}
    ok = [r for r in results if r.status == "ok"]
    for name in measure_names:
        samples = [(r.measurements[name], r.point.corner_id) for r in ok if name in r.measurements]
        if not samples:
            summary[name] = {"n": 0}
            continue
        values = [v for v, _ in samples]
        lo_value, lo_at = min(samples, key=lambda s: s[0])
        hi_value, hi_at = max(samples, key=lambda s: s[0])
        mean = sum(values) / len(values)
        spread_pct = (hi_value - lo_value) / abs(mean) * 100.0 if mean else None
        summary[name] = {
            "n": len(values),
            "min": lo_value,
            "min_at": lo_at,
            "max": hi_value,
            "max_at": hi_at,
            "mean": mean,
            "spread_pct": spread_pct,
        }
    return summary


def _spread_pct(values: list[float]) -> float | None:
    if len(values) < 2:
        return None
    mean = sum(values) / len(values)
    if not mean:
        return None
    return (max(values) - min(values)) / abs(mean) * 100.0


def axis_sensitivity(results: list[PointResult], measure_names: list[str]) -> dict:
    """Per-axis spread: does *each* PVT axis move each measurement?

    For axis ``a``, the grid is sliced into groups in which the other two
    axes are held fixed, so the only thing varying inside a group is ``a``.
    The per-group spread is then reduced two ways:

    ``min_pct``  the *weakest* slice -- "every slice of the grid moved at
                 least this much when only this axis varied". This is what a
                 ``min_spread_pct_by_axis`` floor is checked against, so a
                 single stuck slice cannot hide behind the others.
    ``max_pct``  the *strongest* slice -- what a ``max_spread_pct_by_axis``
                 stability ceiling is checked against.

    ``levels`` is how many distinct values the axis actually took. Fewer than
    two means the axis was never swept, so **nothing** about it was verified;
    that is reported as ``spread unverifiable`` rather than as a pass.
    """
    ok = [r for r in results if r.status == "ok"]
    points = [(r.point.as_dict(), r.measurements) for r in ok]

    out: dict[str, dict] = {}
    for name in measure_names:
        per_axis: dict[str, dict] = {}
        rows = [(p, m[name]) for p, m in points if name in m]
        for axis in AXES:
            levels = {_AXIS_LEVEL[axis](p) for p, _ in rows}
            groups: dict[tuple, list[float]] = defaultdict(list)
            for point, value in rows:
                groups[_AXIS_GROUP_KEY[axis](point)].append(value)
            spreads = [s for s in (_spread_pct(v) for v in groups.values()) if s is not None]
            per_axis[axis] = {
                "levels": len(levels),
                "groups": len(groups),
                "min_pct": min(spreads) if spreads else None,
                "max_pct": max(spreads) if spreads else None,
            }
        out[name] = per_axis
    return out


def evaluate_checks(
    checks: dict[str, dict],
    results: list[PointResult],
    summary: dict,
    sensitivity: dict | None = None,
    allow_unswept_axes: bool = False,
) -> list[dict]:
    """Return a list of check failures (empty list == everything passed).

    ``allow_unswept_axes`` downgrades "this axis was never swept, so its
    sensitivity is unverifiable" from a failure to a silent skip. It is only
    ever set for runs that are already declared non-evidence (``--no-write``)
    or that carry a written subset justification, so a *recorded* run can
    never quietly skip an axis check.
    """
    sensitivity = sensitivity or {}
    failures: list[dict] = []
    for name, spec in checks.items():
        low = spec.get("min")
        high = spec.get("max")
        if low is not None or high is not None:
            for result in results:
                if result.status != "ok" or name not in result.measurements:
                    continue
                value = result.measurements[name]
                if low is not None and value < low:
                    failures.append(
                        {
                            "measurement": name,
                            "kind": "min",
                            "limit": low,
                            "value": value,
                            "at": result.point.corner_id,
                        }
                    )
                if high is not None and value > high:
                    failures.append(
                        {
                            "measurement": name,
                            "kind": "max",
                            "limit": high,
                            "value": value,
                            "at": result.point.corner_id,
                        }
                    )
        # Grid-level spread checks. max_spread_pct is the usual "this must be
        # stable over PVT" assertion; min_spread_pct is its inverse and exists
        # to prove the harness is actually *moving* the corner -- a measurement
        # that is supposed to be strongly PVT-sensitive but comes back flat
        # means .temp / .lib never took effect.
        for kind, limit in (
            ("max_spread_pct", spec.get("max_spread_pct")),
            ("min_spread_pct", spec.get("min_spread_pct")),
        ):
            if limit is None:
                continue
            observed = (summary.get(name) or {}).get("spread_pct")
            violated = (
                observed is None
                or (kind == "max_spread_pct" and observed > limit)
                or (kind == "min_spread_pct" and observed < limit)
            )
            if violated:
                failures.append(
                    {
                        "measurement": name,
                        "kind": kind,
                        "limit": limit,
                        "value": observed,
                        "at": "grid",
                    }
                )

        # Per-axis sensitivity. This is the guard against the *silent* failure
        # mode: a runner that appears to sweep PVT but pins one axis. A
        # grid-wide min_spread_pct passes as long as SOMETHING moved; these
        # require the named axis specifically to have moved.
        for kind, key, reduce_key in (
            ("min_spread_pct_by_axis", "min_spread_pct_by_axis", "min_pct"),
            ("max_spread_pct_by_axis", "max_spread_pct_by_axis", "max_pct"),
        ):
            for axis, limit in (spec.get(key) or {}).items():
                stats = (sensitivity.get(name) or {}).get(axis) or {}
                if stats.get("levels", 0) < 2:
                    if allow_unswept_axes:
                        continue
                    failures.append(
                        {
                            "measurement": name,
                            "kind": kind,
                            "axis": axis,
                            "limit": limit,
                            "value": None,
                            "at": f"axis:{axis}",
                            "note": "axis was never swept — sensitivity unverifiable",
                        }
                    )
                    continue
                observed = stats.get(reduce_key)
                violated = (
                    observed is None
                    or (kind == "min_spread_pct_by_axis" and observed < limit)
                    or (kind == "max_spread_pct_by_axis" and observed > limit)
                )
                if violated:
                    failures.append(
                        {
                            "measurement": name,
                            "kind": kind,
                            "axis": axis,
                            "limit": limit,
                            "value": observed,
                            "at": f"axis:{axis}",
                        }
                    )
    return failures


def environment(
    pdk: Pdk,
    ngspice: str,
    repo_root: Path,
    git: dict | None = None,
    toolchain: dict | None = None,
    ngspice_banner: str = "",
    installer_tools: dict | None = None,
    env_provenance: dict | None = None,
    env_provenance_error: str = "",
) -> dict:
    """Reproducibility provenance for the record.

    ``git`` should be sampled *before* the run starts. The harness writes its
    own per-corner logs into the tracked evidence tree, so sampling afterwards
    would report every record as taken against a dirty tree.

    ``toolchain`` is :func:`harness.toolchain.summary` — whether the versions
    that produced this record satisfied the repo's pins. Recording only what
    was *found* would leave a reader unable to tell a pinned run from a
    deliberately-drifted one.

    ``installer_tools`` is :func:`harness.pdk.installer_tools`, collected by
    the caller on the host that composed the decks; ``None`` when it was not
    collected, which is not the same as "nothing is on PATH".

    ``env_provenance`` is :func:`klt_env_provenance`'s payload, likewise
    collected by the caller on that host, with ``env_provenance_error`` the
    reason when it is ``None``. It is the only host identity a record
    carries (#1252): nothing here reads the hostname, the login or the
    platform string, and :meth:`Pdk.provenance` carries no path.
    """
    return {
        "harness_version": HARNESS_VERSION,
        "harness_upstream": UPSTREAM_PATTERN,
        "ngspice": ngspice,
        # Full `ngspice --version` output of the process that launched the run;
        # "" when not collected (batch route, or a failed version command).
        "ngspice_banner": ngspice_banner,
        "python": sys.version.split()[0],
        "pdk": pdk.provenance(),
        "installer_tools": installer_tools,
        "env_provenance": env_provenance,
        "env_provenance_error": env_provenance_error,
        "git": git if git is not None else git_provenance(repo_root),
        "toolchain": toolchain or {},
    }


def front_end_mode(results: list[PointResult]) -> dict:
    """What the points' own output says about ngspice's front-end mode.

    Observed, never assumed: a point with no note (timeout, batch point with no
    log, or a log lacking the line) contributes nothing, and a missing note is
    never read as "no compatibility mode". ``status`` is ``uniform`` (one note
    across every observed point), ``inconsistent`` (more than one), or
    ``unavailable`` (none observed). ``notes`` maps each note to the corner ids
    that printed it. The init file that supplied the mode is not identified.
    """
    notes: dict[str, list[str]] = {}
    for r in results:
        note = getattr(r, "compat_note", "")
        if note:
            notes.setdefault(note, []).append(r.point.corner_id)
    unobserved = sum(1 for r in results if not getattr(r, "compat_note", ""))
    status = "unavailable" if not notes else ("uniform" if len(notes) == 1 else "inconsistent")
    return {"status": status, "notes": notes, "points_without_note": unobserved}


def _front_end_mode_lines(env: dict) -> list[str]:
    fem = env.get("front_end_mode")
    if not fem:  # older record, or built before this field existed
        return ["- ngspice front-end mode: not recorded (record predates this field)"]
    notes = fem.get("notes") or {}
    missing = fem.get("points_without_note", 0)
    if fem.get("status") == "unavailable":
        return [
            "- ngspice front-end mode: **unavailable** — no point's output carried a "
            "compatibility note (timeout, batch point without a log, or note absent); "
            "this is not evidence of \"no compatibility mode\""
        ]
    lines = []
    if fem.get("status") == "uniform":
        ((note, corners),) = notes.items()
        lines.append(
            f"- ngspice front-end mode (observed in point output): `{note}` "
            f"({len(corners)} point(s); first: `{corners[0]}`)"
        )
    else:
        lines.append("- ngspice front-end mode: **inconsistent across points**:")
        for note, corners in notes.items():
            lines.append(f"  - `{note}`: {', '.join(f'`{c}`' for c in corners)}")
    if missing:
        lines.append(f"  - {missing} point(s) printed no note (not counted above)")
    lines.append("  - the init file (spinit / .spiceinit) supplying it is not identified")
    return lines


def path_text(entry) -> str:
    """One ``{path, scope}`` entry of ``klt env-provenance`` as a record spells it.

    The same three outcomes as klt's own text rendering: the repo-relative
    path; ``<outside repo>`` (an external path is ``null`` in the payload, so
    the absolute path does not exist to be printed); ``<unresolved>``.
    """
    if not isinstance(entry, dict):
        return "<unresolved>"
    if entry.get("scope") == "repo" and entry.get("path") is not None:
        return str(entry["path"])
    if entry.get("scope") == "external":
        return "<outside repo>"
    return "<unresolved>"


def os_text(prov: dict) -> str:
    """The block's ``os`` as a record spells it: ``Linux x86_64, release …``."""
    os_block = prov.get("os") or {}
    parts = [str(os_block[key]) for key in ("system", "machine") if os_block.get(key) is not None]
    text = " ".join(parts) or "unknown OS"
    if os_block.get("release") is not None:
        text += f", release {os_block['release']}"
    return text


def host_id_text(prov: dict | None, error: str = "") -> str:
    """The ``host id`` value: the klt block's, or why there is none.

    ``prov`` is :func:`klt_env_provenance`'s payload and ``error`` the reason
    it is ``None``. The record writers outside the harness render their host
    from these same two arguments (#1255), so one wording serves every record.
    """
    if prov:
        return f"`{prov['host_id']}` ({os_text(prov)})"
    return f"not collected ({error})" if error else "not collected"


def pdk_location_text(prov: dict | None, error: str = "") -> str:
    """Where the PDK install sits, per the klt block -- never its path."""
    if not prov:
        return f"not collected ({error})" if error else "not collected"
    return f"`{path_text((prov.get('paths') or {}).get('pdk'))}`"


def provenance_line(prov: dict) -> str:
    """The ``Environment provenance`` line: the block's schema and the tool
    versions it carries."""
    return (
        "- Environment provenance: `klt env-provenance` schema "
        f"{prov.get('schema_version', 'unknown')} — python "
        f"{prov.get('python_version', 'unknown')}, klt "
        f"`{prov.get('klt_version', 'unknown')}` "
        f"(klayout {prov.get('klayout_version') or 'unknown'})"
    )


def _host_id_text(env: dict) -> str:
    """The ``host id`` value of a harness record's Environment section."""
    if "env_provenance" not in env:
        return "not recorded (record predates this field)"
    return host_id_text(env.get("env_provenance"), env.get("env_provenance_error") or "")


def _pdk_location_text(env: dict) -> str:
    prov = env.get("env_provenance")
    if not prov:
        return "not collected" if "env_provenance" in env else "not recorded"
    return pdk_location_text(prov)


def _launcher_lines(env: dict) -> list[str]:
    """Who ran the harness: a pseudonymous host id, never a hostname (#1252).

    The id and the OS come from ``klt env-provenance emit`` on the host that
    ran the harness, which for a batch run is the *launcher* -- the line
    under it says so, because the points ran on a worker whose identity klt
    does not report here. Nothing is collected locally.
    """
    execution = env.get("execution")
    label = "launcher host id" if execution else "host id"
    lines = [f"- {label}: {_host_id_text(env)}"]
    if execution:
        lines.append(
            "  - the above describes the launching host, not the batch worker; "
            "the worker's host id is unavailable unless listed under 'Executed via'"
        )
    prov = env.get("env_provenance")
    if prov:
        lines.append(provenance_line(prov))
    banner = env.get("ngspice_banner") or ""
    if not execution:
        if banner:
            safe = banner.replace("```", "` ` `")
            lines += ["- ngspice `--version` output (verbatim):", "", "  ```text"]
            lines += [f"  {ln}" if ln else "" for ln in safe.splitlines()]
            lines += ["  ```", ""]
        else:
            lines.append("- ngspice `--version` full output: unavailable")
    return lines


def _installer_lines(pdk: dict, env: dict) -> list[str]:
    installer = pdk.get("installer")
    if not installer:
        return ["- PDK installer: not recorded (record predates this field)"]
    lines: list[str] = []
    if installer.get("kind") == "pdk-store":
        # A record built before #1252 carries the marker's absolute path in
        # `marker`; it is left out, never printed. Today the value is the
        # marker's place relative to the variant directory.
        place = marker_place(str(installer.get("marker")))
        marker = f"store marker `{STORE_MARKER}`" + (f" {place}" if place else "")
        lines.append(
            "- PDK installer: PDK store "
            f"(via `{installer.get('via')}`), bundle sha256 `{installer.get('bundle_sha256')}`, "
            f"synced `{installer.get('synced')}`; {marker}"
        )
        lines.append(
            "  - the tree was placed by the store's sync, "
            "so no installer-tool version applies to it"
        )
    else:
        # Before #1252, even an unreadable marker's absolute path was in the reason.
        reason = installer.get("reason") if "env_provenance" in env else None
        lines.append("- PDK installer: **unrecorded**" + (f" — {reason}" if reason else ""))
    who = "launcher" if env.get("execution") else "host"
    tools = env.get("installer_tools")
    if tools is None:
        lines.append(f"- `ciel` on the {who} PATH: not collected")
        return lines
    version = tools.get("ciel")
    if version is None:
        lines.append(f"- `ciel` on the {who} PATH: not found")
    elif version == "unavailable":
        lines.append(
            f"- `ciel` on the {who} PATH: on PATH, but `ciel --version` gave no version"
        )
    else:
        shown = str(version).replace("`", "'")
        lines.append(
            f"- `ciel` on the {who} PATH: `{shown}` (present now; "
            "it is not proof that it placed the tree)"
        )
    return lines


def matrix_conformance(tb: Testbench, points: list[PvtPoint]) -> dict:
    """Is this run the full PVT matrix CLAUDE.md mandates, or a subset?

    ``sim/README.md`` requires every record's *Corner matrix run* field to be
    the full matrix (-40/27/125 C, +/-10 % supply, process corners) "unless the
    record states why a subset was used". This returns what is missing so the
    CLI can insist on a written justification instead of quietly recording a
    thinner run.
    """
    temps = {round(p.temp_c, 6) for p in points}
    supplies = {round(p.vdd, 6) for p in points}
    process = {p.corner.name for p in points}

    required_temps = {round(t, 6) for t in DEFAULT_TEMPERATURES_C}
    nominal = tb.nominal_supply_v
    required_supplies = {
        round(nominal * (1.0 - DEFAULT_SUPPLY_TOLERANCE), 6),
        round(nominal, 6),
        round(nominal * (1.0 + DEFAULT_SUPPLY_TOLERANCE), 6),
    }

    missing: list[str] = []
    if not required_temps <= temps:
        missing.append(
            "temperature: missing "
            + ", ".join(f"{t:g} C" for t in sorted(required_temps - temps))
        )
    if not required_supplies <= supplies:
        missing.append(
            "supply: missing "
            + ", ".join(f"{v:.2f} V" for v in sorted(required_supplies - supplies))
        )
    if len(process) < MIN_PROCESS_CORNERS:
        missing.append(
            f"process: only {len(process)} corner(s) "
            f"({', '.join(sorted(process))}); at least {MIN_PROCESS_CORNERS} expected"
        )

    return {"full": not missing, "missing": missing}


def build_record(
    tb: Testbench,
    pdk: Pdk,
    points: list[PvtPoint],
    results: list[PointResult],
    ngspice: str,
    repo_root: Path,
    record_id: str,
    started_utc: str,
    wall_seconds: float,
    claim: str = "",
    supersedes: str = "",
    subset_reason: str = "",
    git: dict | None = None,
    extensions: Extensions | None = None,
    allow_unswept_axes: bool = False,
    toolchain: dict | None = None,
    execution: dict | None = None,
    ngspice_banner: str = "",
    installer_tools: dict | None = None,
    env_provenance: dict | None = None,
    env_provenance_error: str = "",
) -> dict:
    measure_names = list(tb.measure)
    summary = summarize(results, measure_names)
    sensitivity = axis_sensitivity(results, measure_names)
    failures = evaluate_checks(
        tb.checks, results, summary, sensitivity, allow_unswept_axes=allow_unswept_axes
    )
    n_ok = sum(1 for r in results if r.status == "ok")
    extensions = extensions if extensions is not None else tb.evidence

    # A record in which no point reached `ok` measured nothing, so it cannot
    # replace a record that did -- `sim/` is append-only, and a measurement-free
    # chain tip is permanent once committed (#755). Withhold the pointer and
    # keep the requested id in its own field so the attempt stays auditable.
    supersedes_withheld = ""
    if supersedes and n_ok == 0:
        supersedes_withheld = supersedes
        supersedes = ""

    if n_ok != len(results):
        status = "error"
    elif failures:
        status = "fail"
    else:
        status = "pass"

    corners = []
    seen = set()
    for point in points:
        if point.corner.name not in seen:
            seen.add(point.corner.name)
            corners.append(
                {
                    "name": point.corner.name,
                    "sections": list(point.corner.sections),
                    "description": point.corner.description,
                }
            )

    environ = environment(
        pdk,
        ngspice,
        repo_root,
        git,
        toolchain,
        ngspice_banner,
        installer_tools,
        env_provenance,
        env_provenance_error,
    )
    environ["front_end_mode"] = front_end_mode(results)
    if execution:
        # Only present for a grid that ran through `klt sim` (sim/README.md
        # 'Batch backend'); a locally-run record has no such key.
        environ["execution"] = execution

    return {
        "record_id": record_id,
        "experiment": tb.experiment,
        "status": status,
        "started_utc": started_utc,
        "wall_seconds": round(wall_seconds, 2),
        "claim": claim or tb.claim,
        "supersedes": supersedes,
        "supersedes_withheld": supersedes_withheld,
        "statistical_convention": extensions.statistical_convention,
        "subset_reason": subset_reason,
        "matrix": matrix_conformance(tb, points),
        "testbench": tb.provenance(),
        "environment": environ,
        "evidence": extensions.as_dict(),
        "grid": {
            "corners": corners,
            "temperatures_c": sorted({p.temp_c for p in points}),
            "supplies_v": sorted({p.vdd for p in points}),
            "points": len(points),
            "points_ok": n_ok,
        },
        "measure": dict(tb.measure),
        "checks": {
            "spec": tb.checks,
            "passed": not failures,
            "failures": failures,
        },
        "summary": summary,
        "sensitivity": sensitivity,
        "points": [r.as_dict() for r in results],
    }


def _fmt(value) -> str:
    """Human-readable scalar for the Markdown record."""
    if value is None:
        return "n/a"
    if isinstance(value, float):
        if value != 0 and (abs(value) < 1e-3 or abs(value) >= 1e5):
            return f"{value:.6e}"
        return f"{value:.6g}"
    return str(value)


def describe_failure(failure: dict) -> str:
    """One-line, human-readable rendering of a check failure."""
    axis = failure.get("axis")
    where = f" on the {axis} axis" if axis else ""
    note = failure.get("note")
    if note:
        return f"{failure['measurement']} {failure['kind']}{where}: {note}"
    return (
        f"{failure['measurement']} {failure['kind']}{where}="
        f"{_fmt(failure['limit'])} (got {_fmt(failure['value'])})"
    )


def _toolchain_banner(toolchain: dict) -> list[str]:
    """Lead the record with a warning when its toolchain was not the pinned one.

    A drifted run is only reachable via ``--allow-toolchain-drift``, but once
    the record is written nothing about the numbers themselves says so. The
    banner is what stops a later reader from comparing it against pinned
    records as if it were one.
    """
    if not toolchain or toolchain.get("conforms", True):
        return []
    drifts = toolchain.get("drift") or []
    lines = [
        "> **⚠ Toolchain drift — not comparable with pinned records.** This run was",
        "> taken with `--allow-toolchain-drift`; the tools below did not match",
        "> `sim/toolchain.json` / `docs/environment-setup.md` §1:",
        ">",
    ]
    for drift in drifts:
        lines.append(
            f"> - `{drift.get('tool')}`: {drift.get('detail')} "
            f"(pinned `{drift.get('pinned')}`, found `{drift.get('found')}`)"
        )
    lines.append("")
    return lines


def _toolchain_lines(toolchain: dict) -> list[str]:
    """The Environment-section line describing pin conformance."""
    if not toolchain or not toolchain.get("pinned"):
        return ["- Toolchain pins: none configured (`sim/toolchain.json` absent or empty)"]
    pins = toolchain.get("pins") or {}
    rendered = ", ".join(f"{k}={v}" for k, v in pins.items())
    if toolchain.get("conforms"):
        return [f"- Toolchain pins: **satisfied** ({rendered})"]
    drifts = "; ".join(
        f"{d.get('tool')} pinned {d.get('pinned')}, found {d.get('found')}"
        for d in (toolchain.get("drift") or [])
    )
    return [
        f"- Toolchain pins: **DRIFTED** ({rendered}) — {drifts}. "
        "Recorded under `--allow-toolchain-drift`; see the banner at the top of "
        "this record."
    ]


class RecordExists(RuntimeError):
    """Refused to overwrite an existing append-only record."""


def write_netlist_snapshot(
    tb: Testbench, experiment_dir: Path, record_id: str, out_dir: Path | None = None
) -> Path:
    """Freeze the DUT netlist for this record.

    ``sim/README.md``: ``netlist-snapshots/<record-id>.spice`` is "the frozen
    DUT netlist used for this record", so later edits to ``testbench/`` never
    change what an existing record refers to. ``out_dir`` stages the file
    elsewhere (the git-ignored stage tree) while the header still names the
    source relative to ``experiment_dir``.
    """
    out_dir = out_dir or experiment_dir / SNAPSHOT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{record_id}.spice"
    if path.exists():
        raise RecordExists(f"{path} already exists; append-only evidence is never rewritten")
    header = "\n".join(
        [
            f"* Frozen netlist snapshot for record {record_id}",
            f"* source     : {tb.netlist.relative_to(experiment_dir.parent.parent)}",
            f"* sha256     : {tb.netlist_sha256}",
            "* This is a verbatim copy taken at record time. Do not edit.",
            "",
        ]
    )
    path.write_text(header + tb.netlist.read_text())
    return path


def _corner_matrix_lines(record: dict) -> list[str]:
    grid = record["grid"]
    lines = [
        "- **Corner matrix run**:",
        "  - Process: " + ", ".join(c["name"] for c in grid["corners"]),
        "  - Temperature: " + ", ".join(f"{t:g} °C" for t in grid["temperatures_c"]),
        "  - Supply: " + ", ".join(f"{v:.2f} V" for v in grid["supplies_v"]),
        f"  - {grid['points']} point full-factorial grid "
        f"(process × temperature × supply), {grid['points_ok']} completed",
    ]
    if record["matrix"]["full"]:
        lines.append(
            "  - Full PVT matrix per CLAUDE.md (−40/27/125 °C, ±10 % supply, "
            "process corners)."
        )
    else:
        lines.append("  - **Subset of the mandated PVT matrix.** Gaps: "
                     + "; ".join(record["matrix"]["missing"]) + ".")
        lines.append("  - Justification: " + (record["subset_reason"] or "(none given)"))
    return lines


def _sensitivity_lines(record: dict) -> list[str]:
    """The per-axis corner-sensitivity table.

    Present on every record, checked or not: it is the reader's evidence that
    the PVT axes actually moved the circuit in *this* run, rather than a
    claim that the harness swept them.
    """
    lines = [
        "",
        "  Per-axis corner sensitivity (spread observed when only that axis varies,",
        "  weakest → strongest slice of the grid):",
        "",
        "  | measurement | process | temperature | supply |",
        "  |---|---|---|---|",
    ]
    for name, axes in record["sensitivity"].items():
        cells = []
        for axis in AXES:
            stats = axes.get(axis) or {}
            if stats.get("levels", 0) < 2:
                cells.append("not swept")
            elif stats.get("min_pct") is None:
                cells.append("n/a")
            else:
                cells.append(f"{_fmt(stats['min_pct'])} … {_fmt(stats['max_pct'])} %")
        lines.append(f"  | `{name}` | " + " | ".join(cells) + " |")
    return lines


def _result_lines(record: dict) -> list[str]:
    measure_names = list(record["measure"])
    characterization = record["evidence"].get("record_kind") == "characterization"
    failures_at: dict[str, list[str]] = {}
    for failure in record["checks"]["failures"]:
        failures_at.setdefault(failure["at"], []).append(describe_failure(failure))

    heading = "Measured value(s)" if characterization else "Result"
    lines = [f"- **{heading}**:", ""]
    lines.append("  | corner-id | " + " | ".join(measure_names) + " | pass/fail |")
    lines.append("  |---|" + "---|" * (len(measure_names) + 1))
    for point in record["points"]:
        problems = failures_at.get(point["corner_id"], [])
        if point["status"] != "ok":
            # A point that did not complete prints no value. Whatever ngspice
            # parsed before it stopped was measured over truncated data, and a
            # number in a measurement column reads as a result (issue #1291);
            # the parsed values stay in the record's `points` data for a reader
            # who wants them, and in the log.
            cells = ["n/a"] * len(measure_names)
            verdict = f"ERROR — {point.get('message', point['status'])}"
        else:
            cells = [_fmt(point["measurements"].get(name)) for name in measure_names]
            if problems:
                verdict = "FAIL — " + "; ".join(problems)
            else:
                verdict = "PASS"
        lines.append(f"  | `{point['corner_id']}` | " + " | ".join(cells) + f" | {verdict} |")

    grid_failures = failures_at.get("grid", [])
    axis_failures = [
        describe_failure(f)
        for f in record["checks"]["failures"]
        if str(f.get("at", "")).startswith("axis:")
    ]
    if grid_failures:
        lines.append("")
        lines.append("  Grid-level check failures: " + "; ".join(grid_failures) + ".")
    if axis_failures:
        lines.append("")
        lines.append(
            "  **Per-axis sensitivity failures** (the corner runner did not demonstrably "
            "move this axis): " + "; ".join(axis_failures) + "."
        )

    lines.append("")
    lines.append("  Spread across the grid:")
    lines.append("")
    lines.append("  | measurement | min | max | mean | spread % | limits |")
    lines.append("  |---|---|---|---|---|---|")
    for name, stats in record["summary"].items():
        spec = record["checks"]["spec"].get(name, {})
        limit_bits = [
            f"{key}={_fmt(spec[key])}"
            for key in ("min", "max", "max_spread_pct", "min_spread_pct")
            if key in spec
        ]
        for key in ("min_spread_pct_by_axis", "max_spread_pct_by_axis"):
            for axis, limit in (spec.get(key) or {}).items():
                limit_bits.append(f"{key}[{axis}]={_fmt(limit)}")
        limits = ", ".join(limit_bits) or "—"
        if not stats.get("n"):
            lines.append(f"  | `{name}` | no data | | | | {limits} |")
            continue
        lines.append(
            f"  | `{name}` | {_fmt(stats['min'])} (`{stats['min_at']}`) "
            f"| {_fmt(stats['max'])} (`{stats['max_at']}`) "
            f"| {_fmt(stats['mean'])} | {_fmt(stats['spread_pct'])} | {limits} |"
        )

    lines += _sensitivity_lines(record)

    verdict = {"pass": "PASS", "fail": "FAIL", "error": "ERROR"}[record["status"]]
    lines.append("")
    if characterization:
        lines.append(
            f"  - **Overall: {verdict}** (characterization record — the verdict is the "
            "harness's own sanity/sensitivity checks, not a spec pass/fail; see "
            "`sim/README.md` § Characterization-record variant)"
        )
    else:
        lines.append(f"  - **Overall: {verdict}**")
    return lines


def _fleet_job_lines(remote, prefix: str) -> list[str]:
    """One line per batch job behind this request.

    A request klt split into shard jobs reports ``remote.fleet`` as a list and
    carries no job identity at the top level; a single job is reported flat.
    :func:`harness.batch.fleet_blocks` normalises both, so a split run names
    every job it ran on instead of printing ``None``.
    """
    return [
        f"{prefix}fleet job `{block.get('job_id')}` on {block.get('instance_type')} "
        f"({block.get('availability_zone')}, {block.get('lifecycle')}), "
        f"runner klt {block.get('runner_klt_version')} "
        f"[{block.get('runner_compatibility')}], state {block.get('state')}"
        for block in batch_mod.fleet_blocks(remote)
    ]


def _execution_lines(execution: dict | None) -> list[str]:
    """Where the points actually ran, for a grid executed through ``klt sim``."""
    if not execution:
        return []
    if execution.get("transport") == "decks":
        return _deck_execution_lines(execution)
    remote = execution.get("remote") or {}
    pdk = execution.get("pdk") or {}
    lines = [
        f"- Executed via: `klt sim` backend `{execution.get('backend')}` "
        f"(requested: {execution.get('requested_backend')}), klt "
        f"{execution.get('klt_version')}, engine {execution.get('engine')} "
        f"{execution.get('engine_version')}; klt status `{execution.get('klt_status')}`",
    ]
    requests = execution.get("requests")
    if remote and not requests:
        lines += _fleet_job_lines(remote, "  - ")
    lines.append(
        f"  - runner PDK as reported by klt: {pdk.get('name')} {pdk.get('version')} "
        f"(source {discovery_method(pdk.get('source'))}); models library sha256 "
        f"`{execution.get('models_lib_sha256')}`"
    )
    if not requests:
        lines.append(
            f"  - generated circuit body sha256 `{execution.get('generated_body_sha256')}` "
            f"(klt netlist sha256 `{execution.get('klt_netlist_sha256')}`), "
            f"request sha256 `{execution.get('request_sha256')}`"
        )
    else:
        # One klt request per supply value (issue #505).
        lines.append(f"  - submitted as {execution.get('submission') or 'a request set'}:")
        for entry in requests:
            lines.append(
                f"    - vdd_val={entry.get('supply_v')} V: `{entry.get('request')}`, "
                f"klt status `{entry.get('klt_status')}`; generated body sha256 "
                f"`{entry.get('generated_body_sha256')}` (klt netlist sha256 "
                f"`{entry.get('klt_netlist_sha256')}`), request sha256 "
                f"`{entry.get('request_sha256')}`"
            )
            if entry.get("remote"):
                lines += _fleet_job_lines(entry["remote"], "      - ")
            if entry.get("error"):
                lines.append(f"      - **NO REPORT**: {entry['error']}")
    for caveat in execution.get("caveats") or []:
        lines.append(f"  - **CAVEAT**: {caveat}")
    return lines


def _deck_execution_lines(execution: dict) -> list[str]:
    """Deck transport: what ran is the composed decks and the staged PDK files.

    A deck report names neither a runner PDK nor a request set, so the two
    lines the corner path prints ("runner PDK as reported by klt", one entry
    per supply) would both read ``None`` here. What a deck record can state
    is stronger: the model bytes were shipped with the decks, and the
    worker's own ``unit.json`` says what it staged.
    """
    pdk = execution.get("pdk") or {}
    units = execution.get("units") or {}
    remote = execution.get("remote") or {}
    lines = [
        f"- Executed via: `klt sim` deck transport (`decks[]`) on backend "
        f"`{execution.get('backend')}` (requested: {execution.get('requested_backend')}), "
        f"klt {execution.get('klt_version')}, engine {execution.get('engine')} "
        f"{execution.get('engine_version')}; klt status `{execution.get('klt_status')}`",
    ]
    if remote:
        lines += _fleet_job_lines(remote, "  - ")
    lines += [
        f"  - PDK: {pdk.get('name')} `{pdk.get('version')}` "
        f"(source {discovery_method(pdk.get('source'))}) — "
        "the launcher's pinned install, staged with the decks: the fleet image's own "
        "PDK is not read. Staged files (sha256):",
    ]
    lines += [
        f"    - `{entry.get('name')}` `{entry.get('sha256')}`"
        for entry in execution.get("staged_models") or []
    ]
    lines += [
        f"  - one deck per PVT point ({units.get('decks')}), each the deck the local "
        "runner composes with its file references spelled relative to the staged "
        "files",
        f"  - submission sha256 `{execution.get('submission_sha256')}` covers the request, "
        "every deck and every staged file (sim/harness/README.md, \"Deck transport\"); "
        f"the request document alone is request sha256 `{execution.get('request_sha256')}`, "
        "which names the decks and files but does not cover their contents",
        f"  - {units.get('reported')} of {units.get('decks')} decks reported; "
        f"{units.get('with_transcript')} returned their engine streams, and the deck "
        f"sha256 the runner executed equals the composed one for "
        f"{units.get('deck_sha256_match')}",
        f"  - the worker's `unit.json` came back for {units.get('worker_record')} "
        "decks and confirms every staged byte for "
        f"{units.get('worker_record_match')}",
    ]
    for caveat in execution.get("caveats") or []:
        lines.append(f"  - **CAVEAT**: {caveat}")
    return lines


def _supersedes_value(record: dict) -> str:
    """The rendered `- **Supersedes**:` value.

    When `build_record` withheld the requested pointer (no point reached `ok`,
    #755) the value names the withheld id but starts with the literal
    ``(none`` -- `parse_supersedes_value` in
    `sim/tools/check_characterization_summary.py` reads that prefix as "no
    edge", so the chain tip stays on the record that actually measured the
    deck. Older records carry no `supersedes_withheld` key; `.get` keeps them
    rendering unchanged.
    """
    withheld = record.get("supersedes_withheld") or ""
    if withheld:
        return (
            "(none — no point reached ok, so this record supersedes nothing; "
            f"requested {withheld} withheld)"
        )
    return record["supersedes"] or "(none)"


def render_record(record: dict, experiment: str, manifest_rel: str | None = None) -> str:
    """Render the ratified ``records/<record-id>.md`` summary.

    Field set and order follow ``sim/README.md``: Record ID, Claim, Netlist
    provenance, Corner matrix run, Statistical convention (+ Monte Carlo
    sub-fields), the applicable ADC-specific extension fields, Result (or
    Measured value(s)), Links, Timestamp / author, Supersedes.

    ``manifest_rel`` is set for a record whose snapshot and raw logs were
    stored in the artifact store (issue #636): the Links then say so and name
    the manifest instead of pointing at committed bytes.

    What the Environment section may say about the machine is fixed by
    ``sim/README.md`` ("Environment provenance", #1252): a pseudonymous host
    id and the OS from ``klt env-provenance``, and the PDK by identity, its
    location reduced to inside/outside the repo. No hostname, no login and no
    absolute path is rendered; a record built before the rule renders without
    the keys it lacks and never from the ``host`` / ``user`` / ``pdk.path``
    it may still carry.
    """
    record_id = record["record_id"]
    env = record["environment"]
    tb = record["testbench"]
    git = env["git"]
    pdk = env["pdk"]
    extensions = Extensions(**record["evidence"])

    netlist_provenance = tb.get("netlist_provenance", "schematic")
    tb_dir = tb.get("directory", TESTBENCH_DIR)
    provenance = f"{netlist_provenance} (`sim/{experiment}/{tb_dir}/{tb['netlist']}`)"
    if git["dirty"]:
        provenance += (
            f" — **taken against a dirty working tree** at commit `{git['commit']}`; "
            "not citable as a clean-tree result"
        )

    stored_note = (
        f" (stored, not in git; manifest `{manifest_rel}`)" if manifest_rel else ""
    )
    lines = [f"# Record {record_id}", ""]
    lines += _toolchain_banner(env.get("toolchain") or {})
    lines += [
        f"- **Record ID**: {record_id}",
        f"- **Claim**: {record['claim'] or 'harness self-verification — no spec claim'}",
        f"- **Netlist provenance**: {provenance}",
    ]
    lines += _corner_matrix_lines(record)
    # The base field enters via the manifest's evidence block (`Extensions.
    # statistical_convention`, #810). Unstated, its fall-through must not
    # contradict the Monte Carlo sub-bullets rendered directly beneath it
    # (sim/README.md "Monte Carlo convention" extends this field).
    convention = record["statistical_convention"]
    if not convention:
        convention = (
            "Monte Carlo distribution claim (N samples not stated; "
            "seed handling / scope / sigma level below)"
            if extensions.has_mc
            else "N/A (corner-matrix claim, not a distribution claim)"
        )
    lines.append("- **Statistical convention**: " + convention)
    lines += extensions.render_statistical_sublines()
    lines += extensions.render_lines()
    lines += _result_lines(record)
    lines += [
        "- **Links**:",
        f"  - Testbench: `sim/{experiment}/{tb_dir}/{tb['netlist']}`, "
        f"`sim/{experiment}/{tb_dir}/tb.json`",
        f"  - Netlist snapshot: `sim/{experiment}/{SNAPSHOT_DIR}/{record_id}.spice`"
        + stored_note,
        f"  - Raw logs: `sim/{experiment}/{CORNERS_DIR}/{record_id}/`" + stored_note,
        f"- **Timestamp / author**: {record['started_utc']}, {RECORD_AUTHOR}",
        f"- **Supersedes**: {_supersedes_value(record)}",
        "",
        "## Environment",
        "",
        "Everything needed to re-run this record:",
        "",
        f"- PDK: {pdk.get('variant')} @ open_pdks `{pdk.get('open_pdks_version')}`"
        f" (found via {discovery_method(pdk.get('discovered_via'))}; install location "
        f"{_pdk_location_text(env)})",
        *_installer_lines(pdk, env),
        f"- MIM metal stack for this variant: `{pdk.get('mim_stack')}` "
        "(binds the `mim_cap_*` CDAC unit-cap aliases)",
        f"- ngspice: {env['ngspice']}",
        *_launcher_lines(env),
        *_front_end_mode_lines(env),
        *_execution_lines(env.get("execution")),
        *_toolchain_lines(env.get("toolchain") or {}),
        f"- Harness: sim/harness {env['harness_version']} "
        f"(ported from {env.get('harness_upstream', 'n/a')}), python {env['python']}",
        f"- git: `{git['commit']}` on `{git['branch']}`"
        + (" (dirty)" if git["dirty"] else " (clean)"),
        f"- Testbench netlist sha256: `{tb['netlist_sha256']}`",
        f"- Manifest sha256: `{tb['manifest_sha256']}`",
        f"- Wall time: {record['wall_seconds']} s",
        "",
        "Per-corner model sections used:",
        "",
    ]
    for corner in record["grid"]["corners"]:
        lines.append(f"- `{corner['name']}`: {' '.join(corner['sections'])}")
    lines += [
        "",
        "---",
        "",
        "Written by `sim/run_corners.py`. Append-only: never edit or delete this",
        "file — a re-run or correction mints a new record-id and points back here",
        "via **Supersedes** (see `sim/README.md`).",
        "",
    ]
    return "\n".join(lines)
