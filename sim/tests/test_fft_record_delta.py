"""`sim/tools/fft_record_delta.py` -- the ENOB / SFDR before/after table.

The tool derives its table from two records' own logs. These tests build a
tiny synthetic `adc-enob-fft` campaign (three corners, coherent sines with a
2nd harmonic, quantized to integer codes) in a temporary tree laid out like
the repository, and check that every printed cell is the number
``analyze_fft.py`` computes on the same bytes, that the fail counts and the
fail-state changes follow the stated rule, and that each refusal condition in
the module docstring actually refuses. No PDK, ngspice, klt or network.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import math
import shutil
import tempfile
import unittest
from pathlib import Path

from _loadmod import load_module

REPO = Path(__file__).resolve().parents[2]
TOOLS = REPO / "sim" / "tools"
TESTBENCH = REPO / "sim" / "adc-enob-fft" / "testbench"

frd = load_module("fft_record_delta", TOOLS / "fft_record_delta.py")
afft = load_module("analyze_fft", TESTBENCH / "analyze_fft.py")

SIGMA = 0.0488
BASE = "20260101-000000-aaaaaaa"
RETAKE = "20260102-000000-bbbbbbb"
NOISE_ROW_CORNERS = ("tt_27c_3.30v", "ss_125c_2.97v", "ff_-40c_3.63v")
CORNERS = list(NOISE_ROW_CORNERS) + ["tt_125c_3.63v"]  # last has no noise row


def sine_log(amp_lsb: float, hd2_db: float, phase: float = 0.1) -> str:
    """64 ``sNNN = code`` lines: a coherent sine at bin 31 around mid-scale
    with a 2nd harmonic ``hd2_db`` dB below it, rounded to integer codes."""
    lines = []
    for k in range(afft.DEFAULT_N):
        v = 512.0 + amp_lsb * math.sin(2 * math.pi * afft.DEFAULT_BIN * k / afft.DEFAULT_N + phase)
        v += amp_lsb * 10 ** (hd2_db / 20) * math.sin(2 * math.pi * 62 * k / 64 + 0.3)
        lines.append(f"s{k:03d}                =  {round(v):.5e}")
    return "\n".join(lines) + "\n"


def expected(log_text: str) -> dict:
    return afft.analyze(afft.extract_codes(log_text, afft.DEFAULT_N), afft.DEFAULT_BIN,
                        sigma_extra_lsb=SIGMA)


class Fixture:
    """A temp tree with two records, their logs and their artifact manifests."""

    def __init__(self, root: Path, base_logs: dict[str, str], retake_logs: dict[str, str],
                 supersedes: str = BASE):
        self.root = root
        exp = root / "sim" / "adc-enob-fft"
        (exp / "records").mkdir(parents=True)
        (exp / "testbench").mkdir(parents=True)
        for name in ("analyze_fft.py", "compose_enob_by_corner.py"):
            shutil.copy(TESTBENCH / name, exp / "testbench" / name)
        noise = root / "sim" / "comparator-preamp-noise" / "records"
        noise.mkdir(parents=True)
        rows = "\n".join(f"| `{c}` | {100.0 + 10 * i:.1f} |" for i, c in enumerate(NOISE_ROW_CORNERS))
        (noise / "20260801-123440-033b56b.md").write_text(
            f"| corner-id | vn_in_uv |\n|---|---|\n{rows}\n", encoding="utf-8")
        (exp / "records" / f"{BASE}.md").write_text(
            f"# Record {BASE}\n\n- **Record ID**: {BASE}\n- **Supersedes**: (none)\n",
            encoding="utf-8")
        (exp / "records" / f"{RETAKE}.md").write_text(
            f"# Record {RETAKE}\n\n- **Record ID**: {RETAKE}\n- **Supersedes**: {supersedes}\n",
            encoding="utf-8")
        (root / "manifests" / "artifacts").mkdir(parents=True)
        self.logs: dict[str, dict[str, Path]] = {}
        for rid, logs in ((BASE, base_logs), (RETAKE, retake_logs)):
            d = exp / "corners" / rid
            d.mkdir(parents=True)
            self.logs[rid] = {}
            entries = []
            for cid, text in logs.items():
                p = d / f"{cid}.log"
                p.write_text(text, encoding="utf-8")
                self.logs[rid][cid] = p
                entries.append({
                    "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
                    "size": p.stat().st_size,
                    "name": f"sim/adc-enob-fft/corners/{rid}/{cid}.log",
                })
            (root / "manifests" / "artifacts" / f"adc-enob-fft-{rid}.manifest.json").write_text(
                json.dumps({"schema_version": 1, "entries": entries}), encoding="utf-8")

    def run(self, *extra: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = frd.main(["--baseline", BASE, "--retake", RETAKE, *extra], repo_root=self.root)
        return rc, out.getvalue(), err.getvalue()


def with_fixture(test):
    """Run ``test(self, root)`` on a fresh temporary tree, removed afterwards."""
    def wrapper(self):
        with tempfile.TemporaryDirectory() as tmp:
            test(self, Path(tmp))
    return wrapper


class ZeroDelta(unittest.TestCase):
    @with_fixture
    def test_identical_logs_print_zero_deltas_and_the_analyze_fft_figures(self, root: Path):
        logs = {c: sine_log(478.0, -60.0, 0.1 * i) for i, c in enumerate(CORNERS)}
        fx = Fixture(root, logs, logs)
        rc, out, err = fx.run()
        self.assertEqual((rc, err), (0, ""))
        self.assertIn(f"`{BASE}` -- 4 log(s), every sha256 verified", out)
        self.assertIn(f"- shared corners (4): " + ", ".join(f"`{c}`" for c in sorted(CORNERS)), out)
        table1 = out.split("## 1.")[1].split("## 2.")[0]
        self.assertEqual(table1.count("| +0.000 |"), 4)
        self.assertEqual(table1.count("| +0.00 |"), 4)
        for c in CORNERS:
            e = expected(logs[c])
            row = next(l for l in table1.splitlines() if l.startswith(f"| `{c}` |"))
            self.assertEqual(
                row, f"| `{c}` | {e['enob_composed_bits']:.3f} | {e['enob_composed_bits']:.3f} "
                     f"| +0.000 | {e['sfdr_db']:.2f} | {e['sfdr_db']:.2f} | +0.00 |")
        worst_enob = min(CORNERS, key=lambda c: (expected(logs[c])["enob_composed_bits"], c))
        worst_sfdr = min(CORNERS, key=lambda c: (expected(logs[c])["sfdr_db"], c))
        self.assertIn(f"- ENOB worst: baseline {expected(logs[worst_enob])['enob_composed_bits']:.3f} "
                      f"bits (`{worst_enob}`) -> re-take ", table1)
        self.assertIn(f"- SFDR worst: baseline {expected(logs[worst_sfdr])['sfdr_db']:.2f} "
                      f"dB (`{worst_sfdr}`) -> re-take ", table1)
        n_enob = sum(1 for c in CORNERS if expected(logs[c])["enob_composed_bits"] <= 9.0)
        n_sfdr = sum(1 for c in CORNERS if expected(logs[c])["sfdr_db"] < 62.0)
        self.assertIn(f"at or below 9.0: baseline {n_enob} of 4, re-take {n_enob} of 4", table1)
        self.assertIn(f"below 62: baseline {n_sfdr} of 4, re-take {n_sfdr} of 4", table1)
        self.assertIn("corners whose ENOB fail state changed: none", table1)
        self.assertIn("corners whose SFDR fail state changed: none", table1)
        self.assertIn("corners moving at all (|delta| >= 0.0005): 0 of 4", table1)

    @with_fixture
    def test_the_composer_table_carries_its_own_figures_and_marks_noise_unavailable(self, root: Path):
        logs = {c: sine_log(478.0, -60.0, 0.1 * i) for i, c in enumerate(CORNERS)}
        fx = Fixture(root, logs, logs)
        rc, out, err = fx.run()
        self.assertEqual((rc, err), (0, ""))
        table2 = out.split("## 2.")[1]
        for c in NOISE_ROW_CORNERS:
            row = next(l for l in table2.splitlines() if l.startswith(f"| `{c}` |"))
            cells = [x.strip() for x in row.strip().strip("|").split("|")]
            self.assertEqual(cells[2], cells[1])
            self.assertEqual(cells[3], "+0.000")
            self.assertRegex(cells[1], r"^\d+\.\d{3}$")
        row = next(l for l in table2.splitlines() if l.startswith("| `tt_125c_3.63v` |"))
        self.assertEqual(row, "| `tt_125c_3.63v` | noise-unavailable | noise-unavailable | n/a |")
        self.assertIn("- ENOB worst: baseline ", table2)
        self.assertNotIn("SFDR", table2)


    @with_fixture
    def test_table_2_counts_fails_on_the_published_three_decimals(self, root: Path):
        """A corner whose unrounded ENOB clears the floor but whose published
        (three-decimal) figure equals it is a fail in table 2, not in table 1."""
        cid = NOISE_ROW_CORNERS[0]
        composer = load_module("compose_enob_by_corner", TESTBENCH / "compose_enob_by_corner.py")
        for i in range(200):
            logs = {cid: sine_log(478.0, -60.0, 0.01 * i)}
            path = root / f"{cid}.log"
            path.write_text(logs[cid], encoding="utf-8")
            raw = composer.compose_log(path, {cid: 100.0}).analysis["enob_composed_bits"]
            floor = float(f"{raw:.3f}")
            if raw > floor:
                break
        self.assertGreater(raw, floor)  # the fixture must straddle the boundary
        fx = Fixture(root / "tree", logs, logs)
        rc, out, err = fx.run("--enob-floor", repr(floor))
        self.assertEqual((rc, err), (0, ""))
        self.assertIn("baseline 1 of 1, re-take 1 of 1", out.split("## 2.")[1])

class Moved(unittest.TestCase):
    @with_fixture
    def test_delta_is_retake_minus_baseline_and_fail_state_changes_are_listed(self, root: Path):
        base = {c: sine_log(478.0, -55.0, 0.1 * i) for i, c in enumerate(CORNERS)}
        retake = {c: sine_log(478.0, -65.0, 0.1 * i) for i, c in enumerate(CORNERS)}
        # The fixture must be meaningful: every baseline corner fails both rows
        # on the figures analyze_fft computes, every re-take corner clears them.
        for c in CORNERS:
            b, r = expected(base[c]), expected(retake[c])
            self.assertLessEqual(b["enob_composed_bits"], 9.0)
            self.assertLess(b["sfdr_db"], 62.0)
            self.assertGreater(r["enob_composed_bits"], 9.0)
            self.assertGreaterEqual(r["sfdr_db"], 62.0)
        fx = Fixture(root, base, retake)
        rc, out, err = fx.run()
        self.assertEqual((rc, err), (0, ""))
        table1 = out.split("## 1.")[1].split("## 2.")[0]
        for c in CORNERS:
            b, r = expected(base[c]), expected(retake[c])
            row = next(l for l in table1.splitlines() if l.startswith(f"| `{c}` |"))
            self.assertEqual(
                row,
                f"| `{c}` | {b['enob_composed_bits']:.3f} | {r['enob_composed_bits']:.3f} "
                f"| +{r['enob_composed_bits'] - b['enob_composed_bits']:.3f} | "
                f"{b['sfdr_db']:.2f} | {r['sfdr_db']:.2f} | +{r['sfdr_db'] - b['sfdr_db']:.2f} |")
        self.assertIn("at or below 9.0: baseline 4 of 4, re-take 0 of 4", table1)
        self.assertIn("below 62: baseline 4 of 4, re-take 0 of 4", table1)
        self.assertIn("corners whose ENOB fail state changed: " + ", ".join(f"`{c}`" for c in sorted(CORNERS)), table1)
        self.assertIn("corners whose SFDR fail state changed: " + ", ".join(f"`{c}`" for c in sorted(CORNERS)), table1)
        self.assertIn("corners moving at all (|delta| >= 0.0005): 4 of 4", table1)
        moves = {c: expected(retake[c])["sfdr_db"] - expected(base[c])["sfdr_db"] for c in CORNERS}
        biggest = max(CORNERS, key=lambda c: (abs(moves[c]), c))
        self.assertIn(f"- largest per-corner SFDR move: +{moves[biggest]:.2f} dB (`{biggest}`)", table1)

    @with_fixture
    def test_a_corner_present_on_one_side_only_is_reported_not_compared(self, root: Path):
        base = {c: sine_log(478.0, -60.0, 0.1 * i) for i, c in enumerate(CORNERS)}
        retake = dict(base)
        del retake["tt_125c_3.63v"]
        fx = Fixture(root, base, retake)
        rc, out, err = fx.run()
        self.assertEqual((rc, err), (0, ""))
        self.assertIn("- shared corners (3): ", out)
        self.assertIn("- corners baseline only (1, not compared): `tt_125c_3.63v`", out)
        self.assertNotIn("| `tt_125c_3.63v` |", out.split("## 1.")[1])


class Refusals(unittest.TestCase):
    @with_fixture
    def test_a_log_that_no_longer_matches_its_manifest_is_refused(self, root: Path):
        logs = {c: sine_log(478.0, -60.0) for c in CORNERS}
        fx = Fixture(root, logs, logs)
        fx.logs[BASE][CORNERS[0]].write_text(sine_log(477.0, -60.0), encoding="utf-8")
        rc, out, err = fx.run()
        self.assertEqual((rc, out), (1, ""))
        self.assertIn(f"{CORNERS[0]}.log sha256", err)
        self.assertIn("!= manifest", err)

    @with_fixture
    def test_a_short_restore_is_refused(self, root: Path):
        logs = {c: sine_log(478.0, -60.0) for c in CORNERS}
        fx = Fixture(root, logs, logs)
        fx.logs[RETAKE][CORNERS[1]].unlink()
        rc, out, err = fx.run()
        self.assertEqual((rc, out), (1, ""))
        self.assertIn("1 manifest log(s) not restored", err)
        self.assertIn(CORNERS[1], err)

    @with_fixture
    def test_a_log_outside_the_manifest_is_refused(self, root: Path):
        logs = {c: sine_log(478.0, -60.0) for c in CORNERS}
        fx = Fixture(root, logs, logs)
        (fx.logs[BASE][CORNERS[0]].parent / "ss_27c_3.30v.log").write_text(
            sine_log(478.0, -60.0), encoding="utf-8")
        rc, out, err = fx.run()
        self.assertEqual((rc, out), (1, ""))
        self.assertIn("not in the manifest", err)
        self.assertIn("ss_27c_3.30v", err)

    @with_fixture
    def test_an_unreadable_log_is_refused_by_name(self, root: Path):
        logs = {c: sine_log(478.0, -60.0) for c in CORNERS}
        short = sine_log(478.0, -60.0).splitlines()
        logs[CORNERS[2]] = "\n".join(short[:-1]) + "\n"  # 63 samples
        fx = Fixture(root, logs, logs)
        rc, out, err = fx.run()
        self.assertEqual((rc, out), (1, ""))
        self.assertIn("unreadable log(s)", err)
        self.assertIn(f"{CORNERS[2]}: log is missing 1 of 64 samples", err)

    @with_fixture
    def test_a_pair_that_is_not_a_supersession_is_refused_unless_allowed(self, root: Path):
        logs = {c: sine_log(478.0, -60.0) for c in CORNERS}
        fx = Fixture(root, logs, logs, supersedes="(none \u2014 a different claim)")
        rc, out, err = fx.run()
        self.assertEqual((rc, out), (1, ""))
        self.assertIn(f"{RETAKE} does not supersede {BASE} (its Supersedes chain: none)", err)
        rc, out, err = fx.run("--allow-unlinked")
        self.assertEqual((rc, err), (0, ""))
        self.assertNotIn("Supersedes chain", out)
        self.assertIn("| +0.000 |", out)

    @with_fixture
    def test_the_supersedes_chain_is_walked_to_the_baseline(self, root: Path):
        logs = {c: sine_log(478.0, -60.0) for c in CORNERS}
        fx = Fixture(root, logs, logs)
        mid = "20260101-120000-ccccccc"
        (root / "sim" / "adc-enob-fft" / "records" / f"{mid}.md").write_text(
            f"# Record {mid}\n\n- **Record ID**: {mid}\n- **Supersedes**: {BASE}\n",
            encoding="utf-8")
        (root / "sim" / "adc-enob-fft" / "records" / f"{RETAKE}.md").write_text(
            f"# Record {RETAKE}\n\n- **Record ID**: {RETAKE}\n- **Supersedes**: {mid}\n",
            encoding="utf-8")
        self.assertEqual(frd.supersedes_chain(root, "adc-enob-fft", RETAKE), [mid, BASE])
        rc, out, err = fx.run()
        self.assertEqual((rc, err), (0, ""))
        self.assertIn(f"- re-take Supersedes chain: {mid} -> {BASE}", out)

    def test_a_missing_noise_record_or_composer_refuses_only_table_2(self):
        logs = {c: sine_log(478.0, -60.0) for c in CORNERS}
        for gone, message in (
            ("sim/comparator-preamp-noise/records/20260801-123440-033b56b.md",
             "error: per-corner composition: "),
            ("sim/adc-enob-fft/testbench/compose_enob_by_corner.py",
             "error: missing sim/adc-enob-fft/testbench/compose_enob_by_corner.py"),
        ):
            with self.subTest(gone=gone), tempfile.TemporaryDirectory() as tmp:
                fx = Fixture(Path(tmp), logs, logs)
                (fx.root / gone).unlink()
                rc, out, err = fx.run()
                self.assertEqual((rc, out), (1, ""))
                self.assertIn(message, err)
                rc, out, err = fx.run("--no-per-corner")
                self.assertEqual((rc, err), (0, ""))

    def test_a_missing_record_or_manifest_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with contextlib.redirect_stderr(io.StringIO()) as err:
                rc = frd.main(["--baseline", BASE, "--retake", RETAKE,
                               "--allow-unlinked"], repo_root=root)
            self.assertEqual(rc, 1)
            self.assertIn(f"no record {RETAKE} under sim/adc-enob-fft/records/", err.getvalue())

    @with_fixture
    def test_a_baseline_that_is_no_record_id_is_refused(self, root: Path):
        logs = {c: sine_log(478.0, -60.0) for c in CORNERS}
        Fixture(root, logs, logs)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
            rc = frd.main(["--baseline", "not-an-id", "--retake", RETAKE], repo_root=root)
        self.assertEqual(rc, 1)
        self.assertIn("no record not-an-id under sim/adc-enob-fft/records/", err.getvalue())

    @with_fixture
    def test_a_missing_manifest_is_refused(self, root: Path):
        logs = {c: sine_log(478.0, -60.0) for c in CORNERS}
        fx = Fixture(root, logs, logs)
        (root / "manifests" / "artifacts" / f"adc-enob-fft-{RETAKE}.manifest.json").unlink()
        rc, out, err = fx.run()
        self.assertEqual((rc, out), (1, ""))
        self.assertIn("no artifact manifest manifests/artifacts/adc-enob-fft-" + RETAKE, err)

    def test_a_non_positive_sigma_is_refused_before_reading_anything(self):
        with tempfile.TemporaryDirectory() as tmp:
            with contextlib.redirect_stderr(io.StringIO()) as err:
                rc = frd.main(["--baseline", BASE, "--retake", RETAKE, "--sigma-extra-lsb", "0"],
                              repo_root=Path(tmp))
            self.assertEqual(rc, 1)
            self.assertIn("--sigma-extra-lsb must be positive", err.getvalue())


class TableHelpers(unittest.TestCase):
    def test_delta_signs_and_unavailable_cells(self):
        self.assertEqual(frd._delta(8.9, 9.1, 3), "+0.200")
        self.assertEqual(frd._delta(9.1, 8.9, 3), "\u22120.200")
        self.assertEqual(frd._delta(9.0, 9.0, 3), "+0.000")
        self.assertEqual(frd._delta(None, 9.0, 3), "n/a")
        self.assertEqual(frd._fmt(None, 3), "noise-unavailable")
        self.assertEqual(frd._fmt(8.9244, 3), "8.924")
        self.assertEqual(frd._fmt(60.276, 2), "60.28")

    def test_fail_rule_is_at_or_below_for_enob_and_strictly_below_for_sfdr(self):
        rows = {"a": 9.0, "b": 9.001, "c": 8.999}
        self.assertEqual(frd._fails(rows, 9.0, True), ["a", "c"])
        self.assertEqual(frd._fails({"a": 62.0, "b": 61.99, "c": 70.0}, 62.0, False), ["b"])

    def test_worst_ties_break_on_corner_id_so_the_output_is_deterministic(self):
        self.assertEqual(frd._worst({"b": 1.0, "a": 1.0}), ("a", 1.0))


if __name__ == "__main__":
    unittest.main()
