"""Archive all thermostat attempts; redact only local paths in Git copies."""
import base64
import hashlib
import json
from pathlib import Path
import re
import sys
import zipfile

ROOT, DEST, ZIP = (Path(p).resolve() for p in sys.argv[1:4])
groups = sys.argv[4:]
assert len(groups) == len(set(groups)) and groups
DEST.mkdir()
root_forms = {str(ROOT), ROOT.as_posix(), str(ROOT).replace("\\","\\\\")}
patterns = sorted({form.encode("utf8") for form in root_forms}, key=len, reverse=True)
seen = {}
index = []
def digest(x):
    return hashlib.sha256(x).hexdigest()
with zipfile.ZipFile(ZIP,"x",compression=zipfile.ZIP_DEFLATED,compresslevel=6) as archive:
    for group in groups:
        assert re.fullmatch(r"thermostat-compact-2230-[a-z0-9]+", group)
        source = ROOT / group
        assert source.is_dir()
        for path in sorted(source.rglob("*")):
            if not path.is_file():
                continue
            assert not path.is_symlink()
            relative = group+"/"+path.relative_to(source).as_posix()
            original = path.read_bytes()
            archive.writestr(relative,original)
            git_data = original
            fmt = "exact-base64"
            exact = True
            for pattern in patterns:
                git_data = re.sub(re.escape(pattern),b"<LOCAL_WORKSPACE>",git_data,
                                  flags=re.ASCII|re.IGNORECASE)
            if git_data != original:
                fmt = "redacted-base64"
                exact = False
            raw_digest = digest(git_data)
            if raw_digest not in seen:
                name = raw_digest + ".b64"
                seen[raw_digest] = name
                (DEST/name).write_bytes(base64.b64encode(git_data)+b"\n")
            index.append({"original":relative, "original_bytes":len(original),
                          "original_sha256":digest(original), "git_blob":seen[raw_digest],
                          "stored_payload_sha256":raw_digest,"format":fmt,"exact":exact})
with zipfile.ZipFile(ZIP) as archive:
    assert set(archive.namelist()) == {item["original"] for item in index}
    for item in index:
        assert digest(archive.read(item["original"])) == item["original_sha256"]
        stored = base64.b64decode((DEST/item["git_blob"]).read_bytes().strip(),validate=True)
        assert digest(stored) == item["stored_payload_sha256"]
(DEST.parent/"archive-index.json").write_text(
    json.dumps({"schema":"aether.thermostat-qualification-archive/v1",
                "zip_sha256":digest(ZIP.read_bytes()),"originals":index,
                "unique_git_payloads":len(seen)},sort_keys=True,indent=2)+"\n",
    encoding="utf8",newline="\n")
print(f"{len(index)} originals, {len(seen)} unique Git payloads, {digest(ZIP.read_bytes())}")
