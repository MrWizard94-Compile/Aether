#!/usr/bin/env python3
"""Validate offline paired controls and print a deterministic four-arm pilot allocation."""
import argparse
import json
from pathlib import Path
import sys

BENCH = Path(__file__).resolve().parent / "authoring-bench"
sys.path.insert(0, str(BENCH))
import compare_rust as corpus

ARMS = {
    "A": "rust_text_read_text_write",
    "B": "aether_text_read_text_write",
    "C": "aether_typed_read_text_write",
    "D": "aether_typed_read_structural_write",
}
# Williams square: each arm appears in every position and follows each
# other arm exactly once across the block.
SEQUENCES = ("ABDC", "BCAD", "CDBA", "DACB")
MAX_REPORT_BYTES = 1_000_000


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def sha(data):
    return corpus.aether.digest(data)


def normalized(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":")).encode()


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate paired-report key")
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError(f"non-JSON value: {value}")


def fixture_tasks():
    ae = corpus.aether.FIXTURE
    rs = corpus.RUST_FIXTURE
    aether_source, rust_source = (p.read_text(encoding="utf-8") for p in (ae, rs))
    aether_coordinated = ae.with_name("coordinated-edit.ae").read_text(encoding="utf-8")
    rust_coordinated = rs.with_name("coordinated-edit.rs").read_text(encoding="utf-8")
    return ([corpus.branch_task(spec, aether_source, rust_source) for spec in corpus.BRANCH_SPECS]
            + [corpus.coordinated_task(spec, aether_coordinated, rust_coordinated)
               for spec in corpus.COORDINATED_SPECS])


def make_allocation(report):
    require(isinstance(report, dict), "paired report must be an object")
    require(report.get("schema") == "aether.rust-reference-mechanics/v2"
            and report.get("mode") == "scripted_no_model", "expected offline paired mechanics v2")
    require(normalized(report.get("mode_inputs")) == normalized(corpus.MODES), "wrong judge inputs")
    version = report.get("rustc")
    require(isinstance(version, str) and version.startswith("rustc 1.88.0 "),
            "wrong Rust reference version")
    tasks = fixture_tasks()
    rows = report.get("tasks")
    require(isinstance(rows, list) and len(rows) == len(tasks), "incomplete paired corpus")
    manifest = []
    trials = []
    for task, row in zip(tasks, rows):
        key = task.name
        family = "branch_edit" if task.target_mode >= 0 else "coordinated_edit"
        item = {"task": key, "family": family, "instruction": task.instruction,
                "aether_fixture_sha256": sha(task.aether_source.encode()),
                "rust_fixture_sha256": sha(task.rust_source.encode())}
        require(isinstance(row, dict) and all(row.get(k) == v for k, v in item.items()),
                f"{key}: incorrect task, instructions or fixture hash")
        controls = []
        actual = []
        for case, (outcome, values) in task.controls.items():
            controls.append({"case": case, "expected_outcome": outcome, "expected_values": values})
            expected_values = list(values) if values is not None else None
            actual.append({"case": case, "outcome": outcome, "aether_results": expected_values,
                           "rust_results": expected_values})
        require(normalized(row.get("cases")) == normalized(actual), f"{key}: mismatched, missing or shuffled controls")
        expected_writes = {"outcome": "pass",
                           "aether_results": list(task.controls["intended_edit"][1]),
                           "operation_count": 1 if task.target_mode >= 0 else 2}
        require(normalized(row.get("aether_writer_preflight")) == normalized(expected_writes),
                f"{key}: missing or mismatched structural writer preflight")
        manifest.append(dict(item, controls=controls))
        for block, arms in enumerate(SEQUENCES, 1):
            for position, arm in enumerate(arms, 1):
                language = "rust" if arm == "A" else "aether"
                trials.append({"task": key, "family": family, "sequence": block,
                               "position": position, "condition": arm,
                               "initial_source_sha256": item[f"{language}_fixture_sha256"]})

    digest = sha(normalized({"mode_inputs": corpus.MODES, "tasks": manifest}))
    require(report.get("corpus_sha256") == digest, "paired corpus digest mismatch")
    inputs = [BENCH / name for name in ("run.py", "compare_rust.py", "nested-edit.ae",
                                      "nested-edit.rs", "coordinated-edit.ae", "coordinated-edit.rs")]
    inputs.append(Path(__file__).resolve())
    return {"schema": "aether.authorability-allocation/v1", "mode": "offline_plan_not_observations",
            "conditions": ARMS, "corpus_sha256": digest, "paired_report_sha256": sha(normalized(report)),
            "source_sha256": {path.name: sha(path.read_bytes()) for path in inputs},
            "family_count": len({row["family"] for row in manifest}), "variant_count": len(manifest),
            "trial_count": len(trials), "allocation": trials}


