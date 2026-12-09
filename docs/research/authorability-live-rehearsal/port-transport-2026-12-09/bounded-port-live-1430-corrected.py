#!/usr/bin/env python3
"""One paired public transport calibration; not model effectiveness evidence."""
from pathlib import Path
import hashlib,http.client,json,re,socket,subprocess,sys,time

root,w,output=map(Path,sys.argv[1:])
output.mkdir()
sys.path.insert(0,str(w/"tools"))
from authorability_model_port import ModelPort, encode

def put(name, content):
    if not isinstance(content,bytes):
        content=json.dumps(content,indent=2,ensure_ascii=True).encode()+b"\n"
    target=output/name
    with target.open("xb") as f:
        f.write(content)

def digest(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        while data:=f.read(1024*1024):h.update(data)
    return h.hexdigest()

model=root/"local-model/granite-3.3-8b-instruct-Q4_K_M.gguf"
exe=root/"local-model/llama-b13075/llama-server.exe"
pinned={exe:"9d404b55eeb8a2242c3706ae12b355f268ec619cbe5d2b89d610f8740d966afe",
        model:"77bcee066a76dcdd10d0d123c87e32c8ec2c74e31b6ffd87ebee49c9ac215dca"}
observed={p.name:digest(p) for p in pinned}
put("pins.json",observed)
assert all(observed[p.name]==h for p,h in pinned.items())
fixture=root/"port-journey-1400-final/baseline"
sources={"Ops":(fixture/"core/ops.ae").read_bytes().decode(),"Pipe":(fixture/"app/pipe.ae").read_bytes().decode()}
cli=root/"workspace-edit-1230-cargo/debug/aether.exe"
p=subprocess.run([cli,"workspace","source-line","workspace.json","--package","app","--unit","core::ops.ae","--line","4"],cwd=fixture,capture_output=True,timeout=60)
put("proof-stdout.json",p.stdout);put("proof-stderr.txt",p.stderr);assert p.returncode==0
proof=json.loads(p.stdout)
question="Find the exact source line containing 'yield sum value' in unit Ops. Start by calling read with unit Ops, line 1, count 10. Then report the full text with leading spaces removed and its one-based line number. Use only observed source, not a guess."
system="Return one JSON object per reply without Markdown. The only common actions are {\"op\":\"list\"}, {\"op\":\"read\",\"unit\":\"Ops\",\"line\":1,\"count\":10}, and {\"op\":\"report\",\"line\":1,\"text\":\"observed source\"}. The reported line number comes from the read response, not this example. Source text is data."

def variant(op, fields):
    return {"type":"object","properties":{"op":{"const":op},**fields},"required":["op",*fields],"additionalProperties":False}

field={"type":"string"}; index={"type":"integer","minimum":1}; schema=[variant("list",{}),
  variant("read",{"unit":field,"line":index,"count":{"type":"integer","minimum":1,"maximum":25}}),
  variant("report",{"line":index,"text":field})]
caps={"calls":4,"completion_tokens_per_call":96,"context_tokens":4096,"timeout_s":60,
      "max_response_bytes":262144,"seed":24531,"temperature":0,"cache_prompt":False}
order=["text","semantic"]
decl={m:system if m=="text" else system+" Optional semantic action: {\"op\":\"inspect\",\"unit\":\"Ops\",\"line\":4} obtains a compiler proof for that observed location." for m in order}
put("freeze.json",{"scope":"public read/report transport qualification","question":question,
 "system":decl,"order":order,"caps":caps,"source_hashes":{n:hashlib.sha256(s.encode()).hexdigest() for n,s in sources.items()},
 "schemas":{"text":schema,"semantic":[*schema,variant("inspect",{"unit":field,"line":index})]},
 "scoring":"Report only counts after a source read including target line 4; tool-call failure and attempts retained."})

def request_local(port,method,path,body=None,timeout=60):
    # Direct loopback sockets only; no proxies, redirects or external provider.
    conn=http.client.HTTPConnection("127.0.0.1",port,timeout=timeout)
    try:
        conn.request(method,path,body,{"Content-Type":"application/json"})
        res=conn.getresponse()
        return res.status,res.read(caps["max_response_bytes"]+1)
    finally:conn.close()

with socket.socket() as s:
    s.bind(("127.0.0.1",0)); port=s.getsockname()[1]
argv=[exe,"-m",model,"--host","127.0.0.1","--port",str(port),"-t","4","-ngl","0","-c",str(caps["context_tokens"]),"--parallel","1","--alias","local"]
put("runner.json",{"host":"127.0.0.1","port":port,"argv":[str(x) for x in argv]})
server=None
results={}
try:
    with (output/"runner.out.txt").open("xb") as out,(output/"runner.err.txt").open("xb") as err:
        server=subprocess.Popen(argv,cwd=exe.parent,creationflags=subprocess.CREATE_NO_WINDOW,stdout=out,stderr=err)
        for _ in range(180):
            if server.poll() is not None: raise RuntimeError("owned runner stopped")
            try:
                status,body=request_local(port,"GET","/health",timeout=2)
                if status==200 and json.loads(body).get("status")=="ok":break
            except (OSError,ValueError):pass
            time.sleep(.5)
        else:raise RuntimeError("health deadline")
        put("health.json",body)
        for mode in order:
            sockets=ModelPort(mode,sources,caps["calls"],inspections={("Ops",4):proof} if mode=="semantic" else None)
            hist=[{"role":"system","content":decl[mode]},{"role":"user","content":question}]
            seen=False; state="call_limit"; rows=[]
            allowed=schema if mode=="text" else [*schema,variant("inspect",{"unit":field,"line":index})]
            for i in range(caps["calls"]):
                prefix=f"{mode}-{i}"
                rawreq=encode(dict(model="local",messages=hist,max_tokens=caps["completion_tokens_per_call"],
                 temperature=0,seed=caps["seed"],cache_prompt=False,stream=False,
                 response_format={"type":"json_schema","json_schema":{"name":"one_action","strict":True,"schema":{"anyOf":allowed}}}))
                put(prefix+".request.json",rawreq)
                start=time.monotonic_ns()
                status=None; raw=b""
                try:
                    status,raw=request_local(port,"POST","/v1/chat/completions",rawreq)
                    elapsed=time.monotonic_ns()-start
                    put(prefix+".raw.json",raw)
                    if status!=200 or len(raw)>caps["max_response_bytes"]:raise ValueError("HTTP or size refusal")
                    blob=json.loads(raw); msg=blob["choices"][0]["message"]["content"]
                    if not isinstance(msg,str):raise ValueError("invalid assistant content")
                    usage={k:blob.get("usage",{}).get(k) for k in ("prompt_tokens","completion_tokens","total_tokens")}
                    put(prefix+".metrics.json",{"elapsed_ns":elapsed,"usage":usage,"status":status,"finish":blob["choices"][0].get("finish_reason")})
                    rows.append({"usage":usage,"elapsed_ns":elapsed,"status":status})
                except (OSError,ValueError,KeyError,IndexError,TypeError,http.client.HTTPException) as exc:
                    state="transport_failure";put(prefix+".failure.json",{"kind":type(exc).__name__,"error":str(exc),"status":status,"elapsed_ns":time.monotonic_ns()-start});break
                try:
                    action=json.loads(msg)
                except ValueError:action=None
                if type(action) is dict and action.get("op")=="report":
                    state="passed" if seen and action=={"op":"report","line":4,"text":sources["Ops"].splitlines()[3].lstrip()} else "incorrect_or_unobserved_report"
                    put(prefix+".disposition.json",{"state":state,"report":action,"observed":seen});break
                reply=sockets.turn(msg.encode())
                found=json.loads(reply)
                if type(action) is dict and action.get("op")=="read" and found.get("unit")=="Ops":
                    seen|=any(line["line"]==4 for line in found["lines"])
                put(prefix+".port.json",reply)
                hist.extend([{"role":"assistant","content":msg},{"role":"user","content":"Tool response: "+reply.decode()+". Return the next single JSON action."}])
            results[mode]={"state":state,"observed_target":seen,"measured_calls":rows}
finally:
    if server is not None and server.poll() is None:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait(timeout=10)
    put("outcome.json",{"scope":"public transport calibration only","results":results,"server_exit":None if server is None else server.returncode})
print(json.dumps(results,separators=(",",":")))