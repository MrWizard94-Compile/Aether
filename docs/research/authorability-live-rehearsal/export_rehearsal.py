"""Export every rehearsal file with privacy and raw/published digest accounting."""
import hashlib
import json
from pathlib import Path
import re
import statistics
import sys

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def main(raw_root, dest):
    frozen=json.loads((raw_root/"freeze.json").read_bytes())
    summary=json.loads((raw_root/"results.json").read_bytes())
    assert len(summary)==len(frozen["order"])==4
    observed=[[r["arm"],r["seed"]] for r in summary]
    assert observed==frozen["order"]
    for i,(arm,seed) in enumerate(observed,1):
        folder=raw_root/f"{i}-{arm}"
        final=json.loads((folder/"result.json").read_bytes())
        assert final==summary[i-1] and (folder/"runtime.log").is_file()
        assert len(final["turns"])<=frozen["max_turns"]
        for row in final["turns"]:
            turn=row["turn"]
            response=json.loads((folder/f"{turn}-response.json").read_bytes())
            assert row["tokens"]==response.get("usage") and (folder/f"{turn}-request.json").is_file()
    dest.mkdir()
    rows=[]
    for p in sorted(raw_root.rglob("*")):
        if p.is_dir():
            continue
        assert p.is_file() and p.suffix in (".json",".log")
        raw=p.read_bytes()
        published=raw
        for prefix in (str(raw_root.parent),str(Path.home())):
            published=published.replace(prefix.encode(),b"<WORKSTATION>")
            escaped=json.dumps(prefix)[1:-1].encode()
            published=published.replace(escaped,b"<WORKSTATION>")
        if re.search(rb"[A-Za-z]:\\+Users\\+|gh[pousr]_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{20,}|-----BEGIN .*PRIVATE KEY",published,re.I):
            raise ValueError("Unreviewed sensitive value in "+p.name)
        rel=p.relative_to(raw_root)
        out=dest/rel
        out.parent.mkdir(parents=True,exist_ok=True)
        out.write_bytes(published)
        rows.append(dict(path=rel.as_posix(),size_bytes=len(published),sha256=sha(published),
                         original_sha256=sha(raw),redacted=(published!=raw)))
    (dest/"artifact-manifest.json").write_bytes((json.dumps(rows,indent=2,sort_keys=True)+"\n").encode())
    (dest/".gitattributes").write_bytes(b"*.json -text -whitespace\n*.log -text -whitespace\n")
    elapsed=[x["elapsed_seconds"] for x in summary]
    print(json.dumps({"outcomes":[(r["arm"],r["outcome"],r["elapsed_seconds"],len(r["turns"])) for r in summary],
        "elapsed_median_s":statistics.median(elapsed),"files":len(rows)}))

if __name__=="__main__":
    main(*(Path(s).resolve() for s in sys.argv[1:]))
