"""Public paired typed-proposal pilot, using exclusively local inference."""
import argparse
import json
from pathlib import Path
import socket
import subprocess
import tempfile
import time

import qualify_shared_reference as pinned
import typed_edit_preflight as tools

rt = pinned.rt
ALLOC = ((0,"ordinary",8801),(0,"semantic",8801),(1,"semantic",8839),(1,"ordinary",8839))
TOKEN_LIMIT, TIMEOUT, CONTEXT = 320, 120, 8192
COMMON = """Use one tool action JSON object per reply. Both editing environments share this tool menu:
{"action":"regions"} shows writable bodies and 12-character snapshots.
{"action":"list"} lists source files.
{"action":"read","unit":"lib/math.ae","start":1,"count":12} reads up to 12 numbered lines.
{"action":"grep","symbol":"name"} searches source symbols.
{"action":"submit","edits":[{"region":"exercise","snapshot":"copy matching snapshot","rows":[["return","sum","n",1]]}]} proposes typed statement rows. Include all intended edits together; each submit starts from the original snapshot and replaces any earlier candidate. Never send weave headers or source text. The above is an unrelated format example, not a solution.
{"action":"public_check"} checks the visible example.
{"action":"finish"} stops.
Rows: ["let","x","call","alias.helper","n"] binds a value, ["var","x",0] binds a mutable value, ["if","less",2,"n"] opens a branch, ["set","x","sum","x",1] changes a mutable value, ["end"] closes the branch, ["return","x"] returns it (outside a branch). Expressions are a name or literal, or [sum|difference|product, atom, atom], or [call, callee, atom]. No new declarations or imports. End a branch before returning. Read both editable units before writing; change both bodies as required. Copy each matching snapshot from regions.
"""
EXTRA = {
    "ordinary":"You have numbered text search, reads, and a coordinated Git diff writer.",
    "semantic":'You also have {"action":"structure"} for the locked workspace inspection and '
               '{"action":"source_line","unit":"lib/math.ae","weave":"policy","statement":"exact statement without leading spaces"} '
               'for version-checked source location. Your coordinated writer uses an Aether transaction.',
}


