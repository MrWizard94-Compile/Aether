"""Observe the reviewed compiler seed and native catalog, without running either."""
from hashlib import sha256
import json
from pathlib import Path
import sys

from aeth11 import OPS, TYPES, ProfileError, inspect
from verify_primitive import SIGNATURES, verified_program

ROOT = Path(__file__).resolve().parents[2]
DRIVER_SHA256 = "36ba6339985761a99baf7a20d3f97bb97695779a8c3f9765222746794d463fb4"
VM_SHA256 = "9bb5e2065eac0abbb1dabac6e71235948635ab570c6ff5c31711fdf338a042b1"
READER_SHA256 = "01c5d6f01fa70035f05968d386b329bbf25fa032692d6a5ad7d4f7699358c6d8"
CATALOG_SHA256 = "a80141a4f65c4c3592e33d7ee71e048063cf35fd27f1ee44e1ab3aa86d34f498"
BACKEND_SHA256 = "116dc3c399f04796678d0303366f36bdaab0c5d1df768a06d39c00d31c2c37c2"
COMPILERS = {"compile": 2, "compile_bundle": 3, "compile_modules": 4}
EMITTERS = {"emit": 0, "rebuild_verify": 1, "rebuild_host": 5, "catalog": 6, "run": 7, "forge": 8, "forge_extended": 9,
            "compose": 10, "driver": 11, "seal": 12, "emit_filter": 14,
            **{"rebuild_" + name: mode for name, mode in COMPILERS.items()}}
PINS = {
    "seed/aether_seed.ae": "23ce1fa728839ec347209851625fef304f874e95b218a1f93ff50b5436c460c3",
    "seed/aether_seed.aeth": "7725d9f5bea1f4e892dba4e1f55b60bcf13dc362594f120699a5ed11985f2f51",
}
NAMES = """push_text push_whole push_truth store load move revise speak yield sum
difference product less same not join measure glyph cut render call jump_if_dim
jump push_bytes quotient remainder fuse append extent octet slice encode decode
seek number pack16 pack32 unpack16 unpack32 poke poke32 pack64""".split()
SEED_OPS = set(NAMES) - {"render"}
# Reachable weaves, root call sites, exact static instruction vocabulary.
EXPECTED = {
    "main": (1, 0, {"push_whole", "yield"}),
    "compile": (1, 0, SEED_OPS - {"call", "not"}),
    "compile_bundle": (14, 4, SEED_OPS - {"not"}),
    "compile_modules": (76, 4, SEED_OPS),
}
UNITS = {f"selfhost/native/{name}.ae": role for role, names in (
    ("main", ["main"]), ("lib", ["aeth_reader", "emit_bin", "bytes", "compiler_io", "text", "frame", "x86_64"]),
    ("test", ["test"])) for name in names}


def check_scan(scan):
    entries = scan["entrypoints"]
    if entries.keys() != EXPECTED.keys():
        raise ProfileError("unexpected seed entrypoints")
    if list(OPS[1:]) != NAMES or set(scan["opcodes"]) != SEED_OPS:
        raise ProfileError("primitive opcode table or seed coverage changed")
    for name, (count, calls, ops) in EXPECTED.items():
        row = entries[name]
        if row["opcodes"] != sorted(ops):
            raise ProfileError(f"{name} opcodes changed")
        if (row["weaves"], row["direct_call_sites"]) != (count, calls):
            raise ProfileError(f"{name} call graph changed")
    if (scan["weaves"], scan["instruction_count"], scan["max_local_slots"]) != (90, 27204, 133):
        raise ProfileError("seed dimensions changed")


def check_units(units):
    expected = [{"path": path, "role": role} for path, role in UNITS.items()]
    if units != expected:
        raise ProfileError("native units, roles or order changed")


def check_native_digest(data, expected, label):
    if sha256(data).hexdigest() != expected:
        raise ProfileError(f"native {label} digest mismatch")


