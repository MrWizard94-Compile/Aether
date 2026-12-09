"""Offline timing calibration; no inference, no held-out data."""
import difflib
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

root, checkout, output = (Path(x).resolve() for x in sys.argv[1:])
output.mkdir()
base = output / "baseline"
base.mkdir()
cli = root / "workspace-edit-1230-cargo/debug/aether.exe"
published = "046acab0cb161dbc703ec2d9414bb1c63913f5e8"
manifest = "stdlib-crypto-graph.project.json"
source_unit = "stdlib/graph.ae"
old, new = "topo_sort", "stable_topological_order"
expected_aeth = "210f3e9275073b48d13d385aabc5c6d979a6f6fa8a674213773bed0adeae8728"
expected_stdout = "d61669cfdce0cbaf411cfccb294d0a3220a33059b11c92f1a9b10365501997d2"
expected_cli = "fc3f7e43322a9bd231e1bc877d0d67c9ea7243149568fa52478371e0b9888daf"

def sha(data):
    return hashlib.sha256(data).hexdigest()

def save(path, data):
    path.write_text(json.dumps(data, sort_keys=True, indent=2) + "\n", encoding="utf-8", newline="\n")

def git_blob(path):
    return subprocess.check_output(["git", "show", f"{published}:{path}"], cwd=checkout)

manifest_bytes = git_blob(manifest)
(base / manifest).write_bytes(manifest_bytes)
source_paths = [u["path"] for u in json.loads(manifest_bytes)["units"]]
for path in source_paths:
    file = base / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(git_blob(path))
assert sha(cli.read_bytes()) == expected_cli, "unexpected compiler"
order = ("text", "semantic", "semantic", "text")
save(output / "frozen.json", {"published": published, "cli_sha256": expected_cli, "expected_artifact_sha256": expected_aeth,
    "output_sha256": expected_stdout, "order": order, "mode": "authored_only", "subprocess_timeout_seconds": 240,
    "inputs": {n: sha((base / n).read_bytes()) for n in [manifest, *source_paths]}})
results = []
token = re.compile(r"(?<![A-Za-z0-9_])" + old + r"(?![A-Za-z0-9_])")
for i, arm in enumerate(order, 1):
    record_dir = output / f"{i}-{arm}"
    record_dir.mkdir()
    tree = record_dir / "tree"
    shutil.copytree(base, tree)  # Equal fixture provisioning, excluded and disclosed.
    origin = time.perf_counter_ns()
    phases = []
    record = {"arm": arm, "position": i, "outcome": "error", "phases": phases}
    def phase(name, run):
        start = time.perf_counter_ns()
        status = "success"
        try:
            return run()
        except Exception:
            status = "failure"
            raise
        finally:
            end = time.perf_counter_ns()
            phases.append({"phase": name, "start_ns": start-origin,
                           "end_ns": end-origin, "status": status})
    def cmd(name, *args):
        try:
            r = subprocess.run(args, cwd=tree, capture_output=True, timeout=240)
        except subprocess.TimeoutExpired as error:
            (record_dir / (name + ".stdout")).write_bytes(error.stdout or b"")
            (record_dir / (name + ".stderr")).write_bytes(error.stderr or b"")
            save(record_dir / (name + ".receipt.json"), {"status": "timeout"})
            raise
        (record_dir / (name + ".stdout")).write_bytes(r.stdout)
        (record_dir / (name + ".stderr")).write_bytes(r.stderr)
        save(record_dir / (name + ".receipt.json"), {"status": "exit", "code": r.returncode})
        if r.returncode:
            raise RuntimeError(f"{name} exited {r.returncode}")
        return r.stdout
    def prepare_text():
        diffs, hits = [], 0
        for name in source_paths:
            raw = (tree / name).read_bytes().decode()
            result, count = token.subn(new, raw)
            hits += count
            diffs.extend(difflib.unified_diff(raw.splitlines(keepends=True),
                result.splitlines(keepends=True), "a/" + name, "b/" + name))
        if hits != 6:
            raise RuntimeError("expected six text occurrences")
        path = record_dir / "candidate.diff"
        path.write_bytes("".join(diffs).encode())
        return path
    def install_bundle(path):
        b = json.loads(path.read_bytes())
        if {u["unit"] for u in b["files"]} != set(source_paths):
            raise RuntimeError("bundle unit scope mismatch")
        for entry in b["files"]:
            (tree / entry["unit"]).write_bytes(entry["source"].encode())
        (tree / manifest).write_bytes(b["manifest"].encode())
    try:
        phase("baseline_lock", lambda: cmd("baseline-lock", cli, "project", "lock", manifest, "--write"))
        args = manifest, source_unit, old, new
        if arm == "text":
            diff = phase("text_search_and_diff", prepare_text)
            git = "git", "-c", "core.autocrlf=false", "apply"
            phase("text_check", lambda: cmd("text-check", *git, "--check", diff))
            phase("text_write", lambda: cmd("text-write", *git, diff))
            phase("text_relock", lambda: cmd("text-relock", cli, "project", "lock", manifest, "--write"))
        else:
            plan = phase("semantic_plan", lambda: json.loads(cmd("semantic-plan", cli, "project", "rename-plan", *args)))
            bundle = record_dir / "candidate.json"
            phase("semantic_candidate", lambda: cmd("semantic-candidate", cli, "project", "rename-candidate", *args,
                "--expect-plan-sha256", plan["plan_sha256"], "--output-new", bundle))
            phase("semantic_materialize", lambda: install_bundle(bundle))
        phase("project_test", lambda: cmd("project-test", cli, "project", "test", manifest))
        artifact = record_dir / "program.aeth"
        phase("project_build", lambda: cmd("project-build", cli, "project", "build", manifest, "--output", artifact))
        behavior = phase("run", lambda: cmd("run", cli, "run", artifact))
        def acceptance():
            result = sha(artifact.read_bytes())
            if result != expected_aeth or sha(behavior) != expected_stdout:
                raise RuntimeError("unexpected artifact or output")
            return result
        record["artifact_sha256"] = phase("acceptance", acceptance)
        record["outcome"] = "pass"
    except Exception as error:
        record["error"] = f"{type(error).__name__}: {error}"
    finally:
        record["elapsed_ns"] = time.perf_counter_ns() - origin
        save(record_dir / "episode.json", record)
        results.append(record)
        print(json.dumps({"position": i, "arm": arm, "outcome": record["outcome"],
                          "elapsed_s": round(record["elapsed_ns"]/1e9, 3)}), flush=True)
save(output / "summary.json", results)
sys.exit(0 if all(x["outcome"] == "pass" for x in results) else 1)