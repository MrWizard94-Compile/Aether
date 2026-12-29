# AGENTS — Project Entry Point (Aether)

**Canonical Constitution:** [WPAI accepted source](https://github.com/MrWizard94-Compile/Agents-Constitution)

**Project gate pin:** `tools/constitution-pin.txt` (accepted commit SHA, then verifier SHA-256).
**Project-specific rules:** [MANIFEST.md](MANIFEST.md), [docs/](docs/), and this pointer.

For each top-level WPAI task, freeze the then-accepted canonical main revision
and follow that revision's `SKILL.md` and `references/always-load.md`, including
its SOP and applicable law. A cached copy is only usable as described by
canonical law. No project file forks or overrides that law.

To run the reproducible product gate, prepare a separate checkout of the
reviewed pin. CI uses a literal SHA checked against the same pin. Neither the
offline gate nor the showcase searches adjacent folders or fetches code.

```powershell
$pin = Get-Content ./tools/constitution-pin.txt -TotalCount 1
git -c core.autocrlf=false clone https://github.com/MrWizard94-Compile/Agents-Constitution.git ../wpai-law-for-aether
git -C ../wpai-law-for-aether checkout --detach $pin
$env:WPAI_CONSTITUTION_ROOT = (Resolve-Path ../wpai-law-for-aether).Path
python tools/check-constitution.py
```

The gate pin is not proof of what is currently accepted on main. Refresh the
pin, verifier digest, and CI ref together after independently verifying
acceptance and byte fidelity. A missing or mismatched checkout blocks the
gate; do not claim a gate pass when only individual checks were run.

## Project-local law (Level 4)

### Mission

This repository hosts **Aether**: a local-first language and CLI toolchain.
Aether parses only Aether source, emits **AETH** bytecode, verifies every
artifact, and runs it in the Aether VM. It never transpiles source to Rust, C,
JavaScript, LLVM, or another language.

**Stage status:** Stage 7 (bounded arenas and Copy-element buffers), M4
(the bounded `Error[Whole]` effect), M5 (literal deterministic `comptime bind`),
M6 (explicit layout shapes and dual-layout tables), M7 (structured nurseries),
and M8 (capability-closed pure host ABI pilot) are implemented on the
seed-hosted product compile path in Aether 0.11 / AETH v11. Toolchain package
0.12 added offline project verify and format (M9); package **0.13** adds multi-unit nested project integrity (M10); package **0.18** completes modules (M11), fine-grained edits (M12), and bounded offline LSP M13a+M13b (`aether lsp [--project …]`); package **0.19** adds grant-backed host I/O (M14); package **0.20** adds comptime Whole name chaining (M15); package **0.21** allows terminal handle over live resources (M16); package **0.22** adds offline `aether test` (M17); package **0.23** adds offline multi-package workspaces (M18); package **0.24** adds stdlib layer 0 (M20) and cross-package imports (M22); package **0.25** adds product-path `release` (M19a; seed≡bootstrap proven); package **0.26** adds nursery×resource Policy A (M19b); package **0.27** expands pure stdlib layer 1 (M20b); package **0.28** adds project `role: test` / `aether project test` (M17b); package **0.29** adds optional grants on tests (M17c); package **0.30** adds structured test reports (M17d); package **0.31** adds M21 foreign weave pilot (Whole-only; `--grant-lib`; human residual-risk accepted; seed≡bootstrap proven for foreign-pilot); package **0.32** adds M19d multi-weave arenas and Policy A+ resourceful total spawn callees with cooperative Policy B bounds (ADR-035/036); package **0.33** adds M23 pure comptime weave calls; BARP Phase 1 (package **0.36** era) makes the seed interpret raw M23 D2a call source natively (no materialization bridge); package **0.34** adds RTP-001 ASCII Text fast-path (no AETH change); package **0.35** adds PKG-001 offline workspace locks; package **0.36** adds M19e active-frame cancellation (`task weave` / `checkpoint`, AETH **v12**).
Package **0.37** adds M25 transparent local source-package pack, verify,
publish, cache install, and cache verification with no language, AETH, seed,
VM, or guest-capability change.
Default CLI compilation uses the Aether-written seed compiler. Rust
bootstrap remains for seed rebuild (`compile --bootstrap`), `check --bootstrap`
AST recovery, format/structure recovery, and proof dual-compare. Product
acceptance for default CLI check/format/structure, product compile, and seed
rebuild is the seed path (ADR-064/067). ADR-133 adds a single-file rejection
oracle: ordinary default check and compile still emit seed bytecode, and they
reject any program the bootstrap validator rejects, with a source file, line,
and column. Framed catalogs, bundles, and envelopes stay seed-only. Bootstrap
is recovery/oracle (`--bootstrap`, dual-compare, full `aether.ast/v8` — product
owns top-level weave/record, weave-body statements, and nested choose/while
body lists ADR-065/068/069/071). LSP hover/definition are product-surface (ADR-066). General bounded M11/M22 module graphs are catalog-framed by the host and seed-elaborated through GSM-001 (ADR-131); Rust elaboration is bootstrap/reference oracle only. Seed Profile self-host, all shipped seed-path examples,
the complete prior canonical surface (including records), the documented M2–M8
corpora, the M19a release corpus, the M19b nursery-resource corpus, the M19d
spawn-arena corpus, the M21 foreign-pilot corpus, and the M23/M19e documented
corpora match bootstrap byte-for-byte where claimed in tests. Full diagnostic
parity is not claimed for the seed. M23 pure calls are seed-native under the
D2a body subset (`seed_interprets_m23_comptime_calls_natively`; ADR-043 Phase 1).

### Product docs (Level 4)

| Role | Path |
|------|------|
| Overview | [README.md](README.md) |
| Contract / release gate | [MANIFEST.md](MANIFEST.md) |
| Documentation gateway | [docs/README.md](docs/README.md) — [current state](docs/Current%20state/README.md) is authoritative for living product docs; [historical docs](docs/historical%20docs/README.md) preserves dated evidence. |
| Architecture | [docs/ARCHITECTURE.md](docs/Current%20state/ARCHITECTURE.md) |
| Language (0.11 surface / 0.37 toolchain current) | [docs/AETHER_0.37.md](docs/Current%20state/AETHER_0.37.md), [docs/AETHER_0.13.md](docs/historical%20docs/AETHER_0.13.md), [docs/AETHER_0.12.md](docs/historical%20docs/AETHER_0.12.md), [docs/AETHER_0.11.md](docs/Current%20state/AETHER_0.11.md), [docs/AETHER_0.10.md](docs/historical%20docs/AETHER_0.10.md), [docs/AETHER_0.9.md](docs/historical%20docs/AETHER_0.9.md), [docs/AETHER_0.8.md](docs/historical%20docs/AETHER_0.8.md), [docs/AETHER_0.7.md](docs/historical%20docs/AETHER_0.7.md), [docs/AETHER_0.6.md](docs/historical%20docs/AETHER_0.6.md), [docs/AETHER_0.5.md](docs/historical%20docs/AETHER_0.5.md), [docs/AETHER_0.4.md](docs/historical%20docs/AETHER_0.4.md) |
| Record decision | [docs/ADR-001-records-and-aeth-v5.md](docs/historical%20docs/ADR-001-records-and-aeth-v5.md) |
| AI-first design foundation | [docs/NORTH_STAR.md](docs/Current%20state/NORTH_STAR.md), [docs/CORE_CLAIMS.md](docs/Current%20state/CORE_CLAIMS.md), [docs/ADR-002-ai-first-design-foundation.md](docs/historical%20docs/ADR-002-ai-first-design-foundation.md) |
| M1/M2 resource decisions | [docs/DESIGN-M1-VALUE-RESOURCE-SEMANTICS.md](docs/historical%20docs/DESIGN-M1-VALUE-RESOURCE-SEMANTICS.md), [docs/ADR-003-value-resource-semantics.md](docs/historical%20docs/ADR-003-value-resource-semantics.md), [docs/ADR-004-aeth-v6-bounded-resources.md](docs/historical%20docs/ADR-004-aeth-v6-bounded-resources.md), [docs/M1-VALIDATION-MATRIX.md](docs/historical%20docs/M1-VALIDATION-MATRIX.md) |
| M3–M9 authoring, effects, layout, host ABI, project tooling | [docs/AETHER_AUTHORING_PROTOCOL_v6.md](docs/historical%20docs/AETHER_AUTHORING_PROTOCOL_v6.md), [docs/ADR-007-m4-typed-error-effect.md](docs/historical%20docs/ADR-007-m4-typed-error-effect.md), [docs/ADR-008-m5-deterministic-comptime.md](docs/historical%20docs/ADR-008-m5-deterministic-comptime.md), [docs/ADR-009-m6-explicit-layout-shapes.md](docs/historical%20docs/ADR-009-m6-explicit-layout-shapes.md), [docs/ADR-010-m7-structured-concurrency.md](docs/historical%20docs/ADR-010-m7-structured-concurrency.md), [docs/ADR-011-m8-host-abi-pilot.md](docs/historical%20docs/ADR-011-m8-host-abi-pilot.md), [docs/ADR-012-m9-project-tooling.md](docs/historical%20docs/ADR-012-m9-project-tooling.md), [docs/DESIGN-M8-HOST-ABI-PILOT.md](docs/historical%20docs/DESIGN-M8-HOST-ABI-PILOT.md), [docs/DESIGN-M9-PROJECT-TOOLING.md](docs/historical%20docs/DESIGN-M9-PROJECT-TOOLING.md), [docs/M4-VALIDATION-MATRIX.md](docs/historical%20docs/M4-VALIDATION-MATRIX.md), [docs/M5-VALIDATION-MATRIX.md](docs/historical%20docs/M5-VALIDATION-MATRIX.md), [docs/M6-VALIDATION-MATRIX.md](docs/historical%20docs/M6-VALIDATION-MATRIX.md), [docs/M7-VALIDATION-MATRIX.md](docs/historical%20docs/M7-VALIDATION-MATRIX.md), [docs/M8-VALIDATION-MATRIX.md](docs/historical%20docs/M8-VALIDATION-MATRIX.md), [docs/M9-VALIDATION-MATRIX.md](docs/historical%20docs/M9-VALIDATION-MATRIX.md) |
| Research and roadmap | [docs/research/](docs/historical%20docs/research/), [docs/ROADMAP.md](docs/Current%20state/ROADMAP.md), [docs/ROADMAP-MAINSTREAM-MATURITY.md](docs/historical%20docs/ROADMAP-MAINSTREAM-MATURITY.md) |
| Seed Profile | [docs/SEED_PROFILE.md](docs/Current%20state/SEED_PROFILE.md) |
| Forge ABI | [docs/FORGE_CONTRACT.md](docs/Current%20state/FORGE_CONTRACT.md) |
| Studio retirement decision | [docs/ADR-006-retire-aether-studio.md](docs/historical%20docs/ADR-006-retire-aether-studio.md) |
| Migration audit | [AUDIT_REPORT.md](AUDIT_REPORT.md) |
| Full project progress report | [docs/PROGRESS_REPORT-FULL-PROJECT.md](docs/Current%20state/PROGRESS_REPORT-FULL-PROJECT.md) (2026-08-10) |
| Aether-only language showcase | [showcases/aether-ledger/](showcases/aether-ledger/) — multi-package integrity ledger + demos |
| Full project audit (latest) | [docs/AUDIT_REPORT-2026-08-10-FULL-PROJECT.md](docs/historical%20docs/AUDIT_REPORT-2026-08-10-FULL-PROJECT.md) |
| Completion readiness audit | [docs/AUDIT_REPORT-2026-08-04-COMPLETION-READINESS.md](docs/historical%20docs/AUDIT_REPORT-2026-08-04-COMPLETION-READINESS.md) |
| Technical preview threat model | [docs/THREAT_MODEL-TECHNICAL-PREVIEW.md](docs/historical%20docs/THREAT_MODEL-TECHNICAL-PREVIEW.md) |
| Capable host threat model v2 | [docs/THREAT_MODEL-v2-CAPABLE-HOST.md](docs/Current%20state/THREAT_MODEL-v2-CAPABLE-HOST.md) |
| M14 host I/O (implemented 0.19) | [docs/AETHER_0.19.md](docs/historical%20docs/AETHER_0.19.md), [docs/DESIGN-M14-HOST-IO-CAPABILITIES.md](docs/historical%20docs/DESIGN-M14-HOST-IO-CAPABILITIES.md), [docs/ADR-018-m14-host-io-capabilities.md](docs/historical%20docs/ADR-018-m14-host-io-capabilities.md), [docs/M14-VALIDATION-MATRIX.md](docs/historical%20docs/M14-VALIDATION-MATRIX.md) |
| M15 comptime expansion (implemented 0.20) | [docs/AETHER_0.20.md](docs/historical%20docs/AETHER_0.20.md), [docs/DESIGN-M15-COMPTIME-EXPANSION.md](docs/historical%20docs/DESIGN-M15-COMPTIME-EXPANSION.md), [docs/ADR-019-m15-comptime-expansion.md](docs/historical%20docs/ADR-019-m15-comptime-expansion.md), [docs/M15-VALIDATION-MATRIX.md](docs/historical%20docs/M15-VALIDATION-MATRIX.md) |
| M16 resource↔handle (implemented 0.21) | [docs/AETHER_0.21.md](docs/historical%20docs/AETHER_0.21.md), [docs/DESIGN-M16-RESOURCE-EFFECT.md](docs/historical%20docs/DESIGN-M16-RESOURCE-EFFECT.md), [docs/ADR-020-m16-resource-effect.md](docs/historical%20docs/ADR-020-m16-resource-effect.md), [docs/M16-VALIDATION-MATRIX.md](docs/historical%20docs/M16-VALIDATION-MATRIX.md) |
| M17 offline test runner (implemented 0.22) | [docs/AETHER_0.22.md](docs/historical%20docs/AETHER_0.22.md), [docs/DESIGN-M17-OFFLINE-TEST-RUNNER.md](docs/historical%20docs/DESIGN-M17-OFFLINE-TEST-RUNNER.md), [docs/ADR-021-m17-offline-test-runner.md](docs/historical%20docs/ADR-021-m17-offline-test-runner.md), [docs/M17-VALIDATION-MATRIX.md](docs/historical%20docs/M17-VALIDATION-MATRIX.md) |
| M18 offline workspace (implemented 0.23) | [docs/AETHER_0.23.md](docs/historical%20docs/AETHER_0.23.md), [docs/DESIGN-M18-OFFLINE-WORKSPACE.md](docs/historical%20docs/DESIGN-M18-OFFLINE-WORKSPACE.md), [docs/ADR-022-m18-offline-workspace.md](docs/historical%20docs/ADR-022-m18-offline-workspace.md), [docs/M18-VALIDATION-MATRIX.md](docs/historical%20docs/M18-VALIDATION-MATRIX.md) |
| Current package contract | [docs/AETHER_0.37.md](docs/Current%20state/AETHER_0.37.md) — M25 local source-package publication; also [0.33](docs/historical%20docs/AETHER_0.33.md) M23, [0.34](docs/historical%20docs/AETHER_0.34.md) RTP-001, [0.35](docs/historical%20docs/AETHER_0.35.md) PKG-001, [0.36](docs/historical%20docs/AETHER_0.36.md) M19e |
| M19–M23 portfolio | M19a–d [docs/AETHER_0.25.md](docs/historical%20docs/AETHER_0.25.md)–[0.32](docs/historical%20docs/AETHER_0.32.md); M19e [ADR-042](docs/historical%20docs/ADR-042-m19e-active-frame-cancel.md); M23 [ADR-039](docs/historical%20docs/ADR-039-m23-comptime-pure-calls.md); full status [docs/PROGRESS_REPORT-FULL-PROJECT.md](docs/Current%20state/PROGRESS_REPORT-FULL-PROJECT.md) |
| Technical preview 0.36 | [docs/DELIVERY_REPORT-2026-08-08-TECHNICAL-PREVIEW-0.36.md](docs/historical%20docs/DELIVERY_REPORT-2026-08-08-TECHNICAL-PREVIEW-0.36.md), [docs/THREAT_MODEL-0.36-TECHNICAL-PREVIEW.md](docs/historical%20docs/THREAT_MODEL-0.36-TECHNICAL-PREVIEW.md) |
| Technical preview notes | [docs/RELEASE_NOTES-TECHNICAL-PREVIEW.md](docs/historical%20docs/RELEASE_NOTES-TECHNICAL-PREVIEW.md) |
| M10 multi-unit projects | [docs/AETHER_0.13.md](docs/historical%20docs/AETHER_0.13.md), [docs/DESIGN-M10-MULTI-UNIT-PROJECTS.md](docs/historical%20docs/DESIGN-M10-MULTI-UNIT-PROJECTS.md), [docs/ADR-013-m10-multi-unit-projects.md](docs/historical%20docs/ADR-013-m10-multi-unit-projects.md), [docs/M10-VALIDATION-MATRIX.md](docs/historical%20docs/M10-VALIDATION-MATRIX.md) |
| Post-M10 track portfolio | [docs/ADR-014-post-m10-track-portfolio.md](docs/historical%20docs/ADR-014-post-m10-track-portfolio.md), [docs/DESIGN-POST-M10-TRACK-PORTFOLIO.md](docs/historical%20docs/DESIGN-POST-M10-TRACK-PORTFOLIO.md) |
| M11 language modules | [docs/AETHER_0.12-MODULES.md](docs/historical%20docs/AETHER_0.12-MODULES.md), [docs/DESIGN-M11-LANGUAGE-MODULES.md](docs/historical%20docs/DESIGN-M11-LANGUAGE-MODULES.md), [docs/ADR-015-m11-language-modules.md](docs/historical%20docs/ADR-015-m11-language-modules.md), [docs/M11-VALIDATION-MATRIX.md](docs/historical%20docs/M11-VALIDATION-MATRIX.md) |
| M12 fine-grained edits | [docs/AETHER_AUTHORING_PROTOCOL_v7.md](docs/historical%20docs/AETHER_AUTHORING_PROTOCOL_v7.md), [docs/DESIGN-M12-FINE-GRAINED-EDITS.md](docs/historical%20docs/DESIGN-M12-FINE-GRAINED-EDITS.md), [docs/ADR-016-m12-fine-grained-edits.md](docs/historical%20docs/ADR-016-m12-fine-grained-edits.md), [docs/M12-VALIDATION-MATRIX.md](docs/historical%20docs/M12-VALIDATION-MATRIX.md) |
| M13 bounded LSP | [docs/DESIGN-M13-BOUNDED-LSP.md](docs/historical%20docs/DESIGN-M13-BOUNDED-LSP.md), [docs/ADR-017-m13-bounded-lsp.md](docs/historical%20docs/ADR-017-m13-bounded-lsp.md), [docs/M13-VALIDATION-MATRIX.md](docs/historical%20docs/M13-VALIDATION-MATRIX.md) |
| Mainstream maturity roadmap | [docs/ROADMAP-MAINSTREAM-MATURITY.md](docs/historical%20docs/ROADMAP-MAINSTREAM-MATURITY.md) |
| M32a/M32b verified-execution evidence | [docs/ADR-104-m32a-verified-execution-benchmarks.md](docs/historical%20docs/ADR-104-m32a-verified-execution-benchmarks.md), [docs/ADR-105-m32b-profile-bound-comparisons.md](docs/historical%20docs/ADR-105-m32b-profile-bound-comparisons.md), [docs/DESIGN-M32A-VERIFIED-EXECUTION-BENCHMARKS.md](docs/historical%20docs/DESIGN-M32A-VERIFIED-EXECUTION-BENCHMARKS.md), [docs/DESIGN-M32B-PROFILE-BOUND-COMPARISONS.md](docs/historical%20docs/DESIGN-M32B-PROFILE-BOUND-COMPARISONS.md), [docs/M32A-VALIDATION-MATRIX.md](docs/Current%20state/M32A-VALIDATION-MATRIX.md), [docs/M32B-VALIDATION-MATRIX.md](docs/Current%20state/M32B-VALIDATION-MATRIX.md) — closed `aether bench` corpus plus strict profile-bound local report comparison; post-0.36, no language/AETH/capability expansion |
| Law forks F-NATIVE / F-REGISTRY (authorized; through M35j / M24i) | [docs/HUMAN-AUTHORIZE-NATIVE.md](docs/Current%20state/HUMAN-AUTHORIZE-NATIVE.md), [docs/HUMAN-AUTHORIZE-REGISTRY.md](docs/Current%20state/HUMAN-AUTHORIZE-REGISTRY.md), [docs/ADR-059-f-native-authorized-m35a-aeth-to-c.md](docs/historical%20docs/ADR-059-f-native-authorized-m35a-aeth-to-c.md)–[docs/ADR-099-m35j-native-cross-compile-target-matrix.md](docs/historical%20docs/ADR-099-m35j-native-cross-compile-target-matrix.md), [docs/ADR-060-f-registry-authorized-m24a-offline-cache.md](docs/historical%20docs/ADR-060-f-registry-authorized-m24a-offline-cache.md)–[docs/ADR-100-m24i-registry-x509-lite-ca-store.md](docs/historical%20docs/ADR-100-m24i-registry-x509-lite-ca-store.md) |
| Human ordered backlog (2026-08-05) | [docs/BACKLOG-HUMAN-2026-08-05.md](docs/historical%20docs/BACKLOG-HUMAN-2026-08-05.md) |
| M23 T-CT pure comptime calls | [docs/DESIGN-M23-COMPTIME-PURE-CALLS.md](docs/historical%20docs/DESIGN-M23-COMPTIME-PURE-CALLS.md), [docs/ADR-039-m23-comptime-pure-calls.md](docs/historical%20docs/ADR-039-m23-comptime-pure-calls.md), [docs/M23-VALIDATION-MATRIX.md](docs/Current%20state/M23-VALIDATION-MATRIX.md) |
| M25 local package publication | [docs/AETHER_0.37.md](docs/Current%20state/AETHER_0.37.md), [docs/DESIGN-M25-LOCAL-PACKAGE-PUBLICATION.md](docs/historical%20docs/DESIGN-M25-LOCAL-PACKAGE-PUBLICATION.md), [docs/ADR-107-m25-local-package-publication.md](docs/historical%20docs/ADR-107-m25-local-package-publication.md), [docs/M25-VALIDATION-MATRIX.md](docs/Current%20state/M25-VALIDATION-MATRIX.md), [docs/THREAT_MODEL-0.37-LOCAL-PACKAGES.md](docs/Current%20state/THREAT_MODEL-0.37-LOCAL-PACKAGES.md), [docs/DELIVERY_REPORT-2026-08-11-M25-LOCAL-PACKAGE-PUBLICATION.md](docs/historical%20docs/DELIVERY_REPORT-2026-08-11-M25-LOCAL-PACKAGE-PUBLICATION.md) |
| GSM-001 seed-native modules | [docs/DESIGN-GSM-001-GENERAL-SEED-MODULE-CATALOG.md](docs/Current%20state/DESIGN-GSM-001-GENERAL-SEED-MODULE-CATALOG.md), [docs/ADR-131-gsm-general-seed-module-catalog.md](docs/historical%20docs/ADR-131-gsm-general-seed-module-catalog.md), [docs/ADR-132-gsm-self-host-import-needle.md](docs/historical%20docs/ADR-132-gsm-self-host-import-needle.md), [docs/ADR-133-honest-default-check.md](docs/historical%20docs/ADR-133-honest-default-check.md), [docs/ADR-134-cross-module-immutable-records.md](docs/historical%20docs/ADR-134-cross-module-immutable-records.md), [docs/ADR-135-project-record-rename-and-stage0-record-audit.md](docs/historical%20docs/ADR-135-project-record-rename-and-stage0-record-audit.md), [docs/ADR-136-self-hosted-authoring-and-zero-rust-self-improvement.md](docs/historical%20docs/ADR-136-self-hosted-authoring-and-zero-rust-self-improvement.md), [docs/GSM-VALIDATION-MATRIX.md](docs/Current%20state/GSM-VALIDATION-MATRIX.md), [docs/THREAT_MODEL-GSM-001-SEED-MODULE-CATALOG.md](docs/Current%20state/THREAT_MODEL-GSM-001-SEED-MODULE-CATALOG.md), [delivery report](docs/historical%20docs/DELIVERY_REPORT-2026-08-27-GSM-001-GENERAL-SEED-MODULE-CATALOG.md) |
| BARP bootstrap authority reduction | [docs/ADR-043-bootstrap-authority-reduction.md](docs/historical%20docs/ADR-043-bootstrap-authority-reduction.md)–[docs/ADR-131-gsm-general-seed-module-catalog.md](docs/historical%20docs/ADR-131-gsm-general-seed-module-catalog.md), [docs/DESIGN-BARP-001-BOOTSTRAP-AUTHORITY-REDUCTION.md](docs/Current%20state/DESIGN-BARP-001-BOOTSTRAP-AUTHORITY-REDUCTION.md), [docs/BARP-VALIDATION-MATRIX.md](docs/Current%20state/BARP-VALIDATION-MATRIX.md), [docs/GSM-VALIDATION-MATRIX.md](docs/Current%20state/GSM-VALIDATION-MATRIX.md), [docs/SBP-VALIDATION-MATRIX.md](docs/Current%20state/SBP-VALIDATION-MATRIX.md), [docs/THREAT_MODEL-SBP-001-SEED-BUNDLE.md](docs/Current%20state/THREAT_MODEL-SBP-001-SEED-BUNDLE.md), [docs/THREAT_MODEL-SBP-002-SEED-CHAIN.md](docs/Current%20state/THREAT_MODEL-SBP-002-SEED-CHAIN.md), [docs/THREAT_MODEL-SBP-003-SEED-FANIN.md](docs/Current%20state/THREAT_MODEL-SBP-003-SEED-FANIN.md), [SBP-003 delivery](docs/historical%20docs/DELIVERY_REPORT-2026-08-26-BARP-SEED-NATIVE-FANIN-BUNDLE-PROFILE.md), and [GSM-001 delivery](docs/historical%20docs/DELIVERY_REPORT-2026-08-27-GSM-001-GENERAL-SEED-MODULE-CATALOG.md) — product-default toolchain; ADR-128/129/130 and GSM-001 release verified; residual full seed-SPEAK matrix only |
| Full project audit baseline / active progress (2026-08-11) | [docs/AUDIT_REPORT-2026-08-11-FULL-PROJECT.md](docs/historical%20docs/AUDIT_REPORT-2026-08-11-FULL-PROJECT.md), [docs/PROGRESS_REPORT-FULL-PROJECT.md](docs/Current%20state/PROGRESS_REPORT-FULL-PROJECT.md) |
| Legacy intake | [docs/LEGACY.md](docs/historical%20docs/LEGACY.md) |

### Stack pins

| Layer | Pin |
|-------|-----|
| Language / package | Rust workspace, edition 2021, `rust-version = "1.88"` |
| Core crate | `aether-core` at `crates/aether-core` (package version **0.37.0**) |
| CLI binary | `aether` via `apps/aether-cli` (package `aether-cli` **0.37.0**) |
| Artifact format | AETH **v4–v11** compatibility input + deterministic **v11** default / **v12** when M19e task frames present (`TASK_CHECKPOINT` 67; `RELEASE` 66) |
| Product compile | Seed forge-first (ADR-049); GSM-001 bounded general M11/M22 catalog elaboration (host frames manifest-authorized opaque source only; seed parses/resolves/mangles/rewrites); legacy bounded ADR-128 v1, ADR-129 v2, and ADR-130 v3 bundle profiles; `AE-SEED-001`–`007` preflights plus coarse GSM `AE-SEED-017`; dual-compare tests/gate; M19e v12 |
| Foreign ABI (M21) | Whole-only pilot; `--grant-lib KEY=PATH`; host load after verify; residual native risk accepted by human; seed dual-compare proven |
| Bootstrap | recovery `--bootstrap` / dual-compare oracle / full `aether.ast/v8` (product owns seed rebuild ADR-067 and structural product ops ADR-065–071) |
| Seed compiler | `seed/aether_seed.ae` + checked-in `seed/aether_seed.aeth` |
| Authoring | `aether.ast/v8`, `aether.edit/v8`, `aether.diagnostic/v8`, plus zero-Rust [`selfhost/authoring/`](selfhost-authoring.project.json), [`tools/stage0/aether_zero.py`](tools/stage0/aether_zero.py) ([ADR-136](docs/historical%20docs/ADR-136-self-hosted-authoring-and-zero-rust-self-improvement.md)), and zero-Rust SEF/CMSP platform suites ([PLATFORMS-CGP-SEF.md](docs/Current%20state/PLATFORMS-CGP-SEF.md)) |

### Project invariants (may tighten canonical standards)

1. **Seed-hosted product compile** — CLI default compile uses the Aether-written seed; bootstrap is not the product compiler. Ordinary single-file check and compile also reject any program the bootstrap validator rejects (ADR-133).
2. **Verify before run / write** — VM and forge only accept verified supported AETH v4–v12 (v12 for M19e task frames).
3. **No ambient host capability leak** — default run installs only pure fixtures; grant-backed I/O (M14) requires explicit operator `--grant-*` roots/names and path jail; no shell and no network unless an operator explicitly invokes an authorized fork (F-REGISTRY `registry fetch-signed` over file/http/https, size- and time-bounded; F-NATIVE host C/LLVM toolchain on `compile --native-*` requests); forge host owns I/O after verification.
4. **Honest self-host claims** — dual-compare only where proven (including M19e/M23/SBP/GSM corpora as documented); M23 is seed-native only under its D2a body subset, SBP-001 only under its exact two-unit pure Whole profile, SBP-002 only under its exact foundation -> bridge -> entry profile, SBP-003 only under its exact left leaf + right leaf -> merge -> entry fan-in profile, and GSM-001 only under its closed scalar-framed catalog bounds and manifest-authorized direct-package policy; do not claim full diagnostic parity, seed filesystem discovery, dynamic/transitive package authority, or unbounded general module graphs.
5. **CLI authority boundary** — the CLI reads only caller-selected local files and writes source or artifacts only to an explicit output path after the required validation/seed-compile path; it has no model integration, and uses the network or a host toolchain only for the explicitly requested F-REGISTRY fetch and F-NATIVE lowering paths.
6. **Legacy is reference only** — `legacy/` is never a production build input.
7. **Zero-warning gate** — workspace Clippy `all = "deny"`; `unsafe_code = "deny"` (scoped `allow` only for M21 `ffi` load path after human residual-risk acceptance).

### Commands (quality gate)

From repository root `C:\WPAI\Software\Aether` (or equivalent checkout):

```powershell
# Preferred offline gate (TP-1 / day-to-day)
pwsh -File .\tools\aether-gate.ps1 -Mode quick

# Technical preview / release-blocking (includes seed forge identity)
pwsh -File .\tools\aether-gate.ps1 -Mode full

# Constitution check only; not a product gate
pwsh -File .\tools\aether-gate.ps1 -LawOnly
```

Release / technical preview additionally requires `cargo build --release -p aether-cli`,
SHA-256SUMS, forge contract verification, binary inspection/launch, and delivery
report — see [MANIFEST.md](MANIFEST.md).

GitHub Actions (`.github/workflows/ci.yml`) runs the same build, `fmt --check`,
Clippy, and workspace tests on Linux and Windows for this branch, plus
`tools/examples-smoke.py`, the seed self-host fixpoint test
`seed_profile_compiler_rebuilds_itself_and_a_distinct_valid_variant`, and
`tools/aether-gate.ps1 -Mode full` under PowerShell (installed on Linux when
absent). The workflow reads `rust-toolchain.toml` when that file exists and
otherwise installs Rust 1.88.0.

### Overrides

Use canonical `templates/PROJECT-OVERRIDE.md` only with named human approval.
Do not weaken `CONST-*`, `ENG-WARN-001`, `TEST-BEHAVIOR-001`, or `SEC-INPUT-001`
without a documented override.

### Evolution

| Artifact | Method |
|----------|--------|
| Universal law | Follow the canonical evolution workflow; never edit a project copy |
| This pointer | Maintain the project gate pin and local context |
| Product docs | Keep in this repo (`README`, `docs/`, `MANIFEST.md`) |

Product docs stay in this repository. Do not stuff Aether PRDs into the universal pack.

### Specialized Grok subagents (project kit)

Definitions live under [`.grok/`](.grok/) (see [`.grok/README.md`](.grok/README.md)).
See [the canonical loader pointer](.grok/CONSTITUTION-BINDING.md). Specialized
prompts add project context, not alternative governance.

Spawn with `subagent_type` matching the agent `name`. Manage via `/config-agents`.

| Agent | Role |
|-------|------|
| `aether-explorer` | Read-only domain map of core, seed, CLI, docs |
| `aether-core-engineer` | Rust bootstrap compiler / VM / CLI |
| `aether-seed-engineer` | Aether-written seed + self-host proof |
| `aether-spec-writer` | Specs and honest stage/self-host claims |
| `aether-gate-runner` | Run gates; map results to Section 0 Rule IDs |
| `aether-reviewer` | Read-only review vs pack Rule IDs + Aether invariants |

Personas: `agents-constitution`, `aether-honest-claims`, `aether-zero-warning`,
`aether-seed-discipline`.
