from pathlib import Path
import hashlib,json,re,sys
src,dest=map(Path,sys.argv[1:])
stable=lambda b:hashlib.sha256(b).hexdigest()
dest.mkdir()
rows=[]
plan=json.loads((src/"freeze.json").read_bytes())
assert len(plan["order"])==4
for p in sorted(src.rglob("*")):
    if p.is_dir():
        continue
    raw=p.read_bytes()
    safe=raw
    for prefix in (str(src.parent),str(Path.home())):
        safe=safe.replace(prefix.encode(),b"<WORKSTATION>").replace(json.dumps(prefix)[1:-1].encode(),b"<WORKSTATION>")
    assert not re.search(rb"[A-Za-z]:\\+Users\\+|gh[pousr]_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{20,}|-----BEGIN .*PRIVATE KEY",safe,re.I)
    rel=p.relative_to(src)
    target=dest/rel
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_bytes(safe)
    rows.append(dict(path=rel.as_posix(),size_bytes=len(safe),sha256=stable(safe),original_sha256=stable(raw),redacted=safe!=raw))
assert {r["path"] for r in rows}=={"freeze.json","preflight.json","1-text/1-request.json","1-text/1-response.json","1-text/runtime.log"}
write=lambda name,obj:(dest/name).write_bytes((json.dumps(obj,indent=2,sort_keys=True)+"\n").encode())
write("artifact-manifest.json",rows)
write("abort-accounting.json",{"reason":"NameError: name 'public_build' is not defined",
    "stage":"harness stopped after valid model response and first writer, before public build and blind outcome",
    "completed_model_requests":1,"episodes":[{"arm":arm,"seed":seed,
    "status":"harness_abort_no_judgment" if i==0 else "not_started"} for i,(arm,seed) in enumerate(plan["order"])]})
(dest/".gitattributes").write_bytes(b"*.json -text -whitespace\n*.log -text -whitespace\n")
