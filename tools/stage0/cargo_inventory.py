"""I01 Cargo inventory for the reviewed v4 lockfile. Python 3.11+ migration observer."""
from hashlib import sha256
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[2]
MEMBERS = {"apps/aether-cli": "aether-cli", "crates/aether-core": "aether-core",
           "crates/aether-ffi-pilot": "aether-ffi-pilot"}
MANIFESTS = {
    "Cargo.toml": "763f05f9fd481b7bca36b56299dcc0a18c6e5361e3c6750270a86a51daeeeb62",
    "apps/aether-cli/Cargo.toml": "32e7b092f6ff2c743d33b516b2ba03dd2588175f7712c5ef19d704fc68e91068",
    "crates/aether-core/Cargo.toml": "66f30c5c43716eb15a8b20b4441a0390ce51c9a34b2b4d857bb5dfde5e6cda3d",
    "crates/aether-ffi-pilot/Cargo.toml": "1165cbde10eed2bb14d45c6bcde14f82dc3edc1116baa66bce460b199d7b0564",
}
LOCK = "c7c3f26b130eea88a6cb830b18791f78cbd49aaff808c1389a3c177981d6c20b"
REGISTRY = "registry+https://github.com/rust-lang/crates.io-index"


def inputs():
    result = {}
    for path in [*MANIFESTS, "Cargo.lock"]:
        with (ROOT / path).open("rb") as stream:
            data = stream.read(1_000_001)
        if len(data) > 1_000_000:
            raise ValueError(f"observer limit exceeded: {path}")
        result[path] = data.decode("utf-8")
    return result


def check_scripts(root):
    for member in MEMBERS:
        script = root / member / "build.rs"
        if script.exists() or script.is_symlink():
            raise ValueError(f"unreviewed implicit build script in {member}")


def identity(package):
    return package["name"] + "@" + package["version"]


def graph(lock):
    if lock["version"] != 4:
        raise ValueError("unsupported Cargo lock version")
    packages, refs = {}, {}
    for package in lock["package"]:
        key = identity(package)
        if key in packages:
            raise ValueError(f"duplicate or multi-source identity {key}")
        if package.get("source") not in (None, REGISTRY):
            raise ValueError(f"unreviewed source for {key}")
        for ref in (package["name"], package["name"] + " " + package["version"]):
            refs.setdefault(ref, []).append(key)
        packages[key] = {"source": package.get("source"), "checksum": package.get("checksum"),
                         "edges": [], "consumers": []}
    for package in lock["package"]:
        row = packages[identity(package)]
        for ref in package.get("dependencies", []):
            matches = refs.get(ref, [])
            if not matches:
                raise ValueError(f"unresolved reference {ref}")
            if len(matches) != 1:
                raise ValueError(f"ambiguous reference {ref}")
            row["edges"].append(matches[0])
        row["edges"].sort()
    return packages


def closure(packages, start):
    seen, pending = set(), [start]
    while pending:
        key = pending.pop()
        if key not in seen:
            seen.add(key)
            pending.extend(packages[key]["edges"])
    return seen


# Migration owners for direct registry dependencies. Preserve all owners when
# closures overlap. A locked path alone cannot establish runtime use.
MIGRATION = {
    "ureq": ("I14", "registry transport"),
    "ed25519-dalek": ("I14", "signed registry verification"),
    "libloading": ("I14", "explicit foreign ABI loader"),
    "rand_core": ("I14", "registry randomness"),
    "sha2": ("I14", "integrity checks"),
    "serde": ("I15", "structured data contracts"),
    "serde_json": ("I15", "JSON input and output"),
}


def classify(packages, declarations):
    roots = {row["name"]: row["locked"] for row in declarations
             if packages[row["locked"]]["source"]}
    if roots.keys() != MIGRATION.keys():
        raise ValueError("unclassified direct dependency")
    for row in packages.values():
        row["registry_roots"] = []
        row["parents"] = []
    for key in sorted(packages):
        for child in packages[key]["edges"]:
            packages[child]["parents"].append(key)
    for name, key in sorted(roots.items()):
        for child in closure(packages, key):
            packages[child]["registry_roots"].append(name)
    if any(row["source"] and not row["registry_roots"] for row in packages.values()):
        raise ValueError("unattributed registry package")
    return {name: {"owner": owner, "replacement_scope": scope, "last_supported": None,
                   "locked": roots[name], "exclusive_packages": sum(
                       row["registry_roots"] == [name] for row in packages.values())}
            for name, (owner, scope) in MIGRATION.items()}


