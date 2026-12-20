"""Reconcile I01 migration inventories in a tracked source checkout."""
import argparse
import ast
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess

import aeth11
import aether_zero
import forge_primitive
import verify_primitive
import cargo_inventory
import ci_inventory
import cli_inventory
import preview_inventory
import seed_inventory

ROOT = seed_inventory.ROOT
UNIX_ONLY = "guarded_edit_never_follows_a_dangling_output_symlink"
AUXILIARY = {
    "showcases/gate_drill/play.py": "I16",
    "tools/measure-seed-self-host.ps1": "I17",
    "tools/verify-rust-free-seed.py": "I11",
    "tools/stage0/self_improve.py": "I11",
    "tools/source-route.py": "I15",
    "tools/analyze-authorability.py": "I15",
    **{"tools/authorability_" + name + ".py": "I15" for name in (
        "blind_judge", "example_partition", "heldout_assets", "operand_codec", "paired_counts")},
    **{"tools/test-authorability-" + name + ".py": "I15" for name in (
        "blind-judge", "example-partition", "heldout-assets", "heldout-intake", "operand-codec",
        "paired-counts")},
}
SCHEMAS = {f"schemas/aether-{kind}-v{v}.schema.json": (kind, v)
           for kind in ("ast", "edit", "diagnostic", "project")
           for v in range(1, 2 if kind == "project" else 9)}


def protocols(files):
    if files.keys() != SCHEMAS.keys():
        raise ValueError("schema inventory changed")
    result = {}
    for path, (kind, version) in SCHEMAS.items():
        doc = json.loads(files[path])
        tag = f"aether.{kind}/v{version}"
        expected = ({"protocol": tag, "schema": f"aether.ast/v{version}"}
                    if kind == "edit" else {"schema": tag})
        if (doc["$id"] != "https://aether.local/" + path
                or any(name not in doc["required"] or doc["properties"][name]["const"] != value
                       for name, value in expected.items())):
            raise ValueError(f"schema identity changed: {path}")
        result[path] = expected
    return result


def versions(source):
    constants = re.findall(r"const ARTIFACT_VERSION_V(\d+): u8 = (\d+);", source)
    marker = "let version = bytecode[ARTIFACT_MAGIC.len()];"
    match = re.search(r"if !matches!\(\s*version,\s*([A-Z0-9_|\s]+)\)", source.split(marker, 1)[-1])
    numbers = list(range(4, 13))
    if (source.count(marker) != 1 or not match
            or constants != [(str(n), str(n)) for n in numbers]
            or [part.strip() for part in match[1].split("|")] != [f"ARTIFACT_VERSION_V{n}" for n in numbers]):
        raise ValueError("Rust AETH wire versions changed")
    return numbers


def rust_declarations(files):
    names = []
    guarded = []
    for path, source in files.items():
        found = re.findall(r"(?m)^[ \t]*#\[test\]\s*(?:#\[.+?\]\s*)*fn (\w+)", source)
        if len(found) != source.count("#[test]"):
            raise ValueError(f"unparsed Rust test declaration in {path}")
        names.extend(found)
        guarded.extend(re.findall(r"#\[cfg\(unix\)\]\s*#\[test\]\s*fn (\w+)", source))
    if guarded != [UNIX_ONLY]:
        raise ValueError("Unix test guard changed")
    return sorted(names)


def compare_rust(names, listing, windows):
    wanted = Counter(names)
    if windows:
        wanted.subtract([UNIX_ONLY])
    actual = Counter(line.removesuffix(": test").split("::")[-1]
                     for line in listing.splitlines() if line.endswith(": test"))
    if actual != wanted:
        raise ValueError(f"Cargo test drift: missing {wanted - actual}, extra {actual - wanted}")
    return sum(actual.values())


def stage_zero(parser, c_source):
    routes = {}

    def visit(node, prefix):
        groups = [action for action in node._actions if isinstance(action, argparse._SubParsersAction)]
        if groups:
            for group in groups:
                for name, sub in group.choices.items():
                    visit(sub, (prefix + " " + name).strip())
        else:
            handler = node.get_default("func")
            if not callable(handler) or handler.__module__ != aether_zero.__name__:
                raise ValueError(f"unclassified Stage-0 handler: {prefix}")
            routes[prefix] = handler.__name__
    visit(parser, "")
    known = ("check", "compile", "run", "project build", "project test", "inspect",
             "edit-line", "rename-record-plan", "self-host-verify")
    if routes != {name: "cmd_" + name.replace("-", "_").replace(" ", "_") for name in known}:
        raise ValueError("Stage-0 dispatch changed")
    commands = re.findall(r'strcmp\(cmd, "([^"]+)"\)', c_source)
    if commands != ["verify", "run", "call", "forge"]:
        raise ValueError("C99 dispatch changed")
    return {"python": routes, "c99": commands}


