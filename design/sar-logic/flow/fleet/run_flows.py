#!/usr/bin/env python3
"""Run the SAR-logic flow drivers as they are on a Spot `repo-script` heavy
job, and collect what they mint under one declared output (issue #754).

The OpenROAD-backed steps (`klt place-and-route`, `klt sta`) have no runner on
a dispatch worker, so the re-qualification under open_pdks f6eeac7 runs them
on the fleet's heavy image instead (2AMLogic/2am#6548). This script changes no
driver: each one runs as its own subprocess with the deck the job carries
(`stage.py` prunes the worker's gf180mcuD install into the tarball, because
the heavy image bakes no PDK) and mints its own record. The flows and the
record each supersedes come from the JSON spec named by `--flows`.

Runs from the source root. Everything it collects lands under `build/requal`,
the job's declared `--output`:

    fleet.json           the job (EDA_JOB_ID), the submitted commit and tarball
                         digest, the image and tool versions, `klt pdk find`
                         on the shipped deck, and per flow its exit code,
                         record and the files it wrote
    tree/<repo path>     every file the flows added or rewrote, at its
                         repository path, so copying them back is a `cp`
    committed/           the committed `sar_ctrl.{def,gds,v}` the flows started
                         from, and `sar_ctrl.drc.json`: that committed GDS
                         under the image's own deck, the baseline the
                         regenerated macro's DRC count is read against

Two things a reader of the collected records needs, both handled here rather
than left to the order of a shell loop:

* `pnr_sar_ctrl.py` rewrites `layout/adc-top/sar_ctrl/sar_ctrl.{def,gds,v}` in
  place, so the order of the JSON is the order that reads right: #754 ran it
  LAST so the LVS, STA and no-net runs read the committed layout, and never
  copied the regenerated trio back; #1305 runs it FIRST so every later flow
  reads the re-routed macro, and the trio is copied back from `tree/` and
  committed. Either way `fleet.json` records the committed trio's hashes
  beside the regenerated one's.
* after each flow its outputs are committed in the job's synthetic work tree,
  so the next driver's working-tree check reads a clean tree and says so.
  Without that, the second record would call itself DIRTY for the first one's
  fresh reports. No driver reads HEAD for provenance any more
  (`klt_env.source_commit`), so those commits rename nothing.

Two per-flow keys, both optional (issue #1305):

* `"pip"`: a list of pip requirement specifiers. The flow then runs in its
  own venv under `build/venvs/<name>/` -- no system site packages, so nothing
  of the image's own `klt` leaks in -- with that venv's `bin` first on `PATH`.
  That is how one job mixes the image's klt with a driver that insists on a
  pinned build (`sta_postroute_spef.py` checks `klt 0.8.0` exactly).
* `"@record:<flow>"` in an argument: replaced by the record id an EARLIER flow
  minted (the id its record file is named by), so a driver that pins a
  predecessor's receipt by id can run in the same job as the predecessor.

Exit 0 when every flow ran to a record: exit 0 is a met verdict, 1 or 2 a
recorded verdict (a failing corner, an LVS mismatch, tap-distance markers left
on the routed GDS) that `fleet.json` carries as such. Exit 1 when a flow
crashed or minted no record, so a missing record is never read as a pass.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path

#: The flow tree's shared provenance plumbing: its `git` readers and its one
#: file hasher, so this payload adds no second copy of either (issues #352,
#: #801). `flow_env` lives one directory up.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from flow_env import git as _git  # noqa: E402
from flow_env import sha256  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[4]
OUT = Path("build/requal")
TREE = OUT / "tree"
#: Per-flow venvs (`"pip"`), outside OUT so the job's declared output never
#: collects them; `build/` is git-excluded below either way.
VENV_ROOT = Path("build/venvs")
#: Exit codes a driver uses for a verdict it recorded: `run_sar_ctrl_lvs.py`
#: 2 (mismatch), `sta_sar_ctrl_postroute.py` 1 (a failing corner) / 2 (gate
#: broken), `prove_no_net_sar_ctrl.py` 2 (divergence), `pnr_sar_ctrl.py` 1
#: (not routed, or the tap-distance rules unmet).
VERDICT_CODES = {1, 2}
#: What `pnr_sar_ctrl.py` rewrites in place (see the module docstring).
ROUTED_TRIO = tuple(f"layout/adc-top/sar_ctrl/sar_ctrl{ext}" for ext in (".def", ".gds", ".v"))
#: Where the flow drivers mint their evidence records: by directory, and the
#: one driver that writes its record inside its own report directory
#: (`design/sar-logic/tb/run_functional*.py`: `reports/<rid>/record.md`).
RECORD_PREFIXES = ("design/sar-logic/flow/sar_ctrl/records/", "layout/lvs/sar_ctrl/records/")
RECORD_IN_REPORT = re.compile(r"^.+/reports/[^/]+/record\.md$")
RECORD_ID = re.compile(r"^[^.]+")
TAIL = 2000


def first_line(argv: list[str]) -> str:
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, check=False)
    except OSError as exc:
        return str(exc)
    return (proc.stdout + proc.stderr).strip().splitlines()[0] if (proc.stdout + proc.stderr).strip() else ""


def git(*args: str) -> str:
    """`flow_env.git`, refusing a `commit` that did not move HEAD -- the one
    command here whose silence is ambiguous (the shared reader returns `""`
    both for a command with no output and for a failure)."""
    before = _git(REPO_ROOT, "rev-parse", "HEAD")
    out = _git(REPO_ROOT, *args)
    if "commit" in args and _git(REPO_ROOT, "rev-parse", "HEAD") == before:
        sys.exit(f"git {' '.join(args)} did not move HEAD")
    return out


def image_identity() -> dict:
    """The image's own manifest if it publishes one, else the instance
    metadata service's AMI id and type -- the two `run.json` also carries."""
    identity: dict = {}
    manifest = Path("/etc/eda-batch-image.json")
    if manifest.is_file():
        try:
            identity["manifest"] = json.loads(manifest.read_text())
        except (OSError, json.JSONDecodeError):
            identity["manifest"] = "unreadable"
    imds = "http://169.254.169.254/latest"
    try:
        token = urllib.request.urlopen(
            urllib.request.Request(f"{imds}/api/token", method="PUT",
                                   headers={"X-aws-ec2-metadata-token-ttl-seconds": "60"}), timeout=3
        ).read().decode()
        for key in ("ami-id", "instance-type"):
            req = urllib.request.Request(f"{imds}/meta-data/{key}", headers={"X-aws-ec2-metadata-token": token})
            identity[key] = urllib.request.urlopen(req, timeout=3).read().decode()
    except OSError as exc:
        identity["metadata_error"] = str(exc)
    return identity


