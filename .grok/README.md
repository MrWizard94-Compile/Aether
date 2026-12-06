# XLang / Aether — Grok agent kit

Specialized subagents and personas for this repository. Discovered from
`.grok/agents/` and `.grok/personas/` (see Grok user guide `16-subagents.md`).

## Governance

Start with [the Constitution loader pointer](CONSTITUTION-BINDING.md)
and [project instructions](../AGENTS.md). `agents_md: true` injects
the local project context but does not load or verify canonical law.

---

## Agents (spawn with `subagent_type`)

| Agent | Mode | Use when |
|-------|------|----------|
| `aether-explorer` | read-only | Map compiler, seed, CLI, docs, or opcodes |
| `aether-core-engineer` | full | Change Rust bootstrap (`crates/xlang-core`, CLI) |
| `aether-seed-engineer` | full | Edit `seed/aether_seed.ae`, self-host proof, AETH emit |
| `aether-spec-writer` | full | Specs, MANIFEST, honest Stage/self-host claims |
| `aether-gate-runner` | execute | Run fmt/clippy/tests/seed forge; Section 0 mapping |
| `aether-reviewer` | read-only | Review diffs vs Rule IDs + Aether invariants |

Manage in TUI: `/config-agents` or `/agents`.

## Personas (behavioral overlays)

| Persona | Focus |
|---------|--------|
| `agents-constitution` | Universal pack always-load + Section 0 (use liberally) |
| `aether-honest-claims` | No overclaim self-host / transpile |
| `aether-zero-warning` | `ENG-WARN-001` / Done discipline |
| `aether-seed-discipline` | Seed Profile shape + proof workflow |

## Roles

| Role | Default capability |
|------|--------------------|
| `aether-implementer` | `all` (still gate-bound) |
| `aether-verifier` | `execute` (honest gate reports) |

## Product constraints (Level 4)

1. Project entry: `AGENTS.md`
2. Product contract: `MANIFEST.md`, `docs/`
3. No DigiChar remote/path mixing — canonical path `C:\WPAI\Software\XLang`
4. Seed self-host claims only with multi-generation proof
