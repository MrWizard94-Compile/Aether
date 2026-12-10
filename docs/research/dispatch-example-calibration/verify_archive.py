"""Verify published Dispatch evidence without extracting files or rerunning trials."""
from base64 import b64decode
from hashlib import sha256
from io import BytesIO
import argparse
import json
from pathlib import Path, PurePosixPath
import re
import stat
from zipfile import BadZipFile, ZipFile
from zlib import error as CompressionError

ROOT = Path(__file__).resolve().parent
MAX_INDEX = 256 * 1024
MAX_WIRE = 512 * 1024
MAX_MEMBER = 2 * 1024 * 1024
MAX_TOTAL = 8 * 1024 * 1024
MAX_FILES = 512
DUPLICATES = {
    "offline": ("offline-freeze.json", "control-summary.json",
                "public-examples.json", "partition-audit.json"),
    "live": ("admission.json", "outcomes.json"),
}


def digest(data):
    return sha256(data).hexdigest()


def read_bounded(path, maximum):
    with path.open("rb") as file:
        data = file.read(maximum + 1)
    if len(data) > maximum:
        raise ValueError(f"file exceeds budget: {path.name}")
    return data


def unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate JSON key: {key}")
        obj[key] = value
    return obj


def is_hash(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def safe_name(name):
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9._/-]+", name):
        return False
    path = PurePosixPath(name)
    return not path.is_absolute() and path.as_posix() == name and all(
        part not in ("", ".", "..") for part in name.split("/"))


def verify(root, mode):
    stem = "live-evidence" if mode == "live" else "evidence"
    index = json.loads(read_bounded(root / f"{stem}-index.json", MAX_INDEX),
                       object_pairs_hook=unique_object)
    if (not isinstance(index, dict) or set(index) != {"archive_sha256", "raw_zip_sha256", "files"}
            or not all(is_hash(index[k]) for k in ("archive_sha256", "raw_zip_sha256"))
            or not isinstance(index["files"], list) or not 1 <= len(index["files"]) <= MAX_FILES):
        raise ValueError("invalid archive index")
    rows = {}
    for row in index["files"]:
        if (not isinstance(row, dict)
                or set(row) != {"path", "bytes", "published_sha256", "raw_sha256", "redacted"}
                or not safe_name(row["path"]) or row["path"] in rows
                or type(row["bytes"]) is not int or not 0 <= row["bytes"] <= MAX_MEMBER
                or not is_hash(row["published_sha256"]) or not is_hash(row["raw_sha256"])
                or type(row["redacted"]) is not bool
                or row["redacted"] != (row["published_sha256"] != row["raw_sha256"])):
            raise ValueError("invalid or duplicate member receipt")
        rows[row["path"]] = row
    if sum(row["bytes"] for row in rows.values()) > MAX_TOTAL:
        raise ValueError("original member sizes exceed budget")

    packed = b64decode(b"".join(read_bounded(root / f"{stem}.zip.b64", MAX_WIRE).split()),
                       validate=True)
    if digest(packed) != index["archive_sha256"]:
        raise ValueError("archive digest mismatch")

    prefix = "run/" if mode == "live" else ""
    copies = {prefix + name: root / name for name in DUPLICATES[mode]}
    if not copies.keys() <= rows.keys():
        raise ValueError("missing public summary in index")
    with ZipFile(BytesIO(packed)) as archive:
        members = archive.infolist()
        if len(members) != len(rows) or {entry.orig_filename for entry in members} != rows.keys():
            raise ValueError("archive members differ from index")
        if sum(entry.file_size for entry in members) > MAX_TOTAL:
            raise ValueError("published member sizes exceed budget")
        for entry in members:
            name = entry.orig_filename
            row = rows[name]
            if (entry.is_dir() or stat.S_ISLNK(entry.external_attr >> 16)
                    or entry.flag_bits & 1 or not 0 <= entry.file_size <= MAX_MEMBER
                    or (not row["redacted"] and entry.file_size != row["bytes"])):
                raise ValueError(f"invalid member metadata: {name}")
            with archive.open(entry) as stream:
                data = stream.read(MAX_MEMBER + 1)
            if len(data) != entry.file_size or digest(data) != row["published_sha256"]:
                raise ValueError(f"published member digest mismatch: {name}")
            if name in copies and read_bounded(copies[name], MAX_MEMBER) != data:
                raise ValueError(f"published summary differs from archive: {name}")
    return {"archive_sha256": index["archive_sha256"], "files": len(rows),
            "redacted": sum(row["redacted"] for row in rows.values())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=ROOT)
    options = parser.parse_args()
    try:
        result = {mode: verify(options.directory, mode) for mode in DUPLICATES}
    except (OSError, ValueError, BadZipFile, RuntimeError, CompressionError) as error:
        parser.exit(1, f"Dispatch evidence refused: {error}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
