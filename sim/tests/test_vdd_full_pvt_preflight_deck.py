#!/usr/bin/env python3
"""The V_DD network arm runs the deck the preflight generated (issue #1506).

    python3 -m unittest discover -s sim/tests -t sim/tests

`sim/vdd-full-pvt/run_full_pvt.sh` generates each selected row's V_DD-network
deck in its preflight, and dispatch is gated on that preflight. The network
arm must hand that same file to `sim/run_corners.py`, not generate it again:
one generator call per row, whichever arms run.

The deck's path does not carry the network parameters, so an overlapping
invocation with other settings could replace it under a running campaign. The
wrapper allows one invocation per checkout, and the overlap controls start a
second one at each point where the first is exposed.

These controls drive the real wrapper, shared driver, generator and
provenance validator in a throwaway tree. Only `sim/run_corners.py` is a
stub, which records its arguments and the sha256 of the deck it was given. A
`python3` shim on PATH counts generator calls and hands every call on to the
real interpreter. No ngspice, no PDK, no simulation, and nothing is written
under the repo's `sim/` evidence or `sim/.work`.

The extracted row's governing record is the committed one with its pinned
deck sha256 rewritten: to the scratch deck's for the passing case (a
re-extraction on `main` leaves the committed pin behind the deck until the
row is re-pinned), to a wrong one for the mismatch case.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from _loadmod import load_module

REPO = Path(__file__).resolve().parents[2]
WRAPPER = "sim/vdd-full-pvt/run_full_pvt.sh"
GENERATOR = "sim/vdd-drive-impedance/gen_vdd_variant.py"

variant = load_module("gen_vdd_variant_full_pvt", REPO / GENERATOR)

SCHEMATIC = "adc-power"
EXTRACTED = "adc-power-extracted"

RUN_CORNERS = "sim/run_corners.py"

PY_SHIM = f"""#!/usr/bin/env bash
# Count generator calls, then run the real interpreter. With OVERLAP_BEFORE
# naming a script, each call of it is preceded by a second, preflight-only
# wrapper run at another budget, whose exit status and output are logged.
# KILL_WRAPPER=1 first kills the wrapper that made the call.
if [ -n "${{OVERLAP_BEFORE:-}}" ] && [ "${{1:-}}" = "$OVERLAP_BEFORE" ]; then
  if [ -n "${{KILL_WRAPPER:-}}" ]; then
    kill -9 "$PPID"
    while kill -0 "$PPID" 2>/dev/null && [ "$(ps -o stat= -p "$PPID" | cut -c1)" != Z ]; do
      sleep 0.05
    done
  fi
  status=0
  OVERLAP_BEFORE="" PREFLIGHT_ONLY=1 Z_OHM=15 C_DEC_NF=8 \\
    bash {WRAPPER} {SCHEMATIC} >>"$OVERLAP_LOG" 2>&1 || status=$?
  echo "overlap exit=$status" >>"$OVERLAP_LOG"
fi
if [ "${{1:-}}" = "{GENERATOR}" ]; then echo gen >>"$GEN_LOG"; fi
exec "$REAL_PYTHON" "$@"
"""

RUN_CORNERS_STUB = """import hashlib, json, os, sys
argv = sys.argv[1:]
call = {"argv": argv}
if "--netlist" in argv:
    deck = argv[argv.index("--netlist") + 1]
    call["netlist"] = deck
    call["netlist_sha256"] = hashlib.sha256(open(deck, "rb").read()).hexdigest()
with open(os.environ["RUN_LOG"], "a") as log:
    log.write(json.dumps(call) + "\\n")
