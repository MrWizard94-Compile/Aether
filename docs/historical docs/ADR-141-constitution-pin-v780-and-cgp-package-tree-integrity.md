# ADR-141: Reconcile Constitution Pin (`v7.8.0`) and Fix CGP Package-Tree Integrity

- **Status:** Accepted
- **Date:** 2026-12-08

## Context

1. After `Agents-Constitution` evolved to `v7.8.0` (`b396e4d4702ab093f32100a139036c63d95b4b78`, adding `TEST-PARITY-001`), Aether's reproducibility pin in `tools/constitution-pin.txt` and `.github/workflows/ci.yml` remained at `f4f322d490de861a8d2f60667a583430c38f129b` (`v7.7.0`).
2. `tools/stage0/cgp_host.py::hash_and_verify_package_tree` stripped `\r` and `\n` before hashing and sent pipe-delimited text into `platforms/cgp/packages.ae`, while `verify_and_hash_tree` computed a text digest over `"cgp.package-tree/1\n..."` rather than CGP's canonical binary `CGP-PACKAGE-TREE\0v1` specification (`package-format.ts`), omitting raw binary byte hashing, Windows reserved device checks, `node_modules`/`package.json`/`module.ts` bans, case/parent-dir collision checks, and closed descriptor key validation.

## Decision

1. **Constitution Pin Reconciliation:** Update `tools/constitution-pin.txt` and `.github/workflows/ci.yml` to pinned commit `b396e4d4702ab093f32100a139036c63d95b4b78` (`v7.8.0`).
2. **Canonical `CGP-PACKAGE-TREE\0v1` & `cgp.package-path/1` in Pure Aether:**
   - Extract `platforms/cgp/package_paths.ae` implementing full `cgp.package-path/1` validation (`[A-Za-z0-9._-]`, trailing `.` rejection, Windows reserved device names, `node_modules`/`package.json`/`module.ts` rejection, ASCII lowercasing, and lossless hex/byte helpers) under `cgp-packages.project.json`.
   - Harden `validate_descriptor` in `platforms/cgp/packages.ae` against malformed, duplicate, or unknown keys and enforce `export=implementation` on `javascript-esm`.
   - Rewrite `verify_and_hash_tree` to parse explicit `path=...\nbytes_len=<N>\nhex=<2N>` records, enforce sorted order and case-folded path/component/parent-directory collisions, decode exact raw bytes, and hash canonical binary `"CGP-PACKAGE-TREE\0v1" || u64_be(count) || (u64_be(path_len) || path_bytes || u64_be(file_len) || sha256(file_bytes))*`.
   - Update `cgp_host.py::hash_and_verify_package_tree` to hash UTF-8 text and raw binary bytes losslessly without stripping `\r`/`\n`, and extend `test_cgp_aether.py` to assert bit-for-bit parity against `Composable-Game-Platform` `src/packages/package-format.ts::computePackageTreeDigest`.

## Verification

- `aether_zero.py project test cgp-packages.project.json` and bit-for-bit `aether.exe` == `aether_zero.py` parity on `cgp-packages.project.json`.
- `python -B -W error tools/stage0/test_cgp_aether.py -v` with `AETHER_REQUIRE_SIBLING_PARITY=1`.
- `python -B tools/test-constitution-gate.py` and `aether-gate.ps1 -Mode quick` against `b396e4d4702ab093f32100a139036c63d95b4b78`.
