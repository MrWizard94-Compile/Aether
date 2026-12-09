from pathlib import Path
import hashlib,json,shutil,subprocess,sys,time
root,w,out=map(Path,sys.argv[1:])
pname="stdlib-crypto-graph.project.json"
cli=root/"workspace-edit-1230-cargo/debug/aether.exe"
def sha(b):return hashlib.sha256(b).hexdigest()
def rec(name,b):
    with (out/name).open("xb") as f:f.write(b if isinstance(b,bytes) else (json.dumps(b,sort_keys=True,indent=2)+"\n").encode())
def run(n,tree,args,expected=0):
    start=time.monotonic()
    p=subprocess.run(args,cwd=tree,capture_output=True,timeout=240)
    rec(n+".stdout",p.stdout);rec(n+".stderr",p.stderr);rec(n+".receipt.json",{"code":p.returncode,"elapsed_s":time.monotonic()-start})
    assert expected is None or p.returncode==expected,(n,p.returncode,p.stderr)
    return p
prior=(out/"independent-audit.stderr").read_bytes()
assert b"record table is outside the enabled profile" in prior
rec("profile-reconciliation.json",{"initial":"primitive profile refused record table","declared":"record values only; no text-input grant; no authoring or model rerun"})
plan=json.loads((out/"author-plan.stdout").read_bytes())
bundle_path=out/"author-semantic.json";bundle=json.loads(bundle_path.read_bytes())
audit=w/"tools/stage0/audit_rename_candidate.py"
base=out/"baseline"
run("independent-record-audit",base,[sys.executable,"-E","-s","-B",audit,bundle_path,"--expect-plan-sha256",plan["plan_sha256"],"--expect-bundle-sha256",sha(bundle_path.read_bytes()),"--record-values"])
negative=out/"partial";shutil.copytree(out/"text",negative)
manifest=json.loads((base/pname).read_bytes())
test=next(u["path"] for u in manifest["units"] if u["role"]=="test")
(negative/test).write_bytes((base/test).read_bytes())
run("partial-lock",negative,[cli,"project","lock",pname,"--write"])
bad=run("partial-test",negative,[cli,"project","test",pname],None)
assert bad.returncode and plan["from"].encode() in bad.stdout+bad.stderr,(bad.returncode,bad.stdout,bad.stderr)
hits=json.loads((out/"actual-text-hits.json").read_bytes())
assert len(hits)==6 and len({x["unit"] for x in hits})==3
artifact=(out/"semantic.aeth").read_bytes();behavior=(out/"semantic-execute.stdout").read_bytes()
assert artifact==(out/"text.aeth").read_bytes() and behavior==(out/"text-execute.stdout").read_bytes()
assert sha(artifact)==bundle["candidate_aeth_sha256"]
rec("summary.json",{"published_baseline":"046acab0cb161dbc703ec2d9414bb1c63913f5e8","plan":plan["plan_sha256"],"authored_only":True,"matched_real_writers":{"artifact":sha(artifact),"stdout":sha(behavior)},"changed_units":sorted({h["unit"] for h in hits}),"hit_count":len(hits),"partial_exit":bad.returncode})
print((out/"summary.json").read_text(encoding="utf-8"))
