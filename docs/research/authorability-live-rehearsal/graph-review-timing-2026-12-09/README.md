# Retained rename review: same-binary authored comparison

Historical evidence from one already public graph project. The optimized
`project rename-review` and legacy separate `rename-plan` and
`rename-candidate` were run with the **same** debug executable and same
six-unit inputs. This isolates the review protocol, not the programming
language, model, or overall workplace. There was no inference.

| Order | Protocol | Whole workflow (s) | Planning (s) | Approval / staging candidate (s) | Outcome |
| --- | --- | ---: | ---: | ---: | --- |
| 1 | separate | 182.622 | 71.736 | 71.203 | pass |
| 2 | review | 110.270 | 70.507 | 0.024 | pass |
| 3 | review | 110.123 | 70.446 | 0.024 | pass |
| 4 | separate | 181.043 | 70.373 | 70.888 | pass |

The mean was 181.833 seconds for separate commands versus 110.196
seconds with the retained review, a 39.4% reduction on this
fixture. All four emitted the exact same plan and bundle digests
(`04c9c13273858e2e9bf4b8242d25c4426b9f100c893c76c9cb907851427b4f05` and
`c12357bb4477b1a9a6f6fda08157f660756a6ad9f33e451d067dddbcb451c681`),
passed the shipped test, and built and ran the same expected executable.
The optimization removed the second compilation of original/proposed main/test,
not any build or validation from the first review. The local regression
refused a wrong or overlong digest, missing LF, a changed test unit, and
an occupied output; the original sources and sentinel were preserved.
See [product tests](product-tests.json) for the exact checked commands.

Time from baseline lock through program acceptance; equal scratch
provisioning was excluded, and the controller approved the correct digest
immediately. This is not agent deliberation time. Filesystem cache and CPU
load were not isolated; local verification work could overlap the start
of the first repetition. Do not combine these measurements with the
[earlier separate text-versus-semantic run](../graph-authored-timing-2026-12-09/README.md)
as a matched text comparison or an AI productivity result.

## Reproduction and exact fields

Hardware and tool versions are in [machine.json](machine.json). Use
a repository containing the public Git object recorded in [frozen.json](frozen.json).
Put the exact binary named by `cli_sha256` at
`STUDY_ROOT/workspace-edit-1230-cargo/debug/aether.exe`. Last output path
must be new.

    python -B controller/time-graph-review-1830.py STUDY_ROOT AETHER_CHECKOUT NEW_OUTPUT_DIR EXACT_CLI_SHA256

Stdout reports `position`, `arm`, `outcome` and `elapsed_s`.
[summary.json](summary.json) records exact `elapsed_ns` plus
each `phase`, `start_ns`, `end_ns`, and `status`.
[Archive index](archive-index.json) pins all raw local logs, scratch trees and
binaries, plus Git representations. Each attempt remains individually reported.
