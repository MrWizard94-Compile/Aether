# ADR-135: Project record rename and Stage-0 record candidate audit

> Naming note: Project names and paths in this historical record use current Aether naming. The original wording remains in Git history.

**Status:** Accepted — implemented<br>
**Date:** 2026-12-07<br>
**Related Rule IDs:** DOC-ADR-001, DOC-SYNC-001, ENG-WARN-001, TEST-BEHAVIOR-001, SEC-INPUT-001<br>
**Depends on:** ADR-134<br>
**Design:** [Project rename plans](../Current%20state/PROJECT-WEAVE-RENAME.md), [Rust independence](../Current%20state/RUST-INDEPENDENCE.md)

## Context

[ADR-134](ADR-134-cross-module-immutable-records.md) introduced `export record` across library units and M22 workspace packages. However:

- Closed project structural refactoring (`aether project rename-plan` and `rename-candidate`) only supported `export weave` targets, leaving cross-module `export record` types without safe, digest-pinned project-wide renaming.
- The independent Python Stage-0 bundle auditor (`tools/stage0/audit_rename_candidate.py`) accepted only `aether.project-weave-rename-candidate/v1` and `aether.project-transaction-candidate/v1` on the zero-record profile, preventing independent zero-Rust verification of candidates such as Gate Drill Console (`gate-drill-console.project.json`).

## Decision

1. **Cross-module exported record rename in `crates/aether-core/src/modules/rename.rs`:**
   - Generalized `prepare_rename` into `prepare_rename_kind` supporting both `RenameTarget::Weave` and `RenameTarget::Record`, exposing `plan_project_record_rename` and `prepare_project_record_rename_candidate`.
   - Record renames require an exact `export record` in a `lib` unit (`AE-RENAME-001`), check collision against weaves, records, and import aliases in the declaring unit, compute ordered UTF-8 byte spans across the `export record` header (`declaration`), top-level weave/host/foreign parameter and `->` return types (`type`, skipping quoted strings via `visit_code_parts`), and body `make` sites (`make`, skipping quotes and comments), compile before and after via the GSM-001 product seed path, and emit `aether.project-record-rename-plan/v1` and `aether.project-record-rename-candidate/v1`.
2. **CLI integration (`apps/aether-cli/src/main.rs`):**
   - Added `aether project rename-record-plan <project-file> <declaring-unit> <old-name> <new-name> [--expect-plan-sha256 <digest>]` and `aether project rename-record-candidate ... --expect-plan-sha256 <digest> --output-new <candidate.json>` sharing argument validation with weave rename.
3. **Opt-in Stage-0 candidate audit (`tools/stage0/audit_rename_candidate.py`):**
   - Admitted `aether.project-record-rename-candidate/v1` and added explicit `--record-values` and `--text-input` opt-in flags (`record_values_output=False`, `text_input_output=False` by default) so primitive audits stay strict while multi-unit record and Gate Drill Console candidates rebuild and verify byte-exact against `forge(..., modules=True)` without invoking Rust.

## Consequences

- Agents and developers can plan, pin, package, and independently Stage-0 audit cross-module `export record` renames on real multi-unit projects (verified on `gate-drill-console.project.json` renaming `showcases/gate_drill/view.ae` `drill_view` -> `hud_view`) without altering `seed/aether_seed.ae` or widening AETH v11.
- Default `audit_rename_candidate.py` without `--record-values` continues rejecting record-bearing artifacts fail-closed.
