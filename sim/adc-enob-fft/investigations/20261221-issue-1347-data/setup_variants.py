#!/usr/bin/env python3
"""Issue #1347: extracted acquisition-leg-width variants at the #943 two-tone capture.

Everything lands under sim/.work/issue-1347/ (git-ignored). The variant decks
are not committed; the record carries their hashes and this script rebuilds
them from git commit b281aa8 -- the same base the #935 C1 leg and the #943
record used, so the capture protocol (N = 256, bins 125 and 115, sample
instants, coverage windows) is the #943 protocol by code reuse: the manifest
builder and the tone table are imported from the #943 script, not copied.

Legs: 2 widths x 2 tones, all extracted, 2.97 V.

  w150/t125, w150/t115  every CDAC cell's fourth-leg (acquisition, `Xsi`)
                        T-gate at 1.5x the ratified parallel width
  w175/t125, w175/t115  the same at 1.75x

What "vary only acquisition-leg width" means on the extracted deck, and what
this script asserts rather than assumes:

  * The extracted ADC_TOP body is flat: 1320 X-cards. The `Xsi` devices are
    exactly the ones with a terminal on the input rail's leg nodes `vinp__tN`
    / `vinn__tN` -- the input reaches the array only through the nine cell
    T-gates of each side's fourth leg. The anchor finds 36 cards: 18 NMOS
    (W = 10U, gate on `sel_in__tN`, the input-select control) and 18 PMOS
    (W = 20U, the DR-0050 folded pair as one card, gate on the cell's local
    driver output), paired 1:1 on the cell's `bp` bottom-plate net.
  * Each of those 36 cards is re-emitted as the device at the scaled width
    under the extractor's own junction convention, asserted on every MOS card
    of the baseline first: AD = AS = 1.1U * W and PD = PS = 2W + 2.2U (a 1.1 um
    diffusion extension per side). Leaving AS/AD/PS/PD at the 1x values would
    model a 15 um-wide transistor with a 10 um-wide diffusion -- a device
    that cannot be drawn, and one whose junction capacitance flatters the
    candidate. Scaling them is the conservative reading.
  * Everything else is byte-identical: all 1284 other device cards, every
    MiM cap, and the whole extracted parasitic network (the `__tN` leg-node
    split, every R_/C_ card, every comment) -- checked by removing the 36
    cards from both texts and comparing the remainder.
  * Control: the same pipeline at scale 1.0 reproduces the #943 decks
    byte-for-byte (sha256 541582ac... / 7e209f47...).
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import subprocess
from decimal import Decimal
from pathlib import Path

WT = Path(__file__).resolve().parents[4]
SIM = WT / "sim"
DATA = Path(__file__).resolve().parent
BASE = SIM / ".work" / "issue-1347"
REF943 = DATA.parent / "20261123-issue-943-data"

BASE_COMMIT = "b281aa8"
DECK_REL = "sim/adc-enob-fft/testbench/tb_adc_enob_fft_extracted.spice"
MANIFEST_REL = "sim/adc-enob-fft/testbench/tb.json"
DECK_SHA = "b0baf1325167d110677bf5f5d8ce4156c8b138ba9d6c9f64fe1846ef5c04ef75"
MANIFEST_SHA = "4be757c33797e8bc5d6553c2e5a8239d806382e5d2ca2729af34bc3042677961"
# The #943 record (Sec 2): the deck hashes its two legs produced from the
# same base. The scale-1.0 control below must reproduce them.
SHA943 = {"t125": "541582aca616e78eed76cc20ae65bbf2ba9168c2ba97d7451c7f652c02ceda97",
          "t115": "7e209f47060d3893af748cf0f8c9e06f94c3af5909e0a2bdc708d901263fb646"}

#: Width legs: scale applied to the acquisition-leg T-gate's parallel width.
WIDTHS = {"w150": Decimal("1.5"), "w175": Decimal("1.75")}
#: Baseline `Xsi` geometry as the extracted stream states it.
XSI_W = {"nfet_03v3": Decimal("10"), "pfet_03v3": Decimal("20")}  # um
#: The junction convention asserted on every MOS card, in um.
JUNC_EXT = Decimal("1.1")

SUBCKT_OPEN = ".SUBCKT ADC_TOP "
SUBCKT_CLOSE = ".ENDS ADC_TOP"
DEV_RE = re.compile(
    r"^(X\$\d+) (\S+) (\S+) (\S+) (\S+) (nfet_03v3|pfet_03v3) "
    r"L=(\d+(?:\.\d+)?)U W=(\d+(?:\.\d+)?)U AS=(\d+(?:\.\d+)?)P AD=(\d+(?:\.\d+)?)P "
    r"PS=(\d+(?:\.\d+)?)U PD=(\d+(?:\.\d+)?)U$"
)
INPUT_LEG_RE = re.compile(r"^vin[pn]__t\d+$")
PARASITIC_RE = re.compile(r"^(R_|C_|Rt|Cc|Rv|Rs|Rr|Rl|Rh|Rp|Cr|Cl|Ch|Cv|Ct|Cp|Cs\$?)")


def git_show(rel: str) -> bytes:
    return subprocess.run(["git", "-C", str(WT), "show", f"{BASE_COMMIT}:{rel}"],
                          check=True, capture_output=True).stdout


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_943():
    spec = importlib.util.spec_from_file_location("issue943_setup", REF943 / "setup_variants.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _fmt(d: Decimal, unit: str) -> str:
    s = format(d.normalize(), "f")
    return f"{s}{unit}"


def scaled_card(m: re.Match, scale: Decimal) -> str:
    name, d, g, s, b, model, l, w, as_, ad, ps, pd = m.groups()
    w0 = Decimal(w)
    assert Decimal(as_) == Decimal(ad) == JUNC_EXT * w0, m.group(0)
    assert Decimal(ps) == Decimal(pd) == 2 * w0 + 2 * JUNC_EXT, m.group(0)
    w1 = w0 * scale
    a1 = JUNC_EXT * w1
    p1 = 2 * w1 + 2 * JUNC_EXT
    return (f"{name} {d} {g} {s} {b} {model} L={l}U W={_fmt(w1, 'U')} "
            f"AS={_fmt(a1, 'P')} AD={_fmt(a1, 'P')} PS={_fmt(p1, 'U')} PD={_fmt(p1, 'U')}")


def scale_acq_leg(deck_text: str, scale: Decimal) -> tuple[str, dict]:
    """Re-emit the 36 `Xsi` cards at `scale`; return (deck, what was changed)."""
    lines = deck_text.split("\n")
    i0 = next(i for i, ln in enumerate(lines) if ln.startswith(SUBCKT_OPEN))
    i1 = next(i for i, ln in enumerate(lines) if ln == SUBCKT_CLOSE)

    mos = 0
    xsi: dict[int, re.Match] = {}
    for i in range(i0 + 1, i1):
        m = DEV_RE.match(lines[i])
        if not m:
            continue
        mos += 1
        d, g, s, b = m.group(2, 3, 4, 5)
        w0 = Decimal(m.group(8))
        assert Decimal(m.group(9)) == Decimal(m.group(10)) == JUNC_EXT * w0, lines[i]
        assert Decimal(m.group(11)) == Decimal(m.group(12)) == 2 * w0 + 2 * JUNC_EXT, lines[i]
        if any(INPUT_LEG_RE.match(t) for t in (d, g, s, b)):
            assert m.group(7) == "0.28", lines[i]
            assert w0 == XSI_W[m.group(6)], lines[i]
            xsi[i] = m
    assert mos == 296, mos  # 74 x (pfet 8U/0.35U, pfet 20U/0.28U, nfet 4U/0.35U, nfet 10U/0.28U)
    assert len(xsi) == 36, len(xsi)
    nmos = {i: m for i, m in xsi.items() if m.group(6) == "nfet_03v3"}
    pmos = {i: m for i, m in xsi.items() if m.group(6) == "pfet_03v3"}
    assert len(nmos) == 18 and len(pmos) == 18
    # The 18 NMOS are the input leg: gate on the input-select control.
    assert all(re.match(r"^sel_in__t\d+$", m.group(3)) for m in nmos.values())
    assert all(re.match(r"^vin[pn]__t\d+$", m.group(2)) for m in nmos.values())
    # Each NMOS pairs with exactly one PMOS on its cell's `bp` net (`$N` index).
    def bp(m: re.Match) -> str:
        return m.group(4).split("__")[0]
    assert sorted(bp(m) for m in nmos.values()) == sorted(bp(m) for m in pmos.values())
    assert len({bp(m) for m in nmos.values()}) == 18
    assert all(re.match(r"^vin[pn]__t\d+$", m.group(2)) for m in pmos.values())
    assert all(re.match(r"^vdd__t\d+$", m.group(5)) for m in pmos.values())
    per_side = {"vinp": sum(1 for m in nmos.values() if m.group(2).startswith("vinp")),
                "vinn": sum(1 for m in nmos.values() if m.group(2).startswith("vinn"))}
    assert per_side == {"vinp": 9, "vinn": 9}, per_side

    out = list(lines)
    for i, m in xsi.items():
        out[i] = scaled_card(m, scale) if scale != 1 else m.group(0)
    # Everything but the 36 cards is byte-identical.
    keep = [i for i in range(len(lines)) if i not in xsi]
    assert [lines[i] for i in keep] == [out[i] for i in keep]
    changed = [i for i in range(len(lines)) if lines[i] != out[i]]
    assert set(changed) == (set(xsi) if scale != 1 else set()), (len(changed), scale)
    n_par = sum(1 for i in range(i0 + 1, i1) if PARASITIC_RE.match(lines[i]))
    return "\n".join(out), {
        "scale": str(scale),
        "mos_cards_in_adc_top": mos,
        "xsi_cards_scaled": len(changed),
        "xsi_nfet_w_um": _fmt(XSI_W["nfet_03v3"] * scale, ""),
        "xsi_pfet_w_um": _fmt(XSI_W["pfet_03v3"] * scale, ""),
        "xsi_nfet_as_pf": _fmt(JUNC_EXT * XSI_W["nfet_03v3"] * scale, ""),
        "xsi_nfet_ps_um": _fmt(2 * XSI_W["nfet_03v3"] * scale + 2 * JUNC_EXT, ""),
        "xsi_pfet_as_pf": _fmt(JUNC_EXT * XSI_W["pfet_03v3"] * scale, ""),
        "xsi_pfet_ps_um": _fmt(2 * XSI_W["pfet_03v3"] * scale + 2 * JUNC_EXT, ""),
        "parasitic_cards_retained": n_par,
        "other_lines_identical": True,
    }


def build_manifest(ref, base: dict, leg: str, tone: dict, wleg: str, info: dict) -> dict:
    t = dict(tone)
    netlist = f"tb_extracted256_{wleg}_{leg}.spice"
    t["netlist"] = netlist
    m = ref.build_256_manifest(base, t)
    m["name"] = f"issue1347-{wleg}-{leg}"
    m["description"] = (
        "Issue #1347 extracted acquisition-leg width screen: 256-sample capture "
        f"of the baseline record 20261105-125230-b281aa8 extracted deck with every "
        f"CDAC cell's fourth-leg (acquisition) T-gate at {info['scale']}x width, "
        f"at bin {t['bin']} ({t['hz']} Hz), 2.97 V, ss/tt/ff x -40/27/125 C."
    )
    m["netlist_provenance"] = (
        "extracted (issue #1347 width screen: baseline record "
        "20261105-125230-b281aa8 deck, sole deltas the input tone re-derived for "
        f"N=256 bin {t['bin']} and the 36 Xsi T-gate cards scaled to {info['scale']}x "
        "W under the extractor's junction convention; every other card and the "
        "whole parasitic network byte-identical)"
    )
    m["evidence"]["data_provenance"] = (
        "simulated -- issue #1347 extracted acquisition-leg width screen on the "
        "baseline b281aa8 extracted deck; not a campaign record"
    )
    m["evidence"]["notes"][0] = (
        "ISSUE #1347 EXTRACTED WIDTH SCREEN: the #943 re-sized A2(i) measurement "
        f"-- acquisition-leg T-gates at {info['scale']}x, two-tone 256-sample "
        "capture, ss/tt/ff x -40/27/125 C at 2.97 V. #867/#886 re-mint the "
        "production evidence."
    )
    return m


def main() -> int:
    ref = load_943()
    deck = git_show(DECK_REL)
    manifest = git_show(MANIFEST_REL)
    assert sha256(deck) == DECK_SHA, "recovered deck hash mismatch"
    assert sha256(manifest) == MANIFEST_SHA, "recovered manifest hash mismatch"
    base = json.loads(manifest)
    (BASE / "recovered").mkdir(parents=True, exist_ok=True)
    (BASE / "recovered" / "tb_adc_enob_fft_extracted.spice").write_bytes(deck)
    (BASE / "recovered" / "tb.json").write_bytes(manifest)

    summary = {}
    # Control: scale 1.0 reproduces #943's decks byte-for-byte.
    for leg, tone in ref.TONES.items():
        ctrl, info = scale_acq_leg(deck.decode(), Decimal(1))
        assert info["xsi_cards_scaled"] == 0 and ctrl == deck.decode()
        assert sha256(ref.retone(ctrl, tone["freq"]).encode()) == SHA943[leg], leg
    print("control: scale 1.0 reproduces #943 decks (541582ac... / 7e209f47...)")

    for wleg, scale in WIDTHS.items():
        scaled, info = scale_acq_leg(deck.decode(), scale)
        for leg, tone in ref.TONES.items():
            assert scaled.count(ref.FREQ_OLD) == 1
            text = scaled.replace(ref.FREQ_OLD, tone["freq"])
            d = BASE / wleg / leg / "testbench"
            d.mkdir(parents=True, exist_ok=True)
            netlist = f"tb_extracted256_{wleg}_{leg}.spice"
            (d / netlist).write_text(text)
            m = build_manifest(ref, base, leg, tone, wleg, info)
            assert m["netlist"] == netlist, (m["netlist"], netlist)
            (d / "tb.json").write_text(json.dumps(m, indent=2) + "\n")
            summary[f"{wleg}/{leg}"] = {
                "netlist": netlist, "deck_sha256": sha256(text.encode()),
                "manifest_sha256": sha256((d / "tb.json").read_bytes()),
                "bin": tone["bin"], "hz": tone["hz"], **info}
            print(f"{wleg}/{leg}: deck sha256 {summary[f'{wleg}/{leg}']['deck_sha256'][:16]}...  "
                  f"bin {tone['bin']}  Xsi nfet {info['xsi_nfet_w_um']}u / pfet "
                  f"{info['xsi_pfet_w_um']}u  {info['xsi_cards_scaled']} cards")
    (BASE / "decks.json").write_text(json.dumps(summary, indent=1, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
