"""Scope-aware tools and fresh public fixtures for authoring calibration."""
import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import tempfile
import bounded_agent_tools as base
import preflight as p
import tool_routes as v0
import whole_units as full

EXERCISE = "export weave exercise [n: Whole] -> Whole"
POLICY = "export weave adjust [n: Whole] -> Whole"
HEADER = re.compile(r" +(?:bind |revise |choose |otherwise:|yield )[A-Za-z0-9_. :<\-]{0,120}")
CALLS = re.compile(r"\bcall ([A-Za-z0-9_.]+)")

@dataclass(frozen=True)
class Scenario:
    task: p.Task
    helper: str
    public: tuple

def scenario(slug, instructions, initial, solution, alt, helper, helper_src, cases):
    def lib(body):
        return POLICY+":\n"+body+"\n\n"+helper_src
    caller="  yield call field.adjust n"
    return Scenario(p.Task(slug,instructions,EXERCISE,(caller,lib(initial)),(caller,lib(solution)),
        (caller,lib(alt)),cases),helper,tuple((n,y) for n,y in cases if n==6))

CLUSTERS=(
    scenario("shipping-lane",
        "Return twice the parcel count plus 3 for batches of at least five parcels; below five, no fee. "
        "Reuse the existing packing helper for the doubled count. Negative counts keep the helper's existing zero behavior.",
        "  yield call packing n",
        "  bind mutable total <- call packing n\n  choose less 4 n:\n    revise total <- sum total 3\n  yield total",
        "  bind cost <- call packing n\n  bind mutable fee <- 0\n  choose less 4 n:\n    revise fee <- 3\n  yield sum cost fee",
        "packing",
        "export weave packing [n: Whole] -> Whole:\n  bind mutable total <- 0\n  choose less 0 n:\n"
        "    revise total <- product n 2\n  yield total",((-3,0),(0,0),(1,2),(4,8),(5,13),(6,15),(21,45))),
    scenario("inventory-recount",
        "Return the used shelf space after rechecking inventory. Reuse the existing occupied helper. "
        "Subtract two spaces only when the occupied count is greater than two. Otherwise keep the helper result unchanged.",
        "  yield call occupied n",
        "  bind mutable space <- call occupied n\n  choose less 2 space:\n    revise space <- difference space 2\n  yield space",
        "  bind used <- call occupied n\n  bind mutable held <- 0\n  choose less 2 used:\n    revise held <- 2\n  yield difference used held",
        "occupied",
        "export weave occupied [n: Whole] -> Whole:\n  bind mutable used <- n\n  choose less n 0:\n"
        "    revise used <- 0\n  yield used",((-3,0),(0,0),(1,1),(2,2),(3,1),(6,4),(14,12))),
)
REGIONS={"exercise":p.APP,"adjust":p.LIB}
CAP=10
COMMON={"list":(),"read":("unit","start","count"),"regions":(),
        "propose":("region","before","after"),"public_check":(),"finish":()}
ROUTES=base.ROUTES

def span(scenario, region, source):
    head,tail=(EXERCISE,p.TAIL) if region=="exercise" else (
        POLICY,"export weave "+scenario.helper+" ")
    prefix=head+":\n"
    if source.count(prefix)!=1:
        raise RuntimeError("missing unique region header")
    start=source.index(prefix)+len(prefix)
    end=source.index("\n\n"+tail,start)
    return start,end

def canonical(x):
    return json.dumps(x,sort_keys=True,separators=(",",":"))

