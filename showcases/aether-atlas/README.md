# Aether Atlas

**Aether Atlas is a bounded, deterministic, offline journal-recovery system
written primarily in Aether.** It is a systems showcase, not a toy language
feature sample: it validates a compact journal frame, derives a recovery
decision, projects event state into bounded resource storage, runs concurrent
segments, exercises a failure/cancellation path, and exposes a narrowly granted
operator adapter.

The application logic under this directory is Aether source. Rust remains the
toolchain bootstrap/verifier/VM implementation; it is not a source
transpilation target. Default compilation uses the Aether-written seed compiler
through the forge ABI.

## System contract

Atlas accepts one fully committed bounded recovery journal. The original ATLAS/1 format is unchanged:

    ATLAS/1
    PUT 0041 0007
    PUT 0043 0011
    PUT 0047 0013
    COMMIT 0003

The journal is exactly 62 ASCII scalar values:

- one ATLAS/1 header;
- three fixed-width PUT key amount records, each with four decimal digits per
  value;
- one COMMIT 0003 record; and
- required line endings with no trailing data. The three key and amount fields may vary within the grammar.

ATLAS/2 is a separate header for journals with one, two, or three PUT events.
The frame length must be 34, 48, or 62 scalars and the final COMMIT count must
match the exact number of events. The whole frame must validate before a
successful receipt is produced. A torn final line, mismatched count, or
trailing data is refused; no valid prefix is accepted. A short ATLAS/1
journal remains invalid.

protocol/journal.ae never calls a fallible numeric conversion on input. It
checks width and ASCII decimal glyph ranges, folds the values explicitly, and
returns the deterministic rejection sentinel -100 for any malformed frame.
That makes the accepted grammar and failure behavior auditable in source.

## Package graph

    protocol -> policy -> replay
                    |
                    +-> audit

    operator     state     fault

| Package | Responsibility |
| --- | --- |
| protocol | Journal framing, decimal decoding, Text/Bytes fingerprints, and parser behavioral tests. |
| policy | Converts a valid protocol score into the recovery-policy score. |
| replay | Projects decoded events into a bounded arena, buffer, and both table layouts; runs two nursery segments; emits the final pure recovery score. |
| audit | Cross-package runtime assertion that policy accepts the canonical journal and rejects the corrupt journal. |
| operator | Explicit-grant read/write adapter for the named journal and receipt paths. |
| state | Validate a complete journal and materialize a deterministic key/value snapshot under the existing file grants. |
| fault | Independent M4 + M19e fault-injection persona that proves active-frame cancellation on a verified v12 artifact. |

The locked operator depends on the protocol package and uses the same
journal parser and fingerprint as the pure audit. It no longer compares
files to one hard-coded sample. It checks for an excess scalar before
entering the bounded parser and requests only the existing explicit
read and write grants. It preserves the receipt format: the canonical
journal gives 10650 and a valid journal with the first amount changed
from 0007 to 0008 gives 21316.

Single-file `aether structure` still refuses the operator's explicit
cross-package import with AE-SEED-012. The evidence records that refusal
and also uses `aether workspace structure` on the locked operator.
That read-only compiled view reports the manifest and artifact SHA-256
digests, declared pins, compiled weave names, and ordinary static calls
encoded in the main weave, including the shared parser and file services.
The evidence script matches the report to the actual artifact and manifest.
A static call is not proof it ran; receipt tests check real execution. The
report caps output at 16 KiB and 128 weaves, excludes source text, and
does not execute the guest. It does not provide authored AST coordinates
or support guarded multi-file editing. Use a stable workspace; this is
not a filesystem snapshot.

The audit package imports policy and explicitly declares both policy and
protocol in its workspace dependency closure. That declaration is required by
the current M22 elaborator when policy itself imports protocol; it is a
toolchain constraint, not an ambient dependency.

## Aether surfaces exercised

| Surface | Atlas evidence |
| --- | --- |
| Seed product compile / deterministic AETH | workspace build runs twice on replay and compares SHA-256 artifacts. |
| M11/M18/M22 modules, projects, workspaces | Six locked packages and cross-package imports on the pure recovery graph. |
| Text parsing and bounded loops | protocol/journal.ae uses measure, glyph, cut, and explicit decimal folding. |
| M5/M23 comptime | replay/main.ae fixes table widths and page layout at compile time. |
| Records, Text, Bytes, M19a release | replay_receipt carries the label/frame/page projection; the label is explicitly released. |
| M2 arenas and Copy-element buffers | Three decoded event encodings are admitted only through a 512-byte arena budget. |
| M6 rows and columns | The same three events are stored and read through both physical table layouts. |
| M7 nursery | The replay runs two deterministic segment computations together. |
| M4 Error[Whole] + M19e task cancellation | fault/main.ae combines a checkpointed task with a sibling corruption effect and emits AETH v12. |
| M14 grant-backed host I/O | operator/main.ae reads and writes only after explicit grant-read / grant-write. |
| M17 tests | Parser acceptance/rejection, resource/layout behavior, and a checkpointed task success path. |
| M25 local packages | The verifier script packs, verifies, publishes, cache-verifies, installs, and re-verifies atlas_protocol. |

## Reproduce the evidence

From the repository root:

    pwsh -NoProfile -File .\showcases\aether-atlas\tools\verify.ps1

