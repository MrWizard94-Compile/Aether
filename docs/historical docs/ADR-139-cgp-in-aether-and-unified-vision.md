# ADR-139: CGP-in-Aether, Advancements, and Unified Vision Pipeline

- **Status:** Accepted
- **Date:** 2026-12-07
- **Baseline:** `main` @ `74397d0ed3f0c0eeeca56d763d397278091cba28` (`ADR-138`)

## Context

`Composable-Game-Platform` (`CGP`) provides deterministic module composition, package trees (`cgp.package-tree/1`), project profile hashing (`CGP-PROJECT-PROFILE\0v1`), save serialization, bounded 2D scene/AABB simulation, and four reference games (`lantern`, `drill`, `moor`, `relay`), while tracking open goals across Node/JS independence (`G003-node-js`), cross-platform guest resource activation (`G003-resource`), self-contained AI authoring (`G008-author`), and zero-Electron player packaging (`G007-player`).

## Decision

1. **Rebuild and advance CGP modularly in three GSM-001 Aether projects:**
   - `cgp-foundations.project.json`: `platforms/cgp/foundations.ae` (strictly domain-neutral: 6 slot kinds `singleton`/`registry`/`pipeline`/`subscriber`/`service`/`policy`, contract refs via `stdlib/semver.ae`, composition fingerprint formatting), `platforms/cgp/manifest.ae` (dotted lowercase module IDs and bit-exact `CGP-PROJECT-PROFILE\0v1` SHA-256 via `stdlib/sha256.ae`), and `platforms/cgp/save.ae` (major-version compatibility gating + `save.v1 -> save.v2` schema migration with SHA-256 integrity checksums).
   - `cgp-packages.project.json`: `platforms/cgp/packages.ae` (`cgp.package-path/1` containment checks, `cgp.package-tree/1` canonical sorted tree hashing, descriptor checks including `aether-v11` runtime profiles, DAG resolution via `stdlib/graph.ae`, and `SEALED:sha256:` export receipts).
   - `cgp-runtime.project.json`: `platforms/cgp/sim_scene.ae` (`cgp.scene/1` validation + swept-AABB continuous sub-stepped collision preventing wall tunneling) and `platforms/cgp/games.ae` (pure-Aether implementations of `drill`, `lantern`, `moor`, and `relay`).
2. **Ship zero-Rust, zero-Node, zero-Electron runtime & unified showcase tools:**
   - `tools/stage0/cgp_host.py`: compiles and caches `.aeth` artifacts cleanly via Stage-0 `forge` and adds cross-platform verified AETH guest resource activation.
   - `tools/stage0/cgp_player.py`: interactive `tkinter` Canvas player with `--headless` deterministic execution and sealed-export checks.
   - `tools/stage0/vision_demo.py`: unifies SEF (Phase 3 write envelope + Class C Aether guest), `selfhost/authoring/` digest-pinned editing + zero-Rust compilation, and CGP composition/migration/swept-AABB/headless play in one runnable pipeline (`--check`).
   - `tools/stage0/test_cgp_aether.py`: unit, domain-neutrality, advancement, `--headless`, vision demo, and live differential parity tests when sibling `Composable-Game-Platform` is present.

## Verification

- `cgp-foundations.project.json`, `cgp-packages.project.json`, and `cgp-runtime.project.json` pass both `aether_zero.py project test` and `aether project test` with bit-for-bit identical `.aeth` builds.
- `python -B tools/stage0/test_cgp_aether.py` and `python -B tools/stage0/vision_demo.py --check` pass all assertions and live differential parity checks.
