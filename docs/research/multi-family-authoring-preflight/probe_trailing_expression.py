"""Reproduce the public model pilot's silent trailing-expression discrepancy."""
from pathlib import Path
import argparse
import json
import tempfile
import scoped_agent_tools as s

EXPRESSIONS={
    "prefix":"difference used 2",
    "infix":"used - 2",
    "plain":"used",
    "trailing_words":"used nonsense 2",
}

def observe(command):
    first_error=next((row for row in command.stderr.splitlines() if "Aether failed" in row),"")
    diagnostic=first_error[first_error.find("Aether error"):] if "Aether error" in first_error else ("compiler rejection" if first_error else "")
    return {"accepted":command.returncode==0,"diagnostic":diagnostic}

def run(exe, emit):
    task=s.CLUSTERS[1].task
    cal=s.p.cal
    out={}
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        for key,expr in EXPRESSIONS.items():
            body=f"  bind mutable used <- n\n  revise used <- {expr}\n  yield used"
            files=task.sources(task.old)
            files[s.p.APP]=files[s.p.APP].replace("  yield call field.adjust n",body)
            case=root/key
            project=cal.fixture(case,files)
            artifact=case/"result.aeth"
            build=cal.execute(case,exe,"project","build",str(project),"--output",str(artifact))
            product=observe(build)
            if build.returncode==0:
                product["artifact_sha256"]=cal.sha(artifact.read_bytes())
                product["execution"]=cal.require(cal.execute(case,exe,"run",str(artifact))).strip()
            solo=case/"standalone.ae"
            cal.write(solo,"world probe\n\nweave main [] -> Whole:\n"+body.replace(
                "bind mutable used <- n","bind mutable used <- 6")+"\n")
            out[key]={"source_expression":expr,"catalog":product,
                "single":observe(cal.execute(case,exe,"check",str(solo))),
                "single_bootstrap":observe(cal.execute(case,exe,"check","--bootstrap",str(solo)))}
    for k in ("infix","trailing_words"):
        assert out[k]["catalog"]==out["plain"]["catalog"],out
    assert out["prefix"]["catalog"]["execution"].endswith("exited with 4"),out
    assert out["plain"]["catalog"]["execution"].endswith("exited with 6"),out
    data={"classification":"confirmed catalog correctness defect; not a new model run",
          "aether_sha256":cal.sha(exe.read_bytes()),"observations":out}
    with emit.open("x",encoding="utf-8",newline="\n") as f:
        f.write(json.dumps(data,indent=2,sort_keys=True)+"\n")
    print(json.dumps(data))

if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--aether",type=Path,required=True)
    cli.add_argument("--out",type=Path,required=True)
    args=cli.parse_args()
    run(args.aether.resolve(strict=True),args.out.resolve())
