"""Check, inventory and export the complete shared-reference qualification."""
import argparse
import json
from pathlib import Path
import re

import qualify_shared_reference as q


def read(path):
    return json.loads(path.read_bytes())


def checked(condition, label):
    if not condition:
        raise ValueError(label)


def validate(live):
    freeze = read(live/"freeze.json")
    summary = read(live/"results.json")
    ref = Path(q.__file__).with_name("authoring-language-reference.md").read_bytes()
    here = Path(__file__).resolve().parent
    source_files = (here/"qualify_shared_reference.py", here/"authoring-language-reference.md",
                    here/"verify_authoring_reference.py", Path(q.previous.__file__),
                    Path(q.previous.previous.__file__), q.previous.previous.RUNTIME_SUPPORT)
    expected = {p.name:q.rt.digest(p) for p in source_files}
    checked(freeze["sources"] == expected, "frozen source mismatch")
    checked((freeze["compiler_commit"],freeze["compiler_sha256"],freeze["model_sha256"],
             freeze["server_sha256"],freeze["max_tokens"],freeze["timeout_seconds"],
             freeze["cold_start"],freeze["pass_rule"]) ==
             (q.PRODUCT,q.EXE,q.MODEL,q.SERVER,q.LIMIT,q.TIMEOUT,True,
              "both one-shot tasks must pass every case; no retries"), "identity or budget differs")
    checked(len(summary) == len(freeze["allocation"]) == len(q.SCENE), "missing task outcome")
    members = {"freeze.json", "results.json"}
    for task, allocation, result in zip(q.SCENE, freeze["allocation"], summary):
        name = task["name"]
        root = live/name
        expected_request = q.request(task, ref.decode())
        checked(allocation == {"name":name,"request":expected_request,
                               "checks":[list(pair) for pair in task["cases"]]}, "allocation differs")
        checked(result == read(root/"result.json") and result["task"] == name, "result differs")
        members.update(name+"/"+file for file in ("result.json","runtime.log"))
        files = {x.name for x in root.iterdir() if x.is_file()}
        req, res, cand, eval = (file in files for file in
                                ("request.json","response.json","candidate.json","evaluation.json"))
        checked((not res or req) and (not cand or res) and (not eval or cand), "broken file chain")
        if req:
            checked(read(root/"request.json") == expected_request, "actual request differs")
            members.add(name+"/request.json")
        if res:
            response = read(root/"response.json")
            members.add(name+"/response.json")
            if "usage" in result:
                checked(result["usage"] == response.get("usage"), "usage mismatch")
        if cand:
            members.add(name+"/candidate.json")
            choice = response["choices"][0]
            checked(result["finish_reason"] == choice.get("finish_reason"), "finish reason differs")
            body = q.admit(choice["message"]["content"],task)
            checked(read(root/"candidate.json") == {"body":body}, "candidate differs")
        if eval:
            members.add(name+"/evaluation.json")
            records = read(root/"evaluation.json")
            observed = [r for r in records if "input" in r]
            per_case = []
            checked([(r["input"],r["expected"]) for r in observed] == list(task["cases"]),
                    "case coverage differs")
            cursor = 0
            for r in observed:
                build = records[cursor]
                checked(build["argv"] == ["compile","exercise.ae","--output","exercise.aeth"],
                        "wrong compiler invocation")
                cursor += 1
                if build["exit_status"] != 0:
                    checked(r["outcome"] == "compile" and "actual" not in r,"compile outcome differs")
                else:
                    run = records[cursor]
                    cursor += 1
                    checked(run["argv"] == ["run","exercise.aeth"],"wrong runtime invocation")
                    match = re.search(r" exited with (-?\d+)(?:\r?\n|$)",run["stdout"])
                    actual = int(match[1]) if match and not run["exit_status"] else None
                    checked(r["actual"] == actual and r["outcome"] ==
                            ("pass" if actual == r["expected"] else "behavior"),"behavior differs")
                checked(records[cursor] == r,"misordered case receipt")
                cursor += 1
                per_case.append(r["outcome"])
            checked(cursor == len(records), "unaccounted evaluation record")
            expected_outcome = "pass" if all(o == "pass" for o in per_case) else "not_verified"
            checked(result["outcome"] == expected_outcome, "aggregate outcome differs")
        else:
            checked(result["outcome"] in {"runtime_error","rejected_reply"}, "missing evaluation")
            if result["outcome"] == "rejected_reply":
                checked(res and not cand, "rejection evidence incomplete")
                try:
                    q.admit(response["choices"][0]["message"]["content"],task)
                except (ValueError, TypeError) as exc:
                    checked(str(exc) == result["reason"], "rejection reason differs")
                else:
                    raise ValueError("reply admitted on replay")
    files = sorted(p for p in live.rglob("*") if p.is_file())
    checked({f.relative_to(live).as_posix() for f in files} == members, "unaccounted files")
    return files, summary


def main(live, dest):
    files, summary = validate(live)
    output = []
    for path in files:
        raw = path.read_bytes()
        clean = raw
        for prefix in (str(live.parent), str(Path.home())):
            # Replace both log and JSON path spellings without editing content.
            clean = clean.replace(prefix.encode(), b"<WORKSTATION>")
            clean = clean.replace(json.dumps(prefix)[1:-1].encode(), b"<WORKSTATION>")
        checked(not re.search(rb"[A-Za-z]:\\\\+Users\\\\+|gh[pousr]_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{20,}|-----BEGIN .*PRIVATE KEY",
                              clean, re.I), "unreviewed private value in "+path.name)
        rel = path.relative_to(live)
        output.append((rel, clean, {"path":rel.as_posix(), "size_bytes":len(clean),
            "sha256":q.hashlib.sha256(clean).hexdigest(),
            "original_sha256":q.hashlib.sha256(raw).hexdigest(),"redacted":raw!=clean}))
    dest.mkdir()
    for rel, clean, receipt in output:
        target = dest/rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(clean)
    q.rt.put(dest/"artifact-manifest.json",[row for _,_,row in output])
    (dest/".gitattributes").write_bytes(b"*.json -text -whitespace\n*.log -text -whitespace\n")
    print(len(output), [(row["task"],row["outcome"]) for row in summary])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("live", type=Path)
    parser.add_argument("dest", type=Path)
    args = parser.parse_args()
    main(args.live.resolve(strict=True), args.dest.resolve())
