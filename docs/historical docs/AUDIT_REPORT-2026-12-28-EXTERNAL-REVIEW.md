# Aether external review, 2026-12-28

> **Dated review snapshot.** This is a read-only review of commit
> `4090171abb8c83edc18f2abf120f9600659fcd6b` (2026-12-21, "Keep the original
> seed bytes intact across catalog mutation checks"). It changes no code, gate,
> pin, or living document. The living contract remains
> [MANIFEST.md](../../MANIFEST.md) and
> [Current state](../Current%20state/README.md).

Scope: the Aether repository only. It is the first of four read-only reviews the
project owner requested, in the order Aether, SEF, CMSP, OPB. Each review is
published as one write-up in its own repository, and nothing else was changed.

## Verdict

The repository is in good order. Every check that could be run here passed, apart
from two clippy lints that appear only on a newer toolchain than the pin (F6) and
three sandbox-induced test errors (see limits). The contract claims I checked are
each backed by a named passing test. The findings below are
hardening and documentation-sync items, not correctness failures. The most
useful one to fix first is F1, the unbounded response-body read in registry
fetch.

## Method and governing law

- WPAI Constitution frozen at `6c4995cc6e5c786c3df5f0835832c4bac46f7868`
  (accepted `main`, skill and pack 7.19.0), verified byte-exact with the
  canonical `check-frozen-load.py`. This is the same commit as
  `tools/constitution-pin.txt` and the CI `ref:` in this repository, so the
  project pin is current.
- Reviewed from a clean clone. All builds and test runs happened in a scratch
  copy outside the clone, so no build output touched the repository.
- Compared the code, CI, docs and tests against `AGENTS.md`, `MANIFEST.md`,
  `README.md` and the stack pins.

## Verification results

| Check | Result |
|---|---|
| `python tools/check-constitution.py` against the verified frozen checkout | PASS |
| `cargo build --workspace --locked` | PASS |
| `cargo fmt --all -- --check` | PASS |
| `cargo test --workspace --no-fail-fast --locked` | PASS: 323 tests in 12 binaries, 0 failed, 0 ignored |
| Seed self-host fixpoint (`seed_self_host`, 52 tests) | PASS |
| `tools/examples-smoke.py` | PASS: 33 compiled, 29 ran, 4 skipped for missing grants |
| `tools/stage0/test_stage0.py` | 95 of 98 pass, 1 skipped, 3 errors that are environment artifacts (see limits) |
| Authorability, model-port, held-out lineage and archive verifier tests | PASS |
| `tools/test-source-route.py` | PASS in a git-backed copy |
| Local Markdown links (466 files, 1,989 links) | 1 stale link (F4) |
| Source scan | 0 TODO/FIXME/XXX/HACK in tracked source; `unsafe` confined to `ffi.rs` and `aether-ffi-pilot` behind scoped `allow` |

### Verification limits

- The pinned toolchain 1.88.0 could not be downloaded in the review sandbox.
  Build, test and fmt ran on stable 1.100.1. Clippy on 1.100.1 reports two lints
  that do not exist in 1.88 (F6). Clippy on the pinned toolchain was not run, so
  the zero-warning invariant is not confirmed here.
- PowerShell was not available. `tools/aether-gate.ps1 -Mode quick|full`,
  `tools/verify-doc-links.ps1`, the C99 VM build, the native-compiler suites,
  the SEF/CMSP differential parity jobs, the Atlas verify script and
  `tools/test-constitution-gate.py` (it launches `pwsh`) did not run. Windows
  was not exercised at all.
- Three `test_stage0.py` errors came from the sandbox: a scratch copy without
  `.git` (one test, which passes in a git-backed copy) and `cargo` calls that
  try to fetch toolchain 1.88.0 (two tests).
- `cargo audit` and `cargo deny` were not available.
- GitHub Actions status for this commit was not read.

## Findings

Severity is the reviewer's judgment: Medium means fix soon, Low means fix when
touching the area, Info means no action required.

### F1 (Medium): registry fetch reads response bodies without a size bound

`crates/aether-core/src/registry.rs`, `http_get_bytes` and `https_get_bytes`.
Both functions call `read_to_end` on the whole response. The HTTP path has a
30-second timeout per read, not a total deadline, so a slow server can hold the
call open indefinitely. A hostile or compromised server can send an arbitrarily
large body and exhaust memory before any signature or digest check runs. The
fetch is operator-initiated and the content is verified afterwards, which limits
exposure, but the rest of the toolchain treats bundle and cache inputs as
hostile and bounds them.

Recommendation: cap the body (for example `reader.take(MAX + 1)` and reject on
overflow), add an overall deadline, and add a test that serves an oversized body.

### F2 (Low): vacuous assertion and a stale error message in the same function

`fetch_bytes` contains `debug_assert!(registry_ed25519_https_pilot(), ...)`,
which asserts a `const fn` that always returns `true`. It guards nothing. The
final error says the accepted schemes are "file:// or http://" although
`https://` is also handled. Plain `http://` is accepted for fetch; integrity
comes from the package signature, but confidentiality does not, and no document
I read says so.

### F3 (Low): `README.md` does not describe a large part of what the repository now is

`README.md` has no mention of `platforms/` (SEF and CMSP rebuilds), `selfhost/`,
`tools/stage0/`, or the C99 VM in `runtime/aether_vm.c`. CI builds and gates all
of them, and `docs/Current state/PLATFORMS-CGP-SEF.md` documents them
accurately. A newcomer reading only the README would not learn that this
repository is also the zero-Rust host for the SEF and CMSP platform suites.

### F4 (Low): one stale link, and the link checker's scope hides this class

`examples/package-publish/README.md` links to `../../docs/AETHER_0.37.md`; the
file now lives at `docs/Current state/AETHER_0.37.md`. `tools/verify-doc-links.ps1`
scans only the root Markdown files and `docs/`, so READMEs under `examples/`,
`showcases/`, `stdlib/` and `tools/` are unchecked. The fixtures under
`tools/test-fixtures/doc-links/` contain deliberately broken links and are
correctly excluded.

### F5 (Low): CI pinning is strong for law and siblings, weaker for actions

Good: `permissions: contents: read`, `persist-credentials: false`, a literal
SHA for the Constitution checkout, and literal SHAs for the SEF and CMSP
baselines. Gaps: `actions/checkout@v4`, `actions/setup-node@v4`,
`Swatinem/rust-cache@v2` and `dtolnay/rust-toolchain@stable` are tag or branch
references, not commit SHAs. The "Install Rust 1.88.0" step cannot run while
`rust-toolchain.toml` exists, so it is dead code, and the other install step
installs `stable`, so the pinned 1.88.0 appears to come from rustup
auto-installing it from the toml on first use. The
PowerShell fallback downloads a `.deb` with no checksum; GitHub's Ubuntu images
normally have `pwsh`, so this path is probably never taken.

### F6 (Info): two clippy lints fail on newer toolchains

On Rust 1.100.1, `clippy::chunks_exact_to_as_chunks` fires at
`crates/aether-core/src/authoring.rs:3854` and
`crates/aether-core/src/lib.rs:7744` (both `chunks_exact(2)`). Because the
workspace denies `clippy::all`, bumping the pinned toolchain will break the gate
until these are changed. Nothing is wrong under 1.88.0.

### F7 (Low): project-local invariants 3 and 5 contradict the authorized forks

`AGENTS.md` invariant 3 says "no shell/network" and invariant 5 says the CLI
"has no model or network integration". The same repository ships authorized
forks that do both: F-REGISTRY fetches over HTTP and HTTPS, and F-NATIVE runs
the host C compiler and linker. The forks are documented and human-authorized
(`docs/Current state/HUMAN-AUTHORIZE-*.md`) and the README's "Honest law-fork
surface" paragraph states them. The invariants themselves are stale, so the
honest-claims invariant is violated by the project's own law text.

### F8 (Low): size and shape of the repository

`crates/aether-core/src/lib.rs` is 21,410 lines (824 KB) in one file. Other
large files: `authoring.rs` (5,292 lines), `modules.rs` (4,226),
`apps/aether-cli/src/main.rs` (3,933). The tracked tree holds about 19 MB of
`docs/`, 599 `.stdout`/`.stderr` captures and 160 `.b64` evidence blobs (some
over 450 KB). The evidence is deliberate and indexed, so this is not a defect,
but it makes review, diffing and cloning slower and makes the largest module
hard to navigate.

### F9 (Info): accepted native risk

`crates/aether-core/src/ffi.rs` loads an operator-granted native library
(`--grant-lib`) with `libloading`. Library constructors run at load time, which
the Aether guest cannot constrain. The code comment, ADR-025 and the human
authorization record this as accepted residual risk. No action is requested; it
is listed so that anyone summarizing the project's safety claims keeps the
exception attached to them.

## What is working well

- Claims are narrow and tested. The seed self-host fixpoint, dual-compare
  corpora and byte-identical artifact claims are each backed by named tests
  that pass.
- `unsafe_code` is denied workspace-wide, with exactly two scoped allowances
  (the foreign-function loader and its pilot crate).
- No TODO, FIXME or suppression markers in tracked source; five targeted
  `#[allow(clippy::too_many_arguments)]`.
- The Constitution pin, verifier digest and CI ref agree and match accepted
  `main`, and the gate has a fail-closed test.
- Most dependencies are exactly pinned in `Cargo.toml` (`libloading = "0.8"` is
  the exception) and `Cargo.lock` is committed; all `cargo` runs in this review
  used `--locked`.
- Documentation separates living "Current state" from dated "historical docs",
  and the link checker covers `docs/`.

## Suggested order of work

1. F1: bound the fetch body and add a deadline and a test.
2. F7 and F3: update the AGENTS invariants and the README so they describe the
   repository as it is.
3. F4 and F5: widen the link checker's scope, then pin actions by SHA.
4. F6 and F2: small mechanical fixes that can ride along with the next change.
5. F8: split `lib.rs` along its existing section boundaries when next touched.

Review run under the WPAI Constitution frozen at `6c4995cc6e5c`; none of the
items above has been applied.
