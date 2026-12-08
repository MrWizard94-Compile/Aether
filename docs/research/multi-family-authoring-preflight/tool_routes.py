"""Scripted matched action-route preflight; neither a model run nor a preregistration."""
import argparse
import json
from pathlib import Path
import re
import tempfile
import preflight as p
import whole_units as full

MAX_ACTIONS, MAX_RESULT_BYTES = 8, 1024
TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}")

class Run:
    def __init__(self, root, exe, task, arm):
        self.root,self.exe,self.task,self.arm=root,exe,task,arm
        self.base=task.sources(task.old)
        self.project=p.cal.fixture(root/"bench",self.base)
        self.workspace=root/"aether.workspace.json"
        p.cal.write(self.workspace,json.dumps(dict(schema="aether.workspace/v1",name="authoring",
            version="0.1.0",packages=[{"name":"bench","path":"bench"}])))
        self.cli("project","lock",str(self.project),"--write")
        self.cli("workspace","lock",str(self.workspace),"--write")
        self.receipts=[]

    def cli(self,*args):
        return p.cal.require(p.cal.execute(self.root,self.exe,*args))

    def action(self,cmd,**a):
        if len(self.receipts)>=MAX_ACTIONS:
            raise ValueError("action limit")
        self.receipts.append({"action":cmd})
        row=self.receipts[-1]
        try:
            out=self.dispatch(cmd,a)
            data=json.dumps(out,sort_keys=True,separators=(",",":")).encode()
            if len(data)>MAX_RESULT_BYTES:
                raise ValueError("response limit")
            row.update(status="ok",bytes=len(data),sha256=p.cal.sha(data))
            return out
        except (ValueError,RuntimeError):
            row.update(status="refused")
            raise

    def dispatch(self,cmd,a):
        def fields(*names):
            if set(a)!=set(names):
                raise ValueError("invalid fields")
        def unit():
            name=a["unit"]
            if not isinstance(name,str) or name not in self.base:
                raise ValueError("unknown source unit")
            return name
        if cmd=="list":
            fields()
            return sorted(self.base)
        if cmd=="grep" and self.arm=="ordinary":
            fields("symbol")
            name=a["symbol"]
            if not isinstance(name,str) or not TOKEN.fullmatch(name):
                raise ValueError("invalid symbol")
            pattern=re.compile(r"(?<!\w)"+name+r"(?!\w)")
            hits=[{"unit":k,"line":n,"text":s} for k in sorted(self.base)
                  for n,s in enumerate(self.base[k].splitlines(),1) if pattern.search(s)]
            return {"rows":hits[:6],"truncated":len(hits)>6}
        if cmd=="read" and self.arm=="ordinary":
            fields("unit","start","count")
            lines=self.base[unit()].splitlines()
            start,count=a["start"],a["count"]
            if type(start) is not int or type(count) is not int or not 1<=start<=len(lines) or not 1<=count<=12:
                raise ValueError("invalid line window")
            return {"start":start,"lines":lines[start-1:start-1+count]}
        if cmd=="structure" and self.arm=="semantic":
            fields()
            report=json.loads(self.cli("workspace","structure",str(self.workspace),"--package","bench"))
            return {"weaves":[x["name"] for x in report["compiledWeaves"]],
                    "entry_calls":report["entryStaticCalls"]}
        if cmd=="source_line" and self.arm=="semantic":
            fields("unit","weave","statement")
            path=unit()
            weave,stmt=a["weave"],a["statement"]
            if not isinstance(weave,str) or not isinstance(stmt,str) or not TOKEN.fullmatch(weave) or not re.fullmatch(r"[ -~]{1,160}",stmt):
                raise ValueError("invalid statement query")
            report=json.loads(self.cli("workspace","source-line",str(self.workspace),"--package","bench",
                     "--unit",path,"--weave",weave,"--statement",stmt))
            raw=self.base[path].encode()
            start,end=report["startByte"],report["endByte"]
            if report["unit"]!=path or report["unitSha256"]!=p.cal.sha(raw) or not 0<=start<end<=len(raw) or raw[start:end].decode()!=report["source"]:
                raise RuntimeError("source receipt mismatch")
            return {k:report[k] for k in ("unit","unitSha256","line","source")}
        if cmd=="submit":
            fields("patches")
            patches=a["patches"]
            if not isinstance(patches,list) or not 1<=len(patches)<=2:
                raise ValueError("invalid patch list")
            candidate=dict(self.base)
            seen=set()
            for edit in patches:
                if not isinstance(edit,dict) or set(edit)!={"unit","before","after"}:
                    raise ValueError("invalid patch fields")
                path,before,after=(edit[k] for k in ("unit","before","after"))
                if not all(isinstance(v,str) for v in (path,before,after)) or path not in candidate or path in seen:
                    raise ValueError("invalid patch unit")
                if not before or before==after or max(len(before),len(after))>512 or candidate[path].count(before)!=1:
                    raise ValueError("patch anchor not unique or changed")
                seen.add(path)
                candidate[path]=candidate[path].replace(before,after,1)
            candidate=full.admit(self.task,json.dumps(candidate))
            dest=self.root/f"edit-{len(self.receipts)}"
            actual=p.text_writer(dest,self.base,candidate) if self.arm=="ordinary" else full.write_semantic(dest,self.exe,self.task,candidate)
            if actual!=candidate:
                raise RuntimeError("writer divergence")
            # Do not expose blind outcomes to a model. This transcript is scripted.
            outcome=p.grade(self.root/f"judge-{len(self.receipts)}",self.exe,self.task,actual,self.task.cases)
            return {"candidate":p.cal.sha(json.dumps(candidate,sort_keys=True).encode()),
                    "verification":outcome}
        raise ValueError("action unavailable")

def main(exe,out):
    t=p.TASKS[1]
    rows={}
    with tempfile.TemporaryDirectory() as s:
        for arm in ("ordinary","semantic"):
            r=Run(Path(s)/arm,exe,t,arm)
            assert r.action("list")==sorted([p.APP,p.LIB])
            if arm=="ordinary":
                assert any(x["unit"]==p.LIB for x in r.action("grep",symbol="series")["rows"])
                found=r.action("read",unit=p.APP,start=5,count=3)
                assert "  yield call field.series n 1" in found["lines"]
            else:
                assert "m_lib_math_series" in r.action("structure")["weaves"]
                line=r.action("source_line",unit=p.APP,weave="exercise",statement="yield call field.series n 1")
                assert line["source"]=="  yield call field.series n 1"
            wrong="structure" if arm=="ordinary" else "grep"
            try:
                r.action(wrong)
            except ValueError:
                pass
            else:
                raise AssertionError("wrong-arm tool accepted")
            try:
                r.action("submit",patches=[{"unit":"other.ae","before":"foo","after":"bar"}])
            except ValueError:
                pass
            else:
                raise AssertionError("out-of-scope patch accepted")
            result=r.action("submit",patches=[{"unit":p.APP,"before":"yield call field.series n 1",
                         "after":"yield call field.series n 2"}])
            assert result["verification"]=="pass"
            rows[arm]={"result":result,"actions":r.receipts}
    assert rows["ordinary"]["result"]==rows["semantic"]["result"]
    with out.open("x",encoding="utf8",newline="\n") as f:
        f.write(json.dumps({"classification":"scripted affordance preflight; no inference", "arms":rows},indent=2,sort_keys=True)+"\n")
    print("PASS distinct reads, shared edit scope, identical verified output")

if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--aether",type=Path,required=True)
    ap.add_argument("--out",type=Path,required=True)
    a=ap.parse_args()
    main(a.aether.resolve(strict=True),a.out.resolve())
