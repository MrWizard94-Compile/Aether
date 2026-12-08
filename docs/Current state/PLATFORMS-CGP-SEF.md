# Aether Platform Rebuilds: SEF and CGP

**Status:** Active Stage-0 zero-Rust platform capabilities (`ADR-137`, `ADR-138`, `ADR-139`).

## Overview

Aether rebuilds and advances both sibling platforms (`WPAI-Shared-Execution-Framework` and `Composable-Game-Platform`) as modular GSM-001 `.ae` programs executed in verified `.aeth` bytecode without requiring Rust, Node.js, or Electron.

## Manifests and Responsibilities

| Platform | Manifests | Pure-Aether Domain Modules | Thin Zero-Rust Hosts |
|---|---|---|---|
| Stdlib Layer 2 | `stdlib-crypto-graph.project.json`, `stdlib-layer2.project.json` | `text_ext.ae`, `semver.ae`, `sha256.ae`, `graph.ae`, `json_scan.ae`, `json_canon.ae`, `json.ae` | `tools/stage0/aether_zero.py` |
| SEF (`wpai-exec`) | `sef-core.project.json`, `sef-engine.project.json` | `platforms/sef/{contracts,policy,phase3,planner,scheduler,workflows}.ae` | `tools/stage0/sef_host.py` |
| CGP (`cgp`) | `cgp-foundations.project.json`, `cgp-packages.project.json`, `cgp-runtime.project.json` | `platforms/cgp/{foundations,manifest,save,packages,sim_scene,games}.ae` | `tools/stage0/cgp_host.py`, `tools/stage0/cgp_player.py` |
| Unified Vision | Combined SEF + `selfhost/authoring/` + CGP | End-to-end Phase 3 write envelope -> verified Aether edit -> zero-Rust forge -> sealed CGP export + play | `tools/stage0/vision_demo.py` |

## Advancements Beyond Baseline

1. **SEF Phase 3:** `wpai.write_envelope.v1` (base SHA-256 precondition, containment, atomic rename), `wpai.checkpoint.v1` (resumable integrity verification), and `Class C Verified Aether Guest` (fuel/work-capped pure AETH VM with zero host ports).
2. **CGP Advancements:** swept-AABB continuous collision (`step_swept_aabb`) eliminating high-velocity tunneling, `save.v1 -> save.v2` schema migration with SHA-256 checksums, zero-Node/zero-Electron `cgp_player.py` (`tkinter` + `--headless`), and cross-platform verified AETH guest resource activation.

## Verification Entry Points

- `python -B tools/stage0/test_sef_aether.py`
- `python -B tools/stage0/test_cgp_aether.py`
- `python -B tools/stage0/vision_demo.py --check`
