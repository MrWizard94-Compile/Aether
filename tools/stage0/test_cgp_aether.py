#!/usr/bin/env python3
"""Stage-0 zero-Rust qualification, hardening, and differential parity tests for CMSP-in-Aether (Phase C2)."""
from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from aether_zero import ROOT, SEED_PATH
from cmsp_checkout import checkout
from cgp_host import CgpAetherRuntime, CgpHostError
from cgp_player import run_headless
from forge_primitive import bounded_read, forge
from vision_demo import exchange, run_vision_demo


def canonical_ts_like_json(obj) -> str:
    if isinstance(obj, list):
        return "[" + ",".join(canonical_ts_like_json(x) for x in obj) + "]"
    if isinstance(obj, dict):
        return "{" + ",".join(
            json.dumps(k) + ":" + canonical_ts_like_json(obj[k]) for k in sorted(obj)
        ) + "}"
    return json.dumps(obj)


def _resolve_cgp_dir() -> Path | None:
    sib = checkout(ROOT.parent)
    return sib if sib.is_dir() else None


class CgpAetherTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.runtime = CgpAetherRuntime()

    def test_checkout_migration(self) -> None:
        from unittest.mock import patch
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as temp, patch.dict(os.environ, {}, clear=True):
            parent = Path(temp)
            old = parent / "Composable-Game-Platform"
            new = parent / "Composable-Modularized-Software-Platform"
            old.mkdir()
            self.assertEqual(checkout(parent), old)
            new.mkdir()
            self.assertEqual(checkout(parent), new)
            os.environ["AETHER_CGP_CHECKOUT"] = str(old)
            self.assertEqual(checkout(parent), old)
            os.environ["AETHER_CMSP_CHECKOUT"] = str(new)
            with self.assertRaises(ValueError):
                checkout(parent)
            del os.environ["AETHER_CGP_CHECKOUT"]
            new.rmdir()
            self.assertEqual(checkout(parent), new)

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

        named = dict(profile, name="Gate Drill")
        incoming = json.dumps(named).encode()
        result = exchange("cmsp", incoming, self.runtime.base)
        self.assertEqual(json.loads(result["wire"]), named)
        self.assertEqual(result["receipt"]["profile_digest"], expected)
        self.assertEqual(result["receipt"]["input_sha256"], sha256(incoming).hexdigest())
        self.assertEqual(result["receipt"]["output_sha256"], sha256(result["wire"]).hexdigest())
        self.assertEqual(exchange("cmsp", result["wire"], self.runtime.base)["wire"], result["wire"])
        for wrong in (("org.cgp.missing", "1.0.0", "2.0.0"), ("org.cgp.drill-core", "2.0.0", "3.0.0"),
                      ("org.cgp.drill-core", "1.0.0", "latest")):
            with self.assertRaises(ValueError):
                exchange("cmsp", incoming, self.runtime.base, pin=wrong)
        for bad in (dict(named, modules=named["modules"] * 2), dict(named, command="x"),
                    dict(named, modules=[{"moduleId": "org.cgp.mod", "version": "*"}])):
            with self.assertRaises(ValueError):
                exchange("cmsp", json.dumps(bad).encode(), self.runtime.base)
        for raw in (b"{" + b'"name":"x",' + incoming[1:], b" " * 16385, bytes([255])):
            with self.assertRaises(ValueError):
                exchange("cmsp", raw, self.runtime.base)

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
        self.assertEqual(
            self.runtime.validate_package_descriptor(
                {
                    "formatVersion": 1,
                    "kind": "javascript-esm",
                    "entry": "module.mjs",
                    "export": "implementation",
                    "trust": "trusted-in-process",
                }
            ),
            "OK:javascript-esm",
        )
        self.assertEqual(
            self.runtime.base.call_text(
                "cgp-packages.project.json",
                "dispatch_packages",
                "OP=validate_descriptor\nformatVersion=1\nkind=wasm-core\nkind=wasm-core\nentry=module.wasm\nabi=cgp.abi/1",
            ),
            "ERR:package.duplicate_header_field",
        )
        self.assertEqual(
            self.runtime.base.call_text(
                "cgp-packages.project.json",
                "dispatch_packages",
                "OP=validate_descriptor\nformatVersion=1\nextra=1\nkind=wasm-core\nentry=module.wasm\nabi=cgp.abi/1",
            ),
            "ERR:package.unknown_header_field",
        )

        # Canonical CGP-PACKAGE-TREE\0v1 binary digest oracle (lossless bytes, never stripping \r/\n)
        def expected_tree_digest(entries: list[tuple[str, bytes]]) -> str:
            h = sha256()
            h.update(b"CGP-PACKAGE-TREE\0v1")
            ordered = sorted(entries, key=lambda kv: kv[0])
            h.update(len(ordered).to_bytes(8, "big"))
            for rel_p, payload_b in ordered:
                pb = rel_p.encode("utf-8")
                h.update(len(pb).to_bytes(8, "big"))
                h.update(pb)
                h.update(len(payload_b).to_bytes(8, "big"))
                h.update(sha256(payload_b).digest())
            return "sha256:" + h.hexdigest()

        sample_files = [("module.aeth", b"AETH"), ("cgp-package.json", "{}")]
        tree_dig = self.runtime.hash_and_verify_package_tree(sample_files)
        self.assertEqual(tree_dig, expected_tree_digest([("module.aeth", b"AETH"), ("cgp-package.json", b"{}")]))

        # Previously-colliding payloads ("a\nb" vs "ab\n" vs "a\rb" vs "ab") MUST yield 4 distinct digests
        variants = ["a\nb", "ab\n", "a\rb", "ab"]
        digests = [self.runtime.hash_and_verify_package_tree([("a.txt", v)]) for v in variants]
        self.assertEqual(len(set(digests)), 4)
        for v, got_d in zip(variants, digests):
            self.assertEqual(got_d, expected_tree_digest([("a.txt", v.encode("utf-8"))]))

        # Arbitrary binary bytes including NUL, CRLF, pipes, equals, high bytes
        bin_blob = b"\x00\x01\r\n|key=val|\xfe\xff"
        self.assertEqual(
            self.runtime.hash_and_verify_package_tree([("module.wasm", bin_blob)]),
            expected_tree_digest([("module.wasm", bin_blob)]),
        )

        # Negative path, device, forbidden segment, collision, and direct framing checks
        for bad_path in (
            "../escape.txt",
            "assets/CON.txt",
            "LPT1.bin",
            "node_modules/a.js",
            "sub/package.json",
            "sub/module.ts",
            "foo./bar.txt",
            "space bad.txt",
        ):
            with self.assertRaises(CgpHostError, msg=bad_path):
                self.runtime.hash_and_verify_package_tree([(bad_path, "x")])
        with self.assertRaises(CgpHostError):
            self.runtime.hash_and_verify_package_tree([("Assets/a.txt", "1"), ("assets/b.txt", "2")])
        with self.assertRaises(CgpHostError):
            self.runtime.hash_and_verify_package_tree([("dir", "1"), ("dir/child.txt", "2")])
        self.assertEqual(
            self.runtime.base.call_text(
                "cgp-packages.project.json",
                "dispatch_packages",
                "OP=hash_tree\npath=a.txt\nbytes_len=3\nhex=61",
            ),
            "ERR:package.framing_length_mismatch",
        )
        self.assertEqual(
            self.runtime.base.call_text(
                "cgp-packages.project.json",
                "dispatch_packages",
                "OP=hash_tree\npath=a.txt\nbytes_len=1\nhex=AA",
            ),
            "ERR:package.invalid_hex",
        )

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
        self.assertEqual(receipt["descriptor_status"], "OK:aether-v11")
        self.assertEqual(receipt["package_file_count"], 3)
        self.assertGreater(receipt["module_aeth_bytes"], 30)

        # Headless SVG scene projection rendering across all 4 CMSP games
        with tempfile.TemporaryDirectory() as td:
            for gname, gmoves, marker in (
                ("drill", "eess", "GATE"),
                ("lantern", "ssssnneeneeeenn", "EXIT"),
                ("moor", "eeeeeeee", "MOOR | phase=berthed"),
                ("relay", "4", "RELAY | phase=relay"),
            ):
                svg_out = Path(td) / f"{gname}.svg"
                subprocess.run(
                    [sys.executable, "-B", str(HERE / "cgp_player.py"), "--headless", "--game", gname, "--moves", gmoves, "--render-svg", str(svg_out)],
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                svg_text = svg_out.read_text(encoding="utf-8")
                self.assertIn("<svg ", svg_text)
                self.assertIn(marker, svg_text)

        vision = run_vision_demo()
        self.assertEqual(vision["cgp_guest_activation"]["result"], 99)
        self.assertEqual(vision["games"]["lantern"]["PHASE"], "win")
        self.assertEqual(vision["sealed_authored_package"]["descriptor_status"], "OK:aether-v11")
        self.assertGreater(vision["sealed_authored_package"]["aeth_bytes"], 30)
        self.assertTrue(vision["sealed_authored_package"]["sealed_export"].startswith("SEALED:sha256:"))

    def test_live_differential_parity_against_cgp_checkout(self) -> None:
        cgp_dir = _resolve_cgp_dir()
        require_parity = os.environ.get("AETHER_REQUIRE_SIBLING_PARITY") == "1"
        if cgp_dir is None or not (cgp_dir / "profiles").is_dir():
            if require_parity:
                self.fail("AETHER_REQUIRE_SIBLING_PARITY=1 set but Composable-Modularized-Software-Platform checkout missing")
            self.skipTest("Sibling Composable-Modularized-Software-Platform checkout not present")

        node_exe = shutil.which("node")
        self.assertIsNotNone(node_exe, "node is required to execute live CMSP TypeScript differential parity")
        ts_probe = """
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { SLOT_KINDS } from "./src/foundations/slots.ts";
import { isModuleId } from "./src/foundations/manifest.ts";
import { computeProjectProfileDigest } from "./src/packages/project-lock.ts";
import { computePackageTreeDigest, validatePackageDescriptor, validatePackageTreeFiles } from "./src/packages/package-format.ts";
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
const singleStepTunneledX_temp = stepAabb([
  {id:"mover",x:0,y:0,w:10,h:10,vx:40,vy:0,solid:true,fixed:false},
  {id:"wall",x:20,y:0,w:10,h:10,vx:0,vy:0,solid:true,fixed:true},
], 1);
const treeTextA = computePackageTreeDigest([{ path: "a.txt", bytes: Buffer.from("a\\nb", "utf8") }]);
const treeTextB = computePackageTreeDigest([{ path: "a.txt", bytes: Buffer.from("ab\\n", "utf8") }]);
const treeBinary = computePackageTreeDigest([
  { path: "assets/chart.json", bytes: Buffer.from("line1\\r\\nline2\\n", "utf8") },
  { path: "module.wasm", bytes: Uint8Array.from([0x00, 0x61, 0x73, 0x6d, 0x0d, 0x0a, 0xff]) },
]);
const badTreeCollision = validatePackageTreeFiles([
  { path: "Assets/a.txt", bytes: Buffer.from("1", "utf8") },
  { path: "assets/b.txt", bytes: Buffer.from("2", "utf8") },
]);
const badTreeDevice = validatePackageTreeFiles([
  { path: "assets/CON.txt", bytes: Buffer.from("1", "utf8") },
]);
const badTreeNodeModules = validatePackageTreeFiles([
  { path: "node_modules/a.js", bytes: Buffer.from("1", "utf8") },
]);
const goodDescWasm = validatePackageDescriptor({ formatVersion: 1, runtime: { kind: "wasm-core", entry: "module.wasm", abi: "cgp.abi/1" } });
const goodDescJs = validatePackageDescriptor({ formatVersion: 1, runtime: { kind: "javascript-esm", entry: "module.mjs", export: "implementation", executionTrust: "trusted-in-process" } });
const badDescVer = validatePackageDescriptor({ formatVersion: 2, runtime: { kind: "wasm-core", entry: "module.wasm", abi: "cgp.abi/1" } });
console.log(JSON.stringify({
  slotKinds: [...SLOT_KINDS],
  digests,
  modChecks,
  drillWin,
  drillLose,
  lanternWall22: isBlocked(2, 2),
  singleStepTunneledX: singleStepTunneledX_temp.bodies[0].x,
  treeTextA,
  treeTextB,
  treeBinary,
  badTreeCollisionOk: badTreeCollision.ok,
  badTreeDeviceOk: badTreeDevice.ok,
  badTreeNodeModulesOk: badTreeNodeModules.ok,
  goodDescWasmOk: goodDescWasm.ok,
  goodDescJsOk: goodDescJs.ok,
  badDescVerOk: badDescVer.ok,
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

            # Return the actual Aether output to the independent CMSP reader.
            returned = exchange("cmsp", json.dumps(prof).encode(), self.runtime.base)
            probe = """
import { readFileSync } from "node:fs";
import { validateProfile } from "./src/foundations/profile.ts";
import { computeProjectProfileDigest } from "./src/packages/project-lock.ts";
const checked = validateProfile(JSON.parse(readFileSync(0, "utf8")));
if (!checked.ok) throw new Error("CMSP refused returned profile");
console.log(JSON.stringify([checked.profile, computeProjectProfileDigest(checked.profile)]));
"""
            received = subprocess.run(
                [node_exe, "--experimental-strip-types", "--input-type=module", "-e", probe],
                cwd=cgp_dir, input=returned["wire"], check=True, capture_output=True, timeout=60)
            self.assertEqual(json.loads(received.stdout), [prof, ts_dig])
            self.assertEqual(returned["receipt"]["profile_digest"], ts_dig)

            if name == "drill.json":
                first = prof["modules"][0]
                edited = exchange("cmsp", returned["wire"], self.runtime.base,
                                  pin=(first["moduleId"], first["version"], "2.0.0"))
                checked = subprocess.run(
                    [node_exe, "--experimental-strip-types", "--input-type=module", "-e", probe],
                    cwd=cgp_dir, input=edited["wire"], check=True, capture_output=True, timeout=60)
                expected = json.loads(returned["wire"])
                expected["modules"][0]["version"] = "2.0.0"
                self.assertEqual(json.loads(checked.stdout), [expected, edited["receipt"]["profile_digest"]])
                self.assertEqual(edited["receipt"]["original_profile_digest"], ts_dig)
                self.assertNotEqual(edited["receipt"]["profile_digest"], ts_dig)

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

        # Live CMSP TypeScript vs Aether CGP-PACKAGE-TREE\0v1 bit-for-bit parity (text + binary + collision)
        self.assertNotEqual(ts_out["treeTextA"], ts_out["treeTextB"])
        self.assertEqual(self.runtime.hash_and_verify_package_tree([("a.txt", "a\nb")]), ts_out["treeTextA"])
        self.assertEqual(self.runtime.hash_and_verify_package_tree([("a.txt", "ab\n")]), ts_out["treeTextB"])
        self.assertEqual(
            self.runtime.hash_and_verify_package_tree(
                [
                    ("assets/chart.json", "line1\r\nline2\n"),
                    ("module.wasm", bytes([0x00, 0x61, 0x73, 0x6D, 0x0D, 0x0A, 0xFF])),
                ]
            ),
            ts_out["treeBinary"],
        )
        self.assertFalse(ts_out["badTreeCollisionOk"])
        self.assertFalse(ts_out["badTreeDeviceOk"])
        self.assertFalse(ts_out["badTreeNodeModulesOk"])
        self.assertTrue(ts_out["goodDescWasmOk"])
        self.assertTrue(ts_out["goodDescJsOk"])
        self.assertFalse(ts_out["badDescVerOk"])
        with self.assertRaises(CgpHostError):
            self.runtime.hash_and_verify_package_tree([("Assets/a.txt", "1"), ("assets/b.txt", "2")])
        with self.assertRaises(CgpHostError):
            self.runtime.hash_and_verify_package_tree([("assets/CON.txt", "1")])
        with self.assertRaises(CgpHostError):
            self.runtime.hash_and_verify_package_tree([("node_modules/a.js", "1")])
        self.assertEqual(
            self.runtime.validate_package_descriptor({"formatVersion": 1, "kind": "wasm-core", "entry": "module.wasm", "abi": "cgp.abi/1"}),
            "OK:wasm-core",
        )
        self.assertEqual(
            self.runtime.validate_package_descriptor({"formatVersion": 1, "kind": "javascript-esm", "entry": "module.mjs", "export": "implementation", "trust": "trusted-in-process"}),
            "OK:javascript-esm",
        )
        self.assertEqual(
            self.runtime.validate_package_descriptor({"formatVersion": 2, "kind": "wasm-core", "entry": "module.wasm", "abi": "cgp.abi/1"}),
            "ERR:package.format_version",
        )


if __name__ == "__main__":
    unittest.main()
