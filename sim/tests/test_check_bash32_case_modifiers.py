#!/usr/bin/env python3
"""Negative controls for scripts/check_bash32_case_modifiers.py (issue #1116),
plus black-box checks that the tr-based rewrites it protects still match
case-insensitively.

First half: throwaway trees, one hazard shape at a time, asserting the check's
verdict and exit codes. Second half: the real installed ``gh_label_write``
(``sync-labels.sh``) and ``verdict-staleness-guard.sh`` are driven with stub
``gh`` / ``sleep`` / ``loom-daemon`` and MIXED-CASE forge output, proving the
``${var,,}`` -> ``tr`` rewrite still matches what the bash-4 expansion did
(GitHub spells it ``HTTP 429`` and ``Retry-After``; two logins can differ only
in case). A guard that cannot go red is not a guard. Stdlib only; needs
``bash`` and ``jq`` on PATH, as the installed scripts themselves do.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "check_bash32_case_modifiers",
    ROOT / "scripts" / "check_bash32_case_modifiers.py")
chk = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(chk)

CHECK = ROOT / "scripts" / "check_bash32_case_modifiers.py"
LOOM_SCRIPTS = ROOT / ".loom" / "scripts"
SYNC_LABELS = LOOM_SCRIPTS / "sync-labels.sh"
VERDICT_GUARD = LOOM_SCRIPTS / "verdict-staleness-guard.sh"


def tree(root: Path, files: dict[str, str]) -> Path:
    """A throwaway repo whose .loom/scripts holds `files` (rel path -> text)."""
    for rel, body in files.items():
        path = root / ".loom" / "scripts" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(body), encoding="utf-8")
    return root


def extract_function(path: Path, name: str) -> str:
    """The text of the column-0 ``name() {`` ... ``}`` bash function in `path`."""
    m = re.search("(?ms)^" + re.escape(name) + r"\(\) \{\n.*?^\}\n",
                  path.read_text(encoding="utf-8"))
    if not m:
        raise AssertionError(f"{name}() not found in {path}")
    return m.group(0)


class SweepTests(unittest.TestCase):
    def hits(self, body: str) -> list[str]:
        with tempfile.TemporaryDirectory() as d:
            return chk.scan(tree(Path(d), {"a.sh": body}))[0]

    def test_installed_tree_is_clean(self):
        hits, scanned = chk.scan(ROOT)
        self.assertEqual([], hits)
        self.assertGreater(scanned, 0)

    def test_every_modifier_form_is_a_hit(self):
        for body in [
            'x="${Y,,}"\n',
            'x="${Y^^}"\n',
            'x="${Y^}"\n',
            'x="${Y,}"\n',
            'x="${A_1,,}"\n',
            'x="${ARR[0],,}"\n',
            'x="${ARR[${i}]^^}"\n',
            '[[ "${out,,}" =~ rate.limit ]]\n',
            r'echo \\${x,,}' + "\n",  # escaped backslash, then a real expansion
        ]:
            with self.subTest(body=body):
                hits = self.hits(body)
                self.assertEqual(1, len(hits), hits)
                self.assertRegex(hits[0], r"^\.loom/scripts/a\.sh:1: ")

    def test_pattern_selecting_and_indirect_forms_report_the_expansion(self):
        for body, expansion in [
            ('x="${Y^^[aeiou]}"\n', "${Y^^[aeiou]}"),
            ('x="${Y,,[a-z]}"\n', "${Y,,[a-z]}"),
            ('x="${!V,,}"\n', "${!V,,}"),
            ('x="${Y^[A-Z]}"\n', "${Y^[A-Z]}"),
            ('x="${!V,,[0-9]}"\n', "${!V,,[0-9]}"),
        ]:
            with self.subTest(body=body):
                self.assertEqual([f".loom/scripts/a.sh:1: {expansion}"],
                                 self.hits(body))

    def test_comment_lines_are_skipped(self):
        for body in [
            '# ${x,,} is bash 4.0+\n',
            '   # see ${x^^}\n',
            '\t# ${x^} ${x,}\n',
            '#!/usr/bin/env bash\n# ${x,,}\n',
            '# ${Y^^[aeiou]} ${Y,,[a-z]} ${!V,,} are bash 4.0+ too\n',
        ]:
            with self.subTest(body=body):
                self.assertEqual([], self.hits(body))

    def test_escaped_dollar_is_literal_text(self):
        # The #14222 guard's own PASS message (test-resync-installed-stamp.sh).
        self.assertEqual([], self.hits(r'pass "no \${var,,}/\${var^^} here"' + "\n"))
        self.assertEqual([], self.hits(r'echo \\\${x,,}' + "\n"))
        self.assertEqual([], self.hits(r'pass "no \${!V,,} or \${Y^^[aeiou]}"' + "\n"))

    def test_fails_closed_outside_comment_lines(self):
        for body in [
            'x=1 # ${x,,} inline comment\n',
            "echo '${x,,}' single-quoted\n",
            "cat <<'EOF'\n${x,,}\nEOF\n",
        ]:
            with self.subTest(body=body):
                self.assertEqual(1, len(self.hits(body)))

    def test_lookalikes_are_not_hits(self):
        for body in [
            'echo "${x/^/y}" "${x//,/}" "${#x}" "${x:-1}" "${x[1,2]}"\n',
            'echo "${x},}" "$x,}"\n',
            'echo "${!V}" "${!V[@]}" "${!V[*]}" "${!V[0]}"\n',
            'echo "${!prefix*}" "${!prefix@}"\n',
        ]:
            with self.subTest(body=body):
                self.assertEqual([], self.hits(body))

    def test_nested_subscript_comma_is_an_accepted_hit(self):
        # The one false positive the widened tail admits (#1168): the subscript
        # group stops at the first `]`, so in `${foo[bar[1],2]}` -- valid bash,
        # the subscript being the arithmetic expression `bar[1],2`, index 2 --
        # the comma operator lands at the modifier position. Failing closed
        # here is the docstring's stated trade; the flat `${x[1,2]}` above
        # stays clean, and a narrowing that drops this hit must update the
        # comment on CASE_MODIFIER.
        self.assertEqual([".loom/scripts/a.sh:1: ${foo[bar[1],2]}"],
                         self.hits('x="${foo[bar[1],2]}"\n'))

    def test_nested_subscript_xor_is_an_accepted_hit(self):
        # Sibling of the comma case (#1168): the arithmetic bitwise-XOR
        # operator reaches the modifier position the same way, in valid bash.
        self.assertEqual([".loom/scripts/a.sh:1: ${foo[bar[1]^2]}"],
                         self.hits('x="${foo[bar[1]^2]}"\n'))

    def test_scope_is_recursive_and_limited_to_sh(self):
        with tempfile.TemporaryDirectory() as d:
            hits, scanned = chk.scan(tree(Path(d), {
                "top.sh": 'x="${a,,}"\n',
                "lib/deep/nested.sh": 'x="${b^^}"\n',
                "notes.txt": 'x="${c,,}"\n',
                "tool.bash": 'x="${d,,}"\n',
            }))
        self.assertEqual(2, scanned)
        self.assertEqual([
            ".loom/scripts/lib/deep/nested.sh:1: ${b^^}",
            ".loom/scripts/top.sh:1: ${a,,}",
        ], hits)


class CliTests(unittest.TestCase):
    def run_check(self, *argv: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(CHECK), *argv],
                              capture_output=True, text=True, check=False)

    def test_clean_tree_exits_0_and_counts_files(self):
        with tempfile.TemporaryDirectory() as d:
            tree(Path(d), {"a.sh": "x=1\n", "lib/b.sh": "# ${x,,}\n"})
            r = self.run_check("--repo", d)
        self.assertEqual(0, r.returncode, r.stderr)
        self.assertIn("OK: 2 *.sh under .loom/scripts", r.stdout)

    def test_hit_exits_1_and_names_the_line(self):
        with tempfile.TemporaryDirectory() as d:
            tree(Path(d), {"lib/x.sh": 'x=1\ny="${OUT,,}"\n'})
            r = self.run_check("--repo", d)
        self.assertEqual(1, r.returncode, r.stdout)
        self.assertIn("FAIL: 1 bash-4+ case modifier", r.stderr)
        self.assertIn(".loom/scripts/lib/x.sh:2: ${OUT,,}", r.stderr)

    def test_each_pattern_selecting_or_indirect_form_alone_exits_1(self):
        for body, expansion in [
            ('x="${Y^^[aeiou]}"\n', "${Y^^[aeiou]}"),
            ('x="${Y,,[a-z]}"\n', "${Y,,[a-z]}"),
            ('x="${!V,,}"\n', "${!V,,}"),
        ]:
            with self.subTest(body=body):
                with tempfile.TemporaryDirectory() as d:
                    tree(Path(d), {"a.sh": "x=1\n" + body})
                    r = self.run_check("--repo", d)
                self.assertEqual(1, r.returncode, r.stdout)
                self.assertIn("FAIL: 1 bash-4+ case modifier", r.stderr)
                self.assertIn(f".loom/scripts/a.sh:2: {expansion}", r.stderr)

    def test_default_repo_is_this_checkout_and_is_clean(self):
        r = self.run_check()
        self.assertEqual(0, r.returncode, r.stderr)

    def test_unscannable_tree_exits_2_never_a_vacuous_pass(self):
        with tempfile.TemporaryDirectory() as d:
            r = self.run_check("--repo", d)  # no .loom/scripts at all
            self.assertEqual(2, r.returncode, r.stdout + r.stderr)
            self.assertEqual("", r.stdout)
            (Path(d) / ".loom" / "scripts").mkdir(parents=True)
            r = self.run_check("--repo", d)  # the directory, but no *.sh
            self.assertEqual(2, r.returncode, r.stdout + r.stderr)
        r = self.run_check("--repo", "/nonexistent-1116")
        self.assertEqual(2, r.returncode)


GH_LABEL_WRITE_HARNESS = r"""#!/usr/bin/env bash
# Sources the real _lower + gh_label_write ($1) from the installed
# sync-labels.sh and calls gh_label_write against a stub `gh` that fails with
# $PROBE_MSG for its first $PROBE_LIMIT calls. `sleep` is recorded, not run.
# The call count lives in $2, a file: gh_label_write runs `gh` inside a command
# substitution, so a shell variable incremented in the stub is lost per call.
set -uo pipefail
source "$1"
CALLS_FILE="$2"
: > "$CALLS_FILE"
gh() {
  echo x >> "$CALLS_FILE"
  if [[ "$(wc -l < "$CALLS_FILE")" -le "${PROBE_LIMIT:?}" ]]; then
    printf '%s\n' "${PROBE_MSG:?}" >&2
    return 1
  fi
  return 0
}
sleep() { SLEEPS+=("$1"); }
warning() { :; }
GH_WRITE_OUT=""
SYNC_LABELS_RETRY_DELAY="${PROBE_RETRY_DELAY:-}"
gh_label_write create loom:probe
RC=$?
CALLS=$(( $(wc -l < "$CALLS_FILE") ))
SLEEPS_STR="$(IFS=,; printf '%s' "${SLEEPS[*]-}")"
printf 'rc=%s calls=%s sleeps=%s\n' "$RC" "$CALLS" "$SLEEPS_STR"
"""


@unittest.skipUnless(shutil.which("bash"), "bash not on PATH")
class GhLabelWriteTests(unittest.TestCase):
    """gh_label_write's two regexes must still match MIXED-CASE gh output."""

    def write(self, msg: str, limit: int, retry_delay: str | None = None) -> str:
        fns = (extract_function(SYNC_LABELS, "_lower")
               + extract_function(SYNC_LABELS, "gh_label_write"))
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "fns.sh").write_text(fns, encoding="utf-8")
            (d / "harness.sh").write_text(GH_LABEL_WRITE_HARNESS, encoding="utf-8")
            env = {k: v for k, v in os.environ.items()
                   if not k.startswith(("SYNC_LABELS_", "PROBE_"))}
            env["PROBE_MSG"] = msg
            env["PROBE_LIMIT"] = str(limit)
            if retry_delay is not None:
                env["PROBE_RETRY_DELAY"] = retry_delay
            r = subprocess.run(["bash", str(d / "harness.sh"), str(d / "fns.sh"),
                                str(d / "calls")],
                               capture_output=True, text=True, env=env, check=False)
        self.assertEqual(0, r.returncode, r.stderr)
        self.assertEqual(1, len(r.stdout.splitlines()), r.stdout)
        return r.stdout.strip()

    def test_capitalized_http_429_is_retried_with_bounded_backoff(self):
        # Only the `http.429` alternative can match, and only once "HTTP" is
        # lower-cased; no Retry-After, so the 5s-doubling fallback applies.
        self.assertEqual("rc=1 calls=5 sleeps=5,10,20,40",
                         self.write("HTTP 429: Too Many Requests", 99))

    def test_capitalized_rate_limit_and_retry_after_are_matched(self):
        # `rate.limit` and the Retry-After capture, both on mixed-case text.
        self.assertEqual("rc=0 calls=2 sleeps=3",
                         self.write("Rate Limit Exceeded. Retry-After: 3", 1))

    def test_non_rate_limit_error_is_not_retried(self):
        self.assertEqual("rc=1 calls=1 sleeps=",
                         self.write("HTTP 500: Internal Server Error", 99))

    def test_lowercase_output_with_pinned_delay_unchanged(self):
        # The shape test-sync-labels-write-failures.sh drives upstream.
        self.assertEqual("rc=0 calls=2 sleeps=0",
                         self.write("rate limit", 1, retry_delay="0"))


