# ADR-134: Cross-module immutable records

> Naming note: Project names and paths in this historical record use current Aether naming. The original wording remains in Git history.

**Status:** Accepted — implemented<br>
**Date:** 2026-12-07<br>
**Related Rule IDs:** DOC-ADR-001, DOC-SYNC-001, ENG-WARN-001, TEST-BEHAVIOR-001, SEC-INPUT-001<br>
**Depends on:** ADR-001, ADR-131, ADR-132<br>
**Design:** [GSM-001](../Current%20state/DESIGN-GSM-001-GENERAL-SEED-MODULE-CATALOG.md), [Rust independence](../Current%20state/RUST-INDEPENDENCE.md)

## Context

Previously, immutable `record` declarations were confined to the entry unit in multi-unit projects:

- Both the Rust M11/M22 elaborator (`crates/aether-core/src/modules.rs`) and the GSM-001 seed module catalog compiler (`seed/aether_seed.ae`) rejected `record` / `export record` in library units.
- Exported library weaves could not exchange named domain records across module boundaries, forcing multi-unit showcases such as Gate Drill to exchange raw wire bytes or duplicate record schemas in the entry unit.
- Supporting immutable records across libraries and packages removes that ceiling without widening the AETH bytecode wire format or VM semantics, and unblocks modularizing Aether's own compiler and authoring/verification tooling in Aether itself on the path toward complete Rust independence and self-improvement.

## Decision

1. **Visibility and syntax (`export record` / `record`):**
   - Any unit (`main`, `lib`, or `test`) may declare `record Name [field: Type, ...]` (module-private) and library units may declare `export record Name [field: Type, ...]` (public to direct importers via `alias.Name`).
   - Top-level declaration ordering in module units remains strict: `world` -> `import` -> `record`/`export record` -> `shape` -> `host`/`foreign` -> `weave`/`export weave`/`task weave` (`shape`, `host weave`, and `foreign weave` remain forbidden in library units).
   - Both the Rust elaborator (`AE-MOD-003`) and GSM-001 `compile_modules` (`AE-SEED-017`) reject cross-module references to non-exported library records (`alias.secret`) or unknown record members (`alias.missing`) in `make`, parameter annotations, and `->` return types.

2. **Mangling, rewriting, and hoisting:**
   - Library record declarations are mangled deterministically to `r_<unit_stem>_<record>` (sharing `mangle_unit_stem` / `modules_mangle_prefix` with `m_<stem>_<weave>` across both local units and `package::path` M22 dependencies), while entry-unit record names remain unmangled.
   - Qualified (`alias.record`) and local library (`record`) references are rewritten exclusively outside `#` comment lines and quoted `Text` literals in the canonical structural positions (`record Name`, `make ...`, `: Type`, and `-> Type`), avoiding prefix collisions such as `state` vs `state_v2`.
   - Elaborated output places `world <entry>`, then all reachable unit record declarations in post-order (dependencies before entry), then entry `shape`/`host`/`foreign` prelude declarations, then all reachable weaves in post-order. This guarantees every weave signature referencing an imported record sees the `record` declaration first.

3. **LSP, guarded rename, and GSM-001 seed parity:**
   - `seed/aether_seed.ae` implements matching M11/M22 record parsing, validation, mangling, extraction, and rewriting (`90` weaves, `27,162` instructions, `76` `compile_modules` weaves; verified by two-generation Rust-free Stage-0 fixed point and `seed_self_host`).
   - `apps/aether-cli/src/lsp.rs` extends `hover_at` and `definition_at` to resolve `export record` targets while refusing private library records (`not an exported weave or record`).
   - `crates/aether-core/src/modules/rename.rs` checks `owner.records` alongside weaves and imports in `prepare_rename`, rejecting any weave rename colliding with a record declared in the same unit (`AE-RENAME-001`).

4. **Gate Drill showcase adoption:**
   - Added [`showcases/gate_drill/view.ae`](../../showcases/gate_drill/view.ae) (`export record drill_view`, `export weave decode_view`) to [`gate-drill-console.project.json`](../../gate-drill-console.project.json) and updated [`showcases/gate_drill/console.ae`](../../showcases/gate_drill/console.ae) to import `view.ae` as `codec` and pass `codec.drill_view` across module boundaries.
   - [`showcases/gate_drill/rules.ae`](../../showcases/gate_drill/rules.ae) and [`gate-drill.project.json`](../../gate-drill.project.json) intentionally remain strictly primitive (`record_values=False`) so headless replay verification and `audit_rename_candidate.py` preserve their zero-record primitive proof.

## Consequences

- Multi-unit Aether projects and M22 workspace packages can define, share, and encapsulate immutable record types across libraries without changing AETH v11 wire layout or VM opcodes.
- Product `compile_project_modules`, GSM-001 `forge-modules`, and the retained Rust bootstrap elaborator produce byte-identical AETH artifacts across direct, transitive, package, private-record, and Gate Drill console builds.
- Arena/record composition and records under the Atlas-memory profile remain outside the verified Stage-0 execution route.
