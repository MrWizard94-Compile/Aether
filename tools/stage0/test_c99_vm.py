#!/usr/bin/env python3
"""Zero-Rust, zero-Python execution, two-generation seed fixpoint, and parity suite for runtime/aether_vm.c."""
from __future__ import annotations

import argparse
from hashlib import sha256
import itertools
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

from aether_zero import ROOT, SEED_PATH, SEED_SOURCE_PATH, build_project_catalog


def _resolve_vm(explicit: Path | None) -> Path | None:
    if explicit is not None:
        return explicit if explicit.is_file() else None
    exe = "aether_vm.exe" if os.name == "nt" else "aether_vm"
    for cand in (ROOT / "target" / exe, ROOT / "runtime" / exe):
        if cand.is_file():
            return cand
    return None


def check_exchange(case, run, app):
    """Compare whole peer documents, including all unedited fields."""
    def wire(value):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode() + b"\n"

    profile = {"profileId": "org.cgp.example", "name": "Example",
               "modules": [{"moduleId": "org.cgp.example-core", "version": "1.0.0"}]}
    patch = {"profile": profile, "moduleId": "org.cgp.example-core", "from": "1.0.0", "to": "1.1.0"}
    updated = dict(profile, modules=[dict(profile["modules"][0], version="1.1.0")])
    case.assertEqual(run(app, wire(patch)), wire(updated))
    for doc in (profile, updated):
        case.assertEqual(run(app, wire(doc)), wire(doc))
        identity = wire({"modules": doc["modules"], "profileId": doc["profileId"]})[:-1]
        digest = sha256(b"CGP-PROJECT-PROFILE\0v1" + identity).hexdigest()
        case.assertEqual(run(app, wire({"digest": doc})), f"sha256:{digest}\n".encode())

    schema = {"type": "object", "properties": {}, "additionalProperties": False}
    step = {"operation_id": "repo.health", "operation_version": "1.0.0", "inputs": {}}
    first = dict(step, step_id="first", depends_on=[])
    last = dict(step, step_id="last", depends_on=["first"])
    plan = {"schema": "wpai.declarative_plan.v1", "plan_id": "example.audit", "version": "1.0.0",
            "description": "Dependency order", "input_schema": schema, "output_schema": schema,
            "allowed_targets": ["trackforge"], "requested_capabilities": ["evidence.project"],
            "steps": [last, first], "output_step_id": "last"}
    result = wire(dict(plan, steps=[first, last]))
    case.assertEqual(run(app, wire(plan)), result)
    if os.environ.get("AETHER_REQUIRE_NATIVE_PEERS") == "1":
        # Only independent test observers receive peer paths. The application
        # continues to run in the isolated directory with an empty tool path.
        cmsp = Path(os.environ["AETHER_CMSP_CHECKOUT"]).resolve(strict=True)
        sef = Path(os.environ["AETHER_SEF_CHECKOUT"]).resolve(strict=True) / "work/wpai-exec"
        probe = """
import { readFileSync } from "node:fs";
import { validateProfile } from "./src/foundations/profile.ts";
import { computeProjectProfileDigest } from "./src/packages/project-lock.ts";
const checked = validateProfile(JSON.parse(readFileSync(0, "utf8")));
if (!checked.ok) throw new Error("CMSP refused native profile");
console.log(JSON.stringify([checked.profile, computeProjectProfileDigest(checked.profile)]));
"""
        for name in ("drill", "lantern", "moor", "scene"):
            original = (cmsp / "profiles" / (name + ".json")).read_bytes()
            expected = json.loads(original)
            pin = expected["modules"][0]
            edit = wire({"profile": expected, "moduleId": pin["moduleId"],
                         "from": pin["version"], "to": "2.0.0"})
            for request in (original, edit):
                if request == edit:
                    pin["version"] = "2.0.0"
                sent = run(app, request)
                received = subprocess.check_output(
                    ["node", "--experimental-strip-types", "--input-type=module", "-e", probe],
                    cwd=cmsp, input=sent, timeout=60)
                actual, digest = json.loads(received)
                case.assertEqual(actual, expected)
                case.assertEqual(run(app, wire({"digest": actual})), (digest + "\n").encode())

        read_plan = """
import json, sys
from declarative_plans import parse_declarative_plan_definition
plan, controls = parse_declarative_plan_definition(sys.stdin.buffer.read())
print(json.dumps([plan.workflow_id, plan.output_step_id, sorted(s.step_id for s in plan.steps), controls]))
"""
        diamond = dict(plan, steps=[dict(last, depends_on=["left", "right"]),
                                    dict(last, step_id="left"), dict(last, step_id="right"), first])
        incoming = wire(diamond)
        returned = run(app, incoming)
        case.assertEqual(returned, wire(dict(diamond, steps=[first, *diamond["steps"][1:3],
                                                            diamond["steps"][0]])))
        for data in (incoming, returned):
            parsed = subprocess.check_output([sys.executable, "-B", "-c", read_plan],
                                             cwd=sef, input=data, timeout=60)
            case.assertEqual(json.loads(parsed), [plan["plan_id"], "last", ["first", "last", "left", "right"], []])
        case.assertEqual(run(app, returned), returned)
    for invalid in (
        dict(profile, modules=profile["modules"] * 2), dict(profile, command="x"),
        dict(patch, profile=updated), dict(patch, to="latest"), dict(plan, description=23),
        dict(plan, requested_capabilities=["file.write"]), dict(plan, output_step_id="absent"),
        dict(plan, steps=[last, dict(first, depends_on=["last"])]),
        dict(plan, steps=[first, dict(last, depends_on=["absent"])]),
        dict(plan, steps=[first, dict(last, depends_on=["first", "first"])]),
    ):
        case.assertIn(b"Exchange refused", run(app, wire(invalid), 65))
    for invalid in (b'{"name":1,"name":2}', b" " * 16_385, b"{}"):
        case.assertIn(b"Exchange refused", run(app, invalid, 65))
    case.assertEqual(run(app, b"\xff", 70), b"")
    case.assertEqual(run(app, result), result)


