"""I01 local preview inventory. Compare a staged folder to independent source bytes."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = "apps/aether-cli/Cargo.toml"
CLI = "aether.exe" if os.name == "nt" else "aether"
TREES = ("docs", "seed", "schemas", "examples", "stdlib")
COPIES = {"README.md": "RELEASE-README-0.37-LOCAL-PACKAGES.md", "MANIFEST.md": "MANIFEST.md",
          "verify-preview.ps1": "tools/verify-preview.ps1", CLI: "target/release/" + CLI}
METADATA = "RELEASE-METADATA.json"
SUMS = "SHA-256SUMS"
# Include helper bodies, error paths and rollback even if the normal run
# never enters them. Review changes before accepting new provider identities.
SCRIPTS = {
    "tools/aether-gate.ps1": "336a10c91ccfb90c476df3a58eda8801fa16c241761d6103123d0d177853e08d",
    "tools/package-preview.ps1": "7ec963cf223f12193b9a7347a7009d86607d6d643fb42c4a55c30526888f9837",
    "tools/verify-preview.ps1": "27dbac238401355d1f064483b487ad823b49842d1b5b3aec1738f5695d2edaf1",
    "tools/test-doc-links.ps1": "2deeef3170cbe1e54434970c2830dd340671d6df677bb150256ce75c0dbcc32e",
    "tools/verify-doc-links.ps1": "8fd22e6c22fef82fbd34e00db3e6a744bea27d849ad05b64737bc280f391e6de",
    "tools/check-constitution.py": "951c3bf12492520b38e822e55d244f8418d918ba0b711bb5b3b9eac9c4c49f42",
}


def digest(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"expected regular file: {path}")
    result = sha256()
    with path.open("rb") as stream:
        for data in iter(lambda: stream.read(65536), b""):
            result.update(data)
    return result.hexdigest()


def files(root):
    if root.is_symlink() or not root.is_dir():
        raise ValueError(f"missing or linked directory: {root}")
    for entry in sorted(root.iterdir()):
        if entry.is_symlink() or getattr(entry, "is_junction", lambda: False)():
            raise ValueError(f"linked package entry: {entry}")
        if entry.is_dir():
            yield from files(entry)
        else:
            yield entry


def policy(root):
    hashes = {path: digest(root / path) for path in SCRIPTS}
    for path, expected in SCRIPTS.items():
        if hashes[path] != expected:
            raise ValueError(f"unreviewed release script: {path}")
    verifier = (root / "tools/verify-preview.ps1").read_text(encoding="utf-8")
    required = verifier.split("$requiredFiles = @(", 1)[1].split("    )", 1)[0]
    paths = [CLI, *re.findall(r'"([^"]+)"', required)]
    if len(paths) != 32 or len(set(paths)) != len(paths):
        raise ValueError("required preview contract changed")
    hashes[MANIFEST] = digest(root / MANIFEST)
    version = tomllib.loads((root / MANIFEST).read_text(encoding="utf-8"))["package"]["version"]
    return {"schema": "aether.stage0.preview-inventory/v1", "version": version, "sha256": hashes,
            "required": sorted(paths), "trees": TREES, "copies": COPIES, "generated": [METADATA, SUMS],
            "providers": {"source_gate": ["PowerShell", "Python", "Git", "Cargo", "rustfmt", "Clippy"],
                          "build": ["Cargo", "rustc", "host linker"],
                          "stage": ["PowerShell", ".NET"], "consumer": ["PowerShell", "Rust CLI"],
                          "project_install": ["pkg install", "pkg install --cache", "project verify"],
                          "rollback": ["PowerShell", ".NET Directory.Move"]},
            "owner": "I17", "unmeasured": ["crash recovery", "toolchain installation and uninstall"]}


def compare(root, package, report):
    expected = {name: digest(root / source) for name, source in COPIES.items()}
    for folder in TREES:
        for path in files(root / folder):
            expected[path.relative_to(root).as_posix()] = digest(path)
    actual = {path.relative_to(package).as_posix(): digest(path) for path in files(package)}
    if set(actual) != set(expected) | {METADATA, SUMS}:
        raise ValueError("preview membership differs from release inputs")
    for name, value in expected.items():
        if actual[name] != value:
            raise ValueError(f"preview differs from source: {name}")
    if set(report["required"]) - actual.keys():
        raise ValueError("missing required preview asset")
    metadata = json.loads((package / METADATA).read_bytes())
    if metadata["packageVersion"] != report["version"] or metadata["schema"] != "aether.preview/v1":
        raise ValueError("preview version or schema mismatch")
    listed = {}
    for line in (package / SUMS).read_text(encoding="utf-8").splitlines():
        value, name = line.split("  ", 1)
        if name in listed:
            raise ValueError(f"duplicate checksum entry: {name}")
        listed[name] = value
    if listed != {name: value for name, value in actual.items() if name != SUMS}:
        raise ValueError("preview checksum manifest mismatch")
    return actual


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path)
    args = parser.parse_args()
    try:
        result = policy(ROOT)
        result["observer_sha256"] = digest(Path(__file__))
        result["assets"] = compare(ROOT, args.package, result) if args.package else None
        print(json.dumps(result, sort_keys=True, indent=2))
    except (OSError, ValueError, KeyError) as error:
        sys.exit(f"Preview inventory refused input: {error}")
