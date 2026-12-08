#!/usr/bin/env python3
"""Zero-Rust thin host runtime and 3-era MCP stdio adapter for SEF-in-Aether (Phase C2).

All domain contracts, capability policies, DAG validation, state scheduling,
SHA-256 digests, and Phase 3 write-envelope / checkpoint / Class-C guest checks
execute inside verified `.aeth` bytecode (`stdlib-layer2`, `sef-core`, `sef-engine`).
This host enforces delimiter-safe scalar-length framing, bounded symlink-free
file reads, exclusive lockfile + CSPRNG temp-file writes, and bounded Stage-0 VM
execution.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
from typing import Any

try:
    import fcntl  # type: ignore
except ImportError:
    fcntl = None  # type: ignore

try:
    import msvcrt  # type: ignore
except ImportError:
    msvcrt = None  # type: ignore

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from aeth11 import ProfileError
from aether_zero import ROOT, SEED_PATH, ZeroCliError, build_project_catalog, has_record_decls
from forge_primitive import bounded_read, execute, forge
from verify_primitive import verified_program

SUPPORTED_MCP_PROTOCOLS = ("2026-07-28", "2025-11-25", "2025-06-18")
SERVER_INFO = {"name": "aether-sef-host", "version": "1.1.0"}
MAX_LINE_BYTES = 16 * 1024
MAX_RESULT_BYTES = 96 * 1024
MAX_WRITE_ENVELOPE_BYTES = 65_536
MAX_CLI_JSON_BYTES = 98_304
EMPTY_SHA256 = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
CLASS_C_DEFAULT_FUEL = 25_000_000
CLASS_C_DEFAULT_WORK = 16 * 1024 * 1024
CLASS_C_MAX_FUEL = 50_000_000
CLASS_C_MAX_WORK = 64 * 1024 * 1024
FORBIDDEN_HEADER_CHARS = ("\n", "\r", "\0", "=", "|")


class SefHostError(ValueError):
    """Fail-closed SEF host refusal."""


def _default_cache_dir() -> Path:
    return Path(tempfile.gettempdir()) / "aether-stage0-cache"


def _resolve_export(names: dict[str, int], suffix: str) -> int:
    if suffix in names:
        return names[suffix]
    matches = [idx for key, idx in names.items() if key.endswith("_" + suffix)]
    if len(matches) == 1:
        return matches[0]
    raise SefHostError(f"cannot resolve unique export weave for {suffix!r}: {sorted(names)}")


def _validate_header_val(field_name: str, value: Any) -> str:
    text = str(value)
    for bad in FORBIDDEN_HEADER_CHARS:
        if bad in text:
            raise SefHostError(f"REFUSED:framing_delimiter_injection:{field_name}")
    return text


def _bounded_read_bytes(path: Path, max_bytes: int) -> tuple[bytes, tuple[int, int, int]]:
    if path.is_symlink():
        raise SefHostError("REFUSED:symlink_prohibited")
    st = os.lstat(path)
    if stat.S_ISLNK(st.st_mode):
        raise SefHostError("REFUSED:symlink_prohibited")
    if not stat.S_ISREG(st.st_mode):
        raise SefHostError("REFUSED:non_regular_file")
    if st.st_size > max_bytes:
        raise SefHostError("REFUSED:file_size_exceeded")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    fd = os.open(path, flags)
    try:
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = os.read(fd, max_bytes - total + 1)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise SefHostError("REFUSED:file_size_exceeded")
            chunks.append(chunk)
        return b"".join(chunks), (st.st_size, st.st_mtime_ns, st.st_ino)
    finally:
        os.close(fd)


def _open_and_lock_existing(path: Path, max_bytes: int) -> tuple[int, bytes, tuple[int, int, int], int]:
    """Open regular target without following symlinks and acquire an OS non-blocking lock."""
    if path.is_symlink():
        raise SefHostError("REFUSED:symlink_prohibited")
    st_l = os.lstat(path)
    if stat.S_ISLNK(st_l.st_mode):
        raise SefHostError("REFUSED:symlink_prohibited")
    if not stat.S_ISREG(st_l.st_mode):
        raise SefHostError("REFUSED:non_regular_file")
    if st_l.st_size > max_bytes:
        raise SefHostError("REFUSED:file_size_exceeded")
    base_flags = os.O_RDWR if msvcrt is not None else os.O_RDONLY
    flags = base_flags | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    fd = os.open(path, flags)
    lock_len = max(1, min(max_bytes, max(1, st_l.st_size)))
    try:
        if fcntl is not None:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise SefHostError("REFUSED:concurrent_write_conflict") from exc
        elif msvcrt is not None:
            try:
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_NBLCK, lock_len)
            except OSError as exc:
                raise SefHostError("REFUSED:concurrent_write_conflict") from exc
        st_fd = os.fstat(fd)
        if not stat.S_ISREG(st_fd.st_mode) or (st_fd.st_size, st_fd.st_ino) != (st_l.st_size, st_l.st_ino):
            raise SefHostError("REFUSED:concurrent_modification_conflict")
        if st_fd.st_size > max_bytes:
            raise SefHostError("REFUSED:file_size_exceeded")
        os.lseek(fd, 0, os.SEEK_SET)
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = os.read(fd, max_bytes - total + 1)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise SefHostError("REFUSED:file_size_exceeded")
            chunks.append(chunk)
        return fd, b"".join(chunks), (st_l.st_size, st_l.st_mtime_ns, st_l.st_ino), lock_len
    except Exception:
        os.close(fd)
        raise


def _unlock_and_close_target(fd: int | None, lock_len: int) -> None:
    if fd is None:
        return
    try:
        if fcntl is not None:
            fcntl.flock(fd, fcntl.LOCK_UN)
        elif msvcrt is not None:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, lock_len)
    except OSError:
        pass
    finally:
        os.close(fd)


def _check_no_symlinks_under(root_resolved: Path, rel_path: str) -> Path:
    cur = root_resolved
    parts = Path(rel_path).parts
    for part in parts:
        cur = cur / part
        if cur.exists() and cur.is_symlink():
            raise SefHostError("REFUSED:symlink_prohibited")
    dest = (root_resolved / rel_path).resolve(strict=False)
    try:
        dest.relative_to(root_resolved)
    except ValueError as exc:
        raise SefHostError(f"REFUSED:path_escape_prohibited:{dest}") from exc
    return dest


class SefAetherRuntime:
    """Loads/caches compiled SEF + stdlib-layer2 .aeth artifacts and invokes verified weaves."""

    def __init__(self, cache_dir: Path | None = None):
        self.cache_dir = cache_dir if cache_dir is not None else _default_cache_dir()
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._programs: dict[str, tuple[tuple, dict[str, int], bytes]] = {}

    def load_project(self, manifest_rel: str) -> tuple[tuple, dict[str, int], bytes]:
        if manifest_rel in self._programs:
            return self._programs[manifest_rel]
        manifest = ROOT / manifest_rel
        doc, catalog, _, units = build_project_catalog(manifest)
        use_records = has_record_decls(units)
        seed = bounded_read(SEED_PATH)
        key = sha256(seed + b"\0" + catalog).hexdigest()[:16]
        cached = self.cache_dir / f"{doc['name']}.{key}.aeth"
        if cached.is_file():
            artifact = cached.read_bytes()
        else:
            artifact = forge(
                seed,
                catalog,
                modules=True,
                record_values_output=use_records,
                fuel=250_000_000,
                work=256 * 1024**3,
            )
            fd, tmp_name = tempfile.mkstemp(prefix=f".{doc['name']}.{key}.", suffix=".tmp", dir=self.cache_dir)
            tmp_path = Path(tmp_name)
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(artifact)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(tmp_path, cached)
            finally:
                if tmp_path.exists():
                    tmp_path.unlink(missing_ok=True)
        weaves, names, _ = verified_program(artifact, record_values=use_records)
        loaded = (weaves, names, artifact)
        self._programs[manifest_rel] = loaded
        return loaded

    def call_text(self, manifest_rel: str, export_name: str, arg: str | None = None) -> str:
        weaves, names, _ = self.load_project(manifest_rel)
        idx = _resolve_export(names, export_name)
        args = (arg,) if arg is not None else ()
        res, _ = execute(weaves, idx, args, fuel=100_000_000, work=64 * 1024 * 1024)
        if not isinstance(res, str):
            raise SefHostError(f"{export_name} did not return Text: {res!r}")
        return res

    def validate_and_canonicalize_json(self, raw_json: str, max_depth: int = 16) -> str:
        weaves, names, _ = self.load_project("stdlib-layer2.project.json")
        idx = _resolve_export(names, "canonicalize_json")
        res, _ = execute(weaves, idx, (raw_json,), fuel=100_000_000, work=64 * 1024 * 1024)
        if not isinstance(res, str):
            raise SefHostError("canonicalize_json returned non-Text")
        if res.startswith("ERR:"):
            raise SefHostError(res)
        if max_depth != 16:
            v_idx = _resolve_export(names, "validate_json")
            v_res, _ = execute(
                weaves, v_idx, (raw_json, max_depth), fuel=100_000_000, work=64 * 1024 * 1024
            )
            if v_res != "OK":
                raise SefHostError(str(v_res))
        return res

    def check_forbidden_keys_in_obj(self, obj: Any) -> str:
        keys: list[str] = []

        def walk(node: Any) -> None:
            if isinstance(node, dict):
                for k, v in node.items():
                    ks = str(k)
                    if "\n" in ks or "\r" in ks or "\0" in ks:
                        raise SefHostError("REFUSED:framing_delimiter_injection:json_key")
                    keys.append(ks)
                    walk(v)
            elif isinstance(node, list):
                for item in node:
                    walk(item)

        walk(obj)
        payload = "OP=check_keys\n" + "\n".join(keys)
        return self.call_text("sef-core.project.json", "dispatch_core", payload)

    def evaluate_policy(self, *, mode: str, capability: str, trust_class: str, target: str) -> str:
        spec = (
            "OP=evaluate_policy\n"
            f"mode={_validate_header_val('mode', mode)}\n"
            f"capability={_validate_header_val('capability', capability)}\n"
            f"trust_class={_validate_header_val('trust_class', trust_class)}\n"
            f"target={_validate_header_val('target', target)}\n"
        )
        return self.call_text("sef-core.project.json", "dispatch_core", spec)

    def validate_descriptor(self, spec: dict[str, Any]) -> str:
        lines = ["OP=validate_descriptor"] + [
            f"{_validate_header_val('key', k)}={_validate_header_val(str(k), v)}"
            for k, v in spec.items()
        ]
        return self.call_text("sef-core.project.json", "dispatch_core", "\n".join(lines))

    def compile_declarative_plan(self, raw_json: str) -> dict[str, Any]:
        try:
            canon = self.validate_and_canonicalize_json(raw_json, max_depth=14)
            doc = json.loads(canon)
            key_check = self.check_forbidden_keys_in_obj(doc)
        except SefHostError as exc:
            return {"status": "REFUSED", "code": str(exc)}
        if key_check != "OK":
            return {"status": "REFUSED", "code": key_check, "canon": canon}
        target = (doc.get("allowed_targets") or ["invalid"])[0]
        caps = doc.get("requested_capabilities") or []
        try:
            for cap in caps:
                pol = self.evaluate_policy(
                    mode="stage2_readonly",
                    capability=str(cap),
                    trust_class="class_a_trusted_in_process",
                    target=str(target),
                )
                if pol != "OK":
                    return {"status": "REFUSED", "code": pol}
            lines = [
                "OP=compile_plan",
                f"schema={_validate_header_val('schema', doc.get('schema', ''))}",
                f"plan_id={_validate_header_val('plan_id', doc.get('plan_id', ''))}",
            ]
            for step in doc.get("steps", []):
                sid = _validate_header_val("step_id", step.get("step_id", ""))
                oid = _validate_header_val("operation_id", step.get("operation_id", ""))
                over = _validate_header_val("operation_version", step.get("operation_version", ""))
                deps_list = [_validate_header_val("depends_on", d) for d in step.get("depends_on", [])]
                if any("," in d for d in deps_list):
                    raise SefHostError("REFUSED:framing_delimiter_injection:depends_on")
                lines.append(f"step={sid}|{oid}|{over}|{','.join(deps_list)}")
        except SefHostError as exc:
            return {"status": "REFUSED", "code": str(exc)}
        plan_res = self.call_text("sef-engine.project.json", "dispatch_engine", "\n".join(lines))
        if plan_res.startswith("ERR:"):
            return {"status": "REFUSED", "code": plan_res}
        order = plan_res.splitlines()[1:]
        digest = sha256(canon.encode("utf-8")).hexdigest()
        return {
            "status": "VALIDATED",
            "plan_id": doc.get("plan_id"),
            "plan_digest": digest,
            "topological_order": order,
        }

    def verify_write_envelope(
        self, envelope: dict[str, Any], *, apply_root: Path | None = None
    ) -> dict[str, Any]:
        try:
            target_root = _validate_header_val("target_root", envelope.get("target_root", ""))
            schema = _validate_header_val("schema", envelope.get("schema", ""))
            rel_path = _validate_header_val("rel_path", envelope.get("rel_path", ""))
            expected_base = _validate_header_val("expected_base_sha256", envelope.get("expected_base_sha256", ""))
        except SefHostError as exc:
            return {"status": "REFUSED", "reason": str(exc)}
        pol = self.evaluate_policy(
            mode="phase3_governed",
            capability="phase3.write_envelope",
            trust_class="class_a_trusted_in_process",
            target=target_root,
        )
        if pol != "OK":
            return {"status": "REFUSED", "reason": pol}
        proposed = envelope.get("proposed_content", "")
        if not isinstance(proposed, str):
            return {"status": "REFUSED", "reason": "REFUSED:invalid_proposed_content"}
        spec = (
            "OP=verify_write_envelope\n"
            f"schema={schema}\n"
            f"target_root={target_root}\n"
            f"rel_path={rel_path}\n"
            f"expected_base_sha256={expected_base}\n"
            f"content_len={len(proposed)}\n"
            f"{proposed}"
        )
        res = self.call_text("sef-core.project.json", "dispatch_core", spec)
        if not res.startswith("OK:"):
            return {"status": "REFUSED", "reason": res}
        proposed_sha = res[3:]
        if apply_root is None:
            return {"status": "OK", "proposed_sha256": proposed_sha, "applied": False}

        root_resolved = apply_root.resolve(strict=True)
        try:
            dest = _check_no_symlinks_under(root_resolved, rel_path)
        except SefHostError as exc:
            return {"status": "REFUSED", "reason": str(exc)}

        raw_bytes = proposed.encode("utf-8")
        dest.parent.mkdir(parents=True, exist_ok=True)
        if expected_base == EMPTY_SHA256:
            if dest.exists():
                try:
                    existing, _ = _bounded_read_bytes(dest, MAX_WRITE_ENVELOPE_BYTES)
                    obs = sha256(existing).hexdigest()
                except SefHostError as exc:
                    return {"status": "REFUSED", "reason": str(exc)}
                return {"status": "REFUSED", "reason": "REFUSED:stale_base_sha256", "observed_sha256": obs}
            try:
                fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            except FileExistsError:
                return {"status": "REFUSED", "reason": "REFUSED:concurrent_modification_conflict"}
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(raw_bytes)
                    handle.flush()
                    os.fsync(handle.fileno())
            except Exception as exc:
                dest.unlink(missing_ok=True)
                return {"status": "REFUSED", "reason": f"REFUSED:write_io_error:{exc}"}
            written_bytes, _ = _bounded_read_bytes(dest, MAX_WRITE_ENVELOPE_BYTES)
            written_sha = sha256(written_bytes).hexdigest()
            return {"status": "OK", "proposed_sha256": proposed_sha, "written_sha256": written_sha, "applied": True}

        if not dest.exists():
            return {"status": "REFUSED", "reason": "REFUSED:stale_base_sha256", "observed_sha256": EMPTY_SHA256}

        lock_path = dest.parent / f".{dest.name}.wpai.lock"
        try:
            lock_fd = os.open(lock_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            return {"status": "REFUSED", "reason": "REFUSED:concurrent_write_conflict"}
        os.close(lock_fd)
        tmp_path: Path | None = None
        target_fd: int | None = None
        lock_len = 1
        try:
            target_fd, current_bytes, snap_before, lock_len = _open_and_lock_existing(dest, MAX_WRITE_ENVELOPE_BYTES)
            current_sha = sha256(current_bytes).hexdigest()
            if current_sha != expected_base:
                return {
                    "status": "REFUSED",
                    "reason": "REFUSED:stale_base_sha256",
                    "observed_sha256": current_sha,
                }
            tmp_fd, tmp_name = tempfile.mkstemp(prefix=f".{dest.name}.", suffix=".tmp", dir=dest.parent)
            tmp_path = Path(tmp_name)
            with os.fdopen(tmp_fd, "wb") as handle:
                handle.write(raw_bytes)
                handle.flush()
                os.fsync(handle.fileno())
            st_now = os.lstat(dest)
            if (st_now.st_size, st_now.st_mtime_ns, st_now.st_ino) != snap_before:
                return {"status": "REFUSED", "reason": "REFUSED:concurrent_modification_conflict"}
            if os.name == "nt":
                _unlock_and_close_target(target_fd, lock_len)
                target_fd = None
                st_pre = os.lstat(dest)
                if (st_pre.st_size, st_pre.st_mtime_ns, st_pre.st_ino) != snap_before:
                    return {"status": "REFUSED", "reason": "REFUSED:concurrent_modification_conflict"}
            os.replace(tmp_path, dest)
            tmp_path = None
            _unlock_and_close_target(target_fd, lock_len)
            target_fd = None
            written_bytes, _ = _bounded_read_bytes(dest, MAX_WRITE_ENVELOPE_BYTES)
            written_sha = sha256(written_bytes).hexdigest()
            return {"status": "OK", "proposed_sha256": proposed_sha, "written_sha256": written_sha, "applied": True}
        except SefHostError as exc:
            return {"status": "REFUSED", "reason": str(exc)}
        finally:
            _unlock_and_close_target(target_fd, lock_len)
            if tmp_path is not None and tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            lock_path.unlink(missing_ok=True)

    def create_checkpoint(self, ck: dict[str, Any]) -> dict[str, Any]:
        try:
            payload = ck.get("state_payload", "")
            if not isinstance(payload, str):
                return {"status": "REFUSED", "reason": "REFUSED:invalid_state_payload"}
            spec = "\n".join(
                [
                    "OP=create_checkpoint",
                    f"schema={_validate_header_val('schema', ck.get('schema', ''))}",
                    f"run_id={_validate_header_val('run_id', ck.get('run_id', ''))}",
                    f"run_state={_validate_header_val('run_state', ck.get('run_state', ''))}",
                    f"step_state={_validate_header_val('step_state', ck.get('step_state', ''))}",
                    f"content_len={len(payload)}",
                    payload,
                ]
            )
        except SefHostError as exc:
            return {"status": "REFUSED", "reason": str(exc)}
        res = self.call_text("sef-core.project.json", "dispatch_core", spec)
        if not res.startswith("OK:"):
            return {"status": "REFUSED", "reason": res}
        return {"status": "OK", "checkpoint_sha256": res[3:]}

    def verify_checkpoint(self, ck: dict[str, Any]) -> dict[str, Any]:
        try:
            payload = ck.get("state_payload", "")
            if not isinstance(payload, str):
                return {"status": "REFUSED", "reason": "REFUSED:invalid_state_payload"}
            spec = "\n".join(
                [
                    "OP=verify_checkpoint",
                    f"schema={_validate_header_val('schema', ck.get('schema', ''))}",
                    f"run_id={_validate_header_val('run_id', ck.get('run_id', ''))}",
                    f"run_state={_validate_header_val('run_state', ck.get('run_state', ''))}",
                    f"step_state={_validate_header_val('step_state', ck.get('step_state', ''))}",
                    f"checkpoint_sha256={_validate_header_val('checkpoint_sha256', ck.get('checkpoint_sha256', ''))}",
                    f"content_len={len(payload)}",
                    payload,
                ]
            )
        except SefHostError as exc:
            return {"status": "REFUSED", "reason": str(exc)}
        res = self.call_text("sef-core.project.json", "dispatch_core", spec)
        if not res.startswith("OK:"):
            return {"status": "REFUSED", "reason": res}
        return {"status": "OK", "checkpoint_sha256": res[3:]}

    def run_class_c_guest(
        self,
        spec: dict[str, Any],
        artifact_bytes: bytes,
        guest_arg: str | None = None,
    ) -> dict[str, Any]:
        art_sha = sha256(artifact_bytes).hexdigest()
        fuel = int(spec.get("fuel_limit", CLASS_C_DEFAULT_FUEL))
        work = int(spec.get("work_limit", CLASS_C_DEFAULT_WORK))
        if fuel <= 0 or fuel > CLASS_C_MAX_FUEL or work <= 0 or work > CLASS_C_MAX_WORK:
            return {"status": "REFUSED", "reason": "REFUSED:budget_out_of_bounds"}
        try:
            trust_class = _validate_header_val("trust_class", spec.get("trust_class", ""))
            target = _validate_header_val("target", spec.get("target", "guest_sandbox"))
            schema = _validate_header_val("schema", spec.get("schema", ""))
            art_hash_spec = _validate_header_val("artifact_sha256", spec.get("artifact_sha256", ""))
            entry = _validate_header_val("entry", spec.get("entry", ""))
            esc = _validate_header_val("allow_host_escapes", str(spec.get("allow_host_escapes", True)).lower())
        except SefHostError as exc:
            return {"status": "REFUSED", "reason": str(exc)}

        pol = self.evaluate_policy(
            mode="phase3_governed",
            capability="phase3.class_c_guest",
            trust_class=trust_class,
            target=target,
        )
        if pol != "OK":
            return {"status": "REFUSED", "reason": pol}
        core_spec = "\n".join(
            [
                "OP=verify_class_c_guest",
                f"schema={schema}",
                f"trust_class={trust_class}",
                f"artifact_sha256={art_hash_spec}",
                f"entry={entry}",
                f"allow_host_escapes={esc}",
                "fuel_capped=true",
                "work_capped=true",
            ]
        )
        core_res = self.call_text("sef-core.project.json", "dispatch_core", core_spec)
        if not core_res.startswith("OK:"):
            return {"status": "REFUSED", "reason": core_res}
        if art_sha != art_hash_spec:
            return {"status": "REFUSED", "reason": "REFUSED:artifact_sha256_mismatch"}
        try:
            weaves, names, _ = verified_program(
                artifact_bytes,
                atlas_ports=False,
                text_input_port=False,
                record_values=False,
                arena_buffers=False,
            )
            idx = _resolve_export(names, entry)
            args = (guest_arg,) if guest_arg is not None else ()
            result, _ = execute(weaves, idx, args, fuel=fuel, work=work)
        except Exception as exc:
            return {"status": "REFUSED", "reason": f"REFUSED:guest_vm_error:{exc}"}
        return {
            "status": "OK",
            "envelope_sha256": core_res[3:],
            "artifact_sha256": art_sha,
            "result": result,
        }

    def list_catalog(self) -> list[dict[str, str]]:
        raw = self.call_text("sef-engine.project.json", "dispatch_engine", "OP=catalog\n")
        items = []
        for line in raw.splitlines():
            parts = line.split("|")
            if len(parts) == 4:
                items.append(
                    {
                        "name": parts[0],
                        "workflow_id": parts[1],
                        "version": parts[2],
                        "contract": parts[3],
                    }
                )
        return items


def handle_mcp_request(runtime: SefAetherRuntime, msg: dict[str, Any]) -> dict[str, Any] | None:
    req_id = msg.get("id")
    method = msg.get("method", "")
    params = msg.get("params") or {}
    if method == "initialize":
        client_ver = params.get("protocolVersion", SUPPORTED_MCP_PROTOCOLS[0])
        negotiated = client_ver if client_ver in SUPPORTED_MCP_PROTOCOLS else SUPPORTED_MCP_PROTOCOLS[0]
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": negotiated,
                "serverInfo": SERVER_INFO,
                "capabilities": {"tools": {"listChanged": False}},
            },
        }
    if method == "notifications/initialized":
        return None
    if method == "tools/list":
        tools = [
            {
                "name": item["name"],
                "description": f"{item['workflow_id']}@{item['version']} ({item['contract']})",
                "inputSchema": {"type": "object"},
            }
            for item in runtime.list_catalog()
        ]
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": tools}}
    if method == "tools/call":
        name = params.get("name", "")
        arguments = params.get("arguments") or {}
        if name == "declarative_plan_v1":
            out = runtime.compile_declarative_plan(json.dumps(arguments))
        elif name == "write_envelope_v1":
            out = runtime.verify_write_envelope(arguments)
        elif name == "checkpoint_v1":
            out = (
                runtime.verify_checkpoint(arguments)
                if "checkpoint_sha256" in arguments
                else runtime.create_checkpoint(arguments)
            )
        elif name in ("repo_health_v1", "release_integrity_v1"):
            op = "OP=project_w1" if name == "repo_health_v1" else "OP=project_w2"
            try:
                rs = _validate_header_val("run_state", arguments.get("run_state", "SUCCEEDED"))
                rc = _validate_header_val("refusal_code", arguments.get("refusal_code", ""))
                status_txt = runtime.call_text(
                    "sef-engine.project.json", "dispatch_engine", f"{op}\nrun_state={rs}\nrefusal_code={rc}\n"
                )
                contract = "wpai.repo_health.v1" if name == "repo_health_v1" else "wpai.release_integrity.v1"
                out = {"contract": contract, "status": status_txt}
            except SefHostError as exc:
                out = {"status": "REFUSED", "reason": str(exc)}
        else:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Unknown tool: {name}"},
            }
        text_payload = json.dumps(out, sort_keys=True)
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "content": [{"type": "text", "text": text_payload}],
                "structuredContent": out,
                "isError": out.get("status") == "REFUSED",
            },
        }
    if req_id is None:
        return None
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def serve_mcp(runtime: SefAetherRuntime) -> int:
    while True:
        raw = sys.stdin.buffer.readline(MAX_LINE_BYTES + 1)
        if not raw:
            break
        if len(raw) > MAX_LINE_BYTES:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Line exceeds 16 KiB"}}
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
            continue
        line = raw.decode("utf-8", errors="replace").strip()
        if not line:
            continue
        msg = json.loads(line)
        resp = handle_mcp_request(runtime, msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="SEF-in-Aether zero-Rust host")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check", help="verify and print SEF-in-Aether catalog")
    p_plan = sub.add_parser("plan", help="validate a declarative plan JSON file via Aether")
    p_plan.add_argument("plan_json", type=Path)
    p_run = sub.add_parser("run", help="run a verified Phase-3 write-envelope JSON file")
    p_run.add_argument("envelope_json", type=Path)
    p_run.add_argument("--apply-root", type=Path, default=None)
    sub.add_parser("mcp", help="run 3-era MCP stdio server")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    runtime = SefAetherRuntime()
    if args.cmd == "check":
        print(json.dumps({"status": "OK", "catalog": runtime.list_catalog()}, indent=2))
        return 0
    if args.cmd == "plan":
        raw_bytes, _ = _bounded_read_bytes(args.plan_json, MAX_CLI_JSON_BYTES)
        res = runtime.compile_declarative_plan(raw_bytes.decode("utf-8"))
        print(json.dumps(res, indent=2))
        return 0 if res.get("status") == "VALIDATED" else 1
    if args.cmd == "run":
        raw_bytes, _ = _bounded_read_bytes(args.envelope_json, MAX_CLI_JSON_BYTES)
        doc = json.loads(raw_bytes.decode("utf-8"))
        res = runtime.verify_write_envelope(doc, apply_root=args.apply_root)
        print(json.dumps(res, indent=2))
        return 0 if res.get("status") == "OK" else 1
    if args.cmd == "mcp":
        return serve_mcp(runtime)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