class C99VmTests(unittest.TestCase):
    vm_path: Path | None = None
    require_vm: bool = False

    def _vm(self) -> Path:
        vm = _resolve_vm(self.vm_path)
        if vm is None:
            if self.require_vm:
                self.fail("Aether C99 VM executable is required (--require-vm) but missing")
            self.skipTest("Compiled runtime/aether_vm executable not present on this host")
        return vm

    @unittest.skipUnless(os.name == "nt" or sys.platform.startswith("linux"), "x64 PE or ELF")
    def test_native_seed_compilers(self):
        from build_verifier import COMPILERS, EMITTERS, build, driver_parts, driver_source
        from seed_inventory import BACKEND_SHA256, DRIVER_SHA256, READER_SHA256, VM_SHA256
        from forge_primitive import execute
        from verify_primitive import verified_program

        vm = self._vm().resolve()
        windows = os.name == "nt"
        platform = "windows" if windows else "linux"
        with tempfile.TemporaryDirectory(prefix="native-seed-") as td:
            root = Path(td)
            isolated = root / "empty"
            isolated.mkdir()
            env = {"PATH": ""}
            if windows:
                env["SystemRoot"] = os.environ["SystemRoot"]

            baseline = root / "g0"
            baseline.mkdir()

            def tool(entry):
                image = build(vm, platform, entry)
                def word(offset, width=4):
                    return int.from_bytes(image[offset:offset + width], "little")

                reserve = 33 << 20
                if windows:
                    self.assertEqual((word(60), word(70, 2), word(88, 2)), (64, 2, 0x20B))
                    self.assertEqual((word(364) >> 29, word(404) >> 29), (3, 6))
                    base, raw = word(380), word(388)
                    self.assertEqual((word(376), word(144)), (reserve + 4096, base + reserve + 4096))
                    self.assertEqual(raw + 512, len(image))
                    self.assertEqual((word(208), word(212), word(296), word(300)), (base, 40, base + 56, 48))
                    self.assertEqual((word(raw), word(raw + 16)), (base + 192, base + 56))
                    self.assertEqual(image[raw + 20:raw + 40], bytes(20))
                    dll = raw + word(raw + 12) - base
                    self.assertEqual(image[dll:dll + 13], b"KERNEL32.dll\0")
                    self.assertEqual(image[raw + 56:raw + 104], image[raw + 192:raw + 240])
                    self.assertEqual(word(raw + 96, 8), 0)
                    names = [raw + word(raw + 56 + i * 8, 8) - base + 2 for i in range(5)]
                    self.assertEqual([image[n:image.index(b"\0", n)] for n in names],
                                     [b"ExitProcess", b"GetStdHandle", b"WriteFile", b"ReadFile", b"GetLastError"])
                else:
                    # Exactly two load segments and GNU_STACK. No dynamic
                    # loader or interpreter. Only the code segment executes.
                    self.assertEqual((word(56, 2), word(96, 8), word(160, 8)), (3, len(image), reserve))
                    self.assertEqual([(word(i), word(i + 4)) for i in (64, 120, 176)],
                                     [(1, 5), (1, 6), (0x6474E551, 6)])
                    self.assertEqual((word(24, 8), word(136, 8)), (0x400000 + 232, 0x600000))
                    self.assertLess(len(image), 0x200000)
                path = baseline / (entry + (".exe" if windows else ""))
                path.write_bytes(image)
                path.chmod(0o700)
                return path

            def run(path, data, status=0):
                proc = subprocess.run([path], input=data, capture_output=True, timeout=180,
                                      cwd=isolated, env=env)
                self.assertEqual(proc.returncode, status, proc.stderr[:256])
                if status:
                    self.assertEqual(proc.stdout, b"")
                    return proc.stderr
                self.assertEqual(proc.stderr, b"")
                return proc.stdout

            tools = {name: tool(name) for name in ("verify", *COMPILERS, *EMITTERS)}
            images = {name: path.read_bytes() for name, path in tools.items()}
            emitter = tools["emit"]
            guest = root / ("guest.exe" if windows else "guest")
            from test_stage0 import literal, program, uint, weave, whole

            # Verify before emission. A structural match alone would let
            # the wrong main signature or an empty return stack through.
            bad_main = program(weave(b"main", whole(42) + b"\x09", result=1))
            for invalid in (b"", b"bad", SEED_PATH.read_bytes()[:-1], bad_main,
                            program(weave(b"main", b"\x09"))):
                self.assertEqual(run(emitter, invalid, 65), b"")
                self.assertEqual(run(tools["run"], invalid, 65), b"")

            _, catalog, _, units = build_project_catalog(ROOT / "native-compiler.project.json")
            sources = [raw for _, role, _, raw in units if role != "test"]
            joined = b"".join(sources)
            for bad in (b"", joined[:-1], b"".join(reversed(sources)), joined + b"world extra\n", b"\xff"):
                self.assertEqual(run(tools["catalog"], bad, 70), b"")
            # Changing one ASCII scalar to a supplementary scalar adds
            # UTF-8 bytes but leaves every scalar count unchanged.
            extra = "\U0001f600".encode()
            self.assertIn(b"# ", joined)
            self.assertEqual(run(tools["catalog"], joined.replace(b"# ", b"#" + extra, 1)),
                             catalog.replace(b"# ", b"#" + extra, 1))
            manifest = root / "catalog"
            manifest.write_bytes(catalog)
            backend = root / "backend.aeth"
            subprocess.run([vm, "forge", SEED_PATH, manifest, backend, "--modules"],
                           capture_output=True, check=True, timeout=120)
            self.assertEqual(sha256(backend.read_bytes()).hexdigest(), BACKEND_SHA256)
            verified_program(backend.read_bytes())

            def emit_and_run(candidate, expected, typed=None):
                raw = root / "input.aeth"
                raw.write_bytes(candidate if typed is None else typed)
                route = "guest_" if typed is None else "bound_"
                reference = subprocess.check_output(
                    [vm, "call", backend, route + platform, raw], timeout=120)
                image = run(emitter, candidate)
                self.assertEqual(run(tools["run"], candidate), b"AEG1" + bytes(4)
                                 + expected.to_bytes(8, "little", signed=True) + bytes(4))
                self.assertEqual(image, reference)
                self.assertTrue(image.startswith(b"MZ" if windows else b"\x7fELF"))
                guest.write_bytes(image)
                guest.chmod(0o700)
                self.assertEqual(run(guest, b""), b"AEG1" + bytes(4)
                                 + expected.to_bytes(8, "little", signed=True) + bytes(4))

            # Verify both sides of the private handoff against hand-tagged
            # instructions. Published v11 must reject every private opcode.
            reader_file = root / "reader.aeth"
            subprocess.run([vm, "forge", SEED_PATH, ROOT / "selfhost/primitive_reader.ae", reader_file],
                           capture_output=True, check=True, timeout=120)
            self.assertEqual(sha256(reader_file.read_bytes()).hexdigest(), READER_SHA256)

            def joined_case(prefix, operation, private, expected):
                candidate = program(weave(b"main", prefix + operation + b"\x11\x09"))
                typed = program(weave(b"main", prefix + private + b"\x11\x09"))
                functions, names, _ = verified_program(candidate)
                self.assertEqual(execute(functions, names["main"], ()), (expected, b""))
                path = root / "join.aeth"
                path.write_bytes(candidate)
                self.assertEqual(subprocess.check_output(
                    [vm, "call", reader_file, "resolve_primitive", path], timeout=30), typed)
                self.assertEqual(run(emitter, typed, 65), b"")
                self.assertEqual(run(tools["run"], typed, 65), b"")
                emit_and_run(candidate, expected, typed)

            for tag, value in enumerate((literal("abc"), whole(123), b"\x03\x01", literal(b"abc")), 1):
                pair = value + value
                prefix = pair + b"\x17" + uint(len(pair) + 5, 4)
                joined_case(prefix, b"\x0e\x14", bytes((42 + tag, 49)), 6)
                if tag != 4:
                    prefix = value + b"\x17" + uint(len(value) + 5, 4)
                    joined_case(prefix, b"\x14", bytes((46 + tag,)), 6 if tag == 3 else 3)

            # A backedge to the first render must preserve a Whole.
            edge = b"\x11\x03\x01\x16" + uint(9, 4)
            joined_case(whole(12), b"\x14" + edge + b"\x14", b"\x30" + edge + b"\x30", 1)

            # Opposite arms end at the same render instruction. A join
            # conflict must invalidate even a path which never executes.
            for truth, expected in ((1, 3), (0, 1)):
                head = bytes((3, truth, 22)) + uint(21, 4) + whole(321) + b"\x17" + uint(30, 4)
                joined_case(head + whole(7), b"\x14", b"\x30", expected)
                conflict = head + literal("four") + b"\x14\x11\x09"
                self.assertEqual(run(emitter, program(weave(b"main", conflict)), 65), b"")

            # Exercise every public primitive via the verifier + interpreter.
            # The reference consumes only independently verified programs.
            def interpret(candidate):
                functions, names, _ = verified_program(candidate)
                result, spoken = execute(functions, names["main"], ())
                expected = (b"AEG1" + bytes(4) + result.to_bytes(8, "little", signed=True)
                            + uint(len(spoken), 4) + spoken)
                self.assertEqual(run(tools["run"], candidate), expected)

            def simple(code):
                return program(weave(b"main", code + b"\x09"))

            text = literal("A\0\u03a9\U0001f600")
            blob = literal(b"\xff\0ABCD")
            zero, one, two = map(whole, (0, 1, 2))
            for code in (
                whole(-2**63), whole(2**63 - 1), whole(-17) + two + b"\x19",
                whole(-17) + two + b"\x1a", one + two + b"\x0d\x0f\x14\x11",
                text + text + b"\x10" + one + whole(6) + b"\x13\x08" + zero,
                text + whole(3) + b"\x12", text + literal("\u03a9") + zero + b"\x22",
                literal("-9223372036854775808") + b"\x23", text + b"\x20\x21\x11",
                blob + blob + b"\x1b" + one + b"\x1c\x1d",
                blob + one + whole(4) + b"\x1f" + zero + b"\x1e",
                whole(65535) + b"\x24" + zero + b"\x26",
                whole(4294967295) + b"\x25" + zero + b"\x27",
                blob + one + two + b"\x28" + one + b"\x1e",
                blob + one + whole(123456789) + b"\x29" + one + b"\x27",
                whole(-2) + b"\x2a" + whole(7) + b"\x1e",
                literal("a" * 65536) + b"\x08" + zero,
            ):
                interpret(simple(code))
            load = b"\x05\0\0"
            loop = (zero + b"\x04\0\0" + load + whole(100) + b"\x0d\x16" + uint(51, 4)
                    + load + one + b"\x0a\x07\0\0\x17" + uint(12, 4) + b"\x06\0\0\x09")
            interpret(program(weave(b"main", loop, locals_=b"\x02\x01")))
            interpret(program(
                weave(b"sub", load + b"\x05\1\0\x0b\x09", params=b"\x02\1\x02\1", locals_=b"\x02\0\x02\0"),
                weave(b"main", two + whole(18) + whole(3) + b"\x15\0\0\2\x0c\x09")))
            for fault in (one + zero + b"\x19", whole(2**63 - 1) + one + b"\x0a",
                          blob + b"\x21\x11", literal("01") + b"\x23", b"\x15\0\0\0",
                          literal("a" * 65537) + b"\x08" + zero):
                candidate = simple(fault)
                verified_program(candidate)
                self.assertEqual(run(tools["run"], candidate, 70), b"")

            source = SEED_SOURCE_PATH.read_bytes()
            reader_source = (ROOT / "selfhost/primitive_reader.ae").read_bytes()
            # Save the last accepted tools. Compare complete bytes against
            # the migration build before executing any generated image.
            def install(name, image):
                self.assertEqual(image, images[name], name)
                path = output / tools[name].name
                path.write_bytes(image)
                path.chmod(0o700)
                tools[name] = path

            for generation in (1, 2, 3):
                output = root / f"g{generation}"
                output.mkdir()
                self.assertEqual({p.parent for p in tools.values()}, {root / f"g{generation - 1}"})
                compiler = tools["compile"]
                seed = run(compiler, source)
                self.assertEqual(seed, SEED_PATH.read_bytes())
                reader = run(compiler, reader_source)
                self.assertEqual(sha256(reader).hexdigest(), READER_SHA256)
                framed = run(tools["catalog"], joined)
                self.assertEqual(framed, catalog)
                native = run(tools["compile_modules"], framed)
                self.assertEqual(native, backend.read_bytes())
                self.assertEqual(sha256(native).hexdigest(),
                                 BACKEND_SHA256,
                                 "review portable backend bytes on both hosts before changing this pin")
                interpreter = run(compiler, (ROOT / "selfhost/primitive_vm.ae").read_bytes())
                self.assertEqual(sha256(interpreter).hexdigest(), VM_SHA256)
                # The previous driver contains the linked Aether compiler.
                # Require its verified output to match each separate tool.
                previous = tools["driver"]
                self.assertEqual(run(previous, b"bootstrap\n" + source), seed)
                self.assertEqual(run(previous, b"bootstrap_modules\n" + framed), native)
                parts = driver_parts()
                self.assertEqual(run(tools["compose"], b"".join(parts[:2] + parts[3:]), 70), b"")
                assembled = run(tools["compose"], b"".join(parts))
                self.assertEqual(assembled, driver_source(b"", parts))
                shell = run(compiler, assembled)
                self.assertEqual(run(previous, b"bootstrap\n" + assembled), shell)
                _, _, shell_count = verified_program(shell)
                self.assertEqual(run(tools["verify"], shell),
                                 b"AEV1" + bytes(4) + shell_count.to_bytes(8, "little"))
                for malformed in (seed + shell[:39], seed + bytes(40) + shell[40:],
                                  bytes(5) + seed[5:] + shell):
                    self.assertEqual(run(tools["seal"], malformed, 70), b"")
                driver_wire = run(tools["seal"], seed + shell)
                self.assertEqual(sha256(driver_wire).hexdigest(), DRIVER_SHA256)
                for candidate in (seed, reader, native, interpreter, driver_wire):
                    _, _, count = verified_program(candidate)
                    self.assertEqual(run(tools["verify"], candidate),
                                     b"AEV1" + bytes(4) + count.to_bytes(8, "little"))

                host = tools["rebuild_host"]
                for bad in (b"", b"\x0d" + native, b"\x05" + native[:-1]):
                    self.assertEqual(run(host, bad, 65), b"")
                for name, selector in EMITTERS.items():
                    payload = interpreter if name in ("run", "forge", "forge_extended") else native
                    if name == "driver":
                        payload = driver_wire
                    install(name, run(host, bytes([selector]) + payload))
                self.assertEqual(run(tools["rebuild_compile"], seed[:-1], 65), b"")
                for name in ("verify", *COMPILERS):
                    install(name, run(tools["rebuild_" + name], reader if name == "verify" else seed))

                self.assertEqual(set(output.iterdir()), set(tools.values()))
                print(f"Native generation {generation} ({platform}) matched all {len(tools)} tools, "
                      f"seed, reader and backend {sha256(native).hexdigest()}", flush=True)

            compiler = tools["compile"]
            checker = tools["verify"]
            emitter = tools["emit"]
            bundle = tools["compile_bundle"]
            modules = tools["compile_modules"]
            emit_and_run(seed, 0)
            emit_and_run(native, 0)
            self.assertIn(b"AE-SEED-005", run(compiler, b"", 65))
            self.assertIn(b"AE-SEED-006", run(compiler, b"bad", 65))
            for bad in (b"\xff", source + b"\xed\xa0\x80"):
                self.assertEqual(run(compiler, bad, 70), b"")
            self.assertEqual(run(compiler, b"x" * 1000001, 65), b"")

            with (root / "write-only").open("wb") as sink:
                proc = subprocess.run([compiler], stdin=sink, capture_output=True, timeout=15,
                                      cwd=isolated, env=env)
                self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (74, b"", b""))
            with (root / "write-only").open("rb") as source_handle:
                proc = subprocess.run([compiler], input=b"bad", stdout=subprocess.PIPE,
                                      stderr=source_handle, cwd=isolated, env=env, timeout=15)
                self.assertEqual((proc.returncode, proc.stdout), (74, b""))

            # The interpreter accepts an explicitly supplied compiler. Check
            # its complete wire and the candidate, including unused weaves.
            def forge_request(wire, selector, data):
                return uint(len(wire), 4) + wire + bytes([selector]) + data

            forge_tool = tools["forge"]
            small_main = weave(b"main", whole(42) + b"\x09")
            answer = program(small_main)

            def custom(body, mode=2):
                return program(small_main, weave(
                    b"compile", body + b"\x09", params=bytes([1, mode]), locals_=b"\x01\0", result=4))

            # No guest file or command access. Only a named Bytes filter
            # runs and the host checks the complete wire before lowering.
            stream = tools["emit_filter"]
            echo = run(compiler, (
                b"world echo\n\nweave filter [borrow raw: Bytes] -> Bytes:\n"
                b"  bind size <- extent borrow raw\n  yield slice borrow raw 0 size\n\n"
                b"weave main [] -> Whole:\n  yield 0\n"))
            verified_program(echo)
            raw_filter = root / "filter.aeth"
            raw_filter.write_bytes(echo)
            expected_image = subprocess.check_output(
                [vm, "call", backend, "filter_" + platform, raw_filter], timeout=120)
            image = run(stream, echo)
            self.assertEqual(image, expected_image)
            app = root / ("filter.exe" if windows else "filter")
            app.write_bytes(image)
            app.chmod(0o700)
            for data in (b"x", b"\0\xff", bytes(range(256)), b"z" * 1_000_000):
                self.assertEqual(run(app, data), data)
            self.assertEqual(run(app, b"", 70), b"")
            self.assertEqual(run(app, b"x" * 1_000_001, 65), b"")
            self.assertEqual(run(stream, echo[:-1], 65), b"")
            self.assertEqual(run(stream, bad_main, 65), b"")
            self.assertEqual(run(stream, answer, 70), b"")
            wrong = program(small_main, weave(b"filter", whole(1) + b"\x09"))
            verified_program(wrong)
            self.assertEqual(run(stream, wrong, 70), b"")
            def stream_entry(name):
                return weave(name, literal(b"reply") + b"\x09", params=b"\4\2", locals_=b"\4\0", result=4)
            ambiguous = program(small_main, stream_entry(b"filter"), stream_entry(b"m_main_filter"))
            verified_program(ambiguous)
            self.assertEqual(run(stream, ambiguous, 70), b"")
            self.assertEqual(run(stream, echo), image)

            # Aether-only input and output path. The independent C99 observer
            # builds and compares both the wire and complete application image.
            catalog_file = root / "exchange.aem"
            _, expected, _, rows = build_project_catalog(ROOT / "exchange.project.json")
            parts = [raw for _, role, _, raw in rows if role != "test"]
            sources = b"".join(parts)
            framer = root / ("exchange_catalog.exe" if windows else "exchange_catalog")
            framing = run(compiler, (ROOT / "platforms/exchange/catalog.ae").read_bytes())
            verified_program(framing)
            framer.write_bytes(run(stream, framing))
            framer.chmod(0o700)
            for invalid in (b"", sources[:-1], sources.replace(b"\n", b"\r\n", 1),
                            sources + b"world extra\n", b"".join(reversed(parts)),
                            b"".join(parts[:-1]), sources + b"#" + b"x" * 16384 + b"\n",
                            b"".join([parts[0], *parts])):
                self.assertIn(b"Exchange catalog refused", run(framer, invalid, 65))
            # Count Unicode scalars, preserve all bytes, recover after refusal.
            from aether_zero import frame_modules_catalog
            changed = [(p, role, src) for p, role, src, _ in rows if role != "test"]
            path, role, last_unit = changed[-1]
            suffix = "# changed \U0001fa90\n"
            changed[-1] = (path, role, last_unit + suffix)
            self.assertEqual(run(framer, sources + suffix.encode()),
                             frame_modules_catalog(changed[0][0], changed))
            catalog = run(framer, sources)
            self.assertEqual(catalog, expected)
            catalog_file.write_bytes(catalog)
            exchange_file = root / "exchange.aeth"
            subprocess.run([vm, "forge", SEED_PATH, catalog_file, exchange_file, "--modules"],
                           check=True, capture_output=True, timeout=180)
            artifact = exchange_file.read_bytes()
            verified_program(artifact)
            self.assertEqual(run(tools["driver"], b"bootstrap_modules\n" + catalog_file.read_bytes()), artifact)
            resolved = root / "resolved.ir"
            resolved.write_bytes(subprocess.check_output(
                [vm, "call", reader_file, "resolve_primitive", exchange_file], timeout=120))
            reference = subprocess.check_output([vm, "call", backend, "filter_" + platform, resolved], timeout=120)
            exchange_image = run(stream, artifact)
            self.assertEqual(exchange_image, reference)
            exchange_app = root / ("exchange.exe" if windows else "exchange")
            exchange_app.write_bytes(exchange_image)
            exchange_app.chmod(0o700)
            check_exchange(self, run, exchange_app)

            constant = custom(literal(answer))
            self.assertEqual(run(forge_tool, forge_request(constant, 2, b"unrelated")), answer)
            diagnostic = "problem\0\u03a9".encode()
            noisy = custom(literal(diagnostic.decode()) + b"\x08" + literal(answer))
            self.assertEqual(run(forge_tool, forge_request(noisy, 2, b"ignored"), 65), diagnostic)
            for broken in (b"", bytes(4), b"\xff" * 5, uint(len(seed), 4) + seed,
                           forge_request(seed[:-1], 2, b"bad"), forge_request(answer, 2, b""),
                           forge_request(custom(literal(answer), 1), 2, b""),
                           forge_request(constant, 3, b""), forge_request(constant, 255, b""),
                           forge_request(custom(literal(answer[:-1])), 2, b""),
                           forge_request(custom(literal(bad_main)), 2, b""),
                           forge_request(custom(literal(program(small_main, weave(b"unused", b"\x09")))), 2, b"")):
                self.assertEqual(run(forge_tool, broken, 65), b"")
            self.assertEqual(run(forge_tool, forge_request(constant, 2, b"\xff"), 70), b"")
            echo = custom(b"\x05\0\0\x08" + literal(answer))
            extended = tools["forge_extended"]
            for tool in (forge_tool, extended):
                self.assertEqual(run(tool, forge_request(echo, 2, diagnostic), 65), diagnostic)
                self.assertEqual(run(tool, forge_request(echo, 2, b"X" * 65536), 65), b"X" * 65536)
                self.assertEqual(run(tool, forge_request(echo, 2, b"X" * 65537), 70), b"")
                self.assertEqual(run(tool, forge_request(custom(literal(bad_main)), 2, b""), 65), b"")
                self.assertEqual(run(tool, forge_request(seed[:-1], 2, b""), 65), b"")
            # Check the standard host limit independently. Never retry on
            # behalf of a caller or infer the profile from the input size.
            vm_input = forge_request(seed, 2, (ROOT / "selfhost/primitive_vm.ae").read_bytes())
            self.assertEqual(run(forge_tool, vm_input, 70), b"")
            self.assertEqual(run(extended, vm_input), interpreter)
            self.assertEqual(run(extended, forge_request(seed, 2, reader_source)), reader)
            driver = tools["driver"]
            # Same source-change witness as the Rust seed self-host test.
            marker = b"  bind mutable v65 <- 0\n"
            changed = source.replace(marker, marker + b"  bind mutable v132 <- 0\n", 1)
            self.assertNotEqual(changed, source)
            variant = run(driver, b"bootstrap\n" + changed)
            verified_program(variant)
            self.assertNotEqual(variant, seed)
            self.assertEqual(variant, run(compiler, changed))
            self.assertEqual(run(driver, b"bootstrap\nbad", 65), run(compiler, b"bad", 65))
            self.assertEqual(run(driver, b"bootstrap\n\xff", 70), b"")
            self.assertEqual(run(driver, b"bootstrap\n" + source), seed)
            for invalid in (b"", b"unknown\n", b"run\n", b"verify\n" + bad_main,
                            b"run\n" + seed[:-1], b"forge\n" + b"\xff" * 5,
                            b"forge\n" + forge_request(custom(literal(bad_main)), 2, b"")):
                self.assertIn(b"AE-HOST-001", run(driver, invalid, 65))
            self.assertEqual(run(driver, b"forge\n" + forge_request(constant, 2, b"ignored")), answer)
            self.assertEqual(run(driver, b"forge\n" + forge_request(noisy, 2, b"ignored"), 65), diagnostic)
            self.assertEqual(run(driver, b"compile\nbad", 65), run(compiler, b"bad", 65))
            self.assertEqual(run(driver, b"compile\n\xff", 70), b"")
            self.assertEqual(run(driver, b"run\n" + simple(one + zero + b"\x19"), 70), b"")
            # All eval routes use the embedded compiler. Keep the guest's
            # diagnostic bytes after the result line and withhold them on faults.
            eval_names = {2: b"eval", 3: b"eval_bundle", 4: b"eval_modules"}
            message = "Hi \u03a9\U0001f600".encode()
            prefix = b'eval\nworld standalone\n\nweave main [] -> Whole:\n  speak "' + message + b'"\n  yield '
            for expression, result in ((b"0", 0), (b"difference 760 922", -162),
                                       (b"9223372036854775807", 2**63 - 1),
                                       (b"difference -9223372036854775807 1", -2**63)):
                self.assertEqual(run(driver, prefix + expression + b"\n"),
                                 f"AETHER RESULT {result}\n".encode() + message)
            for fault in (b"quotient 1 0", b"sum 9223372036854775807 1"):
                self.assertEqual(run(driver, prefix + fault + b"\n", 70), b"")
            self.assertEqual(run(driver, b"eval\n\xff", 70), b"")
            self.assertIn(b"AE-HOST-001", run(driver, b"eval_other\nbad", 65))
            for selector, direct in ((2, compiler), (3, bundle), (4, modules)):
                diagnostic = run(direct, b"bad", 65)
                self.assertEqual(run(driver, eval_names[selector] + b"\nbad", 65), diagnostic)
                self.assertTrue(diagnostic)
                self.assertEqual(run(forge_tool, forge_request(seed, selector, b"bad"), 65), diagnostic)

            cases = (
                (compiler, b"world witness\n\nweave main [] -> Whole:\n  yield product 17 19\n", (), 323),
                (compiler, ('world unicode_case\n\nweave main [] -> Whole:\n'
                            '  bind value <- "a\u03a9\U0001f600"\n  yield measure borrow value\n').encode(), (), 3),
                (bundle, (ROOT / "examples/seed-bundle-fanin.aeb").read_bytes(), ("--bundle",), 84),
                (modules, (ROOT / "examples/seed-modules-general.aem").read_bytes(), ("--modules",), 85),
                (compiler, b"world witness\n\nweave main [] -> Whole:\n  yield product 18 19\n", (), 342),
            )
            for index, (path, data, flags, expected) in enumerate(cases):
                with self.subTest(tool=path.name, case=index):
                    src = root / "source"
                    src.write_bytes(data)
                    ref = root / f"reference{index}.aeth"
                    subprocess.run([vm, "forge", SEED_PATH, src, ref, *flags],
                                   check=True, capture_output=True, timeout=120)
                    selector = {compiler: 2, bundle: 3, modules: 4}[path]
                    interpreted = run(forge_tool, forge_request(seed, selector, data))
                    self.assertEqual(interpreted, ref.read_bytes())
                    command = {2: b"compile", 3: b"bundle", 4: b"modules"}[selector]
                    self.assertEqual(run(driver, command + b"\r\n" + data), interpreted)
                    self.assertEqual(run(driver, b"verify\n" + interpreted), run(checker, interpreted))
                    self.assertEqual(run(driver, b"run\n" + interpreted), run(tools["run"], interpreted))
                    self.assertEqual(run(driver, eval_names[selector] + b"\r\n" + data),
                                     f"AETHER RESULT {expected}\n".encode())
                    direct = {2: b"bootstrap", 3: b"bootstrap_bundle", 4: b"bootstrap_modules"}[selector]
                    self.assertEqual(run(driver, direct + b"\n" + data), interpreted)
                    candidate = run(path, data)
                    self.assertEqual(candidate, ref.read_bytes())
                    functions, names, count = verified_program(candidate)
                    self.assertEqual(run(checker, candidate), b"AEV1" + bytes(4) + count.to_bytes(8, "little"))
                    self.assertEqual(execute(functions, names["main"], ()), (expected, b""))
                    emit_and_run(candidate, expected)
            self.assertEqual(list(isolated.iterdir()), [])

    def test_aether_primitive_reader(self):
        from aeth11 import ProfileError, load
        from forge_primitive import execute
        from seed_inventory import READER_SHA256
        from seed_workloads import Observer
        from test_stage0 import literal, program, uint, weave, whole
        from verify_primitive import verified_program

        vm = self._vm()
        with tempfile.TemporaryDirectory(prefix="primitive-reader-") as td:
            root = Path(td)
            reader = root / "reader.aeth"
            sample = root / "sample.aeth"

            def invoke(*args):
                return subprocess.run([str(vm), *args], capture_output=True, check=True, timeout=120).stdout

            invoke("forge", SEED_PATH, ROOT / "selfhost/primitive_reader.ae", reader)
            self.assertEqual(sha256(reader.read_bytes()).hexdigest(),
                             READER_SHA256,
                             "review reader changes or platform drift against both product compilers before repinning")
            functions, names, _ = verified_program(reader.read_bytes())

            def scan(raw):
                sample.write_bytes(raw)
                return int(invoke("call", reader, "scan_primitive", sample))

            def reference(raw):
                values, _ = load(raw)
                return sum(len(w.instructions) for w in values)

            def local(raw):
                answer, spoken = execute(functions, names["scan_primitive"], (raw,))
                self.assertEqual(spoken, b"")
                return answer

            _, catalog, _, _ = build_project_catalog(ROOT / "native-compiler.project.json")
            source, backend = root / "catalog", root / "backend.aeth"
            source.write_bytes(catalog)
            invoke("forge", SEED_PATH, source, backend, "--modules")
            for path in (SEED_PATH, reader, backend):
                with self.subTest(path=path.name):
                    raw = path.read_bytes()
                    self.assertEqual(scan(raw), reference(raw))
                    self.assertEqual(local(raw), reference(raw))

            def main(code):
                return program(weave(b"main", code))

            good = main(whole(42) + b"\x09")
            for length in range(len(good)):
                self.assertEqual(local(good[:length]), 0, length)
            worker = weave(b"worker", whole(5) + b"\x09")
            for raw in (good + b"\0", good[:4] + b"\x0c" + good[5:], program(worker, worker),
                        program(weave(b"Upper", b"\x09")), program(weave(b"x", b"\x09", result=0)),
                        program(weave(b"x", b"\x09", kind=1)), program(weave(b"x", b"\x09", effect=1)),
                        program(weave(b"x", b"\x09", locals_=b"\x02\x02")),
                        program(weave(b"x", b"\x09", params=b"\x02\x03", locals_=b"\x02\0")),
                        program(weave(b"x", b"\x09", params=b"\x02\x01", locals_=b"\x01\0")),
                        main(b""), main(b"\x03\x02"), main(b"\x05\0\0"), main(b"\x2b"),
                        main(b"\x15\x01\0\0"), main(b"\x15\0\0\x01"), main(b"\x01\xff\xff\xff\xff"),
                        main(b"\x17" + uint(1, 4)), main(b"\x16" + uint(5, 4)),
                        main(b"\x17" + uint(10, 4) + literal(b"abc")),
                        main(b"\x17" + uint(18, 4) + literal(bytes(16)))):
                with self.subTest(raw=raw):
                    with self.assertRaises(ProfileError):
                        load(raw)
                    self.assertEqual(local(raw), 0)
                    self.assertEqual(scan(raw), 0)
            for payload in (b"\x80", b"\xc0\xaf", b"\xe0\x9f\xbf", b"\xed\xa0\x80",
                            b"\xf0\x80\x80\x80", b"\xf4\x90\x80\x80", b"\xf5\x80\x80\x80", b"\xe2\x82"):
                raw = main(b"\x01" + uint(len(payload), 4) + payload)
                self.assertEqual(local(raw), 0)
                self.assertEqual(scan(raw), 0)
                self.assertEqual(scan(main(literal(payload))), 1)
            for padding in range(17):
                code = b"\x17" + uint(10 + padding, 4) + literal(bytes(padding)) + b"\x09"
                self.assertEqual(local(main(code)), 3)
            for code in (literal("\x00\u0080\u0800\ud7ff\ue000\U00010000\U0010ffff"),
                         b"\x17\0\0\0\0", b"\x15\0\0\0"):
                self.assertEqual(scan(main(code)), reference(main(code)))
            for count in (99999, 100000, 100001):
                self.assertEqual(scan(main(b"\x09" * count)), count if count <= 100000 else 0)
            for count in (255, 256, 257):
                raw = program(*(weave(f"f{i}".encode(), b"\x09") for i in range(count)))
                self.assertEqual(scan(raw), count if count <= 256 else 0)
            # The call adapter has its own 1 MB file cap. Check over-limit
            # input through the in-memory observer so its refusal is measured.
            for size in (999999, 1000000, 1000001):
                raw = main(literal(bytes(size - len(main(literal(b""))))))
                self.assertEqual(len(raw), size)
                self.assertEqual(local(raw), int(size <= 1000000))
            for size in (1023, 1024, 1025):
                raw = program(weave(b"main", b"\x09", locals_=b"\x02\0" * size))
                self.assertEqual(scan(raw), int(size <= 1024))


            # Only the locally forged and verified reader is lowered here.
            # None of the malformed input fixtures become machine code.
            self.assertEqual(invoke("run", reader).strip(), b"42")
            self.assertEqual(execute(functions, names["main"], ()), (42, b""))
            checker = None
            if os.name == "nt" or sys.platform.startswith("linux"):
                windows = os.name == "nt"
                target = "compile_pe64" if windows else "compile_elf64"
                image = invoke("call", backend, target, reader)
                self.assertTrue(image.startswith(b"MZ" if windows else b"\x7fELF"))
                native = root / ("reader.exe" if windows else "reader")
                native.write_bytes(image)
                native.chmod(0o700)
                process = subprocess.run([str(native)], capture_output=True, timeout=10)
                self.assertEqual((process.returncode, process.stdout, process.stderr), (42, b"", b""))

                # Emit both formats from the pinned reader. Only stdin varies.
                elf = invoke("call", backend, "verifier_linux", reader)
                pe = invoke("call", backend, "verifier_windows", reader)

                def word(image, offset, width=4):
                    return int.from_bytes(image[offset:offset + width], "little")

                self.assertEqual(word(elf, 56, 2), 3)
                self.assertEqual(word(elf, 24, 8), 0x400000 + 232)
                self.assertEqual(word(elf, 96, 8), len(elf))
                self.assertLess(len(elf), 0x200000)
                self.assertEqual([word(elf, i) for i in (68, 120, 124, 136, 152, 160, 176, 180)],
                                 [5, 1, 6, 0x600000, 0, 33 << 20, 0x6474E551, 6])
                self.assertEqual(word(pe, 376), (33 << 20) + 4096)
                self.assertEqual(word(pe, 144), word(pe, 380) + word(pe, 376))
                self.assertEqual(word(pe, 404) & 0xE0000000, 0xC0000000)
                self.assertEqual(word(pe, 364) & 0xE0000000, 0x60000000)
                self.assertEqual(word(pe, 300), 48)
                checker = root / ("verify.exe" if windows else "verify")
                from build_verifier import build
                produced = build(vm, "windows" if windows else "linux")
                self.assertEqual(produced, pe if windows else elf)
                checker.write_bytes(produced)
                checker.chmod(0o700)

                # Observe the minimum successful logical scratch limit.
                # Every other byte of the image stays fixed. Run only the
                # platform's own executable, with the same pinned reader.
                ceiling = 32 << 20
                request = root / "request"
                probe_image = root / ("probe.exe" if windows else "probe")
                seed_bytes = SEED_PATH.read_bytes()
                reader_bytes = reader.read_bytes()

                byte_budget = 32 << 30

                def limited(limit, platform, work=byte_budget):
                    request.write_bytes(uint(limit, 4) + uint(work, 8) + reader_bytes)
                    return invoke("call", backend, "limited_" + platform, request)

                for platform, original in (("linux", elf), ("windows", pe)):
                    self.assertEqual(limited(ceiling, platform), original)
                    self.assertEqual(limited(ceiling + 1, platform), b"")
                    self.assertEqual(limited(0xFFFFFFFF, platform), b"")

                    self.assertEqual(limited(ceiling, platform, byte_budget + 1), b"")
                    self.assertEqual(limited(ceiling, platform, (1 << 64) - 1), b"")

                def fits(limit, work=byte_budget):
                    image = limited(limit, "windows" if windows else "linux", work)
                    expected = produced
                    for setup, value, width in ((bytes.fromhex("4d8db424000010004d8dae"), limit, 4),
                                                (bytes.fromhex("41ba00e1f50549bc"), work, 8)):
                        self.assertEqual(produced.count(setup), 1)
                        offset = produced.index(setup) + len(setup)
                        expected = expected[:offset] + uint(value, width) + expected[offset + width:]
                    self.assertEqual(image, expected)
                    probe_image.write_bytes(image)
                    probe_image.chmod(0o700)
                    proc = subprocess.run([str(probe_image)], input=seed_bytes, capture_output=True,
                                          timeout=15, check=True)
                    self.assertEqual(proc.stderr, b"")
                    if proc.stdout == b"AEV1" + uint(1, 4) + uint(254, 8):
                        return False
                    self.assertEqual(proc.stdout, b"AEV1" + uint(0, 4) + uint(27204, 8))
                    return True

                low, high = 0, ceiling
                self.assertFalse(fits(low))
                self.assertTrue(fits(high))
                while high - low > 1:
                    middle = (low + high) // 2
                    if fits(middle):
                        high = middle
                    else:
                        low = middle
                print("Native seed verifier scratch bytes", high, flush=True)
                self.assertEqual((low, high), (7_275_329, 7_275_330))

                def check_stdin(raw, expected):
                    proc = subprocess.run([str(checker)], input=raw, capture_output=True, timeout=15)
                    record = b"AEV1" + uint(0 if expected else 2, 4) + uint(expected, 8)
                    self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (0, record, b""))

                for raw in (b"", b"bad", SEED_PATH.read_bytes()[:-1], good + b"\0"):
                    check_stdin(raw, 0)
                # A truncated read at the cap would accept the last input.
                suffix = b"\x1d\x09"
                overhead = len(main(literal(b"") + suffix))
                for size in (999999, 1000000):
                    full = main(literal(bytes(size - overhead)) + suffix)
                    self.assertEqual(len(full), size)
                    check_stdin(full, 3)
                check_stdin(full + b"\0", 0)

                # Write-only stdin is an I/O failure, distinct from EOF.
                with (root / "write-only").open("wb") as sink:
                    proc = subprocess.run([str(checker)], stdin=sink, capture_output=True, timeout=15)
                self.assertEqual((proc.returncode, proc.stdout, proc.stderr),
                                 (0, b"AEV1" + uint(3, 4) + bytes(8), b""))

                # Target the interior of the final literal, past the last
                # encoded instruction boundary. Reject without an arena fault.
                check_stdin(main(b"\x17" + uint(2000, 4) + literal(bytes(4096))), 0)
                # Deduplicate repeated targets. A branch-only loop has no yield.
                check_stdin(main((b"\x17" + uint(0, 4)) * 5000), 0)
                # Collection lets the default checker reject this workload
                # on its merits. A smaller arena still reports a checked fault.
                many = main(b"".join(b"\x17" + uint(i * 5, 4) for i in range(5000)))
                check_stdin(many, 0)
                probe_image.write_bytes(limited(high, "windows" if windows else "linux"))
                proc = subprocess.run([str(probe_image)], input=many, capture_output=True, timeout=15)
                self.assertEqual((proc.returncode, proc.stdout, proc.stderr),
                                 (0, b"AEV1" + uint(1, 4) + uint(254, 8), b""))

                # Visit even PCs then odd PCs. Retain thousands of distinct
                # non-linear destinations across several compactions.
                order = list(range(0, 5000, 2)) + list(range(1, 5000, 2)) + [5000]
                targets = dict(zip(order, order[1:]))
                jumps = b"".join(b"\x17" + uint(targets[i] * 5, 4) for i in range(5000))
                valid_chain = main(jumps + whole(42) + b"\x09")
                self.assertEqual(verified_program(valid_chain)[2], 5002)
                check_stdin(valid_chain, 5002)
                # An unconditional branch to the following instruction
                # cannot erase the join from an independent incoming edge.
                conflict = b"\x03\x01\x16" + uint(21, 4) + whole(1) + b"\x17" + uint(21, 4)
                check_stdin(main(conflict + b"\x09"), 0)
                dense = b"".join(b"\x17" + uint(i * 5, 4) for i in range(1, 100000))
                for count in (99999, 100000, 100001):
                    chain = main(dense[:5 * (count - 2)] + whole(42) + b"\x09")
                    check_stdin(chain, count if count <= 100000 else 0)

                # The same limit applies when every edge except the last
                # goes somewhere other than the following instruction.
                for hops in (99997, 99998, 99999):
                    order = list(range(0, hops, 2)) + list(range(1, hops, 2)) + [hops]
                    targets = dict(zip(order, order[1:]))
                    code = b"".join(b"\x17" + uint(targets[i] * 5, 4) for i in range(hops))
                    chain = main(code + whole(42) + b"\x09")
                    if hops <= 99998:
                        self.assertEqual(verified_program(chain)[2], hops + 2)
                    else:
                        with self.assertRaises(ProfileError):
                            verified_program(chain)
                    check_stdin(chain, hops + 2 if hops <= 99998 else 0)

                # Revisit empty and nonempty states on both sides of the
                # wide-table threshold, including conflicting pending paths.
                for hops in (19994, 19995, 20001):
                    pad = dense[:5 * hops]
                    pc = len(pad)
                    empty = b"\x03\x01\x16" + uint(pc + 7, 4)
                    pair = whole(7) + b"\x03\x01\x16" + uint(pc + 23, 4)
                    check_stdin(main(pad + empty + pair + b"\x09"), hops + 6)
                    split = b"\x03\x01\x16" + uint(pc + 16, 4)
                    check_stdin(main(pad + split + whole(7) + b"\x09"), 0)
                    # Pre-mark an empty common state before a second join
                    # receives incompatible empty and singleton stacks.
                    split2 = b"\x03\x01\x16" + uint(pc + 23, 4)
                    check_stdin(main(pad + empty + split2 + whole(7) + b"\x09"), 0)

                # Leave a hole before a 900k payload. Two slots alias the
                # payload while 100 loop iterations overwrite another slot.
                # The destination overlaps the old source on the first move.
                def local_op(op, slot):
                    return bytes([op]) + uint(slot, 2)

                def part(start, stop):
                    return local_op(5, 0) + whole(start) + whole(stop) + b"\x1f"

                def read_at(slot, index):
                    return local_op(5, slot) + whole(index) + b"\x1e"

                code = part(0, 400000) + local_op(4, 1) + part(1, 900001) + local_op(4, 2)
                code += local_op(5, 2) + local_op(4, 3) + whole(100) + local_op(4, 4)
                loop = len(code)
                code += part(0, 999999) + local_op(7, 1)
                code += local_op(5, 4) + whole(1) + b"\x0b" + local_op(7, 4)
                code += whole(0) + local_op(5, 4) + b"\x0d\x16" + uint(len(code) + 23, 4)
                code += b"\x17" + uint(loop, 4)
                code += local_op(5, 2) + whole(0) + whole(42) + b"\x28" + local_op(7, 2)
                code += read_at(2, 0) + read_at(3, 0) + b"\x0a" + read_at(3, 899999) + b"\x0a"
                code += read_at(1, 0) + b"\x0a" + read_at(0, 0) + b"\x0a\x09"
                fixture = program(weave(b"main", whole(0) + b"\x09"),
                                  weave(b"verify_primitive", code, params=b"\x04\x02",
                                        locals_=b"\x04\0\x04\x01\x04\x01\x04\0\x02\x01"))
                fixture_functions, indices, _ = verified_program(fixture)
                payload = b"\x07\x0b" + bytes(899998) + b"\x0d" + bytes(99999)
                self.assertEqual(execute(fixture_functions, indices["verify_primitive"], (payload,)), (80, b""))
                sample.write_bytes(fixture)
                probe_image.write_bytes(invoke("call", backend, "verifier_windows" if windows else
                                               "verifier_linux", sample))
                proc = subprocess.run([str(probe_image)], input=payload, capture_output=True, timeout=15)
                self.assertEqual((proc.returncode, proc.stdout, proc.stderr),
                                 (0, b"AEV1" + uint(0, 4) + uint(80, 8), b""))

                # Absence, duplication and incorrect calling conventions fail closed.
                name = b"verify_primitive"
                valid = weave(name, whole(1) + b"\x09", params=b"\x04\x02", locals_=b"\x04\0")
                for raw in (good, program(valid, valid), program(weave(name, whole(1) + b"\x09")),
                            program(weave(name, b"\x09", params=b"\x04\x02", result=3,
                                          locals_=b"\x04\0"))):
                    sample.write_bytes(raw)
                    self.assertEqual(invoke("call", backend, "verifier_linux", sample), b"")

            def typed(raw, accepted, probe=None):
                if accepted:
                    expected = verified_program(raw)[2]
                else:
                    with self.assertRaises(ProfileError):
                        verified_program(raw)
                    expected = 0
                sample.write_bytes(raw)
                self.assertEqual(int(invoke("call", reader, "verify_primitive", sample)), expected)
                if checker is not None:
                    check_stdin(raw, expected)
                answer = execute(functions, names["verify_primitive"], (raw,), observer=probe)
                self.assertEqual(answer, (expected, b""))

            for path in (SEED_PATH, reader, backend):
                with self.subTest(typed=path.name):
                    probe = Observer() if path == SEED_PATH else None
                    typed(path.read_bytes(), True, probe)
                    if probe:
                        print("Seed verifier workload", probe.result, flush=True)
                        if checker is not None:
                            work = probe.result["charged_work"]
                            self.assertTrue(fits(ceiling, work))
                            self.assertFalse(fits(ceiling, work - 1))
                        self.assertLess(probe.result["logical_result_bytes"], 50_000_000)
                        self.assertLess(probe.result["charged_work"], 80_000_000)
                        self.assertLess(probe.result["peak_unique_payload"], 500_000)


            # The two joins have the same hash bucket and different states.
            # Both the stored full state and the repeated-state encoding are revisited.
            for distance in (256, 1024, 2048):
                a = b"\x03\x01\x16" + uint(7, 4)
                b = whole(1) + b"\x03\x01\x16" + uint(7 + distance, 4)
                # Each pack64/extent pair preserves one Whole.
                code = a + b + b"\x2a\x1d" * ((distance - len(b)) // 2) + b"\x09"
                self.assertEqual(len(code), 8 + distance)
                typed(main(code), True)
                # Shift the second target into its own operand.
                self.assertEqual(local(main(a + b[:-4] + uint(20, 4) + code[len(a+b):])), 0)
            # First join at 5 has an empty operand stack. Keep a compact
            # pending state below a full one and pop both in LIFO order.
            for hops in range(1, 5):
                jumps = b"".join(b"\x17" + uint(5 * (n + 1), 4) for n in range(hops))
                pc = len(jumps)
                outer = b"\x03\x01\x16" + uint(pc + 24, 4)
                inner = whole(3) + b"\x03\x01\x16" + uint(pc + 23, 4)
                typed(main(jumps + outer + inner + b"\x09" + whole(4) + b"\x09"), True)
                conflict = b"\x03\x01\x16" + uint(pc + 23, 4)
                typed(main(jumps + conflict + inner + b"\x09"), False)
            # A loop has a conditional exit at pc 12 and a back edge to pc 0.
            loop = b"\x03\x01\x16" + uint(12, 4) + b"\x17" + uint(0, 4)
            typed(main(loop + whole(7) + b"\x09"), True)
            typed(main(b"\x03\x01\x16" + uint(7, 4) + whole(7) + b"\x09"), True)
            typed(main(whole(5) + b"\x17" + uint(19, 4) + b"\x17" + uint(24, 4)
                       + b"\x17" + uint(14, 4) + b"\x09"), True)
            store, load_slot, move, revise = (bytes((tag, 0, 0)) for tag in range(4, 8))
            initialized = whole(1) + store
            for bad in (good + b"x", program(worker), program(weave(b"main", b"\x03\x01\x09", result=3)),
                        program(worker, weave(b"main", b"\x15\0\0\0\x09"), weave(b"compile", whole(1) + b"\x09")),
                        main(b"\x17\0\0\0\0"), main(whole(0)), main(b"\x09"), main(b"\x0a\x09"),
                        main(whole(1) * 2 + b"\x09"), main(whole(1) + b"\x09\x09"),
                        main(whole(1) + b"\x03\x01\x0e\x09"), main(literal(b"x") + b"\x14\x11\x09"),
                        main(whole(1) + b"\x16" + uint(14, 4) + whole(0) + b"\x09"),
                        main(b"\x03\x01\x16" + uint(16, 4) + whole(1) + whole(2) + b"\x09"),
                        main(b"\x03\x01\x16" + uint(21, 4) + whole(1) + b"\x17" + uint(0, 4)
                             + whole(0) + b"\x09"),
                        program(weave(b"main", literal("wrong") + b"\x15\x01\0\x01\x09"),
                                weave(b"callee", load_slot + b"\x09", params=b"\x02\x01", locals_=b"\x02\0"))):
                with self.subTest(rejected=bad[:64]):
                    typed(bad, False)
            for code in (load_slot, move, initialized * 2 + load_slot,
                         initialized + move + load_slot + b"\x0a",
                         initialized + whole(2) + revise + load_slot,
                         b"\x03\x01" + store + load_slot,
                         b"\x03\x01\x16" + uint(19, 4) + initialized + whole(3),
                         initialized + b"\x03\x01\x16" + uint(24, 4) + move + b"\x14\x08" + whole(3)):
                typed(program(weave(b"main", code + b"\x09", locals_=b"\x02\0")), False)
            typed(program(weave(b"main", initialized + whole(2) + revise + move + b"\x09",
                                locals_=b"\x02\x01")), True)
            for depth in (255, 256, 257):
                typed(main(whole(1) * depth + b"\x0a" * (depth - 1) + b"\x09"), depth <= 256)
            # Incoming depths on the pushes, reductions and final yield sum
            # to 250 squared. Each pack/extent pair adds twice its depth.
            for delta in (-1, 0, 1):
                code = whole(1) * 250 + b"\x2a\x1d" * (1875 - int(delta < 0))
                code += b"\x0a" + b"\x2a\x1d" * int(delta < 0) + b"\x0a" * 248
                if delta:
                    code += b"\x17" + uint(len(code) + 5, 4)
                typed(main(code + b"\x09"), delta <= 0)
            # All scalar transfer shapes are compared independently of reachability
            # in today's seed. Corrupt each operand one at a time.
            from verify_primitive import SIGNATURES
            for op, (inputs, outputs) in SIGNATURES.items():
                for tags in (inputs, *(inputs[:i] + (tag % 4 + 1,) + inputs[i+1:]
                                       for i, tag in enumerate(inputs))):
                    with self.subTest(op=op, tags=tags):
                        state = bytes((0, *tags))
                        result = execute(functions, names["scalar_step"], (state, 1, op))
                        self.assertEqual(result, (bytes((0, *outputs)) if tags == inputs else b"", b""))
                if inputs:
                    result = execute(functions, names["scalar_step"], (b"\0", 1, op))
                    self.assertEqual(result, (b"", b""))

    def test_native_guest_output(self):
        import struct
        from forge_primitive import execute
        from test_stage0 import literal, program, weave, whole
        from verify_primitive import ProfileError, verified_program

        vm = self._vm()
        with tempfile.TemporaryDirectory(prefix="aether-guest-") as td:
            root = Path(td)
            catalog, backend, guest = (root / name for name in ("catalog", "backend.aeth", "guest.aeth"))
            catalog.write_bytes(build_project_catalog(ROOT / "native-compiler.project.json")[1])

            def invoke(*args):
                return subprocess.check_output([vm, *args], timeout=120)

            invoke("forge", SEED_PATH, catalog, backend, "--modules")
            verified_program(backend.read_bytes())

            def check(raw, value, output, *, speak=True):
                weaves, names, _ = verified_program(raw)
                if value is None:
                    with self.assertRaises(ProfileError):
                        execute(weaves, names["main"], ())
                    expected = struct.pack("<4sIqI", b"AEG1", 1, 254, 0)
                else:
                    self.assertEqual(execute(weaves, names["main"], ()), (value, output))
                    expected = struct.pack("<4sIqI", b"AEG1", 0, value, len(output)) + output
                guest.write_bytes(raw)
                for target in ("windows", "linux"):
                    if speak:
                        self.assertEqual(invoke("call", backend, "report_" + target, guest), b"")
                    image = invoke("call", backend, "guest_" + target, guest)
                    self.assertTrue(image.startswith(b"MZ" if target == "windows" else b"\x7fELF"))
                    if (target == "windows" and os.name != "nt" or
                            target == "linux" and not sys.platform.startswith("linux")):
                        continue
                    path = root / ("guest.exe" if os.name == "nt" else "guest")
                    path.write_bytes(image)
                    path.chmod(0o700)
                    result = subprocess.run([path], cwd=root, env={}, capture_output=True, timeout=10)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, expected, b""))
                    if value == 254:
                        with guest.open("rb") as blocked:
                            failed = subprocess.run([path], cwd=root, env={}, stdout=blocked,
                                                    stderr=subprocess.PIPE, timeout=10)
                        self.assertEqual(failed.returncode, 74)
                        self.assertEqual(guest.read_bytes(), raw)

            def main(code):
                return program(weave(b"main", code + b"\x09"))

            # Whole-seed code-size regression. Only lower the reviewed
            # compiler. This exercises its main entry, not a forge call.
            from seed_inventory import PINS
            seed_bytes = SEED_PATH.read_bytes()
            self.assertEqual(sha256(seed_bytes).hexdigest(), PINS["seed/aether_seed.aeth"])
            check(seed_bytes, 0, b"", speak=False)
            check(main(whole(-1)), -1, b"", speak=False)
            check(main(literal("") + b"\x08" + whole(254)), 254, b"")
            text = "line\n\0\u20ac\U00010000"
            helper = weave(b"child", literal(text) + b"\x08" + whole(42) + b"\x09")
            prefix = literal("first") + b"\x08"
            check(program(weave(b"main", prefix + b"\x15\x01\0\0\x09"), helper),
                  42, b"first" + text.encode())
            check(main(prefix + whole(1) + whole(0) + b"\x19"), None, b"")
            for size in (65535, 65536, 65537):
                data = "x" * (size - 8) + "\u20ac"
                code = prefix + literal(data) + b"\x08" + whole(-(1 << 63))
                check(main(code), -(1 << 63) if size <= 65536 else None, b"first" + data.encode())

    def test_native_whole_report_transport(self):
        import struct
        from forge_primitive import execute
        from test_stage0 import literal, program, weave, whole
        from verify_primitive import ProfileError, verified_program

        vm = self._vm()
        with tempfile.TemporaryDirectory(prefix="aether-result-") as td:
            root = Path(td)
            catalog, backend, guest = (root / name for name in ("catalog", "backend.aeth", "guest.aeth"))
            catalog.write_bytes(build_project_catalog(ROOT / "native-compiler.project.json")[1])
            subprocess.run([vm, "forge", SEED_PATH, catalog, backend, "--modules"],
                           check=True, capture_output=True, timeout=120)
            functions, names, _ = verified_program(backend.read_bytes())

            def export(name, data):
                symbol, = [key for key in names if key.endswith("_" + name)]
                return execute(functions, names[symbol], (data,))

            def packet(kind, value):
                return struct.pack("<4sIq", b"AER1", kind, value)

            def run_case(raw, expected, *, native_limit=False):
                plan, entries, _ = verified_program(raw)
                if expected is None:
                    with self.assertRaises(ProfileError):
                        execute(plan, entries["main"], ())
                    reference = packet(1, 254)
                else:
                    self.assertEqual(execute(plan, entries["main"], ()), (expected, b""))
                    reference = packet(1, 254) if native_limit else packet(0, expected)
                native_case(raw, expected, native_limit, reference)

            def native_case(raw, expected, native_limit, reference):
                guest.write_bytes(raw)
                for windows in (False, True):
                    emitter = "report_windows" if windows else "report_linux"
                    image = subprocess.check_output([vm, "call", backend, emitter, guest], timeout=30)
                    self.assertTrue(image.startswith(b"MZ" if windows else b"\x7fELF"))
                    if windows:
                        # Resolve the import directory and both thunk tables.
                        rva, offset = struct.unpack_from("<I4xI", image, 380)
                        self.assertEqual(struct.unpack_from("<II", image, 296), (rva + 56, 32))
                        self.assertEqual(struct.unpack_from("<I8xII", image, offset),
                                         (rva + 160, rva + 88, rva + 56))
                        for table in (56, 160):
                            addresses = struct.unpack_from("<4Q", image, offset + table)
                            self.assertEqual(addresses[-1], 0)
                            self.assertEqual([image[offset + slot - rva + 2:].split(b"\0", 1)[0]
                                              for slot in addresses[:3]],
                                             [b"ExitProcess", b"GetStdHandle", b"WriteFile"])
                    if windows != (os.name == "nt") or (not windows and not sys.platform.startswith("linux")):
                        continue
                    path = root / ("report.exe" if windows else "report")
                    path.write_bytes(image)
                    path.chmod(0o700)
                    result = subprocess.run([path], cwd=root, env={}, capture_output=True, timeout=10)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, reference, b""))
                    self.assertEqual(export("report_kind", result.stdout), (int(expected is None or native_limit), b""))
                    value = b"" if expected is None or native_limit else struct.pack("<q", expected)
                    self.assertEqual(export("success_bytes", result.stdout), (value, b""))
                    if expected == 254:
                        with guest.open("rb") as readonly:
                            failed = subprocess.run([path], cwd=root, env={}, stdout=readonly,
                                                    stderr=subprocess.PIPE, timeout=10)
                        self.assertEqual(failed.returncode, 74)
                        self.assertEqual(guest.read_bytes(), raw)

            # Opt-in checked Text. Scalar indices include embedded NUL,
            # combining sequences, surrogate boundaries and the final scalar.
            text = "\0A\x7f\x80\u07ff\u0800\ud7ff\ue000\uffff\U00010000\U0010ffffe\u0301"
            for value in ("", "ASCII", text):
                cases = [(literal(value) + b"\x11", len(value)),
                         (literal(value) + b"\x20\x1d", len(value.encode())),
                         (literal(value.encode()) + b"\x21\x11", len(value))]
                for code, expected in cases:
                    run_case(program(weave(b"main", code + b"\x09")), expected)
            for i in (-1, *range(len(text)), len(text), (1 << 63) - 1):
                code = literal(text) + whole(i) + b"\x12\x09"
                run_case(program(weave(b"main", code)), ord(text[i]) if 0 <= i < len(text) else -1)
            for malformed in (b"\x80", b"\xbf", b"\xc0\x80", b"\xc1\xbf", b"\xc2", b"\xc2A",
                              b"\xe0\x80\x80", b"\xe0\xa0", b"\xed\xa0\x80", b"\xed\xbf\xbf",
                              b"\xf0\x80\x80\x80", b"\xf0\x90\x80", b"\xf4\x90\x80\x80",
                              b"\xf5\x80\x80\x80", b"\xff"):
                run_case(program(weave(b"main", literal(b"ok" + malformed) + b"\x21\x11\x09")), None)
            # A returned Text handle, a local and a fresh decode must use
            # content equality, including canonical-equivalent distinct text.
            for rhs in (text, text[:-2] + "\xe9", "x" * len(text.encode())):
                helper = weave(b"as_text", b"\x05\0\0\x21\x09", params=b"\x04\x02",
                               locals_=b"\x04\0", result=1)
                prefix = literal(text.encode()) + b"\x15\x01\0\x01\x04\0\0"
                for pair in (literal(rhs) + b"\x05\0\0", b"\x05\0\0" + literal(rhs.encode()) + b"\x15\x01\0\x01"):
                    head = prefix + pair + b"\x0e\x16"
                    arm = struct.pack("<I", len(head) + 14) + whole(1) + b"\x09" + whole(0) + b"\x09"
                    run_case(program(weave(b"main", head + arm, locals_=b"\x01\0"), helper), int(text == rhs))

            # Decimal parsing uses a negative accumulator for signed MIN.
            for digits in ("0", "42", "-17", "-9223372036854775808", "9223372036854775807"):
                run_case(program(weave(b"main", literal(digits) + b"\x23\x09")), int(digits))
            for digits in ("", "-", "+1", "-0", "00", "-01", " 1", "1\n", "1a", "\0", "\u0661",
                           "-9223372036854775809", "9223372036854775808", "9" * 21):
                run_case(program(weave(b"main", literal(digits) + b"\x23\x09")), None)
            # Compare complete Text after cut, including a checked return
            # of frame-owned Text. Cover signed clamping and empty ranges.
            for start, stop in ((-(1 << 63), (1 << 63) - 1), (1, 4), (2, 2), (3, 1),
                                (9, 12), (12, 99), (0, 0), (1, -1), (99, 120)):
                joined = literal(text[:4]) + literal(text[4:]) + b"\x10"
                clipped = joined + whole(start) + whole(stop) + b"\x13\x09"
                helper = weave(b"part", clipped, result=1)
                expected = text[max(0, start):max(0, stop)]
                head = b"\x15\x01\0\0" + literal(expected) + b"\x0e\x16"
                arms = struct.pack("<I", len(head) + 14) + whole(1) + b"\x09" + whole(0) + b"\x09"
                run_case(program(weave(b"main", head + arms), helper), 1)
            for subject, needle in (("", ""), ("ababa", "aba"), (text * 2, text[3:7]),
                                    (text, "\0"), (text, text[-1]), (text, ""), ("foo", text)):
                for start in (-1, 0, 1, 3, len(subject), (1 << 63) - 1):
                    body = literal(subject) + literal(needle) + whole(start) + b"\x22\x09"
                    expected = subject.find(needle, min(len(subject), max(0, start)))
                    run_case(program(weave(b"main", body)), expected)

            for value in (0, -1, 1, -17, 12000, -(1 << 63), (1 << 63) - 1):
                run_case(program(weave(b"main", whole(value) + b"\x14\x23\x09")), value)
            for source, expected in ((b"\x03\0", "dim"), (b"\x03\1", "bright"),
                                     (whole(1) + whole(2) + b"\x0d", "bright"),
                                     (literal(text) + literal(text) + b"\x0e", "bright"),
                                     (literal(text), text)):
                head = source + b"\x14" + literal(expected) + b"\x0e\x16"
                arms = struct.pack("<I", len(head) + 14) + whole(1) + b"\x09" + whole(0) + b"\x09"
                run_case(program(weave(b"main", head + arms)), 1)

            # Overloaded render must refuse an ambiguous direct producer.
            ambiguous = whole(1) + b"\x17" + struct.pack("<I", 14) + b"\x14\x11\x09"
            guest.write_bytes(program(weave(b"main", ambiguous)))
            verified_program(guest.read_bytes())
            for emitter in ("report_windows", "report_linux"):
                self.assertEqual(subprocess.check_output([vm, "call", backend, emitter, guest], timeout=30), b"")

            # Main counts as one frame, and a return restores that slot.
            for depth in (63, 64, 65):
                chain = program(*(weave(b"main" if i == 0 else f"f{i}".encode(),
                                        (bytes((21, i+1, 0, 0)) if i+1 < depth else whole(42)) + b"\x09")
                                  for i in range(depth)))
                run_case(chain, 42 if depth <= 64 else None)
            # Probe large frames without skipping a Windows guard page.
            run_case(program(weave(b"main", whole(42) + b"\x09", locals_=b"\x02\0" * 1024)), 42)

            def countdown(n, padding):
                # Two setup instructions. Each iteration uses load, call,
                # constant, yield, difference, revise, constant, load, less,
                # conditional jump and (except on the last pass) a back edge.
                code = whole(n) + b"\x04\0\0"
                start = len(code)
                code += b"\x05\0\0\x15\x01\0\0\x0b\x07\0\0" + whole(0) + b"\x05\0\0\x0d"
                code += b"\x16" + struct.pack("<I", len(code) + 10) + b"\x17" + struct.pack("<I", start)
                for _ in range(padding):
                    code += b"\x17" + struct.pack("<I", len(code) + 5)
                return program(weave(b"main", code + whole(42) + b"\x09", locals_=b"\x02\x01"),
                               weave(b"one", whole(1) + b"\x09"))

            # Independently confirm 11*n + 3 + padding on a small workload.
            for n in (1, 4, 80):
                probe = countdown(n, 9)
                plan, entries, _ = verified_program(probe)
                cost = 11*n + 12
                self.assertEqual(execute(plan, entries["main"], (), fuel=cost), (42, b""))
                with self.assertRaisesRegex(ProfileError, "fuel exhausted"):
                    execute(plan, entries["main"], (), fuel=cost - 1)
                run_case(probe, 42)
            for padding in (8, 9, 10):
                # 99,999,999 through 100,000,001. Avoid a 100M-step
                # Python execution by using the counted fixture above.
                probe = countdown(9_090_908, padding)
                verified_program(probe)
                fault = padding == 10
                native_case(probe, 42, fault, packet(1, 254) if fault else packet(0, 42))

            minimum, maximum = -(1 << 63), (1 << 63) - 1
            for value in (0, 254, 255, -1, minimum, maximum, 0x123456789ABCDEF):
                with self.subTest(value=value):
                    run_case(program(weave(b"main", whole(value) + b"\x09")), value)
            for op, left, right, answer in (
                    (10, maximum, 1, None), (11, minimum, 1, None), (12, minimum, -1, None),
                    (25, 1, 0, None), (26, 1, 0, None), (25, minimum, -1, None), (26, minimum, -1, None),
                    (10, maximum, 0, maximum), (11, minimum, 0, minimum), (12, -3, 5, -15),
                    (25, -7, 3, -2), (26, -7, 3, -1), (25, 21, -1, -21)):
                with self.subTest(op=op, left=left, right=right):
                    body = whole(left) + whole(right) + bytes([op, 9])
                    run_case(program(weave(b"main", b"\x15\x01\0\0\x09"), weave(b"leaf", body)), answer)
            run_case(program(weave(b"main", literal(b"x") + whole(0) + b"\x26\x09")), None)
            # The callee creates 70 KB then returns a four-byte slice. Two
            # calls exhaust a monotonic 128 KiB region even with no live leak.
            param = b"\x04\x02"
            slot = b"\x04\0"
            load_slot = b"\x05\0\0"
            call = load_slot + b"\x15\x01\0\x01"
            big = literal(b"\x2a\0\0\0" * 17500)
            copy = load_slot + whole(0) + whole(70000) + b"\x1f"
            tiny = copy + whole(0) + whole(4) + b"\x1f"
            helper = weave(b"tiny", tiny + b"\x09", params=param, result=4, locals_=slot)
            root_code = big + b"\x04\0\0" + call * 2 + b"\x1b" + whole(4) + b"\x27\x09"
            run_case(program(weave(b"main", root_code, locals_=slot), helper), 42)
            scalar = weave(b"size", copy + b"\x1d\x09", params=param, locals_=slot)
            sizes = big + b"\x04\0\0" + call * 2 + b"\x0a\x09"
            run_case(program(weave(b"main", sizes, locals_=slot), scalar), 140000)
            # Caller-owned bytes escape by identity. A four-byte temporary
            # precedes a larger result in the overlapping relocation case.
            data = bytes(range(64))
            for inner in (load_slot, literal(data), whole(9) + b"\x25\x04\x01\0" + copy):
                child = weave(b"child", inner + b"\x09", params=param, result=4, locals_=slot * 2)
                producer = literal(data) + whole(0) + whole(64) + b"\x1f\x04\0\0"
                consumer = producer + call + call + b"\x1b" + whole(124) + b"\x27\x09"
                run_case(program(weave(b"main", consumer, locals_=slot), child), 0x3f3e3d3c)
            # Exact fit is accepted. A single additional payload byte faults.
            for size in (131068, 131069):
                code = literal(bytes(size)) + whole(0) + whole(size) + b"\x1f\x1d\x09"
                raw = program(weave(b"main", code))
                run_case(raw, size, native_limit=size > 131068)
            valid = packet(0, 254)
            for bad in ([valid[:i] for i in range(16)] +
                        [valid + b"x", b"AER2" + valid[4:], packet(2, 1), packet(1, 0),
                         packet(1, -1), packet(1, (1 << 32) + 254), packet(256, 254)]):
                self.assertEqual(export("report_kind", bad), (-1, b""))
                self.assertEqual(export("success_bytes", bad), (b"", b""))


    def test_seed_two_generation_fixpoint_zero_rust_zero_python(self) -> None:
        vm = self._vm()
        seed_bytes = SEED_PATH.read_bytes()
        seed_sha = sha256(seed_bytes).hexdigest()

        v_proc = subprocess.run([str(vm), "verify", str(SEED_PATH)], check=True, capture_output=True, text=True, timeout=30)
        self.assertIn("OK weaves=90", v_proc.stdout)

        r_proc = subprocess.run([str(vm), "run", str(SEED_PATH)], check=True, capture_output=True, text=True, timeout=30)
        self.assertEqual(r_proc.stdout.strip(), "0")

        with tempfile.TemporaryDirectory(prefix="aether-c99-fix-") as td:
            tmp = Path(td)
            gen1 = tmp / "gen1.aeth"
            gen2 = tmp / "gen2.aeth"
            subprocess.run([str(vm), "forge", str(SEED_PATH), str(SEED_SOURCE_PATH), str(gen1)], check=True, capture_output=True, timeout=120)
            subprocess.run([str(vm), "forge", str(gen1), str(SEED_SOURCE_PATH), str(gen2)], check=True, capture_output=True, timeout=120)
            self.assertEqual(sha256(gen1.read_bytes()).hexdigest(), seed_sha)
            self.assertEqual(sha256(gen2.read_bytes()).hexdigest(), seed_sha)

            # Compile and run a guest program using gen2.aeth in C99 VM
            guest_src = tmp / "guest.ae"
            guest_aeth = tmp / "guest.aeth"
            guest_src.write_bytes(
                (
                    "world c99_guest\n\n"
                    "weave main [] -> Whole:\n"
                    "  bind mutable a <- 0\n"
                    "  bind mutable b <- 1\n"
                    "  bind mutable i <- 0\n"
                    "  bind mutable t <- 0\n"
                    "  while less i 10:\n"
                    "    revise t <- sum a b\n"
                    "    revise a <- b\n"
                    "    revise b <- t\n"
                    "    revise i <- sum i 1\n"
                    "  yield a\n"
                ).encode("utf-8")
            )
            subprocess.run([str(vm), "forge", str(gen2), str(guest_src), str(guest_aeth)], check=True, capture_output=True, timeout=30)
            g_run = subprocess.run([str(vm), "run", str(guest_aeth)], check=True, capture_output=True, text=True, timeout=30)
            self.assertEqual(g_run.stdout.strip(), "55")

    def test_records_utf8_and_platform_modules_and_fail_closed(self) -> None:
        vm = self._vm()
        with tempfile.TemporaryDirectory(prefix="aether-c99-plat-") as td:
            tmp = Path(td)

            # Record schemas + UTF-8 multi-byte codepoint ops in C99 VM
            rec_src = tmp / "rec_utf8.ae"
            rec_aeth = tmp / "rec_utf8.aeth"
            rec_src.write_bytes(
                (
                    'world c99_rec_utf8\n\n'
                    'record pair [x: Whole, y: Whole]\n\n'
                    'weave main [] -> Whole:\n'
                    '  bind p <- make pair 19 23\n'
                    '  bind u <- "a\u00e9z"\n'
                    '  bind m <- measure borrow u\n'
                    '  bind g <- glyph borrow u 1\n'
                    '  bind px <- field borrow p x\n'
                    '  bind py <- field borrow p y\n'
                    '  bind tot <- sum px py\n'
                    '  bind mutable ok <- 0\n'
                    '  choose same tot 42:\n'
                    '    choose same m 3:\n'
                    '      choose same g 233:\n'
                    '        revise ok <- 42\n'
                    '  yield ok\n'
                ).encode("utf-8")
            )
            subprocess.run([str(vm), "forge", str(SEED_PATH), str(rec_src), str(rec_aeth)], check=True, capture_output=True, timeout=30)
            rec_run = subprocess.run([str(vm), "run", str(rec_aeth)], check=True, capture_output=True, text=True, timeout=30)
            self.assertEqual(rec_run.stdout.strip(), "42")

            # Build and execute SEF + CGP projects purely inside C99 VM (--modules, zero Rust/Python execution)
            for manifest, export_name, payload, expect_sub in (
                ("sef-core.project.json", "dispatch_core", "OP=evaluate_policy\nmode=stage2_readonly\ncapability=evidence.project\ntrust_class=class_a_trusted_in_process\ntarget=trackforge\n", "OK"),
                ("cgp-foundations.project.json", "dispatch_foundations", 'OP=profile_digest\n{"modules":[{"moduleId":"org.cgp.drill-core","version":"1.0.0"}],"profileId":"org.cgp.drill"}', "sha256:"),
                ("cgp-packages.project.json", "dispatch_packages", "OP=validate_descriptor\nformatVersion=1\nkind=aether-v11\nentry=module.aeth\ntrust=class_c_verified_aether_guest\n", "OK:aether-v11"),
                ("cgp-runtime.project.json", "dispatch_runtime", "OP=play_drill\neess", "PHASE:win"),
            ):
                _, catalog, _, _ = build_project_catalog(ROOT / manifest)
                cat_path = tmp / f"{manifest}.cat"
                out_aeth = tmp / f"{manifest}.aeth"
                in_txt = tmp / f"{manifest}.in.txt"
                cat_path.write_bytes(catalog)
                in_txt.write_bytes(payload.encode("utf-8"))
                subprocess.run([str(vm), "forge", str(SEED_PATH), str(cat_path), str(out_aeth), "--modules"], check=True, capture_output=True, timeout=60)
                c_proc = subprocess.run([str(vm), "call", str(out_aeth), export_name, str(in_txt)], check=True, capture_output=True, text=True, timeout=30)
                self.assertIn(expect_sub, c_proc.stdout, manifest)

            # Fail-closed rejections: overflow & bad magic
            bad_aeth = tmp / "bad.aeth"
            bad_aeth.write_bytes(b"AETH\x0b\x00")
            self.assertNotEqual(subprocess.run([str(vm), "verify", str(bad_aeth)], capture_output=True).returncode, 0)

            ovf_src = tmp / "ovf.ae"
            ovf_aeth = tmp / "ovf.aeth"
            ovf_src.write_bytes(b"world c99_ovf\n\nweave main [] -> Whole:\n  yield sum 9223372036854775807 1\n")
            subprocess.run([str(vm), "forge", str(SEED_PATH), str(ovf_src), str(ovf_aeth)], check=True, capture_output=True, timeout=30)
            self.assertNotEqual(subprocess.run([str(vm), "run", str(ovf_aeth)], capture_output=True).returncode, 0)

    def test_cross_unit_text_line_boundary_scalar_parity(self) -> None:
        import json
        from forge_primitive import forge as python_forge
        from run_primitive import run as python_run

        vm = self._vm()
        seed = SEED_PATH.read_bytes()
        library = (ROOT / "stdlib" / "text.ae").read_text(encoding="utf-8")
        cases = (
            ("", 0),
            ("\r\n", 0),
            ("a\u00e9\r\n", 2),
            ("\U0001f600\n", 1),
            ("x\r", 2),
            ("a\u00e9\r\n\r\n", 4),
            ("\U0001f600\n\n", 2),
            ("a\u00e9\nZ", 4),
            ("\uff11\uff12", 2),
            ("1\r\r\n", 2),
        )
        with tempfile.TemporaryDirectory(prefix="aether-c99-line-end-") as td:
            root = Path(td)
            catalog_path = root / "input.catalog"
            for control in (False, True):
                with self.subTest(negative_control=control):
                    artifact = root / f"output-{int(control)}.aeth"
                    lines = [
                        "world line_boundary",
                        "",
                        'import unit "text.ae" as tx',
                        "",
                        "weave main [] -> Whole:",
                        "  bind mutable failures <- 0",
                    ]
                    for i, (value, expected) in enumerate(cases):
                        if control and i == 2:
                            expected += 1
                        literal = json.dumps(value, ensure_ascii=False)
                        lines += [
                            f"  bind got_{i} <- call tx.end_without_one_line_ending {literal}",
                            f"  choose same got_{i} {expected}:",
                            "    revise failures <- failures",
                            "  otherwise:",
                            "    revise failures <- sum failures 1",
                        ]
                    lines.append("  yield failures")
                    main = "\n".join(lines) + "\n"
                    header = "aether.seed-modules/v1\nentry main.ae\npackages 0\nunits 2\n"
                    header += f"unit main.ae main {len(main)}\nunit text.ae lib {len(library)}\nsource\n"
                    catalog = (header + main + library).encode("utf-8")
                    catalog_path.write_bytes(catalog)
                    subprocess.run(
                        [str(vm), "forge", str(SEED_PATH), str(catalog_path), str(artifact), "--modules"],
                        check=True, capture_output=True, timeout=60,
                    )
                    compiled = artifact.read_bytes()
                    self.assertEqual(compiled, python_forge(seed, catalog, modules=True))
                    result = subprocess.run(
                        [str(vm), "run", str(artifact)], check=True, capture_output=True, text=True, timeout=30,
                    )
                    self.assertEqual(result.stdout.strip(), str(int(control)))
                    self.assertEqual(python_run(compiled)[0], int(control))


    def test_cross_unit_signed_clamp_parity(self) -> None:
        from forge_primitive import forge as python_forge
        from run_primitive import run as python_run

        vm = self._vm()
        seed = SEED_PATH.read_bytes()
        library = (ROOT / "stdlib" / "whole.ae").read_text(encoding="utf-8")
        test = (ROOT / "stdlib" / "import_whole_test.ae").read_text(encoding="utf-8")
        self.assertEqual(library.count("revise result <- fallback"), 1)
        negative = library.replace("revise result <- fallback", "revise result <- lower")

        self.assertEqual(library.count("revise magnitude <- fallback"), 1)
        wrong_abs = library.replace("revise magnitude <- fallback", "revise magnitude <- 0")

        bound = "sum 9223372036854775807 nonpositive_lower"
        self.assertEqual(library.count(bound), 1)
        wrong_limit = library.replace(bound, "sum 9223372036854775806 nonpositive_lower")

        with tempfile.TemporaryDirectory(prefix="aether-c99-whole-") as td:
            root = Path(td)
            path = root / "test.catalog"
            artifact = root / "output.aeth"
            for unit, expected in ((library, 0), (negative, 4), (wrong_abs, 2), (wrong_limit, 8)):
                with self.subTest(expected_failed_assertions=expected):
                    header = "aether.seed-modules/v1\nentry main.ae\npackages 0\nunits 2\n"
                    header += f"unit main.ae main {len(test)}\nunit whole.ae lib {len(unit)}\nsource\n"
                    catalog = (header + test + unit).encode("utf-8")
                    path.write_bytes(catalog)
                    subprocess.run(
                        [str(vm), "forge", str(SEED_PATH), str(path), str(artifact), "--modules"],
                        check=True, capture_output=True, timeout=60,
                    )
                    compiled = artifact.read_bytes()
                    self.assertEqual(compiled, python_forge(seed, catalog, modules=True))
                    result = subprocess.run(
                        [str(vm), "run", str(artifact)], check=True, capture_output=True, text=True, timeout=30,
                    )
                    self.assertEqual(result.stdout.strip(), str(expected))
                    self.assertEqual(python_run(compiled)[0], expected)

    def test_gate_drill_headless_replay_and_console_host_boundary(self) -> None:
        from forge_primitive import forge as python_forge
        from run_primitive import run as python_run

        vm = self._vm()
        witness = "Gate Drill: win, loss, bump, terminal hold, checkpoint replay\n"
        # Python prepares the catalog and independently checks the result.
        env = {**os.environ, "PATH": ""}
        with tempfile.TemporaryDirectory(prefix="aether-c99-drill-") as td:
            tmp = Path(td)
            catalog_path = tmp / "input.catalog"
            _, catalog, _, _ = build_project_catalog(ROOT / "gate-drill.project.json")
            catalog_path.write_bytes(catalog)
            artifact = tmp / "headless.aeth"
            subprocess.run(
                [str(vm), "forge", str(SEED_PATH), str(catalog_path), str(artifact), "--modules"],
                check=True, capture_output=True, timeout=60, env=env,
            )
            actual = artifact.read_bytes()
            self.assertEqual(actual, python_forge(SEED_PATH.read_bytes(), catalog, modules=True))
            self.assertEqual(python_run(actual), (0, witness.encode("ascii")))
            result = subprocess.run(
                [str(vm), "run", str(artifact)],
                check=True, capture_output=True, text=True, timeout=30, env=env,
            )
            self.assertEqual(result.stdout, "0\n")
            self.assertEqual(result.stderr, witness)

            _, console, _, _ = build_project_catalog(ROOT / "gate-drill-console.project.json")
            catalog_path.write_bytes(console)
            interactive = tmp / "interactive.aeth"
            rejected = subprocess.run(
                [str(vm), "forge", str(SEED_PATH), str(catalog_path), str(interactive), "--modules"],
                capture_output=True, text=True, timeout=60, env=env,
            )
            self.assertEqual(rejected.returncode, 1)
            self.assertIn("only total guest weaves are supported", rejected.stderr)
            self.assertFalse(interactive.exists())


    def test_gate_drill_pure_route_view_matches_console(self) -> None:
        from aeth11 import ProfileError
        from forge_primitive import forge as python_forge
        from run_text_input import run as console_run

        vm = self._vm()
        env = {**os.environ, "PATH": ""}
        seed = SEED_PATH.read_bytes()
        _, console, _, _ = build_project_catalog(ROOT / "gate-drill-console.project.json")
        legacy = python_forge(seed, console, modules=True, text_input_output=True,
                              record_values_output=True)
        _, catalog, _, _ = build_project_catalog(ROOT / "gate-drill-view.project.json")
        valid = [bytes(p) for size in range(5) for p in itertools.product(b"nesw", repeat=size)]
        probes = valid + [b"n" * n for n in (127, 128, 129)] + [
            b"eessn", b"esn", b"N", b"e w", b"\r", b"\n", b"\x00", b"n\x00e",
            b"\xc3\xa9", b"e\xc3\xa9", b"\xff", b"\xed\xa0\x80",
        ]
        with tempfile.TemporaryDirectory(prefix="aether-c99-route-view-") as td:
            tmp = Path(td)
            catalog_path = tmp / "input.catalog"
            catalog_path.write_bytes(catalog)
            artifact = tmp / "view.aeth"
            subprocess.run(
                [str(vm), "forge", str(SEED_PATH), str(catalog_path), str(artifact), "--modules"],
                check=True, capture_output=True, timeout=60, env=env,
            )
            self.assertEqual(artifact.read_bytes(),
                             python_forge(seed, catalog, modules=True, record_values_output=True))
            request = tmp / "route.txt"
            for prefix in (b"", b"@"):
                for raw in probes:
                    data = prefix + raw
                    with self.subTest(route=data):
                        request.write_bytes(data)
                        result = subprocess.run(
                            [str(vm), "call", str(artifact), "route_view", str(request)],
                            capture_output=True, timeout=10, env=env,
                        )
                        if raw in (b"\xff", b"\xed\xa0\x80"):
                            with self.assertRaisesRegex(ProfileError, "invalid UTF-8"):
                                console_run(legacy, object_name="commands", data=data,
                                            record_values=True)
                            self.assertEqual(result.returncode, 1)
                            self.assertEqual(result.stdout, b"")
                            continue
                        status, payload = console_run(legacy, object_name="commands", data=data,
                                                      record_values=True)
                        self.assertIn(status, (0, 1))
                        if status == 0:
                            expected = b"DVIEW1 OK\n" + payload
                        else:
                            self.assertEqual(payload, b"")
                            expected = b"DVIEW1 REFUSED\n"
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertEqual(result.stderr, b"")
                        self.assertEqual(result.stdout.replace(b"\r\n", b"\n"), expected)


    def test_cross_unit_checked_whole(self) -> None:
        from forge_primitive import forge as python_forge

        vm = self._vm()
        _, catalog, _, _ = build_project_catalog(ROOT / "whole-result.project.json")
        seed = SEED_PATH.read_bytes()
        env = {**os.environ, "PATH": ""}
        with tempfile.TemporaryDirectory(prefix="aether-c99-whole-result-") as td:
            tmp = Path(td)
            cat = tmp / "input.catalog"
            cat.write_bytes(catalog)
            artifact = tmp / "whole-result.aeth"
            subprocess.run([str(vm), "forge", str(SEED_PATH), str(cat), str(artifact), "--modules"],
                           check=True, capture_output=True, timeout=60, env=env)
            self.assertEqual(artifact.read_bytes(),
                             python_forge(seed, catalog, modules=True, record_values_output=True))
            result = subprocess.run([str(vm), "run", str(artifact)],
                                    check=True, capture_output=True, text=True, timeout=30, env=env)
            self.assertEqual(result.stdout, "0\n")
            self.assertEqual(result.stderr, "")


    def test_cross_unit_typed_integer_result(self) -> None:
        from forge_primitive import forge as python_forge

        vm = self._vm()
        _, catalog, _, _ = build_project_catalog(ROOT / "integer-result.project.json")
        seed = SEED_PATH.read_bytes()
        env = {**os.environ, "PATH": ""}
        with tempfile.TemporaryDirectory(prefix="aether-c99-integer-result-") as td:
            tmp = Path(td)
            cat = tmp / "input.catalog"
            cat.write_bytes(catalog)
            artifact = tmp / "integer-result.aeth"
            subprocess.run([str(vm), "forge", str(SEED_PATH), str(cat), str(artifact), "--modules"],
                           check=True, capture_output=True, timeout=60, env=env)
            self.assertEqual(artifact.read_bytes(),
                             python_forge(seed, catalog, modules=True, record_values_output=True))
            result = subprocess.run([str(vm), "run", str(artifact)],
                                    check=True, capture_output=True, text=True, timeout=30, env=env)
            self.assertEqual(result.stdout, "0\n")
            self.assertEqual(result.stderr, "")


    def test_latest_frames_projection(self) -> None:
        from forge_primitive import forge as python_forge

        vm = self._vm()
        _, catalog, _, _ = build_project_catalog(ROOT / "event-projection.project.json")
        with tempfile.TemporaryDirectory() as td:
            cat, program, source = (Path(td) / name for name in ("catalog", "program", "input"))
            cat.write_bytes(catalog)
            subprocess.run([str(vm), "forge", str(SEED_PATH), str(cat), str(program), "--modules"],
                           check=True, capture_output=True, timeout=60)
            self.assertEqual(program.read_bytes(), python_forge(SEED_PATH.read_bytes(), catalog, modules=True))

            def project(payload, name="latest_frames"):
                source.write_bytes(payload)
                return subprocess.check_output([str(vm), "call", str(program), name,
                                                str(source)], timeout=30)

            for data, expected in (("", "02"), ("00", "00"), ("01ffff", "02"),
                                   ("01010002000001ffff", "02020000"),
                                   ("01010001ffff01feff", "0201feff"),
                                   ("ffffff"*128, "02"), ("000000"*129, "00")):
                self.assertEqual(project(bytes.fromhex(data), "live_frames"), bytes.fromhex(expected))

            for n in (0, 1, 3, 128):
                frames = [bytes([i, i % 4, i, 255-i]) for i in range(n)]
                packet = bytes([n])+b"".join(reversed(frames))
                expected = b"\x03"+b"".join(f[1:] for f in frames)
                self.assertEqual(project(packet, "ordered_frames"), expected)
                self.assertEqual(project(packet[:-1], "ordered_frames"), b"\0")
            for bad in (bytes([129])+bytes(516), bytes([2])+bytes(8),
                        bytes([1, 1, 0, 0, 0]), bytes(2)):
                self.assertEqual(project(bad, "ordered_frames"), b"\0")

            self.assertEqual(project(b""), b"\x01")
            for invalid in (bytes(1), bytes(2), bytes(383), bytes(385), bytes(387)):
                self.assertEqual(project(invalid), b"\x00")
            for period in (1, 3, 128):
                frames = [bytes((255-i % period, i, 255-i)) for i in range(128)]
                expected = b"".join(frames[-period:])
                self.assertEqual(project(b"".join(frames)), b"\x01"+expected)
                self.assertEqual(project(expected), b"\x01"+expected)
            self.assertEqual(project(bytes.fromhex("000000ffffff000000")), bytes.fromhex("01ffffff000000"))

    def test_cross_unit_typed_event_window(self) -> None:
        from forge_primitive import forge as python_forge

        vm = self._vm()
        seed = SEED_PATH.read_bytes()
        env = {**os.environ, "PATH": ""}
        with tempfile.TemporaryDirectory(prefix="aether-c99-event-window-") as td:
            tmp = Path(td)
            for name in ("event-window", "event-lookup"):
                with self.subTest(project=name):
                    _, catalog, _, _ = build_project_catalog(ROOT / f"{name}.project.json")
                    cat = tmp / f"{name}.catalog"
                    cat.write_bytes(catalog)
                    artifact = tmp / f"{name}.aeth"
                    subprocess.run([str(vm), "forge", str(SEED_PATH), str(cat), str(artifact),
                                    "--modules"], check=True, capture_output=True, timeout=60,
                                   env=env)
                    self.assertEqual(artifact.read_bytes(),
                                     python_forge(seed, catalog, modules=True,
                                                  record_values_output=True))
                    result = subprocess.run([str(vm), "run", str(artifact)], check=True,
                                            capture_output=True, text=True, timeout=30, env=env)
                    self.assertEqual(result.stdout, "0\n")
                    self.assertEqual(result.stderr, "")


    def test_cross_unit_event_transaction(self) -> None:
        from forge_primitive import forge as python_forge

        vm = self._vm()
        manifest = ROOT / "event-transaction.project.json"
        seed = SEED_PATH.read_bytes()
        env = {**os.environ, "PATH": ""}
        entries = (None, *(f"stdlib/event_transaction_check_{i:02}.ae"
                           for i in (6, 12, 18)))
        with tempfile.TemporaryDirectory(prefix="aether-c99-event-transaction-") as td:
            tmp = Path(td)
            for number, entry in enumerate(entries):
                with self.subTest(entry=entry):
                    _, catalog, _, _ = build_project_catalog(manifest, entry_override=entry)
                    cat = tmp / f"input-{number}.catalog"
                    cat.write_bytes(catalog)
                    artifact = tmp / f"candidate-{number}.aeth"
                    subprocess.run([str(vm), "forge", str(SEED_PATH), str(cat), str(artifact),
                                    "--modules"], check=True, capture_output=True,
                                   timeout=60, env=env)
                    self.assertEqual(artifact.read_bytes(),
                                     python_forge(seed, catalog, modules=True,
                                                  record_values_output=True))
                    result = subprocess.run([str(vm), "run", str(artifact)], check=True,
                                            capture_output=True, text=True, timeout=30, env=env)
                    self.assertEqual(result.stdout, "0\n")
                    self.assertEqual(result.stderr, "")

    def test_gate_drill_edit_preview(self) -> None:
        from forge_primitive import forge as python_forge

        vm = self._vm()
        _, catalog, _, _ = build_project_catalog(ROOT / "gate-drill-edit-preview.project.json")
        seed = SEED_PATH.read_bytes()
        env = {**os.environ, "PATH": ""}
        with tempfile.TemporaryDirectory(prefix="aether-c99-drill-edit-preview-") as td:
            tmp = Path(td)
            cat = tmp / "input.catalog"
            cat.write_bytes(catalog)
            artifact = tmp / "preview.aeth"
            subprocess.run([str(vm), "forge", str(SEED_PATH), str(cat), str(artifact), "--modules"],
                           check=True, capture_output=True, timeout=60, env=env)
            self.assertEqual(artifact.read_bytes(),
                             python_forge(seed, catalog, modules=True, record_values_output=True))
            result = subprocess.run([str(vm), "run", str(artifact)],
                                    check=True, capture_output=True, text=True, timeout=30, env=env)
            self.assertEqual(result.stdout, "0\n")
            self.assertEqual(result.stderr, "")

    def test_gate_drill_consumed_direction_match(self) -> None:
        from forge_primitive import forge as python_forge

        vm = self._vm()
        _, catalog, _, _ = build_project_catalog(ROOT / "gate-drill-direction-match.project.json")
        seed = SEED_PATH.read_bytes()
        env = {**os.environ, "PATH": ""}
        with tempfile.TemporaryDirectory(prefix="aether-c99-drill-direction-match-") as td:
            tmp = Path(td)
            cat = tmp / "input.catalog"
            cat.write_bytes(catalog)
            artifact = tmp / "match.aeth"
            subprocess.run([str(vm), "forge", str(SEED_PATH), str(cat), str(artifact), "--modules"],
                           check=True, capture_output=True, timeout=60, env=env)
            self.assertEqual(artifact.read_bytes(),
                             python_forge(seed, catalog, modules=True, record_values_output=True))
            result = subprocess.run([str(vm), "run", str(artifact)],
                                    check=True, capture_output=True, text=True, timeout=30, env=env)
            self.assertEqual(result.stdout, "0\n")
            self.assertEqual(result.stderr, "")


    def test_cross_unit_checked_divmod(self) -> None:
        from forge_primitive import forge as python_forge

        vm = self._vm()
        _, catalog, _, _ = build_project_catalog(ROOT / "whole-division.project.json")
        seed = SEED_PATH.read_bytes()
        env = {**os.environ, "PATH": ""}
        with tempfile.TemporaryDirectory(prefix="aether-c99-whole-division-") as td:
            tmp = Path(td)
            cat = tmp / "input.catalog"
            cat.write_bytes(catalog)
            artifact = tmp / "whole-division.aeth"
            subprocess.run([str(vm), "forge", str(SEED_PATH), str(cat), str(artifact), "--modules"],
                           check=True, capture_output=True, timeout=60, env=env)
            self.assertEqual(artifact.read_bytes(),
                             python_forge(seed, catalog, modules=True, record_values_output=True))
            result = subprocess.run([str(vm), "run", str(artifact)],
                                    check=True, capture_output=True, text=True, timeout=30, env=env)
            self.assertEqual(result.stdout, "0\n")
            self.assertEqual(result.stderr, "")

    def test_gate_drill_board_layout(self) -> None:
        from forge_primitive import forge as python_forge

        vm = self._vm()
        _, catalog, _, _ = build_project_catalog(ROOT / "gate-drill-board-layout.project.json")
        seed = SEED_PATH.read_bytes()
        env = {**os.environ, "PATH": ""}
        with tempfile.TemporaryDirectory(prefix="aether-c99-drill-board-layout-") as td:
            tmp = Path(td)
            cat = tmp / "input.catalog"
            cat.write_bytes(catalog)
            artifact = tmp / "drill-board-layout.aeth"
            subprocess.run([str(vm), "forge", str(SEED_PATH), str(cat), str(artifact), "--modules"],
                           check=True, capture_output=True, timeout=60, env=env)
            self.assertEqual(artifact.read_bytes(),
                             python_forge(seed, catalog, modules=True, record_values_output=True))
            result = subprocess.run([str(vm), "run", str(artifact)],
                                    check=True, capture_output=True, text=True, timeout=30, env=env)
            self.assertEqual(result.stdout, "0\n")
            self.assertEqual(result.stderr, "")


    def test_gate_drill_board_route(self) -> None:
        from forge_primitive import forge as python_forge

        vm = self._vm()
        _, catalog, _, _ = build_project_catalog(ROOT / "gate-drill-board-route.project.json")
        seed = SEED_PATH.read_bytes()
        env = {**os.environ, "PATH": ""}
        with tempfile.TemporaryDirectory(prefix="aether-c99-drill-board-route-") as td:
            tmp = Path(td)
            cat = tmp / "input.catalog"
            cat.write_bytes(catalog)
            artifact = tmp / "drill-board-route.aeth"
            subprocess.run([str(vm), "forge", str(SEED_PATH), str(cat), str(artifact), "--modules"],
                           check=True, capture_output=True, timeout=60, env=env)
            self.assertEqual(artifact.read_bytes(),
                             python_forge(seed, catalog, modules=True, record_values_output=True))
            result = subprocess.run([str(vm), "run", str(artifact)],
                                    check=True, capture_output=True, text=True, timeout=30, env=env)
            self.assertEqual(result.stdout, "0\n")
            self.assertEqual(result.stderr, "")


def main() -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--vm", type=Path, default=None)
    parser.add_argument("--require-vm", action="store_true")
    args, remaining = parser.parse_known_args()
    C99VmTests.vm_path = args.vm
    C99VmTests.require_vm = args.require_vm
    res = unittest.main(argv=[sys.argv[0], *remaining], exit=False)
    return 0 if res.result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