def compact(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"))


def prompt(fixture,arm):
    n, expected=fixture.public[0]
    return [{"role":"system","content":COMMON+EXTRA[arm]},
            {"role":"user","content":fixture.task.instruction+
             f"\nVisible example: exercise({n}) = {expected}. Start with one tool action."}]


def request(arm,messages,seed,turn):
    string={"type":"string"}
    integer={"type":"integer"}
    rows={"type":"array","minItems":1,"maxItems":10,"items":{"type":"array",
          "minItems":1,"maxItems":5,"items":{"anyOf":[string,integer]}}}
    def obj(fields):
        return {"type":"object","required":list(fields),"properties":fields,"additionalProperties":False}
    edits={"type":"array","minItems":1,"maxItems":2,"items":obj(
            {"region":{"type":"string","enum":list(tools.REGIONS)},
             "snapshot":string,"rows":rows})}
    menu={**tools.ACTIONS,**(tools.SEMANTIC if arm=="semantic" else {})}
    spec=[obj({"action":{"type":"string","const":key},
          **{name:edits if name=="edits" else integer if name in ("start","count") else string
             for name in fields}}) for key,fields in menu.items()]
    return {"model":"local","seed":seed+turn-1,"temperature":0,"max_tokens":TOKEN_LIMIT,
            "cache_prompt":False,"messages":messages,"response_format":{
                "type":"json_schema","json_schema":{"name":"typed_calibration_action",
                    "strict":True,"schema":{"anyOf":spec}}}}


def episode(directory,args,fixture,arm,seed):
    directory.mkdir()
    result={"task":fixture.task.slug,"arm":arm,"seed":seed,"turns":[],"outcome":"runtime_error"}
    begin=time.monotonic()
    messages=prompt(fixture,arm)
    with tempfile.TemporaryDirectory() as work,(directory/"runtime.log").open("xb") as log:
        try:
            sess=tools.Session(Path(work),args.aether,fixture,arm)
            with socket.socket() as sock:
                sock.bind(("127.0.0.1",0))
                port=sock.getsockname()[1]
            proc=subprocess.Popen([str(args.server),"-m",str(args.model),"-ngl","0","-c",str(CONTEXT),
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
                for turn in range(1,tools.CAP+1):
                    prefix=directory/f"{turn:02d}"
                    row={"step":turn}
                    result["turns"].append(row)
                    req=request(arm,messages,seed,turn)
                    rt.put(prefix.with_name(prefix.name+"-request.json"),req)
                    started=time.monotonic()
                    reply=rt.call(port,"v1/chat/completions",req,TIMEOUT)
                    rt.put(prefix.with_name(prefix.name+"-response.json"),reply)
                    choice=reply["choices"][0]
                    raw=choice["message"].get("content") or ""
                    row.update(usage=reply.get("usage"),finish_reason=choice.get("finish_reason"),
                               inference_seconds=round(time.monotonic()-started,3))
                    started=time.monotonic()
                    feedback=sess.handle(raw)
                    row["tool_seconds"]=round(time.monotonic()-started,3)
                    rt.put(prefix.with_name(prefix.name+"-tool.json"),feedback)
                    if feedback["status"]=="candidate_saved":
                        rt.put(prefix.with_name(prefix.name+"-candidate.json"),sess.candidate)
                    if sess.finished:
                        break
                    messages=messages+[{"role":"assistant","content":raw},{"role":"user","content":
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
                rt.put(directory/"candidate.json",sess.candidate)
            result["outcome"]=tools.score(sess)
        except (OSError,RuntimeError,KeyError,ValueError,TypeError,IndexError,subprocess.TimeoutExpired) as e:
            result["error_type"]=type(e).__name__
            if type(getattr(e,"code",None)) is int:
                result["http_error"]=e.code
    result["elapsed_seconds"]=round(time.monotonic()-begin,3)
    rt.put(directory/"result.json",result)
    print(compact(result),flush=True)
    return result


def run(args):
    for key,pin in (("aether",pinned.EXE),("model",pinned.MODEL),("server",pinned.SERVER)):
        path=getattr(args,key).resolve(strict=True)
        if rt.digest(path)!=pin:
            raise ValueError("incorrect "+key+" digest")
        setattr(args,key,path)
    here=Path(__file__).resolve().parent
    items=(Path(__file__),Path(tools.__file__),Path(tools.base.__file__),
           Path(tools.routes.__file__),Path(tools.full.__file__),Path(tools.p.__file__),
           Path(tools.p.cal.__file__),Path(pinned.__file__),Path(pinned.previous.__file__),
           Path(pinned.previous.previous.__file__),pinned.previous.previous.RUNTIME_SUPPORT)
    args.out.mkdir()
    rt.put(args.out/"freeze.json",{
        "classification":"two public paired multi-unit calibration tasks; not held-out or confirmatory",
        "sources":{path.name:rt.digest(path) for path in items},
        "model_sha256":pinned.MODEL,"compiler_sha256":pinned.EXE,"compiler_commit":pinned.PRODUCT,
        "runtime_sha256":pinned.SERVER,"preflight":json.loads(args.preflight.read_bytes()),
        "tools_per_episode":tools.CAP,"response_bytes":tools.BYTES,"generation_tokens":TOKEN_LIMIT,
        "timeout_seconds":TIMEOUT,"context":CONTEXT,"threads":4,"cold_slots":True,
        "reporting":"all allocated slots; no reruns; separate refusal and behavior; no claim after public pilot",
        "allocation":[dict(task=tools.FIXTURES[i].task.slug,arm=arm,seed=seed,
                           initial=tools.FIXTURES[i].task.sources(tools.FIXTURES[i].task.old),
                           evaluation=tools.FIXTURES[i].task.cases,
                           request=request(arm,prompt(tools.FIXTURES[i],arm),seed,1))
                      for i,arm,seed in ALLOC]})
    results=[]
    for j,(i,arm,seed) in enumerate(ALLOC,1):
        case=tools.FIXTURES[i]
        results.append(episode(args.out/f"{j:02d}-{case.task.slug}-{arm}",args,case,arm,seed))
    rt.put(args.out/"results.json",results)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("aether","model","server","preflight","out"):
        parser.add_argument("--"+key,type=Path,required=True)
    run(parser.parse_args())
