"""Shared typed edit plans and offline controls, never a model-side grader."""
import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import tempfile

import bounded_agent_tools as base
import preflight as p
import tool_routes as routes
import whole_units as full

CAP, BYTES = 12, 1800
IDENT = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,31}")
KEYWORDS = {"bind", "call", "choose", "difference", "end", "less", "mutable",
            "otherwise", "product", "revise", "same", "sum", "weave", "world", "yield"}
REGIONS = ("exercise", "policy")
APP_HEAD = "export weave exercise [n: Whole] -> Whole"
POLICY_HEAD = "export weave policy [n: Whole] -> Whole"
ACTIONS = {"list": (), "regions": (), "read": ("unit","start","count"),
           "grep": ("symbol",), "submit": ("edits",), "public_check": (), "finish": ()}
SEMANTIC = {"structure": (), "source_line": ("unit","weave","statement")}


def sha(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


def symbol(val):
    if not isinstance(val,str) or not IDENT.fullmatch(val) or val in KEYWORDS:
        raise ValueError("expected identifier")
    return val


def emit(statements, allowed):
    """Render a bounded subset, without inferring or fixing the requested logic."""
    if not isinstance(statements,list) or not 1 <= len(statements) <= 10:
        raise ValueError("expected 1 to 10 typed rows")
    locals_ = {"n":False}
    def atom(arg):
        if type(arg) is int and 0 <= arg <= 10000:
            return str(arg)
        name = symbol(arg)
        if name not in locals_:
            raise ValueError("unknown value")
        return name
    def expr(row):
        if len(row) == 1:
            return atom(row[0])
        if len(row)==3 and isinstance(row[0],str) and row[0] in {"sum","difference","product"}:
            return " ".join((row[0],atom(row[1]),atom(row[2])))
        if (len(row)==3 and row[0]=="call" and isinstance(row[1],str) and row[1] in allowed):
            return " ".join(("call",row[1],atom(row[2])))
        raise ValueError("unsupported arithmetic or call")
    lines = []
    active = wrote_branch = ended = False
    for row in statements:
        if ended or not isinstance(row,list) or not row or not isinstance(row[0],str):
            raise ValueError("unexpected statement row")
        op, *arg = row
        indent = "    " if active else "  "
        if op in ("let","var") and len(arg) in (2,4) and not active:
            name = symbol(arg[0])
            if name in locals_:
                raise ValueError("duplicate binding")
            value = expr(arg[1:])
            locals_[name] = op=="var"
            line = f"bind {'mutable ' if op=='var' else ''}{name} <- {value}"
        elif op=="set" and len(arg) in (2,4):
            name = symbol(arg[0])
            if not locals_.get(name,False):
                raise ValueError("set requires mutable binding")
            line = f"revise {name} <- {expr(arg[1:])}"
            wrote_branch |= active
        elif op=="if" and not active and len(arg)==3 and arg[0] in ("less","same"):
            line = f"choose {arg[0]} {atom(arg[1])} {atom(arg[2])}:"
            active, wrote_branch = True, False
        elif op=="end" and not arg and active and wrote_branch:
            active = False
            continue
        elif op=="return" and not active:
            line = "yield "+expr(arg)
            ended = True
        else:
            raise ValueError("unsupported statement or invalid block")
        lines.append(indent+line)
    if not ended or active:
        raise ValueError("missing terminal return")
    return "\n".join(lines)


@dataclass(frozen=True)
class Scenario:
    task: p.Task
    helper: str
    plans: tuple
    public: tuple


def fixture(name, helper, helper_body, policy_original, description, a, b, cases):
    call = {"field."+helper,"field.policy"}
    def lib(body):
        return POLICY_HEAD+":\n"+body+"\n\nexport weave "+helper+" [n: Whole] -> Whole:\n"+helper_body
    def rendered(plan):
        return emit(plan[0],call),lib(emit(plan[1],set()))
    task = p.Task(name,description,APP_HEAD,("  yield call field.policy n",lib(policy_original)),
                  rendered(a),rendered(b),cases)
    return Scenario(task,helper,(a,b),(cases[3],))


FIXTURES = (
    fixture("water-allocation","litres","  yield product n 3","  yield n",
            "The public entry takes container counts. Use the existing container conversion "
            "helper and send litres, not container counts, to the library allocation policy. "
            "For the library policy itself, reserve two litres whenever the input is at least "
            "six litres; below six keep it unchanged. Preserve both entry points and the helper.",
            ([["let","volume","call","field.litres","n"],["return","call","field.policy","volume"]],
             [["var","left","n"],["if","less",5,"n"],["set","left","difference","left",2],
              ["end"],["return","left"]]),
            ([["var","count","call","field.litres","n"],["let","usable","call","field.policy","count"],["return","usable"]],
             [["var","reserved",0],["if","less",5,"n"],["set","reserved",2],
              ["end"],["return","difference","n","reserved"]]),
            ((0,0),(1,3),(2,4),(3,7),(5,13),(12,34))),
    fixture("lighting-forecast","watts","  yield product n 4","  yield n",
            "The public entry takes fixture counts; use the existing helper to convert them "
            "and pass its wattage to the library policy. Change the policy to add three watts "
            "of overhead only when wattage exceeds eight. Keep the helper and export signatures.",
            ([["let","load","call","field.watts","n"],["return","call","field.policy","load"]],
             [["var","total","n"],["if","less",8,"n"],["set","total","sum","total",3],["end"],["return","total"]]),
            ([["var","wattage","call","field.watts","n"],["let","estimate","call","field.policy","wattage"],["return","estimate"]],
             [["var","overhead",0],["if","less",8,"n"],["set","overhead",3],["end"],["return","sum","n","overhead"]]),
            ((0,0),(1,4),(2,8),(3,15),(4,19),(17,71))),
)


def span(src, head, tail):
    token = head+":\n"
    if src.count(token)!=1:
        raise RuntimeError("fixture must have exactly one body")
    start=src.index(token)+len(token)
    end=src.index("\n\n"+tail,start)
    return start,end


class Session:
    def __init__(self,root,exe,scenario,arm):
        if arm not in base.ARMS:
            raise ValueError("unknown route")
        self.root,self.exe,self.scenario,self.arm=root,exe,scenario,arm
        # Run builds a real locked workspace; both conditions use that same snapshot.
        self.route=routes.Run(root,exe,scenario.task,arm)
        self.candidate=None
        self.turn=0
        self.finished=False

    def regions(self):
        source=self.route.base
        result={}
        for key,path,header,tail in (
            ("exercise",p.APP,APP_HEAD,p.TAIL),
            ("policy",p.LIB,POLICY_HEAD,"export weave "+self.scenario.helper+" ")):
            start,end=span(source[path],header,tail)
            text=source[path]
            result[key]=(path,start,end,{"region":key,"unit":path,
                "first_line":text.count("\n",0,start)+1,"last_line":text.count("\n",0,end)+1,
                "snapshot":sha(text[start:end])[:12]})
        return result

    def handle(self,raw):
        if self.finished or self.turn>=CAP:
            raise ValueError("closed session")
        self.turn+=1
        try:
            action=base.decode(raw)
            name=action.pop("action")
            menu={**ACTIONS,**(SEMANTIC if self.arm=="semantic" else {})}
            if name not in menu or set(action)!=set(menu[name]):
                return {"status":"unavailable_or_wrong_fields"}
            result=self.dispatch(name,action)
        except (ValueError,TypeError,KeyError,RecursionError):
            return {"status":"invalid_action"}
        return result if len(json.dumps(result,separators=(",",":")).encode())<=BYTES else {"status":"response_limit"}

    def dispatch(self,name,a):
        source=self.route.base
        if name=="regions":
            return {"status":"ok","regions":[x[3] for x in self.regions().values()]}
        if name=="read":
            body=source[a["unit"]].splitlines()
            start,count=a["start"],a["count"]
            if type(start) is not int or type(count) is not int or not 1<=start<=len(body) or not 1<=count<=12:
                raise ValueError("bad line range")
            return {"status":"ok","lines":[{"line":i,"text":line}
                      for i,line in enumerate(body[start-1:start+count-1],start)]}
        if name=="grep":
            token=symbol(a["symbol"])
            pattern=re.compile(r"(?<!\w)"+token+r"(?!\w)")
            hits=[{"unit":key,"line":i,"text":line} for key in sorted(source)
                  for i,line in enumerate(source[key].splitlines(),1) if pattern.search(line)]
            return {"status":"ok","matches":hits[:6],"truncated":len(hits)>6}
        if name in ("list","structure","source_line"):
            try:
                return {"status":"ok","result":self.route.dispatch(name,a)}
            except (RuntimeError,ValueError):
                return {"status":"lookup_refused"}
        if name=="finish":
            self.finished=True
            return {"status":"finished","candidate_present":self.candidate is not None}
        if name=="public_check":
            state="no_candidate" if self.candidate is None else p.grade(self.root/f"public-{self.turn}",
                  self.exe,self.scenario.task,self.candidate,self.scenario.public)
            return {"status":state}
        return self.submit(a["edits"])

    def submit(self,edits):
        if not isinstance(edits,list) or not 1<=len(edits)<=len(REGIONS):
            return {"status":"invalid_edits"}
        scope=self.regions()
        sources=self.route.base
        result=dict(sources)
        seen=set()
        for row in edits:
            if not isinstance(row,dict) or set(row)!={"region","snapshot","rows"} or not isinstance(row["region"],str):
                return {"status":"invalid_edit_fields"}
            name=row["region"]
            if name not in scope or name in seen:
                return {"status":"invalid_region","allowed":list(REGIONS)}
            seen.add(name)
            path,start,end,receipt=scope[name]
            if row["snapshot"]!=receipt["snapshot"]:
                return {"status":"stale_snapshot","region":name}
            allowed={"field."+self.scenario.helper,"field.policy"} if name=="exercise" else set()
            try:
                body=emit(row["rows"],allowed)
            except ValueError as exc:
                return {"status":"invalid_statement","region":name,"reason":str(exc)}
            result[path]=sources[path][:start]+body+sources[path][end:]
        # No-op and partial proposals are not overruled by the judge. The score still
        # requires final behavior; a protective refusal never destroys the last candidate.
        if result==sources:
            return {"status":"no_change"}
        accepted=full.admit(self.scenario.task,json.dumps(result))
        folder=self.root/f"writer-{self.turn}"
        try:
            saved=(p.text_writer(folder,sources,accepted) if self.arm=="ordinary"
                   else full.write_semantic(folder,self.exe,self.scenario.task,accepted))
        except (RuntimeError,ValueError):
            return {"status":"writer_refused"}
        if saved!=result:
            raise RuntimeError("writer did not preserve rendered bytes")
        self.candidate=saved
        return {"status":"candidate_saved","changed_units":sum(saved[k]!=sources[k] for k in sources)}


def score(session):
    if not session.finished and session.turn<CAP:
        raise ValueError("judge requires a terminal session")
    if session.candidate is None:
        return "no_candidate"
    task=session.scenario.task
    if any(session.candidate[k]==session.route.base[k] for k in (p.APP,p.LIB)):
        return "incomplete_scope"
    start,end=span(session.candidate[p.APP],APP_HEAD,p.TAIL)
    live_calls=re.findall(r"\bcall (field\.[A-Za-z0-9_]+)\b",session.candidate[p.APP][start:end])
    if sorted(live_calls)!=sorted(("field."+session.scenario.helper,"field.policy")):
        return "missing_guarded_call"
    return p.grade(session.root/"blind",session.exe,task,session.candidate,task.cases)


def preflight(exe):
    def require(condition,reason):
        if not condition:
            raise ValueError(reason)
    with tempfile.TemporaryDirectory() as tmp:
        report={}
        for f in FIXTURES:
            target=f.task.sources(f.task.target)
            initial=f.task.sources(f.task.old)
            root=Path(tmp)/f.task.slug
            for changed in (p.APP,p.LIB):
                result=p.grade(root/("only-"+Path(changed).stem),exe,f.task,
                               {**initial,changed:target[changed]},f.task.cases)
                require(result=="behavior","one-unit edit did not fail behavior")
            arms={}
            for arm in base.ARMS:
                plans=[]
                for ix,solution in enumerate(f.plans):
                    s=Session(root/f"{arm}-{ix}",exe,f,arm)
                    def act(name,**kw):
                        return s.handle(json.dumps({"action":name,**kw},separators=(",",":")))
                    receipts=act("regions")["regions"]
                    require(act("read",unit=p.APP,start=1,count=10)["status"]=="ok","common read")
                    require(act("grep",symbol=f.helper)["matches"][0]["unit"]==p.LIB,"common search")
                    sr=act("structure")
                    if arm=="semantic":
                        require(any(f.helper in n for n in sr["result"]["weaves"]),"locked structure")
                        lookup=act("source_line",unit=p.APP,weave="exercise",statement="yield call field.policy n")
                        require(lookup["result"]["source"]=="  yield call field.policy n","locked source line")
                    else:
                        require(sr["status"]=="unavailable_or_wrong_fields","text arm inspected typed route")
                    first,second=({"region":r["region"],"snapshot":r["snapshot"],"rows":rows}
                                  for r,rows in zip(receipts,solution))
                    require(act("submit",edits=[{**first,"snapshot":"0"*12},second])["status"]=="stale_snapshot",
                            "stale snapshot accepted")
                    require(act("submit",edits=[first,{**second,"region":"sentinel"}])["status"]=="invalid_region",
                            "immutable target accepted")
                    require(act("submit",edits=[first,{**second,"rows":[["return","world override"]]}])["status"]=="invalid_statement",
                            "untyped source accepted")
                    require(s.candidate is None and not list(s.root.glob("writer-*")),"refusal mutated candidate")
                    require(act("submit",edits=[first,second])=={"status":"candidate_saved","changed_units":2},
                            "paired edit failed")
                    require(act("public_check")["status"]=="pass","public check failed")
                    require(act("finish")["status"]=="finished" and score(s)=="pass","offline judge failed")
                    expect=f.task.sources((f.task.target,f.task.alternate)[ix])
                    require(s.candidate==expect,"writer did not produce the exact candidate")
                    plans.append({"candidate_sha256":sha(json.dumps(s.candidate,sort_keys=True)),"turns":s.turn})
                arms[arm]=plans
            same=lambda a:[x["candidate_sha256"] for x in arms[a]]
            require(same("ordinary")==same("semantic"),"compared writers changed the result")
            require(len(set(same("ordinary")))==2,"alternatives were not distinct")
            report[f.task.slug]={"arms":arms,"isolated_edits":{"caller_only":"behavior","policy_only":"behavior"},
                                 "protected_and_stale_edits_refused":True}
        return report


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--aether",type=Path,required=True)
    cli.add_argument("--out",type=Path,required=True)
    args=cli.parse_args()
    report=preflight(args.aether.resolve(strict=True))
    with args.out.open("x",encoding="utf-8",newline="\n") as f:
        f.write(json.dumps({"classification":"authored controls only; no model inference","cases":report},
                           sort_keys=True,indent=2)+"\n")
    print("Two fixtures passed both writer routes, both alternatives and one-unit negative controls.")
