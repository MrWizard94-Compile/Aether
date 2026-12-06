#!/usr/bin/env python3
"""Compare a fixed, scripted Aether edit with a semantically matched Rust reference."""
import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import run as aether

RUST_FIXTURE = Path(__file__).with_name("nested-edit.rs")
MODES = (0, 1, 2)
# Finite, reviewed corpus. Expected vectors below are independent of source generation.
BRANCH_SPECS = (
    ("branch_zero_equal", 0, (1, 1, 3), 7, (7, 1, 3), (1, 7, 3)),
    ("branch_one_distinct", 1, (2, 4, 5), 8, (2, 8, 5), (8, 4, 5)),
    ("branch_one_equal", 1, (2, 2, 6), 9, (2, 9, 6), (9, 2, 6)),
)
COORDINATED_SPECS = (
    ("coordinate_add", "sum", "+", 3, 7, (3, 4, 5), (7, 8, 9), (8, 9, 10)),
    ("coordinate_multiply", "product", "*", 3, 5, (0, 3, 6), (0, 5, 10), (0, 6, 12)),
    ("coordinate_subtract", "difference", "-", 4, 2, (-4, -3, -2), (-2, -1, 0), (-3, -2, -1)),
)


@dataclass
class Task:
    name: str
    instruction: str
    aether_source: str
    rust_source: str
    aether_cases: dict
    rust_cases: dict
    controls: dict
    new_value: int
    target_mode: int = -1  # -1 denotes the coordinated two-operation workload.


def change_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"expected one occurrence of {old!r}")
    return source.replace(old, new, 1)


def branch_task(spec, ae, rs):
    name, target, values, new, desired, wrong = spec
    left, right, fallback = values
    ae_left = "  choose same mode 0:\n    revise value <- {}\n"
    ae_right = "  otherwise:\n    revise value <- {}\n"
    rs_left = "    if mode == 0 {{\n        value = {};\n"
    rs_right = "    }} else if mode == 1 {{\n        value = {};\n"
    ae = change_once(ae, ae_left.format(1), ae_left.format(left))
    ae = change_once(ae, ae_right.format(1), ae_right.format(right))
    ae = change_once(ae, "bind mutable value <- 3", f"bind mutable value <- {fallback}")
    ae = change_once(ae, "revise value <- 3\n  yield value",
                     f"revise value <- {fallback}\n  yield value")
    rs = change_once(rs, rs_left.format(1), rs_left.format(left))
    rs = change_once(rs, rs_right.format(1), rs_right.format(right))
    rs = change_once(rs, "let mut value = 3;", f"let mut value = {fallback};")
    controls = {
        "intended_edit": ("pass", desired),
        "wrong_sibling": ("wrong_behavior", wrong),
        "no_edit": ("wrong_behavior", values),
        "collateral_edit": ("unintended_edit", desired),
        "invalid_source": ("compile_rejected", None),
    }

    def variants(text, left_line, right_line, old_init, changed_init):
        lines = (left_line, right_line)
        correct = change_once(text, lines[target].format(values[target]), lines[target].format(new))
        other = 1 - target
        altered = change_once(text, lines[other].format(values[other]), lines[other].format(new))
        collateral = change_once(correct, old_init, changed_init)
        return dict(zip(controls, (correct, altered, text, collateral,
                                   correct + "unexpected command\n")))

    return Task(
        name, f"In select, change only the result for mode {target} from {values[target]} to {new}. "
              "Preserve the other branch, fallback and unrelated code.",
        ae, rs,
        variants(ae, ae_left, ae_right, f"bind mutable value <- {fallback}",
                 f"bind mutable value <- {fallback + 1}"),
        variants(rs, rs_left, rs_right, f"let mut value = {fallback};",
                 f"let mut value = {fallback - 1} + 1;"),
        controls, new, target,
    )


def coordinated_task(spec, ae, rs):
    name, ae_op, rs_op, old, new, baseline, desired, wrong = spec
    ae = change_once(ae, "sum value 3", f"{ae_op} value {old}")
    rs = change_once(rs, "value + 3", f"value {rs_op} {old}")
    controls = {
        "intended_edit": ("pass", desired),
        "helper_only": ("compile_rejected", None),
        "caller_only": ("compile_rejected", None),
        "no_edit": ("wrong_behavior", baseline),
        "wrong_argument": ("wrong_behavior", wrong),
    }

    def variants(text, signature, body, call, wrong_call):
        helper = change_once(change_once(text, *signature), *body)
        correct = change_once(helper, *call)
        caller = change_once(text, *call)
        altered = change_once(helper, call[0], wrong_call)
        return dict(zip(controls, (correct, helper, caller, text, altered)))

    return Task(
        name, f"Give offset_value a second integer parameter named offset. Use it in place "
              f"of the fixed {old}, and pass {new} from select. Keep all other code unchanged.",
        ae, rs,
        variants(ae, ("[value: Whole]", "[value: Whole, offset: Whole]"),
                 (f"{ae_op} value {old}", f"{ae_op} value offset"),
                 ("call offset_value mode", f"call offset_value mode {new}"),
                 f"call offset_value mode {new + 1}"),
        variants(rs, ("offset_value(value: i32)", "offset_value(value: i32, offset: i32)"),
                 (f"value {rs_op} {old}", f"value {rs_op} offset"),
                 ("offset_value(mode)", f"offset_value(mode, {new})"), f"offset_value(mode, {new + 1})"),
        controls, new,
    )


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


