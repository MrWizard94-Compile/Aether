"""Model-facing tools for a public non-privileged calibration task."""
import argparse
import json
from pathlib import Path
import re
import tempfile
import preflight as p
import whole_units as full
import tool_routes as v0

CAP, BYTES = 10, 1400
ARMS = ("ordinary", "semantic")
PUBLIC = ((6, 5),)
# No applications, grants, external code, or shell in this fixture.
TASK = p.Task("segment-load",
    "Calculate the number of sealed crates in n items, plus a handling fee of 2. "
    "A crate holds two items and a leftover item counts as a crate. Nonpositive n incurs no charge. "
    "Keep the exercise signature. Reuse the existing crate helper; do not change that helper.",
    "export weave exercise [n: Whole] -> Whole",
    ("  yield call field.load n",
     "export weave load [n: Whole] -> Whole:\n  bind result <- call crates n\n  yield result\n\n"
     "export weave crates [n: Whole] -> Whole:\n  bind mutable left <- n\n  bind mutable count <- 0\n"
     "  while less 0 left:\n    revise left <- difference left 2\n    revise count <- sum count 1\n  yield count"),
    ("  yield call field.load n",
     "export weave load [n: Whole] -> Whole:\n  bind count <- call crates n\n  bind mutable result <- 0\n  choose less 0 n:\n"
     "    revise result <- sum count 2\n  yield result\n\n"
     "export weave crates [n: Whole] -> Whole:\n  bind mutable left <- n\n  bind mutable count <- 0\n"
     "  while less 0 left:\n    revise left <- difference left 2\n    revise count <- sum count 1\n  yield count"),
    ("  yield call field.load n", ""), ((-9,0),(0,0),(1,3),(2,3),(3,4),(6,5),(13,9),(28,16)))

SHARED = {
    "list": (),
    "read": ("unit", "start", "count"),
    "propose": ("unit", "before", "after"),
    "public_check": (),
    "finish": (),
}
ROUTES = {"ordinary": {"grep": ("symbol",)}, "semantic": {"structure": (),
          "source_line": ("unit", "weave", "statement")}}
# Aether writes the semantic candidate, but both arms get identical feedback.
HEADER = re.compile(r" +(?:bind |revise |choose |otherwise:|yield )[A-Za-z0-9_. :<\-]{0,100}")
LIMITED_CALLS = {"field.load", "field.crates", "crates"}

def decode(raw):
    if not isinstance(raw,str) or len(raw.encode())>1800:
        raise ValueError("action format")
    def unique(fields):
        obj=dict(fields)
        if len(fields)!=len(obj):
            raise ValueError("duplicate key")
        return obj
    obj=json.loads(raw,object_pairs_hook=unique)
    if not isinstance(obj,dict) or not isinstance(obj.get("action"),str):
        raise ValueError("action format")
    return obj

