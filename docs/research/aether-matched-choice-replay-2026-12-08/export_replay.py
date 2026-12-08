"""Verify and archive the matched-choice exploratory replay."""
from collections import Counter
import hashlib
import json
import re
import statistics
import sys
from pathlib import Path

local, out = map(Path, sys.argv[1:])
raw = local / "choice-replay-01"
def read(name):
    return json.loads((raw / name).read_bytes())
def sha(contents):
    return hashlib.sha256(contents).hexdigest()
def dump(name, obj):
    (out / name).write_bytes((json.dumps(obj, indent=2, sort_keys=True) + "\n").encode())

plan, rows, controls, preflight = (read(p + ".json") for p in
    ("allocation", "result", "controls", "preflight"))
assert sha((raw / "allocation.json").read_bytes()) == "395a9f9b2e9533f86fcea238ffa941877cfafd7677bd4780d4e7f9289dc22700"
assert sha((raw / "config.json").read_bytes()) == "d6e3e84fed910ecc4f7115ecc57726c21e789e4a133eb373fe14d50758ae1b77"
arms = ("line-choice", "focused")
order = [(task["task"], arm) for task in plan for arm in task["arms"]]
assert len(plan) == 6 and len({r["task"] for r in plan}) == 6
assert Counter(tuple(t["arms"]) for t in plan) == {arms: 3, arms[::-1]: 3}
assert len(rows) == len(preflight) == 12 and len(controls) == 18
assert order == [(r["task"],r["arm"]) for r in rows]
assert len(set(order)) == 12
for r in rows:
    key = f"{r['task']}-{r['arm']}"
    assert read(key+"-verdict.json") == r
    for unit in ("request", "choices"):
        assert preflight[key][unit+"_sha256"] == sha((raw / f"{key}-{unit}.json").read_bytes())
    require = read(key+"-request.json")["response_format"]["json_schema"]["schema"]
    assert require["properties"]["target"]["enum"] == ["1","2","3"]
    assert sorted(read(key+"-choices.json")) == ["1","2","3"]
    if r["usage"] is not None:
        assert r["usage"] == read(key+"-response.json")["usage"]
for item in controls:
    assert (item["outcome"]=="pass") == (item["case"]=="intended")

summary = {}
for arm in arms:
    group = [r for r in rows if r["arm"]==arm]
    usage = [r["usage"] for r in group if r["usage"] is not None]
    summary[arm] = {"pass":sum(r["outcome"]=="pass" for r in group),
        "stop_reasons":dict(Counter(r["outcome"] for r in group)),
        "episodes_with_usage":len(usage), "prompt_tokens":sum(r["prompt_tokens"] for r in usage),
        "total_tokens":sum(r["total_tokens"] for r in usage),
        "median_elapsed_s":statistics.median(r["total_elapsed_s"] for r in group)}
ix = {(r["task"], r["arm"]):r["outcome"] for r in rows}
paired = Counter()
for t in plan:
    pair=tuple(ix[t["task"], arm]=="pass" for arm in arms)
    paired[{(False,False):"neither",(True,False):"line-only",
            (False,True):"focused-only",(True,True):"both"}[pair]] += 1
allowed = [("config.json",""),("allocation.json",""),("controls.json",""),("preflight.json",""),("result.json","")]
expected = {name for name, _ in allowed}
required = set(expected)
for task, arm in order:
    key = f"{task}-{arm}"
    required.update(key+suffix for suffix in ("-request.json", "-choices.json", "-verdict.json", "-runtime.log"))
    expected.add(key+"-response.json")
present = {p.name for p in raw.iterdir() if p.is_file()}
assert required <= present <= required|expected and len(present)==len(list(raw.iterdir()))
out.mkdir(parents=True, exist_ok=False)
manifest = []
def copy(src, dest):
    contained = src.read_bytes()
    path = str(local.parent.resolve())
    public = contained.replace(path.encode(),b"<STUDY_ROOT>").replace(json.dumps(path)[1:-1].encode(),b"<STUDY_ROOT>")
    if src.suffix in (".json",".log") and re.search(rb"[A-Za-z]:\\+Users\\+|gh[pousr]_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{20,}|-----BEGIN .*PRIVATE KEY",public,re.I):
        raise ValueError(f"unreviewed private content in {dest}")
    (out/dest).parent.mkdir(parents=True,exist_ok=True)
    (out/dest).write_bytes(public)
    manifest.append({"path":dest,"size_bytes":len(public),"sha256":sha(public),
                     "original_sha256":sha(contained),"redacted":contained!=public})
for name in sorted(present):
    copy(raw/name,"choice-replay-01/"+name)
copy(local/"pilot_choice_replay.py","pilot_choice_replay.py")
copy(Path(__file__),"export_replay.py")
copy(local/"export_replay_attempt_01.py","export_replay_attempt_01.py")
dump("artifact-manifest.json",manifest)
dump("summary.json",{"arms":summary,"paired":dict(paired),"tasks":6,"attempts":12,"controls":18})
lines = ["# Matched-choice calibration replay", "",
    "Exploratory local-only replay of the six earlier focused pilot tasks. Do not pool it with that pilot or use it as a held-out result.",
    "", "| Condition | Passed | Input + output tokens | Median cold elapsed seconds |",
    "| --- | ---: | ---: | ---: |"]
for arm in arms:
    d=summary[arm]
    lines.append(f"| {arm} | {d['pass']}/6 | {d['total_tokens']} | {d['median_elapsed_s']:.3f} |")
lines += ["", "| Task | Line choice | Focused |","| --- | --- | --- |"]
for t in plan:
    k=t["task"]
    lines.append(f"| {k} | {ix[k,'line-choice']} | {ix[k,'focused']} |")
lines += ["", "Both conditions received identical numbered source, the same three enum-constrained selection keys, and the same budgets. The line arm listed candidate line numbers; the focused arm added real AST condition breadcrumbs and used the validated structural writer. Both arm orders occurred three times. The pinned Aether CLI was built from 03838058594fd0847b7a2131878922c404bac2fa, using the original Qwen2.5-Coder-3B-Instruct Q4_K_M and llama.cpp b13075 CPU runtime. The runner froze configuration and allocation, passed 18 authored controls, and rendered and hashed every request/choice mapping before model calls.",
     "", "Run pilot_choice_replay.py with --repo, --aether, --server, --model, and --out using the exact fingerprints in config.json; the output directory must not exist. The manifest covers each original and published artifact. Only workstation paths are redacted. The first archival export halted because its privacy pattern matched the pattern literal in its own source. That exporter is retained; the corrected exporter scans data and logs, and the Python sources were separately inspected. No model call was rerun. This is a one-assignment replay, not the stronger multi-file baseline in the prospective claim protocol. Any change from the earlier pilot cannot be attributed solely to the enum because prompts changed as well.", ""]
(out/"README.md").write_bytes("\n".join(lines).encode())
(out/".gitattributes").write_bytes(b"*.json -text -whitespace\n*.log -text -whitespace\n")
print(json.dumps({"summary":summary,"paired":dict(paired),"manifest_files":len(manifest)}))
