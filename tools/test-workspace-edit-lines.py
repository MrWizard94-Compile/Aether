#!/usr/bin/env python3
"""Offline product CLI checks for a bounded locked-workspace edit bundle."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

CLI = Path(sys.argv[1]).resolve()


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def put(root, name, value):
    dest = root / name
    dest.parent.mkdir(parents=True, exist_ok=True)
    data = value if isinstance(value, str) else json.dumps(value, indent=2) + "\n"
    dest.write_bytes(data.encode())
    return dest


def invoke(root, *args, fail=None):
    p = subprocess.run([CLI, *args], cwd=root, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, timeout=180, stdin=subprocess.DEVNULL)
    if fail is None:
        assert p.returncode == 0, p.stderr.decode()
    else:
        assert p.returncode != 0 and fail.encode() in p.stderr, (args, p.stderr)
    return p.stdout


def project(root, package, sources):
    manifest = {"schema": "aether.project/v1", "name": package, "version": "0.1.0",
                "units": [{"path": k, "role": "main" if k == "main.ae" else "lib"} for k in sources]}
    for name, value in sources.items():
        put(root, f"{package}/{name}", value)
    put(root, f"{package}/aether.project.json", manifest)


def locks(root, names):
    for name in names:
        invoke(root, "project", "lock", f"{name}/aether.project.json", "--write")
    invoke(root, "workspace", "lock", "workspace.json", "--write")


def proof(root, pkg, unit, name, stmt):
    if stmt.startswith("export weave "):
        return json.loads(invoke(root, "workspace", "source-line", "workspace.json", "--package", pkg, "--unit", unit, "--line", {"delta":"3","watch":"6"}[name]))
    return json.loads(invoke(root, "workspace", "source-line", "workspace.json", "--package", pkg,
                             "--unit", unit, "--weave", name, "--statement", stmt))


def candidate(root, packet, output, fail=None):
    put(root, "packet.json", packet)
    return invoke(root, "workspace", "edit-lines", "workspace.json", "packet.json",
                  "--output-new", output, fail=fail)


def driver(root):
    project(root, "core", {
        "main.ae": "world core_entry\n\nweave main [] -> Whole:\n  yield 0\n",
        "ops.ae": "world core_ops\n\nexport weave delta [value: Whole] -> Whole:\n  yield sum value 22\n\n"
                  "export weave watch [value: Whole] -> Whole:\n  yield sum value 1\n",
    })
    project(root, "engine", {
        "main.ae": "world engine_entry\n\nweave main [] -> Whole:\n  yield 0\n",
        "pipe.ae": 'world engine_pipe\n\nimport unit "ops.ae" from package core as c\n\n'
                   "export weave entry [] -> Whole:\n  yield call c.delta 20\n",
    })
    project(root, "app", {"main.ae": 'world app_entry\n\nimport unit "pipe.ae" from package engine as e\n\n'
                                      "weave main [] -> Whole:\n  yield call e.entry\n"})
    project(root, "observer", {"main.ae": 'world observer_entry\n\nimport unit "ops.ae" from package core as c\n\n'
                                           "weave main [] -> Whole:\n  yield call c.watch 2\n"})
    deps = {"core": [], "engine": ["core"], "app": ["core", "engine"], "observer": ["core"]}
    manifest = {"schema": "aether.workspace/v1", "name": "bundle_demo", "version": "0.1.0",
                "packages": [{"name": k, "path": k, "depends_on": v} for k, v in deps.items()]}
    put(root, "workspace.json", manifest)
    locks(root, deps)
    baseline = {p.relative_to(root).as_posix(): sha(p) for p in root.rglob("*") if p.is_file()}
    core = proof(root, "app", "core::ops.ae", "delta", "export weave delta [value: Whole] -> Whole:")
    engine = proof(root, "app", "engine::pipe.ae", "entry", "yield call c.delta 20")
    package = {"schema": "aether.workspace-edit-lines/v1", "edits": [
        {"inspected": core, "replacement": "export weave shift_value [value: Whole] -> Whole:"},
        {"inspected": engine, "replacement": "  yield call c.shift_value 21"},
    ]}
    candidate(root, package, "candidate.json")
    result = json.loads((root / "candidate.json").read_bytes())
    candidate(root, dict(package, schema="aether.workspace-edit-lines/v3"), "graph-cross-package.json")
    graph = json.loads((root / "graph-cross-package.json").read_bytes())
    assert graph.pop("schema") == "aether.workspace-line-bundle/v3"
    assert graph == {k: v for k, v in result.items() if k != "schema"}
    originals = {(x["owner"],x["unit"]):x for x in result["units"]}
    assert set(originals) == {("core","ops.ae"),("engine","pipe.ae")}
    by_pkg = {x["package"]:x for x in result["packages"]}
    assert set(by_pkg) == set(deps)
    expected = {
        "core": (root/"core/ops.ae").read_text(encoding="utf-8").replace("export weave delta", "export weave shift_value"),
        "engine": (root/"engine/pipe.ae").read_text(encoding="utf-8").replace("call c.delta 20", "call c.shift_value 21"),
    }
    for (owner,path), edit in originals.items():
        assert edit["source"] == expected[owner]
        assert edit["before_sha256"] == sha(root/owner/path)
        assert edit["candidate_sha256"] == hashlib.sha256(expected[owner].encode()).hexdigest()
    # Request order must not alter the complete serialized bundle.
    reverse = dict(package, edits=list(reversed(package["edits"])))
    candidate(root, reverse, "other.json")
    assert (root/"candidate.json").read_bytes() == (root/"other.json").read_bytes()
    raw = (root/"candidate.json").read_bytes()
    candidate(root, package, "candidate.json", fail="AE-EDIT-WRITE-002")
    assert raw == (root/"candidate.json").read_bytes()

    lone = dict(package, edits=package["edits"][:1])
    candidate(root, lone, "partial.json", fail="candidate package app main")
    assert not (root/"partial.json").exists()
    observer = proof(root, "app", "core::ops.ae", "watch", "export weave watch [value: Whole] -> Whole:")
    bad = dict(package, edits=package["edits"] + [
        {"inspected":observer,"replacement":"export weave lost_watch [value: Whole] -> Whole:"}])
    candidate(root, bad, "observer.json", fail="candidate package observer main")
    assert not (root/"observer.json").exists()
    alias = proof(root, "core", "ops.ae", "delta", "export weave delta [value: Whole] -> Whole:")
    duplicate = dict(package, edits=package["edits"] + [{"inspected":alias,"replacement":"export weave conflicting [value: Whole] -> Whole:"}])
    candidate(root, duplicate, "duplicate.json", fail="duplicate or overlapping")
    assert not (root/"duplicate.json").exists()
    stale = copy.deepcopy(package)
    stale["edits"][0]["inspected"]["catalogSha256"] = "0"*64
    candidate(root, stale, "stale.json", fail="stale or unchanged")
    assert not (root/"stale.json").exists()
    nonlib = proof(root, "app", "main.ae", "main", "yield call e.entry")
    candidate(root, dict(package, edits=[{"inspected":nonlib,"replacement":"  yield 1"}]),"nonlib.json",
              fail="only supports declared library")
    assert not (root/"nonlib.json").exists()
    own_body = proof(root, "core", "ops.ae", "watch", "yield sum value 1")
    three = dict(package, edits=package["edits"] + [
        {"inspected":own_body,"replacement":"  yield sum 1 value"}])
    candidate(root, three, "three.json")
    united = json.loads((root/"three.json").read_bytes())
    assert len(united["units"]) == 2
    core_source = next(u["source"] for u in united["units"] if u["owner"]=="core")
    assert core_source == expected["core"].replace("yield sum value 1","yield sum 1 value")
    invalid = copy.deepcopy(package)
    invalid["edits"][0]["unknown"] = True
    candidate(root, invalid, "unknown.json", fail="invalid workspace edit packet")
    candidate(root, dict(package, edits=package["edits"]*5), "too-many.json", fail="unsupported schema or edit count")
    assert not (root/"unknown.json").exists() and not (root/"too-many.json").exists()
    assert all(sha(root/p)==d for p,d in baseline.items())
    # Independently materialize the expected replacements in a disposable tree.
    for pkg in deps:
        invoke(root, "workspace", "build", "workspace.json", "--package", pkg, "--output", f"before-{pkg}.aeth")
        assert sha(root/f"before-{pkg}.aeth")==by_pkg[pkg]["before_artifact_sha256"]
    assert b"exited with 42" in invoke(root, "run", "before-app.aeth")
    for (owner,path), edit in originals.items():
        put(root, f"{owner}/{path}", expected[owner])
    locks(root, ("core","engine"))
    for pkg in deps:
        invoke(root, "workspace", "build", "workspace.json", "--package", pkg, "--output", f"after-{pkg}.aeth")
        assert sha(root/f"after-{pkg}.aeth")==by_pkg[pkg]["candidate_artifact_sha256"]
    assert b"exited with 43" in invoke(root, "run", "after-app.aeth")
    assert b"exited with 3" in invoke(root, "run", "after-observer.aeth")
    print("workspace edit-lines: two packages, four compiled mains, exact baseline/candidate bytes, 42 -> 43; negative controls passed")


def strict_coverage(root):
    lib = "world standalone\n\nexport weave example [] -> Whole:\n  yield 7\n"
    project(root, "app", {
        "main.ae": "world app_entry\n\nweave main [] -> Whole:\n  yield 42\n",
        "lib.ae": lib,
        "spare.ae": lib.replace("world standalone", "world spare"),
        "imported.ae": 'world imported\n\nimport unit "lib.ae" as l\n\n'
                       'export weave wrapped [] -> Whole:\n  yield call l.example\n',
    })
    put(root, "workspace.json", {"schema": "aether.workspace/v1", "name": "strict_coverage", "version": "0.1.0",
                                 "packages": [{"name": "app", "path": "app", "depends_on": []}]})
    locks(root, ["app"])
    baseline = {p: sha(p) for p in root.rglob("*") if p.is_file()}

    def request(unit, line, replacement, version):
        bound = json.loads(invoke(root, "workspace", "source-line", "workspace.json",
                                  "--package", "app", "--unit", unit, "--line", str(line)))
        return {"schema": "aether.workspace-edit-lines/" + version,
                "edits": [{"inspected": bound, "replacement": replacement}]}

    candidate(root, request("lib.ae", 4, "  yield 8", "v2"), "strict-good.json")
    good = json.loads((root / "strict-good.json").read_bytes())
    assert good["schema"] == "aether.workspace-line-bundle/v2"
    assert good["units"][0]["source"] == lib.replace("yield 7", "yield 8")
    assert good["packages"][0]["before_artifact_sha256"] == good["packages"][0]["candidate_artifact_sha256"]
    for name, body in (("unknown", "  yield call absent"), ("type", '  yield "not-whole"')):
        out = "strict-" + name + ".json"
        candidate(root, request("lib.ae", 4, body, "v2"), out, fail="candidate library app::lib.ae")
        assert not (root / out).exists()
        candidate(root, request("lib.ae", 4, body, "v1"), "legacy-" + name + ".json")
        old = json.loads((root / ("legacy-" + name + ".json")).read_bytes())
        assert old["schema"] == "aether.workspace-line-bundle/v1"
    first = request("lib.ae", 4, "  yield 8", "v2")
    second = request("spare.ae", 4, "  yield 9", "v2")["edits"]
    both = dict(first, edits=first["edits"] + second)
    candidate(root, both, "strict-both.json")
    candidate(root, dict(both, edits=list(reversed(both["edits"]))), "strict-reverse.json")
    data = (root / "strict-both.json").read_bytes()
    assert data == (root / "strict-reverse.json").read_bytes()
    assert [unit["unit"] for unit in json.loads(data)["units"]] == ["lib.ae", "spare.ae"]
    second_bad = request("spare.ae", 4, "  yield call absent", "v2")["edits"]
    candidate(root, dict(first, edits=first["edits"] + second_bad), "strict-both-invalid.json",
              fail="candidate library app::spare.ae")
    assert not (root / "strict-both-invalid.json").exists()
    candidate(root, request("imported.ae", 6, "  yield 8", "v2"), "strict-import.json",
              fail="strict workspace bundle requires an import-free edited library")
    assert not (root / "strict-import.json").exists()
    rename = request("lib.ae", 3, "export weave replacement [] -> Whole:", "v3")
    caller = request("imported.ae", 6, "  yield call l.replacement", "v3")
    together = dict(rename, edits=rename["edits"] + caller["edits"])
    candidate(root, together, "graph-joint.json")
    candidate(root, dict(together, edits=list(reversed(together["edits"]))), "graph-reverse.json")
    wire = (root / "graph-joint.json").read_bytes()
    assert wire == (root / "graph-reverse.json").read_bytes()
    bundle = json.loads(wire)
    assert bundle["schema"] == "aether.workspace-line-bundle/v3"
    assert bundle["packages"][0]["before_artifact_sha256"] == bundle["packages"][0]["candidate_artifact_sha256"]
    bad = request("imported.ae", 6, '  yield "invalid"', "v3")
    candidate(root, bad, "graph-invalid.json", fail="candidate library app::imported.ae")
    assert not (root / "graph-invalid.json").exists()
    assert all(sha(p) == digest for p, digest in baseline.items())
    print("strict workspace edit-lines: unused libraries checked, atomic bundle refusal and unchanged v1 controls passed")
    print("graph workspace edit-lines: coordinated local and cross-package imported libraries validated")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="aether-workspace-edit-lines-") as temp:
        driver(Path(temp))
    with tempfile.TemporaryDirectory(prefix="aether-workspace-edit-strict-") as temp:
        strict_coverage(Path(temp))
