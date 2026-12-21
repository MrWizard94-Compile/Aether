"""I01 migration observer for the reviewed CI workflow and preview support files."""
import argparse
import ast
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

import preview_inventory as preview

ROOT = preview.ROOT
WORKFLOW = ".github/workflows/ci.yml"
PIN = "29782a598982746b2367c45a20b6cb8a5bc85027ae9e2d2c6ebf203ae4c525a1"
DIRECT = {
    "tools/check-constitution.py", "tools/examples-smoke.py", "tools/test-constitution-gate.py",
    "tools/stage0/test_stage0.py", "tools/preregister-authorability.py",
    "tools/test-analyze-authorability.py", "tools/test-authorability-model-port.py",
    "docs/research/dispatch-example-calibration/test_verify_archive.py",
    "tools/test-authorability-heldout-lineage.py", "tools/test-source-route.py",
    "tools/stage0/aether_zero.py", "tools/stage0/test_c99_vm.py",
    "tools/stage0/test_native_aether.py", "tools/stage0/test_sef_aether.py",
    "tools/stage0/test_cgp_aether.py", "tools/stage0/vision_demo.py",
    "tools/stage0/bench_platforms.py", "tools/test-practical-language.py",
    "tools/authoring-bench/dogfood.py", "tools/test-workspace-edit-lines.py",
    "tools/test-authorability-port-journey.py", "showcases/aether-atlas/tools/verify.ps1",
    "tools/aether-gate.ps1",
}
ENV = {"CARGO_TERM_COLOR", "WPAI_CONSTITUTION_ROOT", "AETHER_REQUIRE_SIBLING_PARITY",
       "AETHER_SEF_CHECKOUT", "AETHER_CMSP_CHECKOUT", "AETHER_STAGE0_REFERENCE",
       "AETHER_STAGE0_FIXED_POINT", "AETHER_REQUIRE_NATIVE_PEERS", "RUNNER_TEMP"}
INDIRECT_ENV = {"SystemRoot", "AETHER_CGP_CHECKOUT"}
SUFFIXES = {".py", ".pyw", ".ps1", ".psm1", ".cmd", ".bat", ".sh", ".bash", ".js",
            ".mjs", ".cjs", ".ts", ".rs", ".c", ".cpp", ".exe", ".dll", ".so", ".wasm"}


def workflow(text):
    # The pin makes unrecognised syntax a review event. This is deliberately
    # limited to the checked-in command shapes, not a general YAML parser.
    direct = Counter(re.findall(r"(?:python3? (?:-B )?|run: \./)([\w./-]+\.(?:py|ps1))\b", text))
    if direct.keys() != DIRECT:
        raise ValueError(f"CI entry points changed: {sorted(direct.keys() ^ DIRECT)}")
    env = set(re.findall(r"^ +([A-Z][A-Z0-9_]+):", text, re.M))
    env.update(re.findall(r"\$env:(\w+)", text))
    if env != ENV:
        raise ValueError(f"CI environment changed: {sorted(env ^ ENV)}")
    if sha256(text.encode()).hexdigest() != PIN:
        raise ValueError("reviewed workflow changed")
    refs = dict(re.findall(r"repository: ([\w/-]+)\n +ref: ([0-9a-f]{40})", text))
    return {"direct": dict(direct), "environment": sorted(env), "checkouts": refs,
            "actions": sorted(set(re.findall(r"^ +uses: (\S+)", text, re.M))),
            "node_version": 22, "c99": {"windows": ["clang", "gcc"], "linux": ["gcc"]},
            "linux_pwsh_fallback": ["wget", "sudo", "dpkg", "apt-get"]}


def python_inputs(source):
    """Find same-directory import candidates and literal reads, even on error branches."""
    modules, keys = set(), set()
    for node in ast.walk(ast.parse(source)):
        key = None
        if isinstance(node, ast.Import):
            modules.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module.split(".")[0])
        elif isinstance(node, ast.Call) and node.args:
            if isinstance(node.func, ast.Attribute) and ast.unparse(node.func) in ("os.environ.get", "os.getenv", "os.environ.setdefault"):
                key = node.args[0]
        elif isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Load):
            if ast.unparse(node.value) == "os.environ":
                key = node.slice
        if isinstance(key, ast.Constant) and isinstance(key.value, str):
            keys.add(key.value)
    return sorted(modules), sorted(keys)