class Session(base.Session):
    def __init__(self, root, exe, arm, fixture):
        if arm not in base.ARMS:
            raise ValueError("unknown arm")
        self.route=v0.Run(root,exe,fixture.task,arm)
        self.root,self.arm,self.exe,self.fixture=root,arm,exe,fixture
        self.turn,self.finished,self.candidate=0,False,None

    def regions(self):
        out=[]
        for name,path in REGIONS.items():
            source=self.route.base[path]
            start,end=span(self.fixture,name,source)
            out.append({"region":name,"unit":path,"first_line":source.count("\n",0,start)+1,
                        "last_line":source.count("\n",0,end)+1})
        return out

    def perform(self, raw):
        if self.finished or self.turn>=CAP:
            raise ValueError("closed session")
        self.turn+=1
        try:
            obj=base.decode(raw)
        except (ValueError,TypeError,RecursionError):
            return {"status":"action_format","hint":"Return a single JSON tool action."}
        name=obj.pop("action")
        menu={**COMMON,**ROUTES[self.arm]}
        if name not in menu or set(obj)!=set(menu[name]):
            return {"status":"action_or_fields","hint":"Use a listed action and its exact fields."}
        if name=="regions":
            return {"regions":self.regions()}
        if name=="public_check":
            if self.candidate is None:
                return {"status":"no_candidate","hint":"Propose a valid patch before checking."}
            return {"status":p.grade(self.root/f"public-{self.turn}",self.exe,self.fixture.task,
                    self.candidate,self.fixture.public)}
        if name=="propose":
            out=self.propose(**obj)
        else:
            try:
                out=super().dispatch(name,obj)
            except (ValueError,TypeError,KeyError):
                out={"status":"invalid_lookup","hint":"Use list or regions to see the available paths."}
        if len(canonical(out).encode())>base.BYTES:
            return {"status":"result_too_large","hint":"Request a smaller line window."}
        return out

    def propose(self, region, before, after):
        if not all(isinstance(x,str) for x in (region,before,after)) or region not in REGIONS:
            return {"status":"unknown_region","regions":self.regions()}
        if not before or before==after or max(len(before),len(after))>450:
            return {"status":"invalid_patch","hint":"Send a changed exact anchor of at most 450 characters."}
        path=REGIONS[region]
        original=self.route.base
        src=original[path]
        start,end=span(self.fixture,region,src)
        body=src[start:end]
        if body.count(before)!=1:
            if before in src and before not in body:
                state,hint="immutable_region","The anchor is outside the selected body. Read the editable lines."
            else:
                state,hint="anchor_not_unique","Copy exactly one anchor from the original editable region."
            return {"status":state,"hint":hint,"regions":self.regions()}
        new_body=body.replace(before,after,1)
        allowed={"field.adjust","field."+self.fixture.helper} if region=="exercise" else {self.fixture.helper}
        if any(not HEADER.fullmatch(line) or not set(CALLS.findall(line))<=allowed
                for line in new_body.splitlines()):
            return {"status":"invalid_statement","hint":"Use supported arithmetic, bind, choose, revise, yield or a permitted local helper call."}
        try:
            new=full.admit(self.fixture.task,json.dumps({**original,path:src[:start]+new_body+src[end:]}))
        except ValueError:
            return {"status":"invalid_patch","hint":"Keep headers, separators and source outside the selected body unchanged."}
        dst=self.root/f"writer-{self.turn}"
        try:
            actual=(p.text_writer(dst,original,new) if self.arm=="ordinary"
                    else full.write_semantic(dst,self.exe,self.fixture.task,new))
        except (ValueError,RuntimeError):
            return {"status":"writer_refused","hint":"Recheck Aether syntax and indentation."}
        if new!=actual:
            raise RuntimeError("writer divergence")
        self.candidate=actual
        return {"status":"candidate_saved"}

def score_after_session(session):
    if not session.finished and session.turn<CAP:
        raise ValueError("scoring before termination")
    if session.candidate is None:
        return "no_candidate"
    f=session.fixture
    return p.grade(session.root/"judge",session.exe,f.task,session.candidate,f.task.cases)

def preflight(exe):
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        report={}
        for fixture in CLUSTERS:
            task=fixture.task
            pairs=[]
            for arm in base.ARMS:
                hashes=[]
                for target in (task.target,task.alternate):
                    s=Session(root/f"{task.slug}-{arm}-{len(hashes)}",exe,arm,fixture)
                    def act(name,**arg):
                        return s.perform(canonical({"action":name,**arg}))
                    regions=act("regions")["regions"]
                    assert regions==s.regions()
                    if arm=="ordinary":
                        assert act("grep",symbol=fixture.helper)["status"]=="ok"
                    else:
                        both=act("structure")
                        assert both["status"]=="ok" and any(fixture.helper in n for n in both["result"]["weaves"])
                    for target_region,code in (("adjust","  yield 733"),("exercise","  yield call exercise 6")):
                        result=act("propose",region=target_region,before=code,after="  yield 1")
                        assert result["status"]=="immutable_region" and result["regions"]==regions
                    start,end=span(fixture,"adjust",s.route.base[p.LIB])
                    intended=task.sources(target)[p.LIB]
                    begin,stop=span(fixture,"adjust",intended)
                    assert act("propose",region="adjust",before=s.route.base[p.LIB][start:end],
                               after=intended[begin:stop])=={"status":"candidate_saved"}
                    assert act("public_check")=={"status":"pass"}
                    assert act("finish")=={"status":"finished","candidate_present":True}
                    assert score_after_session(s)=="pass"
                    hashes.append(p.cal.sha(canonical(s.candidate).encode()))
                pairs.append(hashes)
            assert pairs[0]==pairs[1] and len(set(pairs[0]))==2
            report[task.slug]=pairs[0]
    print(canonical({"classification":"scripted public preflight, no model","verified_candidate_sha256":report}))

if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--aether",required=True,type=Path)
    preflight(cli.parse_args().aether.resolve(strict=True))