def self_test():
    """Synthetic matching report exercises validator only; not a harness result."""
    contract, rows = [], []
    for task in fixture_tasks():
        item = dict(task=task.name, family="branch_edit" if task.target_mode >= 0 else "coordinated_edit",
                    instruction=task.instruction, aether_fixture_sha256=sha(task.aether_source.encode()),
                    rust_fixture_sha256=sha(task.rust_source.encode()))
        contract.append(dict(item, controls=[
            dict(case=k, expected_outcome=o, expected_values=v) for k, (o, v) in task.controls.items()
        ]))
        rows.append(dict(item, cases=[
            dict(case=k, outcome=o, aether_results=v, rust_results=v)
            for k, (o, v) in task.controls.items()
        ], aether_writer_preflight=dict(
            outcome="pass", aether_results=task.controls["intended_edit"][1],
            operation_count=1 if task.target_mode >= 0 else 2)))
    wire = normalized({
        "schema": "aether.rust-reference-mechanics/v2", "mode": "scripted_no_model",
        "rustc": "rustc 1.88.0 synthetic unit test", "mode_inputs": corpus.MODES, "tasks": rows,
        "corpus_sha256": sha(normalized({"mode_inputs": corpus.MODES, "tasks": contract})),
    })
    plan = make_allocation(json.loads(wire))
    require(plan["trial_count"] == 16 * len(rows), "wrong allocation size")
    slots = {(pos, arm) for pos in range(1, 5) for arm in ARMS}
    pairs = {(left, right) for left in ARMS for right in ARMS if left != right}
    require({(pos, arm) for seq in SEQUENCES for pos, arm in enumerate(seq, 1)} == slots
            and len(SEQUENCES) == 4 and all(len(seq) == 4 for seq in SEQUENCES),
            "allocation is not position-balanced")
    require({pair for seq in SEQUENCES for pair in zip(seq, seq[1:])} == pairs,
            "allocation is not carryover-balanced")
    for label, alter in (
        ("non-offline mode", lambda r: r.update(mode="live")),
        ("fixture drift", lambda r: r["tasks"][0].update(rust_fixture_sha256="0" * 64)),
        ("missing variant", lambda r: r["tasks"].pop()),
        ("boolean is not an integer", lambda r: r["tasks"][0]["cases"][0]["aether_results"].__setitem__(1, True)),
        ("wrong writer count", lambda r: r["tasks"][0]["aether_writer_preflight"].update(operation_count=99)),
        ("digest drift", lambda r: r.update(corpus_sha256="0" * 64)),
    ):
        bad = json.loads(wire)
        alter(bad)
        try:
            make_allocation(bad)
        except ValueError:
            continue
        raise ValueError(f"self-test corruption was accepted: {label}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("paired_report", type=Path, nargs="?")
    mode.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    try:
        if args.self_test:
            self_test()
            print("Aether authorability allocator self-test passed (synthetic; no models)")
            return
        with args.paired_report.open("rb") as handle:
            data = handle.read(MAX_REPORT_BYTES + 1)
        require(len(data) <= MAX_REPORT_BYTES, "paired report exceeds byte limit")
        plan = make_allocation(json.loads(data, object_pairs_hook=unique_object,
                                         parse_constant=reject_constant))
    except (OSError, ValueError, RecursionError) as error:
        parser.exit(1, f"Aether authorability allocation refused: {error}\n")
    print(json.dumps(plan, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
