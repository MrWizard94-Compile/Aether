"""Reconcile all public inventory preflights and live model evidence."""
import base64, hashlib, json, pathlib, sys
from zipfile import ZIP_DEFLATED, ZipFile
root, destination, archive = (pathlib.Path(v).resolve() for v in sys.argv[1:])
groups = {
    'setup-1':root/'inventory-behavior-preflight-1900',
    'setup-3':root/'inventory-behavior-preflight-v3-1900',
    'controls':root/'inventory-behavior-preflight-v4-1900',
    'live':root/'inventory-behavior-model-1900',
}
cases = ('inventory-behavior-1900.py','inventory-behavior-v2-1900.py',
         'inventory-behavior-v3-1900.py','inventory-behavior-v4-1900.py','inventory-behavior-live-1900.py')
assert not destination.exists() and not archive.exists()
destination.mkdir(parents=True)
sha = lambda b: hashlib.sha256(b).hexdigest()
make_json = lambda x: (json.dumps(x,sort_keys=True,indent=2)+'\n').encode()
notes = [
 {'setup':1,'inference':False,'outcome':'initial inspector flag was in the wrong position; helper compiler rejected differ with compile+40874 unpack16: byte index outside permitted range'},
 {'setup':2,'inference':False,'outcome':'Python SyntaxError in generated harness before execution: unexpected character after line continuation character'},
 {'setup':3,'inference':False,'outcome':'corrected CLI flag; direct stock inspection refused missing top-level main, direct app inspection refused raw import; helper seed refused yield inside canonical truth branch (AE-SEED-013)'},
 {'setup':4,'inference':False,'outcome':'retained direct stock/app inspector refusals; used standalone stock copy with synthetic main for real typed inspection; helper uses revised mutable failure count; all authored and negative controls complete'},
]
records={'setup-observations.json':make_json(notes)}
for group, directory in groups.items():
    for f in sorted(directory.rglob('*')):
        if f.is_file():
            records[group+'/'+f.relative_to(directory).as_posix()]=f.read_bytes()
for name in cases:
    records['controller/'+name]=(root/name).read_bytes()
records['controller/'+pathlib.Path(__file__).name]=pathlib.Path(__file__).read_bytes()
live=json.loads(records['live/outcome.json'])
assert set(live['results'])=={'semantic','text'}
for mode in live['results']:
    assert f'live/{mode}-request.json' in records and f'live/{mode}-outcome.json' in records
    if live['results'][mode].get('http_status'):
        assert f'live/{mode}-raw.json' in records
report=json.loads(records['controls/controls.json'])
assert report['both_writers_pass'] and len(report['negative_results'])==3
roots=sorted({f for d in [root,root.parents[2]] for f in
              (str(d),d.as_posix(),str(d).replace('\\','\\\\'))},key=len,reverse=True)
items=[]
with ZipFile(archive,'x',compression=ZIP_DEFLATED) as z:
    for relative,raw in sorted(records.items()):
        z.writestr(relative,raw)
        row={'raw_path':relative,'raw_sha256':sha(raw),'raw_bytes':len(raw)}
        parts=pathlib.PurePosixPath(relative).parts
        if not any(p=='baseline' or p.endswith('-tree') or p.endswith('-control') for p in parts) and not relative.endswith('.aeth'):
            final_name=relative
            if relative.endswith('.diff'):
                value=base64.b64encode(raw)+b'\n'
                final_name=relative+'.base64'
                row['git_encoding']='base64'
            else:
                decoded=raw.decode('utf-8')
                for token in roots:
                    decoded=decoded.replace(token,'<LOCAL_WORKSPACE>')
                for token in roots:
                    assert token.casefold() not in decoded.casefold(),relative
                value=decoded.replace('\r\n','\n').encode()
            dest=destination/final_name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(value)
            row.update({'git_path':final_name,'git_sha256':sha(value)})
        items.append(row)
with ZipFile(archive,'r') as z:
    assert len(z.namelist())==len(items)
    for row in items:
        assert sha(z.read(row['raw_path']))==row['raw_sha256']
summary={'archive_sha256':sha(archive.read_bytes()),'originals':len(items),
         'git':sum('git_path' in r for r in items),'entries':items}
(destination/'archive-index.json').write_bytes(make_json(summary))
print(json.dumps({k:v for k,v in summary.items() if k!='entries'}))