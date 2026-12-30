"""Guards the local Repo Skills patches pinned in `.repo/resync-ignore`."""

import pathlib
import re
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]


def installed(verb):
    return [ROOT / f".claude/commands/repo/{verb}.md",
            ROOT / f".agents/skills/repo-{verb}/SKILL.md"]


def removal_block(path):
    blocks = re.findall(r"^```bash\n(.*?)^```", path.read_text(), re.M | re.S)
    found = [b for b in blocks if "git worktree remove <path>" in b]
    assert len(found) == 1, f"{path}: expected one worktree removal block"
    return found[0]


def run(*args, cwd):
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout


class PruningKeepsHandoffNote(unittest.TestCase):
    def test_note_survives_and_clean_worktree_is_removed(self):
        for doc in installed("branches"):
            with self.subTest(doc=str(doc)), tempfile.TemporaryDirectory() as tmp:
                repo = pathlib.Path(tmp) / "repo"
                repo.mkdir()
                run("git", "init", "-q", cwd=repo)
                (repo / ".gitignore").write_text("/.claude/handoff.md\n")
                run("git", "add", ".gitignore", cwd=repo)
                run("git", "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                    "-c", "commit.gpgsign=false", "commit", "-qm", "init", cwd=repo)
                pending, clean = pathlib.Path(tmp) / "pending", pathlib.Path(tmp) / "clean"
                for wt in (pending, clean):
                    run("git", "worktree", "add", "-q", "--detach", str(wt), cwd=repo)
                note = pending / ".claude/handoff.md"
                note.parent.mkdir()
                note.write_text("pending work\n")

                for wt in (pending, clean):
                    script = removal_block(doc).replace("<path>", str(wt))
                    run("bash", "-c", script, cwd=repo)

                self.assertEqual(note.read_text(), "pending work\n")
                self.assertFalse(clean.exists())


class CallersDeleteNoBranch(unittest.TestCase):
    STALE = (
        r"delete\s+the SAFE TO DELETE",
        r"legitimately uses `-D`",
        r"delete confirmed-safe",
        r"confirmed-safe\s+branches",
        r"\b[1-9]\d* (branches )?deleted",
    )

    def test_reset_all_and_help_report_deferral(self):
        for verb in ("reset", "all", "help"):
            for doc in installed(verb):
                with self.subTest(doc=str(doc)):
                    text = doc.read_text()
                    for pattern in self.STALE:
                        self.assertNotRegex(text, pattern)
                    self.assertIn("deferred", text)

    def test_patched_files_are_pinned(self):
        pins = (ROOT / ".repo/resync-ignore").read_text().splitlines()
        for verb in ("branches", "reset", "all", "help"):
            for doc in installed(verb):
                self.assertIn(doc.relative_to(ROOT).as_posix(), pins)


if __name__ == "__main__":
    unittest.main()