GH_STUB = r"""#!/usr/bin/env bash
# The verbs the report-only verdict path uses; answers come from
# $STUB_DIR/<kind>-<pr>.json and $STUB_DIR/perm-<login>. Anything else fails.
STUB="${STUB_DIR:?}"
case "$1" in
  pr)
    case "$2" in
      view) cat "$STUB/pr-$3.json" ;;
      *) echo "stub gh: unexpected pr args: $*" >&2; exit 3 ;;
    esac ;;
  api)
    case "$2" in
      repos/*/issues/*/comments)
        num="${2#repos/*/issues/}"; cat "$STUB/comments-${num%/comments}.json" ;;
      repos/*/issues/*/timeline)
        num="${2#repos/*/issues/}"; cat "$STUB/timeline-${num%/timeline}.json" ;;
      repos/*/collaborators/*/permission)
        login="${2#repos/*/collaborators/}"; login="${login%/permission}"
        if [[ -f "$STUB/perm-$login" ]]; then cat "$STUB/perm-$login"; else echo none; fi ;;
      *) echo "stub gh: unexpected api args: $*" >&2; exit 3 ;;
    esac ;;
  *) echo "stub gh: unexpected args: $*" >&2; exit 3 ;;
esac
"""

DAEMON_STUB = r"""#!/usr/bin/env bash
# The two READ verbs the report-only path uses. trusted-comments mirrors the
# real predicate (insider association, or the fleet App family). Anything else
# is a hard error, so an unexpected write can never pass silently.
case "$1 $2" in
  "forge trusted-comments")
    exec jq -c '[.[] | select(
      ((.author_association // "") | ascii_upcase | IN("OWNER","MEMBER","COLLABORATOR"))
      or ((.user.login // "") | test("^loom-fleet-dispatch(-[0-9]+)?\\[bot\\]$")))]' ;;
  "forge verdict-equivalent") echo "VERDICT_EQUIVALENT=0" ;;
  *) echo "stub loom-daemon: unexpected invocation: $*" >&2; exit 64 ;;
esac
"""

