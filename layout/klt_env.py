#!/usr/bin/env python3
"""Environment probing and record plumbing shared by the `layout/` evidence
runners (`layout/{drc,erc,lvs,power}/run_*.py`).

One implementation of what the runners would otherwise fork, so an
environment problem is diagnosed identically whichever runner hits it
first and a recorded number means the same thing in every record -- a copy
in one runner is a claim about that runner only. Each helper's contract
lives beside its implementation.

One rule for accepting a `klt` (2AMLogic/klayout-tools) install: **the
pinned build and no other**. `resolve_klt` reads `klt version --format
json` and refuses any build that is not the one the flow's
`toolchain.json` pins, so a wrong tool is a tooling error (exit 1) rather
than a report that fails to match. The DRC, LVS and parasitics runners
reach it through `require_klt` (`layout/toolchain.json`); ERC and power
call it with their own pins. `toolchain_record` and
`pinned_toolchain_record` build the provenance dict each kind of record is
stamped with.

The evidence-record helpers decide what a recorded number *means* -- which
build was stamped, which commit the record claims, which bytes were
hashed, how a record is named -- and keep `layout/` evidence append-only
by refusing to overwrite an existing record slot. The generator and
`--verify` helpers back the manifests' "byte-reproducible" claim and check
a record against the committed GDS.

This module is import-only -- it runs no tool at import time and has no
side effects, so `python3 -m compileall layout` (this repo's CI) covers it
without needing `klt` installed.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Sequence

#: The pin `require_klt` enforces: the DRC, LVS and parasitics toolchain.
TOOLCHAIN_PIN_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "toolchain.json"
)

#: The working directory of every `klt` launch from a runner that gates on the
#: build, the identity probe included. One executable can load another package
#: from another directory (a relative `PYTHONPATH` entry), so probing from the
#: caller's directory would verify a build the reports do not come from.
KLT_CWD = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

EXIT_OK = 0
EXIT_TOOLING = 1
EXIT_MISMATCH = 2


class ToolingError(Exception):
    """Something about the environment, not the design under test, is
    wrong."""


def _absolute(path: str) -> str:
    """`path` anchored to the current directory, symlinks left alone.

    A relative `PATH` entry makes `shutil.which` return a relative path, which
    names a different file once a runner launches it with another `cwd`.
    """
    return os.path.join(os.getcwd(), path)


def find_klt() -> str:
    klt = shutil.which("klt")
    if klt is None:
        raise ToolingError(
            "`klt` not found on PATH. Install klayout-tools "
            "(https://github.com/2AMLogic/klayout-tools), e.g.\n"
            "    uv tool install git+https://github.com/2AMLogic/klayout-tools"
        )
    return _absolute(klt)


def load_toolchain_pin(path: str = TOOLCHAIN_PIN_PATH) -> dict:
    """Load a `toolchain.json` pin. Raises OSError/JSONDecodeError on a
    missing or malformed one -- callers treat either as a tooling error."""
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def require_klt(pin_path: str | None = None) -> tuple[str, dict]:
    """Load `layout/toolchain.json`, locate `klt`, and refuse it unless it is
    a clean build of the pinned commit (`klt_last_verified_commit`).

    Wraps `(OSError, json.JSONDecodeError)` from `load_toolchain_pin` into
    `ToolingError` so every caller reports a missing or malformed pin under
    its exit-1 tooling discipline rather than leaking an unhandled traceback.
    """
    target = TOOLCHAIN_PIN_PATH if pin_path is None else os.fspath(pin_path)
    try:
        pin = load_toolchain_pin(target)
    except (OSError, json.JSONDecodeError) as exc:
        raise ToolingError(f"cannot read toolchain pin {target}: {exc}") from exc
    for key in ("klt_last_verified_commit", "klt_install"):
        if key not in pin:
            raise ToolingError(f"toolchain pin {target} has no {key!r}")
    engine = pin.get("klayout_package")
    with_engine = f" --with klayout=={engine}" if engine else ""
    klt, _identity = resolve_klt(
        pin,
        None,
        fields=(("git_commit", pin["klt_last_verified_commit"]),),
        toolchain_path=target,
        accepts_klt_flag=False,
        hint=(
            "Or, without changing the installed `klt`, re-run inside a "
            "throwaway environment:\n"
            f"    uvx --from '{pin['klt_install']}'{with_engine} python3 <runner> ..."
        ),
    )
    return klt, pin


def find_klayout_python() -> str:
    """Return an interpreter that can `import klayout.db`.

    Tries this interpreter first, then the one `klt` itself runs under --
    klayout-tools depends on the pip `klayout` package, so its environment
    always has it, and reusing it means the GDS is regenerated against the
    same KLayout build that will then check it.
    """
    candidates = [sys.executable]

    klt = shutil.which("klt")
    if klt is not None:
        try:
            with open(os.path.realpath(klt), "rb") as fh:
                first = fh.readline().decode("utf-8", "replace").strip()
            if first.startswith("#!"):
                candidates.append(first[2:].strip().split()[0])
        except OSError:
            pass

    for candidate in candidates:
        if not candidate:
            continue
        probe = subprocess.run(
            [candidate, "-c", "import klayout.db"],
            capture_output=True,
        )
        if probe.returncode == 0:
            return candidate

    raise ToolingError(
        "no interpreter with the pip `klayout` package found "
        f"(tried: {', '.join(c for c in candidates if c)}). "
        "Install it with `pip install klayout`, or drop --regen and use the "
        "committed GDS."
    )


def klayout_version(python: str) -> str:
    probe = subprocess.run(
        [python, "-c", "import klayout; print(klayout.__version__)"],
        capture_output=True,
        text=True,
    )
    return probe.stdout.strip() if probe.returncode == 0 else "unknown"


def klt_version(klt: str) -> str:
    """`klt --version`, stripped -- or `"unknown"` if the binary reports
    nothing on either stream or is not actually executable.

    Was a byte-identical copy (modulo the `OSError` guard, which this
    keeps -- the strictly safer of the two bodies) in
    `run_pex_comparator.py` (since retired, issue #550; see
    `layout/adc-top/parasitics/README.md` "Reproducing the retired
    comparator-only `klt pex` experiment") and
    `run_extract_parasitics.py`; both already import other helpers from
    this module, so this closes the same duplication gap those imports
    already exist to close. The `OSError` guard matters because a `klt`
    resolved by `find_klt()` is only checked to be *on PATH*, not that it
    is actually executable.
    """
    try:
        out = subprocess.run(
            [klt, "--version"], capture_output=True, text=True, cwd=KLT_CWD
        )
        return out.stdout.strip() or out.stderr.strip() or "unknown"
    except OSError:
        return "unknown"


def klt_identity(klt: str, *, cwd: str = KLT_CWD) -> dict:
    """`klt version --format json`, parsed -- the pinned-build identity
    check `resolve_klt()` compares against `toolchain.json` in both
    `layout/erc/run_erc.py` and `layout/power/run_power.py`.

    Was a byte-identical copy in both of those files (issue #400); both
    already import other helpers from this module, so this closes the same
    duplication gap those imports already exist to close (see `klt_version`
    above for the same pattern).
    """
    proc = subprocess.run(
        [klt, "version", "--format", "json"],
        capture_output=True,
        text=True,
        cwd=cwd,
    )
    if proc.returncode != 0:
        raise ToolingError(
            f"`{klt} version --format json` failed: {proc.stderr.strip()}"
        )
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise ToolingError(f"`klt version` emitted non-JSON: {exc}") from exc


#: Pinned to match sim/harness/pdk.py's DEFAULT_VARIANT and the fleet-wide
#: ruling (gf180-tmds-tx#9 DR-0006, amended 2026-08-19) -- see
#: spec/decision-records/ for this repo's own record pinning gf180mcuD for
#: layout/. Was a byte-identical copy in
#: `layout/adc-top/parasitics/run_extract_parasitics.py` and
#: `run_pex_comparator.py` (since retired, issue #550); both already import other helpers from this
#: module, so this closes the same duplication gap those imports already
#: exist to close (see #253).
PDK_VARIANT = "gf180mcuD"


def resolve_pdk(klt: str) -> dict:
    """Resolve the ratified `PDK_VARIANT` (`gf180mcuD`) install via `klt pdk
    find --pdk gf180mcuD` -- the same resolver every other PDK-aware `klt`
    verb uses (and the same one `sim/harness/pdk.py` uses for its own
    PDK_ROOT/PDK resolution), so callers never hardcode a PDK path, but pin
    the *variant* explicitly instead of accepting whatever `gf180mcu*`
    install the host happens to have (observed live: `gf180mcuA` via
    ciel/volare on hosts without a D install -- issue #228).

    Raises `ToolingError` (does NOT return `None`) when `gf180mcuD`
    specifically fails to resolve. This is a deliberate behavior change from
    an earlier host-search-any-variant version: `--pdk`/`--pdk-root` are
    optional for `klt extract` (the JSON summary and device/net/pin fields a
    caller asserts are identical either way -- see "PDK resolution" in
    `klt`'s own docs/cli/extract.md), so a caller without a D install could
    previously still get a valid, asserted, schematic-parasitics extraction
    with bare `M ... nfet`/`M ... pfet` cards. Now that silent degrade path
    is closed: an extraction that cannot bind to the fleet-ratified variant
    fails loudly instead of minting evidence against an unpinned, possibly
    wrong-variant PDK.

    Was a byte-identical copy in both
    `layout/adc-top/parasitics/run_extract_parasitics.py` and
    `run_pex_comparator.py` (since retired, issue #550); consolidated here for the same reason as
    `klt_version()` above (#253).
    """
    env = dict(os.environ)
    if env.get("PDK_ROOT"):
        # A relative root names a directory under the caller's, not under
        # `KLT_CWD`, where it would miss and fall through to another install.
        env["PDK_ROOT"] = os.path.abspath(os.path.expanduser(env["PDK_ROOT"]))
    proc = subprocess.run(
        [klt, "pdk", "find", "--pdk", PDK_VARIANT, "--format", "json"],
        capture_output=True,
        text=True,
        cwd=KLT_CWD,
        env=env,
    )
    if proc.returncode != 0:
        raise ToolingError(
            f"`klt pdk find --pdk {PDK_VARIANT}` failed (exit {proc.returncode}): "
            f"{proc.stderr.strip()}\nSet PDK_ROOT / install gf180mcuD via ciel."
        )
    try:
        pdk = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise ToolingError(f"`klt pdk find` did not emit JSON: {exc}") from exc
    problem = pdk_pin_error(pdk)
    if problem:
        raise ToolingError(problem)
    return pdk


def pdk_pin_error(pdk: dict) -> str | None:
    """Compare a `klt pdk find` result with `sim/toolchain.json`'s `open_pdks`.

    Same rule as `sim/harness/toolchain.py` (the single pin source is that
    file): exact match, and a missing/unparseable revision is a failure, not
    a pass. Returns the error text, or None when the pin holds (or nothing
    is pinned).
    """
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir,
                        "sim", "toolchain.json")
    try:
        with open(path) as fh:
            pinned = json.load(fh).get("open_pdks")
    except (OSError, json.JSONDecodeError) as exc:
        return f"cannot read the open_pdks pin from sim/toolchain.json: {exc}"
    if not pinned:
        return None
    found = str(pdk.get("version") or "unknown")
    if found.startswith("open_pdks "):
        found = found[len("open_pdks "):].strip()
    if found == pinned:
        return None
    return (
        f"PDK at {pdk.get('root')} ({pdk.get('resolved_via')}) is open_pdks "
        f"{found!r}, but sim/toolchain.json pins {pinned!r}. Install the "
        "pinned revision with ciel (`ciel enable --pdk-family gf180mcu -l "
        "default -l gf180mcu_osu_sc_gp9t3v3 -l gf180mcu_osu_sc_gp12t3v3 "
        "<pin>`; `-l` selects rather than adds, see docs/environment-setup.md "
        "section 3) and point PDK_ROOT at ~/.ciel; a stale "
        "~/.volare tree is not a substitute."
    )


def run_klt_report(
    klt: str,
    subcommand: str,
    args: Sequence[str],
    ok_exits: tuple[int, ...],
    *,
    label: str,
    repo_root: str | None = None,
    want_text: bool = True,
) -> tuple[dict, str, int]:
    """Return the decoded JSON report, courtesy text, and JSON exit code.

    Runners with repo-relative arguments supply `repo_root` as the working
    directory. Use `label` to identify the input if the JSON invocation
    fails or emits an invalid report.

    `want_text=False` skips the second invocation and returns `""` in the
    text's place. Only the JSON invocation bears the verdict: every runner
    asserts on `report` and the exit code, and the text has exactly one
    consumer, `write_case_reports` below, which a `--check` run never
    reaches. Each runner therefore asks for the text only on a run that
    mints a record (`want_text=not args.check`, the same gate as its
    `toolchain` probe) -- the nightly's four `--check` runs were launching
    42 courtesy renderings per night that nothing read (issue #1420).

    The default stays `True` on purpose: a caller that forgets the argument
    then spends one subprocess it did not need, where a default of `False`
    would mint a record whose `.txt` artifacts are all empty. The record
    run's launch is unchanged -- same argv with `text`, same working
    directory, `NO_COLOR=1` -- so the `.txt` a record carries is the bytes
    it always was.
    """
    argv = [klt, subcommand, *args, "--format"]
    json_proc = subprocess.run(
        [*argv, "json"], capture_output=True, text=True, cwd=repo_root
    )
    if json_proc.returncode not in ok_exits:
        raise ToolingError(
            f"klt {subcommand} failed on {label} (exit {json_proc.returncode}):\n"
            f"{json_proc.stderr}"
        )
    try:
        report = json.loads(json_proc.stdout)
    except json.JSONDecodeError as exc:
        raise ToolingError(
            f"klt {subcommand} emitted non-JSON for {label}: {exc}"
        ) from exc

    if not want_text:
        return report, "", json_proc.returncode

    text_proc = subprocess.run(
        [*argv, "text"],
        capture_output=True,
        text=True,
        cwd=repo_root,
        env={**os.environ, "NO_COLOR": "1"},
    )
    return report, text_proc.stdout, json_proc.returncode


def git(repo_root: "str | os.PathLike", *args: str) -> str:
    """Run `git -C <repo_root> <args...>`; stripped stdout, or "" on failure.

    `""` covers both a non-zero exit and a missing/unexecutable `git` binary
    (the `OSError` guard), so a caller minting a record in an exported
    tarball degrades to `nogit` instead of crashing. Also used by
    `design/sar-logic/flow/flow_env.py`, which passes a `Path`.

    `repo_root` is a parameter, not a module constant, because this file is
    one directory nearer the repo root than either caller -- see the module
    docstring. Callers pass their own `REPO_ROOT`.
    """
    try:
        proc = subprocess.run(
            ["git", "-C", os.fspath(repo_root), *args], capture_output=True, text=True
        )
    except OSError:
        return ""
    return proc.stdout.strip() if proc.returncode == 0 else ""


def source_commit(repo_root: "str | os.PathLike", *, short: bool = False) -> str:
    """The commit a record names as its source: `git rev-parse HEAD`, unless
    the tree is a Spot `repo-script` job's (issue #754).

    A `repo-script` job (2AMLogic/2am `infra/aws/repo-script-job-run.sh`)
    unpacks a `git archive` tarball and gives it one synthetic local commit so
    tools that need a work tree work. That HEAD is not the repo's commit: its
    id is a function of the tarball bytes, it exists in no repository, and the
    runner says provenance reads its `RS_*` exports, never HEAD. It exports
    `RS_SYNTHETIC_HEAD=1` there and `RS_SOURCE_COMMIT` -- the submitted
    commit, `""` when the source tree had none. So a record minted on the
    fleet names the commit its tarball was cut from, and a record id's
    `<short-sha>` stays the abbreviation of a real commit (its first eight
    hex digits, the width `git rev-parse --short` has given in this repo).

    Under that marker with no submitted commit this returns `""`, never the
    synthetic HEAD. Off the fleet it is HEAD, then `""`, as before.
    """
    if os.environ.get("RS_SYNTHETIC_HEAD") == "1":
        commit = os.environ.get("RS_SOURCE_COMMIT") or os.environ.get("RS_COMMIT") or ""
        # No submitted commit: HEAD is the synthetic one and names no real
        # commit, so say nothing (callers render `unknown`) rather than a
        # plausible-looking id that exists in no repository.
        return commit[:8] if short else commit
    return git(repo_root, *(("rev-parse", "--short", "HEAD") if short else ("rev-parse", "HEAD")))


def fleet_run_lines() -> list[str]:
    """The `Executed via` bullets of a record minted on the Spot batch fleet,
    or `[]` on a developer checkout.

    Read off the `repo-script` runner's own exports: `EDA_JOB_ID` (the fleet
    harness's job id), `RS_COMMIT` (the submitted commit) and `RS_SRC_SHA256`
    (the verified source tarball). Those are an environment identity, which
    `sim/README.md` "Environment provenance" publishes; no host, login or
    path is among them. A record that names its job lets a reader pull that
    job's `run.json` (image, instance type, wall) from the job bucket, which
    is where the heavy image's identity lives.
    """
    job = os.environ.get("EDA_JOB_ID", "")
    if not job:
        return []
    return [
        "- **Executed via**: Spot batch fleet, `repo-script` job kind (heavy image; no Docker)",
        f"  - fleet job `{job}`",
        "  - source: tarball sha256 "
        f"`{os.environ.get('RS_SRC_SHA256') or 'unknown'}`, cut from commit `{os.environ.get('RS_COMMIT') or 'none'}`",
    ]


def toolchain_record(klt: str, pin: dict, repo_root: "str | os.PathLike", klt_ver: str) -> dict:
    """The eight-field toolchain provenance dict both `run_drc.py` and
    `run_lvs.py` stamp into a record (key order is part of the record).

    `klt_git_commit` is the commit `require_klt` verified the build against,
    so `pin` must be the one it returned.

    `klt_ver` is the already-probed `klt --version` text (`""` -> `"unknown"`).
    Call this only on a run that writes a record: it launches the interpreter
    probes for the `klayout` package and two `git` processes that `--check`
    has no use for. An interpreter without `klayout` is not an error here
    (`find_klayout_python` is only mandatory for `--regen`): it is recorded
    as `"not installed"`.
    """
    try:
        klayout_py = find_klayout_python()
    except ToolingError:
        klayout_py = None
    return {
        "klt_version": klt_ver or "unknown",
        "klt_path": os.path.realpath(klt),
        "klt_git_commit": pin["klt_last_verified_commit"],
        "klayout_package": klayout_version(klayout_py) if klayout_py else "not installed",
        "python": platform.python_version(),
        "platform": f"{platform.system()} {platform.machine()}",
        "repo_git_sha": git(repo_root, "rev-parse", "HEAD") or "unknown",
        "repo_dirty": bool(git(repo_root, "status", "--porcelain")),
    }


def pinned_toolchain_record(
    klt: str,
    pin: dict,
    identity: dict,
    repo_root: "str | os.PathLike",
    *,
    include_git_tag: bool = False,
) -> dict:
    """The pinned-build toolchain provenance dict both `run_erc.py` and
    `run_power.py` stamp into a record (key order is part of the record):
    nine fields, ten with `include_git_tag`.

    A second schema beside `toolchain_record`, not a variant of it: their
    record carries `identity`, as the resolver already verified it, and the
    `klt_install` spec that reproduces it. Nothing is probed here: the
    `klayout` version is the one `klt` reported about its own environment,
    so the only processes this launches are the two `git` calls.

    Was two inline copies, which had already drifted on one key: the
    committed power records carry `klt_git_tag` and the ERC ones do not.
    `include_git_tag` makes that a visible argument of one call rather than
    a difference between two dictionaries; the key goes straight after
    `klt_git_commit`, where the committed power records have it.

    Call this only on a run that writes a record, for the same reason as
    `toolchain_record`.
    """
    git_tag = (
        {"klt_git_tag": identity.get("git_tag") or "none"} if include_git_tag else {}
    )
    return {
        "klt_version": identity.get("version", "unknown"),
        "klt_git_commit": identity.get("git_commit", "unknown"),
        **git_tag,
        "klt_install": pin["klt_install"],
        "klt_path": os.path.realpath(klt),
        "klayout_package": identity.get("klayout_version", "unknown"),
        "python": platform.python_version(),
        "platform": f"{platform.system()} {platform.machine()}",
        "repo_git_sha": git(repo_root, "rev-parse", "HEAD") or "unknown",
        "repo_dirty": bool(git(repo_root, "status", "--porcelain")),
    }


def sha256(path: "str | os.PathLike") -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_manifest(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def record_id(repo_root: "str | os.PathLike", when: "datetime.datetime | None" = None) -> str:
    """`<utc-ish timestamp>-<short sha>` -- the name of a new evidence record.

    `when` defaults to the wall clock; a driver naming several artifacts under
    one record ID (`design/sar-logic/flow/`) passes its own instant.

    Both runners name records identically on purpose, so `layout/*/records/`
    sorts chronologically across flows and every record carries the commit it
    was minted from -- the repo's commit under a fleet job too, see
    `source_commit`.
    """
    sha = source_commit(repo_root, short=True) or "nogit"
    stamp = when.strftime("%Y%m%d-%H%M%S") if when else time.strftime("%Y%m%d-%H%M%S")
    return f"{stamp}-{sha}"


def reserve_record_slot(rec_id: str, reports_dir: str, records_dir: str) -> str:
    """Claim `rec_id` for a new evidence record, or raise `ToolingError`.

    This is `write_record()`'s append-only guard: refuse to overwrite an
    existing report directory or record file, then create the fresh report
    directory (and the records directory, if it does not exist yet) for the
    caller to write into. Returns the report directory path.

    The record-file half of that refusal is an `os.path.exists` check, so
    it is a courtesy that names the record ID early -- not the thing that
    makes the record append-only. That is `write_record_text` below, whose
    `"x"` open has the OS refuse an existing path in the same call that
    would have created it (issue #1186). This check stays because the
    report directory has no equivalent: it is created here, before any
    `klt` run, and a second run must be told it is occupied before it
    spends that run.

    `reports_dir`/`records_dir` are parameters, not module constants, for the
    same reason `git`/`record_id` take `repo_root` above: this file sits one
    directory nearer the repo root than either caller, and each runner
    already computes its own `REPORTS_DIR`/`RECORDS_DIR` correctly. Was a
    byte-identical 8-line block in both `layout/drc/run_drc.py` and
    `layout/lvs/run_lvs.py`'s `write_record()` -- the same duplication
    pattern this module's own docstring already covers for the other
    helpers here, so it lives here too rather than a third fork.
    """
    report_dir = os.path.join(reports_dir, rec_id)
    record_path = os.path.join(records_dir, f"{rec_id}.md")
    if os.path.exists(report_dir) or os.path.exists(record_path):
        raise ToolingError(
            f"record {rec_id} already exists -- refusing to overwrite "
            "(layout/ evidence is append-only). Wait a second and re-run."
        )
    os.makedirs(report_dir)
    os.makedirs(records_dir, exist_ok=True)
    return report_dir


def write_case_reports(
    report_dir: str,
    kind: str,
    results: Sequence[dict],
    toolchain: dict,
    *,
    stamp_exit_code: bool = False,
) -> None:
    """Write each case's `klt` report into `report_dir`, then the run's
    `toolchain.json`.

    This is `write_record()`'s middle step in all four of
    `layout/{drc,erc,lvs,power}/run_*.py`: `reserve_record_slot` above has
    claimed the directory and `write_record_text` below writes the record
    that cites these files, and in between every runner open-coded the same
    loop -- `<name>.<kind>.json` (`indent=2` plus a trailing newline), the
    courtesy `<name>.<kind>.txt`, and `toolchain.json` in the same JSON
    format. Four copies of one serialization are four chances for the bytes
    a report is made of to drift apart between flows under the same repo
    state.

    `stamp_exit_code` is the one difference between the copies, kept as a
    visible argument rather than as a fifth and sixth fork: ERC and power
    add a last `_klt_exit_code` key recording the process exit status,
    which is the runner's own note and not part of `klt`'s envelope
    (`--verify` strips it before asserting). It goes on a shallow copy
    because `result["report"]` is the dict the runner's check already
    asserted against, and must stay exactly what `klt` produced.

    `run_lvs.py`'s extraction files are deliberately not written here: they
    are not case reports (a different suffix, and a netlist rather than a
    courtesy text), so they stay beside this call in that runner.
    """
    for result in results:
        base = os.path.join(report_dir, result["name"])
        payload = result["report"]
        if stamp_exit_code:
            payload = dict(payload)
            payload["_klt_exit_code"] = result["exit_code"]
        with open(f"{base}.{kind}.json", "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2)
            fh.write("\n")
        with open(f"{base}.{kind}.txt", "w", encoding="utf-8") as fh:
            fh.write(result["text"])

    with open(os.path.join(report_dir, "toolchain.json"), "w", encoding="utf-8") as fh:
        json.dump(toolchain, fh, indent=2)
        fh.write("\n")


def published_extract_summary(
    summary: dict,
    repo_root: "str | os.PathLike",
    gds: "str | os.PathLike",
    netlist_out: "str | os.PathLike",
) -> dict:
    """A copy of a `klt extract` report whose path fields outlive the run.

    `klt extract` reports `netlist_path` as the absolute path it wrote
    this run -- a netlist inside a scratch or staging directory the runner
    deletes before any record is written -- and `file` as this run's
    location of the GDS: the raw path given on the pinned klt, a
    `{path, scope}` object on newer ones (issue #1262). Copied verbatim,
    either one publishes a checkout-specific path to a file no reader can
    open (issue #1265). The published copy stores both as plain strings,
    computed from the runner's own paths rather than from what `klt` said,
    so they resolve whatever build minted the report:

      * `file` is `gds`, the input the runner handed `klt extract`, made
        relative to `repo_root` -- the runner's own `REPO_ROOT`;
      * `netlist_path` is the basename of `netlist_out`, the netlist as the
        runner publishes it *beside* this copy, so a reader resolves it
        against the report's own directory.

    Every other field is `klt`'s, unchanged. `summary` itself is left
    alone, because the parasitics runner keeps the run's absolute paths on
    it for its hash checks and record tables. The netlist's name and the
    JSON formatting stay each writer's decision: `layout/lvs/run_lvs.py`
    writes a sibling `<name>.extract.spice` for its proof cell and every
    block, `layout/adc-top/parasitics/run_extract_parasitics.py` a sibling
    `<name>.para.spice`.

    Was two independently written copies that differed in nothing but
    their docstrings (#1265 in the LVS runner, #1262 in the parasitics
    one), so a change to the extractor's report format had two places to
    review.
    """
    return {
        **summary,
        "file": os.path.relpath(gds, repo_root),
        "netlist_path": os.path.basename(netlist_out),
    }


def write_record_text(record_path: str, lines: list[str]) -> str:
    """Write an evidence record's text to `record_path`; return that path.

    The runners build their text as a list of lines, one element per output
    line; this joins them with a single newline and writes UTF-8. That join
    and that encoding are the record's definition of what a line break is,
    not a detail of any one flow.

    This is also the append-only rule's last line, and it is enforced here
    rather than trusted to `reserve_record_slot` above (issue #1186).
    `reserve_record_slot` refuses an existing `record_path` with an
    `os.path.exists` check and then this writes -- a check-then-write
    window in which a second run minting the same record ID could create
    the file and be overwritten silently. So the file is opened with
    `"x"`: exclusive creation, and the OS refuses an existing path in the
    same call that would have created it. `FileExistsError` becomes the
    `ToolingError` every other append-only refusal raises, so a runner's
    `except ToolingError` reports it as the tooling problem it is. This is
    the same fix `design/sar-logic/flow/flow_env.py`'s `write_record` made
    for its own records (#1148), and it is what let `run_power.py` drop the
    `os.makedirs` + `os.path.exists` block it carried in front of this call.

    The parent directory is created here for the same reason: every one of
    the six callers reaches this through `reserve_record_slot`, which has
    already made it, but `run_sar_ctrl_lvs.py` relies on that happening in
    `main()` rather than in `write_record()`, and a helper whose exclusive
    open is the append-only guarantee should not fail for want of a
    directory it can create. It lives here because it was a byte-identical
    three-line tail in all four of `layout/{drc,erc,lvs,power}/run_*.py`'s
    `write_record()`, and because "how a record's bytes reach disk" (the
    encoding, the line join) is a property of a `layout/` evidence record
    rather than of DRC, ERC, LVS or IR/EM specifically: four forks of it
    could disagree about the bytes a record is made of under the same repo
    state.
    """
    parent = os.path.dirname(record_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    try:
        with open(record_path, "x", encoding="utf-8") as fh:
            fh.write("\n".join(lines))
    except FileExistsError as exc:
        raise ToolingError(
            f"record {record_path} already exists -- refusing to overwrite "
            "(layout/ evidence is append-only). Wait a second and re-run."
        ) from exc
    return record_path


def toolchain_section(toolchain: dict) -> list[str]:
    """The `## Toolchain` Markdown table of an evidence record.

    One row per `toolchain` item, in dict order, with both cells
    backticked. Was a byte-identical copy in all four of
    `layout/{drc,erc,lvs,power}/run_*.py`'s `write_record()` (issue #1186)
    -- the rendering of the dict `toolchain_record` /
    `pinned_toolchain_record` above already build, which #1129 had
    consolidated without taking the table that displayed it. Four copies
    of one table is four chances for the provenance a reader sees to drift
    from the provenance `toolchain.json` records under the same repo state.

    Dict order is deliberately preserved: it is the pinned schema #999 and
    #1129 assert on, and a table that re-sorted its rows would make two
    records of the same run differ for no reason. Backticks on both cells
    are not cosmetic either -- a `klt_path` with a pipe in it would
    otherwise split the row. The leading empty string is the blank line
    that separates the section from the one above it, so a caller writes
    `lines += toolchain_section(toolchain)` and the heading is never
    glued to the previous section's last line.
    """
    lines = [
        "",
        "## Toolchain",
        "",
        "| Component | Value |",
        "|---|---|",
    ]
    for key, value in toolchain.items():
        lines.append(f"| `{key}` | `{value}` |")
    return lines


def case_failures_section(results: Sequence[dict]) -> list[str]:
    """The `## Failures` block of a record whose `results` carry
    `name` + `failures`, or `[]` when nothing failed.

    Was a byte-identical copy in `run_drc.py`, `run_erc.py` and
    `run_power.py` (issue #1186) -- the three runners whose `results` is
    the `write_case_reports` dict schema above, so the same two keys drive
    both the per-case report and this roll-up. Each failure becomes a
    bullet naming its case in backticks, cases in `results` order and
    failures in their own order, and a case with no failures contributes
    nothing.

    Returning `[]` rather than `None` is what lets a runner write an
    unguarded `lines += case_failures_section(results)` where it used to
    carry `if failed:` around the block: a passing record still carries no
    empty heading. `run_lvs.py` is deliberately not a client -- its block
    merges `extract_failures`, `block_results` and `lvs_results` and
    writes plain bullets with no backticks, so forcing it through this
    helper would reformat committed-record shape.
    """
    lines: list[str] = []
    failed = [r for r in results if r["failures"]]
    if failed:
        lines += ["", "## Failures", ""]
        for result in failed:
            for failure in result["failures"]:
                lines.append(f"- `{result['name']}`: {failure}")
    return lines


def timestamp_line() -> str:
    """The `- **Timestamp** —` line that closes an evidence record.

    Was five verbatim `time.strftime('%Y-%m-%dT%H:%M:%S%z')` copies across
    all of `layout/{drc,erc,lvs,power}/run_*.py` and
    `run_sar_ctrl_lvs.py` (issue #1186), each the sole reason its runner
    imported `time`. The format -- ISO-8601 date and time with a numeric
    zone and no colon in it -- is the one every committed record carries,
    so it is pinned here rather than left to five callers to keep agreeing
    on. This module already imported `time` for `record_id`.

    Kept separate from `author_line` below on purpose: the two lines are
    always adjacent, but each runner's `write_record()` must go on calling
    `author_line(issue)` directly (that call is what
    `sim/tests/test_record_self_description.py`'s wiring check reads to
    prove the `--issue` value is what got stamped), and folding one into
    the other would hide it.
    """
    return f"- **Timestamp** — {time.strftime('%Y-%m-%dT%H:%M:%S%z')}"


def author_line(issue: str | None) -> str:
    """The `- **Author** —` line of an evidence record.

    Names the issue the run was minted **FOR**, not the issue that stood the
    flow up. Each of the four runners was originally written under one issue
    and then re-run many times for later, unrelated reasons; a hard-coded
    issue number here made every later record misattribute itself, which in
    a repository whose product is provenance is a correctness defect and not
    a cosmetic one. `issue` is therefore a per-run input (the runners'
    `--issue` flag), and the clause is omitted entirely when it is unset --
    an unstamped record says nothing rather than something false.

    That fix was made once in `layout/erc/run_erc.py` and copied to
    `layout/power/run_power.py`; it never reached `run_drc.py` or
    `run_lvs.py`, which went on hard-coding `#15` and `#51` into every DRC
    and LVS record this repo minted. One implementation is what keeps the
    next edit from drifting the same way -- the argument this module's own
    docstring already makes for the helpers above. The 31 records already
    committed under `layout/{drc,lvs}/records/` stay as they are, because
    that evidence is append-only; what this closes is the next one.
    """
    return "- **Author** — Loom Builder agent" + (f" (issue {issue})" if issue else "")


def add_issue_argument(parser: argparse.ArgumentParser) -> None:
    """Add the `--issue` flag whose value `author_line` stamps.

    Separate from `report_runner_parser` below because `run_drc.py` and
    `run_lvs.py` keep their own parsers (their flag sets genuinely differ --
    see that function's docstring) but need the same flag, described the
    same way, feeding the same `author_line`. A second copy of this help
    text is how the Author line drifted the first time.
    """
    parser.add_argument(
        "--issue",
        help="issue this run is minted for, stamped into the record's "
        "Author line (e.g. '#123'); omitted from the record when unset",
    )


def report_runner_parser(doc: str) -> argparse.ArgumentParser:
    """The CLI shared by `layout/erc/run_erc.py` and
    `layout/power/run_power.py`: `--check`, `--verify`, `--record`, `--klt`,
    `--issue`.

    `doc` is the runner's own one-line description (both pass
    `__doc__.splitlines()[0]`), so `--help` still identifies which flow is
    being run. Everything else was byte-identical between the two 27-line
    blocks -- they differed on exactly one line, the example issue number
    inside `--issue`'s help, which is now generic.

    Deliberately NOT a parser for all four runners. `run_drc.py` and
    `run_lvs.py` have no `--verify`/`--record`/`--klt` and do have
    `--regen` / `--regen-manifest` / `--verify-generators`; unifying four
    genuinely different flag sets behind one function would mean a parser
    that advertises flags its caller does not implement. They share
    `add_issue_argument` above instead.
    """
    parser = argparse.ArgumentParser(
        description=doc,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="run the cases and assert expectations, but write no record",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="re-derive the committed reports with the stdlib only (no klt)",
    )
    parser.add_argument(
        "--record",
        help="with --verify: the reports/<record-id> to verify (default: latest)",
    )
    parser.add_argument("--klt", help="path to the pinned klt binary")
    add_issue_argument(parser)
    return parser


def save_options():
    """GDSII writer options that make the output byte-reproducible.

    KLayout stamps BGNLIB/BGNSTR with the current wall-clock time by
    default, which would make a committed GDS hash meaningless as an
    integrity check; suppressing it makes `sha256` (above) a real check.

    Was a byte-identical copy in `layout/adc-top/lib/geometry.py`,
    `layout/lvs/cells/gen_lvs_unit.py`, `layout/drc/cells/gen_sw_unit.py`,
    and `layout/drc/cells/gen_uncovered_layer_probe.py` -- same duplication
    pattern this module's own docstring already covers for the other
    helpers here, so it lives here too rather than as a fifth fork.

    Returns `klayout.db.SaveLayoutOptions`; not type-hinted with `kdb.` here
    because this module is imported by `python3 -m compileall layout` (see
    module docstring) without `klt`/the pip `klayout` package necessarily
    installed, and a top-level `import klayout.db` would break that.
    """
    import klayout.db as kdb

    opts = kdb.SaveLayoutOptions()
    opts.gds2_write_timestamps = False
    return opts


def write_cell_gds_main(
    build,
    cell_name: str,
    script_file: str,
    doc: str,
    dbu_um: float,
) -> None:
    """`main()` for a control-cell generator: parse `-o`, build, write, report.

    Was a byte-identical copy -- bar an output basename that is just
    `cell_name.lower() + ".gds"` -- in `layout/drc/cells/gen_sw_unit.py`,
    `layout/lvs/cells/gen_lvs_unit.py` and
    `layout/drc/cells/gen_uncovered_layer_probe.py`, wrapped around the
    `save_options()` call (above) that was already hoisted out of those same
    three files. The fork had drifted: the probe generator's `-o` help had
    lost the default filename its two siblings still printed. Deriving that
    filename from `cell_name` here is what keeps the three CLIs identical on
    the next edit, rather than re-encoding the drift.

    `build` is a zero-argument callable returning the cell's
    `klayout.db.Layout`; `script_file` is the caller's `__file__` (the
    default output lands beside it) and `doc` its module docstring, whose
    first line becomes the `--help` description. `dbu_um` is the caller's
    own declared database unit, asserted against the built layout so that a
    `build()` which drifts from its file's `DBU_UM` constant still fails
    loudly -- the guard stays a per-file agreement check, not a hardcoded
    repo-wide one.

    Neither `build` nor its return value is type-hinted with `kdb.` here,
    for the reason `save_options()` gives above: this module is imported by
    `python3 -m compileall layout` (see the module docstring) without the
    pip `klayout` package necessarily installed.
    """
    here = os.path.dirname(os.path.abspath(script_file))
    basename = cell_name.lower() + ".gds"
    parser = argparse.ArgumentParser(description=doc.splitlines()[0])
    parser.add_argument(
        "-o",
        "--output",
        default=os.path.join(here, basename),
        help=f"output GDSII path (default: {basename} beside this script)",
    )
    args = parser.parse_args()

    layout = build()
    assert layout.dbu == dbu_um, f"dbu drifted to {layout.dbu}"
    layout.write(args.output, save_options())
    print(f"wrote {args.output} (dbu={layout.dbu} um, cell={cell_name})")


def control_cells(entries) -> "list[tuple[str, str, str]]":
    """A manifest's control cells: entries generated inside `cells/`.

    The selector behind issue #821: a manifest entry whose `generator` path
    has no `..` component. The three control-cell generators sit beside
    their committed GDS (`gen_sw_unit.py`, `gen_uncovered_layer_probe.py`,
    `gen_lvs_unit.py`), while every `adc-top` entry reaches its generator
    via `../../` and takes `--outdir`, emitting several cells per run -- so
    this rule picks exactly the cells whose byte-reproducibility the
    manifests assert, and adding a fourth control cell to a manifest needs
    no code change here.

    `entries` is any iterable of manifest entry dicts -- DRC passes its
    `cells` list, LVS its `extract` dict plus `block_extractions` -- so the
    generator->GDS mapping is read from the manifest, never restated in a
    runner or a workflow. Returns `(name, generator, gds)` triples of
    manifest-relative paths.
    """
    selected = []
    for entry in entries:
        generator = entry.get("generator")
        if generator and ".." not in generator.split("/"):
            selected.append((entry["name"], generator, entry["gds"]))
    return selected


def verify_generators(cells, cells_dir: str, python: str) -> None:
    """Regenerate each control cell into a temp dir and byte-compare it.

    The assertion `control_cells`' manifests make but nothing checked
    (issue #821): that each control cell's generator still reproduces the
    committed GDS byte-for-byte. Each generator is run with an explicit
    `-o` under a temporary directory -- never `regenerate()`, which is the
    one caller that writes into `cells/` -- and the fresh bytes are
    compared against the committed file, so nothing inside the repository
    is written whether the check passes or fails.

    `cells` is an iterable of `(name, generator, gds)` triples as returned
    by `control_cells()`, relative to `cells_dir`; `python` is an
    interpreter with the pip `klayout` package (`find_klayout_python()`).
    Raises `ToolingError` naming the cell, both paths and both digests on a
    mismatch; a generator that itself fails is likewise a `ToolingError`
    (a tooling problem, not a reproducibility verdict).
    """
    for name, generator, gds in cells:
        script = os.path.join(cells_dir, generator)
        committed = os.path.join(cells_dir, gds)
        if not os.path.isfile(script):
            raise ToolingError(f"{name}: generator {generator} not found at {script}")
        if not os.path.isfile(committed):
            raise ToolingError(
                f"{name}: committed GDS {gds} not found -- run with --regen to build it"
            )
        with tempfile.TemporaryDirectory(prefix="klt-verify-gen-") as scratch:
            fresh_path = os.path.join(scratch, os.path.basename(gds))
            proc = subprocess.run(
                [python, script, "-o", fresh_path],
                capture_output=True,
                text=True,
            )
            if proc.returncode != 0:
                raise ToolingError(
                    f"{name}: generator {generator} failed "
                    f"(exit {proc.returncode}):\n{proc.stdout}{proc.stderr}"
                )
            if not os.path.isfile(fresh_path):
                raise ToolingError(
                    f"{name}: generator {generator} exited 0 but wrote no "
                    f"GDS at {fresh_path}"
                )
            fresh = sha256(fresh_path)
            committed_digest = sha256(committed)
            if fresh != committed_digest:
                raise ToolingError(
                    f"{name}: {generator} no longer reproduces the committed "
                    f"{gds} byte-for-byte\n"
                    f"    regenerated: {fresh_path} (sha256 {fresh})\n"
                    f"    committed:   {committed} (sha256 {committed_digest})\n"
                    "Regenerate deliberately with --regen and review the "
                    "diff, or fix the generator."
                )
        print(f"  {name}: {generator} reproduces {gds} byte-for-byte")


def run_verify_generators(entries, cells_dir: str) -> int:
    """Run `--verify-generators` over `entries` and return `EXIT_OK`."""
    cells = control_cells(entries)
    if not cells:
        raise ToolingError("no control cells found in the manifest")
    print("verifying control-cell generators:")
    verify_generators(cells, cells_dir, find_klayout_python())
    print(
        "--verify-generators: every control cell reproduces its "
        "committed GDS"
    )
    return EXIT_OK


def run_generator_once(
    entry: dict, cells_dir: str, python: str, launched: "set[str]"
) -> None:
    """Launch `entry["generator"]` unless this regeneration already did
    (issue #1087).

    Both runners' `regenerate()` walk their manifest and launch a generator
    per entry, but the `adc-top` generators are multi-output and take no
    cell name: one launch of `gen_adc_cells.py` writes all five leaf cells,
    one of `gen_adc_top.py` writes both `adc_top` and `adc_block`. On the
    committed manifests that was 10 launches for 5 distinct scripts (DRC)
    and 9 for 4 (LVS) -- five redundant launches each, rebuilding the same
    bytes.

    The traversal stays the runner's: it still visits every entry, so each
    one's own DRC run or `klt extract` still happens. Only the launch is
    skipped, and only for a script this regeneration has already run.
    `launched` is the caller's own set, created inside `regenerate()` and
    never module state, so a second `--regen` rebuilds everything; a
    generator that fails raises before any later entry is visited. Keyed
    on the resolved script path: the runners pass a generator no
    arguments, so two entries naming one script would have run the
    identical command.

    `entry` is any manifest entry with a `generator` key, relative to
    `cells_dir`; `python` is an interpreter with the pip `klayout` package
    (`find_klayout_python()`).
    """
    script = os.path.join(cells_dir, entry["generator"])
    if script in launched:
        return
    launched.add(script)
    proc = subprocess.run([python, script], capture_output=True, text=True)
    if proc.returncode != 0:
        raise ToolingError(
            f"{entry['generator']} failed:\n{proc.stdout}{proc.stderr}"
        )


def latest_record(reports_dir: str) -> str:
    """Name of the newest record slot (lexically last directory) under
    `reports_dir`, for the runners' `--verify` default."""
    if not os.path.isdir(reports_dir):
        raise ToolingError(f"{reports_dir} does not exist -- nothing to verify")
    slots = sorted(
        name
        for name in os.listdir(reports_dir)
        if os.path.isdir(os.path.join(reports_dir, name))
    )
    if not slots:
        raise ToolingError(f"{reports_dir} is empty -- nothing to verify")
    return slots[-1]


def resolve_klt(
    pin: dict,
    override: str | None,
    *,
    fields: tuple[tuple[str, str], ...],
    toolchain_path: str,
    hint: str,
    accepts_klt_flag: bool = True,
    cwd: str = KLT_CWD,
) -> tuple[str, dict]:
    """Locate a `klt` and refuse one that is not the pinned build.

    The pinned build is one whose identity matches every `fields` pair *and*
    reports `dirty: false`: a modified checkout reports the pinned commit
    too, but the commit does not reproduce it. A pinned value that is not a
    non-empty string is refused before anything is compared, since a JSON
    `null` would otherwise match a `klt` that does not know its own commit.

    `fields` is a tuple of (identity_field, pinned_value) pairs compared
    against `klt_identity()`; `toolchain_path` names the pinning
    toolchain.json in the error; `hint` is the runner-specific remediation
    text appended after the install line(s) (it should carry any extra
    install lines and the trailing explanation). Pass
    `accepts_klt_flag=False` from a runner that has no `--klt` option.

    The returned path is absolute, so later invocations run the executable
    that was verified here whatever their `cwd`. The identity is probed from
    `cwd`, which must be the directory the caller launches `klt` in. A name
    the command search does not find is refused, never read as a file in the
    current directory; an explicit path such as `./klt` is kept.
    """
    for field, pinned in fields:
        if not isinstance(pinned, str) or not pinned:
            raise ToolingError(
                f"{toolchain_path} pins no usable {field}: {pinned!r} "
                "(expected a non-empty string)"
            )
    found = override or shutil.which("klt")
    if not found:
        raise ToolingError(
            "no `klt` on PATH. Install the pinned build:\n"
            f"    pip install '{pin['klt_install']}'\n"
            + ("(or pass --klt /path/to/klt)" if accepts_klt_flag else hint)
        )
    located = shutil.which(found)
    if not located:
        raise ToolingError(
            f"`{found}` is not an executable path or a command on PATH. "
            "Install the pinned build:\n"
            f"    pip install '{pin['klt_install']}'\n" + hint
        )
    found = _absolute(located)
    remediation = (
        "\nInstall the pinned build:\n"
        f"    pip install '{pin['klt_install']}'\n"
        + hint
    )
    try:
        identity = klt_identity(found, cwd=cwd)
    except ToolingError as exc:
        # A `klt` too old to report its identity is not the pinned build either.
        raise ToolingError(f"{exc}{remediation}") from exc
    problems = [
        f"  {field}: {identity.get(field)!r} != pinned {pinned!r}"
        for field, pinned in fields
        if identity.get(field) != pinned
    ]
    if identity.get("dirty") is not False:
        problems.append(
            f"  dirty: {identity.get('dirty')!r} != False (not a clean build, "
            "so the commit does not reproduce it)"
        )
    if problems:
        raise ToolingError(
            f"`klt` is not the build {toolchain_path} pins:\n"
            + "\n".join(problems)
            + remediation
        )
    return found, identity


def verify_layout_digest(
    manifest: dict, repo_root: "str | os.PathLike", *, verdict_noun: str = "report"
) -> str:
    """Refuse, as `ToolingError`, a layout whose bytes `cases.json` no longer
    describes; return its digest otherwise.

    This is the pre-run gate of `layout/erc/run_erc.py` and
    `layout/power/run_power.py`'s `main()`: every report a run mints
    asserts itself against `manifest["layout_sha256"]`, so a GDS that moved
    under a stale `cases.json` would mint a record describing geometry this
    repo no longer holds -- evidence of nothing, that looks green. Was two
    inline copies differing in exactly one phrase, what the record would
    misdescribe: a `report` (ERC) or a `droop verdict` (power), which is
    what `verdict_noun` names.

    `repo_root` is a parameter for the same reason `git`/`record_id` take
    it: each runner already computes its own `REPO_ROOT`.

    `--verify` deliberately does not come through here. It has no run to
    refuse, so the same mismatch is one failure among the rest, in its own
    `-- re-run` wording, in `verify_committed_reports` below.
    """
    layout_rel = manifest["layout"]
    actual_sha = sha256(os.path.join(repo_root, layout_rel))
    expected_sha = manifest["layout_sha256"]
    if actual_sha != expected_sha:
        raise ToolingError(
            f"{layout_rel} sha256 {actual_sha} != cases.json "
            f"{expected_sha}. The geometry moved; update "
            "cases.json deliberately and mint a new record -- do not "
            f"leave a {verdict_noun} describing a GDS this repo no longer "
            "holds."
        )
    return actual_sha


def verify_committed_reports(
    manifest: dict,
    rec_id: str | None,
    *,
    reports_dir: str,
    repo_root: "str | os.PathLike",
    runner_rel: str,
    check_committed_case: Callable[[dict, str], list[str] | str],
    ok_message: str,
    pre_checks: Callable[[list[str]], None] | None = None,
) -> int:
    """The `--verify` loop `layout/erc/run_erc.py` and
    `layout/power/run_power.py`'s `verify()` delegate to: re-derive the
    COMMITTED reports, stdlib only, and return `EXIT_OK` / `EXIT_MISMATCH`.

    In order: resolve `rec_id` (`None` means `latest_record(reports_dir)`),
    print the banner, check the committed GDS digest against
    `manifest["layout_sha256"]`, run `pre_checks(failures)` if given, then
    one `check_committed_case(case, report_dir)` call per
    `manifest["cases"]` -- `  [ok] <name>`, or `  [FAIL] <name>` with each
    failure as a `      - ` bullet -- and finally the failure count on
    stderr, or `ok_message` when there is none. `runner_rel` is the re-run
    the digest failure names.

    What stays with each runner is the half that genuinely differs, passed
    in as callbacks: which report to read and how to assert it
    (`check_committed_case`), and anything that is not a case (power's
    budget record, `pre_checks`; ERC has none). `check_committed_case`
    returns the case's failures, or -- when the committed report is absent
    -- a single string saying so, which is counted without a `[FAIL]`
    banner: there was nothing to assert against, and the banner would claim
    a case was checked and failed.

    Was two inline copies of the same six steps (54 lines in `run_erc.py`,
    80 in `run_power.py`) that differed only in those callbacks and in
    `ok_message`. `reports_dir`/`repo_root` are parameters for the reason
    `reserve_record_slot` takes its directories.
    """
    rec_id = rec_id or latest_record(reports_dir)
    report_dir = os.path.join(reports_dir, rec_id)
    print(f"verifying committed reports in reports/{rec_id} (no klt needed)")
    failures: list[str] = []

    actual_sha = sha256(os.path.join(repo_root, manifest["layout"]))
    expected_sha = manifest["layout_sha256"]
    if actual_sha != expected_sha:
        failures.append(
            f"{manifest['layout']}: sha256 {actual_sha} != cases.json "
            f"{expected_sha} -- re-run {runner_rel}"
        )
    else:
        print(f"  [ok] {manifest['layout']} sha256 matches cases.json")

    if pre_checks is not None:
        pre_checks(failures)

    for case in manifest["cases"]:
        name = case["name"]
        case_failures = check_committed_case(case, report_dir)
        if isinstance(case_failures, str):
            failures.append(case_failures)
            continue
        case_failures = list(case_failures)
        if case_failures:
            failures.extend(f"{name}: {f}" for f in case_failures)
            print(f"  [FAIL] {name}")
            for failure in case_failures:
                print(f"      - {failure}")
        else:
            print(f"  [ok] {name}")

    if failures:
        print(f"\n{len(failures)} failure(s)", file=sys.stderr)
        return EXIT_MISMATCH
    print(ok_message)
    return EXIT_OK


def prepare_report_run(
    manifest: dict,
    toolchain_path: str,
    resolve_klt_fn: Callable[[dict, str | None], tuple[str, dict]],
    args: argparse.Namespace,
    repo_root: "str | os.PathLike",
    *,
    include_git_tag: bool = False,
    verdict_noun: str = "report",
) -> tuple[str, dict, str, dict | None]:
    """The pre-loop bootstrap of `layout/erc/run_erc.py` and
    `layout/power/run_power.py`'s `main()`; returns
    `(klt, identity, layout_sha, toolchain)`.

    In the order both runners always ran it: load `toolchain_path`, invoke
    the runner's own `resolve_klt_fn(pin, args.klt)`, refuse a moved layout
    (`verify_layout_digest` above, with `verdict_noun`), build the
    pinned-build provenance record -- only when minting, because
    `pinned_toolchain_record` launches the two `git` processes a `--check`
    run that writes no record has no use for (#1007) -- and print the
    `layout: ... klt: ...` header. `toolchain` is `None` under `--check`.

    `resolve_klt_fn` is a parameter rather than a call to `resolve_klt`
    above because the pinned identity fields, the pin path named in the
    error and the remediation hint genuinely differ between ERC and power
    (`klt power` also asserts the pip `klayout` version): each runner's
    `resolve_klt` wrapper stays, and is what its tests patch. Same reason
    for `include_git_tag`: the committed power records carry `klt_git_tag`
    and the ERC ones do not.

    Was two inline copies (19 lines in `run_erc.py`, 25 in `run_power.py`)
    of the pin load, the digest gate, the `--check` guard and the header.
    """
    pin = load_manifest(toolchain_path)
    klt, identity = resolve_klt_fn(pin, args.klt)
    layout_sha = verify_layout_digest(manifest, repo_root, verdict_noun=verdict_noun)
    toolchain = (
        None
        if args.check
        else pinned_toolchain_record(
            klt, pin, identity, repo_root, include_git_tag=include_git_tag
        )
    )
    print(f"layout: {manifest['layout']}   klt: {identity.get('version', 'unknown')}")
    return klt, identity, layout_sha, toolchain
