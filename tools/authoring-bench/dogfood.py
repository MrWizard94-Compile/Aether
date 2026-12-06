#!/usr/bin/env python3
"""Reproduce a real Aether example change via text, full AST and focused inspection."""
import argparse
import json
from pathlib import Path
import re
import tempfile

from run import digest, one, run

ROOT = Path(__file__).resolve().parents[2]
RELATIVE_SOURCE = "examples/control-flow.ae"
BASE_SHA256 = "0cd10856c36f7f5b32c098bfe9d5d34c905307821a02284c136ccfc85eb39f0c"
ANCHOR = b'    speak "unexpected"\n'
INSERTED = b'    revise count <- -1\n'
SELECTOR = ANCHOR.decode("utf-8").strip()
TASK = "Keep the normal result and speech; after speaking unexpected, report -1."


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def compile_check(binary, directory, text, spoken, result, label):
    input_name, artifact = label + ".ae", label + ".aeth"
    (directory / input_name).write_bytes(text)
    run(binary, directory, "compile", input_name, "--output", artifact)
    output = run(binary, directory, "run", artifact).stdout
    require(re.fullmatch(re.escape(spoken) + rf"Aether [0-9.]+ exited with {result}\n", output),
            f"{label}: unexpected speech or exit value ({output!r})")
    return digest((directory / artifact).read_bytes())


def behaviors(binary, directory, candidate):
    # This changes the expectation only. Loop count and speech path still
    # execute in the unchanged production example's seed-compiled code.
    normal = compile_check(binary, directory, candidate, "012", 3, "normal")
    marker = b'choose same borrow output "012":'
    require(candidate.count(marker) == 1, "failure-injection marker moved or became ambiguous")
    forced = candidate.replace(marker, b'choose same borrow output "999":', 1)
    failure = compile_check(binary, directory, forced, "unexpected", -1, "forced")
    return {"normal_artifact_sha256": normal, "forced_artifact_sha256": failure,
            "normal_exit": 3, "forced_exit": -1}


def structural_packet(document):
    main = one(w for w in document["program"]["weaves"] if w["name"] == "main")
    decision = one(s for s in main["body"] if s["kind"] == "Choose" and
                   s["condition"].get("operation") == "same" and
                   s["condition"]["left"].get("name") == "output" and
                   s["condition"]["right"].get("value") == "012")
    fallback = one(s for s in decision["whenDim"] if s["kind"] == "Speak" and
                   s["value"]["atom"].get("value") == "unexpected")
    return {"protocol": "aether.edit/v8", "schema": document["schema"],
            "baseSource": document["canonicalSource"], "operations": edit_operations(fallback)}


def edit_operations(statement):
    return [{"op": "insertStatementAfter", "path": statement["id"],
             "statement": {"kind": "Revise", "name": "count", "value": {
                 "kind": "Atom", "atom": {"kind": "Whole", "value": -1}}}}]


def publish(binary, root, destination, check=True):
    return run(binary, root, "apply-edit", "input.ae", "edit.json",
               "--output-new", destination, "--expect-source-sha256", BASE_SHA256, check=check)


def judge(binary, root, candidate, approved):
    observed = behaviors(binary, root, candidate)
    # The reviewed checked-in source, not either adapter, fixes the intended
    # edit scope. A sibling or unrelated edit cannot pass on behavior alone.
    require(candidate == approved, "candidate changed source outside the approved edit")
    return observed


