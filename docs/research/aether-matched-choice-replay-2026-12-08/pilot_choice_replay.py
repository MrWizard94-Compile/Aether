"""Replay the six exploratory tasks with matched visible target lists and an enforced choice in both arms."""
import argparse
import hashlib
import itertools
import importlib.util
import json
import os
from pathlib import Path
import random
import re
import socket
import subprocess
import sys
import tempfile
import time
from urllib.error import URLError
from urllib.request import build_opener, ProxyHandler, Request

def file_sha(path):
    with path.open("rb") as f:
        dig = hashlib.sha256()
        for block in iter(lambda: f.read(8 << 20), b""):
            dig.update(block)
    return dig.hexdigest()

def dump(path, content):
    with path.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(content, f, sort_keys=True, indent=2)
        f.write("\n")

def corpus():
    for i, amount in enumerate((6, 8, 7)):
        x, y = i+2, i+12
        src = f"""world focused_nested_{i}

weave adjust [mode: Whole, level: Whole] -> Whole:
  bind mutable value <- 1
  choose same mode {x}:
    choose same level {y}:
      revise value <- 1
    otherwise:
      revise value <- 1
  otherwise:
    revise value <- 1
  yield value

weave main [] -> Whole:
  bind a <- call adjust {x} {y}
  bind b <- call adjust {x} 0
  bind c <- call adjust 0 0
  bind p <- product a 16
  bind q <- product b 4
  bind score <- sum p q
  yield sum score c
"""
        idx=(6,8,10)[i]
        condition=(f"only when mode equals {x} and level equals {y}",
                   f"only when mode equals {x} and level does not equal {y}",
                   f"only when mode does not equal {x}")[i]
        yield (f"nested-{i+1}","nested-branch",src,
               f"In adjust change the assignment to value {condition} from 1 to {amount}. Leave all else unchanged.",
               idx,amount,21+(amount-1)*(16,4,1)[i])
    for i, amount in enumerate((9, 5, 8)):
        target=("pack_input","unpack_input","finish_input")[i]
        src = f"""world focused_route_{i}

weave pack_input [] -> Whole:
  bind mutable value <- 0
  revise value <- 1
  yield value

weave unpack_input [] -> Whole:
  bind mutable value <- 0
  revise value <- 1
  yield value

weave finish_input [] -> Whole:
  bind mutable value <- 0
  revise value <- 1
  yield value

weave main [] -> Whole:
  bind written <- call pack_input
  bind read <- call unpack_input
  bind done <- call finish_input
  bind a <- product written 16
  bind b <- product read 4
  bind partial <- sum a b
  yield sum partial done
"""
        yield (f"route-{i+1}","multi-weave",src,
               f"Change the assignment to value in {target} from 1 to {amount}. Do not touch the other weaves.",
               (4,9,14)[i],amount,21+(amount-1)*(16,4,1)[i])

def load_bench(repo):
    spec = importlib.util.spec_from_file_location("bench", repo / "tools/authoring-bench/run.py")
    bench = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bench)
    return bench

def editable(doc):
    def walk(x, ancestors=()):
        if isinstance(x, list):
            for item in x:
                yield from walk(item, ancestors)
        if isinstance(x, dict):
            if x.get("kind") in ("Choose", "While"):
                ancestors += ({"kind": x["kind"], "test": x.get("condition")},)
            if x.get("kind") == "Revise" and x.get("name") == "value":
                yield {"id": x["id"], "line": x["span"]["line"], "binding": x["name"], "inside": ancestors}
            for key in ("weaves", "body", "whenBright", "whenDim"):
                if key in x:
                    yield from walk(x[key], ancestors + ({"edge": key},))
    return list(walk(doc["program"]))

