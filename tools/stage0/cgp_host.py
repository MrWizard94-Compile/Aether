#!/usr/bin/env python3
"""Zero-Rust, zero-Node host runtime for CMSP-in-Aether (Phase C2).

All CMSP domain logic (slots, contract-refs, module manifests, CGP-PROJECT-PROFILE\0v1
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
from sef_host import SefAetherRuntime, _validate_header_val, _resolve_export
from verify_primitive import verified_program

CGP_MANIFESTS = (
    "stdlib-layer2.project.json",
    "cgp-foundations.project.json",
    "cgp-packages.project.json",
    "cgp-runtime.project.json",
)


class CgpHostError(ValueError):
    """Fail-closed CMSP host refusal."""


class CgpAetherRuntime:
    """Thin Python Stage-0 shell delegating CMSP semantics to verified .aeth artifacts."""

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
        lines = "\n".join(
            f"{_validate_header_val('key', k)}={_validate_header_val(str(k), v)}"
            for k, v in spec.items()
        )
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
        try:
            s_val = _validate_header_val("schema", schema)
            m_val = _validate_header_val("moduleId", module_id)
        except Exception as exc:
            raise CgpHostError(str(exc)) from exc
        body = f"schema={s_val}\nmoduleId={m_val}\ncontent_len={len(payload_text)}\n{payload_text}"
        res = self._call_foundations("migrate_save", body)
        if not res.startswith("OK\n"):
            raise CgpHostError(res)
        header_end = 0
        lines_seen = 0
        out: dict[str, str] = {}
        idx = 3  # skip "OK\n"
        while lines_seen < 5:
            nl = res.find("\n", idx)
            if nl < 0:
                raise CgpHostError("ERR:save.malformed_response")
            line = res[idx:nl]
            if "=" not in line:
                raise CgpHostError("ERR:save.malformed_response")
            k, v = line.split("=", 1)
            out[k] = v
            idx = nl + 1
            lines_seen += 1
        out["payload"] = res[idx:]
        return out

    def hash_and_verify_package_tree(self, files: list[tuple[str, str | bytes]]) -> str:
        if not files:
            raise CgpHostError("ERR:package.empty_tree")
        lines: list[str] = []
        for path, content in sorted(files, key=lambda item: item[0]):
            try:
                safe_path = _validate_header_val("package_path", path)
            except Exception as exc:
                raise CgpHostError(str(exc)) from exc
            if isinstance(content, str):
                raw = content.encode("utf-8")
            elif isinstance(content, (bytes, bytearray)):
                raw = bytes(content)
            else:
                raise CgpHostError(f"unsupported package file payload type: {type(content).__name__}")
            lines.append(f"path={safe_path}\nbytes_len={len(raw)}\nhex={raw.hex()}")
        res = self._call_packages("hash_tree", "\n".join(lines))
        if not res.startswith("sha256:"):
            raise CgpHostError(res)
        return res

    def validate_package_descriptor(self, spec: dict[str, Any]) -> str:
        lines = "\n".join(
            f"{_validate_header_val('key', k)}={_validate_header_val(str(k), v)}"
            for k, v in spec.items()
        )
        return self._call_packages("validate_descriptor", lines)

    def resolve_package_dag(self, nodes: list[str], edges: list[tuple[str, str]]) -> list[str]:
        node_lines = [f"N:{_validate_header_val('node', n)}" for n in nodes]
        edge_lines = [
            f"E:{_validate_header_val('edge_from', a)}|{_validate_header_val('edge_to', b)}"
            for a, b in edges
        ]
        res = self._call_packages("resolve_dag", "\n".join([*node_lines, *edge_lines]))
        if not res.startswith("OK\n"):
            raise CgpHostError(res)
        return res.splitlines()[1:]

    def seal_export(self, profile_digest: str, tree_digest: str, order: list[str]) -> str:
        p = _validate_header_val("profile", profile_digest)
        t = _validate_header_val("tree", tree_digest)
        o = ",".join(_validate_header_val("order", item) for item in order)
        spec = f"profile={p}\ntree={t}\norder={o}"
        res = self._call_packages("seal_export", spec)
        if not res.startswith("SEALED:sha256:"):
            raise CgpHostError(res)
        return res

    def validate_scene(self, spec: dict[str, Any]) -> str:
        lines = "\n".join(
            f"{_validate_header_val('key', k)}={_validate_header_val(str(k), v)}"
            for k, v in spec.items()
        )
        return self._call_runtime("validate_scene", lines)

    def step_swept_aabb(self, spec: dict[str, Any]) -> dict[str, str]:
        lines = "\n".join(
            f"{_validate_header_val('key', k)}={_validate_header_val(str(k), v)}"
            for k, v in spec.items()
        )
        res = self._call_runtime("swept_aabb", lines)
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
            raise CgpHostError(f"unknown CMSP reference game: {game_id!r}")
        res = self._call_runtime(op_map[game_id], _validate_header_val("moves", moves_or_steps))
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
