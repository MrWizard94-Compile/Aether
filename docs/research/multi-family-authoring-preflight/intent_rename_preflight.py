"""Authored preflight for intent-based rename versus coordinated text editing."""
import argparse
import difflib
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

MAIN="showcases/arena_inventory/main.ae"
STOCK="showcases/arena_inventory/stock.ae"
DECOY="showcases/arena_inventory/audit.ae"
MANIFEST="arena-inventory.project.json"
OLD="quantity"
NEW="parse_slot_quantity"
CASES=(("2 4",7),("0 0",1),("9 1",11),("x 2",-5))


def sha(b):
    return hashlib.sha256(b).hexdigest()


def write(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(data if isinstance(data,bytes) else data.encode())


def checked(condition,reason):
    if not condition:
        raise ValueError(reason)


def cli(wd,*cmd,good=True):
    p=subprocess.run([str(x) for x in cmd],cwd=wd,text=True,capture_output=True,check=False,timeout=120)
    checked((p.returncode==0)==good,f"unexpected exit {p.returncode}: {p.stderr}")
    return p.stdout,p.stderr


def fixture(repo,dest):
    original={k:(repo/k).read_bytes().decode().replace("\r\n","\n") for k in (MAIN,STOCK)}
    text=original[MAIN]
    marker='import unit "'+STOCK+'" as stock'
    tail="            yield call stock.total left right\n"
    checked(text.count(marker)==text.count(tail)==1,"shipped application changed")
    original[MAIN]=text.replace(marker,marker+'\nimport unit "'+DECOY+'" as audit').replace(
        tail,"            bind check <- call audit.quantity 0\n"
             "            bind subtotal <- call stock.total left right\n"
             "            yield sum subtotal check\n")
    original[DECOY]="world audit\n\nexport weave quantity [n: Whole] -> Whole:\n  yield sum n 1\n"
    data=json.loads((repo/MANIFEST).read_bytes())
    data["units"].append({"path":DECOY,"role":"lib"})
    for k,v in original.items():
        write(dest/k,v)
    write(dest/MANIFEST,json.dumps(data,sort_keys=True)+"\n")
    return original


def snapshot(src,dest,sources,manifest=None):
    for key,value in sources.items():
        write(dest/key,value)
    write(dest/MANIFEST,manifest if manifest is not None else (src/MANIFEST).read_bytes())


def behavior(exe,folder):
    cli(folder,exe,"project","build",MANIFEST,"--output","compiled.aeth")
    actual=[]
    for v,expect in CASES:
        write(folder/"sandbox/inventory",v)
        out,_=cli(folder,exe,"run","compiled.aeth","--grant-read","sandbox")
        match=re.search(r" exited with (-?\d+)(?:\n|$)",out)
        checked(match is not None and int(match[1])==expect,"runtime behavior wrong")
        actual.append(int(match[1]))
    return actual


def preflight(repo,exe):
    with tempfile.TemporaryDirectory() as tmp:
        top=Path(tmp)
        base=top/"original"
        src=fixture(repo,base)
        cli(base,exe,"project","lock",MANIFEST,"--write")
        expected=dict(src)
        expected[MAIN]=src[MAIN].replace("call stock.quantity ","call stock.parse_slot_quantity ")
        expected[STOCK]=src[STOCK].replace("export weave quantity ","export weave parse_slot_quantity ")
        checked(expected[MAIN]!=src[MAIN] and expected[STOCK]!=src[STOCK],"no scoped rename")
        normal=top/"ordinary"
        snapshot(base,normal,src)
        diff="".join(line for k in sorted(src) for line in difflib.unified_diff(
            src[k].splitlines(keepends=True),expected[k].splitlines(keepends=True),"a/"+k,"b/"+k))
        write(normal/"change.diff",diff)
        cli(normal,"git","-c","core.autocrlf=false","apply","--check","change.diff")
        cli(normal,"git","-c","core.autocrlf=false","apply","change.diff")
        cli(normal,exe,"project","lock",MANIFEST,"--write")
        checked({k:(normal/k).read_bytes().decode() for k in src}==expected,"ordinary diff diverged")
        p,_=cli(base,exe,"project","rename-plan",MANIFEST,STOCK,OLD,NEW)
        plan=json.loads(p)
        wrong=Path("stale.json")
        cmd=(exe,"project","rename-candidate",MANIFEST,STOCK,OLD,NEW)
        cli(base,*cmd,"--expect-plan-sha256","0"*64,"--output-new",wrong,good=False)
        checked(not (base/wrong).exists(),"stale plan wrote candidate")
        cli(base,*cmd,"--expect-plan-sha256",plan["plan_sha256"],"--output-new","proposal.json")
        bundle=json.loads((base/"proposal.json").read_bytes())
        files={x["unit"]:x["source"] for x in bundle["files"]}
        checked(files==expected,"native intent differed from independent text target")
        checked({k:(base/k).read_bytes().decode() for k in src}==src,"native intent edited originals")
        sem=top/"semantic"
        checked(sha(bundle["manifest"].encode())==bundle["manifest_sha256"],"candidate manifest digest differs")
        snapshot(base,sem,files,bundle["manifest"])
        baseline=behavior(exe,base)
        ordinary=behavior(exe,normal)
        native=behavior(exe,sem)
        checked(sha((sem/"compiled.aeth").read_bytes())==bundle["candidate_aeth_sha256"],"native candidate artifact digest differs")
        checked((normal/"compiled.aeth").read_bytes()==(sem/"compiled.aeth").read_bytes(),
                "cross-arm artifact mismatch")
        naive={k:v.replace(OLD,NEW) for k,v in src.items()}
        naive_wd=top/"blind-global"
        snapshot(base,naive_wd,naive)
        cli(naive_wd,exe,"project","lock",MANIFEST,"--write")
        checked(behavior(exe,naive_wd)==baseline and naive[DECOY]!=expected[DECOY],
                "naive rename should build but fail integrity")
        return {"mode":"authored preflight only; no inference", "baseline":baseline,
                "ordinary":ordinary,"semantic":native,"stale_refused":True,
                "naive_global_replacement":"runtime pass, scope fail",
                "edited_files":{x["unit"]:len(x["edits"]) for x in plan["files"]},
                "plan_sha256":plan["plan_sha256"],
                "candidate_aeth_sha256":sha((sem/"compiled.aeth").read_bytes()),
                "sources":{k:sha(v.encode()) for k,v in src.items()}}


if __name__=="__main__":
    arg=argparse.ArgumentParser(description=__doc__)
    for key in ("repo","aether","out"):
        arg.add_argument("--"+key,type=Path,required=True)
    args=arg.parse_args()
    result=preflight(args.repo.resolve(strict=True),args.aether.resolve(strict=True))
    with args.out.open("x",encoding="utf-8",newline="\n") as out:
        out.write(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print(result)