def driver_commands(fragment):
    """Reconcile the reviewed command branches with their provider and result."""
    routes = {"verify": ("reader", 1, "AEV1"), "run": ("interpreter", 5, "AEG1"),
              "forge": ("caller compiler", 6, "AETH")}
    for prefix, provider, result in (("", "interpreted seed", "AETH"),
                                     ("eval", "interpreted seed", "UTF-8"),
                                     ("bootstrap", "linked seed", "AETH")):
        for op, name in enumerate(("compile", "bundle", "modules"), 2):
            command = name
            if prefix:
                command = prefix if op == 2 else f"{prefix}_{name}"
            routes[command] = (provider, op, result)
    lines = fragment.decode("utf-8").partition("      choose same op 6:")[0].splitlines()
    seen = set()
    for i, line in enumerate(lines):
        branch = line.strip()
        if not branch.startswith("choose same borrow command "):
            continue
        name = branch.removeprefix('choose same borrow command "').removesuffix('":')
        if name not in routes or i + 1 >= len(lines):
            raise ProfileError("unclassified driver command")
        if name in seen or lines[i + 1].strip() != f"revise op <- {routes[name][1]}":
            raise ProfileError("duplicate or misrouted driver command")
        seen.add(name)
    if seen != routes.keys():
        raise ProfileError("missing driver command")
    if sha256(fragment).hexdigest() != "82955e7167f7cc8921e17e25a4918e59bbad664dd15b3f90bf0a7ba0e773c885":
        raise ProfileError("driver dispatch digest mismatch")
    return {name: {"provider": provider, "operation": op, "stdout": result}
            for name, (provider, op, result) in routes.items()}


def native_entries():
    # Selectors belong to two different build interfaces. In particular
    # compiler input is source, whereas its rebuilder consumes seed AETH.
    rows = {}
    for name, source, result, owner in (
        ("verify", "AETH", "AEV1", "I04"),
        ("compile", "UTF-8 source", "candidate AETH", "I07"),
        ("compile_bundle", "UTF-8 bundle", "candidate AETH", "I07"),
        ("compile_modules", "UTF-8 catalog", "candidate AETH", "I07"),
        ("emit_filter", "primitive filter AETH", "native stream filter", "I09"),
        ("emit", "AETH", "AEG1 guest image", "I09"),
        ("forge_extended", "u32 length, compiler AETH, entry byte, source", "verified AETH", "I07"),
        ("forge", "u32 length, compiler AETH, entry byte, source", "verified AETH", "I07"),
        ("compose", "reader, VM, seed source and driver fragment", "driver source", "I11"),
        ("seal", "seed and compiled driver shell", "driver AETH candidate", "I11"),
        ("driver", "command line and binary payload", "AEV1, AEG1, verified AETH or UTF-8 result", "I10"),
        ("run", "primitive AETH", "AEG1", "I07"),
        ("catalog", "ordered backend sources", "UTF-8 catalog", "I11"),
        ("rebuild_host", "selector and verified tool AETH", "native tool", "I11"),
        ("rebuild_verify", "reader AETH", "verifier image", "I11"),
        *((f"rebuild_{key}", "seed AETH", f"{key} image", "I11") for key in COMPILERS),
    ):
        route = "compiler" if name in COMPILERS else "linker" if name in EMITTERS else "verifier"
        rows[name] = {"build_export": route + "_{platform}", "owner": owner,
                      "selector": COMPILERS.get(name, EMITTERS.get(name)), "stdin": source, "stdout": result}
    return rows


OPERANDS = {1: "u32 length + UTF-8", 2: "i64", 3: "u8 boolean",
            **{i: "u16 slot" for i in range(4, 8)}, 21: "u16 target + u8 arity",
            22: "u32 offset", 23: "u32 offset", 24: "u32 length + bytes"}
