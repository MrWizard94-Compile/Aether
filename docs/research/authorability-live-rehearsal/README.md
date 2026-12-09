# Timed public two-unit model rehearsal

**Exploratory harness check.** These are reruns of one already public task,
not held-out tasks or independent engineering workloads. No cloud or API
inference. The same local Qwen2.5-Coder-3B Q4 model, two seeds, order reversal,
two-turn cap, 192 output tokens per turn and pinned Aether CLI apply to both
writers. Both arms receive identical source, prompts and response contracts.
A deterministic adapter turns the same bounded complete-weave replacements
into a real Git patch or an Aether v2 project transaction; no code or command
is run on the model's instruction except the fixed product build and grader
against the disposable fixture. This isolates writer feasibility and timing,
not semantic reading advantages or a general text-versus-semantic workflow.

Before requests, the authored candidate has to pass the real writer in each
arm and the arm-blind grader. In each model trial at most one adapter/public
build error can trigger a repair. Hidden grader outcomes never appear in the
model messages. Runtime is fresh per trial, and prompts, replies, timings,
counters, candidate and judgment receipts (when reached) are retained.

## Initial shared-format rehearsal

All four episodes were rejected at the response decoder, before either writer.
All eight model calls returned path-like world names rather than exported
weaves, including on each repair. Both arms used 466 tokens per episode; the
median cold elapsed time was 14.7895 seconds. That is the cost of a failed
rehearsal, not a successful-edit throughput estimate or evidence of equal
workflow performance. The independently authored preflight had passed.

## Explicit weave-grammar diagnostic replay

This separately recorded diagnostic adds weave-prefix output constraints
and an unrelated example, identical in each arm. All eight calls reached
the 192 generated-token cap. Every episode stopped on invalid JSON before
either writer ran. Each used 1,103 total tokens over its two turns; median
cold elapsed time was 60.57 seconds. The grammar changed the failure mode
without making live edits measurable. Do not pool it with attempt 01 as
independent tasks or infer a writer comparison. Both attempts passed the
authored preflight. A future rehearsal should check a simpler bounded
action format and a more capable local model separately before settling
on a live study interface or cost estimate.

## Matched short-fragment feasibility replay

The next diagnostic used three short source fragments under the same format,
model, seeds, order and repair cap across both writers. The shared adapter
inserted the fragments into explicitly shown holes; this measures response
and writer feasibility on a heavily scaffolded public task, not independent
software engineering. Its 96-token cap and different format prevent a
causal timing comparison with the earlier full-weave runs.

Attempt 03 started one model request and obtained a parseable response. The
text writer was exercised, but the harness aborted on a missing public
build helper before it could build or grade the candidate. The initial
script, that response, original artifact hashes and every allocation
disposition are retained separately. Attempt 04 keeps the same frozen
response contract and restores the missing helper before rerunning the
full allocation. Do not combine attempts as independent evidence.

In attempt 04, all eight answers parsed as short fragments, a change from
the earlier full-weave runs. None built or reached the blind behavior
grader. The text writer emitted candidates for the product build to
reject; the semantic transaction refused them during plan/build, before
candidate publication. Each arm had two failed episodes, with 503 total
tokens per episode and 17.15 seconds median cold elapsed time across both
arms. The first answer replay, performed separately without new inference,
confirmed the same product compiler rejection from both entry points.
The command surface reports an indirect seed error, not a useful source
diagnostic. Adapter-level timing does not establish an effectiveness
difference. This public fixture cannot enter the holdout.

## Larger local model: matched feasibility replay

Attempt 05 kept the same short-fragment contract and used the local
Qwen2.5-Coder-7B-Instruct Q4_K_M weights, pinned to publisher revision
`13fb94bfda8c8cf22497dc57b78f391a9acb426a` and the SHA-256 in the freeze
receipt. The runtime, product binary, fixture, two paired seeds, arm
order and action budget remained fixed. All four responses parsed, built
and reached the blind behavior grader. None passed: every candidate used
a constant caller expression (`call math.double 10 1`) rather than passing
the live input. This is progress in tool feasibility, not task correctness
or evidence that either editor improves performance. Both writers failed
the same public task; the two seeds are not independent tasks. No paid
inference or held-out allocation was used.

Each episode made one model call with 217 tokens (189 prompt and 28
completion; zero cached). Median cold wall time across all four was
19.19 seconds; the two text episodes took 17.250 and 18.688 seconds and
the two semantic episodes took 20.110 and 19.688 seconds. This four-episode
diagnostic is not an estimate of comparative latency or successful-task
throughput. The blind-judge verdict terminated each episode without exposing
hidden checks or offering a retry; the two-turn cap applied to format/build
recovery only. All four responses, requests, candidate sources, runtime
logs, verdicts and the allocation receipts are in attempt 05. The archived
`rehearse_slots_7b.py` is the exact calibration runner.

To reproduce a run, use Python to invoke rehearse.py, rehearse_grammar.py,
or rehearse_slots.py
with --aether, --server, --model and --out, using the byte-verified local
artifacts and a fresh directory. The per-run freeze receipt records hashes
and exact initial requests and limits. The export records hashes of original
and public files and redacts only workstation paths. See the
[scripted two-unit calibration](../multi-unit-authoring-calibration/README.md)
and the [prospective claim gates](../AUTHORABILITY-CLAIM-GATES.md).

See the [local model-port transport calibration](port-transport-2026-12-09/README.md) for the complete December 9 paired trace.

The [shared navigation follow-up](port-shared-progress-2026-12-09/README.md) records both successful read/report controls and the wrong-unit recoveries.

The [live two-writer calibration](public-two-writer-2026-12-09/README.md) records both real writers and matching behavior for one constrained model-supplied change.

The [behavior and source-target follow-up](public-behavior-target-2026-12-09/README.md) archives both order-balanced local pairs and the rejected pre-inference control setup.

The [graph-project rename trial](graph-project-rename-2026-12-09/README.md) contrasts real text occurrences and a compiler-bound semantic plan on a shipped project.
