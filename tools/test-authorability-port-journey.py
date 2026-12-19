#!/usr/bin/env python3
"""Scripted pipe → model port → real writers → separately invoked runtime judge."""
import base64
import difflib
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time

from authorability_model_port import ModelPort, encode


FILES = {"Ops": "core/ops.ae", "Pipe": "app/pipe.ae"}
EDITS = {"Ops": (4, "  yield sum value 24"), "Pipe": (6, "  yield call c.delta 19")}
CONFIG = {"core": [], "app": ["core"]}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def put(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content.encode() if isinstance(content, str) else content)


def json_file(path, content):
    put(path, encode(content) + b"\n")


def fake():
    public = json.load(sys.stdin)
    mode, answers = public["mode"], public["answers"]
    count = len(answers)
    if count == 0:
        action = {"op": "list"}
    elif count == 1:  # This ID is deliberately not in the model's unit catalog.
        action = {"op": "read", "unit": "HiddenJudge", "line": 1, "count": 1}
    elif count in (2, 3):
        action = {"op": "read", "unit": tuple(FILES)[count - 2], "line": 1, "count": 20}
    elif mode == "semantic" and count in (4, 5):
        name = tuple(FILES)[count - 4]
        action = dict(op="inspect", unit=name, line=EDITS[name][0])
    elif mode == "semantic":
        action = {"op": "submit", "semantic_packet": {
            "schema": "aether.workspace-edit-lines/v1",
            "edits": [{"inspected": x["inspection"], "replacement": EDITS[n][1]}
                      for n, x in zip(FILES, answers[4:], strict=True)],
        }}
    else:
        diffs = []
        for (name, file), response in zip(FILES.items(), answers[2:], strict=True):
            old = [x["text"] + "\n" for x in response["lines"][:-1]]
            assert response["lines"][-1]["text"] == ""
            new = old.copy()
            line, replacement = EDITS[name]
            new[line - 1] = replacement + "\n"
            diffs.extend(difflib.unified_diff(old, new, "a/" + file, "b/" + file))
        action = {"op": "submit", "diff": "".join(diffs)}
    sys.stdout.buffer.write(encode(action))