def exercise_focused(binary, root, original, approved, full_packet):
    root.mkdir()
    input_path, packet_path = root / "input.ae", root / "edit.json"
    input_path.write_bytes(original)

    def inspect(line=SELECTOR, weave="main", check=True):
        return run(binary, root, "inspect-statement", "--bootstrap", "input.ae",
                   "--weave", weave, "--line", line, check=check)

    def apply(destination, digest_value=BASE_SHA256, opt_in=True, check=True):
        flags = ("--from-inspection",) if opt_in else ()
        return run(binary, root, "apply-edit", "input.ae", "edit.json", "--output-new",
                   destination, "--expect-source-sha256", digest_value, *flags, check=check)

    def refuse(result, diagnostic):
        require(result.returncode != 0 and result.stdout == "" and diagnostic in result.stderr,
                f"expected {diagnostic}, got {result.stderr.strip()!r}")

    answer = inspect().stdout
    document = json.loads(answer)
    require(answer == inspect().stdout, "focused answer was not deterministic")
    require(set(document) == {"schema", "astSchema", "sourceSha256",
                              "canonicalSourceSha256", "statement"}, "unbounded or unknown fields")
    require(document["schema"] == "aether.statement-inspection/v1" and
            document["astSchema"] == full_packet["schema"], "unexpected inspection schema")
    require(document["sourceSha256"] == BASE_SHA256 and
            document["canonicalSourceSha256"] == digest(full_packet["baseSource"].encode("utf-8")),
            "raw or canonical revision did not match independent hashes")
    statement = document["statement"]
    require(statement["kind"] == "Speak" and statement["value"]["atom"]["value"] == "unexpected",
            "focused read did not identify the expected typed statement")
    concise = {"protocol": "aether.inspected-edit/v1", "schema": document["astSchema"],
               "canonicalSourceSha256": document["canonicalSourceSha256"],
               "operations": edit_operations(statement)}
    require(concise["operations"] == full_packet["operations"], "focused lookup disagrees with full AST")
    packet = json.dumps(concise, sort_keys=True).encode("utf-8")
    packet_path.write_bytes(packet)
    apply("candidate.ae", document["sourceSha256"])
    require(input_path.read_bytes() == original, "focused apply changed input")
    validated = judge(binary, root, (root / "candidate.ae").read_bytes(), approved)
    refuse(apply("candidate.ae", check=False), "AE-EDIT-WRITE-002")
    require((root / "candidate.ae").read_bytes() == approved, "existing candidate overwritten")

    # Raw CRLF-only changes must fail even though the canonical digest agrees.
    crlf = original.replace(b"\n", b"\r\n")
    input_path.write_bytes(crlf)
    crlf_doc = json.loads(inspect().stdout)
    require(crlf_doc["sourceSha256"] == digest(crlf) and
            crlf_doc["canonicalSourceSha256"] == document["canonicalSourceSha256"],
            "focused hash collapsed distinct raw revisions")
    refuse(apply("refused.ae", check=False), "AE-EDIT-WRITE-001")
    require(input_path.read_bytes() == crlf, "stale focused apply changed input")
    apply("crlf.ae", digest(crlf))
    require((root / "crlf.ae").read_bytes() == approved, "correctly rebound CRLF revision diverged")
    input_path.write_bytes(original)

    refuse(inspect(line='speak "not here"', check=False), "AE-INSPECT-002")
    refuse(inspect(weave="missing", check=False), "AE-INSPECT-002")
    refuse(inspect(line='while less count 3:', check=False), "AE-INSPECT-004")
    refuse(inspect(line="x" * 1025, check=False), "AE-INSPECT-001")
    refuse(apply("refused.ae", opt_in=False, check=False), "AE-EDIT-001")
    packet_path.write_bytes(packet.replace(document["canonicalSourceSha256"].encode(), b"0" * 64))
    refuse(apply("refused.ae", check=False), "AE-INSPECT-005")
    packet_path.write_bytes(b'{"schema":"duplicate",' + packet[1:])
    refuse(apply("refused.ae", check=False), "AE-EDIT-001")
    require(not (root / "refused.ae").exists(), "rejected focused request created a file")

    duplicate = original.replace(b"    speak borrow output\n", ANCHOR)
    input_path.write_bytes(duplicate)
    refuse(inspect(check=False), "AE-INSPECT-003")
    input_path.write_bytes(b"x" * 1_000_001)
    refuse(inspect(check=False), "AE-INSPECT-001")
    input_path.write_bytes(original)

    # Count full emitted stdout, not just fields retained by the caller.
    selector_args = ["--weave", "main", "--line", SELECTOR]
    return {"validated": validated, "inspection_normalized_utf8_bytes": len(answer.encode("utf-8")),
            "selector_arguments_utf8_bytes": sum(len(arg.encode("utf-8")) for arg in selector_args),
            "edit_packet_bytes": len(packet), "no_full_source_exposed": True}


