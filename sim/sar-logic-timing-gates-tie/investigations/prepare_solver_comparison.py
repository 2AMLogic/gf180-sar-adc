"""Prepare the four ngspice decks for the single-corner solver comparison (#1270)."""

import argparse
import sys
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

EXPERIMENT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EXPERIMENT.parent))

from harness import batch, pdk, testbench
from harness.corners import CORNERS, PvtPoint

NETLIST_SHA = "2a6bfef48cd5ae0cb9677219dd39c977a34e7b634986558248d565118e454fc1"
MANIFEST_SHA = "9964dee70c546b06eb02f053f7205dd7dec3f625e8d5df44ac93e24ffff5c2e9"
OPEN_PDKS = "f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"
PROFILES = {
    "default": (),
    "reltol": ("reltol=1e-4",),
    "gear": ("method=gear",),
    "reltol-gear": ("reltol=1e-4 method=gear",),
}


def prepare(directory: Path) -> Path:
    tb = testbench.load(EXPERIMENT)
    for path, expected in (
        (tb.netlist, NETLIST_SHA),
        (tb.directory / "tb.json", MANIFEST_SHA),
    ):
        if sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f"{path.name} differs from the November reference")
    models = pdk.find_pdk("gf180mcuD")
    if models.variant != "gf180mcuD" or models.version != OPEN_PDKS:
        raise ValueError(
            f"expected gf180mcuD at {OPEN_PDKS}, found {models.variant}@{models.version}"
        )

    point = PvtPoint(CORNERS["sf"], 27.0, 2.97)
    # The RC-delayed strobe reaches 75% of VDD inside the settled drdy window.
    # Discard conversion 1 as in the manifest. Keep the continuous dev_tie check.
    trace = tuple(
        f"meas tran code_{rise} FIND v(tie_code) WHEN v(tie_drdyg)=2.2275 RISE={rise}"
        for rise in range(2, 9)
    )
    observed = replace(
        tb,
        analyses=(
            *tb.analyses,
            "option",
            *trace,
            "let last_time = time[length(time)-1]",
            "print last_time",
        ),
    )
    decks = {}
    units = []
    for name, options in PROFILES.items():
        build = batch.build_deck_request(
            replace(observed, options=(*tb.options, *options)),
            models,
            [point],
            timeout_s=2400,
            num_threads=1,
            save_measured=True,
        )
        decks[name] = build.decks[point.corner_id]
        units.append({**build.request["decks"][0], "id": name, "deck": f"{name}.spice"})

    # One worker host runs all four profiles concurrently. Give each ngspice
    # process the full November timeout, within the sim fleet's 3600 s ceiling.
    request = {
        **build.request,
        "backend": "batch",
        "decks": units,
        "options": {"timeout_s": 2400, "max_workers": len(units)},
        "batch": {"job_timeout_s": 3600},
    }
    digest = sha256(batch.request_text(request).encode()).hexdigest()
    return batch.write_deck_request(
        batch.DeckRequest(request, decks, build.staged, digest), directory
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "directory",
        type=Path,
        help="output directory for the request and staged inputs",
    )
    print(prepare(parser.parse_args().directory))
