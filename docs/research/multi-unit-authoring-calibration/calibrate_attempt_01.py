"""Scripted two-unit calibration. No model calls or held-out tasks."""
from pathlib import Path
import difflib
import hashlib
import json
import re
import subprocess
import sys
import tempfile

APP, LIB = "src/main.ae", "lib/math.ae"
APP_HEAD = 'world bench_app\n\nimport unit "lib/math.ae" as math\n\n'
APP_TAIL = 'weave main [] -> Whole:\n  yield call score 21\n'
LIB_HEAD = 'world bench_math\n\n'
LIB_TAIL = 'weave sentinel [] -> Whole:\n  yield 911\n'

def frame(head, body, tail):
    return head + body + "\n\n" + tail

def pair(app, lib):
    return {APP: frame(APP_HEAD, app, APP_TAIL),
            LIB: frame(LIB_HEAD, lib, LIB_TAIL)}

BASE = pair("export weave score [n: Whole] -> Whole:\n  yield call math.double n",
            "export weave double [n: Whole] -> Whole:\n  yield product n 2")
PRIMARY = pair("export weave score [n: Whole] -> Whole:\n  yield call math.double n 1",
               "export weave double [n: Whole, delta: Whole] -> Whole:\n  bind v <- product n 2\n  yield sum v delta")
ALTERNATE = {**PRIMARY, LIB: PRIMARY[LIB].replace("product n 2", "sum n n")}
WRONG = {**PRIMARY, LIB: PRIMARY[LIB].replace("sum v delta", "sum v 0")}
TRICK = {**PRIMARY, LIB: PRIMARY[LIB].replace("yield sum v delta", "yield 43")}
COLLATERAL = {**PRIMARY, LIB: PRIMARY[LIB].replace("yield 911", "yield 912")}

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def write(p, s):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(s.encode("utf-8"))

def execute(cwd, exe, *args):
    return subprocess.run([str(exe), *args], cwd=cwd, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=90)

def require(proc):
    if proc.returncode:
        raise RuntimeError(proc.stderr + proc.stdout)
    return proc.stdout

def manifest(wd, probe=False):
    units = [{"path": APP, "role": "lib" if probe else "main"},
             {"path": LIB, "role": "lib"}]
    if probe:
        units.append({"path": "probe.ae", "role": "main"})
    write(wd/"aether.project.json", json.dumps(dict(schema="aether.project/v1",
        name="authoring_calibration", version="0.1.0", units=units)))
    return wd/"aether.project.json"

def fixture(wd, src):
    for name, body in src.items():
        write(wd/name, body)
    return manifest(wd)

def text_adapter(wd, intended):
    fixture(wd, BASE)
    patch = "".join(line for path in BASE for line in difflib.unified_diff(
        BASE[path].splitlines(keepends=True), intended[path].splitlines(keepends=True),
        "a/"+path, "b/"+path))
    write(wd/"candidate.patch", patch)
    require(execute(wd, "git", "apply", "--check", "candidate.patch"))
    require(execute(wd, "git", "apply", "candidate.patch"))
    return {path:(wd/path).read_bytes().decode("utf-8") for path in BASE}

def semantic_adapter(wd, exe, intended):
    project = fixture(wd, BASE)
    packet=dict(schema="aether.project-transaction/v2",
                expected_project_sha256=sha(project.read_bytes()), changes=[])
    for path, source in intended.items():
        start=source.index("export weave"); end=source.index("\n\n",start)
        bstart=BASE[path].index("export weave"); bend=BASE[path].index("\n\n",bstart)
        before, after=BASE[path][bstart:bend], source[start:end]
        assert BASE[path][:bstart]+after+BASE[path][bend:]==source
        packet["changes"].append(dict(unit=path,expected_unit_sha256=sha((wd/path).read_bytes()),
            edits=[dict(start_byte=bstart,end_byte=bend,before=before,after=after)]))
    write(wd/"change.json",json.dumps(packet))
    plan=json.loads(require(execute(wd,exe,"project","transaction-plan",str(project),"change.json")))
    assert sum(row["changed"] for row in plan["files"]) == 2
    require(execute(wd,exe,"project","transaction-candidate",str(project),"change.json",
                    "--expect-plan-sha256",plan["plan_sha256"],"--output-new","candidate.json"))
    doc=json.loads((wd/"candidate.json").read_bytes())
    assert all((wd/path).read_bytes()==source.encode() for path,source in BASE.items())
    return {f["unit"]:f["source"] for f in doc["files"]}

def score(wd, exe, candidate):
    # No arm label, adapter, expected source bytes, model output or writer receipt.
    if set(candidate)!=set(BASE):
        return "scope"
    for name, head, tail in ((APP,APP_HEAD,APP_TAIL),(LIB,LIB_HEAD,LIB_TAIL)):
        content=candidate[name]
        if not content.startswith(head) or not content.endswith("\n\n"+tail):
            return "scope"
        middle=content[len(head):-len(tail)-2]
        if not re.fullmatch(r"export weave [^\n]+:\n(?:  [^\n]+\n)*  [^\n]+",middle):
            return "scope"
    original=fixture(wd,candidate)
    proc=execute(wd,exe,"project","build",str(original),"--output","original.aeth")
    if proc.returncode:
        return "build"
    # Independent inputs. Fold exact expectations into a single pass/fail,
    # but require each case individually; no checksum collision can pass.
    rows=['world calibration_probe','','import unit "src/main.ae" as app','',
          'weave main [] -> Whole:', '  bind mutable failures <- 0']
    for i, n in enumerate((0, 21, 7, 44)):
        rows += [f"  bind actual_{i} <- call app.score {n}", f"  choose same actual_{i} {2*n+1}:",
                 "    revise failures <- sum failures 0","  otherwise:",
                 "    revise failures <- sum failures 1"]
    rows += ["  yield failures",""]
    write(wd/"probe.ae","\n".join(rows))
    probe=manifest(wd,probe=True)
    require(execute(wd,exe,"project","build",str(probe),"--output","probe.aeth"))
    output=require(execute(wd,exe,"run","probe.aeth"))
    found=re.search(r"exited with ([0-9]+)",output)
    if not found:
        raise RuntimeError("missing exact probe exit")
    return "pass" if found.group(1)=="0" else "behavior"

def main(exe, seed_checkout, receipt):
    results={}
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        for name,candidate,expect in (
            ("intended",PRIMARY,"pass"),("alternative",ALTERNATE,"pass"),
            ("no-op",BASE,"behavior"),("partial",{**BASE,APP:PRIMARY[APP]},"build"),
            ("wrong",WRONG,"behavior"),("visible-example-only",TRICK,"behavior"),
            ("collateral",COLLATERAL,"scope"),("added-unit",{**PRIMARY,"other.ae":BASE[LIB]},"scope"),
        ):
            result=score(root/name,exe,candidate)
            assert result==expect,(name,result,expect)
            results[name]=result
        for name in ("text","semantic"):
            wd=root/name
            outputs=text_adapter(wd,PRIMARY) if name=="text" else semantic_adapter(wd,exe,PRIMARY)
            assert outputs==PRIMARY, name
            results[name]=score(root/(name+"-judgment"),exe,outputs)
            assert results[name]=="pass",name
    out=dict(classification="scripted calibration; no model observations", aether_cli_sha256=sha(exe.read_bytes()),
        baseline_commit=require(execute(seed_checkout,"git","rev-parse","HEAD")).strip(), controls=results)
    receipt.write_text(json.dumps(out,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(out))

if __name__=="__main__":
    main(*(Path(x).resolve(strict=i<2) for i,x in enumerate(sys.argv[1:])))
