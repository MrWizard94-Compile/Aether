"""Independent synthetic transport and writer controls for the typed pilot exporter."""
import argparse
import json
from pathlib import Path
import tempfile

import export_typed_edit_pilot as archive


def capture(folder,exe):
    r=archive.r
    t=r.tools
    modules=[r,t,t.base,t.routes,t.full,t.p,t.p.cal,r.pinned,r.pinned.previous,r.pinned.previous.previous]
    paths=[Path(m.__file__) for m in modules]+[r.pinned.previous.previous.RUNTIME_SUPPORT]
    freeze={"sources":{p.name:r.rt.digest(p) for p in paths},
            "compiler_sha256":r.pinned.EXE,"model_sha256":r.pinned.MODEL,
            "runtime_sha256":r.pinned.SERVER,"tools_per_episode":t.CAP,
            "generation_tokens":r.TOKEN_LIMIT,"cold_slots":True,"allocation":[]}
    results=[]
    with tempfile.TemporaryDirectory() as taskdir:
        for slot,(i,arm,seed) in enumerate(r.ALLOC,1):
            f=t.FIXTURES[i]
            identity={"task":f.task.slug,"arm":arm,"seed":seed}
            name=f"{slot:02d}-{f.task.slug}-{arm}"
            directory=folder/name
            directory.mkdir()
            (directory/"runtime.log").write_bytes(b"Synthetic, no inference.\n")
            msg=r.prompt(f,arm)
            state=t.Session(Path(taskdir)/name,exe,f,arm)
            freeze["allocation"].append({**identity,"request":r.request(arm,msg,seed,1),
                                         "initial":f.task.sources(f.task.old),"evaluation":f.task.cases})
            receipt=[x[3] for x in state.regions().values()]
            edits=[{"region":x["region"],"snapshot":x["snapshot"],"rows":rows}
                   for x,rows in zip(receipt,f.plans[0])]
            actions=[{"action":"regions"},{"action":"submit","edits":edits},{"action":"finish"}]
            out={**identity,"turns":[]}
            for turn,action in enumerate(actions,1):
                stem=f"{turn:02d}"
                row={"step":turn}
                out["turns"].append(row)
                r.rt.put(directory/f"{stem}-request.json",r.request(arm,msg,seed,turn))
                if slot==2 and turn==2:
                    out.update(outcome="runtime_error",error_type="TimeoutError")
                    break
                raw=json.dumps(action)
                reply={"choices":[{"message":{"content":raw}}],"usage":{"total_tokens":10}}
                r.rt.put(directory/f"{stem}-response.json",reply)
                row["usage"]=reply["usage"]
                feedback=state.handle(raw)
                r.rt.put(directory/f"{stem}-tool.json",feedback)
                if feedback["status"]=="candidate_saved":
                    r.rt.put(directory/f"{stem}-candidate.json",state.candidate)
                msg=msg+[{"role":"assistant","content":raw},{"role":"user","content":
                    "Tool response: "+r.compact(feedback)+"\nGive the next action."}]
            else:
                out.update(termination="finish",outcome="pass")
                r.rt.put(directory/"candidate.json",state.candidate)
            results.append(out)
            r.rt.put(directory/"result.json",out)
    r.rt.put(folder/"freeze.json",freeze)
    r.rt.put(folder/"results.json",results)


def refusal(live,exe,label):
    try:
        archive.validate(live,exe)
    except ValueError as exc:
        if str(exc)!=label:
            raise
    else:
        raise AssertionError("expected refusal: "+label)


def test(exe):
    with tempfile.TemporaryDirectory() as tmp:
        live=Path(tmp)/"live"
        live.mkdir()
        capture(live,exe)
        files,results=archive.validate(live,exe)
        assert len(files)==47 and [x["outcome"] for x in results]==["pass","runtime_error","pass","pass"]
        # A valid-format edit is not evidence unless the archived candidate exactly matches the writer.
        file=next(live.rglob("02-candidate.json"))
        original=file.read_bytes()
        file.write_text("{}")
        refusal(live,exe,"saved candidate differs")
        file.write_bytes(original)
        (live/"unindexed.txt").write_text("must not disappear")
        refusal(live,exe,"unaccounted live files")
    print("PASS: matched writer candidates, incomplete transport, forged candidate and unaccounted file")


if __name__=="__main__":
    command=argparse.ArgumentParser(description=__doc__)
    command.add_argument("--aether",type=Path,required=True)
    test(command.parse_args().aether.resolve(strict=True))
