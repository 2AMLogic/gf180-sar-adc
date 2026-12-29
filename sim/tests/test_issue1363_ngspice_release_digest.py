"""The ngspice release tarball is verified before CI builds it (#1363).

.github/actions/setup-ngspice builds ngspice from whatever SourceForge serves
and caches the binary for every later nightly job. Until this check, nothing
looked at those bytes. verify-release.sh is the action's verification path --
the action calls it once to resolve the digest into its cache key and once on
the downloaded tarball before `tar` -- and these tests run that same script
against a local tarball, a tampered digest table and an unrecorded version.
"""

import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ACTION = REPO / ".github" / "actions" / "setup-ngspice"
SCRIPT = ACTION / "verify-release.sh"
ACTION_YML = ACTION / "action.yml"

#: ngspice 46's release tarball, as recorded in SHA256SUMS. Sources and the
#: update procedure are in docs/environment-setup.md §1; pinning the value here
#: means an accidental edit to SHA256SUMS fails a test rather than a nightly.
NGSPICE_46_SHA256 = "a0d1699af1940b06649276dcd6ff5a566c8c0cad01b2f7b5e99dedbb4d64c19b"

requires_sha256sum = unittest.skipUnless(
    shutil.which("sha256sum"),
    "sha256sum is not on PATH (the action runs on ubuntu-latest)",
)


def _run(script, *args):
    proc = subprocess.run(
        ["bash", str(script), *args],
        capture_output=True,
        text=True,
        env={**os.environ, "NO_COLOR": "1"},
    )
    return proc.returncode, proc.stdout + proc.stderr


@requires_sha256sum
class VerifyReleaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        shutil.copy(SCRIPT, self.root / SCRIPT.name)
        self.sums = self.root / "SHA256SUMS"
        (self.root / "hello.txt").write_text("not ngspice\n")
        self.tarball = self.root / "ngspice.tar.gz"
        subprocess.run(
            ["tar", "-czf", str(self.tarball), "-C", str(self.root), "hello.txt"],
            check=True,
        )
        self.tarball_sha256 = hashlib.sha256(self.tarball.read_bytes()).hexdigest()
        self.assertNotEqual(self.tarball_sha256, NGSPICE_46_SHA256)

    def _record(self, digest, version=46):
        self.sums.write_text(f"{digest}  ngspice-{version}.tar.gz\n")

    def test_committed_digest_for_46_is_the_cross_checked_one(self):
        code, out = _run(SCRIPT, "46")
        self.assertEqual(code, 0, out)
        self.assertEqual(out.strip(), NGSPICE_46_SHA256)

    def test_matching_tarball_passes(self):
        self._record(self.tarball_sha256)
        code, out = _run(self.root / SCRIPT.name, "46", str(self.tarball))
        self.assertEqual(code, 0, out)
        self.assertIn("SHA-256 OK", out)

    def test_wrong_expected_digest_fails_naming_both(self):
        self._record("0" * 64)
        code, out = _run(self.root / SCRIPT.name, "46", str(self.tarball))
        self.assertNotEqual(code, 0)
        self.assertIn("SHA-256 mismatch", out)
        self.assertIn("recorded " + "0" * 64, out)
        self.assertIn("downloaded " + self.tarball_sha256, out)

    def test_version_without_a_digest_fails_naming_the_version(self):
        self._record(self.tarball_sha256)
        for args in (("47",), ("47", str(self.tarball))):
            with self.subTest(args=args):
                code, out = _run(self.root / SCRIPT.name, *args)
                self.assertNotEqual(code, 0, out)
                self.assertIn("no SHA-256 is recorded for the ngspice 47", out)
                self.assertIn("ngspice-47.tar.gz", out)

    def test_errors_go_to_stderr_so_a_capture_cannot_swallow_them(self):
        # The action resolves the digest with sha256="$(verify-release.sh ...)"
        # under `set -e`, so an error printed on stdout never reaches the log.
        self._record("0" * 64)
        for args, message in (
            (("47",), "no SHA-256 is recorded for the ngspice 47"),
            (("46", str(self.tarball)), "SHA-256 mismatch"),
        ):
            with self.subTest(args=args):
                proc = subprocess.run(
                    ["bash", str(self.root / SCRIPT.name), *args],
                    capture_output=True,
                    text=True,
                )
                self.assertNotEqual(proc.returncode, 0)
                self.assertIn("::error::" + message, proc.stderr)
                self.assertEqual(proc.stdout, "")

    def test_digest_lookup_is_an_exact_filename_match(self):
        # A version string is never treated as a pattern: "4." must not
        # stand in for "46".
        self._record(self.tarball_sha256)
        code, out = _run(self.root / SCRIPT.name, "4.")
        self.assertNotEqual(code, 0, out)
        self.assertIn("ngspice 4.", out)


class ActionWiringTests(unittest.TestCase):
    """The action must actually go through that script, in that order."""

    def setUp(self):
        self.yml = ACTION_YML.read_text()

    def _step(self, name):
        start = self.yml.index(f"name: {name}")
        end = self.yml.find("\n    - name:", start)
        return self.yml[start:] if end < 0 else self.yml[start:end]

    def test_tarball_is_verified_before_it_is_extracted(self):
        build = self._step("Build ngspice from source")
        verify = build.index('verify-release.sh" "${version}" "${workdir}/ngspice.tar.gz"')
        self.assertLess(verify, build.index("tar -xzf"))

    def test_digest_is_resolved_before_the_cache_restore(self):
        self.assertLess(
            self.yml.index("name: Resolve the release tarball's SHA-256"),
            self.yml.index("name: Restore ngspice build"),
        )

    def _restore_key(self, digest):
        """The restore key as the runner would render it for `digest`."""
        key = re.search(r"key:\s*(.+)", self._step("Restore ngspice build")).group(1)
        return key.replace("${{ steps.digest.outputs.sha256 }}", digest)

    def test_suffix_only_digest_edit_changes_the_restore_key(self):
        # A populated key skips the build step, and with it the tarball check,
        # so every character of the recorded digest has to reach the key.
        self.assertIn('echo "sha256=${sha256}"', self.yml)
        edited = NGSPICE_46_SHA256[:-1] + "0"
        self.assertNotEqual(edited, NGSPICE_46_SHA256)
        self.assertNotEqual(
            self._restore_key(NGSPICE_46_SHA256), self._restore_key(edited)
        )

    def test_cache_key_is_not_the_legacy_unverified_one(self):
        cache = self._step("Restore ngspice build")
        key = re.search(r"key:\s*(.+)", cache).group(1).strip()
        self.assertNotEqual(key, "ngspice-${{ inputs.version }}-${{ runner.os }}-${{ runner.arch }}-v1")
        self.assertTrue(key.endswith("-v2"), key)


if __name__ == "__main__":
    unittest.main()
