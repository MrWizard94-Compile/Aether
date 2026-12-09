#!/usr/bin/env python3
"""Mechanical controls and opt-in local-product proof for the blind grader."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import authorability_blind_judge as judge

MAIN = 'world app\n\nweave main [] -> Whole:\n  yield 0\n'
LIB = 'world math\n\nexport weave adjust [n: Whole] -> Whole:\n  yield n\n'
PUBLIC = ('world public_case\n\nimport unit "model.ae" as m\n\n'
          'weave main [] -> Whole:\n  yield call m.adjust 0\n')
HIDDEN = ('world hidden_case\n\nimport unit "model.ae" as m\n\n'
          'weave main [] -> Whole:\n'
          '  bind p <- call m.adjust 13\n'
          '  bind q <- call m.adjust -7\n'
          '  bind mutable code <- 1\n'
          '  choose same p 26:\n'
          '    choose same q -14:\n'
          '      revise code <- 0\n'
          '  yield code\n')


def recipe(exe_sha="1" * 64):
    return {"schema": "aether.authorability-blind-recipe/v1", "cli_sha256": exe_sha,
            "timeout_seconds": 60, "main": "main.ae",
            "public_tests": ["public.ae"], "editable": ["model.ae"],
            "files": {"main.ae": MAIN, "model.ae": LIB, "public.ae": PUBLIC},
            "hidden": {"judge_tests/case.ae": HIDDEN}}


def envelope(files, index=1):
    return {"schema": "aether.authorability-blind-candidate/v1",
            "opaque_id": f"{index:032x}", "files": files}


class Contract(unittest.TestCase):
    def test_recipe_has_private_nonshadowing_tests(self):
        spec = recipe()
        self.assertEqual(judge.unpack_recipe(judge.json_bytes(spec)), spec)
        for private in ({"main.ae": HIDDEN}, {"MAIN.ae": HIDDEN}, {"main.ae/nested.ae": HIDDEN},
                        {"../hidden.ae": HIDDEN}, {"CON.ae": HIDDEN}):
            with self.subTest(private=private), self.assertRaises(ValueError):
                judge.unpack_recipe(judge.json_bytes({**spec, "hidden": private}))
        with self.assertRaises(ValueError):
            judge.unpack_recipe(judge.json_bytes({**spec, "editable": ["public.ae"]}))

    def test_no_arm_or_model_fields_and_no_path_escapes(self):
        packet = envelope(recipe()["files"])
        self.assertEqual(judge.unpack_submission(judge.json_bytes(packet)), packet)
        for key in ("arm", "model", "reasoning", "workspace"):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "identity"):
                judge.unpack_submission(judge.json_bytes({**packet, key: "not permitted"}))
        for path in ("/root.ae", "C:/drive.ae", "..\\escape.ae", "x/NUL/x.ae"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                judge.unpack_submission(judge.json_bytes({**packet, "files": {path: MAIN}}))
        raw = judge.json_bytes(packet).strip()
        with self.assertRaisesRegex(ValueError, "duplicate"):
            judge.unpack_submission(raw[:-1] + b',"opaque_id":"0"}')

    def test_timeout_preserves_partial_process_output(self):
        def stalled(*args, **kwargs):
            kwargs["stdout"].write(b"partial stdout")
            kwargs["stderr"].write(b"partial stderr")
            raise subprocess.TimeoutExpired(args[0], kwargs["timeout"])

        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            with patch.object(judge.subprocess, "run", side_effect=stalled):
                report = judge.run_phase(folder / "test-cli", ["test"], folder, folder, "timeout", 1)
            self.assertEqual(report["status"], "timeout")
            self.assertIsNone(report["exit_code"])
            self.assertEqual((folder / "timeout.stdout").read_bytes(), b"partial stdout")
            self.assertEqual((folder / "timeout.stderr").read_bytes(), b"partial stderr")

    @unittest.skipUnless(os.environ.get("AETHER_BLIND_JUDGE_CLI"), "need local product comparator")
    def test_real_closed_product(self):
        exe = Path(os.environ["AETHER_BLIND_JUDGE_CLI"]).resolve(strict=True)
        spec = recipe(judge.file_info(exe)["sha256"])
        raw = judge.json_bytes(spec)
        cases = [
            ("sum n n", None, "pass", "complete"),
            ("product n 2", None, "pass", "complete"),
            ("n", None, "wrong", "no_change"),
            ("0", None, "wrong", "hidden"),
            ("sum n 1", None, "wrong", "public"),
            ("no_such_name", None, "runtime_error", "public"),
            ("sum n n", "002", "out_of_scope", "immutable_source"),
        ]
        with tempfile.TemporaryDirectory() as parent:
            root = Path(parent)
            with self.assertRaisesRegex(ValueError, "recipe digest"):
                judge.judge(raw, judge.json_bytes(envelope(spec["files"])), exe, root / "mis-pinned", "0" * 64)
            self.assertFalse((root / "mis-pinned").exists())
            for i, (expr, collateral, outcome, stage) in enumerate(cases):
                with self.subTest(expr=expr, collateral=collateral):
                    files = {**spec["files"], "model.ae": LIB.replace("yield n", "yield " + expr)}
                    if collateral:
                        files["main.ae"] = MAIN.replace("yield 0", "yield " + collateral)
                    packet = judge.json_bytes(envelope(files, i + 1))
                    private = root / f"run-{i}"
                    receipt = judge.judge(raw, packet, exe, private, judge.digest(raw))
                    self.assertEqual((receipt["outcome"], receipt["stage"]), (outcome, stage))
                    self.assertEqual(json.loads((private / "receipt.json").read_bytes()), receipt)
                    self.assertEqual(receipt["opaque_id"], f"{i+1:032x}")
                    for phase, row in receipt["phases"].items():
                        for stream in ("stdout", "stderr"):
                            self.assertEqual(judge.file_info(private / f"{phase}.{stream}"), row[stream])
                    expected = {"complete": {"build", "public", "hidden"},
                                "hidden": {"build", "public", "hidden"},
                                "public": {"build", "public"}, "build": {"build"}}
                    self.assertEqual(set(receipt["phases"]), expected.get(stage, set()))


if __name__ == "__main__":
    unittest.main()
