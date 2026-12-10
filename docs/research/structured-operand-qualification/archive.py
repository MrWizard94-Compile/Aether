"""Preserve every offline control file, masking local paths only in Git."""
import base64
import hashlib
import json
from pathlib import Path
import re
import sys
from zipfile import ZIP_DEFLATED, ZipFile

study, source, destination, raw, masked = (Path(p).resolve() for p in sys.argv[1:])

def sha(data):
    return hashlib.sha256(data).hexdigest()

patterns = sorted({form.encode("utf8") for form in
                   (str(study), study.as_posix(), str(study).replace("\\", "\\\\"))},
                  key=len, reverse=True)
items = []
with ZipFile(raw, "x", ZIP_DEFLATED) as raw_zip, ZipFile(masked, "x", ZIP_DEFLATED) as git_zip:
    for path in sorted(source.rglob("*")):
        if path.is_symlink():
            raise ValueError("unexpected symlink")
        if not path.is_file():
            continue
        name = path.relative_to(source).as_posix()
        original = path.read_bytes()
        redacted = original
        for pattern in patterns:
            redacted = re.sub(re.escape(pattern), b"<LOCAL_WORKSPACE>", redacted, flags=re.IGNORECASE)
        raw_zip.writestr(name, original)
        git_zip.writestr(name, redacted)
        items.append({"path": name, "original_sha256": sha(original),
                      "stored_sha256": sha(redacted), "exact": original == redacted})
assert items
encoded = base64.encodebytes(masked.read_bytes())
(destination / "evidence.zip.b64").write_bytes(encoded)
assert base64.b64decode(encoded) == masked.read_bytes()
with ZipFile(raw) as a, ZipFile(masked) as b:
    assert a.namelist() == b.namelist() == [item["path"] for item in items]
    for item in items:
        assert sha(a.read(item["path"])) == item["original_sha256"]
        assert sha(b.read(item["path"])) == item["stored_sha256"]
index = {"schema": "aether.structured-operand-offline-evidence/v1",
         "raw_zip_sha256": sha(raw.read_bytes()), "git_zip_sha256": sha(masked.read_bytes()),
         "files": items}
(destination / "evidence-index.json").write_bytes(
    (json.dumps(index, indent=2, sort_keys=True) + "\n").encode("ascii"))
print(f'{len(items)} originals; {len(encoded)} Git bytes; raw archive SHA {index["raw_zip_sha256"]}')
