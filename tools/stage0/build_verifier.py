"""Migration-only builder for the pinned Aether stdin verifier."""
from hashlib import sha256
from pathlib import Path
import argparse
import subprocess
import tempfile

from aether_zero import ROOT, SEED_PATH, build_project_catalog
from seed_inventory import PINS, READER_SHA256
from verify_primitive import verified_program


def build(vm: Path, platform: str) -> bytes:
    """Generate a checker from project sources only. Never lower stdin."""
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
        image = invoke("call", backend, "verifier_" + platform, reader)
        if not image.startswith(magic):
            raise ValueError("native verifier emission failed")
        return image


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vm", type=Path, required=True)
    parser.add_argument("--platform", choices=("windows", "linux"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    image = build(args.vm, args.platform)
    with args.output.open("xb") as stream:
        stream.write(image)
    if args.platform == "linux":
        args.output.chmod(0o700)
    print(sha256(image).hexdigest(), args.output)


if __name__ == "__main__":
    main()
