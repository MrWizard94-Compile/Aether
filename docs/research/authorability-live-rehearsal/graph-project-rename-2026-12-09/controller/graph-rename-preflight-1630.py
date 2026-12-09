from pathlib import Path
import difflib,hashlib,json,re,shutil,subprocess,sys,time
root,w,out=map(Path,sys.argv[1:]);out.mkdir()
cli=root/"workspace-edit-1230-cargo/debug/aether.exe"
pname="stdlib-crypto-graph.project.json";unit="stdlib/graph.ae";old="topo_sort";new="stable_topological_order"
def sha(b):return hashlib.sha256(b).hexdigest()
def log(n,b):
    (out/n).write_bytes(b if isinstance(b,bytes) else (json.dumps(b,sort_keys=True,indent=2)+"\n").encode())
def run(n,tree,args,expected=0):
    t=time.monotonic()
    p=subprocess.run(args,cwd=tree,capture_output=True,timeout=240)
    log(n+".stdout",p.stdout);log(n+".stderr",p.stderr);log(n+".receipt.json",{"code":p.returncode,"elapsed_s":time.monotonic()-t})
    if expected is not None and p.returncode!=expected:raise RuntimeError(n)
    return p
base=out/"baseline";base.mkdir()
manifest=(w/pname).read_bytes()
(base/pname).write_bytes(manifest)
paths=[u["path"] for u in json.loads(manifest)["units"]]
sources={p:(w/p).read_bytes() for p in paths}
for p,b in sources.items():
    q=base/p;q.parent.mkdir(exist_ok=True,parents=True);q.write_bytes(b)
# Verify the exact source is already in the public accepted commit.
published="046acab0cb161dbc703ec2d9414bb1c63913f5e8"
for p,b in [(pname,manifest),*sources.items()]:
    assert subprocess.check_output(["git","show",f"{published}:{p}"],cwd=w)==b,p
run("lock",base,[cli,"project","lock",pname,"--write"])
snapshot={p:(base/p).read_bytes() for p in (pname,*paths)}
run("base-test",base,[cli,"project","test",pname])
args=[pname,unit,old,new]
plan=json.loads(run("author-plan",base,[cli,"project","rename-plan",*args]).stdout)
bundle_path=out/"author-semantic.json"
run("author-semantic",base,[cli,"project","rename-candidate",*args,"--expect-plan-sha256",plan["plan_sha256"],"--output-new",bundle_path])
bundle=json.loads(bundle_path.read_bytes())
assert all((base/p).read_bytes()==b for p,b in snapshot.items())
new_sources={f["unit"]:f["source"].encode() for f in bundle["files"]}
plain={}
hits=[]
token=re.compile(r"(?<![A-Za-z0-9_])"+old+r"(?![A-Za-z0-9_])")
for name,data in sources.items():
    original=data.decode()
    pieces=original.splitlines(keepends=True)
    for i,s in enumerate(pieces,1):
        for match in token.finditer(s):hits.append({"slot":len(hits)+1,"unit":name,"line":i,"column":match.start()+1,"text":s.rstrip("\r\n")})
    plain[name]=token.sub(new,original).encode()
log("actual-text-hits.json",hits)
assert len(hits)==6 and len({h["unit"] for h in hits})==3
assert set(new_sources)==set(plain)
assert new_sources==plain,"text vs semantic exact sources differ"
differ="".join(s for name,data in sources.items() for s in difflib.unified_diff(
    data.decode().splitlines(keepends=True),plain[name].decode().splitlines(keepends=True),"a/"+name,"b/"+name))
diff=out/"author-text.diff";diff.write_bytes(differ.encode())
def verify(label,tree):
    run(label+"-test",tree,[cli,"project","test",pname])
    artifact=out/f"{label}.aeth"
    run(label+"-build",tree,[cli,"project","build",pname,"--output",artifact])
    behavior=run(label+"-execute",tree,[cli,"run",artifact]).stdout
    return {"artifact":sha(artifact.read_bytes()),"stdout":sha(behavior)}
semantic=out/"semantic";text=out/"text";shutil.copytree(base,semantic);shutil.copytree(base,text)
for name,b in new_sources.items():(semantic/name).write_bytes(b)
(semantic/pname).write_bytes(bundle["manifest"].encode())
run("text-check",text,["git","-c","core.autocrlf=false","apply","--check",diff])
run("text-write",text,["git","-c","core.autocrlf=false","apply",diff])
run("text-relock",text,[cli,"project","lock",pname,"--write"])
assert all((semantic/p).read_bytes()==(text/p).read_bytes() for p in paths)
left=verify("semantic",semantic);right=verify("text",text)
assert left==right and left["artifact"]==bundle["candidate_aeth_sha256"]
audit=w/"tools/stage0/audit_rename_candidate.py"
run("independent-audit",base,[sys.executable,"-E","-s","-B",audit,bundle_path,"--expect-plan-sha256",plan["plan_sha256"],"--expect-bundle-sha256",sha(bundle_path.read_bytes())])
# An incomplete manual edit leaves the shipped test caller uncompilable.
negative=out/"partial";shutil.copytree(text,negative)
test=next(x["path"] for x in json.loads(manifest)["units"] if x["role"]=="test")
(negative/test).write_bytes(sources[test])
run("partial-lock",negative,[cli,"project","lock",pname,"--write"])
bad=run("partial-test",negative,[cli,"project","test",pname],None)
assert bad.returncode and old.encode() in bad.stdout+bad.stderr
log("summary.json",{"published_baseline":published,"plan":plan["plan_sha256"],"authored_only":True,"matched_real_writers":left,"changed_units":sorted({h["unit"] for h in hits}),"hit_count":len(hits),"partial_exit":bad.returncode})
print(json.dumps(json.loads((out/"summary.json").read_bytes())))
