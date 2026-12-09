"""Inventory the live typed-pilot archive and reproduce requests and actions."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import tempfile

import run_typed_edit_pilot as r


def read(path):
    return json.loads(path.read_bytes())


def require(condition,label):
    if not condition:
        raise ValueError(label)


def validate(live,exe):
    freeze,results=read(live/"freeze.json"),read(live/"results.json")
    files={"freeze.json","results.json"}
    t=r.tools
    require(r.rt.digest(exe)==r.pinned.EXE,"compiler differs from frozen build")
    require(len(results)==len(freeze["allocation"])==len(r.ALLOC),"incomplete allocation")
    modules=[r,t,t.base,t.routes,t.full,t.p,t.p.cal,r.pinned,r.pinned.previous,r.pinned.previous.previous]
    paths=[Path(m.__file__) for m in modules]+[r.pinned.previous.previous.RUNTIME_SUPPORT]
    require({p.name:r.rt.digest(p) for p in paths}==freeze["sources"],"frozen sources differ")
    require((freeze["model_sha256"],freeze["runtime_sha256"],freeze["compiler_sha256"],
             freeze["tools_per_episode"],freeze["generation_tokens"],freeze["cold_slots"])==
            (r.pinned.MODEL,r.pinned.SERVER,r.pinned.EXE,t.CAP,r.TOKEN_LIMIT,True),"runtime contract differs")
    with tempfile.TemporaryDirectory() as tmp:
        for slot,((i,arm,seed),allocated,out) in enumerate(zip(r.ALLOC,freeze["allocation"],results),1):
            f=t.FIXTURES[i]
            task=f.task.slug
            name=f"{slot:02d}-{task}-{arm}"
            root=live/name
            msg=r.prompt(f,arm)
            identity={"task":task,"arm":arm,"seed":seed}
            require(all(out[k]==v==allocated[k] for k,v in identity.items()),"slot order or identity differs")
            require(allocated["request"]==r.request(arm,msg,seed,1),"frozen prompt differs")
            require(allocated["initial"]==f.task.sources(f.task.old) and
                    allocated["evaluation"]==[list(row) for row in f.task.cases],"frozen fixture differs")
            require(read(root/"result.json")==out,"per-slot result differs")
            files.update((name+"/result.json",name+"/runtime.log"))
            require(len(out["turns"])<=t.CAP,"action limit exceeded")
            state=t.Session(Path(tmp)/name,exe,f,arm)
            for count,row in enumerate(out["turns"],1):
                stem=f"{count:02d}"
                req,reply,tool,candidate=(root/f"{stem}-{s}.json" for s in
                                          ("request","response","tool","candidate"))
                require(row["step"]==count and read(req)==r.request(arm,msg,seed,count),"issued request differs")
                files.add(name+"/"+req.name)
                if not reply.exists():
                    require(out["outcome"]=="runtime_error" and count==len(out["turns"]) and not tool.exists(),
                            "missing nonterminal model reply")
                    continue
                files.add(name+"/"+reply.name)
                observed=read(reply)
                if "usage" in row or tool.exists():
                    require(row.get("usage")==observed.get("usage"),"reported usage differs")
                if not tool.exists():
                    require(out["outcome"]=="runtime_error" and count==len(out["turns"]),"missing tool receipt")
                    continue
                files.add(name+"/"+tool.name)
                raw=observed["choices"][0]["message"].get("content") or ""
                feedback=read(tool)
                require(feedback==state.handle(raw),"tool replay differs")
                if feedback["status"]=="candidate_saved":
                    files.add(name+"/"+candidate.name)
                    require(read(candidate)==state.candidate,"saved candidate differs")
                msg=msg+[{"role":"assistant","content":raw},{"role":"user","content":
                          "Tool response: "+r.compact(feedback)+"\nGive the next action."}]
            final=root/"candidate.json"
            if final.exists():
                files.add(name+"/"+final.name)
                require(read(final)==state.candidate,"final candidate differs")
            if out["outcome"]!="runtime_error":
                require((state.candidate is not None)==final.exists(),"missing final candidate")
                require(out["termination"]==("finish" if state.finished else "cap"),"termination differs")
                require(t.score(state)==out["outcome"],"final judge differs")
    present={x.relative_to(live).as_posix() for x in live.rglob("*") if x.is_file()}
    require(present==files,"unaccounted live files")
    return sorted(files),results


def export(live,dest,exe):
    files,results=validate(live,exe)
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
        path=dest/name
        path.parent.mkdir(exist_ok=True,parents=True)
        path.write_bytes(clean)
    r.rt.put(dest/"artifact-manifest.json",[row for _,_,row in prepared])
    (dest/".gitattributes").write_bytes(b"*.json -text -whitespace\n*.log -text -whitespace\n")
    print(len(prepared),[(v["task"],v["arm"],v["outcome"],len(v["turns"])) for v in results])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("live","dest","aether"):
        parser.add_argument("--"+key,type=Path,required=True)
    a=parser.parse_args()
    export(a.live.resolve(strict=True),a.dest.resolve(),a.aether.resolve(strict=True))
