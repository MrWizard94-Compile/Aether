
"""Pack the complete local live receipts, including pre-inference failures."""
from base64 import encodebytes, decodebytes
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

LIVE, FAIL, ORIGINAL, DEST, PRIVATE = sys.argv[1:]
live, fail, original, destination = map(Path, (LIVE, FAIL, ORIGINAL, DEST))


def sha(blob):
    return sha256(blob).hexdigest()


def zip_all(files):
    disk = BytesIO()
    with ZipFile(disk, "w", ZIP_DEFLATED, compresslevel=9) as z:
        for name, blob in files.items():
            entry = ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            z.writestr(entry, blob, ZIP_DEFLATED, compresslevel=9)
    disk.seek(0)
    with ZipFile(disk) as z:
        assert z.namelist() == list(files)
        assert all(z.read(n) == b for n,b in files.items())
    return disk.getvalue()


inventory = [(prefix+"/"+p.relative_to(base).as_posix(), p)
             for prefix,base in (("run",live),("launcher-failure",fail))
             for p in sorted(base.rglob("*")) if p.is_file()]
if any(name.casefold().endswith(".partial.http") for name, _ in inventory):
    raise SystemExit("archive refused: private partial reply requires separate review; input preserved")
raw = {name: p.read_bytes() for name, p in inventory}
assert {"run/outcomes.json","launcher-failure/failure.json",
        "run/admission.json","run/text-outcome.json","run/semantic-outcome.json"} <= raw.keys()
original_zip = zip_all(raw)
with original.open("xb") as f:
    f.write(original_zip)
masks = [value.encode() for value in (PRIVATE, PRIVATE.replace("\\","/"), PRIVATE.replace("\\","\\\\"))]
published = {}
index = []
for n, original_data in raw.items():
    data = original_data
    for m in masks:
        data = data.replace(m,b"<workstation>")
    assert not any(m.lower() in data.lower() for m in masks)
    published[n] = data
    index.append(dict(path=n,bytes=len(original_data),raw_sha256=sha(original_data),
                      published_sha256=sha(data),redacted=data!=original_data))
new_zip = zip_all(published)
packed = encodebytes(new_zip)
assert decodebytes(packed) == new_zip
(destination/"live-evidence.zip.b64").write_bytes(packed)
(destination/"live-evidence-index.json").write_text(json.dumps(
    dict(raw_zip_sha256=sha(original_zip),archive_sha256=sha(new_zip),files=index),
    indent=2,sort_keys=True)+"\n",encoding="utf8",newline="\n")
for name in ("outcomes.json","admission.json"):
    (destination/name).write_bytes(published["run/"+name])
print(f"{len(raw)} files; {sum(x['redacted'] for x in index)} redacted; sha256 {sha(original_zip)}")
