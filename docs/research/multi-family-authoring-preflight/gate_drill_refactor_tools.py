"""Gate Drill tool surface for a new paired local model calibration."""
import argparse
import difflib
import json
from pathlib import Path
import re
import tempfile

import gate_drill_refactor_preflight as gate
import intent_rename_tools as intent

CAP=9
COMMON={**intent.COMMON}
ROUTE={**intent.ROUTE}
BYTES=4000


class Session(intent.Session):
    def __init__(self,root,exe,repo,arm):
        if arm not in ROUTE:
            raise ValueError("unknown workflow")
        self.root,self.exe,self.arm=root,exe,arm
        self.source=root/"original"
        self.manifest,self.initial=gate.source(repo)
        gate.materialize(self.source,self.manifest,self.initial)
        gate.core.cli(self.source,exe,"project","lock",gate.MANIFEST,"--write")
        self.turn=0
        self.candidate=None
        self.finished=False

    def handle(self,raw):
        if self.finished or self.turn>=CAP:
            raise ValueError("session closed")
        self.turn+=1
        try:
            action=intent.base.decode(raw)
            name=action.pop("action")
            menu={**COMMON,**ROUTE[self.arm]}
            if name not in menu or set(action)!=set(menu[name]):
                return {"status":"wrong_action_or_fields"}
            answer=self.dispatch(name,action)
            if len(json.dumps(answer,separators=(",",":")).encode())>BYTES:
                return {"status":"response_limit","hint":"Read numbered lines for a smaller view."}
            return answer
        except (TypeError,KeyError,ValueError,RecursionError):
            return {"status":"invalid_action","hint":"List source units and use an exact path or identifier."}

    def dispatch(self,name,a):
        if name=="search":
            name=intent.symbol(a["symbol"])
            hits=self.hits(name)
            if not hits:
                return {"status":"no_matches","hint":"Search the exact old identifier as quoted in the task."}
            return {"status":"ok","matches":[{"match":n,**row[3]} for n,row in hits.items()][:22],
                    "truncated":len(hits)>22}
        if name=="public_check":
            if self.candidate is None:
                return {"status":"no_candidate"}
            dest=self.root/f"smoke-{self.turn}"
            gate.materialize(dest,self.manifest,self.candidate)
            try:
                gate.core.cli(dest,self.exe,"project","build",gate.MANIFEST,"--output","smoke.aeth")
                out,_=gate.core.cli(dest,self.exe,"run","smoke.aeth")
            except ValueError:
                return {"status":"build_or_run_failed"}
            return {"status":"pass" if re.search(r" exited with 0(?:\n|$)",out) else "behavior"}
        if name=="replace":
            return self.replace(a["matches"])
        if name=="rename":
            return self.rename(a["unit"],a["before"],a["after"])
        return super().dispatch(name,a)

    def replace(self,selected):
        hits=self.hits(gate.OLD)
        if not isinstance(selected,list) or not 1<=len(selected)<=len(hits):
            return {"status":"invalid_match_selection"}
        if any(type(n) is not int or n not in hits for n in selected) or len(set(selected))!=len(selected):
            return {"status":"invalid_match_selection"}
        edited=dict(self.initial)
        for unit,left,right,_ in sorted((hits[n] for n in selected),reverse=True):
            edited[unit]=edited[unit][:left]+gate.NEW+edited[unit][right:]
        folder=self.root/f"text-{self.turn}"
        gate.materialize(folder,self.manifest,self.initial)
        diff="".join(line for k in sorted(edited) for line in difflib.unified_diff(
            self.initial[k].splitlines(keepends=True),edited[k].splitlines(keepends=True),"a/"+k,"b/"+k))
        gate.core.write(folder/"replace.diff",diff)
        try:
            gate.core.cli(folder,"git","-c","core.autocrlf=false","apply","--check","replace.diff")
            gate.core.cli(folder,"git","-c","core.autocrlf=false","apply","replace.diff")
            gate.core.cli(folder,self.exe,"project","build",gate.MANIFEST,"--output","checked.aeth")
        except ValueError:
            return {"status":"candidate_refused"}
        actual={k:(folder/k).read_bytes().decode() for k in edited}
        gate.core.checked(actual==edited,"Git result diverged")
        return self.save(actual)

    def rename(self,unit,before,after):
        if not isinstance(unit,str) or unit not in self.initial or (before,after)!=(gate.OLD,gate.NEW):
            return {"status":"invalid_rename_intent","hint":"Use an exact unit from list and the two task identifiers."}
        args=(gate.MANIFEST,unit,before,after)
        try:
            plan=json.loads(gate.core.cli(self.source,self.exe,"project","rename-plan",*args)[0])
            name=f"candidate-{self.turn}.json"
            gate.core.cli(self.source,self.exe,"project","rename-candidate",*args,
                          "--expect-plan-sha256",plan["plan_sha256"],"--output-new",name)
            bundle=json.loads((self.source/name).read_bytes())
        except (ValueError,KeyError):
            return {"status":"candidate_refused"}
        actual={row["unit"]:row["source"] for row in bundle["files"]}
        gate.core.checked(set(actual)==set(self.initial),"native writer returned a different unit graph")
        gate.core.checked(all((self.source/k).read_bytes().decode()==v for k,v in self.initial.items()),
                          "native writer changed the source snapshot")
        return self.save(actual)