def migration(routes):
    owners = {}
    for route, detail in routes.items():
        family = route.split()[0]
        if family in {"pkg", "registry", "workspace", "project"}:
            gate = "I14"
        elif family in {"check", "compile"}:
            gate = "I13"
        elif family == "native":
            gate = "I09"
        elif family in {"forge", "forge-bundle", "forge-modules", "run"}:
            gate = "I10"
        else:
            gate = "I15"
        owners[route] = dict(detail, owner=gate, current_driver="Rust CLI",
                             replacement="Aether driver", last_supported_version=None)
    return owners


# One retained behavior per replacement boundary. These witnesses do not
# establish that a particular transitive package runs on either host.
MEMBER_EXITS = {
    "aether-cli": ("I15", "Aether command driver and reports"),
    "aether-core": ("I12", "Aether compiler, verifier and virtual machine"),
    "aether-ffi-pilot": ("I14", "explicit ABI conformance fixture"),
}
REGISTRY_RS = "crates/aether-core/src/registry.rs"
FFI_TEST = ("crates/aether-core/src/lib.rs", "m21_foreign_whole_inc_requires_lib_grant_and_runs")
REPORT_TEST = ("apps/aether-cli/src/main.rs", "test_runner_writes_structured_reports")
SIGNING_TEST = (REGISTRY_RS, "ed25519_signed_pin_round_trip")
WITNESSES = {
    "aether-cli": REPORT_TEST,
    "aether-core": ("crates/aether-core/tests/seed_self_host.rs",
                    "seed_profile_compiler_forges_multi_weave_calls_byte_identically"),
    "aether-ffi-pilot": FFI_TEST,
    "libloading": FFI_TEST,
    "serde": REPORT_TEST,
    "serde_json": ("crates/aether-core/src/authoring.rs",
                   "product_structure_json_accepts_without_bootstrap_ast"),
    "sha2": (REGISTRY_RS, "verify_rejects_tampered_artifact"),
    "ed25519-dalek": SIGNING_TEST,
    "rand_core": SIGNING_TEST,
    "ureq": (REGISTRY_RS, "signed_pin_and_file_fetch_round_trip"),
}


def cargo_exits(cargo, rust):
    """Attribute every locked node, preserving all shared replacement obligations."""
    scopes = {**MEMBER_EXITS, **cargo_inventory.MIGRATION}
    if scopes.keys() != WITNESSES.keys() or set(cargo_inventory.MEMBERS.values()) != MEMBER_EXITS.keys():
        raise ValueError("unreviewed Cargo replacement boundary")
    boundaries = {}
    for name, (owner, replacement) in scopes.items():
        path, test = WITNESSES[name]
        source = rust.get(path, "")
        pattern = rf"(?m)^[ \t]*#\[test\]\s*(?:#\[.+?\]\s*)*fn {test}\("
        if len(re.findall(pattern, source)) != 1:
            raise ValueError(f"missing or ambiguous Cargo witness: {path}::{test}")
        boundaries[name] = {
            "owner": owner, "replacement": replacement, "test": test, "source": path,
            "evidence": "declaration only", "last_supported_version": None,
            "open": "HTTPS transport untested by file fetch" if name == "ureq"
                    else "replacement parity pending",
        }
    nodes = {}
    for key, row in sorted(cargo["packages"].items()):
        if row["source"]:
            roots = row["registry_roots"]
            if not roots or not row["parents"] or not set(roots) <= cargo["migration"].keys():
                raise ValueError(f"unattributed Cargo dependency: {key}")
        else:
            roots = [key.split("@")[0]]
            if key not in cargo["members"] or roots[0] not in MEMBER_EXITS:
                raise ValueError(f"unclassified workspace identity: {key}")
        nodes[key] = {"consumers": row["parents"] or ["workspace"],
                      "boundaries": roots, "owners": sorted({boundaries[r]["owner"] for r in roots}),
                      "disposition": "retire after all linked replacements pass"}
    return {"boundaries": boundaries, "nodes": nodes}


