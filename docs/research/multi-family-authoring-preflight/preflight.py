"""Public behavior-and-writer preflight. No model calls or held-out cases."""
import argparse
import importlib.util
import json
from pathlib import Path
import re
import tempfile
from dataclasses import dataclass

CAL_PATH = Path(__file__).resolve().parents[1] / "multi-unit-authoring-calibration/calibrate.py"
spec = importlib.util.spec_from_file_location("cal", CAL_PATH)
cal = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cal)

APP, LIB = cal.APP, cal.LIB
TAIL = "weave main [] -> Whole:\n  yield call exercise 6\n"
LIB_TAIL = "weave sentinel [] -> Whole:\n  yield 733\n"

@dataclass(frozen=True)
class Task:
    slug: str
    instruction: str
    header: str
    old: tuple[str, str]
    target: tuple[str, str]
    alternate: tuple[str, str]
    cases: tuple[tuple[int, int], ...]

    def sources(self, bodies):
        app, lib = bodies
        return {
            APP: 'world field_app\n\nimport unit "lib/math.ae" as field\n\n' +
            self.header + ":\n" + app + "\n\n" + TAIL,
            LIB: "world field_math\n\n" + lib + "\n\n" + LIB_TAIL,
        }

TASKS = (
    Task("threshold", "Accept Whole n. Return 1 when n is at least 6, otherwise 0. Keep exercise's signature and forward its live argument.",
         "export weave exercise [n: Whole] -> Whole",
         ("  yield call field.qualifies n 3", "export weave qualifies [n: Whole, threshold: Whole] -> Whole:\n  bind mutable result <- 1\n  choose less n threshold:\n    revise result <- 0\n  yield result"),
         ("  yield call field.qualifies n", "export weave qualifies [n: Whole] -> Whole:\n  bind mutable result <- 1\n  choose less n 6:\n    revise result <- 0\n  yield result"),
         ("  yield call field.qualifies n", "export weave qualifies [n: Whole] -> Whole:\n  bind mutable result <- 0\n  choose less 5 n:\n    revise result <- 1\n  yield result"),
         ((-3,0),(3,0),(5,0),(6,1),(7,1),(49,1))),
    Task("series", "Compute the sum of all positive odd integers strictly below Whole n, or zero if there are none. Keep exercise's signature and forward its live argument.",
         "export weave exercise [n: Whole] -> Whole",
         ("  yield call field.series n 1", "export weave series [n: Whole, stride: Whole] -> Whole:\n  bind mutable i <- 1\n  bind mutable total <- 0\n  while less i n:\n    revise total <- sum total i\n    revise i <- sum i stride\n  yield total"),
         ("  yield call field.series n", "export weave series [n: Whole] -> Whole:\n  bind mutable i <- 1\n  bind mutable total <- 0\n  while less i n:\n    revise total <- sum total i\n    revise i <- sum i 2\n  yield total"),
         ("  yield call field.series n", "export weave series [n: Whole] -> Whole:\n  bind mutable i <- 1\n  bind mutable total <- 0\n  while less i n:\n    revise total <- sum i total\n    revise i <- sum 2 i\n  yield total"),
         ((-2,0),(0,0),(1,0),(2,1),(5,4),(6,9),(20,100))),
    Task("pipeline", "Compute 3*n+2 using two cross-module calls: first call scale(n,3), then pass the result into offset(x,2). Keep exercise's signature and add the exported offset helper.",
         "export weave exercise [n: Whole] -> Whole",
         ("  yield call field.scale n 2", "export weave scale [n: Whole, factor: Whole] -> Whole:\n  yield product n factor"),
         ("  bind scaled <- call field.scale n 3\n  yield call field.offset scaled 2", "export weave scale [n: Whole, factor: Whole] -> Whole:\n  yield product n factor\n\nexport weave offset [x: Whole, delta: Whole] -> Whole:\n  yield sum x delta"),
         ("  bind result <- call field.scale n 3\n  yield call field.offset result 2", "export weave scale [n: Whole, factor: Whole] -> Whole:\n  yield product factor n\n\nexport weave offset [x: Whole, delta: Whole] -> Whole:\n  yield sum delta x"),
         ((0,2),(1,5),(2,8),(6,20),(15,47))),
)

def text_writer(wd, base, intended):
    import difflib
    cal.fixture(wd, base)
    patch = "".join(line for path in base for line in difflib.unified_diff(
        base[path].splitlines(keepends=True), intended[path].splitlines(keepends=True),
        "a/"+path, "b/"+path))
    cal.write(wd/"candidate.patch", patch)
    for flags in (("--check",), ()):
        cal.require(cal.execute(wd, "git", "-c", "core.autocrlf=false", "apply", *flags, "candidate.patch"))
    return {path:(wd/path).read_bytes().decode() for path in base}

