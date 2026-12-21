#!/usr/bin/env python3
"""Issue #1347: build the 36 per-corner `klt sim` requests (and bodies) the record ran.

Run order (from the repo root, with sim/.work/issue-1347/ as the work tree and
the pinned PDK found by sim/harness/pdk.py -- ~/.ciel/gf180mcuD at open_pdks
f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7 on this host):
  python3 sim/adc-enob-fft/investigations/20261221-issue-1347-data/setup_variants.py
  python3 sim/adc-enob-fft/investigations/20261221-issue-1347-data/build_requests.py [OUT]
then submit each request with
  klt sim <request.json> --backend batch --submit-only --wait-for-capacity 600 --format json
  (stdout is the receipt, saved as <DATA>/jobs/<name>.submit.json)
and collect with
  klt sim <request.json> --backend batch --attach <job_id> -o <outdir> --format json
  (outdir = sim/.work/issue-1347/out/<name>)

All 36 are extracted 256-sample captures at 2.97 V, one corner per request,
timeout 3300 s (a 256-sample extracted corner took 1138-1331 s / 18.7 GB peak
RSS on the #935/#943 fleet runs):

  <width>-<tone>-<proc>-<temp>c-2p97v
    width  w150 | w175   acquisition-leg T-gates at 1.5x | 1.75x
    tone   t125 | t115   bin 125 (488281.25 Hz) | bin 115 (449218.75 Hz)
    proc   ss | tt | ff, temp -40 | 27 | 125 C
"""
import hashlib
import json
import pathlib
import sys

SIM = pathlib.Path(__file__).resolve().parents[3]
DATA = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(SIM))
from harness import batch as B, corners as C, pdk as P, testbench as T  # noqa: E402

WORK = SIM / ".work" / "issue-1347"
OUT = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else WORK / "req"
pdk = P.find_pdk()
PROCS = ("ss", "tt", "ff")
TEMPS = (-40, 27, 125)
LEGS = (("w150", "t125"), ("w150", "t115"), ("w175", "t125"), ("w175", "t115"))


def emit(sub, name, tb, plan, proc, temps, supply, timeout):
    req = B.build_request(tb, pdk, plan, C.resolve_corners([proc]), temps,
                          netlist_name=name + ".spice", timeout_s=timeout)
    text = json.dumps(req, indent=1, sort_keys=True)
    d = OUT / sub
    d.mkdir(parents=True, exist_ok=True)
    body = B.build_body(tb, pdk, supply_v=supply)
    (d / f"{name}.json").write_text(text)
    (d / f"{name}.spice").write_text(body)
    # The committed copy of the exact request document. The body stays in the
    # git-ignored work tree: it embeds this host's PDK include path, so its
    # sha256 is host-local (bodies.local.json). The identity of a submitted body
    # is on its receipt (`body_sha256`, written by submit.sh); the committed
    # bodies.json holds it for the receipts written before that field and is
    # not rewritten.
    committed = DATA / "requests" / sub
    committed.mkdir(parents=True, exist_ok=True)
    (committed / f"{name}.json").write_text(text)
    return hashlib.sha256(body.encode()).hexdigest()


def main() -> int:
    bodies = {}
    for wleg, tleg in LEGS:
        tb = T.load(WORK / wleg / tleg / "testbench")
        plan = B.check_exportable(tb)
        for proc in PROCS:
            for temp in TEMPS:
                name = f"{wleg}-{tleg}-{proc}-{temp}c-2p97v"
                bodies[name] = emit(f"{wleg}-{tleg}", name, tb, plan, proc, [temp], 2.97, 3300)
                print(name, bodies[name][:16])
    (WORK / "bodies.local.json").write_text(json.dumps(bodies, indent=1, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
