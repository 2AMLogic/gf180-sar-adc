#!/usr/bin/env python3
"""`layout/erc/run_erc.py`'s record must observe, not assert (issue #1239).

    python3 -m unittest discover -s sim/tests -v

The Markdown record `write_record()` mints carries a per-case table of what
`klt erc` reported. Below that table it used to carry prose restating the
supply case's *expected* outcome as an *observation*: "`erc_status`: `clean`
-- no connectivity rule fired and no connectivity work was skipped",
"`erc.missing_tie`: zero, over 25 wells", "`vdd`: one island", and a note
calling exit `4` "the expected code for **every** gf180mcu run". None of it
was derived from the reports in `results`; it was template text. So a
failing supply case minted a record whose table said
`{"erc.missing_tie": 1}`, `violations`, exit `3`, `FAIL` -- and whose prose
still said nothing fired and every tie was present. In a repository whose
product is evidence, a record that contradicts its own table is worse than
one that says less.

What this suite pins:

| Claim | How |
|---|---|
| A failed supply case is reported as failed | the committed supply report is given one synthetic `erc.missing_tie` finding, `violations`/`violations`, exit 3 -- the issue's own reproduction -- and the minted record must carry that finding and no success prose |
| No record carries an unconditional success claim | the retired sentences are absent from a passing record too, since the defect was that they did not depend on the data |
| The control description is read from `cases.json` | the template described the `tie-wrong-implant` control as narrowed on `Pplus`; the control moved to `Poly2` in #836 and the template did not follow |
| Expectation and observation are labelled apart | the `cases.json` claim appears only under the expected heading; the observed section holds only what the report retains |
| An asserted well side is named, not denied | since #1327 the substrate tie rests on `well_boxes`: the `**Not claimed**` bullet lists the ties `erc_coverage.checked_by_well_assertion` names, the observed section quotes `well_assertion_coverage`, and `check_case` pins both -- the retired sentence saying `erc.missing_tie` never graded the substrate is absent |
| The `**Overall**` line still parses | `scripts/check_layout_pins.py` reads a family's first `**Overall**` line for its verdict; its own parser is the oracle |

The committed reports under `layout/erc/reports/` are re-asserted through
the runner's own `check_case`, exactly as `--verify` does, so the passing
fixture is the real thing rather than a hand-built lookalike. `REPORTS_DIR`
and `RECORDS_DIR` are redirected to a temp directory: `layout/erc/records/`
is append-only evidence and this suite must never add to it. Stdlib only;
no `klt` and no geometry.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _loadmod import load_module  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
LAYOUT = REPO / "layout"
ERC = LAYOUT / "erc"
CASES = ERC / "cases.json"
REPORTS = ERC / "reports"
RUNNER = ERC / "run_erc.py"
CHECK_LAYOUT_PINS = REPO / "scripts" / "check_layout_pins.py"

SUPPLY = "adc_block.supply"
WRONG_IMPLANT = "adc_block.tie-wrong-implant.control"
REC_ID = "19700101-000000-testsha"
TOOLCHAIN = {
    "klt_version": "0.0.0-test",
    "klayout_package": "0.30.13",
    "klt_git_commit": "deadbeef",
    "klt_install": "git+https://example.invalid/klayout-tools@deadbeef",
    "repo_git_sha": "abc1234",
}

EXPECTED_HEADING = "## Expected (cases.json)"
OBSERVED_HEADING = "## Supply case: observed"

#: Sentences the template emitted whatever the reports said. Each states the
#: supply case's expected outcome as an observation of this run.
RETIRED_SUCCESS_PROSE = (
    "no connectivity rule fired and no connectivity work was skipped",
    "`erc.missing_tie`: zero",
    "`vdd`: one island",
    "`vss`: one island",
    "the 25 n-well taps routed into it",
)

#: The exit-code note that was false on its own record: two of the five
#: committed cases exit 3 by design.
RETIRED_EXIT_CODE_CLAIM = "expected code for **every** gf180mcu run"

#: What the template hard-coded about the discrimination control. The
#: control's `tap_requires` moved from `Pplus` 31/0 to `Poly2` 30/0 in #836
#: and `cases.json` says so; this sentence did not.
RETIRED_CONTROL_DESCRIPTION = "narrowed on `Pplus` 31/0 instead of `Nplus` 32/0"

SUBSTRATE_TIE = 'erc.missing_tie:["substrate_tie"]'

RETIRED_SUBSTRATE_LIMIT_PROSE = (
    "- **Not claimed** — the substrate tie.",
    "never by `erc.missing_tie`",
)


def _give_supply_a_missing_tie(report: dict, exit_code: int) -> int:
    """The issue's reproduction: one synthetic untapped well, and the
    envelope `klt erc` emits for it. Returns the exit code to record."""
    report["erc_findings"] = (report.get("erc_findings") or []) + [
        {
            "rule": "erc.missing_tie",
            "description": "well/tub tap is not connected to declared net 'vdd'",
            "net": "vdd",
            "other_net": None,
            "gate_id": None,
            "layer": "nwell_tap",
            "bbox": None,
            "islands": None,
        }
    ]
    report["erc_status"] = "violations"
    report["status"] = "violations"
    return 3


def _drop_asserted_well_side(report: dict, exit_code: int) -> int:
    """A report in which no checked tie rested on a caller-asserted well
    region. Returns the exit code to record."""
    report["erc_coverage"].pop("checked_by_well_assertion", None)
    return exit_code


class ErcRecordClaimsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if str(LAYOUT) not in sys.path:
            sys.path.insert(0, str(LAYOUT))
        cls.run_erc = load_module("_erc_record_claims_run_erc", RUNNER)
        cls.klt_env = sys.modules["klt_env"]
        cls.pins = load_module(
            "_erc_record_claims_check_layout_pins", CHECK_LAYOUT_PINS
        )
        with open(CASES, encoding="utf-8") as fh:
            cls.manifest = json.load(fh)
        cls.report_dir = REPORTS / cls.klt_env.latest_record(str(REPORTS))
        cls.supply_case = next(
            c for c in cls.manifest["cases"] if c["name"] == SUPPLY
        )
        cls.wrong_implant_case = next(
            c for c in cls.manifest["cases"] if c["name"] == WRONG_IMPLANT
        )

    def _results(self, mutate_supply=None) -> list[dict]:
        """The committed reports, asserted by `check_case` exactly as
        `--verify` asserts them and shaped as `main()` shapes them for
        `write_record()`."""
        results = []
        for case in self.manifest["cases"]:
            with open(
                self.report_dir / f"{case['name']}.erc.json", encoding="utf-8"
            ) as fh:
                report = json.load(fh)
            exit_code = report.pop("_klt_exit_code", None)
            if case["name"] == SUPPLY and mutate_supply is not None:
                exit_code = mutate_supply(report, exit_code)
            with open(ERC / case["spec"], encoding="utf-8") as fh:
                spec = json.load(fh)
            failures = self.run_erc.check_case(
                case, report, exit_code, spec, self.manifest["layout_sha256"]
            )
            results.append(
                {
                    "name": case["name"],
                    "case": case,
                    "report": report,
                    "text": "",
                    "exit_code": exit_code,
                    "failures": failures,
                }
            )
        return results

    def _mint(self, results: list[dict]) -> str:
        overall_ok = not any(r["failures"] for r in results)
        with tempfile.TemporaryDirectory() as tmp:
            self.run_erc.REPORTS_DIR = str(Path(tmp) / "reports")
            self.run_erc.RECORDS_DIR = str(Path(tmp) / "records")
            Path(self.run_erc.REPORTS_DIR).mkdir()
            path = self.run_erc.write_record(
                REC_ID,
                self.manifest,
                results,
                TOOLCHAIN,
                overall_ok,
                "#1239",
            )
            return Path(path).read_text(encoding="utf-8")

    def _mint_passing(self) -> str:
        results = self._results()
        self.assertEqual(
            [f for r in results for f in r["failures"]],
            [],
            "the committed reports no longer match cases.json; the passing "
            "fixture is not passing (`python3 layout/erc/run_erc.py --verify`)",
        )
        return self._mint(results)

    def _mint_failing_supply(self) -> str:
        results = self._results(_give_supply_a_missing_tie)
        supply = next(r for r in results if r["name"] == SUPPLY)
        self.assertTrue(
            supply["failures"], "the mutation did not make the supply case fail"
        )
        return self._mint(results)

    def _supply_report(self) -> tuple[dict, int, dict]:
        """The committed supply report (its `_klt_exit_code` popped) and the
        spec it was run with -- the inputs `check_case` asserts against."""
        with open(
            self.report_dir / f"{SUPPLY}.erc.json", encoding="utf-8"
        ) as fh:
            report = json.load(fh)
        exit_code = report.pop("_klt_exit_code", None)
        with open(ERC / self.supply_case["spec"], encoding="utf-8") as fh:
            spec = json.load(fh)
        return report, exit_code, spec

    def _observed_section(self, text: str) -> str:
        return text[text.index(OBSERVED_HEADING) : text.index("## Artifacts")]

    def test_the_passing_fixture_is_the_real_committed_run(self) -> None:
        """Guards the other tests against a fixture that passes for the
        wrong reason: the committed supply report is the clean one."""
        supply = next(r for r in self._results() if r["name"] == SUPPLY)
        self.assertEqual(supply["failures"], [])
        self.assertEqual(supply["report"]["erc_status"], "clean")
        self.assertEqual(supply["report"]["erc_findings"], [])

    def test_a_passing_record_identifies_every_control_and_its_expectation(
        self,
    ) -> None:
        text = self._mint_passing()
        for case in self.manifest["cases"]:
            with self.subTest(case=case["name"]):
                self.assertIn(
                    f"`{case['name']}` — {case['role']}: {case['claim']}", text
                )
                self.assertIn(
                    f"  - `expect`: `{json.dumps(case['expect'])}`", text
                )
        self.assertIn(
            "A check that reports nothing is evidence only if it could have "
            "reported something",
            text,
        )
        self.assertIn("`layout/erc/README.md` carries the reasoning", text)

    def test_a_passing_record_labels_the_supply_claim_as_expected_not_observed(
        self,
    ) -> None:
        text = self._mint_passing()
        self.assertIn(
            f"- **Expected claim** — what `layout/erc/cases.json` expects of "
            f"the supply case, not what this run observed: "
            f"{self.supply_case['claim']}",
            text,
        )
        self.assertNotIn("- **Claim** —", text)

    def test_the_supply_observation_is_read_from_the_report(self) -> None:
        """Every quantity in the observed section is one the committed JSON
        report retains, and the section says what that report says."""
        text = self._mint_passing()
        observed = self._observed_section(text)
        with open(
            self.report_dir / f"{SUPPLY}.erc.json", encoding="utf-8"
        ) as fh:
            report = json.load(fh)
        coverage = report["erc_coverage"]
        by_rule: dict[str, int] = {}
        for entry in coverage["checked"]:
            rule = entry.split(":", 1)[0]
            by_rule[rule] = by_rule.get(rule, 0) + 1
        antenna = report["coverage"]
        antenna_reasons: dict[str, int] = {}
        for entry in antenna["skipped"]:
            reason = entry["reason"]
            antenna_reasons[reason] = antenna_reasons.get(reason, 0) + 1
        self.assertIn(
            f"- `klt erc` exit `{report['_klt_exit_code']}`; `status`: "
            f"`{report['status']}` -- the antenna half of the envelope: "
            "`coverage` lists "
            f"{len(antenna['checked'])} checked and "
            f"{len(antenna['skipped'])} skipped, by reason "
            f"`{json.dumps(antenna_reasons)}`.",
            observed,
        )
        self.assertIn(
            f"- `erc_status`: `{report['erc_status']}` -- the connectivity "
            "half of the envelope.",
            observed,
        )
        self.assertIn(
            "- `erc_findings`: 0 -- by rule `{}`; nets `{}`.", observed
        )
        self.assertIn(
            f"- `erc_coverage.checked`: {len(coverage['checked'])} -- by rule "
            f"`{json.dumps(by_rule)}`.",
            observed,
        )
        self.assertIn(
            "- `erc_coverage.skipped`: 0 -- by reason `{}`.", observed
        )
        self.assertIn(
            "- `erc_coverage.checked_by_well_assertion`: "
            f"{len(coverage['checked_by_well_assertion'])} -- "
            f"`{json.dumps(coverage['checked_by_well_assertion'])}`.",
            observed,
        )
        self.assertIn(
            "- `erc_coverage.well_assertion_coverage`: "
            f"{len(coverage['well_assertion_coverage'])} -- "
            f"`{json.dumps(coverage['well_assertion_coverage'])}`.",
            observed,
        )
        self.assertIn(f"- `gate_count`: {report['gate_count']} gate nets.", observed)
        self.assertIn("- **Match** — yes, the report matched `cases.json`.", observed)

    def test_a_passing_record_keeps_the_antenna_and_connectivity_distinction(
        self,
    ) -> None:
        """`status` is the antenna half and `erc_status` the connectivity
        half; Item 11 grades the latter. That reading has to survive the
        rewrite, because `status: not_checked` on every gf180mcu run is
        otherwise indistinguishable from a failure."""
        text = self._mint_passing()
        self.assertIn(
            "`status` is the antenna half of `klt erc`'s envelope and "
            "`erc_status` is the connectivity half",
            text,
        )
        self.assertIn("Item 11 grades the connectivity rules", text)
        self.assertIn("`0` clean/clean_partial, `3` violations, `4` no antenna", text)

    def test_a_passing_record_names_the_asserted_well_side_and_audit_pointer(
        self,
    ) -> None:
        """Since issue #1327 the substrate tie is declared through asserted
        `well_boxes`, so what the run cannot corroborate is the asserted
        REGION, never the tie: the bullet names the ties `klt erc` itself
        lists in `erc_coverage.checked_by_well_assertion`, and the retired
        sentence saying `erc.missing_tie` never graded the substrate is
        gone."""
        text = self._mint_passing()
        self.assertIn(
            "- **Not claimed** — that an asserted well region is drawn "
            "geometry.",
            text,
        )
        self.assertIn(
            "`erc_coverage.checked_by_well_assertion` names the ties whose "
            "well side is the caller's `well_boxes` assertion: "
            f"`{SUBSTRATE_TIE}`. `klt erc` grades every merged asserted "
            "polygon for a tap that reaches the declared net",
            text,
        )
        self.assertIn("provenance is recorded in the supply spec", text)
        self.assertIn(
            "- **Separate geometry audit** — `layout/erc/well_tap_audit.py` "
            "(`layout/erc/well-tap-audit.json`)",
            text,
        )
        for sentence in RETIRED_SUBSTRATE_LIMIT_PROSE:
            self.assertNotIn(sentence, text)

    def test_a_record_with_no_asserted_well_side_says_so(self) -> None:
        """The bullet is read from the report, not restated from the spec: a
        report whose coverage lists no well-asserted tie mints a record that
        says the list is empty, and makes no claim about asserted regions."""
        text = self._mint(self._results(_drop_asserted_well_side))
        self.assertIn(
            "- **Not claimed** — nothing rests on an asserted well region: "
            "`erc_coverage.checked_by_well_assertion` is empty",
            text,
        )
        self.assertNotIn(
            "- **Not claimed** — that an asserted well region is drawn", text
        )

    def test_check_case_pins_the_asserted_well_side_by_name(self) -> None:
        """`erc_coverage_checked_by_well_assertion` is asserted by name,
        exactly as `erc_coverage_checked_rules` is: a report that stops
        listing the substrate tie there fails with a named mismatch, so the
        weaker provenance of an asserted well cannot go unrecorded."""
        report, exit_code, spec = self._supply_report()
        sha = self.manifest["layout_sha256"]
        self.assertEqual(
            self.run_erc.check_case(
                self.supply_case, dict(report), exit_code, spec, sha
            ),
            [],
        )
        report["erc_coverage"]["checked_by_well_assertion"] = []
        failures = self.run_erc.check_case(
            self.supply_case, report, exit_code, spec, sha
        )
        self.assertEqual(
            failures,
            [
                "erc_coverage.checked_by_well_assertion does not contain "
                f"{SUBSTRATE_TIE!r} -- the tie's well side was not graded as a "
                "caller assertion"
            ],
        )

    def test_check_case_pins_wrong_rail_findings_to_their_own_tie(self) -> None:
        """Both ties are active in each wrong-rail control, so a count and a
        net cannot say which tie failed. Re-attributing every finding to the
        other tie must fail verification (review of #1333)."""
        sha = self.manifest["layout_sha256"]
        swaps = {
            "adc_block.substrate-tie-wrong-rail.control": (
                "substrate_tie", "nwell_tap"),
            "adc_block.tie-wrong-rail.control": ("nwell_tap", "substrate_tie"),
        }
        for name, (own, other) in swaps.items():
            case = next(c for c in self.manifest["cases"] if c["name"] == name)
            with open(self.report_dir / f"{name}.erc.json", encoding="utf-8") as fh:
                report = json.load(fh)
            exit_code = report.pop("_klt_exit_code", None)
            with open(ERC / case["spec"], encoding="utf-8") as fh:
                spec = json.load(fh)
            self.assertEqual(
                self.run_erc.check_case(case, report, exit_code, spec, sha), [])
            for finding in report["erc_findings"]:
                self.assertEqual(finding["layer"], own)
                finding["layer"] = other
            failures = self.run_erc.check_case(case, report, exit_code, spec, sha)
            self.assertTrue(
                any(f.startswith("erc_finding_counts_by_tie: expected ")
                    for f in failures), failures)

    def test_check_case_pins_the_well_assertion_coverage_entry(self) -> None:
        """T1 item 11 asks a claimant to quote a `well_boxes` tie's
        `well_assertion_coverage` entry. The pin turns that quote into
        something `--verify` asserts from the committed bytes: a report whose
        assertion stops covering the drawn diffusion fails."""
        report, exit_code, spec = self._supply_report()
        entry = report["erc_coverage"]["well_assertion_coverage"][0]
        self.assertEqual(entry["id"], SUBSTRATE_TIE)
        self.assertEqual(entry["uncovered_tap_area_um2"], 0.0)
        entry["uncovered_tap_area_um2"] = 1.0
        failures = self.run_erc.check_case(
            self.supply_case,
            report,
            exit_code,
            spec,
            self.manifest["layout_sha256"],
        )
        self.assertEqual(len(failures), 1)
        self.assertTrue(
            failures[0].startswith("erc_well_assertion_coverage: expected "),
            failures[0],
        )

    def test_a_passing_record_carries_the_provenance(self) -> None:
        text = self._mint_passing()
        self.assertIn(f"- **Record ID** — `{REC_ID}`", text)
        self.assertIn(
            f"- **Geometry** — `{self.manifest['layout']}` (sha256 "
            f"`{self.manifest['layout_sha256']}`), top cell "
            f"`{self.manifest['layout_top']}`.",
            text,
        )
        self.assertIn("| `klt_version` | `0.0.0-test` |", text)
        self.assertIn(
            f"- **Author** — Loom Builder agent (issue #1239)", text
        )
        self.assertNotIn("## Failures", text)

    def test_a_failed_supply_case_is_reported_as_failed(self) -> None:
        text = self._mint_failing_supply()
        observed = self._observed_section(text)
        self.assertIn("- **Overall** — FAIL (at least one case did not match", text)
        self.assertIn(
            f"| `{SUPPLY}` | {self.supply_case['role']} | `violations` | "
            '`violations` | `{"erc.missing_tie": 1}` | 3 | **NO** |',
            text,
        )
        self.assertIn(
            "- `erc_findings`: 1 -- by rule `{\"erc.missing_tie\": 1}`; nets "
            '`{"erc.missing_tie": ["vdd"]}`.',
            observed,
        )
        self.assertIn(
            "- `erc_status`: `violations` -- the connectivity half of the "
            "envelope.",
            observed,
        )
        self.assertIn(
            "- `klt erc` exit `3`; `status`: `violations`", observed
        )
        self.assertIn("- **Match** — **NO**, see the failure list below.", observed)
        self.assertIn("## Failures", text)
        self.assertIn(
            f"- `{SUPPLY}`: erc_status: expected 'clean', got 'violations'",
            text,
        )
        self.assertIn(
            f"- `{SUPPLY}`: erc_finding_counts: expected {{}}, "
            "got {'erc.missing_tie': 1}",
            text,
        )

    def test_a_failed_supply_case_carries_no_success_claim(self) -> None:
        self._assert_no_retired_prose(self._mint_failing_supply())

    def test_a_passing_record_carries_no_unconditional_success_claim(self) -> None:
        """The defect was that the prose did not depend on the data, so the
        sentences are gone rather than made conditional: a passing record
        shows the quantities and lets the reader read them."""
        self._assert_no_retired_prose(self._mint_passing())

    def _assert_no_retired_prose(self, text: str) -> None:
        for sentence in RETIRED_SUCCESS_PROSE + RETIRED_SUBSTRATE_LIMIT_PROSE:
            with self.subTest(sentence=sentence):
                self.assertNotIn(sentence, text)
        self.assertNotIn(RETIRED_EXIT_CODE_CLAIM, text)
        self.assertNotIn("## What the supply case actually says", text)

    def test_the_observed_section_holds_only_what_the_report_retains(self) -> None:
        """The JSON report carries no per-net island or label data, so a
        record that states "one island" there is not reading its evidence.
        The quantity belongs to the claim, which is labelled as expected."""
        for text in (self._mint_passing(), self._mint_failing_supply()):
            with self.subTest(overall=text.split("**Overall** — ")[1][:4]):
                self.assertLess(
                    text.index(EXPECTED_HEADING), text.index(OBSERVED_HEADING)
                )
                self.assertIn(
                    self.supply_case["claim"], text[: text.index(OBSERVED_HEADING)]
                )
                self.assertNotIn(
                    "exactly one electrical island", self._observed_section(text)
                )
                self.assertNotIn("Nplus-marked tap", self._observed_section(text))

    def test_the_control_description_comes_from_cases_json(self) -> None:
        text = self._mint_passing()
        self.assertNotIn(RETIRED_CONTROL_DESCRIPTION, text)
        self.assertIn(self.wrong_implant_case["claim"], text)
        self.assertIn("narrowed on Poly2 30/0 instead of Nplus 32/0", text)

    def test_the_overall_line_is_the_first_verdict_check_layout_pins_reads(
        self,
    ) -> None:
        for text, word in (
            (self._mint_passing(), "PASS"),
            (self._mint_failing_supply(), "FAIL"),
        ):
            with self.subTest(overall=word):
                self.assertEqual(
                    self.pins._parse_verdict(text), (word, word == "FAIL", True)
                )

    def test_minting_never_touches_the_committed_record_tree(self) -> None:
        before = sorted(p.name for p in (ERC / "records").iterdir())
        self._mint_passing()
        self._mint_failing_supply()
        self.assertEqual(sorted(p.name for p in (ERC / "records").iterdir()), before)


if __name__ == "__main__":
    unittest.main()
