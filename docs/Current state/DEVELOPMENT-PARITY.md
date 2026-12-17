# Aether development parity

Aether should become its own strongest demonstration of AI-native software
engineering. That requires a language worth building with and an environment
worth building in. Bring the weaker areas up to a comparable standard, with
substantially more practical language work during catch-up, then sustain
development in parallel. Equal maturity does not mean equal commit counts,
equal time on every pass, or identical feature inventories.

## Common bar

An area reaches the bar for its current scope when it has a supported
end-to-end workflow, a real Aether workload, repeatable rejected as well as
successful cases, and a documented limitation and next dependency. Claims
such as language completeness, production Rust independence or improved
agent performance have additional evidence requirements. A scripted
benchmark is an acceptance test, not a substitute for empirical comparison.

| Track | Working evidence | Next convergence check |
| --- | --- | --- |
| Language maturity | Text, Bytes, Whole, records, control flow and reusable signed input parsing work across imports. The Atlas operator consumes a typed journal acceptance flag instead of comparing a numeric error sentinel; the audit uses the same parser. | Expose structured rejection reasons and additional useful journal behavior while preserving existing receipts. |
| Rust independence | The independent primitive seed path reproduces the shipped pure Atlas audit artifact and exact compiler input catalog byte-for-byte; the audit also runs there. | The existing seed compiles the real Atlas operator on the independent interpreter with an empty tool PATH; its exact bytes match the product and run with two explicit memory ports. Next: verify a separately confined native disk-host path. |
| AI-native authoring | Scoped typed inspection supports guarded edits in single-file Aether. A locked Atlas query binds a bounded original source line to verified workspace, catalog and artifact hashes; compiled structure is reported separately. | The guarded Atlas proof selects the exact statement inside its authored weave, then tests changed behavior. In the product LSP, hover and go-to-definition share exact checks for imported weave exports and prefer the open buffer; the signed level-adjustment app tests this against its actual Text library. The [project weave rename pilot](PROJECT-WEAVE-RENAME.md) adds a validated cross-file plan and a no-overwrite candidate bundle, with stale and collision refusal. A general semantic index, cross-package coverage, and atomic in-place workspace updates remain open. |
| Practical applications | The seven-package Atlas workspace shares a parser for strict ATLAS/1 and complete one-to-three-event ATLAS/2 journals. Torn or mismatched commits are refused; the state adapter emits one deterministic last-write-wins snapshot. | Structured reusable query results, recovery resumption and a verified disk durability protocol. |
| Research validation | Offline controls, reproducible source routing, a balanced planned allocation, and matched edit output. | Freeze Atlas tasks with separately checked valid alternatives; track exact context bytes, validation and collateral changes. Treat model performance as unmeasured until a separately authorized controlled study. |
| Architectural cohesion | Host file reads can now compose with imported libraries in a product project. | Prove one real locked workspace workflow that combines protocol, policy, gates, explicit host capability and versioned application artifacts. |
| Constitutional compliance | A pinned canonical Constitution, cross-platform checks and serial Git publication provide exact revision evidence. | Keep the same verified workflow evidence from product entry point to published revision; failures and incomplete checks remain visible. |

## Follow-on milestone: CMSP made in Aether

The substantial next proving ground after ecosystem convergence is the
Composable Modularized Software Platform (CMSP) made in Aether. The first gate is a playable
vertical slice whose core game state and rules are written in Aether, with a
known replay, a versioned content fixture, and a narrow host boundary for
input, graphics and other platform services. Compare behavior and performance
to the corresponding existing CMSP workflow before expanding toward the full
platform. A thin Aether launcher or a native engine with cosmetic scripting
does not count. This milestone does not alter the current CMSP repository.

Use the existing [roadmap](ROADMAP.md) for detailed dependencies.
Run independent work concurrently, but merge and verify one exact
publication candidate at a time. Refresh this evidence when a workflow
changes, not when a check merely repeats. No area is declared fully
developed by this baseline.

### Structured level-adjustment report

`stdlib/level-report.ae` is a product-path variant of the signed-input
application. Its parser constructs one immutable `adjustment` record with
typed acceptance, a normalized dB value, and a reason code. The CLI's app
output distinguishes success (0), malformed signed ASCII syntax (1),
outside the allowed -12 to +12 dB range (2), and input over 256 Unicode
scalars after an optional final LF or CRLF (3). Length takes precedence,
then syntax, then range. Rejected records hold a placeholder value which
the consumer does not display. The bounded accumulator never converts a
huge dB number into a host integer.

The shipped harness compiles and executes the app through both product
seed and bootstrap paths and exercises the input grant. The original
primitive level-adjustment application and its independent execution proof
remain unchanged. This is application-level data composition with existing
record syntax and cross-module `export record` / private `record` scoping (see [ADR-134](../historical%20docs/ADR-134-cross-module-immutable-records.md)), not generic result types.
The [bounded independent record runner](RUST-INDEPENDENCE.md#immutable-record-execution-in-the-independent-runner)
now also runs this application; the full record-capable production runtime
still requires Rust.
