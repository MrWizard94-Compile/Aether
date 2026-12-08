"""Matched two-writer local calibration. All tasks are public development fixtures."""
import argparse
import importlib.util
import json
from pathlib import Path
import re
import socket
import subprocess
import tempfile
import time
import preflight as p

RUNTIME_SUPPORT = Path(__file__).resolve().parents[1] / "authorability-live-rehearsal/rehearse_slots_7b.py"
spec = importlib.util.spec_from_file_location("local_runtime", RUNTIME_SUPPORT)
rt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rt)

CAP, TURNS, REQUEST_SECONDS = 256, 2, 100
KEYS = ("caller_body", "library_exports")
PROMPT = """Return only a JSON object. caller_body replaces the indented body of exercise, preserving its declaration. library_exports replaces the entire library export section, preserving its world and sentinel. Both units must change. Use JSON newline escapes in strings. Statements in weave bodies use two spaces; nested statements use four. A choose branch revises a mutable binding; yield once at the outer weave level. Calls are prefix, e.g. call module.helper variable. Builtins are prefix too. Use the live variable n rather than substituting a constant public example."""

def messages(task):
    base=task.sources(task.old)
    expect=dict(task.cases)[6]
    return [{"role":"system","content":PROMPT},{"role":"user","content":
         task.instruction+"\nVisible test: exercise(6) = "+str(expect)+
         "\n\nCurrent caller:\n"+base[p.APP]+"\nCurrent library:\n"+base[p.LIB]}]

def request(msg, seed):
    return {"model":"local","seed":seed,"temperature":0,"max_tokens":CAP,"cache_prompt":False,
         "messages":msg,"response_format":{"type":"json_schema","json_schema":{"name":"source_sections",
         "strict":True,"schema":{"type":"object","properties":{k:{"type":"string"} for k in KEYS},
         "required":list(KEYS),"additionalProperties":False}}}}

def decode(task, raw):
    def unique(pairs):
        result=dict(pairs)
        if len(result)!=len(pairs):
            raise ValueError("duplicate object key")
        return result
    data=json.loads(raw,object_pairs_hook=unique)
    if not isinstance(data,dict) or set(data)!=set(KEYS):
        raise ValueError("unexpected fields")
    caller,lib=(data[k] for k in KEYS)
    if any(not isinstance(x,str) or not re.fullmatch(r"[ -~\n]{1,1536}",x) or x.endswith("\n") for x in (caller,lib)):
        raise ValueError("invalid source section")
    if not all(row.startswith("  ") and row==row.rstrip() for row in caller.splitlines()):
        raise ValueError("caller may contain only indented statements")
    if not lib.startswith("export weave ") or not all(
        not row or row.startswith(("  ","export weave ")) and row==row.rstrip() for row in lib.splitlines()
    ):
        raise ValueError("unsupported library declaration")
    got=task.sources((caller,lib))
    if any(got[k]==v for k,v in task.sources(task.old).items()):
        raise ValueError("both source units must change")
    return got