SPECIAL = {4: "slot type -> ()", 5: "() -> slot type", 6: "() -> moved slot type",
           7: "slot type -> ()", 9: "declared result -> return", 14: "T T -> Truth",
           20: "Text|Whole|Truth -> Text", 21: "callee parameters -> callee result",
           22: "Truth -> ()", 23: "() -> ()"}


# Each positive case is checked against the actual decoded guest, then
# executed on the host. A case is a witness, not unrestricted support.
NATIVE_CASES = {
    "binary_layout": (2, 4, 5, 6, 7, 9, 14, 21, 22, 24, 27, 28, 29, 30, 36, 38, 39, 40, 41),
    "truth_literal": (3,),
    "slice_bounds": (11, 31, 42),
    "content_equality": (15, 37),
    "arith": (10, 12, 25, 26),
    "fib_iter": (13, 23),
}
CHECKED_TEXT = {1, 16, 17, 18, 19, 20, 32, 33, 34, 35}
REFUSED = (1, 8, 16, 17, 18, 19, 20, 32, 33, 34, 35)


def native_cases(cases, refused):
    ids = [i for group in cases.values() for i in group] + list(refused)
    if sorted(ids) != list(range(1, 43)) or not all(cases):
        raise ProfileError("missing or duplicate native classification")
    return {i: case for case, group in cases.items() for i in group}


# Every instruction can exhaust fuel. Stack signatures are verified before
# dispatch; these are the additional per-operation failure conditions.
FAULTS = {
    **{i: "no additional fault after typed verification" for i in (13, 15, 17, 29)},
    **{i: "out-of-range index returns -1" for i in (18, 30)},
    1: "UTF-8, literal extent, live payload", 2: "truncated signed Whole",
    3: "noncanonical Truth", 4: "local index or repeated initialization",
    5: "local index, unavailable value or live payload", 6: "local index or unavailable value",
    7: "local index, unavailable or immutable value", 8: "work, diagnostic or live limit",
    9: "wrong result type or non-singleton stack",
    **{i: "signed Whole overflow" for i in (10, 11, 12)},
    14: "unequal operand types or work limit", 20: "unrenderable type or live limit",
    21: "incomplete call, target, arity, argument types or frame limit",
    22: "bad instruction boundary or missing fallthrough", 23: "bad instruction boundary",
    24: "literal extent or live payload", 25: "zero divisor or signed quotient overflow",
    26: "zero divisor or signed quotient overflow", 28: "bad octet, work, value or live limit",
    33: "invalid UTF-8, work or live limit", 34: "work limit",
    35: "noncanonical decimal or Whole overflow",
    **{i: "work, value or live limit" for i in (16, 27)},
    **{i: "work or live limit" for i in (19, 31, 32)},
    **{i: "unsigned width or live limit" for i in (36, 37)},
    **{i: "index or width outside value" for i in (38, 39)},
    **{i: "index, unsigned width, work or live limit" for i in (40, 41)},
    42: "live limit",
}


def operation(i, name, entries, cases):
    if i in SIGNATURES:
        stack = " -> ".join(" ".join(TYPES[t] for t in side) or "()" for side in SIGNATURES[i])
    else:
        stack = SPECIAL[i]
    test = ("test_compile_and_execute_direct_native_x86_64_binaries" if i in cases
            else "test_isolated_unsupported_operations")
    return {"id": i, "name": name, "operands_le": OPERANDS.get(i, "none"), "stack": stack,
            "entries": sorted(k for k, row in entries.items() if name in row["opcodes"]),
            "native_support": "fixture" if i in cases else "refused",
            "guest_output_fixture": "test_c99_vm.C99VmTests.test_native_guest_output" if i == 8 else None,
            "checked_text_fixture": ("test_c99_vm.C99VmTests.test_native_whole_report_transport"
                                     if i in CHECKED_TEXT else None),
            "native_fixture": f"test_native_aether.NativeCompilerTests.{test}/{cases.get(i, name)}",
            "fault_contract": FAULTS[i],
            "fixture": "test_stage0.SeedInventory.test_render_witness" if i == 20 else None}