"""

#: Campaign knobs the wrapper and the shared driver read from the environment.
KNOBS = ("ARMS", "Z_OHM", "C_DEC_NF", "CORNER_HZ", "PREFLIGHT_ONLY", "SUPERSEDES",
         "EXTRA_NOTE", "KLT_CMD", "JOBS", "NGSPICE_THREADS", "TIMEOUT")


def _row(tag: str) -> tuple[str, str]:
    """(deck, governing record) of one DECKS row, read from the wrapper."""
    rows = re.findall(rf'^  "{re.escape(tag)}\|[^"\n]*"$', (REPO / WRAPPER).read_text(), re.M)
    assert len(rows) == 1, f"expected one DECKS row for {tag}, found {len(rows)}"
    _, _, deck, _, gov = rows[0].strip().strip('"').split("|")
    return deck, gov


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class _Tree(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.root = Path(self._td.name).resolve()
        for rel in (WRAPPER, "sim/full_pvt_common.sh", GENERATOR,
                    _row(SCHEMATIC)[0], _row(EXTRACTED)[0]):
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(REPO / rel, self.root / rel)
        shutil.copytree(REPO / "sim/harness", self.root / "sim/harness",
                        ignore=shutil.ignore_patterns("__pycache__"))
        (self.root / "sim/run_corners.py").write_text(RUN_CORNERS_STUB)
        self.pin_governing(_sha256((self.root / _row(EXTRACTED)[0]).read_bytes()))
        self.bin = self.root / "bin"
        self.bin.mkdir()
        shim = self.bin / "python3"
        shim.write_text(PY_SHIM)
        shim.chmod(shim.stat().st_mode | stat.S_IXUSR)

    def pin_governing(self, sha: str) -> None:
        """Write the extracted row's governing record, pinning deck `sha`."""
        gov = _row(EXTRACTED)[1]
        text, hits = re.subn(r"^(- Testbench netlist sha256: `)[0-9a-f]*(`)$",
                             rf"\g<1>{sha}\g<2>", (REPO / gov).read_text(), flags=re.M)
        self.assertEqual(hits, 1, gov)
        (self.root / gov).parent.mkdir(parents=True, exist_ok=True)
        (self.root / gov).write_text(text)

    def campaign(self, *tags: str, **knobs: str) -> subprocess.CompletedProcess:
        env = {k: v for k, v in os.environ.items() if k not in KNOBS}
        env.update(PATH=f"{self.bin}:{env['PATH']}", REAL_PYTHON=sys.executable,
                   GEN_LOG=str(self.root / "gen.log"),
                   RUN_LOG=str(self.root / "run.log"),
                   OVERLAP_LOG=str(self.root / "overlap.log"), **knobs)
        return subprocess.run(["bash", str(self.root / WRAPPER), *tags],
                              capture_output=True, text=True, env=env, cwd=self.root)

    def generator_calls(self) -> int:
        log = self.root / "gen.log"
        return len(log.read_text().splitlines()) if log.exists() else 0

    def dispatches(self) -> list[dict]:
        log = self.root / "run.log"
        return [json.loads(ln) for ln in log.read_text().splitlines()] if log.exists() else []

    def variant_path(self, tag: str) -> str:
        return f"sim/.work/vdd-full-pvt/variants/tb_{tag}_vddnet.spice"

    def assert_network_arm(self, call: dict, tag: str) -> None:
        """`call` ran the deck the generator makes from `tag`'s committed deck
        at DR-0036's budget, under the network arm's provenance and note."""
        deck = _row(tag)[0]
        expected = variant.variant_deck(3.0, 40.0, REPO / deck, 1e6)
        self.assertIn(f"* Source deck: {deck}\n", expected)
        self.assertEqual(call["netlist"], self.variant_path(tag))
        self.assertEqual(call["netlist_sha256"], _sha256(expected.encode()))
        argv = call["argv"]
        prov = argv[argv.index("--netlist-provenance") + 1]
        self.assertIn("V_DD PIN NETWORK AT DR-0036 BUDGET", prov)
        self.assertIn(deck, prov)
        self.assertTrue(argv[argv.index("--note") + 1].startswith("ISSUE #393:"))


