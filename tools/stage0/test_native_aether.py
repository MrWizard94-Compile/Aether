#!/usr/bin/env python3
"""Zero-Rust, zero-C, zero-linker proof of Aether's pure-Aether direct x86-64 ELF64/PE32+ compiler."""
from __future__ import annotations

import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from aether_zero import ROOT, SEED_PATH, build_project_catalog
from aeth11 import ProfileError
from forge_primitive import bounded_read, execute, forge
from verify_primitive import verified_program


PROGRAMS: list[tuple[str, bytes, int]] = [
    (
        "binary_layout",
        b"""world binary_layout

weave extend [borrow src: Bytes] -> Bytes:
  bind head <- pack16 513
  bind both <- fuse borrow head borrow src
  yield append move both 255

weave main [] -> Whole:
  bind raw <- bytes "030405"
  bind original <- call extend borrow raw
  bind changed <- poke32 borrow original 1 4294967295
  bind patched <- poke borrow changed 5 42
  bind n <- extent borrow original
  bind first <- unpack16 borrow original 0
  bind last <- unpack32 borrow patched 1
  bind mutable result <- 1
  choose same n 6:
    choose same first 513:
      choose same last 4294967295:
        revise result <- octet borrow patched 5
  yield result
""",
        42,
    ),
    (
        "slice_bounds",
        b"""world bounds

weave main [] -> Whole:
  bind neg <- difference 0 1
  bind raw <- pack64 neg
  bind full <- slice borrow raw neg 90
  bind empty <- slice borrow full 6 1
  bind mid <- slice borrow full 2 5
  bind a <- octet borrow raw neg
  bind b <- octet borrow full 8
  bind c <- extent borrow empty
  bind d <- extent borrow mid
  bind mutable result <- 0
  choose same a neg:
    choose same b neg:
      choose same c 0:
        choose same d 3:
          revise result <- octet borrow mid 2
  yield result
""",
        255,
    ),
    (
        "content_equality",
        b"""world equality

weave word [] -> Bytes:
  yield pack32 513

weave main [] -> Whole:
  bind raw <- bytes "01020000"
  bind other <- call word
  bind wrong <- bytes "01020001"
  bind shorter <- bytes "0102"
  bind mutable result <- 0
  bind x <- same borrow raw borrow other
  bind y <- same borrow raw borrow wrong
  bind z <- same borrow raw borrow shorter
  choose x:
    choose not y:
      choose not z:
        revise result <- 63
  yield result
""",
        63,
    ),
    (
        "arith",
        b"world nat_arith\n\nweave main [] -> Whole:\n  bind a <- sum 30 12\n  bind b <- quotient a 2\n  bind c <- remainder a 5\n  bind d <- product b 2\n  yield difference d c\n",
        40,
    ),
    (
        "fib_iter",
        (
            b"world nat_fib\n\n"
            b"weave main [] -> Whole:\n"
            b"  bind mutable a <- 0\n"
            b"  bind mutable b <- 1\n"
            b"  bind mutable i <- 0\n"
            b"  bind mutable nxt <- 0\n"
            b"  while less i 10:\n"
            b"    revise nxt <- sum a b\n"
            b"    revise a <- b\n"
            b"    revise b <- nxt\n"
            b"    revise i <- sum i 1\n"
            b"  yield a\n"
        ),
        55,
    ),
    (
        "gcd_rec",
        (
            b"world nat_gcd\n\n"
            b"weave gcd [a: Whole, b: Whole] -> Whole:\n"
            b"  bind mutable out <- a\n"
            b"  bind mutable r <- 0\n"
            b"  bind is_z <- same b 0\n"
            b"  choose not is_z:\n"
            b"    revise r <- remainder a b\n"
            b"    revise out <- call gcd b r\n"
            b"  yield out\n\n"
            b"weave main [] -> Whole:\n"
            b"  yield call gcd 1071 462\n"
        ),
        21,
    ),
    (
        "sum_loop",
        (
            b"world nat_sum\n\n"
            b"weave main [] -> Whole:\n"
            b"  bind mutable i <- 1\n"
            b"  bind mutable acc <- 0\n"
            b"  while less i 16:\n"
            b"    revise acc <- sum acc i\n"
            b"    revise i <- sum i 1\n"
            b"  yield acc\n"
        ),
        120,
    ),
]


class NativeCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        manifest = ROOT / "native-compiler.project.json"
        _, catalog, _, _ = build_project_catalog(manifest)
        seed = bounded_read(SEED_PATH)
        # Never execute machine code from a shared temporary cache.
        art = forge(seed, catalog, modules=True, fuel=250_000_000, work=256 * 1024**3)
        cls.seed = seed
        cls.weaves, cls.names, _ = verified_program(art)
        cls.elf_idx = next(idx for k, idx in cls.names.items() if k.endswith("_compile_elf64"))
        cls.pe_idx = next(idx for k, idx in cls.names.items() if k.endswith("_compile_pe64"))

    def test_compile_and_execute_direct_native_x86_64_binaries(self) -> None:
        with tempfile.TemporaryDirectory(prefix="aether-native-x64-") as td:
            tmp = Path(td)
            for name, src, expected in PROGRAMS:
                aeth_bytes = forge(self.seed, src)
                program, names, _ = verified_program(aeth_bytes)
                self.assertEqual(execute(program, names["main"], ()), (expected, b""), name)
                elf_bytes, _ = execute(self.weaves, self.elf_idx, (aeth_bytes,), fuel=50_000_000)
                pe_bytes, _ = execute(self.weaves, self.pe_idx, (aeth_bytes,), fuel=50_000_000)

                # Validate ELF64 header geometry across all OSes
                self.assertEqual(elf_bytes[:8], b"\x7fELF\x02\x01\x01\x00", name)
                e_type, e_machine = struct.unpack_from("<HH", elf_bytes, 16)
                self.assertEqual((e_type, e_machine), (2, 62), name)
                (e_entry,) = struct.unpack_from("<Q", elf_bytes, 24)
                self.assertEqual(e_entry, 0x400078, name)

                # Validate PE32+ header & IAT import table across all OSes
                self.assertEqual(pe_bytes[:2], b"MZ", name)
                (e_lfanew,) = struct.unpack_from("<I", pe_bytes, 60)
                self.assertEqual(pe_bytes[e_lfanew:e_lfanew + 4], b"PE\0\0", name)
                (pe_mach,) = struct.unpack_from("<H", pe_bytes, e_lfanew + 4)
                self.assertEqual(pe_mach, 0x8664, name)
                (opt_magic,) = struct.unpack_from("<H", pe_bytes, e_lfanew + 24)
                self.assertEqual(opt_magic, 0x020B, name)
                self.assertIn(b"ExitProcess\0", pe_bytes, name)
                self.assertIn(b"KERNEL32.dll\0", pe_bytes, name)

                # Directly execute generated native machine code on the host OS (zero Rust, zero Python, zero C!)
                if os.name == "nt":
                    exe_path = tmp / f"{name}.exe"
                    exe_path.write_bytes(pe_bytes)
                    proc = subprocess.run([str(exe_path)], check=False, capture_output=True, timeout=15)
                    self.assertEqual(proc.returncode, expected, f"PE32+ native execution failed for {name}")
                elif sys.platform.startswith("linux"):
                    elf_path = tmp / f"{name}.elf"
                    elf_path.write_bytes(elf_bytes)
                    os.chmod(elf_path, 0o755)
                    proc = subprocess.run([str(elf_path)], check=False, capture_output=True, timeout=15)
                    self.assertEqual(proc.returncode, expected, f"ELF64 native execution failed for {name}")

    def run_host_image(self, artifact: bytes, expected: int) -> None:
        index = self.pe_idx if os.name == "nt" else self.elf_idx
        image, output = execute(self.weaves, index, (artifact,), fuel=50_000_000)
        self.assertEqual(output, b"")
        self.assertTrue(image)
        with tempfile.TemporaryDirectory(prefix="aether-generation-") as td:
            path = Path(td) / "probe.exe"
            path.write_bytes(image)
            path.chmod(0o700)
            result = subprocess.run([str(path)], cwd=td, env={}, capture_output=True, timeout=15)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (expected, b"", b""))

    def test_native_backend_emits_both_images_without_vm(self) -> None:
        # The test entry drives the actual reader, code generator and image
        # writers. Inside the second process only the OS and our image run.
        _, catalog, _, _ = build_project_catalog(
            ROOT / "native-compiler.project.json", entry_override="selfhost/native/test.ae"
        )
        artifact = forge(self.seed, catalog, modules=True, fuel=250_000_000, work=256 * 1024**3)
        program, names, _ = verified_program(artifact)
        self.assertEqual(execute(program, names["main"], ()), (0, b""))
        self.run_host_image(artifact, 0)

    def test_byte_faults_unwind_to_entry(self) -> None:
        for expr in ("unpack32 borrow raw 1", "unpack16 borrow raw neg"):
            with self.subTest(expr=expr):
                src = f"""world fault

weave read_word [borrow raw: Bytes] -> Whole:
  bind neg <- difference 0 1
  yield {expr}

weave main [] -> Whole:
  bind raw <- bytes "00000000"
  yield call read_word borrow raw
"""
                artifact = forge(self.seed, src.encode())
                program, names, _ = verified_program(artifact)
                with self.assertRaises(ProfileError):
                    execute(program, names["main"], ())
                self.run_host_image(artifact, 254)

    def test_arena_limit(self) -> None:
        # 16,384 eight-byte allocations exactly fill 128 KiB.
        for limit, status in ((16384, 4), (16385, 254)):
            src = f"""world allocation

weave main [] -> Whole:
  bind mutable i <- 0
  bind mutable raw <- bytes ""
  while less i {limit}:
    revise raw <- pack32 i
    revise i <- sum i 1
  yield extent borrow raw
"""
            artifact = forge(self.seed, src.encode())
            verified_program(artifact)
            self.run_host_image(artifact, status)

    def test_refuses_malformed_or_unsupported_opcodes_fail_closed(self) -> None:
        text_aeth = forge(self.seed, b'world txt_mod\n\nweave main [] -> Whole:\n  bind s <- "hi"\n  yield measure borrow s\n')
        for fn_idx in (self.elf_idx, self.pe_idx):
            bad_out, _ = execute(self.weaves, fn_idx, (b"AETH\x0b\x00",), fuel=5_000_000)
            self.assertEqual(bad_out, b"")
            unsup_out, _ = execute(self.weaves, fn_idx, (text_aeth,), fuel=5_000_000)
            self.assertEqual(unsup_out, b"")


if __name__ == "__main__":
    unittest.main()
