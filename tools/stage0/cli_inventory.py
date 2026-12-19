"""I01 static observation of the reviewed Rust CLI. Never invoke a command."""
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
MAIN = "apps/aether-cli/src/main.rs"
CORE = "crates/aether-core/src/lib.rs"
BENCH = "apps/aether-cli/src/bench_runner.rs"
# A narrow observer, not a Rust parser. Require review for syntax or routing
# changes outside the patterns below, including changes to shared match arms.
DISPATCH_SHA = "786f6f5a5c5777db30c317b84ca8b49115b0e7df2efa85f482c59ec1e1ea01c5"
GROUPS = {"native", "pkg", "registry", "project", "workspace"}
# Independently reviewed command -> required direct calls in its arm.
HANDLERS = {
    "check": "check", "structure": "structure", "inspect-statement": "inspect_statement_json",
    "apply-edit": "apply_edit", "compile": "compile", "native probe": "native_probe",
    "pkg pack": "package_pack", "pkg verify": "package_verify", "pkg publish": "package_publish",
    "pkg install": "package_install_bundle package_install_cache",
    "pkg verify-cache": "package_verify_cache",
    "registry verify-cache": "registry_verify_cache", "registry pin-local": "registry_pin_local",
    "registry trust-key": "registry_trust_key", "registry trust-root": "registry_trust_root",
    "registry certify-ed25519-key": "registry_certify_ed25519_key",
    "registry pin-local-signed": "registry_pin_local_signed",
    "registry fetch-signed": "registry_fetch_signed", "registry revoke-key": "revoke_trust_key",
    "registry rotate-key": "rotate_trust_key", "registry set-key-validity": "set_trust_key_validity",
    "registry issue-x509-lite": "issue_x509_lite_certificate",
    "registry store-x509-lite": "store_x509_lite_certificate",
    "registry verify-x509-lite-store": "verify_x509_lite_store",
    "forge": "forge", "forge-bundle": "forge_bundle", "forge-modules": "forge_modules",
    "run": "execute_artifact", "test": "test_runner::run_tests_with_grants", "format": "format_file",
    "project transaction-plan": "aether_core::plan_project_transaction",
    "project transaction-candidate": "aether_core::prepare_project_transaction_candidate",
    "project inspect-call": "aether_core::inspect_project_call",
    "project rename-review": "aether_core::prepare_project_weave_rename_review",
    "project rename-candidate": "aether_core::prepare_project_weave_rename_candidate",
    "project rename-record-candidate": "aether_core::prepare_project_record_rename_candidate",
    "project rename-plan": "aether_core::plan_project_weave_rename",
    "project rename-record-plan": "aether_core::plan_project_record_rename",
    "project verify": "project_verify", "project format": "project_format",
    "project lock": "project_lock", "project build": "project_build", "project test": "project_test",
    "workspace verify": "workspace_verify", "workspace lock": "workspace_lock",
    "workspace structure": "workspace_package_structure",
    "workspace source-line": "workspace_source_line workspace_source_statement",
    "workspace edit-lines": "workspace_edit_lines", "workspace edit-line": "workspace_edit_line",
    "workspace build": "workspace_build", "version": "println!", "bench": "bench_runner::execute",
    "lsp": "lsp::run",
}
# First provider boundary only. Explicit recovery is a separate user choice.
MODES = {
    "check": {"default": "compile_product_checked", "--bootstrap": "compile_source"},
    "structure": {"default": "product_structure_json", "--bootstrap": "structural_document_json"},
    "format": {"default": "format_source_product", "--bootstrap": "format_source"},
    "compile": {
        "default": "compile_product_checked", "--bootstrap": "compile_to_bytecode",
        "--native-c": "lower_verified_aeth_to_c", "--native-object": "lower_verified_aeth_to_native_object",
        "--native-llvm-ir": "lower_verified_aeth_to_llvm_ir",
        "--native-llvm-object": "lower_verified_aeth_to_llvm_object",
        "--native-exe": "lower_verified_aeth_to_native_exe",
        "--native-exe --target": "lower_verified_aeth_to_native_exe_for_target",
    },
    "run": {"pure": "run_bytecode", "granted": "run_bytecode_with_grants"},
    "forge": {"default": "forge_bytecode"}, "forge-bundle": {"default": "forge_bundle_bytecode"},
    "forge-modules": {"default": "forge_modules_bytecode"},
    "project build": {"default": "compile_project_modules"},
    "project verify": {"output units": "compile_product_bytecode"},
    "project test": {"default": "run_project_tests_with_grants"},
    "project format": {"default": "format_project", "--bootstrap": "format_project"},
    "workspace build": {"default": "compile_workspace_package"},
    "native probe": {"default": "require_hermetic_native_toolchain"},
}


