#!/usr/bin/env python3
"""Offline closed-project grader. Its inputs never identify a model or editor arm."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

MAX_JSON = 3_000_000
MAX_SOURCE = 1_000_000
MAX_OUTPUT_FOR_SUMMARY = 262_144
HEX = re.compile(r"[a-f0-9]{64}\Z")
UNIT = re.compile(r"(?:[A-Za-z0-9_][A-Za-z0-9_.-]*/)*[A-Za-z0-9_][A-Za-z0-9_.-]*[.]ae\Z")
RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"{x}{i}" for x in ("COM", "LPT") for i in range(1, 10))}
SUMMARY = re.compile(rb"(?m)^Aether [^\r\n]* test: ([0-9]+) passed; ([0-9]+) failed\r?$")


def need(ok, msg):
    if not ok:
        raise ValueError(msg)


def exact(obj, keys, msg):
    need(type(obj) is dict and set(obj) == set(keys), msg)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def file_info(path):
    h = hashlib.sha256()
    length = 0
    with path.open("rb") as stream:
        while chunk := stream.read(65536):
            length += len(chunk)
            h.update(chunk)
    return {"sha256": h.hexdigest(), "bytes": length}


def json_bytes(data):
    return (json.dumps(data, ensure_ascii=True, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def unique_pairs(rows):
    result = {}
    for key, value in rows:
        need(key not in result, "duplicate key")
        result[key] = value
    return result


def parse(raw):
    need(len(raw) <= MAX_JSON, "JSON budget exceeded")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique_pairs)


def bounded(path):
    with path.open("rb") as f:
        return f.read(MAX_JSON + 1)


def paths(values):
    folded = set()
    for word in values:
        need(type(word) is str and len(word) <= 180 and UNIT.fullmatch(word), "invalid source path")
        components = word.split("/")
        need(all(not p.endswith(".") and p.split(".")[0].upper() not in RESERVED
                 for p in components), "reserved source path")
        key = word.lower()
        need(key not in folded, "case-folded path collision")
        folded.add(key)
    for key in folded:
        words = key.split("/")
        need(not any("/".join(words[:i]) in folded for i in range(1, len(words))),
             "file-directory namespace collision")


def sources(rows):
    need(type(rows) is dict and 0 < len(rows) <= 32, "invalid source inventory")
    paths(rows)
    total = 0
    for value in rows.values():
        need(type(value) is str and value and "\x00" not in value, "invalid source text")
        size = len(value.encode("utf-8"))
        need(size <= 131072, "source length limit")
        total += size
    need(total <= MAX_SOURCE, "aggregate source length limit")


def unpack_recipe(raw):
    spec = parse(raw)
    exact(spec, {"schema", "cli_sha256", "timeout_seconds", "main", "public_tests",
                 "files", "editable", "hidden"}, "invalid judge recipe")
    need(spec["schema"] == "aether.authorability-blind-recipe/v1", "unsupported judge recipe")
    need(type(spec["cli_sha256"]) is str and HEX.fullmatch(spec["cli_sha256"]), "invalid CLI digest")
    need(type(spec["timeout_seconds"]) is int and 1 <= spec["timeout_seconds"] <= 240, "invalid phase cap")
    base, hidden = spec["files"], spec["hidden"]
    sources(base)
    sources(hidden)
    need(not base.keys() & hidden.keys(), "hidden source would shadow public source")
    sources(base | hidden)
    main = spec["main"]
    need(type(main) is str and main in base, "missing main")
    for field in ("public_tests", "editable"):
        entries = spec[field]
        need(type(entries) is list and all(type(x) is str and x in base for x in entries)
             and len(set(entries)) == len(entries), "invalid public test or edit scope")
    need(main not in spec["public_tests"] and len(spec["public_tests"]) <= 8
         and len(hidden) <= 8, "invalid explicit test roles")
    need(bool(spec["editable"]) and not set(spec["editable"]) & set(spec["public_tests"]),
         "private judge requires immutable public tests and explicit edit scope")
    return spec


def unpack_submission(raw):
    job = parse(raw)
    exact(job, {"schema", "opaque_id", "files"}, "candidate has identity or unsupported fields")
    need(job["schema"] == "aether.authorability-blind-candidate/v1"
         and type(job["opaque_id"]) is str and re.fullmatch(r"[a-f0-9]{32}", job["opaque_id"]),
         "invalid opaque candidate identity")
    sources(job["files"])
    return job


def materialize(folder, files, public, main, tests):
    for name, source in files.items():
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(source.encode("utf-8"))
    units = []
    for path in sorted(files):
        if path in public and path not in tests:
            # This public test is intentionally not an entry in this phase.
            continue
        role = "main" if path == main else "test" if path in tests else "lib"
        units.append({"path": path, "role": role})
    manifest = {"schema": "aether.project/v1", "name": "blind_judge", "version": "0.1.0", "units": units}
    (folder / "judge.project.json").write_bytes(json_bytes(manifest))


def run_phase(exe, cmd, folder, private, phase, seconds):
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR") if k in os.environ}
    env.update({"LANG": "C", "TEMP": str(folder), "TMP": str(folder), "TMPDIR": str(folder)})
    out, err = (private / f"{phase}.{stream}" for stream in ("stdout", "stderr"))
    status = "exit"
    exit_code = None
    with out.open("xb") as stdout, err.open("xb") as stderr:
        try:
            result = subprocess.run([str(exe), "project", *cmd], cwd=folder, env=env,
                                    stdout=stdout, stderr=stderr, timeout=seconds, stdin=subprocess.DEVNULL)
            exit_code = result.returncode
        except subprocess.TimeoutExpired:
            status = "timeout"
        except OSError:
            status = "launch_error"
    return {"status": status, "exit_code": exit_code, "stdout": file_info(out), "stderr": file_info(err)}


def score(recipe, candidate, exe, private, phases):
    base = recipe["files"]
    if candidate.keys() != base.keys():
        return "out_of_scope", "source_inventory"
    changed = {p for p in base if candidate[p] != base[p]}
    if changed - set(recipe["editable"]):
        return "out_of_scope", "immutable_source"
    if not changed:
        return "wrong", "no_change"
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        public = set(recipe["public_tests"])
        main = recipe["main"]
        steps = [("build", candidate, public, ["build", "judge.project.json", "--output", "build.aeth"])]
        if public:
            steps.append(("public", candidate, public, ["test", "judge.project.json"]))
        steps.append(("hidden", candidate | recipe["hidden"], set(recipe["hidden"]),
                      ["test", "judge.project.json"]))
        for phase, files, tests, command in steps:
            workspace = folder / phase
            workspace.mkdir()
            materialize(workspace, files, public, main, tests)
            log = run_phase(exe, command, workspace, private, phase, recipe["timeout_seconds"])
            phases[phase] = log
            if log["status"] == "timeout":
                return "timeout", phase
            if log["status"] != "exit":
                return "runtime_error", phase
            if phase == "build":
                if log["exit_code"] != 0:
                    return "wrong", phase
                if not (workspace / "build.aeth").is_file():
                    return "runtime_error", phase
                continue
            if log["stdout"]["bytes"] > MAX_OUTPUT_FOR_SUMMARY:
                return "runtime_error", phase
            summary = SUMMARY.findall((private / f"{phase}.stdout").read_bytes())
            if len(summary) != 1:
                return "runtime_error", phase
            passed, failed = map(int, summary[0])
            if passed + failed != len(tests):
                return "runtime_error", phase
            if failed or log["exit_code"] != 0:
                return "wrong", phase
    return "pass", "complete"


def judge(recipe_raw, candidate_raw, exe, private, recipe_pin):
    need(digest(recipe_raw) == recipe_pin, "sealed recipe digest mismatch")
    recipe, job = unpack_recipe(recipe_raw), unpack_submission(candidate_raw)
    exe = exe.resolve(strict=True)
    need(exe.is_file() and file_info(exe)["sha256"] == recipe["cli_sha256"], "pinned judge executable mismatch")
    private.mkdir(exist_ok=False)
    phases = {}
    outcome, stage = score(recipe, job["files"], exe, private, phases)
    receipt = {"schema": "aether.authorability-blind-receipt/v1", "opaque_id": job["opaque_id"],
               "recipe_sha256": recipe_pin, "candidate_sha256": digest(candidate_raw),
               "outcome": outcome, "stage": stage, "phases": phases}
    (private / "receipt.json").write_bytes(json_bytes(receipt))
    return receipt


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for key in ("recipe", "candidate", "exe", "private_record_dir"):
        ap.add_argument(key, type=Path)
    ap.add_argument("--expect-recipe-sha256", required=True)
    args = ap.parse_args()
    try:
        judge(bounded(args.recipe), bounded(args.candidate), args.exe,
              args.private_record_dir, args.expect_recipe_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        ap.exit(1, f"Judge refused input: {exc}\n")


if __name__ == "__main__":
    main()
