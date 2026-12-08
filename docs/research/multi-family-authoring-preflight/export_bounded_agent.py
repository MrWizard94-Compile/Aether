"""Validate and archive the tool-operated public run, including failed turns."""
from pathlib import Path
import re
import sys
import export_whole_units as archive
import run_bounded_agent as runner

def verified_request(path, expected):
    # The evidence writer sorts object keys; live tool replies did not.
    # The original request remains archived byte-for-byte after path redaction.
    seen=archive.read(path)
    for left,right in zip(seen["messages"],expected["messages"],strict=True):
        if (left["role"]==right["role"]=="user" and
                left["content"].startswith("Tool response: ") and right["content"].startswith("Tool response: ")):
            prefix,suffix="Tool response: ","\nGive the next tool action."
            assert left["content"].endswith(suffix) and right["content"].endswith(suffix)
            assert runner.json.loads(left["content"][len(prefix):-len(suffix)])==runner.json.loads(
                right["content"][len(prefix):-len(suffix)])
            left["content"]=right["content"]
    assert seen==expected



def main(live,dest):
    freeze=archive.read(live/"freeze.json")
    rows=archive.read(live/"results.json")
    arms=[a["arm"] for a in freeze["allocation"]]
    assert tuple(arms)==runner.ORDER and arms==[r["arm"] for r in rows]
    assert freeze["action_limit"]==runner.b.CAP
    originals={"freeze.json","results.json"}
    for index,(row,slot) in enumerate(zip(rows,freeze["allocation"]),1):
        arm=row["arm"]
        prefix=f"{index:02d}-{arm}/"
        folder=live/prefix
        assert row==archive.read(folder/"result.json") and row["seed"]==runner.SEED
        originals.update(prefix+x for x in ("result.json","runtime.log"))
        msg=runner.messages(arm)
        assert slot["first_request"]==runner.request(arm,msg,1)
        assert len(row["turns"])<=freeze["action_limit"]
        for step,turn in enumerate(row["turns"],1):
            assert turn["step"]==step
            stem=f"{step:02d}"
            names=[f"{stem}-{k}.json" for k in ("request","response","tool")]
            request,response,tool=(folder/name for name in names)
            verified_request(request,runner.request(arm,msg,step))
            reply=archive.read(response)
            assert turn["usage"]==reply.get("usage")
            originals.update(prefix+x for x in names[:2])
            if not tool.exists():
                assert row["outcome"]=="runtime_error" and step==len(row["turns"])
                break
            feedback=archive.read(tool)
            originals.add(prefix+names[2])
            assert set(feedback)<={"status","result","start","lines","candidate_present"}
            assert set(feedback.get("result",{}) if isinstance(feedback.get("result"),dict) else {})<={
                "rows","truncated","weaves","entry_calls","unit","unitSha256","line","source"}
            raw=reply["choices"][0]["message"].get("content") or ""
            msg=msg+[{"role":"assistant","content":raw},{"role":"user","content":
                "Tool response: "+runner.json.dumps(feedback,separators=(",",":"))+"\nGive the next tool action."}]
        if row["outcome"]=="runtime_error":
            # A transport outage can leave an attempted request without a response.
            last=f"{len(row['turns'])+1:02d}-request.json"
            if (folder/last).exists():
                verified_request(folder/last,runner.request(arm,msg,len(row["turns"])+1))
                originals.add(prefix+last)
        if (folder/"candidate.json").exists():
            originals.add(prefix+"candidate.json")
        if row["outcome"]!="runtime_error":
            assert row["termination"] in ("finish","cap") and row["turns"]
    src=dest.parent
    source_paths=[*src.glob("*.py"),src.parent/"authorability-live-rehearsal/rehearse_slots_7b.py",
                  src.parent/"multi-unit-authoring-calibration/calibrate.py"]
    hash_by_name={p.name:archive.sha(p.read_bytes()) for p in source_paths}
    assert all(hash_by_name[k]==v for k,v in freeze["sources"].items())
    files=sorted(x for x in live.rglob("*") if x.is_file())
    assert {x.relative_to(live).as_posix() for x in files}==originals
    # Validate every source and prospective published blob before creating output.
    prepared=[]
    for file in files:
        raw=out=file.read_bytes()
        for prefix in (str(live.parent),str(Path.home())):
            out=out.replace(prefix.encode(),b"<WORKSTATION>")
            out=out.replace(runner.json.dumps(prefix)[1:-1].encode(),b"<WORKSTATION>")
        if re.search(rb"[A-Za-z]:\\+Users\\+|gh[pousr]_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{20,}|-----BEGIN .*PRIVATE KEY",out,re.I):
            raise ValueError("unreviewed sensitive value in "+file.name)
        path=file.relative_to(live)
        prepared.append((path,out,{"path":path.as_posix(),"size_bytes":len(out),
            "sha256":archive.sha(out),"original_sha256":archive.sha(raw),"redacted":out!=raw}))
    dest.mkdir()
    for path,out,_ in prepared:
        target=dest/path
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(out)
    runner.rt.put(dest/"artifact-manifest.json",[row for _,_,row in prepared])
    (dest/".gitattributes").write_bytes(b"*.json -text -whitespace\n*.log -text -whitespace\n")
    print(len(prepared),[(r["arm"],r["outcome"],len(r["turns"])) for r in rows])

if __name__=="__main__":
    main(*(Path(s).resolve() for s in sys.argv[1:]))
