#!/usr/bin/env python3
"""Issue #1217: `_loadmod.py` owns the ONE KLayout import fallback the layout
tests share, and importing it has no side effects.

    python3 -m unittest discover -s sim/tests -v

Why this file exists. Five test modules each carried the same nine-line
try/except block that lets a generator's module-scope `import klayout.db`
through on a runner with no `klayout` wheel. The block now lives once, as
`_loadmod.stub_klayout()`, and every test module that loads a script by path
imports `_loadmod` -- so the helper has to stay explicitly called: a
placeholder registered at import time would be process-wide, and a sibling
that *measures* geometry would mistake it for a working install (the failure
`test_well_tap_audit.py` documents from its first CI run).

Every check runs in a fresh interpreter so this suite's own `sys.modules` --
which, depending on discovery order, may already hold the placeholder a
sibling installed -- can neither mask a leak nor fake a real install. This
module asserts that

* importing `_loadmod` leaves `klayout` and `klayout.db` out of
  `sys.modules`;
* on a wheel-free interpreter `stub_klayout()` registers a placeholder
  package (``__path__ == []``) whose `.db` is the registered placeholder
  submodule, and `import klayout.db as kdb` then resolves to it;
* `stub_klayout()` never replaces what is already registered: a module the
  caller seeded, or the real package where one is installed;
* calling it again changes nothing.

Needs neither ngspice, the PDK nor KLayout: the wheel-free branch is forced
with a meta-path blocker, so every test but the real-package one runs the
same on a host that has the wheel and on the PDK-free CI runner.
"""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent

#: Every subprocess puts `sim/tests` on its path first, so `import _loadmod`
#: resolves the same file this suite imports -- whatever the runner's cwd.
_PREAMBLE = f"import sys\nsys.path.insert(0, {str(HERE)!r})\n"

#: A meta-path finder that refuses to find `klayout`, so `import
#: klayout.db` raises ImportError exactly as on a wheel-free runner -- even
#: on a host that has the wheel installed.
_BLOCKER = (
    "class _Block:\n"
    "    def find_spec(self, name, path=None, target=None):\n"
    "        if name == 'klayout' or name.startswith('klayout.'):\n"
    "            raise ModuleNotFoundError('blocked by test', name=name)\n"
    "        return None\n"
    "\n"
    "\n"
    "sys.meta_path.insert(0, _Block())\n"
)

#: Snapshots both modules after one `stub_klayout()` call, calls it twice
#: more, and fails if either registration changed.
_IDEMPOTENT = (
    "from _loadmod import stub_klayout\n"
    "stub_klayout()\n"
    "klayout, db = sys.modules['klayout'], sys.modules['klayout.db']\n"
    "stub_klayout()\n"
    "stub_klayout()\n"
    "assert sys.modules['klayout'] is klayout, 'klayout placeholder replaced'\n"
    "assert sys.modules['klayout.db'] is db, 'klayout.db placeholder replaced'\n"
)


def _run(code: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-c", _PREAMBLE + code],
        capture_output=True,
        text=True,
    )


class ImportLoadmodHasNoSideEffects(unittest.TestCase):
    def test_import_touches_no_klayout_module(self):
        result = _run(
            "import _loadmod\n"
            "leaked = [m for m in ('klayout', 'klayout.db') if m in sys.modules]\n"
            "sys.stderr.write(','.join(leaked))\n"
            "sys.exit(1 if leaked else 0)\n"
        )
        self.assertEqual(
            result.returncode,
            0,
            f"importing _loadmod registered: {result.stderr.strip()}",
        )

    def test_from_import_touches_no_klayout_module(self):
        result = _run(
            "from _loadmod import load_module, stub_klayout\n"
            "leaked = [m for m in ('klayout', 'klayout.db') if m in sys.modules]\n"
            "sys.stderr.write(','.join(leaked))\n"
            "sys.exit(1 if leaked else 0)\n"
        )
        self.assertEqual(
            result.returncode,
            0,
            f"importing from _loadmod registered: {result.stderr.strip()}",
        )


class StubKlayoutOnAWheelFreeInterpreter(unittest.TestCase):
    def test_registers_a_placeholder_package_and_submodule(self):
        result = _run(
            _BLOCKER
            + "from _loadmod import stub_klayout\n"
            "stub_klayout()\n"
            "klayout, db = sys.modules.get('klayout'), sys.modules.get('klayout.db')\n"
            "assert klayout is not None and db is not None, 'placeholders not registered'\n"
            "assert list(klayout.__path__) == [], 'placeholder package must have an empty __path__'\n"
            "assert klayout.db is db, 'klayout.db attribute is not the registered submodule'\n"
            "import klayout.db as kdb\n"
            "assert kdb is db, 'import klayout.db did not resolve to the placeholder'\n"
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_registers_nothing_before_it_is_called(self):
        result = _run(
            _BLOCKER
            + "from _loadmod import stub_klayout\n"
            "leaked = [m for m in ('klayout', 'klayout.db') if m in sys.modules]\n"
            "sys.stderr.write(','.join(leaked))\n"
            "sys.exit(1 if leaked else 0)\n"
        )
        self.assertEqual(
            result.returncode,
            0,
            f"the helper registered placeholders before being called: "
            f"{result.stderr.strip()}",
        )

    def test_is_idempotent(self):
        result = _run(_BLOCKER + _IDEMPOTENT)
        self.assertEqual(result.returncode, 0, result.stderr)


class StubKlayoutKeepsWhatIsRegistered(unittest.TestCase):
    def test_does_not_replace_a_module_the_caller_seeded(self):
        result = _run(
            "import types\n"
            "from _loadmod import stub_klayout\n"
            "seeded_pkg = types.ModuleType('klayout')\n"
            "seeded_db = types.ModuleType('klayout.db')\n"
            "sys.modules['klayout'], sys.modules['klayout.db'] = seeded_pkg, seeded_db\n"
            "stub_klayout()\n"
            "assert sys.modules['klayout'] is seeded_pkg, 'seeded klayout replaced'\n"
            "assert sys.modules['klayout.db'] is seeded_db, 'seeded klayout.db replaced'\n"
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_keeps_the_real_package_where_installed(self):
        result = _run(
            "try:\n"
            "    import klayout.db as kdb\n"
            "except ImportError:\n"
            "    print('NO_WHEEL')\n"
            "    sys.exit(0)\n"
            "if not hasattr(kdb, 'Layout'):\n"
            "    print('NO_WHEEL')\n"
            "    sys.exit(0)\n"
            "pkg = sys.modules['klayout']\n"
            "from _loadmod import stub_klayout\n"
            "stub_klayout()\n"
            "import klayout.db as kdb_after\n"
            "assert kdb_after is kdb, 'the real klayout.db was replaced'\n"
            "assert sys.modules['klayout'] is pkg, 'the real klayout package was replaced'\n"
            "assert hasattr(kdb_after, 'Layout'), 'the real klayout.db lost its Layout'\n"
        )
        if "NO_WHEEL" in result.stdout:
            self.skipTest(
                "the pip `klayout` package is not installed on this "
                "interpreter -- the seeded-module test covers the same "
                "branch. See docs/environment-setup.md."
            )
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
