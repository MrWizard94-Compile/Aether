from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import cargo_inventory
import ci_inventory
import cli_inventory
import migration_inventory
import preview_inventory
import seed_workloads
from aeth11 import MAX_ARTIFACT, MAX_INSTRUCTIONS, ProfileError, inspect, load
from forge_primitive import execute, forge
from run_atlas_memory import run as run_atlas_memory, run_state
from run_primitive import run as run_primitive
from run_whole import run
from run_text_input import run as run_text_input
from seed_inventory import READER_SHA256, VM_SHA256, ROOT, check_scan, check_units, inventory
from verify_primitive import verified_program, verify

HERE = Path(__file__).resolve().parent
SEED = HERE.parents[1] / "seed/aether_seed.aeth"


def uint(value, size):
    return value.to_bytes(size, "little")


def whole(value):
    return b"\x02" + value.to_bytes(8, "little", signed=True)


def weave(name, code, params=b"", result=2, effect=0, kind=0, locals_=b""):
    return (
        bytes((len(name),)) + name + bytes((len(params) // 2,)) + params
        + bytes((result, effect, kind)) + uint(len(locals_) // 2, 2) + locals_
        + uint(len(code), 4) + code
    )


def program(*weaves):
    return b"AETH\x0b" + bytes(8) + uint(len(weaves), 2) + b"".join(weaves)


def literal(value):
    tag = 24 if isinstance(value, bytes) else 1
    raw = value if tag == 24 else value.encode("utf-8")
    return bytes((tag,)) + uint(len(raw), 4) + raw


SOURCE_42 = b"world witness\n\nweave main [] -> Whole:\n  yield sum 40 2\n"
INVALID_SOURCE = b"world witness\n\nweave main [] -> Whole:\n  yield dim\n"


def compiler(code):
    return program(weave(b"main", whole(0) + b"\x09"),
                   weave(b"compile", code, params=b"\x01\x02", result=4, locals_=b"\x01\x00"))


class MigrationInventory(unittest.TestCase):
    def test_reconcile_product_and_migration_surfaces(self):
        check_host = bool(os.environ.get("AETHER_STAGE0_FIXED_POINT"))
        report = migration_inventory.inventory(list_rust=check_host)
        self.assertEqual(report["counts"], {
            "native_bootstrap_entries": 18, "python_routes": 9, "c99_routes": 4, "commands": 54, "opcodes": 42, "targets": 5, "packages": 97, "dependency_edges": 182,
            "schemas": 25, "rust_test_declarations": 323, "python_test_functions": 219,
            "projects": 47, "test_unit_references": 19, "direct_ci": 23, "ci_helpers": 56,
            "other_helpers": 17, "preview_required": 32, "preview_sources": 3284, "preview_support": 131,
        })
        self.assertEqual(report["primitive_limits"]["different"], ["FUEL", "WORK"])
        assets = report["preview_inputs"]
        self.assertEqual(assets["trees"], {"docs": 3154, "examples": 61, "schemas": 25, "seed": 2, "stdlib": 39})
        self.assertEqual(assets["source_sha256"]["seed/aether_seed.aeth"], report["seed"]["scan"]["sha256"])
        self.assertIn(preview_inventory.CLI, assets["generated"])
        sites = report["environment_sites"]
        self.assertEqual((len(sites["compile"]), len(sites["runtime"])), (23, 8))
        self.assertEqual(sites["dynamic"]["owner"], "I08")
        rust = {path: (ROOT / path).read_text(encoding="utf-8")
                for path in {row[0] for row in sites["compile"] + sites["runtime"]}}
        with self.assertRaisesRegex(ValueError, "C99 environment"):
            migration_inventory.environment_sites(rust, 'getenv("UNREVIEWED")')
        core = cli_inventory.CORE
        for old, new, message in (("!self.env_names.contains", "self.env_names.contains", "grant"),
                                  ("var(&name)", 'var("OTHER")', "runtime environment")):
            with self.assertRaisesRegex(ValueError, message):
                migration_inventory.environment_sites({**rust, core: rust[core].replace(old, new)}, "")
        exits = report["cargo_exits"]
        self.assertEqual(exits["nodes"].keys(), report["cargo"]["packages"].keys())
        self.assertEqual(exits["nodes"]["cc@1.4.2"]["boundaries"], ["ureq"])
        self.assertEqual(exits["nodes"]["serde@1.0.229"]["owners"], ["I14", "I15"])
        self.assertIn("HTTPS", exits["boundaries"]["ureq"]["open"])
        self.assertEqual(exits["nodes"]["aether-cli@0.37.0"]["consumers"], ["workspace"])
        # Preserve counts while invalidating evidence and attribution separately.
        sources = {path: (ROOT / path).read_text(encoding="utf-8")
                   for path, _ in migration_inventory.WITNESSES.values()}
        path, name = migration_inventory.REPORT_TEST
        with self.assertRaisesRegex(ValueError, "Cargo witness"):
            migration_inventory.cargo_exits(report["cargo"], {
                **sources, path: sources[path].replace("fn " + name, "fn missing_witness")})
        packages = report["cargo"]["packages"]
        lost = dict(packages["cc@1.4.2"], registry_roots=[])
        with self.assertRaisesRegex(ValueError, "unattributed Cargo"):
            migration_inventory.cargo_exits(dict(report["cargo"],
                                                  packages={**packages, "cc@1.4.2": lost}), sources)
        self.assertEqual(report["routes"]["compile"]["owner"], "I13")
        self.assertEqual(report["routes"]["registry verify-cache"]["owner"], "I14")
        self.assertEqual(report["rust_accepted_wire"], list(range(4, 13)))
        self.assertEqual(report["primitive_wire"], 11)
        if check_host:
            self.assertEqual(report["cargo_listed"], 322 if os.name == "nt" else 323)
        else:
            self.assertIsNone(report["cargo_listed"])

    @unittest.skipUnless(os.environ.get("AETHER_STAGE0_REFERENCE"), "built workspace not selected")
    def test_primitive_reader_product_parity(self):
        cli = Path(os.environ["AETHER_STAGE0_REFERENCE"]).resolve(strict=True)
        for source, digest, expected in (
            ("selfhost/primitive_reader.ae", READER_SHA256, 42),
            ("selfhost/primitive_vm.ae", VM_SHA256, 0),
        ):
            with self.subTest(source=source), tempfile.TemporaryDirectory() as td:
                product = Path(td) / "product.aeth"
                bootstrap = Path(td) / "bootstrap.aeth"
                for output, flags in ((product, []), (bootstrap, ["--bootstrap"])):
                    subprocess.run([cli, "compile", ROOT / source, "--output", output, *flags],
                                   check=True, timeout=90, capture_output=True)
                data = product.read_bytes()
                self.assertEqual(data, bootstrap.read_bytes())
                self.assertEqual(sha256(data).hexdigest(), digest,
                                 "review changes or platform drift against the C99 seed before repinning")
                self.assertEqual(run_primitive(data), (expected, b""))

    def test_alternate_dispatch_drift(self):
        source = (ROOT / "runtime/aether_vm.c").read_text(encoding="utf-8")
        for change, reason in (
                (source.replace("MAX_STACK 256u", "MAX_STACK 255u"), "budget changed"),
                (source.replace("MAX_STACK 256u", "MAX_STACK 0256u"), "limit expression"),
                (source + "\n#define MAX_FRAMES 64u\n", "ambiguous C99 limit"),
                (source.replace("MAX_STACK 256u", "MAX_STACK (128u + 128u)"), "limit expression")):
            with self.assertRaisesRegex(ValueError, reason):
                migration_inventory.primitive_limits(change)
        parser = migration_inventory.aether_zero.build_parser()
        with self.assertRaisesRegex(ValueError, "C99 dispatch"):
            migration_inventory.stage_zero(parser, source.replace('strcmp(cmd, "forge")', 'strcmp(cmd, "other")'))
        choices = next(action.choices for action in parser._actions if action.dest == "command")
        choices["undocumented"] = choices["run"]
        with self.assertRaisesRegex(ValueError, "Stage-0 dispatch"):
            migration_inventory.stage_zero(parser, source)

    def test_schema_protocol_and_ast_identity(self):
        files = {p: (ROOT / p).read_text(encoding="utf-8") for p in migration_inventory.SCHEMAS}
        path = "schemas/aether-edit-v8.schema.json"
        for field in ("protocol", "schema"):
            doc = json.loads(files[path])
            doc["properties"][field]["const"] = "aether.ast/v7"
            with self.assertRaisesRegex(ValueError, "schema identity"):
                migration_inventory.protocols({**files, path: json.dumps(doc)})
        del files[path]
        with self.assertRaisesRegex(ValueError, "schema inventory"):
            migration_inventory.protocols(files)

    def test_rust_tests_reconcile_platform_and_duplicate_names(self):
        names = ["repeat", "repeat", migration_inventory.UNIX_ONLY]
        listing = "left::repeat: test\nright::repeat: test\n"
        self.assertEqual(migration_inventory.compare_rust(names, listing, True), 2)
        with self.assertRaisesRegex(ValueError, "Cargo test drift"):
            migration_inventory.compare_rust(names, listing, False)
        listing += "tests::" + migration_inventory.UNIX_ONLY + ": test\n"
        self.assertEqual(migration_inventory.compare_rust(names, listing, False), 3)
        with self.assertRaisesRegex(ValueError, "Cargo test drift"):
            migration_inventory.compare_rust(names, listing.replace("right::repeat", "right::other"), False)

    def test_product_wire_versions_check_decoder(self):
        source = (ROOT / "crates/aether-core/src/lib.rs").read_text(encoding="utf-8")
        head, marker, tail = source.partition("let version = bytecode[ARTIFACT_MAGIC.len()];")
        self.assertTrue(marker)
        for changed in (source.replace("ARTIFACT_VERSION_V7: u8 = 7", "ARTIFACT_VERSION_V7: u8 = 8"),
                        head + marker + tail.replace("| ARTIFACT_VERSION_V8", "", 1)):
            self.assertNotEqual(changed, source)
            with self.assertRaisesRegex(ValueError, "wire versions"):
                migration_inventory.versions(changed)


class SeedWorkloads(unittest.TestCase):
    def test_all_seed_entries_match_reviewed_work(self):
        rows = seed_workloads.report()["workloads"]
        expected = {
            "compile": (9013, 1, 133, 6461, 2164, 50,
                        "bc46c1ed1bde2e0cd6ec06a26edea08dbb47497d694e2b8a0fc0b6ffb3209378",
                        "47be526a799c8d4b3f31d23bb8b482cdf3a06914dae6b01577f4fcfa97cea880"),
            "compile_bundle": (65832, 4, 151, 104581, 34096, 219,
                               "e26202b7896814b5f8f677e5162f1d732f152f97e9bee0bc245cd3a3d8f7cc2a",
                               "31cbb227ba7733e99dffe0a3d9b6b8b523b0972e8a31f14a74f50da0d47c0756"),
            "compile_modules": (984728, 11, 174, 3429010, 537641, 255,
                                "6c4e2b620e135168b9ce145c45ad5ed29e1c971a17a87a202dbe88f1c8003cd9",
                                "63e89c0aab275fce6591c68b08b320d2ededd4b2faf0e44b27cb2f3f10b179dc"),
        }
        self.assertEqual(rows.keys(), expected.keys())
        for entry, row in rows.items():
            with self.subTest(entry=entry):
                self.assertEqual(tuple(row[key] for key in (
                    "instructions", "peak_frames", "peak_local_slots", "charged_work",
                    "logical_result_bytes", "output_bytes", "input_sha256", "output_sha256")),
                    expected[entry])
                self.assertEqual(row["retained_result"], row["output_bytes"])
                self.assertLessEqual(row["retained_result"], row["before_root_exit"])
                self.assertLessEqual(row["before_root_exit"], row["peak_unique_payload"])
                self.assertLessEqual(row["peak_unique_payload"], row["peak_charged_live"])
                self.assertEqual(sum(row["by_opcode"].values()), row["logical_result_bytes"])
        self.assertEqual(rows["compile_modules"]["by_opcode"]["join"], 367916)

    def test_scaled_entries_and_rejection_packets(self):
        rows = seed_workloads.stress(SEED.read_bytes())
        self.assertEqual(len(rows), 6)
        for entry, value in (("compile", 66), ("compile_bundle", 108), ("compile_modules", 109)):
            good = rows[entry + "_accepted"]
            bad = rows[entry + "_rejected"]
            self.assertEqual(good["main"], value)
            self.assertEqual(good["output_bytes"], good["retained_result"])
            self.assertEqual(bad["output_bytes"], 0)
            self.assertEqual(bad["retained_result"], 0)
            self.assertEqual(bad["diagnostic_code"],
                             "AE-SEED-016" if entry == "compile_bundle" else "AE-SEED-003")
        for row in rows.values():
            for field in ("peak_unique_payload", "before_root_exit", "traced_python_bytes"):
                del row[field]
        canonical = json.dumps(rows, sort_keys=True, separators=(",", ":")).encode("ascii")
        self.assertEqual(sha256(canonical).hexdigest(),
                         "64d7e9c5188811a855a68c21119a91fa57c4e7edeb0be78d41a1eb6bde14adb3",
                         "review algorithm change or platform drift before updating the I01 pin")

    def test_tracing_preserves_an_existing_session_and_stops_on_failure(self):
        tracing = seed_workloads.tracemalloc
        owner = not tracing.is_tracing()
        if owner:
            tracing.start()
        try:
            with self.assertRaisesRegex(ProfileError, "idle tracer"):
                seed_workloads.traced_execution([], 0, ())
            self.assertTrue(tracing.is_tracing())
        finally:
            if owner:
                tracing.stop()
        if owner:
            weaves, names, _ = verified_program(program(weave(b"main", whole(1) + whole(0) + b"\x19\x09")))
            with self.assertRaisesRegex(ProfileError, "division by zero"):
                seed_workloads.traced_execution(weaves, names["main"], ())
            self.assertFalse(tracing.is_tracing())
            weaves, names, _ = verified_program(program(weave(b"main", whole(42) + b"\x09")))
            result, sample = seed_workloads.traced_execution(weaves, names["main"], ())
            self.assertEqual(result, (42, b""))
            self.assertGreaterEqual(sample["peak"], sample["after_return"])
            self.assertGreater(sample["peak"], 0)
            self.assertFalse(tracing.is_tracing())

    def test_aliases_and_utf8_are_distinct_from_charges(self):
        # Two loads alias one local. A join produces a new four-byte value.
        code = literal("\u00e9") + b"\x04\0\0" + b"\x05\0\0" * 2 + b"\x10\x20\x1d\x09"
        artifact = program(weave(b"main", code, locals_=b"\x01\0"))
        probe = seed_workloads.Observer()
        self.assertEqual(run_primitive(artifact, observer=probe), (4, b""))
        self.assertEqual(probe.result["by_opcode"], {"join": 4, "encode": 4})
        self.assertEqual(probe.result["peak_unique_payload"], 6)
        self.assertEqual(probe.result["peak_charged_live"], 12)
        self.assertEqual(probe.result["retained_result"], 0)
        self.assertEqual(probe.result["before_root_exit"], 2)

    def test_nested_calls_preserve_limits_and_discard_failed_samples(self):
        main = weave(b"main", b"\x15\x01\0\0\x09")
        helper = weave(b"size", literal(b"abc") + literal(b"def") + b"\x1b\x1d\x09")
        artifact = program(main, helper)
        probe = seed_workloads.Observer()
        self.assertEqual(run_primitive(artifact, observer=probe), (6, b""))
        self.assertEqual(probe.result["peak_frames"], 2)
        self.assertEqual(probe.result["instructions"], 7)
        self.assertEqual(probe.result["logical_result_bytes"], 6)
        self.assertEqual(probe.result["charged_work"], 12)
        for key, limit in (("frame_limit", 0), ("fuel", 6), ("work", 11), ("frame_limit", 1), ("live_limit", 5)):
            with self.subTest(key=key):
                with self.assertRaises(ProfileError) as plain:
                    run_primitive(artifact, **{key: limit})
                with self.assertRaises(ProfileError) as observed:
                    run_primitive(artifact, observer=probe, **{key: limit})
                self.assertEqual(str(plain.exception), str(observed.exception))
                self.assertIsNone(probe.result)


class CiInventory(unittest.TestCase):
    def test_reviewed_workflow(self):
        report = ci_inventory.inventory()
        self.assertEqual(len(report["direct"]), 23)
        self.assertEqual(len(report["helpers"]), 56)
        self.assertIn("execution_contracts", report["helpers"]["tools/stage0/bench_platforms.py"]["sef_imports"])
        missing = dict(report["helpers"])
        del missing["tools/stage0/tape_file.py"]
        with self.assertRaisesRegex(ValueError, "helper inventory"):
            ci_inventory.check_helpers(missing)
        self.assertEqual(len(report["checkouts"]), 3)
        self.assertIn("AETHER_CGP_CHECKOUT",
                      report["helpers"]["tools/stage0/cmsp_checkout.py"]["environment"])
        self.assertIn("tools/stage0/cmsp_checkout.py",
                      report["helpers"]["tools/stage0/test_cgp_aether.py"]["imports"])

    def test_workflow_controls(self):
        text = (ROOT / ci_inventory.WORKFLOW).read_text(encoding="utf-8")
        for before, after, reason in (
            ("tools/examples-smoke.py", "tools/recovery.py", "entry points"),
            ("AETHER_REQUIRE_SIBLING_PARITY:", "AETHER_UNKNOWN:", "environment"),
            ('AETHER_REQUIRE_NATIVE_PEERS: "1"', 'AETHER_REQUIRE_NATIVE_PEERS: "0"', "workflow changed"),
            ("node-version: 22", "node-version: 21", "workflow changed"),
            ("finally {", "finally {\n            python tools/recovery.py", "entry points"),
        ):
            self.assertIn(before, text)
            with self.subTest(before=before), self.assertRaisesRegex(ValueError, reason):
                ci_inventory.workflow(text.replace(before, after))

    def test_indirect_inputs(self):
        source = 'import os\nif False:\n    fallback = os.getenv("REPAIR_TOOL")\n'
        self.assertEqual(ci_inventory.python_inputs(source)[1], ["REPAIR_TOOL"])
        with self.assertRaisesRegex(ValueError, "undeclared environment"):
            ci_inventory.check_environment({"fixture": {"environment": ["REPAIR_TOOL"]}})

    def test_support_file_classification(self):
        rows = ci_inventory.support({"docs/recovery.py": "a", "stdlib/Demo.PS1": "b",
                                     "docs/intro.md": "c", "verify-preview.ps1": "d"})
        self.assertEqual(sorted(rows), ["docs/recovery.py", "stdlib/Demo.PS1", "verify-preview.ps1"])
        self.assertEqual(rows["verify-preview.ps1"]["role"], "consumer verifier")
        self.assertEqual(rows["docs/recovery.py"]["role"], "bundled, execution unmeasured")


class PreviewInventory(unittest.TestCase):
    def test_recovery_only_helper(self):
        report = preview_inventory.policy(ROOT)
        self.assertEqual(len(report["required"]), 32)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "tools").mkdir()
            for path in preview_inventory.SCRIPTS:
                shutil.copyfile(ROOT / path, root / path)
            script = root / "tools/package-preview.ps1"
            body = script.read_bytes()
            restore = b"[System.IO.Directory]::Move($backup, $FinalRoot)"
            self.assertIn(restore, body)
            script.write_bytes(body.replace(restore, b"& python repair.py\n            " + restore))
            with self.assertRaisesRegex(ValueError, "unreviewed release script: tools/package-preview"):
                preview_inventory.policy(root)

    def test_asset_controls(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            package = root / "preview"
            package.mkdir()
            for name, source in preview_inventory.COPIES.items():
                path = root / source
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_bytes(name.encode())
                shutil.copyfile(path, package / name)
            for folder in preview_inventory.TREES:
                (root / folder).mkdir()
            (root / "docs/SHA-256SUMS").write_bytes(b"nested")
            (root / "docs/.hidden").write_bytes(b"hidden")
            paths = set(preview_inventory.COPIES.values()) | {"docs/SHA-256SUMS"}
            policy = {"trees": preview_inventory.TREES, "copies": preview_inventory.COPIES,
                      "generated": [preview_inventory.METADATA, preview_inventory.SUMS], "required": []}
            with self.assertRaisesRegex(ValueError, "preview tree drift"):
                migration_inventory.preview_sources(root, paths, policy)
            paths.add("docs/.hidden")
            with self.assertRaisesRegex(ValueError, "preview tree drift"):
                migration_inventory.preview_sources(root, paths | {"docs/absent"}, policy)
            inputs = migration_inventory.preview_sources(root, paths, policy)
            self.assertIn("docs/.hidden", inputs["source_sha256"])
            self.assertNotIn(preview_inventory.CLI, inputs["source_sha256"])
            shutil.copytree(root / "docs", package / "docs")
            (package / "RELEASE-METADATA.json").write_text(
                '{"packageVersion":"1","schema":"aether.preview/v1"}', encoding="utf-8")
            report = {"required": ["docs/.hidden"], "version": "1"}
            sums = package / "SHA-256SUMS"
            content = "".join(f"{preview_inventory.digest(p)}  {p.relative_to(package).as_posix()}\n"
                              for p in preview_inventory.files(package))
            sums.write_text(content, encoding="utf-8")
            preview_inventory.compare(root, package, report)
            sums.write_text(content + content, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate checksum"):
                preview_inventory.compare(root, package, report)
            sums.write_text(content, encoding="utf-8")
            (package / "docs/.hidden").write_bytes(b"edited")
            with self.assertRaisesRegex(ValueError, "differs from source"):
                preview_inventory.compare(root, package, report)
            (package / "docs/SHA-256SUMS").unlink()
            with self.assertRaisesRegex(ValueError, "membership"):
                preview_inventory.compare(root, package, report)

    @unittest.skipUnless(os.environ.get("AETHER_STAGE0_REFERENCE"), "built workspace not selected")
    def test_host_preview_and_rollback(self):
        report = preview_inventory.policy(ROOT)
        subprocess.run(["cargo", "build", "--frozen", "--release", "-p", "aether-cli"],
                       cwd=ROOT, check=True, timeout=1200)
        # All packaging, tampering and rollback occur outside the checkout.
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for source in [*preview_inventory.COPIES.values(), preview_inventory.MANIFEST,
                           "tools/package-preview.ps1"]:
                path = root / source
                path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / source, path)
            for folder in preview_inventory.TREES:
                shutil.copytree(ROOT / folder, root / folder)
            package = root / "dist" / ("aether-" + report["version"] + "-tp")
            script = root / "tools/package-preview.ps1"

            def run(path, *args, failure=None):
                result = subprocess.run(["pwsh", "-NoProfile", "-File", path, *args], cwd=root,
                                        timeout=600, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                log = result.stdout.decode("utf-8", "replace")
                if failure:
                    self.assertNotEqual(result.returncode, 0, log[-2000:])
                    self.assertIn(failure, log)
                else:
                    self.assertEqual(result.returncode, 0, log[-3000:])
                    self.assertIn("PREVIEW VERIFY PASS", log)

            # Exercise successful replacement with two legitimate edge-case files.
            for name in ("docs/.inventory-fixture", "docs/inventory-fixture/SHA-256SUMS"):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"listed")
            package.mkdir(parents=True)
            (package / "previous.txt").write_bytes(b"previous")
            run(script, "-SkipBuild")
            self.assertEqual(list(package.parent.iterdir()), [package])
            original = preview_inventory.compare(root, package, report)
            support = ci_inventory.support(original)
            self.assertEqual(support["verify-preview.ps1"]["sha256"], report["sha256"]["tools/verify-preview.ps1"])
            print("I01 shipped support", json.dumps(ci_inventory.counts(support), sort_keys=True))
            print("I01 staged preview", preview_inventory.CLI, len(original), "files")
            for name in ("docs/.extra", "examples/SHA-256SUMS"):
                extra = package / name
                self.assertFalse(extra.exists())
                extra.write_bytes(b"unlisted")
                run(package / "verify-preview.ps1", "-PackageRoot", package,
                    failure="unlisted package file: " + name)
                extra.unlink()
            # Interruption between renames must restore the exact previous tree.
            move = b"[System.IO.Directory]::Move($PackageRoot, $FinalRoot)"
            body = script.read_bytes()
            self.assertEqual(body.count(move), 1)
            script.write_bytes(body.replace(move, b'throw "injected promotion failure"'))
            run(script, "-SkipBuild", failure="Restoring previous preview")
            self.assertEqual(list(package.parent.iterdir()), [package])
            self.assertEqual(preview_inventory.compare(root, package, report), original)
            run(package / "verify-preview.ps1", "-PackageRoot", package)


class CargoInventory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = cargo_inventory.inputs()

    def test_locked_graph(self):
        report = cargo_inventory.inventory(self.files)
        self.assertEqual(len(report["packages"]), 97)
        self.assertEqual(sum(len(p["edges"]) for p in report["packages"].values()), 182)
        self.assertEqual(len(report["declarations"]), 11)
        self.assertEqual(report["packages"]["aether-ffi-pilot@0.36.0"]["consumers"],
                         ["aether-core:dev-dependencies"])
        self.assertEqual(sum(key.startswith("syn@") for key in report["packages"]), 2)

    def test_shared_and_exclusive_dependencies(self):
        report = cargo_inventory.inventory(self.files)
        packages = report["packages"]
        self.assertEqual(packages["cc@1.4.2"]["registry_roots"], ["ureq"])
        self.assertIn("ring@0.17.14", packages["cc@1.4.2"]["parents"])
        self.assertGreater(len(packages["serde@1.0.229"]["registry_roots"]), 1)
        self.assertEqual(packages["ureq@2.12.1"]["closure_including_self"], 66)

    def test_host_metadata_controls(self):
        report = cargo_inventory.inventory(self.files)
        members = report["members"]
        meta = {"workspace_members": members, "packages": [], "resolve": {"nodes": []}}
        for key in members:
            name, version = key.split("@")
            meta["packages"].append(dict(name=name, version=version, id=key, source=None, targets=[]))
            meta["resolve"]["nodes"].append({"id": key, "deps": []})
        cli = next(n for n in meta["resolve"]["nodes"] if n["id"].startswith("aether-cli@"))
        edge = {"pkg": "aether-core@0.37.0", "dep_kinds": [{"kind": None, "target": "cfg(windows)"}]}
        cli["deps"].append(edge)
        result = cargo_inventory.reconcile_host(report, "fixture", meta)
        self.assertEqual(result["edges"][0]["target"], "cfg(windows)")
        edge["pkg"] = "aether-ffi-pilot@0.36.0"
        with self.assertRaisesRegex(ValueError, "unlocked Cargo edge"):
            cargo_inventory.reconcile_host(report, "fixture", meta)
        meta["resolve"]["nodes"].pop()
        with self.assertRaisesRegex(ValueError, "incomplete Cargo resolution"):
            cargo_inventory.reconcile_host(report, "fixture", meta)

    def test_target_only_and_build_dependencies(self):
        path = "apps/aether-cli/Cargo.toml"
        for table in ("target.'cfg(windows)'.dependencies", "target.'cfg(unix)'.build-dependencies",
                      "build-dependencies"):
            with self.subTest(table=table):
                files = dict(self.files)
                files[path] += f'\n[{table}]\nadded = "1"\n'
                with self.assertRaisesRegex(ValueError, "unreviewed dependency table"):
                    cargo_inventory.inventory(files)

    def test_changed_inputs(self):
        core = "crates/aether-core/Cargo.toml"
        for path, old, new, reason in (
            ("Cargo.toml", '"apps/aether-cli"', '"apps/new-cli"', "workspace members"),
            (core, "[package]", '[package]\nbuild = "custom.rs"', "build script"),
            (core, 'features = ["tls"]', 'features = []', "manifest drift"),
            ("Cargo.lock", '"syn 2.0.119"', '"syn"', "ambiguous"),
            ("Cargo.lock", '"syn 2.0.119"', '"syn 2.0.999"', "unresolved"),
            ("Cargo.lock", '"syn 2.0.119"', '"syn 3.0.3"', "lock graph drift"),
            ("Cargo.lock", ' "aether-ffi-pilot",', '', "member edges"),
        ):
            with self.subTest(path=path, new=new):
                files = dict(self.files)
                self.assertIn(old, files[path])
                files[path] = files[path].replace(old, new, 1)
                with self.assertRaisesRegex(ValueError, reason):
                    cargo_inventory.inventory(files)

    def test_implicit_build_script(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "apps/aether-cli/build.rs"
            path.parent.mkdir(parents=True)
            path.touch()
            with self.assertRaisesRegex(ValueError, "build script"):
                cargo_inventory.check_scripts(Path(td))

    @unittest.skipUnless(os.environ.get("AETHER_STAGE0_REFERENCE"), "built workspace not selected")
    def test_cargo_host_metadata(self):
        report = cargo_inventory.inventory(self.files)
        host = cargo_inventory.host_inventory(report)
        self.assertIn("aether-cli@0.37.0", host["packages"])
        self.assertIn("ring@0.17.14", host["build_scripts"])
        self.assertTrue(any(row["kind"] == "build" and row["from"] == "ring@0.17.14"
                            and row["to"] == "cc@1.4.2" for row in host["edges"]))
        windows_loader = any(row["from"] == "libloading@0.8.9"
                             and row["to"].startswith("windows-link@") for row in host["edges"])
        self.assertEqual(windows_loader, "windows" in host["target"])
        print("I01 Cargo host " + json.dumps(cargo_inventory.summary(host), sort_keys=True))


class NativeToolInventory(unittest.TestCase):
    def test_native_routes(self):
        report = cli_inventory.inventory()["native_tools"]
        self.assertEqual(report["selectors"]["host_c"], ["cc", "clang", "gcc", "clang.exe", "gcc.exe"])
        self.assertEqual(report["selectors"]["host_llvm"], ["clang", "clang.exe", "llc", "llc.exe"])
        self.assertEqual(len(report["targets"]), 5)
        self.assertEqual(report["consumers"]["cross_exe"]["missing"], "AE-NATIVE-007")

    def test_native_drift(self):
        source = (ROOT / cli_inventory.NATIVE).read_text(encoding="utf-8")
        for before, after, reason in (
            ('"cc", "clang", "gcc"', '"gcc", "clang", "cc"', "host_c order"),
            ('"llc", "llc.exe"] {', '"llc", "llc.exe", "other"] {', "host_llvm order"),
            ('var("AETHER_LLC")', 'var("AETHER_OTHER")', "environment"),
            ('"aarch64-apple-darwin",', '"x86_64-apple-darwin",', "target matrix"),
            ('let Some(cc) = find_host_c_compiler() else',
             'let Some(cc) = find_host_c_compiler().or_else(unlisted_tool) else', "native policy"),
            ('last_err = error.to_string();',
             'last_err = retry_with_other_linker(error);', "native policy"),
            ('Command::new(&tool)', 'Command::new("other")', "process sites"),
        ):
            with self.subTest(before=before):
                self.assertIn(before, source)
                with self.assertRaisesRegex(ValueError, reason):
                    cli_inventory.native_tools(source.replace(before, after, 1))

    @unittest.skipUnless(os.environ.get("AETHER_STAGE0_REFERENCE"), "reference CLI not selected")
    def test_native_missing_tools(self):
        # Each invocation has its own environment. Never change the test runner's PATH.
        cli = Path(os.environ["AETHER_STAGE0_REFERENCE"]).resolve(strict=True)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "answer.ae"
            source.write_bytes(b"world pure\n\nweave main [] -> Whole:\n  yield 5\n")
            env = {k: v for k, v in os.environ.items() if not k.upper().startswith("AETHER_")}
            env["PATH"] = str(root)

            def invoke(*args, **settings):
                return subprocess.run([cli, *args], cwd=root, env={**env, **settings},
                                      capture_output=True, timeout=60)

            def refused(result, diagnostic):
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(diagnostic, result.stderr)

            plain = invoke("native", "probe")
            self.assertEqual(plain.returncode, 0, plain.stderr)
            self.assertIn(b"hermetic=false cc=- clang=- llc=-", plain.stdout)
            refused(invoke("native", "probe", AETHER_NATIVE_HERMETIC="1", AETHER_CC=""),
                    b"AE-NATIVE-006")
            # A configured name is currently reported without invoking it.
            settings = dict(AETHER_CC="absent-cc", AETHER_CLANG="absent-clang",
                            AETHER_LLC="absent-llc", AETHER_NATIVE_HERMETIC="true",
                            AETHER_NATIVE_TARGET="probe-only")
            configured = invoke("native", "probe", **settings)
            self.assertEqual(configured.returncode, 0, configured.stderr)
            self.assertIn(b"target=probe-only hermetic=true cc=absent-cc clang=absent-clang llc=absent-llc",
                          configured.stdout)
            # Emitting source or IR alone must still work without executables.
            for flag in ("--native-c", "--native-llvm-ir"):
                output = root / (flag[2:] + ".txt")
                result = invoke("compile", source, "--output", output, flag)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertGreater(output.stat().st_size, 0)
            for flag, message in (("--native-object", b"requires host cc/clang/gcc"),
                                  ("--native-llvm-object", b"requires host clang or llc"),
                                  ("--native-exe", b"requires host cc/clang/gcc")):
                with self.subTest(flag=flag):
                    output = root / (flag[2:] + ".bin")
                    result = invoke("compile", source, "--output", output, flag, **settings)
                    refused(result, b"AE-NATIVE-004")
                    self.assertIn(message, result.stderr)
                    self.assertFalse(output.exists())
            target = ("x86_64-unknown-linux-gnu" if os.name == "nt" else "x86_64-pc-windows-msvc")
            output = root / "cross.bin"
            args = ("compile", source, "--output", output, "--native-exe", "--target", target)
            unknown = invoke(*args[:-1], "outside-matrix", **settings)
            refused(unknown, b"AE-NATIVE-007")
            self.assertIn(b"outside the M35j supported matrix", unknown.stderr)
            self.assertFalse(output.exists())
            for options, expected in (({}, b"cross-compile requires host clang/cc"),
                                      (settings, b"failed with absent-cc")):
                result = invoke(*args, **options)
                refused(result, b"AE-NATIVE-007")
                self.assertIn(expected, result.stderr)
                self.assertFalse(output.exists())


class CliInventory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source, cls.bench, cls.core = (
            (ROOT / path).read_text(encoding="utf-8")
            for path in (cli_inventory.MAIN, cli_inventory.BENCH, cli_inventory.CORE)
        )

    def test_reviewed_routes(self):
        report = cli_inventory.inventory()
        self.assertEqual(len(report["routes"]), 54)
        self.assertEqual(report["help"]["is_help_command"], ["--help", "-h", "help"])
        self.assertEqual(report["routes"]["project rename-record-plan"]["handlers"],
                         ["aether_core::plan_project_record_rename"])
        self.assertFalse(report["checked_product"]["ordinary_source"]["bootstrap_output_fallback"])

    @unittest.skipUnless(os.environ.get("AETHER_STAGE0_REFERENCE"), "built workspace not selected")
    def test_live_help_matches_dispatch(self):
        cli = Path(os.environ["AETHER_STAGE0_REFERENCE"]).resolve(strict=True)
        report = cli_inventory.inventory()

        def help_text(*args):
            result = subprocess.run([cli, *args], check=True, capture_output=True, timeout=15)
            self.assertEqual(result.stderr, b"")
            return result.stdout.decode("utf-8").replace("\r\n", "\n").rstrip("\n")

        usage = help_text("--help")
        for alias in report["help"]["is_help_command"]:
            self.assertEqual(help_text(alias), usage)
        routes = set()
        for line in usage.splitlines():
            words = line.strip().split()
            if words[:1] == ["aether"] and words[1] != "<command>":
                routes.add(" ".join(words[1:3]) if words[1] in cli_inventory.GROUPS else words[1])
        self.assertEqual(routes, set(report["routes"]))
        for topic in sorted({route.split()[0] for route in routes} - {"help"}):
            with self.subTest(topic=topic):
                result = help_text("help", topic)
                self.assertEqual(help_text(topic, "-h"), result)
                self.assertEqual(help_text(topic, "--help"), result)
                self.assertTrue(result.endswith("run 'aether --help' for usage"))
                for line in usage.splitlines():
                    if line.strip().split()[:2] == ["aether", topic]:
                        self.assertIn(line, result.splitlines())

    def test_dispatch_controls(self):
        for original, changed, reason in (
            ('"help" | "--help" | "-h"', '"help" | "--help"', "is_help_command"),
            ('extra == "--product"', 'extra == "--removed"', "legacy --product"),
            ('"rename-record-plan" =>', '"renamed-plan" =>', "dispatch mismatch"),
            ('"bench" =>', '"unknown" => Ok(()),\n        "bench" =>', "dispatch mismatch"),
            ('"bench" =>', '"bench" => Ok(()),\n        "bench" =>', "dispatch mismatch"),
            ('bench_runner::execute(', 'other_runner::execute(', "missing handler"),
            ('aether registry rotate-key ', 'aether registry unknown ', "usage mismatch"),
            ('extra == "--native-object"', 'extra == "--new-object"', "compile options"),
            ('let plan = if is_record {', 'let plan = if !is_record {', "unreviewed dispatcher"),
        ):
            with self.subTest(original=original, changed=changed):
                self.assertIn(original, self.source)
                candidate = self.source.replace(original, changed, 1)
                with self.assertRaisesRegex(ValueError, reason):
                    cli_inventory.observe(candidate, self.bench, self.core)

    def test_undeclared_error_provider(self):
        original = "Err(choose_seed_only_failure(seed_error, source))"
        self.assertIn(original, self.core)
        changed = self.core.replace(original, "undeclared_provider(source)", 1)
        with self.assertRaisesRegex(ValueError, "checked product decision"):
            cli_inventory.observe(self.source, self.bench, changed)


class SeedInventory(unittest.TestCase):
    def test_baseline(self):
        report = inventory()
        self.assertEqual(len(report["units"]), 9)
        self.assertEqual([row["id"] for row in report["operations"] if row["guest_output_fixture"]], [8])
        self.assertEqual([row["id"] for row in report["operations"] if row["checked_text_fixture"]],
                         [1, 16, 17, 18, 19, 20, 32, 33, 34, 35])
        self.assertIn("selfhost/primitive_reader.ae", report["sha256"])
        self.assertTrue(all(row["fault_contract"] for row in report["operations"]))
        self.assertEqual([row["id"] for row in report["operations"] if row["entries"]],
                         [i for i in range(1, 43) if i != 20])

    def test_missing_modules(self):
        data = (ROOT / "seed/aether_seed.aeth").read_bytes()
        scan = inspect(data.replace(b"compile_modules", b"compile_missing"))
        with self.assertRaisesRegex(ProfileError, "entrypoints"):
            check_scan(scan)

    def test_equal_count_substitution(self):
        scan = inspect((ROOT / "seed/aether_seed.aeth").read_bytes())
        ops = scan["entrypoints"]["compile_modules"]["opcodes"]
        ops[ops.index("not")] = "render"
        ops.sort()
        with self.assertRaisesRegex(ProfileError, "compile_modules opcodes"):
            check_scan(scan)

    def test_seed_bytes(self):
        for ext in ("ae", "aeth"):
            path = "seed/aether_seed." + ext
            data = bytearray((ROOT / path).read_bytes())
            data[-1] ^= 1
            with self.subTest(path=path), self.assertRaisesRegex(ProfileError, path + " digest"):
                inventory({path: bytes(data)})

    def test_catalog(self):
        units = json.loads((ROOT / "native-compiler.project.json").read_bytes())["units"]
        for changed in (units[:-1], units + units[:1], [dict(units[0], role="lib")] + units[1:],
                        units[:1] + [units[2], units[1]] + units[3:]):
            with self.assertRaisesRegex(ProfileError, "native units"):
                check_units(changed)

    def test_native_bootstrap_inventory(self):
        import build_verifier
        from aether_zero import build_project_catalog
        from seed_inventory import check_native_digest

        report = inventory()["native_bootstrap"]
        commands = report["driver_commands"]
        self.assertEqual(len(commands), 12)
        self.assertEqual(commands["bootstrap_modules"],
                         {"provider": "linked seed", "operation": 4, "stdout": "AETH"})
        self.assertEqual(commands["eval"]["stdout"], "UTF-8")
        fragment = "selfhost/primitive_driver.ae.in"
        raw = (ROOT / fragment).read_bytes()
        for old, new, reason in (
            (b'"bootstrap"', b'"other"', "unclassified"),
            (b'"bootstrap"', b'"compile"', "duplicate"),
            (b"revise op <- 1", b"revise op <- 5", "misrouted"),
            (b"revise direct <- bright", b"revise direct <- dim", "dispatch digest"),
        ):
            with self.assertRaisesRegex(ProfileError, reason):
                inventory({fragment: raw.replace(old, new, 1)})
        catalog = build_project_catalog(ROOT / "native-compiler.project.json")[1]
        self.assertEqual(report["catalog_bytes"], len(catalog))
        self.assertEqual(report["catalog_sha256"], sha256(catalog).hexdigest())
        self.assertEqual(report["expected_backend_sha256"], build_verifier.BACKEND_SHA256)
        self.assertEqual(report["source_order"][0], "selfhost/native/main.ae")
        self.assertEqual(len(report["source_order"]), 8)
        entries = report["entries"]
        self.assertEqual(set(entries), {"verify", *build_verifier.COMPILERS, *build_verifier.EMITTERS})
        for route, names in (
            ("verifier", ["verify"]),
            ("compiler", ["compile", "compile_bundle", "compile_modules"]),
            ("linker", ["emit", "rebuild_verify", "rebuild_compile", "rebuild_compile_bundle",
                        "rebuild_compile_modules", "rebuild_host", "catalog", "run", "forge", "forge_extended",
                        "compose", "driver", "seal", "emit_filter"]),
        ):
            rows = [entries[key] for key in names]
            self.assertEqual({row["build_export"] for row in rows}, {route + "_{platform}"})
            self.assertEqual([row["selector"] for row in rows], {"verifier": [None], "compiler": [2, 3, 4],
                                                                 "linker": [*range(13), 14]}[route])
        path = report["source_order"][0]
        with self.assertRaisesRegex(ProfileError, "catalog digest"):
            inventory({path: (ROOT / path).read_bytes() + b"\n"})
        with self.assertRaisesRegex(ProfileError, "backend digest"):
            check_native_digest(SEED.read_bytes(), build_verifier.BACKEND_SHA256, "backend")

    def test_render_witness(self):
        # Hand-encoded v11 main: push 42, render, speak, push 0, yield.
        raw = bytes.fromhex(
            "414554480b 00000000 0000 0000 0100 04 6d61696e 00 02 00 00 0000 15000000 "
            "02 2a00000000000000 14 08 02 0000000000000000 09")
        weaves, names, count = verified_program(raw)
        self.assertEqual(count, 5)
        self.assertEqual(execute(weaves, names["main"], ()), (0, b"42"))


class StageZero(unittest.TestCase):
    def test_real_seed_inventory_and_main(self):
        raw = SEED.read_bytes()
        inventory = inspect(raw)
        self.assertEqual(inventory["weaves"], 90)
        self.assertEqual(inventory["instruction_count"], 27204)
        self.assertEqual(inventory["max_local_slots"], 133)
        self.assertEqual((inventory["artifact_bytes"], inventory["code_bytes"]), (113752, 107920))
        self.assertEqual(inventory["largest_literal_bytes"], {"text": 239, "bytes": 0})
        self.assertEqual(inventory["total_literal_bytes"], {"text": 8363, "bytes": 0})
        for entry, expected in {
            "main": (2, 10, 0, 0),
            "compile": (12751, 52725, 133, 200),
            "compile_bundle": (19406, 77589, 133, 200),
            "compile_modules": (20612, 83318, 133, 239),
        }.items():
            row = inventory["entrypoints"][entry]
            self.assertEqual((row["instruction_count"], row["code_bytes"], row["max_local_slots"],
                              row["largest_literal_bytes"]["text"]), expected)
        # A multibyte scalar counts by wire length. Uncalled code still
        # contributes to the whole artifact, never to main's call closure.
        fixture = program(weave(b"main", literal("\U0001f310") + b"\x11\x09"),
                          weave(b"helper", literal(bytes(9)) + b"\x1d\x09"))
        measured = inspect(fixture)
        self.assertEqual(measured["largest_literal_bytes"], {"text": 4, "bytes": 9})
        self.assertEqual(measured["entrypoints"]["main"]["total_literal_bytes"], {"text": 4, "bytes": 0})
        self.assertEqual(len(inventory["opcodes"]), 41)
        plain = inventory["entrypoints"]["compile"]
        self.assertEqual((plain["weaves"], len(plain["opcodes"]), plain["direct_call_sites"]), (1, 39, 0))
        self.assertEqual(inventory["entrypoints"]["compile_bundle"]["weaves"], 14)
        self.assertEqual(inventory["entrypoints"]["compile_modules"]["weaves"], 76)
        self.assertEqual(run(raw), 0)

    def test_real_seed_typechecks_all_encoded_weaves(self):
        self.assertEqual(verify(SEED.read_bytes()), (90, 27204))

    def test_typed_control_flow_and_call(self):
        # Conditional and unconditional edges join with the same Whole stack.
        # Main: push Truth; jump_if_dim 21; push Whole 7; jump 30;
        # alternate branch push Whole 8; call weave 1 with one arg; yield.
        code = b"\x03\x01\x16" + uint(21, 4) + whole(7) + b"\x17" + uint(30, 4) + whole(8)
        code += b"\x15" + uint(1, 2) + b"\x01\x09"
        main = weave(b"main", code)
        identity = weave(b"identity", b"\x05\0\0\x09", params=b"\x02\x01", locals_=b"\x02\0")
        self.assertEqual(verify(program(main, identity)), (2, 9))

    def test_reject_stack_types_and_local_state_disagreements(self):
        branch = b"\x03\x01\x16" + uint(21, 4)
        wrong_join = branch + whole(7) + b"\x17" + uint(23, 4) + b"\x03\x00\x09"
        initialization = whole(1) + b"\x04\0\0"
        local_join = b"\x03\x01\x16" + uint(24, 4) + initialization + b"\x17" + uint(24, 4)
        local_join += whole(2) + b"\x09"
        for code, locals_, reason in (
            (wrong_join, b"", "conflicting stack"),
            (local_join, b"\x02\x01", "conflicting stack or local state"),
            (b"\x03\x01" + whole(1) + b"\x0a\x09", b"", "wrong type"),
            (b"\x05\0\0\x09", b"\x02\x01", "uninitialized"),
            (initialization + b"\x06\0\0\x05\0\0\x09", b"\x02\x01", "moved local"),
            (initialization + whole(2) + b"\x07\0\0\x09", b"\x02\0", "immutable"),
            (initialization * 2 + whole(1) + b"\x09", b"\x02\x01", "already initialized"),
            (whole(1), b"", "falls off"),
            (whole(1) + b"\x09" + whole(1) + b"\x09", b"", "unreachable"),
            (b"\x17\0\0\0\0", b"", "no reachable yield"),
            (whole(1) * 257 + b"\x09", b"", "stack exceeds"),
        ):
            with self.subTest(reason=reason), self.assertRaisesRegex(ProfileError, reason):
                verify(program(weave(b"main", code, locals_=locals_)))

    def test_arithmetic_known_output(self):
        # (3 - 8) * 4 + (-1)
        code = whole(3) + whole(8) + b"\x0b" + whole(4) + b"\x0c" + whole(-1) + b"\x0a\x09"
        self.assertEqual(run(program(weave(b"main", code))), -21)

    def test_reject_invalid_container_and_wire_fields(self):
        good = program(weave(b"main", whole(1) + b"\x09"))
        for data, reason in (
            (good[:-1], "truncated"), (good + b"x", "trailing"), (bytes(MAX_ARTIFACT + 1), "exceeds"),
            (program(weave(b"main", b"\x08" * (MAX_INSTRUCTIONS + 1))), "instruction limit"),
            (b"AETH\x0c" + good[5:], "only AETH v11"), (good[:5] + b"\x01" + good[6:], "tables"),
            (program(weave(b"main", b"\x09", kind=1)), "total guest"),
            (program(weave(b"main", b"\x09", effect=1)), "total guest"),
            (program(weave(b"main", b"\x41")), "unsupported primitive opcode"),
            (program(weave(b"main", b"\x03\x02\x09")), "Truth"),
            (program(weave(b"main", b"\x01\x01\0\0\0\xff\x09")), "UTF-8"),
            (program(weave(b"main", b"\x05\0\0\x09")), "local index"),
            (program(weave(b"main", b"\x17\x01\0\0\0\x09")), "instruction boundary"),
            (program(weave(b"main", b"\x15\x01\0\0\x09")), "call target"),
            (program(weave(b"main", b"\x15\0\0\x01\x09")), "argument count"),
            (program(weave(b"main", b"\x09"), weave(b"main", b"\x09")), "duplicate"),
            (program(weave(b"main", b"\x09"), weave(b"compile", b"\x09")), "compile ABI"),
        ):
            with self.subTest(reason=reason), self.assertRaisesRegex(ProfileError, reason):
                inspect(data)

    def test_non_executable_or_unsafe_whole_main_has_no_result(self):
        for code, reason in (
            (b"\x0a\x09", "underflow"),
            (whole(1) + b"\x09\x09", "trailing"),
            (whole(1), "terminating yield"),
            (whole((1 << 63) - 1) + whole(1) + b"\x0a\x09", "overflow"),
            (whole(-(1 << 63)) + whole(1) + b"\x0b\x09", "overflow"),
            (whole(1) * 257 + b"\x09", "stack limit"),
            (whole(1) + (whole(1) + b"\x0a") * 512 + b"\x09", "step limit"),
            (b"\x17\0\0\0\0", "outside the straight-line"),
        ):
            with self.subTest(reason=reason), self.assertRaisesRegex(ProfileError, reason):
                run(program(weave(b"main", code)))

    @unittest.skipUnless(os.environ.get("AETHER_STAGE0_REFERENCE"), "reference CLI not selected")
    def test_products_of_real_seed_agree_with_both_hosts(self):
        aether = str(Path(os.environ["AETHER_STAGE0_REFERENCE"]).resolve(strict=True))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, expr, value in (
                ("sum", "sum 4 5", 9),
                ("difference", "difference 3 8", -5),
                ("product", "product 3 8", 24),
            ):
                with self.subTest(expr=expr):
                    source = root / f"{name}.ae"
                    artifact = root / f"{name}.aeth"
                    source.write_bytes(f"world maincase\n\nweave main [] -> Whole:\n  yield {expr}\n".encode())
                    subprocess.run(
                        [aether, "forge", str(SEED), str(source), "--output", str(artifact)],
                        check=True, capture_output=True, timeout=30,
                    )
                    observed = subprocess.check_output([aether, "run", str(artifact)], timeout=30)
                    self.assertRegex(observed.strip(), rb"^Aether [0-9.]+ exited with " + str(value).encode() + rb"$")
                    self.assertGreater(verify(artifact.read_bytes())[1], 0)
                    self.assertEqual(run(artifact.read_bytes()), value)
                    self.assertEqual(forge(SEED.read_bytes(), source.read_bytes()), artifact.read_bytes())

    def test_typed_buffer_compiler_contract(self):
        """Freeze existing collection behavior without widening pure execution."""
        from verify_primitive import verified_program

        cases = (
            ("arena-buffer", 7),
            ("arena-truth-buffer", 1),
            ("arena-full", -2),
            ("arena-lookup-fallback", 99),
            ("arena-exhausted", -1),
            ("arena-inventory-audit", 42),
        )
        samples = HERE.parents[1] / "examples"
        compiler, names, _ = verified_program(SEED.read_bytes())
        reference = os.environ.get("AETHER_STAGE0_REFERENCE")
        with tempfile.TemporaryDirectory() as temp:
            for name, expected in cases:
                with self.subTest(case=name):
                    source = samples / (name + ".ae")
                    emitted, diagnostics = execute(compiler, names["compile"],
                                                   (source.read_text(encoding="utf-8"),))
                    self.assertEqual(diagnostics, b"")
                    self.assertTrue(emitted.startswith(b"AETH\x0b"))
                    self.assertGreater(int.from_bytes(emitted[5:9], "little"), 0)
                    with self.assertRaisesRegex(ProfileError, "arena.*primitive profile"):
                        run_primitive(emitted)
                    checked = forge(SEED.read_bytes(), source.read_bytes(), arena_buffers_output=True)
                    self.assertEqual(checked, emitted)
                    self.assertEqual(run_primitive(checked, arena_buffers=True), (expected, b""))
                    self.assertEqual(run_primitive(checked, arena_buffers=True), (expected, b""))
                    if reference:
                        for mode in ("product", "bootstrap"):
                            compiled = Path(temp) / f"{name}-{mode}.aeth"
                            options = ["--bootstrap"] if mode == "bootstrap" else []
                            build = subprocess.run([reference, "compile", str(source),
                                                    "--output", str(compiled), *options],
                                                   capture_output=True, timeout=30)
                            self.assertEqual(build.returncode, 0, build.stderr)
                            if mode == "product":
                                self.assertEqual(compiled.read_bytes(), emitted)
                            output = subprocess.check_output([reference, "run", str(compiled)],
                                                             timeout=30).strip()
                            self.assertRegex(output, rb"^Aether [0-9.]+ exited with "
                                             + str(expected).encode("ascii") + rb"$")

    def test_arena_profile_respects_reference_capacity_and_host_budgets(self):
        from aeth11 import MAX_ARENA

        seed = SEED.read_bytes()
        for kind, stride in (("Whole", 8), ("Truth", 1)):
            for capacity in (-1, 0, 1, 2, 9223372036854775807):
                for budget in sorted({15, 16, 15 + stride, 16 + stride, 16 + 2 * stride}):
                    with self.subTest(kind=kind, capacity=capacity, budget=budget):
                        source = f"""world bounded_buffer

weave main [] -> Whole:
  bind memory <- arena {budget}
  bind mutable values <- buffer {kind}
  choose allocate access memory move values {capacity} into values:
    yield 1
  otherwise:
    yield 0
"""
                        artifact = forge(seed, source.encode("ascii"), arena_buffers_output=True)
                        self.assertEqual(run_primitive(artifact, arena_buffers=True),
                                         (int(capacity >= 0 and 16 + capacity * stride <= budget), b""))
        source = HERE.parents[1] / "examples/arena-inventory-audit.ae"
        artifact = forge(seed, source.read_bytes(), arena_buffers_output=True)
        for limit, error in (({"work": 50}, "byte-work"), ({"live_limit": 50}, "live payload"),
                             ({"fuel": 1}, "fuel")):
            with self.assertRaisesRegex(ProfileError, error):
                run_primitive(artifact, arena_buffers=True, **limit)
        for budget in (0, MAX_ARENA + 1):
            bad_budget = artifact[:5] + uint(budget, 4) + artifact[9:]
            with self.assertRaisesRegex(ProfileError, "arena budget"):
                run_primitive(bad_budget, arena_buffers=True)
        with self.assertRaisesRegex(ProfileError, "closed resource profile"):
            load(artifact, atlas_ports=True, arena_buffers=True)

    @unittest.skipUnless(os.environ.get("AETHER_STAGE0_REFERENCE"), "reference CLI not selected")
    def test_project_rename_plan_preserves_sources_and_refuses_stale(self):
        cli = str(Path(os.environ["AETHER_STAGE0_REFERENCE"]).resolve(strict=True))
        root = HERE.parents[1]
        project_name = "arena-inventory.project.json"
        stock = "showcases/arena_inventory/stock.ae"
        main = "showcases/arena_inventory/main.ae"
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            for name in (project_name, stock, main):
                p = work / name
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes((root / name).read_bytes())

            def snapshot():
                return {p.relative_to(work).as_posix(): p.read_bytes()
                        for p in work.rglob("*") if p.is_file()}

            expected_snapshot = snapshot()
            base = [cli, "project", "rename-plan", str(work / project_name), stock, "total"]
            args = [*base, "combine"]
            first = subprocess.check_output(args, timeout=45)
            plan = json.loads(first)
            digest = plan["plan_sha256"]
            self.assertEqual(plan["schema"], "aether.project-weave-rename-plan/v1")
            same = subprocess.check_output([*args, "--expect-plan-sha256", digest], timeout=45)
            self.assertEqual(first, same)
            self.assertEqual(snapshot(), expected_snapshot)
            files = {f["unit"]: f for f in plan["files"]}
            self.assertEqual([e["kind"] for e in files[stock]["edits"]], ["declaration"])
            self.assertEqual([e["kind"] for e in files[main]["edits"]], ["call"])

            def refusal(command, reason, expected):
                result = subprocess.run(command, capture_output=True, timeout=45)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(reason, result.stderr)
                self.assertEqual(result.stdout, b"")
                self.assertEqual(snapshot(), expected)

            refusal([*base, "quantity"], b"name collision", expected_snapshot)
            changed = expected_snapshot[stock] + b"\n"
            (work / stock).write_bytes(changed)
            refusal([*args, "--expect-plan-sha256", digest], b"stale rename plan", snapshot())
            (work / stock).write_bytes(expected_snapshot[stock])

            # Request an actual candidate against the reviewed snapshot.
            # The output directory is not part of the original project.
            with tempfile.TemporaryDirectory() as output_dir:
                out = Path(output_dir) / "candidate.json"
                cand_base = [cli, "project", "rename-candidate", str(work / project_name),
                             stock, "total"]
                cand_args = [*cand_base, "combine", "--expect-plan-sha256", digest,
                             "--output-new", str(out)]
                refusal([*cand_base, "combine", "--output-new", str(out)],
                        b"requires --expect-plan-sha256", expected_snapshot)
                refusal([*cand_base, "quantity", *cand_args[-4:]],
                        b"name collision", expected_snapshot)
                changed = expected_snapshot[stock] + b"\n"
                (work / stock).write_bytes(changed)
                refusal(cand_args, b"stale rename plan", snapshot())
                self.assertEqual(list(Path(output_dir).iterdir()), [])
                (work / stock).write_bytes(expected_snapshot[stock])

                subprocess.run(cand_args, capture_output=True, check=True, timeout=45)
                unlocked_bytes = out.read_bytes()
                self.assertEqual(json.loads(unlocked_bytes)["manifest"].encode("utf-8"),
                                 expected_snapshot[project_name])
                self.assertEqual(snapshot(), expected_snapshot)
                second = out.with_name("candidate-repeat.json")
                subprocess.run([*cand_args[:-1], str(second)], capture_output=True,
                               check=True, timeout=45)
                self.assertEqual(second.read_bytes(), unlocked_bytes)
                second.unlink()
                out.unlink()

                # Lock the fixture, then prove the earlier digest no longer
                # authorizes publication and the new candidate refreshes locks.
                manifest = json.loads(expected_snapshot[project_name])
                manifest["lock"] = {"units": [
                    {"path": unit, "sha256": sha256(expected_snapshot[unit]).hexdigest()}
                    for unit in (stock, main)
                ]}
                (work / project_name).write_text(json.dumps(manifest), encoding="utf-8")
                locked_snapshot = snapshot()
                refusal(cand_args, b"stale rename plan", locked_snapshot)
                locked_plan = json.loads(subprocess.check_output(args, timeout=45))
                cand_args[-3] = locked_plan["plan_sha256"]
                out.write_bytes(b"racing writer")
                refusal(cand_args, b"could not publish a new candidate", locked_snapshot)
                self.assertEqual(out.read_bytes(), b"racing writer")
                self.assertEqual(list(Path(output_dir).iterdir()), [out])
                out.unlink()
                result = subprocess.run(cand_args, capture_output=True, check=True, timeout=45)
                self.assertEqual(result.stdout, b"")
                self.assertEqual(snapshot(), locked_snapshot)
                self.assertEqual(list(Path(output_dir).iterdir()), [out])
                bundle = json.loads(out.read_bytes())
                self.assertEqual(bundle["schema"], "aether.project-weave-rename-candidate/v1")
                self.assertEqual(bundle["plan_sha256"], locked_plan["plan_sha256"])
                self.assertEqual(bundle["original_project_sha256"],
                                 sha256(locked_snapshot[project_name]).hexdigest())
                self.assertEqual(bundle["candidate_aeth_sha256"],
                                 locked_plan["candidate_aeth_sha256"])
                self.assertEqual(set(f["unit"] for f in bundle["files"]), {stock, main})
                self.assertEqual(len(bundle["files"]), 2)
                manifest_bytes = bundle["manifest"].encode("utf-8")
                self.assertEqual(sha256(manifest_bytes).hexdigest(), bundle["manifest_sha256"])
                materialized = {f["unit"]: f for f in bundle["files"]}

            # Independently reconstruct the expected edits byte-for-byte, then
            # materialize the validated bundle in this disposable test project.
            (work / project_name).write_bytes(manifest_bytes)
            for unit, info in files.items():
                contents = expected_snapshot[unit]
                self.assertEqual(sha256(contents).hexdigest(), info["before_sha256"])
                for e in reversed(info["edits"]):
                    start, end = e["start_byte"], e["end_byte"]
                    self.assertEqual(contents[start:end], b"total")
                    contents = contents[:start] + b"combine" + contents[end:]
                self.assertEqual(sha256(contents).hexdigest(), info["after_sha256"])
                self.assertEqual(materialized[unit]["sha256"], info["after_sha256"])
                candidate_bytes = materialized[unit]["source"].encode("utf-8")
                self.assertEqual(candidate_bytes, contents)
                # An independent fixture oracle, not computed from the plan ranges.
                needle = b"export weave total " if unit == stock else b"call stock.total"
                replacement = (b"export weave combine " if unit == stock
                               else b"call stock.combine")
                self.assertEqual(expected_snapshot[unit].count(needle), 1)
                self.assertEqual(candidate_bytes, expected_snapshot[unit].replace(needle, replacement))
                (work / unit).write_bytes(candidate_bytes)
            binary = work / "renamed.aeth"
            subprocess.run([cli, "project", "build", str(work / project_name), "--output",
                            str(binary)], check=True, capture_output=True, timeout=45)
            data = binary.read_bytes()
            self.assertEqual(sha256(data).hexdigest(), plan["candidate_aeth_sha256"])
            self.assertEqual(run_text_input(data, object_name="inventory", data=b"7 5",
                                            arena_buffers=True), (12, b""))

    def test_module_seed_rejects_nonterminal_resource_outcomes(self):
        prefix = """world resource_scope

weave main [] -> Whole:
  bind memory <- arena 32
  bind mutable items <- buffer Whole
  bind mutable result <- 0
"""
        valid_tail = """  choose allocate access memory move items 2 into items:
    choose append move items 9 into items:
      choose at borrow items 0 into result:
        yield result
      otherwise:
        yield -3
    otherwise:
      yield -2
  otherwise:
    yield -1
"""
        nested = """  choose bright:
    choose allocate access memory move items 2 into items:
      yield 1
    otherwise:
      yield -2
  yield 0
"""
        def catalog(source):
            return ("aether.seed-modules/v1\nentry main.ae\npackages 0\nunits 1\n"
                    f"unit main.ae main {len(source)}\nsource\n" + source).encode("utf-8")

        valid = prefix + valid_tail
        invalid = (prefix + valid_tail + "  yield 0\n", prefix + nested)
        seed = SEED.read_bytes()
        artifact = forge(seed, catalog(valid), modules=True, arena_buffers_output=True)
        self.assertEqual(run_primitive(artifact, arena_buffers=True), (9, b""))
        for source in invalid:
            with self.subTest(source=source), self.assertRaisesRegex(
                    ProfileError, "AE-SEED-018.*resource outcome choose"):
                forge(seed, catalog(source), modules=True, arena_buffers_output=True)

        if os.environ.get("AETHER_STAGE0_REFERENCE"):
            cli = str(Path(os.environ["AETHER_STAGE0_REFERENCE"]).resolve(strict=True))
            with tempfile.TemporaryDirectory() as directory:
                work = Path(directory)
                path = work / "project.json"
                unit = work / "main.ae"
                out = work / "probe.aeth"
                path.write_text(json.dumps({
                    "schema": "aether.project/v1", "name": "resource_scope",
                    "version": "0.1.0", "units": [{"path": "main.ae", "role": "main"}],
                }), encoding="utf-8")
                for source in invalid:
                    unit.write_bytes(source.encode("utf-8"))
                    result = subprocess.run([cli, "project", "build", str(path),
                                             "--output", str(out)],
                                            capture_output=True, timeout=45)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(b"AE-SEED-018", result.stderr)
                    self.assertNotIn(b"unknown Aether opcode", result.stderr)
                    self.assertNotIn(b"artifact is shorter", result.stderr)
                    line, = (line for line in result.stderr.splitlines()
                             if line.startswith(b"AETHER_SEED_ERROR:"))
                    packet = json.loads(line.removeprefix(b"AETHER_SEED_ERROR:"))
                    self.assertEqual((packet["code"], packet["origin"]),
                                     ("AE-SEED-018", "seed-speak"))
                    self.assertIn("final statement of a weave root", packet["message"])
                    self.assertFalse(out.exists())
                unit.write_bytes(valid.encode("utf-8"))
                subprocess.run([cli, "project", "build", str(path), "--output", str(out)],
                               check=True, capture_output=True, timeout=45)
                self.assertEqual(out.read_bytes(), artifact)

    def test_inventory_modules_compose_arena_with_granted_text(self):
        root = HERE.parents[1]
        project = root / "arena-inventory.project.json"
        manifest = json.loads(project.read_bytes())
        units = [(u["path"], u["role"], (root / u["path"]).read_bytes().replace(b"\r\n", b"\n"))
                 for u in manifest["units"]]
        main, = (name for name, role, _ in units if role == "main")
        header = f"aether.seed-modules/v1\nentry {main}\npackages 0\nunits {len(units)}\n"
        header += "".join(f"unit {name} {role} {len(source)}\n" for name, role, source in units)
        catalog = (header + "source\n").encode("ascii") + b"".join(src for _, _, src in units)
        artifact = forge(SEED.read_bytes(), catalog, modules=True, text_input_output=True,
                         arena_buffers_output=True)
        cases = [(f"{a} {b}".encode("ascii"), a + b) for a in range(10) for b in range(10)]
        refusals = [(raw, -6) for raw in (b"", b"7", b"7x5", b"7 5\n", b"7 x", b"10 5")]
        for data, expected in cases + refusals:
            with self.subTest(data=data):
                self.assertEqual(run_text_input(artifact, object_name="inventory", data=data,
                                                arena_buffers=True), (expected, b""))
        for name, data, error in (
            ("inventory", None, "memory read refused"),
            ("other", b"7 5", "memory read refused"),
            ("inventory", b"x" * 4097, "bounded caller-provided bytes"),
        ):
            with self.assertRaisesRegex(ProfileError, error):
                run_text_input(artifact, object_name=name, data=data, arena_buffers=True)
        with self.assertRaisesRegex(ProfileError, "arena.*primitive profile"):
            run_text_input(artifact, object_name="inventory", data=b"7 5")
        with self.assertRaisesRegex(ProfileError, "only total guest"):
            run_primitive(artifact, arena_buffers=True)
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            path = work / "inventory.catalog"
            path.write_bytes(catalog)
            standalone = work / "independent.aeth"
            env = {**os.environ, "PATH": ""}
            subprocess.run([sys.executable, "-B", str(HERE / "forge_primitive.py"),
                            str(SEED), str(path), "--text-input-modules", "--arena-buffers",
                            "--output", str(standalone)], env=env, check=True, capture_output=True,
                           timeout=30)
            self.assertEqual(standalone.read_bytes(), artifact)
            if reference := os.environ.get("AETHER_STAGE0_REFERENCE"):
                executable = str(Path(reference).resolve(strict=True))
                product = work / "product.aeth"
                subprocess.run([executable, "project", "build", str(project), "--output",
                                str(product)], check=True, capture_output=True, timeout=45)
                self.assertEqual(product.read_bytes(), artifact)
                for data, expected in [cases[0], cases[75], cases[-1], *refusals]:
                    (work / "inventory").write_bytes(data)
                    result = subprocess.check_output([executable, "run", str(product),
                                                      "--grant-read", str(work)],
                                                     cwd=work, timeout=30).strip()
                    self.assertRegex(result, rb"^Aether [0-9.]+ exited with "
                                     + str(expected).encode("ascii") + rb"$")

    def test_arena_profile_counts_written_items_not_capacity(self):
        source = b"""world inventory_count

weave main [] -> Whole:
  bind memory <- arena 40
  bind mutable values <- buffer Whole
  choose allocate access memory move values 3 into values:
    choose append move values -42 into values:
      yield count borrow values
    otherwise:
      yield -2
  otherwise:
    yield -1
"""
        artifact = forge(SEED.read_bytes(), source, arena_buffers_output=True)
        self.assertEqual(run_primitive(artifact, arena_buffers=True), (1, b""))

    def test_arena_verifier_requires_exact_moved_owner_and_live_borrow(self):
        from aeth11 import APPEND_BUFFER, ARENA, BUFFER_WHOLE, DECLARE_ARENA, MAKE_BUFFER

        def ins(op, slot):
            return bytes((op,)) + uint(slot, 2)

        prefix = (bytes((DECLARE_ARENA,)) + ins(4, 0)
                  + bytes((MAKE_BUFFER, 2)) + ins(4, 1)
                  + bytes((MAKE_BUFFER, 2)) + ins(4, 2))
        locals_ = bytes((ARENA, 0, BUFFER_WHOLE, 1, BUFFER_WHOLE, 1))
        for operations, error in (
            (ins(6, 1) + ins(6, 2) + whole(1)
             + bytes((APPEND_BUFFER, 2)) + uint(1, 2), "wrong type or depth"),
            (ins(5, 1) + ins(6, 1) + whole(9)
             + bytes((APPEND_BUFFER, 2)) + uint(1, 2), "live borrow"),
        ):
            artifact = program(weave(b"main", prefix + operations + whole(0) + bytes((9,)),
                                     locals_=locals_))
            artifact = artifact[:5] + uint(64, 4) + artifact[9:]
            with self.assertRaisesRegex(ProfileError, error):
                run_primitive(artifact, arena_buffers=True)

    def test_arena_profile_refuses_resource_parameters(self):
        source = HERE.parents[1] / "examples/arena-access-weave.ae"
        with self.assertRaisesRegex(ProfileError, "unsupported parameter type"):
            forge(SEED.read_bytes(), source.read_bytes(), arena_buffers_output=True)

    def test_forge_runs_the_actual_compiler(self):
        seed = SEED.read_bytes()
        first = forge(seed, SOURCE_42)
        self.assertEqual(first, forge(seed, SOURCE_42))
        self.assertEqual(run(first), 42)
        with self.assertRaisesRegex(ProfileError, "AE-SEED-010"):
            forge(seed, INVALID_SOURCE)

    def test_actual_seed_emits_unused_exports_and_binds_called_exports(self):
        seed = SEED.read_bytes()
        for ending in (b"\n", b"\r\n"):
            for body in (b"yield sum 40 2", b"yield call spare"):
                with self.subTest(ending=ending, body=body):
                    source = (b"world witness\n\nexport weave spare [] -> Whole:\n"
                              b"  yield sum 25 2\n\nweave main [] -> Whole:\n  "
                              + body + b"\n")
                    artifact = forge(seed, source.replace(b"\n", ending))
                    weaves, names = load(artifact)
                    self.assertEqual(list(names), ["spare", "main"])
                    self.assertEqual(execute(weaves, names["spare"], ()), (27, b""))
                    self.assertEqual(run_primitive(artifact),
                                     (27 if body.endswith(b"spare") else 42, b""))

    @unittest.skipUnless(os.environ.get("AETHER_STAGE0_REFERENCE"), "reference CLI not selected")
    def test_single_file_exports_match_product_and_bootstrap(self):
        aether = str(Path(os.environ["AETHER_STAGE0_REFERENCE"]).resolve(strict=True))
        fixture = (b"world witness\n\nexport weave spare [] -> Whole:\n"
                   b"  yield sum 25 2\n\nweave main [] -> Whole:\n  yield sum 40 2\n")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "exports.ae"
            source.write_bytes(fixture)
            expected = forge(SEED.read_bytes(), fixture)
            for mode in ((), ("--bootstrap",)):
                out = root / ("bootstrap.aeth" if mode else "product.aeth")
                with self.subTest(mode=mode):
                    subprocess.run([aether, "compile", str(source), "--output", str(out), *mode],
                                   check=True, capture_output=True, timeout=30)
                    weaves, names = load(out.read_bytes())
                    self.assertEqual(list(names), ["spare", "main"])
                    self.assertEqual(execute(weaves, names["spare"], ()), (27, b""))
                    self.assertEqual(run_primitive(out.read_bytes()), (42, b""))
                    if not mode:
                        self.assertEqual(out.read_bytes(), expected)

    def test_actual_seed_recognizes_only_import_statement_tokens(self):
        seed = SEED.read_bytes()
        source = (b'world literal\n\nweave main [] -> Whole:\n'
                  b'  bind label <- "import unit \\"lib.ae\\" as lib"\n'
                  b'  yield measure borrow label\n')
        malformed = (b'import unit', b'import unit lib.ae', b'import"lib.ae"',
                     b'  import unit "lib.ae" as lib', b'  import\tunit "lib.ae" as lib')
        for ending in (b"\n", b"\r\n"):
            with self.subTest(ending=ending):
                self.assertEqual(run_primitive(forge(seed, source.replace(b"\n", ending))), (27, b""))
                for declaration in (b'import unit "lib.ae" as lib', *malformed):
                    raw = b"world witness\n" + declaration + b"\n\nweave main [] -> Whole:\n  yield 42\n"
                    with self.assertRaisesRegex(ProfileError, "AE-SEED-012"):
                        forge(seed, raw.replace(b"\n", ending))

    def test_forge_rejects_invalid_compiler_result_and_exhausted_budgets(self):
        good = program(weave(b"main", whole(42) + b"\x09"))
        for artifact, source, limits, reason in (
            (b"bad", SOURCE_42, {}, "truncated"),
            (compiler(literal(b"no") + b"\x09"), SOURCE_42, {}, "truncated"),
            (compiler(literal(good) + b"\x09"), b"\xff", {}, "not UTF-8"),
            (SEED.read_bytes(), SOURCE_42, {"fuel": 2}, "fuel exhausted"),
            (compiler(literal(good) + b"\x09"), SOURCE_42, {"live_limit": len(SOURCE_42)}, "live payload"),
            (compiler(literal(b"") + literal(good) + b"\x1b\x09"), SOURCE_42, {"work": 1}, "byte-work"),
            (compiler(literal("a" * 65537) + b"\x08" + literal(good) + b"\x09"), SOURCE_42, {},
             "diagnostic output exceeds"),
            (compiler(literal(b"\xff") + b"\x21\x20\x09"), SOURCE_42, {}, "utf-8"),
            (compiler(whole(-1) + b"\x24\x09"), SOURCE_42, {}, "encoded width"),
            (compiler(literal(b"a") + whole(1) + whole(42) + b"\x28\x09"), SOURCE_42, {}, "byte index"),
            (compiler(whole(-(1 << 63)) + whole(-1) + b"\x1a\x2a\x09"), SOURCE_42, {}, "overflow"),
            (compiler(whole(4) + whole(0) + b"\x19\x2a\x09"), SOURCE_42, {}, "zero"),
            (compiler(literal("-0") + b"\x23\x2a\x09"), SOURCE_42, {}, "canonical"),
        ):
            with self.subTest(reason=reason), self.assertRaisesRegex(ProfileError, reason):
                forge(artifact, source, **limits)

    def test_typed_compile_loop_is_not_unbounded(self):
        output = program(weave(b"main", whole(42) + b"\x09"))
        # Both edges typecheck, but only the backward edge executes.
        loop = b"\x03\x00\x16" + uint(0, 4) + literal(output) + b"\x09"
        with self.assertRaisesRegex(ProfileError, "fuel exhausted"):
            forge(compiler(loop), SOURCE_42, fuel=20)

    def test_call_order_and_caller_stack(self):
        callee = weave(b"difference_case", b"\x05\0\0\x05\x01\0\x0b\x09",
                       params=b"\x02\x01" * 2, locals_=b"\x02\0" * 2)
        code = whole(100) + whole(9) + whole(3) + b"\x15\x01\0\x02\x0b\x09"
        self.assertEqual(run_primitive(program(weave(b"main", code), callee)), (94, b""))
        recursive = weave(b"main", b"\x15\0\0\0\x09")
        with self.assertRaisesRegex(ProfileError, "call-frame limit"):
            run_primitive(program(recursive), frame_limit=3)

    def test_nested_frames_share_fuel_work_and_live_payload(self):
        # Store data in the caller, then execute the same allocating
        # helper twice. Its output stays on the caller operand stack.
        main = weave(b"main", literal(b"." * 8) + b"\x04\0\0" +
                     b"\x15\x01\0\0" * 2 + b"\x0a\x09", locals_=b"\x04\0")
        helper_code = literal(b"abc") + literal(b"def") + b"\x1b\x1d\x09"
        artifact = program(main, weave(b"size", helper_code))
        self.assertEqual(run_primitive(artifact, fuel=16, work=24, live_limit=14), (12, b""))
        for limits, diagnostic in (({"fuel": 15}, "fuel"), ({"work": 23}, "byte-work"),
                                   ({"live_limit": 13}, "live payload")):
            with self.subTest(limits=limits), self.assertRaisesRegex(ProfileError, diagnostic):
                run_primitive(artifact, **limits)

    def test_frame_return_releases_local_payload_and_keeps_speak(self):
        main = weave(b"main", b"\x15\x01\0\0" * 2 + b"\x0a\x09")
        code = literal(b"a" * 40) + b"\x04\0\0" + literal("word") + b"\x08" + whole(21) + b"\x09"
        artifact = program(main, weave(b"worker", code, locals_=b"\x04\0"))
        self.assertEqual(run_primitive(artifact, live_limit=48), (42, b"wordword"))
        with self.assertRaisesRegex(ProfileError, "live payload"):
            run_primitive(artifact, live_limit=47)

    def test_real_bundles_forge_and_run_with_no_tool_path(self):
        forge_cli = [sys.executable, "-E", "-S", "-B", str(HERE / "forge_primitive.py"), str(SEED)]
        run_cli = [sys.executable, "-E", "-S", "-B", str(HERE / "run_primitive.py")]
        reference = os.environ.get("AETHER_STAGE0_REFERENCE")
        reference = str(Path(reference).resolve(strict=True)) if reference else None
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            env = {key: os.environ[key] for key in ("SystemRoot",) if key in os.environ}
            env["PATH"] = str(root / "no-tools")
            for name in ("whole", "chain", "fanin"):
                with self.subTest(name=name):
                    fixture = HERE.parents[1] / "examples" / f"seed-bundle-{name}.aeb"
                    artifact = root / f"{name}.aeth"
                    subprocess.run([*forge_cli, str(fixture), "--bundle", "--output", str(artifact)],
                                   capture_output=True, check=True, timeout=30, env=env)
                    output = subprocess.check_output([*run_cli, str(artifact)], timeout=30, env=env)
                    self.assertEqual(output.strip(), b"AETH stage-0 primitive main returned 84")
                    self.assertEqual(forge(SEED.read_bytes(), fixture.read_bytes(), bundle=True),
                                     artifact.read_bytes())
                    if reference:
                        other = root / f"{name}-ref.aeth"
                        subprocess.run([reference, "forge-bundle", str(SEED), str(fixture),
                                        "--output", str(other)], capture_output=True, check=True, timeout=30)
                        self.assertEqual(other.read_bytes(), artifact.read_bytes())
            fanin = (HERE.parents[1] / "examples" / "seed-bundle-fanin.aeb").read_bytes()
            changed = fanin.replace(b"increment 41", b"increment 43", 1)
            self.assertNotEqual(changed, fanin)  # lengths remain valid
            value, spoken = run_primitive(forge(SEED.read_bytes(), changed, bundle=True))
            self.assertEqual((value, spoken), (88, b""))
            bad = root / "bad.aeb"
            bad.write_bytes(b"aether.seed-bundle/v1\n")
            refused = root / "bad.aeth"
            process = subprocess.run([*forge_cli, str(bad), "--bundle", "--output", str(refused)],
                                     capture_output=True, timeout=15, env=env)
            self.assertNotEqual(process.returncode, 0)
            self.assertIn(b"AE-SEED-016", process.stderr)
            self.assertFalse(refused.exists())

    def test_real_module_catalogs_forge_and_run_with_no_tool_path(self):
        fixture = HERE.parents[1] / "examples" / "seed-modules-general.aem"
        original = fixture.read_bytes()
        ordinary_only = compiler(literal(program(weave(b"main", whole(42) + b"\x09"))) + b"\x09")
        with self.assertRaisesRegex(ProfileError, "missing compile_modules"):
            forge(ordinary_only, original, modules=True)
        with self.assertRaisesRegex(ProfileError, "mutually exclusive"):
            forge(SEED.read_bytes(), original, bundle=True, modules=True)
        changed = original.replace(b"merge.combine 41", b"merge.combine 43", 1)
        self.assertNotEqual(changed, original)
        forge_cli = [sys.executable, "-E", "-S", "-B", str(HERE / "forge_primitive.py"), str(SEED)]
        run_cli = [sys.executable, "-E", "-S", "-B", str(HERE / "run_primitive.py")]
        reference = os.environ.get("AETHER_STAGE0_REFERENCE")
        reference = str(Path(reference).resolve(strict=True)) if reference else None
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            env = {key: os.environ[key] for key in ("SystemRoot",) if key in os.environ}
            env["PATH"] = str(root / "no-tools")
            for label, content, expected in (("catalog", original, 85), ("edited", changed, 89)):
                with self.subTest(label=label):
                    source, artifact = root / f"{label}.aem", root / f"{label}.aeth"
                    source.write_bytes(content)
                    subprocess.run([*forge_cli, str(source), "--modules", "--output", str(artifact)],
                                   capture_output=True, check=True, timeout=30, env=env)
                    output = subprocess.check_output([*run_cli, str(artifact)], timeout=30, env=env)
                    self.assertEqual(output.strip(), f"AETH stage-0 primitive main returned {expected}".encode())
                    actual = artifact.read_bytes()
                    self.assertEqual(forge(SEED.read_bytes(), content, modules=True), actual)
                    names = load(actual)[1]
                    self.assertEqual(len(names), 5)
                    self.assertFalse(any("ignored" in name for name in names))
                    if reference:
                        other = root / f"{label}-ref.aeth"
                        subprocess.run([reference, "forge-modules", str(SEED), str(source),
                                        "--output", str(other)], capture_output=True, check=True, timeout=30)
                        self.assertEqual(other.read_bytes(), actual)
            needle = b'import unit "lib/right.ae"'
            for bad in (original.replace(needle, b'import unit "lib/ghost.ae"', 1),
                        original.replace(needle, b'import unit "lib/merge.ae"', 1)):
                self.assertNotEqual(bad, original)
                source = root / "bad.aem"
                source.write_bytes(bad)
                absent = root / "absent.aeth"
                refused = subprocess.run([*forge_cli, str(source), "--modules", "--output", str(absent)],
                                         capture_output=True, timeout=30, env=env)
                self.assertNotEqual(refused.returncode, 0)
                self.assertIn(b"AE-SEED-017", refused.stderr)
                self.assertFalse(absent.exists())
            for flags, message in ((["--modules", "--bundle"], b"not allowed"),
                                   (["--bundle"], b"AE-SEED-016"), ([], b"AE-SEED-012")):
                result = subprocess.run([*forge_cli, str(fixture), *flags, "--output", str(absent)],
                                        capture_output=True, timeout=30, env=env)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)
                self.assertFalse(absent.exists())
            other_profile = HERE.parents[1] / "examples" / "seed-bundle-whole.aeb"
            refused = subprocess.run([*forge_cli, str(other_profile), "--modules", "--output", str(absent)],
                                     capture_output=True, timeout=30, env=env)
            self.assertNotEqual(refused.returncode, 0)
            self.assertIn(b"AE-SEED-017", refused.stderr)
            self.assertFalse(absent.exists())

    def test_stdlib_integer_consumers_run_with_independent_modules(self):
        # Use the actual Aether library and test units, not a copied AEM fixture.
        root = HERE.parents[1] / "stdlib"
        for entry in ("import_decimal_test.ae", "import_integer_test.ae"):
            with self.subTest(entry=entry):
                units = [(name, role, (root / name).read_bytes().decode("utf-8"))
                         for name, role in ((entry, "main"), ("text.ae", "lib"))]
                catalog = f"aether.seed-modules/v1\nentry {entry}\npackages 0\nunits 2\n"
                catalog += "".join(f"unit {name} {role} {len(source)}\n"
                                   for name, role, source in units)
                catalog += "source\n" + "".join(source for _, _, source in units)
                artifact = forge(SEED.read_bytes(), catalog.encode("utf-8"), modules=True)
                self.assertEqual(run_primitive(artifact), (0, b""))

    def test_atlas_audit_runs_on_independent_cross_package_path(self):
        # Exact shipped source; the audit verifies accepted and corrupt journal
        # cases through the real policy and protocol libraries.
        root = HERE.parents[1] / "showcases" / "aether-atlas"
        planned = (
            ("main.ae", "main", "audit/main.ae"),
            ("policy::policy.ae", "lib", "policy/policy.ae"),
            ("protocol::fingerprint.ae", "lib", "protocol/fingerprint.ae"),
            ("protocol::journal.ae", "lib", "protocol/journal.ae"),
        )
        units = [(key, role, (root / path).read_bytes().decode("utf-8"))
                 for key, role, path in planned]
        catalog = ("aether.seed-modules/v1\nentry main.ae\npackages 3\n"
                   "package audit\npackage policy\npackage protocol\nunits 4\n")
        catalog += "".join(f"unit {key} {role} {len(source)}\n"
                           for key, role, source in units)
        catalog += "source\n" + "".join(source for _, _, source in units)
        artifact = forge(SEED.read_bytes(), catalog.encode("utf-8"), modules=True)
        self.assertEqual(run_primitive(artifact), (0, b""))
        reference = os.environ.get("AETHER_STAGE0_REFERENCE")
        if reference:
            with tempfile.TemporaryDirectory() as temp:
                product = Path(temp) / "atlas-audit.aeth"
                result = subprocess.run(
                    [reference, "workspace", "build", str(root / "aether.workspace.json"),
                     "--package", "audit", "--output", str(product)],
                    capture_output=True, timeout=45)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(product.read_bytes(), artifact)

                source_line = subprocess.run(
                    [reference, "workspace", "source-line",
                     str(root / "aether.workspace.json"), "--package", "audit",
                     "--unit", "protocol::journal.ae", "--line", "4"],
                    capture_output=True, timeout=45)
                self.assertEqual(source_line.returncode, 0, source_line.stderr)
                report = json.loads(source_line.stdout)
                self.assertEqual(report["artifactSha256"], sha256(artifact).hexdigest())
                self.assertEqual(report["catalogSha256"],
                                 sha256(catalog.encode("utf-8")).hexdigest())
                authored = (root / "protocol" / "journal.ae").read_bytes()
                self.assertEqual(report["unitSha256"], sha256(authored).hexdigest())
                self.assertEqual(authored[report["startByte"]:report["endByte"]],
                                 authored.splitlines()[3])
                self.assertEqual(report["source"].encode("utf-8"),
                                 authored.splitlines()[3])

    def test_gate_drill_durable_tape_replays_across_processes(self):
        import os
        import subprocess
        import sys
        from runpy import run_path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from tape_file import read_tape, write_tape

        path = HERE.parents[1] / "showcases/gate_drill/play.py"
        console = run_path(str(path))
        tag, limit = console["SAVE_TAG"], console["MOVE_LIMIT"]
        with TemporaryDirectory() as temp:
            artifact = Path(temp) / "console.aeth"
            artifact.write_bytes(console["build"]())
            save = Path(temp) / "chosen checkpoint.bin"
            args = [sys.executable, "-B", str(path), "--artifact", str(artifact),
                    "--save-file", str(save)]

            rustless = {**os.environ, "PATH": ""}

            def session(commands):
                run = subprocess.run(args, input=commands, text=True,
                                     capture_output=True, timeout=15, check=True, env=rustless)
                self.assertEqual(run.stderr, "")
                return run.stdout

            transcript = session("n\ne\nsave\nq\n")
            self.assertIn("Saved to file.", transcript)
            self.assertEqual(read_tape(save, tag=tag, limit=limit), b"ne")
            original = save.read_bytes()
            wire_payload = b"AETHER GATE-DRILL TAPE v1\nne"
            self.assertEqual(original, wire_payload + sha256(wire_payload).digest())
            with patch("tape_file.os.replace", side_effect=OSError("simulated failure")):
                with self.assertRaisesRegex(OSError, "simulated failure"):
                    write_tape(save, b"s", tag=tag, limit=limit)
            self.assertEqual(save.read_bytes(), original)
            self.assertEqual(sorted(p.name for p in Path(temp).iterdir()),
                             sorted([artifact.name, save.name]))

            transcript = session("restore\ne\ns\ns\nq\n")
            self.assertIn("Playing | tick 2 | (2,1)", transcript)
            self.assertIn("Win | tick 5 | (3,3)", transcript)
            self.assertEqual(save.read_bytes(), original)
            args.append("--bind-save-to-artifact")
            transcript = session("restore\nn\ne\nsave\nq\n")
            self.assertIn("Restore refused:", transcript)
            self.assertIn("Saved to file.", transcript)
            bound = b"AETHER GATE-DRILL TAPE v2\n" + sha256(artifact.read_bytes()).digest() + b"ne"
            self.assertEqual(save.read_bytes(), bound + sha256(bound).digest())
            self.assertIn("Win | tick 5 | (3,3)", session("restore\ne\ns\ns\nq\n"))
            self.assertEqual(save.read_bytes(), bound + sha256(bound).digest())
            args.pop()

            for case in ("missing", "oversized", "truncated", "corrupt", "wrong version",
                         "invalid direction", "post-win suffix"):
                with self.subTest(case=case):
                    if case == "missing":
                        save.unlink()
                    elif case == "oversized":
                        save.write_bytes(original + b"\x00" * limit)
                    elif case == "truncated":
                        save.write_bytes(original[:len(tag) + 10])
                    elif case == "corrupt":
                        save.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
                    elif case == "wrong version":
                        write_tape(save, b"ne", tag=tag.replace(b"v1", b"v2"), limit=limit)
                    else:
                        wrong_tape = b"x" if case == "invalid direction" else b"eessn"
                        write_tape(save, wrong_tape, tag=tag, limit=limit)
                    transcript = session("n\nrestore\nsave\ne\nq\n")
                    self.assertIn("Restore refused:", transcript)
                    self.assertNotIn("Restored.", transcript)
                    self.assertIn("Playing | tick 2 | (2,1)", transcript)
                    self.assertEqual(read_tape(save, tag=tag, limit=limit), b"n")

    def test_gate_drill_undo_replays_prefix_and_preserves_saves(self):
        from io import StringIO
        from runpy import run_path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from tape_file import read_tape

        path = HERE.parents[1] / "showcases/gate_drill/play.py"
        console = run_path(str(path))
        artifact = console["build"]()
        play = console["play"]
        memory = StringIO()
        play(artifact, StringIO("n\nsave\nundo\nrestore\nq\n"), memory)
        self.assertEqual(memory.getvalue().count("Playing | tick 1 | (1,1) | wall bump"), 2)
        self.assertIn("Restored.", memory.getvalue())
        with TemporaryDirectory() as directory:
            save = Path(directory) / "transcript.save"

            def session(commands, bind_artifact=False):
                transcript = StringIO()
                play(artifact, StringIO(commands), transcript, save_file=save,
                     bind_artifact=bind_artifact)
                return transcript.getvalue()

            output = session("undo\nn\nundo\nundo\ne\ne\ns\ns\nsave\nn\nundo\nq\n")
            self.assertEqual(output.count("Nothing to undo."), 2)
            self.assertEqual(output.count("Undid one command."), 2)
            self.assertIn("Playing | tick 1 | (1,1) | wall bump", output)
            self.assertIn("Win | tick 4 | (3,3)", output)
            self.assertIn("No move applied.", output)
            self.assertIn("Undid one command.\n#####", output)
            self.assertTrue(output.rstrip().endswith(">"))
            self.assertIn("Playing | tick 3 | (3,2)", output)
            self.assertEqual(read_tape(save, tag=console["SAVE_TAG"], limit=128), b"eess")
            original = save.read_bytes()

            output = session("restore\nundo\nw\nundo\nrestore\nq\n")
            self.assertEqual(output.count("Restored."), 2)
            self.assertEqual(output.count("Win | tick 4 | (3,3)"), 2)
            self.assertIn("Loss | tick 4 | (2,2)", output)
            self.assertEqual(output.count("Playing | tick 3 | (3,2)"), 2)
            self.assertEqual(save.read_bytes(), original)

            output = session("e\ns\nsave\nundo\nq\n", bind_artifact=True)
            tag = console["save_tag"](artifact, bind_artifact=True)
            self.assertIn("Loss | tick 2 | (2,2)", output)
            self.assertIn("Playing | tick 1 | (2,1)", output)
            self.assertEqual(read_tape(save, tag=tag, limit=128), b"es")
            bound = save.read_bytes()
            output = session("restore\nundo\nundo\nq\n", bind_artifact=True)
            self.assertIn("Playing | tick 0 | (1,1)", output)
            self.assertEqual(save.read_bytes(), bound)

            real = console["read_view"]
            reads = []

            def stale_prefix(forged, tape):
                reads.append(tape)
                if reads == [b"", b"e", b""]:
                    return real(forged, b"e")
                return real(forged, tape)

            with patch.dict(play.__globals__, {"read_view": stale_prefix}):
                output = session("e\nundo\ns\nq\n")
            self.assertIn("Undo refused: replayed tick does not match the undo prefix", output)
            self.assertIn("Loss | tick 2 | (2,2)", output)
            self.assertEqual(reads, [b"", b"e", b"", b"es"])
            self.assertEqual(save.read_bytes(), bound)

    def test_gate_drill_redo_preserves_order_and_drops_history_on_branch(self):
        from io import StringIO
        from runpy import run_path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from tape_file import read_tape

        console = run_path(str(HERE.parents[1] / "showcases/gate_drill/play.py"))
        artifact = console["build"]()
        play = console["play"]

        def session(commands, **options):
            output = StringIO()
            play(artifact, StringIO(commands), output, **options)
            return output.getvalue()

        with TemporaryDirectory() as td:
            path = Path(td) / "redo.save"
            options = {"save_file": path, "bind_artifact": True}
            output = session("redo\ne\ne\ns\ns\nsave\nundo\nundo\nredo\nredo\nredo\nq\n",
                             **options)
            self.assertEqual(output.count("Nothing to redo."), 2)
            self.assertEqual(output.count("Redid one command."), 2)
            self.assertEqual(output.count("Win | tick 4 | (3,3)"), 2)
            self.assertIn("Playing | tick 3 | (3,2)", output)
            tag = console["save_tag"](artifact, bind_artifact=True)
            self.assertEqual(read_tape(path, tag=tag, limit=128), b"eess")
            saved = path.read_bytes()
            output = session("restore\nundo\nw\nredo\nundo\nreset\nredo\n"
                             "restore\nundo\nrestore\nredo\nq\n", **options)
            self.assertIn("Loss | tick 4 | (2,2)", output)
            self.assertEqual(output.count("Nothing to redo."), 3)
            self.assertEqual(path.read_bytes(), saved)

        output = session("n\nundo\nrestore\nsave\nredo\nq\n")
        self.assertIn("No checkpoint.", output)
        self.assertIn("Redid one command.", output)
        self.assertEqual(output.count("Playing | tick 1 | (1,1) | wall bump"), 2)

        real = console["read_view"]
        attempts = []

        def stale_redo(forged, tape):
            attempts.append(tape)
            if attempts == [b"", b"e", b"", b"e"]:
                return real(forged, b"")
            return real(forged, tape)

        with patch.dict(play.__globals__, {"read_view": stale_redo}):
            output = session("e\nundo\nredo\nredo\ns\nq\n")
        self.assertIn("Redo refused: replayed tick does not match the redo prefix", output)
        self.assertEqual(output.count("Redid one command."), 1)
        self.assertIn("Loss | tick 2 | (2,2)", output)
        self.assertEqual(attempts, [b"", b"e", b"", b"e", b"e", b"es"])

    def test_gate_drill_batch_history_applies_only_a_valid_complete_replay(self):
        from io import StringIO
        from runpy import run_path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch

        console = run_path(str(HERE.parents[1] / "showcases/gate_drill/play.py"))
        artifact = console["build"]()
        play, real = console["play"], console["read_view"]
        reads = []

        def once_per_batch(forged, tape):
            reads.append(tape)
            if tape == b"n" and reads.count(b"n") == 2:
                return real(forged, b"")
            if tape == b"neess" and reads.count(b"neess") == 2:
                return real(forged, b"nee")
            return real(forged, tape)

        with TemporaryDirectory() as td:
            save = Path(td) / "batch.save"
            def session(commands):
                output = StringIO()
                play(artifact, StringIO(commands), output, save_file=save,
                     bind_artifact=True)
                return output.getvalue()

            self.assertIn("Win | tick 5", session("n\ne\ne\ns\ns\nsave\nq\n"))
            saved = save.read_bytes()
            with patch.dict(play.__globals__, {"read_view": once_per_batch}):
                out = session("n\ne\ne\ns\ns\nundo 0\nundo +2\nundo 129\n"
                              "undo 128\nundo 4\nundo 4\nredo 5\nredo 4\n"
                              "redo 2\nredo 2\nundo 3\nredo 1\nq\n")
            self.assertEqual(out.count("Usage: undo"), 3)
            self.assertIn("Undo refused: only 5 available.", out)
            self.assertIn("Redo refused: only 4 available.", out)
            self.assertIn("Undo refused: replayed tick does not match the undo prefix", out)
            self.assertIn("Redo refused: replayed tick does not match the redo prefix", out)
            self.assertEqual(out.count("Win | tick 5"), 2)
            self.assertEqual(out.count("Redid 2 commands."), 2)
            self.assertIn("Playing | tick 1 | (1,1) | wall bump", out)
            self.assertIn("Playing | tick 3 | (3,1)", out)
            self.assertEqual(reads, [b"", b"n", b"ne", b"nee", b"nees", b"neess",
                                     b"n", b"n", b"neess", b"nee", b"neess",
                                     b"ne", b"nee"])
            self.assertEqual(save.read_bytes(), saved)

    def test_gate_drill_route_is_atomic_and_preserves_checkpoint(self):
        from io import StringIO
        from runpy import run_path
        from tempfile import TemporaryDirectory

        console = run_path(str(HERE.parents[1] / "showcases/gate_drill/play.py"))
        artifact = console["build"]()
        play = console["play"]

        def session(commands, **options):
            out = StringIO()
            play(artifact, StringIO(commands), out, **options)
            return out.getvalue()

        with TemporaryDirectory() as td:
            save = Path(td) / "route.save"
            options = {"save_file": save, "bind_artifact": True}
            self.assertIn("Saved to file.", session("e\nsave\nq\n", **options))
            before = save.read_bytes()
            out = session("restore\nundo\nroute esw\nroute e x\nredo\n"
                          "route ESS\nroute n\nundo 3\nredo 3\nrestore\nq\n", **options)
            self.assertEqual(out.count("Route refused: replay did not consume every route command"), 2)
            self.assertIn("Usage: route DIRECTIONS", out)
            self.assertIn("Redid one command.", out)  # Refusals did not discard redo.
            self.assertIn("Applied route (3 commands).", out)
            self.assertEqual(out.count("Win | tick 4 | (3,3)"), 2)
            self.assertEqual(out.count("Restored."), 2)
            self.assertEqual(save.read_bytes(), before)

        out = session("n\nundo\nroute s\nredo\nq\n")
        self.assertIn("Applied route (1 command).", out)
        self.assertIn("Nothing to redo.", out)
        self.assertIn("Playing | tick 1 | (1,2)", out)

        out = session(f"route {'n'*56}\nroute {'n'*56}\nroute {'n'*17}\nroute {'n'*16}\nq\n")
        self.assertEqual(out.count("Applied route (56 commands)."), 2)
        self.assertIn("Route refused: only 16 tape slots available.", out)
        self.assertIn("Applied route (16 commands).", out)
        self.assertIn("Playing | tick 128 | (1,1) | wall bump", out)

    def test_gate_drill_preview_shows_candidate_without_changing_live_replay(self):
        from io import StringIO
        from runpy import run_path
        from tempfile import TemporaryDirectory

        console = run_path(str(HERE.parents[1] / "showcases/gate_drill/play.py"))
        artifact = console["build"]()

        def session(commands, save):
            output = StringIO()
            console["play"](artifact, StringIO(commands), output, save_file=save, bind_artifact=True)
            return output.getvalue()

        with TemporaryDirectory() as td:
            save = Path(td) / "preview.save"
            self.assertIn("Saved to file.", session("e\nsave\nq\n", save))
            saved = save.read_bytes()
            out = session("restore\nundo\npreview EESS\npreview eessw\npreview e w\n"
                          "redo\npreview s\nundo\nrestore\nq\n", save)
            self.assertEqual(out.count("Preview only; no commands applied."), 2)
            self.assertIn("Win | tick 4 | (3,3)", out)
            self.assertIn("Loss | tick 2 | (2,2)", out)
            self.assertIn("Preview refused: replay did not consume every route command", out)
            self.assertIn("Usage: preview DIRECTIONS", out)
            self.assertIn("Redid one command.", out)
            self.assertEqual(out.count("Playing | tick 1 | (2,1)"), 3)
            self.assertEqual(out.count("Playing | tick 0 | (1,1)"), 3)
            self.assertEqual(save.read_bytes(), saved)

            out = session(f"preview {'n' * 56}\nn\n"
                          f"route {'n' * 56}\nroute {'n' * 56}\npreview {'n' * 16}\n"
                          "s\nq\n", save)
            self.assertIn("Playing | tick 56 | (1,1) | wall bump", out)
            self.assertIn("Playing | tick 1 | (1,1) | wall bump", out)
            self.assertIn("Preview refused: only 15 tape slots available.", out)
            self.assertIn("Playing | tick 114 | (1,2)", out)
            self.assertEqual(save.read_bytes(), saved)

    def test_gate_drill_console_reuses_granted_text_runner(self):
        from io import StringIO
        from runpy import run_path

        root = HERE.parents[1]
        console = run_path(str(root / "showcases/gate_drill/play.py"))
        artifact = console["build"]()
        view = console["state"]
        self.assertEqual(view(artifact, b""), (1, 1, 0, 0, 0))
        self.assertEqual(view(artifact, b"eessn"), (3, 3, 4, 1, 0))
        self.assertEqual(view(artifact, b"es"), (2, 2, 2, 2, 0))
        self.assertEqual(view(artifact, b"n"), (1, 1, 1, 0, 1))
        rendered = console["read_view"]
        self.assertEqual(rendered(artifact, b""), ((1, 1, 0, 0, 0), b"######@..##.P.##..G######"))
        self.assertEqual(rendered(artifact, b"eess"), ((3, 3, 4, 1, 0), b"######...##.P.##..@######"))
        with self.assertRaisesRegex(ProfileError, "record table is outside"):
            run_text_input(artifact, object_name="commands", data=b"eess")
        self.assertEqual(run_text_input(artifact, object_name="commands", data=b"eess", record_values=True),
                         (0, b"3 3 4 1 0\n"))
        # Move only the pit tile in the disposable content module. The rules stay byte-identical.
        # The unchanged consumer must render it and replay the new outcome.
        project = root / "gate-drill-console.project.json"
        manifest = json.loads(project.read_bytes())
        units = [(row["path"], row["role"],
                  (root / row["path"]).read_text(encoding="utf-8")) for row in manifest["units"]]
        entry, = (name for name, role, _ in units if role == "main")
        altered = [(name, role, source.replace("######...##.P.##..G######",
                                                "######...##P..##..G######")
                    if name == "showcases/gate_drill/content_v1.ae" else source)
                   for name, role, source in units]
        catalog = f"aether.seed-modules/v1\nentry {entry}\npackages 0\nunits {len(altered)}\n"
        catalog += "".join(f"unit {name} {role} {len(source)}\n" for name, role, source in altered)
        catalog += "source\n" + "".join(source for _, _, source in altered)
        alternate = forge(SEED.read_bytes(), catalog.encode("utf-8"), modules=True,
                          text_input_output=True, record_values_output=True)
        self.assertEqual(rendered(alternate, b"")[1], b"######@..##P..##..G######")
        self.assertEqual(view(artifact, b"s"), (1, 2, 1, 0, 0))
        self.assertEqual(view(alternate, b"s"), (1, 2, 1, 2, 0))
        self.assertEqual(view(alternate, b"es"), (2, 2, 2, 0, 0))
        with tempfile.TemporaryDirectory() as directory:
            save = Path(directory) / "bound.save"
            console["play"](artifact, StringIO("e\nsave\nq\n"), StringIO(),
                            save_file=save, bind_artifact=True)
            original = save.read_bytes()
            transcript = StringIO()
            console["play"](alternate, StringIO("n\nrestore\ne\nq\n"), transcript,
                            save_file=save, bind_artifact=True)
            self.assertIn("Restore refused:", transcript.getvalue())
            self.assertNotIn("Restored.", transcript.getvalue())
            self.assertIn("Playing | tick 2 | (2,1)", transcript.getvalue())
            self.assertEqual(save.read_bytes(), original)
        from unittest.mock import patch
        for raw in (b"1 1 0 0 0\nFRAME2 ######@..##.P.##..G######\n",
                    b"1 1 0 0 0\nFRAME1 ######...##.@.##..G######\n",
                    b"1 1 0 0 0\nFRAME1 ######@..##.@.##..G######\n"):
            with patch.dict(rendered.__globals__, {"run": lambda *_, **__: (0, raw)}):
                with self.assertRaisesRegex(ProfileError, "returned invalid display|inconsistent player"):
                    rendered(artifact, b"")
        for invalid in (b"xx", b"n" * 129):
            with self.assertRaisesRegex(ProfileError, "refused the command tape"):
                view(artifact, invalid)
        with self.assertRaisesRegex(ProfileError, "read refused"):
            run_text_input(artifact, object_name="other", data=b"n", record_values=True)
        output = StringIO()
        console["play"](artifact, StringIO("n\nsave\ne\nrestore\ne\ne\ns\ns\nw\nreset\ne\ns\nq\n"), output)
        transcript = output.getvalue()
        self.assertIn("Playing | tick 1 | (1,1) | wall bump", transcript)
        self.assertIn("Restored.", transcript)
        self.assertIn("Win | tick 5 | (3,3)", transcript)
        self.assertIn("No move applied.", transcript)
        self.assertIn("Loss | tick 2 | (2,2)", transcript)
        self.assertNotIn("tick 6", transcript)
        if reference := os.environ.get("AETHER_STAGE0_REFERENCE"):
            with tempfile.TemporaryDirectory() as directory:
                out = Path(directory) / "console.aeth"
                subprocess.run([str(Path(reference).resolve(strict=True)), "project", "build",
                                str(root / "gate-drill-console.project.json"), "--output", str(out)],
                               check=True, capture_output=True, timeout=45)
                self.assertEqual(out.read_bytes(), artifact)

    def test_rename_audit_refuses_inconsistent_pinned_bundle(self):
        from copy import deepcopy
        from audit_rename_candidate import audit, digest

        source = "world app\nweave main [] -> Whole:\n  yield 3\n"
        manifest = {"schema": "aether.project/v1", "name": "audit", "version": "0.1.0",
                    "units": [{"path": "main.ae", "role": "main"}]}
        manifest_text = json.dumps(manifest)
        wire = (f"aether.seed-modules/v1\nentry main.ae\npackages 0\nunits 1\n"
                f"unit main.ae main {len(source)}\nsource\n{source}")
        seed = SEED.read_bytes()
        artifact = forge(seed, wire.encode(), modules=True)
        pinned_plan = "1" * 64
        bundle = {"schema": "aether.project-weave-rename-candidate/v1", "plan_sha256": pinned_plan,
                  "original_project_sha256": "2" * 64, "candidate_aeth_sha256": digest(artifact),
                  "manifest": manifest_text, "manifest_sha256": digest(manifest_text.encode()),
                  "files": [{"unit": "main.ae", "source": source, "sha256": digest(source.encode())}]}
        raw = json.dumps(bundle).encode()
        self.assertEqual(audit(raw, expected_bundle=digest(raw), expected_plan=pinned_plan, seed=seed)[1], artifact)
        with self.assertRaisesRegex(ValueError, "frozen bundle"):
            audit(raw + b" ", expected_bundle=digest(raw), expected_plan=pinned_plan, seed=seed)
        with self.assertRaisesRegex(ValueError, "reviewed plan"):
            audit(raw, expected_bundle=digest(raw), expected_plan="3" * 64, seed=seed)
        for key, change in (("manifest digest", lambda b: b.update(manifest_sha256="0" * 64)),
                            ("unit digest", lambda b: b["files"][0].update(source=source + "\n")),
                            ("unit identity", lambda b: b["files"][0].update(unit="../main.ae")),
                            ("artifact digest", lambda b: b.update(candidate_aeth_sha256="0" * 64))):
            with self.subTest(mismatch=key):
                candidate = deepcopy(bundle)
                change(candidate)
                modified = json.dumps(candidate).encode()
                with self.assertRaisesRegex(ValueError, key):
                    audit(modified, expected_bundle=digest(modified), expected_plan=pinned_plan, seed=seed)

    @unittest.skipUnless(os.environ.get("AETHER_STAGE0_REFERENCE"), "requires the product comparator")
    def test_rename_audit_product_locked_project_and_gate_drill(self):
        from audit_rename_candidate import audit, digest

        root = HERE.parents[1]
        cli = str(Path(os.environ["AETHER_STAGE0_REFERENCE"]).resolve(strict=True))
        projects = (
            ("examples/project-modules/aether.project.json", "lib/math.ae", "double", "twice", (42, b"")),
            ("gate-drill.project.json", "showcases/gate_drill/rules.ae", "replay", "simulate",
             (0, b"Gate Drill: win, loss, bump, terminal hold, checkpoint replay\n")),
        )
        with tempfile.TemporaryDirectory() as directory:
            for task, (name, unit, before, after, expected) in enumerate(projects):
                with self.subTest(project=name):
                    manifest = root / name
                    original = manifest.read_bytes()
                    source_root = manifest.parent
                    units = [source_root / u["path"] for u in json.loads(original)["units"]]
                    previous = [(p, p.read_bytes()) for p in units]
                    args = [str(manifest), unit, before, after]
                    plan = subprocess.run([cli, "project", "rename-plan", *args],
                                          check=True, capture_output=True, timeout=60)
                    plan_pin = json.loads(plan.stdout)["plan_sha256"]
                    bundle = Path(directory) / f"candidate-{task}.json"
                    subprocess.run([cli, "project", "rename-candidate", *args,
                                    "--expect-plan-sha256", plan_pin, "--output-new", str(bundle)],
                                   check=True, capture_output=True, timeout=60)
                    raw = bundle.read_bytes()
                    report, product = audit(raw, expected_bundle=digest(raw), expected_plan=plan_pin,
                                            seed=SEED.read_bytes())
                    self.assertEqual(report["units_verified"], len(units))
                    self.assertEqual(run_primitive(product), expected)
                    self.assertEqual(manifest.read_bytes(), original)
                    for path, content in previous:
                        self.assertEqual(path.read_bytes(), content)
                    if task == 0:
                        call = [sys.executable, "-B", str(HERE / "audit_rename_candidate.py"), str(bundle),
                                "--expect-plan-sha256", plan_pin, "--expect-bundle-sha256"]
                        ok = subprocess.run([*call, digest(raw)], capture_output=True, check=True, timeout=30)
                        self.assertEqual(json.loads(ok.stdout), report)
                        stale = subprocess.run([*call, "0" * 64], capture_output=True, timeout=30)
                        self.assertEqual((stale.returncode, stale.stdout), (1, b""))
                        self.assertIn(b"frozen bundle", stale.stderr)
                        self.assertEqual(bundle.read_bytes(), raw)
                        modified = json.loads(raw)
                        locked = json.loads(modified["manifest"])
                        locked["lock"]["units"][0]["sha256"] = "0" * 64
                        modified["manifest"] = json.dumps(locked)
                        modified["manifest_sha256"] = digest(modified["manifest"].encode())
                        wrong = json.dumps(modified).encode()
                        with self.assertRaisesRegex(ValueError, "lock unit"):
                            audit(wrong, expected_bundle=digest(wrong), expected_plan=plan_pin, seed=SEED.read_bytes())

    def test_rename_audit_rebuilds_manifest_test_entries_and_refuses_bad_pins(self):
        from audit_rename_candidate import audit, digest

        units = [
            ("entry.ae", "main", "world entry\n\nweave main [] -> Whole:\n  yield 0\n"),
            ("exports.ae", "lib", "world utility\n\nexport weave inspect_value [] -> Whole:\n  yield 9\n"),
            ("test.ae", "test", "world test_unit\n\nimport unit \"exports.ae\" as util\n\n"
             "weave main [] -> Whole:\n  yield call util.inspect_value\n"),
        ]
        seed = SEED.read_bytes()
        catalog = "packages 0\nunits 3\n"
        catalog += "".join(f"unit {path} {role} {len(source)}\n" for path, role, source in units)
        catalog += "source\n" + "".join(source for _, _, source in units)

        def artifact(entry):
            wire = f"aether.seed-modules/v1\nentry {entry}\n" + catalog
            return forge(seed, wire.encode(), modules=True)

        main, test = artifact("entry.ae"), artifact("test.ae")
        self.assertEqual(run_primitive(main), (0, b""))
        self.assertEqual(run_primitive(test), (9, b""))
        manifest = json.dumps({
            "schema": "aether.project/v1", "name": "test_rename", "version": "0.1.0",
            "units": [{"path": path, "role": role} for path, role, _ in units],
        })
        plan = "3" * 64
        bundle = {
            "schema": "aether.project-weave-rename-candidate/v1",
            "plan_sha256": plan, "original_project_sha256": digest(manifest.encode()),
            "candidate_aeth_sha256": digest(main),
            "manifest": manifest, "manifest_sha256": digest(manifest.encode()),
            "files": [{"unit": path, "sha256": digest(source.encode()), "source": source}
                      for path, _, source in units],
            "test_entries": [{"unit": "test.ae", "candidate_aeth_sha256": digest(test)}],
        }

        def report(doc):
            raw = json.dumps(doc).encode()
            return audit(raw, expected_bundle=digest(raw), expected_plan=plan, seed=seed)[0]

        self.assertEqual(report(bundle)["test_entries"], bundle["test_entries"])
        if os.environ.get("AETHER_STAGE0_REFERENCE"):
            cli = str(Path(os.environ["AETHER_STAGE0_REFERENCE"]).resolve(strict=True))
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory)
                (path / "aether.project.json").write_bytes(manifest.encode())
                for unit, _, source in units:
                    (path / unit).write_bytes(source.replace("inspect_value", "check_legacy").encode())
                args = ["aether.project.json", "exports.ae", "check_legacy", "inspect_value"]
                preview = subprocess.run([cli, "project", "rename-plan", *args], cwd=path,
                                         check=True, capture_output=True, timeout=60)
                pin = json.loads(preview.stdout)["plan_sha256"]
                subprocess.run([cli, "project", "rename-candidate", *args,
                                "--expect-plan-sha256", pin, "--output-new", "candidate.json"],
                               cwd=path, check=True, capture_output=True, timeout=60)
                raw = (path / "candidate.json").read_bytes()
                product, product_main = audit(raw, expected_bundle=digest(raw), expected_plan=pin, seed=seed)
                self.assertEqual(product_main, main)
                self.assertEqual(product["test_entries"], bundle["test_entries"])
        without_tests = {key: val for key, val in bundle.items() if key != "test_entries"}
        with self.assertRaisesRegex(ValueError, "missing or extra test entry digests"):
            report(without_tests)
        for row, error in [
            ({"unit": "entry.ae", "candidate_aeth_sha256": digest(test)}, "entry identity"),
            ({"unit": "test.ae", "candidate_aeth_sha256": digest(main)}, "independent test artifact"),
        ]:
            with self.assertRaisesRegex(ValueError, error):
                report({**bundle, "test_entries": [row]})

    def test_record_rename_audit_opt_in_and_default_refusal(self):
        from audit_rename_candidate import audit, digest

        lib = (
            "world cards\n\n"
            "export record badge [score: Whole]\n\n"
            "export weave build_badge [n: Whole] -> badge:\n"
            "  yield make badge n\n"
        )
        entry = (
            "world app\n\n"
            "import unit \"lib/cards.ae\" as cards\n\n"
            "weave main [] -> Whole:\n"
            "  bind b <- call cards.build_badge 42\n"
            "  yield field borrow b score\n"
        )
        manifest = {
            "schema": "aether.project/v1",
            "name": "record_audit",
            "version": "0.1.0",
            "units": [{"path": "src/main.ae", "role": "main"}, {"path": "lib/cards.ae", "role": "lib"}],
        }
        manifest_text = json.dumps(manifest)
        wire = (
            f"aether.seed-modules/v1\nentry src/main.ae\npackages 0\nunits 2\n"
            f"unit lib/cards.ae lib {len(lib)}\nunit src/main.ae main {len(entry)}\n"
            f"source\n{lib}{entry}"
        )
        seed = SEED.read_bytes()
        artifact = forge(seed, wire.encode(), modules=True, record_values_output=True)
        pinned_plan = "a" * 64
        bundle = {
            "schema": "aether.project-record-rename-candidate/v1",
            "plan_sha256": pinned_plan,
            "original_project_sha256": "b" * 64,
            "candidate_aeth_sha256": digest(artifact),
            "manifest": manifest_text,
            "manifest_sha256": digest(manifest_text.encode()),
            "files": [
                {"unit": "lib/cards.ae", "source": lib, "sha256": digest(lib.encode())},
                {"unit": "src/main.ae", "source": entry, "sha256": digest(entry.encode())},
            ],
        }
        raw = json.dumps(bundle).encode()
        with self.assertRaisesRegex(ProfileError, "record table"):
            audit(raw, expected_bundle=digest(raw), expected_plan=pinned_plan, seed=seed)
        report, product = audit(
            raw, expected_bundle=digest(raw), expected_plan=pinned_plan, seed=seed,
            record_values_output=True,
        )
        self.assertEqual(product, artifact)
        self.assertEqual(report["units_verified"], 2)
        weaves, names, _ = verified_program(product, record_values=True)
        self.assertEqual(execute(weaves, names["main"], ()), (42, b""))

    @unittest.skipUnless(os.environ.get("AETHER_STAGE0_REFERENCE"), "requires the product comparator")
    def test_record_rename_audit_and_execution_on_gate_drill_console(self):
        from audit_rename_candidate import audit, digest

        root = HERE.parents[1]
        cli = str(Path(os.environ["AETHER_STAGE0_REFERENCE"]).resolve(strict=True))
        manifest = root / "gate-drill-console.project.json"
        original_manifest = manifest.read_bytes()
        units = [root / u["path"] for u in json.loads(original_manifest)["units"]]
        previous = [(p, p.read_bytes()) for p in units]
        args = [str(manifest), "showcases/gate_drill/view.ae", "drill_view", "hud_view"]
        with tempfile.TemporaryDirectory() as directory:
            plan = subprocess.run([cli, "project", "rename-record-plan", *args],
                                  check=True, capture_output=True, timeout=60)
            plan_doc = json.loads(plan.stdout)
            self.assertEqual(plan_doc["schema"], "aether.project-record-rename-plan/v1")
            plan_pin = plan_doc["plan_sha256"]
            bundle = Path(directory) / "record-candidate.json"
            subprocess.run([cli, "project", "rename-record-candidate", *args,
                            "--expect-plan-sha256", plan_pin, "--output-new", str(bundle)],
                           check=True, capture_output=True, timeout=60)
            raw = bundle.read_bytes()
            with self.assertRaisesRegex(ProfileError, "record table"):
                audit(raw, expected_bundle=digest(raw), expected_plan=plan_pin, seed=SEED.read_bytes())
            report, product = audit(
                raw, expected_bundle=digest(raw), expected_plan=plan_pin, seed=SEED.read_bytes(),
                text_input_output=True, record_values_output=True,
            )
            self.assertEqual(report["units_verified"], len(units))
            cli_audit = subprocess.run(
                [sys.executable, "-B", str(HERE / "audit_rename_candidate.py"), str(bundle),
                 "--expect-bundle-sha256", digest(raw), "--expect-plan-sha256", plan_pin,
                 "--text-input", "--record-values"],
                check=True, capture_output=True, timeout=60,
            )
            self.assertEqual(json.loads(cli_audit.stdout), report)
            self.assertEqual(
                run_text_input(product, object_name="commands", data=b"@eess", record_values=True),
                (0, b"3 3 4 1 0\nFRAME1 ######...##.P.##..@######\n"),
            )
        self.assertEqual(manifest.read_bytes(), original_manifest)
        for path, content in previous:
            self.assertEqual(path.read_bytes(), content)

    @unittest.skipUnless(os.environ.get("AETHER_STAGE0_REFERENCE"), "requires the product comparator")
    def test_project_transaction_validates_coordinated_non_rename(self):
        from audit_rename_candidate import audit, digest
        from shutil import copytree

        cli = str(Path(os.environ["AETHER_STAGE0_REFERENCE"]).resolve(strict=True))
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            project = root / "project"
            copytree(HERE.parents[1] / "examples/project-modules", project)
            manifest = project / "aether.project.json"
            request = root / "request.json"
            output = root / "candidate.json"
            originals = {k: (project / k).read_bytes() for k in ("lib/math.ae", "src/main.ae")}
            manifest_original = manifest.read_bytes()
            source = {k: v.decode() for k, v in originals.items()}
            replacements = {
                "lib/math.ae": source["lib/math.ae"].replace(
                    "double [n: Whole] -> Whole:\n  yield product n 2",
                    "double [n: Whole, delta: Whole] -> Whole:\n  bind base <- product n 2\n  yield sum base delta"),
                "src/main.ae": source["src/main.ae"].replace("call math.double 21", "call math.double 21 1"),
            }
            changes = [{"unit": k, "expected_unit_sha256": digest(originals[k]), "source": v}
                       for k, v in replacements.items()]

            def set_packet(rows, project_pin=digest(manifest_original), *, version=1):
                request.write_text(json.dumps({"schema": f"aether.project-transaction/v{version}",
                                               "expected_project_sha256": project_pin, "changes": rows}),
                                   encoding="utf-8")

            def invoke(action, *more, check=False):
                return subprocess.run([cli, "project", action, str(manifest), str(request), *more],
                                      check=check, capture_output=True, timeout=60)

            for rows, message in (
                (changes[:1], b"transaction project does not build"),
                (changes[1:], b"transaction project does not build"),
                ([changes[0], changes[0]], b"duplicate transaction unit"),
                ([dict(changes[0], unit="other.ae")], b"outside the closed project"),
                ([dict(changes[0], expected_unit_sha256="0" * 64)], b"unit pin is stale"),
            ):
                with self.subTest(refusal=message):
                    set_packet(rows)
                    report = invoke("transaction-plan")
                    self.assertEqual((report.returncode, report.stdout), (1, b""))
                    self.assertIn(message, report.stderr)
                    self.assertFalse(output.exists())
            set_packet(changes, "0" * 64)
            self.assertIn(b"manifest pin is stale", invoke("transaction-plan").stderr)
            set_packet(changes)
            report = json.loads(invoke("transaction-plan", check=True).stdout)
            self.assertEqual(sum(row["changed"] for row in report["files"]), 2)
            self.assertNotEqual(report["baseline_aeth_sha256"], report["candidate_aeth_sha256"])
            pin = report["plan_sha256"]
            candidate_args = ("--expect-plan-sha256", pin, "--output-new", str(output))
            request.write_bytes(request.read_bytes() + b"\n")
            stale = invoke("transaction-candidate", *candidate_args)
            self.assertIn(b"stale transaction plan", stale.stderr)
            self.assertFalse(output.exists())
            set_packet(changes)
            invoke("transaction-candidate", *candidate_args, check=True)
            frozen = output.read_bytes()
            evidence, result = audit(frozen, expected_bundle=digest(frozen), expected_plan=pin, seed=SEED.read_bytes())
            self.assertEqual(evidence["candidate_aeth_sha256"], report["candidate_aeth_sha256"])
            self.assertEqual(run_primitive(result), (43, b""))
            self.assertNotEqual(invoke("transaction-candidate", *candidate_args).returncode, 0)
            self.assertEqual(output.read_bytes(), frozen)
            output = root / "span-candidate.json"

            def span(unit, before, after):
                start = originals[unit].index(before.encode())
                return {"start_byte": start, "end_byte": start + len(before.encode()),
                        "before": before, "after": after}

            lib, main = "lib/math.ae", "src/main.ae"
            tail = span(main, "call math.double 21", "call math.double 21 1")
            rows = [
                {"unit": lib, "expected_unit_sha256": digest(originals[lib]),
                 "edits": [span(lib, "double [n: Whole]", "double [n: Whole, delta: Whole]"),
                           span(lib, "yield product n 2", "bind base <- product n 2\n  yield sum base delta")]},
                {"unit": main, "expected_unit_sha256": digest(originals[main]), "edits": [tail]},
            ]
            for bad, message in (
                (dict(rows[1], edits=[tail, tail]), b"non-overlapping"),
                (dict(rows[1], edits=[dict(tail, before="stale")]), b"span text is stale"),
                (dict(rows[1], edits=[dict(tail, end_byte=2**30)]), b"not a valid UTF-8 byte range"),
                (dict(rows[0], edits=list(reversed(rows[0]["edits"]))), b"non-overlapping"),
                (dict(rows[1], source="world wrong"), b"v1 requires source and v2 requires edits"),
            ):
                with self.subTest(span_refusal=message):
                    set_packet([bad], version=2)
                    rejected = invoke("transaction-plan")
                    self.assertEqual((rejected.returncode, rejected.stdout), (1, b""))
                    self.assertIn(message, rejected.stderr)
            set_packet(rows, version=2)
            compact = json.loads(invoke("transaction-plan", check=True).stdout)
            self.assertEqual(compact["candidate_aeth_sha256"], report["candidate_aeth_sha256"])
            self.assertEqual(compact["files"], report["files"])
            self.assertNotEqual(compact["plan_sha256"], pin)
            compact_pin = compact["plan_sha256"]
            invoke("transaction-candidate", "--expect-plan-sha256", compact_pin, "--output-new",
                   str(output), check=True)
            compact_bytes = output.read_bytes()
            _, compact_result = audit(compact_bytes, expected_bundle=digest(compact_bytes),
                                      expected_plan=compact_pin, seed=SEED.read_bytes())
            self.assertEqual(compact_result, result)
            self.assertEqual(manifest.read_bytes(), manifest_original)
            self.assertEqual({k: (project / k).read_bytes() for k in originals}, originals)

    def test_gate_drill_rules_replay_on_independent_runtime(self):
        root = HERE.parents[1]
        project = root / "gate-drill.project.json"
        main = "showcases/gate_drill/main.ae"
        units = [(u["path"], u["role"], (root / u["path"]).read_text(encoding="utf-8"))
                 for u in json.loads(project.read_bytes())["units"]]
        catalog = f"aether.seed-modules/v1\nentry {main}\npackages 0\nunits {len(units)}\n"
        catalog += "".join(f"unit {name} {role} {len(unit)}\n" for name, role, unit in units)
        catalog += "source\n" + "".join(unit for _, _, unit in units)
        artifact = forge(SEED.read_bytes(), catalog.encode(), modules=True)
        witness = b"Gate Drill: win, loss, bump, terminal hold, checkpoint replay\n"
        self.assertEqual(run_primitive(artifact), (0, witness))
        self.assertEqual(run_primitive(artifact), (0, witness))
        if reference := os.environ.get("AETHER_STAGE0_REFERENCE"):
            cli = str(Path(reference).resolve(strict=True))
            with tempfile.TemporaryDirectory() as directory:
                product = Path(directory) / "gate-drill.aeth"
                subprocess.run([cli, "project", "build", str(project), "--output", str(product)],
                               check=True, capture_output=True, timeout=45)
                self.assertEqual(product.read_bytes(), artifact)
                actual = subprocess.run([cli, "run", str(product)], check=True,
                                        capture_output=True, timeout=30)
                lines = actual.stdout.splitlines()
                self.assertEqual(len(lines), 2)
                self.assertEqual(lines[0], witness.rstrip())
                self.assertRegex(lines[1], rb"^Aether [^ ]+ exited with 0$")


    def test_module_catalog_preserves_quoted_program_text(self):
        root = HERE.parents[1] / "examples" / "project-module-text"
        project = root / "aether.project.json"
        main = "src/main.ae"
        units = [(u["path"], u["role"], (root / u["path"]).read_text(encoding="utf-8"))
                 for u in json.loads(project.read_bytes())["units"]]
        def catalog(rows):
            header = f"aether.seed-modules/v1\nentry {main}\npackages 0\nunits {len(rows)}\n"
            header += "".join(f"unit {name} {role} {len(unit)}\n" for name, role, unit in rows)
            return (header + "source\n" + "".join(unit for _, _, unit in rows)).encode()

        seed = SEED.read_bytes()
        artifact = forge(seed, catalog(units), modules=True)
        witness = b'export weave main [ literal caf\xc3\xa9 " call tools.echo_raw 7 call tools.echo_more 9 \\ #'
        self.assertEqual(run_primitive(artifact), (42, witness))
        comment = "# call tools.not_an_export 7\n"
        commented = [(name, role, unit + comment if name == main else unit)
                     for name, role, unit in units]
        self.assertEqual(forge(seed, catalog(commented), modules=True), artifact)

        wrong = [(name, role, unit.replace("call tools.echo_more 21", "call tools.absent 21"))
                 for name, role, unit in units]
        with self.assertRaisesRegex(ProfileError, "AE-SEED-017"):
            forge(seed, catalog(wrong), modules=True, fuel=1_000_000)

        if reference := os.environ.get("AETHER_STAGE0_REFERENCE"):
            with tempfile.TemporaryDirectory() as directory:
                product = Path(directory) / "module-text.aeth"
                subprocess.run([reference, "project", "build", str(project), "--output", str(product)],
                               check=True, capture_output=True, timeout=45)
                self.assertEqual(product.read_bytes(), artifact)
                run = subprocess.run([reference, "run", str(product)], check=True,
                                     capture_output=True, timeout=30)
                self.assertTrue(run.stdout.startswith(witness))
                self.assertRegex(run.stdout[len(witness):], rb"^Aether [^ ]+ exited with 42\r?\n$")


    def test_event_stream_library_replays_on_independent_forge(self):
        root = HERE.parents[1] / "stdlib"
        main = "import_event_stream_test.ae"
        units = [(name, role, (root / name).read_text(encoding="utf-8"))
                 for name, role in ((main, "main"), ("event_stream.ae", "lib"))]
        catalog = f"aether.seed-modules/v1\nentry {main}\npackages 0\nunits 2\n"
        catalog += "".join(f"unit {name} {role} {len(unit)}\n" for name, role, unit in units)
        catalog += "source\n" + "".join(unit for _, _, unit in units)
        artifact = forge(SEED.read_bytes(), catalog.encode(), modules=True)
        self.assertEqual(run_primitive(artifact), (0, b""))
        self.assertEqual(run_primitive(artifact), (0, b""))
        if reference := os.environ.get("AETHER_STAGE0_REFERENCE"):
            with tempfile.TemporaryDirectory() as directory:
                work = Path(directory)
                for name, _, source in units:
                    (work / name).write_text(source, encoding="utf-8", newline="\n")
                project = work / "aether.project.json"
                project.write_text(json.dumps({
                    "schema": "aether.project/v1",
                    "name": "event_stream_replay",
                    "version": "0.1.0",
                    "units": [{"path": name, "role": role} for name, role, _ in units],
                }), encoding="utf-8")
                product = work / "replay.aeth"
                subprocess.run([str(Path(reference).resolve(strict=True)), "project", "build",
                                str(project), "--output", str(product)], check=True,
                               capture_output=True, timeout=45)
                self.assertEqual(artifact, product.read_bytes())

    def test_shared_text_memory_contract(self):
        from text_memory import MAX_INPUT_BYTES, MAX_OUTPUT_BYTES, TextMemory

        journal = b"x" * MAX_INPUT_BYTES
        ports = TextMemory("events", journal, write_name="snapshot")
        with self.assertRaisesRegex(ProfileError, "write refused"):
            ports.call("write_text", ["snapshot", "before read"])
        with self.assertRaisesRegex(ProfileError, "read refused"):
            ports.call("read_text", ["./events"])
        self.assertFalse(ports.consumed)
        self.assertEqual(ports.call("read_text", ["events"]), journal.decode())
        with self.assertRaisesRegex(ProfileError, "read refused"):
            ports.call("read_text", ["events"])
        with self.assertRaisesRegex(ProfileError, "write refused"):
            ports.call("write_text", ["events", "wrong object"])
        payload = "\u00e9" * (MAX_OUTPUT_BYTES // 2)
        with self.assertRaisesRegex(ProfileError, "port limit"):
            ports.call("write_text", ["snapshot", payload + "x"])
        self.assertIsNone(ports.output)
        self.assertEqual(ports.call("write_text", ["snapshot", payload]), MAX_OUTPUT_BYTES)
        self.assertEqual(ports.output, payload.encode())
        with self.assertRaisesRegex(ProfileError, "write refused"):
            ports.call("write_text", ["snapshot", "again"])
        read_only = TextMemory("events", b"")
        self.assertEqual(read_only.call("read_text", ["events"]), "")
        with self.assertRaisesRegex(ProfileError, "write refused"):
            read_only.call("write_text", ["snapshot", "not granted"])
        self.assertIsNone(read_only.output)

    def test_structured_level_report_independent_record_execution(self):
        source = HERE.parents[1] / "stdlib" / "level-report.ae"
        seed = SEED.read_bytes()
        raw = source.read_bytes()
        with self.assertRaisesRegex(ProfileError, "record table"):
            forge(seed, raw)
        artifact = forge(seed, raw, text_input_output=True, record_values_output=True)
        with self.assertRaisesRegex(ProfileError, "record table"):
            run_text_input(artifact, object_name="adjustment.txt", data=b"7")
        for data, outcome in (
            (b"+0007", (0, b"accepted adjustment (dB): 7\n")),
            (b"-12\r\n", (0, b"accepted adjustment (dB): -12\n")),
            (b"x", (1, b"adjustment must be one signed ASCII integer\n")),
            (b"9999999999999999999999999", (2, b"adjustment is outside -12 to +12 dB\n")),
            (b"0" * 257, (3, b"adjustment exceeds 256 characters\n")),
        ):
            with self.subTest(data=data):
                self.assertEqual(run_text_input(artifact, object_name="adjustment.txt",
                                                data=data, record_values=True), outcome)
        with self.assertRaisesRegex(ProfileError, "read refused"):
            run_text_input(artifact, object_name="other.txt", data=b"7", record_values=True)
        payload = bytearray(artifact)
        payload[10] = 1  # Increase the record count by 256.
        with self.assertRaisesRegex(ProfileError, "record table"):
            run_text_input(bytes(payload), object_name="adjustment.txt", data=b"7", record_values=True)
        if reference := os.environ.get("AETHER_STAGE0_REFERENCE"):
            with tempfile.TemporaryDirectory() as directory:
                out = Path(directory) / "level-report.aeth"
                subprocess.run([str(Path(reference).resolve(strict=True)), "compile", str(source),
                                "--output", str(out)], check=True, capture_output=True, timeout=30)
                self.assertEqual(out.read_bytes(), artifact)

    def test_record_profile_rejects_wrong_fields_and_operand_types(self):
        schema = b"\x01r\x01\x01x\x02"  # record r [x: Whole]
        header = b"AETH\x0b" + bytes(4) + uint(1, 2) + schema + bytes(2) + uint(1, 2)
        make = bytes((43, 0, 0))
        read = bytes((44, 0, 0, 0))
        good = header + weave(b"main", whole(7) + make + read + b"\x09")
        from verify_primitive import verified_program
        functions, names, _ = verified_program(good, record_values=True)
        self.assertEqual(execute(functions, names["main"], ()), (7, b""))
        wrong_cases = (
            (whole(7) + make + read[:-1] + b"\x01\x09", "unknown field"),
            (whole(7) + bytes((43, 1, 0)) + read + b"\x09", "unknown schema"),
            (literal(b"text") + make + read + b"\x09", "wrong type or depth"),
            (whole(7) + read + b"\x09", "wrong type or depth"),
        )
        for code, reason in wrong_cases:
            with self.subTest(reason=reason), self.assertRaisesRegex(ProfileError, reason):
                verified_program(header + weave(b"main", code), record_values=True)

    def test_non_atlas_level_adjustment_uses_one_granted_text_input(self):
        root = HERE.parents[1] / "stdlib"
        units = [(name, role, (root / name).read_text(encoding="utf-8"))
                 for name, role in (("level-adjustment.ae", "main"), ("text.ae", "lib"), ("whole.ae", "lib"))]
        catalog = "aether.seed-modules/v1\nentry level-adjustment.ae\npackages 0\nunits 3\n"
        catalog += "".join(f"unit {name} {role} {len(unit)}\n" for name, role, unit in units)
        catalog += "source\n" + "".join(unit for _, _, unit in units)
        raw = catalog.encode("utf-8")
        artifact = forge(SEED.read_bytes(), raw, modules=True, text_input_output=True)
        with self.assertRaisesRegex(ProfileError, "only total guest"):
            forge(SEED.read_bytes(), raw, modules=True)
        with self.assertRaisesRegex(ProfileError, "both exact Atlas memory ports"):
            forge(SEED.read_bytes(), raw, modules=True, atlas_memory_output=True)
        for data, result in (
            (b"-12\r\n", (0, b"accepted adjustment (dB): -12\n")),
            (b"+7", (0, b"accepted adjustment (dB): +7\n")),
            (b"13\n", (1, b"expected one signed integer from -12 to +12 dB\n")),
            (b"oops", (1, b"expected one signed integer from -12 to +12 dB\n")),
        ):
            with self.subTest(data=data):
                self.assertEqual(run_text_input(artifact, object_name="adjustment.txt", data=data),
                                 result)
        for name, data, reason in (
            ("adjustment.txt", None, "memory read refused"),
            ("other.txt", b"1", "memory read refused"),
            ("../adjustment.txt", b"1", "invalid text input object name"),
            ("adjustment.txt", b"\xff", "invalid UTF-8"),
            ("adjustment.txt", b"x" * 4097, "bounded caller-provided bytes"),
        ):
            with self.subTest(name=name, reason=reason), self.assertRaisesRegex(ProfileError, reason):
                run_text_input(artifact, object_name=name, data=data)
        atlas_catalog = self.atlas_operator_catalog(HERE.parents[1] / "showcases" / "aether-atlas")
        with self.assertRaisesRegex(ProfileError, "unsupported memory port signature"):
            forge(SEED.read_bytes(), atlas_catalog, modules=True, text_input_output=True)

        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            catalog_path = work / "level.catalog"
            catalog_path.write_bytes(raw)
            emitted = work / "independent.aeth"
            env = {key: os.environ[key] for key in ("SystemRoot",) if key in os.environ}
            env["PATH"] = str(work / "no-tools")
            subprocess.run(
                [sys.executable, "-E", "-s", "-B", str(HERE / "forge_primitive.py"),
                 str(SEED), str(catalog_path), "--text-input-modules", "--output", str(emitted)],
                env=env, check=True, capture_output=True, timeout=30,
            )
            self.assertEqual(emitted.read_bytes(), artifact)

        if reference := os.environ.get("AETHER_STAGE0_REFERENCE"):
            with tempfile.TemporaryDirectory() as directory:
                out = Path(directory) / "level.aeth"
                subprocess.run(
                    [str(Path(reference).resolve(strict=True)), "project", "build",
                     str(root / "level-adjustment.project.json"), "--output", str(out)],
                    check=True, capture_output=True, timeout=30,
                )
                self.assertEqual(out.read_bytes(), artifact)
                grants = Path(directory) / "input"
                grants.mkdir()
                for data in (b"-12\r\n", b"+7", b"13\n", b"oops"):
                    (grants / "adjustment.txt").write_bytes(data)
                    status, spoken = run_text_input(artifact, object_name="adjustment.txt", data=data)
                    product = subprocess.run(
                        [str(Path(reference).resolve(strict=True)), "run", str(out),
                         "--grant-read", str(grants)],
                        check=True, capture_output=True, encoding="utf-8", timeout=30,
                    )
                    self.assertEqual(product.stdout.splitlines()[0], spoken.decode("utf-8").rstrip())
                    self.assertTrue(product.stdout.rstrip().endswith(f"exited with {status}"))

    def atlas_operator_catalog(self, root, entrypoint='operator'):
        # Independent encoding of the exact shipped Atlas operator cone, not
        # a general workspace resolver or a catalog supplied by the product.
        workspace = json.loads((root / "aether.workspace.json").read_bytes())
        packages = {package["name"]: package for package in workspace["packages"]}
        pins = {entry["name"]: entry for entry in workspace["lock"]["packages"]}
        self.assertIn(entrypoint, ("operator", "state"))
        self.assertEqual(packages[entrypoint]["depends_on"], ["protocol"])
        keys = []
        for name in (entrypoint, "protocol"):
            self.assertEqual((packages[name]["path"], pins[name]["path"]), (name, name))
            base = root / name
            manifest = (base / "aether.project.json").read_bytes()
            self.assertEqual(sha256(manifest).hexdigest(), pins[name]["project_sha256"])
            project = json.loads(manifest)
            unit_pins = {entry["path"]: entry["sha256"] for entry in project["lock"]["units"]}
            for unit in project["units"]:
                role, path = unit["role"], unit["path"]
                if name == "protocol" and role != "lib":
                    continue
                self.assertIn(path, ("main.ae", "fingerprint.ae", "journal.ae"))
                original = (base / path).read_bytes()
                self.assertEqual(sha256(original).hexdigest(), unit_pins[path])
                key = path if name == entrypoint else f"protocol::{path}"
                keys.append((key, role, original.decode("utf-8")))
        keys.sort()
        self.assertEqual([(key, role) for key, role, _ in keys],
                         [("main.ae", "main"), ("protocol::fingerprint.ae", "lib"),
                          ("protocol::journal.ae", "lib")])
        header = ("aether.seed-modules/v1\nentry main.ae\npackages 2\n"
                  + "".join(f"package {name}\n" for name in sorted((entrypoint, "protocol")))
                  + "units 3\n")
        header += "".join(f"unit {key} {role} {len(source)}\n" for key, role, source in keys)
        return (header + "source\n" + "".join(source for _, _, source in keys)).encode("utf-8")

    def test_atlas_operator_independently_compiles_with_no_tool_path(self):
        root = HERE.parents[1] / "showcases" / "aether-atlas"
        catalog = self.atlas_operator_catalog(root)
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            input_file = work / "operator.module-catalog"
            input_file.write_bytes(catalog)
            output_file = work / "operator.aeth"
            env = {**os.environ, "PATH": ""}
            command = [sys.executable, "-B", str(HERE / "forge_primitive.py"),
                       str(SEED), str(input_file)]
            refused = subprocess.run(command + ["--modules", "--output", str(output_file)],
                                     env=env, capture_output=True, timeout=180)
            self.assertNotEqual(refused.returncode, 0)
            self.assertIn(b"only total guest weaves", refused.stderr)
            self.assertFalse(output_file.exists())
            forged = subprocess.run(command + ["--atlas-memory-modules", "--output", str(output_file)],
                                    env=env, capture_output=True, timeout=180)
            self.assertEqual(forged.returncode, 0, forged.stderr)
            independently_forged = output_file.read_bytes()
            canonical = (root / "fixtures" / "atlas.journal").read_bytes()
            self.assertEqual(run_atlas_memory(independently_forged, journal=canonical,
                                            permit_receipt=True),
                             (20, b"ATLAS-ACCEPTED 10650", b""))
            reference = os.environ.get("AETHER_STAGE0_REFERENCE")
            if reference:
                workspace = str(root / "aether.workspace.json")
                product_artifact = work / "product.aeth"
                product = subprocess.run(
                    [reference, "workspace", "build", workspace, "--package", "operator",
                     "--output", str(product_artifact)], capture_output=True, timeout=45)
                self.assertEqual(product.returncode, 0, product.stderr)
                self.assertEqual(independently_forged, product_artifact.read_bytes())
                source_span = subprocess.run(
                    [reference, "workspace", "source-line", workspace, "--package", "operator",
                     "--unit", "protocol::journal.ae", "--line", "4"],
                    capture_output=True, timeout=45)
                self.assertEqual(source_span.returncode, 0, source_span.stderr)
                report = json.loads(source_span.stdout)
                self.assertEqual(report["catalogSha256"], sha256(catalog).hexdigest())
                self.assertEqual(report["artifactSha256"], sha256(independently_forged).hexdigest())

    @unittest.skipUnless(os.environ.get("AETHER_STAGE0_REFERENCE"),
                         "requires the product comparator")
    def test_actual_atlas_operator_matches_the_independent_memory_port_profile(self):
        reference = os.environ["AETHER_STAGE0_REFERENCE"]
        root = HERE.parents[1] / "showcases" / "aether-atlas"
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            operator = work / "operator.aeth"
            result = subprocess.run(
                [reference, "workspace", "build", str(root / "aether.workspace.json"),
                 "--package", "operator", "--output", str(operator)],
                capture_output=True, timeout=45)
            self.assertEqual(result.returncode, 0, result.stderr)
            artifact = operator.read_bytes()
            with self.assertRaisesRegex(ProfileError, "only total guest weaves"):
                run_primitive(artifact)
            canonical = (root / "fixtures" / "atlas.journal").read_bytes()
            corpora = (
                (canonical, b"ATLAS-ACCEPTED 10650", b""),
                ((root / "fixtures/alternate/atlas.journal").read_bytes(),
                 b"ATLAS-ACCEPTED 21316", b""),
                ((root / "fixtures/corrupt/atlas.journal").read_bytes(),
                 b"ATLAS-REJECTED", b"ATLAS: invalid journal framing, event or commit"),
                (canonical + b"x", b"ATLAS-REJECTED", b"ATLAS: journal exceeds 62 scalars"),
                ((root / "fixtures/v2-one/atlas.journal").read_bytes(), b"ATLAS-ACCEPTED 52317", b""),
                ((root / "fixtures/v2-two/atlas.journal").read_bytes(), b"ATLAS-ACCEPTED 11249", b""),
                ((root / "fixtures/v2-three/atlas.journal").read_bytes(), b"ATLAS-ACCEPTED 6266", b""),
                ((root / "fixtures/v2-wrong-commit/atlas.journal").read_bytes(),
                 b"ATLAS-REJECTED", b"ATLAS: invalid journal framing, event or commit"),
                ((root / "fixtures/v2-torn/atlas.journal").read_bytes(),
                 b"ATLAS-REJECTED", b"ATLAS: invalid journal framing, event or commit"),
                ((root / "fixtures/v2-one/atlas.journal").read_bytes() + b"x",
                 b"ATLAS-REJECTED", b"ATLAS: invalid journal framing, event or commit"),
            )
            for journal, expected, diagnostic in corpora:
                with self.subTest(expected=expected, diagnostic=diagnostic):
                    (work / "atlas.journal").write_bytes(journal)
                    product = subprocess.run(
                        [reference, "run", str(operator), "--grant-read", str(work),
                         "--grant-write", str(work)], capture_output=True, timeout=45)
                    self.assertEqual(product.returncode, 0, product.stderr)
                    receipt_file = work / "atlas.receipt"
                    self.assertEqual(receipt_file.read_bytes(), expected)
                    status, receipt, output = run_atlas_memory(
                        artifact, journal=journal, permit_receipt=True)
                    self.assertEqual((status, receipt), (len(expected), receipt_file.read_bytes()))
                    self.assertIn(f"exited with {status}".encode("ascii"), product.stdout)
                    self.assertEqual(output, diagnostic)
                    self.assertTrue(product.stdout.startswith(diagnostic + b"Aether "),
                                    product.stdout)
                    receipt_file.unlink()
            self.assertIn(b"atlas.journal", artifact)
            wrong_object = artifact.replace(b"atlas.journal", b"atlas.unknown", 1)
            with self.assertRaisesRegex(ProfileError, "memory read refused"):
                run_atlas_memory(wrong_object, journal=canonical, permit_receipt=True)
            for options, message in (
                ({}, "memory read refused"),
                ({"permit_receipt": True}, "memory read refused"),
                ({"journal": canonical}, "memory write refused"),
                ({"journal": bytes(4097)}, "bounded caller-provided bytes"),
                ({"journal": b"\xff"}, "invalid UTF-8 Atlas journal"),
            ):
                with self.subTest(options=options), self.assertRaisesRegex(ProfileError, message):
                    run_atlas_memory(artifact, **options)

    @unittest.skipUnless(os.environ.get("AETHER_STAGE0_REFERENCE"),
                         "requires the product comparator")
    def test_atlas_state_recovery_matches_independent_forge_and_memory(self):
        reference = os.environ["AETHER_STAGE0_REFERENCE"]
        root = HERE.parents[1] / "showcases" / "aether-atlas"
        independently_forged = forge(SEED.read_bytes(), self.atlas_operator_catalog(root, "state"),
                                     modules=True, atlas_memory_output=True)
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            operator = work / "state.aeth"
            product = subprocess.run(
                [reference, "workspace", "build", str(root / "aether.workspace.json"),
                 "--package", "state", "--output", str(operator)],
                capture_output=True, timeout=45)
            self.assertEqual(product.returncode, 0, product.stderr)
            self.assertEqual(independently_forged, operator.read_bytes())
            snapshot = work / "atlas.state"
            journal_file = work / "atlas.journal"
            cases = (
                ("atlas.journal", b"ATLAS-STATE/1\n41=7\n43=11\n47=13\n"),
                ("v2-one/atlas.journal", b"ATLAS-STATE/1\n41=7\n"),
                ("v2-duplicate/atlas.journal", b"ATLAS-STATE/1\n43=11\n41=99\n"),
                ("v2-wrong-commit/atlas.journal", None),
                ("v2-torn/atlas.journal", None),
            )
            for fixture, expected in cases:
                with self.subTest(fixture=fixture):
                    journal = (root / "fixtures" / fixture).read_bytes()
                    journal_file.write_bytes(journal)
                    snapshot.write_bytes(b"previous snapshot")
                    observed = subprocess.run([reference, "run", str(operator),
                                               "--grant-read", str(work), "--grant-write", str(work)],
                                              capture_output=True, timeout=45)
                    self.assertEqual(observed.returncode, 0, observed.stderr)
                    status, data, diagnostic = run_state(independently_forged, journal=journal,
                                                         permit_snapshot=True)
                    self.assertEqual(data, expected)
                    self.assertEqual(status, len(expected) if expected is not None else 0)
                    self.assertIn(f"exited with {status}".encode("ascii"), observed.stdout)
                    self.assertEqual(snapshot.read_bytes(), expected if expected is not None
                                     else b"previous snapshot")
                    self.assertEqual(diagnostic, b"" if expected is not None else
                                     b"ATLAS: no snapshot written; journal rejected")
                    self.assertTrue(observed.stdout.startswith(diagnostic + b"Aether "))
            good = (root / "fixtures/atlas.journal").read_bytes()
            with self.assertRaisesRegex(ProfileError, "memory write refused"):
                run_state(independently_forged, journal=good)
            with self.assertRaisesRegex(ProfileError, "memory write refused"):
                run_atlas_memory(independently_forged, journal=good, permit_receipt=True)

    def test_forge_checks_scalar_index_and_signed_arithmetic(self):
        good = program(weave(b"main", whole(42) + b"\x09"))
        checks = (
            literal("é😀z") + whole(1) + b"\x12" + whole(0x1f600),
            literal("é😀z") + literal("z") + whole(1) + b"\x22" + whole(2),
            literal("é😀z") + whole(-9) + whole(2) + b"\x13" + literal("é😀"),
            whole(-7) + whole(3) + b"\x19" + whole(-2),
            whole(-7) + whole(3) + b"\x1a" + whole(-1),
        )
        for check in checks:
            # If equal, return the valid artifact; otherwise return empty
            # bytes, which must fail verification rather than count as success.
            condition = check + b"\x0e"
            success = literal(good) + b"\x09"
            code = condition + b"\x16" + uint(len(condition) + 5 + len(success), 4)
            self.assertEqual(forge(compiler(code + success + literal(b"") + b"\x09"), SOURCE_42), good)

    def test_forge_cli_does_not_publish_on_rejection_or_overwrite(self):
        command = [sys.executable, "-B", str(HERE / "forge_primitive.py"), str(SEED)]
        with tempfile.TemporaryDirectory() as location:
            source, output = (Path(location) / name for name in ("input.ae", "output.aeth"))
            cmd = [*command, str(source), "--output", str(output)]
            source.write_bytes(INVALID_SOURCE)
            bad = subprocess.run(cmd, capture_output=True, timeout=10)
            self.assertNotEqual(bad.returncode, 0)
            self.assertEqual(bad.stdout, b"")
            self.assertFalse(output.exists())
            source.write_bytes(SOURCE_42)
            output.write_bytes(b"unchanged")
            result = subprocess.run(cmd, capture_output=True, timeout=10)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(output.read_bytes(), b"unchanged")
            output.unlink()
            subprocess.run(cmd, check=True, capture_output=True, timeout=10)
            self.assertEqual(run(output.read_bytes()), 42)

    @unittest.skipUnless(os.environ.get("AETHER_STAGE0_FIXED_POINT"), "two-generation check not selected")
    def test_fixed_point_without_external_tool_path(self):
        cli = [sys.executable, "-E", "-s", "-B", str(HERE / "forge_primitive.py")]
        original = SEED.read_bytes()
        with tempfile.TemporaryDirectory() as location:
            root = Path(location)
            env = {k: os.environ[k] for k in ("SystemRoot",) if k in os.environ}
            env["PATH"] = str(root / "no-tools")
            compiler_path = SEED
            for generation in (1, 2):
                output = root / f"generation-{generation}.aeth"
                subprocess.run([*cli, str(compiler_path), str(SEED.with_suffix(".ae")), "--output", str(output)],
                               check=True, env=env, capture_output=True, timeout=180)
                self.assertEqual(output.read_bytes(), original, f"generation {generation} differs")
                compiler_path = output
            source, output = root / "guest.ae", root / "guest.aeth"
            source.write_bytes(SOURCE_42)
            subprocess.run([*cli, str(compiler_path), str(source), "--output", str(output)],
                           check=True, env=env, capture_output=True, timeout=30)
            self.assertEqual(run(output.read_bytes()), 42)

    def test_cli_deterministic_and_refuses_without_stdout(self):
        cli = [sys.executable, "-B", str(HERE / "aeth11.py")]
        first = subprocess.check_output([*cli, str(SEED)], timeout=10)
        second = subprocess.check_output([*cli, str(SEED)], timeout=10)
        self.assertEqual(first, second)
        self.assertEqual(json.loads(first)["schema"], "aether.stage0.scan/v1")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "malformed.aeth"
            path.write_bytes(b"AETH")
            for cmd in (cli, *([sys.executable, "-B", str(HERE / module)] for module in
                               ("run_whole.py", "run_primitive.py", "verify_primitive.py"))):
                response = subprocess.run([*cmd, str(path)], capture_output=True, timeout=10)
                self.assertNotEqual(response.returncode, 0)
                self.assertEqual(response.stdout, b"")

    def test_cross_module_exported_record_and_private_refusal(self):
        leaf = (
            "world leaf\n\n"
            "export record badge [label: Text, score: Whole, active: Truth]\n"
            "record hidden [secret: Whole]\n\n"
            "export weave seed_badge [] -> badge:\n"
            "  bind local <- make hidden 2\n"
            "  bind s <- field borrow local secret\n"
            "  bind start_score <- sum s 18\n"
            "  yield make badge \"leaf\" start_score bright\n"
        )
        mid = (
            "world mid\n\n"
            "import unit \"lib/leaf.ae\" as leaf\n\n"
            "export weave advance [borrow item: leaf.badge] -> leaf.badge:\n"
            "  bind lbl <- field borrow item label\n"
            "  bind score <- field borrow item score\n"
            "  bind next_score <- sum score 22\n"
            "  bind active <- field borrow item active\n"
            "  yield make leaf.badge borrow lbl next_score active\n"
        )
        main = (
            "world app\n\n"
            "import unit \"lib/mid.ae\" as mid\n"
            "import unit \"lib/leaf.ae\" as leaf\n\n"
            "weave main [] -> Whole:\n"
            "  bind initial <- call leaf.seed_badge\n"
            "  bind updated <- call mid.advance borrow initial\n"
            "  bind active <- field borrow updated active\n"
            "  bind mutable out <- 0\n"
            "  choose active:\n"
            "    revise out <- field borrow updated score\n"
            "  yield out\n"
        )
        units = (("lib/leaf.ae", "lib", leaf), ("lib/mid.ae", "lib", mid), ("src/main.ae", "main", main))
        catalog = f"aether.seed-modules/v1\nentry src/main.ae\npackages 0\nunits {len(units)}\n"
        catalog += "".join(f"unit {name} {role} {len(source)}\n" for name, role, source in units)
        catalog += "source\n" + "".join(source for _, _, source in units)
        seed = SEED.read_bytes()
        artifact = forge(seed, catalog.encode("utf-8"), modules=True, record_values_output=True)
        with self.assertRaisesRegex(ProfileError, "record table"):
            verified_program(artifact)
        weaves, names, _ = verified_program(artifact, record_values=True)
        self.assertEqual(execute(weaves, names["main"], ()), (42, b""))

        bad_main = (
            "world app\n\n"
            "import unit \"lib/leaf.ae\" as leaf\n\n"
            "weave main [] -> Whole:\n"
            "  bind h <- make leaf.hidden 1\n"
            "  yield field borrow h secret\n"
        )
        bad_units = (("lib/leaf.ae", "lib", leaf), ("src/main.ae", "main", bad_main))
        bad_catalog = f"aether.seed-modules/v1\nentry src/main.ae\npackages 0\nunits {len(bad_units)}\n"
        bad_catalog += "".join(f"unit {name} {role} {len(source)}\n" for name, role, source in bad_units)
        bad_catalog += "source\n" + "".join(source for _, _, source in bad_units)
        with self.assertRaisesRegex(ProfileError, "AE-SEED-017"):
            forge(seed, bad_catalog.encode("utf-8"), modules=True, record_values_output=True)

        if reference := os.environ.get("AETHER_STAGE0_REFERENCE"):
            with tempfile.TemporaryDirectory() as directory:
                work = Path(directory)
                for name, _, source in units:
                    target = work / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(source, encoding="utf-8", newline="\n")
                project = work / "aether.project.json"
                project.write_text(json.dumps({
                    "schema": "aether.project/v1",
                    "name": "cross_record_stage0",
                    "version": "0.1.0",
                    "units": [{"path": name, "role": role} for name, role, _ in units],
                }), encoding="utf-8")
                product = work / "product.aeth"
                subprocess.run([str(Path(reference).resolve(strict=True)), "project", "build",
                                str(project), "--output", str(product)],
                               check=True, capture_output=True, timeout=45)
                self.assertEqual(product.read_bytes(), artifact)

    def test_selfhost_authoring_builds_matches_product_and_passes_self_test(self):
        from aether_zero import invoke_authoring_weave, load_selfhost_authoring

        root = HERE.parents[1]
        weaves, names, artifact = load_selfhost_authoring()
        self.assertEqual(execute(weaves, names["main"], ()), (0, b""))

        cf_source = (root / "examples" / "control-flow.ae").read_text(encoding="utf-8")
        cf_report = invoke_authoring_weave((weaves, names), "inspect_source", (cf_source,))
        self.assertIn("world loops line 1 ", cf_report)
        self.assertIn("weave main line 3 ", cf_report)

        seed_report = invoke_authoring_weave(
            (weaves, names), "inspect_source", (SEED.with_suffix(".ae").read_text(encoding="utf-8"),)
        )
        self.assertIn("world seed line 1 ", seed_report)
        self.assertIn(" weaves 90\n", seed_report)

        if reference := os.environ.get("AETHER_STAGE0_REFERENCE"):
            with tempfile.TemporaryDirectory() as directory:
                product = Path(directory) / "selfhost-authoring.aeth"
                subprocess.run(
                    [str(Path(reference).resolve(strict=True)), "project", "build",
                     str(root / "selfhost-authoring.project.json"), "--output", str(product)],
                    check=True, capture_output=True, timeout=60,
                )
                self.assertEqual(product.read_bytes(), artifact)

    def test_aether_zero_cli_and_self_improve_without_rust(self):
        root = HERE.parents[1]
        zero_cli = [sys.executable, "-E", "-s", "-B", str(HERE / "aether_zero.py")]
        improve_cli = [sys.executable, "-E", "-s", "-B", str(HERE / "self_improve.py")]
        with tempfile.TemporaryDirectory() as location:
            work = Path(location)
            env = {k: os.environ[k] for k in ("SystemRoot",) if k in os.environ}
            env["PATH"] = str(work / "no-tools")

            subprocess.run([*zero_cli, "check", str(root / "examples/welcome.ae")],
                           check=True, env=env, capture_output=True, timeout=30)
            subprocess.run([*zero_cli, "project", "test", str(root / "stdlib/aether.project.json")],
                           check=True, env=env, capture_output=True, timeout=480)
            subprocess.run([*zero_cli, "project", "test", str(root / "stdlib-crypto-graph.project.json")],
                           check=True, env=env, capture_output=True, timeout=480)
            subprocess.run([*zero_cli, "project", "test", str(root / "stdlib-layer2.project.json")],
                           check=True, env=env, capture_output=True, timeout=480)
            plan = subprocess.run(
                [*zero_cli, "rename-record-plan", str(root / "gate-drill-console.project.json"),
                 "showcases/gate_drill/view.ae", "drill_view", "hud_view", "--record-values", "--text-input"],
                check=True, env=env, capture_output=True, timeout=120,
            )
            plan_doc = json.loads(plan.stdout)
            self.assertEqual(plan_doc["schema"], "aether.zero-record-rename-plan/v1")
            self.assertNotEqual(plan_doc["baseline_aeth_sha256"], plan_doc["candidate_aeth_sha256"])

            source_cf = root / "examples/control-flow.ae"
            raw_cf = source_cf.read_bytes()
            edited_out = work / "control-flow-edited.ae"
            stale = subprocess.run(
                [*zero_cli, "edit-line", str(source_cf), "--weave", "main",
                 "--old", "  yield count", "--new", "  yield 99",
                 "--expect-sha256", "0" * 64, "--output-new", str(edited_out)],
                env=env, capture_output=True, timeout=60,
            )
            self.assertNotEqual(stale.returncode, 0)
            self.assertFalse(edited_out.exists())
            subprocess.run(
                [*zero_cli, "edit-line", str(source_cf), "--weave", "main",
                 "--old", "  yield count", "--new", "  yield 99",
                 "--expect-sha256", sha256(raw_cf).hexdigest(),
                 "--output-new", str(edited_out), "--verify-compile"],
                check=True, env=env, capture_output=True, timeout=60,
            )
            self.assertIn("  yield 99", edited_out.read_text(encoding="utf-8"))

            args = [*improve_cli]
            if os.environ.get("AETHER_STAGE0_FIXED_POINT"):
                args.append("--with-seed-fixpoint")
            improved = subprocess.run(args, check=True, env=env, capture_output=True, timeout=360)
            proof = json.loads(improved.stdout)
            self.assertEqual(proof["schema"], "aether.self-improve-proof/v1")
            self.assertEqual(proof["seed_weaves_detected"], 90)
            self.assertEqual(proof["improved_seed_welcome_exit"], 73)
            self.assertNotEqual(proof["baseline_selfhost_sha256"], proof["upgraded_selfhost_sha256"])
            if os.environ.get("AETHER_STAGE0_FIXED_POINT"):
                self.assertEqual(proof["improved_seed_gen1_sha256"], proof["improved_seed_gen2_sha256"])


if __name__ == "__main__":
    unittest.main()
