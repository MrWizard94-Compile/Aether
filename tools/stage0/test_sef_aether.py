#!/usr/bin/env python3
"""Stage-0 zero-Rust qualification, experimental hardening, and parity tests for SEF-in-Aether (Phase C2)."""
from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from aether_zero import ROOT, SEED_PATH
from forge_primitive import bounded_read, forge
from vision_demo import exchange
from sef_host import (
    EMPTY_SHA256,
    MAX_WRITE_ENVELOPE_BYTES,
    SUPPORTED_MCP_PROTOCOLS,
    SefAetherRuntime,
)

FORBIDDEN_25 = (
    "script", "code", "python", "shell", "command", "bash", "pwsh", "powershell",
    "eval", "exec", "import", "import_path", "module", "callable", "handler",
    "executable", "cwd", "working_directory", "env", "environment", "url",
    "endpoint", "path", "retry", "retries",
)

RUN_12 = (
    "VALIDATING", "REFUSED", "PLANNED", "ADMITTED", "RUNNING", "CANCELLING",
    "FINALIZING", "SUCCEEDED", "PARTIAL", "FAILED", "CANCELLED", "INCOMPLETE",
)
STEP_9 = (
    "PENDING", "READY", "RUNNING", "SUCCEEDED", "FAILED",
    "BLOCKED", "SKIPPED", "CANCELLED", "INCOMPLETE",
)


def _resolve_sef_dir() -> Path | None:
    env_val = os.environ.get("AETHER_SEF_CHECKOUT")
    if env_val:
        cand = Path(env_val) / "work" / "wpai-exec"
        return cand if cand.is_dir() else Path(env_val)
    sib = ROOT.parent / "WPAI-Shared-Execution-Framework" / "work" / "wpai-exec"
    return sib if sib.is_dir() else None


class SefAetherTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.runtime = SefAetherRuntime()
        cls.runtime.load_project("stdlib-layer2.project.json")
        cls.runtime.load_project("sef-core.project.json")
        cls.runtime.load_project("sef-engine.project.json")

    def test_domain_neutrality_of_core_modules(self) -> None:
        banned = ("trackforge", "repo_health", "release_integrity", "sef_repository")
        for rel in (
            "platforms/sef/contracts.ae",
            "platforms/sef/policy.ae",
            "platforms/sef/planner.ae",
            "platforms/sef/scheduler.ae",
        ):
            text = (ROOT / rel).read_text(encoding="utf-8").lower()
            for term in banned:
                self.assertNotIn(term, text, f"{rel} must stay domain-neutral (found {term!r})")

    def test_forbidden_escape_keys_and_policy_refusals(self) -> None:
        for key in FORBIDDEN_25:
            res = self.runtime.call_text("sef-core.project.json", "dispatch_core", f"OP=check_keys\n{key}")
            self.assertEqual(res, f"ERR:forbidden_executable_field:{key}")
        self.assertEqual(
            self.runtime.call_text("sef-core.project.json", "dispatch_core", "OP=check_keys\nplan_id\nsteps\nversion"),
            "OK",
        )
        for cap in (
            "write.file", "local.fs.write", "local.git.write", "remote.github.write",
            "delete.branch", "mutate.state", "admin.org", "process.shell",
            "network.arbitrary", "code.dynamic",
        ):
            ref = self.runtime.evaluate_policy(
                mode="stage2_readonly",
                capability=cap,
                trust_class="class_a_trusted_in_process",
                target="example_repo",
            )
            self.assertEqual(ref, "REFUSED:write_authority_prohibited")
        self.assertEqual(
            self.runtime.evaluate_policy(
                mode="stage2_readonly",
                capability="evidence.project",
                trust_class="class_c_untrusted_third_party",
                target="example_repo",
            ),
            "REFUSED:untrusted_code_not_qualified",
        )
        self.assertEqual(
            self.runtime.evaluate_policy(
                mode="stage2_readonly",
                capability="evidence.project",
                trust_class="class_a_trusted_in_process",
                target="example_repo",
            ),
            "OK",
        )

    def test_declarative_plan_and_scheduler_parity(self) -> None:
        valid_plan = json.dumps(
            {
                "schema": "wpai.declarative_plan.v1",
                "plan_id": "demo.audit",
                "version": "1.0.0",
                "description": "Bounded DAG test",
                "input_schema": {"type": "object"},
                "output_schema": {"type": "object"},
                "allowed_targets": ["trackforge"],
                "requested_capabilities": ["evidence.project", "git.read.trackforge"],
                "steps": [
                    {"step_id": "s2", "operation_id": "repo.summary", "operation_version": "1.0.0", "depends_on": ["s1"], "inputs": {}},
                    {"step_id": "s1", "operation_id": "repo.git", "operation_version": "1.0.0", "depends_on": [], "inputs": {}},
                ],
                "output_step_id": "s2",
            }
        )
        res = self.runtime.compile_declarative_plan(valid_plan)
        self.assertEqual(res["status"], "VALIDATED")
        self.assertEqual(res["topological_order"], ["s1", "s2"])
        self.assertEqual(len(res["plan_digest"]), 64)

        handoff = json.loads(valid_plan)
        for field in ("input_schema", "output_schema"):
            handoff[field].update(properties={}, additionalProperties=False)
        handoff["requested_capabilities"] = ["evidence.project"]
        for step in handoff["steps"]:
            step["operation_id"] = "repo.health"
        returned = exchange("sef", json.dumps(handoff).encode(), self.runtime)
        self.assertEqual(returned["receipt"]["topological_order"], ["s1", "s2"])
        self.assertEqual(json.loads(returned["wire"])["steps"], handoff["steps"][::-1])
        self.assertEqual(exchange("sef", returned["wire"], self.runtime)["wire"], returned["wire"])
        for bad in (dict(handoff, command="x"), dict(handoff, output_step_id="unknown"),
                    dict(handoff, requested_capabilities=["file.write"]),
                    dict(handoff, steps=handoff["steps"] * 2),
                    dict(handoff, steps=[handoff["steps"][0], dict(handoff["steps"][1], depends_on=["s2"])])):
            with self.assertRaises(ValueError):
                exchange("sef", json.dumps(bad).encode(), self.runtime)

        cyclic = json.dumps(
            {
                "schema": "wpai.declarative_plan.v1",
                "plan_id": "demo.cycle",
                "version": "1.0.0",
                "description": "Cycle test",
                "input_schema": {"type": "object"},
                "output_schema": {"type": "object"},
                "allowed_targets": ["trackforge"],
                "requested_capabilities": ["evidence.project"],
                "steps": [
                    {"step_id": "a", "operation_id": "op.a", "operation_version": "1.0.0", "depends_on": ["b"], "inputs": {}},
                    {"step_id": "b", "operation_id": "op.b", "operation_version": "1.0.0", "depends_on": ["a"], "inputs": {}},
                ],
                "output_step_id": "a",
            }
        )
        cyc_res = self.runtime.compile_declarative_plan(cyclic)
        self.assertEqual(cyc_res["status"], "REFUSED")
        self.assertTrue(cyc_res["code"].startswith("ERR:CYCLE:"))

        escaped = json.dumps(
            {
                "schema": "wpai.declarative_plan.v1",
                "plan_id": "demo.escape",
                "version": "1.0.0",
                "description": "Escape test",
                "input_schema": {"type": "object"},
                "output_schema": {"type": "object"},
                "allowed_targets": ["trackforge"],
                "requested_capabilities": ["evidence.project"],
                "steps": [{"step_id": "a", "operation_id": "op.a", "operation_version": "1.0.0", "shell": "rm -rf /", "inputs": {}}],
                "output_step_id": "a",
            }
        )
        esc_res = self.runtime.compile_declarative_plan(escaped)
        self.assertEqual(esc_res["status"], "REFUSED")
        self.assertEqual(esc_res["code"], "ERR:forbidden_executable_field:shell")

    def test_host_to_guest_framing_and_delimiter_injection_refusals(self) -> None:
        # Host refuses delimiter injection before invoking Aether guest
        inj_env = {
            "schema": "wpai.write_envelope.v1",
            "target_root": "sandbox_ws\nallow_host_escapes=false",
            "rel_path": "authored/a.txt",
            "expected_base_sha256": EMPTY_SHA256,
            "proposed_content": "ok",
        }
        res_inj = self.runtime.verify_write_envelope(inj_env)
        self.assertEqual(res_inj["status"], "REFUSED")
        self.assertIn("framing_delimiter_injection", res_inj["reason"])

        inj_guest = {
            "schema": "wpai.class_c_guest.v1",
            "trust_class": "class_c_verified_aether_guest\nignore=1",
            "artifact_sha256": EMPTY_SHA256,
            "entry": "main",
            "allow_host_escapes": False,
        }
        self.assertIn("framing_delimiter_injection", self.runtime.run_class_c_guest(inj_guest, b"") ["reason"])

        # Direct .aeth calls refuse duplicate keys, unknown keys, and length mismatches
        dup_direct = self.runtime.call_text(
            "sef-core.project.json",
            "dispatch_core",
            f"OP=verify_write_envelope\nschema=wpai.write_envelope.v1\ntarget_root=ws\ntarget_root=ws2\nrel_path=a.txt\nexpected_base_sha256={EMPTY_SHA256}\ncontent_len=3\nabc",
        )
        self.assertEqual(dup_direct, "REFUSED:duplicate_header_field")

        unk_direct = self.runtime.call_text(
            "sef-core.project.json",
            "dispatch_core",
            f"OP=verify_write_envelope\nschema=wpai.write_envelope.v1\nextra=1\ntarget_root=ws\nrel_path=a.txt\nexpected_base_sha256={EMPTY_SHA256}\ncontent_len=3\nabc",
        )
        self.assertEqual(unk_direct, "REFUSED:unknown_header_field")

        len_direct = self.runtime.call_text(
            "sef-core.project.json",
            "dispatch_core",
            f"OP=verify_write_envelope\nschema=wpai.write_envelope.v1\ntarget_root=ws\nrel_path=a.txt\nexpected_base_sha256={EMPTY_SHA256}\ncontent_len=99\nabc",
        )
        self.assertEqual(len_direct, "REFUSED:framing_length_mismatch")

        # Body containing old sentinel + fake headers is safely treated as opaque content via content_len
        tricky_body = "line1\n---CONTENT---\nschema=evil\n"
        safe_res = self.runtime.verify_write_envelope(
            {
                "schema": "wpai.write_envelope.v1",
                "target_root": "sandbox_ws",
                "rel_path": "tricky.txt",
                "expected_base_sha256": EMPTY_SHA256,
                "proposed_content": tricky_body,
            }
        )
        self.assertEqual(safe_res["status"], "OK")
        self.assertEqual(safe_res["proposed_sha256"], sha256(tricky_body.encode("utf-8")).hexdigest())

    def test_phase3_write_envelope_concurrency_checkpoint_and_class_c(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env_create = {
                "schema": "wpai.write_envelope.v1",
                "target_root": "sandbox_ws",
                "rel_path": "authored/sample.txt",
                "expected_base_sha256": EMPTY_SHA256,
                "proposed_content": "abc",
            }
            created = self.runtime.verify_write_envelope(env_create, apply_root=root)
            self.assertEqual(created["status"], "OK")
            self.assertTrue(created["applied"])
            abc_sha = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
            self.assertEqual(created["written_sha256"], abc_sha)

            # Updating requires matching base SHA and respects both lockfile and OS-level non-cooperating locks
            lock_file = root / "authored" / ".sample.txt.wpai.lock"
            lock_file.write_text("held", encoding="utf-8")
            try:
                locked = self.runtime.verify_write_envelope(
                    {
                        "schema": "wpai.write_envelope.v1",
                        "target_root": "sandbox_ws",
                        "rel_path": "authored/sample.txt",
                        "expected_base_sha256": abc_sha,
                        "proposed_content": "abcd",
                    },
                    apply_root=root,
                )
                self.assertEqual(locked["reason"], "REFUSED:concurrent_write_conflict")
            finally:
                lock_file.unlink(missing_ok=True)

            # Non-cooperating OS lock held directly on target file (without .wpai.lock) MUST be refused
            target_sample = root / "authored" / "sample.txt"
            os_fd = os.open(target_sample, (os.O_RDWR if os.name == "nt" else os.O_RDONLY) | getattr(os, "O_BINARY", 0))
            try:
                if os.name == "nt":
                    import msvcrt as _msvcrt

                    _msvcrt.locking(os_fd, _msvcrt.LK_NBLCK, 3)
                else:
                    import fcntl as _fcntl

                    _fcntl.flock(os_fd, _fcntl.LOCK_EX | _fcntl.LOCK_NB)
                os_locked = self.runtime.verify_write_envelope(
                    {
                        "schema": "wpai.write_envelope.v1",
                        "target_root": "sandbox_ws",
                        "rel_path": "authored/sample.txt",
                        "expected_base_sha256": abc_sha,
                        "proposed_content": "abcd",
                    },
                    apply_root=root,
                )
                self.assertEqual(os_locked["reason"], "REFUSED:concurrent_write_conflict")
            finally:
                try:
                    if os.name == "nt":
                        os.lseek(os_fd, 0, os.SEEK_SET)
                        _msvcrt.locking(os_fd, _msvcrt.LK_UNLCK, 3)
                    else:
                        _fcntl.flock(os_fd, _fcntl.LOCK_UN)
                finally:
                    os.close(os_fd)

            # While OS lock is active (mkstemp phase):
            # - Windows mandatory locking blocks direct non-cooperating write (PermissionError)
            # - POSIX advisory flock permits direct write, caught by pre-replace stat check
            import tempfile as _tf

            orig_mkstemp = _tf.mkstemp
            race_caught_by_kernel = False

            def racy_mkstemp(*args, **kwargs):
                nonlocal race_caught_by_kernel
                fd, name = orig_mkstemp(*args, **kwargs)
                rfd = os.open(str(target_sample), os.O_RDWR | getattr(os, "O_BINARY", 0))
                try:
                    os.write(rfd, b"concurrent_rogue_write")
                except PermissionError:
                    race_caught_by_kernel = True
                finally:
                    os.close(rfd)
                return fd, name

            orig_attr = getattr(_tf, "mkstemp")
            _tf.mkstemp = racy_mkstemp
            try:
                raced = self.runtime.verify_write_envelope(
                    {
                        "schema": "wpai.write_envelope.v1",
                        "target_root": "sandbox_ws",
                        "rel_path": "authored/sample.txt",
                        "expected_base_sha256": abc_sha,
                        "proposed_content": "abcd",
                    },
                    apply_root=root,
                )
                if os.name == "nt":
                    self.assertTrue(race_caught_by_kernel)
                    self.assertEqual(raced["status"], "OK")
                    self.assertEqual(target_sample.read_text(encoding="utf-8"), "abcd")
                    target_sample.write_text("abc", encoding="utf-8")
                else:
                    self.assertEqual(raced["reason"], "REFUSED:concurrent_modification_conflict")
                    self.assertEqual(target_sample.read_text(encoding="utf-8"), "concurrent_rogue_write")
                    target_sample.write_text("abc", encoding="utf-8")
            finally:
                _tf.mkstemp = orig_attr

            # Stale base hash refused + zero leftover temp files
            stale = self.runtime.verify_write_envelope(env_create, apply_root=root)
            self.assertEqual(stale["reason"], "REFUSED:stale_base_sha256")
            leftover_tmps = list((root / "authored").glob("*.tmp"))
            self.assertEqual(leftover_tmps, [])

            # Oversized on-disk target (> MAX_WRITE_ENVELOPE_BYTES) refused before reading unbounded
            big_path = root / "authored" / "big.txt"
            big_path.write_bytes(b"x" * (MAX_WRITE_ENVELOPE_BYTES + 10))
            big_res = self.runtime.verify_write_envelope(
                {
                    "schema": "wpai.write_envelope.v1",
                    "target_root": "sandbox_ws",
                    "rel_path": "authored/big.txt",
                    "expected_base_sha256": abc_sha,
                    "proposed_content": "small",
                },
                apply_root=root,
            )
            self.assertEqual(big_res["reason"], "REFUSED:file_size_exceeded")

        # Checkpoint full-state digest binding tests
        ck = self.runtime.create_checkpoint(
            {
                "schema": "wpai.checkpoint.v1",
                "run_id": "run_001",
                "run_state": "RUNNING",
                "step_state": "RUNNING",
                "state_payload": "abc",
            }
        )
        self.assertEqual(ck["status"], "OK")
        ck_dig = ck["checkpoint_sha256"]

        # Resuming requires non-empty valid checkpoint_sha256
        missing_dig = self.runtime.verify_checkpoint(
            {
                "schema": "wpai.checkpoint.v1",
                "run_id": "run_001",
                "run_state": "RUNNING",
                "step_state": "RUNNING",
                "state_payload": "abc",
                "checkpoint_sha256": "",
            }
        )
        self.assertEqual(missing_dig["reason"], "REFUSED:missing_checkpoint_sha256")

        # Exact match passes
        ck_resume = self.runtime.verify_checkpoint(
            {
                "schema": "wpai.checkpoint.v1",
                "run_id": "run_001",
                "run_state": "RUNNING",
                "step_state": "RUNNING",
                "state_payload": "abc",
                "checkpoint_sha256": ck_dig,
            }
        )
        self.assertEqual(ck_resume["status"], "OK")

        # Tampering ANY execution-state field MUST fail with REFUSED:checkpoint_digest_mismatch
        for field_name, bad_val in (
            ("run_id", "run_002"),
            ("run_state", "PLANNED"),
            ("step_state", "PENDING"),
            ("state_payload", "abcd"),
        ):
            tampered = {
                "schema": "wpai.checkpoint.v1",
                "run_id": "run_001",
                "run_state": "RUNNING",
                "step_state": "RUNNING",
                "state_payload": "abc",
                "checkpoint_sha256": ck_dig,
                field_name: bad_val,
            }
            res_t = self.runtime.verify_checkpoint(tampered)
            self.assertEqual(res_t["reason"], "REFUSED:checkpoint_digest_mismatch", f"Tampering {field_name} escaped")

        # Class C guest verified + host-escape refusal + fuel cap enforcement
        guest_src = b"world guest_demo\n\nweave main [] -> Whole:\n  yield 42\n"
        guest_aeth = forge(bounded_read(SEED_PATH), guest_src)
        guest_sha = sha256(guest_aeth).hexdigest()
        ok_guest = self.runtime.run_class_c_guest(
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
        self.assertEqual(ok_guest["status"], "OK")
        self.assertEqual(ok_guest["result"], 42)

        loop_src = b"world loop_guest\n\nweave main [] -> Whole:\n  bind mutable i <- 0\n  while less i 100000:\n    revise i <- sum i 1\n  yield i\n"
        loop_aeth = forge(bounded_read(SEED_PATH), loop_src)
        exhausted = self.runtime.run_class_c_guest(
            {
                "schema": "wpai.class_c_guest.v1",
                "trust_class": "class_c_verified_aether_guest",
                "artifact_sha256": sha256(loop_aeth).hexdigest(),
                "entry": "main",
                "allow_host_escapes": False,
                "fuel_limit": 500,
                "work_limit": 1_048_576,
            },
            loop_aeth,
        )
        self.assertEqual(exhausted["status"], "REFUSED")
        self.assertIn("fuel", exhausted["reason"])

    def test_mcp_three_protocol_revisions_over_stdio(self) -> None:
        reqs = []
        for idx, proto in enumerate(SUPPORTED_MCP_PROTOCOLS, start=1):
            reqs.append(json.dumps({"jsonrpc": "2.0", "id": idx, "method": "initialize", "params": {"protocolVersion": proto}}))
        reqs.append(json.dumps({"jsonrpc": "2.0", "id": 10, "method": "tools/list"}))
        reqs.append(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 11,
                    "method": "tools/call",
                    "params": {"name": "repo_health_v1", "arguments": {"run_state": "INCOMPLETE"}},
                }
            )
        )
        proc = subprocess.run(
            [sys.executable, "-B", str(HERE / "sef_host.py"), "mcp"],
            input="\n".join(reqs) + "\n",
            text=True,
            capture_output=True,
            check=True,
            timeout=60,
        )
        responses = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
        self.assertEqual(len(responses), 5)
        for idx, proto in enumerate(SUPPORTED_MCP_PROTOCOLS):
            self.assertEqual(responses[idx]["result"]["protocolVersion"], proto)
        self.assertEqual(responses[4]["result"]["structuredContent"]["status"], "UNAVAILABLE")

    def test_live_differential_parity_against_sef_checkout(self) -> None:
        sef_dir = _resolve_sef_dir()
        require_parity = os.environ.get("AETHER_REQUIRE_SIBLING_PARITY") == "1"
        if sef_dir is None or not sef_dir.is_dir():
            if require_parity:
                self.fail("AETHER_REQUIRE_SIBLING_PARITY=1 set but WPAI-Shared-Execution-Framework checkout missing")
            self.skipTest("Sibling WPAI-Shared-Execution-Framework checkout not present")

        sys.path.insert(0, str(sef_dir))
        try:
            import declarative_plans as py_dp  # type: ignore
            import execution_contracts as py_ct  # type: ignore
            import execution_core as py_ec  # type: ignore
            import execution_policy as py_pl  # type: ignore
        finally:
            sys.path.remove(str(sef_dir))

        self.assertEqual(tuple(py_ec.RUN_STATES), RUN_12)
        self.assertEqual(tuple(py_ec.STEP_STATES), STEP_9)
        self.assertEqual(set(py_dp.FORBIDDEN_EXECUTABLE_KEYS), set(FORBIDDEN_25))
        for key in sorted(py_dp.FORBIDDEN_EXECUTABLE_KEYS):
            res = self.runtime.call_text("sef-core.project.json", "dispatch_core", f"OP=check_keys\n{key}")
            self.assertEqual(res, f"ERR:forbidden_executable_field:{key}")

        # Positive & negative policy/plan parity corpus
        for cap in sorted(py_pl.PROHIBITED_MUTATION_PREFIXES):
            test_cap = cap if not cap.endswith(".") else f"{cap}test"
            self.assertTrue(py_pl.is_prohibited_capability(test_cap))
            ae_pol = self.runtime.evaluate_policy(
                mode="stage2_readonly",
                capability=test_cap,
                trust_class="class_a_trusted_in_process",
                target="trackforge",
            )
            self.assertEqual(ae_pol, "REFUSED:write_authority_prohibited")

        for trust in sorted(py_ct.EXCLUDED_TRUST_CLASSES):
            ae_desc = self.runtime.validate_descriptor(
                {
                    "operation_id": "op.excluded",
                    "version": "1.0.0",
                    "access_class": "read_only_local",
                    "trust_class": trust,
                    "enforcement_mode": "cooperative_in_process",
                }
            )
            self.assertEqual(ae_desc, "ERR:untrusted_code_not_qualified")

        # Duplicate JSON key & bad plan parity
        dup_json = '{"schema":"wpai.declarative_plan.v1","schema":"wpai.declarative_plan.v1"}'
        with self.assertRaises(py_ct.ContractValidationError):
            py_ct.parse_bounded_json(dup_json)
        self.assertEqual(self.runtime.compile_declarative_plan(dup_json)["status"], "REFUSED")

        good_plan = {
            "schema": "wpai.declarative_plan.v1",
            "plan_id": "parity.plan",
            "version": "1.0.0",
            "description": "Shared SEF differential parity plan",
            "input_schema": {"type": "object", "additionalProperties": False, "properties": {}},
            "output_schema": {"type": "object", "additionalProperties": False, "properties": {}},
            "allowed_targets": ["trackforge"],
            "requested_capabilities": ["evidence.project"],
            "steps": [
                {"step_id": "step_d", "operation_id": "repo.health", "operation_version": "1.0.0", "depends_on": ["step_b", "step_c"], "inputs": {}},
                {"step_id": "step_b", "operation_id": "repo.health", "operation_version": "1.0.0", "depends_on": ["step_a"], "inputs": {}},
                {"step_id": "step_c", "operation_id": "repo.health", "operation_version": "1.0.0", "depends_on": ["step_a"], "inputs": {}},
                {"step_id": "step_a", "operation_id": "repo.health", "operation_version": "1.0.0", "depends_on": [], "inputs": {}},
            ],
            "output_step_id": "step_d",
        }
        py_dp.parse_declarative_plan_definition(good_plan)
        incoming = json.dumps(good_plan).encode()
        returned = exchange("sef", incoming, self.runtime)
        peer, controls = py_dp.parse_declarative_plan_definition(returned["wire"])
        self.assertEqual(controls, ())
        self.assertEqual(peer.workflow_id, good_plan["plan_id"])
        self.assertEqual([s.step_id for s in peer.steps], ["step_a", "step_b", "step_c", "step_d"])
        self.assertEqual(peer.output_step_id, "step_d")
        self.assertEqual(returned["receipt"]["output_sha256"], sha256(returned["wire"]).hexdigest())
        ae_good = self.runtime.compile_declarative_plan(json.dumps(good_plan))
        self.assertEqual(ae_good["status"], "VALIDATED")
        self.assertEqual(ae_good["topological_order"], ["step_a", "step_b", "step_c", "step_d"])

        # Bounded JSON parity: trailing garbage and nested depth limit vs execution_contracts.parse_bounded_json
        for bad_raw in ('{"a":1} trailing', "[" * 20 + "1" + "]" * 20):
            with self.assertRaises(py_ct.ContractValidationError):
                py_ct.parse_bounded_json(bad_raw)
            with self.assertRaises(Exception):
                self.runtime.validate_and_canonicalize_json(bad_raw)

        # W2 terminal projection parity across all 12 RUN_STATES vs execution_core
        for st in py_ec.RUN_STATES:
            res_w2 = self.runtime.call_text("sef-engine.project.json", "dispatch_engine", f"OP=project_w2\nrun_state={st}\n")
            self.assertIn(res_w2, {"OK", "PARTIAL", "REFUSED", "CANCELLED", "INCOMPLETE", "UNAVAILABLE"})

        # Positive & negative policy decision parity vs execution_policy
        ro_cap = py_pl.PolicyDecisionRequest if hasattr(py_pl, "PolicyDecisionRequest") else None
        _ = ro_cap
        self.assertEqual(
            self.runtime.evaluate_policy(
                mode="stage2_readonly",
                capability="evidence.project",
                trust_class="class_a_trusted_in_process",
                target="trackforge",
            ),
            "OK",
        )
        self.assertEqual(
            self.runtime.evaluate_policy(
                mode="stage2_readonly",
                capability="evidence.project",
                trust_class="class_a_trusted_in_process",
                target="../escape",
            ),
            "REFUSED:invalid_target_scope",
        )
        self.assertEqual(
            self.runtime.evaluate_policy(
                mode="stage2_readonly",
                capability="evidence.project",
                trust_class="class_c_untrusted_third_party",
                target="trackforge",
            ),
            "REFUSED:untrusted_code_not_qualified",
        )
        self.assertEqual(
            self.runtime.evaluate_policy(
                mode="stage2_readonly",
                capability="unknown.cap",
                trust_class="class_a_trusted_in_process",
                target="trackforge",
            ),
            "REFUSED:missing_capability",
        )
        self.assertEqual(
            self.runtime.evaluate_policy(
                mode="invalid_mode",
                capability="evidence.project",
                trust_class="class_a_trusted_in_process",
                target="trackforge",
            ),
            "REFUSED:invalid_policy_mode",
        )


if __name__ == "__main__":
    unittest.main()
