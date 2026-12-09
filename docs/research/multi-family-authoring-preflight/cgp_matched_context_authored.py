"""Private authored preflight, not a model run or confirmation."""
import difflib
import json
from pathlib import Path
import re
import sys
import tempfile

import semver_record_preflight as u

PIN = "f3444a4b5e10db614485d9bb58c1e71757680a73"
CASES = (
    ("runtime", "runtime_main", "games", "gm", "step_lantern", "advance_lantern_board"),
    ("foundations", "foundations_main", "save", "sv", "migrate_save_v1_to_v2", "upgrade_legacy_save"),
)

def run(repo, exe, temp, spec):
    name, main, lib, alias, old, new = spec
    project = "cgp-" + name + ".project.json"
    dir_prefix = "platforms/cgp/"
    main, lib = [dir_prefix + path + ".ae" for path in (main, lib)]
    manifest = json.loads(u.exact(repo, project))
    testunit, = [row["path"] for row in manifest["units"] if row["role"] == "test"]
    manifest["units"] = [row for row in manifest["units"] if row["role"] != "test"]
    source = {row["path"]: u.exact(repo, row["path"]) for row in manifest["units"]}
    marker = "weave main [] -> Whole:"
    assert source[main].count(marker) == 1
    sentinel = f'  speak "{old}: stable diagnostic identifier"\n'
    source[main] = source[main].replace(marker, marker+"\n"+sentinel.rstrip())
    expected = dict(source)
    expected[lib] = expected[lib].replace(f"export weave {old} ", f"export weave {new} ")
    expected[main] = expected[main].replace(f"call {alias}.{old} ", f"call {alias}.{new} ")
    assert all(expected[key] != source[key] for key in (main, lib))
    broad = {key: re.sub(r"\b"+old+r"\b", new, val) for key,val in source.items()}
    assert broad != expected
    assert sum(len(re.findall(r"\b"+old+r"\b", v)) for v in source.values()) == 3
    base, ordinary, semantic, decoy = (temp / (name+"-"+x) for x in ("base","ordinary","semantic","decoy"))
    def materialize(folder, units):
        for f, val in units.items():
            u.core.write(folder/f, val)
        u.core.write(folder/project, json.dumps(manifest)+"\n")
    def exercise(folder):
        u.core.cli(folder,exe,"project","build",project,"--output","app.aeth")
        output,_ = u.core.cli(folder,exe,"run","app.aeth")
        assert re.search(r" exited with 0(?:\n|$)", output)
        return output, u.core.sha((folder/"app.aeth").read_bytes())
    materialize(base,source)
    materialize(ordinary,source)
    materialize(decoy,broad)
    base_out,_ = exercise(base)
    bad_out,_ = exercise(decoy)
    assert sentinel.split('"')[1] in base_out and sentinel.split('"')[1].replace(old,new) in bad_out
    diff = "".join(line for key in sorted(source) for line in difflib.unified_diff(
        source[key].splitlines(keepends=True), expected[key].splitlines(keepends=True),"a/"+key,"b/"+key))
    u.core.write(ordinary/"editor.diff",diff)
    for flags in (("--check",),()):
        u.core.cli(ordinary,"git","-c","core.autocrlf=false","apply",*flags,"editor.diff")
    args = (project,lib,old,new)
    plan = json.loads(u.core.cli(base,exe,"project","rename-plan",*args)[0])
    u.core.cli(base,exe,"project","rename-candidate",*args,"--expect-plan-sha256",plan["plan_sha256"],
               "--output-new","candidate.json")
    bundle=json.loads((base/"candidate.json").read_bytes())
    actual={row["unit"]:row["source"] for row in bundle["files"]}
    assert actual==expected and all((ordinary/k).read_bytes()==v.encode() for k,v in expected.items())
    assert all((base/k).read_bytes()==v.encode() for k,v in source.items())
    materialize(semantic,actual)
    ord_out,ord_sha=exercise(ordinary)
    sem_out,sem_sha=exercise(semantic)
    assert sem_out==ord_out==base_out and sem_sha==ord_sha==bundle["candidate_aeth_sha256"]
    # Run the existing complete project suite with its test-only calls mechanically adjusted.
    full=json.loads(u.exact(repo,project))
    u.core.write(semantic/project,json.dumps(full)+"\n")
    tests=u.exact(repo,testunit)
    u.core.write(semantic/testunit,tests.replace(f"call {alias}.{old} ",f"call {alias}.{new} "))
    test_output,test_stderr=u.core.cli(semantic,exe,"project","test",project)
    return dict(project=project, declaration=lib, original=old, replacement=new,
                candidate_hash=sem_sha, source_hashes={k:u.core.sha(v.encode()) for k,v in source.items()},
                exact_matches=2, excluded_matches=1, test_output=test_output, test_stderr=test_stderr)

if __name__=="__main__":
    repo,exe,output=(Path(s).resolve() for s in sys.argv[1:])
    assert u.PIN==PIN
    with tempfile.TemporaryDirectory() as folder:
        payload=[run(repo,exe,Path(folder),case) for case in CASES]
    with output.open("x",encoding="utf-8",newline="\n") as out:
        out.write(json.dumps(payload,indent=2,sort_keys=True)+"\n")
    print(json.dumps(payload,sort_keys=True))
