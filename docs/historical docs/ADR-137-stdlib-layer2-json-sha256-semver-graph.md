# ADR-137: Stdlib Layer 2 (`semver`, `sha256`, `json`, `graph`) and Stage-0 `--text-input` Support

- **Status:** Accepted
- **Date:** 2026-12-07
- **Baseline:** `main` @ `7fe2adfb7936520d465f9c479cd0d7e41a67d105` (`ADR-136`)

## Context

To rebuild and advance SEF (`WPAI-Shared-Execution-Framework`) and CGP (`Composable-Game-Platform`) demonstrably in Aether without delegating domain algorithms back to Python or TypeScript host code, Aether's offline standard library (`stdlib/`) needed pure-Aether cryptographic hashing, strict JSON validation and canonicalization, strict semantic versioning with contract-ref matching, and deterministic topological graph resolution, while `tools/stage0/aether_zero.py` needed zero-Rust execution support for `Text`-input artifacts and automatic `record` output detection on projects declaring `record` / `export record`.

## Decision

1. **Preserve Layer-1 `stdlib/text.ae` and add `stdlib/text_ext.ae` (`world text_ext_lib`):**
   - Keep `stdlib/text.ae` untouched so `stdlib/aether.project.json` preserves its compact Layer-1 normalization footprint.
   - Add `stdlib/text_ext.ae` exporting `compare_text`, `starts_with_at`, `contains_text`, `find_char_from`, `hex_nibble_char`, `encode_u32_hex`, `char_from_code` (UTF-8 encoding up to U+FFFF), and `trim_ascii`.
2. **Add `stdlib/semver.ae` (`world semver_lib`), `stdlib/sha256.ae` (`world sha256_lib`), and `stdlib/graph.ae` (`world graph_lib`):**
   - Each is zero-import and self-contained so it is directly importable from both `stdlib/aether.project.json` and repo-root manifests (`"stdlib/..."`).
   - `semver.ae` exports `export record semver_ver [major: Whole, minor: Whole, patch: Whole, valid: Truth]`, `parse_semver` (strict ASCII `M.m.p`, rejecting leading zeros and prerelease tags), `compare_semver`, `matches_range` (exact, `^`, `~`, `=`, `>`, `>=`, `<`, `<=`, space-separated conjunctions), and `matches_contract_ref` (`id/major` and `id/M.m.p`).
   - `sha256.ae` implements pure AETH v11 FIPS 180-4 SHA-256 (`sha256_bytes`, `sha256_hex`, `sha256_text_hex`) verified against NIST vectors (`""`, `"abc"`, 56-byte boundary, 1000-byte multi-block input).
   - `graph.ae` implements deterministic Kahn topological sort (`topo_sort`, lexicographically tie-broken independent of declaration order), cycle rejection (`ERR:CYCLE:<node>`), and `graph_max_depth`.
3. **Add bounded strict JSON Layer (`stdlib/json_scan.ae`, `stdlib/json_canon.ae`, `stdlib/json.ae`) + `stdlib-layer2.project.json`:**
   - Modularized under GSM-001's 16,384-scalar per-unit bound (`SEED_MODULES_MAX_UNIT_SCALARS`), using repo-root `"stdlib/..."` import paths so `stdlib-layer2.project.json` and root platform manifests share one canonical copy.
   - Enforces max payload 98,304 bytes, rejects UTF-8 BOM, trailing garbage, trailing commas, comments, unescaped control chars, invalid `\uXXXX` / bare surrogates, non-finite tokens (`NaN`/`Infinity`), leading-zero numbers, nesting depth above caller `max_depth`, and duplicate object keys at every nesting depth (after escape decoding).
   - Exports `validate_json`, `canonicalize_json`, `json_unquote`, `json_type`, `json_get_field`, `json_object_keys`, `json_array_len`, and `json_array_get`.
4. **Upgrade `tools/stage0/aether_zero.py`:**
   - Auto-enable `record_values_output` when any unit in `aether.project/v1` declares `record` or `export record`.
   - Use transitive local `import unit` closure in `entry_override` test builds while retaining full-manifest catalogs on `project build` for exact parity with `aether project build`, and provision sufficient compiler byte-work (`COMPILER_WORK_BUDGET`) for full Layer-2 multi-module compilation.
   - Add `--text-input <val|@path>` support to `aether_zero.py run`.

## Verification

- All 4 Layer-1 `stdlib/aether.project.json` test units, the unified `stdlib/import_crypto_graph_test.ae` suite in `stdlib-crypto-graph.project.json`, and `stdlib/import_json_test.ae` in `stdlib-layer2.project.json` pass under both `aether project test` and zero-Rust `tools/stage0/aether_zero.py project test`.
- `aether project build` and `aether_zero.py project build` emit byte-identical `.aeth` artifacts for both `stdlib-crypto-graph.project.json` and `stdlib-layer2.project.json`.
