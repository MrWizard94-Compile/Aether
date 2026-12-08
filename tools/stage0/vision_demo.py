#!/usr/bin/env python3
"""Unified End-to-End Vision Demo: SEF -> Phase 3 -> selfhost/authoring -> CGP -> Player.

Demonstrates Aether operating its own AI-first software ecosystem with zero Rust:
1. SEF validates Phase-3 `wpai.write_envelope.v1` and runs a bounded Class-C Aether guest.
2. `selfhost/authoring/` performs a digest-pinned edit and builds `.aeth` via `aether_zero.py`.
3. CGP composes `CGP-PROJECT-PROFILE\0v1`, hashes/seals `cgp.package-tree/1`, activates the
   authored AETH guest resource, migrates a v1->v2 save slice, proves swept-AABB
   anti-tunneling, and deterministically plays all 4 CGP games in `cgp_player.py --headless`.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from aether_zero import ROOT, SEED_PATH
from cgp_host import CgpAetherRuntime
from cgp_player import run_headless
from forge_primitive import bounded_read, forge
from sef_host import EMPTY_SHA256, SefAetherRuntime


def run_vision_demo() -> dict:
    sef = SefAetherRuntime()
    cgp = CgpAetherRuntime(sef)

    # Stage 1: SEF Phase 3 Class C Verified Aether Guest + Write Envelope
    guest_src = b"world vision_guest\n\nweave main [] -> Whole:\n  yield 73\n"
    guest_aeth = forge(bounded_read(SEED_PATH), guest_src)
    guest_sha = sha256(guest_aeth).hexdigest()
    class_c_res = sef.run_class_c_guest(
        {
            "schema": "wpai.class_c_guest.v1",
            "trust_class": "class_c_verified_aether_guest",
            "artifact_sha256": guest_sha,
            "entry": "main",
            "allow_host_escapes": False,
            "fuel_limit": 100_000,
            "work_limit": 1_048_576,
        },
        guest_aeth,
    )
    if class_c_res["status"] != "OK" or class_c_res["result"] != 73:
        raise RuntimeError(f"SEF Class C guest failed: {class_c_res}")

    with tempfile.TemporaryDirectory() as tmp:
        ws = Path(tmp)
        base_source = "world vision_mod\n\nweave main [] -> Whole:\n  yield 10\n"
        env_res = sef.verify_write_envelope(
            {
                "schema": "wpai.write_envelope.v1",
                "target_root": "vision_ws",
                "rel_path": "authored_game.ae",
                "expected_base_sha256": EMPTY_SHA256,
                "proposed_content": base_source,
            },
            apply_root=ws,
        )
        if env_res["status"] != "OK" or not env_res["applied"]:
            raise RuntimeError(f"SEF write_envelope failed: {env_res}")

        # Stage 2: Digest-pinned selfhost/authoring edit + zero-Rust compile
        authored_path = ws / "authored_game.ae"
        upgraded_path = ws / "authored_game_v2.ae"
        compiled_path = ws / "authored_game_v2.aeth"
        zero_cli = [sys.executable, "-B", str(HERE / "aether_zero.py")]
        subprocess.run(
            [
                *zero_cli,
                "edit-line",
                str(authored_path),
                "--weave",
                "main",
                "--old",
                "  yield 10",
                "--new",
                "  yield 99",
                "--expect-sha256",
                env_res["written_sha256"],
                "--output-new",
                str(upgraded_path),
                "--verify-compile",
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        subprocess.run(
            [*zero_cli, "compile", str(upgraded_path), "--output", str(compiled_path)],
            check=True,
            capture_output=True,
            text=True,
        )
        # Stage 3: CGP guest resource activation, save v1->v2 migration, swept-AABB, 4 games
        authored_aeth = compiled_path.read_bytes()
        authored_src = upgraded_path.read_bytes()
        activation = cgp.activate_guest_resource(authored_aeth)
        pkg_desc_status = cgp.validate_package_descriptor(
            {
                "formatVersion": 1,
                "kind": "aether-v11",
                "entry": "module.aeth",
                "trust": "class_c_verified_aether_guest",
            }
        )
        if pkg_desc_status != "OK:aether-v11":
            raise RuntimeError(f"authored package descriptor rejected: {pkg_desc_status}")
        authored_pkg_tree = cgp.hash_and_verify_package_tree(
            [
                ("authored_game.ae", authored_src),
                (
                    "cgp-package.json",
                    '{"formatVersion":1,"runtime":{"entry":"module.aeth","kind":"aether-v11","trust":"class_c_verified_aether_guest"}}',
                ),
                ("module.aeth", authored_aeth),
            ]
        )
        authored_pkg_sealed = cgp.seal_export(
            cgp.compute_profile_digest(
                {"profileId": "org.cgp.authored-vision", "modules": [{"moduleId": "org.cgp.authored-vision-mod", "version": "1.0.0"}]}
            ),
            authored_pkg_tree,
            ["org.cgp.authored-vision-mod"],
        )

    if activation["result"] != 99:
        raise RuntimeError(f"CGP guest activation mismatch: {activation}")

    migration = cgp.migrate_save_v1_to_v2("org.cgp.play-court", '{"score":73}')
    swept = cgp.step_swept_aabb(
        {"mx": 0, "my": 0, "mw": 10, "mh": 10, "vx": 40, "vy": 0, "sx": 20, "sy": 0, "sw": 10, "sh": 10}
    )
    if swept.get("hit_solid") != "1" or swept.get("x") != "10":
        raise RuntimeError(f"swept-AABB anti-tunneling failed: {swept}")

    drill_receipt = run_headless("drill", "eess", cgp)
    lantern_receipt = run_headless("lantern", "ssssnneeneeeenn", cgp)
    moor_receipt = run_headless("moor", "eeeeeeee", cgp)
    relay_receipt = run_headless("relay", "4", cgp)

    return {
        "schema": "aether.vision-demo/v1",
        "sef_class_c_guest": class_c_res,
        "sef_write_envelope_sha256": env_res["written_sha256"],
        "cgp_guest_activation": activation,
        "sealed_authored_package": {
            "descriptor_status": pkg_desc_status,
            "aeth_bytes": len(authored_aeth),
            "tree_digest": authored_pkg_tree,
            "sealed_export": authored_pkg_sealed,
        },
        "cgp_save_migration": migration,
        "cgp_swept_aabb": swept,
        "games": {
            "drill": drill_receipt["outcome"],
            "lantern": lantern_receipt["outcome"],
            "moor": moor_receipt["outcome"],
            "relay": relay_receipt["outcome"],
        },
        "sealed_exports": {
            "drill": drill_receipt["sealed_export"],
            "lantern": lantern_receipt["sealed_export"],
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Unified Aether SEF + CGP Vision Demo")
    parser.add_argument("--check", action="store_true", help="verify all end-to-end invariants cleanly")
    args = parser.parse_args(argv)
    report = run_vision_demo()
    if args.check:
        assert report["games"]["drill"]["PHASE"] == "win"
        assert report["games"]["lantern"]["PHASE"] == "win"
        assert report["games"]["moor"]["PHASE"] == "berthed"
        assert report["games"]["relay"]["TICK"] == "4"
        assert report["cgp_save_migration"]["schema"] == "save.v2"
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
