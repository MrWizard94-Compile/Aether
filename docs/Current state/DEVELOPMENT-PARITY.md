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
| Language maturity | Text, Bytes, Whole, records and control flow are usable; signed input and imports work together. | Use reusable parsing and validation in the Atlas recovery workspace instead of duplicated app code; surface richer typed results as the workflow needs them. |
| Rust independence | Verified seed rebuilds, an independent pure module path, and the Atlas policy audit on that path. | Reproduce the shipped Atlas audit artifact byte-for-byte against the product workspace build, then inventory capabilities still requiring the Rust host. |
| AI-native authoring | Scoped typed inspection supports guarded edits in single-file Aether. A locked workspace view now exposes verified compiled calls and hashes without source. | Inspect and edit Atlas modules against explicit workspace identity and reject stale dependencies without exposing unrelated units. |
| Practical applications | The six-package Atlas recovery workspace runs a real file-backed journal and receipt workflow. | Prove that the actual operator accepts alternate valid journals, refuses corrupt input, and uses the same parser as the audit. |
| Research validation | Offline controls, reproducible source routing, a balanced planned allocation, and matched edit output. | Freeze Atlas tasks with separately checked valid alternatives; track exact context bytes, validation and collateral changes. Treat model performance as unmeasured until a separately authorized controlled study. |
| Architectural cohesion | Host file reads can now compose with imported libraries in a product project. | Prove one real locked workspace workflow that combines protocol, policy, gates, explicit host capability and versioned application artifacts. |
| Constitutional compliance | A pinned canonical Constitution, cross-platform checks and serial Git publication provide exact revision evidence. | Keep the same verified workflow evidence from product entry point to published revision; failures and incomplete checks remain visible. |

## Follow-on milestone: CGP made in Aether

The substantial next proving ground after ecosystem convergence is the
Composable Game Platform (CGP) made in Aether. The first gate is a playable
vertical slice whose core game state and rules are written in Aether, with a
known replay, a versioned content fixture, and a narrow host boundary for
input, graphics and other platform services. Compare behavior and performance
to the corresponding existing CGP workflow before expanding toward the full
platform. A thin Aether launcher or a native engine with cosmetic scripting
does not count. This milestone does not alter the current CGP repository.

Use the existing [roadmap](ROADMAP.md) for detailed dependencies.
Run independent work concurrently, but merge and verify one exact
publication candidate at a time. Refresh this evidence when a workflow
changes, not when a check merely repeats. No area is declared fully
developed by this baseline.