def klayout_python() -> str:
    """An interpreter that imports `klayout.db`: `klt`'s own, so the drivers
    edit GDS with the KLayout build klt then checks it with."""
    klt = shutil.which("klt")
    candidates = []
    if klt:
        with open(os.path.realpath(klt), encoding="utf-8", errors="replace") as fh:
            first = fh.readline().strip()
        if first.startswith("#!"):
            candidates.append(first[2:].strip().split()[0])
    candidates.append(sys.executable)
    for candidate in candidates:
        probe = subprocess.run([candidate, "-c", "import klayout.db"], capture_output=True, check=False)
        if probe.returncode == 0:
            return candidate
    sys.exit("no interpreter here imports klayout.db; the LVS and P&R drivers need it")


def committed_drc(gds: Path, env: dict) -> dict:
    """`klt drc --deck gf180mcu` of the COMMITTED macro under the image's own
    deck -- `pnr_sar_ctrl.py`'s DRC step, run on the archived copy, so the
    regenerated macro's violation count has its like-for-like baseline. The
    superseded record's markers were counted by an older deck whose rule set
    has since moved on, so without this a moved count cannot be read as the
    re-route's or the deck's. Exit 3 is a verdict, not a crash.
    """
    proc = subprocess.run(["klt", "drc", str(gds), "--deck", "gf180mcu", "--format", "json"],
                          capture_output=True, text=True, env=env, check=False)
    summary = {"exit_code": proc.returncode, "command": ["klt", "drc", ROUTED_TRIO[1], "--deck", "gf180mcu"]}
    if proc.returncode not in (0, 3):
        summary["error"] = proc.stderr[-TAIL:]
        return summary
    try:
        report = json.loads(proc.stdout)
    except json.JSONDecodeError:
        summary["error"] = "klt drc emitted invalid JSON: " + proc.stdout[-TAIL:]
        return summary
    (gds.parent / "sar_ctrl.drc.json").write_text(proc.stdout)
    summary.update({k: report.get(k) for k in ("status", "violation_count", "rule_counts", "source_cell_rollup")})
    return summary


