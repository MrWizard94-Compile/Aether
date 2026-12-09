"""Compare real product CLI rename behavior on a test-bearing stdlib project."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def cli(root, *cmd, timeout=240):
    result = subprocess.run(cmd, cwd=root, capture_output=True, timeout=timeout)
    result.check_returncode()
    return result.stdout


def write(root, path, text):
    p = root / path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(text.encode() if isinstance(text, str) else text)


def main(repo, old, new, receipt):
    fixture = "stdlib-layer2.project.json"
    decl = "stdlib/json_scan.ae"
    target = "skip_scalar_end"
    rename = "scan_scalar_boundary"
    test = "stdlib/test_scalar_rename.ae"
    test_source = ('world scalar_regression\n\nimport unit "stdlib/json_scan.ae" as js\n\n'
                   'weave main [] -> Whole:\n'
                   '  bind hit <- call js.skip_scalar_end "false" 0 5\n'
                   '  bind mutable code <- 9\n'
                   '  choose same hit 5:\n'
                   '    revise code <- 0\n'
                   '  yield code\n')
    legacy = ["project", "rename-plan", "examples/project-modules/aether.project.json",
              "lib/math.ae", "double", "twice"]
    before = cli(repo, old, *legacy)
    after = cli(repo, new, *legacy)
    assert before == after, "old/no-test plan bytes changed"
    plan_id = json.loads(after)["plan_sha256"]
    with tempfile.TemporaryDirectory() as directory:
        folder = Path(directory)
        base, proposed = folder / "base", folder / "candidate"
        legacy_candidates = []
        for number, exe in enumerate((old, new)):
            out = folder / f"old-shape-{number}.json"
            cli(repo, exe, "project", "rename-candidate", *legacy[2:],
                "--expect-plan-sha256", plan_id, "--output-new", str(out))
            legacy_candidates.append(out.read_bytes())
        assert legacy_candidates[0] == legacy_candidates[1], "old/no-test bundle bytes changed"
        manifest = json.loads((repo / fixture).read_bytes())
        originals = {row["path"]: (repo / row["path"]).read_bytes().replace(b"\r\n", b"\n")
                     for row in manifest["units"]}
        manifest["units"].append({"path": test, "role": "test"})
        originals[test] = test_source.encode()
        manifest_raw = (json.dumps(manifest) + "\n").encode()
        write(base, fixture, manifest_raw)
        for name, content in originals.items():
            write(base, name, content)
        args = [fixture, decl, target, rename]
        deny = subprocess.run([old, "project", "rename-plan", *args], cwd=base,
                              capture_output=True, timeout=30)
        assert deny.returncode != 0 and b"AE-RENAME-001" in deny.stderr and b"no test entry" in deny.stderr
        plan = json.loads(cli(base, new, "project", "rename-plan", *args))
        assert [row["unit"] for row in plan["test_entries"]] == ["stdlib/import_json_test.ae", test]
        assert sum(len(row["edits"]) for row in plan["files"]) == 4
        cli(base, new, "project", "rename-candidate", *args,
            "--expect-plan-sha256", plan["plan_sha256"], "--output-new", "new.json")
        bundle = json.loads((base / "new.json").read_bytes())
        intended = dict(originals)
        intended[decl] = intended[decl].replace(b"export weave skip_scalar_end ", b"export weave scan_scalar_boundary ").replace(
            b"call skip_scalar_end ", b"call scan_scalar_boundary ")
        for caller in ("stdlib/json_canon.ae", test):
            intended[caller] = intended[caller].replace(b"call js.skip_scalar_end ", b"call js.scan_scalar_boundary ")
        actual = {row["unit"]: row["source"].encode() for row in bundle["files"]}
        assert actual == intended
        assert {p: (base / p).read_bytes() for p in originals} == originals
        assert bundle["manifest"].encode() == manifest_raw
        assert bundle["test_entries"] == [
            {"unit": row["unit"], "candidate_aeth_sha256": row["candidate_aeth_sha256"]}
            for row in plan["test_entries"]
        ]
        write(proposed, fixture, bundle["manifest"])
        for name, content in actual.items():
            write(proposed, name, content)
        cli(proposed, new, "project", "build", fixture, "--output", "new.aeth")
        assert sha((proposed / "new.aeth").read_bytes()) == bundle["candidate_aeth_sha256"]
        tests = cli(proposed, new, "project", "test", fixture).decode().replace("\r\n", "\n")
        assert "2 passed; 0 failed" in tests
        report = {
            "classification": "authored_product_regression_no_model",
            "old_cli_sha256": sha(old.read_bytes()), "new_cli_sha256": sha(new.read_bytes()),
            "legacy_no_test_plan_sha256": plan_id,
            "legacy_no_test_bundle_sha256": sha(legacy_candidates[0]),
            "legacy_refusal": deny.stderr.decode().replace("\r\n", "\n"),
            "fixture_units_sha256": {k: sha(v) for k, v in originals.items()},
            "plan_sha256": plan["plan_sha256"], "candidate_aeth_sha256": bundle["candidate_aeth_sha256"],
            "test_entries": plan["test_entries"], "test_stdout": tests, "scoped_edits": 4,
        }
    with receipt.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(report, out, sort_keys=True, indent=2)
        out.write("\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for field in ("repo", "old", "new", "receipt"):
        ap.add_argument(field, type=Path)
    args = ap.parse_args()
    main(*(p.resolve() for p in vars(args).values()))
