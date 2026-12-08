#!/usr/bin/env python3
"""Stage-0 zero-Rust qualification and differential parity tests for CGP-in-Aether (Phase C)."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from aether_zero import ROOT, SEED_PATH
from cgp_host import CgpAetherRuntime, CgpHostError
from cgp_player import run_headless
from forge_primitive import bounded_read, forge
from vision_demo import run_vision_demo


def canonical_ts_like_json(obj) -> str:
    if isinstance(obj, list):
        return "[" + ",".join(canonical_ts_like_json(x) for x in obj) + "]"
    if isinstance(obj, dict):
        return "{" + ",".join(
            json.dumps(k) + ":" + canonical_ts_like_json(obj[k]) for k in sorted(obj)
        ) + "}"
    return json.dumps(obj)


class CgpAetherTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.runtime = CgpAetherRuntime()

    def test_foundations_domain_neutrality(self) -> None:
        text = (ROOT / "platforms/cgp/foundations.ae").read_text(encoding="utf-8").lower()
        for game_word in ("lantern", "drill", "moor", "relay", "warden", "lamp", "pit", "boat", "dock", "rock"):
            self.assertNotIn(game_word, text, f"foundations.ae must stay domain-neutral (found {game_word!r})")

    def test_profile_digest_and_manifest_and_save_migration(self) -> None:
        profile = {
            "profileId": "org.cgp.drill",
            "modules": [{"moduleId": "org.cgp.drill-core", "version": "1.0.0"}],
        }
        got = self.runtime.compute_profile_digest(profile)
        ident = {"profileId": "org.cgp.drill", "modules": profile["modules"]}
        expected = "sha256:" + sha256(
            b"CGP-PROJECT-PROFILE\0v1" + canonical_ts_like_json(ident).encode("utf-8")
        ).hexdigest()
        self.assertEqual(got, expected)

        self.assertEqual(
            self.runtime.validate_manifest(
                {"moduleId": "org.cgp.play-court", "version": "1.0.0", "moduleApi": "1.0.0", "slotKind": "pipeline"}
            ),
            "OK",
        )
        self.assertTrue(
            self.runtime.validate_manifest(
                {"moduleId": "invalid", "version": "1.0.0", "moduleApi": "1.0.0"}
            ).startswith("ERR:")
        )

        migrated = self.runtime.migrate_save_v1_to_v2("org.cgp.play-court", '{"lamps":2}')
        self.assertEqual(migrated["schema"], "save.v2")
        self.assertEqual(migrated["migrated_from"], "1")
        with self.assertRaises(CgpHostError):
            self.runtime.migrate_save_v1_to_v2("org.cgp.play-court", "x", schema="save.v0")

    def test_package_tree_descriptors_dag_and_guest_activation(self) -> None:
        self.assertEqual(
            self.runtime.validate_package_descriptor(
                {"formatVersion": 1, "kind": "aether-v11", "entry": "module.aeth", "trust": "class_c_verified_aether_guest"}
            ),
            "OK:aether-v11",
        )
        tree_dig = self.runtime.hash_and_verify_package_tree([("module.aeth", "AETH"), ("cgp-package.json", "{}")])
        self.assertTrue(tree_dig.startswith("sha256:"))
        with self.assertRaises(CgpHostError):
            self.runtime.hash_and_verify_package_tree([("../escape.txt", "x")])

        order = self.runtime.resolve_package_dag(["a", "b", "c"], [("a", "b"), ("b", "c")])
        self.assertEqual(order, ["a", "b", "c"])
        with self.assertRaises(CgpHostError):
            self.runtime.resolve_package_dag(["a", "b"], [("a", "b"), ("b", "a")])

        guest_src = b"world res_guest\n\nweave main [] -> Whole:\n  yield 55\n"
        guest_aeth = forge(bounded_read(SEED_PATH), guest_src)
        active = self.runtime.activate_guest_resource(guest_aeth)
        self.assertEqual(active["status"], "ACTIVE")
        self.assertEqual(active["result"], 55)

    def test_swept_aabb_games_player_and_vision_demo(self) -> None:
        swept = self.runtime.step_swept_aabb(
            {"mx": 0, "my": 0, "mw": 10, "mh": 10, "vx": 40, "vy": 0, "sx": 20, "sy": 0, "sw": 10, "sh": 10}
        )
        self.assertEqual(swept["hit_solid"], "1")
        self.assertEqual(swept["x"], "10")

        self.assertEqual(run_headless("drill", "eess", self.runtime)["outcome"]["PHASE"], "win")
        self.assertEqual(run_headless("drill", "es", self.runtime)["outcome"]["PHASE"], "lose")
        self.assertEqual(run_headless("lantern", "ssssnneeneeeenn", self.runtime)["outcome"]["PHASE"], "win")
        self.assertEqual(run_headless("moor", "eeeeeeee", self.runtime)["outcome"]["PHASE"], "berthed")
        self.assertEqual(run_headless("moor", "ssssss", self.runtime)["outcome"]["PHASE"], "hulled")
        self.assertEqual(run_headless("relay", "5", self.runtime)["outcome"]["TICK"], "5")

        proc = subprocess.run(
            [sys.executable, "-B", str(HERE / "cgp_player.py"), "--headless", "--game", "drill", "--moves", "eess"],
            check=True,
            capture_output=True,
            text=True,
            timeout=60,
        )
        receipt = json.loads(proc.stdout)
        self.assertEqual(receipt["outcome"]["PHASE"], "win")

        vision = run_vision_demo()
        self.assertEqual(vision["cgp_guest_activation"]["result"], 99)
        self.assertEqual(vision["games"]["lantern"]["PHASE"], "win")

    def test_live_differential_parity_against_cgp_checkout(self) -> None:
        cgp_dir = ROOT.parent / "Composable-Game-Platform"
        if not (cgp_dir / "profiles").is_dir():
            self.skipTest("Sibling Composable-Game-Platform checkout not present")
        for name in ("drill.json", "lantern.json", "moor.json", "scene.json"):
            prof = json.loads((cgp_dir / "profiles" / name).read_text(encoding="utf-8"))
            got = self.runtime.compute_profile_digest(prof)
            ident = {
                "profileId": prof["profileId"],
                "modules": [{"moduleId": m["moduleId"], "version": m["version"]} for m in prof["modules"]],
            }
            expected = "sha256:" + sha256(
                b"CGP-PROJECT-PROFILE\0v1" + canonical_ts_like_json(ident).encode("utf-8")
            ).hexdigest()
            self.assertEqual(got, expected, f"Profile digest mismatch on {name}")
        slots_ts = (cgp_dir / "src" / "foundations" / "slots.ts").read_text(encoding="utf-8")
        for slot_kind in ("singleton", "registry", "pipeline", "subscriber", "service", "policy"):
            self.assertIn(f'"{slot_kind}"', slots_ts)


if __name__ == "__main__":
    unittest.main()
