# ADR-143: Pure-Aether Direct x86-64 Compiler and Zero-Dependency C99 Native AETH-v11 VM

- **Status:** Accepted
- **Date:** 2026-12-08

## Context

Prior milestones removed `rustc` and `cargo` from routine verification and platform authoring via `tools/stage0/*.py`, while production compilation and runtime execution still relied on either the Rust host (`aether`) or the pure-Python Stage-0 interpreter (`aeth11.py` / `forge_primitive.py`). Interpreting `seed/aether_seed.aeth` inside CPython incurred ~50x–200x execution overhead on CGP/SEF modules and still left runtime execution dependent on Python.

## Decision

Deliver two concrete steps off both Rust and Python without overclaiming scope:

1. **Pure-Aether Direct x86-64 ELF64 & PE32+ Compiler (`selfhost/native/`, `native-compiler.project.json`):**
   - Written entirely in Aether (`aeth_reader.ae`, `emit_bin.ae`, `x86_64.ae`, `main.ae`, `test.ae`) and compiled by `seed/aether_seed.aeth`.
   - Lowers verified AETH v11 `Whole`/`Truth` programs (arithmetic, comparisons, branches, `while` loops, and recursive multi-weave `call`/`yield`) directly into standalone Linux x86-64 `ELF64` (`sys_exit`) and Windows x86-64 `PE32+` (`KERNEL32.dll!ExitProcess` IAT) machine-code executables with zero C compiler, zero linker, zero Rust, and zero Python at execution time.
   - Proven by `tools/stage0/test_native_aether.py` executing generated native binaries directly under Windows (`PE32+`) and Linux (`ELF64`), while failing closed on malformed or out-of-profile (`Text`/`Bytes`/`Record`) artifacts.
2. **Zero-Dependency ISO C99 Native AETH-v11 Verifier & VM (`runtime/aether_vm.c`):**
   - Single-file strictly standard C99 (`-std=c99 -O2 -Wall -Wextra -Werror`) implementing full AETH-v11 wire decoding, record schema validation, UTF-8 codepoint indexing, checked 64-bit integer arithmetic, full typed dataflow verification (opcodes `1..44`), and bounded fuel/work/live/call-frame budgets.
   - Exposes `verify`, `run`, `call`, and `forge` subcommands, proving two-generation zero-Rust, zero-Python `seed/aether_seed.ae` fixpoint convergence, SEF/CGP platform execution, and comparative native VM benchmarking via `tools/stage0/test_c99_vm.py` and `bench_platforms.py --native-vm` across both `ubuntu-latest` and `windows-latest` CI.

## Honest Scope Boundaries

- `selfhost/native/` currently targets x86-64 `Whole`/`Truth` arithmetic, control flow, and multi-weave calls; heap-allocated `Text`, `Bytes`, and `Record` programs execute through `runtime/aether_vm.c` (or Rust/Stage-0 VMs) until a native heap runtime is lowered.
- `runtime/aether_vm.c` targets the primitive + record profile (`arena_bytes == 0`, `shape_count == 0`); arena-buffer (`AETH` resource profile) and v12 task-frame/LSP workloads remain outside `aether_vm.c`.
