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

| Area | Working evidence | Catch-up work before calling it even |
| --- | --- | --- |
| Practical language and data | Whole, Truth, Text, Bytes, records and control flow are usable; signed input now works in an imported application. | Grow a usable parsing/data library from a second runnable workflow. Address structured parse results, data composition and diagnostic quality before calling the stdlib comprehensive. |
| Runtime and Rust independence | Local VM, verified artifacts, independent pure seed rebuild and module workloads. | Extend the independent host from pure tests to selected real workloads with independently verified capability behavior; inventory default paths still requiring Rust. |
| Applications, libraries and ecosystem | One native language showcase, a four-module stdlib, local source packages and locked workspaces. | Build a second non-demo-sized application with versioned, reusable libraries; test install, update and failure recovery as a consumer. |
| Build, test and diagnosis | Project/module build and offline test commands run on Linux and Windows. | Close application-discovered integration gaps and make guest failure actionable in shell/CI workflows without silently changing existing CLI behavior. |
| Human and AI-native authoring | Human CLI/LSP workflows, verified guarded edits and a real example edited through Aether. | Extend scoped inspection and guarded edits to real multi-file work; show source-identity refusals and independent review without paying a full-source context cost unnecessarily. |
| Evidence and architecture | Offline controls, reproducible source routing and a balanced trial allocation. | Expand to independent task families, preserve held-out checks and clearly separate deterministic evidence from any separately authorized live study. |

Use the existing [roadmap](ROADMAP.md) for detailed dependencies.
Run independent work concurrently, but merge and verify one exact
publication candidate at a time. Refresh this evidence when a workflow
changes, not when a check merely repeats. No area is declared fully
developed by this baseline.
