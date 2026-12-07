# ADR-136: Self-hosted modular authoring and zero-Rust self-improvement

> Naming note: Project names and paths in this historical record use current Aether naming. The original wording remains in Git history.

**Status:** Accepted — implemented<br>
**Date:** 2026-12-07<br>
**Related Rule IDs:** DOC-ADR-001, DOC-SYNC-001, ENG-WARN-001, TEST-BEHAVIOR-001, SEC-INPUT-001<br>
**Depends on:** ADR-134, ADR-135<br>
**Design:** [Rust independence](../Current%20state/RUST-INDEPENDENCE.md), [Self-demonstration on control-flow](../Current%20state/SELF-DEMONSTRATION-CONTROL-FLOW.md)

## Context

With [ADR-134](ADR-134-cross-module-immutable-records.md) (`export record`) and [ADR-135](ADR-135-project-record-rename-and-stage0-record-audit.md) (project record rename and Stage-0 record candidate auditing) landed, Aether's compiler (`seed/aether_seed.aeth`) already compiled multi-unit projects on the Python Stage-0 VM without Rust. However:

- Source inspection and structural editing (`structure --bootstrap`, `inspect-statement --bootstrap`, `apply-edit`, `project rename-*`) still lived inside the Rust CLI/library rather than in modular Aether source compiled by the seed itself.
- No zero-Rust Stage-0 developer entrypoint composed seed compilation, multi-unit project testing, Aether-hosted source inspection, digest-pinned statement editing, and closed-loop self-improvement in one auditable workflow.

## Decision

1. **Modular self-hosted authoring engine (`selfhost-authoring.project.json` / `selfhost/authoring/`):**
   - Implemented a 4-unit Aether project (`syntax.ae`, `inspect.ae`, `edit.ae`, `main.ae`) exchanging exported immutable records (`line_slice`, `edit_result`, `unit_summary`) across module boundaries and compiled identically by both `aether project build` and Stage-0 `forge(..., modules=True, record_values_output=True)`:
     - `syntax.ae`: line slicing (`seek "\n"`), prefix/identifier checks, quote- and `#`-comment-aware delimited replacement (`replace_delimited_code`).
     - `inspect.ae`: deterministic scanner emitting `aether.selfhost-inspect/v1` world/import/record/weave reports with line numbers and scalar spans, including scanning the full `seed/aether_seed.ae` source.
     - `edit.ae`: single-statement replacement within a named weave (`edit_weave_statement`, fail-closed `AE-SELF-001`/`002`/`003`, O(1)-splice preserving line endings) and cross-module `export record` rewriting (`rename_record_in_unit`, fail-closed `AE-SELF-004`/`005`).
     - `main.ae`: exported weaves `inspect_source`, `edit_weave_line`, and `rename_record` plus built-in self-test `main` returning `0`.
2. **Zero-Rust Stage-0 developer CLI (`tools/stage0/aether_zero.py`):**
   - Provides offline single-file and multi-unit commands (`check`, `compile`, `run`, `project build`, `project test`, `inspect`, `edit-line --expect-sha256 ... --output-new ... --verify-compile`, `rename-record-plan`, `self-host-verify`) using only Python stdlib, `seed/aether_seed.aeth`, and `selfhost/authoring/` with path confinement, lock verification, and no-overwrite `"xb"` output.
3. **Closed-loop self-improvement proof (`tools/stage0/self_improve.py`):**
   - Demonstrates two non-mutating loops with `PATH` cleared of Rust/Cargo tools:
     1. `selfhost/authoring/` inspects itself, applies `edit_weave_line` + cross-module `rename_record` (`unit_summary` -> `unit_inventory`) to its own units, rebuilds cleanly via `seed/aether_seed.aeth`, passes its own `main` self-test (`exit 0`), inspects external Aether source with the upgraded schema, and verifies fail-closed refusal of invalid edits and `AE-SELF-001`..`004`.
     2. Upgraded `selfhost/authoring/` inspects `seed/aether_seed.ae` (`90` weaves), edits `weave main` (`yield 0` -> `yield 7`), builds `improved_gen1.aeth` via `seed/aether_seed.aeth`, compiles/runs `examples/welcome.ae` (`exit 73`), and (under `--with-seed-fixpoint`) rebuilds itself cleanly to an identical `improved_gen2.aeth`.

## Consequences and Boundaries

- **What works without Rust:** Single-file check/compile/run, GSM-001 M11 project build/test (`stdlib/aether.project.json`, `selfhost-authoring.project.json`, `gate-drill-console.project.json`), Aether-hosted source inspection/editing/record-rename planning, two-generation seed fixed-point builds, and self-improvement of both `selfhost/authoring/` and `seed/aether_seed.ae` on the Stage-0 VM.
- **What still depends on Rust:** Native OS executable lowering (`--native-exe`), offline stdio LSP server (`aether lsp`), AETH v12 task-frame execution, full `aether.ast/v8` recovery dumps, and registry/X.509-lite CLI flows.
- **Research boundary:** Self-hosted authoring mechanics and compiler reproducibility do not establish empirical AI-model uplift without controlled live trials.
