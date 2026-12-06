#!/usr/bin/env python3
"""Run acceptance cases through aether-gate.ps1 using temporary checkouts."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ConstitutionGate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = Path(os.environ["WPAI_CONSTITUTION_ROOT"]).resolve(strict=True)

    def gate(self, root, *args):
        env = {**os.environ}
        env.pop("WPAI_CONSTITUTION_ROOT", None)
        if root is not None:
            env["WPAI_CONSTITUTION_ROOT"] = str(root)
        return subprocess.run(
            ["pwsh", "-NoProfile", "-File", str(ROOT / "tools/aether-gate.ps1"), *args],
            cwd=ROOT, env=env, text=True, errors="replace", stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, timeout=60, check=False,
        )

    def assert_refused(self, result, reason):
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(reason, result.stdout)
        self.assertNotIn("=== documentation link verifier fixtures ===", result.stdout)
        self.assertNotIn("=== cargo fmt --check ===", result.stdout)

    def copy(self, path):
        checkout = Path(path) / "law with spaces"
        subprocess.run(
            ["git", "-c", "core.autocrlf=false", "clone", "--quiet", "--no-hardlinks",
             "--", str(self.source), str(checkout)],
            check=True, timeout=60,
        )
        return checkout

    def test_valid_explicit_checkout_and_law_only_mode(self):
        result = self.gate(self.source, "-LawOnly")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("byte-exact frozen revision", result.stdout)
        self.assertNotIn("=== cargo fmt --check ===", result.stdout)

    def test_missing_checkout_blocks_default_gate(self):
        self.assert_refused(self.gate(None), "set WPAI_CONSTITUTION_ROOT")
        with tempfile.TemporaryDirectory() as directory:
            self.assert_refused(self.gate(Path(directory) / "missing"), "FAIL:")

    def test_edited_law_blocks_default_gate(self):
        with tempfile.TemporaryDirectory() as directory:
            checkout = self.copy(directory)
            law = checkout / "AGENTS.md"
            law.write_bytes(law.read_bytes() + b"\nChanged binding bytes.\n")
            self.assert_refused(self.gate(checkout), "bytes differ from the frozen revision: AGENTS.md")

    def test_different_commit_cannot_pass_even_with_same_files(self):
        with tempfile.TemporaryDirectory() as directory:
            checkout = self.copy(directory)
            subprocess.run(
                ["git", "-C", str(checkout), "-c", "user.name=Gate Fixture",
                 "-c", "user.email=fixture@example.invalid", "-c", "commit.gpgsign=false",
                 "commit", "--quiet", "--allow-empty", "-m", "Different revision"],
                check=True, timeout=60,
            )
            self.assert_refused(self.gate(checkout), "not frozen revision")

    def test_altered_verifier_is_never_executed(self):
        with tempfile.TemporaryDirectory() as directory:
            checkout = self.copy(directory)
            (checkout / "tools/check-frozen-load.py").write_text(
                "print('UNPINNED-VERIFIER-RAN')\n", encoding="utf-8",
            )
            result = self.gate(checkout)
            self.assert_refused(result, "canonical verifier bytes do not match Aether's pin")
            self.assertNotIn("UNPINNED-VERIFIER-RAN", result.stdout)


if __name__ == "__main__":
    unittest.main()