SHA_A = "1" * 40
SHA_B = "2" * 40
FLEET_BOT = "loom-fleet-dispatch[bot]"


@unittest.skipUnless(shutil.which("bash") and shutil.which("jq"),
                     "bash and jq not on PATH")
class VerdictGuardLoginCompareTests(unittest.TestCase):
    """The send-back login compare must stay case-insensitive (#13586).

    A marker by the fleet bot names SHA_A, the head is SHA_B, and the
    changes-requested label was applied after the marker by `actor`. A trusted
    DIFFERENT login is a send-back (FRESH); the marker's own login is not, and
    the exact-head result stands (STALE).
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.stub = self.tmp / "bin"
        self.stub.mkdir()
        for name, body in (("gh", GH_STUB), ("loom-daemon", DAEMON_STUB)):
            (self.stub / name).write_text(body, encoding="utf-8")
            (self.stub / name).chmod(0o755)

    def guard(self, actor: str, perm: str | None) -> subprocess.CompletedProcess:
        marker = ("Reviewed.\n\n<!-- loom:verdict-sha "
                  f"sha={SHA_A} verdict=changes-requested -->")
        fixtures = {
            "pr-7.json": {"headRefOid": SHA_B, "state": "OPEN",
                          "labels": [{"name": "loom:changes-requested"}]},
            "comments-7.json": [{"user": {"login": FLEET_BOT, "type": "Bot"},
                                 "author_association": "NONE",
                                 "created_at": "2026-11-01T10:00:00Z",
                                 "body": marker}],
            "timeline-7.json": [
                {"event": "committed", "sha": SHA_B},
                {"event": "labeled", "label": {"name": "loom:changes-requested"},
                 "actor": {"login": actor}, "created_at": "2026-11-02T10:00:00Z"}],
        }
        for name, doc in fixtures.items():
            (self.stub / name).write_text(json.dumps(doc), encoding="utf-8")
        if perm is not None:
            (self.stub / f"perm-{actor}").write_text(perm, encoding="utf-8")
        # A minimal env: a sweep-dispatched shell exports LOOM_DAEMON_BIN at the
        # real daemon, which would bypass the stub (upstream suite, #8900).
        env = {"PATH": f"{self.stub}{os.pathsep}{os.environ['PATH']}",
               "HOME": str(self.tmp), "STUB_DIR": str(self.stub)}
        return subprocess.run([str(VERDICT_GUARD), "7"], capture_output=True,
                              text=True, env=env, cwd=self.tmp, check=False)

    def decision(self, r: subprocess.CompletedProcess) -> str:
        m = re.search(r"^DECISION=(\S+)$", r.stdout, re.MULTILINE)
        self.assertIsNotNone(m, r.stdout + r.stderr)
        return f"{r.returncode}/{m.group(1)}"

    def test_marker_login_in_another_case_is_not_a_send_back(self):
        # The marker author's own login, differently cased, WITH write access:
        # only the case-insensitive compare recognises the verdict writer's own
        # label. A raw `!=` would read a send-back and answer FRESH.
        self.assertEqual("12/STALE",
                         self.decision(self.guard("Loom-Fleet-Dispatch[bot]", "write")))

    def test_different_login_with_write_access_is_a_send_back(self):
        # Control: the fixture does reach FRESH, so the STALE above is earned.
        self.assertEqual("0/FRESH", self.decision(self.guard("Operator1", "write")))

    def test_different_login_without_write_access_stays_stale(self):
        self.assertEqual("12/STALE", self.decision(self.guard("Operator1", None)))


if __name__ == "__main__":
    unittest.main()
