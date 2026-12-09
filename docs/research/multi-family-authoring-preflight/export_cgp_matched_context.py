"""Replay observed CGP qualification proposals and export exact archival bytes."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import tempfile

import run_cgp_matched_context as r


def read(path):
    return json.loads(path.read_bytes())


def require(ok, message):
    if not ok:
        raise ValueError(message)


def archive(a):
    freeze=read(a.live/"freeze.json")
    results=read(a.live/"results.json")
    require(r.rt.digest(a.authored)==r.RECEIPT,"wrong controls")
    require(r.rt.digest(a.aether)==r.COMPILER,"wrong compiler")
    require(freeze["driver_sha256"]==r.rt.digest(Path(r.__file__)),"wrong runner")
    evidence=read(a.authored)
    cases={n:r.Case(a.repo,n,next(x for x in evidence if x["project"]==f"cgp-{n}.project.json")) for n in r.TYPES}
    require(len(results)==len(freeze["order"])==len(r.ALLOCATION),"missing allocated episodes")
    listed={"freeze.json","results.json"}
    summary=[]
    for raw,(name,arm),slot in zip(results,r.ALLOCATION,freeze["order"]):
        case=cases[name]
        require(slot=={"case":name,"arm":arm,"request":case.request(arm)},"frozen request changed")
        path=a.live/(name+"-"+arm)
        require(raw==read(path/"result.json") and (raw["case"],raw["arm"])==(name,arm),"slot record mismatch")
        require(read(path/"request.json")==slot["request"],"stored prompt drift")
        present={x.name for x in path.iterdir() if x.is_file()}
        expected={"request.json","result.json","runtime.log"}
        response=path/"response.json"
        replay="unavailable (transport)"
        if response.exists():
            expected.add("response.json")
            reply=read(response)
            choice=reply["choices"][0]
            require(raw["usage"]==reply.get("usage") and raw["finish_reason"]==choice.get("finish_reason"),"usage drift")
            try:
                selection=case.interpret(choice["message"].get("content") or "",arm)
            except (ValueError,TypeError):
                require(raw["outcome"]=="invalid_action","invalid response did not match record")
                replay="same invalid action"
            else:
                expected.add("selection.json")
                require(selection==read(path/"selection.json") or list(selection)==read(path/"selection.json"),"selection drift")
                known={"selection.diff"} if arm=="ordinary" else {"plan.json","candidate-bundle.json"}
                expected.update(known & present)
                expected.update({"candidate-source.json","judge.json"} & present)
                if raw["outcome"] not in ("writer_refused","runtime_error"):
                    with tempfile.TemporaryDirectory() as tmp:
                        top=Path(tmp)
                        (top/"receipts").mkdir()
                        status,judge=case.apply_score(arm,selection,a.aether,top/"sandbox",top/"receipts")
                        require(status==raw["outcome"],"replayed outcome differs")
                        original=read(path/"judge.json")
                        for key in ("scope_exact","aeth_sha256","run_stdout","test_stdout"):
                            require(judge.get(key)==original.get(key),"replayed judge divergence: "+key)
                        for namexy in (known|{"candidate-source.json"}) & present:
                            require((path/namexy).read_bytes()==(top/"receipts"/namexy).read_bytes(),"candidate replay bytes differ")
                    replay="same edit and grade"
                else:
                    replay="recorded writer or runtime failure; not recast as an exclusion"
        else:
            require(raw["outcome"]=="runtime_error","missing reply without terminal runtime result")
        require(present==expected,"unaccounted slot files")
        listed.update(path.name+"/"+x for x in present)
        summary.append(dict(case=name,arm=arm,outcome=raw["outcome"],verification=replay))
    require(listed=={x.relative_to(a.live).as_posix() for x in a.live.rglob("*") if x.is_file()},"unexpected artifact")
    staged=[]
    for name in sorted(listed):
        raw=(a.live/name).read_bytes()
        clean=raw
        for prefix in (str(a.live.parent),str(Path.home())):
            clean=clean.replace(prefix.encode(),b"<WORKSTATION>")
            clean=clean.replace(json.dumps(prefix)[1:-1].encode(),b"<WORKSTATION>")
        require(not re.search(rb"[A-Za-z]:\\\\+Users\\\\+|gh[pousr]_[a-z0-9]{20,}|sk-[a-z0-9_-]{20,}|-----BEGIN .*PRIVATE KEY",
                              clean,re.I),"unreviewed private value")
        staged.append((name,clean,dict(path=name,size_bytes=len(clean),sha256=hashlib.sha256(clean).hexdigest(),
                                       original_sha256=hashlib.sha256(raw).hexdigest(),redacted=raw!=clean)))
    a.dest.mkdir()
    for name,clean,_ in staged:
        target=a.dest/name
        target.parent.mkdir(exist_ok=True,parents=True)
        target.write_bytes(clean)
    r.rt.put(a.dest/"artifact-manifest.json",[row for _,_,row in staged])
    r.rt.put(a.dest/"replay-summary.json",summary)
    (a.dest/".gitattributes").write_bytes(b"*.json -text -whitespace\n*.log -text -whitespace\n*.diff -text -whitespace\n")
    print(json.dumps(dict(artifacts=len(staged),redacted=sum(row["redacted"] for _,_,row in staged),replay=summary),
                     sort_keys=True),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("live","dest","authored","aether","repo"):
        p.add_argument("--"+name,type=Path,required=True)
    a=p.parse_args()
    for key in ("live","dest","authored","aether","repo"):
        setattr(a,key,getattr(a,key).resolve())
    archive(a)