def function(source, name):
    found = re.findall(r"^(?:pub )?fn " + name + r"\(.*?^\}", source, re.M | re.S)
    if len(found) != 1:
        raise ValueError(f"expected one function {name}")
    return found[0]


def exact(label, actual, expected):
    if sorted(actual) != sorted(expected):
        raise ValueError(f"{label} mismatch: missing {sorted(set(expected) - set(actual))}, "
                         f"extra {sorted(set(actual) - set(expected))}, check duplicates")


def arms(body, indent):
    pattern = r'^' + ' ' * indent + r'((?:action @ \()?"[a-z0-9-]+"(?: \| "[a-z0-9-]+")*\)?|_|other) =>'
    matches = list(re.finditer(pattern, body, re.M))
    if not matches or matches[-1][1] not in ("_", "other"):
        raise ValueError("missing dispatch default")
    for match, following in zip(matches, matches[1:]):
        for name in re.findall(r'"([^"]+)"', match[1]):
            yield name, body[match.end():following.start()]


def require_call(body, symbol):
    if not re.search(r"\b" + re.escape(symbol) + r"\(", body):
        raise ValueError(f"missing handler {symbol}")


def checked_product(core):
    # Review the complete decision including the error-only arms. Merely
    # finding a seed call cannot rule out substituting bootstrap output.
    functions = ("compile_product_checked", "framed_product_input", "present_checked_result",
                 "choose_checked_rejection", "choose_seed_only_failure")
    decision = "\n".join(function(core, name) for name in functions)
    reviewed = "829da5a28d33eca96f997c3059c1dcd7b20fe292d72c45780dac761fe22dd969"
    if sha256(decision.encode()).hexdigest() != reviewed:
        raise ValueError("unreviewed checked product decision")
    return {"consumers": ["check", "compile"], "mode": "default",
            "ordinary_source": {"output": "compile_product_bytecode", "veto": "compile_source",
                                "on_either_error": "reject", "bootstrap_output_fallback": False},
            "framed_input": {"output": "compile_product_bytecode", "bypasses": "present_checked_result"},
            "reviewed_functions": list(functions)}