def inventory(overrides=None):
    hashes = {}

    def read(path):
        if overrides and path in overrides:
            data = overrides[path]
        else:
            with (ROOT / path).open("rb") as stream:
                data = stream.read(1_000_001)
        if len(data) > 1_000_000:
            raise ProfileError(f"{path} exceeds observer limit")
        hashes[path] = sha256(data).hexdigest()
        if path in PINS and hashes[path] != PINS[path]:
            raise ProfileError(f"{path} digest mismatch")
        return data

    source = read("seed/aether_seed.ae")
    data = read("seed/aether_seed.aeth")
    scan = inspect(data)
    check_scan(scan)
    weaves, names, count = verified_program(data)
    if count != scan["instruction_count"]:
        raise ProfileError("typed instruction count mismatch")
    for name, row in scan["entrypoints"].items():
        weave = weaves[names[name]]
        row.update(parameters=weave.parameters, result=weave.result)
    project = json.loads(read("native-compiler.project.json"))
    check_units(project.get("units") if isinstance(project, dict) else None)
    from aether_zero import frame_modules_catalog
    sources = []
    for path, role in UNITS.items():
        content = read(path)
        if role != "test":
            sources.append((path, role, content.decode("utf-8")))
    catalog = frame_modules_catalog(sources[0][0], sources)
    check_native_digest(catalog, CATALOG_SHA256, "catalog")
    read("tools/stage0/build_verifier.py")
    read("tools/stage0/aether_zero.py")
    for module in ("seed_inventory", "aeth11", "verify_primitive", "forge_primitive"):
        read(f"tools/stage0/{module}.py")
    cases = native_cases(NATIVE_CASES, REFUSED)
    read("tools/stage0/test_native_aether.py")
    read("tools/stage0/seed_workloads.py")
    read("selfhost/primitive_reader.ae")
    read("selfhost/primitive_vm.ae")
    commands = driver_commands(read("selfhost/primitive_driver.ae.in"))
    read("tools/stage0/test_c99_vm.py")
    return {"schema": "aether.stage0.seed-inventory/v1", "sha256": hashes,
            "command": "python -B tools/stage0/seed_inventory.py", "scan": scan,
            "source_bytes": len(source), "artifact_bytes": len(data), "units": UNITS,
            "providers": {"structural_cross_check": "primitive_reader.scan_primitive",
                          "typed_cross_check": "primitive_reader.verify_primitive",
                          "verification": "verify_primitive.verified_program",
                          "execution": "forge_primitive.execute"},
            "driver_artifact_sha256": DRIVER_SHA256,
            "vm_artifact_sha256": VM_SHA256,
            "reader_artifact_sha256": READER_SHA256,
            "native_bootstrap": {
                "driver_commands": commands,
                "build": "python -B tools/stage0/build_verifier.py --vm VM --platform PLATFORM --entry ENTRY --output NEW_FILE",
                "test": "test_c99_vm.C99VmTests.test_native_seed_compilers",
                "platforms": ["linux", "windows"], "architecture": "x86_64",
                "source_order": [path for path, _, _ in sources],
                "catalog_bytes": len(catalog), "catalog_sha256": CATALOG_SHA256,
                "expected_backend_sha256": BACKEND_SHA256, "entries": native_entries()},
            "operations": [operation(i, name, scan["entrypoints"], cases)
                           for i, name in enumerate(NAMES, 1)],
            "workloads": "python -B tools/stage0/seed_workloads.py --allocations",
            "unmeasured": ["native allocator footprint", "physical copy bytes", "host peak RSS"]}


if __name__ == "__main__":
    try:
        print(json.dumps(inventory(), indent=2, sort_keys=True))
    except (OSError, ValueError, RecursionError) as error:
        sys.exit(f"Seed inventory refused input: {error}")
