"""Prepare the isolated two-profile retry of the exact-tie solver comparison (#1270).

Operator ruling of 2026-12-21 (attended ``/fleet:decide`` round
``20261220-r46``, ``r46-w15``): one bounded retry of the ``default`` and
``reltol`` profiles, matched and isolated, at 7200 s each, with no retries.
The Gear profiles are not included and wait for their own decision.

``python3 prepare_solver_retry.py <four-profile inputs> <output directory>``
reads the request ``prepare_solver_comparison.py`` wrote from the pinned
checkout ``b471950c`` and writes a two-unit request that keeps the
``default`` and ``reltol`` wrappers, the netlist fragment and the staged PDK
models byte for byte. Only the execution conditions change:

- each unit is the only unit of its own fleet job (``max_units_per_job`` 1)
  on its own worker, with a worker pool of one and one ngspice thread;
- the ``simlong`` profile, whose whole-job ceiling is 7200 s, bounds each job
  at 7200 s, and each unit's engine timeout is 7080 s, the bound less the
  fleet's 120 s runner reserve, so a unit that does not finish ends by its
  own timeout and keeps its transcript and completion record;
- ``max_launch_attempts`` 1: a Spot reclaim is not relaunched, which is the
  ruling's "no retries".
"""

import argparse
import json
import shutil
import sys
from hashlib import sha256
from pathlib import Path

EXPERIMENT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EXPERIMENT.parent))

from harness import batch

FOUR_PROFILE_SHA = "e5c6221c9c3797734af38e38542b4ec1ee37a671023f1f154cb26618a25231c0"
WRAPPER_SHA = {
    "default": "5be74bdc0e84cdf2652264dcbe43a25ac477742e5ccd2cee737fd26464b2ae73",
    "reltol": "2271df598046b50bcba541a35dc0ea190f59a81cb6ebbc280e472586ba3ebc59",
}
STAGED_SHA = {
    "tb.spice": "2a6bfef48cd5ae0cb9677219dd39c977a34e7b634986558248d565118e454fc1",
    "pdk/design.ngspice": "7e222f050318388f37543a64fbd0be55cc15e4b93f57501a09f7c159c4c9e561",
    "pdk/sm141064.ngspice": "f6f4a96e18fc5ad11270ad3451aaecc7ac37fc81eb61e15b0d7d94c7bc594a24",
    "pdk/sm141064.spice": "f6f4a96e18fc5ad11270ad3451aaecc7ac37fc81eb61e15b0d7d94c7bc594a24",
    "pdk/sm141064_mim.spice": "9b85cd009968d9aeb6b61046b24a63f39d6a463c4e4aee3949c8fd183c06666f",
}
PROFILES = ("default", "reltol")
JOB_BOUND_S = 7200
RUNNER_RESERVE_S = 120
UNIT_TIMEOUT_S = JOB_BOUND_S - RUNNER_RESERVE_S


def _digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def prepare(inputs: Path, directory: Path) -> Path:
    four = json.loads((inputs / batch.DECK_REQUEST_NAME).read_text())
    if _digest(inputs / batch.DECK_REQUEST_NAME) != FOUR_PROFILE_SHA:
        raise ValueError(f"{inputs / batch.DECK_REQUEST_NAME} is not the #1274 request")
    units = {unit["id"]: unit for unit in four["decks"]}
    decks = {}
    for name in PROFILES:
        path = inputs / units[name]["deck"]
        if _digest(path) != WRAPPER_SHA[name]:
            raise ValueError(f"{path.name} differs from the #1274 wrapper")
        decks[name] = path.read_text()
    # Every file a unit reads: present and byte for byte the pinned one.
    for name in PROFILES:
        listed = {entry["path"] for entry in units[name]["inputs"]}
        if listed != set(STAGED_SHA):
            raise ValueError(f"{name} lists staged inputs other than the pinned set")
    for rel, expected in STAGED_SHA.items():
        path = inputs / rel
        if not path.is_file():
            raise ValueError(f"staged input {rel} is missing from {inputs}")
        if _digest(path) != expected:
            raise ValueError(f"staged input {rel} differs from the #1274 input")
    wrappers = {unit["deck"] for unit in four["decks"]}
    staged = sorted(
        path
        for path in inputs.rglob("*")
        if path.is_file()
        and path.name not in wrappers
        and path.name != batch.DECK_REQUEST_NAME
    )

    directory.mkdir(parents=True, exist_ok=True)
    for path in staged:
        target = directory / path.relative_to(inputs)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
    for name, deck in decks.items():
        (directory / f"{name}.spice").write_text(deck)

    request = {
        **{
            key: value
            for key, value in four.items()
            if key not in ("decks", "options", "batch")
        },
        "backend": "batch",
        "decks": [
            {**units[name], "deck": f"{name}.spice", "timeout_s": UNIT_TIMEOUT_S}
            for name in PROFILES
        ],
        "options": {"timeout_s": UNIT_TIMEOUT_S, "max_workers": 1},
        "batch": {
            "job_timeout_s": JOB_BOUND_S,
            "image_profile": "simlong",
            "max_units_per_job": 1,
            "max_launch_attempts": 1,
        },
    }
    text = batch.request_text(request)
    path = directory / batch.DECK_REQUEST_NAME
    path.write_text(text)
    print(sha256(text.encode()).hexdigest(), path)
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "inputs", type=Path, help="directory prepare_solver_comparison.py wrote"
    )
    parser.add_argument(
        "directory", type=Path, help="output directory for the retry request"
    )
    args = parser.parse_args()
    prepare(args.inputs, args.directory)
