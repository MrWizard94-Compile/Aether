"""Run a paired local public application-refactor calibration, not a holdout."""
import argparse
import json
from pathlib import Path
import socket
import subprocess
import tempfile
import time

import intent_rename_tools as t
import qualify_shared_reference as pin
from run_typed_edit_pilot import compact

rt=pin.rt
ORDER=("semantic","ordinary")
SEED=15019
TOKENS,CX,TIMEOUT=180,8192,120
INSTRUCTIONS=(
    "Rename the stock library's exported quantity parser to parse_slot_quantity. "
    "Update all callers bound to that export and preserve everything else, including "
    "the audit library's separate export with the same short name. Preserve runtime behavior."
)
COMMON=(
    "Issue one JSON action at a time, matching the tool schema. list returns units. "
    "read takes a unit path, a 1-based start line and count up to 12. search takes a symbol, "
    "and returns numbered occurrences with units and source lines. public_check runs the "
    "visible behavior smoke test; it does not judge rename scope. finish ends the episode. "
    "Each candidate replaces any previous candidate and starts from the original snapshot. "
)
EXTRA={
    "ordinary": "replace takes a list of match numbers from search for the old symbol. "
                "Choose only the occurrences you want changed to the requested spelling; "
                "the writer applies them in one coordinated Git diff.",
    "semantic": "rename takes the declaring unit path, the old identifier as before, "
                "and the requested identifier as after. The Aether compiler resolves and "
                "validates the project rename before returning a candidate.",
}


def messages(arm):
    return [{"role":"system","content":COMMON+EXTRA[arm]},
            {"role":"user","content":INSTRUCTIONS}]


def request(arm,msg,turn):
    menu={**t.COMMON,**t.ROUTE[arm]}
    spec=[]
    for name,fields in menu.items():
        props={"action":{"type":"string","const":name}}
        for key in fields:
            if key=="matches":
                props[key]={"type":"array","items":{"type":"integer"},"minItems":1,"maxItems":10}
            else:
                props[key]={"type":"integer" if key in ("start","count") else "string"}
        spec.append({"type":"object","properties":props,"required":list(props),
                     "additionalProperties":False})
    return {"model":"local","seed":SEED+turn-1,"temperature":0,"max_tokens":TOKENS,
            "cache_prompt":False,"messages":msg,"response_format":{
              "type":"json_schema","json_schema":{"name":"rename_action","strict":True,
                                                  "schema":{"anyOf":spec}}}}


def live_episode(args,arm):
    dest=args.out/arm
    dest.mkdir()
    start=time.monotonic()
    result={"arm":arm,"turns":[],"outcome":"runtime_error"}
    msg=messages(arm)
    with tempfile.TemporaryDirectory() as work,(dest/"runtime.log").open("xb") as log:
        try:
            sess=t.Session(Path(work),args.aether,args.repo,arm)
            with socket.socket() as sock:
                sock.bind(("127.0.0.1",0))
                port=sock.getsockname()[1]
            proc=subprocess.Popen([str(args.server),"-m",str(args.model),"-ngl","0",
                "-c",str(CX),"-t","4","--host","127.0.0.1","--port",str(port),
                "--parallel","1"],cwd=args.server.parent,stdout=log,stderr=log,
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
                result["cold_ready_seconds"]=round(time.monotonic()-start,3)
                for turn in range(1,t.CAP+1):
                    stem=f"{turn:02d}"
                    row={"step":turn}
                    result["turns"].append(row)
                    req=request(arm,msg,turn)
                    rt.put(dest/f"{stem}-request.json",req)
                    tick=time.monotonic()
                    reply=rt.call(port,"v1/chat/completions",req,TIMEOUT)
                    rt.put(dest/f"{stem}-response.json",reply)
                    choice=reply["choices"][0]
                    raw=choice["message"].get("content") or ""
                    row.update(usage=reply.get("usage"),finish_reason=choice.get("finish_reason"),
                               inference_seconds=round(time.monotonic()-tick,3))
                    tick=time.monotonic()
                    feedback=sess.handle(raw)
                    row["tool_seconds"]=round(time.monotonic()-tick,3)
                    rt.put(dest/f"{stem}-tool.json",feedback)
                    if feedback["status"]=="candidate_saved":
                        rt.put(dest/f"{stem}-candidate.json",sess.candidate)
                    if sess.finished:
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
            result["termination"]="finish" if sess.finished else "cap"
            if sess.candidate is not None:
                rt.put(dest/"candidate.json",sess.candidate)
            result["outcome"]=t.score(sess)
        except (OSError,RuntimeError,KeyError,ValueError,TypeError,IndexError,subprocess.TimeoutExpired) as exc:
            result["error_type"]=type(exc).__name__
            if type(getattr(exc,"code",None)) is int:
                result["http_error"]=exc.code
    result["elapsed_seconds"]=round(time.monotonic()-start,3)
    rt.put(dest/"result.json",result)
    print(compact(result),flush=True)
    return result


def run(args):
    for key,expected in (("aether",pin.EXE),("model",pin.MODEL),("server",pin.SERVER)):
        value=getattr(args,key).resolve(strict=True)
        if rt.digest(value)!=expected:
            raise ValueError("wrong digest for "+key)
        setattr(args,key,value)
    args.repo=args.repo.resolve(strict=True)
    preflight=t.preflight(args.aether,args.repo)
    with tempfile.TemporaryDirectory() as tmp:
        original=t.fixture.fixture(args.repo,Path(tmp))
    args.out.mkdir()
    sources=[Path(__file__),Path(t.__file__),Path(t.fixture.__file__),Path(t.base.__file__),
             Path(pin.__file__),Path(pin.previous.__file__),Path(pin.previous.previous.__file__),
             pin.previous.previous.RUNTIME_SUPPORT,Path(__file__).with_name("run_typed_edit_pilot.py")]
    rt.put(args.out/"freeze.json",{
        "classification":"one public paired practical refactor; not a holdout",
        "sources":{x.name:rt.digest(x) for x in sources},
        "unit_sources":original,"unit_sha256":{k:t.fixture.sha(v.encode()) for k,v in original.items()},
        "model_sha256":pin.MODEL,"runtime_sha256":pin.SERVER,"compiler_sha256":pin.EXE,
        "compiler_commit":pin.PRODUCT,"preflight":preflight,"runtime_cases":t.fixture.CASES,
        "turn_limit":t.CAP,"response_bytes":t.BYTES,"max_tokens":TOKENS,
        "context":CX,"timeout_seconds":TIMEOUT,"cold_slot":True,"threads":4,"seed":SEED,
        "allocation":[{"arm":name,"request":request(name,messages(name),1)} for name in ORDER],
        "reporting":"report both slots including failures; no exclusions, reruns or professional claim",
    })
    rt.put(args.out/"results.json",[live_episode(args,arm) for arm in ORDER])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("repo","aether","model","server","out"):
        parser.add_argument("--"+name,required=True,type=Path)
    run(parser.parse_args())
