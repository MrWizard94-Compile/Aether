# Aether Atlas Threat Model

## Scope

Atlas is an offline, single-operator demonstration of a bounded journal
recovery path. It protects the boundary that Aether can actually enforce:
verified AETH execution, explicit host grants, bounded guest resources, and
deterministic source/artifact identity. It does not claim to be a production
database, network service, cryptographic ledger, or durable storage engine.

## Assets and trust boundaries

| Asset | Boundary | Control |
| --- | --- | --- |
| Aether source and locked manifests | Repository/workspace input | Offline project and workspace verification plus committed locks. |
| AETH artifact | Compiler-to-VM boundary | The VM parses and verifies the artifact before it can run. The evidence script proves a modified artifact is refused. |
| Journal text | Explicit read grant | operator reads only its constant atlas.journal path through a caller-selected, jail-enforced grant-read root. |
| Receipt text | Explicit write grant | operator writes only its constant atlas.receipt path through grant-write; no directory traversal or input-derived path exists. |
| In-memory replay state | Guest resource boundary | A 512-byte arena controls the three table/buffer allocations; resource outcomes are handled explicitly. |
| Cancellation witness | M19e task-frame boundary | The separate fault persona is a v12 artifact with verifier-approved checkpoints and an erroring sibling. |

## Input handling

The journal is untrusted until the protocol parser accepts it. The accepted
frame has exact ASCII field positions: ATLAS/1 is 62 scalars; ATLAS/2 is
34, 48, or 62 scalars and accepts only a matching final commit. The parser:

1. checks the header, line separators, command text, field widths, and commit
   count;
2. validates each decimal glyph before accepting its decoded event;
3. uses fixed arithmetic folding rather than number, so malformed text does
   not become a numeric-conversion runtime fault; and
4. validates the entire frame before returning a score; it does not accept a
   torn or mismatched commit as a partial transaction. The caller sees a
   rejection and no accepted state.

The locked operator imports the same pure protocol parser and fingerprint
used by the audit. An early scalar bound keeps oversized input away from
the protocol parser. An imported library gains no host services; the
declared file operations remain in the entry adapter and require both
separately granted roots for a successful receipt workflow.

## Deliberate non-goals and residual risk

- The rolling fingerprints are deterministic integrity identifiers, **not**
  cryptographic hashes, signatures, or authentication.
- Aether host I/O can read/write only granted local roots, but operator
  permissions still depend on the human supplying safe roots.
- There is no fsync, atomic rename, crash recovery, multi-process locking, or
  persistent database protocol.
- Error[Whole] is terminal and task cancellation has no guest cleanup hook.
  The fault persona proves the documented cancellation behavior; it does not
  claim transactional rollback.
- The product seed composes the host entry with pure libraries from the
  locked dependency graph. Standalone semantic inspection still cannot
  resolve that graph. Independent stage-zero execution uses only two
  explicitly granted in-memory Atlas ports, never the disk-grant path.
- Inputs remain bounded by the Aether runtime Text limits. The accepted Atlas
  grammar is much stricter: at most 62 ASCII scalars.

The separate state adapter can publish **atlas.state** with an explicit write
grant after the full journal validates. Invalid input does not open a write.
A later valid input uses the ordinary host write and may replace the previous
snapshot; this is not crash durability or a disk transaction. The independent
memory proof has a different, explicitly selected output object and grants no
filesystem access.

## Operational rule

Never run the operator with a broad or sensitive grant root merely because the
example itself uses fixed filenames. Use a dedicated input directory and a
fresh dedicated output directory, as the verification script does.
