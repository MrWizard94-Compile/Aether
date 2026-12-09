#!/usr/bin/env python3
"""Verified live pair on one public fixture, bounded to two numeric operands."""
import difflib,hashlib,http.client,json,re,secrets,shutil,socket,subprocess,sys,tempfile,time
from pathlib import Path

root,w,out=map(Path,sys.argv[1:4]);task=sys.argv[4];out.mkdir()
profiles={"A":(49,34,31,27,22,("semantic","text")), "B":(36,19,16,12,24,("text","semantic"))}
main_result,delta_at_7,probe_result,control_add,control_arg,order=profiles[task]
sys.path.insert(0,str(w/"tools"))
from authorability_model_port import ModelPort, encode
def record(name,data):
    p=out/name;p.parent.mkdir(parents=True,exist_ok=True)
    with p.open("xb") as f:f.write(data if isinstance(data,bytes) else encode(data)+b"\n")
def hash_path(path):
    with path.open("rb") as f:
        h=hashlib.sha256()
        for b in iter(lambda:f.read(1048576),b""):h.update(b)
        return h.hexdigest()
model=root/"local-model/granite-3.3-8b-instruct-Q4_K_M.gguf"
server=root/"local-model/llama-b13075/llama-server.exe"
cli=root/"workspace-edit-1230-cargo/debug/aether.exe"
actual=[hash_path(p) for p in (model,server,cli)]
assert actual==["77bcee066a76dcdd10d0d123c87e32c8ec2c74e31b6ffd87ebee49c9ac215dca",
 "9d404b55eeb8a2242c3706ae12b355f268ec619cbe5d2b89d610f8740d966afe",
 "fc3f7e43322a9bd231e1bc877d0d67c9ea7243149568fa52478371e0b9888daf"]
record("pins.json",dict(zip(("model","server","aether"),actual)))
base=root/"port-journey-1400-final/baseline"
files={"Ops":"core/ops.ae","Pipe":"app/pipe.ae"}; lines={"Ops":4,"Pipe":6}
sources={k:(base/f).read_bytes().decode() for k,f in files.items()}
record("source.json",sources)
question=f"""Update this two-package program. For input 7, Ops.delta should return {delta_at_7}, and entry should return {main_result}. Keep delta's behavior of adding a constant to its input and keep entry calling delta. Change only the numeric operand in each affected line. Read both files; report their 1-based source lines and your replacement integers. Work out the numbers from the requirements; the numbers are not simply the two shown outputs."""
system="You are editing Aether source. Start by reading an unvisited unit from the inventory. The same source is read in both workflows. Derive the two numeric operands from the requested behavior. Include their observed physical line numbers. Return one JSON action, no Markdown."
caps={"max_actions":3,"max_new_tokens":96,"time_per_response_s":60,"threads":4,"seed":24531}
record("freeze.json",{"task":question,"system":system,"caps":caps,"order":list(order),"task_id":task,
 "edit_surface":"Two model-chosen integer operands routed mechanically into Git diff or preimage-bound semantic packet. No writer fallback and no repair in either arm. Public fixture only; not free-form patch authoring."})
def run(prefix,cwd,args,expected=0):
    start=time.monotonic_ns()
    p=subprocess.run(args,cwd=cwd,capture_output=True,timeout=90)
    record(prefix+".stdout",p.stdout);record(prefix+".stderr",p.stderr)
    record(prefix+".receipt.json",{"exit":p.returncode,"elapsed_ns":time.monotonic_ns()-start})
    if expected is not None and p.returncode!=expected:raise ValueError("command_failed:"+prefix)
    return p

proofs={}
for k,unit in {"Ops":"core::ops.ae","Pipe":"pipe.ae"}.items():
    p=run("setup-"+k,base,[cli,"workspace","source-line","workspace.json","--package","app",
                                     "--unit",unit,"--line",str(lines[k])])
    proofs[k]=json.loads(p.stdout)
def source_line(k,n):
    return ("  yield sum value " if k=="Ops" else "  yield call c.delta ")+str(n)
def replacement(k,n):
    src=sources[k].splitlines(keepends=True)
    src[lines[k]-1]=source_line(k,n)+"\n"
    return "".join(src)
def relock(label,fixture):
    for pkg in ("core","app"):
        run(label+"-lock-"+pkg,fixture,[cli,"project","lock",f"{pkg}/aether.project.json","--write"])
    run(label+"-lock-workspace",fixture,[cli,"workspace","lock","workspace.json","--write"])
def compiled(label,fixture):
    art=fixture/"output.aeth"
    run(label+"-build",fixture,[cli,"workspace","build","workspace.json","--package","app","--output",str(art)])
    return art