class NetworkArmRunsThePreflightedDeck(_Tree):
    def test_schematic_pair(self) -> None:
        r = self.campaign(SCHEMATIC)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.generator_calls(), 1)
        ideal, network = self.dispatches()
        self.assertNotIn("--netlist", ideal["argv"])
        self.assert_network_arm(network, SCHEMATIC)

    def test_network_arm_alone(self) -> None:
        r = self.campaign(SCHEMATIC, ARMS="vddnet")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.generator_calls(), 1)
        (network,) = self.dispatches()
        self.assert_network_arm(network, SCHEMATIC)

    def test_two_rows_each_run_their_own_deck(self) -> None:
        r = self.campaign(SCHEMATIC, EXTRACTED)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.generator_calls(), 2)
        _, sch_network, ext_ideal, ext_network = self.dispatches()
        self.assert_network_arm(sch_network, SCHEMATIC)
        self.assertEqual(ext_ideal["netlist"], _row(EXTRACTED)[0])
        self.assert_network_arm(ext_network, EXTRACTED)
        self.assertNotEqual(sch_network["netlist_sha256"], ext_network["netlist_sha256"])


class PreflightStillGenerates(_Tree):
    def test_ideal_arm_alone(self) -> None:
        r = self.campaign(SCHEMATIC, ARMS="ideal")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.generator_calls(), 1)
        (ideal,) = self.dispatches()
        self.assertNotIn("--netlist", ideal["argv"])
        self.assertTrue((self.root / self.variant_path(SCHEMATIC)).is_file())

    def test_preflight_only(self) -> None:
        r = self.campaign(SCHEMATIC, EXTRACTED, PREFLIGHT_ONLY="1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.generator_calls(), 2)
        self.assertEqual(self.dispatches(), [])
        for tag in (SCHEMATIC, EXTRACTED):
            self.assertTrue((self.root / self.variant_path(tag)).is_file())


class FailedPreflightDispatchesNothing(_Tree):
    def test_governing_pin_mismatch(self) -> None:
        self.pin_governing("0" * 64)
        r = self.campaign(SCHEMATIC, EXTRACTED)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("PREFLIGHT FAIL", r.stderr)
        self.assertEqual(self.dispatches(), [])

    def test_invalid_network_parameter(self) -> None:
        r = self.campaign(SCHEMATIC, Z_OHM="0")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("--z-ohm and --c-dec-nf must be > 0", r.stderr)
        self.assertEqual(self.dispatches(), [])


class OverlappingRunIsRefused(_Tree):
    def assert_refused(self, times: int) -> None:
        log = (self.root / "overlap.log").read_text()
        self.assertEqual(re.findall(r"^overlap exit=(\d+)$", log, re.M), ["2"] * times, log)
        self.assertEqual(log.count("is active in this checkout"), times, log)
        self.assertEqual(self.generator_calls(), 1, log)

    def test_during_generation(self) -> None:
        r = self.campaign(SCHEMATIC, OVERLAP_BEFORE=GENERATOR)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assert_refused(1)
        self.assert_network_arm(self.dispatches()[1], SCHEMATIC)

    def test_during_each_arm_of_a_pair(self) -> None:
        r = self.campaign(SCHEMATIC, OVERLAP_BEFORE=RUN_CORNERS)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assert_refused(2)
        self.assert_network_arm(self.dispatches()[1], SCHEMATIC)

    def test_during_the_network_arm_alone(self) -> None:
        r = self.campaign(SCHEMATIC, ARMS="vddnet", OVERLAP_BEFORE=RUN_CORNERS)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assert_refused(1)
        (network,) = self.dispatches()
        self.assert_network_arm(network, SCHEMATIC)

    def test_while_the_harness_outlives_a_killed_wrapper(self) -> None:
        r = self.campaign(SCHEMATIC, ARMS="vddnet", OVERLAP_BEFORE=RUN_CORNERS,
                          KILL_WRAPPER="1")
        self.assertEqual(r.returncode, -9, r.stdout + r.stderr)
        self.assert_refused(1)
        (network,) = self.dispatches()
        self.assert_network_arm(network, SCHEMATIC)

    def test_a_later_run_is_not_refused(self) -> None:
        for _ in range(2):
            r = self.campaign(SCHEMATIC, PREFLIGHT_ONLY="1")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.generator_calls(), 2)


if __name__ == "__main__":
    unittest.main()