def semantic_writer(wd, exe, task, intended):
    base = task.sources(task.old)
    proj = cal.fixture(wd, base)
    packet = {"schema":"aether.project-transaction/v2","expected_project_sha256":cal.sha(proj.read_bytes()),"changes":[]}
    for path, tail in ((APP, TAIL), (LIB, LIB_TAIL)):
        start = base[path].index("export weave")
        end = base[path].rindex("\n\n"+tail)
        updated = intended[path][start:-len(tail)-2]
        assert base[path][:start]+updated+base[path][end:]==intended[path]
        packet["changes"].append({"unit":path,"expected_unit_sha256":cal.sha((wd/path).read_bytes()),
            "edits":[{"start_byte":start,"end_byte":end,"before":base[path][start:end],"after":updated}]})
    cal.write(wd/"change.json", json.dumps(packet))
    plan = json.loads(cal.require(cal.execute(wd,exe,"project","transaction-plan",str(proj),"change.json")))
    if sum(row["changed"] for row in plan["files"])!=2:
        raise RuntimeError("expected two changed source units")
    cal.require(cal.execute(wd,exe,"project","transaction-candidate",str(proj),"change.json",
                           "--expect-plan-sha256",plan["plan_sha256"],"--output-new","candidate.json"))
    assert all((wd/path).read_bytes()==source.encode() for path,source in base.items())
    return {f["unit"]:f["source"] for f in json.loads((wd/"candidate.json").read_bytes())["files"]}

def grade(wd, exe, task, candidate, cases):
    if set(candidate)!={APP,LIB} or not candidate[APP].startswith('world field_app\n\nimport unit "lib/math.ae" as field\n\n'+task.header+":\n") or not candidate[LIB].startswith("world field_math\n\n") or not candidate[APP].endswith("\n\n"+TAIL) or not candidate[LIB].endswith("\n\n"+LIB_TAIL):
        return "scope"
    proj=cal.fixture(wd,candidate)
    if cal.execute(wd,exe,"project","build",str(proj),"--output","original.aeth").returncode:
        return "build"
    rows=["weave main [] -> Whole:","  bind mutable failures <- 0"]
    for i,(given,expected) in enumerate(cases):
        # Avoid imposing signed literal support on this fixture.
        if given<0:
            rows.append(f"  bind input_{i} <- difference 0 {-given}")
        else:
            rows.append(f"  bind input_{i} <- sum 0 {given}")
        rows += [f"  bind got_{i} <- call exercise input_{i}", f"  choose same got_{i} {expected}:",
                 "    revise failures <- sum failures 0","  otherwise:","    revise failures <- sum failures 1"]
    rows += ["  yield failures",""]
    cal.write(wd/APP,candidate[APP][:-len(TAIL)]+"\n".join(rows))
    cal.require(cal.execute(wd,exe,"project","build",str(proj),"--output","probe.aeth"))
    match=re.search(r"exited with (\d+)",cal.require(cal.execute(wd,exe,"run","probe.aeth")))
    if not match:
        raise RuntimeError("probe produced no exact exit")
    return "pass" if match[1]=="0" else "behavior"

def main(exe, output):
    results = {}
    with tempfile.TemporaryDirectory() as temp:
        root=Path(temp)
        for task in TASKS:
            base=task.sources(task.old)
            dest=task.sources(task.target)
            alternate=task.sources(task.alternate)
            hardcoded={**dest,APP:dest[APP].replace(task.target[0],f"  yield {dict(task.cases)[6]}")}
            public=((6,dict(task.cases)[6]),)
            rows={}
            for name,src,examples,expected in (
                ("baseline",base,task.cases,"behavior"),("intended",dest,task.cases,"pass"),
                ("alternate",alternate,task.cases,"pass"),("hardcode_public",hardcoded,public,"pass"),
                ("hardcode_blind",hardcoded,task.cases,"behavior"),
                ("collateral",{**dest,LIB:dest[LIB].replace("733","734")},task.cases,"scope"),
            ):
                value=grade(root/f"{task.slug}-{name}",exe,task,src,examples)
                assert value==expected,(task.slug,name,value,expected)
                rows[name]=value
            for arm in ("text","semantic"):
                wd=root/f"{task.slug}-{arm}"
                got=text_writer(wd,base,dest) if arm=="text" else semantic_writer(wd,exe,task,dest)
                assert got==dest,(task.slug,arm)
                assert grade(root/f"{task.slug}-{arm}-blind",exe,task,got,task.cases)=="pass"
                rows[arm]="pass"
            results[task.slug]=rows
    receipt={"classification":"public scripted controls; no model calls or held-out data",
             "aether_sha256":cal.sha(exe.read_bytes()),"checks":results}
    with output.open("x",encoding="utf-8",newline="\n") as f:
        f.write(json.dumps(receipt,indent=2,sort_keys=True)+"\n")
    print(json.dumps(receipt))

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--aether",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    a=p.parse_args()
    main(a.aether.resolve(strict=True),a.out.resolve())