# The scoring subprocess gets only the CLI and artifact. It receives no arm.
judge=out/"oracle.py"
judge.write_text('''import re,subprocess,sys
p=subprocess.run([sys.argv[1],"run",sys.argv[2]],capture_output=True,timeout=60)
s=re.findall(rb"exited with (-?[0-9]+)(?=\\D|$)",p.stdout)
expected=sys.argv[3].encode("ascii")
print(s)
raise SystemExit(not(p.returncode==0 and s==[expected]))
''',encoding="utf-8")
def judge_attempt(label,fixture):
    scoring=out/(label+"-scoring")
    scoring.mkdir()
    primary=scoring/"primary.aeth"
    shutil.copyfile(compiled(label,fixture),primary)
    # Verify Ops on a different call in a second disposable fixture.
    probe=out/(label+"-probe")
    shutil.copytree(fixture,probe,ignore=shutil.ignore_patterns("output.aeth"))
    p=probe/files["Pipe"]
    s=p.read_bytes().decode()
    s,n=re.subn(r"yield call c[.]delta [0-9]+","yield call c.delta 4",s)
    assert n==1
    p.write_bytes(s.encode())
    relock(label+"-probe",probe)
    alt=scoring/"probe.aeth"
    shutil.copyfile(compiled(label+"-probe",probe),alt)
    scores={k:run(label+"-judge-"+k,scoring,[sys.executable,"-B",judge,cli,scoring/(k+".aeth"), str(main_result if k=="primary" else probe_result)],
                  expected=None).returncode==0 for k in ("primary","probe")}
    return {"scores":scores,"artifact":hash_path(primary),"probe_artifact":hash_path(alt)}

for name,edits in (("baseline",{}),("authored",{"Ops":control_add,"Pipe":control_arg}),("partial",{"Ops":control_add})):
    tree=out/("control-"+name)
    shutil.copytree(base,tree)
    for k,v in edits.items():(tree/files[k]).write_bytes(replacement(k,v).encode())
    relock("control-"+name,tree)
    got=judge_attempt("control-"+name,tree)
    record("control-"+name+".json",got)
    assert got["scores"]=={"primary":name=="authored","probe":name!="baseline"}

def schema(op,fields):
    return {"type":"object","properties":{"op":{"const":op},**fields},"required":["op",*fields],"additionalProperties":False}
with socket.socket() as s:
    s.bind(("127.0.0.1",0));port=s.getsockname()[1]
key=secrets.token_hex(32)
def request(method,path,body=None,auth=True,timeout=60):
    c=http.client.HTTPConnection("127.0.0.1",port,timeout=timeout)
    h={"Content-Type":"application/json"}
    if auth:h["Authorization"]="Bearer "+key
    try:
        c.request(method,path,body=body,headers=h);res=c.getresponse()
        return res.status,res.read(262145)
    finally:c.close()