def one(task, arm, seed, args, folder):
    begin=time.monotonic()
    result={"task":task.slug,"arm":arm,"seed":seed,"turns":[],"outcome":"runtime_error"}
    msg=messages(task)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
    with tempfile.TemporaryDirectory() as temp, (folder/"runtime.log").open("xb") as log:
        root=Path(temp)
        try:
            proc=subprocess.Popen([str(args.server),"-m",str(args.model),"-ngl","0","-c","4096","-t","4",
                 "--host","127.0.0.1","--port",str(port),"--parallel","1"],cwd=args.server.parent,
                 stdout=log,stderr=log,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            try:
                for _ in range(120):
                    if proc.poll() is not None:
                        raise RuntimeError("local runtime exited before ready")
                    try:
                        if rt.call(port,"health").get("status")=="ok":
                            break
                    except OSError:
                        pass
                    time.sleep(.25)
                else:
                    raise TimeoutError("local runtime did not become ready")
                for turn in range(1,TURNS+1):
                    req=request(msg,seed+turn-1)
                    rt.put(folder/f"{turn}-request.json",req)
                    row={"turn":turn}
                    result["turns"].append(row)
                    t=time.monotonic()
                    response=rt.call(port,"v1/chat/completions",req,REQUEST_SECONDS)
                    rt.put(folder/f"{turn}-response.json",response)
                    row.update(seconds=round(time.monotonic()-t,3),tokens=response.get("usage"))
                    choice=response["choices"][0]
                    raw=choice["message"].get("content") or ""
                    row["finish_reason"]=choice.get("finish_reason")
                    try:
                        intent=decode(task,raw)
                    except ValueError:
                        state="format"
                    else:
                        rt.put(folder/f"{turn}-intent.json",intent)
                        visible=((6,dict(task.cases)[6]),)
                        state=p.grade(root/f"public-{turn}",args.aether,task,intent,visible)
                        row["public"]=state
                    if state=="pass":
                        writer=root/f"writer-{turn}"
                        try:
                            actual=(p.text_writer(writer,task.sources(task.old),intent) if arm=="text"
                                    else p.semantic_writer(writer,args.aether,task,intent))
                            if actual!=intent:
                                raise RuntimeError("writer byte mismatch")
                        except (RuntimeError, ValueError, AssertionError, KeyError, subprocess.TimeoutExpired) as exc:
                            row["writer_error"]=type(exc).__name__
                            result["outcome"]="writer_rejected"
                        else:
                            rt.put(folder/f"{turn}-candidate.json",actual)
                            # The model never sees the blind outcome.
                            result["outcome"]=p.grade(root/f"blind-{turn}",args.aether,task,actual,task.cases)
                        break
                    result["outcome"]="public_"+state
                    hints={"format":"Invalid replacement format. Use exactly the two requested source strings and change both units.",
                            "scope":"The replacement was out of scope. Keep the caller signature and both immutable surroundings.",
                            "build":"The Aether project did not compile. Recheck prefix forms, signatures and indentation.",
                            "behavior":"The stated public example did not pass. Recheck calls and returned behavior."}
                    msg=msg+[{"role":"assistant","content":raw},{"role":"user","content":hints[state]}]
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
        except (OSError,RuntimeError,KeyError,ValueError,IndexError,subprocess.TimeoutExpired) as exc:
            result["runner_error_type"]=type(exc).__name__
            result["outcome"]="runtime_error"
    result["elapsed_seconds"]=round(time.monotonic()-begin,3)
    rt.put(folder/"result.json",result)
    return result

def main(args):
    for key in ("aether","model","server"):
        setattr(args,key,getattr(args,key).resolve(strict=True))
    args.out=args.out.resolve()
    model=rt.digest(args.model)
    aether=rt.digest(args.aether)
    if model!="509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c" or aether!="349d415fadac053f14947013fd04d51ce069e3e0b68d69bdc864c1e00d700eba":
        raise ValueError("pinned model or Aether bytecode host mismatch")
    order=[(i,arm,seed) for i,seed,arms in ((0,719,("text","semantic")),(1,337,("semantic","text")),
               (2,581,("text","semantic"))) for arm in arms]
    args.out.mkdir()
    freeze={"classification":"public multi-family calibration; no held-out inference",
            "runner_sha256":rt.digest(Path(__file__)),"fixture_sha256":rt.digest(Path(p.__file__)),
            "runtime_support_sha256":rt.digest(RUNTIME_SUPPORT),"server_sha256":rt.digest(args.server),
            "model_sha256":model,"aether_sha256":aether,"max_generated_tokens_per_turn":CAP,
            "max_turns":TURNS,"request_timeout_seconds":REQUEST_SECONDS,"cold_start":True,
            "allocation":[{"task":p.TASKS[i].slug,"arm":arm,"seed":seed,
                           "request":request(messages(p.TASKS[i]),seed)} for i,arm,seed in order]}
    rt.put(args.out/"freeze.json",freeze)
    for task in p.TASKS:
        intent=decode(task,json.dumps(dict(zip(KEYS,task.target))))
        assert intent==task.sources(task.target)
        shown=messages(task)[1]["content"]
        assert all(block.strip()+"\n" not in shown for block in task.target)
    rows=[]
    for n,(i,arm,seed) in enumerate(order,1):
        folder=args.out/f"{n:02d}-{p.TASKS[i].slug}-{arm}"
        folder.mkdir()
        rows.append(one(p.TASKS[i],arm,seed,args,folder))
        print(json.dumps(rows[-1]),flush=True)
    rt.put(args.out/"results.json",rows)

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("aether","model","server","out"):
        parser.add_argument("--"+name,type=Path,required=True)
    main(parser.parse_args())
