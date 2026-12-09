"""Matched model-facing tools for a public application refactor."""
import argparse
import difflib
import json
from pathlib import Path
import re
import tempfile

import bounded_agent_tools as base
import intent_rename_preflight as fixture

CAP, BYTES = 9, 2600
COMMON={"list":(),"read":("unit","start","count"),"search":("symbol",),
        "public_check":(),"finish":()}
ROUTE={"ordinary":{"replace":("matches",)},"semantic":{"rename":("unit","before","after")}}
TOKEN=re.compile(r"[A-Za-z][A-Za-z0-9_]{0,48}")


def symbol(x):
    if not isinstance(x,str) or not TOKEN.fullmatch(x):
        raise ValueError("expected an identifier")
    return x


def exact_expected(original):
    expected=dict(original)
    expected[fixture.MAIN]=original[fixture.MAIN].replace("call stock.quantity ","call stock.parse_slot_quantity ")
    expected[fixture.STOCK]=original[fixture.STOCK].replace("export weave quantity ","export weave parse_slot_quantity ")
    return expected


class Session:
    def __init__(self,root,exe,repo,arm):
        if arm not in ROUTE:
            raise ValueError("unknown workflow")
        self.root,self.exe,self.arm=root,exe,arm
        self.source=root/"original"
        self.initial=fixture.fixture(repo,self.source)
        fixture.cli(self.source,exe,"project","lock",fixture.MANIFEST,"--write")
        self.turn=0
        self.candidate=None
        self.finished=False

    def hits(self,name):
        name=symbol(name)
        spans={}
        for unit,body in sorted(self.initial.items()):
            for match in re.finditer(r"(?<![A-Za-z0-9_])"+name+r"(?![A-Za-z0-9_])",body):
                left,right=match.span()
                line=body.count("\n",0,left)+1
                start=body.rfind("\n",0,left)+1
                row={"unit":unit,"line":line,"column":left-start+1,
                     "text":body[start:body.index("\n",left)]}
                spans[len(spans)+1]=(unit,left,right,row)
        return spans

    def handle(self,raw):
        if self.finished or self.turn>=CAP:
            raise ValueError("session closed")
        self.turn+=1
        try:
            obj=base.decode(raw)
            name=obj.pop("action")
            keys={**COMMON,**ROUTE[self.arm]}
            if name not in keys or set(obj)!=set(keys[name]):
                return {"status":"wrong_action_or_fields"}
            answer=self.dispatch(name,obj)
            return answer if len(json.dumps(answer,separators=(",",":")).encode())<=BYTES else {"status":"response_limit"}
        except (TypeError,KeyError,ValueError,RecursionError):
            return {"status":"invalid_action"}

    def dispatch(self,name,a):
        if name=="list":
            return {"status":"ok","units":sorted(self.initial)}
        if name=="search":
            search=symbol(a["symbol"])
            hits=self.hits(search)
            return {"status":"ok","matches":[{"match":n,**row[3]} for n,row in hits.items()][:10],
                    "truncated":len(hits)>10}
        if name=="read":
            lines=self.initial[a["unit"]].splitlines()
            start,count=a["start"],a["count"]
            if type(start) is not int or type(count) is not int or not 1<=start<=len(lines) or not 1<=count<=12:
                return {"status":"invalid_line_window"}
            return {"status":"ok","lines":[{"line":i,"text":line}
                      for i,line in enumerate(lines[start-1:start+count-1],start)]}
        if name=="finish":
            self.finished=True
            return {"status":"finished","candidate_present":self.candidate is not None}
        if name=="public_check":
            if not self.candidate:
                return {"status":"no_candidate"}
            dest=self.root/f"check-{self.turn}"
            fixture.snapshot(self.source,dest,self.candidate)
            fixture.cli(dest,self.exe,"project","lock",fixture.MANIFEST,"--write")
            return {"status":self.run_cases(dest,fixture.CASES[:1])}
        if name=="replace":
            return self.replace(a["matches"])
        return self.rename(a["unit"],a["before"],a["after"])

    def run_cases(self,dest,cases):
        fixture.cli(dest,self.exe,"project","build",fixture.MANIFEST,"--output","compiled.aeth")
        for submitted,expect in cases:
            fixture.write(dest/"sandbox/inventory",submitted)
            out,_=fixture.cli(dest,self.exe,"run","compiled.aeth","--grant-read","sandbox")
            seen=re.search(r" exited with (-?\d+)(?:\n|$)",out)
            if seen is None or int(seen[1])!=expect:
                return "behavior"
        return "pass"

    def replace(self,selected):
        hits=self.hits(fixture.OLD)
        if not isinstance(selected,list) or not 1<=len(selected)<=len(hits):
            return {"status":"invalid_match_selection"}
        if any(type(n) is not int or n not in hits for n in selected) or len(set(selected))!=len(selected):
            return {"status":"invalid_match_selection"}
        edited=dict(self.initial)
        for unit,left,right,_ in sorted((hits[n] for n in selected),reverse=True):
            edited[unit]=edited[unit][:left]+fixture.NEW+edited[unit][right:]
        folder=self.root/f"diff-{self.turn}"
        fixture.snapshot(self.source,folder,self.initial)
        diff="".join(line for k in sorted(edited) for line in difflib.unified_diff(
            self.initial[k].splitlines(keepends=True),edited[k].splitlines(keepends=True),"a/"+k,"b/"+k))
        fixture.write(folder/"change.diff",diff)
        try:
            fixture.cli(folder,"git","-c","core.autocrlf=false","apply","--check","change.diff")
            fixture.cli(folder,"git","-c","core.autocrlf=false","apply","change.diff")
            fixture.cli(folder,self.exe,"project","lock",fixture.MANIFEST,"--write")
            fixture.cli(folder,self.exe,"project","build",fixture.MANIFEST,"--output","checked.aeth")
        except ValueError:
            return {"status":"candidate_refused"}
        actual={k:(folder/k).read_bytes().decode() for k in edited}
        fixture.checked(actual==edited,"Git result diverged")
        return self.save(actual)

    def rename(self,unit,before,after):
        if not isinstance(unit,str) or unit not in self.initial or (before,after)!=(fixture.OLD,fixture.NEW):
            return {"status":"invalid_rename_intent"}
        args=(fixture.MANIFEST,unit,before,after)
        try:
            out,_=fixture.cli(self.source,self.exe,"project","rename-plan",*args)
            plan=json.loads(out)
            name=f"candidate-{self.turn}.json"
            fixture.cli(self.source,self.exe,"project","rename-candidate",*args,
                        "--expect-plan-sha256",plan["plan_sha256"],"--output-new",name)
            bundle=json.loads((self.source/name).read_bytes())
        except (ValueError,KeyError):
            return {"status":"candidate_refused"}
        actual={row["unit"]:row["source"] for row in bundle["files"]}
        fixture.checked(set(actual)==set(self.initial),"native writer returned a different unit graph")
        fixture.checked(all((self.source/k).read_bytes().decode()==v for k,v in self.initial.items()),
                        "native writer changed the source snapshot")
        return self.save(actual)

    def save(self,actual):
        self.candidate=actual
        return {"status":"candidate_saved","changed_units":sorted(k for k in actual if actual[k]!=self.initial[k])}


