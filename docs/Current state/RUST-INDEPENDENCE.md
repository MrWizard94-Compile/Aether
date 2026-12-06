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
