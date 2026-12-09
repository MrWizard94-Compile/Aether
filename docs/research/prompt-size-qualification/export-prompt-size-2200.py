"""Archive all local size qualification attempts, including failures."""
from pathlib import Path
import hashlib,json,sys,zipfile
r,d,z=(Path(x).resolve() for x in sys.argv[1:])
live=r/'prompt-size-live-2200'
sha=lambda b:hashlib.sha256(b).hexdigest()
d.mkdir()
files={p.name:p.read_bytes() for p in live.iterdir() if p.is_file()}
files['prompt-size-2200.py']=(r/'prompt-size-2200.py').read_bytes()
files['export-prompt-size-2200.py']=Path(__file__).read_bytes()
freeze=json.loads(files['freeze.json']); results=json.loads(files['outcome.json'])['results']
assert set(results)==set(freeze['order']) and len(results)==4
for name in freeze['order']:
    assert sha(files[name+'-request.json'])==freeze['request_sha256'][name]
    assert json.loads(files[name+'-outcome.json'])==results[name]
    if results[name].get('status'):assert name+'-raw.json' in files
entries=[]
paths=sorted({s for p in (r,r.parents[2]) for s in (str(p),p.as_posix(),str(p).replace('\\','\\\\'))},
             key=len,reverse=True)
with zipfile.ZipFile(z,'x',compression=zipfile.ZIP_DEFLATED) as bundle:
    for name,raw in sorted(files.items()):
        bundle.writestr(name,raw)
        s=raw.decode()
        for p in paths:s=s.replace(p,'<LOCAL_WORKSPACE>')
        assert not any(p.casefold() in s.casefold() for p in paths)
        public=s.replace('\r\n','\n').encode()
        (d/name).write_bytes(public)
        entries.append({'name':name,'raw_sha256':sha(raw),'git_sha256':sha(public)})
with zipfile.ZipFile(z) as bundle:
    assert set(bundle.namelist())==set(files)
    assert all(sha(bundle.read(e['name']))==e['raw_sha256'] for e in entries)
report={'archive_sha256':sha(z.read_bytes()),'entries':entries}
(d/'archive-index.json').write_bytes((json.dumps(report,indent=2,sort_keys=True)+'\n').encode())
lines=['# Local prompt-size and structured reply qualification','',
'Historical Windows CPU transport check on December 9, 2026, after the',
'public signed-input text-arm timeout. This asks a known extraction question',
'and does not run an editor or behavioral benchmark. It is not evidence of',
'Aether effectiveness, a retry of the earlier edit, or a measured study budget.','',
'Both views contain the same marked statement and question. The full view also',
'contains the two real numbered public project sources from the earlier pilot.',
'All four turns use the same pinned local Granite and runner, same JSON schema,',
'seed, 64-token output cap, cache disabled, and 160-second socket limit, with',
'fixed order short/full/full/short. Requests were frozen before inference.',
'Bodies and failures are preserved; the authenticated local runner was torn down.','',
'| Request | Outcome | Prompt tokens | Reply tokens | Cached prompt tokens | Reply wall seconds |',
'| --- | --- | ---: | ---: | ---: | ---: |']
for name in freeze['order']:
    a=results[name]; u=a.get('usage',{})
    lines.append(f"| {name} | {a['state']} | {u.get('prompt_tokens','-')} | {u.get('completion_tokens','-')} | {u.get('prompt_tokens_details',{}).get('cached_tokens','-')} | {a['elapsed_ns']/1e9:.3f} |")
lines+=['','The result measures prompt-size and transport cost only under this simple,',
'short-answer workload. It does not justify changing the earlier signed-input',
'deadline after seeing the result. For future comparable runs, freeze input sizes,',
'maximum generation lengths and deadlines separately, rehearse on an unscored',
'fixture, and retain deadline failures in the denominator. No paid inference.',
'', '[Inputs and settings](freeze.json) · [terminal outcomes](outcome.json) · [archive index](archive-index.json)','']
(d/'README.md').write_bytes('\n'.join(lines).encode())
print(json.dumps({'archive_sha256':report['archive_sha256'],'originals':len(files),'results':results}))