def observe(source, bench, core):
    dispatch = function(source, "dispatch")
    require_call(dispatch, "help_response")
    aliases = {}
    for name, expected in (("is_help_command", ["help", "-h", "--help"]),
                           ("is_help_flag", ["-h", "--help"])):
        values = re.findall(r'"([^"]+)"', function(source, name))
        exact(name, values, expected)
        aliases[name] = sorted(values)
    rows = []
    for name, body in arms(dispatch, 8):
        if name in GROUPS:
            rows.extend((name + " " + sub, arm) for sub, arm in arms(body, 16))
        else:
            rows.append((name, body))
    exact("dispatch", [name for name, _ in rows], HANDLERS)
    for name, body in rows:
        for handler in HANDLERS[name].split():
            require_call(body, handler)
    legacy = {"check": ["first", "extra"], "structure": ["first", "extra"],
              "format": ["first", "flag"], "project format": ["flag"]}
    by_name = dict(rows)
    for name, positions in legacy.items():
        body = by_name[name]
        if name in ("check", "structure"):
            require_call(body, "parse_product_default_source_flag")
            body = function(source, "parse_product_default_source_flag")
        comparisons = re.findall(r'(first|extra|flag) == "--product"', body)
        exact(name + " legacy --product", comparisons, positions)
    if sha256(dispatch.encode()).hexdigest() != DISPATCH_SHA:
        raise ValueError("unreviewed dispatcher change")
    routes = {name: {"handlers": handlers.split(), "providers": MODES.get(name)}
              for name, handlers in HANDLERS.items()}
    routes["help"] = {"handlers": ["help_response"], "providers": None}
    for name, modes in MODES.items():
        body = function(source, HANDLERS[name])
        for provider in modes.values():
            require_call(body, provider)
    flags = {flag for mode in MODES["compile"] for flag in mode.split() if flag.startswith("--")}
    exact("compile options", re.findall(r'extra == "([^"]+)"', function(source, "parse_compile_arguments")), flags)
    selections = re.findall(r'selection == "([^"]+)"', function(bench, "parse_arguments"))
    exact("bench modes", selections, ["--list", "compare"])
    usage = function(source, "usage_text")
    lines = [line.strip() for item in re.findall(r'^        (".*"),$', usage, re.M)
             for line in json.loads(item).splitlines() if line.strip().startswith("aether ")]
    documented = set()
    for line in lines:
        words = line.split()[1:]
        if words[0] != "<command>":
            documented.add(" ".join(words[:2]) if words[0] in GROUPS else words[0])
    exact("usage", documented, routes)
    for command in legacy:
        if not any(line.startswith("aether " + command + " ") and "--product" in line for line in lines):
            raise ValueError(f"undocumented legacy option: {command}")
    for prefix, tokens in (("compile", flags), ("bench", selections)):
        text = " ".join(line for line in lines if line.startswith("aether " + prefix + " "))
        words = set(re.findall(r"[a-z-]+", text))
        exact(prefix + " documented modes", words.intersection(tokens), tokens)
    return {"schema": "aether.stage0.cli-inventory/v1", "routes": routes, "help": aliases,
            "legacy_product_noop": sorted(legacy), "checked_product": checked_product(core),
            "bench_modes": sorted(selections), "host": "Rust",
            "unmeasured": ["transitive providers", "automatic fallback", "runtime coverage"]}


NATIVE = "crates/aether-core/src/native.rs"
TOOL_ENV = ["AETHER_NATIVE_HERMETIC", "AETHER_CC", "AETHER_CLANG", "AETHER_LLC",
            "AETHER_NATIVE_TARGET"]
TARGETS = ["x86_64-pc-windows-msvc", "x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu",
           "x86_64-apple-darwin", "aarch64-apple-darwin"]
# Scope includes the best-effort pilot and execution of the linked program.
# Check commands by enclosing function, including duplicate invocation sites.
PROCESS_SITES = {
    "find_host_c_compiler": ["candidate"],
    "find_host_llvm_object_tool": ["candidate"],
    "find_named_tool": ["candidate"],
    "lower_verified_aeth_to_llvm_object": ["&tool", "&tool"],
    "lower_verified_aeth_to_native_object": ["&cc"],
    "lower_verified_aeth_to_native_exe": ["&cc"],
    "lower_verified_aeth_to_native_exe_for_target": ["&cc"],
    "native_host_cc_dual_exec": ["&cc", "&cc"],
    "command_for_linked_executable": ["linked_executable_invoke_path(exe_path)"],
}