def environment_sites(rust, c_source):
    """Review explicit environment access in these sources without reading values."""
    if re.search(r"\b(?:getenv|_wgetenv|getenv_s|environ|GetEnvironment\w*)\b", c_source):
        raise ValueError("unreviewed C99 environment site")
    static, runtime = [], []
    for path, source in sorted(rust.items()):
        macros = re.findall(r'\b(?:option_)?env!\s*\(\s*"([^"]+)"\s*\)', source)
        if len(macros) != len(re.findall(r"\b(?:option_)?env\s*!", source)) or "option_env!" in source:
            raise ValueError(f"unreviewed compile environment form: {path}")
        static.extend((path, key) for key in macros)
        calls = re.findall(r'\bstd::env::(var(?:_os)?)\(([^)]+)\)', source)
        if len(calls) != len(re.findall(r"\benv\s*::\s*(?:var|vars|var_os|vars_os)\b", source)):
            raise ValueError(f"unreviewed runtime environment form: {path}")
        runtime.extend((path, op, arg) for op, arg in calls)
    if Counter(key for _, key in static) != {"CARGO_MANIFEST_DIR": 21, "CARGO_BIN_EXE_aether": 2}:
        raise ValueError("compile environment sites changed")
    expected = [(cli_inventory.CORE, "var", "&name"),
                (cli_inventory.CORE, "var_os", '"CARGO_TARGET_TMPDIR"')]
    expected.extend((cli_inventory.NATIVE, "var", json.dumps(key))
                    for key in [*cli_inventory.TOOL_ENV, "AETHER_CC"])
    if Counter(runtime) != Counter(expected):
        raise ValueError("runtime environment sites changed")
    core = rust[cli_inventory.CORE]
    marker = "HostServiceKind::EnvGet => {"
    if core.count(marker) != 1:
        raise ValueError("environment grant dispatch changed")
    start = core.index(marker)
    before_read = core[start:core.index("std::env::var(&name)", start)]
    if not re.search(r"if !self\.env_names\.contains\(&name\)\s*\{\s*return Err", before_read):
        raise ValueError("missing environment grant check")
    return {"compile": static, "runtime": runtime, "c99": [],
            "dynamic": {"argument": "&name", "policy": "explicit env_get grant", "owner": "I08"},
            "limits": ["reviewed source forms only", "implicit tool and OS environment unmeasured"]}


def preview_sources(root, paths, policy):
    """Reconcile tracked release inputs with the trees the packager copies."""
    folders = set(policy["trees"])
    tracked = {path for path in paths if path.partition("/")[0] in folders}
    actual = {file.relative_to(root).as_posix()
              for name in folders for file in preview_inventory.files(root / name)}
    if tracked != actual:
        raise ValueError(f"preview tree drift: {sorted(tracked ^ actual)[:5]}")
    copies = {name: source for name, source in policy["copies"].items()
              if name != preview_inventory.CLI}
    if not set(copies.values()) <= paths or copies.keys() & actual:
        raise ValueError("untracked or duplicate preview copy")
    sources = {**{name: name for name in actual}, **copies}
    generated = sorted([preview_inventory.CLI, *policy["generated"]])
    if sources.keys() & set(generated) or not set(policy["required"]) <= sources.keys() | set(generated):
        raise ValueError("preview source and generated membership mismatch")
    assets = {name: preview_inventory.digest(root / source) for name, source in sorted(sources.items())}
    return {"source_sha256": assets, "generated": generated,
            "support": ci_inventory.support(assets),
            "trees": dict(Counter(name.partition("/")[0] for name in tracked)),
            "owner": "I17", "evidence": "source only, run PreviewInventory for staging"}


def primitive_limits(c_source):
    """Reconcile declared budget ceilings without executing the compiler."""
    reference = {
        "ARTIFACT": aeth11.MAX_ARTIFACT, "FUNCTIONS": aeth11.MAX_FUNCTIONS,
        "INSTRUCTIONS": aeth11.MAX_INSTRUCTIONS, "STACK": verify_primitive.MAX_STACK,
        "SLOTS": verify_primitive.MAX_SLOTS, "RETAINED_CELLS": verify_primitive.MAX_RETAINED_STACK_CELLS,
        "FRAMES": forge_primitive.MAX_FRAMES, "DIAGNOSTICS": forge_primitive.MAX_DIAGNOSTICS,
        "LIVE": forge_primitive.MAX_LIVE, "FUEL": forge_primitive.MAX_FUEL, "WORK": forge_primitive.MAX_WORK,
    }
    limits = {}
    for name in reference:
        values = re.findall(rf"^#define MAX_{name}[ \t]+([^\n]+)$", c_source, re.M)
        if len(values) != 1:
            raise ValueError(f"ambiguous C99 limit: {name}")
        expression = values[0].strip()
        if expression.startswith("(") and expression.endswith(")"):
            expression = expression[1:-1]
        value = 1
        for factor in expression.split("*"):
            match = re.fullmatch(r"([1-9][0-9]*)(?:u|ULL)", factor.strip())
            if not match:
                raise ValueError(f"unreviewed C99 limit expression: {name}")
            value *= int(match[1])
        limits[name] = value
    expected = {"ARTIFACT": 1_000_000, "FUNCTIONS": 256, "INSTRUCTIONS": 100_000, "STACK": 256,
                "SLOTS": 1024, "RETAINED_CELLS": 1_000_000, "FRAMES": 64, "DIAGNOSTICS": 65536,
                "LIVE": 32 << 20, "FUEL": 100_000_000, "WORK": 32 << 30}
    if reference != expected or limits != dict(expected, FUEL=250_000_000, WORK=256 << 30):
        raise ValueError("primitive budget changed")
    return {"python": reference, "c99": limits, "different": sorted(
        name for name in reference if reference[name] != limits[name]),
        "scope": "declared defaults only, checked native Bytes metering tested separately"}


