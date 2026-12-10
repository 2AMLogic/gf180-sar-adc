"""Shared import helpers for the tests in this directory.

The scripts under test live outside any package (``design/``, ``sim/``,
``layout/``), so each test loads them by file path.  The module is registered
in ``sys.modules`` before it executes, which dataclasses and ``pickle`` inside
the loaded script require.

Importing this module has no side effects on ``sys.modules``: the KLayout
fallback below runs only when a test calls it.
"""

import importlib.util
import sys
import types
from pathlib import Path


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def stub_klayout() -> None:
    """Make ``import klayout.db`` resolve to an empty placeholder when the
    wheel is absent, so a generator's module-scope ``import klayout.db as
    kdb`` goes through on a machine -- or a CI runner -- with no ``klayout``
    package. The real package is preferred whenever it *is* installed, so
    this never shadows a working install.

    Call it right before ``load_module`` loads a generator that needs it, and
    only for generators that never touch the geometry API: the placeholder
    is process-wide, so a test that *measures* geometry must probe for a
    real symbol (``kdb.Layout``) rather than trust a bare import, the way
    ``test_well_tap_audit.py`` does.
    """
    try:
        import klayout.db  # noqa: F401, PLC0415
    except ImportError:
        klayout = types.ModuleType("klayout")
        klayout.__path__ = []  # mark as a package so `klayout.db` resolves
        db = types.ModuleType("klayout.db")
        klayout.db = db
        sys.modules.setdefault("klayout", klayout)
        sys.modules.setdefault("klayout.db", db)
