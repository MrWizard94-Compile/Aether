"""Bounded local inference on a public two-unit calibration fixture."""
import argparse
import hashlib
import importlib.util
import json
import re
import socket
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

HERE = Path(__file__).resolve().parent
CAL = HERE.parent / "multi-unit-authoring-calibration" / "calibrate.py"
spec = importlib.util.spec_from_file_location("calibrate", CAL)
cal = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cal)

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

OPENER = build_opener(ProxyHandler({}), NoRedirect())
KEYS = ("second_parameter","library_yield","caller_yield")
CAP = 96
TURNS = 2

def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(8 << 20), b""):
            h.update(block)
    return h.hexdigest()

def put(path, obj):
    with path.open("xb") as f:
        f.write((json.dumps(obj,indent=2,sort_keys=True)+"\n").encode("utf-8"))

def call(port, endpoint, body=None, timeout=2):
    req = Request(f"http://127.0.0.1:{port}/{endpoint}",
                  data=None if body is None else json.dumps(body).encode("utf-8"),
                  headers={"Content-Type":"application/json"})
    with OPENER.open(req,timeout=timeout) as response:
        return json.load(response)

def server_request(messages, seed):
    return {"model":"local","seed":seed,"temperature":0,"max_tokens":CAP,"cache_prompt":False,
            "messages":messages,"response_format":{"type":"json_schema","json_schema":{
                "name":"bounded_three_slot_edit","strict":True,"schema":{"type":"object",
                "properties":{k:{"type":"string"} for k in KEYS},
                "required":list(KEYS),"additionalProperties":False}}}}

