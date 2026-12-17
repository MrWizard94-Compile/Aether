# Aether Platform Rebuilds: SEF and CMSP

**Status:** Active hardened Stage-0 zero-Rust platform capabilities (`ADR-137`, `ADR-138`, `ADR-139`, `ADR-140`, `ADR-141`, `ADR-142`).

## Overview

Aether rebuilds and advances core control planes of `WPAI-Shared-Execution-Framework` (`SEF`) and `Composable-Modularized-Software-Platform` (`CMSP`) as modular GSM-001 `.ae` programs executed in verified `.aeth` bytecode without requiring Rust, Node.js, or Electron.

## Manifests and Responsibilities

| Platform | Manifests | Pure-Aether Domain Modules | Thin Zero-Rust Hosts |
|---|---|---|---|
| Stdlib Layer 2 | `stdlib-crypto-graph.project.json`, `stdlib-layer2.project.json` | `text_ext.ae`, `semver.ae`, `sha256.ae`, `graph.ae`, `json_scan.ae`, `json_canon.ae`, `json.ae` | `tools/stage0/aether_zero.py` |
| SEF (`wpai-exec`) | `sef-core.project.json`, `sef-engine.project.json` | `platforms/sef/{contracts,policy,phase3,planner,scheduler,workflows}.ae` | `tools/stage0/sef_host.py` |
| CMSP (`cgp`) | `cgp-foundations.project.json`, `cgp-packages.project.json`, `cgp-runtime.project.json` | `platforms/cgp/{foundations,manifest,save,package_paths,packages,sim_scene,games}.ae` | `tools/stage0/cgp_host.py`, `tools/stage0/cgp_player.py` |
| Unified Vision | Combined SEF + `selfhost/authoring/` + CMSP | Phase 3 write envelope -> verified Aether edit -> zero-Rust forge -> sealed CMSP export + play | `tools/stage0/vision_demo.py` |

## Hardened Security & Verification Boundaries (`ADR-140`)

1. **Scalar `content_len` Host-to-Guest Framing:** Phase 3 write envelopes, checkpoints, and `save.v1 -> save.v2` migrations use `content_len=<N>\n<body>`, reject `\n`, `\r`, `\0`, `=`, `|` in metadata on the host, and reject duplicate/unknown header keys and length mismatches inside `.aeth`.
2. **Full-State Checkpoint Binding:** `wpai.checkpoint.v1` separates `create_checkpoint` from `verify_checkpoint`, hashes NUL-separated `"wpai.checkpoint.v1\0<run_id>\0<run_state>\0<step_state>\0<state_payload>"` via SHA-256 inside `.aeth`, and requires an explicit 64-hex `checkpoint_sha256` to resume.
3. **Governed Write Hardening (`sef_host.py`):** Rejects symlinks across parent/target components (`O_NOFOLLOW` where supported), bounds file reads (`65,536` / `98,304` bytes), uses `O_CREAT | O_EXCL` for new files, and combines exclusive `.wpai.lock` + OS-level target FD locking (`msvcrt.locking` / `fcntl.flock`) + `tempfile.mkstemp` (`0o600` + `os.fsync`) + pre-`os.replace` `(size, mtime_ns, ino)` re-checks for existing files.
4. **Non-Skipping CI Sibling Parity:** CI checks out pinned `SEF` (`4c2bfaca`) and `CMSP` (`0deefa50`) with `AETHER_REQUIRE_SIBLING_PARITY=1` and `bench_platforms.py --smoke --require-baselines` so live differential tests and equivalent baseline benchmarks run fail-closed in every CI build.
5. **Lossless Binary `CGP-PACKAGE-TREE\0v1` Integrity (`ADR-141`):** `cgp_host.py` and `platforms/cgp/{package_paths,packages}.ae` enforce `cgp.package-path/1` portability/collision rules, strict `validate_descriptor` key framing, and canonical binary `CGP-PACKAGE-TREE\0v1` SHA-256 digests over lossless raw bytes matching `Composable-Modularized-Software-Platform/src/packages/package-format.ts` bit-for-bit (`cgp_player.py` and `vision_demo.py` package real compiled `.aeth` bytecode).

## Honest Qualification & Remaining Boundaries

- **Verified Stage-0 Scope vs Independent Production Runtime:** `aether_zero.py`, `sef_host.py`, and `cgp_host.py` run cleanly with zero Rust/Node/Electron on bounded Stage-0 profiles; full production runtime performance and native lowering remain Rust/F-NATIVE tracks (`RUST-INDEPENDENCE.md`).
- **Behavioral Scope Parity:** Differential CI qualifies `RUN_STATES`/`STEP_STATES`/escape keys, `execution_policy`, diamond `declarative_plan` DAGs, `parse_bounded_json`, `CGP-PROJECT-PROFILE\0v1`, `slot_kinds`, `validatePackageDescriptor`, `CGP-PACKAGE-TREE\0v1`, `cgp.package-path/1`, and deterministic game simulations (`drill`, `lantern`, `moor`, `relay`); OS-specific host transports (SEF Win32 Job Objects / CMSP Electron PE packaging / browser WASM workers) remain host-platform modules.
- **Visual Renderer & Comparative Benchmarks:** `cgp_player.py` provides verified `--headless` receipts, deterministic `--render-svg` tilemap/harbor scene frames across all four games, and a `tkinter` interactive window; `tools/stage0/bench_platforms.py --require-baselines` captures strictly equivalent workload timings (`aether.platform-benchmark/v2`).

## Verification Entry Points

- `python -B tools/stage0/test_sef_aether.py -v`
- `python -B tools/stage0/test_cgp_aether.py -v`
- `python -B tools/stage0/vision_demo.py --check`
- `python -B tools/stage0/bench_platforms.py --smoke --require-baselines`

## CMSP checkout compatibility

Use AETHER_CMSP_CHECKOUT for an explicit local baseline. AETHER_CGP_CHECKOUT is accepted for existing callers. Conflicting paths fail before comparison. With neither set, look for Composable-Modularized-Software-Platform beside Aether, then the historical checkout. CI retains the same reference revision. The cgp project paths, guest names and binary digest prefixes remain wire-compatible with that revision. Reverting the checkout change requires the previous sibling name.
