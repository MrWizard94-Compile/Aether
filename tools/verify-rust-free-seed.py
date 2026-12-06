#!/usr/bin/env python3
"""Prove seed reproduction with an existing Linux GNU Aether host, not Rust tools."""
import argparse
import hashlib
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
RUNTIME_LIBS = (
    "/lib64/ld-linux-x86-64.so.2",
    "/lib/x86_64-linux-gnu/libc.so.6",
    "/lib/x86_64-linux-gnu/libgcc_s.so.1",
)
SEED_SOURCE = ROOT / "seed/aether_seed.ae"
SEED = ROOT / "seed/aether_seed.aeth"
WELCOME = ROOT / "examples/welcome.ae"
LIMIT = 240


def run_probe(host: Path, bwrap: str, work: Path):
    # Fresh filesystem: no host root, toolchain, shell, package cache, procfs,
    # or executable search path. These are the only mounts. Network namespace
    # confinement is not a prerequisite or claim of this test.
    command = [
        bwrap, "--unshare-user", "--unshare-pid", "--unshare-ipc", "--unshare-uts",
        "--die-with-parent", "--clearenv", "--setenv", "LC_ALL", "C",
        "--setenv", "PATH", "/no-tools", "--ro-bind", str(host), "/aether",
    ]
    for library in RUNTIME_LIBS:
        command.extend(["--ro-bind", library, library])
    for source, dest in ((SEED_SOURCE, "/seed.ae"), (SEED, "/seed.aeth"), (WELCOME, "/welcome.ae")):
        command.extend(["--ro-bind", str(source), dest])
    command.extend(["--bind", str(work), "/out", "--chdir", "/", "--", "/aether"])

    def invoke(*args, reject=None):
        result = subprocess.run(
            [*command, *args], stdin=subprocess.DEVNULL, capture_output=True,
            timeout=LIMIT, check=False,
        )
        output = result.stdout + result.stderr
        if reject is not None:
            if result.returncode == 0 or reject not in output or result.stdout:
                raise ValueError(f"expected silent guest output and refusal for {args}: {output!r}")
        elif result.returncode != 0 or result.stderr:
            raise ValueError(f"{args} exited {result.returncode}: {output!r}")
        return result.stdout

    expected = SEED.read_bytes()
    version = invoke("version")
    if not re.fullmatch(rb"Aether [0-9]+\.[0-9]+\.[0-9]+\n", version):
        raise ValueError(f"unexpected Aether host version response: {version!r}")
    invoke("forge", "/seed.aeth", "/seed.ae", "--output", "/out/first.aeth")
    if (work / "first.aeth").read_bytes() != expected:
        raise ValueError("first seed generation differs from the checked-in artifact")
    invoke("forge", "/out/first.aeth", "/seed.ae", "--output", "/out/second.aeth")
    if (work / "second.aeth").read_bytes() != expected:
        raise ValueError("second seed generation differs from the checked-in artifact")
    invoke("forge", "/out/second.aeth", "/welcome.ae", "--output", "/out/welcome.aeth")
    actual = invoke("run", "/out/welcome.aeth")
    if actual != b"Aether" + version.rstrip(b"\n") + b" exited with 73\n":
        raise ValueError(f"unexpected independent welcome output/exit: {actual!r}")

    # A bad magic header must fail the verifier before a guest can execute.
    (work / "invalid-seed.aeth").write_bytes(b"NOPE" + expected[4:])
    invoke("forge", "/out/invalid-seed.aeth", "/welcome.ae", "--output", "/out/forbidden.aeth",
           reject=b"magic")
    if (work / "forbidden.aeth").exists():
        raise ValueError("rejected compiler unexpectedly produced an artifact")
    welcome = (work / "welcome.aeth").read_bytes()
    (work / "invalid-welcome.aeth").write_bytes(b"NOPE" + welcome[4:])
    invoke("run", "/out/invalid-welcome.aeth", reject=b"magic")
    print(f"PASS: both seed generations match SHA-256 {hashlib.sha256(expected).hexdigest()}")
    print("PASS: reproduced seed built and ran welcome (guest exit 73); corrupt compiler/program refused")
    print("Scope: prebuilt Aether host still uses the Rust VM and verifier. No Cargo/rustc inside the test root.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aether", type=Path, required=True, help="trusted prebuilt Aether Linux x86-64 GNU CLI")
    args = parser.parse_args()
    try:
        if sys.platform != "linux" or platform.machine() != "x86_64":
            raise ValueError("this probe requires Linux x86-64 GNU/glibc")
        bwrap = shutil.which("bwrap")
        if not bwrap or not all(Path(lib).is_file() for lib in RUNTIME_LIBS):
            raise ValueError("Bubblewrap and the listed Linux GNU runtime libraries are required")
        host = args.aether.resolve(strict=True)
        if not host.is_file() or not os.access(host, os.X_OK):
            raise ValueError("--aether must resolve to an executable file")
        with tempfile.TemporaryDirectory(prefix="aether-rust-free-") as directory:
            run_probe(host, bwrap, Path(directory))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