def changed_paths(repo_root: Path = REPO_ROOT) -> list[str]:
    """Files `git status` reports, renames by destination, sorted.

    `-uall` lists every file of a wholly-untracked directory: the default
    collapses it to one `dir/` entry, which the copy loop's `is_file()` filter
    would skip, dropping a flow's whole new report directory (the LVS driver
    writes `reports/<rec_id>/`). Not `flow_env.git_status_porcelain`, which
    `working_tree_dirty` shares for a different purpose.
    """
    # `flow_env.git` strips the output, so the first line may lose its leading
    # status column: split off the code instead of slicing `line[3:]`.
    paths = []
    for line in _git(repo_root, "status", "--porcelain", "-uall").splitlines():
        path = line.split(None, 1)[1].strip().strip('"')
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        paths.append(path)
    return sorted(paths)


def is_record(rel: str) -> bool:
    """Is `rel` an evidence record a driver minted? See `RECORD_PREFIXES`."""
    return rel.startswith(RECORD_PREFIXES) or bool(RECORD_IN_REPORT.match(rel))


def record_of(rel: str) -> str:
    """The record id a record file is named by: the file name up to its first
    `.` (`records/<rid>.<lib>.<kind>.md`), else -- `reports/<rid>/record.md`
    -- its report directory's name."""
    name = rel.rsplit("/", 1)[-1]
    return rel.rsplit("/", 2)[-2] if name == "record.md" else RECORD_ID.match(name).group()


def resolve_args(args: list[str], record_ids: dict[str, str]) -> list[str]:
    """Every `@record:<flow>` in an argument becomes the record id that
    earlier flow minted; an argument without one passes through unchanged. A
    flow that is not in `record_ids` -- not run yet, or run without minting a
    record -- is a usage error naming the argument, never an empty id."""
    out = []
    for arg in args:
        def sub(match: re.Match) -> str:
            name = match.group(1)
            if name not in record_ids:
                sys.exit(f"{arg}: no record minted by {name}; minted so far: {record_ids}")
            return record_ids[name]
        out.append(re.sub(r"@record:([A-Za-z0-9_]+)", sub, arg))
    return out


def flow_venv(name: str, pip: list[str], py: str, env: dict) -> tuple[str, dict]:
    """A fresh venv with `pip` installed in it: `(its python, the flow's env
    with the venv's `bin` first on PATH)`. No system site packages, so what
    runs is what was pinned and nothing of the image's own `klt` answers for
    it; a failed install exits the job rather than running the flow on the
    image's tool (the log is collected under OUT)."""
    venv = VENV_ROOT / name
    if venv.exists():
        shutil.rmtree(venv)
    venv.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([py, "-m", "venv", str(venv)], check=True)
    vpy = str(venv / "bin" / "python")
    proc = subprocess.run(
        [vpy, "-m", "pip", "install", "--quiet", "--no-cache-dir", *pip],
        capture_output=True, text=True, env=env, check=False,
    )
    (OUT / f"{name}.pip.log").write_text(proc.stdout[-TAIL * 4:] + proc.stderr[-TAIL * 4:])
    if proc.returncode != 0:
        sys.exit(f"pip install for flow {name} exited {proc.returncode}; see {name}.pip.log")
    return vpy, {**env, "PATH": f"{venv / 'bin'}:{env.get('PATH', '')}"}


