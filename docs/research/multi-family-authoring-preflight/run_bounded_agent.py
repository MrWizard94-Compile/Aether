"""Paired public calibration with a local model operating bounded editor tools."""
import argparse
import json
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import bounded_agent_tools as b
import run_full_units as previous

rt=previous.rt
ORDER=("semantic","ordinary")
SEED, TOKENS, TIMEOUT, CTX = 1637, 192, 100, 8192
COMMON = """You are editing two Aether source files. Each reply is exactly one JSON object for one tool action.
Common actions:
{"action":"list"}
{"action":"read","unit":"lib/math.ae","start":1,"count":12}
{"action":"propose","unit":"lib/math.ae","before":"exact existing text","after":"replacement"}
{"action":"public_check"}
{"action":"finish"}
Line numbers are 1-based, count <=12. Propose one anchor in the original files. Each successful proposal replaces the prior candidate. No writes outside exercise or load bodies. Inspect before editing and run public_check before finishing.
Aether uses two-space indentation. Sample syntax on unrelated code:
  bind part <- product x 2
  bind mutable answer <- 0
  choose less 0 x:
    revise answer <- sum part 1
  yield answer
Bind locals outside conditional branches. Module calls use call alias.function arg with space-separated arguments. Within a file use call function arg. No shell, external libraries, or other tools.
"""
EXTRA = {
    "ordinary": '\nExtra ordinary action: {"action":"grep","symbol":"symbol_name"}',
    "semantic": '\nExtra semantic actions: {"action":"structure"} or '+
                '{"action":"source_line","unit":"lib/math.ae","weave":"weave_name","statement":"exact statement pattern"}',
}
def messages(arm):
    return [
        {"role":"system","content":COMMON+EXTRA[arm]},
        {"role":"user","content":b.TASK.instruction+"\nPublic check: exercise(6) = 5. Start with a tool call."},
    ]

def request(arm, msg, step):
    menus={**b.SHARED,**b.ROUTES[arm]}
    def schema(name,fields):
        props={"action":{"type":"string","const":name}}
        props.update({k:{"type":"integer" if k in ("start","count") else "string"} for k in fields})
        return {"type":"object","properties":props,"required":list(props),"additionalProperties":False}
    return {"model":"local","seed":SEED+step-1,"temperature":0,"max_tokens":TOKENS,
            "cache_prompt":False,"messages":msg,"response_format":{"type":"json_schema","json_schema":{
            "name":"one_action","strict":True,"schema":{"anyOf":[schema(k,v) for k,v in menus.items()]}}}}

def one(out,args,arm):
    elapsed=time.monotonic()
    result={"arm":arm,"seed":SEED,"turns":[],"outcome":"runtime_error","tool_seconds":0.0}
    msg=messages(arm)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
    with tempfile.TemporaryDirectory() as tmp,(out/"runtime.log").open("xb") as log:
        try:
            path=Path(tmp)
            session=b.Session(path,args.aether,arm)
            proc=subprocess.Popen([str(args.server),"-m",str(args.model),"-ngl","0","-c",str(CTX),
                "-t","4","--host","127.0.0.1","--port",str(port),"--parallel","1"],
                cwd=args.server.parent,stdout=log,stderr=log,
                creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            try:
                for _ in range(120):
                    if proc.poll() is not None:
                        raise RuntimeError("server stopped")
                    try:
                        if rt.call(port,"health").get("status")=="ok":
                            break
                    except OSError:
                        pass
                    time.sleep(.25)
                else:
                    raise TimeoutError("server not ready")
                result["cold_ready_seconds"]=round(time.monotonic()-elapsed,3)
                for step in range(1,b.CAP+1):
                    req=request(arm,msg,step)
                    rt.put(out/f"{step:02d}-request.json",req)
                    t=time.monotonic()
                    reply=rt.call(port,"v1/chat/completions",req,TIMEOUT)
                    rt.put(out/f"{step:02d}-response.json",reply)
                    row={"step":step,"inference_seconds":round(time.monotonic()-t,3),"usage":reply.get("usage")}
                    result["turns"].append(row)
                    choice=reply["choices"][0]
                    raw=choice["message"].get("content") or ""
                    t=time.monotonic()
                    feedback=session.perform(raw)
                    row.update(tool_seconds=round(time.monotonic()-t,3),finish_reason=choice.get("finish_reason"))
                    result["tool_seconds"]+=row["tool_seconds"]
                    rt.put(out/f"{step:02d}-tool.json",feedback)
                    if session.finished:
                        break
                    msg=msg+[{"role":"assistant","content":raw},{"role":"user","content":
                        "Tool response: "+json.dumps(feedback,separators=(",",":"))+"\nGive the next tool action."}]
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
            # Do not add this answer to any model messages. Process is stopped.
            if session.candidate is not None:
                rt.put(out/"candidate.json",session.candidate)
            result["termination"]="finish" if session.finished else "cap"
            result["outcome"]=b.score_after_session(session)
        except (OSError,RuntimeError,KeyError,ValueError,IndexError,subprocess.TimeoutExpired) as exc:
            result["error_type"]=type(exc).__name__
            if isinstance(exc, OSError) and type(getattr(exc,"code",None)) is int:
                result["http_error"]=exc.code
    result["elapsed_seconds"]=round(time.monotonic()-elapsed,3)
    rt.put(out/"result.json",result)
    print(json.dumps(result),flush=True)
    return result

def main(args):
    for key in ("aether","model","server"):
        setattr(args,key,getattr(args,key).resolve(strict=True))
    args.out=args.out.resolve()
    model,aether=rt.digest(args.model),rt.digest(args.aether)
    if model!="509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c" or aether!="349d415fadac053f14947013fd04d51ce069e3e0b68d69bdc864c1e00d700eba":
        raise ValueError("model or Aether binary differs from calibration pin")
    b.preflight(args.aether)
    args.out.mkdir()
    scripts=(Path(__file__),Path(b.__file__),Path(b.p.__file__),Path(b.v0.__file__),
             Path(b.full.__file__),previous.RUNTIME_SUPPORT,Path(previous.__file__),
             Path(b.p.cal.__file__))
    rt.put(args.out/"freeze.json",{
        "classification":"public development, single paired task, not independent or held-out",
        "model_sha256":model,"aether_sha256":aether,"server_sha256":rt.digest(args.server),
        "sources":{p.name:rt.digest(p) for p in scripts},
        "context":CTX,"action_limit":b.CAP,"generated_tokens_per_action":TOKENS,
        "online_tool_response_bytes":b.BYTES,"request_timeout":TIMEOUT,"cold_start":True,
        "intervention":"alternative additional discovery tool and writer, with shared line-read fallback",
        "allocation":[{"arm":arm,"first_request":request(arm,messages(arm),1)} for arm in ORDER],
    })
    rows=[]
    for i,arm in enumerate(ORDER,1):
        folder=args.out/f"{i:02d}-{arm}"
        folder.mkdir()
        rows.append(one(folder,args,arm))
    rt.put(args.out/"results.json",rows)

if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    for name in ("aether","model","server","out"):
        ap.add_argument("--"+name,type=Path,required=True)
    main(ap.parse_args())

