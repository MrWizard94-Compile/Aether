# Aether's path off Rust

Rust independence is a product goal, not a description of today's release.
There are three separate acceptance milestones:

| Milestone | Evidence | Boundary |
| --- | --- | --- |
| Run and reproduce the seed without Rust tools | Use only an existing Aether host in a minimal filesystem. Rebuild the checked-in seed twice, compile and run a real Aether program with the result, and reject bad artifacts. | The prebuilt host still contains the Rust VM and verifier. |
| Rebuild the production host without Rust | Build a reviewable stage-0 host through a documented non-Rust path in a clean environment. Require the same wire format, verifier, VM behavior, and deterministic seed output; do not use the Rust build as a hidden input. | A small external bootstrap may still be needed and must be documented. |
| Use and maintain the production toolchain without Rust | Exercise compile, verification, execution and authoring workflows with the new host, repeat from source on supported OSes, and audit dependencies. Keep Rust comparison/recovery out of routine production builds and releases. | An optional Rust reference can remain useful without being a production dependency. |

The [complete independence plan](INDEPENDENCE-PLAN.md) extends these milestones through removal of mandatory foreign language dependencies from the entire toolchain.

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
python3 -B tools/stage0/forge_primitive.py seed/aether_seed.aeth seed/aether_seed.ae --output rebuilt.aeth
python3 -B tools/stage0/forge_primitive.py seed/aether_seed.aeth examples/seed-bundle-fanin.aeb --bundle --output fanin.aeth
python3 -B tools/stage0/run_primitive.py fanin.aeth
python3 -B tools/stage0/forge_primitive.py seed/aether_seed.aeth examples/seed-modules-general.aem --modules --output modules.aeth
python3 -B tools/stage0/run_primitive.py modules.aeth
AETHER_STAGE0_FIXED_POINT=1 python3 -B tools/stage0/test_stage0.py
```

These standard-library Python tools read the real checked-in AETH v11 seed
without invoking Rust. The scanner found **90 weaves, 27,204 instructions,
41 distinct opcodes and up to 133 local slots**. It maps statically
referenced weaves and their encoded opcodes. It does not claim that every
instruction runs. The ordinary `compile` entry is self-contained: one
weave, no call sites, and 39 distinct opcodes. `compile_bundle` and
`compile_modules` have larger call graphs (14 and 76 weaves respectively).
Ordinary forge is the narrower compiler entry. The separate bundle check
exercises nested calls; it cannot substitute for module verification.

The separate Whole executor runs the real seed's **`main`** and compatible
straight-line Whole programs. It checks the selected entry's stack shape and
termination before executing it, then checks signed arithmetic overflow.
That tool has no guest services, jumps, or calls.
It returned the same Whole as the existing host for the seed's `main`
and for three arithmetic artifacts compiled using the real seed. The
reference host is not required to run these tools.

The scanner rejects unsupported format features, invalid operand encodings,
invalid local/call indices, and branch targets outside instruction boundaries.
The separate primitive verifier walks typed control flow for all 90 weaves.
It checks local initialization, move/read state, limited mutability, stack
types, equal states at joins, call signatures and terminating yields.
It rejects invalid or unreachable instructions. It caps artifact size at
1 MB, instructions at 100,000, locals at 1,024 per weave, stack depth at 256,
and retained stack-state cells at 1,000,000 per weave. These narrower caps
cover the checked seed and are not general production AETH limits. The
verifier does not model non-primitive resource lifetimes or prove runtime
bounds for arithmetic or Text/Bytes operators.

### Independent forge and self-host evidence

`forge_primitive.py` runs the real seed's single, call-free `compile` weave
or one explicitly selected framed entry after typed verification.
`--bundle` selects `compile_bundle`; `--modules` selects `compile_modules`.
They are mutually exclusive and their UTF-8 inputs are passed as opaque Text.
There is no format-based auto-dispatch and no fallback to another entry or
to Rust. It checks signed Whole and range operations,
manipulates immutable Text and Bytes, and captures guest diagnostics without
exposing guest services. It rejects a diagnostic result or an output that
fails the same primitive verifier. Only an accepted artifact is written;
an existing path is never overwritten. The compiler input identifies which
guest logic to run; the verifier does not establish its provenance or assert
that it implements the Aether language correctly.

The two-generation check executes the standalone forge command with no
external tool path or inherited Python configuration. Both generations
must reproduce the checked-in seed byte for byte; generation two must also
compile a fresh program whose independent Whole runner returns 42. The test
never takes the Rust comparator as input. The separately optional
`AETHER_STAGE0_REFERENCE=/path/to/aether` checks three ordinary source
artifacts for exact byte equality against the existing host.

The profile caps source, artifact and values at 1 MB, instructions per
invocation at 100 million, charged byte work per invocation at 32 GiB,
charged live Text/Bytes payload at 32 MiB and buffered diagnostics at 64 KiB.
Work is charged conservatively for operations such as concatenation, search,
copy and conversion; payload accounts for references in slots and operand
stack and is not a measure of total Python RSS. These are runtime bounds,
not a general OS sandbox or a networking test. Diagnostic text is escaped
before reporting. The nested call engine uses at most 64 live frames and shares instruction,
byte-work, live-payload and diagnostic budgets across all frames. Locals and
operand stacks are isolated; arguments transfer in order, and the caller
resumes only after a value returns. Tests cover the checked-in whole, chain,
and fan-in bundles with no external tool path, independently running each
result to 84; a same-length input change produces 88. The optional Rust
reference also checks exact artifact bytes. A malformed bundle is refused
without an output file.

The shipped general module fixture exercises a local dependency chain,
fan-in, a qualified workspace package and an unreachable unit. The verified
output contains only the four reachable helpers and main. It returns 85,
and a same-length requested value change returns 89. Both independently
forged artifacts compare byte-for-byte against the optional Rust reference.
Missing references, a cycle, and cross-mode invocations are refused without
an output file. These observations cover the tested primitive AETH v11
profile, not arbitrary module catalogs or other bytecode profiles.
Non-primitive AETH and full authoring workflows remain out of scope. The
production `aether` CLI and release are unchanged.

### Non-Atlas read-only text input

The separate read-only memory profile accepts an artifact with exactly one
`read_text` declaration and permits only `main` to call it. The caller
supplies one named object and at most 4 KiB of UTF-8 bytes. The guest receives
those bytes as Text after exactly one granted read; the interface never opens
a guest path and admits no write declaration. Atlas's distinct two-port
artifact policy and the default pure profile are unchanged.

The real signed level-adjustment application is independently compiled from
its existing main and Text library. Its artifact matches the product route
byte for byte and the memory test exercises accepted signed values, rejected
values, and absent or wrong grants. This establishes a second application
using an input boundary without a Rust host; it does not replace production
disk I/O, full release tooling, or the remaining non-primitive features.

### Immutable record execution in the independent runner

An opt-in record value profile decodes the existing v11 record table and
verifies exact schema IDs and primitive field types through construction,
function calls, locals and projection. The runner stores immutable record
values and charges an aggregate payload limit and the existing live/work
budgets. Invalid IDs, fields and operand types are rejected before any host
call. The default pure and Atlas-memory profiles still refuse record tables.

The actual level-report application compiles to the same artifact as the
product CLI and runs under the independent interpreter with one read-only
Text input, producing the expected typed outcome projections. This is
bounded to immutable records with primitive fields. It does not add nested
records, generic values, mutation, native disk access, or production-host
independence.

The same opt-in now verifies multi-unit artifacts that declare records in
imported libraries (`export record` / private `record`) and exchange them
across module boundaries ([ADR-134](../historical%20docs/ADR-134-cross-module-immutable-records.md)).
Gate Drill keeps its checkpoint wire bytes and [`rules.ae`](../../showcases/gate_drill/rules.ae)
/ [`event_stream.ae`](../../stdlib/event_stream.ae) units on the strict primitive
profile (`gate-drill.project.json`), while [`view.ae`](../../showcases/gate_drill/view.ae)
exports `drill_view` and `decode_view` across the module boundary to
[`console.ae`](../../showcases/gate_drill/console.ae) on the opt-in
`record_values` + read-only `Text` grant profile, producing byte-identical AETH
to the product compiler. Unblocking modular records across the seed compiler
also prepares Aether's compiler and authoring/verification modules to migrate
onto self-hosted Aether packages. Arena/record composition and records in the
Atlas-memory profile remain outside this verified route.


### Shared Text-object capability contract

The Atlas journal/snapshot and non-Atlas adjustment/report paths share one
memory adapter. The caller grants exact named UTF-8 objects, not filesystem
paths. One read (4 KiB max) is permitted; an optional distinct output
(512 bytes max) is staged at most once, only after the read. No I/O happens
in the adapter. A caller observes output after its own completion checks.
Existing bytecode profiles still verify their original exact port sets;
the shared adapter does not expand those accepted signatures.

The CMSP-directed next step is a platform-neutral event and state contract,
not an additional application runner. It needs bounded collections and
composable state, deterministic event order and explicit outcomes, and a
host adapter that carries input/output without owning gameplay semantics.
A usable first gate is replaying the same event sequence from the same
snapshot and observing identical state, terminal result and replay after
save/restore on each supported host. Use the same contract in a second
consumer before expanding the host surface. A bounded memory snapshot is
not durable filesystem save. Full language expressiveness, verified
multi-file semantic transactions, production Rust independence and
controlled live AI comparison remain separate, open tracks.


### Main-local typed buffer execution

The independent runner explicitly opts into one bounded, main-local arena
for `buffer Whole` and `buffer Truth`. The independent forge and runtime
share the verifier. This preserves the ordinary Aether source and the
existing AETH v11 artifact, including allocation and append outcomes and
the fallback value on a missed lookup. The original pure verifier continues
to reject arena artifacts; the verifier admits no ambient I/O, arena
parameter or return, record composition, table, or concurrent resource
support in this profile.

From the repository root, use a new output path:

    python -B tools/stage0/forge_primitive.py seed/aether_seed.aeth examples/arena-inventory-audit.ae --arena-buffers --output inventory.aeth
    python -B tools/stage0/run_primitive.py inventory.aeth --arena-buffers

The typed-buffer test compares six programs against product and bootstrap,
including the non-game inventory audit, full-buffer refusal, arena capacity
refusal and a preserved lookup fallback. Product and independent seed output
match byte-for-byte. Allocation is charged against one bounded arena, with
16 bytes of metadata and 8 or 1 bytes per Whole or Truth entry; the backing
arena also counts against the independent runtime's memory and work limits.
Pure helpers may take and return primitive values, but resource operands
cannot cross calls or branch edges. This is not production-host independence,
generic or nested collections, or a claim of CMSP gameplay parity.

The two-unit [inventory project](../../arena-inventory.project.json)
also composes this profile with the existing named, single-read Text grant.
The arena and its collection remain local to main; the imported stock
module operates on primitive data and has no port. This uses the same
independent interpreter and Text adapter, not a new application runtime.
The caller grants the exact object `inventory` (for example, `7 5` returns
12); the guest does not receive a path or write permission. The regular
pure and Text-only defaults still refuse these combined artifacts. The
independent forge accepts the canonical project catalog via
`--text-input-modules --arena-buffers`; the corresponding host call is
`run_text_input.run(..., arena_buffers=True)`. The product builds the same
artifact bytes and is checked for the same outcomes with an explicit
temporary input grant.

### Portable bounded event stream

The standard library's event stream uses native Aether Bytes, at most 128
fixed-width frames in insertion order. Each frame consists of one opcode
byte and an unsigned little-endian 16-bit operand. Framing and indexed
access do not attach meaning to opcodes or read the host clock. Invalid
lengths and indices return the caller's specified fallback before reading.
A checked append operation validates framing, capacity and both numeric
fields before creating a new tape; it never changes its input. An empty
result signals refusal, since every successful append creates at least
one complete frame. The replay fixture builds its own tape and exercises
this boundary as well as pre-existing bytes.
The replay fixture leaves state transition semantics to its Aether consumer;
it distinguishes reordered events and checks that a saved state/cursor
pair followed by the remaining suffix gives the same result as a full
replay. It uses the existing pure AETH verifier and runner rather than a
new application profile.

This is a small portable event collection, not generic collections,
nested records, or a durable save format. The separate [CMSP platform slice](PLATFORMS-CGP-SEF.md)
implements and checks its own bounded game-state transitions against pinned
reference behavior. That does not establish portability or gameplay parity
outside the tested platform and host paths.

### Self-hosted authoring and zero-Rust developer workflow

Beyond compiling and verifying programs, Aether now hosts its own modular
inspection, statement-editing, and exported-record renaming engine in
[`selfhost/authoring/`](../../selfhost-authoring.project.json) (`syntax.ae`,
`inspect.ae`, `edit.ae`, `main.ae`), compiled identically by the product path
and the independent Stage-0 forge without Rust ([ADR-136](../historical%20docs/ADR-136-self-hosted-authoring-and-zero-rust-self-improvement.md)).
The zero-Rust developer entrypoint [`tools/stage0/aether_zero.py`](../../tools/stage0/aether_zero.py)
drives `check`, `compile`, `run`, `project build`, `project test`,
`inspect`, digest-pinned `edit-line`, `rename-record-plan`, and
`self-host-verify` purely through `seed/aether_seed.aeth` and the Stage-0 VM,
and [`tools/stage0/self_improve.py`](../../tools/stage0/self_improve.py)
executes closed-loop self-authoring and two-generation compiler self-edition
with Rust/Cargo absent from `PATH`. Layer 2 stdlib primitives ([ADR-137](../historical%20docs/ADR-137-stdlib-layer2-json-sha256-semver-graph.md)),
SEF (`wpai-exec` + Phase 3, [ADR-138](../historical%20docs/ADR-138-sef-in-aether-and-phase3.md)),
and CMSP (`foundations`, `packages`, swept-AABB `runtime`, zero-Electron player,
[ADR-139](../historical%20docs/ADR-139-cgp-in-aether-and-unified-vision.md)) now
also run end-to-end without Rust or Node.js via
[`PLATFORMS-CGP-SEF.md`](PLATFORMS-CGP-SEF.md). Native executable lowering for heap-allocated workloads (`--native-exe`), LSP stdio service (`aether lsp`), AETH v12 task-frame runs, and full `aether.ast/v8` recovery remain in the Rust toolchain.

### Pure-Aether x86-64 Codegen and ISO C99 Native VM (ADR-143)

[ADR-143](../historical%20docs/ADR-143-pure-aether-x86-64-compiler-and-c99-native-vm.md) advances independence from both Rust and Python:

- [`selfhost/native/`](../../native-compiler.project.json) (`aeth_reader.ae`, `emit_bin.ae`, `x86_64.ae`, `main.ae`, `test.ae`) compiles AETH v11 `Whole`/`Truth` + multi-weave call/control-flow bytecode directly in pure Aether into native Linux `ELF64` and Windows `PE32+` `.exe` executables without Rust, C, Python runtime, or an external linker, verified end-to-end by [`tools/stage0/test_native_aether.py`](../../tools/stage0/test_native_aether.py).
- [`runtime/aether_vm.c`](../../runtime/aether_vm.c) provides a zero-dependency ISO C99 (`-std=c99 -O2 -Wall -Wextra -Werror`) full typed dataflow verifier and VM for opcodes `1..44` (`verify`, `run`, `call`, `forge`), proving a two-generation zero-Rust, zero-Python `seed/aether_seed.ae` fixpoint and native SEF/CMSP execution in [`tools/stage0/test_c99_vm.py`](../../tools/stage0/test_c99_vm.py).

### Running the native code generator as an Aether-built executable

The direct x86-64 path now lowers AETH v11 Bytes literals, fuse, append,
extent, octet, slice, pack16/32/64, unpack16/32, poke, poke32 and content
equality. The PE writer uses binary constants for its fixed names. This
lets the backend compile its own reader, instruction generator and both
image writers with the test entry point.

Run from the repository root on x86-64 Linux or Windows.

```sh
python -B tools/stage0/aether_zero.py project test native-compiler.project.json
python -B tools/stage0/test_native_aether.py -v
```

The first command runs the Aether test under Stage-0. The second uses the
Python Stage-0 VM and checked-in seed to build and run the initial compiler.
It compiles the backend with the test entry into a native executable and
launches that executable in a fresh directory. Inside that process, Aether
code reads a fixed AETH program returning 42, generates machine code, wraps
it in ELF64 and PE32+ in memory and checks both bodies against independently
specified instruction bytes. No language VM, C library or linker is needed
in that process. Separate tests execute generated programs on the host OS.

**Limits.** Only lower already verified, trusted inputs. The native table
reader is not a verifier or sandbox. This path requires a parameterless
Whole main. Equality requires a directly preceding value producer and no
branch directly into the comparison. The private calling convention uses
a single stack-backed 128 KiB arena for Bytes operations, with a four-byte
length per allocation. Literals live in the image. Temporary results remain
allocated until exit. Invalid stores, invalid unpack operations and arena
exhaustion return status 254, which can coincide with a guest exit value.
There is no native fuel meter or general recursion limit. Existing numeric
overflow and division traps do not provide VM diagnostic parity.

The native test entry has no external file access. It cannot accept new
source, verify arbitrary input, or regenerate the full compiler. A host-free
release still needs an Aether verifier, bounded reusable memory for the
seed workload, remaining seed operations including Text, explicit OS I/O
and a native source-to-compiler rebuild repeated to byte equality. Retain
the reference hosts until those checks and the production CLI, authoring
and recovery suites pass on each supported OS.
