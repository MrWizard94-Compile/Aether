"""Separate local Granite calibration on the public Gate Drill refactor."""
import argparse
import json
from pathlib import Path
import socket
import subprocess
import tempfile
import time

import gate_drill_refactor_tools as t
import qualify_shared_reference as pin
from run_typed_edit_pilot import compact

rt=pin.rt
GRANITE="77bcee066a76dcdd10d0d123c87e32c8ec2c74e31b6ffd87ebee49c9ac215dca"
REVISION="e40e9dd739c7be00fa965c16ce167088190ce114"
ORDER=("ordinary","semantic")
SEED=37199
TOKENS,CONTEXT,TIMEOUT=160,8192,120
TASK=("Rename the exact exported identifier 'replay' from the Gate Drill rules to "
      "'apply_event_log' and update its callers. Do not change user-facing text, "
      "local variables, other symbols, or behavior. Use tools to find the declaring file.")
COMMON=("Use one JSON action according to the provided schema. Start with search of the "
        "exact old identifier from the task. Numbered search shows all occurrences, "
        "including unrelated text or variables. Use list to find exact file paths, read "
        "for context, public_check for an exit-code smoke test, and finish when done. "
        "The latest accepted candidate replaces previous ones. Public check does not decide edit scope.")
EXTRA={"ordinary":"Use replace with the list of only the match numbers you want changed in one edit.",
       "semantic":"Use rename with the declaring unit path and the exact before and after identifiers."}


def prompt(arm):
    return [{"role":"system","content":COMMON+" "+EXTRA[arm]},{"role":"user","content":TASK}]


def request(arm,msg,turn):
    menu={**t.COMMON,**t.ROUTE[arm]}
    variants=[]
    for action,keys in menu.items():
        props={"action":{"type":"string","const":action}}
        for k in keys:
            props[k]=({"type":"array","items":{"type":"integer"},"minItems":1,"maxItems":22}
                      if k=="matches" else {"type":"integer" if k in ("start","count") else "string"})
        variants.append({"type":"object","properties":props,"required":list(props),
                        "additionalProperties":False})
    return {"model":"local","seed":SEED+turn-1,"temperature":0,"max_tokens":TOKENS,
            "cache_prompt":False,"messages":msg,"response_format":{
              "type":"json_schema","json_schema":{"name":"refactor_action","strict":True,
                                                   "schema":{"anyOf":variants}}}}


def episode(args,arm):
    start=time.monotonic()
    folder=args.out/arm
    folder.mkdir()
    state={"arm":arm,"turns":[],"outcome":"runtime_error"}
    msg=prompt(arm)
    with tempfile.TemporaryDirectory() as temp,(folder/"runtime.log").open("xb") as log:
        try:
            session=t.Session(Path(temp),args.aether,args.repo,arm)
            with socket.socket() as sock:
                sock.bind(("127.0.0.1",0))
                port=sock.getsockname()[1]
            proc=subprocess.Popen([str(args.server),"-m",str(args.model),"-ngl","0",
                "-c",str(CONTEXT),"-t","4","--host","127.0.0.1","--port",str(port),"--parallel","1"],
                cwd=args.server.parent,stdout=log,stderr=log,
                creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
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
                for step in range(1,t.CAP+1):
                    prefix=f"{step:02d}"
                    row={"step":step}
                    state["turns"].append(row)
                    req=request(arm,msg,step)
                    rt.put(folder/f"{prefix}-request.json",req)
                    tick=time.monotonic()
                    reply=rt.call(port,"v1/chat/completions",req,TIMEOUT)
                    rt.put(folder/f"{prefix}-response.json",reply)
                    choice=reply["choices"][0]
                    raw=choice["message"].get("content") or ""
                    row.update(usage=reply.get("usage"),finish_reason=choice.get("finish_reason"),
                               inference_seconds=round(time.monotonic()-tick,3))
                    tick=time.monotonic()
                    feedback=session.handle(raw)
                    row["tool_seconds"]=round(time.monotonic()-tick,3)
                    rt.put(folder/f"{prefix}-tool.json",feedback)
                    if feedback["status"]=="candidate_saved":
                        rt.put(folder/f"{prefix}-candidate.json",session.candidate)
                    if session.finished:
                        break
                    msg=msg+[{"role":"assistant","content":raw},{"role":"user","content":
                              "Tool response: "+compact(feedback)+"\nGive the next action."}]
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
            state["termination"]="finish" if session.finished else "cap"
            if session.candidate is not None:
                rt.put(folder/"candidate.json",session.candidate)
            state["outcome"]=t.score(session)
        except (OSError,RuntimeError,KeyError,ValueError,TypeError,IndexError,subprocess.TimeoutExpired) as exc:
            state["error_type"]=type(exc).__name__
            if type(getattr(exc,"code",None)) is int:
                state["http_error"]=exc.code
    state["elapsed_seconds"]=round(time.monotonic()-start,3)
    rt.put(folder/"result.json",state)
    print(compact(state),flush=True)
    return state


def main(args):
    for name,digest in (("aether",pin.EXE),("model",GRANITE),("server",pin.SERVER)):
        path=getattr(args,name).resolve(strict=True)
        if rt.digest(path)!=digest:
            raise ValueError("wrong "+name+" digest")
        setattr(args,name,path)
    args.repo=args.repo.resolve(strict=True)
    controls=t.preflight(args.aether,args.repo)
    manifest,source=t.gate.source(args.repo)
    args.out.mkdir()
    paths=(Path(__file__),Path(t.__file__),Path(t.gate.__file__),Path(t.gate.core.__file__),
           Path(t.intent.__file__),Path(t.intent.base.__file__),Path(pin.__file__),
           Path(pin.previous.__file__),Path(pin.previous.previous.__file__),
           pin.previous.previous.RUNTIME_SUPPORT,Path(__file__).with_name("run_typed_edit_pilot.py"))
    rt.put(args.out/"freeze.json",{
        "classification":"two public calibration slots, never confirmatory or pooled with Qwen",
        "sources":{p.name:rt.digest(p) for p in paths},
        "weights_revision":REVISION,"model_sha256":GRANITE,"compiler_sha256":pin.EXE,
        "compiler_commit":pin.PRODUCT,"runtime_sha256":pin.SERVER,"controls":controls,
        "manifest":manifest,"initial":source,"cold":True,"threads":4,"context":CONTEXT,
        "turn_cap":t.CAP,"output_bytes":t.BYTES,"tokens_each":TOKENS,"timeout_seconds":TIMEOUT,
        "seed":SEED,"allocation":[{"arm":arm,"request":request(arm,prompt(arm),1)} for arm in ORDER]})
    rt.put(args.out/"results.json",[episode(args,arm) for arm in ORDER])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("aether","model","server","repo","out"):
        parser.add_argument("--"+name,type=Path,required=True)
    main(parser.parse_args())
