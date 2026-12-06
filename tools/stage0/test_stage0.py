import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from aeth11 import MAX_ARTIFACT, ProfileError, inspect
from run_whole import run

HERE = Path(__file__).resolve().parent
SEED = HERE.parents[1] / "seed/aether_seed.aeth"


def uint(value, size):
    return value.to_bytes(size, "little")


def whole(value):
    return b"\x02" + value.to_bytes(8, "little", signed=True)


def weave(name, code, params=b"", result=2, effect=0, kind=0, locals_=b""):
    return (
        bytes((len(name),)) + name + bytes((len(params) // 2,)) + params
        + bytes((result, effect, kind)) + uint(len(locals_) // 2, 2) + locals_
        + uint(len(code), 4) + code
    )


def program(*weaves):
    return b"AETH\x0b" + bytes(8) + uint(len(weaves), 2) + b"".join(weaves)


class StageZero(unittest.TestCase):
    def test_real_seed_inventory_and_main(self):
        raw = SEED.read_bytes()
        inventory = inspect(raw)
        self.assertEqual(inventory["weaves"], 72)
        self.assertEqual(inventory["instruction_count"], 24828)
        self.assertEqual(inventory["max_local_slots"], 133)
        self.assertEqual(len(inventory["opcodes"]), 40)
        plain = inventory["entrypoints"]["compile"]
        self.assertEqual((plain["weaves"], len(plain["opcodes"]), plain["direct_call_sites"]), (1, 39, 0))
        self.assertEqual(inventory["entrypoints"]["compile_bundle"]["weaves"], 14)
        self.assertEqual(inventory["entrypoints"]["compile_modules"]["weaves"], 58)
        self.assertEqual(run(raw), 0)

    def test_arithmetic_known_output(self):
        # (3 - 8) * 4 + (-1)
        code = whole(3) + whole(8) + b"\x0b" + whole(4) + b"\x0c" + whole(-1) + b"\x0a\x09"
        self.assertEqual(run(program(weave(b"main", code))), -21)

    def test_reject_invalid_container_and_wire_fields(self):
        good = program(weave(b"main", whole(1) + b"\x09"))
        for data, reason in (
            (good[:-1], "truncated"), (good + b"x", "trailing"), (bytes(MAX_ARTIFACT + 1), "exceeds"),
            (b"AETH\x0c" + good[5:], "only AETH v11"), (good[:5] + b"\x01" + good[6:], "tables"),
            (program(weave(b"main", b"\x09", kind=1)), "total guest"),
            (program(weave(b"main", b"\x09", effect=1)), "total guest"),
            (program(weave(b"main", b"\x41")), "unsupported primitive opcode"),
            (program(weave(b"main", b"\x03\x02\x09")), "Truth"),
            (program(weave(b"main", b"\x01\x01\0\0\0\xff\x09")), "UTF-8"),
            (program(weave(b"main", b"\x05\0\0\x09")), "local index"),
            (program(weave(b"main", b"\x17\x01\0\0\0\x09")), "instruction boundary"),
            (program(weave(b"main", b"\x15\x01\0\0\x09")), "call target"),
            (program(weave(b"main", b"\x15\0\0\x01\x09")), "argument count"),
            (program(weave(b"main", b"\x09"), weave(b"main", b"\x09")), "duplicate"),
            (program(weave(b"main", b"\x09"), weave(b"compile", b"\x09")), "compile ABI"),
        ):
            with self.subTest(reason=reason), self.assertRaisesRegex(ProfileError, reason):
                inspect(data)

    def test_non_executable_or_unsafe_whole_main_has_no_result(self):
        for code, reason in (
            (b"\x0a\x09", "underflow"),
            (whole(1) + b"\x09\x09", "trailing"),
            (whole(1), "terminating yield"),
            (whole((1 << 63) - 1) + whole(1) + b"\x0a\x09", "overflow"),
            (whole(-(1 << 63)) + whole(1) + b"\x0b\x09", "overflow"),
            (whole(1) * 257 + b"\x09", "stack limit"),
            (whole(1) + (whole(1) + b"\x0a") * 512 + b"\x09", "step limit"),
            (b"\x17\0\0\0\0", "outside the straight-line"),
        ):
            with self.subTest(reason=reason), self.assertRaisesRegex(ProfileError, reason):
                run(program(weave(b"main", code)))

    @unittest.skipUnless(os.environ.get("AETHER_STAGE0_REFERENCE"), "reference CLI not selected")
    def test_products_of_real_seed_agree_with_both_hosts(self):
        aether = str(Path(os.environ["AETHER_STAGE0_REFERENCE"]).resolve(strict=True))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, expr, value in (
                ("sum", "sum 4 5", 9),
                ("difference", "difference 3 8", -5),
                ("product", "product 3 8", 24),
            ):
                with self.subTest(expr=expr):
                    source = root / f"{name}.ae"
                    artifact = root / f"{name}.aeth"
                    source.write_bytes(f"world maincase\n\nweave main [] -> Whole:\n  yield {expr}\n".encode())
                    subprocess.run(
                        [aether, "forge", str(SEED), str(source), "--output", str(artifact)],
                        check=True, capture_output=True, timeout=30,
                    )
                    observed = subprocess.check_output([aether, "run", str(artifact)], timeout=30)
                    self.assertRegex(observed.strip(), rb"^Aether [0-9.]+ exited with " + str(value).encode() + rb"$")
                    self.assertEqual(run(artifact.read_bytes()), value)

    def test_cli_deterministic_and_refuses_without_stdout(self):
        cli = [sys.executable, "-B", str(HERE / "aeth11.py")]
        first = subprocess.check_output([*cli, str(SEED)], timeout=10)
        second = subprocess.check_output([*cli, str(SEED)], timeout=10)
        self.assertEqual(first, second)
        self.assertEqual(json.loads(first)["schema"], "aether.stage0.scan/v1")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "malformed.aeth"
            path.write_bytes(b"AETH")
            for cmd in (cli, [sys.executable, "-B", str(HERE / "run_whole.py")]):
                response = subprocess.run([*cmd, str(path)], capture_output=True, timeout=10)
                self.assertNotEqual(response.returncode, 0)
                self.assertEqual(response.stdout, b"")


if __name__ == "__main__":
    unittest.main()
