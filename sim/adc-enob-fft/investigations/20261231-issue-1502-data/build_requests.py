#!/usr/bin/env python3
"""Build the deck x model-set x compat-mode request matrix for issue #1502.

Usage:
  build_requests.py --repo ROOT --restored DIR --pdk-old NGDIR --pdk-new NGDIR --out DIR

--restored is a `klt artifact get --all` restore of the December manifest.
NGDIR is a gf180mcuD/libs.tech/ngspice directory. This writes the netlist
bodies that build_decks.py packs into the requests that were actually run.
"""
import argparse, hashlib, json, shutil
from pathlib import Path

REC_OLD = "20261007-072721-800bf53"
REC_NEW = "20261231-173416-a70a81e"
DECK_SHA = {  # recorded source SHA-256 of each network testbench netlist
    "deckold": "a26ae38e406297db57f92d4a253f66596506c1ae67c71ecf7472903c7446339c",
    "decknew": "1101f1422d857f579e92dd3c55523ecffd60346521c8a7b7922b490ce7f92d42",
}
SUPPLIES = {"2p97": "2.97", "3p30": "3.3", "3p63": "3.63"}

p = argparse.ArgumentParser()
for a in ("repo", "restored", "pdk-old", "pdk-new", "out"):
    p.add_argument("--" + a, required=True, type=Path)
args = p.parse_args()

exp = "sim/adc-enob-fft"
snaps = {
    "deckold": args.repo / exp / "netlist-snapshots" / f"{REC_OLD}.spice",
    "decknew": args.restored / exp / "netlist-snapshots" / f"{REC_NEW}.spice",
}
fragments = {}
for name, path in snaps.items():
    raw = path.read_bytes().split(b"\n", 4)[4]  # drop 4-line provenance header
    assert hashlib.sha256(raw).hexdigest() == DECK_SHA[name], name
    fragments[name] = raw.decode()

# December generated body = harness header + the December fragment verbatim.
body = (args.restored / exp / "netlist-snapshots" /
        f"{REC_NEW}.batch-body.vdd0-2p97v.spice").read_text()
assert body.endswith(fragments["decknew"])
header = body[: -len(fragments["decknew"])]
template = json.loads((args.restored / exp / "corners" / REC_NEW /
                       "klt-request.vdd0-2p97v.json").read_text())

args.out.mkdir(parents=True, exist_ok=True)
pdks = {"pdkold": args.pdk_old, "pdknew": args.pdk_new}
for pdk, src in pdks.items():
    dst = args.out / pdk
    dst.mkdir(exist_ok=True)
    for f in [*src.glob("*.ngspice"), *src.glob("*.spice")]:  # f6eeac7 cross-references .spice
        shutil.copyfile(f, dst / f.name)

for deck, fragment in fragments.items():
    for pdk in pdks:
        models = (args.out / pdk).resolve()
        for vtag, vdd in SUPPLIES.items():
            lines = header.split("\n")
            lines = [f".param vdd_val={vdd}" if l.startswith(".param vdd_val=")
                     else f'.include "{models / "design.ngspice"}"'
                     if l.startswith(".include") and l.endswith('design.ngspice"')
                     else l for l in lines]
            netlist = f"{deck}-{pdk}-{vtag}.spice"
            (args.out / netlist).write_text("\n".join(lines) + fragment)
            for mode in ("nocompat", "hsa"):
                req = json.loads(json.dumps(template))
                req["netlist"] = netlist
                req["models"]["lib"] = str(models / "sm141064.ngspice")
                req["options"]["stage_model_inputs"] = True
                req["options"]["timeout_s"] = 3480  # under the fleet whole-job ceiling
                if mode == "hsa":
                    req["options"]["ngspice_init"].insert(0, "set ngbehavior=hsa")
                (args.out / f"{deck}-{pdk}-{mode}-{vtag}.request.json").write_text(
                    json.dumps(req, indent=1) + "\n")
