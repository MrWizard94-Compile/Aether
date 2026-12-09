from pathlib import Path
import hashlib,json,sys
d=Path(sys.argv[1])
pname="stdlib-crypto-graph.project.json";b=d/"baseline";partial=d/"partial";t=d/"text"
units=json.loads((b/pname).read_bytes())["units"]
test=next(u["path"] for u in units if u["role"]=="test")
assert [u["path"] for u in units if (partial/u["path"]).read_bytes()!=(t/u["path"]).read_bytes()]==[test]
assert (partial/test).read_bytes()==(b/test).read_bytes()
assert json.loads((d/"partial-lock.receipt.json").read_bytes())["code"]==0
bad=json.loads((d/"partial-test.receipt.json").read_bytes())
assert bad["code"]==1 and b'AE-PROJECT-004' in (d/"partial-test.stderr").read_bytes() and b'AE-SEED-017' in (d/"partial-test.stderr").read_bytes()
assert json.loads((d/"independent-record-audit.receipt.json").read_bytes())["code"]==0
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
plan=json.loads((d/"author-plan.stdout").read_bytes())
assert sha(d/"semantic.aeth")==sha(d/"text.aeth")==plan["candidate_aeth_sha256"]
assert sha(d/"semantic-execute.stdout")==sha(d/"text-execute.stdout")
hits=json.loads((d/"actual-text-hits.json").read_bytes());assert len(hits)==6 and len({x["unit"] for x in hits})==3
result={"published_baseline":"046acab0cb161dbc703ec2d9414bb1c63913f5e8","plan":plan["plan_sha256"],"authored_only":True,"matched_real_writers":{"artifact":sha(d/"semantic.aeth"),"stdout":sha(d/"semantic-execute.stdout")},"changed_units":sorted({h["unit"] for h in hits}),"hit_count":len(hits),"partial_exit":bad["code"],"partial_diagnostic":["AE-PROJECT-004","AE-SEED-017"],"reconciliation":"No rerun: exact affected unit control and stable error codes verified from original receipts. Earlier wrapper expected original symbol in compiler diagnostic."}
with (d/"summary.json").open("x",encoding="utf-8",newline="\n") as f:f.write(json.dumps(result,indent=2)+"\n")
print(json.dumps(result))
