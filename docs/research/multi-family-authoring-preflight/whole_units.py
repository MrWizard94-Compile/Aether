"""Bounded full-unit authoring preflight and retrospective replay; no model calls."""
import argparse
import json
from pathlib import Path
import re
import tempfile
import preflight as p

APP_HEAD = 'world field_app\n\nimport unit "lib/math.ae" as field\n\n'
LIB_HEAD = "world field_math\n\n"
START = {"caller_body":p.APP,"library_exports":p.LIB}
FULL = {p.APP:p.APP,p.LIB:p.LIB}

def admit(task, raw, mapping=FULL, allow_noop=False):
    def unique(pairs):
        obj=dict(pairs)
        if len(obj)!=len(pairs):
            raise ValueError("duplicate keys")
        return obj
    doc=json.loads(raw,object_pairs_hook=unique)
    if not isinstance(doc,dict) or set(doc)!=set(mapping):
        raise ValueError("exactly two declared files required")
    actual={}
    for key,path in mapping.items():
        value=doc[key]
        if not isinstance(value,str) or not re.fullmatch(r"[ -~\n]{1,2048}",value):
            raise ValueError("files require bounded printable ASCII and LF")
        actual[path]=value if value.endswith("\n") else value+"\n"
    app_head=APP_HEAD+task.header+":\n"
    for path,head,tail in [(p.APP,app_head,p.TAIL),(p.LIB,LIB_HEAD,p.LIB_TAIL)]:
        block=actual[path]
        suffix="\n\n"+tail
        if not block.startswith(head) or not block.endswith(suffix) or len(block)<=len(head)+len(suffix):
            raise ValueError("immutable unit framing changed")
        body=block[len(head):-len(suffix)]
        for row in body.split("\n"):
            if row!=row.rstrip() or re.match(r" *(?:import|world|weave|foreign) ",row):
                raise ValueError("out-of-scope declaration or formatting")
            if path==p.APP and not row.startswith("  "):
                raise ValueError("caller must contain only statements")
            if path==p.LIB and row and not row.startswith(("  ","export weave ")):
                raise ValueError("library may contain only exported weaves")
    if not allow_noop and actual==task.sources(task.old):
        raise ValueError("no changed files")
    return actual

def write_semantic(wd, exe, task, candidate):
    base=task.sources(task.old)
    proj=p.cal.fixture(wd,base)
    packet={"schema":"aether.project-transaction/v2",
            "expected_project_sha256":p.cal.sha(proj.read_bytes()),"changes":[]}
    for path in (p.APP,p.LIB):
        before,after=base[path],candidate[path]
        if before==after:
            continue
        packet["changes"].append({"unit":path,"expected_unit_sha256":p.cal.sha(before.encode()),
            "edits":[{"start_byte":0,"end_byte":len(before.encode()),"before":before,"after":after}]})
    if not packet["changes"]:
        raise ValueError("no changed files")
    p.cal.write(wd/"change.json",json.dumps(packet))
    plan=json.loads(p.cal.require(p.cal.execute(wd,exe,"project","transaction-plan",str(proj),"change.json")))
    if sum(row["changed"] for row in plan["files"])!=len(packet["changes"]):
        raise RuntimeError("wrong changed-unit count")
    p.cal.require(p.cal.execute(wd,exe,"project","transaction-candidate",str(proj),"change.json",
         "--expect-plan-sha256",plan["plan_sha256"],"--output-new","candidate.json"))
    if any((wd/k).read_bytes()!=v.encode() for k,v in base.items()):
        raise RuntimeError("edited original in place")
    files=json.loads((wd/"candidate.json").read_bytes())["files"]
    result={x["unit"]:x["source"] for x in files}
    # The product envelope can omit unchanged units. Only reconstitute a
    # missing unit when the submitted full-unit bytes match the frozen input.
    for k,v in base.items():
        if k not in result and v==candidate[k]:
            result[k]=v
    if len(files)!=len({x["unit"] for x in files}) or result!=candidate:
        raise RuntimeError("candidate bytes or scope mismatch")
    return result

def replay(exe, evidence, out):
    with tempfile.TemporaryDirectory() as temp:
        root=Path(temp)
        controls=[]
        for t in p.TASKS:
            base=t.sources(t.old)
            dest=t.sources(t.target)
            controls.append((t,dest))
            if t.slug=="series":
                controls.append((t,{**base,p.APP:base[p.APP].replace("field.series n 1","field.series n 2")}))
        for index,(t,candidate) in enumerate(controls):
            assert admit(t,json.dumps(candidate))==candidate
            assert p.text_writer(root/f"control-{index}-text",t.sources(t.old),candidate)==candidate
            assert write_semantic(root/f"control-{index}-semantic",exe,t,candidate)==candidate
            assert p.grade(root/f"control-{index}-grader",exe,t,candidate,t.cases)=="pass"
        t=p.TASKS[0]
        src=t.sources(t.target)
        for bad in (json.dumps(t.sources(t.old)),json.dumps({**src,"third.ae":src[p.LIB]}),
                    json.dumps({**src,p.APP:src[p.APP].replace("as field","as another")}),
                    json.dumps({**src,p.LIB:src[p.LIB].replace("733","734")}),
                    json.dumps({**src,p.LIB:src[p.LIB].replace("\n\nexport","\n\nimport unit \"other.ae\" as new\n\nexport",1)}),
                    json.dumps(src)[:-1]+',"src/main.ae":""}'):
            try:
                admit(t,bad)
            except ValueError:
                continue
            raise AssertionError("accepted invalid scope")
        rows=[]
        tasks={t.slug:t for t in p.TASKS}
        for i,file in enumerate(sorted(evidence.glob("*/*-response.json"))):
            task=tasks[file.parent.name.split("-")[1]]
            row={"response":file.relative_to(evidence).as_posix(),
                 "response_sha256":p.cal.sha(file.read_bytes())}
            raw=json.loads(file.read_bytes())["choices"][0]["message"]["content"]
            try:
                candidate=admit(task,raw,START,allow_noop=True)
            except ValueError as exc:
                row.update(status="scope_or_format",reason=str(exc))
            else:
                changed=[k for k,v in task.sources(task.old).items() if candidate[k]!=v]
                if not changed:
                    row.update(status="no_edit",changed=[])
                else:
                    row.update(status=p.grade(root/f"replay-{i}",exe,task,candidate,task.cases),changed=changed)
            rows.append(row)
        assert len(rows)==12
    receipt={"classification":"retrospective format diagnosis; no new inference; original outcomes unchanged",
             "aether_sha256":p.cal.sha(exe.read_bytes()),"both_writers_authored_controls":len(controls),
             "scope_rejection_controls":6,"replies":rows}
    with out.open("x",encoding="utf-8",newline="\n") as f:
        f.write(json.dumps(receipt,indent=2,sort_keys=True)+"\n")
    print(json.dumps(receipt))

if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    for k in ("aether","evidence","out"):
        ap.add_argument("--"+k,type=Path,required=True)
    a=ap.parse_args()
    replay(a.aether.resolve(strict=True),a.evidence.resolve(strict=True),a.out.resolve())
