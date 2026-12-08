#!/usr/bin/env python3
"""Stage-0 zero-Rust qualification, hardening, and differential parity tests for CGP-in-Aether (Phase C2)."""
from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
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


def _resolve_cgp_dir() -> Path | None:
    env_val = os.environ.get("AETHER_CGP_CHECKOUT")
    if env_val:
        cand = Path(env_val)
        return cand if cand.is_dir() else None
    sib = ROOT.parent / "Composable-Game-Platform"
    return sib if sib.is_dir() else None


class CgpAetherTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.runtime = CgpAetherRuntime()

    def test_foundations_domain_neutrality(self) -> None:
        text = (ROOT / "platforms/cgp/foundations.ae").read_text(encoding="utf-8").lower()
        for game_word in ("lantern", "drill", "moor", "relay", "warden", "lamp", "pit", "boat", "dock", "rock"):
            self.assertNotIn(game_word, text, f"foundations.ae must stay domain-neutral (found {game_word!r})")

    def test_profile_digest_and_manifest_and_hardened_save_migration(self) -> None:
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

        # Multi-line payload containing forged header text stays preserved via scalar content_len
        tricky_payload = "line1\nschema=save.v0\npayload=fake"
        migrated = self.runtime.migrate_save_v1_to_v2("org.cgp.play-court", tricky_payload)
        self.assertEqual(migrated["schema"], "save.v2")
        self.assertEqual(migrated["migrated_from"], "1")
        self.assertEqual(migrated["payload"], tricky_payload)
        self.assertEqual(
            migrated["checksum"],
            "sha256:" + sha256(tricky_payload.encode("utf-8")).hexdigest(),
        )

        # Framing & delimiter injection refusals
        with self.assertRaises(CgpHostError):
            self.runtime.migrate_save_v1_to_v2("org.cgp.play-court\nschema=save.v0", "abc")
        dup_direct = self.runtime.base.call_text(
            "cgp-foundations.project.json",
            "dispatch_foundations",
            "OP=migrate_save\nschema=save.v1\nschema=save.v1\nmoduleId=org.cgp.x\ncontent_len=3\nabc",
        )
        self.assertEqual(dup_direct, "ERR:save.duplicate_header_field")
        bad_len = self.runtime.base.call_text(
            "cgp-foundations.project.json",
            "dispatch_foundations",
            "OP=migrate_save\nschema=save.v1\nmoduleId=org.cgp.x\ncontent_len=99\nabc",
        )
        self.assertEqual(bad_len, "ERR:save.framing_length_mismatch")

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
        cgp_dir = _resolve_cgp_dir()
        require_parity = os.environ.get("AETHER_REQUIRE_SIBLING_PARITY") == "1"
        if cgp_dir is None or not (cgp_dir / "profiles").is_dir():
            if require_parity:
                self.fail("AETHER_REQUIRE_SIBLING_PARITY=1 set but Composable-Game-Platform checkout missing")
            self.skipTest("Sibling Composable-Game-Platform checkout not present")

        node_exe = shutil.which("node")
        self.assertIsNotNone(node_exe, "node is required to execute live CGP TypeScript differential parity")
        ts_probe = """
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { SLOT_KINDS } from "./src/foundations/slots.ts";
import { isModuleId } from "./src/foundations/manifest.ts";
import { computeProjectProfileDigest } from "./src/packages/project-lock.ts";
import { judgeDrill } from "./src/modules/drill-rules.ts";
import { isBlocked } from "./src/modules/play-rules.ts";
import { stepAabb } from "./src/modules/physics-aabb.ts";

const cgpDir = process.argv[1];
const digests = {};
for (const f of ["drill.json", "lantern.json", "moor.json", "scene.json"]) {
  const p = JSON.parse(readFileSync(join(cgpDir, "profiles", f), "utf8"));
  digests[f] = computeProjectProfileDigest(p);
}
const modChecks = {
  valid: isModuleId("org.cgp.play-court"),
  invalid: isModuleId("invalid"),
};
const drillWin = judgeDrill([{id:"runner",x:3,y:3},{id:"gate",x:3,y:3},{id:"pit",x:2,y:2}]);
const drillLose = judgeDrill([{id:"runner",x:2,y:2},{id:"gate",x:3,y:3},{id:"pit",x:2,y:2}]);
const tunnelDemo = stepAabb([
  {id:"mover",x:0,y:0,w:10,h:10,vx:40,vy:0,solid:true,fixed:false},
  {id:"wall",x:20,y:0,w:10,h:10,vx:0,vy:0,solid:true,fixed:true},
], 1);
console.log(JSON.stringify({
  slotKinds: [...SLOT_KINDS],
  digests,
  modChecks,
  drillWin,
  drillLose,
  lanternWall22: isBlocked(2, 2),
  singleStepTunneledX: tunnelDemo.bodies[0].x,
}));
"""
        proc = subprocess.run(
            [node_exe, "--experimental-strip-types", "--input-type=module", "-e", ts_probe, str(cgp_dir)],
            cwd=cgp_dir,
            check=True,
            capture_output=True,
            text=True,
            timeout=60,
        )
        ts_out = json.loads(proc.stdout)

        # Positive & negative profile digest, manifest ID, slot kinds, and game outcomes vs live TS
        for name, ts_dig in ts_out["digests"].items():
            prof = json.loads((cgp_dir / "profiles" / name).read_text(encoding="utf-8"))
            self.assertEqual(self.runtime.compute_profile_digest(prof), ts_dig, name)

        self.assertEqual(ts_out["slotKinds"], ["singleton", "registry", "pipeline", "subscriber", "service", "policy"])
        self.assertTrue(ts_out["modChecks"]["valid"])
        self.assertFalse(ts_out["modChecks"]["invalid"])
        self.assertEqual(ts_out["drillWin"], run_headless("drill", "eess", self.runtime)["outcome"]["PHASE"])
        self.assertEqual(ts_out["drillLose"], run_headless("drill", "es", self.runtime)["outcome"]["PHASE"])
        self.assertTrue(ts_out["lanternWall22"])
        # Contrast TS single-step tunneling (x=40) vs Aether swept-AABB stopping flush (x=10)
        self.assertEqual(ts_out["singleStepTunneledX"], 40)
        swept = self.runtime.step_swept_aabb(
            {"mx": 0, "my": 0, "mw": 10, "mh": 10, "vx": 40, "vy": 0, "sx": 20, "sy": 0, "sw": 10, "sh": 10}
        )
        self.assertEqual(swept["x"], "10")


if __name__ == "__main__":
    unittest.main()
