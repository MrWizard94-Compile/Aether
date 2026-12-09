# Read-only project weave rename plan

`aether project rename-plan` resolves an exact exported weave by its
project-relative library path and spelling. It previews the declaration,
local calls in that library, and qualified calls through imports that
actually bind that library. Identical names in other libraries and Text
literals are not edit targets.

```text
aether project rename-plan arena-inventory.project.json showcases/arena_inventory/stock.ae total combine
```

The JSON includes original and candidate AETH digests, a digest for the
manifest, per-unit before/after SHA-256 digests, and ordered zero-based
UTF-8 byte ranges (exclusive end). Both source snapshots are compiled in
memory through the product seed. Every unit is re-read before emitting the
plan. Re-run the same command with `--expect-plan-sha256 <digest>` to refuse
a stale plan. The command never writes an artifact or edits a source file.

This pilot admits one closed project with up to 32 units, including up to
8 test entries, and ordinary exported weaves or exported records (`rename-record-plan` / `rename-record-candidate`). It rejects cross-package
imports, tasks, top-level comptime, and names already declared or imported
in the target unit. For exported records, exact UTF-8 byte spans cover the `export record` declaration, top-level parameter (`: `) and return (`-> `) annotations, and body `make` sites outside quoted Text and comments, emitting `aether.project-record-rename-plan/v1` and `aether.project-record-rename-candidate/v1` (see [ADR-135](../historical%20docs/ADR-135-project-record-rename-and-stage0-record-audit.md)). Only manifest units are read; downstream consumers
outside the project are not searched. Both sides must build, but a build
does not alone prove behavioral equivalence. The acceptance test also
applies the reported spans in a disposable copy and executes the result.
## Projects with tests

