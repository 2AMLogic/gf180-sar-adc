#!/usr/bin/env python3
"""Issue #1347: the extracted acquisition-leg width variant is exactly 36 scaled
cards and nothing else.

Loads sim/adc-enob-fft/investigations/20261221-issue-1347-data/setup_variants.py
and runs its scaler on the b281aa8 extracted deck (full history is checked out
in CI), so the record's "vary only acquisition-leg width, retain the extracted
parasitics" claim is a checked statement rather than a prose one.
"""

from __future__ import annotations

import importlib.util
import re
import subprocess
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = (ROOT / "sim" / "adc-enob-fft" / "investigations" / "20261221-issue-1347-data"
          / "setup_variants.py")


def load():
    spec = importlib.util.spec_from_file_location("issue1347_setup", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def deck_text() -> str:
    data = subprocess.run(
        ["git", "-C", str(ROOT), "show", f"{load().BASE_COMMIT}:{load().DECK_REL}"],
        check=True, capture_output=True).stdout
    import hashlib
    assert hashlib.sha256(data).hexdigest() == load().DECK_SHA
    return data.decode()


def um(token: str) -> Decimal:
    return Decimal(token.rstrip("UP"))


class AcqLegScaleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load()
        cls.deck = deck_text()

    def test_scale_changes_exactly_the_36_xsi_cards(self):
        for scale in (Decimal("1.5"), Decimal("1.75")):
            with self.subTest(scale=scale):
                out, info = self.mod.scale_acq_leg(self.deck, scale)
                before, after = self.deck.split("\n"), out.split("\n")
                self.assertEqual(len(before), len(after))
                changed = [(b, a) for b, a in zip(before, after) if b != a]
                self.assertEqual(len(changed), 36)
                self.assertEqual(info["xsi_cards_scaled"], 36)
                for b, a in changed:
                    self.assertRegex(b, r"^X\$\d+ vin[pn]__t\d+ ")
                    self.assertRegex(a, r"^X\$\d+ vin[pn]__t\d+ ")
                    # Only the geometry tail moved; every terminal is the same.
                    self.assertEqual(b.split(" ")[0:6], a.split(" ")[0:6])
                    mb, ma = self.mod.DEV_RE.match(b), self.mod.DEV_RE.match(a)
                    self.assertEqual(mb.group(7), ma.group(7))  # L unchanged
                    self.assertEqual(um(ma.group(8)), um(mb.group(8)) * scale)  # W
                    w = um(ma.group(8))
                    self.assertEqual(um(ma.group(9)), self.mod.JUNC_EXT * w)
                    self.assertEqual(um(ma.group(10)), self.mod.JUNC_EXT * w)
                    self.assertEqual(um(ma.group(11)), 2 * w + 2 * self.mod.JUNC_EXT)
                    self.assertEqual(um(ma.group(12)), 2 * w + 2 * self.mod.JUNC_EXT)
                # 18 NMOS at 10U->scale and 18 PMOS (the folded pair) at 20U->scale.
                ws = sorted(um(self.mod.DEV_RE.match(a).group(8)) for _, a in changed)
                self.assertEqual(ws, sorted([Decimal(10) * scale] * 18 + [Decimal(20) * scale] * 18))

    def test_parasitic_network_and_other_devices_are_retained(self):
        out, info = self.mod.scale_acq_leg(self.deck, Decimal("1.75"))
        keep = lambda text: [ln for ln in text.split("\n")
                             if not self.mod.DEV_RE.match(ln) or not re.match(r"^X\$\d+ vin[pn]__t\d+ ", ln)]
        self.assertEqual(keep(self.deck), keep(out))
        lines = self.deck.split("\n")
        i0 = next(i for i, ln in enumerate(lines) if ln.startswith(self.mod.SUBCKT_OPEN))
        i1 = next(i for i, ln in enumerate(lines) if ln == self.mod.SUBCKT_CLOSE)
        n_par = sum(1 for ln in lines[i0 + 1:i1] if self.mod.PARASITIC_RE.match(ln))
        self.assertEqual(n_par, 3819)
        self.assertEqual(info["parasitic_cards_retained"], 3819)
        self.assertEqual(sum(1 for ln in self.deck.split("\n") if "cap_mim_2f0" in ln),
                         sum(1 for ln in out.split("\n") if "cap_mim_2f0" in ln))

    def test_scale_one_is_the_identity(self):
        out, info = self.mod.scale_acq_leg(self.deck, Decimal(1))
        self.assertEqual(out, self.deck)
        self.assertEqual(info["xsi_cards_scaled"], 0)

    def test_broken_anchor_refuses(self):
        # Negative control: one input leg node renamed -> 35 cards -> the guard
        # must go red rather than silently scale 35 of 36 devices.
        broken = self.deck.replace("X$5 vinp__t0 sel_in__t1", "X$5 vinx__t0 sel_in__t1")
        self.assertNotEqual(broken, self.deck)
        with self.assertRaises(AssertionError):
            self.mod.scale_acq_leg(broken, Decimal("1.5"))


if __name__ == "__main__":
    unittest.main()
