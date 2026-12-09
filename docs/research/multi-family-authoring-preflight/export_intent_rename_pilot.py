"""Reconstruct and inventory every observed tool turn in the arena rename pilot."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import tempfile

import run_intent_rename_pilot as r


def read(path):
    return json.loads(path.read_bytes())


def require(condition,label):
    if not condition:
        raise ValueError(label)


def validate(live,exe,repo):
    freeze,results=read(live/"freeze.json"),read(live/"results.json")
    files={"freeze.json","results.json"}
    t,pin=r.t,r.pin
    modules=(r,t,t.fixture,t.base,pin,pin.previous,pin.previous.previous)
    sources=[Path(m.__file__) for m in modules]+[pin.previous.previous.RUNTIME_SUPPORT,
             Path(r.__file__).with_name("run_typed_edit_pilot.py")]
    require({x.name:r.rt.digest(x) for x in sources}==freeze["sources"],"frozen source changed")
    require(r.rt.digest(exe)==freeze["compiler_sha256"]==pin.EXE and
            freeze["model_sha256"]==pin.MODEL and freeze["runtime_sha256"]==pin.SERVER,
            "frozen toolchain changed")
    require(freeze["compiler_commit"]==pin.PRODUCT and freeze["turn_limit"]==t.CAP and
            freeze["max_tokens"]==r.TOKENS and freeze["response_bytes"]==t.BYTES and
            freeze["seed"]==r.SEED and freeze["context"]==r.CX and
            freeze["timeout_seconds"]==r.TIMEOUT and freeze["cold_slot"] is True and freeze["threads"]==4,
            "frozen limits changed")
    require(freeze["runtime_cases"]==[list(row) for row in t.fixture.CASES],"judge inputs changed")
    require(len(results)==len(freeze["allocation"])==len(r.ORDER),"missing allocated slots")
    with tempfile.TemporaryDirectory() as tmp:
        for arm,slot,out in zip(r.ORDER,freeze["allocation"],results):
            root=live/arm
            msg=r.messages(arm)
            require(slot=={"arm":arm,"request":r.request(arm,msg,1)},"frozen allocation differs")
            require(read(root/"result.json")==out and out["arm"]==arm,"stored result differs")
            require(len(out["turns"])<=t.CAP,"action limit exceeded")
            files.update((arm+"/result.json",arm+"/runtime.log"))
            state=t.Session(Path(tmp)/arm,exe,repo,arm)
            require(state.initial==freeze["unit_sources"] and
                    {k:t.fixture.sha(v.encode()) for k,v in state.initial.items()}==freeze["unit_sha256"],
                    "initial source changed")
            for ix,row in enumerate(out["turns"],1):
                request,reply,tool,candidate=(root/f"{ix:02d}-{part}.json" for part in
                                             ("request","response","tool","candidate"))
                require(row["step"]==ix and read(request)==r.request(arm,msg,ix),"action request differs")
                files.add(arm+"/"+request.name)
                if not reply.exists():
                    require(out["outcome"]=="runtime_error" and ix==len(out["turns"]) and not tool.exists(),
                            "missing reply outside terminal transport failure")
                    continue
                files.add(arm+"/"+reply.name)
                response=read(reply)
                if "usage" in row or tool.exists():
                    require(row["usage"]==response.get("usage") and
                            row["finish_reason"]==response["choices"][0].get("finish_reason"),"response metadata differs")
                if not tool.exists():
                    require(out["outcome"]=="runtime_error" and ix==len(out["turns"]),"missing action receipt")
                    continue
                files.add(arm+"/"+tool.name)
                raw=response["choices"][0]["message"].get("content") or ""
                feedback=read(tool)
                require(state.handle(raw)==feedback,"tool action replay differs")
                if feedback["status"]=="candidate_saved":
                    require(read(candidate)==state.candidate,"altered saved candidate")
                    files.add(arm+"/"+candidate.name)
                msg=msg+[{"role":"assistant","content":raw},{"role":"user","content":
                          "Tool response: "+r.compact(feedback)+"\nGive the next action."}]
            final=root/"candidate.json"
            if final.exists():
                require(read(final)==state.candidate,"altered final candidate")
                files.add(arm+"/"+final.name)
            if out["outcome"]!="runtime_error":
                require((state.candidate is not None)==final.exists(),"candidate missing")
                require(out["termination"]==("finish" if state.finished else "cap"),"termination differs")
                require(t.score(state)==out["outcome"],"terminal trial score differs")
    require({f.relative_to(live).as_posix() for f in live.rglob("*") if f.is_file()}==files,
            "unaccounted live artifacts")
    return sorted(files),results


def export(live,dest,exe,repo):
    files,results=validate(live,exe,repo)
    prepared=[]
    for name in files:
        raw=(live/name).read_bytes()
        clean=raw
        for prefix in (str(live.parent),str(Path.home())):
            clean=clean.replace(prefix.encode(),b"<WORKSTATION>")
            clean=clean.replace(json.dumps(prefix)[1:-1].encode(),b"<WORKSTATION>")
        require(not re.search(rb"[A-Za-z]:\\\\+Users\\\\+|gh[pousr]_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{20,}|-----BEGIN .*PRIVATE KEY",
                              clean,re.I),"unreviewed private value")
        prepared.append((name,clean,dict(path=name,size_bytes=len(clean),
          sha256=hashlib.sha256(clean).hexdigest(),original_sha256=hashlib.sha256(raw).hexdigest(),
          redacted=raw!=clean)))
    dest.mkdir()
    for name,clean,_ in prepared:
        target=dest/name
        target.parent.mkdir(exist_ok=True,parents=True)
        target.write_bytes(clean)
    r.rt.put(dest/"artifact-manifest.json",[row for _,_,row in prepared])
    (dest/".gitattributes").write_bytes(b"*.json -text -whitespace\n*.log -text -whitespace\n")
    print(len(prepared),[(x["arm"],x["outcome"],len(x["turns"])) for x in results])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("live","dest","aether","repo"):
        parser.add_argument("--"+key,type=Path,required=True)
    args=parser.parse_args()
    export(args.live.resolve(strict=True),args.dest.resolve(),
           args.aether.resolve(strict=True),args.repo.resolve(strict=True))