def patch(src, index, number):
    rows = src.splitlines(keepends=True)
    if not 0 <= index < len(rows) or not re.fullmatch(r" +revise value <- [0-9]+\n", rows[index]):
        raise ValueError("not an integer assignment to value")
    rows[index] = re.sub(r"[0-9]+\n$", f"{number}\n", rows[index])
    return "".join(rows)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("repo", "aether", "server", "model", "out"):
        p.add_argument("--" + key, type=Path, required=True)
    a = p.parse_args()
    a.repo, a.aether, a.server, a.model, a.out = (z.resolve() for z in (a.repo,a.aether,a.server,a.model,a.out))
    bench = load_bench(a.repo)
    model_hash = file_sha(a.model)
    if model_hash != "724fb256bec1ff062b2f65e4569e871ad2e95ab2a3989723d1769c54294730b7":
        raise SystemExit("wrong model digest")
    a.out.mkdir(exist_ok=False)
    tasks = list(corpus())
    rng = random.Random(291101)
    rng.shuffle(tasks)
    plan = []
    # One of the six possible arm orders per task; each arm appears twice in each position.
    orders = list(itertools.permutations(("line-choice","focused"))) * 3
    rng.shuffle(orders)
    for i,(key,family,src,instruction,site,amount,expected) in enumerate(tasks):
        arm_order = orders[i]
        plan.append(dict(task=key,family=family,source=src,instruction=instruction,
                         expected_value=expected,expected_source=patch(src,site,amount),
                         arms=arm_order,seed=54321+i))
    config = dict(classification="exploratory matched target affordance replay on previously used tasks, not confirmatory",
                  model_sha256=model_hash,server_sha256=file_sha(a.server),aether_sha256=file_sha(a.aether),
                  judge_sha256=file_sha(a.repo/"tools/authoring-bench/run.py"),runner_sha256=file_sha(Path(__file__)),
                  allocation_seed=291101, context=4096, max_generated_tokens=128, temperature=0,
                  cpu_threads=4, max_edits=1, response_timeout_seconds=120)
    dump(a.out/"config.json",config)
    dump(a.out/"allocation.json",plan)
    print(f"FROZEN {file_sha(a.out/'config.json')} {file_sha(a.out/'allocation.json')}",flush=True)
    common_system = ('Return exactly one JSON object with keys "target" (string) and "value" (integer). '
                     'Select one integer assignment to value. Return no Markdown.')
    schema = {"type":"json_schema","json_schema":{"name":"edit","strict":True,"schema":{
              "type":"object","properties":{"target":{"type":"string"},"value":{"type":"integer"}},
              "required":["target","value"],"additionalProperties":False}}}
    opener = build_opener(ProxyHandler({}))
    def request(port, suffix, body=None, timeout=2):
        data = json.dumps(body).encode() if body is not None else None
        req = Request(f"http://127.0.0.1:{port}/{suffix}", data=data,
                      headers={"Content-Type":"application/json"})
        with opener.open(req,timeout=timeout) as res:
            return json.load(res)
    def invoke(body, key):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            port=sock.getsockname()[1]
        logfile=a.out/f"{key}-runtime.log"
        with logfile.open("xb") as log:
            proc=subprocess.Popen([str(a.server),"-m",str(a.model),"-ngl","0","-c","4096","-t","4",
                  "--host","127.0.0.1","--port",str(port),"--parallel","1"],cwd=a.server.parent,
                  stdout=log,stderr=log,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            start=time.monotonic()
            try:
                for _ in range(200):
                    if proc.poll() is not None:
                        raise RuntimeError("local runner exited early")
                    try:
                        if request(port,"health").get("status") == "ok":
                            break
                    except (URLError,OSError):
                        pass
                    time.sleep(.3)
                else:
                    raise TimeoutError("local runner not ready")
                ready=time.monotonic()
                result=request(port,"v1/chat/completions",body,120)
                return result, {"startup_s":round(ready-start,3),"inference_s":round(time.monotonic()-ready,3)}
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()

    def score(wd, expected, value):
        # Serve the judge only candidate, expected source and behavior, not arm or model output.
        return bench.judge(a.aether,wd,expected,value)

    # Validate every generated target list and rendered prompt before inference.
    frozen_requests={}
    # Pre-observation authored controls: checks must pass or no model requests start.
    controls=[]
    for t in plan:
        src=t["source"]
        with tempfile.TemporaryDirectory() as td:
            wd=Path(td)
            bench.write_source(wd,"input.ae",src)
            canonical=bench.structure(a.aether,wd,"input.ae")["canonicalSource"]
            if canonical != src:
                raise RuntimeError(f"source not canonical: {t['task']}")
            edited=t["expected_source"]
            for name,candidate in (("intended",edited),("no-op",src),("collateral",edited.replace("world ","world changed_",1))):
                bench.write_source(wd,"candidate.ae",candidate)
                verdict=score(wd,edited,t["expected_value"])
                if (verdict["outcome"]=="pass")!=(name=="intended"):
                    raise RuntimeError(f"judge rejected calibration {t['task']} {name}: {verdict}")
                controls.append({"task":t["task"],"case":name,**verdict})
                (wd/"candidate.aeth").unlink(missing_ok=True)
    dump(a.out/"controls.json",controls)
    print(f"JUDGE controls {len(controls)}",flush=True)
    def render(t, arm, wd):
        src=t["source"]
        bench.write_source(wd,"input.ae",src)
        doc=bench.structure(a.aether,wd,"input.ae") if arm=="focused" else None
        if doc:
            views=editable(doc)
            def show(e):
                if "edge" in e:
                    return {"whenDim":"else","whenBright":"then"}[e["edge"]]
                c=e["test"] or {}
                l,r=c.get("left",{}),c.get("right",{})
                return f"{e['kind']} {l.get('name',l.get('value','?'))} {c.get('operation','?')} {r.get('name',r.get('value','?'))}"
            labels=[f"line {v['line']}: "+" > ".join(show(e) for e in v["inside"] if e.get("edge") not in ("body","weaves")) for v in views]
            targets=[v["id"] for v in views]
        else:
            targets=[str(i) for i,line in enumerate(src.splitlines(),1) if re.fullmatch(r" +revise value <- [0-9]+",line)]
            labels=[f"line {i}" for i in targets]
        assert len(labels)==len(set(targets))==3
        choices={str(i): target for i,target in enumerate(targets,1)}
        listing="\n".join(f"{i}: {line}" for i,line in enumerate(src.splitlines(),1))
        menu="\n".join(f"{i}: {label}" for i,label in enumerate(labels,1))
        prompt=t["instruction"]+"\n\nNumbered source:\n"+listing+"\n\nAllowed target choices (return choice number, not line number):\n"+menu
        format_spec=json.loads(json.dumps(schema))
        format_spec["json_schema"]["schema"]["properties"]["target"]["enum"]=list(choices)
        return {"model":"local","temperature":0,"seed":t["seed"],"max_tokens":128,"response_format":format_spec,"cache_prompt":False,"messages":[{"role":"system","content":common_system},{"role":"user","content":prompt}]}, choices, doc

    for t in plan:
        for arm in t["arms"]:
            key=f"{t['task']}-{arm}"
            with tempfile.TemporaryDirectory() as td:
                body,choices,doc=render(t,arm,Path(td))
                frozen_requests[key]=body, choices
                dump(a.out/f"{key}-request.json",body)
                dump(a.out/f"{key}-choices.json",choices)
    dump(a.out/"preflight.json", {key:{"request_sha256":file_sha(a.out/f"{key}-request.json"),"choices_sha256":file_sha(a.out/f"{key}-choices.json")} for key in sorted(frozen_requests)})
    entries=[]
    for t in plan:
        for arm in t["arms"]:
            start=time.monotonic()
            key=f"{t['task']}-{arm}"
            with tempfile.TemporaryDirectory() as td:
                wd=Path(td)
                src=t["source"]
                body,choices,doc=render(t,arm,wd)
                assert (body,choices)==frozen_requests[key]
                row={"task":t["task"],"family":t["family"],"arm":arm,"usage":None}
                try:
                    response,timing=invoke(body,key)
                    dump(a.out/f"{key}-response.json",response)
                    row.update(timing,usage=response.get("usage"))
                except (OSError,ValueError,RuntimeError) as e:
                    row.update(outcome="runner_error",error=type(e).__name__)
                else:
                    try:
                        action=json.loads(response["choices"][0]["message"]["content"])
                        target,n=action["target"],action["value"]
                        if set(action)!={"target","value"} or type(target) is not str or type(n) is not int or not 0<=n<=99:
                            raise ValueError("invalid action fields")
                        if target not in choices:
                            raise ValueError("not one of the frozen choices")
                        target=choices[target]
                        if arm=="line-choice":
                            bench.write_source(wd,"candidate.ae",patch(src,int(target)-1,n))
                        else:
                            packet={"protocol":"aether.edit/v8","schema":doc["schema"],"baseSource":doc["canonicalSource"],
                                    "operations":[{"op":"replaceStatement","path":target,"statement":{
                                    "kind":"Revise","name":"value","value":{"kind":"Atom","atom":{"kind":"Whole","value":n}}}}]}
                            bench.apply_packet(a.aether,wd,packet)
                    except (ValueError,TypeError,KeyError,IndexError,RuntimeError) as e:
                        row.update(outcome="invalid_action",error=type(e).__name__)
                    else:
                        row.update(score(wd,t["expected_source"],t["expected_value"]))
                assert (wd/"input.ae").read_bytes()==src.encode()
                row["total_elapsed_s"]=round(time.monotonic()-start,3)
                dump(a.out/f"{key}-verdict.json",row)
                entries.append(row)
                print(json.dumps(row),flush=True)
    dump(a.out/"result.json",entries)

if __name__ == "__main__":
    main()
