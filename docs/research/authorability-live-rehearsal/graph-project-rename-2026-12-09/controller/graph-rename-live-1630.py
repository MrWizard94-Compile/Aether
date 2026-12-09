from pathlib import Path
import difflib,hashlib,http.client,json,re,secrets,shutil,socket,subprocess,sys,tempfile,time
root,w,pre,out=map(Path,sys.argv[1:]);out.mkdir()
sys.path.insert(0,str(w/"tools"))
from authorability_model_port import encode,unique_object
def record(n,b): (out/n).write_bytes(b if isinstance(b,bytes) else encode(b)+b"\n")
def sha(b):return hashlib.sha256(b).hexdigest()
def hash_path(p):
    with p.open("rb") as f:
        h=hashlib.sha256()
        for block in iter(lambda:f.read(1048576),b""):h.update(block)
        return h.hexdigest()
model=root/"local-model/granite-3.3-8b-instruct-Q4_K_M.gguf"
server=root/"local-model/llama-b13075/llama-server.exe"
cli=root/"workspace-edit-1230-cargo/debug/aether.exe"
pins=[hash_path(p) for p in (model,server,cli)]
assert pins==["77bcee066a76dcdd10d0d123c87e32c8ec2c74e31b6ffd87ebee49c9ac215dca","9d404b55eeb8a2242c3706ae12b355f268ec619cbe5d2b89d610f8740d966afe","fc3f7e43322a9bd231e1bc877d0d67c9ea7243149568fa52478371e0b9888daf"]
record("pins.json",dict(zip(("model","runner","cli"),pins)))
base=pre/"baseline"
summary=json.loads((pre/"summary.json").read_bytes())
plan=json.loads((pre/"author-plan.stdout").read_bytes())
hits=json.loads((pre/"actual-text-hits.json").read_bytes())
pname="stdlib-crypto-graph.project.json";unit="stdlib/graph.ae"
paths=[u["path"] for u in json.loads((base/pname).read_bytes())["units"]]
sources={p:(base/p).read_bytes() for p in paths}
old,new=plan["from"],plan["to"]
assert len(hits)==sum(len(f["edits"]) for f in plan["files"])
assert (old,new)==("topo_sort","stable_topological_order")
headers=[x for x in sources[unit].decode().splitlines() if x.startswith("export weave ")]
names=[x.split()[2] for x in headers]
task="Rename the exported graph function that returns a topological ordering to stable_topological_order. Update all actual references, including the main and tests, without changing behavior or renaming the function that reports maximum graph depth."
system="You are choosing and reviewing one public software refactor. Use the observed evidence and answer with one JSON action, no Markdown."
caps={"call_limit":2,"completion_limit_per_call":120,"reply_timeout_s":75,"threads":4,"seed":24531}
record("freeze.json",{"task":task,"system":system,"caps":caps,"order":["text","semantic"],"baseline":summary["published_baseline"],"fixture":"same public project in both workflows; fixed text-first order; not a held-out trial"})
def schema(op,fields):
    return {"type":"object","properties":{"op":{"const":op},**fields},"required":["op",*fields],"additionalProperties":False}
with socket.socket() as sock:
    sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
key=secrets.token_hex(32)
def request(method,path,body=None,auth=True,timeout=75):
    c=http.client.HTTPConnection("127.0.0.1",port,timeout=timeout)
    headers={"Content-Type":"application/json"}
    if auth:headers["Authorization"]="Bearer "+key
    try:
        c.request(method,path,body=body,headers=headers); r=c.getresponse();return r.status,r.read(262145)
    finally:c.close()
def action(prefix,history,shape,metrics):
    packet=encode({"model":"local","messages":history,"seed":caps["seed"],"temperature":0,"cache_prompt":False,"max_tokens":caps["completion_limit_per_call"],"stream":False,"response_format":{"type":"json_schema","json_schema":{"name":"one_action","strict":True,"schema":shape}}})
    record(prefix+".request.json",packet);start=time.monotonic_ns()
    status,raw=request("POST","/v1/chat/completions",packet)
    record(prefix+".raw.json",raw)
    if status!=200 or len(raw)>262144:raise ValueError(f"transport {status}")
    b=json.loads(raw);msg=b["choices"][0]["message"]["content"]
    met={"usage":b["usage"],"elapsed_ns":time.monotonic_ns()-start,"finish":b["choices"][0].get("finish_reason")}
    metrics.append(met);record(prefix+".metrics.json",met)
    return msg,json.loads(msg,object_pairs_hook=unique_object)
def phase(n,tree,args):
    start=time.monotonic_ns();p=subprocess.run(args,cwd=tree,capture_output=True,timeout=240)
    record(n+".stdout",p.stdout);record(n+".stderr",p.stderr)
    record(n+".receipt.json",{"code":p.returncode,"elapsed_ns":time.monotonic_ns()-start})
    if p.returncode:raise ValueError(n)
