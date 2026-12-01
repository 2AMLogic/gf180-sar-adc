#!/usr/bin/env python3
"""Bash 3.2 portability guard for the installed Loom scripts: no bash-4+ case
modifier in executed code under ``.loom/scripts/`` (issue #1116).

``${var,,}`` / ``${var^^}`` (lower- / upper-case everything) and the
single-letter ``${var,}`` / ``${var^}`` are bash 4.0+ expansions -- in every
form: the plain one, the pattern-selecting ``${var^^[aeiou]}`` /
``${var,,[a-z]}``, and the indirect ``${!ref,,}`` (issue #1164). Under stock
macOS ``/bin/bash`` 3.2 -- which ``#!/usr/bin/env bash`` resolves to there, and
which Loom's ``defaults/scripts/`` explicitly target (``_lower`` in
``sync-labels.sh``, the ``#14222`` guard in ``test-resync-installed-stamp.sh``)
-- each is a ``bad substitution`` that aborts the script at that line. That
guard covers ONE file; three live uses still shipped in Loom v0.20.59 (twice in
``sync-labels.sh`` ``gh_label_write``, once in the send-back login compare of
``verdict-staleness-guard.sh``). This repo carries pinned, tr-based rewrites of
those sites (``.loom/resync-ignore``); this check keeps the whole tree clean,
so neither a later edit to a pinned file nor a resync that brings a new
``defaults/scripts/`` file reintroduces one unnoticed.

The scan mirrors the ``#14222`` guard's scope and comment/escape rules, but
its matcher is wider (#1164): that guard anchors on the modifier-then-``}``
and so misses the pattern-selecting and indirect forms above.

* scope: every ``*.sh`` under ``.loom/scripts/``, recursively;
* a comment line (first non-blank character ``#``) is skipped, so prose that
  names the hazard is not a hit;
* an escaped dollar is literal text, never an expansion, so ``\\${x,,}`` is not
  a hit either (that guard's own PASS message carries the spelling; a
  comment-line strip alone would flag it);
* everything else fails closed: an inline ``code # ${x,,}`` comment, a
  single-quoted ``'${x,,}'`` and a quoted-heredoc body are all hits. Telling
  those apart needs a shell lexer; a false positive costs one reword, a false
  negative costs a script that dies on macOS.

Exit 0 clean, 1 on any hit, 2 when the tree cannot be scanned (missing
directory, no ``*.sh`` found, unreadable file) -- never a vacuous pass.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_ERROR = 2

SCRIPTS = Path(".loom") / "scripts"

# `${`, an optional `!` (indirect: `${!ref,,}`), `name`, an optional
# `[subscript]`, then the case modifier and anything up to the closing `}` --
# `${var,,[a-z]}` and `${var^^[aeiou]}` select by pattern. A `,` / `^` at the
# modifier position is never a valid bash 3.2 operator, so a hit is a bash-4
# case modifier or already-invalid syntax -- with one exception (#1168): the
# subscript group stops at the first `]`, so a nested array subscript whose
# arithmetic comma or bitwise-XOR operator reaches that position
# (`${foo[bar[1],2]}`, `${foo[bar[1]^2]}`, both valid bash -- the subscript is
# the arithmetic expression `bar[1],2` / `bar[1]^2`) is a hit too. The doubled
# forms (`bar[1],,2`, `bar[1]^^2`) are already-invalid syntax. These fail
# closed, per the module docstring: accepted false positives, not evidence the
# tail adds none, so any further widening re-runs the negative controls. The backslash run before `$` is
# captured so an escaped `\$` (odd run) can be told from a real expansion after
# an escaped backslash (even run).
CASE_MODIFIER = re.compile(
    r"(\\*)\$\{!?[A-Za-z_][A-Za-z0-9_]*(?:\[[^\]]*\])?(,,|\^\^|,|\^)[^}]*\}")

MODIFIERS = ("${var,,}/${var^^} case modifier, plain, pattern-selecting or "
             "indirect (bash 4.0+; a bad substitution on bash 3.2)")


class ScanError(Exception):
    """The tree could not be scanned: exit 2, never a pass."""


def find_hits(text: str, rel: str) -> list[str]:
    """One ``rel:line: <expansion>`` entry per bash-4+ case modifier in `text`."""
    hits = []
    for lineno, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("#"):
            continue
        for m in CASE_MODIFIER.finditer(line):
            if len(m.group(1)) % 2 == 1:
                continue  # `\$` is a literal dollar sign
            hits.append(f"{rel}:{lineno}: {m.group(0)[len(m.group(1)):]}")
    return hits


def scan(repo: Path) -> tuple[list[str], int]:
    """Sweep every ``*.sh`` under ``repo/.loom/scripts``; return (hits, files)."""
    scripts = repo / SCRIPTS
    if not scripts.is_dir():
        raise ScanError(f"{scripts} is not a directory")
    files = sorted(p for p in scripts.rglob("*.sh") if p.is_file())
    if not files:
        raise ScanError(f"no *.sh under {scripts}")
    hits: list[str] = []
    for path in files:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            raise ScanError(f"{path}: {exc}") from exc
        hits += find_hits(text, path.relative_to(repo).as_posix())
    return hits, len(files)


def check(repo: Path) -> int:
    hits, scanned = scan(repo)
    if hits:
        print(f"FAIL: {len(hits)} bash-4+ case modifier(s) under {SCRIPTS}: "
              f"{MODIFIERS}. Lower-case with tr instead (sync-labels.sh _lower):",
              file=sys.stderr)
        for hit in hits:
            print(f"  {hit}", file=sys.stderr)
        return EXIT_FAILED
    print(f"OK: {scanned} *.sh under {SCRIPTS} use no {MODIFIERS} "
          "(comment lines and escaped \\$ skipped)")
    return EXIT_OK


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", default=str(Path(__file__).resolve().parents[1]),
                    help="repository root (default: the checkout this script lives in)")
    args = ap.parse_args(argv)
    repo = Path(args.repo)
    if not repo.is_dir():
        print(f"ERROR: {repo} is not a directory", file=sys.stderr)
        return EXIT_ERROR
    try:
        return check(repo)
    except ScanError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
