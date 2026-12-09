# Authored graph rename: whole-workflow timing

Historical evidence, one already public task. Both workflows renamed the same
export across the six-unit graph project pinned at [046acab](https://github.com/MrWizard94-Compile/Aether/commit/046acab0cb161dbc703ec2d9414bb1c63913f5e8).
Both used the same exact sources, debug product binary, and shipped tests.
The text path searched exact occurrences, created and applied a real Git
diff, and relocked. The semantic path ran the real digest-bound planner and
candidate writer, then materialized the bundle in its own scratch tree.
Each timed run included baseline lock, its own preparation and write,
test, build, execution, and acceptance; equal fixture copying was excluded.
There was no model inference, no API spend, and no held-out evidence.

| Execution order | Workflow | Whole workflow (s) | Plan (s) | Candidate (s) | Outcome |
| --- | --- | ---: | ---: | ---: | --- |
| 1 | Text | 43.187 | n/a | n/a | pass |
| 2 | Semantic | 184.981 | 72.247 | 72.040 | pass |
| 3 | Semantic | 185.738 | 72.454 | 72.627 | pass |
| 4 | Text | 41.797 | n/a | n/a | pass |

All four produced the artifact frozen before execution and stdout digests and passed
the shipped test and program. The two-run mean was 42.492 seconds for text
and 185.359 seconds for semantic (4.36× slower in this calibration). Planning
and candidate preparation together account for about 78% of the semantic
elapsed time. Both CLI paths call the same preparation routine, which
compiles the original and proposed main and declared test entries; candidate
preparation repeats the compilation done by planning. The next optimization
target is reuse of independently verifiable work tied to the exact input
snapshot, without weakening stale-input, compile, or immutable-write checks.
Reproduction must measure it rather than assume a speedup.

This does not revise the earlier [local model token observation](../graph-project-rename-2026-12-09/README.md).
These are separate runs: do not add elapsed times across experiments, treat
four repetitions of one public fixture as independent tasks, or infer a
general model/productivity result. Local load and cache conditions were
not isolated; running in both orders is not cache-state control.

## Reproduction and exact fields

Windows 11 build 26300, Intel Core i7-9700 (8 cores / 8 threads), Git
2.55.0.windows.3, and Python 3.10.11. See [machine record](machine.json)
and [locked inputs](frozen.json). Put the pinned debug binary at
`STUDY_ROOT/workspace-edit-1230-cargo/debug/aether.exe`, using the binary
digest from the locked inputs. Use a Git checkout containing the pinned
public object; the last argument must name a new output directory.

    python -B controller/time-graph-authored-1800.py STUDY_ROOT AETHER_CHECKOUT NEW_OUTPUT_DIR

Stdout fields are `position`, `arm`, `outcome`, and `elapsed_s`. In
[summary.json](summary.json), the exact total is `elapsed_ns`. Each phase
has `phase`, `start_ns`, `end_ns`, and `status`; subtract the offsets
and divide by 1e9 for seconds. [Archive index](archive-index.json) records
the 130 originals and 91 Git representations, including every attempt and
command receipt. Scratch trees and binaries are indexed by raw digest.
The first Git whitespace check flagged three valid blank context lines in each
text diff. The repository stores both exact diff byte streams as base64,
with original and representation digests tracked separately. No workflow
was rerun for this archive-format correction.