The script creates a fresh target/aether-atlas-evidence-GUID directory and
writes:

- two byte-identical replay AETH artifacts plus their SHA-256 values;
- product structural representation for the v12 fault persona, the
  standalone refusal for the imported operator, and its lock-verified
  compiled workspace structure;
- canonical, alternate valid, corrupt and oversized input outcomes, plus
  grant refusals;
- a deliberately tampered artifact that the AETH loader/verifier rejects;
- an M25 protocol bundle, local cache, and installed project; and
- SUMMARY.md with the observed outcomes.

Expected observable results are:

| Run | Expected result |
| --- | --- |
| Policy audit | exits 0 after proving both cross-package acceptance and rejection. |
| Pure replay | SPEAKs atlas-replay; exits 4720242. |
| Valid operator | exits 20; writes ATLAS-ACCEPTED 10650. |
| Alternate valid operator | exits 20; writes ATLAS-ACCEPTED 21316. |
| Corrupt operator | exits 14; writes ATLAS-REJECTED. |
| Ungranted operator | fails closed with AE-HOST-003 if either required grant is absent. |
| Fault persona | exits 91; artifact begins AETH 12. |
| Tampered replay artifact | is rejected before execution with an AETH artifact error. |

The pure policy audit also executes on the independent stage-0 primitive
path. The optional product comparator checks the resulting AETH bytes
against the real locked workspace build; the independent path does not
execute host read/write or replace the complete workspace toolchain.

## Security and scope

Read [THREAT_MODEL.md](THREAT_MODEL.md) before treating Atlas as a deployment
template. It has no network, shell, database, cryptographic, authentication, or
durability claim. Its strength is a narrow, reproducible demonstration of
verified execution and explicit authority on the Aether surface that exists
today.

### Locate an authored dependency line

From the repository root, query the Atlas operator's compiler inputs:

```sh
aether workspace source-line showcases/aether-atlas/aether.workspace.json --package operator --unit protocol::journal.ae --line 4
```

This returns one original line, a zero-based half-open UTF-8 byte range
(excluding the line terminator), the original unit digest, and the workspace,
compiler-input catalog and verified artifact digests. The command validates
the complete workspace lock and matches the actual captured catalog bytes and
roles against it. Catalog membership does not imply reachability. The command
does not resolve authored symbols, grant edit permission, or create an atomic
filesystem snapshot. The application check compares the selected source span
with its original bytes, compares the artifact hash with the ordinary build,
and measures response bytes against the original unit. That is an exposure
measurement, not model or token-efficiency evidence.

The same report can be selected without a line number by supplying
**--weave** and **--statement** with the exact trimmed statement text. The
statement must be unique inside the selected authored weave. For example,
the real dependency edit selects **text_fingerprint** and
**revise scaled <- product folded 17**; that statement is not selectable
inside **replay_journal**. This is scoped source matching, not name binding,
AST lookup, or inferred call reachability.

### Preview a guarded line edit

Save the inspection JSON as the value of **inspected** in a JSON edit packet
with **schema** set to **aether.workspace-line-edit/v1** and **replacement**
set to one bounded line. Use **aether workspace edit-line** with the workspace
and packet paths and **--output-new** followed by a new candidate .ae path.
The exact report must still agree with the locked catalog and verified
baseline artifact. The product compiler must accept the candidate input
catalog before the CLI publishes a new file. This supports one declared
foreign library line; it does not change workspace sources or locks,
replace existing files, or promise a multi-package transaction. The
Atlas verification re-locks a scratch workspace and runs the actual
operator with the candidate, compares with an independent text edit,
and records exposure bytes without claiming measured model efficiency.

### Independently execute the operator over memory

The stage-zero comparison runs the same shipped operator artifact with two
explicit, in-memory ports, one journal input and one receipt sink. It never
opens guest-supplied paths. Python re-verifies the restricted AETH v11
instruction and port types before execution, then compares ten inputs
against the product file-grant path, including both versions and distinct
malformed, oversized, mismatched-count, torn and trailing-data cases. It checks both receipts and separate framing/size diagnostics.
No grants, one missing grant, unknown object names, invalid UTF-8 and inputs
above the independent port limit are refused. This is first-party evidence
for the independent execution engine, not a claim that native disk-grant
handling, the CLI, or the whole toolchain are Rust-independent.

The independent stage-zero test also frames the checked-in operator catalog
directly from the pinned source files and runs the checked seed compiler with
an empty tool PATH. The pure compiler never receives host ports; only its
newly emitted artifact is accepted with the explicit Atlas-memory output
profile. The independent artifact matches the ordinary product build
byte-for-byte and executes under the memory host. The pure forge output
mode still refuses the same operator artifact without creating a file.

### Materialize recovered state

Build the **state** workspace package, then run its artifact with separate
read and write grants, just as with **operator**. The adapter reads
**atlas.journal** and writes **atlas.state** only after the whole journal is
accepted. It uses one line per distinct key, with the most recent amount
winning. Rows appear in order of their final occurrence, and the decimal
output drops leading zeros. A repeated-key example yields:

    ATLAS-STATE/1
    43=11
    41=99

A torn or mismatched journal produces no write and preserves any prior
snapshot. An accepted snapshot uses the standard file host write; it does
not promise filesystem atomicity, fsync, or crash durability. The same
state program is independently compiled and evaluated with a typed memory
port that can only write the named snapshot object.
