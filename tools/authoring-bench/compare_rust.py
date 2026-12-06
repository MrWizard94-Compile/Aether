#!/usr/bin/env python3
"""Compare a fixed, scripted Aether edit with a semantically matched Rust reference."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import run as aether

RUST_FIXTURE = Path(__file__).with_name("nested-edit.rs")
MODES = (0, 1, 2)
EXPECTED = (7, 1, 3)
CASES = {
    "intended_edit": ("pass", EXPECTED),
    "wrong_sibling": ("wrong_behavior", (1, 7, 3)),
    "no_edit": ("wrong_behavior", (1, 1, 3)),
    "collateral_edit": ("unintended_edit", EXPECTED),
    "invalid_source": ("compile_rejected", None),
}

COORDINATED = {
    "intended_edit": ("pass", (7, 8, 9)),
    "helper_only": ("compile_rejected", None),
    "caller_only": ("compile_rejected", None),
    "no_edit": ("wrong_behavior", (3, 4, 5)),
    "wrong_argument": ("wrong_behavior", (8, 9, 10)),
}
COORDINATED_INSTRUCTION = (
    "Give offset_value a second Whole/integer parameter named offset, use it "
    "in place of the fixed 3, and pass 7 from select. Leave the remaining code unchanged."
)


def change_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"expected one occurrence of {old!r}")
    return source.replace(old, new, 1)


def aether_variants(source):
    target_line = "  choose same mode 0:\n    revise value <- 1\n"
    correct = change_once(source, target_line, target_line.replace("<- 1", "<- 7"))
    sibling = change_once(source, "  otherwise:\n    revise value <- 1\n",
                          "  otherwise:\n    revise value <- 7\n")
    collateral = change_once(correct, "  bind mutable value <- 3\n",
                             "  bind mutable value <- 4\n")
    return dict(zip(CASES, (correct, sibling, source, collateral,
                            correct + "unexpected command\n")))


def rust_variants(source):
    target = "    if mode == 0 {\n        value = 1;\n"
    correct = change_once(source, target, target.replace("= 1;", "= 7;"))
    sibling = "    } else if mode == 1 {\n        value = 1;\n"
    wrong = change_once(source, sibling, sibling.replace("= 1;", "= 7;"))
    collateral = change_once(correct, "    let mut value = 3;\n",
                             "    let mut value = 1 + 2;\n")
    return dict(zip(CASES, (correct, wrong, source, collateral,
                            correct + "unexpected command\n")))


def coordinated_variants(source, signature, body, call, wrong_call):
    helper = change_once(change_once(source, *signature), *body)
    correct = change_once(helper, *call)
    caller = change_once(source, *call)
    wrong = change_once(helper, call[0], wrong_call)
    return dict(zip(COORDINATED, (correct, helper, caller, source, wrong)))


def outcome(values, intended_only, expected):
    if values is None:
        return "compile_rejected"
    if tuple(values) != expected:
        return "wrong_behavior"
    return "pass" if intended_only else "unintended_edit"


def run_aether(binary, root, candidate, expected):
    aether.write_source(root, "candidate.ae", candidate)
    checked = aether.run(binary, root, "check", "candidate.ae", check=False)
    if checked.returncode != 0:
        rejected = aether.run(binary, root, "compile", "candidate.ae", "--output",
                              "rejected.aeth", check=False)
        if rejected.returncode == 0 or (root / "rejected.aeth").exists():
            raise RuntimeError("rejected Aether source produced an artifact")
        return None, False
    canonical = aether.structure(binary, root, "candidate.ae")["canonicalSource"]
    # Probe each selector mode independently, not only the packed result in main.
    head, separator, _ = candidate.partition("\nweave main [] -> Whole:\n")
    if not separator:
        raise ValueError("Aether fixture entry point not found")
    values = []
    for mode in MODES:
        source = head + separator + f"  yield call select {mode}\n"
        aether.write_source(root, "probe.ae", source)
        artifact = f"probe-{mode}.aeth"
        aether.run(binary, root, "compile", "probe.ae", "--output", artifact)
        output = aether.run(binary, root, "run", artifact).stdout.strip()
        _, found, value = output.rpartition("exited with ")
        if not found:
            raise RuntimeError("Aether run did not report the program result")
        values.append(int(value))
    return values, canonical == expected


def run_process(args, root, env):
    return subprocess.run(args, cwd=root, env=env, capture_output=True,
                          text=True, encoding="utf-8", timeout=30, check=False)


def run_rust(rustc, linker, root, candidate, expected):
    source = root / "candidate.rs"
    source.write_bytes(candidate.encode("utf-8"))
    binary = root / "candidate-bin"
    # Compiler/linker get fixed system tools and a disposable temp path only.
    build_env = {"PATH": "/usr/bin:/bin", "TMPDIR": str(root)}
    args = [str(rustc), "--edition=2021", "-D", "warnings",
            "-C", f"linker={linker}", str(source), "-o", str(binary)]
    result = run_process(args, root, build_env)
    if result.returncode != 0:
        if binary.exists():
            raise RuntimeError("rejected Rust source produced an executable")
        return None, False
    values = []
    for mode in MODES:
        result = run_process([str(binary), str(mode)], root, {})
        if result.returncode != 0 or result.stderr:
            raise RuntimeError(f"Rust probe for mode {mode} failed: {result.stderr.strip()}")
        values.append(int(result.stdout.strip()))
    return values, source.read_bytes() == expected.encode("utf-8")


def editable(value):
    if isinstance(value, dict):
        return {k: editable(v) for k, v in value.items() if k not in {"id", "span"}}
    if isinstance(value, list):
        return [editable(entry) for entry in value]
    return value


def preflight_coordinated_packet(binary, root, source, expected):
    """Prove the structured writer can apply the paired task as one edit."""
    aether.write_source(root, "input.ae", source)
    doc = aether.structure(binary, root, "input.ae")
    weaves = {node["name"]: node for node in doc["program"]["weaves"]}
    helper = editable(weaves["offset_value"])
    selector = editable(weaves["select"])
    helper["parameters"].append(
        {"kind": "Parameter", "name": "offset", "mode": "own", "type": "Whole"}
    )
    helper["body"][0]["value"]["right"] = {"kind": "Name", "name": "offset"}
    selector["body"][0]["value"]["arguments"].append({"kind": "Whole", "value": 7})
    packet = {
        "protocol": "aether.edit/v8", "schema": doc["schema"],
        "baseSource": doc["canonicalSource"],
        "operations": [
            {"op": "replace", "target": weaves[node["name"]]["id"], "declaration": node}
            for node in (helper, selector)
        ],
    }
    aether.apply_packet(binary, root, packet)
    candidate = (root / "candidate.ae").read_text(encoding="utf-8")
    values, preserved = run_aether(binary, root, candidate, expected)
    if values != [7, 8, 9] or not preserved or (root / "input.ae").read_bytes() != source.encode():
        raise RuntimeError("paired structured edit did not preserve the rest of the program")
    return {"case": "aether_coordinated_packet", "outcome": "pass", "aether_results": values}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aether", type=Path, required=True, help="Path to the built Aether CLI")
    parser.add_argument("--rustc", type=Path, required=True, help="Path to standalone Rust 1.88.0")
    parser.add_argument("--linker", type=Path, default=Path("/usr/bin/cc"))
    args = parser.parse_args()
    if not sys.platform.startswith("linux"):
        parser.error("the Rust reference runner currently supports Linux")
    aether_binary = args.aether.resolve(strict=True)
    rustc, linker = (path.resolve(strict=True) for path in (args.rustc, args.linker))
    with tempfile.TemporaryDirectory(prefix="aether-rust-reference-") as folder:
        root = Path(folder)
        version = run_process([str(rustc), "--version"], root, {})
        if version.returncode != 0 or not version.stdout.startswith("rustc 1.88.0 "):
            parser.error("Rust reference requires standalone rustc 1.88.0")
        aether_source = aether.FIXTURE.read_text(encoding="utf-8")
        rust_source = RUST_FIXTURE.read_text(encoding="utf-8")
        aether_coordinated = aether.FIXTURE.with_name("coordinated-edit.ae").read_text(encoding="utf-8")
        rust_coordinated = RUST_FIXTURE.with_name("coordinated-edit.rs").read_text(encoding="utf-8")
        coordinated_ae_cases = coordinated_variants(
            aether_coordinated, ("[value: Whole]", "[value: Whole, offset: Whole]"),
            ("sum value 3", "sum value offset"),
            ("call offset_value mode", "call offset_value mode 7"), "call offset_value mode 8",
        )
        coordinated_rs_cases = coordinated_variants(
            rust_coordinated, ("offset_value(value: i32)", "offset_value(value: i32, offset: i32)"),
            ("value + 3", "value + offset"),
            ("offset_value(mode)", "offset_value(mode, 7)"), "offset_value(mode, 8)",
        )
        families = (
            ("branch_edit", aether.INSTRUCTION, aether_source, rust_source,
             aether_variants(aether_source), rust_variants(rust_source), CASES),
            ("coordinated_edit", COORDINATED_INSTRUCTION, aether_coordinated, rust_coordinated,
             coordinated_ae_cases, coordinated_rs_cases, COORDINATED),
        )
        reports = []
        for name, instruction, ae_source, rs_source, ae_cases, rs_cases, controls in families:
            intended = controls["intended_edit"][1]
            rows = []
            for case, (expected_outcome, expected_values) in controls.items():
                case_root = root / name / case
                case_root.mkdir(parents=True)
                ae, ae_preserved = run_aether(aether_binary, case_root, ae_cases[case],
                                               ae_cases["intended_edit"])
                rs, rs_preserved = run_rust(rustc, linker, case_root, rs_cases[case],
                                            rs_cases["intended_edit"])
                expected = list(expected_values) if expected_values is not None else None
                if (ae != expected or rs != expected
                        or outcome(ae, ae_preserved, intended) != expected_outcome
                        or outcome(rs, rs_preserved, intended) != expected_outcome):
                    raise RuntimeError(
                        f"unmatched {name}/{case}: Aether={ae}, Rust={rs}; expected={expected}"
                    )
                rows.append({"case": case, "outcome": expected_outcome,
                             "aether_results": ae, "rust_results": rs})
            reports.append({
                "task": name, "instruction": instruction, "cases": rows,
                "aether_fixture_sha256": aether.digest(ae_source.encode()),
                "rust_fixture_sha256": aether.digest(rs_source.encode()),
            })
        case_root = root / "coordinated_packet"
        case_root.mkdir()
        coordinated_packet = preflight_coordinated_packet(
            aether_binary, case_root, aether_coordinated, coordinated_ae_cases["intended_edit"]
        )
    print(json.dumps({
        "schema": "aether.rust-reference-mechanics/v1",
        "mode": "scripted_no_model", "rustc": version.stdout.strip(),
        "mode_inputs": MODES, "tasks": reports,
        "aether_writer_preflight": coordinated_packet,
    }, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