def decode(raw):
    def strict(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("duplicate keys")
        return obj
    obj = json.loads(raw,object_pairs_hook=strict)
    if not isinstance(obj,dict) or set(obj) != set(KEYS):
        raise ValueError("unexpected keys")
    for s in obj.values():
        if not isinstance(s,str) or not re.fullmatch(r"[ -~]{1,96}",s) or s!=s.strip():
            raise ValueError("each writable slot requires one bounded ASCII source fragment")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*: Whole",obj["second_parameter"]):
        raise ValueError("expected one typed parameter")
    app=("export weave score [n: Whole] -> Whole:\n  yield "+obj["caller_yield"])
    lib=("export weave double [n: Whole, "+obj["second_parameter"]+"] -> Whole:\n"
         "  bind doubled <- product n 2\n  yield "+obj["library_yield"])
    return cal.pair(app,lib)

def prompts():
    task = """Make math.double accept a second Whole input named delta and return doubled plus delta.
Update score so it passes 1 as the second argument to math.double, without changing score's input.

The runner inserts your JSON string values in these three holes:
export weave double [n: Whole, <second_parameter>] -> Whole:
  bind doubled <- product n 2
  yield <library_yield>

export weave score [n: Whole] -> Whole:
  yield <caller_yield>

Example of the output shape for an unrelated change:
{"second_parameter":"bonus: Whole","library_yield":"sum subtotal bonus","caller_yield":"call sales.total 50 2"}

Return only one JSON object with these three keys. Fill the holes using the task's names and values.
Do not include brackets around parameters or the word yield in the values."""
    return [{"role":"system","content":"Complete only the three short source fragments."},{"role":"user","content":task}]

def public_build(wd, exe, candidate):
    project = cal.fixture(wd,candidate)
    return cal.execute(wd,exe,"project","build",str(project),"--output","public.aeth")

def preflight(exe):
    candidate=decode('{"second_parameter":"delta: Whole","library_yield":"sum doubled delta","caller_yield":"call math.double n 1"}')
    with tempfile.TemporaryDirectory() as temp:
        root=Path(temp)
        for name, writer in (("text",lambda wd,c:cal.text_adapter(wd,c)),
                             ("semantic",lambda wd,c:cal.semantic_adapter(wd,exe,c))):
            got=writer(root/name,candidate)
            assert got==candidate and cal.score(root/(name+"-judge"),exe,got)=="pass"
    try:
        decode('{"second_parameter":"a: Whole","library_yield":"sum n a","caller_yield":"call math.double n 1","caller_yield":"call math.double n 2"}')
    except ValueError:
        return
    raise AssertionError("accepted ambiguity")

def episode(name, seed, args, target):
    begin=time.monotonic()
    result={"arm":name,"seed":seed,"turns":[],"outcome":"runtime_error"}
    messages=prompts()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
    with tempfile.TemporaryDirectory() as temp, (target/"runtime.log").open("xb") as f:
        root=Path(temp)
        proc=subprocess.Popen([str(args.server),"-m",str(args.model),"-ngl","0","-c","4096","-t","4",
            "--host","127.0.0.1","--port",str(port),"--parallel","1"],cwd=args.server.parent,
            stdout=f,stderr=f,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        try:
            for _ in range(120):
                try:
                    if proc.poll() is None and call(port,"health").get("status")=="ok":
                        break
                except OSError:
                    pass
                if proc.poll() is not None:
                    raise RuntimeError("Local runtime exited")
                time.sleep(.25)
            else:
                raise TimeoutError("Local runtime did not become ready")
            result["startup_seconds"]=round(time.monotonic()-begin,3)
            for i in range(TURNS):
                req=server_request(messages,seed+i)
                put(target/f"{i+1}-request.json",req)
                t=time.monotonic()
                response=call(port,"v1/chat/completions",req,60)
                put(target/f"{i+1}-response.json",response)
                reply=time.monotonic()
                row={"turn":i+1,"inference_seconds":round(reply-t,3),"tokens":response.get("usage")}
                raw=response["choices"][0]["message"].get("content") or ""
                candidate=None
                try:
                    intent=decode(raw)
                    folder=root/f"attempt-{i}"
                    candidate=(cal.text_adapter(folder,intent) if name=="text"
                               else cal.semantic_adapter(folder,args.aether,intent))
                    build=public_build(root/f"build-{i}",args.aether,candidate)
                    detail="public build rejected" if build.returncode else None
                    row["public_build_code"]=build.returncode
                except (ValueError,AssertionError,KeyError,RuntimeError) as err:
                    row["adapter_error"]=type(err).__name__
                    detail="adapter rejected replacement"
                row["validation_seconds"]=round(time.monotonic()-reply,3)
                if not detail and candidate is not None:
                    put(target/f"{i+1}-candidate.json",candidate)
                    t_score=time.monotonic()
                    outcome=cal.score(root/f"blind-{i}",args.aether,candidate)
                    row["judge_seconds"]=round(time.monotonic()-t_score,3)
                    result["outcome"]=outcome
                else:
                    result["outcome"]=detail
                row["outcome"]=result["outcome"]
                result["turns"].append(row)
                if not detail:
                    break
                # Only validation feedback; never reveal blind grader state.
                messages=messages+[{"role":"assistant","content":raw},
                                  {"role":"user","content":detail+". Resubmit all three short source fragments."}]
        except (OSError, RuntimeError, KeyError, ValueError, IndexError, subprocess.TimeoutExpired) as e:
            result["runner_error_type"]=type(e).__name__
            result["outcome"]="runtime_error"
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
    result["elapsed_seconds"]=round(time.monotonic()-begin,3)
    put(target/"result.json",result)
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("aether","model","server","out"):
        p.add_argument("--"+k,required=True,type=Path)
    a=p.parse_args()
    for k in ("aether","model","server","out"):
        setattr(a,k,getattr(a,k).resolve())
    a.out.mkdir()
    model=digest(a.model)
    assert model=="509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c"
    assert digest(a.aether)=="349d415fadac053f14947013fd04d51ce069e3e0b68d69bdc864c1e00d700eba"
    schedule=[("text",719),("semantic",719),("semantic",337),("text",337)]
    put(a.out/"freeze.json",{"classification":"public Qwen 7B feasibility replay; one reused task, two seeds; no held-out inference",
          "model_sha256":model,"server_sha256":digest(a.server),"aether_sha256":digest(a.aether),
          "runner_sha256":digest(Path(__file__)),"judge_sha256":digest(CAL),
          "order":schedule,"max_generated_tokens_per_turn":CAP,"max_turns":TURNS,
          "context":4096,"threads":4,"request_seconds":60,"initial_messages":prompts()})
    preflight(a.aether)
    put(a.out/"preflight.json",{"same_candidate_passes_both_writers":True,"rejects_duplicate_keys":True})
    out=[]
    for i,(name,seed) in enumerate(schedule):
        folder=a.out/f"{i+1}-{name}"
        folder.mkdir()
        out.append(episode(name,seed,a,folder))
        print(json.dumps(out[-1]),flush=True)
    put(a.out/"results.json",out)

if __name__=="__main__":
    main()
