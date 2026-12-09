"""Replay the quoted-block regression with a pre-fix and fixed CLI; no model."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import semver_record_preflight as case

repo, old_cli, cli, out_file = (Path(arg).resolve() for arg in sys.argv[1:])
manifest, files = case.load(repo)
expected = case.wanted_source(files)
args = (case.MANIFEST, case.LIB, case.OLD, case.NEW)
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    start, patched = root/"original", root/"patched"
    case.write_tree(start,manifest,files)
    base_text, base_aeth = case.smoke(start, old_cli)
    refused = subprocess.run([str(old_cli),"project","rename-record-plan",*args],
                             cwd=start,capture_output=True,encoding="utf-8",timeout=60)
    case.check(refused.returncode==1 and "AE-RENAME-001" in refused.stderr and
               "text literal must be followed by a space" in refused.stderr, "old CLI divergence missing")
    plan = json.loads(case.core.cli(start,cli,"project","rename-record-plan",*args)[0])
    digest = plan["plan_sha256"]
    case.core.cli(start,cli,"project","rename-record-candidate",*args,
                  "--expect-plan-sha256",digest,"--output-new","candidate.json")
    raw = (start/"candidate.json").read_bytes()
    bundle = json.loads(raw)
    data = {row["unit"]:row["source"] for row in bundle["files"]}
    case.check(data == expected, "unexpected rename edit")
    case.check(all((start/k).read_bytes() == v.encode() for k,v in files.items()), "original mutated")
    case.write_tree(patched,bundle["manifest"],data)
    new_text, new_aeth = case.smoke(patched,cli)
    case.check(new_text==base_text and new_aeth==bundle["candidate_aeth_sha256"],"runtime/artifact mismatch")
    audit = subprocess.run([sys.executable,"-B",str(repo/"tools/stage0/audit_rename_candidate.py"),
                            str(start/"candidate.json"),"--expect-bundle-sha256",case.core.sha(raw),
                            "--expect-plan-sha256",digest,"--record-values"], cwd=repo,
                           capture_output=True,check=True,timeout=180)
    report={"classification":"product regression; no model",
            "fixture_commit":case.PIN,"old_cli_sha256":case.core.sha(old_cli.read_bytes()),
            "new_cli_sha256":case.core.sha(cli.read_bytes()),"old_planner":"AE-RENAME-001",
            "baseline_aeth_sha256":base_aeth,"candidate_aeth_sha256":new_aeth,
            "plan_sha256":digest,"exact_scope_edits":11,"stdout":new_text,
            "independent_audit":json.loads(audit.stdout)}
with out_file.open("x",encoding="utf-8",newline="\n") as f:
    f.write(json.dumps(report,sort_keys=True,indent=2)+"\n")
print(json.dumps(report,sort_keys=True))
