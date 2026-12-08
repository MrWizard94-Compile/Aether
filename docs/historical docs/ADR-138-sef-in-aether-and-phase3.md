# ADR-138: SEF-in-Aether (`wpai-exec`) and Phase 3 Governed Execution

- **Status:** Accepted
- **Date:** 2026-12-07
- **Baseline:** `main` @ `a9fab0b59b0501d15e9120b0a8f281c2ed73bde2` (`ADR-137`)

## Context

`WPAI-Shared-Execution-Framework` (`SEF`, `work/wpai-exec/`) defines bounded declarative plans, fail-closed capability policies, controlled run/step state machines, W1 (`repo_health_v1`) and W2 (`release_integrity_v1`) workflows, and 3-era MCP stdio adapters, while deferring write-capable envelopes, resumable checkpoints, and Class C execution to Phase 3. To make Aether its own demonstration platform and progress SEF directly inside Aether, all domain logic must execute inside verified `.aeth` bytecode without leaving logic in Python or depending on Rust.

## Decision

1. **Modularize SEF into two GSM-001 Aether projects (`<= 55 KB` total source per manifest):**
   - `sef-core.project.json`: `platforms/sef/contracts.ae` (12 run states, 9 step states, all 25 forbidden escape keys, strict SemVer & descriptor validation, SHA-256 canonical digest via `stdlib/sha256.ae`), `platforms/sef/policy.ae` (prohibited mutation prefixes, Stage-2 read-only & Phase-3 capability rules, path-escape confinement), and `platforms/sef/phase3.ae` (`wpai.write_envelope.v1`, `wpai.checkpoint.v1`, and `Class C Verified Aether Guest` envelope verification).
   - `sef-engine.project.json`: `platforms/sef/planner.ae` (`wpai.declarative_plan.v1` DAG validation and topological ordering via `stdlib/graph.ae`), `platforms/sef/scheduler.ae` (run transition validation, `succeeded`/`settled` dependency gating, non-masking `INCOMPLETE` cleanup aggregation), and `platforms/sef/workflows.ae` (isolating workflow-specific catalog metadata and W1/W2 projections so `contracts.ae`, `policy.ae`, `planner.ae`, and `scheduler.ae` remain strictly domain-neutral).
2. **Add thin zero-Rust host & 3-era MCP adapter (`tools/stage0/sef_host.py`):**
   - Compiles and caches `stdlib-layer2.aeth`, `sef-core.aeth`, and `sef-engine.aeth` via Stage-0 `forge` cleanly in temp cache keyed by SHA-256.
   - Exposes CLI (`check`, `plan`, `run`, `mcp`) and MCP stdio across protocol revisions `2026-07-28`, `2025-11-25`, and `2025-06-18`.
   - Enforces Phase 3 atomic write envelopes (base SHA-256 precondition check + path confinement + atomic rename) and runs `class_c_verified_aether_guest` artifacts inside fuel- and work-capped pure Stage-0 VM execution with zero host ports.
3. **Add `tools/stage0/test_sef_aether.py`:**
   - Covers domain neutrality, all 25 forbidden escape keys, Stage-2 refusals, DAG cycles, Phase 3 write envelopes/checkpoints/Class C guest sandboxing, 3-era MCP stdio handshake & tool calls, and live differential parity when sibling `WPAI-Shared-Execution-Framework/work/wpai-exec` is present.

## Verification

- `sef-core.project.json` (`platforms/sef/core_test.ae`) and `sef-engine.project.json` (`platforms/sef/engine_test.ae`) pass both `aether_zero.py project test` and `aether project test` with bit-for-bit identical `.aeth` builds.
- `python -B tools/stage0/test_sef_aether.py` passes all unit, MCP, Phase 3, domain-neutrality, and live differential parity checks.