def inventory(*, list_rust=False):
    tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT, timeout=30)
    paths = set(tracked.decode("utf-8").rstrip("\0").split("\0"))
    hashes = {}

    def read(path):
        file = ROOT / path
        if path not in paths or file.is_symlink() or not file.resolve().is_relative_to(ROOT):
            raise ValueError(f"expected tracked source: {path}")
        with file.open("rb") as stream:
            raw = stream.read(4_000_001)
        if len(raw) > 4_000_000:
            raise ValueError(f"oversized inventory input: {path}")
        hashes[path] = sha256(raw).hexdigest()
        return raw.decode("utf-8-sig")

    c_source = read("runtime/aether_vm.c")
    stage = stage_zero(aether_zero.build_parser(), c_source)
    seed = seed_inventory.inventory()
    cli = cli_inventory.inventory()
    ci = ci_inventory.inventory()
    cargo = cargo_inventory.inventory(cargo_inventory.inputs())
    preview = preview_inventory.policy(ROOT)
    assets = preview_sources(ROOT, paths, preview)
    schema = protocols({p: read(p) for p in paths if p.startswith("schemas/")})
    rust = {p: read(p) for p in paths if p.endswith(".rs")}
    names = rust_declarations(rust)
    accepted = versions(rust["crates/aether-core/src/lib.rs"])
    tests = {}
    scripts = {p for p in paths if Path(p).suffix.lower() in ci_inventory.SUFFIXES}
    extra = {p for p in scripts if not p.startswith("docs/research/")} - rust.keys() - ci["helpers"].keys()
    if extra != AUXILIARY.keys():
        raise ValueError(f"unclassified helper delta: {sorted(extra ^ AUXILIARY.keys())}")
    for p in sorted(scripts - rust.keys()):
        if p.startswith("docs/research/") and p not in ci["helpers"]:
            hashes[p] = preview_inventory.digest(ROOT / p)
            continue
        source = read(p)
        if p.endswith(".py"):
            tree = ast.parse(source, filename=p)
            tests[p] = [node.name for node in ast.walk(tree)
                        if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")]
    projects = {}
    for p in sorted(paths):
        if p.endswith(".project.json"):
            units = json.loads(read(p))["units"]
            projects[p] = [u["path"] for u in units if u["role"] == "test"]
    counts = {"native_bootstrap_entries": len(seed["native_bootstrap"]["entries"]),
              "python_routes": len(stage["python"]), "c99_routes": len(stage["c99"]),
              "commands": len(cli["routes"]), "opcodes": len(seed["operations"]),
              "targets": len(cli["native_tools"]["targets"]), "packages": len(cargo["packages"]),
              "dependency_edges": sum(len(p["edges"]) for p in cargo["packages"].values()),
              "schemas": len(schema), "rust_test_declarations": len(names),
              "python_test_functions": sum(map(len, tests.values())),
              "projects": len(projects), "test_unit_references": sum(map(len, projects.values())),
              "direct_ci": len(ci["direct"]), "ci_helpers": len(ci["helpers"]),
              "other_helpers": len(extra), "preview_required": len(preview["required"]),
              "preview_sources": len(assets["source_sha256"]), "preview_support": len(assets["support"])}
    listed = None
    if list_rust:
        listing = subprocess.check_output(
            ["cargo", "test", "--workspace", "--locked", "--offline", "--", "--list"],
            cwd=ROOT, timeout=1200, text=True)
        listed = compare_rust(names, listing, os.name == "nt")
    return {"schema": "aether.stage0.migration/v1", "counts": counts, "sha256": hashes,
            "primitive_limits": primitive_limits(c_source),
            "environment_sites": environment_sites(rust, c_source),
            "stage_zero": stage, "rust_accepted_wire": accepted, "primitive_wire": 11, "schema_tags": schema,
            "rust_tests": names, "cargo_listed": listed, "python_test_functions": tests,
            "project_test_units": projects, "routes": migration(cli["routes"]),
            "preview_inputs": assets, "auxiliary_owners": AUXILIARY, "seed": seed, "native": cli["native_tools"],
            "cargo": cargo, "cargo_exits": cargo_exits(cargo, rust), "ci": ci, "preview": preview,
            "command": "python -B tools/stage0/migration_inventory.py" + (" --list-rust" if list_rust else ""),
            "limits": ["source declarations include helpers", "listing is not execution",
                       "project references can repeat", "archived observers are hashed only"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list-rust", action="store_true")
    print(json.dumps(inventory(**vars(parser.parse_args())), sort_keys=True, indent=2))
