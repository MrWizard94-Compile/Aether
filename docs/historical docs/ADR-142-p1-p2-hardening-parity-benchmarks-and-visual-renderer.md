# ADR-142: P1/P2 Hardening, Real-Artifact Package Exports, Equivalent Benchmarks, and Visual Tilemap Renderer

- **Status:** Accepted
- **Date:** 2026-12-08

## Context

Remaining P1/P2 review findings identified:
1. `tools/constitution-pin.txt` and `.github/workflows/ci.yml` pointed to `b396e4d4` (`v7.8.0`) while canonical `Agents-Constitution` reached `046e57b33fc6d7e8a77df9f1e4da27a596481b1f` (`v7.9.0`, requiring lossless length-prefixed content-digest hashing under `REL-DETERM-001`).
2. `tools/stage0/sef_host.py::verify_write_envelope` relied on `.wpai.lock` + stat checks without OS-level target file descriptor locking (`msvcrt.locking` / `fcntl.flock` + `O_NOFOLLOW`), allowing non-cooperating writers to bypass `.wpai.lock`.
3. `cgp_player.py` and `vision_demo.py` used illustrative string stubs (`"AETH"`) in package-tree sealing rather than genuine compiled `.aeth` bytecode and schema-validated `cgp-package.json` descriptors.
4. `bench_platforms.py` compared asymmetric workloads without failing closed when baselines were absent in CI, and `cgp_player.py` rendered a plain 7x7 grid rather than per-game tilemaps and deterministic SVG frames.

## Decision

1. **Pin Sync:** Update `tools/constitution-pin.txt` and `.github/workflows/ci.yml` to `046e57b33fc6d7e8a77df9f1e4da27a596481b1f` (`v7.9.0`).
2. **OS-Level Write Locking:** Add `_open_and_lock_existing` (`msvcrt.locking` on Windows, `fcntl.flock` + `O_NOFOLLOW` on POSIX) plus `os.fstat`/`os.lstat` swap checks to `sef_host.py::verify_write_envelope`, tested against pre-held OS locks and mid-flight un-locked overwrite races in `test_sef_aether.py`.
3. **Real Compiled Artifact Packaging:** Upgrade `cgp_player.py` and `vision_demo.py` to seal genuine compiled `.aeth` bytecode + validated `cgp-package.json` descriptors.
4. **Expanded Live Parity & Strictly Equivalent Benchmarks (`v2`):** Expand SEF (`policy`, `4-step diamond DAG`, `parse_bounded_json`, `RUN_STATES`) and CGP (`validatePackageDescriptor`, `validatePackageTreeFiles` negative path matrix) differential tests, and upgrade `bench_platforms.py` (`aether.platform-benchmark/v2`) with `--require-baselines` enforced in CI.
5. **Tilemap SVG & Tkinter Renderer:** Add `render_game_svg` (`--render-svg`) and upgraded `tkinter` canvas rendering across all four games (`drill`, `lantern`, `moor`, `relay`).
