"""Migration-only builder for the pinned Aether stdin verifier and compiler entry points."""
from hashlib import sha256
from pathlib import Path
import argparse
import subprocess
import tempfile

from aether_zero import ROOT, SEED_PATH, build_project_catalog
from seed_inventory import PINS, READER_SHA256
from verify_primitive import verified_program


COMPILERS = {"compile": 2, "compile_bundle": 3, "compile_modules": 4}
EMITTERS = {"emit": 0, "rebuild_verify": 1, "rebuild_host": 5, "catalog": 6,
            **{"rebuild_" + name: mode for name, mode in COMPILERS.items()}}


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
        catalog.write_bytes(build_project_catalog(ROOT / "native-compiler.project.json")[1])
        invoke("forge", seed, catalog, backend, "--modules")
        verified_program(backend.read_bytes())
        if entry == "verify":
            image = invoke("call", backend, "verifier_" + platform, reader)
        elif entry in EMITTERS:
            request = root / "backend.request"
            request.write_bytes(bytes([EMITTERS[entry]]) + len(data).to_bytes(4, "little")
                                + data + backend.read_bytes())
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