def author(arm):
    metrics=[]
    try:
        hist=[{"role":"system","content":system},{"role":"user","content":task+" Observed exports: "+encode(headers).decode()+" Pick the existing export by name."}]
        msg,got=action(arm+"-selection",hist,schema("select",{"from":{"enum":names}}),metrics)
        if got!={"op":"select","from":old}:return {"state":"wrong_export","selection":got,"metrics":metrics}
        hist.append({"role":"assistant","content":msg})
        if arm=="text":
            review={"search_hits":hits,"instructions":"Choose every observed slot whose exact source occurrence needs updating. Return their slot IDs."}
            shape=schema("apply",{"slots":{"type":"array","items":{"type":"integer","minimum":1,"maximum":len(hits)},"maxItems":len(hits)}})
        else:
            review={"reviewed_plan":{"id":"graph-plan","from":plan["from"],"to":plan["to"],"target":plan["target"],"files":[{"unit":f["unit"],"roles":[e["kind"] for e in f["edits"]]} for f in plan["files"] if f["edits"]],"test_entries":[t["unit"] for t in plan["test_entries"]]},"instructions":"If this declared plan matches the refactor, approve graph-plan; otherwise refuse."}
            shape=schema("review",{"plan":{"type":"string"},"approve":{"type":"boolean"}})
        record(arm+".review.json",review)
        hist.append({"role":"user","content":encode(review).decode()})
        _,got=action(arm+"-disposition",hist,shape,metrics)
        record(arm+".selected.json",got)
        if arm=="text":
            s=got.get("slots")
            if type(s) is not list or any(type(i) is not int for i in s) or len(set(s))!=len(s) or not set(s)<=set(range(1,len(hits)+1)):return {"state":"invalid_selection","metrics":metrics}
            tree=out/"text-tree"; shutil.copytree(base,tree)
            chosen=[h for h in hits if h["slot"] in s]
            changed={}
            for name,data in sources.items():
                lines=data.decode().splitlines(keepends=True)
                for hit in sorted((h for h in chosen if h["unit"]==name),key=lambda x:(x["line"],x["column"]),reverse=True):
                    i=hit["line"]-1;j=hit["column"]-1
                    assert lines[i][j:j+len(old)]==old
                    lines[i]=lines[i][:j]+new+lines[i][j+len(old):]
                changed[name]="".join(lines).encode()
            diff="".join(l for n,data in sources.items() for l in difflib.unified_diff(data.decode().splitlines(keepends=True),changed[n].decode().splitlines(keepends=True),"a/"+n,"b/"+n))
            if not diff:return {"state":"no_edit","metrics":metrics}
            path=out/"actual-text.diff";path.write_bytes(diff.encode())
            phase("text-check",tree,["git","-c","core.autocrlf=false","apply","--check",path])
            phase("text-write",tree,["git","-c","core.autocrlf=false","apply",path])
        else:
            if got!={"op":"review","plan":"graph-plan","approve":True}:return {"state":"plan_not_approved","metrics":metrics}
            tree=out/"semantic-tree";shutil.copytree(base,tree);bundle=out/"actual-semantic.json"
            phase("semantic-write",tree,[cli,"project","rename-candidate",pname,unit,old,new,"--expect-plan-sha256",plan["plan_sha256"],"--output-new",bundle])
            obj=json.loads(bundle.read_bytes())
            assert obj["plan_sha256"]==plan["plan_sha256"]
            assert obj["candidate_aeth_sha256"]==plan["candidate_aeth_sha256"]
            assert {u["unit"] for u in obj["files"]}==set(paths)
            for entry in obj["files"]:(tree/entry["unit"]).write_bytes(entry["source"].encode())
        # Separate byte-level oracle; the exact accepted sources were independently compiled and executed in preflight.
        scorer=out/"compare.py"
        scorer.write_text("import pathlib,sys\nleft,right=map(pathlib.Path,sys.argv[1:3])\nbad=[p for p in sys.argv[3:] if (left/p).read_bytes()!=(right/p).read_bytes()]\nprint(bad)\nraise SystemExit(bool(bad))\n",encoding="utf-8")
        p=subprocess.run([sys.executable,"-B",scorer,pre/"semantic",tree,*paths],capture_output=True,timeout=25)
        record(arm+".score.json",{"code":p.returncode,"stdout":p.stdout.decode(),"stderr":p.stderr.decode(),"prevalidated_artifact":summary["matched_real_writers"]["artifact"] if p.returncode==0 else None})
        return {"state":"pass" if p.returncode==0 else "different_sources","metrics":metrics}
    except (OSError,TypeError,ValueError,RuntimeError,KeyError,IndexError,http.client.HTTPException,subprocess.TimeoutExpired) as e:
        record(arm+".failure.json",{"error":type(e).__name__,"detail":str(e)})
        return {"state":"transport_format_or_writer_failure","metrics":metrics}
results={}
with tempfile.TemporaryDirectory(prefix="aether-local-auth-") as tmp:
    f=Path(tmp)/"key";f.write_text(key+"\n",encoding="ascii")
    with (out/"runner.out.txt").open("xb") as stdout,(out/"runner.err.txt").open("xb") as stderr:
        child=subprocess.Popen([server,"-m",model,"--host","127.0.0.1","--port",str(port),"-t","4","--parallel","1","-ngl","0","-c","4096","--alias","local","--api-key-file",f],cwd=server.parent,creationflags=subprocess.CREATE_NO_WINDOW,stdout=stdout,stderr=stderr)
        try:
            deadline=time.monotonic()+90
            while time.monotonic()<deadline and child.poll() is None:
                try:
                    status,data=request("GET","/health",timeout=2)
                    if status==200 and json.loads(data).get("status")=="ok":break
                except (OSError,ValueError):pass
                time.sleep(.25)
            else:raise RuntimeError("runner readiness")
            status,data=request("POST","/v1/chat/completions",b"{}",auth=False)
            record("auth-control.json",{"status":status,"body":data.decode()});assert status==401
            f.unlink()
            for arm in ("text","semantic"):results[arm]=author(arm)
        finally:
            if child.poll() is None:
                child.terminate()
                try:child.wait(timeout=10)
                except subprocess.TimeoutExpired:child.kill();child.wait(timeout=10)
            record("outcome.json",{"results":results,"server_exit":child.returncode})
for p in out.rglob("*"):
    if p.is_file():assert key.encode() not in p.read_bytes()
print(json.dumps(results))