def check_environment(helpers):
    actual = {key for entry in helpers.values() for key in entry["environment"]}
    unknown = actual - ENV - INDIRECT_ENV
    if unknown:
        raise ValueError(f"undeclared environment inputs: {sorted(unknown)}")


INDIRECT = {
    "docs/research/dispatch-example-calibration/verify_archive.py", "runtime/aether_vm.c",
    "tools/authorability_heldout_intake.py", "tools/authorability_heldout_lineage.py",
    "tools/authorability_model_port.py", "tools/authoring-bench/compare_rust.py",
    "tools/authoring-bench/run.py",
} | {"tools/stage0/" + name + ".py" for name in (
    "aeth11", "audit_rename_candidate", "build_verifier", "cargo_inventory", "cgp_host", "cgp_player",
    "ci_inventory", "cli_inventory", "cmsp_checkout", "forge_primitive", "preview_inventory",
    "run_atlas_memory", "run_primitive", "run_text_input", "run_whole", "seed_inventory", "seed_workloads", "migration_inventory",
    "sef_host", "tape_file", "text_memory", "verify_primitive",
)}
SEF_IMPORTS = {"execution_contracts", "execution_core", "execution_policy", "declarative_plans"}


def check_helpers(helpers):
    expected = DIRECT | set(preview.SCRIPTS) | INDIRECT
    if helpers.keys() != expected:
        raise ValueError(f"helper inventory changed: {sorted(expected ^ helpers.keys())}")
    check_environment(helpers)


def inventory():
    result = workflow((ROOT / WORKFLOW).read_text(encoding="utf-8"))
    pending = set(DIRECT) | set(preview.SCRIPTS) | {"runtime/aether_vm.c"}
    helpers = {}
    while pending:
        path = pending.pop()
        if path in helpers:
            continue
        file = ROOT / path
        digest = preview.digest(file)
        source = file.read_text(encoding="utf-8-sig")
        imports, keys, sibling = [], [], []
        if file.suffix == ".py":
            modules, keys = python_inputs(source)
            for module in modules:
                candidate = file.with_name(module + ".py")
                if module == "compare_rust" and path == "tools/preregister-authorability.py":
                    candidate = ROOT / "tools/authoring-bench/compare_rust.py"
                if candidate.is_file():
                    imports.append(candidate.relative_to(ROOT).as_posix())
                elif module in SEF_IMPORTS:
                    sibling.append(module)
                elif module not in sys.stdlib_module_names:
                    raise ValueError(f"unreviewed import in {path}: {module}")
            pending.update(imports)
        elif file.suffix == ".ps1":
            keys = sorted(set(re.findall(r"\$env:(\w+)", source, re.I)))
        helpers[path] = {"sha256": digest, "imports": imports, "environment": keys,
                         "sef_imports": sibling}
    check_helpers(helpers)
    result.update(schema="aether.stage0.ci-inventory/v1", helpers=helpers, workflow_sha256=PIN,
                  command="python -B tools/stage0/ci_inventory.py", owner="I17",
                  unmeasured=["dynamic imports", "computed environment names", "transitive action internals"])
    return result


def support(assets):
    return {name: {"sha256": value, "suffix": Path(name).suffix.lower(),
                   "role": "consumer verifier" if name == "verify-preview.ps1"
                   else "bundled, execution unmeasured"}
            for name, value in assets.items() if Path(name).suffix.lower() in SUFFIXES}


def counts(rows):
    return dict(Counter(row["suffix"] for row in rows.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path)
    args = parser.parse_args()
    try:
        result = inventory()
        result["shipped_support"] = None
        if args.package:
            assets = preview.compare(ROOT, args.package, preview.policy(ROOT))
            result["shipped_support"] = support(assets)
            result["command"] += " --package " + str(args.package)
        print(json.dumps(result, sort_keys=True, indent=2))
    except (OSError, ValueError, SyntaxError) as error:
        sys.exit(f"CI inventory refused input: {error}")
