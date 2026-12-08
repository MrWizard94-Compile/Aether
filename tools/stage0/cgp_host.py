#!/usr/bin/env python3
"""Zero-Rust, zero-Node host runtime for CGP-in-Aether (Phase C).

All CGP domain logic (slots, contract-refs, module manifests, CGP-PROJECT-PROFILE\0v1
fingerprints, v1->v2 save migrations, cgp.package-tree/1 hashing/DAG resolution,
swept-AABB continuous collision, and all 4 reference games) executes inside
verified `.aeth` bytecode (`cgp-foundations`, `cgp-packages`, `cgp-runtime`).
"""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import sys
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from forge_primitive import execute
from sef_host import SefAetherRuntime, _resolve_export
from verify_primitive import verified_program

CGP_MANIFESTS = (
    "stdlib-layer2.project.json",
    "cgp-foundations.project.json",
    "cgp-packages.project.json",
    "cgp-runtime.project.json",
)


class CgpHostError(ValueError):
    """Fail-closed CGP host refusal."""


class CgpAetherRuntime:
    """Thin Python Stage-0 shell delegating CGP semantics to verified .aeth artifacts."""

    def __init__(self, sef_runtime: SefAetherRuntime | None = None):
        self.base = sef_runtime if sef_runtime is not None else SefAetherRuntime()
        for rel in CGP_MANIFESTS:
            self.base.load_project(rel)

    def _call_foundations(self, op: str, body: str) -> str:
        return self.base.call_text("cgp-foundations.project.json", "dispatch_foundations", f"OP={op}\n{body}")

    def _call_packages(self, op: str, body: str) -> str:
        return self.base.call_text("cgp-packages.project.json", "dispatch_packages", f"OP={op}\n{body}")

    def _call_runtime(self, op: str, body: str) -> str:
        return self.base.call_text("cgp-runtime.project.json", "dispatch_runtime", f"OP={op}\n{body}")

    def validate_manifest(self, spec: dict[str, Any]) -> str:
        lines = "\n".join(f"{k}={v}" for k, v in spec.items())
        return self._call_foundations("validate_manifest", lines)

    def compute_profile_digest(self, profile: dict[str, Any]) -> str:
        identity = {
            "profileId": profile["profileId"],
            "modules": [{"moduleId": m["moduleId"], "version": m["version"]} for m in profile["modules"]],
        }
        canon_identity = self.base.validate_and_canonicalize_json(json.dumps(identity))
        res = self._call_foundations("profile_digest", canon_identity)
        if not res.startswith("sha256:"):
            raise CgpHostError(f"unexpected profile digest response: {res}")
        return res

    def migrate_save_v1_to_v2(self, module_id: str, payload_text: str, schema: str = "save.v1") -> dict[str, str]:
        body = f"schema={schema}\nmoduleId={module_id}\npayload={payload_text}"
        res = self._call_foundations("migrate_save", body)
        if not res.startswith("OK\n"):
            raise CgpHostError(res)
        out: dict[str, str] = {}
        for line in res.splitlines()[1:]:
            if "=" in line:
                k, v = line.split("=", 1)
                out[k] = v
        return out

    def hash_and_verify_package_tree(self, files: list[tuple[str, str]]) -> str:
        lines = [f"{path}|{len(content.encode('utf-8'))}|{content}" for path, content in sorted(files)]
        res = self._call_packages("hash_tree", "\n".join(lines))
        if not res.startswith("sha256:"):
            raise CgpHostError(res)
        return res

    def validate_package_descriptor(self, spec: dict[str, Any]) -> str:
        return self._call_packages("validate_descriptor", "\n".join(f"{k}={v}" for k, v in spec.items()))

    def resolve_package_dag(self, nodes: list[str], edges: list[tuple[str, str]]) -> list[str]:
        spec = "\n".join([*(f"N:{n}" for n in nodes), *(f"E:{a}|{b}" for a, b in edges)])
        res = self._call_packages("resolve_dag", spec)
        if not res.startswith("OK\n"):
            raise CgpHostError(res)
        return res.splitlines()[1:]

    def seal_export(self, profile_digest: str, tree_digest: str, order: list[str]) -> str:
        spec = f"profile={profile_digest}\ntree={tree_digest}\norder={','.join(order)}"
        res = self._call_packages("seal_export", spec)
        if not res.startswith("SEALED:sha256:"):
            raise CgpHostError(res)
        return res

    def validate_scene(self, spec: dict[str, Any]) -> str:
        return self._call_runtime("validate_scene", "\n".join(f"{k}={v}" for k, v in spec.items()))

    def step_swept_aabb(self, spec: dict[str, Any]) -> dict[str, str]:
        res = self._call_runtime("swept_aabb", "\n".join(f"{k}={v}" for k, v in spec.items()))
        if not res.startswith("OK\n"):
            raise CgpHostError(res)
        out: dict[str, str] = {}
        for line in res.splitlines()[1:]:
            if "=" in line:
                k, v = line.split("=", 1)
                out[k] = v
        return out

    def play_game(self, game_id: str, moves_or_steps: str) -> dict[str, str]:
        op_map = {
            "drill": "play_drill",
            "lantern": "play_lantern",
            "moor": "play_moor",
            "relay": "play_relay",
        }
        if game_id not in op_map:
            raise CgpHostError(f"unknown CGP reference game: {game_id!r}")
        res = self._call_runtime(op_map[game_id], moves_or_steps)
        if res.startswith("ERR:"):
            raise CgpHostError(res)
        parsed: dict[str, str] = {}
        for line in res.splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                parsed[k] = v
        return parsed

    def activate_guest_resource(
        self,
        artifact_bytes: bytes,
        *,
        entry: str = "main",
        arg: str | None = None,
        fuel: int = 10_000_000,
        work: int = 16 * 1024 * 1024,
    ) -> dict[str, Any]:
        """Cross-platform verified AETH guest resource activation (replaces Node/Wasm isolation)."""
        art_sha = sha256(artifact_bytes).hexdigest()
        weaves, names, _ = verified_program(
            artifact_bytes,
            atlas_ports=False,
            text_input_port=False,
            record_values=False,
            arena_buffers=False,
        )
        idx = _resolve_export(names, entry)
        args = (arg,) if arg is not None else ()
        result, _ = execute(weaves, idx, args, fuel=fuel, work=work)
        return {
            "status": "ACTIVE",
            "runtime": "aether-v11",
            "artifact_sha256": art_sha,
            "entry": entry,
            "result": result,
        }
