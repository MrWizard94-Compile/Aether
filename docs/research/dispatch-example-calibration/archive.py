
"""Preserve every offline preflight file with a per-file publication audit."""
import base64
import hashlib
import io
import json
from pathlib import Path
import sys
import zipfile

RAW, RAW_ZIP, DEST, PRIVATE_PREFIX = sys.argv[1:]
raw, raw_zip, dest = map(Path, (RAW, RAW_ZIP, DEST))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def zip_bytes(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as packed:
        for name, value in files.items():
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            packed.writestr(info, value, zipfile.ZIP_DEFLATED, compresslevel=9)
    data = out.getvalue()
    with zipfile.ZipFile(io.BytesIO(data)) as packed:
        assert packed.namelist() == list(files)
        assert all(packed.read(name) == blob for name, blob in files.items())
    return data


files = {p.relative_to(raw).as_posix():p.read_bytes() for p in sorted(raw.rglob("*")) if p.is_file()}
assert "partition-audit.json" in files and "control-summary.json" in files
original = zip_bytes(files)
with raw_zip.open("xb") as file:
    file.write(original)
public = {}
index = []
for name, content in files.items():
    redacted = content
    for prefix in (PRIVATE_PREFIX, PRIVATE_PREFIX.replace("\\", "\\\\"),
                   PRIVATE_PREFIX.replace("\\","/")):
        redacted = redacted.replace(prefix.encode(), b"<workstation>")
    public[name] = redacted
    index.append({"path":name,"raw_sha256":sha(content),"published_sha256":sha(redacted),
                  "bytes":len(content),"redacted":content != redacted})
archive = zip_bytes(public)
(dest/"evidence.zip.b64").write_bytes(base64.encodebytes(archive))
manifest = {"raw_zip_sha256":sha(original),"archive_sha256":sha(archive),"files":index}
(dest/"evidence-index.json").write_text(json.dumps(manifest, indent=2,sort_keys=True)+"\n",
                                       encoding="utf8", newline="\n")
for name in ("public-examples.json","control-summary.json","partition-audit.json","offline-freeze.json"):
    (dest/name).write_bytes(public[name])
print(f"{len(index)} files, {sum(row['redacted'] for row in index)} redacted; raw {sha(original)}")
