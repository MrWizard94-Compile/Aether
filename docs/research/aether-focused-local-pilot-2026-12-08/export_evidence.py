from collections import Counter
from pathlib import Path
import hashlib,json,re,statistics,sys
local,dest=map(Path,sys.argv[1:])
dest.mkdir(parents=True,exist_ok=False)
sha=lambda b:hashlib.sha256(b).hexdigest()
manifest=[]
def copy(src,name):
    raw=src.read_bytes()
    pfx=str(local.parent.resolve())
    data=raw.replace(pfx.encode(),b"<STUDY_ROOT>").replace(json.dumps(pfx)[1:-1].encode(),b"<STUDY_ROOT>")
    if src.suffix in (".json",".log") and re.search(rb"[A-Za-z]:\\+Users\\+|gh[pousr]_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{20,}|-----BEGIN .*PRIVATE KEY",data,re.I):
        raise ValueError("unreviewed private content: "+name)
    out=dest/name
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_bytes(data)
    manifest.append({"path":name,"size_bytes":len(data),"sha256":sha(data),
                     "original_sha256":sha(raw),"redacted":raw!=data})
copy(Path(__file__), "export_evidence.py")
for k in ("pilot_pair.py","derive_focused.py","pilot_focused.py"):
    copy(local/k,k)
for name in ("focused-01","focused-02","focused-03"):
    for p in sorted((local/name).iterdir()):
        assert p.is_file() and p.suffix in (".json",".log",".py")
        copy(p,f"{name}/{p.name}")
(dest/".gitattributes").write_bytes(b"*.json -text -whitespace\n*.log -text -whitespace\n")
def j(name):
    return json.loads((dest/"focused-03"/name).read_bytes())
plan=j("allocation.json");out=j("result.json");ctrl=j("controls.json")
assert len(plan)==6 and len(out)==18 and len(ctrl)==18
arms=("plain","semantic","focused")
assert len({tuple(x["arms"]) for x in plan})==6
assert [(r["task"],r["arm"]) for r in out]==[(t["task"],a) for t in plan for a in t["arms"]]
assert len({(r["task"],r["arm"]) for r in out})==18
stat={}
for arm in arms:
    group=[r for r in out if r["arm"]==arm]
    for row in group:
        k=f'{row["task"]}-{arm}'
        assert row==j(k+"-verdict.json")
        if row["usage"] is not None:
            assert row["usage"]==j(k+"-response.json")["usage"]
    present=[r["usage"] for r in group if r["usage"] is not None]
    stat[arm]={"pass":sum(r["outcome"]=="pass" for r in group),
               "outcomes":dict(Counter(r["outcome"] for r in group)),
               "prompt_tokens":sum(x["prompt_tokens"] for x in present),
               "total_tokens":sum(x["total_tokens"] for x in present),
               "episodes_with_usage":len(present),
               "median_elapsed_seconds":statistics.median(r["total_elapsed_s"] for r in group)}
pair_counts = {}
for left, right in (("focused","semantic"),("focused","plain"),("semantic","plain")):
    counts=Counter()
    for item in plan:
        same={r["arm"]:r["outcome"]=="pass" for r in out if r["task"]==item["task"]}
        counts[("neither","right only","left only","both")[2*same[left]+same[right]]]+=1
    pair_counts[f"{left} vs {right}"]=dict(counts)
summary={"arms":stat,"n_tasks":6,"attempts":18,"scripted_controls":18,"paired":pair_counts}
for name,data in (("summary.json",summary),("artifact-manifest.json",manifest)):
    (dest/name).write_bytes((json.dumps(data,sort_keys=True,indent=2)+"\n").encode())
lines=["# Focused semantic views: local follow-up, 2026-12-08","",
"**Exploratory workshop-sized comparison.** No API or external inference. The new tasks were not used in the earlier pilot; they are hand-authored variants from two families, not a representative external holdout.","",
"| Arm | Passed | All input tokens | All input + output tokens | Median cold total seconds |",
"| --- | ---: | ---: | ---: | ---: |"]
for arm,z in stat.items():
    lines.append(f"| {arm} | {z['pass']}/6 | {z['prompt_tokens']} | {z['total_tokens']} | {z['median_elapsed_seconds']:.3f} |")
lines+=["","| Task | First arm | Plain | JSON semantic | Compact semantic |","| --- | --- | --- | --- | --- |"]
ix={(r["task"],r["arm"]):r for r in out}
for t in plan:
    k=t["task"]
    verdicts=" | ".join(ix[k,a]["outcome"] for a in arms)
    lines.append(f"| {k} | {t['arms'][0]} | {verdicts} |")
lines+=["","The machine-readable summary also preserves paired disagreements for all three contrasts.","","## Protocol","",
"Every arm saw the same numbered Aether source and edit instruction. The plain arm selected a line; the two semantic arms selected from the same genuine Aether AST statement identifiers and used the same validated write. The compact arm rendered the condition operands and branch breadcrumbs in short lines rather than dumping JSON. All six possible arm orders occurred once, with the same per-task seed and 128-output-token budget across arms. The local CPU runner started a fresh loopback process per attempt with prompt cache off. The candidate judge compiled and ran each valid submission and checked the exact expected canonical edit. It did not receive the arm label. It is a checked programmatic judge, not a third-party audit.",
"",
"Before trial requests, the runner froze the configuration and allocation and checked 18 scripted intended/no-op/collateral controls. Focused-01 aborted in preflight: a fixture used the reserved weave name encode. It had no model calls. The archive retains its configuration, allocation and exact original generator and runner. Focused-02 renamed the fixture weaves and passed the authored controls but stopped at the first compact render on an unhandled weaves breadcrumb, before model calls. Both setup attempts retain their exact scripts and frozen inputs. Focused-03 fixed breadcrumb rendering before the first model request. Every live attempt, including failures, is retained separately in focused-03.",
"",
"## Reproduce or audit","",
"Use the pinned Aether CLI at 03838058594fd0847b7a2131878922c404bac2fa, Qwen2.5-Coder-3B-Instruct Q4_K_M (f74adce6aa16316c625447af059dbebe4983757c) and llama.cpp CPU b13075 with the prior pilot's exact binaries. The runner requires an empty output destination. Invoke it through Python with --repo, --aether, --server, --model and --out. The frozen config records their hashes. The archive replaces only workstation-specific paths in runtime/model metadata; it retains original and published digests. Neither timings nor success rates from these six tasks generalize to larger tasks, other models, or unrestricted agents. The compact representation is this harness's view, not a new product tool or a proof of a productivity gain.",""]
(dest/"README.md").write_bytes("\n".join(lines).encode())
print(json.dumps(summary))