def run_flow(
    name: str, script: str, args: list[str], py: str, env: dict,
    *, pip: list[str] | None = None, record_ids: dict[str, str] | None = None,
) -> dict:
    args = resolve_args(args, record_ids or {})
    if pip:
        py, env = flow_venv(name, pip, py, env)
    print(f"[{name}] {py} {script} {' '.join(args)}", flush=True)
    proc = subprocess.run([py, script, *args], capture_output=True, text=True, env=env, check=False)
    (OUT / f"{name}.stdout").write_text(proc.stdout[-TAIL * 4:])
    (OUT / f"{name}.stderr").write_text(proc.stderr[-TAIL * 4:])
    files = changed_paths()
    for rel in files:
        src = Path(rel)
        if src.is_file():
            (TREE / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, TREE / rel)
    records = [f for f in files if is_record(f)]
    git("add", "-A")
    git("-c", "user.name=repo-script", "-c", "user.email=repo-script@localhost", "-c", "commit.gpgsign=false",
        "commit", "-q", "--allow-empty", "--no-verify", "-m", f"flow outputs: {name}")
    return {
        "name": name,
        "script": script,
        "args": args,
        "pip": pip or [],
        "exit_code": proc.returncode,
        "verdict": "met" if proc.returncode == 0 else "recorded" if proc.returncode in VERDICT_CODES else "crashed",
        "records": records,
        "record_id": record_of(records[0]) if records else "",
        "files": files,
        "stderr_tail": proc.stderr[-TAIL:],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--flows", required=True,
                    help="JSON list of {name, script, args[, pip]} objects, run in order; an argument "
                         "'@record:<flow>' takes an earlier flow's record id")
    args = ap.parse_args()
    os.chdir(REPO_ROOT)  # OUT, `pdk` and the copy loop's paths are cwd-relative
    OUT.mkdir(parents=True, exist_ok=True)
    TREE.mkdir(parents=True, exist_ok=True)
    # The output tree is the job's, not a flow's: keep it out of `git status`,
    # so it is neither collected into itself nor committed after a flow.
    exclude = Path(".git") / "info" / "exclude"
    exclude.parent.mkdir(parents=True, exist_ok=True)
    with exclude.open("a", encoding="utf-8") as fh:
        fh.write("\nbuild/\n")

    pdk_root = os.path.abspath("pdk")
    env = dict(os.environ, PDK_ROOT=pdk_root, PDK="gf180mcuD")
    py = klayout_python()
    base = git("rev-parse", "HEAD")
    find = subprocess.run(["klt", "pdk", "find", "--pdk", "gf180mcuD", "--format", "json"],
                          capture_output=True, text=True, env=env, check=False)
    try:
        found = json.loads(find.stdout)
        found = {k: found.get(k) for k in ("variant", "version", "resolved_via", "compatibility", "install")}
    except json.JSONDecodeError:
        found = {"error": find.stderr[-TAIL:]}
    fleet = {
        "job_id": os.environ.get("EDA_JOB_ID", ""),
        "rs_commit": os.environ.get("RS_COMMIT", ""),
        "rs_src_sha256": os.environ.get("RS_SRC_SHA256", ""),
        "rs_synthetic_head": os.environ.get("RS_SYNTHETIC_HEAD", ""),
        "job_tree_base": base,
        "image": image_identity(),
        "tools": {
            "klt": first_line(["klt", "--version"]),
            "openroad": first_line(["openroad", "-version"]),
            "yosys": first_line(["yosys", "-V"]),
            "python": py,
            "klayout": first_line([py, "-c", "import klayout; print(klayout.__version__)"]),
        },
        "pdk_root": "pdk (relative to the source root)",
        "pdk_find": found,
        "flows": [],
    }
    # The committed trio, hashed from the job tree's base commit: archived
    # from it into the output tree, then the shared hasher, as for the
    # regenerated files. (P&R, the last flow, has already rewritten them.)
    kept_dir = OUT / "committed"
    kept_tar = OUT / "committed.tar"
    git("archive", "--format=tar", f"--output={kept_tar}", base, *ROUTED_TRIO)
    if not kept_tar.is_file():
        sys.exit(f"git archive of the committed {ROUTED_TRIO} wrote nothing")
    kept_dir.mkdir(parents=True, exist_ok=True)
    with tarfile.open(kept_tar) as tar:
        tar.extractall(kept_dir, filter="data")
    kept_tar.unlink()
    committed = {p: sha256(kept_dir / p) for p in ROUTED_TRIO}
    fleet["committed_drc"] = committed_drc(kept_dir / ROUTED_TRIO[1], env)
    crashed = False
    record_ids: dict[str, str] = {}
    for flow in json.loads(Path(args.flows).read_text()):
        result = run_flow(
            flow["name"], flow["script"], flow["args"], py, env,
            pip=flow.get("pip"), record_ids=record_ids,
        )
        fleet["flows"].append(result)
        if result["record_id"]:
            record_ids[flow["name"]] = result["record_id"]
        crashed |= result["verdict"] == "crashed" or not result["records"]
        print(f"[{flow['name']}] exit {result['exit_code']} ({result['verdict']}): {result['records']}", flush=True)
    regenerated = {p: sha256(p) for p in ROUTED_TRIO if Path(p).is_file()}
    fleet["routed_trio_sha256"] = {
        "committed": committed,
        "regenerated": regenerated,
        "identical": {p: committed[p] == regenerated.get(p) for p in committed},
    }
    (OUT / "fleet.json").write_text(json.dumps(fleet, indent=2) + "\n")
    return 1 if crashed else 0


if __name__ == "__main__":
    sys.exit(main())