class Session:
    def __init__(self, root, exe, arm):
        if arm not in ARMS:
            raise ValueError("unknown arm")
        self.route=v0.Run(root,exe,TASK,arm)
        self.root,self.arm,self.exe=root,arm,exe
        self.turn=0
        self.candidate=None
        self.finished=False

    def perform(self, raw):
        if self.finished or self.turn>=CAP:
            raise ValueError("closed session")
        self.turn+=1
        try:
            obj=decode(raw)
            name=obj.pop("action")
            types={**SHARED,**ROUTES[self.arm]}
            if name not in types or set(obj)!=set(types[name]):
                return {"status":"action_or_fields"}
            out=self.dispatch(name,obj)
            if len(json.dumps(out,separators=(",",":")).encode())>BYTES:
                return {"status":"result_too_large"}
            return out
        except (ValueError, KeyError, TypeError, RecursionError):
            return {"status":"invalid_action"}

    def dispatch(self, name, a):
        if name in ("list","read","grep","structure","source_line"):
            ctl=self.route
            if name=="read":
                path=a["unit"]
                start,count=a["start"],a["count"]
                if not isinstance(path,str) or path not in ctl.base or type(start) is not int or type(count) is not int:
                    raise ValueError("invalid line window")
                lines=ctl.base[path].splitlines()
                if not 1<=start<=len(lines) or not 1<=count<=12:
                    raise ValueError("invalid line window")
                return {"start":start,"lines":lines[start-1:start-1+count]}
            try:
                return {"status":"ok","result":ctl.dispatch(name,a)}
            except (RuntimeError,ValueError):
                return {"status":"lookup_refused"}
        if name=="finish":
            self.finished=True
            return {"status":"finished","candidate_present":self.candidate is not None}
        if name=="public_check":
            if self.candidate is None:
                return {"status":"no_candidate"}
            state=p.grade(self.root/f"public-{self.turn}",self.exe,TASK,self.candidate,PUBLIC)
            return {"status":state}
        path,before,after=(a[k] for k in ("unit","before","after"))
        if not all(isinstance(i,str) for i in (path,before,after)) or path not in self.route.base:
            raise ValueError("unknown unit")
        base=self.route.base
        if not before or before==after or max(len(before),len(after))>450 or base[path].count(before)!=1:
            raise ValueError("no unique changed anchor")
        new={**base,path:base[path].replace(before,after,1)}
        new=full.admit(TASK,json.dumps(new))
        # Restrict this particular task to changes in the exercise or load body,
        # and deny operations outside the simple arithmetic fixture grammar.
        for key,head,end in (
            (p.APP,TASK.header+":\n","\n\n"+p.TAIL),
            (p.LIB,"export weave load [n: Whole] -> Whole:\n","\n\nexport weave crates")):
            original=base[key].split(head,1)[1]
            original=original[:original.index(end)]
            prefix,suffix=base[key].split(head+original,1)
            if not new[key].startswith(prefix+head) or not new[key].endswith(suffix):
                raise ValueError("immutable source")
            body=new[key][len(prefix+head):-len(suffix)]
            for line in body.splitlines():
                if not HEADER.fullmatch(line):
                    raise ValueError("operation outside calibration grammar")
                call=re.search(r"\bcall ([A-Za-z0-9_.]+)",line)
                if call and (call[1] not in LIMITED_CALLS or key==p.LIB and call[1]!="crates"):
                    raise ValueError("invalid call")
        dst=self.root/f"writer-{self.turn}"
        try:
            actual=p.text_writer(dst,base,new) if self.arm=="ordinary" else full.write_semantic(dst,self.exe,TASK,new)
        except (RuntimeError, ValueError):
            return {"status":"writer_refused"}
        if actual!=new:
            raise RuntimeError("writer bytes diverged")
        self.candidate=actual
        return {"status":"candidate_saved"}

def score_after_session(session):
    if not session.finished and session.turn<CAP:
        raise ValueError("score only after terminal action or action cap")
    if session.candidate is None:
        return "no_candidate"
    return p.grade(session.root/"blind",session.exe,TASK,session.candidate,TASK.cases)

def preflight(exe):
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        result={}
        for arm in ARMS:
            s=Session(root/arm,exe,arm)
            def act(name,**kw):
                return s.perform(json.dumps(dict(action=name,**kw)))
            assert act("list")["result"]==sorted([p.APP,p.LIB])
            assert "export weave load [n: Whole] -> Whole:" in act("read",unit=p.LIB,start=1,count=5)["lines"]
            route="grep" if arm=="ordinary" else "structure"
            args={"symbol":"load"} if arm=="ordinary" else {}
            assert act(route,**args)["status"]=="ok"
            assert act("score")["status"]=="action_or_fields"
            assert s.perform('{"action":"list","action":"finish"}')=={"status":"invalid_action"}
            assert act("propose",unit=p.LIB,before="yield 733",after="yield 1")=={"status":"invalid_action"}
            old,new=TASK.old[1].split("\n\n")[0],TASK.target[1].split("\n\n")[0]
            assert act("propose",unit=p.LIB,before=old,after=new)=={"status":"candidate_saved"}
            assert act("public_check")=={"status":"pass"}
            try:
                score_after_session(s)
            except ValueError:
                pass
            else:
                raise AssertionError("premature blind scoring")
            assert act("finish")=={"status":"finished","candidate_present":True}
            assert score_after_session(s)=="pass"
            result[arm]=p.cal.sha(json.dumps(s.candidate,sort_keys=True).encode())
        assert result["ordinary"]==result["semantic"]
        for name,candidate,expected in (
            ("baseline", TASK.sources(TASK.old), "behavior"),
            ("hardcoded", {**TASK.sources(TASK.old),p.APP:TASK.sources(TASK.old)[p.APP].replace(
                "yield call field.load n","yield 5")}, "behavior")):
            assert p.grade(root/name,exe,TASK,candidate,TASK.cases)==expected
        print(json.dumps({"classification":"scripted public preflight; no live model", "checked":result}))

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aether",type=Path,required=True)
    preflight(parser.parse_args().aether.resolve(strict=True))