All declared modules must be reachable from the main entry or a declared
test entry. Test units participate in the same rename, and test-only libraries
are checked as part of that closed graph. The product compiler builds the
main and every declared test before and after the rename. It does not run
tests or grant capabilities while planning or preparing a candidate. Use
\`aether project test\` on a materialized candidate for behavioral testing.

For test-bearing projects the plan includes a sorted \`test_entries\` list
binding each unit's before/after AETH digests. The candidate and Stage 0 audit
carry candidate test digests, verified by rebuilding each corresponding
entry. No-test plans and bundles omit the field and retain their existing
format and digest behavior. General \`project transaction\` remains main-only.

The earlier [JSON scalar calibration](../research/authorability-sourcing/json-scalar/README.md)
used a pinned build that refused test manifests. That archived failure
is not a behavior report for the updated planner.

The [updated CLI regression](../research/authorability-sourcing/json-scalar/test-role-regression-receipt.json)
uses the shipped JSON project plus a test that calls the renamed export.
It validates four exact edits and two passing tests. Existing no-test plans
and bundles were byte-identical under both CLI builds. To reproduce, run
the [replay script](../research/authorability-sourcing/json-scalar/json_scalar_test_role_regression.py)
with repository, old executable, new executable, and new receipt path.

## Quoted text in conditional heads

The weave and record scanners treat the final block colon in a valid
`choose` or `while` head as a delimiter, not part of the expression.
Text bytes, colons inside Text, and exact source offsets remain unchanged.
The compiled project still determines whether the source is valid.

The [authored regression replay](../research/multi-family-authoring-preflight/semver-inline-regression.json)
records a shipped-stdlib-derived project that the old compiler could
run but its rename planner rejected with `AE-RENAME-001`. The fixed
planner and writer match all 11 expected edits in four audited units
and preserve program output. This was not a model trial.

From the repository root, use a pre-fix CLI built from the receipt's
fixture revision and a CLI with the fix, writing to a new result path:

    python -B docs/research/multi-family-authoring-preflight/semver_inline_regression.py . OLD_AETHER NEW_AETHER NEW_RECEIPT.json

The report records the actual binary hashes; locally rebuilt binaries
may have different hashes. The source and bytecode checks are independent
of those binary hashes.

## Prepare a disposable candidate

Pass the exact reviewed plan digest to write one new bundle:

```text
aether project rename-candidate arena-inventory.project.json showcases/arena_inventory/stock.ae total combine --expect-plan-sha256 <digest> --output-new candidate.json
```

The bundle contains every manifest unit as exact UTF-8 text with its SHA-256,
the candidate manifest and its SHA-256, and the plan, original manifest,
and compiled candidate artifact digests. Existing manifest locks are
refreshed inside the bundle only. The command recompiles the original and
candidate and checks the source again immediately before publishing. It
uses a synced temporary file and a no-replace hard-link on the destination
filesystem. A stale plan, name collision, occupied destination, or a
filesystem without hard-link support does not publish a candidate. There
is no fallback to an overwrite.

This is a complete snapshot for a fresh disposable directory, not an
in-place patch. The acceptance test materializes the candidate, verifies
the emitted bytecode digest, and runs the inventory workload through the
independent interpreter. Only unpack trusted bundles into an empty
directory, preserving the manifest-relative paths. No extractor or
atomic update of an existing workspace is provided. The original files
are not locked against concurrent editors; the bundle represents the
validated snapshot, not a claim about later changes to those files.

## Review an exported weave in one process

`aether project rename-review <project-file> <declaring-unit> <old-name>
<new-name> --output-new <candidate.json>` is the one-process weave path.
It emits and flushes one JSON line, with the same plan and digest as
`rename-plan`. The caller reads and reviews that line, then sends the
exact lowercase plan SHA-256 on stdin followed by LF (CRLF is accepted).
Only the first line can approve the request. Close stdin without a
complete digest to cancel. There is no built-in idle deadline; a
controller supplying the pipe must impose its own deadline as needed.

The process retains only its own locally compiled original and candidate
snapshot across review. It does not accept a plan or cache from disk
and never skips the original/candidate main and declared-test compiles.
It rechecks the manifest and every source at approval and again just
before no-replace publication. Without a valid approval and an unchanged
snapshot it does not publish. As with the separate candidate command,
the original paths are not locked; output is a disposable bundle, not
an in-place workspace edit. The separate, replayable commands and
record-rename commands continue unchanged.

## Verify a reviewed bundle without extracting it

A separate Python Stage 0 audit accepts a reviewed plan SHA-256 and the
expected exact bundle-file SHA-256. Record both from the trusted candidate
before handoff, not from the unverified copy being checked.

    python -B tools/stage0/audit_rename_candidate.py candidate.json --expect-bundle-sha256 BUNDLE_SHA256 --expect-plan-sha256 PLAN_SHA256

The tool checks the manifest digest, unit coverage, bundle order and content
hashes, and any project lock. It rebuilds the closed bundle in memory using
the checked-in seed and the independent primitive verifier and checks exact
AETH equality by SHA-256. Success prints only a compact digest report; the
tool does not write or extract anything or execute the candidate. This path defaults
to ordinary main/library modules in the pure primitive profile and
deliberately refuses artifacts needing records, arenas, or host ports. Pass
`--record-values` and/or `--text-input` to explicitly opt in when auditing
`aether.project-record-rename-candidate/v1` or text-input record projects such as `gate-drill-console.project.json`.
It verifies the candidate bytes, not the current workspace, plan provenance,
or behavioral equivalence. Tests separately execute the locked module
example and Gate Drill replay after independent rebuild.

## Inspect a bounded imported call

`aether project inspect-call <project-file> --line <one-based-line>`
selects a direct `yield call alias.member` or
`bind name <- call alias.member` in the authored main unit. It resolves the
manifest-declared alias and exported callee, checks the closed snapshot on
the product compiler, and requires exactly one static edge to that callee
in compiled main. It reports argument spelling and position beside the
callee's declared parameter names.

    aether project inspect-call arena-inventory.project.json --line 21
    aether project inspect-call stdlib/level-adjustment.project.json --line 26

The first example is the unchanged v1 tail-call report, with named Whole
arguments. The second uses the v2 bound-call report, naming the binding
and marking argument spelling (`name` or decimal `literal`) and
parameter passing mode. A bound call accepts owned Whole names and
signed decimal literals, and borrowed Text names spelled `borrow name`.
Both forms require a verified total export returning Whole. The inspector
reports spelling and declared modes, not runtime values or bytecode
source locations.

Both reports include caller and callee source digests, the manifest and
closed snapshot digests, and the verified executable digest. The command
refuses multiple compiled calls to that callee from main, unsupported
statement and argument forms, stale locks, or non-closed graphs. It
does not run guest code, access host input, create an edit, or report
whole-project AST or dynamic call frequency. The separate
`inspect-statement --bootstrap` contract is unchanged.

## Prepare a general coordinated project change

Rename now shares the bounded snapshot and candidate packaging code with
a caller-supplied multi-unit transaction. Its targets are existing units
in the same closed project. A request JSON object has schema
aether.project-transaction/v1, expected_project_sha256 (of the exact
manifest bytes), and a changes array with unit, expected_unit_sha256
(of the original unit bytes), and source (the full replacement) per unit.

    aether project transaction-plan project.json change.json
    aether project transaction-candidate project.json change.json --expect-plan-sha256 PLAN_SHA256 --output-new candidate.json

The plan shows original and candidate digests for all units and both
compiled artifacts, without returning source. The expected plan binds
the exact request bytes, the original snapshot and the compiled result.
The publisher revalidates and re-reads the originals, then delivers a
single new verified bundle and refreshes any lock inside that bundle
only. The same independent audit accepts its candidate schema when the
project stays within the pure profile. After building both preimages,
the transaction fixture changes a library function's arity and its
caller together. Either half alone is refused; the complete locked
candidate independently executes the intended result.

This first foundation accepts explicit replacements, not general
semantic intents. It does not interpret prose, discover edits beyond
the rename command, apply changes in place, add or remove units, accept
package-spanning edits, or establish behavior for arbitrary candidates
from compilation alone.

For smaller review packets, request schema aether.project-transaction/v2
replaces each unit's source field with an edits array. Each edit gives
start_byte and exclusive end_byte in the original UTF-8 bytes, with exact
before and replacement after text. Ranges must be in ascending order,
must not overlap or share a start, and must fall on UTF-8 boundaries. Use
an empty before value for an insertion or empty after for a deletion.
The manifest and whole-unit pins still apply, with a cap of 4,096 spans per
request. The same read-only snapshot, project build, lock refresh and
candidate audit apply. This is an explicit localized edit format, not an
inference of semantic intent or in-place workspace mutation.
