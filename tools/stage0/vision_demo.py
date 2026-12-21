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
import re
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


MAX_EXCHANGE_BYTES = 16_384
_VERSION = r"(?:0|[1-9][0-9]{0,8})\.(?:0|[1-9][0-9]{0,8})\.(?:0|[1-9][0-9]{0,8})"
_MODULE = r"[a-z][a-z0-9]*(?:\.[a-z0-9][a-z0-9-]*)+"
_ID = r"[a-z][a-z0-9_.]*[a-z0-9]"


def _require(condition: bool, field: str) -> None:
    if not condition:
        raise ValueError(f"unsupported exchange field: {field}")


def _matches(value, pattern: str) -> bool:
    return isinstance(value, str) and len(value) <= 128 and re.fullmatch(pattern, value) is not None


def _profile(doc: dict, runtime: SefAetherRuntime) -> str:
    _require(set(doc) - {"description"} == {"profileId", "name", "modules"}, "profile")
    _require(_matches(doc["profileId"], _MODULE), "profileId")
    for key in ("name", "description"):
        if key in doc:
            _require(_matches(doc[key], r"[A-Za-z0-9_][A-Za-z0-9_ .,'\u2019()/-]{0,80}"), key)
    pins = doc["modules"]
    _require(isinstance(pins, list) and 1 <= len(pins) <= 64, "modules")
    seen = set()
    for pin in pins:
        _require(isinstance(pin, dict) and set(pin) == {"moduleId", "version"}, "module")
        name = pin["moduleId"]
        _require(_matches(name, _MODULE) and name not in seen, "moduleId")
        _require(_matches(pin["version"], _VERSION), "version")
        seen.add(name)
    return CgpAetherRuntime(runtime).compute_profile_digest(doc)


def _ordered_plan(doc: dict, runtime: SefAetherRuntime, canon: str) -> list[str]:
    # Data-only interchange. No operation registration, target access or execution.
    fields = {"schema", "plan_id", "version", "description", "input_schema", "output_schema",
              "allowed_targets", "requested_capabilities", "steps", "output_step_id"}
    _require(set(doc) == fields and doc["schema"] == "wpai.declarative_plan.v1", "plan")
    _require(_matches(doc["plan_id"], _ID) and _matches(doc["version"], _VERSION), "plan identity")
    desc = doc["description"]
    _require(isinstance(desc, str) and desc.strip() and len(desc) <= 1024, "description")
    for key in ("input_schema", "output_schema"):
        schema = doc[key]
        _require(isinstance(schema, dict) and set(schema) == {"type", "properties", "additionalProperties"}
                 and schema["type"] == "object" and schema["properties"] == {}
                 and schema["additionalProperties"] is False, key)
    targets = doc["allowed_targets"]
    _require(isinstance(targets, list) and len(targets) == 1
             and _matches(targets[0], r"[a-z][a-z0-9_.-]*[a-z0-9]"), "allowed_targets")
    _require(doc["requested_capabilities"] == ["evidence.project"], "requested_capabilities")
    steps = doc["steps"]
    _require(isinstance(steps, list) and 1 <= len(steps) <= 32, "steps")
    by_id = {}
    for step in steps:
        _require(isinstance(step, dict) and set(step) == {
            "step_id", "operation_id", "operation_version", "depends_on", "inputs"}, "step")
        sid = step["step_id"]
        _require(_matches(sid, _ID) and sid not in by_id, "step_id")
        _require(step["operation_id"] == "repo.health" and step["operation_version"] == "1.0.0"
                 and step["inputs"] == {}, "operation")
        deps = step["depends_on"]
        _require(isinstance(deps, list) and all(_matches(d, _ID) for d in deps)
                 and len(set(deps)) == len(deps), "depends_on")
        by_id[sid] = step
    _require(_matches(doc["output_step_id"], _ID) and doc["output_step_id"] in by_id, "output_step_id")
    plan = runtime.compile_declarative_plan(canon)
    _require(plan["status"] == "VALIDATED", "plan admission")
    order = plan["topological_order"]
    _require(len(order) == len(by_id) and set(order) == set(by_id), "plan coverage")
    done = set()
    for sid in order:
        _require(set(by_id[sid]["depends_on"]) <= done, "dependency order")
        done.add(sid)
    doc["steps"] = [by_id[sid] for sid in order]
    return order


def exchange(kind: str, raw: bytes, runtime: SefAetherRuntime | None = None, *,
             pin: tuple[str, str, str] | None = None) -> dict:
    """Accept one bounded document and return the peer format plus an audit receipt."""
    _require(kind in ("cmsp", "sef") and 0 < len(raw) <= MAX_EXCHANGE_BYTES, "request")
    _require(pin is None or (kind == "cmsp" and len(pin) == 3), "pin")
    text = raw.decode("utf-8")

    def unique(pairs):
        result = dict(pairs)
        _require(len(result) == len(pairs), "duplicate key")
        return result

    original = json.loads(text, object_pairs_hook=unique)
    base = runtime or SefAetherRuntime()
    canon = base.validate_and_canonicalize_json(text, max_depth=14)
    doc = json.loads(canon)
    _require(isinstance(doc, dict) and doc == original, "document")
    receipt = {"schema": "aether.exchange/v1", "kind": kind, "input_sha256": sha256(raw).hexdigest()}
    if kind == "cmsp":
        receipt["profile_digest"] = _profile(doc, base)
        if pin is not None:
            module, old, new = pin
            _require(_matches(new, _VERSION) and old != new, "replacement version")
            match = next((row for row in doc["modules"] if row["moduleId"] == module), None)
            _require(match is not None and match["version"] == old, "expected module version")
            receipt["original_profile_digest"] = receipt["profile_digest"]
            match["version"] = new
            receipt["profile_digest"] = _profile(doc, base)
    else:
        receipt["topological_order"] = _ordered_plan(doc, base, canon)
    wire = json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode() + b"\n"
    _require(len(wire) <= MAX_EXCHANGE_BYTES, "output size")
    receipt["output_sha256"] = sha256(wire).hexdigest()
    return {"wire": wire, "receipt": receipt}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Unified Aether SEF + CGP Vision Demo")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--exchange", choices=("cmsp", "sef"), help="read one JSON document from stdin")
    mode.add_argument("--check", action="store_true", help="verify all end-to-end invariants cleanly")
    parser.add_argument("--pin", nargs=3, metavar=("MODULE", "OLD", "NEW"),
                        help="change one exact CMSP version in the returned profile")
    args = parser.parse_args(argv)
    if args.pin and args.exchange != "cmsp":
        parser.error("--pin requires --exchange cmsp")
    if args.exchange:
        try:
            result = exchange(args.exchange, sys.stdin.buffer.read(MAX_EXCHANGE_BYTES + 1),
                              pin=tuple(args.pin) if args.pin else None)
        except (ValueError, RecursionError):
            print("Exchange refused: malformed or unsupported document", file=sys.stderr)
            return 65
        sys.stderr.write(json.dumps(result["receipt"], sort_keys=True) + "\n")
        sys.stdout.buffer.write(result["wire"])
        return 0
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
