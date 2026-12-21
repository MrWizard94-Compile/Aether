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

## Native exchange on x86-64

The optional [exchange application](../../exchange.project.json) uses
[Aether sources](../../platforms/exchange/main.ae), the [field
validators](../../platforms/exchange/fields.ae), the Aether JSON and
graph libraries and the SEF policy and planning modules in this tree.
It runs as a separate executable. The language compiler, driver and
application build have no dependency on a CMSP or SEF checkout. Only
the differential tests use external readers.

Send one document on stdin. Use the same profile.json and plan.json
examples above. On Windows run the following in Command Prompt with
fresh destination paths. On Linux substitute ./exchange for exchange.exe.

```bat
exchange.exe < profile.json > returned.json
exchange.exe < plan.json > ordered.json
exchange.exe < edit.json > updated.json
exchange.exe < digest.json > digest.txt
```

The native application selects its operation from the document shape.
It writes only the resulting document or digest followed by LF. For a
profile edit use this edit.json with the entire input profile embedded.

```json
{
  "profile": {
    "profileId": "org.cgp.example",
    "name": "Example",
    "modules": [{"moduleId": "org.cgp.example-core", "version": "1.0.0"}]
  },
  "moduleId": "org.cgp.example-core",
  "from": "1.0.0",
  "to": "1.1.0"
}
```

The output keeps the module order and changes one version. A stale
version, absent module or unchanged replacement is refused. For a
profile identity digest send this digest.json.

```json
{
  "digest": {
    "profileId": "org.cgp.example",
    "name": "Example",
    "modules": [{"moduleId": "org.cgp.example-core", "version": "1.0.0"}]
  }
}
```

Expect sha256:ca156c002723179678bc0b3fe7190eb2244ddc06fef8d8fa58d5923681254c05.
The native profile path uses the primitive subset and hashes the same
canonical identity as CMSP. It omits display metadata from the digest.
No installation or package resolution occurs.

The native plan path validates the closed fields, checks read-only
policy, compiles the dependency graph and returns the steps in order.
It does not probe the target or execute steps. All other fields stay
in the document. Continue to require SEF registry admission before any
execution. The native protocol has no sidecar receipt. Its supported
limits are the ones above, subject to the host work and scratch ceilings.
Rejected input returns 65 with a diagnostic. Invalid UTF-8 or a checked
fault can return 70. I/O errors return 74. Use output only on success.

### Build and check

Use a trusted x86-64 kit with compile_modules and emit_filter. Frame
the eleven production units of exchange.project.json using the existing
seed modules format. During migration this command produces the source
catalog in the repository root using Python.

```sh
python -B -c "import sys,pathlib; sys.path.insert(0,'tools/stage0'); from aether_zero import build_project_catalog as frame; p=pathlib.Path; open('exchange.aem','xb').write(frame(p('exchange.project.json'))[1])"
```

The catalog contains the source text. Rebuilding a frozen catalog
requires only the two Aether executables and OS redirection. On Windows
use Command Prompt. On Linux use the corresponding ./compile_modules
and ./emit_filter binaries.

```bat
compile_modules.exe < exchange.aem > exchange.aeth
emit_filter.exe < exchange.aeth > exchange.exe
```

Check complete output bytes against independently trusted references
before use. The local Windows and WSL2 builds produced identical 45,750
byte AETH with SHA-256
9b08c35330f5abaaec3435e776e51dad0f0174b3c9476fb43db14fee6f3a70df.
Native executable bytes differ by target. Compare the profiles and
digests with CMSP validateProfile and computeProjectProfileDigest.
Reparse the returned plan using SEF parse_declarative_plan_definition.
The native test includes stale, duplicate, unsupported, malformed and
cyclic requests, and verifies successful recovery. Keep prior trusted
tools until verification passes. To roll back the application remove
the new project from the inventory and restore the previous kit.

## Rebuild exchange after source edits

From the checkout root with the three trusted native tools in that directory, use a fresh working copy. Stop at each failure. Redirection can
overwrite files. Verify compiler inputs and generated executables before
running them. The catalog builder accepts the eleven UTF-8 source files
in project order with LF endings, final LF and at most 16,384 Unicode
scalars per unit. Reserve a line beginning with `world ` for each unit
declaration. The builder checks the sequence and counts scalars. The
compiler checks the program. Neither check authenticates source changes.

Use Command Prompt on Windows.

```bat
compile.exe < platforms\exchange\catalog.ae > catalog.aeth
emit_filter.exe < catalog.aeth > prep.exe
copy /b platforms\exchange\main.ae+stdlib\text_ext.ae+stdlib\json_scan.ae+stdlib\json_canon.ae+stdlib\json.ae+stdlib\sha256.ae+stdlib\graph.ae+platforms\sef\contracts.ae+platforms\sef\policy.ae+platforms\sef\planner.ae+platforms\exchange\fields.ae units.txt
prep.exe < units.txt > fresh.aem
compile_modules.exe < fresh.aem > fresh.aeth
emit_filter.exe < fresh.aeth > fresh.exe
```

Use a Linux shell on x86-64.

```sh
./compile < platforms/exchange/catalog.ae > catalog.aeth
./emit_filter < catalog.aeth > prep
cat platforms/exchange/main.ae stdlib/text_ext.ae stdlib/json_scan.ae stdlib/json_canon.ae stdlib/json.ae stdlib/sha256.ae stdlib/graph.ae platforms/sef/contracts.ae platforms/sef/policy.ae platforms/sef/planner.ae platforms/exchange/fields.ae > units.txt
./prep < units.txt > fresh.aem
./compile_modules < fresh.aem > fresh.aeth
./emit_filter < fresh.aeth > fresh
```

Before changing any source, reproduce the original build and compare
the complete catalog, bytecode and native image. After editing a unit,
repeat from the concatenation step and check the intended behavior.
Keep the previous verified application for recovery. Changes to project
membership also require updating the fixed path and world mapping in
the catalog builder. It has no filesystem access or manifest discovery.

## Native peer regression checks

The CI native compiler step sets AETHER_REQUIRE_NATIVE_PEERS=1 and
points AETHER_CMSP_CHECKOUT and AETHER_SEF_CHECKOUT at the two pinned
checkouts. With those variables set, test_c99_vm.py requires both
independent readers. It returns original and edited profiles for drill,
lantern, moor and scene to CMSP, compares digests, and checks the
four-step diamond before and after ordering with SEF. Missing peers
fail this mode. Leave these variables unset for standalone builds.
The application itself receives only document bytes on standard input.
