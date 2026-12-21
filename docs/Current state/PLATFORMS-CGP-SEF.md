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

## Exchange a document with CMSP or SEF

Use the optional Stage-0 adapter from an Aether checkout. The adapter
runs the bundled Aether modules using Python. Neither sibling checkout,
Node, Cargo nor a live service is required. The first invocation can
take several minutes while Aether builds the local module cache.
The standalone native driver does not yet expose these two requests.

Use UTF-8 JSON without a BOM, at most 16,384 bytes and depth 14.
Run from Command Prompt or a POSIX shell. Use fresh output paths because
the shell can truncate a file before the program starts. Check for exit
zero before consuming stdout. The returned JSON document goes to stdout.
A separate aether.exchange/v1 receipt on stderr identifies the kind
and SHA-256 of the exact input and output bytes, including the output
line break. These hashes support comparison and do not authenticate a
sender. Malformed or unsupported input exits 65 with no stdout.

### CMSP profile in both directions

Save the following as profile.json or use a CMSP profile with exact
three-part numeric versions. Use 1 to 64 distinct module IDs. Module
order is significant. Each numeric component is at most nine digits.
The adapter accepts the profile ID, display name, optional description
and exact module pins. It rejects unknown fields.

```json
{
  "profileId": "org.cgp.example",
  "name": "Example",
  "modules": [{"moduleId": "org.cgp.example-core", "version": "1.0.0"}]
}
```

```sh
python -B tools/stage0/vision_demo.py --exchange cmsp < profile.json > checked.json 2> profile-receipt.json
python -B tools/stage0/vision_demo.py --exchange cmsp --pin org.cgp.example-core 1.0.0 1.1.0 < checked.json > updated.json 2> update-receipt.json
```

Use CMSP validateProfile on the returned document and compare
computeProjectProfileDigest with profile_digest. An explicit pin change
requires a matching module and old version. The receipt includes
original_profile_digest. The command never installs modules, changes a
lock or claims the new version is available.

### SEF plan in both directions

Save this supported read-only plan as plan.json. Supply one target,
only evidence.project, closed empty input and output schemas and
1 to 32 distinct repo.health steps at 1.0.0 with empty inputs and
explicit dependency lists. Output must name a declared step.

```json
{
  "schema": "wpai.declarative_plan.v1",
  "plan_id": "example.audit",
  "version": "1.0.0",
  "description": "Plan interchange example",
  "input_schema": {"type": "object", "properties": {}, "additionalProperties": false},
  "output_schema": {"type": "object", "properties": {}, "additionalProperties": false},
  "allowed_targets": ["trackforge"],
  "requested_capabilities": ["evidence.project"],
  "steps": [
    {"step_id": "second", "operation_id": "repo.health", "operation_version": "1.0.0", "inputs": {}, "depends_on": ["first"]},
    {"step_id": "first", "operation_id": "repo.health", "operation_version": "1.0.0", "inputs": {}, "depends_on": []}
  ],
  "output_step_id": "second"
}
```

```sh
python -B tools/stage0/vision_demo.py --exchange sef < plan.json > ordered.json 2> plan-receipt.json
```

Pass the ordered bytes to SEF parse_declarative_plan_definition.
The returned order and the receipt's topological_order must both be
first then second. Admission against an operation registry and live
execution remain SEF decisions. The adapter does neither. It never
accesses a named target or starts a provider.

The two live parity tests return the generated documents to the original
readers. They check the changed and unchanged CMSP profile digests and
the dependency order and output step of the SEF diamond plan. Set
AETHER_REQUIRE_SIBLING_PARITY=1 and both AETHER_CMSP_CHECKOUT and
AETHER_SEF_CHECKOUT for those tests. Ordinary exchange needs none of
these settings. To roll back, retain the original documents and revert
the exchange adapter, its tests and this section together.
