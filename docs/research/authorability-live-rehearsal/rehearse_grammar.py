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
KEYS = ("app", "lib")
CAP = 192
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
                "name":"paired_weave_replacements","strict":True,"schema":{"type":"object",
                "properties":{k:{"type":"string","pattern":"^export weave "+("score" if k=="app" else "double")+r" [^\n\r]+:\n(?:  [^\n\r]+\n)*  [^\n\r]+$"} for k in KEYS},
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
    for source in obj.values():
        if not isinstance(source,str) or len(source.encode("utf-8")) > 1024 or not re.fullmatch(
            r"export weave [^\n\r]+:\n(?:  [^\n\r]+\n)*  [^\n\r]+",source):
            raise ValueError("not one bounded exported weave")
    return cal.pair(obj["app"],obj["lib"])

def public_build(wd, exe, candidate):
    project = cal.fixture(wd,candidate)
    return cal.execute(wd,exe,"project","build",str(project),"--output","public.aeth")

def prompts():
    task = ("Make math.double accept a second Whole parameter delta and return double n plus delta. "
            "Change score to pass 1 and keep its single-parameter interface. "
            "Return one JSON object with app and lib strings. Each string must contain the complete "
            "replacement export weave, without surrounding prose or a trailing newline. JSON example for an unrelated weave: "
            r'{"app":"export weave measure [x: Whole] -> Whole:\n  yield x","lib":"export weave id [v: Whole] -> Whole:\n  yield v"}. '
            "Use Aether's prefix operations, e.g. sum a b; do not put world or import declarations into either field. "
            "Make no other edits.")
    listing = "".join("\n\n"+path+"\n"+src for path,src in cal.BASE.items())
    return [{"role":"system","content":"You are editing a small Aether project. Follow the precise output contract."},
            {"role":"user","content":task+listing}]

def preflight(exe):
    with tempfile.TemporaryDirectory() as temp:
        root=Path(temp)
        for name, writer in (("text",lambda wd,c:cal.text_adapter(wd,c)),
                             ("semantic",lambda wd,c:cal.semantic_adapter(wd,exe,c))):
            got=writer(root/name,cal.PRIMARY)
            assert got==cal.PRIMARY and cal.score(root/(name+"-judge"),exe,got)=="pass"
    try:
        decode('{"app":"a","app":"b","lib":"c"}')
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
                row={"turn":i+1,"inference_seconds":round(time.monotonic()-t,3),"tokens":response.get("usage")}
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
                row["validation_seconds"]=round(time.monotonic()-t-row["inference_seconds"],3)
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
                                  {"role":"user","content":detail+". Resubmit both complete weave replacements."}]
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
    assert model=="724fb256bec1ff062b2f65e4569e871ad2e95ab2a3989723d1769c54294730b7"
    assert digest(a.aether)=="349d415fadac053f14947013fd04d51ce069e3e0b68d69bdc864c1e00d700eba"
    schedule=[("text",719),("semantic",719),("semantic",337),("text",337)]
    put(a.out/"freeze.json",{"classification":"public diagnostic replay with an explicit weave-prefix grammar; one reused task, two seeds",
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
