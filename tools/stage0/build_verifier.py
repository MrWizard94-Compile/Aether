"""Migration-only builder for the pinned Aether stdin verifier and compiler entry points."""
from hashlib import sha256
from pathlib import Path
import argparse
import subprocess
import tempfile

from aether_zero import ROOT, SEED_PATH, build_project_catalog
from seed_inventory import (BACKEND_SHA256, CATALOG_SHA256, COMPILERS, DRIVER_SHA256, EMITTERS, PINS,
                            READER_SHA256, VM_SHA256, check_native_digest, check_units)
from verify_primitive import verified_program


def driver_parts():
    return tuple((ROOT / name).read_bytes() for name in (
        "selfhost/primitive_reader.ae", "selfhost/primitive_vm.ae",
        "seed/aether_seed.ae", "selfhost/primitive_driver.ae.in",
    ))


def driver_source(seed, parts):
    """Independent literal build. Native compose builds an empty slot first."""
    reader, vm, compiler, fragment = parts
    main = b"\nweave main [] -> Whole:\n"
    if any(unit.count(main) != 1 for unit in parts):
        raise ValueError("unexpected driver source boundaries")
    header = b'world primitive_reader\n\nweave embedded [] -> Bytes:\n  yield bytes "' + seed.hex().encode() + b'"\n'
    return (header + reader[reader.index(b"\n") + 1:reader.index(main)] +
            vm[vm.index(b"\n"):vm.index(main)] +
            compiler[compiler.index(b"\nweave compile ["):compiler.index(main)] +
            fragment[fragment.index(b"\n"):])


def build(vm: Path, platform: str, entry: str = "verify") -> bytes:
    """Lower the pinned compiler, reader or verified native backend."""
    magic = {"linux": b"\x7fELF", "windows": b"MZ"}[platform]
    vm = vm.resolve(strict=True)

    def invoke(*args):
        return subprocess.check_output([vm, *args], timeout=120)

    with tempfile.TemporaryDirectory(prefix="aether-verifier-") as td:
        root = Path(td)
        seed, reader, catalog, backend = (root / name for name in
                                          ("seed.aeth", "reader.aeth", "catalog", "backend.aeth"))
        raw = SEED_PATH.read_bytes()
        if sha256(raw).hexdigest() != PINS["seed/aether_seed.aeth"]:
            raise ValueError("seed digest mismatch")
        seed.write_bytes(raw)
        invoke("forge", seed, ROOT / "selfhost/primitive_reader.ae", reader)
        data = reader.read_bytes()
        if sha256(data).hexdigest() != READER_SHA256:
            raise ValueError("reader digest mismatch")
        verified_program(data)
        project, framed, _, _ = build_project_catalog(ROOT / "native-compiler.project.json")
        check_units(project["units"])
        check_native_digest(framed, CATALOG_SHA256, "catalog")
        catalog.write_bytes(framed)
        invoke("forge", seed, catalog, backend, "--modules")
        artifact = backend.read_bytes()
        check_native_digest(artifact, BACKEND_SHA256, "backend")
        verified_program(artifact)
        if entry == "verify":
            image = invoke("call", backend, "verifier_" + platform, reader)
        elif entry in EMITTERS:
            if entry in ("run", "forge", "forge_extended"):
                interpreter = root / "interpreter.aeth"
                invoke("forge", seed, ROOT / "selfhost/primitive_vm.ae", interpreter)
                artifact = interpreter.read_bytes()
                check_native_digest(artifact, VM_SHA256, "interpreter")
                verified_program(artifact)
            elif entry == "driver":
                source, driver = root / "driver.ae", root / "driver.aeth"
                source.write_bytes(driver_source(raw, driver_parts()))
                invoke("forge", seed, source, driver)
                artifact = driver.read_bytes()
                check_native_digest(artifact, DRIVER_SHA256, "driver")
                verified_program(artifact)
            request = root / "backend.request"
            request.write_bytes(bytes([EMITTERS[entry]]) + len(data).to_bytes(4, "little")
                                + data + artifact)
            image = invoke("call", backend, "linker_" + platform, request)
        else:
            verified_program(raw)
            request = root / "compiler.request"
            request.write_bytes(bytes([COMPILERS[entry]]) + raw)
            image = invoke("call", backend, "compiler_" + platform, request)
        if not image.startswith(magic):
            raise ValueError("native tool emission failed")
        return image


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vm", type=Path, required=True)
    parser.add_argument("--platform", choices=("windows", "linux"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--entry", choices=("verify", *EMITTERS, *COMPILERS), default="verify")
    args = parser.parse_args()
    image = build(args.vm, args.platform, args.entry)
    with args.output.open("xb") as stream:
        stream.write(image)
    if args.platform == "linux":
        args.output.chmod(0o700)
    print(sha256(image).hexdigest(), args.output)


if __name__ == "__main__":
    main()
