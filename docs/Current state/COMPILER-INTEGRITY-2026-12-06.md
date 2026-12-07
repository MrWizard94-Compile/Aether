# Compiler integrity: historical sync reconciliation

## Scope and provenance

The independently reported starting point was
[`86334cd`](https://github.com/MrWizard94-Compile/Aether/commit/86334cd009a971351bb947e6fcc83619b7c35eff).
The reviewed integration base for this correction is
[`602a197`](https://github.com/MrWizard94-Compile/Aether/commit/602a197d66a10714d38b5731b082546af40dd2fb),
whose [Linux and Windows full gates](https://github.com/MrWizard94-Compile/Aether/actions/runs/47666739955)
verified non-Rust multi-file bundles. The delivery revision is the commit
containing this report; see the immutable commit and its checks, not an
assumption about what `main` points at later. The accepted [WPAI Constitution
v7.5.2](https://github.com/MrWizard94-Compile/Agents-Constitution/tree/087717b0f06d01fc41cdf01b18490817964e24f2)
was independently resolved and checked byte for byte (25 binding files).
No release, new dependency, branch-policy change or production host switch is
part of this correction.

## Disposition of the historical sync

Historical revision `3397359691c223b0b708ee342b551659532399dd` descends from
`0effd5817c6a1c825c71899f2d85893d3ce41ee2`; its six-file delta was reviewed
semantically. This is not a cherry-pick and does not rewrite that history.

| Historical area | Disposition |
| --- | --- |
| CLI LSP prefix and import symbols | Column-zero behavior was already restored by the naming reconciliation. The duplicate prefix-only scan was superseded by the shared validated source import scan. Valid package-qualified imports retain qualification; project-only LSP does not resolve them as local files. |
| Core raw import preflight | Still needed. An indented or malformed statement is a source error, not an unqualified suggestion to build a project. A valid top-level declaration still needs a project, workspace, envelope or explicit module catalog. |
| Project module surface detection | Still needed. Module routing now recognizes validated imports and column-zero export markers. Project verify and format validate import syntax first; workspace verify uses project verification. Lib and test roles must not use the routing hint to bypass malformed imports. |
| Seed import handling | Runtime assembly of the old substring avoided a self-host false positive but never fixed valid user Text. Replaced with exact import-token recognition on actual source lines. The historical bare-CR search is not adopted; LF is the physical line separator and supports CRLF. |
| Seed local named `source` | Already superseded by normal local-table lookup. The current test checks both a slot-zero parameter and a later mutable local against bootstrap, and runs the output to 42. No special compiler-only slot is backported. |
| Historical regression tests | Text acceptance was missing. Replaced a test that expected the false positive and retired the workaround-only needle test. New paired checks preserve Text and refuse real or incomplete raw statements, independently on LF and CRLF. |
| Generated artifact | Historical bytes are not adopted. The corrected current source generates the checked-in AETH v11 seed. Two subsequent generations use the independent host. |

## Implemented and verified behavior

- Product source, project/workspace verification and LSP share one import
  classifier. It checks indentation, declaration order, syntax, and duplicate
  aliases before reporting a project-context hint. Quoted Text remains data.
- The raw seed executes its own small lexical boundary in its existing line
  scan. The independent Python forge sends source Text unchanged to the
  verified compiler; it does not pre-process or mask declarations.
- The artifact SHA-256 is
  `09f8c99c28be79dfdc707714c4a612d10331b92c0b4ed2ec65cc688014b6d607`.
  The independent verifier walks 72 weaves and 24,880 instructions. The
  ordinary compiler remains call-free; the bounded bundle profile remains
  independently executable.
- Paired tests exercise a valid literal (27), a valid raw import requiring
  context, an incomplete declaration, an indented declaration, malformed aliases
  and syntax, normal project/workspace imports, and the existing `source`
  local binding behavior. A malformed raw import emits no usable artifact.

## Reproduction and review

- `cargo fmt --all -- --check`
- `cargo clippy --workspace --all-targets -- -D warnings`
- `cargo test --workspace --no-fail-fast`
- `AETHER_STAGE0_FIXED_POINT=1 AETHER_STAGE0_REFERENCE=target/debug/aether python3 -B tools/stage0/test_stage0.py`
  (on Windows use the platform's installed Python and `aether.exe`).
- `gh run list --repo MrWizard94-Compile/Aether --commit "$(git rev-parse HEAD)"`
  from this report's checkout finds proof for its exact commit. Use full hosted
  Linux and Windows jobs and verify the final remote tip, branch count and
  zero open PRs separately. A local pass is not publication.

## Claim and continuation register

| Track | Evidence and boundary | Next dependency-ready work |
| --- | --- | --- |
| Compiler integrity | This correction addresses the historical imports and local-slot delta. It does not assert universal syntax parity. At that baseline, the ordinary seed could drop root exports. See the single-file follow-up below. | Keep emitted-symbol and execution tests for both referenced and unreferenced exports. |
| Independent execution | Primitive single-file and bundle paths have direct evidence; default production CLI still Rust. Internal module-catalog execution was only a proof-of-feasibility probe, not an exposed workflow. | Close the explicit module entry with a changed graph, byte comparison, and independent execution. |
| Structural authoring | Existing typed inspection and bounded nested edits are unchanged. No new transaction claim. | Compare stale multi-location edits against an independent no-collateral-change judge. |
| AI authorability | Existing offline validation controls are not empirical model-performance results. No live model run here. | Match conventional textual, Aether textual, typed-inspection, and structural-edit conditions with common task judges and budgets. |
| Ecosystem | No new language or library feature. | Use a substantial Aether-native application to locate the highest-value standard-library gap. |
| Cognitive efficiency | Shared import recognition eliminated competing host predicates in this path. No token-savings claim. | Quantify source discovery and validation cost before decomposing large components. |

The research hypothesis remains open: improving the environment may improve
effective AI capability at fixed model intelligence. These compiler and
runtime checks do not establish that hypothesis.

## Single-file export follow-up

The ordinary seed's declaration and emission scans now recognize explicit
column-zero `export weave` headers, not just unmarked `weave` headers. A
supported exported function remains in the emitted artifact whether or not
`main` calls it. Direct-call preflight handles the terminal CR in CRLF source.
The stage-zero regression reads the symbol table and executes both functions
with LF and CRLF input. This does not broaden module visibility, add generic
syntax, or establish general seed/bootstrap syntax parity.
