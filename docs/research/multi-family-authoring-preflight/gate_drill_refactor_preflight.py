"""Build and check an authored rename on the shipped Gate Drill application."""
import argparse
import difflib
import json
from pathlib import Path
import re
import tempfile

import intent_rename_preflight as core

MANIFEST="gate-drill.project.json"
MAIN="showcases/gate_drill/main.ae"
DECL="showcases/gate_drill/rules.ae"
OLD="replay"
NEW="apply_event_log"
NAME=re.compile(r"(?<![a-zA-Z0-9_])"+OLD+r"(?![a-zA-Z0-9_])")


def source(repo):
    manifest=json.loads((repo/MANIFEST).read_bytes())
    names=[unit["path"] for unit in manifest["units"]]
    corpus={name:(repo/name).read_bytes().decode().replace("\r\n","\n") for name in names}
    return manifest,corpus


def expected(corpus):
    wanted=dict(corpus)
    wanted[MAIN]=corpus[MAIN].replace("call drill.replay ","call drill.apply_event_log ")
    wanted[DECL]=corpus[DECL].replace("export weave replay ","export weave apply_event_log ")
    core.checked(wanted[MAIN]!=corpus[MAIN] and wanted[DECL]!=corpus[DECL],"missing scoped targets")
    return wanted


def materialize(dest,manifest,corpus):
    for key,body in corpus.items():
        core.write(dest/key,body)
    core.write(dest/MANIFEST,manifest if isinstance(manifest,str) else json.dumps(manifest,sort_keys=True)+"\n")


def run_game(folder,exe,filename):
    core.cli(folder,exe,"project","build",MANIFEST,"--output",filename)
    message,_=core.cli(folder,exe,"run",filename)
    core.checked(bool(re.search(r" exited with 0(?:\n|$)",message)),"internal game regression")
    core.checked("Gate Drill: win, loss, bump, terminal hold, checkpoint replay" in message,
                 "user-facing replay label changed")
    return {"artifact_sha256":core.sha((folder/filename).read_bytes()),
            "terminal_output":message.strip()}


def preflight(repo,exe):
    manifest,original=source(repo)
    wanted=expected(original)
    hits={unit:len(list(NAME.finditer(txt))) for unit,txt in original.items()}
    native_source_count=original[MAIN].count("call drill.replay ")+1
    core.checked(sum(hits.values())>native_source_count,"expected an unrelated occurrence")
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        base=root/"base"
        materialize(base,manifest,original)
        core.cli(base,exe,"project","lock",MANIFEST,"--write")
        plan=json.loads(core.cli(base,exe,"project","rename-plan",MANIFEST,DECL,OLD,NEW)[0])
        core.cli(base,exe,"project","rename-candidate",MANIFEST,DECL,OLD,NEW,
                 "--expect-plan-sha256",plan["plan_sha256"],"--output-new","candidate.json")
        bundle=json.loads((base/"candidate.json").read_bytes())
        candidate={row["unit"]:row["source"] for row in bundle["files"]}
        core.checked(candidate==wanted,"native/referee bytes differ")
        core.checked(all((base/k).read_bytes().decode()==v for k,v in original.items()),
                     "original source changed")
        native=root/"native"
        core.checked(core.sha(bundle["manifest"].encode())==bundle["manifest_sha256"],"manifest mismatch")
        materialize(native,bundle["manifest"],candidate)
        ordinary=root/"ordinary"
        materialize(ordinary,manifest,original)
        patch="".join(line for unit in sorted(original) for line in difflib.unified_diff(
            original[unit].splitlines(keepends=True),wanted[unit].splitlines(keepends=True),"a/"+unit,"b/"+unit))
        core.write(ordinary/"replace.diff",patch)
        core.cli(ordinary,"git","-c","core.autocrlf=false","apply","--check","replace.diff")
        core.cli(ordinary,"git","-c","core.autocrlf=false","apply","replace.diff")
        core.cli(ordinary,exe,"project","lock",MANIFEST,"--write")
        core.checked({k:(ordinary/k).read_bytes().decode() for k in wanted}==wanted,"ordinary/referee bytes differ")
        output={key:run_game(folder,exe,"game.aeth") for key,folder in
                (("baseline",base),("semantic",native),("ordinary",ordinary))}
        core.checked(output["semantic"]==output["ordinary"],"writer runtime differs")
        core.checked(output["semantic"]["artifact_sha256"]==bundle["candidate_aeth_sha256"],
                     "bundle artifact digest mismatched")
        naive=root/"overbroad"
        global_replacement={k:NAME.sub(NEW,v) for k,v in original.items()}
        materialize(naive,manifest,global_replacement)
        core.cli(naive,exe,"project","build",MANIFEST,"--output","game.aeth")
        message,_=core.cli(naive,exe,"run","game.aeth")
        core.checked(bool(re.search(r" exited with 0(?:\n|$)",message)), "overbroad control runtime failed")
        core.checked(NEW in message and global_replacement!=wanted, "overbroad control wasn't detected")
        return {"classification":"authored controls, no inference",
                "occurrences":hits,"expected_edit_count":native_source_count,
                "scope_guard":"global substitution changes user-facing label despite exit 0",
                "outputs":output,"plan_sha256":plan["plan_sha256"],
                "input_sha256":{k:core.sha(v.encode()) for k,v in original.items()}}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("repo","aether","out"):
        parser.add_argument("--"+key,type=Path,required=True)
    args=parser.parse_args()
    data=preflight(args.repo.resolve(strict=True),args.aether.resolve(strict=True))
    with args.out.open("x",encoding="utf-8",newline="\n") as f:
        f.write(json.dumps(data,sort_keys=True,indent=2)+"\n")
    print(data)
