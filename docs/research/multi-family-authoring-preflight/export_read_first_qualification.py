"""Replay and archive the frozen read-first qualification without rerunning a model."""
import argparse
import json
from pathlib import Path
import re

import run_read_first_qualification as phased
r = phased.base


def read(path):
    return json.loads(path.read_bytes())


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def verify(live, repo):
    freeze, results = read(live / "freeze.json"), read(live / "results.json")
    files = {"freeze.json", "results.json"}
    check(freeze == phased.freeze(repo), "frozen read-first definition differs")
    check(len(results) == len(phased.TASKS) == len(freeze["allocation"]), "allocation count differs")
    for spec, slot, result in zip(phased.TASKS, freeze["allocation"], results):
        t = phased.Trial(repo, spec)
        msg = t.prompt()
        folder = live / t.key

        def remember(path):
            files.add(path.relative_to(live).as_posix())

        check(slot == {"slot":t.key, "snapshot":t.view.snapshot,
            "source_sha256":{k:r.sha(v.encode()) for k,v in t.sources.items()},
            "first_request":t.request(msg, 1)}, "frozen slot differs")
        check(result["slot"] == t.key and read(folder/"result.json") == result, "result differs")
        remember(folder/"result.json")
        if (folder/"runtime.log").exists():
            remember(folder/"runtime.log")
        else:
            check(result["outcome"] == "runtime_error" and not result["turns"], "unexpected missing log")
        turns = result["turns"]
        check(len(turns) <= r.CAP, "action cap exceeded")
        for n, row in enumerate(turns, 1):
            prefix = f"{n:02d}"
            req, reply, tool = (folder/f"{prefix}-{x}.json" for x in ("request","response","tool"))
            terminal_error = result["outcome"] == "runtime_error" and n == len(turns)
            check(t.submitted is None and row["step"] == n and read(req) == t.request(msg,n),
                  "request sequence differs")
            remember(req)
            if not reply.exists():
                check(terminal_error and not tool.exists(), "missing response without transport error")
                continue
            remember(reply)
            if not tool.exists():
                check(terminal_error, "missing tool receipt without runtime error")
                continue
            remember(tool)
            inference = read(reply)
            raw = inference["choices"][0]["message"].get("content") or ""
            feedback = read(tool)
            check(row["usage"] == inference.get("usage") and t.apply(raw) == feedback,
                  "tool or usage differs")
            msg += [{"role":"assistant","content":raw}, {"role":"user",
                     "content":"Tool response: " + r.local.compact(feedback) + "\nGive the next action."}]
        if result["outcome"] != "runtime_error":
            check((len(turns) == r.CAP or t.submitted is not None) and t.score() == result["outcome"],
                  "offline score differs")
    check(files == {p.relative_to(live).as_posix() for p in live.rglob("*") if p.is_file()},
          "unaccounted artifact")
    return sorted(files), results


def export(live, repo, dest):
    files, result = verify(live, repo)
    prepared = []
    for name in files:
        raw = (live/name).read_bytes()
        clean = raw
        for prefix in (str(live.parent), str(Path.home())):
            clean = clean.replace(prefix.encode(), b"<WORKSTATION>")
            clean = clean.replace(json.dumps(prefix)[1:-1].encode(), b"<WORKSTATION>")
        check(not re.search(rb"[A-Za-z]:\\+Users\\+|gh[pousr]_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{20,}|-----BEGIN .*PRIVATE KEY",
                            clean,re.I), "unexpected private value")
        prepared.append((name,clean,{"path":name,"size_bytes":len(clean),
            "sha256":r.sha(clean),"original_sha256":r.sha(raw),"redacted":clean!=raw}))
    dest.mkdir()
    for name,clean,_ in prepared:
        f = dest/name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(clean)
    r.rt.put(dest/"artifact-manifest.json",[row for _,_,row in prepared])
    (dest/".gitattributes").write_bytes(b"*.json -text -whitespace\n*.log -text -whitespace\n")
    print([(x["slot"],x["outcome"],len(x["turns"])) for x in result],len(files))


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    for key in ("live","repo","dest"):
        args.add_argument("--"+key,type=Path,required=True)
    v = args.parse_args()
    export(v.live.resolve(strict=True), v.repo.resolve(strict=True), v.dest.resolve())
