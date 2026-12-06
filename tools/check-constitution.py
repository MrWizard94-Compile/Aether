#!/usr/bin/env python3
"""Check an explicit offline checkout against Aether's reproducible gate pin."""
import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path

PIN = Path(__file__).resolve().with_name("constitution-pin.txt")


def main():
    try:
        sha, digest = PIN.read_text(encoding="ascii").split()
        if not re.fullmatch(r"[0-9a-f]{40}", sha) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("invalid Constitution pin")
        location = os.environ.get("WPAI_CONSTITUTION_ROOT")
        if not location:
            raise ValueError("set WPAI_CONSTITUTION_ROOT to a verified Constitution checkout (see AGENTS.md)")
        root = Path(location).resolve(strict=True)
        verifier = root / "tools" / "check-frozen-load.py"
        if verifier.is_symlink() or hashlib.sha256(verifier.read_bytes()).hexdigest() != digest:
            raise ValueError("canonical verifier bytes do not match Aether's pin")
        return subprocess.run(
            [sys.executable, "-I", "-B", str(verifier), "--root", str(root), "--sha", sha],
            check=False,
        ).returncode
    except (ValueError, OSError, RuntimeError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
