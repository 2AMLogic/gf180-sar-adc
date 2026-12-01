#!/usr/bin/env python3
"""Every `layout/` evidence record's self-description comes from one place
(issues #795, #1186).

    python3 -m unittest discover -s sim/tests -v

Why this file exists. `layout/{drc,erc,lvs,power}/run_*.py` each mint an
append-only evidence record, and each record ends with a line naming who
produced it:

    - **Author** — Loom Builder agent (issue #795)

The issue named there is the issue the *run* was minted for, not the issue
that stood the flow up. `run_erc.py` learned that the hard way -- it had
`#330` hard-coded, so every later re-run shipped a record claiming it
existed for a reason it did not -- and the fix was a per-run `--issue`
flag. That fix was copied to `run_power.py` and stopped there. `run_drc.py`
and `run_lvs.py` went on hard-coding `#15` and `#51`, which is why all 15
committed DRC records and all 16 committed LVS records misattribute
themselves. In a repository whose product is provenance, that is a
correctness defect, and it is one a fourth fork of the same two lines could
reintroduce silently.

So the Author line now has exactly one implementation,
`klt_env.author_line`, and this suite is what keeps it that way. Issue
#1186 finished the same consolidation for the rest of the record-minting
plumbing the runners had kept open-coded -- the `## Toolchain` table, the
`## Failures` block, the `- **Timestamp**` line -- and closed the
check-then-write window in `write_record_text` with an exclusive `"x"`
open, the same way `design/sar-logic/flow/flow_env.py` did for its own
records (#1148). The checks split by what they can prove:

| Class | Claim |
|---|---|
| `AuthorLineTests` / `WriteRecordTextTests` | the shared helpers produce the exact bytes a record carries, and `write_record_text` refuses an existing record without touching it |
| `ToolchainSectionTests` / `CaseFailuresSectionTests` / `TimestampLineTests` | the three shared Markdown sections emit exactly the bytes the runners used to open-code (#1186) |
| `ReportRunnerParserTests` | the CLI `run_erc.py` and `run_power.py` share is one parser, and its `--issue` help names no particular issue |
| `RunnerWiringTests` | all five runners route their Author line, Toolchain table, Failures block and Timestamp line through `klt_env` -- a new fork that re-hard-codes a number, a table or a `strftime` goes red here |
| `DrcRecordTextTests` | end-to-end: `run_drc.py`'s own `write_record()` stamps the `--issue` value, omits the clause when unset, and carries the shared sections |

Stdlib only, by construction: none of it runs `klt` or needs the pip
`klayout` package, so it runs on this repo's CI path (`.github/workflows/
ci.yml` installs neither) rather than only where a full layout environment
exists. The committed records under `layout/*/records/` are append-only and
are deliberately NOT rewritten by any of this -- what #795 closes is the
next record, not the 31 already on file.
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from _loadmod import load_module

REPO = Path(__file__).resolve().parents[2]
LAYOUT = REPO / "layout"
KLT_ENV = LAYOUT / "klt_env.py"

RUNNERS = {
    "drc": LAYOUT / "drc" / "run_drc.py",
    "erc": LAYOUT / "erc" / "run_erc.py",
    "lvs": LAYOUT / "lvs" / "run_lvs.py",
    "power": LAYOUT / "power" / "run_power.py",
    "sar_ctrl": LAYOUT / "lvs" / "run_sar_ctrl_lvs.py",
}

#: The four signoff runners whose records carry a `## Toolchain` table and
#: whose `write_record()` shares one shape (#1186).
SIGNOFF_RUNNERS = ("drc", "erc", "lvs", "power")

#: The signoff runners whose `results` share the `write_case_reports` dict
#: schema (`name` + `failures`) and so share the `## Failures` block. `lvs`
#: is deliberately not here: its block merges three sources and does not
#: backtick the case names, so it keeps its own formatting.
CASE_FAILURES_RUNNERS = ("drc", "erc", "power")

#: The literal prefix a record's Author line starts with. Asserted rather
#: than imported so a change to the wording has to be made deliberately
#: here too, not just in `klt_env`.
AUTHOR_PREFIX = "- **Author** — Loom Builder agent"

#: The literal prefix a record's Timestamp line starts with, for the same
#: reason as `AUTHOR_PREFIX`.
TIMESTAMP_PREFIX = "- **Timestamp** — "


def load_klt_env():
    """Import `layout/klt_env.py` by path.

    `layout/` is a plain directory, not a package; the module is loaded by
    file path the same way the other layout-facing suites here load theirs.
    `klt_env` imports `toolchain_pin` from beside itself, so `layout/` goes
    on `sys.path` first.
    """
    if str(LAYOUT) not in sys.path:
        sys.path.insert(0, str(LAYOUT))
    return load_module("klt_env", KLT_ENV)


class AuthorLineTests(unittest.TestCase):
    """`author_line` is the only thing that decides what a record claims
    about its own authorship."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.klt_env = load_klt_env()

    def test_an_issue_is_stamped_as_a_parenthetical(self) -> None:
        self.assertEqual(
            self.klt_env.author_line("#795"),
            f"{AUTHOR_PREFIX} (issue #795)",
        )

    def test_no_issue_omits_the_clause_entirely(self) -> None:
        """An unstamped record must say *nothing* about which issue it was
        minted for, rather than something false -- this is the whole point
        of the flag being per-run."""
        self.assertEqual(self.klt_env.author_line(None), AUTHOR_PREFIX)
        self.assertNotIn("issue", self.klt_env.author_line(None))

    def test_an_empty_string_is_treated_as_unstamped(self) -> None:
        """`--issue ''` must not mint `(issue )`."""
        self.assertEqual(self.klt_env.author_line(""), AUTHOR_PREFIX)

    def test_the_issue_value_is_passed_through_verbatim(self) -> None:
        """No reformatting: the runner's caller owns the `#` convention, so
        a bare number stays a bare number rather than being silently
        prefixed into something the record did not say."""
        self.assertEqual(
            self.klt_env.author_line("795"), f"{AUTHOR_PREFIX} (issue 795)"
        )


