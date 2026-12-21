# Complete Aether independence

**Execution plan v1 · 18 December 2026 · proposed engineering sequence**

Aether is independent when an offline user can start with a trusted Aether
binary and Aether sources, rebuild the entire toolchain, change it, verify
the change, run programs and produce the next distribution using only
Aether and the operating system. The proof must work on Windows x86-64 and
Linux x86-64 separately. Windows is a first-class acceptance target from the
first native change. A failure on either host keeps the joint claim open.

**Resume here.** Start at **I01**. No implementation row is accepted by
publishing this plan. Read [the task rules](../../AGENTS.md), check the
current remote, inspect the [work queue](#work-queue) and apply the
[resumption procedure](#resumption-procedure). The existing product remains
the default. This plan authorizes no release, destructive migration, new
guest authority or change in constitutional law.

## Define the boundary before measuring it

| Allowed final input | Excluded from every required final path |
|---|---|
| Processor, firmware, OS loader, documented system calls and OS services, hardware drivers, filesystem, terminal, a pinned Aether-built starting image, Aether source, data and test vectors | Rust/Cargo, C/C++ or their language runtimes, Python, Node, JVM, .NET, LLVM, assemblers, external linkers, interpreters, package managers, shell scripts, prebuilt foreign object files, hidden network fetches and machine-specific caches |
| OS-provided Windows APIs for process, file, console, virtual memory and supported security services, explicitly enumerated per release. Linux kernel ABI and documented loader surface only | Treating an installed compiler, runtime DLL, user-space library or child command as an OS primitive simply because a machine ships it |
| Optional observers outside the proof environment, including debuggers and legacy comparison hosts | A build, verification, install, maintenance, test, release or recovery step that quietly invokes an observer |

Required implementation source is Aether. Inline instruction encodings
written and reviewed in Aether are legitimate backend code. Neither embedded
foreign executables nor foreign-generated source disguised as byte arrays
qualify. Enumerate every binary constant, explain its origin and test its
meaning. Keep generated files reproducible from their maintained sources.

A machine needs an initial executable. Publish its source, exact digest,
target, build ancestry and offline recovery procedure. Test recovery with
the previous independently retained image. A full rebuild from raw hardware
with no initial program is a separate trust question. A fixed point alone
does not prove a trustworthy first compiler.

**Scope of compatibility.** Inventory the entire product before freezing a
release. Users may explicitly supply a foreign library to an interoperability
feature. The base distribution, compiler, tests and maintenance must never
need one. Exercise that ABI with an Aether-built test library. Preserve
explicit compatibility exports such as C output as isolated options where
authorized. No advertised workflow may silently disappear, require a legacy
tool, or be relabeled optional to make the audit pass. A mandatory legacy
dependency blocks final acceptance until replaced. Any incompatible product
change requires an explicit Director decision and migration proof.

## What exists and what it proves

Baseline [5a08351](https://github.com/MrWizard94-Compile/Aether/commit/5a08351a1f760e368d1fe8c430c130d5b2481db2).
These observations describe that revision. Remeasure them whenever the
seed, compiler, verifier, host ABI or artifact format changes.

| Evidence | Measured boundary | Consequence |
|---|---|---|
| [Seed source](../../seed/aether_seed.ae) | 423,681 bytes, SHA-256 `23ce1fa728839ec347209851625fef304f874e95b218a1f93ff50b5436c460c3` | A single owned copy exceeds today's 131,072-byte native arena. Input mapping alone cannot solve temporary allocation. |
| [Seed artifact](../../seed/aether_seed.aeth) | 113,752 bytes, SHA-256 `7725d9f5bea1f4e892dba4e1f55b60bcf13dc362594f120699a5ed11985f2f51` | AETH v11, 90 weaves, 27,204 typed instructions, up to 133 slots and 52,725 code bytes per weave. |
| [Stage-0 verifier](../../tools/stage0/verify_primitive.py) and [reader](../../tools/stage0/aeth11.py) | Seed uses 41 primitive opcode IDs, 1–42 except 20. Named entries include compile, compile_bundle and compile_modules. | Whole-file coverage and per-entry reachability both matter. Opcode presence says nothing about semantic parity. |
| [Aether native backend](../../selfhost/native/) and [test](../../tools/stage0/test_native_aether.py) | A hosted build produced a Linux process which lowered a fixed input returning 42 and inspected ELF and PE bodies. | No external input, production verification, reusable allocation or native full rebuild was proved. PE inspection is not Windows execution. |
| [Current product](../../MANIFEST.md), [claims](CORE_CLAIMS.md) and [independence evidence](RUST-INDEPENDENCE.md) | Rust product, Python Stage-0, C99 VM and Aether authoring modules have different coverage. | Keep each reference available for differential testing until its replacement passes. No voting by majority when references disagree. |

The immediate native opcode gap for this seed includes push_text (1),
speak (8), join/measure/glyph/cut (16–19), encode/decode/seek/number
(32–35). Also cover render (20) for other programs. Existing same (14)
needs type-directed semantics, checked arithmetic needs full error parity
and the current exit code 254 is ambiguous. Do not infer that supporting ten
more IDs alone is sufficient.

### Reproduce the baseline during migration

These are observer commands for existing tools. They must have Aether-owned
equivalents before the final proof. Use a clean revision, record tool versions
and keep outputs outside the checkout.

```text
python -B tools/stage0/aeth11.py seed/aether_seed.aeth
python -B tools/stage0/verify_primitive.py seed/aether_seed.aeth
python -B tools/stage0/aether_zero.py self-host-verify
python -B tools/stage0/aether_zero.py project test native-compiler.project.json
python -B tools/stage0/test_native_aether.py -v
python -B tools/stage0/test_stage0.py -v
python tools/check-constitution.py
```

Use the pinned Constitution checkout for the last command. Include the
existing full repository gate and OS matrix before accepting a replacement.
Do not report a listed command as executed without its result. Resolve
actual entry names and flags at the candidate revision.

## Architecture and order of construction

Build one **Aether-written verified execution path** first. Generate a native
host containing the verifier, bounded AETH interpreter, compiler driver,
image writers and OS adapters. Use the checked-in Aether seed as data under
that host to compile new source. Keep direct native lowering for supported
applications and for building the next host. This avoids making every guest
feature a prerequisite for native machine-code optimization. Every stage
must be able to rebuild the stage it depends on.

1. While the old hosts exist, compile the new host's Aether modules into
   verified AETH using the existing seed. Run the Aether backend under a
   reference host to produce the first native image H0. Record every tool
   involved. H0 is a migration artifact, never the final independence proof.
2. Keep the host source within a documented seed-compilable subset. Put
   machine-specific behavior behind small typed internal adapters. Emit
   their machine instructions from reviewed Aether routines and bind them
   only when building the trusted host. Do not expose raw memory or system
   calls through ordinary guest names or untrusted metadata. Verify call
   targets, entry signatures, relocations and all bounds before emission.
3. H0 verifies and executes the seed, frames the host source catalog itself,
   compiles the next host, verifies its AETH and runs the Aether backend to
   emit H1. H1 does the same to make H2. Verify the seed and host loops
   separately. No stage may copy a predecessor or read expected outputs.
4. H1 and H2 must be independently runnable without the migration host.
   When the subset grows, first land producer and consumer support in the
   previous language subset, then migrate source in a separate change.
   Maintain a tested upgrade route from the last accepted image.
5. If a proposed feature requires itself to compile, stop that change.
   Write the smallest equivalent using existing Aether, validate it in both
   generations, then remove the temporary implementation. Escalate any need
   for a permanent external bootstrap or change to the language contract.

## Work queue

This table is the single scheduling authority for this program. A row is a
gate, not a suggested commit size. Split a row by operation, failure class
or platform into reviewable changes with tests. Preserve its exit conditions.
All rows start OPEN. Future updates replace OPEN with a link to immutable
acceptance evidence only after the entire row passes. Dependencies are
conjunctive. Choose the earliest unblocked row. Work outside the critical
path only when it helps an open gate or a required check is pending.

| ID | Needs | Deliverable and primary owner in Aether | Required positive and negative evidence | State |
|---|---|---|---|---|
| I01 | — | Freeze dependency and behavior inventory from CLI dispatch, Cargo graph, Stage-0, native backend, CI and shipped distribution. | Reconcile command, opcode, target, dependency and test counts. An unclassified command, missing export or changed seed hash fails the inventory. | OPEN |
| I02 | I01 | Freeze v11 seed profile, binary layout, private calling convention, budgets, error packet and adapter boundary. | Independent fixtures for each entry and fault. Bad version, signature, length, target and ambiguous status cannot pass. | OPEN |
| I03 | I02 | Replace the partial native reader with a bounded Aether decoder and structural validator. | Parse the full seed and real backend. Refuse truncation at each field, duplicate names, illegal flags, out-of-range references, trailing bytes and jumps inside immediates. | OPEN |
| I04 | I03 | Aether typed worklist verifier with checked control flow and explicit trust boundary. | Match all seed instructions and accepted fixtures. Reject inconsistent joins, use after move, incorrect calls, missing yield, unreachable code and resource excess before output or execution. | OPEN |
| I05 | I02 | Aether runtime allocator and immutable value ownership on both ABIs. | Exact fit, one byte over, alias mutation, nested calls, partial construction failure and repeated reclamation. Demonstrate bounded peak on seed-sized data. | OPEN |
| I06 | I04, I05 | Implement primitive semantics, Unicode, error propagation and deterministic budgets in Aether. | Exercise all 42 primitive IDs by success and applicable failure category. Cross-check normalized faults, outputs, moves, limits and termination. | OPEN |
| I07 | I06 | Implement verified AETH interpreter and named forge dispatch in Aether under the reference path. | Execute three compiler entries on real source, bundle and module catalog. Refuse forged or wrong-signature compiler and malformed output with no fallback. | OPEN |
| I08 | I04, I05 | Implement host-only OS adapters, startup, streams, safe paths, grants and atomic output on both hosts. | Real file round trips, partial reads/writes, Unicode paths, denied access, interruption and redirected paths. No ambient guest access or leftover candidate files. | OPEN |
| I09 | I06, I08 | Extend native lowering for the complete host subset, ELF64 and PE32+ with checked relocation and entry. | Execute both native builds on their real OS, including deep calls and nontrivial inputs. Reject unsupported lowering before producing runnable bytes. | OPEN |
| I10 | I07, I09 | Produce H0 and a standalone native driver for verified compile, forge, modules, bundle, run and verify. | With all other language tools absent compile an unseen valid input, execute it, reject a malformed one and verify a second different output. | OPEN |
| I11 | I10 | Rebuild the seed and host twice from source inside the isolated environment. | Equal full bytes per target, source-change control, failed-input control and recovery using the previous image. Trace all dependencies. | OPEN |
| I12 | I11 | Complete language, VM, compatibility readers, resource and task semantics. | Pass every retained language and wire fixture, including failure, cancellation, budget and compatibility cases. No silent downgrade. | OPEN |
| I13 | I11 | Replace Rust single-file diagnostic veto and bootstrap recovery with Aether front-end validation. | No new false acceptance or rejection. Match location, diagnostic, formatting, structure and export contracts, including malformed and unused exports. | OPEN |
| I14 | I12, I13 | Migrate projects, workspaces, packages, registry and optional foreign interoperability. | Resolve only authorized graphs, preserve locks, reject tampering, preserve offline operation and test the explicit ABI without installing a foreign toolchain. | OPEN |
| I15 | I12, I13 | Migrate authoring, LSP, test, benchmark, CLI reporting and recovery commands. | Compare complete packets, stale edits, no-write failures, framing, exit status and real editor sessions. Every developer command in I01 has a replacement. | OPEN |
| I16 | I12, I14, I15 | Validate all native targets and real downstream workloads against frozen references. | Host runs on Windows and Linux, target-specific evidence for all promised cross outputs, independent SEF, CMSP and OPB cases plus a non-project application. | OPEN |
| I17 | I16 | Make the build, verification, test, package, install, update, rollback and recovery workflows Aether-owned. | Two fresh offline installations per primary OS, empty caches, denied foreign tools, reproducible builds and successful rollback after interrupted update. | OPEN |
| I18 | I17 | Audit dependency closure, repeat independent reproduction and qualify the default switch. | Zero unexplained inputs or mandatory foreign tools. All gates green on the exact candidate, clean-room rebuild by a fresh session and documented adoption decision. | OPEN |

**Milestones.** I04 establishes a verifier for the seed profile. I10 proves
standalone use. I11 proves self-reproduction for a bounded toolchain.
I18 alone can support the full product claim. No percentage based on gates
closed or source lines translated is a measure of independence.

## Engineering instructions by gate

### I01–I02 · Inventory, controls and compatibility

**First execution packet.** Start in [the reader](../../tools/stage0/aeth11.py),
[verifier](../../tools/stage0/verify_primitive.py), [native compiler](../../native-compiler.project.json)
and [driver](../../apps/aether-cli/). Generate a deterministic inventory from
the current seed and backend catalog. Record the hash of every input and the
exact observer command. For each reachable instruction list ID, operand
format, input/output types, fault behavior, entry reachability, current
verification and execution providers, native support and fixture IDs.
Measure maximum slots, instruction count, literal, artifact, live memory,
copy volume, frame depth, wall time and output size by workload. Mark missing
measurements unknown. Cross-check the decoder with an independent fixture
and the C or Rust reader. Remove one row and mutate one seed byte in isolated
copies to prove stale or incomplete coverage fails. Deliver the inventory
and its check before changing the runtime. Use an existing observer during
migration, then port this check to Aether in I17.

Next enumerate actual CLI dispatch and aliases, environment keys, schemas,
accepted versions, package assets, each build or release script, transitive
libraries and target-specific code paths. Compare help with dispatch and
the test corpus. Include dormant fallback paths and error paths. Record
one disposition per dependency with owning gate, consumer, replacement,
observable test, evidence and last supported version. A discrepancy opens a
case. A tool observed only during migration still needs an explicit exit.

Freeze the ABI in a reviewed design note and validation matrix before
adopting it. Specify integer width, sign, overflow and division behavior,
endianness, alignment, representation, lengths and encoding, nullable
values, borrow duration, register preservation, stack alignment, scratch
space, ownership transfer, failure cleanup, version negotiation and budget
charging. Give successful values, guest faults, verification failures and
host errors different machine-readable results. Test legitimate 0, 254,
255, negative and large Whole values independently of OS exit codes.
Keep wire-compatible output unchanged unless a versioned migration is
approved. Distinguish old-format read support from new-format emission.

### I03–I04 · Verify before any execution

Develop the verifier in the existing seed subset under the reference host
first. It can operate on immutable Bytes with bounded worklists during
bring-up. I04 measures the acceptance decisions, not native performance.
If reference memory limits prevent the full-seed run, advance I05 from I02
and use its bounded storage. Keep I04 open until the real seed passes.
Re-run the identical verifier suite on the standalone driver at I10.

- Begin with the narrow pure v11 seed and backend surface. Keep the existing
  [native table reader](../../selfhost/native/aeth_reader.ae) internal to
  trusted inputs. A successful parse alone cannot authorize execution.
- Validate section sizes by remaining bytes before allocating or indexing.
  Decode each instruction once. Build exact instruction-boundary and function
  tables. Reject invalid types, modes, literals, counts, call arity, jump
  destinations, fallthrough, unsupported effects and host imports. Validate
  entry signatures separately from ordinary function validity.
- Propagate typed operand stacks, allocated and live locals, mutability,
  moved values, borrows and permitted effects across every edge. Match states
  at joins. Check returns and reachability. Use verified type information to
  lower equality, including branches and calls. Never guess from a preceding
  instruction. Test loops with valid and conflicting back edges.
- Bind verification results to immutable bytes, policy, format and budget.
  Hand the exact verified image to execution. If bytes or policy change,
  reverify. Attempt mutation after verification and a stale-cache replay.
  Protect every CLI route, user-selected compiler, generated artifact,
  workspace member and recovery entry. No implicit bootstrap on rejection.
- Bound parser work, state growth and diagnostics separately from guest
  fuel. Initial reference limits include 1,000,000 artifact bytes, 256
  functions, 100,000 instructions, 1,024 slots, 256 operand entries and
  1,000,000 retained stack cells. Confirm applicability against each
  contract before adopting values. Exercise limit minus one, exact and plus
  one where representable. Test malformed counts without allocating their
  claimed payload. Capture the first divergent byte offset and state.

### I05–I07 · Memory, Text and the actual compiler workload

Use small Aether-managed frame storage for short-lived values and reusable
bounded backing storage for escaping immutable objects. Begin with explicit
ownership and checked reference counts for acyclic objects. Preserve borrow
lifetimes through aliases, moves, early exits and returned slices. Use
copy-on-write only with proven uniqueness. Define a separately reviewed
policy before admitting cycles. Record total committed bytes, peak live
bytes, allocation count, retained backing storage, largest value, copied
bytes and failed requests. Deny executable data pages and writable code.

Avoid a new bootstrap cycle. Specify how Aether expresses storage operations
using the existing subset or a narrowly sealed internal primitive. Prove
the existing seed can compile its declarations and the previous backend can
emit the implementation before migrating the verifier or interpreter.
A native-only primitive needs an equivalent bounded reference behavior for
migration tests. Fail on unbound calls. Never give an ordinary module access
by spelling a reserved name.

Test empty data, aliasing, self-concatenation, nested returns, overlapping
views, out-of-memory at each allocation, repeated compile failures, long
chains and a large value followed by a tiny retained slice. Repeat one
successful and one failing workload at least 100 times in one process.
Require zero residual guest allocations after each teardown and a bounded
steady-state host footprint. Record separate high-water and retained
figures. Never count cumulative copying as live memory. Fix quadratic
growth with measured builders or chunked storage before raising limits.

Match the [language contract](AETHER_0.11.md) and reference behavior for
UTF-8 validity, scalar indexing, combining characters, supplementary
characters, embedded zero, CRLF, empty needles, invalid sequences, negative
indices and integer syntax. Preserve octet sentinel, slice clamping, checked
pack/poke ranges, signed division and remainder, zero divisor and signed
minimum edge behavior. Exercise partial multibyte reads and exact diagnostic
limits. No locale, clock, host path or platform newline may change AETH.

Use an explicit bounded interpreter frame stack. Charge work before
allocation, execution and scans. Observe fuel, work, live data, diagnostics
and call depth independently. The existing Stage-0 default and compiler
project budgets differ. Reproduce both before establishing named profiles.
A timeout, OOM, crash or truncated log is a failed run. A different budget
creates a separate result. Validate compiler diagnostics and output bytes
separately. Exercise compiler-as-input, caller-selected compiler and each
named forge route from the public entry, including a valid program returning
a nonzero result.

### I08–I10 · OS boundary and native driver

| Concern | Windows x86-64 | Linux x86-64 |
|---|---|---|
| Startup | PE32+ sections, imports, relocations, loader flags, entry alignment, shadow space, stack probing, nonvolatile registers and unwind behavior | ELF64 segments, file and memory sizes, alignment, process stack, syscall clobbers, non-executable stack and page permissions |
| I/O | Explicit wide path conversion, long paths, spaces, non-ASCII names, redirected handles, CRLF, sharing and reparse points | UTF-8 policy, invalid path bytes, short operations, interruption, descriptors, symlinks and rename boundaries |
| Memory and errors | Reserve/commit/release, guard pages, handle teardown and immediate OS error capture | Mapping, protection, unmapping, page rounding, allocation failure and error translation |
| Acceptance | Run PE on a clean Windows host without SDK, developer shell or language runtimes | Run ELF in a minimal filesystem with no interpreter, compiler or dynamic language runtime |

Separate trusted driver access from guest grants. Read only named inputs,
bound before reading, keep input handles stable, prevent traversal and
link escapes, respect case and alias collisions, reject inherited privilege,
and commit verified output atomically in the destination filesystem.
Test disk full, write denial, interrupted rename, stale digest, existing
destination, concurrent change and temporary-file substitution. The old
output must survive failure. Deny network, environment, time, arbitrary
libraries and ambient filesystem access unless explicitly allowed by the
existing command contract. Keep OS adapters behind the same test suite.

Exercise loops, recursion, mixed scalar and buffer parameters, large frames,
branch displacement boundaries, invalid relocations, constants, stack
alignment and arithmetic faults against the interpreter. Validate executable
headers and import tables independently. Run each binary on its target.
Do not use an emulator, hosted comparison, header inspection or a successful
cross-link as a substitute for target execution. Reject formats outside
the verified native profile. Preserve the current product route until its
replacement clears every dependency.

I10 should be usable by a person with only a native executable, the verified
seed and a text editor. Test two unrelated programs supplied after the image
is built. Change a literal, introduce a syntax error, corrupt the seed, omit
the input grant and swap the output path. Validate stdout, stderr, result,
artifact digest and filesystem effects separately. A hidden fallback fails
even if the produced bytes match.

### I11 · Reproduction experiment

Let S be the seed source, B0 its reviewed artifact, T the complete Aether
host sources, and H0 the migration image. Freeze paths, order, arguments,
target, format, policy and environment. Use independent empty output
directories and a new process for each generation.

| Step | Permitted inputs | Required output |
|---|---|---|
| 1 | H0, B0, S | Verified B1 compiled from S |
| 2 | H0, B1, T | Newly compiled, verified host AETH A1 and native H1 |
| 3 | H1, B1, S | Verified B2 compiled from S with H0 inaccessible |
| 4 | H1, B2, T | Verified A2 and H2 with no migration tools |
| 5 | H2, B2, S, T and new fixtures | B3, A3, H3, successfully executed programs, correct negative results |

Compare B1, B2 and B3 to each other and B0 for an unchanged seed contract.
Compare A1–A3 and H1–H3 byte for byte within each target and configuration.
Require portable AETH to match across hosts. Native formats differ by target.
If intentional compiler changes alter the baseline, review and pin the new
expectation separately before accepting the loop. Compare unsigned payloads
before external signing and verify signatures separately. Never erase
unexpected differences with a normalization filter.

Run in two independently provisioned roots with different paths, file
order, timezone and locale. Remove caches, inherited search paths and all
unapproved tools. Capture process children, loaded modules, filesystem,
network attempts and input/output hashes externally. Include a deliberate
forbidden dependency in a disposable control to prove the observer detects
it. Verify a changed function affects its consumer, a missing module fails,
a corrupted artifact is refused and a restored source restores the original
bytes. Compare against an independently constructed reference chain during
migration. Preserve provenance and state the residual bootstrap-trust risk.

On mismatch, retain the first divergent input, byte offset, decoded section,
source unit, type state and both command transcripts. Reproduce on the same
revision, minimize without modifying originals and stop promotion. Do not
use a stale passing build to continue the chain.

### I12–I16 · Product parity

Use the [manifest](../../MANIFEST.md), [claims register](CORE_CLAIMS.md),
[roadmap](ROADMAP.md) and current dispatch as independent inventory sources.
Map every item to a test and target. An absent test is work to implement.
The following rows are mandatory coverage groups, not a replacement for
the per-command inventory.

| Surface | Migration work | Acceptance examples |
|---|---|---|
| I12 language and VM | Retain v4–v10 compatibility reads where promised, v11 default and v12 task emission. Cover records, structured results, effects, generic operations, layouts, arenas, typed buffers, comptime, host calls, error paths, nurseries and resources. | Legacy fixtures, cross-module values, malformed layouts, illegal moves, fuel, deterministic scheduling, cancellation, checkpoint, release exactly once, failure during teardown. |
| I13 compiler integrity | Reimplement the ADR-133 single-file rejection behavior independently in Aether. Preserve seed-only framed routes, full recovery AST and diagnostics contracts. | Compare valid and invalid corpora including line and column, nested control flow, unused public exports called by name, missing private names, duplicate declarations and invalid imports. Keep the [export regression](COMPILER-INTEGRITY-2026-12-06.md). |
| I14 projects and packages | Port manifest discovery, authorized module catalogs, bundle profiles, dependency resolution, deterministic lockfiles, workspaces, local packages, cache, publish/install and verify. | Reordered manifests, cycles, duplicate aliases, traversal, wrong package identity, stale locks, tampered bytes, concurrent writes, offline reinstall and clean recovery. |
| I14 optional integrations | Preserve signed registry, trust store, certificate and transport behavior with audited Aether implementations or documented permitted OS services. Isolate foreign ABI and compatibility export options. | Standard known-answer and invalid-signature vectors, wrong issuer, expiry, revocation where specified, replay, denied network and denied library. Use disposable local fixtures. No live keys or publication. Obtain specialist review before trusting new security implementations. |
| I15 AI and human authoring | Port inspection, format, structure, AST recovery, statement edits, cross-file rename and transactions from [authoring](../../selfhost/authoring/) and remaining Rust paths. | Byte-stable JSON packets, deterministic plans, private-symbol isolation, rename collisions, stale digest, interrupted multi-file change, rollback, unchanged unrelated files and recompile after edit. |
| I15 developer tools | Preserve help, version, check, run, test discovery, reports, benchmarks, LSP framing, diagnostics, hover, definitions and project-aware resolution. | Drive real stdin/stdout including partial and malformed frames. Verify no accidental writes, deterministic results, exit codes, JSON and JUnit consumers and clean shutdown. |
| I16 targets | Inventory the M35j target matrix in [native.rs](../../crates/aether-core/src/native.rs). Preserve promised behaviors for x86-64 Windows, x86-64 Linux, AArch64 Linux and x86-64/AArch64 Darwin. | Native host gates stay mandatory on Windows and Linux. For other triples preserve documented cross-output guarantees and label link-only evidence. No claim of runtime support without execution. No new mandatory Mac runner solely for this plan. |
| I16 applications | Pin [SEF and CMSP](PLATFORMS-CGP-SEF.md) fixtures and a representative OPB graph/recovery workload. Include unrelated applications exercising binary data, Unicode and cross-module errors. | Compare actual replay/state digests, recovery after interruption, deterministic results, resource use and grant refusal. Never import an application-specific protocol into the compiler to make a demo pass. |

Test the new compiler on its own source through the same editing and
workspace paths. Perform a small reviewed semantic change, inspect the diff,
rebuild, observe changed behavior, revert in an isolated copy and recover
the original digest. Keep sibling repositories read-only. If a sibling or
target is unavailable, mark that evidence open and continue independent
work. Do not claim neural performance gains from compiler portability.

### I17–I18 · Distribution, recovery and retirement

1. Supply Aether-owned build, test, verification, package, manifest, update
   and repair commands. Bootstrap once from the retained native image.
   Walk the entire dependency graph including test discovery, release
   scripts, generated tables, compressed data, documentation needed for
   recovery, code signing interfaces, installers and emergency rollback.
   CI may invoke a binary and collect evidence. A user must be able to run
   the same acceptance suite without CI, Python, a shell script or Cargo.
2. Build twice from clean, locked-down OS images. Install to a new path
   under an ordinary user, use a path with spaces and Unicode, simulate
   missing configuration, upgrade from the prior distribution, interrupt
   the update, restore, verify and uninstall without touching user work.
   Test a corrupt current image and offline recovery with no package cache.
3. Generate an allowlist of every loaded component and required file with
   hashes, license/provenance, origin, role and owning gate. Inspect static
   imports, dynamic loads, child processes and attempted network access.
   Test installed and portable layouts. Reject unknown providers, host
   bridges, foreign runtime code linked statically, and undeclared fallback.
   A source scan or an empty PATH alone is insufficient.
4. Compare sizes, cold/warm compile and rebuild time, peak committed memory,
   allocator high-water, copy volume, throughput, diagnostics latency and
   recovery time against I01 on matched hardware. Predeclare budgets per
   workload before optimizing. Record CPU, RAM, OS, power mode, sample count,
   median, tail and raw runs. Separate cold starts from warmed repetitions.
   Include a constrained Windows machine. If no agreed performance limit
   exists, publish measurements and keep performance claims open. Never
   trade away correctness or safety to win a timing comparison.
5. Run existing and replacement gates side by side. Switch one route at a
   time behind an explicit opt-in until all parity rows pass. Qualify the
   entire default path with the old hosts physically absent. Archive legacy
   references and historical evidence separately from the distribution.
   Preserve prior working revisions. Do not delete independent regression
   coverage when retiring an implementation.
6. Require an independent fresh-context reproduction using only documented
   inputs. Record exact release candidate, checks, rollback trigger and
   operator. Seek explicit authorization for publishing a release, signing
   with real credentials or retiring a supported interface. A source commit
   is not release authorization. Re-run the proof on the final released
   payload when authorized. A failed installation, parity drift, unexplained
   dependency, privilege expansion or nonreproducible rebuild blocks adoption
   and restores the previous verified distribution without rewriting history.

## Resumption procedure

The executor is an AI. Treat memory, previous summaries and generated
checklists as navigation aids. The current user instruction, verified
governance, actual files and reproducible evidence control decisions.

1. **Recover state.** Resolve accepted law and project pin separately.
   Capture remote main, optional staging, current SHA/tree, uncommitted work,
   open PRs, workflow runs and sibling pins. Read the active queue row,
   its dependencies, latest failed case and affected contract. Compare
   against the last checkpoint. Preserve other writers' work. A changed
   dependency invalidates affected passes until rechecked.
2. **Choose one observable change.** Identify the actual consumer, owning
   files, path from public entry, acceptance and rejection cases, independent
   expected results, resource cap and rollback. Read only necessary code
   initially, then follow transitive callers and tests. Copy no large corpus
   into the context window. Keep logs and generated binaries outside source.
3. **Establish the baseline.** Run the smallest real reproducer and affected
   existing checks before editing. Separate a pre-existing failure from a
   regression by rerunning the unchanged revision under identical conditions.
   For new behavior first demonstrate the missing behavior or rejection.
4. **Implement and falsify.** Make a narrow change. Run boundary, negative,
   differential and integration tests. Keep a withheld corpus separate from
   development examples. Inject a controlled fault into a disposable copy
   and verify the new test fails for the expected reason. Read raw failures,
   including stderr and process status. Review privilege, cleanup, ABI and
   deterministic output separately from implementation.
5. **Audit from a clean state.** Rebuild with caches absent. Compare the
   whole diff to the stated scope. Re-read the relevant contract without
   relying on the implementation's explanation. A second pass by the same
   model is a self-review. Do not represent it as independent review.
6. **Publish and observe.** Follow current WPAI branch and publication
   rules. Re-fetch before writing, integrate drift without force, rerun
   affected checks, publish the reviewed tree, verify the remote tree and
   mirror, then observe checks for that exact revision. Use only main and
   optional staging. Avoid interrupting active validation. A superseded run
   is not a pass. Never create an unattended PR or assume a queued job ran.
7. **Checkpoint and continue.** Record results before changing tasks,
   approaching a context limit, starting a long build or handing off.
   Continue the earliest authorized unblocked work. No automatic cadence,
   spending, external communication or release is implied by this plan.

### Decision authority and stopping rules

The implementing session owns its narrow change, tests, documentation,
evidence and handoff. Resolve ordinary implementation details locally.
When two designs pass the same semantics, prefer the one with fewer trusted
operations, then lower measured resource use, then simpler maintenance.
Record rejected options only when they affect future interoperability,
safety or reversibility. An independent reviewer must be able to repeat the
decision using the same fixtures. A separate session must recheck trust
boundaries, the stage transition and final acceptance from clean inputs.
Review requirements do not grant permission to spawn agents.

Do not ask the Director to choose routine file names, internal algorithms
or test data. Escalate conflicting product requirements, new spending,
credentials, changes to public guarantees, destructive actions and external
release decisions. State the exact blocked action, competing evidence,
available options and recommended choice. Continue unaffected work.
A missing tool or runner blocks the evidence it actually supplies.
No elapsed time, model confidence or quantity of documentation closes a gate.

### Failure controls for AI execution

| Failure mode | Required response |
|---|---|
| Lost context or conflicting instructions | Reconstruct from Git and evidence, state the conflict, preserve user changes and ask only when a material decision cannot be resolved. |
| Hallucinated command, option or library | Confirm in dispatch and help, execute a minimal input and capture the observed result. A proposed command is never proof of implementation. |
| Agreement between two implementations sharing a bug | Use hand-computed vectors, independent decoders and metamorphic checks. A renamed local must preserve results. A changed exported result must affect a caller. Identify shared code before claiming independence. |
| Unproductive retries | After two identical failures preserve the smallest case, compare known-good inputs and change the hypothesis. After a second failed approach document the blocker, try an independent route and advance unrelated ready work. Never loop on unchanged commands except intentional monitoring. |
| Context pressure or long generated diffs | Keep one checkpoint per active gate. Reference exact file paths, symbols, digests and artifact locations. Split generated output from reviewed source. Re-read boundaries after compaction. |
| Budget exhaustion or slow hardware | Start with fast smoke tests, bound parallelism, measure before scaling, resume expensive runs from verified artifacts. Retain full release checks. No paid API or remote model dependency. |
| Green tests from a shortcut | Delete caches, deny old hosts, vary inputs, inspect invoked processes, test an adversarial case, and prove an intentional defect is detected. No fixture-specific return values or silent fallback. |
| Scope creep or perpetual planning | No new framework, language feature or planning gate without a failing required case and named consumer. When a row has enough evidence, close it and move on. |
| Uncertain merge, interrupted write or runner outage | Inspect remote state before retrying. Preserve a recoverable candidate, distinguish provider outage from test failure, record the missing evidence and resume at the earliest incomplete check. |

### Evidence and handoff contract

For each implemented case record the following in a compact, versioned
evidence entry linked from the gate. Reuse the project's existing workflow
record where fields overlap. Do not create an endless chronology or commit
sensitive traces. The following is a field specification, not a test result.

| Group | Required data |
|---|---|
| Identity | Gate, case ID, contract reference, platform, source commit, canonical law SHA, reviewed tree or scoped file hashes, tool versions and dependency pins |
| Experiment | Inputs and hashes, expected result and independent origin, actual command or entry, environment allowlist, limits, negative control and rollback |
| Outcome | Exit, diagnostics, stdout, outputs and hashes, memory/work, duration, effects, first mismatch, log location, status and verification scope |
| Handoff | Changed files, unresolved assumptions, outstanding targets and check URLs, last good revision, smallest reproducer, next action and exact stopping condition |

Use **PASS**, **FAIL**, **BLOCKED** or **UNMEASURED** per case and target.
Only PASS closes required evidence. An explicit contract exclusion must
explain the reason and identify its authority. Never let a changing count of
tests conceal a dropped case. Evidence added after a candidate references
the earlier immutable code tree. Revalidate any intervening substantive
change. Do not require a commit to contain its own future hash.

### Final acceptance decision

A fresh executor must be able to answer all of these with reproducible
evidence on each required platform.

- Can I disconnect the network, remove all foreign language tooling and
  runtimes, and build the next complete distribution using Aether alone?
- Can I change the compiler source, see the new behavior, revert it and
  recover the exact previous output without a cached or hidden host?
- Can I verify and reject malformed source, artifacts and grants before
  execution, with the same limits and diagnostics users rely on?
- Can I perform every supported development, application, maintenance and
  recovery workflow, including the work needed to keep Aether independent?
- Can I identify every trusted input, reproduce the result from a previous
  image and recover if the current compiler is broken?

Any unanswered item keeps the independence claim open. After acceptance,
rerun dependency closure on every new provider or target and the complete
reproduction and recovery suite for every release candidate.

## I01 execution record · 18 December 2026

Partial evidence against 7decb2bf39c17f9696283b0713273c6e865256f7. I01 remains open.
From the repository root on Linux, run

```sh
python -B tools/stage0/seed_inventory.py
python -B tools/stage0/test_stage0.py SeedInventory StageZero.test_real_seed_inventory_and_main StageZero.test_real_seed_typechecks_all_encoded_weaves StageZero.test_actual_seed_emits_unused_exports_and_binds_called_exports -v
gcc -O2 -std=c99 -Wall -Wextra -Werror -o /tmp/aether_vm runtime/aether_vm.c
/tmp/aether_vm verify seed/aether_seed.aeth
```

Nine focused tests passed. The original reader allows absent compiler entries.
The inventory now requires all four and checks exact vocabularies even on
equal-count substitution. Both single-byte changes, a renamed modules entry,
and missing, duplicated or reassigned units were rejected. A handwritten
render witness covers ID 20 outside the seed. Its first expected output
incorrectly included a newline. The speak implementation emits exactly 42
as two ASCII bytes. Two Linux reports matched byte for byte (SHA-256
`cace349c12e83a7deb98576257144612175d2ebaa84e31070058ce4ee3ad5e69`).

The C99 VM verified 90 weaves. For each source in the export regression,
running the VM's forge command with the seed, source and output path gave
identical bytes to Python forge, preserving spare and main under LF and
CRLF with and without a call. A scratch C decoder also matched all 27,204
(name, byte offset, opcode) tuples. This last comparison is exploratory,
outside the permanent suite. No Windows or full gate result inferred.

The observer hashes the source, artifact, catalog, seven units and Python
providers. Null fields are unknown. Static reachability does not establish
execution. Next, reconcile every native lowering with a positive or rejection
fixture, starting with call (21). Remove a classification to demonstrate
failure. CLI, dependency, fallback, fault and resource inventories remain open.
Reverting this packet removes only observer, tests and record.

## I01 native opcode inventory · 18 December 2026

Baseline 1729d366fa0e37ac8f99af2184525bab7bfd5be9. I01 stays open.

The direct x86-64 backend previously produced ELF and PE images for a
truncated call and an argument-count mismatch. A target equal to the
weave count raised an unpack32 error. The backend now checks the caller's
code boundary, target and arity before using target metadata. Frames must
also have enough local slots for their parameters. This is a structural
check only. Full stack and type verification remains required.

Run from the repository root

```sh
python -B tools/stage0/seed_inventory.py
python -B tools/stage0/test_stage0.py SeedInventory -v
python -B tools/stage0/test_native_aether.py -v
```

Linux local results were six inventory and eight native tests passing.
Two reports had SHA-256
`eacc8d2aa2a839dd738f96f96bcbb198bd188230c4014029986b9507007be390`.
All 42 primitive IDs now have an expected native disposition and fixture.
For 31 IDs the named program contains the instruction and its host image
runs with the expected result. This is static presence in a passing case,
not a dynamic trace or complete semantic parity. For 11 IDs, each typed
guest contains only one unsupported ID and both emitters return no image.
Removing a classification or replacing it with a duplicate fails the check.

The call controls cover a forward reference, three truncations before
another weave, two invalid targets, a wrong argument count and a missing
parameter slot. Malformed images are never executed. Reverting this change
alone would restore the defective call handling. Retain the controls if
reworking the backend.

Next, enumerate CLI commands and aliases from the actual dispatcher and
compare against an independent expected set. Delete one alias to demonstrate
rejection. Provider, fallback, fault, packaging and resource accounting
remain open. Native support for the full compiler seed is unproved.

## I01 CLI routes and checked compilation · 18 December 2026

Baseline 85da999a97bea65327311d8ea7da0a08c7ee1af9. I01 remains open.

```sh
python -B tools/stage0/cli_inventory.py
python -B tools/stage0/test_stage0.py CliInventory SeedInventory -v
```

Nine tests passed locally on Linux. Two reports matched SHA-256
`935a8e93b41990eb3dd8f05bccf660eada04185ee17148621f85468a4e085737`.
The observer checks 53 dispatcher leaves plus early help. It tracks help
aliases and trailing flags, the legacy --product option on four routes,
compile modes, bench --list and compare, and first provider calls for 14
routes. Other provider fields are null. Shared project arms have distinct
record, weave and transaction actions. Count benchmark selections as modes.

Baseline usage omitted three registry actions and workspace edit-lines
from the invocation list. Three project rename lines were joined to the
preceding line by literal backslash-n text. The CLI now separates the lines
and documents native object, LLVM IR, LLVM object and legacy product options.
The Rust test command_help_preserves_individual_usage_lines checks rendered help.

Ordinary default check and compile still require the Rust validator.
The seed supplies success bytes. Either rejection prevents output at
present_checked_result. Framed inputs bypass that decision. Explicit
--bootstrap selects a separate path. No claim about deeper fallbacks follows.

The observer reads the current Rust layout statically. It checks a reviewed
dispatcher digest and five core functions after newline normalization.
Even formatting changes there require review. Inspect the actual branches
and update cases before refreshing a digest. Ten mutation controls cover
missing aliases, changed or duplicate routes, handler and option drift,
missing usage, reversed shared routing and a provider added only on error.
Revert the packet together to restore the previous help and test imports.

Next, trace the native tool selectors from lower_verified_aeth_to_native_object
and lower_verified_aeth_to_llvm_object through environment overrides, defaults
and missing-tool errors. Require a negative control for an unlisted fallback.
Transitive providers, runtime coverage, packages and resource accounting
remain open.

Run 50443335074 flagged Rust formatting in the new help test. The correction
applies rustfmt's array layout. The digest above reflects the corrected Rust
source and two Linux reruns. All nine focused tests passed again.

## I01 native tool discovery · 19 December 2026

Baseline bf4dffcc0d52f90dc1e4b33bf0cfb8299bdceaeb. I01 stays open.
This packet observes the Rust CLI and corrects probe documentation.
It leaves tool selection unchanged.

```sh
python -B tools/stage0/cli_inventory.py
python -B tools/stage0/test_stage0.py NativeToolInventory CliInventory SeedInventory -v
```

Two Linux reports matched SHA-256
`b1c805391c35b24e2b686bb8804c5790d3c5250d69bcffedb118bbee3f64a101`.
Eleven tests passed locally. The compiled CLI test requires the absolute
AETHER_STAGE0_REFERENCE supplied by the Windows and Linux Stage-0 CI step.
It skipped locally. Its temporary empty search directory preserves the
parent environment. It checks source and IR output, missing tools, missing
configured names, the probe gate, cross linking and unsupported targets.
No compiler is installed or removed by this test.

The report covers seven consumers, 11 process construction sites, five
environment keys and five target triples. Seven isolated mutations check
candidate order, an extra LLVM candidate, env drift, target substitution,
an unlisted selector, an error-only retry and a changed process invocation.
Review the production native.rs digest on any change, including comments.
The digest guards branches outside the narrow source patterns.

| Consumer | Observed selection | Absent provider |
|---|---|---|
| C source and LLVM IR | Rust text emitters | No external driver needed |
| Host C object and executable | First successful --version in cc, clang, gcc, clang.exe, gcc.exe order | AE-NATIVE-004 |
| LLVM object | clang, clang.exe, llc, llc.exe | AE-NATIVE-004 |
| Cross executable | Nonempty AETHER_CC, then clang discovery, then host C search. Retry two flag forms on the same driver | AE-NATIVE-007 |
| Dual execution pilot | Host C search | Return cc_available=false |

**Open discrepancy.** The probe accepts configured names without checking
their usability. Its hermetic mode requires a C compiler name and allows
discovery. AETHER_NATIVE_TARGET changes the probe report. The executable
route takes its explicit target from the CLI. The host emitters ignore the
probe overrides. An explicit host target returns to the host route. Do not
treat probe success as evidence of a usable or isolated build environment.
I09 owns direct image emission. Retained export compatibility still needs
a disposition before I16. Compiler-internal linker calls, SDKs, implicit
libraries and last supported tool versions are unmeasured.

Next, reconcile Cargo workspace members, package identities, lockfile edges,
build scripts and target dependencies. Inject a dependency only in a target
table to test omission detection. Reverting this packet removes the observer
extension, controls and documentation together.

## I01 Cargo graph · 19 December 2026

Baseline 8c74558862db54237724123c15a36c63e50e1c33. I01 remains open.
The migration observer uses Python 3.11+ tomllib. The first command reads
the reviewed files without Cargo. The second adds metadata for the current
rustc host and requires a populated Cargo cache. It uses --frozen.

```sh
python -B tools/stage0/cargo_inventory.py
python -B tools/stage0/cargo_inventory.py --host
python -B tools/stage0/test_stage0.py CargoInventory NativeToolInventory CliInventory SeedInventory -v
```

The lockfile has 97 identities and 182 edges. Three workspace members make
11 dependency declarations including the core's development dependency
on the 0.36.0 FFI pilot. The CLI and core are 0.37.0. No workspace member
declares a build script or has an implicit build.rs. The seven direct
registry dependencies reach all 94 registry identities. Resolve syn and
webpki-roots by version. Do not add overlapping closure sizes.

| Direct dependency | Locked identities including self | Exclusive to this root |
|---|---:|---:|
| ureq | 66 | 52 |
| ed25519-dalek | 36 | 13 |
| serde_json | 11 | 4 |
| sha2 | 10 | 0 |
| serde | 7 | 0 |
| rand_core | 5 | 0 |
| libloading | 3 | 2 |

The path ureq → rustls → ring → cc exposes a native build dependency.
The CI test checks the ring build edge, Cargo custom-build targets and
the Windows-specific libloading edge. It prints an I01 Cargo host summary.
Metadata shows resolution and target declarations. It cannot establish
actual build-script effects or which code ships. The report maps each
registry identity to its direct roots and proposed migration owners.
Last supported versions remain undecided.

Two local Linux static reports matched SHA-256
`5e73ca68a4de9b862febe21045ef2943518f91305dbf3386e60041ea451366a6`.
Seventeen focused tests passed. The two tests requiring a built reference
skipped locally. Stage-0 CI supplies AETHER_STAGE0_REFERENCE. Controls
include target-only dependencies, explicit and implicit build scripts,
feature changes, ambiguous and substituted edges, and partial metadata.
Review changed manifests and lockfile before updating the byte pins.

Next, reconcile the build and release scripts with packaged assets.
Introduce a helper used only on the repair path and require detection.
I17 must replace this observer before retiring Python and Cargo.
Reverting this packet removes the observer, its tests and this record.

## I01 preview packaging and recovery · 19 December 2026

Baseline fe3bd8e8188571c1fc87c2035585716466a20051. I01 and I17 remain open.
The reviewed entry point is tools/aether-gate.ps1 -Mode release. It uses
PowerShell, Python, Git, Rust and Cargo before staging. The preview is a
local folder. Direct and cached pkg install operate on source projects.
They do not install the toolchain. The consumer still needs PowerShell
and a Rust-built CLI. No public release or license change is implied.

```sh
python -B tools/stage0/preview_inventory.py
python -B tools/stage0/preview_inventory.py --package dist/aether-0.37.0-tp
python -B tools/stage0/test_stage0.py PreviewInventory CargoInventory NativeToolInventory CliInventory SeedInventory -v
```

The first command inventories six scripts, five recursive trees, four
individual copies and two generated files. The second compares every file
to the checkout and built host executable, then reconciles the checksum
manifest. Run after staging in the same clean checkout. Review script
changes before updating pins, including helpers used only on failure.

Two local Linux policy reports matched SHA-256
`26a66fef1299c601098325dcdc55939a353fe83ebb3fdcf4c144ba03c0101ffc`.
Nineteen focused tests passed locally. Three integration tests require
AETHER_STAGE0_REFERENCE and skipped locally. Stage-0 CI uses a frozen Cargo
release build and a private staging tree with two additional test assets.
It exercises replacement, hidden and nested checksum entries, unlisted-file
rejection, injected promotion failure, byte comparison and consumer replay.
The recovery-only script mutation is rejected without invoking the helper.

The old packager assumed a Windows executable and removed the preceding
folder before collecting the payload. Both scripts previously skipped
hidden files and all nested SHA-256SUMS names. Now only the root manifest
is excluded. The new preview runs its consumer checks before the old
directory moves. A caught second rename failure restores the prior folder.
A hard stop between renames can still leave a previous-* folder in dist.
Preserve that folder for recovery. Crash restart, concurrent publishers,
user data migration, repair and uninstall remain unqualified. An old
package folder is still replaced on success. Keep user outputs elsewhere.

Next, inventory CI and release-only helpers outside these six scripts,
including environment inputs and shipped support scripts in recursive trees.
Keep the preview controls when migrating the lifecycle to Aether.

Run 50507376201 staged 3,289 files per host including two fixtures. Linux
passed. On Windows the verifier sliced an expanded path using the length
of a short temporary path and falsely identified -tp/aether.exe as extra.
Both scripts now derive relative paths from filesystem objects and omit
only the root checksum list. The original exact-name assertions remain.
The corrected Linux policy report digest is
`4a1a31e50a739e2dd10faba1dd94ef6633bbf3730ae582421ae6d8d052478b6e`.

## I01 CI and shipped support files · 19 December 2026

Baseline 7485b2f975a471dcb903026368edbb084143a764. I01 remains open.

```sh
python -B tools/stage0/ci_inventory.py
python -B tools/stage0/ci_inventory.py --package dist/aether-0.37.0-tp
python -B -W error tools/stage0/test_stage0.py CiInventory PreviewInventory CargoInventory NativeToolInventory CliInventory SeedInventory
```

The first command reads the reviewed CI workflow and 53 source files.
It reconciles 23 direct scripts with the preview gates, C VM source and
local Python imports, including the authoring benchmark path override.
It records three pinned external checkouts, four action references, eight
workflow environment names and indirect reads including the legacy CMSP
override. It never captures environment values. Script changes can affect
the graph even when workflow text stays unchanged. Review workflow syntax,
helper identities and environment inputs before refreshing expectations.

The second command verifies package membership and bytes before classifying
support files by extension. The staged verifier is an execution dependency.
Other bundled scripts may be archival or illustrative. The report leaves
their execution unmeasured. Stage-0 logs counts by suffix for the real
preview fixture. Dynamic imports, computed names, action internals and
generated scripts still need execution evidence.

The observer exposed an invalid escape in the journey test's embedded
Python judge. A raw outer string preserves the intended regex. Two local
Linux reports matched SHA-256
`eb47180576d9336f862d7fae892ffa110014bdc733b0dda5c1c35a6423d5c791`.
Twenty-three focused tests passed with warnings treated as errors. Three
built-workspace checks skipped locally. Controls include an extra cleanup
command, helper omission, an undeclared environment read, changed tool
version and support-file classification. Revert the observer and tests
together to undo this packet.

Next, measure the I01 seed workload baseline for compile, compile_bundle
and compile_modules, including frame depth, retained payload and copy cost.
Keep measured values separate from static estimates and budget counters.

## I01 seed workload measurements · 19 December 2026

Run these from the repository root with Python 3.11 or newer.

```sh
python -B tools/stage0/seed_workloads.py
python -B -W error tools/stage0/test_stage0.py SeedWorkloads CiInventory
```

The observer runs the checked seed on a sum returning 42, the fan-in
bundle returning 84 and the general module catalog returning 85. Each
uninstrumented forge includes verification of the seed and output. Its
single elapsed sample excludes file reads and application execution.
The observed forge must emit identical bytes. The application must run
silently and return its expected Whole. Tests pin inputs, outputs and
deterministic counters. CI now tracks 54 helper files.

| Entry | Instructions | Peak frames | Peak local slots | Peak unique payload (B) | Logical results (B) | Charged work | Artifact (B) |
|---|---:|---:|---:|---:|---:|---:|---:|
| compile | 9,013 | 1 | 133 | 273 | 2,164 | 6,461 | 50 |
| compile_bundle | 65,832 | 4 | 151 | 2,616 | 34,096 | 104,581 | 219 |
| compile_modules | 984,728 | 11 | 174 | 2,776 | 537,641 | 3,429,010 | 255 |

Windows CPython 3.14 observations. The peak payload counts each distinct
Text or Bytes object reachable from live primitive locals and operand
stacks once, in UTF-8 or raw bytes. Python object sharing can vary by
host. The report separates payload immediately before root return from
the artifact retained by the caller. It excludes plans, host temporaries,
object headers and allocator capacity. The charged live limit counts
aliases and uses conservative Text weights.

Logical result volume counts each producing operation once, including
identity slices and empty joins. Loads and transfers add no bytes. Work
charges also cover scans and conservative multipliers. Physical copies,
allocator use and resident memory remain unknown. The module case produced
367,916 bytes from joins and 160,765 from cuts. Measure those operations
on larger and rejected inputs before choosing storage or rewriting the
compiler. These three fixtures establish neither worst cases nor native
performance. I01 remains open.

The optional observer is confined to the migration interpreter. Revert
its hooks, observer, CI helper registration, tests and this section
together to restore the prior measurement surface.

## I01 larger and rejected workloads · 19 December 2026

Run `python -B tools/stage0/seed_workloads.py --extended` to add 24
dependent increments to each existing main expression. Each paired
negative changes the final indentation to one tab and updates the framing.
The ordinary and catalog cases return AE-SEED-003. The bundle parser
rejects the unit earlier with AE-SEED-016. All three return empty Bytes.
Compare the full diagnostics and output against the uninstrumented seed.

Use `--allocations` for a separate tracemalloc pass around execute after
verification and argument preparation. The table records one Windows
CPython 3.14 sample in bytes. The peak includes prepared interpreter
plans. After-return includes the result tuple. Neither sample measures
RSS, physical copying, native allocator use or cumulative allocation.
The tracer must be idle on entry and is stopped even when a guest faults.

| Entry and outcome | Instructions | Logical results | Traced peak | After return | Main |
|---|---:|---:|---:|---:|---:|
| compile accepted | 124915 | 89411 | 1550147 | 707 | 66 |
| compile rejected | 97880 | 80428 | 1550147 | 372 | — |
| bundle accepted | 196056 | 125108 | 1962656 | 748 | 108 |
| bundle rejected | 37346 | 1438 | 153179 | 188 | — |
| modules accepted | 1340870 | 3707848 | 2406489 | 784 | 109 |
| modules rejected | 1315647 | 3696182 | 2406488 | 244 | — |

Joins account for 3,363,481 logical bytes on the valid catalog and
3,362,943 on the rejected one. Budget for both paths. These are bounded
fixtures. A missing name in a separate exploratory source reached a seed
unpack16 fault, already distinguished from structured diagnostics in
[the seed profile](SEED_PROFILE.md). Do not count it as a diagnostic.

`SeedWorkloads.test_scaled_entries_and_rejection_packets` hashes sorted,
compact ASCII JSON of the six rows excluding peak_unique_payload,
before_root_exit and traced_python_bytes. A mismatch means platform drift
or changed behavior. Compare each field, inputs, diagnostics, and executed
results on both hosts before updating the SHA-256 after a reviewed change.
Revert the observer extension, tests and this section together. I01 stays
open pending further inventory and independent reader checks.

## I01 independent structural cross-check · 19 December 2026

[The Aether primitive reader](../../selfhost/primitive_reader.ae) accepts
immutable Bytes. It checks the closed primitive v11 envelope, names, types,
modes, mutable flags, parameter slots, lengths, instructions, UTF-8 scalar
encoding, calls and branch boundaries. Each 15-byte internal row holds a
little-endian name length offset (u32), arity (u8), slots (u16), code start
and exclusive end (u32 each). Target bits use the least significant bit
first. Offsets in the branch operands are relative to the current weave.
`scan_primitive` returns an instruction count or zero for structural refusal.
`inspect_wire` counts rows only. Neither result authorizes execution.
A host resource fault is a separate error. The existing typed verifier
remains authoritative and no release path changed.

After building the migration C99 VM as in CI, run

```sh
python -B tools/stage0/test_c99_vm.py --vm ./target/aether_vm --require-vm C99VmTests.test_aether_primitive_reader
python -B tools/stage0/test_stage0.py SeedInventory CiInventory
```

Use the .exe suffix on Windows. The test compiles the reader from source
using the seed. It runs the Aether procedure on both migration interpreters
against the seed (27,204 instructions), compiled native backend (3,624)
and reader itself. It checks truncations, bad tags, invalid Unicode,
call targets, jumps into operands, boundary alignment and limits for
artifact size, weave count, slot count and instructions. The inventory
hashes the reader and observer and records operation faults separately
from the common fuel and typed-stack checks. Revert this packet as a unit.
The inventory is still open. Verification of effects beyond the primitive
profile and independent execution are outside this cross-check.

## I01 typed parity witness · 19 December 2026

Run the same C99 reader test above. After structural validation the Aether
`verify_primitive` entry checks main and the optional compiler signatures,
slot initialization and mutability, moves, scalar and call operands, yields,
fallthrough and full reachability. A positive instruction count is a
comparison result for this immutable input. Zero rejects it. Resource
failures in the host remain errors. No result is cached or used to run
untrusted inputs. This is a differential witness for I01 and early verifier
work. The I02 ABI, I03 and I04 gates remain open.

The decoder marks branch targets. Only targets can join two paths. A
first arrival records the full incoming slot and stack state in a chained
table indexed by the low eight offset bits. The comparison includes the
full offset, so collisions do not merge distinct targets. A conditional
branch defers its target while processing fallthrough. Revisiting an equal
state closes the path, and a different one fails. Every distinct reached
instruction contributes incoming depth to the per-weave cell budget.
The checked instruction count must match the reached count and at least
one yield must be reached. Each history and pending buffer has a 1 MB cap
and can reject otherwise valid, very branch-heavy input. Immutable buffer
copies and repeated operand decoding remain migration costs.

The suite compares the real seed, reader and native backend on both
migration VMs, plus malformed programs, a nonsequential path, branch joins,
back edges and stack and retained-cell limit neighbors. It also compiles
the reader to a native image for the current host using the Aether backend.
The image must return 42 after verifying a small embedded program and
rejecting its altered return signature. This is a bounded native smoke
test. The complete seed has not run through that native verifier. The
current 128 KiB monotonic arena does not meet that requirement.
Revert the typed reader, cross-check and inventory entry together.

## I01 reconciled inventory and reader compatibility · 19 December 2026

Run the following in a tracked checkout with Python 3.11+ and Git. The
second command requires the locked Cargo dependencies available offline.

```sh
python -B tools/stage0/migration_inventory.py
python -B tools/stage0/migration_inventory.py --list-rust
python -B -W error tools/stage0/test_stage0.py MigrationInventory SeedWorkloads CiInventory PreviewInventory CargoInventory NativeToolInventory CliInventory SeedInventory
```

The [joined inventory](../../tools/stage0/migration_inventory.py) records
54 product routes, 9 Python driver routes, 4 C99 commands, 42 primitive
operations, 5 native targets, 97 Cargo identities, 182 dependency edges,
25 schemas and 32 required preview paths. Rust reads v4 through v12.
The primitive subset is v11. Edit protocol identity and matching AST
identity are separate fields. The 23 direct CI helpers reach 55 reviewed
files. The additional 17 tools include the Windows-only PowerShell
self-host benchmark, which invokes Rust tests and inspects compiler and
Cargo versions. Research-only script bytes remain separate from actual
CI consumers.

The current source has 323 Rust test declarations. Windows Cargo lists
322 because the dangling symlink test has a Unix guard. The listing check
compares a multiset of unqualified names and retains duplicates. There
are 214 Python functions named test_* among active tools and directly
reviewed helpers, including utility functions. The 46 project manifests
contain 19 test-unit references with possible reuse. These are distinct
source and discovery counts. Use the platform jobs for execution results.
An intentional change to a count requires review of the changed declarations
and the matching assertion in MigrationInventory. CI's graph is reviewed
separately. The observer itself retires with the other migration tools.

The seed alone previously accepted names and comments that the product
validator rejected. The compatible reader now yields 10,302 bytes from
default product compilation, bootstrap and the seed on the C99 VM. Set
AETHER_STAGE0_REFERENCE to the built product CLI to exercise product parity.
The C99 test and the product test share READER_SHA256 in seed_inventory.py.
For a reviewed source or compiler change, compare all three full outputs
on both systems before updating that digest over the raw AETH bytes.
A mismatch can indicate platform drift. Never repin an unexplained delta.

For maintenance, the typed state has a sentinel byte, one byte per local
(0 uninitialized, 1 live, 2 moved) then operand types. The scalar table
uses one big-endian pair per opcode. Nibbles encode inputs in stack order
and the last nibble encodes the result, with zero meaning absent. Special
transfers bypass this table. Join rows hold the previous one-based link,
relative PC, state width and state bytes. Keep the checks with the source
and revert the inventory and paired tests together if rollback is needed.

## Verifier allocation pressure · 19 December 2026

The reader at 6df56f2 stored 965 distinct destination entries in the seed's
compile weave even though their incoming states compared equal. Keep the
first complete state per weave and encode only that exact state as a zero
length in the history. All real states have a sentinel, so this encoding
is unambiguous. Compare every other state in full. The saved state is
immutable. Each instruction-boundary bitmap now accumulates 128 bytes
before concatenation. Tests revisit different states in one hash bucket
and exercise targets crossing a bitmap block.

One instrumented Stage-0 run per step on Windows CPython 3.14, same seed
and verify_primitive entry. Values are bytes except for the instruction count.

| Reader | Instructions | Logical results | Charged work | Peak unique payload |
|---|---:|---:|---:|---:|
| 6df56f2 | 18,051,012 | 137,587,308 | 240,479,913 | 407,368 |
| Shared first state | 18,100,194 | 63,374,135 | 92,428,573 | 161,322 |
| Plus bounded bitmap blocks | 18,209,002 | 41,209,360 | 70,456,015 | 161,322 |

Use the C99 reader test above and read the Seed verifier workload line.
The CI guardrails are 50 million logical result bytes, 80 million charged
work and 500,000 unique payload bytes, all exclusive. These are regression
limits for this fixture. They make no latency or host memory guarantee.
The optimized 10,529-byte reader was compared across all three compilers
on Windows and replaces the earlier hash. Revert the reader, digest and
cost assertions together if behavior diverges.

## Native result ambiguity and checked arithmetic · 19 December 2026

The legacy images return guest results as process exit codes. A successful
254 collides with the byte guard, and a POSIX exit cannot carry a signed
64-bit value. Preserve that existing interface. To exercise the private,
opt-in AER1 pilot on verified inputs, use

```sh
python -B tools/stage0/test_c99_vm.py --vm ./target/aether_vm --require-vm C99VmTests.test_native_whole_report_transport
python -B tools/stage0/test_native_aether.py -v
```

Use aether_vm.exe on Windows. The Aether backend exports report_linux and
report_windows for the migration host. Each requires a previously verified
program in the existing native subset. No guest receives a file or OS
capability. The trusted entry writes a single 16-byte record to redirected
standard output. Require process success and the exact record length before
decoding. Bytes 0–3 are ASCII AER1, 4–7 are a little-endian u32 status,
8–15 are a little-endian signed Whole. Status zero admits every Whole.
Status one requires the canonical fault detail 254. report_kind returns
-1 for malformed data and success_bytes returns an empty value on any
failure. Truncation, concatenated records, unknown versions and unknown
status/detail combinations fail closed. A failed or incomplete write
returns transport status 74 when the OS returns control. A signal,
abnormal termination or missing result is also a host failure.

The checked x64 wrapper owns R15 for the return stack, R14 for the bounded
byte cursor and the carry flag at handoff. A normal checked return clears
carry and preserves RAX. Faults restore the wrapper stack, set RAX to 254
and set carry. Checked addition, subtraction and multiplication test signed
overflow. Division and remainder reject zero and signed minimum divided
by -1 before IDIV. The Linux shim writes to descriptor 1. Windows calls
GetStdHandle, WriteFile and ExitProcess with separate shadow space and
an explicit byte count. Neither route invokes a shell. The test compares
both image formats, runs the local format and tests output denial.

This is a narrow I02 ABI experiment. Verification rejection occurs before
lowering. A full error taxonomy, startup, partial I/O recovery, stack and
allocation limits, and standalone compiler execution remain open. Revert
the native helpers, tests and related inventory count together. The
measured backend at this step contains 44 weaves and 4,117 instructions.

## Checked frame cleanup · 19 December 2026

The checked x64 route now saves the incoming byte cursor below the operand
stack. A verified yield leaves one value. Scalar results rewind the entire
frame. A returned Bytes pointer below the saved cursor or outside the
allocation region is a caller value or literal and stays valid. For a
frame-owned return, copy its four-byte length and payload forward to the
saved cursor, then keep only that result. Forward relocation supports
overlap. This assumes immutable, flat, complete Bytes handles, with no
interior slices or pointer-containing objects. Preserve that restriction
until ownership of nested references is implemented.

Before the change two calls each copying 70,000 bytes and returning a
four-byte subrange exhausted the arena. With the same 131,072-byte limit
the native result is 42. The result transport test checks caller values,
literals, overlapping copies, scalar cleanup, exact fit and one byte over.
This recovers storage at calls. It does not recover overwritten temporaries
inside long loops or introduce general garbage collection. The legacy
exit-code route retains its prior allocation rules. Revert the frame
helper, checked code emitter and related fixtures together.

## Standalone primitive verifier · 19 December 2026

From a trusted checkout, use a locally built migration VM. Create the
target directory first and select a fresh output name. On Windows use
`py -3.14` for Python and the actual path of the VM executable.

```sh
python -B tools/stage0/build_verifier.py --vm target/aether_vm --platform linux --output target/verify
python -B tools/stage0/build_verifier.py --vm target/aether_vm.exe --platform windows --output target/verify.exe
python -B -W error tools/stage0/test_c99_vm.py --vm target/aether_vm --require-vm C99VmTests.test_aether_primitive_reader
```

The [builder](../../tools/stage0/build_verifier.py) is a migration helper
owned by I17. It raises the CI helper count from 55 to 56. It accepts only
the repository's pinned seed and forged reader, checks the reader and
backend with the Python verifier, then calls the Aether emitter on the
C99 VM. Trust the build machine, VM and backend sources. Never substitute
an arbitrary checker. The emitter checks the entry signature only. The
private entry is verify_primitive with one borrowed Bytes argument and
a Whole result. The checker treats all stdin as data and has no operation
that executes the submitted program.

Feed one raw v11 artifact to stdin and close the stream. For example,
from the repository root after building the Windows executable, use this
binary-safe example. On Linux replace verify.exe with verify.

```sh
python -c "import pathlib,struct,subprocess; print(struct.unpack('<4sIq',subprocess.check_output(['target/verify.exe'],input=pathlib.Path('seed/aether_seed.aeth').read_bytes())))"
```

Expect (b'AEV1', 0, 27204). The example uses Python to display a binary
packet. The executable itself needs only the target OS. Require successful
process termination and exactly 16 bytes. Reject unknown versions, status
values and inconsistent payloads. A short write attempts to exit 74.
Never infer acceptance from the exit code alone.

| Little-endian status after AEV1 | Signed 64-bit payload | Meaning |
| --- | --- | --- |
| 0 | 1 through 100000 | Accepted instruction count |
| 1 | 254 | Checked runtime fault, including exhausted scratch |
| 2 | 0 | Rejected artifact or input over 1,000,000 bytes |
| 3 | 0 | Read failure |

The adapter probes byte 1,000,001 to distinguish exact fit from truncation.
The input starts at R12 with a four-byte length. R14 starts 1 MiB above
R12. R13 is the exclusive upper bound 32 MiB above that. Windows uses
a zero-filled extension of the writable import section. Linux uses a
separate RW load segment at 0x600000 and requests a non-executable stack.
Neither maps input as code. The test emits both formats and runs the local
one. Windows executed alone with an empty PATH and just SystemRoot in a
fresh directory. It reported 27,204 instructions for the seed, 2,582 for
the 10,750-byte reader and 4,635 for the backend. The reader matched both
Windows product compilers and the C99 seed. Linux execution requires its
own job.

Long literals previously exhausted scratch just building a bitmap. Skip
whole zero bytes between boundaries, treat positions beyond the last
boundary as unset and collect each branch destination once. The seed
observer now reports 39,863,344 logical result bytes and 67,768,295 charged
work units. Distinct targets can still exhaust scratch. A 5,000-target
case exercises status 1. The same branch repeated 5,000 times now reaches
typed rejection. Further allocation work and a deterministic work limit
remain open. This checker is a migration witness for I02 through I05.
It does not authorize native compilation of unchecked artifacts or close
the independent bootstrap gates. Roll back the builder, helper inventory,
reader pin, emitter changes and transport tests together.

## I01 dependency replacement evidence · 19 December 2026

The joined inventory now emits cargo_exits. Look up a locked identity
in nodes for immediate consumers and the full set of linked boundaries.
For each boundary, use the named source and test, replacement scope and
owner. A shared package remains in scope until **all** its replacement
checks pass. A null last supported version means retirement has not
been approved. The table covers the lock, including conditional packages.

Run each distinct named test with
`cargo test --locked --offline --workspace TEST_NAME` and inspect the
matching passed test name. All seven ran successfully on Windows. These
are current product observations. The structured report, compiler and
ABI tests also cover the workspace members. A declaration is never a
result, and the signed local file fixture leaves HTTPS unmeasured.
Tests remove one root attribution and rename a witness while keeping
counts unchanged. Restore the observer and its assertions together to
roll back this reporting change.

## I01 live help and environment checks · 19 December 2026

With AETHER_STAGE0_REFERENCE set to the built CLI, run
`python -B -W error tools/stage0/test_stage0.py CliInventory MigrationInventory`.
The extra live help test brings the reviewed Python declaration count to
216. It compares the three global aliases and the family-specific forms,
then checks all 54 routed commands against the built usage text. It never
invokes a command handler to infer coverage.

The joined report lists 23 compile-time Rust environment macro sites and
eight explicit runtime reads, including a test target override, six native
tool selections and one dynamic guest name behind the grant check.
No environment values are collected. Removing the denial or replacing
the guest argument with a literal fails the controls. The C99 VM has
no direct reads in the checked source forms. Tool subprocesses, aliases
outside these patterns and implicit OS lookups still require tracing.
Roll back the two observer files and this note as a unit.

## Native scratch measurement · 19 December 2026

C99VmTests.test_aether_primitive_reader now bisects the logical arena
ceiling consumed by the native checker on the exact seed. The Aether
limited_windows and limited_linux probes read a little-endian u32 ceiling
followed by the same trusted checker bytes. They reject values over
33,554,432. At the default limit both images must equal the production
verifier outputs byte for byte. Each probe run permits only the four
capacity bytes to differ. Process errors, read failures, rejection and
unexpected counts fail the experiment. A checked fault forms the lower
bound and 27,204 forms the upper bound. The ordinary command line and
AEV1 transport remain unchanged.

On Windows 17,972,874 bytes faulted and 17,972,875 succeeded. This is
the required capacity of a monotonic scratch allocator with frame
rewind for this input. It excludes the input region, stack, loader,
physical page commitment and the build tools. Record a fresh bisection
for changes to allocation behavior. The measurement exports increased
the backend fixture from 4,635 to 4,687 instructions. Remove the limited
exports and their test together if reverting the experiment.

## Compact native verification state · 19 December 2026

All join offsets sharing one of the 256 head slots also have the same
remainder modulo four. Store their one-based links relative to one of
four smaller histories. Check the aggregate size against the original
one-million-byte cap. Branches suspending exactly the first join state
now store zero as the state length. No valid live state is empty because
of its sentinel. Restore the original bytes on pop and charge the full
logical width plus six bytes of framing on every push.

On Windows the seed required 17,972,875 scratch bytes before the change,
14,485,705 after splitting histories and 8,880,654 after compacting
pending states. One byte less faults. The observer moved from 39,863,344
to 20,416,721 logical result bytes and from 67,768,295 to 36,370,937
charged work units. Instructions increased from 18,578,579 to 18,691,209.
Windows product, bootstrap and C99 seed produced the same 11,191 bytes
for the reader. The test covers nested full and compact pending states,
conflicts, all four histories and same-slot collisions. Restore the
previous reader, SHA and measured boundary as one change on rollback.

## I01 encoded sizes · 19 December 2026

The v11 scanner reports static dimensions for the whole artifact and
each reachable call graph. Each weave counts once per graph. These
graphs overlap, so their totals cannot be added.

| Scope | Instructions | Code bytes | Maximum slots | Largest Text in UTF-8 bytes |
| --- | ---: | ---: | ---: | ---: |
| Full seed | 27,204 | 107,920 | 133 | 239 |
| main | 2 | 10 | 0 | 0 |
| compile | 12,751 | 52,725 | 133 | 200 |
| compile_bundle | 19,406 | 77,589 | 133 | 200 |
| compile_modules | 20,612 | 83,318 | 133 | 239 |

The 113,752-byte seed contains 8,363 bytes of Text literal payloads
and no nonempty Bytes literals. Encoded sizes exclude the opcode and
length prefix for literals and include them for code. The scanner test
includes a four-byte scalar and a separate uncalled nine-byte literal.
Revert the scanner fields and matching assertions together.

## I01 preview input closure · 19 December 2026

The combined migration report now compares tracked paths with all files in
the five trees used by the preview packager before hashing them. It checks
3,154 documentation files, 61 examples, 39 standard library files, 25
schemas and two seed files. Three direct copies bring this to 3,284 source
assets, including 131 support scripts. It lists the release CLI, metadata
and checksums separately as generated outputs. A hidden extra file or a
missing tracked file fails the controls. Investigate differences before
updating counts. Do not remove local files to satisfy this check.

Use PreviewInventory.test_host_preview_and_rollback for a disposable real
stage and recovery. It adds two fixture files, so expect two more entries
than a clean preview. The source inventory does not attest installed
content. Revert preview_sources, the count assertions and fixtures together.

## I02 candidate contract and validation matrix · 19 December 2026

This describes the observed closed primitive subset before adoption.
The [joined observer](../../tools/stage0/migration_inventory.py) reports
declared limits. Use the current migration readers and fixture suites to
evaluate changes. This record grants no new execution authority.

### Artifact and entry boundaries

Use little-endian fields packed without padding. The 15-byte prefix is
ASCII AETH, u8 version 11, u32 zero arena budget, two u16 zeros for record
and shape counts, then u16 weave count. No extension inference or
automatic conversion. The broader Rust compatibility reader supports
versions 4 through 12. That range does not apply to the primitive reader.

For each weave in order, read a u8 byte count and unique ASCII name
matching `[a-z_][a-z0-9_]*`. Then read u8 arity, one u8 type and u8 mode
per parameter, u8 result type, zero effect and kind bytes, u16 slot count,
one u8 type and u8 mutability flag per slot, u32 code length and exactly
that many bytes. Reject trailing data. Leading slots must match parameters.
The four type tags in order from one are Text, Whole, Truth and Bytes.
Modes one and two mean own and borrow. Flags are zero or one. There is
no null value. Empty Text and Bytes are valid. Whole is a signed 64-bit
two's complement integer. Checked arithmetic rejects overflow and division
by zero, including the unrepresentable quotient of MIN divided by -1.
Division truncates toward zero. The remainder follows the dividend's sign.

Code offsets start at zero for each weave. Branches are absolute u32
offsets to instruction starts within that weave. Calls address a zero-based
u16 weave index and supply the exact u8 arity. The operation table in
seed_inventory.py covers IDs 1 through 42. Text and Bytes literals have
u32 byte lengths. Text requires strict UTF-8. Text indexing counts Unicode
scalars and Bytes indexing counts octets. Both return -1 out of range.
Slices clamp each end and never reverse. Unsigned narrow packing checks
width. Pack64 preserves signed Whole bits.

Require main with no parameters returning Whole. When present, compile,
compile_bundle and compile_modules each take one borrowed Text and return
Bytes. Require the selected entry and verified output. In the reference
forge any diagnostics reject the result. Preserve diagnostic bytes as data.
Do not treat guest prose as host status. Before use verify every weave,
including those outside the selected call closure. Reject uninitialized
or moved reads, repeated initialization, immutable revision, mismatched
call types, inconsistent joins, unreachable code and missing yields.

### Private checked x64 subset

Internal calls push eight-byte operands in argument order. After the
saved RBP, the last parameter is at RBP+16. Slot i is at RBP-8*(i+1).
Local reservation rounds up to 16 bytes. Operand pushes can change stack
alignment. Never call platform APIs with the guest stack convention.
Windows shims reserve shadow space and align the stack at API calls.
RBP and the return stack are restored on normal return. RAX carries the
value. Volatile scratch registers are private to the emitter. R12 denotes
verifier input, R13 the exclusive arena end, R14 the cursor and R15 the
unwind stack. The process entry exits after transport. It is unsuitable
as a foreign exported function with general callee-save obligations.

Bytes handles point to an unaligned u32 length followed by immutable
payload. Borrowed inputs remain live for the call. Checked frames rewind
local storage on return and preserve escaping flat results. A fault unwinds
to the saved wrapper stack with carry set. Normal wrapper return clears
carry. AER1 transports signed Whole and a separate status. AEV1 uses the
distinct verifier statuses above. Both require exactly 16 bytes. Never
use the legacy exit code as a full-width result. No native Text ABI,
general recursive stack enforcement or unified host fault packet is
approved here.

### Declared limits and evidence

| Resource | Python | C99 |
| --- | ---: | ---: |
| Artifact bytes | 1,000,000 | 1,000,000 |
| Weaves | 256 | 256 |
| Encoded instructions | 100,000 | 100,000 |
| Slots per weave | 1,024 | 1,024 |
| Operand depth | 256 | 256 |
| Retained stack cells per weave | 1,000,000 | 1,000,000 |
| Live call frames | 64 | 64 |
| Diagnostics bytes | 65,536 | 65,536 |
| Charged live bytes | 33,554,432 | 33,554,432 |
| Instruction fuel | 100,000,000 | 250,000,000 |
| Byte work | 32 GiB | 256 GiB |

The Python loop spends fuel per executed instruction and accounts for
live stack, locals and output. Byte work depends on the operation and
encoding. Declared defaults do not establish identical dynamic charges.
The native verifier has a separate scratch ceiling and lacks equivalent
fuel and byte-work metering. Keep I02 open until those discrepancies and
the complete failure contract have independent evidence.

| Boundary | Current check | Outstanding evidence |
| --- | --- | --- |
| Wire, signatures and joins | SeedInventory, StageZero, C99VmTests.test_aether_primitive_reader | Independent standalone corpus on both hosts |
| Compiler entries and rejection | SeedWorkloads and fixed-point tests | Standalone native forge and exact error packets |
| Whole values, faults and frame lifetime | C99VmTests.test_native_whole_report_transport | Complete checked operation and resource parity |
| Limits | MigrationInventory.test_alternate_dispatch_drift and actual seed bisection | Deterministic work and live charging across hosts |
| Binary stdin | Pinned reader on both emitted formats | Interrupted transport and complete host adapter matrix |

To roll back this observation, revert the budget comparison and its
tests together. No compiler or interpreter limit was changed.

## Checked native fuel and call depth · 19 December 2026

Before this change a chain of 65 checked calls still succeeded. The
checked native wrappers now initialize R9D with 64 available frames
and R10D with 100,000,000 instructions, matching the Python reference.
The entry counts as a frame. Each checked prologue consumes one frame
before allocation and probes both possible 4 KiB local stack pages.
Each normal return restores one frame. Fuel is shared and never restored.
A branch lands on the fuel check at the target. Relocation starts at the
subsequent operation. Exhaustion uses the checked fault transport.

The report test verifies 63, 64 and 65 frames and a 1,024-slot frame.
A counted loop calls a helper each iteration. Compare the small examples
against the reference with exact and one-short budgets, then run the
native loop for 99,999,999 through 100,000,001 instructions. The full
seed checker still reports 27,204 instructions with the same scratch
boundary. This covers the opt-in checked subset. Legacy entry paths
remain unmetered. Revert the frame and instruction guards, relocation
changes, tests and inventory qualification together.

## Checked native byte work · 19 December 2026

After pushing the verifier input pointer the checked entry reuses R12
for the remaining byte work, initially 32 GiB. R11 holds each debit.
Unsigned underflow faults before a copy or comparison. Charge the minimum
operand length for Bytes equality, twice the output length for fuse and
poke operations, and the output length for append and slice. Frame
rewind restores no work. These are logical charges. Physical copies and
the charged live set still require separate evidence.

The migration-only limited entry now takes u32 scratch capacity, u64 work
and the trusted reader bytes in that order. Reject either limit above the
default. Production AEV1 stdin and result layouts are unchanged. On the
seed, the reference observer charged 36,370,937 units. The native checker
succeeded at that value and faulted one unit below. The transport test
compares both probe fields with ordinary output and rejects every other
byte change. Sixteen legacy images across the eight program fixtures
matched a0090c3 byte for byte on Windows. Restore the emitter, test and
limited entry layout together if rolling back.

## Checked native Text · 19 December 2026

The eighth native project unit, [text.ae](../../selfhost/native/text.ae),
emits checked x64 support for Text literals, measure, glyph, encode and
decode. Text and Bytes share an immutable u32 length and UTF-8 or raw
payload. Decode validates the complete byte sequence before exposing
Text. Encode and decode may preserve the handle because values are
immutable. Checked frame return applies the same escape rules to both.
Text equality uses byte equality after validation, with work charged by
the smaller Text weight. No normalization is implied. The full scan
counts scalars and determines whether the input is ASCII.

The shared transport test covers Unicode boundaries, embedded zero,
negative and out-of-range indices, overlong and truncated sequences,
surrogates, out-of-range values, local slots and returned Text. Keep
checked_text_fixture distinct from legacy native_support. Sixteen
legacy fixture images still match a0090c3 exactly. The updated verifier
still passes the native seed boundary tests. This does not qualify Text
for adoption or provide a complete standalone compiler. Restore the
project manifest, new module, lowering, inventory and tests together.

## Checked Text transforms · 19 December 2026

Checked native lowering now also handles join, cut, seek and number.
Cut clamps signed indices in scalar space before locating byte boundaries.
Seek compares complete UTF-8 sequences at scalar boundaries and reports a
scalar index. Empty needles return the clamped start. Number accumulates
negatively to include signed MIN and rejects noncanonical input. Compare
the full clipped content after a helper returns Text, including empty and
reversed ranges. The transport suite also checks Unicode search, overlap,
decimal extrema, leading zeros and non-ASCII digits. Windows passed.
The search is linear in candidate positions with a bounded comparison
at each position. Worst-case byte comparisons can exceed the logical
charge. Roll back the checked Text emitter and paired fixtures together.

## Checked native rendering · 20 December 2026

The checked emitter handles render directly after a known producer.
Text preserves its immutable handle. Truth selects bright or dim.
Whole uses unsigned magnitude and a stack buffer retained until the
arena copy completes. The tests round-trip both signed extremes and
compare complete output for Text and Truth. An otherwise verified
branch directly into render is refused because this emitter still
relies on the immediately preceding producer. A complete typed
lowering pass must carry the verified incoming type instead. Roll
back the call metadata, emitter and render cases as one change.

## Checked guest output · 20 December 2026

The new opt-in guest_windows and guest_linux exports lower previously
verified closed programs. On success AEG1 returns a 20-byte header
followed by the concatenated UTF-8 bytes of all speak operations. The
fields are four magic bytes, u32 status, signed i64 result and u32 byte
length, all little-endian. Require exact length, process exit zero and
known status. Status zero carries a signed result. Status one carries
254 with zero payload length. A checked fault suppresses prior output.
A failed or short write attempts exit 74. The guest has no file handles
or direct output authority. Treat payload bytes as data.

The wrapper reserves a separate 65,536-byte capture buffer. Frame
rewind does not drop completed writes. Both old report exports still
refuse speak. C99VmTests.test_native_guest_output checks exact fit,
overflow, an empty write, nested calls, zero bytes, Unicode, output
failure and a fault after partial capture. This increases reviewed Python
declarations to 217. The three native transport tests pass on Windows.

There is a positive case for each primitive across the legacy and
checked fixtures. This does not establish unrestricted lowering. The
full compiler seed currently exceeds the one-million-byte value ceiling
during native emission. Preserve this ceiling while reducing duplicate
code. Revert the guest exports, capture instructions, lowering switch
and associated tests together on rollback.

## Whole-seed native lowering · 20 December 2026

Inlining a Unicode scanner at every Text operation exceeded the
one-million-byte ceiling when lowering the 27,204-instruction compiler.
The checked emitter now shares leaf routines by opcode. The first call
branches over a body and subsequent calls use its relative address.
The temporary 144-byte directory is removed after relocation. All
internal relative targets move together. Leaf calls save one return
address at R15-8, outside the guest operands and arena. No leaf may
call another shared leaf. The verifier still fits at 8,880,654 scratch
bytes. Windows produced a 682,496-byte seed executable and its main
returned zero with an empty AEG1 payload. This tests native startup.
Actual compiler entry calls require a separate input and output adapter.
Restore the checked entry, directory, dispatch and seed fixture together
to revert this change.

## Native seed entry points · 20 December 2026

Build each migration tool with Python 3 and a trusted local C99 VM.
For example, from the repository root on Windows, choose a fresh ignored output
path for each command.

```powershell
py -3.14 -B tools/stage0/build_verifier.py --vm target/aether_vm.exe --platform windows --entry compile --output target/compile.exe
py -3.14 -B tools/stage0/build_verifier.py --vm target/aether_vm.exe --platform windows --entry verify --output target/verify.exe
```

Use compile_bundle for a bundle and compile_modules for a **serialized
catalog**. A project manifest still requires catalog construction. Select
linux to emit ELF64. The builder checks the seed and reader digests and
verifies the backend. The three compiler adapters lower the pinned seed
only. The verifier remains the default. Keep binaries outside source
control.

Each compiler reads at most 1,000,000 bytes of UTF-8 from stdin. Use
binary streams. On exit 0 stdout is a candidate v11 artifact. Require a
separate verifier pass before use. Its AEV1 report must have status zero,
a positive instruction count, exactly 16 bytes and process exit zero.
Exit 65 indicates oversized input or a seed rejection. The latter sends
the raw seed diagnostics to stderr. Exit 70 includes malformed UTF-8,
checked faults and invalid output headers. Read failures and detected
short or failed writes return 74. Discard all bytes on failure. No
atomic installation or product front-end veto is provided here.

The compiler has 250 million guest instructions, 256 GiB of byte work
and 64 frames. Each compiler image reserves 1 MiB for input, 32 MiB
active scratch and a separate 32 MiB staging area for relocation. All
three are writable and non-executable. The seed exceeded active scratch
while scanning its own source. At unconditional backedges with an empty
operand stack and at most 8 MiB left, copy frame-local Text and Bytes
through staging. Zero local slots before parameter assignment. Skip
literal and caller addresses. Aliases and moved slots may retain extra
copies. Fail closed if the retained set does not fit. Relocation costs
are outside guest byte accounting. The verifier keeps its original
arena and budgets.

A full UTF-8 scan can prove that a large immutable value is ASCII. Only
then may glyph, cut and seek use byte offsets for scalar positions.
Reset the cached handle on entry and frame return, and update or clear
it on relocation. Revert the selector, adapter, frame, Text, project
membership, builder and tests together to roll back these entry points.

C99VmTests.test_native_seed_compilers raises the reviewed Python test
count to 218. On Windows, fresh processes with empty PATH and an empty
working directory reproduced the 113,752-byte seed twice, compiled the
native backend catalog to identical AETH as the migration VM and passed
standalone verification. The reference interpreter checked the new
source, Unicode source, bundle and module results (323, 3, 84 and 85).
Rejected input, invalid UTF-8, over-limit input and I/O failures also
passed. Two invocations of one image do not establish a two-generation
native host rebuild. I07 through I11 remain open.

## Standalone verified native emission · 20 December 2026

Select --entry emit in the migration builder. The executable accepts
AETH on stdin and writes a same-platform AEG1 guest executable to
stdout on success. No submitted bytes execute in the emitter. Treat
the resulting image as untrusted. An accepted program is not a grant
to execute it. Require exit zero and a complete binary write.

The builder links the verified reader and backend. The reader checks
the full immutable input before a tail jump to the backend. Restore
the input and scratch registers on both paths. Rejection returns 65.
A checked fault, unsupported lowering or invalid image header returns
70. I/O errors use the compiler adapter. The backend starts reclamation
at 16 MiB free to accommodate intermediate copies of machine code.
PE padding and imports now accumulate separately before one final fuse.
Active scratch remains 32 MiB. This is a bounded native lowering route.
It does not implement a verified interpreter or replace the full CLI.

The Windows isolated compiler test compares every output to the
migration reference before executing any of the generated programs.
It includes the full seed, current backend, bundle, modules, Unicode
and arithmetic, plus truncated and ill-typed inputs. Revert the linked
entries, builder route, frame threshold and test together to roll back.

## Native compiler regeneration and recovery control

The migration builder accepts rebuild_compile, rebuild_compile_bundle,
rebuild_compile_modules and rebuild_verify. Each resulting tool reads
one verified AETH artifact on stdin and produces a same-platform native
image. Supply compiler AETH for the three seed entry points and reader
AETH for the verifier. The compiler selector is fixed at tool build
time. A truncated input must fail before emission. Require full image
equality against trusted bytes before executing a reproduction.

On Windows the first generated compiler compiled the seed source, the
rebuilder converted that output into the next compiler and the test
repeated the operation with that image. Both generations matched the
pinned AETH and migration-built PE bytes. The second compiler produced
the pinned reader. Rebuilt verifier, bundle and module images matched
and ran the same workload. These tests still use migration-built
rebuilders, a prepared project catalog and a Python harness. Revert
the additional entry signatures, selectors and tests as a unit.

## Regenerating the native tools from backend AETH

The migration builder's rebuild_host entry contains the checked reader
and the native backend. On stdin supply a single selector byte followed
by the complete backend AETH. The selector is excluded from the reader
input. Require a positive reader result before constructing the linker
request. The reader literal is capped at 48,000 bytes so that the input
and prefix fit in the existing 1 MiB mapping. No executable receives
ambient file authority from this protocol.

| Byte | Generated tool |
|---|---|
| 0 | emit |
| 1 | rebuild_verify |
| 2 | rebuild_compile |
| 3 | rebuild_compile_bundle |
| 4 | rebuild_compile_modules |
| 5 | rebuild_host |

C99VmTests.test_native_seed_compilers uses a migration-built baseline
and an empty PATH and working directory for every native invocation.
Each generation uses its predecessor to compile the seed, reader and
serialized backend catalog. Compare portable AETH and verify each
artifact. Regenerate all six emitters from backend AETH, then use the
new emitters to regenerate the verifier and three compiler images.
Keep the predecessor intact. Compare the complete bytes of each image
before executing it. Exercise invalid selectors, broken inputs and a
source change from 17 times 19 to 18 times 19. Restore the entry names,
host stub, builder and test together on rollback.

The embedded reader comes from the prior generation. Its separately
rebuilt AETH must match the reviewed digest. The regression is a local
reproduction check with migration tools present, separate from I11.
The operating system still permits access to earlier files, the harness
supplies the project catalog, and clean-room dependency tracing and
physical host acceptance remain open.

## Native backend source catalog and image checks

Selector 6 adds catalog to the ten previous tools. The migration
builder accepts --entry catalog. Concatenate the eight LF-terminated,
UTF-8 production sources listed in native-compiler.project.json in
manifest order, excluding test.ae. Do not insert separators. Send
the result to catalog and pass its successful output to compile_modules.
Only this fixed host layout is supported. The adapter recognizes the
expected world lines and order, enforces the unit scalar limit and
requires a final LF. It frames source for the compiler. It does not
parse a general manifest or check source semantics.

The regression builds three successive generations in separate output
directories. Each generation uses the preceding catalog tool to frame
raw sources, compares the catalog to the migration reference and feeds
the **native** result to the module compiler. It checks all eleven
images, the seed, the reader and the portable backend. A supplementary
scalar replacing a single ASCII scalar must not change the declared
unit lengths. Reversed, empty, missing-final-LF, extra-world and invalid
UTF-8 inputs fail. The test harness still orders and streams the inputs.
Clean-room isolation, independent dependency tracing, the public driver
and the general project loader remain open.

Independent PE inspection exposed the old DLL name in the upper half
of the fifth lookup entry. Clear the high dword of GetLastError before
copying the table. Check both copies, all five imports, the terminating
slot, KERNEL32.dll, section permissions and image size. ELF checks cover
both load segments, GNU_STACK, entry and memory sizes. Header inspection
does not establish execution on a second operating system. On rollback
restore the catalog entry, wrapper selectors and manifest-specific tests
together. Preserve the PE correction and import regression.

Windows evidence for portable backend SHA-256
`e668f1d54dfa92f932ee2e6b6bc243c144da6852974c7e979821c2f8c8bb9655`
covers three generations of all eleven tools. The backend contains 6,772
instructions in 34,771 bytes. The corrected PE images also passed the
Command Prompt source, catalog, guest and host comparisons. A new sample
returned 1234. The matching ELF artifacts passed structural checks only
at this checkpoint. No clean-room or full independence claim follows.

## I01 native bootstrap tool inventory

The ordered production units are part of the catalog contract. Changing
their order changes the framed input even when membership is unchanged.
The inventory checks the order and the catalog digest and records the
eleven entries separately from the Python driver, C99 and product CLI.
Selectors are scoped by build export. Compiler selector 2 builds the
source compiler. Linker selector 2 builds its rebuilder. The builder
checks the catalog before forging the backend and the portable artifact
before calling it. Review new output against the independent compiler
chain before changing either digest. Never infer target execution from
a hash match. The regression suite now declares 219 Python tests.

Run SeedInventory.test_native_bootstrap_inventory and the migration
inventory tests for reorder, source drift and backend substitution.
Revert the joined counts, checks, inventory and builder as one unit.

## Binding overloads to verifier state

The linked emit tool now uses resolve_primitive. The ordinary v11 reader
checks framing, operands, moves, returns and all control-flow joins on
the original input. At each reachable same or render the current top
stack type determines an internal byte in a private copy. Equality uses
42 plus the type (1 Text, 2 Whole, 3 Truth, 4 Bytes). Render uses 46
plus types 1 through 3. These tags occupy the original opcode position.
Literals and offsets are unchanged. Reject invalid state, a missed
instruction, conflicting paths, a changed length or an empty result.
The reader never accepts these tags as v11 input.

The linker copies a successful result into the private input buffer
before reusing reader scratch. Only the bound backend entry consumes it.
The normal report and guest entries still refuse branches directly to
overloads. A typed entry refuses unresolved overloads. No cache or
cross-process trust token is involved. Revert reader, pins, checked
linker, bound dispatch, native fixtures and lowering together.

The seed reader measures 8,880,654 native scratch bytes as before.
Under the reference observer the extra borrowed input frame increased
peak charged live bytes from 603,946 to 717,701 while peak unique
payload moved from 141,920 to 141,921. These measurements cover
ordinary verification, not the additional copies during resolution.
The Windows branch corpus exercised 33 accepted and 103 rejected
programs including mixed operands, a backedge and submitted private
tags. Both compiler routes and C99 emitted the same 11,714-byte reader.
The new backend is 35,323 bytes. No claim of complete I04 or I09.

## In-place collection for checked input tools

The eleven native tools now reserve one MiB for stdin and 32 MiB of
scratch. The additional 32 MiB relocation area is gone. The PE import
page is separate. After 12 MiB of allocations in the current frame,
an unconditional backedge with an empty operand stack can reclaim
space. Find the lowest remaining live object, update all matching
initialized handle slots and move it toward the saved cursor once.
Skip callers and literals. The destination never exceeds the source,
so a forward copy also handles overlap. Dead moved slots can still
retain storage. The collector scans the slot table per live object.
Neither the instruction budget nor guest byte-work limits increased.

The Windows verifier now distinguishes a typed rejection on 5,000
distinct self-loops from a checked fault with deliberately limited
scratch. A non-linear 5,000-jump chain passes. Unconditional jumps
to the immediately following instruction need no separate target
record. A second incoming branch still marks the destination for
join checking. Linear chains at 99,999 and 100,000 instructions pass
and 100,001 fails. The seed still needs 8,880,654 scratch bytes.
Another control uses a million-byte input, overlapping relocation,
two aliases to a 900,000-byte value and 100 rounds of allocation.
The observer and native result both equal 80. Roll back the collector,
zero initialization, mapping sizes, reader, pins and tests together.

## Large non-linear verifier workloads

With in-place reclamation, a 50,000-instruction chain that visits even
branches before odd branches still exhausted the instruction budget.
At 100,000 instructions the target list alone consumed too much byte
work. Batch unique branch addresses in groups of 128. Use the 8 masks
directly to test individual bits. Above 20,000 instructions in one
weave, use 8,192 history heads and a bitmap for offsets reached with
the first recorded state. Check both the bitmap and the other state
histories before inserting anything. A bitmap hit with different locals
or stack fails. The logical ten-byte header charge still applies even
when the full row is omitted.

The Windows native checker accepted valid non-linear chains of 99,999
and 100,000 instructions and rejected 100,001. The seed boundary is
7,275,330 scratch bytes. The reference observer reports 17,496,941
instructions and 32,729,195 units of byte work, down from 18,788,277
and 36,371,027. This measures the specified workloads only. Other
graph shapes can still reach resource limits. Restore the reader,
digest and workload expectations together on rollback.

## Verified primitive interpretation (I06, I07, I11)

Build the standalone runner with the same build_verifier.py command and
platform used for verify, selecting --entry run. Feed primitive v11
AETH to stdin. The pinned native reader verifies the entire stream before
the interpreter receives it. execute_verified is an internal entry for
already verified wire. Never call it directly on untrusted input. The
runner interprets main without emitting a guest executable. Success writes
AEG1 with status zero, signed Whole and length-prefixed UTF-8 diagnostics.
Invalid input exits 65 and execution failure exits 70 with no result.

The Windows test compared arithmetic, Unicode, byte operations, branches,
moves, calls and diagnostic bytes with the reference and compared the
sample main result with an emitted image. It also checked invalid UTF-8,
decimal conversion, overflow, division by zero, excessive frames and
output overflow. Three generations reproduced all twelve tools. To
regenerate run, compile selfhost/primitive_vm.ae with compile, verify
the candidate against VM_SHA256 and feed selector byte 7 followed by
that candidate to rebuild_host. Compare every output byte to the trusted
runner before use. Selectors 0 through 6 continue to use the backend.
The interpreter is 5,200 bytes and 1,308 instructions.

Each serialized value stack, local store and saved frame stack has a
one-million-byte ceiling including metadata. Host work and instruction
budgets can stop execution earlier than guest limits. This evidence
leaves named interpreted compiler dispatch, fault parity, Linux execution
and clean-room adoption open. Roll back the interpreter, linker, writer,
inventory and pins together and regenerate from the prior trusted kit.

## Named interpreted forge (I06, I07, I10, I11)

Select --entry forge in tools/stage0/build_verifier.py. This thirteenth
tool accepts a caller-supplied primitive compiler. Its stdin packet has
a little-endian u32 compiler byte length, those AETH bytes, one selector
(2 compile, 3 compile_bundle, 4 compile_modules) and the source bytes to
EOF. The entire packet must fit within 1,000,000 bytes. These selectors
name calls. To rebuild the tool itself, use rebuild_host with selector
8 and the verified interpreter artifact. Selector 7 still builds run.
Both use the new 5,950-byte interpreter. The backend is 35,911 bytes.

The wrapper checks the inner length without adding untrusted integers.
The embedded reader validates the compiler including reserved signatures
and unused weaves. The interpreter obtains the selected index from the
directory and passes a single UTF-8 Text. The checked entry interprets
the caller's bytecode as data. A missing name or unknown selector yields
no artifact. On return an internal byte distinguishes diagnostics from
the candidate. Never infer success from guest text. Any diagnostics go
to stderr and invalidate the result. Copy the candidate out of scratch,
verify the entire candidate again and only then write it to stdout.
Rejections exit 65, checked execution faults 70 and stream errors 74.
The supplied compiler must still be trusted for the intended semantics.

The six-unit example first exhausted the 250-million host instruction
budget. A separate instrumented image isolated the fuel guard. Grouping
the opcode tests and skipping unrelated branches now passes with the
original limit. Five Windows inputs matched the reference forge and
direct seed compiler byte for byte, including a bundle returning 84 and
the module example returning 85. A custom constant compiler worked,
while an invalid signature, a malformed unused weave in the output and
a diagnostic accompanying a valid artifact all failed closed.

Large inputs still reach the checked host limit. In particular,
interpreting the seed to compile primitive_vm.ae itself exits 70. The
direct native seed compiler handles that source. There is no automatic
fallback between them. Exact resource and diagnostic parity, full
compiler-as-input workloads, both clean rooms and adoption remain open.
Restore the previous reader mode table, linker, interpreter and tooling
pins together and regenerate the prior kit for rollback.

## Interpreter storage and explicit compiler workload (I05-I07, I11)

Use --entry forge_extended for an explicitly requested larger interpreter
workload. Rebuild it with selector 9 and verified interpreter AETH. This
fourteenth tool keeps the forge packet, both verifier calls, 64 frames,
100 million guest instructions, scratch capacity, 256 GiB outer byte work
and diagnostic cap. Only the interpreter's own outer instruction counter
changes, from 250 million to 1.5 billion. The ordinary forge entry keeps
its original ceiling. There is no implicit retry. The new limit does
not establish equivalence with either reference budget.

In the 16,234-byte earlier interpreter workload the reference executed
2,383,305 seed instructions using 133 slots. Instrumented Windows images
reported 1,253,171,370 outer instructions and 86,544,526,103 charged
bytes with sequential lookup. Indexing reduced instructions to
612,185,667 but still charged 83,882,685,783 bytes. Separate fixed-width
scalar registers plus a private immutable reference for the compiler
input reduced those measurements to 582,378,965 and 34,384,072,167.
These are experimental counter totals before the final copy cleanup.
They are neither elapsed time nor peak memory. The larger reader case
needed about 1.28 billion outer instructions in the measurement build.

Variable-sized values now use a table of relative end offsets. Change
the suffix only when the new length differs. Numeric writes update
separate registers. Save both stores over calls. The source handle
travels through loads, calls and returns. Materialize it before a
primitive consumes it or speak writes it. The handle tag is private
and cannot occur in verified v11 value tags. The byte and metadata
ceilings still apply to each serialized store and saved frame stack.

The extended Windows path ran the seed on the interpreter and reader
sources and reproduced both verified artifacts. Test the standard
limit separately. Both profiles preserve 65,536 diagnostic bytes,
fail with status 70 at 65,537, reject missing entries with status 65
and withhold stdout on failure. Zero-length internal execution failure
and a real compiler returning empty Bytes have distinct encodings.
The self-hosted seed and backend still use direct compilation in the
rebuild chain. The full interpreted fixed point, exact dynamic guest
accounting and clean-room acceptance remain open. Restore the previous
VM, native entry and selector tables, writer, tool inventory, fixtures
and pins together on rollback.

## Single executable primitive driver (I07, I10, I11)

Select --entry driver in tools/stage0/build_verifier.py. The x64
executable contains the seed, verifier and interpreter. It reads one
command line (LF or CRLF, UTF-8 without a BOM) followed by its exact
payload on stdin. The command excludes whitespace and options. The
process handles one request. Use new files for redirected output.
Shell redirection can truncate an existing file before startup.

| First line | Remaining bytes | Successful stdout |
| --- | --- | --- |
| compile | UTF-8 single source | Verified primitive v11 AETH |
| bundle | Seed bundle | Verified primitive v11 AETH |
| modules | Seed module catalog | Verified primitive v11 AETH |
| forge | Caller-selected forge packet described above | Verified primitive v11 AETH |
| verify | Primitive v11 AETH | AEV1 count record |
| run | Primitive v11 AETH | AEG1 result and diagnostic bytes |
| eval | UTF-8 single source | UTF-8 result and program output |
| eval_bundle | Seed bundle | UTF-8 result and program output |
| eval_modules | Seed module catalog | UTF-8 result and program output |
| bootstrap | UTF-8 single source | Verified primitive v11 AETH |
| bootstrap_bundle | Seed bundle | Verified primitive v11 AETH |
| bootstrap_modules | Seed module catalog | Verified primitive v11 AETH |

### See a result without decoding bytecode

Save these lines as example.txt in UTF-8 without a BOM. Keep the final
line break. The first line is a command for the driver.

```text
eval
world copper

weave main [] -> Whole:
  speak "copper"
  yield difference 760 922
```

Run `driver.exe < example.txt` in Command Prompt or
`./driver < example.txt` in a Linux shell. Expect the following output.

```text
AETHER RESULT -162
copper
```

Only the first line belongs to the driver. It ends with LF. The remaining
bytes are the program's exact UTF-8 output, including any line breaks.
The exit code reports whether the request succeeded. The Whole value can
be negative or nonzero on success. The driver verifies the embedded
compiler, compiles the source, verifies the artifact and interprets main
in one request. It withholds output until execution succeeds. Compiler
diagnostics go to stderr. An overflow or division by zero after speak
produces no partial stdout. The shared host budget can stop a combined
request sooner than separate compile and run processes.

### Keep and verify the artifact

For a first test save the following as input.txt with a final LF.

```text
compile
world copper

weave main [] -> Whole:
  yield difference 760 922
```

From a new Windows Command Prompt directory containing driver.exe
and that file, run the following, stopping at any failure.

```bat
driver.exe < input.txt > copper.aeth
>verify.txt echo verify
>run.txt echo run
copy /b verify.txt+copper.aeth check.input
driver.exe < check.input > count.aev
copy /b run.txt+copper.aeth start.input
driver.exe < start.input > result.aeg
```

The result record should contain 41 45 47 31, four zero status bytes,
5e ff ff ff ff ff ff ff (signed -162) and four zero diagnostic length
bytes. Verification, interpretation and compilation share the explicit
extended host limit within one request. Stdin is capped at 1,000,000
bytes. The six interpreted compiler commands also require room for
113,752 seed bytes, a four-byte length and a selector in their internal
packet. The driver verifies the compiler and every output weave before
writing an artifact. It interprets guest instructions as data. Invalid
commands, malformed wire and source diagnostics exit 65. Checked faults
exit 70 and stream errors exit 74. A missing identifier can still cause
the existing seed unpack16 fault with no source diagnostic.

### Rebuild the driver

The native chain now has seventeen tools. Rebuild compose and seal from
the backend using selectors 10 and 12. Concatenate the reader source,
VM source, seed/aether_seed.ae and primitive_driver.ae.in fragment in
that order with their final LFs and no extra separators. Feed
the result to compose. This retains the reader world, inserts a constant
weave and uses only the driver's main. Compile the source with compile
and verify the resulting shell. Feed the exact pinned seed followed by
the shell to seal. It replaces the first weave's single empty Bytes
literal. The first code length and literal length are the only patched
fields. No branch crosses this weave. The name seal denotes assembly
only. Always verify and compare the entire output against DRIVER_SHA256
before passing selector 11 and the candidate to rebuild_host.

The literal-source approach exceeded a 180-second native compile timeout.
The original smaller 56,466-byte source compiled to a 20,330-byte shell. Inserting
the seed produced 134,082 bytes, identical to the independent literal
build. The Windows 264,704-byte driver ran with an empty working directory
and empty PATH. The Linux image passed structural inspection. Target
execution, clean-room reproduction, explicit file grants, atomic writes
and full product compatibility remain separate gates. Restore the prior
backend, entry table, selector bounds, inventory and pins together on
rollback. Keep the earlier trusted tools until comparison succeeds.

### Text result checks

For eval, eval_bundle and eval_modules compare the complete result line
with the verified Whole and the trailing bytes with the program output.
Test both signed endpoints, zero, a negative result, supplementary
Unicode, malformed source, invalid UTF-8 and a fault after speak. The
first eval driver artifact was 134,431 bytes. The previous command set and
binary formats are unchanged. On rollback restore the driver fragment,
inventory pin and regression cases together and rebuild the driver.

### Compile the compiler with the driver

Use bootstrap when the interpreted compiler would exhaust its instruction
budget. The driver links the same Aether seed source into its own native
code and calls compile, compile_bundle or compile_modules directly. It
verifies the resulting bytecode before writing it. No command switches
routes on failure. These request names are independent of the Rust
product CLI flag --bootstrap.

From a fresh Command Prompt directory with driver.exe, aether_seed.ae
and the accepted aether_seed.aeth, stop at any failing command.

```bat
>header.txt echo bootstrap
copy /b header.txt+aether_seed.ae request.bin
driver.exe < request.bin > candidate.aeth
fc /b candidate.aeth aether_seed.aeth
```

For the driver itself, send the 482,372-byte compose output through
bootstrap. Compare the resulting 134,714-byte shell with compile output.
Seal it with the accepted 113,752-byte seed. The 248,466-byte driver
must match the independent literal build, including all 32,330
instructions. Rebuild selector 11 and compare the entire executable
before using it. For the backend, send the catalog through
bootstrap_modules and compare with compile_modules. Repeat from each
previous generation. Check a changed seed against the standalone
compiler and require a different verified artifact. A matching rebuild
does not establish a clean host or complete product compatibility.
Restore compose, seal, the driver sources, inventory pins, build helper
and tests together on rollback.

### Recover the native tools from a starting pair

The observer in seed_inventory.py lists the twelve request names under
native_bootstrap.driver_commands. Check their operation, provider and
result separately from the seventeen tool entries. The fragment digest
also binds the dispatch body. Test an unknown name, a duplicate, a
wrong operation and a changed provider flag before updating that pin.

For an intermediate recovery exercise start with only driver and
rebuild_host as executables. Keep an independent set of expected
bytes outside the build. Use the reviewed source catalog (text AEM),
the same eight raw units and the four driver parts. Use empty working
directories and an empty search path. Stop before executing any tool
whose complete bytes fail comparison. Preserve the starting pair.

1. Reject bad source and a truncated host request. Require exit 65 and
   no stdout. Use the same starting tools for the valid requests.
2. Use bootstrap on the seed, reader and VM sources. Use
   bootstrap_modules on the source catalog. Compare all four outputs.
3. Prefix the backend artifact with one selector byte per request to
   rebuild_host. Use 0 for emit, 1 for rebuild_verify, 2 through 4 for
   the three compiler rebuilders, 5 for rebuild_host, 6 for catalog,
   10 for compose and 12 for seal. Use the VM artifact for selectors
   7 through 9 to generate run, forge and forge_extended.
4. Recreate the source catalog from the raw units with the new catalog
   tool. Require byte equality. Compose the four driver parts, compile
   with the starting driver, seal with the rebuilt seed and verify.
   Use selector 11 with this verified artifact to generate the driver.
5. Supply the rebuilt reader to rebuild_verify and the rebuilt seed to
   each compiler rebuilder. Compare all seventeen images. Run a fresh
   program and repeat with the new pair and regenerated source catalog.

This exercise still uses two trusted executables and an external
observer for byte comparisons and process control. An empty search
path does not prove absence of other tools. Keep I10 and I11 open.

### Verified byte-stream applications

The eighteenth native tool is emit_filter. Rebuild it with selector 14
and the verified backend. Selector 13 remains invalid. Existing tool
numbers stay stable. The host validates the complete wire and resolves
overloaded equality and rendering from typed stack state before lowering.
Private resolved opcodes are never accepted on the public wire.

The application entry is a single weave named filter or a compiled
module name starting with m_ and ending in _main_filter. Its signature
is exactly one borrowed Bytes argument and a Bytes result. Missing,
ambiguous and wrong-signature entries produce no image. Use trusted
sources only. The verifier checks the primitive ABI and does not provide
process isolation for native executables.

Input is bounded at 1,000,000 bytes. Output must be nonempty and at
most 1,000,000 bytes. The filter writer checks length and permits
arbitrary bytes in that range. Other writers retain their format checks.
A diagnostic suppresses stdout. No filesystem, command or network
operation has been added to guest code. Regression cases include binary
data, both size edges, truncated wire, private type resolution and
the [native exchange application](PLATFORMS-CGP-SEF.md).

The inventory now covers 18 native tools and 47 projects. Revert the
backend, selector mapping, inventory checks, application and tests
together if a target fails. The application uses two trusted Aether
tools and a framed catalog. This leaves the full clean-room and
independent tooling requirements open.
