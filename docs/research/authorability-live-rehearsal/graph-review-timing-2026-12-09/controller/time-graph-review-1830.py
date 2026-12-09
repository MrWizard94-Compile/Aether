"""Same-binary paired timing of separate and retained project rename."""
import hashlib
import json
from pathlib import Path
import queue
import threading
import shutil
import subprocess
import sys
import time

root, checkout, output = (Path(x).resolve() for x in sys.argv[1:4])
output.mkdir()
base = output / "baseline"
base.mkdir()
cli = root / "workspace-edit-1230-cargo/debug/aether.exe"
published = "046acab0cb161dbc703ec2d9414bb1c63913f5e8"
manifest = "stdlib-crypto-graph.project.json"
source_unit = "stdlib/graph.ae"
old, new = "topo_sort", "stable_topological_order"
expected_aeth = "210f3e9275073b48d13d385aabc5c6d979a6f6fa8a674213773bed0adeae8728"
expected_cli = sys.argv[4]
expected_stdout = "d61669cfdce0cbaf411cfccb294d0a3220a33059b11c92f1a9b10365501997d2"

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
order = ("separate", "review", "review", "separate")
save(output / "frozen.json", {"published": published, "cli_sha256": expected_cli, "expected_artifact_sha256": expected_aeth,
    "output_sha256": expected_stdout, "order": order, "mode": "authored_only", "subprocess_timeout_seconds": 240,
    "inputs": {n: sha((base / n).read_bytes()) for n in [manifest, *source_paths]}})
results = []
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
    child = None
    def start_review(args, bundle):
        global child
        child = subprocess.Popen([cli, "project", "rename-review", *args,
            "--output-new", bundle], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, cwd=tree)
        lines = queue.Queue()
        worker = threading.Thread(target=lambda: lines.put(child.stdout.readline()), daemon=True)
        worker.start()
        raw = lines.get(timeout=240)
        worker.join()
        (record_dir / "review-plan.stdout").write_bytes(raw)
        if not raw:
            raise RuntimeError("retained review returned no plan")
        if bundle.exists():
            raise RuntimeError("candidate published before approval")
        return json.loads(raw)
    def finish_review(plan):
        stdout, stderr = child.communicate((plan["plan_sha256"] + "\n").encode(), timeout=240)
        (record_dir / "review-approval.stdout").write_bytes(stdout)
        (record_dir / "review-approval.stderr").write_bytes(stderr)
        save(record_dir / "review-approval.receipt.json", {"status":"exit","code":child.returncode})
        if child.returncode or stdout:
            raise RuntimeError("retained approval failed or printed extra stdout")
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
        bundle = record_dir / "candidate.json"
        if arm == "separate":
            plan = phase("separate_plan", lambda: json.loads(cmd("separate-plan", cli, "project", "rename-plan", *args)))
            phase("separate_candidate", lambda: cmd("separate-candidate", cli, "project", "rename-candidate", *args,
                "--expect-plan-sha256", plan["plan_sha256"], "--output-new", bundle))
        else:
            plan = phase("review_plan", lambda: start_review(args, bundle))
            phase("review_approval", lambda: finish_review(plan))
        record["bundle_sha256"] = sha(bundle.read_bytes())
        record["plan_sha256"] = plan["plan_sha256"]
        phase("materialize", lambda: install_bundle(bundle))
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
        if child is not None and not (record_dir / "review-approval.receipt.json").exists():
            stopped = child.poll() is None
            if stopped:
                child.kill()
            out, err = child.communicate()
            (record_dir / "child-stop.stdout").write_bytes(out)
            (record_dir / "child-stop.stderr").write_bytes(err)
            save(record_dir / "child-stop.receipt.json", {"owned_kill":stopped,"code":child.returncode})
        record["elapsed_ns"] = time.perf_counter_ns() - origin
        save(record_dir / "episode.json", record)
        results.append(record)
        print(json.dumps({"position": i, "arm": arm, "outcome": record["outcome"],
                          "elapsed_s": round(record["elapsed_ns"]/1e9, 3)}), flush=True)
save(output / "summary.json", results)
passed = [x for x in results if x["outcome"] == "pass"]
assert not passed or len({(r["bundle_sha256"], r["plan_sha256"]) for r in passed}) == 1
sys.exit(0 if all(x["outcome"] == "pass" for x in results) else 1)