def driver(cli, run):
    run.mkdir()
    judge = run / "private-judge"
    judge.mkdir()
    sentinel = "PRIVATE_ONLY_CALIBRATION_43"
    json_file(judge / "rubric.json", {"canary": sentinel, "expected_exit_value": 43})
    judge_code = r"""from pathlib import Path
import json,re,subprocess,sys
p=subprocess.run(sys.argv[1:],capture_output=True,timeout=60)
expected=json.loads(Path("rubric.json").read_bytes())["expected_exit_value"]
values=re.findall(rb"exited with (-?[0-9]+)(?=\D|$)",p.stdout)
sys.stdout.buffer.write(p.stdout)
sys.stderr.buffer.write(p.stderr)
raise SystemExit(not(p.returncode==0 and values==[str(expected).encode()]))
"""
    put(judge / "judge.py", judge_code)
    seq = 0
    phase_dir = run / "phases"
    phase_dir.mkdir()

    def call(cwd, args, data=None, expected=0):
        nonlocal seq
        seq += 1
        stamp = time.monotonic_ns()
        error = None
        try:
            result = subprocess.run(args, input=data, cwd=cwd, capture_output=True, timeout=90)
            stdout, stderr, code = result.stdout, result.stderr, result.returncode
        except subprocess.TimeoutExpired as exc:
            stdout, stderr, code = exc.stdout or b"", exc.stderr or b"", None
            error = "timeout"
        prefix = phase_dir / f"{seq:04}"
        put(prefix.with_suffix(".stdout"), stdout)
        put(prefix.with_suffix(".stderr"), stderr)
        json_file(prefix.with_suffix(".json"), {"elapsed_ns": time.monotonic_ns() - stamp,
                  "argv": [str(a) for a in args], "cwd": str(cwd),
                  "stdout_sha256": sha(stdout), "stderr_sha256": sha(stderr), "exit": code, "error": error})
        assert code == expected, (args[1:], code, stderr)
        return stdout

    baseline = run / "baseline"
    src = {
        "core/main.ae": "world core_main\n\nweave main [] -> Whole:\n  yield 3\n",
        "core/ops.ae": "world core_ops\n\nexport weave delta [value: Whole] -> Whole:\n  yield sum value 22\n",
        "app/main.ae": 'world app_main\n\nimport unit "pipe.ae" as p\n\nweave main [] -> Whole:\n  yield call p.entry\n',
        "app/pipe.ae": 'world app_pipe\n\nimport unit "ops.ae" from package core as c\n\nexport weave entry [] -> Whole:\n  yield call c.delta 20\n',
    }
    for name, content in src.items():
        put(baseline / name, content)
    for pkg in CONFIG:
        json_file(baseline / pkg / "aether.project.json", {"schema": "aether.project/v1",
            "name": pkg, "version": "0.1.0", "units": [
                {"path": f.split("/")[1], "role": "main" if f.endswith("/main.ae") else "lib"}
                for f in src if f.startswith(pkg + "/")]})
    json_file(baseline / "workspace.json", {"schema": "aether.workspace/v1", "name": "port_fixture",
              "version": "0.1.0", "packages": [{"name": p, "path": p, "depends_on": d}
                                              for p, d in CONFIG.items()]})

    def locks(tree):
        for pkg in CONFIG:
            call(tree, [cli, "project", "lock", f"{pkg}/aether.project.json", "--write"])
        call(tree, [cli, "workspace", "lock", "workspace.json", "--write"])

    def app_build(tree, out):
        call(tree, [cli, "workspace", "build", "workspace.json", "--package", "app", "--output", out])

    locks(baseline)
    before = {p.relative_to(baseline): sha(p.read_bytes()) for p in baseline.rglob("*") if p.is_file()}
    proofs = {}
    for name, f in FILES.items():
        pkg, filename = f.split("/")
        unit = f"{pkg}::{filename}" if pkg != "app" else filename
        line = EDITS[name][0]
        proofs[name, line] = json.loads(call(baseline, [cli, "workspace", "source-line",
                         "workspace.json", "--package", "app", "--unit", unit, "--line", str(line)]))
    pairs = {}
    for arm, alias in [("text", "smith"), ("semantic", "miller")]:
        trial = run / alias
        stage = trial / "staged"
        shutil.copytree(baseline, stage)
        child = trial / "child"
        child.mkdir()
        port = ModelPort(arm, {n: src[f] for n, f in FILES.items()}, 8,
                         inspections=proofs if arm == "semantic" else None)
        answers = []
        for turn in range(8):
            outgoing = encode({"mode": arm, "answers": answers})
            assert sentinel.encode() not in outgoing and b"private-judge" not in outgoing
            got = call(child, [sys.executable, "-B", __file__, "--scripted-child"], outgoing)
            result = port.turn(got)
            assert sentinel.encode() not in result
            json_file(trial / f"turn-{turn}.json", {"input": base64.b64encode(outgoing).decode(),
                      "raw_request": base64.b64encode(got).decode(), "response": result.decode()})
            answers.append(json.loads(result))
            if port.candidate is not None:
                break
        assert answers[1] == {"error": "unknown_unit"}
        assert answers[-1] == {"accepted_for_validation": True}
        assert port.candidate is not None
        if arm == "text":
            patch = trial / "edit.diff"
            put(patch, port.candidate)
            call(stage, ["git", "-c", "core.autocrlf=false", "apply", "--check", str(patch)])
            call(stage, ["git", "-c", "core.autocrlf=false", "apply", str(patch)])
        else:
            packet = trial / "edit.json"
            put(packet, port.candidate)
            call(stage, [cli, "workspace", "edit-lines", "workspace.json", str(packet),
                         "--output-new", "bundle.json"])
            bundle = json.loads((stage / "bundle.json").read_bytes())
            changed = {f'{row["owner"]}/{row["unit"]}': row for row in bundle["units"]}
            assert set(changed) == set(FILES.values())
            for f, row in changed.items():
                assert row["before_sha256"] == before[Path(f)]
                assert row["candidate_sha256"] == sha(row["source"].encode())
                put(stage / f, row["source"])
        for f in set(src) - set(FILES.values()):
            assert (stage / f).read_bytes() == src[f].encode()
        locks(stage)
        artifact = trial / "candidate.aeth"
        app_build(stage, str(artifact))
        # The child grader receives only the candidate artifact, not an arm field.
        opaque = judge / (sha(artifact.read_bytes()) + ".aeth")
        put(opaque, artifact.read_bytes())
        call(judge, [sys.executable, "-B", "judge.py", cli, "run", str(opaque)])
        pairs[arm] = {"shared": answers[:4], "calls": len(answers),
                      "sources": {f: sha((stage / f).read_bytes()) for f in FILES.values()},
                      "artifact": sha(artifact.read_bytes())}
    assert pairs["text"]["shared"] == pairs["semantic"]["shared"]
    assert pairs["text"]["sources"] == pairs["semantic"]["sources"]
    assert pairs["text"]["artifact"] == pairs["semantic"]["artifact"]
    assert all(sha((baseline / p).read_bytes()) == h for p, h in before.items())
    work = run / "baseline.aeth"
    app_build(baseline, str(work))
    opaque = judge / (sha(work.read_bytes()) + ".aeth")
    put(opaque, work.read_bytes())
    call(judge, [sys.executable, "-B", "judge.py", cli, "run", str(opaque)], expected=1)
    json_file(run / "outcome.json", {"scope": "scripted-public-calibration", "model_calls": 0,
              "pairs": pairs, "negative": "unchanged-rejected", "phase_count": seq})
    print("Scripted pipe: equal navigation, both real writers match exact source and artifact, both pass separate judge; unchanged rejected")


if __name__ == "__main__":
    if sys.argv[1:] == ["--scripted-child"]:
        fake()
    else:
        driver(str(Path(sys.argv[1]).resolve()), Path(sys.argv[2]).resolve())