class WriteRecordTextTests(unittest.TestCase):
    """`write_record_text` defines the bytes a record is made of."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.klt_env = load_klt_env()

    def test_lines_are_joined_with_single_newlines_and_nothing_appended(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rec.md"
            returned = self.klt_env.write_record_text(
                str(path), ["# Record", "", "body"]
            )
            self.assertEqual(returned, str(path))
            self.assertEqual(path.read_bytes(), b"# Record\n\nbody")

    def test_the_record_is_written_utf8(self) -> None:
        """The Author line's em dash is non-ASCII, so the encoding is not
        incidental -- a platform default of cp1252 would mangle every
        record this repo mints."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rec.md"
            self.klt_env.write_record_text(
                str(path), [self.klt_env.author_line("#795")]
            )
            self.assertEqual(
                path.read_bytes(),
                f"{AUTHOR_PREFIX} (issue #795)".encode("utf-8"),
            )

    def test_an_existing_record_is_refused_and_left_byte_identical(self) -> None:
        """`write_record_text` is the append-only guard's last line (#1186).

        `reserve_record_slot` checks `os.path.exists` and then this writes;
        between the two, a second run minting the same record ID can create
        the file. Opening with `"x"` makes the OS refuse an existing path in
        the same call that would have created it, so the window is closed
        rather than merely narrow -- the same fix `flow_env.write_record`
        made for `design/sar-logic/flow/` (#1148).
        """
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rec.md"
            original = b"# Record\n\nfirst run's bytes\n"
            path.write_bytes(original)
            with self.assertRaises(self.klt_env.ToolingError) as caught:
                self.klt_env.write_record_text(str(path), ["# Record", "", "second run"])
            self.assertEqual(path.read_bytes(), original)
            self.assertIn("refusing to overwrite", str(caught.exception))
            self.assertIn("append-only", str(caught.exception))

    def test_the_refusal_names_the_record_it_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "20261201-120000-cafebabe.md"
            path.write_bytes(b"old\n")
            with self.assertRaises(self.klt_env.ToolingError) as caught:
                self.klt_env.write_record_text(str(path), ["new"])
            self.assertIn(str(path), str(caught.exception))

    def test_a_missing_parent_directory_is_created(self) -> None:
        """`run_power.py` used to `os.makedirs(RECORDS_DIR)` itself before
        its own duplicate exists-check; with the exclusive open here, that
        block is gone and this is what stands behind it."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "records" / "rec.md"
            returned = self.klt_env.write_record_text(str(path), ["# Record"])
            self.assertEqual(returned, str(path))
            self.assertEqual(path.read_bytes(), b"# Record")


class ToolchainSectionTests(unittest.TestCase):
    """`toolchain_section` is the one `## Toolchain` table (#1186).

    Was four verbatim copies in `run_drc.py`, `run_erc.py`, `run_lvs.py`
    and `run_power.py`, over the dict `toolchain_record` /
    `pinned_toolchain_record` already build (#1129). The bytes are pinned
    here as the literal list the runners used to carry, so delegation can
    be checked to be byte-identical rather than assumed.
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.klt_env = load_klt_env()

    def test_the_table_is_the_literal_the_runners_used_to_carry(self) -> None:
        self.assertEqual(
            self.klt_env.toolchain_section({"klt_version": "0.6.0", "repo_git_sha": "abc"}),
            [
                "",
                "## Toolchain",
                "",
                "| Component | Value |",
                "|---|---|",
                "| `klt_version` | `0.6.0` |",
                "| `repo_git_sha` | `abc` |",
            ],
        )

    def test_rows_follow_dict_order_and_backtick_key_and_value(self) -> None:
        """`toolchain_record`'s key order is a pinned schema (#999/#1129);
        the table must not re-sort it, and must quote both cells -- a
        value with a pipe in it would otherwise break the table."""
        section = self.klt_env.toolchain_section(
            {"zeta": 1, "alpha": ["drc", "lvs"], "path": "/bin/|klt"}
        )
        self.assertEqual(
            section[5:],
            [
                "| `zeta` | `1` |",
                "| `alpha` | `['drc', 'lvs']` |",
                "| `path` | `/bin/|klt` |",
            ],
        )

    def test_an_empty_dict_is_a_header_only_table(self) -> None:
        self.assertEqual(
            self.klt_env.toolchain_section({}),
            ["", "## Toolchain", "", "| Component | Value |", "|---|---|"],
        )

    def test_the_section_joins_into_record_bytes(self) -> None:
        """The lines are joined by `write_record_text`'s single newline, so
        the blank line before the heading is the record's own separator."""
        self.assertEqual(
            "\n".join(self.klt_env.toolchain_section({"a": 1})),
            "\n## Toolchain\n\n| Component | Value |\n|---|---|\n| `a` | `1` |",
        )


class CaseFailuresSectionTests(unittest.TestCase):
    """`case_failures_section` is the one `## Failures` block over a
    `write_case_reports`-shaped results list (#1186).

    Was three verbatim copies in `run_drc.py`, `run_erc.py` and
    `run_power.py`. `run_lvs.py`'s block merges three sources and does not
    backtick the names, so it is deliberately not this helper's client.
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.klt_env = load_klt_env()

    def test_each_failure_becomes_a_backticked_bullet(self) -> None:
        results = [
            {"name": "clean", "failures": []},
            {"name": "probe", "failures": ["rule_counts mismatch: x", "status mismatch: y"]},
            {"name": "other", "failures": ["one"]},
        ]
        self.assertEqual(
            self.klt_env.case_failures_section(results),
            [
                "",
                "## Failures",
                "",
                "- `probe`: rule_counts mismatch: x",
                "- `probe`: status mismatch: y",
                "- `other`: one",
            ],
        )

    def test_no_failures_is_no_lines_at_all(self) -> None:
        """The runners did `lines += [...]` only under `if failed:`; the
        helper returns `[]` so an unguarded `lines +=` is a no-op and a
        passing record carries no empty heading."""
        self.assertEqual(
            self.klt_env.case_failures_section(
                [{"name": "a", "failures": []}, {"name": "b", "failures": []}]
            ),
            [],
        )
        self.assertEqual(self.klt_env.case_failures_section([]), [])

    def test_results_are_not_mutated(self) -> None:
        results = [{"name": "probe", "failures": ["x"]}]
        before = json.dumps(results)
        self.klt_env.case_failures_section(results)
        self.assertEqual(json.dumps(results), before)


class TimestampLineTests(unittest.TestCase):
    """`timestamp_line` is the one `- **Timestamp** —` line (#1186).

    Was five verbatim `time.strftime('%Y-%m-%dT%H:%M:%S%z')` copies, each
    the only reason its runner imported `time`. It is kept separate from
    `author_line(issue)` so `write_record()` still calls the latter
    directly, which `RunnerWiringTests` below asserts.
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.klt_env = load_klt_env()

    def test_the_line_is_the_literal_the_runners_used_to_carry(self) -> None:
        with mock.patch.object(
            self.klt_env.time, "strftime", return_value="2026-12-01T12:00:00+0000"
        ) as strftime:
            self.assertEqual(
                self.klt_env.timestamp_line(),
                f"{TIMESTAMP_PREFIX}2026-12-01T12:00:00+0000",
            )
        strftime.assert_called_once_with("%Y-%m-%dT%H:%M:%S%z")

    def test_the_real_clock_yields_the_iso_ish_format(self) -> None:
        """Unmocked: four-digit year, `T` separator, no colon in the zone
        -- the format the committed records already carry."""
        line = self.klt_env.timestamp_line()
        self.assertTrue(line.startswith(TIMESTAMP_PREFIX), line)
        self.assertRegex(
            line[len(TIMESTAMP_PREFIX):],
            r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{4}$",
        )


class ReportRunnerParserTests(unittest.TestCase):
    """`run_erc.py` and `run_power.py` share one CLI."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.klt_env = load_klt_env()

    def test_the_shared_parser_offers_exactly_the_erc_power_flag_set(self) -> None:
        parser = self.klt_env.report_runner_parser("a flow")
        flags = {
            option
            for action in parser._actions
            for option in action.option_strings
        }
        self.assertEqual(
            flags,
            {"-h", "--help", "--check", "--verify", "--record", "--klt", "--issue"},
        )

    def test_the_runner_description_is_preserved(self) -> None:
        """One parser for two flows still has to say which flow `--help` is
        describing."""
        self.assertEqual(
            self.klt_env.report_runner_parser("run klt erc over X").description,
            "run klt erc over X",
        )

    def test_issue_parses_into_the_value_author_line_stamps(self) -> None:
        args = self.klt_env.report_runner_parser("a flow").parse_args(
            ["--issue", "#795"]
        )
        self.assertEqual(args.issue, "#795")
        self.assertEqual(
            self.klt_env.author_line(args.issue), f"{AUTHOR_PREFIX} (issue #795)"
        )

    def test_issue_defaults_to_none(self) -> None:
        args = self.klt_env.report_runner_parser("a flow").parse_args([])
        self.assertIsNone(args.issue)

    def test_the_issue_help_names_no_particular_issue(self) -> None:
        """The two forked copies of this block differed on exactly one line:
        the example issue number. A real issue number in shared help is a
        claim about one flow made in a place both flows read."""
        parser = self.klt_env.report_runner_parser("a flow")
        help_text = next(
            action.help
            for action in parser._actions
            if "--issue" in action.option_strings
        )
        for stale in ("#330", "#340", "#346", "#15", "#51"):
            self.assertNotIn(stale, help_text)


class RunnerWiringTests(unittest.TestCase):
    """All five runners route their Author line through the one helper.

    These are source-level assertions on purpose. The failure mode #795
    fixes is not a wrong value at runtime -- each fork worked -- it is a
    *fifth fork*: someone adding a runner, or editing one, by copying the
    two lines next door instead of calling the helper. That is visible in
    the source and nowhere else, because a hard-coded record is perfectly
    self-consistent once written.
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.sources = {
            name: path.read_text(encoding="utf-8")
            for name, path in RUNNERS.items()
        }
        cls.trees = {
            name: ast.parse(src, filename=str(RUNNERS[name]))
            for name, src in cls.sources.items()
        }

    @staticmethod
    def _function(tree: ast.Module, name: str) -> ast.FunctionDef:
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == name:
                return node
        raise AssertionError(f"no {name}() found")

    def test_no_runner_hard_codes_an_issue_into_its_author_line(self) -> None:
        for name, src in self.sources.items():
            with self.subTest(runner=name):
                self.assertNotIn(
                    f"{AUTHOR_PREFIX} (issue",
                    src,
                    f"{RUNNERS[name].relative_to(REPO)} hard-codes an issue number "
                    "into its Author line. That is the #795 defect: the "
                    "record must name the issue the run was minted FOR, via "
                    "klt_env.author_line(issue) and the --issue flag.",
                )

    def test_every_runner_imports_author_line_from_klt_env(self) -> None:
        for name, tree in self.trees.items():
            with self.subTest(runner=name):
                imported = {
                    alias.name
                    for node in ast.walk(tree)
                    if isinstance(node, ast.ImportFrom) and node.module == "klt_env"
                    for alias in node.names
                }
                self.assertIn("author_line", imported)
                self.assertIn("write_record_text", imported)

    def test_write_record_takes_an_issue_and_hands_it_to_author_line(self) -> None:
        for name, tree in self.trees.items():
            with self.subTest(runner=name):
                func = self._function(tree, "write_record")
                params = [a.arg for a in func.args.args] + [
                    a.arg for a in func.args.kwonlyargs
                ]
                self.assertIn("issue", params)

                calls = [
                    node
                    for node in ast.walk(func)
                    if isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id == "author_line"
                ]
                self.assertEqual(
                    len(calls), 1, "exactly one Author line per record"
                )
                self.assertEqual(
                    [a.id for a in calls[0].args if isinstance(a, ast.Name)],
                    ["issue"],
                    "author_line() must be handed write_record()'s own "
                    "issue parameter, not a literal",
                )

    def test_write_record_delegates_its_write_to_write_record_text(self) -> None:
        for name, tree in self.trees.items():
            with self.subTest(runner=name):
                func = self._function(tree, "write_record")
                called = {
                    node.func.id
                    for node in ast.walk(func)
                    if isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                }
                self.assertIn("write_record_text", called)

    def _imported_from_klt_env(self, tree: ast.Module) -> set[str]:
        return {
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module == "klt_env"
            for alias in node.names
        }

    def _calls_in_write_record(self, tree: ast.Module) -> set[str]:
        func = self._function(tree, "write_record")
        return {
            node.func.id
            for node in ast.walk(func)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        }

    def test_signoff_runners_delegate_the_toolchain_table_to_klt_env(self) -> None:
        """Four verbatim copies of the `## Toolchain` table was the
        #1186 bloat; the heading and the column header must now exist in
        exactly one place per record, `klt_env.toolchain_section`."""
        for name in SIGNOFF_RUNNERS:
            with self.subTest(runner=name):
                tree = self.trees[name]
                self.assertIn("toolchain_section", self._imported_from_klt_env(tree))
                self.assertIn("toolchain_section", self._calls_in_write_record(tree))
                # The two-column separator row is deliberately NOT asserted
                # absent: it is a substring of every wider table's.
                for literal in ("## Toolchain", "| Component | Value |"):
                    self.assertNotIn(
                        literal,
                        self.sources[name],
                        f"{RUNNERS[name].relative_to(REPO)} open-codes the "
                        f"{literal!r} toolchain table row; call "
                        "klt_env.toolchain_section(toolchain) instead (#1186).",
                    )

    def test_drc_erc_power_delegate_the_failures_block_to_klt_env(self) -> None:
        for name in CASE_FAILURES_RUNNERS:
            with self.subTest(runner=name):
                tree = self.trees[name]
                self.assertIn("case_failures_section", self._imported_from_klt_env(tree))
                self.assertIn("case_failures_section", self._calls_in_write_record(tree))
                self.assertNotIn(
                    "## Failures",
                    self.sources[name],
                    f"{RUNNERS[name].relative_to(REPO)} open-codes the "
                    "`## Failures` block; call "
                    "klt_env.case_failures_section(results) instead (#1186).",
                )

    def test_lvs_keeps_its_own_failures_block_by_design(self) -> None:
        """`run_lvs.py` merges `extract_failures`, `block_results` and
        `lvs_results` and writes plain `- name: failure` bullets with no
        backticks -- a different format from the three `case_failures`
        runners. Pinning that it is *not* wired to `case_failures_section`
        keeps a well-meaning edit from reformatting committed-record
        shape."""
        tree = self.trees["lvs"]
        self.assertNotIn("case_failures_section", self._imported_from_klt_env(tree))
        self.assertIn("## Failures", self.sources["lvs"])

    def test_every_runner_delegates_the_timestamp_line_and_drops_import_time(
        self,
    ) -> None:
        """Each of the five runners imported `time` solely for the one
        `strftime` line (#1186). Both the literal heading and the import
        are asserted absent so a sixth fork cannot come back with either."""
        for name, tree in self.trees.items():
            with self.subTest(runner=name):
                self.assertIn("timestamp_line", self._imported_from_klt_env(tree))
                self.assertIn("timestamp_line", self._calls_in_write_record(tree))
                self.assertNotIn("Timestamp**", self.sources[name])
                self.assertNotIn("strftime", self.sources[name])
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            self.assertNotEqual(
                                alias.name, "time",
                                f"{RUNNERS[name].relative_to(REPO)} still imports "
                                "time; the Timestamp line is klt_env.timestamp_line()",
                            )
                    if isinstance(node, ast.ImportFrom) and node.module == "time":
                        self.fail(f"{RUNNERS[name].relative_to(REPO)} imports from time")

    def test_power_no_longer_carries_its_own_record_exists_check(self) -> None:
        """`run_power.write_record` re-checked `os.path.exists(record_path)`
        after `reserve_record_slot` already had -- a check-then-write window
        `write_record_text`'s exclusive open now closes (#1186). The guard
        must live in exactly one place, and it is `klt_env`."""
        src = self.sources["power"]
        self.assertNotIn("os.path.exists(record_path)", src)
        self.assertNotIn("already exists -- refusing to overwrite", src)
        for name in RUNNERS:
            with self.subTest(runner=name):
                self.assertNotIn(
                    "already exists -- refusing to overwrite",
                    self.sources[name],
                    f"{RUNNERS[name].relative_to(REPO)} carries its own "
                    "append-only refusal; that is klt_env's job.",
                )

    def test_main_feeds_write_record_from_the_issue_flag(self) -> None:
        for name, tree in self.trees.items():
            with self.subTest(runner=name):
                func = self._function(tree, "main")
                wired = False
                for node in ast.walk(func):
                    if not (
                        isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Name)
                        and node.func.id == "write_record"
                    ):
                        continue
                    for arg in list(node.args) + [
                        kw.value for kw in node.keywords
                    ]:
                        if (
                            isinstance(arg, ast.Attribute)
                            and arg.attr == "issue"
                            and isinstance(arg.value, ast.Name)
                            and arg.value.id == "args"
                        ):
                            wired = True
                self.assertTrue(
                    wired,
                    f"{RUNNERS[name].relative_to(REPO)}'s main() must pass "
                    "args.issue into write_record(); otherwise --issue is "
                    "accepted and silently dropped.",
                )

    def test_every_runner_advertises_issue_on_its_cli(self) -> None:
        """Behavioural, not source-level: `--help` exits before any `klt`
        call, so this is the one end-to-end CLI check that runs without a
        layout toolchain installed."""
        for name, path in RUNNERS.items():
            with self.subTest(runner=name):
                proc = subprocess.run(
                    [sys.executable, str(path), "--help"],
                    capture_output=True,
                    text=True,
                    cwd=str(REPO),
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertIn("--issue", proc.stdout)


class DrcRecordTextTests(unittest.TestCase):
    """End-to-end on the cheapest of the four: `run_drc.py`'s own
    `write_record()` really does stamp what `--issue` was given.

    `run_drc.py` is one of the two runners that carried the bug, and its
    `write_record()` needs no `klt` and no real geometry -- only a manifest
    and a results list -- so the whole record text can be minted into a
    temp directory from synthetic input. `REPORTS_DIR`/`RECORDS_DIR` are
    redirected there: the committed `layout/drc/records/` tree is
    append-only evidence and this suite must never add to it.
    """

    MANIFEST = {"deck": "gf180mcu.drc"}
    TOOLCHAIN = {"klt_version": "0.0.0-test"}
    RESULTS = [
        {
            "name": "probe",
            "cell": {
                "role": "positive control",
                "expect": {},
                "gds": "probe.gds",
                "sha256": "0" * 64,
            },
            "report": {"rule_counts": {}},
            "text": "probe text\n",
            "exit_code": 0,
            "sha256": "0" * 64,
            "failures": [],
        }
    ]

    def _mint(self, issue: "str | None", results: list | None = None) -> str:
        if str(LAYOUT) not in sys.path:
            sys.path.insert(0, str(LAYOUT))
        run_drc = load_module("run_drc", RUNNERS["drc"])
        with tempfile.TemporaryDirectory() as tmp:
            run_drc.REPORTS_DIR = str(Path(tmp) / "reports")
            run_drc.RECORDS_DIR = str(Path(tmp) / "records")
            Path(run_drc.REPORTS_DIR).mkdir()
            path = run_drc.write_record(
                "19700101-000000-testsha",
                self.MANIFEST,
                self.RESULTS if results is None else results,
                self.TOOLCHAIN,
                not any(r["failures"] for r in (self.RESULTS if results is None else results)),
                issue,
            )
            return Path(path).read_text(encoding="utf-8")

    def test_the_issue_reaches_the_minted_record(self) -> None:
        self.assertIn(f"{AUTHOR_PREFIX} (issue #795)", self._mint("#795"))

    def test_an_unstamped_run_mints_no_issue_claim(self) -> None:
        text = self._mint(None)
        self.assertIn(AUTHOR_PREFIX, text)
        self.assertNotIn("(issue", text)

    def test_the_old_hard_coded_issue_is_gone(self) -> None:
        """`run_drc.py` stamped `#15` into every record it ever minted; the
        regression this guards is that number coming back."""
        self.assertNotIn("issue #15", self._mint("#795"))

    def test_the_minted_record_carries_the_shared_toolchain_table_and_timestamp(
        self,
    ) -> None:
        """End-to-end delegation (#1186): the table and the closing lines
        reach the record through `klt_env.toolchain_section` /
        `klt_env.timestamp_line`, byte for byte what the runner used to
        open-code. The clock is frozen so the Timestamp line is
        deterministic too."""
        frozen = "2026-12-01T12:00:00+0000"
        with mock.patch.object(time, "strftime", return_value=frozen):
            text = self._mint("#795")
        lines = text.split("\n")
        heading = lines.index("## Toolchain")
        self.assertEqual(
            lines[heading - 1 : heading + 5],
            [
                "",
                "## Toolchain",
                "",
                "| Component | Value |",
                "|---|---|",
                "| `klt_version` | `0.0.0-test` |",
            ],
        )
        self.assertEqual(
            lines[-3:],
            [
                f"{TIMESTAMP_PREFIX}{frozen}",
                f"{AUTHOR_PREFIX} (issue #795)",
                "",
            ],
        )

    def test_a_passing_record_has_no_failures_heading(self) -> None:
        self.assertNotIn("## Failures", self._mint(None))

    def test_a_failing_cell_yields_the_shared_failures_block(self) -> None:
        results = json.loads(json.dumps(self.RESULTS))
        results[0]["failures"] = [
            "rule_counts mismatch: expected {}, got {'a.b': 1}",
            "status mismatch: expected 'clean', got 'violations'",
        ]
        text = self._mint("#795", results)
        lines = text.split("\n")
        heading = lines.index("## Failures")
        self.assertEqual(
            lines[heading - 1 : heading + 5],
            [
                "",
                "## Failures",
                "",
                "- `probe`: rule_counts mismatch: expected {}, got {'a.b': 1}",
                "- `probe`: status mismatch: expected 'clean', got 'violations'",
                "",
            ],
        )
        self.assertIn("FAIL (at least one cell's report did not match", text)


if __name__ == "__main__":
    unittest.main()
