"""Local composite actions stay under protected review (#1360).

Champion holds any `.github/workflows/` change for a human merge, but its
built-in patterns do not reach `.github/actions/`. The nightly jobs run their
setup recipes from there, so `.loom/config.json` declares those paths in
`champion.extraCriticalPaths`. These tests fail if a local action that a
workflow calls, or the declaration itself, is left uncovered.
"""

import fnmatch
import json
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CONFIG_REL = ".loom/config.json"
LOCAL_USES = re.compile(r"""^\s*(?:-\s+)?uses:\s*['"]?\./([^\s'"#]+)""", re.M)


def _declared():
    config = json.loads((REPO / CONFIG_REL).read_text())
    return config["champion"]["extraCriticalPaths"]


def _protected(path):
    # Champion matches with bash `[[ $path == $glob ]]`, where `*` crosses `/`;
    # fnmatchcase does the same.
    if path.startswith(".github/workflows/"):
        return True
    return any(fnmatch.fnmatchcase(path, glob) for glob in _declared())


def _called_local_actions():
    sources = list((REPO / ".github" / "workflows").glob("*.y*ml"))
    sources += list((REPO / ".github" / "actions").rglob("action.y*ml"))
    return {
        target.rstrip("/")
        for source in sources
        for target in LOCAL_USES.findall(source.read_text())
    }


class ProtectedLocalActionTests(unittest.TestCase):
    def test_every_called_local_action_is_protected(self):
        actions = _called_local_actions()
        self.assertTrue(actions, "no local action calls found")
        for action in sorted(actions):
            target = REPO / action
            files = [target] if target.is_file() else list(target.rglob("*"))
            files = [f for f in files if f.is_file()]
            self.assertTrue(files, action)
            for file in files:
                rel = file.relative_to(REPO).as_posix()
                with self.subTest(file=rel):
                    self.assertTrue(_protected(rel), rel)

    def test_declaration_protects_itself(self):
        self.assertTrue(_protected(CONFIG_REL))


if __name__ == "__main__":
    unittest.main()
