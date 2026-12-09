"""Preserve every authored timing episode and verify its serial phase clock."""
import hashlib
import json
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile

root, raw, run_script, destination, archive = (Path(x).resolve() for x in sys.argv[1:])
frozen = json.loads((raw / 'frozen.json').read_bytes())
results = json.loads((raw / 'summary.json').read_bytes())
assert len(results) == len(frozen['order']) == 4
for i, (arm, record) in enumerate(zip(frozen['order'], results), 1):
    assert (record['position'], record['arm']) == (i, arm)
    episode = json.loads((raw / f'{i}-{arm}/episode.json').read_bytes())
    assert episode == record and record['outcome'] in {'pass', 'error'}
    prev = 0
    for phase in record['phases']:
        assert prev <= phase['start_ns'] <= phase['end_ns'] <= record['elapsed_ns']
        prev = phase['end_ns']
    assert record['phases']
    if record['outcome'] == 'pass':
        assert record['artifact_sha256'] == frozen['expected_artifact_sha256']
        assert record['phases'][-1]['phase'] == 'acceptance'
        assert all(p['status'] == 'success' for p in record['phases'])
    else:
        assert record['phases'][-1]['status'] == 'failure'
assert not destination.exists() and not archive.exists()
destination.mkdir(parents=True)
files = sorted(p for p in raw.rglob('*') if p.is_file())
rows = []
sha = lambda b: hashlib.sha256(b).hexdigest()
replacement_roots = sorted({str(root), root.as_posix(), str(root).replace('\\', '\\\\')}, key=len, reverse=True)
with ZipFile(archive, 'x', compression=ZIP_DEFLATED) as z:
    for item in [*files, run_script, Path(__file__).resolve()]:
        relative = item.relative_to(raw).as_posix() if item in files else 'controller/' + item.name
        data = item.read_bytes()
        z.writestr(relative, data)
        row = {'raw_path':relative,'raw_sha256':sha(data),'raw_bytes':len(data)}
        parts = Path(relative).parts
        if parts[0] != 'baseline' and 'tree' not in parts and not relative.endswith('.aeth'):
            value = data.decode('utf-8')
            for p in replacement_roots:
                value = value.replace(p, '<WORKSPACE>')
            for p in replacement_roots:
                assert p.casefold() not in value.casefold(), relative
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            wire = value.replace('\r\n', '\n').encode()
            target.write_bytes(wire)
            row.update({'git_path':relative,'git_sha256':sha(wire)})
        rows.append(row)
with ZipFile(archive, 'r') as z:
    assert set(z.namelist()) == {x['raw_path'] for x in rows}
    for x in rows:
        assert sha(z.read(x['raw_path'])) == x['raw_sha256']
archive_hash = sha(archive.read_bytes())
(destination/'archive-index.json').write_text(json.dumps({'archive_sha256':archive_hash,'entries':rows},indent=2,sort_keys=True)+'\n',encoding='utf-8',newline='\n')
print(json.dumps({'archive_sha256':archive_hash,'originals':len(rows),'git':sum('git_path' in x for x in rows)}))