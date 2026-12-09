"""Authored calibration for an exact stdlib record rename; no model calls."""
import argparse
import difflib
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import intent_rename_preflight as core

PIN = "f3444a4b5e10db614485d9bb58c1e71757680a73"
MANIFEST = "stdlib-crypto-graph.project.json"
LIB, MAIN = "stdlib/semver.ae", "stdlib/crypto_graph_main.ae"
OLD, NEW = "semver_ver", "parsed_version"
TOKEN = re.compile(r"\b" + OLD + r"\b", re.ASCII)


def exact(repo, name):
    return subprocess.check_output(["git", "-C", str(repo), "show", f"{PIN}:{name}"]).decode()


def load(repo):
    manifest = json.loads(exact(repo, MANIFEST))
    manifest["units"] = [u for u in manifest["units"] if u["role"] != "test" and u["path"] != "stdlib/text_ext.ae"]
    before = {u["path"]:exact(repo,u["path"]) for u in manifest["units"]}
    # Add a typed consumer and a public text sentinel, only in disposable copies.
    marker = '  yield out\n'
    check(before[MAIN].count(marker) == 1, "unexpected fixture shape")
    before[MAIN] = before[MAIN].replace(marker,
        '  choose call checked_version borrow v:\n'
        '    speak "semver_ver: version record accepted"\n'
        '  yield out\n\n'
        'weave checked_version [borrow candidate: sv.semver_ver] -> Truth:\n'
        '  yield field borrow candidate valid\n')
    return manifest,before


def check(ok, message):
    if not ok:
        raise ValueError(message)


def wanted_source(before):
    wanted = dict(before)
    wanted[MAIN] = before[MAIN].replace(": sv.semver_ver]", ": sv.parsed_version]")
    spellings = ("export record semver_ver", "-> semver_ver:", "make semver_ver ",
                 ": semver_ver,", ": semver_ver]")
    for spelling in spellings:
        wanted[LIB] = wanted[LIB].replace(spelling,spelling.replace(OLD,NEW))
    check(sum(len(TOKEN.findall(x)) for x in before.values()) == 12, "occurrence inventory changed")
    check(sum(len(TOKEN.findall(x)) for x in wanted.values()) == 1, "scope guard changed")
    return wanted


def write_tree(path, manifest, files):
    for name, contents in files.items():
        core.write(path/name,contents)
    core.write(path/MANIFEST, manifest if isinstance(manifest,str) else json.dumps(manifest)+"\n")


def smoke(path, cli):
    core.cli(path,cli,"project","build",MANIFEST,"--output","result.aeth")
    out,_ = core.cli(path,cli,"run","result.aeth")
    check(bool(re.search(r" exited with 0(?:\n|$)",out)), "runtime check failed")
    return out.strip(),core.sha((path/"result.aeth").read_bytes())


def preflight(repo,cli):
    manifest,before = load(repo)
    rejected = dict(before)
    original = next(x for x in before[MAIN].splitlines()
                    if x.startswith('  choose same borrow res "') and x.endswith('":'))
    literal = original.removeprefix("  choose same borrow res ")[:-1]
    before[MAIN] = before[MAIN].replace(original,
        "  bind expected_text <- "+literal+"\n  choose same borrow res borrow expected_text:")
    expected = wanted_source(before)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        base,text,semantic,broad = (root/n for n in ("base","text","semantic","broad"))
        literal_dir = root/"inline_literal"
        write_tree(literal_dir,manifest,rejected)
        literal_out,_ = smoke(literal_dir,cli)
        failed = subprocess.run([str(cli),"project","rename-record-plan",MANIFEST,LIB,OLD,NEW],
            cwd=literal_dir,capture_output=True,text=True,encoding="utf-8",timeout=60)
        check(failed.returncode==1 and "AE-RENAME-001" in failed.stderr and
              "text literal must be followed by a space or the end of its expression" in failed.stderr,
              "expected planner/build divergence not reproduced")
        write_tree(base,manifest,before)
        write_tree(text,manifest,before)
        write_tree(broad,manifest,{k:TOKEN.sub(NEW,v) for k,v in before.items()})
        base_out,_ = smoke(base,cli)
        args = (MANIFEST,LIB,OLD,NEW)
        plan = json.loads(core.cli(base,cli,"project","rename-record-plan",*args)[0])
        check(plan["schema"]=="aether.project-record-rename-plan/v1","wrong planner")
        core.cli(base,cli,"project","rename-record-candidate",*args,
                 "--expect-plan-sha256",plan["plan_sha256"],"--output-new","candidate.json")
        raw = (base/"candidate.json").read_bytes()
        bundle = json.loads(raw)
        source = {r["unit"]:r["source"] for r in bundle["files"]}
        check(source == expected,"semantic candidate differs from authored independent scope")
        check(all((base/k).read_bytes()==v.encode() for k,v in before.items()),"original mutated")
        write_tree(semantic,bundle["manifest"],source)
        diff = "".join(line for name in sorted(before) for line in difflib.unified_diff(
            before[name].splitlines(keepends=True),expected[name].splitlines(keepends=True),
            "a/"+name,"b/"+name))
        core.write(text/"ordinary.diff",diff)
        core.cli(text,"git","-c","core.autocrlf=false","apply","--check","ordinary.diff")
        core.cli(text,"git","-c","core.autocrlf=false","apply","ordinary.diff")
        check(all((text/k).read_bytes()==v.encode() for k,v in expected.items()),"Git patch mismatch")
        sem_out,sem_sha = smoke(semantic,cli)
        text_out,text_sha = smoke(text,cli)
        broad_out,_ = smoke(broad,cli)
        check(sem_out==text_out==base_out==literal_out and sem_sha==text_sha==bundle["candidate_aeth_sha256"],
              "writer disagreement")
        check(OLD+": version record accepted" in sem_out and NEW+": version record accepted" in broad_out,
              "global negative control did not alter the public sentinel")
        result = subprocess.run([sys.executable,"-B",str(repo/"tools/stage0/audit_rename_candidate.py"),
            str(base/"candidate.json"),"--expect-bundle-sha256",core.sha(raw),
            "--expect-plan-sha256",plan["plan_sha256"],"--record-values"],
            cwd=repo,capture_output=True,check=True,timeout=180)
        return {"classification":"authored controls; no inference","source_commit":PIN,
                "input_sha256":{k:hashlib.sha256(v.encode()).hexdigest() for k,v in before.items()},
                "plan_sha256":plan["plan_sha256"],"candidate_aeth_sha256":sem_sha,
                "exact_scope_edits":11,"stdout":sem_out,
                "overbroad_stdout":broad_out,"independent_audit":json.loads(result.stdout),
                "negative_controls":["initial unreferenced text_ext unit refused AE-RENAME-001",
                    "inline text literal under choose builds and runs but plan rejects AE-RENAME-001"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for n in ("repo","aether","out"):
        parser.add_argument("--"+n,type=Path,required=True)
    a = parser.parse_args()
    evidence = preflight(a.repo.resolve(strict=True),a.aether.resolve(strict=True))
    with a.out.open("x",encoding="utf-8",newline="\n") as f:
        f.write(json.dumps(evidence,sort_keys=True,indent=2)+"\n")
    print(json.dumps(evidence,sort_keys=True))