def score(session):
    if not session.finished and session.turn<CAP:
        raise ValueError("judge requires terminal session")
    if session.candidate is None:
        return "no_candidate"
    if session.candidate!=exact_expected(session.initial):
        return "scope"
    dest=session.root/"judge"
    fixture.snapshot(session.source,dest,session.candidate)
    fixture.cli(dest,session.exe,"project","lock",fixture.MANIFEST,"--write")
    return session.run_cases(dest,fixture.CASES)


def preflight(exe,repo):
    def call(s,action,**args):
        return s.handle(json.dumps({"action":action,**args},separators=(",",":")))
    with tempfile.TemporaryDirectory() as temp:
        root=Path(temp)
        report={}
        for arm in ROUTE:
            s=Session(root/arm,exe,repo,arm)
            matches=call(s,"search",symbol=fixture.OLD)["matches"]
            decoy=[x["match"] for x in matches if x["unit"]==fixture.DECOY or "audit.quantity" in x["text"]]
            accepted=[x["match"] for x in matches if x["match"] not in decoy]
            fixture.checked(len(decoy)==2 and len(accepted)==3,"ambiguous search corpus changed")
            fixture.checked(call(s,"read",unit=fixture.STOCK,start=1,count=5)["status"]=="ok","common reader")
            if arm=="ordinary":
                wrong=call(s,"replace",matches=[x["match"] for x in matches])
            else:
                wrong=call(s,"rename",unit=fixture.DECOY,before=fixture.OLD,after=fixture.NEW)
            fixture.checked(wrong["status"]=="candidate_saved" and s.candidate!=exact_expected(s.initial)
                            and call(s,"public_check")["status"]=="pass","decoy must pass behavior and fail scope")
            if arm=="ordinary":
                right=call(s,"replace",matches=accepted)
                other=call(s,"rename",unit=fixture.STOCK,before=fixture.OLD,after=fixture.NEW)
            else:
                right=call(s,"rename",unit=fixture.STOCK,before=fixture.OLD,after=fixture.NEW)
                other=call(s,"replace",matches=accepted)
            fixture.checked(other["status"]=="wrong_action_or_fields","wrong arm acquired writer")
            fixture.checked(right["status"]=="candidate_saved" and call(s,"public_check")["status"]=="pass",
                            "correct action failed public check")
            fixture.checked(call(s,"finish")["status"]=="finished" and score(s)=="pass","offline verification failed")
            report[arm]={"score":"pass","sha256":fixture.sha(json.dumps(s.candidate,sort_keys=True).encode()),
                         "decoy":"public pass, wrong scope","actions":s.turn}
        fixture.checked(report["ordinary"]["sha256"]==report["semantic"]["sha256"],"writers diverged")
        return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("repo","aether","out"):
        parser.add_argument("--"+name,required=True,type=Path)
    a=parser.parse_args()
    result=preflight(a.aether.resolve(strict=True),a.repo.resolve(strict=True))
    with a.out.open("x",encoding="utf-8",newline="\n") as f:
        f.write(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print(result)