def evaluate(binary, root):
    approved = (ROOT / RELATIVE_SOURCE).read_bytes()
    require(approved.count(ANCHOR + INSERTED) == 1, "shipped example no longer has the reviewed fix")
    original = approved.replace(ANCHOR + INSERTED, ANCHOR, 1)
    require(digest(original) == BASE_SHA256, "reconstructed original source does not match its frozen hash")
    text_root, typed_root = root / "text", root / "typed"
    text_root.mkdir()
    typed_root.mkdir()
    (text_root / "input.ae").write_bytes(original)
    (typed_root / "input.ae").write_bytes(original)
    # The text adapter finds the target in raw source, without AST or a
    # baked-in line number. Both adapters receive the same reviewed input.
    text_read = (text_root / "input.ae").read_bytes()
    require(text_read.count(ANCHOR) == 1, "text edit target was ambiguous")
    text_edit = text_read.replace(ANCHOR, ANCHOR + INSERTED, 1)
    text_result = judge(binary, text_root, text_edit, approved)
    snapshot = run(binary, typed_root, "structure", "--bootstrap", "input.ae").stdout
    packet = json.dumps(structural_packet(json.loads(snapshot)), sort_keys=True).encode("utf-8")
    (typed_root / "edit.json").write_bytes(packet)
    publish(binary, typed_root, "candidate.ae")
    typed_edit = (typed_root / "candidate.ae").read_bytes()
    typed_result = judge(binary, typed_root, typed_edit, approved)
    focused = exercise_focused(binary, root / "focused", original, approved, json.loads(packet))
    require(text_result == typed_result == focused["validated"], "verified artifact comparisons differed")
    require(focused["inspection_normalized_utf8_bytes"] < len(snapshot.encode("utf-8")),
            "focused response did not reduce bytes exposed")
    require((typed_root / "input.ae").read_bytes() == original, "guarded write touched the input")

    changed = original.replace(b"\n", b"\r\n")
    (typed_root / "input.ae").write_bytes(changed)
    stale = publish(binary, typed_root, "stale.ae", check=False)
    require(stale.returncode != 0 and "AE-EDIT-WRITE-001" in stale.stderr, "stale typed write was accepted")
    require(not (typed_root / "stale.ae").exists(), "stale write produced an output")
    require((typed_root / "input.ae").read_bytes() == changed, "stale write touched newer input")

    collateral = approved.replace(b"world loops\n", b"world loops_extra\n", 1)
    require(collateral != approved, "collateral fixture did not change")
    try:
        judge(binary, text_root, collateral, approved)
    except ValueError as error:
        require(str(error) == "candidate changed source outside the approved edit",
                "collateral fixture failed for the wrong reason")
    else:
        raise ValueError("behavior-preserving collateral edit passed")

    return {"schema": "aether.real-authoring-mechanics/v1", "evidence": "scripted, no model runs",
            "path": RELATIVE_SOURCE, "task": TASK, "base_source_sha256": BASE_SHA256,
            "approved_source_sha256": digest(approved), "text_read_bytes": len(text_read),
            "typed_inspection_normalized_utf8_bytes": len(snapshot.encode("utf-8")),
            "typed_packet_bytes": len(packet), "focused": focused, "validated": typed_result,
            "identical_candidate_bytes": True, "stale_snapshot_refused": True,
            "behavior_preserving_collateral_refused": True}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--aether", type=Path, required=True)
    args = ap.parse_args()
    try:
        with tempfile.TemporaryDirectory(prefix="aether-dogfood-") as temporary:
            result = evaluate(args.aether.resolve(strict=True), Path(temporary))
    except (OSError, RuntimeError, ValueError) as error:
        ap.exit(1, f"Aether dogfood check failed: {error}\n")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
