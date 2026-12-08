# ADR-140: Platform Hardening, Pin Synchronization, and Non-Skipping Parity Qualification

- **Status:** Accepted
- **Date:** 2026-12-07
- **Baseline:** `main` @ `28baa9e8f17c1c70b18d9303cc6abd5e87987aa7` (`ADR-139`)

## Context

Critical technical and governance review of `ADR-138` and `ADR-139` identified four concrete hardening gaps before cross-repo qualification could be finalized:
1. Aether's reproducible Constitution pin (`tools/constitution-pin.txt` and `.github/workflows/ci.yml`) still pointed at `ad7ad05` (`7.5.3`) while canonical `main` was `f4f322d` (`7.7.0`).
2. `sef_host.py` write-envelope application checked base SHA-256 without a per-target exclusion lock, re-stat race guard, CSPRNG temp filename, or explicit `O_RDONLY` size/symlink bounds.
3. Host-to-guest Phase 3 envelopes (`verify_write_envelope`, `verify_checkpoint`) and CGP save migrations (`migrate_save_v1_to_v2`) used a string sentinel (`---CONTENT---`) or inline key-value payloads rather than scalar `content_len=<N>` framing with closed duplicate/unknown header rejection inside Aether, and `verify_checkpoint` allowed empty expected digests and hashed only `state_payload`.
4. Differential parity suites in `test_sef_aether.py` and `test_cgp_aether.py` skipped when sibling checkouts were absent on ordinary CI runners, and comparative benchmark evidence was missing.

## Decision

1. **Synchronize Constitutional Pin to canonical `v7.7.0` (`f4f322d490de861a8d2f60667a583430c38f129b`):**
   - Update `tools/constitution-pin.txt` (SHA + verifier SHA-256 `27df6e6520cf14bf6bcf708ff9784507d8433ccdaad03a4c72229c0871ad79cc`) and `.github/workflows/ci.yml`.
2. **Harden Governed Write Envelopes (`sef_host.py`):**
   - Reject symlinks across parent/destination components (`_check_no_symlinks_under`, `_bounded_read_bytes`), bound all reads (`<= 65,536` bytes for targets, `<= 98,304` bytes for CLI JSON files), use `O_CREAT | O_EXCL` for new files (`EMPTY_SHA256`), use an exclusive `.wpai.lock` + `tempfile.mkstemp(..., dir=dest.parent)` (`0o600` + `os.fsync`) + pre-`os.replace` `(st_size, st_mtime_ns, st_ino)` re-verification for existing targets, and unlink temp/lock files in `finally`.
3. **Scalar `content_len` Framing & Full-State Checkpoints (`phase3.ae`, `save.ae`, hosts):**
   - Replace `---CONTENT---` with `content_len=<N>\n<body>`, rejecting `\n`, `\r`, `\0`, `=`, `|` in metadata on the host and duplicate/unknown keys or length mismatches inside `.aeth`.
   - Split `create_checkpoint` and `verify_checkpoint` in `platforms/sef/phase3.ae`, binding `"wpai.checkpoint.v1\0<run_id>\0<run_state>\0<step_state>\0<state_body>"` via SHA-256 and refusing missing/empty expected digests on `verify_checkpoint`.
4. **Non-Skipping CI Sibling Parity + Experimental Failure Tests + Comparative Benchmark:**
   - Check out pinned `WPAI-Shared-Execution-Framework` (`4c2bfaca944302b49b5fd943033984a129858b30`) and `Composable-Game-Platform` (`0deefa50d6580719f0e30a61112915335aeca8cb`) in `.github/workflows/ci.yml` with `AETHER_REQUIRE_SIBLING_PARITY=1` (failing instead of skipping if absent), add experimental concurrency/injection/single-field-tamper failure tests, and add `tools/stage0/bench_platforms.py`.

## Verification

- `python -B tools/test-constitution-gate.py` passes against `f4f322d490de861a8d2f60667a583430c38f129b`.
- All hardened module builds match bit-for-bit between `aether_zero.py` and `aether --release`, and `test_sef_aether.py` + `test_cgp_aether.py` pass with `AETHER_REQUIRE_SIBLING_PARITY=1`.
- Non-goals and open tracks (Stage-0 Python reference runtime vs independent production runtime, `tkinter` graphical player maturity, and controlled AI experiments) remain explicitly disclosed in [PLATFORMS-CGP-SEF.md](../Current%20state/PLATFORMS-CGP-SEF.md).