def preflight_packet(binary, root, task):
    """Check eligibility through the actual structured write path."""
    source = task.aether_source
    aether.write_source(root, "input.ae", source)
    doc = aether.structure(binary, root, "input.ae")
    if task.target_mode >= 0:
        branch = "whenBright" if task.target_mode == 0 else "whenDim"
        packet = aether.packet(doc, branch)
        packet["operations"][0]["statement"]["value"]["atom"]["value"] = task.new_value
    else:
        weaves = {node["name"]: node for node in doc["program"]["weaves"]}
        helper = editable(weaves["offset_value"])
        selector = editable(weaves["select"])
        helper["parameters"].append(
            {"kind": "Parameter", "name": "offset", "mode": "own", "type": "Whole"}
        )
        helper["body"][0]["value"]["right"] = {"kind": "Name", "name": "offset"}
        selector["body"][0]["value"]["arguments"].append({"kind": "Whole", "value": task.new_value})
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
    values, preserved = run_aether(binary, root, candidate, task.aether_cases["intended_edit"])
    intended = list(task.controls["intended_edit"][1])
    if values != intended or not preserved or (root / "input.ae").read_bytes() != source.encode():
        raise RuntimeError(f"{task.name}: structured edit preflight disagrees with the oracle")
    return {"outcome": "pass", "aether_results": values,
            "operation_count": len(packet["operations"])}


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
        tasks = [branch_task(spec, aether_source, rust_source) for spec in BRANCH_SPECS]
        tasks += [coordinated_task(spec, aether_coordinated, rust_coordinated)
                  for spec in COORDINATED_SPECS]
        contract = [
            {
                "task": task.name,
                "family": "branch_edit" if task.target_mode >= 0 else "coordinated_edit",
                "instruction": task.instruction,
                "aether_fixture_sha256": aether.digest(task.aether_source.encode()),
                "rust_fixture_sha256": aether.digest(task.rust_source.encode()),
                "controls": [{"case": name, "expected_outcome": outcome,
                              "expected_values": values}
                             for name, (outcome, values) in task.controls.items()],
            }
            for task in tasks
        ]
        if (len({row["task"] for row in contract}) != len(contract)
                or len({row["aether_fixture_sha256"] for row in contract}) != len(contract)
                or len({row["rust_fixture_sha256"] for row in contract}) != len(contract)):
            raise RuntimeError("corpus contains duplicate IDs or source fixtures")
        corpus_bytes = json.dumps(
            {"mode_inputs": MODES, "tasks": contract}, sort_keys=True, separators=(",", ":")
        ).encode()
        reports = []
        for task, entry in zip(tasks, contract):
            intended = task.controls["intended_edit"][1]
            rows = []
            for case, (expected_outcome, expected_values) in task.controls.items():
                case_root = root / task.name / case
                case_root.mkdir(parents=True)
                ae, ae_preserved = run_aether(aether_binary, case_root, task.aether_cases[case],
                                               task.aether_cases["intended_edit"])
                rs, rs_preserved = run_rust(rustc, linker, case_root, task.rust_cases[case],
                                            task.rust_cases["intended_edit"])
                expected = list(expected_values) if expected_values is not None else None
                if (ae != expected or rs != expected
                        or outcome(ae, ae_preserved, intended) != expected_outcome
                        or outcome(rs, rs_preserved, intended) != expected_outcome):
                    raise RuntimeError(
                        f"unmatched {task.name}/{case}: Aether={ae}, Rust={rs}; expected={expected}"
                    )
                rows.append({"case": case, "outcome": expected_outcome,
                             "aether_results": ae, "rust_results": rs})
            packet_root = root / task.name / "packet"
            packet_root.mkdir()
            reports.append({
                "task": task.name, "family": entry["family"],
                "instruction": task.instruction, "cases": rows,
                "aether_fixture_sha256": entry["aether_fixture_sha256"],
                "rust_fixture_sha256": entry["rust_fixture_sha256"],
                "aether_writer_preflight": preflight_packet(aether_binary, packet_root, task),
            })
    print(json.dumps({
        "schema": "aether.rust-reference-mechanics/v2",
        "mode": "scripted_no_model", "rustc": version.stdout.strip(),
        "mode_inputs": MODES, "tasks": reports, "corpus_sha256": aether.digest(corpus_bytes),
    }, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
