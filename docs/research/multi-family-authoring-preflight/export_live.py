"""Validate and archive every recorded file from the public multi-family run."""
import hashlib
import json
from pathlib import Path
import re
import statistics
import sys

def sha(b):
    return hashlib.sha256(b).hexdigest()

def read(path):
    return json.loads(path.read_bytes())

def main(setup, live, dest):
    freeze=read(live/"freeze.json")
    schedule=freeze["allocation"]
    results=read(live/"results.json")
    assert len(schedule)==len(results)==6
    assert [(x["task"], x["arm"], x["seed"]) for x in schedule]==[
        (x["task"],x["arm"],x["seed"]) for x in results]
    for i,(a,r) in enumerate(zip(schedule,results),1):
        folder=live/f'{i:02d}-{r["task"]}-{r["arm"]}'
        assert r==read(folder/"result.json") and (folder/"runtime.log").is_file()
        assert 0<len(r["turns"])<=freeze["max_turns"]
        assert a["request"]==read(folder/"1-request.json")
        for row in r["turns"]:
            turn=row["turn"]
            req=read(folder/f"{turn}-request.json")
            resp=read(folder/f"{turn}-response.json")
            assert req["max_tokens"]==freeze["max_generated_tokens_per_turn"]
            assert req["seed"]==r["seed"]+turn-1
            assert row["tokens"]==resp["usage"]
    for i in (0,2,4):
        assert schedule[i]["request"]==schedule[i+1]["request"]
    assert [p.name for p in setup.iterdir()]==["freeze.json"]
    assert freeze["runner_sha256"]==sha((dest.parent/"run_local.py").read_bytes())
    assert read(setup/"freeze.json")["runner_sha256"]==sha((dest.parent/"run_local_setup_01.py").read_bytes())
    assert freeze["fixture_sha256"]==sha((dest.parent/"preflight.py").read_bytes())
    dest.mkdir()
    rows=[]
    for label,root in (("setup-01",setup),("live-03",live)):
        for p in sorted(root.rglob("*")):
            if p.is_dir():
                continue
            assert p.is_file() and p.suffix in (".json",".log")
            raw=out=p.read_bytes()
            for prefix in (str(root.parent),str(Path.home())):
                out=out.replace(prefix.encode(),b"<WORKSTATION>")
                out=out.replace(json.dumps(prefix)[1:-1].encode(),b"<WORKSTATION>")
            if re.search(rb"[A-Za-z]:\\+Users\\+|gh[pousr]_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{20,}|-----BEGIN .*PRIVATE KEY",out,re.I):
                raise ValueError("unreviewed sensitive value in "+p.name)
            path=Path(label)/p.relative_to(root)
            target=dest/path
            target.parent.mkdir(exist_ok=True,parents=True)
            target.write_bytes(out)
            rows.append({"path":path.as_posix(),"size_bytes":len(out),"sha256":sha(out),
                         "original_sha256":sha(raw),"redacted":out!=raw})
    disposition={"setup_01":{"status":"no calls; candidate substring preflight AssertionError",
                     "allocations":[{k:a[k] for k in ("task","arm","seed")}|{"status":"not_started"}
                                    for a in read(setup/"freeze.json")["allocation"]]},
                 "setup_02":{"status":"no calls; parser SyntaxError on feedback-guard line, no allocation emitted",
                             "source":"../run_local_setup_02.py.txt",
                             "source_sha256":sha((dest.parent/"run_local_setup_02.py.txt").read_bytes())},
                 "live_03":{"status":"complete","assignments":len(schedule),"replies":sum(len(r["turns"]) for r in results)}}
    (dest/"dispositions.json").write_bytes((json.dumps(disposition,indent=2,sort_keys=True)+"\n").encode())
    (dest/"artifact-manifest.json").write_bytes((json.dumps(rows,indent=2,sort_keys=True)+"\n").encode())
    (dest/".gitattributes").write_bytes(b"*.json -text -whitespace\n*.log -text -whitespace\n")
    print(len(rows),disposition["live_03"],statistics.median(r["elapsed_seconds"] for r in results))

if __name__=="__main__":
    main(*(Path(x).resolve() for x in sys.argv[1:]))
