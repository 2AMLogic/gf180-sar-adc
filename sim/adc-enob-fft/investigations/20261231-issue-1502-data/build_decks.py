#!/usr/bin/env python3
"""Pack the four required corners into two `klt sim` deck-list requests.

Run after build_requests.py, whose output directory this extends:

  build_decks.py --req OUT --template capture-tail.cir
  klt sim OUT/decks-<mode>.json --backend batch -o RUNS/<mode> --wait-for-capacity 600

capture-tail.cir (beside this script) is the analysis/measurement tail, from
`.temp` on, of a klt-generated corner.cir; every unit gets the same capture.

The units were submitted as these two deck-list requests. Five units were killed
(exit -9) with 8 workers; they were rerun unchanged as a third deck list holding
only those ids, with options.max_workers = 3.
"""
import argparse, json
from pathlib import Path

CORNERS = (("tt", "3p63"), ("ff", "2p97"), ("ff", "3p63"), ("ss", "2p97"))
SECTIONS = {
    "tt": ("typical", "res_typical", "bjt_typical", "diode_typical",
           "moscap_typical", "mimcap_typical"),
    "ss": ("ss", "res_ss", "bjt_ss", "diode_ss", "moscap_ss", "mimcap_ss"),
    "ff": ("ff", "res_ff", "bjt_ff", "diode_ff", "moscap_ff", "mimcap_ff"),
}

p = argparse.ArgumentParser()
p.add_argument("--req", required=True, type=Path)
p.add_argument("--template", required=True, type=Path)
args = p.parse_args()

text = args.template.read_text()
tail = text[text.index("\n.temp "):]

# The deck transport refuses absolute paths, so point the bodies at the
# model copies relative to the deck directory.
for body in args.req.glob("deck*.spice"):
    lines = body.read_text().split("\n")
    pdk = body.name.split("-")[1]
    lines = [f'.include "{pdk}/design.ngspice"'
             if l.startswith(".include") and l.endswith('design.ngspice"') else l
             for l in lines]
    body.write_text("\n".join(lines))

(args.req / "init").mkdir(exist_ok=True)
for mode, extra in (("nocompat", []), ("hsa", ["set ngbehavior=hsa"])):
    init = args.req / "init" / f"{mode}.spiceinit"
    init.write_text("\n".join(extra + ["set numdgt=10", "set num_threads=1"]) + "\n")
    decks = []
    for deck in ("deckold", "decknew"):
        for pdk in ("pdkold", "pdknew"):
            for proc, vtag in CORNERS:
                uid = f"{deck}-{pdk}-{mode}-{proc}-{vtag}"
                cards = "".join(f".lib {pdk}/sm141064.ngspice {s}\n" for s in SECTIONS[proc])
                (args.req / f"{uid}.cir").write_text(
                    "* issue 1502 unit deck\n" + cards +
                    f".include {deck}-{pdk}-{vtag}.spice" + tail)
                decks.append({"id": uid, "deck": f"{uid}.cir", "timeout_s": 1700,
                              "inputs": [{"path": f"init/{mode}.spiceinit",
                                          "name": ".spiceinit"}]})
    (args.req / f"decks-{mode}.json").write_text(json.dumps({
        "models": {"pdk": "gf180mcuD"}, "decks": decks,
        "options": {"max_workers": 8}}, indent=1) + "\n")
