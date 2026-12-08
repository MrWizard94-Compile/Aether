"""Offline byte and accounting audit of the December 8 local authorability archive."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import statistics

ARMS = ("plain", "semantic")
N = 8
MAX_FILE_BYTES = 1_000_000

def need(condition, reason):
    if not condition:
        raise ValueError(reason)

def load(root, name):
    rel = PurePosixPath(name)
    need(not rel.is_absolute() and bool(rel.parts) and ".." not in rel.parts
         and "\\" not in name and ":" not in name, "unsafe archive path")
    path = root.joinpath(*rel.parts)
    need(path.resolve().is_relative_to(root), "archive path leaves root")
    with path.open("rb") as stream:
        data = stream.read(MAX_FILE_BYTES + 1)
    need(len(data) <= MAX_FILE_BYTES, "archive file exceeds limit")
    return data

def decode(data):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            need(key not in result, "duplicate JSON field")
            result[key] = value
        return result
    return json.loads(data, object_pairs_hook=unique)

def audit(root):
    root = root.resolve(strict=True)
    manifest = decode(load(root, "artifact-manifest.json"))
    names = set()
    for entry in manifest:
        name = entry["path"]
        need(name not in names, "duplicate manifest path")
        names.add(name)
        data = load(root, name)
        need(len(data) == entry["bytes"] and hashlib.sha256(data).hexdigest() == entry["sha256"],
             f"artifact byte mismatch: {name}")
    need(len(names) == 88, "unexpected evidence file count")

    def evidence(name):
        need(name in names, f"missing evidence: {name}")
        return decode(load(root, name))

    plan = evidence("pilot-02/allocation.json")
    rows = evidence("pilot-02/result.json")
    controls = evidence("pilot-02/controls.json")
    need(len(plan) == N and len(rows) == 2*N and len(controls) == 3*N, "invalid trial count")
    task_ids = {x["task"] for x in plan}
    need(len(task_ids) == N and all(re.fullmatch(r"[a-z]+-[1-4]", x) for x in task_ids), "invalid task IDs")
    outcomes = Counter()
    ordered = [(task["task"], arm) for task in plan for arm in task["arms"]]
    need([(row["task"], row["arm"]) for row in rows] == ordered
         and set(ordered) == {(t,a) for t in task_ids for a in ARMS}, "allocation/ledger mismatch")
    for r in rows:
        key = f"pilot-02/{r['task']}-{r['arm']}"
        need(evidence(key+"-verdict.json") == r, "verdict differs from ledger")
        need(evidence(key+"-response.json")["usage"] == r["usage"], "usage differs from model response")
    for t in task_ids:
        pair = {r["arm"]:r["outcome"] == "pass" for r in rows if r["task"] == t}
        outcomes[("neither","semantic only","plain only","both")[2*pair["plain"]+pair["semantic"]]] += 1
    metrics = {}
    for arm in ARMS:
        group = [r for r in rows if r["arm"] == arm]
        metrics[arm] = {"pass":sum(r["outcome"] == "pass" for r in group), "n":len(group),
                        "tokens":sum(r["usage"]["total_tokens"] for r in group),
                        "token_rows":len(group), "median_elapsed_s":statistics.median(r["total_elapsed_s"] for r in group),
                        "outcomes":dict(Counter(r["outcome"] for r in group))}
    result = {"arms":metrics, "pairs":dict(outcomes), "control_count":len(controls)}
    need(result == decode(load(root, "summary.json")), "published summary differs from ledger")
    return result

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", type=Path)
    args = p.parse_args()
    try:
        print(json.dumps(audit(args.archive), sort_keys=True, indent=2))
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
        p.exit(1, f"Archive refused: {e}\n")

if __name__ == "__main__":
    main()
