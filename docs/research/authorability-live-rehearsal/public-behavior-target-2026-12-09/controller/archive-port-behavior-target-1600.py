from pathlib import Path
import base64,hashlib,json,re,sys,zipfile
root,w=map(Path,sys.argv[1:])
groups={"setup-rejected":root/"port-behavior-target-1600-A","a":root/"port-behavior-target-1600-final-A","b":root/"port-behavior-target-1600-final-B"}
outcomes={k:json.loads((groups[k]/"outcome.json").read_bytes()) for k in ("a","b")}
assert all(set(d["results"])=={"text","semantic"} for d in outcomes.values())
assert not list(groups["setup-rejected"].glob("*.request.json"))
files=sorted((g,p) for g,d in groups.items() for p in d.rglob("*") if p.is_file())
files += [("controller",root/f) for f in ("port-behavior-target-1600.py","port-behavior-target-1600-reconciled.py","archive-port-behavior-target-1600.py","port-behavior-target-1600-setup-error.txt")]
def sha(b):return hashlib.sha256(b).hexdigest()
archive=root/"port-behavior-target-1600-archive.zip"
with zipfile.ZipFile(archive,"x",compression=zipfile.ZIP_DEFLATED) as z:
    for _,p in files:z.write(p,p.relative_to(root))
with zipfile.ZipFile(archive) as z:
    assert z.testzip() is None
    assert len(z.infolist())==len(files) and all(z.read(p.relative_to(root).as_posix())==p.read_bytes() for _,p in files)
d=w/"docs/research/authorability-live-rehearsal/public-behavior-target-2026-12-09"
d.mkdir()
entries=[]
for g,p in files:
    b=p.read_bytes()
    e={"raw_file":p.relative_to(root).as_posix(),"raw_sha256":sha(b),"bytes":len(b)}
    if g=="controller" or p.parent==groups[g]:
        data=b
        for x,label in ((str(root),b"<study-root>"),(str(root.parent.parent.parent),b"<profile>")):
            for form in (x,x.replace("\\","\\\\"),x.replace("\\","/")):data=data.replace(form.encode(),label)
        data=re.sub(rb"aether-local-auth-[A-Za-z0-9_]+",b"<ephemeral-dir>",data).replace(b"\r\n",b"\n")
        assert root.parent.parent.parent.name.lower().encode() not in data.lower() and p.suffix!=".aeth",p
        name=f"{g}/{p.name}"
        if p.suffix==".diff":
            e["decoded_sha256"]=sha(data);name+=".base64";data=base64.b64encode(data)+b"\n"
        target=d/name;target.parent.mkdir(exist_ok=True);target.write_bytes(data)
        e.update(file=name,stored_sha256=sha(data))
    entries.append(e)
index=dict(scope="public constrained behavior-and-line targeting rehearsal",raw_archive_sha256=sha(archive.read_bytes()),entries=entries)
(d/"archive-index.json").write_bytes(json.dumps(index,indent=2).encode()+b"\n")
table=[]
for k,run in outcomes.items():
    for arm,x in run["results"].items():
        uses=[u for u in x["metrics"] if u is not None]
        p=sum(u["prompt_tokens"] for u in uses)
        c=sum(u["completion_tokens"] for u in uses)
        table.append(f"| {k.upper()} | {arm} | {x['state']} | {p} | {c} | {x.get('proposed',{})} |")
doc="""# Local behavior and source-target rehearsal

This is an exploratory rehearsal on exposed source, not a held-out effectiveness result. Both tasks reuse the same source and differ only in behavioral targets, so they are not independent samples. The order is semantic/text for A and text/semantic for B. The model reads both units, infers the required operands from two requested behaviors, and selects their physical line numbers. The schema constrains the answer shape, not the target lines or operands. Each arm gets three actions, up to 96 completion tokens and 60 seconds per response, with no corrective retries. The controller routes valid choices mechanically to Git or Aether; there is no unrestricted patch authoring. The oracle checks the built program and calls delta at a different input than the task example. All model calls stayed on authenticated loopback; no API spend.

| Task | Writer | Outcome | Prompt tokens | Completion tokens | Recorded proposal |
| --- | --- | --- | ---: | ---: | --- |
"""+ "\n".join(table)+"""

The initial A calibration was stopped before inference: the authored entry operand already matched the baseline, so an intended partial negative passed both checks. The original controls and failure are retained under setup-rejected. Before any inference we changed the required entry result, rechecked exact pass/fail vectors, then froze both actual tasks. The final controls reject unchanged behavior and the one-file edit, accepting the authored two-file alternative. Actual exchanges and phase receipts are included. The index records originals by digest, including regenerated project files and binaries not duplicated in Git. Profile and ephemeral paths are redacted; diff bytes are preserved as base64 after newline normalization.

These runs cannot establish a workflow advantage: same exposed source, shared navigation and constrained edits, two target variants, same model, no independent held-out sampling.
"""
(d/"README.md").write_text(doc,encoding="utf-8",newline="\n")
print("RAW",len(entries),"GIT_REPRESENTATIONS",sum("file" in e for e in entries),"SHA",index["raw_archive_sha256"])
print(json.dumps(outcomes))
