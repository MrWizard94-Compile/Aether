#!/usr/bin/env python3
"""Verify a pinned rename snapshot without extracting files or using Rust."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from aeth11 import ProfileError
from forge_primitive import bounded_read, forge

ROOT = Path(__file__).resolve().parents[2]
LIMIT = 12 * 1024 * 1024
FILE_LIMIT = 128 * 1024
SOURCE_LIMIT = 1024 * 1024
HEX = re.compile(r"[0-9a-f]{64}")
UNIT_PATH = re.compile(r"(?:[A-Za-z0-9_.-]+/)*[A-Za-z0-9_.-]+[.]ae")


def require(condition, error):
    if not condition:
        raise ValueError(error)


def digest(raw):
    return sha256(raw).hexdigest()


def is_digest(value):
    return isinstance(value, str) and HEX.fullmatch(value) is not None


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def object_keys(obj, keys, label, optional=()):
    require(isinstance(obj, dict) and set(keys) <= obj.keys()
            and obj.keys() <= set(keys) | set(optional), f"invalid {label}")


def encoded(value, label):
    require(isinstance(value, str), f"invalid {label} text")
    raw = value.encode("utf-8")
    require(0 < len(raw) <= FILE_LIMIT, f"invalid {label} length")
    return raw


def audit(raw, *, expected_bundle, expected_plan, seed, text_input_output=False, record_values_output=False):
    require(0 < len(raw) <= LIMIT, "invalid candidate length")
    require(is_digest(expected_bundle) and digest(raw) == expected_bundle,
            "candidate does not match frozen bundle SHA-256")
    doc = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    object_keys(doc, ("schema", "plan_sha256", "original_project_sha256",
                      "candidate_aeth_sha256", "manifest_sha256", "manifest", "files"),
                "candidate object", ("test_entries",))
    require(doc["schema"] in ("aether.project-weave-rename-candidate/v1",
                              "aether.project-record-rename-candidate/v1",
                              "aether.project-transaction-candidate/v1"),
            "unsupported candidate schema")
    require(is_digest(expected_plan) and doc["plan_sha256"] == expected_plan,
            "candidate does not match reviewed plan SHA-256")
    for key in ("original_project_sha256", "candidate_aeth_sha256", "manifest_sha256"):
        require(is_digest(doc[key]), f"invalid {key}")
    manifest_bytes = encoded(doc["manifest"], "manifest")
    require(digest(manifest_bytes) == doc["manifest_sha256"], "manifest digest mismatch")
    manifest = json.loads(doc["manifest"], object_pairs_hook=unique)
    object_keys(manifest, ("schema", "name", "version", "units"), "manifest", ("lock",))
    require(manifest["schema"] == "aether.project/v1"
            and all(isinstance(manifest[key], str) and manifest[key] for key in ("name", "version")),
            "invalid project identity")
    units, files = manifest["units"], doc["files"]
    require(isinstance(units, list) and 1 <= len(units) <= 32
            and isinstance(files, list) and len(files) == len(units), "invalid unit count")
    roles = {}
    seen = set()
    entry = None
    for row in units:
        object_keys(row, ("path", "role"), "manifest unit")
        path, role = row["path"], row["role"]
        require(isinstance(path, str) and len(path) <= 240 and UNIT_PATH.fullmatch(path)
                and not ({".", ".."} & set(path.split("/"))) and path.lower() not in seen,
                "invalid or duplicate unit path")
        require(role in ("main", "lib", "test"), "unsupported unit role")
        if role == "main":
            require(entry is None, "multiple main units")
            entry = path
        seen.add(path.lower())
        roles[path] = role
    require(entry is not None, "missing main unit")
    test_units = sorted(path for path, role in roles.items() if role == "test")
    require(len(test_units) <= 8, "test entry budget exceeded")
    tests = doc.get("test_entries")
    if test_units:
        require(doc["schema"] != "aether.project-transaction-candidate/v1",
                "project transactions do not cover test entries")
        require(isinstance(tests, list) and len(tests) == len(test_units),
                "missing or extra test entry digests")
        for row, path in zip(tests, test_units):
            object_keys(row, ("unit", "candidate_aeth_sha256"), "test entry")
            require(row["unit"] == path and is_digest(row["candidate_aeth_sha256"]),
                    "invalid test entry identity or digest")
    else:
        require("test_entries" not in doc, "unexpected test entry digests")
    sources = {}
    manifest_units = []
    total = 0
    # The bundle file order preserves the seed input order; a refreshed
    # locked manifest can be serialized in a different canonical order.
    for item in files:
        object_keys(item, ("unit", "sha256", "source"), "candidate unit")
        path = item["unit"]
        require(isinstance(path, str) and path in roles and path not in sources, "unit identity mismatch")
        source = item["source"]
        source_bytes = encoded(source, "source unit")
        total += len(source_bytes)
        require(total <= SOURCE_LIMIT, "source budget exceeded")
        require(digest(source_bytes) == item["sha256"], "unit digest mismatch")
        sources[path] = item["sha256"]
        manifest_units.append((path, roles[path], source))
    if manifest.get("lock") is not None:
        lock = manifest["lock"]
        object_keys(lock, ("units",), "lock")
        require(isinstance(lock["units"], list) and len(lock["units"]) == len(sources), "invalid lock length")
        locked = {}
        for item in lock["units"]:
            object_keys(item, ("path", "sha256"), "lock unit")
            path = item["path"]
            require(isinstance(path, str) and path not in locked and path in sources
                    and sources[path] == item["sha256"], "lock unit mismatch")
            locked[path] = item["sha256"]
    catalog = f"packages 0\nunits {len(units)}\n"
    catalog += "".join(f"unit {path} {role} {len(source)}\n" for path, role, source in manifest_units)
    catalog += "source\n" + "".join(source for _, _, source in manifest_units)

    def build(selected):
        wire = f"aether.seed-modules/v1\nentry {selected}\n" + catalog
        return forge(seed, wire.encode("utf-8"), modules=True,
                     text_input_output=text_input_output,
                     record_values_output=record_values_output)

    artifact = build(entry)
    require(digest(artifact) == doc["candidate_aeth_sha256"], "independent artifact digest does not match")
    report = {"schema": "aether.rename-candidate-audit/v1", "bundle_sha256": expected_bundle,
              "plan_sha256": expected_plan, "manifest_sha256": doc["manifest_sha256"],
              "candidate_aeth_sha256": doc["candidate_aeth_sha256"], "units_verified": len(units)}
    if test_units:
        for row in tests:
            require(digest(build(row["unit"])) == row["candidate_aeth_sha256"],
                    "independent test artifact digest does not match")
        report["test_entries"] = tests
    return report, artifact


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--expect-bundle-sha256", required=True)
    parser.add_argument("--expect-plan-sha256", required=True)
    parser.add_argument("--record-values", action="store_true",
                        help="opt in to verifying candidates whose modules declare immutable records")
    parser.add_argument("--text-input", action="store_true",
                        help="opt in to verifying candidates with the read-only Text input capability")
    args = parser.parse_args()
    try:
        require(args.candidate.is_file(), "candidate must be a regular file")
        with args.candidate.open("rb") as stream:
            raw = stream.read(LIMIT + 1)
        report, _ = audit(raw, expected_bundle=args.expect_bundle_sha256,
                          expected_plan=args.expect_plan_sha256,
                          seed=bounded_read(ROOT / "seed" / "aether_seed.aeth"),
                          text_input_output=args.text_input,
                          record_values_output=args.record_values)
    except (ValueError, OSError, RecursionError, ProfileError) as error:
        parser.exit(1, f"Rename candidate audit refused: {error}\n")
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
