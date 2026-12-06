#!/usr/bin/env python3
"""Tests for exact committed-snapshot navigation and bounded output."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("source_route", HERE / "source-route.py")
route = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(route)


class SourceRouteTests(unittest.TestCase):
    def test_public_command_has_real_anchors(self):
        cmd = [sys.executable, "-B", str(HERE / "source-route.py"), "--hits", "4",
               "source_imports", "compile_modules", "test_fixed_point_without_external_tool_path",
               "guarded_apply_edit_binds_raw_bytes_and_never_overwrites"]
        answer = subprocess.check_output(cmd, timeout=30)
        self.assertEqual(answer, subprocess.check_output(cmd, timeout=30))
        result = json.loads(answer)
        expected = [
            ("crates/aether-core/src/modules.rs", "definition"),
            ("seed/aether_seed.ae", "definition"),
            ("tools/stage0/test_stage0.py", "test-definition"),
            ("apps/aether-cli/src/main.rs", "test-definition"),
        ]
        for query, (path, kind) in zip(result["queries"], expected):
            self.assertEqual((query["hits"][0]["path"], query["hits"][0]["kind"]), (path, kind))
        self.assertLess(result["compact_query_json_bytes"], result["returned_full_source_bytes"])

    def test_dirty_and_untracked_work_is_excluded_and_output_is_capped(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "crates" / "demo.rs"
            source.parent.mkdir()
            data = ("fn select_route() {}\nfn select_routes() {}\n" +
                    ("x" * 400) + " select_route " + ("y" * 400) + "\n")
            source.write_text(data, encoding="utf-8")
            def git(*args):
                return subprocess.check_output(["git", "-C", str(root), *args], timeout=10)
            git("init", "-q")
            git("add", "crates/demo.rs")
            git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                "-c", "commit.gpgsign=false", "commit", "-qm", "fixture")
            source.write_text("fn dirty_only() {}\n", encoding="utf-8")
            source.with_name("untracked.rs").write_text("fn select_route() {}\n", encoding="utf-8")
            original = route.ROOT
            try:
                route.ROOT = root
                report = route.build_report(["select_route", "dirty_only"], 1)
                selected, dirty = report["queries"]
                self.assertEqual(selected["ranked_hit_count"], 2)
                self.assertTrue(selected["truncated"])
                self.assertEqual(selected["hits"][0]["line"], 1)
                self.assertEqual(dirty["hits"], [])
                snippets = route.build_report(["select_route"], 2)["queries"][0]["hits"]
                self.assertLessEqual(len(snippets[1]["excerpt"]), 162)
            finally:
                route.ROOT = original

    def test_invalid_query_does_not_emit_a_report(self):
        base = [sys.executable, "-B", str(HERE / "source-route.py")]
        for args in (["not-a-symbol"], ["--hits", "100", "one"], ["one", "one"]):
            result = subprocess.run([*base, *args], capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 2, args)
            self.assertEqual(result.stdout, b"", args)
        result = subprocess.run([*base, "_".join(("fake", "route", "no", "such", "symbol"))], capture_output=True, timeout=20)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout)["queries"][0]["hits"], [])


if __name__ == "__main__":
    unittest.main()
