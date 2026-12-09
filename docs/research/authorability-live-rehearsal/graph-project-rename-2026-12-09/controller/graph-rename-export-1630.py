from pathlib import Path
import base64,hashlib,json,re,subprocess,sys,zipfile
root,w=map(Path,sys.argv[1:])
pre=root/"graph-rename-preflight-1630";live=root/"graph-rename-live-1630"
control=json.loads((pre/"summary.json").read_bytes())
result=json.loads((live/"outcome.json").read_bytes())["results"]
assert set(result)=={"text","semantic"}
def sha(b):return hashlib.sha256(b).hexdigest()
allfiles=sorted([(tag,p) for tag,d in (("authored",pre),("local",live)) for p in d.rglob("*") if p.is_file()])
allfiles.extend(("controller",root/name) for name in ("graph-rename-preflight-1630.py","graph-rename-reconcile-1630.py","graph-rename-finalize-controls-1630.py","graph-rename-live-1630.py","graph-rename-export-1630.py"))
archive=root/"graph-rename-study-1630.zip"
with zipfile.ZipFile(archive,"x",compression=zipfile.ZIP_DEFLATED) as z:
    for _,p in allfiles:z.write(p,p.relative_to(root))
with zipfile.ZipFile(archive) as z:
    assert z.testzip() is None and len(z.infolist())==len(allfiles)
    assert all(z.read(p.relative_to(root).as_posix())==p.read_bytes() for _,p in allfiles)
d=w/"docs/research/authorability-live-rehearsal/graph-project-rename-2026-12-09";d.mkdir()
entries=[]
for tag,p in allfiles:
    b=p.read_bytes();row={"raw":p.relative_to(root).as_posix(),"raw_sha256":sha(b),"bytes":len(b)}
    if (p.parent in (pre,live) or tag=="controller") and p.suffix!=".aeth":
        data=b
        for src,label in ((str(root),b"<study-root>"),(str(root.parent.parent.parent),b"<profile>")):
            for form in (src,src.replace("\\","/"),src.replace("\\","\\\\")):
                data=data.replace(form.encode(),label)
        data=re.sub(rb"aether-local-auth-[A-Za-z0-9_]+",b"<ephemeral-dir>",data).replace(b"\r\n",b"\n")
        assert root.parent.parent.parent.name.lower().encode() not in data.lower(),p
        if p.suffix in (".py",".txt"):
            data=data.removeprefix(b"\xef\xbb\xbf")
            if data:data=data.rstrip(b"\n")+b"\n"
        rel=f"{tag}/{p.name}"
        if p.suffix==".diff":
            row["decoded_sha256"]=sha(data);data=base64.b64encode(data)+b"\n";rel+=".base64"
        file=d/rel;file.parent.mkdir(exist_ok=True);file.write_bytes(data)
        row.update(file=rel,stored_sha256=sha(data))
    entries.append(row)
index={"scope":"one exposed repository graph rename calibration","raw_archive_sha256":sha(archive.read_bytes()),"entries":entries}
(d/"archive-index.json").write_text(json.dumps(index,indent=2)+"\n",encoding="utf-8",newline="\n")
lines=[]
for arm in ("text","semantic"):
    r=result[arm];m=r["metrics"]
    vals=(len(m),sum(x["usage"]["prompt_tokens"] for x in m),sum(x["usage"]["completion_tokens"] for x in m),sum(x["elapsed_ns"] for x in m)/1e9)
    lines.append(f"| {arm} | {r['state']} | {vals[0]} | {vals[1]} | {vals[2]} | {vals[3]:.3f} |")
doc="""# Local refactor on Aether's shipped graph library

This exploratory comparison uses the exact same six-unit graph project
from accepted main for both arms. The requested change renames the exported
topological-order function, preserving behavior and updating the shipped
main and test callers. The two workflows differ in what the model
sees and approves after selecting the export: exact text search hits
and chosen occurrence slots for Git, or a report from Aether's
digest-bound project rename plan for the semantic writer. The host
mechanically turns selected text occurrences into a Git diff or
materializes the approved Aether plan. The model does not supply
arbitrary patches, commands, or code. These are two steps with the same
call, token and wall-time limits, no corrective retries, on one known
public task in fixed text-first order.

| Workflow | Outcome | Model replies | Prompt tokens | Completion tokens | Summed model reply time (s) |
| --- | --- | ---: | ---: | ---: | ---: |
"""+ "\n".join(lines) + """

Before inference, authored controls exercised both real writers. Six
occurrences in three units changed, and both output trees had identical
source bytes, executable artifact and main output. The shipped test
passed in both; a partial edit omitting the test caller was rejected. The initial script expected the missing symbol in the message; the stable seed refusal was reconciled from the original receipts without rerunning the control.
A separate independent audit reproduced the candidate bytecode from the
bundle, including the declared test entry. The first audit correctly refused the graph record table under the primitive profile; both attempted audits and the record-values-only reconciliation are retained. In the live run, a separate
source scorer compared all six candidate units with the exact prevalidated
tree; this was not a fresh behavior run for a byte-identical candidate.
The full [archive index](archive-index.json) includes the locally executed
authored controls, model exchanges, pins, timings, and writer outcomes.
Auth credentials were not retained, paths were redacted, and duplicated
compiled artifacts remain indexed by raw digest.

The table is model time only. Creating the authored semantic plan took about 70 seconds on this computer, and applying it required compiler checks again. Git applied a small diff quickly; its separately validated path still built and ran the project tests. The runner did not measure balanced end-to-end wall time, including plan generation, so the smaller model context is not evidence of lower total latency.

No hosted inference or API spend. One already exposed fixture, two
constrained actions per arm, no independent tasks or second model, and
no claim about general correctness, efficiency or intelligence.
"""
(d/"README.md").write_text(doc,encoding="utf-8",newline="\n")
print("RAW",len(entries),"PUBLIC",sum("file" in e for e in entries),"ARCHIVE",index["raw_archive_sha256"])
print("GRADES",result)
