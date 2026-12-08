"""Run a paired two-task public calibration on a pinned local model."""
import argparse
import json
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import scoped_agent_tools as s
import run_bounded_agent as previous

rt=previous.rt
TOKENS, TIMEOUT, CTX=192,100,8192
ORDER=((0,"ordinary",2537),(0,"semantic",2537),(1,"semantic",3861),(1,"ordinary",3861))
COMMON="""Use exactly one JSON object per reply to operate the editor.
{"action":"list"}
{"action":"regions"}
{"action":"read","unit":"lib/math.ae","start":1,"count":12}
{"action":"propose","region":"adjust","before":"original editable text","after":"new text"}
{"action":"public_check"}
{"action":"finish"}
The only editable bodies are named exercise (caller) and adjust (library policy).
Use regions to learn the exact line windows. The helper and every weave header are read-only.
A proposal replaces exact original text in one region and replaces the previous candidate.
Read and reuse the helper. If rejected, change your action using the returned hint.
Use the existing prefix Aether forms, e.g. bind mutable x <- product n 2,
choose less 5 n:, revise x <- sum x 1, yield x. Declare bindings before choose.
Use two spaces per indent level. Check the public example before finish.
"""
EXTRA={
    "ordinary":'\nSearch with {"action":"grep","symbol":"name"} to find source lines.',
    "semantic":'\nInspect with {"action":"structure"} to see compiled weave and call names, or '+
               '{"action":"source_line","unit":"lib/math.ae","weave":"adjust","statement":"exact statement"}.',
}
def messages(fixture,arm):
    example=fixture.public[0]
    return [{"role":"system","content":COMMON+EXTRA[arm]},
            {"role":"user","content":fixture.task.instruction+
                f"\nPublic check: exercise({example[0]}) = {example[1]}. Start with an editor action."}]

def request(arm, msg, seed, step):
    def schema(name,fields):
        props={"action":{"type":"string","const":name}}
        props.update({k:{"type":"integer" if k in ("start","count") else "string"} for k in fields})
        return {"type":"object","properties":props,"required":list(props),"additionalProperties":False}
    menu={**s.COMMON,**s.ROUTES[arm]}
    return {"model":"local","seed":seed+step-1,"temperature":0,"max_tokens":TOKENS,
            "cache_prompt":False,"messages":msg,"response_format":{"type":"json_schema","json_schema":{
            "name":"scoped_editor_action","strict":True,"schema":{"anyOf":[schema(k,v) for k,v in menu.items()]}}}}

def episode(out,args,fixture,arm,seed):
    begin=time.monotonic()
    result={"task":fixture.task.slug,"arm":arm,"seed":seed,"turns":[],"outcome":"runtime_error"}
    msg=messages(fixture,arm)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
    with tempfile.TemporaryDirectory() as tmp,(out/"runtime.log").open("xb") as log:
        try:
            sess=s.Session(Path(tmp),args.aether,arm,fixture)
            proc=subprocess.Popen([str(args.server),"-m",str(args.model),"-ngl","0","-c",str(CTX),
                "-t","4","--host","127.0.0.1","--port",str(port),"--parallel","1"],cwd=args.server.parent,
                stdout=log,stderr=log,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            try:
                for _ in range(120):
                    if proc.poll() is not None:
                        raise RuntimeError("runtime stopped")
                    try:
                        if rt.call(port,"health").get("status")=="ok":
                            break
                    except OSError:
                        pass
                    time.sleep(.25)
                else:
                    raise TimeoutError("runtime not ready")
                result["cold_ready_seconds"]=round(time.monotonic()-begin,3)
                for step in range(1,s.CAP+1):
                    stem=f"{step:02d}"
                    req=request(arm,msg,seed,step)
                    rt.put(out/f"{stem}-request.json",req)
                    row={"step":step}
                    result["turns"].append(row)
                    tick=time.monotonic()
                    reply=rt.call(port,"v1/chat/completions",req,TIMEOUT)
                    rt.put(out/f"{stem}-response.json",reply)
                    choice=reply["choices"][0]
                    row.update(inference_seconds=round(time.monotonic()-tick,3),
                               usage=reply.get("usage"),finish_reason=choice.get("finish_reason"))
                    raw=choice["message"].get("content") or ""
                    tick=time.monotonic()
                    feedback=sess.perform(raw)
                    row.update(tool_seconds=round(time.monotonic()-tick,3))
                    rt.put(out/f"{stem}-tool.json",feedback)
                    if sess.finished:
                        break
                    msg=msg+[{"role":"assistant","content":raw},{"role":"user","content":
                        "Tool response: "+s.canonical(feedback)+"\nGive the next tool action."}]
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
            result["termination"]="finish" if sess.finished else "cap"
            if sess.candidate is not None:
                rt.put(out/"candidate.json",sess.candidate)
            result["outcome"]=s.score_after_session(sess)
        except (OSError,RuntimeError,KeyError,ValueError,IndexError,subprocess.TimeoutExpired) as e:
            result["error_type"]=type(e).__name__
            if type(getattr(e,"code",None)) is int:
                result["http_error"]=e.code
    result["elapsed_seconds"]=round(time.monotonic()-begin,3)
    rt.put(out/"result.json",result)
    print(json.dumps(result),flush=True)
    return result

def main(args):
    for key in ("aether","model","server"):
        setattr(args,key,getattr(args,key).resolve(strict=True))
    args.out=args.out.resolve()
    model,aether=rt.digest(args.model),rt.digest(args.aether)
    if model!="509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c" or aether!="349d415fadac053f14947013fd04d51ce069e3e0b68d69bdc864c1e00d700eba":
        raise ValueError("wrong model or compiler pin")
    s.preflight(args.aether)
    args.out.mkdir()
    inputs=(Path(__file__),Path(s.__file__),Path(s.base.__file__),Path(s.p.__file__),Path(s.p.cal.__file__),
            Path(s.v0.__file__),Path(s.full.__file__),Path(previous.__file__),Path(previous.previous.__file__),
            previous.previous.RUNTIME_SUPPORT)
    order=[(s.CLUSTERS[i],arm,seed) for i,arm,seed in ORDER]
    rt.put(args.out/"freeze.json",{
        "classification":"two public pilot tasks, not held out or confirmatory",
        "sources":{x.name:rt.digest(x) for x in inputs},
        "model_sha256":model,"aether_sha256":aether,"server_sha256":rt.digest(args.server),
        "action_limit":s.CAP,"tokens_per_reply":TOKENS,"timeout_seconds":TIMEOUT,
        "context":CTX,"response_bytes":s.base.BYTES,"cold_start":True,
        "allocation":[dict(task=f.task.slug,arm=arm,seed=seed,request=request(arm,messages(f,arm),seed,1))
                      for f,arm,seed in order],
    })
    results=[]
    for i,(task,arm,seed) in enumerate(order,1):
        folder=args.out/f"{i:02d}-{task.task.slug}-{arm}"
        folder.mkdir()
        results.append(episode(folder,args,task,arm,seed))
    rt.put(args.out/"results.json",results)

if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    for name in ("aether","model","server","out"):
        cli.add_argument("--"+name,required=True,type=Path)
    main(cli.parse_args())