def native_tools(source):
    production, boundary, _ = source.partition("#[cfg(test)]\nmod tests {")
    if not boundary:
        raise ValueError("native test boundary changed")
    selectors = {}
    for name, symbol, expected in (
        ("host_c", "find_host_c_compiler", ["cc", "clang", "gcc", "clang.exe", "gcc.exe"]),
        ("host_llvm", "find_host_llvm_object_tool", ["clang", "clang.exe", "llc", "llc.exe"]),
    ):
        match = re.search(r"for candidate in (\[.*?\]) \{", function(production, symbol))
        if not match or json.loads(match[1]) != expected:
            raise ValueError(f"{name} order changed")
        selectors[name] = expected
    targets = re.findall(r'"([^"]+)"', function(production, "native_supported_target_triples"))
    exact("target matrix", targets, TARGETS)
    environment = re.findall(r'env::var\("([^"]+)"\)', production)
    exact("native environment", environment, TOOL_ENV + ["AETHER_CC"])
    pattern = r"^[^/\n]*?Command::new\((.*)\);?$"
    for symbol, commands in PROCESS_SITES.items():
        if re.findall(pattern, function(production, symbol), re.M) != commands:
            raise ValueError(f"native process sites changed in {symbol}")
    if len(re.findall(pattern, production, re.M)) != sum(map(len, PROCESS_SITES.values())):
        raise ValueError("unclassified native process sites")
    # A new helper or error branch may select another provider without adding
    # a Command site. Review the entire production module before changing the pin.
    reviewed = "03a76571df56a49de59c27942f994ee5957c7e229db66d4ae4a8b559a2e01f9f"
    if sha256(production.encode()).hexdigest() != reviewed:
        raise ValueError("unreviewed native policy change")
    return {
        "selectors": selectors, "targets": targets, "process_sites": PROCESS_SITES,
        "discovery": "first candidate whose --version succeeds via OS executable search",
        "probe": {
            "environment": TOOL_ENV, "empty_is_unset": True,
            "defaults": {"cc": "host_c", "clang": ["clang", "clang.exe"],
                         "llc": ["llc", "llc.exe"], "target": "default_host_target_triple"},
            "configured_names_checked": False, "hermetic_values": ["1", "true (case insensitive)"],
            "missing_cc_in_hermetic_mode": "AE-NATIVE-006",
        },
        "consumers": {
            "c_source": {"option": "--native-c", "external_tools": []},
            "llvm_ir": {"option": "--native-llvm-ir", "external_tools": []},
            "c_object": {"option": "--native-object", "selector": "host_c",
                         "missing": "AE-NATIVE-004", "overrides": []},
            "llvm_object": {"option": "--native-llvm-object", "selector": "host_llvm",
                            "missing": "AE-NATIVE-004", "overrides": []},
            "host_exe": {"option": "--native-exe", "selector": "host_c", "overrides": [],
                         "explicit_host_target": "same route", "missing": "AE-NATIVE-004",
                         "execute_linked_output": True},
            "cross_exe": {"option": "--native-exe --target", "missing": "AE-NATIVE-007",
                          "precedence": ["AETHER_CC", "clang", "clang.exe", "host_c"],
                          "same_driver_attempts": ["--target=<triple>", "-target <triple>"],
                          "execute_linked_output": False},
            "pilot": {"api": "native_host_cc_dual_exec", "selector": "host_c",
                      "missing": "cc_available=false", "overrides": []},
        },
        "evidence": "test_stage0.NativeToolInventory", "owner": "I09",
        "replacement": "Aether native host lowering and direct image emission",
        "last_supported_version": None, "unmeasured": ["driver subprocesses", "implicit SDK and libraries"],
    }


def inventory():
    hashes = {}

    def read(path):
        with (ROOT / path).open("rb") as stream:
            data = stream.read(1_000_001)
        if len(data) > 1_000_000:
            raise ValueError(f"observer limit exceeded: {path}")
        hashes[path] = sha256(data).hexdigest()
        return data.decode("utf-8").replace("\r\n", "\n")

    report = observe(read(MAIN), read(BENCH), read(CORE))
    report["native_tools"] = native_tools(read(NATIVE))
    read("tools/stage0/cli_inventory.py")
    report.update(sha256=hashes, command="python -B tools/stage0/cli_inventory.py")
    return report


if __name__ == "__main__":
    try:
        print(json.dumps(inventory(), sort_keys=True, indent=2))
    except (OSError, ValueError) as error:
        sys.exit(f"CLI inventory refused input: {error}")
