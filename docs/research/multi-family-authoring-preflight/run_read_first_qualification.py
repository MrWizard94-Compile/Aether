"""Disjoint read-first interface qualification: no result before any source read."""
import json
from pathlib import Path

import run_source_navigation_qualification as base

TASKS = (
    ("buffer_access", ("arena-buffer", "release-raise", "resource-handle"),
     "arena-buffer", "choose at borrow values"),
    ("cancel_nursery", ("nursery-cancel", "seed-forward-call", "weaves"),
     "nursery-cancel", "spawn call later"),
)
SYSTEM = ("Read-only source browser. Use list to get numeric unit IDs and file line counts. "
          "Use read with one-based start and a count between 1 and 12. "
          "If a window ends before the target, continue at next_start. "
          "Only after observing source may you submit the numeric unit, line, and complete "
          "source text (leading indentation optional). Return one JSON action.")
POLICY = "both-source-reads-and-exact-submissions-or-no-qualification"


class Trial(base.Trial):
    def prompt(self):
        return [{"role":"system","content":SYSTEM}, super().prompt()[1]]

    def request(self, messages, turn):
        req = super().request(messages, turn)
        menu = req["response_format"]["json_schema"]
        menu["name"] = "read_first_action"
        if not self.seen:
            menu["schema"]["anyOf"] = [v for v in menu["schema"]["anyOf"]
                if v["properties"]["action"]["const"] != "submit"]
        return req

    def apply(self, raw):
        if not self.seen:
            try:
                action = base.local.t.intent.base.decode(raw)
            except (TypeError, ValueError, RecursionError):
                return {"status":"invalid_json"}
            if isinstance(action, dict) and action.get("action") == "submit":
                return {"status":"source_required",
                        "hint":"Use list or make a valid source read first."}
        return super().apply(raw)


def controls(repo):
    out = []
    for specification in TASKS:
        t = Trial(repo, specification)
        unit = next(n for n,row in t.rows.items() if row["path"] == t.target)
        decoy = next(n for n in t.rows if n != unit)
        line, text = t.answer
        raw = lambda action, **values: json.dumps({"action":action, **values})
        def actions():
            return [v["properties"]["action"]["const"] for v in
                    t.request(t.prompt(), 1)["response_format"]["json_schema"]["schema"]["anyOf"]]
        def require(condition, label):
            if not condition:
                raise ValueError(label)
        candidate = raw("submit", unit=unit, line=line, text=text)
        require(actions()==["list","read"],"submit leaked before reading")
        require(t.apply(candidate)["status"]=="source_required","early submit accepted")
        require(t.apply(raw("list"))["status"]=="ok" and "submit" not in actions(),
                "listing falsely unlocked submit")
        require(t.apply(raw("read",unit=unit,start=0,count=1))["status"]=="invalid_start"
                and "submit" not in actions(),"invalid read falsely unlocked submit")
        require(t.apply(raw("read",unit=decoy,start=1,count=1))["status"]=="ok" and
                "submit" in actions(),"decoy read must not be an answer oracle")
        require(t.apply(candidate)["status"]=="submitted" and t.score()=="ungrounded",
                "decoy read passed judge")
        fresh = Trial(repo,specification)
        result = fresh.apply(raw("read",unit=unit,start=line,count=1))
        require(result["lines"][0]["text"].strip()==text,"target reader diverged")
        require(fresh.apply(candidate)["status"]=="submitted" and fresh.score()=="pass",
                "valid end-to-end control failed")
        out.append({"slot":t.key,"snapshot":t.view.snapshot,"answer_line":line,
                    "checks":["grammar","early_submit","listing","invalid_read",
                              "decoy_read","decoy_fails_judge","grounded_submit"]})
    return out


def freeze(repo):
    trials = [Trial(repo, x) for x in TASKS]
    own = Path(__file__)
    p = base.local.pin
    intent = base.local.t.intent
    paths = (own, Path(base.__file__), Path(base.local.__file__),
             Path(p.__file__), Path(p.previous.__file__), Path(p.previous.previous.__file__),
             p.previous.previous.RUNTIME_SUPPORT, Path(intent.__file__),
             Path(intent.base.__file__), Path(base.local.t.__file__),
             Path(base.local.t.gate.__file__), Path(base.local.t.gate.core.__file__),
             own.with_name("shared_authoring_navigation.py"), own.with_name("run_typed_edit_pilot.py"))
    return {"classification":"read-first public interface qualification; not comparative",
            "policy":POLICY,"controls":controls(repo),"source_commit":base.ROOT,
            "script_hashes":{x.name:base.rt.digest(x) for x in paths},
            "model_sha256":base.local.GRANITE,"runtime_sha256":p.SERVER,
            "cold":True,"threads":4,"context":8192,"action_cap":base.CAP,
            "max_tokens":base.TOKENS,"timeout":base.LIMIT,"seed":base.SEED,
            "allocation":[{"slot":t.key,"source_sha256":{k:base.sha(v.encode()) for k,v in t.sources.items()},
                           "snapshot":t.view.snapshot,"first_request":t.request(t.prompt(),1)} for t in trials]}


def main(args):
    if args.controls:
        print(base.local.compact(controls(args.repo)))
        return
    for key, expected in (("model", base.local.GRANITE), ("server", base.local.pin.SERVER)):
        path = getattr(args,key).resolve(strict=True)
        if base.rt.digest(path) != expected:
            raise ValueError(f"wrong {key} digest")
        setattr(args,key,path)
    definition = freeze(args.repo)
    args.out.mkdir()
    base.rt.put(args.out/"freeze.json",definition)
    results = [base.episode(args,Trial(args.repo,spec)) for spec in TASKS]
    base.rt.put(args.out/"results.json",results)
    print(base.local.compact(results))


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--controls", action="store_true")
    for n in ("model", "server", "out"):
        parser.add_argument("--"+n,type=Path)
    args = parser.parse_args()
    if not args.controls and not (args.model and args.server and args.out):
        parser.error("live inference needs local model, server and output")
    main(args)
