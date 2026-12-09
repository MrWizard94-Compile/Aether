"""Public, authored JSON rename calibration; no inference or held-out tasks."""
import argparse
import difflib
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

PIN = "d7413555d64493d0432a169b64dd6baf9b740648"
MANIFEST = "stdlib-layer2.project.json"
DECL = "stdlib/json_scan.ae"
CALLER = "stdlib/json_canon.ae"
MAIN = "stdlib/layer2_main.ae"
CASE = re.compile(r"\bskip_scalar_end\b", re.ASCII)
NEW = "scan_scalar_boundary"


def check(condition, message):
    if not condition:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def cli(path, *args, status=0):
    p = subprocess.run(args, cwd=path, capture_output=True, timeout=180)
    out = p.stdout.decode("utf-8").replace("\r\n", "\n")
    err = p.stderr.decode("utf-8").replace("\r\n", "\n")
    if status is not None:
        check(p.returncode == status, f"{args[1:]}: {p.returncode}\n{out}{err}")
    return p.returncode, out, err


def rename(text, token):
    check(text.count(token) == 1, "authored identifier not unique")
    return text.replace(token, token.replace("skip_scalar_end", NEW), 1)


def attempt(repo, aether, root):
    def read(name):
        return cli(repo, "git", "show", f"{PIN}:{name}")[1]

    manifest = json.loads(read(MANIFEST))
    sources = {u["path"]: read(u["path"]) for u in manifest["units"]}
    sentinel = '  speak "skip_scalar_end: stable diagnostic"'
    marker = "weave main [] -> Whole:\n"
    check(sources[MAIN].count(marker) == 1, "main probe insertion drift")
    sources[MAIN] = sources[MAIN].replace(marker, marker + sentinel + "\n")
    wanted = dict(sources)
    wanted[DECL] = rename(rename(sources[DECL], "export weave skip_scalar_end "), "call skip_scalar_end ")
    wanted[CALLER] = rename(sources[CALLER], "call js.skip_scalar_end ")
    check(sum(len(CASE.findall(x)) for x in sources.values()) == 4, "unexpected lexical token")
    broad = {k: CASE.sub(NEW, v) for k, v in sources.items()}
    partial = dict(wanted)
    partial[CALLER] = sources[CALLER]

    def materialize(tag, units):
        base = root / tag
        for name, body in {**units, MANIFEST: json.dumps(manifest) + "\n"}.items():
            dest = base / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(body.encode("utf-8"))
        return base

    def exercise(base, text, run_tests=True):
        cli(base, aether, "project", "build", MANIFEST, "--output", "app.aeth")
        _, runtime, _ = cli(base, aether, "run", "app.aeth")
        check("exited with 0" in runtime and text in runtime, "wrong app result")
        tests = cli(base, aether, "project", "test", MANIFEST)[1] if run_tests else None
        return {"artifact_sha256": sha((base/"app.aeth").read_bytes()), "test_output": tests}

    full_base = materialize("full-base", sources)
    args = MANIFEST, DECL, "skip_scalar_end", NEW
    denied, out, err = cli(full_base, aether, "project", "rename-plan", *args, status=None)
    check(denied != 0 and "AE-RENAME-001" in err and "no test entry" in err,
          "unexpected full-project semantic preflight result")
    base = materialize("base", sources)
    edit_manifest = {**manifest, "units": [u for u in manifest["units"] if u["role"] != "test"]}
    (base / MANIFEST).write_bytes((json.dumps(edit_manifest) + "\n").encode())
    ordinary = materialize("git", sources)
    decoy = materialize("collateral", broad)
    incomplete = materialize("partial", partial)
    stable = sentinel.split('"')[1]
    original_result = exercise(full_base, stable)
    broad_result = exercise(decoy, stable.replace("skip_scalar_end", NEW), False)
    check((decoy / MAIN).read_bytes() != wanted[MAIN].encode(), "collateral negative escaped scope")
    partial_code, partial_stdout, partial_stderr = cli(
        incomplete, aether, "project", "build", MANIFEST, "--output", "app.aeth", status=None
    )
    check(partial_code != 0 and not (incomplete/"app.aeth").exists(), "missing caller emitted artifact")
    diff = "".join(line for k in sorted(sources) for line in difflib.unified_diff(
        sources[k].splitlines(keepends=True), wanted[k].splitlines(keepends=True), "a/"+k, "b/"+k))
    (ordinary/"change.diff").write_bytes(diff.encode())
    cli(ordinary, "git", "-c", "core.autocrlf=false", "apply", "--check", "change.diff")
    cli(ordinary, "git", "-c", "core.autocrlf=false", "apply", "change.diff")

    plan = json.loads(cli(base, aether, "project", "rename-plan", *args)[1])
    cli(base, aether, "project", "rename-candidate", *args,
        "--expect-plan-sha256", plan["plan_sha256"], "--output-new", "candidate.json")
    bundle = json.loads((base/"candidate.json").read_bytes())
    actual = {row["unit"]: row["source"] for row in bundle["files"]}
    edit_keys = {u["path"] for u in edit_manifest["units"]}
    check(actual == {k: wanted[k] for k in edit_keys},
          "semantic writer differs from independent intended edits within its editor manifest")
    for k in sources.keys() - edit_keys:
        check(wanted[k] == sources[k], "excluded test has a reference that must be edited")
        actual[k] = sources[k]
    for k in sources:
        check((base/k).read_bytes() == sources[k].encode(), "base modified")
        check((ordinary/k).read_bytes() == wanted[k].encode(), "unexpected Git scope")
    semantic_result = exercise(materialize("semantic", actual), stable)
    ordinary_result = exercise(ordinary, stable)
    check(semantic_result == ordinary_result, "writers disagree at runtime")
    check(semantic_result["artifact_sha256"] == bundle["candidate_aeth_sha256"], "artifact pin drift")
    return {
        "classification": "public-authored-calibration-only",
        "source_commit": PIN, "cli_sha256": sha(aether.read_bytes()),
        "fixture_sha256": {k: sha(v.encode()) for k, v in sources.items()},
        "plan_sha256": plan["plan_sha256"], "scope": {"semantic_edits": 3, "diagnostic_exclusions": 1},
        "full_manifest_semantic_setup_refusal": {"exit": denied, "stdout": out, "stderr": err},
        "recovery": "Rename on disposable no-test manifest, restore unchanged test role for validation.",
        "baseline": original_result, "git": ordinary_result, "semantic": semantic_result,
        "all_matches": {"scope_rejected": True, "runtime": broad_result},
        "missing_caller": {
            "exit": partial_code,
            "stdout": partial_stdout.replace(str(incomplete), "<CANDIDATE>"),
            "stderr": partial_stderr.replace(str(incomplete), "<CANDIDATE>"),
            "artifact_exists": False,
        },
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("repo", "aether", "report"):
        p.add_argument(name, type=Path)
    a = p.parse_args()
    with tempfile.TemporaryDirectory() as scratch:
        report = attempt(a.repo.resolve(), a.aether.resolve(), Path(scratch))
    with a.report.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(report, out, indent=2, sort_keys=True)
        out.write("\n")


if __name__ == "__main__":
    main()