def inventory(files):
    check_scripts(ROOT)
    hashes = {path: sha256(text.encode()).hexdigest() for path, text in files.items()}
    docs = {path: tomllib.loads(text) for path, text in files.items()}
    if sorted(docs["Cargo.toml"]["workspace"]["members"]) != sorted(MEMBERS):
        raise ValueError("unreviewed workspace members")
    packages = graph(docs["Cargo.lock"])
    members, declarations = [], []
    for path, name in MEMBERS.items():
        manifest = docs[path + "/Cargo.toml"]
        if "build" in manifest["package"]:
            raise ValueError(f"unreviewed build script setting for {name}")
        if "target" in manifest or "build-dependencies" in manifest:
            raise ValueError(f"unreviewed dependency table for {name}")
        key = identity(manifest["package"])
        if manifest["package"]["name"] != name or key not in packages:
            raise ValueError(f"member identity changed for {name}")
        members.append(key)
        edges = packages[key]["edges"]
        declared = []
        for kind in ("dependencies", "dev-dependencies"):
            for dep, spec in manifest.get(kind, {}).items():
                declared.append(dep)
                declarations.append({"consumer": name, "kind": kind, "name": dep, "spec": spec})
        if sorted(declared) != sorted(edge.split("@")[0] for edge in edges):
            raise ValueError(f"member edges differ for {name}")
        for row in declarations:
            if row["consumer"] == name:
                row["locked"] = next(edge for edge in edges if edge.startswith(row["name"] + "@"))
                packages[row["locked"]]["consumers"].append(name + ":" + row["kind"])
    if any(hashes[path] != pin for path, pin in MANIFESTS.items()):
        raise ValueError("manifest drift: review requirements, paths, features and build settings")
    if hashes["Cargo.lock"] != LOCK:
        raise ValueError("lock graph drift: review identities, edges, sources and checksums")
    if {k for k, row in packages.items() if row["source"] is None} != set(members):
        raise ValueError("unexpected local packages")
    for key, row in packages.items():
        row["consumers"].sort()
        row["closure_including_self"] = len(closure(packages, key))
    if set.union(*(closure(packages, key) for key in members)) != set(packages):
        raise ValueError("unreachable locked package")
    migration = classify(packages, declarations)
    hashes["tools/stage0/cargo_inventory.py"] = sha256(Path(__file__).read_bytes()).hexdigest()
    return {"schema": "aether.stage0.cargo-inventory/v1", "sha256": hashes,
            "command": "python -B tools/stage0/cargo_inventory.py", "members": sorted(members),
            "declarations": declarations, "packages": packages, "member_build_scripts": [],
            "migration": migration, "evidence": "test_stage0.CargoInventory",
            "host": None, "unmeasured": ["compiler invocations", "build script effects", "shipped code"]}


def host_inventory(report):
    """Use the existing Cargo cache after a build. No downloads or lock updates."""
    def run(*args):
        return subprocess.check_output(args, cwd=ROOT, timeout=120).decode("utf-8")

    version = run("rustc", "-vV")
    target, = [line[6:] for line in version.splitlines() if line.startswith("host: ")]
    meta = json.loads(run("cargo", "metadata", "--frozen", "--format-version", "1",
                          "--filter-platform", target))
    return reconcile_host(report, target, meta)


def reconcile_host(report, target, meta):
    ids = {p["id"]: identity(p) for p in meta["packages"]}
    if len(ids) != len(meta["packages"]) or len(set(ids.values())) != len(ids):
        raise ValueError("duplicate Cargo package identity")
    if sorted(node["id"] for node in meta["resolve"]["nodes"]) != sorted(ids):
        raise ValueError("incomplete Cargo resolution")
    if sorted(ids[i] for i in meta["workspace_members"]) != report["members"]:
        raise ValueError("Cargo workspace differs from reviewed manifests")
    packages = report["packages"]
    scripts, macros, edges = [], [], []
    for p in meta["packages"]:
        key = ids[p["id"]]
        if key not in packages or packages[key]["source"] != p["source"]:
            raise ValueError(f"unreviewed Cargo package {key}")
        kinds = {kind for t in p["targets"] for kind in t["kind"]}
        if "custom-build" in kinds:
            scripts.append(key)
        if "proc-macro" in kinds:
            macros.append(key)
    for node in meta["resolve"]["nodes"]:
        parent = ids[node["id"]]
        for dep in node["deps"]:
            child = ids[dep["pkg"]]
            if child not in packages[parent]["edges"]:
                raise ValueError(f"unlocked Cargo edge {parent} -> {child}")
            for kind in dep["dep_kinds"]:
                edges.append({"from": parent, "to": child, "kind": kind["kind"] or "normal",
                              "target": kind["target"]})
    if set(scripts).intersection(report["members"]):
        raise ValueError("unreviewed member build script")
    return {"target": target, "packages": sorted(ids.values()), "build_scripts": sorted(scripts),
            "proc_macros": sorted(macros), "edges": sorted(edges, key=lambda e: json.dumps(e)),
            "lock_only": sorted(set(packages) - set(ids.values()))}


def summary(host):
    return {"target": host["target"], "packages": len(host["packages"]),
            "edges": len(host["edges"]), "build_scripts": host["build_scripts"],
            "proc_macros": host["proc_macros"], "lock_only": host["lock_only"],
            "conditional_edges": sum(e["target"] is not None for e in host["edges"]),
            "build_edges": sum(e["kind"] == "build" for e in host["edges"])}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", action="store_true", help="include frozen Cargo metadata for this host")
    args = parser.parse_args()
    try:
        result = inventory(inputs())
        if args.host:
            result["command"] += " --host"
            result["host"] = host_inventory(result)
        print(json.dumps(result, indent=2, sort_keys=True))
    except (KeyError, OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"Cargo inventory refused input: {error}")