def score(session):
    if not session.finished and session.turn<CAP:
        raise ValueError("judge requires terminal session")
    if session.candidate is None:
        return "no_candidate"
    if session.candidate!=gate.expected(session.initial):
        return "scope"
    target=session.root/"judge"
    gate.materialize(target,session.manifest,session.candidate)
    try:
        gate.run_game(target,session.exe,"verified.aeth")
    except ValueError:
        return "behavior"
    return "pass"


def preflight(exe,repo):
    with tempfile.TemporaryDirectory() as tmp:
        report={}
        for arm in ROUTE:
            s=Session(Path(tmp)/arm,exe,repo,arm)
            def action(name,**kw):
                return s.handle(json.dumps({"action":name,**kw},separators=(",",":")))
            gate.core.checked(action("search",symbol="replay_events")["status"]=="no_matches",
                              "common no-hit response failed")
            rows=action("search",symbol=gate.OLD)
            gate.core.checked(rows["status"]=="ok" and not rows["truncated"],"search not usable")
            hits=rows["matches"]
            safe=[h["match"] for h in hits if "call drill.replay " in h["text"] or
                  "export weave replay " in h["text"]]
            gate.core.checked(2<len(safe)<len(hits),"missing scope-decoy control")
            mark=action("list")
            gate.core.checked(gate.DECL in mark["units"],"missing declaration unit")
            if arm=="semantic":
                pick=action("rename",unit=gate.DECL,before=gate.OLD,after=gate.NEW)
            else:
                too_broad=action("replace",matches=[h["match"] for h in hits])
                gate.core.checked(too_broad["status"]=="candidate_saved" and
                                  action("public_check")["status"]=="pass" and
                                  s.candidate!=gate.expected(s.initial),"overbroad control must pass smoke, fail scope")
                pick=action("replace",matches=safe)
            gate.core.checked(pick["status"]=="candidate_saved","correct writer refused")
            gate.core.checked(action("finish")["status"]=="finished" and score(s)=="pass","offline check failed")
            report[arm]={"outcome":"pass","action_count":s.turn,"selected_occurrences":len(safe),
                         "candidate_sha256":gate.core.sha(json.dumps(s.candidate,sort_keys=True).encode())}
        gate.core.checked(report["ordinary"]["candidate_sha256"]==report["semantic"]["candidate_sha256"],
                          "candidate mismatch")
        return report


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    for key in ("aether","repo","out"):
        cli.add_argument("--"+key,type=Path,required=True)
    args=cli.parse_args()
    result=preflight(args.aether.resolve(strict=True),args.repo.resolve(strict=True))
    with args.out.open("x",encoding="utf-8",newline="\n") as f:
        f.write(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print(result)
