# Aether's path off Rust

Rust independence is a product goal, not a description of today's release.
There are three separate acceptance milestones:

| Milestone | Evidence | Boundary |
| --- | --- | --- |
| Run and reproduce the seed without Rust tools | Use only an existing Aether host in a minimal filesystem. Rebuild the checked-in seed twice, compile and run a real Aether program with the result, and reject bad artifacts. | The prebuilt host still contains the Rust VM and verifier. |
| Rebuild the production host without Rust | Build a reviewable stage-0 host through a documented non-Rust path in a clean environment. Require the same wire format, verifier, VM behavior, and deterministic seed output; do not use the Rust build as a hidden input. | A small external bootstrap may still be needed and must be documented. |
| Use and maintain the production toolchain without Rust | Exercise compile, verification, execution and authoring workflows with the new host, repeat from source on supported OSes, and audit dependencies. Keep Rust comparison/recovery out of routine production builds and releases. | An optional Rust reference can remain useful without being a production dependency. |

## Repeat the first check

Run the following on Linux x86-64 GNU/glibc with Python 3 and Bubblewrap
support for unprivileged namespaces. Supply an existing trusted Aether binary
(not a Cargo wrapper or an unknown download). The test does not build it.

```sh
python3 tools/verify-rust-free-seed.py --aether /path/to/aether
```

The launcher executes the real named `forge` and verify-before-`run` routes
inside a filesystem containing only the supplied Aether CLI, required system
libraries, three read-only fixtures and a temporary output directory. No
shell, Rust compiler, Cargo, project checkout or package cache is mounted.
The seed reproduces itself without the Rust front end or Rust compiler being
invoked through these entry points. The program's expected guest output and
exit value are checked separately. Both an invalid compiler artifact and an
invalid program must be rejected, not replaced by an unchecked fallback.
No guest grants are given. This is a filesystem/tool availability check,
not a network-isolation claim or a test of every language feature. Windows
evidence is not implied.

## Next implementation boundary

Make the named forge and verify-before-run contract the first acceptance
target for a replacement host. Start with a verifier and execution profile
for the **actual checked-in seed**, not a toy program alone. A candidate must
reject invalid or unsupported inputs before guest execution, keep budget
and memory limits explicit, and preserve default-deny host authority. Prove
byte and observable equivalence against independent fixtures and the existing
host while it is still available. Do not switch default compilation, editing,
or diagnostics until their own acceptance corpus passes. A second
implementation that still invokes Rust to verify or execute the result does
not satisfy the replacement-host milestone.

## Stage-0 reference slice

```sh
python3 -B tools/stage0/aeth11.py seed/aether_seed.aeth
python3 -B tools/stage0/verify_primitive.py seed/aether_seed.aeth
python3 -B tools/stage0/run_whole.py seed/aether_seed.aeth
AETHER_STAGE0_REFERENCE=/path/to/aether python3 -B tools/stage0/test_stage0.py
```

These standard-library Python tools read the real checked-in AETH v11 seed
without invoking Rust. The scanner found **72 weaves, 24,828 instructions,
40 distinct opcodes and up to 133 local slots**. It maps statically
referenced weaves and their encoded opcodes. It does not claim that every
instruction runs. The ordinary `compile` entry is self-contained: one
weave, no call sites, and 39 distinct opcodes. `compile_bundle` and
`compile_modules` have larger call graphs (14 and 58 weaves respectively).
This makes ordinary forge the narrower first compiler execution target;
it cannot substitute for bundle or module verification.

The independent executor runs only the real seed's **`main`** and compatible
straight-line Whole programs. It checks the selected entry's stack shape and
termination before executing it, then checks signed arithmetic overflow.
It has no guest services, no jumps or calls, and no compiler invocation.
It returned the same Whole as the existing host for the seed's `main`
and for three arithmetic artifacts compiled using the real seed. Omit the
optional reference path to run the Rust-independent checks alone.

The scanner rejects unsupported format features, invalid operand encodings,
invalid local/call indices, and branch targets outside instruction boundaries.
The separate primitive verifier walks typed control flow for all 72 weaves.
It checks local initialization, move/read state, limited mutability, stack
types, equal states at joins, call signatures and terminating yields.
It rejects invalid or unreachable instructions. It caps artifact size at
1 MB, instructions at 100,000, locals at 1,024 per weave, stack depth at 256,
and retained stack-state cells at 1,000,000 per weave. These narrower caps
cover the checked seed and are not general production AETH limits. The
verifier does not model non-primitive resource lifetimes or prove runtime
bounds for arithmetic or Text/Bytes operators. It **does not execute
`compile`** and is not a replacement product host. A checked runtime for
locals, control flow, and exact Text/Bytes semantics is the next boundary.
