"""Compare product workspace build with the independent Ledger calibration."""
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile


def sha(data):
    return hashlib.sha256(data).hexdigest()


def saved(root, name, data):
    (root/name).write_text(json.dumps(data,indent=2,sort_keys=True)+"\n",encoding="utf-8",newline="\n")


def module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    output = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(output)
    return output


def cli(exe, work, args):
    out = subprocess.run([str(exe),*args],cwd=work,capture_output=True,encoding="utf-8",timeout=150)
    return dict(code=out.returncode,stdout=out.stdout,stderr=out.stderr)


def case(v, c, exe, work, trial, archive, *, core=None, route=False, api=False):
    work.mkdir()
    units={p:c.baseline(v,c.PROJECT+"/"+p).decode() for p in c.SCOPED}
    if core is not None:
        units[c.SCOPED[0]]+=core
    if route:
        units[c.SCOPED[1]]=units[c.SCOPED[1]].replace(c.OLD_LINE,c.SEALED_LINE)
    for k, src in units.items():
        p=work/k
        p.parent.mkdir(exist_ok=True)
        p.write_text(src,encoding="utf-8",newline="\n")
    for n, libs in (("core",["digest.ae"]),("engine",["pipeline.ae"]),("app",[])):
        package=work/n
        package.mkdir(exist_ok=True)
        initial=c.main_source(api=api) if n=="app" else f"world ledger_{n}_demo\n\nweave main [] -> Whole:\n  yield 0\n"
        (package/"main.ae").write_text(initial,encoding="utf-8",newline="\n")
        saved(package,"aether.project.json",dict(schema="aether.project/v1",name="ledger_"+n,version="0.1.0",
            units=[dict(path="main.ae",role="main"),*[dict(path=k,role="lib") for k in libs]]))
    saved(work,"aether.workspace.json",dict(schema="aether.workspace/v1",name="ledger_qualification",version="0.1.0",packages=[
        dict(name="core",path="core"),dict(name="engine",path="engine",depends_on=["core"]),
        dict(name="app",path="app",depends_on=["core","engine"])]))
    result={"case":trial,"catalog_sha256":sha(c.catalog(units,api=api))}
    build=cli(exe,work,["workspace","build","aether.workspace.json","--package","app","--output","result.aeth"])
    result["build"]=build
    if build["code"]==0:
        result["artifact_sha256"]=sha((work/"result.aeth").read_bytes())
        execution=cli(exe,work,["run","result.aeth"])
        result["run"]=execution
        mark=re.search(r"exited with (-?\d+)\b",execution["stdout"])
        result["checks"]=int(mark[1]) if mark else None
    saved(archive,trial+".json",result)
    print(json.dumps(result,sort_keys=True),flush=True)
    return result


def main():
    v, exe, out = (Path(i).resolve() for i in sys.argv[1:])
    fixture=v/"docs/research/cross-package-ledger-calibration"
    source=fixture/"ledger_budget_controls.py"
    c=module(source,"ledger_positive")
    rejects = json.loads((fixture/"setup-failures.json").read_bytes())
    branch=next(x for x in rejects if x["attempt"]=="join")
    ref=json.loads((fixture/"receipt.json").read_bytes())
    executable_sha256=sha(exe.read_bytes())
    assert executable_sha256=="db8c5a1aa75a8975dfed7f58f33b7afdd0daea9799fc23472e877f7c2c2082bb"
    out.mkdir()
    with tempfile.TemporaryDirectory() as temporary:
        tmp=Path(temporary)
        checkout=tmp/"draft"
        checkout.mkdir()
        reconstruct=checkout/source.name
        reconstruct.write_bytes(source.read_bytes().replace(b"\r\n", b"\n"))
        subprocess.run(["git","-c","core.autocrlf=false","apply","-"],cwd=checkout,input=branch["script_patch_from_final"].encode(),check=True)
        assert sha(reconstruct.read_bytes())==branch["draft_sha256"]
        rejected=module(reconstruct,"ledger_previous")
        rows=[
            case(v,c,exe,tmp/"baseline","unchanged",out),
            case(v,c,exe,tmp/"a","intended_a",out,core=c.CORE_A,route=True,api=True),
            case(v,c,exe,tmp/"b","equivalent_b",out,core=c.CORE_B,route=True,api=True),
            case(v,c,exe,tmp/"join","branch_local_draft",out,core=rejected.CORE_A,route=True,api=True),
        ]
    comparison={}
    for row in rows[:3]:
        other=ref["variants"][row["case"]]
        comparison[row["case"]]=dict(
            same_catalog=row["catalog_sha256"]==other["catalog_sha256"],
            same_artifact=row.get("artifact_sha256")==other["artifact_sha256"],
            same_checks=row.get("checks")==other["checks"],
        )
    saved(out,"result.json",dict(executable_sha256=executable_sha256,
                                comparison=comparison,original_branch_source_sha256=branch["draft_sha256"],
                                rows=rows))


if __name__=="__main__":
    main()
