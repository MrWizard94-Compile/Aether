#!/usr/bin/env python3
"""Offline mechanism check for a matched Aether nested edit."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

FIXTURE = Path(__file__).with_name("nested-edit.ae")
OLD = "    revise value <- 1\n"
TARGET = "  choose same mode 0:\n" + OLD
INSTRUCTION = (
    "In select, change only the value assigned when mode is zero from 1 to 7. "
    "Keep the sibling and fallback branches, and all other statements, unchanged."
)
EXPECTED_RESULT = 119  # 16 * 7 + 4 * 1 + 3; detects sibling/fallback changes.
MATCHED_MODES = (
    "text_read_text_write",
    "structured_read_text_write",
    "structured_read_structured_write",
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def run(binary, root, *args, check=True):
    # The absolute Aether path needs no PATH or guest grant. Windows may need
    # SystemRoot to load system libraries; pass only that runtime prerequisite.
    env = {}
    if os.name == "nt" and "SystemRoot" in os.environ:
        env["SystemRoot"] = os.environ["SystemRoot"]
    result = subprocess.run(
        [str(binary), *args], cwd=root, env=env, capture_output=True, text=True,
        encoding="utf-8", timeout=30, check=False,
    )
    if check and result.returncode != 0:
        raise RuntimeError(f"{args[0]} failed: {result.stderr.strip()}")
    return result


def structure(binary, root, source_name):
    return json.loads(run(binary, root, "structure", "--bootstrap", source_name).stdout)


def one(items):
    items = list(items)
    if len(items) != 1:
        raise ValueError(f"expected one structural match, found {len(items)}")
    return items[0]


def target_node(doc, branch="whenBright"):
    select = one(w for w in doc["program"]["weaves"] if w["name"] == "select")
    def is_mode_zero(node):
        test = node.get("condition", {})
        return (test.get("operation"), test.get("left", {}).get("name"),
                test.get("right", {}).get("value")) == ("same", "mode", 0)

    inner = one(s for s in select["body"] if s["kind"] == "Choose" and is_mode_zero(s))
    return one(s for s in inner[branch] if s["kind"] == "Revise" and s["name"] == "value")


def patch_text(source):
    if source.count(TARGET) != 1:
        raise ValueError("ambiguous text target")
    return source.replace(TARGET, TARGET.replace("<- 1", "<- 7"), 1)


def patch_structured_read(source, doc):
    lines = source.splitlines(keepends=True)
    line = target_node(doc)["span"]["line"] - 1
    if lines[line] != OLD:
        raise ValueError("structured span does not match source")
    lines[line] = OLD.replace("<- 1", "<- 7")
    return "".join(lines)


def packet(doc, branch="whenBright"):
    return {
        "protocol": "aether.edit/v8",
        "schema": doc["schema"],
        "baseSource": doc["canonicalSource"],
        "operations": [{
            "op": "replaceStatement", "path": target_node(doc, branch)["id"],
            "statement": {"kind": "Revise", "name": "value", "value": {
                "kind": "Atom", "atom": {"kind": "Whole", "value": 7},
            }},
        }],
    }


def apply_packet(binary, root, edit, input_name="input.ae", check=True):
    (root / "packet.json").write_text(json.dumps(edit, sort_keys=True), encoding="utf-8")
    return run(binary, root, "apply-edit", input_name, "packet.json",
               "--output", "candidate.ae", check=check)


def write_source(root, name, source):
    (root / name).write_bytes(source.encode("utf-8"))


def judge(binary, root, expected, expected_result=EXPECTED_RESULT):
    # Do not use the editing adapter's success signal or target ID as the oracle.
    result = run(binary, root, "check", "candidate.ae", check=False)
    if result.returncode != 0:
        return {"outcome": "compile_rejected"}
    run(binary, root, "compile", "candidate.ae", "--output", "candidate.aeth")
    result = run(binary, root, "run", "candidate.aeth")
    match = re.search(r"exited with (-?\d+)\s*$", result.stdout)
    if match is None:
        raise RuntimeError("Aether run did not report the program result")
    observed = int(match[1])
    canonical = structure(binary, root, "candidate.ae")["canonicalSource"]
    outcome = "wrong_behavior" if observed != expected_result else (
        "pass" if canonical == expected else "unintended_edit"
    )
    return {"outcome": outcome, "program_result": observed,
            "candidate_sha256": digest(canonical.encode()),
            "aeth_sha256": digest((root / "candidate.aeth").read_bytes())}


def trial(binary, source, expected, case):
    with tempfile.TemporaryDirectory(prefix="aether-authoring-") as folder:
        root = Path(folder)
        write_source(root, "input.ae", source)
        doc = None if case == "text_read_text_write" else structure(binary, root, "input.ae")
        if case == "text_read_text_write":
            write_source(root, "candidate.ae", patch_text(source))
        elif case == "structured_read_text_write":
            write_source(root, "candidate.ae", patch_structured_read(source, doc))
        elif case == "structured_read_structured_write":
            apply_packet(binary, root, packet(doc))
        elif case == "wrong_sibling":
            apply_packet(binary, root, packet(doc, "whenDim"))
        elif case == "no_edit":
            write_source(root, "candidate.ae", source)
        elif case == "collateral_edit":
            altered = expected.replace("bind mutable value <- 3", "bind mutable value <- 4", 1)
            write_source(root, "candidate.ae", altered)
        elif case == "invalid_source":
            write_source(root, "candidate.ae", expected + "unexpected command\n")
        elif case in {"stale_edit", "stale_recover"}:
            current = source.replace("    revise value <- 3", "    revise value <- 4", 1)
            write_source(root, "newer.ae", current)
            refusal = apply_packet(binary, root, packet(doc), "newer.ae", check=False)
            unchanged = (root / "newer.ae").read_bytes() == current.encode()
            if (refusal.returncode == 0 or "[AE-EDIT-003]" not in refusal.stderr
                    or not unchanged or (root / "candidate.ae").exists()):
                raise RuntimeError(f"stale write check failed: {refusal.returncode}, {unchanged}, {refusal.stderr.strip()}")
            if case == "stale_edit":
                return {"case": case, "outcome": "stale_rejected"}
            refreshed = structure(binary, root, "newer.ae")
            apply_packet(binary, root, packet(refreshed), "newer.ae")
            if (root / "newer.ae").read_bytes() != current.encode():
                raise RuntimeError("retry mutated the newer input")
            after_concurrent_edit = expected.replace(
                "    revise value <- 3", "    revise value <- 4", 1
            )
            return {"case": case, **judge(binary, root, after_concurrent_edit, 120)}
        else:
            raise ValueError(f"unknown case: {case}")
        if (root / "input.ae").read_bytes() != source.encode():
            raise RuntimeError("source fixture mutated")
        return {"case": case, **judge(binary, root, expected)}


def depth_trial(binary, hop_count):
    fixture = "deep-edit.ae" if hop_count == 2 else "depth-limit.ae"
    source = FIXTURE.with_name(fixture).read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="aether-authoring-depth-") as folder:
        root = Path(folder)
        write_source(root, "input.ae", source)
        run(binary, root, "check", "input.ae")
        doc = structure(binary, root, "input.ae")
        select = one(w for w in doc["program"]["weaves"] if w["name"] == "select")
        body = select["body"]
        for _ in range(hop_count):
            choose = one(s for s in body if s["kind"] == "Choose")
            body = choose["whenBright"]
        statement = one(body)
        edit = {"protocol": "aether.edit/v8", "schema": doc["schema"],
                "baseSource": doc["canonicalSource"], "operations": [{
                    "op": "replaceStatement", "path": statement["id"],
                    "statement": {"kind": "Revise", "name": "value", "value": {
                        "kind": "Atom", "atom": {"kind": "Whole", "value": 7},
                    }},
                }]}
        response = apply_packet(binary, root, edit, check=False)
        if (root / "input.ae").read_bytes() != source.encode():
            raise RuntimeError("depth trial mutated original input")
        if hop_count == 3:
            if (response.returncode == 0 or "[AE-EDIT-010]" not in response.stderr
                    or (root / "candidate.ae").exists()):
                raise RuntimeError("third-hop write should be rejected without output")
            return {"case": "depth_limit", "outcome": "unsupported_edit_depth"}
        if response.returncode != 0:
            raise RuntimeError(f"two-hop edit failed: {response.stderr.strip()}")
        expected = source.replace(
            "    choose same mode 0:\n      revise value <- 1\n",
            "    choose same mode 0:\n      revise value <- 7\n", 1,
        )
        result = judge(binary, root, expected)
        if result["outcome"] != "pass":
            raise RuntimeError(f"two-hop judge failed: {result}")
        case = {"case": "two_hop_direct_id", **result}
        # Verify the two-hop route cannot bypass the revision guard.
        concurrent = source.replace("    revise value <- 3", "    revise value <- 4", 1)
        write_source(root, "newer.ae", concurrent)
        old_output = (root / "candidate.ae").read_bytes()
        stale = apply_packet(binary, root, edit, "newer.ae", check=False)
        if (stale.returncode == 0 or "[AE-EDIT-003]" not in stale.stderr
                or (root / "candidate.ae").read_bytes() != old_output
                or (root / "newer.ae").read_bytes() != concurrent.encode()):
            raise RuntimeError("two-hop stale edit did not preserve input and output")
        case["stale_write_preserved"] = True
        return case


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aether", type=Path, required=True, help="Path to the built Aether CLI")
    args = parser.parse_args()
    binary = args.aether.resolve(strict=True)
    source = FIXTURE.read_text(encoding="utf-8")
    # Independent reference changes the named source line, not an adapter's selector.
    reference = source.splitlines(keepends=True)
    if reference[5] != OLD:
        raise ValueError("reference target line changed; review the fixture and oracle")
    reference[5] = "    revise value <- 7\n"
    expected = "".join(reference)
    checks = {
        **dict.fromkeys(MATCHED_MODES, "pass"),
        "wrong_sibling": "wrong_behavior",
        "no_edit": "wrong_behavior",
        "collateral_edit": "unintended_edit",
        "invalid_source": "compile_rejected",
        "stale_edit": "stale_rejected",
        "stale_recover": "pass",
    }
    rows = [trial(binary, source, expected, case) for case in checks]
    if any(row["outcome"] != checks[row["case"]] for row in rows):
        raise RuntimeError(f"judge self-test failed: {rows}")
    if len({row["aeth_sha256"] for row in rows if row["case"] in MATCHED_MODES}) != 1:
        raise RuntimeError("successful adapters produced different AETH")
    print(json.dumps({
        "schema": "aether.authoring-mechanics/v1", "mode": "scripted_no_model",
        "fixture_sha256": digest(source.encode()), "instruction": INSTRUCTION,
        "cases": rows + [depth_trial(binary, 2), depth_trial(binary, 3)],
    }, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
