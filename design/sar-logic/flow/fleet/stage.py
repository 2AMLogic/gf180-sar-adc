#!/usr/bin/env python3
"""Stage the `repo-script` tarball that re-qualifies the SAR-logic flows on
the Spot batch fleet's heavy image (issue #754), then print the submit command.

The heavy image carries OpenROAD, klt and KLayout but bakes no PDK
(2AMLogic/2am#6548: `infra/aws/repo-script-batch.md` "OpenROAD / klt
place-and-route"), and the OpenROAD-backed steps have no runner on a dispatch
worker. So the job carries its deck: `klt pdk find --pdk gf180mcuD` resolves
the fleet store's install on this worker, and this prunes it to what the
SAR-logic drivers read -- `gf180mcu_fd_sc_mcu7t5v0`'s liberty, LEF, tech-LEF,
GDS, SPICE and Verilog views, `libs.tech/ngspice` (the harness's
`find_pdk()` accepts a tree only by `sm141064.ngspice`) and the variant-root
metadata `find_pdk()` reads for the revision -- and refuses a revision other
than `sim/toolchain.json`'s pin. The tarball is that deck beside the
repository at one commit; nothing is fetched and no PDK file is edited.

    python3 design/sar-logic/flow/fleet/stage.py --source-dir <checkout> \\
        --commit <sha> --flows design/sar-logic/flow/fleet/flows-1305.json \\
        --issue 1305 [--out <dir>]

The command it prints is the one from 2AMLogic/2am's `repo-script-batch.md`:
`infra/aws/repo-script-submit.py` (a 2am checkout), the heavy profile by
default, and `--wait-for-capacity 600` as the worker host rules require.
`--flows` names the flow list the job runs and `--issue` the issue it
evidences; both go into that command.

The KLayout LEF/DEF layer map ships too (issue #1305): the DEF->GDS merge
reads `<assets.klayout>/tech/<family>.map`, and a deck without it merges the
routing on KLayout's sequential default layer numbers -- the #754 job's GDS
carried its metal on `5/0`, `6/0`, ... , so `klt drc` checked none of it and
the response warned that its own DRC was unreliable. One 667-byte file,
`gf180mcu.map`, puts every routing layer where the deck looks for it.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

#: The flow tree's shared `git` reader (issue #352): no second copy here.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from flow_env import git  # noqa: E402

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
VARIANT = "gf180mcuD"
CELL_LIBRARY = "gf180mcu_fd_sc_mcu7t5v0"
#: The one standard-cell library the SAR-logic flows read, by view.
LIB_VIEWS = ("lib", "lef", "techlef", "gds", "spice", "verilog")
#: The harness's `find_pdk()` accepts a variant directory by this file alone.
TECH_DIRS = ("ngspice",)
#: The DEF->GDS merge's LEF/DEF layer map, under `libs.tech/klayout/tech/`:
#: the family-level file, since gf180mcu ships one map for every variant
#: (klt resolves `<variant>.map` first, then `<family>.map`). Without it the
#: merged routing lands on KLayout's default layer numbers (issue #1305).
KLAYOUT_TECH_MAPS = ("gf180mcu.map",)
#: Variant-root metadata: `SOURCES` is where the open_pdks revision is read.
ROOT_FILES = ("SOURCES",)
ROOT_DIRS = (".config",)
OUTPUT = "build/requal"


def die(msg: str) -> None:
    sys.exit(f"stage.py: {msg}")


def say(msg: str) -> None:
    print(f"[stage] {msg}", flush=True)


def pinned_open_pdks() -> str:
    return json.loads((REPO / "sim" / "toolchain.json").read_text())["open_pdks"]


def prune(variant_root: Path, dest: Path) -> None:
    dest.mkdir(parents=True)
    for name in ROOT_FILES:
        shutil.copy2(variant_root / name, dest / name)
    for name in ROOT_DIRS:
        if (variant_root / name).is_dir():
            shutil.copytree(variant_root / name, dest / name, symlinks=True)
    libs_tech = variant_root / "libs.tech"
    for name in TECH_DIRS:
        shutil.copytree(libs_tech / name, dest / "libs.tech" / name, symlinks=True)
    lib = variant_root / "libs.ref" / CELL_LIBRARY
    for view in LIB_VIEWS:
        if not (lib / view).is_dir():
            die(f"the install ships no {CELL_LIBRARY}/{view}")
        shutil.copytree(lib / view, dest / "libs.ref" / CELL_LIBRARY / view, symlinks=True)
    tech = variant_root / "libs.tech" / "klayout" / "tech"
    for name in KLAYOUT_TECH_MAPS:
        if not (tech / name).is_file():
            die(f"the install ships no libs.tech/klayout/tech/{name}: the fleet's DEF->GDS merge would "
                "put the routing on KLayout's default layer numbers and the deck would not check it")
        (dest / "libs.tech" / "klayout" / "tech").mkdir(parents=True)
        shutil.copy2(tech / name, dest / "libs.tech" / "klayout" / "tech" / name)


def tree_bytes(path: Path) -> int:
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file() and not p.is_symlink())


def submit_command(infra_repo, tarball, commit: str, out, *, flows: str, issue: str) -> str:
    """The printed `repo-script-submit.py` command. `--commit` is required
    here: on the `--tarball` path the submitter keeps the commit as passed and
    never infers one, so without it the job's `RS_SOURCE_COMMIT` is empty and
    every record would name the runner's synthetic HEAD. `--flows` is the
    flow list `run_flows.py` reads and `--issue` the issue the job evidences."""
    return (f"  python3 {infra_repo}/infra/aws/repo-script-submit.py --tarball {tarball} \\\n"
            f"      --commit {commit} \\\n"
            "      --script design/sar-logic/flow/fleet/run_flows.py \\\n"
            f'      --shard "--flows {flows}" \\\n'
            f"      --output {OUTPUT} --repo 2AMLogic/gf180-sar-adc --issue {issue} \\\n"
            f"      --out {out}/run --wait-for-capacity 600")


def main() -> None:
    ap = argparse.ArgumentParser(prog="design/sar-logic/flow/fleet/stage.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source-dir", required=True, help="a git checkout of this repository")
    ap.add_argument("--commit", required=True, help="the commit to archive (the drivers' source)")
    ap.add_argument("--out", default=f"/tmp/gf180-sar-adc-requal-{os.getpid()}", help="staging directory")
    ap.add_argument("--infra-repo", dest="infra_repo", default=str(Path.home() / "GitHub" / "2am"), help="a 2am checkout (the submitter)")
    ap.add_argument("--flows", required=True, help="the flow list the job runs (a flows-<issue>.json beside this script)")
    ap.add_argument("--issue", required=True, help="the issue the job evidences (the submitter's --issue)")
    args = ap.parse_args()

    if shutil.which("klt") is None:
        die("no klt on $PATH -- it resolves the gf180mcuD install to prune")
    found = subprocess.run(["klt", "pdk", "find", "--pdk", VARIANT, "--format", "json"], capture_output=True, text=True)
    if found.returncode != 0:
        die(f"klt pdk find --pdk {VARIANT} failed: no {VARIANT} install on this host\n{found.stderr}")
    pdk = json.loads(found.stdout)
    version = (pdk.get("version") or "").removeprefix("open_pdks ").strip()
    if version != pinned_open_pdks():
        die(f"{VARIANT} at {pdk.get('root')} is open_pdks {version!r}, not sim/toolchain.json's pin "
            f"{pinned_open_pdks()!r}; install the pinned revision first")
    variant_root = Path(pdk["assets"]["libs_ref"]).parent
    say(f"{VARIANT}: open_pdks {version} ({pdk.get('resolved_via')}), install bundle {pdk.get('install', {}).get('sha256', 'unrecorded')}")

    source = Path(args.source_dir).resolve()
    commit = git(source, "rev-parse", "--verify", f"{args.commit}^{{commit}}")
    if not commit:
        die(f"{args.commit} is not a commit in {source}")
    out = Path(args.out)
    src = out / "src"
    if out.exists() and any(out.iterdir()):
        die(f"--out {out} is not empty; pass a fresh --out")
    src.mkdir(parents=True)
    # Written to a file rather than captured: the shared reader is text-only.
    archive = out / "source.tar"
    git(source, "archive", "--format=tar", f"--output={archive}", args.commit)
    if not archive.is_file():
        die(f"git archive {args.commit} wrote nothing")
    with tarfile.open(archive) as tar:
        tar.extractall(src, filter="data")
    archive.unlink()
    prune(variant_root, src / "pdk" / VARIANT)
    say(f"deck {tree_bytes(src / 'pdk') / 1e6:.0f} MB uncompressed")

    tarball = out / "source.tar.gz"
    with tarfile.open(tarball, "w:gz") as tar:
        tar.add(src, arcname=".")
    shutil.rmtree(src)
    say(f"tarball {tarball.stat().st_size / 1e6:.1f} MB, commit {args.commit[:8]}")

    print(f"\nSubmit it (the heavy image is the submitter's default profile):\n\n"
          f"{submit_command(args.infra_repo, tarball, commit, out, flows=args.flows, issue=args.issue)}\n")


if __name__ == "__main__":
    main()