def author(arm):
    model_port=ModelPort(arm,sources,8,inspections={(k,lines[k]):p for k,p in proofs.items()} if arm=="semantic" else None)
    inv=model_port.turn(b'{"op":"list"}')
    record(arm+".inventory.json",inv)
    hist=[{"role":"system","content":system},{"role":"user","content":question+" Inventory: "+inv.decode()}]
    remaining=list(files);metrics=[];nums=None
    for turn in range(3):
        prefix=arm+f"-{turn}"
        action=schema("read",{"unit":{"enum":remaining},"line":{"const":1},"count":{"const":10}}) if remaining else schema("edit",{
               "ops_line":{"type":"integer","minimum":1,"maximum":10},
               "pipe_line":{"type":"integer","minimum":1,"maximum":10},
               "ops_add":{"type":"integer","minimum":0,"maximum":100},
               "pipe_arg":{"type":"integer","minimum":0,"maximum":100}})
        packet=encode(dict(model="local",messages=hist,seed=caps["seed"],temperature=0,cache_prompt=False,
              max_tokens=caps["max_new_tokens"],stream=False,response_format={"type":"json_schema",
              "json_schema":{"name":"one_action","strict":True,"schema":action}}))
        record(prefix+".request.json",packet)
        start=time.monotonic_ns()
        try:
            status,raw=request("POST","/v1/chat/completions",packet,timeout=caps["time_per_response_s"])
            record(prefix+".raw.json",raw)
            if status!=200 or len(raw)>262144:raise ValueError("transport_or_size")
            b=json.loads(raw);msg=b["choices"][0]["message"]["content"]
            record(prefix+".metrics.json",{"usage":b.get("usage"),"elapsed_ns":time.monotonic_ns()-start,
                    "finish":b["choices"][0].get("finish_reason")})
            metrics.append(b.get("usage"))
            a=json.loads(msg)
            if type(a) is not dict:raise ValueError("action_not_object")
        except (OSError,TypeError,ValueError,KeyError,IndexError,http.client.HTTPException) as e:
            record(prefix+".failure.json",{"kind":type(e).__name__,"message":str(e),"elapsed_ns":time.monotonic_ns()-start})
            return {"state":"transport_or_format_failure","metrics":metrics}
        if remaining:
            u=a.get("unit")
            if u not in remaining or a!={"op":"read","unit":u,"line":1,"count":10}:
                return {"state":"invalid_read","metrics":metrics}
            remaining.remove(u);reply=model_port.turn(msg.encode())
            record(prefix+".port.json",reply)
            hist.extend([{"role":"assistant","content":msg},{"role":"user","content":"Tool response: "+reply.decode()
                   +(". Read the remaining unit." if remaining else ". Return your two proposed replacement operands.")}])
        else:
            if a.keys()!={"op","ops_add","pipe_arg","ops_line","pipe_line"} or a["op"]!="edit" or any(
                    type(a[k]) is not int or not 0<=a[k]<=100 for k in ("ops_add","pipe_arg")):
                return {"state":"invalid_edit","metrics":metrics}
            if type(a["ops_line"]) is not int or type(a["pipe_line"]) is not int or {"Ops":a["ops_line"],"Pipe":a["pipe_line"]}!=lines:
                return {"state":"invalid_target","proposed":a,"metrics":metrics}
            nums={"Ops":a["ops_add"],"Pipe":a["pipe_arg"]}
    if nums is None:return {"state":"no_edit","metrics":metrics}
    tree=out/(arm+"-candidate")
    shutil.copytree(base,tree)
    try:
        if arm=="text":
            patch="".join(line for k,f in files.items() for line in difflib.unified_diff(
                 sources[k].splitlines(keepends=True),replacement(k,nums[k]).splitlines(keepends=True),"a/"+f,"b/"+f))
            model_port.turn(encode({"op":"submit","diff":patch}))
            if model_port.candidate is None:raise ValueError("empty_diff")
            path=out/(arm+".diff")
            path.write_bytes(model_port.candidate)
            run(arm+"-write-check",tree,["git","-c","core.autocrlf=false","apply","--check",path])
            run(arm+"-write",tree,["git","-c","core.autocrlf=false","apply",path])
        else:
            edits=[]
            for k in files:
                if replacement(k,nums[k])==sources[k]:continue
                observed=model_port.turn(encode({"op":"inspect","unit":k,"line":lines[k]}))
                record(arm+"-"+k+".real-inspection.json",observed)
                edits.append({"inspected":json.loads(observed)["inspection"],"replacement":source_line(k,nums[k])})
            p={"schema":"aether.workspace-edit-lines/v1","edits":edits}
            model_port.turn(encode({"op":"submit","semantic_packet":p}))
            path=out/(arm+".packet.json")
            path.write_bytes(model_port.candidate)
            art=out/(arm+".bundle.json")
            run(arm+"-write",tree,[cli,"workspace","edit-lines","workspace.json",path,"--output-new",art])
            bundle=json.loads(art.read_bytes())
            changed={f'{v["owner"]}/{v["unit"]}':v for v in bundle["units"]}
            assert set(changed)<=set(files.values())
            for f,r in changed.items():(tree/f).write_bytes(r["source"].encode())
        relock(arm,tree)
        grade=judge_attempt(arm,tree)
        return {"state":"pass" if all(grade["scores"].values()) else "wrong_behavior",
                 "proposed":nums,"metrics":metrics,"grade":grade,
                 "sources":{k:hash_path(tree/f) for k,f in files.items()}}
    except (OSError,ValueError,TypeError,KeyError,subprocess.TimeoutExpired) as e:
        return {"state":"writer_or_build_failure","proposed":nums,"metrics":metrics,"detail":str(e)}

results={}
with tempfile.TemporaryDirectory(prefix="aether-local-auth-") as t:
    f=Path(t)/"key";f.write_text(key+"\n",encoding="ascii")
    with (out/"runner.out.txt").open("xb") as o,(out/"runner.err.txt").open("xb") as e:
        child=subprocess.Popen([server,"-m",model,"--host","127.0.0.1","--port",str(port),"-t","4",
                       "--parallel","1","-ngl","0","-c","4096","--alias","local","--api-key-file",f],
                       cwd=server.parent,creationflags=subprocess.CREATE_NO_WINDOW,stdout=o,stderr=e)
        try:
            deadline=time.monotonic()+90
            while time.monotonic()<deadline and child.poll() is None:
                try:
                    status,data=request("GET","/health",timeout=2)
                    if status==200 and json.loads(data).get("status")=="ok":break
                except (OSError,ValueError):pass
                time.sleep(.25)
            else:raise RuntimeError("owned runner readiness")
            no_key,body=request("POST","/v1/chat/completions",b"{}",auth=False)
            record("auth-control.json",{"status":no_key,"body":body.decode()});assert no_key==401
            f.unlink()
            for arm in order:results[arm]=author(arm)
        finally:
            if child.poll() is None:
                child.terminate()
                try:child.wait(timeout=10)
                except subprocess.TimeoutExpired:child.kill();child.wait(timeout=10)
            record("outcome.json",{"scope":"public behavior specification and source targeting calibration","task":task,"results":results,"server_exit":child.returncode})
for p in out.rglob("*"):
    if p.is_file():assert key.encode() not in p.read_bytes()
print(results)