"""Validate evidence from the scope-aware public model calibration."""
from pathlib import Path
import re
import sys
import export_whole_units as archive
import run_scoped_agent as r

def validate(live,dest):
    frozen=archive.read(live/"freeze.json")
    results=archive.read(live/"results.json")
    order=[(r.s.CLUSTERS[i],a,seed) for i,a,seed in r.ORDER]
    if len(results)!=len(order) or len(frozen["allocation"])!=len(order):
        raise ValueError("allocation incomplete")
    names={"freeze.json","results.json"}
    for i,((task,arm,seed),out,slot) in enumerate(zip(order,results,frozen["allocation"]),1):
        ident={"task":task.task.slug,"arm":arm,"seed":seed}
        prefix=f"{i:02d}-{task.task.slug}-{arm}"
        folder=live/prefix
        assert {k:out[k] for k in ident}==ident and {k:slot[k] for k in ident}==ident
        assert archive.read(folder/"result.json")==out
        names.update(prefix+"/"+x for x in ("result.json","runtime.log"))
        msg=r.messages(task,arm)
        assert r.request(arm,msg,seed,1)==slot["request"]
        assert len(out["turns"])<=frozen["action_limit"]==r.s.CAP
        for step,row in enumerate(out["turns"],1):
            stem=f"{step:02d}"
            assert row["step"]==step
            request,response,tool=(folder/f"{stem}-{x}.json" for x in ("request","response","tool"))
            assert archive.read(request)==r.request(arm,msg,seed,step)
            names.add(prefix+"/"+request.name)
            if not response.exists():
                assert out["outcome"]=="runtime_error" and step==len(out["turns"])
                assert not tool.exists()
                continue
            names.add(prefix+"/"+response.name)
            reply=archive.read(response)
            assert row.get("usage")==reply.get("usage")
            if not tool.exists():
                assert out["outcome"]=="runtime_error" and step==len(out["turns"])
                continue
            names.add(prefix+"/"+tool.name)
            feedback=archive.read(tool)
            assert set(feedback)<={"status","regions","hint","result","start","lines","candidate_present"}
            assert all(set(x)=={"region","unit","first_line","last_line"} for x in feedback.get("regions",[]))
            raw=reply["choices"][0]["message"].get("content") or ""
            msg=msg+[{"role":"assistant","content":raw},{"role":"user","content":
                "Tool response: "+r.s.canonical(feedback)+"\nGive the next tool action."}]
        if (folder/"candidate.json").exists():
            names.add(prefix+"/candidate.json")
        if out["outcome"]!="runtime_error":
            assert out["termination"] in ("finish","cap")
            if out["termination"]=="cap":
                assert len(out["turns"])==r.s.CAP
            if out["outcome"]!="no_candidate":
                assert (folder/"candidate.json").exists()
    src=Path(__file__).resolve().parent
    sources={f.name:archive.sha(f.read_bytes()) for f in (
        *src.glob("*.py"),src.parent/"authorability-live-rehearsal/rehearse_slots_7b.py",
        src.parent/"multi-unit-authoring-calibration/calibrate.py")}
    assert all(sources[k]==v for k,v in frozen["sources"].items())
    files=sorted(x for x in live.rglob("*") if x.is_file())
    assert {f.relative_to(live).as_posix() for f in files}==names
    verified=[]
    for f in files:
        raw=out=f.read_bytes()
        for prefix in (str(live.parent),str(Path.home())):
            out=out.replace(prefix.encode(),b"<WORKSTATION>")
            out=out.replace(r.json.dumps(prefix)[1:-1].encode(),b"<WORKSTATION>")
        if re.search(rb"[A-Za-z]:\\+Users\\+|gh[pousr]_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{20,}|-----BEGIN .*PRIVATE KEY",out,re.I):
            raise ValueError("unreviewed private value in "+f.name)
        rel=f.relative_to(live)
        verified.append((rel,out,dict(path=rel.as_posix(),size_bytes=len(out),sha256=archive.sha(out),
            original_sha256=archive.sha(raw),redacted=out!=raw)))
    return verified,results

def main(live,dest):
    verified,results=validate(live,dest)
    dest.mkdir()
    for rel,out,_ in verified:
        target=dest/rel
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(out)
    r.rt.put(dest/"artifact-manifest.json",[row for _,_,row in verified])
    (dest/".gitattributes").write_bytes(b"*.json -text -whitespace\n*.log -text -whitespace\n")
    print(len(verified),[(x["task"],x["arm"],x["outcome"],len(x["turns"])) for x in results])

if __name__=="__main__":
    main(*(Path(s).resolve() for s in sys.argv[1:]))
