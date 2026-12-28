#!/usr/bin/env python3
"""Issue #1348: build the per-corner `klt sim` requests for the 27-point
two-tone 1x extracted baseline (N = 256 at bins 125 and 115).

The decks are #943's, rebuilt byte-for-byte: this script loads #943's
`setup_variants.py` (which recovers the b281aa8 baseline deck and manifest
from git and re-derives the one stimulus-frequency line per tone), points its
output at sim/.work/issue-1348/ and asserts the two deck SHA-256s the #943
record states. Nothing about the circuit, model or stimulus is re-derived here.

Run order (from the repo root, pinned PDK on PDK_ROOT / ~/.ciel):
  python3 sim/adc-enob-fft/investigations/20261221-issue-1348-data/build_requests.py
  python3 sim/adc-enob-fft/investigations/20261221-issue-1348-data/submit_collect.py submit
  python3 sim/adc-enob-fft/investigations/20261221-issue-1348-data/submit_collect.py collect
  python3 sim/adc-enob-fft/investigations/20261221-issue-1348-data/collate.py

Grid: tt/ss/ff x -40/27/125 C x 2.97/3.30/3.63 V = 27 corners x 2 tones = 54
captures. The four 2.97 V governing corners (ss at -40/27/125 C, ff at 125 C)
were captured at both tones by #943 and are REUSED, not re-run: their requests
are still rebuilt here so they can be compared with #943's committed request
JSONs (identity check), but only the other 46 are copied to requests/ for
submission. One corner per request, timeout 3300 s, as #943.

Identity check against #943 (the script refuses on any failure):
  * deck SHA-256 per tone equals the #943 record's values;
  * each of the eight governing requests, with the stop-time probe the harness
    now inserts (h_end_1, issue #1291 -- a read-only `expr` over `time` that
    touches neither circuit nor stimulus) removed and the measurement list
    sorted by name (the current harness emits the `vref_droop_mv` param card
    before the decerr exprs where #943's harness emitted it after; .meas
    cards and control exprs read nothing of each other, so order carries no
    physics), equals #943's committed requests/<name>.json measurement for
    measurement;
  * each governing body's SHA-256 is recorded; it differs from the body_sha256
    #943's points.json recorded for that point because the body embeds this
    host's PDK include path (as the #943 record says of its own bodies vs
    #935's), so the path-free hash (body_sha256_nopdk) is what travels.

captures.json is the body ledger (a submit receipt's own body_sha256 is what
was actually submitted, and differs from the ledger's when the slot was first
submitted from another PDK path): once published, a capture's raw
body_sha256 is kept as published when the script is re-run on a host whose
PDK sits on another path (see keep_published_bodies), so re-running this
script never rewrites the identity of a published body.
The whole regenerated index is checked against that ledger before anything
is published: a refused regeneration leaves requests/ and captures.json as
they were (see publish).
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import pathlib
import sys

DATA = pathlib.Path(__file__).resolve().parent
SIM = DATA.parents[2]
sys.path.insert(0, str(SIM))
from harness import batch as B, corners as C, pdk as P, testbench as T  # noqa: E402

REF943 = DATA.parent / "20261123-issue-943-data"
WORK = SIM / ".work" / "issue-1348"
REQ = WORK / "req"
OUT_REQ = DATA / "requests"
OUT_JOBS = DATA / "jobs"

# Deck SHA-256s the #943 record (Sec 2) states for the two tone legs.
DECK_SHA = {
    "t125": "541582aca616e78eed76cc20ae65bbf2ba9168c2ba97d7451c7f652c02ceda97",
    "t115": "7e209f47060d3893af748cf0f8c9e06f94c3af5909e0a2bdc708d901263fb646",
}
# (deck subdirectory under WORK, request-name prefix) per tone leg.
LEGS = (("t125", "c1"), ("t115", "t115"))
BIN = {"t125": 125, "t115": 115}

PROCS = ("tt", "ss", "ff")
TEMPS = (-40, 27, 125)
SUPPLIES = (2.97, 3.30, 3.63)
# The four 2.97 V governing points #943 captured at both tones.
GOVERNING = {("ss", -40, 2.97), ("ss", 27, 2.97), ("ss", 125, 2.97), ("ff", 125, 2.97)}
TIMEOUT_S = 3300


def supply_tag(v: float) -> str:
    return f"{v:.6g}".replace(".", "p") + "v"


def req_name(prefix: str, proc: str, temp: int, supply: float) -> str:
    return f"{prefix}-{proc}-{temp}c-{supply_tag(supply)}"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_943_setup():
    spec = importlib.util.spec_from_file_location(
        "setup_variants_943", REF943 / "setup_variants.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def build_decks() -> None:
    s943 = load_943_setup()
    s943.BASE = WORK
    s943.main()
    for sub, _ in LEGS:
        deck = WORK / sub / "testbench" / s943.TONES[sub]["netlist"]
        got = sha256(deck.read_bytes())
        if got != DECK_SHA[sub]:
            raise SystemExit(f"{sub}: deck sha256 {got} != #943's {DECK_SHA[sub]}")
    print("decks: both SHA-256s equal the #943 record")


def build_all() -> list[dict]:
    pdk = P.find_pdk()
    index = []
    for sub, prefix in LEGS:
        tb = T.load(WORK / sub / "testbench")
        plan = B.check_exportable(tb)
        for proc in PROCS:
            for temp in TEMPS:
                for supply in SUPPLIES:
                    name = req_name(prefix, proc, temp, supply)
                    req = B.build_request(
                        tb, pdk, plan, C.resolve_corners([proc]), [temp],
                        netlist_name=name + ".spice", timeout_s=TIMEOUT_S)
                    body = B.build_body(tb, pdk, supply_v=supply)
                    nopdk = body.replace(f'.include "{pdk.design_include}"',
                                         '.include "$PDK_ROOT/libs.tech/ngspice/design.ngspice"')
                    if nopdk == body:
                        raise SystemExit(f"{name}: PDK include line not found in body")
                    d = REQ / sub
                    d.mkdir(parents=True, exist_ok=True)
                    (d / f"{name}.json").write_text(json.dumps(req, indent=1, sort_keys=True))
                    # One rename: a submit running beside this reads a whole body.
                    tmp = d / f"{name}.spice.tmp"
                    tmp.write_text(body)
                    tmp.replace(d / f"{name}.spice")
                    index.append({
                        "leg": sub, "bin": BIN[sub], "name": name,
                        "proc": proc, "temp_c": temp, "supply_v": supply,
                        "corner_id": f"{proc}_{temp}c_{supply:.2f}v",
                        "governing": (proc, temp, supply) in GOVERNING,
                        "request_sha256_file": sha256((d / f"{name}.json").read_bytes()),
                        "body_sha256": sha256(body.encode()),
                        "body_sha256_nopdk": sha256(nopdk.encode()),
                    })
    return index


def check_identity(index: list[dict]) -> None:
    pts = json.loads((REF943 / "points.json").read_text())
    body_943 = {(r["leg"], r["corner_id"]): r["body_sha256"] for r in pts}
    leg_key = {"t125": "c1", "t115": "t115"}
    checked = 0
    for e in index:
        if not e["governing"]:
            continue
        mine = json.loads((REQ / e["leg"] / f"{e['name']}.json").read_text())
        # Drop the harness's stop-time probe (not in #943's requests) and
        # canonicalise the measurement order (see the module docstring).
        mine["measurements"] = sorted(
            (m for m in mine["measurements"]
             if not str(m.get("name", "")).startswith("h_end_")),
            key=lambda m: m["name"])
        ref_path = REF943 / "requests" / f"{e['name']}.json"
        ref = json.loads(ref_path.read_bytes())
        ref["measurements"] = sorted(ref["measurements"], key=lambda m: m["name"])
        if mine != ref:
            raise SystemExit(f"{e['name']}: request differs from #943's committed request")
        if e["body_sha256"] != body_943[(leg_key[e["leg"]], e["corner_id"])]:
            # Expected: the body embeds this host's PDK include path (the #943
            # record says the same of its own bodies vs #935's). The path-free
            # body hash is recorded per capture; the raw one is not compared.
            e["body_sha256_943"] = body_943[(leg_key[e["leg"]], e["corner_id"])]
            e["body_sha256_note"] = (
                "raw body sha256 differs from #943's by the host PDK include "
                "path; body_sha256_nopdk is the body with that line replaced "
                "by the literal $PDK_ROOT")
        checked += 1
    if checked != 8:
        raise SystemExit(f"expected 8 governing identity checks, did {checked}")
    print("identity: 8/8 governing requests equal #943's measurement-for-measurement "
          "(minus h_end_1); raw body hashes differ by the host PDK path (recorded)")


def keep_published_bodies(index: list[dict]) -> None:
    """captures.json is the body ledger: a capture's raw body_sha256
    embeds the building host's PDK include path, so it is written once and
    then kept, whatever path the regenerating host has, together with what
    the ledger notes about that hash against #943's. The path-free
    body_sha256_nopdk and the request file's sha256 must be unchanged -- that
    is the proof the body and the request are the published ones -- or the
    script refuses. The regenerating host's own hashes go to the work tree as
    bodies.local.json, which is git-ignored.
    """
    path = DATA / "captures.json"
    WORK.mkdir(parents=True, exist_ok=True)
    (WORK / "bodies.local.json").write_text(json.dumps(
        [{"name": e["name"], "body_sha256": e["body_sha256"],
          "body_sha256_nopdk": e["body_sha256_nopdk"]} for e in index],
        indent=1, sort_keys=True) + "\n")
    if not path.exists():
        return
    old = {c["name"]: c for c in json.loads(path.read_text())["captures"]}
    lost = sorted(set(old) - {e["name"] for e in index})
    if lost:
        raise SystemExit(f"published captures are not in the regenerated index: {lost}")
    kept = 0
    for e in index:
        o = old.get(e["name"])
        if o is None:
            continue
        for field in ("body_sha256_nopdk", "request_sha256_file"):
            if o[field] != e[field]:
                raise SystemExit(f"{e['name']}: {field} changed since it was published "
                                 f"({o[field][:12]} -> {e[field][:12]})")
        if o["body_sha256"] != e["body_sha256"]:
            e["body_sha256"] = o["body_sha256"]
            kept += 1
        # The governing captures' comparison with #943's body hash describes
        # the published hash, not this host's: it is kept with it.
        for field in ("body_sha256_943", "body_sha256_note"):
            if field in o:
                e[field] = o[field]
            else:
                e.pop(field, None)
    if kept:
        print(f"bodies: {kept} raw body hashes kept from captures.json (this host's PDK "
              f"include path differs from the submitting host's); local hashes in "
              f"{(WORK / 'bodies.local.json').relative_to(SIM)}")


def publish(index: list[dict]) -> None:
    """Publish the 46 new requests and the ledger -- after the whole candidate
    index has been accepted. Each generated request is read once, so the bytes
    checked against the index are the bytes published, and the index is
    checked against the published ledger before any file here is replaced."""
    new = [e for e in index if not e["governing"]]
    candidates = []
    for e in new:
        data = (REQ / e["leg"] / f"{e['name']}.json").read_bytes()
        if sha256(data) != e["request_sha256_file"]:
            raise SystemExit(f"{e['name']}: the generated request is not the file the index "
                             f"names ({sha256(data)[:12]} != {e['request_sha256_file'][:12]})")
        candidates.append((OUT_REQ / f"{e['name']}.json", data))
    keep_published_bodies(index)
    OUT_REQ.mkdir(exist_ok=True)
    OUT_JOBS.mkdir(exist_ok=True)
    for dst, data in candidates:
        if not (dst.exists() and dst.read_bytes() == data):
            dst.write_bytes(data)
    (DATA / "captures.json").write_text(json.dumps({
        "grid": {"process": list(PROCS), "temperature_c": list(TEMPS),
                 "supply_v": list(SUPPLIES), "n": 256, "bins": [125, 115],
                 "timeout_s": TIMEOUT_S},
        "deck_sha256": DECK_SHA,
        "captures": index,
    }, indent=1, sort_keys=True) + "\n")
    print(f"published {len(new)} new requests to {OUT_REQ.relative_to(DATA.parent.parent)}; "
          f"{len(index) - len(new)} reused")


def main() -> int:
    build_decks()
    index = build_all()
    check_identity(index)
    publish(index)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
